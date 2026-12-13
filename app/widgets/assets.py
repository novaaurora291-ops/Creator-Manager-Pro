"""Widgets for the My Assets page (demo + saved assets)."""

from functools import lru_cache
from pathlib import Path

from PySide6.QtCore import QEvent, QPoint, QPointF, QRect, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QCursor, QFont, QFontMetrics, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import (
    QAbstractButton,
    QApplication,
    QDialog,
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

from app import ui_scale
from app.data.asset_data import (
    ASSET_STATUS_COLORS,
    MONETIZATION_COLORS,
    MONTHS,
    Asset,
    format_count,
    format_money,
)
from app.data.video_data import VIDEO_CREATORS
from app.resources.icons import icon
from app.resources.icons import pixmap as icon_pixmap
from app.widgets.avatar import Avatar
from app.widgets.common import ElidedLabel, IconLabel, Pill
from app.widgets.selection import RubberBandHost, SelectCheck, SelectionBand  # noqa: F401 (re-exported)


# --------------------------------------------------------------------------- artwork

@lru_cache(maxsize=64)
def platform_logo(platform: str, size: int = 22) -> QPixmap:
    """Small brand badge drawn in code (no external image files).

    v1.39.0: the ONE shared mapping (``app.resources.icons.platform_pixmap``): full-colour brand logo, neutral grey "?"
    for an unknown platform (it used to fall through to the TikTok badge).
    """
    from app.resources.icons import platform_pixmap

    return platform_pixmap(platform, size)


_LOGO_PALETTES = [
    ("#1F2A1C", "#A7E526"), ("#3B2346", "#E58AC0"), ("#1E3443", "#6FB7D6"),
    ("#4A2E17", "#E6B566"), ("#22302B", "#8ED1A8"), ("#2C2C2A", "#D7FF59"),
]


@lru_cache(maxsize=128)
def asset_avatar(name: str, palette: int, size: int = 72) -> QPixmap:
    """Large circular asset profile image (gradient + initials, drawn in code)."""
    scale = 2
    image = QPixmap(size * scale, size * scale)
    image.setDevicePixelRatio(scale)
    image.fill(Qt.GlobalColor.transparent)
    p = QPainter(image)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    start, end = _LOGO_PALETTES[palette % len(_LOGO_PALETTES)]
    gradient = QLinearGradient(0, 0, size, size)
    gradient.setColorAt(0, QColor(start))
    gradient.setColorAt(1, QColor(end))
    circle = QPainterPath()
    circle.addEllipse(QRectF(1, 1, size - 2, size - 2))
    p.fillPath(circle, gradient)
    p.setClipPath(circle)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(255, 255, 255, 34))
    p.drawEllipse(QRectF(size * .42, -size * .25, size * .9, size * .9))
    p.setBrush(QColor(0, 0, 0, 30))
    p.drawEllipse(QRectF(-size * .3, size * .62, size * 1.6, size * .8))
    p.setClipping(False)
    initials = "".join(word[0] for word in name.replace("&", " ").split()[:2]).upper()
    font = QFont("Segoe UI", 1)
    font.setPixelSize(int(size * .34))
    font.setBold(True)
    p.setFont(font)
    p.setPen(QColor("#FFFFFF"))
    p.drawText(QRectF(0, 0, size, size), Qt.AlignmentFlag.AlignCenter, initials)
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(QPen(QColor("#E5E5DE"), 1.2))
    p.drawEllipse(QRectF(.6, .6, size - 1.2, size - 1.2))
    p.end()
    return image


