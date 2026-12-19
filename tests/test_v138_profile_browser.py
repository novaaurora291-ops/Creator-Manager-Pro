"""Tests for v1.38.0: Creators > Creator Details > Open Creator Page opens an in-app profile browser.

- app.services.profile_urls: saved URL validation per platform, building from platform + username (confirmed platform
  only), error target, login-redirect detection, domain for the URL bar.
- app.widgets.profile_browser: Loading / Ready / Login required / Page error states, Refresh (reload current page),
  Open External (CURRENT page URL via QDesktopServices), saved session cookies handed to the view.
- app.pages.creators: only the centre Grid / List area is replaced; Back to Creators restores Grid/List mode, search,
  niche chip, filters, page, page size, scroll position and the selected creator.

The native WebView2 is replaced by a fake view (offscreen, no plugin). Temp CMP_DATA_DIR / temp stores only.
"""

import os as _cmp_os  # v1.56.1: cmp_* temp folders of this module are removed when the tests end
import sys as _cmp_sys
_cmp_sys.path.insert(0, _cmp_os.path.dirname(_cmp_os.path.abspath(__file__)))
import _temp_cleanup  # noqa: E402,F401
import os

os.environ.setdefault("CMP_DEMO_DATA", "1")  # v1.46.2: these tests use the built-in sample data

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
if not os.environ.get("CMP_DATA_DIR"):
    os.environ["CMP_DATA_DIR"] = tempfile.mkdtemp(prefix="cmp_tests_v138_")
if sys.platform == "win32":
    os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(os.environ.get("WINDIR", r"C:\\Windows"), "Fonts"))

try:
    from PySide6.QtCore import QObject, QTimer, QUrl, Signal
    from PySide6.QtWidgets import QApplication, QWidget

    QT_ERROR = ""
except ImportError as error:  # pragma: no cover
    QT_ERROR = str(error)

requires_qt = unittest.skipIf(bool(QT_ERROR), f"Qt not available on this machine: {QT_ERROR}")


def _app():
    app = QApplication.instance() or QApplication(sys.argv[:1])
    if not app.styleSheet():
        app.setStyleSheet((ROOT / "app" / "styles" / "theme.qss").read_text(encoding="utf-8"))
    return app


def setUpModule():
    if not QT_ERROR:
        from app.widgets import profile_browser

        global _SETTLE
        _SETTLE = profile_browser.COOKIE_SETTLE_MS
        profile_browser.COOKIE_SETTLE_MS = 0      # v1.38.1 cookie settle delay: immediate in tests


def tearDownModule():
    if not QT_ERROR:
        from app.widgets import profile_browser

        profile_browser.COOKIE_SETTLE_MS = _SETTLE


def _loads(view) -> list:
    """Page loads of a fake view, without the v1.38.1 about:blank boot load of a new WebView2."""
    return [call for call in view.calls if call != ("setUrl", "about:blank")]


def _pump(times: int = 4):
    app = _app()
    for _ in range(times):
        app.processEvents()


