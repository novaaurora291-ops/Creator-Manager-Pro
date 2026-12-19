"""Tests for v1.56.0 "Clipro parity scraping" (owner: copy Clipro's logic exactly).

- YouTube: a tab URL (/shorts, /videos, /streams) lists ONLY that tab (Clipro reads the URL as given); a channel URL
  keeps the Videos -> Shorts -> Live walk.
- TikTok: photo / slideshow posts are skipped in the listing (never counted against Top N) and refused by the
  downloader (audio-only result = skipped, file removed, never a success); comments carried like Clipro.
- Instagram / Facebook: the scroll stops once Max N matching videos (known counts) are found; Instagram reels without
  views / likes in the scroll payload are read from media/info (Clipro fetch_counts_for); Facebook comments carried;
  a Facebook /reels/ URL never falls back to the Videos tab, a /videos/ URL opens the Videos tab.
- Download quality: Clipro's per-resolution format strings for TikTok / Instagram / Facebook, Facebook non-H.264
  re-encoded like Clipro's ensure_h264.

Fake pages / fake yt-dlp only: no browser, no network. Own temp dirs, removed after the module.
"""

import os as _cmp_os  # v1.56.1: cmp_* temp folders of this module are removed when the tests end
import sys as _cmp_sys
_cmp_sys.path.insert(0, _cmp_os.path.dirname(_cmp_os.path.abspath(__file__)))
import _temp_cleanup  # noqa: E402,F401
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

_TEMP = tempfile.TemporaryDirectory(prefix="cmp_v168_")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
if not os.environ.get("CMP_DATA_DIR"):
    os.environ["CMP_DATA_DIR"] = _TEMP.name
os.environ.setdefault("CMP_OFFLINE_MEDIA", "1")
os.environ.setdefault("CMP_NO_YTDLP_UPDATE", "1")

from app.services import download_queue, downloader  # noqa: E402
from app.services import online_videos as ov  # noqa: E402
from app.services import profile_scrape as ps  # noqa: E402
from app.services.scrape_filter import ALL, ScrapeFilter  # noqa: E402


def tearDownModule():  # noqa: N802
    _TEMP.cleanup()


class FakeYdl:
    """yt-dlp stand-in: ``pages`` maps a URL to its listing dict; records the URLs asked for."""
    asked: list = []
    pages: dict = {}

    def __init__(self, params=None):
        self.params = dict(params or {})
        self.cookiejar = mock.Mock()

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def extract_info(self, url, download=False, process=True):  # noqa: ARG002
        FakeYdl.asked.append(url)
        if url not in FakeYdl.pages:
            raise RuntimeError("This channel does not have a shorts tab")
        return FakeYdl.pages[url]


def _yt(ids, shorts=False):
    return {"entries": [{"id": i, "url": (f"https://www.youtube.com/shorts/{i}" if shorts else
                                          f"https://www.youtube.com/watch?v={i}"), "title": i, "view_count": 1000}
                        for i in ids]}


class YouTubeTabTests(unittest.TestCase):
    def test_tab_urls(self):
        f = ov.youtube_scrape_urls
        self.assertEqual(f("https://www.youtube.com/@NASA/shorts", "both"), ["https://www.youtube.com/@NASA/shorts"])
        self.assertEqual(f("https://www.youtube.com/@NASA/shorts/?si=1", "both"),
                         ["https://www.youtube.com/@NASA/shorts"])
        self.assertEqual(f("https://www.youtube.com/@NASA/videos", "both"), ["https://www.youtube.com/@NASA/videos"])
        self.assertEqual(f("https://www.youtube.com/@NASA/live", "both"), ["https://www.youtube.com/@NASA/streams"])
        self.assertEqual(f("https://www.youtube.com/@NASA", "both"),
                         ["https://www.youtube.com/@NASA/videos", "https://www.youtube.com/@NASA/shorts",
                          "https://www.youtube.com/@NASA/streams"])
        self.assertEqual(ov.youtube_url_tab("https://www.youtube.com/watch?v=abcdefghijk"), "")

    def test_shorts_url_reads_only_shorts(self):
        short_ids = [f"s{n:010d}" for n in range(5)]
        FakeYdl.asked = []
        FakeYdl.pages = {"https://www.youtube.com/@NASA/videos": _yt([f"v{n:010d}" for n in range(5)]),
                         "https://www.youtube.com/@NASA/shorts": _yt(short_ids, shorts=True)}
        stats = ov._Stats()
        listed, error = ov.scrape_youtube("https://www.youtube.com/@NASA/shorts", "@NASA", ScrapeFilter(top_n=30),
                                          stats, ydl_class=FakeYdl, cookies=[])
        self.assertEqual(error, "")
        self.assertEqual([v.video_id for v in listed], short_ids)
        self.assertTrue(all(v.kind == "short" and "/shorts/" in v.url for v in listed))
        self.assertEqual(FakeYdl.asked, ["https://www.youtube.com/@NASA/shorts"])


