from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QCoreApplication, QSize, Qt, QThread, Signal
from PySide6.QtGui import QCursor, QFont, QIcon, QKeySequence
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QMenu,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from app.instagram_session import CookieFormatError, clear_instagram_cookies, save_instagram_cookies
from app.resources.brand_logos import BrandLogo
from app.resources.icons import icon
from app.services import platform_sessions
from app.widgets.common import ElidedLabel, IconLabel, IconTile, Pill


@dataclass(frozen=True)
class PlatformSpec:
    key: str
    name: str
    color: str
    icon: str


PLATFORMS = (
    PlatformSpec("instagram", "Instagram", "qlineargradient(x1:0,y1:1,x2:1,y2:0,stop:0 #F6B73C,stop:0.5 #E74796,stop:1 #7853D6)", "instagram"),
    PlatformSpec("tiktok", "TikTok", "#171717", "♪"),
    PlatformSpec("youtube", "YouTube", "#E62117", "play"),
    PlatformSpec("facebook", "Facebook", "#1877F2", "f"),
)


class PlatformBadge(QFrame):
    def __init__(self, spec: PlatformSpec):
        super().__init__()
        self.setFixedSize(44, 44)
        self.setStyleSheet(f"background:{spec.color};border-radius:11px;")
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        if spec.key in ("tiktok", "facebook"):
            label = QLabel(spec.icon)
            label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            label.setStyleSheet(f"color:#FFFFFF;font-size:{25 if spec.key == 'facebook' else 28}px;font-weight:700;background:transparent;")
            layout.addWidget(label)
        else:
            layout.addWidget(IconLabel(spec.icon, 25, "#FFFFFF"), alignment=Qt.AlignmentFlag.AlignCenter)


GUIDES = {
    "instagram": (
        "Export the instagram.com cookies. The same session is used by the Reel preview and Auto Import."
    ),
    "tiktok": (
        "Export the tiktok.com cookies."
    ),
    "youtube": (
        "Export the youtube.com cookies (google.com cookies are accepted too). Google rotates these cookies; if "
        "the test says Expired, export fresh cookies from a browser window that stays signed in."
    ),
    "facebook": (
        "Export the facebook.com cookies."
    ),
}

# status -> (pill text, background, foreground)
STATUS_STYLES = {
    platform_sessions.ALIVE: ("Connected", "#E5F4D5", "#3E6E1C"),
    platform_sessions.EXPIRED: ("Expired", "#FBE3DF", "#B0392B"),
    platform_sessions.INVALID: ("Invalid", "#FBE3DF", "#B0392B"),
    platform_sessions.VERIFICATION: ("Verification Required", "#FFF4C2", "#8A6D00"),
    platform_sessions.NOT_CONNECTED: ("Not Set Up", "#F0EFE8", "#6E6E66"),
    platform_sessions.TESTING: ("Testing…", "#E3EDFA", "#2D5FA8"),
    platform_sessions.SAVED: ("Not Tested", "#EDEDE7", "#55554E"),
}
PILL_DOT = "●  "

_RUNNING_THREADS: set = set()  # strong refs so a running check is never destroyed with its card
_QUIT_HOOKED = False


def _wait_for_running_tests() -> None:
    for thread in list(_RUNNING_THREADS):
        thread.wait(25000)


class SessionTestThread(QThread):
    """Runs one platform's real session check off the GUI thread."""

    tested = Signal(object)

    def __init__(self, platform: str, parent=None):
        super().__init__(parent)
        self.platform = platform

    def run(self) -> None:
        try:
            result = platform_sessions.test_saved(self.platform)
        except Exception as error:  # never let a worker crash the app; no cookie values in the message
            result = platform_sessions.CheckResult(
                platform_sessions.UNREACHABLE, f"The test could not run ({type(error).__name__}) — try again."
            )
        self.tested.emit(result)


class CandidateTestThread(QThread):
    """v1.16.0: tests pasted / imported cookies BEFORE they are saved (nothing is stored here)."""

    tested = Signal(object, int)  # CheckResult, generation

    def __init__(self, platform: str, cookies: list, generation: int, parent=None):
        super().__init__(parent)
        self.platform = platform
        self.cookies = cookies
        self.generation = generation

    def run(self) -> None:
        try:
            result = platform_sessions.check_session(self.platform, cookies=self.cookies)
        except Exception as error:  # no cookie values in the message
            result = platform_sessions.CheckResult(
                platform_sessions.UNREACHABLE, f"The test could not run ({type(error).__name__})."
            )
        self.tested.emit(result, self.generation)


class CookieEditor(QPlainTextEdit):
    """Cookie text box: any paste (Ctrl+V, context menu, drop) emits `pasted` with the text instead of inserting it."""

    pasted = Signal(str)

    def insertFromMimeData(self, source) -> None:
        text = source.text() if source is not None and source.hasText() else ""
        if text.strip():
            self.pasted.emit(text)

    focusLeft = None  # v1.17.0: set by the card (back to the masked view when typing left the editor empty)

    def focusOutEvent(self, event) -> None:
        super().focusOutEvent(event)
        if callable(self.focusLeft):
            self.focusLeft()


