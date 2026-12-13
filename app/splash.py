"""v1.43.0 startup splash (design "B"): frameless rounded card shown while the main window is being built.

Lime illustration panel on the left (``app/resources/splash_illustration.png``, transparent line art), white panel on
the right with the crown logo, name, tagline, a thin progress bar, a status line and the version. ``main.py`` shows it
before the heavy imports, calls :meth:`StartupSplash.step` at each real startup stage and :meth:`StartupSplash.finish`
once the main window is shown. Only PySide6 is imported at module level so it can paint immediately.

Skipped (a no-op :class:`NullSplash` is returned) when ``CMP_NO_SPLASH=1``, under ``QT_QPA_PLATFORM=offscreen`` or
inside a test run, see :func:`splash_enabled`.
"""
from __future__ import annotations

import os
import sys
import time
from pathlib import Path

from PySide6.QtCore import QEventLoop, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QGuiApplication, QPainter, QPainterPath, QPixmap
from PySide6.QtWidgets import QApplication, QLabel, QProgressBar, QVBoxLayout, QWidget

from app import APP_VERSION

ILLUSTRATION = Path(__file__).parent / "resources" / "splash_illustration.png"
THEME_QSS = Path(__file__).parent / "styles" / "theme.qss"
CARD_WIDTH, CARD_HEIGHT, CARD_RADIUS = 660, 390, 20
SHADOW = 22                       # transparent margin around the card for the soft shadow
LEFT_RATIO = 0.40
LIME = QColor("#D7FF59")          # theme accent (header logo tile)
MIN_VISIBLE_SECONDS = 0.8
_ACTIVE: "StartupSplash | None" = None   # the splash on screen, if any (see keep_alive)
_last_peek = 0.0


def splash_enabled() -> bool:
    if os.environ.get("CMP_NO_SPLASH", "").strip().lower() in ("1", "true", "yes", "on"):
        return False
    if os.environ.get("QT_QPA_PLATFORM", "").strip().lower() in ("offscreen", "minimal"):
        return False
    return not any(name in sys.modules for name in ("unittest", "pytest"))


def splash_stylesheet() -> str:
    """The splash block of theme.qss (between the ``splash:start`` / ``splash:end`` markers). The splash is shown
    before the app stylesheet is installed, so it applies its own rules from the same file."""
    try:
        text = THEME_QSS.read_text(encoding="utf-8")
    except OSError:
        return ""
    start, end = text.find("/* splash:start"), text.find("/* splash:end")
    return text[start:end] if 0 <= start < end else ""


def keep_alive() -> None:
    """v1.43.1: called between the heavy MainWindow build steps while the splash is up. Peeks the Windows message queue
    (PM_NOREMOVE: nothing is removed or dispatched, no Qt event runs) so Windows never flags the app "Not Responding".
    The MainWindow build can take several seconds with no event loop; after ~5 s Windows used to replace the splash with
    a "Not Responding" ghost window that shows the busy (wait) cursor. No-op without a splash or off Windows."""
    global _last_peek
    if _ACTIVE is None or sys.platform != "win32":
        return
    now = time.monotonic()
    if now - _last_peek < 0.05:
        return
    _last_peek = now
    try:
        import ctypes
        from ctypes import wintypes
        msg = wintypes.MSG()
        ctypes.windll.user32.PeekMessageW(ctypes.byref(msg), None, 0, 0, 0)   # 0 = PM_NOREMOVE
    except Exception:  # noqa: BLE001 - never stop the app from starting
        pass


class NullSplash:
    """Stand-in when the splash is skipped: same API, does nothing."""

    def step(self, percent: int, status: str) -> None:
        pass

    def finish(self, window: QWidget | None = None) -> None:
        pass


