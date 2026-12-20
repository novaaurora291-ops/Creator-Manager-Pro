"""v1.34.0 "Auto (fits window)": the UI factor follows the window width AND height, and every reference page
(Dashboard, My Assets, Excel Sync, Reports, Settings) fits a maximized window without a page scrollbar."""

import os as _cmp_os  # v1.56.1: cmp_* temp folders of this module are removed when the tests end
import sys as _cmp_sys
_cmp_sys.path.insert(0, _cmp_os.path.dirname(_cmp_os.path.abspath(__file__)))
import _temp_cleanup  # noqa: E402,F401
import os

os.environ.setdefault("CMP_DEMO_DATA", "1")  # v1.46.2: these tests use the built-in sample data
import os
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("CMP_DATA_DIR", tempfile.mkdtemp(prefix="cmp_v134_tests_"))
if os.name == "nt" and os.environ.get("QT_QPA_PLATFORM") == "offscreen":
    os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts"))

from app import ui_scale  # noqa: E402

try:
    from PySide6.QtWidgets import QAbstractScrollArea, QApplication, QScrollArea

    QT_ERROR = ""
except Exception as error:  # pragma: no cover - machines without Qt
    QT_ERROR = str(error)

requires_qt = unittest.skipIf(bool(QT_ERROR), f"Qt not available: {QT_ERROR}")
ROOT = Path(__file__).resolve().parents[1]
PAGES = ("dashboard", "assets", "excel", "reports", "settings")


class FitFactorMathTests(unittest.TestCase):
    def test_height_caps_the_width_factor(self):
        self.assertEqual(ui_scale.scale_factor(1920, 1.0, 1040), 1.0)   # 1080p maximized (was 1.25 -> pages scrolled)
        self.assertEqual(ui_scale.scale_factor(1920, 1.0, 1080), 1.05)
        self.assertEqual(ui_scale.scale_factor(2560, 1.0, 1400), 1.4)   # 1440p maximized: unchanged
        self.assertEqual(ui_scale.scale_factor(3840, 1.0, 2100), 1.4)   # 4K @ 100 %: width cap (18 px)
        self.assertEqual(ui_scale.scale_factor(1920), 1.25)              # no height: the v1.30 width-only factor

    def test_floor_never_shrinks_text_below_the_design_size_physically(self):
        self.assertEqual(ui_scale.fit_floor(1.0), 1.0)
        self.assertEqual(ui_scale.fit_floor(1.25), 0.8)
        self.assertEqual(ui_scale.fit_floor(1.5), 0.7)
        self.assertEqual(ui_scale.fit_floor(2.0), ui_scale.MIN_FIT_FACTOR)
        self.assertEqual(ui_scale.scale_factor(1366, 1.0, 728), 1.0)          # small 100 % laptop: stays 1.0
        self.assertEqual(ui_scale.scale_factor(1536, 1.0, 832, 1.25), 0.8)    # 1080p @ 125 % maximized
        self.assertEqual(ui_scale.scale_factor(1280, 1.0, 693, 1.5), 0.7)     # 1080p @ 150 % maximized
        self.assertEqual(ui_scale.scale_factor(2048, 1.0, 1112, 1.25), 1.1)   # 1440p @ 125 %
        self.assertEqual(ui_scale.scale_factor(1707, 1.0, 925, 1.5), 0.9)     # 1440p @ 150 %
        for width, height, ratio in ((1536, 832, 1.25), (1280, 693, 1.5), (1920, 1040, 1.0)):
            factor = ui_scale.scale_factor(width, 1.0, height, ratio)
            self.assertGreaterEqual(13 * factor * ratio, 13 - 1e-6)  # physical base font >= 13 px

    def test_zoom_still_multiplies(self):
        self.assertEqual(ui_scale.scale_factor(2560, 1.25, 1400), ui_scale.MAX_FACTOR)
        self.assertEqual(ui_scale.scale_factor(1920, 0.9, 1040), 0.9)
        self.assertEqual(ui_scale.scale_factor(1920, 1.1, 1040), 1.1)


