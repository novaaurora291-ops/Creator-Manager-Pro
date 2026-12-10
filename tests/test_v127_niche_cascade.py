"""Tests for v1.27.0: Video Manager "All Niches" cascading menu.

Menu rows + icons in order, menu directly below the button (left edges aligned), Hair & Beauty flyout right next to
its row (left when the app window has no room), heights clamped to the app window, sub-niche pick filters the table
and syncs the All Sub-Niches control (and back), "All Hair Sub-Niches" / "All Niches" reset semantics, keyboard,
extra rows for niches no group covers.

Temp CMP_DATA_DIR / stores only (real data never touched).
"""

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
    os.environ["CMP_DATA_DIR"] = tempfile.mkdtemp(prefix="cmp_tests_v127_")
if sys.platform == "win32":
    os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(os.environ.get("WINDIR", r"C:\\Windows"), "Fonts"))

try:
    from PySide6.QtCore import QPoint, QRect, Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication, QWidget, QVBoxLayout

    QT_ERROR = ""
except ImportError as error:  # pragma: no cover
    QT_ERROR = str(error)

requires_qt = unittest.skipIf(bool(QT_ERROR), f"Qt not available on this machine: {QT_ERROR}")

MENU = ["All Niches", "Hair & Beauty", "Comedy & Skits", "Lifestyle", "Tech & Gaming", "Fitness"]
ICONS = ["grid", "scissors", "smile", "coffee", "gamepad", "dumbbell"]
HAIR_FLYOUT = ["All Hair Sub-Niches", "Dreadlocks", "Silk Press", "Box Braids", "Twists", "Taper/Fade", "360 Waves",
               "Edge Control"]


def _app():
    app = QApplication.instance() or QApplication(sys.argv[:1])
    if not app.styleSheet():
        app.setStyleSheet((ROOT / "app" / "styles" / "theme.qss").read_text(encoding="utf-8"))
    return app


class NicheGroupMappingTests(unittest.TestCase):
    def test_groups_and_sub_niches(self):
        from app.data import niche_taxonomy as ng
        from app.data.sample_data import HAIR_NICHES

        self.assertEqual([group.label for group in ng.get_taxonomy()], MENU[1:])
        self.assertEqual([group.icon for group in ng.get_taxonomy()], ICONS[1:])
        self.assertEqual([ng.icon_for(label) for label in MENU[1:]], ICONS[1:])
        self.assertEqual(ng.icon_for("Education"), "tag")
        self.assertEqual(list(ng.HAIR_SUB_NICHES[:7]), HAIR_FLYOUT[1:])
        every = {name for names in HAIR_NICHES.values() for name in names}
        self.assertEqual(set(ng.HAIR_SUB_NICHES), every)                   # nothing lost, nothing invented
        self.assertEqual(len(ng.HAIR_SUB_NICHES), len(every))
        for category in HAIR_NICHES:
            self.assertEqual(ng.group_for_niche(category), "Hair & Beauty")
        self.assertEqual(ng.group_for_niche("Comedy"), "Comedy & Skits")
        self.assertEqual(ng.group_for_niche("fashion"), "Lifestyle")
        self.assertEqual(ng.group_for_niche("Tech"), "Tech & Gaming")
        self.assertEqual(ng.group_for_niche("Health"), "Fitness")
        self.assertEqual(ng.group_for_niche("Braids & Locs tutorials"), "Hair & Beauty")   # keyword fallback
        self.assertIsNone(ng.group_for_niche("Education"))
        self.assertEqual(ng.group_for_sub_niche("Edge Control"), "Hair & Beauty")
        self.assertEqual(ng.extra_niches(["Comedy", "Education", "Automotive", "Education", ""]),
                         ["Education", "Automotive"])
        self.assertTrue(ng.niche_matches("Styling & Care", "Hair & Beauty"))
        self.assertFalse(ng.niche_matches("Comedy", "Hair & Beauty"))
        self.assertTrue(ng.niche_matches("Education", "Education"))
        self.assertTrue(ng.niche_matches("anything", "All"))