class StartupSplash(QWidget):
    def __init__(self) -> None:
        super().__init__(None, Qt.WindowType.SplashScreen | Qt.WindowType.FramelessWindowHint
                         | Qt.WindowType.WindowStaysOnTopHint)
        self.setObjectName("StartupSplash")
        self.setWindowTitle("Creator Manager Pro")
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        # v1.43.1: normal arrow over the splash, never the Windows busy / app-starting cursor
        self.setCursor(Qt.CursorShape.ArrowCursor)
        self.setFixedSize(CARD_WIDTH + 2 * SHADOW, CARD_HEIGHT + 2 * SHADOW)
        self.setStyleSheet(splash_stylesheet())
        self._shown_at: float | None = None
        self._illustration = QPixmap(str(ILLUSTRATION))

        left = int(CARD_WIDTH * LEFT_RATIO)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(SHADOW + left + 44, SHADOW + 52, SHADOW + 44, SHADOW + 34)
        layout.setSpacing(0)

        self.logo = QLabel(self)
        self.logo.setObjectName("SplashLogo")
        self.logo.setFixedSize(58, 58)
        self.logo.setAlignment(Qt.AlignmentFlag.AlignCenter)
        try:
            from app.resources.icons import pixmap
            self.logo.setPixmap(pixmap("crown", "#171717", 30))
        except Exception:  # noqa: BLE001 - the splash must never stop the app from starting
            pass
        layout.addWidget(self.logo, alignment=Qt.AlignmentFlag.AlignLeft)
        layout.addSpacing(26)
        self.title = QLabel("Creator Manager Pro", self)
        self.title.setObjectName("SplashTitle")
        layout.addWidget(self.title)
        layout.addSpacing(8)
        self.tagline = QLabel("Manage creators, videos & assets", self)
        self.tagline.setObjectName("SplashTagline")
        layout.addWidget(self.tagline)
        layout.addSpacing(34)
        self.progress = QProgressBar(self)
        self.progress.setObjectName("SplashProgress")
        self.progress.setRange(0, 100)
        self.progress.setValue(0)
        self.progress.setTextVisible(False)
        self.progress.setFixedHeight(8)
        layout.addWidget(self.progress)
        layout.addSpacing(12)
        self.status = QLabel("Starting…", self)
        self.status.setObjectName("SplashStatus")
        layout.addWidget(self.status)
        layout.addStretch(1)
        self.version = QLabel(f"v{APP_VERSION}", self)
        self.version.setObjectName("SplashVersion")
        layout.addWidget(self.version)

    # -- placement / painting -------------------------------------------------------------------------------------
    def center_on_screen(self) -> None:
        """Centre on the available area of the primary screen, where MainWindow opens (it centres itself there)."""
        screen = QGuiApplication.primaryScreen()
        if screen is None:
            return
        area = screen.availableGeometry()
        self.move(area.x() + (area.width() - self.width()) // 2, area.y() + (area.height() - self.height()) // 2)

    def paintEvent(self, event) -> None:  # noqa: N802 - Qt API
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        card = QRectF(SHADOW, SHADOW, CARD_WIDTH, CARD_HEIGHT)
        painter.setPen(Qt.PenStyle.NoPen)
        for i in range(SHADOW, 0, -2):   # soft shadow, slightly offset down
            alpha = int(7 * (1 - i / SHADOW) ** 2) + 1
            painter.setBrush(QColor(0, 0, 0, alpha))
            painter.drawRoundedRect(card.adjusted(-i, -i + 4, i, i + 4), CARD_RADIUS + i, CARD_RADIUS + i)
        path = QPainterPath()
        path.addRoundedRect(card, CARD_RADIUS, CARD_RADIUS)
        painter.setClipPath(path)
        painter.fillRect(card, QColor("#FFFFFF"))
        panel = QRectF(card.x(), card.y(), int(CARD_WIDTH * LEFT_RATIO), CARD_HEIGHT)
        painter.fillRect(panel, LIME)
        if not self._illustration.isNull():
            ratio = self.devicePixelRatioF() or 1.0
            target_w = panel.width() * 0.80
            target_h = target_w * self._illustration.height() / max(1, self._illustration.width())
            art = self._illustration.scaled(int(target_w * ratio), int(target_h * ratio),
                                            Qt.AspectRatioMode.KeepAspectRatio,
                                            Qt.TransformationMode.SmoothTransformation)
            art.setDevicePixelRatio(ratio)
            w, h = art.width() / ratio, art.height() / ratio
            painter.drawPixmap(QRectF(panel.center().x() - w / 2, panel.center().y() - h / 2, w, h), art,
                               QRectF(art.rect()))
        painter.end()

    # -- API ---------------------------------------------------------------------------------------------------------
    def present(self) -> None:
        global _ACTIVE
        _ACTIVE = self
        self.center_on_screen()
        self.show()
        self.raise_()
        self._shown_at = time.monotonic()
        QApplication.processEvents()

    def step(self, percent: int, status: str) -> None:
        """Advance to a startup stage and repaint right away (the event loop is not running yet)."""
        self.progress.setValue(max(self.progress.value(), min(100, int(percent))))
        self.status.setText(status)
        self.repaint()
        QApplication.processEvents()

    def finish(self, window: QWidget | None = None) -> None:
        """Close once ``window`` is up; keeps the splash on screen for at least MIN_VISIBLE_SECONDS in total."""
        global _ACTIVE
        if _ACTIVE is self:
            _ACTIVE = None
        if self._shown_at is not None and not os.environ.get("CMP_SPLASH_NO_WAIT"):
            remaining = MIN_VISIBLE_SECONDS - (time.monotonic() - self._shown_at)
            if remaining > 0:
                loop = QEventLoop()
                QTimer.singleShot(int(remaining * 1000), loop.quit)
                loop.exec()
        self.close()
        if window is not None:
            window.raise_()
            window.activateWindow()


def start_splash(force: bool = False) -> StartupSplash | NullSplash:
    """Show the splash now (``force`` ignores the skip rules, for tests). Never raises: on any error a NullSplash."""
    if not force and not splash_enabled():
        return NullSplash()
    try:
        splash = StartupSplash()
        splash.present()
        return splash
    except Exception:  # noqa: BLE001
        return NullSplash()
