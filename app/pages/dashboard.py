from PySide6.QtCore import QEvent, Qt, Signal
from PySide6.QtGui import QCursor
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLayout,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from app import ui_scale
from app.resources.icons import platform_pixmap
from app.data.demo_mode import demo_data_enabled
from app.services.dashboard_data import TASK_DESTINATIONS, DashboardData, load_dashboard_data
from app.widgets.charts import ActivityBarChart, DonutChart
from app.widgets.common import (
    Card,
    ClickableRow,
    ElidedLabel,
    IconLabel,
    IconTile,
    Pill,
    SectionHeader,
    StatCard,
    ViewAllButton,
)
from app.widgets.creators import CreatorGalleryCard, RecentCreatorsCard, TopCreatorsCard
from app.widgets.videos import RecentVideosCard


# v1.34.0 "fits window": section heights (design px) chosen so the whole Dashboard fits a maximized window
# (design canvas >= ~1829 x 990, content viewport ~1565 x 929) - owner's mockup: 6 stats, both charts side by side,
# Recent Creators, Recent Videos, then Top Performing Creators / Today's Tasks / Recent Activity as one bottom row.
# v1.39.3 (owner): Recent Videos (left) and Top Performing Creators (right) share one row; Today's Tasks / Recent
# Activity are the bottom row.
CHART_HEIGHT = 162  # v1.40.0: room for the larger Platform Distribution donut (was 158)
BOTTOM_ROW_HEIGHT = 190


