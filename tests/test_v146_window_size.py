"""Tests for v1.41.0 (test file v146) item 2: Settings > Interface size removed + minimum window size.

- The Interface size control and its setting usage are gone; a zoom value saved by an older version (any value, even
  a broken one) is ignored and removed, so old settings never crash and the scale is always automatic.
- The main window's minimum size is the default design size (1680 x 960), capped to the screen's available area
  (1920 x 1080 at 125 % = 1536 x ~824 logical px, at 150 % = 1280 x ~688), so it never shrinks below the design and
  is never larger than the screen; it may grow freely.

Offscreen QPA (its screen is small, so the cap applies here), temp CMP_DATA_DIR only.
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


class MinimumSizeMathTests(unittest.TestCase):
    def test_design_size_without_screen(self):
        from app import ui_scale

        self.assertEqual(ui_scale.DESIGN_WINDOW_SIZE, (1680, 960))
        self.assertEqual(ui_scale.minimum_window_size(), (1680, 960))
        self.assertEqual(ui_scale.minimum_window_size(None), (1680, 960))
        self.assertEqual(ui_scale.minimum_window_size((0, 0)), (1680, 960))     # unknown screen

    def test_capped_to_available_screen(self):
        from app import ui_scale

        self.assertEqual(ui_scale.minimum_window_size((1920, 1040)), (1680, 960))   # 100 %
        self.assertEqual(ui_scale.minimum_window_size((2560, 1400)), (1680, 960))   # big screen: design size
        self.assertEqual(ui_scale.minimum_window_size((1536, 824)), (1536, 824))    # 1920x1080 at 125 %
        self.assertEqual(ui_scale.minimum_window_size((1280, 688)), (1280, 688))    # 1920x1080 at 150 %
        self.assertEqual(ui_scale.minimum_window_size((1366, 728)), (1366, 728))    # small laptop


class SavedZoomTests(unittest.TestCase):
    def test_old_zoom_values_are_ignored_and_removed(self):
        from app import ui_scale

        for value in (1.25, 0.9, "abc", "", None, [1, 2]):
            settings = ui_scale._settings()
            settings.setValue(ui_scale.ZOOM_SETTING_KEY, value)
            settings.sync()
            self.assertEqual(ui_scale.load_zoom(), 1.0, repr(value))
            self.assertFalse(ui_scale._settings().contains(ui_scale.ZOOM_SETTING_KEY), repr(value))

    def test_interface_size_api_is_gone(self):
        from app import ui_scale

        self.assertFalse(hasattr(ui_scale, "ZOOM_CHOICES"))
        self.assertFalse(hasattr(ui_scale, "set_user_zoom"))
        self.assertFalse(hasattr(ui_scale, "save_zoom"))


@requires_qt
class SettingsPageTests(unittest.TestCase):
    def setUp(self):
        from app.pages.settings import SettingsPage

        self.app = _app()
        self.page = SettingsPage()
        self.page.resize(1600, 1000)
        self.page.show()
        _pump()

    def tearDown(self):
        self.page.close()
        self.page.deleteLater()
        _pump()

    def test_no_interface_size_control(self):
        from PySide6.QtWidgets import QComboBox, QLabel

        page = self.page
        self.assertFalse(hasattr(page, "ui_scale_combo"))
        self.assertIsNone(page.findChild(QWidget, "UiScaleControl"))
        self.assertEqual(page.tab_bar.findChildren(QComboBox), [])
        texts = [label.text().lower() for label in page.findChildren(QLabel)]
        self.assertFalse(any("interface size" in text for text in texts))
        self.assertIsNone(page.tab_bar.trailing)

    def test_tabs_one_row_and_wrap_without_trailing(self):
        bar = self.page.tab_bar
        centers = {b.mapTo(bar, b.rect().center()).y() for b in self.page.settings_tabs.values()}
        self.assertLessEqual(max(centers) - min(centers), 1)
        self.assertEqual(len(bar.rows_for(4000)), 1)
        rows = bar.rows_for(400)
        self.assertGreater(len(rows), 1)
        self.assertEqual(sum(len(r) for r in rows), len(self.page.settings_tabs))   # only the tabs, no extra row


@requires_qt
class MainWindowMinimumTests(unittest.TestCase):
    def setUp(self):
        from app.main_window import MainWindow

        self.app = _app()
        self.window = MainWindow()
        self.window.show()
        _pump()

    def tearDown(self):
        self.window.close()
        self.window.window_shadow.close()
        self.window.deleteLater()
        _pump()

    def _available(self):
        area = self.window.screen().availableGeometry()
        return area.width(), area.height()

    def test_minimum_is_design_size_capped_to_screen(self):
        from app import ui_scale

        expected = ui_scale.minimum_window_size(self._available())
        minimum = self.window.minimumSize()
        self.assertEqual((minimum.width(), minimum.height()), expected)
        self.assertLessEqual(minimum.width(), 1680)
        self.assertLessEqual(minimum.height(), 960)
        self.assertLessEqual(minimum.width(), self._available()[0])     # always fits on the screen
        self.assertLessEqual(minimum.height(), self._available()[1])

    def test_cannot_shrink_below_minimum_but_can_grow(self):
        minimum = self.window.minimumSize()
        self.window.resize(minimum.width() - 300, minimum.height() - 200)
        _pump()
        self.assertGreaterEqual(self.window.width(), minimum.width())
        self.assertGreaterEqual(self.window.height(), minimum.height())
        self.window.resize(minimum.width() + 900, minimum.height() + 500)
        _pump()
        self.assertEqual((self.window.width(), self.window.height()),
                         (minimum.width() + 900, minimum.height() + 500))

    def test_starts_at_minimum_inside_the_screen(self):
        area = self.window.screen().availableGeometry()
        window = self.window
        from app import ui_scale
        from app.main_window import MainWindow

        fresh = MainWindow()
        try:
            self.assertEqual((fresh.width(), fresh.height()), ui_scale.minimum_window_size(self._available()))
            self.assertGreaterEqual(fresh.x(), area.x())
            self.assertGreaterEqual(fresh.y(), area.y())
        finally:
            fresh.close()
            fresh.window_shadow.close()
            fresh.deleteLater()
        self.assertIsNotNone(window)

    def test_recaps_for_a_smaller_screen(self):
        from app import ui_scale

        with mock.patch.object(type(self.window), "_available_size", lambda _self: (1280, 688)):
            self.window._apply_minimum_size()
        self.assertEqual((self.window.minimumWidth(), self.window.minimumHeight()), (1280, 688))
        with mock.patch.object(type(self.window), "_available_size", lambda _self: (2560, 1400)):
            self.window._apply_minimum_size()
        self.assertEqual((self.window.minimumWidth(), self.window.minimumHeight()), ui_scale.DESIGN_WINDOW_SIZE)


if __name__ == "__main__":
    unittest.main()
