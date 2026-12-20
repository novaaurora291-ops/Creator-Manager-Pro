"""v1.59.2 mark Uploaded WITHOUT a download + copy the pipeline caption from the creator page."""

import os as _cmp_os  # cmp_* temp folders of this module are removed when the tests end
import sys as _cmp_sys

_cmp_sys.path.insert(0, _cmp_os.path.dirname(_cmp_os.path.abspath(__file__)))
import _temp_cleanup  # noqa: E402,F401
import os
import tempfile
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
_OLD = {}


def setUpModule():
    _OLD["dir"] = os.environ.get("CMP_DATA_DIR")
    os.environ["CMP_DATA_DIR"] = tempfile.mkdtemp(prefix="cmp_v176_")


def tearDownModule():
    if _OLD.get("dir") is None:
        os.environ.pop("CMP_DATA_DIR", None)
    else:
        os.environ["CMP_DATA_DIR"] = _OLD["dir"]


class ParseTests(unittest.TestCase):
    def test_actions_split_from_downloads(self):
        import json

        from app.services import video_marks as vm

        data = vm.parse_collect(json.dumps({"href": "x", "links": [], "requests": [
            {"k": "youtube:aaaaaaaaaaa", "res": "720", "again": False},
            {"k": "youtube:bbbbbbbbbbb", "act": "up"}, {"k": "youtube:ccccccccccc", "act": "cap"},
            {"k": "youtube:ddddddddddd", "act": "bogus"}, {"k": "nokey", "act": "up"}]}))
        self.assertEqual([r["key"] for r in data["requests"]], ["youtube:aaaaaaaaaaa"])
        self.assertEqual(data["actions"], [{"key": "youtube:bbbbbbbbbbb", "act": "up"},
                                           {"key": "youtube:ccccccccccc", "act": "cap"}])
        self.assertEqual(vm.parse_collect("garbage")["actions"], [])

    def test_overlay_has_buttons(self):
        from app.services import video_marks as vm

        script = vm.MARKS_JS if hasattr(vm, "MARKS_JS") else ""
        if not script:
            script = "".join(str(getattr(vm, name)) for name in dir(vm) if name.endswith("_JS"))
        for part in ("cmp-upbtn", "cmp-capbtn", "act(k, 'cap')", "'unup' : 'up'"):
            self.assertIn(part, script)


class OnlineCaptionTests(unittest.TestCase):
    def test_pipeline_and_cache(self):
        from app.services import online_caption
        from app.services.captions import CaptionResult

        online_caption._CACHE.clear()
        calls = []

        def fetch(url):
            calls.append(url)
            return "Raw caption #hair", "Title"

        make = lambda raw, settings: CaptionResult("Final " + raw, "ai", raw, "")  # noqa: E731
        self.assertEqual(online_caption.caption_for_url("https://y/1", fetch, make, settings=object()),
                         ("Final Raw caption #hair", "ai"))
        self.assertEqual(online_caption.caption_for_url("https://y/1", fetch, make, settings=object())[0],
                         "Final Raw caption #hair")
        self.assertEqual(len(calls), 1)                               # cached
        self.assertEqual(online_caption.cached("https://y/1"), "Final Raw caption #hair")
        self.assertEqual(online_caption.caption_for_url("https://y/2", lambda u: ("", "Only title"), make,
                                                        settings=object()), ("Only title", "title"))
        self.assertEqual(online_caption.caption_for_url("https://y/3", lambda u: ("", ""), make,
                                                        settings=object()), ("", "none"))


class MarkOnlyLibraryTests(unittest.TestCase):
    def test_mark_and_undo(self):
        from PySide6.QtWidgets import QApplication

        QApplication.instance() or QApplication([])
        from app.pages.videos import VideosPage
        from app.storage.library_store import VideoRecord, library_store

        page = VideosPage.__new__(VideosPage)
        page.choose_asset = lambda handle, names: names[0]
        page.reload_saved_videos = lambda: None
        store = library_store()
        url = "https://www.youtube.com/shorts/Mk1Mk1Mk1Mk"
        self.assertEqual(VideosPage.mark_uploaded_online(page, url, "@nobody", "YouTube", True), "Unassigned")
        rows = [r for r in store.list_videos() if r.url == url]
        self.assertEqual(len(rows), 1)
        self.assertTrue(rows[0].is_uploaded)
        self.assertFalse(rows[0].is_downloaded)
        self.assertEqual(VideosPage.mark_uploaded_online(page, url, "@nobody", "YouTube", False), "removed")
        self.assertEqual([r for r in store.list_videos() if r.url == url], [])      # mark-only row removed
        # an existing downloaded row keeps its download, the undo only clears the upload
        url2 = "https://www.youtube.com/shorts/Mk2Mk2Mk2Mk"
        saved = store.add_video(VideoRecord(creator_username="@x", platform="YouTube", url=url2,
                                            download_status="Downloaded", local_path="C:/x.mp4"))
        VideosPage.mark_uploaded_online(page, url2, "@x", "YouTube", True)
        self.assertTrue(store.get_video(saved.id).is_uploaded)
        self.assertTrue(store.get_video(saved.id).is_downloaded)
        VideosPage.mark_uploaded_online(page, url2, "@x", "YouTube", False)
        self.assertFalse(store.get_video(saved.id).is_uploaded)
        self.assertIsNotNone(store.get_video(saved.id))


class ControllerTests(unittest.TestCase):
    def test_actions_and_caption_copy(self):
        from PySide6.QtGui import QGuiApplication
        from PySide6.QtWidgets import QApplication, QWidget

        QApplication.instance() or QApplication([])
        from app.services import online_caption
        from app.widgets.video_marks import VideoMarksController

        class View:
            def __init__(self):
                self.scripts = []

            def runJavaScript(self, script, callback=None):
                self.scripts.append(script)

        class Panel(QWidget):
            def __init__(self):
                super().__init__()
                self.view = View()
                self.container = QWidget(self)

            def page_ready(self):
                return True

        panel = Panel()
        self.addCleanup(panel.deleteLater)
        controller = VideoMarksController(panel)
        self.addCleanup(controller.end)
        controller.enabled = True
        controller.library = lambda: {"youtube:sss": {"downloaded": True, "caption": "Saved one", "path": ""}}
        controller.urls = {"youtube:sss": "https://y/s", "youtube:nnn": "https://y/n"}
        marks = []
        controller.markOnlyRequested.connect(lambda *a: marks.append(a))
        controller.handle_action("youtube:nnn", "up")
        controller.handle_action("youtube:nnn", "unup")
        self.assertEqual(marks, [("https://y/n", "youtube:nnn", True), ("https://y/n", "youtube:nnn", False)])
        self.assertEqual(controller.copy_caption("youtube:sss"), "Saved one")
        self.assertEqual(QGuiApplication.clipboard().text(), "Saved one")
        online_caption._CACHE["https://y/n"] = ("Cached pipeline", "ai")
        self.addCleanup(online_caption._CACHE.clear)
        self.assertEqual(controller.copy_caption("youtube:nnn"), "Cached pipeline")
        controller._caption_done("youtube:zzz", "From worker")
        self.assertEqual(QGuiApplication.clipboard().text(), "From worker")


if __name__ == "__main__":
    unittest.main()
