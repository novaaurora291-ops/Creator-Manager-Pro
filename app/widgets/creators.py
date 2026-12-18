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

from app.data.demo_mode import demo_data_enabled
from app.data.sample_data import CREATORS, RECENT_CREATORS, Creator
from app.resources.icons import icon
from app.services.platforms import creator_platform, normalize_platform
from app.widgets.avatar import Avatar, CreatorAvatar, initials_for
from app.widgets.common import Card, ElidedLabel, Pill, SectionHeader, ViewAllButton


NICHE_COLORS = {
    "Comedy": ("#FFE4E7", "#A2545C"),
    "Fashion": ("#F4E4FF", "#8955A0"),
    "Tech": ("#E3F2F7", "#517D8D"),
    "Food": ("#E3F5D6", "#5C853E"),
    "Fitness": ("#DDF3F5", "#4B8990"),
    "Travel": ("#FFF1D6", "#8A6420"),
}


class TopCreatorsCard(Card):
    """v1.46.2: ``creators`` = the real top creators (app/services/dashboard_data.py); the sample list only with
    CMP_DEMO_DATA=1. ``set_creators`` redraws the rows; an empty list shows 'No creators yet'."""

    viewAllClicked = Signal()

    def __init__(self, creators=None, parent: QWidget | None = None):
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
        self.rows_host = QWidget()
        self.rows_host.setObjectName("TopCreatorsRows")
        self.rows_layout = QVBoxLayout(self.rows_host)
        self.rows_layout.setContentsMargins(0, 0, 0, 0)
        self.rows_layout.setSpacing(2)
        layout.addWidget(self.rows_host)
        layout.addStretch(1)
        self.creators: list[Creator] = []
        self.set_creators((CREATORS if demo_data_enabled() else []) if creators is None else creators)

    def set_creators(self, creators) -> None:
        self.creators = list(creators or [])
        while self.rows_layout.count():
            entry = self.rows_layout.takeAt(0)
            if entry.widget() is not None:
                entry.widget().deleteLater()
            elif entry.layout() is not None:
                _clear_layout(entry.layout())
        if not self.creators:
            empty = QLabel("No creators yet")
            empty.setObjectName("DashboardEmptyText")
            self.rows_layout.addWidget(empty)
        layout = self.rows_layout
        for rank, creator in enumerate(self.creators, start=1):
            row = QHBoxLayout()
            row.setSpacing(8)
            number = QLabel(str(rank))
            number.setFixedWidth(12)
            number.setStyleSheet("font-size:12px;font-weight:600;")
            row.addWidget(number)
            row.addWidget(Avatar(26, creator.avatar, creator_photo_source(creator), initials=creator_initials(creator)))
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


def creator_photo_source(creator) -> str | None:
    """v1.48.1 Dashboard: the creator's real saved profile photo (the same ``photo_path`` the Creators tab draws,
    usually ``<data dir>\\creator_photos\\``), None when there is no readable file."""
    import os

    path = (getattr(creator, "photo_path", "") or "").strip()
    return path if path and os.path.isfile(path) else None


def creator_initials(creator) -> str:
    """Initials for a creator without a photo (real data mode only; demo data keeps its sample faces)."""
    if demo_data_enabled():
        return ""
    return initials_for((getattr(creator, "display_name", "") or "").strip() or getattr(creator, "username", ""))


def _clear_layout(layout) -> None:
    """Delete every widget of a nested layout (v1.46.2 Dashboard cards redraw their rows on refresh)."""
    while layout.count():
        entry = layout.takeAt(0)
        if entry.widget() is not None:
            entry.widget().deleteLater()
        elif entry.layout() is not None:
            _clear_layout(entry.layout())


def followers_text(value: str, platform: str = "") -> str:
    """'125K' -> '125K Followers' (v1.18.0 Dashboard Recent Creators); v1.40.0: '1.2M Subscribers' for YouTube."""
    word = "Subscribers" if normalize_platform(platform) == "youtube" else "Followers"
    value = (value or "").strip()
    if not value:
        return f"— {word}"
    lowered = value.lower()
    return value if "follower" in lowered or "subscriber" in lowered else f"{value} {word}"


def handle_text(username: str) -> str:
    """'ayesha.cooks' / '@ayesha.cooks' -> '@ayesha.cooks' (a URL-like or spaced name is shown as it is)."""
    text = (username or "").strip()
    if not text or text.startswith("@") or " " in text or "/" in text:
        return text
    return "@" + text