@lru_cache(maxsize=256)
def round_photo(path: str, size: int, mtime: float = 0.0) -> QPixmap:
    """Circular crop of a local picture (null pixmap when the file can't be read)."""
    source = QPixmap(path)
    if source.isNull():
        return QPixmap()
    scale = 3  # drawn from the full-resolution file at 3x, so small circles stay sharp on HiDPI screens
    image = QPixmap(size * scale, size * scale)
    image.setDevicePixelRatio(scale)
    image.fill(Qt.GlobalColor.transparent)
    side = min(source.width(), source.height())
    crop = source.copy((source.width() - side) // 2, (source.height() - side) // 2, side, side)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    clip = QPainterPath()
    clip.addEllipse(QRectF(0, 0, size, size))
    painter.setClipPath(clip)
    painter.drawPixmap(QRectF(0, 0, size, size), crop, QRectF(crop.rect()))
    painter.end()
    return image


def avatar_pixmap(name: str, path: str, size: int, palette: int = 0) -> tuple[QPixmap, bool]:
    """(pixmap, is_photo): the round local photo when the file exists, else the initials circle."""
    if path and Path(path).is_file():
        photo = round_photo(path, size, Path(path).stat().st_mtime)
        if not photo.isNull():
            return photo, True
    return asset_avatar(name or "?", palette, size), False


def asset_picture(asset: Asset, size: int) -> QPixmap:
    return avatar_pixmap(asset.name, asset.avatar_path, size, asset.color)[0]


def platform_label(asset: Asset) -> str:
    return f"{asset.platform} {asset.asset_type}"


def status_text(status: str) -> str:
    return "Reviewing" if status == "Under Review" else status


def asset_url(asset: Asset) -> str:
    slug = asset.handle.lstrip("@").replace(" ", "").lower()
    return {
        "Instagram": f"https://www.instagram.com/{slug}/",
        "Facebook": f"https://www.facebook.com/{slug}",
        "YouTube": f"https://www.youtube.com/@{slug}",
        "TikTok": f"https://www.tiktok.com/@{slug}",
    }[asset.platform]


def asset_target(asset: Asset):
    """v1.41.0: the page "Open Asset" shows in the app's own browser (same ProfileTarget rules as a creator's
    "Open Creator Page"): the asset's platform + handle (a YouTube asset without a handle -> its saved channel id)."""
    from app.services.profile_urls import ProfileTarget, resolve_profile

    try:
        url = asset_url(asset) if asset.handle.strip().lstrip("@") else ""
    except KeyError:
        url = ""
    if not url and asset.platform == "YouTube" and asset.youtube_channel_id:
        url = f"https://www.youtube.com/channel/{asset.youtube_channel_id}"
    target = resolve_profile(asset.platform, url, asset.handle)
    if not target.ok and url:
        return ProfileTarget(False, "", target.platform, "", "This asset's link is not a valid platform page. "
                                                             "Edit the asset to fix its handle.")
    return target


def _creator_avatar(username: str) -> int:
    creator = VIDEO_CREATORS.get(username)
    return creator.avatar if creator else 0


# v1.15.0: linked creators draw their saved profile photo (resolved by handle -> creator id -> photo_path);
# AssetsPage sets the index on every refresh, so link / unlink / photo refresh show at once on card + details.
_PHOTO_INDEX = None


def set_creator_photo_index(index) -> None:
    global _PHOTO_INDEX
    _PHOTO_INDEX = index


def linked_creator_pixmap(username: str, size: int) -> tuple[QPixmap, bool]:
    """(round pixmap, is_photo) for a linked handle: saved photo when there is one, else the initials circle."""
    from app.services.creator_photos import CreatorPhotoIndex

    info = (_PHOTO_INDEX or CreatorPhotoIndex()).lookup(username)
    palette = info.palette if info.creator_id is not None else _creator_avatar(username)
    return avatar_pixmap(info.name, info.photo_path, size, palette)


class LinkedCreatorAvatar(QLabel):
    def __init__(self, username: str, size: int, parent: QWidget | None = None):
        super().__init__(parent)
        self.username = username
        self.setObjectName("LinkedCreatorAvatar")
        self.setFixedSize(size, size)
        pixmap, self.is_photo = linked_creator_pixmap(username, size)
        self.setPixmap(pixmap)


def badge(text: str, colors: tuple[str, str], dot: bool = False, size: int = 11) -> QLabel:
    """Status pill whose width always fits its (bold) text, so it can never be clipped."""
    background, colour = colors
    label = QLabel(("● " if dot else "") + text)
    label.setAlignment(Qt.AlignmentFlag.AlignCenter)
    label.setStyleSheet(
        f"background:{background};color:{colour};border-radius:7px;"
        f"padding:0px;font-size:{size}px;font-weight:700;"
    )
    label.ensurePolished()
    width = QFontMetrics(label.font()).horizontalAdvance(label.text())
    label.setFixedSize(width + (14 if size < 11 else 18), 21)
    return label


class CreatorStack(QWidget):
    """Overlapping linked-creator avatars with a +N chip, fixed size, no overlap with neighbours."""

    def __init__(self, creators: tuple[str, ...], size: int = 28, shown: int = 3, parent: QWidget | None = None):
        super().__init__(parent)
        visible = creators[:shown]
        step = size - 9
        extra = len(creators) - len(visible)
        width = (step * (len(visible) - 1) + size if visible else 0) + (size + 4 if extra > 0 else 0)
        self.setFixedSize(max(width, 1), size)
        for index, username in enumerate(visible):
            ring = QFrame(self)
            ring.setObjectName("AssetAvatarRing")
            ring.setGeometry(index * step, 0, size, size)
            LinkedCreatorAvatar(username, size - 4, parent=ring).move(2, 2)
        if extra > 0:
            more = QLabel(f"+{extra}", self)
            more.setObjectName("AssetMoreCreators")
            more.setAlignment(Qt.AlignmentFlag.AlignCenter)
            more.setGeometry(width - size, 0, size, size)
        self.setToolTip(", ".join(creators) if creators else "No linked creators")


# --------------------------------------------------------------------------- Asset Details > Linked Creators (v1.31.0)

class UnlinkBadge(QAbstractButton):
    """Small circular "×" badge on a linked creator's avatar (top-right). Painted as vectors (antialiased), so it
    stays crisp at any device pixel ratio. White fill + thin border + dark ×; hover / pressed darken the fill."""

    SIZE = 20

    def __init__(self, handle: str, parent: QWidget | None = None):
        super().__init__(parent)
        self.handle = handle
        self.setObjectName("LinkedCreatorUnlink")
        self.setFixedSize(ui_scale.px(self.SIZE), ui_scale.px(self.SIZE))
        ui_scale.set_no_scale(self, "all")  # v1.30.0: sized by LinkedCreatorTile._fit with ui_scale.px
        self.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.setToolTip(f"Unlink {handle}")
        self.setAccessibleName(f"Unlink {handle}")
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)

    def sizeHint(self) -> QSize:
        return QSize(self.width(), self.height())

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        hovered = self.underMouse()
        pressed = self.isDown()
        fill = QColor("#E9EAE2") if pressed else QColor("#F4F5EE") if hovered else QColor("#FFFFFF")
        border = QColor("#8E8E86") if hovered or pressed else QColor("#CFCFC7")
        circle = QRectF(self.rect()).adjusted(1.0, 1.0, -1.0, -1.0)
        painter.setPen(QPen(border, 1.0))
        painter.setBrush(fill)
        painter.drawEllipse(circle)
        k = max(1.0, self.width() / self.SIZE)  # v1.30.0: the x grows with the badge (shared UI scale)
        pen = QPen(QColor("#111111" if hovered or pressed else "#2A2A25"), 1.6 * k)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(pen)
        centre = circle.center()
        arm = 3.6 * k
        painter.drawLine(QPointF(centre.x() - arm, centre.y() - arm), QPointF(centre.x() + arm, centre.y() + arm))
        painter.drawLine(QPointF(centre.x() + arm, centre.y() - arm), QPointF(centre.x() - arm, centre.y() + arm))
        painter.end()

    def enterEvent(self, event) -> None:
        super().enterEvent(event)
        self.update()

    def leaveEvent(self, event) -> None:
        super().leaveEvent(event)
        self.update()


LINKED_COLUMNS = 3  # v1.39.2: Asset Details > Linked Creators tiles per row


