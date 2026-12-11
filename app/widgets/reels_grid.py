"""Video Manager Reels Grid (v1.32.0): portrait 9:16 video cards in a responsive grid, the default Video Manager view.

Shares the page's data, search, filters, status counts and pagination with the table (List View): the page hands
it the current page's ``Video`` rows. Cards are pooled and re-bound across pages; thumbnails load lazily (only cards
near the viewport ask for one) through ``ReelThumbnailProvider`` - the v1.24.0 async loader (memory -> disk cache ->
local frame -> platform thumbnail) with its own portrait (9:16) cache, so Reels are not cut from the table's
landscape crop. Creator photos load on first paint and are cached per size (HiDPI-crisp).

Card anatomy (owner's mockup): 9:16 thumbnail with a centred translucent Play circle, a top-left 28 x 28 frosted tab
(radii 12 / 0 / 10 / 0) with the source platform's brand logo, a white Reels icon top-right and a bottom gradient
overlay (Views + Likes, 20 px creator photo + @handle, "Niche · Reel Type"); a white footer with the Download / Upload
status pills and Play, Download, Favorite, 3-dots - wired by the page to the same handlers as the table.

Icons: Lucide (ISC licence, see app/resources/lucide/LICENSE) paths drawn in code.
"""

from functools import lru_cache
from math import ceil
from pathlib import Path

from PySide6.QtCore import QByteArray, QPoint, QPointF, QRect, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import (
    QColor,
    QCursor,
    QFont,
    QGuiApplication,
    QImage,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QPolygonF,
)
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QScrollArea, QSizePolicy, QToolButton, QWidget

from app.data.video_data import SAVED_VIDEO_CREATORS, VIDEO_CREATORS, Video
from app.resources.artwork import video_thumbnail
from app.resources.brand_logos import brand_pixmap, has_brand
from app.services import video_media
from app.storage.creator_store import display_username, normalize_username
from app import ui_scale
from app.widgets import video_thumbs as vt
from app.widgets.video_table import STATUS_COLORS

LIME = "#D7FF59"
CARD_RADIUS = 12
TAB_SIZE = 28
TAB_RADII = (12, 0, 10, 0)            # top-left, top-right, bottom-right, bottom-left (matches the 12 px card corner)
TAB_BACKGROUND = QColor(0, 0, 0, round(0.55 * 255))
TAB_LOGO = 14
REELS_ICON = 22
DP_SIZE = 20
DP_BORDER = 1.5
DP_GAP = 6
FOOTER_HEIGHT = 50
GRID_GAP = 16
GRID_MARGIN = 14
MIN_CARD_WIDTH = 280                  # design px; v1.32.0: 230 let a 1120 px window squeeze in 4 narrow columns
MAX_COLUMNS = 4
MAX_COLUMNS_WITH_DETAILS = 3
RATIO = 16 / 9                        # height / width of the thumbnail (9:16 portrait)
PORTRAIT_SIZE = QSize(432, 768)       # stored portrait thumbnail (JPEG), cover-cropped to 9:16
COMPACT_FOOTER_WIDTH = 300            # below this card width "Download pending" / "Upload pending" read "Pending"
PLATFORMS = ("instagram", "tiktok", "youtube", "facebook")

# ---------------------------------------------------------------- Lucide icons (ISC)
_STAR = ("M11.525 2.295a.53.53 0 0 1 .95 0l2.31 4.679a2.12 2.12 0 0 0 1.595 1.16l5.166.756a.53.53 0 0 1 .294.904"
         "l-3.736 3.638a2.12 2.12 0 0 0-.611 1.878l.882 5.14a.53.53 0 0 1-.771.56l-4.618-2.428a2.12 2.12 0 0 0-1.973 0"
         "L6.396 21.01a.53.53 0 0 1-.77-.56l.881-5.139a2.12 2.12 0 0 0-.611-1.879L2.16 9.795a.53.53 0 0 1 .294-.906"
         "l5.165-.755a2.12 2.12 0 0 0 1.597-1.16z")
_ICONS = {
    "reels": ('<path d="M20.2 6 3 11l-.9-2.4c-.3-1.1.3-2.2 1.3-2.5l13.5-4c1.1-.3 2.2.3 2.5 1.3Z"/>'
              '<path d="m6.2 5.3 3.1 3.9"/><path d="m12.4 3.4 3.1 4"/>'
              '<path d="M3 11h18v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2Z"/>'
              '<path d="m10.2 13.6 4.6 2.65-4.6 2.65Z" fill="{c}"/>'),          # clapperboard + play mark
    "play": '<path d="M6 3.8a.8.8 0 0 1 1.2-.7l12.6 8.2a.8.8 0 0 1 0 1.4L7.2 20.9a.8.8 0 0 1-1.2-.7Z"/>',
    "heart": ('<path d="M19 14c1.49-1.46 3-3.21 3-5.5A5.5 5.5 0 0 0 16.5 3c-1.76 0-3 .5-4.5 2-1.5-1.5-2.74-2-4.5-2'
              'A5.5 5.5 0 0 0 2 8.5c0 2.3 1.5 4.05 3 5.5l7 7Z"/>'),
    "download": ('<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><path d="m7 10 5 5 5-5"/>'
                 '<path d="M12 15V3"/>'),
    "star": f'<path d="{_STAR}"/>',
    "star-filled": f'<path d="{_STAR}" fill="{{c}}"/>',
    "more": ('<circle cx="12" cy="12" r="1" fill="{c}"/><circle cx="12" cy="5" r="1" fill="{c}"/>'
             '<circle cx="12" cy="19" r="1" fill="{c}"/>'),
    "grid": ('<rect width="7" height="7" x="3" y="3" rx="1"/><rect width="7" height="7" x="14" y="3" rx="1"/>'
             '<rect width="7" height="7" x="14" y="14" rx="1"/><rect width="7" height="7" x="3" y="14" rx="1"/>'),
    "grid-filled": ('<rect width="7" height="7" x="3" y="3" rx="1.4" fill="{c}"/>'
                    '<rect width="7" height="7" x="14" y="3" rx="1.4" fill="{c}"/>'
                    '<rect width="7" height="7" x="14" y="14" rx="1.4" fill="{c}"/>'
                    '<rect width="7" height="7" x="3" y="14" rx="1.4" fill="{c}"/>'),
    "list": ('<path d="M3 12h.01"/><path d="M3 18h.01"/><path d="M3 6h.01"/><path d="M8 12h13"/>'
             '<path d="M8 18h13"/><path d="M8 6h13"/>'),
    "globe": ('<circle cx="12" cy="12" r="10"/><path d="M12 2a14.5 14.5 0 0 0 0 20 14.5 14.5 0 0 0 0-20"/>'
              '<path d="M2 12h20"/>'),
}