# ---------------------------------------------------------------------------------------------- URLs
class ProfileUrlTests(unittest.TestCase):
    def test_valid_saved_urls_per_platform(self):
        from app.services.profile_urls import valid_profile_url

        ok = {
            ("instagram", "https://www.instagram.com/celestebarber/"): "https://www.instagram.com/celestebarber/",
            ("instagram", "instagram.com/besthaircuts"): "https://instagram.com/besthaircuts",
            ("instagram", "http://instagram.com/a.b_c/?hl=en"): "https://instagram.com/a.b_c/?hl=en",
            ("youtube", "https://www.youtube.com/@MrBeast"): "https://www.youtube.com/@MrBeast",
            ("youtube", "https://m.youtube.com/channel/UCX6OQ3DkcsbYNE6H8uQQuVA"):
                "https://m.youtube.com/channel/UCX6OQ3DkcsbYNE6H8uQQuVA",
            ("youtube", "youtube.com/c/somechannel"): "https://youtube.com/c/somechannel",
            ("tiktok", "https://www.tiktok.com/@khaby.lame"): "https://www.tiktok.com/@khaby.lame",
            ("facebook", "https://www.facebook.com/somepage"): "https://www.facebook.com/somepage",
            ("facebook", "https://www.facebook.com/profile.php?id=1000"): "https://www.facebook.com/profile.php?id=1000",
        }
        for (key, url), expected in ok.items():
            self.assertEqual(valid_profile_url(key, url), expected, url)
        bad = [
            ("instagram", "https://www.instagram.com/"), ("instagram", "https://www.instagram.com/reel/abc/"),
            ("instagram", "https://www.instagram.com/accounts/login/"), ("instagram", "https://www.youtube.com/@x"),
            ("instagram", "https://evilinstagram.com/x"), ("instagram", "https://user@instagram.com/x"),
            ("instagram", "javascript:alert(1)"), ("instagram", "ftp://instagram.com/x"), ("instagram", ""),
            ("instagram", "not a url"), ("youtube", "https://www.youtube.com/watch?v=abc"),
            ("youtube", "https://youtu.be/abc"), ("youtube", "https://www.youtube.com/"),
            ("tiktok", "https://www.tiktok.com/foryou"), ("facebook", "https://www.facebook.com/login.php"),
            ("", "https://www.instagram.com/x/"),
        ]
        for key, url in bad:
            self.assertEqual(valid_profile_url(key, url), "", (key, url))

    def test_build_from_username_only_for_confirmed_platform(self):
        from app.services.profile_urls import build_profile_url

        self.assertEqual(build_profile_url("Instagram", "@celestebarber"), "https://www.instagram.com/celestebarber/")
        self.assertEqual(build_profile_url("yt", "@MrBeast"), "https://www.youtube.com/@MrBeast")
        self.assertEqual(build_profile_url("tiktok", "khaby.lame"), "https://www.tiktok.com/@khaby.lame")
        self.assertEqual(build_profile_url("fb", "somepage"), "https://www.facebook.com/somepage")
        self.assertEqual(build_profile_url("", "@celestebarber"), "")
        self.assertEqual(build_profile_url("Snapchat", "@x"), "")
        self.assertEqual(build_profile_url("instagram", "bad name!"), "")
        self.assertEqual(build_profile_url("instagram", ""), "")

    def test_resolve_saved_then_built_then_error(self):
        from app.services.profile_urls import resolve_profile

        target = resolve_profile("Instagram", "https://www.instagram.com/celestebarber/", "@celestebarber")
        self.assertEqual((target.ok, target.platform, target.source), (True, "instagram", "saved"))
        target = resolve_profile("YouTube", "", "@MrBeast")
        self.assertEqual((target.ok, target.url, target.source), (True, "https://www.youtube.com/@MrBeast", "built"))
        # invalid saved URL (a reel) -> built from the confirmed platform + username
        target = resolve_profile("Instagram", "https://www.instagram.com/reel/abc/", "@zq")
        self.assertEqual((target.url, target.source), ("https://www.instagram.com/zq/", "built"))
        # platform from the URL alone (no saved platform) still opens the right site
        target = resolve_profile("", "https://www.youtube.com/@MrBeast", "@MrBeast")
        self.assertEqual((target.ok, target.platform), (True, "youtube"))
        # YouTube record never opens Instagram
        target = resolve_profile("YouTube", "", "@mrbeast")
        self.assertIn("youtube.com", target.url)
        # unknown platform: never guessed
        for platform, url in (("", ""), ("", "https://example.com/x"), ("Other", "")):
            target = resolve_profile(platform, url, "@someone")
            self.assertFalse(target.ok, (platform, url))
            self.assertTrue(target.error)
        target = resolve_profile("Instagram", "", "")
        self.assertFalse(target.ok)
        self.assertIn("Instagram", target.error)

    def test_login_detection(self):
        from app.services.profile_urls import login_required_url

        for url in ("https://www.instagram.com/accounts/login/?next=%2Fcelestebarber%2F",
                    "https://www.instagram.com/challenge/abc/", "https://accounts.google.com/ServiceLogin?x=1",
                    "https://www.tiktok.com/login?redirect_url=x", "https://www.facebook.com/login.php?next=x",
                    "https://m.facebook.com/login/", "https://www.facebook.com/checkpoint/123"):
            self.assertTrue(login_required_url(url), url)
        for url in ("https://www.instagram.com/celestebarber/", "https://www.youtube.com/@MrBeast",
                    "https://www.instagram.com/loginhelper/", "https://consent.youtube.com/m?x", "", "about:blank"):
            self.assertFalse(login_required_url(url), url)

    @requires_qt
    def test_page_state_from_page_inspection(self):
        from app.widgets.profile_browser import ERROR, LOGIN, READY, page_state

        self.assertEqual(page_state(json.dumps({"href": "https://www.instagram.com/x/", "loginForm": True})), LOGIN)
        self.assertEqual(page_state({"href": "https://www.instagram.com/accounts/login/"}), LOGIN)
        self.assertEqual(page_state({"href": "https://www.instagram.com/x/", "loginWall": True}), LOGIN)
        self.assertEqual(page_state({"href": "https://www.instagram.com/x/", "unavailable": True}), ERROR)
        self.assertEqual(page_state({"href": "https://www.instagram.com/x/"}), READY)
        self.assertEqual(page_state("not json"), READY)
        self.assertEqual(page_state(None), READY)

    def test_display_domain(self):
        from app.services.profile_urls import display_domain

        self.assertEqual(display_domain("https://www.instagram.com/x/"), "instagram.com")
        self.assertEqual(display_domain("https://m.youtube.com/@x"), "youtube.com")
        self.assertEqual(display_domain(""), "")


