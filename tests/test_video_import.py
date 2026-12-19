"""v1.19.0 Video Manager > Import Excel: column auto-detect, 3M / 11.7K parsing, creator matching, preview dialog,
saving into library_store and the per-creator filter. v1.21.0: downloader-format tests live in
tests/test_video_import_downloader.py."""

import os as _cmp_os  # v1.56.1: cmp_* temp folders of this module are removed when the tests end
import sys as _cmp_sys
_cmp_sys.path.insert(0, _cmp_os.path.dirname(_cmp_os.path.abspath(__file__)))
import _temp_cleanup  # noqa: E402,F401
import os

os.environ.setdefault("CMP_DEMO_DATA", "1")  # v1.46.2: these tests use the built-in sample data

import csv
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
    os.environ["CMP_DATA_DIR"] = tempfile.mkdtemp(prefix="cmp_tests_vimport_")

from app.services import video_import as vi  # noqa: E402

try:
    from PySide6.QtWidgets import QApplication

    QT_ERROR = ""
except ImportError as error:  # pragma: no cover
    QT_ERROR = str(error)

requires_qt = unittest.skipIf(bool(QT_ERROR), f"Qt not available on this machine: {QT_ERROR}")

OPTIONS = [
    vi.CreatorOption("braid.queen", "@braid.queen", "Instagram", 1),
    vi.CreatorOption("fade.master", "@fade.master", "TikTok", 2),
]


def write_csv(folder: str, name: str, rows) -> str:
    path = os.path.join(folder, name)
    with open(path, "w", newline="", encoding="utf-8") as handle:
        csv.writer(handle).writerows(rows)
    return path


def labels(sheet, mapping):
    return {key: (sheet.headers[index] if index is not None else None) for key, index in mapping.items()}


class CountParsingTests(unittest.TestCase):
    def test_suffixes_and_separators(self):
        from app.services.import_links import parse_count

        self.assertEqual(parse_count("3M"), 3_000_000)
        self.assertEqual(parse_count("11.7K"), 11_700)
        self.assertEqual(parse_count("1.2m"), 1_200_000)
        self.assertEqual(parse_count("38,200"), 38_200)
        self.assertEqual(parse_count("2B"), 2_000_000_000)
        self.assertEqual(vi.format_count(11_700), "11.7K")
        self.assertEqual(vi.format_count(3_000_000), "3M")

    def test_status_words(self):
        self.assertEqual(vi.parse_status("Uploaded"), ("Downloaded", "Uploaded"))
        self.assertEqual(vi.parse_status("done"), ("Downloaded", "Pending"))
        self.assertEqual(vi.parse_status("error"), ("Failed", "Pending"))
        self.assertEqual(vi.parse_status("Downloaded", "Scheduled"), ("Downloaded", "Scheduled"))
        self.assertEqual(vi.parse_status(""), ("Pending", "Pending"))


class DetectionTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.mkdtemp(prefix="cmp_vi_")

    def test_odd_names_and_order(self):
        path = write_csv(self.folder, "odd.csv", [
            ["Plays", "Link", "Clip name", "Hearts", "State", "Who"],
            ["3M", "https://www.instagram.com/reel/AAA1/", "Silk press glow up", "11.7K", "Uploaded", "@braid.queen"],
            ["540K", "instagram.com/reel/AAA2", "Box braids tutorial", "38,200", "done", "braid.queeen"],
            ["1.2m", "https://www.tiktok.com/@fade.master/video/1", "Fade in real time", "87.4k", "pending", ""],
        ])
        sheet = vi.read_sheet(path)
        mapping = labels(sheet, vi.detect_mapping(sheet.headers, sheet.rows))
        self.assertEqual(mapping["title"], "Clip name")
        self.assertEqual(mapping["url"], "Link")
        self.assertEqual(mapping["views"], "Plays")
        self.assertEqual(mapping["likes"], "Hearts")
        self.assertEqual(mapping["status"], "State")
        self.assertEqual(mapping["creator"], "Who")

    def test_no_header_row_uses_values(self):
        path = write_csv(self.folder, "plain.csv", [
            ["Morning vibe check", "https://www.instagram.com/reel/X1/", "8.7K", "125K", "Downloaded"],
            ["New gadget review", "https://youtu.be/abc", "45K", "1.2M", "Pending"],
        ])
        sheet = vi.read_sheet(path)
        mapping = vi.detect_mapping(sheet.headers, sheet.rows)
        self.assertEqual(mapping["title"], 0)
        self.assertEqual(mapping["url"], 1)
        self.assertEqual(mapping["views"], 3)   # bigger numbers = views
        self.assertEqual(mapping["likes"], 2)
        self.assertEqual(mapping["status"], 4)

    def test_cmp_template_headers_and_xlsx_numbers(self):
        from openpyxl import Workbook

        path = os.path.join(self.folder, "videos.xlsx")
        workbook = Workbook()
        workbook.active.title = "Creators"
        sheet = workbook.create_sheet("Videos")
        sheet.append(["Video ID", "Video Title", "Creator Handle", "Platform", "Source URL (Video Link)", "Views",
                      "Likes", "Download Status", "Upload Status"])
        sheet.append([1, "T1", "@braid.queen", "Instagram", "https://instagram.com/reel/q", 3000000.0, 11700,
                      "Downloaded", "Scheduled"])
        workbook.save(path)
        data = vi.read_sheet(path)
        self.assertEqual(data.sheet_name, "Videos")
        mapping = vi.detect_mapping(data.headers, data.rows)
        named = labels(data, mapping)
        self.assertEqual(named["title"], "Video Title")
        self.assertEqual(named["creator"], "Creator Handle")
        self.assertEqual(named["upload_status"], "Upload Status")
        row = vi.build_rows(data, mapping, OPTIONS)[0]
        self.assertEqual((row.views, row.likes), (3_000_000, 11_700))
        self.assertEqual((row.download_status, row.upload_status), ("Downloaded", "Scheduled"))
        self.assertEqual(row.match.state, "matched")


