"""Creator Details side panel (Creators page).

v1.35.0 (owner mockup): the panel fills the whole height of its column. The free height is shared out evenly
between the four section gaps (profile -> stats -> Basic Information -> Recent Videos -> Quick Actions), so a
maximized window shows everything with no scrollbar; when the window is too short for the panel's natural height
the gaps stay at their minimum and the Details scroll area scrolls. Recent Videos lists the creator's real
library videos (Video Manager / ``library_store``) or a "No videos fetched yet" card. Quick Actions is one 50/50
row pinned to the bottom: lime "Open Creator Page" + red-outline "Delete Creator" (no Pause button any more).
"""

from PySide6.QtCore import QEvent, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QCursor, QPixmap
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QSizePolicy,
    QSpacerItem,
    QStackedLayout,
    QTabWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from app import ui_scale

from app.data.sample_data import Creator, demo_video_library
from app.resources.artwork import video_thumbnail
from app.resources.icons import country_pixmap, icon, pixmap, platform_pixmap
from app.services.platforms import creator_platform, platform_label
from app.widgets.avatar import CreatorAvatar
from app.widgets.common import ElidedLabel, IconLabel, IconValueLabel, Pill, ViewAllButton
from app.widgets.creator_cards import StatusBadge, niche_badge


class DetailTabPlaceholder(QWidget):
    def __init__(self, icon_name: str, title: str, description: str, notes: bool = False):
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 28, 8, 18)
        layout.setSpacing(12)
        picture = QLabel()
        picture.setPixmap(pixmap(icon_name, "#6C9135", 38))
        picture.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(picture)
        title_label = QLabel(title)
        title_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        title_label.setStyleSheet("font-size:16px;font-weight:700;")
        layout.addWidget(title_label)
        self.description = QLabel(description)
        self.description.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.description.setWordWrap(True)
        self.description.setStyleSheet("font-size:12px;color:#77776F;")
        layout.addWidget(self.description)
        if notes:
            editor = QPlainTextEdit()
            editor.setObjectName("CreatorNotes")
            editor.setPlaceholderText("Write demo notes for this creator...")
            editor.setMinimumHeight(180)
            layout.addWidget(editor)
        layout.addStretch()


class _HeaderStatusBadge(StatusBadge):
    """The shared status pill, one step larger for the Creator Details profile header (colours stay shared)."""

    def set_status(self, status: str) -> None:
        super().set_status(status)
        self.setStyleSheet(self.styleSheet() + "padding:4px 11px;font-size:13px;")


def _header_niche_badge(niche: str) -> QLabel:
    badge = niche_badge(niche)
    badge.setObjectName("CreatorDetailsHeaderNiche")
    badge.setStyleSheet(badge.styleSheet() + " padding: 4px 11px; font-size: 13px;")
    return badge


