"""v1.47.0: Online mix scrape filter (Clipro semantics), YouTube / TikTok Clipro listings, stored scrape results,
dropdown scrape status + Full scrape / Retry / Stop, Settings > Scraping, My Assets Quick Link.

No network: yt-dlp is replaced by fake classes, the Online mix fetcher is a fake. Temp CMP_DATA_DIR per test (the
real creators.db / settings are never touched).
"""

import os as _cmp_os  # v1.56.1: cmp_* temp folders of this module are removed when the tests end
import sys as _cmp_sys
_cmp_sys.path.insert(0, _cmp_os.path.dirname(_cmp_os.path.abspath(__file__)))
import _temp_cleanup  # noqa: E402,F401
import os

os.environ.setdefault("CMP_DEMO_DATA", "1")  # v1.46.2: sample data on (the asset tests use saved rows anyway)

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
    os.environ["CMP_DATA_DIR"] = tempfile.mkdtemp(prefix="cmp_tests_v157_")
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
    """Fresh CMP_DATA_DIR (settings.ini, creators.db, online_scrape.db) for every test."""

    def setUp(self):
        import app.storage.creator_store as creator_module
        import app.storage.library_store as library_module
        import app.storage.online_store as online_module

        self.data = tempfile.mkdtemp(prefix="cmp_v157_")
        self.env = mock.patch.dict(os.environ, {"CMP_DATA_DIR": self.data})
        self.env.start()
        for module in (creator_module, library_module):
            module._store = None
        online_module._store = None

        def reset():
            self.env.stop()
            for module in (creator_module, library_module):
                module._store = None
            online_module._store = None

        self.addCleanup(reset)


# --------------------------------------------------------------------------- filter semantics
def _vid(i, views=None, likes=None, kind="", platform="youtube"):
    from app.services.online_videos import OnlineVideo

    vid = f"v{i:010d}"
    return OnlineVideo(platform, vid, f"https://www.youtube.com/watch?v={vid}", f"t{i}", "", views, likes, 0, "", kind)


class FilterTests(unittest.TestCase):
    def test_parse_and_format_counts(self):
        from app.services.scrape_filter import format_limit, parse_count

        self.assertEqual(parse_count("10K"), 10_000)
        self.assertEqual(parse_count("1.5k"), 1500)
        self.assertEqual(parse_count("2M"), 2_000_000)
        self.assertEqual(parse_count("1,234"), 1234)
        for empty in ("", "∞", None, "abc", "0"):
            self.assertEqual(parse_count(empty), 0)
        self.assertEqual(format_limit(10_000), "10K")
        self.assertEqual(format_limit(1500), "1.5K")
        self.assertEqual(format_limit(0), "∞")

    def test_unknown_counts_are_kept_and_limits(self):
        from app.services.scrape_filter import ScrapeFilter

        flt = ScrapeFilter(min_views=1000, min_likes=10)    # v1.49.0: Max views removed
        self.assertTrue(flt.passes(None, None))          # unknown = kept (Clipro)
        self.assertFalse(flt.passes(999, None))
        self.assertTrue(flt.passes(5_000_000, None))     # no upper limit any more
        self.assertFalse(flt.passes(2000, 9))
        self.assertTrue(flt.passes(2000, None))          # YouTube: no likes -> Min likes never drops
        self.assertTrue(flt.needs_lookup(None, 5))
        self.assertFalse(ScrapeFilter().needs_lookup(None, None))

    def test_caps_follow_clipro(self):
        from app.services.scrape_filter import ALL, ALL_SCAN_CAP, ScrapeFilter

        self.assertEqual(ScrapeFilter(top_n=30).scan_cap(), 30)
        self.assertEqual(ScrapeFilter(mode=ALL).scan_cap(), ALL_SCAN_CAP)
        self.assertEqual(ScrapeFilter(mode=ALL, max_videos=50).scan_cap(), 50)          # no filter: first 50
        with_filter = ScrapeFilter(mode=ALL, max_videos=50, min_views=10)
        self.assertEqual(with_filter.scan_cap(), ALL_SCAN_CAP)                          # whole profile ...
        self.assertEqual(with_filter.match_cap(), 50)                                   # ... first 50 matching

    def test_apply_top_all_sort_and_kind(self):
        from app.services.scrape_filter import ALL, ScrapeFilter

        rows = [_vid(i, views=i * 100, kind="short" if i % 2 else "video") for i in range(1, 21)]
        top = ScrapeFilter(top_n=5, min_views=300).apply(rows)
        self.assertEqual([v.title for v in top], ["t3", "t4", "t5"])                  # filter inside the first 5
        all_match = ScrapeFilter(mode=ALL, max_videos=3, min_views=1000).apply(rows)
        self.assertEqual([v.title for v in all_match], ["t10", "t11", "t12"])          # first 3 matching
        most = ScrapeFilter(top_n=4, sort="views").apply(rows + [_vid(99, None)])
        self.assertEqual([v.title for v in most], ["t4", "t3", "t2", "t1"])
        mixed = ScrapeFilter(top_n=3).apply(rows)                                     # v1.49.0: no Type filter
        self.assertEqual([v.title for v in mixed], ["t1", "t2", "t3"])
        self.assertEqual(ScrapeFilter().kind, "both")

    def test_dict_roundtrip_summary_and_served_by(self):
        from app.services.scrape_filter import ALL, ScrapeFilter

        flt = ScrapeFilter(mode=ALL, max_videos=200, min_views=10_000, sort="views")
        self.assertEqual(ScrapeFilter.from_dict(flt.to_dict()), flt)
        old = dict(flt.to_dict(), kind="shorts", max_views=5000)                     # v1.48 saved filter
        self.assertEqual(ScrapeFilter.from_dict(old), flt)                            # old keys ignored
        self.assertEqual(ScrapeFilter.from_dict({"min_views": "10K", "top_n": "x"}).min_views, 10_000)
        self.assertEqual(ScrapeFilter.from_dict({"top_n": "x"}).top_n, 30)
        self.assertEqual(ScrapeFilter().summary(), "Top 30")
        self.assertEqual(flt.summary(), "All · ≥10K views · max 200 · most views")
        self.assertTrue(ScrapeFilter(top_n=30).served_by(30, False))
        self.assertFalse(ScrapeFilter(top_n=30).served_by(29, False))
        self.assertTrue(ScrapeFilter(mode=ALL).served_by(5, True))
        self.assertFalse(ScrapeFilter(mode=ALL).served_by(500, False))