class CreatorMatchTests(unittest.TestCase):
    def test_states(self):
        self.assertEqual(vi.match_creator("@Braid.Queen", "", "Instagram", OPTIONS).state, "matched")
        self.assertEqual(vi.match_creator("https://www.instagram.com/braid.queen/", "", "", OPTIONS).option, OPTIONS[0])
        fuzzy = vi.match_creator("braid.queeen", "", "", OPTIONS)
        self.assertEqual(fuzzy.state, "unclear")
        self.assertIsNone(fuzzy.option)
        self.assertEqual(fuzzy.suggestions[0], OPTIONS[0])
        self.assertEqual(vi.match_creator("", "", "", OPTIONS).state, "missing")
        from_url = vi.match_creator("", "https://www.tiktok.com/@fade.master/video/9", "TikTok", OPTIONS)
        self.assertEqual(from_url.option, OPTIONS[1])

    def test_duplicates_and_missing(self):
        sheet = vi.Sheet("x.csv", "x", ["Title", "URL"], [
            ["A", "https://www.instagram.com/reel/Z1/"],
            ["B", "instagram.com/reel/Z1"],
            ["C", "https://www.instagram.com/reel/OLD/"],
            ["", "https://www.instagram.com/reel/Z3/"],
        ])
        rows = vi.build_rows(sheet, vi.detect_mapping(sheet.headers, sheet.rows), OPTIONS,
                             {vi.url_key("https://instagram.com/reel/OLD")})
        self.assertEqual([row.problem for row in rows], ["", "Duplicate in file", "Already saved", "Missing title"])
        self.assertTrue(rows[0].needs_creator)
        self.assertFalse(rows[1].needs_creator)


