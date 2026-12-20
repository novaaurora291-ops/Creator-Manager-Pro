"""v1.59.0 Channel insights: channel URL detection, numbers, store + snapshots, gather (fake yt-dlp reads), the page
script contract and the Qt controller (fake page)."""

import os as _cmp_os  # cmp_* temp folders of this module are removed when the tests end
import sys as _cmp_sys
_cmp_sys.path.insert(0, _cmp_os.path.dirname(_cmp_os.path.abspath(__file__)))
import _temp_cleanup  # noqa: E402,F401
import json
import os
import shutil
import tempfile
import time
import unittest
from datetime import date, timedelta

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


def _app():
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


class Fresh(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="cmp_v173_")
        self.old = os.environ.get("CMP_DATA_DIR")
        os.environ["CMP_DATA_DIR"] = self.tmp
        from app.services import channel_insights as ci

        ci._store = None

    def tearDown(self):
        if self.old is None:
            os.environ.pop("CMP_DATA_DIR", None)
        else:
            os.environ["CMP_DATA_DIR"] = self.old
        from app.services import channel_insights as ci

        ci._store = None
        shutil.rmtree(self.tmp, ignore_errors=True)


def _video(i, kind="short", views=1000, likes=50, age=None, today=date(2026, 12, 20), read=True):
    from app.services import channel_insights as ci

    published = (today - timedelta(days=age)).isoformat() if age is not None else ""
    return ci.InsightVideo(f"youtube:vid{i:08d}", f"https://www.youtube.com/shorts/vid{i:08d}", f"Video {i}",
                           f"https://i.ytimg.com/vi/vid{i:08d}/hq.jpg", kind, views, likes, 5, published, 30.0, i,
                           time.time() if read else 0.0)


class ChannelUrlTests(unittest.TestCase):
    def test_channel_base(self):
        from app.services.channel_insights import channel_base, channel_key

        self.assertEqual(channel_base("https://www.youtube.com/@Think_With_Yash/shorts"),
                         "https://www.youtube.com/@Think_With_Yash")
        self.assertEqual(channel_base("https://m.youtube.com/@nasa?x=1"), "https://www.youtube.com/@nasa")
        self.assertEqual(channel_base("https://www.youtube.com/channel/UCLA_DiR1FfKNvjuUpBHmylQ/videos"),
                         "https://www.youtube.com/channel/UCLA_DiR1FfKNvjuUpBHmylQ")
        for url in ("https://www.youtube.com/watch?v=abcdefghijk", "https://www.youtube.com/shorts/abcdefghijk",
                    "https://www.youtube.com/results?search_query=x", "https://www.tiktok.com/@nasa", ""):
            self.assertEqual(channel_base(url), "", url)
        self.assertEqual(channel_key("https://www.youtube.com/@Think_With_Yash"), "youtube:@think_with_yash")

    def test_parse_followers(self):
        from app.services.channel_insights import parse_followers

        self.assertEqual(parse_followers("1.35M"), 1_350_000)
        self.assertEqual(parse_followers("288K"), 288_000)
        self.assertIsNone(parse_followers(""))

    def test_followers_from_label(self):
        from app.services.channel_insights import followers_from_label

        html = '..."accessibilityLabel":"1.35 million subscribers, 262 videos","leadingIcon"...'
        self.assertEqual(followers_from_label(html), 1_350_000)
        self.assertEqual(followers_from_label('"accessibilityLabel":"288K subscribers"'), 288_000)
        self.assertEqual(followers_from_label('"accessibilityLabel":"912 subscribers"'), 912)
        self.assertIsNone(followers_from_label("nothing"))

    def test_compact(self):
        from app.services.channel_insights import compact

        self.assertEqual([compact(x) for x in (None, 999, 1234, 33_400_000, 2_000_000)], ["—", "999", "1.2K", "33.4M", "2M"])


