"""v1.22.0 Video Manager > Import Excel > "Assign unmatched": searchable creator picker.

Name search, @handle search (with and without "@"), same-name creators picked by saved creator ID, keyboard
(Up / Down / Enter / Esc) and assignment of the unmatched rows. Fixture data is built here (temp CMP_DATA_DIR)."""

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

from app.services import video_import as vi  # noqa: E402

try:
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication

    QT_ERROR = ""
except ImportError as error:  # pragma: no cover
    QT_ERROR = str(error)

requires_qt = unittest.skipIf(bool(QT_ERROR), f"Qt not available on this machine: {QT_ERROR}")

OPTIONS = [
    vi.CreatorOption("braid.queen", "@braid.queen", "Instagram", 1, name="Braid Queen"),
    vi.CreatorOption("ali.cuts", "@ali.cuts", "Instagram", 5, name="Ali Khan"),
    vi.CreatorOption("alikhan.tt", "@alikhan.tt", "TikTok", 6, name="Ali Khan"),       # same name, other creator
    vi.CreatorOption("fade.master", "@fade.master", "YouTube", 7),                      # no name -> handle
]

HEADERS = ["#", "Title", "URL", "Views", "Likes", "Profile", "Platform", "Status"]
ROWS = [
    [1, "Matched clip", "https://www.instagram.com/reel/PICK1/", "1.2K", "30", "@braid.queen", "Instagram", "Pending"],
    [2, "Unknown one", "https://www.facebook.com/reel/2000000000000002/", "3M", "11.7K", "@nobody.a", "Facebook",
     "Pending"],
    [3, "Unknown two", "https://www.facebook.com/reel/2000000000000003/", "136K", "1.6K", "@nobody.b", "Facebook",
     "Pending"],
]


def ids(options):
    return [option.creator_id for option in options]


class CreatorSearchTests(unittest.TestCase):
    def test_name_search(self):
        self.assertEqual(ids(vi.filter_creators(OPTIONS, "ali")), [5, 6])
        self.assertEqual(ids(vi.filter_creators(OPTIONS, "Ali Khan")), [5, 6])
        self.assertEqual(ids(vi.filter_creators(OPTIONS, "khan")), [5, 6])
        self.assertEqual(ids(vi.filter_creators(OPTIONS, "QUEEN")), [1])
        self.assertEqual(ids(vi.filter_creators(OPTIONS, "zzz")), [])
        self.assertEqual(ids(vi.filter_creators(OPTIONS, "")), [1, 5, 6, 7])
        self.assertEqual(ids(vi.filter_creators(OPTIONS, "  ")), [1, 5, 6, 7])

    def test_handle_search_with_and_without_at(self):
        self.assertEqual(ids(vi.filter_creators(OPTIONS, "@braid")), [1])
        self.assertEqual(ids(vi.filter_creators(OPTIONS, "braid.q")), [1])
        self.assertEqual(ids(vi.filter_creators(OPTIONS, "@ALIKHAN.TT")), [6])
        self.assertEqual(ids(vi.filter_creators(OPTIONS, "alikhan")), [6, 5])     # handle start ranks first
        self.assertEqual(ids(vi.filter_creators(OPTIONS, "@fade.master")), [7])
        self.assertEqual(ids(vi.filter_creators(OPTIONS, "master")), [7])         # middle of a handle
        self.assertEqual(ids(vi.filter_creators(OPTIONS, "@")), [1, 5, 6, 7])
        self.assertEqual(ids(vi.filter_creators(OPTIONS, "@nobody")), [])

    def test_option_label_and_equality(self):
        self.assertEqual(OPTIONS[1].label, "Ali Khan")
        self.assertEqual(OPTIONS[3].label, "fade.master")
        self.assertEqual(vi.short_platform("Instagram"), "IG")
        # display fields don't change identity: same creator with/without photo info is equal
        self.assertEqual(vi.CreatorOption("ali.cuts", "@ali.cuts", "Instagram", 5), OPTIONS[1])
        self.assertNotEqual(OPTIONS[1], OPTIONS[2])


