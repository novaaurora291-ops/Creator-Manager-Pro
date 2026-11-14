from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QCursor
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QStackedLayout,
    QTabWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from app.data.sample_data import CREATOR_VIDEO_LIBRARY, Creator
from app.resources.artwork import video_thumbnail
from app.resources.icons import icon, pixmap
from app.widgets.avatar import CreatorAvatar
from app.widgets.common import ElidedLabel, IconLabel, Pill, ViewAllButton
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


class CreatorDetailsPanel(QFrame):
    editRequested = Signal(str)
    pauseRequested = Signal(str)
    deleteRequested = Signal(str)
    openRequested = Signal(str)
    backRequested = Signal()
    viewVideosRequested = Signal(str)

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("DetailsCard")
        self.creator: Creator | None = None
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
        button.setIcon(icon(name, size=19))
        button.setIconSize(QSize(19, 19))
        button.setFixedSize(32, 32)
        button.setToolTip(tooltip)
        button.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        return button

    def _build_content(self) -> QWidget:
        widget = QWidget()
        layout = QVBoxLayout(widget)
        layout.setContentsMargins(18, 15, 18, 17)
        layout.setSpacing(12)

        header = QHBoxLayout()
        title = QLabel("Creator Details")
        title.setStyleSheet("font-size:18px;font-weight:700;")
        header.addWidget(title)
        header.addStretch()
        back = QPushButton("  Back to List")
        back.setObjectName("SecondaryButton")
        back.setIcon(icon("arrow-left", size=16))
        back.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        back.clicked.connect(self.backRequested)
        header.addWidget(back)
        layout.addLayout(header)

        profile = QHBoxLayout()
        profile.setSpacing(14)
        self.avatar = CreatorAvatar(0, 76)
        profile.addWidget(self.avatar, alignment=Qt.AlignmentFlag.AlignTop)
        identity = QVBoxLayout()
        identity.setSpacing(5)
        self.status = StatusBadge()
        identity.addWidget(self.status, alignment=Qt.AlignmentFlag.AlignLeft)
        self.username = ElidedLabel()
        self.username.setStyleSheet("font-size:17px;font-weight:700;")
        identity.addWidget(self.username)
        self.niche = QHBoxLayout()
        identity.addLayout(self.niche)
        profile.addLayout(identity, stretch=1)
        edit = self._icon_button("pencil", "Edit creator")
        edit.clicked.connect(lambda: self._emit(self.editRequested))
        profile.addWidget(edit, alignment=Qt.AlignmentFlag.AlignTop)
        layout.addLayout(profile)

        statistics = QHBoxLayout()
        statistics.setSpacing(0)
        self.stat_values = []
        for index, label in enumerate(("Followers", "Total Views", "Total Videos")):
            group = QVBoxLayout()
            group.setSpacing(2)
            value = QLabel("—")
            value.setAlignment(Qt.AlignmentFlag.AlignCenter)
            value.setStyleSheet("font-size:18px;font-weight:700;")
            group.addWidget(value)
            caption = QLabel(label)
            caption.setAlignment(Qt.AlignmentFlag.AlignCenter)
            caption.setStyleSheet("font-size:11px;color:#77776F;")
            group.addWidget(caption)
            statistics.addLayout(group, stretch=1)
            self.stat_values.append(value)
            if index < 2:
                separator = QFrame()
                separator.setFrameShape(QFrame.Shape.VLine)
                separator.setStyleSheet("color:#E5E5DE;")
                statistics.addWidget(separator)
        layout.addLayout(statistics)

        self.tabs = QTabWidget()
        self.tabs.setObjectName("CreatorDetailTabs")
        self.tabs.setDocumentMode(True)
        self.tabs.setMinimumHeight(610)
        self.tabs.tabBar().setExpanding(False)
        self.overview_page = self._build_overview()
        self.tabs.addTab(self.overview_page, "Overview")
        self.videos_placeholder = DetailTabPlaceholder("video", "Creator videos", "Demo video records for this creator.")
        self.downloads_placeholder = DetailTabPlaceholder("download", "Downloads", "Download history is shown as demo content only.")
        self.uploads_placeholder = DetailTabPlaceholder("upload", "Uploads", "Upload history is shown as demo content only.")
        self.notes_placeholder = DetailTabPlaceholder("file", "Creator notes", "Notes are local to this demo session.", notes=True)
        self.tabs.addTab(self.videos_placeholder, "Videos (0)")
        self.tabs.addTab(self.downloads_placeholder, "Downloads")
        self.tabs.addTab(self.uploads_placeholder, "Uploads")
        self.tabs.addTab(self.notes_placeholder, "Notes")
        layout.addWidget(self.tabs)
        return widget

    def _build_overview(self) -> QWidget:
        overview = QWidget()
        layout = QVBoxLayout(overview)
        layout.setContentsMargins(0, 8, 0, 0)
        layout.setSpacing(12)

        info_header = QHBoxLayout()
        title = QLabel("Basic Information")
        title.setStyleSheet("font-size:15px;font-weight:700;")
        info_header.addWidget(title)
        info_header.addStretch()
        edit = self._icon_button("pencil", "Edit basic information")
        edit.clicked.connect(lambda: self._emit(self.editRequested))
        info_header.addWidget(edit)
        layout.addLayout(info_header)

        grid = QGridLayout()
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(8)
        self.info_values = {}
        rows = (
            ("user", "Username", "username"),
            ("tag", "Main Niche", "niche"),
            ("tag", "Sub-Niches", "sub_niches"),
            ("volume", "Audio Type", "audio_types"),
            ("instagram", "Platform", "platform"),
            ("map-pin", "Country", "country"),
            ("check-circle", "Status", "status"),
            ("calendar", "Joined Date", "joined"),
        )
        for row, (icon_name, label, key) in enumerate(rows):
            grid.addWidget(IconLabel(icon_name, 16, "#55554E"), row, 0, alignment=Qt.AlignmentFlag.AlignTop)
            caption = QLabel(label)
            caption.setStyleSheet("font-size:12px;color:#66665E;")
            grid.addWidget(caption, row, 1)
            if key == "status":
                self.info_status = StatusBadge()
                grid.addWidget(self.info_status, row, 2, alignment=Qt.AlignmentFlag.AlignRight)
            else:
                multiline = key in ("sub_niches", "audio_types")
                value = QLabel("—") if multiline else ElidedLabel("—")
                value.setMinimumWidth(0)
                if multiline:
                    value.setWordWrap(True)
                value.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                value.setStyleSheet("font-size:12px;")
                grid.addWidget(value, row, 2)
                self.info_values[key] = value
        grid.setColumnStretch(1, 1)
        grid.setColumnStretch(2, 1)
        layout.addLayout(grid)

        line = QFrame()
        line.setFrameShape(QFrame.Shape.HLine)
        line.setStyleSheet("color:#E5E5DE;")
        layout.addWidget(line)

        recent_header = QHBoxLayout()
        self.recent_title = QLabel("Recent Videos")
        self.recent_title.setStyleSheet("font-size:15px;font-weight:700;")
        recent_header.addWidget(self.recent_title)
        recent_header.addStretch()
        view_all = ViewAllButton()
        view_all.clicked.connect(lambda: self._emit(self.viewVideosRequested))
        recent_header.addWidget(view_all)
        layout.addLayout(recent_header)
        self.video_rows = QVBoxLayout()
        self.video_rows.setSpacing(7)
        layout.addLayout(self.video_rows)

        actions_title = QLabel("Quick Actions")
        actions_title.setStyleSheet("font-size:15px;font-weight:700;")
        layout.addWidget(actions_title)
        self.open_button = QPushButton("  Open Creator Page")
        self.open_button.setObjectName("OpenCreatorButton")
        self.open_button.setIcon(icon("external-link", size=18))
        self.open_button.setIconSize(QSize(18, 18))
        self.open_button.setFixedHeight(38)
        self.open_button.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.open_button.clicked.connect(lambda: self._emit(self.openRequested))
        layout.addWidget(self.open_button)
        action_row = QHBoxLayout()
        action_row.setSpacing(10)
        self.pause_button = QPushButton("Pause Creator")
        self.pause_button.setObjectName("SecondaryButton")
        self.pause_button.setIcon(icon("pause", size=17))
        self.pause_button.setFixedHeight(36)
        self.pause_button.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.pause_button.clicked.connect(lambda: self._emit(self.pauseRequested))
        action_row.addWidget(self.pause_button, stretch=1)
        delete = QPushButton("Delete Creator")
        delete.setObjectName("DangerButton")
        delete.setIcon(icon("trash", "#C64D4D", 17))
        delete.setFixedHeight(36)
        delete.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        delete.clicked.connect(lambda: self._emit(self.deleteRequested))
        action_row.addWidget(delete, stretch=1)
        layout.addLayout(action_row)
        return overview

    def _emit(self, signal: Signal) -> None:
        if self.creator is not None:
            signal.emit(self.creator.username)

    def set_creator(self, creator: Creator | None, videos: list[dict] | None = None) -> None:
        self.creator = creator
        if creator is None:
            self.stack.setCurrentWidget(self.empty_page)
            return
        self.stack.setCurrentWidget(self.content)
        self.avatar.picture.set_placeholder(creator.avatar)
        if creator.photo_path:
            self.avatar.set_image(creator.photo_path)
        else:
            self.avatar.picture.clear_image()
        self.status.set_status(creator.status)
        self.username.setText(creator.username)
        while self.niche.count():
            item = self.niche.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        self.niche.addWidget(niche_badge(creator.niche))
        self.stat_values[0].setText(creator.followers)
        self.stat_values[1].setText(creator.total_views or creator.views)
        self.stat_values[2].setText(str(creator.videos))
        self.tabs.setTabText(1, f"Videos ({creator.videos})")
        for key, value in self.info_values.items():
            field_value = getattr(creator, key)
            if key in ("sub_niches", "audio_types"):
                field_value = ", ".join(field_value) or "—"
            value.setText(field_value)
        self.info_status.set_status(creator.status)
        self.recent_title.setText(f"Recent Videos ({creator.username})")
        self.pause_button.setText("Resume Creator" if creator.status != "Active" else "Pause Creator")
        self.videos_placeholder.description.setText(f"{creator.videos} demo video records for {creator.username}.")
        self.downloads_placeholder.description.setText(f"Demo download history for {creator.username}.")
        self.uploads_placeholder.description.setText(f"{creator.pending} pending uploads for {creator.username}.")
        self.notes_placeholder.description.setText(f"Local demo notes for {creator.username}.")
        self._set_recent_videos(creator, videos)

    def _set_recent_videos(self, creator: Creator, videos: list[dict] | None = None) -> None:
        while self.video_rows.count():
            item = self.video_rows.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        records = CREATOR_VIDEO_LIBRARY.get(creator.username, []) if videos is None else videos
        for video in records[:3]:
            row = QWidget()
            layout = QHBoxLayout(row)
            layout.setContentsMargins(0, 0, 0, 0)
            layout.setSpacing(9)
            thumbnail = QLabel()
            thumbnail.setPixmap(video_thumbnail(video["thumbnail"], 62, 40))
            thumbnail.setFixedSize(64, 42)
            layout.addWidget(thumbnail)
            text = QVBoxLayout()
            text.setSpacing(2)
            caption = ElidedLabel(video["caption"])
            caption.setStyleSheet("font-size:12px;font-weight:600;")
            text.addWidget(caption)
            meta = QLabel(f"{video['views']} views • {video['likes']} likes")
            meta.setStyleSheet("font-size:11px;color:#77776F;")
            text.addWidget(meta)
            layout.addLayout(text, stretch=1)
            colors = {
                "Downloaded": ("#E7FBD2", "#5A7F35"),
                "Pending": ("#FFF0DF", "#AD7A43"),
                "Ready": ("#E1F4FD", "#3486A0"),
            }
            layout.addWidget(Pill(video["status"], *colors[video["status"]]), alignment=Qt.AlignmentFlag.AlignVCenter)
            layout.addWidget(IconLabel("more", 16), alignment=Qt.AlignmentFlag.AlignVCenter)
            self.video_rows.addWidget(row)