def _dpr() -> float:
    app = QGuiApplication.instance()
    screen = app.primaryScreen() if app else None
    return max(2.0, float(ceil(screen.devicePixelRatio()))) if screen else 2.0


@lru_cache(maxsize=256)
def _icon_pixmap(name: str, color: str, size: int, stroke: float, dpr: float) -> QPixmap:
    body = _ICONS[name].replace("{c}", color)
    markup = ('<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24" fill="none" '
              f'stroke="{color}" stroke-width="{stroke}" stroke-linecap="round" stroke-linejoin="round">{body}</svg>')
    image = QPixmap(round(size * dpr), round(size * dpr))
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    QSvgRenderer(QByteArray(markup.encode("utf-8"))).render(painter, QRectF(0, 0, size * dpr, size * dpr))
    painter.end()
    image.setDevicePixelRatio(dpr)
    return image


def reel_icon(name: str, color: str = "#1A1A17", size: int = 18, stroke: float = 2.0) -> QPixmap:
    """A Lucide icon drawn at (at least) 2x so it stays crisp on HiDPI screens."""
    return _icon_pixmap(name, color, size, stroke, _dpr())


# ---------------------------------------------------------------- record helpers
def platform_key(video: Video) -> str:
    """Source platform of a video: its URL host first, then the stored platform text ("" = unknown)."""
    key = video_media.platform_for_url(video.url)
    if key:
        return key
    text = (video.platform or "").strip().lower()
    return next((name for name in PLATFORMS if name in text), "")


def creator_index() -> dict[str, object]:
    """normalized handle -> creator (saved creators win over the built-in demo creators)."""
    index: dict[str, object] = {}
    for pool in (VIDEO_CREATORS, SAVED_VIDEO_CREATORS):
        for name, creator in pool.items():
            key = normalize_username(name or getattr(creator, "username", ""))
            if key:
                index[key] = creator
    return index


def linked_creator(handle: str, index: dict | None = None):
    """Creator record of a video handle (case-insensitive, "@" optional); None when no creator matches."""
    key = normalize_username(handle or "")
    if not key:
        return None
    return (creator_index() if index is None else index).get(key)


def initials(name: str) -> str:
    words = [word for word in name.replace("@", " ").replace(".", " ").replace("_", " ").replace("-", " ").split()
             if word]
    if len(words) >= 2:
        return (words[0][0] + words[1][0]).upper()
    return (words[0][:2] if words else "?").upper()


def overlay_meta(video: Video) -> str:
    """Line 3: "Niche · Reel Type" from the record; a missing part is left out (no dangling separator)."""
    reel_type = ", ".join(value for value in video.audio_types if value)
    return " · ".join(part for part in ((video.niche or "").strip(), reel_type.strip()) if part)


def status_text(kind: str, status: str, compact: bool = False) -> str:
    if status == "Pending" and not compact:
        return f"{kind} pending"
    return status


class CreatorInfo:
    """What a card shows for its creator (from the linked creator record, else the stored handle)."""

    __slots__ = ("handle", "name", "photo_path", "linked", "palette")

    def __init__(self, video: Video, index: dict | None = None):
        creator = linked_creator(video.username, index)
        stored = display_username(video.username or "")
        if stored.lower() == "@unknown":
            stored = ""
        self.linked = creator is not None
        self.handle = display_username(getattr(creator, "username", "") or stored) if creator is not None else stored
        self.name = ((getattr(creator, "display_name", "") or "").strip() if creator is not None else "") or \
            self.handle.lstrip("@")
        self.photo_path = (video.photo_path or getattr(creator, "photo_path", "") or "") if creator is not None \
            else (video.photo_path or "")
        self.palette = int(getattr(creator, "avatar", 0) or 0) if creator is not None else 0


# ---------------------------------------------------------------- portrait thumbnails
def portrait_cache_path(key: str) -> Path:
    return video_media.thumbs_dir() / f"{key}_9x16.jpg"


def save_portrait(key: str, image: QImage) -> QImage:
    image = vt.cover_image(image, PORTRAIT_SIZE)
    if not image.isNull():
        path = portrait_cache_path(key)
        temp = path.with_suffix(".tmp.jpg")
        if image.save(str(temp), "JPG", 88):
            temp.replace(path)
    return image


class _PortraitRemoteJob(vt._RemoteThumbJob):
    def run(self):
        try:
            source = self.thumbnail_url
            if not source:
                info = self.resolver(self.url)
                source = info.thumbnail_url
                if not source:
                    self.signals.done.emit(self.key, QImage(), info.error or "no thumbnail")
                    return
            image = QImage.fromData(self.fetcher(source))
            if image.isNull():
                self.signals.done.emit(self.key, QImage(), "unreadable image")
                return
            self.signals.done.emit(self.key, save_portrait(self.key, image), "")
        except Exception as error:  # noqa: BLE001 - a thumbnail must never break the grid
            self.signals.done.emit(self.key, QImage(), type(error).__name__)


