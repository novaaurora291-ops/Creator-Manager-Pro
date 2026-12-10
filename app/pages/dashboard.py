from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QCursor
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from app import ui_scale
from app.resources.brand_logos import BrandLogo
from app.data.sample_data import ACTIVITIES, DEMO, PLATFORMS, STATISTICS, TASKS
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
from app.widgets.creators import RecentCreatorsCard, TopCreatorsCard
from app.widgets.videos import RecentVideosCard


class DateRangeButton(QPushButton):
    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("DateButton")
        self.setFixedSize(300, 52)
        self.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.setToolTip("Fictional demo reporting period; no live data is connected")
        layout = QHBoxLayout(self)
        layout.setContentsMargins(13, 5, 13, 5)
        layout.setSpacing(11)
        layout.addWidget(IconLabel("calendar", 22))
        text = QVBoxLayout()
        text.setSpacing(1)
        title = QLabel(DEMO["date_range_label"])
        title.setStyleSheet("font-size:13px;font-weight:700;")
        text.addWidget(title)
        date = QLabel(f"Demo • {DEMO['historical_dates']}")
        date.setStyleSheet("font-size:11px;color:#77776F;")
        text.addWidget(date)
        layout.addLayout(text)
        layout.addStretch()
        layout.addWidget(IconLabel("chevron-down", 18))


class PlatformDistributionCard(Card):
    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setFixedHeight(229)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 13, 18, 12)
        layout.setSpacing(3)
        layout.addWidget(SectionHeader("Platform Distribution"))
        content = QHBoxLayout()
        content.setSpacing(10)
        content.addWidget(DonutChart(), stretch=1)
        legend = QVBoxLayout()
        legend.setSpacing(10)
        legend.setContentsMargins(0, 6, 0, 6)
        legend.addStretch()
        self.legend_rows = []
        for label, value, percent, color in PLATFORMS:
            row = QHBoxLayout()
            row.setSpacing(10)
            logo = BrandLogo(label.lower(), 22)  # v1.18.0: brand icon instead of a colored dot
            logo.setObjectName("PlatformLegendLogo")
            logo.setToolTip(label)
            row.addWidget(logo, alignment=Qt.AlignmentFlag.AlignVCenter)
            name = QLabel(label)
            name.setObjectName("PlatformLegendName")
            row.addWidget(name, alignment=Qt.AlignmentFlag.AlignVCenter)
            row.addStretch()
            amount = QLabel(f"{value} ({percent})")
            amount.setObjectName("PlatformLegendCount")
            amount.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            amount.setMinimumWidth(amount.fontMetrics().horizontalAdvance("00 (100%)") + 4)
            row.addWidget(amount, alignment=Qt.AlignmentFlag.AlignVCenter)
            legend.addLayout(row)
            self.legend_rows.append((logo, name, amount))
        legend.addStretch()
        content.addLayout(legend, stretch=1)
        layout.addLayout(content)


class VideoActivityCard(Card):
    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 13, 16, 11)
        layout.setSpacing(3)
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
        layout.addWidget(ActivityBarChart())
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
        self.setFixedHeight(252 if compact else 229)
        self.updateGeometry()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._set_compact(self.width() < 470)


class TasksCard(Card):
    navigateRequested = Signal(str)

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setFixedHeight(226)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(17, 12, 15, 11)
        layout.setSpacing(4)
        header = SectionHeader("Today's Tasks")
        view_all = ViewAllButton()
        view_all.clicked.connect(lambda: self.navigateRequested.emit("uploads"))
        header.actions.addWidget(view_all)
        layout.addWidget(header)

        destinations = ["downloader", "uploads", "uploads", "creators", "reports"]
        for (icon_name, title, count), destination in zip(TASKS, destinations):
            row = ClickableRow()
            row.setStyleSheet("ClickableRow:hover { background:#FAFAF5; border-radius:7px; }")
            row_layout = QHBoxLayout(row)
            row_layout.setContentsMargins(0, 2, 0, 2)
            row_layout.setSpacing(11)
            tile = IconTile(icon_name, 29, 18)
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

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setFixedHeight(254)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(17, 12, 15, 11)
        layout.setSpacing(5)
        header = SectionHeader("Recent Activity")
        view_all = ViewAllButton()
        view_all.clicked.connect(self.viewAllClicked)
        header.actions.addWidget(view_all)
        layout.addWidget(header)

        for icon_name, text, timestamp in ACTIVITIES:
            row = QHBoxLayout()
            row.setSpacing(10)
            tile = IconTile(icon_name, 27, 15)
            tile.setObjectName("TaskIcon")
            row.addWidget(tile)
            activity = ElidedLabel(text)
            activity.setStyleSheet("font-size:12px;")
            row.addWidget(activity, stretch=1)
            time = QLabel(timestamp)
            time.setObjectName("ActivityTime")
            row.addWidget(time)
            layout.addLayout(row)


