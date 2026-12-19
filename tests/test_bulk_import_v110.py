"""v1.10.0 Add Creator > Auto Import layout (owner mockup): URL Queue (text box + Add to Queue + queued URL list),
Import Results, Import Settings (Saving mode) and Gemini Analysis (Gemini AI analysis / Headless mode) cards, footer.

No network and no real Gemini: fetch / analysis / save are fakes from tests/test_bulk_import.py. Data goes to a
CMP_DATA_DIR temp folder; QMessageBox / QFileDialog / clipboard are mocked.
"""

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
import threading
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
TESTS = Path(__file__).resolve().parent
if str(TESTS) not in sys.path:
    sys.path.insert(0, str(TESTS))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
if not os.environ.get("CMP_DATA_DIR"):
    os.environ["CMP_DATA_DIR"] = tempfile.mkdtemp(prefix="cmp_tests_bulk110_")

from test_bulk_import import LINKS, QT_ERROR, FakeWorld, _app, _wait  # noqa: E402

requires_qt = unittest.skipIf(bool(QT_ERROR), f"Qt not available on this machine: {QT_ERROR}")


class HeadlessWorld(FakeWorld):
    """Analyze callable that accepts the `headless` keyword, like the real default service."""

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.headless_calls: list[bool] = []

    def analyze(self, bio, captions, username, hints, headless=True):
        self.headless_calls.append(headless)
        return super().analyze(bio, captions, username, hints)


