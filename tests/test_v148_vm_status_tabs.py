"""Tests for v1.42.1 (test file v148): Video Manager underline status tabs (owner mockup A).

Underline tabs replace the boxed chips: icon + label + count pill (Failed soft red, Downloading soft blue, others
light grey), active tab bold with a 3 px lime underline and a lime pill, a light baseline under the row, one line that
scrolls horizontally at narrow widths (tabs never shrink / elide). Filtering and "Label (count)" text unchanged.
Temp CMP_DATA_DIR only.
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
    os.environ["CMP_DATA_DIR"] = tempfile.mkdtemp(prefix="cmp_tests_v148_")
if sys.platform == "win32":
    os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(os.environ.get("WINDIR", r"C:\\Windows"), "Fonts"))

try:
    from PySide6.QtWidgets import QApplication

    QT_ERROR = ""
except ImportError as error:  # pragma: no cover
    QT_ERROR = str(error)

requires_qt = unittest.skipIf(bool(QT_ERROR), f"Qt not available on this machine: {QT_ERROR}")

LABELS = ("All Videos", "Pending Download", "Downloading", "Downloaded", "Failed", "Pending Upload", "Scheduled",
          "Uploaded", "Favorites", "Music Swap")          # v1.65.6 Music Swap tab


def _app():
    app = QApplication.instance() or QApplication(sys.argv[:1])
    if not app.styleSheet():
        app.setStyleSheet((ROOT / "app" / "styles" / "theme.qss").read_text(encoding="utf-8"))
    return app


class SplitTextTests(unittest.TestCase):
    def test_split(self):
        from app.widgets.status_tabs import split_text

        self.assertEqual(split_text("All Videos (720)"), ("All Videos", "720"))
        self.assertEqual(split_text("Pending Download (1,204)"), ("Pending Download", "1,204"))
        self.assertEqual(split_text("Favorites"), ("Favorites", ""))

    def test_every_status_has_an_existing_icon(self):
        from app.resources.icons import _PATHS
        from app.widgets.status_tabs import STATUS_ICONS

        for label in LABELS:
            self.assertIn(STATUS_ICONS[label], _PATHS, label)


@requires_qt
class StatusTabsPageTests(unittest.TestCase):
    def setUp(self):
        import app.storage.creator_store as creator_module
        import app.storage.library_store as library_module

        self.app = _app()
        self.env = mock.patch.dict(os.environ, {"CMP_DATA_DIR": tempfile.mkdtemp(prefix="cmp_v148_")})
        self.env.start()
        creator_module._store = None
        library_module._store = None
        self.pages = []

    def tearDown(self):
        import app.storage.creator_store as creator_module
        import app.storage.library_store as library_module

        for page in self.pages:
            page.close()
            page.deleteLater()
        self.app.processEvents()
        self.env.stop()
        creator_module._store = None
        library_module._store = None

    def _page(self, width=1500):
        from app.pages.videos import VideosPage

        page = VideosPage()
        page.resize(width, 900)
        page.show()
        self.app.processEvents()
        self.pages.append(page)
        return page

    def test_tabs_are_underline_tabs_with_counts(self):
        from app.widgets.status_tabs import StatusTab

        page = self._page()
        self.assertEqual(tuple(page.status_buttons), LABELS)
        for label, tab in page.status_buttons.items():
            self.assertIsInstance(tab, StatusTab)
            self.assertEqual(tab.objectName(), "StatusTab")
            self.assertEqual(tab.label, label)
            self.assertRegex(tab.text(), rf"^{label} \(\d+\)$")      # old text contract kept
            self.assertTrue(tab.count.isdigit())
        self.assertEqual(page.tabs_scroll.objectName(), "StatusTabsScroll")
        self.assertEqual(page.tabs_scroll.widget().objectName(), "StatusTabsRow")
        sheet = self.app.styleSheet()
        self.assertIn("QWidget#StatusTabsRow", sheet)
        self.assertIn("border-bottom: 1px solid #E6E6DF", sheet)          # thin light baseline
        self.assertNotIn("CategoryChip", {t.objectName() for t in page.status_buttons.values()})

    def test_pill_colours_and_active_state(self):
        from app.widgets.status_tabs import PILL_ACTIVE, PILL_COLORS, PILL_DEFAULT, UNDERLINE, UNDERLINE_PX

        page = self._page()
        tabs = page.status_buttons
        self.assertTrue(tabs["All Videos"].isChecked())
        self.assertEqual(tabs["All Videos"].pill_colors(), PILL_ACTIVE)
        self.assertEqual(tabs["Failed"].pill_colors(), PILL_COLORS["Failed"])
        self.assertEqual(tabs["Downloading"].pill_colors(), PILL_COLORS["Downloading"])
        self.assertEqual(tabs["Scheduled"].pill_colors(), PILL_DEFAULT)
        self.assertEqual(UNDERLINE_PX, 3)
        self.assertEqual(UNDERLINE, "#A7E526")
        image = tabs["All Videos"].grab().toImage()
        bottom = image.pixelColor(image.width() // 2, image.height() - 2)
        self.assertEqual(bottom.name().upper(), UNDERLINE)                   # lime underline painted
        image = tabs["Scheduled"].grab().toImage()
        self.assertNotEqual(image.pixelColor(image.width() // 2, image.height() - 2).name().upper(), UNDERLINE)

    def test_click_filters_like_before(self):
        page = self._page()
        tabs = page.status_buttons
        tabs["Failed"].click()
        self.app.processEvents()
        self.assertEqual(page.active_tab, "Failed")
        self.assertTrue(tabs["Failed"].isChecked())
        self.assertFalse(tabs["All Videos"].isChecked())
        self.assertTrue(all(v.download_status == "Failed" for v in page._filtered_videos()))
        self.assertEqual(len(page._filtered_videos()), int(tabs["Failed"].count))
        self.assertEqual(tabs["Failed"].pill_colors()[0], "#D7FF59")         # active -> lime pill
        tabs["Favorites"].click()
        self.assertTrue(all(v.favorite for v in page._filtered_videos()))
        page.clear_filters()
        self.assertTrue(tabs["All Videos"].isChecked())

    def test_one_line_no_clipping_scrolls_when_narrow(self):
        page = self._page(1500)
        row = page.tabs_scroll.widget()
        tops = {t.mapTo(row, t.rect().topLeft()).y() for t in page.status_buttons.values()}
        self.assertEqual(len(tops), 1)                                         # one line
        for tab in page.status_buttons.values():
            self.assertGreaterEqual(tab.width(), tab.sizeHint().width())      # never squeezed / elided
            self.assertLessEqual(tab.height(), page.tabs_scroll.viewport().height())
        page.resize(700, 900)
        self.app.processEvents()
        for tab in page.status_buttons.values():
            self.assertGreaterEqual(tab.width(), tab.sizeHint().width())
        self.assertGreater(page.tabs_scroll.horizontalScrollBar().maximum(), 0)   # reachable by scrolling

    def test_bold_width_reserved(self):
        page = self._page()
        tab = page.status_buttons["Pending Upload"]
        before = tab.sizeHint().width()
        tab.click()
        self.app.processEvents()
        self.assertEqual(tab.sizeHint().width(), before)                       # no jump when it becomes active


if __name__ == "__main__":
    unittest.main()
