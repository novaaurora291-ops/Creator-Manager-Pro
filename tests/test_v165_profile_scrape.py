"""Tests for v1.53.0 (owner): profile scrape showed only ~9-10 videos; Clipro profile scraping ported.

- ``app.services.profile_scrape``: Clipro URL formats (clean_url, profile vs reels / shorts tab per platform, single
  video patterns), Instagram payload walk, Facebook edge store, the scroll loop (cap / feed end / cancel), the
  Instagram and Facebook runs on a fake browser page, session pre-flight + verification.
- ``online_videos.scrape_creator``: Instagram / Facebook use the browser scroll when a session is saved (Top 30 gets
  30, not the first 12), fall back to the old first-page routes otherwise (with the reason kept in ``note``), TikTok
  profile URL cleaned.
- Video grid card footer: no Play button (owner), the Play circle still plays.

Fake pages only: no browser, no network. Temp CMP_DATA_DIR.
"""

import os as _cmp_os  # v1.56.1: cmp_* temp folders of this module are removed when the tests end
import sys as _cmp_sys
_cmp_sys.path.insert(0, _cmp_os.path.dirname(_cmp_os.path.abspath(__file__)))
import _temp_cleanup  # noqa: E402,F401
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
if not os.environ.get("CMP_DATA_DIR"):
    os.environ["CMP_DATA_DIR"] = tempfile.mkdtemp(prefix="cmp_tests_v165_")
os.environ.setdefault("CMP_OFFLINE_MEDIA", "1")
os.environ.setdefault("CMP_NO_YTDLP_UPDATE", "1")
if sys.platform == "win32":
    os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(os.environ.get("WINDIR", r"C:\\Windows"), "Fonts"))

from app.services import online_videos as ov  # noqa: E402
from app.services import profile_scrape as ps  # noqa: E402
from app.services.scrape_filter import ALL, SORT_VIEWS, ScrapeFilter  # noqa: E402


class _Anchor:
    def __init__(self, href):
        self.href = href

    def get_attribute(self, name):
        return self.href if name == "href" else None


class _Response:
    def __init__(self, url, payload):
        self.url = url
        self.payload = payload

    def json(self):
        return self.payload

    def text(self):
        return self.payload if isinstance(self.payload, str) else json.dumps(self.payload)


class _Mouse:
    def __init__(self, page):
        self.page = page

    def wheel(self, _x, _y):
        self.page.scrolls += 1


class FakePage:
    """A grid that shows ``per_scroll`` more posts after every scroll, up to ``total``."""

    def __init__(self, hrefs, per_scroll=12, payloads=None, landed=None, login_form=False, logged_in=True,
                 html=""):
        self.hrefs = list(hrefs)
        self.per_scroll = per_scroll
        self.payloads = payloads or {}       # visible count -> list of (url, payload) sent after that scroll
        self.scrolls = 0
        self.handlers = []
        self.mouse = _Mouse(self)
        self.url = ""
        self.landed = landed
        self.login_form = login_form
        self.logged_in = logged_in
        self.html = html
        self.visited = []

    def on(self, event, callback):
        if event == "response":
            self.handlers.append(callback)

    def goto(self, url, **_kw):
        self.visited.append(url)
        self.url = self.landed or url

    def wait_for_timeout(self, _ms):
        for url, payload in self.payloads.pop(self.visible(), []):
            for handler in self.handlers:
                handler(_Response(url, payload))

    def visible(self):
        return min(len(self.hrefs), self.per_scroll * (self.scrolls + 1))

    def query_selector(self, selector):
        if "username" in selector or "email" in selector:
            return object() if self.login_form else None
        return object() if self.logged_in else None

    def query_selector_all(self, selector):
        if selector.startswith("script"):
            return []
        return [_Anchor(href) for href in self.hrefs[: self.visible()]]

    def evaluate(self, script):
        if "scrollHeight" in script:
            return 1000 * self.visible()
        return None

    def content(self):
        return self.html


def _ig_hrefs(n, start=0):
    return [f"/nasa/reel/C{index:010d}/" for index in range(start, start + n)]


