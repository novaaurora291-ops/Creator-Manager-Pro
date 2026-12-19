"""v1.51.0: Online mix stats pass - views / likes (+ comments) of each online card read per video in the background.

No network: yt-dlp is a fake class, the per-video stats fetcher is a fake. Temp CMP_DATA_DIR per test (the real
creators.db / online_scrape.db / settings are never touched).
"""

import os as _cmp_os  # v1.56.1: cmp_* temp folders of this module are removed when the tests end
import sys as _cmp_sys
_cmp_sys.path.insert(0, _cmp_os.path.dirname(_cmp_os.path.abspath(__file__)))
import _temp_cleanup  # noqa: E402,F401
import os

os.environ.setdefault("CMP_DEMO_DATA", "1")

import shutil
import sqlite3
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
if not os.environ.get("CMP_DATA_DIR"):
    os.environ["CMP_DATA_DIR"] = tempfile.mkdtemp(prefix="cmp_tests_v163_")
os.environ["CMP_OFFLINE_MEDIA"] = "1"
if sys.platform == "win32":
    os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(os.environ.get("WINDIR", r"C:\\Windows"), "Fonts"))


def _app():
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication(sys.argv[:1])
    if not app.styleSheet():
        app.setStyleSheet((ROOT / "app" / "styles" / "theme.qss").read_text(encoding="utf-8"))
    return app


class TempData(unittest.TestCase):
    def setUp(self):
        import app.storage.creator_store as creator_module
        import app.storage.library_store as library_module
        import app.storage.online_store as online_module

        self.data = tempfile.mkdtemp(prefix="cmp_v163_")
        self.env = mock.patch.dict(os.environ, {"CMP_DATA_DIR": self.data})
        self.env.start()
        for module in (creator_module, library_module, online_module):
            module._store = None

        def reset():
            self.env.stop()
            for module in (creator_module, library_module, online_module):
                module._store = None
            shutil.rmtree(self.data, ignore_errors=True)      # leave no temp folders behind

        self.addCleanup(reset)


class FakeYDL:
    """yt-dlp stand-in: listings from ``pages``, one video's info from ``details`` (an Exception is raised)."""

    pages: dict = {}
    details: dict = {}
    detail_calls: list = []
    detail_opts: list = []

    def __init__(self, opts):
        self.opts = opts
        self.cookiejar = mock.Mock()

    def __enter__(self):
        return self

    def __exit__(self, *_a):
        return False

    def extract_info(self, url, download=False, process=True):
        if self.opts.get("extract_flat") is False:
            type(self).detail_calls.append((url, process))
            type(self).detail_opts.append(self.opts)
            detail = type(self).details.get(url, {})
            if isinstance(detail, Exception):
                raise detail
            return detail
        return type(self).pages.get(url)


def _reset_fake():
    FakeYDL.pages, FakeYDL.details, FakeYDL.detail_calls, FakeYDL.detail_opts = {}, {}, [], []


def _yt(i, views=None, likes=None):
    from app.services.online_videos import OnlineVideo

    vid = f"S{i:010d}"
    return OnlineVideo("youtube", vid, f"https://www.youtube.com/shorts/{vid}", f"t{i}", "", views, likes, 0, "",
                       "short")


def _entries(count, views=None):
    rows = []
    for index in range(count):
        vid = f"S{index:010d}"
        row = {"id": vid, "url": f"https://www.youtube.com/shorts/{vid}", "title": f"t{index}"}
        if views is not None:
            row["view_count"] = views
        rows.append(row)
    return rows


