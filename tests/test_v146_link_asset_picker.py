"""Tests for v1.41.0 (test file v146) item 3: Creators > right-click > Link to Asset never links an asset twice.

An asset the creator (all target creators, for a group) is already linked to is greyed out in the picker with an
"Already linked" hint and can't be chosen (click, double-click, Link button). The reverse direction (My Assets >
Link Creator, the Manage Linked Creators dialog) already shows linked creators as "Linked" with Unlink only; linking
them again is a no-op - covered here too.

Temp CreatorStore + LibraryStore only; dialogs never shown modally (exec patched).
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
    os.environ["CMP_DATA_DIR"] = tempfile.mkdtemp(prefix="cmp_tests_v146_")
if sys.platform == "win32":
    os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(os.environ.get("WINDIR", r"C:\\Windows"), "Fonts"))

try:
    from PySide6.QtCore import QObject, QTimer, QUrl, Signal
    from PySide6.QtWidgets import QApplication, QWidget

    QT_ERROR = ""
except ImportError as error:  # pragma: no cover
    QT_ERROR = str(error)

requires_qt = unittest.skipIf(bool(QT_ERROR), f"Qt not available on this machine: {QT_ERROR}")


def _app():
    app = QApplication.instance() or QApplication(sys.argv[:1])
    if not app.styleSheet():
        styles = ROOT / "app" / "styles"
        app.setStyleSheet((styles / "theme.qss").read_text(encoding="utf-8")
                          + (styles / "reports.qss").read_text(encoding="utf-8"))
    return app


def _pump(times: int = 6):
    for _ in range(times):
        _app().processEvents()


class AlreadyLinkedRuleTests(unittest.TestCase):
    def _asset(self, creators):
        from app.data.asset_data import Asset

        return Asset(1, "Daily", "@daily", "YouTube", "Channel", "Monetized", 1, 1, tuple(creators), "Active", "", "",
                     "", "", "")

    def test_rule(self):
        from app.widgets.link_creators import already_linked

        asset = self._asset(["@Ali.Reels", "@sana.style"])
        self.assertTrue(already_linked(asset, ["ali.reels"]))             # any case, "@" optional
        self.assertTrue(already_linked(asset, ["@ali.reels", "SANA.STYLE"]))
        self.assertFalse(already_linked(asset, ["@ali.reels", "@new.one"]))   # a group with a new creator: allowed
        self.assertFalse(already_linked(asset, []))
        self.assertFalse(already_linked(self._asset([]), ["@ali.reels"]))


@requires_qt
class LinkAssetPickerTests(unittest.TestCase):
    def setUp(self):
        from app.data.sample_data import Creator
        from app.storage.creator_store import CreatorStore
        from app.storage.library_store import AssetRecord, LibraryStore

        self.app = _app()
        self.tmp = Path(tempfile.mkdtemp(prefix="cmp_v146_link_"))
        self.cstore = CreatorStore(self.tmp / "creators.db")
        for username, platform in (("ali.reels", "Instagram"), ("sana.style", "Instagram"), ("jokester", "TikTok")):
            self.cstore.add(Creator(username=username, niche="Comedy", followers="1K", views="0", videos=0, pending=0,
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
        _pump()

    def _dialog(self, handles):
        from app.widgets.link_creators import AssetPickerDialog

        dialog = AssetPickerDialog(self.library.list_assets(), len(handles), handles=handles)
        self.widgets.append(dialog)
        return dialog

    def test_linked_asset_is_greyed_out_and_not_selectable(self):
        from PySide6.QtCore import QPoint, Qt
        from PySide6.QtTest import QTest

        dialog = self._dialog(["@ali.reels"])
        dialog.show()
        _pump()
        linked, free = dialog.rows[self.daily.id], dialog.rows[self.urban.id]
        self.assertEqual(dialog.linked_ids(), [self.daily.id])
        self.assertTrue(linked.linked)
        self.assertFalse(linked.isEnabled())
        self.assertEqual(linked.count_label.text(), "Already linked")
        self.assertEqual(linked.property("linked"), "true")
        self.assertIsNotNone(linked.graphicsEffect())
        self.assertIn("already linked", linked.toolTip().lower())
        self.assertTrue(free.isEnabled())
        self.assertEqual(free.count_label.text(), "0 linked")
        QTest.mouseClick(linked, Qt.MouseButton.LeftButton, pos=QPoint(20, 20))
        dialog.choose(self.daily.id)
        linked.chosen.emit(self.daily.id)
        self.assertIsNone(dialog.chosen_id())
        self.assertFalse(dialog.link_button.isEnabled())
        self.assertEqual(linked.property("checked"), "false")
        linked.activated.emit(self.daily.id)               # double-click path
        self.assertEqual(dialog.result(), 0)
        dialog.accept()
        self.assertTrue(dialog.isVisible())                # nothing to accept
        dialog.choose(self.urban.id)
        self.assertEqual(dialog.chosen_id(), self.urban.id)
        self.assertTrue(dialog.link_button.isEnabled())

    def test_search_keeps_linked_rows_disabled(self):
        dialog = self._dialog(["@ali.reels"])
        dialog.search.setText("daily")
        self.assertEqual(dialog.visible_ids(), [self.daily.id])
        self.assertFalse(dialog.rows[self.daily.id].isEnabled())
        dialog.search.clear()
        self.assertEqual(sorted(dialog.visible_ids()), sorted([self.daily.id, self.urban.id]))

    def test_group_with_a_new_creator_can_still_link(self):
        dialog = self._dialog(["@ali.reels", "@jokester"])
        self.assertEqual(dialog.linked_ids(), [])
        dialog.choose(self.daily.id)
        self.assertEqual(dialog.chosen_id(), self.daily.id)

    def test_no_handles_keeps_the_old_behaviour(self):
        from app.widgets.link_creators import AssetPickerDialog

        dialog = AssetPickerDialog(self.library.list_assets(), 1)
        self.widgets.append(dialog)
        self.assertEqual(dialog.linked_ids(), [])

    def test_creators_right_click_link_passes_the_creator(self):
        from PySide6.QtWidgets import QDialog

        from app.pages import creators as module

        with mock.patch.object(module, "creator_store", lambda: self.cstore):
            page = module.CreatorsPage()
        page.library = self.library
        page.resize(1500, 950)
        page.show()
        self.widgets.append(page)
        _pump()
        seen = {}

        def fake_exec(dialog):
            seen["dialog"] = dialog
            dialog.choose(self.daily.id)            # the already-linked asset: refused
            return QDialog.DialogCode.Accepted

        with mock.patch("app.widgets.link_creators.AssetPickerDialog.exec", fake_exec):
            self.assertEqual(page.link_to_asset("@ali.reels"), 0)
        dialog = seen["dialog"]
        self.assertEqual(dialog.handles, ("@ali.reels",))
        self.assertEqual(dialog.linked_ids(), [self.daily.id])
        self.assertEqual(self.library.get_asset(self.daily.id).linked_creators, "@ali.reels")   # not linked twice
        menu = page.selection_menu("@ali.reels")
        self.assertIn("Link to Asset", [action.text() for action in menu.actions()])
        menu.deleteLater()


@requires_qt
class ReverseDirectionTests(unittest.TestCase):
    def test_manage_dialog_never_links_a_linked_creator_again(self):
        from app.data.asset_data import Asset
        from app.data.sample_data import Creator
        from app.widgets.link_creators import LinkCreatorsDialog

        _app()
        asset = Asset(1, "Daily", "@daily", "YouTube", "Channel", "Monetized", 1, 1, ("@ali.reels",), "Active", "",
                      "", "", "", "")
        creators = [Creator(username="@ali.reels", niche="Comedy", followers="1K", views="0", videos=0, pending=0,
                            avatar=1, platform="Instagram"),
                    Creator(username="@jokester", niche="Comedy", followers="1K", views="0", videos=0, pending=0,
                            avatar=1, platform="TikTok")]
        calls = []
        dialog = LinkCreatorsDialog(asset, creators, link=lambda handles: calls.append(tuple(handles)))
        try:
            linked_key = next(key for key, creator in dialog.entries if creator.username == "@ali.reels")
            self.assertTrue(dialog.is_linked(linked_key))
            self.assertIn("Unlink", dialog.rows[linked_key].action_button.text())
            dialog.set_selected([key for key, _c in dialog.entries])
            self.assertNotIn(linked_key, dialog.selected_available())     # "Link Selected" skips it
            self.assertEqual(dialog._apply([linked_key], True), 0)
            self.assertEqual(calls, [])
        finally:
            dialog.close()
            dialog.deleteLater()
            _pump()


if __name__ == "__main__":
    unittest.main()
