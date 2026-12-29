"""Asset Details > Recent Performance card (v1.42.0) and the in-app Performance page (v1.50.0, was a window).

Both draw only real synced data (see ``app.services.asset_performance``). Charts are QPainter widgets in the style of
the Dashboard charts (lime bars / line, light grid, small grey labels); no chart library.
"""

from datetime import datetime

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QCursor, QFont, QImage, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import (
    QButtonGroup,
    QComboBox,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from app import theme
from app.resources.icons import icon
from app.services.asset_performance import (
    RANGES,
    WEEKS,
    PerfVideo,
    Summary,
    export_csv,
    format_compact,
    relative_date,
    summarize,
    utc_now,
)
from app.widgets.common import ElidedLabel, IconLabel

LIME = "#B3EB38"
LIME_DARK = "#4C8520"
GRID = "#EBEBE4"
AXIS_TEXT = "#77776F"


def _font(widget: QWidget, size: float, bold: bool = False) -> QFont:
    from app import ui_scale

    font = QFont(widget.font())
    # charts follow the page's UI scale (v1.50.0: the Performance page too); a chart can opt out with
    # scale_fonts = False
    factor = max(.85, ui_scale.current_factor()) if getattr(widget, "scale_fonts", True) else 1.0
    font.setPointSizeF(size * factor)
    font.setBold(bold)
    return font


def _week_label(start: datetime) -> str:
    local = start.astimezone()
    return f"{local.day} {local.strftime('%b')}"


def sync_line(state: dict) -> str:
    from app.services.youtube_sync import SOURCE_NAME, format_local

    if state.get("syncing"):
        return f"Syncing from {SOURCE_NAME}…"
    last = state.get("last_sync_at", "")
    if not last:
        return f"Never synced · Source: {SOURCE_NAME}"
    return f"Last sync: {format_local(last, '%d %b %Y, %I:%M %p')} · Source: {SOURCE_NAME}"


# --------------------------------------------------------------------------- charts
class BarChart(QWidget):
    """Vertical bars (oldest -> newest). The newest bar is dark green. ``axis`` draws a light y grid with labels."""

    clicked = Signal()

    def __init__(self, parent: QWidget | None = None, axis: bool = False, clickable: bool = False):
        super().__init__(parent)
        self.values: list[int] = []
        self.labels: list[str] = []
        self.tips: list[str] = []
        self.axis = axis
        self.clickable = clickable
        self.setMinimumHeight(96)
        if clickable:
            self.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
            self.setToolTip("Open Performance details")

    def set_data(self, values, labels, tips=()) -> None:
        self.values, self.labels, self.tips = [int(v or 0) for v in values], list(labels), list(tips)
        self.update()

    def mouseReleaseEvent(self, event) -> None:
        if self.clickable and event.button() == Qt.MouseButton.LeftButton and self.rect().contains(event.position().toPoint()):
            self.clicked.emit()
        super().mouseReleaseEvent(event)

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        font = _font(self, 8.5 if self.axis else 7.5)
        p.setFont(font)
        metrics = p.fontMetrics()
        count = max(1, len(self.values))
        maximum = max(self.values or [0])
        top_value = maximum
        left = 0
        if self.axis:
            top_value = max(4, -(-maximum // 4) * 4) if maximum <= 40 else _nice_max(maximum)   # whole-number ticks
            left = max(metrics.horizontalAdvance(format_compact(top_value * step / 4)) for step in range(5)) + 6
        chart = QRectF(left + 2, 6, max(1, self.width() - left - 4), max(1, self.height() - 6 - metrics.height() - 6))
        if self.axis:
            for step in range(5):
                value = top_value * step / 4
                y = chart.bottom() - chart.height() * step / 4
                p.setPen(QPen(QColor(theme.c(GRID)), 1))
                p.drawLine(QPointF(chart.left(), y), QPointF(chart.right(), y))
                p.setPen(QColor(theme.c(AXIS_TEXT)))
                p.drawText(QRectF(0, y - 8, left - 4, 16), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                           format_compact(value))
        group = chart.width() / count
        bar = max(3.0, min(34.0, group * .62))
        labels = self.labels
        if labels and max(metrics.horizontalAdvance(t) for t in labels) > group - 2:
            labels = [f"W{i + 1}" for i in range(len(labels))]
        every = 1
        if labels:
            while max(metrics.horizontalAdvance(t) for t in labels) * 1.0 > group * every - 2 and every < count:
                every += 1
        for index, value in enumerate(self.values):
            centre = chart.left() + group * (index + .5)
            height = chart.height() * value / top_value if top_value else 0
            height = max(height, 2.0)
            last = index == len(self.values) - 1
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(LIME_DARK if last and value else (LIME if value else "#ECECE5")))
            p.drawRoundedRect(QRectF(centre - bar / 2, chart.bottom() - height, bar, height), 3, 3)
            if index < len(labels) and index % every == 0:
                p.setPen(QColor(theme.c(AXIS_TEXT)))
                p.drawText(QRectF(centre - group * every / 2, chart.bottom() + 4, group * every, metrics.height()),
                           Qt.AlignmentFlag.AlignCenter, labels[index])
        p.setPen(QPen(QColor(theme.c("#DCDCD4")), 1))
        p.drawLine(QPointF(chart.left(), chart.bottom()), QPointF(chart.right(), chart.bottom()))
        p.end()

    def event(self, event) -> bool:
        if event.type() == event.Type.ToolTip and self.tips and self.values:
            from PySide6.QtWidgets import QToolTip

            index = min(len(self.values) - 1, max(0, int(event.pos().x() / max(1, self.width() / len(self.values)))))
            if index < len(self.tips):
                QToolTip.showText(event.globalPos(), self.tips[index], self)
                return True
        return super().event(event)


def _nice_max(value: float) -> float:
    if value <= 0:
        return 4
    for base in (1, 2, 4, 6, 8, 10):   # /4 gives round ticks
        magnitude = 10 ** (len(str(int(value))) - 1)
        if base * magnitude >= value:
            return base * magnitude
    return value


class AreaChart(QWidget):
    """'Views over time': lime line over a soft lime gradient, light y grid, a few x labels."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.values: list[int] = []
        self.labels: list[str] = []
        self.setMinimumHeight(150)

    def set_data(self, values, labels) -> None:
        self.values, self.labels = [int(v or 0) for v in values], list(labels)
        self.update()

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setFont(_font(self, 8.5))
        metrics = p.fontMetrics()
        top_value = _nice_max(max(self.values or [0]))
        left = max(metrics.horizontalAdvance(format_compact(top_value * step / 4)) for step in range(5)) + 8
        chart = QRectF(left, 8, max(1, self.width() - left - 8), max(1, self.height() - 8 - metrics.height() - 8))
        for step in range(5):
            y = chart.bottom() - chart.height() * step / 4
            p.setPen(QPen(QColor(theme.c(GRID)), 1))
            p.drawLine(QPointF(chart.left(), y), QPointF(chart.right(), y))
            p.setPen(QColor(theme.c(AXIS_TEXT)))
            p.drawText(QRectF(0, y - 8, left - 5, 16), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                       format_compact(top_value * step / 4))
        count = len(self.values)
        if count:
            dx = chart.width() / max(1, count - 1)
            points = [QPointF(chart.left() + (dx * i if count > 1 else chart.width() / 2),
                              chart.bottom() - chart.height() * v / top_value) for i, v in enumerate(self.values)]
            line = QPainterPath(points[0])
            for a, b in zip(points, points[1:]):     # smooth curve through the points (monotone-ish midpoints)
                mid = (a.x() + b.x()) / 2
                line.cubicTo(QPointF(mid, a.y()), QPointF(mid, b.y()), b)
            area = QPainterPath(line)
            area.lineTo(points[-1].x(), chart.bottom())
            area.lineTo(points[0].x(), chart.bottom())
            area.closeSubpath()
            gradient = QLinearGradient(0, chart.top(), 0, chart.bottom())
            gradient.setColorAt(0, QColor(179, 235, 56, 150))
            gradient.setColorAt(1, QColor(179, 235, 56, 18))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(gradient)
            p.drawPath(area)
            p.setPen(QPen(QColor(theme.c("#93CC22")), 2.4))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawPath(line)
            if self.labels:
                widest = max(metrics.horizontalAdvance(t) for t in self.labels) + 14
                every = max(1, int(widest * count / max(1, chart.width())) + 1)
                p.setPen(QColor(theme.c(AXIS_TEXT)))
                for i, text in enumerate(self.labels):
                    if i % every:
                        continue
                    x = points[i].x()
                    rect = QRectF(x - widest / 2, chart.bottom() + 5, widest, metrics.height())
                    rect.moveLeft(max(0, min(rect.left(), self.width() - widest)))
                    p.drawText(rect, Qt.AlignmentFlag.AlignCenter, text)
        p.end()


class Sparkline(QWidget):
    """A video's dated view counts across syncs (only drawn for videos with 2+ counts)."""

    def __init__(self, points, parent: QWidget | None = None):
        super().__init__(parent)
        self.points = [int(v) for _t, v in points]
        self.setFixedSize(84, 24)
        if len(points) >= 2:
            first, last = points[0], points[-1]
            self.setToolTip(f"{len(points)} counts from {first[0].astimezone():%d %b} to {last[0].astimezone():%d %b}:"
                            f" {first[1]:,} → {last[1]:,} views")

    def paintEvent(self, _event) -> None:
        if len(self.points) < 2:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        low, high = min(self.points), max(self.points)
        span = (high - low) or 1
        w, h = self.width() - 4, self.height() - 6
        pts = [QPointF(2 + w * i / (len(self.points) - 1), 3 + h - h * (v - low) / span) for i, v in enumerate(self.points)]
        path = QPainterPath(pts[0])
        for point in pts[1:]:
            path.lineTo(point)
        fill = QPainterPath(path)
        fill.lineTo(pts[-1].x(), self.height())
        fill.lineTo(pts[0].x(), self.height())
        fill.closeSubpath()
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(179, 235, 56, 60))
        p.drawPath(fill)
        p.setPen(QPen(QColor(theme.c("#93CC22")), 1.6))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPath(path)
        p.end()


def change_chip(change: float | None) -> QLabel:
    chip = QLabel()
    chip.setObjectName("PerfChangeChip")
    set_change_chip(chip, change)
    return chip


def set_change_chip(chip: QLabel, change: float | None, suffix: str = " vs prev.") -> None:
    if change is None:
        chip.hide()
        return
    up = change >= 0
    chip.setText(f"{'▲' if up else '▼'} {abs(change):g}%{suffix}")
    chip.setProperty("trend", "up" if up else "down")
    chip.style().unpolish(chip)
    chip.style().polish(chip)
    chip.show()


# --------------------------------------------------------------------------- Recent Performance card
class AssetPerformanceCard(QFrame):
    """Compact Recent Performance (mockup B): Total views (30d) + change chip, Views | Uploads toggle, 8-week bars,
    Videos / Best video / Avg/video, a muted Last sync line and "Details ›". Empty state when nothing is synced."""

    detailsRequested = Signal()
    syncRequested = Signal()

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("AssetPerformanceCard")
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Maximum)
        self.state: dict | None = None
        self.summary: Summary | None = None
        self.chart_metric = "views"
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        # --- filled state
        self.body = QWidget()
        self.body.setObjectName("PerfBody")
        body = QVBoxLayout(self.body)
        body.setContentsMargins(12, 10, 12, 8)
        body.setSpacing(4)
        head = QHBoxLayout()
        head.setSpacing(6)
        texts = QVBoxLayout()
        texts.setSpacing(0)
        self.total_caption = QLabel("Total views (30d)")
        self.total_caption.setObjectName("PerfCaption")
        self.total_caption.setToolTip("Summed views of the videos published in the last 30 days (YouTube RSS counts)")
        texts.addWidget(self.total_caption)
        number_row = QHBoxLayout()
        number_row.setSpacing(8)
        self.total_value = QLabel("—")
        self.total_value.setObjectName("PerfBigNumber")
        number_row.addWidget(self.total_value)
        self.change = change_chip(None)
        number_row.addWidget(self.change, alignment=Qt.AlignmentFlag.AlignVCenter)
        number_row.addStretch(1)
        texts.addLayout(number_row)
        head.addLayout(texts, stretch=1)
        segment = QFrame()
        segment.setObjectName("PerfSegment")
        seg = QHBoxLayout(segment)
        seg.setContentsMargins(2, 2, 2, 2)
        seg.setSpacing(0)
        self.toggle = QButtonGroup(self)
        self.toggle.setExclusive(True)
        self.views_button = self._segment_button("Views", seg)
        self.uploads_button = self._segment_button("Uploads", seg)
        self.views_button.setChecked(True)
        self.toggle.buttonClicked.connect(self._on_toggle)
        head.addWidget(segment, alignment=Qt.AlignmentFlag.AlignTop)
        body.addLayout(head)
        self.chart = BarChart(clickable=True)
        self.chart.setFixedHeight(124)
        self.chart.clicked.connect(self.detailsRequested)
        body.addWidget(self.chart)
        minis = QHBoxLayout()
        minis.setSpacing(0)
        self.mini: dict[str, QLabel] = {}
        for index, (key, caption) in enumerate((("videos", "Videos"), ("best", "Best video"), ("avg", "Avg/video"))):
            if index:
                line = QFrame()
                line.setObjectName("PerfDivider")
                line.setFixedWidth(1)
                minis.addWidget(line)
            cell = QVBoxLayout()
            cell.setSpacing(0)
            label = QLabel(caption)
            label.setObjectName("PerfMiniCaption")
            label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            cell.addWidget(label)
            value = QLabel("—")
            value.setObjectName("PerfMiniValue")
            value.setAlignment(Qt.AlignmentFlag.AlignCenter)
            cell.addWidget(value)
            self.mini[key] = value
            minis.addLayout(cell, stretch=1)
        body.addLayout(minis)
        self.channel_metrics = QLabel()
        self.channel_metrics.setObjectName("PerfMuted")
        self.channel_metrics.setWordWrap(True)
        self.channel_metrics.hide()
        body.addWidget(self.channel_metrics)
        outer.addWidget(self.body, stretch=1)

        # --- empty state
        self.empty = QWidget()
        self.empty.setObjectName("PerfEmpty")
        empty = QHBoxLayout(self.empty)
        empty.setContentsMargins(12, 10, 12, 10)
        empty.setSpacing(8)
        empty.addWidget(IconLabel("chart", 16, "#9A9A90"))
        empty_texts = QVBoxLayout()
        empty_texts.setSpacing(1)
        self.empty_title = QLabel("No performance data yet")
        self.empty_title.setObjectName("PerfEmptyTitle")
        empty_texts.addWidget(self.empty_title)
        self.empty_text = QLabel()
        self.empty_text.setObjectName("PerfMuted")
        self.empty_text.setWordWrap(True)
        empty_texts.addWidget(self.empty_text)
        empty.addLayout(empty_texts, stretch=1)
        self.empty_sync = QPushButton(" Sync Now")
        self.empty_sync.setObjectName("PerfSyncButton")
        self.empty_sync.setIcon(icon("refresh", size=13))
        self.empty_sync.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.empty_sync.clicked.connect(self.syncRequested)
        empty.addWidget(self.empty_sync, alignment=Qt.AlignmentFlag.AlignVCenter)
        outer.addWidget(self.empty)

        # --- stale + footer (both states)
        self.error = QLabel()
        self.error.setObjectName("YouTubeSyncError")
        self.error.setWordWrap(True)
        self.error.setContentsMargins(12, 0, 12, 4)
        self.error.hide()
        outer.addWidget(self.error)
        self.footer = QFrame()
        self.footer.setObjectName("PerfFooter")
        foot = QHBoxLayout(self.footer)
        foot.setContentsMargins(12, 5, 8, 5)
        foot.setSpacing(6)
        self.last_sync = ElidedLabel("")
        self.last_sync.setObjectName("YouTubeLastSync")
        foot.addWidget(self.last_sync, stretch=1)
        self.stale = QLabel("● Stale")
        self.stale.setObjectName("PerfStaleBadge")
        self.stale.hide()
        foot.addWidget(self.stale)
        self.details_link = QToolButton()
        self.details_link.setObjectName("PerfDetailsLink")
        self.details_link.setText("Details ›")
        self.details_link.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.details_link.clicked.connect(self.detailsRequested)
        foot.addWidget(self.details_link)
        outer.addWidget(self.footer)
        self.set_state(None)

    def _segment_button(self, text: str, layout: QHBoxLayout) -> QToolButton:
        button = QToolButton()
        button.setObjectName("PerfSegmentButton")
        button.setText(text)
        button.setCheckable(True)
        button.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.toggle.addButton(button)
        layout.addWidget(button)
        return button

    @property
    def has_data(self) -> bool:
        return bool(self.state and self.state.get("perf_videos"))

    def _on_toggle(self, button) -> None:
        self.set_metric("uploads" if button is self.uploads_button else "views")

    def set_metric(self, metric: str) -> None:
        self.chart_metric = metric
        (self.uploads_button if metric == "uploads" else self.views_button).setChecked(True)
        self._fill_chart()

    def _fill_chart(self) -> None:
        if self.summary is None:
            self.chart.set_data([], [])
            return
        buckets = self.summary.buckets
        uploads = self.chart_metric == "uploads"
        values = [b.uploads if uploads else b.views for b in buckets]
        tips = [f"{_week_label(b.start)} – {_week_label(b.end)}: {b.views:,} views · {b.uploads} upload"
                f"{'s' if b.uploads != 1 else ''}" for b in buckets]
        self.chart.set_data(values, [_week_label(b.start) for b in buckets], tips)

    def set_state(self, state: dict | None, now: datetime | None = None) -> None:
        """None = not a synced YouTube asset (sync unsupported); a dict = the page's youtube_state."""
        from app.services.youtube_sync import STATUS_STALE, format_local

        self.state = state
        videos: list[PerfVideo] = list((state or {}).get("perf_videos") or [])
        filled = bool(videos)
        self.body.setVisible(filled)
        self.empty.setVisible(not filled)
        self.details_link.setVisible(filled)
        self.footer.setVisible(state is not None)
        if state is None:
            self.summary = None
            self.empty_text.setText("Sync is available for YouTube channels saved in My Assets.")
            self.empty_sync.hide()
            self.stale.hide()
            self.error.hide()
            return
        syncing = bool(state.get("syncing"))
        self.empty_sync.setVisible(not filled)
        self.empty_sync.setEnabled(not syncing)
        self.empty_sync.setText(" Syncing…" if syncing else " Sync Now")
        self.empty_text.setText("Syncing…" if syncing else "Press Sync Now to read the channel's public feed.")
        self.last_sync.setText(sync_line(state))
        stale = state.get("sync_status") == STATUS_STALE
        self.stale.setVisible(stale)
        self.error.setVisible(stale)
        if stale:
            self.error.setText(f"Sync failed {format_local(state.get('sync_attempt_at', ''))}: "
                               f"{state.get('sync_error') or 'unknown error'}. Showing the last saved data.")
        metrics = state.get("metrics") or {}
        parts = [f"{caption} {int(metrics[key]['value']):,}" for key, caption in
                 (("subscribers", "Subscribers"), ("channel_views", "Channel views")) if metrics.get(key)]
        self.channel_metrics.setText(" · ".join(parts))
        self.channel_metrics.setVisible(bool(parts) and filled)
        if not filled:
            self.summary = None
            return
        self.summary = summarize(videos, 30, now or utc_now(), weeks=WEEKS)
        self.total_value.setText(format_compact(self.summary.total_views))
        self.total_value.setToolTip(f"{self.summary.total_views:,} views")
        set_change_chip(self.change, self.summary.change)
        self.mini["videos"].setText(str(self.summary.uploads))
        self.mini["best"].setText(format_compact(self.summary.best))
        self.mini["avg"].setText(format_compact(self.summary.avg))
        self._fill_chart()


