"""Video Manager Reels Grid (v1.32.0): portrait 9:16 video cards in a responsive grid, the default Video Manager view.

Shares the page's data, search, filters, status counts and pagination with the table (List View): the page hands
it the current page's ``Video`` rows. Cards are pooled and re-bound across pages; thumbnails load lazily (only cards
near the viewport ask for one) through ``ReelThumbnailProvider`` - the v1.24.0 async loader (memory -> disk cache ->
local frame -> platform thumbnail) with its own portrait (9:16) cache, so Reels are not cut from the table's
landscape crop. Creator photos load on first paint and are cached per size (HiDPI-crisp).

Card anatomy (owner's mockup): 9:16 thumbnail with a centred translucent Play circle, a top-left 28 x 28 frosted tab
(radii 12 / 0 / 10 / 0) with the source platform's brand logo, a white Reels icon top-right and a bottom gradient
overlay (Views + Likes, 20 px creator photo + @handle, "Niche · Reel Type"); a white footer with the Download / Upload
status pills and Download, Favorite, 3-dots (v1.53.0: no footer Play) - wired by the page to the same handlers as the table.

v1.33.0 Grid inline playback: in Grid View a card click never opens the Video Details panel (that panel is List View
only). The video plays inside that same 9:16 card (``ReelInlinePlayer``: one shared QMediaPlayer + QVideoSink for the
whole grid); the Play circle and the dark text overlay hide and a compact translucent mini bar (Play/Pause, seek bar,
Mute/Unmute) sits at the card's bottom. Clicking another card stops the first one, which returns to its thumbnail.

Icons: Lucide (ISC licence, see app/resources/lucide/LICENSE) paths drawn in code.
"""

from functools import lru_cache
from math import ceil
from pathlib import Path

from PySide6.QtCore import (QByteArray, QEvent, QObject, QPoint, QPointF, QRect, QRectF, QSize, Qt, QThreadPool, QTimer,
                            QUrl, Signal)
