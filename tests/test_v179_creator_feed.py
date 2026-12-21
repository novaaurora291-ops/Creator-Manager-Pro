"""v1.61.0 CMP list: creator_feed service (reader script, poll parsing, merge / window, store) + the grid widget +
the creator page toggle. Runs in its own temporary CMP_DATA_DIR."""

import os as _cmp_os
import sys as _cmp_sys
_cmp_sys.path.insert(0, _cmp_os.path.dirname(_cmp_os.path.abspath(__file__)))
import _temp_cleanup  # noqa: E402,F401
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("CMP_DEMO_DATA", "1")
os.environ["CMP_OFFLINE_MEDIA"] = "1"
_TEMP = tempfile.TemporaryDirectory(prefix="cmp_tests_v179_", ignore_cleanup_errors=True)
os.environ["CMP_DATA_DIR"] = _TEMP.name

from app.services import creator_feed as cf  # noqa: E402


def _items(n, start=1000):
    return [cf.FeedItem(f"C{i:03d}", f"https://www.instagram.com/reel/C{i:03d}/", "", i * 10, i, start - i)
            for i in range(n)]


class ServiceTests(unittest.TestCase):
    def test_start_js_and_poll(self):
        js = cf.start_js("@looney_blendz", ["AAA"])
        self.assertIn('"user": "looney_blendz"', js)
        self.assertIn('"known": ["AAA"]', js)
        for text in ("/graphql/query", "PolarisProfileReelsTabContentQuery_connection", "DTSGInitialData",
                     "X-CSRFToken", "profile_id", "clips_tab_pinned_user_ids", "rate_limited", cf.REELS_DOC_ID):
            self.assertIn(text, js)
        self.assertEqual(cf.parse_poll(""), {})
        data = cf.parse_poll(json.dumps({"state": "done", "done": True, "items": [
            {"code": "XYZ", "thumb": "https://t/x.jpg", "views": 1234, "likes": 5, "t": 1766000000, "cap": " hi \n there"},
            {"code": ""}]}))
        self.assertEqual(len(data["items"]), 1)
        item = data["items"][0]
        self.assertEqual((item.key, item.url, item.views, item.caption),
                         ("instagram:XYZ", "https://www.instagram.com/reel/XYZ/", 1234, "hi there"))
        self.assertEqual(cf.format_views(1234), "1.2K")
        self.assertEqual(cf.format_views(1_600_000), "1.6M")
        self.assertIn("limiting", cf.error_text("rate_limited"))

    def test_merge_window_index(self):
        old = _items(5)
        fresh = [cf.FeedItem("NEW1", "u", taken_at=2000)]
        merged = cf.merge(old, fresh + [old[0]], full=False)
        self.assertEqual([i.code for i in merged[:2]], ["NEW1", "C000"])
        self.assertEqual(len(merged), 6)
        self.assertEqual(len(cf.merge(old, _items(3), full=True)), 3)
        items = _items(100)
        self.assertEqual(cf.index_of(items, "instagram:C040"), 40)
        self.assertEqual(cf.index_of(items, "instagram:nope"), -1)
        older = cf.window(items, 40, "older")
        self.assertEqual((older[0].code, older[-1].code, len(older)), ("C040", "C070", 31))
        newer = cf.window(items, 40, "newer")
        self.assertEqual((newer[0].code, newer[1].code, newer[-1].code), ("C040", "C039", "C010"))
        self.assertEqual(len(cf.window(items, -1)), cf.WINDOW)

    def test_store(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
            store = cf.FeedStore(Path(folder) / "feed.db")
            store.save("instagram:x", _items(4), True, 10, now=100.0)
            self.assertEqual([i.code for i in store.load("instagram:x")], ["C000", "C001", "C002", "C003"])
            self.assertEqual(store.meta("instagram:x")["complete"], 1)
            store.forget("instagram:x")
            self.assertEqual(store.load("instagram:x"), [])
        self.assertEqual(cf.updated_text(0), "never read")
        self.assertEqual(cf.updated_text(100, now=220), "list updated 2 min ago")


class WidgetTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication

        cls.app = QApplication.instance() or QApplication([])

    def test_grid_last_uploaded_and_direction(self):
        from app.services import video_marks as vm
        from app.widgets.creator_feed_view import CreatorFeedView

        view = CreatorFeedView()
        view.resize(900, 700)
        items = _items(80)
        view.set_data(items, "instagram:C033", {"instagram:C033": vm.UPLOADED, "instagram:C034": vm.DOWNLOADED},
                      "list updated just now", 1248)
        self.assertEqual(view.anchor, 33)
        self.assertIn("#34 of 80", view.subtitle.text())
        self.assertEqual(len(view.tiles), 31)
        self.assertTrue(view.tiles[0].last)
        self.assertEqual(view.tiles[0].label, "Last uploaded")
        self.assertEqual(view.tiles[1].label, "#35")
        self.assertEqual(view.tiles[1].status, vm.DOWNLOADED)
        view.set_direction("newer")
        self.assertEqual(view.tiles[1].item.code, "C032")
        self.assertIn("(newer)", view.subtitle.text())
        opened = []
        view.openRequested.connect(opened.append)
        view.tiles[2].clicked.emit(view.tiles[2].item.url)
        self.assertEqual(opened, [view.tiles[2].item.url])
        view.set_data(items, "", {}, "x")
        self.assertEqual(view.anchor, -1)
        self.assertIn("no upload marked", view.subtitle.text())
        self.assertFalse(view.older_button.isEnabled())
        view.deleteLater()

    def test_panel_toggle(self):
        from app.widgets.profile_browser import ProfileBrowserPanel

        panel = ProfileBrowserPanel()
        self.assertTrue(panel.mode_toggle.isHidden())
        panel.set_feed_available("instagram", "instagram:someone", "@someone")
        self.assertFalse(panel.mode_toggle.isHidden())
        panel.feed.refresh = lambda: None            # no page to read in tests
        panel.show_feed()
        self.assertIs(panel.content.currentWidget(), panel.feed_view)
        self.assertFalse(panel.surface_visible())
        panel.show_web()
        self.assertFalse(panel.feed_mode)
        panel.set_feed_available("youtube", "youtube:x", "@x")
        self.assertTrue(panel.mode_toggle.isHidden())
        panel.deleteLater()


if __name__ == "__main__":
    unittest.main()
