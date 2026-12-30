"""v1.65.7 creator page reel menu (owner mockups mock_ms_creator.png + mock_creator_menu.png, approved 2026-12-30):
three-dots / right-click menu with Download again, Download + swap music, Swap music, Review, Restore, Copy caption,
Copy link, Mark uploaded / not uploaded / not new, Open in Video Manager / on the platform; Music Swap chips on reels."""
import os as _cmp_os
import sys as _cmp_sys
_cmp_sys.path.insert(0, _cmp_os.path.dirname(_cmp_os.path.abspath(__file__)))
import _temp_cleanup  # noqa: E402,F401
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

_TMP = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
_cmp_os.environ["CMP_DATA_DIR"] = _TMP.name
_cmp_os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
_cmp_os.environ["CMP_DEMO_DATA"] = "1"

from app.services import video_marks as vm  # noqa: E402

URL = "https://www.instagram.com/reel/DdPAtAbCdEf/"
KEY = vm.link_key(URL)


class ServiceTests(unittest.TestCase):
    def test_music_marks(self):
        record = SimpleNamespace(id=9, url=URL, download_status="Downloaded", upload_status="Pending",
                                 downloaded_at="2026-12-30T10:00:00", local_path="x.mp4", music_status="New music")
        library = vm.library_index([record])
        self.assertEqual(library[KEY]["id"], 9)
        self.assertEqual(library[KEY]["music"], "New music")
        self.assertEqual(vm.music_mark(library[KEY]), {"st": "ready"})
        self.assertEqual(vm.music_mark(library[KEY], "running", 0.456), {"st": "running", "p": 45})
        self.assertEqual(vm.music_mark(library[KEY], "queued", position=2, has_original=True),
                         {"st": "queued", "q": 2, "o": 1})
        self.assertEqual(vm.music_mark({"music": "Music kept"}), {"st": "done"})
        mark = vm.mark_for(KEY, library, set(), {"st": "ready"})
        self.assertEqual((mark["s"], mark["l"], mark["mu"]), ("dl", 1, {"st": "ready"}))
        self.assertNotIn("mu", vm.mark_for(KEY, library, set()))

    def test_menu_actions_parsed(self):
        items = [{"k": KEY, "act": act} for act in ("ms", "dlms", "msx", "rev", "rest", "play", "link", "notnew", "vm",
                                                    "bogus")]
        acts = [item["act"] for item in vm.action_requests(items)]
        self.assertEqual(acts, ["ms", "dlms", "msx", "rev", "rest", "play", "link", "notnew", "vm"])
        self.assertEqual(vm.download_requests(items), [])          # menu actions are never downloads

    def test_overlay_has_menu(self):
        for text in ("cmp-cmenu", "Download + swap music", "Swap music", "Review new music", "Restore original music",
                     "Copy caption", "Copy link", "Mark as not uploaded", "Mark as not new", "Open in Video Manager",
                     "Right-click any reel for this menu", "addEventListener('contextmenu'", "Making new music",
                     "New music ready", "In queue #"):
            self.assertIn(text, vm.MARKS_JS)


class ControllerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication

        cls.app = QApplication.instance() or QApplication([])

    def controller(self):
        from app.widgets.video_marks import VideoMarksController

        panel = SimpleNamespace(page_ready=lambda: True, isVisible=lambda: True,
                                view=SimpleNamespace(runJavaScript=lambda *a: None))
        controller = VideoMarksController.__new__(VideoMarksController)
        from PySide6.QtCore import QObject

        QObject.__init__(controller)
        controller.panel = panel
        controller.urls = {KEY: URL}
        controller.sent = {KEY: {"s": "dl"}}
        controller.new_keys = {KEY}
        controller.notes = []
        controller.note = controller.notes.append
        return controller

    def test_music_and_menu_actions_emit(self):
        controller = self.controller()
        music, notnew = [], []
        controller.musicActionRequested.connect(lambda *a: music.append(a))
        controller.notNewRequested.connect(notnew.append)
        for act in ("ms", "dlms", "msx", "rev", "rest", "play", "vm"):
            controller.handle_action(KEY, act)
        self.assertEqual([a[2] for a in music], ["ms", "dlms", "msx", "rev", "rest", "play", "vm"])
        self.assertEqual(music[0][:2], (URL, KEY))
        controller.handle_action(KEY, "notnew")
        self.assertEqual(notnew, [KEY])
        self.assertNotIn(KEY, controller.new_keys)
        from PySide6.QtWidgets import QApplication

        controller.handle_action(KEY, "link")
        self.assertEqual(QApplication.clipboard().text(), URL)

    def test_queue_text(self):
        from app.widgets.video_marks import VideoMarksController

        queue = SimpleNamespace(counts=lambda: (1, 2))
        self.assertEqual(VideoMarksController.music_queue_text(queue), "1 running \u00b7 2 in queue")
        self.assertEqual(VideoMarksController.music_queue_text(SimpleNamespace(counts=lambda: (0, 0))), "")


class VideoManagerSideTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication

        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        from app.data.video_data import SAVED_VIDEO_OFFSET
        from app.pages.videos import VideosPage
        from app.services import music_swap as ms

        self.folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.file = Path(self.folder.name) / "clip.mp4"
        self.file.write_bytes(b"old")
        self.page = VideosPage()
        base = self.page.videos[0]
        self.identifier = SAVED_VIDEO_OFFSET + 8
        self.page.videos = [replace(base, identifier=self.identifier, saved_id=8, url=URL, local_path=str(self.file),
                                    download_status="Downloaded")] + self.page.videos[1:]
        self.patch = mock.patch.object(ms, "engine_ready", lambda *a: True)
        self.patch.start()

    def tearDown(self):
        self.patch.stop()
        self.page.deleteLater()
        self.folder.cleanup()

    def test_actions(self):
        with mock.patch.object(self.page, "swap_music", return_value=1) as swap:
            self.assertEqual(self.page.music_from_page(URL, KEY, "ms"), "Music Swap: in the queue")
            swap.assert_called_once_with(self.identifier)
        with mock.patch.object(self.page, "download_urls", return_value=1) as download:
            self.assertIn("Downloading", self.page.music_from_page(URL, KEY, "dlms", "@a", "Instagram"))
            download.assert_called_once()
            self.assertTrue(download.call_args.kwargs.get("force"))
        self.assertIn(KEY, self.page._swap_after_keys)
        with mock.patch.object(self.page, "show_saved_video", return_value=True) as show:
            self.assertEqual(self.page.music_from_page(URL, KEY, "vm"), "")
            show.assert_called_once_with(8, play=False)
        self.assertEqual(self.page.music_from_page(URL, KEY, "rest"), "No original copy to restore")
        other = "https://www.instagram.com/reel/ZZZZZZZZZZZ/"
        self.assertIn("Download the video first", self.page.music_from_page(other, vm.link_key(other), "ms"))


if __name__ == "__main__":
    unittest.main()