class ReelThumbnailProvider(vt.VideoThumbnailProvider):
    """The v1.24.0 loader with a portrait (9:16) disk cache ``<key>_9x16.jpg``."""

    def request(self, url: str, local_path: str = "", thumbnail_url: str = "", thumbnail_path: str = "") -> str:
        local = video_media.local_video_path(url, local_path)
        key = video_media.thumb_cache_key(url, local)
        if not key:
            return ""
        if key in self.cache:
            QTimer.singleShot(0, lambda k=key: self.ready.emit(k, self.cache[k]))
            return key
        if key in self.pending or key in self.failed:
            return key
        self.pending.add(key)
        cached = portrait_cache_path(key)
        if cached.is_file():
            self.pool.start(vt._DiskJob(key, cached, self.signals))
            return key
        if thumbnail_path and Path(thumbnail_path).is_file():
            image = QImage(thumbnail_path)
            if not image.isNull():
                QTimer.singleShot(0, lambda k=key, i=image: self._done(k, save_portrait(k, i), ""))
                return key
        remote_ok = bool(url) and not video_media.is_demo_url(url) and video_media.remote_media_enabled()
        if local:
            if remote_ok:
                self._remote[key] = (url, thumbnail_url)
            self.grabber.grab(key, local)
            return key
        if not remote_ok:
            QTimer.singleShot(0, lambda k=key: self._done(k, QImage(), "no real video source"))
            return key
        self._start_remote(key, url, thumbnail_url)
        return key

    def _start_remote(self, key: str, url: str, thumbnail_url: str) -> None:
        self.pool.start(_PortraitRemoteJob(key, url, thumbnail_url, self.signals, self.resolver, self.fetcher))

    def _grabbed(self, key: str, image: QImage) -> None:
        if not image.isNull():
            self._remote.pop(key, None)
            self._done(key, save_portrait(key, image), "")
            return
        remote = self._remote.pop(key, None)
        if remote:
            self._start_remote(key, *remote)
        else:
            self._done(key, QImage(), "no frame")


_reel_provider: ReelThumbnailProvider | None = None


def reel_thumbnail_provider() -> ReelThumbnailProvider:
    global _reel_provider
    if _reel_provider is None:
        _reel_provider = ReelThumbnailProvider()
    return _reel_provider


@lru_cache(maxsize=16)
def placeholder_pixmap(index: int) -> QPixmap:
    """Artwork placeholder (demo rows / no media yet) in portrait proportions."""
    return video_thumbnail(index, 180, 320)


# ---------------------------------------------------------------- painting helpers
def corner_path(rect: QRectF, top_left: float, top_right: float, bottom_right: float, bottom_left: float) -> QPainterPath:
    x, y, w, h = rect.x(), rect.y(), rect.width(), rect.height()
    path = QPainterPath()
    path.moveTo(x + top_left, y)
    path.lineTo(x + w - top_right, y)
    if top_right:
        path.arcTo(QRectF(x + w - 2 * top_right, y, 2 * top_right, 2 * top_right), 90, -90)
    path.lineTo(x + w, y + h - bottom_right)
    if bottom_right:
        path.arcTo(QRectF(x + w - 2 * bottom_right, y + h - 2 * bottom_right, 2 * bottom_right, 2 * bottom_right), 0, -90)
    path.lineTo(x + bottom_left, y + h)
    if bottom_left:
        path.arcTo(QRectF(x, y + h - 2 * bottom_left, 2 * bottom_left, 2 * bottom_left), 270, -90)
    path.lineTo(x, y + top_left)
    if top_left:
        path.arcTo(QRectF(x, y, 2 * top_left, 2 * top_left), 180, -90)
    path.closeSubpath()
    return path


def cover_source(source: QSize, target: QSize) -> QRectF:
    """Source rectangle that fills ``target`` (centre crop, aspect kept)."""
    sw, sh = source.width(), source.height()
    tw, th = target.width(), target.height()
    if not sw or not sh or not tw or not th:
        return QRectF(0, 0, sw, sh)
    scale = max(tw / sw, th / sh)
    w, h = tw / scale, th / scale
    return QRectF((sw - w) / 2, (sh - h) / 2, w, h)


_photo_cache: dict[tuple[str, int], QPixmap] = {}


def circle_photo(path: str, pixels: int) -> QPixmap:
    """Creator photo cover-cropped to a square of ``pixels`` (device px); null pixmap when missing / broken."""
    key = (path, pixels)
    if key not in _photo_cache:
        image = QImage(path) if path and Path(path).is_file() else QImage()
        if image.isNull():
            _photo_cache[key] = QPixmap()
        else:
            crop = cover_source(image.size(), QSize(1, 1))
            square = image.copy(crop.toRect())
            _photo_cache[key] = QPixmap.fromImage(square.scaled(
                pixels, pixels, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation))
    return _photo_cache[key]


INITIALS_COLORS = ("#6E7F3A", "#3486A0", "#8657A5", "#A47635", "#B5544E", "#517D8D")


