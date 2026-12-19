"""Tests for v1.23.0: Creators pagination bar + Video Manager "All Creators" multi-select filter.

Creators: live counter for 34 creators ("Showing 1–30 of 34 creators" / "Showing 31–34 of 34 creators"),
Previous / Next enabled state, lime active page button, page-size selector, reset to page 1 when the search,
a filter or the page size changes, bar centred directly under the cards grid.
Video Manager: dropdown below the button (310-340 px), search filtering (with / without @), "All Creators" first and
serial numbers, multi-select OR filtering of videos, ticks kept across search changes, "All Creators" reset, the old
``setCurrentText`` API.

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
    os.environ["CMP_DATA_DIR"] = tempfile.mkdtemp(prefix="cmp_tests_v123_")
if sys.platform == "win32":
    os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(os.environ.get("WINDIR", r"C:\\Windows"), "Fonts"))

try:
    from PySide6.QtWidgets import QApplication

    QT_ERROR = ""
except ImportError as error:  # pragma: no cover
    QT_ERROR = str(error)

requires_qt = unittest.skipIf(bool(QT_ERROR), f"Qt not available on this machine: {QT_ERROR}")

NICHES = ("Barber & Modern Cuts", "Comedy", "Protective & Textured")


def _app():
    app = QApplication.instance() or QApplication(sys.argv[:1])
    if not app.styleSheet():
        app.setStyleSheet((ROOT / "app" / "styles" / "theme.qss").read_text(encoding="utf-8"))
    return app


class PaginationMathTests(unittest.TestCase):
    def test_bounds_and_text(self):
        from app.widgets.pagination import page_bounds, page_numbers, showing_text

        self.assertEqual(page_bounds(34, 1, 30), (1, 0, 30, 2))
        self.assertEqual(page_bounds(34, 2, 30), (2, 30, 34, 2))
        self.assertEqual(page_bounds(34, 9, 30), (2, 30, 34, 2))   # clamped
        self.assertEqual(page_bounds(0, 3, 30), (1, 0, 0, 1))
        self.assertEqual(showing_text(34, 0, 30), "Showing 1–30 of 34 creators")
        self.assertEqual(showing_text(34, 30, 34), "Showing 31–34 of 34 creators")
        self.assertEqual(showing_text(0, 0, 0), "Showing 0 of 0 creators")
        self.assertEqual(page_numbers(1, 2), [1, 2])
        self.assertEqual(page_numbers(5, 20), [1, None, 4, 5, 6, None, 20])


@requires_qt
class CreatorsPaginationTests(unittest.TestCase):
    def setUp(self):
        from app.data.sample_data import Creator
        from app.storage.creator_store import CreatorStore

        self.app = _app()
        self.tmp = Path(tempfile.mkdtemp(prefix="cmp_v123_creators_"))
        self.store = CreatorStore(self.tmp / "creators.db")
        for index in range(34):
            niche = NICHES[0] if index < 24 else NICHES[1] if index < 30 else NICHES[2]
            self.store.add(Creator(username=f"pager{index:02d}", niche=niche, followers="12K", views="0", videos=0,
                                   pending=0, avatar=index % 6, platform="Instagram", source="manual"))
        self.widgets = []

    def tearDown(self):
        for widget in self.widgets:
            widget.close()
            widget.deleteLater()
        self.app.processEvents()

    def _page(self):
        from app.pages import creators as module

        with mock.patch.object(module, "creator_store", lambda: self.store):
            page = module.CreatorsPage()
        page.resize(1500, 950)
        page.show()
        self.app.processEvents()
        self.widgets.append(page)
        return page

    def test_counter_for_34_creators_on_pages_1_and_2(self):
        page = self._page()
        bar = page.pagination
        self.assertEqual(len(page.creators), 34)
        self.assertEqual(page.page_size, 30)
        self.assertEqual(bar.size_combo.currentText(), "30 / page")
        self.assertEqual(bar.counter.text(), "Showing 1–30 of 34 creators")
        self.assertEqual(len(page.cards), 30)
        self.assertEqual(bar.page_labels(), ["1", "2"])
        self.assertEqual(bar.active_page_button().text(), "1")
        bar.page_buttons[1].click()
        self.assertEqual(page.current_page, 2)
        self.assertEqual(bar.counter.text(), "Showing 31–34 of 34 creators")
        self.assertEqual(len(page.cards), 4)
        self.assertEqual(bar.active_page_button().text(), "2")
        self.assertEqual({card.creator.username for card in page.cards},
                         {creator.username for creator in page._ordered_creators()[30:]})

    def test_prev_next_enabled_state(self):
        page = self._page()
        bar = page.pagination
        self.assertFalse(bar.prev_button.isEnabled())
        self.assertTrue(bar.next_button.isEnabled())
        bar.next_button.click()
        self.assertEqual(page.current_page, 2)
        self.assertTrue(bar.prev_button.isEnabled())
        self.assertFalse(bar.next_button.isEnabled())
        bar.next_button.click()               # disabled: nothing happens
        self.assertEqual(page.current_page, 2)
        bar.prev_button.click()
        self.assertEqual(page.current_page, 1)
        self.assertEqual(bar.counter.text(), "Showing 1–30 of 34 creators")
        page.set_page_size(60)                # one page: both arrows off
        self.assertFalse(bar.prev_button.isEnabled())
        self.assertFalse(bar.next_button.isEnabled())
        self.assertEqual(bar.counter.text(), "Showing 1–34 of 34 creators")

    def test_reset_to_page_1_on_search_filter_and_page_size(self):
        from dataclasses import replace

        page = self._page()
        bar = page.pagination
        page.go_to_page(2)
        page.search.setText("pager")              # search change
        self.assertEqual(page.current_page, 1)
        self.assertEqual(bar.counter.text(), "Showing 1–30 of 34 creators")
        page.go_to_page(2)
        page.apply_advanced_filters(replace(page.advanced_filters, main_niche="Barber & Modern Cuts"))  # niche (funnel)
        self.assertEqual(page.current_page, 1)
        self.assertEqual(bar.counter.text(), "Showing 1–24 of 24 creators")
        self.assertFalse(bar.next_button.isEnabled())
        page.apply_advanced_filters(replace(page.advanced_filters, main_niche="All"))
        page.go_to_page(2)
        page.apply_advanced_filters(replace(page.advanced_filters, platform="Instagram"))  # advanced filter
        self.assertEqual(page.current_page, 1)
        page.go_to_page(2)
        bar.set_page_size(12)                     # page-size selector (as the user picks it)
        self.assertEqual(page.page_size, 12)
        self.assertEqual(page.current_page, 1)
        self.assertEqual(bar.counter.text(), "Showing 1–12 of 34 creators")
        self.assertEqual(bar.page_labels(), ["1", "2", "3"])
        page.go_to_page(3)
        self.assertEqual(bar.counter.text(), "Showing 25–34 of 34 creators")
        page.clear_filters()
        self.assertEqual(page.current_page, 1)

    def test_bar_sits_centred_under_the_cards_grid(self):
        page = self._page()
        page.clear_selection()
        self.app.processEvents()
        bar, scroll = page.pagination, page.gallery_scroll
        self.assertTrue(bar.isVisible())
        bar_pos = bar.mapTo(page, bar.rect().topLeft())
        scroll_pos = scroll.mapTo(page, scroll.rect().topLeft())
        self.assertGreaterEqual(bar_pos.y(), scroll_pos.y() + scroll.height())        # below the grid
        bar_center = bar_pos.x() + bar.width() / 2
        grid_center = scroll_pos.x() + scroll.width() / 2
        self.assertLess(abs(bar_center - grid_center), 12)                           # centred on the grid

    def test_select_all_covers_every_page(self):
        page = self._page()
        page.select_all()
        self.assertEqual(len(page.checked_usernames), 34)
        page.go_to_page(2)
        self.assertEqual(len(page.checked_usernames), 34)   # paging keeps the selection
        self.assertEqual(len(page.selected_creators()), 34)


@requires_qt
class VideoCreatorFilterTests(unittest.TestCase):
    def setUp(self):
        import app.storage.creator_store as creator_module
        import app.storage.library_store as library_module

        self.app = _app()
        self.data = tempfile.mkdtemp(prefix="cmp_v123_videos_")
        self.env = mock.patch.dict(os.environ, {"CMP_DATA_DIR": self.data})
        self.env.start()
        creator_module._store = None
        library_module._store = None
        self.addCleanup(self._reset)
        self.widgets = []

    def _reset(self):
        import app.storage.creator_store as creator_module
        import app.storage.library_store as library_module

        for widget in self.widgets:
            widget.close()
            widget.deleteLater()
        self.app.processEvents()
        self.env.stop()
        creator_module._store = None
        library_module._store = None

    def _page(self):
        from app.pages.videos import VideosPage

        page = VideosPage()
        page.resize(1400, 900)
        page.show()
        self.app.processEvents()
        self.widgets.append(page)
        return page

    def test_dropdown_opens_below_with_search_rows_and_width(self):
        from app.widgets.creator_filter import ALL_LABEL

        page = self._page()
        button = page.filter_combos["creator"]
        self.assertEqual(button.currentText(), ALL_LABEL)
        button.click()
        self.app.processEvents()
        popup = button.popup
        self.assertTrue(popup.isVisible())
        self.assertTrue(310 <= popup.width() <= 340)
        below = button.mapToGlobal(button.rect().bottomLeft())
        self.assertEqual(popup.geometry().left(), below.x())
        self.assertTrue(0 <= popup.geometry().top() - below.y() <= 8)          # directly below the button
        self.assertEqual(popup.search.placeholderText(), "Search creator...")
        self.assertGreaterEqual(popup.search.width(), popup.width() - 24)      # full width
        texts = popup.row_texts()
        self.assertEqual(texts[0], ALL_LABEL)
        self.assertEqual(texts[1], f"1. {page._creator_usernames()[0]}")
        self.assertEqual(len(texts), len(page._creator_usernames()) + 1)
        popup.hide()

    def test_search_filtering(self):
        page = self._page()
        button = page.filter_combos["creator"]
        button.showPopup()
        popup = button.popup
        popup.search.setText("braid")
        self.assertEqual(set(popup.visible_usernames()), {"@braid.queen", "@braids.diary", "@heartbraids.kids"})
        self.assertNotIn("All Creators", popup.row_texts())   # the reset row only heads the full list
        popup.search.setText("@fade")
        self.assertEqual(popup.visible_usernames(), ["@fade.master"])
        self.assertEqual(popup.row_texts(), ["1. @fade.master"])
        popup.search.setText("zzz-nobody")
        self.assertEqual(popup.visible_usernames(), [])
        self.assertFalse(popup.empty_label.isHidden())
        popup.hide()

    def test_multi_select_filters_videos_with_or(self):
        page = self._page()
        button = page.filter_combos["creator"]
        all_count = len(page._filtered_videos())
        button.showPopup()
        popup = button.popup
        popup.activate_item(popup.item_for("@braid.queen"))
        shown = page._filtered_videos()
        self.assertEqual({video.username for video in shown}, {"@braid.queen"})
        popup.activate_item(popup.item_for("@fade.master"))
        shown = page._filtered_videos()
        self.assertEqual({video.username for video in shown}, {"@braid.queen", "@fade.master"})
        expected = sum(video.username in ("@braid.queen", "@fade.master") for video in page.videos)
        self.assertEqual(len(shown), expected)
        self.assertLess(len(shown), all_count)
        self.assertEqual(button.currentText(), "2 creators")
        self.assertTrue(popup.isVisible())                  # stays open for more ticks
        self.assertEqual(page.current_page, 1)
        popup.activate_item(popup.item_for("@braid.queen"))  # untick
        self.assertEqual({video.username for video in page._filtered_videos()}, {"@fade.master"})
        self.assertEqual(button.currentText(), "@fade.master")
        popup.hide()

    def test_selection_kept_across_search_changes_and_all_creators_resets(self):
        page = self._page()
        button = page.filter_combos["creator"]
        all_count = len(page._filtered_videos())
        button.showPopup()
        popup = button.popup
        popup.search.setText("braid")
        popup.activate_item(popup.item_for("@braid.queen"))
        popup.search.setText("waves")
        popup.activate_item(popup.item_for("@waves.world"))
        popup.search.setText("")
        self.assertEqual(set(button.selected_usernames()), {"@braid.queen", "@waves.world"})
        self.assertEqual({video.username for video in page._filtered_videos()}, {"@braid.queen", "@waves.world"})
        popup.search.setText("fade")                       # changing the search never drops ticks
        self.assertEqual(set(page.selected_creators), {"@braid.queen", "@waves.world"})
        popup.search.setText("")
        popup.activate_item(popup.item_for(None))          # "All Creators"
        self.assertEqual(button.selected_usernames(), [])
        self.assertEqual(button.currentText(), "All Creators")
        self.assertEqual(len(page._filtered_videos()), all_count)
        popup.hide()

    def test_legacy_set_current_text_and_clear_filters(self):
        page = self._page()
        button = page.filter_combos["creator"]
        button.setCurrentText("@fade.master")
        self.assertEqual({video.username for video in page._filtered_videos()}, {"@fade.master"})
        self.assertEqual(page.filters["creator"], "@fade.master")
        button.setCurrentText("All Creators")
        self.assertEqual(page.selected_creators, set())
        button.setCurrentText("braid.queen")               # without @
        self.assertEqual(page.selected_creators, {"@braid.queen"})
        page.clear_filters()
        self.assertEqual(button.selected_usernames(), [])
        self.assertEqual(page.selected_creators, set())
        self.assertEqual(page.filters["creator"], "All")


if __name__ == "__main__":
    unittest.main()