def linked_grid_cell(index: int, count: int, columns: int = LINKED_COLUMNS) -> tuple[int, int, int]:
    """(row, column, span) of linked creator ``index`` of ``count`` in a grid of ``2 * columns`` equal half-columns.
    Every tile spans two half-columns, so a short last row is centred by starting it one half-column per missing
    tile further right: 5 creators -> 3 in row 0, 2 centred in row 1; 1 or 2 creators -> centred in one row."""
    row, position = divmod(index, columns)
    in_row = min(columns, count - row * columns)
    return row, (columns - in_row) + 2 * position, 2


class LinkedCreatorTile(QWidget):
    """One linked creator in Asset Details: round avatar with the "×" unlink badge over its top-right corner and the
    @handle below. Avatar / handle click -> `openRequested(handle)`; badge click -> `unlinkRequested(handle)` only
    (the badge is a button on top of the avatar, so it eats its own clicks and never opens the profile)."""

    openRequested = Signal(str)
    unlinkRequested = Signal(str)

    AVATAR = 48  # v1.34.0 (was 56): Asset Details fits a maximized window
    PAD = 8  # room around the avatar for the badge, avatar stays centred

    def __init__(self, username: str, parent: QWidget | None = None):
        super().__init__(parent)
        self.username = username
        self.setObjectName("LinkedCreatorTile")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(3)
        self.host = QWidget()
        self.host.setObjectName("LinkedCreatorAvatarHost")
        self.avatar = LinkedCreatorAvatar(username, ui_scale.px(self.AVATAR), parent=self.host)
        self.unlink_button = UnlinkBadge(username, self.host)
        for widget in (self.host, self.avatar):
            ui_scale.set_no_scale(widget, "all")
        self._fit()
        scaler = ui_scale.scaler()
        if scaler is not None:
            scaler.changed.connect(self._fit)  # v1.30.0: avatar, badge and host follow the shared UI factor
        self.unlink_button.raise_()
        self.unlink_button.clicked.connect(lambda *_: self.unlinkRequested.emit(self.username))
        layout.addWidget(self.host, alignment=Qt.AlignmentFlag.AlignHCenter)
        self.name = ElidedLabel(username)
        self.name.setObjectName("LinkedCreatorHandle")
        self.name.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._set_handle_hover(False)
        layout.addWidget(self.name)
        for target in (self.avatar, self.name):
            target.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
            target.setToolTip(f"Open {username} in Creators")
            target.installEventFilter(self)
        creator = VIDEO_CREATORS.get(username)
        self.setToolTip(f"{username} · {creator.niche}" if creator else username)

    def _fit(self, *_args) -> None:
        """v1.30.0: avatar / badge / host in design px (AVATAR, PAD, badge SIZE) -> real px with ui_scale.px."""
        px = ui_scale.px
        avatar, pad, badge_side = px(self.AVATAR), px(self.PAD), px(UnlinkBadge.SIZE)
        self.host.setFixedSize(avatar + 2 * pad, avatar + pad)
        if self.avatar.width() != avatar:
            self.avatar.setFixedSize(avatar, avatar)
            pixmap, self.avatar.is_photo = linked_creator_pixmap(self.username, avatar)
            self.avatar.setPixmap(pixmap)
        self.avatar.move(pad, pad)
        self.unlink_button.setFixedSize(badge_side, badge_side)
        self.unlink_button.move(pad + avatar - badge_side + px(5), pad - px(6))

    def _set_handle_hover(self, hovered: bool) -> None:
        colour = "#4E7A26" if hovered else "#44443E"
        underline = "text-decoration:underline;" if hovered else ""
        self.name.setStyleSheet(f"font-size:11px;color:{colour};{underline}")  # v1.39.2: 11 px (was 10)

    def eventFilter(self, watched, event) -> bool:
        kind = event.type()
        if kind == QEvent.Type.Enter:
            self._set_handle_hover(True)
        elif kind == QEvent.Type.Leave:
            self._set_handle_hover(False)
        elif kind == QEvent.Type.MouseButtonPress and event.button() == Qt.MouseButton.LeftButton:
            return True
        elif kind == QEvent.Type.MouseButtonRelease and event.button() == Qt.MouseButton.LeftButton:
            if watched.rect().contains(event.position().toPoint()):
                self.openRequested.emit(self.username)
            return True
        return super().eventFilter(watched, event)


class UnlinkCreatorDialog(QDialog):
    """App-style confirm for the Linked Creators "×": "Unlink @creator from this asset?" + Cancel / Unlink."""

    def __init__(self, handle: str, asset_name: str = "", parent: QWidget | None = None):
        super().__init__(parent)
        self.handle = handle
        self.setObjectName("UnlinkCreatorDialog")
        self.setWindowTitle("Unlink Creator - Creator Manager Pro")
        self.setModal(True)
        self.setFixedWidth(400)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 22, 24, 20)
        layout.setSpacing(14)
        top = QHBoxLayout()
        top.setSpacing(14)
        badge_icon = QLabel()
        badge_icon.setObjectName("UnlinkDialogIcon")
        badge_icon.setFixedSize(44, 44)
        badge_icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        badge_icon.setPixmap(icon_pixmap("unlink", "#C64D4D", 20))
        top.addWidget(badge_icon, alignment=Qt.AlignmentFlag.AlignTop)
        texts = QVBoxLayout()
        texts.setSpacing(5)
        title = QLabel("Unlink Creator")
        title.setObjectName("UnlinkDialogTitle")
        texts.addWidget(title)
        self.message = QLabel(f"Unlink {handle} from this asset?")
        self.message.setObjectName("UnlinkDialogText")
        self.message.setWordWrap(True)
        texts.addWidget(self.message)
        note = QLabel("The creator stays in Creators; only this link is removed"
                      + (f" from {asset_name}." if asset_name else "."))
        note.setObjectName("UnlinkDialogNote")
        note.setWordWrap(True)
        texts.addWidget(note)
        top.addLayout(texts, stretch=1)
        layout.addLayout(top)
        buttons = QHBoxLayout()
        buttons.setSpacing(10)
        buttons.addStretch()
        self.cancel_button = QPushButton("Cancel")
        self.cancel_button.setObjectName("UnlinkCancelButton")
        self.unlink_button = QPushButton("Unlink")
        self.unlink_button.setObjectName("UnlinkConfirmButton")
        for button in (self.cancel_button, self.unlink_button):
            button.setFixedHeight(36)
            button.setMinimumWidth(96)
            button.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
            buttons.addWidget(button)
        self.cancel_button.setDefault(True)  # Enter never unlinks by accident
        self.cancel_button.clicked.connect(self.reject)
        self.unlink_button.clicked.connect(self.accept)
        layout.addLayout(buttons)


