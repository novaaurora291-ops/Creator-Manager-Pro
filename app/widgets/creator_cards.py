from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QCursor
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QSizePolicy,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from app.data.sample_data import Creator
from app.resources.icons import icon
from app.widgets.avatar import CreatorAvatar
from app.widgets.common import ElidedLabel, Pill


NICHE_COLORS = {
    "Comedy": ("#FFE4E7", "#A2545C"),
    "Fashion": ("#F4E4FF", "#8955A0"),
    "Tech": ("#E3F2F7", "#517D8D"),
    "Food": ("#E3F5D6", "#5C853E"),
    "Fitness": ("#DDF3F5", "#4B8990"),
    "Travel": ("#FFF0D9", "#A47635"),
    "Motivation": ("#FFF0DF", "#A5723E"),
    "Lifestyle": ("#F1E6FF", "#8657A5"),
    "Education": ("#E2F1FF", "#487D9D"),
    "Health": ("#E4F5E3", "#5B8B4E"),
    "Automotive": ("#E3EEF5", "#4C7186"),
    "Art & Design": ("#F3E5F5", "#925B98"),
}

STATUS_COLORS = {
    "Active": ("#E7F8D5", "#5B8B2E"),
    "Paused": ("#FFF0D9", "#B17A35"),
    "Pending": ("#F0EFE8", "#8B8064"),
}


class StatusBadge(Pill):
    def __init__(self, status: str = "Active", parent: QWidget | None = None):
        super().__init__("", parent=parent)
        self.set_status(status)

    def set_status(self, status: str) -> None:
        background, foreground = STATUS_COLORS.get(status, STATUS_COLORS["Pending"])
        self.setText(f"● {status}")
        self.setStyleSheet(
            f"background:{background};color:{foreground};border-radius:7px;"
            "padding:3px 9px;font-size:11px;font-weight:600;"
        )


def niche_badge(niche: str) -> Pill:
    background, foreground = NICHE_COLORS.get(niche, ("#F0F0E9", "#626258"))
    return Pill(niche, background, foreground)


class FavoriteButton(QToolButton):
    def __init__(self, favorite: bool, parent: QWidget | None = None):
        super().__init__(parent)
        self.setFixedSize(32, 32)
        self.setIconSize(QSize(23, 23))
        self.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.set_favorite(favorite)

    def set_favorite(self, favorite: bool) -> None:
        name = "bookmark-star-filled" if favorite else "bookmark-star"
        color = "#4F792B" if favorite else "#668E39"
        self.setIcon(icon(name, color, 23))
        self.setToolTip("Remove from favorites" if favorite else "Add to favorites")
        self.setProperty("favorite", favorite)


class CreatorCard(QFrame):
    selected = Signal(str)
    favoriteClicked = Signal(str)

    def __init__(self, creator: Creator, list_mode: bool = False, parent: QWidget | None = None):
        super().__init__(parent)
        self.creator = creator
        self.list_mode = list_mode
        self.setObjectName("CreatorCard")
        self.setProperty("selected", False)
        self.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self._build_list() if list_mode else self._build_grid())

    def _favorite_button(self) -> FavoriteButton:
        button = FavoriteButton(self.creator.favorite)
        button.clicked.connect(lambda: self.favoriteClicked.emit(self.creator.username))
        return button

    def _statistics(self) -> QWidget:
        widget = QWidget()
        layout = QHBoxLayout(widget)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        for value, label in (
            (self.creator.videos, "Videos"),
            (self.creator.pending, "Pending"),
            (self.creator.views, "Total Views"),
        ):
            group = QVBoxLayout()
            group.setSpacing(1)
            value_label = QLabel(str(value))
            value_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            value_label.setStyleSheet("font-size:14px;font-weight:700;")
            group.addWidget(value_label)
            text_label = QLabel(label)
            text_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            text_label.setStyleSheet("font-size:11px;color:#77776F;")
            group.addWidget(text_label)
            layout.addLayout(group, stretch=1)
        return widget

    def _build_grid(self) -> QWidget:
        content = QWidget()
        content.setMinimumWidth(0)
        layout = QVBoxLayout(content)
        layout.setContentsMargins(12, 10, 10, 12)
        layout.setSpacing(2)
        top = QHBoxLayout()
        top.addWidget(StatusBadge(self.creator.status))
        top.addStretch()
        top.addWidget(self._favorite_button())
        layout.addLayout(top)
        source = self.creator.photo_path or None
        layout.addWidget(CreatorAvatar(self.creator.avatar, 72, source), alignment=Qt.AlignmentFlag.AlignCenter)
        name = ElidedLabel(self.creator.username)
        name.setAlignment(Qt.AlignmentFlag.AlignCenter)
        name.setStyleSheet("font-size:15px;font-weight:700;")
        layout.addWidget(name)
        followers = QLabel(f"{self.creator.followers} Followers")
        followers.setAlignment(Qt.AlignmentFlag.AlignCenter)
        followers.setStyleSheet("font-size:12px;color:#55554E;")
        layout.addWidget(followers)
        layout.addWidget(niche_badge(self.creator.niche), alignment=Qt.AlignmentFlag.AlignCenter)
        layout.addStretch()
        layout.addWidget(self._statistics())
        self.setFixedHeight(250)
        return content

    def _build_list(self) -> QWidget:
        content = QWidget()
        content.setMinimumWidth(0)
        layout = QHBoxLayout(content)
        layout.setContentsMargins(14, 10, 12, 10)
        layout.setSpacing(13)
        source = self.creator.photo_path or None
        layout.addWidget(CreatorAvatar(self.creator.avatar, 54, source))
        identity = QVBoxLayout()
        identity.setSpacing(2)
        name = ElidedLabel(self.creator.username)
        name.setStyleSheet("font-size:14px;font-weight:700;")
        identity.addWidget(name)
        followers = QLabel(f"{self.creator.followers} Followers")
        followers.setStyleSheet("font-size:11px;color:#77776F;")
        identity.addWidget(followers)
        identity.addWidget(niche_badge(self.creator.niche), alignment=Qt.AlignmentFlag.AlignLeft)
        layout.addLayout(identity, stretch=1)
        layout.addWidget(StatusBadge(self.creator.status), alignment=Qt.AlignmentFlag.AlignVCenter)
        statistics = self._statistics()
        statistics.setMinimumWidth(245)
        statistics.setMaximumWidth(300)
        layout.addWidget(statistics, alignment=Qt.AlignmentFlag.AlignVCenter)
        layout.addWidget(self._favorite_button(), alignment=Qt.AlignmentFlag.AlignVCenter)
        self.setFixedHeight(102)
        return content

    def set_selected(self, selected: bool) -> None:
        self.setProperty("selected", selected)
        self.style().unpolish(self)
        self.style().polish(self)

    def mouseReleaseEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.selected.emit(self.creator.username)
        super().mouseReleaseEvent(event)