class UrlFormatTests(unittest.TestCase):
    def test_profile_tab_urls(self):
        tab = ps.profile_tab_url
        for raw in ("https://www.instagram.com/nasa", "instagram.com/nasa/", "https://www.instagram.com/@nasa/",
                    "https://www.instagram.com/nasa/reels/?hl=en", "https://www.instagram.com/nasa/tagged/"):
            self.assertEqual(tab("instagram", raw), "https://www.instagram.com/nasa/reels/", raw)
        for raw in ("https://www.facebook.com/NASA", "https://www.facebook.com/NASA/videos/",
                    "https://m.facebook.com/NASA/reels", "https://www.facebook.com/NASA/?ref=page"):
            self.assertEqual(tab("facebook", raw), "https://www.facebook.com/NASA/reels/", raw)
        self.assertEqual(tab("facebook", "https://www.facebook.com/profile.php?id=100044&fbclid=x"),
                         "https://www.facebook.com/profile.php?id=100044&sk=reels_tab")
        self.assertEqual(tab("tiktok", "https://www.tiktok.com/@nasa/video/7312345678901234567?lang=en"),
                         "https://www.tiktok.com/@nasa")
        self.assertEqual(tab("tiktok", "https://www.tiktok.com/@nasa?is_from_webapp=1"), "https://www.tiktok.com/@nasa")
        self.assertEqual(tab("youtube", "https://www.youtube.com/@NASA/shorts?si=x"), "https://www.youtube.com/@NASA")
        self.assertEqual(tab("youtube", "https://www.youtube.com/@NASA/videos"), "https://www.youtube.com/@NASA")

    def test_clean_url_clipro_rules(self):
        self.assertEqual(ps.clean_url("https://www.youtube.com/watch?v=abc123&si=x&t=1"),
                         "https://www.youtube.com/watch?v=abc123")
        self.assertEqual(ps.clean_url("https://www.facebook.com/share/r/AbC/?mibextid=1"),
                         "https://www.facebook.com/share/r/AbC/?mibextid=1")      # share links kept as they are
        self.assertEqual(ps.clean_url("https://www.facebook.com/watch/?v=123&ref=sharing"),
                         "https://www.facebook.com/watch/?v=123")
        self.assertEqual(ps.clean_url("tiktok.com/@nasa?lang=en"), "https://tiktok.com/@nasa")
        self.assertEqual(ps.clean_url(" (https://www.instagram.com/p/AbC/?igsh=1)."), "https://www.instagram.com/p/AbC/")

    def test_single_video_patterns(self):
        self.assertTrue(ps.is_single_video_url("instagram", "https://www.instagram.com/reel/AbC123/"))
        self.assertFalse(ps.is_single_video_url("instagram", "https://www.instagram.com/nasa/reels/"))
        self.assertTrue(ps.is_single_video_url("facebook", "https://www.facebook.com/NASA/videos/123456/"))
        self.assertFalse(ps.is_single_video_url("facebook", "https://www.facebook.com/NASA/reels/"))
        self.assertTrue(ps.is_single_video_url("tiktok", "https://www.tiktok.com/@nasa/video/1234"))
        self.assertTrue(ps.is_single_video_url("youtube", "https://youtu.be/abcdefghijk"))