# --------------------------------------------------------------------------- horizontal asset card

class AssetCard(QFrame):
    """Horizontal asset card: avatar | badges, name, handle, platform; bottom stats row.

    v1.11.0 multi-select: ``set_checked`` shows the lime checkbox at the card's top-right and gives the card a lime
    border + tint; Ctrl+click emits ``toggleRequested``; right-click emits ``contextRequested`` (global position).
    v1.26.0: the per-card 3-dot menu is gone (it reserved no space once removed); every card action lives in the
    page's right-click menu (``AssetsPage.selection_menu``) and the details panel Quick Actions.
    """

    clicked = Signal(int)
    toggleRequested = Signal(int)
    contextRequested = Signal(int, QPoint)

    HEIGHT = 178
    MIN_WIDTH = 300
    # v1.34.0: the page sizes the cards so the visible rows fill the grid exactly (no half-cut last row); the
    # height stays inside [MIN_HEIGHT, MAX_HEIGHT] design px and the content (top block | stretch | stats) adapts.
    MIN_HEIGHT = 150
    MAX_HEIGHT = 200

    def __init__(self, asset: Asset, selected: bool = False, parent: QWidget | None = None):
        super().__init__(parent)
        self.asset = asset
        self.setObjectName("AssetCard")
        self.setProperty("selected", selected)
        self.setProperty("checked", False)
        ui_scale.set_no_scale(self, "size")  # v1.34.0: real-px size set here and by AssetsPage._fit_card_rows
        self.setFixedHeight(ui_scale.px(self.HEIGHT))
        self.setMinimumWidth(ui_scale.px(self.MIN_WIDTH))
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))

        root = QVBoxLayout(self)
        root.setContentsMargins(16, 13, 12, 11)
        root.setSpacing(0)

        top = QHBoxLayout()
        top.setSpacing(12)
        picture = QLabel()
        picture.setPixmap(asset_picture(asset, 64))
        picture.setFixedSize(64, 64)
        top.addWidget(picture, alignment=Qt.AlignmentFlag.AlignTop)

        info = QVBoxLayout()
        info.setSpacing(2)
        info.setContentsMargins(0, 0, 0, 0)
        badges = QHBoxLayout()
        badges.setSpacing(5)
        badges.addWidget(badge(asset.monetization, MONETIZATION_COLORS[asset.monetization], size=10))
        badges.addWidget(badge(status_text(asset.status), ASSET_STATUS_COLORS[asset.status], dot=True, size=10))
        badges.addStretch()
        badges.addSpacing(2)
        self.check = SelectCheck()
        self.check.setChecked(True)
        self.check.hide()
        self.check.clicked.connect(lambda _checked=False: self.toggleRequested.emit(self.asset.identifier))
        badges.addWidget(self.check, alignment=Qt.AlignmentFlag.AlignTop)
        info.addLayout(badges)
        info.addSpacing(6)
        name = ElidedLabel(asset.name)
        name.setObjectName("AssetCardName")
        info.addWidget(name)
        handle = ElidedLabel(asset.handle)
        handle.setObjectName("AssetCardHandle")
        info.addWidget(handle)
        platform_row = QHBoxLayout()
        platform_row.setSpacing(6)
        logo = QLabel()
        logo.setPixmap(platform_logo(asset.platform, 16))
        logo.setFixedSize(16, 16)
        platform_row.addWidget(logo)
        platform_name = ElidedLabel(platform_label(asset))
        platform_name.setObjectName("AssetCardPlatform")
        platform_row.addWidget(platform_name, stretch=1)
        info.addSpacing(2)
        info.addLayout(platform_row)
        top.addLayout(info, stretch=1)
        root.addLayout(top)
        root.addStretch()

        divider = QFrame()
        divider.setObjectName("AssetCardDivider")
        divider.setFixedHeight(1)
        root.addWidget(divider)
        root.addSpacing(9)

        bottom = QHBoxLayout()
        bottom.setSpacing(16)
        bottom.addLayout(self._stat("users", format_count(asset.followers), "Followers"))
        bottom.addLayout(self._stat("money", format_money(asset.avg_earnings), "/mo"))
        bottom.addStretch()
        bottom.addWidget(CreatorStack(asset.creators), alignment=Qt.AlignmentFlag.AlignVCenter)
        root.addLayout(bottom)

    @staticmethod
    def _stat(icon_name: str, value: str, caption: str) -> QHBoxLayout:
        layout = QHBoxLayout()
        layout.setSpacing(7)
        layout.addWidget(IconLabel(icon_name, 18, "#44443E"), alignment=Qt.AlignmentFlag.AlignVCenter)
        texts = QVBoxLayout()
        texts.setSpacing(0)
        value_label = QLabel(value)
        value_label.setObjectName("AssetCardStatValue")
        texts.addWidget(value_label)
        caption_label = QLabel(caption)
        caption_label.setObjectName("AssetCardStatCaption")
        texts.addWidget(caption_label)
        layout.addLayout(texts)
        return layout

    def set_selected(self, selected: bool) -> None:
        self.setProperty("selected", selected)
        self.style().unpolish(self)
        self.style().polish(self)

    def is_checked(self) -> bool:
        return bool(self.property("checked"))

    def set_checked(self, checked: bool) -> None:
        """Multi-select state (lime border/tint + visible checkbox); separate from the details `selected` state."""
        if checked == self.is_checked():
            return
        self.setProperty("checked", checked)
        self.check.setVisible(checked)
        self.style().unpolish(self)
        self.style().polish(self)
        self.update()

    def mousePressEvent(self, event) -> None:
        # accept so a press on a card never starts the grid's rubber band (the host only sees empty-space presses)
        if event.button() == Qt.MouseButton.LeftButton:
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton and self.rect().contains(event.position().toPoint()):
            if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
                self.toggleRequested.emit(self.asset.identifier)
            else:
                self.clicked.emit(self.asset.identifier)
        super().mouseReleaseEvent(event)

    def contextMenuEvent(self, event) -> None:
        self.contextRequested.emit(self.asset.identifier, event.globalPos())
        event.accept()