# ---------------------------------------------------------------- card parts
class CreatorDot(QWidget):
    """20 x 20 circular creator photo, 1.5 px solid white border, cover-cropped and drawn at the screen's pixel
    ratio; missing / broken photo -> initials circle of the same size and border."""

    SIZE = DP_SIZE
    BORDER = DP_BORDER

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setFixedSize(self.SIZE, self.SIZE)
        self.photo_path = ""
        self.name = ""
        self.palette_index = 0
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)

    def set_creator(self, photo_path: str, name: str, palette: int = 0) -> None:
        if (photo_path, name, palette) != (self.photo_path, self.name, self.palette_index):
            self.photo_path, self.name, self.palette_index = photo_path or "", name or "", palette
            self.update()

    def photo(self) -> QPixmap:
        dpr = max(1.0, self.devicePixelRatioF())
        return circle_photo(self.photo_path, ceil(self.SIZE * dpr))

    @property
    def shows_initials(self) -> bool:
        return self.photo().isNull()

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        half = self.BORDER / 2
        outer = QRectF(half, half, self.SIZE - self.BORDER, self.SIZE - self.BORDER)
        photo = self.photo()
        path = QPainterPath()
        path.addEllipse(outer)
        if not photo.isNull():
            painter.setClipPath(path)
            painter.drawPixmap(QRectF(0, 0, self.SIZE, self.SIZE), photo, QRectF(photo.rect()))
            painter.setClipping(False)
        else:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(INITIALS_COLORS[self.palette_index % len(INITIALS_COLORS)]))
            painter.drawEllipse(outer)
            font = QFont(self.font())
            font.setPixelSize(8)
            font.setBold(True)
            painter.setFont(font)
            painter.setPen(QColor("#FFFFFF"))
            painter.drawText(QRectF(0, 0, self.SIZE, self.SIZE), Qt.AlignmentFlag.AlignCenter, initials(self.name))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(QColor("#FFFFFF"), self.BORDER))
        painter.drawEllipse(outer)
        painter.end()


class PlatformTab(QWidget):
    """Top-left 28 x 28 flush tab: radii 12 / 0 / 10 / 0, rgba(0,0,0,0.55), centred 14 px brand logo."""

    RADII = TAB_RADII
    BACKGROUND = TAB_BACKGROUND
    LOGO = TAB_LOGO

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setFixedSize(TAB_SIZE, TAB_SIZE)
        self.platform = ""
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)

    def set_platform(self, platform: str) -> None:
        if platform != self.platform:
            self.platform = platform
            self.setToolTip(platform.title() if platform else "Unknown platform")
            self.update()

    def shape(self) -> QPainterPath:
        return corner_path(QRectF(0, 0, TAB_SIZE, TAB_SIZE), *self.RADII)

    def logo(self) -> QPixmap:
        if self.platform and has_brand(self.platform):
            return brand_pixmap(self.platform, self.LOGO)
        return reel_icon("globe", "#FFFFFF", self.LOGO, 2.0)

    def logo_rect(self) -> QRectF:
        offset = (TAB_SIZE - self.LOGO) / 2
        return QRectF(offset, offset, self.LOGO, self.LOGO)

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        painter.fillPath(self.shape(), self.BACKGROUND)
        painter.fillPath(self.shape(), QColor(255, 255, 255, 14))   # faint frost
        logo = self.logo()
        painter.drawPixmap(self.logo_rect(), logo, QRectF(logo.rect()))
        painter.end()


class _OverlayLabel(QLabel):
    def __init__(self, size: int, weight: int, parent: QWidget | None = None):
        super().__init__(parent)
        self.setStyleSheet(f"background: transparent; color: #FFFFFF; font-size: {size}px; font-weight: {weight};")
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        ui_scale.set_no_scale(self, "all")   # v1.32.0: geometry is laid out here in fixed px (mockup sizes)


class _HandleLabel(QLabel):
    """@handle, elided with "…" to the room it has; full handle as tooltip."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.full_text = ""
        self.setStyleSheet("background: transparent; color: #FFFFFF; font-size: 14px; font-weight: 700;")
        ui_scale.set_no_scale(self, "all")
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.setMinimumWidth(0)

    def set_handle(self, text: str) -> None:
        self.full_text = text
        self.setToolTip(text)
        self._elide()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._elide()

    def _elide(self) -> None:
        super().setText(self.fontMetrics().elidedText(self.full_text, Qt.TextElideMode.ElideRight, max(0, self.width())))

    def is_elided(self) -> bool:
        return self.text() != self.full_text


class ReelOverlay(QWidget):
    """Bottom overlay rows: (1) Views + Likes with icons, (2) creator photo + @handle, (3) "Niche · Reel Type"."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.views_icon = QLabel(self)
        self.views_icon.setPixmap(reel_icon("play", "#FFFFFF", 16, 2.0))
        self.views_label = _OverlayLabel(16, 700, self)
        self.likes_icon = QLabel(self)
        self.likes_icon.setPixmap(reel_icon("heart", "#FFFFFF", 16, 2.2))
        self.likes_label = _OverlayLabel(16, 700, self)
        self.dot = CreatorDot(self)
        self.handle = _HandleLabel(self)
        self.meta = _OverlayLabel(13, 500, self)
        self.meta_text = ""
        for widget in (self.views_icon, self.likes_icon):
            widget.setFixedSize(16, 16)
            widget.setStyleSheet("background: transparent;")
            widget.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.creator_visible = True
        self.meta_visible = True

    def set_video(self, video: Video, info: CreatorInfo) -> None:
        self.views_label.setText(video.views or "0")
        self.likes_label.setText(video.likes or "0")
        self.views_label.setToolTip(f"{video.views} views")
        self.likes_label.setToolTip(f"{video.likes} likes")
        self.creator_visible = bool(info.handle)
        self.dot.setVisible(self.creator_visible and info.linked)
        self.handle.setVisible(self.creator_visible)
        self.handle.set_handle(info.handle)
        self.dot.set_creator(info.photo_path, info.name, info.palette)
        self.meta_text = overlay_meta(video)
        self.meta_visible = bool(self.meta_text)
        self.meta.setVisible(self.meta_visible)
        self.relayout()

    def row_count(self) -> int:
        return 1 + int(self.creator_visible) + int(self.meta_visible)

    def preferred_height(self) -> int:
        return 22 + (26 if self.creator_visible else 0) + (20 if self.meta_visible else 0)

    def relayout(self) -> None:
        width = self.width()
        y = 0
        x = 0
        for icon_label, text_label in ((self.views_icon, self.views_label), (self.likes_icon, self.likes_label)):
            text_label.adjustSize()
            icon_label.move(x, y + 3)
            text_label.setGeometry(x + 21, y, text_label.sizeHint().width(), 22)
            x += 21 + text_label.sizeHint().width() + 14
        y += 26
        if self.creator_visible:
            handle_x = 0
            if self.dot.isVisibleTo(self):
                self.dot.move(0, y + 1)
                handle_x = DP_SIZE + DP_GAP
            self.handle.setGeometry(handle_x, y, max(0, width - handle_x), 22)
            y += 26
        if self.meta_visible:
            self.meta.setText(self.meta.fontMetrics().elidedText(self.meta_text, Qt.TextElideMode.ElideRight, width))
            self.meta.setToolTip(self.meta_text)
            self.meta.setGeometry(0, y, width, 18)

    def rows(self) -> list[QWidget]:
        """Visible row widgets top to bottom (tests: order of the overlay lines)."""
        rows = [self.views_label]
        if self.creator_visible:
            rows.append(self.handle)
        if self.meta_visible:
            rows.append(self.meta)
        return rows

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.relayout()


