"""In-app creator profile browser (v1.38.0): Creators page centre area -> the creator's real platform page.

Reuses the app's existing native Qt WebView2 integration (``PySide6.QtWebView.QWebView`` with
``QT_WEBVIEW_PLUGIN=webview2``, the same plugin / WebView2 profile as the Video Manager preview in
``app/widgets/video_preview.py``), with the same proven surface rules:

* the ``QWebView`` is created lazily on the first open, when the panel is already on screen (ROOT CAUSE FIX in
  video_preview.py: a WebView2 bound to a hidden HWND never paints);
* its native container is a child of the top-level window and is NEVER hidden: it is moved onto the viewport while
  the page is shown and parked as a 1x1 px rect on the window's bottom edge otherwise (loading / login / error cards,
  Back to Creators, another app page, the filter panel overlay).

The user's saved platform session (Settings > Platform Accounts, ``app.services.platform_sessions``) is handed to
WebView2 in memory with ``setCookie`` before the page loads (values are never logged or stored), so a logged-in
Instagram / TikTok / YouTube / Facebook page renders when a session exists. Without one the platform's login
redirect / login form is detected and the "Login required" card is shown.

v1.42.3: browser-style Back / Forward arrows (the web history of this panel only, never past the page it opened) and
an editable address bar (``UrlField``) with the full current URL: select / copy it, type or paste a URL + Enter to
open it (``https://`` added when the scheme is missing), Esc restores the current URL. Elided at the right while not
focused (full text on focus + tooltip). Creators > Open Creator Page and My Assets > Open Asset share this panel.
"""

import json
from typing import Callable

from PySide6.QtCore import QPoint, QRect, QSize, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QCursor, QDesktopServices, QIcon
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QProgressBar,
    QPushButton,
    QSizePolicy,
    QStackedWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from app.resources.icons import ICON_SCALES, icon, pixmap, render_svg
from app.services.profile_urls import ProfileTarget, display_domain, is_web_url, login_required_url
from app.webview2_mobile import apply_user_agent, desktop_user_agent
from app.widgets.video_marks import VideoMarksController

IDLE, LOADING, READY, LOGIN, ERROR = "idle", "loading", "ready", "login", "error"
LOAD_REVEAL_MS = 12000      # show the page even when WebView2 has not reported "succeeded" yet
INSPECT_DELAYS_MS = (1200, 5000)
WARMUP_TIMEOUT_MS = 4000    # a new WebView2 first loads about:blank; navigate anyway when it never reports back
URL_POLL_MS = 700          # v1.42.3: WebView2 / QWebView report no urlChanged for in-page (pushState) navigation
URL_JS = "location.href"
from app.services.reel_seek import SEEK_JS  # noqa: E402  (v1.62.0 reel seek bar)
COOKIE_SETTLE_MS = 400      # setCookie -> AddOrUpdateCookie is asynchronous: let it land before the page request

# v1.38.1: always a DOMAIN cookie (".instagram.com"). WebView2 treats "instagram.com" without the leading dot as a
# host-only cookie, which www.instagram.com never receives (Instagram sessions are saved without a domain).
_COOKIE_DOMAINS = {
    "instagram": ".instagram.com",
    "tiktok": ".tiktok.com",
    "youtube": ".youtube.com",
    "facebook": ".facebook.com",
}

# Login form / wall on the loaded page (URL redirects are caught by profile_urls.login_required_url).
PAGE_STATE_JS = r"""
(() => {
    const pw = document.querySelector('input[type="password"]');
    const user = document.querySelector('input[name="username"], input[name="email"], input[type="email"], input[name="identifier"]');
    const text = (document.body && document.body.innerText || '').slice(0, 20000).toLowerCase();
    // Instagram logged out: a "Log in / Sign up" dialog covers the profile (no ds_user_id cookie = no session)
    const instagram = location.hostname.endsWith('instagram.com');
    const loggedIn = document.cookie.split(';').some(item => item.trim().startsWith('ds_user_id='));
    const dialogs = Array.from(document.querySelectorAll('[role="dialog"]'));
    const loginDialog = dialogs.some(item => /log ?in/.test((item.innerText || '').toLowerCase()));
    return JSON.stringify({
        href: location.href,
        loginForm: Boolean(pw && user),
        loginWall: instagram && !loggedIn && (loginDialog || text.includes('never miss a post from')),
        unavailable: text.includes("sorry, this page isn't available") || text.includes("this page isn't available") ||
            text.includes("this account doesn't exist") || text.includes("couldn't find this account")
    });
})()
"""