@requires_qt
class NicheCascadeTests(unittest.TestCase):
    def setUp(self):
        import app.storage.creator_store as creator_module
        import app.storage.library_store as library_module

        self.app = _app()
        self.data = tempfile.mkdtemp(prefix="cmp_v127_videos_")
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

    def _page(self, width=1400, height=900):
        from app.pages.videos import VideosPage

        host = QWidget()
        layout = QVBoxLayout(host)
        layout.setContentsMargins(0, 0, 0, 0)
        page = VideosPage()
        layout.addWidget(page)
        host.resize(width, height)
        host.move(40, 30)
        host.show()
        self.app.processEvents()
        self.widgets.append(host)
        return page

    @staticmethod
    def _window_rect(widget):
        window = widget.window()
        return QRect(window.mapToGlobal(QPoint(0, 0)), window.size())

    def _open_hair(self, button):
        button.showPopup()
        popup = button.popup
        popup.open_flyout(popup.row_for_label("Hair & Beauty"))
        self.app.processEvents()
        return popup

    def _click_flyout(self, popup, text):
        texts = popup.flyout_texts()
        item = popup.flyout.list.item(texts.index(text))
        popup.flyout.list.scrollToItem(item)
        rect = popup.flyout.list.visualItemRect(item)
        QTest.mouseClick(popup.flyout.list.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
                         rect.center())
        self.app.processEvents()

    def test_menu_reads_the_central_taxonomy(self):
        from app.data import niche_taxonomy as ng

        custom = (ng.NicheGroup("Pets", "smile", ("Pets",), (), ("Dogs", "Cats"), "All Pet Sub-Niches"),)
        with mock.patch.object(ng, "get_taxonomy", lambda: custom):
            page = self._page()
            button = page.filter_combos["niche"]
            button.showPopup()
            self.assertEqual(button.popup.menu_texts()[:2], ["All Niches", "Pets"])   # + stored niches as extra rows
            button.popup.open_flyout(1)
            self.assertEqual(button.popup.flyout_texts(), ["All Pet Sub-Niches", "Dogs", "Cats"])
            button.popup.hide()

    def test_menu_rows_icons_and_chevrons_in_order(self):
        from app.widgets.niche_filter import HAS_SUB_ROLE, ICON_ROLE

        page = self._page()
        button = page.filter_combos["niche"]
        self.assertEqual(button.currentText(), "All Niches")
        button.click()
        self.app.processEvents()
        popup = button.popup
        self.assertTrue(popup.isVisible())
        self.assertEqual(popup.menu_texts(), MENU)
        rows = range(popup.menu.list.count())
        self.assertEqual([popup.menu.list.item(r).data(ICON_ROLE) for r in rows], ICONS)
        self.assertEqual([bool(popup.menu.list.item(r).data(HAS_SUB_ROLE)) for r in rows],
                         [False, True, False, False, False, False])
        popup.set_hover(1)
        self.assertEqual(popup.active_row(), 1)                    # hovered row is the pale-lime one
        popup.hide()

    def test_menu_opens_directly_below_button_left_aligned(self):
        page = self._page()
        button = page.filter_combos["niche"]
        button.showPopup()
        popup = button.popup
        menu = popup.menu_global_rect()
        below = button.mapToGlobal(QPoint(0, button.height()))
        self.assertEqual(menu.left(), below.x())
        self.assertTrue(0 <= menu.top() - below.y() <= 8)
        self.assertEqual(popup.geometry(), menu)                    # no flyout yet: the popup is just the menu
        self.assertTrue(self._window_rect(button).contains(menu))
        popup.hide()

    def test_flyout_opens_right_of_hair_row_with_sub_niches(self):
        from app.widgets.niche_filter import GAP

        page = self._page()
        button = page.filter_combos["niche"]
        popup = self._open_hair(button)
        self.assertEqual(popup.flyout_texts()[:8], HAIR_FLYOUT)
        self.assertEqual(popup.flyout_side, "right")
        menu, flyout = popup.menu_global_rect(), popup.flyout_global_rect()
        self.assertEqual(flyout.left(), menu.right() + 1 + GAP)
        row = popup.menu.list.item(popup.row_for_label("Hair & Beauty"))
        row_rect = popup.menu.list.visualItemRect(row)
        row_top = popup.menu.list.viewport().mapToGlobal(row_rect.topLeft()).y()
        first = popup.flyout.list.visualItemRect(popup.flyout.list.item(0))
        first_top = popup.flyout.list.viewport().mapToGlobal(first.topLeft()).y()
        self.assertLessEqual(abs(first_top - row_top), 2)           # first flyout row lines up with Hair & Beauty
        self.assertEqual(popup.geometry(), menu.united(flyout))
        self.assertTrue(popup.flyout.list.verticalScrollBar().maximum() > 0)   # more sub-niches -> slim scrollbar
        self.assertEqual(popup.active_row(), popup.row_for_label("Hair & Beauty"))
        popup.set_hover(popup.row_for_label("Comedy & Skits"))
        popup._settle_hover()
        self.assertFalse(popup.flyout.isVisible())                  # a row without sub-niches closes the flyout
        popup.hide()

    def test_flyout_opens_left_when_app_window_has_no_room(self):
        page = self._page()
        button = page.filter_combos["niche"]
        bounds = self._window_rect(button)
        below = button.mapToGlobal(QPoint(0, button.height()))
        narrow = QRect(bounds.left(), bounds.top(), below.x() - bounds.left() + 232 + 60, bounds.height())
        narrow.setLeft(below.x() - 400)
        with mock.patch.object(type(button.popup), "_window_bounds", lambda self: narrow):
            popup = self._open_hair(button)
            self.assertEqual(popup.flyout_side, "left")
            menu, flyout = popup.menu_global_rect(), popup.flyout_global_rect()
            self.assertLess(flyout.right(), menu.left())
            self.assertTrue(narrow.contains(flyout))
            popup.hide()

    def test_heights_clamped_to_app_window(self):
        page = self._page(1280, 760)
        button = page.filter_combos["niche"]
        below = button.mapToGlobal(QPoint(0, button.height()))
        bounds = self._window_rect(button)
        small = QRect(bounds.left(), bounds.top(), bounds.width(), below.y() - bounds.top() + 150)
        with mock.patch.object(type(button.popup), "_window_bounds", lambda self: small):
            popup = self._open_hair(button)
            menu, flyout = popup.menu_global_rect(), popup.flyout_global_rect()
            self.assertLessEqual(menu.bottom(), small.bottom())
            self.assertTrue(small.contains(flyout))
            self.assertLess(menu.height(), 6 * 34)                 # clamped: the menu scrolls
            self.assertTrue(popup.menu.list.verticalScrollBar().maximum() > 0)
            popup.hide()
        # the real window at 1280x760: both panels fit fully inside it
        popup = self._open_hair(button)
        self.assertTrue(bounds.contains(popup.menu_global_rect()))
        self.assertTrue(bounds.contains(popup.flyout_global_rect()))
        popup.hide()

    def test_pick_sub_niche_filters_table_and_syncs_sub_control(self):
        page = self._page()
        button = page.filter_combos["niche"]
        popup = self._open_hair(button)
        self._click_flyout(popup, "Edge Control")
        self.assertFalse(popup.isVisible())
        self.assertEqual((page.filters["niche"], page.filters["sub_niche"]), ("Hair & Beauty", "Edge Control"))
        self.assertEqual(button.currentText(), "Hair & Beauty")
        self.assertEqual(page.filter_combos["sub_niche"].currentText(), "Edge Control")
        self.assertEqual(button.text(), "Hair && Beauty")             # shown as "Hair & Beauty" (no mnemonic)
        rows = page._filtered_videos()
        self.assertTrue(rows)
        self.assertTrue(all("Edge Control" in video.sub_niches for video in rows))
        expected = [v for v in page.videos if "Edge Control" in v.sub_niches]
        self.assertEqual(len(rows), len(expected))
        # reopening shows the selection in context (flyout open, Edge Control lime)
        button.showPopup()
        self.assertTrue(popup.flyout.isVisible())
        self.assertEqual(popup.flyout_group, "Hair & Beauty")
        popup.hide()

    def test_all_hair_sub_niches_clears_only_sub_and_all_niches_resets_both(self):
        page = self._page()
        button = page.filter_combos["niche"]
        popup = self._open_hair(button)
        self._click_flyout(popup, "Dreadlocks")
        self.assertEqual(page.filters["sub_niche"], "Dreadlocks")
        popup = self._open_hair(button)
        self._click_flyout(popup, "All Hair Sub-Niches")
        self.assertEqual((page.filters["niche"], page.filters["sub_niche"]), ("Hair & Beauty", "All"))
        self.assertEqual(page.filter_combos["sub_niche"].currentText(), "All Sub-Niches")
        hair_count = len(page._filtered_videos(ignore_tab=True))
        self.assertEqual(hair_count, len(page.videos))              # demo videos are all hair categories
        # All Niches row
        button.showPopup()
        item = popup.menu.list.item(0)
        QTest.mouseClick(popup.menu.list.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
                         popup.menu.list.visualItemRect(item).center())
        self.app.processEvents()
        self.assertEqual((page.filters["niche"], page.filters["sub_niche"]), ("All", "All"))
        self.assertEqual(button.currentText(), "All Niches")
        self.assertFalse(popup.isVisible())

    def test_sub_niche_control_changes_reflect_in_cascade(self):
        page = self._page()
        button = page.filter_combos["niche"]
        combo = page.filter_combos["sub_niche"]
        combo.setCurrentText("Box Braids")                          # from All Niches
        self.assertEqual((button.niche, button.sub_niche), ("Hair & Beauty", "Box Braids"))
        self.assertEqual(page.filters["niche"], "Hair & Beauty")
        self.assertTrue(all("Box Braids" in v.sub_niches for v in page._filtered_videos()))
        combo.setCurrentText("All Sub-Niches")
        self.assertEqual((button.niche, button.sub_niche), ("Hair & Beauty", "All"))
        # a niche without sub-niches leaves only "All Sub-Niches" in the control
        button.pick("Comedy & Skits", "All")
        self.assertEqual([combo.itemText(i) for i in range(combo.count())], ["All Sub-Niches"])
        self.assertEqual(page._filtered_videos(ignore_tab=True), [])
        page.clear_filters()
        self.assertEqual((button.niche, button.sub_niche), ("All", "All"))
        self.assertGreater(combo.count(), 8)

    def test_keyboard_navigation_picks_edge_control(self):
        page = self._page()
        button = page.filter_combos["niche"]
        button.showPopup()
        popup = button.popup
        for key in (Qt.Key.Key_Down, Qt.Key.Key_Down, Qt.Key.Key_Right):
            QTest.keyClick(popup, key)
        self.assertTrue(popup.flyout.isVisible())
        for _ in range(7):
            QTest.keyClick(popup, Qt.Key.Key_Down)
        QTest.keyClick(popup, Qt.Key.Key_Return)
        self.app.processEvents()
        self.assertEqual((page.filters["niche"], page.filters["sub_niche"]), ("Hair & Beauty", "Edge Control"))

    def test_saved_videos_other_niches_and_extra_rows(self):
        from app.storage.library_store import VideoRecord, library_store

        store = library_store()
        store.add_video(VideoRecord(creator_username="@ali.reels", platform="Instagram", title="Gym prank",
                                    url="https://www.instagram.com/reel/V127A/", niche="Comedy"))
        store.add_video(VideoRecord(creator_username="@dailyfacts", platform="Instagram", title="Fact",
                                    url="https://www.instagram.com/reel/V127B/", niche="Education"))
        page = self._page()
        button = page.filter_combos["niche"]
        button.showPopup()
        self.assertEqual(button.popup.menu_texts(), MENU + ["Education"])
        button.popup.hide()
        button.pick("Comedy & Skits", "All")
        self.assertEqual([v.caption for v in page._filtered_videos()], ["Gym prank"])
        button.pick("Education", "All")
        self.assertEqual([v.caption for v in page._filtered_videos()], ["Fact"])
        # the Education video goes away -> its row goes, the filter resets
        store.delete_video(store.list_videos()[1].id)
        page.reload_saved_videos()
        self.assertEqual(button.labels(), MENU)
        self.assertEqual(page.filters["niche"], "All")


if __name__ == "__main__":
    unittest.main()
