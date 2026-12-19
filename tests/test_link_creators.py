"""Tests for the My Assets Link Creators dialog (v1.13.0, redesigned as "Manage Linked Creators" in v1.20.0): rows /
photo-or-initials, search + platform filter keep checked creators, header checkbox selects visible rows, linked rows
show "Linked" and are never linked twice, live footer counts + disabled buttons, closing without an action saves
nothing, single + multiple links saved in one go, links survive a fresh store + page (restart), right-click "Link
Creator" targets the right-clicked asset even with others selected, and the details button opens the same dialog.

Temp LibraryStore + temp CreatorStore only; QMessageBox mocked; dialogs never shown modally (exec is patched).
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
    os.environ["CMP_DATA_DIR"] = tempfile.mkdtemp(prefix="cmp_tests_linkcreators_")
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
class LinkCreatorsTests(unittest.TestCase):
    def setUp(self):
        from app.data.sample_data import Creator
        from app.storage.creator_store import CreatorStore
        from app.storage.library_store import AssetRecord, LibraryStore

        self.app = _app()
        self.tmp = Path(tempfile.mkdtemp(prefix="cmp_linkcreators_"))
        self.store = LibraryStore(self.tmp / "creators.db")
        self.cstore = CreatorStore(self.tmp / "creators.db")
        for username, name, platform, followers in CREATORS:
            self.cstore.add(Creator(username="@" + username, niche="Styling & Care", followers=followers, views="0",
                                    videos=0, pending=0, avatar=1, platform=platform, display_name=name,
                                    source="manual"))
        self.creators = self.cstore.list_creators()
        self.skales = self.store.add_asset(AssetRecord(name="Skales Fashion", platform="Instagram",
                                                       handle="@skales.fashion", linked_creators="@HairByNay"))
        self.urban = self.store.add_asset(AssetRecord(name="Urban Cuts", platform="TikTok", handle="@urban.cuts"))
        self.patch = mock.patch("app.pages.assets.QMessageBox")
        self.patch.start()
        self.widgets = []

    def tearDown(self):
        self.patch.stop()
        for widget in self.widgets:
            widget.close()
            widget.deleteLater()
        self.app.processEvents()

    def _page(self):
        from app.pages.assets import AssetsPage

        page = AssetsPage(store=self.store)
        page.creators_override = self.creators
        page.resize(1440, 900)
        page.show()
        self.app.processEvents()
        self.widgets.append(page)
        return page

    def _asset(self, page, record):
        from app.services.asset_import import STORE_ID_OFFSET

        return page._asset(STORE_ID_OFFSET + record.id)

    def _dialog(self, page, record):
        from app.widgets.link_creators import LinkCreatorsDialog

        dialog = LinkCreatorsDialog(self._asset(page, record), self.creators, page)
        self.widgets.append(dialog)
        return dialog

    def _key(self, dialog, username):
        return next(k for k, c in dialog.entries if c.username.lstrip("@") == username)

    def test_dialog_rows_header_and_footer(self):
        page = self._page()
        dialog = self._dialog(page, self.skales)
        dialog.show()
        self.app.processEvents()
        self.assertIn("Link to </span>", dialog.target_label.text())
        self.assertIn("Skales Fashion</span>", dialog.target_label.text())
        self.assertEqual(len(dialog.rows), 5)
        row = dialog.rows[self._key(dialog, "braidqueen")]
        self.assertEqual(row.name_label.text(), "Braid Queen")
        self.assertEqual(row.handle_label.text(), "@braidqueen")
        self.assertEqual(row.platform_label.text(), "YouTube")
        self.assertEqual(row.followers_label.text(), "125K")
        self.assertFalse(row.has_photo)  # no photo -> initials avatar
        self.assertEqual(dialog.count_label.text(), "0 selected")
        self.assertFalse(dialog.link_button.isEnabled())
        self.assertFalse(dialog.unlink_button.isEnabled())
        dialog.toggle(self._key(dialog, "ali.reels"))
        dialog.toggle(self._key(dialog, "braidqueen"))
        dialog.toggle(self._key(dialog, "curlcaredaily"))
        self.assertEqual(dialog.count_label.text(), "3 selected")
        self.assertEqual(dialog.link_button.text().strip(), "Link Selected (3)")
        self.assertTrue(dialog.link_button.isEnabled())
        self.assertEqual(row.property("checked"), "true")  # lime highlight
        dialog.toggle(self._key(dialog, "braidqueen"))
        self.assertEqual(dialog.link_button.text().strip(), "Link Selected (2)")
        self.assertEqual(row.property("checked"), "false")

    def test_linked_creator_shows_linked_and_counts_apart(self):
        page = self._page()
        dialog = self._dialog(page, self.skales)
        key = self._key(dialog, "hairbynay")
        row = dialog.rows[key]
        self.assertTrue(row.linked)
        self.assertEqual(row.status_pill.text(), "Linked")
        dialog.toggle(key)  # v1.20.0: linked rows can be checked (for Unlink Selected)
        self.assertEqual(dialog.selected, {key})
        self.assertEqual(dialog.link_button.text().strip(), "Link Selected (0)")
        self.assertEqual(dialog.unlink_button.text().strip(), "Unlink Selected (1)")
        dialog.toggle(key)
        dialog.toggle_visible()  # header checkbox: all visible rows = 5
        self.assertEqual(len(dialog.selected), 5)
        self.assertTrue(dialog.header_check.isChecked())
        self.assertEqual(dialog.link_button.text().strip(), "Link Selected (4)")
        dialog.toggle_visible()
        self.assertEqual(dialog.selected, set())

    def test_search_and_filter_keep_selection(self):
        page = self._page()
        dialog = self._dialog(page, self.urban)
        ali, fade = self._key(dialog, "ali.reels"), self._key(dialog, "fadestudio")
        dialog.toggle(ali)
        dialog.search.setText("@fade")
        self.assertEqual(dialog.visible_keys(), [fade])
        dialog.toggle(fade)
        dialog.search.setText("")
        dialog.platform.setCurrentText("Instagram")
        self.assertEqual(set(dialog.visible_keys()), {ali, self._key(dialog, "hairbynay")})
        self.assertEqual(dialog.selected, {ali, fade})
        dialog.toggle_visible()  # header on the Instagram filter adds only visible rows
        self.assertEqual(len(dialog.selected), 3)
        dialog.platform.setCurrentText("All platforms")
        dialog.search.setText("braid queen")
        self.assertEqual(dialog.visible_keys(), [self._key(dialog, "braidqueen")])
        self.assertEqual(dialog.count_label.text(), "3 selected")

    def _run_link(self, page, identifier, usernames, accept=True):
        def fake_exec(dialog):
            for username in usernames:
                dialog.toggle(self._key(dialog, username))
            if accept:
                dialog.link_selected()  # v1.20.0: saved at once
            return QDialog.DialogCode.Rejected  # Close

        with mock.patch("app.widgets.link_creators.LinkCreatorsDialog.exec", fake_exec):
            page.link_creator(identifier)

    def test_single_link_saves_and_survives_restart(self):
        from app.pages.assets import AssetsPage
        from app.storage.library_store import LibraryStore

        page = self._page()
        target = self._asset(page, self.urban).identifier
        self._run_link(page, target, ["fadestudio"])
        self.assertEqual(self.store.get_asset(self.urban.id).linked_creators, "@fadestudio")
        self.assertEqual(self._asset(page, self.urban).creators, ("@fadestudio",))
        reopened = AssetsPage(store=LibraryStore(self.tmp / "creators.db"))
        self.widgets.append(reopened)
        self.assertEqual(self._asset(reopened, self.urban).creators, ("@fadestudio",))

    def test_multiple_links_one_click_no_duplicates(self):
        page = self._page()
        target = self._asset(page, self.skales).identifier
        self._run_link(page, target, ["ali.reels", "braidqueen", "curlcaredaily"])
        self.assertEqual(self.store.get_asset(self.skales.id).linked_creators,
                         "@HairByNay, @ali.reels, @braidqueen, @curlcaredaily")
        # direct duplicate attempt (case / @ differences) adds nothing
        self.assertEqual(page.link_creators(target, ["ALI.REELS", "hairbynay", "@braidqueen"]), 0)
        self.assertEqual(len(self._asset(page, self.skales).creators), 4)
        dialog = self._dialog(page, self.skales)
        self.assertEqual(sum(row.linked for row in dialog.rows.values()), 4)
        self.assertEqual(dialog.tab_buttons["Linked"].text(), "Linked (4)")

    def test_cancel_saves_nothing(self):
        page = self._page()
        target = self._asset(page, self.urban).identifier
        self._run_link(page, target, ["ali.reels", "fadestudio"], accept=False)
        self.assertEqual(self.store.get_asset(self.urban.id).linked_creators, "")
        dialog = self._dialog(page, self.urban)
        dialog.close_button.click()
        self.assertEqual(dialog.result(), QDialog.DialogCode.Rejected)

    def test_right_click_targets_right_clicked_asset(self):
        page = self._page()
        skales, urban = self._asset(page, self.skales).identifier, self._asset(page, self.urban).identifier
        demo = next(a for a in page.assets if a.store_id is None)
        page.set_checked_ids({skales, demo.identifier})
        menu = page.selection_menu(urban)  # right-click Urban Cuts while others are selected
        self.widgets.append(menu)
        actions = [a for a in menu.actions() if a.text() == "Link / Unlink Creator"]  # renamed in v1.26.0
        self.assertEqual(len(actions), 1)
        self.assertFalse(actions[0].icon().isNull())
        self.assertEqual(menu.link_target, urban)
        seen = []

        def fake_exec(dialog):
            seen.append(dialog.asset.name)
            dialog.toggle(self._key(dialog, "fadestudio"))
            dialog.link_selected()
            return QDialog.DialogCode.Rejected

        with mock.patch("app.widgets.link_creators.LinkCreatorsDialog.exec", fake_exec):
            actions[0].trigger()
        self.assertEqual(seen, ["Urban Cuts"])
        self.assertEqual(self.store.get_asset(self.urban.id).linked_creators, "@fadestudio")
        self.assertEqual(self.store.get_asset(self.skales.id).linked_creators, "@HairByNay")
        # right-click on a selected card also targets that card
        menu2 = page.selection_menu(skales)
        self.widgets.append(menu2)
        self.assertEqual(menu2.link_target, skales)
        # v1.26.0: the empty-space menu keeps the selection and Link / Unlink acts on it
        menu3 = page.selection_menu(None)
        self.widgets.append(menu3)
        self.assertEqual(menu3.link_targets, [skales])
        page.clear_selection()
        menu4 = page.selection_menu(None)  # nothing selected: Link / Unlink disabled
        self.widgets.append(menu4)
        self.assertFalse(next(a for a in menu4.actions() if a.text() == "Link / Unlink Creator").isEnabled())

    def test_card_right_click_opens_menu_for_that_card(self):
        from PySide6.QtCore import QPoint

        page = self._page()
        urban = self._asset(page, self.urban).identifier
        card = next(c for c in page.cards if c.asset.identifier == urban)
        calls = []
        real = page.selection_menu

        def fake_menu(identifier=None):
            menu = real(identifier)
            calls.append(menu.link_target)
            menu.deleteLater()
            return mock.MagicMock()

        with mock.patch.object(page, "selection_menu", fake_menu):
            card.contextRequested.emit(urban, QPoint(10, 10))
        self.assertEqual(calls, [urban])

    def test_details_button_opens_same_dialog(self):
        page = self._page()
        target = self._asset(page, self.skales).identifier
        page.select_asset(target)
        seen = []

        def fake_exec(dialog):
            seen.append((type(dialog).__name__, dialog.asset.name))
            return QDialog.DialogCode.Rejected

        with mock.patch("app.widgets.link_creators.LinkCreatorsDialog.exec", fake_exec):
            page.details.link_button.click()
        self.assertEqual(seen, [("LinkCreatorsDialog", "Skales Fashion")])


if __name__ == "__main__":
    unittest.main()