class FilterSettingsTests(TempData):
    def test_default_and_per_asset_override(self):
        from app.services import scrape_filter as sf

        self.assertEqual(sf.default_filter(), sf.DEFAULT_FILTER)
        self.assertTrue(sf.per_asset_enabled())
        sf.save_default_filter(sf.ScrapeFilter(top_n=50))
        self.assertEqual(sf.filter_for_asset("Hair Asset").top_n, 50)
        sf.set_asset_filter("Hair Asset", sf.ScrapeFilter(mode=sf.ALL, min_views=500))
        self.assertEqual(sf.filter_for_asset("hair  asset").mode, sf.ALL)          # name compare is loose
        sf.set_per_asset_enabled(False)
        self.assertTrue(sf.per_asset_enabled())                                      # v1.49.0: always on
        self.assertEqual(sf.filter_for_asset("Hair Asset").mode, sf.ALL)
        sf.set_asset_filter("Hair Asset", None)
        self.assertEqual(sf.filter_for_asset("Hair Asset").mode, sf.TOP)


# --------------------------------------------------------------------------- Clipro listings (fake yt-dlp)
class FakeYDL:
    """yt-dlp stand-in: ``pages`` maps a URL to an info dict or an exception; counts every call."""

    pages: dict = {}
    calls: list = []
    details: dict = {}
    detail_calls: list = []

    def __init__(self, opts):
        self.opts = opts
        self.cookiejar = mock.Mock()

    def __enter__(self):
        return self

    def __exit__(self, *_a):
        return False

    def close(self):
        pass

    def extract_info(self, url, download=False, process=True):
        if self.opts.get("extract_flat") is False:
            type(self).detail_calls.append(url)
            return type(self).details.get(url, {})
        type(self).calls.append(url)
        page = type(self).pages.get(url)
        if isinstance(page, Exception):
            raise page
        if callable(page):
            return page()
        return page


def _yt_entries(prefix, count, views=1000, shorts=False):
    rows = []
    for index in range(count):
        vid = f"{prefix}{index:0{11 - len(prefix)}d}"
        url = f"https://www.youtube.com/shorts/{vid}" if shorts else f"https://www.youtube.com/watch?v={vid}"
        rows.append({"id": vid, "url": url, "title": f"{prefix} {index}", "view_count": views + index})
    return rows


