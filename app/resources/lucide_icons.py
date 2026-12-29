"""Bundled Lucide icons (lucide-static 1.89.0, ISC licence: app/resources/lucide/LICENSE).

The niche taxonomy (DB ``niches.icon`` / ``sub_niches.icon``) and the Filter Creators panel name Lucide icons; their
SVG files live in ``app/resources/lucide/<name>.svg`` (text files, no binary assets). They are drawn monochrome
(``currentColor`` -> the requested colour, app stroke width) at the device pixel ratio of the screen they are shown
on. Names that are not bundled fall back to the app's own outline icons (``app.resources.icons``).
"""

from __future__ import annotations

import math
import re
from functools import lru_cache
from pathlib import Path

from PySide6.QtCore import QByteArray, QRectF, Qt
from PySide6.QtGui import QGuiApplication, QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

from app.resources import icons as app_icons

LUCIDE_DIR = Path(__file__).with_name("lucide")
STROKE_WIDTH = "1.8"   # the app's outline icons use 1.8 (Lucide default 2)


def available(name: str) -> bool:
    return bool(name) and (LUCIDE_DIR / f"{name}.svg").is_file()


@lru_cache(maxsize=512)
def svg_markup(name: str, color: str = "#171717") -> bytes | None:
    """SVG of a bundled Lucide icon, recoloured; None when the icon is not bundled."""
    path = LUCIDE_DIR / f"{name}.svg"
    if not name or not path.is_file():
        return None
    text = path.read_text(encoding="utf-8")
    text = re.sub(r"<!--.*?-->", "", text, flags=re.S)
    text = text.replace("currentColor", color)
    text = re.sub(r'stroke-width="[^"]*"', f'stroke-width="{STROKE_WIDTH}"', text, count=1)
    return text.encode("utf-8")


def screen_dpr() -> float:
    app = QGuiApplication.instance()
    screen = app.primaryScreen() if app else None
    return max(1.0, screen.devicePixelRatio()) if screen else 1.0


def _render(name: str, color: str, size: int, dpr: float) -> QPixmap:
    from app.theme import icon_color
    return _render_mapped(name, icon_color(color), size, dpr)   # v1.63.0 dark: dark strokes light; cached per colour


@lru_cache(maxsize=2048)
def _render_mapped(name: str, color: str, size: int, dpr: float) -> QPixmap:
    markup = svg_markup(name, color)
    if markup is None:
        return app_icons.pixmap(name, color, size)
    pixels = max(1, math.ceil(size * dpr))
    image = QPixmap(pixels, pixels)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    QSvgRenderer(QByteArray(markup)).render(painter, QRectF(0, 0, pixels, pixels))
    painter.end()
    image.setDevicePixelRatio(pixels / size)
    return image


def pixmap(name: str, color: str = "#171717", size: int = 18, dpr: float | None = None) -> QPixmap:
    """Lucide icon (or app icon fallback) rendered at ``dpr`` (default: the primary screen's device pixel ratio)."""
    from app import theme

    ratio = round(dpr if dpr else screen_dpr(), 2)
    result = _render(name, color, int(size), max(1.0, ratio))
    if dpr is None:
        theme.remember(result, "lucide.pixmap", name, color, int(size))   # v1.65.4: rebuilt on a live mode switch
    return result


def icon(name: str, color: str = "#171717", size: int = 18) -> QIcon:
    """QIcon with crisp pixmaps for 100 %-300 % displays (Qt picks the one matching the screen)."""
    from app import theme

    return _icon(name, color, int(size), theme.dark_now())


@lru_cache(maxsize=1024)
def _icon(name: str, color: str, size: int, dark: bool) -> QIcon:
    from app import theme

    result = QIcon()
    for ratio in (1.0, 1.25, 1.5, 2.0, 2.5, 3.0):
        result.addPixmap(_render(name, color, int(size), ratio))
    theme.remember(result, "lucide.icon", name, color, size)
    return result