# --------------------------------------------------------------------------- service + store
class ServiceTests(TempData):
    def setUp(self):
        super().setUp()
        _reset_fake()

    def test_fetch_video_stats_reads_one_video_without_formats(self):
        from app.services import online_videos as ov

        video = _yt(1)
        FakeYDL.details[video.url] = {"view_count": 1234, "like_count": 56, "comment_count": 7, "formats": []}
        counts = ov.fetch_video_stats(video, ydl_class=FakeYDL, cookies=[])
        self.assertEqual(counts, {"views": 1234, "likes": 56, "comments": 7})
        self.assertEqual(FakeYDL.detail_calls, [(video.url, False)])           # no format processing
        opts = FakeYDL.detail_opts[0]
        self.assertFalse(opts["extract_flat"])
        self.assertTrue(opts["ignore_no_formats_error"])
        self.assertFalse(opts["ignoreerrors"])
        FakeYDL.details[video.url] = {"view_count": 10}                         # no likes reported
        self.assertEqual(ov.fetch_video_stats(video, ydl_class=FakeYDL, cookies=[]), {"views": 10})
        FakeYDL.details[video.url] = RuntimeError("HTTP Error 429: Too Many Requests")
        with self.assertRaises(RuntimeError):
            ov.fetch_video_stats(video, ydl_class=FakeYDL, cookies=[])
        self.assertEqual(ov.tiktok_video_counts("https://www.tiktok.com/@a/video/1", FakeYDL, []),
                         {"views": None, "likes": None, "comments": None})     # missing -> None, never raises
        FakeYDL.details["https://www.tiktok.com/@a/video/2"] = RuntimeError("boom")
        self.assertEqual(ov.tiktok_video_counts("https://www.tiktok.com/@a/video/2", FakeYDL, []), {})

    def test_needs_stats(self):
        self.assertTrue(_yt(1, views=10).needs_stats)                           # likes missing
        self.assertFalse(_yt(1, views=10, likes=2).needs_stats)                 # both known (e.g. Facebook)
        filled = _yt(1, views=10)
        filled.stats_at = time.time()
        self.assertFalse(filled.needs_stats)                                    # read once: never again

    def test_exe_flag(self):
        from app.services import ytdlp_exe

        self.assertIn("--ignore-no-formats-error", ytdlp_exe.opts_to_args({"ignore_no_formats_error": True}))
        self.assertNotIn("--ignore-no-formats-error", ytdlp_exe.opts_to_args({}))

    def test_store_keeps_filled_counts_until_full_scrape_or_refresh(self):
        from app.storage.online_store import online_store

        store = online_store()
        store.save("k", [_yt(i, views=1000) for i in range(3)], False, False)
        self.assertEqual(store.update_stats(_yt(1).key, 1234, 56, 7), 1)
        row = store.load("k").videos[1]
        self.assertEqual((row.views, row.likes, row.comments), (1234, 56, 7))
        self.assertGreater(row.stats_at, 0)
        store.save("k", [_yt(i, views=1000) for i in range(3)], False, False)   # a later quick scrape
        row = store.load("k").videos[1]
        self.assertEqual((row.views, row.likes, row.comments), (1234, 56, 7))   # exact counts kept
        self.assertTrue(store.load("k").videos[0].needs_stats)
        store.save("k", [_yt(i, views=1000) for i in range(3)], True, True, reset_stats=True)   # Full scrape
        row = store.load("k").videos[1]
        self.assertEqual((row.views, row.likes, row.stats_at), (1000, None, 0.0))
        self.assertTrue(row.needs_stats)

    def test_old_database_gains_the_stats_columns(self):
        from app.storage.online_store import OnlineStore, db_path

        path = db_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        with sqlite3.connect(path) as db:            # a v1.47-v1.50 file
            db.executescript("""
                CREATE TABLE online_items (target_key TEXT NOT NULL, video_key TEXT NOT NULL,
                    position INTEGER NOT NULL DEFAULT 0, platform TEXT NOT NULL DEFAULT '',
                    video_id TEXT NOT NULL DEFAULT '', url TEXT NOT NULL DEFAULT '', title TEXT NOT NULL DEFAULT '',
                    thumbnail_url TEXT NOT NULL DEFAULT '', views INTEGER, likes INTEGER,
                    duration REAL NOT NULL DEFAULT 0, published TEXT NOT NULL DEFAULT '',
                    kind TEXT NOT NULL DEFAULT '', first_seen REAL NOT NULL DEFAULT 0,
                    last_seen REAL NOT NULL DEFAULT 0, PRIMARY KEY (target_key, video_key));
                CREATE TABLE online_targets (target_key TEXT PRIMARY KEY, complete INTEGER NOT NULL DEFAULT 0,
                    full_at REAL NOT NULL DEFAULT 0, quick_at REAL NOT NULL DEFAULT 0,
                    count INTEGER NOT NULL DEFAULT 0);
                INSERT INTO online_items(target_key, video_key, platform, video_id, url, views)
                    VALUES ('k', 'youtube:S0000000001', 'youtube', 'S0000000001', 'https://y/1', 5);
                INSERT INTO online_targets(target_key) VALUES ('k');
            """)
        store = OnlineStore(path)
        old = store.load("k").videos[0]
        self.assertEqual((old.views, old.likes, old.stats_at), (5, None, 0.0))
        store.update_stats(old.key, None, 9)
        self.assertEqual(store.load("k").videos[0].likes, 9)
        self.assertEqual(store.load("k").videos[0].views, 5)                    # None keeps the stored count

    def test_scrape_creator_refresh_resets_stats(self):
        from app.services import online_videos as ov
        from app.services.scrape_filter import ScrapeFilter
        from app.storage.online_store import online_store, target_key

        FakeYDL.pages["https://www.youtube.com/@a/videos"] = {"entries": _entries(3, views=1000)}
        target = ov.OnlineTarget("@a", "youtube", "https://www.youtube.com/@a")
        ov.scrape_creator(target, ScrapeFilter(top_n=3), ydl_class=FakeYDL)
        online_store().update_stats(_yt(0).key, 1111, 22)
        quick = ov.scrape_creator(target, ScrapeFilter(top_n=3), ydl_class=FakeYDL)   # stored rows serve it
        self.assertEqual((quick.videos[0].views, quick.videos[0].likes), (1111, 22))
        fresh = ov.scrape_creator(target, ScrapeFilter(top_n=3), force=True, ydl_class=FakeYDL)  # Refresh online
        self.assertEqual((fresh.videos[0].views, fresh.videos[0].likes), (1000, None))
        stored = online_store().load(target_key("youtube", target.url, "both"))
        self.assertTrue(all(video.needs_stats for video in stored.videos))