class ReelThumbnail(QWidget):
    """The 9:16 picture: real thumbnail (or placeholder), Play circle, gradient + overlay, platform tab, Reels icon.

    Click on the Play circle -> ``playClicked``; anywhere else -> ``clicked`` (open Video Details)."""

    clicked = Signal()
    playClicked = Signal()

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setMouseTracking(True)
        self.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.image: QImage | None = None
        self.placeholder = QPixmap()
        self._scaled: tuple[tuple[int, int, int], QPixmap] | None = None
        self._hover = False
        self._pressed = False
        self.platform_tab = PlatformTab(self)
        self.platform_tab.move(0, 0)
        self.reels_icon = QLabel(self)
        self.reels_icon.setFixedSize(REELS_ICON, REELS_ICON)
        self.reels_icon.setPixmap(reel_icon("reels", "#FFFFFF", REELS_ICON, 1.8))
        self.reels_icon.setStyleSheet("background: transparent;")
        self.reels_icon.setToolTip("Reel")
        self.overlay = ReelOverlay(self)

    @property
    def has_real_thumbnail(self) -> bool:
        return self.image is not None and not self.image.isNull()

    def set_image(self, image: QImage | None) -> None:
        self.image = image if image is not None and not image.isNull() else None
        self._scaled = None
        self.update()

    def set_placeholder(self, pixmap: QPixmap) -> None:
        self.placeholder = pixmap
        self._scaled = None
        self.update()

    def play_diameter(self) -> float:
        return max(40.0, min(64.0, self.width() * 0.17))

    def play_rect(self) -> QRectF:
        size = self.play_diameter()
        return QRectF((self.width() - size) / 2, (self.height() - size) / 2, size, size)

    def _on_play(self, position) -> bool:
        return self.play_rect().adjusted(-4, -4, 4, 4).contains(QPointF(position))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._scaled = None
        self.reels_icon.move(self.width() - REELS_ICON - 12, 10)
        side = 14
        height = self.overlay.preferred_height()
        self.overlay.setGeometry(side, self.height() - height - 12, max(0, self.width() - 2 * side), height)

    def relayout_overlay(self) -> None:
        side = 14
        height = self.overlay.preferred_height()
        self.overlay.setGeometry(side, self.height() - height - 12, max(0, self.width() - 2 * side), height)
        self.overlay.relayout()

    def mouseMoveEvent(self, event):
        hover = self._on_play(event.position())
        if hover != self._hover:
            self._hover = hover
            self.update()
        super().mouseMoveEvent(event)

    def leaveEvent(self, event):
        self._hover = False
        self.update()
        super().leaveEvent(event)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self._pressed = True
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self._pressed:
            self._pressed = False
            if self.rect().contains(event.position().toPoint()):
                (self.playClicked if self._on_play(event.position()) else self.clicked).emit()
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def _picture(self) -> QPixmap:
        dpr = max(1.0, self.devicePixelRatioF())
        size = (self.width(), self.height(), round(dpr * 100))
        if self._scaled is not None and self._scaled[0] == size:
            return self._scaled[1]
        target = QSize(max(1, round(self.width() * dpr)), max(1, round(self.height() * dpr)))
        if self.has_real_thumbnail:
            source = self.image
            crop = cover_source(source.size(), target)
            picture = QPixmap.fromImage(source.copy(crop.toRect()).scaled(
                target, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation))
        elif not self.placeholder.isNull():
            image = self.placeholder.toImage()
            crop = cover_source(image.size(), target)
            picture = QPixmap.fromImage(image.copy(crop.toRect()).scaled(
                target, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation))
        else:
            picture = QPixmap(target)
            picture.fill(QColor("#2B2B27"))
        picture.setDevicePixelRatio(dpr)
        self._scaled = (size, picture)
        return picture

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        rect = QRectF(self.rect())
        clip = QPainterPath()
        clip.addRoundedRect(rect, CARD_RADIUS, CARD_RADIUS)
        painter.setClipPath(clip)
        painter.drawPixmap(QPointF(0, 0), self._picture())
        gradient = QLinearGradient(0, rect.height() * 0.5, 0, rect.height())
        gradient.setColorAt(0, QColor(0, 0, 0, 0))
        gradient.setColorAt(0.55, QColor(0, 0, 0, 110))
        gradient.setColorAt(1, QColor(0, 0, 0, 190))
        painter.fillRect(QRectF(0, rect.height() * 0.5, rect.width(), rect.height() * 0.5), gradient)
        top = QLinearGradient(0, 0, 0, 56)
        top.setColorAt(0, QColor(0, 0, 0, 70))
        top.setColorAt(1, QColor(0, 0, 0, 0))
        painter.fillRect(QRectF(0, 0, rect.width(), 56), top)
        painter.setClipping(False)
        play = self.play_rect()
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(20, 20, 20, 175 if self._hover else 130))
        painter.drawEllipse(play)
        center = play.center()
        size = play.width() * 0.2
        triangle = QPolygonF([
            QPointF(center.x() - size * 0.62, center.y() - size),
            QPointF(center.x() - size * 0.62, center.y() + size),
            QPointF(center.x() + size * 1.05, center.y()),
        ])
        painter.setBrush(QColor(LIME) if self._hover else QColor(255, 255, 255))
        painter.drawPolygon(triangle)
        painter.end()