class AssetGridHost(RubberBandHost):
    """Scroll content of the asset grid (v1.11.0): rubber-band selection on empty space (see app.widgets.selection)."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent, object_name="AssetCardsHost")


# --------------------------------------------------------------------------- details

class EarningsChart(QWidget):
    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.values: tuple[int, ...] = ()
        self.setMinimumHeight(92)  # v1.39.2: Recent Performance gets more height (v1.34.0: 56, before: 118)

    def set_values(self, values: tuple[int, ...]) -> None:
        self.values = values
        self.update()

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        left, right, top, bottom = 6, 6, 18, 20
        chart = QRectF(left, top, max(1, self.width() - left - right), max(1, self.height() - top - bottom))
        font = QFont(self.font())
        font.setPointSizeF(8.5)
        p.setFont(font)
        values = self.values or (0,) * len(MONTHS)
        maximum = max(values) or 1
        group = chart.width() / len(MONTHS)
        bar = min(22.0, group * .52)
        p.setPen(QPen(QColor("#EBEBE4"), 1))
        p.drawLine(int(chart.left()), int(chart.bottom()), int(chart.right()), int(chart.bottom()))
        for index, label in enumerate(MONTHS):
            value = values[index] if index < len(values) else 0
            centre = chart.left() + group * (index + .5)
            height = chart.height() * value / maximum if max(values) else 4
            last = index == len(MONTHS) - 1
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor("#A7E526" if last else "#D9F2A8") if max(values) else QColor("#ECECE5"))
            p.drawRoundedRect(QRectF(centre - bar / 2, chart.bottom() - height, bar, height), 3, 3)
            p.setPen(QColor("#77776F"))
            p.drawText(QRectF(centre - group / 2, chart.bottom() + 4, group, 14), Qt.AlignmentFlag.AlignCenter, label)
            if last and max(values):
                p.setPen(QColor("#2E3E14"))
                bold = QFont(font)
                bold.setBold(True)
                p.setFont(bold)
                p.drawText(QRectF(centre - 40, chart.bottom() - height - 16, 80, 14), Qt.AlignmentFlag.AlignCenter, format_money(value))
                p.setFont(font)
        if not max(values):
            p.setPen(QColor("#8A8A80"))
            p.drawText(QRectF(chart.left(), chart.top(), chart.width(), chart.height() - 6), Qt.AlignmentFlag.AlignCenter, "No earnings yet — not monetized")
        p.end()


class YouTubePerformanceBox(QWidget):
    """v1.12.0: real YouTube data in Recent Performance — Last Sync + source, Stale badge, channel counts (only when a
    source saved them) and the latest synced videos (title, publish date, views or —, 24h gain when two dated counts
    exist). Filled by `set_state(dict)` from the page; never shows demo numbers."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("YouTubePerformance")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)
        status_row = QHBoxLayout()
        status_row.setSpacing(6)
        self.last_sync = QLabel("Never synced")
        self.last_sync.setObjectName("YouTubeLastSync")
        self.last_sync.setWordWrap(True)
        self.last_sync.setStyleSheet("font-size:11px;color:#55554E;")
        status_row.addWidget(self.last_sync, stretch=1)
        self.stale = badge("Stale", ("#FFF4DF", "#A77A38"), dot=True)
        self.stale.setObjectName("YouTubeStaleBadge")
        self.stale.hide()
        status_row.addWidget(self.stale, alignment=Qt.AlignmentFlag.AlignTop)
        layout.addLayout(status_row)
        self.error = QLabel()
        self.error.setObjectName("YouTubeSyncError")
        self.error.setWordWrap(True)
        self.error.setStyleSheet("font-size:10px;color:#A77A38;")
        self.error.hide()
        layout.addWidget(self.error)
        self.metrics = QHBoxLayout()
        self.metrics.setSpacing(7)
        layout.addLayout(self.metrics)
        self.rows = QVBoxLayout()
        self.rows.setSpacing(5)
        layout.addLayout(self.rows)
        layout.addStretch(1)  # v1.39.2: spare panel height stays inside Recent Performance, below its rows
        self.state: dict = {}

    @staticmethod
    def _metric_card(caption: str, value: str, tip: str) -> QFrame:
        card = QFrame()
        card.setObjectName("VideoStatCard")
        card.setToolTip(tip)
        box = QVBoxLayout(card)
        box.setContentsMargins(9, 7, 9, 8)
        box.setSpacing(2)
        label = QLabel(caption)
        label.setStyleSheet("font-size:10px;color:#66665E;")
        box.addWidget(label)
        number = QLabel(value)
        number.setStyleSheet("font-size:13px;font-weight:700;")
        box.addWidget(number)
        return card

    @staticmethod
    def _video_row(video) -> QFrame:
        from app.services.youtube_sync import format_local, format_views

        row = QFrame()
        row.setObjectName("YouTubeVideoRow")
        row.setStyleSheet("#YouTubeVideoRow{background:#FAFAF6;border:1px solid #ECECE4;border-radius:8px;}")
        box = QVBoxLayout(row)
        box.setContentsMargins(9, 6, 9, 7)
        box.setSpacing(2)
        title = ElidedLabel(video.title or video.video_id)
        title.setObjectName("YouTubeVideoTitle")
        title.setStyleSheet("font-size:11px;font-weight:700;")
        box.addWidget(title)
        parts = [f"Published {format_local(video.published_at, '%d %b %Y')}", f"Views {format_views(video.views)}"]
        if video.gain_24h is not None:
            parts.append(f"24h {'+' if video.gain_24h >= 0 else ''}{video.gain_24h:,}")
        meta = QLabel(" · ".join(parts))
        meta.setObjectName("YouTubeVideoMeta")
        meta.setStyleSheet("font-size:10px;color:#55554E;")
        box.addWidget(meta)
        tip = (f"{video.title}\nSource: {video.source} ({video.source_url})\n"
               f"Counted: {format_local(video.captured_at)}")
        if video.gain_24h is not None:
            tip += f"\n24h gain vs count from {format_local(video.gain_since)}"
        row.setToolTip(tip)
        return row

    def set_state(self, state: dict) -> None:
        from app.services.youtube_sync import SOURCE_NAME, STATUS_STALE, format_local

        self.state = state
        AssetDetailsPanel._clear(self.metrics)
        AssetDetailsPanel._clear(self.rows)
        last = state.get("last_sync_at", "")
        if state.get("syncing"):
            text = "Syncing from YouTube RSS…"
        elif last:
            text = f"Last Sync: {format_local(last)} · Source: {SOURCE_NAME}"
        else:
            text = "Never synced. Press Sync Now to read the public RSS feed."
        self.last_sync.setText(text)
        stale = state.get("sync_status") == STATUS_STALE
        self.stale.setVisible(stale)
        self.error.setVisible(stale)
        if stale:
            attempt = format_local(state.get("sync_attempt_at", ""))
            self.error.setText(f"Sync failed {attempt}: {state.get('sync_error') or 'unknown error'}. "
                               "Showing the last saved data.")
        labels = {"subscribers": "Subscribers", "channel_views": "Channel views"}
        for key, caption in labels.items():
            metric = (state.get("metrics") or {}).get(key)
            if metric:
                tip = f"Source: {metric['source']} ({metric['source_url']})\nCounted: {format_local(metric['captured_at'])}"
                self.metrics.addWidget(self._metric_card(caption, f"{int(metric['value']):,}", tip))
        videos = state.get("videos") or []
        for video in videos:
            self.rows.addWidget(self._video_row(video))
        if not videos:
            empty = QLabel("No synced videos yet." if not last else "The feed listed no videos.")
            empty.setStyleSheet("font-size:11px;color:#77776F;")
            self.rows.addWidget(empty)


