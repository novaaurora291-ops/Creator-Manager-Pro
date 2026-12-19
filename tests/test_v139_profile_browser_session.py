"""Tests for v1.38.1: the in-app profile browser really uses the saved Facebook / Instagram session.

Root causes fixed in app/widgets/profile_browser.py:
- Instagram sessions are saved without a cookie domain; they were handed to WebView2 as "instagram.com", which WebView2
  treats as a HOST-ONLY cookie that www.instagram.com never receives -> logged-out page + "Login required".
  Now always a domain cookie (".instagram.com").
- A new WebView2 got the cookies while it was still starting and navigated at once; the cookies raced the first page
  request (Facebook answered logged out and deleted c_user / xs). A new view now boots on about:blank, the cookies go in
  after that load, and the profile loads COOKIE_SETTLE_MS later.

Fake view only (offscreen, no WebView2), temp CMP_DATA_DIR, fake cookie values.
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
    os.environ["CMP_DATA_DIR"] = tempfile.mkdtemp(prefix="cmp_tests_v139_")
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
    return QApplication.instance() or QApplication(sys.argv[:1])


def _pump(times: int = 10):
    app = _app()
    for _ in range(times):
        app.processEvents()


class CookieDomainTests(unittest.TestCase):
    def test_bare_or_missing_domain_becomes_a_domain_cookie(self):
        from app.widgets.profile_browser import cookie_domain

        self.assertEqual(cookie_domain("instagram", None), ".instagram.com")
        self.assertEqual(cookie_domain("instagram", ""), ".instagram.com")
        self.assertEqual(cookie_domain("instagram", "instagram.com"), ".instagram.com")
        self.assertEqual(cookie_domain("instagram", ".instagram.com"), ".instagram.com")
        self.assertEqual(cookie_domain("facebook", ".facebook.com"), ".facebook.com")
        self.assertEqual(cookie_domain("facebook", "facebook.com"), ".facebook.com")
        self.assertEqual(cookie_domain("youtube", "youtube.com"), ".youtube.com")
        self.assertEqual(cookie_domain("tiktok", ""), ".tiktok.com")
        # an explicit sub-domain / other allowed domain is kept as exported
        self.assertEqual(cookie_domain("instagram", "www.instagram.com"), "www.instagram.com")
        self.assertEqual(cookie_domain("youtube", ".google.com"), ".google.com")


if not QT_ERROR:
    class _Status:
        def __init__(self, name):
            self.name = name

    class _Info:
        def __init__(self, name):
            self._name = name

        def status(self):
            return _Status(self._name)

        def errorString(self):
            return ""

    class EventView(QObject):
        """Fake QWebView that logs setCookie / setUrl in ONE ordered list (names + domains only, never values)."""
        loadingChanged = Signal(object)
        urlChanged = Signal(QUrl)

        def __init__(self, boots: bool = True):
            super().__init__()
            self.events: list = []
            self.boots = boots
            self._url = QUrl()
            self.js_result = json.dumps({"href": "", "loginForm": False})

        def setUrl(self, url):
            self.events.append(("url", url.toString()))
            self._url = QUrl(url)
            if url.toString() == "about:blank" and self.boots:
                QTimer.singleShot(0, lambda: self.loadingChanged.emit(_Info("LoadSucceededStatus")))

        def url(self):
            return self._url

        def reload(self):
            self.events.append(("reload", self._url.toString()))

        def stop(self):
            pass

        def setCookie(self, domain, name, value):
            self.events.append(("cookie", domain, name))

        def runJavaScript(self, script, callback):
            callback(self.js_result)

        def urls(self):
            return [event[1] for event in self.events if event[0] == "url"]


@requires_qt
class SessionLoadOrderTests(unittest.TestCase):
    def setUp(self):
        from app.services.profile_urls import resolve_profile
        from app.widgets import profile_browser as module

        self.module = module
        self.app = _app()
        self.views: list = []
        self.boots = True
        self.panel = module.ProfileBrowserPanel()
        self.panel.view_factory = self._make
        self.panel.open_external_url = lambda url: None
        self.panel.resize(900, 700)
        self.panel.show()
        self.fb = resolve_profile("Facebook", "https://www.facebook.com/absopretty", "@absopretty")
        self.ig = resolve_profile("Instagram", "", "@celestebarber")
        self.cookies = {
            "facebook": [{"name": "c_user", "value": "FAKE1", "domain": ".facebook.com"},
                         {"name": "xs", "value": "FAKE2", "domain": ".facebook.com"}],
            "instagram": [{"name": "sessionid", "value": "FAKE3"}, {"name": "ds_user_id", "value": "FAKE4"}],
        }
        self.settle = mock.patch.object(module, "COOKIE_SETTLE_MS", 0)
        self.settle.start()
        self.loader = mock.patch("app.services.platform_sessions.load_cookies",
                                 lambda platform: list(self.cookies.get(platform, [])))
        self.loader.start()
        _pump(4)

    def tearDown(self):
        self.loader.stop()
        self.settle.stop()
        self.panel.close()
        self.panel.deleteLater()
        _pump(4)

    def _make(self, root):
        view = EventView(self.boots)
        self.views.append(view)
        return view, QWidget(root)

    def test_new_view_boots_then_cookies_then_profile(self):
        self.panel.open(self.fb, "@absopretty")
        _pump()
        view = self.views[-1]
        self.assertEqual(view.events, [
            ("url", "about:blank"),
            ("cookie", ".facebook.com", "c_user"),
            ("cookie", ".facebook.com", "xs"),
            ("url", "https://www.facebook.com/absopretty"),
        ])
        self.assertEqual(self.panel.state, self.module.LOADING)
        view.loadingChanged.emit(_Info("LoadSucceededStatus"))
        self.assertEqual(self.panel.state, self.module.READY)

    def test_profile_waits_for_the_cookie_settle_delay(self):
        with mock.patch.object(self.module, "COOKIE_SETTLE_MS", 300):
            self.panel.open(self.fb, "@absopretty")
            _pump()
            view = self.views[-1]
            self.assertEqual(view.urls(), ["about:blank"])          # cookies set, profile not requested yet
            self.assertEqual([event[2] for event in view.events if event[0] == "cookie"], ["c_user", "xs"])
            import time
            deadline = time.time() + 3
            while time.time() < deadline and len(view.urls()) < 2:
                _pump(2)
                time.sleep(0.02)
        self.assertEqual(view.urls(), ["about:blank", "https://www.facebook.com/absopretty"])

    def test_instagram_session_without_domain_is_a_domain_cookie(self):
        self.panel.open(self.ig, "@celestebarber")
        _pump()
        view = self.views[-1]
        self.assertIn(("cookie", ".instagram.com", "sessionid"), view.events)
        self.assertIn(("cookie", ".instagram.com", "ds_user_id"), view.events)
        self.assertNotIn("instagram.com", [event[1] for event in view.events if event[0] == "cookie"])
        self.assertEqual(view.urls()[-1], "https://www.instagram.com/celestebarber/")

    def test_boot_without_load_signal_still_navigates(self):
        self.boots = False
        with mock.patch.object(self.module, "WARMUP_TIMEOUT_MS", 30):
            self.panel.open(self.fb, "@absopretty")
            _pump()
            view = self.views[-1]
            self.assertEqual(view.urls(), ["about:blank"])
            import time
            deadline = time.time() + 3
            while time.time() < deadline and len(view.urls()) < 2:
                _pump(2)
                time.sleep(0.02)
        self.assertEqual(view.urls(), ["about:blank", "https://www.facebook.com/absopretty"])
        self.assertEqual(view.events[1], ("cookie", ".facebook.com", "c_user"))

    def test_existing_view_reapplies_cookies_before_each_open(self):
        self.panel.open(self.fb, "@absopretty")
        _pump()
        view = self.views[-1]
        view.loadingChanged.emit(_Info("LoadSucceededStatus"))
        self.panel.stop()
        view.events.clear()
        self.panel.open(self.ig, "@celestebarber")
        _pump()
        self.assertEqual(len(self.views), 1)                         # same WebView2, no second boot
        self.assertEqual(view.events, [
            ("cookie", ".instagram.com", "sessionid"),
            ("cookie", ".instagram.com", "ds_user_id"),
            ("url", "https://www.instagram.com/celestebarber/"),
        ])

    def test_open_again_while_booting_loads_only_the_latest_creator(self):
        self.boots = False
        self.panel.open(self.fb, "@absopretty")
        _pump()
        view = self.views[-1]
        self.panel.open(self.ig, "@celestebarber")
        _pump()
        self.assertEqual(view.urls(), ["about:blank"])
        view.loadingChanged.emit(_Info("LoadSucceededStatus"))     # the boot load finishes now
        _pump()
        self.assertEqual(view.urls(), ["about:blank", "https://www.instagram.com/celestebarber/"])
        self.assertNotIn(("cookie", ".facebook.com", "c_user"), view.events)

    def test_back_during_boot_loads_nothing(self):
        self.boots = False
        self.panel.open(self.fb, "@absopretty")
        _pump()
        view = self.views[-1]
        self.panel.stop()
        view.loadingChanged.emit(_Info("LoadSucceededStatus"))
        _pump()
        self.assertNotIn("https://www.facebook.com/absopretty", view.urls())
        self.assertEqual(self.panel.state, self.module.IDLE)


@requires_qt
class SavedSessionEndToEndTests(unittest.TestCase):
    """Settings > Platform Accounts save path (temp CMP_DATA_DIR) -> the cookies the view receives."""

    def test_saved_instagram_netscape_export_reaches_www_instagram(self):
        from app.services import platform_sessions
        from app.widgets.profile_browser import apply_session_cookies

        _app()
        netscape = "\n".join([
            "# Netscape HTTP Cookie File",
            ".instagram.com\tTRUE\t/\tTRUE\t1999999999\tsessionid\tFAKE_SESSION_VALUE_123",
            ".instagram.com\tTRUE\t/\tTRUE\t1999999999\tds_user_id\t12345",
            ".instagram.com\tTRUE\t/\tTRUE\t1999999999\tcsrftoken\tFAKE_CSRF",
        ])
        with mock.patch("app.gemini_config.can_persist_key", lambda: False):
            platform_sessions.save_cookies("instagram", netscape)
            view = EventView()
            count = apply_session_cookies(view, "instagram")
            platform_sessions.clear_cookies("instagram")
        self.assertEqual(count, 3)
        self.assertEqual({event[1] for event in view.events}, {".instagram.com"})
        self.assertEqual({event[2] for event in view.events}, {"sessionid", "ds_user_id", "csrftoken"})


if __name__ == "__main__":
    unittest.main()
