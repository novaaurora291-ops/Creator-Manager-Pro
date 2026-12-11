from PySide6.QtCore import QPoint, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QCursor, QPainter, QPen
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
from app.services.platforms import creator_platform
from app.widgets.avatar import CreatorAvatar
from app.widgets.common import ElidedLabel, Pill
from app.widgets.selection import SelectCheck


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
    badge = Pill(niche, background, foreground)
    if not niche:  # v1.17.1: no empty grey pill when no niche was detected (Gemini off); keep the card height
        policy = badge.sizePolicy()
        policy.setRetainSizeWhenHidden(True)
        badge.setSizePolicy(policy)
        badge.setVisible(False)
    return badge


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
    """Creator tile (grid) / row (list). v1.20.0 multi-select: Ctrl+click emits ``toggleRequested``, right-click
    ``contextRequested``; the checked state shows a lime tint + border and a lime checkbox next to the bookmark."""

    selected = Signal(str)
    favoriteClicked = Signal(str)
    toggleRequested = Signal(str)
    contextRequested = Signal(str, QPoint)

    def __init__(self, creator: Creator, list_mode: bool = False, parent: QWidget | None = None):
        super().__init__(parent)
        self.creator = creator
        self.list_mode = list_mode
        self.setObjectName("CreatorCard")
        self.setProperty("selected", False)
        self.setProperty("checked", False)
        self.check = SelectCheck()
        self.check.setObjectName("CreatorSelectCheck")
        self.check.setToolTip("Selected - click to unselect")
        self.check.clicked.connect(lambda _c=False: self.toggleRequested.emit(self.creator.username))
        self.check.setVisible(False)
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
        top.addWidget(self.check, alignment=Qt.AlignmentFlag.AlignVCenter)
        top.addWidget(self._favorite_button())
        layout.addLayout(top)
        source = self.creator.photo_path or None
        layout.addWidget(CreatorAvatar(self.creator.avatar, 72, source, platform=creator_platform(self.creator)), alignment=Qt.AlignmentFlag.AlignCenter)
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
        layout.addWidget(CreatorAvatar(self.creator.avatar, 54, source, platform=creator_platform(self.creator)))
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
        layout.addWidget(self.check, alignment=Qt.AlignmentFlag.AlignVCenter)
        layout.addWidget(self._favorite_button(), alignment=Qt.AlignmentFlag.AlignVCenter)
        self.setFixedHeight(102)
        return content

    def set_selected(self, selected: bool) -> None:
        self.setProperty("selected", selected)
        self.style().unpolish(self)
        self.style().polish(self)

    def is_checked(self) -> bool:
        return bool(self.property("checked"))

    def set_checked(self, checked: bool) -> None:
        """Multi-select state (separate from the details `selected` highlight)."""
        checked = bool(checked)
        self.check.setChecked(checked)
        self.check.setVisible(checked)
        if checked == self.is_checked():
            return
        self.setProperty("checked", checked)
        self.style().unpolish(self)
        self.style().polish(self)
        self.update()

    def mousePressEvent(self, event) -> None:
        # accept so a press on a card never starts the grid's drag box (the host only sees empty-space presses)
        if event.button() == Qt.MouseButton.LeftButton:
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
                self.toggleRequested.emit(self.creator.username)
            else:
                self.selected.emit(self.creator.username)
        super().mouseReleaseEvent(event)

    def contextMenuEvent(self, event) -> None:
        self.contextRequested.emit(self.creator.username, event.globalPos())
        event.accept()


class Spinner(QWidget):
    """Small indeterminate spinner (rotating arc). The timer only runs while the widget is visible."""

    def __init__(self, size: int = 28, color: str = "#9A9A90", track: str = "#E7E7E0", width: float = 3.0,
                 parent: QWidget | None = None):
        super().__init__(parent)
        self.setFixedSize(size, size)
        self._angle = 0
        self._color = QColor(color)
        self._track = QColor(track)
        self._width = width
        self._timer = QTimer(self)
        self._timer.setInterval(40)
        self._timer.timeout.connect(self._tick)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)

    @property
    def spinning(self) -> bool:
        return self._timer.isActive()

    def _tick(self) -> None:
        self._angle = (self._angle + 12) % 360
        self.update()

    def showEvent(self, event) -> None:
        self._timer.start()
        super().showEvent(event)

    def hideEvent(self, event) -> None:
        self._timer.stop()
        super().hideEvent(event)

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        margin = self._width / 2 + 1
        rect = QRectF(margin, margin, self.width() - 2 * margin, self.height() - 2 * margin)
        pen = QPen(self._track, self._width)
        painter.setPen(pen)
        painter.drawEllipse(rect)
        pen.setColor(self._color)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(pen)
        painter.drawArc(rect, int(-self._angle * 16), int(100 * 16))


PENDING_BADGES = {
    "queued": "Queued",
    "fetching": "Fetching...",
    "analyzing": "Analyzing...",
    "saving": "Saving...",
}