class DashboardPage(QWidget):
    navigateRequested = Signal(str)

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("DashboardPage")
        self.setMinimumWidth(0)
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Minimum)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(20, 16, 20, 22)
        outer.setSpacing(14)

        self.header_layout = QGridLayout()
        self.header_layout.setContentsMargins(0, 0, 0, 0)
        self.header_layout.setHorizontalSpacing(14)
        self.heading = QWidget()
        heading_layout = QVBoxLayout(self.heading)
        heading_layout.setContentsMargins(0, 0, 0, 0)
        heading_layout.setSpacing(2)
        title_row = QHBoxLayout()
        title_row.setSpacing(12)
        title = QLabel("Dashboard")
        title.setObjectName("PageTitle")
        title_row.addWidget(title)
        title_row.addWidget(Pill(DEMO["label"], "#F1FFD5", "#526E2B"), alignment=Qt.AlignmentFlag.AlignVCenter)
        title_row.addStretch()
        heading_layout.addLayout(title_row)
        subtitle = QLabel("Here's your complete overview of creators, videos and assets.")
        subtitle.setObjectName("PageSubtitle")
        subtitle.setWordWrap(True)
        heading_layout.addWidget(subtitle)
        self.date_button = DateRangeButton()
        self._header_columns = 0
        outer.addLayout(self.header_layout)

        self.statistics_layout = QGridLayout()
        self.statistics_layout.setContentsMargins(0, 0, 0, 0)
        self.statistics_layout.setHorizontalSpacing(ui_scale.DESIGN_TOKENS["space"])  # v1.30.0: 1rem gaps
        self.statistics_layout.setVerticalSpacing(ui_scale.DESIGN_TOKENS["space"])
        self.stat_cards = [StatCard(data) for data in STATISTICS]
        self._statistics_columns = 0
        outer.addLayout(self.statistics_layout)

        self.body_layout = QGridLayout()
        self.body_layout.setContentsMargins(0, 0, 0, 0)
        self.body_layout.setHorizontalSpacing(14)
        self.body_layout.setVerticalSpacing(14)
        outer.addLayout(self.body_layout)

        self.charts_container = QWidget()
        self.charts_layout = QGridLayout(self.charts_container)
        self.charts_layout.setContentsMargins(0, 0, 0, 0)
        self.charts_layout.setHorizontalSpacing(14)
        self.charts_layout.setVerticalSpacing(14)
        self.platform_card = PlatformDistributionCard()
        self.activity_chart_card = VideoActivityCard()
        self._chart_columns = 0

        self.recent_creators = RecentCreatorsCard()
        self.recent_creators.viewAllClicked.connect(lambda: self.navigateRequested.emit("creators"))
        self.recent_creators.addCreatorClicked.connect(lambda: self.navigateRequested.emit("creators"))
        self.recent_videos = RecentVideosCard()
        self.recent_videos.viewAllClicked.connect(lambda: self.navigateRequested.emit("videos"))

        self.insights_container = QWidget()
        self.insights_layout = QGridLayout(self.insights_container)
        self.insights_layout.setContentsMargins(0, 0, 0, 0)
        self.insights_layout.setHorizontalSpacing(14)
        self.insights_layout.setVerticalSpacing(14)
        self.top_creators = TopCreatorsCard()
        self.top_creators.viewAllClicked.connect(lambda: self.navigateRequested.emit("creators"))
        self.tasks = TasksCard()
        self.tasks.navigateRequested.connect(self.navigateRequested)
        self.activity = RecentActivityCard()
        self.activity.viewAllClicked.connect(lambda: self.navigateRequested.emit("reports"))
        self._mode = ""
        self._insights_columns = 0
        self._apply_layout(1400)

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

    def _set_insights_columns(self, columns: int, wide: bool) -> None:
        signature = (columns, wide)
        if signature == self._insights_columns:
            return
        self._insights_columns = signature
        for card in (self.top_creators, self.tasks, self.activity):
            self.insights_layout.removeWidget(card)
        if wide:
            self.insights_container.setFixedWidth(390)
            self.insights_layout.addWidget(self.top_creators, 0, 0)
            self.insights_layout.addWidget(self.tasks, 1, 0)
            self.insights_layout.addWidget(self.activity, 2, 0)
        else:
            self.insights_container.setMinimumWidth(0)
            self.insights_container.setMaximumWidth(16777215)
            if columns == 2:
                self.insights_layout.addWidget(self.top_creators, 0, 0)
                self.insights_layout.addWidget(self.tasks, 0, 1, alignment=Qt.AlignmentFlag.AlignTop)
                self.insights_layout.addWidget(self.activity, 1, 0, 1, 2)
            else:
                self.insights_layout.addWidget(self.top_creators, 0, 0)
                self.insights_layout.addWidget(self.tasks, 1, 0)
                self.insights_layout.addWidget(self.activity, 2, 0)
        for column in range(2):
            self.insights_layout.setColumnStretch(column, 1 if not wide and columns == 2 else 0)

    def _set_mode(self, mode: str) -> None:
        if mode == self._mode:
            return
        self._mode = mode
        widgets = (self.charts_container, self.recent_creators, self.recent_videos, self.insights_container)
        for widget in widgets:
            self.body_layout.removeWidget(widget)
        if mode == "wide":
            self.body_layout.addWidget(self.charts_container, 0, 0)
            self.body_layout.addWidget(self.recent_creators, 1, 0)
            self.body_layout.addWidget(self.recent_videos, 2, 0)
            self.body_layout.addWidget(self.insights_container, 0, 1, 3, 1)
            self.body_layout.setColumnStretch(0, 1)
            self.body_layout.setColumnStretch(1, 0)
        else:
            self.body_layout.addWidget(self.charts_container, 0, 0)
            self.body_layout.addWidget(self.recent_creators, 1, 0)
            self.body_layout.addWidget(self.recent_videos, 2, 0)
            self.body_layout.addWidget(self.insights_container, 3, 0)
            self.body_layout.setColumnStretch(0, 1)
            self.body_layout.setColumnStretch(1, 0)

    def _apply_layout(self, width: int) -> None:
        width = ui_scale.design_width(width)  # v1.30.0: breakpoints in design px (the UI may be scaled)
        mode = "wide" if width >= 1300 else "medium" if width >= 820 else "narrow"
        statistics_columns = 6 if mode == "wide" else 3 if width >= 1000 else 2 if width >= 560 else 1
        chart_columns = 2 if mode == "wide" or width >= 850 else 1
        insights_columns = 1 if mode == "wide" or width < 950 else 2
        gallery_width = width - 40 - (404 if mode == "wide" else 0)
        gallery_columns = ui_scale.grid_columns(
            gallery_width, 140, ui_scale.DESIGN_TOKENS["space"], max_columns=max(1, len(self.recent_creators.cards))
        )
        self._set_header_columns(2 if width >= 720 else 1)
        self._set_statistics_columns(statistics_columns)
        self._set_chart_columns(chart_columns)
        self._set_mode(mode)
        self._set_insights_columns(insights_columns, mode == "wide")
        self.recent_creators.set_columns(gallery_columns)
        outer_layout = self.layout()
        outer_layout.invalidate()
        outer_layout.activate()
        self.updateGeometry()

    def minimumSizeHint(self):
        size = self.layout().sizeHint()
        size.setWidth(0)
        return size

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