class StatusPill(QLabel):
    def __init__(self, kind: str, parent: QWidget | None = None):
        super().__init__(parent)
        self.kind = kind
        self.status = ""
        self.colors = ("", "")
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setFixedHeight(24)
        self.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
        self.setMinimumWidth(0)
        self.full_text = ""
        ui_scale.set_no_scale(self, "all")   # v1.32.0: card footer is laid out in fixed px

    PADDING = 8

    def full_width(self, text: str | None = None) -> int:
        """Width the pill needs to show ``text`` (default: its current full text) without eliding."""
        return self.fontMetrics().horizontalAdvance(self.full_text if text is None else text) + 2 * self.PADDING + 2

    def sizeHint(self):
        hint = super().sizeHint()
        return QSize(self.full_width(), hint.height())

    def minimumSizeHint(self):
        hint = super().minimumSizeHint()
        return QSize(min(hint.width(), 2 * self.PADDING + 12), hint.height())

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._elide()

    def _elide(self) -> None:
        room = max(0, self.contentsRect().width())   # QSS padding is already outside contentsRect
        super().setText(self.fontMetrics().elidedText(self.full_text, Qt.TextElideMode.ElideRight, room))

    def set_status(self, status: str, compact: bool = False) -> None:
        colors = STATUS_COLORS.get(status, ("#F1F1EC", "#55554E"))
        if colors != self.colors:
            self.colors = colors
            self.setStyleSheet(f"background: {colors[0]}; color: {colors[1]}; border-radius: 7px; "
                               "padding: 0 8px; font-size: 11px; font-weight: 500;")
        self.status = status
        self.full_text = status_text(self.kind, status, compact)
        self._elide()
        self.updateGeometry()
        self.setToolTip(f"{self.kind} status: {status}")


