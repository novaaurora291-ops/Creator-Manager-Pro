"""Gemini AI card for Settings > Platform Accounts — two independent modes.

- Gemini API: API key (verified with a real request, DPAPI-encrypted), model selection, Test, Save, Disconnect.
- Gemini Web Chat: Sign in opens a dedicated browser window (app-only profile, manual Google login), session is
  reused after restart; Test Connection, Re-login and Logout. See app/services/gemini_web.py.
"Preferred AI Mode" decides which one creator analysis uses. Each mode keeps its own settings.
"""

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, QThread, QUrl, Signal
from PySide6.QtGui import QColor, QCursor, QDesktopServices, QLinearGradient, QPainter, QPainterPath
from PySide6.QtWidgets import (
    QAbstractButton,
    QComboBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from app import theme
from app import gemini_config
from app.resources.icons import icon
from app.widgets.common import IconLabel, Pill


class ToggleSwitch(QAbstractButton):
    """Lime-green on/off switch (checkable)."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setCheckable(True)
        self.setFixedSize(42, 24)
        self.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))

    def sizeHint(self) -> QSize:
        return QSize(42, 24)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        track = QRectF(0.5, 0.5, self.width() - 1, self.height() - 1)
        on = self.isChecked()
        painter.setPen(QColor(theme.c("#9CCB2E")) if on else QColor(theme.c("#D8D8D0")))
        painter.setBrush(QColor(theme.c("#A7E526")) if on else QColor(theme.c("#E8E8E0")))
        painter.drawRoundedRect(track, track.height() / 2, track.height() / 2)
        diameter = self.height() - 6
        x = self.width() - diameter - 3 if on else 3
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("#FFFFFF"))
        painter.drawEllipse(QRectF(x, 3, diameter, diameter))


class GeminiLogo(QWidget):
    """Four-point gradient star drawn in code (no binary assets)."""

    def __init__(self, size: int = 46, parent: QWidget | None = None):
        super().__init__(parent)
        self.setFixedSize(size, size)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        c = QPointF(w / 2, h / 2)
        path = QPainterPath(QPointF(w / 2, 0))
        path.quadTo(c, QPointF(w, h / 2))
        path.quadTo(c, QPointF(w / 2, h))
        path.quadTo(c, QPointF(0, h / 2))
        path.quadTo(c, QPointF(w / 2, 0))
        gradient = QLinearGradient(0, h, w, 0)
        gradient.setColorAt(0.0, QColor("#4F7DF3"))
        gradient.setColorAt(0.55, QColor("#7B6CF0"))
        gradient.setColorAt(1.0, QColor("#E46FB1"))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(gradient)
        painter.drawPath(path)


class _WebThread(QThread):
    """Runs a Gemini Web Chat action off the GUI thread: check | login | logout."""

    done = Signal(str, bool, str)  # action, signed_in, message

    def __init__(self, action: str, parent=None):
        super().__init__(parent)
        self.action = action

    def run(self) -> None:
        from app.services import gemini_web

        try:
            if self.action == "logout":
                gemini_web.logout()
                self.done.emit(self.action, False, "Signed out. The app's Gemini browser profile was deleted.")
                return
            if self.action == "login":
                gemini_web.wait_for_login_window()
            signed_in, account = gemini_web.check_session()
            if signed_in:
                self.done.emit(self.action, True, f"Signed in{(' as ' + account) if account else ''}. Gemini Web Chat is ready.")
            else:
                self.done.emit(self.action, False, "Not signed in to Gemini. Choose Sign in and log in with your Google account.")
        except gemini_web.GeminiWebError as error:
            self.done.emit(self.action, gemini_config.web_signed_in(), str(error))


class _VerifyThread(QThread):
    verified = Signal(bool, str, list)

    def __init__(self, key: str, parent=None):
        super().__init__(parent)
        self._key = key

    def run(self) -> None:
        ok, message, models = gemini_config.verify_api_key(self._key)
        self._key = ""
        self.verified.emit(ok, message, models)


class GeminiCard(QFrame):
    statusChanged = Signal(str)

    WIDE_TOP = 760
    WIDE_BOTTOM = 800

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("GeminiCard")
        self.setMinimumWidth(0)
        self._top_mode = ""
        self._bottom_mode = ""
        self._thread: _VerifyThread | None = None
        self._web_thread: _WebThread | None = None
        self._pending_action = ""
        self._verified_models: list[str] = []
        self._state = "not_connected"
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(12)
        self.top = QWidget()
        self.top_grid = QGridLayout(self.top)
        self.top_grid.setContentsMargins(0, 0, 0, 0)
        self.top_grid.setHorizontalSpacing(14)
        self.top_grid.setVerticalSpacing(10)
        self.title_block = self._build_title_block()
        self.mode_block = self._build_mode_block()
        self.toggle_block = self._build_toggle_block()
        layout.addWidget(self.top)

        # ---- API mode panel
        self.inner = QFrame()
        self.inner.setObjectName("GeminiInner")
        self.inner_grid = QGridLayout(self.inner)
        self.inner_grid.setContentsMargins(14, 12, 14, 12)
        self.inner_grid.setHorizontalSpacing(14)
        self.inner_grid.setVerticalSpacing(10)
        self.model_block = self._build_model_block()
        self.divider = QFrame()
        self.divider.setObjectName("GeminiDivider")
        self.divider.setFixedWidth(1)
        self.key_block = self._build_key_block()
        self.buttons_block = self._build_buttons_block()
        layout.addWidget(self.inner)

        # ---- Web Chat mode panel
        self.web_panel = self._build_web_panel()
        layout.addWidget(self.web_panel)

        info = QHBoxLayout()
        info.setSpacing(8)
        info.addWidget(IconLabel("info", 16, "#55554E"))
        self.info_label = QLabel("API access requires configured credentials.")
        self.info_label.setObjectName("GeminiInfo")
        self.info_label.setWordWrap(True)
        info.addWidget(self.info_label, stretch=1)
        layout.addLayout(info)

        self._load_saved_state()
        self._reflow(self.width())

    # ------------------------------------------------------------------ build
    def _build_title_block(self) -> QWidget:
        widget = QWidget()
        row = QHBoxLayout(widget)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(12)
        row.addWidget(GeminiLogo(44), alignment=Qt.AlignmentFlag.AlignVCenter)
        texts = QVBoxLayout()
        texts.setSpacing(3)
        name_row = QHBoxLayout()
        name_row.setSpacing(10)
        name = QLabel("Gemini AI")
        name.setObjectName("PlatformCardName")
        name_row.addWidget(name)
        self.status = Pill("● Not connected", "#F0EFE8", "#55554E")
        name_row.addWidget(self.status)
        name_row.addStretch()
        texts.addLayout(name_row)
        subtitle = QLabel("Creator niche, audio type & language detection.")
        subtitle.setObjectName("PlatformCardDescription")
        subtitle.setWordWrap(True)
        texts.addWidget(subtitle)
        row.addLayout(texts, stretch=1)
        return widget

    def _build_mode_block(self) -> QWidget:
        widget = QWidget()
        row = QHBoxLayout(widget)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(10)
        label = QLabel("Preferred AI Mode")
        label.setObjectName("GeminiFieldLabel")
        row.addWidget(label)
        tabs = QFrame()
        tabs.setObjectName("ModeTabs")
        tabs_row = QHBoxLayout(tabs)
        tabs_row.setContentsMargins(3, 3, 3, 3)
        tabs_row.setSpacing(3)
        self.mode_buttons: dict[str, QPushButton] = {}
        for mode, text in ((gemini_config.MODE_API, "API"), (gemini_config.MODE_WEB, "Web Chat")):
            button = QPushButton(text)
            button.setObjectName("ModeTab")
            button.setCheckable(True)
            button.setFixedHeight(28)
            button.setMinimumWidth(78)
            button.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
            button.clicked.connect(lambda _checked=False, value=mode: self.set_mode(value))
            tabs_row.addWidget(button)
            self.mode_buttons[mode] = button
        self.mode_buttons[gemini_config.MODE_API].setToolTip("Official Gemini API with your API key")
        self.mode_buttons[gemini_config.MODE_WEB].setToolTip("Your own gemini.google.com chat in a dedicated browser profile")
        row.addWidget(tabs)
        return widget

    def _build_model_block(self) -> QWidget:
        widget = QWidget()
        column = QVBoxLayout(widget)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(7)
        label = QLabel("Model")
        label.setObjectName("GeminiFieldLabel")
        column.addWidget(label)
        self.model_combo = QComboBox()
        self.model_combo.setObjectName("GeminiModelCombo")
        self.model_combo.setMinimumWidth(150)
        self.model_combo.setFixedHeight(34)
        self.model_combo.setToolTip("Auto uses the fast default model")
        self._set_models(list(gemini_config.DEFAULT_MODELS))
        self._style_combo_arrow()
        self.model_combo.currentTextChanged.connect(self._model_changed)
        column.addWidget(self.model_combo)
        return widget

    def _style_combo_arrow(self) -> None:
        # QSS needs a file for the arrow image; render the app's own chevron icon to the temp folder.
        import tempfile
        from pathlib import Path

        from app.resources.icons import pixmap

        path = Path(tempfile.gettempdir()) / "creator_manager_pro_chevron_down.png"
        try:
            if not path.exists():
                pixmap("chevron-down", "#55554E", 14).save(str(path), "PNG")
            self.model_combo.setStyleSheet(
                "QComboBox#GeminiModelCombo::down-arrow { image: url(" + path.as_posix() + "); width: 14px; height: 14px; }"
            )
        except OSError:
            pass

    def _build_toggle_block(self) -> QWidget:
        widget = QWidget()
        row = QHBoxLayout(widget)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(10)
        label = QLabel("Analyze creator profiles")
        label.setObjectName("GeminiFieldLabel")
        row.addWidget(label)
        self.analyze_toggle = ToggleSwitch()
        self.analyze_toggle.setToolTip("Requires the selected AI mode to be connected")
        self.analyze_toggle.toggled.connect(self._analyze_toggled)
        row.addWidget(self.analyze_toggle)
        return widget

    @staticmethod
    def _google_icon():
        from PySide6.QtGui import QFont, QIcon, QPixmap

        pix = QPixmap(36, 36)
        pix.setDevicePixelRatio(2)
        pix.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pix)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        font = QFont("Segoe UI", 13)
        font.setBold(True)
        painter.setFont(font)
        painter.setPen(QColor("#4285F4"))
        painter.drawText(QRectF(0, 0, 18, 18), Qt.AlignmentFlag.AlignCenter, "G")
        painter.end()
        return QIcon(pix)

    def _build_key_block(self) -> QWidget:
        widget = QWidget()
        column = QVBoxLayout(widget)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(7)
        label_row = QHBoxLayout()
        label_row.setSpacing(10)
        label = QLabel("Gemini API Key")
        label.setObjectName("GeminiFieldLabel")
        label_row.addWidget(label)
        get_key = QPushButton("Get API key")
        get_key.setObjectName("GeminiLink")
        get_key.setIcon(icon("external-link", "#2F6FD6", 13))
        get_key.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        get_key.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        get_key.setToolTip("Opens Google AI Studio in your browser to create a key")
        get_key.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(gemini_config.GEMINI_API_KEY_PAGE)))
        label_row.addWidget(get_key)
        label_row.addStretch()
        column.addLayout(label_row)
        self.key_edit = QLineEdit()
        self.key_edit.setObjectName("GeminiKeyField")
        self.key_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.key_edit.setPlaceholderText("Paste your Gemini API key")
        self.key_edit.setFixedHeight(34)
        self.key_edit.setMinimumWidth(0)
        self.key_edit.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self._eye_action = self.key_edit.addAction(icon("eye-off", "#55554E", 18), QLineEdit.ActionPosition.TrailingPosition)
        self._eye_action.setToolTip("Show / hide key")
        self._eye_action.triggered.connect(self._toggle_key_visibility)
        self.key_edit.textEdited.connect(self._key_edited)
        column.addWidget(self.key_edit)
        return widget

    @staticmethod
    def _button(text: str, name: str, width: int, tooltip: str) -> QPushButton:
        button = QPushButton(text)
        button.setObjectName(name)
        button.setFixedHeight(34)
        button.setMinimumWidth(width)
        button.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        button.setToolTip(tooltip)
        return button

    def _build_buttons_block(self) -> QWidget:
        widget = QWidget()
        row = QHBoxLayout(widget)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(8)
        self.test_button = self._button("Test", "CardButton", 76, "Verify the key with one real Gemini API request")
        self.test_button.clicked.connect(self.test_key)
        row.addWidget(self.test_button)
        self.save_button = self._button("Save", "CardPrimaryButton", 80, "Verify, then store the key encrypted for this Windows user")
        self.save_button.clicked.connect(self.save_settings)
        row.addWidget(self.save_button)
        self.disconnect_button = self._button("Disconnect", "CardButton", 98, "Remove the saved API key from this PC")
        self.disconnect_button.clicked.connect(self.disconnect_api)
        row.addWidget(self.disconnect_button)
        return widget

    def _build_web_panel(self) -> QFrame:
        panel = QFrame()
        panel.setObjectName("GeminiInner")
        grid = QGridLayout(panel)
        grid.setContentsMargins(14, 12, 14, 12)
        grid.setHorizontalSpacing(14)
        grid.setVerticalSpacing(8)
        texts = QVBoxLayout()
        texts.setSpacing(4)
        label = QLabel("Gemini Web Chat session")
        label.setObjectName("GeminiFieldLabel")
        texts.addWidget(label)
        self.web_state_label = QLabel("Not signed in")
        self.web_state_label.setObjectName("GeminiWebState")
        self.web_state_label.setWordWrap(True)
        texts.addWidget(self.web_state_label)
        note = QLabel("Opens Google Chrome with a separate app-only profile (your personal Chrome profile and Edge are not used). "
                      "Log in yourself; the app never sees your password.")
        note.setObjectName("GeminiInfo")
        note.setWordWrap(True)
        texts.addWidget(note)
        grid.addLayout(texts, 0, 0)
        buttons = QHBoxLayout()
        buttons.setSpacing(8)
        self.web_signin_button = self._button("Sign in to Gemini", "GoogleSignInButton", 150, "Open the dedicated Gemini window and log in with your Google account")
        self.web_signin_button.setIcon(self._google_icon())
        self.web_signin_button.setIconSize(QSize(18, 18))
        self.web_signin_button.clicked.connect(self.web_sign_in)
        self.web_test_button = self._button("Test Connection", "CardButton", 120, "Check that the saved Gemini session is still signed in")
        self.web_test_button.clicked.connect(self.web_test)
        self.web_logout_button = self._button("Logout", "CardButton", 76, "Sign the app out and delete its Gemini browser profile")
        self.web_logout_button.clicked.connect(self.web_logout)
        for button in (self.web_signin_button, self.web_test_button, self.web_logout_button):
            buttons.addWidget(button)
        self.web_buttons = QWidget()
        self.web_buttons.setLayout(buttons)
        self.web_grid = grid
        return panel

    # ------------------------------------------------------------------ state
    def _set_models(self, models: list[str]) -> None:
        current = self.model_combo.currentText() or gemini_config.selected_model()
        self.model_combo.blockSignals(True)
        self.model_combo.clear()
        self.model_combo.addItem(gemini_config.AUTO_MODEL)
        for model in models:
            self.model_combo.addItem(model)
        index = self.model_combo.findText(current)
        self.model_combo.setCurrentIndex(max(0, index))
        self.model_combo.blockSignals(False)

    def _set_status(self, state: str) -> None:
        presentation = {
            "connected": ("● Connected", "#E5F4D5", "#3E6E1C"),
            "saved": ("● Key saved — not verified", "#FFF4D6", "#8A6A12"),
            "checking": ("● Checking…", "#EAF2FD", "#2F5E9E"),
            "invalid": ("● Invalid key", "#F8E8E2", "#A34D42"),
            "not_connected": ("● Not connected", "#F0EFE8", "#55554E"),
            "web_signed_in": ("● Web Chat signed in", "#E5F4D5", "#3E6E1C"),
            "web_expired": ("● Session expired", "#F8E8E2", "#A34D42"),
            "web_signed_out": ("● Web Chat not signed in", "#F0EFE8", "#55554E"),
            "web_waiting": ("● Waiting for sign-in…", "#EAF2FD", "#2F5E9E"),
        }
        text, background, foreground = presentation[state]
        self.status.setText(text)
        self.status.setStyleSheet(
            f"background:{background};color:{foreground};border-radius:9px;padding:3px 10px;font-size:11px;font-weight:600;"
        )
        self._state = state
        self.statusChanged.emit(state)

    @property
    def mode(self) -> str:
        return self._mode

    def set_mode(self, mode: str) -> None:
        self._mode = mode if mode in gemini_config.MODE_LABELS else gemini_config.MODE_API
        gemini_config.set_preferred_mode(self._mode)
        for value, button in self.mode_buttons.items():
            button.setChecked(value == self._mode)
        api = self._mode == gemini_config.MODE_API
        self.inner.setVisible(api)
        self.web_panel.setVisible(not api)
        if not gemini_config.mode_ready(self._mode) and self.analyze_toggle.isChecked():
            self._set_toggle(False)
            gemini_config.set_analyze_profiles(False)
        self._refresh_status()

    def _set_toggle(self, checked: bool) -> None:
        self.analyze_toggle.blockSignals(True)
        self.analyze_toggle.setChecked(checked)
        self.analyze_toggle.blockSignals(False)

    def _refresh_status(self) -> None:
        if self._mode == gemini_config.MODE_API:
            if gemini_config.is_verified():
                self._set_status("connected")
                when = gemini_config.verified_at()
                self.info_label.setText(f"API key verified{(' on ' + when) if when else ''}. AI analysis uses the official Gemini API.")
            elif gemini_config.has_api_key():
                self._set_status("saved")
                self.info_label.setText("Key saved but not verified — choose Test.")
            else:
                self._set_status("not_connected")
                self.info_label.setText("API access requires configured credentials.")
            return
        self._refresh_web_state()

    def _refresh_web_state(self, message: str = "") -> None:
        from app.services import gemini_web
        from app.services.browser_runtime import chrome_status

        ready, browser = chrome_status()
        signed_in = gemini_config.web_signed_in()
        account = gemini_config.web_account()
        checked = gemini_config.web_checked_at()
        if not ready:
            self.web_state_label.setText(browser)
            self._set_status("web_signed_out")
        elif signed_in:
            self.web_state_label.setText(f"Signed in{(' as ' + account) if account else ''} · checked {checked} · {browser}")
            self._set_status("web_signed_in")
        elif gemini_web.has_profile() and checked:
            self.web_state_label.setText(f"Session expired or signed out (checked {checked}). Choose Re-login.")
            self._set_status("web_expired")
        else:
            self.web_state_label.setText(f"Not signed in · uses {browser}")
            self._set_status("web_signed_out")
        self.web_signin_button.setText("Re-login" if gemini_web.has_profile() and not signed_in and checked else "Sign in to Gemini")
        self.web_signin_button.setEnabled(ready)
        self.web_test_button.setEnabled(ready and gemini_web.has_profile())
        self.web_logout_button.setEnabled(gemini_web.has_profile())
        self.info_label.setText(message or ("AI analysis uses your Gemini web chat." if signed_in else "Sign in to use Gemini Web Chat for creator analysis."))

    def _load_saved_state(self) -> None:
        key = gemini_config.load_api_key()
        if key:
            self.key_edit.setText(key)
        self.model_combo.setCurrentIndex(max(0, self.model_combo.findText(gemini_config.selected_model())))
        self._mode = gemini_config.preferred_mode()
        self._set_toggle(gemini_config.analyze_profiles_enabled() and gemini_config.mode_ready(self._mode))
        self.set_mode(self._mode)

    @property
    def state(self) -> str:
        return self._state

    def _toggle_key_visibility(self) -> None:
        hidden = self.key_edit.echoMode() == QLineEdit.EchoMode.Password
        self.key_edit.setEchoMode(QLineEdit.EchoMode.Normal if hidden else QLineEdit.EchoMode.Password)
        self._eye_action.setIcon(icon("eye" if hidden else "eye-off", "#55554E", 18))

    def _model_changed(self, model: str) -> None:
        if gemini_config.has_api_key():
            gemini_config.set_selected_model(model)

    def _key_edited(self, _text: str) -> None:
        if self._state in ("connected", "invalid"):
            self._set_status("saved" if gemini_config.has_api_key() else "not_connected")
            self.info_label.setText("Key changed — Test or Save to verify it.")

    def _set_busy(self, busy: bool) -> None:
        for widget in (self.test_button, self.save_button, self.key_edit, self.disconnect_button):
            widget.setEnabled(not busy)
        self.test_button.setText("Testing…" if busy and self._pending_action == "test" else "Test")
        self.save_button.setText("Saving…" if busy and self._pending_action == "save" else "Save")

    # ------------------------------------------------------------------ API actions
    def google_sign_in(self) -> None:
        """Kept for compatibility: API mode's key page."""
        QDesktopServices.openUrl(QUrl(gemini_config.GEMINI_API_KEY_PAGE))

    def _start_verify(self, action: str) -> None:
        key = self.key_edit.text().strip()
        if not key:
            QMessageBox.warning(self, "Gemini API Key", "Paste your Gemini API key first.")
            return
        if not gemini_config.looks_like_api_key(key):
            self._set_status("invalid")
            self.info_label.setText("This doesn't look like a Gemini API key.")
            return
        if self._thread is not None and self._thread.isRunning():
            return
        self._pending_action = action
        self._set_status("checking")
        self.info_label.setText("Verifying the key with Google…")
        self._set_busy(True)
        self._thread = _VerifyThread(key, self)
        self._thread.verified.connect(self._on_verified)
        self._thread.finished.connect(self._thread.deleteLater)
        self._thread.start()

    def test_key(self) -> None:
        self._start_verify("test")

    def verify_saved_key(self) -> None:
        """Used by 'Test All Connections'."""
        if self._mode == gemini_config.MODE_WEB:
            if gemini_config.web_signed_in() or self.web_test_button.isEnabled():
                self.web_test()
            return
        if self.key_edit.text().strip():
            self._start_verify("test")

    def disconnect_api(self) -> None:
        if not gemini_config.has_api_key() and not self.key_edit.text().strip():
            self.info_label.setText("No API key is saved.")
            return
        answer = QMessageBox.question(
            self,
            "Disconnect Gemini API",
            "Remove the saved Gemini API key from this PC? API-mode analysis stops until you add a key again.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        gemini_config.clear_api_key()
        self.key_edit.clear()
        if self._mode == gemini_config.MODE_API:
            self._set_toggle(False)
        self._refresh_status()
        self.info_label.setText("Gemini API disconnected. The key was removed from this PC.")

    def save_settings(self) -> None:
        key = self.key_edit.text().strip()
        if not key:
            if not gemini_config.has_api_key():
                QMessageBox.warning(self, "Gemini API Key", "Paste your Gemini API key first.")
                return
            self.disconnect_api()
            return
        self._start_verify("save")

    def _on_verified(self, ok: bool, message: str, models: list) -> None:
        action, self._pending_action = self._pending_action, ""
        self._set_busy(False)
        self._thread = None
        if not ok:
            self._set_status("invalid")
            self.info_label.setText(message)
            if action == "save":
                QMessageBox.warning(self, "Gemini Key Not Saved", f"{message}\n\nThe key was not saved.")
            return
        self._verified_models = list(models)
        self._set_models(self._verified_models)
        if action == "save":
            try:
                persisted = gemini_config.save_api_key(self.key_edit.text())
            except OSError as error:
                self._set_status("invalid")
                self.info_label.setText(str(error))
                return
            gemini_config.set_verified(True)
            gemini_config.set_selected_model(self.model_combo.currentText())
            gemini_config.set_analyze_profiles(self.analyze_toggle.isChecked())
            where = "encrypted for this Windows user" if persisted else "for this session only (not written to disk)"
            message = f"{message} Saved {where}."
        elif gemini_config.has_api_key() and gemini_config.load_api_key() == self.key_edit.text().strip():
            gemini_config.set_verified(True)
        self._set_status("connected")
        self.info_label.setText(message)

    # ------------------------------------------------------------------ Web Chat actions
    def _start_web(self, action: str) -> None:
        if self._web_thread is not None and self._web_thread.isRunning():
            return
        for button in (self.web_signin_button, self.web_test_button, self.web_logout_button):
            button.setEnabled(False)
        self._web_thread = _WebThread(action, self)
        self._web_thread.done.connect(self._on_web_done)
        self._web_thread.finished.connect(self._web_thread.deleteLater)
        self._web_thread.start()

    def web_sign_in(self) -> None:
        from app.services import gemini_web

        try:
            gemini_web.open_login_window()
        except gemini_web.GeminiWebError as error:
            QMessageBox.warning(self, "Gemini Web Chat", str(error))
            return
        self._set_status("web_waiting")
        self.web_state_label.setText("A Google Chrome window opened. Log in with your Google account there, then close that window.")
        self.info_label.setText("Waiting for you to finish signing in and close the Gemini window…")
        self._start_web("login")

    def web_test(self) -> None:
        self._set_status("checking")
        self.info_label.setText("Checking the Gemini Web Chat session…")
        self._start_web("check")

    def web_logout(self) -> None:
        answer = QMessageBox.question(
            self,
            "Logout from Gemini Web Chat",
            "Sign the app out of Gemini and delete its private browser profile? Your personal browser is not affected.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer == QMessageBox.StandardButton.Yes:
            self._start_web("logout")

    def _on_web_done(self, action: str, signed_in: bool, message: str) -> None:
        self._web_thread = None
        if not signed_in and self._mode == gemini_config.MODE_WEB:
            self._set_toggle(False)
            gemini_config.set_analyze_profiles(False)
        if self._mode == gemini_config.MODE_WEB:
            self._refresh_web_state(message)
        else:
            self.info_label.setText(message)

    def _analyze_toggled(self, checked: bool) -> None:
        if not checked:
            gemini_config.set_analyze_profiles(False)
            return
        if gemini_config.mode_ready(self._mode):
            gemini_config.set_analyze_profiles(True)
            return
        if self._mode == gemini_config.MODE_API and self._state == "connected":
            self.info_label.setText("Key verified — choose Save to keep it and enable AI analysis.")
            return
        self._set_toggle(False)
        need = ("AI analysis needs valid API credentials. Paste your Gemini API key, then Test or Save to verify it."
                if self._mode == gemini_config.MODE_API else
                "AI analysis needs a signed-in Gemini Web Chat session. Choose Sign in to Gemini first.")
        QMessageBox.information(self, "Gemini Not Connected", need)

    # ------------------------------------------------------------------ layout
    def _reflow(self, width: int) -> None:
        top = "wide" if width >= self.WIDE_TOP else "narrow"
        if top != self._top_mode:
            self._top_mode = top
            for widget in (self.title_block, self.mode_block, self.toggle_block):
                self.top_grid.removeWidget(widget)
            if top == "wide":
                self.top_grid.addWidget(self.title_block, 0, 0)
                self.top_grid.addWidget(self.mode_block, 0, 1, alignment=Qt.AlignmentFlag.AlignRight)
                self.top_grid.addWidget(self.toggle_block, 0, 2, alignment=Qt.AlignmentFlag.AlignRight)
                self.top_grid.setColumnStretch(0, 1)
                self.top_grid.setColumnStretch(1, 0)
            else:
                self.top_grid.addWidget(self.title_block, 0, 0, 1, 2)
                self.top_grid.addWidget(self.mode_block, 1, 0, alignment=Qt.AlignmentFlag.AlignLeft)
                self.top_grid.addWidget(self.toggle_block, 1, 1, alignment=Qt.AlignmentFlag.AlignRight)
                self.top_grid.setColumnStretch(0, 1)
                self.top_grid.setColumnStretch(1, 0)
            self.top_grid.setColumnStretch(2, 0)
        bottom = "wide" if width >= self.WIDE_BOTTOM else "narrow"
        if bottom != self._bottom_mode:
            self._bottom_mode = bottom
            for widget in (self.model_block, self.divider, self.key_block, self.buttons_block):
                self.inner_grid.removeWidget(widget)
            self.web_grid.removeWidget(self.web_buttons)
            if bottom == "wide":
                self.divider.show()
                self.model_block.setFixedWidth(200)
                self.inner_grid.addWidget(self.model_block, 0, 0)
                self.inner_grid.addWidget(self.divider, 0, 1)
                self.inner_grid.addWidget(self.key_block, 0, 2)
                self.inner_grid.addWidget(self.buttons_block, 0, 3, alignment=Qt.AlignmentFlag.AlignBottom)
                self.inner_grid.setColumnStretch(2, 1)
                self.web_grid.addWidget(self.web_buttons, 0, 1, alignment=Qt.AlignmentFlag.AlignVCenter)
                self.web_grid.setColumnStretch(0, 1)
            else:
                self.divider.hide()
                self.model_block.setMinimumWidth(0)
                self.model_block.setMaximumWidth(16777215)
                self.inner_grid.addWidget(self.model_block, 0, 0, 1, 4)
                self.inner_grid.addWidget(self.key_block, 1, 0, 1, 4)
                self.inner_grid.addWidget(self.buttons_block, 2, 0, 1, 4, alignment=Qt.AlignmentFlag.AlignRight)
                self.inner_grid.setColumnStretch(2, 0)
                self.web_grid.addWidget(self.web_buttons, 1, 0, alignment=Qt.AlignmentFlag.AlignRight)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._reflow(self.width())
