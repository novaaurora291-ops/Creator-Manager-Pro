from PySide6.QtCore import QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QCursor, QImage, QPainter, QPainterPath, QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QSizePolicy,
    QTableWidget,
    QTableWidgetItem,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from app import theme
from app.data.demo_mode import demo_data_enabled
from app.data.sample_data import VIDEOS
from app.resources.artwork import video_thumbnail
from app.resources.icons import icon
from app.widgets.common import Card, Pill, SectionHeader, ViewAllButton


HEADERS = ["#", "Thumbnail", "Creator", "Caption", "Views", "Likes", "Download", "Upload", "Status", "Action"]
COLUMN_WIDTHS = [34, 78, 136, 166, 60, 58, 104, 86, 86, 112]
ROW_HEIGHT = 26  # v1.34.0 (was 36)
THUMB_W, THUMB_H = 46, 22


def thumb_pixmap(image: QImage | None, width: int = THUMB_W, height: int = THUMB_H) -> QPixmap:
    """v1.48.1: rounded, centre-cropped video thumbnail; no image -> a neutral grey tile with a small play mark
    (never a fake face)."""
    from app.ui_scale import cover_source_rect

    scale = 2
    pixmap = QPixmap(width * scale, height * scale)
    pixmap.setDevicePixelRatio(scale)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    rect = QRectF(0, 0, width, height)
    path = QPainterPath()
    path.addRoundedRect(rect, 4, 4)
    painter.setClipPath(path)
    if image is not None and not image.isNull():
        x, y, w, h = cover_source_rect(image.width(), image.height(), width, height)
        painter.drawImage(rect, image, QRectF(x, y, w, h))
    else:
        painter.fillRect(rect, QColor(theme.c("#ECECE6")))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(theme.c("#A9A9A0")))
        cx, cy = width / 2, height / 2
        from PySide6.QtCore import QPointF
        from PySide6.QtGui import QPolygonF

        painter.drawPolygon(QPolygonF([QPointF(cx - 3, cy - 4), QPointF(cx - 3, cy + 4), QPointF(cx + 4, cy)]))
    painter.end()
    return pixmap


