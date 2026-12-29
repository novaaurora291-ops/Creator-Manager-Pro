import math
from dataclasses import dataclass

from PySide6.QtCore import QPointF, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QConicalGradient, QFont, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QSizePolicy, QWidget

from app import theme
from app.data.demo_mode import demo_data_enabled
from app.data.sample_data import PLATFORMS, VIDEO_ACTIVITY
from app.resources.icons import platform_color, platform_logo
from app.services.platforms import normalize_platform, platform_label


# --------------------------------------------------------------------------- v1.40.0 platform distribution donut

PLATFORM_ORDER = ("instagram", "facebook", "youtube", "tiktok", "")
INSTAGRAM_GRADIENT = ("#F56040", "#E1306C", "#C13584")   # clockwise end -> start of the Instagram segment
EMPTY_RING_COLOR = "#ECECE5"
SEAM_COLOR = QColor(255, 255, 255, 215)                  # faint white seam between two segments
RING_RATIO = 0.23                                        # ring thickness / outer diameter
LOGO_RATIO = 0.60                                        # in-ring logo size / ring thickness
LOGO_FIT = 1.5                                           # arc length a segment needs per logo size to show one


def format_percent(count: int, total: int) -> str:
    """'50%', '25%', '12.5%' (one decimal, trailing .0 dropped); '0%' when there is nothing to share."""
    if total <= 0:
        return "0%"
    value = round(count * 100 / total, 1)
    return f"{value:.1f}".rstrip("0").rstrip(".") + "%"


@dataclass(frozen=True)
class PlatformSlice:
    key: str            # app.services.platforms key ("" = unknown / other)
    label: str
    count: int
    percent: str        # format_percent text
    color: str


def platform_slices(items) -> list[PlatformSlice]:
    """Rows of the donut + legend from ``(platform, count, ...)`` items (extra tuple fields ignored).

    Platforms are merged by key (aliases / casing), empty counts dropped, known platforms in the usual order with the
    unknown / other bucket last. Percentages come from the counts, never from stored percent strings."""
    counts: dict[str, int] = {}
    for item in items or ():
        platform, count = item[0], int(item[1] or 0)
        if count <= 0:
            continue
        key = normalize_platform(platform)
        counts[key] = counts.get(key, 0) + count
    total = sum(counts.values())
    order = {key: index for index, key in enumerate(PLATFORM_ORDER)}
    return [PlatformSlice(key, platform_label(key), counts[key], format_percent(counts[key], total), platform_color(key))
            for key in sorted(counts, key=lambda k: order.get(k, len(order)))]


def donut_geometry(width: float, height: float) -> tuple[QPointF, float, float]:
    """(centre, outer radius, inner radius) of the ring drawn in a ``width`` x ``height`` widget."""
    side = max(1.0, min(width, height) - 4)
    outer = side / 2
    return QPointF(width / 2, height / 2), outer, outer - max(8.0, side * RING_RATIO)


def segment_angles(slices: list[PlatformSlice]) -> list[tuple[float, float]]:
    """(start, span) in Qt degrees (counter-clockwise from 3 o'clock): clockwise from 12 o'clock, span < 0."""
    total = sum(s.count for s in slices)
    result, start = [], 90.0
    for item in slices:
        span = -360.0 * item.count / total if total else 0.0
        result.append((start, span))
        start += span
    return result


def logo_rects(width: float, height: float, slices: list[PlatformSlice]) -> list[QRectF | None]:
    """Where each segment's logo goes: a square centred on the ring's middle line at the segment's middle angle,
    small enough to stay inside the ring (its corners never reach past either ring edge). None when the segment is too
    short to hold the logo without crossing into its neighbours."""
    center, outer, inner = donut_geometry(width, height)
    ring = outer - inner
    middle = (outer + inner) / 2
    size = ring * LOGO_RATIO
    rects = []
    for start, span in segment_angles(slices):
        if abs(span) < 359.9 and middle * math.radians(abs(span)) < size * LOGO_FIT:
            rects.append(None)
            continue
        angle = math.radians(start + span / 2)
        x = center.x() + middle * math.cos(angle)
        y = center.y() - middle * math.sin(angle)
        rects.append(QRectF(x - size / 2, y - size / 2, size, size))
    return rects