@requires_qt
class CreatorPickerWidgetTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def _picker(self):
        from app.widgets.creator_picker import CreatorPicker

        picker = CreatorPicker(OPTIONS, "Select creator…")
        picker.resize(250, 36)
        picker.show()
        self.addCleanup(picker.deleteLater)
        self.addCleanup(picker.hidePopup)
        return picker

    def test_popup_opens_below_with_search_and_rows(self):
        from app.widgets.creator_picker import SEARCH_PLACEHOLDER, handle_line

        picker = self._picker()
        self.assertEqual(picker.display_text(), "Select creator…")
        self.assertIsNone(picker.currentData())
        picker.click()
        popup = picker.popup
        self.assertTrue(picker.isPopupVisible())
        self.assertEqual(popup.search.placeholderText(), SEARCH_PLACEHOLDER)
        self.assertEqual(popup.search.placeholderText(), "Search name or @username...")
        self.assertIn(popup.search_icon, popup.search.actions())       # magnifying-glass icon
        self.assertEqual(popup.visible_ids(), [1, 5, 6, 7])
        top_left = picker.mapToGlobal(picker.rect().bottomLeft())
        self.assertGreaterEqual(popup.geometry().top(), top_left.y())  # directly below the trigger
        self.assertLessEqual(popup.geometry().top() - top_left.y(), 8)
        self.assertEqual(handle_line(OPTIONS[0]), "@braid.queen • IG")
        self.assertEqual(handle_line(OPTIONS[2]), "@alikhan.tt • TikTok")
        popup.search.setText("@ali")
        self.assertEqual(popup.visible_ids(), [5, 6])
        popup.search.setText("ali")                                    # without @ gives the same creators
        self.assertEqual(sorted(popup.visible_ids()), [5, 6])
        popup.search.setText("nothing here")
        self.assertEqual(popup.visible_ids(), [])
        self.assertFalse(popup.empty_label.isHidden())

    def test_keyboard_up_down_enter_esc(self):
        picker = self._picker()
        changes = []
        picker.currentIndexChanged.connect(changes.append)
        QTest.keyClick(picker, Qt.Key.Key_Down)                        # Down on the trigger opens the popup
        popup = picker.popup
        self.assertTrue(picker.isPopupVisible())
        self.assertEqual(popup.highlighted_id(), 1)
        QTest.keyClick(popup.search, Qt.Key.Key_Up)                    # stays on the first row
        self.assertEqual(popup.highlighted_id(), 1)
        QTest.keyClick(popup.search, Qt.Key.Key_Down)
        QTest.keyClick(popup.search, Qt.Key.Key_Down)
        self.assertEqual(popup.highlighted_id(), 6)
        QTest.keyClick(popup.search, Qt.Key.Key_Up)
        self.assertEqual(popup.highlighted_id(), 5)
        for _ in range(10):
            QTest.keyClick(popup.search, Qt.Key.Key_Down)              # stops at the last row
        self.assertEqual(popup.highlighted_id(), 7)
        QTest.keyClick(popup.search, Qt.Key.Key_Escape)                # Esc closes, nothing chosen
        self.assertFalse(picker.isPopupVisible())
        self.assertIsNone(picker.currentData())
        self.assertEqual(changes, [])
        picker.showPopup()
        QTest.keyClicks(popup.search, "@alikhan")
        self.assertEqual(popup.highlighted_id(), 6)
        QTest.keyClick(popup.search, Qt.Key.Key_Return)                # Enter picks + closes
        self.assertFalse(picker.isPopupVisible())
        self.assertEqual(picker.currentData().creator_id, 6)
        self.assertEqual(len(changes), 1)
        self.assertEqual(picker.display_text(), "Ali Khan  @alikhan.tt")
        picker.showPopup()                                             # reopens on the chosen creator
        self.assertEqual(popup.search.text(), "")
        self.assertEqual(popup.highlighted_id(), 6)
        QTest.keyClick(popup.search, Qt.Key.Key_Enter)                 # keypad Enter works too
        self.assertFalse(picker.isPopupVisible())

    def test_click_selects_by_id_among_same_names(self):
        picker = self._picker()
        picker.showPopup()
        popup = picker.popup
        popup.search.setText("Ali Khan")
        self.assertEqual(popup.visible_ids(), [5, 6])
        second = popup.list.item(1)
        rect = popup.list.visualItemRect(second)
        QTest.mouseClick(popup.list.viewport(), Qt.MouseButton.LeftButton, pos=rect.center())
        self.assertFalse(picker.isPopupVisible())
        self.assertEqual(picker.currentData().creator_id, 6)
        self.assertEqual(picker.currentData().username, "@alikhan.tt")
        self.assertTrue(picker.select_creator_id(5))
        self.assertEqual(picker.currentData().username, "@ali.cuts")
        self.assertFalse(picker.select_creator_id(999))
        self.assertEqual(picker.currentData().creator_id, 5)

    def test_avatar_photo_or_initials_with_platform_badge(self):
        from PySide6.QtGui import QColor, QImage

        from app.widgets.creator_picker import creator_avatar

        folder = tempfile.mkdtemp(prefix="cmp_picker_photo_")
        photo = os.path.join(folder, "p.png")
        image = QImage(96, 96, QImage.Format.Format_RGB32)
        image.fill(QColor("#3366CC"))
        image.save(photo)
        with_photo = vi.CreatorOption("pic.one", "@pic.one", "Instagram", 9, name="Pic One", photo_path=photo)
        without = vi.CreatorOption("no.pic", "@no.pic", "Facebook", 10, name="No Pic")
        for option in (with_photo, without):
            pixmap = creator_avatar(option, 34)
            self.assertFalse(pixmap.isNull())
            self.assertEqual(round(pixmap.width() / pixmap.devicePixelRatio()), 34)
        centre = creator_avatar(with_photo, 34).toImage().pixelColor(34 * 3 // 2, 34 * 3 // 2)
        self.assertEqual(centre.name().upper(), "#3366CC")             # the saved photo is drawn


def write_xlsx(path: str, rows=ROWS) -> str:
    from openpyxl import Workbook

    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Extracted Links"
    sheet.append(HEADERS)
    for row in rows:
        sheet.append(list(row))
    workbook.save(path)
    return path


@requires_qt
class AssignUnmatchedPickerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        import app.storage.creator_store as creator_module
        import app.storage.library_store as library_module
        from app.data.sample_data import Creator

        self.data = tempfile.mkdtemp(prefix="cmp_picker_data_")
        self.env = mock.patch.dict(os.environ, {"CMP_DATA_DIR": self.data})
        self.env.start()
        creator_module._store = None
        library_module._store = None
        self.addCleanup(self._reset)
        store = creator_module.creator_store()
        self.saved = {}
        for username, platform, name in (("braid.queen", "Instagram", "Braid Queen"),
                                         ("same.one", "Facebook", "Same Name"),
                                         ("same.two", "Facebook", "Same Name")):
            creator = store.add(Creator(username=username, niche="Comedy", followers="10K", views="0", videos=0,
                                        pending=0, avatar=2, platform=platform, source="manual", display_name=name))
            self.saved[username] = creator.id
        self.path = write_xlsx(os.path.join(self.data, "picker_demo.xlsx"))

    def _reset(self):
        import app.storage.creator_store as creator_module
        import app.storage.library_store as library_module

        self.env.stop()
        creator_module._store = None
        library_module._store = None

    def _dialog(self):
        from app.pages.videos import VideosPage
        from app.widgets.video_import import VideoImportDialog

        page = VideosPage()
        page.resize(1400, 900)
        dialog = VideoImportDialog(self.path, page.creator_options(), set(), page)
        dialog.show()
        self.addCleanup(dialog.close)
        return page, dialog

    def test_options_carry_name_and_id(self):
        _page, dialog = self._dialog()
        labels = {option.creator_id: option.label for option in dialog.options}
        self.assertEqual(labels[self.saved["same.one"]], "Same Name")
        self.assertEqual(labels[self.saved["same.two"]], "Same Name")
        self.assertNotEqual(self.saved["same.one"], self.saved["same.two"])

    def test_assign_unmatched_same_name_by_id_and_preview_updates(self):
        from app.storage.library_store import library_store

        page, dialog = self._dialog()
        picker = dialog.bulk_creator
        self.assertEqual([dialog._row_state(row) for row in dialog.rows], ["Ready", "Needs creator", "Needs creator"])
        self.assertEqual(dialog.import_button.text(), "Import 1 Video")
        self.assertTrue(picker.isEnabled())
        picker.click()
        popup = picker.popup
        QTest.keyClicks(popup.search, "same name")
        two = self.saved["same.two"]
        self.assertEqual(sorted(popup.visible_ids()), sorted([self.saved["same.one"], two]))
        while popup.highlighted_id() != two:
            QTest.keyClick(popup.search, Qt.Key.Key_Down)
        QTest.keyClick(popup.search, Qt.Key.Key_Return)
        # preview updated at once: both unmatched rows get exactly that creator (by id) and are ticked + Ready
        self.assertFalse(picker.isPopupVisible())
        self.assertEqual([row.creator.creator_id for row in dialog.rows[1:]], [two, two])
        self.assertEqual([row.creator.username for row in dialog.rows[1:]], ["@same.two", "@same.two"])
        self.assertTrue(all(row.include for row in dialog.rows))
        self.assertEqual([dialog._row_state(row) for row in dialog.rows], ["Ready"] * 3)
        self.assertEqual([dialog.creator_combo(p).currentData().creator_id for p in (1, 2)], [two, two])
        self.assertEqual(dialog.rows[0].creator.creator_id, self.saved["braid.queen"])   # matched row untouched
        self.assertEqual(dialog.filter_chips["needs"].text(), "Needs creator (0)")
        self.assertEqual(dialog.import_button.text(), "Import 3 Videos")
        self.assertTrue(dialog.import_button.isEnabled())
        self.assertFalse(picker.isEnabled())                            # nothing left to assign
        self.assertEqual(page.save_import(dialog.ready_rows(), self.path), 3)
        users = sorted(record.creator_username for record in library_store().list_videos())
        self.assertEqual(users, ["@braid.queen", "@same.two", "@same.two"])

    def test_assign_with_handle_search_and_click(self):
        _page, dialog = self._dialog()
        picker = dialog.bulk_creator
        picker.showPopup()
        popup = picker.popup
        popup.search.setText("@braid")
        self.assertEqual(popup.visible_ids(), [self.saved["braid.queen"]])
        rect = popup.list.visualItemRect(popup.list.item(0))
        QTest.mouseClick(popup.list.viewport(), Qt.MouseButton.LeftButton, pos=rect.center())
        self.assertEqual([row.creator.username for row in dialog.rows], ["@braid.queen"] * 3)
        self.assertEqual(dialog.import_button.text(), "Import 3 Videos")

    def test_esc_assigns_nothing(self):
        _page, dialog = self._dialog()
        picker = dialog.bulk_creator
        picker.showPopup()
        QTest.keyClick(picker.popup.search, Qt.Key.Key_Down)
        QTest.keyClick(picker.popup.search, Qt.Key.Key_Escape)
        self.assertFalse(picker.isPopupVisible())
        self.assertEqual([dialog._row_state(row) for row in dialog.rows], ["Ready", "Needs creator", "Needs creator"])
        self.assertEqual(dialog.import_button.text(), "Import 1 Video")


if __name__ == "__main__":
    unittest.main()
