"""v1.58.0 Settings redesign (owner-approved mockups): the shared building blocks of the new Settings look.

* ``Toggle``       iOS-style switch, lime (#D4F94E) track when on, white knob, animated (custom painted)
* ``SetCard``      rounded white card with a soft shadow, big title (+ optional subtitle / header widget), ``body``
* ``ToggleRow``    "label ........ [toggle]" row; ``rows_with_dividers`` puts thin lines between rows
* ``Segmented``    pill segmented control (API | Web Chat, CUDA | Vulkan, 720p | 1080p | Best ...)
* ``StatusChip``   small rounded status chip (Ready / Busy / Installed ...)
* ``GaugeRing``    ring gauge (free VRAM)

Styling lives in theme.qss (block "v1.58.0 Settings redesign", objectNames ``Set*``); colours that are painted (toggle,
ring) are constants here.
"""

from __future__ import annotations

from PySide6.QtCore import Property, QEasingCurve, QPropertyAnimation, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QCursor, QFont, QPainter, QPen
from PySide6.QtWidgets import (
    QAbstractButton,
    QButtonGroup,
    QFrame,
    QGraphicsDropShadowEffect,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from app import theme

LIME = "#D4F94E"
LIME_DARK = "#B9DF2E"
CHARCOAL = "#1F1F1D"
OFF_TRACK = "#E7E7E1"


class Toggle(QAbstractButton):
    """iOS-style switch (46 x 26 design px). Checkable; ``toggled(bool)``; the knob slides."""

    def __init__(self, checked: bool = False, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("SetToggle")
        self.setCheckable(True)
        self.setChecked(checked)
        self.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.setFixedSize(46, 26)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self._pos = 1.0 if checked else 0.0
        self._anim = QPropertyAnimation(self, b"knob", self)
        self._anim.setDuration(140)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.toggled.connect(self._animate)

    def sizeHint(self) -> QSize:  # noqa: N802 - Qt name
        return QSize(46, 26)

    def _get_knob(self) -> float:
        return self._pos

    def _set_knob(self, value: float) -> None:
        self._pos = value
        self.update()

    knob = Property(float, _get_knob, _set_knob)

    def _animate(self, checked: bool) -> None:
        self._anim.stop()
        if not self.isVisible():
            self._set_knob(1.0 if checked else 0.0)
            return
        self._anim.setStartValue(self._pos)
        self._anim.setEndValue(1.0 if checked else 0.0)
        self._anim.start()

    def paintEvent(self, _event) -> None:  # noqa: N802 - Qt name
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        track = QRectF(0.5, 0.5, w - 1, h - 1)
        on = QColor(LIME)
        off = QColor(theme.c(OFF_TRACK))
        t = self._pos
        color = QColor(int(off.red() + (on.red() - off.red()) * t), int(off.green() + (on.green() - off.green()) * t),
                       int(off.blue() + (on.blue() - off.blue()) * t))
        painter.setPen(QPen(QColor(LIME_DARK if t > 0.5 else theme.c("#D6D6CE")), 1))
        painter.setBrush(color)
        painter.drawRoundedRect(track, track.height() / 2, track.height() / 2)
        margin = 3
        knob = h - 2 * margin
        x = margin + (w - 2 * margin - knob) * t
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(0, 0, 0, 28))
        painter.drawEllipse(QRectF(x, margin + 1, knob, knob))
        painter.setBrush(QColor("#FFFFFF"))
        painter.setPen(QPen(QColor(0, 0, 0, 18), 1))
        painter.drawEllipse(QRectF(x, margin, knob, knob))
        if self.hasFocus():
            painter.setPen(QPen(QColor(theme.c(CHARCOAL)), 1.2))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect(track, track.height() / 2, track.height() / 2)
        painter.end()


def shadow(widget: QWidget, blur: int = 30, dy: int = 4, alpha: int = 16) -> None:
    effect = QGraphicsDropShadowEffect(widget)
    effect.setBlurRadius(blur)
    effect.setOffset(0, dy)
    effect.setColor(QColor(40, 40, 25, alpha))
    widget.setGraphicsEffect(effect)


class SetCard(QFrame):
    """White rounded card (radius 22) with a soft shadow: title (24 px bold), optional subtitle, ``body``."""

    def __init__(self, title: str, subtitle: str = "", parent: QWidget | None = None, object_name: str = "SetCard"):
        super().__init__(parent)
        self.setObjectName(object_name)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        shadow(self)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(24, 20, 24, 22)
        outer.setSpacing(12)
        self.header = QHBoxLayout()
        self.header.setSpacing(10)
        self.title_label = QLabel(title)
        self.title_label.setObjectName("SetCardTitle")
        self.header.addWidget(self.title_label, stretch=1)
        outer.addLayout(self.header)
        self.subtitle_label = QLabel(subtitle)
        self.subtitle_label.setObjectName("SetCardSub")
        self.subtitle_label.setWordWrap(True)
        self.subtitle_label.setVisible(bool(subtitle))
        outer.addWidget(self.subtitle_label)
        self.body = QVBoxLayout()
        self.body.setSpacing(10)
        outer.addLayout(self.body)
        self.outer = outer


def divider() -> QFrame:
    line = QFrame()
    line.setObjectName("SetDivider")
    line.setFixedHeight(1)
    return line


class ToggleRow(QWidget):
    """"label ........ [toggle]" (+ an optional small badge before the toggle, + an optional hint under the label)."""

    def __init__(self, text: str, checked: bool = False, hint: str = "", badge: str = "",
                 parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("SetRow")
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 6, 0, 6)
        row.setSpacing(12)
        texts = QVBoxLayout()
        texts.setSpacing(2)
        self.label = QLabel(text)
        self.label.setObjectName("SetRowLabel")
        self.label.setWordWrap(True)
        texts.addWidget(self.label)
        self.hint = QLabel(hint)
        self.hint.setObjectName("SetRowHint")
        self.hint.setWordWrap(True)
        self.hint.setVisible(bool(hint))
        texts.addWidget(self.hint)
        row.addLayout(texts, stretch=1)
        self.badge = QLabel(badge)
        self.badge.setObjectName("SetBadge")
        self.badge.setVisible(bool(badge))
        row.addWidget(self.badge, alignment=Qt.AlignmentFlag.AlignVCenter)
        self.toggle = Toggle(checked)
        self.toggle.setAccessibleName(text)
        row.addWidget(self.toggle, alignment=Qt.AlignmentFlag.AlignVCenter)

    def mousePressEvent(self, event) -> None:  # noqa: N802 - a click on the label flips the switch too
        if event.button() == Qt.MouseButton.LeftButton:
            self.toggle.click()
        super().mousePressEvent(event)


def rows_with_dividers(layout: QVBoxLayout, rows: list[QWidget]) -> None:
    for index, row in enumerate(rows):
        if index:
            layout.addWidget(divider())
        layout.addWidget(row)


class Segmented(QFrame):
    """Pill segmented control; ``changed(key)`` when the user picks another segment."""

    changed = Signal(str)

    def __init__(self, items, current: str = "", parent: QWidget | None = None, height: int = 38):
        super().__init__(parent)
        self.setObjectName("SetSegment")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        row = QHBoxLayout(self)
        row.setContentsMargins(3, 3, 3, 3)
        row.setSpacing(2)
        self.group = QButtonGroup(self)
        self.group.setExclusive(True)
        self.buttons: dict[str, QPushButton] = {}
        for key, text in items:
            button = QPushButton(text)
            button.setObjectName("SetSegmentButton")
            button.setCheckable(True)
            button.setFixedHeight(height - 6)
            button.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
            button.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            button.setMinimumWidth(button.fontMetrics().horizontalAdvance(text) + 34)
            button.clicked.connect(lambda _c=False, value=key: self._picked(value))
            self.group.addButton(button)
            row.addWidget(button)
            self.buttons[key] = button
        self.setFixedHeight(height)
        self.set_current(current or (items[0][0] if items else ""))

    def current(self) -> str:
        return next((key for key, button in self.buttons.items() if button.isChecked()), "")

    def set_current(self, key: str) -> None:
        if key in self.buttons:
            self.buttons[key].setChecked(True)

    def _picked(self, key: str) -> None:
        self.changed.emit(key)


class StatusChip(QLabel):
    """Rounded status chip; kind = ok | warn | bad | muted | busy | dark."""

    def __init__(self, text: str = "", kind: str = "muted", parent: QWidget | None = None):
        super().__init__(text, parent)
        self.setObjectName("SetChip")
        self.set(text, kind)

    def set(self, text: str, kind: str = "muted") -> None:
        self.setText(text)
        self.setProperty("kind", kind)
        self.style().unpolish(self)
        self.style().polish(self)
        self.setVisible(bool(text))


class GaugeRing(QWidget):
    """Ring gauge: ``fraction`` of the ring in lime, a big value + a small caption in the middle."""

    def __init__(self, parent: QWidget | None = None, size: int = 148):
        super().__init__(parent)
        self.setObjectName("SetGauge")
        self.setFixedSize(size, size)
        self.fraction = 0.0
        self.value = ""
        self.caption = ""

    def set_value(self, fraction: float, value: str, caption: str) -> None:
        self.fraction = max(0.0, min(1.0, float(fraction)))
        self.value, self.caption = value, caption
        self.update()

    def paintEvent(self, _event) -> None:  # noqa: N802 - Qt name
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        side = min(self.width(), self.height())
        thick = max(8.0, side * 0.085)
        rect = QRectF(thick / 2 + 1, thick / 2 + 1, side - thick - 2, side - thick - 2)
        pen = QPen(QColor(theme.c("#EEF6D2")), thick)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(pen)
        painter.drawArc(rect, 0, 360 * 16)
        if self.fraction > 0:
            pen.setColor(QColor(LIME_DARK))
            painter.setPen(pen)
            painter.drawArc(rect, 90 * 16, int(-360 * 16 * self.fraction))
        painter.setPen(QColor(theme.c("#171717")))
        font = QFont(self.font())
        font.setPixelSize(max(12, int(side * 0.17)))
        font.setWeight(QFont.Weight.Bold)
        painter.setFont(font)
        value_rect = QRectF(0, side * 0.30, side, side * 0.24)
        painter.drawText(value_rect, Qt.AlignmentFlag.AlignCenter, self.value)
        font.setPixelSize(max(10, int(side * 0.10)))
        font.setWeight(QFont.Weight.Normal)
        painter.setFont(font)
        painter.setPen(QColor(theme.c("#55554E")))
        painter.drawText(QRectF(side * 0.12, side * 0.54, side * 0.76, side * 0.2), Qt.AlignmentFlag.AlignCenter,
                         self.caption)
        painter.end()


def ghost_button(text: str, icon_name: str = "", tooltip: str = "", height: int = 40) -> QPushButton:
    from app.resources.icons import icon

    button = QPushButton(f"  {text}" if icon_name else text)
    button.setObjectName("SetGhostButton")
    if icon_name:
        button.setIcon(icon(icon_name, "#171717", 18))
        button.setIconSize(QSize(18, 18))
    button.setFixedHeight(height)
    button.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
    button.setToolTip(tooltip)
    return button


def primary_button(text: str, icon_name: str = "", tooltip: str = "", height: int = 40) -> QPushButton:
    button = ghost_button(text, icon_name, tooltip, height)
    button.setObjectName("SetPrimaryButton")
    return button
