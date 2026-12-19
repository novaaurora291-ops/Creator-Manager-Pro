"""v1.21.0 Video Manager > Import Excel polish: the downloader export format
(# | Title | URL | Views | Likes | Profile | Platform | Status), header detection variants, count parsing,
editable mapping, Profile + Platform creator match, duplicates and the redesigned preview dialog.

All data is a small sanitized fixture built here (no real export is committed)."""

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
    os.environ["CMP_DATA_DIR"] = tempfile.mkdtemp(prefix="cmp_tests_vdl_")

from app.services import video_import as vi  # noqa: E402

try:
    from PySide6.QtWidgets import QApplication

    QT_ERROR = ""
except ImportError as error:  # pragma: no cover
    QT_ERROR = str(error)

requires_qt = unittest.skipIf(bool(QT_ERROR), f"Qt not available on this machine: {QT_ERROR}")

HEADERS = ["#", "Title", "URL", "Views", "Likes", "Profile", "Platform", "Status"]
TITLE_1 = "does your dog do this too? I need tips fr 😭 #funny #funnydogs #doglife #fypシ #pitbull"
TITLE_4 = "😮\u200d💨Was the dog wrong? 😂🐶 #funnyreels #dog"
URL_1 = "https://www.facebook.com/reel/1000000000000001/?s=fb_shorts_profile&stack_idx=0"
ROWS = [
    [1, TITLE_1, URL_1, "3M", "11.7K", "@demo.dogs", "Facebook", "Pending"],
    [2, "😂 set her up for failure 🐶🥜 #dog #peanutbutter", "https://www.facebook.com/reel/1000000000000002/?s=x",
     "136K", "1.6K", "@demo.dogs", "Facebook", "Pending"],
    [3, "Morning glow up ✨ #hair", "https://www.instagram.com/reel/DEMO3/", "1,234", "56", "@braid.queen", "Instagram",
     "Pending"],
    [4, TITLE_4, "https://www.facebook.com/reel/1000000000000004/?s=fb_shorts_profile&stack_idx=3", "1.2B", "430K",
     "@nobody.saved", "Facebook", "Pending"],
    # same reel as row 1 (other query string): duplicate inside the file
    [5, "repost", "https://m.facebook.com/reel/1000000000000001/?s=copy", "3M", "11.7K", "@demo.dogs", "Facebook",
     "Pending"],
]
OPTIONS = [
    vi.CreatorOption("demo.dogs", "@demo.dogs", "Instagram", 1),   # same handle, other platform
    vi.CreatorOption("demo.dogs", "@demo.dogs", "Facebook", 2),
    vi.CreatorOption("braid.queen", "@braid.queen", "Instagram", 3),
]


def write_xlsx(path: str, headers=HEADERS, rows=ROWS, above=(), sheet_title="Extracted Links") -> str:
    from openpyxl import Workbook

    workbook = Workbook()
    sheet = workbook.active
    sheet.title = sheet_title
    for row in above:
        sheet.append(list(row))
    sheet.append(list(headers))
    for row in rows:
        sheet.append(list(row))
    workbook.save(path)
    return path


def named(sheet, mapping):
    return {key: (sheet.headers[index] if index is not None else None) for key, index in mapping.items()}


class MetricParsingTests(unittest.TestCase):
    def test_counts(self):
        cases = {
            "3M": 3_000_000, "11.7K": 11_700, "1.3M": 1_300_000, "447.5K": 447_500, "2B": 2_000_000_000,
            "1.2b": 1_200_000_000, "136k": 136_000, "1,234": 1_234, "38 200": 38_200, "1,234,567": 1_234_567,
            "1.234.567": 1_234_567, "4,5K": 4_500, "12K views": 12_000, " 900 ": 900, "7K+": 7_000, "0": 0,
            "2 million": 2_000_000,
        }
        for text, expected in cases.items():
            self.assertEqual(vi.parse_metric(text), expected, text)
        for empty in ("", None, "N/A", "—", "-", "abc", "unknown"):
            self.assertIsNone(vi.parse_metric(empty), empty)
        self.assertEqual(vi.parse_metric(3000000.0), 3_000_000)
        self.assertEqual(vi.parse_metric(11700), 11_700)


class HeaderDetectionTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.mkdtemp(prefix="cmp_vdl_")

    def _expect_downloader(self, sheet):
        mapping = vi.detect_mapping(sheet.headers, sheet.rows)
        got = named(sheet, mapping)
        self.assertIn(vi.clean_header(got["title"]).lower(), ("title", "video title"))
        self.assertEqual(vi.clean_header(got["url"]).lower(), "url")
        self.assertEqual(vi.clean_header(got["views"]).lower(), "views")
        self.assertEqual(vi.clean_header(got["likes"]).lower(), "likes")
        self.assertEqual(vi.clean_header(got["creator"]).lower(), "profile")
        self.assertEqual(vi.clean_header(got["platform"]).lower(), "platform")
        self.assertEqual(vi.clean_header(got["status"]).lower(), "status")
        self.assertIsNone(got["upload_status"])
        self.assertNotIn("#", [value for value in got.values() if value])   # row number column ignored
        return mapping

    def test_downloader_headers_row_one(self):
        sheet = vi.read_sheet(write_xlsx(os.path.join(self.folder, "dl.xlsx")))
        self.assertEqual(sheet.headers, HEADERS)
        self.assertEqual(len(sheet.rows), len(ROWS))
        self._expect_downloader(sheet)

    def test_header_below_title_rows_and_odd_case_spacing_order(self):
        headers = ["  STATUS ", "profile", "#", "  Video   Title", "views ", "LIKES", "Url", " Platform"]
        order = [7, 5, 0, 1, 3, 4, 2, 6]
        rows = [[row[i] for i in order] for row in ROWS]
        path = write_xlsx(os.path.join(self.folder, "shifted.xlsx"), headers, rows,
                          above=[["Clipro export"], ["Exported 2026-10-30 02:26"], []])
        sheet = vi.read_sheet(path)
        self.assertIn("Video Title", sheet.headers)   # spaces collapsed, text kept
        self.assertEqual(len(sheet.rows), len(ROWS))
        mapping = self._expect_downloader(sheet)
        row = vi.build_rows(sheet, mapping, OPTIONS)[0]
        self.assertEqual((row.title, row.url, row.views, row.likes), (TITLE_1, URL_1, 3_000_000, 11_700))

    def test_csv_and_unnamed_row_numbers(self):
        import csv

        path = os.path.join(self.folder, "dl.csv")
        with open(path, "w", newline="", encoding="utf-8") as handle:
            csv.writer(handle).writerows([[*HEADERS], *ROWS])
        self._expect_downloader(vi.read_sheet(path))
        # no header row at all: the 1, 2, 3 ... column is not taken as Likes / Views
        headers = [f"Column {i + 1}" for i in range(8)]
        body = [[str(cell) for cell in row] for row in ROWS[:4]]
        mapping = vi.detect_mapping(headers, body)
        self.assertNotIn(0, [index for index in mapping.values() if index is not None])
        self.assertEqual((mapping["url"], mapping["views"], mapping["likes"]), (2, 3, 4))


class DownloaderRowsTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.mkdtemp(prefix="cmp_vdl_")
        self.sheet = vi.read_sheet(write_xlsx(os.path.join(self.folder, "dl.xlsx")))
        self.mapping = vi.detect_mapping(self.sheet.headers, self.sheet.rows)

    def test_values_kept_exactly(self):
        rows = vi.build_rows(self.sheet, self.mapping, OPTIONS)
        first, fourth = rows[0], rows[3]
        self.assertEqual(first.title, TITLE_1)          # emojis + hashtags untouched
        self.assertEqual(fourth.title, TITLE_4)         # zero-width joiner kept
        self.assertEqual(first.url, URL_1)              # full Reel URL incl. query string
        self.assertEqual((first.views, first.likes), (3_000_000, 11_700))
        self.assertEqual((rows[2].views, rows[2].likes), (1_234, 56))
        self.assertEqual((fourth.views, fourth.likes), (1_200_000_000, 430_000))
        self.assertEqual((first.platform, first.download_status, first.upload_status),
                         ("Facebook", "Pending", "Pending"))
        record = vi.to_records([first])[0]
        self.assertEqual((record.title, record.url, record.platform, record.creator_username),
                         (TITLE_1, URL_1, "Facebook", "@demo.dogs"))

    def test_creator_match_profile_plus_platform(self):
        rows = vi.build_rows(self.sheet, self.mapping, OPTIONS)
        self.assertEqual(rows[0].creator, OPTIONS[1])   # @demo.dogs on Facebook, not the Instagram one
        self.assertEqual(rows[2].creator, OPTIONS[2])
        self.assertIsNone(rows[3].creator)              # @nobody.saved: user picks in the dropdown
        self.assertEqual(rows[3].match.state, "missing")
        # handle saved only on another platform -> suggestion, never an automatic match
        only_ig = [OPTIONS[0]]
        match = vi.match_creator("@demo.dogs", URL_1, "Facebook", only_ig)
        self.assertIsNone(match.option)
        self.assertEqual((match.state, match.suggestions), ("unclear", (OPTIONS[0],)))
        self.assertEqual(vi.match_creator("@Demo.Dogs ", "", "", [OPTIONS[2], OPTIONS[1]]).option, OPTIONS[1])

    def test_duplicates_in_file_and_library(self):
        rows = vi.build_rows(self.sheet, self.mapping, OPTIONS)
        self.assertEqual(rows[4].problem, "Duplicate in file")   # m.facebook.com + other query = same reel
        self.assertTrue(rows[4].duplicate)
        self.assertFalse(rows[4].ready)
        again = vi.build_rows(self.sheet, self.mapping, OPTIONS, {vi.url_key(URL_1), vi.url_key(ROWS[2][2])})
        self.assertEqual([row.problem for row in again],
                         ["Already saved", "", "Already saved", "", "Already saved"])
        counts = vi.summary(again)
        self.assertEqual((counts["duplicates"], counts["ready"]), (3, 1))

    def test_manual_mapping(self):
        mapping = dict(self.mapping)
        mapping["views"], mapping["likes"] = self.mapping["likes"], self.mapping["views"]
        row = vi.build_rows(self.sheet, mapping, OPTIONS)[0]
        self.assertEqual((row.views, row.likes), (11_700, 3_000_000))
        mapping = dict(self.mapping, platform=None)        # platform then comes from the URL
        self.assertEqual(vi.build_rows(self.sheet, mapping, OPTIONS)[2].platform, "Instagram")
        mapping = dict(self.mapping, creator=None)         # no Profile column -> every row needs a creator
        self.assertTrue(all(row.creator is None for row in vi.build_rows(self.sheet, mapping, OPTIONS)))