@requires_qt
class AutoImportV110Tests(unittest.TestCase):
    def setUp(self):
        _app()
        from app.storage.import_queue_store import ImportQueueStore

        self.db = Path(tempfile.mkdtemp(prefix="cmp_bulk110_")) / "creators.db"
        self.store = ImportQueueStore(self.db)
        patcher = mock.patch("app.widgets.bulk_import.QMessageBox")
        self.message_box = patcher.start()
        self.addCleanup(patcher.stop)
        self.panels = []

    def tearDown(self):
        for panel in self.panels:
            if panel.queue.state in ("running", "paused"):
                panel.queue.stop()
            panel.queue.pool.waitForDone(3000)
            panel.deleteLater()
        _app().processEvents()

    def _panel(self, world=None, store=None, settings=None):
        from app.services.import_queue import ImportQueue
        from app.widgets.bulk_import import BulkImportPanel

        world = world or FakeWorld()
        store = store or self.store
        if settings is not None:
            store.save_settings(settings)
        queue = ImportQueue(store, world.services())
        queue.restore()
        panel = BulkImportPanel(queue)
        self.panels.append(panel)
        return panel, queue, world

    # ------------------------------------------------------------ URL Queue
    def test_add_to_queue_valid_invalid_and_duplicates(self):
        from app.storage import import_queue_store as qs

        panel, queue, _world = self._panel()
        panel.links_edit.setPlainText(LINKS)
        self.assertTrue(panel.add_button.isEnabled())
        self.assertEqual(panel.add_to_queue(), 5)
        self.assertEqual(len(queue.rows), 6)  # 5 queued + 1 repeated in the list; the invalid line is not queued
        self.assertEqual([row.status for row in queue.rows].count(qs.DUPLICATE), 1)
        self.assertNotIn(qs.INVALID, [row.status for row in queue.rows])
        self.assertEqual(panel.links_edit.toPlainText(), "garbage_line")  # invalid line kept ...
        self.assertEqual(panel.invalid_line_count(), 1)  # ... highlighted inline ...
        self.assertIn("not added", panel.validation_label.text())  # ... with a note
        self.assertTrue(panel.validation_bar.isVisibleTo(panel))
        self.assertFalse(panel.add_button.isEnabled())  # nothing valid left to add
        self.assertEqual(panel.url_table.rowCount(), 6)
        self.assertEqual(panel.url_table.horizontalHeaderItem(1).text(), "URL (6)")
        self.assertEqual(panel.queue_table.rowCount(), 6)
        # the same link again -> duplicate row, removed from the text box
        panel.links_edit.setPlainText("https://www.instagram.com/one.a/")
        self.assertEqual(panel.add_to_queue(), 0)
        self.assertEqual(queue.rows[-1].status, qs.DUPLICATE)
        self.assertEqual(panel.links_edit.toPlainText(), "")
        self.assertEqual(panel.invalid_line_count(), 0)
        self.assertFalse(panel.validation_bar.isVisibleTo(panel))
        self.assertEqual(queue.state, "idle")  # Add to Queue never starts the import

    def test_paste_list_fills_text_box_from_clipboard(self):
        panel, queue, _world = self._panel()
        clipboard = mock.MagicMock()
        clipboard.text.return_value = "https://www.tiktok.com/@three_c\nhttps://www.youtube.com/@fourd\n"
        with mock.patch("app.widgets.bulk_import.QGuiApplication") as gui:
            gui.clipboard.return_value = clipboard
            panel.paste_list()
            panel.paste_list()
        self.assertEqual(panel.links_edit.toPlainText().splitlines(),
                         ["https://www.tiktok.com/@three_c", "https://www.youtube.com/@fourd"] * 2)
        self.assertIn("2 valid links", panel.validation_label.text())
        self.assertEqual(queue.rows, [])

    def test_import_file_csv_txt_xlsx_into_text_box(self):
        from openpyxl import Workbook

        folder = Path(tempfile.mkdtemp(prefix="cmp_bulk110_files_"))
        txt = folder / "links.txt"
        txt.write_text("https://www.instagram.com/one.a/\n", encoding="utf-8")
        csv_path = folder / "links.csv"
        with open(csv_path, "w", newline="", encoding="utf-8") as handle:
            csv.writer(handle).writerows([["name", "link"], ["Two", "https://www.instagram.com/two.b/"]])
        xlsx = folder / "links.xlsx"
        book = Workbook()
        book.active["C3"] = "https://www.facebook.com/fivee"
        book.save(xlsx)
        panel, queue, _world = self._panel()
        for path in (txt, csv_path, xlsx):
            with mock.patch("app.widgets.bulk_import.QFileDialog.getOpenFileName", return_value=(str(path), "")):
                panel.import_file()
        text = panel.links_edit.toPlainText()
        for expected in ("instagram.com/one.a", "instagram.com/two.b", "facebook.com/fivee"):
            self.assertIn(expected, text)
        self.assertEqual(queue.rows, [])  # Import File only fills the text box
        self.assertEqual(panel.add_to_queue(), 3)
        self.assertEqual(panel.url_table.rowCount(), 3)

    def test_clear_clears_only_the_text_box(self):
        panel, queue, _world = self._panel()
        panel.links_edit.setPlainText(LINKS)
        panel.add_to_queue()
        rows_before = [row.id for row in queue.rows]
        panel.links_edit.setPlainText("https://www.instagram.com/new.one/")
        panel.clear_links()
        self.assertEqual(panel.links_edit.toPlainText(), "")
        self.assertEqual([row.id for row in queue.rows], rows_before)
        self.assertEqual(panel.url_table.rowCount(), len(rows_before))
        self.assertEqual(len(self.store.load()), len(rows_before))

    def test_url_rows_have_no_menu_buttons_and_platform_icons(self):
        from PySide6.QtWidgets import QToolButton

        panel, _queue, _world = self._panel()
        panel.links_edit.setPlainText(LINKS)
        panel.add_to_queue()
        self.assertEqual(panel.url_card.findChildren(QToolButton, "RowMenuButton"), [])
        for index in range(panel.url_table.rowCount()):
            for column in range(panel.url_table.columnCount()):
                self.assertIsNone(panel.url_table.cellWidget(index, column))
            self.assertFalse(panel.url_table.item(index, 1).icon().isNull())
        self.assertEqual(len(panel.queue_card.findChildren(QToolButton, "RowMenuButton")), panel.queue_table.rowCount())

    def test_both_panels_follow_the_queue(self):
        panel, queue, _world = self._panel()
        panel.links_edit.setPlainText(LINKS)
        panel.add_to_queue()
        self.assertEqual(panel.url_list_texts(), [row.url for row in queue.rows])
        queue.remove_row(queue.rows[0].id)
        self.assertEqual(panel.url_table.rowCount(), 5)
        self.assertEqual(panel.queue_table.rowCount(), 5)
        panel.start_import()
        self.assertTrue(_wait(lambda: queue.state == "finished"))
        _app().processEvents()
        self.assertIn("Added", panel.url_table.item(0, 1).toolTip())
        self.assertEqual(panel.counter_pills["total"].value.text(), "5")
        self.assertIn("of 5 completed", panel.progress_label.text())

    # ------------------------------------------------------------ settings
    def test_saving_mode_gemini_and_headless_persist_across_restart(self):
        from app.services.import_queue import ImportQueue
        from app.widgets.bulk_import import BulkImportPanel

        panel, queue, world = self._panel()
        self.assertEqual(panel.saving_mode_key(), "auto")
        self.assertTrue(panel.gemini_switch.isChecked())
        self.assertTrue(panel.headless_switch.isChecked())
        panel.saving_mode.setCurrentIndex(0)  # Review before saving
        panel.headless_switch.setChecked(False)
        panel.min_spin.setValue(5000)
        self.assertTrue(queue.settings.review_before_saving)
        self.assertFalse(queue.settings.gemini_headless)
        panel.gemini_switch.setChecked(False)
        self.assertFalse(panel.headless_switch.isEnabled())  # headless only matters with Gemini on
        # restart (also after a finished queue, which restore() clears)
        restarted = ImportQueue(self.store, world.services())
        restarted.restore()
        again = BulkImportPanel(restarted)
        self.panels.append(again)
        self.assertEqual(again.saving_mode_key(), "review")
        self.assertFalse(again.gemini_switch.isChecked())
        self.assertFalse(again.headless_switch.isChecked())
        self.assertEqual(again.min_spin.value(), 5000)
        again.gemini_switch.setChecked(True)
        again.saving_mode.setCurrentIndex(1)
        self.assertFalse(restarted.settings.review_before_saving)
        self.assertTrue(restarted.settings.auto_save)

    def test_hidden_options_keep_saved_values_and_still_apply(self):
        from app.storage.import_queue_store import ImportSettings

        saved = ImportSettings(download_photos=False, detect_audio=False, skip_duplicates=True, detect_niche=False,
                               detect_country=False)
        world = HeadlessWorld()
        panel, queue, world = self._panel(world, settings=saved)
        panel.headless_switch.setChecked(False)  # a visible-control change must not reset the hidden ones
        panel.workers_spin.setValue(2)
        for key in ("download_photos", "detect_audio", "detect_niche", "detect_country"):
            self.assertFalse(getattr(queue.settings, key), key)
        self.assertEqual(self.store.load_settings().download_photos, False)
        panel.links_edit.setPlainText("https://www.instagram.com/one.a/\nhttps://www.tiktok.com/@three_c")
        panel.start_import()
        self.assertTrue(_wait(lambda: queue.state == "finished"))
        self.assertEqual(queue.counts()["added"], 2)
        for row in queue.rows:
            self.assertEqual(row.niche, "")  # detect niche off -> no niche even though Gemini answered one
        self.assertEqual(world.analyses, 0)  # nothing to detect -> Gemini not called
        self.assertEqual(list(world.photo_dir.glob("*.jpg")), [])  # download photos off

    def test_headless_preference_reaches_gemini(self):
        world = HeadlessWorld()
        panel, queue, world = self._panel(world)
        panel.headless_switch.setChecked(False)
        panel.links_edit.setPlainText("https://www.instagram.com/one.a/")
        panel.start_import()
        self.assertTrue(_wait(lambda: queue.state == "finished"))
        self.assertEqual(world.headless_calls, [False])
        panel.headless_switch.setChecked(True)
        panel.links_edit.setPlainText("https://www.instagram.com/two.b/")
        panel.start_import()
        self.assertTrue(_wait(lambda: queue.state == "finished" and len(world.headless_calls) == 2))
        self.assertEqual(world.headless_calls, [False, True])

    def test_analyze_creator_forwards_headless_to_gemini_web(self):
        from app import gemini_config
        from app.services import creator_analysis, gemini_web

        answer = '{"main_niche": "", "sub_niches": [], "audio_types": [], "language": "English", "country": ""}'
        with mock.patch.object(gemini_web, "ask", return_value=answer) as ask:
            creator_analysis.analyze_creator("bio text", [], "user", mode=gemini_config.MODE_WEB, headless=False)
            self.assertFalse(ask.call_args.kwargs["headless"])
            creator_analysis.analyze_creator("bio text", [], "user", mode=gemini_config.MODE_WEB)
            self.assertTrue(ask.call_args.kwargs["headless"])

    # ------------------------------------------------------------ footer actions
    def test_save_all_in_review_mode(self):
        from app.storage.import_queue_store import ImportSettings

        panel, queue, world = self._panel(settings=ImportSettings(review_before_saving=True))
        self.assertEqual(panel.saving_mode_key(), "review")
        self.assertFalse(panel.save_all_button.isEnabled())
        panel.links_edit.setPlainText(LINKS)
        panel.start_import()
        self.assertTrue(_wait(lambda: queue.state == "finished"))
        _app().processEvents()
        self.assertEqual(panel.save_all_button.text().strip(), "Save All (5)")
        self.assertEqual(panel.counter_pills["ready"].value.text(), "5")
        self.assertTrue(panel.save_all_button.isEnabled())
        self.assertEqual(world.saved, {})
        panel.save_all_ready()
        self.assertEqual(len(world.saved), 5)
        self.assertEqual(queue.counts()["ready"], 0)
        self.assertEqual(queue.counts()["added"], 5)
        self.assertFalse(panel.save_all_button.isEnabled())

    def test_start_pause_resume_stop_and_retry(self):
        from app.storage import import_queue_store as qs
        from app.storage.import_queue_store import ImportSettings

        gate = threading.Event()
        world = FakeWorld(fail={"fourd"}, gate=gate)
        panel, queue, world = self._panel(world, settings=ImportSettings(workers=1))
        self.assertFalse(panel.start_button.isEnabled())
        panel.links_edit.setPlainText(LINKS)
        panel.add_to_queue()
        self.assertTrue(panel.start_button.isEnabled())
        panel.start_import()
        self.assertEqual(panel.start_button.text().strip(), "Running…")
        self.assertFalse(panel.start_button.isEnabled())
        self.assertEqual(panel.saved_label.text(), "Importing in the background • Progress saved")
        self.assertTrue(_wait(lambda: queue.counts()["processing"] == 1))
        panel.toggle_pause()  # Pause
        self.assertEqual(queue.state, "paused")
        self.assertEqual(panel.pause_button.text().strip(), "Resume")
        self.assertEqual(panel.start_button.text().strip(), "Start Import")
        gate.set()
        self.assertTrue(_wait(lambda: queue.counts()["processing"] == 0))
        queued = queue.counts()["queued"]
        self.assertGreater(queued, 0)
        gate.clear()
        panel.toggle_pause()  # Resume
        self.assertEqual(queue.state, "running")
        self.assertEqual(panel.pause_button.text().strip(), "Pause")
        self.assertTrue(_wait(lambda: queue.counts()["processing"] == 1))
        panel.stop_import()
        self.assertIn(queue.state, ("stopping", "stopped"))
        self.assertGreater(sum(row.status == qs.CANCELLED for row in queue.rows), 0)
        gate.set()
        self.assertTrue(_wait(lambda: queue.state == "stopped"))
        _app().processEvents()
        self.assertEqual(panel.pause_button.text().strip(), "Resume")
        panel.start_import()  # Start Import re-queues the stopped rows
        self.assertTrue(_wait(lambda: queue.state == "finished"))
        self.assertEqual(queue.counts()["failed"], 1)
        _app().processEvents()
        self.assertEqual(panel.saved_label.text(), "YouTube profile not found")
        self.assertTrue(panel.retry_button.isEnabled())
        world.fail.clear()
        panel.retry_failed()
        self.assertTrue(_wait(lambda: queue.state == "finished"))
        _app().processEvents()
        self.assertEqual(queue.counts()["failed"], 0)
        self.assertEqual(queue.counts()["added"], 5)
        self.assertFalse(panel.retry_button.isEnabled())
        self.assertEqual(panel.saved_label.text(), "Progress saved • Resume any time")