def page_overflow(window, key: str) -> list[str]:
    """Visible scroll areas of a page that can scroll (the My Assets card grid may: extra records)."""
    window.navigate(key)
    for _ in range(4):
        QApplication.processEvents()
    page = window.stack.currentWidget()
    issues = []
    for area in [page] + page.findChildren(QAbstractScrollArea):
        if not isinstance(area, QScrollArea) or not area.isVisible():
            continue
        if area.objectName() == "AssetCardsScroll":
            continue
        vertical, horizontal = area.verticalScrollBar().maximum(), area.horizontalScrollBar().maximum()
        if vertical > 0 or horizontal > 0:
            issues.append(f"{key}: {area.objectName() or type(area).__name__} v+{vertical} h+{horizontal}")
    return issues


@requires_qt
class FitWindowPageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        from PySide6.QtGui import QFont

        cls.previous_qss = cls.app.styleSheet()
        cls.previous_font = cls.app.font()
        cls.app.setStyle("Fusion")
        cls.app.setFont(QFont("Segoe UI", 10))
        styles = ROOT / "app" / "styles"
        cls.base_qss = "".join((styles / name).read_text(encoding="utf-8") + "\n"
                               for name in ("theme.qss", "reports.qss", "excel_sync.qss") if (styles / name).is_file())
        cls.scaler = ui_scale.install(cls.app, cls.base_qss, zoom=1.0, debounce_ms=0)
        from app.main_window import MainWindow

        cls.window = MainWindow()
        cls.window.show()

    @classmethod
    def tearDownClass(cls):
        cls.window.close()
        cls.window.window_shadow.close()
        cls.window.deleteLater()
        ui_scale.uninstall()
        cls.app.setStyleSheet(cls.previous_qss)
        cls.app.setFont(cls.previous_font)
        cls.app.processEvents()

    def _resize(self, width, height):
        self.window.resize(width, height)
        for _ in range(3):
            self.app.processEvents()
        self.scaler.flush()
        for _ in range(4):
            self.app.processEvents()

    def test_maximized_pages_fit_without_a_page_scrollbar(self):
        # 1829 x 990 design px is the tightest maximized canvas (1080p @ 150 %, 1440p @ 100 % is 1829 x 1000)
        for width, height in ((1829, 990), (1920, 1040), (2560, 1400)):
            self._resize(width, height)
            issues = []
            for key in PAGES:
                issues += page_overflow(self.window, key)
            self.assertEqual(issues, [], f"{width}x{height} f={ui_scale.current_factor()}")

    def test_asset_grid_shows_only_complete_rows(self):
        for width, height in ((1829, 990), (2560, 1400)):
            self._resize(width, height)
            self.window.navigate("assets")
            assets = self.window.stack.currentWidget().page
            for _ in range(4):
                self.app.processEvents()
            if not assets.cards:
                self.skipTest("no asset cards")
            complete, partial = assets.visible_card_rows()
            self.assertGreaterEqual(complete, 1)
            self.assertEqual(partial, 0, f"{width}x{height}")
            low = ui_scale.px(assets.cards[0].MIN_HEIGHT)
            self.assertGreaterEqual(assets.cards[0].height(), low)

    def test_settings_tabs_one_row_and_gemini_two_rows(self):
        self._resize(1829, 990)
        self.window.navigate("settings")
        settings = self.window.stack.currentWidget().page
        for _ in range(4):
            self.app.processEvents()
        bar = settings.tab_bar
        centers = {button.mapTo(bar, button.rect().center()).y() for button in settings.settings_tabs.values()}
        self.assertLessEqual(max(centers) - min(centers), 1)  # tabs aligned in one row
        self.assertFalse(hasattr(settings, "ui_scale_combo"))   # v1.41.0: Interface size removed
        settings.show_settings_tab("Platform Accounts")
        for _ in range(4):
            self.app.processEvents()
        self.assertEqual(settings.gemini_bar._layout_mode, "card")   # v1.58.0: Gemini AI is a one-column card
        self.assertEqual(settings.platform_section._columns, 2)  # 2 x 2 platform tiles

    def test_restored_window_wraps_instead_of_horizontal_scrolling(self):
        self._resize(1366, 728)
        for key in PAGES:
            self.window.navigate(key)
            for _ in range(3):
                self.app.processEvents()
            page = self.window.stack.currentWidget()
            for area in [page] + page.findChildren(QAbstractScrollArea):
                if isinstance(area, QScrollArea) and area.isVisible():
                    self.assertEqual(area.horizontalScrollBar().maximum(), 0, f"{key} {area.objectName()}")
        settings = self.window.stack.currentWidget().page
        self.assertGreaterEqual(settings.tab_bar.rows_layout.count(), 1)


if __name__ == "__main__":
    unittest.main()
