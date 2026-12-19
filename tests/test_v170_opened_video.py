"""v1.56.2 creator browser: an OPENED video gets one clean control, grid overlays are hidden.

Covers:
- app.services.video_marks.opened_key: the video opened in the browser (YouTube /watch + /shorts/<id>, TikTok
  /@u/video/<id>, Instagram /reel/ /p/ /tv/ (also under /<user>/), Facebook /reel/<id>, /watch/?v=, /<page>/videos/<id>)
  -> its key; grid / tab pages -> "".
- MARKS_JS: the in-page VIEWER_RE agrees with opened_key, and the opened-video control (#cmp-open) exists.
- VideoMarksController.handle: sends the opened video's own mark + key, a click on its download button goes through
  the normal downloadRequested signal, another platform's video is ignored, back on the grid the control is cleared.
"""

import os as _cmp_os  # v1.56.1: cmp_* temp folders of this module are removed when the tests end
import sys as _cmp_sys
_cmp_sys.path.insert(0, _cmp_os.path.dirname(_cmp_os.path.abspath(__file__)))
import _temp_cleanup  # noqa: E402,F401
import json
import os
import re
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
_TEMP = tempfile.TemporaryDirectory(prefix="cmp_tests_v170_", ignore_cleanup_errors=True)
_OLD_DATA_DIR = os.environ.get("CMP_DATA_DIR")
os.environ["CMP_DATA_DIR"] = _TEMP.name

try:
    from PySide6.QtWidgets import QApplication, QWidget

    QT_ERROR = ""
except ImportError as error:  # pragma: no cover
    QT_ERROR = str(error)

requires_qt = unittest.skipIf(bool(QT_ERROR), f"Qt not available on this machine: {QT_ERROR}")

OPENED = {
    "https://www.youtube.com/shorts/aaaaaaaaaaa": "youtube:aaaaaaaaaaa",
    "https://www.youtube.com/watch?v=bbbbbbbbbbb&t=3s": "youtube:bbbbbbbbbbb",
    "https://www.tiktok.com/@nasa/video/7451234567890123456": "tiktok:7451234567890123456",
    "https://www.instagram.com/reel/DAbCdEfGhIj/": "instagram:DAbCdEfGhIj",
    "https://www.instagram.com/nasa/reel/DAbCdEfGhIj/": "instagram:DAbCdEfGhIj",
    "https://www.instagram.com/p/DAbCdEfGhIk/": "instagram:DAbCdEfGhIk",
    "https://www.facebook.com/reel/1157962813213302": "facebook:1157962813213302",
    "https://www.facebook.com/watch/?v=1157962813213303": "facebook:1157962813213303",
    "https://www.facebook.com/NASA/videos/1157962813213304/": "facebook:1157962813213304",
}
GRIDS = [
    "https://www.youtube.com/@nasa/shorts", "https://www.youtube.com/@nasa", "https://www.youtube.com/@nasa/videos",
    "https://www.tiktok.com/@nasa", "https://www.instagram.com/nasa/reels/", "https://www.instagram.com/nasa/",
    "https://www.facebook.com/NASA/reels/", "https://www.facebook.com/NASA/videos", "https://www.facebook.com/NASA",
    "https://example.com/watch?v=bbbbbbbbbbb", "",
]


def tearDownModule():
    import gc

    if not QT_ERROR and QApplication.instance() is not None:
        from PySide6.QtCore import QCoreApplication, QEvent

        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    gc.collect()
    if _OLD_DATA_DIR is None:
        os.environ.pop("CMP_DATA_DIR", None)
    else:
        os.environ["CMP_DATA_DIR"] = _OLD_DATA_DIR
    _TEMP.cleanup()