def _tt_entry(vid, photo=False, views=100, comments=3):
    thumbs = [{"id": "cover", "url": "c"}, {"id": "originCover", "url": "o"}]
    if not photo:
        thumbs.insert(1, {"id": "dynamicCover", "url": "d"})
    return {"id": vid, "url": f"https://www.tiktok.com/@nasa/video/{vid}", "title": vid, "view_count": views,
            "like_count": 5, "comment_count": comments, "thumbnails": thumbs}


class TikTokPhotoTests(unittest.TestCase):
    def test_photo_entry_detection(self):
        self.assertTrue(ov.is_tiktok_photo_entry(_tt_entry("1", photo=True)))
        self.assertFalse(ov.is_tiktok_photo_entry(_tt_entry("2")))
        self.assertFalse(ov.is_tiktok_photo_entry({"id": "3"}))           # unknown = kept
        self.assertIsNone(ov.entry_to_video(_tt_entry("1", photo=True), "tiktok", "@nasa"))
        video = ov.entry_to_video(_tt_entry("2", comments=7), "tiktok", "@nasa")
        self.assertEqual((video.views, video.likes, video.comments), (100, 5, 7))

    def test_photo_posts_not_counted_in_top_n(self):
        entries = [_tt_entry(str(n), photo=n in (1, 3)) for n in range(8)]
        stats = ov._Stats()
        listed = ov._scan(iter(entries), "tiktok", "@nasa", ScrapeFilter(top_n=4), stats)
        self.assertEqual([v.video_id for v in listed], ["0", "2", "4", "5"])
        self.assertEqual(stats.found, 4)

    def test_scrolled_videos_keep_comments(self):
        videos = ov._scrolled_videos("facebook", [{"id": "9", "url": "https://www.facebook.com/reel/9/", "views": 10,
                                                   "likes": 2, "comments": 4}])
        self.assertEqual(videos[0].comments, 4)


class _Mouse:
    def __init__(self, page):
        self.page = page

    def wheel(self, *_):
        self.page.scrolls += 1


class _Anchor:
    def __init__(self, href):
        self.href = href

    def get_attribute(self, _name):
        return self.href


class _Resp:
    def __init__(self, url, payload):
        self.url = url
        self.payload = payload

    def json(self):
        return self.payload


class IgPage:
    """A reels grid of ``total`` posts, 12 more per scroll; every visible post's counts arrive with the payload."""

    def __init__(self, total, views_of, fill=None, with_counts=True):
        self.total, self.views_of, self.fill, self.with_counts = total, views_of, fill or {}, with_counts
        self.scrolls = 0
        self.handlers = []
        self.mouse = _Mouse(self)
        self.url = ""
        self.evaluated = []

    def code(self, n):
        return f"C{n:010d}"

    def visible(self):
        return min(self.total, 12 * (self.scrolls + 1))

    def on(self, event, callback):
        if event == "response":
            self.handlers.append(callback)

    def goto(self, url, **_kw):
        self.url = url

    def wait_for_timeout(self, _ms):
        if not self.with_counts:
            return
        items = [{"media": {"code": self.code(n), "play_count": self.views_of(n), "like_count": 10, "media_type": 2}}
                 for n in range(self.visible())]
        for handler in self.handlers:
            handler(_Resp("https://www.instagram.com/graphql/query", {"items": items}))

    def query_selector(self, _selector):
        return None

    def query_selector_all(self, selector):
        if selector.startswith("script"):
            return []
        return [_Anchor(f"/nasa/reel/{self.code(n)}/") for n in range(self.visible())]

    def evaluate(self, script, args=None):
        if "scrollHeight" in script:
            return 1000 * self.visible()
        if "media/" in script:
            self.evaluated.append(list(args[0]))
            return {"results": {pk: self.fill.get(pk) for pk in args[0]}, "blocked": False}
        return None


