"""Tests for v1.50.0 (test file v162): My Assets > Recent Performance "Details ›" opens Performance as a page.

The Performance view is a page inside My Assets (no QDialog): it hides the grid and the Details panel, shows a
"← Back" button + breadcrumb "My Assets › <asset> › Performance", and Back / Esc return to exactly where the user was
(same asset selected, Details panel open, grid scroll kept). Temp LibraryStore / CMP_DATA_DIR only; no network.
"""

import os as _cmp_os  # v1.56.1: cmp_* temp folders of this module are removed when the tests end
import sys as _cmp_sys
_cmp_sys.path.insert(0, _cmp_os.path.dirname(_cmp_os.path.abspath(__file__)))
import _temp_cleanup  # noqa: E402,F401
import os

os.environ.setdefault("CMP_DEMO_DATA", "1")  # the grid needs enough cards to scroll

import shutil
import sys
import tempfile
import unittest
from datetime import timedelta
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
if not os.environ.get("CMP_DATA_DIR"):
    os.environ["CMP_DATA_DIR"] = tempfile.mkdtemp(prefix="cmp_tests_v162_")

from tests.test_v147_asset_performance import NOW, QT_ERROR, _app, _pump, seed  # noqa: E402

requires_qt = unittest.skipIf(bool(QT_ERROR), f"Qt not available on this machine: {QT_ERROR}")


