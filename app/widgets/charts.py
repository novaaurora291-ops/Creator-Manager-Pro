from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import QWidget

from app.data.sample_data import PLATFORMS, VIDEO_ACTIVITY


class DonutChart(QWidget):
    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setMinimumSize(130, 118)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        side = min(self.width(), self.height()) - 14
        x = (self.width() - side) / 2
        y = (self.height() - side) / 2
        ring_width = max(15, int(side * .145))
        rect = QRectF(x + ring_width / 2, y + ring_width / 2, side - ring_width, side - ring_width)
        start_angle = 90 * 16
        total = sum(item[1] for item in PLATFORMS)
        for _, value, _, color in PLATFORMS:
            span = int(360 * 16 * value / total)
            painter.setPen(QPen(QColor(color), ring_width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.FlatCap))
            painter.drawArc(rect, start_angle, -span)
            start_angle -= span

        # v1.34.0: centre text sized from the ring's inner hole, so a compact chart never overlaps the ring
        center = self.rect().center()
        hole = max(1.0, side - 2 * ring_width)
        painter.setPen(QColor("#171717"))
        font = QFont(self.font())
        font.setPixelSize(max(12, int(hole * 0.30)))
        font.setBold(True)
        painter.setFont(font)
        value_height = font.pixelSize() * 1.25
        painter.drawText(QRectF(0, center.y() - value_height * 0.78, self.width(), value_height),
                         Qt.AlignmentFlag.AlignCenter, str(total))
        painter.setPen(QColor("#68685F"))
        font.setPixelSize(max(8, min(13, int(hole * 0.125))))
        font.setBold(False)
        painter.setFont(font)
        painter.drawText(QRectF(0, center.y() + value_height * 0.22, self.width(), font.pixelSize() * 1.5),
                         Qt.AlignmentFlag.AlignCenter, "Total Assets")
        painter.end()


class ActivityBarChart(QWidget):
    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setMinimumSize(310, 122)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        left, right, top, bottom = 31, 6, 10, 25
        chart = QRectF(left, top, max(1, self.width() - left - right), max(1, self.height() - top - bottom))
        maximum = 40
        label_font = QFont(self.font())
        label_font.setPointSizeF(9.5)
        painter.setFont(label_font)

        for value in range(0, maximum + 1, 10):
            y = chart.bottom() - chart.height() * value / maximum
            painter.setPen(QPen(QColor("#EBEBE4"), 1))
            painter.drawLine(int(chart.left()), int(y), int(chart.right()), int(y))
            painter.setPen(QColor("#717168"))
            painter.drawText(QRectF(0, y - 9, left - 7, 18), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, str(value))

        group_width = chart.width() / len(VIDEO_ACTIVITY)
        bar_width = max(5, min(12, group_width * .24))
        gap = 3
        for i, (label, downloaded, uploaded) in enumerate(VIDEO_ACTIVITY):
            center = chart.left() + group_width * (i + .5)
            downloaded_height = chart.height() * downloaded / maximum
            uploaded_height = chart.height() * uploaded / maximum
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor("#B3EB38"))
            painter.drawRoundedRect(QRectF(center - bar_width - gap / 2, chart.bottom() - downloaded_height, bar_width, downloaded_height), 2, 2)
            painter.setBrush(QColor("#20201E"))
            painter.drawRoundedRect(QRectF(center + gap / 2, chart.bottom() - uploaded_height, bar_width, uploaded_height), 2, 2)
            painter.setPen(QColor("#696960"))
            painter.drawText(QRectF(center - group_width / 2, chart.bottom() + 5, group_width, 17), Qt.AlignmentFlag.AlignCenter, label)
        painter.setPen(QPen(QColor("#A9A99D"), 1))
        painter.drawLine(int(chart.left()), int(chart.bottom()), int(chart.right()), int(chart.bottom()))
        painter.end()
