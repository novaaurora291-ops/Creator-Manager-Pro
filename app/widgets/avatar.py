from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPixmap
from PySide6.QtWidgets import QLabel, QWidget

from app import theme
from app.resources.artwork import avatar, platform_badge
from app.services.platforms import normalize_platform, platform_label
from app.ui_scale import cover_source_rect


class Avatar(QWidget):
    def __init__(
        self,
        size: int = 64,
        placeholder: int = 0,
        source: QPixmap | str | None = None,
        parent: QWidget | None = None,
        initials: str = "",
    ):
        super().__init__(parent)
        self._size = size
        self._placeholder = placeholder
        self._source = QPixmap()
        self.initials = (initials or "").strip()[:2].upper()   # v1.48.1: drawn instead of the generic face
        self.setFixedSize(size, size)
        if source is not None:
            self.set_image(source)

    def set_image(self, source: QPixmap | str) -> None:
        image = source if isinstance(source, QPixmap) else QPixmap(source)
        if not image.isNull():
            self._source = image
            self.update()

    def clear_image(self) -> None:
        self._source = QPixmap()
        self.update()

    def set_placeholder(self, index: int) -> None:
        self._placeholder = index
        self.update()

    @property
    def has_photo(self) -> bool:
        return not self._source.isNull()

    def paintEvent(self, event) -> None:
        if self._source.isNull() and self.initials:
            self._paint_initials()
            return
        source = self._source if not self._source.isNull() else avatar(self._placeholder, self._size)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        clip = QPainterPath()
        clip.addEllipse(QRectF(self.rect()))
        painter.setClipPath(clip)
        # v1.30.0: keep the photo's aspect ratio (centre crop, like CSS object-fit: cover) instead of stretching it
        x, y, w, h = cover_source_rect(source.width(), source.height(), self.width(), self.height())
        painter.drawPixmap(QRectF(self.rect()), source, QRectF(x, y, w, h))
        painter.end()


    def _paint_initials(self) -> None:
        """v1.48.1: no real photo -> a light lime circle with the creator's initials (never a fake face)."""
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(theme.c("#EEF8CF")))
        painter.drawEllipse(QRectF(self.rect()))
        font = QFont(self.font())
        font.setPixelSize(max(8, round(self.height() * 0.38)))
        font.setWeight(QFont.Weight.Bold)
        painter.setFont(font)
        painter.setPen(QColor(theme.c("#3F5A12")))
        painter.drawText(QRectF(self.rect()), Qt.AlignmentFlag.AlignCenter, self.initials)
        painter.end()


def initials_for(name: str) -> str:
    """'@kellyss_hair' -> 'KH', 'Fola Fash' -> 'FF', '' -> '?'."""
    words = [word for word in (name or "").replace("@", " ").replace(".", " ").replace("_", " ").replace("-", " ").split()
             if word]
    if len(words) >= 2:
        return (words[0][0] + words[1][0]).upper()
    return (words[0][:2] if words else "?").upper()


class CreatorAvatar(QWidget):
    def __init__(
        self,
        index: int,
        size: int = 66,
        source: QPixmap | str | None = None,
        parent: QWidget | None = None,
        platform: str = "",
        initials: str = "",
    ):
        super().__init__(parent)
        self.picture = Avatar(size, index, source, self, initials=initials)
        self.badge = QLabel(self)
        self.badge.setObjectName("CreatorPlatformBadge")
        self.badge.setFixedSize(22, 22)
        self.badge.move(size - 22, size - 22)
        self.platform = None
        self.set_platform(platform)
        self.setFixedSize(size + 12, size + 12)

    def set_platform(self, platform: str) -> None:
        """v1.37.0: badge of the creator's real platform (key from app.services.platforms; "" = neutral Unknown)."""
        key = normalize_platform(platform)
        if key != self.platform:
            self.platform = key
            self.badge.setPixmap(platform_badge(key, 20))
            self.badge.setToolTip(platform_label(key))

    def set_image(self, source: QPixmap | str) -> None:
        self.picture.set_image(source)
