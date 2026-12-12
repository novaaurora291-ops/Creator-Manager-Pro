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
from app.services.platforms import creator_platform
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
        self.setFixedHeight(200)  # v1.39.3: same height as Recent Videos, its row on the Dashboard (v1.34.0: 190)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(17, 9, 15, 8)
        layout.setSpacing(2)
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
            row.addWidget(Avatar(26, creator.avatar))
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
        layout.addStretch(1)


def followers_text(value: str) -> str:
    """'125K' -> '125K Followers' (v1.18.0 Dashboard Recent Creators)."""
    value = (value or "").strip()
    if not value:
        return "— Followers"
    return value if "follower" in value.lower() else f"{value} Followers"


class _TagPill(Pill):
    """Niche tag that always keeps its full text height (font height + the 3 px top/bottom padding)."""

    def sizeHint(self):
        size = super().sizeHint()
        size.setHeight(max(size.height(), self.fontMetrics().height() + 6))
        return size

    def minimumSizeHint(self):
        return self.sizeHint()


class CreatorGalleryCard(QFrame):
    """Dashboard Recent Creators tile. v1.34.0 (owner's "fits window" mockup): circular avatar on the left with
    @handle, "125K Followers" and the colored niche tag beside it, then Videos / Pending in two equal columns below.
    The options button floats in the top-right corner. Compact enough that the whole Dashboard fits a maximized
    window."""

    CARD_HEIGHT = 112  # room for the niche tag at every scale (its text must not clip)
    MIN_WIDTH = 190
    AVATAR = 44

    def __init__(self, creator: Creator, parent: QWidget | None = None):
        super().__init__(parent)
        self.creator = creator
        self.setObjectName("RecentCreatorTile")
        self.setFixedHeight(self.CARD_HEIGHT)
        self.setMinimumWidth(self.MIN_WIDTH - 10)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 8, 10, 6)
        layout.setSpacing(2)

        top = QHBoxLayout()
        top.setContentsMargins(0, 0, 0, 0)
        top.setSpacing(10)
        self.avatar = CreatorAvatar(creator.avatar, self.AVATAR, platform=creator_platform(creator))
        top.addWidget(self.avatar, alignment=Qt.AlignmentFlag.AlignTop)
        text = QVBoxLayout()
        text.setContentsMargins(0, 0, 18, 0)  # room for the floating options button
        text.setSpacing(1)
        self.name = ElidedLabel(creator.username)
        self.name.setObjectName("RecentCreatorName")
        text.addWidget(self.name)
        self.followers = ElidedLabel(followers_text(creator.followers))
        self.followers.setObjectName("RecentCreatorFollowers")
        text.addWidget(self.followers)
        background, foreground = NICHE_COLORS.get(creator.niche, ("#F0F0E9", "#626258"))
        self.niche = _TagPill(creator.niche, background, foreground)
        self.niche.setStyleSheet(self.niche.styleSheet() + "font-weight:600;")
        text.addSpacing(2)
        text.addWidget(self.niche, alignment=Qt.AlignmentFlag.AlignLeft)
        text.addStretch(1)
        top.addLayout(text, stretch=1)
        layout.addLayout(top)
        layout.addStretch(1)

        numbers = QHBoxLayout()
        numbers.setContentsMargins(0, 0, 0, 0)
        numbers.setSpacing(4)
        self.stat_labels = []
        for value, label in ((creator.videos, "Videos"), (creator.pending, "Pending")):
            group = QVBoxLayout()
            group.setSpacing(0)
            value_label = QLabel(str(value))
            value_label.setObjectName("RecentCreatorStatValue")
            value_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            group.addWidget(value_label)
            text_label = QLabel(label)
            text_label.setObjectName("RecentCreatorStatLabel")
            text_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            group.addWidget(text_label)
            numbers.addLayout(group, stretch=1)  # two equal columns
            self.stat_labels.append((value_label, text_label))
        layout.addLayout(numbers)

        self.more = QToolButton(self)
        self.more.setObjectName("RecentCreatorMore")
        self.more.setIcon(icon("more", size=18))
        self.more.setIconSize(QSize(18, 18))
        self.more.setFixedSize(22, 26)
        self.more.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.more.setToolTip("Creator options")
        self.more.raise_()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self.more.move(self.width() - self.more.width() - 6, 6)


class RecentCreatorsCard(Card):
    viewAllClicked = Signal()
    addCreatorClicked = Signal()

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(17, 9, 17, 9)
        layout.setSpacing(6)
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
        self.gallery.setSpacing(13)  # v1.30.0: 1rem gap (scaled with the UI)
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
        for column in range(max(5, len(self.cards))):
            self.gallery.setColumnStretch(column, 1 if column < columns else 0)
        rows = (len(self.cards) + columns - 1) // columns
        height = CreatorGalleryCard.CARD_HEIGHT
        self.setFixedHeight(52 + rows * height + (rows - 1) * 13)
        self.updateGeometry()
