from dataclasses import dataclass, field, replace

from PySide6.QtCore import QEvent, QPoint, QRect, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QCursor, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMenu,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QStackedWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from app import ui_scale
from app.data.sample_data import (
    AUDIO_VOICE_OVER,
    demo_creator_records,
    demo_video_library,
    Creator,
)
from app.pages.creator_dialog import CreatorDialog
from app.storage.creator_store import (
    DuplicateCreatorError,
    creator_store,
    display_username,
    normalize_username,
    store_local_photo,
)
from app.resources.icons import icon
from app.services import import_queue as iq
from app.services.import_links import LinkReport, analyze_links, clipboard_entries, link_for_row_display, short_reason
from app.storage import import_queue_store as qs
from app.data.niche_taxonomy import matches_main_niche
from app.widgets.advanced_filter import AdvancedFilterPanel, AdvancedFilterState, creator_has_sub_niche, filter_label
from app.widgets.common import IconLabel
from app.widgets.creator_cards import CreatorCard, PendingCreatorCard
from app.widgets.creator_details import CreatorDetailsPanel
from app.widgets.pagination import DEFAULT_PAGE_SIZE, PaginationBar, page_bounds, showing_text
from app.widgets.profile_browser import ProfileBrowserPanel
from app.services.asset_folders import linked_asset_names
from app.services.profile_urls import resolve_creator
from app.services import video_marks as vm
from app.services.clipboard_import import PLATFORM_LABELS
from app.storage.marks_store import creator_key as marks_creator_key, marks_store
from app.widgets.selection import RubberBandHost, band_hits, band_selection, context_targets, toggle_key


def _short(text: str, limit: int = 70) -> str:
    text = " ".join((text or "").split())
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


@dataclass
class CreatorsViewState:
    """v1.38.0: what "Back to Creators" restores after the in-app profile browser."""

    mode: str = "grid"
    search: str = ""
    advanced_filters: AdvancedFilterState = field(default_factory=AdvancedFilterState)
    page: int = 1
    page_size: int = DEFAULT_PAGE_SIZE
    scroll: int = 0
    selected: str | None = None
    details_open: bool = True


