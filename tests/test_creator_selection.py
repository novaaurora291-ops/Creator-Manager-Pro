"""Tests for Creators multi-select + Link to Asset (v1.20.0).

Selection math helpers, dashed drag box (live highlight while dragging, selected on release), Ctrl+click toggle,
plain click still opens Creator Details, Select All over the filtered results only, right-click target set (selected
card -> whole group, unselected card -> that card only, group selection kept), Link to Asset single + bulk with
duplicate skipping, persistence in a fresh LibraryStore, and My Assets refreshing at once through the link event.

Temp CreatorStore + LibraryStore only (creator_store patched); dialogs never shown modally (exec patched).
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
    os.environ["CMP_DATA_DIR"] = tempfile.mkdtemp(prefix="cmp_tests_creatorsel_")
if sys.platform == "win32":
    os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(os.environ.get("WINDIR", r"C:\\Windows"), "Fonts"))

try:
    from PySide6.QtWidgets import QApplication, QDialog

    QT_ERROR = ""
except ImportError as error:  # pragma: no cover
    QT_ERROR = str(error)

requires_qt = unittest.skipIf(bool(QT_ERROR), f"Qt not available on this machine: {QT_ERROR}")

CREATORS = (("ali.reels", "Comedy", "Instagram"), ("sana.style", "Fashion", "Instagram"),
            ("techwithhamza", "Tech", "YouTube"), ("fadestudio", "Fashion", "TikTok"),
            ("foodie.girl", "Food", "Instagram"), ("fitwithzee", "Fitness", "Facebook"),
            ("styleguru", "Fashion", "YouTube"), ("jokester", "Comedy", "TikTok"))


def _app():
    app = QApplication.instance() or QApplication(sys.argv[:1])
    if not app.styleSheet():
        app.setStyleSheet((ROOT / "app" / "styles" / "theme.qss").read_text(encoding="utf-8"))
    return app


@requires_qt
class SelectionMathTests(unittest.TestCase):
    def test_band_hits_and_selection(self):
        from PySide6.QtCore import QRect

        from app.widgets.selection import band_hits, band_selection, context_targets, toggle_key

        items = [("a", QRect(0, 0, 100, 100)), ("b", QRect(110, 0, 100, 100)), ("c", QRect(0, 110, 100, 100))]
        self.assertEqual(band_hits(items, QRect(50, 50, 80, 10)), {"a", "b"})
        self.assertEqual(band_hits(items, QRect(50, 50, 10, 100)), {"a", "c"})
        self.assertEqual(band_hits(items, QRect(102, 102, 5, 5)), set())  # gap only
        self.assertEqual(band_hits(items, QRect()), set())
        self.assertEqual(band_selection({"x"}, {"a"}, False), {"a"})
        self.assertEqual(band_selection({"x"}, {"a"}, True), {"a", "x"})
        self.assertEqual(toggle_key({"a", "b"}, "b"), {"a"})
        self.assertEqual(toggle_key({"a"}, "c"), {"a", "c"})
        self.assertEqual(context_targets("b", ["a", "b"]), ["a", "b"])
        self.assertEqual(context_targets("c", ["a", "b"]), ["c"])
        self.assertEqual(context_targets(None, ["a", "b"]), ["a", "b"])

    def test_link_rules_skip_duplicates(self):
        from app.services.creator_links import merge_links, remove_links

        merged, added = merge_links(("@Ali.Reels",), ["ali.reels", "@sana.style", "SANA.STYLE", ""])
        self.assertEqual(merged, ("@Ali.Reels", "@sana.style"))
        self.assertEqual(added, ["@sana.style"])
        kept, removed = remove_links(merged, ["@ALI.REELS"])
        self.assertEqual((kept, removed), (("@sana.style",), ["@Ali.Reels"]))


@requires_qt
class CreatorSelectionTests(unittest.TestCase):
    def setUp(self):
        from app.data.sample_data import Creator
        from app.storage.creator_store import CreatorStore
        from app.storage.library_store import AssetRecord, LibraryStore

        self.app = _app()
        self.tmp = Path(tempfile.mkdtemp(prefix="cmp_creatorsel_"))
        self.cstore = CreatorStore(self.tmp / "creators.db")
        for username, niche, platform in CREATORS:
            self.cstore.add(Creator(username=username, niche=niche, followers="12K", views="0", videos=0, pending=0,
                                    avatar=1, platform=platform, source="manual"))
        self.library = LibraryStore(self.tmp / "creators.db")
        self.daily = self.library.add_asset(AssetRecord(name="Daily Styles", platform="YouTube", handle="@dailystyles",
                                                        asset_type="Channel", linked_creators="@ali.reels"))
        self.urban = self.library.add_asset(AssetRecord(name="Urban Cuts", platform="TikTok", handle="@urban.cuts"))
        self.widgets = []

    def tearDown(self):
        for widget in self.widgets:
            widget.close()
            widget.deleteLater()
        self.app.processEvents()

    def _page(self):
        from app.pages import creators as module

        with mock.patch.object(module, "creator_store", lambda: self.cstore):
            page = module.CreatorsPage()
        page.library = self.library
        page.resize(1500, 950)
        page.show()
        page.clear_selection()  # details closed: plain grid
        self.app.processEvents()
        self.widgets.append(page)
        return page

    @staticmethod
    def _mouse(widget, kind, point, buttons, button=None, modifiers=None):
        from PySide6.QtCore import QEvent, QPointF, Qt
        from PySide6.QtGui import QMouseEvent

        types = {"press": QEvent.Type.MouseButtonPress, "move": QEvent.Type.MouseMove,
                 "release": QEvent.Type.MouseButtonRelease}
        event = QMouseEvent(types[kind], QPointF(point), QPointF(widget.mapToGlobal(point)),
                            button if button is not None else Qt.MouseButton.NoButton, buttons,
                            modifiers if modifiers is not None else Qt.KeyboardModifier.NoModifier)
        QApplication.sendEvent(widget, event)

    def _card(self, page, username):
        return next(card for card in page.cards if card.creator.username == username)

    # ------------------------------------------------------------------ drag + clicks
    def test_drag_box_highlights_live_and_selects_on_release(self):
        from PySide6.QtCore import QPoint, Qt

        page = self._page()
        host = page.gallery_container
        self.assertTrue(host.band.dashed)
        first, second = page.cards[0].geometry(), page.cards[1].geometry()
        self.assertGreater(second.left(), first.right())  # side by side in the grid
        start = QPoint(first.left() + 20, first.bottom() + 6)  # row gap = empty space
        target = page.cards[page._gallery_columns + 1].geometry().center()
        left, none = Qt.MouseButton.LeftButton, Qt.MouseButton.NoButton
        self._mouse(host, "press", start, left, left)
        self._mouse(host, "move", target, left, none)
        self.app.processEvents()
        live = set(page.checked_usernames)
        self.assertTrue(host.band.isVisible())
        expected = {page.cards[page._gallery_columns].creator.username,
                    page.cards[page._gallery_columns + 1].creator.username}
        self.assertEqual(live, expected)  # highlighted while dragging
        self.assertTrue(all(self._card(page, u).property("checked") for u in expected))
        self._mouse(host, "release", target, none, left)
        self.assertFalse(host.band.isVisible())
        self.assertEqual(page.checked_usernames, expected)
        self.assertEqual(page.selected_count.text(), "2 selected")
        self.assertFalse(page.selected_count.isHidden())
        for card in page.cards:
            self.assertEqual(card.check.isVisibleTo(card), card.creator.username in expected)
        # plain click on empty space clears
        self._mouse(host, "press", start, left, left)
        self._mouse(host, "release", start, none, left)
        self.assertEqual(page.checked_usernames, set())
        self.assertTrue(page.selected_count.isHidden())

    def test_ctrl_click_toggles_and_plain_click_opens_details(self):
        from PySide6.QtCore import QPoint, Qt
        from PySide6.QtTest import QTest

        page = self._page()
        a, b = page.cards[0], page.cards[1]
        ctrl = Qt.KeyboardModifier.ControlModifier
        QTest.mouseClick(a, Qt.MouseButton.LeftButton, ctrl, QPoint(60, 120))
        QTest.mouseClick(b, Qt.MouseButton.LeftButton, ctrl, QPoint(60, 120))
        self.assertEqual(page.checked_usernames, {a.creator.username, b.creator.username})
        self.assertTrue(page.details_scroll.isHidden())  # Ctrl+click never opens details
        QTest.mouseClick(a, Qt.MouseButton.LeftButton, ctrl, QPoint(60, 120))
        self.assertEqual(page.checked_usernames, {b.creator.username})
        b = self._card(page, b.creator.username)
        b.check.click()  # the card checkbox unselects too
        self.assertEqual(page.checked_usernames, set())
        card = page.cards[2]
        QTest.mouseClick(card, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, QPoint(60, 120))
        self.assertEqual(page.selected_username, card.creator.username)
        self.assertFalse(page.details_scroll.isHidden())
        self.assertEqual(page.checked_usernames, set())

    def test_select_all_uses_filtered_results_only(self):
        page = self._page()
        from app.widgets.advanced_filter import AdvancedFilterState

        page.apply_advanced_filters(AdvancedFilterState(main_niche="Fashion"))  # v1.39.1: niche via the funnel
        page.select_all()
        self.assertEqual(page.checked_usernames, {"@sana.style", "@fadestudio", "@styleguru"})
        self.assertEqual(page.selected_count.text(), "3 selected")
        page.search.setText("style")  # niche filter + search
        page.select_all()
        self.assertEqual(page.checked_usernames, {"@sana.style", "@styleguru"})
        page.apply_advanced_filters(AdvancedFilterState())
        self.assertEqual(page.checked_usernames, {"@sana.style", "@styleguru"})
        page.search.setText("")
        menu = page.selection_menu(None)
        self.widgets.append(menu)
        next(a for a in menu.actions() if a.text() == "Unselect All").trigger()
        self.assertEqual(page.checked_usernames, set())

    def test_menu_items_and_right_click_targets(self):
        page = self._page()
        page.set_checked_usernames({"@ali.reels", "@sana.style", "@techwithhamza"})
        menu = page.selection_menu("@sana.style")  # right-click a selected card
        self.widgets.append(menu)
        texts = [a.text() for a in menu.actions() if not a.isSeparator()]
        self.assertEqual(texts, ["Select", "Unselect", "Select All", "Unselect All", "Link to Asset"])
        self.assertEqual(sum(a.isSeparator() for a in menu.actions()), 1)
        link = next(a for a in menu.actions() if a.text() == "Link to Asset")
        self.assertFalse(link.icon().isNull())
        self.assertEqual(set(menu.link_targets), {"@ali.reels", "@sana.style", "@techwithhamza"})
        self.assertEqual(page.checked_usernames, {"@ali.reels", "@sana.style", "@techwithhamza"})  # group kept
        self.assertFalse(next(a for a in menu.actions() if a.text() == "Select").isEnabled())
        self.assertTrue(next(a for a in menu.actions() if a.text() == "Unselect").isEnabled())
        menu2 = page.selection_menu("@fadestudio")  # right-click a card outside the selection
        self.widgets.append(menu2)
        self.assertEqual(menu2.link_targets, ["@fadestudio"])
        self.assertEqual(len(page.checked_usernames), 3)
        next(a for a in menu2.actions() if a.text() == "Select").trigger()
        self.assertIn("@fadestudio", page.checked_usernames)
        menu3 = page.selection_menu("@ali.reels")
        self.widgets.append(menu3)
        next(a for a in menu3.actions() if a.text() == "Unselect").trigger()
        self.assertEqual(page.checked_usernames, {"@sana.style", "@techwithhamza", "@fadestudio"})
        page.unselect_all()
        menu4 = page.selection_menu(None)  # empty space, nothing selected
        self.widgets.append(menu4)
        self.assertFalse(next(a for a in menu4.actions() if a.text() == "Link to Asset").isEnabled())

    def test_card_right_click_signal_reaches_menu(self):
        from PySide6.QtCore import QPoint

        page = self._page()
        card = self._card(page, "@jokester")
        seen = []
        with mock.patch.object(page, "selection_menu",
                               lambda name=None: seen.append(name) or mock.MagicMock()):
            card.contextRequested.emit("@jokester", QPoint(5, 5))
        self.assertEqual(seen, ["@jokester"])

    # ------------------------------------------------------------------ Link to Asset
    def _pick(self, store_id, accept=True):
        def fake_exec(dialog):
            self.picker = dialog
            if accept:
                dialog.choose(store_id)
                return QDialog.DialogCode.Accepted
            return QDialog.DialogCode.Rejected

        return mock.patch("app.widgets.link_creators.AssetPickerDialog.exec", fake_exec)

    def test_link_single_unselected_creator(self):
        page = self._page()
        page.set_checked_usernames({"@sana.style", "@fadestudio"})
        with self._pick(self.urban.id):
            added = page.link_to_asset("@jokester")  # not selected -> only that creator
        self.assertEqual(added, 1)
        self.assertEqual(self.library.get_asset(self.urban.id).linked_creators, "@jokester")
        self.assertEqual(page.checked_usernames, {"@sana.style", "@fadestudio"})
        self.assertIn("Linked 1 creator to Urban Cuts", page.link_notice.text())
        with self._pick(self.urban.id, accept=False):
            self.assertEqual(page.link_to_asset("@ali.reels"), 0)  # Cancel saves nothing
        self.assertEqual(self.library.get_asset(self.urban.id).linked_creators, "@jokester")

    def test_link_bulk_group_skips_duplicates_and_persists(self):
        from app.storage.library_store import LibraryStore

        page = self._page()
        page.set_checked_usernames({"@ali.reels", "@sana.style", "@techwithhamza"})
        with self._pick(self.daily.id):
            added = page.link_to_asset("@sana.style")  # selected -> whole group
        self.assertEqual(added, 2)  # @ali.reels was already linked
        self.assertEqual(self.picker.count, 3)
        self.assertIn("1 already linked", page.link_notice.text())
        self.assertEqual(self.library.get_asset(self.daily.id).linked_creators,
                         "@ali.reels, @sana.style, @techwithhamza")
        with self._pick(self.daily.id):
            self.assertEqual(page.link_to_asset("@ali.reels"), 0)
        # v1.41.0: the asset @ali.reels is already linked to is greyed out in the picker and can't be chosen
        self.assertTrue(self.picker.rows[self.daily.id].linked)
        self.assertIsNone(self.picker.chosen_id())
        fresh = LibraryStore(self.tmp / "creators.db")  # simulated restart
        self.assertEqual(fresh.get_asset(self.daily.id).linked_creators, "@ali.reels, @sana.style, @techwithhamza")

    def test_picker_lists_saved_assets_and_needs_a_choice(self):
        from app.widgets.link_creators import AssetPickerDialog

        dialog = AssetPickerDialog(self.library.list_assets(), 2)
        self.widgets.append(dialog)
        self.assertEqual([row.asset.name for row in dialog.rows.values()], ["Urban Cuts", "Daily Styles"])
        self.assertFalse(dialog.link_button.isEnabled())
        dialog.search.setText("daily")
        self.assertEqual(dialog.visible_ids(), [self.daily.id])
        dialog.choose(self.daily.id)
        self.assertTrue(dialog.link_button.isEnabled())
        self.assertEqual(dialog.rows[self.daily.id].property("checked"), "true")
        self.assertEqual(dialog.rows[self.daily.id].count_label.text(), "1 linked")

    def test_my_assets_refreshes_after_link_from_creators(self):
        from app.pages.assets import AssetsPage
        from app.services.asset_import import STORE_ID_OFFSET

        assets = AssetsPage(store=self.library)
        assets.creators_override = self.cstore.list_creators()
        assets.resize(1440, 900)
        assets.show()
        self.widgets.append(assets)
        identifier = STORE_ID_OFFSET + self.daily.id
        assets.select_asset(identifier)
        self.assertEqual(assets.details.creators_title.text(), "Linked Creators (1)")
        page = self._page()
        page.set_checked_usernames({"@fadestudio", "@jokester"})
        with self._pick(self.daily.id):
            page.link_to_asset("@fadestudio")
        self.app.processEvents()
        self.assertEqual(assets._asset(identifier).creators, ("@ali.reels", "@fadestudio", "@jokester"))
        self.assertEqual(assets.details.creators_title.text(), "Linked Creators (3)")
        self.assertEqual(assets.details.values["linked"].text(), "3 creators")


if __name__ == "__main__":
    unittest.main()
