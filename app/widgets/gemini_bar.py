"""Gemini AI bar for Settings > Platform Accounts (v1.9.0 layout).

One row (two when narrow): Gemini logo + status pill, Preferred AI Mode (API | Web Chat), Analyze creator profiles,
and the mode's actions:
- Web Chat: Sign in to Gemini (existing Google Chrome login flow), Test Connection, Logout (deletes the app profile).
- API: Set API Key (dialog; the key is verified with a real request and stored DPAPI-encrypted by gemini_config),
  Test Connection (verifies the saved key), Remove Key.
All settings and secrets go through `app.gemini_config` / `app.services.gemini_web`; the worker threads are the
existing ones from `app.widgets.gemini_card`. The saved key is never shown again.
"""

from PySide6.QtCore import QSize, Qt, QUrl, Signal
from PySide6.QtGui import QCursor, QDesktopServices
from PySide6.QtWidgets import (
    QDialog,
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

from app import ui_scale
from app import gemini_config
from app.resources.icons import icon
from app.widgets.common import ElidedLabel, Pill
from app.widgets.gemini_card import GeminiCard, GeminiLogo, ToggleSwitch, _VerifyThread, _WebThread

STATES = {
    "web_signed_in": ("Web Chat signed in", "#E5F4D5", "#3E6E1C"),
    "web_expired": ("Web Chat session expired", "#FBE3DF", "#B0392B"),
    "web_signed_out": ("Not connected", "#EDEDE7", "#55554E"),
    "web_waiting": ("Waiting for sign-in…", "#E3EDFA", "#2D5FA8"),
    "api_set": ("API key set", "#E5F4D5", "#3E6E1C"),
    "api_unverified": ("API key not verified", "#FFF4C2", "#8A6D00"),
    "not_connected": ("Not connected", "#EDEDE7", "#55554E"),
    "checking": ("Testing…", "#E3EDFA", "#2D5FA8"),
}


class GeminiKeyDialog(QDialog):
    """Paste a Gemini API key; Save verifies it with Google first, then stores it encrypted."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("GeminiKeyDialog")
        self.setWindowTitle("Gemini API Key")
        self.setMinimumWidth(460)
        self._thread: _VerifyThread | None = None
        self.saved = False
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 16)
        layout.setSpacing(10)
        row = QHBoxLayout()
        label = QLabel("Gemini API Key")
        label.setObjectName("GeminiFieldLabel")
        row.addWidget(label)
        row.addStretch()
        link = QPushButton("Get API key")
        link.setObjectName("GeminiLink")
        link.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        link.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(gemini_config.GEMINI_API_KEY_PAGE)))
        row.addWidget(link)
        layout.addLayout(row)
        self.key_edit = QLineEdit()
        self.key_edit.setObjectName("GeminiKeyField")
        self.key_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.key_edit.setFixedHeight(34)
        self.key_edit.setPlaceholderText(
            "Saved key (encrypted) — paste a new key to replace" if gemini_config.has_api_key()
            else "Paste your Gemini API key"
        )
        layout.addWidget(self.key_edit)
        self.message = QLabel("The key is verified with one request to Google, then encrypted for this Windows user.")
        self.message.setObjectName("GeminiInfo")
        self.message.setWordWrap(True)
        layout.addWidget(self.message)
        buttons = QHBoxLayout()
        buttons.addStretch()
        cancel = QPushButton("Cancel")
        cancel.setObjectName("CardButton")
        cancel.setFixedHeight(34)
        cancel.clicked.connect(self.reject)
        buttons.addWidget(cancel)
        self.save_button = QPushButton("Save")
        self.save_button.setObjectName("CardPrimaryButton")
        self.save_button.setFixedHeight(34)
        self.save_button.setMinimumWidth(80)
        self.save_button.clicked.connect(self.save)
        buttons.addWidget(self.save_button)
        layout.addLayout(buttons)

    def save(self) -> None:
        key = self.key_edit.text().strip()
        if not gemini_config.looks_like_api_key(key):
            self.message.setText("This doesn't look like a Gemini API key.")
            self.message.setStyleSheet("color:#B0392B;")
            return
        if self._thread is not None:
            return
        self.save_button.setEnabled(False)
        self.save_button.setText("Verifying…")
        self.message.setStyleSheet("")
        self.message.setText("Verifying the key with Google…")
        self._thread = _VerifyThread(key, self)
        self._thread.verified.connect(self._on_verified)
        self._thread.finished.connect(self._thread.deleteLater)
        self._thread.start()

    def _on_verified(self, ok: bool, message: str, _models: list) -> None:
        self._thread = None
        self.save_button.setEnabled(True)
        self.save_button.setText("Save")
        if not ok:
            self.message.setStyleSheet("color:#B0392B;")
            self.message.setText(f"{message} The key was not saved.")
            return
        try:
            gemini_config.save_api_key(self.key_edit.text())
        except OSError as error:
            self.message.setStyleSheet("color:#B0392B;")
            self.message.setText(str(error))
            return
        gemini_config.set_verified(True)
        self.key_edit.clear()
        self.saved = True
        self.accept()


class GeminiBar(QFrame):
    statusChanged = Signal(str)
    testFinished = Signal(bool, str)

    def __init__(self, parent: QWidget | None = None, card: bool = False):
        super().__init__(parent)
        self.setObjectName("GeminiBar")
        self.setMinimumWidth(0)
        self.card = card          # v1.58.0 Settings redesign: one column card (title, mode, analyze, actions)
        self.setProperty("card", card)
        self._layout_mode = ""
        self._state = "not_connected"
        self._verify_thread: _VerifyThread | None = None
        self._web_thread: _WebThread | None = None
        self._mode = gemini_config.preferred_mode()
        self.grid = QGridLayout(self)
        self.grid.setContentsMargins(20, 12, 20, 12)
        self.grid.setHorizontalSpacing(16)
        self.grid.setVerticalSpacing(10)
        if card:
            self.grid.setContentsMargins(24, 20, 24, 22)
            self.grid.setVerticalSpacing(16)
        self.title_block = self._build_title()
        self.options_block = self._build_options()
        self.actions_block = self._build_actions()
        self._load()
        if card:
            # v1.58.0: the card layout does not depend on the width - place the blocks now, so they exist before the
            # first show. Placed only in showEvent, the drop-shadow effect cached an empty card (blank Gemini card).
            self._reflow(0)

    # ------------------------------------------------------------------ build
    def _build_title(self) -> QWidget:
        widget = QWidget()
        row = QHBoxLayout(widget)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(12)
        row.addWidget(GeminiLogo(34), alignment=Qt.AlignmentFlag.AlignVCenter)
        texts = QVBoxLayout()
        texts.setSpacing(1)
        top = QHBoxLayout()
        top.setSpacing(12)
        name = QLabel("Gemini AI")
        name.setObjectName("GeminiBarTitle")
        self.title_label = name
        top.addWidget(name)
        self.status = Pill("●  Not connected")
        self.status.setObjectName("GeminiStatusPill")
        top.addWidget(self.status, alignment=Qt.AlignmentFlag.AlignVCenter)
        top.addStretch()
        texts.addLayout(top)
        self.info_label = ElidedLabel()
        self.info_label.setObjectName("GeminiBarInfo")
        texts.addWidget(self.info_label)
        row.addLayout(texts, stretch=1)
        return widget

    def _build_options(self) -> QWidget:
        widget = QWidget()
        column = QVBoxLayout() if self.card else None
        row = QHBoxLayout() if self.card else QHBoxLayout(widget)
        if column is not None:
            widget.setLayout(column)
            column.setContentsMargins(0, 0, 0, 0)
            column.setSpacing(14)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(12)
        label = QLabel("Preferred AI Mode")
        label.setObjectName("GeminiFieldLabel")
        if column is not None:
            column.addWidget(label)
        else:
            row.addWidget(label)
        tabs = QFrame()
        tabs.setObjectName("GeminiModeTabs")
        tabs_row = QHBoxLayout(tabs)
        tabs_row.setContentsMargins(3, 3, 3, 3)
        tabs_row.setSpacing(2)
        self.mode_buttons: dict[str, QPushButton] = {}
        for mode, text in ((gemini_config.MODE_API, "API"), (gemini_config.MODE_WEB, "Web Chat")):
            button = QPushButton(text)
            button.setObjectName("GeminiModeTab")
            button.setCheckable(True)
            button.setFixedHeight(36 if self.card else 28)
            button.setMinimumWidth(52 if mode == gemini_config.MODE_API else 76)
            button.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
            button.clicked.connect(lambda _checked=False, value=mode: self.set_mode(value))
            tabs_row.addWidget(button)
            if self.card:
                button.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            self.mode_buttons[mode] = button
        self.mode_buttons[gemini_config.MODE_API].setToolTip("Official Gemini API with your API key")
        self.mode_buttons[gemini_config.MODE_WEB].setToolTip("Your own gemini.google.com chat in a dedicated Chrome profile")
        self.analyze_toggle = ToggleSwitch()
        self.analyze_toggle.setToolTip("Use Gemini to detect niche, audio type and language (needs the selected mode connected)")
        self.analyze_toggle.toggled.connect(self._analyze_toggled)
        toggle_label = QLabel("Analyze creator profiles")
        toggle_label.setObjectName("GeminiFieldLabel")
        if column is not None:                       # card: [API | Web Chat] full width, then toggle + label
            column.addWidget(tabs)
            row.addWidget(self.analyze_toggle)
            row.addWidget(toggle_label, stretch=1)
            column.addLayout(row)
            return widget
        row.addWidget(tabs)
        row.addSpacing(8)
        row.addWidget(toggle_label)
        row.addWidget(self.analyze_toggle)
        return widget

    def _button(self, text: str, tooltip: str, slot) -> QPushButton:
        button = QPushButton(text)
        button.setObjectName("GeminiBarButton")
        button.setFixedHeight(36)
        button.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        button.setToolTip(tooltip)
        button.clicked.connect(slot)
        return button

    def _build_actions(self) -> QWidget:
        widget = QWidget()
        row = QVBoxLayout(widget) if self.card else QHBoxLayout(widget)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(10)
        self.divider = QFrame()
        self.divider.setObjectName("GeminiBarDivider")
        self.divider.setFixedSize(1, 34)
        row.addWidget(self.divider)
        row.addSpacing(4)
        self.signin_button = self._button("Sign in to Gemini", "", self.primary_action)
        self.signin_button.setIconSize(QSize(18, 18))
        self.test_button = self._button("Test Connection", "Check the Gemini connection (runs in the background)",
                                        self.test_connection)
        self.logout_button = self._button("Logout", "", self.logout)
        for button in (self.signin_button, self.test_button, self.logout_button):
            row.addWidget(button)
            if self.card:
                button.setFixedHeight(44)
        if self.card:
            self.divider.setFixedSize(0, 0)
        return widget

    # ------------------------------------------------------------------ state
    @property
    def mode(self) -> str:
        return self._mode

    @property
    def state(self) -> str:
        return self._state

    def _load(self) -> None:
        self._set_toggle(gemini_config.analyze_profiles_enabled() and gemini_config.mode_ready(self._mode))
        self.set_mode(self._mode, persist=False)

    def _set_toggle(self, checked: bool) -> None:
        self.analyze_toggle.blockSignals(True)
        self.analyze_toggle.setChecked(checked)
        self.analyze_toggle.blockSignals(False)

    def _set_state(self, state: str, info: str | None = None) -> None:
        text, background, foreground = STATES[state]
        self.status.setText("●  " + text)
        self.status.setStyleSheet(
            f"background:{background};color:{foreground};border-radius:12px;padding:4px 12px;font-size:12px;font-weight:600;"
        )
        if info is not None:
            self.info_label.setText(info)
        self._state = state
        self.statusChanged.emit(state)

    def set_mode(self, mode: str, persist: bool = True) -> None:
        self._mode = mode if mode in gemini_config.MODE_LABELS else gemini_config.MODE_API
        if persist:
            gemini_config.set_preferred_mode(self._mode)
        for value, button in self.mode_buttons.items():
            button.setChecked(value == self._mode)
        if not gemini_config.mode_ready(self._mode) and self.analyze_toggle.isChecked():
            self._set_toggle(False)
            if persist:
                gemini_config.set_analyze_profiles(False)
        self.refresh()

    def refresh(self, message: str = "") -> None:
        busy = self._busy()
        if self._mode == gemini_config.MODE_API:
            self.signin_button.setText("Set API Key")
            self.signin_button.setIcon(icon("key", "#171717", 16))
            self.signin_button.setToolTip("Paste a Gemini API key (verified, then stored encrypted on this PC)")
            self.logout_button.setText("Remove Key")
            self.logout_button.setToolTip("Remove the saved Gemini API key from this PC")
            has_key = gemini_config.has_api_key()
            self.signin_button.setEnabled(not busy)
            self.test_button.setEnabled(has_key and not busy)
            self.logout_button.setEnabled(has_key and not busy)
            if not busy:
                if gemini_config.is_verified():
                    when = gemini_config.verified_at()
                    self._set_state("api_set", message or f"API key verified{(' ' + when) if when else ''}")
                elif has_key:
                    self._set_state("api_unverified", message or "API key saved — choose Test Connection")
                else:
                    self._set_state("not_connected", message or "Add a Gemini API key to use API mode")
            return
        from app.services import gemini_web
        from app.services.browser_runtime import chrome_status

        ready, browser = chrome_status()
        checked = gemini_config.web_checked_at()
        profile = gemini_web.has_profile()
        signed_in = gemini_config.web_signed_in() and profile  # no app profile = not signed in, whatever was stored
        self.signin_button.setText("Re-login" if profile and not signed_in and checked else "Sign in to Gemini")
        self.signin_button.setIcon(GeminiCard._google_icon())
        self.signin_button.setToolTip("Open Google Chrome with the app's own Gemini profile and log in yourself")
        self.logout_button.setText("Logout")
        self.logout_button.setToolTip("Sign the app out of Gemini and delete its private browser profile")
        self.signin_button.setEnabled(ready and not busy)
        self.test_button.setEnabled(ready and profile and not busy)
        self.logout_button.setEnabled(profile and not busy)
        if busy:
            return
        account = gemini_config.web_account()
        if not ready:
            self._set_state("web_signed_out", message or browser)
        elif signed_in:
            self._set_state("web_signed_in", message or f"Signed in{(' as ' + account) if account else ''}"
                                                       f"{(' · checked ' + checked) if checked else ''}")
        elif profile and checked:
            self._set_state("web_expired", message or f"Signed out or expired (checked {checked}) — choose Re-login")
        else:
            self._set_state("web_signed_out", message or "Sign in to use Gemini Web Chat")

    def _busy(self) -> bool:
        return self._verify_thread is not None or self._web_thread is not None

    # ------------------------------------------------------------------ actions
    def primary_action(self) -> None:
        if self._mode == gemini_config.MODE_API:
            self.set_api_key()
        else:
            self.sign_in()

    def set_api_key(self) -> None:
        dialog = GeminiKeyDialog(self)
        dialog.exec()
        if dialog.saved:
            self.refresh("API key verified and saved (encrypted)")

    def sign_in(self) -> None:
        from app.services import gemini_web

        try:
            gemini_web.open_login_window()
        except gemini_web.GeminiWebError as error:
            self.refresh(str(error))
            return
        self._start_web("login")
        self._set_state("web_waiting", "Log in in the Chrome window that opened, then close it")

    def test_connection(self) -> bool:
        """Background test of the selected mode. Returns False when there is nothing to test."""
        if self._busy():
            return False
        if self._mode == gemini_config.MODE_WEB:
            from app.services import gemini_web

            if not gemini_web.has_profile():
                self.refresh("Sign in to Gemini first")
                return False
            self._start_web("check")
            self._set_state("checking", "Checking the Gemini Web Chat session…")
            return True
        key = gemini_config.load_api_key()
        if not key:
            self.refresh("Add a Gemini API key first")
            return False
        self._verify_thread = _VerifyThread(key, self)
        key = ""
        self._verify_thread.verified.connect(self._on_verified)
        self._verify_thread.finished.connect(self._verify_thread.deleteLater)
        self._verify_thread.start()
        self.refresh()
        self._set_state("checking", "Verifying the saved API key with Google…")
        return True

    def verify_saved_key(self) -> None:
        """Used by Test All Connections: test only when something is configured, never with a popup."""
        if self._mode == gemini_config.MODE_API and not gemini_config.has_api_key():
            return
        self.test_connection()

    def _on_verified(self, ok: bool, message: str, _models: list) -> None:
        self._verify_thread = None
        if ok:
            gemini_config.set_verified(True)
        elif self.analyze_toggle.isChecked() and not gemini_config.mode_ready(self._mode):
            self._set_toggle(False)
        self.refresh(message)
        self.testFinished.emit(ok, message)

    def logout(self) -> None:
        if self._mode == gemini_config.MODE_API:
            answer = QMessageBox.question(
                self, "Remove Gemini API Key",
                "Remove the saved Gemini API key from this PC? API-mode analysis stops until you add a key again.",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, QMessageBox.StandardButton.No,
            )
            if answer != QMessageBox.StandardButton.Yes:
                return
            gemini_config.clear_api_key()
            self._set_toggle(False)
            gemini_config.set_analyze_profiles(False)
            self.refresh("API key removed from this PC")
            return
        answer = QMessageBox.question(
            self, "Logout from Gemini Web Chat",
            "Sign the app out of Gemini and delete its private browser profile? Your personal browser is not affected.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, QMessageBox.StandardButton.No,
        )
        if answer == QMessageBox.StandardButton.Yes:
            self._start_web("logout")
            self._set_state("checking", "Signing out…")

    def _start_web(self, action: str) -> None:
        if self._web_thread is not None:
            return
        self._web_thread = _WebThread(action, self)
        self._web_thread.done.connect(self._on_web_done)
        self._web_thread.finished.connect(self._web_thread.deleteLater)
        self._web_thread.start()
        for button in (self.signin_button, self.test_button, self.logout_button):
            button.setEnabled(False)

    def _on_web_done(self, action: str, signed_in: bool, message: str) -> None:
        self._web_thread = None
        if action == "logout":
            gemini_config.set_web_signed_in(False)
        if not signed_in and self._mode == gemini_config.MODE_WEB and self.analyze_toggle.isChecked():
            self._set_toggle(False)
            gemini_config.set_analyze_profiles(False)
        self.refresh(message.rstrip("."))
        self.testFinished.emit(signed_in, message)

    def _analyze_toggled(self, checked: bool) -> None:
        if not checked:
            gemini_config.set_analyze_profiles(False)
            self.refresh()
            return
        if gemini_config.mode_ready(self._mode):
            gemini_config.set_analyze_profiles(True)
            self.refresh()
            return
        self._set_toggle(False)
        self.refresh("Connect the selected mode first (API key or Web Chat sign-in), then turn analysis on")

    # ------------------------------------------------------------------ layout
    def _needed_width(self) -> int:
        """Width for the two-row layout (title | actions, then the options); independent of the current layout so
        the mode never oscillates."""
        title = 34 + 12 + self.title_label.sizeHint().width() + 12 + self.status.sizeHint().width() + 16
        return ui_scale.px(title) + self.actions_block.sizeHint().width() + 2 * ui_scale.px(20) + ui_scale.px(24)

    def _reflow(self, width: int) -> None:
        """v1.34.0 (owner's mockup): two readable rows - Gemini title/status with Sign in / Test / Logout on the
        right, then Preferred AI Mode and Analyze creator profiles. Narrow: title, options and actions each get a
        row (no clipping)."""
        mode = "card" if self.card else "two-rows" if width >= self._needed_width() else "three-rows"
        if mode == self._layout_mode:
            return
        self._layout_mode = mode
        for widget in (self.title_block, self.options_block, self.actions_block):
            self.grid.removeWidget(widget)
        self.divider.setVisible(False)
        if mode == "card":
            self.grid.addWidget(self.title_block, 0, 0, 1, 3)
            self.grid.addWidget(self.options_block, 1, 0, 1, 3)
            self.grid.addWidget(self.actions_block, 2, 0, 1, 3)
            self.grid.setRowStretch(3, 1)
        elif mode == "two-rows":
            self.grid.addWidget(self.title_block, 0, 0)
            self.grid.addWidget(self.actions_block, 0, 1, 1, 2, alignment=Qt.AlignmentFlag.AlignRight)
            self.grid.addWidget(self.options_block, 1, 0, 1, 3, alignment=Qt.AlignmentFlag.AlignLeft)
        else:
            self.grid.addWidget(self.title_block, 0, 0, 1, 3)
            self.grid.addWidget(self.options_block, 1, 0, 1, 3, alignment=Qt.AlignmentFlag.AlignLeft)
            self.grid.addWidget(self.actions_block, 2, 0, 1, 3, alignment=Qt.AlignmentFlag.AlignLeft)
        self.grid.setColumnStretch(0, 1)
        self.grid.invalidate()
        self.updateGeometry()  # the page re-measures its height

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._reflow(self.width())

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._reflow(self.width())