# v1.17.0: the two cookies shown (masked) in each Credential Setup box, in this order when present
DISPLAY_COOKIES = {
    "instagram": ("sessionid", "csrftoken", "ds_user_id"),
    "tiktok": ("sessionid", "tt_csrf_token", "sid_tt", "sessionid_ss"),
    "youtube": ("SID", "LOGIN_INFO", "__Secure-1PSID", "__Secure-3PSID", "HSID"),
    "facebook": ("c_user", "xs", "datr"),
}
MASK = "\u2022" * 13  # fixed length: never hints at the real value length


def display_pairs(platform: str, cookies: list, limit: int = 2) -> list[tuple[str, str]]:
    """(name, value) of the cookies shown in the Credential Setup box: preferred names first, then required ones,
    then the rest. Values are only for the Show toggle; the default view masks them."""
    values: dict[str, str] = {}
    for cookie in cookies or []:
        name = str(cookie.get("name") or "")
        if name and name not in values and cookie.get("value"):
            values[name] = str(cookie.get("value"))
    required = [name for group in platform_sessions.REQUIRED.get(platform, ()) for name in group]
    order: list[str] = []
    for name in (*DISPLAY_COOKIES.get(platform, ()), *required, *values):
        if name in values and name not in order:
            order.append(name)
    return [(name, values[name]) for name in order[:limit]]


class SavedCookieView(QFrame):
    """v1.17.0: saved (or under-test) cookie names with masked values + an eye "Show / Hide" toggle.

    Ctrl+V / context-menu Paste here emit `pasted` (same auto-test flow as the editor); typing switches to the editor.
    Revealed values are re-masked by the card whenever it leaves the screen."""

    pasted = Signal(str)
    revealToggled = Signal(bool)
    typingStarted = Signal(str)

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("SavedCookieView")
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setCursor(QCursor(Qt.CursorShape.IBeamCursor))
        self.setToolTip("Saved cookies (encrypted). Press Ctrl+V to paste new cookies.")
        self._pairs: list[tuple[str, str]] = []
        self.revealed = False
        layout = QHBoxLayout(self)
        layout.setContentsMargins(14, 6, 8, 6)
        layout.setSpacing(10)
        self.lines = QLabel()
        self.lines.setObjectName("SavedCookieLines")
        font = QFont("Consolas")
        font.setStyleHint(QFont.StyleHint.Monospace)
        font.setPointSize(10)
        self.lines.setFont(font)
        self.lines.setTextFormat(Qt.TextFormat.PlainText)
        self.lines.setTextInteractionFlags(Qt.TextInteractionFlag.NoTextInteraction)
        self.lines.setMinimumWidth(0)
        layout.addWidget(self.lines, stretch=1)
        self.reveal_button = QPushButton("Show")
        self.reveal_button.setObjectName("CookieRevealButton")
        self.reveal_button.setIcon(icon("eye", "#171717", 16))
        self.reveal_button.setIconSize(QSize(16, 16))
        self.reveal_button.setFixedHeight(32)
        self.reveal_button.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.reveal_button.setToolTip("Show / hide the cookie values for this platform only")
        self.reveal_button.clicked.connect(lambda: self.set_revealed(not self.revealed))
        layout.addWidget(self.reveal_button, alignment=Qt.AlignmentFlag.AlignVCenter)

    def set_pairs(self, pairs: list[tuple[str, str]]) -> None:
        self._pairs = list(pairs)
        self._render()

    @property
    def names(self) -> list[str]:
        return [name for name, _value in self._pairs]

    @property
    def shown_text(self) -> str:
        """What is on screen right now (masked unless revealed)."""
        return self._text(self.lines.width() or 10_000)

    def set_revealed(self, revealed: bool) -> None:
        revealed = bool(revealed)
        changed = revealed != self.revealed
        self.revealed = revealed
        self.reveal_button.setText("Hide" if revealed else "Show")
        self.reveal_button.setIcon(icon("eye-off" if revealed else "eye", "#171717", 16))
        self._render()
        if changed:
            self.revealToggled.emit(revealed)

    def _text(self, width: int) -> str:
        metrics = self.lines.fontMetrics()
        out = []
        for name, value in self._pairs:
            prefix = f"{name} = "
            if not self.revealed:
                out.append(prefix + MASK)
                continue
            room = max(20, width - metrics.horizontalAdvance(prefix))
            out.append(prefix + metrics.elidedText(value, Qt.TextElideMode.ElideMiddle, room))
        return "\n".join(out)

    def _render(self) -> None:
        self.lines.setText(self._text(self.lines.width() or 10_000))

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if self.revealed:
            self._render()

    def mousePressEvent(self, event) -> None:
        self.setFocus(Qt.FocusReason.MouseFocusReason)
        super().mousePressEvent(event)

    def _paste(self) -> None:
        text = QApplication.clipboard().text() if QApplication.instance() else ""
        if text.strip():
            self.pasted.emit(text)

    def keyPressEvent(self, event) -> None:
        if event.matches(QKeySequence.StandardKey.Paste):
            self._paste()
            return
        text = event.text()
        if text and text.isprintable() and not event.modifiers() & (Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.AltModifier):
            self.typingStarted.emit(text)
            return
        super().keyPressEvent(event)

    def contextMenuEvent(self, event) -> None:
        menu = QMenu(self)
        menu.addAction("Paste new cookies", self._paste)
        menu.addAction("Hide values" if self.revealed else "Show values", lambda: self.set_revealed(not self.revealed))
        menu.exec(event.globalPos())


