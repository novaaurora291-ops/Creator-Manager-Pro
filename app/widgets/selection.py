"""Shared multi-select building blocks (My Assets v1.11.0, Creators v1.20.0).

- `SelectCheck`: code-drawn lime checkbox with a black tick.
- `SelectionBand`: the drag box drawn above a card grid (solid lime for My Assets, dashed lime for Creators).
- `RubberBandHost`: scroll content of a card grid. A left-drag that starts on empty space draws the band and emits
  its rectangle (host coordinates) live; a plain click on empty space emits ``emptyClicked``; right-click on empty
  space emits ``contextRequested``. Ctrl while dragging adds to the current selection (``additive``).
- Pure helpers (`band_hits`, `band_selection`, `toggle_key`, `context_targets`) hold the selection math so both pages
  (and the tests) share one implementation.
"""

from PySide6.QtCore import QPoint, QPointF, QRect, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QCursor, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import QAbstractButton, QWidget

from app import theme


# --------------------------------------------------------------------------- selection math

def band_hits(items, rect: QRect) -> set:
    """Keys whose geometry intersects the drag box. `items` = iterable of (key, QRect)."""
    if rect.isNull() or rect.isEmpty():
        return set()
    return {key for key, geometry in items if geometry.intersects(rect)}


def band_selection(base, hits, additive: bool) -> set:
    """Selection while / after dragging: the hits alone, or added to the selection that existed before (Ctrl)."""
    return (set(base) if additive else set()) | set(hits)


def toggle_key(selected, key) -> set:
    """Ctrl+click: flip one key."""
    return set(selected) ^ {key}


def context_targets(clicked, ordered_selection: list) -> list:
    """Who a right-click action applies to: the whole selection when the clicked item is part of it (or the click
    was on empty space), otherwise only the clicked item."""
    if clicked is None or clicked in ordered_selection:
        return list(ordered_selection)
    return [clicked]


# --------------------------------------------------------------------------- widgets

class SelectCheck(QAbstractButton):
    """Small code-drawn checkbox shown on multi-selected cards / rows: lime fill, black tick (v1.11.0)."""

    SIZE = 20

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("AssetSelectCheck")
        self.setCheckable(True)
        self.setFixedSize(self.SIZE, self.SIZE)
        self.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.setToolTip("Selected - click to unselect")

    def sizeHint(self) -> QSize:
        return QSize(self.SIZE, self.SIZE)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        box = QRectF(1, 1, self.SIZE - 2, self.SIZE - 2)
        if self.isChecked():
            painter.setPen(QPen(QColor("#1A1A17"), 1.4))
            painter.setBrush(QColor("#C6F012"))
            painter.drawRoundedRect(box, 4, 4)
            pen = QPen(QColor("#111111"), 2.0)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
            painter.setPen(pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawPolyline(QPolygonF([QPointF(5.5, 10.2), QPointF(8.6, 13.3), QPointF(14.6, 6.9)]))
        else:
            painter.setPen(QPen(QColor(theme.c("#B9BBB0")), 1.2))
            painter.setBrush(QColor(theme.c("#FFFFFF")))
            painter.drawRoundedRect(box, 4, 4)
        painter.end()


class SelectionBand(QWidget):
    """Lime, semi-transparent drag box drawn above the cards while dragging (mouse passes through)."""

    def __init__(self, parent: QWidget, dashed: bool = False, object_name: str = "AssetSelectionBand"):
        super().__init__(parent)
        self.dashed = dashed
        self.setObjectName(object_name)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground)
        self.hide()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        if self.dashed:
            pen = QPen(QColor(122, 178, 10, 235), 1.6, Qt.PenStyle.DashLine)
            pen.setDashPattern([5, 3])
            painter.setPen(pen)
            painter.setBrush(QColor(198, 240, 18, 38))
        else:
            painter.setPen(QPen(QColor(124, 190, 20, 230), 1.5))
            painter.setBrush(QColor(198, 240, 18, 60))
        painter.drawRoundedRect(QRectF(self.rect()).adjusted(0.75, 0.75, -0.75, -0.75), 4, 4)
        painter.end()


class RubberBandHost(QWidget):
    """Card-grid scroll content with rubber-band selection on empty space (see module docstring)."""

    bandChanged = Signal(QRect, bool)
    bandFinished = Signal()
    emptyClicked = Signal()
    contextRequested = Signal(QPoint)

    DRAG_THRESHOLD = 4

    def __init__(self, parent: QWidget | None = None, object_name: str = "AssetCardsHost", dashed: bool = False,
                 band_name: str = "AssetSelectionBand"):
        super().__init__(parent)
        self.setObjectName(object_name)
        self.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self.band = SelectionBand(self, dashed, band_name)
        self._origin: QPoint | None = None
        self._dragging = False
        self._additive = False

    def band_rect(self, point: QPoint) -> QRect:
        return QRect(self._origin, point).normalized() if self._origin is not None else QRect()

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.setFocus(Qt.FocusReason.MouseFocusReason)
            self._origin = event.position().toPoint()
            self._dragging = False
            self._additive = bool(event.modifiers() & Qt.KeyboardModifier.ControlModifier)
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:
        if self._origin is None:
            return super().mouseMoveEvent(event)
        point = event.position().toPoint()
        if not self._dragging and (point - self._origin).manhattanLength() < self.DRAG_THRESHOLD:
            return
        self._dragging = True
        rect = self.band_rect(point)
        self.band.setGeometry(rect)
        self.band.show()
        self.band.raise_()
        self.bandChanged.emit(rect, self._additive)
        event.accept()

    def mouseReleaseEvent(self, event) -> None:
        if event.button() != Qt.MouseButton.LeftButton or self._origin is None:
            return super().mouseReleaseEvent(event)
        dragged = self._dragging
        self._origin = None
        self._dragging = False
        self.band.hide()
        if dragged:
            self.bandFinished.emit()
        elif not self._additive:
            self.emptyClicked.emit()
        event.accept()

    def contextMenuEvent(self, event) -> None:
        self.contextRequested.emit(event.globalPos())
        event.accept()
