"""Tests for v1.27.0: Video Manager "All Niches" cascading menu (updated in v1.29 for the 10-niche DB taxonomy).

Menu rows + icons in order (10 DB niches, each with a sub-niche chevron), menu directly below the button (left edges
aligned), Braids & Locs flyout right next to its row (left when the app window has no room), heights clamped to the
app window, sub-niche pick (Hair Styling > Edge Control) filters the table and syncs the All Sub-Niches control (and
back), "All Braids & Locs Sub-Niches" / "All Niches" reset semantics, keyboard, extra rows for unmatched niches.

Temp CMP_DATA_DIR / stores only (real data never touched).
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

MENU = ["All Niches", "Barber Cuts", "Braids & Locs", "Hair Styling", "Kids Hairstyles", "Transformations",
        "Comedy & Skits", "Fashion & Beauty", "Lifestyle & Food", "Fitness", "Tech & Gaming"]
ICONS = ["grid", "scissors", "infinity", "brush", "baby", "wand-sparkles", "laugh", "shirt", "utensils-crossed",
         "dumbbell", "gamepad-2"]
BRAIDS_FLYOUT = ["All Braids & Locs Sub-Niches", "Box Braids", "Knotless Braids", "Cornrows", "Stitch Braids",
                 "Heart Braids", "Twists", "Dreadlocks", "Faux Locs", "Loc Retwist", "Starter Locs"]
FLYOUT_GROUP = "Braids & Locs"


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
        self.assertEqual(list(ng.sub_niches_for(FLYOUT_GROUP)), BRAIDS_FLYOUT[1:])
        self.assertEqual(sum(len(group.sub_niches) for group in ng.get_taxonomy()), 83)
        # every old hair sub-niche maps to a new one, except Durags/Bonnets (kept as text, never dropped)
        old = {name for names in HAIR_NICHES.values() for name in names}
        self.assertEqual({name for name in old if ng.resolve_sub_slug(name) is None}, {"Durags/Bonnets"})
        self.assertEqual(ng.group_for_niche("Protective & Textured"), "Braids & Locs")
        self.assertEqual(ng.group_for_niche("Barber & Modern Cuts"), "Barber Cuts")
        self.assertEqual(ng.group_for_niche("Styling & Care"), "Hair Styling")
        self.assertEqual(ng.group_for_niche("Female Kids Styles"), "Kids Hairstyles")
        self.assertEqual(ng.group_for_niche("Comedy"), "Comedy & Skits")
        self.assertEqual(ng.group_for_niche("fashion"), "Fashion & Beauty")
        self.assertEqual(ng.group_for_niche("Tech"), "Tech & Gaming")
        self.assertEqual(ng.group_for_niche("Health"), "Fitness")
        self.assertEqual(ng.group_for_niche("Braids & Locs tutorials"), "Braids & Locs")   # keyword fallback
        self.assertIsNone(ng.group_for_niche("Education"))
        self.assertEqual(ng.group_for_sub_niche("Edge Control"), "Hair Styling")
        self.assertEqual(ng.group_for_sub_niche("Dreadlocks"), "Braids & Locs")
        self.assertEqual(ng.extra_niches(["Comedy", "Education", "Automotive", "Education", ""]),
                         ["Education", "Automotive"])
        self.assertTrue(ng.niche_matches("Styling & Care", "Hair Styling"))
        self.assertTrue(ng.niche_matches("Protective & Textured", "braids-locs", ("Box Braids",)))
        self.assertTrue(ng.niche_matches("Protective & Textured", "Hair Styling", ("Silk Press",)))
        self.assertFalse(ng.niche_matches("Comedy", "Braids & Locs"))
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

    def _open_group(self, button, label=FLYOUT_GROUP):
        button.showPopup()
        popup = button.popup
        popup.open_flyout(popup.row_for_label(label))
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
        self.assertEqual([bool(popup.menu.list.item(r).data(HAS_SUB_ROLE)) for r in rows], [False] + [True] * 10)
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

    def test_flyout_opens_right_of_braids_row_with_sub_niches(self):
        from app.widgets.niche_filter import GAP

        page = self._page()
        button = page.filter_combos["niche"]
        # v1.45.0: All Niches sits further right (Asset + creator filters first); the offscreen test screen is
        # narrower than the 1400 px host, so measure "room on the right" inside the host window itself
        wide = self._window_rect(button).adjusted(8, 8, -8, -8)
        patcher = mock.patch.object(type(button.popup), "_window_bounds", lambda self: wide)
        patcher.start()
        self.addCleanup(patcher.stop)
        popup = self._open_group(button)
        self.assertEqual(popup.flyout_texts(), BRAIDS_FLYOUT)
        self.assertEqual(popup.flyout_side, "right")
        menu, flyout = popup.menu_global_rect(), popup.flyout_global_rect()
        self.assertEqual(flyout.left(), menu.right() + 1 + GAP)
        row = popup.menu.list.item(popup.row_for_label(FLYOUT_GROUP))
        row_rect = popup.menu.list.visualItemRect(row)
        row_top = popup.menu.list.viewport().mapToGlobal(row_rect.topLeft()).y()
        first = popup.flyout.list.visualItemRect(popup.flyout.list.item(0))
        first_top = popup.flyout.list.viewport().mapToGlobal(first.topLeft()).y()
        self.assertLessEqual(abs(first_top - row_top), 2)           # first flyout row lines up with Braids & Locs
        self.assertEqual(popup.geometry(), menu.united(flyout))
        self.assertTrue(popup.flyout.list.verticalScrollBar().maximum() > 0)   # more sub-niches -> slim scrollbar
        self.assertEqual(popup.active_row(), popup.row_for_label(FLYOUT_GROUP))
        popup.set_hover(0)
        popup._settle_hover()
        self.assertFalse(popup.flyout.isVisible())                  # All Niches (no sub-niches) closes the flyout
        popup.set_hover(popup.row_for_label("Comedy & Skits"))
        popup._settle_hover()
        self.assertTrue(popup.flyout.isVisible())                   # every DB niche has its own sub-niches
        self.assertEqual(popup.flyout_texts()[0], "All Comedy & Skits Sub-Niches")
        popup.hide()

    def test_flyout_opens_left_when_app_window_has_no_room(self):
        page = self._page()
        button = page.filter_combos["niche"]
        bounds = self._window_rect(button)
        below = button.mapToGlobal(QPoint(0, button.height()))
        narrow = QRect(bounds.left(), bounds.top(), below.x() - bounds.left() + 232 + 60, bounds.height())
        narrow.setLeft(below.x() - 400)
        with mock.patch.object(type(button.popup), "_window_bounds", lambda self: narrow):
            popup = self._open_group(button)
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
            popup = self._open_group(button)
            menu, flyout = popup.menu_global_rect(), popup.flyout_global_rect()
            self.assertLessEqual(menu.bottom(), small.bottom())
            self.assertTrue(small.contains(flyout))
            self.assertLess(menu.height(), len(MENU) * 34)          # clamped: the menu scrolls
            self.assertTrue(popup.menu.list.verticalScrollBar().maximum() > 0)
            popup.hide()
        # the real window at 1280x760: both panels fit fully inside it
        popup = self._open_group(button)
        self.assertTrue(bounds.contains(popup.menu_global_rect()))
        self.assertTrue(bounds.contains(popup.flyout_global_rect()))
        popup.hide()

    def test_pick_sub_niche_filters_table_and_syncs_sub_control(self):
        page = self._page()
        button = page.filter_combos["niche"]
        popup = self._open_group(button, "Hair Styling")
        self._click_flyout(popup, "Edge Control")
        self.assertFalse(popup.isVisible())
        self.assertEqual((page.filters["niche"], page.filters["sub_niche"]), ("Hair Styling", "Edge Control"))
        self.assertEqual(button.currentText(), "Hair Styling")
        self.assertNotIn("sub_niche", page.filter_combos)          # v1.45.0: the All Sub-Niches combo is gone
        popup = self._open_group(button)
        self._click_flyout(popup, "Box Braids")
        self.assertEqual(button.text(), "Braids && Locs")             # shown as "Braids & Locs" (no mnemonic)
        popup = self._open_group(button, "Hair Styling")
        self._click_flyout(popup, "Edge Control")
        rows = page._filtered_videos()
        self.assertTrue(rows)
        self.assertTrue(all("Edge Control" in video.sub_niches for video in rows))
        expected = [v for v in page.videos if "Edge Control" in v.sub_niches]
        self.assertEqual(len(rows), len(expected))
        # reopening shows the selection in context (flyout open, Edge Control lime)
        button.showPopup()
        self.assertTrue(popup.flyout.isVisible())
        self.assertEqual(popup.flyout_group, "Hair Styling")
        popup.hide()

    def test_all_group_sub_niches_clears_only_sub_and_all_niches_resets_both(self):
        from app.data.niche_taxonomy import matches_main_niche

        page = self._page()
        button = page.filter_combos["niche"]
        popup = self._open_group(button)
        self._click_flyout(popup, "Dreadlocks")
        self.assertEqual(page.filters["sub_niche"], "Dreadlocks")
        popup = self._open_group(button)
        self._click_flyout(popup, "All Braids & Locs Sub-Niches")
        self.assertEqual((page.filters["niche"], page.filters["sub_niche"]), ("Braids & Locs", "All"))
        rows = page._filtered_videos(ignore_tab=True)
        expected = [v for v in page.videos if matches_main_niche(v, "braids-locs")]
        self.assertEqual(len(rows), len(expected))
        self.assertTrue(0 < len(rows) < len(page.videos))           # only the Braids & Locs demo videos
        # All Niches row
        button.showPopup()
        item = popup.menu.list.item(0)
        QTest.mouseClick(popup.menu.list.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
                         popup.menu.list.visualItemRect(item).center())
        self.app.processEvents()
        self.assertEqual((page.filters["niche"], page.filters["sub_niche"]), ("All", "All"))
        self.assertEqual(button.currentText(), "All Niches")
        self.assertFalse(popup.isVisible())

    def test_sub_niche_selection_without_the_combo(self):
        """v1.45.0: no All Sub-Niches combo; a sub-niche set in code still brings its niche into the cascade."""
        page = self._page()
        button = page.filter_combos["niche"]
        self.assertNotIn("sub_niche", page.filter_combos)
        page.set_filter("sub_niche", "Box Braids")                  # from All Niches
        self.assertEqual((button.niche, button.sub_niche), ("Braids & Locs", "Box Braids"))
        self.assertEqual(page.filters["niche"], "Braids & Locs")
        self.assertTrue(all("Box Braids" in v.sub_niches for v in page._filtered_videos()))
        page.set_filter("sub_niche", "All Sub-Niches")
        self.assertEqual((button.niche, button.sub_niche), ("Braids & Locs", "All"))
        button.pick("Comedy & Skits", "All")
        self.assertEqual(page._filtered_videos(ignore_tab=True), [])
        page.clear_filters()
        self.assertEqual((button.niche, button.sub_niche), ("All", "All"))

    def test_keyboard_navigation_picks_dreadlocks(self):
        page = self._page()
        button = page.filter_combos["niche"]
        button.showPopup()
        popup = button.popup
        for key in (Qt.Key.Key_Down, Qt.Key.Key_Down, Qt.Key.Key_Down, Qt.Key.Key_Right):   # -> Braids & Locs
            QTest.keyClick(popup, key)
        self.assertTrue(popup.flyout.isVisible())
        self.assertEqual(popup.flyout_group, FLYOUT_GROUP)
        for _ in range(7):
            QTest.keyClick(popup, Qt.Key.Key_Down)
        QTest.keyClick(popup, Qt.Key.Key_Return)
        self.app.processEvents()
        self.assertEqual((page.filters["niche"], page.filters["sub_niche"]), ("Braids & Locs", "Dreadlocks"))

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