# ---------------------------------------------------------------------------------------------- fake WebView2
if not QT_ERROR:
    class _Status:
        def __init__(self, name):
            self.name = name

    class _Info:
        def __init__(self, name, error=""):
            self._name, self._error = name, error

        def status(self):
            return _Status(self._name)

        def errorString(self):
            return self._error

    class FakeView(QObject):
        loadingChanged = Signal(object)
        urlChanged = Signal(QUrl)

        def __init__(self):
            super().__init__()
            self.calls: list = []
            self.cookies: list = []
            self._url = QUrl()
            self.js_result = json.dumps({"href": "", "loginForm": False})

        def setUrl(self, url):
            self.calls.append(("setUrl", url.toString()))
            self._url = QUrl(url)
            if url.toString() == "about:blank":      # like WebView2: the boot / blank load finishes at once
                QTimer.singleShot(0, self.finish)

        def url(self):
            return self._url

        def reload(self):
            self.calls.append(("reload", self._url.toString()))

        def stop(self):
            self.calls.append(("stop", ""))

        def setCookie(self, domain, name, value):
            self.cookies.append((domain, name))

        def runJavaScript(self, script, callback):
            callback(self.js_result)

        # helpers
        def navigate(self, url):
            self._url = QUrl(url)
            self.urlChanged.emit(QUrl(url))

        def finish(self, status="LoadSucceededStatus", error=""):
            self.loadingChanged.emit(_Info(status, error))


def _factory(holder):
    def make(root):
        view = FakeView()
        holder.append(view)
        return view, QWidget(root)
    return make