NAV_ICON_COLOR, NAV_ICON_DISABLED = "#171717", "#BDBDB3"


def normalize_typed_url(text: str | None) -> str:
    """The address-bar text as a web URL ("https://" added when no scheme); "" when it is not a web address."""
    value = (text or "").strip()
    if not value or any(char.isspace() for char in value):
        return ""
    if "://" not in value:
        if value.lower().startswith(("about:", "javascript:", "file:", "data:")):
            return ""
        value = "https://" + value.lstrip("/")
    return value if is_web_url(value) else ""


def nav_icon(name: str, size: int = 18) -> QIcon:
    """Line icon with an explicit grey Disabled variant (Back / Forward greyed when there is no history)."""
    result = QIcon()
    for scale in ICON_SCALES:
        result.addPixmap(render_svg(name, NAV_ICON_COLOR, size, scale), QIcon.Mode.Normal)
        result.addPixmap(render_svg(name, NAV_ICON_DISABLED, size, scale), QIcon.Mode.Disabled)
    return result


class UrlField(QLineEdit):
    """Address bar: the full URL, elided at the right while not focused; Enter -> ``urlEntered``, Esc restores."""

    urlEntered = Signal(str)

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self._url = ""
        self.returnPressed.connect(self._commit)

    def url(self) -> str:
        return self._url

    def set_url(self, url: str) -> None:
        self._url = url or ""
        self.setToolTip(self._url)
        if self.hasFocus() and self.isModified():   # never clobber what the user is typing
            return
        self._show()

    def restore(self) -> None:
        self.setText(self._url)
        self.setModified(False)
        self.selectAll()

    def _show(self) -> None:
        if self.hasFocus():
            self.setText(self._url)
        else:
            width = max(0, self.contentsRect().width() - 6)
            self.setText(self.fontMetrics().elidedText(self._url, Qt.TextElideMode.ElideRight, width)
                         if width > 20 else self._url)
            self.setCursorPosition(0)
        self.setModified(False)

    def _commit(self) -> None:
        text = self.text()
        self.clearFocus()
        self.urlEntered.emit(text)

    def focusInEvent(self, event) -> None:
        super().focusInEvent(event)
        self.setText(self._url)
        self.setModified(False)
        QTimer.singleShot(0, self.selectAll)        # click selects the whole address (browser-like)

    def focusOutEvent(self, event) -> None:
        super().focusOutEvent(event)
        self._show()

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key.Key_Escape:
            self.restore()
            event.accept()
            return
        super().keyPressEvent(event)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if not self.hasFocus():
            self._show()


def page_state(data) -> str:
    """READY / LOGIN / ERROR from the PAGE_STATE_JS result (dict or JSON text); READY when it can't be read."""
    if isinstance(data, str):
        try:
            data = json.loads(data)
        except ValueError:
            return READY
    if not isinstance(data, dict):
        return READY
    if data.get("loginForm") or data.get("loginWall") or login_required_url(str(data.get("href") or "")):
        return LOGIN
    if data.get("unavailable"):
        return ERROR
    return READY


def cookie_domain(platform: str, domain) -> str:
    """WebView2 cookie domain: the platform's domain cookie (leading dot) when none / the bare domain is given."""
    text = str(domain or "").strip().lower()
    bare = _COOKIE_DOMAINS[platform].lstrip(".")
    if not text or text.lstrip(".") == bare:
        return _COOKIE_DOMAINS[platform]
    return text


def apply_session_cookies(view, platform: str) -> int:
    """Hand the saved session cookies of ``platform`` to the web view (in memory). Returns how many were set."""
    if platform not in _COOKIE_DOMAINS or not hasattr(view, "setCookie"):
        return 0
    try:
        from app.services import platform_sessions

        cookies = platform_sessions.load_cookies(platform)
    except Exception:  # noqa: BLE001 - a broken settings store must never block opening the page
        return 0
    count = 0
    for cookie in cookies:
        name, value = str(cookie.get("name") or ""), cookie.get("value")
        if not name or value is None:
            continue
        domain = cookie_domain(platform, cookie.get("domain"))
        try:
            view.setCookie(domain, name, str(value))
            count += 1
        except (RuntimeError, TypeError):
            continue
    return count


def native_view_factory(root: QWidget):
    """(QWebView, native container) on the app's WebView2 plugin; raises RuntimeError when it is unavailable."""
    from PySide6.QtWebView import QWebView

    from app.instagram_session import find_native_webview2_plugin

    from PySide6.QtGui import QGuiApplication

    if QGuiApplication.platformName().lower() in ("offscreen", "minimal"):
        raise RuntimeError("WebView2 needs a real window (offscreen session).")
    available, message = find_native_webview2_plugin()
    if not available:
        raise RuntimeError(message)
    view = QWebView()
    container = QWidget.createWindowContainer(view, root)
    return view, container


