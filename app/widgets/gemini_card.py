"""Gemini AI card for Settings > Platform Accounts.

Google sign-in is optional (opens Google AI Studio in the browser); the API key is what the app uses.
The key is verified with a real Gemini API request before it is saved or AI analysis can be enabled.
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
        painter.setPen(QColor("#9CCB2E") if on else QColor("#D8D8D0"))
        painter.setBrush(QColor("#A7E526") if on else QColor("#E8E8E0"))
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
        self._pending_action = ""
        self._verified_models: list[str] = []
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(12)
        self.top = QWidget()
        self.top_grid = QGridLayout(self.top)
        self.top_grid.setContentsMargins(0, 0, 0, 0)
        self.top_grid.setHorizontalSpacing(14)
        self.top_grid.setVerticalSpacing(10)
        self.title_block = self._build_title_block()
        self.model_block = self._build_model_block()
        self.toggle_block = self._build_toggle_block()
        layout.addWidget(self.top)

        self.inner = QFrame()
        self.inner.setObjectName("GeminiInner")
        self.inner_grid = QGridLayout(self.inner)
        self.inner_grid.setContentsMargins(14, 12, 14, 12)
        self.inner_grid.setHorizontalSpacing(14)
        self.inner_grid.setVerticalSpacing(10)
        self.google_block = self._build_google_block()
        self.divider = QFrame()
        self.divider.setObjectName("GeminiDivider")
        self.divider.setFixedWidth(1)
        self.key_block = self._build_key_block()
        self.buttons_block = self._build_buttons_block()
        layout.addWidget(self.inner)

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

    def _build_model_block(self) -> QWidget:
        widget = QWidget()
        row = QHBoxLayout(widget)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(10)
        label = QLabel("Model")
        label.setObjectName("GeminiFieldLabel")
        row.addWidget(label)
        self.model_combo = QComboBox()
        self.model_combo.setObjectName("GeminiModelCombo")
        self.model_combo.setMinimumWidth(150)
        self.model_combo.setFixedHeight(32)
        self.model_combo.setToolTip("Auto uses the fast default model")
        self._set_models(list(gemini_config.DEFAULT_MODELS))
        self._style_combo_arrow()
        row.addWidget(self.model_combo)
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
        self.analyze_toggle.setToolTip("Requires a verified Gemini API key")
        self.analyze_toggle.toggled.connect(self._analyze_toggled)
        row.addWidget(self.analyze_toggle)
        return widget

    def _build_google_block(self) -> QWidget:
        widget = QWidget()
        column = QVBoxLayout(widget)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(7)
        label = QLabel("Google account (optional)")
        label.setObjectName("GeminiFieldLabel")
        column.addWidget(label)
        self.google_button = QPushButton("Sign in to Gemini")
        self.google_button.setObjectName("GoogleSignInButton")
        self.google_button.setIcon(self._google_icon())
        self.google_button.setIconSize(QSize(18, 18))
        self.google_button.setFixedHeight(34)
        self.google_button.setMinimumWidth(190)
        self.google_button.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.google_button.setToolTip("Sign in to Google AI Studio in your browser and create an API key")
        self.google_button.clicked.connect(self.google_sign_in)
        column.addWidget(self.google_button)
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

    def _build_buttons_block(self) -> QWidget:
        widget = QWidget()
        row = QHBoxLayout(widget)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(8)
        self.test_button = QPushButton("Test")
        self.test_button.setObjectName("CardButton")
        self.test_button.setFixedSize(84, 34)
        self.test_button.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.test_button.setToolTip("Verify the key with one real Gemini API request")
        self.test_button.clicked.connect(self.test_key)
        row.addWidget(self.test_button)
        self.save_button = QPushButton("Save")
        self.save_button.setObjectName("CardPrimaryButton")
        self.save_button.setFixedSize(92, 34)
        self.save_button.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.save_button.setToolTip("Verify, then store the key encrypted for this Windows user")
        self.save_button.clicked.connect(self.save_settings)
        row.addWidget(self.save_button)
        return widget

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
        }
        text, background, foreground = presentation[state]
        self.status.setText(text)
        self.status.setStyleSheet(
            f"background:{background};color:{foreground};border-radius:9px;padding:3px 10px;font-size:11px;font-weight:600;"
        )
        self._state = state
        self.statusChanged.emit(state)

    def _load_saved_state(self) -> None:
        key = gemini_config.load_api_key()
        if key:
            self.key_edit.setText(key)
        self.model_combo.setCurrentIndex(max(0, self.model_combo.findText(gemini_config.selected_model())))
        self.analyze_toggle.blockSignals(True)
        self.analyze_toggle.setChecked(gemini_config.analyze_profiles_enabled() and gemini_config.is_verified())
        self.analyze_toggle.blockSignals(False)
        if gemini_config.is_verified():
            self._set_status("connected")
            when = gemini_config.verified_at()
            self.info_label.setText(f"API key verified{(' on ' + when) if when else ''}. AI analysis can use it.")
        elif key:
            self._set_status("saved")
        else:
            self._set_status("not_connected")

    @property
    def state(self) -> str:
        return self._state

    def _toggle_key_visibility(self) -> None:
        hidden = self.key_edit.echoMode() == QLineEdit.EchoMode.Password
        self.key_edit.setEchoMode(QLineEdit.EchoMode.Normal if hidden else QLineEdit.EchoMode.Password)
        self._eye_action.setIcon(icon("eye" if hidden else "eye-off", "#55554E", 18))

    def _key_edited(self, _text: str) -> None:
        if self._state in ("connected", "invalid"):
            self._set_status("saved" if gemini_config.has_api_key() else "not_connected")
            self.info_label.setText("Key changed — Test or Save to verify it.")

    def _set_busy(self, busy: bool) -> None:
        for widget in (self.test_button, self.save_button, self.key_edit):
            widget.setEnabled(not busy)
        self.test_button.setText("Testing…" if busy and self._pending_action == "test" else "Test")
        self.save_button.setText("Saving…" if busy and self._pending_action == "save" else "Save")

    # ------------------------------------------------------------------ actions
    def google_sign_in(self) -> None:
        QDesktopServices.openUrl(QUrl(gemini_config.GEMINI_API_KEY_PAGE))
        QMessageBox.information(
            self,
            "Sign in to Gemini",
            "Google AI Studio opened in your browser. Sign in with your Google account, create an API key, "
            "then paste it into Gemini API Key and choose Save.\n\n"
            "The app itself uses only the API key; your Google password is never entered here.",
        )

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
        if self.key_edit.text().strip():
            self._start_verify("test")

    def save_settings(self) -> None:
        key = self.key_edit.text().strip()
        if not key:
            if not gemini_config.has_api_key():
                QMessageBox.warning(self, "Gemini API Key", "Paste your Gemini API key first.")
                return
            answer = QMessageBox.question(
                self,
                "Remove Gemini API Key",
                "The key field is empty. Remove the saved Gemini API key and turn off AI analysis?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if answer == QMessageBox.StandardButton.Yes:
                gemini_config.clear_api_key()
                self.analyze_toggle.blockSignals(True)
                self.analyze_toggle.setChecked(False)
                self.analyze_toggle.blockSignals(False)
                self._set_status("not_connected")
                self.info_label.setText("API access requires configured credentials.")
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

    def _analyze_toggled(self, checked: bool) -> None:
        if not checked:
            gemini_config.set_analyze_profiles(False)
            return
        if not gemini_config.is_verified() and self._state != "connected":
            self.analyze_toggle.blockSignals(True)
            self.analyze_toggle.setChecked(False)
            self.analyze_toggle.blockSignals(False)
            QMessageBox.information(
                self,
                "Gemini API Key Required",
                "AI analysis needs valid API credentials. Paste your Gemini API key, then Test or Save to verify it.",
            )
            return
        if gemini_config.is_verified():
            gemini_config.set_analyze_profiles(True)
        else:
            self.info_label.setText("Key verified — choose Save to keep it and enable AI analysis.")

    # ------------------------------------------------------------------ layout
    def _reflow(self, width: int) -> None:
        top = "wide" if width >= self.WIDE_TOP else "narrow"
        if top != self._top_mode:
            self._top_mode = top
            for widget in (self.title_block, self.model_block, self.toggle_block):
                self.top_grid.removeWidget(widget)
            if top == "wide":
                self.top_grid.addWidget(self.title_block, 0, 0)
                self.top_grid.addWidget(self.model_block, 0, 1, alignment=Qt.AlignmentFlag.AlignRight)
                self.top_grid.addWidget(self.toggle_block, 0, 2, alignment=Qt.AlignmentFlag.AlignRight)
                self.top_grid.setColumnStretch(0, 1)
                self.top_grid.setColumnStretch(1, 0)
                self.top_grid.setColumnStretch(2, 0)
            else:
                self.top_grid.addWidget(self.title_block, 0, 0, 1, 2)
                self.top_grid.addWidget(self.model_block, 1, 0, alignment=Qt.AlignmentFlag.AlignLeft)
                self.top_grid.addWidget(self.toggle_block, 1, 1, alignment=Qt.AlignmentFlag.AlignRight)
                self.top_grid.setColumnStretch(0, 1)
                self.top_grid.setColumnStretch(1, 0)
                self.top_grid.setColumnStretch(2, 0)
        bottom = "wide" if width >= self.WIDE_BOTTOM else "narrow"
        if bottom != self._bottom_mode:
            self._bottom_mode = bottom
            for widget in (self.google_block, self.divider, self.key_block, self.buttons_block):
                self.inner_grid.removeWidget(widget)
            if bottom == "wide":
                self.divider.show()
                self.google_block.setFixedWidth(240)
                self.inner_grid.addWidget(self.google_block, 0, 0)
                self.inner_grid.addWidget(self.divider, 0, 1)
                self.inner_grid.addWidget(self.key_block, 0, 2)
                self.inner_grid.addWidget(self.buttons_block, 0, 3, alignment=Qt.AlignmentFlag.AlignBottom)
                self.inner_grid.setColumnStretch(2, 1)
            else:
                self.divider.hide()
                self.google_block.setMinimumWidth(0)
                self.google_block.setMaximumWidth(16777215)
                self.inner_grid.addWidget(self.google_block, 0, 0, 1, 4)
                self.inner_grid.addWidget(self.key_block, 1, 0, 1, 4)
                self.inner_grid.addWidget(self.buttons_block, 2, 0, 1, 4, alignment=Qt.AlignmentFlag.AlignRight)
                self.inner_grid.setColumnStretch(2, 0)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._reflow(self.width())