@requires_qt
class ProfileBrowserWidgetTests(unittest.TestCase):
    def setUp(self):
        from app.services.profile_urls import resolve_profile
        from app.widgets.profile_browser import ProfileBrowserPanel

        self.app = _app()
        self.views = []
        self.opened = []
        self.panel = ProfileBrowserPanel()
        self.panel.view_factory = _factory(self.views)
        self.panel.open_external_url = lambda url: self.opened.append(url.toString())
        self.panel.resize(900, 700)
        self.panel.show()
        self.target = resolve_profile("Instagram", "https://www.instagram.com/celestebarber/", "@celestebarber")
        _pump()

    def tearDown(self):
        self.panel.close()
        self.panel.deleteLater()
        _pump()

    def _open(self, target=None):
        with mock.patch("app.services.platform_sessions.load_cookies",
                        lambda platform: [{"name": "sessionid", "value": "SECRET", "domain": ".instagram.com"}]
                        if platform == "instagram" else []):
            self.panel.open(target or self.target, "@celestebarber")
            _pump(8)
        return self.views[-1] if self.views else None

    def test_loading_then_ready_and_url_bar(self):
        from app.widgets.profile_browser import LOADING, READY

        self.panel.view_factory = _factory(self.views)
        self.panel.open(self.target, "@celestebarber")
        self.assertEqual(self.panel.state, LOADING)
        # v1.42.3: the address bar shows the full URL and is editable (was the read-only domain)
        self.assertEqual(self.panel.url_field.url(), "https://www.instagram.com/celestebarber/")
        self.assertFalse(self.panel.url_field.isReadOnly())
        _pump(8)
        view = self.views[-1]
        self.assertEqual(_loads(view)[0], ("setUrl", "https://www.instagram.com/celestebarber/"))
        view.finish()
        self.assertEqual(self.panel.state, READY)
        self.assertIs(self.panel.content.currentWidget(), self.panel.viewport)

    def test_saved_session_cookies_are_handed_to_the_view(self):
        view = self._open()
        self.assertEqual(view.cookies, [(".instagram.com", "sessionid")])

    def test_login_redirect_and_login_form_show_login_required(self):
        from app.widgets.profile_browser import LOGIN, READY

        view = self._open()
        view.navigate("https://www.instagram.com/accounts/login/?next=%2Fcelestebarber%2F")
        self.assertEqual(self.panel.state, LOGIN)
        self.assertTrue(self.panel.state_primary.isVisibleTo(self.panel))     # Open External
        self.assertTrue(self.panel.state_show_page.isVisibleTo(self.panel))   # Sign in here
        # Open External from the login card opens the PROFILE, not the login page
        self.panel.open_external()
        self.assertEqual(self.opened[-1], "https://www.instagram.com/celestebarber/")
        # "Sign in here" shows the page; later login URLs do not cover it again
        self.panel.show_page()
        self.assertEqual(self.panel.state, READY)
        view.navigate("https://www.instagram.com/accounts/login/two_factor")
        self.assertEqual(self.panel.state, READY)

        # login form found by the page inspection
        view = self._open()
        view.js_result = json.dumps({"href": "https://www.instagram.com/celestebarber/", "loginForm": True})
        with mock.patch("app.widgets.profile_browser.INSPECT_DELAYS_MS", (0,)):
            view.finish()
            _pump(4)
        self.assertEqual(self.panel.state, LOGIN)

    def test_page_error_state(self):
        from app.widgets.profile_browser import ERROR

        view = self._open()
        view.finish("LoadFailedStatus", "ERR_NAME_NOT_RESOLVED")
        self.assertEqual(self.panel.state, ERROR)
        self.assertIn("ERR_NAME_NOT_RESOLVED", self.panel.state_text.text())
        self.assertTrue(self.panel.state_primary.isEnabled())
        self.panel.open_external()
        self.assertEqual(self.opened[-1], "https://www.instagram.com/celestebarber/")

    def test_invalid_target_error_without_webview(self):
        from app.services.profile_urls import resolve_profile
        from app.widgets.profile_browser import ERROR

        self.panel.open(resolve_profile("", "", "@nobody"), "@nobody")
        _pump(8)
        self.assertEqual(self.panel.state, ERROR)
        self.assertEqual(self.views, [])
        self.assertFalse(self.panel.state_primary.isEnabled())
        self.assertFalse(self.panel.refresh_button.isEnabled())
        self.panel.open_external()
        self.assertEqual(self.opened, [])

    def test_refresh_reloads_current_page_and_open_external_uses_current_url(self):
        view = self._open()
        view.finish()
        view.navigate("https://www.instagram.com/celestebarber/reels/")
        self.panel.refresh()
        self.assertEqual(view.calls[-1], ("reload", "https://www.instagram.com/celestebarber/reels/"))
        self.panel.external_button.click()
        self.assertEqual(self.opened[-1], "https://www.instagram.com/celestebarber/reels/")

    def test_refresh_from_error_navigates_to_profile_again(self):
        view = self._open()
        view.finish("LoadFailedStatus")
        self.panel.refresh_button.click()
        self.assertEqual(view.calls[-1], ("setUrl", "https://www.instagram.com/celestebarber/"))

    def test_open_external_calls_qdesktopservices(self):
        from app.widgets import profile_browser as module

        panel = module.ProfileBrowserPanel()
        panel.view_factory = _factory(self.views)
        with mock.patch.object(module.QDesktopServices, "openUrl") as open_url:
            panel.open(self.target, "@celestebarber")
            panel.external_button.click()
        open_url.assert_called_once()
        self.assertEqual(open_url.call_args[0][0].toString(), "https://www.instagram.com/celestebarber/")
        panel.deleteLater()

    def test_stop_blanks_the_page_and_parks_surface(self):
        from app.widgets.profile_browser import IDLE

        view = self._open()
        view.finish()
        self.panel.stop()
        self.assertEqual(self.panel.state, IDLE)
        self.assertEqual(view.calls[-1], ("setUrl", "about:blank"))
        self.assertEqual(self.panel.container.width(), 1)


