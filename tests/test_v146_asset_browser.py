"""Tests for v1.41.0 (test file v146) item 1: My Assets > Open Asset opens the asset's page INSIDE the app.

The Asset Details "Open Asset" button and the card right-click "Open Asset" show the asset's platform page in the
app's own browser (the same ProfileBrowserPanel + WebView2 + saved session Creators uses for "Open Creator Page")
in place of the grid; "Back to Assets" restores the grid. The system browser (QDesktopServices) is never used.

The native WebView2 is replaced by a fake view (offscreen). Temp CMP_DATA_DIR / temp LibraryStore only.
"""

import os as _cmp_os  # v1.56.1: cmp_* temp folders of this module are removed when the tests end
import sys as _cmp_sys
_cmp_sys.path.insert(0, _cmp_os.path.dirname(_cmp_os.path.abspath(__file__)))
import _temp_cleanup  # noqa: E402,F401
import os

os.environ.setdefault("CMP_DEMO_DATA", "1")  # v1.46.2: these tests use the built-in sample data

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
    os.environ["CMP_DATA_DIR"] = tempfile.mkdtemp(prefix="cmp_tests_v146_")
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
        styles = ROOT / "app" / "styles"
        app.setStyleSheet((styles / "theme.qss").read_text(encoding="utf-8")
                          + (styles / "reports.qss").read_text(encoding="utf-8"))
    return app


def _pump(times: int = 6):
    for _ in range(times):
        _app().processEvents()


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

    class FakeView(QObject):
        loadingChanged = Signal(object)
        urlChanged = Signal(QUrl)

        def __init__(self):
            super().__init__()
            self.calls: list = []
            self._url = QUrl()

        def setUrl(self, url):
            self.calls.append(("setUrl", url.toString()))
            self._url = QUrl(url)
            if url.toString() == "about:blank":
                QTimer.singleShot(0, lambda: self.loadingChanged.emit(_Info("LoadSucceededStatus")))

        def url(self):
            return self._url

        def reload(self):
            self.calls.append(("reload", self._url.toString()))

        def stop(self):
            self.calls.append(("stop", ""))

        def setCookie(self, domain, name, value):
            pass

        def runJavaScript(self, script, callback):
            callback('{"href": "", "loginForm": false}')


def _factory(holder):
    def make(root):
        view = FakeView()
        holder.append(view)
        return view, QWidget(root)
    return make


def _loads(view) -> list:
    return [url for kind, url in view.calls if kind == "setUrl" and url != "about:blank"]


class AssetTargetTests(unittest.TestCase):
    def _asset(self, **changes):
        from dataclasses import replace

        from app.data.asset_data import Asset

        base = Asset(1, "Urban Cuts", "@urban.cuts", "Instagram", "Profile", "Monetized", 10, 5, (), "Active", "Hair",
                     "PK", "", "", "")
        return replace(base, **changes)

    def test_platform_pages(self):
        from app.widgets.assets import asset_target

        cases = {
            "Instagram": "https://www.instagram.com/urban.cuts/",
            "TikTok": "https://www.tiktok.com/@urban.cuts",
            "YouTube": "https://www.youtube.com/@urban.cuts",
            "Facebook": "https://www.facebook.com/urban.cuts",
        }
        for platform, url in cases.items():
            target = asset_target(self._asset(platform=platform))
            self.assertTrue(target.ok, platform)
            self.assertEqual(target.url, url)

    def test_youtube_channel_id_and_missing_handle(self):
        from app.widgets.assets import asset_target

        target = asset_target(self._asset(platform="YouTube", handle="", youtube_channel_id="UCabcdefghij"))
        self.assertTrue(target.ok)
        self.assertEqual(target.url, "https://www.youtube.com/channel/UCabcdefghij")
        missing = asset_target(self._asset(handle=""))
        self.assertFalse(missing.ok)
        self.assertTrue(missing.error)

    def test_no_external_browser_in_asset_code(self):
        for name in ("app/widgets/assets.py", "app/pages/assets.py"):
            source = (ROOT / name).read_text(encoding="utf-8")
            self.assertNotIn("QDesktopServices", source, name)
            self.assertNotIn("open_asset_url", source, name)