class PlatformAccountCard(QFrame):
    """Platform card (Settings > Platform Accounts, v1.9.0 layout).

    Header: brand logo, name, one status line ("Last tested 03 Dec 2026", "Couldn't verify connection", "Not set up")
    and a status pill. "Credential Setup" (always visible): cookie editor + Paste Cookies / Import File / Clear / Test.
    v1.16.0: new cookies (Ctrl+V, Paste Cookies, Import File) are tested once automatically ("Testing…") and stored
    DPAPI-encrypted only when the test says Connected; a failed test keeps the previously saved cookies.
    Test runs the real HTTPS check in a QThread; the result and time are persisted. Saved cookie values are never put
    back into the editor. Results and errors show inline (no popups; Clear acts at once).
    """

    previewRequested = Signal(str)   # kept for API compatibility; no demo actions are wired to them
    downloadRequested = Signal(str)
    uploadRequested = Signal(str)
    expandedChanged = Signal(bool)   # kept for compatibility; Credential Setup is always visible now
    testStarted = Signal(str)
    testFinished = Signal(str, object)
    pillChanged = Signal(str, str, str)   # v1.58.0 (text, background, foreground) for the compact platform tile

    MAX_FILE_BYTES = 2 * 1024 * 1024

    def __init__(self, spec: PlatformSpec, parent: QWidget | None = None):
        super().__init__(parent)
        self.spec = spec
        self._layout_mode = ""
        self._import_format = "json"
        self._thread: SessionTestThread | None = None
        self._candidate: CandidateTestThread | None = None  # v1.16.0 auto-test of new cookies (before saving)
        self._candidate_text = ""
        self._candidate_cookies: list = []
        self._generation = 0  # bumped by Clear / a newer paste: older test results are ignored
        self._notice = ""
        self.setObjectName("PlatformAccountCard")
        self.setMinimumWidth(0)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(10)
        layout.addLayout(self._build_header())
        divider = QFrame()
        divider.setObjectName("PlatformCardDivider")
        divider.setFixedHeight(1)
        layout.addWidget(divider)
        self.details = self._build_details()
        layout.addWidget(self.details)
        self.refresh_status()

    # ------------------------------------------------------------------ build
    def _build_header(self) -> QHBoxLayout:
        header = QHBoxLayout()
        header.setSpacing(12)
        header.addWidget(BrandLogo(self.spec.key, 44), alignment=Qt.AlignmentFlag.AlignVCenter)
        texts = QVBoxLayout()
        texts.setSpacing(1)
        name = QLabel(self.spec.name)
        name.setObjectName("PlatformCardName")
        texts.addWidget(name)
        self.face_meta = ElidedLabel()
        self.face_meta.setObjectName("PlatformCardStatusLine")
        texts.addWidget(self.face_meta)
        header.addLayout(texts, stretch=1)
        self.status = Pill(PILL_DOT + "Not Set Up", "#F0EFE8", "#55554E")
        self.status.setObjectName("PlatformStatusPill")
        header.addWidget(self.status, alignment=Qt.AlignmentFlag.AlignVCenter)
        return header

    def _button(self, text: str, icon_name: str, object_name: str, tooltip: str, slot) -> QPushButton:
        button = QPushButton(text)
        button.setObjectName(object_name)
        button.setProperty("iconName", icon_name)
        button.setIcon(icon(icon_name, "#171717", 16))
        button.setIconSize(QSize(16, 16))
        button.setFixedHeight(34)
        button.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        button.setToolTip(tooltip)
        button.clicked.connect(slot)
        return button

    def _build_details(self) -> QWidget:
        area = QWidget()
        area.setObjectName("CredentialSetup")
        layout = QVBoxLayout(area)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        heading = QHBoxLayout()
        title = QLabel("Credential Setup")
        title.setObjectName("CredentialSetupTitle")
        heading.addWidget(title)
        heading.addStretch()
        formats = QLabel("JSON / TXT")
        formats.setObjectName("CredentialFormats")
        formats.setToolTip("JSON cookie export (array / EditThisCookie) or Netscape cookies.txt")
        heading.addWidget(formats)
        layout.addLayout(heading)

        self.editor = CookieEditor()
        self.editor.pasted.connect(self._editor_pasted)
        self.editor.setObjectName("CookieEditor")
        self.editor.setFixedHeight(62)
        self.editor.setLineWrapMode(QPlainTextEdit.LineWrapMode.WidgetWidth)
        self.editor.setTabChangesFocus(True)
        self.editor.textChanged.connect(self._editor_changed)
        self.editor.focusLeft = self._editor_focus_left
        # v1.17.0: saved cookie names + masked values (Show / Hide) in the same box as the editor
        self.cookie_view = SavedCookieView()
        self.cookie_view.pasted.connect(self._editor_pasted)
        self.cookie_view.typingStarted.connect(self._start_typing)
        self.cookie_stack = QStackedWidget()
        self.cookie_stack.setObjectName("CookieStack")
        self.cookie_stack.setFixedHeight(62)
        self.cookie_stack.addWidget(self.editor)
        self.cookie_stack.addWidget(self.cookie_view)
        self._typing = False
        layout.addWidget(self.cookie_stack)
        self.message = QLabel()
        self.message.setObjectName("CardInlineMessage")
        self.message.setWordWrap(True)
        self.message.setVisible(False)
        layout.addWidget(self.message)

        name = self.spec.name
        self.paste_button = self._button("Paste Cookies", "clipboard", "CardButton",
                                         f"Paste {name} cookies from the clipboard into the editor", self.paste_from_clipboard)
        self.import_button = self._button("Import File", "upload", "CardButton",
                                          f"Load your own {name} cookies (JSON or Netscape TXT) into the editor",
                                          self.import_cookies)
        self.clear_button = self._button("Clear", "trash", "CardButton",
                                         f"Clear the editor and remove the saved {name} cookies",
                                         self.clear_cookies)
        self.test_button = self._button("Test", "check-circle", "CardButton",
                                        f"Check the saved {name} session with a real request (runs in the background)",
                                        self.test_connection)
        # v1.16.0: no Save button. New cookies (Ctrl+V / Paste Cookies / Import File) are tested once automatically
        # and saved encrypted only when the test passes.
        self.left_buttons = (self.paste_button, self.import_button)
        self.right_buttons = (self.clear_button, self.test_button)
        self.controls = QWidget()
        self.controls_grid = QGridLayout(self.controls)
        self.controls_grid.setContentsMargins(0, 2, 0, 0)
        self.controls_grid.setHorizontalSpacing(8)
        self.controls_grid.setVerticalSpacing(8)
        self.left_box = QWidget()
        left = QHBoxLayout(self.left_box)
        left.setContentsMargins(0, 0, 0, 0)
        left.setSpacing(8)
        for button in self.left_buttons:
            left.addWidget(button)
        self.right_box = QWidget()
        right = QHBoxLayout(self.right_box)
        right.setContentsMargins(0, 0, 0, 0)
        right.setSpacing(8)
        for button in self.right_buttons:
            right.addWidget(button)
        layout.addWidget(self.controls)
        # Compatibility aliases (pre-1.9.0 names used by older code/tests).
        self.action_buttons = self.controls
        self.cookie_summary = QLabel()
        self.account_name = QLabel()
        self.account_details = QLabel()
        self.last_updated = QLabel()
        self.file_label = QLabel()
        return area

    # ------------------------------------------------------------------ status
    @property
    def is_testing(self) -> bool:
        return self._thread is not None or self._candidate is not None  # cleared when the worker reports

    def _set_pill(self, status: str) -> None:
        text, background, foreground = STATUS_STYLES.get(status, STATUS_STYLES[platform_sessions.NOT_CONNECTED])
        self.status.setText(PILL_DOT + text)
        self.pill_style = (text, background, foreground)
        self.pillChanged.emit(text, background, foreground)
        self.status.setStyleSheet(
            f"background:{background};color:{foreground};border-radius:12px;padding:4px 12px;"
            "font-size:12px;font-weight:600;"
        )

    def show_message(self, text: str, kind: str = "info") -> None:
        """Inline result under the editor: kind = success | error | info. Empty text hides it."""
        colors = {"success": "#3E6E1C", "error": "#B0392B", "info": "#55554E"}
        self.message.setStyleSheet(f"font-size:11px;color:{colors.get(kind, colors['info'])};")
        self.message.setText(text)
        self.message.setVisible(bool(text))

    def refresh_status(self, notice: str | None = None) -> None:
        """Pill + status line from the stored result (+ an optional one-off notice such as a network error)."""
        if notice is not None:
            self._notice = notice
        result = platform_sessions.stored_result(self.spec.key)
        cookies = platform_sessions.load_cookies(self.spec.key)
        self._set_pill(platform_sessions.TESTING if self.is_testing else result.status)
        attempt_at, attempt_message = platform_sessions.last_attempt(self.spec.key) if cookies else ("", "")
        tested = platform_sessions.format_date(result.checked_at)
        if self.is_testing:
            line = "Testing connection…"
        elif not cookies:
            line = "Not set up"
        elif attempt_at:
            line = "Couldn't verify connection"
        elif tested:
            line = f"Last tested {tested}"
            if result.status == platform_sessions.ALIVE and result.username:
                line += f" · {result.username}"
        else:
            line = "Cookies saved · not tested yet"
        self.face_meta.setText(line)
        tip = [result.message] if result.message else []
        if attempt_at:
            tip.append(f"{attempt_message} ({platform_sessions.format_time(attempt_at)})")
        if cookies:
            tip.append(platform_sessions.masked_summary(cookies))  # names + count only, never values
        if tested:
            tip.append(f"Last result: {result.label} · {platform_sessions.format_time(result.checked_at)}")
        self.face_meta.setToolTip("\n".join(tip))
        self.status.setToolTip(result.message)
        # compatibility fields
        self.cookie_summary.setText(platform_sessions.masked_summary(cookies) if cookies else "No cookies saved")
        self.account_name.setText(result.username if result.status == platform_sessions.ALIVE else result.label)
        self.account_details.setText(self._notice or result.message)
        self.last_updated.setText(f"Last tested: {platform_sessions.format_time(result.checked_at) or 'Never'}")
        self.editor.setPlaceholderText(
            "Saved cookies (encrypted) — paste new to replace" if cookies else "Paste cookies here…"
        )
        self._refresh_cookie_view(cookies)

    def _refresh_cookie_view(self, saved: list | None = None) -> None:
        """Editor or masked view: cookies under test, else the saved cookies, else the empty editor."""
        if saved is None:
            saved = platform_sessions.load_cookies(self.spec.key)
        pairs: list[tuple[str, str]] = []
        if self._candidate is not None and self._candidate_cookies:
            pairs = display_pairs(self.spec.key, self._candidate_cookies)
        elif saved and not self._typing:
            pairs = display_pairs(self.spec.key, saved)
        if pairs:
            if pairs != self.cookie_view._pairs:
                self.cookie_view.set_revealed(False)
            self.cookie_view.set_pairs(pairs)
            self.cookie_stack.setCurrentWidget(self.cookie_view)
        else:
            self.cookie_view.set_revealed(False)
            self.cookie_view.set_pairs([])
            self.cookie_stack.setCurrentWidget(self.editor)

    @property
    def showing_saved_view(self) -> bool:
        return self.cookie_stack.currentWidget() is self.cookie_view

    def mask_values(self) -> None:
        """Hide revealed cookie values again (leaving the screen, Clear, a new paste)."""
        self.cookie_view.set_revealed(False)

    def hideEvent(self, event) -> None:
        self.mask_values()
        super().hideEvent(event)

    def _start_typing(self, text: str) -> None:
        """Typing in the masked view switches to the editor (hand-entered cookies are tested on paste/import)."""
        self._typing = True
        self.mask_values()
        self.cookie_stack.setCurrentWidget(self.editor)
        self.editor.setFocus(Qt.FocusReason.OtherFocusReason)
        self.editor.insertPlainText(text)

    def _editor_focus_left(self) -> None:
        if self._typing and not self.editor.toPlainText().strip():
            self._typing = False
            self._refresh_cookie_view()

    @property
    def status_line(self) -> str:
        """Full (not elided) text of the status line under the platform name."""
        return self.face_meta._full_text

    # ------------------------------------------------------------------ behaviour
    @property
    def is_expanded(self) -> bool:
        return True

    def set_expanded(self, expanded: bool) -> None:
        """Credential Setup is always visible (v1.9.0); kept so older callers keep working."""
        self.expandedChanged.emit(True)

    def focus_editor(self) -> None:
        self.editor.setFocus(Qt.FocusReason.ShortcutFocusReason)

    def _editor_changed(self) -> None:
        self._import_format = "json" if self.editor.toPlainText().lstrip().startswith(("[", "{")) else "netscape"

    def paste_from_clipboard(self) -> None:
        text = QApplication.clipboard().text() if QApplication.instance() else ""
        if not text.strip():
            self.show_message("The clipboard is empty — copy your exported cookies first.", "error")
            return
        self.load_cookie_text(text)
        self.focus_editor()
        self.save_cookies()

    def import_cookies(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            f"Import {self.spec.name} Cookies",
            "",
            "Cookie Files (*.json *.txt);;JSON Files (*.json);;Netscape TXT Files (*.txt)",
        )
        if path:
            self.import_file(path)

    def import_file(self, path: str) -> bool:
        """Load a .json / .txt cookie file into the editor. Invalid file -> inline error, editor unchanged."""
        file_path = Path(path)
        try:
            if file_path.stat().st_size > self.MAX_FILE_BYTES:
                self.show_message(f"{file_path.name} is larger than 2 MB — choose a cookie export file.", "error")
                return False
            text = file_path.read_text(encoding="utf-8-sig")
        except (OSError, UnicodeError):
            self.show_message(f"{file_path.name} could not be read as UTF-8 text. Nothing was imported.", "error")
            return False
        try:
            kind = platform_sessions.detect_format(text, allow_header=False)
        except platform_sessions.CookieParseError as error:
            self.show_message(f"{file_path.name}: {error} Nothing was imported.", "error")
            return False
        self.load_cookie_text(text, file_path.name)
        self.save_cookies()
        return True

    def load_cookie_text(self, text: str, file_name: str = "") -> None:
        """Put cookie text into the editor (not saved until a test passes)."""
        self.editor.blockSignals(True)
        self.editor.setPlainText(text)
        self.editor.document().clearUndoRedoStacks()
        self.editor.blockSignals(False)
        self._editor_changed()
        if file_name:
            self.file_label.setText(file_name)

    def _editor_pasted(self, text: str) -> None:
        self.load_cookie_text(text)
        self.save_cookies()

    def save_cookies(self) -> bool:
        """Auto-test the editor's cookies (v1.16.0): valid format -> background test; saved encrypted only on
        Connected. Returns True when a test started. Saved cookies are never touched before the test passes."""
        text = self.editor.toPlainText().strip()
        kept = " Saved cookies kept." if platform_sessions.has_cookies(self.spec.key) else ""
        if not text:
            self.show_message(f"Paste or import your own {self.spec.name} cookies first.", "error")
            return False
        try:
            cookies = platform_sessions.parse_cookies(self.spec.key, text)
        except platform_sessions.CookieParseError as error:
            self.show_message(f"Not saved: {error}{kept}", "error")
            return False
        self._generation += 1
        self._candidate_text = text
        self._candidate_cookies = cookies
        self._typing = False
        self.mask_values()
        thread = CandidateTestThread(self.spec.key, cookies, self._generation)
        self._track(thread)
        thread.tested.connect(self._on_candidate_tested)
        self._candidate = thread
        self.test_button.setEnabled(False)
        self._notice = ""
        thread.start()
        self.refresh_status()
        self.show_message("Testing…", "info")
        self.testStarted.emit(self.spec.key)
        return True

    @staticmethod
    def _track(thread: QThread) -> None:
        global _QUIT_HOOKED
        app = QCoreApplication.instance()
        if app is not None and not _QUIT_HOOKED:
            app.aboutToQuit.connect(_wait_for_running_tests)
            _QUIT_HOOKED = True
        _RUNNING_THREADS.add(thread)
        thread.finished.connect(lambda t=thread: _RUNNING_THREADS.discard(t))
        thread.finished.connect(thread.deleteLater)

    def _on_candidate_tested(self, result, generation: int) -> None:
        if generation != self._generation:
            return  # cancelled by Clear or replaced by a newer paste
        self._candidate = None
        self._candidate_cookies = []
        self.test_button.setEnabled(self._thread is None)
        kept = " Saved cookies kept." if platform_sessions.has_cookies(self.spec.key) else ""
        if result.status != platform_sessions.ALIVE:
            self.refresh_status()
            reason = result.message or result.label
            self.show_message(f"Not saved: {reason}{kept}", "error")
            self.testFinished.emit(self.spec.key, result)
            return
        text = self._candidate_text
        if self.spec.key == "instagram":
            try:  # the Reel preview's WebView2 session gets the same cookies
                save_instagram_cookies(text, self._import_format)
            except CookieFormatError:
                pass
        try:
            platform_sessions.save_cookies(self.spec.key, text)
            platform_sessions.record_result(self.spec.key, result)
        except (platform_sessions.CookieParseError, CookieFormatError, OSError) as error:
            self.refresh_status()
            self.show_message(f"Not saved: {error}{kept}", "error")
            self.testFinished.emit(self.spec.key, result)
            return
        self._candidate_text = ""
        self._discard_editor()
        self.refresh_status("")
        who = f" ({result.username})" if result.username else ""
        self.show_message(f"Connected{who} — cookies saved (encrypted).", "success")
        self.testFinished.emit(self.spec.key, result)

    def _discard_editor(self) -> None:
        self.editor.blockSignals(True)
        self.editor.clear()
        self.editor.document().clearUndoRedoStacks()
        self.editor.blockSignals(False)
        self._import_format = "json"

    def clear_cookies(self) -> None:
        """No confirmation (v1.16.0): remove this platform's saved cookies + editor text, cancel a pending test."""
        self._generation += 1  # results of running tests are ignored from now on
        self._candidate = None
        self._candidate_text = ""
        self._candidate_cookies = []
        self._typing = False
        self.mask_values()
        if self._thread is not None:
            try:
                self._thread.tested.disconnect(self._on_tested)
            except (RuntimeError, TypeError):
                pass
            self._thread = None
        self.test_button.setEnabled(True)
        if self.spec.key == "instagram" and platform_sessions.has_cookies(self.spec.key):
            clear_instagram_cookies()
        platform_sessions.clear_cookies(self.spec.key)
        self._discard_editor()
        self.refresh_status("")
        self.show_message("", "info")
        self.testFinished.emit(self.spec.key, platform_sessions.CheckResult(platform_sessions.NOT_CONNECTED))

    def test_connection(self) -> bool:
        """Start a background session check. Returns False when nothing was started."""
        if self.is_testing:
            return False
        if not platform_sessions.has_cookies(self.spec.key):
            self.refresh_status("")
            self.show_message(f"Paste or import your {self.spec.name} cookies first.", "error")
            self.testFinished.emit(self.spec.key, platform_sessions.CheckResult(platform_sessions.NOT_CONNECTED))
            return False
        self._notice = ""
        thread = SessionTestThread(self.spec.key)
        self._track(thread)
        thread.tested.connect(self._on_tested)
        self._thread = thread
        self.test_button.setEnabled(False)
        self._thread.start()
        self.refresh_status()
        self.testStarted.emit(self.spec.key)
        return True

    def _on_tested(self, result) -> None:
        if self._thread is not None:
            self._thread.wait(2000)
        self._thread = None
        self.test_button.setEnabled(self._candidate is None)
        if result.status == platform_sessions.UNREACHABLE:
            self.refresh_status(result.message)  # previous status stays; never marked Expired
            self.show_message(result.message, "error")
        else:
            self.refresh_status("")
            kind = "success" if result.status == platform_sessions.ALIVE else "error"
            who = f" ({result.username})" if result.status == platform_sessions.ALIVE and result.username else ""
            self.show_message(f"{result.label}{who}: {result.message}", kind)
        self.testFinished.emit(self.spec.key, result)

    def show_guide(self) -> None:
        CookieHelpDialog.show_help(self, self.spec.key)

    # ------------------------------------------------------------------ layout
    def _needed_width(self, with_icons: bool) -> int:
        total = 0
        for button in (*self.left_buttons, *self.right_buttons):
            text_width = button.fontMetrics().horizontalAdvance(button.text())
            total += text_width + 26 + (22 if with_icons else 0)
        return total + 8 * 4 + 16

    def _reflow(self, width: int) -> None:
        available = self.controls.width() or max(0, width - 32)
        if available >= self._needed_width(True):
            mode = "row"
        elif available >= self._needed_width(False):
            mode = "row-compact"
        else:
            mode = "stacked"
        if mode == self._layout_mode:
            return
        self._layout_mode = mode
        for button in (*self.left_buttons, *self.right_buttons):
            name = button.property("iconName")
            button.setIcon(icon(name, "#171717", 16) if mode != "row-compact" else QIcon())
        self.controls_grid.removeWidget(self.left_box)
        self.controls_grid.removeWidget(self.right_box)
        if mode == "stacked":
            self.controls_grid.addWidget(self.left_box, 0, 0, alignment=Qt.AlignmentFlag.AlignLeft)
            self.controls_grid.addWidget(self.right_box, 1, 0, alignment=Qt.AlignmentFlag.AlignRight)
            self.controls_grid.setColumnStretch(0, 1)
            self.controls_grid.setColumnStretch(1, 0)
        else:
            self.controls_grid.addWidget(self.left_box, 0, 0, alignment=Qt.AlignmentFlag.AlignLeft)
            self.controls_grid.addWidget(self.right_box, 0, 1, alignment=Qt.AlignmentFlag.AlignRight)
            self.controls_grid.setColumnStretch(0, 1)
            self.controls_grid.setColumnStretch(1, 0)
        self.controls_grid.invalidate()
        self.controls.updateGeometry()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._reflow(self.width())


