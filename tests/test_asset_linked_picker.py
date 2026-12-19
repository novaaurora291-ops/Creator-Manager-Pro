"""Edit Asset > Linked Creators picker (v1.14.0): search by name / @handle, live count, followers text ("48.2K followers"
/ "—"), initials when no photo, linked creators open checked, selections kept across searches, Save persists link +
unlink (details list + count update at once, reopen shows it), Cancel discards. Temp stores; exec patched."""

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
    os.environ["CMP_DATA_DIR"] = tempfile.mkdtemp(prefix="cmp_tests_picker_")

try:
    from PySide6.QtWidgets import QApplication, QDialog

    QT_ERROR = ""
except ImportError as error:  # pragma: no cover
    QT_ERROR = str(error)

requires_qt = unittest.skipIf(bool(QT_ERROR), f"Qt not available: {QT_ERROR}")

CREATORS = (("braid.queen", "Braid Queen", "48.2K"), ("silkpress.diary", "Silk Press Diary", "26400"),
            ("locs.by.lena", "Locs by Lena", "13.8K"), ("no.count", "No Count", ""))


def _app():
    app = QApplication.instance() or QApplication(sys.argv[:1])
    if not app.styleSheet():
        app.setStyleSheet((ROOT / "app" / "styles" / "theme.qss").read_text(encoding="utf-8"))
    return app


@requires_qt
class LinkedPickerTests(unittest.TestCase):
    def setUp(self):
        from app.data.sample_data import Creator
        from app.storage.creator_store import CreatorStore
        from app.storage.library_store import AssetRecord, LibraryStore

        self.app = _app()
        self.tmp = Path(tempfile.mkdtemp(prefix="cmp_picker_"))
        self.store = LibraryStore(self.tmp / "creators.db")
        cstore = CreatorStore(self.tmp / "creators.db")
        for username, name, followers in CREATORS:
            cstore.add(Creator(username="@" + username, niche="Styling & Care", followers=followers, views="0",
                               videos=0, pending=0, avatar=1, platform="Instagram", display_name=name,
                               source="manual"))
        self.creators = cstore.list_creators()
        self.record = self.store.add_asset(AssetRecord(name="gemmologodutturc", platform="Facebook",
                                                       handle="@gemmologodutturc",
                                                       linked_creators="@braid.queen, @silkpress.diary"))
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
        self.widgets.append(page)
        return page

    def _ident(self):
        from app.services.asset_import import STORE_ID_OFFSET

        return STORE_ID_OFFSET + self.record.id

    def _picker(self, handles=()):
        from app.widgets.link_creators import LinkedCreatorsPicker

        picker = LinkedCreatorsPicker(self.creators)
        picker.load(handles)
        self.widgets.append(picker)
        return picker

    def test_rows_followers_initials_and_count(self):
        picker = self._picker(["@braid.queen", "@silkpress.diary"])
        self.assertEqual(picker.count_label.text(), "2 selected")
        self.assertEqual(picker.rows["braid.queen"].followers_label.text(), "48.2K followers")
        self.assertEqual(picker.rows["silkpress.diary"].followers_label.text(), "26.4K followers")
        self.assertEqual(picker.rows["no.count"].followers_label.text(), "—")
        self.assertFalse(picker.rows["locs.by.lena"].has_photo)
        self.assertEqual(picker.rows["braid.queen"].property("checked"), "true")
        self.assertTrue(picker.rows["braid.queen"].check.isChecked())
        self.assertEqual(picker.rows["locs.by.lena"].property("checked"), "false")
        picker.toggle("locs.by.lena")
        self.assertEqual(picker.count_label.text(), "3 selected")

    def test_search_name_and_handle_keeps_selection(self):
        picker = self._picker(["@braid.queen"])
        picker.search.setText("lena")
        self.assertEqual(picker.visible_keys(), ["locs.by.lena"])
        picker.toggle("locs.by.lena")
        picker.search.setText("@silkpress")
        self.assertEqual(picker.visible_keys(), ["silkpress.diary"])
        picker.search.setText("zzz")
        self.assertEqual(picker.visible_keys(), [])
        self.assertTrue(picker.empty.isVisibleTo(picker))
        picker.search.setText("")
        self.assertEqual(picker.selected, {"braid.queen", "locs.by.lena"})
        self.assertEqual(picker.handles(), ("@braid.queen", "@locs.by.lena"))

    def test_unknown_linked_handle_shown_and_unlinkable(self):
        picker = self._picker(["@old.partner"])
        self.assertIn("old.partner", picker.rows)
        self.assertEqual(picker.rows["old.partner"].followers_label.text(), "—")
        picker.toggle("old.partner")
        self.assertEqual(picker.handles(), ())

    def _edit(self, page, action, accept=True):
        def fake_exec(dialog):
            action(dialog.form.creators)
            if accept:
                dialog._accept()
                return dialog.result()
            return QDialog.DialogCode.Rejected

        with mock.patch("app.pages.assets.AssetDialog.exec", fake_exec):
            page.edit_asset(self._ident())

    def test_save_link_and_unlink_updates_details_and_reopen(self):
        from app.pages.assets import AssetsPage
        from app.storage.library_store import LibraryStore

        page = self._page()
        page.select_asset(self._ident())

        def change(picker):
            self.assertEqual(picker.count_label.text(), "2 selected")
            picker.toggle("silkpress.diary")  # unlink
            picker.search.setText("lena")
            picker.toggle("locs.by.lena")  # link
            picker.search.setText("")

        self._edit(page, change)
        self.assertEqual(self.store.get_asset(self.record.id).linked_creators, "@braid.queen, @locs.by.lena")
        self.assertEqual(page._asset(self._ident()).creators, ("@braid.queen", "@locs.by.lena"))
        self.assertEqual(page.details.creators_title.text(), "Linked Creators (2)")
        reopened = AssetsPage(store=LibraryStore(self.tmp / "creators.db"))
        reopened.creators_override = self.creators
        self.widgets.append(reopened)
        seen = []
        self._edit(reopened, lambda picker: seen.append((sorted(picker.selected), picker.count_label.text())),
                   accept=False)
        self.assertEqual(seen, [(["braid.queen", "locs.by.lena"], "2 selected")])

    def test_unlink_all(self):
        page = self._page()
        page.select_asset(self._ident())

        def clear(picker):
            for key in list(picker.selected):
                picker.toggle(key)

        self._edit(page, clear)
        self.assertEqual(self.store.get_asset(self.record.id).linked_creators, "")
        self.assertEqual(page.details.creators_title.text(), "Linked Creators (0)")

    def test_cancel_discards(self):
        page = self._page()
        page.select_asset(self._ident())

        def change(picker):
            picker.toggle("braid.queen")
            picker.toggle("locs.by.lena")

        self._edit(page, change, accept=False)
        self.assertEqual(self.store.get_asset(self.record.id).linked_creators, "@braid.queen, @silkpress.diary")
        seen = []
        self._edit(page, lambda picker: seen.append(sorted(picker.selected)), accept=False)
        self.assertEqual(seen, [["braid.queen", "silkpress.diary"]])


if __name__ == "__main__":
    unittest.main()
