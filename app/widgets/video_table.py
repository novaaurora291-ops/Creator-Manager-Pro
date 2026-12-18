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
from app.widgets.avatar import Avatar
from app.widgets.common import ElidedLabel, Pill
from app.widgets.import_state import ImportSpinner, is_pending, state_label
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
    copyCaptionRequested = Signal(int)   # v1.44.0: row / card menu "Copy caption" (final caption of the download)
    openFolderRequested = Signal(int)    # v1.44.0: row / card menu "Open folder" (the downloaded file in Explorer)
    addToLibraryRequested = Signal(int)  # v1.46.0 Online mix: card / row menu "Add to library" (no download)

    ROW_HEIGHT = 56  # design px (v1.30.0: scaled with the shared UI factor)
    # v1.30.0: Niche 92 -> 100 and Download Status 102 -> 112 design px ("Barber Cuts" / "Downloading" pills fit)
    FIXED_COLUMNS = {0: CHECK_COLUMN_WIDTH, 1: 28, 2: 72, 4: 136, 5: 100, 6: 54, 7: 54, 8: 88, 9: 112, 10: 96, 11: 112}
    CAPTION_MIN = 120

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self._scale_factor = ui_scale.current_factor()
        ui_scale.set_no_scale(self)  # v1.30.0: rows / columns sized by apply_ui_scale() + column_widths()
        self.videos: list[Video] = []
        self.checked_ids: set[int] = set()
        self.download_text_for = None     # v1.48.0: callable(identifier) -> "42%" / "Queued" / "" (set by the page)
        self.download_pills: dict = {}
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

            number = QTableWidgetItem(str(start_index + row + 1))
            number.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.setItem(row, 1, number)

            if pending:   # v1.36.0: light placeholder (+ lime spinner while fetching), no media request
                self.setCellWidget(row, 2, self._thumb_wrapped(self._pending_thumb(video)))
                self._fill_pending_row(row, video)
                continue
            thumbnail = ThumbnailCell(video_thumbnail(video.thumbnail, 64, 44))
            thumbnail.setToolTip(video.caption)
            thumbnail.playClicked.connect(lambda identifier=video.identifier: self.playRequested.emit(identifier))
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
                live = self.download_text_for(video.identifier) if self.download_text_for else ""
                status = "Downloading" if live else video.download_status
                pill = Pill(live or video.download_status, *STATUS_COLORS.get(status, ("#F1F1EC", "#55554E")))
                self.download_pills[video.identifier] = pill
                self.setCellWidget(row, 9, self._wrapped(pill))
                self.setCellWidget(row, 10, self._wrapped(Pill(video.upload_status, *STATUS_COLORS.get(video.upload_status, ("#F1F1EC", "#55554E")))))
            self.setCellWidget(row, 11, self._row_actions(video.identifier))
        self._updating = False
        self.update_select_all()
        self.resize_columns()
        self.verticalScrollBar().setValue(min(scroll_value, self.verticalScrollBar().maximum()))

    def set_download_text(self, identifier: int, text: str) -> None:
        """v1.48.0 List View: live download text in the Download Status column ("42%", "Queued"; '' = the status)."""
        pill = self.download_pills.get(identifier)
        if pill is None:
            return
        try:
            video = next((video for video in self.videos if video.identifier == identifier), None)
            pill.setText(text or (video.download_status if video is not None else pill.text()))
            pill.setToolTip(f"Downloading {text}" if text and text.endswith("%") else "")
        except RuntimeError:          # the row was rebuilt (widget deleted)
            self.download_pills.pop(identifier, None)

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
        download = self._action_button("download", "Download demo video")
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
        menu.addAction("Mark as Uploaded", lambda: self._mark_uploaded(identifier))
        # v1.44.0 real downloads: caption + file actions (the page decides what each one does)
        menu.addAction("Copy caption", lambda: self.copyCaptionRequested.emit(identifier))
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
        if self._updating:
            return
        checked = state == Qt.CheckState.Checked.value
        for video in self.videos:
            if checked and not is_pending(video):
                self.checked_ids.add(video.identifier)
            else:
                self.checked_ids.discard(video.identifier)
        self.set_videos(self.videos, self._start_index)
        self.selectionChanged.emit()

    def update_select_all(self) -> None:
        self.select_all.blockSignals(True)
        rows = [video for video in self.videos if not is_pending(video)]
        self.select_all.setChecked(bool(rows) and all(video.identifier in self.checked_ids for video in rows))
        self.select_all.blockSignals(False)

    def clear_checked(self) -> None:
        self.checked_ids.clear()
        self.set_videos(self.videos, self._start_index)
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