class ListingTests(TempData):
    def setUp(self):
        super().setUp()
        FakeYDL.pages, FakeYDL.calls, FakeYDL.details, FakeYDL.detail_calls = {}, [], {}, []
        self.cookies = mock.patch("app.services.video_media.platform_cookies", return_value=[])
        self.cookies.start()
        self.addCleanup(self.cookies.stop)

    def test_youtube_walks_tabs_videos_shorts_live_in_order(self):
        from app.services import online_videos as ov
        from app.services.scrape_filter import ScrapeFilter

        FakeYDL.pages["https://www.youtube.com/@nasa/videos"] = {"entries": _yt_entries("V", 3)}
        FakeYDL.pages["https://www.youtube.com/@nasa/shorts"] = {"entries": _yt_entries("S", 2, shorts=True)}
        FakeYDL.pages["https://www.youtube.com/@nasa/streams"] = {"entries": _yt_entries("L", 1)}
        stats = ov._Stats()
        videos, error = ov.scrape_youtube("https://www.youtube.com/@nasa/featured", "@nasa", ScrapeFilter(top_n=30),
                                          stats, ydl_class=FakeYDL)
        self.assertEqual(error, "")
        self.assertEqual([v.kind for v in videos], ["video"] * 3 + ["short"] * 2 + ["live"])
        self.assertTrue(stats.complete)
        self.assertEqual(stats.found, 6)
        self.assertIsNone(videos[0].likes)                                   # YouTube flat: no likes
        FakeYDL.calls.clear()
        top = ov._Stats()
        videos, _ = ov.scrape_youtube("https://www.youtube.com/@nasa", "@nasa", ScrapeFilter(top_n=2), top,
                                      ydl_class=FakeYDL)
        self.assertEqual(len(videos), 2)
        self.assertFalse(top.complete)                                      # stopped at Top 2 ...
        self.assertEqual(FakeYDL.calls, ["https://www.youtube.com/@nasa/videos"])   # ... Shorts never opened
        FakeYDL.pages["https://www.youtube.com/@nasa/streams"] = RuntimeError("This channel does not have a streams tab")
        videos, error = ov.scrape_youtube("https://www.youtube.com/@nasa", "@nasa", ScrapeFilter(), ov._Stats(),
                                          ydl_class=FakeYDL)
        self.assertEqual((len(videos), error), (5, ""))                      # a missing tab is skipped

    def test_youtube_walk_nested_playlists_and_flat_tab_entries(self):
        from app.services import online_videos as ov

        FakeYDL.pages["https://www.youtube.com/@nasa/shorts"] = {"entries": _yt_entries("S", 2, shorts=True)}
        home = {"entries": [
            {"_type": "playlist", "title": "NASA - Videos", "entries": _yt_entries("V", 2)},
            {"_type": "url", "url": "https://www.youtube.com/@nasa/shorts"},
            {"_type": "playlist", "title": "NASA - Live", "entries": _yt_entries("L", 1)},
        ]}
        rows = list(ov._youtube_walk(FakeYDL({}), home))
        self.assertEqual([tab for tab, _entry in rows], ["video", "video", "short", "short", "live"])

    def test_old_saved_type_shorts_is_ignored(self):
        from app.services import online_videos as ov
        from app.services.scrape_filter import ScrapeFilter

        FakeYDL.pages["https://www.youtube.com/@nasa/videos"] = {"entries": _yt_entries("V", 2)}
        FakeYDL.pages["https://www.youtube.com/@nasa/shorts"] = {"entries": _yt_entries("S", 4, shorts=True)}
        flt = ScrapeFilter.from_dict({"kind": "shorts"})                  # v1.49.0: Type removed
        videos, _ = ov.scrape_youtube("https://www.youtube.com/@nasa", "@nasa", flt, ov._Stats(), ydl_class=FakeYDL)
        self.assertEqual(FakeYDL.calls[:2], ["https://www.youtube.com/@nasa/videos",
                                             "https://www.youtube.com/@nasa/shorts"])
        self.assertEqual({v.kind for v in videos}, {"video", "short"})

    def test_all_with_filter_stops_at_match_cap(self):
        from app.services import online_videos as ov
        from app.services.scrape_filter import ALL, ScrapeFilter

        entries = _yt_entries("V", 50, views=0)
        for index, entry in enumerate(entries):
            entry["view_count"] = 5000 if index % 5 == 0 else 10
        FakeYDL.pages["https://www.youtube.com/@x/videos"] = {"entries": entries}
        stats = ov._Stats()
        flt = ScrapeFilter(mode=ALL, max_videos=3, min_views=1000)
        listed, _ = ov.scrape_youtube("https://www.youtube.com/@x", "@x", flt, stats, ydl_class=FakeYDL)
        self.assertEqual(stats.matched, 3)
        self.assertEqual(len(listed), 11)                     # matches at 0, 5, 10 -> stop after the 11th listed
        self.assertEqual(len(flt.apply(listed)), 3)

    def test_tiktok_retries_empty_listing_with_backoff(self):
        from app.services import online_videos as ov
        from app.services.scrape_filter import ScrapeFilter

        url = "https://www.tiktok.com/@nasa"
        answers = iter([{"entries": []}, {"entries": [{"id": "7300000000000000001", "view_count": 50}]}])
        FakeYDL.pages[url] = lambda: next(answers)
        sleeps = []
        stats = ov._Stats()
        videos, error = ov.scrape_tiktok(url, "@nasa", ScrapeFilter(), stats, ydl_class=FakeYDL, sleep=sleeps.append)
        self.assertEqual(error, "")
        self.assertEqual(sleeps, [2])                                       # 2 s before the 2nd try
        self.assertEqual(videos[0].url, "https://www.tiktok.com/@nasa/video/7300000000000000001")
        FakeYDL.pages[url] = {"entries": []}
        sleeps.clear()
        videos, error = ov.scrape_tiktok(url, "@nasa", ScrapeFilter(), ov._Stats(), ydl_class=FakeYDL,
                                         sleep=sleeps.append)
        self.assertEqual((videos, sleeps), ([], [2, 4]))                    # 3 tries: 2 s, 4 s
        self.assertIn("3 tries", error)
        FakeYDL.pages[url] = RuntimeError("ERROR: Your IP address is blocked from accessing this post")
        sleeps.clear()
        _videos, error = ov.scrape_tiktok(url, "@nasa", ScrapeFilter(), ov._Stats(), ydl_class=FakeYDL,
                                          sleep=sleeps.append)
        self.assertEqual(sleeps, [])                                         # a block is not retried
        self.assertIn("IP blocked", error)

    def test_tiktok_count_lookup_only_when_the_filter_needs_it(self):
        from app.services import online_videos as ov
        from app.services.scrape_filter import ScrapeFilter

        url = "https://www.tiktok.com/@nasa"
        FakeYDL.pages[url] = {"entries": [{"id": "1", "view_count": 9000}, {"id": "2"}, {"id": "3"}]}
        FakeYDL.details = {"https://www.tiktok.com/@nasa/video/2": {"view_count": 50, "like_count": 1},
                           "https://www.tiktok.com/@nasa/video/3": {}}
        ov.scrape_tiktok(url, "@nasa", ScrapeFilter(), ov._Stats(), ydl_class=FakeYDL, sleep=lambda _s: None)
        self.assertEqual(FakeYDL.detail_calls, [])                           # no filter -> no per-video lookup
        flt = ScrapeFilter(min_views=1000)
        stats = ov._Stats()
        listed, _ = ov.scrape_tiktok(url, "@nasa", flt, stats, ydl_class=FakeYDL, sleep=lambda _s: None)
        self.assertEqual(len(FakeYDL.detail_calls), 2)
        self.assertEqual([v.video_id for v in flt.apply(listed)], ["1", "3"])   # 2 too low, 3 unknown = kept

    def test_store_full_scrape_then_filters_need_no_new_scrape(self):
        from app.services import online_videos as ov
        from app.services.scrape_filter import ALL, ScrapeFilter

        FakeYDL.pages["https://www.youtube.com/@nasa/videos"] = {"entries": _yt_entries("V", 40, views=100)}
        target = ov.OnlineTarget("@nasa", "youtube", "https://www.youtube.com/@nasa")
        videos_only = ScrapeFilter()
        full = ov.scrape_creator(target, videos_only, full=True, ydl_class=FakeYDL)
        self.assertTrue(full.ok and full.complete and full.full)
        self.assertEqual(len(full.videos), 30)                              # shown = the Top 30 of the stored 40
        calls = len(FakeYDL.calls)
        every = ov.scrape_creator(target, ScrapeFilter(mode=ALL, min_views=120), ydl_class=FakeYDL)
        self.assertEqual(len(FakeYDL.calls), calls)                         # served from online_scrape.db
        self.assertEqual(every.source, "stored")
        self.assertEqual(len(every.videos), 20)
        from app.storage.online_store import online_store, target_key

        runs = online_store().runs(target_key("youtube", target.url, "both"))
        self.assertEqual([(r["mode"], r["status"], r["complete"]) for r in runs], [("full", "done", 1)])

    def test_stop_keeps_what_was_found(self):
        from app.services import online_videos as ov
        from app.services.scrape_filter import ALL, ScrapeFilter

        FakeYDL.pages["https://www.youtube.com/@nasa/videos"] = {"entries": _yt_entries("V", 40)}
        seen = []

        def progress(found, *_rest):
            seen.append(found)

        result = ov.scrape_creator(ov.OnlineTarget("@nasa", "youtube", "https://www.youtube.com/@nasa"),
                                   ScrapeFilter(mode=ALL), progress=progress,
                                   cancel=lambda: len(seen) >= 5, ydl_class=FakeYDL)
        self.assertTrue(result.stopped)
        self.assertTrue(result.ok)
        self.assertEqual(len(result.videos), 5)
        self.assertFalse(result.complete)