class DateRangeButton(QPushButton):
    """v1.46.2: 'All Time / Your saved data' with real data; the fictional demo period only with CMP_DEMO_DATA=1."""

    def __init__(self, data: DashboardData | None = None, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("DateButton")
        self.setFixedSize(300, 48)
        self.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        data = data or load_dashboard_data()
        layout = QHBoxLayout(self)
        layout.setContentsMargins(13, 4, 13, 4)
        layout.setSpacing(11)
        layout.addWidget(IconLabel("calendar", 22))
        text = QVBoxLayout()
        text.setSpacing(1)
        title = QLabel()
        title.setStyleSheet("font-size:13px;font-weight:700;")
        text.addWidget(title)
        date = QLabel()
        date.setStyleSheet("font-size:11px;color:#77776F;")
        text.addWidget(date)
        self.title_label, self.detail_label = title, date
        self.set_data(data)
        layout.addLayout(text)
        layout.addStretch()
        layout.addWidget(IconLabel("chevron-down", 18))

    def set_data(self, data: DashboardData) -> None:
        self.title_label.setText(data.period_title)
        self.detail_label.setText(data.period_detail)
        self.setToolTip("Fictional demo reporting period; no live data is connected" if data.demo
                        else "Totals from the creators, videos and assets saved in Creator Manager Pro")


class PlatformLegendRow(QWidget):
    """v1.40.0 legend row: logo tile, platform name, bold "count (pct%)" right-aligned, thin brand-coloured underline."""

    def __init__(self, item, compact: bool = False, parent: QWidget | None = None):
        super().__init__(parent)
        self.item = item
        self.setObjectName("PlatformLegendRow")
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(1 if compact else 2)
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(10)
        size = 18 if compact else 22
        self.logo = QLabel()
        self.logo.setObjectName("PlatformLegendLogo")
        self.logo.setFixedSize(size, size)
        self.logo.setPixmap(platform_pixmap(item.key, size))  # shared brand logo (app.resources.icons)
        self.logo.setToolTip(item.label)
        row.addWidget(self.logo, alignment=Qt.AlignmentFlag.AlignVCenter)
        self.name = ElidedLabel(item.label)
        self.name.setObjectName("PlatformLegendName")
        self.name.setMinimumWidth(self.name.fontMetrics().horizontalAdvance("Inst…") + 2)
        row.addWidget(self.name, stretch=1, alignment=Qt.AlignmentFlag.AlignVCenter)
        self.amount = QLabel(f"{item.count} ({item.percent})")
        self.amount.setObjectName("PlatformLegendCount")
        self.amount.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        row.addWidget(self.amount, alignment=Qt.AlignmentFlag.AlignVCenter)
        column.addLayout(row)
        self.line = QFrame()
        self.line.setObjectName("PlatformLegendLine")
        self.line.setFixedHeight(2)
        self.line.setStyleSheet(f"background:{item.color};border:none;")  # per-platform colour (one-off)
        column.addWidget(self.line)


class PlatformDistributionCard(Card):
    """v1.40.0 (owner's mockup V3): a large round donut on the left (logos inside their segments, total in the hole),
    the legend filling the right side, vertically centred with the donut."""

    def __init__(self, items=None, parent: QWidget | None = None):
        super().__init__(parent)
        self.setFixedHeight(CHART_HEIGHT)  # v1.34.0: fits the maximized window (was 229)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 10, 18, 6)
        layout.setSpacing(0)
        layout.addWidget(SectionHeader("Platform Distribution"))
        content = QHBoxLayout()
        content.setContentsMargins(0, 0, 0, 0)
        content.setSpacing(12)
        # the donut sits centred in the left ~38 % (even gaps on both sides), the legend fills the rest
        self.donut_area = QWidget()
        donut_layout = QHBoxLayout(self.donut_area)
        donut_layout.setContentsMargins(0, 0, 0, 0)
        donut_layout.setSpacing(0)
        self.donut = DonutChart([])
        donut_layout.addStretch(1)
        donut_layout.addWidget(self.donut)
        donut_layout.addStretch(1)
        content.addWidget(self.donut_area, stretch=38)
        self.legend = QVBoxLayout()
        self.legend.setContentsMargins(0, 0, 0, 0)
        content.addLayout(self.legend, stretch=62)
        layout.addLayout(content, stretch=1)
        self.legend_rows: list[tuple[QLabel, QLabel, QLabel]] = []
        self.legend_widgets: list[QWidget] = []
        self.set_items(load_dashboard_data().platforms if items is None else items)

    @property
    def slices(self):
        return self.donut.slices

    def set_items(self, items) -> None:
        """Show ``(platform, count, ...)`` items (the saved / demo platform counts); percentages from the counts."""
        self.donut.set_items(items)
        while self.legend.count():
            entry = self.legend.takeAt(0)
            if entry.widget() is not None:
                entry.widget().deleteLater()
        self.legend_rows, self.legend_widgets = [], []
        compact = len(self.slices) > 4
        self.legend.setSpacing(2 if compact else 4)
        self.legend.addStretch(1)
        if not self.slices:
            empty = QLabel("No assets yet")
            empty.setObjectName("PlatformLegendEmpty")
            self.legend.addWidget(empty)
            self.legend_widgets.append(empty)
        for item in self.slices:
            row = PlatformLegendRow(item, compact)
            self.legend.addWidget(row)
            self.legend_widgets.append(row)
            self.legend_rows.append((row.logo, row.name, row.amount))
        self.legend.addStretch(1)


class VideoActivityCard(Card):
    def __init__(self, items=None, parent: QWidget | None = None):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 10, 16, 8)
        layout.setSpacing(2)
        self.header = QGridLayout()
        self.header.setContentsMargins(0, 0, 0, 0)
        self.header.setHorizontalSpacing(10)
        title = QLabel("Video Activity (Last 14 Days)")
        title.setObjectName("SectionTitle")
        self.title = title
        self.legend = QWidget()
        legend_layout = QHBoxLayout(self.legend)
        legend_layout.setContentsMargins(0, 0, 0, 0)
        legend_layout.setSpacing(6)
        for label, color in (("Downloaded", "#B3EB38"), ("Uploaded", "#20201E")):
            dot = QLabel()
            dot.setFixedSize(11, 17)
            dot.setStyleSheet(f"background:{color};border-radius:2px;")
            legend_layout.addWidget(dot)
            text = QLabel(label)
            text.setStyleSheet("font-size:11px;color:#696960;")
            legend_layout.addWidget(text)
            legend_layout.addSpacing(6)
        layout.addLayout(self.header)
        self.chart = ActivityBarChart(items)
        layout.addWidget(self.chart)
        self._compact = None
        self._set_compact(False)

    def _set_compact(self, compact: bool) -> None:
        if compact == self._compact:
            return
        self._compact = compact
        self.header.removeWidget(self.title)
        self.header.removeWidget(self.legend)
        if compact:
            self.header.addWidget(self.title, 0, 0)
            self.header.addWidget(self.legend, 1, 0, alignment=Qt.AlignmentFlag.AlignLeft)
        else:
            self.header.addWidget(self.title, 0, 0)
            self.header.addWidget(self.legend, 0, 1, alignment=Qt.AlignmentFlag.AlignRight)
            self.header.setColumnStretch(0, 1)
        self.setFixedHeight(CHART_HEIGHT + (23 if compact else 0))
        self.updateGeometry()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._set_compact(self.width() < 470)


