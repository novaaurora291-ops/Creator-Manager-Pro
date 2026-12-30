"""v1.65.6 Music Swap status on a reel card (owner mockup mock_ms_card.png, approved 2026-12-30).

One painted strip over the lower part of the card's picture, one state at a time:
- queued:   "In queue #2" + Cancel
- running:  "Making new music 62%" + lime bar + "Step 2 of 3 - Generating" + Cancel (x)
- ready:    "New music ready" + Play new + Review
- done:     small "New music" chip (kept after Review)
- found / nomusic: small grey chip ("Music found" / "No music found")
- failed:   "Music swap failed" + Retry
It sits on the video picture, so its colours are fixed (dark glass, white text, lime) in light and dark mode.
"""
from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QCursor, QFont, QFontMetrics, QPainter, QPainterPath
from PySide6.QtWidgets import QWidget

LIME = "#D7FF59"
GLASS = QColor(17, 17, 15, 205)
WHITE = QColor("#FFFFFF")
SOFT = QColor(255, 255, 255, 185)
TRACK = QColor(255, 255, 255, 60)
FAILED = QColor("#F28B82")

STATE_FOR_STATUS = {"New music": "ready", "Muted": "ready", "Music kept": "done", "Music found": "found",
                    "No music": "nomusic", "Failed": "failed", "Paused": "failed"}


def strip_state(queue_state: str, music_status: str) -> str:
    """What the card shows: the live queue first, then the saved result."""
    if queue_state in ("queued", "running"):
        return queue_state
    if music_status in ("Waiting", "Checking", "Swapping"):
        return ""                      # left over from a run that ended with CMP (not in the queue any more)
    return STATE_FOR_STATUS.get(music_status, "")