class DonutChart(QWidget):
    """v1.40.0 Platform Distribution donut: brand-coloured segments with faint white seams, each platform's white logo
    inside its own segment (hidden when the segment is too small), total + "Total Assets" in the hole. Always square:
    its width follows the height the card gives it."""

    MIN_SIDE = 96

    def __init__(self, items=None, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("PlatformDonut")
        self.setMinimumSize(self.MIN_SIDE, self.MIN_SIDE)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Expanding)
        self.slices: list[PlatformSlice] = []
        self.set_items((PLATFORMS if demo_data_enabled() else []) if items is None else items)   # v1.46.2

    @property
    def total(self) -> int:
        return sum(item.count for item in self.slices)

    def set_items(self, items) -> None:
        self.slices = platform_slices(items)
        self.update()

    def logo_rects(self) -> list[QRectF | None]:
        return logo_rects(self.width(), self.height(), self.slices)

    def sizeHint(self) -> QSize:
        side = max(self.MIN_SIDE, self.height())
        return QSize(side, side)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        side = max(self.MIN_SIDE, self.height())
        if self.width() != side:
            self.setFixedWidth(side)  # stay round: no empty band left / right of the ring

    def _segment_path(self, center: QPointF, outer: float, inner: float, start: float, span: float) -> QPainterPath:
        outer_rect = QRectF(center.x() - outer, center.y() - outer, 2 * outer, 2 * outer)
        inner_rect = QRectF(center.x() - inner, center.y() - inner, 2 * inner, 2 * inner)
        path = QPainterPath()
        if abs(span) >= 359.9:
            path.setFillRule(Qt.FillRule.OddEvenFill)
            path.addEllipse(outer_rect)
            path.addEllipse(inner_rect)
            return path
        path.arcMoveTo(outer_rect, start)
        path.arcTo(outer_rect, start, span)
        path.arcTo(inner_rect, start + span, -span)
        path.closeSubpath()
        return path

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        center, outer, inner = donut_geometry(self.width(), self.height())
        painter.setPen(Qt.PenStyle.NoPen)
        if not self.slices:
            painter.setBrush(QColor(theme.c(EMPTY_RING_COLOR)))
            painter.drawPath(self._segment_path(center, outer, inner, 90, -360))
        angles = segment_angles(self.slices)
        for item, (start, span) in zip(self.slices, angles):
            if item.key == "instagram":
                gradient = QConicalGradient(center, start + span)
                fraction = min(1.0, abs(span) / 360)
                first, middle, last = INSTAGRAM_GRADIENT
                gradient.setColorAt(0.0, QColor(first))
                gradient.setColorAt(fraction / 2, QColor(middle))
                gradient.setColorAt(fraction, QColor(last))
                if fraction < 1.0:
                    gradient.setColorAt(1.0, QColor(last))
                painter.setBrush(gradient)
            else:
                painter.setBrush(QColor(item.color))
            painter.drawPath(self._segment_path(center, outer, inner, start, span))
        if len(self.slices) > 1:  # seams on every segment boundary
            painter.setPen(QPen(SEAM_COLOR, max(1.5, (outer - inner) * 0.07), Qt.PenStyle.SolidLine, Qt.PenCapStyle.FlatCap))
            for start, _span in angles:
                angle = math.radians(start)
                direction = QPointF(math.cos(angle), -math.sin(angle))
                painter.drawLine(center + direction * (inner - 0.5), center + direction * (outer + 0.5))
            painter.setPen(Qt.PenStyle.NoPen)
        for item, rect in zip(self.slices, self.logo_rects()):
            if rect is None:
                continue
            knockout = INSTAGRAM_GRADIENT[1] if item.key == "instagram" else item.color
            painter.drawPixmap(rect, platform_logo(item.key, max(1, round(rect.width())), "#FFFFFF", knockout),
                               QRectF())

        # centre text sized from the ring's inner hole, so a compact chart never overlaps the ring
        hole = max(1.0, 2 * inner)
        painter.setPen(QColor(theme.c("#171717")))
        font = QFont(self.font())
        font.setPixelSize(max(12, int(hole * 0.32)))
        font.setBold(True)
        painter.setFont(font)
        value_height = font.pixelSize() * 1.25
        painter.drawText(QRectF(0, center.y() - value_height * 0.78, self.width(), value_height),
                         Qt.AlignmentFlag.AlignCenter, str(self.total))
        painter.setPen(QColor(theme.c("#4F4F48")))
        font.setPixelSize(max(8, min(14, int(hole * 0.14))))
        font.setBold(False)
        painter.setFont(font)
        painter.drawText(QRectF(0, center.y() + value_height * 0.22, self.width(), font.pixelSize() * 1.5),
                         Qt.AlignmentFlag.AlignCenter, "Total Assets")
        painter.end()