class TasksCard(Card):
    navigateRequested = Signal(str)

    def __init__(self, tasks=None, parent: QWidget | None = None):
        super().__init__(parent)
        self.setFixedHeight(BOTTOM_ROW_HEIGHT)  # v1.34.0: one bottom row with Top Creators / Recent Activity
        layout = QVBoxLayout(self)
        layout.setContentsMargins(17, 9, 15, 8)
        layout.setSpacing(2)
        header = SectionHeader("Today's Tasks")
        view_all = ViewAllButton()
        view_all.clicked.connect(lambda: self.navigateRequested.emit("uploads"))
        header.actions.addWidget(view_all)
        layout.addWidget(header)
        self.rows_host = QWidget()
        self.rows_layout = QVBoxLayout(self.rows_host)
        self.rows_layout.setContentsMargins(0, 0, 0, 0)
        self.rows_layout.setSpacing(2)
        layout.addWidget(self.rows_host)
        layout.addStretch(1)
        self.set_tasks(load_dashboard_data().tasks if tasks is None else tasks)

    def set_tasks(self, tasks) -> None:
        """v1.46.2: (icon, title, count) rows - counted from the database, the sample rows only in demo mode."""
        _clear(self.rows_layout)
        layout = self.rows_layout
        for (icon_name, title, count), destination in zip(tasks, TASK_DESTINATIONS):
            row = ClickableRow()
            row.setStyleSheet("ClickableRow:hover { background:#FAFAF5; border-radius:7px; }")
            row_layout = QHBoxLayout(row)
            row_layout.setContentsMargins(0, 0, 0, 0)
            row_layout.setSpacing(11)
            tile = IconTile(icon_name, 26, 16)
            tile.setObjectName("TaskIcon")
            row_layout.addWidget(tile)
            label = ElidedLabel(title)
            label.setStyleSheet("font-size:13px;")
            row_layout.addWidget(label, stretch=1)
            value = QLabel(count)
            value.setObjectName("TaskCount")
            row_layout.addWidget(value)
            row_layout.addWidget(IconLabel("chevron-right", 15, "#55554E"))
            row.clicked.connect(lambda checked=False, key=destination: self.navigateRequested.emit(key))
            layout.addWidget(row)


class RecentActivityCard(Card):
    viewAllClicked = Signal()

    def __init__(self, activities=None, parent: QWidget | None = None):
        super().__init__(parent)
        self.setFixedHeight(BOTTOM_ROW_HEIGHT)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(17, 9, 15, 8)
        layout.setSpacing(2)
        header = SectionHeader("Recent Activity")
        view_all = ViewAllButton()
        view_all.clicked.connect(self.viewAllClicked)
        header.actions.addWidget(view_all)
        layout.addWidget(header)
        self.rows_host = QWidget()
        self.rows_layout = QVBoxLayout(self.rows_host)
        self.rows_layout.setContentsMargins(0, 0, 0, 0)
        self.rows_layout.setSpacing(2)
        layout.addWidget(self.rows_host)
        layout.addStretch(1)
        self.set_activities(load_dashboard_data().activities if activities is None else activities)

    def set_activities(self, activities) -> None:
        """v1.46.2: newest saved events (creators added, downloads, uploads, syncs); 'No activity yet' when none."""
        _clear(self.rows_layout)
        layout = self.rows_layout
        if not activities:
            empty = QLabel("No activity yet")
            empty.setObjectName("DashboardEmptyText")
            layout.addWidget(empty)
        for icon_name, text, timestamp in activities:
            row = QHBoxLayout()
            row.setSpacing(10)
            tile = IconTile(icon_name, 22, 14)
            tile.setObjectName("TaskIcon")
            row.addWidget(tile)
            activity = ElidedLabel(text)
            activity.setStyleSheet("font-size:12px;")
            row.addWidget(activity, stretch=1)
            time = QLabel(timestamp)
            time.setObjectName("ActivityTime")
            row.addWidget(time)
            layout.addLayout(row)


def _clear(layout) -> None:
    """Delete every widget / nested layout of ``layout`` (v1.46.2: Dashboard cards redraw their rows on refresh)."""
    while layout.count():
        entry = layout.takeAt(0)
        if entry.widget() is not None:
            entry.widget().deleteLater()
        elif entry.layout() is not None:
            _clear(entry.layout())


