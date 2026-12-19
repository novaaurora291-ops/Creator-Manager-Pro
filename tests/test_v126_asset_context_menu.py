"""Tests for v1.26.0 My Assets cards + right-click menu: no 3-dot buttons on the cards, lime border + top-right lime
checkbox on selected cards, right-click keeps a multi-selection (and replaces it when an unselected card is
right-clicked), menu order / labels / icons / dividers, live "Delete Assets (N)", Open / Edit disabled at 40 % when 2+
are selected, Select All / Unselect All, Open / Edit / Delete wired to the existing handlers, and Link / Unlink Creator
for a multi-selection (one group dialog: Link adds to every selected asset, Unlink removes from every one).

Temp LibraryStore + CreatorStore only; QMessageBox mocked; dialogs / menus are never shown modally.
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
    os.environ["CMP_DATA_DIR"] = tempfile.mkdtemp(prefix="cmp_tests_v126_")
if sys.platform == "win32":
    os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(os.environ.get("WINDIR", r"C:\\Windows"), "Fonts"))

try:
    from PySide6.QtWidgets import QApplication, QDialog

    QT_ERROR = ""
except ImportError as error:  # pragma: no cover
    QT_ERROR = str(error)

requires_qt = unittest.skipIf(bool(QT_ERROR), f"Qt not available on this machine: {QT_ERROR}")

SEP = "---"
EXPECTED_ICONS = {"Select All": "check-square", "Unselect All": "square", "Open Asset": "external-link",
                  "Edit Asset": "pencil", "Link / Unlink Creator": "user-plus", "Delete Assets": "trash"}


def _app():
    app = QApplication.instance() or QApplication(sys.argv[:1])
    if not app.styleSheet():
        app.setStyleSheet((ROOT / "app" / "styles" / "theme.qss").read_text(encoding="utf-8"))
    return app


@requires_qt
class AssetContextMenuTests(unittest.TestCase):
    def setUp(self):
        from app.data.sample_data import Creator
        from app.storage.creator_store import CreatorStore
        from app.storage.library_store import AssetRecord, LibraryStore

        self.app = _app()
        self.tmp = Path(tempfile.mkdtemp(prefix="cmp_v126_"))
        self.store = LibraryStore(self.tmp / "creators.db")
        self.cstore = CreatorStore(self.tmp / "creators.db")
        for username, name in (("fadestudio", "Fade Studio"), ("hairbynay", "Hair by Nay"), ("ali.reels", "Ali Reels")):
            self.cstore.add(Creator(username="@" + username, niche="Styling & Care", followers="10K", views="0",
                                    videos=0, pending=0, avatar=1, platform="Instagram", display_name=name,
                                    source="manual"))
        self.creators = self.cstore.list_creators()
        self.skales = self.store.add_asset(AssetRecord(name="Skales Fashion", platform="Instagram",
                                                       handle="@skales.fashion", linked_creators="@HairByNay"))
        self.urban = self.store.add_asset(AssetRecord(name="Urban Cuts", platform="TikTok", handle="@urban.cuts"))
        self.patch = mock.patch("app.pages.assets.QMessageBox")
        self.box = self.patch.start()
        self.widgets = []

    def tearDown(self):
        self.patch.stop()
        for widget in self.widgets:
            widget.close()
            widget.deleteLater()
        self.app.processEvents()

    # ------------------------------------------------------------------ helpers
    def _page(self):
        from app.pages.assets import AssetsPage

        page = AssetsPage(store=self.store)
        page.creators_override = self.creators
        page.resize(1440, 900)
        page.show()
        self.app.processEvents()
        self.widgets.append(page)
        return page

    def _id(self, record):
        from app.services.asset_import import STORE_ID_OFFSET

        return STORE_ID_OFFSET + record.id

    def _menu(self, page, identifier=None):
        menu = page.selection_menu(identifier)
        self.widgets.append(menu)
        return menu

    @staticmethod
    def _layout(menu):
        return [SEP if a.isSeparator() else a.text() for a in menu.actions()]

    @staticmethod
    def _action(menu, prefix):
        return next(a for a in menu.actions() if not a.isSeparator() and a.text().startswith(prefix))

    def _right_click(self, page, card):
        """Real QContextMenuEvent on the card; the page's menu is built for real but not exec'd."""
        from PySide6.QtCore import QPoint
        from PySide6.QtGui import QContextMenuEvent

        built = []
        real = page.selection_menu

        def fake(identifier=None):
            menu = real(identifier)
            built.append(menu)
            self.widgets.append(menu)
            return mock.MagicMock()

        with mock.patch.object(page, "selection_menu", fake):
            event = QContextMenuEvent(QContextMenuEvent.Reason.Mouse, QPoint(40, 40), card.mapToGlobal(QPoint(40, 40)))
            QApplication.sendEvent(card, event)
        self.assertEqual(len(built), 1)
        return built[0]

    # ------------------------------------------------------------------ cards
    def test_cards_have_no_three_dot_buttons(self):
        from PySide6.QtWidgets import QToolButton

        page = self._page()
        self.assertTrue(page.cards)
        for card in page.cards:
            self.assertIsNone(card.findChild(QToolButton, "AssetCardMenu"))
            self.assertEqual([b for b in card.findChildren(QToolButton) if b.menu() is not None], [])
            self.assertFalse(hasattr(card, "_menu_button"))
        theme = (ROOT / "app" / "styles" / "theme.qss").read_text(encoding="utf-8")
        self.assertNotIn("AssetCardMenu", theme)

    def test_selected_card_lime_border_and_top_right_checkbox(self):
        page = self._page()
        card = page.cards[0]
        other = page.cards[1]
        page.set_checked_ids({card.asset.identifier})
        self.app.processEvents()
        self.assertTrue(card.property("checked"))
        self.assertTrue(card.check.isVisible() and card.check.isChecked())
        self.assertFalse(other.check.isVisible())
        # the checkbox sits in the card's top-right corner (no 3-dot button beside it any more)
        geo = card.check.geometry()
        self.assertGreaterEqual(geo.right(), card.width() - 24)
        self.assertLessEqual(geo.top(), 24)
        # lime border: sample the top edge of the rendered card
        image = card.grab().toImage()
        ratio = image.devicePixelRatio()
        border = image.pixelColor(int(card.width() / 2 * ratio), int(0.5 * ratio))
        self.assertGreater(border.green(), 200)
        self.assertGreater(border.red(), 170)
        self.assertLess(border.blue(), 90)
        plain = other.grab().toImage().pixelColor(int(other.width() / 2 * ratio), int(0.5 * ratio))
        self.assertGreater(plain.blue(), 180, "an unselected card keeps its grey border")

    # ------------------------------------------------------------------ right-click selection rule
    def test_right_click_keeps_multi_selection_and_replaces_for_unselected(self):
        page = self._page()
        a, b, c = page.cards[0], page.cards[1], page.cards[2]
        ids = {a.asset.identifier, b.asset.identifier}
        page.set_checked_ids(ids)
        menu = self._right_click(page, b)  # already selected: whole selection kept
        self.assertEqual(page.checked_ids, ids)
        self.assertEqual(self._action(menu, "Delete").text(), "Delete Assets (2)")
        self.assertTrue(a.check.isVisible() and b.check.isVisible())
        menu = self._right_click(page, c)  # not selected: selection replaced with that card
        self.assertEqual(page.checked_ids, {c.asset.identifier})
        self.assertEqual(self._action(menu, "Delete").text(), "Delete Assets (1)")
        page.clear_selection()
        menu = self._right_click(page, a)  # nothing selected: right-clicked card gets selected
        self.assertEqual(page.checked_ids, {a.asset.identifier})
        self.assertTrue(a.check.isVisible())
        self.assertEqual(self._action(menu, "Delete").text(), "Delete Assets (1)")
        # empty space keeps the selection
        page.set_checked_ids(ids)
        self._menu(page, None)
        self.assertEqual(page.checked_ids, ids)

    # ------------------------------------------------------------------ menu structure
    def test_menu_order_labels_icons_and_dividers(self):
        from PySide6.QtCore import QSize

        from app.resources.icons import pixmap

        page = self._page()
        page.set_checked_ids({page.cards[0].asset.identifier})
        menu = self._menu(page, page.cards[0].asset.identifier)
        self.assertEqual(menu.objectName(), "AssetSelectionMenu")
        self.assertEqual(self._layout(menu), ["Select All", "Unselect All", SEP, "Open Asset", "Edit Asset",
                                              "Link / Unlink Creator", SEP, "Delete Assets (1)"])
        for action in menu.actions():
            if action.isSeparator():
                continue
            name = next(v for k, v in EXPECTED_ICONS.items() if action.text().startswith(k))
            self.assertFalse(action.icon().isNull(), action.text())
            got = action.icon().pixmap(QSize(18, 18), 2.0).toImage()
            want = pixmap(name, "#171717", 18).toImage()
            self.assertEqual(got.size(), want.size(), action.text())
            self.assertTrue(got == want, f"{action.text()} should use the black '{name}' icon")
        theme = (ROOT / "app" / "styles" / "theme.qss").read_text(encoding="utf-8")
        self.assertIn("QMenu#AssetSelectionMenu::separator", theme)

    def test_delete_count_is_live(self):
        page = self._page()
        for count in (1, 2, 3):
            page.set_checked_ids({c.asset.identifier for c in page.cards[:count]})
            self.assertEqual(self._action(self._menu(page), "Delete").text(), f"Delete Assets ({count})")
        page.clear_selection()
        delete = self._action(self._menu(page), "Delete")
        self.assertEqual(delete.text(), "Delete Assets (0)")
        self.assertFalse(delete.isEnabled())

    def test_open_edit_disabled_at_40_percent_for_two_or_more(self):
        from PySide6.QtCore import QSize
        from PySide6.QtGui import QIcon

        page = self._page()
        page.set_checked_ids({c.asset.identifier for c in page.cards[:2]})
        menu = self._menu(page, page.cards[0].asset.identifier)
        enabled = {a.text(): a.isEnabled() for a in menu.actions() if not a.isSeparator()}
        self.assertEqual(enabled, {"Select All": True, "Unselect All": True, "Open Asset": False, "Edit Asset": False,
                                   "Link / Unlink Creator": True, "Delete Assets (2)": True})
        for text in ("Open Asset", "Edit Asset"):
            action = self._action(menu, text)
            self.assertTrue(action.isVisible())
            normal = action.icon().pixmap(QSize(18, 18), 2.0, QIcon.Mode.Normal).toImage()
            faded = action.icon().pixmap(QSize(18, 18), 2.0, QIcon.Mode.Disabled).toImage()
            peak_n = max(normal.pixelColor(x, y).alpha() for x in range(normal.width()) for y in range(normal.height()))
            peak_f = max(faded.pixelColor(x, y).alpha() for x in range(faded.width()) for y in range(faded.height()))
            self.assertAlmostEqual(peak_f / peak_n, 0.4, delta=0.03)
        theme = (ROOT / "app" / "styles" / "theme.qss").read_text(encoding="utf-8")
        self.assertIn("QMenu#AssetSelectionMenu::item:disabled { color: rgba(23, 23, 23, 102); }", theme)
        # single selection: everything enabled
        page.set_checked_ids({page.cards[0].asset.identifier})
        menu = self._menu(page, page.cards[0].asset.identifier)
        self.assertTrue(all(a.isEnabled() for a in menu.actions() if not a.isSeparator()))

    def test_select_all_and_unselect_all(self):
        page = self._page()
        menu = self._menu(page)
        self._action(menu, "Select All").trigger()
        visible = {a.identifier for a in page._filtered()}
        self.assertEqual(page.checked_ids, visible)
        self.assertTrue(all(card.check.isVisible() for card in page.cards))
        menu = self._menu(page)
        self.assertEqual(self._action(menu, "Delete").text(), f"Delete Assets ({len(visible)})")
        self._action(menu, "Unselect All").trigger()
        self.assertEqual(page.checked_ids, set())
        self.assertFalse(any(card.check.isVisible() for card in page.cards))

    # ------------------------------------------------------------------ wiring
    def test_open_edit_delete_use_existing_handlers(self):
        page = self._page()
        target = page.cards[0].asset.identifier
        page.set_checked_ids({target})
        with mock.patch.object(page, "open_asset") as opened, mock.patch.object(page, "edit_asset") as edited:
            self._action(self._menu(page, target), "Open Asset").trigger()
            self._action(self._menu(page, target), "Edit Asset").trigger()
        opened.assert_called_once_with(target)
        edited.assert_called_once_with(target)
        # Delete Assets (N): existing confirm flow, works on every selected card
        two = [page.cards[0].asset.identifier, page.cards[1].asset.identifier]
        page.set_checked_ids(set(two))
        from PySide6.QtWidgets import QMessageBox

        self.box.StandardButton = QMessageBox.StandardButton
        self.box.question.return_value = QMessageBox.StandardButton.No
        self._action(self._menu(page, two[0]), "Delete Assets (2)").trigger()
        self.assertEqual(self.box.question.call_args.args[1], "Delete Assets (2)")
        self.assertTrue(set(two) <= {a.identifier for a in page.assets}, "No keeps both")
        self.box.question.return_value = QMessageBox.StandardButton.Yes
        self._action(self._menu(page, two[0]), "Delete Assets (2)").trigger()
        self.assertFalse(set(two) & {a.identifier for a in page.assets})

    def test_link_unlink_single_opens_normal_dialog(self):
        page = self._page()
        urban = self._id(self.urban)
        seen = []

        def fake_exec(dialog):
            seen.append(dialog.asset.name)
            return QDialog.DialogCode.Rejected

        menu = self._menu(page, urban)
        self.assertEqual(menu.link_targets, [urban])
        with mock.patch("app.widgets.link_creators.LinkCreatorsDialog.exec", fake_exec):
            self._action(menu, "Link / Unlink Creator").trigger()
        self.assertEqual(seen, ["Urban Cuts"])

    def test_link_unlink_multi_applies_to_every_selected_asset(self):
        from app.services.creator_links import handle_key, parse_links

        page = self._page()
        skales, urban = self._id(self.skales), self._id(self.urban)
        page.set_checked_ids({skales, urban})
        menu = self._menu(page, urban)
        self.assertEqual(set(menu.link_targets), {skales, urban})
        self.assertEqual(page.checked_ids, {skales, urban}, "right-click on a selected card keeps both")
        seen = []

        def key(dialog, username):
            return next(k for k, c in dialog.entries if c.username.lstrip("@").lower() == username)

        def fake_exec(dialog):
            seen.append(dialog)
            self.assertEqual(sorted(dialog.group_ids), sorted([skales, urban]))
            self.assertIn("2 selected assets</span>", dialog.target_label.text())
            # Hair by Nay is linked to Skales only -> not "Linked" for the group
            self.assertFalse(dialog.is_linked(key(dialog, "hairbynay")))
            dialog.toggle(key(dialog, "fadestudio"))
            dialog.toggle(key(dialog, "hairbynay"))
            self.assertEqual(dialog.link_selected(), 2)
            self.assertTrue(dialog.is_linked(key(dialog, "fadestudio")))
            self.assertTrue(dialog.is_linked(key(dialog, "hairbynay")))
            dialog.toggle(key(dialog, "fadestudio"))
            self.assertEqual(dialog.unlink_selected(), 1)
            return QDialog.DialogCode.Rejected

        with mock.patch("app.widgets.link_creators.LinkCreatorsDialog.exec", fake_exec):
            self._action(menu, "Link / Unlink Creator").trigger()
        self.assertEqual(len(seen), 1)
        for record in (self.skales, self.urban):
            saved = {handle_key(h) for h in parse_links(self.store.get_asset(record.id).linked_creators)}
            self.assertEqual(saved, {handle_key("@hairbynay")}, record.name)
        self.assertEqual(page.checked_ids, {skales, urban}, "the selection survives the dialog")


if __name__ == "__main__":
    unittest.main()