@requires_qt
class PerformancePageTests(unittest.TestCase):
    def setUp(self):
        from app.pages.assets import AssetsPage
        from app.services.asset_import import STORE_ID_OFFSET
        from app.storage.library_store import AssetRecord, LibraryStore
        from app.widgets.asset_performance import PerformancePage

        self.app = _app()
        PerformancePage.thumbnails_enabled = False
        self.tmp = Path(tempfile.mkdtemp(prefix="cmp_v162_"))
        self.store = LibraryStore(self.tmp / "creators.db")
        self.yt = self.store.add_asset(AssetRecord(name="GTA Daily", platform="YouTube", handle="@gtadaily",
                                                   youtube_channel_id="UCTlqYXP37sSJL5wE0MEbEYw", page_type="Channel",
                                                   last_sync_at=NOW.isoformat(), sync_status="OK"))
        seed(self.store, self.yt.id, extra_capture=(NOW - timedelta(days=2)).isoformat())
        self.ident = STORE_ID_OFFSET + self.yt.id
        self.external = []
        self.patchers = [mock.patch("PySide6.QtGui.QDesktopServices.openUrl",
                                    side_effect=lambda url: self.external.append(url)),
                         mock.patch("webbrowser.open", side_effect=lambda *a, **k: self.external.append(a))]
        for patcher in self.patchers:
            patcher.start()
        self.page = AssetsPage(store=self.store)
        self.page.creators_override = []
        self.page.sync_in_background = False
        self.page.resize(1400, 760)
        self.page.show()
        _pump()
        self.page.select_asset(self.ident)
        _pump()

    def tearDown(self):
        from app.widgets.asset_performance import PerformancePage

        PerformancePage.thumbnails_enabled = True
        self.page.close_performance()
        for patcher in self.patchers:
            patcher.stop()
        self.page.close()
        self.page.deleteLater()
        _pump()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _open(self):
        self.page.details.performance.details_link.click()
        _pump()
        return self.page.performance_page

    def test_opens_as_page_not_dialog(self):
        from PySide6.QtWidgets import QDialog

        from app.widgets.asset_performance import PerformancePage

        before = {id(w) for w in self.app.topLevelWidgets()}
        perf = self._open()
        self.assertIsInstance(perf, PerformancePage)
        self.assertNotIsInstance(perf, QDialog)
        self.assertFalse(perf.isWindow())
        self.assertIs(self.page.performance_dialog, perf)               # old attribute name still works
        self.assertTrue(self.page.performance_open)
        self.assertIs(self.page.view_stack.currentWidget(), perf)
        self.assertTrue(perf.isVisible())
        self.assertFalse(self.page.cards_scroll.isVisible())             # grid hidden
        self.assertFalse(self.page.details_scroll.isVisible())           # Details panel hidden
        self.assertEqual([w for w in self.app.topLevelWidgets() if isinstance(w, QDialog) and w.isVisible()], [])
        new_windows = [w for w in self.app.topLevelWidgets() if id(w) not in before and w.isVisible()]
        self.assertEqual(new_windows, [])
        self.assertFalse(hasattr(perf, "close_button"))                  # no X: Back replaces it
        self.assertGreaterEqual(perf.width(), self.page.width() - 2)     # full width of My Assets

    def test_breadcrumb_and_header(self):
        perf = self._open()
        self.assertEqual(perf.breadcrumb_text, "My Assets \u203a GTA Daily \u203a Performance")
        self.assertEqual(perf.breadcrumb.toolTip(), perf.breadcrumb_text)
        self.assertEqual(perf.back_button.text().strip(), "Back")
        self.assertTrue(perf.back_button.isVisible())
        self.assertIn("Performance — GTA Daily", perf.title.text())
        self.assertEqual(perf.subtitle.text(), "(YouTube Channel)")
        self.assertEqual(perf.range_combo.currentText(), "Last 30 days")
        self.assertEqual(set(perf.kpi), {"views", "avg", "uploads", "engagement"})
        self.assertEqual(len(perf.rows), 4)
        self.assertIn("Source: YouTube RSS", perf.last_sync.text())
        self.assertTrue(perf.sync_button.isVisible())
        self.assertTrue(perf.export_button.isVisible())

    def test_back_restores_grid_selection_panel_and_scroll(self):
        bar = self.page.cards_scroll.verticalScrollBar()
        if bar.maximum() > 0:
            bar.setValue(bar.maximum())
        scroll = bar.value()
        perf = self._open()
        perf.back_button.click()
        _pump()
        self.assertIsNone(self.page.performance_page)
        self.assertFalse(self.page.performance_open)
        self.assertIs(self.page.view_stack.currentWidget(), self.page.browse_view)
        self.assertIs(self.page.center_stack.currentWidget(), self.page.main)
        self.assertTrue(self.page.cards_scroll.isVisible())
        self.assertTrue(self.page.details_scroll.isVisible())
        self.assertEqual(self.page.selected_id, self.ident)
        self.assertEqual(self.page.details.asset.identifier, self.ident)
        self.assertEqual(bar.value(), scroll)
        selected = [card.asset.identifier for card in self.page.cards if card.property("selected")]
        self.assertEqual(selected, [self.ident])

    def test_escape_goes_back(self):
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest

        perf = self._open()
        QTest.keyClick(perf, Qt.Key.Key_Escape)
        _pump()
        self.assertIsNone(self.page.performance_page)
        self.assertTrue(self.page.cards_scroll.isVisible())
        self.assertTrue(self.page.details_scroll.isVisible())
        perf = self._open()
        QTest.keyClick(perf.range_combo, Qt.Key.Key_Escape)                # Esc from a child too
        _pump()
        self.assertIsNone(self.page.performance_page)

    def test_reopen_replaces_page_and_open_video_stays_in_app(self):
        first = self._open()
        second = self.page.open_performance(self.ident)
        _pump()
        self.assertIsNot(first, second)
        self.assertEqual(self.page.view_stack.count(), 2)                 # browse view + one Performance page
        opened = []
        self.page.asset_browser.open = lambda target, username="": opened.append(target)
        second.rows[0]["open"].click()
        _pump()
        self.assertEqual(opened[0].url, "https://www.youtube.com/watch?v=v01")
        self.assertIsNone(self.page.performance_page)
        self.assertIs(self.page.view_stack.currentWidget(), self.page.browse_view)
        self.assertIs(self.page.center_stack.currentWidget(), self.page.asset_browser)
        self.assertEqual(self.external, [])

    def test_sync_now_refreshes_page(self):
        perf = self._open()
        calls = []
        self.page.youtube_fetch = lambda url: calls.append(url) or (_ for _ in ()).throw(OSError("offline"))
        perf.sync_button.click()
        _pump()
        self.assertEqual(len(calls), 1)
        self.assertIs(self.page.performance_page, perf)
        self.assertTrue(self.page.performance_open)
        self.assertEqual(len(perf.rows), 4)

    def test_narrow_window_fits(self):
        perf = self._open()
        self.assertLessEqual(perf.minimumSizeHint().width(), 900 - 36)    # never widens My Assets (900 px window)
        self.assertLessEqual(perf.minimumSizeHint().height(), 640)

    def test_styles_in_theme(self):
        qss = (ROOT / "app" / "styles" / "theme.qss").read_text(encoding="utf-8")
        for name in ("QWidget#PerformancePage", "QPushButton#PerfBackButton", "QLabel#PerfBreadcrumb"):
            self.assertIn(name, qss)
        self.assertNotIn("QDialog#PerformanceDialog", qss)
        source = (ROOT / "app" / "widgets" / "asset_performance.py").read_text(encoding="utf-8")
        self.assertNotIn("QDialog", source.split("PerformanceDialog = PerformancePage")[0].replace(
            "not a QDialog", ""))


if __name__ == "__main__":
    unittest.main()
