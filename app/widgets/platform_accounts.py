from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QCoreApplication, QSize, Qt, QThread, Signal
from PySide6.QtGui import QCursor
from PySide6.QtWidgets import (
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from app.instagram_session import CookieFormatError, clear_instagram_cookies, save_instagram_cookies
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
        "Sign in to instagram.com in your own browser, then use a trusted cookie exporter to export the instagram.com "
        "cookies as JSON or Netscape TXT (the 'sessionid' cookie is required). Import the file here and choose Save. "
        "The same session is used by the Instagram Reel preview and by Auto Import (Add Creator)."
    ),
    "tiktok": (
        "Sign in to tiktok.com in your own browser, then export the tiktok.com cookies as JSON or Netscape TXT "
        "('sessionid' or 'sid_tt' is required). Import the file here and choose Save."
    ),
    "youtube": (
        "Sign in to youtube.com in your own browser, then export the youtube.com cookies (google.com cookies are "
        "accepted too) as JSON or Netscape TXT. 'SID' or '__Secure-3PSID' is required. Google rotates these cookies; "
        "if the test says Expired, export fresh cookies from a browser window that stays signed in."
    ),
    "facebook": (
        "Sign in to facebook.com in your own browser, then export the facebook.com cookies as JSON or Netscape TXT "
        "('c_user' and 'xs' are required). Import the file here and choose Save."
    ),
}

# status -> (pill text, background, foreground)
STATUS_STYLES = {
    platform_sessions.ALIVE: ("● Connected", "#E5F4D5", "#3E6E1C"),
    platform_sessions.EXPIRED: ("● Expired", "#F8E2DE", "#B0392B"),
    platform_sessions.INVALID: ("● Invalid Cookies", "#FCEBD7", "#B4650F"),
    platform_sessions.VERIFICATION: ("● Verification Required", "#FFF4C2", "#8A6D00"),
    platform_sessions.NOT_CONNECTED: ("● Not Connected", "#F0EFE8", "#6E6E66"),
    platform_sessions.TESTING: ("● Testing…", "#E3EDFA", "#2D5FA8"),
    platform_sessions.SAVED: ("● Not Tested", "#F0EFE8", "#55554E"),
}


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