COOKIE_HELP_STEPS = (
    "Open the platform in your own browser (Chrome or Edge) and sign in to the account you want to use.",
    "Install a trusted cookie export extension (for example 'Get cookies.txt LOCALLY' or 'Cookie-Editor').",
    "While the platform's tab is open, export its cookies as JSON or as Netscape cookies.txt.",
    "In Creator Manager Pro choose Import File (or copy the export and choose Paste Cookies) on that platform's card.",
    "The cookies are tested once automatically; when the session is Connected they are saved encrypted for your Windows user.",
    "Choose Test (or Test All Connections) to verify the session. Delete the exported file afterwards.",
)


class CookieHelpDialog(QDialog):
    """Step-by-step cookie export guide (opened from Settings > Platform Accounts > Cookie Help)."""

    def __init__(self, parent: QWidget | None = None, platform: str = ""):
        super().__init__(parent)
        self.setObjectName("CookieHelpDialog")
        self.setWindowTitle("Cookie Help")
        self.setMinimumWidth(560)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 20, 22, 18)
        layout.setSpacing(12)
        title = QLabel("How to export your cookies")
        title.setObjectName("CookieHelpTitle")
        layout.addWidget(title)
        for number, step in enumerate(COOKIE_HELP_STEPS, start=1):
            row = QHBoxLayout()
            row.setSpacing(10)
            badge = QLabel(str(number))
            badge.setObjectName("CookieHelpStepNumber")
            badge.setFixedSize(24, 24)
            badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
            row.addWidget(badge, alignment=Qt.AlignmentFlag.AlignTop)
            text = QLabel(step)
            text.setObjectName("CookieHelpText")
            text.setWordWrap(True)
            row.addWidget(text, stretch=1)
            layout.addLayout(row)
        needed = QLabel("Required login cookies per platform")
        needed.setObjectName("CookieHelpSubtitle")
        layout.addWidget(needed)
        for spec in PLATFORMS:
            groups = " + ".join(" or ".join(group) for group in platform_sessions.REQUIRED[spec.key])
            line = QLabel(f"<b>{spec.name}</b> — {groups}. {GUIDES[spec.key]}")
            line.setObjectName("CookieHelpText")
            line.setWordWrap(True)
            if spec.key == platform:
                line.setStyleSheet("background:#F0FFCC;border-radius:6px;padding:6px;")
            layout.addWidget(line)
        note = QLabel(
            "Use only your own accounts and never share an export. Saved cookies are encrypted with Windows DPAPI, "
            "never shown again, logged or written in plain text. Network errors and rate limits never mark a session "
            "Expired. Clear removes one platform's saved cookies at once."
        )
        note.setObjectName("CookieHelpNote")
        note.setWordWrap(True)
        layout.addWidget(note)
        buttons = QHBoxLayout()
        buttons.addStretch()
        close = QPushButton("Close")
        close.setObjectName("CardPrimaryButton")
        close.setFixedHeight(34)
        close.setMinimumWidth(90)
        close.clicked.connect(self.accept)
        buttons.addWidget(close)
        layout.addLayout(buttons)

    @classmethod
    def show_help(cls, parent: QWidget | None = None, platform: str = "") -> None:
        cls(parent, platform).exec()