# ---------------------------------------------------------------------------------------------- Creators page
@requires_qt
class CreatorsPageBrowserTests(unittest.TestCase):
    def setUp(self):
        from app.data.sample_data import Creator
        from app.storage.creator_store import CreatorStore
        from app.storage.library_store import LibraryStore

        self.app = _app()
        self.tmp = Path(tempfile.mkdtemp(prefix="cmp_v138_page_"))
        self.store = CreatorStore(self.tmp / "creators.db")
        self.library = LibraryStore(self.tmp / "library.db")
        for index in range(30):
            self.store.add(Creator(username=f"@zqcut{index:02d}", niche="Barber & Modern Cuts", followers="1K",
                                   views="0", videos=0, pending=0, avatar=index % 6, platform="Instagram",
                                   source="manual", profile_url=f"https://www.instagram.com/zqcut{index:02d}/"))
        self.store.add(Creator(username="@mrbeast", niche="Comedy", followers="300M", views="0", videos=0, pending=0,
                               avatar=1, platform="YouTube", source="manual"))
        self.views = []
        self.opened = []
        self.page = None

    def tearDown(self):
        if self.page is not None:
            self.page.close()
            self.page.deleteLater()
        _pump()

    def _page(self):
        from app.pages import creators as module
        from app.widgets.profile_browser import ProfileBrowserPanel

        with mock.patch.object(module, "creator_store", lambda: self.store):
            page = module.CreatorsPage()
        page.library = self.library
        page.profile_browser.view_factory = _factory(self.views)
        page.profile_browser.open_external_url = lambda url: self.opened.append(url.toString())
        self.assertIsInstance(page.profile_browser, ProfileBrowserPanel)
        page.resize(1700, 1000)
        page.show()
        _pump(6)
        self.page = page
        return page

    def test_only_centre_area_is_replaced(self):
        page = self._page()
        page.select_creator("@zqcut00")
        _pump()
        page.details.open_button.click()
        _pump(8)
        self.assertTrue(page.profile_browser_open)
        self.assertTrue(page.profile_browser.isVisible())
        self.assertFalse(page.gallery_panel.isVisible())
        self.assertTrue(page.details_scroll.isVisible())     # Creator Details stays
        self.assertTrue(page.search.isVisible())             # header stays
        self.assertEqual(_loads(self.views[-1])[0], ("setUrl", "https://www.instagram.com/zqcut00/"))

    def test_youtube_creator_opens_youtube(self):
        page = self._page()
        page.select_creator("@mrbeast")
        page.open_creator_page("@mrbeast")
        _pump(8)
        self.assertEqual(_loads(self.views[-1])[0], ("setUrl", "https://www.youtube.com/@mrbeast"))
        self.assertEqual(page.profile_browser.url_field.url(), "https://www.youtube.com/@mrbeast")   # v1.42.3 full URL

    def test_back_restores_mode_search_filters_page_scroll_selection(self):
        from app.widgets.advanced_filter import AdvancedFilterState

        page = self._page()
        page.set_view_mode("list")
        page.set_page_size(10)
        page.search.setText("zqcut")
        page.apply_advanced_filters(AdvancedFilterState(main_niche="Barber & Modern Cuts", statuses=("Active",)))
        page.go_to_page(2)
        _pump(6)
        self.assertEqual(page.current_page, 2)
        page.select_creator("@zqcut12")
        _pump(6)
        bar = page.gallery_scroll.verticalScrollBar()
        page.resize(1700, 700)
        _pump(6)
        self.assertGreater(bar.maximum(), 0)          # list page 2 scrolls in a 700 px tall page
        bar.setValue(min(120, bar.maximum()))
        scroll = bar.value()
        self.assertGreater(scroll, 0)
        before = page.capture_view_state()

        page.open_creator_page("@zqcut12")
        _pump(8)
        self.assertTrue(page.profile_browser_open)
        self.views[-1].finish()
        page.profile_browser.back_button.click()
        for _ in range(3):
            _pump(4)
            self.app.processEvents()
        import time
        time.sleep(0.1)
        _pump(6)

        self.assertFalse(page.profile_browser_open)
        self.assertTrue(page.gallery_panel.isVisible())
        self.assertEqual(page.view_mode, "list")
        self.assertTrue(page.list_button.isChecked())
        self.assertEqual(page.search.text(), "zqcut")
        self.assertEqual(page.advanced_filters.main_niche, "Barber & Modern Cuts")
        self.assertEqual(page.advanced_filters.statuses, ("Active",))
        self.assertEqual(page.page_size, 10)
        self.assertEqual(page.current_page, 2)
        self.assertEqual(page.selected_username, "@zqcut12")
        self.assertTrue(page.details_scroll.isVisible())
        self.assertEqual(bar.value(), scroll)
        self.assertEqual(page.capture_view_state(), before)
        self.assertEqual(self.views[-1].calls[-1], ("setUrl", "about:blank"))

    def test_changing_search_while_browsing_returns_to_results(self):
        page = self._page()
        page.select_creator("@zqcut00")
        page.open_creator_page("@zqcut00")
        _pump(8)
        page.search.setText("mrbeast")
        _pump(8)
        self.assertFalse(page.profile_browser_open)
        self.assertEqual(page.search_text, "mrbeast")

    def test_invalid_creator_shows_error_state(self):
        from app.data.sample_data import Creator
        from app.widgets.profile_browser import ERROR

        self.store.add(Creator(username="@zqnoplat", niche="Comedy", followers="1", views="0", videos=0, pending=0,
                               avatar=0, platform="", source="manual"))
        page = self._page()
        page.open_creator_page("@zqnoplat")
        _pump(8)
        self.assertTrue(page.profile_browser_open)
        self.assertEqual(page.profile_browser.state, ERROR)


if __name__ == "__main__":
    unittest.main()
