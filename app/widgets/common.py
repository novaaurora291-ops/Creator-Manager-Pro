from PySide6.QtCore import QPointF, QRect, QSize, Qt, Signal
from PySide6.QtGui import QColor, QCursor, QPainter, QPalette, QPen, QPixmap
from PySide6.QtWidgets import (
    QFrame,
    QGraphicsDropShadowEffect,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from app import theme
from app.resources.icons import icon, pixmap


class Card(QFrame):
    def __init__(self, stat: bool = False, shadow: bool = False, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("StatCard" if stat else "SectionCard")
        if shadow:
            effect = QGraphicsDropShadowEffect(self)
            effect.setBlurRadius(18)
            effect.setOffset(0, 2)
            effect.setColor(QColor(40, 45, 28, 12))
            self.setGraphicsEffect(effect)


class IconLabel(QLabel):
    def __init__(self, name: str, size: int = 20, color: str = "#171717", parent: QWidget | None = None):
        super().__init__(parent)
        self.setPixmap(pixmap(name, color, size))
        self.setFixedSize(size, size)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)


class ElidedLabel(QLabel):
    def __init__(self, text: str = "", parent: QWidget | None = None):
        super().__init__(parent)
        self._full_text = ""
        self.setMinimumWidth(0)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self.setText(text)

    def setText(self, text: str) -> None:
        self._full_text = text
        self.setToolTip(text)
        self._update_text()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._update_text()

    def _update_text(self) -> None:
        available = max(0, self.width())
        super().setText(self.fontMetrics().elidedText(self._full_text, Qt.TextElideMode.ElideRight, available))


class IconValueLabel(ElidedLabel):
    """v1.39.0: an elided value with a small icon (platform logo / country flag) drawn right before the text.

    Creator Details puts it in the right-hand value column: ``(logo) YouTube`` stays right-aligned, the icon moves
    with the text, and the text elides before it would push the icon out.
    """

    GAP = 6

    def value_pixmap(self) -> QPixmap | None:
        return getattr(self, "_value_pixmap", None)

    def set_value_pixmap(self, image: QPixmap | None) -> None:
        self._value_pixmap = image if image is not None and not image.isNull() else None
        self._update_text()
        self.updateGeometry()
        self.update()

    def _icon_room(self) -> int:
        image = self.value_pixmap()
        return 0 if image is None else round(image.deviceIndependentSize().width()) + self.GAP

    def _update_text(self) -> None:
        available = max(0, self.width() - self._icon_room())
        QLabel.setText(self, self.fontMetrics().elidedText(self._full_text, Qt.TextElideMode.ElideRight, available))

    def sizeHint(self) -> QSize:  # noqa: N802 - Qt name
        hint = super().sizeHint()
        image = self.value_pixmap()
        if image is None:
            return hint
        size = image.deviceIndependentSize()
        return QSize(self.fontMetrics().horizontalAdvance(self._full_text) + self._icon_room() + 2,
                     max(hint.height(), round(size.height())))

    def paintEvent(self, event) -> None:  # noqa: N802 - Qt name
        image = self.value_pixmap()
        if image is None:
            super().paintEvent(event)
            return
        rect = self.contentsRect()
        text = QLabel.text(self)
        text_width = self.fontMetrics().horizontalAdvance(text)
        room = self._icon_room()
        if self.alignment() & Qt.AlignmentFlag.AlignRight:
            text_x = rect.right() + 1 - text_width
        elif self.alignment() & Qt.AlignmentFlag.AlignHCenter:
            text_x = rect.left() + (rect.width() - text_width + room) // 2
        else:
            text_x = rect.left() + room
        size = image.deviceIndependentSize()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        icon_y = rect.top() + (rect.height() - size.height()) / 2
        painter.drawPixmap(QPointF(text_x - room, icon_y), image)
        self.style().drawItemText(painter, QRect(text_x, rect.top(), text_width + 1, rect.height()),
                                  int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter), self.palette(),
                                  self.isEnabled(), text, QPalette.ColorRole.WindowText)
        painter.end()