class OpenedKeyTests(unittest.TestCase):
    def test_opened_video_pages(self):
        from app.services.video_marks import opened_key

        for url, key in OPENED.items():
            self.assertEqual(opened_key(url), key, url)

    def test_grid_pages_are_not_opened(self):
        from app.services.video_marks import opened_key

        for url in GRIDS:
            self.assertEqual(opened_key(url), "", url)

    def test_page_regex_agrees(self):
        from app.services.video_marks import MARKS_JS

        source = re.search(r"const VIEWER_RE = /(.+)/i;", MARKS_JS).group(1)
        viewer = re.compile(source, re.I)
        for url in OPENED:
            self.assertTrue(viewer.search(url), url)
        for url in GRIDS:
            self.assertFalse(viewer.search(url), url)

    def test_script_and_payload(self):
        from app.services import video_marks as vm

        for text in ("cmp-open", "renderOpen", "M.viewing()", "Download again", "Already downloaded",
                     "Download this video with CMP", "popstate", "freeAt", "wasViewing", "elementFromPoint",
                     "the copy on screen wins"):
            self.assertIn(text, vm.MARKS_JS)
        self.assertNotIn("innerHTML", vm.MARKS_JS)
        script = vm.apply_js({}, {}, "1080", {"k": "youtube:aaaaaaaaaaa", "h": "https://www.youtube.com/shorts/aaaaaaaaaaa"})
        payload = json.loads(script[script.index("apply(") + 6: script.rindex(")")])
        self.assertEqual(payload["open"]["k"], "youtube:aaaaaaaaaaa")
        self.assertNotIn("open", json.loads(vm.apply_js({}, {"x": {}})[len("window.__cmpMarks && window.__cmpMarks.apply("):-2]))


@requires_qt
class OpenedControllerTests(unittest.TestCase):
    class FakeView:
        def __init__(self):
            self.scripts = []

        def runJavaScript(self, script, callback=None):
            self.scripts.append(script)
            if callback is not None:
                callback("")

    def setUp(self):
        QApplication.instance() or QApplication(sys.argv[:1])
        from app.storage.marks_store import marks_store
        from app.widgets.video_marks import VideoMarksController

        self.key = "instagram:ctrlopened"
        marks_store().forget_creator(self.key)
        self.addCleanup(marks_store().forget_creator, self.key)
        panel = QWidget()
        panel.view = self.FakeView()
        panel.page_ready = lambda: True
        self.addCleanup(panel.deleteLater)
        self.controller = VideoMarksController(panel)
        self.controller.library = lambda: {"instagram:DAbCdEfGhIk": {"downloaded": True, "uploaded": False,
                                                                     "downloaded_at": "2026-12-14T08:00:00"}}
        self.controller.begin(self.key, "https://www.instagram.com/ctrlopened/", "instagram")
        self.controller.timer.stop()
        self.addCleanup(self.controller.end)

    @staticmethod
    def _payload(script):
        return json.loads(script[script.index("apply(") + 6: script.rindex(")")])

    def test_opened_video_control(self):
        c = self.controller
        grid = "https://www.instagram.com/ctrlopened/reels/"
        payload = self._payload(c.handle({"href": grid, "links": ["https://www.instagram.com/reel/DAbCdEfGhIj/"]}))
        self.assertEqual(payload["open"], {"k": "", "h": ""})
        # a reel modal opened (not downloaded): its own mark + key, even with no new grid links
        opened = "https://www.instagram.com/reel/DAbCdEfGhIj/"
        payload = self._payload(c.handle({"href": opened, "links": []}))
        self.assertEqual(payload["open"], {"k": "instagram:DAbCdEfGhIj", "h": opened})
        self.assertEqual(c.handle({"href": opened, "links": []}), "")          # unchanged: nothing sent again
        requested = []
        c.downloadRequested.connect(lambda *args: requested.append(args))
        c.handle({"href": opened, "links": [], "requests": [{"key": "instagram:DAbCdEfGhIj", "resolution": "1080",
                                                             "again": False}]})
        self.assertEqual(requested, [("https://www.instagram.com/reel/DAbCdEfGhIj/", "1080", False)])
        # a downloaded post opened directly (never on the grid): Downloaded mark with its date
        other = "https://www.instagram.com/p/DAbCdEfGhIk/"
        payload = self._payload(c.handle({"href": other, "links": []}))
        self.assertEqual(payload["open"]["k"], "instagram:DAbCdEfGhIk")
        self.assertEqual(payload["marks"]["instagram:DAbCdEfGhIk"], {"s": "dl", "d": "Dec 14", "b": 0})
        # back to the grid: the control is cleared
        self.assertEqual(self._payload(c.handle({"href": grid, "links": []}))["open"], {"k": "", "h": ""})

    def test_other_platform_video_ignored(self):
        c = self.controller
        c.handle({"href": "https://www.instagram.com/ctrlopened/", "links": []})
        script = c.handle({"href": "https://www.tiktok.com/@x/video/1234567890", "links": []})
        self.assertTrue(script == "" or self._payload(script).get("open", {"k": ""})["k"] == "")
        self.assertNotIn("tiktok:1234567890", c.urls)


if __name__ == "__main__":
    unittest.main()
