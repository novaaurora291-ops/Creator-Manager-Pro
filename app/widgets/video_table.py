from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QCursor
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QCheckBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMenu,
    QTableWidget,
    QTableWidgetItem,
    QToolButton,
    QWidget,
)

from app import ui_scale
from app.data.video_data import Video, creator_for
from app.resources.artwork import video_thumbnail
from app.resources.icons import icon
from app.resources.icons import icon as app_icon
from app.widgets.avatar import Avatar
from app.widgets.common import ElidedLabel, Pill
from app.widgets.import_state import ImportSpinner, is_pending, state_label
from app.widgets.list_download import ACTIVE as DL_ACTIVE, ListDownloadCell
from app.widgets.niche_fields import AccentCheckBox
from app.widgets.video_thumbs import ThumbnailCell, thumbnail_provider


NICHE_SHORT_NAMES = {
    "Protective & Textured": "Protective",
    "Barber & Modern Cuts": "Barber Cuts",
    "Transformations": "Transform",
    "Styling & Care": "Styling",
    "Female Kids Styles": "Kids Styles",
}
NICHE_COLORS = {
    "Protective & Textured": ("#F4E4FF", "#8955A0"),
    "Barber & Modern Cuts": ("#E3F2F7", "#517D8D"),
    "Transformations": ("#F1E6FF", "#8657A5"),
    "Styling & Care": ("#E3F5D6", "#5C853E"),
    "Female Kids Styles": ("#FFF0D9", "#A47635"),
}
STATUS_COLORS = {
    "Pending": ("#FFF4DF", "#A77A38"),
    "Downloading": ("#E1F4FD", "#3486A0"),
    "Downloaded": ("#E7FBD2", "#5A7F35"),
    "Failed": ("#FFE6E4", "#B5544E"),
    "Scheduled": ("#E1F4FD", "#3486A0"),
    "Uploaded": ("#E7FBD2", "#5A7F35"),
}


FAILED_ROW_TINT = "#FFF3F2"  # v1.48.1 (mock_7): light red row of a failed download
CHECK_COLUMN_WIDTH = 40     # v1.24.0: room for the whole 18 px box + padding (was 28 px and clipped)
CHECK_BOX_SIZE = 18         # FilterCheckBox indicator 16 px + 1 px border on each side


