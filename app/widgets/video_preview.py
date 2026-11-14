import json

from PySide6.QtCore import QPoint, QRect, QSize, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QCursor, QDesktopServices
from PySide6.QtWebView import QWebView
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QSizePolicy,
    QStackedWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from app.instagram_session import instagram_session
from app.resources.icons import icon
from app.widgets.reel_thumbnail import PlayCircleButton, PosterBox, ThumbnailLoader, thumb_key, thumbnail_url


def _valid_reel_url(url: QUrl) -> bool:
    host = url.host().lower()
    path = url.path().rstrip("/").split("/")
    return (
        url.isValid()
        and url.scheme().lower() == "https"
        and host in ("instagram.com", "www.instagram.com")
        and len(path) == 3
        and path[1] in ("reel", "reels")
        and bool(path[2])
        and not url.userInfo()
    )


class VideoPreview(QFrame):
    playRequested = Signal()

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("VideoPreview")
        self.setMinimumWidth(0)
        self.setFixedHeight(280)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self._can_play = False
        self._thumb_key = ""
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        self.poster = PosterBox()
        self.poster.setObjectName("VideoPosterBox")
        self.poster.clicked.connect(self._play)
        poster_layout = QVBoxLayout(self.poster)
        poster_layout.setContentsMargins(12, 16, 12, 14)
        poster_layout.addStretch()
        self.play_button = PlayCircleButton(self.poster)
        self.play_button.clicked.connect(self._play)
        poster_layout.addWidget(self.play_button, alignment=Qt.AlignmentFlag.AlignHCenter)
        self.title = QLabel("Play Video")
        self.title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.title.setStyleSheet("color:#FFFFFF;font-size:18px;font-weight:700;background:transparent;")
        self.title.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        poster_layout.addWidget(self.title)
        self.hint = QLabel("Opens the Reel in a large 9:16 phone frame")
        self.hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.hint.setWordWrap(True)
        self.hint.setStyleSheet("color:#F2F2F2;font-size:11px;background:transparent;")
        self.hint.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        poster_layout.addWidget(self.hint)
        poster_layout.addStretch()
        layout.addWidget(self.poster)
        self.thumbnails = ThumbnailLoader(self)
        self.thumbnails.ready.connect(self._thumbnail_ready)

    def clear(self) -> None:
        self._can_play = False
        self._thumb_key = ""
        self.play_button.setEnabled(False)
        self.poster.set_thumbnail(None)
        self.hint.setText("Select a video to preview")

    def _play(self) -> None:
        if self._can_play:
            self.playRequested.emit()

    def set_video(self, platform: str, url: str, _duration: str) -> None:
        selected_url = QUrl(url.strip())
        self._can_play = platform.strip().lower() == "instagram" and _valid_reel_url(selected_url)
        self.play_button.setEnabled(self._can_play)
        self._thumb_key = thumb_key(url) if self._can_play else ""
        self.poster.set_thumbnail(None)
        self.hint.setText("Loading blurred preview…" if self._thumb_key else "Preview unavailable — Play opens the Reel")
        if self._thumb_key:
            cached = self.thumbnails.cache.get(self._thumb_key)
            if cached is not None:
                self._thumbnail_ready(self._thumb_key, cached)
            else:
                self.thumbnails.request(self._thumb_key, [thumbnail_url(url)])

    def _thumbnail_ready(self, key: str, image) -> None:
        if key != self._thumb_key:
            return
        has_thumbnail = image is not None and not image.isNull()
        self.poster.set_thumbnail(image if has_thumbnail else None)
        self.hint.setText(
            "Opens the Reel in a large 9:16 phone frame"
            if has_thumbnail
            else "Preview unavailable — Play opens the Reel"
        )


_PAGE_STATE_JS = r"""
(() => {
    const videos = Array.from(document.querySelectorAll('video'));
    const video = videos.find(item => !item.paused) || videos.find(item => {
        const bounds = item.getBoundingClientRect();
        return bounds.width > 0 && bounds.height > 0 && bounds.bottom > 0 && bounds.top < innerHeight;
    }) || videos[0];
    const text = (document.body && document.body.innerText || '').slice(0, 30000).toLowerCase();
    const path = location.pathname.toLowerCase();
    const cookieNames = document.cookie.split(';').map(item => item.trim().split('=', 1)[0]);
    return JSON.stringify({
        hasVideo: Boolean(video),
        paused: video ? video.paused : true,
        muted: video ? video.muted : false,
        mediaError: video && video.error ? video.error.code : 0,
        loginPage: path.includes('/accounts/login') || path.includes('/challenge/'),
        loginWall: text.includes('never miss a post from') ||
            (text.includes('log in') && text.includes('sign up') && !video),
        sessionCookie: cookieNames.includes('sessionid') || cookieNames.includes('ds_user_id'),
        unavailable: text.includes("sorry, this page isn't available") ||
            text.includes('the link you followed may be broken') || text.includes('page not found')
    });
})()
"""


