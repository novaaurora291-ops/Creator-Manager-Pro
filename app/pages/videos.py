import os
import random
import time
from dataclasses import replace
from pathlib import Path
from datetime import datetime
from math import ceil

from PySide6.QtCore import QEvent, QSettings, QSize, Qt, QTimer, QUrl
from PySide6.QtGui import QCursor, QDesktopServices, QGuiApplication, QPixmap
from PySide6.QtWidgets import (
    QButtonGroup,
    QComboBox,
    QDialog,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QStackedWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from app import ui_scale
from app.data.niche_taxonomy import (
    extra_records_niches,
    group_for_sub_niche,
    matches_main_niche,
    sub_niche_matches,
)
from app.data.sample_data import AUDIO_TYPES
from app.data.demo_mode import demo_data_enabled
from app.data.sample_data import demo_creator_records
from app.data.video_data import (
    DOWNLOAD_STATUSES,
    SAVED_VIDEO_CREATORS,
    SAVED_VIDEO_OFFSET,
    UPLOAD_STATUSES,
    Video,
    creator_for,
    demo_video_creators,
    demo_video_records,
)
from app.pages.creator_dialog import CreatorComboBox
from app.pages.video_dialog import VideoDialog
from app.resources.icons import icon
from app.services import download_paths, download_settings, video_import as vi
from app.services.asset_folders import asset_links, linked_asset_names, resolve_asset
from app.services.creator_links import handle_key, link_events
from app.services.download_queue import DownloadJob, DownloadQueue, JobResult
from app.services.drag_files import drag_targets, skip_message, split_files
from app.services.clipboard_import import READY, ClipboardImportController, ImportItem, ImportResult, video_key
from app.services import online_videos as ov
from app.services.online_queue import OnlineVideosController
from app.services import scrape_filter as sf
from app.services.import_links import parse_count
from app.services.platforms import canonical_platform
from app.storage.creator_store import creator_store, display_username, normalize_username
from app.storage.library_store import library_store
from app.widgets.asset_filter import (
    BY_CREATOR,
    CHIP_SUFFIX,
    MIXED,
    AssetFilterButton,
    MixModeSwitch,
    SOURCE_BOTH,
    SOURCE_EXCEL,
    SOURCE_ONLINE,
    SourceSwitch,
    by_creator_order,
    mixed_order,
    shuffled_order,
)
from app.widgets.common import IconLabel
from app.widgets.creator_filter import CreatorFilterButton
from app.widgets.download_ui import ActionToast, AssetChooserDialog, start_file_drag
from app.widgets.niche_filter import NicheFilterButton
from app.widgets.pagination import PaginationBar, page_numbers as shared_page_numbers
from app.widgets.reels_grid import CreatorInfo, MAX_COLUMNS, MAX_COLUMNS_WITH_DETAILS, ReelsGridView, ViewModeSwitch
from app.widgets.video_details import VideoDetailsPanel
from app.widgets.video_preview import FocusVideoPreview
from app.widgets.video_table import VideoTable


VIEW_SETTING = "video_manager/view_mode"   # v1.32.0: last Grid / List choice (Grid on first run)


ADD_VIDEO_TOOLTIP = "Auto-fetches valid URLs from clipboard"   # v1.36.0 one-click clipboard import
TOAST_MS = 3200


VIDEO_PAGE_SIZES = (25, 50, 100, 200, 500)   # v1.48.1 (owner): up to 500 / page
VIDEO_DEFAULT_PAGE_SIZE = 100                 # v1.48.1: default 100 for both Grid and List View
DROP_MOVE_DELAY_S = 60        # v1.60.0: a dropped file waits at least 1 min, then moves once it is FREE (see below)
MOVE_CHECK_S = 15             # v1.60.0: how often a waiting "Uploaded" move checks whether its file is free
MOVE_FREE_CHECKS = 3          # v1.60.0: free on 3 checks in a row (~30-45 s) = the browser finished reading it
ONLINE_ID_BASE = 50_000_000   # v1.46.0 Online mix: identifiers of online cards (never clash with demo / saved / imports)
SKELETON_ID_BASE = -900_000   # v1.46.0: skeleton cards of creators still loading (grid only, not counted)
MAX_SKELETONS = 3
CONFIRM_BULK_OVER = 20        # "Download All" asks first when it would queue more videos than this   # Video Manager page sizes (unchanged options, v1.35.0 "N / page" selector)


def _view_settings() -> QSettings:
    override = os.environ.get("CMP_DATA_DIR")  # tests / demos: never touch the owner's registry
    if override:
        return QSettings(os.path.join(override, "settings.ini"), QSettings.Format.IniFormat)
    return QSettings("Creator Manager Pro", "Creator Manager Pro")


def load_view_mode() -> str:
    try:
        value = str(_view_settings().value(VIEW_SETTING, "grid") or "grid")
    except Exception:  # noqa: BLE001
        value = "grid"
    return "list" if value == "list" else "grid"


def save_view_mode(mode: str) -> None:
    try:
        settings = _view_settings()
        settings.setValue(VIEW_SETTING, mode)
        settings.sync()
    except Exception:  # noqa: BLE001 - a settings write must never break the page
        pass


def drag_picture(card) -> QPixmap | None:
    """v1.65.5 (owner 2026-12-30: "UI hangs while dragging a video"): the drag picture is the card's already-scaled
    thumbnail (cached), not ``card.grab()`` - a grab re-painted the whole card and froze the UI ~0.3 s at drag start."""
    thumb = getattr(card, "thumb", None)
    picture = None
    try:
        picture = thumb._picture() if thumb is not None else None
    except Exception:  # noqa: BLE001 - never block a drag over its picture
        picture = None
    if picture is None or picture.isNull():
        return None
    ratio = max(1.0, picture.devicePixelRatio())
    small = picture.scaledToWidth(max(1, round(110 * ratio)), Qt.TransformationMode.FastTransformation)
    small.setDevicePixelRatio(ratio)
    return small


class VideosPage(QWidget):
    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("VideosPage")
        try:   # v1.44.0: the download queue lives in memory - rows a closed app left "Downloading" are Pending again
            library_store().reset_stale_downloads()
        except Exception:  # noqa: BLE001
            pass
        self.videos = [replace(video) for video in demo_video_records()]   # v1.46.2: [] unless CMP_DEMO_DATA=1
        self.videos.extend(self._load_saved_videos())
        self.filters = {key: "All" for key in ("creator", "niche", "sub_niche", "audio", "download", "upload")}
        self.selected_creators: set[str] = set()   # v1.23.0 multi-select creator filter ("@name"s, OR); empty = all
        # v1.45.0 asset mix: picked asset ("" = All Assets), Mixed / By creator, Shuffle seed (None = round-robin)
        self.asset_name = ""
        self.mix_mode = MIXED
        self.mix_seed: int | None = None
        # v1.46.0 Online mix: Excel | Online | Both (asset picked) + linked creators' profile videos (background)
        self.source_mode = SOURCE_BOTH
        self.online = OnlineVideosController(self)
        self.online.changed.connect(self._online_changed)
        # v1.47.0 scrape filter (mock_1): asset filter > default; Apply without the per-asset override = this session
        self._session_filter: sf.ScrapeFilter | None = None
        self.online.filter_for = lambda _handle: self.scrape_filter()
        self.online.scrapeProgress.connect(self._scrape_progress)
        # v1.51.0 stats pass: views / likes of online cards arrive one by one (cards on screen first)
        self.online.statsChanged.connect(self._online_stats_changed)
        self.online.stats_priority = self._visible_online_keys
        self.online_videos: list[Video] = []
        self._online_by_id: dict[int, Video] = {}
        self._online_meta: dict[int, ov.OnlineVideo] = {}
        self._online_ids: dict[str, int] = {}
        self._library_keys_cache: tuple[int, int, set[str]] | None = None
        self.search_text = ""
        self.active_tab = "All Videos"
        self.current_page = 1
        self.rows_per_page = VIDEO_DEFAULT_PAGE_SIZE
        # v1.32.0: Video Details starts closed (the default Reels Grid uses the full width)
        self.selected_video_id: int | None = None
        self.view_mode = load_view_mode()
        self._table_stale = False
        self._grid_stale = False
        self._grid_scroll_before_details: int | None = None
        self.page_records: list[Video] = []
        self._body_mode = ""
        self._top_columns = 0
        # v1.36.0: "+ Add Video" = one-click clipboard import; ONE import state for the Grid and the List View
        self.clipboard_import = ClipboardImportController(self)
        self.clipboard_import.changed.connect(self._import_changed)
        self.clipboard_import.saved.connect(self._import_saved)
        self.last_toast_text = ""
        self._import_reload = False
        # v1.44.0 real downloads: background queue, captions, drag-out, upload moves (+ Undo)
        self.download_queue = DownloadQueue(download_settings.parallel_downloads(), self)
        self.download_queue.jobStarted.connect(self._download_started)
        self.download_queue.jobProgress.connect(self._download_progress)
        self.download_queue.jobFinished.connect(self._download_finished)
        self.download_queue.jobStatus.connect(self._download_note)       # v1.48.0 retry / offline note
        self.captions: dict[int, str] = {}
        self._pending_moves: dict[int, float] = {}     # identifier -> monotonic time its dropped file may move
        self._free_checks: dict[int, int] = {}         # v1.60.0 identifier -> checks in a row its files were free
        self._batch = {"ok": 0, "failed": 0}
        self.last_undo = None
        self.choose_asset = lambda handle, names: AssetChooserDialog.ask(self, handle, names)
        self.ask_assets = lambda *args: __import__("app.widgets.drag_confirm", fromlist=["x"]).ask_asset_uploads(*args)
        self.drag_files = start_file_drag
        self._refresh_timer = QTimer(self)
        self._refresh_timer.setSingleShot(True)
        self._refresh_timer.setInterval(250)
        self._refresh_timer.timeout.connect(self.refresh_all)
        self._move_timer = QTimer(self)
        self._move_timer.setInterval(MOVE_CHECK_S * 1000)
        self._move_timer.timeout.connect(self.move_due_uploads)
        self._move_timer.start()

        self.outer_layout = QVBoxLayout(self)
        self.outer_layout.setContentsMargins(20, 16, 20, 18)
        self.outer_layout.setSpacing(12)
        self._build_header()
        self._build_filters()
        self._build_status_tabs()
        self._build_online_strip()
        self._build_bulk_bar()
        self._build_body()
        self._build_toast()
        self.action_toast = ActionToast(self)
        self.refresh_all()
        self._apply_layout(1400)
        QTimer.singleShot(0, self._move_leftover_uploads)
        app = QGuiApplication.instance()
        if app is not None:
            app.aboutToQuit.connect(lambda: self.download_queue.shutdown(1500))
            app.aboutToQuit.connect(lambda: self.online.shutdown(500))

    def _build_header(self) -> None:
        self.top_layout = QGridLayout()
        self.top_layout.setContentsMargins(0, 0, 0, 0)
        self.top_layout.setHorizontalSpacing(16)
        self.heading = QWidget()
        heading_layout = QVBoxLayout(self.heading)
        heading_layout.setContentsMargins(0, 0, 0, 0)
        heading_layout.setSpacing(2)
        title = QLabel("Video Manager")
        title.setObjectName("PageTitle")
        heading_layout.addWidget(title)
        subtitle = QLabel("Manage your videos, downloads and upload tracking in one place.")
        subtitle.setObjectName("PageSubtitle")
        subtitle.setWordWrap(True)
        heading_layout.addWidget(subtitle)

        self.controls = QWidget()
        controls_layout = QHBoxLayout(self.controls)
        controls_layout.setContentsMargins(0, 0, 0, 0)
        controls_layout.setSpacing(9)
        self.import_button = QPushButton("  Import Excel")
        self.import_button.setObjectName("AddCreatorButton")
        self.import_button.setIcon(icon("file", size=18))
        self.import_button.setFixedHeight(40)
        self.import_button.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.import_button.setToolTip("Import videos from an Excel / CSV file (any column names or order)")
        self.import_button.clicked.connect(self.import_excel)
        controls_layout.addWidget(self.import_button)
        self.add_button = QPushButton("  Add Video")
        self.add_button.setObjectName("AddCreatorButton")
        self.add_button.setIcon(icon("plus", size=18))
        self.add_button.setFixedHeight(40)
        self.add_button.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.add_button.setToolTip(ADD_VIDEO_TOOLTIP)
        self.add_button.installEventFilter(self)   # light tooltip (mockup) instead of the app's dark QToolTip
        self.add_button.clicked.connect(lambda: self.import_from_clipboard())
        controls_layout.addWidget(self.add_button)
        self.download_all_button = QPushButton("  Download All")
        self.download_all_button.setObjectName("AddCreatorButton")
        self.download_all_button.setIcon(icon("download", size=18))
        self.download_all_button.setFixedHeight(40)
        self.download_all_button.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.download_all_button.setToolTip("Download every Pending / Failed video in the current filters and tab "
                                            "(background queue)")
        self.download_all_button.clicked.connect(lambda: self.download_filtered())
        controls_layout.addWidget(self.download_all_button)
        # v1.32.0: Grid | List segmented toggle right next to the search box
        self.view_switch = ViewModeSwitch(self.view_mode)
        self.view_switch.modeChanged.connect(self.set_view_mode)
        controls_layout.addWidget(self.view_switch)

        self.search = QLineEdit()
        self.search.setObjectName("CreatorSearch")
        self.search.setPlaceholderText("Search videos...")
        self.search.setClearButtonEnabled(True)
        self.search.setFixedHeight(38)
        self.search.setMinimumWidth(190)
        self.search.setMaximumWidth(240)
        search_icon = IconLabel("search", 18, "#77776F", self.search)
        search_icon.move(12, 10)
        self.search.textChanged.connect(self.set_search)
        controls_layout.addWidget(self.search)
        self.filter_button = QToolButton()
        self.filter_button.setObjectName("FilterButton")
        self.filter_button.setIcon(icon("filter", size=18))
        self.filter_button.setToolTip("Show or hide video filters")
        self.filter_button.setCheckable(True)
        self.filter_button.setChecked(True)
        self.filter_button.setFixedSize(40, 38)
        self.filter_button.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.filter_button.toggled.connect(self.toggle_filters)
        controls_layout.addWidget(self.filter_button)
        self.outer_layout.addLayout(self.top_layout)

    def _filter_combo(self, key: str, all_label: str, values: list[str], width: int) -> QComboBox:
        combo = CreatorComboBox()
        combo.setObjectName("FilterComboBox")
        combo.addItems([all_label, *values])
        combo.setFixedSize(width, 36)
        combo.currentTextChanged.connect(lambda text, name=key: self.set_filter(name, text))
        return combo

    def _creator_filter(self, usernames: list[str]) -> CreatorFilterButton:
        """v1.23.0: "All Creators" multi-select dropdown (search, checkboxes, avatars) instead of a plain combo.
        v1.45.0: asset-aware (only the picked asset's linked creators, see ``set_asset``)."""
        button = CreatorFilterButton()
        button.setFixedSize(185, 36)
        button.set_creators(self._creator_filter_options(usernames))
        button.selectionChanged.connect(self.set_creator_filter)
        # v1.47.0 (mock_2): per-creator scrape status, Full scrape / Retry, footer progress + Stop
        button.fullScrapeRequested.connect(self.full_scrape)
        button.retryRequested.connect(self.retry_scrape)
        button.stopRequested.connect(self.stop_scrapes)
        return button

    def _niche_filter(self) -> NicheFilterButton:
        """v1.27.0: "All Niches" cascading menu; v1.29: the 10 DB niches, each with its sub-niche flyout."""
        button = NicheFilterButton()
        button.setFixedSize(140, 36)
        button.set_extra_niches(extra_records_niches(self.videos))
        button.selectionChanged.connect(self.set_niche_selection)
        return button

    @staticmethod
    def _creator_filter_options(usernames: list[str]) -> list[vi.CreatorOption]:
        from app.services.creator_photos import creator_photo

        options = []
        for username in usernames:
            creator = creator_for(username)
            photo = creator_photo(creator, username)
            # v1.39.0: no Instagram guess - saved platform, else the profile URL's, else "" (neutral icon)
            platform = canonical_platform(getattr(creator, "platform", ""), getattr(creator, "profile_url", ""))
            options.append(vi.CreatorOption(normalize_username(username), username, platform,
                                            getattr(creator, "id", None), name=photo.name,
                                            photo_path=photo.photo_path, palette=photo.palette))
        return options

    def _build_filters(self) -> None:
        self.filter_scroll = QScrollArea()
        self.filter_scroll.setObjectName("VideoFilterScroll")
        self.filter_scroll.setWidgetResizable(True)
        self.filter_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.filter_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.filter_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.filter_scroll.setFixedHeight(48)
        content = QWidget()
        content.setObjectName("VideoFilterRow")
        self.filter_layout = QHBoxLayout(content)
        self.filter_layout.setContentsMargins(0, 0, 0, 0)
        self.filter_layout.setSpacing(8)
        usernames = self._creator_usernames()
        # v1.45.0 (owner mockups mock_5 / mock_6): Asset first, the asset-aware creator filter next to it; the
        # "All Sub-Niches" combo is gone (the All Niches cascade still picks a sub-niche through its flyout)
        self.asset_filter = AssetFilterButton(asset_links)
        self.asset_filter.setFixedSize(170, 36)
        self.asset_filter.assetChanged.connect(self.set_asset)
        self.filter_combos = {
            "asset": self.asset_filter,
            "creator": self._creator_filter(usernames),
            "niche": self._niche_filter(),
            "audio": self._filter_combo("audio", "All Audio Types", list(AUDIO_TYPES), 140),
            "download": self._filter_combo("download", "All Download Status", DOWNLOAD_STATUSES, 160),
            "upload": self._filter_combo("upload", "All Upload Status", UPLOAD_STATUSES, 145),
        }
        for combo in self.filter_combos.values():
            self.filter_layout.addWidget(combo)
        # v1.46.0 (owner mockups mock_7 / mock_8): Excel | Online | Both before Mixed | By creator (asset only)
        self.source_switch = SourceSwitch(self.source_mode)
        self.source_switch.setFixedSize(150, 36)
        self.source_switch.sourceChanged.connect(self.set_source_mode)
        self.filter_layout.addWidget(self.source_switch)
        self.source_switch.setVisible(False)
        self.mix_switch = MixModeSwitch(self.mix_mode)
        self.mix_switch.setFixedSize(150, 36)
        self.mix_switch.modeChanged.connect(self.set_mix_mode)
        self.filter_layout.addWidget(self.mix_switch)
        self.shuffle_button = QPushButton("  Shuffle")
        self.shuffle_button.setObjectName("ShuffleButton")
        self.shuffle_button.setIcon(icon("shuffle", size=15))
        self.shuffle_button.setFixedSize(92, 36)
        self.shuffle_button.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.shuffle_button.setToolTip("Mix the selected creators' videos in a new random order")
        self.shuffle_button.clicked.connect(lambda: self.shuffle_mix())
        self.filter_layout.addWidget(self.shuffle_button)
        self.mix_switch.setVisible(False)       # only while an asset is selected
        self.shuffle_button.setVisible(False)
        clear = QPushButton("  Clear Filters")
        clear.setObjectName("SecondaryButton")
        clear.setIcon(icon("refresh", size=15))
        clear.setFixedHeight(36)
        clear.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        clear.clicked.connect(self.clear_filters)
        self.clear_button = clear
        self.filter_layout.addWidget(clear)
        # v1.65.6: "Music Swap: 1 running · 2 in queue" (click = Music Swap tab); hidden while the queue is empty
        self.music_pill = QPushButton("")
        self.music_pill.setObjectName("MusicSwapPill")
        self.music_pill.setIcon(icon("music", size=15))
        self.music_pill.setFixedHeight(32)
        self.music_pill.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.music_pill.setToolTip("Music Swap queue - one video at a time. Click to see every job.")
        self.music_pill.clicked.connect(lambda: self.set_status_tab("Music Swap"))
        self.music_pill.hide()
        self.filter_layout.addStretch()
        self.filter_scroll.setWidget(content)
        self.outer_layout.addWidget(self.filter_scroll)
        link_events().changed.connect(self._asset_links_changed)

    def _build_status_tabs(self) -> None:
        """v1.42.1 (owner mockup A): underline status tabs (icon + label + count pill, lime underline on the active one)
        on a thin baseline instead of boxed chips. One line; at narrow widths the row scrolls horizontally (tabs are
        never elided). Behaviour / filtering unchanged (`status_buttons`, `set_status_tab`, "Label (count)" text)."""
        from app.widgets.status_tabs import StatusTab

        self.tabs_scroll = QScrollArea()
        self.tabs_scroll.setObjectName("StatusTabsScroll")
        self.tabs_scroll.setWidgetResizable(True)
        self.tabs_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.tabs_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.tabs_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.tabs_scroll.setFixedHeight(46)
        content = QWidget()
        content.setObjectName("StatusTabsRow")
        self.tabs_layout = QHBoxLayout(content)
        self.tabs_layout.setContentsMargins(0, 0, 0, 1)   # 1 px = the light-grey baseline (QSS border)
        self.tabs_layout.setSpacing(4)
        self.status_group = QButtonGroup(self)
        self.status_group.setExclusive(True)
        self.status_buttons = {}
        labels = ("All Videos", "Pending Download", "Downloading", "Downloaded", "Failed", "Pending Upload", "Scheduled",
                  "Uploaded", "Favorites", "Music Swap")          # v1.65.6 Music Swap tab
        for label in labels:
            button = StatusTab(label)
            button.setChecked(label == self.active_tab)
            button.clicked.connect(lambda checked=False, value=label: self.set_status_tab(value))
            self.status_group.addButton(button)
            self.status_buttons[label] = button
            self.tabs_layout.addWidget(button, alignment=Qt.AlignmentFlag.AlignBottom)
        self.tabs_layout.addStretch()
        self.tabs_scroll.setWidget(content)
        # v1.65.6: the Music Swap pill sits right of the (scrolling) tabs row, so it is always in view
        row = QWidget()
        row.setObjectName("StatusTabsBar")
        row_layout = QHBoxLayout(row)
        row_layout.setContentsMargins(0, 0, 0, 0)
        row_layout.setSpacing(10)
        row_layout.addWidget(self.tabs_scroll, stretch=1)
        if hasattr(self, "music_pill"):
            row_layout.addWidget(self.music_pill, alignment=Qt.AlignmentFlag.AlignVCenter)
        self.outer_layout.addWidget(row)

    def _build_online_strip(self) -> None:
        """v1.46.0 Online mix info strip above the grid: spinner + "Online: 2 creators loading from profile… · 3
        creators from Excel", failures, "Refresh online". Hidden when nothing online is shown / loading."""
        from app.widgets.import_state import ImportSpinner

        self.online_strip = QFrame()
        self.online_strip.setObjectName("OnlineInfoStrip")
        layout = QHBoxLayout(self.online_strip)
        layout.setContentsMargins(12, 0, 8, 0)
        layout.setSpacing(8)
        self.online_spinner = ImportSpinner(16)
        layout.addWidget(self.online_spinner)
        self.online_globe = IconLabel("globe", 16, "#55554E")
        layout.addWidget(self.online_globe)
        self.online_label = QLabel("")
        self.online_label.setObjectName("OnlineInfoText")
        layout.addWidget(self.online_label)
        self.online_excel_label = QLabel("")
        self.online_excel_label.setObjectName("OnlineInfoMuted")
        layout.addWidget(self.online_excel_label)
        self.online_error_label = QLabel("")
        self.online_error_label.setObjectName("OnlineInfoError")
        layout.addWidget(self.online_error_label)
        layout.addStretch()
        # v1.47.0 (mock_1): "Scrape: Top 30 ▾" chip + popover (Top / All, Max videos, Min / Max views, Min likes,
        # Sort, Type, Apply / Save as default)
        from app.widgets.scrape_filter_ui import ScrapeFilterChip, ScrapeFilterPopover

        self.scrape_chip = ScrapeFilterChip()
        self.scrape_chip.clicked.connect(self.open_scrape_filter)
        layout.addWidget(self.scrape_chip)
        self.scrape_popover = ScrapeFilterPopover(self)
        self.scrape_popover.applied.connect(self.apply_scrape_filter)
        self.scrape_popover.savedDefault.connect(self.save_default_scrape_filter)
        self.online_refresh_button = QPushButton("  Refresh online")
        self.online_refresh_button.setObjectName("OnlineRefreshButton")
        self.online_refresh_button.setIcon(icon("refresh", "#2F6FDB", 15))
        self.online_refresh_button.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.online_refresh_button.setToolTip("Read the linked creators' profile pages again (skips the 6 h cache)")
        self.online_refresh_button.clicked.connect(lambda: self.refresh_online())
        layout.addWidget(self.online_refresh_button)
        self.online_strip.setFixedHeight(40)
        self.online_strip.setVisible(False)
        self.outer_layout.addWidget(self.online_strip)

    def _build_bulk_bar(self) -> None:
        self.bulk_bar = QFrame()
        self.bulk_bar.setObjectName("VideoBulkBar")
        layout = QHBoxLayout(self.bulk_bar)
        layout.setContentsMargins(11, 5, 11, 5)
        layout.setSpacing(9)
        self.bulk_label = QLabel("0 selected")
        self.bulk_label.setStyleSheet("font-size:12px;font-weight:600;color:#405B1D;")
        layout.addWidget(self.bulk_label)
        layout.addStretch()
        download = QPushButton("Download Selected")
        download.setObjectName("SecondaryButton")
        download.clicked.connect(self.bulk_download)
        layout.addWidget(download)
        upload = QPushButton("Mark as Uploaded")
        upload.setObjectName("SecondaryButton")
        upload.clicked.connect(self.bulk_upload)
        layout.addWidget(upload)
        clear = QPushButton("Clear Selection")
        clear.setObjectName("ClearAdvancedFilters")
        clear.clicked.connect(self.table_clear_checked)
        layout.addWidget(clear)
        self.bulk_bar.setVisible(False)
        self.outer_layout.addWidget(self.bulk_bar)

    def _build_body(self) -> None:
        self.body_layout = QGridLayout()
        self.body_layout.setContentsMargins(0, 0, 0, 0)
        self.body_layout.setHorizontalSpacing(14)
        self.body_layout.setVerticalSpacing(14)
        ui_scale.set_no_scale(self.body_layout)  # v1.30.0: gaps set in _apply_layout with ui_scale.px()
        self.table_panel = QWidget()
        table_layout = QVBoxLayout(self.table_panel)
        table_layout.setContentsMargins(0, 0, 0, 0)
        table_layout.setSpacing(8)
        self.table = VideoTable()
        self.table.videoSelected.connect(self.select_video)
        self.table.selectionChanged.connect(self.update_bulk_bar)
        self.table.openRequested.connect(self.open_source)
        self.table.playRequested.connect(self.play_video)
        self.table.downloadRequested.connect(self.download_video)
        self.table.uploadRequested.connect(self.mark_uploaded)
        self.table.editRequested.connect(self.open_edit_dialog)
        self.table.deleteRequested.connect(self.delete_video)
        self.table.favoriteRequested.connect(self.toggle_favorite)
        # v1.32.0 Reels Grid: same page rows; card actions go through the table's own signals = same handlers
        self.grid = ReelsGridView()
        # v1.33.0: Grid View plays videos inside the card itself (ReelInlinePlayer); the Video Details panel is
        # List View only, so grid card clicks never open it
        self.grid.downloadRequested.connect(self.table.downloadRequested)
        self.grid.favoriteRequested.connect(self.table.favoriteRequested)
        self.grid.menuRequested.connect(self.show_row_menu)
        self.grid.retryRequested.connect(self.retry_import)
        self.grid.dragRequested.connect(self.start_drag)            # v1.44.0
        self.grid.selectToggled.connect(self.toggle_card_selected)  # v1.44.0
        self.grid.cancelRequested.connect(self.cancel_download)     # v1.48.0 ring -> Cancel download
        self.grid.uploadsRequested.connect(self.ask_asset_uploads)  # v1.60.0 "Uploaded 1/2" chip
        # v1.65.6 Music Swap (mock_ms_card.png): card button / strip / right-click menu
        self.grid.musicRequested.connect(self.swap_music)
        self.grid.musicCancelRequested.connect(self.cancel_music)
        self.grid.musicPlayRequested.connect(self.play_from_menu)
        self.grid.musicReviewRequested.connect(self.review_music)
        self.grid.contextRequested.connect(self.show_row_menu_at)
        self.table.musicSwapRequested.connect(self.swap_music)
        self.table.musicSwapManyRequested.connect(self.swap_music_selected)
        self.table.musicReviewRequested.connect(self.review_music)
        self.table.musicRestoreRequested.connect(self.restore_music)
        self.table.musicCancelRequested.connect(self.cancel_music)
        self.table.playRequestedMenu.connect(self.play_from_menu)
        self.table.download_text_for = self.download_live_text       # v1.48.0 List View: % / Queued in the column
        self.table.download_state_for = self.download_state_for     # v1.48.1 List View mock_7 (bar / chip / ring)
        self.table.cancelRequested.connect(self.cancel_download)     # v1.48.1 List View Cancel download
        self.table.copyCaptionRequested.connect(self.copy_caption)
        self.table.openFolderRequested.connect(self.open_folder)
        self.table.addToLibraryRequested.connect(self.add_to_library)   # v1.46.0 Online mix card / row menu
        self.table.retryRequested.connect(self.retry_import)
        self.view_stack = QStackedWidget()
        self.view_stack.setObjectName("VideoViewStack")
        self.view_stack.addWidget(self.grid)
        self.view_stack.addWidget(self.table)
        self.view_stack.setCurrentWidget(self.grid if self.view_mode == "grid" else self.table)
        table_layout.addWidget(self.view_stack, stretch=1)

        # v1.35.0: one compact footer group at the bottom-LEFT, shared by Grid and List view:
        #   Showing 1–10 of 687 videos  ‹ 1 2 3 4 … 69 ›  10 / page ⌄   (app.widgets.pagination.PaginationBar)
        self.pagination = PaginationBar("videos", sizes=VIDEO_PAGE_SIZES, size=self.rows_per_page, compact=True)
        self.pagination.setObjectName("PaginationBar")
        self.pagination.pageRequested.connect(self.go_to_page)
        self.pagination.pageSizeChanged.connect(self.set_rows_per_page)
        self.page_summary = self.pagination.counter      # live "Showing a–b of N videos" label
        self.rows_combo = self.pagination.size_combo     # "10 / page" selector (items carry the size as data)
        table_layout.addWidget(self.pagination, alignment=Qt.AlignmentFlag.AlignLeft)

        self.details_scroll = QScrollArea()
        self.details_scroll.setObjectName("VideoDetailsScroll")
        self.details_scroll.setWidgetResizable(True)
        self.details_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.details_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.details_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.details_scroll.setMinimumSize(0, 0)
        self.details = VideoDetailsPanel()
        self.details.setMinimumWidth(0)
        self.details_scroll.setWidget(self.details)
        self.details.backRequested.connect(self.clear_selection)
        self.details.playRequested.connect(self.show_focus_preview)
        self.details.openRequested.connect(self.open_source)
        self.details.downloadRequested.connect(self.download_video)
        self.details.uploadRequested.connect(self.mark_uploaded)
        self.details.editRequested.connect(self.open_edit_dialog)
        self.details.deleteRequested.connect(self.delete_video)
        self.focus_preview = FocusVideoPreview(self)
        self.focus_preview.showDetailsRequested.connect(self.show_video_details)
        ui_scale.set_no_scale(self.details_scroll)  # v1.30.0: widths set in _apply_layout (min/max, ui_scale.px)
        ui_scale.set_no_scale(self.focus_preview)
        self.details_scroll.hide()   # v1.32.0: closed until a video is opened
        self._update_back_text()
        self.outer_layout.addLayout(self.body_layout, stretch=1)

    # ------------------------------------------------------------------ saved videos (v1.19.0)
    @staticmethod
    def _saved_creators() -> list:
        try:
            return creator_store().list_creators()
        except Exception:  # noqa: BLE001 - a broken DB must not break the page
            return []

    def _load_saved_videos(self) -> list[Video]:
        """Videos saved in library_store (Excel import, later syncs) as Video rows for the table."""
        creators = self._saved_creators()
        SAVED_VIDEO_CREATORS.clear()
        for creator in creators:
            SAVED_VIDEO_CREATORS[display_username(creator.username)] = creator
        try:
            records = library_store().list_videos()
            niche_links = library_store().video_niche_slugs()   # v1.29: DB niche links (taxonomy_store)
        except Exception:  # noqa: BLE001
            return []
        videos = []
        try:
            asset_files = library_store().all_asset_files()      # v1.60.0 one video in several assets
        except Exception:  # noqa: BLE001
            asset_files = {}
        by_handle = {normalize_username(creator.username): creator for creator in creators}
        for record in records:
            username = display_username(record.creator_username) or "@unknown"
            # v1.32.0: link by handle case-insensitively ("@" optional); unknown handle -> placeholder creator
            linked = by_handle.get(normalize_username(username))
            creator = linked or creator_for(username)
            linked = linked or (creator if creator.source != "manual" or creator.country != "Unknown" else None)
            created = record.created_at[:10]
            try:
                created = datetime.fromisoformat(record.created_at).strftime("%d %b %Y")
            except ValueError:
                pass
            videos.append(Video(
                identifier=SAVED_VIDEO_OFFSET + record.id,
                caption=record.title,
                username=username,
                niche=record.niche or creator.niche,
                sub_niches=tuple(creator.sub_niches),
                audio_types=tuple(creator.audio_types),
                platform=record.platform or (creator.platform if linked is not None else ""),
                country=creator.country,
                views=vi.format_count(record.views) or "0",
                likes=vi.format_count(record.likes) or "0",
                url=record.url,
                download_status=record.download_status if record.download_status in DOWNLOAD_STATUSES else "Pending",
                upload_status=record.upload_status if record.upload_status in UPLOAD_STATUSES else "Pending",
                date_added=created,
                thumbnail=creator.avatar,
                duration="",
                saved_id=record.id,
                photo_path=creator.photo_path,
                local_path=record.local_path,
                favorite=bool(getattr(record, "favorite", 0)),
                thumbnail_url=record.thumbnail_url,
                thumbnail_path=record.thumbnail_path,
                niche_slug=niche_links.get(record.id) if record.niche else None,
                music_status=getattr(record, "music_status", "") or "",
                music_note=getattr(record, "music_note", "") or "",
            ))
        if asset_files:
            videos = [replace(video, asset_uploads=self._asset_count(asset_files.get(video.saved_id or -1, {})))
                      if video.saved_id in asset_files else video for video in videos]
        return videos

    def _creator_usernames(self) -> list[str]:
        """Every creator for the "All Creators" dropdown: the videos' handles first (their spelling matches the
        videos), then v1.48.1 EVERY saved creator from the Creators tab (DB) that has no video yet, A-Z."""
        names = list(dict.fromkeys(video.username for video in self.videos if video.username))
        seen = {handle_key(name) for name in names}
        extra = []
        for creator in self._saved_creators():
            name = display_username(creator.username or "")
            key = handle_key(name)
            if name and key not in seen:
                seen.add(key)
                extra.append(name)
        return names + sorted(extra, key=lambda name: name.lstrip("@").lower())

    def _all_creator_counts(self) -> dict[str, int]:
        """v1.48.1 "All Creators" (no asset): video count per listed creator (0 = muted "0" in the dropdown)."""
        button = self.filter_combos["creator"]
        names = {handle_key(name): name for name in button.usernames()}
        counts = dict.fromkeys(names.values(), 0)
        for video in self.videos:
            name = names.get(handle_key(video.username))
            if name is not None:
                counts[name] += 1
        return counts

    def refresh_creator_filter(self) -> None:
        """Re-list the creators; ticks of creators that still have videos are kept. v1.45.0: while an asset is picked
        the list stays that asset's linked creators."""
        button = self.filter_combos["creator"]
        button.blockSignals(True)
        if self.asset_name:
            button.set_asset_scope(self._asset_creator_options(), self._asset_creator_counts(), keep=True)
        else:
            button.set_creators(self._creator_filter_options(self._creator_usernames()))
            button.set_counts(self._all_creator_counts())
        button.blockSignals(False)
        self.selected_creators = set(button.selected_usernames())
        self.filters["creator"] = self._creator_filter_text()

    def refresh_niche_filter(self) -> None:
        """Extra niche rows follow the videos; a selected extra niche that has no videos left resets to All."""
        button = self.filter_combos["niche"]
        button.blockSignals(True)
        button.set_extra_niches(extra_records_niches(self.videos))
        button.blockSignals(False)
        if (button.niche, button.sub_niche) != (self.filters["niche"], self.filters["sub_niche"]):
            self.filters["niche"], self.filters["sub_niche"] = button.niche, button.sub_niche

    def reload_saved_videos(self) -> None:
        self.videos = [video for video in self.videos if video.saved_id is None] + self._load_saved_videos()
        self._rebuild_online()   # v1.46.0: a video that is in the library now shows only as its Excel card
        self.refresh_creator_filter()
        self.refresh_niche_filter()
        self.refresh_all()

    def creator_options(self) -> list[vi.CreatorOption]:
        from app.services.creator_photos import creator_photo

        options = []
        for creator in self._saved_creators():
            photo = creator_photo(creator)   # v1.22.0: name + photo + palette for the searchable picker
            options.append(vi.CreatorOption(normalize_username(creator.username), display_username(creator.username),
                                            creator.platform, creator.id, name=photo.name,
                                            photo_path=photo.photo_path, palette=photo.palette))
        return options

    def import_excel(self, path: str = "") -> None:
        if not path:
            path, _ = QFileDialog.getOpenFileName(
                self, "Import Videos from Excel", "", "Spreadsheets (*.xlsx *.xlsm *.csv);;All files (*)")
        if not path:
            return
        try:
            sheet = vi.read_sheet(path)
        except Exception as error:  # noqa: BLE001
            QMessageBox.warning(self, "Import Excel", f"Could not read this file.\n\n{error}")
            return
        existing = {vi.url_key(record.url) for record in library_store().list_videos() if record.url}
        dialog = self.make_import_dialog(path, sheet, existing)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        self.save_import(dialog.ready_rows(), path)

    def make_import_dialog(self, path: str, sheet, existing: set[str]):
        from app.widgets.video_import import VideoImportDialog

        return VideoImportDialog(path, self.creator_options(), existing, self, sheet=sheet)

    def save_import(self, rows: list[vi.ImportRow], path: str = "") -> int:
        niches = {normalize_username(c.username): c.niche for c in self._saved_creators()}
        store = library_store()
        # v1.21.0: never save a video twice - skip URLs already in the library or repeated in this batch
        saved_keys = {vi.url_key(record.url) for record in store.list_videos() if record.url}
        records = []
        for record in vi.to_records(rows, niches):
            key = vi.url_key(record.url)
            if key in saved_keys:
                continue
            saved_keys.add(key)
            records.append(record)
        for record in records:
            store.add_video(record)
        if records:
            creators = sorted({record.creator_username for record in records})
            store.log_sync("Videos", f"{len(records)} videos imported from {path.split('/')[-1].split(chr(92))[-1]}"
                           f" ({len(creators)} creator{'s' if len(creators) != 1 else ''})")
        self.reload_saved_videos()
        if len({record.creator_username for record in records}) == 1:
            self.filter_combos["creator"].setCurrentText(records[0].creator_username)  # show that creator's videos
        self.last_import_count = len(records)
        return len(records)

    def _persist(self, video: Video) -> None:
        if video.saved_id is None:
            return
        library_store().update_video(
            video.saved_id,
            title=video.caption,
            url=video.url,
            creator_username=video.username,
            views=parse_count(video.views) or 0,
            likes=parse_count(video.likes) or 0,
            download_status=video.download_status,
            upload_status=video.upload_status,
        )

    def _video(self, identifier: int) -> Video | None:
        found = next((video for video in self.videos if video.identifier == identifier), None)
        return found if found is not None else self._online_by_id.get(identifier)   # v1.46.0 online card

    def _filtered_videos(self, ignore_tab: bool = False, ignore_creator: bool = False,
                         pool: list[Video] | None = None) -> list[Video]:
        """Videos passing every filter, search and (unless ``ignore_tab``) the status tab. v1.45.0: with an asset
        picked only its (ticked) linked creators count, and the list comes in the mix order (Mixed / Shuffle /
        By creator, ``_mix_ordered``); ``ignore_creator`` skips the creator / asset filter (dropdown counts).
        v1.46.0: with an asset the rows come from ``_source_pool`` (Excel | Online | Both); online rows have upload
        status "" so upload filters / tabs leave them out, and download status "Pending" (= not downloaded)."""
        query = self.search_text.lower()
        allowed = None if ignore_creator else self._allowed_creator_keys()
        records = []
        for video in (self._source_pool() if pool is None else pool):
            if allowed is not None:
                if handle_key(video.username) not in allowed:
                    continue  # v1.45.0: the picked asset's linked creators (all, several or one)
            elif not ignore_creator and self.selected_creators and video.username not in self.selected_creators:
                continue  # v1.23.0: several ticked creators = their videos together (OR)
            if not matches_main_niche(video, self.filters["niche"]):
                continue  # v1.29: niche filter = DB taxonomy niche (same mapping as the Creators filter)
            if not sub_niche_matches(video, self.filters["sub_niche"]):
                continue
            if self.filters["audio"] != "All" and self.filters["audio"] not in video.audio_types:
                continue
            if self.filters["download"] != "All" and video.download_status != self.filters["download"]:
                continue
            if self.filters["upload"] != "All" and video.upload_status != self.filters["upload"]:
                continue
            if query and not any(
                query in value.lower()
                for value in (video.caption, video.username, video.niche, video.url, *video.sub_niches)
            ):
                continue
            if not ignore_tab:
                if self.active_tab == "Favorites" and not video.favorite:
                    continue
                if self.active_tab == "Music Swap" and not self._in_music_tab(video):
                    continue
                if self.active_tab == "Pending Download" and video.download_status != "Pending":
                    continue
                if self.active_tab in ("Downloading", "Downloaded", "Failed") and video.download_status != self.active_tab:
                    continue
                if self.active_tab == "Pending Upload" and video.upload_status != "Pending":
                    continue
                if self.active_tab in ("Scheduled", "Uploaded") and video.upload_status != self.active_tab:
                    continue
            records.append(video)
        if self.asset_name and not ignore_tab and not ignore_creator:
            records = self._mix_ordered(records)
        return records

    # ------------------------------------------------------------------ v1.45.0 asset mix
    def _allowed_creator_keys(self) -> set[str] | None:
        """Handle keys whose videos may show while an asset is picked (None = no asset: the plain creator filter)."""
        if not self.asset_name:
            return None
        button = self.filter_combos["creator"]
        return {handle_key(name) for name in button.effective_selection()}

    def _mix_ordered(self, records: list[Video]) -> list[Video]:
        if self.mix_mode == BY_CREATOR:
            return by_creator_order(records)
        if self.mix_seed is not None:
            return shuffled_order(records, self.mix_seed)
        return mixed_order(records, self.filter_combos["creator"].usernames())

    def _asset_creator_options(self) -> list[vi.CreatorOption]:
        """The picked asset's linked creators as filter rows, in the asset's order; a linked creator with videos uses
        the videos' spelling of the handle (so its videos match), one without videos is listed with 0."""
        by_key = {handle_key(name): name for name in self._creator_usernames()}
        names = []
        for handle in self.asset_filter.handles():
            name = by_key.get(handle_key(handle), handle)
            if name not in names:
                names.append(name)
        return self._creator_filter_options(names)

    def _asset_creator_counts(self) -> dict[str, int]:
        """Video count per linked creator under the other filters + search (creator selection and tab ignored)."""
        button = self.filter_combos["creator"]
        names = {handle_key(name): name for name in button.usernames()}
        counts = dict.fromkeys(names.values(), 0)
        for video in self._filtered_videos(ignore_tab=True, ignore_creator=True):
            name = names.get(handle_key(video.username))
            if name is not None:
                counts[name] += 1
        return counts

    def set_asset(self, name: str) -> None:
        """Asset filter: "" = All Assets (creator filter lists every creator again); an asset = only its linked
        creators, all picked, in the Mixed / By creator order; the Mixed | By creator toggle + Shuffle show up."""
        if self.asset_filter.asset != name:
            self.asset_filter.blockSignals(True)
            self.asset_filter.set_asset(name)
            self.asset_filter.blockSignals(False)
            name = self.asset_filter.asset
        self.asset_name = name
        self.mix_seed = None
        button = self.filter_combos["creator"]
        button.blockSignals(True)
        if name:
            button.set_asset_scope(self._asset_creator_options())
            button.set_mix_label(CHIP_SUFFIX[self.mix_mode])
            button.set_counts(self._asset_creator_counts())
        else:
            button.clear_asset_scope(self._creator_filter_options(self._creator_usernames()))
            button.set_counts(self._all_creator_counts())
        button.blockSignals(False)
        self.selected_creators = set(button.selected_usernames())
        self.filters["creator"] = self._creator_filter_text()
        self.scrape_chip.set_filter(self.scrape_filter(), self._scrape_filter_is_own())   # v1.47.0
        self._rebuild_online()
        self._request_online()     # v1.46.0: linked creators' profile videos (cache first, background fetch)
        self._sync_mix_controls()
        self.current_page = 1
        self.refresh_all()

    def _sync_mix_controls(self) -> None:
        shown = bool(self.asset_name)
        self.mix_switch.setVisible(shown)
        self.shuffle_button.setVisible(shown)
        self.source_switch.setVisible(shown)              # v1.46.0
        self.source_switch.set_source(self.source_mode)
        self._apply_filter_widths(shown)
        self.mix_switch.set_mode(self.mix_mode)
        self.shuffle_button.setProperty("active", self.mix_seed is not None and self.mix_mode == MIXED)
        self.shuffle_button.style().unpolish(self.shuffle_button)
        self.shuffle_button.style().polish(self.shuffle_button)

    def set_mix_mode(self, mode: str) -> None:
        """Mixed (one grid, creators interleaved / shuffled) or By creator (grouped)."""
        mode = BY_CREATOR if mode == BY_CREATOR else MIXED
        if mode == self.mix_mode:
            self.mix_switch.set_mode(mode)
            return
        self.mix_mode = mode
        self.filter_combos["creator"].set_mix_label(CHIP_SUFFIX[mode])
        self._sync_mix_controls()
        self.current_page = 1
        self.refresh_all()
        self._scroll_to_top()

    def shuffle_mix(self, seed: int | None = None) -> int:
        """Shuffle: Mixed with a new random order (a new seed; the order then stays the same across pages and
        refreshes until Shuffle is pressed again). Returns the seed."""
        if seed is None:
            seed = self.mix_seed
            while seed == self.mix_seed:
                seed = random.randrange(1, 2 ** 31)
        self.mix_seed = int(seed)
        self.mix_mode = MIXED
        self.filter_combos["creator"].set_mix_label(CHIP_SUFFIX[MIXED])
        self._sync_mix_controls()
        self.current_page = 1
        self.refresh_all()
        self._scroll_to_top()
        return self.mix_seed

    # ------------------------------------------------------------------ v1.46.0 Online mix
    # filter-row widths: normal / with an asset picked (Excel|Online|Both + Mixed|By creator + Shuffle also show).
    # Compact keeps the whole row inside the 1400 px viewport of a 1440 px page (test_row_fits_...).
    FILTER_WIDTHS = {False: {"asset": 170, "creator": 185, "niche": 140, "audio": 140, "download": 160, "upload": 145,
                             "source": 150, "mix": 150, "shuffle": 92, "spacing": 8},
                     True: {"asset": 150, "creator": 185, "niche": 112, "audio": 122, "download": 144, "upload": 130,
                            "source": 150, "mix": 140, "shuffle": 86, "spacing": 6}}

    def _apply_filter_widths(self, compact: bool) -> None:
        widths = self.FILTER_WIDTHS[bool(compact)]
        for key, combo in self.filter_combos.items():
            combo.setFixedWidth(widths[key])
        self.source_switch.setFixedWidth(widths["source"])
        self.mix_switch.setFixedWidth(widths["mix"])
        self.shuffle_button.setFixedWidth(widths["shuffle"])
        self.filter_layout.setSpacing(widths["spacing"])

    def _source_pool(self) -> list[Video]:
        """Rows the filters run over: no asset = the library as before; with an asset Excel | Online | Both."""
        if not self.asset_name:
            return self.videos
        pool: list[Video] = []
        if self.source_mode != SOURCE_ONLINE:
            pool.extend(self.videos)
        if self.source_mode != SOURCE_EXCEL:
            pool.extend(self.online_videos)
        return pool

    def set_source_mode(self, mode: str) -> None:
        """Excel (library only) | Online (profile videos only) | Both (default)."""
        mode = mode if mode in (SOURCE_EXCEL, SOURCE_ONLINE, SOURCE_BOTH) else SOURCE_BOTH
        self.source_switch.set_source(mode)
        if mode == self.source_mode:
            return
        self.source_mode = mode
        self._request_online()
        self.current_page = 1
        self.refresh_all()
        self._scroll_to_top()

    def _creator_record(self, handle: str):
        """Saved creator (creators.db) of a linked handle, else the built-in demo creator, else None."""
        key = handle_key(handle)
        for creator in self._saved_creators():
            if handle_key(creator.username) == key:
                return creator
        for name, creator in demo_video_creators().items():
            if handle_key(name) == key:
                return creator
        return None

    def _online_targets(self) -> list[ov.OnlineTarget]:
        return [ov.target_for(name, self._creator_record(name))
                for name in self.filter_combos["creator"].usernames()]

    def _request_online(self, force: bool = False) -> int:
        """Ask for the linked creators' profile videos (only with an asset picked and Online / Both)."""
        if not self.asset_name or self.source_mode == SOURCE_EXCEL or not self.online.enabled:
            return 0
        return self.online.request(self._online_targets(), force=force)

    # ------------------------------------------------------------------ v1.47.0 scrape filter / Full scrape / Stop
    def scrape_filter(self) -> sf.ScrapeFilter:
        """The filter the Online mix uses now: this session's Apply, else the asset's own filter, else the default."""
        if self._session_filter is not None:
            return self._session_filter
        return sf.filter_for_asset(self.asset_name)

    def _scrape_filter_is_own(self) -> bool:
        return self._session_filter is None and bool(self.asset_name) and sf.per_asset_enabled() and \
            sf.asset_override(self.asset_name) is not None

    def open_scrape_filter(self) -> None:
        note = "" if sf.per_asset_enabled() else "Per-asset filters are off (Settings > Scraping): Apply is used " \
                                                 "until the app closes; Save as default keeps it."
        self.scrape_popover.open_for(self.scrape_chip, self.scrape_filter(), note)

    def apply_scrape_filter(self, flt: sf.ScrapeFilter) -> None:
        """Apply: the picked asset's own filter (per-asset override on), else this session's filter. Stored rows are
        re-filtered at once; only a filter they cannot answer scrapes again."""
        flt = flt.normalized()
        if self.asset_name and sf.per_asset_enabled():
            sf.set_asset_filter(self.asset_name, flt)
            self._session_filter = None
        else:
            self._session_filter = flt
        self._scrape_filter_changed()

    def save_default_scrape_filter(self, flt: sf.ScrapeFilter) -> None:
        """Save as default: the global default (Settings > Scraping); this asset follows it (its own filter dropped)."""
        sf.save_default_filter(flt.normalized())
        if self.asset_name:
            sf.set_asset_filter(self.asset_name, None)
        self._session_filter = None
        self._scrape_filter_changed()

    def _scrape_filter_changed(self) -> None:
        self.scrape_chip.set_filter(self.scrape_filter(), self._scrape_filter_is_own())
        self._request_online()
        self.current_page = 1
        self.refresh_all()

    def _target_of(self, handle: str) -> ov.OnlineTarget:
        return ov.target_for(handle, self._creator_record(handle))

    def full_scrape(self, handle: str) -> bool:
        """Dropdown "Full scrape": the creator's whole profile (stored; the filter then applies to it)."""
        if not self.asset_name or not self.online.enabled:
            return False
        started = self.online.full_scrape(self._target_of(handle))
        if started and self.source_mode == SOURCE_EXCEL:
            self.set_source_mode(SOURCE_BOTH)
        self.refresh_all()
        return started

    def retry_scrape(self, handle: str) -> int:
        if not self.asset_name or not self.online.enabled:
            return 0
        started = self.online.retry(self._target_of(handle))
        self.refresh_all()
        return started

    def stop_scrapes(self) -> int:
        """Footer "Stop": running scrapes stop and keep what they found (Clipro rule)."""
        return self.online.stop()

    def _scrape_progress(self, _key: str = "") -> None:
        """Live counts while scraping: dropdown rows + footer and the strip text (no grid rebuild)."""
        self._push_scrape_status()
        self._refresh_online_strip()

    def _push_scrape_status(self) -> None:
        button = self.filter_combos["creator"]
        if not self.asset_name or not self.online.enabled or self.source_mode == SOURCE_EXCEL:
            button.set_scrape_status({}, None)
            return
        status = {name: self.online.status(name) for name in button.usernames()}
        summary = self.online.batch_summary()
        button.set_scrape_status(status, summary if summary["running"] else None)

    def refresh_online(self) -> int:
        """"Refresh online": read every linked creator's profile again (cache skipped)."""
        started = self._request_online(force=True)
        self.refresh_all()
        return started

    def _online_changed(self, _key: str = "") -> None:
        self._rebuild_online()
        self._schedule_refresh()

    def _online_stats_changed(self, key: str = "") -> None:
        """v1.51.0: a video's views / likes arrived (or the stats pass ended): cards + List View update (debounced)."""
        if key:
            self._rebuild_online()
            self._schedule_refresh()
        else:
            self._refresh_online_strip()

    def _visible_online_keys(self) -> set[str]:
        """Video keys of the online cards on the current page (the stats pass reads these first)."""
        keys = set()
        for video in self.page_records:
            meta = self._online_meta.get(video.identifier)
            if meta is not None:
                keys.add(meta.key)
        return keys

    def flush_online(self, ms: int = 10000) -> None:
        """Tests / scripts: wait for the running profile fetches, then rebuild and refresh at once."""
        self.online.wait(ms)
        self._rebuild_online()
        self.refresh_all()

    def _library_keys(self) -> set[str]:
        """Duplicate keys (video id / URL) of every library + demo row (dedupe of online videos)."""
        stamp = (id(self.videos), len(self.videos))
        if self._library_keys_cache is None or self._library_keys_cache[:2] != stamp:
            keys = {video_key(video.url) for video in self.videos if video.url}
            self._library_keys_cache = (*stamp, keys)
        return self._library_keys_cache[2]

    def _online_id(self, key: str) -> int:
        identifier = self._online_ids.get(key)
        if identifier is None:
            identifier = ONLINE_ID_BASE + len(self._online_ids) + 1
            self._online_ids[key] = identifier
        return identifier

    def _rebuild_online(self) -> None:
        """Online rows of the picked asset's linked creators; a video already in the library (same id / URL) is
        left out so it shows only once, as its Excel card."""
        self.online_videos = []
        self._online_by_id = {}
        self._online_meta = {}
        if not self.asset_name:
            return
        library = self._library_keys()
        for name in self.filter_combos["creator"].usernames():
            items = self.online.videos(name)
            if not items:
                continue
            creator = self._creator_record(name) or creator_for(name)
            for item in items:
                if item.key in library or video_key(item.url) in library:
                    continue
                identifier = self._online_id(item.key)
                if identifier in self._online_by_id:
                    continue
                video = Video(
                    identifier=identifier, caption=item.title or item.url, username=name,
                    niche=getattr(creator, "niche", "") or "", sub_niches=tuple(getattr(creator, "sub_niches", ()) or ()),
                    audio_types=tuple(getattr(creator, "audio_types", ()) or ()),
                    platform=ov.PLATFORM_LABELS.get(item.platform, item.platform.title()),
                    country=getattr(creator, "country", "") or "", views=ov.format_count(item.views),
                    likes=ov.format_count(item.likes), url=item.url, download_status="Pending", upload_status="",
                    date_added=item.published, thumbnail=int(getattr(creator, "avatar", 0) or 0),
                    duration="", photo_path=getattr(creator, "photo_path", "") or "",
                    thumbnail_url=item.thumbnail_url, source="online")
                self.online_videos.append(video)
                self._online_by_id[identifier] = video
                self._online_meta[identifier] = item

    def _skeleton_videos(self) -> list[Video]:
        """Grid placeholders for linked creators whose profile is still loading (page 1, not counted)."""
        if not self.asset_name or self.source_mode == SOURCE_EXCEL or self.view_mode != "grid":
            return []
        allowed = self._allowed_creator_keys() or set()
        names = [name for name in self.filter_combos["creator"].usernames()
                 if handle_key(name) in allowed and self.online.state(name) == "loading"]
        rows = []
        for index, name in enumerate(names[:MAX_SKELETONS]):
            creator = self._creator_record(name) or creator_for(name)
            rows.append(Video(identifier=SKELETON_ID_BASE - index, caption="Loading from profile…", username=name,
                              niche="", sub_niches=(), audio_types=(),
                              platform=canonical_platform(getattr(creator, "platform", ""),
                                                          getattr(creator, "profile_url", "")),
                              country="", views="", likes="", url="", download_status="Pending", upload_status="",
                              date_added="", thumbnail=int(getattr(creator, "avatar", 0) or 0), duration="",
                              import_state="loading", source="online"))
        return rows

    def _table_records(self) -> list[Video]:
        return [video for video in self.page_records if video.import_state != "loading"]

    def _asset_source_counts(self) -> dict[str, tuple[int, int | None, str]]:
        """Creator dropdown tags "Excel N · Online N" (other filters + search applied; tab / creator ticks not)."""
        if not self.asset_name or not self.online.enabled:
            return {}
        button = self.filter_combos["creator"]
        names = {handle_key(name): name for name in button.usernames()}
        excel = dict.fromkeys(names.values(), 0)
        online = dict.fromkeys(names.values(), 0)
        for target, pool in ((excel, self.videos), (online, self.online_videos)):
            for video in self._filtered_videos(ignore_tab=True, ignore_creator=True, pool=pool):
                name = names.get(handle_key(video.username))
                if name is not None:
                    target[name] += 1
        result = {}
        for name in names.values():
            state = self.online.state(name)
            tag = state if state in ("loading", "error") else "ok"
            result[name] = (excel[name], online[name] if tag == "ok" else None, tag)
        return result

    def _refresh_online_strip(self) -> None:
        names = self.filter_combos["creator"].usernames() if self.asset_name else []
        if not names or self.source_mode == SOURCE_EXCEL or not self.online.enabled:
            self.online_strip.setVisible(False)
            self.online_spinner.clock.set_running(False)
            return
        loading = [name for name in names if self.online.state(name) == "loading"]
        errors = [(name, self.online.error(name)) for name in names if self.online.state(name) == "error"]
        keys = {handle_key(name) for name in names}
        shown = [video for video in self.online_videos if handle_key(video.username) in keys]
        with_online = len({handle_key(video.username) for video in shown})
        excel_keys = {handle_key(video.username) for video in self.videos} & keys
        # v1.47.0: the strip stays while an asset's online mix is on, so the Scrape filter chip is always reachable

        def plural(count: int, word: str) -> str:
            return f"{count} {word}{'' if count == 1 else 's'}"

        if loading:
            text = f"Online: {plural(len(loading), 'creator')} loading from profile…"
            summary = self.online.batch_summary()
            if summary["found"]:
                text += f"  {summary['found']} found · {summary['matched']} matched"
        else:
            text = f"Online: {plural(len(shown), 'video')} from {plural(with_online, 'creator')}"
            if self.online.stats_pending():    # v1.51.0 per-video views / likes still arriving
                text += " · updating stats…"
        self.online_label.setText(text)
        self.online_excel_label.setText(f"·  {plural(len(excel_keys), 'creator')} from Excel")
        if errors:
            first, reason = errors[0]
            short = reason if len(reason) <= 90 else reason[:88].rstrip() + "…"
            self.online_error_label.setText(f"·  {first}: {short}" if len(errors) == 1
                                            else f"·  {len(errors)} creators failed")
            self.online_error_label.setToolTip("\n".join(f"{name}: {reason}" for name, reason in errors))
        else:
            self.online_error_label.setText("")
            self.online_error_label.setToolTip("")
        self.online_error_label.setVisible(bool(errors))
        self.online_spinner.setVisible(bool(loading))
        self.online_spinner.clock.set_running(bool(loading))
        self.online_globe.setVisible(not loading)
        self.online_strip.setVisible(True)

    def online_strip_text(self) -> str:
        """Tests: the strip's visible text."""
        parts = [self.online_label.text(), self.online_excel_label.text()]
        if self.online_error_label.isVisibleTo(self.online_strip):
            parts.append(self.online_error_label.text())
        return " ".join(part for part in parts if part)

    def _materialize_online(self, identifiers) -> list[int]:
        """Add online cards to the library (library_store, like "+ Add Video" does) -> their new identifiers.
        A URL already saved meanwhile reuses that row. Other identifiers are returned unchanged."""
        identifiers = list(identifiers)
        online = [identifier for identifier in identifiers if identifier in self._online_by_id]
        if not online:
            return identifiers
        from app.storage.library_store import VideoRecord

        store = library_store()
        try:
            existing = {video_key(record.url): record.id for record in store.list_videos() if record.url}
        except Exception:  # noqa: BLE001
            existing = {}
        saved: dict[int, int] = {}
        added = 0
        for identifier in online:
            video = self._online_by_id[identifier]
            meta = self._online_meta.get(identifier)
            key = video_key(video.url)
            record_id = existing.get(key)
            if record_id is None:
                try:
                    record = store.add_video(VideoRecord(
                        creator_username=display_username(video.username), platform=video.platform,
                        title=video.caption or video.url, url=video.url,
                        thumbnail_url=video.thumbnail_url, views=(meta.views or 0) if meta else 0,
                        likes=(meta.likes or 0) if meta else 0, niche=video.niche,
                        published_date=meta.published if meta else "", asset_name=self.asset_name,
                        notes="Added from the creator's profile (Video Manager Online mix)"))
                except Exception:  # noqa: BLE001
                    continue
                record_id = record.id
                existing[key] = record_id
                added += 1
            saved[identifier] = SAVED_VIDEO_OFFSET + int(record_id)
        if added:
            try:
                store.log_sync("Videos", f"{added} online video{'s' if added != 1 else ''} added to the library"
                                         f"{' (' + self.asset_name + ')' if self.asset_name else ''}")
            except Exception:  # noqa: BLE001
                pass
        for old, new in saved.items():
            if old in self.table.checked_ids:
                self.table.checked_ids.discard(old)
                self.table.checked_ids.add(new)
        self.reload_saved_videos()
        return [saved.get(identifier, identifier) for identifier in identifiers]

    def add_to_library(self, identifier: int) -> int | None:
        """⋮ > "Add to library": the online card becomes a library (Excel) card (Pending download)."""
        if identifier not in self._online_by_id:
            return None
        new = self._materialize_online([identifier])[0]
        if new in self._online_by_id:
            self.show_toast("Could not add this video to the library.", "error")
            return None
        self.show_toast("Added to the library - it now shows as an Excel card.")
        return new

    def _scroll_to_top(self) -> None:
        self.table.verticalScrollBar().setValue(0)
        self.grid.set_scroll_value(0)

    def _asset_links_changed(self, *_args) -> None:
        """Links changed on My Assets / Creators: the picked asset's creator list follows (ticks kept)."""
        self.asset_filter.reload()
        if not self.asset_name:
            return
        if self.asset_filter.link(self.asset_name) is None:
            self.set_asset("")
            return
        self.refresh_creator_filter()
        self._rebuild_online()
        self._request_online()
        self.refresh_all()

    def refresh_status_counts(self) -> None:
        records = self._filtered_videos(ignore_tab=True)
        counts = {
            "All Videos": len(records),
            "Pending Download": sum(video.download_status == "Pending" for video in records),
            "Downloading": sum(video.download_status == "Downloading" for video in records),
            "Downloaded": sum(video.download_status == "Downloaded" for video in records),
            "Failed": sum(video.download_status == "Failed" for video in records),
            "Pending Upload": sum(video.upload_status == "Pending" for video in records),
            "Scheduled": sum(video.upload_status == "Scheduled" for video in records),
            "Uploaded": sum(video.upload_status == "Uploaded" for video in records),
            "Favorites": sum(video.favorite for video in records),
            "Music Swap": sum(self._in_music_tab(video) for video in records),
        }
        for label, button in self.status_buttons.items():
            button.setText(f"{label} ({counts[label]})")

    def refresh_all(self) -> None:
        if self.asset_name:   # v1.45.0: the asset's creator rows show their video counts under the other filters
            self.filter_combos["creator"].set_counts(self._asset_creator_counts())
        else:                 # v1.48.1: every creator with its video count (0 = muted)
            self.filter_combos["creator"].set_counts(self._all_creator_counts())
        self.filter_combos["creator"].set_source_counts(self._asset_source_counts())   # v1.46.0
        self._push_scrape_status()   # v1.47.0 dropdown scrape status / Full scrape / footer
        self._refresh_online_strip()
        self.refresh_status_counts()
        filtered = self._filtered_videos()
        total_pages = max(1, ceil(len(filtered) / self.rows_per_page))
        self.current_page = min(self.current_page, total_pages)
        start = (self.current_page - 1) * self.rows_per_page
        ordered, extra = self._with_imports(filtered)
        # v1.36.0: this session's clipboard imports sit on top of page 1 (fetching / failed placeholders are extra
        # rows that are not counted until they are saved)
        first = start if self.current_page == 1 else start + extra
        last = start + self.rows_per_page + extra
        self.page_records = ordered[first:last]
        if self.asset_name:   # v1.46.0 Online mix: "Excel" / "Online" badges + skeletons of loading creators
            self.page_records = [video if video.source else replace(video, source="excel")
                                 for video in self.page_records]
            if self.current_page == 1:
                self.page_records.extend(self._skeleton_videos())
        self._page_start = start
        self._show_page_records()
        self.refresh_details(filtered)
        self.refresh_pagination(len(filtered), start, total_pages)
        self.update_bulk_bar()

    # ------------------------------------------------------------------ v1.36.0 clipboard import
    def _with_imports(self, filtered: list[Video]) -> tuple[list[Video], int]:
        """(rows in display order, number of extra rows on page 1). Clipboard imports of this session come first in
        their own order: fetching / failed ones as placeholder rows, Ready ones as their saved video (Ready badge),
        so a card keeps its place when it turns Ready."""
        items = self.clipboard_import.items
        if not items:
            return filtered, 0
        by_saved = {video.saved_id: video for video in self.videos if video.saved_id is not None}
        listed = {video.identifier for video in filtered}
        top: list[Video] = []
        used: set[int] = set()
        extra = 0
        for item in items:
            if item.state == READY:
                video = by_saved.get(item.saved_id)
                if video is None or video.identifier in used:
                    continue
                used.add(video.identifier)
                extra += video.identifier not in listed
                top.append(replace(video, import_state=READY,
                                   views=self._import_count(item.views, video.views),
                                   likes=self._import_count(item.likes, video.likes)))
            else:
                top.append(self._placeholder_video(item))
                extra += 1
        return top + [video for video in filtered if video.identifier not in used], extra

    @staticmethod
    def _import_count(value: int | None, fallback: str) -> str:
        return "—" if value is None else (vi.format_count(value) or fallback)

    @staticmethod
    def _placeholder_video(item: ImportItem) -> Video:
        """A fetching / failed clipboard import as a row: no media, "—" counts, actions disabled."""
        return Video(identifier=item.identifier, caption=item.url, username="", niche="", sub_niches=(),
                     audio_types=(), platform=item.platform_label, country="", views="—", likes="—", url=item.url,
                     download_status="Pending", upload_status="Pending", date_added="", thumbnail=0, duration="",
                     import_state=item.state, import_error=item.error)

    def import_from_clipboard(self, text: str | None = None) -> ImportResult:
        """"+ Add Video": read the clipboard ONCE and import every new supported video link (Instagram, TikTok,
        YouTube, Facebook). Invalid links are skipped; links already in the library or already fetching are not added
        again. Each new link shows at once as a "Fetching..." card / row on top of page 1 and turns Ready (saved to
        library_store) or Failed (reason + Retry). ``text`` overrides the clipboard (tests / scripts)."""
        if text is None:
            clipboard = QGuiApplication.clipboard() if QGuiApplication.instance() else None
            text = clipboard.text() if clipboard is not None else ""
        result = self.clipboard_import.import_text(text)
        if result.added and self.current_page != 1:
            self.current_page = 1
            self.refresh_all()
            self.grid.set_scroll_value(0)
            self.table.verticalScrollBar().setValue(0)
        elif result.added:
            self.grid.set_scroll_value(0)
            self.table.verticalScrollBar().setValue(0)
        message = result.message()
        if message:
            self.show_toast(message, "info" if result.added else "error")
        return result

    def retry_import(self, identifier: int) -> bool:
        return self.clipboard_import.retry(identifier)

    def _import_changed(self) -> None:
        if self._import_reload:
            self._import_reload = False
            self.reload_saved_videos()   # totals, status chip counts and pagination follow the new library row
        else:
            self.refresh_all()

    def _import_saved(self, _item) -> None:
        self._import_reload = True       # the "changed" signal that follows reloads the saved videos once

    def import_card(self, identifier: int):
        """Grid card of a clipboard import (its ``ImportItem.identifier``): the placeholder card while fetching /
        failed, the saved video's card once Ready. None when it is not on the current page."""
        item = self.clipboard_import.item(identifier)
        if item is None:
            return None
        for card in self.grid.visible_cards():
            video = card.video
            if video is None:
                continue
            if (item.state == READY and video.saved_id is not None and video.saved_id == item.saved_id) or \
                    (item.state != READY and video.identifier == item.identifier):
                return card
        return None

    def import_row(self, identifier: int) -> int:
        """List View row index of a clipboard import (-1 when not on the current page)."""
        item = self.clipboard_import.item(identifier)
        if item is None:
            return -1
        for row, video in enumerate(self.page_records):
            if (item.state == READY and video.saved_id is not None and video.saved_id == item.saved_id) or \
                    (item.state != READY and video.identifier == item.identifier):
                return row
        return -1

    def eventFilter(self, obj, event) -> bool:  # noqa: N802 - Qt name
        if obj is getattr(self, "add_button", None):
            kind = event.type()
            if kind == QEvent.Type.ToolTip:
                self.show_add_tooltip()
                return True
            if kind in (QEvent.Type.Leave, QEvent.Type.MouseButtonPress, QEvent.Type.Hide):
                if hasattr(self, "add_tooltip"):
                    self.add_tooltip.hide()
        return super().eventFilter(obj, event)

    def show_add_tooltip(self) -> None:
        """The "+ Add Video" hint as a light chip under the button (owner mockup)."""
        tip = self.add_tooltip
        tip.setText(self.add_button.toolTip())
        tip.adjustSize()
        bottom = self.add_button.mapTo(self, self.add_button.rect().bottomLeft())
        x = bottom.x() + (self.add_button.width() - tip.width()) // 2
        tip.move(max(0, min(x, self.width() - tip.width() - 4)), bottom.y() + ui_scale.px(6))
        tip.show()
        tip.raise_()

    def _build_toast(self) -> None:
        self.add_tooltip = QLabel(self)
        self.add_tooltip.setObjectName("AddVideoTooltip")
        self.add_tooltip.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.add_tooltip.hide()
        self.toast = QLabel(self)
        self.toast.setObjectName("VideoImportToast")
        self.toast.setWordWrap(True)
        self.toast.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.toast.hide()
        self._toast_timer = QTimer(self)
        self._toast_timer.setSingleShot(True)
        self._toast_timer.timeout.connect(self.toast.hide)

    def show_toast(self, text: str, kind: str = "info") -> None:
        """Short message that floats under the header and hides itself after ~3 s."""
        self.last_toast_text = text
        self.toast.setProperty("kind", kind)
        self.toast.style().unpolish(self.toast)
        self.toast.style().polish(self.toast)
        self.toast.setText(text)
        self._place_toast()
        self.toast.show()
        self.toast.raise_()
        self._toast_timer.start(TOAST_MS)

    def _place_toast(self) -> None:
        width = min(ui_scale.px(420), max(ui_scale.px(220), self.width() - ui_scale.px(40)))
        self.toast.setFixedWidth(width)
        self.toast.adjustSize()
        anchor = self.add_button.mapTo(self, self.add_button.rect().bottomRight()) if self.add_button.isVisible() \
            else None
        x = (anchor.x() - width) if anchor is not None else (self.width() - width) // 2
        y = (anchor.y() + ui_scale.px(8)) if anchor is not None else ui_scale.px(70)
        self.toast.move(max(ui_scale.px(20), min(x, self.width() - width - ui_scale.px(20))), y)

    def _show_page_records(self) -> None:
        """v1.32.0: only the visible view builds its widgets; the other one is rebuilt when the user switches."""
        start = getattr(self, "_page_start", 0)
        # v1.46.2 real data only: an empty library says so instead of blaming the search / filters
        self.grid.empty_label.setText("No videos yet. Add videos with + Add Video or import them in Excel Sync."
                                      if not self.videos else "No videos match the current search and filters.")
        if self.view_mode == "grid":
            self.grid.set_videos(self.page_records)
            self._decorate_cards()
            self.table.videos = self._table_records()     # same rows (data) for the table's signals / tests
            self.table._start_index = start
            self._grid_stale, self._table_stale = False, True
        else:
            self.table.set_videos(self._table_records(), start)
            self._grid_stale, self._table_stale = True, False

    def set_view_mode(self, mode: str) -> None:
        """Grid (Reels cards) or List (table). Search, filters, status tab, page, rows per page, the selected
        video and ticked rows are page state, so they are kept."""
        mode = "list" if mode == "list" else "grid"
        self.view_switch.set_mode(mode)
        if mode == self.view_mode:
            return
        self.view_mode = mode
        save_view_mode(mode)
        start = getattr(self, "_page_start", 0)
        if mode == "list":
            if getattr(self, "_details_hidden_for_grid", False):
                self._details_hidden_for_grid = False
                if self.selected_video_id is not None and self._video(self.selected_video_id) is not None:
                    self.details_scroll.show()
                    self.refresh_details()
                    self._apply_layout(self.width())
            if self._table_stale:
                self.table.set_videos(self._table_records(), start)
                self._table_stale = False
            self.view_stack.setCurrentWidget(self.table)
            row = next((i for i, video in enumerate(self.table.videos) if video.identifier == self.selected_video_id), -1)
            if row >= 0 and not self.details_scroll.isHidden():
                self.table.selectRow(row)
        else:
            if not self.details_scroll.isHidden() or not self.focus_preview.isHidden():
                # v1.33.0: Video Details is List View only - hide it (selection kept; List View shows it again)
                self.focus_preview.stop()
                self.details.preview.stop()
                self.details_scroll.hide()
                self.focus_preview.hide()
                self._details_hidden_for_grid = True
                self._grid_scroll_before_details = None
                self._apply_layout(self.width())
            if self._grid_stale:
                self.grid.set_videos(self.page_records)
                self._decorate_cards()
                self._grid_stale = False
            self.view_stack.setCurrentWidget(self.grid)
        self._update_back_text()
        self.update_bulk_bar()

    def _update_back_text(self) -> None:
        self.details.back_button.setText("  Back to Grid" if self.view_mode == "grid" else "  Back to List")

    def show_row_menu(self, identifier: int, anchor: QWidget) -> None:
        """Reels card 3-dots: the table's own row menu (same actions -> same handlers)."""
        menu = self.table.row_menu(identifier, anchor, self._video(identifier))
        self.last_row_menu = menu
        menu.popup(anchor.mapToGlobal(anchor.rect().bottomLeft()))

    def toggle_favorite(self, identifier: int) -> None:
        """v1.32.0: Favorite star (card) / row menu Add to - Remove from Favorites; saved videos keep it.
        v1.46.0: an online card is added to the library first (a favorite needs a library row)."""
        if identifier in self._online_by_id:
            identifier = self._materialize_online([identifier])[0]
            if identifier in self._online_by_id:
                return
        video = self._video(identifier)
        if video is None:
            return
        updated = replace(video, favorite=not video.favorite)
        self.videos = [updated if item.identifier == identifier else item for item in self.videos]
        if updated.saved_id is not None:
            try:
                library_store().update_video(updated.saved_id, favorite=int(updated.favorite))
            except Exception:  # noqa: BLE001
                pass
        self.refresh_all()

    def refresh_details(self, filtered: list[Video] | None = None) -> None:
        records = self._filtered_videos() if filtered is None else filtered
        identifiers = {video.identifier for video in records}
        if self.selected_video_id not in identifiers:
            details_open = not self.details_scroll.isHidden() or not self.focus_preview.isHidden()
            self.selected_video_id = records[0].identifier if records and details_open else None
        self.details.set_video(self._video(self.selected_video_id) if self.selected_video_id is not None else None)

    def refresh_pagination(self, total: int, start: int, total_pages: int) -> None:
        """v1.35.0: the compact footer (summary, page numbers, last page, arrows) from the FILTERED count."""
        self.pagination.set_state(total, self.current_page, self.rows_per_page)

    @staticmethod
    def page_numbers(current: int, total: int) -> list[int | None]:
        """1 … 4 5 6 … 69 (None = gap). Up to 7 pages are all listed. (v1.23.0: shared app.widgets.pagination.)"""
        return shared_page_numbers(current, total)

    def set_search(self, text: str) -> None:
        self.search_text = text.strip()
        self.current_page = 1
        self.refresh_all()

    def set_filter(self, key: str, text: str) -> None:
        value = "All" if text.startswith("All ") else text
        if key == "sub_niche":
            # v1.27.0: a sub-niche always brings its niche (the cascade menu shows both; no separate combo since v1.45)
            niche = group_for_sub_niche(value) or self.filters["niche"] if value != "All" else self.filters["niche"]
            self.set_niche_selection(niche, value)
            return
        self.filters[key] = value
        self.current_page = 1
        self.refresh_all()

    def set_niche_selection(self, niche: str, sub_niche: str = "All") -> None:
        """v1.27.0: niche + sub-niche from the cascade menu (v1.45.0: the All Sub-Niches combo is gone)."""
        button = self.filter_combos["niche"]
        button.blockSignals(True)
        button.set_selection(niche, sub_niche)
        button.blockSignals(False)
        self.filters["niche"], self.filters["sub_niche"] = button.niche, button.sub_niche
        self.current_page = 1
        self.refresh_all()

    def set_creator_filter(self, usernames) -> None:
        """v1.23.0: ticked creators from the "All Creators" dropdown ([] = All Creators; with an asset picked
        [] = every linked creator)."""
        self.selected_creators = set(usernames)
        self.filters["creator"] = self._creator_filter_text()
        self.current_page = 1
        self.refresh_all()

    def _creator_filter_text(self) -> str:
        names = sorted(self.selected_creators)
        return "All" if not names else names[0] if len(names) == 1 else ", ".join(names)

    def set_status_tab(self, label: str) -> None:
        self.active_tab = label
        self.status_buttons[label].setChecked(True)
        self.current_page = 1
        self.refresh_all()

    def clear_filters(self) -> None:
        self.search.blockSignals(True)
        self.search.clear()
        self.search.blockSignals(False)
        self.search_text = ""
        for combo in self.filter_combos.values():
            combo.blockSignals(True)
            combo.setCurrentIndex(0)
            combo.blockSignals(False)
        for key in self.filters:
            self.filters[key] = "All"
        # v1.45.0: asset, its creators, Mixed / By creator and the Shuffle order reset too
        self.asset_name = ""
        self.mix_mode = MIXED
        self.mix_seed = None
        self.source_mode = SOURCE_BOTH          # v1.46.0: Excel | Online | Both back to Both
        self._rebuild_online()
        creator = self.filter_combos["creator"]
        creator.blockSignals(True)
        creator.set_mix_label(CHIP_SUFFIX[MIXED])
        if creator.scoped:
            creator.clear_asset_scope(self._creator_filter_options(self._creator_usernames()))
        creator.blockSignals(False)
        self._sync_mix_controls()
        self.selected_creators = set()
        self.active_tab = "All Videos"
        self.status_buttons["All Videos"].setChecked(True)
        self.current_page = 1
        self.refresh_all()

    def toggle_filters(self, visible: bool) -> None:
        self.filter_scroll.setVisible(visible)

    def go_to_page(self, page: int) -> None:
        total_pages = max(1, ceil(len(self._filtered_videos()) / self.rows_per_page))
        page = max(1, min(page, total_pages))
        if page == self.current_page:
            return
        self.current_page = page
        self.refresh_all()
        self.table.verticalScrollBar().setValue(0)
        self.grid.set_scroll_value(0)

    def set_rows_per_page(self, value) -> None:
        """Page size from the "10 / page" selector (int) or legacy text ("20" / "20 / page")."""
        size = int(str(value).split("/")[0].strip()) if not isinstance(value, int) else value
        if size <= 0:
            return
        self.rows_per_page = size
        if self.pagination.page_size() != size:
            self.pagination.set_page_size(size, emit=False)
        self.current_page = 1
        self.refresh_all()

    def show_focus_preview(self, identifier: int) -> None:
        video = self._video(identifier)
        if video is None:
            return
        self.selected_video_id = identifier
        self.details.preview.stop()
        self.details_scroll.hide()
        self.focus_preview.show()
        self.focus_preview.play(video.platform, video.url)
        self._apply_layout(self.width())

    def show_video_details(self) -> None:
        self.focus_preview.stop()
        self.details_scroll.show()
        self._apply_layout(self.width())

    def play_video(self, identifier: int) -> None:
        """v1.24.0: row Play button / thumbnail Play icon -> select the row and play it inside Video Details."""
        if self._video(identifier) is None:
            return
        self.select_video(identifier)
        if self.details.video is not None and self.details.video.identifier == identifier:
            self.details.play_inline()

    def show_saved_video(self, saved_id: int, play: bool = True) -> bool:
        """v1.41.0 Reports > Top 5 Videos > Link: show a saved video here - List View (where Video Details lives), on
        the page that holds it (filters / search / tab cleared when they hide it), the row selected, its details open
        and, with ``play``, playing in the in-app player. Returns False when the video is not saved (any more)."""
        identifier = SAVED_VIDEO_OFFSET + int(saved_id)
        if self._video(identifier) is None:
            self.reload_saved_videos()   # saved after this page was built
        if self._video(identifier) is None:
            return False
        if all(video.identifier != identifier for video in self._filtered_videos()):
            self.clear_filters()
        self.set_view_mode("list")
        filtered = self._filtered_videos()
        position = next((i for i, video in enumerate(filtered) if video.identifier == identifier), 0)
        target_page = position // max(1, self.rows_per_page) + 1
        if target_page != self.current_page:
            self.current_page = target_page
            self.refresh_all()
        self.select_video(identifier)
        row = next((i for i, video in enumerate(self.table.videos) if video.identifier == identifier), -1)
        if row >= 0:
            self.table.selectRow(row)
            self.table.scrollTo(self.table.model().index(row, 0))
        if play and self.details.video is not None and self.details.video.identifier == identifier:
            # after the page switch has put the player on screen (WebView2 must not start on a hidden widget)
            QTimer.singleShot(0, lambda: self._play_if_shown(identifier))
        return True

    def _play_if_shown(self, identifier: int) -> None:
        if self.isVisible() and self.details.video is not None and self.details.video.identifier == identifier:
            self.details.play_inline()

    def _remember_grid_scroll(self) -> None:
        if self.details_scroll.isHidden() and self.focus_preview.isHidden():
            self._grid_scroll_before_details = self.grid.scroll_value()

    def select_video(self, identifier: int) -> None:
        self._remember_grid_scroll()
        self.show_video_details()
        self.selected_video_id = identifier
        self.details_scroll.setVisible(True)
        self.refresh_details()
        self.details_scroll.verticalScrollBar().setValue(0)
        self._apply_layout(self.width())

    def clear_selection(self) -> None:
        self._details_hidden_for_grid = False
        self.focus_preview.stop()
        self.details.preview.stop()
        self.selected_video_id = None
        self.details_scroll.hide()
        self.focus_preview.hide()
        self.refresh_details()
        self._apply_layout(self.width())
        self._restore_grid_scroll()

    def _restore_grid_scroll(self) -> None:
        """v1.32.0: closing Video Details gives the grid its columns back and its previous scroll position."""
        value = self._grid_scroll_before_details
        self._grid_scroll_before_details = None
        if value is None:
            return
        self.grid.relayout()
        self.grid.set_scroll_value(value)
        QTimer.singleShot(0, lambda v=value: self.grid.set_scroll_value(v))

    def update_bulk_bar(self) -> None:
        count = len(self.table.checked_ids)
        self.bulk_label.setText(f"{count} selected")
        self.bulk_bar.setVisible(count > 0)

    def table_clear_checked(self) -> None:
        self.table.clear_checked()

    def _replace_video(self, updated: Video) -> None:
        self.videos = [updated if video.identifier == updated.identifier else video for video in self.videos]
        self._persist(updated)

    # ------------------------------------------------------------------ v1.44.0 real downloads
    def _asset_for_video(self, video: Video) -> str:
        """Asset a video's file belongs to: the asset folder of its file, else the DB value, else its only link."""
        if video.local_path:
            folder = Path(video.local_path).parent
            if download_paths.is_in_uploaded(video.local_path):
                folder = folder.parent
            master = Path(download_settings.master_folder())
            try:
                relative = folder.relative_to(master)
                if relative.parts and relative.parts[0] != download_paths.UNASSIGNED:
                    return relative.parts[0]
                if relative.parts:
                    return ""
            except ValueError:
                pass
        if video.saved_id is not None:
            try:
                record = library_store().get_video(video.saved_id)
                if record is not None and record.asset_name:
                    return record.asset_name
            except Exception:  # noqa: BLE001
                pass
        names = linked_asset_names(video.username)
        return names[0] if len(names) == 1 else ""

    @staticmethod
    def _in_master(path: str) -> bool:
        """Only files CMP downloaded into the master folder are moved (older files elsewhere stay put)."""
        try:
            Path(path).resolve().relative_to(Path(download_settings.master_folder()).resolve())
        except (ValueError, OSError):
            return False
        return True

    def _set_videos_state(self, changes: dict[int, Video]) -> None:
        if changes:
            self.videos = [changes.get(video.identifier, video) for video in self.videos]

    def _schedule_refresh(self) -> None:
        if not self._refresh_timer.isActive():
            self._refresh_timer.start()

    def _decorate_cards(self) -> None:
        """Live download progress + selection badge on the cards of this page (cards are pooled)."""
        self._decorate_cards_downloads()
        self._decorate_music()

    def _decorate_cards_downloads(self) -> None:
        queue = self.download_queue
        for card in self.grid.visible_cards():
            if card.video is None:
                continue
            identifier = card.video.identifier
            running = identifier in queue.running
            card.download_note = queue.notes.get(identifier, "")
            card.set_progress(queue.progress.get(identifier, 0) if running else None,
                              queued=queue.is_active(identifier) and not running)
            card.set_selected(identifier in self.table.checked_ids)

    def download_live_text(self, identifier: int) -> str:
        """v1.48.0 List View Download Status text while a video is in the queue: "42%" / "Queued" ('' = none)."""
        queue = self.download_queue
        if identifier in queue.running:
            return queue.notes.get(identifier) and "Retrying" or f"{queue.progress.get(identifier, 0)}%"
        return "Queued" if queue.is_active(identifier) else ""

    def download_state_for(self, identifier: int) -> tuple[str, int, str, str]:
        """v1.48.1 List View (mock_7): (state, percent, note, saved status) - same states as the grid cards."""
        queue = self.download_queue
        video = self._video(identifier)
        status = video.download_status if video is not None else ""
        note = queue.notes.get(identifier, "")
        if identifier in queue.running:
            return "downloading", int(queue.progress.get(identifier, 0)), note, status
        if queue.is_active(identifier):
            return "queued", 0, note, status
        if video is None or getattr(video, "source", "") == "online":
            return "", 0, "", status
        return {"Downloaded": "downloaded", "Failed": "failed"}.get(status, ""), 0, "", status

    def cancel_download(self, identifier: int) -> bool:
        """v1.48.0: card ring > Cancel download (one queued / running job). The video goes back to Pending."""
        if not self.download_queue.cancel(identifier):
            return False
        self.show_toast("Download cancelled.")
        return True

    def _download_note(self, identifier: int, text: str) -> None:
        card = self.grid.card_for(identifier)
        if card is not None:
            card.set_download_note(text)
        self.table.set_download_text(identifier, self.download_live_text(identifier))

    def enqueue_downloads(self, identifiers, announce: bool = True, resolution: str = "", force: bool = False) -> int:
        """Queue real downloads (background, Settings > Downloads > parallel). Already downloaded / queued videos are
        skipped. A creator linked to several assets is asked about once (the choice is remembered).
        v1.46.0: online cards are added to the library first (they become Excel / library cards) and download into
        the picked asset's folder."""
        identifiers = list(identifiers)
        from_online = {identifier for identifier in identifiers if identifier in self._online_by_id}
        asset_for: dict[int, str] = {}
        if from_online:
            converted = self._materialize_online(identifiers)
            asset_for = {new: self.asset_name for old, new in zip(identifiers, converted)
                         if old in from_online and new not in self._online_by_id and self.asset_name}
            identifiers = [identifier for identifier in converted if identifier not in self._online_by_id]
        master = download_settings.master_folder()
        structure = download_settings.folder_structure()      # v1.49.0 Settings > Download > Folder structure
        self.download_queue.set_parallel(download_settings.parallel_downloads())
        assets: dict[str, str | None] = {}
        changes: dict[int, Video] = {}
        saved_ids: list[int] = []
        skipped = 0
        for identifier in identifiers:
            video = self._video(identifier)
            if video is None or video.import_state:
                continue
            if self.download_queue.is_active(identifier):
                skipped += 1
                continue
            if not force and video.download_status == "Downloaded" and video.local_path \
                    and Path(video.local_path).is_file():   # v1.55.0 force = creator page "Download again"
                skipped += 1
                continue
            key = normalize_username(video.username)
            if identifier in asset_for:
                asset = asset_for[identifier]   # v1.46.0: picked from the asset's online mix -> that asset's folder
            else:
                if key not in assets:
                    # v1.60.0 (owner): a creator linked to several assets is no longer asked about - the video goes
                    # into EVERY linked asset's folder (one download, hard links: no extra disk space)
                    assets[key] = resolve_asset(video.username, None)
                asset = assets[key]
            if asset is None:
                continue
            folder = download_paths.creator_folder(master, asset, video.username, structure)
            others = [name for name in linked_asset_names(video.username) if name != asset] if asset else []
            link_dirs = tuple((name, str(download_paths.creator_folder(master, name, video.username, structure)))
                              for name in others)
            link_dirs = tuple(item for item in link_dirs if os.path.normcase(item[1]) != os.path.normcase(str(folder)))
            self.download_queue.enqueue(DownloadJob(identifier, video.url, str(folder), video.username, asset,
                                                    resolution=resolution, force=force, link_dirs=link_dirs))
            changes[identifier] = replace(video, download_status="Downloading")
            if video.saved_id is not None:
                saved_ids.append(video.saved_id)
        self._set_videos_state(changes)
        if saved_ids:
            try:
                library_store().set_download_status(saved_ids, "Downloading")
            except Exception:  # noqa: BLE001
                pass
        if changes:
            self._batch = {"ok": 0, "failed": 0} if len(self.download_queue.jobs) == len(changes) else self._batch
            self.refresh_all()
        if announce:
            if changes:
                count = len(changes)
                self.show_toast(f"Downloading {count} video{'s' if count != 1 else ''} in the background…")
            elif skipped:
                self.show_toast("Already downloaded or in the queue - drag a downloaded card into an upload page.")
        return len(changes)

    def bulk_download(self) -> None:
        order = [video.identifier for video in self.videos + self.online_videos
                 if video.identifier in self.table.checked_ids]
        self.enqueue_downloads(order)

    def download_filtered(self, confirm: bool = True) -> int:
        """"Download All": every Pending / Failed video of the current filters, search and tab."""
        targets = [video.identifier for video in self._filtered_videos()
                   if video.download_status in ("Pending", "Failed") and not self.download_queue.is_active(video.identifier)]
        if not targets:
            self.show_toast("Nothing to download in this view.")
            return 0
        if confirm and len(targets) > CONFIRM_BULK_OVER:
            answer = QMessageBox.question(
                self, "Download All",
                f"Download {len(targets)} videos into\n{download_settings.master_folder()} ?\n\n"
                f"They download in the background, {download_settings.parallel_downloads()} at a time.",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, QMessageBox.StandardButton.Yes)
            if answer != QMessageBox.StandardButton.Yes:
                return 0
        return self.enqueue_downloads(targets)

    def download_urls(self, handle: str, platform: str, urls, resolution: str = "", force: bool = False) -> int:
        """v1.55.0 Creators > Creator Details > "Download new": the creator's NEW videos (links from its page) are
        saved in the library like "+ Add Video" / the online mix do (a URL already saved reuses its row) and queued
        through the normal download pipeline (Settings > Download folder / resolution / caption, parallel workers).
        v1.55.0 hover download on the creator's page: one URL, ``resolution`` from its "1080p ▾" chip ('' = the
        setting), ``force`` = "Download again" (the file already there is fetched again). Returns how many downloads
        were queued."""
        from app.storage.library_store import VideoRecord

        store = library_store()
        try:
            existing = {video_key(record.url): record.id for record in store.list_videos() if record.url}
        except Exception:  # noqa: BLE001
            existing = {}
        identifiers: list[int] = []
        added = 0
        for url in dict.fromkeys(url for url in urls or () if url):
            key = video_key(url)
            record_id = existing.get(key)
            if record_id is None:
                try:
                    record = store.add_video(VideoRecord(
                        creator_username=display_username(handle), platform=platform, title=url, url=url,
                        notes="Added from the creator's page (Creators > Download new)"))
                except Exception:  # noqa: BLE001
                    continue
                record_id = record.id
                existing[key] = record_id
                added += 1
            identifiers.append(SAVED_VIDEO_OFFSET + int(record_id))
        if added:
            try:
                store.log_sync("Videos", f"{added} new video{'s' if added != 1 else ''} of "
                                         f"{display_username(handle)} added from the creator's page")
            except Exception:  # noqa: BLE001
                pass
        if not identifiers:
            return 0
        self.reload_saved_videos()
        return self.enqueue_downloads(identifiers, resolution=resolution, force=force)

    def download_video(self, identifier: int) -> None:
        """Card / row / Video Details Download button: queue a real download (Failed = retry)."""
        video = self._video(identifier)
        if video is None:
            return
        if self.download_queue.is_active(identifier):
            self.show_toast("This video is already in the download queue.")
            return
        self.enqueue_downloads([identifier])

    def _download_started(self, identifier: int) -> None:
        card = self.grid.card_for(identifier)
        if card is not None:
            card.set_progress(0)
        self.table.set_download_text(identifier, self.download_live_text(identifier))

    def _download_progress(self, identifier: int, percent: int) -> None:
        card = self.grid.card_for(identifier)
        if card is not None:
            card.set_progress(percent)
        self.table.set_download_text(identifier, self.download_live_text(identifier))

    def _download_finished(self, identifier: int, result: JobResult) -> None:
        video = self._video(identifier)
        if video is None:
            return
        stamp = datetime.now().isoformat(timespec="seconds")
        if result.ok:
            updated = replace(video, download_status="Downloaded", local_path=result.path)
            self.captions[identifier] = result.caption
            self._batch["ok"] += 1
            fields = dict(download_status="Downloaded", local_path=result.path, caption_text=result.caption,
                          caption_source=result.caption_source, original_caption=result.original_caption,
                          asset_name=result.asset, downloaded_at=stamp, download_error="")
        else:
            status = "Pending" if result.error == "cancelled" else "Failed"
            updated = replace(video, download_status=status)
            self._batch["failed"] += status == "Failed"
            fields = dict(download_status=status, download_error=result.error)
        self._set_videos_state({identifier: updated})
        if video.saved_id is not None:
            try:
                library_store().update_video(video.saved_id, **fields)
                if result.ok and result.links:          # v1.60.0 the same file in every linked asset's folder
                    store = library_store()
                    store.set_asset_file(video.saved_id, result.asset or "", path=result.path)
                    for asset_name, path in result.links:
                        store.set_asset_file(video.saved_id, asset_name, path=path)
            except Exception:  # noqa: BLE001
                pass
            if result.ok and result.path:
                from app.services.video_marks import link_key

                force = link_key(video.url) in getattr(self, "_swap_after_keys", set())   # v1.65.7 Download + swap
                if force:
                    self._swap_after_keys.discard(link_key(video.url))
                self._queue_music_swap(video.saved_id, result.path, [path for _asset, path in (result.links or ())],
                                       force=force)
        card = self.grid.card_for(identifier)
        if card is not None:
            card.set_progress(None)
            card.set_video(updated, CreatorInfo(updated))     # v1.48.0: Downloaded / Failed / back to normal at once
        self.table.set_download_text(identifier, "")
        if not self.download_queue.jobs:
            ok, failed = self._batch["ok"], self._batch["failed"]
            if failed and ok + failed == 1:
                self.show_toast(f"Download failed: {result.error}", "error")
            elif ok + failed > 1:
                self.show_toast(f"Downloads finished: {ok} downloaded, {failed} failed.", "error" if failed else "info")
            elif ok:
                self.show_toast("Downloaded · drag the card into an upload page (caption is copied on drag).")
            self._batch = {"ok": 0, "failed": 0}
        self._schedule_refresh()

    # ------------------------------------------------------------------ v1.65.0 Music Swap after download
    def _queue_music_swap(self, saved_id: int, path: str, also=(), force: bool = False) -> None:
        from app.services import music_swap

        try:
            if not force and (os.environ.get("CMP_OFFLINE_MEDIA") == "1" or os.environ.get("CMP_NO_MUSIC_SWAP") == "1"):
                return                              # tests: never start the real engine
            if (not force and not music_swap.value("auto")) or not music_swap.engine_ready():
                return
            queue = self._music_queue()          # v1.65.6: the cards show its progress too
            if queue.enqueue(saved_id, path, mode="replace" if force else None, also=also):
                self._set_music_status([SAVED_VIDEO_OFFSET + int(saved_id)], "Waiting")
                self._decorate_music()
        except Exception:  # noqa: BLE001 - Music Swap never breaks downloads
            pass

    def _music_swap_finished(self, saved_id: int, music_status: str, note: str) -> None:
        name = ""
        try:
            record = library_store().get_video(saved_id)
            name = (record.title or "")[:40] if record is not None else ""
        except Exception:  # noqa: BLE001
            pass
        text = {"New music": "new music added", "Muted": "music muted", "Music found": "music found (marked)",
                "Failed": f"failed - {note}", "Paused": f"paused - {note}"}.get(music_status)
        if text:
            self.show_toast(f"Music Swap: {name} · {text}".replace(":  ·", ":"),
                            "error" if music_status in ("Failed", "Paused") else "info")
        self._schedule_refresh()

    # ------------------------------------------------------------------ v1.65.6 Music Swap from the card / menu
    def _music_queue(self):
        from app.services import music_swap

        queue = music_swap.music_queue()
        if not getattr(self, "_music_ui_hooked", False):
            queue.jobProgress.connect(self._music_progress)
            queue.jobStarted.connect(lambda *_: self._music_changed())
            queue.changed.connect(self._music_changed)
            queue.jobFinished.connect(self._music_done)
            self._music_ui_hooked = True
        if not getattr(self, "_music_swap_hooked", False):
            queue.jobFinished.connect(self._music_swap_finished)
            self._music_swap_hooked = True
        return queue

    def _in_music_tab(self, video: Video) -> bool:
        from app.services.music_swap import TAB_STATUSES, music_queue

        if video.saved_id is None:
            return False
        return video.music_status in TAB_STATUSES or bool(music_queue().state(video.saved_id))

    def music_state_for(self, video: Video) -> tuple:
        """(state, percent, step, step label, queue place, note) the card strip shows for ``video``."""
        from app.services import music_swap
        from app.widgets.music_strip import strip_state

        if video is None or video.saved_id is None:
            return ("", 0, 1, "", 0, "")
        queue = music_swap.music_queue()
        live = queue.state(video.saved_id)
        state = strip_state(live, video.music_status)
        if state == "running":
            fraction, text = queue.progress.get(video.saved_id, (0.0, ""))
            step, label = music_swap.step_of(fraction, text)
            return (state, int(fraction * 100), step, label, 0, "")
        if state == "queued":
            return (state, 0, 1, "", queue.position(video.saved_id), "")
        return (state, 0, 1, "", 0, video.music_note)

    def _decorate_music(self) -> None:
        for card in self.grid.visible_cards():
            if card.video is not None:
                card.set_music(*self.music_state_for(card.video))
        self._refresh_music_pill()

    def _refresh_music_pill(self) -> None:
        from app.services.music_swap import music_queue

        running, waiting = music_queue().counts()
        parts = []
        if running:
            parts.append(f"{running} running")
        if waiting:
            parts.append(f"{waiting} in queue")
        self.music_pill.setText("  Music Swap: " + " · ".join(parts) if parts else "")
        self.music_pill.setVisible(bool(parts))

    def _music_progress(self, saved_id: int, fraction: float, text: str) -> None:
        """Only the one card repaints (no page refresh while music is made - owner: the UI must never hang)."""
        card = self.grid.card_for(SAVED_VIDEO_OFFSET + int(saved_id))
        if card is not None and card.video is not None:
            card.set_music(*self.music_state_for(card.video))

    def _music_changed(self) -> None:
        self._decorate_music()

    def _set_music_status(self, identifiers, music_status: str, note: str = "") -> None:
        wanted = set(identifiers)
        self.videos = [replace(video, music_status=music_status, music_note=note) if video.identifier in wanted
                       else video for video in self.videos]
        for identifier in wanted:
            card = self.grid.card_for(identifier)
            if card is not None and card.video is not None:
                card.video = replace(card.video, music_status=music_status, music_note=note)

    def _music_done(self, saved_id: int, music_status: str, note: str) -> None:
        identifier = SAVED_VIDEO_OFFSET + int(saved_id)
        self._set_music_status([identifier], "" if music_status == "Cancelled" else music_status, note)
        card = self.grid.card_for(identifier)
        if card is not None and card.video is not None:
            card.set_music(*self.music_state_for(card.video))
        self._refresh_music_pill()
        self.refresh_status_counts()
        if self.active_tab == "Music Swap":
            self._schedule_refresh()

    def _music_videos(self, identifiers) -> tuple[list, list]:
        """(videos that can be swapped, reasons for the rest)."""
        ready, skipped = [], []
        for identifier in identifiers:
            video = self._video(identifier)
            if video is None or video.saved_id is None or getattr(video, "source", "") == "online":
                skipped.append("not in the library")
            elif video.download_status != "Downloaded" or not video.local_path or not Path(video.local_path).is_file():
                skipped.append("not downloaded")
            else:
                ready.append(video)
        return ready, skipped

    def swap_music(self, identifier: int) -> int:
        return self.swap_music_many([identifier])

    def swap_music_selected(self) -> int:
        return self.swap_music_many(sorted(self.table.checked_ids))

    def swap_music_many(self, identifiers) -> int:
        """Card music button / menu "Swap music" / "Swap music for N selected": each video becomes its own job in the
        one Music Swap queue (one at a time), always "Replace with new music". Returns how many were queued."""
        from app.services import music_swap

        ready, skipped = self._music_videos(identifiers)
        if not ready:
            self.show_toast("Download the video first - Music Swap works on the downloaded file.", "error")
            return 0
        if not music_swap.engine_ready():
            self.show_toast("Music Swap engine is not installed - Settings > Music Swap > Install engine.", "error")
            return 0
        queue = self._music_queue()
        queued = []
        for video in ready:
            links = [info.get("path") for info in self._asset_files(video).values() if info.get("path")]
            if queue.enqueue(video.saved_id, video.local_path, mode="replace", also=links):
                queued.append(video.identifier)
        self._set_music_status(queued, "Waiting")
        self._decorate_music()
        self.refresh_status_counts()
        if queued:
            more = f" ({len(skipped)} skipped: not downloaded)" if skipped else ""
            self.show_toast(f"Music Swap: {len(queued)} video{'s' if len(queued) != 1 else ''} in the queue{more}.")
        return len(queued)

    def cancel_music(self, identifier: int) -> bool:
        video = self._video(identifier)
        if video is None or video.saved_id is None:
            return False
        done = self._music_queue().cancel(video.saved_id)
        if done:
            self.show_toast("Music Swap cancelled.")
        return done

    def play_from_menu(self, identifier: int) -> None:
        """Menu Play / strip "Play new": Grid View plays inside the card, List View in Video Details."""
        if self.view_mode == "grid":
            card = self.grid.card_for(identifier)
            if card is not None:
                if self.grid.inline_player.card is not card:
                    self.grid.inline_player.toggle_card(card)
                return
        self.play_video(identifier)

    def review_music(self, identifier: int) -> str:
        from app.services import music_swap
        from app.widgets.music_review import KEEP, RESTORE, MusicReviewDialog

        video = self._video(identifier)
        if video is None or not video.local_path:
            return ""
        dialog = MusicReviewDialog(self, video.local_path, music_swap.original_of(video.local_path), video.music_note)
        self.last_music_review = dialog
        choice = dialog.choice()
        if choice == KEEP:
            self._save_music_status(video, "Music kept", video.music_note)
        elif choice == RESTORE:
            self.restore_music(identifier)
        return choice

    def restore_music(self, identifier: int) -> bool:
        from app.services import music_swap

        video = self._video(identifier)
        if video is None or not video.local_path:
            return False
        if self.grid.inline_player.identifier == identifier:
            self.grid.inline_player.stop()          # the player holds the file open
        links = [info.get("path") for info in self._asset_files(video).values() if info.get("path")]
        if not music_swap.restore_original(video.local_path, links):
            self.show_toast("No original copy to restore (Originals folder).", "error")
            return False
        self._save_music_status(video, "Restored", "")
        self.show_toast("Original music restored.")
        return True

    def _save_music_status(self, video: Video, music_status: str, note: str) -> None:
        if video.saved_id is not None:
            try:
                library_store().update_video(video.saved_id, music_status=music_status, music_note=note)
            except Exception:  # noqa: BLE001
                pass
        self._set_music_status([video.identifier], music_status, note)
        self._decorate_music()
        self.refresh_status_counts()

    def music_from_page(self, url: str, key: str, act: str, handle: str = "", platform: str = "") -> str:
        """v1.65.7 creator page reel menu. Returns the note the page shows ("" = nothing to say / handled)."""
        from app.services import music_swap
        from app.services.video_marks import link_key

        key = key or link_key(url)

        def found() -> list:
            return [video for video in self.videos
                    if video.saved_id is not None and video.url and link_key(video.url) == key]

        videos = found()
        if not videos and act != "dlms":
            self.reload_saved_videos()
            videos = found()
        downloaded = [video for video in videos if video.download_status == "Downloaded" and video.local_path
                      and Path(video.local_path).is_file()]
        video = (downloaded or videos or [None])[0]
        if act == "dlms":
            if not music_swap.engine_ready():
                return "Music Swap engine is not installed - Settings > Music Swap > Install engine"
            if not hasattr(self, "_swap_after_keys"):
                self._swap_after_keys = set()
            self._swap_after_keys.add(key)
            self.download_urls(handle, platform, [url], "", force=bool(downloaded))
            return "Downloading - new music starts right after"
        if act == "vm":
            if video is None or video.saved_id is None:
                return "Not in Video Manager yet - download it first"
            self.show_saved_video(video.saved_id, play=False)
            return ""
        if video is None or not downloaded:
            return "Download the video first (menu: Download + swap music)"
        if act == "ms":
            if not music_swap.engine_ready():
                return "Music Swap engine is not installed - Settings > Music Swap > Install engine"
            return "Music Swap: in the queue" if self.swap_music(video.identifier) else "Already in the Music Swap queue"
        if act == "msx":
            return "Music Swap cancelled" if self.cancel_music(video.identifier) else ""
        if act == "rev":
            self.review_music(video.identifier)
            return ""
        if act == "rest":
            return "Original music restored" if self.restore_music(video.identifier) else "No original copy to restore"
        if act == "play":
            QDesktopServices.openUrl(QUrl.fromLocalFile(video.local_path))
            return "Playing in your video player"
        return ""

    def show_row_menu_at(self, identifier: int, position) -> None:
        """v1.65.6: right-click on a card = its menu at the mouse."""
        menu = self.table.row_menu(identifier, self, self._video(identifier))
        self.last_row_menu = menu
        menu.popup(position)

    def flush_downloads(self, ms: int = 30000) -> None:
        """Wait for the queue (tests / scripts), then deliver its signals and refresh the page."""
        from PySide6.QtWidgets import QApplication

        deadline = time.monotonic() + ms / 1000
        while self.download_queue.jobs and time.monotonic() < deadline:
            self.download_queue.wait(50)
            QApplication.processEvents()
        QApplication.processEvents()
        self.refresh_all()

    # ------------------------------------------------------------------ captions / files
    def caption_for(self, identifier: int) -> str:
        if self.captions.get(identifier):
            return self.captions[identifier]
        video = self._video(identifier)
        if video is None:
            return ""
        if video.saved_id is not None:
            try:
                record = library_store().get_video(video.saved_id)
                if record is not None and record.caption_text:
                    return record.caption_text
            except Exception:  # noqa: BLE001
                pass
        return (download_paths.read_sidecar(video.local_path) if video.local_path else "") or video.caption

    def copy_caption(self, identifier: int) -> None:
        caption = self.caption_for(identifier)
        if caption:
            QGuiApplication.clipboard().setText(caption)
            self.show_toast("Caption copied")

    def open_folder(self, identifier: int) -> None:
        video = self._video(identifier)
        if video is None or not video.local_path or not download_paths.open_in_explorer(video.local_path):
            self.show_toast("The video file is not on disk.", "error")

    def toggle_card_selected(self, identifier: int) -> None:
        """Ctrl+click on a grid card: tick / untick it (same set as the List View checkboxes)."""
        video = self._video(identifier)
        if video is None or video.import_state:
            return
        if identifier in self.table.checked_ids:
            self.table.checked_ids.discard(identifier)
        else:
            self.table.checked_ids.add(identifier)
        card = self.grid.card_for(identifier)
        if card is not None:
            card.set_selected(identifier in self.table.checked_ids)
        self.update_bulk_bar()

    def start_drag(self, identifier: int):
        """Drag downloaded file(s) out of CMP (a ticked card carries every ticked card). The pressed video's caption
        goes to the clipboard first; a drop someone accepted marks the videos Uploaded (file moves after a delay)."""
        ticked = [video.identifier for video in self.videos if video.identifier in self.table.checked_ids]
        ids = drag_targets(identifier, ticked)
        items = []
        for target in ids:
            video = self._video(target)
            if video is not None:
                items.append({"id": target, "path": video.local_path, "done": video.download_status == "Downloaded"})
        files, skipped = split_files(items)
        if not files:
            self.show_toast(skip_message(0, skipped)[1] or "Nothing to drag.", "error")
            return None
        caption = self.caption_for(identifier if any(f["id"] == identifier for f in files) else files[0]["id"])
        if caption:
            QGuiApplication.clipboard().setText(caption)
        note = skip_message(len(files), skipped)[1]
        self.show_toast("Caption copied" + (f" · {note}" if note else ""))
        card = self.grid.card_for(identifier)
        pixmap = None
        if card is not None:
            pixmap = drag_picture(card)
        action = self.drag_files(card or self, [f["path"] for f in files], pixmap)
        if action in (Qt.DropAction.CopyAction, Qt.DropAction.MoveAction, Qt.DropAction.LinkAction):
            ids = [f["id"] for f in files]
            multi = [i for i in ids if self.asset_upload_state(i)]    # v1.60.0: in several assets -> which ones?
            single = [i for i in ids if i not in multi]
            if single:
                self.mark_uploaded_many(single, move_now=False)
            for i in multi:
                self.ask_asset_uploads(i, dragged=True, caption_copied=bool(caption))
        return action

    # ------------------------------------------------------------------ upload tracking
    def mark_uploaded_by_key(self, key: str, assets=None) -> list:
        """v1.58.0 a downloaded video dragged out of the in-app creator page (drop accepted, Settings > Creator
        Browser "Mark as Uploaded when dragged out" on): the library row of that video key is marked Uploaded the
        same way a Video Manager drag does (status + time + asset, the file moves to Uploaded\\ after the delay)."""
        from app.services.video_marks import link_key

        def matches() -> list:
            return [video.identifier for video in self.videos
                    if video.saved_id is not None and video.url and link_key(video.url) == key]

        ids = matches()
        if not ids:
            self.reload_saved_videos()               # downloaded from the creator page after this page last loaded
            ids = matches()
        if ids and assets is not None:                # v1.60.0 ticks from the creator page drag dialog
            for identifier in ids:
                done = {name for name, up in self.asset_upload_state(identifier) if up and name not in assets}
                self.set_asset_uploads(identifier, set(assets) | done, move_now=False)
            return ids
        return self.mark_uploaded_many(ids, move_now=False) if ids else []

    MARK_ONLY_NOTE = "Marked uploaded without a download (creator page)"

    def mark_uploaded_online(self, url: str, handle: str, platform: str, on: bool = True) -> str | None:
        """v1.59.2 (owner): a video uploaded before CMP (downloaded with Clipro) is marked Uploaded from the creator
        page WITHOUT a download. ``on`` False = undo. The library row keeps its download status (a later Download
        still works); a row created only for this mark is removed again by the undo. -> "" or the asset name
        ("Unassigned") on success, None when nothing changed / the asset chooser was cancelled."""
        from app.services.video_marks import link_key
        from app.storage.library_store import VideoRecord

        key = link_key(url)
        if not key:
            return None
        store = library_store()
        try:
            records = [record for record in store.list_videos() if record.url and link_key(record.url) == key]
        except Exception:  # noqa: BLE001
            return None
        stamp = datetime.now().isoformat(timespec="seconds")
        if on:
            asset = resolve_asset(handle, self.choose_asset)
            if asset is None:
                return None
            if records:
                for record in records:
                    store.update_video(record.id, upload_status="Uploaded", uploaded_at=stamp,
                                       asset_name=record.asset_name or asset)
            else:
                store.add_video(VideoRecord(creator_username=handle, platform=platform, url=url, title="",
                                            upload_status="Uploaded", download_status="Pending", created_at=stamp,
                                            uploaded_at=stamp, asset_name=asset, notes=self.MARK_ONLY_NOTE))
            result = asset or "Unassigned"
        else:
            if not records:
                return None
            for record in records:
                if record.notes == self.MARK_ONLY_NOTE and not record.is_downloaded and not record.local_path:
                    store.delete_video(record.id)
                else:
                    store.update_video(record.id, upload_status="Pending", uploaded_at="")
            result = "removed"
        self.reload_saved_videos()
        return result

    def mark_uploaded(self, identifier: int) -> None:
        self.mark_uploaded_many([identifier])

    def bulk_upload(self) -> None:
        self.mark_uploaded_many([video.identifier for video in self.videos if video.identifier in self.table.checked_ids])

    def mark_uploaded_many(self, identifiers, move_now: bool = True) -> list:
        """Upload status -> Uploaded (asset + time saved). The file (+ caption .txt) moves into its creator folder's
        Uploaded\\ subfolder: at once for "Mark as Uploaded", ``DROP_MOVE_DELAY_S`` later after a drop (the browser
        may still be reading it). Toast "Uploaded to <Asset> · Undo". Files are never deleted."""
        identifiers = list(identifiers)
        if identifiers and all(identifier in self._online_by_id for identifier in identifiers):
            self.show_toast("Online video - download it (or Add to library) before marking it uploaded.")
            return []
        stamp = datetime.now().isoformat(timespec="seconds")
        changes: dict[int, Video] = {}
        undo = []
        assets: list[str] = []
        errors = []
        for identifier in identifiers:
            video = self._video(identifier)
            if video is None or video.import_state or video.source == "online":
                continue      # v1.46.0: an online card is not in the library (download / add it first)
            asset = self._asset_for_video(video)
            assets.append(asset or "Unassigned")
            path, move = video.local_path, None
            if video.local_path and Path(video.local_path).is_file() and self._in_master(video.local_path):
                files = self._upload_files(video)
                # v1.60.0 (owner: moving a file a browser is still uploading breaks the upload): move at once only
                # when no file was dragged out lately and none is open in another program; otherwise wait until free
                safe = move_now and not any(download_paths.recently_dragged(f) or download_paths.is_file_busy(f)
                                            for f in files)
                if safe:
                    move = download_paths.move_to_uploaded(video.local_path)
                    if move.ok:
                        path = move.video_path
                        self._move_links(video)
                    else:
                        errors.append(move.error)
                elif not download_paths.is_in_uploaded(video.local_path) or self._links_waiting(video):
                    recent = any(download_paths.recently_dragged(f) for f in files) or not move_now
                    self._pending_moves[identifier] = time.monotonic() + (DROP_MOVE_DELAY_S if recent else 0)
                    self._free_checks[identifier] = 0
            changes[identifier] = replace(video, download_status="Downloaded", upload_status="Uploaded",
                                          local_path=path)
            undo.append((video, move))
            if video.saved_id is not None:
                try:
                    library_store().update_video(video.saved_id, download_status="Downloaded",
                                                 upload_status="Uploaded", local_path=path, uploaded_at=stamp,
                                                 asset_name=asset)
                except Exception:  # noqa: BLE001
                    pass
        if not changes:
            return []
        self._set_videos_state(changes)
        self.last_undo = undo
        self.refresh_all()
        names = list(dict.fromkeys(assets))
        where = names[0] if len(names) == 1 else f"{len(names)} assets"
        count = len(changes)
        text = f"Uploaded to {where}" if count == 1 else f"{count} videos uploaded to {where}"
        if errors:
            text += f" (file not moved: {errors[0]})"
        self.action_toast.show_message(text, "Undo", lambda u=undo: self.undo_upload(u))
        self.last_toast_text = text
        return undo

    def undo_upload(self, undo=None) -> None:
        """Undo the last "Uploaded": statuses back, the file (and caption) moved back where it was."""
        undo = self.last_undo if undo is None else undo
        if not undo:
            return
        changes: dict[int, Video] = {}
        for previous, move in undo:
            current = self._video(previous.identifier)
            if current is None:
                continue
            path = current.local_path
            if move is not None and move.ok and move.previous_path != move.video_path:
                back = download_paths.undo_move(move)
                if back.ok:
                    path = back.video_path
            self._pending_moves.pop(previous.identifier, None)
            self._free_checks.pop(previous.identifier, None)
            self._unmove_links(current)
            changes[previous.identifier] = replace(current, download_status=previous.download_status,
                                                   upload_status=previous.upload_status, local_path=path)
            if previous.saved_id is not None:
                try:
                    library_store().update_video(previous.saved_id, download_status=previous.download_status,
                                                 upload_status=previous.upload_status, local_path=path,
                                                 uploaded_at="")
                except Exception:  # noqa: BLE001
                    pass
        if undo is self.last_undo:
            self.last_undo = None
        self._set_videos_state(changes)
        self.refresh_all()
        self.show_toast("Upload undone - the file is back in its folder.")

    # ------------------------------------------------ v1.60.0 files of one video in several assets' folders
    def _asset_files(self, video: Video) -> dict:
        if video.saved_id is None:
            return {}
        try:
            return library_store().asset_files(video.saved_id)
        except Exception:  # noqa: BLE001
            return {}

    @staticmethod
    def _asset_count(files: dict) -> str:
        """"done/total" for a video kept in 2+ assets' folders ("" otherwise)."""
        if len(files) < 2:
            return ""
        return f"{sum(1 for info in files.values() if info.get('uploaded_at'))}/{len(files)}"

    def asset_upload_state(self, identifier: int) -> list[tuple[str, bool]]:
        """[(asset, uploaded)] of a video kept in several assets' folders ([] = one asset)."""
        video = self._video(identifier)
        files = self._asset_files(video) if video is not None else {}
        if len(files) < 2:
            return []
        uploaded = video.upload_status == "Uploaded"
        return [(name, uploaded or bool(info.get("uploaded_at"))) for name, info in files.items()]

    def set_asset_uploads(self, identifier: int, ticked, move_now: bool = True) -> str:
        """v1.60.0 (owner, mock_h1): which of the creator's assets this video is uploaded to. When every asset is
        ticked the video becomes Uploaded and every asset's file moves to its Uploaded\\ (once free); with some
        assets left it stays Pending and the card shows "Uploaded 1/2". Returns the "done/total" text."""
        video = self._video(identifier)
        if video is None or video.saved_id is None:
            return ""
        files = self._asset_files(video)
        if len(files) < 2:
            if ticked:
                self.mark_uploaded_many([identifier], move_now=move_now)
            return ""
        ticked = {name for name in ticked if name in files}
        stamp = datetime.now().isoformat(timespec="seconds")
        store = library_store()
        for name, info in files.items():
            when = (info.get("uploaded_at") or stamp) if name in ticked else ""
            store.set_asset_file(video.saved_id, name, uploaded_at=when)
        done = f"{len(ticked)}/{len(files)}"
        if len(ticked) == len(files):
            if video.upload_status != "Uploaded":
                self.mark_uploaded_many([identifier], move_now=move_now)
            return done
        if video.upload_status == "Uploaded":         # un-ticked an asset: back to Pending, files out of Uploaded\\
            self._pending_moves.pop(identifier, None)
            path = video.local_path
            for name, info in self._asset_files(video).items():
                current = info.get("path", "")
                if current and Path(current).is_file() and download_paths.is_in_uploaded(current):
                    try:
                        back = str(download_paths._move(Path(current), Path(current).parent.parent / Path(current).name))
                        side = download_paths.sidecar_path(current)
                        if side.is_file():
                            download_paths._move(side, download_paths.sidecar_path(back))
                    except OSError:
                        continue
                    store.set_asset_file(video.saved_id, name, path=back)
                    if os.path.normcase(current) == os.path.normcase(video.local_path or ""):
                        path = back
            if path == video.local_path and video.local_path and download_paths.is_in_uploaded(video.local_path):
                try:
                    path = str(download_paths._move(Path(video.local_path),
                                                    Path(video.local_path).parent.parent / Path(video.local_path).name))
                except OSError:
                    path = video.local_path
            store.update_video(video.saved_id, upload_status="Pending", uploaded_at="", local_path=path)
            video = replace(video, upload_status="Pending", local_path=path)
        self._set_videos_state({identifier: replace(video, asset_uploads=done)})
        self.refresh_all()
        names = ", ".join(sorted(ticked)) or "no asset"
        self.show_toast(f"Uploaded to {names} ({done})")
        return done

    def ask_asset_uploads(self, identifier: int, dragged: bool = False, caption_copied: bool = False) -> bool:
        """The "Uploaded to" ticks for a video in several assets (card chip click / after a drag). True = saved."""
        state = self.asset_upload_state(identifier)
        if not state:
            return False
        video = self._video(identifier)
        card = self.grid.card_for(identifier)
        thumb = card.thumb.grab() if card is not None and hasattr(card, "thumb") else None
        if dragged:                                   # mock_h1 B: a drag ticks every asset by default
            state = [(name, True) for name, _done in state]
        chosen = self.ask_assets(self, video.local_path if video else "", thumb, state, dragged, caption_copied)
        if chosen is None:
            return False
        self.set_asset_uploads(identifier, chosen, move_now=not dragged)
        return True

    def _upload_files(self, video: Video) -> list[str]:
        """The video file plus its hard links in the other linked assets' folders (that exist on disk)."""
        files = [video.local_path] if video.local_path else []
        for info in self._asset_files(video).values():
            path = info.get("path", "")
            if path and Path(path).is_file() and os.path.normcase(path) != os.path.normcase(video.local_path or ""):
                files.append(path)
        return files

    def _links_waiting(self, video: Video) -> bool:
        return any(info.get("path") and Path(info["path"]).is_file() and not download_paths.is_in_uploaded(info["path"])
                   for info in self._asset_files(video).values())

    def _move_links(self, video: Video) -> None:
        """Every asset's copy of the video goes into its own Uploaded\\ folder (paths saved)."""
        if video.saved_id is None:
            return
        stamp = datetime.now().isoformat(timespec="seconds")
        for asset_name, info in self._asset_files(video).items():
            path = info.get("path", "")
            moved = path
            if path and Path(path).is_file() and not download_paths.is_in_uploaded(path):
                result = download_paths.move_to_uploaded(path)
                if result.ok:
                    moved = result.video_path
            try:
                library_store().set_asset_file(video.saved_id, asset_name, path=moved,
                                               uploaded_at=info.get("uploaded_at") or stamp)
            except Exception:  # noqa: BLE001
                pass

    def _unmove_links(self, video: Video) -> None:
        """Undo: every asset's copy comes back out of its Uploaded\\ folder, its upload time cleared."""
        if video.saved_id is None:
            return
        for asset_name, info in self._asset_files(video).items():
            path = info.get("path", "")
            back = path
            if path and Path(path).is_file() and download_paths.is_in_uploaded(path):
                try:
                    back = str(download_paths._move(Path(path), Path(path).parent.parent / Path(path).name))
                    side = download_paths.sidecar_path(path)
                    if side.is_file():
                        download_paths._move(side, download_paths.sidecar_path(back))
                except OSError:
                    back = path
            try:
                library_store().set_asset_file(video.saved_id, asset_name, path=back, uploaded_at="")
            except Exception:  # noqa: BLE001
                pass

    def move_due_uploads(self, force: bool = False) -> int:
        """Move Uploaded files into Uploaded\\ once they are free (``force`` = now). v1.60.0: after the first wait a file
        must be free (not open in a browser / another program) on ``MOVE_FREE_CHECKS`` checks in a row, so an upload
        that is still reading the file is never broken; a busy file waits and is checked again."""
        now = time.monotonic()
        moved = 0
        changes: dict[int, Video] = {}
        for identifier, due in list(self._pending_moves.items()):
            if not force and due > now:
                continue
            video = self._video(identifier)
            if video is None or video.upload_status != "Uploaded" or not video.local_path:
                self._pending_moves.pop(identifier, None)
                self._free_checks.pop(identifier, None)
                continue
            if not force:
                if any(download_paths.is_file_busy(f) for f in self._upload_files(video)):
                    self._free_checks[identifier] = 0
                    self._pending_moves[identifier] = now + MOVE_CHECK_S
                    continue
                self._free_checks[identifier] = self._free_checks.get(identifier, 0) + 1
                if self._free_checks[identifier] < MOVE_FREE_CHECKS:
                    self._pending_moves[identifier] = now + MOVE_CHECK_S
                    continue
            self._pending_moves.pop(identifier, None)
            self._free_checks.pop(identifier, None)
            result = download_paths.move_to_uploaded(video.local_path)
            if not result.ok:
                self._pending_moves[identifier] = now + 60    # e.g. still locked by the browser: try again later
                continue
            self._move_links(video)
            changes[identifier] = replace(video, local_path=result.video_path)
            if video.saved_id is not None:
                try:
                    library_store().update_video(video.saved_id, local_path=result.video_path)
                except Exception:  # noqa: BLE001
                    pass
            moved += 1
        if changes:
            self._set_videos_state(changes)
            self._schedule_refresh()
        return moved

    def _move_leftover_uploads(self) -> None:
        """At start: videos dropped in an earlier session (Uploaded, file not in Uploaded\\ yet) move now."""
        for video in self.videos:
            if video.saved_id is not None and video.upload_status == "Uploaded" and video.local_path and \
                    Path(video.local_path).is_file() and self._in_master(video.local_path) and \
                    (not download_paths.is_in_uploaded(video.local_path) or self._links_waiting(video)):
                self._pending_moves[video.identifier] = 0.0
        if self._pending_moves:
            self.move_due_uploads()

    def open_source(self, identifier: int) -> None:
        video = self._video(identifier)
        if video is not None and video.source == "online":   # v1.46.0 "Open on platform"
            QDesktopServices.openUrl(QUrl(video.url))
            return
        if video is None:
            return
        url = (video.url or "").strip()
        # v1.46.2 real data only: a saved video's link opens on its platform (the demo popup is for demo mode only)
        if not demo_data_enabled() and video.saved_id is not None and url.lower().startswith(("http://", "https://")):
            QDesktopServices.openUrl(QUrl(url))
            return
        if not demo_data_enabled():
            QMessageBox.information(self, "Source URL", "This video has no web link saved.")
            return
        QMessageBox.information(self, "Demo Source URL", f"{video.url}\n\nNo external page was opened in this GUI-only demo.")

    def _dialog_creators(self) -> list:
        saved = [replace(c, username=display_username(c.username)) for c in self._saved_creators()]
        names = {c.username for c in saved}
        return saved + [c for c in demo_creator_records() if c.username not in names]

    def open_edit_dialog(self, identifier: int) -> None:
        video = self._video(identifier)
        if not video:
            return
        if video.source == "online":
            self.show_toast("Online video - add it to the library first (⋮ > Add to library).")
            return
        dialog = VideoDialog(video, self, creators=self._dialog_creators())
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        values = dialog.values()
        creator = creator_for(values["username"])
        updated = replace(
            video,
            **values,
            niche=creator.niche,
            sub_niches=creator.sub_niches,
            audio_types=creator.audio_types,
            platform=creator.platform if video.saved_id is None else video.platform,
            country=creator.country,
        )
        self._replace_video(updated)
        self.refresh_creator_filter()
        self.selected_video_id = identifier
        self.refresh_all()

    def delete_video(self, identifier: int) -> None:
        video = self._video(identifier)
        if not video:
            return
        if video.source == "online":
            self.show_toast("Online videos are not in the library - nothing to delete.")
            return
        answer = QMessageBox.question(
            self,
            "Delete Video",
            (f"Delete this saved video?\n\n{video.caption}" if video.saved_id is not None
             else f"Remove this demo video from the current session?\n\n{video.caption}"),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        self.videos = [item for item in self.videos if item.identifier != identifier]
        if video.saved_id is not None:
            library_store().delete_video(video.saved_id)
        self.table.checked_ids.discard(identifier)
        if self.selected_video_id == identifier:
            self.selected_video_id = None
        self.refresh_all()

    def _set_top_columns(self, columns: int) -> None:
        if columns == self._top_columns:
            return
        self._top_columns = columns
        self.top_layout.removeWidget(self.heading)
        self.top_layout.removeWidget(self.controls)
        self.top_layout.addWidget(self.heading, 0, 0)
        if columns == 2:
            self.top_layout.addWidget(self.controls, 0, 1, alignment=Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        else:
            self.top_layout.addWidget(self.controls, 1, 0, alignment=Qt.AlignmentFlag.AlignLeft)
        self.top_layout.setColumnStretch(0, 1)
        self.top_layout.setColumnStretch(1, 0)

    def _set_body_mode(self, side_by_side: bool) -> None:
        mode = "side" if side_by_side else "stacked"
        if mode == self._body_mode:
            return
        self._body_mode = mode
        self.body_layout.removeWidget(self.table_panel)
        self.body_layout.removeWidget(self.details_scroll)
        self.body_layout.removeWidget(self.focus_preview)
        if side_by_side:
            self.body_layout.addWidget(self.table_panel, 0, 0)
            self.body_layout.addWidget(self.details_scroll, 0, 1)
            self.body_layout.addWidget(self.focus_preview, 0, 1)
        else:
            self.body_layout.addWidget(self.table_panel, 0, 0)
            self.body_layout.addWidget(self.details_scroll, 1, 0)
            self.body_layout.addWidget(self.focus_preview, 1, 0)
        self.body_layout.setColumnStretch(0, 1)
        self.body_layout.setColumnStretch(1, 0)

    def _apply_layout(self, width: int) -> None:
        # v1.30.0: breakpoints / Details width in design px (shared ui_scale), real sizes via ui_scale.px()
        width = ui_scale.design_width(width)
        px = ui_scale.px
        gap = ui_scale.DESIGN_TOKENS["space"]
        side_by_side = width >= 1050
        details_open = not self.details_scroll.isHidden() or not self.focus_preview.isHidden()
        details_width = ui_scale.details_width(width - 40, minimum=350, maximum=460, min_main=600)
        self._set_top_columns(2 if width >= 1180 else 1)
        self._set_body_mode(side_by_side)
        self.grid.set_max_columns(MAX_COLUMNS_WITH_DETAILS if details_open and side_by_side else MAX_COLUMNS)
        self.body_layout.setHorizontalSpacing(px(gap) if side_by_side and details_open else 0)
        self.body_layout.setVerticalSpacing(px(gap) if not side_by_side and details_open else 0)
        self.body_layout.setRowStretch(0, 1)
        self.body_layout.setRowStretch(1, 1 if not side_by_side and details_open else 0)
        self.table.apply_ui_scale()
        if side_by_side:
            self.details_scroll.setFixedWidth(px(details_width))
            self.focus_preview.setFixedWidth(px(details_width))
        else:
            self.details_scroll.setMinimumWidth(0)
            self.details_scroll.setMaximumWidth(16777215)
            self.focus_preview.setMinimumWidth(0)
            self.focus_preview.setMaximumWidth(16777215)
        self.outer_layout.invalidate()
        self.outer_layout.activate()
        self.updateGeometry()

    def minimumSizeHint(self):
        return QSize(0, 0)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._apply_layout(self.width())


class VideosPageContainer(QFrame):
    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("VideosContainer")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        self.page = VideosPage()
        layout.addWidget(self.page)