@requires_qt
class DialogV110Tests(unittest.TestCase):
    def test_layout_widths_and_manual_add_still_works(self):
        _app()
        from app.pages.creator_dialog import CreatorDialog
        from app.services.import_queue import ImportQueue
        from app.storage.import_queue_store import ImportQueueStore

        world = FakeWorld()
        queue = ImportQueue(ImportQueueStore(Path(tempfile.mkdtemp(prefix="cmp_bulk110_dlg_")) / "creators.db"),
                            world.services())
        saved = []
        with mock.patch("app.pages.creator_dialog.QMessageBox"), mock.patch("app.widgets.bulk_import.QMessageBox"):
            dialog = CreatorDialog(duplicate_check=lambda platform, name: None, queue=queue)
            try:
                for width, mode in ((1280, "side"), (1000, "stacked"), (1680, "side")):
                    dialog.resize(width, 880)
                    dialog._reflow(width)
                    self.assertEqual(dialog.bulk._layout_mode, mode)
                self.assertEqual(dialog.bulk.queue_card.title_label.text(), "Import Results")
                self.assertEqual(dialog.bulk.url_card.title_label.text(), "URL Queue")
                self.assertEqual([dialog.bulk.saving_mode.itemText(i) for i in range(dialog.bulk.saving_mode.count())],
                                 ["Review before saving", "Auto-save verified creators"])
                dialog.set_mode("manual")
                self.assertTrue(dialog.username_input.isVisibleTo(dialog))
                self.assertIs(dialog.footers.currentWidget(), dialog.manual_footer)
                dialog.set_mode("auto")
                self.assertIs(dialog.footers.currentWidget(), dialog.bulk.footer)
            finally:
                dialog.deleteLater()
        self.assertEqual(saved, [])


if __name__ == "__main__":
    unittest.main()
