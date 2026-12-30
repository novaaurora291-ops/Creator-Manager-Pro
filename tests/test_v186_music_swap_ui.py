"""v1.65.6 Music Swap in Video Manager (owner mockup mock_ms_card.png, approved 2026-12-30): per-card music button,
right-click menu, one queue (position / cancel), live strip on the card, Music Swap tab + pill, Review / Restore."""
import os as _cmp_os
import sys as _cmp_sys
_cmp_sys.path.insert(0, _cmp_os.path.dirname(_cmp_os.path.abspath(__file__)))
import _temp_cleanup  # noqa: E402,F401
import tempfile
import threading
import time
import unittest
from dataclasses import replace
from pathlib import Path
from unittest import mock

_TMP = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
_cmp_os.environ["CMP_DATA_DIR"] = _TMP.name
_cmp_os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
_cmp_os.environ["CMP_DEMO_DATA"] = "1"

from app.services import music_swap as ms  # noqa: E402


class Store:
    def __init__(self):
        self.writes = []

    def update_video(self, video_id, **changes):
        self.writes.append((video_id, changes.get("music_status")))


def wait(app, condition, seconds=5.0):
    deadline = time.time() + seconds
    while not condition() and time.time() < deadline:
        if app is not None:
            app.processEvents()
        time.sleep(0.02)
    if app is not None:
        app.processEvents()
    return condition()


class QueueTests(unittest.TestCase):
    def test_position_cancel_and_steps(self):
        gate = threading.Event()

        def runner(path, mode, progress, cancel, settings=None):
            progress(0.2, "Separating vocals")
            gate.wait(5)
            if cancel.is_set():
                return {"music": False, "error": "cancelled"}
            progress(0.7, "Generating music")
            return {"music": True, "segments": [[0, 5, "music_only"]], "output": ""}

        store = Store()
        queue = ms.MusicSwapQueue(store=store, runner=runner)
        queue.enqueue(1, "a.mp4", mode="replace")
        queue.enqueue(2, "b.mp4", mode="replace")
        queue.enqueue(3, "c.mp4", mode="replace")
        self.assertTrue(wait(None, lambda: queue.active == 1))
        self.assertEqual(queue.state(1), "running")
        self.assertEqual((queue.position(2), queue.position(3)), (1, 2))
        self.assertEqual(queue.counts(), (1, 2))
        self.assertTrue(queue.cancel(2))              # a waiting job leaves the line
        self.assertEqual(queue.position(3), 1)
        self.assertIn((2, "Cancelled"), store.writes)
        gate.set()
        self.assertTrue(wait(None, lambda: not queue.pending))
        self.assertNotIn(2, [w[0] for w in store.writes if w[1] == "Checking"])
        self.assertIn((3, "Music found"), store.writes)   # no output file in this fake run

    def test_cancel_running(self):
        gate = threading.Event()

        def runner(path, mode, progress, cancel, settings=None):
            cancel.wait(5)
            gate.set()
            return {"music": False, "error": "cancelled"}

        store = Store()
        queue = ms.MusicSwapQueue(store=store, runner=runner)
        queue.enqueue(7, "a.mp4")
        self.assertTrue(wait(None, lambda: queue.active == 7))
        self.assertTrue(queue.cancel(7))
        self.assertTrue(wait(None, lambda: not queue.pending))
        self.assertEqual(store.writes[-1], (7, "Cancelled"))

    def test_step_labels_and_priority(self):
        self.assertEqual(ms.step_of(0.1, "Separating vocals"), (1, "Finding music"))
        self.assertEqual(ms.step_of(0.6, "Generating"), (2, "Generating"))
        self.assertEqual(ms.step_of(0.9, "Rendering"), (3, "Mixing"))
        self.assertEqual(ms.step_of(0.9, ""), (3, "Mixing"))
        self.assertGreaterEqual(ms.engine_threads(), 1)
        self.assertIn("OMP_NUM_THREADS", ms.engine_env(""))

    def test_restore_original(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
            video = Path(folder) / "clip.mp4"
            video.write_bytes(b"old")
            new = Path(folder) / "new.mp4"
            new.write_bytes(b"new")
            ms.apply_output(str(video), str(new), keep_original=True)
            self.assertEqual(video.read_bytes(), b"new")
            self.assertTrue(ms.original_of(str(video)))
            self.assertTrue(ms.restore_original(str(video)))
            self.assertEqual(video.read_bytes(), b"old")


class StripTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication

        cls.app = QApplication.instance() or QApplication([])

    def test_states_and_buttons(self):
        from app.widgets.music_strip import MusicStrip, strip_state

        self.assertEqual(strip_state("running", "Waiting"), "running")
        self.assertEqual(strip_state("", "New music"), "ready")
        self.assertEqual(strip_state("", "Swapping"), "")       # a run that ended with CMP
        strip = MusicStrip()
        strip.resize(220, 62)
        strip.set_state("ready", note="20 s of music")
        self.assertFalse(strip.isHidden())
        hits = []
        strip.reviewClicked.connect(lambda: hits.append("review"))
        strip.playClicked.connect(lambda: hits.append("play"))
        strip.grab()
        self.assertTrue(strip.click("review"))
        self.assertTrue(strip.click("play"))
        self.assertEqual(hits, ["review", "play"])
        strip.set_state("done")
        from PySide6.QtCore import Qt

        self.assertTrue(strip.testAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents))


class PageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication

        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        from app.data.video_data import SAVED_VIDEO_OFFSET
        from app.pages.videos import VideosPage

        self.folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.file = Path(self.folder.name) / "clip.mp4"
        self.file.write_bytes(b"old")
        self.gate = threading.Event()
        self.store = Store()
        output = Path(self.folder.name) / "out.mp4"
        output.write_bytes(b"new")

        def runner(path, mode, progress, cancel, settings=None):
            progress(0.3, "Separating vocals")
            self.gate.wait(5)
            progress(0.9, "Rendering")
            return {"music": True, "segments": [[0, 5, "music_only"]], "output": str(output)}

        self.queue = ms.MusicSwapQueue(store=self.store, runner=runner)
        self.patches = [mock.patch.object(ms, "_QUEUE", self.queue), mock.patch.object(ms, "engine_ready", lambda *a: True)]
        for patch in self.patches:
            patch.start()
        self.page = VideosPage()
        self.page.resize(1400, 900)
        self.page.set_view_mode("grid") if hasattr(self.page, "set_view_mode") else None
        base = self.page.videos[0]
        self.identifier = SAVED_VIDEO_OFFSET + 5
        self.page.videos = [replace(base, identifier=self.identifier, saved_id=5, local_path=str(self.file),
                                    download_status="Downloaded")] + self.page.videos[1:]
        self.page.show()
        self.page.refresh_all()
        self.app.processEvents()

    def tearDown(self):
        self.gate.set()
        wait(self.app, lambda: not self.queue.pending)
        for patch in self.patches:
            patch.stop()
        self.page.close()
        self.page.deleteLater()
        self.app.processEvents()
        self.folder.cleanup()

    def test_card_button_queue_strip_tab_pill_review(self):
        card = self.page.grid.card_for(self.identifier)
        self.assertIsNotNone(card)
        self.page._decorate_music()
        self.assertFalse(card.buttons["music"].isHidden())        # downloaded saved video: music button shown
        self.assertEqual(self.page.swap_music(self.identifier), 1)
        self.assertTrue(wait(self.app, lambda: card.music_strip.state == "running"))
        self.assertTrue(card.buttons["music"].isHidden())
        self.assertFalse(self.page.music_pill.isHidden())
        self.assertIn("1 running", self.page.music_pill.text())
        self.page.refresh_status_counts()
        self.assertIn("Music Swap (1)", self.page.status_buttons["Music Swap"].text())
        self.gate.set()
        self.assertTrue(wait(self.app, lambda: card.music_strip.state == "ready"))
        self.assertEqual(self.file.read_bytes(), b"new")
        self.assertTrue(self.page.music_pill.isHidden())
        from app.widgets import music_review

        with mock.patch.object(music_review.MusicReviewDialog, "choice", return_value=music_review.KEEP):
            self.assertEqual(self.page.review_music(self.identifier), "keep")
        self.assertEqual(card.music_strip.state, "done")
        self.assertTrue(self.page.restore_music(self.identifier))
        self.assertEqual(self.file.read_bytes(), b"old")
        self.assertEqual(card.music_strip.state, "")

    def test_menu_and_not_downloaded(self):
        menu = self.page.table.row_menu(self.identifier, self.page, self.page._video(self.identifier))
        texts = [action.text() for action in menu.actions()]
        for wanted in ("Play", "Open folder", "Swap music", "Review new music", "Restore original music",
                       "Copy caption"):
            self.assertIn(wanted, texts)
        other = self.page.videos[1]
        self.assertEqual(self.page.swap_music(other.identifier), 0)

    def test_cancel_queued_from_strip(self):
        from app.data.video_data import SAVED_VIDEO_OFFSET

        second = Path(self.folder.name) / "two.mp4"
        second.write_bytes(b"x")
        base = self.page.videos[1]
        other = replace(base, identifier=SAVED_VIDEO_OFFSET + 6, saved_id=6, local_path=str(second),
                        download_status="Downloaded")
        self.page.videos = [self.page.videos[0], other] + self.page.videos[2:]
        self.page.refresh_all()
        self.page.table.checked_ids = {self.identifier, other.identifier}
        self.assertEqual(self.page.swap_music_selected(), 2)
        card = self.page.grid.card_for(other.identifier)
        self.assertTrue(wait(self.app, lambda: card.music_strip.state == "queued"))
        self.assertEqual(card.music_strip.position, 1)
        self.assertTrue(self.page.cancel_music(other.identifier))
        self.assertTrue(wait(self.app, lambda: card.music_strip.state == ""))


if __name__ == "__main__":
    unittest.main()