@requires_qt
class ImportDialogAndPageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        import app.storage.creator_store as creator_module
        import app.storage.library_store as library_module
        from app.data.sample_data import Creator

        self.data = tempfile.mkdtemp(prefix="cmp_vi_data_")
        self.env = mock.patch.dict(os.environ, {"CMP_DATA_DIR": self.data})
        self.env.start()
        creator_module._store = None
        library_module._store = None
        self.addCleanup(self._reset)
        store = creator_module.creator_store()
        for name, platform in (("braid.queen", "Instagram"), ("fade.master", "TikTok")):
            store.add(Creator(username=name, niche="Styling & Care", followers="10K", views="0", videos=0,
                              pending=0, avatar=1, platform=platform, source="manual"))
        self.path = write_csv(self.data, "mine.csv", [
            ["Plays", "Link", "Clip name", "Hearts", "State", "Who"],
            ["3M", "https://www.instagram.com/reel/AAA1/", "Silk press glow up", "11.7K", "Uploaded", "@braid.queen"],
            ["540K", "https://www.instagram.com/reel/AAA2/", "Box braids tutorial", "38,200", "done", "braid.queeen"],
            ["1.2M", "https://www.tiktok.com/@fade.master/video/1", "Fade in real time", "87.4K", "pending", ""],
            ["900", "https://www.instagram.com/reel/AAA4/", "Unknown person clip", "5", "failed", "nobody.here"],
        ])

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

    def test_dialog_requires_creator_choice(self):
        from app.widgets.video_import import VideoImportDialog

        page = self._page()
        dialog = VideoImportDialog(self.path, page.creator_options(), set(), page)
        states = [dialog._row_state(row) for row in dialog.rows]
        self.assertEqual(states, ["Ready", "Needs creator", "Ready", "Needs creator"])
        # v1.21.0: rows without a creator start unticked, so the matched ones can be imported right away
        self.assertEqual([row.include for row in dialog.rows], [True, False, True, False])
        self.assertTrue(dialog.import_button.isEnabled())
        self.assertEqual(dialog.import_button.text(), "Import 2 Videos")
        self.assertEqual(dialog.selected_label.text(), "2 of 4 selected")
        self.assertIn("2 need a creator", dialog.summary_label.text())
        # row 2: pick the suggested creator -> ticked + Ready; row 4: tick without a creator blocks the import
        combo = dialog.creator_combos[1]
        self.assertIn("suggested", combo.itemText(1))
        combo.setCurrentIndex(1)
        self.assertTrue(dialog.rows[1].include)
        self.assertEqual(dialog.import_button.text(), "Import 3 Videos")
        dialog.checks[3].setChecked(True)
        self.assertFalse(dialog.import_button.isEnabled())
        dialog.checks[3].setChecked(False)
        self.assertTrue(dialog.import_button.isEnabled())
        # editable mapping: unmapping Title blocks the import, Reset restores the detection
        dialog.mapping_combos["title"].setCurrentIndex(0)
        self.assertFalse(dialog.import_button.isEnabled())
        self.assertEqual(dialog.mapping_badges["title"].text(), "Required")
        dialog.reset_mapping()
        self.assertEqual(dialog.mapping_badges["title"].text(), "Auto")
        self.assertTrue(dialog.import_button.isEnabled())  # picks and ticks survive the re-mapping
        self.assertEqual(dialog.import_button.text(), "Import 3 Videos")

    def test_bulk_creator_and_save_and_filter(self):
        from app.storage.library_store import library_store
        from app.widgets.video_import import VideoImportDialog

        page = self._page()
        demo_count = len(page.videos)
        dialog = VideoImportDialog(self.path, page.creator_options(), set(), page)
        index = next(i for i in range(dialog.bulk_creator.count()) if "@fade.master" in dialog.bulk_creator.itemText(i))
        dialog.bulk_creator.setCurrentIndex(index)
        dialog.apply_bulk_creator()
        self.assertTrue(dialog.import_button.isEnabled())
        saved = page.save_import(dialog.ready_rows(), self.path)
        self.assertEqual(saved, 4)
        records = library_store().list_videos()
        self.assertEqual(len(records), 4)
        first = records[0]
        self.assertEqual((first.creator_username, first.views, first.likes), ("@braid.queen", 3_000_000, 11_700))
        self.assertEqual((first.download_status, first.upload_status), ("Downloaded", "Uploaded"))
        self.assertEqual(len(page.videos), demo_count + 4)
        # creator filter: one creator's own videos only
        page.filter_combos["creator"].setCurrentText("@fade.master")
        shown = page._filtered_videos()
        self.assertEqual({video.username for video in shown}, {"@fade.master"})
        self.assertEqual(sum(video.saved_id is not None for video in shown), 3)  # (+ the demo rows of that handle)
        page.filter_combos["creator"].setCurrentText("@braid.queen")
        imported = [video.caption for video in page._filtered_videos() if video.saved_id is not None]
        self.assertEqual(imported, ["Silk press glow up"])
        self.assertTrue(all(video.username == "@braid.queen" for video in page._filtered_videos()))
        # restart: a new page reads the same saved videos; duplicates are flagged on a second import
        page2 = self._page()
        self.assertEqual(sum(video.saved_id is not None for video in page2.videos), 4)
        existing = {vi.url_key(record.url) for record in records}
        again = VideoImportDialog(self.path, page2.creator_options(), existing, page2)
        self.assertEqual({row.problem for row in again.rows}, {"Already saved"})
        self.assertEqual({again._row_state(row) for row in again.rows}, {"Duplicate"})
        self.assertFalse(again.import_button.isEnabled())

    def test_saved_video_actions_persist(self):
        from app.storage.library_store import VideoRecord, library_store

        record = library_store().add_video(VideoRecord(creator_username="@braid.queen", platform="Instagram",
                                                       title="Saved one", url="https://instagram.com/reel/S1",
                                                       views=1200, likes=30))
        page = self._page()
        video = next(video for video in page.videos if video.saved_id == record.id)
        self.assertEqual(video.views, "1.2K")
        page.mark_uploaded(video.identifier)
        self.assertEqual(library_store().get_video(record.id).upload_status, "Uploaded")
        with mock.patch("app.pages.videos.QMessageBox.question", return_value=mock.ANY) as question:
            from PySide6.QtWidgets import QMessageBox

            question.return_value = QMessageBox.StandardButton.Yes
            page.delete_video(video.identifier)
        self.assertIsNone(library_store().get_video(record.id))

    def test_import_button_opens_file_dialog(self):
        page = self._page()
        with mock.patch("app.pages.videos.QFileDialog.getOpenFileName", return_value=("", "")) as chooser:
            page.import_button.click()
        chooser.assert_called_once()


if __name__ == "__main__":
    unittest.main()
