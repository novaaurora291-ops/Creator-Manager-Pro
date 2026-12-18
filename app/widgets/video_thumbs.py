"""Real video thumbnails for the Video Manager table (v1.24.0).

Order per row: memory cache -> disk cache (``<data dir>/video_thumbnails/<key>.jpg``) -> frame from the downloaded
local file (QMediaPlayer + QVideoSink, Qt's bundled FFmpeg, no extra tools) -> platform thumbnail of the Source URL
(saved ``thumbnail_url`` or yt-dlp metadata with the Platform Accounts cookies, on a worker thread). Everything is
asynchronous; the table shows the old artwork placeholder until a real image is ready (or when none exists).
"""

from collections import deque
from pathlib import Path

from PySide6.QtCore import QObject, QPointF, QRectF, QRunnable, QSize, Qt, QThreadPool, QTimer, QUrl, Signal
from PySide6.QtGui import QColor, QCursor, QFont, QImage, QPainter, QPainterPath, QPen, QPixmap, QPolygonF
from PySide6.QtMultimedia import QMediaPlayer, QVideoSink
from PySide6.QtWidgets import QWidget

from app import ui_scale
from app.services import video_media

THUMB_SIZE = QSize(64, 44)          # cell thumbnail (logical px)
CACHE_SIZE = QSize(192, 132)        # stored JPEG (3x, cropped to the cell's aspect)
GRAB_TIMEOUT_MS = 9000