# --------------------------------------------------------------------------- controller
class ControllerTests(TempData):
    def setUp(self):
        super().setUp()
        self.app = _app()
        _reset_fake()
        self.controllers = []

    def tearDown(self):
        for controller in self.controllers:
            controller.shutdown(1000)

    def _controller(self, videos, stats_fetcher, flt=None):
        from app.services import online_videos as ov
        from app.services import scrape_filter as sf
        from app.services.online_queue import OnlineVideosController

        def fetcher(target, flt=None, full=False, force=False, progress=None, cancel=None):
            return ov.OnlineResult(target.handle, target.platform, target.url, [ov.OnlineVideo(**v.__dict__)
                                                                                 for v in videos],
                                   fetched_at=time.time(), found=len(videos))

        controller = OnlineVideosController(fetcher=fetcher, stats_fetcher=stats_fetcher)
        controller.stats_store = False
        controller.stats_pacer.gaps = {}
        controller.filter_for = lambda _h: flt or sf.DEFAULT_FILTER
        self.controllers.append(controller)
        return controller, ov.OnlineTarget("@a", "youtube", "https://www.youtube.com/@a")

    def test_fill_updates_results_and_signals(self):
        calls = []

        def stats(video, cancel=None):
            calls.append(video.key)
            return {"views": 1000 + len(calls), "likes": 50, "comments": 3}

        controller, target = self._controller([_yt(i, views=1000) for i in range(4)], stats)
        changed = []
        controller.statsChanged.connect(changed.append)
        controller.request([target])
        controller.wait(3000)
        controller.wait_stats(3000)
        self.assertEqual(sorted(calls), sorted(_yt(i).key for i in range(4)))
        videos = controller.videos("@a")
        self.assertTrue(all(video.likes == 50 and video.comments == 3 and video.stats_at > 0 for video in videos))
        self.assertTrue(all(video.views > 1000 for video in videos))
        self.assertIn("a", changed)
        self.assertEqual(changed[-1], "")                                       # pass finished
        self.assertEqual(controller.stats_pending(), 0)
        controller.request([target], force=True)                                 # refresh: read again
        controller.wait(3000)
        controller.wait_stats(3000)
        self.assertEqual(len(calls), 8)

    def test_skips_already_filled_and_known_counts(self):
        calls = []
        filled = _yt(2, views=5)
        filled.stats_at = time.time()
        videos = [_yt(0, views=10, likes=1), _yt(1, views=10), filled]
        controller, target = self._controller(videos, lambda video, cancel=None: calls.append(video.key) or {})
        controller.request([target])
        controller.wait(3000)
        controller.wait_stats(3000)
        self.assertEqual(calls, [_yt(1).key])
        controller.queue_stats("a")                                              # tried once: not again
        controller.wait_stats(1000)
        self.assertEqual(calls, [_yt(1).key])

    def test_stop_cancels_the_pass(self):
        started = []
        release = threading.Event()

        def slow(video, cancel=None):
            started.append(video.key)
            while not cancel.is_set() and not release.is_set():
                time.sleep(0.01)
            return {"likes": 1}

        controller, target = self._controller([_yt(i) for i in range(10)], slow)
        controller.stats_parallel = 2
        controller.request([target])
        controller.wait(3000)
        deadline = time.monotonic() + 3
        while len(started) < 2 and time.monotonic() < deadline:
            time.sleep(0.01)
        self.assertEqual(controller.stats_pending(), 10)
        controller.stop()
        self.assertEqual(controller.stats_pending(), 0)
        controller.stats_pool.waitForDone(3000)
        self.app.processEvents()
        self.assertEqual(len(started), 2)                                         # nothing new started
        self.assertTrue(all(video.likes is None for video in controller.videos("@a")))   # cancelled: no counts
        release.set()

    def test_errors_are_skipped_and_logged_without_crashing(self):
        def flaky(video, cancel=None):
            if video.key.endswith("1"):
                raise RuntimeError("ERROR: [youtube] S0000000001: Video unavailable")
            return {"views": 7, "likes": 3}

        controller, target = self._controller([_yt(i) for i in range(3)], flaky)
        with self.assertLogs("cmp.online", level="INFO") as logs:
            controller.request([target])
            controller.wait(3000)
            controller.wait_stats(3000)
        self.assertTrue(any("stats skipped" in line for line in logs.output))
        likes = {video.key: video.likes for video in controller.videos("@a")}
        self.assertEqual(likes[_yt(1).key], None)
        self.assertEqual(likes[_yt(0).key], 3)
        self.assertEqual(controller.stats_pending(), 0)

    def test_filter_uses_filled_counts_and_keeps_unknown(self):
        from app.services import scrape_filter as sf

        counts = {_yt(0).key: {"views": 50, "likes": 1}, _yt(1).key: {"views": 9000, "likes": 400},
                  _yt(2).key: {}}                                              # 2: nothing reported -> kept

        controller, target = self._controller([_yt(i) for i in range(3)],
                                              lambda video, cancel=None: counts[video.key],
                                              flt=sf.ScrapeFilter(min_views=1000, sort="views"))
        controller.request([target])
        controller.wait(3000)
        self.assertEqual(len(controller.videos("@a")), 3)                       # unknown counts pass (as before)
        controller.wait_stats(3000)
        shown = [video.key for video in controller.videos("@a")]
        self.assertEqual(shown, [_yt(1).key, _yt(2).key])                       # 0 dropped, most views first

    def test_visible_cards_first(self):
        order = []
        controller, target = self._controller([_yt(i) for i in range(6)],
                                              lambda video, cancel=None: order.append(video.key) or {"likes": 1})
        controller.stats_parallel = 1
        controller.stats_priority = lambda: {_yt(5).key, _yt(4).key}
        controller.request([target])
        controller.wait(3000)
        controller.wait_stats(5000)
        self.assertEqual(set(order[:2]), {_yt(4).key, _yt(5).key})            # on screen first
        self.assertEqual(len(order), 6)

    def test_stats_off_without_a_stats_fetcher_in_tests(self):
        from app.services import online_videos as ov
        from app.services.online_queue import OnlineVideosController

        controller = OnlineVideosController(fetcher=lambda target: ov.OnlineResult(
            target.handle, target.platform, target.url, [_yt(1)], fetched_at=time.time()))
        self.controllers.append(controller)
        self.assertFalse(controller.stats_enabled)                              # old tests: never any network
        controller.request([ov.OnlineTarget("@a", "youtube", "https://www.youtube.com/@a")])
        controller.wait(3000)
        self.assertEqual(controller.stats_count, 0)