class InstagramParityTests(unittest.TestCase):
    def test_match_cap_stops_the_scroll(self):
        page = IgPage(240, lambda n: 5_000_000 if n % 2 == 0 else 10)
        flt = ScrapeFilter(mode=ALL, max_videos=15, min_views=1_000_000)
        items, complete = ps.run_instagram(page, "https://www.instagram.com/nasa/reels/", 500, wait_ms=0,
                                           match_cap=flt.match_cap(), passes=flt.passes)
        self.assertFalse(complete)
        self.assertLess(page.scrolls, 5)                       # 36 posts read, not 240
        kept = flt.apply(ov._scrolled_videos("instagram", items))
        self.assertEqual(len(kept), 15)

    def test_without_cap_reads_whole_feed(self):
        page = IgPage(48, lambda n: 10)
        items, _complete = ps.run_instagram(page, "https://www.instagram.com/nasa/reels/", 500, wait_ms=0)
        self.assertEqual(len(items), 48)

    def test_missing_counts_read_from_media_info(self):
        page = IgPage(5, lambda n: 1, with_counts=False)
        pks = {str(ps.shortcode_to_media_id(page.code(n))): {"views": 1000 + n, "likes": 50, "comments": 2,
                                                              "is_video": True} for n in range(5)}
        page.fill = pks
        items, _complete = ps.run_instagram(page, "https://www.instagram.com/nasa/reels/", 30, wait_ms=0)
        self.assertEqual([i["views"] for i in items], [1000, 1001, 1002, 1003, 1004])
        self.assertTrue(all(i["likes"] == 50 and i["comments"] == 2 for i in items))
        self.assertEqual(len(page.evaluated), 1)

    def test_shortcode_decode(self):
        self.assertEqual(ps.shortcode_to_media_id("B"), 1)
        self.assertEqual(ps.shortcode_to_media_id("BA"), 64)

    def test_match_counter_ignores_unknown(self):
        enough = ps.match_counter(lambda: [(None, None), (5, None), (1, 1)], 1, ScrapeFilter(min_views=3).passes)
        self.assertTrue(enough())
        enough = ps.match_counter(lambda: [(None, None), (1, 1)], 1, ScrapeFilter(min_views=3).passes)
        self.assertFalse(enough())
        self.assertIsNone(ps.match_counter(lambda: [], 0, None))

    def test_scrape_creator_passes_match_cap(self):
        seen = {}

        def fake_scroll(platform, url, limit, cookies=None, cancel=None, progress=None, match_cap=0, passes=None):
            seen.update(limit=limit, match_cap=match_cap, passes=passes)
            return [ov.OnlineVideo("instagram", "A", "https://www.instagram.com/reel/A/", views=5_000_000)], False, ""

        target = ov.OnlineTarget("@nasa", "instagram", "https://www.instagram.com/nasa/")
        with mock.patch.object(ov, "scroll_profile", fake_scroll):
            ov.scrape_creator(target, ScrapeFilter(mode=ALL, max_videos=15, min_views=1_000_000), use_store=False)
        self.assertEqual((seen["limit"], seen["match_cap"]), (500, 15))
        self.assertIsNotNone(seen["passes"])
        with mock.patch.object(ov, "scroll_profile", fake_scroll):
            ov.scrape_creator(target, ScrapeFilter(top_n=30, min_views=5), use_store=False)
        self.assertEqual((seen["limit"], seen["match_cap"]), (30, 0))


