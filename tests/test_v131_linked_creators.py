"""Tests for v1.31.0 My Assets > Asset Details > Linked Creators: "×" unlink badge + open creator in Creators.

- each linked avatar has a circular "×" badge (tooltip "Unlink @handle", pointing hand) over its top-right corner;
- "×" -> UnlinkCreatorDialog "Unlink @creator from this asset?" Cancel / Unlink; Unlink removes only the link
  (persisted in library_store, Linked Creators (N), Basic Information and the asset card refresh), Cancel keeps it;
  the creator itself is never deleted;
- avatar / @handle click -> openCreatorRequested(handle); the MainWindow switches to Creators and opens that
  creator (selected, details open, on its page - incl. page 2 of the v1.23.0 pagination);
- clicking "×" never navigates.

Temp LibraryStore + CreatorStore + CMP_DATA_DIR only (the real creators.db is never touched).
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
    os.environ["CMP_DATA_DIR"] = tempfile.mkdtemp(prefix="cmp_tests_v131_")
if sys.platform == "win32":
    os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(os.environ.get("WINDIR", r"C:\\Windows"), "Fonts"))

try:
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication, QDialog

    QT_ERROR = ""
except ImportError as error:  # pragma: no cover
    QT_ERROR = str(error)

requires_qt = unittest.skipIf(bool(QT_ERROR), f"Qt not available on this machine: {QT_ERROR}")

LINKED = ("hairbynay", "braidqueen")


def _app():
    app = QApplication.instance() or QApplication(sys.argv[:1])
    if not app.styleSheet():
        app.setStyleSheet((ROOT / "app" / "styles" / "theme.qss").read_text(encoding="utf-8"))
    return app


def _add_creators(cstore, count=34):
    """`count` creators; the two linked ones are the LAST two, so with 30 / page they sit on page 2."""
    from app.data.sample_data import Creator

    names = [f"pager{index:02d}" for index in range(count - len(LINKED))] + list(LINKED)
    for index, name in enumerate(names):
        cstore.add(Creator(username="@" + name, niche="Styling", followers="12K", views="0", videos=0, pending=0,
                           avatar=index % 6, platform="Instagram", display_name=name.title(), source="manual"))
    return cstore.list_creators()


@requires_qt
class LinkedCreatorsUnlinkTests(unittest.TestCase):
    def setUp(self):
        from app.storage.creator_store import CreatorStore
        from app.storage.library_store import AssetRecord, LibraryStore

        self.app = _app()
        self.tmp = Path(tempfile.mkdtemp(prefix="cmp_v131_"))
        self.store = LibraryStore(self.tmp / "creators.db")
        self.cstore = CreatorStore(self.tmp / "creators.db")
        self.creators = _add_creators(self.cstore)
        self.asset = self.store.add_asset(AssetRecord(
            name="The Legend Barber", platform="Facebook", handle="61563385116301", page_type="Page",
            linked_creators="@hairbynay, @braidqueen"))
        self.widgets = []

    def tearDown(self):
        for widget in self.widgets:
            widget.close()
            widget.deleteLater()
        self.app.processEvents()

    def _page(self):
        from app.pages.assets import AssetsPage
        from app.services.asset_import import STORE_ID_OFFSET

        page = AssetsPage(store=self.store)
        page.creators_override = self.creators
        page.resize(1440, 900)
        page.show()
        self.ident = STORE_ID_OFFSET + self.asset.id
        page.select_asset(self.ident)
        self.app.processEvents()
        self.widgets.append(page)
        return page

    @staticmethod
    def _tiles(page):
        from app.widgets.assets import LinkedCreatorTile

        grid = page.details.creators_grid
        tiles = [grid.itemAt(i).widget() for i in range(grid.count())]
        return [t for t in tiles if isinstance(t, LinkedCreatorTile)]

    def _tile(self, page, handle):
        return next(t for t in self._tiles(page) if t.username == handle)

    def _card(self, page):
        return next(c for c in page.cards if c.asset.identifier == self.ident)

    def _click_x(self, page, handle, result):
        """Click the real "×" badge; the confirm dialog's exec answers `result` (dialog never shown modally)."""
        seen = {}

        def fake_exec(dialog):
            seen["dialog"] = dialog
            seen["text"] = dialog.message.text()
            seen["buttons"] = (dialog.cancel_button.text(), dialog.unlink_button.text())
            return result

        badge = self._tile(page, handle).unlink_button
        with mock.patch("app.widgets.assets.UnlinkCreatorDialog.exec", fake_exec):
            QTest.mouseClick(badge, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, badge.rect().center())
        self.app.processEvents()
        return seen

    # ------------------------------------------------------------------ badge look
    def test_each_avatar_has_unlink_badge_top_right(self):
        page = self._page()
        tiles = self._tiles(page)
        self.assertEqual([t.username for t in tiles], ["@hairbynay", "@braidqueen"])
        self.assertEqual(page.details.creators_title.text(), "Linked Creators (2)")
        for tile in tiles:
            badge, avatar = tile.unlink_button, tile.avatar
            self.assertTrue(badge.isVisible())
            self.assertEqual(badge.toolTip(), f"Unlink {tile.username}")
            self.assertEqual(badge.cursor().shape(), Qt.CursorShape.PointingHandCursor)
            self.assertEqual(avatar.cursor().shape(), Qt.CursorShape.PointingHandCursor)
            self.assertEqual(tile.name.cursor().shape(), Qt.CursorShape.PointingHandCursor)
            self.assertEqual(tile.name.text(), tile.username)
            # overlaps the avatar's top-right corner and is drawn above it
            self.assertTrue(badge.geometry().intersects(avatar.geometry()))
            self.assertGreater(badge.geometry().center().x(), avatar.geometry().center().x())
            self.assertLess(badge.geometry().center().y(), avatar.geometry().center().y())
            self.assertGreaterEqual(badge.geometry().right(), avatar.geometry().right())
            self.assertIs(tile.host.childAt(badge.geometry().center()), badge)
            # fits inside its host (never clipped)
            self.assertTrue(tile.host.rect().contains(badge.geometry()))

    def test_badge_paints_at_hidpi(self):
        from PySide6.QtGui import QImage

        page = self._page()
        badge = self._tile(page, "@hairbynay").unlink_button
        image = QImage(badge.size() * 2, QImage.Format.Format_ARGB32_Premultiplied)
        image.setDevicePixelRatio(2)
        image.fill(0)
        from PySide6.QtGui import QRegion
        from PySide6.QtWidgets import QWidget

        badge.render(image, QPoint(0, 0), QRegion(), QWidget.RenderFlag.DrawChildren)  # no window background
        centre = image.pixelColor(image.width() // 2, image.height() // 2)
        edge_fill = image.pixelColor(image.width() // 2, 6)
        self.assertLess(centre.lightness(), 120)       # dark "×" crossing in the middle
        self.assertGreater(edge_fill.lightness(), 230)  # white fill
        self.assertEqual(image.pixelColor(0, 0).alpha(), 0)  # round: corners transparent

    # ------------------------------------------------------------------ confirm dialog
    def test_dialog_text_and_buttons(self):
        from app.widgets.assets import UnlinkCreatorDialog

        dialog = UnlinkCreatorDialog("@hairbynay", "The Legend Barber")
        self.widgets.append(dialog)
        self.assertEqual(dialog.message.text(), "Unlink @hairbynay from this asset?")
        self.assertEqual(dialog.cancel_button.text(), "Cancel")
        self.assertEqual(dialog.unlink_button.text(), "Unlink")
        self.assertEqual(dialog.unlink_button.objectName(), "UnlinkConfirmButton")
        self.assertTrue(dialog.cancel_button.isDefault())
        dialog.unlink_button.click()
        self.assertEqual(dialog.result(), QDialog.DialogCode.Accepted)
        dialog2 = UnlinkCreatorDialog("@hairbynay")
        self.widgets.append(dialog2)
        dialog2.cancel_button.click()
        self.assertEqual(dialog2.result(), QDialog.DialogCode.Rejected)

    def test_confirm_unlink_removes_link_and_persists(self):
        from app.storage.library_store import LibraryStore

        page = self._page()
        fired, opened = [], []
        page.linkedCreatorsChanged.connect(fired.append)
        page.openCreatorRequested.connect(opened.append)
        seen = self._click_x(page, "@hairbynay", QDialog.DialogCode.Accepted)
        self.assertEqual(seen["text"], "Unlink @hairbynay from this asset?")
        self.assertEqual(seen["buttons"], ("Cancel", "Unlink"))
        self.assertEqual(self.store.get_asset(self.asset.id).linked_creators, "@braidqueen")
        self.assertEqual(LibraryStore(self.tmp / "creators.db").get_asset(self.asset.id).linked_creators, "@braidqueen")
        self.assertEqual(page.details.creators_title.text(), "Linked Creators (1)")
        self.assertEqual(page.details.values["linked"].text(), "1 creator")
        self.assertEqual([t.username for t in self._tiles(page)], ["@braidqueen"])
        self.assertEqual(self._card(page).asset.creators, ("@braidqueen",))
        self.assertEqual(fired, [self.ident])
        self.assertEqual(opened, [])  # "×" never navigates
        # the creator itself is never deleted
        usernames = [c.username for c in self.cstore.list_creators()]
        self.assertIn("@hairbynay", usernames)
        self.assertEqual(len(usernames), 34)
        # details stay on the same asset
        self.assertEqual(page.details.asset.identifier, self.ident)

    def test_cancel_keeps_everything(self):
        page = self._page()
        opened = []
        page.openCreatorRequested.connect(opened.append)
        seen = self._click_x(page, "@braidqueen", QDialog.DialogCode.Rejected)
        self.assertEqual(seen["text"], "Unlink @braidqueen from this asset?")
        self.assertEqual(self.store.get_asset(self.asset.id).linked_creators, "@hairbynay, @braidqueen")
        self.assertEqual(page.details.creators_title.text(), "Linked Creators (2)")
        self.assertEqual(page.details.values["linked"].text(), "2 creators")
        self.assertEqual(len(self._tiles(page)), 2)
        self.assertEqual(opened, [])

    def test_unlink_both_shows_empty_state_and_manage_kept(self):
        page = self._page()
        self._click_x(page, "@hairbynay", QDialog.DialogCode.Accepted)
        self._click_x(page, "@braidqueen", QDialog.DialogCode.Accepted)
        self.assertEqual(self.store.get_asset(self.asset.id).linked_creators, "")
        self.assertEqual(page.details.creators_title.text(), "Linked Creators (0)")
        self.assertEqual(page.details.values["linked"].text(), "0 creators")
        self.assertEqual(self._tiles(page), [])
        # Manage still opens the Manage Linked Creators dialog for this asset
        seen = {}
        with mock.patch("app.widgets.link_creators.LinkCreatorsDialog.exec",
                        lambda dialog: seen.setdefault("d", dialog) and QDialog.DialogCode.Rejected):
            page.details.linkCreatorRequested.emit(self.ident)
        self.assertIn("d", seen)
        self.widgets.append(seen["d"])

    def test_demo_asset_unlink_in_memory(self):
        page = self._page()
        demo = next(a for a in page.assets if a.store_id is None and a.creators)
        page.select_asset(demo.identifier)
        self.app.processEvents()
        handle = demo.creators[0]
        with mock.patch("app.widgets.assets.UnlinkCreatorDialog.exec", lambda _d: QDialog.DialogCode.Accepted):
            self.assertTrue(page.confirm_unlink_creator(demo.identifier, handle))
        self.assertNotIn(handle, page._asset(demo.identifier).creators)
        self.assertEqual(page.details.creators_title.text(), f"Linked Creators ({len(demo.creators) - 1})")

    # ------------------------------------------------------------------ navigation signals
    def test_avatar_and_handle_click_request_creator(self):
        page = self._page()
        opened = []
        page.openCreatorRequested.connect(opened.append)
        tile = self._tile(page, "@braidqueen")
        QTest.mouseClick(tile.avatar, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, QPoint(20, 30))
        QTest.mouseClick(tile.name, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, tile.name.rect().center())
        self.assertEqual(opened, ["@braidqueen", "@braidqueen"])
        # right click does nothing
        QTest.mouseClick(tile.avatar, Qt.MouseButton.RightButton, Qt.KeyboardModifier.NoModifier, QPoint(20, 30))
        self.assertEqual(len(opened), 2)


@requires_qt
class CreatorsShowCreatorTests(unittest.TestCase):
    def setUp(self):
        from app.storage.creator_store import CreatorStore

        self.app = _app()
        self.tmp = Path(tempfile.mkdtemp(prefix="cmp_v131_cr_"))
        self.store = CreatorStore(self.tmp / "creators.db")
        _add_creators(self.store)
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

    def test_show_creator_on_page_two(self):
        page = self._page()
        self.assertEqual(page.current_page, 1)
        self.assertTrue(page.show_creator("@BraidQueen"))  # case / @ insensitive
        self.assertEqual(page.current_page, 2)
        self.assertEqual(page.selected_username, "@braidqueen")
        self.assertFalse(page.details_scroll.isHidden())
        self.assertEqual(page.details.creator.username, "@braidqueen")
        selected = [c for c in page.cards if c.creator.username == "@braidqueen"]
        self.assertEqual(len(selected), 1)

    def test_show_creator_clears_hiding_filters(self):
        page = self._page()
        page.set_search("pager03")
        self.assertTrue(page.show_creator("hairbynay"))
        self.assertEqual(page.search_text, "")
        self.assertEqual(page.selected_username, "@hairbynay")
        self.assertEqual(page.current_page, 2)

    def test_unknown_creator(self):
        page = self._page()
        self.assertIsNone(page.find_creator("@nobody.here"))
        self.assertFalse(page.show_creator("@nobody.here"))


@requires_qt
class MainWindowLinkedCreatorNavigationTests(unittest.TestCase):
    def setUp(self):
        from app.storage.creator_store import CreatorStore
        from app.storage.library_store import AssetRecord, LibraryStore

        self.app = _app()
        self.tmp = Path(tempfile.mkdtemp(prefix="cmp_v131_nav_"))
        self.cstore = CreatorStore(self.tmp / "creators.db")
        self.creators = _add_creators(self.cstore)
        self.store = LibraryStore(self.tmp / "creators.db")
        self.asset = self.store.add_asset(AssetRecord(
            name="The Legend Barber", platform="Facebook", handle="61563385116301", page_type="Page",
            linked_creators="@hairbynay, @braidqueen"))

    def _window(self):
        from app.pages import creators as creators_module
        from app.services.asset_import import STORE_ID_OFFSET

        with mock.patch.object(creators_module, "creator_store", lambda: self.cstore):
            from app.main_window import MainWindow

            window = MainWindow()
        window.resize(1500, 950)
        window.show()
        assets = window.assets_page
        assets._store = self.store
        assets.creators_override = self.creators
        assets.reload_saved()
        self.ident = STORE_ID_OFFSET + self.asset.id
        window.navigate("assets")
        assets.select_asset(self.ident)
        self.app.processEvents()
        self.addCleanup(lambda: (window.close(), window.deleteLater(), self.app.processEvents()))
        return window

    def _tile(self, window, handle):
        from app.widgets.assets import LinkedCreatorTile

        grid = window.assets_page.details.creators_grid
        return next(grid.itemAt(i).widget() for i in range(grid.count())
                    if isinstance(grid.itemAt(i).widget(), LinkedCreatorTile) and grid.itemAt(i).widget().username == handle)

    def test_handle_click_opens_creator_on_page_two(self):
        window = self._window()
        tile = self._tile(window, "@braidqueen")
        QTest.mouseClick(tile.name, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, tile.name.rect().center())
        self.app.processEvents()
        creators = window.creators_page
        self.assertEqual(window.stack.currentIndex(), window.pages["creators"])
        self.assertEqual(creators.selected_username, "@braidqueen")
        self.assertEqual(creators.current_page, 2)
        self.assertFalse(creators.details_scroll.isHidden())
        self.assertEqual(creators.details.creator.username, "@braidqueen")

    def test_avatar_click_opens_creator(self):
        window = self._window()
        tile = self._tile(window, "@hairbynay")
        QTest.mouseClick(tile.avatar, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, QPoint(28, 28))
        self.app.processEvents()
        self.assertEqual(window.stack.currentIndex(), window.pages["creators"])
        self.assertEqual(window.creators_page.selected_username, "@hairbynay")

    def test_x_click_does_not_navigate(self):
        window = self._window()
        tile = self._tile(window, "@hairbynay")
        badge = tile.unlink_button
        with mock.patch("app.widgets.assets.UnlinkCreatorDialog.exec", lambda _d: QDialog.DialogCode.Rejected):
            QTest.mouseClick(badge, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, badge.rect().center())
        self.app.processEvents()
        self.assertEqual(window.stack.currentIndex(), window.pages["assets"])
        with mock.patch("app.widgets.assets.UnlinkCreatorDialog.exec", lambda _d: QDialog.DialogCode.Accepted):
            QTest.mouseClick(badge, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, badge.rect().center())
        self.app.processEvents()
        self.assertEqual(window.stack.currentIndex(), window.pages["assets"])
        self.assertEqual(self.store.get_asset(self.asset.id).linked_creators, "@braidqueen")

    def test_unknown_creator_stays_on_assets(self):
        window = self._window()
        with mock.patch("app.main_window.QMessageBox") as box:
            self.assertFalse(window.open_creator_profile("@nobody.here"))
        box.information.assert_called_once()
        self.assertEqual(window.stack.currentIndex(), window.pages["assets"])


if __name__ == "__main__":
    unittest.main()