class CreatorDetailsPanel(QFrame):
    editRequested = Signal(str)
    pauseRequested = Signal(str)   # kept for API compatibility; v1.35.0 has no Pause button in the panel
    deleteRequested = Signal(str)
    openRequested = Signal(str)
    backRequested = Signal()
    viewVideosRequested = Signal(str)
    downloadNewRequested = Signal(str)   # v1.55.0 "N new videos since last check" card > Download new
    showNewRequested = Signal(str)       # v1.60.4 (owner) "Show new": go to the NEW videos on the creator's page
    clearNewRequested = Signal(str)      # v1.60.4 "Not new": they were not new - clear the NEW tags

    GAP_MIN = 10            # design px: smallest gap between the main sections
    HEADER_AVATAR = 80      # design px: profile header DP circle
    VIDEOS_GAP = 12         # design px: fixed gap Joined Date -> Recent Videos and Recent Videos -> Quick Actions
    GAP_BASES = (10, 12, 12, 12)  # design px per section gap: profile/stats, stats/tabs, info/recent, recent/actions
    MAX_RECENT_VIDEOS = 3   # rows shown under Recent Videos (fewer when the window is too short)
    EMPTY_VIDEOS_TEXT = "No videos fetched yet"
    INFO_ROWS = (
        ("user", "Username", "username"),
        ("tag", "Main Niche", "niche"),
        ("tag", "Sub-Niches", "sub_niches"),
        ("volume", "Audio Type", "audio_types"),
        ("layers", "Platform", "platform"),      # v1.39.0: neutral field icon; the logo sits by the value
        ("map-pin", "Country", "country"),
        ("check-circle", "Status", "status"),
        ("calendar", "Joined Date", "joined"),
    )

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("DetailsCard")
        # own size only (layout + styles still scale): balance() sets the max height in real px
        ui_scale.set_no_scale(self, "size")
        self.creator: Creator | None = None
        self.recent_videos: list[dict] = []
        self.video_row_widgets: list[QWidget] = []
        self._natural_height = 0
        self._balancing = False
        self.stack = QStackedLayout(self)
        self.stack.setContentsMargins(0, 0, 0, 0)
        self.empty_page = self._build_empty()
        self.content = self._build_content()
        self.stack.addWidget(self.empty_page)
        self.stack.addWidget(self.content)
        self._balance_timer = QTimer(self)
        self._balance_timer.setSingleShot(True)
        self._balance_timer.timeout.connect(self.balance)
        self._balanced_hint = -1
        # a font / style change (UI scale step) or new content changes the natural height without a resize
        self.content.installEventFilter(self)

    # ------------------------------------------------------------------ height fitting (v1.35.0)
    def minimumSizeHint(self):
        # the natural height (minimum gaps) - never the stretched one, so the scroll area can shrink it again
        if self.stack.currentWidget() is self.content:
            return QSize(0, self.natural_height())
        return QSize(0, self.layout().sizeHint().height())

    def natural_height(self) -> int:
        """Panel height with the minimum section gaps, from the live layout (valid before ``balance`` runs, e.g.
        right after the page is shown at a new size / UI scale)."""
        gaps = sum(gap.sizeHint().height() for gap in self.section_gaps)
        base = sum(self._gap_base(index) for index in range(len(self.section_gaps)))
        frame = self.frameWidth() * 2 if self.width() <= 0 else max(0, self.height() - self.contentsRect().height())
        return self.content_layout.sizeHint().height() - gaps + base + frame

    def _frame_extra(self) -> int:
        """Height the card's own frame / border takes around the content."""
        return max(0, self.height() - self.contentsRect().height())

    def _available_height(self) -> int:
        """Height the content can use: the Details scroll viewport (or the panel itself) minus the card frame."""
        parent = self.parentWidget()
        if parent is not None and parent.objectName() == "qt_scrollarea_viewport":
            return parent.height() - self._frame_extra()
        return self.height() - self._frame_extra()

    def _content_hint(self) -> int:
        """Natural content height right now (no stale cached hints after Recent Videos rows were shown / hidden)."""
        self.video_rows.invalidate()
        for widget in (self.video_rows_host, self.videos_empty, self.overview_page, self.tabs):
            widget.updateGeometry()
        for layout in (self.overview_layout, self.content_layout):
            layout.invalidate()
        return self.content_layout.sizeHint().height()

    def balance(self) -> None:
        """Fit the panel to the height it gets: as many Recent Videos rows as fit (1..3), then the spare height
        shared out evenly between the four section gaps."""
        if self._balancing or self.stack.currentWidget() is not self.content:
            return
        self._balancing = True
        try:
            for index, gap in enumerate(self.section_gaps):
                gap.changeSize(0, self._gap_base(index), QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Fixed)
            available = self._available_height()
            rows = self.video_row_widgets
            for row in rows:
                row.setVisible(True)
            natural = self._content_hint()
            visible = len(rows)
            while visible > 1 and natural > available:
                visible -= 1
                rows[visible].setVisible(False)
                natural = self._content_hint()
            # every gap stays compact; on a tall window the card ends right under Quick Actions (top-aligned in
            # the Details scroll area) instead of stretching the gaps
            self._content_hint()
            natural += self._frame_extra()
            if self.maximumHeight() != natural:
                self.setMaximumHeight(natural)
            changed = natural != self._natural_height
            self._natural_height = natural
            if changed:
                self.updateGeometry()
            # lay the nested layouts out now (not on a later LayoutRequest): no squeezed rows in between
            for layout in (self.content_layout, self.overview_layout, self.video_rows):
                layout.activate()
            self._balanced_hint = self.content_layout.sizeHint().height()
        finally:
            self._balancing = False

    def eventFilter(self, watched, event) -> bool:  # noqa: N802 - Qt name
        if watched is self.content and event.type() == QEvent.Type.LayoutRequest and not self._balancing:
            if self.content_layout.sizeHint().height() != self._balanced_hint:
                self.schedule_balance()
        return super().eventFilter(watched, event)

    def schedule_balance(self) -> None:
        self._balance_timer.start(0)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self.balance()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self.schedule_balance()

    def section_gap_heights(self) -> list[int]:
        return [gap.sizeHint().height() for gap in self.section_gaps]

    def _gap(self) -> QSpacerItem:
        return QSpacerItem(0, self.GAP_MIN, QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Fixed)

    def _gap_base(self, index: int) -> int:
        """Fixed height of section gap ``index`` (all four gaps stay compact, see ``GAP_BASES``)."""
        return ui_scale.px(self.GAP_BASES[index])

    # ------------------------------------------------------------------ build
    def _build_empty(self) -> QWidget:
        widget = QWidget()
        layout = QVBoxLayout(widget)
        layout.setContentsMargins(30, 50, 30, 50)
        layout.addStretch()
        picture = QLabel()
        picture.setPixmap(pixmap("user", "#7A9B4B", 48))
        picture.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(picture)
        title = QLabel("Select a creator")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        title.setStyleSheet("font-size:19px;font-weight:700;")
        layout.addWidget(title)
        text = QLabel("Choose a profile from the gallery to view creator details and quick actions.")
        text.setAlignment(Qt.AlignmentFlag.AlignCenter)
        text.setWordWrap(True)
        text.setStyleSheet("font-size:12px;color:#77776F;")
        layout.addWidget(text)
        layout.addStretch()
        return widget

    @staticmethod
    def _icon_button(name: str, tooltip: str) -> QToolButton:
        button = QToolButton()
        button.setObjectName("DetailsIconButton")
        button.setIcon(icon(name, size=19))
        button.setIconSize(QSize(19, 19))
        button.setFixedSize(32, 32)
        button.setToolTip(tooltip)
        button.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        return button

    @staticmethod
    def _divider(name: str) -> QFrame:
        line = QFrame()
        line.setObjectName(name)
        line.setFixedHeight(1)
        line.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        return line

    @staticmethod
    def _section_title(text: str) -> QLabel:
        label = QLabel(text)
        label.setObjectName("DetailsSectionTitle")
        label.setStyleSheet("font-size:15px;font-weight:700;")
        return label

    def _build_content(self) -> QWidget:
        widget = QWidget()
        widget.setObjectName("CreatorDetailsContent")
        layout = QVBoxLayout(widget)
        self.content_layout = layout
        layout.setContentsMargins(18, 14, 18, 14)
        layout.setSpacing(0)
        self.section_gaps: list[QSpacerItem] = []

        header = QHBoxLayout()
        header.setSpacing(8)
        title = QLabel("Creator Details")
        title.setStyleSheet("font-size:18px;font-weight:700;")
        header.addWidget(title)
        header.addStretch()
        back = QPushButton("  Back to List")
        back.setObjectName("SecondaryButton")
        back.setIcon(icon("arrow-left", size=16))
        back.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        back.clicked.connect(self.backRequested)
        self.back_button = back
        header.addWidget(back)
        layout.addLayout(header)
        layout.addSpacing(12)

        profile = QHBoxLayout()
        profile.setSpacing(16)
        self.avatar = CreatorAvatar(0, self.HEADER_AVATAR)   # real DP (photo_path) + platform badge bottom-right
        self.avatar.setObjectName("CreatorDetailsHeaderAvatar")
        profile.addWidget(self.avatar, alignment=Qt.AlignmentFlag.AlignVCenter)
        identity = QVBoxLayout()
        identity.setSpacing(4)
        # CreatorAvatar is the circle + a 12 px badge margin right/bottom: nudge the stack up onto the circle's
        # centre without making the row taller than the avatar (stats stay directly below the DP)
        identity.setContentsMargins(0, 0, 0, 6)
        identity.addStretch()
        self.status = _HeaderStatusBadge()
        self.status.setObjectName("CreatorDetailsHeaderStatus")
        identity.addWidget(self.status, alignment=Qt.AlignmentFlag.AlignLeft)
        self.username = ElidedLabel()             # long handles elide (full text in the tooltip), never clip
        self.username.setObjectName("CreatorDetailsUsername")
        identity.addWidget(self.username)
        self.niche = QHBoxLayout()
        self.niche.setSpacing(6)
        identity.addLayout(self.niche)
        identity.addStretch()
        profile.addLayout(identity, stretch=1)
        edit = self._icon_button("pencil", "Edit creator")
        edit.clicked.connect(lambda: self._emit(self.editRequested))
        profile.addWidget(edit, alignment=Qt.AlignmentFlag.AlignTop)
        layout.addLayout(profile)

        gap = self._gap()
        self.section_gaps.append(gap)          # 1: profile -> stats
        layout.addItem(gap)

        # three equal columns with hairline dividers; one grid row per line keeps the numbers (and the labels) on a
        # shared baseline whatever the column widths
        self.stats_frame = QFrame()
        self.stats_frame.setObjectName("CreatorDetailsStats")
        statistics = QGridLayout(self.stats_frame)
        statistics.setContentsMargins(0, 6, 0, 6)
        statistics.setHorizontalSpacing(0)
        statistics.setVerticalSpacing(2)
        self.stat_values = []
        self.stat_captions = []
        for index, label in enumerate(("Followers", "Total Views", "Total Videos")):
            column = index * 2
            value = QLabel("—")
            value.setObjectName("CreatorStatValue")
            value.setAlignment(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignBottom)
            value.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)   # equal columns
            statistics.addWidget(value, 0, column)
            caption = QLabel(label)
            caption.setObjectName("CreatorDetailsStatsLabel")
            caption.setAlignment(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop)
            caption.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
            statistics.addWidget(caption, 1, column)
            statistics.setColumnStretch(column, 1)
            self.stat_values.append(value)
            self.stat_captions.append(caption)
            if index < 2:
                separator = QFrame()
                separator.setObjectName("CreatorDetailsStatsDivider")
                separator.setFixedWidth(1)
                statistics.addWidget(separator, 0, column + 1, 2, 1)
        layout.addWidget(self.stats_frame)

        gap = self._gap()
        self.section_gaps.append(gap)          # 2: stats -> tabs / Basic Information
        layout.addItem(gap)

        self.tabs = QTabWidget()
        self.tabs.setObjectName("CreatorDetailTabs")
        self.tabs.setDocumentMode(True)
        bar = self.tabs.tabBar()
        bar.setExpanding(True)                 # Overview .. Notes spread over one aligned row
        bar.setUsesScrollButtons(False)
        bar.setElideMode(Qt.TextElideMode.ElideNone)
        bar.setDrawBase(False)
        self.tabs.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Preferred)
        self.overview_page = self._build_overview()
        self.tabs.addTab(self.overview_page, "Overview")
        self.videos_placeholder = DetailTabPlaceholder("video", "Creator videos", "Video records for this creator.")
        self.downloads_placeholder = DetailTabPlaceholder("download", "Downloads", "Download history for this creator.")
        self.uploads_placeholder = DetailTabPlaceholder("upload", "Uploads", "Upload history for this creator.")
        self.notes_placeholder = DetailTabPlaceholder("file", "Creator notes", "Notes are local to this session.", notes=True)
        self.tabs.addTab(self.videos_placeholder, "Videos (0)")
        self.tabs.addTab(self.downloads_placeholder, "Downloads")
        self.tabs.addTab(self.uploads_placeholder, "Uploads")
        self.tabs.addTab(self.notes_placeholder, "Notes")
        self.tabs.currentChanged.connect(lambda _index: self.schedule_balance())
        layout.addWidget(self.tabs)

        gap = self._gap()
        self.section_gaps.append(gap)          # 4: Recent Videos -> Quick Actions (3 is inside Overview)
        layout.addItem(gap)
        layout.addWidget(self._build_quick_actions())
        # order of the four gaps top -> bottom: profile/stats, stats/info, info/recent, recent/actions
        self.section_gaps = [self.section_gaps[0], self.section_gaps[1], self._info_gap, self.section_gaps[2]]
        return widget

    def _build_overview(self) -> QWidget:
        overview = QWidget()
        overview.setObjectName("CreatorOverview")
        layout = QVBoxLayout(overview)
        self.overview_layout = layout
        layout.setContentsMargins(0, 12, 0, 0)
        layout.setSpacing(0)

        info_header = QHBoxLayout()
        info_header.addWidget(self._section_title("Basic Information"))
        info_header.addStretch()
        edit = self._icon_button("pencil", "Edit basic information")
        edit.clicked.connect(lambda: self._emit(self.editRequested))
        info_header.addWidget(edit)
        layout.addLayout(info_header)
        layout.addSpacing(6)

        grid = QGridLayout()
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(7)
        self.info_grid = grid
        self.info_values = {}
        self.info_captions = {}
        self.info_icons = {}
        for row, (icon_name, label, key) in enumerate(self.INFO_ROWS):
            row_icon = IconLabel(icon_name, 17, "#3F3F3A")
            if key == "platform":
                row_icon.setObjectName("CreatorInfoPlatformIcon")
            grid.addWidget(row_icon, row, 0, alignment=Qt.AlignmentFlag.AlignVCenter)
            self.info_icons[key] = row_icon
            caption = QLabel(label)
            caption.setObjectName("CreatorInfoLabel")
            caption.setStyleSheet("font-size:13px;color:#4A4A44;")
            grid.addWidget(caption, row, 1)
            self.info_captions[key] = caption
            if key == "status":
                self.info_status = StatusBadge()
                grid.addWidget(self.info_status, row, 2, alignment=Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            else:
                multiline = key in ("sub_niches", "audio_types")
                # v1.39.0: Platform / Country show the brand logo / flag right before the value text
                value = QLabel("—") if multiline else (IconValueLabel("—") if key in ("platform", "country")
                                                         else ElidedLabel("—"))
                value.setObjectName("CreatorInfoValue")
                value.setMinimumWidth(0)
                if multiline:
                    value.setWordWrap(True)
                value.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                value.setStyleSheet("font-size:13px;color:#171717;")
                grid.addWidget(value, row, 2)
                self.info_values[key] = value
        grid.setColumnStretch(1, 0)
        grid.setColumnStretch(2, 1)
        layout.addLayout(grid)

        self._info_gap = self._gap()            # 3: Basic Information -> Recent Videos
        layout.addItem(self._info_gap)
        layout.addWidget(self._divider("CreatorDetailsVideosDivider"))
        layout.addSpacing(ui_scale.px(self.VIDEOS_GAP))

        recent_header = QHBoxLayout()
        recent_header.setSpacing(8)
        self.recent_title = ElidedLabel("Recent Videos")
        self.recent_title.setObjectName("DetailsSectionTitle")
        self.recent_title.setStyleSheet("font-size:15px;font-weight:700;")
        recent_header.addWidget(self.recent_title, stretch=1)
        self.view_all_button = ViewAllButton()
        self.view_all_button.clicked.connect(lambda: self._emit(self.viewVideosRequested))
        recent_header.addWidget(self.view_all_button, alignment=Qt.AlignmentFlag.AlignVCenter)
        layout.addLayout(recent_header)
        layout.addSpacing(8)

        # v1.55.0 (owner-approved marks design): warm card "● N new videos since last check · 2 days ago" + lime
        # "Download new" (the creator's NEW videos from the in-app browser, through the normal download pipeline)
        self.new_videos_card = QFrame()
        self.new_videos_card.setObjectName("CreatorNewVideosCard")
        new_layout = QVBoxLayout(self.new_videos_card)
        new_layout.setContentsMargins(12, 10, 12, 10)
        new_layout.setSpacing(8)
        self.new_videos_label = QLabel()
        self.new_videos_label.setObjectName("CreatorNewVideosText")
        self.new_videos_label.setTextFormat(Qt.TextFormat.RichText)
        self.new_videos_label.setWordWrap(True)
        new_layout.addWidget(self.new_videos_label)
        self.download_new_button = QPushButton("Download new")
        self.download_new_button.setObjectName("OpenCreatorButton")
        self.download_new_button.setProperty("newVideos", True)
        self.download_new_button.setFixedHeight(34)
        self.download_new_button.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.download_new_button.clicked.connect(lambda: self._emit(self.downloadNewRequested))
        buttons = QHBoxLayout()
        buttons.setSpacing(8)
        buttons.addWidget(self.download_new_button, stretch=1)
        self.show_new_button = QPushButton("Show new")
        self.show_new_button.setObjectName("CreatorShowNewButton")
        self.show_new_button.setFixedHeight(34)
        self.show_new_button.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.show_new_button.setToolTip("Go to the new videos on the creator's page and highlight them")
        self.show_new_button.clicked.connect(lambda: self._emit(self.showNewRequested))
        buttons.addWidget(self.show_new_button, stretch=1)
        new_layout.addLayout(buttons)
        self.clear_new_button = QPushButton("Not new? Clear")
        self.clear_new_button.setObjectName("CreatorClearNewButton")
        self.clear_new_button.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.clear_new_button.setToolTip("These videos were not new - remove the NEW tags")
        self.clear_new_button.clicked.connect(lambda: self._emit(self.clearNewRequested))
        new_layout.addWidget(self.clear_new_button, alignment=Qt.AlignmentFlag.AlignRight)
        self.new_videos_card.setVisible(False)
        layout.addWidget(self.new_videos_card)
        self.new_videos_gap = QWidget()
        self.new_videos_gap.setFixedHeight(8)
        self.new_videos_gap.setVisible(False)
        layout.addWidget(self.new_videos_gap)

        self.videos_empty = QFrame()
        self.videos_empty.setObjectName("CreatorVideosEmpty")
        empty_layout = QHBoxLayout(self.videos_empty)
        empty_layout.setContentsMargins(14, 12, 14, 12)
        empty_layout.setSpacing(10)
        empty_layout.addStretch()
        self.videos_empty_icon = IconLabel("video", 20, "#55554E")
        empty_layout.addWidget(self.videos_empty_icon)
        self.videos_empty_text = QLabel(self.EMPTY_VIDEOS_TEXT)
        self.videos_empty_text.setObjectName("CreatorVideosEmptyText")
        self.videos_empty_text.setStyleSheet("font-size:13px;color:#4A4A44;")
        empty_layout.addWidget(self.videos_empty_text)
        empty_layout.addStretch()
        layout.addWidget(self.videos_empty)

        self.video_rows_host = QWidget()
        self.video_rows = QVBoxLayout(self.video_rows_host)
        self.video_rows.setContentsMargins(0, 0, 0, 0)
        self.video_rows.setSpacing(7)
        layout.addWidget(self.video_rows_host)
        return overview

    def _build_quick_actions(self) -> QWidget:
        footer = _QuickActionsFooter()
        footer.setObjectName("CreatorQuickActions")
        layout = QVBoxLayout(footer)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self._divider("CreatorDetailsActionsDivider"))
        layout.addSpacing(ui_scale.px(self.VIDEOS_GAP))
        layout.addWidget(self._section_title("Quick Actions"))
        layout.addSpacing(9)
        row = QHBoxLayout()
        row.setSpacing(10)
        self.open_button = QPushButton(" Open Creator Page")
        self.open_button.setObjectName("OpenCreatorButton")
        self.open_button.setIcon(icon("external-link", "#171717", 18))
        self.open_button.setIconSize(QSize(18, 18))
        self.open_button.clicked.connect(lambda: self._emit(self.openRequested))
        self.delete_button = QPushButton(" Delete Creator")
        self.delete_button.setObjectName("DangerButton")
        self.delete_button.setIcon(icon("trash", "#D23F3F", 18))
        self.delete_button.setIconSize(QSize(18, 18))
        self.delete_button.clicked.connect(lambda: self._emit(self.deleteRequested))
        for button in (self.open_button, self.delete_button):
            button.setFixedHeight(42)
            button.setMinimumWidth(0)
            button.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
            button.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
            button.setProperty("quickAction", True)
            row.addWidget(button, stretch=1)      # 50 / 50
        layout.addLayout(row)
        footer.buttons = {self.open_button: ("Open Creator Page", "Open Page"),
                          self.delete_button: ("Delete Creator", "Delete")}
        footer.fit_labels()
        self.quick_actions = footer
        return footer

    # ------------------------------------------------------------------ data
    def _emit(self, signal: Signal) -> None:
        if self.creator is not None:
            signal.emit(self.creator.username)

    def set_creator(self, creator: Creator | None, videos: list[dict] | None = None,
                    video_count: int | None = None) -> None:
        """``videos``: the creator's recent videos (newest first) as dicts with caption / views / likes / status and
        ``thumbnail`` (artwork index) or ``thumbnail_path``. ``video_count``: how many videos the library holds for
        the creator (None = the creator record's own count)."""
        self.creator = creator
        if creator is None:
            self.setMaximumHeight(16777215)
            self.stack.setCurrentWidget(self.empty_page)
            self.updateGeometry()
            return
        self.stack.setCurrentWidget(self.content)
        self.avatar.picture.set_placeholder(creator.avatar)
        platform = creator_platform(creator)   # v1.37.0: saved platform -> profile URL -> "" (neutral, "Unknown")
        self.avatar.set_platform(platform)
        self.info_values["platform"].set_value_pixmap(platform_pixmap(platform, 16))   # v1.39.0 logo by the value
        self.info_values["country"].set_value_pixmap(country_pixmap(creator.country or "Unknown", 16))
        if creator.photo_path:
            self.avatar.set_image(creator.photo_path)
        else:
            self.avatar.picture.clear_image()
        self.status.set_status(creator.status)
        self.username.setText(creator.username)
        while self.niche.count():
            item = self.niche.takeAt(0)
            if item.widget():
                item.widget().hide()   # no stray badge drawn over the panel while deleteLater is pending
                item.widget().deleteLater()
        self.niche.addWidget(_header_niche_badge(creator.niche))
        self.niche.addStretch()
        count = creator.videos if video_count is None else video_count
        self.stat_values[0].setText(creator.followers)
        self.stat_values[1].setText(creator.total_views or creator.views)
        self.stat_values[2].setText(str(count))
        self.tabs.setTabText(1, f"Videos ({count})")
        for key, value in self.info_values.items():
            field_value = getattr(creator, key)
            if key in ("sub_niches", "audio_types"):
                field_value = ", ".join(field_value) or "—"
            elif key == "platform":
                field_value = platform_label(platform)
            value.setText(field_value or "—")
        self.info_status.set_status(creator.status)
        self.recent_title.setText(f"Recent Videos ({creator.username})")
        self.videos_placeholder.description.setText(f"{count} video records for {creator.username}.")
        self.downloads_placeholder.description.setText(f"Download history for {creator.username}.")
        self.uploads_placeholder.description.setText(f"{creator.pending} pending uploads for {creator.username}.")
        self.notes_placeholder.description.setText(f"Local notes for {creator.username}.")
        self._set_recent_videos(creator, videos)
        self.balance()
        self.schedule_balance()

    def set_new_videos(self, count: int, text: str = "", busy: bool = False) -> None:
        """v1.55.0: show / hide the "N new videos since last check" card (``count`` = 0 hides it)."""
        shown = count > 0 or busy
        if shown:
            self.new_videos_label.setText(
                f'<span style="color:#F97316;font-size:14px;">●</span>&nbsp; <span style="color:#3A2A12;">{text}</span>')
            self.download_new_button.setEnabled(not busy and count > 0)
            self.show_new_button.setEnabled(count > 0)
            self.clear_new_button.setEnabled(not busy and count > 0)
            self.download_new_button.setText("Downloading…" if busy else "Download new")
        if self.new_videos_card.isHidden() == shown:
            self.new_videos_card.setVisible(shown)
            self.new_videos_gap.setVisible(shown)
            self.schedule_balance()

    def visible_video_rows(self) -> list[QWidget]:
        return [row for row in self.video_row_widgets if not row.isHidden()]

    RECENT_THUMB = (44, 58)      # v1.60.0: portrait like the reels themselves

    def _request_recent_thumb(self, video: dict, label: QLabel) -> None:
        """v1.60.0 (owner): the real thumbnail (downloaded file frame / platform picture), the same provider the Video
        Manager cards use; demo rows keep their artwork."""
        if not video.get("url") and not video.get("local_path"):
            return
        try:
            from app.widgets.reels_grid import reel_thumbnail_provider

            provider = reel_thumbnail_provider()
            if not getattr(self, "_thumb_hooked", False):
                provider.ready.connect(self._recent_thumb_ready)
                self._thumb_hooked = True
            key = provider.request(video.get("url", ""), video.get("local_path", ""), video.get("thumbnail_url", ""),
                                   video.get("thumbnail_path", ""))
        except Exception:  # noqa: BLE001 - a thumbnail must never break the Details panel
            return
        if key:
            label.setProperty("thumbKey", key)

    def _recent_thumb_ready(self, key: str, image) -> None:
        if not key or image is None or image.isNull():
            return
        for row in list(self.video_row_widgets):
            try:
                label = row.findChild(QLabel, "CreatorRecentThumb")
            except RuntimeError:
                continue
            if label is not None and label.property("thumbKey") == key:
                label.setPixmap(recent_thumb(QPixmap.fromImage(image), label.property("platform") or ""))

    def _set_recent_videos(self, creator: Creator, videos: list[dict] | None = None) -> None:
        while self.video_rows.count():
            item = self.video_rows.takeAt(0)
            if item.widget():
                item.widget().hide()
                item.widget().deleteLater()
        self.video_row_widgets = []
        records = demo_video_library().get(creator.username, []) if videos is None else videos
        self.recent_videos = list(records[: self.MAX_RECENT_VIDEOS])
        has_videos = bool(self.recent_videos)
        self.videos_empty.setVisible(not has_videos)
        self.video_rows_host.setVisible(has_videos)
        colors = {
            "Downloaded": ("#E7FBD2", "#5A7F35"),
            "Pending": ("#FFF0DF", "#AD7A43"),
            "Ready": ("#E1F4FD", "#3486A0"),
            "Downloading": ("#E1F4FD", "#3486A0"),
            "Failed": ("#FDE7E5", "#B3433B"),
        }
        for video in self.recent_videos:
            row = QWidget()
            row.setObjectName("CreatorRecentVideo")
            layout = QHBoxLayout(row)
            layout.setContentsMargins(0, 0, 0, 0)
            layout.setSpacing(9)
            thumbnail = QLabel()
            thumbnail.setObjectName("CreatorRecentThumb")
            platform = video.get("platform") or getattr(creator, "platform", "") or ""
            thumbnail.setProperty("platform", platform)
            picture = QPixmap(video.get("thumbnail_path") or "") if video.get("thumbnail_path") else QPixmap()
            if picture.isNull():
                picture = video_thumbnail(int(video.get("thumbnail", 0) or 0), *self.RECENT_THUMB)
            thumbnail.setPixmap(recent_thumb(picture, platform))
            thumbnail.setFixedSize(*self.RECENT_THUMB)
            layout.addWidget(thumbnail)
            self._request_recent_thumb(video, thumbnail)
            text = QVBoxLayout()
            text.setSpacing(2)
            caption = ElidedLabel(video.get("caption") or "Untitled video")
            caption.setStyleSheet("font-size:12px;font-weight:600;")
            text.addWidget(caption)
            meta = QLabel(f"{video.get('views', '0')} views • {video.get('likes', '0')} likes")
            meta.setStyleSheet("font-size:11px;color:#77776F;")
            text.addWidget(meta)
            layout.addLayout(text, stretch=1)
            status = video.get("status") or "Pending"
            layout.addWidget(Pill(status, *colors.get(status, colors["Pending"])), alignment=Qt.AlignmentFlag.AlignVCenter)
            self.video_rows.addWidget(row)
            self.video_row_widgets.append(row)