class GalleryContainer(RubberBandHost):
    """Card grid content. v1.20.0: drag on empty space draws a dashed lime selection box (app.widgets.selection)."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent, object_name="CreatorGalleryHost", dashed=True, band_name="CreatorSelectionBand")

    def minimumSizeHint(self):
        return QSize(0, self.layout().sizeHint().height())


class CreatorsPage(QWidget):
    navigateRequested = Signal(str)
    filterRequested = Signal()
    quickAddFinished = Signal(dict)  # v1.17.0: summary of a finished Quick Add batch
    # v1.55.0 Creator Details > "Download new" / hover download on the creator's page:
    # (creator handle, platform label, video URLs, resolution '' = setting, force = download again) -> Video Manager
    downloadUrlsRequested = Signal(str, str, list, str, bool)
    markUploadedRequested = Signal(str)        # v1.58.0 video key dragged out of the creator page -> Uploaded
    markAssetsUploadedRequested = Signal(str, list)   # v1.60.0 key + the assets ticked (creator in 2+ assets)
    # v1.59.2 (handle, platform label, url, on): mark Uploaded WITHOUT a download (main window -> Video Manager)
    markOnlyRequested = Signal(str, str, str, bool)
    # v1.65.7 reel menu Music Swap / Open in Video Manager: (handle, platform label, video URL, video key, act)
    musicFromPageRequested = Signal(str, str, str, str, str)
    quickSaved = Signal(str, str, bool, str)   # v1.64.0 analytics card saved (platform, username, ok, status text)

    @staticmethod
    def ask_mark_uploaded(parent, file_name="", thumb=None, caption_copied=False):
        """v1.59.1 the "Mark as Uploaded?" dialog -> (mark, don't ask again); tests replace it."""
        from app.widgets.drag_confirm import ask_mark_uploaded

        return ask_mark_uploaded(parent, file_name, thumb, caption_copied)

    # v1.17.0 Quick Add uses the app-wide import queue (same flow as Add Creator > Auto Import). Tests swap it.
    queue_factory = staticmethod(iq.import_queue)
    QUICK_HIDE_MS = 6000

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("CreatorsPage")
        self.store = creator_store()
        self.video_library = {
            username: [dict(video) for video in videos]
            for username, videos in demo_video_library().items()   # v1.46.2: {} unless CMP_DEMO_DATA=1
        }
        self.using_demo = False
        self._load_creators()
        self.selected_username: str | None = self.creators[0].username if self.creators else None
        self.search_text = ""
        self.advanced_filters = AdvancedFilterState()
        self.view_mode = "grid"
        self.cards: list[CreatorCard] = []
        # v1.23.0 pagination under the cards grid (resets to page 1 when search / filters / page size change)
        self.current_page = 1
        self.page_size = DEFAULT_PAGE_SIZE
        # v1.20.0 multi-select (usernames), separate from the Creator Details selection
        self.checked_usernames: set[str] = set()
        self._band_base: set[str] = set()
        self.library = None  # library_store for "Link to Asset" (tests inject a temp LibraryStore)
        self._gallery_columns = 4
        self._body_mode = ""
        self._top_columns = 0
        self._controls_compact: bool | None = None
        # v1.17.0 Quick Add state
        self.quick_queue: iq.ImportQueue | None = None
        self.pending_cards: dict[int, PendingCreatorCard] = {}
        self._fresh_ids: list[int] = []  # creators added by Quick Add this session, newest first (shown first)
        self._batch: dict = self._new_batch()
        self._quick_hide = QTimer(self)
        self._quick_hide.setSingleShot(True)
        self._quick_hide.timeout.connect(self._hide_quick_progress)

        self.outer_layout = QVBoxLayout(self)
        self.outer_layout.setContentsMargins(20, 16, 20, 22)
        self.outer_layout.setSpacing(12)
        self._build_header()
        self._build_active_filters()
        self._build_body()
        self.refresh_all()
        self._apply_layout(1400)

    def _build_header(self) -> None:
        self.top_layout = QGridLayout()
        self.top_layout.setContentsMargins(0, 0, 0, 0)
        self.top_layout.setHorizontalSpacing(16)
        self.heading = QWidget()
        heading_layout = QVBoxLayout(self.heading)
        heading_layout.setContentsMargins(0, 0, 0, 0)
        heading_layout.setSpacing(2)
        title = QLabel("Creators")
        title.setObjectName("PageTitle")
        heading_layout.addWidget(title)
        subtitle = QLabel("Manage your Instagram creators, track performance and organize your content workflow.")
        subtitle.setObjectName("PageSubtitle")
        subtitle.setWordWrap(True)
        heading_layout.addWidget(subtitle)

        self.controls = QWidget()
        self.controls_layout = QGridLayout(self.controls)
        self.controls_layout.setContentsMargins(0, 0, 0, 0)
        self.controls_layout.setHorizontalSpacing(9)
        self.controls_layout.setVerticalSpacing(9)
        self.add_button = QPushButton("  Add Creator")
        self.add_button.setObjectName("AddCreatorButton")
        self.add_button.setIcon(icon("user-plus", size=19))
        self.add_button.setFixedHeight(40)
        self.add_button.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.add_button.clicked.connect(self.open_add_dialog)
        self.quick_add_button = QPushButton("  Quick Add")
        self.quick_add_button.setObjectName("QuickAddButton")
        self.quick_add_button.setIcon(icon("clipboard", "#171717", 18))
        self.quick_add_button.setFixedHeight(40)
        self.quick_add_button.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.quick_add_button.setToolTip("Add one or more creator links copied to the clipboard")
        self.quick_add_button.clicked.connect(lambda: self.quick_add())

        self.view_switch = QFrame()
        self.view_switch.setObjectName("ViewSwitch")
        switch_layout = QHBoxLayout(self.view_switch)
        switch_layout.setContentsMargins(3, 3, 3, 3)
        switch_layout.setSpacing(2)
        view_group = QButtonGroup(self)
        view_group.setExclusive(True)
        self.grid_button = self._view_button("grid", "Grid view", True)
        self.list_button = self._view_button("list", "List view", False)
        view_group.addButton(self.grid_button)
        view_group.addButton(self.list_button)
        switch_layout.addWidget(self.grid_button)
        switch_layout.addWidget(self.list_button)
        self.grid_button.clicked.connect(lambda: self.set_view_mode("grid"))
        self.list_button.clicked.connect(lambda: self.set_view_mode("list"))

        self.search = QLineEdit()
        self.search.setObjectName("CreatorSearch")
        self.search.setPlaceholderText("Search creators...")
        self.search.setClearButtonEnabled(True)
        self.search.setFixedHeight(38)
        self.search.setMinimumWidth(190)
        self.search.setMaximumWidth(260)
        search_icon = IconLabel("search", 18, "#77776F", self.search)
        search_icon.move(12, 10)
        self.search.textChanged.connect(self.set_search)

        self.filter_button = QToolButton()
        self.filter_button.setObjectName("FilterButton")
        self.filter_button.setText("  Filter")
        self.filter_button.setIcon(icon("filter", size=18))
        self.filter_button.setFixedHeight(38)
        self.filter_button.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.filter_button.clicked.connect(lambda: self.filterRequested.emit())
        self.outer_layout.addLayout(self.top_layout)

    def _view_button(self, name: str, tooltip: str, checked: bool) -> QToolButton:
        button = QToolButton()
        button.setObjectName("ViewToggle")
        button.setIcon(icon(name, size=19))
        button.setToolTip(tooltip)
        button.setCheckable(True)
        button.setChecked(checked)
        button.setFixedSize(34, 32)
        button.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        return button

    def _build_active_filters(self) -> None:
        # v1.39.1: the niche / Favorites category strip is gone (owner's mockup); niche and Favorites filtering
        # live in the Filter Creators funnel panel. Only the active-filter chips row stays (hidden when empty).
        self.advanced_chip_scroll = QScrollArea()
        self.advanced_chip_scroll.setObjectName("ActiveFilterScroll")
        self.advanced_chip_scroll.setWidgetResizable(True)
        self.advanced_chip_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.advanced_chip_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.advanced_chip_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.advanced_chip_scroll.setFixedHeight(38)
        active_chips = QWidget()
        self.advanced_chips_layout = QHBoxLayout(active_chips)
        self.advanced_chips_layout.setContentsMargins(0, 0, 0, 0)
        self.advanced_chips_layout.setSpacing(8)
        self.advanced_chip_scroll.setWidget(active_chips)
        self.advanced_chip_scroll.setVisible(False)
        self.outer_layout.addWidget(self.advanced_chip_scroll)

        self.quick_progress_row = QWidget()
        self.quick_progress_row.setObjectName("QuickAddProgressRow")
        progress_layout = QHBoxLayout(self.quick_progress_row)
        progress_layout.setContentsMargins(0, 0, 0, 0)
        progress_layout.setSpacing(14)
        self.quick_progress = QProgressBar()
        self.quick_progress.setObjectName("QuickAddProgress")
        self.quick_progress.setTextVisible(False)
        self.quick_progress.setRange(0, 1000)
        self.quick_progress.setFixedHeight(6)
        progress_layout.addWidget(self.quick_progress, stretch=1)
        self.quick_status = QLabel()
        self.quick_status.setObjectName("QuickAddStatus")
        progress_layout.addWidget(self.quick_status)
        self.quick_progress_row.setVisible(False)
        self.outer_layout.addWidget(self.quick_progress_row)

        self.quick_notice = QFrame()
        self.quick_notice.setObjectName("QuickAddNotice")
        notice_layout = QHBoxLayout(self.quick_notice)
        notice_layout.setContentsMargins(12, 7, 6, 7)
        notice_layout.setSpacing(8)
        self.quick_notice_text = QLabel()
        self.quick_notice_text.setObjectName("QuickAddNoticeText")
        self.quick_notice_text.setWordWrap(True)
        notice_layout.addWidget(self.quick_notice_text, stretch=1)
        self.quick_retry_button = QPushButton("  Retry Failed")
        self.quick_retry_button.setObjectName("QuickAddRetryButton")
        self.quick_retry_button.setIcon(icon("refresh", "#171717", 14))
        self.quick_retry_button.setFixedHeight(28)
        self.quick_retry_button.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.quick_retry_button.setToolTip("Retry the failed links (the same queue rows) — rate-limited ones after their cooldown")
        self.quick_retry_button.clicked.connect(lambda: self.quick_retry_failed())
        self.quick_retry_button.setVisible(False)
        notice_layout.addWidget(self.quick_retry_button, alignment=Qt.AlignmentFlag.AlignVCenter)
        self._retry_tick = QTimer(self)
        self._retry_tick.setInterval(1000)
        self._retry_tick.timeout.connect(self._refresh_retry_button)
        dismiss = QToolButton()
        dismiss.setObjectName("QuickAddNoticeClose")
        dismiss.setText("×")
        dismiss.setToolTip("Dismiss")
        dismiss.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        dismiss.clicked.connect(lambda: self.quick_notice.setVisible(False))
        notice_layout.addWidget(dismiss, alignment=Qt.AlignmentFlag.AlignTop)
        self.quick_notice.setVisible(False)
        self.outer_layout.addWidget(self.quick_notice)

        # v1.20.0: "N selected" (left, live) + Link to Asset result, "Showing X of Y creators" (right)
        self.result_row = QWidget()
        self.result_row.setObjectName("CreatorResultRow")
        result_layout = QHBoxLayout(self.result_row)
        result_layout.setContentsMargins(0, 0, 0, 0)
        result_layout.setSpacing(12)
        self.selected_count = QLabel()
        self.selected_count.setObjectName("CreatorSelectedCount")
        self.selected_count.setVisible(False)
        result_layout.addWidget(self.selected_count)
        self.link_notice = QLabel()
        self.link_notice.setObjectName("CreatorLinkNotice")
        self.link_notice.setVisible(False)
        result_layout.addWidget(self.link_notice)
        result_layout.addStretch(1)
        self.result_count = QLabel()
        self.result_count.setObjectName("CreatorResultCount")
        self.result_count.setAlignment(Qt.AlignmentFlag.AlignRight)
        result_layout.addWidget(self.result_count)
        self.result_count.setVisible(False)  # v1.23.0: the live counter lives in the pagination bar now
        self.outer_layout.addWidget(self.result_row)
        self._link_notice_timer = QTimer(self)
        self._link_notice_timer.setSingleShot(True)
        self._link_notice_timer.timeout.connect(lambda: (self.link_notice.setVisible(False), self._sync_result_row()))
        self.result_row.setVisible(False)

    def _build_body(self) -> None:
        self.body_layout = QGridLayout()
        self.body_layout.setContentsMargins(0, 0, 0, 0)
        self.body_layout.setHorizontalSpacing(14)
        self.body_layout.setVerticalSpacing(14)
        ui_scale.set_no_scale(self.body_layout)  # v1.30.0: gaps set in _apply_layout with ui_scale.px()

        self.gallery_scroll = QScrollArea()
        self.gallery_scroll.setObjectName("CreatorGalleryScroll")
        self.gallery_scroll.setWidgetResizable(True)
        self.gallery_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.gallery_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.gallery_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.gallery_scroll.setMinimumSize(0, 0)
        self.gallery_container = GalleryContainer()
        self.gallery_container.setMinimumWidth(0)
        self.gallery_layout = QGridLayout(self.gallery_container)
        self.gallery_layout.setContentsMargins(0, 0, 0, 0)
        self.gallery_layout.setHorizontalSpacing(ui_scale.DESIGN_TOKENS["space"])  # v1.30.0: 1rem gaps
        self.gallery_layout.setVerticalSpacing(ui_scale.DESIGN_TOKENS["space"])
        self.gallery_scroll.setWidget(self.gallery_container)
        # v1.23.0: gallery panel = cards grid + pagination bar centred directly under it (details panel excluded)
        self.gallery_panel = QWidget()
        self.gallery_panel.setObjectName("CreatorGalleryPanel")
        panel_layout = QVBoxLayout(self.gallery_panel)
        panel_layout.setContentsMargins(0, 0, 0, 0)
        panel_layout.setSpacing(8)
        panel_layout.addWidget(self.gallery_scroll, stretch=1)
        self.pagination = PaginationBar("creators", size=self.page_size)
        self.pagination.pageRequested.connect(self.go_to_page)
        self.pagination.pageSizeChanged.connect(self.set_page_size)
        panel_layout.addWidget(self.pagination, alignment=Qt.AlignmentFlag.AlignHCenter)
        # v1.38.0: the centre area switches between the Grid / List gallery and the in-app profile browser
        # (Open Creator Page); header and Creator Details stay as they are.
        self.center_stack = QStackedWidget()
        self.center_stack.setObjectName("CreatorCenterStack")
        self.center_stack.setMinimumSize(0, 0)
        self.center_stack.addWidget(self.gallery_panel)
        self.profile_browser = ProfileBrowserPanel()
        self.profile_browser.backRequested.connect(self.close_creator_page)
        self.profile_browser.marks.changed.connect(self.refresh_new_videos_card)   # v1.55.0 NEW videos found
        self.profile_browser.marks.downloadRequested.connect(self.download_from_page)
        self.profile_browser.marks.fileDragged.connect(self.file_dragged_from_page)          # v1.58.0
        self.profile_browser.marks.markOnlyRequested.connect(self.mark_only_from_page)        # v1.59.2
        self.profile_browser.marks.musicActionRequested.connect(self.music_from_page)          # v1.65.7
        self.profile_browser.marks.notNewRequested.connect(self.not_new_from_page)            # v1.65.7
        feed = self.profile_browser.feed_view                                                   # v1.61.0 CMP list
        feed.openRequested.connect(self.profile_browser.open_from_feed)
        feed.downloadRequested.connect(lambda url: (self.download_from_page(url),
                                                    self.profile_browser.feed_view.set_status("Download queued")))
        feed.markRequested.connect(self._feed_mark_uploaded)
        # v1.64.0 Quick Creator Analytics card: "+ Add & Link Creator" saves the creator and links the chosen assets
        self.profile_browser.analytics.addRequested.connect(self.add_and_link_from_page)
        self.profile_browser.analytics.can_add = True
        self.profile_browser.analytics.in_cmp_check = (
            lambda platform, username: self.store.find_duplicate(PLATFORM_LABELS.get(platform, platform),
                                                                 f"@{username}") is not None)
        self.quickSaved.connect(self._quick_saved)
        self._downloading_new: set[str] = set()
        self.center_stack.addWidget(self.profile_browser)
        self._browser_state: CreatorsViewState | None = None
        self._restoring_view = False
        self.gallery_container.bandChanged.connect(self._on_band)
        self.gallery_container.bandFinished.connect(lambda: setattr(self, "_band_base", set(self.checked_usernames)))
        self.gallery_container.emptyClicked.connect(self.unselect_all)
        self.gallery_container.contextRequested.connect(lambda pos: self.open_selection_menu(None, pos))
        escape = QShortcut(QKeySequence(Qt.Key.Key_Escape), self.gallery_scroll)
        escape.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        escape.activated.connect(self.unselect_all)

        self.empty_widget = QWidget()
        self.empty_widget.setMinimumHeight(250)
        empty_layout = QVBoxLayout(self.empty_widget)
        empty_layout.addStretch()
        empty_title = QLabel("No creators found")
        empty_title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        empty_title.setStyleSheet("font-size:18px;font-weight:700;")
        empty_layout.addWidget(empty_title)
        empty_text = QLabel("Try another search or clear the current filters.")
        empty_text.setAlignment(Qt.AlignmentFlag.AlignCenter)
        empty_text.setStyleSheet("font-size:12px;color:#77776F;")
        empty_layout.addWidget(empty_text)
        clear = QPushButton("Clear Filters")
        clear.setObjectName("SecondaryButton")
        clear.clicked.connect(self.clear_filters)
        empty_layout.addWidget(clear, alignment=Qt.AlignmentFlag.AlignCenter)
        # v1.46.2 real data only: an empty database says so (no filter hint, no Clear Filters button)
        self.empty_title, self.empty_text, self.empty_clear = empty_title, empty_text, clear
        empty_layout.addStretch()

        self.details_scroll = QScrollArea()
        self.details_scroll.setObjectName("CreatorDetailsScroll")
        self.details_scroll.setWidgetResizable(True)
        self.details_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.details_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.details_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.details_scroll.setMinimumSize(0, 0)
        ui_scale.set_no_scale(self.details_scroll)  # v1.30.0: width set in _apply_layout (min/max, ui_scale.px)
        self.details = CreatorDetailsPanel()
        self.details.setMinimumWidth(0)
        self.details_scroll.setWidget(self.details)
        self.details_scroll.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignHCenter)
        self.details.editRequested.connect(self.open_edit_dialog)
        self.details.pauseRequested.connect(self.pause_creator)
        self.details.deleteRequested.connect(self.delete_creator)
        self.details.openRequested.connect(self.open_creator_page)
        self.details.backRequested.connect(self.clear_selection)
        self.details.viewVideosRequested.connect(lambda username: self.navigateRequested.emit("videos"))
        self.details.downloadNewRequested.connect(self.download_new)
        self.details.showNewRequested.connect(self.show_new)          # v1.60.4
        self.details.clearNewRequested.connect(self.clear_new)        # v1.60.4
        self.outer_layout.addLayout(self.body_layout, stretch=1)

    def _load_creators(self) -> None:
        """Real creators come from SQLite. v1.46.2: demo records only with CMP_DEMO_DATA=1 and an empty database;
        otherwise an empty database shows an empty Creators page."""
        real = self.store.list_creators()
        demo = [] if real else demo_creator_records()
        self.using_demo = bool(demo)
        if real:
            self.creators = real
            for creator in real:
                self.video_library.setdefault(creator.username, [])
        else:
            self.creators = [replace(creator) for creator in demo]

    def reload_creators(self, select: str | None = None) -> None:
        self._load_creators()
        usernames = [creator.username for creator in self.creators]
        if select in usernames:
            self.selected_username = select
        elif self.selected_username not in usernames:
            self.selected_username = usernames[0] if usernames else None
        self.refresh_all()

    def duplicate_message(self, platform: str, username: str, exclude_id: int | None = None, exclude_username: str | None = None) -> str | None:
        key = normalize_username(username)
        if not key:
            return None
        existing = self.store.find_duplicate(platform, username, exclude_id)
        if existing is None:
            existing = next(
                (
                    creator
                    for creator in self.creators
                    if creator.id is None
                    and creator.platform == platform
                    and normalize_username(creator.username) == key
                    and creator.username != exclude_username
                ),
                None,
            )
        if existing is None:
            return None
        return f"{display_username(username)} already exists on {platform} ({existing.followers or '—'} followers). Open it from the list instead of adding it again."

    def _creator(self, username: str) -> Creator | None:
        return next((creator for creator in self.creators if creator.username == username), None)

    def _filtered_creators(self) -> list[Creator]:
        query = self.search_text.lower()
        filters = self.advanced_filters
        return [
            creator
            for creator in self.creators
            if (not filters.statuses or creator.status in filters.statuses)
            and matches_main_niche(creator, filters.main_niche)   # v1.29: DB taxonomy mapping
            and creator_has_sub_niche(creator, filters.sub_niches)
            and (not filters.audio_types or any(value in creator.audio_types for value in filters.audio_types))
            and (filters.country == "All" or creator.country == filters.country)
            and (filters.platform == "All" or creator.platform == filters.platform)
            and (not filters.favorites_only or creator.favorite)
            and (
                not query
                or query in creator.username.lower()
                or query in creator.niche.lower()
                or query in creator.country.lower()
                or any(query in value.lower() for value in creator.sub_niches)
            )
        ]

    def refresh_counts(self) -> None:
        visible = self._filtered_creators()
        _page, start, end, _pages = page_bounds(len(visible), self.current_page, self.page_size)
        self.result_count.setText(showing_text(len(visible), start, end))

    def _ordered_creators(self) -> list[Creator]:
        """Filtered creators in grid order (Quick Add's fresh creators first) - all pages."""
        visible = self._filtered_creators()
        if self._fresh_ids:
            rank = {creator_id: index for index, creator_id in enumerate(self._fresh_ids)}
            visible = sorted(visible, key=lambda creator: rank.get(creator.id, len(rank)))
        return visible

    def page_creators(self) -> list[Creator]:
        """Creators on the current page (v1.23.0)."""
        visible = self._ordered_creators()
        self.current_page, start, end, _pages = page_bounds(len(visible), self.current_page, self.page_size)
        return visible[start:end]

    def total_pages(self) -> int:
        return page_bounds(len(self._filtered_creators()), 1, self.page_size)[3]

    def refresh_gallery(self) -> None:
        ordered = self._ordered_creators()
        self.current_page, start, end, _pages = page_bounds(len(ordered), self.current_page, self.page_size)
        visible = ordered[start:end]
        visible_usernames = {creator.username for creator in visible}
        if self.selected_username not in visible_usernames:
            self.selected_username = visible[0].username if visible and not self.details_scroll.isHidden() else None
        for card in self.cards:
            self.gallery_layout.removeWidget(card)
            card.hide()  # v1.23.0: no stale cards of the previous page while deleteLater is pending
            card.deleteLater()
        self.cards = []
        # never keep creators the filters hide (v1.23.0: creators on other pages of the same results stay selected)
        self.checked_usernames &= {creator.username for creator in ordered}
        self._band_base = set(self.checked_usernames)
        self.pagination.set_state(len(ordered), self.current_page, self.page_size)
        for creator in visible:
            card = CreatorCard(creator, self.view_mode == "list")
            card.selected.connect(self.select_creator)
            card.favoriteClicked.connect(self.toggle_favorite)
            card.toggleRequested.connect(self.toggle_checked)
            card.contextRequested.connect(self.open_selection_menu)
            card.set_selected(creator.username == self.selected_username)
            card.set_checked(creator.username in self.checked_usernames)
            self.cards.append(card)
        self._refresh_selected_count()
        self._arrange_gallery()
        self.gallery_scroll.verticalScrollBar().setValue(0)
        self.refresh_details()

    def _gallery_items(self) -> list[QWidget]:
        pending = [self.pending_cards[row_id] for row_id in self._batch["ids"] if row_id in self.pending_cards]
        if self.current_page != 1:  # v1.23.0: Quick Add skeleton cards show on page 1 only
            pending = []
        return [*pending, *self.cards]

    def _update_empty_state(self) -> None:
        """v1.46.2: 'No creators yet' when nothing is saved, 'No creators found' when search / filters hide them."""
        if not hasattr(self, "empty_title"):
            return
        none_saved = not self.creators and not self.pending_cards
        self.empty_title.setText("No creators yet" if none_saved else "No creators found")
        self.empty_text.setText("Add your first creator with + Add Creator, Quick Add or Excel Sync."
                                if none_saved else "Try another search or clear the current filters.")
        self.empty_clear.setVisible(not none_saved)

    def _arrange_gallery(self) -> None:
        items = self._gallery_items()
        for card in self.pending_cards.values():
            if card not in items:
                self.gallery_layout.removeWidget(card)
                card.hide()
        for card in items:
            self.gallery_layout.removeWidget(card)
        self.gallery_layout.removeWidget(self.empty_widget)
        columns = 1 if self.view_mode == "list" else self._gallery_columns
        if items:
            self.empty_widget.setVisible(False)
            for index, card in enumerate(items):
                self.gallery_layout.addWidget(card, *divmod(index, columns))
                card.setVisible(True)
        else:
            self._update_empty_state()
            self.gallery_layout.addWidget(self.empty_widget, 0, 0, 1, columns)
            self.empty_widget.setVisible(True)
        for column in range(max(6, self.MAX_GALLERY_COLUMNS)):
            self.gallery_layout.setColumnStretch(column, 1 if column < columns else 0)
        for row in range(self.gallery_layout.rowCount() + 1):
            self.gallery_layout.setRowStretch(row, 0)
        occupied_rows = (len(items) + columns - 1) // columns if items else 1
        self.gallery_layout.setRowStretch(occupied_rows, 1)
        self.gallery_layout.invalidate()
        self.gallery_container.updateGeometry()

    def refresh_details(self) -> None:
        creator = self._creator(self.selected_username) if self.selected_username else None
        if creator is None:
            self.details.set_creator(None)
            return
        library = self.creator_library_videos(creator) if creator.id is not None else None
        if library:
            # v1.35.0: a saved creator's Recent Videos = its real fetched videos (Video Manager library), newest first
            self.details.set_creator(creator, [self._recent_video(record) for record in library], len(library))
        else:
            self.details.set_creator(creator, self.video_library.get(creator.username, []))
        self.refresh_new_videos_card()

    # ----- v1.55.0 video status marks: Creator Details "N new videos since last check" + Download new
    def marks_target(self, creator) -> tuple[str, str, str]:
        """(marks creator key, profile URL, platform key) of a creator; ("", "", "") without a valid profile."""
        target = resolve_creator(creator)
        if not target.ok or not target.platform:
            return "", "", ""
        return marks_creator_key(target.platform, creator.username), target.url, target.platform

    def pending_new_videos(self, creator) -> list[dict]:
        """The creator's NEW videos (seen on its page after the baseline visit) not downloaded / uploaded yet."""
        key = self.marks_target(creator)[0]
        if not key:
            return []
        try:
            new = marks_store().new_videos(key)
            if not new:
                return []
            return vm.pending_new(new, vm.library_index(self.library_store().list_videos()))
        except Exception:  # noqa: BLE001 - the Details panel must never break on a bad DB
            return []

    def refresh_new_videos_card(self) -> None:
        creator = self._creator(self.selected_username) if self.selected_username else None
        if creator is None:
            return
        pending = self.pending_new_videos(creator)
        found = max((video.get("first_seen", "") for video in pending), default="")
        busy = creator.username in getattr(self, "_downloading_new", set()) and bool(pending)
        self.details.set_new_videos(len(pending), vm.new_card_text(len(pending), found), busy)

    def download_new(self, username: str) -> int:
        """"Download new": queue the creator's NEW videos in Video Manager (library rows + the normal download
        pipeline / Settings > Download). Returns how many URLs were handed over."""
        creator = self._creator(username)
        if creator is None:
            return 0
        pending = self.pending_new_videos(creator)
        urls = [video["url"] for video in pending if video.get("url")]
        if not urls:
            self.refresh_new_videos_card()
            return 0
        platform = self.marks_target(creator)[2]
        self._downloading_new.add(creator.username)
        self.downloadUrlsRequested.emit(creator.username, PLATFORM_LABELS.get(platform, platform.title()), urls, "",
                                        False)
        self.refresh_new_videos_card()
        return len(urls)

    def show_new(self, username: str) -> bool:
        """v1.60.4 (owner): "Show new" - the creator's page opens (if it is not open) and scrolls to its NEW videos,
        which flash, so the owner can see they really are new."""
        creator = self._creator(username)
        if creator is None:
            return False
        script = "window.__cmpMarks && window.__cmpMarks.jumpNew(0);"
        if self.profile_browser_open and self.profile_browser.username == creator.username:
            try:
                self.profile_browser.view.runJavaScript(script, lambda _r: None)
            except (RuntimeError, TypeError, AttributeError):
                return False
            return True
        self.open_creator_page(creator.username)
        QTimer.singleShot(4000, lambda: self._run_page_js(script))     # the page and its marks need a moment
        return True

    def _run_page_js(self, script: str) -> None:
        try:
            if self.profile_browser_open:
                self.profile_browser.view.runJavaScript(script, lambda _r: None)
        except (RuntimeError, TypeError, AttributeError):
            pass

    def clear_new(self, username: str) -> int:
        """v1.60.4 "Not new? Clear": the creator's NEW videos become already seen (wrong NEW tags go away)."""
        creator = self._creator(username)
        key = self.marks_target(creator)[0] if creator is not None else ""
        if not key:
            return 0
        try:
            cleared = marks_store().clear_new(key)
        except Exception:  # noqa: BLE001
            cleared = 0
        marks = self.profile_browser.marks
        if marks.creator_key == key:
            marks.new_keys.clear()
            marks.sent = {}                       # re-send every mark without NEW
        self.refresh_new_videos_card()
        return cleared

    def download_from_page(self, url: str, resolution: str = "", again: bool = False) -> bool:
        """Hover download button / "Download again" on a card of the open creator page (v1.55.0)."""
        creator = self._creator(self.profile_browser.username) if self.profile_browser.username else None
        if creator is None or not url:
            return False
        platform = self.marks_target(creator)[2]
        self.downloadUrlsRequested.emit(creator.username, PLATFORM_LABELS.get(platform, platform.title()), [url],
                                        resolution or "", bool(again))
        return True

    def _feed_mark_uploaded(self, url: str, key: str) -> None:
        """v1.61.0 CMP list tile > Mark uploaded (same as the page's hover control); the list re-draws."""
        if self.mark_only_from_page(url, key, True):
            self.profile_browser.feed_view.set_status("Marked Uploaded")
            QTimer.singleShot(400, self.profile_browser.feed.show)

    # ----- v1.64.0 Quick Creator Analytics: + Add & Link Creator
    def add_and_link_from_page(self, summary: dict, asset_ids) -> None:
        """Save the creator from the analytics card (new or update) and link the chosen assets - off the UI thread
        (the profile picture is downloaded); ``quickSaved`` brings the result back."""
        import threading

        summary = dict(summary or {})
        asset_ids = [int(a) for a in asset_ids or []]
        threading.Thread(target=self._quick_save_worker, args=(summary, asset_ids), daemon=True).start()

    def _quick_save_worker(self, summary: dict, asset_ids: list[int]) -> None:
        platform = summary.get("platform") or "instagram"
        username = (summary.get("username") or "").lstrip("@")
        try:
            message = save_quick_creator(summary, asset_ids, self.library_store())
            self.quickSaved.emit(platform, username, True, message)
        except Exception as error:  # noqa: BLE001
            self.quickSaved.emit(platform, username, False, f"Could not save: {error}")

    def _quick_saved(self, platform: str, username: str, ok: bool, message: str) -> None:
        self.profile_browser.analytics.saved(platform, username, ok, message)
        if ok:
            self.reload_creators(select=f"@{username}")
            try:
                self.refresh_all()
            except Exception:  # noqa: BLE001
                pass

    def mark_only_from_page(self, url: str, key: str, on: bool) -> bool:
        """v1.59.2 (owner): "Mark uploaded" on a video CMP has not downloaded (uploaded before CMP) - or its undo."""
        creator = self._creator(self.profile_browser.username) if self.profile_browser.username else None
        if creator is None or not url:
            return False
        platform = self.marks_target(creator)[2]
        self.markOnlyRequested.emit(creator.username, PLATFORM_LABELS.get(platform, platform.title()), url, bool(on))
        self.profile_browser.marks.invalidate_library()
        self.profile_browser.marks.note("Marked Uploaded" if on else "Uploaded mark removed")
        self.refresh_details()
        return True

    def music_from_page(self, url: str, key: str, act: str) -> bool:
        """v1.65.7 reel menu (mock_creator_menu.png): Swap music / Download + swap music / Cancel / Review / Restore /
        Play / Open in Video Manager - Video Manager does the work (same queue, same files)."""
        creator = self._creator(self.profile_browser.username) if self.profile_browser.username else None
        if creator is None or not url:
            return False
        platform = self.marks_target(creator)[2]
        self.musicFromPageRequested.emit(creator.username, PLATFORM_LABELS.get(platform, platform.title()), url, key,
                                         act)
        self.profile_browser.marks.invalidate_library()
        return True

    def not_new_from_page(self, key: str) -> int:
        """v1.65.7 reel menu "Mark as not new": only that video's NEW tag goes away."""
        creator_key = self.profile_browser.marks.creator_key
        try:
            cleared = marks_store().clear_new(creator_key, [key]) if creator_key else 0
        except Exception:  # noqa: BLE001
            cleared = 0
        self.profile_browser.marks.note("Not new any more")
        self.refresh_new_videos_card()
        return cleared

    @staticmethod
    def ask_assets(parent, file_name, thumb, assets, dragged, caption_copied):
        from app.widgets.drag_confirm import ask_asset_uploads

        return ask_asset_uploads(parent, file_name, thumb, assets, dragged, caption_copied)

    def file_dragged_from_page(self, key: str, accepted: bool) -> bool:
        """v1.58.0 (owner): a downloaded video dragged out of the creator page and dropped somewhere is marked
        Uploaded, like Video Manager's drag - Settings > Creator Browser "Mark as Uploaded when dragged out" (default
        on); "Ask before marking" (default off) asks first. True = the Uploaded mark was requested."""
        from app.services import browser_settings

        if not accepted or not key or not browser_settings.value("drag_uploaded"):
            return False
        creator = self._creator(self.selected_username) if self.selected_username else None
        names = linked_asset_names(creator.username) if creator is not None else []
        if len(names) >= 2:                        # v1.60.0 (owner, mock_h1 B): which assets did you upload it to?
            drag = getattr(self.profile_browser.marks, "last_drag", None) or {}
            if drag.get("key") != key:
                drag = {}
            chosen = self.ask_assets(self, drag.get("path", ""), drag.get("thumb"), [(n, True) for n in names],
                                     True, bool(drag.get("caption")))
            if chosen is None:
                return False
            self.markAssetsUploadedRequested.emit(key, list(chosen))
            self.profile_browser.marks.invalidate_library()
            self.refresh_details()
            return True
        if browser_settings.value("drag_ask"):
            # v1.59.1 (owner): CMP-styled dialog (thumbnail, file name, "Caption copied", Don't ask again)
            drag = getattr(self.profile_browser.marks, "last_drag", None) or {}
            if drag.get("key") != key:
                drag = {}
            accepted, dont_ask = self.ask_mark_uploaded(self, drag.get("path", ""), drag.get("thumb"),
                                                        bool(drag.get("caption")))
            if dont_ask:
                browser_settings.set_value("drag_ask", False)
            if not accepted:
                return False
        self.markUploadedRequested.emit(key)
        self.profile_browser.marks.invalidate_library()      # the page shows Uploaded at the next poll
        self.refresh_details()
        return True

    def library_changed(self, active_jobs: int = 0) -> None:
        """A download started / finished (or the library changed): re-read marks + the NEW card."""
        if not active_jobs:
            self._downloading_new.clear()
        self.profile_browser.marks.invalidate_library()
        self.refresh_details()                    # Recent Videos rows + the NEW card follow the library

    def creator_library_videos(self, creator: Creator) -> list:
        """The creator's videos saved in the Video Manager library (handle match, case / @ insensitive), newest
        first. A missing / broken library gives []."""
        try:
            records = self.library_store().list_videos()
        except Exception:  # noqa: BLE001 - the Details panel must never break on a bad library DB
            return []
        key = normalize_username(creator.username)
        mine = [record for record in records if normalize_username(record.creator_username or "") == key]
        return sorted(mine, key=lambda record: (record.created_at or "", record.id or 0), reverse=True)

    def _recent_video(self, record) -> dict:
        from app.services.video_import import format_count

        creator = self._creator(self.selected_username) if self.selected_username else None
        return {
            "caption": record.title or record.url or "Untitled video",
            "views": format_count(record.views) or "0",
            "likes": format_count(record.likes) or "0",
            "status": record.download_status or "Pending",
            "thumbnail": (creator.avatar if creator else 0) + (record.id or 0),
            "thumbnail_path": record.thumbnail_path or "",
            # v1.60.0 (owner): the real video thumbnail + its platform icon in Creator Details > Recent Videos
            "url": record.url or "",
            "local_path": record.local_path or "",
            "thumbnail_url": record.thumbnail_url or "",
            "platform": record.platform or "",
        }

    def refresh_all(self) -> None:
        self.refresh_counts()
        self.refresh_gallery()

    def select_creator(self, username: str) -> None:
        self.selected_username = username
        self.details_scroll.setVisible(True)
        for card in self.cards:
            card.set_selected(card.creator.username == username)
        self.refresh_details()
        self.details_scroll.verticalScrollBar().setValue(0)
        self._apply_layout(self.width())

    # ----- open a creator from elsewhere (v1.31.0: My Assets > Linked Creators avatar / @handle)
    def find_creator(self, handle: str) -> Creator | None:
        """The creator whose username matches `handle` (case / @ insensitive); reloads from the store once when it
        is not in the current list (e.g. added on another page)."""
        from app.services.creator_links import handle_key

        key = handle_key(handle)
        if not key:
            return None
        found = next((c for c in self.creators if handle_key(c.username) == key), None)
        if found is None:
            self._load_creators()
            found = next((c for c in self.creators if handle_key(c.username) == key), None)
        return found

    def show_creator(self, handle: str) -> bool:
        """Select the creator and open its details panel: filters that hide it are cleared, the grid pages to the
        page that holds it (v1.23.0 pagination) and scrolls its card into view. Returns False when it is unknown."""
        from app.services.creator_links import handle_key

        creator = self.find_creator(handle)
        if creator is None:
            return False
        key = handle_key(creator.username)
        ordered = self._ordered_creators()
        if not any(handle_key(c.username) == key for c in ordered):
            self.clear_filters()
            ordered = self._ordered_creators()
        index = next((i for i, c in enumerate(ordered) if handle_key(c.username) == key), 0)
        self.current_page = index // max(1, self.page_size) + 1
        self.selected_username = creator.username
        self.details_scroll.setVisible(True)
        self.refresh_all()
        self.select_creator(creator.username)
        card = next((c for c in self.cards if c.creator.username == creator.username), None)
        if card is not None:
            QTimer.singleShot(0, lambda: self._scroll_to_card(card))
        return True

    def show_creator_page(self, handle: str) -> bool:
        """v1.46.1 My Assets > Linked Creators click: select the creator (filters cleared when they hide it, its grid
        page, card scrolled into view, Creator Details open) AND open its Creator Page in the centre area, exactly like
        Creator Details > Open Creator Page. Back to Creators returns to the gallery with this creator selected.
        The page opens on the next event-loop turn, after the card scroll, so the Back state keeps that scroll and the
        lazy WebView2 is created while Creators is on screen. Returns False when the handle is unknown."""
        if self.profile_browser_open:
            self.close_creator_page()     # another creator's page was open: back to the gallery first
        if not self.show_creator(handle):
            return False
        username = self.selected_username
        QTimer.singleShot(0, lambda: self._open_page_of_selected(username))
        return True

    def _open_page_of_selected(self, username: str | None) -> None:
        """Deferred half of `show_creator_page`; skipped when the selection changed in between."""
        if username and self.selected_username == username and self._creator(username) is not None:
            self.open_creator_page(username)

    def _scroll_to_card(self, card) -> None:
        try:
            if card in self.cards:
                self.gallery_scroll.ensureWidgetVisible(card, 0, 12)
        except RuntimeError:  # card deleted meanwhile
            pass

    def clear_selection(self) -> None:
        self.selected_username = None
        self.details_scroll.hide()
        for card in self.cards:
            card.set_selected(False)
        self.refresh_details()
        self._apply_layout(self.width())

    # ----- multi-select + Link to Asset (v1.20.0)
    def _refresh_selected_count(self) -> None:
        count = len(self.checked_usernames)
        self.selected_count.setText(f"{count} selected")
        self.selected_count.setVisible(count > 0)
        self._sync_result_row()

    def _sync_result_row(self) -> None:
        """The "N selected" / link-result row takes space only while it has something to say (v1.23.0)."""
        self.result_row.setVisible(not self.selected_count.isHidden() or not self.link_notice.isHidden())

    def _sync_checks(self) -> None:
        for card in self.cards:
            card.set_checked(card.creator.username in self.checked_usernames)
        self._refresh_selected_count()

    def selected_creators(self) -> list[Creator]:
        """Multi-selected creators in grid order (all pages of the current results)."""
        return [creator for creator in self._ordered_creators() if creator.username in self.checked_usernames]

    def set_checked_usernames(self, usernames) -> None:
        visible = {creator.username for creator in self._filtered_creators()}  # every page of the current results
        self.checked_usernames = set(usernames) & visible
        self._band_base = set(self.checked_usernames)
        self._sync_checks()

    def toggle_checked(self, username: str) -> None:
        """Ctrl+click on a card (or a click on its checkbox)."""
        self.set_checked_usernames(toggle_key(self.checked_usernames, username))

    def select_all(self) -> None:
        """Select every card the current search / filters show."""
        self.set_checked_usernames(creator.username for creator in self._filtered_creators())

    def unselect_all(self) -> None:
        if self.checked_usernames:
            self.set_checked_usernames(())

    def _on_band(self, rect: QRect, additive: bool) -> None:
        """Live drag box: cards it touches highlight while dragging; the result stays selected on release."""
        hits = band_hits(((card.creator.username, card.geometry()) for card in self.cards if card.isVisible()), rect)
        self.checked_usernames = band_selection(self._band_base, hits, additive)
        self._sync_checks()

    def link_targets(self, username: str | None) -> list[Creator]:
        """Right-click target set: the whole selection when the card is selected (or on empty space), else that card."""
        order = [creator.username for creator in self._ordered_creators() if creator.username in self.checked_usernames]
        return [creator for name in context_targets(username, order) if (creator := self._creator(name)) is not None]

    def selection_menu(self, username: str | None = None) -> QMenu:
        """Right-click menu: Select, Unselect, Select All, Unselect All, divider, Link to Asset. Right-click never
        changes the selection by itself, so a group stays selected when one of its cards is right-clicked."""
        menu = QMenu(self)
        menu.setObjectName("AssetSelectionMenu")
        menu.target = username
        on_card = username is not None and self._creator(username) is not None
        checked = on_card and username in self.checked_usernames
        select = menu.addAction(icon("check-square", "#171717", 18), "Select",
                                lambda name=username: self.set_checked_usernames(self.checked_usernames | {name}))
        select.setEnabled(on_card and not checked)
        unselect = menu.addAction(icon("square", "#171717", 18), "Unselect",
                                  lambda name=username: self.set_checked_usernames(self.checked_usernames - {name}))
        unselect.setEnabled(bool(checked))
        select_all = menu.addAction(icon("check-square", "#171717", 18), "Select All", self.select_all)
        select_all.setEnabled(bool(self.cards))
        unselect_all = menu.addAction(icon("square", "#171717", 18), "Unselect All", self.unselect_all)
        unselect_all.setEnabled(bool(self.checked_usernames))
        menu.addSeparator()
        targets = self.link_targets(username if on_card else None)
        link = menu.addAction(icon("link", "#171717", 18), "Link to Asset",
                              lambda name=username if on_card else None: self.link_to_asset(name))
        link.setEnabled(bool(targets))
        menu.link_targets = [creator.username for creator in targets]
        return menu

    def open_selection_menu(self, username: str | None, global_pos: QPoint) -> None:
        menu = self.selection_menu(username)
        menu.exec(global_pos)
        menu.deleteLater()

    def library_store(self):
        if self.library is None:
            from app.storage.library_store import library_store

            self.library = library_store()
        return self.library

    def link_to_asset(self, username: str | None = None) -> int:
        """Link to Asset: pick one saved asset (My Assets), then link the target creators to it. Returns added count."""
        from app.widgets.link_creators import AssetPickerDialog

        creators = self.link_targets(username)
        if not creators:
            return 0
        try:
            records = self.library_store().list_assets()
        except Exception:
            records = []
        # v1.41.0: assets the creator(s) are already linked to are greyed out ("Already linked") and can't be picked
        dialog = AssetPickerDialog(records, len(creators), self, handles=[creator.username for creator in creators])
        self.last_asset_picker = dialog
        if dialog.exec() != QDialog.DialogCode.Accepted or dialog.chosen_id() is None:
            return 0
        return self.link_creators_to_asset(dialog.chosen_id(), creators)

    def link_creators_to_asset(self, asset_id: int, creators) -> int:
        """Persist links (duplicates skipped), tell My Assets, show a short result next to the selection count."""
        from app.services.creator_links import clean_handle, notify_changed

        handles = [clean_handle(creator.username) for creator in creators if clean_handle(creator.username)]
        store = self.library_store()
        added = store.link_creators(asset_id, handles)
        record = store.get_asset(asset_id)
        name = (record.name if record else "") or "asset"
        skipped = len(handles) - len(added)
        if added:
            notify_changed(asset_id, self)
            text = f"Linked {len(added)} creator{'s' if len(added) != 1 else ''} to {name}"
            if skipped:
                text += f" · {skipped} already linked"
        else:
            text = f"Already linked to {name}"
        self.link_notice.setText(text)
        self.link_notice.setVisible(True)
        self._sync_result_row()
        self._link_notice_timer.start(6000)
        return len(added)

    def set_search(self, text: str) -> None:
        self._leave_profile_browser()
        self.search_text = text.strip()
        self.current_page = 1
        self.refresh_all()

    # ----- pagination (v1.23.0)
    def go_to_page(self, page: int) -> None:
        page = max(1, min(page, self.total_pages()))
        if page == self.current_page:
            self.pagination.set_state(len(self._filtered_creators()), self.current_page, self.page_size)
            return
        self.current_page = page
        self.refresh_all()

    def next_page(self) -> None:
        self.go_to_page(self.current_page + 1)

    def previous_page(self) -> None:
        self.go_to_page(self.current_page - 1)

    def set_page_size(self, size: int) -> None:
        self.page_size = max(1, int(size))
        self.pagination.set_page_size(self.page_size, emit=False)
        self.current_page = 1
        self.refresh_all()

    def set_status_filter(self, status: str) -> None:
        filters = replace(
            self.advanced_filters,
            statuses=() if status == "All" else (status,),
        )
        self.apply_advanced_filters(filters)

    def apply_advanced_filters(self, state: AdvancedFilterState) -> None:
        self._leave_profile_browser()
        self.advanced_filters = state
        self.current_page = 1
        self.filter_button.setProperty("active", state.is_active())
        self.filter_button.style().unpolish(self.filter_button)
        self.filter_button.style().polish(self.filter_button)
        self._refresh_active_chips()
        self.refresh_all()

    def _refresh_active_chips(self) -> None:
        while self.advanced_chips_layout.count():
            item = self.advanced_chips_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        filters = self.advanced_filters
        entries: list[tuple[str, str, str]] = []
        entries.extend(("statuses", value, value) for value in filters.statuses)
        if filters.main_niche != "All":
            entries.append(("main_niche", filters.main_niche, filter_label("main_niche", filters.main_niche)))
        entries.extend(("sub_niches", value, filter_label("sub_niches", value)) for value in filters.sub_niches)
        entries.extend(
            ("audio_types", value, "Voice-over" if value == AUDIO_VOICE_OVER else value)
            for value in filters.audio_types
        )
        if filters.country != "All":
            entries.append(("country", filters.country, filters.country))
        if filters.platform != "All":
            entries.append(("platform", filters.platform, filters.platform))
        if filters.favorites_only:
            entries.append(("favorites_only", "true", "Favorites Only"))
        for group, value, label in entries:
            chip = QPushButton(f"{label.replace('&', '&&')}   ×")
            chip.setObjectName("ActiveFilterChip")
            chip.setToolTip(f"Remove filter: {label}")
            chip.setFixedHeight(28)
            chip.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
            chip.clicked.connect(lambda checked=False, key=group, item=value: self.remove_advanced_filter(key, item))
            self.advanced_chips_layout.addWidget(chip)
        if entries:
            clear = QPushButton("Clear All")
            clear.setObjectName("ClearAdvancedFilters")
            clear.setFixedHeight(28)
            clear.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
            clear.clicked.connect(self.clear_advanced_filters)
            self.advanced_chips_layout.addWidget(clear)
        self.advanced_chips_layout.addStretch()
        self.advanced_chip_scroll.setVisible(bool(entries))

    def remove_advanced_filter(self, group: str, value: str) -> None:
        filters = self.advanced_filters
        if group in ("statuses", "sub_niches", "audio_types"):
            updated = replace(filters, **{group: tuple(item for item in getattr(filters, group) if item != value)})
        elif group == "favorites_only":
            updated = replace(filters, favorites_only=False)
        elif group in ("main_niche", "country", "platform"):
            updated = replace(filters, **{group: "All"})
        else:
            return
        self.apply_advanced_filters(updated)

    def clear_advanced_filters(self) -> None:
        self.apply_advanced_filters(AdvancedFilterState())

    def clear_filters(self) -> None:
        self._leave_profile_browser()
        self.search.blockSignals(True)
        self.search.clear()
        self.search.blockSignals(False)
        self.search_text = ""
        self.advanced_filters = AdvancedFilterState()
        self.filter_button.setProperty("active", False)
        self.filter_button.style().unpolish(self.filter_button)
        self.filter_button.style().polish(self.filter_button)
        self._refresh_active_chips()
        self.current_page = 1
        self.refresh_all()

    def set_view_mode(self, mode: str) -> None:
        self._leave_profile_browser()
        if mode == self.view_mode:
            return
        self.view_mode = mode
        self.grid_button.setChecked(mode == "grid")
        self.list_button.setChecked(mode == "list")
        self._drop_pending_cards()  # rebuilt in the new mode
        self._sync_pending_cards(arrange=False)
        self.refresh_gallery()
        self._apply_layout(self.width())

    def _save_change(self, updated: Creator) -> None:
        if updated.id is not None:
            self.store.update(updated)
        self._replace_creator(updated)
        self.refresh_all()

    def toggle_favorite(self, username: str) -> None:
        creator = self._creator(username)
        if creator:
            self._save_change(replace(creator, favorite=not creator.favorite))

    def pause_creator(self, username: str) -> None:
        creator = self._creator(username)
        if creator:
            status = "Paused" if creator.status == "Active" else "Active"
            self._save_change(replace(creator, status=status))

    def delete_creator(self, username: str) -> None:
        creator = self._creator(username)
        if not creator:
            return
        text = (
            f"Permanently delete {username}? Its saved profile photo is removed too."
            if creator.id is not None
            else f"Remove {username} from this demo session?\n\nThis only removes the in-memory sample profile."
        )
        answer = QMessageBox.question(
            self,
            "Delete Creator",
            text,
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        if self.profile_browser_open and self.profile_browser.username == username:
            self.close_creator_page()
        if creator.id is not None:
            self.store.delete(creator.id)
            self.video_library.pop(username, None)
            self.reload_creators()
            return
        self.creators = [item for item in self.creators if item.username != username]
        self.video_library.pop(username, None)
        if self.selected_username == username:
            remaining = self._filtered_creators()
            self.selected_username = remaining[0].username if remaining else self.creators[0].username if self.creators else None
        self.refresh_all()

    def open_add_dialog(self) -> None:
        dialog = CreatorDialog(parent=self, duplicate_check=lambda platform, name: self.duplicate_message(platform, name))
        if dialog.bulk is not None:
            queue = dialog.bulk.queue
            if not getattr(self, "_bulk_connected", False):  # rows that finish after Close still refresh the list
                queue.creatorSaved.connect(self._bulk_creator_saved)
                self._bulk_connected = True
        result = dialog.exec()
        if result != QDialog.DialogCode.Accepted or dialog.mode == "auto":
            if dialog.bulk is not None:
                self.details_scroll.setVisible(True)
                self.reload_creators(select=self.selected_username)
                self._apply_layout(self.width())
            return
        values = dialog.values()
        if values["photo_path"]:
            values["photo_path"] = store_local_photo(values["photo_path"], values["platform"], values["username"])
        creator = Creator(**values, views="0", videos=0, pending=0, avatar=self.store.count() % 6, joined="")
        try:
            saved = self.store.add(creator, dialog.ai_analysis or None)
        except DuplicateCreatorError as error:
            QMessageBox.warning(self, "Creator Already Exists", str(error))
            return
        self.video_library[saved.username] = []
        self.details_scroll.setVisible(True)
        self.clear_filters()
        self.reload_creators(select=saved.username)
        self._apply_layout(self.width())

    def _bulk_creator_saved(self, _creator_id) -> None:
        if self.isVisible() and not any(isinstance(w, CreatorDialog) and w.isVisible() for w in QApplication.topLevelWidgets()):
            self.reload_creators(select=self.selected_username)

    # ------------------------------------------------------------------ v1.17.0 Quick Add
    @staticmethod
    def _new_batch() -> dict:
        # failed: [(label, reason, row_id)]; retry: failed queue rows Retry Failed may queue again
        return {"ids": [], "done": set(), "added": 0, "review": 0, "failed": [], "skipped": [], "retry": set()}

    def _queue(self) -> iq.ImportQueue:
        if self.quick_queue is None:
            self.quick_queue = self.queue_factory()
            self.quick_queue.rowChanged.connect(self._quick_row_changed)
            self.quick_queue.rowsReset.connect(self._quick_rows_reset)
        return self.quick_queue

    @property
    def quick_running(self) -> bool:
        batch = self._batch
        return len(batch["done"]) < len(batch["ids"])

    def _exists(self, platform: str, username: str) -> bool:
        return self.duplicate_message(platform, username) is not None

    def quick_add(self, text: str | None = None) -> dict:
        """Import the creator links on the clipboard through the shared import queue.

        Invalid and duplicate links are skipped with a short reason; every valid link gets a skeleton card at the
        start of the grid until its row finishes. Returns {"queued", "skipped"} (used by tests)."""
        if text is None:
            text = QApplication.clipboard().text() if QApplication.instance() else ""
        if not self.quick_running:
            self._batch = self._new_batch()
        self._quick_hide.stop()
        if not text.strip():
            self._show_quick_notice("Clipboard is empty — copy one or more creator links first.", "error")
            return {"queued": 0, "skipped": []}
        entries = clipboard_entries(text)
        if not entries:
            self._show_quick_notice("No creator links found in the clipboard.", "error")
            return {"queued": 0, "skipped": []}
        # v1.17.1: dedup BEFORE any queue row / skeleton / fetch: invalid and already-saved links are skipped here,
        # repeats in this paste and creators already in the import queue are skipped inside add_links().
        report = analyze_links("\n".join(entries), self._exists)
        skipped: list[tuple[str, str]] = []
        passing = []
        for entry in report.entries:
            if entry.link is None or entry.duplicate == "saved":
                skipped.append((entry.link.display_handle if entry.link else entry.raw, short_reason(entry)))
            else:
                passing.append(entry)
        queued_ids: list[int] = []
        if passing:
            queue = self._queue()
            queue.add_links(LinkReport(passing), keep_skipped=False)  # may clear a finished queue (ids restart)
            queued_ids = list(queue.last_added)
            for item in queue.last_skipped:
                skipped.append((item.link.display_handle if item.link else item.raw, item.reason))
                if item.kind == "failed" and item.row_id is not None:
                    self._batch["retry"].add(item.row_id)
        self._batch["skipped"].extend(skipped)
        self._batch["ids"].extend(queued_ids)
        if queued_ids:
            queue = self._queue()
            if queue.state != iq.RUNNING:
                queue.start()
            self._sync_pending_cards()
        self._refresh_quick_ui()
        return {"queued": len(queued_ids), "skipped": skipped}

    def _row_label(self, row) -> str:
        link = link_for_row_display(row)
        return link or row.raw or row.url

    def _quick_row_changed(self, row_id: int) -> None:
        batch = self._batch
        if row_id not in batch["ids"] or row_id in batch["done"]:
            return
        row = self.quick_queue.row(row_id) if self.quick_queue else None
        self._settle_row(row_id, row)

    def _quick_rows_reset(self) -> None:
        if self.quick_queue is None:
            return
        for row_id in list(self._batch["ids"]):
            if row_id not in self._batch["done"]:
                self._settle_row(row_id, self.quick_queue.row(row_id))

    def _settle_row(self, row_id: int, row) -> None:
        batch = self._batch
        if row is None:
            batch["done"].add(row_id)
            batch["failed"].append((f"row {row_id}", "Removed from the import queue", None))
        elif row.status == qs.QUEUED or row.status in qs.IN_FLIGHT:
            card = self.pending_cards.get(row_id)
            if card is not None:
                card.set_status(row.status)
            self._refresh_quick_ui()
            return
        else:
            batch["done"].add(row_id)
            label = self._row_label(row)
            if row.status in (qs.ADDED, qs.UPDATED):
                batch["added"] += 1
                if row.creator_id is not None:
                    self._fresh_ids.insert(0, row.creator_id)
            elif row.status == qs.READY:
                batch["review"] += 1
            elif row.status == qs.DUPLICATE:
                batch["skipped"].append((label, "Already in Creators"))
            elif row.status == qs.SKIPPED_MIN:
                batch["skipped"].append((label, "Below the minimum followers"))
            elif row.status == qs.CANCELLED:
                batch["failed"].append((label, "Stopped", None))
            else:
                reason = " ".join((row.error or "").split())
                if label and reason.lower().startswith(label.lower()):
                    reason = reason[len(label):].strip(" :-—")
                batch["failed"].append((label, _short(reason, 110) or "Fetch failed", row_id))
                batch["retry"].add(row_id)
        self._remove_pending_card(row_id)
        if row is not None and row.status in (qs.ADDED, qs.UPDATED):
            self.reload_creators(select=self.selected_username)
        else:
            self._arrange_gallery()
        self._refresh_quick_ui()

    def _sync_pending_cards(self, arrange: bool = True) -> None:
        queue = self.quick_queue
        for row_id in self._batch["ids"]:
            if row_id in self._batch["done"] or row_id in self.pending_cards:
                continue
            row = queue.row(row_id) if queue else None
            card = PendingCreatorCard(row_id, row.url if row else "", row.status if row else "queued",
                                      self.view_mode == "list")
            self.pending_cards[row_id] = card
        if arrange:
            self._arrange_gallery()
            self.gallery_scroll.verticalScrollBar().setValue(0)

    def _remove_pending_card(self, row_id: int) -> None:
        card = self.pending_cards.pop(row_id, None)
        if card is not None:
            self.gallery_layout.removeWidget(card)
            card.hide()
            card.deleteLater()

    def _drop_pending_cards(self) -> None:
        for row_id in list(self.pending_cards):
            self._remove_pending_card(row_id)

    def _refresh_quick_ui(self) -> None:
        batch = self._batch
        total = len(batch["ids"])
        done = len(batch["done"])
        if total and done < total:
            in_flight = sum(1 for card in self.pending_cards.values() if card.status in qs.IN_FLIGHT)
            self.quick_status.setText(f"Adding {min(done + 1, total)}/{total} from clipboard...")
            self.quick_progress.setValue(int(1000 * (done + 0.5 * in_flight) / total))
            self.quick_progress.setProperty("state", "running")
            self.quick_progress_row.setVisible(True)
            self.quick_add_button.setToolTip("Add more clipboard links to the current batch")
        elif total:
            text = f"Added {batch['added']} of {total} from clipboard"
            if batch["review"]:
                text += f" · {batch['review']} waiting for review"
            if batch["failed"]:
                text += f" · {len(batch['failed'])} failed"
            self.quick_status.setText(text)
            self.quick_progress.setValue(1000)
            self.quick_progress.setProperty("state", "failed" if batch["failed"] and not batch["added"] else "done")
            self.quick_progress_row.setVisible(True)
            self.quick_add_button.setToolTip("Add one or more creator links copied to the clipboard")
            if not batch.get("finished"):
                batch["finished"] = True
                self._quick_hide.start(self.QUICK_HIDE_MS)
                self.quickAddFinished.emit({key: (list(value) if isinstance(value, (set, list)) else value)
                                            for key, value in batch.items() if key != "finished"})
        else:
            self.quick_progress_row.setVisible(False)
        self.quick_progress.style().unpolish(self.quick_progress)
        self.quick_progress.style().polish(self.quick_progress)
        self._refresh_quick_notice()

    def _retry_rows(self) -> list:
        queue = self.quick_queue
        if queue is None:
            return []
        rows = [queue.row(row_id) for row_id in self._batch["retry"]]
        return [row for row in rows if row is not None and row.status == qs.FAILED]

    def _refresh_retry_button(self) -> None:
        rows = self._retry_rows()
        if not rows:
            self.quick_retry_button.setVisible(False)
            self._retry_tick.stop()
            return
        wait = min(iq.cooldown_left(row) for row in rows)
        self.quick_retry_button.setVisible(True)
        if wait > 0:
            self.quick_retry_button.setEnabled(False)
            self.quick_retry_button.setText(f"  Retry in {int(wait + 0.999)}s")
            if not self._retry_tick.isActive():
                self._retry_tick.start()
        else:
            self.quick_retry_button.setEnabled(True)
            self.quick_retry_button.setText(f"  Retry Failed ({len(rows)})")
            self._retry_tick.stop()

    def quick_retry_failed(self) -> int:
        """Retry Failed for this Quick Add batch: the SAME failed queue rows are queued again (no new rows) once a
        rate-limit cooldown has passed. Retried rows get their skeleton card back. Returns how many were queued."""
        rows = self._retry_rows()
        if not rows:
            return 0
        queue = self._queue()
        ids = {row.id for row in rows}
        if not self.quick_running:
            retry = self._batch["retry"]
            self._batch = self._new_batch()
            self._batch["retry"] = retry
        queue.retry_failed(row_ids=ids)
        retried = list(queue.last_retried)
        batch = self._batch
        batch["failed"] = [item for item in batch["failed"] if item[2] not in retried]
        batch["skipped"] = [item for item in batch["skipped"] if not item[1].startswith("Failed earlier")
                            or not any(self._row_label(queue.row(rid)) == item[0] for rid in retried)]
        for row_id in retried:
            batch["retry"].discard(row_id)
            batch["done"].discard(row_id)
            if row_id not in batch["ids"]:
                batch["ids"].append(row_id)
        if retried:
            self._quick_hide.stop()
            self._sync_pending_cards()
        self._refresh_quick_ui()
        return len(retried)

    def _refresh_quick_notice(self) -> None:
        self._refresh_retry_button()
        batch = self._batch
        parts = []
        failed = [(label, reason) for label, reason, _row in batch["failed"]]
        for title, items in (("Skipped", batch["skipped"]), ("Failed", failed)):
            if items:
                shown = ", ".join(f"{_short(label, 40)} ({reason})" for label, reason in items[:4])
                more = f" +{len(items) - 4} more" if len(items) > 4 else ""
                parts.append(f"{title} {len(items)}: {shown}{more}")
        if parts:
            full = "\n".join(f"{label} — {reason}" for label, reason in batch["skipped"] + failed)
            self._show_quick_notice("  •  ".join(parts), "error" if batch["failed"] or self._retry_rows() else "info", full)
        else:
            self.quick_notice.setVisible(False)

    def _show_quick_notice(self, text: str, kind: str = "info", tooltip: str = "") -> None:
        self.quick_notice.setProperty("kind", kind)
        self.quick_notice.style().unpolish(self.quick_notice)
        self.quick_notice.style().polish(self.quick_notice)
        self.quick_notice_text.setText(text)
        self.quick_notice_text.setToolTip(tooltip)
        self.quick_notice.setVisible(True)

    def _hide_quick_progress(self) -> None:
        if not self.quick_running:
            self.quick_progress_row.setVisible(False)

    def open_edit_dialog(self, username: str) -> None:
        creator = self._creator(username)
        if not creator:
            return
        dialog = CreatorDialog(
            creator,
            self,
            duplicate_check=lambda platform, name: self.duplicate_message(platform, name, creator.id, creator.username),
        )
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        values = dialog.values()
        if creator.id is None:  # demo record: in-memory only (as before)
            values = {key: value for key, value in values.items() if key in ("username", "niche", "sub_niches", "audio_types", "platform", "country", "followers", "status", "photo_path")}
            updated = replace(creator, **values)
            self._replace_creator(updated, username)
            if username != updated.username:
                self.video_library[updated.username] = self.video_library.pop(username, [])
                if self.selected_username == username:
                    self.selected_username = updated.username
            self.refresh_all()
            return
        if values["photo_path"] and values["photo_path"] != creator.photo_path:
            values["photo_path"] = store_local_photo(values["photo_path"], values["platform"], values["username"])
        updated = replace(creator, **values)
        try:
            saved = self.store.update(updated, dialog.ai_analysis or None)
        except DuplicateCreatorError as error:
            QMessageBox.warning(self, "Creator Already Exists", str(error))
            return
        if username != saved.username:
            self.video_library[saved.username] = self.video_library.pop(username, [])
        self.reload_creators(select=saved.username)

    def _replace_creator(self, updated: Creator, previous_username: str | None = None) -> None:
        previous = previous_username or updated.username
        self.creators = [updated if creator.username == previous else creator for creator in self.creators]

    # ----- v1.38.0 in-app profile browser (Creator Details > Open Creator Page)
    @property
    def profile_browser_open(self) -> bool:
        return self.center_stack.currentWidget() is self.profile_browser

    def capture_view_state(self) -> CreatorsViewState:
        return CreatorsViewState(
            mode=self.view_mode,
            search=self.search.text(),
            advanced_filters=self.advanced_filters,
            page=self.current_page,
            page_size=self.page_size,
            scroll=self.gallery_scroll.verticalScrollBar().value(),
            selected=self.selected_username,
            details_open=not self.details_scroll.isHidden(),
        )

    def restore_view_state(self, state: CreatorsViewState) -> None:
        self._restoring_view = True
        try:
            if state.mode != self.view_mode:
                self.set_view_mode(state.mode)
            self.search.blockSignals(True)
            self.search.setText(state.search)
            self.search.blockSignals(False)
            self.search_text = state.search.strip()
            self.advanced_filters = state.advanced_filters
            self.filter_button.setProperty("active", state.advanced_filters.is_active())
            self.filter_button.style().unpolish(self.filter_button)
            self.filter_button.style().polish(self.filter_button)
            self._refresh_active_chips()
            self.page_size = max(1, int(state.page_size))
            self.pagination.set_page_size(self.page_size, emit=False)
            self.current_page = state.page
            self.refresh_all()
            if state.selected and self._creator(state.selected) is not None:
                self.select_creator(state.selected)
            elif not state.details_open or not state.selected:
                self.clear_selection()
            self._apply_layout(self.width())
        finally:
            self._restoring_view = False
        self._restore_scroll(state.scroll)
        QTimer.singleShot(0, lambda: self._restore_scroll(state.scroll))
        QTimer.singleShot(60, lambda: self._restore_scroll(state.scroll))

    def _restore_scroll(self, value: int) -> None:
        bar = self.gallery_scroll.verticalScrollBar()
        if self.gallery_container.layout() is not None:
            self.gallery_container.layout().activate()
        bar.setValue(min(value, bar.maximum()) if bar.maximum() else value)

    def open_creator_page(self, username: str) -> None:
        """Creator Details > Open Creator Page: the creator's real platform page in the centre area (v1.38.0)."""
        creator = self._creator(username)
        if creator is None:
            return
        if not self.profile_browser_open:
            self._browser_state = self.capture_view_state()
            self.center_stack.setCurrentWidget(self.profile_browser)
        self.profile_browser.open(resolve_creator(creator), creator.username)
        key, url, platform = self.marks_target(creator)
        if key:                                    # v1.55.0 NEW / Downloaded / Uploaded marks on the page
            self.profile_browser.marks.begin(key, url, platform)
        self.profile_browser.set_feed_available(platform, key, creator.username)   # v1.61.0 CMP list

    def close_creator_page(self) -> None:
        """Back to Creators: the gallery comes back exactly as it was (mode, search, filters, page, scroll, selection)."""
        if not self.profile_browser_open:
            return
        self.profile_browser.stop()
        self.center_stack.setCurrentWidget(self.gallery_panel)
        state, self._browser_state = self._browser_state, None
        if state is not None:
            self.restore_view_state(state)

    def _leave_profile_browser(self) -> None:
        """The user changed search / filters / view while the browser was open: show the new results."""
        if self._restoring_view or not getattr(self, "center_stack", None) or not self.profile_browser_open:
            return
        self.profile_browser.stop()
        self._browser_state = None
        self.center_stack.setCurrentWidget(self.gallery_panel)

    def _set_top_columns(self, columns: int) -> None:
        if columns == self._top_columns:
            return
        self._top_columns = columns
        self.top_layout.removeWidget(self.heading)
        self.top_layout.removeWidget(self.controls)
        if columns == 2:
            self.top_layout.addWidget(self.heading, 0, 0)
            self.top_layout.addWidget(self.controls, 0, 1, alignment=Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        else:
            self.top_layout.addWidget(self.heading, 0, 0)
            self.top_layout.addWidget(self.controls, 1, 0, alignment=Qt.AlignmentFlag.AlignLeft)
        self.top_layout.setColumnStretch(0, 1)
        self.top_layout.setColumnStretch(1, 0)

    def _set_controls_compact(self, compact: bool) -> None:
        if compact == self._controls_compact:
            return
        self._controls_compact = compact
        widgets = (self.quick_add_button, self.add_button, self.view_switch, self.search, self.filter_button)
        for widget in widgets:
            self.controls_layout.removeWidget(widget)
        if compact:
            self.controls_layout.addWidget(self.quick_add_button, 0, 0)
            self.controls_layout.addWidget(self.add_button, 0, 1)
            self.controls_layout.addWidget(self.view_switch, 0, 2)
            self.controls_layout.addWidget(self.filter_button, 0, 3)
            self.controls_layout.addWidget(self.search, 1, 0, 1, 4)
            self.search.setMaximumWidth(16777215)
        else:
            self.controls_layout.addWidget(self.quick_add_button, 0, 0)
            self.controls_layout.addWidget(self.add_button, 0, 1)
            self.controls_layout.addWidget(self.view_switch, 0, 2)
            self.controls_layout.addWidget(self.search, 0, 3)
            self.controls_layout.addWidget(self.filter_button, 0, 4)
            self.search.setMaximumWidth(260)

    def _set_body_mode(self, side_by_side: bool) -> None:
        mode = "side" if side_by_side else "stacked"
        if mode == self._body_mode:
            return
        self._body_mode = mode
        self.body_layout.removeWidget(self.center_stack)
        self.body_layout.removeWidget(self.details_scroll)
        if side_by_side:
            self.body_layout.addWidget(self.center_stack, 0, 0)
            self.body_layout.addWidget(self.details_scroll, 0, 1)
            self.body_layout.setColumnStretch(0, 1)
            self.body_layout.setColumnStretch(1, 0)
        else:
            self.body_layout.addWidget(self.center_stack, 0, 0)
            self.body_layout.addWidget(self.details_scroll, 1, 0)
            self.body_layout.setColumnStretch(0, 1)
            self.body_layout.setColumnStretch(1, 0)

    MAX_GALLERY_COLUMNS = 8
    GALLERY_CARD_MIN = 215      # design px: narrowest grid card (keeps the old 4/5/6 column breakpoints, 7-8 on wide)

    def _apply_layout(self, width: int) -> None:
        # v1.30.0: breakpoints / panel widths in design px (shared ui_scale), real sizes via ui_scale.px()
        width = ui_scale.design_width(width)
        px = ui_scale.px
        gap = ui_scale.DESIGN_TOKENS["space"]
        side_by_side = width >= 1000
        details_open = not self.details_scroll.isHidden()
        details_width = ui_scale.details_width(width - 40, minimum=360, maximum=460)
        self._set_top_columns(2 if width >= 1180 else 1)
        self._set_controls_compact(width < 650)
        self._set_body_mode(side_by_side)
        self.body_layout.setHorizontalSpacing(px(gap) if side_by_side and details_open else 0)
        self.body_layout.setVerticalSpacing(px(gap) if not side_by_side and details_open else 0)
        self.body_layout.setRowStretch(0, 1)
        self.body_layout.setRowStretch(1, 1 if not side_by_side and details_open else 0)
        if side_by_side:
            self.details_scroll.setFixedWidth(px(details_width))
        else:
            self.details_scroll.setMinimumWidth(0)
            self.details_scroll.setMaximumWidth(16777215)

        available_width = width - 40
        if side_by_side and details_open:
            available_width -= details_width + gap
        if self.view_mode == "list":
            columns = 1
        else:
            columns = ui_scale.grid_columns(available_width, self.GALLERY_CARD_MIN, gap, self.MAX_GALLERY_COLUMNS)
        self._gallery_columns = columns
        self._arrange_gallery()
        self.outer_layout.invalidate()
        self.outer_layout.activate()
        self.updateGeometry()

    def minimumSizeHint(self):
        return QSize(0, 0)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._apply_layout(self.width())


class CreatorsPageContainer(QFrame):
    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("CreatorsScroll")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        self.page = CreatorsPage()
        layout.addWidget(self.page)
        self.filter_panel = AdvancedFilterPanel(self)
        self.filter_panel.applied.connect(self.page.apply_advanced_filters)
        self.page.filterRequested.connect(self.open_filter_panel)
        # v1.38.0: the native WebView2 surface would cover the sliding filter panel, so it is parked while it is open
        self.page.profile_browser.covered = lambda: self.filter_panel.isVisible()
        self.installEventFilter(self)

    def open_filter_panel(self) -> None:
        self.filter_panel.open_panel(self.page.advanced_filters, self.page.creators)

    def eventFilter(self, watched, event) -> bool:
        if watched is self and event.type() == QEvent.Type.Resize:
            self.filter_panel.sync_geometry()
        return super().eventFilter(watched, event)

    def hideEvent(self, event) -> None:
        self.filter_panel.animation.stop()
        self.filter_panel.hide()
        super().hideEvent(event)


def save_quick_creator(summary: dict, asset_ids, library, download=None, store=None) -> str:
    """v1.64.0: the analytics card's creator -> creators.db (new, or the existing row updated with the fresh numbers;
    the niche / sub-niches / audio / country the user already set are kept) + the asset links. Returns the status."""
    import tempfile
    from pathlib import Path

    from app.services.instagram_profile import format_count
    from app.services.quick_analytics import AUDIO_LABELS
    from app.storage.creator_store import creator_store, store_local_photo

    store = store or creator_store()
    platform_key = summary.get("platform") or "instagram"
    platform = PLATFORM_LABELS.get(platform_key, platform_key.title())
    username = "@" + (summary.get("username") or "").lstrip("@")
    if username == "@":
        raise ValueError("no username")
    existing = store.find_duplicate(platform, username)
    photo = ""
    if summary.get("picture") and not (existing and existing.photo_path):
        try:
            if download is None:
                from app.services.platform_profiles import download_picture as download
            data = download(summary["picture"], {"youtube": "https://www.youtube.com/", "tiktok": "https://www.tiktok.com/",
                                                 "facebook": "https://www.facebook.com/"}.get(platform_key,
                                                                                              "https://www.instagram.com/"))
            if data:
                handle, photo = tempfile.mkstemp(suffix=".jpg", prefix="cmp_qa_")
                Path(photo).write_bytes(data)
                import os
                os.close(handle)
        except Exception:  # noqa: BLE001
            photo = ""
    followers = summary.get("followers")
    values = {
        "username": username,
        "niche": summary.get("niche") or "",
        "sub_niches": tuple(summary.get("sub_niches") or ()),
        "audio_types": tuple(AUDIO_LABELS.get(summary.get("audio") or "", ()) ),
        "platform": platform,
        "country": summary.get("country") or "",
        "followers": format_count(int(followers)) if followers is not None else "",
        "status": "Active",
        "photo_path": photo,
        "display_name": summary.get("full_name") or "",
        "bio": summary.get("bio") or "",
        "posts": format_count(int(summary["videos"])) if summary.get("videos") else "",
        "language": summary.get("language") or "",
        "profile_url": {"instagram": f"https://www.instagram.com/{username[1:]}/",
                        "youtube": f"https://www.youtube.com/{username}",
                        "tiktok": f"https://www.tiktok.com/{username}",
                        "facebook": summary.get("profile_url") or ""}.get(platform_key, ""),
        "source": "auto_import",
    }
    if existing is not None:
        for field_name in ("niche", "sub_niches", "audio_types", "country", "language"):
            current = getattr(existing, field_name, None)
            if current and current not in ("Unknown",):
                values[field_name] = current            # what the user already set stays
    else:
        from app.data.sample_data import COUNTRY_UNKNOWN

        values["country"] = values["country"] or COUNTRY_UNKNOWN
    if values["photo_path"]:
        values["photo_path"] = store_local_photo(values["photo_path"], platform, username)
    if existing is not None:
        keep = {key: value for key, value in values.items() if value not in ("", None, (), [])}
        saved = store.update(replace(existing, **keep))
    else:
        from app.data.sample_data import Creator as _Creator

        saved = store.add(_Creator(**values, views="0", videos=0, pending=0, avatar=store.count() % 6, joined=""))
    if photo:
        try:
            Path(photo).unlink()
        except OSError:
            pass
    linked = []
    for asset_id in asset_ids:
        record = library.get_asset(int(asset_id))
        if record is None:
            continue
        library.link_creators(int(asset_id), [username])
        linked.append(record.name or record.handle or f"Asset {asset_id}")
    verb = "Updated in CMP" if existing is not None else "Added to Creators"
    return verb + (" · linked to " + ", ".join(linked) if linked else "")
