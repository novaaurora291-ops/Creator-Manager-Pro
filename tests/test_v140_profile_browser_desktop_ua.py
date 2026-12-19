"""Tests for v1.38.2: the in-app profile browser is a DESKTOP browser, the Video Manager preview stays mobile.

Root cause: `app/webview2_mobile.configure_mobile_emulation` (called by main.py for the Video Manager Reel preview)
puts an iPhone `--user-agent` into WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS. Those flags are PROCESS-WIDE (all QWebViews
share one WebView2 browser process), so on a runtime that honours them (the owner's PC) Facebook in the profile browser
got the m.facebook.com mobile layout ("Open app" bar, grey cover). Runtimes that ignore the variable (WebView2 158 on
the dev PC) showed desktop, which is why it was not reproduced before. Fix: a per-view user agent
(`QWebView.setHttpUserAgentString` = ICoreWebView2Settings2.UserAgent): desktop Edge for the profile browser, the
iPhone UA for the Reel preview.

Fake views only (offscreen, no WebView2), temp CMP_DATA_DIR, fake cookie values.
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
    os.environ["CMP_DATA_DIR"] = tempfile.mkdtemp(prefix="cmp_tests_v140_")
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


class UserAgentTests(unittest.TestCase):
    def setUp(self):
        from app import webview2_mobile

        self.module = webview2_mobile
        webview2_mobile.desktop_user_agent.cache_clear()

    def tearDown(self):
        self.module.desktop_user_agent.cache_clear()

    def test_desktop_user_agent_is_windows_edge_matching_the_runtime(self):
        with mock.patch.object(self.module, "webview2_runtime_major", lambda: 158):
            agent = self.module.desktop_user_agent()
        self.assertIn("Windows NT 10.0; Win64; x64", agent)
        self.assertIn("Chrome/158.0.0.0", agent)
        self.assertIn("Edg/158.0.0.0", agent)
        for mobile in ("iPhone", "Mobile", "Android"):
            self.assertNotIn(mobile, agent)

    def test_runtime_major_falls_back_without_a_registry_value(self):
        fake = mock.MagicMock()
        fake.OpenKey.side_effect = OSError("no key")
        with mock.patch.dict(sys.modules, {"winreg": fake}), mock.patch.object(self.module.sys, "platform", "win32"):
            self.assertEqual(self.module.webview2_runtime_major(), self.module.FALLBACK_RUNTIME_MAJOR)
        with mock.patch.object(self.module.sys, "platform", "linux"):
            self.assertEqual(self.module.webview2_runtime_major(), self.module.FALLBACK_RUNTIME_MAJOR)

    def test_apply_user_agent_only_on_views_that_support_it(self):
        class View:
            agent = None

            def setHttpUserAgentString(self, agent):
                self.agent = agent

        view = View()
        self.assertTrue(self.module.apply_user_agent(view, "UA"))
        self.assertEqual(view.agent, "UA")
        self.assertFalse(self.module.apply_user_agent(object(), "UA"))
        self.assertFalse(self.module.apply_user_agent(view, ""))

    def test_app_wide_mobile_flags_unchanged_for_the_video_preview(self):
        with mock.patch.dict(os.environ, {"WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS": ""}):
            self.module.configure_mobile_emulation()
            arguments = os.environ["WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS"]
        self.assertIn(f'--user-agent="{self.module.MOBILE_USER_AGENT}"', arguments)
        self.assertIn("--force-device-scale-factor=", arguments)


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

    class AgentView(QObject):
        """Fake QWebView that logs setHttpUserAgentString / setUrl / setCookie in one ordered list (no values)."""
        loadingChanged = Signal(object)
        urlChanged = Signal(QUrl)

        def __init__(self):
            super().__init__()
            self.events: list = []
            self._url = QUrl()

        def setHttpUserAgentString(self, agent):
            self.events.append(("agent", agent))

        def setUrl(self, url):
            self.events.append(("url", url.toString()))
            self._url = QUrl(url)
            if url.toString() == "about:blank":
                QTimer.singleShot(0, lambda: self.loadingChanged.emit(_Info("LoadSucceededStatus")))

        def url(self):
            return self._url

        def reload(self):
            pass

        def stop(self):
            pass

        def setCookie(self, domain, name, value):
            self.events.append(("cookie", domain, name))

        def runJavaScript(self, script, callback):
            callback(json.dumps({"href": "", "loginForm": False}))


@requires_qt
class ProfileBrowserDesktopAgentTests(unittest.TestCase):
    def setUp(self):
        from app import webview2_mobile
        from app.services.profile_urls import resolve_profile
        from app.widgets import profile_browser as module

        self.module = module
        self.desktop = webview2_mobile.desktop_user_agent()
        self.app = _app()
        self.views: list = []
        self.panel = module.ProfileBrowserPanel()
        self.panel.view_factory = self._make
        self.panel.open_external_url = lambda url: None
        self.panel.resize(900, 700)
        self.panel.show()
        self.fb = resolve_profile("Facebook", "https://www.facebook.com/absopretty", "@absopretty")
        self.ig = resolve_profile("Instagram", "", "@celestebarber")
        self.settle = mock.patch.object(module, "COOKIE_SETTLE_MS", 0)
        self.settle.start()
        self.loader = mock.patch("app.services.platform_sessions.load_cookies", lambda platform: [
            {"name": "c_user", "value": "FAKE1", "domain": ".facebook.com"}] if platform == "facebook" else [])
        self.loader.start()
        _pump(4)

    def tearDown(self):
        self.loader.stop()
        self.settle.stop()
        self.panel.close()
        self.panel.deleteLater()
        _pump(4)

    def _make(self, root):
        view = AgentView()
        self.views.append(view)
        return view, QWidget(root)

    def test_facebook_view_gets_the_desktop_agent_before_any_load(self):
        self.panel.open(self.fb, "@absopretty")
        _pump()
        view = self.views[-1]
        self.assertEqual(view.events[0], ("agent", self.desktop))
        self.assertEqual(view.events[1:], [
            ("url", "about:blank"),
            ("cookie", ".facebook.com", "c_user"),
            ("url", "https://www.facebook.com/absopretty"),       # www, never m.facebook.com
        ])
        self.assertNotIn("iPhone", self.desktop)

    def test_same_view_stays_desktop_for_other_platforms(self):
        self.panel.open(self.fb, "@absopretty")
        _pump()
        view = self.views[-1]
        self.panel.stop()
        self.panel.open(self.ig, "@celestebarber")
        _pump()
        self.assertEqual(len(self.views), 1)
        self.assertEqual([event for event in view.events if event[0] == "agent"], [("agent", self.desktop)])
        self.assertEqual(view.events[-1], ("url", "https://www.instagram.com/celestebarber/"))


@requires_qt
class VideoPreviewMobileAgentTests(unittest.TestCase):
    def test_reel_preview_browser_keeps_the_iphone_agent(self):
        from app import instagram_session as module
        from app.webview2_mobile import MOBILE_USER_AGENT

        _app()
        agents = []

        class FakeWebView:
            def setHttpUserAgentString(self, agent):
                agents.append(agent)

            def setCookie(self, *args):
                pass

            def deleteAllCookies(self):
                pass

        session = module.InstagramSession()
        with mock.patch.object(module, "QWebView", FakeWebView), \
                mock.patch.object(module, "find_native_webview2_plugin", lambda: (True, "")):
            session.browser()
            session.browser()                                       # created once, agent set once
        self.assertEqual(agents, [MOBILE_USER_AGENT])


if __name__ == "__main__":
    unittest.main()