class FacebookTabTests(unittest.TestCase):
    def test_url_tab(self):
        self.assertEqual(ps.facebook_url_tab("https://www.facebook.com/NASA/reels/"), "reels")
        self.assertEqual(ps.facebook_url_tab("https://www.facebook.com/profile.php?id=1&sk=reels_tab"), "reels")
        self.assertEqual(ps.facebook_url_tab("https://www.facebook.com/NASA/videos/"), "videos")
        self.assertEqual(ps.facebook_url_tab("https://www.facebook.com/NASA"), "")

    def _run(self, url, first_items):
        calls = []

        def fake_run(page, tab, cap, cancel=None, progress=None, **_kw):
            calls.append(tab)
            return (first_items if len(calls) == 1 else [{"id": "1"}]), True

        cookies = [{"name": "c_user", "value": "1"}, {"name": "xs", "value": "2"}]
        with mock.patch.object(ps, "open_browser", return_value=(None, None, None, object())), \
                mock.patch.object(ps, "verify_session"), mock.patch.object(ps, "_close"), \
                mock.patch.object(ps, "run_facebook", fake_run):
            items, _ = ps.scrape_facebook(url, 30, cookies)
        return items, calls

    def test_reels_url_has_no_videos_fallback(self):
        items, calls = self._run("https://www.facebook.com/NASA/reels/", [])
        self.assertEqual((items, calls), ([], ["https://www.facebook.com/NASA/reels/"]))

    def test_page_url_falls_back_to_videos(self):
        items, calls = self._run("https://www.facebook.com/NASA", [])
        self.assertEqual(calls, ["https://www.facebook.com/NASA/reels/", "https://www.facebook.com/NASA/videos/"])
        self.assertEqual(len(items), 1)

    def test_videos_url_opens_videos_tab(self):
        _items, calls = self._run("https://www.facebook.com/NASA/videos/", [{"id": "x"}])
        self.assertEqual(calls, ["https://www.facebook.com/NASA/videos/"])


class DownloadParityTests(unittest.TestCase):
    def test_clipro_format_strings(self):
        with mock.patch.object(downloader, "ffmpeg_path", return_value=r"C:\ff\ffmpeg.exe"):
            for platform in ("tiktok", "instagram", "facebook"):
                for res in ("1080", "720", "best"):
                    opts = downloader.build_ydl_opts(platform, "out", resolution=res)
                    self.assertEqual(opts["format"], downloader.CLIPRO_FORMATS[(platform, res)])
                    self.assertNotIn("format_sort", opts)
            youtube = downloader.build_ydl_opts("youtube", "out", resolution="1080")
        self.assertEqual(youtube["format"], "bv*+ba/b")
        self.assertEqual(youtube["format_sort"][0], "res:1080")
        self.assertIn("height<=1080", downloader.clipro_format("facebook", "1080"))
        self.assertTrue(downloader.clipro_format("facebook", "1080").startswith("bestvideo[height<=1080][vcodec^=avc1]"))

    def _fake_ydl(self, folder, ext):
        class Ydl(FakeYdl):
            def extract_info(self, url, download=False, process=True):  # noqa: ARG002
                path = os.path.join(folder, f"tt_123.{ext}")
                Path(path).write_bytes(b"x" * 10)
                return {"id": "123", "requested_downloads": [{"filepath": path}],
                        "vcodec": "none" if ext == "m4a" else "h264", "acodec": "aac"}
        return Ydl

    def test_audio_only_result_is_skipped(self):
        with tempfile.TemporaryDirectory(prefix="cmp_v168_dl_") as folder:
            result = downloader.download_video("https://www.tiktok.com/@nasa/video/123", folder,
                                               ydl_class=self._fake_ydl(folder, "m4a"), cookies=[])
            self.assertFalse(result.ok)
            self.assertTrue(result.skipped)
            self.assertEqual(result.error, downloader.PHOTO_POST_ERROR)
            self.assertEqual(os.listdir(folder), [])
            ok = downloader.download_video("https://www.tiktok.com/@nasa/video/123", folder,
                                           ydl_class=self._fake_ydl(folder, "mp4"), cookies=[])
            self.assertTrue(ok.ok)

    def test_photo_url_refused_without_download(self):
        result = downloader.download_video("https://www.tiktok.com/@nasa/photo/123", "unused", ydl_class=FakeYdl)
        self.assertTrue(result.skipped)
        self.assertFalse(result.ok)

    def test_queue_reports_skipped(self):
        job = download_queue.DownloadJob(1, "https://www.tiktok.com/@nasa/photo/1", "unused")
        result = download_queue.run_job(job, robust=False)
        self.assertFalse(result.ok)
        self.assertTrue(result.skipped)

    def test_audio_only_detection(self):
        self.assertTrue(downloader.is_audio_only("a.m4a"))
        self.assertTrue(downloader.is_audio_only("a.mp4", {"requested_formats": [{"vcodec": "none"}]}))
        self.assertFalse(downloader.is_audio_only("a.mp4", {"requested_formats": [{"vcodec": "avc1"},
                                                                                  {"vcodec": "none"}]}))
        self.assertFalse(downloader.is_audio_only("a.mp4", {}))

    def test_ensure_h264_reencodes_av1(self):
        with tempfile.TemporaryDirectory(prefix="cmp_v168_h264_") as folder:
            path = os.path.join(folder, "fb_1.mp4")
            Path(path).write_bytes(b"av1")
            ran = []

            def fake_run(args, **_kw):
                ran.append(args)
                Path(args[-1]).write_bytes(b"h264")

            with mock.patch.object(downloader, "video_codec", return_value="av1"):
                self.assertEqual(downloader.ensure_h264(path, ffmpeg="ffmpeg.exe", run=fake_run), path)
            self.assertEqual(Path(path).read_bytes(), b"h264")
            self.assertIn("libx264", ran[0])
            self.assertEqual(sorted(os.listdir(folder)), ["fb_1.mp4"])
            with mock.patch.object(downloader, "video_codec", return_value="h264"):
                downloader.ensure_h264(path, ffmpeg="ffmpeg.exe", run=fake_run)
            self.assertEqual(len(ran), 1)