class CookieSecurityPanel(QFrame):
    """Right-side "Security & Connection Help" panel. Its height follows the left container (see SettingsPage)."""

    HELP_ITEMS = (
        ("user", "Use authorized accounts only", "Connect your own official platform accounts and cookies."),
        ("lock", "Credentials stay protected",
         "Cookies and keys are stored locally and never shared. Cookie values are never logged."),
        ("file", "JSON / TXT supported", "Import cookies from a JSON file or Netscape TXT format."),
        ("sparkle", "AI analysis requires API access",
         "Connect Gemini AI with a Google account or API key for analysis features."),
    )

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("SectionCard")
        self.setMinimumWidth(0)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 18, 18, 18)
        layout.setSpacing(16)
        header = QHBoxLayout()
        header.setSpacing(10)
        header.addWidget(IconTile("shield", 36, 20))
        title = QLabel("Security & Connection Help")
        title.setObjectName("HelpPanelTitle")
        title.setWordWrap(True)
        header.addWidget(title, stretch=1)
        layout.addLayout(header)
        for index, (icon_name, heading, text) in enumerate(self.HELP_ITEMS):
            row = QHBoxLayout()
            row.setSpacing(12)
            row.addWidget(IconLabel(icon_name, 22, "#171717"), alignment=Qt.AlignmentFlag.AlignTop)
            texts = QVBoxLayout()
            texts.setSpacing(3)
            head = QLabel(heading)
            head.setObjectName("HelpItemTitle")
            head.setWordWrap(True)
            texts.addWidget(head)
            body = QLabel(text)
            body.setObjectName("HelpItemText")
            body.setWordWrap(True)
            texts.addWidget(body)
            row.addLayout(texts, stretch=1)
            layout.addLayout(row)
            if index < len(self.HELP_ITEMS) - 1:
                line = QFrame()
                line.setObjectName("HelpDivider")
                line.setFixedHeight(1)
                layout.addWidget(line)
        layout.addStretch()
        guide = QPushButton("  View Detailed Guide")
        guide.setObjectName("SecondaryButton")
        guide.setIcon(icon("info", size=15))
        guide.setFixedHeight(34)
        guide.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        guide.clicked.connect(self.show_detailed_guide)
        layout.addWidget(guide)

    def show_detailed_guide(self) -> None:
        QMessageBox.information(
            self,
            "Cookie Security Guide",
            "Each card accepts only its own platform's cookies (JSON, Netscape TXT or name=value; pairs). New cookies are "
            "tested once automatically; when Connected they are saved: the app encrypts the cookies with Windows DPAPI for your Windows user and clears the editor; "
            "cookie values are never shown again, logged, or written in plain text.\n\n"
            "Test sends one real request to the platform with your cookies and shows Connected, Expired, Invalid Cookies "
            "or Verification Required plus the verified account name. Network errors and rate limits keep the previous "
            "status. The Instagram cookies are also used by the Reel preview (WebView2) and Auto Import.\n\n"
            "Use only your own accounts. Clear removes a platform's saved cookies at once; no access "
            "restriction is bypassed.",
        )


SecurityHelpPanel = CookieSecurityPanel
