"""v1.36.0 clipboard import states shared by the Reels Grid cards and the List View rows.

``paint_spinner`` draws the lime "Fetching..." arc (mockup's first card); ``ImportSpinner`` is the small animated
widget used in a List View row. ``state_label`` gives the badge text of a state.
"""

from PySide6.QtCore import QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QWidget

LIME = "#C6F03A"
SPIN_STEP = 30          # degrees per tick
SPIN_INTERVAL = 60      # ms
STATE_LABELS = {"fetching": "Fetching...", "ready": "Ready", "failed": "Failed"}
PENDING_STATES = ("fetching", "failed", "loading")   # v1.46.0 "loading" = Online mix skeleton card


def state_label(state: str) -> str:
    return STATE_LABELS.get(state, "")


def is_pending(video) -> bool:
    """A placeholder row (fetching / failed) - no real media, actions disabled."""
    return getattr(video, "import_state", "") in PENDING_STATES


def paint_spinner(painter: QPainter, rect: QRectF, angle: int, width: float = 4.0, color: str = LIME) -> None:
    """A 270-degree lime arc rotated by ``angle`` (the spinner)."""
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    pen = QPen(QColor(color), width)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    painter.setPen(pen)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    inner = rect.adjusted(width / 2, width / 2, -width / 2, -width / 2)
    painter.drawArc(inner, int(-angle * 16), int(270 * 16))
    painter.restore()


class SpinnerClock:
    """One shared timer per spinner owner: ``angle`` advances while ``running``; ``callback`` repaints."""

    def __init__(self, owner: QWidget, callback):
        self.angle = 0
        self.timer = QTimer(owner)
        self.timer.setInterval(SPIN_INTERVAL)
        self.timer.timeout.connect(self._tick)
        self.callback = callback

    def _tick(self) -> None:
        self.angle = (self.angle + SPIN_STEP) % 360
        self.callback()

    def set_running(self, running: bool) -> None:
        if running and not self.timer.isActive():
            self.timer.start()
        elif not running and self.timer.isActive():
            self.timer.stop()

    @property
    def running(self) -> bool:
        return self.timer.isActive()


class ImportSpinner(QWidget):
    """Small animated lime spinner (List View "Fetching..." rows)."""

    def __init__(self, size: int = 16, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("ImportSpinner")
        self.setFixedSize(size, size)
        self.clock = SpinnerClock(self, self.update)
        self.clock.set_running(True)

    def paintEvent(self, _event):
        painter = QPainter(self)
        paint_spinner(painter, QRectF(self.rect()), self.clock.angle, max(2.0, self.width() / 7))
        painter.end()