class FacebookProbeTests(unittest.TestCase):
    def test_probe_counts_html_then_text(self):
        found = ps.fb_probe_counts('{"play_count":12345,"reaction_count":{"count":67}}', "9 comments")
        self.assertEqual(found, {"views": 12345, "likes": 67, "comments": 9})
        self.assertEqual(ps.fb_probe_counts("", "1.2K likes · 3.4M views"), {"likes": 1200, "views": 3_400_000})
        self.assertEqual(ps.fb_bare_count("1.2M"), 1_200_000)
        self.assertIsNone(ps.fb_bare_count("Reel tile preview"))

    def test_likes_from_rail_above_comments(self):
        rail = [{"text": "7.3K", "x": 1000, "y": 400}, {"text": "710", "x": 1000, "y": 470},
                {"text": "159", "x": 1000, "y": 540}, {"text": "99", "x": 200, "y": 420}]
        self.assertEqual(ps.fb_likes_from_rail(rail, 710), 7300)
        self.assertIsNone(ps.fb_likes_from_rail(rail, None))
        self.assertTrue(ps.fb_display_matches(7258, 7300, "7.3K"))
        self.assertFalse(ps.fb_display_matches(7258, 7400, "7.4K"))

    def test_missing_counts_probe_reel_page(self):
        class Page:
            def __init__(self):
                self.url, self.visited, self.handlers, self.scrolls = "", [], [], 0
                self.mouse = _Mouse(self)

            def on(self, _event, callback):
                self.handlers.append(callback)

            def goto(self, url, **_kw):
                self.visited.append(url)
                self.url = url

            def wait_for_timeout(self, _ms):
                pass

            def content(self):
                return '{"play_count":555,"like_count":44}' if "/reel/2/" in self.url else ""

            def inner_text(self, _sel):
                return ""

            def query_selector_all(self, _sel):
                return [_Anchor("/reel/1/"), _Anchor("/reel/2/")]

            def evaluate(self, script, *_a):
                return 100 if "scrollHeight" in script else None

        page = Page()
        edges = {"1": {"views": 10, "likes": 2}}
        with mock.patch.object(ps.FacebookEdgeStore, "get", lambda self, vid, key: (edges.get(vid) or {}).get(key)):
            items, _ = ps.run_facebook(page, "https://www.facebook.com/x/reels/", 30, wait_ms=0)
        self.assertEqual([(i["id"], i["views"], i["likes"]) for i in items], [("1", 10, 2), ("2", 555, 44)])
        self.assertIn("https://www.facebook.com/reel/2/", page.visited)
        self.assertNotIn("https://www.facebook.com/reel/1/", page.visited)


if __name__ == "__main__":
    unittest.main()