def cover_image(image: QImage, size: QSize = CACHE_SIZE) -> QImage:
    """Scale + centre-crop so the image fills ``size`` (portrait Reels become a landscape centre crop)."""
    if image.isNull():
        return QImage()
    scaled = image.scaled(size, Qt.AspectRatioMode.KeepAspectRatioByExpanding, Qt.TransformationMode.SmoothTransformation)
    x = max(0, (scaled.width() - size.width()) // 2)
    y = max(0, (scaled.height() - size.height()) // 2)
    return scaled.copy(x, y, size.width(), size.height()).convertToFormat(QImage.Format.Format_RGB32)


def save_thumbnail(key: str, image: QImage) -> QImage:
    image = cover_image(image)
    if not image.isNull():
        path = video_media.thumb_cache_path(key)
        temp = path.with_suffix(".tmp.jpg")
        if image.save(str(temp), "JPG", 88):
            temp.replace(path)
    return image


class _JobSignals(QObject):
    done = Signal(str, QImage, str)   # key, image (null on failure), reason


class _RemoteThumbJob(QRunnable):
    """Worker: disk cache -> thumbnail URL (saved or via yt-dlp) -> download -> crop -> cache."""

    def __init__(self, key: str, url: str, thumbnail_url: str, signals: _JobSignals, resolver=None, fetcher=None):
        super().__init__()
        self.key, self.url, self.thumbnail_url = key, url, thumbnail_url
        self.signals = signals
        self.resolver = resolver or video_media.resolve_stream
        self.fetcher = fetcher or video_media.fetch_image_bytes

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
            self.signals.done.emit(self.key, save_thumbnail(self.key, image), "")
        except Exception as error:  # noqa: BLE001 - a thumbnail must never break the table
            self.signals.done.emit(self.key, QImage(), type(error).__name__)


class _DiskJob(QRunnable):
    def __init__(self, key: str, path: Path, signals: _JobSignals):
        super().__init__()
        self.key, self.path, self.signals = key, path, signals

    def run(self):
        image = QImage(str(self.path))
        self.signals.done.emit(self.key, image, "" if not image.isNull() else "cache unreadable")


class FrameGrabber(QObject):
    """Grabs one frame (~1 s in, or the first frame of short clips) from local video files, one file at a time."""

    grabbed = Signal(str, QImage)   # key, frame (null on failure)

    def __init__(self, parent: QObject | None = None):
        super().__init__(parent)
        self.queue: deque[tuple[str, str]] = deque()
        self.player: QMediaPlayer | None = None
        self.sink: QVideoSink | None = None
        self.current: tuple[str, str] | None = None
        self._target = 0
        self._frames = 0
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(lambda: self._finish(QImage()))

    def grab(self, key: str, path: str) -> None:
        if (self.current and self.current[0] == key) or any(item[0] == key for item in self.queue):
            return
        self.queue.append((key, path))
        if self.current is None:
            QTimer.singleShot(0, self._next)

    def _ensure_player(self) -> None:
        if self.player is not None:
            return
        self.player = QMediaPlayer(self)          # no QAudioOutput: silent
        self.sink = QVideoSink(self)
        self.player.setVideoSink(self.sink)
        self.sink.videoFrameChanged.connect(self._frame)
        self.player.mediaStatusChanged.connect(self._status)
        self.player.errorOccurred.connect(lambda *_: self._finish(QImage()))

    def _next(self) -> None:
        if self.current is not None or not self.queue:
            return
        self._ensure_player()
        self.current = self.queue.popleft()
        self._target = 0
        self._frames = 0
        self.timer.start(GRAB_TIMEOUT_MS)
        self.player.setSource(QUrl.fromLocalFile(self.current[1]))
        self.player.play()

    def _status(self, status) -> None:
        if self.current is None:
            return
        if status in (QMediaPlayer.MediaStatus.LoadedMedia, QMediaPlayer.MediaStatus.BufferedMedia) and not self._target:
            duration = self.player.duration()
            if duration > 3000:
                self._target = 1000
                self.player.setPosition(1000)
            else:
                self._target = -1
        elif status == QMediaPlayer.MediaStatus.InvalidMedia:
            self._finish(QImage())

    def _frame(self, frame) -> None:
        if self.current is None or not frame.isValid():
            return
        self._frames += 1
        if self._target > 0 and self.player.position() < self._target - 150 and self._frames < 90:
            return
        image = frame.toImage()
        if not image.isNull():
            self._finish(image)

    def _finish(self, image: QImage) -> None:
        if self.current is None:
            return
        key, _path = self.current
        self.current = None
        self.timer.stop()
        if self.player is not None:
            self.player.stop()
            self.player.setSource(QUrl())
        self.grabbed.emit(key, image.copy() if not image.isNull() else QImage())
        QTimer.singleShot(0, self._next)


class VideoThumbnailProvider(QObject):
    """Async, cached thumbnails keyed by ``video_media.thumb_cache_key``. ``ready(key, QImage)``; null = none."""

    ready = Signal(str, QImage)

    def __init__(self, parent: QObject | None = None, resolver=None, fetcher=None):
        super().__init__(parent)
        self.cache: dict[str, QImage] = {}
        self.failed: dict[str, str] = {}
        self.pending: set[str] = set()
        self._remote: dict[str, tuple[str, str]] = {}   # key -> (url, thumbnail_url) waiting behind a local grab
        self.resolver, self.fetcher = resolver, fetcher
        self.pool = QThreadPool(self)
        self.pool.setMaxThreadCount(3)
        self.signals = _JobSignals()
        self.signals.done.connect(self._done)
        self.grabber = FrameGrabber(self)
        self.grabber.grabbed.connect(self._grabbed)

    def image(self, key: str) -> QImage | None:
        return self.cache.get(key)

    def request(self, url: str, local_path: str = "", thumbnail_url: str = "", thumbnail_path: str = "") -> str:
        """Start loading the thumbnail of one row; returns its key ('' when the row has no media at all)."""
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
        cached = video_media.thumb_cache_path(key)
        if cached.is_file():
            self.pool.start(_DiskJob(key, cached, self.signals))
            return key
        if thumbnail_path and Path(thumbnail_path).is_file():
            image = QImage(thumbnail_path)
            if not image.isNull():
                QTimer.singleShot(0, lambda k=key, i=image: self._done(k, save_thumbnail(k, i), ""))
                return key
        remote_ok = bool(url) and not video_media.is_demo_url(url) and video_media.remote_media_enabled()
        if local:
            if remote_ok:
                self._remote[key] = (url, thumbnail_url)
            self.grabber.grab(key, local)
            return key
        if not remote_ok:
            QTimer.singleShot(0, lambda k=key: self._done(k, QImage(), "no real video source (demo row, or remote thumbnails off)"))
            return key
        self._start_remote(key, url, thumbnail_url)
        return key

    def _start_remote(self, key: str, url: str, thumbnail_url: str) -> None:
        self.pool.start(_RemoteThumbJob(key, url, thumbnail_url, self.signals, self.resolver, self.fetcher))

    def _grabbed(self, key: str, image: QImage) -> None:
        if not image.isNull():
            self._remote.pop(key, None)
            self._done(key, save_thumbnail(key, image), "")
            return
        remote = self._remote.pop(key, None)
        if remote:
            self._start_remote(key, *remote)
        else:
            self._done(key, QImage(), "no frame")

    def _done(self, key: str, image: QImage, reason: str) -> None:
        self.pending.discard(key)
        if image.isNull():
            self.failed[key] = reason or "unavailable"
        else:
            self.cache[key] = image
            self.failed.pop(key, None)
        self.ready.emit(key, image)

    def retry_failed(self) -> None:
        self.failed.clear()


_provider: VideoThumbnailProvider | None = None


def thumbnail_provider() -> VideoThumbnailProvider:
    global _provider
    if _provider is None:
        _provider = VideoThumbnailProvider()
    return _provider


class ThumbnailCell(QWidget):
    """64x44 rounded thumbnail (real frame or placeholder) with a small centred Play icon.

    A click on the Play icon emits ``playClicked``; clicks elsewhere are ignored so the table selects the row.
    """

    playClicked = Signal()
    PLAY_DIAMETER = 20

    def __init__(self, placeholder: QPixmap, parent: QWidget | None = None):
        super().__init__(parent)
        self.apply_ui_scale()
        self.setMouseTracking(True)
        self.placeholder = placeholder
        self.pixmap: QPixmap | None = None
        self.key = ""
        self._hover = False
        self.dl_state = ""          # v1.48.1 List View (mock_7): '' | downloading | queued | downloaded | failed
        self.dl_percent = 0

    def set_download_state(self, state: str, percent: int = 0) -> None:
        """v1.48.1 (mock_7): small lime ring with the % on the row thumbnail, dim ring while queued, lime check badge
        when downloaded, red ring + retry arrow when failed."""
        state = state if state in ("downloading", "queued", "downloaded", "failed") else ""
        percent = max(0, min(100, int(percent or 0)))
        if (state, percent) != (self.dl_state, self.dl_percent):
            self.dl_state, self.dl_percent = state, percent
            tips = {"downloading": f"Downloading {percent}% - click to cancel", "queued": "Queued - click to cancel",
                    "failed": "Download failed - click to retry"}
            if state in tips:
                self.setToolTip(tips[state])
            self.update()

    def apply_ui_scale(self) -> None:
        """v1.30.0: the thumbnail grows with the shared UI factor (64x44 design px)."""
        self.setFixedSize(ui_scale.px(THUMB_SIZE.width()), ui_scale.px(THUMB_SIZE.height()))

    def set_image(self, image: QImage | None) -> None:
        self.pixmap = QPixmap.fromImage(image) if image is not None and not image.isNull() else None
        self.update()

    @property
    def has_real_thumbnail(self) -> bool:
        return self.pixmap is not None

    def play_rect(self) -> QRectF:
        size = self.PLAY_DIAMETER
        return QRectF((self.width() - size) / 2, (self.height() - size) / 2, size, size)

    def _on_play(self, position) -> bool:
        return self.play_rect().adjusted(-4, -4, 4, 4).contains(QPointF(position))

    def mouseMoveEvent(self, event):
        hover = self._on_play(event.position())
        if hover != self._hover:
            self._hover = hover
            self.setCursor(QCursor(Qt.CursorShape.PointingHandCursor if hover else Qt.CursorShape.ArrowCursor))
            self.update()
        event.ignore()

    def leaveEvent(self, event):
        self._hover = False
        self.update()
        super().leaveEvent(event)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self._on_play(event.position()):
            event.accept()
            return
        event.ignore()

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self._on_play(event.position()):
            event.accept()
            self.playClicked.emit()
            return
        event.ignore()

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        rect = QRectF(self.rect())
        path = QPainterPath()
        path.addRoundedRect(rect, 6, 6)
        painter.setClipPath(path)
        # v1.30.0: keep the aspect ratio (centre crop, like CSS object-fit: cover) instead of stretching
        source = self.pixmap if self.pixmap is not None else self.placeholder
        ratio = source.devicePixelRatio() or 1.0
        crop = ui_scale.cover_source_rect(source.width() / ratio, source.height() / ratio, rect.width(), rect.height())
        painter.drawPixmap(rect, source, QRectF(crop[0] * ratio, crop[1] * ratio, crop[2] * ratio, crop[3] * ratio))
        painter.setClipping(False)
        play = self.play_rect()
        painter.setPen(QPen(QColor(255, 255, 255, 235), 1.4))
        painter.setBrush(QColor(23, 23, 23, 200 if self._hover else 150))
        painter.drawEllipse(play)
        center = play.center()
        size = play.width() * 0.2
        triangle = QPolygonF([
            QPointF(center.x() - size * 0.7, center.y() - size),
            QPointF(center.x() - size * 0.7, center.y() + size),
            QPointF(center.x() + size * 1.05, center.y()),
        ])
        painter.setPen(Qt.PenStyle.NoPen)
        if self.dl_state == "failed":       # v1.48.1: retry arrow instead of the Play triangle
            painter.setPen(QPen(QColor("#FFFFFF"), 1.6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            arc = play.adjusted(5.5, 5.5, -5.5, -5.5)
            painter.drawArc(arc, 60 * 16, 290 * 16)
            tip = QPointF(arc.center().x() + arc.width() / 2 * 0.5, arc.top() + 0.6)
            painter.drawLine(tip, tip + QPointF(-2.6, -1.6))
            painter.drawLine(tip, tip + QPointF(-1.2, 2.6))
        else:
            painter.setBrush(QColor("#D7FF59") if self._hover else QColor(255, 255, 255))
            painter.drawPolygon(triangle)
        self._paint_download(painter, play)
        painter.end()

    def _paint_download(self, painter: QPainter, play: QRectF) -> None:
        state = self.dl_state
        if not state:
            return
        ring = play.adjusted(-3.5, -3.5, 3.5, 3.5)
        if state == "downloaded":
            badge = QRectF(self.width() - 15, 2, 13, 13)
            painter.setPen(QPen(QColor("#FFFFFF"), 1.2))
            painter.setBrush(QColor("#D4F94E"))
            painter.drawEllipse(badge)
            painter.setPen(QPen(QColor("#263314"), 1.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            painter.drawLine(QPointF(badge.left() + 3.4, badge.center().y()),
                             QPointF(badge.left() + 5.6, badge.bottom() - 3.6))
            painter.drawLine(QPointF(badge.left() + 5.6, badge.bottom() - 3.6),
                             QPointF(badge.right() - 3.0, badge.top() + 3.6))
            return
        painter.setBrush(Qt.BrushStyle.NoBrush)
        pen = QPen(QColor(255, 255, 255, 95), 2.6)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        if state == "failed":
            pen.setColor(QColor("#E5484D"))
            painter.setPen(pen)
            painter.drawEllipse(ring)
            return
        painter.setPen(pen)
        painter.drawEllipse(ring)
        if state == "downloading":
            if self.dl_percent > 0:
                pen.setColor(QColor("#D4F94E"))
                painter.setPen(pen)
                painter.drawArc(ring, 90 * 16, -round(self.dl_percent * 360 * 16 / 100))
            font = QFont(self.font())
            font.setPixelSize(max(8, round(self.height() * 0.2)))
            font.setWeight(QFont.Weight.Bold)
            painter.setFont(font)
            text = f"{self.dl_percent}%"
            width = painter.fontMetrics().horizontalAdvance(text) + 6
            box = QRectF((self.width() - width) / 2, self.height() - font.pixelSize() - 3, width, font.pixelSize() + 2)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(0, 0, 0, 150))
            painter.drawRoundedRect(box, 3, 3)
            painter.setPen(QColor("#FFFFFF"))
            painter.drawText(box, Qt.AlignmentFlag.AlignCenter, text)