class PendingCreatorCard(QFrame):
    """v1.17.0 Quick Add: skeleton card shown at the start of the grid while a clipboard link is being imported."""

    def __init__(self, row_id: int, url: str, status: str = "queued", list_mode: bool = False,
                 parent: QWidget | None = None):
        super().__init__(parent)
        self.row_id = row_id
        self.url = url
        self.list_mode = list_mode
        self.setObjectName("CreatorCard")
        self.setProperty("pending", True)
        self.setToolTip(url)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.badge_spinner = Spinner(11, "#8B8B82", "#E4E4DC", 1.6)
        self.badge_text = QLabel()
        self.badge_text.setObjectName("PendingBadgeText")
        self.badge = QFrame()
        self.badge.setObjectName("PendingBadge")
        badge_layout = QHBoxLayout(self.badge)
        badge_layout.setContentsMargins(7, 3, 9, 3)
        badge_layout.setSpacing(5)
        badge_layout.addWidget(self.badge_spinner)
        badge_layout.addWidget(self.badge_text)
        self.badge.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
        self.spinner = Spinner(22 if list_mode else 28, "#A5A59C", "#E9E9E2", 3.0)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self._build_list() if list_mode else self._build_grid())
        self.set_status(status)

    @staticmethod
    def _bar(width: int, height: int = 9, object_name: str = "SkeletonBar") -> QFrame:
        bar = QFrame()
        bar.setObjectName(object_name)
        bar.setFixedSize(width, height)
        return bar

    def _statistics(self) -> QWidget:
        widget = QWidget()
        layout = QHBoxLayout(widget)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        for label in ("Videos", "Pending", "Total Views"):
            group = QVBoxLayout()
            group.setSpacing(1)
            value = QLabel("0")
            value.setAlignment(Qt.AlignmentFlag.AlignCenter)
            value.setStyleSheet("font-size:14px;font-weight:700;color:#C4C4BB;")
            group.addWidget(value)
            text = QLabel(label)
            text.setAlignment(Qt.AlignmentFlag.AlignCenter)
            text.setStyleSheet("font-size:11px;color:#C4C4BB;")
            group.addWidget(text)
            layout.addLayout(group, stretch=1)
        return widget

    def _avatar_slot(self, size: int) -> QFrame:
        slot = QFrame()
        slot.setObjectName("SkeletonAvatar")
        slot.setFixedSize(size, size)
        slot.setStyleSheet(f"QFrame#SkeletonAvatar {{ background:#F3F3EE; border-radius:{size // 2}px; }}")
        inner = QHBoxLayout(slot)
        inner.setContentsMargins(0, 0, 0, 0)
        inner.addWidget(self.spinner, alignment=Qt.AlignmentFlag.AlignCenter)
        return slot

    def _build_grid(self) -> QWidget:
        content = QWidget()
        layout = QVBoxLayout(content)
        layout.setContentsMargins(12, 10, 10, 12)
        layout.setSpacing(2)
        top = QHBoxLayout()
        top.addWidget(self.badge)
        top.addStretch()
        spacer = QWidget()
        spacer.setFixedSize(32, 32)
        top.addWidget(spacer)
        layout.addLayout(top)
        layout.addWidget(self._avatar_slot(72), alignment=Qt.AlignmentFlag.AlignCenter)
        layout.addSpacing(16)
        layout.addWidget(self._bar(100, 11), alignment=Qt.AlignmentFlag.AlignCenter)
        layout.addSpacing(8)
        layout.addWidget(self._bar(108, 6, "SkeletonBarLight"), alignment=Qt.AlignmentFlag.AlignCenter)
        layout.addStretch()
        layout.addWidget(self._statistics())
        self.setFixedHeight(250)
        return content

    def _build_list(self) -> QWidget:
        content = QWidget()
        layout = QHBoxLayout(content)
        layout.setContentsMargins(14, 10, 12, 10)
        layout.setSpacing(13)
        layout.addWidget(self._avatar_slot(54))
        bars = QVBoxLayout()
        bars.setSpacing(8)
        bars.addStretch()
        bars.addWidget(self._bar(140, 11))
        bars.addWidget(self._bar(90, 6, "SkeletonBarLight"))
        bars.addStretch()
        layout.addLayout(bars, stretch=1)
        layout.addWidget(self.badge, alignment=Qt.AlignmentFlag.AlignVCenter)
        statistics = self._statistics()
        statistics.setMinimumWidth(245)
        statistics.setMaximumWidth(300)
        layout.addWidget(statistics, alignment=Qt.AlignmentFlag.AlignVCenter)
        self.setFixedHeight(102)
        return content

    @property
    def badge_label(self) -> str:
        return self.badge_text.text()

    def set_status(self, status: str) -> None:
        self.status = status
        self.badge_text.setText(PENDING_BADGES.get(status, "Fetching..."))