# --------------------------------------------------------------------------- Performance page
class _KpiCard(QFrame):
    def __init__(self, icon_name: str, caption: str, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("PerfKpiCard")
        row = QHBoxLayout(self)
        row.setContentsMargins(12, 10, 12, 10)
        row.setSpacing(10)
        tile = QLabel()
        tile.setObjectName("PerfKpiIcon")
        tile.setFixedSize(36, 36)
        tile.setAlignment(Qt.AlignmentFlag.AlignCenter)
        tile.setPixmap(icon(icon_name, "#405B1D", 18).pixmap(18, 18))
        row.addWidget(tile, alignment=Qt.AlignmentFlag.AlignVCenter)
        texts = QVBoxLayout()
        texts.setSpacing(0)
        self.caption = QLabel(caption)
        self.caption.setObjectName("PerfKpiCaption")
        texts.addWidget(self.caption)
        values = QHBoxLayout()
        values.setSpacing(6)
        self.value = QLabel("—")
        self.value.setObjectName("PerfKpiValue")
        values.addWidget(self.value)
        self.change = QLabel()
        self.change.setObjectName("PerfKpiChange")
        self.change.hide()
        values.addWidget(self.change, alignment=Qt.AlignmentFlag.AlignVCenter)
        values.addStretch(1)
        texts.addLayout(values)
        row.addLayout(texts, stretch=1)

    def set(self, value: str, change: float | None = None, tip: str = "") -> None:
        self.value.setText(value)
        self.setToolTip(tip)
        if change is None:
            self.change.hide()
        else:
            self.change.setText(f"{'▲' if change >= 0 else '▼'} {abs(change):g}%")
            self.change.setProperty("trend", "up" if change >= 0 else "down")
            self.change.style().unpolish(self.change)
            self.change.style().polish(self.change)
            self.change.show()


class _Thumb(QWidget):
    """Video thumbnail cell (16:9, rounded); a grey play placeholder until a real image is loaded."""

    SIZE = QSize(64, 36)

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("PerfThumb")
        self.setFixedSize(self.SIZE)
        self.image: QImage | None = None
        self.real = False

    def set_image(self, image: QImage | None) -> None:
        self.image = image if image is not None and not image.isNull() else None
        self.real = self.image is not None
        self.update()

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        rect = QRectF(self.rect())
        path = QPainterPath()
        path.addRoundedRect(rect, 5, 5)
        p.setClipPath(path)
        if self.image is not None:
            from app import ui_scale

            sx, sy, sw, sh = ui_scale.cover_source_rect(self.image.width(), self.image.height(), rect.width(), rect.height())
            p.drawImage(rect, self.image, QRectF(sx, sy, sw, sh))
        else:
            p.fillRect(rect, QColor(theme.c("#EEEEE7")))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(theme.c("#B9B9AF")))
            cx, cy, r = rect.center().x(), rect.center().y(), rect.height() * .2
            p.drawPolygon([QPointF(cx - r * .8, cy - r), QPointF(cx - r * .8, cy + r), QPointF(cx + r, cy)])
        p.end()