class CheckCell(QWidget):
    """Row checkbox centred (both axes) in its cell, fixed to the indicator size so no border is clipped."""

    def __init__(self, checkbox: QCheckBox, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("VideoCell")
        self.checkbox = checkbox
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(checkbox, alignment=Qt.AlignmentFlag.AlignCenter)


def sized_checkbox() -> AccentCheckBox:
    checkbox = AccentCheckBox()
    checkbox.setObjectName("FilterCheckBox")
    checkbox.setProperty("boxOnly", True)
    checkbox.setFixedSize(CHECK_BOX_SIZE, CHECK_BOX_SIZE)
    checkbox.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
    return checkbox


class VideoTable(QTableWidget):
    videoSelected = Signal(int)
    playRequested = Signal(int)     # v1.24.0: Actions Play button + thumbnail Play icon -> play in Video Details
    selectionChanged = Signal()
    openRequested = Signal(int)
    downloadRequested = Signal(int)
    uploadRequested = Signal(int)
    editRequested = Signal(int)
    deleteRequested = Signal(int)
    favoriteRequested = Signal(int)  # v1.32.0: row menu Add to / Remove from Favorites (shared with the Reels Grid)
    retryRequested = Signal(int)     # v1.36.0: failed clipboard import row -> fetch again
    # v1.65.6 Music Swap (row / card menu): swap, swap the ticked videos, review, restore the original, cancel
    musicSwapRequested = Signal(int)
    musicSwapManyRequested = Signal()
    musicReviewRequested = Signal(int)
    musicRestoreRequested = Signal(int)
    musicCancelRequested = Signal(int)
    playRequestedMenu = Signal(int)
    copyCaptionRequested = Signal(int)   # v1.44.0: row / card menu "Copy caption" (final caption of the download)
    openFolderRequested = Signal(int)    # v1.44.0: row / card menu "Open folder" (the downloaded file in Explorer)
    addToLibraryRequested = Signal(int)  # v1.46.0 Online mix: card / row menu "Add to library" (no download)
    cancelRequested = Signal(int)        # v1.48.1: status cell / thumbnail of a queued / downloading row -> Cancel

    ROW_HEIGHT = 56  # design px (v1.30.0: scaled with the shared UI factor)
    # v1.30.0: Niche 92 -> 100 and Download Status 102 -> 112 design px ("Barber Cuts" / "Downloading" pills fit)
    FIXED_COLUMNS = {0: CHECK_COLUMN_WIDTH, 1: 28, 2: 72, 4: 136, 5: 100, 6: 54, 7: 54, 8: 88, 9: 140, 10: 96, 11: 112}
    CAPTION_MIN = 120

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self._scale_factor = ui_scale.current_factor()
        ui_scale.set_no_scale(self)  # v1.30.0: rows / columns sized by apply_ui_scale() + column_widths()
        self.videos: list[Video] = []
        self.checked_ids: set[int] = set()
        self.download_text_for = None     # v1.48.0: callable(identifier) -> "42%" / "Queued" / "" (set by the page)
        # v1.48.1 (mock_7): callable(identifier) -> (state, percent, note); state '' | downloading | queued |
        # downloaded | failed (set by the page; without it the saved status decides)
        self.download_state_for = None
        self.download_pills: dict = {}
        self.download_cells: dict[int, ListDownloadCell] = {}
        self.failed_ids: set[int] = set()            # v1.48.1: rows tinted light red (failed download)
        self.row_checkboxes: dict[int, QCheckBox] = {}
        self._updating = False
        self.setObjectName("VideoTable")
        self.setColumnCount(12)
        self.setHorizontalHeaderLabels(
            ["", "#", "Thumbnail", "Caption", "Creator", "Niche", "Views", "Likes", "Source URL", "Download Status", "Upload Status", "Actions"]
        )
        self.verticalHeader().setVisible(False)
        self.horizontalHeader().setMinimumHeight(34)
        self.horizontalHeader().setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        self.setShowGrid(False)
        self.setWordWrap(False)
        self.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.setHorizontalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.setMinimumSize(0, 0)
        self.cellClicked.connect(self._cell_clicked)

        self.select_all = sized_checkbox()
        self.select_all.setParent(self.horizontalHeader())
        self.select_all.setToolTip("Select all videos on this page")
        self.select_all.stateChanged.connect(self._toggle_page)
        self.select_all.show()
        self.select_all.raise_()
        self.horizontalHeader().sectionResized.connect(lambda *_: self._place_select_all())
        self.horizontalHeader().geometriesChanged.connect(self._place_select_all)
        self.horizontalScrollBar().valueChanged.connect(lambda *_: self._place_select_all())
        self.thumb_cells: dict[int, ThumbnailCell] = {}
        self.thumbnails = thumbnail_provider()
        self.thumbnails.ready.connect(self._thumbnail_ready)

    @staticmethod
    def _wrapped(widget: QWidget) -> QWidget:
        container = QWidget()
        container.setObjectName("VideoCell")
        layout = QHBoxLayout(container)
        layout.setContentsMargins(5, 0, 5, 0)
        layout.addWidget(widget, alignment=Qt.AlignmentFlag.AlignVCenter)
        layout.addStretch()
        return container

    @staticmethod
    def _action_button(icon_name: str, tooltip: str) -> QToolButton:
        button = QToolButton()
        button.setObjectName("VideoRowAction")
        button.setIcon(icon(icon_name, size=16))
        button.setIconSize(QSize(16, 16))
        button.setFixedSize(25, 25)
        button.setToolTip(tooltip)
        button.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        return button

    def set_videos(self, videos: list[Video], start_index: int = 0) -> None:
        self._updating = True
        self._start_index = start_index
        scroll_value = self.verticalScrollBar().value()
        self.setRowCount(0)
        self.thumb_cells = {}
        self.download_pills: dict[int, Pill] = {}    # v1.48.0: Download Status pill per row (live % / Queued)
        self.download_cells = {}                     # v1.48.1: Download Status cell per row (mock_7)
        self.failed_ids = set()
        self.row_checkboxes = {}
        self.videos = list(videos)
        self.setRowCount(len(self.videos))
        for row, video in enumerate(self.videos):
            self.setRowHeight(row, ui_scale.px(self.ROW_HEIGHT))
            pending = is_pending(video)   # v1.36.0: clipboard import placeholder row (fetching / failed)
            checkbox = sized_checkbox()
            checkbox.setEnabled(not pending)
            checkbox.setChecked(video.identifier in self.checked_ids and not pending)
            checkbox.toggled.connect(lambda checked, identifier=video.identifier: self._set_checked(identifier, checked))
            self.setCellWidget(row, 0, CheckCell(checkbox))
            if not pending:
                self.row_checkboxes[video.identifier] = checkbox

            number = QTableWidgetItem(str(start_index + row + 1))
            number.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.setItem(row, 1, number)

            if pending:   # v1.36.0: light placeholder (+ lime spinner while fetching), no media request
                self.setCellWidget(row, 2, self._thumb_wrapped(self._pending_thumb(video)))
                self._fill_pending_row(row, video)
                continue
            thumbnail = ThumbnailCell(video_thumbnail(video.thumbnail, 64, 44))
            thumbnail.setToolTip(video.caption)
            thumbnail.playClicked.connect(lambda identifier=video.identifier: self._thumb_clicked(identifier))
            key = self.thumbnails.request(video.url, video.local_path, video.thumbnail_url, video.thumbnail_path)
            thumbnail.key = key
            if key and self.thumbnails.image(key) is not None:
                thumbnail.set_image(self.thumbnails.image(key))
            self.thumb_cells[video.identifier] = thumbnail
            self.setCellWidget(row, 2, self._thumb_wrapped(thumbnail))

            caption = ElidedLabel(video.caption)
            caption.setStyleSheet("font-size:12px;font-weight:600;")
            self.setCellWidget(row, 3, self._caption_cell(video, caption) if video.import_state else caption)

            creator = creator_for(video.username)
            creator_widget = QWidget()
            creator_widget.setObjectName("VideoCell")
            creator_layout = QHBoxLayout(creator_widget)
            creator_layout.setContentsMargins(4, 0, 4, 0)
            creator_layout.setSpacing(6)
            creator_layout.addWidget(Avatar(20, creator.avatar, video.photo_path or creator.photo_path or None), alignment=Qt.AlignmentFlag.AlignVCenter)
            creator_layout.addWidget(ElidedLabel(video.username), stretch=1, alignment=Qt.AlignmentFlag.AlignVCenter)
            self.setCellWidget(row, 4, creator_widget)

            niche = video.niche or "—"
            pill = Pill(NICHE_SHORT_NAMES.get(niche, niche), *NICHE_COLORS.get(niche, ("#F0F0E9", "#626258")))
            pill.setToolTip(niche)
            self.setCellWidget(row, 5, self._wrapped(pill))
            for column, value in ((6, video.views), (7, video.likes)):
                label = QLabel(value)
                label.setAlignment(Qt.AlignmentFlag.AlignCenter)
                label.setStyleSheet("font-size:12px;")
                self.setCellWidget(row, column, label)

            url = ElidedLabel(video.url.replace("https://www.", "").replace("http://www.", ""))
            url.setStyleSheet("font-size:11px;color:#668E39;")
            self.setCellWidget(row, 8, url)
            if getattr(video, "source", "") == "online":   # v1.46.0 Online mix: not in the library yet
                self.setCellWidget(row, 9, self._wrapped(Pill("Not in library", "#EFEFEA", "#3C3C36")))
                self.setCellWidget(row, 10, self._wrapped(Pill("—", "#F7F7F3", "#8A8A80")))
            else:
                colors = STATUS_COLORS.get(video.download_status, ("#F1F1EC", "#55554E"))
                cell = ListDownloadCell(video.download_status, colors)
                cell.cancelRequested.connect(lambda identifier=video.identifier: self.cancelRequested.emit(identifier))
                cell.retryRequested.connect(lambda identifier=video.identifier: self.downloadRequested.emit(identifier))
                self.download_cells[video.identifier] = cell
                self.download_pills[video.identifier] = cell.pill
                self.setCellWidget(row, 9, cell)
                self.setCellWidget(row, 10, self._wrapped(Pill(video.upload_status, *STATUS_COLORS.get(video.upload_status, ("#F1F1EC", "#55554E")))))
                self.refresh_download_state(video.identifier)
            self.setCellWidget(row, 11, self._row_actions(video.identifier))
        self._updating = False
        self.update_select_all()
        self.resize_columns()
        self.verticalScrollBar().setValue(min(scroll_value, self.verticalScrollBar().maximum()))

    def set_download_text(self, identifier: int, text: str) -> None:
        """v1.48.0 API (kept): live download text changed -> v1.48.1 the row's state is re-read (``download_state_for``)
        and shown as mock_7 (bar / Queued chip / Downloaded / Failed · Retry + thumbnail ring)."""
        self.refresh_download_state(identifier)

    def _video_by_id(self, identifier: int) -> Video | None:
        return next((video for video in self.videos if video.identifier == identifier), None)

    def download_state(self, identifier: int) -> tuple[str, int, str, str]:
        """(state, percent, note, saved status) of a row: the page's queue + current record first
        (``download_state_for``), else this table's copy of the record."""
        if self.download_state_for is not None:
            try:
                state = self.download_state_for(identifier)
                if state is not None:
                    return tuple(state) + ("",) * (4 - len(state))
            except Exception:  # noqa: BLE001
                pass
        video = self._video_by_id(identifier)
        status = video.download_status if video is not None else ""
        return {"Downloaded": "downloaded", "Failed": "failed"}.get(status, ""), 0, "", status

    def refresh_download_state(self, identifier: int) -> None:
        """v1.48.1 (mock_7): status cell, thumbnail ring and the light red tint of a failed row."""
        cell = self.download_cells.get(identifier)
        if cell is None:
            return
        video = self._video_by_id(identifier)
        state, percent, note, status = self.download_state(identifier)
        try:
            if status:
                cell.set_status(status, STATUS_COLORS.get(status, ("#F1F1EC", "#55554E")))
            cell.set_state(state, percent, note, getattr(video, "download_error", "") if video is not None else "")
            thumb = self.thumb_cells.get(identifier)
            if thumb is not None:
                thumb.set_download_state(state, percent)
        except RuntimeError:          # the row was rebuilt (widget deleted)
            self.download_cells.pop(identifier, None)
            return
        self._tint_row(identifier, state == "failed")

    def row_tinted(self, identifier: int) -> bool:
        return identifier in self.failed_ids

    def _tint_row(self, identifier: int, failed: bool) -> None:
        """Light red row of a failed download (mock_7), painted across the whole row in ``paintEvent``."""
        if (identifier in self.failed_ids) == failed:
            return
        if failed:
            self.failed_ids.add(identifier)
        else:
            self.failed_ids.discard(identifier)
        self.viewport().update()

    def paintEvent(self, event) -> None:  # noqa: N802 - Qt name
        if self.failed_ids:
            from PySide6.QtGui import QColor, QPainter

            painter = QPainter(self.viewport())
            width = self.viewport().width()
            for row, video in enumerate(self.videos):
                if video.identifier in self.failed_ids:
                    painter.fillRect(0, self.rowViewportPosition(row), width, self.rowHeight(row) - 1,
                                     QColor(FAILED_ROW_TINT))
            painter.end()
        super().paintEvent(event)

    def _thumb_clicked(self, identifier: int) -> None:
        """Thumbnail Play: plays in Video Details; on a queued / downloading row it opens Cancel, on a failed row it
        retries (the card ring's behaviour)."""
        state = self.download_state(identifier)[0]
        cell = self.download_cells.get(identifier)
        if state in DL_ACTIVE and cell is not None:
            cell.show_cancel_menu()
        elif state == "failed":
            self.downloadRequested.emit(identifier)
        else:
            self.playRequested.emit(identifier)

    @staticmethod
    def _thumb_wrapped(widget: QWidget) -> QWidget:
        container = QWidget()
        container.setObjectName("VideoCell")
        layout = QHBoxLayout(container)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(widget, alignment=Qt.AlignmentFlag.AlignCenter)
        return container

    def _thumbnail_ready(self, key: str, image) -> None:
        for cell in self.thumb_cells.values():
            if cell.key == key:
                cell.set_image(image)

    @staticmethod
    def _pending_thumb(video: Video) -> QWidget:
        frame = QLabel()
        frame.setObjectName("VideoImportThumb")
        frame.setProperty("state", video.import_state)
        frame.setFixedSize(ui_scale.px(64), ui_scale.px(44))
        if video.import_state == "fetching":
            layout = QHBoxLayout(frame)
            layout.setContentsMargins(0, 0, 0, 0)
            layout.addWidget(ImportSpinner(ui_scale.px(18)), alignment=Qt.AlignmentFlag.AlignCenter)
        return frame

    def _fill_pending_row(self, row: int, video: Video) -> None:
        """v1.36.0: the rest of a fetching / failed clipboard import row: state + link (or reason), "—" counts,
        no creator / niche yet, grey statuses, actions disabled (failed: Retry)."""
        caption = ElidedLabel(video.caption)
        caption.setStyleSheet("font-size:12px;font-weight:600;")
        caption.setToolTip(video.url)
        self.setCellWidget(row, 3, self._caption_cell(video, caption))
        self.setCellWidget(row, 4, QWidget())
        self.cellWidget(row, 4).setObjectName("VideoCell")
        self.setCellWidget(row, 5, self._wrapped(Pill("—")))
        for column, value in ((6, video.views), (7, video.likes)):
            label = QLabel(value)
            label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            label.setStyleSheet("font-size:12px;")
            self.setCellWidget(row, column, label)
        url = ElidedLabel(video.url.replace("https://www.", "").replace("http://www.", ""))
        url.setStyleSheet("font-size:11px;color:#668E39;")
        self.setCellWidget(row, 8, url)
        self.setCellWidget(row, 9, self._wrapped(Pill(video.download_status)))
        self.setCellWidget(row, 10, self._wrapped(Pill(video.upload_status)))
        self.setCellWidget(row, 11, self._pending_actions(video))

    @staticmethod
    def _caption_cell(video: Video, caption: ElidedLabel) -> QWidget:
        """v1.36.0: clipboard import state before the caption: spinner + "Fetching...", "Ready" or "Failed" + reason."""
        widget = QWidget()
        widget.setObjectName("VideoCell")
        widget.setProperty("importState", video.import_state)
        layout = QHBoxLayout(widget)
        layout.setContentsMargins(0, 0, 4, 0)
        layout.setSpacing(6)
        badge = QLabel(state_label(video.import_state))
        badge.setObjectName("VideoImportBadge")
        badge.setProperty("state", video.import_state)
        layout.addWidget(badge, alignment=Qt.AlignmentFlag.AlignVCenter)
        if video.import_state == "failed":
            caption.setText(video.import_error or "Could not fetch this video")
            caption.setObjectName("VideoImportError")
            caption.setStyleSheet("")
            caption.setToolTip(f"{video.url}\n{video.import_error}")
        layout.addWidget(caption, stretch=1, alignment=Qt.AlignmentFlag.AlignVCenter)
        return widget

    def _pending_actions(self, video: Video) -> QWidget:
        """v1.36.0: a fetching row has no actions yet; a failed row offers Retry."""
        widget = QWidget()
        widget.setObjectName("VideoCell")
        layout = QHBoxLayout(widget)
        layout.setContentsMargins(1, 0, 1, 0)
        layout.setSpacing(3)
        if video.import_state == "failed":
            retry = QToolButton()
            retry.setObjectName("VideoRowRetry")
            retry.setText(" Retry")
            retry.setIcon(icon("refresh", size=14))
            retry.setIconSize(QSize(14, 14))
            retry.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
            retry.setToolTip("Fetch this video again")
            retry.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
            retry.clicked.connect(lambda: self.retryRequested.emit(video.identifier))
            layout.addWidget(retry)
        else:
            for name, tip in (("play", "Fetching..."), ("download", "Fetching..."), ("copy", "Fetching..."),
                              ("more", "Fetching...")):
                button = self._action_button(name, tip)
                button.setEnabled(False)
                layout.addWidget(button)
        layout.addStretch()
        return widget

    def _row_actions(self, identifier: int) -> QWidget:
        widget = QWidget()
        widget.setObjectName("VideoCell")
        layout = QHBoxLayout(widget)
        layout.setContentsMargins(1, 0, 1, 0)
        layout.setSpacing(3)
        play = self._action_button("play", "Play video in Video Details")
        play.clicked.connect(lambda: self.playRequested.emit(identifier))
        layout.addWidget(play)
        video = self._video_by_id(identifier)
        tip = {"Failed": "Retry download", "Downloaded": "Downloaded"}.get(getattr(video, "download_status", ""),
                                                                         "Download this video")
        if video is not None and getattr(video, "source", "") == "online":
            tip = "Download into the library"
        download = self._action_button("download", tip)
        download.setObjectName("VideoRowDownload")     # v1.48.1: one-click single download (same queue as the grid)
        download.clicked.connect(lambda: self.downloadRequested.emit(identifier))
        layout.addWidget(download)
        copy = self._action_button("copy", "Copy caption")
        copy.clicked.connect(lambda: self.copy_caption(identifier))
        layout.addWidget(copy)
        more = self._action_button("more", "More video actions")
        more.setMenu(self.row_menu(identifier, more))
        more.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        layout.addWidget(more)
        return widget

    def row_menu(self, identifier: int, parent: QWidget | None = None, video: Video | None = None) -> QMenu:
        """The row's 3-dots menu. v1.32.0: also opened by the Reels Grid card 3-dots (same actions, same signals)."""
        video = video or next((item for item in self.videos if item.identifier == identifier), None)
        menu = QMenu(parent)
        if video is not None and getattr(video, "source", "") == "online":
            # v1.46.0 Online mix: the video is not in the library yet - no edit / delete / upload actions
            menu.addAction("Download to library", lambda: self.downloadRequested.emit(identifier))
            menu.addAction("Add to library", lambda: self.addToLibraryRequested.emit(identifier))
            menu.addAction("Add to Favorites", lambda: self.favoriteRequested.emit(identifier))
            menu.addAction("Open on platform", lambda: self.openRequested.emit(identifier))
            menu.addAction("Copy link", lambda: QApplication.clipboard().setText(video.url))
            return menu
        if video is not None and video.download_status == "Downloaded" and video.local_path:
            # v1.65.6 (mock_ms_card.png): Play / Open folder, then the Music Swap actions
            menu.addAction(app_icon("play", "#1A1A17", 15), "Play", lambda: self.playRequestedMenu.emit(identifier))
            menu.addAction(app_icon("folder", "#1A1A17", 15), "Open folder",
                           lambda: self.openFolderRequested.emit(identifier))
            menu.addSeparator()
            status = getattr(video, "music_status", "")
            busy = status in ("Waiting", "Checking", "Swapping") and self.music_busy(identifier)
            if busy:
                menu.addAction(app_icon("close", "#B5544E", 15), "Cancel music swap",
                               lambda: self.musicCancelRequested.emit(identifier))
            else:
                menu.addAction(app_icon("music", "#1A1A17", 15),
                               "Swap music again" if status in ("New music", "Muted", "Music kept") else "Swap music",
                               lambda: self.musicSwapRequested.emit(identifier))
            many = len(self.checked_ids | {identifier})
            if many > 1:
                menu.addAction(app_icon("music", "#1A1A17", 15), f"Swap music for {many} selected",
                               lambda: self.musicSwapManyRequested.emit())
            review = menu.addAction(app_icon("eye", "#1A1A17", 15), "Review new music",
                                    lambda: self.musicReviewRequested.emit(identifier))
            review.setEnabled(status in ("New music", "Muted", "Music kept"))
            restore = menu.addAction(app_icon("refresh", "#1A1A17", 15), "Restore original music",
                                     lambda: self.musicRestoreRequested.emit(identifier))
            restore.setEnabled(bool(self.has_original(video)))
            menu.addSeparator()
        menu.addAction("Mark as Uploaded", lambda: self._mark_uploaded(identifier))
        # v1.44.0 real downloads: caption + file actions (the page decides what each one does)
        menu.addAction("Copy caption", lambda: self.copyCaptionRequested.emit(identifier))
        if not (video is not None and video.download_status == "Downloaded" and video.local_path):
            open_folder = menu.addAction("Open folder", lambda: self.openFolderRequested.emit(identifier))
            open_folder.setEnabled(bool(video and video.local_path))
        if video is not None and video.download_status == "Failed":
            menu.addAction("Retry download", lambda: self.downloadRequested.emit(identifier))
        menu.addAction("Edit Video", lambda: self.editRequested.emit(identifier))
        favorite = bool(video and video.favorite)
        menu.addAction("Remove from Favorites" if favorite else "Add to Favorites",
                       lambda: self.favoriteRequested.emit(identifier))
        menu.addAction("Delete Video", lambda: self.deleteRequested.emit(identifier))
        return menu

    def music_busy(self, identifier: int) -> bool:
        """True while the Music Swap queue holds this video (waiting or running)."""
        from app.services.music_swap import music_queue

        return bool(music_queue().state(identifier - _offset()))

    @staticmethod
    def has_original(video) -> bool:
        from app.services.music_swap import original_of

        return bool(original_of(video.local_path))

    def copy_caption(self, identifier: int) -> None:
        video = next((item for item in self.videos if item.identifier == identifier), None)
        if video is not None:
            QApplication.clipboard().setText(video.caption)

    def _mark_uploaded(self, identifier: int) -> None:
        self.uploadRequested.emit(identifier)

    def _cell_clicked(self, row: int, column: int) -> None:
        if 0 <= row < len(self.videos) and not is_pending(self.videos[row]):
            self.videoSelected.emit(self.videos[row].identifier)

    def _set_checked(self, identifier: int, checked: bool) -> None:
        if checked:
            self.checked_ids.add(identifier)
        else:
            self.checked_ids.discard(identifier)
        self.update_select_all()
        self.selectionChanged.emit()

    def _toggle_page(self, state: int) -> None:
        """Header master box: tick / untick every row on THIS page (v1.48.1: in place, no table rebuild)."""
        if self._updating:
            return
        checked = state == Qt.CheckState.Checked.value
        self.set_page_checked(checked)

    def set_page_checked(self, checked: bool) -> None:
        for video in self.videos:
            if checked and not is_pending(video):
                self.checked_ids.add(video.identifier)
            else:
                self.checked_ids.discard(video.identifier)
        self._sync_row_boxes()
        self.update_select_all()
        self.selectionChanged.emit()

    def _sync_row_boxes(self) -> None:
        for identifier, box in list(self.row_checkboxes.items()):
            try:
                box.blockSignals(True)
                box.setChecked(identifier in self.checked_ids)
                box.blockSignals(False)
            except RuntimeError:
                self.row_checkboxes.pop(identifier, None)

    def update_select_all(self) -> None:
        self.select_all.blockSignals(True)
        rows = [video for video in self.videos if not is_pending(video)]
        self.select_all.setChecked(bool(rows) and all(video.identifier in self.checked_ids for video in rows))
        self.select_all.blockSignals(False)

    def clear_checked(self) -> None:
        self.checked_ids.clear()
        self._sync_row_boxes()
        self.update_select_all()
        self.selectionChanged.emit()

    def column_widths(self, viewport_width: int) -> dict[int, int]:
        """v1.30.0: fixed columns scale with the UI; the Caption column takes all the extra width (min 120 design px,
        below that the table scrolls horizontally inside its panel)."""
        px = ui_scale.px
        widths = {column: px(width) for column, width in self.FIXED_COLUMNS.items()}
        widths[3] = max(px(self.CAPTION_MIN), viewport_width - sum(widths.values()) - px(16))
        return widths

    def apply_ui_scale(self) -> None:
        """Re-apply row heights / column widths when the shared UI factor changed."""
        factor = ui_scale.current_factor()
        if factor == self._scale_factor:
            return
        self._scale_factor = factor
        for row in range(self.rowCount()):
            self.setRowHeight(row, ui_scale.px(self.ROW_HEIGHT))
        for cell in self.thumb_cells.values():
            cell.apply_ui_scale()
        self.resize_columns()

    def resize_columns(self) -> None:
        for column, width in self.column_widths(self.viewport().width()).items():
            self.setColumnWidth(column, width)
        self._place_select_all()

    def _place_select_all(self) -> None:
        """Header Select-All box centred in column 0 exactly like the row boxes (follows scroll / resize)."""
        header = self.horizontalHeader()
        x = header.sectionViewportPosition(0) + (header.sectionSize(0) - self.select_all.width()) // 2
        y = (header.height() - self.select_all.height()) // 2
        self.select_all.move(x, max(0, y))
        self.select_all.setVisible(header.sectionViewportPosition(0) + header.sectionSize(0) > 0)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self.resize_columns()


def _offset() -> int:
    from app.data.video_data import SAVED_VIDEO_OFFSET

    return SAVED_VIDEO_OFFSET