class PayloadTests(unittest.TestCase):
    def test_instagram_walk(self):
        counts = {}
        payload = {"data": {"xdt_api__v1__clips__user__connection_v2": {"edges": [
            {"node": {"media": {"code": "AAA", "play_count": 1500, "like_count": 90, "media_type": 2,
                                "caption": {"text": "hello reel"}}}},
            {"node": {"media": {"code": "BBB", "media_type": 1, "like_count": 4}}}]}}}
        ps.ig_walk(payload, counts)
        self.assertEqual((counts["AAA"]["views"], counts["AAA"]["likes"], counts["AAA"]["caption"]),
                         (1500, 90, "hello reel"))
        self.assertTrue(counts["AAA"]["is_video"])
        self.assertFalse(counts["BBB"]["is_video"])
        ps.ig_walk({"shortcode": "AAA", "edge_liked_by": {"count": 5}, "video_view_count": 9}, counts)
        self.assertEqual(counts["AAA"]["likes"], 90)               # first value wins, missing ones filled

    def test_facebook_edge_store(self):
        story = {"tracking": json.dumps({"video_id": "111"}), "message": {"text": "my reel"},
                 "attachments": [{"media": {"id": "111", "play_count_reduced": "1.2K"}}],
                 "feedback": {"unified_reactors": {"count": 33}, "total_comment_count": 4}}
        body = "for(;;);" + json.dumps({"data": {"aggregated_fb_shorts": {"edges": [
            {"profile_reel_node": {"node": story}},
            {"node": {"profile_reel_node": {"node": {"video": {"id": "222"}, "play_count": 50}}}}]}}})
        store = ps.FacebookEdgeStore()
        store.ingest(body)
        self.assertEqual(store.order, ["111", "222"])
        self.assertEqual((store.get("111", "views"), store.get("111", "likes"), store.get("111", "comments"),
                          store.get("111", "caption")), (1200, 33, 4, "my reel"))
        self.assertEqual(store.get("222", "views"), 50)
        self.assertEqual(ps.parse_compact("3M"), 3_000_000)
        self.assertIsNone(ps.parse_compact("views"))

    def test_facebook_ids(self):
        self.assertEqual(ps.facebook_video_id("/reel/123/?s=x"), "123")
        self.assertEqual(ps.facebook_video_id("https://www.facebook.com/NASA/videos/some-title/456/"), "456")
        self.assertEqual(ps.facebook_video_id("https://www.facebook.com/watch/?v=789"), "789")
        self.assertEqual(ps.facebook_video_id("/NASA/photos/1"), "")