# --------------------------------------------------------------------------- controller
class ControllerTests(TempData):
    def setUp(self):
        super().setUp()
        self.app = _app()

    def test_filter_progress_full_scrape_and_stop(self):
        from app.services import online_videos as ov
        from app.services import scrape_filter as sf
        from app.services.online_queue import OnlineVideosController

        gate = threading.Event()
        calls = []

        def fetcher(target, flt=None, full=False, force=False, progress=None, cancel=None):
            calls.append((target.handle, flt.summary(), full))
            for index in range(1, 6):
                progress(index, 0, index, 0 if full else flt.top_n)
                if full and not gate.wait(0.02) and cancel.is_set():
                    return ov.OnlineResult(target.handle, target.platform, target.url, [_vid(1)],
                                           fetched_at=time.time(), stopped=True, found=index)
            return ov.OnlineResult(target.handle, target.platform, target.url, [_vid(i) for i in range(3)],
                                   fetched_at=time.time(), found=5, complete=full)

        controller = OnlineVideosController(fetcher=fetcher)
        current = {"flt": sf.ScrapeFilter(top_n=10)}
        controller.filter_for = lambda _h: current["flt"]
        target = ov.OnlineTarget("@nasa", "youtube", "https://www.youtube.com/@nasa")
        self.assertEqual(controller.status("@nasa")["state"], "not_scraped")
        controller.request([target])
        controller.wait(3000)
        self.assertEqual(calls[0], ("@nasa", "Top 10", False))
        self.assertEqual(controller.status("@nasa")["state"], "scraped")
        controller.request([target])
        self.assertEqual(len(calls), 1)                                     # same filter: fresh
        current["flt"] = sf.ScrapeFilter(top_n=20)
        controller.request([target])
        controller.wait(3000)
        self.assertEqual(calls[-1][1], "Top 20")                            # new filter -> asked again
        self.assertTrue(controller.full_scrape(target))
        self.assertEqual(controller.status("@nasa")["state"], "scraping")
        self.assertTrue(controller.status("@nasa")["full"])
        self.assertTrue(controller.batch_summary()["full"])
        time.sleep(0.05)
        self.assertEqual(controller.stop(), 1)
        controller.wait(3000)
        status = controller.status("@nasa")
        self.assertEqual(status["state"], "stopped")
        self.assertEqual(status["count"], 1)
        controller.shutdown(500)

    def test_old_style_fetcher_still_works(self):
        from app.services import online_videos as ov
        from app.services.online_queue import OnlineVideosController

        controller = OnlineVideosController(fetcher=lambda target: ov.OnlineResult(
            target.handle, target.platform, target.url, [_vid(1)], fetched_at=time.time()))
        controller.request([ov.OnlineTarget("@a", "youtube", "https://www.youtube.com/@a")])
        controller.wait(3000)
        self.assertEqual(controller.status("@a")["count"], 1)
        controller.shutdown(500)