class RecentVideosCard(Card):
    """v1.46.2: ``videos`` = the newest library videos as row dicts (app/services/dashboard_data.py); the sample rows
    only with CMP_DEMO_DATA=1. An empty list shows 'No videos yet'."""

    viewAllClicked = Signal()

    def __init__(self, videos=None, parent: QWidget | None = None):
        super().__init__(parent)
        self.setFixedHeight(200)  # v1.34.0: compact rows so the Dashboard fits a maximized window (was 298)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(17, 9, 13, 7)
        layout.setSpacing(3)
        header = SectionHeader("Recent Videos")
        button = ViewAllButton()
        button.clicked.connect(self.viewAllClicked)
        header.actions.addWidget(button)
        layout.addWidget(header)

        table = QTableWidget(0, len(HEADERS))
        self.table = table
        table.setObjectName("RecentVideosTable")
        table.setHorizontalHeaderLabels(HEADERS)
        table.verticalHeader().setVisible(False)
        table.setShowGrid(False)
        table.setAlternatingRowColors(False)
        table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        table.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        table.setTextElideMode(Qt.TextElideMode.ElideRight)
        table.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        table.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        table.setHorizontalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        table.verticalHeader().setDefaultSectionSize(ROW_HEIGHT)
        table.verticalHeader().setMinimumSectionSize(ROW_HEIGHT)
        table.horizontalHeader().setFixedHeight(24)
        table.horizontalHeader().setHighlightSections(False)
        table.horizontalHeader().setStretchLastSection(False)
        table.horizontalHeader().setStyleSheet("QHeaderView { background:#FFFFFF; }")
        table.horizontalHeader().setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        for column, width in enumerate(COLUMN_WIDTHS):
            table.horizontalHeader().setSectionResizeMode(column, QHeaderView.ResizeMode.Fixed)
            table.setColumnWidth(column, width)
        # v1.34.0: the Caption column takes the spare width so the columns spread across the card (owner's mockup)
        table.horizontalHeader().setMinimumSectionSize(30)
        table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        for column in (0, 1, 4, 5, 6, 7, 8, 9):
            alignment = Qt.AlignmentFlag.AlignRight if column in (4, 5) else Qt.AlignmentFlag.AlignCenter
            table.horizontalHeaderItem(column).setTextAlignment(alignment | Qt.AlignmentFlag.AlignVCenter)

        layout.addWidget(table)
        self.empty_label = QLabel("No videos yet. Add videos in Video Manager or Excel Sync.")
        self.empty_label.setObjectName("DashboardEmptyText")
        self.empty_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_label.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Expanding)  # header stays on top
        layout.addWidget(self.empty_label)
        self.set_videos((VIDEOS if demo_data_enabled() else []) if videos is None else videos)

    def _provider(self):
        from app.widgets.video_thumbs import thumbnail_provider

        provider = thumbnail_provider()
        if not getattr(self, "_provider_connected", False):
            provider.ready.connect(self._thumbnail_ready)
            self._provider_connected = True
        return provider

    def _thumbnail_ready(self, key: str, image) -> None:
        label = self.thumb_labels.get(key)
        if label is None:
            return
        try:
            label.setPixmap(thumb_pixmap(image))
        except RuntimeError:
            self.thumb_labels.pop(key, None)

    def set_videos(self, videos) -> None:
        table = self.table
        self.thumb_labels: dict = {}
        self.videos = [dict(video) for video in videos or []]
        table.clearContents()
        table.setRowCount(len(self.videos))
        self.empty_label.setVisible(not self.videos)
        table.setVisible(bool(self.videos))
        for row, video in enumerate(self.videos):
            table.setRowHeight(row, ROW_HEIGHT)
            number = QTableWidgetItem(str(row + 1))
            number.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            table.setItem(row, 0, number)

            thumbnail = QLabel()
            thumbnail.setObjectName("RecentVideoThumb")
            thumbnail.setAlignment(Qt.AlignmentFlag.AlignCenter)
            if any(video.get(key) for key in ("url", "local_path", "thumbnail_url", "thumbnail_path")):
                # v1.48.1: the real video thumbnail (Video Manager's provider: local frame / saved file / platform)
                provider = self._provider()
                key = provider.request(video.get("url", ""), video.get("local_path", ""),
                                       video.get("thumbnail_url", ""), video.get("thumbnail_path", ""))
                thumbnail.setProperty("thumbKey", key)
                thumbnail.setPixmap(thumb_pixmap(provider.image(key) if key else None))
                if key:
                    self.thumb_labels[key] = thumbnail
            else:            # demo rows (CMP_DEMO_DATA=1) keep their sample art
                thumbnail.setPixmap(video_thumbnail(video["creator"], THUMB_W, THUMB_H))
            table.setCellWidget(row, 1, thumbnail)

            for column, key in ((2, "username"), (3, "caption"), (4, "views"), (5, "likes")):
                item = QTableWidgetItem(video[key])
                item.setToolTip(video[key])
                if column == 2:
                    font = item.font()
                    font.setBold(True)
                    item.setFont(font)
                if column in (4, 5):
                    item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                table.setItem(row, column, item)

            download_colors = ("#E7FBD2", "#5A7F35") if video["download"] == "Downloaded" else ("#DFF4FF", "#3183A1")
            table.setCellWidget(row, 6, self._pill(video["download"], *download_colors))
            table.setCellWidget(row, 7, self._pill(video["upload"], "#FFF0DF", "#AD7A43"))
            status_colors = ("#E1F4FD", "#3486A0") if video["status"] == "Ready" else ("#F0E6FF", "#865CB0")
            table.setCellWidget(row, 8, self._pill(video["status"], *status_colors))
            table.setCellWidget(row, 9, self._actions())

    @staticmethod
    def _pill(text: str, background: str, foreground: str) -> QWidget:
        wrapper = QWidget()
        layout = QHBoxLayout(wrapper)
        layout.setContentsMargins(2, 0, 2, 0)
        layout.addStretch()
        layout.addWidget(Pill(text, background, foreground))
        layout.addStretch()
        return wrapper

    @staticmethod
    def _actions() -> QWidget:
        wrapper = QWidget()
        layout = QHBoxLayout(wrapper)
        layout.setContentsMargins(1, 0, 1, 0)
        layout.setSpacing(4)
        layout.addStretch()
        for name, tooltip in (("play", "Preview video"), ("folder", "Open containing folder"), ("more", "More actions")):
            button = QToolButton()
            button.setIcon(icon(name, size=18))
            button.setIconSize(QSize(18, 18))
            button.setFixedSize(24, 24)
            button.setToolTip(tooltip)
            button.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
            layout.addWidget(button)
        layout.addStretch()
        return wrapper