class AssetDetailsPanel(QFrame):
    backRequested = Signal()
    openRequested = Signal(int)
    editRequested = Signal(int)
    deleteRequested = Signal(int)
    monetizationRequested = Signal(int)
    linkCreatorRequested = Signal(int)
    syncRequested = Signal(int)  # v1.12.0 YouTube Sync Now
    unlinkCreatorRequested = Signal(int, str)  # v1.31.0 avatar "×": asset identifier, handle
    openCreatorRequested = Signal(str)         # v1.31.0 avatar / @handle click: open the creator in Creators

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("DetailsCard")
        self.asset: Asset | None = None
        self.stack = QStackedLayout(self)
        self.stack.setContentsMargins(0, 0, 0, 0)
        self.stack.addWidget(self._build_empty())
        self.content = self._build_content()
        self.stack.addWidget(self.content)

    def minimumSizeHint(self):
        return QSize(0, self.layout().sizeHint().height())

    def _build_empty(self) -> QWidget:
        widget = QWidget()
        layout = QVBoxLayout(widget)
        layout.setContentsMargins(28, 45, 28, 45)
        layout.addStretch()
        title = QLabel("Select an asset")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        title.setStyleSheet("font-size:18px;font-weight:700;")
        layout.addWidget(title)
        text = QLabel("Choose an asset card to see its details and quick actions.")
        text.setAlignment(Qt.AlignmentFlag.AlignCenter)
        text.setWordWrap(True)
        text.setStyleSheet("font-size:12px;color:#77776F;")
        layout.addWidget(text)
        layout.addStretch()
        return widget

    @staticmethod
    def _small_button(text: str, icon_name: str | None = None) -> QToolButton:
        button = QToolButton()
        button.setObjectName("VideoCopyButton")
        button.setText((" " + text) if icon_name else text)
        if icon_name:
            button.setIcon(icon(icon_name, size=13))
            button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        button.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        return button

    def _section_header(self, text: str, icon_name: str, button: QToolButton | None = None) -> tuple[QWidget, QLabel]:
        widget = QWidget()
        layout = QHBoxLayout(widget)
        layout.setContentsMargins(0, 3, 0, 0)  # v1.34.0 (was 6): the panel fits a maximized window
        layout.setSpacing(6)
        layout.addWidget(IconLabel(icon_name, 15, "#405B1D"))
        label = QLabel(text)
        label.setStyleSheet("font-size:13px;font-weight:700;")
        layout.addWidget(label)
        layout.addStretch()
        if button is not None:
            layout.addWidget(button)
        return widget, label

    def _build_content(self) -> QWidget:
        widget = QWidget()
        layout = QVBoxLayout(widget)
        layout.setContentsMargins(16, 12, 16, 12)  # v1.34.0 (was 16, 14, 16, 16 / 9)
        layout.setSpacing(5)

        header = QHBoxLayout()
        title = QLabel("Asset Details")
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

        hero = QHBoxLayout()
        hero.setSpacing(14)
        self.picture = QLabel()
        self.picture.setFixedSize(64, 64)
        hero.addWidget(self.picture, alignment=Qt.AlignmentFlag.AlignTop)
        names = QVBoxLayout()
        names.setSpacing(2)
        self.name = ElidedLabel()
        self.name.setStyleSheet("font-size:17px;font-weight:700;")
        names.addWidget(self.name)
        self.badges = QHBoxLayout()
        self.badges.setSpacing(6)
        names.addLayout(self.badges)
        platform_row = QHBoxLayout()
        platform_row.setSpacing(6)
        self.platform_badge = QLabel()
        self.platform_badge.setFixedSize(16, 16)
        platform_row.addWidget(self.platform_badge)
        self.platform_name = ElidedLabel()
        self.platform_name.setStyleSheet("font-size:12px;color:#44443E;")
        platform_row.addWidget(self.platform_name, stretch=1)
        names.addLayout(platform_row)
        self.handle = ElidedLabel()
        self.handle.setStyleSheet("font-size:12px;color:#668E39;font-weight:600;")
        names.addWidget(self.handle)
        names.addStretch()
        hero.addLayout(names, stretch=1)
        layout.addLayout(hero)

        # Basic Information
        edit_info = self._small_button("Edit")
        edit_info.clicked.connect(lambda: self._emit(self.editRequested))
        layout.addWidget(self._section_header("Basic Information", "file", edit_info)[0])
        info_card = QFrame()
        info_card.setObjectName("AssetInfoCard")
        grid = QGridLayout(info_card)
        grid.setContentsMargins(11, 5, 11, 5)
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(2)
        self.values: dict[str, ElidedLabel] = {}
        rows = (
            ("users", "Followers", "followers"),
            ("money", "Avg. Monthly Earnings", "earnings"),
            ("layers", "Asset Type", "asset_type"),
            ("tag", "Niche", "niche"),
            ("user-plus", "Linked Creators", "linked"),
            ("map-pin", "Country", "country"),
            ("calendar", "Created Date", "created"),
            ("user", "Contact", "email"),
            ("check-circle", "Status", "status"),
        )
        for row, (icon_name, caption, key) in enumerate(rows):
            grid.addWidget(IconLabel(icon_name, 15, "#55554E"), row, 0)
            label = QLabel(caption)
            label.setStyleSheet("font-size:11px;color:#66665E;")
            grid.addWidget(label, row, 1)
            value = ElidedLabel("—")
            value.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            value.setStyleSheet("font-size:11px;font-weight:600;")
            grid.addWidget(value, row, 2)
            self.values[key] = value
        grid.setColumnStretch(2, 1)
        layout.addWidget(info_card)

        # About / Notes
        copy = self._small_button("Copy", "copy")
        copy.clicked.connect(self._copy_notes)
        layout.addWidget(self._section_header("About / Notes", "file", copy)[0])
        notes_card = QFrame()
        notes_card.setObjectName("VideoCaptionCard")
        notes_layout = QVBoxLayout(notes_card)
        notes_layout.setContentsMargins(11, 7, 11, 7)
        self.notes = QLabel()
        self.notes.setWordWrap(True)
        self.notes.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.notes.setStyleSheet("font-size:11px;color:#44443E;")
        notes_layout.addWidget(self.notes)
        layout.addWidget(notes_card)

        # Linked Creators
        manage = self._small_button("Manage")
        manage.clicked.connect(lambda: self._emit(self.linkCreatorRequested))
        creators_header, self.creators_title = self._section_header("Linked Creators", "users", manage)
        layout.addWidget(creators_header)
        self.creators_holder = QWidget()
        self.creators_grid = QGridLayout(self.creators_holder)
        self.creators_grid.setContentsMargins(0, 2, 0, 2)
        self.creators_grid.setHorizontalSpacing(0)   # v1.39.2: even spacing comes from the equal half-columns
        self.creators_grid.setVerticalSpacing(10)
        layout.addWidget(self.creators_holder)

        # Recent Performance
        self.sync_button = self._small_button("Sync Now", "refresh")
        self.sync_button.setObjectName("YouTubeSyncButton")
        self.sync_button.clicked.connect(lambda: self._emit(self.syncRequested))
        layout.addWidget(self._section_header("Recent Performance", "chart", self.sync_button)[0])
        self.youtube = YouTubePerformanceBox()
        # v1.39.2: the YouTube data sits in a card that takes the spare panel height (no empty band under Quick Actions)
        self.youtube_card = QFrame()
        self.youtube_card.setObjectName("AssetPerformanceCard")
        self.youtube_card.setMinimumHeight(96)
        card_box = QVBoxLayout(self.youtube_card)
        card_box.setContentsMargins(12, 10, 12, 10)
        card_box.addWidget(self.youtube)
        layout.addWidget(self.youtube_card, stretch=1)
        self.demo_stats = QWidget()
        stats = QHBoxLayout(self.demo_stats)
        stats.setContentsMargins(0, 0, 0, 0)
        stats.setSpacing(7)
        self.stat_values: dict[str, QLabel] = {}
        for key, caption, icon_name in (("reach", "Reach (30d)", "chart"), ("engagement", "Engagement", "check-circle"), ("growth", "Earnings Δ", "arrow-up")):
            card = QFrame()
            card.setObjectName("VideoStatCard")
            card_layout = QVBoxLayout(card)
            card_layout.setContentsMargins(9, 5, 9, 5)
            card_layout.setSpacing(1)
            head = QHBoxLayout()
            head.setSpacing(4)
            head.addWidget(IconLabel(icon_name, 12, "#668E39"))
            label = QLabel(caption)
            label.setStyleSheet("font-size:10px;color:#66665E;")
            head.addWidget(label)
            head.addStretch()
            card_layout.addLayout(head)
            value = QLabel("—")
            value.setAlignment(Qt.AlignmentFlag.AlignCenter)
            value.setStyleSheet("font-size:13px;font-weight:700;")
            card_layout.addWidget(value)
            self.stat_values[key] = value
            stats.addWidget(card)
        layout.addWidget(self.demo_stats)
        chart_card = QFrame()
        self.chart_card = chart_card
        chart_card.setObjectName("VideoStatCard")
        chart_layout = QVBoxLayout(chart_card)
        chart_layout.setContentsMargins(10, 8, 10, 6)
        chart_layout.setSpacing(4)
        chart_title = QLabel("Monthly earnings (last 6 months)")
        chart_title.setStyleSheet("font-size:10px;color:#66665E;")
        chart_layout.addWidget(chart_title)
        self.chart = EarningsChart()
        chart_layout.addWidget(self.chart, stretch=1)
        chart_card.setMaximumHeight(260)  # v1.39.2: grows with the panel (more room for the chart), capped
        layout.addWidget(chart_card, stretch=1)

        # Quick Actions - v1.39.2 (owner mockup): Open Asset | Link Creator (equal width), Delete Asset full width below.
        # "Mark as Monetized" / "Edit Asset" left this card: editing (incl. monetization) stays on the Basic Information
        # "Edit" button, the card right-click menu "Edit Asset" and the Edit Asset form; the signals stay.
        layout.addSpacing(4)
        layout.addWidget(self._section_header("Quick Actions", "grid")[0])
        actions = QGridLayout()
        actions.setContentsMargins(0, 2, 0, 0)
        actions.setHorizontalSpacing(8)
        actions.setVerticalSpacing(8)
        self.open_button = self._action("external-link", "Open Asset", self.openRequested)
        self.link_button = self._action("user-plus", "Link Creator", self.linkCreatorRequested)
        actions.addWidget(self.open_button, 0, 0)
        actions.addWidget(self.link_button, 0, 1)
        actions.setColumnStretch(0, 1)
        actions.setColumnStretch(1, 1)
        self.delete_button = QPushButton("  Delete Asset")
        self.delete_button.setObjectName("DangerButton")
        self.delete_button.setIcon(icon("trash", "#C64D4D", 15))
        self.delete_button.setFixedHeight(34)
        self.delete_button.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.delete_button.clicked.connect(lambda: self._emit(self.deleteRequested))
        actions.addWidget(self.delete_button, 1, 0, 1, 2)
        layout.addLayout(actions)
        # v1.39.2: no trailing stretch any more - spare height goes to Recent Performance, so Quick Actions sit at the
        # panel's bottom inset instead of above an empty band
        return widget

    def _action(self, icon_name: str, text: str, signal: Signal) -> QPushButton:
        button = QPushButton("  " + text)
        button.setObjectName("AssetActionButton")
        button.setIcon(icon(icon_name, size=15))
        button.setFixedHeight(34)
        button.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        button.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        button.clicked.connect(lambda: self._emit(signal))
        return button

    def _emit(self, signal: Signal) -> None:
        if self.asset is not None:
            signal.emit(self.asset.identifier)

    def _copy_notes(self) -> None:
        if self.asset is not None:
            QApplication.clipboard().setText(self.asset.notes)

    @staticmethod
    def _clear(layout) -> None:
        while layout.count():
            item = layout.takeAt(0)
            old = item.widget()
            if old is not None:
                old.hide()
                old.setParent(None)
                old.deleteLater()

    def set_youtube_state(self, state: dict | None) -> None:
        """state None = not a synced YouTube asset (demo stats + earnings chart stay); a dict = real YouTube data."""
        youtube = state is not None
        self.youtube_card.setVisible(youtube)
        self.youtube.setVisible(youtube)
        self.sync_button.setVisible(youtube)
        self.demo_stats.setVisible(not youtube)
        self.chart_card.setVisible(not youtube)
        if youtube:
            self.youtube.set_state(state)
            syncing = bool(state.get("syncing"))
            self.sync_button.setEnabled(not syncing)
            self.sync_button.setText(" Syncing…" if syncing else " Sync Now")

    def set_asset(self, asset: Asset | None, youtube: dict | None = None) -> None:
        self.asset = asset
        self.set_youtube_state(youtube if asset is not None else None)
        if asset is None:
            self.stack.setCurrentIndex(0)
            return
        self.stack.setCurrentIndex(1)
        self.picture.setPixmap(asset_picture(asset, 64))
        self.name.setText(asset.name)
        self._clear(self.badges)
        self.badges.addWidget(badge(asset.monetization, MONETIZATION_COLORS[asset.monetization]))
        self.badges.addWidget(badge(status_text(asset.status), ASSET_STATUS_COLORS[asset.status], dot=True))
        self.badges.addStretch()
        self.platform_badge.setPixmap(platform_logo(asset.platform, 16))
        self.platform_name.setText(platform_label(asset))
        self.handle.setText(asset.handle)
        self.values["followers"].setText(f"{asset.followers:,}" if asset.followers or asset.store_id is None else "—")
        self.values["earnings"].setText(format_money(asset.avg_earnings) if asset.avg_earnings else "—")
        self.values["asset_type"].setText(asset.asset_type)
        self.values["niche"].setText(asset.niche)
        count = len(asset.creators)
        self.values["linked"].setText(f"{count} creator{'s' if count != 1 else ''}")
        self.values["country"].setText(asset.country)
        self.values["created"].setText(asset.created)
        self.values["email"].setText(asset.email)
        self.values["status"].setText(asset.status)
        self.notes.setText(asset.notes or "No notes yet.")

        self.creators_title.setText(f"Linked Creators ({count})")
        self._clear(self.creators_grid)
        for index, username in enumerate(asset.creators):
            row, column, span = linked_grid_cell(index, count)
            self.creators_grid.addWidget(self._creator_tile(username, asset.identifier), row, column, 1, span)
        if not asset.creators:
            empty = QLabel("No creators linked yet.")
            empty.setStyleSheet("font-size:11px;color:#77776F;")
            self.creators_grid.addWidget(empty, 0, 0, 1, 2 * LINKED_COLUMNS)
        for column in range(2 * LINKED_COLUMNS):
            self.creators_grid.setColumnStretch(column, 1)

        self.stat_values["reach"].setText(asset.reach)
        self.stat_values["engagement"].setText(asset.engagement)
        values = asset.performance
        if len(values) >= 2 and values[-2]:
            change = round((values[-1] - values[-2]) * 100 / values[-2], 1)
            self.stat_values["growth"].setText(f"{'+' if change >= 0 else ''}{change}%")
            self.stat_values["growth"].setStyleSheet("font-size:13px;font-weight:700;color:#4C8520;")
        else:
            self.stat_values["growth"].setText("—")
            self.stat_values["growth"].setStyleSheet("font-size:13px;font-weight:700;")
        self.chart.set_values(values)

    def _creator_tile(self, username: str, identifier: int | None = None) -> QWidget:
        tile = LinkedCreatorTile(username)
        tile.openRequested.connect(self.openCreatorRequested)
        if identifier is not None:
            tile.unlinkRequested.connect(lambda handle, ident=identifier: self.unlinkCreatorRequested.emit(ident, handle))
        return tile