# --------------------------------------------------------------------------- Video Manager page (mock_1 / mock_2)
ASSET = "Hair Asset"
CREATORS = {"@hairdoc": ("YouTube", "https://www.youtube.com/@hairdoc"),
            "@baldnomore": ("TikTok", "https://www.tiktok.com/@baldnomore")}


class PageTests(TempData):
    def setUp(self):
        super().setUp()
        self.app = _app()
        from app.data.sample_data import Creator
        from app.storage.creator_store import creator_store
        from app.storage.library_store import AssetRecord, library_store

        for handle, (platform, url) in CREATORS.items():
            creator_store().add(Creator(username=handle, niche="Hair Care", followers="1K", views="1K", videos=0,
                                        pending=0, avatar=1, platform=platform, profile_url=url, source="manual"))
        library_store().add_asset(AssetRecord(name=ASSET, platform="YouTube", linked_creators=", ".join(CREATORS)))
        self.calls = []
        self.errors = {"@baldnomore": "the platform blocked this connection (IP blocked)"}
        self.widgets = []

    def tearDown(self):
        for widget in self.widgets:
            widget.online.shutdown(1000)
            widget.close()
            widget.deleteLater()
        self.app.processEvents()

    def fetcher(self, target, flt=None, full=False, force=False, progress=None, cancel=None):
        from app.services import online_videos as ov

        self.calls.append((target.handle, flt.summary(), full))
        if target.handle in self.errors and not full:
            return ov.OnlineResult(target.handle, target.platform, target.url, error=self.errors[target.handle],
                                   fetched_at=time.time())
        count = 8 if full else min(flt.top_n, 4)
        rows = [_vid(i, views=100 * i) for i in range(count)]
        if target.platform == "tiktok":
            rows = [ov.OnlineVideo("tiktok", str(7300 + i), f"https://www.tiktok.com/@baldnomore/video/{7300 + i}")
                    for i in range(count)]
        return ov.OnlineResult(target.handle, target.platform, target.url, flt.apply(rows), fetched_at=time.time(),
                               found=count, complete=full)

    def _page(self):
        from app.pages.videos import VideosPage

        page = VideosPage()
        page.online.fetcher = self.fetcher
        page.online.enabled = True
        page.resize(1500, 900)
        page.show()
        self.widgets.append(page)
        page.set_asset(ASSET)
        page.flush_online()
        return page

    def test_chip_popover_apply_and_save_default(self):
        from app.services import scrape_filter as sf

        page = self._page()
        self.assertFalse(page.online_strip.isHidden())
        self.assertIn("Scrape: Top 30", page.scrape_chip.text())
        page.open_scrape_filter()
        self.app.processEvents()
        self.assertTrue(page.scrape_popover.isVisible())
        page.scrape_popover.form.fields["min_views"].setText("200")
        page.scrape_popover.form.mode.top_field.setText("3")
        page.scrape_popover.apply_button.click()
        page.flush_online()
        self.assertFalse(page.scrape_popover.isVisible())
        self.assertEqual(sf.asset_override(ASSET).min_views, 200)            # per-asset override (default on)
        self.assertIn("Top 3 · ≥200 views", page.scrape_chip.text())
        self.assertIn(("@hairdoc", "Top 3 · ≥200 views", False), self.calls)
        hairdoc = [v for v in page.online_videos if v.username == "@hairdoc"]
        self.assertEqual(len(hairdoc), 1)                                    # views 0/100/200 -> only 200 kept
        page.open_scrape_filter()
        page.scrape_popover.form.mode.set_mode(sf.ALL)
        page.scrape_popover.form.fields["min_views"].setText("")
        page.scrape_popover.default_button.click()
        page.flush_online()
        self.assertEqual(sf.default_filter().mode, sf.ALL)
        self.assertIsNone(sf.asset_override(ASSET))
        self.assertIn("Scrape: All", page.scrape_chip.text())

    def test_dropdown_status_full_scrape_retry_and_footer(self):
        page = self._page()
        creator = page.filter_combos["creator"]
        self.assertEqual(creator.scrape_text("@hairdoc"), "4 scraped")
        self.assertEqual(creator.scrape_text("@baldnomore"), "failed")
        creator.showPopup()
        self.app.processEvents()
        self.assertGreaterEqual(creator.popup.width(), 540)
        creator.popup.list.viewport().grab()                                # paints status + buttons
        # a click on the Full scrape button starts it and does NOT untick the row
        from PySide6.QtCore import QEvent, QPointF, QRectF, Qt
        from PySide6.QtGui import QMouseEvent
        from app.widgets.creator_filter import CreatorFilterDelegate

        item = creator.popup.item_for("@hairdoc")
        rect = QRectF(creator.popup.list.visualItemRect(item)).adjusted(2, 1, -2, -1)
        _status, _retry, button = CreatorFilterDelegate.scrape_rects(rect)
        before = creator.effective_selection()
        gate = threading.Event()
        original = self.fetcher

        def slow(target, **kwargs):
            if kwargs.get("full"):
                for index in range(1, 4):
                    kwargs["progress"](index, 0, index, 0)
                gate.wait(5)
            return original(target, **kwargs)

        page.online.fetcher = slow
        for kind in (QEvent.Type.MouseButtonPress, QEvent.Type.MouseButtonRelease):
            event = QMouseEvent(kind, button.center(), button.center(), Qt.MouseButton.LeftButton,
                                Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
            self.app.sendEvent(creator.popup.list.viewport(), event)
        self.assertEqual(creator.effective_selection(), before)
        deadline = time.monotonic() + 3
        while creator.scrape_text("@hairdoc") != "scraping 3" and time.monotonic() < deadline:
            self.app.processEvents()
            time.sleep(0.01)
        self.assertEqual(creator.scrape_text("@hairdoc"), "scraping 3")
        self.assertTrue(creator.popup.footer.isVisibleTo(creator.popup))
        self.assertIn("Full scrape", creator.popup.footer_label.text())
        self.assertIn("1 of 1 creator", creator.popup.footer_label.text())
        creator.popup.list.viewport().grab()
        gate.set()
        page.flush_online()
        self.assertEqual(creator.scrape_text("@hairdoc"), "8 scraped")
        self.assertTrue(creator.popup.footer.isHidden())
        # Retry on the failed row
        self.errors.clear()
        page.online.fetcher = self.fetcher
        item = creator.popup.item_for("@baldnomore")
        rect = QRectF(creator.popup.list.visualItemRect(item)).adjusted(2, 1, -2, -1)
        _status, retry, _button = CreatorFilterDelegate.scrape_rects(rect)
        self.assertEqual(creator.popup._scrape_hit(retry.center().toPoint()), ("retry", "@baldnomore"))
        creator.retryRequested.emit("@baldnomore")
        page.flush_online()
        self.assertEqual(creator.scrape_text("@baldnomore"), "4 scraped")
        creator.popup.hide()

    def test_stop_button_stops_running_scrapes(self):
        page = self._page()
        gate = threading.Event()

        def blocked(target, flt=None, full=False, force=False, progress=None, cancel=None):
            from app.services import online_videos as ov

            progress(2, 0, 2, 0)
            while not cancel.is_set() and not gate.is_set():
                time.sleep(0.01)
            return ov.OnlineResult(target.handle, target.platform, target.url, [_vid(1), _vid(2)],
                                   fetched_at=time.time(), stopped=True, found=2)

        page.online.fetcher = blocked
        page.full_scrape("@hairdoc")
        creator = page.filter_combos["creator"]
        creator.showPopup()
        self.app.processEvents()
        creator.popup.stop_button.click()
        page.flush_online()
        gate.set()
        self.assertEqual(creator.scrape_text("@hairdoc"), "2 kept · stopped")
        creator.popup.hide()


# --------------------------------------------------------------------------- Settings > Download (v1.48.1: the v1.47
# Scraping tab content moved into the Download tab; the Cookies status card is gone)
class SettingsScrapingTests(TempData):
    def test_scraping_sections_live_in_the_download_tab(self):
        _app()
        from app.pages.settings import SettingsPage
        from app.services import download_settings as ds
        from app.services import scrape_filter as sf

        page = SettingsPage()
        self.assertNotIn("Scraping", page.settings_tabs)
        self.assertFalse(page.download_panel.isVisibleTo(page))
        page.settings_tabs["Download"].click()
        self.assertTrue(page.download_panel.isVisibleTo(page))
        self.assertTrue(page.platform_section.isHidden())
        card = page.downloads_card
        self.assertEqual(card.parallel_slider.maximum(), 8)
        self.assertEqual(card.parallel_spin.value(), ds.DEFAULT_PARALLEL)
        self.assertEqual(ds.DEFAULT_PARALLEL, 3)
        card.parallel_spin.setValue(6)
        self.assertEqual(ds.parallel_downloads(), 6)
        self.assertEqual(card.parallel_slider.value(), 6)
        self.assertEqual(card.parallel_spin.text(), "6")
        card.parallel_slider.setValue(4)
        self.assertEqual((card.parallel_spin.text(), ds.parallel_downloads()), ("4", 4))
        filt = page.scrape_filter_card
        filt.form.fields["min_views"].setText("5K")
        self.assertFalse(hasattr(page, "override_card"))                     # v1.49.0: card removed, always on
        filt.save_button.click()
        self.assertEqual(sf.default_filter().min_views, 5000)
        self.assertEqual(filt.saved_label.text(), "Saved")
        page.show_settings_tab("Scraping")                                   # old name -> Download
        self.assertTrue(page.settings_tabs["Download"].isChecked())
        page.resize(1500, 900)
        page.grab()

    def test_cookie_state_reads_saved_status_only(self):
        from app.widgets import scrape_settings_ui as ui

        with mock.patch("app.services.platform_sessions.has_cookies", return_value=True), \
                mock.patch("app.services.platform_sessions.stored_result",
                           return_value=mock.Mock(status="alive")):
            self.assertEqual(ui.cookie_state("youtube"), ("Connected", "ok"))
        with mock.patch("app.services.platform_sessions.has_cookies", return_value=True), \
                mock.patch("app.services.platform_sessions.stored_result",
                           return_value=mock.Mock(status="expired")):
            self.assertEqual(ui.cookie_state("facebook"), ("Login needed", "bad"))


# --------------------------------------------------------------------------- Quick Link (mock_5)
class QuickLinkServiceTests(TempData):
    def test_parse_clipboard(self):
        from app.services.quick_link import parse_clipboard, short_clip

        for text, platform in (("https://www.instagram.com/somebarber/", "instagram"),
                               ("check this tiktok.com/@nasa please", "tiktok"),
                               ("https://www.youtube.com/@NASA", "youtube"),
                               ("https://www.facebook.com/NASA", "facebook")):
            link, error = parse_clipboard(text)
            self.assertEqual((link.platform, error), (platform, ""), text)
        self.assertIsNone(parse_clipboard("")[0])
        self.assertIn("No creator profile link", parse_clipboard("https://www.youtube.com/watch?v=abc")[1])
        self.assertIn("No creator profile link", parse_clipboard("hello world")[1])
        self.assertEqual(short_clip("https://www.instagram.com/somebarber"), "instagram.com/somebarber")

    def test_adds_once_then_reuses(self):
        from app.services.quick_link import quick_link
        from app.storage.creator_store import creator_store

        first = quick_link("https://www.instagram.com/SomeBarber/")
        self.assertTrue(first.ok and first.added)
        self.assertEqual(first.handle, "@somebarber")
        self.assertEqual(first.message, "Linked @somebarber · added to Creators")
        saved = creator_store().find_duplicate("Instagram", "somebarber")
        self.assertEqual((saved.platform, saved.profile_url), ("Instagram", "https://www.instagram.com/somebarber/"))
        again = quick_link("instagram.com/somebarber", linked_handles=())
        self.assertEqual((again.added, again.message), (False, "Linked @somebarber · already in Creators"))
        linked = quick_link("instagram.com/somebarber", linked_handles=("@SomeBarber",))
        self.assertIn("already linked", linked.message)
        self.assertEqual(creator_store().count(), 1)


class QuickLinkPageTests(TempData):
    def setUp(self):
        super().setUp()
        self.app = _app()
        from app.storage.library_store import AssetRecord, library_store

        self.store = library_store()
        self.record = self.store.add_asset(AssetRecord(name="Could You Survive History?", platform="YouTube",
                                                       handle="@couldyousurvivehistorytv", page_type="Channel"))
        self.patch = mock.patch("app.pages.assets.QMessageBox")
        self.patch.start()
        self.addCleanup(self.patch.stop)

    def test_quick_link_adds_links_refreshes_and_toasts(self):
        from app.pages.assets import AssetsPage
        from app.services.asset_import import STORE_ID_OFFSET
        from app.storage.creator_store import creator_store

        page = AssetsPage(store=self.store)
        page.resize(1600, 1000)
        page.show()
        ident = STORE_ID_OFFSET + self.record.id
        page.select_asset(ident)
        self.app.processEvents()
        added = []
        page.creatorAdded.connect(added.append)
        self.assertFalse(page.details.quick_link_button.isHidden())
        self.assertEqual(page.details.quick_link_button.text().strip(), "Quick Link")
        result = page.quick_link(ident, "https://www.instagram.com/somebarber")
        self.assertTrue(result.ok)
        self.assertEqual(added, ["@somebarber"])
        self.assertEqual(page._asset(ident).creators, ("@somebarber",))
        self.assertEqual(page.details.creators_title.text(), "Linked Creators (1)")
        self.assertIn("somebarber", self.store.get_asset(self.record.id).linked_creators)
        self.assertTrue(page.quick_toast.isVisible())
        self.assertEqual(page.quick_toast.label.text(), "Linked @somebarber · added to Creators")
        self.assertIsNotNone(creator_store().find_duplicate("Instagram", "somebarber"))
        bad = page.quick_link(ident, "not a link")
        self.assertFalse(bad.ok)
        self.assertEqual(page.quick_toast.kind, "error")
        self.assertEqual(page._asset(ident).creators, ("@somebarber",))
        from PySide6.QtWidgets import QApplication

        QApplication.clipboard().setText("https://www.tiktok.com/@nasa")
        page.details.quick_link_button.click()
        self.app.processEvents()
        self.assertEqual(page._asset(ident).creators, ("@somebarber", "@nasa"))
        page.grab()
        page.close()


if __name__ == "__main__":
    unittest.main()