# --------------------------------------------------------------------------- Video Manager page
ASSET = "Stats Asset"
HANDLE = "@statsdoc"


class PageTests(TempData):
    def setUp(self):
        super().setUp()
        self.app = _app()
        from app.data.sample_data import Creator
        from app.storage.creator_store import creator_store
        from app.storage.library_store import AssetRecord, library_store

        creator_store().add(Creator(username=HANDLE, niche="Hair Care", followers="1K", views="1K", videos=0,
                                    pending=0, avatar=1, platform="YouTube",
                                    profile_url="https://www.youtube.com/@statsdoc", source="manual"))
        library_store().add_asset(AssetRecord(name=ASSET, platform="YouTube", linked_creators=HANDLE))
        self.widgets = []

    def tearDown(self):
        for widget in self.widgets:
            widget.online.shutdown(1000)
            widget.close()
            widget.deleteLater()
        self.app.processEvents()

    def fetcher(self, target, flt=None, full=False, force=False, progress=None, cancel=None):
        from app.services import online_videos as ov

        return ov.OnlineResult(target.handle, target.platform, target.url, [_yt(i) for i in range(3)],
                               fetched_at=time.time(), found=3)

    def _page(self, stats):
        from app.pages.videos import VideosPage

        page = VideosPage()
        page.online.fetcher = self.fetcher
        page.online.enabled = True
        page.online.stats_fetcher = stats
        page.online.stats_enabled = True
        page.online.stats_store = False
        page.online.stats_pacer.gaps = {}
        page.resize(1500, 900)
        page.show()
        self.widgets.append(page)
        page.set_asset(ASSET)
        page.flush_online()
        return page

    def _settle(self, page):
        page.online.wait_stats(5000)
        deadline = time.monotonic() + 2
        while page._refresh_timer.isActive() and time.monotonic() < deadline:
            self.app.processEvents()
            time.sleep(0.01)
        self.app.processEvents()

    def test_cards_and_list_view_update_live(self):
        gate = threading.Event()

        def stats(video, cancel=None):
            gate.wait(3)
            return {"views": 12_345, "likes": 1_200}

        page = self._page(stats)
        online = [video for video in page.page_records if video.source == "online"]
        self.assertEqual(len(online), 3)
        self.assertTrue(all(video.likes == "—" for video in online))
        self.assertIn("updating stats", page.online_strip_text())
        gate.set()
        self._settle(page)
        online = [video for video in page.page_records if video.source == "online"]
        self.assertTrue(all(video.views == "12.3K" and video.likes == "1.2K" for video in online), online)
        card = page.grid.card_for(online[0].identifier)
        self.assertIsNotNone(card)
        self.assertEqual(card.thumb.overlay.likes_label.text(), "1.2K")
        self.assertNotIn("updating stats", page.online_strip_text())
        page.set_view_mode("list")
        self.app.processEvents()
        likes = {page.table.cellWidget(row, 7).text() for row in range(page.table.rowCount())
                 if page.table.cellWidget(row, 7) is not None}
        self.assertIn("1.2K", likes)

    def test_stop_button_stops_the_stats_pass(self):
        release = threading.Event()

        def slow(video, cancel=None):
            while not cancel.is_set() and not release.is_set():
                time.sleep(0.01)
            return {"likes": 5}

        page = self._page(slow)
        self.assertGreater(page.online.stats_pending(), 0)
        page.stop_scrapes()
        self.assertEqual(page.online.stats_pending(), 0)
        self._settle(page)
        self.assertTrue(all(video.likes == "—" for video in page.page_records if video.source == "online"))
        release.set()


if __name__ == "__main__":
    unittest.main()
