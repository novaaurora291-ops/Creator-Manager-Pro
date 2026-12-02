import json
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QDate, QSize, Qt, Signal
from PySide6.QtGui import QCursor
from PySide6.QtWidgets import (
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QMenu,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from app.instagram_session import (
    CookieFormatError,
    clear_instagram_cookies,
    instagram_cookies_updated,
    instagram_session,
    save_instagram_cookies,
)
from app.resources.icons import icon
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


class PlatformAccountCard(QFrame):
    """Compact platform card: header, status, description and an expandable Credential Setup.

    Preview / Download / Upload buttons were removed from the card face (2026-12-03 redesign);
    the actions are still available from the card's right-click menu and the signals are unchanged.
    """

    previewRequested = Signal(str)
    downloadRequested = Signal(str)
    uploadRequested = Signal(str)
    expandedChanged = Signal(bool)

    WIDE_ROW_WIDTH = 450

    def __init__(self, spec: PlatformSpec, parent: QWidget | None = None):
        super().__init__(parent)
        self.spec = spec
        self._layout_mode = ""
        self._import_format = "json"
        self.setObjectName("PlatformAccountCard")
        self.setMinimumWidth(0)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.customContextMenuRequested.connect(self._show_actions_menu)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.setSpacing(9)
        layout.addLayout(self._build_header())
        description = QLabel(
            f"Add {self.spec.name} cookies for authorized previews, downloads, and uploads."
        )
        description.setObjectName("PlatformCardDescription")
        description.setWordWrap(True)
        layout.addWidget(description)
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
        self._refresh_instagram_status()
        if self.spec.key == "instagram":
            instagram_session().sessionChanged.connect(self._refresh_instagram_status)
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
        self.status = Pill("● Not connected", "#F0EFE8", "#55554E")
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
        real = self.spec.key == "instagram"
        box = QWidget()
        row = QHBoxLayout(box)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(6)
        self.paste_button = self._small_button(
            "Paste Cookies", "CardButton",
            "Open the cookie editor and focus it; nothing is pasted automatically", self.focus_editor,
        )
        self.import_button = self._small_button(
            "Import File", "CardButton",
            "Import your own Instagram JSON or Netscape TXT cookies" if real else "Demo-only local JSON or Netscape TXT preview",
            self.import_cookies,
        )
        self.test_button = self._small_button(
            "Test", "CardButton",
            "Open a real Reel in Video Manager to verify the Instagram session" if real else "Demo only — no network request is made",
            self.test_connection,
        )
        self.save_button = self._small_button(
            "Save", "CardPrimaryButton",
            "Import cookies into the persistent WebView2 session" if real else "Demo only — input is discarded and never stored",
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
        self.account_details = QLabel("Account details are unavailable in demo mode.")
        self.account_details.setWordWrap(True)
        self.account_details.setStyleSheet("font-size:10px;color:#77776F;")
        labels.addWidget(self.account_details)
        self.last_updated = QLabel("Last updated: Never (demo)")
        self.last_updated.setWordWrap(True)
        self.last_updated.setStyleSheet("font-size:10px;color:#77776F;")
        labels.addWidget(self.last_updated)
        account_row.addLayout(labels, stretch=1)
        layout.addLayout(account_row)

        self.editor = QPlainTextEdit()
        self.editor.setObjectName("CookieEditor")
        self.editor.setPlaceholderText(
            "Paste your own Instagram cookies (JSON or Netscape TXT). Never share this session data."
            if self.spec.key == "instagram"
            else f"Demo only — paste non-sensitive {self.spec.name} sample cookies (JSON). Never use real credentials."
        )
        self.editor.setFixedHeight(76)
        self.editor.setLineWrapMode(QPlainTextEdit.LineWrapMode.WidgetWidth)
        self.editor.setTabChangesFocus(True)
        self.editor.textChanged.connect(self._editor_changed)
        layout.addWidget(self.editor)
        self.file_label = ElidedLabel("No file imported" if self.spec.key == "instagram" else "No file imported (demo preview)")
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
            "Clear", "CardButton",
            "Clear this app's Instagram WebView2 session and the editor" if self.spec.key == "instagram" else "Clear the demo editor",
            self.clear_cookies,
        )
        bottom.addWidget(self.clear_button)
        layout.addLayout(bottom)
        return area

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

    def _show_actions_menu(self, position) -> None:
        menu = QMenu(self)
        for text, signal in (
            ("Preview", self.previewRequested),
            ("Download", self.downloadRequested),
            ("Upload", self.uploadRequested),
        ):
            action = menu.addAction(text)
            action.triggered.connect(lambda checked=False, emitter=signal: emitter.emit(self.spec.key))
        menu.exec(self.mapToGlobal(position))

    def _refresh_instagram_status(self, _state: str = "") -> None:
        if self.spec.key != "instagram":
            return
        state = instagram_session().state
        presentation = {
            "cookies_imported": (
                "● Cookies imported",
                "Cookies imported — login not verified",
                "Open a real Reel to verify this WebView2 session. No cookie values are shown.",
                "#EFF6DC",
                "#587A28",
            ),
            "login_verified": (
                "● Connected",
                "Instagram login verified",
                "WebView2 accepted the saved session in the current preview.",
                "#E5F4D5",
                "#3E6E1C",
            ),
            "session_expired": (
                "● Session expired",
                "Instagram session expired",
                "Import fresh authorized cookies, then refresh the Reel.",
                "#F8E8E2",
                "#A34D42",
            ),
            "not_connected": (
                "● Not connected",
                "No Instagram cookies imported",
                "Import your own cookies or open a Reel to check the existing WebView2 session.",
                "#F0EFE8",
                "#8B5A50",
            ),
        }
        status, name, details, background, foreground = presentation[state]
        self.status.setText(status)
        self.status.setStyleSheet(f"background:{background};color:{foreground};border-radius:9px;padding:3px 10px;font-size:11px;font-weight:600;")
        self.account_name.setText(name)
        self.account_details.setText(details)
        updated = instagram_cookies_updated()
        self.last_updated.setText(f"Cookies imported: {updated}" if updated else "Cookies imported: Never")

    def focus_editor(self) -> None:
        self._import_format = "json"
        self.set_expanded(True)
        self.editor.setFocus(Qt.FocusReason.ShortcutFocusReason)

    def _editor_changed(self) -> None:
        self._import_format = "json" if self.editor.toPlainText().lstrip().startswith(("[", "{")) else "netscape"

    def import_cookies(self) -> None:
        real_session = self.spec.key == "instagram"
        path, _ = QFileDialog.getOpenFileName(
            self,
            f"Import {self.spec.name} Cookies" if real_session else f"Demo Import {self.spec.name} Cookies",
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
        self.set_expanded(True)
        self.editor.blockSignals(True)
        self.editor.setPlainText(text)
        self.editor.document().clearUndoRedoStacks()
        self.editor.blockSignals(False)
        self._import_format = "netscape" if file_path.suffix.lower() == ".txt" else "json"
        self.file_label.setText(f"{file_path.name} — ready to save" if real_session else f"Demo preview: {file_path.name} — not saved")
        self.file_label.setVisible(True)
        if real_session:
            QMessageBox.information(
                self,
                "Instagram Cookies Imported",
                f"{file_path.name} was loaded into the editor. Review it locally, then choose Save to add the cookies to the Instagram preview profile.",
            )
        else:
            QMessageBox.information(
                self,
                "Demo Import Preview",
                f"{file_path.name} was loaded into the transient demo editor. No data was uploaded, saved, or used for authentication.",
            )

    def save_cookies(self) -> None:
        text = self.editor.toPlainText().strip()
        if not text:
            message = "Paste or import your own Instagram cookies first." if self.spec.key == "instagram" else "Paste or import non-sensitive demo cookies first."
            self.set_expanded(True)
            QMessageBox.warning(self, "Nothing to Save", message)
            return
        if self.spec.key == "instagram":
            try:
                count = save_instagram_cookies(text, self._import_format)
            except CookieFormatError as error:
                QMessageBox.warning(self, "Invalid Instagram Cookies", str(error))
                return
            from app.services import instagram_auth

            try:  # same cookies, encrypted, for Auto Import (Add Creator)
                instagram_auth.save_cookies(text)
                auto_import_note = " Auto Import (Add Creator) will use this session too."
            except (CookieFormatError, OSError):
                auto_import_note = " These cookies have no sessionid, so Auto Import keeps using the public route."
            self._discard_editor()
            self._refresh_instagram_status()
            QMessageBox.information(
                self,
                "Instagram Cookies Imported",
                f"{count} cookies were submitted to the persistent WebView2 session. Login is not verified yet. "
                "The editor and its undo history were cleared. Open a real Reel in Video Manager to verify the session and playback."
                + auto_import_note,
            )
            return
        if self._import_format == "json":
            try:
                json.loads(text)
            except (json.JSONDecodeError, ValueError):
                QMessageBox.warning(self, "Invalid Demo JSON", "The JSON preview is invalid. No data was saved; you can correct it and try again.")
                return
        self._discard_editor()
        self.last_updated.setText(f"Last updated: {QDate.currentDate().toString('dd MMM yyyy')} (demo)")
        QMessageBox.information(
            self,
            "Demo Save",
            "Demo only: no cookies or account credentials were saved or transmitted. The input was discarded and the connection remains Not Connected.",
        )

    def _discard_editor(self) -> None:
        self.editor.blockSignals(True)
        self.editor.clear()
        self.editor.document().clearUndoRedoStacks()
        self.editor.blockSignals(False)
        self._import_format = "json"
        self.file_label.setVisible(False)

    def clear_cookies(self) -> None:
        if self.spec.key == "instagram":
            answer = QMessageBox.question(
                self,
                "Clear Instagram Session",
                "Clear all cookies in Creator Manager Pro's WebView2 session and clear the editor? "
                "This signs the embedded preview out of Instagram. It does not affect Microsoft Edge, saved videos, or other application records.",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if answer != QMessageBox.StandardButton.Yes:
                return
            clear_instagram_cookies()
            from app.services import instagram_auth

            instagram_auth.clear()
            self._discard_editor()
            self._refresh_instagram_status()
            return
        self._discard_editor()
        self.last_updated.setText("Last updated: Never (demo)")

    def test_connection(self) -> None:
        if self.spec.key == "instagram":
            QMessageBox.information(
                self,
                "Verify Instagram Session",
                "Open a video with a real Instagram Reel URL in Video Manager. "
                "The embedded preview will show whether Instagram accepts the saved session and permits playback.",
            )
            return
        QMessageBox.information(
            self,
            f"Demo {self.spec.name} Connection Test",
            "Demo only: no network request was made and no connection was established. The status remains Not Connected.",
        )

    def show_guide(self) -> None:
        if self.spec.key == "instagram":
            QMessageBox.information(
                self,
                "Instagram Cookie Guide",
                "Sign in to Instagram in your own browser, then use a trusted cookie exporter to export only instagram.com cookies as JSON or Netscape TXT. Import the file here and choose Save.\n\n"
                "Cookies grant access to your account. Never share an export, and use Clear when finished. "
                "Qt WebView imports only domain, name and value; expiry, path, HttpOnly, Secure and SameSite attributes are not preserved. "
                "If the session expires, export fresh cookies. This app does not bypass Instagram login or access restrictions.",
            )
            return
        QMessageBox.information(
            self,
            f"{self.spec.name} Cookie Guide — Demo",
            "For this UI phase, use only non-sensitive sample JSON or Netscape TXT data.\n\n"
            "Future integrations will be limited to accounts you own and are authorized to access. "
            "Do not paste real authentication cookies into this demo. Save discards the editor contents; Clear removes them immediately.",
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
            "Instagram Cookie Security Guide",
            "The Instagram preview and Settings share one persistent native Edge WebView2 session. Only instagram.com cookies are accepted by the importer. "
            "Save clears the editor and its undo history; cookie values are never written to application logs or settings.\n\n"
            "Qt WebView imports only domain, name and value, so some exported sessions require fresh verification. "
            "Protect the WebView2 profile and your operating-system account. Clear removes this app's WebView2 cookies after confirmation. "
            "Expired or private content still requires Instagram authorization; no access restriction is bypassed.",
        )


SecurityHelpPanel = CookieSecurityPanel