class PerformancePage(QWidget):
    """v1.50.0 My Assets > asset > Performance as a page inside My Assets (was the floating ``PerformanceDialog``
    window): "← Back" + breadcrumb "My Assets › <asset> › Performance", header "Performance — <asset> (<platform
    type>)" + range, KPI cards, charts, Videos table and the Last sync / Sync Now / Export CSV footer.
    ``openVideoRequested(url)`` asks the page to show the video in the app's own browser (never the system browser);
    ``syncRequested`` = Sync Now; ``backRequested`` = Back button or Esc (the page returns to the grid)."""

    openVideoRequested = Signal(str)
    syncRequested = Signal()
    backRequested = Signal()

    thumbnails_enabled = True   # tests switch remote thumbnails off

    def __init__(self, asset, state: dict, parent: QWidget | None = None, now: datetime | None = None):
        super().__init__(parent)
        from app.widgets.assets import platform_label, platform_logo

        self.asset = asset
        self.state = state
        self.now = now
        self.summary: Summary | None = None
        self.rows: list[dict] = []
        self._thumb_keys: dict[str, _Thumb] = {}
        self.setObjectName("PerformancePage")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setFocusPolicy(Qt.FocusPolicy.ClickFocus)   # Esc reaches keyPressEvent once the page has focus
        self.setMinimumSize(0, 0)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(20, 12, 16, 12)   # same margins as the My Assets grid
        outer.setSpacing(10)

        crumbs = QHBoxLayout()
        crumbs.setSpacing(12)
        self.back_button = QPushButton("  Back")
        self.back_button.setObjectName("PerfBackButton")
        self.back_button.setIcon(icon("arrow-left", "#171717", 16))
        self.back_button.setIconSize(QSize(16, 16))
        self.back_button.setFixedHeight(34)
        self.back_button.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.back_button.setToolTip("Back to My Assets (Esc)")
        self.back_button.setAutoDefault(False)
        self.back_button.clicked.connect(self.backRequested)
        crumbs.addWidget(self.back_button, alignment=Qt.AlignmentFlag.AlignVCenter)
        self.breadcrumb_text = f"My Assets › {asset.name} › Performance"
        self.breadcrumb = ElidedLabel(self.breadcrumb_text)
        self.breadcrumb.setObjectName("PerfBreadcrumb")
        self.breadcrumb.setToolTip(self.breadcrumb_text)
        crumbs.addWidget(self.breadcrumb, stretch=1, alignment=Qt.AlignmentFlag.AlignVCenter)
        outer.addLayout(crumbs)

        header = QFrame()
        header.setObjectName("PerfDialogHeader")
        head = QHBoxLayout(header)
        head.setContentsMargins(2, 0, 0, 0)
        head.setSpacing(10)
        logo = QLabel()
        logo.setPixmap(platform_logo(asset.platform, 26))
        logo.setFixedSize(26, 26)
        head.addWidget(logo, alignment=Qt.AlignmentFlag.AlignVCenter)
        self.title = ElidedLabel(f"Performance — {asset.name}")
        self.title.setObjectName("PerfDialogTitle")
        head.addWidget(self.title, stretch=0)
        self.subtitle = QLabel(f"({platform_label(asset)})")
        self.subtitle.setObjectName("PerfDialogSubtitle")
        head.addWidget(self.subtitle, alignment=Qt.AlignmentFlag.AlignVCenter)
        head.addStretch(1)
        self.range_combo = QComboBox()
        self.range_combo.setObjectName("PerfRangeCombo")
        for text, days in RANGES:
            self.range_combo.addItem(text, days)
        self.range_combo.setCurrentIndex(0)
        self.range_combo.setMinimumWidth(140)
        self.range_combo.currentIndexChanged.connect(lambda *_: self.refresh())
        head.addWidget(self.range_combo, alignment=Qt.AlignmentFlag.AlignVCenter)
        outer.addWidget(header)

        self.scroll = QScrollArea()
        self.scroll.setObjectName("PerfDialogScroll")
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        host = QWidget()
        host.setObjectName("PerfDialogHost")
        content = QVBoxLayout(host)
        content.setContentsMargins(0, 0, 0, 0)
        content.setSpacing(12)
        kpis = QGridLayout()
        kpis.setHorizontalSpacing(12)
        self.kpi = {
            "views": _KpiCard("eye", "Total Views"),
            "avg": _KpiCard("video", "Avg. Views / Video"),
            "uploads": _KpiCard("upload", "Uploads"),
            "engagement": _KpiCard("heart", "Engagement"),
        }
        for column, card in enumerate(self.kpi.values()):
            kpis.addWidget(card, 0, column)
            kpis.setColumnStretch(column, 1)
        content.addLayout(kpis)
        charts = QHBoxLayout()
        charts.setSpacing(12)
        views_card, views_box = self._panel("Views over time")
        self.area = AreaChart()
        self.area.setMinimumHeight(150)
        views_box.addWidget(self.area, stretch=1)
        charts.addWidget(views_card, stretch=5)
        uploads_card, uploads_box = self._panel("Upload frequency")
        self.upload_chart = BarChart(axis=True)
        self.upload_chart.setMinimumHeight(150)
        uploads_box.addWidget(self.upload_chart, stretch=1)
        charts.addWidget(uploads_card, stretch=2)
        content.addLayout(charts)
        table_card, table_box = self._panel("Videos")
        self.table_host = QWidget()
        self.table_host.setObjectName("PerfTableHost")
        self.table = QGridLayout(self.table_host)
        self.table.setContentsMargins(0, 0, 0, 0)
        self.table.setHorizontalSpacing(14)
        self.table.setVerticalSpacing(0)
        table_box.addWidget(self.table_host)
        self.table_empty = QLabel("No videos were published in this period.")
        self.table_empty.setObjectName("PerfMuted")
        table_box.addWidget(self.table_empty)
        table_box.addStretch(1)
        content.addWidget(table_card, stretch=1)   # the Videos table fills the rest of the page
        self.scroll.setWidget(host)
        outer.addWidget(self.scroll, stretch=1)

        footer = QFrame()
        footer.setObjectName("PerfDialogFooter")
        foot = QHBoxLayout(footer)
        foot.setContentsMargins(16, 10, 12, 10)
        foot.setSpacing(10)
        self.last_sync = ElidedLabel("")
        self.last_sync.setObjectName("PerfDialogSync")
        foot.addWidget(self.last_sync, stretch=1)
        self.sync_button = QPushButton("Sync Now")
        self.sync_button.setObjectName("SecondaryButton")
        self.sync_button.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.sync_button.setAutoDefault(False)
        self.sync_button.clicked.connect(self.syncRequested)
        foot.addWidget(self.sync_button)
        self.export_button = QPushButton("Export CSV")
        self.export_button.setObjectName("PerfExportButton")
        self.export_button.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.export_button.setAutoDefault(False)
        self.export_button.clicked.connect(self.export)
        foot.addWidget(self.export_button)
        outer.addWidget(footer)

        self.set_state(state)

    def keyPressEvent(self, event) -> None:
        """Esc = Back (returns to the My Assets grid with the same asset and details panel)."""
        if event.key() == Qt.Key.Key_Escape:
            event.accept()
            self.backRequested.emit()
            return
        super().keyPressEvent(event)

    @staticmethod
    def _panel(title: str) -> tuple[QFrame, QVBoxLayout]:
        card = QFrame()
        card.setObjectName("PerfPanel")
        box = QVBoxLayout(card)
        box.setContentsMargins(14, 10, 14, 10)
        box.setSpacing(6)
        label = QLabel(title)
        label.setObjectName("PerfPanelTitle")
        box.addWidget(label)
        return card, box

    # ----- data
    @property
    def days(self) -> int:
        return int(self.range_combo.currentData() or 0)

    def set_state(self, state: dict) -> None:
        self.state = state or {}
        syncing = bool(self.state.get("syncing"))
        self.sync_button.setEnabled(not syncing)
        self.sync_button.setText("Syncing…" if syncing else "Sync Now")
        self.last_sync.setText(sync_line(self.state))
        self.refresh()

    def refresh(self) -> None:
        videos: list[PerfVideo] = list(self.state.get("perf_videos") or [])
        now = self.now or utc_now()
        days = self.days
        summary = summarize(videos, days, now)
        self.summary = summary
        label = {30: "30d", 90: "90d"}.get(days, "all")
        self.kpi["views"].set(format_compact(summary.total_views) if summary.videos else "—", summary.change,
                              f"{summary.total_views:,} views of the videos published in this period ({label})"
                              + ("" if summary.change is not None else "\nNo comparable previous period in the synced data"))
        self.kpi["avg"].set(format_compact(summary.avg), summary.avg_change, "Views ÷ videos with a view count")
        self.kpi["uploads"].set(str(summary.uploads), None, "Videos published in this period")
        if summary.engagement is None:
            self.kpi["engagement"].set("—", None, "Not available from this source")
        else:
            self.kpi["engagement"].set(f"{summary.engagement:g}%", None,
                                       "Likes ÷ views of these videos (like counts from the YouTube RSS feed)")
        buckets = summary.buckets
        labels = [_week_label(b.start) for b in buckets]
        self.area.set_data([b.views for b in buckets], labels)
        self.upload_chart.set_data([b.uploads for b in buckets], labels,
                                   [f"{_week_label(b.start)} – {_week_label(b.end)}: {b.uploads} upload"
                                    f"{'s' if b.uploads != 1 else ''}" for b in buckets])
        self._fill_table(summary, now)

    @property
    def trend_column(self) -> bool:
        return bool(self.summary and self.summary.has_trend)

    def _fill_table(self, summary: Summary, now: datetime) -> None:
        while self.table.count():
            item = self.table.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.hide()
                widget.setParent(None)
                widget.deleteLater()
        self.rows = []
        self._thumb_keys = {}
        trend = summary.has_trend
        heads = ["#", "Thumbnail", "Title", "Published", "Views"] + (["Trend"] if trend else []) + ["Open"]
        self.headers = heads
        for column, text in enumerate(heads):
            head = QLabel(text)
            head.setObjectName("PerfTableHead")
            if text in ("Views", "Open"):
                head.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
                                  if text == "Views" else Qt.AlignmentFlag.AlignCenter)
            self.table.addWidget(head, 0, column)
        for index, video in enumerate(summary.videos, start=1):
            row = index * 2
            line = QFrame()
            line.setObjectName("PerfTableLine")
            line.setFixedHeight(1)
            self.table.addWidget(line, row - 1, 0, 1, len(heads))
            cells: list[QWidget] = []
            number = QLabel(str(index))
            number.setObjectName("PerfTableCell")
            cells.append(number)
            thumb = _Thumb()
            cells.append(thumb)
            title = ElidedLabel(video.title)
            title.setObjectName("PerfTableTitle")
            title.setToolTip(f"{video.title}\nSource: {video.source} · counted {video.captured_at}")
            title.setMinimumWidth(120)
            cells.append(title)
            published = QLabel(relative_date(video.published, now))
            published.setObjectName("PerfTableCell")
            published.setToolTip(video.published.astimezone().strftime("%d %b %Y, %I:%M %p"))
            cells.append(published)
            views = QLabel("—" if video.views is None else f"{video.views:,}")
            views.setObjectName("PerfTableCell")
            views.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            if video.views is None:
                views.setToolTip("The feed had no view count for this video")
            cells.append(views)
            if trend:
                cells.append(Sparkline(video.history) if video.has_trend else QLabel("—"))
            open_button = QToolButton()
            open_button.setObjectName("PerfOpenButton")
            open_button.setIcon(icon("external-link", "#1A1A17", 16))
            open_button.setToolTip("Open in the app")
            open_button.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
            open_button.setEnabled(bool(video.url))
            open_button.clicked.connect(lambda _=False, url=video.url: self.open_video(url))
            cells.append(open_button)
            for column, cell in enumerate(cells):
                align = Qt.AlignmentFlag.AlignVCenter
                if heads[column] == "Open":
                    align |= Qt.AlignmentFlag.AlignHCenter
                self.table.addWidget(cell, row, column, align)
            self.table.setRowMinimumHeight(row, 46)
            self.rows.append({"video": video, "thumb": thumb, "title": title, "views": views, "open": open_button})
            self._request_thumbnail(video, thumb)
        self.table.setColumnStretch(heads.index("Title"), 1)
        self.table_host.setVisible(bool(summary.videos))
        self.table_empty.setVisible(not summary.videos)

    def _request_thumbnail(self, video: PerfVideo, thumb: _Thumb) -> None:
        if not self.thumbnails_enabled or not video.url:
            return
        try:
            from app.widgets.video_thumbs import thumbnail_provider

            provider = thumbnail_provider()
            key = provider.request(video.url, thumbnail_url=video.thumbnail_url)
        except Exception:  # thumbnails are optional
            return
        if not key:
            return
        image = provider.image(key)
        if image is not None:
            thumb.set_image(image)
            return
        self._thumb_keys[key] = thumb
        if not getattr(self, "_thumbs_connected", False):
            provider.ready.connect(self._on_thumbnail)
            self._thumbs_connected = True

    def _on_thumbnail(self, key: str, image: QImage) -> None:
        thumb = self._thumb_keys.get(key)
        if thumb is not None and not image.isNull():
            try:
                thumb.set_image(image)
            except RuntimeError:
                pass

    def open_video(self, url: str) -> None:
        """In-app only: My Assets leaves this page and shows the video in its own browser."""
        if url:
            self.openVideoRequested.emit(url)

    def export(self) -> str:
        """Export CSV: rows of the selected range through a save dialog. Returns the path ('' = cancelled)."""
        from app.services.asset_performance import CSV_HEADER  # noqa: F401 - documented columns

        slug = "".join(ch if ch.isalnum() else "_" for ch in self.asset.name).strip("_") or "asset"
        path, _ = QFileDialog.getSaveFileName(self, "Export performance CSV", f"{slug}_performance.csv",
                                              "CSV files (*.csv)")
        if not path:
            return ""
        if not path.lower().endswith(".csv"):
            path += ".csv"
        export_csv(path, self.summary.videos if self.summary else [])
        return path


# v1.50.0: old name kept so existing imports keep working (it is a page now, not a QDialog)
PerformanceDialog = PerformancePage
