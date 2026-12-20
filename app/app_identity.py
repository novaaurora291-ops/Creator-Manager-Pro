"""v1.59.1 (owner: the taskbar showed Python's icon): CMP's own identity on Windows.

* ``set_windows_app_id()`` - an explicit AppUserModelID for this process, set before any window exists, so Windows
  groups CMP's windows as their own app (CMP's icon on the taskbar) instead of under python.exe;
* ``app_icon()`` - the header logo (black crown on the lime rounded tile) at every taskbar / title-bar size.
"""

from __future__ import annotations

import sys

APP_USER_MODEL_ID = "NovaAurora.CreatorManagerPro"
ICON_SIZES = (16, 20, 24, 32, 40, 48, 64, 128, 256)
LIME = "#D4F94E"


def set_windows_app_id(app_id: str = APP_USER_MODEL_ID) -> bool:
    """True when Windows took the id (False on other systems or when the call failed)."""
    if sys.platform != "win32":
        return False
    try:
        import ctypes

        return ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(str(app_id)) == 0
    except Exception:  # noqa: BLE001 - only the taskbar grouping depends on it
        return False


def icon_pixmap(size: int):
    """One size of the app icon: lime rounded square + black crown (same as the header logo)."""
    from PySide6.QtCore import QRectF, Qt
    from PySide6.QtGui import QColor, QPainter, QPainterPath, QPixmap

    from app.resources.icons import pixmap

    out = QPixmap(size, size)
    out.fill(Qt.GlobalColor.transparent)
    painter = QPainter(out)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    path = QPainterPath()
    radius = size * 0.24
    path.addRoundedRect(QRectF(0, 0, size, size), radius, radius)
    painter.fillPath(path, QColor(LIME))
    crown = max(8, int(round(size * 0.62)))
    painter.drawPixmap((size - crown) // 2, (size - crown) // 2 - max(0, size // 64), pixmap("crown", "#171717", crown))
    painter.end()
    return out


def app_icon():
    from PySide6.QtGui import QIcon

    result = QIcon()
    for size in ICON_SIZES:
        result.addPixmap(icon_pixmap(size))
    return result
