"""Tests for the My Assets > Linked Creators > Manage dialog redesign (v1.20.0).

Window title / heading / asset logo (lime initials fallback) / "Link to <asset>" + platform line, no inner close
button; tabs All Creators / Linked (N) / Available + platform filter + search; mixed selection counts and disabled
states; row Link / Unlink and bulk Link Selected / Unlink Selected saved at once (each action only on its own subset);
unlink keeps the creator and the asset; Asset Details sidebar refresh + linkedCreatorsChanged signal; state survives
recreated stores (simulated restart).

Temp LibraryStore + CreatorStore only; dialogs never shown modally (exec patched).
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
    os.environ["CMP_DATA_DIR"] = tempfile.mkdtemp(prefix="cmp_tests_linkmanage_")
if sys.platform == "win32":
    os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(os.environ.get("WINDIR", r"C:\\Windows"), "Fonts"))

try:
    from PySide6.QtWidgets import QApplication, QDialog

    QT_ERROR = ""
except ImportError as error:  # pragma: no cover
    QT_ERROR = str(error)

requires_qt = unittest.skipIf(bool(QT_ERROR), f"Qt not available on this machine: {QT_ERROR}")

CREATORS = (("ali.reels", "Ali Reels", "Instagram", "82.4K"), ("braidqueen", "Braid Queen", "YouTube", "125000"),
            ("fadestudio", "Fade Studio", "TikTok", "64.8K"), ("curlcaredaily", "Curl Care Daily", "Facebook", "96.1K"),
            ("hairbynay", "Hair by Nay", "Instagram", "48.2K"))


def _app():
    app = QApplication.instance() or QApplication(sys.argv[:1])
    if not app.styleSheet():
        app.setStyleSheet((ROOT / "app" / "styles" / "theme.qss").read_text(encoding="utf-8"))
    return app


@requires_qt
class ManageLinkedCreatorsTests(unittest.TestCase):
    def setUp(self):
        from app.data.sample_data import Creator
        from app.storage.creator_store import CreatorStore
        from app.storage.library_store import AssetRecord, LibraryStore

        self.app = _app()
        self.tmp = Path(tempfile.mkdtemp(prefix="cmp_linkmanage_"))
        self.store = LibraryStore(self.tmp / "creators.db")
        self.cstore = CreatorStore(self.tmp / "creators.db")
        for username, name, platform, followers in CREATORS:
            self.cstore.add(Creator(username="@" + username, niche="Styling", followers=followers, views="0",
                                    videos=0, pending=0, avatar=1, platform=platform, display_name=name,
                                    source="manual"))
        self.creators = self.cstore.list_creators()
        self.daily = self.store.add_asset(AssetRecord(
            name="Daily Styles", platform="YouTube", handle="@dailystyles", page_type="Channel",
            linked_creators="@hairbynay, @braidqueen, @old.handle"))
        self.patch = mock.patch("app.pages.assets.QMessageBox")
        self.patch.start()
        self.widgets = []

    def tearDown(self):
        self.patch.stop()
        for widget in self.widgets:
            widget.close()
            widget.deleteLater()
        self.app.processEvents()

    def _page(self, store=None):
        from app.pages.assets import AssetsPage
        from app.services.asset_import import STORE_ID_OFFSET

        page = AssetsPage(store=store or self.store)
        page.creators_override = self.creators
        page.resize(1440, 900)
        page.show()
        self.app.processEvents()
        self.widgets.append(page)
        self.ident = STORE_ID_OFFSET + self.daily.id
        return page

    def _open(self, page, action=None):
        """Open the dialog through the page (details Manage button) and run `action(dialog)` inside exec."""
        seen = {}

        def fake_exec(dialog):
            seen["dialog"] = dialog
            if action:
                action(dialog)
            return QDialog.DialogCode.Rejected

        with mock.patch("app.widgets.link_creators.LinkCreatorsDialog.exec", fake_exec):
            page.link_creator(self.ident)
        self.widgets.append(seen["dialog"])
        return seen["dialog"]

    @staticmethod
    def _key(dialog, username):
        return next(k for k, c in dialog.entries if c.username.lstrip("@").lower() == username)

    def _saved(self):
        return self.store.get_asset(self.daily.id).linked_creators

    # ------------------------------------------------------------------ layout
    def test_header_title_logo_and_no_inner_close(self):
        from PySide6.QtWidgets import QToolButton

        page = self._page()
        dialog = self._open(page)
        self.assertEqual(dialog.windowTitle(), "Link Creators - Creator Manager Pro")
        titles = [w.text() for w in dialog.findChildren(type(dialog.count_label)) if w.objectName() == "LinkCreatorsTitle"]
        self.assertEqual(titles, ["Manage Linked Creators"])
        self.assertFalse([b for b in dialog.findChildren(QToolButton) if b.objectName() == "LinkCreatorsClose"])
        self.assertFalse(dialog.logo_is_photo)  # no saved picture -> lime initials
        from app.widgets.link_creators import initials

        self.assertEqual(initials("Daily Styles"), "DS")
        self.assertIn("Daily Styles", dialog.target_label.text())
        self.assertIn("font-weight:600", dialog.target_label.text())
        self.assertEqual(dialog.kind_label.text(), "YouTube Channel")
        self.assertEqual(dialog.search.placeholderText(), "Search name or @handle")
        self.assertEqual(dialog.platform.currentText(), "All platforms")
        self.assertEqual(dialog.close_button.text(), "Close")
        # 5 saved creators + the linked handle that is not a saved creator
        self.assertEqual(len(dialog.rows), 6)
        old = dialog.rows[self._key(dialog, "old.handle")]
        self.assertTrue(old.linked)
        self.assertEqual(old.platform_label.text(), "—")

    def test_tabs_filter_search_and_pills(self):
        page = self._page()
        dialog = self._open(page)
        self.assertEqual([b.text() for b in dialog.tab_buttons.values()], ["All Creators", "Linked (3)", "Available"])
        self.assertTrue(dialog.tab_buttons["All Creators"].isChecked())
        dialog.set_tab("Linked")
        names = {c.username.lstrip("@") for k, c in dialog.entries if k in dialog.visible_keys()}
        self.assertEqual(names, {"hairbynay", "braidqueen", "old.handle"})
        dialog.set_tab("Available")
        self.assertEqual(len(dialog.visible_keys()), 3)
        for key in dialog.visible_keys():
            row = dialog.rows[key]
            self.assertEqual(row.status_pill.text(), "Available")
            self.assertEqual(row.action_button.objectName(), "ManageLinkButton")
            self.assertEqual(row.action_button.text().strip(), "Link")
        dialog.platform.setCurrentText("Instagram")
        self.assertEqual(dialog.visible_keys(), [self._key(dialog, "ali.reels")])
        dialog.set_tab("All Creators")
        self.assertEqual(set(dialog.visible_keys()), {self._key(dialog, "ali.reels"), self._key(dialog, "hairbynay")})
        dialog.platform.setCurrentText("All platforms")
        dialog.search.setText("@curl")
        self.assertEqual(dialog.visible_keys(), [self._key(dialog, "curlcaredaily")])
        dialog.search.setText("hair by")
        key = self._key(dialog, "hairbynay")
        self.assertEqual(dialog.visible_keys(), [key])
        self.assertEqual(dialog.rows[key].status_pill.text(), "Linked")
        self.assertEqual(dialog.rows[key].action_button.objectName(), "ManageUnlinkButton")

    def test_mixed_selection_counts_and_disabled_buttons(self):
        page = self._page()
        dialog = self._open(page)
        self.assertFalse(dialog.link_button.isEnabled())
        self.assertFalse(dialog.unlink_button.isEnabled())
        for name in ("hairbynay", "ali.reels", "fadestudio"):
            dialog.toggle(self._key(dialog, name))
        self.assertEqual(dialog.count_label.text(), "3 selected")
        self.assertEqual(dialog.unlink_button.text().strip(), "Unlink Selected (1)")
        self.assertEqual(dialog.link_button.text().strip(), "Link Selected (2)")
        self.assertTrue(dialog.link_button.isEnabled() and dialog.unlink_button.isEnabled())
        dialog.toggle(self._key(dialog, "hairbynay"))
        self.assertFalse(dialog.unlink_button.isEnabled())
        self.assertEqual(dialog.unlink_button.text().strip(), "Unlink Selected (0)")
        dialog.set_tab("Linked")
        dialog.toggle_visible()  # header checkbox selects only the visible (linked) rows
        self.assertEqual(dialog.count_label.text(), "5 selected")
        self.assertEqual(dialog.unlink_button.text().strip(), "Unlink Selected (3)")
        self.assertTrue(dialog.header_check.isChecked())

    def test_mixed_bulk_actions_apply_to_own_subset(self):
        page = self._page()
        dialog = self._open(page)
        for name in ("hairbynay", "ali.reels", "fadestudio"):
            dialog.toggle(self._key(dialog, name))
        self.assertEqual(dialog.link_selected(), 2)
        self.assertEqual(self._saved(), "@hairbynay, @braidqueen, @old.handle, @ali.reels, @fadestudio")
        self.assertEqual(dialog.selected, {self._key(dialog, "hairbynay")})  # linked one still selected
        self.assertEqual(dialog.tab_buttons["Linked"].text(), "Linked (5)")
        self.assertEqual(dialog.rows[self._key(dialog, "ali.reels")].status_pill.text(), "Linked")
        self.assertFalse(dialog.link_button.isEnabled())
        dialog.toggle(self._key(dialog, "curlcaredaily"))
        self.assertEqual(dialog.unlink_selected(), 1)  # only hairbynay; curlcaredaily stays available + selected
        self.assertEqual(self._saved(), "@braidqueen, @old.handle, @ali.reels, @fadestudio")
        self.assertEqual(dialog.selected, {self._key(dialog, "curlcaredaily")})
        self.assertEqual(dialog.tab_buttons["Linked"].text(), "Linked (4)")

    def test_row_link_unlink_and_unlink_keeps_creator(self):
        page = self._page()
        dialog = self._open(page)
        braid = dialog.rows[self._key(dialog, "braidqueen")]
        braid.action_button.click()  # Unlink
        self.assertEqual(self._saved(), "@hairbynay, @old.handle")
        self.assertEqual(braid.status_pill.text(), "Available")
        self.assertEqual(braid.action_button.text().strip(), "Link")
        self.assertEqual(len(self.cstore.list_creators()), 5)  # creator never deleted
        self.assertIsNotNone(self.store.get_asset(self.daily.id))  # asset never deleted
        braid.action_button.click()  # Link again
        self.assertEqual(self._saved(), "@hairbynay, @old.handle, @braidqueen")
        old = dialog.rows[self._key(dialog, "old.handle")]
        old.action_button.click()  # unknown handle can be unlinked too
        self.assertEqual(self._saved(), "@hairbynay, @braidqueen")
        # duplicates skipped on direct calls
        self.assertEqual(page.link_creators(self.ident, ["HAIRBYNAY", "@braidqueen"]), 0)
        self.assertEqual(page.unlink_creators(self.ident, ["@nobody"]), 0)

    def test_sidebar_refreshes_and_signal_fires(self):
        page = self._page()
        page.select_asset(self.ident)
        self.assertEqual(page.details.creators_title.text(), "Linked Creators (3)")
        fired = []
        page.linkedCreatorsChanged.connect(fired.append)

        def act(dialog):
            for name in ("ali.reels", "curlcaredaily", "fadestudio"):
                dialog.toggle(self._key(dialog, name))
            dialog.link_selected()
            self.app.processEvents()
            self.assertEqual(page.details.creators_title.text(), "Linked Creators (6)")  # live while dialog open
            dialog.unlink_keys([self._key(dialog, "old.handle")])

        self._open(page, act)
        self.assertEqual(fired, [self.ident, self.ident])
        self.assertEqual(page.details.creators_title.text(), "Linked Creators (5)")
        self.assertEqual(page.details.values["linked"].text(), "5 creators")
        self.assertEqual(page.details.creators_grid.count(), 5)

    def test_state_persists_after_recreated_stores(self):
        from app.pages.assets import AssetsPage
        from app.storage.creator_store import CreatorStore
        from app.storage.library_store import LibraryStore

        page = self._page()

        def act(dialog):
            dialog.toggle(self._key(dialog, "fadestudio"))
            dialog.toggle(self._key(dialog, "braidqueen"))
            dialog.link_selected()
            dialog.unlink_selected()

        self._open(page, act)
        store2 = LibraryStore(self.tmp / "creators.db")
        cstore2 = CreatorStore(self.tmp / "creators.db")
        reopened = AssetsPage(store=store2)
        reopened.creators_override = cstore2.list_creators()
        self.widgets.append(reopened)
        self.assertEqual(reopened._asset(self.ident).creators, ("@hairbynay", "@old.handle", "@fadestudio"))
        self.assertEqual(len(cstore2.list_creators()), 5)

        def check(dialog):
            self.assertEqual(dialog.tab_buttons["Linked"].text(), "Linked (3)")
            self.assertTrue(dialog.rows[self._key(dialog, "fadestudio")].linked)
            self.assertFalse(dialog.rows[self._key(dialog, "braidqueen")].linked)

        self.ident = reopened._asset(self.ident).identifier
        self._open(reopened, check)

    def test_demo_asset_changes_in_memory(self):
        page = self._page()
        demo = next(a for a in page.assets if a.store_id is None)
        before = len(demo.creators)
        self.assertEqual(page.link_creators(demo.identifier, ["@fadestudio"]), 1)
        self.assertEqual(len(page._asset(demo.identifier).creators), before + 1)
        self.assertEqual(page.unlink_creators(demo.identifier, ["fadestudio"]), 1)
        self.assertEqual(len(page._asset(demo.identifier).creators), before)


if __name__ == "__main__":
    unittest.main()