class PlatformAccountCard(QFrame):
    """Platform card: header + status pill, verified account + last test, expandable Credential Setup.

    Save validates and stores the cookies encrypted (DPAPI), then tests them. Test runs a real HTTPS check in a
    QThread. Cookie values are never shown again after Save (names and count only).
    """

    previewRequested = Signal(str)   # kept for API compatibility; no demo actions are wired to them
    downloadRequested = Signal(str)
    uploadRequested = Signal(str)
    expandedChanged = Signal(bool)
    testStarted = Signal(str)
    testFinished = Signal(str, object)

    WIDE_ROW_WIDTH = 450

    def __init__(self, spec: PlatformSpec, parent: QWidget | None = None):
        super().__init__(parent)
        self.spec = spec
        self._layout_mode = ""
        self._import_format = "json"
        self._thread: SessionTestThread | None = None
        self._notice = ""
        self.setObjectName("PlatformAccountCard")
        self.setMinimumWidth(0)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.setSpacing(9)
        layout.addLayout(self._build_header())
        self.face_meta = QLabel()
        self.face_meta.setObjectName("PlatformCardDescription")
        self.face_meta.setWordWrap(True)
        layout.addWidget(self.face_meta)
        self.controls = QWidget()
        self.controls_grid = QGridLayout(self.controls)
        self.controls_grid.setContentsMargins(0, 2, 0, 0)
        self.controls_grid.setHorizontalSpacing(8)
        self.controls_grid.setVerticalSpacing(8)
        self.credential_toggle = self._build_credential_toggle()
        self.action_buttons = self._build_action_buttons()
        layout.addWidget(self.controls)
        self.details = self._build_details()
        self.details.setVisible(False)
        layout.addWidget(self.details)
        self.refresh_status()
        self._reflow(self.width())

    # ------------------------------------------------------------------ build
    def _build_header(self) -> QHBoxLayout:
        header = QHBoxLayout()
        header.setSpacing(10)
        header.addWidget(PlatformBadge(self.spec))
        name = QLabel(self.spec.name)
        name.setObjectName("PlatformCardName")
        header.addWidget(name)
        header.addStretch()
        self.status = Pill("● Not Connected", "#F0EFE8", "#55554E")
        header.addWidget(self.status, alignment=Qt.AlignmentFlag.AlignVCenter)
        return header

    def _build_credential_toggle(self) -> QToolButton:
        toggle = QToolButton()
        toggle.setObjectName("CredentialToggle")
        toggle.setText("Credential Setup")
        toggle.setCheckable(True)
        toggle.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        toggle.setIcon(icon("chevron-right", size=14))
        toggle.setIconSize(QSize(14, 14))
        toggle.setFixedHeight(30)
        toggle.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        toggle.setToolTip("Show or hide the cookie editor, account status and Clear")
        toggle.toggled.connect(self.set_expanded)
        return toggle

    def _small_button(self, text: str, object_name: str, tooltip: str, slot) -> QPushButton:
        button = QPushButton(text)
        button.setObjectName(object_name)
        button.setFixedHeight(30)
        button.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        button.setToolTip(tooltip)
        button.clicked.connect(slot)
        return button

    def _build_action_buttons(self) -> QWidget:
        name = self.spec.name
        box = QWidget()
        row = QHBoxLayout(box)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(6)
        self.paste_button = self._small_button(
            "Paste Cookies", "CardButton",
            "Open the cookie editor and focus it; nothing is pasted automatically", self.focus_editor,
        )
        self.import_button = self._small_button(
            "Import File", "CardButton", f"Load your own {name} cookies (JSON or Netscape TXT) into the editor",
            self.import_cookies,
        )
        self.test_button = self._small_button(
            "Test", "CardButton", f"Check the saved {name} session with a real request (runs in the background)",
            self.test_connection,
        )
        self.save_button = self._small_button(
            "Save", "CardPrimaryButton", f"Validate and save the {name} cookies encrypted on this PC, then test them",
            self.save_cookies,
        )
        for button in (self.paste_button, self.import_button, self.test_button, self.save_button):
            row.addWidget(button)
        return box

    def _build_details(self) -> QFrame:
        area = QFrame()
        area.setObjectName("AccountInfoArea")
        layout = QVBoxLayout(area)
        layout.setContentsMargins(10, 9, 10, 10)
        layout.setSpacing(7)
        account_row = QHBoxLayout()
        account_row.setSpacing(8)
        account_row.addWidget(IconLabel("user", 24, "#77776F"), alignment=Qt.AlignmentFlag.AlignTop)
        labels = QVBoxLayout()
        labels.setSpacing(2)
        self.account_name = QLabel("No account connected")
        self.account_name.setStyleSheet("font-size:12px;font-weight:700;")
        labels.addWidget(self.account_name)
        self.account_details = QLabel()
        self.account_details.setWordWrap(True)
        self.account_details.setStyleSheet("font-size:10px;color:#77776F;")
        labels.addWidget(self.account_details)
        self.cookie_summary = QLabel()
        self.cookie_summary.setWordWrap(True)
        self.cookie_summary.setStyleSheet("font-size:10px;color:#77776F;")
        labels.addWidget(self.cookie_summary)
        self.last_updated = QLabel()
        self.last_updated.setWordWrap(True)
        self.last_updated.setStyleSheet("font-size:10px;color:#77776F;")
        labels.addWidget(self.last_updated)
        account_row.addLayout(labels, stretch=1)
        layout.addLayout(account_row)

        self.editor = QPlainTextEdit()
        self.editor.setObjectName("CookieEditor")
        self.editor.setPlaceholderText(
            f"Paste your own {self.spec.name} cookies (JSON, Netscape TXT or name=value; pairs). "
            "They are encrypted on Save and never shown again."
        )
        self.editor.setFixedHeight(76)
        self.editor.setLineWrapMode(QPlainTextEdit.LineWrapMode.WidgetWidth)
        self.editor.setTabChangesFocus(True)
        self.editor.textChanged.connect(self._editor_changed)
        layout.addWidget(self.editor)
        self.file_label = ElidedLabel("No file imported")
        self.file_label.setStyleSheet("font-size:10px;color:#77776F;")
        self.file_label.setVisible(False)
        layout.addWidget(self.file_label)
        bottom = QHBoxLayout()
        bottom.setSpacing(6)
        guide = QPushButton(f"How to get {self.spec.name} cookies?")
        guide.setObjectName("CookieGuideLink")
        guide.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        guide.clicked.connect(self.show_guide)
        bottom.addWidget(guide)
        bottom.addStretch()
        self.clear_button = self._small_button(
            "Clear", "CardButton", f"Remove the saved {self.spec.name} cookies from this app and clear the editor",
            self.clear_cookies,
        )
        bottom.addWidget(self.clear_button)
        layout.addLayout(bottom)
        return area

    # ------------------------------------------------------------------ status
    @property
    def is_testing(self) -> bool:
        return self._thread is not None  # cleared in _on_tested (the worker always emits `tested`)

    def _set_pill(self, status: str) -> None:
        text, background, foreground = STATUS_STYLES.get(status, STATUS_STYLES[platform_sessions.NOT_CONNECTED])
        self.status.setText(text)
        self.status.setStyleSheet(
            f"background:{background};color:{foreground};border-radius:9px;padding:3px 10px;font-size:11px;font-weight:600;"
        )

    def refresh_status(self, notice: str | None = None) -> None:
        """Show the stored status (+ an optional one-off notice such as a network error)."""
        if notice is not None:
            self._notice = notice
        result = platform_sessions.stored_result(self.spec.key)
        self._set_pill(platform_sessions.TESTING if self.is_testing else result.status)
        cookies = platform_sessions.load_cookies(self.spec.key)
        self.cookie_summary.setText(platform_sessions.masked_summary(cookies) if cookies else "No cookies saved")
        tested = platform_sessions.format_time(result.checked_at)
        self.last_updated.setText(f"Last tested: {tested}" if tested else "Last tested: Never")
        if result.status == platform_sessions.ALIVE:
            account = result.username or "Account verified"
            self.account_name.setText(account)
        elif result.status == platform_sessions.NOT_CONNECTED:
            self.account_name.setText("No account connected")
        else:
            self.account_name.setText(platform_sessions.STATUS_LABELS.get(result.status, ""))
        message = self._notice or result.message
        if self.is_testing:
            message = f"Testing the {self.spec.name} session…"
        self.account_details.setText(message)
        face = []
        if result.status == platform_sessions.ALIVE and result.username:
            face.append(f"Account: {result.username}")
        face.append(f"Last tested: {tested}" if tested else
                     ("Cookies saved — not tested yet" if cookies else f"Add your {self.spec.name} cookies to connect."))
        if self._notice:
            face.append(self._notice)
        self.face_meta.setText("  ·  ".join(face))

    # ------------------------------------------------------------------ behaviour
    @property
    def is_expanded(self) -> bool:
        return self.details.isVisible() or self.credential_toggle.isChecked()

    def set_expanded(self, expanded: bool) -> None:
        if self.credential_toggle.isChecked() != expanded:
            self.credential_toggle.blockSignals(True)
            self.credential_toggle.setChecked(expanded)
            self.credential_toggle.blockSignals(False)
        self.credential_toggle.setIcon(icon("chevron-down" if expanded else "chevron-right", size=14))
        self.details.setVisible(expanded)
        self.expandedChanged.emit(expanded)

    def focus_editor(self) -> None:
        self._import_format = "json"
        self.set_expanded(True)
        self.editor.setFocus(Qt.FocusReason.ShortcutFocusReason)

    def _editor_changed(self) -> None:
        self._import_format = "json" if self.editor.toPlainText().lstrip().startswith(("[", "{")) else "netscape"

    def import_cookies(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            f"Import {self.spec.name} Cookies",
            "",
            "Cookie Files (*.json *.txt);;JSON Files (*.json);;Netscape TXT Files (*.txt)",
        )
        if not path:
            return
        file_path = Path(path)
        try:
            if file_path.stat().st_size > 2 * 1024 * 1024:
                QMessageBox.warning(self, "File Too Large", "Choose a cookie file smaller than 2 MB.")
                return
            text = file_path.read_text(encoding="utf-8")
        except (OSError, UnicodeError):
            QMessageBox.warning(self, "Import Failed", "The selected file could not be read as UTF-8 text. No data was imported.")
            return
        self.load_cookie_text(text, file_path.name)

    def load_cookie_text(self, text: str, file_name: str = "") -> None:
        """Put cookie text into the editor (not saved until Save)."""
        self.set_expanded(True)
        self.editor.blockSignals(True)
        self.editor.setPlainText(text)
        self.editor.document().clearUndoRedoStacks()
        self.editor.blockSignals(False)
        self._editor_changed()
        if file_name:
            self.file_label.setText(f"{file_name} — loaded, choose Save to store it encrypted")
            self.file_label.setVisible(True)

    def save_cookies(self) -> None:
        text = self.editor.toPlainText().strip()
        if not text:
            self.set_expanded(True)
            QMessageBox.warning(self, "Nothing to Save", f"Paste or import your own {self.spec.name} cookies first.")
            return
        try:
            platform_sessions.parse_cookies(self.spec.key, text)
        except platform_sessions.CookieParseError as error:
            self._set_pill(platform_sessions.INVALID)
            self.account_name.setText("Invalid Cookies")
            kept = " Your previously saved cookies were kept." if platform_sessions.has_cookies(self.spec.key) else ""
            self.account_details.setText(f"{error}{kept}")
            QMessageBox.warning(self, f"Invalid {self.spec.name} Cookies", f"{error}\n\nNothing was saved.{kept}")
            return
        if self.spec.key == "instagram":
            try:  # the Reel preview's WebView2 session gets the same cookies (in memory until the browser exists)
                save_instagram_cookies(text, self._import_format)
            except CookieFormatError:
                pass
        try:
            cookies = platform_sessions.save_cookies(self.spec.key, text)
        except (platform_sessions.CookieParseError, CookieFormatError, OSError) as error:
            QMessageBox.warning(self, f"{self.spec.name} Cookies Not Saved", str(error))
            return
        self._discard_editor()
        self.refresh_status(f"Saved {len(cookies)} cookies (encrypted).")
        self.test_connection()

    def _discard_editor(self) -> None:
        self.editor.blockSignals(True)
        self.editor.clear()
        self.editor.document().clearUndoRedoStacks()
        self.editor.blockSignals(False)
        self._import_format = "json"
        self.file_label.setVisible(False)

    def clear_cookies(self) -> None:
        extra = (" This also signs the embedded Reel preview and Auto Import out of Instagram."
                 if self.spec.key == "instagram" else "")
        answer = QMessageBox.question(
            self,
            f"Clear {self.spec.name} Cookies",
            f"Remove the saved {self.spec.name} cookies from Creator Manager Pro and clear the editor?{extra} "
            "Your browser and other app data are not affected.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        if self.spec.key == "instagram":
            clear_instagram_cookies()
        platform_sessions.clear_cookies(self.spec.key)
        self._discard_editor()
        self.refresh_status("")

    def test_connection(self) -> bool:
        """Start a background session check. Returns False when nothing was started."""
        if self.is_testing:
            return False
        if not platform_sessions.has_cookies(self.spec.key):
            self.refresh_status(f"Save your {self.spec.name} cookies first.")
            self.testFinished.emit(self.spec.key, platform_sessions.CheckResult(platform_sessions.NOT_CONNECTED))
            return False
        self._notice = ""
        thread = SessionTestThread(self.spec.key)
        global _QUIT_HOOKED
        app = QCoreApplication.instance()
        if app is not None and not _QUIT_HOOKED:
            app.aboutToQuit.connect(_wait_for_running_tests)
            _QUIT_HOOKED = True
        _RUNNING_THREADS.add(thread)
        thread.tested.connect(self._on_tested)
        thread.finished.connect(lambda t=thread: _RUNNING_THREADS.discard(t))
        thread.finished.connect(thread.deleteLater)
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
        self.test_button.setEnabled(True)
        if result.status == platform_sessions.UNREACHABLE:
            self.refresh_status(result.message)  # previous status stays; never marked Expired
        else:
            self.refresh_status("")
        self.testFinished.emit(self.spec.key, result)

    def show_guide(self) -> None:
        QMessageBox.information(
            self,
            f"{self.spec.name} Cookie Guide",
            GUIDES[self.spec.key] + "\n\nCookies grant access to your account: use only your own accounts, never share "
            "an export, and delete the exported file after saving. Saved cookies are encrypted for your Windows user "
            "and are never shown again; use Clear to remove them.",
        )

    def _reflow(self, width: int) -> None:
        mode = "row" if width >= self.WIDE_ROW_WIDTH else "stacked"
        if mode == self._layout_mode:
            return
        self._layout_mode = mode
        self.controls_grid.removeWidget(self.credential_toggle)
        self.controls_grid.removeWidget(self.action_buttons)
        if mode == "row":
            self.controls_grid.addWidget(self.credential_toggle, 0, 0, alignment=Qt.AlignmentFlag.AlignLeft)
            self.controls_grid.addWidget(self.action_buttons, 0, 1, alignment=Qt.AlignmentFlag.AlignRight)
            self.controls_grid.setColumnStretch(0, 1)
            self.controls_grid.setColumnStretch(1, 0)
        else:
            self.controls_grid.addWidget(self.credential_toggle, 0, 0, alignment=Qt.AlignmentFlag.AlignLeft)
            self.controls_grid.addWidget(self.action_buttons, 1, 0, alignment=Qt.AlignmentFlag.AlignLeft)
            self.controls_grid.setColumnStretch(0, 1)
            self.controls_grid.setColumnStretch(1, 0)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._reflow(self.width())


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
            "Each card accepts only its own platform's cookies (JSON, Netscape TXT or name=value; pairs). Save checks the "
            "required login cookies, encrypts the cookies with Windows DPAPI for your Windows user and clears the editor; "
            "cookie values are never shown again, logged, or written in plain text.\n\n"
            "Test sends one real request to the platform with your cookies and shows Connected, Expired, Invalid Cookies "
            "or Verification Required plus the verified account name. Network errors and rate limits keep the previous "
            "status. The Instagram cookies are also used by the Reel preview (WebView2) and Auto Import.\n\n"
            "Use only your own accounts. Clear removes a platform's saved cookies after confirmation; no access "
            "restriction is bypassed.",
        )


SecurityHelpPanel = CookieSecurityPanel