class ScrollTests(unittest.TestCase):
    def test_instagram_scrolls_past_the_first_12(self):
        payloads = {12: [("https://www.instagram.com/graphql/query", {"items": [
            {"code": "C0000000000", "play_count": 777, "like_count": 11, "media_type": 2}]})]}
        page = FakePage(_ig_hrefs(45), payloads=payloads)
        items, complete = ps.run_instagram(page, "https://www.instagram.com/nasa/reels/", 30, wait_ms=0)
        self.assertEqual(len(items), 30)                           # the old route stopped at the first 12
        self.assertFalse(complete)                                 # the cap stopped it
        self.assertEqual(items[0]["url"], "https://www.instagram.com/reel/C0000000000/")
        self.assertEqual((items[0]["views"], items[0]["likes"]), (777, 11))
        self.assertTrue(all(item["is_video"] for item in items))
        page = FakePage(_ig_hrefs(45))
        items, complete = ps.run_instagram(page, "https://www.instagram.com/nasa/reels/", 500, wait_ms=0)
        self.assertEqual(len(items), 45)                           # the whole feed
        self.assertTrue(complete)
        self.assertEqual(len({item["id"] for item in items}), 45)

    def test_instagram_login_and_limit_pages(self):
        with self.assertRaises(ps.ScrapeBlocked) as caught:
            ps.run_instagram(FakePage([], login_form=True), "https://www.instagram.com/nasa/reels/", 30, wait_ms=0)
        self.assertEqual(caught.exception.kind, "login_required")
        with self.assertRaises(ps.ScrapeBlocked) as caught:
            ps.run_instagram(FakePage([], landed="https://www.instagram.com/"), "https://www.instagram.com/nasa/reels/",
                             30, wait_ms=0)
        self.assertEqual(caught.exception.kind, "rate_limited")

    def test_cancel_and_progress(self):
        seen = []
        page = FakePage(_ig_hrefs(60))
        calls = {"n": 0}

        def cancel():
            calls["n"] += 1
            return calls["n"] > 2

        items, complete = ps.run_instagram(page, "u", 500, cancel=cancel, progress=seen.append, wait_ms=0)
        self.assertFalse(complete)
        self.assertEqual(len(items), 24)                           # two rounds, then Stop
        self.assertEqual(seen, [12, 24])

    def test_facebook_scrolls_and_reads_edges(self):
        hrefs = [f"/reel/{1000 + index}/?s=fb_shorts_profile" for index in range(40)]
        story = {"tracking": json.dumps({"video_id": "1000"}), "attachments": [{"media": {"play_count": 4321}}],
                 "feedback": {"likers": {"count": 21}}}
        html = json.dumps({"aggregated_fb_shorts": {"edges": [{"profile_reel_node": {"node": story}}]}})
        page = FakePage(hrefs, per_scroll=8, html=html)
        # v1.56.0: probe=False - the reel-page probe (Clipro Phase 2) is tested in test_v168
        items, complete = ps.run_facebook(page, "https://www.facebook.com/NASA/reels/", 30, wait_ms=0, probe=False)
        self.assertEqual(len(items), 30)
        self.assertFalse(complete)
        self.assertEqual(items[0]["url"], "https://www.facebook.com/reel/1000/")
        self.assertEqual((items[0]["views"], items[0]["likes"]), (4321, 21))
        self.assertIsNone(items[5]["views"])                       # unknown stays unknown (stats pass fills it)

    def test_facebook_videos_tab_reads_video_nodes(self):
        """v1.54.1 (real NASA test): a page without a Reels tab is scrolled on its /videos/ tab; the counts and date
        come from the video nodes in the page HTML / GraphQL replies."""
        self.assertEqual(ps.facebook_videos_tab_url("https://www.facebook.com/NASA/reels/"),
                         "https://www.facebook.com/NASA/videos/")
        self.assertEqual(ps.facebook_videos_tab_url("https://www.facebook.com/profile.php?id=7&sk=reels_tab"),
                         "https://www.facebook.com/profile.php?id=7&sk=videos")
        hrefs = [f"/NASA/videos/{2000000 + index}/" for index in range(25)]
        node = ('{"node":{"id":"2000000","playable_duration":61,"play_count":98765,'
                '"reaction_count":{"count":432},"publish_time":1765000000}}')
        page = FakePage(hrefs, per_scroll=10, html=node)
        items, _complete = ps.run_facebook(page, "https://www.facebook.com/NASA/videos/", 20, wait_ms=0)
        self.assertEqual(len(items), 20)
        self.assertEqual((items[0]["views"], items[0]["likes"]), (98765, 432))
        self.assertTrue(items[0]["published"])
        self.assertIsNone(items[1]["views"])

    def test_facebook_empty_reels_tab_falls_back_to_videos_tab(self):
        calls = []

        def fake_run(page, url, cap, cancel=None, progress=None):
            calls.append(url)
            return ([] if "/reels/" in url else [{"id": "1", "url": "u"}]), False

        with mock.patch.object(ps, "open_browser", return_value=(None, None, None, object())), \
                mock.patch.object(ps, "verify_session"), mock.patch.object(ps, "_close"), \
                mock.patch.object(ps, "run_facebook", side_effect=fake_run):
            items, _ = ps.scrape_facebook("https://www.facebook.com/NASA", 30,
                                          [{"name": "c_user", "value": "1"}, {"name": "xs", "value": "2"}])
        self.assertEqual(calls, ["https://www.facebook.com/NASA/reels/", "https://www.facebook.com/NASA/videos/"])
        self.assertEqual(len(items), 1)

    def test_session_preflight_and_verify(self):
        self.assertTrue(ps.has_session("instagram", [{"name": "sessionid", "value": "x"}]))
        self.assertFalse(ps.has_session("instagram", [{"name": "csrftoken", "value": "x"}]))
        self.assertTrue(ps.has_session("facebook", [{"name": "c_user", "value": "1"}, {"name": "xs", "value": "2"}]))
        self.assertFalse(ps.has_session("facebook", [{"name": "c_user", "value": "1"}]))
        with self.assertRaises(ps.ScrapeBlocked):
            ps.scrape_instagram("https://www.instagram.com/nasa/", 30, [])
        with self.assertRaises(ps.ScrapeBlocked):
            ps.scrape_facebook("https://www.facebook.com/NASA", 30, [{"name": "c_user", "value": "1"}])
        ps.verify_session(FakePage([]), "instagram", wait_ms=0)
        for page in (FakePage([], login_form=True), FakePage([], logged_in=False)):
            with self.assertRaises(ps.ScrapeBlocked):
                ps.verify_session(page, "facebook", wait_ms=0)


def _items(n):
    return [{"id": f"C{index:04d}", "url": f"https://www.instagram.com/reel/C{index:04d}/", "views": 1000 + index,
             "likes": index, "caption": f"reel {index}", "thumbnail": "", "is_video": True} for index in range(n)]