def recent_thumb(picture: QPixmap, platform: str = "", size: tuple[int, int] = (44, 58)) -> QPixmap:
    """v1.60.0 Recent Videos thumbnail: the picture cropped to a rounded portrait tile, the platform icon at the
    bottom-right (Instagram / TikTok / YouTube / Facebook badge)."""
    from PySide6.QtCore import QRectF
    from PySide6.QtGui import QPainter, QPainterPath

    from app.resources.artwork import platform_badge

    width, height = size
    ratio = 2.0
    out = QPixmap(int(width * ratio), int(height * ratio))
    out.setDevicePixelRatio(ratio)
    out.fill(Qt.GlobalColor.transparent)
    painter = QPainter(out)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    clip = QPainterPath()
    clip.addRoundedRect(QRectF(0, 0, width, height), 7, 7)
    painter.setClipPath(clip)
    if not picture.isNull():
        scaled = picture.scaled(int(width * ratio), int(height * ratio), Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                                Qt.TransformationMode.SmoothTransformation)
        scaled.setDevicePixelRatio(ratio)
        painter.drawPixmap(int((width - scaled.width() / ratio) / 2), int((height - scaled.height() / ratio) / 2),
                           scaled)
    painter.setClipping(False)
    if platform:
        badge = platform_badge(platform, 16)
        if not badge.isNull():
            painter.drawPixmap(QRectF(width - 18, height - 18, 16, 16), badge, QRectF(badge.rect()))
    painter.end()
    return out


class _QuickActionsFooter(QWidget):
    """Quick Actions footer: when a 50 / 50 button is too narrow for its full label (narrow window / big UI scale)
    it shows a short label ("Open Page" / "Delete") with the full one in the tooltip, so text never clips."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.buttons: dict[QPushButton, tuple[str, str]] = {}

    def fit_labels(self) -> None:
        for button, (full, short) in self.buttons.items():
            button.ensurePolished()
            needed = (button.fontMetrics().horizontalAdvance(f" {full}") + button.iconSize().width()
                      + ui_scale.px(22))
            compact = 0 < button.width() < needed
            text = f" {short if compact else full}"
            if button.text() != text:
                button.setText(text)
            button.setToolTip(full if compact else "")

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self.fit_labels()