class _HeadingBlock(QWidget):
    """Page title + subtitle. Never squeezed below its own height (the title is 27 px design text, scaled)."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)

    def minimumSizeHint(self):
        return self.sizeHint()


class DashboardPage(QWidget):
    navigateRequested = Signal(str)

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("DashboardPage")
        self.setMinimumWidth(0)
        # v1.46.2 real data only: every value comes from the database (sample values only with CMP_DEMO_DATA=1)
        self.data = load_dashboard_data()
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Minimum)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(20, 6, 20, 6)
        outer.setSpacing(9)

        self.header_layout = QGridLayout()
        self.header_layout.setContentsMargins(0, 0, 0, 0)
        self.header_layout.setHorizontalSpacing(14)
        self.heading = _HeadingBlock()
        heading_layout = QVBoxLayout(self.heading)
        heading_layout.setContentsMargins(0, 0, 0, 0)
        heading_layout.setSpacing(0)
        title_row = QHBoxLayout()
        title_row.setSpacing(12)
        title = QLabel("Dashboard")
        title.setObjectName("PageTitle")
        self.title_label = title
        ui_scale.set_no_scale(title, "size")  # its minimum height is measured from the live (scaled) font
        title_row.addWidget(title)
        self.demo_pill = Pill("Demo data", "#F1FFD5", "#526E2B")
        self.demo_pill.setVisible(self.data.demo)   # v1.46.2: the "Demo data" tag only in demo mode
        title_row.addWidget(self.demo_pill, alignment=Qt.AlignmentFlag.AlignVCenter)
        title_row.addStretch()
        heading_layout.addLayout(title_row)
        subtitle = QLabel("Here's your complete overview of creators, videos and assets.")
        subtitle.setObjectName("PageSubtitle")
        subtitle.setWordWrap(True)
        heading_layout.addWidget(subtitle)
        self.date_button = DateRangeButton(self.data)
        self._header_columns = 0
        outer.addLayout(self.header_layout)

        self.statistics_layout = QGridLayout()
        self.statistics_layout.setContentsMargins(0, 0, 0, 0)
        self.statistics_layout.setHorizontalSpacing(ui_scale.DESIGN_TOKENS["space"])  # v1.30.0: 1rem gaps
        self.statistics_layout.setVerticalSpacing(10)
        self.stat_cards = [StatCard(data) for data in self.data.statistics]
        self._statistics_columns = 0
        outer.addLayout(self.statistics_layout)

        self.body_layout = QGridLayout()
        self.body_layout.setContentsMargins(0, 0, 0, 0)
        self.body_layout.setHorizontalSpacing(10)
        self.body_layout.setVerticalSpacing(8)
        outer.addLayout(self.body_layout)

        self.charts_container = QWidget()
        self.charts_layout = QGridLayout(self.charts_container)
        self.charts_layout.setContentsMargins(0, 0, 0, 0)
        self.charts_layout.setHorizontalSpacing(10)
        self.charts_layout.setVerticalSpacing(10)
        self.platform_card = PlatformDistributionCard(self.data.platforms)
        self.activity_chart_card = VideoActivityCard(self.data.video_activity)
        self._chart_columns = 0

        self.recent_creators = RecentCreatorsCard(self.data.recent_creators)
        self.recent_creators.viewAllClicked.connect(lambda: self.navigateRequested.emit("creators"))
        self.recent_creators.addCreatorClicked.connect(lambda: self.navigateRequested.emit("creators"))
        self.recent_videos = RecentVideosCard(self.data.recent_videos)
        self.recent_videos.viewAllClicked.connect(lambda: self.navigateRequested.emit("videos"))
        # v1.39.3: Recent Videos | Top Performing Creators in one row (2 : 1 like the old three-card bottom row)
        self.videos_row = QWidget()
        self.videos_row.setObjectName("DashboardVideosRow")
        self.videos_row_layout = QGridLayout(self.videos_row)
        self.videos_row_layout.setContentsMargins(0, 0, 0, 0)
        self.videos_row_layout.setHorizontalSpacing(10)
        self.videos_row_layout.setVerticalSpacing(8)
        self._videos_row_columns = 0

        self.insights_container = QWidget()
        self.insights_layout = QGridLayout(self.insights_container)
        self.insights_layout.setContentsMargins(0, 0, 0, 0)
        self.insights_layout.setHorizontalSpacing(10)
        self.insights_layout.setVerticalSpacing(10)
        self.top_creators = TopCreatorsCard(self.data.top_creators)
        self.top_creators.viewAllClicked.connect(lambda: self.navigateRequested.emit("creators"))
        self.tasks = TasksCard(self.data.tasks)
        self.tasks.navigateRequested.connect(self.navigateRequested)
        self.activity = RecentActivityCard(self.data.activities)
        self.activity.viewAllClicked.connect(lambda: self.navigateRequested.emit("reports"))
        self._mode = ""
        self._insights_columns = 0
        outer.addStretch(1)  # v1.34.0: spare height (tall windows) goes below the last row, gaps stay even
        self._apply_layout(1400)

    def refresh_data(self) -> None:
        """v1.46.2: re-read the database (real data mode; called each time the Dashboard is shown). Read-only."""
        if demo_data_enabled():
            return
        self.data = load_dashboard_data()
        self.demo_pill.setVisible(self.data.demo)
        self.date_button.set_data(self.data)
        for card in self.stat_cards:
            self.statistics_layout.removeWidget(card)
            card.hide()
            card.deleteLater()
        self.stat_cards = [StatCard(data) for data in self.data.statistics]
        self._statistics_columns, columns = 0, self._statistics_columns or 6
        self._set_statistics_columns(columns)
        self.platform_card.set_items(self.data.platforms)
        self.activity_chart_card.chart.set_items(self.data.video_activity)
        self.recent_creators.set_creators(self.data.recent_creators)
        self.recent_videos.set_videos(self.data.recent_videos)
        self.top_creators.set_creators(self.data.top_creators)
        self.tasks.set_tasks(self.data.tasks)
        self.activity.set_activities(self.data.activities)
        self._apply_layout(self.width() or 1400)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if getattr(self, "_shown_once", False):
            self.refresh_data()   # the first show already has fresh data from __init__
        self._shown_once = True

    def _set_header_columns(self, columns: int) -> None:
        if columns == self._header_columns:
            return
        self._header_columns = columns
        self.header_layout.removeWidget(self.heading)
        self.header_layout.removeWidget(self.date_button)
        if columns == 2:
            self.header_layout.addWidget(self.heading, 0, 0)
            self.header_layout.addWidget(self.date_button, 0, 1, alignment=Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        else:
            self.header_layout.addWidget(self.heading, 0, 0)
            self.header_layout.addWidget(self.date_button, 1, 0, alignment=Qt.AlignmentFlag.AlignLeft)
        self.header_layout.setColumnStretch(0, 1)
        self.header_layout.setColumnStretch(1, 0)

    def _set_statistics_columns(self, columns: int) -> None:
        if columns == self._statistics_columns:
            return
        self._statistics_columns = columns
        for card in self.stat_cards:
            self.statistics_layout.removeWidget(card)
        for index, card in enumerate(self.stat_cards):
            self.statistics_layout.addWidget(card, *divmod(index, columns))
        for column in range(6):
            self.statistics_layout.setColumnStretch(column, 1 if column < columns else 0)

    def _set_chart_columns(self, columns: int) -> None:
        if columns == self._chart_columns:
            return
        self._chart_columns = columns
        self.charts_layout.removeWidget(self.platform_card)
        self.charts_layout.removeWidget(self.activity_chart_card)
        if columns == 2:
            self.charts_layout.addWidget(self.platform_card, 0, 0)
            self.charts_layout.addWidget(self.activity_chart_card, 0, 1)
            self.charts_layout.setColumnStretch(0, 47)
            self.charts_layout.setColumnStretch(1, 53)
        else:
            self.charts_layout.addWidget(self.platform_card, 0, 0)
            self.charts_layout.addWidget(self.activity_chart_card, 1, 0)
            self.charts_layout.setColumnStretch(0, 1)
            self.charts_layout.setColumnStretch(1, 0)

    def _set_videos_row_columns(self, columns: int) -> None:
        """v1.39.3: Recent Videos (left, 2/3) | Top Performing Creators (right, 1/3) in one row; stacked when narrow."""
        if columns == self._videos_row_columns:
            return
        self._videos_row_columns = columns
        for card in (self.recent_videos, self.top_creators):
            self.videos_row_layout.removeWidget(card)
        if columns == 2:
            self.videos_row_layout.addWidget(self.recent_videos, 0, 0)
            self.videos_row_layout.addWidget(self.top_creators, 0, 1)
            self.videos_row_layout.setColumnStretch(0, 2)
            self.videos_row_layout.setColumnStretch(1, 1)
        else:
            self.videos_row_layout.addWidget(self.recent_videos, 0, 0)
            self.videos_row_layout.addWidget(self.top_creators, 1, 0)
            self.videos_row_layout.setColumnStretch(0, 1)
            self.videos_row_layout.setColumnStretch(1, 0)

    def _set_insights_columns(self, columns: int, wide: bool = False) -> None:
        """v1.34.0: bottom row; since v1.39.3 Today's Tasks / Recent Activity - 2 equal columns, stacked when narrow
        (Top Performing Creators moved up next to Recent Videos)."""
        columns = min(columns, 2)
        if columns == self._insights_columns:
            return
        self._insights_columns = columns
        for card in (self.tasks, self.activity):
            self.insights_layout.removeWidget(card)
        self.insights_container.setMinimumWidth(0)
        self.insights_container.setMaximumWidth(16777215)
        if columns == 2:
            self.insights_layout.addWidget(self.tasks, 0, 0)
            self.insights_layout.addWidget(self.activity, 0, 1)
        else:
            self.insights_layout.addWidget(self.tasks, 0, 0)
            self.insights_layout.addWidget(self.activity, 1, 0)
        for column in range(3):
            self.insights_layout.setColumnStretch(column, 1 if column < columns else 0)

    def _set_mode(self, mode: str) -> None:
        if mode == self._mode:
            return
        self._mode = mode
        widgets = (self.charts_container, self.recent_creators, self.videos_row, self.insights_container)
        for widget in widgets:
            self.body_layout.removeWidget(widget)
        # v1.34.0: every width stacks the sections (the old wide right column is now the bottom row of 3 cards)
        for row, widget in enumerate(widgets):
            self.body_layout.addWidget(widget, row, 0)
        self.body_layout.setColumnStretch(0, 1)
        self.body_layout.setColumnStretch(1, 0)

    def _apply_layout(self, width: int) -> None:
        width = ui_scale.design_width(width)  # v1.30.0: breakpoints in design px (the UI may be scaled)
        mode = "wide" if width >= 1300 else "medium" if width >= 820 else "narrow"
        statistics_columns = 6 if mode == "wide" else 3 if width >= 1000 else 2 if width >= 560 else 1
        chart_columns = 2 if mode == "wide" or width >= 850 else 1
        insights_columns = 3 if width >= 1180 else 2 if width >= 820 else 1
        gallery_width = width - 40 - 34
        gallery_columns = ui_scale.grid_columns(
            gallery_width, CreatorGalleryCard.MIN_WIDTH, ui_scale.DESIGN_TOKENS["space"],
            max_columns=max(1, len(self.recent_creators.cards)),
        )
        self._set_header_columns(2 if width >= 720 else 1)
        self._set_statistics_columns(statistics_columns)
        self._set_chart_columns(chart_columns)
        self._set_mode(mode)
        self._set_videos_row_columns(2 if width >= 1240 else 1)  # the video table keeps its columns
        self._set_insights_columns(insights_columns)
        self.recent_creators.set_columns(gallery_columns)
        outer_layout = self.layout()
        self._refresh_layouts()

    def minimumSizeHint(self):
        size = self.layout().sizeHint()
        size.setWidth(0)
        return size

    def _refresh_layouts(self) -> None:
        """v1.34.0: drop every cached size hint (nested layouts included) so a UI-scale change never leaves the
        header row at its old, smaller height (the 'Dashboard' title was clipped right after a scale change)."""
        outer_layout = self.layout()
        # the title's layout item can keep the size hint of the previous scale: pin its height to the live font
        self.title_label.setMinimumHeight(self.title_label.fontMetrics().height())
        self.heading.updateGeometry()
        self.date_button.updateGeometry()
        for layout in outer_layout.findChildren(QLayout):
            layout.invalidate()
        outer_layout.invalidate()
        outer_layout.activate()
        self.updateGeometry()

    def changeEvent(self, event) -> None:
        super().changeEvent(event)
        if event.type() in (QEvent.Type.FontChange, QEvent.Type.StyleChange) and hasattr(self, "date_button"):
            self._refresh_layouts()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._apply_layout(self.width())


class DashboardScrollArea(QScrollArea):
    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("DashboardScroll")
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.page = DashboardPage()
        self.setWidget(self.page)
