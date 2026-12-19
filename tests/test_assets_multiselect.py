"""Tests for My Assets multi-select + delete persistence (v1.11.0): rubber-band drag selection, checkbox visibility,
Ctrl+click, right-click menu (Select All respects filters, Unselect All, Delete Assets (N)), confirm text / Cancel,
single + bulk delete for demo and saved assets, persistence across a page re-open and a fresh MainWindow.

Every test uses its own temp data folder (LibraryStore in a temp dir; CMP_DATA_DIR patched for the MainWindow test).
QMessageBox is always mocked. Real app data and real QSettings are never touched.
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
    os.environ["CMP_DATA_DIR"] = tempfile.mkdtemp(prefix="cmp_tests_multiselect_")
if sys.platform == "win32":
    os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(os.environ.get("WINDIR", r"C:\\Windows"), "Fonts"))

try:
    from PySide6.QtWidgets import QApplication

    QT_ERROR = ""
except ImportError as error:  # pragma: no cover
    QT_ERROR = str(error)

requires_qt = unittest.skipIf(bool(QT_ERROR), f"Qt not available on this machine: {QT_ERROR}")


def _app():
    app = QApplication.instance() or QApplication(sys.argv[:1])
    if not app.styleSheet():
        app.setStyleSheet((ROOT / "app" / "styles" / "theme.qss").read_text(encoding="utf-8"))
    return app


def _saved_record(name: str, handle: str, platform: str = "Instagram"):
    from app.storage.library_store import AssetRecord

    return AssetRecord(name=name, platform=platform, followers=1200, handle=handle, page_monetization="Pending",
                       status="Active", asset_type="Profile")


@requires_qt
class MultiSelectTests(unittest.TestCase):
    def setUp(self):
        from app.storage.library_store import LibraryStore

        self.app = _app()
        self.tmp = Path(tempfile.mkdtemp(prefix="cmp_multiselect_"))
        self.store = LibraryStore(self.tmp / "creators.db")
        self.store.add_asset(_saved_record("Saved One", "@saved.one"))
        self.store.add_asset(_saved_record("Saved Two", "@saved.two", "TikTok"))
        self.patch = mock.patch("app.pages.assets.QMessageBox")
        self.box = self.patch.start()
        self.box.StandardButton = __import__("PySide6.QtWidgets", fromlist=["QMessageBox"]).QMessageBox.StandardButton
        self.pages = []

    def tearDown(self):
        self.patch.stop()
        for page in self.pages:
            page.close()
            page.deleteLater()
        self.app.processEvents()

    def _page(self):
        from app.pages.assets import AssetsPage

        page = AssetsPage(store=self.store)
        page.resize(1440, 900)
        page.show()
        self.app.processEvents()
        self.pages.append(page)
        return page

    def _answer(self, yes: bool):
        button = self.box.StandardButton.Yes if yes else self.box.StandardButton.No
        self.box.question.return_value = button

    @staticmethod
    def _mouse(widget, kind, point, buttons, button=None, modifiers=None):
        from PySide6.QtCore import QEvent, QPointF, Qt
        from PySide6.QtGui import QMouseEvent

        types = {"press": QEvent.Type.MouseButtonPress, "move": QEvent.Type.MouseMove,
                 "release": QEvent.Type.MouseButtonRelease}
        local = QPointF(point)
        event = QMouseEvent(types[kind], local, QPointF(widget.mapToGlobal(point)),
                            button if button is not None else Qt.MouseButton.NoButton, buttons,
                            modifiers if modifiers is not None else Qt.KeyboardModifier.NoModifier)
        QApplication.sendEvent(widget, event)

    def _drag(self, page, start, end, modifiers=None):
        from PySide6.QtCore import QPoint, Qt

        host = page.cards_host
        left, none = Qt.MouseButton.LeftButton, Qt.MouseButton.NoButton
        self._mouse(host, "press", start, left, left, modifiers)
        middle = QPoint((start.x() + end.x()) // 2, (start.y() + end.y()) // 2)
        self._mouse(host, "move", middle, left, none, modifiers)
        band_visible = host.band.isVisible()
        self._mouse(host, "move", end, left, none, modifiers)
        self._mouse(host, "release", end, none, left, modifiers)
        self.app.processEvents()
        return band_visible

    def _menu_texts(self, menu):
        return [action.text() for action in menu.actions() if not action.isSeparator()]

    def _action(self, menu, prefix):
        return next(a for a in menu.actions() if a.text().startswith(prefix))

    # ------------------------------------------------------------------ selection
    def test_rubber_band_selects_cards_and_shows_checkboxes(self):
        from PySide6.QtCore import QPoint

        page = self._page()
        self.assertGreaterEqual(page._card_columns, 2)
        columns = page._card_columns
        first = page.cards[0].geometry()
        start = QPoint(first.left() + 10, first.bottom() + 1 + page.CARD_SPACING // 2)  # row gap = empty space
        target = page.cards[2 * columns + 1].geometry().center()
        self.assertTrue(self._drag(page, start, target), "lime drag box shown while dragging")
        self.assertFalse(page.cards_host.band.isVisible(), "drag box hidden after release")
        expected = {page.cards[i].asset.identifier for i in (columns, columns + 1, 2 * columns, 2 * columns + 1)}
        self.assertEqual(page.checked_ids, expected)
        for card in page.cards:
            checked = card.asset.identifier in expected
            self.assertEqual(card.is_checked(), checked)
            self.assertEqual(card.check.isVisible(), checked)
            self.assertEqual(card.property("checked"), checked)

        # Ctrl+drag adds; a plain click on empty space clears
        corner = page.cards[0].geometry().center()
        gap = QPoint(page.cards[0].geometry().right() + page.CARD_SPACING // 2, first.top() + 20)
        from PySide6.QtCore import Qt

        self._drag(page, gap, corner, Qt.KeyboardModifier.ControlModifier)
        self.assertEqual(page.checked_ids, expected | {page.cards[0].asset.identifier})
        left = Qt.MouseButton.LeftButton
        self._mouse(page.cards_host, "press", gap, left, left)
        self._mouse(page.cards_host, "release", gap, Qt.MouseButton.NoButton, left)
        self.assertEqual(page.checked_ids, set())
        self.assertFalse(any(card.check.isVisible() for card in page.cards))

    def test_ctrl_click_toggles_plain_click_opens_details_and_escape_clears(self):
        from PySide6.QtCore import QPoint, Qt
        from PySide6.QtTest import QTest

        page = self._page()
        card_a, card_b = page.cards[0], page.cards[1]
        QTest.mouseClick(card_a, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.ControlModifier, QPoint(150, 120))
        QTest.mouseClick(card_b, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.ControlModifier, QPoint(150, 120))
        self.assertEqual(page.checked_ids, {card_a.asset.identifier, card_b.asset.identifier})
        card_b.check.click()  # the checkbox unselects its card
        self.assertEqual(page.checked_ids, {card_a.asset.identifier})
        QTest.mouseClick(card_a, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.ControlModifier, QPoint(150, 120))
        self.assertEqual(page.checked_ids, set())

        page.set_checked_ids({card_a.asset.identifier, card_b.asset.identifier})
        page.cards_host.setFocus()
        QTest.keyClick(page.cards_host, Qt.Key.Key_Escape)
        self.assertEqual(page.checked_ids, set())

        page.set_checked_ids({card_a.asset.identifier})
        QTest.mouseClick(card_b, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, QPoint(150, 120))
        self.assertEqual(page.selected_id, card_b.asset.identifier)
        self.assertFalse(page.details_scroll.isHidden())
        self.assertEqual(page.checked_ids, set(), "plain click opens details and drops the multi-selection")

    def test_menu_select_all_respects_filters_and_unselect_all(self):
        page = self._page()
        page.platform_combo.setCurrentText("Instagram")
        page.set_tab("Pending")
        visible = {a.identifier for a in page._filtered()}
        self.assertTrue(visible)
        self.assertLess(len(visible), len(page.assets))
        menu = page.selection_menu()
        self.assertEqual(self._menu_texts(menu), ["Select All", "Unselect All", "Open Asset", "Edit Asset",
                                                  "Link / Unlink Creator", "Delete Assets (0)"])  # v1.26.0 order
        self.assertEqual(sum(a.isSeparator() for a in menu.actions()), 2)
        self.assertFalse(self._action(menu, "Delete").isEnabled())
        self._action(menu, "Select All").trigger()
        self.assertEqual(page.checked_ids, visible)
        self.assertEqual({c.asset.identifier for c in page.cards if not c.check.isHidden()}, visible)
        menu = page.selection_menu()
        self.assertEqual(self._action(menu, "Delete").text(), f"Delete Assets ({len(visible)})")
        self._action(menu, "Unselect All").trigger()
        self.assertEqual(page.checked_ids, set())

        # search filter + changing filters drops hidden cards from the selection
        page.set_tab("All Assets")
        page.platform_combo.setCurrentText("All Platforms")
        page.search.setText("saved")
        page.select_all()
        self.assertEqual({a.name for a in page.selected_assets()}, {"Saved One", "Saved Two"})
        page.search.setText("Saved One")
        self.assertEqual({a.name for a in page.selected_assets()}, {"Saved One"})

    def test_right_click_unselected_card_selects_it(self):
        page = self._page()
        page.set_checked_ids({page.cards[0].asset.identifier, page.cards[1].asset.identifier})
        menu = page.selection_menu(page.cards[1].asset.identifier)  # already selected: keeps both
        self.assertEqual(self._action(menu, "Delete").text(), "Delete Assets (2)")
        menu = page.selection_menu(page.cards[3].asset.identifier)  # not selected: selects only that card
        self.assertEqual(page.checked_ids, {page.cards[3].asset.identifier})
        self.assertEqual(self._action(menu, "Delete").text(), "Delete Assets (1)")

    # ------------------------------------------------------------------ delete
    def test_bulk_delete_confirm_text_and_cancel_keeps_everything(self):
        page = self._page()
        before = [a.identifier for a in page.assets]
        page.select_all()
        count = len(page.checked_ids)
        self._answer(False)
        self._action(page.selection_menu(), "Delete").trigger()
        args = self.box.question.call_args.args
        self.assertEqual(args[1], f"Delete Assets ({count})")
        self.assertIn(f"Delete {count} selected assets?", args[2])
        self.assertIn("2 saved assets will be removed from your library", args[2])
        self.assertIn(f"{count - 2} demo assets will stay hidden after restart", args[2])
        self.assertEqual([a.identifier for a in page.assets], before)
        self.assertEqual(len(self.store.list_assets()), 2)
        self.assertEqual(self.store.deleted_demo_assets(), set())
        self.assertEqual(len(page.checked_ids), count, "Cancel keeps the selection")

    def test_single_delete_demo_and_saved_persist(self):
        from app.pages.assets import AssetsPage

        page = self._page()
        demo = next(a for a in page.assets if a.store_id is None)
        saved = next(a for a in page.assets if a.name == "Saved One")
        self._answer(True)
        page.delete_asset(demo.identifier)
        self.assertIn("stays hidden after restart", self.box.question.call_args.args[2])
        page.delete_asset(saved.identifier)
        self.assertEqual(self.store.deleted_demo_assets(), {demo.identifier})
        self.assertEqual([r.name for r in self.store.list_assets()], ["Saved Two"])
        reopened = AssetsPage(store=self.store)
        self.pages.append(reopened)
        names = {a.name for a in reopened.assets}
        self.assertNotIn(demo.name, names)
        self.assertNotIn("Saved One", names)
        self.assertIn("Saved Two", names)

    def test_details_delete_button_uses_shared_delete(self):
        page = self._page()
        page.select_asset(page.cards[0].asset.identifier)
        target = page.selected_id
        self._answer(True)
        page.details.deleteRequested.emit(target)
        self.assertNotIn(target, {a.identifier for a in page.assets})
        self.assertTrue(page.details.asset is None or page.details.asset.identifier != target)

    def test_mixed_bulk_delete_refreshes_counts_and_persists(self):
        from app.pages.assets import AssetsPage, QLabel

        page = self._page()
        total = len(page.assets)
        saved = next(a for a in page.assets if a.name == "Saved Two")
        demos = [a for a in page.assets if a.store_id is None][:3]
        demo_monetized = sum(a.monetization == "Monetized" for a in demos)
        monetized_before = sum(a.monetization == "Monetized" for a in page.assets)
        page.select_asset(demos[0].identifier)  # details panel shows a to-be-deleted asset
        page.set_checked_ids({saved.identifier, *(a.identifier for a in demos)})
        self._answer(True)
        self._action(page.selection_menu(), "Delete Assets (4)").trigger()
        self.assertIn("Delete 4 selected assets?", self.box.question.call_args.args[2])
        self.assertIn("1 saved asset will be removed", self.box.question.call_args.args[2])
        self.assertEqual(len(page.assets), total - 4)
        self.assertEqual(len(page.cards), total - 4)
        self.assertEqual(page.checked_ids, set())
        self.assertEqual(page.tab_buttons["All Assets"].text(), f"All Assets ({total - 4})")
        self.assertEqual(page.tab_buttons["Monetized"].text(), f"Monetized ({monetized_before - demo_monetized})")
        self.assertEqual(page.stat_cards[0].findChild(QLabel, "AssetStatValue").text(), str(total - 4))
        self.assertEqual(page.result_label.text(), f"Showing {total - 4} of {total - 4} assets")
        self.assertNotIn(page.selected_id, {saved.identifier, *(a.identifier for a in demos)})
        self.assertEqual([r.name for r in self.store.list_assets()], ["Saved One"])
        self.assertEqual(self.store.deleted_demo_assets(), {a.identifier for a in demos})

        reopened = AssetsPage(store=self.store)
        self.pages.append(reopened)
        self.assertEqual(len(reopened.assets), total - 4)
        self.assertFalse({a.identifier for a in demos} & {a.identifier for a in reopened.assets})

        self.store.restore_deleted_demo_assets()
        self.assertEqual(len(AssetsPage(store=self.store).assets), total - 1)


@requires_qt
class RestartPersistenceTests(unittest.TestCase):
    def test_bulk_delete_survives_fresh_main_window(self):
        from app.storage import library_store as module

        app = _app()
        data = tempfile.mkdtemp(prefix="cmp_multiselect_restart_")
        previous = module._store
        try:
            with mock.patch.dict(os.environ, {"CMP_DATA_DIR": data}), \
                    mock.patch("app.pages.assets.QMessageBox") as box:
                from PySide6.QtWidgets import QMessageBox

                box.StandardButton = QMessageBox.StandardButton
                box.question.return_value = QMessageBox.StandardButton.Yes
                module._store = None
                module.library_store().add_asset(_saved_record("Restart Saved", "@restart.saved"))
                page, window = self._open()
                total = len(page.assets)
                doomed = [a for a in page.assets if a.name == "Restart Saved"] + \
                         [a for a in page.assets if a.store_id is None][:2]
                page.set_checked_ids(a.identifier for a in doomed)
                page.delete_selected()
                self.assertEqual(len(page.assets), total - 3)
                self._close(window)

                module._store = None  # simulated restart: new store object, same CMP_DATA_DIR
                page, window = self._open()
                self.assertEqual(len(page.assets), total - 3)
                ids = {a.identifier for a in page.assets}
                self.assertFalse(ids & {a.identifier for a in doomed if a.store_id is None})
                self.assertNotIn("Restart Saved", {a.name for a in page.assets})
                self.assertEqual(page.tab_buttons["All Assets"].text(), f"All Assets ({total - 3})")
                self._close(window)
        finally:
            module._store = previous
            app.processEvents()

    def _open(self):
        from app.main_window import MainWindow

        window = MainWindow()
        window.navigate("assets")
        QApplication.instance().processEvents()
        container = window.stack.widget(window.pages["assets"])
        return container.page, window

    @staticmethod
    def _close(window):
        window.close()
        window.deleteLater()
        QApplication.instance().processEvents()


if __name__ == "__main__":
    unittest.main()
