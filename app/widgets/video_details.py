from PySide6.QtCore import QSize, Qt, QTimer, Signal
from PySide6.QtGui import QCursor
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QStackedLayout,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from app.data.video_data import Video
from app.resources.icons import icon
from app.widgets.common import ElidedLabel, IconLabel, Pill
from app.widgets.video_player import InlineVideoPlayer
from app.widgets.video_table import STATUS_COLORS


class VideoDetailsPanel(QFrame):
    backRequested = Signal()
    playRequested = Signal(int)
    openRequested = Signal(int)
    downloadRequested = Signal(int)
    uploadRequested = Signal(int)
    editRequested = Signal(int)
    deleteRequested = Signal(int)

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("DetailsCard")
        self.video: Video | None = None
        self.stack = QStackedLayout(self)
        self.stack.setContentsMargins(0, 0, 0, 0)
        self.empty_page = self._build_empty()
        self.content = self._build_content()
        self.stack.addWidget(self.empty_page)
        self.stack.addWidget(self.content)

    def minimumSizeHint(self):
        return QSize(0, self.layout().sizeHint().height())

    def _build_empty(self) -> QWidget:
        widget = QWidget()
        layout = QVBoxLayout(widget)
        layout.setContentsMargins(28, 45, 28, 45)
        layout.addStretch()
        title = QLabel("Select a video")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        title.setStyleSheet("font-size:18px;font-weight:700;")
        layout.addWidget(title)
        text = QLabel("Choose a video from the table to see its details and quick actions.")
        text.setAlignment(Qt.AlignmentFlag.AlignCenter)
        text.setWordWrap(True)
        text.setStyleSheet("font-size:12px;color:#77776F;")
        layout.addWidget(text)
        layout.addStretch()
        return widget

    def _build_content(self) -> QWidget:
        widget = QWidget()
        layout = QVBoxLayout(widget)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.setSpacing(9)
        header = QHBoxLayout()
        title = QLabel("Video Details")
        self.header_title = title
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

        # v1.24.0: Play Video plays inside this panel; the WebView2 Reel preview is the fallback only.
        self.preview = InlineVideoPlayer()
        self.preview.fallbackRequested.connect(lambda: self._emit(self.playRequested))
        self.preview.expandedChanged.connect(self._set_expanded)
        layout.addWidget(self.preview)
        # v1.25.0: everything below the player lives in one body widget, hidden while the player is expanded.
        outer_layout = layout
        self.details_body = QWidget()
        layout = QVBoxLayout(self.details_body)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(9)
        outer_layout.addWidget(self.details_body)
        self.caption = QLabel()
        self.caption.setWordWrap(True)
        self.caption.setStyleSheet("font-size:14px;font-weight:700;")
        layout.addWidget(self.caption)

        status_row = QHBoxLayout()
        status_row.setSpacing(8)
        self.download_status = Pill("Pending")
        self.upload_status = Pill("Pending")
        status_row.addWidget(self.download_status)
        status_row.addWidget(self.upload_status)
        status_row.addStretch()
        layout.addLayout(status_row)

        grid = QGridLayout()
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(5)
        self.values = {}
        rows = (
            ("user", "Creator", "username"),
            ("tag", "Niche", "niche"),
            ("tag", "Sub-Niche", "sub_niches"),
            ("volume", "Audio Type", "audio_types"),
            ("instagram", "Platform", "platform"),
            ("map-pin", "Country", "country"),
        )
        for row, (icon_name, caption, key) in enumerate(rows):
            grid.addWidget(IconLabel(icon_name, 15, "#55554E"), row, 0)
            label = QLabel(caption)
            label.setStyleSheet("font-size:11px;color:#66665E;")
            grid.addWidget(label, row, 1)
            value = ElidedLabel("—")
            value.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            value.setStyleSheet("font-size:11px;")
            grid.addWidget(value, row, 2)
            self.values[key] = value
        grid.setColumnStretch(1, 1)
        grid.setColumnStretch(2, 1)
        layout.addLayout(grid)

        statistics = QHBoxLayout()
        statistics.setSpacing(7)
        views_card, self.views_value = self._stat_card("chart", "Views")
        likes_card, self.likes_value = self._stat_card("bookmark-star", "Likes")
        date_card, self.date_added = self._stat_card("calendar", "Date Added")
        for card in (views_card, likes_card, date_card):
            statistics.addWidget(card, stretch=1)
        layout.addLayout(statistics)
        layout.addWidget(self._build_caption_card())
        layout.addWidget(self._build_source_card())

        actions_title = QLabel("Quick Actions")
        actions_title.setStyleSheet("font-size:15px;font-weight:700;")
        layout.addWidget(actions_title)
        actions = QGridLayout()
        actions.setHorizontalSpacing(9)
        actions.setVerticalSpacing(9)
        self.open_button = self._button("  Open Source URL", "OpenCreatorButton", "external-link", self.openRequested)
        self.download_button = self._button("  Download Video", "SecondaryButton", "download", self.downloadRequested)
        self.upload_button = self._button("  Mark as Uploaded", "SecondaryButton", "upload-cloud", self.uploadRequested)
        self.edit_button = self._button("  Edit Video", "SecondaryButton", "pencil", self.editRequested)
        actions.addWidget(self.open_button, 0, 0)
        actions.addWidget(self.download_button, 0, 1)
        actions.addWidget(self.upload_button, 1, 0)
        actions.addWidget(self.edit_button, 1, 1)
        layout.addLayout(actions)
        delete = self._button("  Delete Video", "DangerButton", "trash", self.deleteRequested, "#C64D4D")
        layout.addWidget(delete)
        return widget

    @property
    def expanded(self) -> bool:
        return self.preview.expanded

    def _set_expanded(self, expanded: bool) -> None:
        """Expanded player: video from under the header to the panel bottom; details hidden, header kept."""
        self.details_body.setVisible(not expanded)
        self.updateGeometry()
        scroll = self.parentWidget()
        while scroll is not None and not hasattr(scroll, "verticalScrollBar"):
            scroll = scroll.parentWidget()
        if scroll is not None:
            scroll.verticalScrollBar().setValue(0)

    @staticmethod
    def _stat_card(icon_name: str, caption: str) -> tuple[QFrame, ElidedLabel]:
        card = QFrame()
        card.setObjectName("VideoStatCard")
        card.setFixedHeight(57)
        card.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        layout = QVBoxLayout(card)
        layout.setContentsMargins(7, 5, 7, 5)
        layout.setSpacing(2)
        header = QHBoxLayout()
        header.setSpacing(4)
        header.addWidget(IconLabel(icon_name, 13, "#668E39"))
        label = QLabel(caption)
        label.setStyleSheet("font-size:10px;color:#66665E;")
        header.addWidget(label)
        header.addStretch()
        layout.addLayout(header)
        value = ElidedLabel("—")
        value.setAlignment(Qt.AlignmentFlag.AlignCenter)
        value.setStyleSheet("font-size:12px;font-weight:700;")
        layout.addWidget(value)
        return card, value

    def _build_caption_card(self) -> QFrame:
        card = QFrame()
        card.setObjectName("VideoCaptionCard")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(10, 8, 10, 9)
        layout.setSpacing(5)
        header = QHBoxLayout()
        header.addWidget(IconLabel("file", 14, "#55554E"))
        title = QLabel("Caption")
        title.setStyleSheet("font-size:12px;font-weight:700;")
        header.addWidget(title)
        header.addStretch()
        self.caption_copy_button = QPushButton(" Copy")
        self.caption_copy_button.setObjectName("VideoCopyButton")
        self.caption_copy_button.setIcon(icon("copy", size=13))
        self.caption_copy_button.setFixedHeight(28)
        self.caption_copy_button.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.caption_copy_button.clicked.connect(self.copy_caption)
        header.addWidget(self.caption_copy_button)
        layout.addLayout(header)
        self.caption_text = QLabel()
        self.caption_text.setWordWrap(True)
        self.caption_text.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.caption_text.setStyleSheet("font-size:11px;color:#55554E;")
        layout.addWidget(self.caption_text)
        return card

    def _build_source_card(self) -> QFrame:
        card = QFrame()
        card.setObjectName("VideoSourceCard")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(10, 8, 10, 9)
        layout.setSpacing(6)
        header = QHBoxLayout()
        header.addWidget(IconLabel("external-link", 14, "#55554E"))
        title = QLabel("Source URL")
        title.setStyleSheet("font-size:12px;font-weight:700;")
        header.addWidget(title)
        header.addStretch()
        layout.addLayout(header)
        source_row = QHBoxLayout()
        source_row.setSpacing(6)
        self.source_url = QLabel()
        self.source_url.setWordWrap(True)
        self.source_url.setMinimumWidth(0)
        self.source_url.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self.source_url.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.source_url.setStyleSheet("font-size:10px;color:#668E39;")
        source_row.addWidget(self.source_url, stretch=1)
        self.url_copy_button = QPushButton("Copy")
        self.url_copy_button.setObjectName("VideoCopyButton")
        self.url_copy_button.setIcon(icon("copy", size=13))
        self.url_copy_button.setFixedHeight(28)
        self.url_copy_button.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.url_copy_button.clicked.connect(self.copy_url)
        source_row.addWidget(self.url_copy_button, alignment=Qt.AlignmentFlag.AlignTop)
        self.url_open_button = QToolButton()
        self.url_open_button.setObjectName("VideoCopyButton")
        self.url_open_button.setIcon(icon("external-link", size=14))
        self.url_open_button.setFixedSize(28, 28)
        self.url_open_button.setToolTip("Open URL")
        self.url_open_button.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.url_open_button.clicked.connect(lambda: self._emit(self.openRequested))
        source_row.addWidget(self.url_open_button, alignment=Qt.AlignmentFlag.AlignTop)
        layout.addLayout(source_row)
        return card

    def _button(self, text: str, object_name: str, icon_name: str, signal: Signal, color: str = "#171717") -> QPushButton:
        button = QPushButton(text)
        button.setObjectName(object_name)
        button.setIcon(icon(icon_name, color, 16))
        button.setFixedHeight(36)
        button.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        button.clicked.connect(lambda: self._emit(signal))
        return button

    def play_inline(self) -> None:
        """Play the shown video in the panel's player (row Play button / thumbnail Play icon)."""
        if self.video is not None:
            self.preview.play()

    def _emit(self, signal: Signal) -> None:
        if self.video is not None:
            signal.emit(self.video.identifier)

    @staticmethod
    def _set_status(label: Pill, status: str) -> None:
        background, foreground = STATUS_COLORS[status]
        label.setText(status)
        label.setStyleSheet(f"background:{background};color:{foreground};border-radius:7px;padding:3px 8px;font-size:10px;font-weight:600;")

    def copy_caption(self) -> None:
        if self.video is None:
            return
        QApplication.clipboard().setText(self.video.caption)
        self.caption_copy_button.setText(" Copied!")
        QTimer.singleShot(1100, lambda: self.caption_copy_button.setText(" Copy"))

    def copy_url(self) -> None:
        if self.video is None:
            return
        QApplication.clipboard().setText(self.video.url)
        self.url_copy_button.setText("Copied!")
        QTimer.singleShot(1100, lambda: self.url_copy_button.setText("Copy"))

    def set_video(self, video: Video | None) -> None:
        self.video = video
        if video is None:
            self.preview.set_video(None)
            self.stack.setCurrentWidget(self.empty_page)
            return
        self.stack.setCurrentWidget(self.content)
        self.preview.set_video(video)
        self.caption.setText(video.caption)
        self.caption_text.setText(video.caption)
        self.source_url.setText(video.url)
        for key, label in self.values.items():
            value = getattr(video, key)
            if key in ("sub_niches", "audio_types"):
                value = ", ".join(value) or "—"
            label.setText(value)
        self._set_status(self.download_status, video.download_status)
        self._set_status(self.upload_status, video.upload_status)
        self.views_value.setText(video.views)
        self.likes_value.setText(video.likes)
        self.date_added.setText(video.date_added)
        self.caption_copy_button.setText(" Copy")
        self.url_copy_button.setText("Copy")
        self.download_button.setText("  Download Again" if video.download_status == "Downloaded" else "  Download Video")
        self.upload_button.setText("  Uploaded" if video.upload_status == "Uploaded" else "  Mark as Uploaded")
        self.upload_button.setEnabled(video.upload_status != "Uploaded")