class ReelCard(QFrame):
    """One video card: 9:16 thumbnail + white footer (status pills, Play, Download, Favorite, 3-dots)."""

    playRequested = Signal(int)
    openRequested = Signal(int)
    downloadRequested = Signal(int)
    favoriteRequested = Signal(int)
    menuRequested = Signal(int, QWidget)

    ACTIONS = ("play", "download", "favorite", "more")

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("ReelCard")
        self.setStyleSheet("QFrame#ReelCard { background: #FFFFFF; border: 1px solid #ECECE5; border-radius: 12px; }")
        self.video: Video | None = None
        self.key = ""
        self.media_requested = False
        self.thumb = ReelThumbnail(self)
        self.thumb.clicked.connect(lambda: self._emit(self.openRequested))
        self.thumb.playClicked.connect(lambda: self._emit(self.playRequested))
        self.footer = QWidget(self)
        self.footer.setObjectName("ReelCardFooter")
        self.footer.setStyleSheet("QWidget#ReelCardFooter { background: transparent; }")
        layout = QHBoxLayout(self.footer)
        layout.setContentsMargins(10, 0, 8, 0)
        layout.setSpacing(6)
        self.download_pill = StatusPill("Download")
        self.upload_pill = StatusPill("Upload")
        layout.addWidget(self.download_pill)
        layout.addWidget(self.upload_pill)
        layout.addStretch()
        self.buttons: dict[str, QToolButton] = {}
        tips = {"play": "Play video in Video Details", "download": "Download video",
                "favorite": "Add to Favorites", "more": "More video actions"}
        for name in self.ACTIONS:
            button = QToolButton()
            button.setObjectName("ReelAction")
            button.setFixedSize(28, 28)
            button.setIconSize(QSize(19, 19))
            button.setToolTip(tips[name])
            button.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
            button.setStyleSheet("QToolButton#ReelAction { background: transparent; border: none; border-radius: 7px; }"
                                 "QToolButton#ReelAction:hover { background: #F1F4E6; }")
            layout.addWidget(button)
            self.buttons[name] = button
        self.buttons["play"].setIcon(_qicon(reel_icon("play", "#1A1A17", 19, 1.9)))
        self.buttons["download"].setIcon(_qicon(reel_icon("download", "#1A1A17", 19, 1.9)))
        self.buttons["more"].setIcon(_qicon(reel_icon("more", "#1A1A17", 19, 2.0)))
        self.buttons["play"].clicked.connect(lambda: self._emit(self.playRequested))
        self.buttons["download"].clicked.connect(lambda: self._emit(self.downloadRequested))
        self.buttons["favorite"].clicked.connect(lambda: self._emit(self.favoriteRequested))
        self.buttons["more"].clicked.connect(self._more)
        self._compact = False

    def _emit(self, signal) -> None:
        if self.video is not None:
            signal.emit(self.video.identifier)

    def _more(self) -> None:
        if self.video is not None:
            self.menuRequested.emit(self.video.identifier, self.buttons["more"])

    def set_video(self, video: Video, info: CreatorInfo) -> None:
        if self.video is None or video.identifier != self.video.identifier or video.url != self.video.url or \
                video.local_path != self.video.local_path or video.thumbnail_path != self.video.thumbnail_path:
            self.key = ""
            self.media_requested = False
            self.thumb.set_image(None)
            self.thumb.set_placeholder(placeholder_pixmap(video.thumbnail % 6))
        self.video = video
        self.thumb.platform_tab.set_platform(platform_key(video))
        self.thumb.overlay.set_video(video, info)
        self.thumb.relayout_overlay()
        self.thumb.setToolTip(video.caption)
        self._update_footer()

    def _update_footer(self) -> None:
        if self.video is None:
            return
        if self.width() > 1:   # statuses change with the record: re-measure at the current card width
            self._compact = self.width() < COMPACT_FOOTER_WIDTH or not self._full_pills_fit(self.width())
        self.download_pill.set_status(self.video.download_status, self._compact)
        self.upload_pill.set_status(self.video.upload_status, self._compact)
        favorite = self.video.favorite
        self.buttons["favorite"].setIcon(_qicon(
            reel_icon("star-filled", "#F5B301", 19, 1.9) if favorite else reel_icon("star", "#1A1A17", 19, 1.9)))
        self.buttons["favorite"].setToolTip("Remove from Favorites" if favorite else "Add to Favorites")
        self.buttons["favorite"].setProperty("favorite", favorite)

    def set_card_width(self, width: int) -> None:
        thumb_height = round(width * RATIO)
        self.setFixedSize(width, thumb_height + FOOTER_HEIGHT)
        compact = width < COMPACT_FOOTER_WIDTH or not self._full_pills_fit(width)
        if compact != self._compact:
            self._compact = compact
            self._update_footer()

    def _full_pills_fit(self, width: int) -> bool:
        """True when "Download pending" / "Upload pending" style texts fit beside the four action buttons."""
        if self.video is None:
            return True
        layout = self.footer.layout()
        margins = layout.contentsMargins()
        buttons = sum(button.width() for button in self.buttons.values())
        room = width - margins.left() - margins.right() - buttons - layout.spacing() * (len(self.buttons) + 1)
        need = sum(pill.full_width(status_text(pill.kind, status))
                   for pill, status in ((self.download_pill, self.video.download_status),
                                        (self.upload_pill, self.video.upload_status)))
        return need <= room

    def thumbnail_height(self) -> int:
        return round(self.width() * RATIO)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        height = self.thumbnail_height()
        self.thumb.setGeometry(0, 0, self.width(), height)
        self.footer.setGeometry(0, height, self.width(), self.height() - height)

    def ensure_media(self, provider: ReelThumbnailProvider) -> str:
        """Ask for the real thumbnail once (lazy: called when the card is near the viewport)."""
        if self.video is None or self.media_requested:
            return self.key
        self.media_requested = True
        video = self.video
        self.key = provider.request(video.url, video.local_path, video.thumbnail_url, video.thumbnail_path)
        if self.key and provider.image(self.key) is not None:
            self.thumb.set_image(provider.image(self.key))
        return self.key


def _qicon(pixmap: QPixmap):
    from PySide6.QtGui import QIcon

    return QIcon(pixmap)