class _TagPill(Pill):
    """Niche tag that always keeps its full text height (font height + the 3 px top/bottom padding)."""

    PADDING = 6  # top + bottom

    def sizeHint(self):
        size = super().sizeHint()
        size.setHeight(max(size.height(), self.fontMetrics().height() + self.PADDING))
        return size

    def minimumSizeHint(self):
        return self.sizeHint()


class CreatorGalleryCard(QFrame):
    """Dashboard Recent Creators tile. v1.34.0 (owner's "fits window" mockup): circular avatar on the left with the
    text beside it, then Videos / Pending in two equal columns below; the options button floats in the top-right corner.
    v1.40.0 (mockup V3): bold display name, @handle, followers ("Subscribers" for YouTube) and the colored niche tag,
    the platform logo badge on the avatar's corner. Compact enough that the whole Dashboard fits a maximized window."""

    CARD_HEIGHT = 114  # room for name / handle / followers / niche tag + the counts at every scale (was 112)
    MIN_WIDTH = 190
    AVATAR = 46

    def __init__(self, creator: Creator, parent: QWidget | None = None):
        super().__init__(parent)
        self.creator = creator
        self.setObjectName("RecentCreatorTile")
        self.setFixedHeight(self.CARD_HEIGHT)
        self.setMinimumWidth(self.MIN_WIDTH - 10)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 5, 10, 4)
        layout.setSpacing(0)

        top = QHBoxLayout()
        top.setContentsMargins(0, 0, 0, 0)
        top.setSpacing(10)
        platform = creator_platform(creator)
        # v1.48.1: the creator's real photo (else initials) + the platform badge
        self.avatar = CreatorAvatar(creator.avatar, self.AVATAR, creator_photo_source(creator), platform=platform,
                                    initials=creator_initials(creator))
        top.addWidget(self.avatar, alignment=Qt.AlignmentFlag.AlignTop)
        text = QVBoxLayout()
        text.setContentsMargins(0, 0, 18, 0)  # room for the floating options button
        text.setSpacing(0)
        handle = handle_text(creator.username)
        self.name = ElidedLabel((creator.display_name or "").strip() or handle)
        self.name.setObjectName("RecentCreatorName")
        text.addWidget(self.name)
        self.handle = ElidedLabel(handle)
        self.handle.setObjectName("RecentCreatorHandle")
        text.addWidget(self.handle)
        self.followers = ElidedLabel(followers_text(creator.followers, platform))
        self.followers.setObjectName("RecentCreatorFollowers")
        text.addWidget(self.followers)
        background, foreground = NICHE_COLORS.get(creator.niche, ("#F0F0E9", "#626258"))
        self.niche = _TagPill(creator.niche, background, foreground)
        # v1.43.1: parent it before setVisible() - a parentless widget made visible is a top-level window, and these
        # five pills used to blink as tiny windows over the splash while the Dashboard was being built.
        self.niche.setParent(self)
        self.niche.PADDING = 2  # v1.40.0: slimmer tag, the tile has one more text line
        self.niche.setStyleSheet(self.niche.styleSheet() + "font-weight:600;padding:1px 8px;")
        self.niche.setVisible(bool((creator.niche or "").strip()))
        text.addSpacing(1)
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
    """v1.46.2: ``creators`` = the newest saved creators (app/services/dashboard_data.py); the sample row only with
    CMP_DEMO_DATA=1. An empty list shows 'No creators yet'."""

    viewAllClicked = Signal()
    addCreatorClicked = Signal()

    def __init__(self, creators=None, parent: QWidget | None = None):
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
        self.empty_label = QLabel("No creators yet. Add your first creator with + Add Creator.")
        self.empty_label.setObjectName("DashboardEmptyText")
        self.empty_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_label.setParent(self)
        self.empty_label.hide()
        self.cards: list[CreatorGalleryCard] = []
        self._columns = 0
        layout.addLayout(self.gallery)
        layout.addWidget(self.empty_label)
        self.set_creators((RECENT_CREATORS if demo_data_enabled() else []) if creators is None else creators)

    def set_creators(self, creators) -> None:
        for card in self.cards:
            self.gallery.removeWidget(card)
            card.hide()
            card.deleteLater()
        self.cards = [CreatorGalleryCard(creator, self) for creator in creators or []]
        self.empty_label.setVisible(not self.cards)
        columns, self._columns = self._columns or 5, 0
        self.set_columns(columns)

    def set_columns(self, columns: int) -> None:
        columns = max(1, columns)
        if columns == self._columns:
            return
        self._columns = columns
        if not self.cards:
            self.setFixedHeight(52 + CreatorGalleryCard.CARD_HEIGHT // 2)
            self.updateGeometry()
            return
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