class ComputeTests(unittest.TestCase):
    def test_numbers(self):
        from app.services import channel_insights as ci

        today = date(2026, 12, 20)
        videos = [_video(0, views=4000, likes=200, age=1), _video(1, views=1000, likes=40, age=3),
                  _video(2, views=1000, likes=30, age=10), _video(3, views=500, likes=10, age=20),
                  _video(4, views=2000, likes=100, age=40), _video(5, kind="video", views=9000, likes=300, age=5),
                  _video(6, views=800, likes=None, age=None, read=False)]
        data = ci.ChannelData("https://www.youtube.com/@x", "youtube:@x", "X", 1_350_000, 100.0, videos,
                              [("2026-11-15", 1_300_000), ("2026-12-20", 1_350_000)])
        out = ci.compute(data, today)
        by = {v["k"]: v for v in out["videos"]}
        self.assertEqual(by["youtube:vid00000000"]["o"], 4.0)       # short median 1000
        self.assertEqual(by["youtube:vid00000002"]["o"], 1.0)
        self.assertEqual(by["youtube:vid00000005"]["o"], 1.0)       # only video of its kind
        self.assertEqual(by["youtube:vid00000000"]["vpd"], 4000)
        self.assertEqual(by["youtube:vid00000001"]["vpd"], 333)
        self.assertEqual(by["youtube:vid00000000"]["lp"], 5.0)
        self.assertIsNone(by["youtube:vid00000006"]["age"])
        self.assertIsNone(by["youtube:vid00000006"]["vpd"])
        r7, r30 = out["ranges"]["7"], out["ranges"]["30"]
        self.assertEqual(r7["views"], 14000)                        # videos 0, 1, 5
        self.assertEqual(r7["uploads"], 3)
        self.assertEqual(r30["uploads"], 5)
        self.assertEqual(r30["avg_label"], "Avg / Short")
        self.assertEqual(r30["avg"], 1625)                          # shorts 0..3
        self.assertEqual(r30["per_week"], round(5 / (30 / 7), 1))
        self.assertEqual(len(r30["series"]), 30)
        self.assertEqual(sum(w[1] for w in r30["weeks"]), 5)
        self.assertEqual(out["followers_txt"], "1.35M")
        self.assertEqual(out["followers_pct"], round(50_000 / 1_300_000 * 100, 1))
        self.assertEqual(out["listed"], 7)
        self.assertEqual(out["read"], 6)
        json.dumps(out)                                             # JSON-safe for the page
        rows = ci.csv_rows(out, 7)
        self.assertEqual(rows[0][0], "Title")
        self.assertEqual(len(rows), 4)

    def test_follower_change_needs_an_old_reading(self):
        from app.services.channel_insights import follower_change

        today = date(2026, 12, 20)
        self.assertIsNone(follower_change([("2026-12-18", 100)], 110, today))      # 2 days: not shown
        self.assertEqual(follower_change([("2026-12-10", 100)], 110, today), 10.0)  # 10 days: oldest >= 7
        self.assertEqual(follower_change([("2026-11-01", 50), ("2026-11-15", 100), ("2026-12-10", 105)], 110, today),
                         10.0)                                                       # newest >= 30 days


class StoreGatherTests(Fresh):
    def test_store_round_trip_and_snapshot(self):
        from app.services import channel_insights as ci

        data = ci.ChannelData("https://www.youtube.com/@x", "youtube:@x", "X", 500, 123.0, [_video(1, age=2)])
        ci.insights_store().save(data, date(2026, 12, 20))
        ci.insights_store().save(data, date(2026, 12, 20))
        loaded = ci.insights_store().load("https://www.youtube.com/@x")
        self.assertEqual((loaded.title, loaded.followers, loaded.updated_at), ("X", 500, 123.0))
        self.assertEqual([v.key for v in loaded.videos], ["youtube:vid00000001"])
        self.assertEqual(loaded.snapshots, [("2026-12-20", 500)])
        self.assertTrue(os.path.isfile(os.path.join(self.tmp, "channel_insights.db")))
        self.assertIsNone(ci.insights_store().load("https://www.youtube.com/@other"))

    def test_gather_reads_new_details_only(self):
        from app.services import channel_insights as ci

        listed = [_video(i, views=100 * (i + 1), likes=None, read=False) for i in range(3)]
        for video in listed:
            video.published = ""
        old = ci.ChannelData("https://www.youtube.com/@x", "youtube:@x", "X", 10, 1.0,
                             [_video(0, views=50, likes=7, age=4)])
        calls = []

        def details(url, ydl_class=None, cookies=None):
            calls.append(url)
            return {"views": 999, "likes": 9, "comments": 1, "published": "2026-12-01", "duration": 20.0, "title": ""}

        orig = ci.list_channel
        ci.list_channel = lambda base, **kw: (listed, 20, "Chan", "")
        try:
            out = ci.gather("https://www.youtube.com/@x", old, details=details, cookies=[], now=time.time())
        finally:
            ci.list_channel = orig
        self.assertEqual(len(calls), 2)                             # video 0 already read today
        self.assertEqual(out.followers, 20)
        self.assertEqual(out.title, "Chan")
        first = out.videos[0]
        self.assertEqual((first.views, first.likes, first.published), (100, 7, old.videos[0].published))
        self.assertEqual(out.videos[1].published, "2026-12-01")
        self.assertEqual(out.videos[1].views, 999)

    def test_gather_failure_keeps_previous(self):
        from app.services import channel_insights as ci

        old = ci.ChannelData("https://www.youtube.com/@x", "youtube:@x", "X", 10, 1.0, [_video(0, age=4)])
        orig = ci.list_channel
        ci.list_channel = lambda base, **kw: ([], None, "", "profile not found")
        try:
            out = ci.gather("https://www.youtube.com/@x", old, cookies=[])
        finally:
            ci.list_channel = orig
        self.assertIs(out, old)
        self.assertEqual(out.error, "profile not found")