@requires_qt
class OpenAssetInAppTests(unittest.TestCase):
    def setUp(self):
        from app.pages.assets import AssetsPage
        from app.services.asset_import import STORE_ID_OFFSET
        from app.storage.library_store import AssetRecord, LibraryStore
        from app.widgets import profile_browser

        self.app = _app()
        self._settle, profile_browser.COOKIE_SETTLE_MS = profile_browser.COOKIE_SETTLE_MS, 0
        self.tmp = Path(tempfile.mkdtemp(prefix="cmp_v146_assets_"))
        self.store = LibraryStore(self.tmp / "creators.db")
        record = self.store.add_asset(AssetRecord(name="Urban Cuts", platform="Instagram", handle="@urban.cuts",
                                                  asset_type="Profile"))
        self.ident = STORE_ID_OFFSET + record.id
        self.page = AssetsPage(store=self.store)
        self.page.creators_override = []
        self.views = []
        self.page.asset_browser.view_factory = _factory(self.views)
        self.external = []
        self.patcher = mock.patch("PySide6.QtGui.QDesktopServices.openUrl",
                                  side_effect=lambda url: self.external.append(url))
        self.patcher.start()
        self.page.resize(1500, 950)
        self.page.show()
        self.page.select_asset(self.ident)
        _pump()

    def tearDown(self):
        from app.widgets import profile_browser

        self.patcher.stop()
        profile_browser.COOKIE_SETTLE_MS = self._settle
        self.page.close()
        self.page.deleteLater()
        _pump()

    def _wait_load(self):
        from PySide6.QtTest import QTest

        for _ in range(30):
            _pump(2)
            if self.views and _loads(self.views[0]):
                return
            QTest.qWait(20)

    def test_details_open_button_opens_in_app_browser(self):
        page = self.page
        self.assertIs(page.center_stack.currentWidget(), page.main)
        page.details.open_button.click()
        self._wait_load()
        self.assertTrue(page.asset_browser_open)
        self.assertIs(page.center_stack.currentWidget(), page.asset_browser)
        self.assertEqual(_loads(self.views[0]), ["https://www.instagram.com/urban.cuts/"])
        self.assertEqual(page.asset_browser.url_field.url(), "https://www.instagram.com/urban.cuts/")   # v1.42.3
        self.assertEqual(page.asset_browser.url_field.toolTip(), "https://www.instagram.com/urban.cuts/")
        self.assertIn("Back to Assets", page.asset_browser.back_button.text())
        self.assertFalse(page.details_scroll.isHidden())     # Asset Details stays on the right
        self.assertEqual(self.external, [])                  # never the system browser

    def test_back_to_assets_restores_grid(self):
        page = self.page
        page.open_asset(self.ident)
        self._wait_load()
        page.asset_browser.back_button.click()
        _pump()
        self.assertFalse(page.asset_browser_open)
        self.assertIs(page.center_stack.currentWidget(), page.main)
        self.assertIn(("stop", ""), self.views[0].calls)
        self.assertEqual(self.external, [])

    def test_context_menu_open_asset_is_in_app(self):
        page = self.page
        page._menu_open(self.ident)
        self._wait_load()
        self.assertTrue(page.asset_browser_open)
        self.assertEqual(self.external, [])

    def test_deleting_the_open_asset_closes_its_page(self):
        page = self.page
        page.open_asset(self.ident)
        self._wait_load()
        page._delete_assets([page._asset(self.ident)])
        _pump()
        self.assertFalse(page.asset_browser_open)

    def test_invalid_asset_shows_error_card_not_browser(self):
        from dataclasses import replace

        page = self.page
        asset = page._asset(self.ident)
        page.assets = [replace(asset, handle="") if a.identifier == self.ident else a for a in page.assets]
        page.open_asset(self.ident)
        _pump()
        self.assertTrue(page.asset_browser_open)
        self.assertEqual(page.asset_browser.state, "error")
        self.assertEqual(self.external, [])


if __name__ == "__main__":
    unittest.main()
