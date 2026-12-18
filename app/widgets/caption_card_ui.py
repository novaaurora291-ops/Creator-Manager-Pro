"""v1.49.0 Settings > Download > "Caption" card - a port of Clipro's Caption card (``ui/gemini_settings.py``, read-only
clones), restyled for CMP's light theme (all styling in theme.qss, block "v1.49.0", objectNames ``Cap*``).

    header      icon tile · "Caption" · "AI captions: DeepSeek, Gemini, Local AI" · [Open Gemini ↗] [Advanced ▾]
                [● Local AI ▾]
    AI CAPTION  status pill: Ready / Off / Add DeepSeek key / Rules only
    PIPELINE    1 Original (Free) → 2 DeepSeek (≈Rs 0.04) → 3 Gemini (Free · video) → 4 Local AI (Free · offline),
    FLOW        each with an on/off switch (saved at once), run in order with fallback (``app.services.captions``)
    ACCOUNTS    DeepSeek Key / External Api: key icon | masked key | eye | Test | wallet balance (click = refresh);
                Gemini Login: avatar, name, e-mail, Connected, Refresh, Logout - or "Not logged in" + Login

"Advanced ▾" opens a dropdown (AI caption on/off, Max length, DeepSeek model, Gemini wait / upload quality / retry,
custom prompt; auto-saved). "Local AI ▾" opens the status dropdown (GPU, model, models folder, Check again).
Keys are saved DPAPI-encrypted (``download_settings.save_secret``) and never logged; network work (key test,
balance, Gemini account check) runs on background threads, never the UI thread.
"""

from __future__ import annotations

import os
import threading

