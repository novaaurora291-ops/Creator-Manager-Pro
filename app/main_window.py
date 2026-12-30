import sys

from PySide6.QtCore import QPoint, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QCursor, QGuiApplication, QPainter, QPainterPath, QPen, QPixmap, QRegion
from PySide6.QtWidgets import (
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QSizeGrip,
    QStackedWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from app import theme
from app import APP_VERSION, ui_scale
from app.data.demo_mode import demo_data_enabled
from app.data.sample_data import DEMO, NAVIGATION, header_profile
from app.pages.assets import AssetsPageContainer
from app.pages.creators import CreatorsPageContainer
from app.pages.dashboard import DashboardScrollArea
from app.pages.excel_sync import ExcelSyncScrollArea
from app.pages.placeholder import PlaceholderPage
from app.pages.reports import ReportsScrollArea
from app.pages.settings import SettingsPageContainer
from app.pages.videos import VideosPageContainer
from app.resources.icons import icon
from app.splash import keep_alive as splash_keep_alive
from app.widgets.avatar import Avatar
from app.widgets.common import Card, IconButton, IconLabel, IconTile


class HeaderBar(QFrame):
    settingsRequested = Signal()
    minimizeRequested = Signal()
    maximizeRequested = Signal()
    closeRequested = Signal()

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("HeaderBar")
        self.setFixedHeight(61)
        self._drag_position = QPoint()
        self._display_mode = ""
        layout = QHBoxLayout(self)
        layout.setContentsMargins(16, 8, 9, 8)
        layout.setSpacing(10)

        self.brand = QWidget()
        brand_layout = QHBoxLayout(self.brand)
        brand_layout.setContentsMargins(0, 0, 0, 0)
        brand_layout.setSpacing(9)
        logo = IconTile("crown", 37, 22)
        logo.setProperty("onLime", True)          # v1.63.0 dark mode keeps the crown dark on its lime tile
        logo.setStyleSheet("background:#D7FF59;border:1px solid #E4EDCE;border-radius:9px;")
        brand_layout.addWidget(logo)
        self.brand_name = QLabel("Creator Manager Pro")
        self.brand_name.setObjectName("BrandName")
        brand_layout.addWidget(self.brand_name)
        self.version = QLabel(f"v{APP_VERSION}")
        self.version.setObjectName("VersionLabel")
        brand_layout.addWidget(self.version, alignment=Qt.AlignmentFlag.AlignVCenter)
        brand_layout.addStretch()
        layout.addWidget(self.brand)

        self.search = QLineEdit()
        self.search.setObjectName("SearchField")
        self.search.setPlaceholderText("Search creators, videos, assets...")
        self.search.setClearButtonEnabled(True)
        self.search.setFixedHeight(36)
        self.search.setMaximumWidth(550)
        ui_scale.set_no_scale(self.search)  # v1.30.0: sized in set_window_width with ui_scale.px()
        ui_scale.set_no_scale(self.brand)
        self.search_icon = IconLabel("search", 18, "#77776F", self.search)
        self.search_icon.move(12, 9)
        layout.addWidget(self.search, stretch=1)
        layout.addStretch()

        notifications = IconButton("bell", "Notifications", 36, 20)
        layout.addWidget(notifications)
        settings = IconButton("settings", "Settings", 36, 21)
        settings.setStyleSheet("background:transparent;border:none;")
        settings.clicked.connect(self.settingsRequested)
        layout.addWidget(settings)
        layout.addSpacing(3)

        profile = QFrame()
        profile_layout = QHBoxLayout(profile)
        profile_layout.setContentsMargins(3, 0, 3, 0)
        profile_layout.setSpacing(9)
        profile_data = header_profile()   # v1.46.2: neutral "You / This PC" unless CMP_DEMO_DATA=1
        profile_layout.addWidget(Avatar(34, profile_data["avatar"]))
        self.profile_text = QWidget()
        profile_text_layout = QVBoxLayout(self.profile_text)
        profile_text_layout.setContentsMargins(0, 0, 0, 0)
        profile_text_layout.setSpacing(0)
        name = QLabel(profile_data["name"])
        name.setObjectName("HeaderProfileName")
        name.setStyleSheet("font-size:12px;font-weight:700;")
        profile_text_layout.addWidget(name)
        role = QLabel(profile_data["role"])
        role.setObjectName("HeaderProfileRole")
        role.setStyleSheet("font-size:11px;color:#696960;")
        profile_text_layout.addWidget(role)
        profile_layout.addWidget(self.profile_text)
        layout.addWidget(profile)
        layout.addSpacing(5)

        self.minimize_button = self._window_button("minimize", "Minimize", self.minimizeRequested)
        self.maximize_button = self._window_button("maximize", "Maximize", self.maximizeRequested)
        close = self._window_button("close", "Close", self.closeRequested)
        close.setObjectName("CloseButton")
        layout.addWidget(self.minimize_button)
        layout.addWidget(self.maximize_button)
        layout.addWidget(close)
        self.set_window_width(1680)

    def _window_button(self, icon_name: str, tooltip: str, signal: Signal) -> QToolButton:
        button = QToolButton()
        button.setObjectName("WindowControl")
        button.setIcon(icon(icon_name, size=17))
        button.setIconSize(QSize(17, 17))
        button.setFixedSize(29, 29)
        button.setToolTip(tooltip)
        button.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        button.clicked.connect(signal)
        return button

    def set_window_width(self, width: int) -> None:
        width = ui_scale.design_width(width)  # v1.30.0: breakpoints in design px (the UI may be scaled)
        mode = "full" if width >= 1400 else "reduced" if width >= 1120 else "compact"
        self.profile_text.setVisible(mode == "full" or mode == "reduced" and width >= 1240)
        key = (mode, ui_scale.current_factor())
        if key == self._display_mode:
            return
        self._display_mode = key
        compact = mode == "compact"
        px = ui_scale.px
        self.brand.setFixedWidth(px(310 if mode == "full" else 260 if mode == "reduced" else 52))
        self.brand_name.setVisible(not compact)
        self.version.setVisible(mode == "full")
        self.search.setFixedHeight(px(36))
        self.search.setMinimumWidth(px(220 if mode == "full" else 170 if mode == "reduced" else 140))
        self.search.setMaximumWidth(px(550 if mode == "full" else 450 if mode == "reduced" else 400))
        self.search_icon.move(px(12), (px(36) - self.search_icon.height()) // 2)

    def set_maximized(self, maximized: bool) -> None:
        self.maximize_button.setIcon(icon("restore" if maximized else "maximize", size=17))
        self.maximize_button.setToolTip("Restore" if maximized else "Maximize")

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_position = event.globalPosition().toPoint() - self.window().frameGeometry().topLeft()
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:
        if event.buttons() & Qt.MouseButton.LeftButton and not self.window().isMaximized():
            self.window().move(event.globalPosition().toPoint() - self._drag_position)
        super().mouseMoveEvent(event)

    def mouseDoubleClickEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.maximizeRequested.emit()
        super().mouseDoubleClickEvent(event)


class StorageCard(Card):
    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("StorageCard")
        storage = DEMO["storage"]
        self.setToolTip(
            f"Demo storage: {storage['used_gb']} GB of {storage['capacity_gb']} GB ({storage['percent']}%)"
        )
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.full_content = QWidget()
        full_layout = QVBoxLayout(self.full_content)
        full_layout.setContentsMargins(13, 12, 13, 12)
        full_layout.setSpacing(12)
        top = QHBoxLayout()
        top.setSpacing(11)
        top.addWidget(IconTile("database", 39, 21))
        labels = QVBoxLayout()
        labels.setSpacing(3)
        title = QLabel("Storage Usage")
        title.setStyleSheet("font-size:13px;font-weight:700;")
        labels.addWidget(title)
        amount = QLabel(f"{storage['used_gb']} GB / {storage['capacity_gb']} GB")
        amount.setStyleSheet("font-size:12px;color:#696960;")
        labels.addWidget(amount)
        top.addLayout(labels)
        top.addStretch()
        full_layout.addLayout(top)
        bottom = QHBoxLayout()
        bottom.setSpacing(9)
        progress = QProgressBar()
        progress.setObjectName("StorageProgress")
        progress.setRange(0, 100)
        progress.setValue(storage["percent"])
        progress.setTextVisible(False)
        progress.setFixedHeight(10)
        bottom.addWidget(progress, stretch=1)
        percent = QLabel(f"{storage['percent']}%")
        percent.setStyleSheet("font-size:12px;font-weight:700;")
        bottom.addWidget(percent)
        full_layout.addLayout(bottom)
        layout.addWidget(self.full_content)

        self.compact_content = QWidget()
        compact_layout = QVBoxLayout(self.compact_content)
        compact_layout.setContentsMargins(4, 6, 4, 6)
        compact_layout.setSpacing(3)
        compact_layout.addWidget(IconTile("database", 33, 19), alignment=Qt.AlignmentFlag.AlignCenter)
        compact_percent = QLabel(f"{storage['percent']}%")
        compact_percent.setAlignment(Qt.AlignmentFlag.AlignCenter)
        compact_percent.setStyleSheet("font-size:12px;font-weight:700;")
        compact_layout.addWidget(compact_percent)
        layout.addWidget(self.compact_content)
        self.set_compact(False)

    def set_compact(self, compact: bool) -> None:
        self.full_content.setVisible(not compact)
        self.compact_content.setVisible(compact)
        self.setFixedHeight(74 if compact else 108)


class Sidebar(QFrame):
    navigationRequested = Signal(str)

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("Sidebar")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(11, 12, 11, 14)
        layout.setSpacing(4)
        self.group = QButtonGroup(self)
        self.group.setExclusive(True)
        self.buttons: dict[str, QPushButton] = {}
        self.labels: dict[str, str] = {}
        self._display_mode = ""

        for key, label, icon_name in NAVIGATION:
            if key == "settings":
                layout.addSpacing(13)
            button = QPushButton(label)
            button.setObjectName("SidebarButton")
            button.setIcon(icon(icon_name, size=23))
            button.setIconSize(QSize(23, 23))
            button.setCheckable(True)
            button.setFixedHeight(44)
            button.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
            button.setToolTip(label)
            button.clicked.connect(lambda checked=False, page=key: self.navigationRequested.emit(page))
            self.group.addButton(button)
            self.buttons[key] = button
            self.labels[key] = label
            layout.addWidget(button)
        self.buttons["dashboard"].setChecked(True)
        layout.addStretch()
        self.storage = StorageCard()
        layout.addWidget(self.storage)
        # v1.46.2 real data only: the fictional "Demo storage" bar is shown only with CMP_DEMO_DATA=1
        self.storage.setVisible(demo_data_enabled())
        ui_scale.set_no_scale(self)  # v1.30.0: width / margins set in set_window_width with ui_scale.px()
        self.set_window_width(1680)

    def set_window_width(self, width: int) -> None:
        width = ui_scale.design_width(width)  # v1.30.0: design px; nav width grows with wide windows (max 288)
        mode = "compact" if width < 1180 else "narrow" if width < 1500 else "wide"
        nav = ui_scale.nav_width(width)
        key = (mode, nav, ui_scale.current_factor())
        if key == self._display_mode:
            return
        self._display_mode = key
        compact = mode == "compact"
        px = ui_scale.px
        self.setFixedWidth(px(nav))
        self.layout().setContentsMargins(px(6 if compact else 11), px(12), px(6 if compact else 11), px(14))
        self.layout().setSpacing(px(4))
        for key, button in self.buttons.items():
            button.setText("" if compact else self.labels[key])
            button.setProperty("compact", compact)
            button.style().unpolish(button)
            button.style().polish(button)
        self.storage.set_compact(compact)

    def set_current(self, key: str) -> None:
        self.buttons[key].setChecked(True)


# --------------------------------------------------------------------------- floating window frame

WINDOW_RADIUS = 14     # rounded outer corners (px)
SHADOW_MARGIN = 28     # room around the window for the soft shadow (px)


class WindowShadow(QWidget):
    """Soft drop shadow drawn in a separate click-through window kept right behind the app.

    The main window itself stays opaque on purpose: making it translucent turns it into a
    layered window on Windows, and native WebView2 children stop painting inside those.
    This window also paints the anti-aliased rounded corners under the main window's mask,
    so the corner edges look smooth instead of stair-stepped.
    """

    def __init__(self, target: QWidget):
        super().__init__(
            None,
            Qt.WindowType.Tool
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowTransparentForInput
            | Qt.WindowType.WindowDoesNotAcceptFocus
            | Qt.WindowType.NoDropShadowWindowHint,
        )
        self.target = target
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WidgetAttribute.WA_QuitOnClose, False)
        self._cache: QPixmap | None = None
        self._cache_key: tuple | None = None

    def sync(self) -> None:
        target = self.target
        if not target.isVisible() or target.isMinimized() or target.isMaximized() or target.isFullScreen():
            self.hide()
            return
        rect = target.frameGeometry().adjusted(-SHADOW_MARGIN, -SHADOW_MARGIN, SHADOW_MARGIN, SHADOW_MARGIN)
        if self.geometry() != rect:
            self.setGeometry(rect)
        if not self.isVisible():
            self.show()
        self.stack_below_target()

    def stack_below_target(self) -> None:
        if sys.platform != "win32" or not self.isVisible():
            return
        try:
            import ctypes

            swp_flags = 0x0001 | 0x0002 | 0x0010  # SWP_NOSIZE | SWP_NOMOVE | SWP_NOACTIVATE
            ctypes.windll.user32.SetWindowPos(int(self.winId()), int(self.target.winId()), 0, 0, 0, 0, swp_flags)
        except Exception:
            pass

    def _render(self) -> QPixmap:
        ratio = self.devicePixelRatioF()
        key = (self.width(), self.height(), ratio, ui_scale.current_factor())
        if self._cache is not None and self._cache_key == key:
            return self._cache
        pixmap = QPixmap(int(self.width() * ratio), int(self.height() * ratio))
        pixmap.setDevicePixelRatio(ratio)
        pixmap.fill(Qt.GlobalColor.transparent)
        p = QPainter(pixmap)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        m = SHADOW_MARGIN
        body = QRectF(m, m, self.width() - 2 * m, self.height() - 2 * m)

        # wide, soft ambient shadow (slightly lower than the window)
        steps = 22
        for i in range(steps, 0, -1):
            alpha = 6.4 * (1 - i / (steps + 1)) ** 1.7
            p.setBrush(QColor(20, 24, 12, max(1, round(alpha))))
            offset = 6 * i / steps
            p.drawRoundedRect(body.adjusted(-i, -i + offset, i, i + offset), WINDOW_RADIUS + i, WINDOW_RADIUS + i)
        # tight contact shadow
        p.setBrush(QColor(20, 24, 12, 22))
        p.drawRoundedRect(body.adjusted(-1, 0, 1, 2), WINDOW_RADIUS + 1, WINDOW_RADIUS + 1)

        # smooth corner fill under the main window's mask (header white, body cream)
        shape = QPainterPath()
        shape.addRoundedRect(body, WINDOW_RADIUS, WINDOW_RADIUS)
        p.save()
        p.setClipPath(shape)
        p.fillRect(body, QColor(theme.c("#F7F6F0")))
        p.fillRect(QRectF(body.left(), body.top(), body.width(), ui_scale.px(61)), QColor(theme.c("#FFFFFF")))
        p.restore()
        # hairline edge
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor(0, 0, 0, 30), 1))
        p.drawRoundedRect(body.adjusted(-0.5, -0.5, 0.5, 0.5), WINDOW_RADIUS + 0.5, WINDOW_RADIUS + 0.5)
        p.end()
        self._cache, self._cache_key = pixmap, key
        return pixmap

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Source)
        p.drawPixmap(0, 0, self._render())
        p.end()