ACTIVITY_SCALES = (4, 8, 20, 40, 80, 200, 400, 800, 2000, 4000, 8000, 20000)


def activity_maximum(items) -> int:
    """v1.46.2: y-axis top for the bars - the smallest 'nice' value >= the largest bar (40 for the demo data)."""
    top = max((max(int(down or 0), int(up or 0)) for _label, down, up in items or ()), default=0)
    return next((scale for scale in ACTIVITY_SCALES if scale >= top), top)


class ActivityBarChart(QWidget):
    """Downloaded / Uploaded bars per date group. v1.46.2: ``items`` = (label, downloaded, uploaded) rows from the
    real database (app/services/dashboard_data.py); the sample rows only with CMP_DEMO_DATA=1."""

    def __init__(self, items=None, parent: QWidget | None = None):
        super().__init__(parent)
        self.setMinimumSize(310, 122)
        self.items = list((VIDEO_ACTIVITY if demo_data_enabled() else []) if items is None else items)

    def set_items(self, items) -> None:
        self.items = list(items or [])
        self.update()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        left, right, top, bottom = 31, 6, 10, 25
        chart = QRectF(left, top, max(1, self.width() - left - right), max(1, self.height() - top - bottom))
        items = self.items
        maximum = max(1, activity_maximum(items))
        label_font = QFont(self.font())
        label_font.setPointSizeF(9.5)
        painter.setFont(label_font)

        for value in range(0, maximum + 1, max(1, maximum // 4)):
            y = chart.bottom() - chart.height() * value / maximum
            painter.setPen(QPen(QColor(theme.c("#EBEBE4")), 1))
            painter.drawLine(int(chart.left()), int(y), int(chart.right()), int(y))
            painter.setPen(QColor(theme.c("#717168")))
            painter.drawText(QRectF(0, y - 9, left - 7, 18), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, str(value))

        group_width = chart.width() / max(1, len(items))
        bar_width = max(5, min(12, group_width * .24))
        gap = 3
        for i, (label, downloaded, uploaded) in enumerate(items):
            center = chart.left() + group_width * (i + .5)
            downloaded_height = chart.height() * downloaded / maximum
            uploaded_height = chart.height() * uploaded / maximum
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(theme.c("#B3EB38")))
            painter.drawRoundedRect(QRectF(center - bar_width - gap / 2, chart.bottom() - downloaded_height, bar_width, downloaded_height), 2, 2)
            painter.setBrush(QColor(theme.c("#20201E")))
            painter.drawRoundedRect(QRectF(center + gap / 2, chart.bottom() - uploaded_height, bar_width, uploaded_height), 2, 2)
            painter.setPen(QColor(theme.c("#696960")))
            painter.drawText(QRectF(center - group_width / 2, chart.bottom() + 5, group_width, 17), Qt.AlignmentFlag.AlignCenter, label)
        painter.setPen(QPen(QColor(theme.c("#A9A99D")), 1))
        painter.drawLine(int(chart.left()), int(chart.bottom()), int(chart.right()), int(chart.bottom()))
        painter.end()