class ReelsGridView(QScrollArea):
    """Responsive grid of pooled ``ReelCard``s (4 columns on desktop, fewer when narrow or the Details panel is
    open; thumbnails always 9:16)."""

    playRequested = Signal(int)
    openRequested = Signal(int)
    downloadRequested = Signal(int)
    favoriteRequested = Signal(int)
    menuRequested = Signal(int, QWidget)

    def __init__(self, parent: QWidget | None = None, provider: ReelThumbnailProvider | None = None):
        super().__init__(parent)
        self.setObjectName("ReelsGridScroll")
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.setStyleSheet("QScrollArea#ReelsGridScroll { background: transparent; border: none; }"
                           "QWidget#ReelsGridCanvas { background: #FFFFFF; border-radius: 12px; }")
        self.canvas = QWidget()
        self.canvas.setObjectName("ReelsGridCanvas")
        self.canvas.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setWidget(self.canvas)
        self.empty_label = QLabel("No videos match the current search and filters.", self.canvas)
        self.empty_label.setStyleSheet("background: transparent; color: #77776F; font-size: 13px;")
        self.empty_label.hide()
        self.cards: list[ReelCard] = []
        self.videos: list[Video] = []
        self.max_columns = MAX_COLUMNS
        self.columns = 0
        self.card_width = 0
        self.provider = provider or reel_thumbnail_provider()
        self.provider.ready.connect(self._thumbnail_ready)
        self.verticalScrollBar().valueChanged.connect(lambda *_: self._schedule_load())
        self._load_timer = QTimer(self)
        self._load_timer.setSingleShot(True)
        self._load_timer.setInterval(0)
        self._load_timer.timeout.connect(self.load_visible)

    # ------------------------------------------------------------------ data
    def set_videos(self, videos: list[Video]) -> None:
        self.videos = list(videos)
        index = creator_index()
        while len(self.cards) < len(self.videos):
            card = ReelCard(self.canvas)
            card.playRequested.connect(self.playRequested)
            card.openRequested.connect(self.openRequested)
            card.downloadRequested.connect(self.downloadRequested)
            card.favoriteRequested.connect(self.favoriteRequested)
            card.menuRequested.connect(self.menuRequested)
            self.cards.append(card)
        for card, video in zip(self.cards, self.videos):
            card.set_video(video, CreatorInfo(video, index))
            card.show()
        for card in self.cards[len(self.videos):]:
            card.hide()
            card.video = None
        self.empty_label.setVisible(not self.videos)
        self.relayout()

    def visible_cards(self) -> list[ReelCard]:
        return self.cards[:len(self.videos)]

    def card_for(self, identifier: int) -> ReelCard | None:
        return next((card for card in self.visible_cards() if card.video and card.video.identifier == identifier), None)

    # ------------------------------------------------------------------ layout
    def set_max_columns(self, columns: int) -> None:
        columns = max(1, columns)
        if columns != self.max_columns:
            self.max_columns = columns
            self.relayout()

    def column_count(self, width: int | None = None) -> int:
        available = (self.viewport().width() if width is None else width) - 2 * GRID_MARGIN
        # v1.32.0: minimum card width follows the shared v1.30.0 ui_scale factor (design px -> real px)
        return ui_scale.grid_columns(available, ui_scale.px(MIN_CARD_WIDTH), GRID_GAP, max_columns=self.max_columns)

    def relayout(self) -> None:
        width = self.viewport().width()
        columns = self.column_count(width)
        available = max(1, width - 2 * GRID_MARGIN)
        card_width = max(120, (available - GRID_GAP * (columns - 1)) // columns)
        self.columns, self.card_width = columns, card_width
        card_height = round(card_width * RATIO) + FOOTER_HEIGHT
        cards = self.visible_cards()
        for position, card in enumerate(cards):
            row, column = divmod(position, columns)
            card.set_card_width(card_width)
            card.move(GRID_MARGIN + column * (card_width + GRID_GAP), GRID_MARGIN + row * (card_height + GRID_GAP))
        rows = ceil(len(cards) / columns) if cards else 0
        height = GRID_MARGIN * 2 + rows * card_height + max(0, rows - 1) * GRID_GAP
        if not cards:
            self.empty_label.adjustSize()
            self.empty_label.move(max(GRID_MARGIN, (width - self.empty_label.width()) // 2), 40)
            height = 120
        self.canvas.setMinimumHeight(height)
        self.canvas.setMaximumHeight(height)
        self._schedule_load()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.relayout()

    def showEvent(self, event):
        super().showEvent(event)
        self._schedule_load()

    # ------------------------------------------------------------------ lazy media
    def _schedule_load(self) -> None:
        self._load_timer.start()

    def load_visible(self) -> None:
        """Request thumbnails of cards within one viewport above / below what is on screen."""
        top = self.verticalScrollBar().value()
        height = max(1, self.viewport().height())
        zone = QRect(0, top - height, max(1, self.canvas.width()), height * 3)
        for card in self.visible_cards():
            if card.geometry().intersects(zone):
                card.ensure_media(self.provider)

    def requested_count(self) -> int:
        return sum(card.media_requested for card in self.visible_cards())

    def _thumbnail_ready(self, key: str, image: QImage) -> None:
        if not key or image.isNull():
            return
        for card in self.visible_cards():
            if card.key == key:
                card.thumb.set_image(image)

    # ------------------------------------------------------------------ scroll state
    def scroll_value(self) -> int:
        return self.verticalScrollBar().value()

    def set_scroll_value(self, value: int) -> None:
        self.verticalScrollBar().setValue(min(value, self.verticalScrollBar().maximum()))


class ViewModeSwitch(QFrame):
    """Rounded two-button segmented toggle: Grid (4 squares) | List. Active = lime, inactive = white."""

    modeChanged = Signal(str)
    ACTIVE = LIME
    INACTIVE = "#FFFFFF"

    def __init__(self, mode: str = "grid", parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("VideoViewSwitch")
        self.setFixedSize(84, 40)
        self.setStyleSheet(
            "QFrame#VideoViewSwitch { background: #FFFFFF; border: 1px solid #E3E3DC; border-radius: 10px; }"
            f"QToolButton#VideoViewToggle {{ background: {self.INACTIVE}; border: none; border-radius: 8px; }}"
            "QToolButton#VideoViewToggle:hover { background: #F4F7EA; }"
            f"QToolButton#VideoViewToggle:checked {{ background: {self.ACTIVE}; }}")
        layout = QHBoxLayout(self)
        layout.setContentsMargins(3, 3, 3, 3)
        layout.setSpacing(2)
        self.grid_button = self._button("Grid view")
        self.list_button = self._button("List view")
        layout.addWidget(self.grid_button)
        layout.addWidget(self.list_button)
        self.grid_button.clicked.connect(lambda: self.set_mode("grid", emit=True))
        self.list_button.clicked.connect(lambda: self.set_mode("list", emit=True))
        self.mode = ""
        self.set_mode(mode)

    def _button(self, tooltip: str) -> QToolButton:
        button = QToolButton()
        button.setObjectName("VideoViewToggle")
        button.setCheckable(True)
        button.setFixedSize(38, 32)
        button.setIconSize(QSize(18, 18))
        button.setToolTip(tooltip)
        button.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        return button

    def set_mode(self, mode: str, emit: bool = False) -> None:
        mode = "list" if mode == "list" else "grid"
        changed = mode != self.mode
        self.mode = mode
        self.grid_button.setChecked(mode == "grid")
        self.list_button.setChecked(mode == "list")
        self.grid_button.setIcon(_qicon(reel_icon("grid-filled" if mode == "grid" else "grid", "#111111", 18, 1.9)))
        self.list_button.setIcon(_qicon(reel_icon("list", "#111111", 18, 2.0)))
        if emit and changed:
            self.modeChanged.emit(mode)
