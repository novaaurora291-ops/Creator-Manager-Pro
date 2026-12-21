"""Tests for v1.42.3 (test file v150): in-app browser Back / Forward arrows and the full, editable address bar.

Creators > Open Creator Page and My Assets > Open Asset share ``app.widgets.profile_browser.ProfileBrowserPanel``:
- Back / Forward step through the web history of this open only (disabled when there is nothing in that direction,
  never back into the about:blank boot page or an earlier creator);
- the address bar shows the full current URL on every navigation; Enter opens a typed / pasted URL ("https://" added
  when the scheme is missing); Esc restores the current URL.

The native WebView2 is replaced by a fake view with a real back / forward history (offscreen). Temp CMP_DATA_DIR only.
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
    os.environ["CMP_DATA_DIR"] = tempfile.mkdtemp(prefix="cmp_tests_v150_")
if sys.platform == "win32":
    os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(os.environ.get("WINDIR", r"C:\\Windows"), "Fonts"))

try:
    from PySide6.QtCore import QObject, Qt, QTimer, QUrl, Signal
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication, QWidget

    QT_ERROR = ""
except ImportError as error:  # pragma: no cover
    QT_ERROR = str(error)

requires_qt = unittest.skipIf(bool(QT_ERROR), f"Qt not available on this machine: {QT_ERROR}")
VIDEO = "https://www.youtube.com/watch?v=dQw4w9WgXcQ&list=PL0123456789abcdef"


def _app():
    app = QApplication.instance() or QApplication(sys.argv[:1])
    if not app.styleSheet():
        app.setStyleSheet((ROOT / "app" / "styles" / "theme.qss").read_text(encoding="utf-8"))
    return app


def _pump(times: int = 6):
    app = _app()
    for _ in range(times):
        app.processEvents()
        QTest.qWait(5)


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


if not QT_ERROR:
    class HistoryView(QObject):
        """Fake QWebView with a browser history (setUrl truncates forward entries, like WebView2)."""

        loadingChanged = Signal(object)
        urlChanged = Signal(QUrl)

        def __init__(self):
            super().__init__()
            self.history: list[str] = []
            self.index = -1
            self.calls: list = []

        def _go_to(self, url: str) -> None:
            self.urlChanged.emit(QUrl(url))
            QTimer.singleShot(0, lambda: self.loadingChanged.emit(_Info("LoadSucceededStatus")))

        def setUrl(self, url):
            text = url.toString()
            self.calls.append(("setUrl", text))
            self.history = self.history[: self.index + 1] + [text]
            self.index = len(self.history) - 1
            self._go_to(text)

        def url(self):
            return QUrl(self.history[self.index]) if self.index >= 0 else QUrl()

        def canGoBack(self):
            return self.index > 0

        def canGoForward(self):
            return self.index < len(self.history) - 1

        def goBack(self):
            self.calls.append(("goBack", ""))
            if self.canGoBack():
                self.index -= 1
                self._go_to(self.history[self.index])

        def goForward(self):
            self.calls.append(("goForward", ""))
            if self.canGoForward():
                self.index += 1
                self._go_to(self.history[self.index])

        def click_link(self, url: str) -> None:
            """In-page navigation (pushState / link click): a new history entry without setUrl."""
            self.history = self.history[: self.index + 1] + [url]
            self.index = len(self.history) - 1
            self._go_to(url)

        def reload(self):
            self.calls.append(("reload", ""))

        def stop(self):
            self.calls.append(("stop", ""))

        def setCookie(self, domain, name, value):
            pass

        def runJavaScript(self, script, callback):
            if script.endswith("location.href"):  # the v1.42.3 URL poll (v1.62.0: after the reel seek script)
                callback(self.history[self.index] if self.index >= 0 else "about:blank")
                return
            callback(json.dumps({"href": "", "loginForm": False}))

        def spa_push(self, url: str) -> None:
            """pushState navigation: like the real webview2 plugin, NO urlChanged and url() stays stale."""
            self.stale = self.url()
            self.history = self.history[: self.index + 1] + [url]
            self.index = len(self.history) - 1


@requires_qt
class BrowserNavTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from app.widgets import profile_browser

        cls._settle = profile_browser.COOKIE_SETTLE_MS
        profile_browser.COOKIE_SETTLE_MS = 0

    @classmethod
    def tearDownClass(cls):
        from app.widgets import profile_browser

        profile_browser.COOKIE_SETTLE_MS = cls._settle

    def setUp(self):
        from app.services.profile_urls import resolve_profile
        from app.widgets.profile_browser import ProfileBrowserPanel

        self.app = _app()
        self.views: list = []
        self.panel = ProfileBrowserPanel()

        def make(root):
            view = HistoryView()
            self.views.append(view)
            return view, QWidget(root)

        self.panel.view_factory = make
        self.panel.open_external_url = lambda url: None
        self.panel.resize(1100, 700)
        self.panel.show()
        self.target = resolve_profile("YouTube", "https://www.youtube.com/@mrbeast", "@mrbeast")
        self.patch = mock.patch("app.services.platform_sessions.load_cookies", lambda platform: [])
        self.patch.start()
        _pump()

    def tearDown(self):
        self.patch.stop()
        self.panel.close()
        self.panel.deleteLater()
        _pump()

    def _open(self, target=None):
        self.panel.open(target or self.target, "@mrbeast")
        _pump(12)
        return self.views[-1]

    def _enabled(self):
        return self.panel.nav_back_button.isEnabled(), self.panel.nav_forward_button.isEnabled()

    def test_arrows_sit_between_back_to_creators_and_the_address_bar(self):
        layout = self.panel.back_button.parentWidget().layout().itemAt(0).layout()
        order = [layout.itemAt(i).widget() for i in range(layout.count())]
        self.assertEqual(order[:4], [self.panel.back_button, self.panel.nav_back_button,
                                     self.panel.nav_forward_button, self.panel.url_bar])
        self.assertIn("Back to Creators", self.panel.back_button.text())
        self.assertEqual(self.panel.nav_back_button.objectName(), "ProfileBrowserNav")
        self.assertEqual(self.panel.nav_back_button.toolTip(), "Back")
        self.assertEqual(self.panel.nav_forward_button.toolTip(), "Forward")
        self.assertTrue(self.panel.refresh_button.isVisibleTo(self.panel))      # Refresh stays

    def test_arrows_disabled_before_any_history(self):
        self.assertEqual(self._enabled(), (False, False))
        self._open()
        self.assertEqual(self._enabled(), (False, False))     # the profile page: no back into about:blank

    def test_back_forward_enable_state_and_steps(self):
        view = self._open()
        view.click_link(VIDEO)
        _pump()
        self.assertEqual(self._enabled(), (True, False))
        self.panel.nav_back_button.click()
        _pump()
        self.assertEqual(view.url().toString(), "https://www.youtube.com/@mrbeast")
        self.assertEqual(self.panel.url_field.url(), "https://www.youtube.com/@mrbeast")
        self.assertEqual(self._enabled(), (False, True))
        self.panel.nav_forward_button.click()
        _pump()
        self.assertEqual(self.panel.url_field.url(), VIDEO)
        self.assertEqual(self._enabled(), (True, False))

    def test_new_navigation_clears_forward(self):
        view = self._open()
        view.click_link(VIDEO)
        _pump()
        self.panel.go_back()
        _pump()
        view.click_link("https://www.youtube.com/@mrbeast/shorts")
        _pump()
        self.assertEqual(self._enabled(), (True, False))

    def test_never_steps_back_into_an_earlier_open(self):
        self._open()
        self.panel.stop()
        self.assertEqual(self._enabled(), (False, False))
        view = self._open()                       # same view: history holds the first open + about:blank
        self.assertTrue(view.canGoBack())
        self.assertEqual(self._enabled(), (False, False))
        self.panel.go_back()
        self.assertNotIn(("goBack", ""), view.calls)

    def test_in_page_pushstate_navigation_is_picked_up_by_the_url_poll(self):
        view = self._open()
        view.spa_push(VIDEO)                       # YouTube opens a video without a new document
        self.assertEqual(self.panel.url_field.url(), "https://www.youtube.com/@mrbeast")
        self.panel._poll_url()
        _pump()
        self.assertEqual(self.panel.url_field.url(), VIDEO)
        self.assertEqual(self.panel.current_url(), VIDEO)     # Open External / Refresh use the page on screen
        self.assertEqual(self._enabled(), (True, False))
        self.panel.go_back()                       # popstate: the fake emits urlChanged, the real one is polled
        _pump()
        self.assertEqual(self.panel.url_field.url(), "https://www.youtube.com/@mrbeast")
        self.assertEqual(self._enabled(), (False, True))

    def test_url_poll_runs_on_a_timer(self):
        from app.widgets import profile_browser

        self.assertTrue(self.panel.url_poll.isActive())
        self.assertEqual(self.panel.url_poll.interval(), profile_browser.URL_POLL_MS)

    def test_full_url_updates_on_every_navigation(self):
        view = self._open()
        self.assertEqual(self.panel.url_field.url(), "https://www.youtube.com/@mrbeast")
        view.click_link(VIDEO)
        _pump()
        self.assertEqual(self.panel.url_field.url(), VIDEO)
        self.assertEqual(self.panel.url_field.toolTip(), VIDEO)
        self.assertEqual(self.panel.url_field.text(), VIDEO)      # wide enough: not elided
        self.assertFalse(self.panel.url_field.isReadOnly())

    def test_long_url_elides_when_not_focused_full_on_focus(self):
        view = self._open()
        self.panel.resize(560, 600)
        _pump()
        long_url = VIDEO + "&t=42s&pp=" + "x" * 160
        view.click_link(long_url)
        _pump()
        field = self.panel.url_field
        self.assertNotEqual(field.text(), long_url)
        self.assertTrue(field.text().endswith("…"))
        self.assertEqual(field.toolTip(), long_url)
        field.setFocus()
        _pump()
        self.assertEqual(field.text(), long_url)

    def test_enter_navigates_and_adds_scheme(self):
        view = self._open()
        field = self.panel.url_field
        field.setFocus()
        _pump()
        field.selectAll()
        QTest.keyClicks(field, "www.instagram.com/celestebarber/")
        QTest.keyClick(field, Qt.Key.Key_Return)
        _pump()
        self.assertEqual(view.calls[-1], ("setUrl", "https://www.instagram.com/celestebarber/"))
        self.assertEqual(field.url(), "https://www.instagram.com/celestebarber/")
        self.assertEqual(self._enabled(), (True, False))         # back to the profile

    def test_pasted_full_url_is_opened_as_is(self):
        view = self._open()
        self.panel.navigate_to("  http://example.com/page?a=1  ")
        _pump()
        self.assertEqual(view.calls[-1], ("setUrl", "http://example.com/page?a=1"))

    def test_invalid_text_restores_current_url(self):
        view = self._open()
        loads = len(view.calls)
        for text in ("", "not a url", "javascript:alert(1)", "about:blank"):
            self.panel.navigate_to(text)
            _pump()
            self.assertEqual(self.panel.url_field.url(), "https://www.youtube.com/@mrbeast")
        self.assertEqual(len(view.calls), loads)

    def test_escape_restores_current_url(self):
        self._open()
        field = self.panel.url_field
        field.setFocus()
        _pump()
        field.selectAll()
        QTest.keyClicks(field, "typing something")
        self.assertEqual(field.text(), "typing something")
        QTest.keyClick(field, Qt.Key.Key_Escape)
        self.assertEqual(field.text(), "https://www.youtube.com/@mrbeast")

    def test_typing_is_not_clobbered_by_page_url_changes(self):
        view = self._open()
        field = self.panel.url_field
        field.setFocus()
        _pump()
        field.selectAll()
        QTest.keyClicks(field, "example.org")
        view.click_link(VIDEO)
        _pump()
        self.assertEqual(field.text(), "example.org")
        self.assertEqual(field.url(), VIDEO)

    def test_normalize_typed_url(self):
        from app.widgets.profile_browser import normalize_typed_url

        self.assertEqual(normalize_typed_url("youtube.com/@x"), "https://youtube.com/@x")
        self.assertEqual(normalize_typed_url("https://a.com/b"), "https://a.com/b")
        self.assertEqual(normalize_typed_url("//a.com"), "https://a.com")
        self.assertEqual(normalize_typed_url("ftp://a.com"), "")
        self.assertEqual(normalize_typed_url("two words"), "")
        self.assertEqual(normalize_typed_url("file:///C:/x"), "")


@requires_qt
class SharedPanelTests(unittest.TestCase):
    def test_assets_and_creators_use_the_same_panel(self):
        import inspect

        from app.pages import assets, creators

        self.assertIn("ProfileBrowserPanel(", inspect.getsource(assets))
        self.assertIn("ProfileBrowserPanel(", inspect.getsource(creators))

    def test_arrow_right_icon_exists(self):
        from app.resources.icons import _PATHS

        self.assertIn("arrow-right", _PATHS)


if __name__ == "__main__":
    unittest.main()