from PySide6.QtGui import (
    QColor,
    QIcon,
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
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer, QVideoSink
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import (QApplication, QFrame, QHBoxLayout, QLabel, QMenu, QProgressBar, QPushButton, QScrollArea,
                               QSizePolicy, QSlider, QToolButton, QVBoxLayout, QWidget)

from app.data.video_data import SAVED_VIDEO_CREATORS, Video, demo_video_creators
from app.resources.artwork import video_thumbnail
from app.resources.brand_logos import brand_pixmap, has_brand
from app.services import video_media
from app.storage.creator_store import display_username, normalize_username
from app import ui_scale
from app.widgets import video_thumbs as vt
from app.widgets.import_state import PENDING_STATES, SpinnerClock, paint_spinner, state_label
from app.widgets.video_table import STATUS_COLORS
from app.resources.icons import icon as app_icon

LIME = "#D7FF59"
VOLUME_POPUP_SIZE = QSize(34, 112)      # v1.48.1 vertical volume slider above the mini bar's volume icon
VOLUME_POPUP_GAP = 4
VOLUME_HIDE_MS = 450
DEFAULT_VOLUME = 80
_session_volume = {"value": DEFAULT_VOLUME}   # v1.48.1: last volume, kept for this session (all cards / grids)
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
MINI_BAR_HEIGHT = 34                  # v1.33.0 inline playback: translucent bar at the card bottom
MINI_BAR_MARGIN = 8
BADGE_HEIGHT = 26                     # v1.36.0 clipboard import "Fetching..." / "Ready" / "Failed" badge
BADGE_MIN_WIDTH = 58
PENDING_FILL = "#EDEDE8"              # v1.36.0 placeholder picture while a clipboard import fetches
MUTED_PILL = ("#F1F1EC", "#8A8A80")   # v1.36.0 status pills of a fetching / failed card
ONLINE_PILL = ("#EFEFEA", "#3C3C36")  # v1.46.0 "Not in library" pill of an Online mix card
ACTION_MUTED = "#B9B9B1"              # v1.36.0 footer action icons of a fetching / failed card
SOURCE_BADGE_HEIGHT = 22              # v1.46.0 Online mix "Excel" / "Online" badge (QSS ReelSourceBadge)
SOURCE_LABELS = {"excel": "Excel", "online": "Online"}
NOT_IN_LIBRARY = "Not in library"     # v1.46.0 footer pill of an online card
# v1.48.0 card download state (owner mockup mock_6): ring around the Play circle, Queued chip, Downloaded badge, Retry
DL_STATES = ("downloading", "queued", "downloaded", "failed")
DL_ACTIVE = ("downloading", "queued")
RING_GAP = 7                          # px between the Play circle and the progress ring
RING_WIDTH = 5.0
RING_LIME = "#D4F94E"                 # light-theme lime (owner)
RING_TRACK = QColor(255, 255, 255, 70)
RING_QUEUED = QColor(255, 255, 255, 105)
RING_FAILED = "#E5484D"
DONE_BADGE = 30                       # lime check badge (downloaded)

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
    "music": '<path d="M9 18V5l12-2v13"/><circle cx="6" cy="18" r="3"/><circle cx="18" cy="16" r="3"/>',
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
    "rotate-cw": '<path d="M21 12a9 9 0 1 1-9-9c2.52 0 4.93 1 6.74 2.74L21 8"/><path d="M21 3v5h-5"/>',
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
    for pool in (demo_video_creators(), SAVED_VIDEO_CREATORS):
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
        self.skeleton = False        # v1.36.0: placeholder bars under Views / Likes while a clipboard import fetches
        self.loading = False         # v1.46.0: Online mix skeleton card (bars for Views / Likes as well)

    def set_video(self, video: Video, info: CreatorInfo) -> None:
        self.skeleton = getattr(video, "import_state", "") in PENDING_STATES
        # v1.46.0 Online mix skeleton card ("loading"): grey bars instead of the Views / Likes numbers too
        self.loading = getattr(video, "import_state", "") == "loading"
        for widget in (self.views_icon, self.views_label, self.likes_icon, self.likes_label):
            widget.setVisible(not self.loading)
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
        if self.skeleton:
            self.creator_visible = self.meta_visible = False
            self.dot.hide()
            self.handle.hide()
            self.meta.hide()
        self.relayout()
        self.update()

    def row_count(self) -> int:
        return 1 + int(self.creator_visible) + int(self.meta_visible)

    def preferred_height(self) -> int:
        if self.skeleton:
            return 22 + 26 + 20
        return 22 + (26 if self.creator_visible else 0) + (20 if self.meta_visible else 0)

    def paintEvent(self, _event):
        if not self.skeleton:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(255, 255, 255, 150))
        painter.drawEllipse(QRectF(0, 27, DP_SIZE, DP_SIZE))
        width = self.width()
        if self.loading:
            painter.drawRoundedRect(QRectF(0, 7, min(46, width * 0.2), 8), 4, 4)
            painter.drawRoundedRect(QRectF(min(60, width * 0.26), 7, min(46, width * 0.2), 8), 4, 4)
        painter.drawRoundedRect(QRectF(DP_SIZE + DP_GAP, 33, min(140, width * 0.5), 8), 4, 4)
        painter.drawRoundedRect(QRectF(0, 56, min(120, width * 0.4), 8), 4, 4)
        painter.end()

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
    dragStarted = Signal()         # v1.44.0: press + move on a downloaded card -> drag the file out
    ctrlClicked = Signal()         # v1.44.0: Ctrl+click -> select / unselect the card (bulk actions, multi-drag)
    ringClicked = Signal()         # v1.48.0: click on the ring of a queued / downloading card (-> Cancel menu)
    retryClicked = Signal()        # v1.48.0: click on the red ring / "Retry" of a failed download

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.drag_enabled = False
        # v1.48.0 download state painted on the picture (ring + percent / Retry) + chips (QSS in theme.qss)
        self.dl_state = ""
        self.dl_percent = 0
        self.dl_note = ""
        self._press_pos = None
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
        # v1.33.0 inline playback state (driven by ReelInlinePlayer)
        self.inline = False
        self.frame = QImage()
        self.status_text = ""
        self.mini_bar = ReelMiniBar(self)
        self.mini_bar.hide()
        # v1.36.0 clipboard import: "Fetching..." / "Ready" / "Failed" badge, lime spinner, failure reason + Retry
        self.import_state = ""
        self.import_error = ""
        self.spinner = SpinnerClock(self, self.update)
        self.state_badge = QLabel(self)
        self.state_badge.setObjectName("ReelImportBadge")
        self.state_badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.state_badge.setFixedHeight(BADGE_HEIGHT)
        ui_scale.set_no_scale(self.state_badge, "all")
        self.state_badge.hide()
        self.error_label = QLabel(self)
        self.error_label.setObjectName("ReelImportError")
        self.error_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.error_label.setWordWrap(True)
        ui_scale.set_no_scale(self.error_label, "all")
        self.error_label.hide()
        self.retry_button = QPushButton("  Retry", self)
        self.retry_button.setObjectName("ReelRetryButton")
        self.retry_button.setIcon(app_icon("refresh", "#171717", 15))
        self.retry_button.setFixedSize(96, 32)
        self.retry_button.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.retry_button.setToolTip("Fetch this video again")
        ui_scale.set_no_scale(self.retry_button, "all")
        self.retry_button.hide()
        # v1.46.0 Online mix: "Excel" (grey) / "Online" (lime + globe) badge right of the platform tab
        self.source = ""
        self.source_badge = QToolButton(self)
        self.source_badge.setObjectName("ReelSourceBadge")
        self.source_badge.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.source_badge.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.source_badge.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.source_badge.setFixedHeight(SOURCE_BADGE_HEIGHT)
        self.source_badge.setIconSize(QSize(12, 12))
        ui_scale.set_no_scale(self.source_badge, "all")
        self.source_badge.hide()
        self.queued_chip = QToolButton(self)
        self.queued_chip.setObjectName("ReelQueuedChip")
        self.queued_chip.setText("Queued")
        self.queued_chip.setIcon(app_icon("clock", "#FFFFFF", 16))
        self.queued_chip.setIconSize(QSize(16, 16))
        self.queued_chip.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.queued_chip.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.queued_chip.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.queued_chip.setFixedHeight(28)
        ui_scale.set_no_scale(self.queued_chip, "all")
        self.queued_chip.hide()
        self.done_badge = QLabel(self)
        self.done_badge.setObjectName("ReelDoneBadge")
        self.done_badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.done_badge.setFixedSize(DONE_BADGE, DONE_BADGE)
        self.done_badge.setPixmap(app_icon("check", "#171717", 18).pixmap(18, 18))
        self.done_badge.setToolTip("Downloaded")
        self.done_badge.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        ui_scale.set_no_scale(self.done_badge, "all")
        self.done_badge.hide()
        self.downloaded_chip = QLabel("Downloaded", self)
        self.downloaded_chip.setObjectName("ReelDownloadedChip")
        self.downloaded_chip.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.downloaded_chip.setFixedHeight(24)
        self.downloaded_chip.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        ui_scale.set_no_scale(self.downloaded_chip, "all")
        self.downloaded_chip.hide()

    # ------------------------------------------------------------------ v1.48.0 download state on the card
    def set_download_state(self, state: str, percent: int = 0, note: str = "") -> None:
        """'' | 'downloading' (lime ring + %) | 'queued' (dim ring + chip) | 'downloaded' (check + chip) | 'failed'."""
        state = state if state in DL_STATES else ""
        percent = max(0, min(100, int(percent or 0)))
        note = str(note or "")
        if (state, percent, note) == (self.dl_state, self.dl_percent, self.dl_note):
            return
        changed = state != self.dl_state
        self.dl_state, self.dl_percent, self.dl_note = state, percent, note
        if changed:
            self.queued_chip.setVisible(state == "queued")
            self.done_badge.setVisible(state == "downloaded")
            self.downloaded_chip.setVisible(state == "downloaded")
            self._place_download_widgets()
        self.update()

    def _place_download_widgets(self) -> None:
        self.queued_chip.adjustSize()
        self.queued_chip.move(12, TAB_SIZE + 10)
        top = 10 + REELS_ICON + 8
        self.done_badge.move(self.width() - DONE_BADGE - 10, top)
        self.downloaded_chip.adjustSize()
        self.downloaded_chip.setFixedWidth(self.downloaded_chip.sizeHint().width())
        overlay_top = self.overlay.y() if self.overlay.height() else self.height() - 80
        self.downloaded_chip.move(16, max(0, overlay_top - self.downloaded_chip.height() - 6))
        for widget in (self.queued_chip, self.done_badge, self.downloaded_chip):
            widget.raise_()

    def ring_rect(self) -> QRectF:
        return self.play_rect().adjusted(-RING_GAP, -RING_GAP, RING_GAP, RING_GAP)

    def _on_ring(self, position) -> bool:
        """The ring (+ the "Retry" / percent text under it) of a card with a download state."""
        if self.dl_state not in ("downloading", "queued", "failed"):
            return False
        area = self.ring_rect().adjusted(-6, -6, 6, 6)
        area.setBottom(area.bottom() + 34)
        return area.contains(QPointF(position))

    def _paint_download(self, painter: QPainter, play: QRectF) -> None:
        state = self.dl_state
        ring = self.ring_rect()
        pen = QPen(RING_TRACK if state == "downloading" else RING_QUEUED, RING_WIDTH)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        if state == "failed":
            pen.setColor(QColor(RING_FAILED))
            painter.setPen(pen)
            painter.drawEllipse(ring)
        else:
            painter.setPen(pen)
            painter.drawEllipse(ring)
            if state == "downloading" and self.dl_percent > 0:
                pen.setColor(QColor(RING_LIME))
                painter.setPen(pen)
                painter.drawArc(ring, 90 * 16, -round(self.dl_percent * 360 * 16 / 100))
        painter.setPen(Qt.PenStyle.NoPen)
        if state == "downloading":
            text = self.dl_note or f"{self.dl_percent}%"
            size = 13 if self.dl_note else max(16, min(26, round(play.width() * 0.42)))
        elif state == "failed":
            text, size = "Retry", max(15, min(22, round(play.width() * 0.36)))
        elif self.dl_note:
            text, size = self.dl_note, 13
        else:
            return
        font = QFont(self.font())
        font.setPixelSize(size)
        font.setWeight(QFont.Weight.Bold)
        painter.setFont(font)
        box = QRectF(8, ring.bottom() + 6, self.width() - 16, size + 12)
        painter.setPen(QColor(0, 0, 0, 120))
        painter.drawText(box.translated(0, 1), Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop, text)
        painter.setPen(QColor("#FFFFFF"))
        painter.drawText(box, Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop, text)

    def set_source(self, source: str) -> None:
        """v1.46.0: '' (no badge), 'excel' or 'online'."""
        source = source if source in SOURCE_LABELS else ""
        if source == self.source and self.source_badge.isVisibleTo(self) == bool(source):
            return
        self.source = source
        badge = self.source_badge
        badge.setText(SOURCE_LABELS.get(source, ""))
        badge.setIcon(_qicon(reel_icon("globe", "#171717", 12, 2.2)) if source == "online" else QIcon())
        badge.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon if source == "online"
                                 else Qt.ToolButtonStyle.ToolButtonTextOnly)
        badge.setToolTip({"excel": "In your library (Excel / saved video)",
                          "online": "From the creator's profile - not in your library yet"}.get(source, ""))
        badge.setProperty("source", source)
        badge.style().unpolish(badge)
        badge.style().polish(badge)
        badge.adjustSize()
        badge.setVisible(bool(source))
        badge.move(TAB_SIZE + 6, (TAB_SIZE - SOURCE_BADGE_HEIGHT) // 2 + 1)

    def set_import_state(self, state: str, error: str = "") -> None:
        """v1.36.0: '' (normal), 'fetching' (spinner, no media), 'ready' (badge only) or 'failed' (reason + Retry)."""
        self.import_state, self.import_error = state or "", error or ""
        pending = self.import_state in PENDING_STATES
        text = state_label(self.import_state)
        self.state_badge.setText(text)
        self.state_badge.setProperty("state", self.import_state)
        self.state_badge.style().unpolish(self.state_badge)
        self.state_badge.style().polish(self.state_badge)
        self.state_badge.setVisible(bool(text))
        self.reels_icon.setVisible(not pending)
        failed = self.import_state == "failed"
        self.error_label.setText(f"Couldn't fetch this video\n{self.import_error}" if failed else "")
        self.error_label.setToolTip(self.import_error)
        self.error_label.setVisible(failed)
        self.retry_button.setVisible(failed)
        self.spinner.set_running(self.import_state == "fetching")
        self.setCursor(QCursor(Qt.CursorShape.ArrowCursor if pending else Qt.CursorShape.PointingHandCursor))
        self._place_state_widgets()
        self.update()

    @property
    def spinner_running(self) -> bool:
        return self.spinner.running

    def _place_state_widgets(self) -> None:
        self.state_badge.adjustSize()
        width = max(BADGE_MIN_WIDTH, self.state_badge.sizeHint().width())
        self.state_badge.setFixedWidth(width)
        right = self.width() - 12 - (REELS_ICON + 8 if self.reels_icon.isVisibleTo(self) else 0)
        self.state_badge.move(max(TAB_SIZE + 6, right - width), 9)
        box = max(0, self.width() - 36)
        self.error_label.setFixedWidth(box)
        self.error_label.adjustSize()
        center_y = self.height() * 0.45
        self.error_label.move(18, round(center_y - self.error_label.height() - 6))
        self.retry_button.move(round((self.width() - self.retry_button.width()) / 2), round(center_y + 6))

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
        self._place_mini_bar()
        self._place_state_widgets()
        self._place_download_widgets()

    def _place_mini_bar(self) -> None:
        self.mini_bar.setGeometry(MINI_BAR_MARGIN, self.height() - MINI_BAR_HEIGHT - MINI_BAR_MARGIN,
                                  max(0, self.width() - 2 * MINI_BAR_MARGIN), MINI_BAR_HEIGHT)

    # ------------------------------------------------------------------ v1.33.0 inline playback
    def set_inline(self, inline: bool) -> None:
        """Playing inside the card: Play circle + dark text overlay hidden, mini bar shown (and the reverse)."""
        inline = bool(inline)
        if inline == self.inline:
            return
        self.inline = inline
        self.frame = QImage()
        self.status_text = ""
        self.overlay.setVisible(not inline)
        self.mini_bar.setVisible(inline)
        if not inline:
            self.mini_bar.hide_volume()
        if inline:
            self._place_mini_bar()
            self.mini_bar.raise_()
        self._hover = False
        self.update()

    def set_frame(self, image: QImage) -> None:
        if self.inline and not image.isNull():
            self.frame = image
            if self.status_text:
                self.status_text = ""
            self.update()

    def set_status_text(self, text: str) -> None:
        if self.inline:
            self.status_text = text
            self.update()

    def _paint_inline(self, painter: QPainter, rect: QRectF) -> None:
        painter.fillRect(rect, QColor("#000000"))
        if not self.frame.isNull():
            size = self.frame.size()
            ratio = size.height() / max(1, size.width())
            if 1.45 <= ratio <= 2.1:          # portrait (9:16-ish) video: fill the card like the thumbnail
                crop = cover_source(size, QSize(max(1, round(rect.width())), max(1, round(rect.height()))))
                painter.drawImage(rect, self.frame, crop)
            else:                              # landscape / square: whole frame, centred on black
                fit = size.scaled(rect.size().toSize(), Qt.AspectRatioMode.KeepAspectRatio)
                target = QRectF((rect.width() - fit.width()) / 2, (rect.height() - fit.height()) / 2,
                                fit.width(), fit.height())
                painter.drawImage(target, self.frame)
        else:
            painter.drawPixmap(QPointF(0, 0), self._picture())
            painter.fillRect(rect, QColor(0, 0, 0, 110))
        if self.status_text:
            painter.setPen(QColor("#FFFFFF"))
            font = QFont(self.font())
            font.setPixelSize(12)
            font.setWeight(QFont.Weight.DemiBold)
            painter.setFont(font)
            box = rect.adjusted(16, 0, -16, -(MINI_BAR_HEIGHT + MINI_BAR_MARGIN))
            painter.drawText(box, Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap, self.status_text)

    def _paint_pending(self, painter: QPainter, rect: QRectF) -> None:
        """v1.36.0 placeholder: light grey 9:16 picture, soft bottom shade, lime spinner (fetching)."""
        painter.fillRect(rect, QColor(PENDING_FILL))
        shade = QLinearGradient(0, rect.height() * 0.55, 0, rect.height())
        shade.setColorAt(0, QColor(0, 0, 0, 0))
        shade.setColorAt(1, QColor(0, 0, 0, 70))
        painter.fillRect(QRectF(0, rect.height() * 0.55, rect.width(), rect.height() * 0.45), shade)
        painter.setClipping(False)
        if self.import_state == "fetching":
            size = max(36.0, min(68.0, rect.width() * 0.2))
            spin = QRectF((rect.width() - size) / 2, rect.height() * 0.45 - size / 2, size, size)
            paint_spinner(painter, spin, self.spinner.angle, 4.0)

    def relayout_overlay(self) -> None:
        side = 14
        height = self.overlay.preferred_height()
        self.overlay.setGeometry(side, self.height() - height - 12, max(0, self.width() - 2 * side), height)
        self.overlay.relayout()
        self._place_download_widgets()

    def mouseMoveEvent(self, event):
        if self._pressed and self.drag_enabled and self._press_pos is not None and \
                event.buttons() & Qt.MouseButton.LeftButton and \
                (event.position() - self._press_pos).manhattanLength() >= QApplication.startDragDistance():
            self._pressed = False          # v1.44.0: a drag, not a click (no inline play on release)
            self._press_pos = None
            self.dragStarted.emit()
            return
        hover = (self._on_play(event.position()) or self._on_ring(event.position())) and not self.inline and \
            self.import_state not in PENDING_STATES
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
            if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
                self._pressed = False
                self.ctrlClicked.emit()      # v1.44.0: select, never play
                event.accept()
                return
            self._pressed = True
            self._press_pos = event.position()
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self._pressed:
            self._pressed = False
            if self.import_state in PENDING_STATES:
                pass                             # v1.36.0: no media yet - a fetching / failed card does not play
            elif not self.inline and self._on_ring(event.position()):
                (self.retryClicked if self.dl_state == "failed" else self.ringClicked).emit()   # v1.48.0
            elif self.rect().contains(event.position().toPoint()):
                if self.inline:
                    self.clicked.emit()          # inline: a click on the picture plays / pauses
                else:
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
        if self.import_state in PENDING_STATES:
            self._paint_pending(painter, rect)
            painter.end()
            return
        if self.inline:
            self._paint_inline(painter, rect)
            top = QLinearGradient(0, 0, 0, 56)
            top.setColorAt(0, QColor(0, 0, 0, 70))
            top.setColorAt(1, QColor(0, 0, 0, 0))
            painter.fillRect(QRectF(0, 0, rect.width(), 56), top)
            painter.end()
            return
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
        if self.dl_state == "failed":        # v1.48.0: retry arrow instead of the Play triangle
            side = round(play.width() * 0.5)
            arrow = reel_icon("rotate-cw", "#FFFFFF", side, 2.4)
            painter.drawPixmap(QRectF(center.x() - side / 2, center.y() - side / 2, side, side), arrow,
                               QRectF(arrow.rect()))
        else:
            size = play.width() * 0.2
            triangle = QPolygonF([
                QPointF(center.x() - size * 0.62, center.y() - size),
                QPointF(center.x() - size * 0.62, center.y() + size),
                QPointF(center.x() + size * 1.05, center.y()),
            ])
            painter.setBrush(QColor(LIME) if self._hover else QColor(255, 255, 255))
            painter.drawPolygon(triangle)
        if self.dl_state in ("downloading", "queued", "failed"):
            self._paint_download(painter, play)
        painter.end()


class StatusPill(QLabel):
    clicked = Signal()               # v1.60.0 "Uploaded 1/2" chip -> the "Uploaded to" asset ticks

    def mousePressEvent(self, event) -> None:  # noqa: N802 - Qt name
        if event.button() == Qt.MouseButton.LeftButton and self.property("clickable"):
            self.clicked.emit()
            event.accept()
            return
        super().mousePressEvent(event)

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

    def set_status(self, status: str, compact: bool = False, muted: bool = False) -> None:
        colors = MUTED_PILL if muted else STATUS_COLORS.get(status, ("#F1F1EC", "#55554E"))
        if colors != self.colors:
            self.colors = colors
            self.setStyleSheet(f"background: {colors[0]}; color: {colors[1]}; border-radius: 7px; "
                               "padding: 0 8px; font-size: 11px; font-weight: 500;")
        self.status = status
        self.full_text = status_text(self.kind, status, compact)
        self._elide()
        self.updateGeometry()
        self.setToolTip(f"{self.kind} status: {status}")

    def set_custom(self, text: str, colors: tuple[str, str], tooltip: str = "") -> None:
        """v1.46.0: a pill that is not a DB status (Online mix "Not in library" / skeleton "Loading…")."""
        if colors != self.colors:
            self.colors = colors
            self.setStyleSheet(f"background: {colors[0]}; color: {colors[1]}; border-radius: 7px; "
                               "padding: 0 8px; font-size: 11px; font-weight: 500;")
        self.status = text
        self.full_text = text
        self._elide()
        self.updateGeometry()
        self.setToolTip(tooltip)

    def set_label(self, text: str) -> None:
        """v1.44.0: show live text (e.g. "42%" / "Queued") in the current status colours."""
        self.full_text = text
        self._elide()
        self.updateGeometry()


class ReelCard(QFrame):
    """One video card: 9:16 thumbnail + white footer (status pills, Download, Favorite, 3-dots).

    v1.53.0 (owner): the footer Play icon next to Download is removed - the thumbnail / big Play circle plays the
    video inside the card (unchanged), so no behaviour depended on the footer button alone."""

    playRequested = Signal(int)
    openRequested = Signal(int)
    downloadRequested = Signal(int)
    favoriteRequested = Signal(int)
    menuRequested = Signal(int, QWidget)
    inlineRequested = Signal(object)     # v1.33.0: thumbnail / Play circle -> play inside this card
    retryRequested = Signal(int)         # v1.36.0: failed clipboard import -> fetch again
    dragRequested = Signal(int)          # v1.44.0: drag a downloaded video file out of CMP
    selectToggled = Signal(int)          # v1.44.0: Ctrl+click selects the card (shared with the table's ticks)
    cancelRequested = Signal(int)        # v1.48.0: ring of a queued / downloading card -> "Cancel download"
    uploadsRequested = Signal(int)       # v1.60.0: "Uploaded 1/2" chip -> asset ticks
    # v1.65.6 Music Swap (mock_ms_card.png): footer music button / strip Retry, Cancel, Play new, Review, right-click
    musicRequested = Signal(int)
    musicCancelRequested = Signal(int)
    musicPlayRequested = Signal(int)
    musicReviewRequested = Signal(int)
    contextRequested = Signal(int, QPoint)

    ACTIONS = ("music", "download", "favorite", "more")      # v1.53.0: "play" removed (owner); v1.65.6 "music"

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("ReelCard")
        self.setStyleSheet("QFrame#ReelCard { background: #FFFFFF; border: 1px solid #ECECE5; border-radius: 12px; }")
        self.video: Video | None = None
        self.key = ""
        self.media_requested = False
        self.thumb = ReelThumbnail(self)
        # v1.33.0: Grid View never opens Video Details - every play / thumbnail click plays inside the card
        self.thumb.clicked.connect(self._inline)
        self.thumb.playClicked.connect(self._inline)
        self.footer = QWidget(self)
        self.footer.setObjectName("ReelCardFooter")
        self.footer.setStyleSheet("QWidget#ReelCardFooter { background: transparent; }")
        layout = QHBoxLayout(self.footer)
        layout.setContentsMargins(10, 0, 8, 0)
        layout.setSpacing(6)
        self.download_pill = StatusPill("Download")
        self.upload_pill = StatusPill("Upload")
        self.upload_pill.clicked.connect(lambda: self.uploadsRequested.emit(self.video.identifier))
        layout.addWidget(self.download_pill)
        layout.addWidget(self.upload_pill)
        layout.addStretch()
        self.buttons: dict[str, QToolButton] = {}
        tips = {"music": "Swap music - make new music for this video", "download": "Download video",
                "favorite": "Add to Favorites", "more": "More video actions"}
        for name in self.ACTIONS:
            button = QToolButton()
            button.setObjectName("ReelAction")
            button.setFixedSize(28, 28)
            button.setIconSize(QSize(19, 19))
            button.setToolTip(tips[name])
            button.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
            button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            button.setStyleSheet("QToolButton#ReelAction { background: transparent; border: none; border-radius: 7px; }"
                                 "QToolButton#ReelAction:hover { background: #F1F4E6; }")
            layout.addWidget(button)
            self.buttons[name] = button
        music = self.buttons["music"]
        music.setObjectName("ReelMusicAction")
        music.setStyleSheet("QToolButton#ReelMusicAction { background: #D7FF59; border: none; border-radius: 14px; }"
                            "QToolButton#ReelMusicAction:hover { background: #C8F23C; }")
        music.setIconSize(QSize(16, 16))
        music.hide()
        self._set_action_icons(False)
        self.buttons["music"].clicked.connect(lambda: self._emit(self.musicRequested))
        self.buttons["download"].clicked.connect(lambda: self._emit(self.downloadRequested))
        self.buttons["favorite"].clicked.connect(lambda: self._emit(self.favoriteRequested))
        self.buttons["more"].clicked.connect(self._more)
        self.thumb.retry_button.clicked.connect(lambda: self._emit(self.retryRequested))
        self._compact = False
        # v1.44.0 real downloads: live progress bar, selection badge, file drag-out
        self.progress_value: int | None = None
        self.queued = False
        self.selected = False
        self.progress_bar = QProgressBar(self.thumb)
        self.progress_bar.setObjectName("ReelDownloadProgress")
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setTextVisible(False)
        self.progress_bar.hide()
        self.select_badge = QLabel("\u2713", self.thumb)
        self.select_badge.setObjectName("ReelSelectBadge")
        self.select_badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.select_badge.setFixedSize(24, 24)
        self.select_badge.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.select_badge.hide()
        ui_scale.set_no_scale(self.progress_bar, "all")
        ui_scale.set_no_scale(self.select_badge, "all")
        self.thumb.dragStarted.connect(lambda: self._emit(self.dragRequested))
        self.thumb.ctrlClicked.connect(lambda: self._emit(self.selectToggled))
        # v1.48.0 download state on the card (mock_6): ring click -> Cancel menu, failed ring / Retry -> download again
        self.download_note = ""
        self.cancel_menu: QMenu | None = None
        self.thumb.ringClicked.connect(self.show_cancel_menu)
        self.thumb.retryClicked.connect(lambda: self._emit(self.downloadRequested))
        self.failed_outline = QFrame(self)
        self.failed_outline.setObjectName("ReelFailedOutline")
        self.failed_outline.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.failed_outline.hide()
        from app.widgets.music_strip import MusicStrip

        self.music_strip = MusicStrip(self.thumb)
        ui_scale.set_no_scale(self.music_strip, "all")
        self.music_strip.cancelClicked.connect(lambda: self._emit(self.musicCancelRequested))
        self.music_strip.retryClicked.connect(lambda: self._emit(self.musicRequested))
        self.music_strip.playClicked.connect(lambda: self._emit(self.musicPlayRequested))
        self.music_strip.reviewClicked.connect(lambda: self._emit(self.musicReviewRequested))

    @property
    def import_state(self) -> str:
        """v1.36.0: '' | 'fetching' | 'ready' | 'failed' (clipboard import state of the bound video)."""
        return self.thumb.import_state

    @property
    def pending(self) -> bool:
        return self.thumb.import_state in PENDING_STATES

    @property
    def online(self) -> bool:
        """v1.46.0: an Online mix card (read from the creator's profile, not in the library yet)."""
        return self.video is not None and getattr(self.video, "source", "") == "online" and not self.pending

    def _set_action_icons(self, muted: bool) -> None:
        color = ACTION_MUTED if muted else "#1A1A17"   # v1.36.0: greyed actions on a fetching / failed card
        self.buttons["download"].setIcon(_qicon(reel_icon("download", color, 19, 1.9)))
        self.buttons["more"].setIcon(_qicon(reel_icon("more", color, 19, 2.0)))
        self.buttons["music"].setIcon(_qicon(reel_icon("music", "#111111", 16, 2.0)))
        self._muted_icons = muted

    def _emit(self, signal) -> None:
        if self.video is not None:
            signal.emit(self.video.identifier)

    def _inline(self) -> None:
        if self.video is not None and not self.pending:
            self.inlineRequested.emit(self)

    def _more(self) -> None:
        if self.video is not None:
            self.menuRequested.emit(self.video.identifier, self.buttons["more"])

    def contextMenuEvent(self, event):
        """v1.65.6: right-click anywhere on the card = the card's menu (with the Music Swap actions) at the mouse."""
        if self.video is not None and not self.pending:
            self.contextRequested.emit(self.video.identifier, event.globalPos())
            event.accept()
            return
        super().contextMenuEvent(event)

    @property
    def can_swap_music(self) -> bool:
        video = self.video
        return bool(video is not None and not self.pending and not self.online and video.saved_id is not None
                    and video.download_status == "Downloaded" and video.local_path)

    def set_music(self, state: str, percent: int = 0, step: int = 1, label: str = "", position: int = 0,
                  note: str = "") -> None:
        """v1.65.6: the Music Swap strip (queued / running / ready / done / failed ...) and the footer music button."""
        self.music_strip.set_state(state, percent, step, label, position, note)
        busy = state in ("queued", "running")
        show = self.can_swap_music and not busy and state not in ("ready",)
        button = self.buttons["music"]
        if button.isHidden() == show:
            button.setVisible(show)
            self._compact = self.width() < COMPACT_FOOTER_WIDTH or not self._full_pills_fit(self.width())
            self._update_footer()
        button.setToolTip("Swap music again - make another new track" if state in ("done", "failed")
                          else "Swap music - make new music for this video")
        self._place_progress()

    def set_video(self, video: Video, info: CreatorInfo) -> None:
        if self.video is None or video.identifier != self.video.identifier or video.url != self.video.url or \
                video.local_path != self.video.local_path or video.thumbnail_path != self.video.thumbnail_path or \
                video.thumbnail_url != self.video.thumbnail_url:
            self.key = ""
            self.media_requested = False
            self.thumb.set_image(None)
            self.thumb.set_placeholder(placeholder_pixmap(video.thumbnail % 6))
        self.video = video
        self.thumb.platform_tab.set_platform(platform_key(video))
        self.thumb.set_import_state(getattr(video, "import_state", ""), getattr(video, "import_error", ""))
        self.thumb.set_source(getattr(video, "source", ""))
        self.setProperty("importState", self.thumb.import_state)
        self.thumb.overlay.set_video(video, info)
        self.thumb.relayout_overlay()
        self.thumb.setToolTip(video.caption)
        for button in self.buttons.values():
            button.setEnabled(not self.pending)   # v1.36.0: no actions until the video is fetched and saved
        self.thumb.drag_enabled = bool(video.download_status == "Downloaded" and video.local_path and not self.pending)
        self.buttons["download"].setToolTip({"Failed": "Retry download", "Downloaded": "Downloaded - drag the card "
                                             "into an upload page", "Downloading": "Downloading…"}.get(
            video.download_status, "Download video"))
        if self.online:
            self.buttons["download"].setToolTip("Download into the library (asset / creator folder)")
        if self.pending != getattr(self, "_muted_icons", False):
            self._set_action_icons(self.pending)
        self._update_footer()
        self._sync_download_state()

    def _update_footer(self) -> None:
        if self.video is None:
            return
        if self.width() > 1:   # statuses change with the record: re-measure at the current card width
            self._compact = self.width() < COMPACT_FOOTER_WIDTH or not self._full_pills_fit(self.width())
        muted = self.pending     # v1.36.0: grey "Pending" pills while a clipboard import fetches (mockup)
        source = getattr(self.video, "source", "")
        if source == "online":   # v1.46.0 Online mix: one grey pill ("Not in library" / skeleton "Loading…")
            loading = self.video.import_state == "loading"
            self.download_pill.set_custom("Loading…" if loading else NOT_IN_LIBRARY,
                                          MUTED_PILL if loading else ONLINE_PILL,
                                          "" if loading else "Online video - Download adds it to your library")
            self.upload_pill.hide()
        else:
            self.download_pill.set_status(self.video.download_status, self._compact or muted, muted)
            if self.progress_value is not None or self.queued:
                if self.video.download_status != "Downloading":
                    self.download_pill.set_status("Downloading", self._compact or muted, muted)
                # v1.48.0 (mock_6): the percent is on the ring, the pill says what is happening
                self.download_pill.set_label("Queued" if self.progress_value is None else "Downloading")
            self.upload_pill.set_status(self.video.upload_status, self._compact or muted, muted)
            multi = getattr(self.video, "asset_uploads", "")     # v1.60.0 "done/total" for 2+ linked assets
            if multi and self.video.upload_status != "Uploaded" and not multi.startswith("0/"):
                self.upload_pill.set_custom(f"Uploaded {multi}", ("#E5ECFF", "#2F55B5"),
                                            "Uploaded to some of this creator's assets - click to tick the rest")
            self.upload_pill.setProperty("clickable", bool(multi))
            self.upload_pill.setCursor(Qt.CursorShape.PointingHandCursor if multi else Qt.CursorShape.ArrowCursor)
            if multi and (self.video.upload_status == "Uploaded" or multi.startswith("0/")):
                self.upload_pill.setToolTip(f"Uploaded to {multi} assets - click to change")
            self.upload_pill.show()
        favorite = self.video.favorite
        self.buttons["favorite"].setIcon(_qicon(
            reel_icon("star-filled", "#F5B301", 19, 1.9) if favorite else
            reel_icon("star", ACTION_MUTED if muted else "#1A1A17", 19, 1.9)))
        self.buttons["favorite"].setToolTip("Remove from Favorites" if favorite else "Add to Favorites")
        self.buttons["favorite"].setProperty("favorite", favorite)

    @property
    def download_state(self) -> str:
        """v1.48.0: '' | 'downloading' | 'queued' | 'downloaded' | 'failed' (what the card shows)."""
        if self.video is None or self.pending:
            return ""
        if self.progress_value is not None:
            return "downloading"
        if self.queued:
            return "queued"
        if self.online:
            return ""
        return {"Downloaded": "downloaded", "Failed": "failed"}.get(self.video.download_status, "")

    def _sync_download_state(self) -> None:
        state = self.download_state
        self.thumb.set_download_state(state, self.progress_value or 0, self.download_note if state in DL_ACTIVE else "")
        failed = state == "failed"
        if self.property("dlState") != state:
            self.setProperty("dlState", state)
        self.failed_outline.setVisible(failed)
        if failed:
            self.failed_outline.setGeometry(self.rect())
            self.failed_outline.raise_()
        if self.video is not None:
            error = getattr(self.video, "download_error", "") or ""
            tips = {"downloading": "Downloading - click the ring to cancel", "queued": "Queued - click the ring to cancel",
                    "failed": f"Download failed{': ' + error if error else ''} - click Retry"}
            self.thumb.setToolTip(tips.get(state, self.video.caption))

    def set_download_note(self, text: str) -> None:
        """v1.48.0: retry / offline note of a running download ("Network error · retry 1/2", "Waiting for internet")."""
        self.download_note = str(text or "")
        self._sync_download_state()

    def show_cancel_menu(self, position: QPoint | None = None) -> QMenu | None:
        """v1.48.0: small menu on the ring of a queued / downloading card: "Cancel download"."""
        if self.video is None or self.download_state not in DL_ACTIVE:
            return None
        if self.cancel_menu is not None:
            self.cancel_menu.close()
            self.cancel_menu.deleteLater()
        menu = QMenu(self)
        menu.setObjectName("ReelCancelMenu")
        title = "Queued" if self.download_state == "queued" else f"Downloading {self.progress_value or 0}%"
        header = menu.addAction(title)
        header.setEnabled(False)
        menu.addSeparator()
        cancel = menu.addAction(app_icon("close", "#B5544E", 15), "Cancel download")
        identifier = self.video.identifier
        cancel.triggered.connect(lambda: self.cancelRequested.emit(identifier))
        self.cancel_menu = menu
        if position is None:
            position = self.thumb.mapToGlobal(self.cancel_menu_anchor())
        menu.popup(position)
        return menu

    def cancel_menu_anchor(self) -> QPoint:
        """Where the Cancel menu opens (thumbnail coordinates): right of the ring, so the percent stays visible."""
        ring = self.thumb.ring_rect()
        return QPoint(round(ring.right()) + 6, round(ring.top()))

    def set_progress(self, percent: int | None, queued: bool = False) -> None:
        """v1.44.0: live download progress (None = not running; ``queued`` = waiting for a free worker).
        v1.48.0: shown as the ring around the Play circle (the thin v1.44 bar stays hidden)."""
        self.progress_value = None if percent is None else max(0, min(100, int(percent)))
        self.queued = queued and percent is None
        if self.progress_value is None and not self.queued:
            self.download_note = ""
        if self.progress_value is not None:
            self.progress_bar.setValue(self.progress_value)
        self.progress_bar.hide()
        self._sync_download_state()
        self._update_footer()

    def set_selected(self, selected: bool) -> None:
        self.selected = bool(selected)
        self.setProperty("selected", self.selected)
        self.select_badge.setVisible(self.selected)
        self._place_progress()

    def _place_progress(self) -> None:
        width = self.thumb.width()
        self.progress_bar.setGeometry(0, max(0, self.thumb.height() - 4), width, 4)
        self.select_badge.move(max(0, width - 24 - 40), 8)
        self.progress_bar.raise_()
        self.select_badge.raise_()
        strip = getattr(self, "music_strip", None)
        if strip is not None and strip.state:
            height = strip.preferred_height()
            bottom = self.thumb.overlay.geometry().top() if self.thumb.overlay.height() > 0 else self.thumb.height()
            chip = self.thumb.downloaded_chip
            if not chip.isHidden():
                bottom = min(bottom, chip.y())      # above the "Downloaded" chip, never over it
            strip.setGeometry(10, max(4, bottom - height - 8), max(0, width - 20), height)
            strip.raise_()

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
        shown = [button for name, button in self.buttons.items() if name != "music" or not button.isHidden()]
        buttons = sum(button.width() for button in shown)
        room = width - margins.left() - margins.right() - buttons - layout.spacing() * (len(shown) + 1)
        if getattr(self.video, "source", "") == "online":
            return self.download_pill.full_width(NOT_IN_LIBRARY) <= room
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
        self._place_progress()
        self.failed_outline.setGeometry(self.rect())

    def ensure_media(self, provider: ReelThumbnailProvider) -> str:
        """Ask for the real thumbnail once (lazy: called when the card is near the viewport)."""
        if self.video is None or self.media_requested or self.pending:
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
    retryRequested = Signal(int)         # v1.36.0: failed clipboard import card -> Retry
    dragRequested = Signal(int)          # v1.44.0
    selectToggled = Signal(int)          # v1.44.0
    cancelRequested = Signal(int)        # v1.48.0: ring -> Cancel download
    uploadsRequested = Signal(int)       # v1.60.0
    musicRequested = Signal(int)         # v1.65.6 Music Swap
    musicCancelRequested = Signal(int)
    musicPlayRequested = Signal(int)
    musicReviewRequested = Signal(int)
    contextRequested = Signal(int, QPoint)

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
        self.inline_player = ReelInlinePlayer(self)

    # ------------------------------------------------------------------ data
    def set_videos(self, videos: list[Video]) -> None:
        playing = self.inline_player.identifier
        playing_card = self.inline_player.card
        self.videos = list(videos)
        index = creator_index()
        while len(self.cards) < len(self.videos):
            card = ReelCard(self.canvas)
            card.playRequested.connect(self.playRequested)
            card.openRequested.connect(self.openRequested)
            card.downloadRequested.connect(self.downloadRequested)
            card.favoriteRequested.connect(self.favoriteRequested)
            card.menuRequested.connect(self.menuRequested)
            card.inlineRequested.connect(self.inline_player.toggle_card)
            card.retryRequested.connect(self.retryRequested)
            card.dragRequested.connect(self.dragRequested)
            card.selectToggled.connect(self.selectToggled)
            card.cancelRequested.connect(self.cancelRequested)
            card.uploadsRequested.connect(self.uploadsRequested)
            for name in ("musicRequested", "musicCancelRequested", "musicPlayRequested", "musicReviewRequested",
                         "contextRequested"):
                getattr(card, name).connect(getattr(self, name))
            self.cards.append(card)
        for card, video in zip(self.cards, self.videos):
            card.set_video(video, CreatorInfo(video, index))
            card.show()
        for card in self.cards[len(self.videos):]:
            card.hide()
            card.video = None
            card.thumb.set_import_state("")
            card.thumb.set_source("")
        if playing is not None and (playing_card is None or playing_card.video is None
                                    or playing_card.video.identifier != playing):
            self.inline_player.stop()     # the playing video left this card (page / search / filter change)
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

    def hideEvent(self, event):
        # List View / another page / minimise: never keep a card playing out of sight
        self.inline_player.stop()
        super().hideEvent(event)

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



class ReelVolumePopup(QFrame):
    """v1.48.1: small vertical volume slider that opens above the mini bar's volume icon (hover / click). Child of the
    card thumbnail (never a window). Styles: theme.qss (v1.48.1 block)."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("ReelVolumePopup")
        ui_scale.set_no_scale(self, "all")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 8, 0, 8)
        layout.setSpacing(0)
        self.slider = QSlider(Qt.Orientation.Vertical)
        self.slider.setObjectName("ReelVolumeSlider")
        self.slider.setRange(0, 100)
        self.slider.setSingleStep(5)
        self.slider.setPageStep(10)
        self.slider.setToolTip("Volume")
        self.slider.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        layout.addWidget(self.slider, alignment=Qt.AlignmentFlag.AlignHCenter)
        self.setFixedSize(VOLUME_POPUP_SIZE)
        self.hide()

    def mousePressEvent(self, event):   # the popup's own background never reaches the picture
        event.accept()

    def mouseReleaseEvent(self, event):
        event.accept()


class ReelMiniBar(QFrame):
    """v1.33.0: compact translucent player bar inside a playing card - Play/Pause, seek bar, Mute/Unmute.
    v1.48.1: hovering (or clicking) the volume icon opens ``volume_popup`` (vertical slider 0-100) above it; a click on
    the icon still toggles mute."""

    volumeChanged = Signal(int)

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("ReelMiniBar")
        ui_scale.set_no_scale(self, "all")   # laid out in fixed px like the rest of the card
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setStyleSheet(
            "QFrame#ReelMiniBar { background: rgba(10, 10, 10, 150); border-radius: 10px; }"
            "QToolButton#ReelMiniButton { background: transparent; border: none; border-radius: 6px; }"
            "QToolButton#ReelMiniButton:hover { background: rgba(255, 255, 255, 40); }"
            "QSlider#ReelMiniSeek { background: transparent; min-height: 16px; }"
            "QSlider#ReelMiniSeek::groove:horizontal { height: 4px; background: rgba(255, 255, 255, 80);"
            " border-radius: 2px; }"
            "QSlider#ReelMiniSeek::sub-page:horizontal { background: #D7FF59; border-radius: 2px; }"
            "QSlider#ReelMiniSeek::handle:horizontal { width: 10px; height: 10px; margin: -3px 0;"
            " border-radius: 5px; background: #D7FF59; }")
        from app.widgets.video_player import SeekSlider

        layout = QHBoxLayout(self)
        layout.setContentsMargins(6, 3, 6, 3)
        layout.setSpacing(4)
        self.play_button = self._button("pause", "Pause")
        layout.addWidget(self.play_button)
        self.seek = SeekSlider()
        self.seek.setObjectName("ReelMiniSeek")
        self.seek.setToolTip("Seek")
        layout.addWidget(self.seek, stretch=1)
        self.mute_button = self._button("volume", "Mute")
        layout.addWidget(self.mute_button)
        self.volume_popup = ReelVolumePopup(parent)
        self.volume_popup.slider.valueChanged.connect(self._volume_moved)
        self._hide_timer = QTimer(self)
        self._hide_timer.setSingleShot(True)
        self._hide_timer.setInterval(VOLUME_HIDE_MS)
        self._hide_timer.timeout.connect(self._maybe_hide_volume)
        for widget in (self.mute_button, self.volume_popup, self.volume_popup.slider):
            widget.installEventFilter(self)
        self.mute_button.pressed.connect(self.show_volume)

    @staticmethod
    def _button(name: str, tooltip: str) -> QToolButton:
        button = QToolButton()
        button.setObjectName("ReelMiniButton")
        button.setFixedSize(28, 28)
        button.setIconSize(QSize(16, 16))
        button.setIcon(app_icon(name, "#FFFFFF", 16))
        button.setToolTip(tooltip)
        button.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        return button

    def set_playing(self, playing: bool) -> None:
        self.play_button.setIcon(app_icon("pause" if playing else "play", "#FFFFFF", 16))
        self.play_button.setToolTip("Pause" if playing else "Play")

    def set_muted(self, muted: bool) -> None:
        self.mute_button.setIcon(app_icon("volume-x" if muted else "volume", "#FFFFFF", 16))
        self.mute_button.setToolTip("Unmute" if muted else "Mute")

    # ---------------------------------------------------------------- v1.48.1 volume popup
    def set_volume(self, value: int) -> None:
        """Show ``value`` (0-100) on the slider without emitting ``volumeChanged``."""
        slider = self.volume_popup.slider
        slider.blockSignals(True)
        slider.setValue(max(0, min(100, int(value))))
        slider.blockSignals(False)

    def volume(self) -> int:
        return self.volume_popup.slider.value()

    def _volume_moved(self, value: int) -> None:
        self.volumeChanged.emit(int(value))

    def volume_anchor(self) -> QPoint:
        """Top-left of the popup in the thumbnail: centred over the volume icon, just above the bar."""
        popup = self.volume_popup
        center = self.mute_button.mapTo(self.parentWidget(), self.mute_button.rect().center()) \
            if self.parentWidget() is not None else self.mute_button.geometry().center()
        x = center.x() - popup.width() // 2
        if self.parentWidget() is not None:
            x = max(2, min(x, self.parentWidget().width() - popup.width() - 2))
        return QPoint(x, self.y() - popup.height() - VOLUME_POPUP_GAP)

    def show_volume(self) -> None:
        if not self.isVisible():
            return
        self._hide_timer.stop()
        popup = self.volume_popup
        popup.move(self.volume_anchor())
        popup.show()
        popup.raise_()

    def hide_volume(self) -> None:
        self._hide_timer.stop()
        self.volume_popup.hide()

    def _maybe_hide_volume(self) -> None:
        popup = self.volume_popup
        if popup.slider.isSliderDown():
            self._hide_timer.start()
            return
        cursor = QCursor.pos()
        for widget in (self.mute_button, popup):
            if widget.isVisible() and widget.rect().contains(widget.mapFromGlobal(cursor)):
                return
        popup.hide()

    def eventFilter(self, obj, event) -> bool:  # noqa: N802 - Qt name
        kind = event.type()
        if kind == QEvent.Type.Enter:
            if obj is self.mute_button:
                self.show_volume()
            else:
                self._hide_timer.stop()
        elif kind == QEvent.Type.Leave:
            self._hide_timer.start()
        return False

    def hideEvent(self, event):
        self.hide_volume()
        super().hideEvent(event)

    # clicks on the bar's own background never reach the picture (no accidental play / pause)
    def mousePressEvent(self, event):
        event.accept()

    def mouseReleaseEvent(self, event):
        event.accept()


class _InlineResolveSignals(QObject):
    resolved = Signal(int, object)   # generation, StreamInfo


class ReelInlinePlayer(QObject):
    """v1.33.0: plays one video at a time inside its grid card (shared QMediaPlayer / QVideoSink / QAudioOutput).

    Source = the same as Video Details: the downloaded local file, else the Source URL resolved to a stream on a
    worker thread (``video_media.resolve_stream``, Platform Accounts cookies). Another card -> the first one stops
    and shows its thumbnail again. Mute is kept across cards. A finished video loops (Reels behaviour)."""

    stateChanged = Signal(object, str)   # identifier (or None), "loading" | "playing" | "paused" | "error" | "idle"

    resolver = staticmethod(video_media.resolve_stream)   # tests patch this

    def __init__(self, parent: QObject | None = None):
        super().__init__(parent)
        self.card: ReelCard | None = None
        self.identifier: int | None = None
        self.state = "idle"
        self.last_error = ""
        self.source_kind = ""
        self.muted = False
        self.player: QMediaPlayer | None = None
        self.audio: QAudioOutput | None = None
        self.sink: QVideoSink | None = None
        self._generation = 0
        self._pending_seek: int | None = None
        self._fallback_duration = 0
        self.signals = _InlineResolveSignals()
        self.signals.resolved.connect(self._resolved)
        self._got_frame = False
        self._no_picture = QTimer(self)        # playing but no frame decoded (e.g. AV1 on a PC without a decoder)
        self._no_picture.setSingleShot(True)
        self._no_picture.setInterval(5000)
        self._no_picture.timeout.connect(self._check_picture)

    def _check_picture(self) -> None:
        if self.card is not None and not self._got_frame and self.state == "playing":
            self.card.thumb.set_status_text("Playing audio only\nThis video's format can't be shown on this PC")

    def _ensure_player(self) -> None:
        if self.player is not None:
            return
        self.player = QMediaPlayer(self)
        self.audio = QAudioOutput(self)
        self.audio.setVolume(self.volume / 100)
        self.audio.setMuted(self.muted)
        self.player.setAudioOutput(self.audio)
        self.sink = QVideoSink(self)
        self.player.setVideoSink(self.sink)
        self.sink.videoFrameChanged.connect(self._frame)
        self.player.positionChanged.connect(self._position)
        self.player.durationChanged.connect(self._duration)
        self.player.playbackStateChanged.connect(self._playback_state)
        self.player.mediaStatusChanged.connect(self._media_status)
        self.player.errorOccurred.connect(self._error)

    def _set_state(self, state: str) -> None:
        self.state = state
        if self.card is not None:
            self.card.thumb.mini_bar.set_playing(state in ("playing", "loading"))
        self.stateChanged.emit(self.identifier, state)

    # ------------------------------------------------------------------ public
    def toggle_card(self, card) -> None:
        """Card clicked: the playing card plays / pauses; any other card stops the current one and starts."""
        if card is None or card.video is None:
            return
        if card is self.card and self.identifier == card.video.identifier and self.state != "error":
            self.toggle_playback()
            return
        self.play_card(card)

    def play_card(self, card) -> None:
        self.stop()
        video = card.video
        self.card, self.identifier = card, video.identifier
        bar = card.thumb.mini_bar
        bar.play_button.clicked.connect(self.toggle_playback)
        bar.mute_button.clicked.connect(self.toggle_mute)
        bar.seek.seekRequested.connect(self.seek)
        bar.volumeChanged.connect(self.set_volume)
        bar.seek.setRange(0, 0)
        bar.set_muted(self.muted)
        bar.set_volume(0 if self.muted else self.volume)
        card.thumb.set_inline(True)
        self._got_frame = False
        self._no_picture.stop()
        self._generation += 1
        self.last_error = ""
        self._fallback_duration = 0
        local = video_media.local_video_path(video.url, video.local_path)
        url = (video.url or "").strip()
        can_stream = url.startswith(("http://", "https://")) and not video_media.is_demo_url(url)
        if not local and not can_stream:
            self._fail("No playable video for this reel")
            return
        self._ensure_player()
        self._set_state("loading")
        if local:
            self.source_kind = "local"
            card.thumb.set_status_text("Loading video…")
            self._start(QUrl.fromLocalFile(local))
            return
        self.source_kind = "stream"
        card.thumb.set_status_text("Getting the video stream…")
        QThreadPool.globalInstance().start(_InlineResolveJob(self._generation, url, type(self).resolver,
                                                             self.signals))

    def stop(self) -> None:
        """Stop and put the card back to its thumbnail state (Play circle + text overlay)."""
        self._generation += 1
        self._pending_seek = None
        self._no_picture.stop()
        if self.player is not None:
            self.player.stop()
            self.player.setSource(QUrl())
        card, self.card = self.card, None
        had = self.identifier is not None
        self.identifier = None
        self.source_kind = ""
        if card is not None:
            bar = card.thumb.mini_bar
            for signal, slot in ((bar.play_button.clicked, self.toggle_playback),
                                 (bar.mute_button.clicked, self.toggle_mute),
                                 (bar.seek.seekRequested, self.seek),
                                 (bar.volumeChanged, self.set_volume)):
                try:
                    signal.disconnect(slot)
                except (RuntimeError, TypeError):
                    pass
            card.thumb.set_inline(False)
        if had:
            self._set_state("idle")
        else:
            self.state = "idle"

    def toggle_playback(self) -> None:
        if self.player is None or self.card is None:
            return
        if self.state == "error":
            self.play_card(self.card)
            return
        if self.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState:
            self.player.pause()
        elif self.player.source().isEmpty():
            return                       # still resolving the stream
        else:
            self.player.play()

    def toggle_mute(self) -> None:
        self.muted = not self.muted
        if not self.muted and self.volume <= 0:      # unmuting a slider at 0 gives a usable level back
            self.volume = 50
        self._apply_audio()

    @property
    def volume(self) -> int:
        """v1.48.1: last volume 0-100, remembered for the session (shared by every card / grid)."""
        return int(_session_volume["value"])

    @volume.setter
    def volume(self, value: int) -> None:
        _session_volume["value"] = max(0, min(100, int(value)))

    def set_volume(self, value: int) -> None:
        """Volume slider moved: 0 = muted; any level above 0 unmutes."""
        self.volume = value
        self.muted = self.volume == 0
        self._apply_audio()

    def _apply_audio(self) -> None:
        if self.audio is not None:
            self.audio.setVolume(self.volume / 100)
            self.audio.setMuted(self.muted)
        if self.card is not None:
            bar = self.card.thumb.mini_bar
            bar.set_muted(self.muted)
            bar.set_volume(0 if self.muted else self.volume)

    def seek(self, ms: int) -> None:
        if self.player is None:
            return
        self._pending_seek = max(0, int(ms))
        self.player.setPosition(self._pending_seek)

    # ------------------------------------------------------------------ internals
    def _fail(self, message: str) -> None:
        self._generation += 1
        if self.player is not None:
            self.player.stop()
            self.player.setSource(QUrl())
        self.last_error = message
        if self.card is not None:
            self.card.thumb.frame = QImage()
            self.card.thumb.set_status_text(f"Can't play this video here\n{message}")
        self._set_state("error")

    def _resolved(self, generation: int, info) -> None:
        if generation != self._generation or self.card is None:
            return
        if not info.ok:
            self._fail(info.error or "the stream could not be resolved")
            return
        self._fallback_duration = int(max(0.0, info.duration or 0.0) * 1000)
        if self._fallback_duration and self.card is not None:
            self.card.thumb.mini_bar.seek.setRange(0, self._fallback_duration)
        self.card.thumb.set_status_text("Loading video…")
        self._start(QUrl(info.stream_url))

    def _start(self, url: QUrl) -> None:
        self.player.setSource(url)
        self.player.play()

    def _frame(self, frame) -> None:
        if self.card is not None and frame is not None and frame.isValid():
            image = frame.toImage()
            if not image.isNull():
                self._got_frame = True
                self._no_picture.stop()
                self.card.thumb.set_frame(image)

    def _position(self, position: int) -> None:
        if self.card is None:
            return
        seek = self.card.thumb.mini_bar.seek
        if seek.dragging:
            return
        if self._pending_seek is not None:
            if abs(position - self._pending_seek) > 1200:
                return
            self._pending_seek = None
        if position > seek.maximum():
            seek.setMaximum(position)
        seek.blockSignals(True)
        seek.setValue(position)
        seek.blockSignals(False)

    def _duration(self, duration: int) -> None:
        duration = int(duration or 0) or self._fallback_duration
        if duration > 0 and self.card is not None:
            self.card.thumb.mini_bar.seek.setRange(0, duration)

    def _playback_state(self, state) -> None:
        if self.card is None or self.state == "error":
            return
        if state == QMediaPlayer.PlaybackState.PlayingState:
            self._set_state("playing")
            if not self._got_frame and not self._no_picture.isActive():
                self._no_picture.start()
        elif state == QMediaPlayer.PlaybackState.PausedState:
            self._set_state("paused")

    def _media_status(self, status) -> None:
        if self.player is None or self.card is None:
            return
        if status == QMediaPlayer.MediaStatus.EndOfMedia:
            self.player.setPosition(0)       # Reels loop
            self.player.play()
        elif status == QMediaPlayer.MediaStatus.InvalidMedia:
            self._fail("the video could not be decoded")

    def _error(self, error, message: str = "") -> None:
        if error == QMediaPlayer.Error.NoError or self.card is None:
            return
        text = (message or "playback error").split("http")[0].strip().rstrip(":")   # never show signed URLs
        self._fail(text or "playback error")


def _make_resolve_job(generation: int, url: str, resolver, signals: _InlineResolveSignals):
    from app.widgets.video_player import _ResolveJob

    return _ResolveJob(generation, url, resolver, signals)


_InlineResolveJob = _make_resolve_job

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