class ScriptTests(unittest.TestCase):
    def test_apply_and_collect(self):
        from app.services import channel_insights_js as cjs

        self.assertIn('"off": 1', cjs.apply_js(off=True))
        script = cjs.apply_js({"a": 1}, "Reading channel…")
        self.assertTrue(script.startswith("window.__cmpInsights && window.__cmpInsights.apply("))
        self.assertIn('"s": "Reading channel\\u2026"', script)
        self.assertEqual(cjs.parse_collect('{"href": "https://x", "req": ["refresh", 3]}'),
                         {"href": "https://x", "req": ["refresh"], "subs": ""})
        self.assertEqual(cjs.parse_collect(None), {"href": "", "req": [], "subs": ""})
        self.assertEqual(cjs.parse_collect("garbage"), {"href": "", "req": [], "subs": ""})
        self.assertIn("subscribers?", cjs.INSIGHTS_JS)
        for needle in ("cmp-ins-card", "cmp-ins-badge", "cmp-ins-modal", "Export CSV", "Views by upload day"):
            self.assertIn(needle, cjs.INSIGHTS_JS)
        self.assertNotIn("innerHTML", cjs.INSIGHTS_JS)              # YouTube Trusted Types


class _View:
    def __init__(self):
        self.scripts = []

    def runJavaScript(self, script, callback=None):  # noqa: N802 - Qt name
        self.scripts.append(script)


class _Panel:
    def __init__(self):
        from PySide6.QtWidgets import QWidget

        self.widget = QWidget()
        self.view = _View()

    def page_ready(self):
        return True

    def isVisible(self):  # noqa: N802
        return True


class ControllerTests(Fresh):
    def _controller(self):
        _app()
        from app.services import browser_settings as bs
        from app.widgets.channel_insights import InsightsController

        bs._cache.clear()
        panel = _Panel()
        controller = InsightsController(panel.widget)
        controller.panel = panel
        return controller, panel

    def test_channel_page_reads_and_shows(self):
        from PySide6.QtCore import QCoreApplication

        from app.services import channel_insights as ci

        controller, panel = self._controller()
        got = []

        def fake_gather(base, previous, cancel=None):
            got.append(base)
            return ci.ChannelData(base, ci.channel_key(base), "Chan", 99, time.time(), [_video(0, age=1)])

        controller.gather = fake_gather
        script = controller.handle({"href": "https://www.youtube.com/@Chan/shorts", "req": []})
        self.assertIn("Reading channel", script)
        for _ in range(50):
            QCoreApplication.processEvents()
            if "https://www.youtube.com/@Chan" in controller.data:
                break
            time.sleep(0.05)
        self.assertEqual(got, ["https://www.youtube.com/@Chan"])
        self.assertIn('"followers": 99', panel.view.scripts[-1])           # result sent after the read
        self.assertEqual(controller.handle({"href": "https://www.youtube.com/@Chan/videos", "req": []}), "")
        loaded = ci.insights_store().load("https://www.youtube.com/@Chan")
        self.assertEqual(loaded.followers, 99)
        # no subscriber count from yt-dlp -> the header's text is used and saved
        controller.data["https://www.youtube.com/@Chan"].followers = None
        controller.handle({"href": "https://www.youtube.com/@Chan", "req": [], "subs": "1.35M"})
        self.assertEqual(controller.data["https://www.youtube.com/@Chan"].followers, 1_350_000)
        self.assertIn('"followers_txt": "1.35M"', panel.view.scripts[-1])
        self.assertEqual(ci.insights_store().load("https://www.youtube.com/@Chan").followers, 1_350_000)
        # export
        path = os.path.join(self.tmp, "out.csv")
        controller.save_path = lambda parent, name: path
        controller.handle({"href": "https://www.youtube.com/@Chan", "req": ["export:30"]})
        with open(path, encoding="utf-8-sig") as handle:
            self.assertIn("Video 0", handle.read())
        # a watch page removes the overlay
        self.assertEqual(controller.handle({"href": "https://www.youtube.com/watch?v=abcdefghijk", "req": []}),
                         "window.__cmpInsights && window.__cmpInsights.remove();")

    def test_setting_off_shows_nothing(self):
        from app.services import browser_settings as bs

        controller, panel = self._controller()
        controller.gather = lambda base, previous, cancel=None: (_ for _ in ()).throw(AssertionError("no read"))
        bs.set_value("show_insights", False)
        try:
            self.assertEqual(controller.handle({"href": "https://www.youtube.com/@Chan", "req": []}), "")
            self.assertEqual(panel.view.scripts, [])
        finally:
            bs.set_value("show_insights", True)

    def test_failed_read_does_not_loop(self):
        controller, _panel = self._controller()
        calls = []
        controller.gather = lambda base, previous, cancel=None: calls.append(base) or (_ for _ in ()).throw(OSError("x"))
        self.assertTrue(controller.read("https://www.youtube.com/@a"))
        controller.reading.clear()
        self.assertFalse(controller.read("https://www.youtube.com/@a"))       # tried just now
        self.assertTrue(controller.read("https://www.youtube.com/@a", force=True))


if __name__ == "__main__":
    unittest.main()
