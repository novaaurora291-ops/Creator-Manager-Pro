import re

from PySide6.QtCore import QObject, QRectF, QRunnable, Qt, QThreadPool, QUrl, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPainterPath, QPen, QPixmap, QPolygonF
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkCookieJar, QNetworkReply, QNetworkRequest
from PySide6.QtWidgets import QFrame, QPushButton


THUMB_HOSTS = (
    "instagram.com",
    "cdninstagram.com",
    "fbcdn.net",
    "tiktokcdn.com",
    "tiktokcdn-us.com",
    "ibyteimg.com",
    "ytimg.com",
    "ggpht.com",
)
THUMB_MAX_BYTES = 8 * 1024 * 1024
IG_SHORTCODE = re.compile(r"instagram\.com/(?:[A-Za-z0-9_.]+/)?(?:p|reel|reels|tv)/([A-Za-z0-9_-]{5,})")


def thumb_host_ok(url: str) -> bool:
    from urllib.parse import urlparse

    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    return parsed.scheme == "https" and any(host == domain or host.endswith("." + domain) for domain in THUMB_HOSTS)


def thumb_key(url: str) -> str:
    from urllib.parse import urlparse

    match = IG_SHORTCODE.search(url or "")
    if match:
        return "ig:" + match.group(1)
    parsed = urlparse(url or "")
    return (parsed.hostname or "") + parsed.path if parsed.hostname else ""


def thumbnail_url(url: str) -> str:
    match = IG_SHORTCODE.search(url or "")
    return f"https://www.instagram.com/p/{match.group(1)}/media/?size=l" if match else ""


