from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QCursor
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from app.data.sample_data import CREATORS, Creator
from app.resources.icons import icon
from app.widgets.avatar import Avatar, CreatorAvatar
from app.widgets.common import Card, ElidedLabel, Pill, SectionHeader, ViewAllButton


NICHE_COLORS = {
    "Comedy": ("#FFE4E7", "#A2545C"),
    "Fashion": ("#F4E4FF", "#8955A0"),
    "Tech": ("#E3F2F7", "#517D8D"),
    "Food": ("#E3F5D6", "#5C853E"),
    "Fitness": ("#DDF3F5", "#4B8990"),
}


class TopCreatorsCard(Card):
    viewAllClicked = Signal()

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setFixedHeight(238)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(17, 13, 15, 11)
        layout.setSpacing(4)
        header = SectionHeader("Top Performing Creators")
        button = ViewAllButton()
        button.clicked.connect(self.viewAllClicked)
        header.actions.addWidget(button)
        layout.addWidget(header)

        for rank, creator in enumerate(CREATORS, start=1):
            row = QHBoxLayout()
            row.setSpacing(8)
            number = QLabel(str(rank))
            number.setFixedWidth(12)
            number.setStyleSheet("font-size:12px;font-weight:600;")
            row.addWidget(number)
            row.addWidget(Avatar(32, creator.avatar))
            name = ElidedLabel(creator.username)
            name.setStyleSheet("font-size:12px;font-weight:600;")
            name.setMinimumWidth(60)
            row.addWidget(name, stretch=1)
            followers = QLabel(
                f"<b>{creator.followers}</b> <span style='color:#77776F;font-size:10px'>Followers</span>"
            )
            followers.setStyleSheet("font-size:11px;")
            row.addWidget(followers)
            views = QLabel(
                f"<b>{creator.views}</b> <span style='color:#77776F;font-size:10px'>Views</span>"
            )
            views.setStyleSheet("font-size:11px;")
            row.addWidget(views)
            layout.addLayout(row)


class CreatorGalleryCard(QFrame):
    def __init__(self, creator: Creator, parent: QWidget | None = None):
        super().__init__(parent)
        self.setStyleSheet("CreatorGalleryCard { background:#FFFFFF; border:1px solid #EEEEE7; border-radius:10px; }")
        self.setFixedHeight(170)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(9, 7, 8, 8)
        layout.setSpacing(2)

        top = QHBoxLayout()
        top.setContentsMargins(0, 0, 0, 0)
        top.addStretch()
        top.addWidget(CreatorAvatar(creator.avatar, 62), alignment=Qt.AlignmentFlag.AlignCenter)
        top.addStretch()
        more = QToolButton()
        more.setIcon(icon("more", size=18))
        more.setIconSize(QSize(18, 18))
        more.setFixedSize(20, 25)
        more.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        more.setToolTip("Creator options")
        top.addWidget(more, alignment=Qt.AlignmentFlag.AlignTop)
        layout.addLayout(top)

        name = ElidedLabel(creator.username)
        name.setObjectName("CreatorName")
        name.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(name)
        followers = QLabel(creator.followers)
        followers.setObjectName("CreatorFollowers")
        followers.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(followers)
        background, foreground = NICHE_COLORS[creator.niche]
        layout.addWidget(Pill(creator.niche, background, foreground), alignment=Qt.AlignmentFlag.AlignCenter)

        numbers = QHBoxLayout()
        numbers.setContentsMargins(10, 3, 10, 0)
        numbers.setSpacing(18)
        for value, label in ((creator.videos, "Videos"), (creator.pending, "Pending")):
            group = QVBoxLayout()
            group.setSpacing(0)
            value_label = QLabel(str(value))
            value_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            value_label.setStyleSheet("font-size:12px;font-weight:700;")
            group.addWidget(value_label)
            text_label = QLabel(label)
            text_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            text_label.setStyleSheet("font-size:11px;color:#55554E;")
            group.addWidget(text_label)
            numbers.addLayout(group)
        layout.addLayout(numbers)


class RecentCreatorsCard(Card):
    viewAllClicked = Signal()
    addCreatorClicked = Signal()

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(17, 12, 17, 12)
        layout.setSpacing(8)
        header = SectionHeader("Recent Creators")
        add = QPushButton("+  Add Creator")
        add.setObjectName("PrimaryButton")
        add.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        add.clicked.connect(self.addCreatorClicked)
        header.actions.addWidget(add)
        view_all = ViewAllButton()
        view_all.clicked.connect(self.viewAllClicked)
        header.actions.addWidget(view_all)
        layout.addWidget(header)

        self.gallery = QGridLayout()
        self.gallery.setContentsMargins(0, 0, 0, 0)
        self.gallery.setSpacing(10)
        self.cards = [CreatorGalleryCard(creator) for creator in CREATORS]
        self._columns = 0
        layout.addLayout(self.gallery)
        self.set_columns(5)

    def set_columns(self, columns: int) -> None:
        columns = max(1, columns)
        if columns == self._columns:
            return
        self._columns = columns
        for card in self.cards:
            self.gallery.removeWidget(card)
        for index, card in enumerate(self.cards):
            self.gallery.addWidget(card, *divmod(index, columns))
        for column in range(5):
            self.gallery.setColumnStretch(column, 1 if column < columns else 0)
        rows = (len(self.cards) + columns - 1) // columns
        self.setFixedHeight(64 + rows * 170 + (rows - 1) * 10)
        self.updateGeometry()
