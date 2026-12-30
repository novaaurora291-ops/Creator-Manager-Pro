"""Video Manager status tabs (v1.42.1, owner mockup A): clean underline tabs instead of boxed chips.

Each tab = small status icon + label (dark grey) + count in a small rounded pill (light grey; Failed soft red,
Downloading soft blue). The active tab is bold black with a 3 px lime underline and a lime count pill. The row sits on
a thin light-grey baseline. Tabs never elide: at narrow widths the row scrolls horizontally (the page's scroll area).

``StatusTab.text()`` stays "Label (count)" (the page and older tests read it); the tab paints the parts itself.
"""

import re

from PySide6.QtCore import QRectF, QSize, Qt
from PySide6.QtGui import QColor, QCursor, QFont, QFontMetricsF, QPainter, QPainterPath

from app import theme
from PySide6.QtWidgets import QPushButton, QSizePolicy, QWidget

from app.resources.icons import icon

STATUS_ICONS = {
    "All Videos": "list", "Pending Download": "clock", "Downloading": "download", "Downloaded": "check",
    "Failed": "alert-triangle", "Pending Upload": "upload", "Scheduled": "calendar", "Uploaded": "cloud-check",
    "Favorites": "star", "Music Swap": "music",
}
# count pill (background, text) when the tab is not active
PILL_COLORS = {"Failed": ("#FDE8E6", "#B23F3F"), "Downloading": ("#E3EEFC", "#2F64B3")}
PILL_DEFAULT = ("#EFEFEA", "#55554E")
PILL_ACTIVE = ("#D7FF59", "#1F2A0E")
LABEL_COLOR = "#44443E"
ACTIVE_COLOR = "#111111"
UNDERLINE = "#A7E526"
UNDERLINE_PX = 3

_COUNT = re.compile(r"^(.*?)\s*\((\d[\d,]*)\)\s*$")


def split_text(text: str) -> tuple[str, str]:
    """'All Videos (720)' -> ('All Videos', '720'); no count -> (text, '')."""
    match = _COUNT.match(text or "")
    return (match.group(1), match.group(2)) if match else (text or "", "")


class StatusTab(QPushButton):
    """One underline tab. ``status`` = the tab's label key (icon + pill colours)."""

    PAD_X = 10          # left / right padding (design px)
    ICON = 15
    GAP = 6
    PILL_PAD = 7
    PILL_H = 18

    def __init__(self, status: str, parent: QWidget | None = None):
        super().__init__(status, parent)
        self.status = status
        self.setObjectName("StatusTab")
        self.setCheckable(True)
        self.setFlat(True)
        self.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.toggled.connect(lambda *_: self.updateGeometry())

    # ----- parts
    @property
    def label(self) -> str:
        return split_text(self.text())[0]

    @property
    def count(self) -> str:
        return split_text(self.text())[1]

    def pill_colors(self) -> tuple[str, str]:
        if self.isChecked():
            return PILL_ACTIVE
        return PILL_COLORS.get(self.status, PILL_DEFAULT)

    def _fonts(self) -> tuple[QFont, QFont]:
        label = QFont(self.font())
        label.setBold(self.isChecked())
        pill = QFont(self.font())
        if self.font().pixelSize() > 0:          # QSS font-size in px
            pill.setPixelSize(max(9, round(self.font().pixelSize() * .82)))
        else:
            pill.setPointSizeF(max(6.5, self.font().pointSizeF() * .82))
        pill.setBold(True)
        return label, pill

    def _scale(self) -> float:
        from app import ui_scale

        return max(.85, ui_scale.current_factor())

    def _metrics(self):
        s = self._scale()
        label_font, pill_font = self._fonts()
        bold = QFont(label_font)
        bold.setBold(True)   # width of the bold text, so the tab does not jump when it becomes active
        label_w = QFontMetricsF(bold).horizontalAdvance(self.label)
        pill_w = QFontMetricsF(pill_font).horizontalAdvance(self.count) + 2 * self.PILL_PAD * s if self.count else 0
        return s, label_font, pill_font, label_w, pill_w

    def sizeHint(self) -> QSize:
        s, label_font, _pill, label_w, pill_w = self._metrics()
        width = 2 * self.PAD_X * s + self.ICON * s + self.GAP * s + label_w + (self.GAP * s + pill_w if pill_w else 0)
        height = max(QFontMetricsF(label_font).height(), self.PILL_H * s) + 2 * 9 * s + UNDERLINE_PX
        return QSize(int(width + .999), int(height + .999))

    def minimumSizeHint(self) -> QSize:
        return self.sizeHint()

    def paintEvent(self, _event) -> None:
        s, label_font, pill_font, label_w, pill_w = self._metrics()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        active = self.isChecked()
        hover = self.underMouse() and not active
        colour = ACTIVE_COLOR if active or hover else LABEL_COLOR
        body = QRectF(0, 0, self.width(), self.height() - UNDERLINE_PX)
        x = self.PAD_X * s
        size = self.ICON * s
        icon(STATUS_ICONS.get(self.status, "list"), colour, int(round(size))).paint(
            p, int(x), int(body.center().y() - size / 2), int(round(size)), int(round(size)))
        x += size + self.GAP * s
        p.setFont(label_font)
        p.setPen(QColor(theme.c(colour)))
        p.drawText(QRectF(x, body.top(), label_w + 2, body.height()), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                   self.label)
        x += label_w + self.GAP * s
        if pill_w:
            background, text = self.pill_colors()
            h = self.PILL_H * s
            pill = QRectF(x, body.center().y() - h / 2, pill_w, h)
            path = QPainterPath()
            path.addRoundedRect(pill, h / 2, h / 2)
            p.fillPath(path, QColor(theme.c(background, "bg")))
            p.setFont(pill_font)
            p.setPen(QColor(text if background == PILL_ACTIVE[0] else theme.c(text)))
            p.drawText(pill, Qt.AlignmentFlag.AlignCenter, self.count)
        if active:
            p.fillRect(QRectF(0, self.height() - UNDERLINE_PX, self.width(), UNDERLINE_PX), QColor(UNDERLINE))
        elif hover:
            p.fillRect(QRectF(0, self.height() - 1, self.width(), 1), QColor(theme.c("#CFCFC7")))
        p.end()

    def enterEvent(self, event) -> None:
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self.update()
        super().leaveEvent(event)