@requires_qt
class DownloaderDialogTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        import app.storage.creator_store as creator_module
        import app.storage.library_store as library_module
        from app.data.sample_data import Creator

        self.data = tempfile.mkdtemp(prefix="cmp_vdl_data_")
        self.env = mock.patch.dict(os.environ, {"CMP_DATA_DIR": self.data})
        self.env.start()
        creator_module._store = None
        library_module._store = None
        self.addCleanup(self._reset)
        store = creator_module.creator_store()
        for name, platform in (("demo.dogs", "Facebook"), ("braid.queen", "Instagram")):
            store.add(Creator(username=name, niche="Comedy", followers="10K", views="0", videos=0,
                              pending=0, avatar=1, platform=platform, source="manual"))
        self.path = write_xlsx(os.path.join(self.data, "clipro_links_demo.xlsx"))

    def _reset(self):
        import app.storage.creator_store as creator_module
        import app.storage.library_store as library_module

        self.env.stop()
        creator_module._store = None
        library_module._store = None

    def _page(self):
        from app.pages.videos import VideosPage

        page = VideosPage()
        page.resize(1400, 900)
        return page

    def _dialog(self, page, existing=None):
        from app.widgets.video_import import VideoImportDialog

        return VideoImportDialog(self.path, page.creator_options(), existing or set(), page)

    def test_dialog_layout_chips_filters_and_mapping(self):
        page = self._page()
        dialog = self._dialog(page)
        self.assertEqual(dialog.file_name_label.text(), "clipro_links_demo.xlsx")
        self.assertEqual(dialog.sheet_combo.currentText(), "Extracted Links")
        self.assertEqual(dialog.mapping_combos["creator"].currentText(), "Profile")
        self.assertEqual(dialog.mapping_combos["platform"].currentText(), "Platform")
        self.assertEqual(dialog.mapping_badges["creator"].text(), "Auto")
        self.assertTrue(dialog.optional_toggle.isChecked())       # Platform found -> optional fields open
        self.assertIn("#", dialog.ignored_label.text())
        self.assertEqual([dialog._row_state(row) for row in dialog.rows],
                         ["Ready", "Ready", "Ready", "Needs creator", "Duplicate"])
        chips = {key: chip.text() for key, chip in dialog.filter_chips.items()}
        self.assertEqual(chips, {"all": "All (5)", "ready": "Ready (3)", "needs": "Needs creator (1)",
                                 "duplicate": "Duplicate (1)"})
        self.assertEqual(dialog.selected_label.text(), "3 of 5 selected")
        self.assertEqual(dialog.import_button.text(), "Import 3 Videos")
        dialog.set_filter("duplicate")
        self.assertEqual([row.index for row in dialog.visible_rows()], [4])
        dialog.set_filter("needs")
        self.assertEqual([row.index for row in dialog.visible_rows()], [3])
        dialog.set_filter("all")
        self.assertEqual(len(dialog.visible_rows()), 5)
        # editable mapping: point Views at the Likes column -> badge Manual, values follow
        likes_index = dialog.sheet.headers.index("Likes")
        dialog.mapping_combos["views"].setCurrentIndex(likes_index + 1)
        self.assertEqual(dialog.mapping_badges["views"].text(), "Manual")
        self.assertIsNone(dialog.mapping["likes"])                 # a column feeds one field only
        self.assertEqual(dialog.rows[0].views, 11_700)
        dialog.reset_mapping()
        self.assertEqual((dialog.rows[0].views, dialog.rows[0].likes), (3_000_000, 11_700))
        # select all toggles every importable row; duplicates stay unticked
        dialog.toggle_all(False)
        self.assertEqual(dialog.selected_label.text(), "0 of 5 selected")
        self.assertFalse(dialog.import_button.isEnabled())
        dialog.toggle_all(True)
        self.assertFalse(dialog.rows[4].include and not dialog.rows[4].problem)
        self.assertFalse(dialog.import_button.isEnabled())         # the creator-less row is now ticked
        dialog.checks[3].setChecked(False)
        self.assertTrue(dialog.import_button.isEnabled())

    def test_assign_unmatched_import_filter_and_reimport(self):
        from app.storage.library_store import library_store

        page = self._page()
        dialog = self._dialog(page)
        index = next(i for i in range(dialog.bulk_creator.count()) if "@braid.queen" in dialog.bulk_creator.itemText(i))
        dialog.bulk_creator.setCurrentIndex(index)               # assigns + ticks the unmatched row
        self.assertEqual(dialog.rows[3].creator.username, "@braid.queen")
        self.assertTrue(dialog.rows[3].include)
        self.assertEqual(dialog.import_button.text(), "Import 4 Videos")
        self.assertFalse(dialog.bulk_creator.isEnabled())
        saved = page.save_import(dialog.ready_rows(), self.path)
        self.assertEqual(saved, 4)
        records = library_store().list_videos()
        self.assertEqual(len(records), 4)
        by_url = {record.url: record for record in records}
        self.assertEqual(by_url[URL_1].title, TITLE_1)
        self.assertEqual((by_url[URL_1].views, by_url[URL_1].likes, by_url[URL_1].platform),
                         (3_000_000, 11_700, "Facebook"))
        # All Videos tab lists them; the creator filter shows only that creator's videos
        self.assertEqual(page.active_tab, "All Videos")
        all_saved = [video for video in page._filtered_videos() if video.saved_id is not None]
        self.assertEqual(len(all_saved), 4)
        page.filter_combos["creator"].setCurrentText("@demo.dogs")
        shown = [video for video in page._filtered_videos() if video.saved_id is not None]
        self.assertEqual(len(shown), 2)
        self.assertTrue(all(video.username == "@demo.dogs" for video in page._filtered_videos()))
        # second import of the same file: every row is a duplicate, nothing new is saved
        existing = {vi.url_key(record.url) for record in records}
        again = self._dialog(page, existing)
        self.assertEqual({again._row_state(row) for row in again.rows}, {"Duplicate"})
        self.assertEqual(again.filter_chips["duplicate"].text(), "Duplicate (5)")
        self.assertFalse(again.import_button.isEnabled())
        # even if duplicate rows reach save_import, the library is not duplicated
        forced = vi.build_rows(again.sheet, again.mapping, again.options)
        for row in forced:
            row.problem, row.include = "", True
            row.creator = row.creator or again.options[0]
        self.assertEqual(page.save_import(forced, self.path), 0)
        self.assertEqual(len(library_store().list_videos()), 4)

    def test_big_file_builds_rows_lazily(self):
        from app.widgets import video_import as widget

        rows = [[i + 1, f"clip {i} 🐶 #dog", f"https://www.facebook.com/reel/{9000 + i}/?s=x", "1.5K", "20",
                 "@someone.new", "Facebook", "Pending"] for i in range(widget.EAGER_ROWS + 90)]
        path = write_xlsx(os.path.join(self.data, "big.xlsx"), rows=rows)
        page = self._page()
        dialog = widget.VideoImportDialog(path, page.creator_options(), set(), page)
        built = sum(check is not None for check in dialog.checks)
        self.assertGreater(built, 0)
        self.assertLess(built, len(rows))
        self.assertEqual(dialog.filter_chips["needs"].text(), f"Needs creator ({len(rows)})")
        index = next(i for i in range(dialog.bulk_creator.count()) if "@demo.dogs" in dialog.bulk_creator.itemText(i))
        dialog.bulk_creator.setCurrentIndex(index)                 # reaches rows that have no widgets yet
        self.assertEqual(dialog.import_button.text(), f"Import {len(rows)} Videos")
        last = len(rows) - 1
        self.assertEqual(dialog.creator_combo(last).currentData().username, "@demo.dogs")   # built on demand
        self.assertTrue(dialog.checkbox(last).isChecked())
        self.assertEqual(dialog.state_cells[last].text(), "Ready")
        dialog.checkbox(last).setChecked(False)
        self.assertEqual(dialog.selected_label.text(), f"{len(rows) - 1} of {len(rows)} selected")

    def test_pagination_numbers_stay_short(self):
        from app.pages.videos import VideosPage

        self.assertEqual(VideosPage.page_numbers(1, 5), [1, 2, 3, 4, 5])
        self.assertEqual(VideosPage.page_numbers(1, 69), [1, 2, 3, 4, None, 69])
        self.assertEqual(VideosPage.page_numbers(30, 69), [1, None, 29, 30, 31, None, 69])
        self.assertEqual(VideosPage.page_numbers(69, 69), [1, None, 66, 67, 68, 69])

    def test_change_file_reloads(self):
        page = self._page()
        dialog = self._dialog(page)
        other = write_xlsx(os.path.join(self.data, "second.xlsx"), rows=ROWS[2:3], sheet_title="Sheet A")
        dialog.change_file(other)
        self.assertEqual(dialog.file_name_label.text(), "second.xlsx")
        self.assertEqual(len(dialog.rows), 1)
        self.assertEqual(dialog.filter_chips["all"].text(), "All (1)")
        with mock.patch("app.widgets.video_import.QFileDialog.getOpenFileName", return_value=("", "")) as chooser:
            dialog.change_file()
        chooser.assert_called_once()
        self.assertEqual(dialog.file_name_label.text(), "second.xlsx")


if __name__ == "__main__":
    unittest.main()