class IconTile(QFrame):
    def __init__(self, name: str, size: int = 46, icon_size: int = 24, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("IconTile")
        self.setFixedSize(size, size)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        label = IconLabel(name, icon_size)
        label.setFixedSize(size, size)
        layout.addWidget(label, alignment=Qt.AlignmentFlag.AlignCenter)


class IconButton(QToolButton):
    def __init__(self, name: str, tooltip: str = "", size: int = 36, icon_size: int = 19, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("TopBarButton")
        self.setIcon(icon(name, size=icon_size))
        self.setIconSize(QSize(icon_size, icon_size))
        self.setFixedSize(size, size)
        self.setToolTip(tooltip)
        self.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))


class Pill(QLabel):
    def __init__(self, text: str, background: str = "#F1F1EC", color: str = "#55554E", parent: QWidget | None = None):
        super().__init__(text, parent)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setStyleSheet(
            f"background: {background}; color: {color}; border-radius: 7px; "
            "padding: 3px 9px; font-size: 11px; font-weight: 500;"
        )
        self.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)


class ViewAllButton(QPushButton):
    def __init__(self, text: str = "View All", parent: QWidget | None = None):
        super().__init__(text, parent)
        self.setObjectName("ViewAllButton")
        self.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))


class SectionHeader(QWidget):
    def __init__(self, title: str, parent: QWidget | None = None):
        super().__init__(parent)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        label = QLabel(title)
        label.setObjectName("SectionTitle")
        layout.addWidget(label)
        layout.addStretch()
        self.actions = layout


class ProgressRing(QWidget):
    def __init__(self, value: int, size: int = 58, parent: QWidget | None = None):
        super().__init__(parent)
        self.value = value
        self.setFixedSize(size, size)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        side = min(self.width(), self.height()) - 10
        rect = self.rect().adjusted(5, 5, -5, -5)
        width = max(5, side // 10)
        painter.setPen(QPen(QColor(theme.c("#ECEDE5")), width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        painter.drawArc(rect, 0, 360 * 16)
        painter.setPen(QPen(QColor("#A7E526"), width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        painter.drawArc(rect, 90 * 16, -int(360 * 16 * self.value / 100))
        painter.setPen(QColor(theme.c("#363A29")))
        font = self.font()
        font.setPointSizeF(max(8.0, side / 6.2))
        font.setBold(True)
        painter.setFont(font)
        painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, f"{self.value}%")
        painter.end()


class SparkBars(QWidget):
    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setFixedSize(34, 34)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        heights = [12, 19, 26, 32]
        colors = ["#D0EF9D", "#C0E986", "#DCE8CD", "#E3E5DA"]
        for i, height in enumerate(heights):
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(colors[i]))
            painter.drawRoundedRect(2 + i * 8, 34 - height, 6, height, 2, 2)
        painter.end()


class StatCard(Card):
    def __init__(self, data: dict, parent: QWidget | None = None):
        super().__init__(stat=True, parent=parent)
        self.setFixedHeight(80)  # v1.34.0: compact so the Dashboard fits a maximized window (was 112)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(13, 8, 11, 8)
        layout.setSpacing(9)
        layout.addWidget(IconTile(data["icon"], 44, 23), alignment=Qt.AlignmentFlag.AlignVCenter)

        content = QVBoxLayout()
        content.setSpacing(0)
        content.setContentsMargins(0, 0, 0, 0)
        label = QLabel(data["label"])
        label.setObjectName("StatLabel")
        label.setWordWrap(True)
        content.addWidget(label)
        value = QLabel(data["value"])
        value.setObjectName("StatValue")
        content.addWidget(value)
        if "trend" in data:
            trend = QLabel("↗  " + data["trend"])
            trend.setObjectName("TrendLabel")
            content.addWidget(trend)
        else:
            detail = QLabel(data["detail"])
            detail.setObjectName("MutedText")
            detail.setStyleSheet("font-size: 11px;")
            content.addWidget(detail)
        layout.addLayout(content, stretch=1)
        if "progress" in data:
            layout.addWidget(ProgressRing(data["progress"], 52), alignment=Qt.AlignmentFlag.AlignVCenter)
        elif data.get("spark"):
            layout.addWidget(SparkBars(), alignment=Qt.AlignmentFlag.AlignBottom)


class ClickableRow(QFrame):
    clicked = Signal()

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))

    def mouseReleaseEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()
        super().mouseReleaseEvent()