class MainWindow(QMainWindow):
    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setWindowTitle("Creator Manager Pro")
        self.setWindowFlags(Qt.WindowType.Window | Qt.WindowType.FramelessWindowHint)
        # v1.41.0: the default design size is also the minimum (capped to the screen, see _apply_minimum_size)
        self._apply_minimum_size()
        self.resize(*ui_scale.minimum_window_size(self._available_size()))
        screen = self.screen() or QGuiApplication.primaryScreen()
        if screen is not None:   # centred in the available area, so it never starts partly off-screen
            area = screen.availableGeometry()
            self.move(area.x() + max(0, (area.width() - self.width()) // 2),
                      area.y() + max(0, (area.height() - self.height()) // 2))

        root = QWidget()
        root.setObjectName("AppRoot")
        self.setCentralWidget(root)
        outer = QVBoxLayout(root)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        self.header = HeaderBar()
        outer.addWidget(self.header)
        self.header.minimizeRequested.connect(self.showMinimized)
        self.header.maximizeRequested.connect(self.toggle_maximized)
        self.header.closeRequested.connect(self.close)
        self.header.settingsRequested.connect(lambda: self.navigate("settings"))

        body = QHBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)
        self.sidebar = Sidebar()
        body.addWidget(self.sidebar)
        self.stack = QStackedWidget()
        self.pages: dict[str, int] = {}
        for key, label, icon_name in NAVIGATION:
            if key == "dashboard":
                page = DashboardScrollArea()
                page.page.navigateRequested.connect(self.navigate)
            elif key == "creators":
                page = CreatorsPageContainer()
                page.page.navigateRequested.connect(self.navigate)
            elif key == "videos":
                page = VideosPageContainer()
            elif key == "assets":
                page = AssetsPageContainer()
            elif key == "settings":
                page = SettingsPageContainer()
            elif key == "excel":
                page = ExcelSyncScrollArea()
            elif key == "reports":
                page = ReportsScrollArea()
                page.page.navigateRequested.connect(self.navigate)
            else:
                page = PlaceholderPage(label, icon_name)
            self.pages[key] = self.stack.addWidget(page)
            splash_keep_alive()   # v1.43.1: no "Not Responding" ghost / busy cursor over the splash while pages build
            if key == "creators":
                self.creators_page = page.page
            elif key == "assets":
                self.assets_page = page.page
            elif key == "videos":
                self.videos_page = page.page
            elif key == "reports":
                self.reports_page = page.page
                # v1.41.0: Reports > Top 5 Videos > Link -> the video in Video Manager (in-app, never the browser)
                page.page.openVideoRequested.connect(self.open_video)
        body.addWidget(self.stack, stretch=1)
        splash_keep_alive()
        # v1.31.0: My Assets > Asset Details > Linked Creators avatar / @handle opens that creator in Creators
        if getattr(self, "assets_page", None) is not None and getattr(self, "creators_page", None) is not None:
            self.assets_page.openCreatorRequested.connect(self.open_creator_profile)
            # v1.47.0 Quick Link added a creator: Creators lists it at once
            self.assets_page.creatorAdded.connect(lambda _handle: self.creators_page.reload_creators())
        # v1.55.0 Creators > "Download new" -> Video Manager download queue; download progress refreshes the marks
        if getattr(self, "creators_page", None) is not None and getattr(self, "videos_page", None) is not None:
            self.creators_page.downloadUrlsRequested.connect(self.download_creator_urls)
            self.creators_page.markUploadedRequested.connect(self.videos_page.mark_uploaded_by_key)   # v1.58.0
            self.creators_page.markAssetsUploadedRequested.connect(                                   # v1.60.0
                lambda key, assets: self.videos_page.mark_uploaded_by_key(key, assets))
            self.creators_page.markOnlyRequested.connect(                                             # v1.59.2
                lambda handle, platform, url, on: self.videos_page.mark_uploaded_online(url, handle, platform, on))
            self.creators_page.musicFromPageRequested.connect(self.music_from_creator_page)            # v1.65.7
            queue = self.videos_page.download_queue
            queue.jobStarted.connect(lambda *_args: self.creators_page.library_changed(len(queue.jobs)))
            queue.jobFinished.connect(lambda *_args: self.creators_page.library_changed(len(queue.jobs)))
        outer.addLayout(body, stretch=1)
        self.sidebar.navigationRequested.connect(self.navigate)

        self.resize_grip = QSizeGrip(self)
        self.resize_grip.setFixedSize(15, 15)
        self.resize_grip.setToolTip("Resize window")
        self.resize_grip.raise_()
        self.header.set_window_width(self.width())
        self.sidebar.set_window_width(self.width())

        self.window_shadow = WindowShadow(self)
        self._apply_window_shape()
        ui_scale.set_no_scale(self.window_shadow, "all")
        scaler = ui_scale.scaler()
        if scaler is not None:
            # v1.30.0: header, left nav and every page carry the scaled QSS themselves (hidden pages restyle when shown)
            for scope in (self.header, self.sidebar, *(self.stack.widget(i) for i in range(self.stack.count()))):
                scaler.register_scope(scope)
            scaler.changed.connect(self._on_ui_scale_changed)

    # ----- v1.41.0 minimum size = the default design size (1680 x 960), capped to the screen's available area
    def _available_size(self) -> tuple[int, int] | None:
        screen = self.screen() or QGuiApplication.primaryScreen()
        if screen is None:
            return None
        area = screen.availableGeometry()
        return area.width(), area.height()

    def _apply_minimum_size(self, *_args) -> None:
        width, height = ui_scale.minimum_window_size(self._available_size())
        if (self.minimumWidth(), self.minimumHeight()) != (width, height):
            self.setMinimumSize(width, height)

    def _on_ui_scale_changed(self, _factor: float) -> None:
        """v1.30.0: the shared UI factor changed - re-run every responsive layout with the new design widths."""
        self.header.set_window_width(self.width())
        self.sidebar.set_window_width(self.width())
        for index in range(self.stack.count()):
            container = self.stack.widget(index)
            page = getattr(container, "page", container)
            relayout = getattr(page, "apply_ui_scale", None) or getattr(page, "_apply_layout", None)
            if relayout is None:
                continue
            try:
                relayout(page.width())
            except TypeError:
                relayout()

    # ----- floating window frame (rounded corners + soft shadow)
    def _apply_window_shape(self) -> None:
        if self.isMaximized() or self.isFullScreen():
            self.clearMask()
            return
        path = QPainterPath()
        path.addRoundedRect(QRectF(self.rect()), WINDOW_RADIUS, WINDOW_RADIUS)
        self.setMask(QRegion(path.toFillPolygon().toPolygon()))

    def _sync_frame(self) -> None:
        self._apply_window_shape()
        self.window_shadow.sync()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        handle = self.windowHandle()
        if handle is not None and not getattr(self, "_screen_hooked", False):
            self._screen_hooked = True   # another monitor / DPI: re-cap the minimum to that screen
            handle.screenChanged.connect(self._apply_minimum_size)
        self._apply_minimum_size()
        QTimer.singleShot(0, self._sync_frame)

    def hideEvent(self, event) -> None:
        super().hideEvent(event)
        self.window_shadow.hide()

    def moveEvent(self, event) -> None:
        super().moveEvent(event)
        self.window_shadow.sync()

    def closeEvent(self, event) -> None:
        super().closeEvent(event)
        if event.isAccepted():
            self.window_shadow.close()

    def music_from_creator_page(self, handle: str, platform: str, url: str, key: str, act: str) -> str:
        """v1.65.7 creator page reel menu -> Video Manager (Music Swap queue / review / restore / play / open)."""
        message = self.videos_page.music_from_page(url, key, act, handle, platform)
        if act == "vm" and message == "":
            self.navigate("videos")
            return ""
        marks = self.creators_page.profile_browser.marks
        if message:
            marks.note(message)
        marks.invalidate_library()
        return message

    def navigate(self, key: str) -> None:
        if key == "downloader":
            key = "videos"
        if key not in self.pages:
            return
        self.stack.setCurrentIndex(self.pages[key])
        self.sidebar.set_current(key)

    def open_creator_profile(self, handle: str) -> bool:
        """Switch to Creators, select `handle` (its grid page, card scrolled into view, Creator Details open) and open
        its Creator Page in the centre area (v1.46.1; v1.31.0 stopped at the details). Unknown handle (e.g. a demo
        asset's creator that was never saved) -> short notice, the user stays on My Assets."""
        page = getattr(self, "creators_page", None)
        if page is None:
            return False
        if page.find_creator(handle) is None:
            QMessageBox.information(self, "Creator not found",
                                    f"{handle} is not saved in Creators yet, so there is no profile to open.")
            return False
        self.navigate("creators")
        return page.show_creator_page(handle)

    def download_creator_urls(self, handle: str, platform: str, urls: list, resolution: str = "",
                              force: bool = False) -> int:
        """v1.55.0 Creator Details "Download new" / hover download on the creator page -> Video Manager queue."""
        page = getattr(self, "videos_page", None)
        if page is None:
            return 0
        count = page.download_urls(handle, platform, urls, resolution, force)
        self.creators_page.library_changed(len(page.download_queue.jobs))
        return count

    def open_video(self, saved_id: int) -> bool:
        """Switch to Video Manager and show the saved video there (selected, details open, playing in-app)."""
        page = getattr(self, "videos_page", None)
        if page is None:
            return False
        self.navigate("videos")
        if not page.show_saved_video(saved_id):
            QMessageBox.information(self, "Video not found", "This video is no longer saved in Video Manager.")
            return False
        return True

    def toggle_maximized(self) -> None:
        if self.isMaximized():
            self.showNormal()
        else:
            self.showMaximized()
        self.header.set_maximized(self.isMaximized())

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self.resize_grip.move(self.width() - 15, self.height() - 15)
        self.resize_grip.raise_()
        self.header.set_window_width(self.width())
        self.sidebar.set_window_width(self.width())
        # v1.34.0: "Auto (fits window)" follows the window width AND height (debounced), see ui_scale.scale_factor
        ui_scale.notify_window_size(self.width(), self.height(), self.devicePixelRatioF())
        if hasattr(self, "window_shadow"):
            self._sync_frame()

    def changeEvent(self, event) -> None:
        super().changeEvent(event)
        if event.type() == event.Type.WindowStateChange:
            self.header.set_maximized(self.isMaximized())
            if hasattr(self, "window_shadow"):
                QTimer.singleShot(0, self._sync_frame)
        elif event.type() == event.Type.ActivationChange and hasattr(self, "window_shadow"):
            self.window_shadow.stack_below_target()