class ProfileBrowserPanel(QFrame):
    backRequested = Signal()
    stateChanged = Signal(str)

    # tests swap these (no WebView2 / no real browser launch offscreen)
    view_factory: Callable = staticmethod(native_view_factory)
    open_external_url: Callable | None = None       # None = QDesktopServices.openUrl (the default browser)

    def __init__(self, parent: QWidget | None = None, back_text: str = "Back to Creators",
                 loading_text: str = "Loading profile…"):
        super().__init__(parent)
        self.setObjectName("ProfileBrowserCard")
        self.loading_text = loading_text   # v1.41.0: My Assets reuses this panel ("Back to Assets", "Loading page…")
        self.view = None
        self.container: QWidget | None = None
        self._root: QWidget | None = None
        self.target = ProfileTarget(False)
        self.username = ""
        self.state = IDLE
        self._active = False
        self._closing = False
        self._signing_in = False
        self._generation = 0
        self._warming: int | None = None    # generation whose new view is still booting on about:blank
        # v1.42.3 web history of THIS open: back / forward steps available, the page on screen, pending direction.
        # The view's own history also holds the about:blank boot page and earlier opens; never step back into those.
        self._back_steps = 0
        self._forward_steps = 0
        self._nav_url = ""
        self._nav_pending = ""
        self._history_ready = False
        self.covered: Callable[[], bool] = lambda: False   # page sets it (filter panel overlay open)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(14, 14, 14, 14)
        outer.setSpacing(10)
        bar = QHBoxLayout()
        bar.setSpacing(10)
        self.back_button = QPushButton(f"  {back_text}")
        self.back_button.setObjectName("ProfileBrowserBack")
        self.back_button.setIcon(icon("arrow-left", "#171717", 18))
        self.back_button.setIconSize(QSize(18, 18))
        self.back_button.setFixedHeight(40)
        self.back_button.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.back_button.clicked.connect(self.backRequested)
        bar.addWidget(self.back_button)
        self.nav_back_button = self._action("arrow-left", "Back", self.go_back, "ProfileBrowserNav")
        self.nav_forward_button = self._action("arrow-right", "Forward", self.go_forward, "ProfileBrowserNav")
        bar.addWidget(self.nav_back_button)
        bar.addWidget(self.nav_forward_button)
        self.url_bar = QFrame()
        self.url_bar.setObjectName("ProfileBrowserUrlBar")
        self.url_bar.setFixedHeight(40)
        url_layout = QHBoxLayout(self.url_bar)
        url_layout.setContentsMargins(12, 0, 12, 0)
        url_layout.setSpacing(8)
        self.lock_icon = QLabel()
        self.lock_icon.setFixedSize(18, 18)
        self.lock_icon.setPixmap(pixmap("lock", "#55554E", 18))
        url_layout.addWidget(self.lock_icon)
        self.url_field = UrlField()
        self.url_field.setObjectName("ProfileBrowserUrl")
        self.url_field.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self.url_field.setPlaceholderText("Type or paste a URL")
        self.url_field.urlEntered.connect(self.navigate_to)
        url_layout.addWidget(self.url_field, stretch=1)
        bar.addWidget(self.url_bar, stretch=1)
        # v1.61.0 (owner, mock_k1) "Instagram | CMP list": the real page or CMP's own list of the creator's videos
        self.mode_toggle = QFrame()
        self.mode_toggle.setObjectName("ProfileModeToggle")
        self.mode_toggle.setFixedHeight(40)
        toggle_layout = QHBoxLayout(self.mode_toggle)
        toggle_layout.setContentsMargins(3, 3, 3, 3)
        toggle_layout.setSpacing(2)
        self.web_mode_button = QPushButton("Instagram")
        self.list_mode_button = QPushButton("CMP list")
        for button in (self.web_mode_button, self.list_mode_button):
            button.setObjectName("ProfileModeButton")
            button.setCheckable(True)
            button.setFixedHeight(34)
            button.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
            toggle_layout.addWidget(button)
        self.web_mode_button.setChecked(True)
        self.list_mode_button.setToolTip("CMP's own list of this creator's videos, opened at your last uploaded one")
        self.web_mode_button.clicked.connect(self.show_web)
        self.list_mode_button.clicked.connect(self.show_feed)
        self.mode_toggle.setVisible(False)
        bar.addWidget(self.mode_toggle)
        self.refresh_button = self._action("refresh", "Refresh page", self.refresh)
        self.external_button = self._action("external-link", "Open in external browser", self.open_external)
        bar.addWidget(self.refresh_button)
        bar.addWidget(self.external_button)
        outer.addLayout(bar)
        self.loading_bar = QProgressBar()
        self.loading_bar.setObjectName("ProfileBrowserLoading")
        self.loading_bar.setRange(0, 0)
        self.loading_bar.setTextVisible(False)
        self.loading_bar.setFixedHeight(3)
        self.loading_bar.setVisible(False)
        outer.addWidget(self.loading_bar)

        self.content = QStackedWidget()
        self.viewport = QFrame()
        self.viewport.setObjectName("ProfileBrowserViewport")
        self.content.addWidget(self.viewport)
        self.state_page = QFrame()
        self.state_page.setObjectName("ProfileBrowserState")
        state_layout = QVBoxLayout(self.state_page)
        state_layout.setContentsMargins(24, 24, 24, 24)
        state_layout.setSpacing(10)
        state_layout.addStretch()
        self.state_icon = QLabel()
        self.state_icon.setFixedSize(40, 40)
        self.state_icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        state_layout.addWidget(self.state_icon, alignment=Qt.AlignmentFlag.AlignHCenter)
        self.state_title = QLabel()
        self.state_title.setObjectName("ProfileBrowserStateTitle")
        self.state_title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        state_layout.addWidget(self.state_title)
        self.state_text = QLabel()
        self.state_text.setObjectName("ProfileBrowserStateText")
        self.state_text.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.state_text.setWordWrap(True)
        self.state_text.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Minimum)
        state_layout.addWidget(self.state_text)    # full width: a centred word-wrapped label is squeezed and clipped
        buttons = QHBoxLayout()
        buttons.setSpacing(10)
        buttons.addStretch()
        self.state_primary = QPushButton(" Open External")
        self.state_primary.setObjectName("OpenCreatorButton")
        self.state_primary.setIcon(icon("external-link", "#171717", 16))
        self.state_primary.clicked.connect(self.open_external)
        self.state_retry = QPushButton("Try Again")
        self.state_retry.setObjectName("SecondaryButton")
        self.state_retry.clicked.connect(self.refresh)
        self.state_show_page = QPushButton("Sign in here")
        self.state_show_page.setObjectName("SecondaryButton")
        self.state_show_page.setToolTip("Show the platform's sign-in page inside the app")
        self.state_show_page.clicked.connect(self.show_page)
        for button in (self.state_primary, self.state_retry, self.state_show_page):
            button.setFixedHeight(38)
            button.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
            buttons.addWidget(button)
        buttons.addStretch()
        state_layout.addLayout(buttons)
        state_layout.addStretch()
        self.content.addWidget(self.state_page)
        from app.widgets.creator_feed_view import CreatorFeedView, FeedController

        self.feed_view = CreatorFeedView()
        self.content.addWidget(self.feed_view)
        self.feed_mode = False
        outer.addWidget(self.content, stretch=1)

        self._reveal_timer = QTimer(self)
        self._reveal_timer.setSingleShot(True)
        self._reveal_timer.timeout.connect(self._reveal_after_timeout)
        self.geometry_timer = QTimer(self)
        self.geometry_timer.setInterval(120)
        self.geometry_timer.timeout.connect(self.sync_geometry)
        self.geometry_timer.start()
        # v1.42.3 ROOT CAUSE: the webview2 plugin emits urlChanged / updates url() only for new documents. YouTube,
        # Instagram, TikTok and Facebook open videos with pushState (same document), so the page URL is polled.
        self.url_poll = QTimer(self)
        self.url_poll.setInterval(URL_POLL_MS)
        self.url_poll.timeout.connect(self._poll_url)
        self.url_poll.start()
        # v1.55.0 NEW / Downloaded / Uploaded marks on the creator's page (off until the Creators page begins them)
        self.marks = VideoMarksController(self)
        # v1.59.0 CMP Channel Insights on YouTube channel pages (both the Creators page and the asset page)
        from app.widgets.channel_insights import InsightsController

        self.insights = InsightsController(self)
        self.feed = FeedController(self, self.feed_view)     # v1.61.0 CMP list
        from app.widgets.quick_analytics import QuickAnalyticsController

        self.analytics = QuickAnalyticsController(self)      # v1.64.0 Quick Creator Analytics card
        self._set_state(IDLE)

    # ----- v1.61.0 CMP list
    def set_feed_available(self, platform: str, creator_key: str = "", username: str = "") -> None:
        """The Creators page offers CMP list for this creator (Instagram); anything else hides the toggle."""
        supported = bool(creator_key) and self.feed.supports(platform)
        self.mode_toggle.setVisible(supported)
        if supported:
            self.feed.begin(creator_key, username)
        else:
            self.feed.end()
        if self.feed_mode and not supported:
            self.show_web()
        if supported and getattr(self, "_want_feed", False):
            QTimer.singleShot(0, self.show_feed)

    def _park_feed(self) -> None:
        self.feed.end()
        self.mode_toggle.setVisible(False)
        if self.feed_mode:
            self._want_feed = True               # the next Instagram creator opens in CMP list too
        self.feed_mode = False
        self.web_mode_button.setChecked(True)
        self.list_mode_button.setChecked(False)

    def show_feed(self) -> None:
        self.feed_mode = True
        self.web_mode_button.setChecked(False)
        self.list_mode_button.setChecked(True)
        self.content.setCurrentWidget(self.feed_view)
        self.sync_geometry()
        self.feed.show()
        self.feed.ensure_fresh()

    def show_web(self) -> None:
        self.feed_mode = False
        self._want_feed = False
        self.web_mode_button.setChecked(True)
        self.list_mode_button.setChecked(False)
        self._set_state(self.state)

    def open_from_feed(self, url: str) -> None:
        """A tile was clicked: back to the real page, on that reel."""
        self.show_web()
        self.navigate_to(url)

    def _action(self, name: str, tooltip: str, slot, object_name: str = "ProfileBrowserAction") -> QToolButton:
        button = QToolButton()
        button.setObjectName(object_name)
        button.setIcon(nav_icon(name) if object_name == "ProfileBrowserNav" else icon(name, "#171717", 18))
        button.setIconSize(QSize(18, 18))
        button.setFixedSize(42, 40)
        button.setToolTip(tooltip)
        button.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        button.clicked.connect(slot)
        return button

    # ----- public API
    @property
    def active(self) -> bool:
        return self._active

    def open(self, target: ProfileTarget, username: str = "") -> None:
        """Load the creator's page (or show the error card when ``target`` is not valid)."""
        self.marks.end()                           # v1.55.0: the Creators page begins marks for its creator
        self.insights.start()
        self.analytics.start()
        self._park_feed()                          # v1.61.0: the Creators page offers CMP list again
        self.target = target
        self.username = username
        self._active = True
        self._signing_in = False
        self._generation += 1
        self._reset_history()
        if not target.ok:
            self._set_url_text("")
            self._show_card(ERROR, "Can't open this creator's page", target.error or "No valid profile URL.")
            return
        self._set_url_text(target.url)
        self._show_card(LOADING, self.loading_text, f"Opening {target.label}: {display_domain(target.url)}")
        generation = self._generation
        QTimer.singleShot(0, lambda: self._start_load(generation))   # after the page layout put us on screen

    def stop(self) -> None:
        """Back to Creators: stop the page (audio / video) and park the native surface."""
        self._park_feed()
        self.marks.end()
        self.insights.stop()
        self.analytics.stop()
        self._active = False
        self._generation += 1
        self._warming = None
        self._reveal_timer.stop()
        self.loading_bar.setVisible(False)
        if self.view is not None:
            try:
                self.view.stop()
                self.view.setUrl(QUrl("about:blank"))
            except (RuntimeError, AttributeError):
                pass
        self._reset_history()
        self._set_state(IDLE)
        self.sync_geometry()

    def page_ready(self) -> bool:
        """v1.55.0: a page is on screen and can run scripts (marks overlay polling)."""
        return (self._active and not self._closing and self.view is not None and self._warming is None
                and self.state == READY)

    def current_url(self) -> str:
        """The page on screen (after in-page navigation), else the creator's profile URL."""
        if self._active and is_web_url(self._nav_url) and not login_required_url(self._nav_url):
            return self._nav_url                  # v1.42.3: also in-page (pushState) navigation, see _poll_url
        if self.view is not None:
            try:
                url = self.view.url()
                text = url.toString() if hasattr(url, "toString") else str(url or "")
            except RuntimeError:
                text = ""
            if is_web_url(text) and not login_required_url(text):
                return text
        return self.target.url if self.target.ok else ""

    def refresh(self) -> None:
        if not self._active or not self.target.ok:
            return
        if self.view is None:
            self.open(self.target, self.username)
            return
        self._generation += 1
        self._signing_in = False
        self._warming = None
        self.loading_bar.setVisible(True)
        if self.state == READY:
            self.view.reload()                      # the current page (after in-page navigation too)
            return
        self._reset_history()                      # the profile loads again as a fresh start
        self._show_card(LOADING, self.loading_text, f"Opening {self.target.label}: {display_domain(self.target.url)}")
        self._reveal_timer.start(LOAD_REVEAL_MS)
        self.view.setUrl(QUrl(self.target.url))

    # ----- v1.42.3 web history + address bar
    def can_go_back(self) -> bool:
        return self._nav_available() and self._back_steps > 0 and self._view_can("canGoBack")

    def can_go_forward(self) -> bool:
        return self._nav_available() and self._forward_steps > 0 and self._view_can("canGoForward")

    def go_back(self) -> None:
        if not self.can_go_back():
            return
        self._nav_pending = "back"
        self._step("goBack")

    def go_forward(self) -> None:
        if not self.can_go_forward():
            return
        self._nav_pending = "forward"
        self._step("goForward")

    def navigate_to(self, text: str) -> None:
        """Address bar Enter: open the typed / pasted URL in this panel; anything else restores the current URL."""
        url = normalize_typed_url(text)
        if not url or not self._active or self.view is None or self._warming is not None:
            self._set_url_text(self._nav_url or self.current_url())
            return
        self._generation += 1
        self._signing_in = False
        self._nav_pending = ""
        self._set_url_text(url)
        self.loading_bar.setVisible(True)
        if self.state != READY:
            self._show_card(LOADING, self.loading_text, f"Opening {display_domain(url)}")
        self._reveal_timer.start(LOAD_REVEAL_MS)
        try:
            self.view.setUrl(QUrl(url))
        except RuntimeError:
            pass
        self.sync_geometry()

    def _step(self, method: str) -> None:
        self._generation += 1
        self._signing_in = False
        self.loading_bar.setVisible(True)
        try:
            getattr(self.view, method)()
        except (RuntimeError, AttributeError):
            self._nav_pending = ""
            self.loading_bar.setVisible(False)
        self._update_nav()

    def _poll_url(self) -> None:
        if not self._active or self.view is None or self._warming is not None or self.state != READY \
                or not self._history_ready or self._closing or not self.isVisible():
            return
        generation = self._generation
        try:
            # v1.62.0: the reel seek bar installs itself with the URL poll (a no-op once installed, Instagram only)
            self.view.runJavaScript(SEEK_JS + "\n;" + URL_JS, lambda result: self._polled(generation, result))
        except (RuntimeError, TypeError, AttributeError):
            pass

    def _polled(self, generation: int, result) -> None:
        if not self._active or generation != self._generation:
            return
        text = result if isinstance(result, str) else ""
        if text.startswith('"'):
            try:
                text = json.loads(text)
            except ValueError:
                return
        text = str(text or "").strip()
        if is_web_url(text) and text != self._nav_url:
            self._url_changed(QUrl(text))

    def _nav_available(self) -> bool:
        return self._active and self.view is not None and self._warming is None and self._history_ready

    def _view_can(self, name: str) -> bool:
        method = getattr(self.view, name, None)
        if method is None:
            return True                            # a view without the API: trust our own count
        try:
            return bool(method())
        except RuntimeError:
            return False

    def _reset_history(self) -> None:
        self._back_steps = self._forward_steps = 0
        self._nav_url = ""
        self._nav_pending = ""
        self._history_ready = False
        self._update_nav()

    def _track_url(self, text: str) -> None:
        """Count web-history steps from the view's urlChanged (only after this open's first page finished loading)."""
        pending, self._nav_pending = self._nav_pending, ""
        if not self._history_ready or text == self._nav_url:
            self._nav_url = text
            return
        if pending == "back":
            self._back_steps = max(0, self._back_steps - 1)
            self._forward_steps += 1
        elif pending == "forward":
            self._forward_steps = max(0, self._forward_steps - 1)
            self._back_steps += 1
        elif self._nav_url:
            self._back_steps += 1
            self._forward_steps = 0
        self._nav_url = text

    def _update_nav(self) -> None:
        if not hasattr(self, "nav_back_button"):
            return
        self.nav_back_button.setEnabled(self.can_go_back())
        self.nav_forward_button.setEnabled(self.can_go_forward())

    def open_external(self) -> None:
        url = self.current_url()
        if url:
            (self.open_external_url or QDesktopServices.openUrl)(QUrl(url))

    def show_page(self) -> None:
        """Show the web page as it is (e.g. the platform's sign-in page, to sign in inside the app)."""
        if self.view is not None and self._active:
            self._signing_in = True
            self._set_state(READY)

    # ----- loading
    def _start_load(self, generation: int) -> None:
        if not self._active or generation != self._generation or self._closing:
            return
        if self.view is None:
            try:
                self._root = self.window()
                self.view, self.container = self.view_factory(self._root)
            except Exception as error:  # noqa: BLE001 - plugin missing / WebView2 runtime missing
                self.view = self.container = None
                self._show_card(ERROR, "Page error", f"The in-app browser is unavailable: {error}")
                return
            # v1.38.2: a desktop browser (www.facebook.com desktop layout, not m.facebook.com "Open app"), whatever the
            # app-wide WebView2 flags say (the iPhone UA there is for the Video Manager preview, see webview2_mobile).
            apply_user_agent(self.view, desktop_user_agent())
            self.view.loadingChanged.connect(self._loading_changed)
            self.view.urlChanged.connect(self._url_changed)
            self.container.setObjectName("ProfileBrowserSurface")
            self.container.setGeometry(self._rest_rect())
            self.container.show()                  # never hidden afterwards
            # v1.38.1 ROOT CAUSE FIX: cookies handed to a WebView2 that is still starting up race the first page
            # request (Facebook then answers logged out and deletes c_user / xs). Boot it on about:blank first; the
            # session cookies go in once it is running, and the profile loads after they have landed.
            self._warming = generation
            self.loading_bar.setVisible(True)
            self._reveal_timer.start(LOAD_REVEAL_MS)
            self.view.setUrl(QUrl("about:blank"))
            QTimer.singleShot(WARMUP_TIMEOUT_MS, lambda: self._warmed(generation))
            self.sync_geometry()
            return
        if self._warming is not None:              # still booting: the boot load navigates for this generation
            self._warming = generation
            return
        self._navigate(generation)

    def _warmed(self, generation: int) -> None:
        if self._warming != generation:
            return
        self._warming = None
        self._navigate(generation)

    def _navigate(self, generation: int) -> None:
        if not self._active or generation != self._generation or self._closing or self.view is None:
            return
        apply_session_cookies(self.view, self.target.platform)
        self.loading_bar.setVisible(True)
        self._reveal_timer.start(LOAD_REVEAL_MS)
        QTimer.singleShot(COOKIE_SETTLE_MS, lambda: self._load_target(generation))
        self.sync_geometry()

    def _load_target(self, generation: int) -> None:
        if not self._active or generation != self._generation or self._closing or self.view is None:
            return
        self.view.setUrl(QUrl(self.target.url))
        self.sync_geometry()

    @staticmethod
    def _status_name(info) -> str:
        try:
            status = info.status()
        except (AttributeError, TypeError, RuntimeError):
            status = info
        return str(getattr(status, "name", status))

    def _loading_changed(self, info) -> None:
        if not self._active:
            return
        name = self._status_name(info)
        if self._warming is not None:              # about:blank boot load of a new view (see _start_load)
            if "Succeed" in name or "Success" in name or "Fail" in name:
                self._warmed(self._warming)
            return
        if "Start" in name:
            self.loading_bar.setVisible(True)
            return
        if "Fail" in name:
            self.loading_bar.setVisible(False)
            self._reveal_timer.stop()
            try:
                detail = info.errorString()
            except (AttributeError, TypeError, RuntimeError):
                detail = ""
            self._show_card(ERROR, "Page error", (detail or "The page could not be loaded.")
                            + " Check your connection, then try again or open it in your browser.")
            return
        if "Succeed" not in name and "Success" not in name:
            return
        self.loading_bar.setVisible(False)
        self._reveal_timer.stop()
        if not self._history_ready:
            self._history_ready = True
            self._nav_url = self._nav_url or self.current_url()
        if self.state in (LOADING, ERROR):
            self._set_state(READY)
        self._update_nav()
        QTimer.singleShot(300, self._update_nav)   # WebView2 updates its history a moment after the load event
        generation = self._generation
        for delay in INSPECT_DELAYS_MS:
            QTimer.singleShot(delay, lambda: self._inspect(generation))

    def _reveal_after_timeout(self) -> None:
        if self._active and self.state == LOADING and self.view is not None:
            self._set_state(READY)

    def _inspect(self, generation: int) -> None:
        if not self._active or generation != self._generation or self.view is None or self.state != READY:
            return
        try:
            self.view.runJavaScript(PAGE_STATE_JS, lambda result: self._inspected(generation, result))
        except (RuntimeError, TypeError, AttributeError):
            pass

    def _inspected(self, generation: int, result) -> None:
        if not self._active or generation != self._generation or self.state != READY:
            return
        state = page_state(result)
        if state == LOGIN and not self._signing_in:
            self._show_login()
        elif state == ERROR:
            self._show_card(ERROR, "Page not available",
                            f"{self.target.label} says this page isn't available. It may be private, renamed or removed.")

    def _url_changed(self, url) -> None:
        text = url.toString() if hasattr(url, "toString") else str(url or "")
        if not self._active:
            return
        if not is_web_url(text):
            if self._nav_pending == "back" and self._history_ready and self.view is not None:
                # stepped back past this open (about:blank boot page / an earlier creator): return and stop there
                self._nav_pending = "forward-floor"
                self._back_steps = 0
                try:
                    self.view.goForward()
                except (RuntimeError, AttributeError):
                    pass
            return
        if self._nav_pending == "forward-floor":
            self._nav_pending = ""
            self._nav_url = text
        else:
            self._track_url(text)
        self._set_url_text(text)
        self._update_nav()
        QTimer.singleShot(300, self._update_nav)
        if login_required_url(text) and self.state != READY:   # a page the user is on (e.g. "Sign in here") stays
            self._show_login()

    def _show_login(self) -> None:
        self.loading_bar.setVisible(False)
        self._reveal_timer.stop()
        self._show_card(LOGIN, "Login required",
                        f"{self.target.label} asked for a login to show this page. Sign in here, add your session in "
                        f"Settings > Platform Accounts, or open the page in your browser.")

    # ----- states
    def _show_card(self, state: str, title: str, text: str) -> None:
        names = {LOADING: ("loader", "#77776F"), LOGIN: ("lock", "#B7791F"), ERROR: ("info", "#C64D4D")}
        name, color = names.get(state, ("info", "#77776F"))
        self.state_icon.setPixmap(pixmap(name, color, 34))
        self.state_title.setText(title)
        self.state_text.setText(text)
        self._set_state(state)

    def _set_state(self, state: str) -> None:
        self.state = state
        has_url = self.target.ok
        if self.feed_mode:                       # v1.61.0: CMP list stays on screen while the page loads behind it
            self.content.setCurrentWidget(self.feed_view)
        else:
            self.content.setCurrentWidget(self.viewport if state == READY else self.state_page)
        self.state_primary.setVisible(state in (LOADING, LOGIN, ERROR))
        self.state_primary.setEnabled(has_url)
        self.state_retry.setVisible(state in (LOGIN, ERROR) and has_url)
        self.state_show_page.setVisible(state == LOGIN and self.view is not None)
        self.refresh_button.setEnabled(has_url and state != IDLE)
        self.external_button.setEnabled(has_url)
        self._update_nav()
        self.setProperty("state", state)
        self.sync_geometry()
        self.stateChanged.emit(state)

    def _set_url_text(self, url: str) -> None:
        self.url_field.set_url(url)                # v1.42.3: the full URL (elided when not focused), was the domain
        secure = url.lower().startswith("https://") or not url
        self.lock_icon.setPixmap(pixmap("lock" if secure else "globe", "#55554E", 18))

    # ----- native surface geometry (same rules as video_preview.FocusVideoPreview)
    def _rest_rect(self) -> QRect:
        root = self._root or self.window()
        return QRect(max(0, root.width() // 2), max(0, root.height() - 1), 1, 1)

    def _screen_rect(self) -> QRect:
        root = self._root or self.window()
        return QRect(self.viewport.mapTo(root, QPoint(0, 0)), self.viewport.size())

    def surface_visible(self) -> bool:
        return (
            self._active and not self._closing and self.state == READY and self.isVisible()
            and self.content.currentWidget() is self.viewport and self.viewport.width() > 10 and not self.covered()
        )

    def sync_geometry(self) -> None:
        if self._closing or self.container is None:
            return
        try:
            target = self._screen_rect() if self.surface_visible() else self._rest_rect()
            if self.container.geometry() != target:
                self.container.setGeometry(target)
                self.container.raise_()
        except RuntimeError:
            pass

    def hideEvent(self, event) -> None:
        if self.container is not None and not self._closing:
            try:
                self.container.setGeometry(self._rest_rect())   # never float over another page
            except RuntimeError:
                pass
        super().hideEvent(event)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        QTimer.singleShot(0, self.sync_geometry)

    def closeEvent(self, event) -> None:
        self._closing = True
        self.geometry_timer.stop()
        self.url_poll.stop()
        self.marks.end()
        self.insights.stop()
        self.analytics.stop()
        self.feed.end()
        super().closeEvent(event)

