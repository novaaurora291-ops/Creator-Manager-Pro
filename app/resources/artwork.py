from functools import lru_cache

from app.ui_scale import render_scale
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QPolygonF,
    QRadialGradient,
)


_BACKGROUNDS = [
    ("#9DB0A0", "#D8C4A8"),
    ("#E6B9B2", "#F5D9C8"),
    ("#98AFC1", "#C8D6DC"),
    ("#E5A2A6", "#F4D4B8"),
    ("#7795A5", "#B9CDCC"),
    ("#D4B6A2", "#EEE1CD"),
]
_SKINS = ["#D6A078", "#E5B495", "#C98E66", "#E8B496", "#B97950", "#D8A584"]
_SHIRTS = ["#202B27", "#F0E5DB", "#25343D", "#B7444B", "#202B33", "#44514B"]


def _ellipse(painter: QPainter, x: float, y: float, w: float, h: float, color: str) -> None:
    painter.setBrush(QColor(color))
    painter.setPen(Qt.PenStyle.NoPen)
    painter.drawEllipse(QRectF(x, y, w, h))


def _draw_portrait(painter: QPainter, index: int, size: float) -> None:
    index %= len(_BACKGROUNDS)
    skin = _SKINS[index]
    female = index in (1, 3)
    dark_hair = ["#30241D", "#39261E", "#1D2020", "#41271E", "#171C20", "#3B2B22"][index]

    start, end = _BACKGROUNDS[index]
    background = QLinearGradient(0, 0, size, size)
    background.setColorAt(0, start)
    background.setColorAt(1, end)
    painter.fillRect(QRectF(0, 0, size, size), background)
    glow = QRadialGradient(size * 0.72, size * 0.18, size * 0.65)
    glow.setColorAt(0, QColor(255, 255, 255, 95))
    glow.setColorAt(1, QColor(255, 255, 255, 0))
    painter.fillRect(QRectF(0, 0, size, size), glow)

    if female:
        painter.setBrush(QColor(dark_hair))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawRoundedRect(QRectF(size * .19, size * .17, size * .63, size * .72), size * .23, size * .25)

    shirt = QPainterPath()
    shirt.moveTo(size * .05, size)
    shirt.lineTo(size * .10, size * .82)
    shirt.cubicTo(size * .17, size * .70, size * .34, size * .72, size * .42, size * .70)
    shirt.lineTo(size * .59, size * .70)
    shirt.cubicTo(size * .74, size * .71, size * .88, size * .75, size * .94, size * .85)
    shirt.lineTo(size, size)
    shirt.closeSubpath()
    painter.fillPath(shirt, QColor(_SHIRTS[index]))

    painter.setBrush(QColor(skin).darker(102))
    painter.setPen(Qt.PenStyle.NoPen)
    painter.drawRoundedRect(QRectF(size * .41, size * .58, size * .19, size * .22), size * .05, size * .05)

    _ellipse(painter, size * .245, size * .39, size * .09, size * .15, skin)
    _ellipse(painter, size * .665, size * .39, size * .09, size * .15, skin)

    face = QPainterPath()
    face.moveTo(size * .29, size * .32)
    face.cubicTo(size * .29, size * .15, size * .69, size * .13, size * .71, size * .32)
    face.lineTo(size * .69, size * .48)
    face.cubicTo(size * .66, size * .65, size * .57, size * .72, size * .50, size * .72)
    face.cubicTo(size * .40, size * .71, size * .32, size * .62, size * .30, size * .48)
    face.closeSubpath()
    skin_gradient = QLinearGradient(size * .3, size * .2, size * .72, size * .65)
    skin_gradient.setColorAt(0, QColor(skin).lighter(108))
    skin_gradient.setColorAt(1, QColor(skin).darker(104))
    painter.fillPath(face, skin_gradient)

    hair = QPainterPath()
    hair.moveTo(size * .27, size * .36)
    hair.cubicTo(size * .22, size * .13, size * .39, size * .09, size * .52, size * .11)
    hair.cubicTo(size * .72, size * .06, size * .80, size * .24, size * .72, size * .40)
    hair.lineTo(size * .67, size * .30)
    hair.cubicTo(size * .54, size * .27, size * .43, size * .20, size * .32, size * .31)
    hair.lineTo(size * .30, size * .42)
    hair.closeSubpath()
    painter.fillPath(hair, QColor(dark_hair))
    if female:
        side = QPainterPath()
        side.moveTo(size * .26, size * .25)
        side.cubicTo(size * .15, size * .42, size * .23, size * .65, size * .21, size * .82)
        side.lineTo(size * .35, size * .75)
        side.lineTo(size * .32, size * .31)
        side.closeSubpath()
        painter.fillPath(side, QColor(dark_hair))

    brow_pen = QPen(QColor(dark_hair), max(1.0, size * .018), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
    painter.setPen(brow_pen)
    painter.drawLine(QPointF(size * .365, size * .397), QPointF(size * .435, size * .386))
    painter.drawLine(QPointF(size * .565, size * .386), QPointF(size * .635, size * .397))
    _ellipse(painter, size * .39, size * .416, size * .032, size * .025, "#24211E")
    _ellipse(painter, size * .58, size * .416, size * .032, size * .025, "#24211E")

    painter.setPen(QPen(QColor(skin).darker(122), max(1.0, size * .012), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
    painter.drawLine(QPointF(size * .505, size * .43), QPointF(size * .485, size * .52))
    painter.drawLine(QPointF(size * .485, size * .52), QPointF(size * .525, size * .525))

    if not female:
        beard = QPainterPath()
        beard.moveTo(size * .32, size * .51)
        beard.cubicTo(size * .37, size * .69, size * .44, size * .70, size * .50, size * .70)
        beard.cubicTo(size * .60, size * .69, size * .66, size * .60, size * .68, size * .51)
        beard.cubicTo(size * .64, size * .63, size * .57, size * .66, size * .50, size * .66)
        beard.cubicTo(size * .40, size * .66, size * .35, size * .59, size * .32, size * .51)
        painter.fillPath(beard, QColor(dark_hair + "B8"))

    painter.setPen(QPen(QColor("#874C43"), max(1.0, size * .014), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
    painter.drawArc(QRectF(size * .43, size * .535, size * .15, size * .08), 195 * 16, 150 * 16)
    if female:
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(255, 255, 255, 210))
        painter.drawRoundedRect(QRectF(size * .455, size * .57, size * .10, size * .018), size * .008, size * .008)


@lru_cache(maxsize=128)
def avatar(index: int, size: int = 64, rounded: bool = True) -> QPixmap:
    scale = int(render_scale())  # v1.30.0: sharp on 125-300 % displays / scaled UI
    image = QPixmap(size * scale, size * scale)
    image.setDevicePixelRatio(scale)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    clip = QPainterPath()
    if rounded:
        clip.addEllipse(QRectF(0, 0, size, size))
    else:
        clip.addRoundedRect(QRectF(0, 0, size, size), size * .18, size * .18)
    painter.setClipPath(clip)
    _draw_portrait(painter, index, size)
    painter.end()
    return image


@lru_cache(maxsize=64)
def video_thumbnail(index: int, width: int = 62, height: int = 34) -> QPixmap:
    scale = int(render_scale())  # v1.30.0: sharp on 125-300 % displays / scaled UI
    image = QPixmap(width * scale, height * scale)
    image.setDevicePixelRatio(scale)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    clip = QPainterPath()
    clip.addRoundedRect(QRectF(0, 0, width, height), 5, 5)
    painter.setClipPath(clip)

    palettes = [("#293B37", "#D1B77C"), ("#793E42", "#E4B993"), ("#284C65", "#8AB8C7"), ("#7D3E27", "#D9A24C"), ("#203B50", "#72A5AD")]
    start, end = palettes[index % len(palettes)]
    gradient = QLinearGradient(0, 0, width, height)
    gradient.setColorAt(0, start)
    gradient.setColorAt(1, end)
    painter.fillRect(QRectF(0, 0, width, height), gradient)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(255, 255, 255, 35))
    painter.drawEllipse(QRectF(width * .57, -height * .28, height * 1.1, height * 1.1))
    painter.setBrush(QColor(0, 0, 0, 28))
    painter.drawRect(QRectF(0, height * .72, width, height * .28))

    painter.save()
    painter.translate(width * .19, -height * .09)
    _draw_portrait(painter, index, height * 1.12)
    painter.restore()
    painter.end()
    return image


@lru_cache(maxsize=32)
def instagram_badge(size: int = 18) -> QPixmap:
    from PySide6.QtSvg import QSvgRenderer

    from app.resources.icons import _svg

    scale = int(render_scale())  # v1.30.0: sharp on 125-300 % displays / scaled UI
    image = QPixmap(size * scale, size * scale)
    image.setDevicePixelRatio(scale)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    gradient = QLinearGradient(0, size, size, 0)
    gradient.setColorAt(0, QColor("#7853D6"))
    gradient.setColorAt(.5, QColor("#E74796"))
    gradient.setColorAt(1, QColor("#F49A52"))
    painter.setPen(QPen(QColor("#FFFFFF"), 1.6))
    painter.setBrush(gradient)
    painter.drawRoundedRect(QRectF(1, 1, size - 2, size - 2), 5, 5)
    QSvgRenderer(_svg("instagram", "#FFFFFF")).render(painter, QRectF(4, 4, size - 8, size - 8))
    painter.end()
    return image


PLATFORM_BADGE_COLORS = {"youtube": "#FF0000", "facebook": "#1877F2", "tiktok": "#121212", "": "#8A8A80"}


def platform_badge(platform: str, size: int = 18) -> QPixmap:
    """v1.37.0: the avatar's bottom-right platform badge for a key / label / alias (app.services.platforms).

    Instagram keeps the existing gradient badge; YouTube is red with a white play mark, Facebook / TikTok use their brand
    logos, and an unconfirmed platform gets a neutral grey globe - all the same size, rounding and white outline."""
    from app.services.platforms import normalize_platform

    return _platform_badge(normalize_platform(platform), size)


@lru_cache(maxsize=32)
def _platform_badge(key: str, size: int) -> QPixmap:
    if key == "instagram":
        return instagram_badge(size)
    from PySide6.QtSvg import QSvgRenderer

    from app.resources.brand_logos import brand_svg
    from app.resources.icons import _svg

    scale = int(render_scale())
    image = QPixmap(size * scale, size * scale)
    image.setDevicePixelRatio(scale)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    outer = QRectF(1, 1, size - 2, size - 2)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(PLATFORM_BADGE_COLORS.get(key, PLATFORM_BADGE_COLORS[""])))
    painter.drawRoundedRect(outer, 5, 5)
    if key in ("facebook", "tiktok"):
        clip = QPainterPath()
        clip.addRoundedRect(outer, 5, 5)
        painter.save()
        painter.setClipPath(clip)
        QSvgRenderer(brand_svg(key)).render(painter, outer)
        painter.restore()
    elif key == "youtube":
        side = size * .36
        cx, cy = size / 2 + side * .12, size / 2
        painter.setBrush(QColor("#FFFFFF"))
        painter.drawPolygon(QPolygonF([QPointF(cx - side / 2, cy - side * .58), QPointF(cx + side / 2, cy),
                                       QPointF(cx - side / 2, cy + side * .58)]))
    else:
        QSvgRenderer(_svg("globe", "#FFFFFF")).render(painter, QRectF(4, 4, size - 8, size - 8))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.setPen(QPen(QColor("#FFFFFF"), 1.6))
    painter.drawRoundedRect(outer, 5, 5)
    painter.end()
    return image