class ScrapeCreatorTests(unittest.TestCase):
    def target(self, platform="instagram"):
        url = "https://www.instagram.com/nasa/" if platform == "instagram" else "https://www.facebook.com/NASA"
        return ov.OnlineTarget("nasa", platform, url)

    def test_session_route_gives_the_full_top_n(self):
        session = [{"name": "sessionid", "value": "x"}]
        with mock.patch.object(ov, "browser_scrape_enabled", return_value=True), \
                mock.patch("app.services.platform_sessions.load_cookies", return_value=session), \
                mock.patch.object(ps, "scrape_instagram", return_value=(_items(30), False)) as scroll, \
                mock.patch.object(ov, "list_instagram") as old:
            result = ov.scrape_creator(self.target(), ScrapeFilter(top_n=30, sort=SORT_VIEWS), use_store=False)
        self.assertEqual(len(result.videos), 30)
        self.assertEqual(result.videos[0].views, 1029)             # most views first
        self.assertEqual(scroll.call_args.args[1], 30)             # the cap reaches the scroll
        old.assert_not_called()
        self.assertEqual(result.error, "")
        self.assertTrue(all(video.kind == "reel" for video in result.videos))

    def test_all_videos_scroll_cap_and_complete(self):
        session = [{"name": "c_user", "value": "1"}, {"name": "xs", "value": "2"}]
        items = [dict(item, url=f"https://www.facebook.com/reel/{index}/", id=str(index))
                 for index, item in enumerate(_items(70))]
        with mock.patch.object(ov, "browser_scrape_enabled", return_value=True), \
                mock.patch("app.services.platform_sessions.load_cookies", return_value=session), \
                mock.patch.object(ps, "scrape_facebook", return_value=(items, True)) as scroll:
            result = ov.scrape_creator(self.target("facebook"), ScrapeFilter(mode=ALL), use_store=False)
        self.assertEqual(len(result.videos), 70)
        self.assertTrue(result.complete)
        self.assertEqual(scroll.call_args.args[1], 500)

    def test_blocked_session_falls_back_with_a_note(self):
        session = [{"name": "sessionid", "value": "x"}]
        first_page = [ov.OnlineVideo("instagram", f"S{index}", f"https://www.instagram.com/reel/S{index}/")
                      for index in range(9)]
        blocked = ps.ScrapeBlocked("The saved Instagram session has expired", "login_required")
        with mock.patch.object(ov, "browser_scrape_enabled", return_value=True), \
                mock.patch("app.services.platform_sessions.load_cookies", return_value=session), \
                mock.patch.object(ps, "scrape_instagram", side_effect=blocked), \
                mock.patch.object(ov, "list_instagram", return_value=(first_page, "")):
            result = ov.scrape_creator(self.target(), ScrapeFilter(top_n=30), use_store=False)
        self.assertEqual(len(result.videos), 9)
        self.assertIn("expired", result.note)

    def test_no_session_or_tests_use_the_old_route(self):
        with mock.patch.object(ps, "scrape_instagram") as scroll, \
                mock.patch.object(ov, "list_instagram", return_value=([], "no public reels")):
            result = ov.scrape_creator(self.target(), ScrapeFilter(top_n=30), use_store=False)
        scroll.assert_not_called()                                  # CMP_OFFLINE_MEDIA=1: never a browser in tests
        self.assertEqual(result.error, "no public reels")
        with mock.patch.object(ov, "browser_scrape_enabled", return_value=True), \
                mock.patch("app.services.platform_sessions.load_cookies", return_value=[]), \
                mock.patch.object(ps, "scrape_instagram") as scroll, \
                mock.patch.object(ov, "list_instagram", return_value=([], "x")):
            ov.scrape_creator(self.target(), ScrapeFilter(top_n=30), use_store=False)
        scroll.assert_not_called()                                  # no saved session: old route

    def test_tiktok_profile_url_cleaned(self):
        with mock.patch.object(ov, "scrape_tiktok", return_value=([], "x")) as tiktok:
            ov.scrape_creator(ov.OnlineTarget("@nasa", "tiktok", "https://www.tiktok.com/@nasa/video/123?lang=en"),
                              ScrapeFilter(top_n=5), use_store=False)
        self.assertEqual(tiktok.call_args.args[0], "https://www.tiktok.com/@nasa")