def blur_image(data: bytes) -> QImage:
    image = QImage.fromData(data)
    if image.isNull():
        return QImage()
    image = image.convertToFormat(QImage.Format.Format_RGB32)
    width = 420
    height = max(1, int(image.height() * width / max(1, image.width())))
    smooth = Qt.TransformationMode.SmoothTransformation
    image = image.scaled(width, height, Qt.AspectRatioMode.IgnoreAspectRatio, smooth)
    for factor in (14, 9, 6):
        small = image.scaled(max(1, width // factor), max(1, height // factor), Qt.AspectRatioMode.IgnoreAspectRatio, smooth)
        image = small.scaled(width, height, Qt.AspectRatioMode.IgnoreAspectRatio, smooth)
    painter = QPainter(image)
    painter.fillRect(image.rect(), QColor(0, 0, 0, 70))
    painter.end()
    return image


class _BlurSignals(QObject):
    done = Signal(str, QImage)


class _BlurJob(QRunnable):
    def __init__(self, key: str, data: bytes, signals: _BlurSignals):
        super().__init__()
        self.key = key
        self.data = data
        self.signals = signals

    def run(self):
        try:
            self.signals.done.emit(self.key, blur_image(self.data))
        except Exception:
            self.signals.done.emit(self.key, QImage())


class ThumbnailLoader(QObject):
    ready = Signal(str, QImage)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.nam = QNetworkAccessManager(self)
        self.nam.setCookieJar(QNetworkCookieJar(self.nam))
        self.nam.setRedirectPolicy(QNetworkRequest.RedirectPolicy.ManualRedirectPolicy)
        self.cache: dict[str, QImage] = {}
        self.pending: set[str] = set()
        self.signals = _BlurSignals()
        self.signals.done.connect(self._blurred)

    def request(self, key: str, urls: list[str]) -> None:
        if not key:
            return
        if key in self.cache:
            self.ready.emit(key, self.cache[key])
            return
        urls = [url for url in urls if thumb_host_ok(url)]
        if key in self.pending or not urls:
            if not urls:
                self.ready.emit(key, QImage())
            return
        self.pending.add(key)
        self._get(key, urls, 0)

    def _get(self, key: str, urls: list[str], hops: int) -> None:
        request = QNetworkRequest(QUrl(urls[0]))
        request.setAttribute(QNetworkRequest.Attribute.CookieLoadControlAttribute, QNetworkRequest.LoadControl.Manual)
        request.setAttribute(QNetworkRequest.Attribute.CookieSaveControlAttribute, QNetworkRequest.LoadControl.Manual)
        request.setRawHeader(b"User-Agent", b"Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0 Safari/537.36")
        request.setRawHeader(b"Accept", b"image/avif,image/webp,image/jpeg,image/*;q=0.8")
        request.setTransferTimeout(12000)
        reply = self.nam.get(request)
        reply.downloadProgress.connect(lambda received, _total, current=reply: current.abort() if received > THUMB_MAX_BYTES else None)
        reply.finished.connect(lambda current=reply: self._finished(key, urls, hops, current))

    def _finished(self, key: str, urls: list[str], hops: int, reply: QNetworkReply) -> None:
        reply.deleteLater()
        status = reply.attribute(QNetworkRequest.Attribute.HttpStatusCodeAttribute) or 0
        target = reply.attribute(QNetworkRequest.Attribute.RedirectionTargetAttribute)
        if target is not None and 300 <= int(status) < 400 and hops < 4:
            next_url = reply.url().resolved(target).toString()
            if thumb_host_ok(next_url):
                self._get(key, [next_url] + urls[1:], hops + 1)
                return
        content_type = str(reply.header(QNetworkRequest.KnownHeaders.ContentTypeHeader) or "")
        if reply.error() == QNetworkReply.NetworkError.NoError and content_type.startswith("image/"):
            data = bytes(reply.readAll())
            if 0 < len(data) <= THUMB_MAX_BYTES:
                QThreadPool.globalInstance().start(_BlurJob(key, data, self.signals))
                return
        if len(urls) > 1:
            self._get(key, urls[1:], 0)
            return
        self.pending.discard(key)
        self.ready.emit(key, QImage())

    def _blurred(self, key: str, image: QImage) -> None:
        self.pending.discard(key)
        if not image.isNull():
            self.cache[key] = image
        self.ready.emit(key, image)


class PlayCircleButton(QPushButton):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(66, 66)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setStyleSheet("background:transparent;border:0;")
        self.setToolTip("Play Video")

    def paintEvent(self, _):
        from PySide6.QtCore import QPointF

        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(self.rect()).adjusted(3, 3, -3, -3)
        painter.setBrush(QColor(255, 255, 255, 40) if self.underMouse() else QColor(0, 0, 0, 40))
        painter.setPen(QPen(QColor(255, 255, 255), 4.5))
        painter.drawEllipse(rect)
        center = rect.center()
        size = rect.width() * 0.22
        triangle = QPolygonF([
            QPointF(center.x() - size * 0.75, center.y() - size),
            QPointF(center.x() - size * 0.75, center.y() + size),
            QPointF(center.x() + size * 1.05, center.y()),
        ])
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(255, 255, 255))
        painter.drawPolygon(triangle)
        painter.end()


class PosterBox(QFrame):
    clicked = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._thumb: QPixmap | None = None

    def set_thumbnail(self, image: QImage | None) -> None:
        self._thumb = QPixmap.fromImage(image) if image is not None and not image.isNull() else None
        self.setProperty("hasThumb", self._thumb is not None)
        self.style().unpolish(self)
        self.style().polish(self)
        self.update()

    def has_thumbnail(self) -> bool:
        return self._thumb is not None

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self.has_thumbnail():
            self.clicked.emit()
        super().mouseReleaseEvent(event)

    def paintEvent(self, event):
        if self._thumb is None:
            super().paintEvent(event)
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        rect = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        path = QPainterPath()
        path.addRoundedRect(rect, 8, 8)
        painter.setClipPath(path)
        width = self._thumb.width()
        height = self._thumb.height()
        scale = max(rect.width() / width, rect.height() / height)
        draw_width = width * scale
        draw_height = height * scale
        target = QRectF(rect.center().x() - draw_width / 2, rect.center().y() - draw_height / 2, draw_width, draw_height)
        painter.drawPixmap(target, self._thumb, QRectF(0, 0, width, height))
        painter.setClipping(False)
        painter.setPen(QPen(QColor(40, 44, 39), 2))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(path)
        painter.end()