class MusicStrip(QWidget):
    cancelClicked = Signal()
    playClicked = Signal()
    reviewClicked = Signal()
    retryClicked = Signal()

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("ReelMusicStrip")
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setMouseTracking(True)
        self.state = ""
        self.percent = 0
        self.step = 1
        self.step_label = ""
        self.position = 0
        self.note = ""
        self._buttons: dict[str, QRectF] = {}
        self._hover = ""
        self.hide()

    # ------------------------------------------------------------------ state
    def set_state(self, state: str, percent: int = 0, step: int = 1, step_label: str = "", position: int = 0,
                  note: str = "") -> None:
        values = (state or "", max(0, min(100, int(percent))), int(step), step_label or "", int(position), note or "")
        if values == (self.state, self.percent, self.step, self.step_label, self.position, self.note):
            return
        self.state, self.percent, self.step, self.step_label, self.position, self.note = values
        self.setVisible(bool(self.state))
        # a chip only shows a result: clicks / drags go through to the picture under it
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, self.chip_only())
        self.setToolTip(self._tip())
        self.update()

    def _tip(self) -> str:
        return {"queued": "Waiting for Music Swap - one video at a time",
                "running": f"Music Swap: step {self.step} of 3 - {self.step_label}",
                "ready": f"New music added{(' - ' + self.note) if self.note else ''}. Play it or Review.",
                "done": f"New music{(' - ' + self.note) if self.note else ''}",
                "found": "Music found (only marked)", "nomusic": "No background music found - nothing to swap",
                "failed": f"Music Swap failed{(': ' + self.note) if self.note else ''}"}.get(self.state, "")

    def preferred_height(self) -> int:
        return {"running": 58, "ready": 64, "queued": 30, "failed": 30}.get(self.state, 24)

    def chip_only(self) -> bool:
        return self.state in ("done", "found", "nomusic")

    # ------------------------------------------------------------------ paint
    def _font(self, size: int, bold: bool = True) -> QFont:
        font = QFont(self.font())
        font.setPixelSize(size)
        font.setBold(bold)
        return font

    def paintEvent(self, _event):
        if not self.state:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        self._buttons = {}
        rect = QRectF(self.rect())
        if self.chip_only():
            text = {"done": "New music", "found": "Music found", "nomusic": "No music found"}[self.state]
            font = self._font(11)
            width = QFontMetrics(font).horizontalAdvance(text) + 32
            chip = QRectF(0, 0, min(rect.width(), width), rect.height())
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(LIME) if self.state == "done" else GLASS)
            painter.drawRoundedRect(chip, chip.height() / 2, chip.height() / 2)
            dark = self.state == "done"
            self._note_icon(painter, QPointF(chip.left() + 13, chip.center().y()), QColor("#1F2A0E") if dark else WHITE)
            painter.setFont(font)
            painter.setPen(QColor("#1F2A0E") if dark else WHITE)
            painter.drawText(chip.adjusted(24, 0, -6, 0), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, text)
            return
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(GLASS)
        painter.drawRoundedRect(rect, 10, 10)
        inner = rect.adjusted(10, 6, -10, -6)
        if self.state == "queued":
            self._note_icon(painter, QPointF(inner.left() + 6, inner.center().y()), SOFT)
            painter.setFont(self._font(12))
            painter.setPen(WHITE)
            text_rect = inner.adjusted(18, 0, -60, 0)
            painter.drawText(text_rect, Qt.AlignmentFlag.AlignVCenter, f"In queue #{max(1, self.position)}")
            self._link(painter, "cancel", "Cancel", inner)
        elif self.state == "running":
            top = QRectF(inner.left(), inner.top(), inner.width(), 16)
            painter.setFont(self._font(12))
            painter.setPen(WHITE)
            painter.drawText(top.adjusted(0, 0, -50, 0), Qt.AlignmentFlag.AlignVCenter, "Making new music")
            painter.drawText(top.adjusted(0, 0, -22, 0), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight,
                             f"{self.percent}%")
            close = QRectF(top.right() - 16, top.top(), 16, 16)
            self._buttons["cancel"] = close.adjusted(-4, -4, 4, 4)
            painter.setPen(QColor(LIME) if self._hover == "cancel" else SOFT)
            painter.drawLine(close.topLeft() + QPointF(4, 4), close.bottomRight() - QPointF(4, 4))
            painter.drawLine(QPointF(close.right() - 4, close.top() + 4), QPointF(close.left() + 4, close.bottom() - 4))
            bar = QRectF(inner.left(), top.bottom() + 5, inner.width(), 4)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(TRACK)
            painter.drawRoundedRect(bar, 2, 2)
            painter.setBrush(QColor(LIME))
            painter.drawRoundedRect(QRectF(bar.left(), bar.top(), bar.width() * self.percent / 100, bar.height()), 2, 2)
            painter.setFont(self._font(10, False))
            painter.setPen(SOFT)
            painter.drawText(QRectF(inner.left(), bar.bottom() + 3, inner.width(), 14), Qt.AlignmentFlag.AlignVCenter,
                             f"Step {self.step} of 3 - {self.step_label}")
        elif self.state == "ready":
            title = QRectF(inner.left(), inner.top(), inner.width(), 18)
            self._note_icon(painter, QPointF(title.left() + 6, title.center().y()), QColor(LIME))
            painter.setFont(self._font(12))
            painter.setPen(WHITE)
            painter.drawText(title.adjusted(18, 0, 0, 0), Qt.AlignmentFlag.AlignVCenter, "New music ready")
            row = QRectF(inner.left(), title.bottom() + 6, inner.width(), 24)
            half = (row.width() - 8) / 2
            self._button(painter, "play", "Play new", QRectF(row.left(), row.top(), half, row.height()), False)
            self._button(painter, "review", "Review", QRectF(row.left() + half + 8, row.top(), half, row.height()), True)
        elif self.state == "failed":
            painter.setFont(self._font(12))
            painter.setPen(FAILED)
            painter.drawText(inner.adjusted(0, 0, -50, 0), Qt.AlignmentFlag.AlignVCenter,
                             "Paused" if self.note.lower().startswith("paused") else "Music swap failed")
            self._link(painter, "retry", "Retry", inner)

    def _note_icon(self, painter: QPainter, center: QPointF, color: QColor) -> None:
        painter.save()
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(color)
        painter.drawEllipse(QPointF(center.x() - 2.5, center.y() + 3), 2.6, 2.2)
        path = QPainterPath()
        path.addRect(QRectF(center.x() - 0.2, center.y() - 5, 1.4, 8))
        path.addRect(QRectF(center.x() - 0.2, center.y() - 5, 5, 1.6))
        painter.drawPath(path)
        painter.restore()

    def _link(self, painter: QPainter, name: str, text: str, inner: QRectF) -> None:
        font = self._font(11)
        width = QFontMetrics(font).horizontalAdvance(text) + 4
        area = QRectF(inner.right() - width, inner.top(), width, inner.height())
        self._buttons[name] = area.adjusted(-6, -4, 4, 4)
        painter.setFont(font)
        painter.setPen(QColor(LIME) if self._hover == name else SOFT)
        painter.drawText(area, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight, text)
        if self._hover == name:
            painter.drawLine(QPointF(area.left() + 2, area.center().y() + 8), QPointF(area.right(), area.center().y() + 8))

    def _button(self, painter: QPainter, name: str, text: str, area: QRectF, primary: bool) -> None:
        self._buttons[name] = area
        hover = self._hover == name
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(LIME) if primary else (QColor("#F4F4EF") if hover else WHITE))
        if primary and hover:
            painter.setBrush(QColor("#C8F23C"))
        painter.drawRoundedRect(area, 7, 7)
        painter.setFont(self._font(11))
        painter.setPen(QColor("#111111"))
        painter.drawText(area, Qt.AlignmentFlag.AlignCenter, text)

    # ------------------------------------------------------------------ mouse
    def button_at(self, point) -> str:
        return next((name for name, area in self._buttons.items() if area.contains(QPointF(point))), "")

    def mouseMoveEvent(self, event):
        hover = self.button_at(event.position())
        if hover != self._hover:
            self._hover = hover
            self.setCursor(QCursor(Qt.CursorShape.PointingHandCursor if hover else Qt.CursorShape.ArrowCursor))
            self.update()
        event.accept()

    def leaveEvent(self, event):
        if self._hover:
            self._hover = ""
            self.update()
        super().leaveEvent(event)

    def mousePressEvent(self, event):
        event.accept()                  # never start a drag / inline play from the strip

    def mouseReleaseEvent(self, event):
        name = self.button_at(event.position())
        signal = {"cancel": self.cancelClicked, "play": self.playClicked, "review": self.reviewClicked,
                  "retry": self.retryClicked}.get(name)
        if signal is not None and event.button() == Qt.MouseButton.LeftButton:
            signal.emit()
        event.accept()

    def click(self, name: str) -> bool:
        """Tests: press a painted button by name (it must be on the strip now)."""
        if not self._buttons:
            self.repaint() if self.isVisible() else self.grab()
        signal = {"cancel": self.cancelClicked, "play": self.playClicked, "review": self.reviewClicked,
                  "retry": self.retryClicked}.get(name)
        if name not in self._buttons or signal is None:
            return False
        signal.emit()
        return True
