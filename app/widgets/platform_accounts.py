import json
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QDate, Qt, Signal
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
    previewRequested = Signal(str)
    downloadRequested = Signal(str)
    uploadRequested = Signal(str)

    def __init__(self, spec: PlatformSpec, parent: QWidget | None = None):
        super().__init__(parent)
        self.spec = spec
        self._layout_mode = ""
        self._import_format = "json"
        self.setObjectName("PlatformAccountCard")
        self.setMinimumWidth(0)
        self.grid = QGridLayout(self)
        self.grid.setContentsMargins(14, 12, 14, 12)
        self.grid.setHorizontalSpacing(12)
        self.grid.setVerticalSpacing(12)
        self.platform_info = self._build_platform_info()
        self.cookie_editor = self._build_cookie_editor()
        self.account_area = self._build_account_area()
        self._refresh_instagram_status()
        if self.spec.key == "instagram":
            instagram_session().sessionChanged.connect(self._refresh_instagram_status)
        self._reflow(self.width())

    def _build_platform_info(self) -> QWidget:
        widget = QWidget()
        layout = QVBoxLayout(widget)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(9)
        header = QHBoxLayout()
        header.setSpacing(10)
        header.addWidget(PlatformBadge(self.spec))
        name = QLabel(self.spec.name)
        name.setStyleSheet("font-size:17px;font-weight:700;")
        header.addWidget(name)
        header.addStretch()
        layout.addLayout(header)
        description_text = (
            "Add your own Instagram session cookies for authorized embedded Reel previews. Downloads and uploads remain demo actions."
            if self.spec.key == "instagram"
            else f"Add {self.spec.name} cookies to enable future authorized video previews and downloading."
        )
        description = QLabel(description_text)
        description.setWordWrap(True)
        description.setStyleSheet("font-size:11px;color:#77776F;")
        layout.addWidget(description)
        capabilities = QHBoxLayout()
        capabilities.setSpacing(6)
        for text, icon_name, signal in (
            ("Preview", "play", self.previewRequested),
            ("Download", "download", self.downloadRequested),
            ("Upload", "upload", self.uploadRequested),
        ):
            button = QPushButton(text)
            button.setObjectName("PlatformCapabilityButton")
            button.setIcon(icon(icon_name, size=13))
            button.setFixedHeight(28)
            button.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
            tooltip = (
                "Select a real Instagram Reel in Video Manager to use the embedded preview"
                if self.spec.key == "instagram" and text == "Preview"
                else f"Demo-only {text.lower()} action for {self.spec.name}"
            )
            button.setToolTip(tooltip)
            button.clicked.connect(lambda checked=False, emitter=signal: emitter.emit(self.spec.key))
            capabilities.addWidget(button)
        capabilities.addStretch()
        layout.addLayout(capabilities)
        layout.addStretch()
        return widget

    def _build_cookie_editor(self) -> QWidget:
        widget = QWidget()
        widget.setMinimumWidth(0)
        layout = QVBoxLayout(widget)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(7)
        buttons = QHBoxLayout()
        buttons.setSpacing(7)
        paste = QPushButton("  Paste Cookies (JSON)")
        paste.setObjectName("PasteCookiesButton")
        paste.setFixedHeight(30)
        paste.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        paste.setToolTip(
            "Focus the Instagram cookie editor; nothing is pasted automatically"
            if self.spec.key == "instagram"
            else "Focus the transient demo editor; nothing is pasted automatically"
        )
        paste.clicked.connect(self.focus_editor)
        buttons.addWidget(paste)
        import_button = QPushButton("  Import from File")
        import_button.setObjectName("SecondaryButton")
        import_button.setFixedHeight(30)
        import_button.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        import_button.setToolTip(
            "Import your own Instagram JSON or Netscape TXT cookies"
            if self.spec.key == "instagram"
            else "Demo-only local JSON or Netscape TXT preview"
        )
        import_button.clicked.connect(self.import_cookies)
        buttons.addWidget(import_button)
        buttons.addStretch()
        layout.addLayout(buttons)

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
        guide = QPushButton(f"How to get {self.spec.name} cookies?")
        guide.setObjectName("CookieGuideLink")
        guide.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        guide.clicked.connect(self.show_guide)
        layout.addWidget(guide, alignment=Qt.AlignmentFlag.AlignLeft)
        return widget

    def _build_account_area(self) -> QFrame:
        area = QFrame()
        area.setObjectName("AccountInfoArea")
        area.setMinimumWidth(0)
        layout = QVBoxLayout(area)
        layout.setContentsMargins(10, 9, 10, 9)
        layout.setSpacing(7)
        status_row = QHBoxLayout()
        caption = QLabel("Connection Status")
        caption.setStyleSheet("font-size:10px;color:#66665E;")
        status_row.addWidget(caption)
        status_row.addStretch()
        self.status = Pill("● Not Connected", "#F0EFE8", "#8B5A50")
        status_row.addWidget(self.status)
        layout.addLayout(status_row)
        account_row = QHBoxLayout()
        account_row.setSpacing(8)
        account_row.addWidget(IconLabel("user", 28, "#77776F"))
        labels = QVBoxLayout()
        labels.setSpacing(2)
        self.account_name = QLabel("No account connected")
        self.account_name.setStyleSheet("font-size:12px;font-weight:700;")
        labels.addWidget(self.account_name)
        self.account_details = QLabel("Account details are unavailable in demo mode.")
        self.account_details.setWordWrap(True)
        self.account_details.setStyleSheet("font-size:10px;color:#77776F;")
        labels.addWidget(self.account_details)
        account_row.addLayout(labels, stretch=1)
        layout.addLayout(account_row)
        self.last_updated = QLabel("Last updated: Never (demo)")
        self.last_updated.setWordWrap(True)
        self.last_updated.setStyleSheet("font-size:10px;color:#77776F;")
        layout.addWidget(self.last_updated)
        layout.addStretch()
        buttons = QHBoxLayout()
        buttons.setSpacing(7)
        self.test_button = QPushButton(" Test")
        self.test_button.setObjectName("SecondaryButton")
        self.test_button.setFixedHeight(30)
        self.test_button.setToolTip(
            "Open a real Reel in Video Manager to verify the Instagram session"
            if self.spec.key == "instagram"
            else "Demo only — no network request is made"
        )
        self.test_button.clicked.connect(self.test_connection)
        buttons.addWidget(self.test_button)
        clear = QPushButton(" Clear")
        clear.setObjectName("SecondaryButton")
        clear.setFixedHeight(30)
        clear.clicked.connect(self.clear_cookies)
        buttons.addWidget(clear)
        save = QPushButton(" Save")
        save.setObjectName("PrimaryButton")
        save.setFixedHeight(30)
        save.setToolTip(
            "Import cookies into the persistent WebView2 session"
            if self.spec.key == "instagram"
            else "Demo only — input is discarded and never stored"
        )
        save.clicked.connect(self.save_cookies)
        buttons.addWidget(save)
        layout.addLayout(buttons)
        return area

    def _refresh_instagram_status(self, _state: str = "") -> None:
        if self.spec.key != "instagram":
            return
        state = instagram_session().state
        presentation = {
            "cookies_imported": (
                "● Cookies Imported",
                "Cookies imported — login not verified",
                "Open a real Reel to verify this WebView2 session. No cookie values are shown.",
                "#EFF6DC",
                "#587A28",
            ),
            "login_verified": (
                "● Login Verified",
                "Instagram login verified",
                "WebView2 accepted the saved session in the current preview.",
                "#E5F4D5",
                "#3E6E1C",
            ),
            "session_expired": (
                "● Session Expired",
                "Instagram session expired",
                "Import fresh authorized cookies, then refresh the Reel.",
                "#F8E8E2",
                "#A34D42",
            ),
            "not_connected": (
                "● Not Connected",
                "No Instagram cookies imported",
                "Import your own cookies or open a Reel to check the existing WebView2 session.",
                "#F0EFE8",
                "#8B5A50",
            ),
        }
        status, name, details, background, foreground = presentation[state]
        self.status.setText(status)
        self.status.setStyleSheet(f"background:{background};color:{foreground};border-radius:7px;padding:3px 8px;font-size:10px;font-weight:600;")
        self.account_name.setText(name)
        self.account_details.setText(details)
        updated = instagram_cookies_updated()
        self.last_updated.setText(f"Cookies imported: {updated}" if updated else "Cookies imported: Never")

    def focus_editor(self) -> None:
        self._import_format = "json"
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
            QMessageBox.warning(self, "Nothing to Save", message)
            return
        if self.spec.key == "instagram":
            try:
                count = save_instagram_cookies(text, self._import_format)
            except CookieFormatError as error:
                QMessageBox.warning(self, "Invalid Instagram Cookies", str(error))
                return
            self._discard_editor()
            self._refresh_instagram_status()
            QMessageBox.information(
                self,
                "Instagram Cookies Imported",
                f"{count} cookies were submitted to the persistent WebView2 session. Login is not verified yet. "
                "The editor and its undo history were cleared. Open a real Reel in Video Manager to verify the session and playback.",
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
        mode = "wide" if width >= 940 else "compact"
        if mode == self._layout_mode:
            return
        self._layout_mode = mode
        for widget in (self.platform_info, self.cookie_editor, self.account_area):
            self.grid.removeWidget(widget)
        if mode == "wide":
            self.platform_info.setFixedWidth(240)
            self.account_area.setFixedWidth(250)
            self.grid.addWidget(self.platform_info, 0, 0)
            self.grid.addWidget(self.cookie_editor, 0, 1)
            self.grid.addWidget(self.account_area, 0, 2)
            self.grid.setColumnStretch(0, 0)
            self.grid.setColumnStretch(1, 1)
            self.grid.setColumnStretch(2, 0)
        else:
            for widget in (self.platform_info, self.account_area):
                widget.setMinimumWidth(0)
                widget.setMaximumWidth(16777215)
            self.grid.addWidget(self.platform_info, 0, 0)
            self.grid.addWidget(self.account_area, 0, 1)
            self.grid.addWidget(self.cookie_editor, 1, 0, 1, 2)
            self.grid.setColumnStretch(0, 1)
            self.grid.setColumnStretch(1, 1)
            self.grid.setColumnStretch(2, 0)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._reflow(self.width())


class CookieSecurityPanel(QFrame):
    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("SectionCard")
        self.setMinimumWidth(0)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(13)
        header = QHBoxLayout()
        header.setSpacing(9)
        header.addWidget(IconTile("check-circle", 36, 20))
        title = QLabel("Cookie Security & Information")
        title.setWordWrap(True)
        title.setStyleSheet("font-size:17px;font-weight:700;")
        header.addWidget(title)
        layout.addLayout(header)
        description = QLabel("Instagram cookies authorize embedded Reel previews. Other platform account fields remain demo-only.")
        description.setWordWrap(True)
        description.setStyleSheet("font-size:11px;color:#66665E;")
        layout.addWidget(description)
        notice = QFrame()
        notice.setObjectName("CookieSecurityNotice")
        notice_layout = QHBoxLayout(notice)
        notice_layout.setContentsMargins(11, 10, 11, 10)
        notice_layout.setSpacing(9)
        notice_layout.addWidget(IconLabel("check-circle", 20, "#3486A0"), alignment=Qt.AlignmentFlag.AlignTop)
        warning = QLabel(
            "Import cookies only for your own account. Edge WebView2 stores the session in its local persistent profile; "
            "the app never logs cookie values. Protect cookie exports, the WebView2 profile, and screenshots."
        )
        warning.setWordWrap(True)
        warning.setStyleSheet("font-size:11px;color:#36677B;")
        notice_layout.addWidget(warning, stretch=1)
        layout.addWidget(notice)
        self._section(layout, "Supported Cookie Formats")
        for text in ("JSON format (recommended)", "Netscape format (.txt)"):
            row = QHBoxLayout()
            row.setSpacing(7)
            row.addWidget(IconLabel("check-circle", 16, "#7AA432"))
            label = QLabel(text)
            label.setStyleSheet("font-size:11px;")
            row.addWidget(label)
            row.addStretch()
            layout.addLayout(row)
        self._section(layout, "How to Use Instagram Preview")
        steps = (
            "Use only your own authorized Instagram account.",
            "Export instagram.com cookies as JSON or Netscape TXT.",
            "Import the local file or paste its contents, then Save.",
            "Select a video with a real Instagram Reel URL in Video Manager.",
            "Use Clear in Platform Accounts to remove the saved session.",
        )
        for index, text in enumerate(steps, start=1):
            row = QHBoxLayout()
            row.setSpacing(8)
            number = QLabel(str(index))
            number.setAlignment(Qt.AlignmentFlag.AlignCenter)
            number.setFixedSize(20, 20)
            number.setStyleSheet("background:#D7FF59;border-radius:10px;font-size:10px;font-weight:700;")
            row.addWidget(number, alignment=Qt.AlignmentFlag.AlignTop)
            label = QLabel(text)
            label.setWordWrap(True)
            label.setStyleSheet("font-size:11px;")
            row.addWidget(label, stretch=1)
            layout.addLayout(row)
        guide = QPushButton("  View Detailed Guide")
        guide.setObjectName("SecondaryButton")
        guide.setFixedHeight(34)
        guide.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        guide.clicked.connect(self.show_detailed_guide)
        layout.addWidget(guide)
        layout.addStretch()

    @staticmethod
    def _section(layout: QVBoxLayout, title: str) -> None:
        label = QLabel(title)
        label.setStyleSheet("font-size:13px;font-weight:700;")
        layout.addWidget(label)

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