class DownloadRestartTests(unittest.TestCase):
    """v1.54.1 (real Facebook test): a leftover .part answered with HTTP 416 is deleted and the video starts again
    once; other videos' files are never touched."""

    def test_range_error_restarts_once_from_zero(self):
        from app.services import download_robust as dr
        from app.services.downloader import DownloadResult

        folder = tempfile.mkdtemp(prefix="cmp_v1541_")
        url = "https://www.facebook.com/reel/26835065242830799/"
        part = os.path.join(folder, "fb_26835065242830799.mp4.part")
        other = os.path.join(folder, "fb_111.mp4.part")
        for path in (part, other):
            Path(path).write_bytes(b"x")
        calls = []

        def fake_download(u, out_dir, progress=None, cancel=None):
            calls.append(os.path.exists(part))
            if os.path.exists(part):
                return DownloadResult(False, error="unable to download video data: HTTP Error 416",
                                      raw_error="ERROR: HTTP Error 416: Requested Range Not Satisfiable")
            return DownloadResult(True, os.path.join(out_dir, "fb_26835065242830799.mp4"))

        result = dr.download_with_retries(url, folder, fake_download, sleep=lambda _s: None, skip_existing=False)
        self.assertTrue(result.ok)
        self.assertEqual(calls, [True, False])
        self.assertTrue(os.path.exists(other))

        def always_416(u, out_dir, progress=None, cancel=None):
            Path(part).write_bytes(b"x")
            return DownloadResult(False, error="HTTP Error 416", raw_error="HTTP Error 416")

        calls.clear()
        result = dr.download_with_retries(url, folder, always_416, sleep=lambda _s: None, skip_existing=False)
        self.assertFalse(result.ok)                                 # restarted once only, no loop


class SettingsWiringTests(unittest.TestCase):
    """Owner: every "Video Selection & Filters" setting must reach the scrape / download."""

    def test_saved_settings_reach_scrape_and_download(self):
        from PySide6.QtWidgets import QApplication

        QApplication.instance() or QApplication(sys.argv[:1])
        from app.services import download_settings as ds
        from app.services import downloader
        from app.services import scrape_filter as sf
        from app.widgets.download_settings_ui import DownloadTabPanel

        sf.save_default_filter(sf.ScrapeFilter())        # v1.54.0: start clean (one data dir in a full run)
        panel = DownloadTabPanel()
        card = panel.filter_card
        card.all_option.clicked.emit()
        card.fields["max_videos"].setText("40")
        card.fields["min_views"].setText("100K")
        card.fields["min_likes"].setValue(0)
        card.fields["min_likes"].stepUp()
        card.sort.buttons[sf.SORT_VIEWS].click()
        panel.save_button.click()
        card.resolution_combo.setCurrentIndex(card.resolution_combo.findData("720"))
        used = sf.filter_for_asset("Any asset without its own filter")
        self.assertEqual((used.mode, used.max_videos, used.min_views, used.min_likes, used.sort),
                         (sf.ALL, 40, 100_000, 100, sf.SORT_VIEWS))
        self.assertEqual(used.match_cap(), 40)                       # Max videos = first 40 matching
        self.assertEqual(ds.resolution(), "720")
        opts = downloader.build_ydl_opts("youtube", tempfile.gettempdir())
        self.assertEqual(opts["format_sort"][0], "res:720")
        rows = [ov.OnlineVideo("youtube", f"v{index}", f"https://www.youtube.com/watch?v=v{index:010d}",
                               views=index * 10_000, likes=200) for index in range(60)]
        kept = used.apply(rows)
        self.assertEqual(len(kept), 40)
        self.assertTrue(all(video.views >= 100_000 for video in kept))
        self.assertEqual(kept[0].views, max(video.views for video in kept))   # Most views
        card.top_option.clicked.emit()
        card.top_field.setText("12")
        panel.save_button.click()
        self.assertEqual(sf.filter_for_asset("x").scan_cap(), 12)
        sf.save_default_filter(sf.ScrapeFilter())
        panel.close()


class CardFooterTests(unittest.TestCase):
    def test_footer_has_no_play_button(self):
        from PySide6.QtWidgets import QApplication

        QApplication.instance() or QApplication(sys.argv[:1])
        from app.widgets.reels_grid import ReelCard

        card = ReelCard()
        self.assertEqual(tuple(card.buttons), ("music", "download", "favorite", "more"))   # v1.65.6 music, no play
        self.assertNotIn("play", card.ACTIONS)
        card.deleteLater()


if __name__ == "__main__":
    unittest.main()
