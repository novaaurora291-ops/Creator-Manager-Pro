"""Tests for v1.39.1: the Creators page has no category chip strip any more.

The "All (N)" / niche / "Favorites" chip strip (and its horizontal scrollbar) under the page header is gone; the
Creator Grid / List and the Creator Details panel start directly under the header with their top edges aligned.
Niche and Favorites filtering stay reachable from the top-right Filter Creators (funnel) panel: Main Niche and
"Favorite Creators Only" filter the grid, Apply / Reset Filters / Clear Filters handle them, and the funnel's
active state counts them.

Temp CreatorStore / CMP_DATA_DIR only (the real creators.db is never touched).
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
    os.environ["CMP_DATA_DIR"] = tempfile.mkdtemp(prefix="cmp_tests_v142_")
if sys.platform == "win32":
    os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(os.environ.get("WINDIR", r"C:\\Windows"), "Fonts"))

try:
    from PySide6.QtWidgets import QApplication

    QT_ERROR = ""
except ImportError as error:  # pragma: no cover
    QT_ERROR = str(error)

requires_qt = unittest.skipIf(bool(QT_ERROR), f"Qt not available on this machine: {QT_ERROR}")

RECORDS = (
    # username, niche, favorite
    ("barber1", "Barber & Modern Cuts", True),
    ("barber2", "Barber & Modern Cuts", False),
    ("braids1", "Protective & Textured", True),
    ("braids2", "Protective & Textured", False),
    ("comedy1", "Comedy", False),
)


def _app():
    app = QApplication.instance() or QApplication(sys.argv[:1])
    if not app.styleSheet():
        app.setStyleSheet((ROOT / "app" / "styles" / "theme.qss").read_text(encoding="utf-8"))
    return app


@requires_qt
class CreatorsNoStripTests(unittest.TestCase):
    def setUp(self):
        from app.data.sample_data import Creator
        from app.pages import creators as module
        from app.storage.creator_store import CreatorStore

        self.app = _app()
        self.tmp = Path(tempfile.mkdtemp(prefix="cmp_v142_creators_"))
        self.store = CreatorStore(self.tmp / "creators.db")
        for index, (name, niche, favorite) in enumerate(RECORDS):
            self.store.add(Creator(username=name, niche=niche, followers="12K", views="0", videos=0, pending=0,
                                   avatar=index % 6, platform="Instagram", source="manual", favorite=favorite))
        with mock.patch.object(module, "creator_store", lambda: self.store):
            self.container = module.CreatorsPageContainer()
        self.container.resize(1600, 950)
        self.container.show()
        self.page = self.container.page
        self.panel = self.container.filter_panel
        self._pump()
        self.addCleanup(self._close)

    def _close(self):
        self.container.close()
        self.container.deleteLater()
        self.app.processEvents()

    def _pump(self, rounds: int = 4):
        for _ in range(rounds):
            self.app.processEvents()

    def _open_panel(self):
        self.container.open_filter_panel()
        self.panel.animation.stop()
        self._pump()

    def _visible(self) -> list[str]:
        return sorted(creator.username.lstrip("@") for creator in self.page._filtered_creators())

    def _filter_active(self) -> bool:
        return bool(self.page.filter_button.property("active"))

    # ----- the strip is gone
    def test_strip_is_gone(self):
        from PySide6.QtWidgets import QPushButton, QScrollArea

        page = self.page
        for name in ("chip_scroll", "chips_layout", "category_buttons", "category_group", "favorites_button",
                     "set_category", "set_favorites_only"):
            self.assertFalse(hasattr(page, name), name)
        self.assertEqual([w for w in page.findChildren(QScrollArea) if w.objectName() == "CategoryScroll"], [])
        chips = [b for b in page.findChildren(QPushButton) if b.objectName() in ("CategoryChip", "FavoriteChip")]
        self.assertEqual(chips, [])
        texts = [b.text() for b in page.findChildren(QPushButton) if b.isVisible()]
        self.assertFalse(any(text.startswith("All (") for text in texts), texts)
        self.assertFalse(any("Favorites (" in text for text in texts), texts)
        self.assertFalse(page.advanced_chip_scroll.isVisible())   # no filters -> no active-filter row either

    # ----- layout: grid / list and Creator Details start right under the header, tops aligned
    def test_gallery_and_details_top_aligned_under_header(self):
        from app import ui_scale

        page = self.page
        page.select_creator("@barber1")
        self._pump()
        for mode in ("grid", "list"):
            page.set_view_mode(mode)
            self._pump()
            self.assertTrue(page.details_scroll.isVisible(), mode)
            header_bottom = page.heading.mapTo(page, page.heading.rect().bottomLeft()).y()
            header_bottom = max(header_bottom, page.controls.mapTo(page, page.controls.rect().bottomLeft()).y())
            gallery_top = page.center_stack.mapTo(page, page.center_stack.rect().topLeft()).y()
            details_top = page.details_scroll.mapTo(page, page.details_scroll.rect().topLeft()).y()
            self.assertEqual(gallery_top, details_top, mode)
            gap = gallery_top - header_bottom
            self.assertGreaterEqual(gap, 0, mode)
            self.assertLessEqual(gap, ui_scale.px(page.outer_layout.spacing()) + 8, mode)   # no strip-sized gap

    # ----- Favorites via the funnel
    def test_favorites_filter_via_funnel(self):
        self._open_panel()
        panel = self.panel
        self.assertEqual(panel.favorites.text(), "Favorite Creators Only")
        self.assertFalse(panel.favorites.isChecked())
        panel.favorites.checkbox.click()
        self.assertTrue(panel.favorites.isChecked())
        panel.apply_button.click()
        self._pump()
        self.assertTrue(self.page.advanced_filters.favorites_only)
        self.assertEqual(self._visible(), ["barber1", "braids1"])
        self.assertTrue(self._filter_active())                          # the funnel counts it as active
        self.assertTrue(self.page.advanced_chip_scroll.isVisibleTo(self.page))

        # toggling a favourite updates the filtered results (same creator.favorite logic the chip used)
        self.page.toggle_favorite("@barber2")
        self._pump()
        self.assertEqual(self._visible(), ["barber1", "barber2", "braids1"])

        # the panel re-opens with the box ticked; Reset Filters clears it and the grid
        self._open_panel()
        self.assertTrue(panel.favorites.isChecked())
        panel.reset_button.click()
        self._pump()
        self.assertFalse(panel.favorites.isChecked())
        self.assertFalse(self.page.advanced_filters.favorites_only)
        self.assertEqual(len(self._visible()), len(RECORDS))
        self.assertFalse(self._filter_active())

    # ----- niche via the funnel
    def test_niche_filter_via_funnel(self):
        self._open_panel()
        panel = self.panel
        panel.main_niche.setCurrentIndex(panel.main_niche.findData("barber-cuts"))
        panel.apply_button.click()
        self._pump()
        self.assertEqual(self.page.advanced_filters.main_niche, "barber-cuts")
        self.assertEqual(self._visible(), ["barber1", "barber2"])
        self.assertTrue(self._filter_active())

        # niche + favourites combine
        self._open_panel()
        panel.favorites.checkbox.click()
        panel.apply_button.click()
        self._pump()
        self.assertEqual(self._visible(), ["barber1"])

        # Clear Filters (empty state / page) resets both
        self.page.clear_filters()
        self._pump()
        self.assertEqual(len(self._visible()), len(RECORDS))
        self.assertFalse(self._filter_active())
        self._open_panel()
        self.assertEqual(panel.main_niche.currentData(), "All")
        self.assertFalse(panel.favorites.isChecked())

    def test_view_state_keeps_funnel_filters(self):
        from app.widgets.advanced_filter import AdvancedFilterState

        page = self.page
        page.apply_advanced_filters(AdvancedFilterState(main_niche="braids-locs", favorites_only=True))
        state = page.capture_view_state()
        self.assertFalse(hasattr(state, "category"))
        page.clear_filters()
        page.restore_view_state(state)
        self._pump()
        self.assertEqual(self._visible(), ["braids1"])
        self.assertTrue(self._filter_active())


if __name__ == "__main__":
    unittest.main()