from PySide6.QtCore import QEvent, QObject, QPointF, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QCursor, QFont, QIntValidator, QPainter, QPainterPath, QPixmap
from PySide6.QtWidgets import (
    QAbstractButton,
    QComboBox,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSizePolicy,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from app.resources.icons import icon, pixmap
from app.services import download_settings as ds

LIME = "#D4F94E"


def _repolish(widget: QWidget) -> None:
    widget.style().unpolish(widget)
    widget.style().polish(widget)


class SmallToggle(QAbstractButton):
    """Small lime switch (pipeline steps, Advanced). Checkable; ``toggled(bool)``."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("CapToggle")
        self.setCheckable(True)
        self.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.setFixedSize(36, 20)

    def sizeHint(self) -> QSize:  # noqa: N802 - Qt name
        return QSize(36, 20)

    def paintEvent(self, _event) -> None:  # noqa: N802 - Qt name
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        track = QRectF(1, 1, self.width() - 2, self.height() - 2)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("#171717" if self.isChecked() else "#D9D9D1"))
        painter.drawRoundedRect(track, track.height() / 2, track.height() / 2)
        knob = track.height() - 6
        x = track.right() - knob - 3 if self.isChecked() else track.x() + 3
        painter.setBrush(QColor(LIME if self.isChecked() else "#FFFFFF"))
        painter.drawEllipse(QRectF(x, track.y() + 3, knob, knob))
        painter.end()


def icon_tile(name: str, size: int = 44, icon_size: int = 22) -> QLabel:
    """Rounded tile with a black line icon (Clipro-style card / row icon)."""
    tile = QLabel()
    tile.setObjectName("DlIconTile")
    tile.setFixedSize(size, size)
    tile.setAlignment(Qt.AlignmentFlag.AlignCenter)
    tile.setPixmap(pixmap(name, "#171717", icon_size))
    return tile


def section_header(icon_name: str, text: str, note: str = "") -> QWidget:
    """"PIPELINE FLOW  Caption generation flow (in order)" - icon + bold caps title + grey note."""
    box = QWidget()
    box.setObjectName("CapSectionRow")
    row = QHBoxLayout(box)
    row.setContentsMargins(0, 0, 0, 0)
    row.setSpacing(8)
    glyph = QLabel()
    glyph.setPixmap(pixmap(icon_name, "#171717", 18))
    glyph.setFixedSize(20, 20)
    row.addWidget(glyph)
    title = QLabel(text)
    title.setObjectName("CapSection")
    row.addWidget(title)
    if note:
        hint = QLabel(note)
        hint.setObjectName("CapSectionNote")
        row.addWidget(hint)
    row.addStretch(1)
    return box


def set_pill(label: QLabel, text: str, kind: str) -> None:
    """Status pill (``CapPill``): kind ok / warn / bad / muted / busy."""
    label.setText(f"●  {text}" if text else "")
    label.setProperty("kind", kind)
    label.setVisible(bool(text))
    _repolish(label)


def _pill(text: str = "", kind: str = "muted") -> QLabel:
    label = QLabel()
    label.setObjectName("CapPill")
    label.setFixedHeight(26)
    set_pill(label, text, kind)
    return label


class _Signals(QObject):
    result = Signal(str, object)          # (what, payload)


def _run(signals: _Signals, what: str, work) -> None:
    """Run ``work()`` on a daemon thread; its result (or the exception) comes back as ``signals.result``."""
    def target():
        try:
            payload = work()
        except Exception as error:  # noqa: BLE001
            payload = error
        signals.result.emit(what, payload)

    threading.Thread(target=target, name=f"cmp-caption-{what}", daemon=True).start()


# ---------------------------------------------------------------- key field
class KeyField(QFrame):
    """One rounded field: key icon | masked key | eye | Test | wallet + balance (Clipro [KEY FIELD]).
    The key is saved (DPAPI) when editing finishes and before Test; balance "—" = not checked (click = refresh)."""

    H = 38

    def __init__(self, secret: str, placeholder: str, provider: str = "auto", parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("CapKeyField")
        self.secret, self.provider = secret, provider
        self.setFixedHeight(self.H)
        self.setProperty("focused", False)
        self.signals = _Signals()
        self.signals.result.connect(self._on_result)
        self._busy = False
        self._shown = False
        row = QHBoxLayout(self)
        row.setContentsMargins(10, 0, 6, 0)
        row.setSpacing(6)
        self.key_icon = QLabel()
        self.key_icon.setPixmap(pixmap("key", "#171717", 17))
        self.key_icon.setFixedSize(20, 20)
        row.addWidget(self.key_icon)
        row.addWidget(self._separator())
        self.edit = QLineEdit()
        self.edit.setObjectName("CapKeyEdit")
        self.edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.edit.setPlaceholderText(placeholder)
        self.edit.setText(ds.secret(secret))
        self.edit.setCursorPosition(0)
        self.edit.editingFinished.connect(self.save)
        self.edit.installEventFilter(self)
        row.addWidget(self.edit, stretch=1)
        self.eye = QToolButton()
        self.eye.setObjectName("CapEye")
        self.eye.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.eye.setFixedSize(28, 28)
        self.eye.setIconSize(QSize(17, 17))
        self.eye.clicked.connect(self.toggle_eye)
        row.addWidget(self.eye)
        self.test_button = QPushButton(" Test")
        self.test_button.setObjectName("CapTest")
        self.test_button.setIcon(icon("flask", "#171717", 15))
        self.test_button.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.test_button.setFixedSize(70, 28)
        self.test_button.clicked.connect(self.test)
        row.addWidget(self.test_button)
        row.addWidget(self._separator())
        self.balance_button = QToolButton()
        self.balance_button.setObjectName("CapBalance")
        self.balance_button.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.balance_button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.balance_button.setIcon(icon("wallet", "#171717", 16))
        self.balance_button.setIconSize(QSize(16, 16))
        self.balance_button.setFixedSize(92, 28)
        self.balance_button.clicked.connect(self.refresh_balance)
        row.addWidget(self.balance_button)
        self._eye_icon()
        self.set_balance("—", "none", "Balance not checked yet. Click to refresh.")

    @staticmethod
    def _separator() -> QFrame:
        line = QFrame()
        line.setObjectName("CapKeySep")
        line.setFixedSize(1, 18)
        return line

    def eventFilter(self, obj, event) -> bool:  # noqa: N802 - Qt name
        if obj is self.edit and event.type() in (QEvent.Type.FocusIn, QEvent.Type.FocusOut):
            self.setProperty("focused", event.type() == QEvent.Type.FocusIn)
            _repolish(self)
        return False

    def _eye_icon(self) -> None:
        hidden = self.edit.echoMode() == QLineEdit.EchoMode.Password
        self.eye.setIcon(icon("eye" if hidden else "eye-off", "#3A3A35", 17))
        self.eye.setToolTip("Show the key" if hidden else "Hide the key")

    def toggle_eye(self) -> None:
        hidden = self.edit.echoMode() == QLineEdit.EchoMode.Password
        self.edit.setEchoMode(QLineEdit.EchoMode.Normal if hidden else QLineEdit.EchoMode.Password)
        self._eye_icon()

    def key(self) -> str:
        return self.edit.text().strip()

    def save(self) -> None:
        if self.key() != ds.secret(self.secret):
            ds.save_secret(self.secret, self.key())
            self.set_balance("—", "none", "Balance not checked yet. Click to refresh.")
            self.changed()

    def changed(self) -> None:
        """Hook for the card (Ready pill)."""

    def set_balance(self, text: str, state: str = "ok", tip: str = "") -> None:
        self.balance_button.setText(" " + (text or "—"))
        self.balance_button.setProperty("state", state)
        self.balance_button.setToolTip((tip + "\n" if tip else "") + "Click to refresh the balance")
        _repolish(self.balance_button)

    def refresh_balance(self) -> None:
        key = self.key()
        if not key:
            self.set_balance("—", "none", "Add an API key first.")
            return
        if self._busy:
            return
        self._busy = True
        self.set_balance("…", "busy", "Checking the balance…")
        from app.services import api_balance

        _run(self.signals, "balance", lambda: api_balance.fetch_balance(key, self.provider))

    def test(self) -> None:
        self.save()
        key = self.key()
        if not key:
            QMessageBox.information(self, "API key", "Paste your API key first.")
            return
        if self._busy:
            return
        self._busy = True
        self.test_button.setEnabled(False)
        self.set_balance("…", "busy", "Testing the key…")
        from app.services import api_balance

        if self.provider == "deepseek":
            model = ds.caption_value("deepseek_model")
            _run(self.signals, "test", lambda: api_balance.test_deepseek_key(key, model))
        else:                                   # External API: Test = the balance check (Clipro without plugin)
            _run(self.signals, "test", lambda: api_balance.fetch_balance(key, self.provider))

    def _on_result(self, what: str, payload) -> None:
        self._busy = False
        self.test_button.setEnabled(True)
        if isinstance(payload, Exception):
            self.set_balance("—", "err", str(payload)[:200])
            if what == "test":
                self.last_error = str(payload)[:200]
            return
        if what == "test" and len(payload) == 3:           # DeepSeek: (message, models, balance)
            message, _models, balance = payload
            self.set_balance(balance or "OK", "ok", message[:300])
        else:
            text, detail = payload
            self.set_balance(text or "$0.00", "ok", detail)

    def showEvent(self, event) -> None:  # noqa: N802 - Qt name
        super().showEvent(event)
        if not self._shown:                     # first show: the real balance once (only with a key)
            self._shown = True
            if self.key():
                QTimer.singleShot(400, self.refresh_balance)


# ---------------------------------------------------------------- pipeline step
class StepBox(QFrame):
    """[1] Original / Free [switch] (Clipro ``_step``)."""

    def __init__(self, number: int, title: str, sub: str, step: str, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("CapStep")
        self.step = step
        self.setFixedHeight(50)
        row = QHBoxLayout(self)
        row.setContentsMargins(8, 0, 8, 0)
        row.setSpacing(8)
        badge = QLabel(str(number))
        badge.setObjectName("CapStepNum")
        badge.setFixedSize(24, 24)
        badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        row.addWidget(badge)
        texts = QVBoxLayout()
        texts.setSpacing(0)
        self.title = QLabel(title)
        self.title.setObjectName("CapStepTitle")
        texts.addWidget(self.title)
        self.sub = QLabel(sub)
        self.sub.setObjectName("CapStepSub")
        texts.addWidget(self.sub)
        for label in (self.title, self.sub):      # the step may shrink (min width of the card / two columns)
            label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
            label.setMinimumWidth(40)
        row.addLayout(texts, stretch=1)
        self.switch = SmallToggle()
        self.switch.setChecked(ds.step_enabled(step))
        self.switch.setToolTip("Turn this step on / off")
        row.addWidget(self.switch)
        self.setProperty("off", not self.switch.isChecked())
        self.switch.toggled.connect(self._toggled)

    def set_backup(self, name: str, cost: str) -> None:
        """v1.49.1: step 2 shows its backup subtly in the sub line ("≈Rs 0.04 · backup: External API"); a narrow
        step gets the longest shorter form that fits (full text in the step tooltip)."""
        self._backup, self._cost = name, cost
        self.setProperty("backup", bool(name))
        self._fit_sub()

    def _fit_sub(self) -> None:
        name, cost = getattr(self, "_backup", ""), getattr(self, "_cost", None)
        if cost is None:
            return
        if not name:
            self.sub.setText(cost)
            return
        short = name.split()[0]
        options = (f"{cost} · backup: {name}", f"{cost} · + {short}", f"backup: {name}", f"+ {short}")
        room = self.sub.width() if self.sub.width() > 10 else 10_000
        metrics = self.sub.fontMetrics()
        self.sub.setText(next((t for t in options if metrics.horizontalAdvance(t) <= room), options[-1]))

    def resizeEvent(self, event) -> None:  # noqa: N802 - Qt name
        super().resizeEvent(event)
        QTimer.singleShot(0, self, self._fit_sub)   # after the layout gave the sub label its new width

    def _toggled(self, on: bool) -> None:
        ds.set_step_enabled(self.step, bool(on))
        self.setProperty("off", not on)
        _repolish(self)


class _Arrow(QLabel):
    def __init__(self):
        super().__init__("→")
        self.setObjectName("CapArrow")
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setFixedWidth(14)


# ---------------------------------------------------------------- dropdowns
class _Dropdown(QFrame):
    """Qt.Popup panel under a header button (Advanced / Local AI)."""

    def __init__(self, title: str, parent: QWidget | None = None):
        super().__init__(parent, Qt.WindowType.Popup | Qt.WindowType.FramelessWindowHint)
        self.setObjectName("CapPopup")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.body = QVBoxLayout(self)
        self.body.setContentsMargins(16, 14, 16, 16)
        self.body.setSpacing(10)
        head = QHBoxLayout()
        self.title = QLabel(title)
        self.title.setObjectName("CapPopupTitle")
        head.addWidget(self.title, stretch=1)
        self.head = head
        self.body.addLayout(head)
        self.button: QPushButton | None = None

    def open_under(self, button: QPushButton) -> None:
        self.button = button
        self.adjustSize()
        anchor = button.mapToGlobal(button.rect().bottomRight())
        x = anchor.x() - self.width()
        window = button.window()
        if window is not None:
            x = max(window.mapToGlobal(window.rect().topLeft()).x() + 8, x)
        self.move(x, anchor.y() + 6)
        button.setProperty("open", True)
        _repolish(button)
        self.show()
        self.raise_()

    def hideEvent(self, event) -> None:  # noqa: N802 - Qt name
        super().hideEvent(event)
        if self.button is not None:
            self.button.setProperty("open", False)
            _repolish(self.button)


def _combo(items, value) -> QComboBox:
    combo = QComboBox()
    combo.setObjectName("DlCombo")
    combo.setFixedHeight(34)
    for key, text in items:
        combo.addItem(text, key)
    index = combo.findData(value)
    combo.setCurrentIndex(index if index >= 0 else 0)
    return combo


class AdvancedDropdown(_Dropdown):
    """Clipro "Advanced": AI caption on/off, Max length, DeepSeek model, GEMINI (wait, upload quality, retry),
    CUSTOM PROMPT. Every value is saved at once ("Auto-saved")."""

    changed = Signal()

    def __init__(self, parent: QWidget | None = None):
        super().__init__("Advanced", parent)
        self.setFixedWidth(460)
        self.head.addWidget(_pill("Auto-saved", "ok"))
        grid = QGridLayout()
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(8)
        self.enabled_switch = SmallToggle()
        self.enabled_switch.setChecked(ds.caption_value("enabled"))
        self.enabled_switch.toggled.connect(lambda on: (ds.set_caption_value("enabled", bool(on)), self.changed.emit()))
        self.limit_field = QLineEdit(str(ds.caption_value("limit")))
        self.limit_field.setObjectName("DlField")
        self.limit_field.setFixedHeight(34)
        self.limit_field.setValidator(QIntValidator(1, 2200, self.limit_field))
        self.limit_field.setToolTip("Maximum caption length in characters (40-2200; Clipro default 100)")
        self.limit_field.editingFinished.connect(self._save_limit)
        self.model_combo = _combo([(m, m) for m in ds.DEEPSEEK_MODELS], ds.caption_value("deepseek_model"))
        self.model_combo.currentIndexChanged.connect(
            lambda _i: ds.set_caption_value("deepseek_model", self.model_combo.currentData()))
        self.wait_combo = _combo([(v, t) for v, t in ds.WAIT_ITEMS], ds.caption_value("wait"))
        self.wait_combo.setToolTip("How long to wait for Gemini to answer (each try)")
        self.wait_combo.currentIndexChanged.connect(lambda _i: ds.set_caption_value("wait", self.wait_combo.currentData()))
        self.quality_combo = _combo([(v, t) for v, t in ds.QUALITY_ITEMS], ds.caption_value("quality"))
        self.quality_combo.setToolTip("Gemini gets a smaller copy of the video (faster upload). The original video is "
                                      "not changed.")
        self.quality_combo.currentIndexChanged.connect(
            lambda _i: ds.set_caption_value("quality", self.quality_combo.currentData()))
        self.retry_combo = _combo([(v, t) for v, t in ds.RETRY_ITEMS], ds.caption_value("retries"))
        self.retry_combo.setToolTip("If Gemini times out or shows an error, try again in a new chat")
        self.retry_combo.currentIndexChanged.connect(
            lambda _i: ds.set_caption_value("retries", self.retry_combo.currentData()))
        self.enabled_switch.setToolTip("Make a caption with the pipeline after each download. Off: the original "
                                       "caption (cleaned) is kept.")
        rows = (("sparkle", "AI caption on downloads", self.enabled_switch),
                ("ruler", "Max length", self.limit_field),
                ("bot", "DeepSeek model", self.model_combo),
                ("clock", "Gemini: wait for answer", self.wait_combo),
                ("image", "Gemini: upload quality", self.quality_combo),
                ("refresh", "Gemini: retry if failed", self.retry_combo))
        for index, (icon_name, text, widget) in enumerate(rows):
            glyph = QLabel()
            glyph.setPixmap(pixmap(icon_name, "#171717", 16))
            glyph.setFixedWidth(20)
            grid.addWidget(glyph, index, 0)
            label = QLabel(text)
            label.setObjectName("DlRowLabel")
            grid.addWidget(label, index, 1)
            if widget is self.enabled_switch:
                grid.addWidget(widget, index, 2, alignment=Qt.AlignmentFlag.AlignLeft)
            else:
                widget.setFixedWidth(190)
                grid.addWidget(widget, index, 2)
        grid.setColumnStretch(1, 1)
        self.body.addLayout(grid)
        self.body.addWidget(section_header("message", "CUSTOM PROMPT"))
        self.prompt_edit = QPlainTextEdit(ds.caption_value("prompt"))
        self.prompt_edit.setObjectName("DlPrompt")
        self.prompt_edit.setPlaceholderText("Extra instructions for the AI (optional). The format rules "
                                            "(Title emoji | 3 hashtags, Max length) always stay.")
        self.prompt_edit.setFixedHeight(84)
        self.prompt_edit.textChanged.connect(lambda: ds.set_caption_value("prompt", self.prompt_edit.toPlainText()))
        self.body.addWidget(self.prompt_edit)

    def _save_limit(self) -> None:
        try:
            value = int(self.limit_field.text() or ds.DEFAULT_CAPTION_LIMIT)
        except ValueError:
            value = ds.DEFAULT_CAPTION_LIMIT
        value = max(40, min(2200, value))
        self.limit_field.setText(str(value))
        ds.set_caption_value("limit", value)


class LocalAIDropdown(_Dropdown):
    """Clipro "Local AI" menu (status part): GPU, model for it, models folder (Browse), Check again."""

    statusChanged = Signal(object)          # local_ai.Status

    def __init__(self, parent: QWidget | None = None):
        super().__init__("Local AI", parent)
        self.setFixedWidth(440)
        self.status_pill = _pill("Checking…", "busy")
        self.head.addWidget(self.status_pill)
        self.gpu_label = QLabel("GPU: checking…")
        self.gpu_label.setObjectName("DlRowLabel")
        self.body.addWidget(self.gpu_label)
        self.model_label = QLabel("")
        self.model_label.setObjectName("DlHint")
        self.body.addWidget(self.model_label)
        folder_row = QHBoxLayout()
        folder_row.setSpacing(8)
        self.folder_field = QLineEdit()
        self.folder_field.setObjectName("DlField")
        self.folder_field.setFixedHeight(34)
        self.folder_field.setReadOnly(True)
        folder_row.addWidget(self.folder_field, stretch=1)
        self.browse_button = QPushButton("Browse…")
        self.browse_button.setObjectName("DlButton")
        self.browse_button.setFixedHeight(34)
        self.browse_button.clicked.connect(self.browse)
        folder_row.addWidget(self.browse_button)
        self.body.addWidget(QLabel("Models folder", objectName="DlRowLabel"))
        self.body.addLayout(folder_row)
        self.detail = QLabel("")
        self.detail.setObjectName("DlHint")
        self.detail.setWordWrap(True)
        self.body.addWidget(self.detail)
        self.check_button = QPushButton("  Check again")
        self.check_button.setObjectName("DlButton")
        self.check_button.setIcon(icon("refresh", "#171717", 15))
        self.check_button.setFixedHeight(34)
        self.check_button.clicked.connect(lambda: self.refresh(fresh=True))
        self.body.addWidget(self.check_button, alignment=Qt.AlignmentFlag.AlignLeft)
        self.signals = _Signals()
        self.signals.result.connect(self._show)
        self.status = None
        self._busy = False

    def refresh(self, fresh: bool = False) -> None:
        from app.services import local_ai

        self.folder_field.setText(local_ai.models_dir(ds.caption_value("local_ai_dir")))
        if self._busy:
            return
        self._busy = True
        set_pill(self.status_pill, "Checking…", "busy")
        folder = ds.caption_value("local_ai_dir")
        _run(self.signals, "status",
             lambda: local_ai.status(folder, local_ai.check_hardware(fresh=fresh)))

    def _show(self, _what: str, status) -> None:
        self._busy = False
        if isinstance(status, Exception):
            set_pill(self.status_pill, "Check failed", "bad")
            return
        self.status = status
        kind = {"ready": "ok", "not_installed": "muted", "unsupported": "bad", "runtime_missing": "warn"}.get(
            status.state, "muted")
        set_pill(self.status_pill, status.text, kind)
        self.gpu_label.setText(status.gpu_line)
        self.model_label.setText(f"Model for this GPU: {status.tier}" if status.tier else "")
        self.model_label.setVisible(bool(status.tier))
        self.folder_field.setText(status.folder)
        self.detail.setText(status.detail)
        self.statusChanged.emit(status)

    def browse(self) -> None:
        path = QFileDialog.getExistingDirectory(self, "Local AI models folder", self.folder_field.text())
        if path:
            ds.set_caption_value("local_ai_dir", os.path.normpath(path))
            self.refresh()


# ---------------------------------------------------------------- the card
class CaptionCard(QFrame):
    """The Caption card (see module docstring). ``steps`` = {step: StepBox}, ``deepseek_field`` /
    ``external_field`` = KeyField, ``ready_pill``, ``advanced`` / ``local_menu`` dropdowns."""

    STEP_SPECS = ((1, "Original", "Free", "original"), (2, "DeepSeek", "≈Rs 0.04", "deepseek"),
                  (3, "Gemini", "Free · video", "gemini"), (4, "Local AI", "Free · offline", "local_ai"))
    TWO_ROW_WIDTH = 790          # below: the 4 steps go 2 x 2 (keeps the card narrow enough for two columns)

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("DlCard")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.signals = _Signals()
        self.signals.result.connect(self._on_result)
        self._account_busy = False
        outer = QVBoxLayout(self)
        outer.setContentsMargins(20, 18, 20, 20)
        outer.setSpacing(12)
        # header
        header = QHBoxLayout()
        header.setSpacing(14)
        header.addWidget(icon_tile("sparkle"), alignment=Qt.AlignmentFlag.AlignTop)
        texts = QVBoxLayout()
        texts.setSpacing(2)
        title = QLabel("Caption")
        title.setObjectName("DlCardTitle")
        texts.addWidget(title)
        sub = QLabel("AI captions: DeepSeek, Gemini, Local AI")
        sub.setObjectName("DlCardSub")
        sub.setWordWrap(True)
        texts.addWidget(sub)
        header.addLayout(texts, stretch=1)
        self.open_gemini_button = self._header_button("Open Gemini", "sparkle", "external-link")
        self.open_gemini_button.setToolTip("Opens gemini.google.com in CMP's own Chrome profile. Sign in with Google "
                                           "there, close the window, then press Refresh.")
        self.open_gemini_button.clicked.connect(self.open_gemini)
        self.advanced_button = self._header_button("Advanced", "settings", "chevron-down")
        self.advanced_button.setToolTip("AI caption on/off, max length, DeepSeek model, Gemini wait / quality / "
                                        "retry, custom prompt")
        self.advanced_button.clicked.connect(self.toggle_advanced)
        self.local_button = self._header_button("Local AI", "cpu", "chevron-down")
        self.local_button.setToolTip("Offline caption model on your GPU: status and models folder")
        self.local_button.clicked.connect(self.toggle_local)
        for button in (self.open_gemini_button, self.advanced_button, self.local_button):
            header.addWidget(button, alignment=Qt.AlignmentFlag.AlignTop)
        outer.addLayout(header)
        divider = QFrame()
        divider.setObjectName("DlDivider")
        divider.setFixedHeight(1)
        outer.addWidget(divider)
        # AI CAPTION
        top = QHBoxLayout()
        top.addWidget(section_header("bot", "AI CAPTION"), stretch=1)
        self.ready_pill = _pill("Ready", "ok")
        top.addWidget(self.ready_pill)
        outer.addLayout(top)
        # PIPELINE FLOW
        outer.addWidget(section_header("layers", "PIPELINE FLOW", "Caption generation flow (in order)"))
        self.steps: dict[str, StepBox] = {}
        for number, name, cost, key in self.STEP_SPECS:
            box = StepBox(number, name, cost, key)
            box.switch.toggled.connect(lambda _on: self.refresh_ready())
            self.steps[key] = box
        self.steps["original"].setToolTip("Step 1: the original caption, cleaned by rules (no API). Used only when it "
                                          "already passes the strict format check.")
        self.steps["deepseek"].setToolTip("Step 2: the DeepSeek API rewrites a messy / long caption in the same language.")
        self.steps["gemini"].setToolTip("Step 3: Gemini (your Google login, no API key) watches the downloaded video.")
        self.steps["local_ai"].setToolTip("Step 4: the local AI model on your GPU writes the caption from video frames "
                                          "when Gemini fails. If nothing works, the original caption is kept.")
        self.arrows = [_Arrow() for _ in range(3)]
        self.flow = QGridLayout()
        self.flow.setHorizontalSpacing(4)
        self.flow.setVerticalSpacing(6)
        self._flow_rows = 0
        outer.addLayout(self.flow)
        self._place_steps(1)
        # ACCOUNTS
        outer.addWidget(section_header("user", "ACCOUNTS"))
        accounts = QGridLayout()
        accounts.setHorizontalSpacing(12)
        accounts.setVerticalSpacing(8)
        accounts.setColumnStretch(1, 1)
        self.deepseek_field = KeyField("deepseek", "DeepSeek API key (sk-...)", "deepseek")
        self.deepseek_field.changed = self.refresh_ready
        self.external_field = KeyField("external", "External API key", "auto")
        self.external_field.changed = self.refresh_ready
        self.external_field.setToolTip("External API key (DeepSeek or OpenRouter key): backup for step 2. When "
                                       "DeepSeek fails (no key, error, no balance, timeout) the same rewrite runs "
                                       "through this key before Gemini. Test checks it by reading its balance.")
        accounts.addWidget(self._row_label("bot", "DeepSeek Key"), 0, 0)
        accounts.addWidget(self.deepseek_field, 0, 1)
        accounts.addWidget(self._row_label("lock", "External Api"), 1, 0)
        accounts.addWidget(self.external_field, 1, 1)
        accounts.addWidget(self._row_label("sparkle", "Gemini Login"), 2, 0)
        accounts.addWidget(self._gemini_row(), 2, 1)
        outer.addLayout(accounts)
        outer.addStretch(1)
        self.advanced = AdvancedDropdown(self)
        self.advanced.changed.connect(self.refresh_ready)
        self.local_menu = LocalAIDropdown(self)
        self.local_menu.statusChanged.connect(self._local_status)
        self.refresh_ready()
        self.show_account(bool(self._saved_account()), self._saved_account())

    # ---------------------------------------------------------------- small builders
    @staticmethod
    def _header_button(text: str, icon_name: str, trailing: str) -> QPushButton:
        button = QPushButton(f" {text}")
        button.setObjectName("CapHeaderButton")
        button.setIcon(icon(icon_name, "#171717", 16))
        button.setIconSize(QSize(16, 16))
        button.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        button.setFixedHeight(34)
        row = QHBoxLayout(button)
        row.setContentsMargins(0, 0, 10, 0)
        row.addStretch(1)
        tail = QLabel()
        tail.setPixmap(pixmap(trailing, "#171717", 14))
        tail.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        row.addWidget(tail)
        button.trailing = tail
        button.setMinimumWidth(button.fontMetrics().horizontalAdvance(button.text()) + 58)
        return button

    @staticmethod
    def _row_label(icon_name: str, text: str) -> QWidget:
        box = QWidget()
        row = QHBoxLayout(box)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(8)
        glyph = QLabel()
        glyph.setPixmap(pixmap(icon_name, "#171717", 17))
        glyph.setFixedSize(20, 20)
        row.addWidget(glyph)
        label = QLabel(text)
        label.setObjectName("DlRowLabel")
        row.addWidget(label)
        row.addStretch(1)
        box.setMinimumWidth(128)
        return box

    def _icon_button(self, icon_name: str, tip: str) -> QToolButton:
        button = QToolButton()
        button.setObjectName("CapIconButton")
        button.setIcon(icon(icon_name, "#171717", 16))
        button.setIconSize(QSize(16, 16))
        button.setFixedSize(30, 30)
        button.setToolTip(tip)
        button.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        return button

    def _gemini_row(self) -> QWidget:
        box = QWidget()
        row = QHBoxLayout(box)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(8)
        # signed in: avatar | name / e-mail | ✓ Connected | refresh | logout
        self.account_box = QFrame()
        self.account_box.setObjectName("CapAccountBox")
        self.account_box.setFixedHeight(48)
        inner = QHBoxLayout(self.account_box)
        inner.setContentsMargins(8, 0, 6, 0)
        inner.setSpacing(10)
        self.avatar = QLabel()
        self.avatar.setFixedSize(32, 32)
        inner.addWidget(self.avatar)
        names = QVBoxLayout()
        names.setSpacing(0)
        self.account_name = QLabel()
        self.account_name.setObjectName("CapAcctName")
        self.account_name.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        names.addWidget(self.account_name)
        self.account_email = QLabel()
        self.account_email.setObjectName("CapAcctEmail")
        self.account_email.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        names.addWidget(self.account_email)
        inner.addLayout(names, stretch=1)
        self.connected_pill = QLabel("✓  Connected")
        self.connected_pill.setObjectName("CapConnected")
        self.connected_pill.setFixedHeight(28)
        inner.addWidget(self.connected_pill)
        self.refresh_button = self._icon_button("refresh", "Refresh: check the Gemini connection")
        self.refresh_button.clicked.connect(self.check_account)
        inner.addWidget(self.refresh_button)
        self.logout_button = self._icon_button("log-out", "Logout: disconnect CMP's Gemini session")
        self.logout_button.clicked.connect(self.logout)
        inner.addWidget(self.logout_button)
        row.addWidget(self.account_box, stretch=1)
        # signed out: ● Not logged in | Google account, no API key | [Login] | refresh
        self.signed_out = QFrame()
        self.signed_out.setObjectName("CapSignedOut")
        self.signed_out.setFixedHeight(48)
        out_row = QHBoxLayout(self.signed_out)
        out_row.setContentsMargins(10, 0, 6, 0)
        out_row.setSpacing(10)
        self.login_pill = _pill("Not logged in", "bad")
        out_row.addWidget(self.login_pill)
        note = QLabel("Google account, no API key")
        note.setObjectName("DlHint")
        out_row.addWidget(note, stretch=1)
        self.login_button = QPushButton("Login")
        self.login_button.setObjectName("CapLoginButton")
        self.login_button.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.login_button.setFixedHeight(32)
        self.login_button.clicked.connect(self.open_gemini)
        out_row.addWidget(self.login_button)
        self.check_button = self._icon_button("refresh", "Refresh: check the Gemini connection")
        self.check_button.clicked.connect(self.check_account)
        out_row.addWidget(self.check_button)
        row.addWidget(self.signed_out, stretch=1)
        return box

    # ---------------------------------------------------------------- layout
    def _place_steps(self, rows: int) -> None:
        if rows == self._flow_rows:
            return
        self._flow_rows = rows
        widgets = [*self.steps.values(), *self.arrows]
        for widget in widgets:
            self.flow.removeWidget(widget)
        boxes = list(self.steps.values())
        for column in range(7):
            self.flow.setColumnStretch(column, 0)
        if rows == 1:
            for index, box in enumerate(boxes):
                self.flow.addWidget(box, 0, index * 2)
                self.flow.setColumnStretch(index * 2, 1)
                if index < 3:
                    self.flow.addWidget(self.arrows[index], 0, index * 2 + 1)
                    self.arrows[index].setText("→")
            for arrow in self.arrows:
                arrow.show()
        else:                       # narrow card: 2 x 2
            for index, box in enumerate(boxes):
                self.flow.addWidget(box, index // 2, (index % 2) * 2)
            self.flow.addWidget(self.arrows[0], 0, 1)
            self.flow.addWidget(self.arrows[2], 1, 1)
            self.flow.setColumnStretch(0, 1)
            self.flow.setColumnStretch(2, 1)
            self.arrows[1].hide()

    def resizeEvent(self, event) -> None:  # noqa: N802 - Qt name
        super().resizeEvent(event)
        from app import ui_scale

        self._place_steps(1 if ui_scale.design_width(self.width()) >= self.TWO_ROW_WIDTH else 2)

    # ---------------------------------------------------------------- state
    def refresh_ready(self) -> None:
        settings = ds.caption_settings()
        text, kind = settings.ready_state()
        set_pill(self.ready_pill, text, kind)
        backup = bool(settings.external_key.strip())          # v1.49.1: External API = DeepSeek backup
        step = self.steps["deepseek"]
        step.set_backup("External API" if backup else "", self.STEP_SPECS[1][2])
        step.setToolTip("Step 2: the DeepSeek API rewrites a messy / long caption in the same language."
                        + ("\nBackup: when DeepSeek fails (no key, error, no balance, timeout) the External API key "
                           "does the same rewrite before Gemini." if backup else ""))

    def _local_status(self, status) -> None:
        dot = {"ready": "#3E8E1C", "not_installed": "#9A9A92", "unsupported": "#C0392B",
               "runtime_missing": "#C98A0B"}.get(getattr(status, "state", ""), "#9A9A92")
        self.local_button.setIcon(_dot_icon(dot))
        self.local_button.setIconSize(QSize(18, 18))
        self.local_button.setToolTip(f"Local AI: {getattr(status, 'text', '')}")

    def toggle_advanced(self) -> None:
        if self.advanced.isVisible():
            self.advanced.hide()
        else:
            self.advanced.open_under(self.advanced_button)

    def toggle_local(self) -> None:
        if self.local_menu.isVisible():
            self.local_menu.hide()
            return
        self.local_menu.refresh()
        self.local_menu.open_under(self.local_button)

    # ---------------------------------------------------------------- Gemini login
    @staticmethod
    def _saved_account() -> dict:
        try:
            from app.services import gemini_caption

            return gemini_caption.saved_account()
        except Exception:  # noqa: BLE001
            return {}

    def show_account(self, signed_in: bool, info: dict | None = None) -> None:
        info = info or {}
        name = (info.get("name") or "").strip()
        email = (info.get("email") or "").strip()
        connected = bool(signed_in and (name or email))
        self.account_box.setVisible(connected)
        self.signed_out.setVisible(not connected)
        if not connected:
            return
        self.account_name.setText(name or email)
        self.account_email.setText(email if name else "")
        self.account_email.setVisible(bool(name and email))
        self.account_box.setToolTip(f"{name}\n{email}".strip())
        self.avatar.setPixmap(avatar_pixmap(info.get("avatar") or "", name or email, 32))

    def open_gemini(self) -> None:
        from app.services import gemini_web

        try:
            gemini_web.open_login_window()
        except Exception as error:  # noqa: BLE001 - Chrome missing
            QMessageBox.warning(self, "Gemini", str(error)[:300])
            return
        set_pill(self.login_pill, "Sign in, close the window, then Refresh", "warn")

    def check_account(self) -> None:
        if self._account_busy:
            return
        self._account_busy = True
        for button in (self.refresh_button, self.check_button, self.logout_button):
            button.setEnabled(False)
        self.show_account(False)
        set_pill(self.login_pill, "Checking…", "busy")
        from app.services import gemini_caption

        _run(self.signals, "account", gemini_caption.check_account)

    def logout(self) -> None:
        if self._account_busy:
            return
        if QMessageBox.question(self, "Gemini", "Log out of Gemini in CMP?\nAI captions with Gemini stop until you "
                                "log in again.") != QMessageBox.StandardButton.Yes:
            return
        self._account_busy = True
        set_pill(self.login_pill, "Logging out…", "busy")
        from app.services import gemini_caption

        _run(self.signals, "logout", gemini_caption.logout)

    def _on_result(self, what: str, payload) -> None:
        self._account_busy = False
        for button in (self.refresh_button, self.check_button, self.logout_button):
            button.setEnabled(True)
        if isinstance(payload, Exception):
            self.show_account(False)
            set_pill(self.login_pill, "Error" if what != "account" else "Check failed", "bad")
            self.login_pill.setToolTip(str(payload)[:300])
            return
        if what == "logout":
            self.show_account(False)
            set_pill(self.login_pill, "Not logged in", "bad")
            return
        signed_in, info = payload
        self.show_account(signed_in, info)
        if not signed_in:
            set_pill(self.login_pill, "Not logged in", "bad")

    def reload(self) -> None:
        self.refresh_ready()

    def showEvent(self, event) -> None:  # noqa: N802 - Qt name
        super().showEvent(event)
        if not getattr(self, "_local_checked", False):     # first show: Local AI status dot (GPU check, thread)
            self._local_checked = True
            self.local_menu.refresh()


def _dot_icon(color: str):
    """The cpu icon with a small status dot (Clipro's Local AI chip)."""
    from PySide6.QtGui import QIcon

    size = 18
    pix = QPixmap(size * 2, size * 2)
    pix.setDevicePixelRatio(2)
    pix.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pix)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.drawPixmap(QRectF(0, 2, 15, 15), pixmap("cpu", "#171717", 15), QRectF())
    painter.setPen(QColor("#FFFFFF"))
    painter.setBrush(QColor(color))
    painter.drawEllipse(QPointF(size - 4, 4), 3.5, 3.5)
    painter.end()
    return QIcon(pix)


def avatar_pixmap(path: str, name: str, size: int = 32) -> QPixmap:
    """Round profile picture; initials on a lime circle when there is none."""
    scale = 2
    out = QPixmap(size * scale, size * scale)
    out.fill(Qt.GlobalColor.transparent)
    painter = QPainter(out)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    clip = QPainterPath()
    clip.addEllipse(0, 0, size * scale, size * scale)
    painter.setClipPath(clip)
    source = QPixmap(path) if path and os.path.exists(path) else QPixmap()
    if not source.isNull():
        source = source.scaled(size * scale, size * scale, Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                               Qt.TransformationMode.SmoothTransformation)
        painter.drawPixmap(0, 0, source)
    else:
        painter.fillRect(out.rect(), QColor(LIME))
        painter.setPen(QColor("#171717"))
        font = QFont()
        font.setPixelSize(int(size * scale * 0.42))
        font.setBold(True)
        painter.setFont(font)
        letters = "".join(part[0] for part in (name or "?").replace("@", " ").split()[:2]).upper() or "?"
        painter.drawText(out.rect(), Qt.AlignmentFlag.AlignCenter, letters)
    painter.end()
    out.setDevicePixelRatio(scale)
    return out
