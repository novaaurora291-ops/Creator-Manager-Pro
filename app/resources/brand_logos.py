"""Full-colour platform brand logos (Instagram, TikTok, YouTube, Facebook) as inline SVG, drawn crisp at any size.

Code-drawn like the rest of `app/resources` (no binary assets). Use `brand_pixmap(key, size)` or `BrandLogo`.
"""

from functools import lru_cache

from PySide6.QtCore import QByteArray, QRectF, Qt
from PySide6.QtGui import QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QLabel, QWidget

_TIKTOK_NOTE = (
    "M12.53.02c1.31-.02 2.61-.01 3.91-.02.08 1.53.63 3.09 1.75 4.17 1.12 1.11 2.7 1.62 4.24 1.79v4.03"
    "c-1.44-.05-2.89-.35-4.2-.97-.57-.26-1.1-.59-1.62-.93-.01 2.92.01 5.84-.02 8.75-.08 1.4-.54 2.79-1.35 3.94"
    "-1.31 1.92-3.58 3.17-5.91 3.21-1.43.08-2.86-.31-4.08-1.03-2.02-1.19-3.44-3.37-3.65-5.71-.02-.5-.03-1-.01-1.49"
    ".18-1.9 1.12-3.72 2.58-4.96 1.66-1.44 3.98-2.13 6.15-1.72.02 1.48-.04 2.96-.04 4.44-.99-.32-2.15-.23-3.02.37"
    "-.63.41-1.11 1.04-1.36 1.75-.21.51-.15 1.07-.14 1.61.24 1.64 1.82 3.02 3.5 2.87 1.12-.01 2.19-.66 2.77-1.61"
    ".19-.33.4-.67.41-1.06.1-1.79.06-3.57.07-5.36.01-4.03-.01-8.05.02-12.07Z"
)

_SVG = {
    "instagram": (
        '<defs><radialGradient id="g" cx="0.3" cy="1.07" r="1.3">'
        '<stop offset="0" stop-color="#FFDD55"/><stop offset="0.1" stop-color="#FFDD55"/>'
        '<stop offset="0.5" stop-color="#FF543E"/><stop offset="1" stop-color="#C837AB"/></radialGradient>'
        '<linearGradient id="b" x1="0" y1="0" x2="0.4" y2="0.6"><stop offset="0" stop-color="#3771C8"/>'
        '<stop offset="1" stop-color="#6600FF" stop-opacity="0"/></linearGradient></defs>'
        '<rect x="0" y="0" width="48" height="48" rx="12" fill="url(#g)"/>'
        '<rect x="0" y="0" width="48" height="48" rx="12" fill="url(#b)" fill-opacity="0.6"/>'
        '<rect x="11" y="11" width="26" height="26" rx="8" fill="none" stroke="#FFFFFF" stroke-width="3.2"/>'
        '<circle cx="24" cy="24" r="6.4" fill="none" stroke="#FFFFFF" stroke-width="3.2"/>'
        '<circle cx="31.6" cy="16.4" r="2" fill="#FFFFFF"/>'
    ),
    "tiktok": (
        '<rect x="0" y="0" width="48" height="48" rx="12" fill="#121212"/>'
        '<g transform="translate(11.2 10.4) scale(1.06)">'
        f'<path d="{_TIKTOK_NOTE}" fill="#25F4EE" transform="translate(-0.9 -0.7)"/>'
        f'<path d="{_TIKTOK_NOTE}" fill="#FE2C55" transform="translate(0.9 0.7)"/>'
        f'<path d="{_TIKTOK_NOTE}" fill="#FFFFFF"/></g>'
    ),
    "youtube": (
        '<path d="M46 14.2a6 6 0 0 0-4.2-4.3C38.1 9 24 9 24 9s-14.1 0-17.8 1A6 6 0 0 0 2 14.2 63 63 0 0 0 1 24'
        'a63 63 0 0 0 1 9.8 6 6 0 0 0 4.2 4.2C9.9 39 24 39 24 39s14.1 0 17.8-1a6 6 0 0 0 4.2-4.2A63 63 0 0 0 47 24'
        'a63 63 0 0 0-1-9.8Z" fill="#FF0000"/>'
        '<path d="m19.4 30.4 11.8-6.4-11.8-6.4Z" fill="#FFFFFF"/>'
    ),
    "facebook": (
        '<rect x="0" y="0" width="48" height="48" rx="12" fill="#1877F2"/>'
        '<path d="M33.2 48V30.6h5.8l.9-6.8h-6.7v-4.3c0-2 .6-3.3 3.4-3.3h3.6v-6a48 48 0 0 0-5.2-.3c-5.2 0-8.7 3.2-8.7 9'
        'v5h-5.8v6.8h5.8V48Z" fill="#FFFFFF"/>'
    ),
}


def brand_svg(key: str) -> QByteArray:
    body = _SVG[key]
    return QByteArray(
        ('<svg xmlns="http://www.w3.org/2000/svg" width="48" height="48" viewBox="0 0 48 48">' + body + "</svg>").encode()
    )


def has_brand(key: str) -> bool:
    return key in _SVG


@lru_cache(maxsize=32)
def brand_pixmap(key: str, size: int = 44) -> QPixmap:
    scale = 3
    image = QPixmap(size * scale, size * scale)
    image.setDevicePixelRatio(scale)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    QSvgRenderer(brand_svg(key)).render(painter, QRectF(0, 0, size, size))
    painter.end()
    return image


class BrandLogo(QLabel):
    def __init__(self, key: str, size: int = 44, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("BrandLogo")
        self.setFixedSize(size, size)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setStyleSheet("background: transparent;")
        self.setPixmap(brand_pixmap(key, size))