class FocusVideoPreview(QFrame):
    showDetailsRequested = Signal()

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("DetailsCard")
        self.session = instagram_session()
        # ROOT CAUSE FIX: QWebView is NOT created here. Its WebView2 controller
        # is created asynchronously against the QWebView HWND; if that HWND is
        # hidden/off-screen at that moment (hidden stacked page, parked surface)
        # WebView2 never paints, and Qt's plugin never calls put_IsVisible() to
        # recover. The browser is created on the first Play, already on screen.
        self.browser: QWebView | None = None
        # FIX: the native container is created lazily on the first Play, when
        # this widget is inside the real visible top-level window. Creating it
        # in __init__ made self.window() == VideosPage (no parent yet, and a
        # hidden QStackedWidget page at startup), so WebView2 was bound to a
        # hidden HWND and never repainted.
        self._root: QWidget | None = None
        self.browser_container: QWidget | None = None
        self._active = False
        self._closing = False
        self._failed = False
        self._fit_pending = False
        self._play_when_ready = False
        self._generation = 0
        self._url = QUrl()

        outer = QVBoxLayout(self)
        outer.setContentsMargins(14, 12, 14, 12)
        outer.setSpacing(9)
        header = QHBoxLayout()
        title = QLabel("Video Details")
        title.setStyleSheet("font-size:18px;font-weight:700;")
        header.addWidget(title)
        header.addStretch()
        self.details_button = QPushButton("▲ Show Details")
        self.details_button.setObjectName("AddCreatorButton")
        self.details_button.setFixedHeight(36)
        self.details_button.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.details_button.clicked.connect(self.showDetailsRequested)
        header.addWidget(self.details_button)
        outer.addLayout(header)

        self.phone_host = QWidget()
        host_layout = QHBoxLayout(self.phone_host)
        host_layout.setContentsMargins(0, 0, 0, 0)
        host_layout.setSpacing(0)
        self.phone_shell = QFrame()
        self.phone_shell.setObjectName("VideoPhoneShell")
        shell_layout = QVBoxLayout(self.phone_shell)
        shell_layout.setContentsMargins(7, 6, 7, 8)
        shell_layout.setSpacing(0)
        self.phone_top = QFrame()
        self.phone_top.setObjectName("VideoPhoneTop")
        self.phone_top.setFixedHeight(24)
        top_layout = QHBoxLayout(self.phone_top)
        top_layout.setContentsMargins(6, 0, 6, 0)
        top_layout.addWidget(QLabel("●  9:41"))
        top_layout.addStretch()
        top_layout.addWidget(QLabel("◉  100%"))
        shell_layout.addWidget(self.phone_top)

        self.phone_stack = QStackedWidget()
        self.browser_page = QWidget()
        self.browser_page.setStyleSheet("background:#000000;")
        self.phone_stack.addWidget(self.browser_page)
        self.error_page = QFrame()
        self.error_page.setStyleSheet("background:#171717;")
        error_layout = QVBoxLayout(self.error_page)
        error_layout.setContentsMargins(12, 14, 12, 14)
        error_layout.addStretch()
        self.error_label = QLabel()
        self.error_label.setWordWrap(True)
        self.error_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.error_label.setStyleSheet("color:#F7F6F0;font-size:11px;background:transparent;")
        error_layout.addWidget(self.error_label)
        self.error_refresh = QPushButton("Refresh")
        self.error_refresh.setObjectName("SecondaryButton")
        self.error_refresh.setFixedHeight(30)
        self.error_refresh.clicked.connect(self.refresh)
        error_layout.addWidget(self.error_refresh)
        self.error_open = QPushButton("Open in Browser")
        self.error_open.setObjectName("PrimaryButton")
        self.error_open.setFixedHeight(30)
        self.error_open.clicked.connect(self.open_external)
        error_layout.addWidget(self.error_open)
        error_layout.addStretch()
        self.phone_stack.addWidget(self.error_page)
        shell_layout.addWidget(self.phone_stack, stretch=1)

        controls = QFrame()
        controls.setObjectName("VideoPreviewControls")
        controls.setFixedHeight(37)
        controls_layout = QHBoxLayout(controls)
        controls_layout.setContentsMargins(4, 2, 4, 2)
        controls_layout.setSpacing(3)
        self.play_button = self._control("play", "Play or Pause", self.toggle_playback)
        self.refresh_button = self._control("refresh", "Refresh Reel", self.refresh)
        self.mute_button = self._control("volume", "Mute or Unmute", self.toggle_mute)
        self.open_button = self._control("external-link", "Open in External Browser", self.open_external)
        for button in (self.play_button, self.refresh_button, self.mute_button, self.open_button):
            controls_layout.addWidget(button)
        self.loading_bar = QProgressBar()
        self.loading_bar.setObjectName("VideoPreviewLoading")
        self.loading_bar.setRange(0, 0)
        self.loading_bar.setTextVisible(False)
        self.loading_bar.setFixedSize(38, 4)
        self.loading_bar.setVisible(False)
        controls_layout.addWidget(self.loading_bar)
        controls_layout.addStretch()
        shell_layout.addWidget(controls)
        host_layout.addStretch()
        host_layout.addWidget(self.phone_shell)
        host_layout.addStretch()
        outer.addWidget(self.phone_host, stretch=1)

        self.session.cookiesApplied.connect(self._session_cookies_changed)
        self.session.cookiesCleared.connect(self._session_cookies_changed)
        self.geometry_timer = QTimer(self)
        self.geometry_timer.setInterval(120)
        self.geometry_timer.timeout.connect(self._sync_browser_geometry)
        self.geometry_timer.start()
        self._set_media_controls(False)
        self._set_navigation_controls(False)
        self.hide()

    def _control(self, icon_name: str, tooltip: str, slot) -> QToolButton:
        button = QToolButton()
        button.setObjectName("VideoPreviewControl")
        button.setIcon(icon(icon_name, "#F7F6F0", 16))
        button.setIconSize(QSize(16, 16))
        button.setFixedSize(30, 28)
        button.setToolTip(tooltip)
        button.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        button.clicked.connect(slot)
        return button

    @property
    def active(self) -> bool:
        return self._active

    def _screen_rect(self) -> QRect:
        return QRect(self.browser_page.mapTo(self._root, QPoint(0, 0)), self.browser_page.size())

    def _rest_rect(self) -> QRect:
        """Details mode: 1x1 px on the window's bottom edge (centre).
        Never hidden and never off-screen, so WebView2 keeps its visible state."""
        # bottom-centre pixel: stays inside the window's rounded-corner mask
        return QRect(max(0, self._root.width() // 2), max(0, self._root.height() - 1), 1, 1)

    def _ensure_container(self) -> None:
        if self.browser_container is not None:
            return
        self._root = self.window()
        self.browser = self.session.browser()
        self.browser.loadingChanged.connect(self._loading_changed)
        self.browser.urlChanged.connect(self._url_changed)
        self.browser_container = QWidget.createWindowContainer(self.browser, self._root)
        self.browser_container.setObjectName("WebView2Surface")
        self.browser_container.setGeometry(self._screen_rect())
        self.browser_container.show()        # never hidden afterwards
        self.browser_container.raise_()

    def play(self, platform: str, url: str) -> None:
        self._url = QUrl(url.strip())
        self._active = True
        self._failed = False
        self._generation += 1
        self._play_when_ready = True
        self.show()
        self.loading_bar.setVisible(True)
        self._set_media_controls(False)
        valid = platform.strip().lower() == "instagram" and _valid_reel_url(self._url)
        self._set_navigation_controls(valid)
        if not valid:
            self._show_error("A valid Instagram Reel URL is required.")
            return
        self.phone_stack.setCurrentWidget(self.browser_page)
        # Let the page finish its layout (_apply_layout runs after play()),
        # so the WebView2 surface is created/moved at its real on-screen rect.
        generation = self._generation
        QTimer.singleShot(0, lambda: self._start_load(generation))

    def _start_load(self, generation: int) -> None:
        if not self._active or generation != self._generation or self._closing:
            return
        self._fit_phone()
        self._ensure_container()
        self._show_browser()
        self.browser.setUrl(self._url)
        self._sync_browser_geometry()
        QTimer.singleShot(60, self._sync_browser_geometry)

    def stop(self) -> None:
        if not self._active:
            self._sync_browser_geometry()
            return
        self._active = False
        self._play_when_ready = False
        self._generation += 1
        self.loading_bar.setVisible(False)
        if self.browser is not None:
            self.browser.stop()
            self.browser.setUrl(QUrl("about:blank"))  # guaranteed audio/video stop
        self._sync_browser_geometry()                 # shrink to 1x1 (stays visible)
        self.hide()
        self._sync_browser_geometry()

    def _fit_phone(self) -> None:
        self._fit_pending = False
        if not self._active:
            return
        available_width = max(120, self.width() - 28)
        available_height = max(160, self.height() - 24 - 36 - 9 - 78)
        screen_height = available_height
        screen_width = int(screen_height * 9 / 16)
        if screen_width + 18 > available_width:
            screen_width = available_width - 18
            screen_height = int(screen_width * 16 / 9)
        self.phone_stack.setFixedSize(screen_width, screen_height)
        self.browser_page.setFixedSize(screen_width, screen_height)
        self.error_page.setFixedSize(screen_width, screen_height)
        self.phone_shell.setFixedSize(screen_width + 18, screen_height + 78)
        QTimer.singleShot(0, self._sync_browser_geometry)

    def _sync_browser_geometry(self) -> None:
        if self._closing or self.browser_container is None:
            return
        if self._active and self.isVisible() and self.phone_stack.currentWidget() is self.browser_page and self.browser_page.width() > 10:
            target = self._screen_rect()
        else:
            target = self._rest_rect()
        if self.browser_container.geometry() != target:
            self.browser_container.setGeometry(target)   # size change -> put_Bounds
            self.browser_container.raise_()

    def _loading_changed(self, info) -> None:
        if not self._active:
            return
        try:
            status_name = getattr(info.status(), "name", str(info.status()))
        except (AttributeError, TypeError):
            return
        if "Start" in status_name:
            self._failed = False
            self._show_browser()
            self.loading_bar.setVisible(True)
            self._set_media_controls(False)
            return
        if "Fail" in status_name:
            self._show_error("The Reel could not be loaded. Check your connection and refresh.")
            return
        if "Succeed" not in status_name and "Success" not in status_name:
            return
        generation = self._generation
        QTimer.singleShot(1600, lambda: self._inspect_page(generation, False))
        QTimer.singleShot(7500, lambda: self._inspect_page(generation, True))

    def _inspect_page(self, generation: int, final_check: bool) -> None:
        if self.browser is None:
            return
        if not self._active or generation != self._generation or self._failed:
            return
        try:
            self.browser.runJavaScript(_PAGE_STATE_JS, lambda result: self._page_inspected(generation, final_check, result))
        except (RuntimeError, TypeError):
            if final_check:
                self._show_error("The Reel could not be inspected. Refresh or open it in your browser.")

    def _page_inspected(self, generation: int, final_check: bool, result) -> None:
        if not self._active or generation != self._generation or self._failed:
            return
        try:
            data = json.loads(result) if isinstance(result, str) else result
        except (json.JSONDecodeError, ValueError):
            data = None
        if not isinstance(data, dict):
            if final_check:
                self._show_error("The Reel could not be inspected. Refresh or open it in your browser.")
            return
        if data.get("loginPage") or data.get("loginWall"):
            self.session.mark_login_required()
            self._show_error("Instagram login is required or expired. Update your authorized cookies in Settings, then refresh.")
            return
        if data.get("unavailable"):
            self._show_error("This Reel is unavailable or private. Open it in your browser for details.")
            return
        if data.get("mediaError"):
            self._show_error("WebView2 could not play this video. Refresh or open it in your browser.")
            return
        if not data.get("hasVideo"):
            if final_check:
                self._show_error("The Reel did not become available. Refresh or open it in your browser.")
            return
        self.loading_bar.setVisible(False)
        self._show_browser()
        self._set_media_controls(True)
        self._set_navigation_controls(True)
        self._update_media_state(bool(data.get("paused", True)), bool(data.get("muted", False)))
        if data.get("sessionCookie"):
            self.session.mark_login_verified()
        if self._play_when_ready:
            self._play_when_ready = False
            if data.get("paused", True):
                self._run_media_action("ensure_play")   # never a toggle here

    def _show_browser(self) -> None:
        self.phone_stack.setCurrentWidget(self.browser_page)
        self._sync_browser_geometry()

    def _show_error(self, message: str) -> None:
        self._failed = True
        self.loading_bar.setVisible(False)
        self.error_label.setText(message)
        self._set_media_controls(False)
        self._set_navigation_controls(_valid_reel_url(self._url))
        self.phone_stack.setCurrentWidget(self.error_page)
        self._sync_browser_geometry()

    def _set_media_controls(self, enabled: bool) -> None:
        self.play_button.setEnabled(enabled)
        self.mute_button.setEnabled(enabled)

    def _set_navigation_controls(self, enabled: bool) -> None:
        self.refresh_button.setEnabled(enabled)
        self.open_button.setEnabled(enabled)
        self.error_refresh.setEnabled(enabled)
        self.error_open.setEnabled(enabled)

    def _update_media_state(self, paused: bool, muted: bool) -> None:
        self.play_button.setIcon(icon("pause" if not paused else "play", "#F7F6F0", 16))
        self.play_button.setToolTip("Pause" if not paused else "Play")
        self.mute_button.setIcon(icon("volume-x" if muted else "volume", "#F7F6F0", 16))
        self.mute_button.setToolTip("Unmute" if muted else "Mute")

    def _run_media_action(self, action: str) -> None:
        if self.browser is None:
            return
        video = "Array.from(document.querySelectorAll('video')).find(item=>!item.paused)||Array.from(document.querySelectorAll('video')).find(item=>{const r=item.getBoundingClientRect();return r.width>0&&r.height>0&&r.bottom>0&&r.top<innerHeight;})||document.querySelector('video')"
        scripts = {
            "play": f"(()=>{{const v={video};if(v){{if(v.paused){{const p=v.play();if(p){{p.catch(()=>{{}});}}}}else{{v.pause();}}}}}})()",
            # Auto-start: only ever plays. If unmuted play is blocked, retry muted.
            "ensure_play": f"(()=>{{const v={video};if(v&&v.paused){{const p=v.play();if(p){{p.catch(()=>{{v.muted=true;v.play().catch(()=>{{}});}});}}}}}})()",
            "mute": f"(()=>{{const v={video};if(v){{v.muted=!v.muted;v.dispatchEvent(new Event('volumechange',{{bubbles:true}}));}}}})()",
        }
        try:
            self.browser.runJavaScript(scripts[action], lambda _: None)
            QTimer.singleShot(300, lambda: self._inspect_page(self._generation, False))
        except (RuntimeError, TypeError):
            self._show_error("Playback controls are unavailable. Refresh or open the Reel in your browser.")

    def toggle_playback(self) -> None:
        self._play_when_ready = False
        self._run_media_action("play")

    def toggle_mute(self) -> None:
        self._run_media_action("mute")

    def refresh(self) -> None:
        if self.browser is None or not self._active or not _valid_reel_url(self._url):
            return
        self._generation += 1
        self._failed = False
        self._play_when_ready = True
        self._show_browser()
        self.loading_bar.setVisible(True)
        self.browser.reload()

    def open_external(self) -> None:
        if _valid_reel_url(self._url):
            QDesktopServices.openUrl(self._url)

    def _url_changed(self, url) -> None:
        # Remember the Reel on screen (user may swipe); about:blank is ignored.
        if self._active and _valid_reel_url(QUrl(url)):
            self._url = QUrl(url)

    def _session_cookies_changed(self) -> None:
        if self._active and _valid_reel_url(self._url):
            QTimer.singleShot(1200, self.refresh)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if self._active and not self._fit_pending:
            self._fit_pending = True
            QTimer.singleShot(0, self._fit_phone)

    def hideEvent(self, event) -> None:
        if self._active and not self._closing and self.browser_container is not None:
            # Page switched away: shrink the surface at once so it can never
            # float over another page while stop() is queued.
            self.browser_container.setGeometry(self._rest_rect())
        if self._active and not self._closing:
            QTimer.singleShot(0, self.showDetailsRequested.emit)
        super().hideEvent(event)

    def closeEvent(self, event) -> None:
        self._closing = True
        self.geometry_timer.stop()
        super().closeEvent(event)
