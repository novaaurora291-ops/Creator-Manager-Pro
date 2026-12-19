"""v1.46.0 Video Manager "Online mix": with an Asset picked, each linked creator's ONLINE profile videos (fetched in
the background, cached 6 h) are mixed with the Excel / library videos.

Covers: Excel | Online | Both source toggle (visible only with an asset), dedupe (a video already in the library shows
only as its Excel card), Mixed round-robin with online rows, tab counts / status filters, cache TTL + "Refresh online",
per-creator errors (strip + dropdown), skeleton cards while loading, Download converts an online card into a library
card (v1.44 pipeline, fake downloader), Add to library / Favorite, dropdown "Excel N · Online N", Clear Filters, the
service parsers (yt-dlp flat entries, Facebook /videos/ JSON) and no fetching without an asset.

The fetcher is ALWAYS mocked: no network. Temp CMP_DATA_DIR per test (the real creators.db is never touched).
"""

import os as _cmp_os  # v1.56.1: cmp_* temp folders of this module are removed when the tests end
import sys as _cmp_sys
_cmp_sys.path.insert(0, _cmp_os.path.dirname(_cmp_os.path.abspath(__file__)))
import _temp_cleanup  # noqa: E402,F401
import os

os.environ.setdefault("CMP_DEMO_DATA", "1")  # v1.46.2: these tests use the built-in sample data

import json
import os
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
    os.environ["CMP_DATA_DIR"] = tempfile.mkdtemp(prefix="cmp_tests_v154_")
os.environ["CMP_OFFLINE_MEDIA"] = "1"
if sys.platform == "win32":
    os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(os.environ.get("WINDIR", r"C:\\Windows"), "Fonts"))

ASSET = "Plastic Surgeon Of Hair"
CREATORS = {   # handle -> (platform, profile url)
    "@hairdoc": ("YouTube", "https://www.youtube.com/@hairdoc"),
    "@drgrafts": ("Facebook", "https://www.facebook.com/drgrafts"),
    "@baldnomore": ("TikTok", "https://www.tiktok.com/@baldnomore"),
}
LINKED = tuple(CREATORS)


def _app():
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


def _online(handle, count, platform="youtube", start=0, views=1000):
    from app.services.online_videos import OnlineVideo

    rows = []
    for index in range(start, start + count):
        if platform == "youtube":
            vid = f"{handle.strip('@')[:6]:x<6}{index:05d}"[:11]
            url = f"https://www.youtube.com/shorts/{vid}"
        elif platform == "facebook":
            vid = str(7000000 + index)
            url = f"https://www.facebook.com/{handle.strip('@')}/videos/{vid}/"
        else:
            vid = str(7300000000000000000 + index)
            url = f"https://www.tiktok.com/{handle}/video/{vid}"
        rows.append(OnlineVideo(platform, vid, url, f"{handle} online {index}", f"https://img.example/{vid}.jpg",
                                views + index, 10 + index, 30.0, "2026-12-01"))
    return rows


class FakeFetcher:
    """Stands in for online_videos.fetch_creator (runs on the controller's worker threads)."""

    def __init__(self, videos=None, errors=None, block=()):
        self.videos = dict(videos or {})
        self.errors = dict(errors or {})
        self.block = {handle.lower() for handle in block}
        self.release = threading.Event()
        self.calls: list[str] = []
        self.lock = threading.Lock()

    def __call__(self, target):
        from app.services.online_videos import OnlineResult

        with self.lock:
            self.calls.append(target.handle)
        if target.handle.lower() in self.block:
            self.release.wait(10)
        if target.handle in self.errors:
            return OnlineResult(target.handle, target.platform, target.url, error=self.errors[target.handle],
                                fetched_at=time.time())
        return OnlineResult(target.handle, target.platform, target.url, list(self.videos.get(target.handle, [])),
                            fetched_at=time.time())


class ServiceTests(unittest.TestCase):
    """Pure parts of app.services.online_videos (no Qt widgets, no network)."""

    def test_flat_entries_to_videos(self):
        from app.services.online_videos import entries_to_videos

        info = {"entries": [
            {"id": "abcdefghijk", "url": "https://www.youtube.com/shorts/abcdefghijk", "title": "Hair  tips",
             "view_count": 1200, "thumbnails": [{"url": "https://i/s.jpg", "width": 10, "height": 10},
                                                {"url": "https://i/b.jpg", "width": 100, "height": 100}]},
            {"id": "abcdefghijk", "url": "https://www.youtube.com/shorts/abcdefghijk"},       # repeat
            {"id": "UCchannel", "url": "https://www.youtube.com/channel/UCchannel"},           # not a video
            {"entries": [{"id": "zyxwvutsrqp", "title": "nested", "duration": 12}]},
        ]}
        videos = entries_to_videos(info, "youtube", "@hairdoc", limit=30)
        self.assertEqual([v.video_id for v in videos], ["abcdefghijk", "zyxwvutsrqp"])
        self.assertEqual(videos[0].thumbnail_url, "https://i/b.jpg")
        self.assertEqual(videos[0].views, 1200)
        self.assertIsNone(videos[0].likes)
        self.assertEqual(videos[1].url, "https://www.youtube.com/watch?v=zyxwvutsrqp")
        self.assertEqual(len(entries_to_videos(info, "youtube", "@x", limit=1)), 1)
        tiktok = entries_to_videos({"entries": [{"id": "735", "like_count": 5}]}, "tiktok", "@baldnomore")
        self.assertEqual(tiktok[0].url, "https://www.tiktok.com/@baldnomore/video/735")

    def test_youtube_tabs_and_facebook_url(self):
        from app.services.online_videos import facebook_videos_url, youtube_tab_urls

        self.assertEqual(youtube_tab_urls("https://www.youtube.com/@NASA/videos"),
                         ["https://www.youtube.com/@NASA/shorts", "https://www.youtube.com/@NASA/videos"])
        self.assertEqual(facebook_videos_url("https://www.facebook.com/NASA/reels/"),
                         "https://www.facebook.com/NASA/videos/")

    def test_facebook_page_parser(self):
        from app.services.online_videos import parse_facebook_videos

        node = ('{"node":{"id":"%s","image":{"uri":"https:\\/\\/scontent.x\\/t%s.jpg"},"playable_duration":%d,'
                '"canonical_uri_with_fallback":"https:\\/\\/www.facebook.com\\/drgrafts\\/videos\\/slug\\/%s\\/",'
                '"publish_time":1700000000,"play_count":%d,"savable_title":{"text":"Graft day \\ud83d\\udcaa %s"},'
                '"reaction_count":{"count":%d},"__typename":"Video"},"cursor":"x"}')
        html = "<html>" + "".join(node % (vid, vid, 40, vid, 5000 + i, vid, 70 + i)
                                  for i, vid in enumerate(("111111111", "222222222"))) + "</html>"
        videos = parse_facebook_videos(html, "https://www.facebook.com/drgrafts/videos/")
        self.assertEqual([v.video_id for v in videos], ["111111111", "222222222"])
        first = videos[0]
        self.assertEqual(first.url, "https://www.facebook.com/drgrafts/videos/slug/111111111/")
        self.assertEqual((first.views, first.likes, first.duration), (5000, 70, 40.0))
        self.assertTrue(first.title.startswith("Graft day"))
        self.assertEqual(first.thumbnail_url, "https://scontent.x/t111111111.jpg")
        from app.services.clipboard_import import video_key

        self.assertEqual(video_key(first.url), first.key)       # dedupe key = the app's video_key
        self.assertEqual(parse_facebook_videos("<html>login_form</html>", "https://www.facebook.com/x/videos/"), [])

    def test_fetch_creator_never_raises_and_targets(self):
        from app.services import online_videos as ov
        from app.data.sample_data import Creator

        result = ov.fetch_creator(ov.OnlineTarget("@x", error="no profile URL saved for this creator"))
        self.assertFalse(result.ok)
        self.assertIn("profile", result.error)
        target = ov.target_for("@hairdoc", Creator("@hairdoc", "Hair", "1", "1", 0, 0, 0, platform="YouTube",
                                                    profile_url="https://www.youtube.com/@hairdoc"))
        self.assertEqual((target.platform, target.url), ("youtube", "https://www.youtube.com/@hairdoc"))
        self.assertTrue(ov.target_for("@ghost", None).error)

        class Boom:
            def __init__(self, *_a, **_k):
                raise RuntimeError("ERROR: [TikTok] baldnomore: Your IP address is blocked from accessing this post")

        with mock.patch("app.services.video_media.platform_cookies", return_value=[]):
            blocked = ov.fetch_creator(ov.OnlineTarget("@baldnomore", "tiktok", "https://www.tiktok.com/@baldnomore"),
                                       ydl_class=Boom)
        self.assertFalse(blocked.ok)
        self.assertIn("IP blocked", blocked.error)


class _PageBase(unittest.TestCase):
    def setUp(self):
        import app.storage.creator_store as creator_module
        import app.storage.library_store as library_module

        self.app = _app()
        self.data = tempfile.mkdtemp(prefix="cmp_v154_")
        self.env = mock.patch.dict(os.environ, {"CMP_DATA_DIR": self.data})
        self.env.start()
        creator_module._store = None
        library_module._store = None
        self.addCleanup(self._reset)
        self.widgets = []
        from app.data.sample_data import Creator
        from app.storage.creator_store import creator_store
        from app.storage.library_store import AssetRecord, VideoRecord, library_store

        for handle, (platform, url) in CREATORS.items():
            creator_store().add(Creator(username=handle, niche="Hair Care", followers="1K", views="1K", videos=0,
                                        pending=0, avatar=1, platform=platform, profile_url=url, source="manual"))
        store = library_store()
        store.add_asset(AssetRecord(name=ASSET, platform="Facebook", linked_creators=", ".join(LINKED)))
        # Excel videos: @drgrafts 3 (one Downloaded), @baldnomore 1; @hairdoc none
        self.excel = []
        for index in range(3):
            self.excel.append(store.add_video(VideoRecord(
                creator_username="@drgrafts", platform="Facebook", title=f"drgrafts excel {index}",
                url=f"https://www.facebook.com/drgrafts/videos/{7000000 + index}/",
                download_status="Downloaded" if index == 0 else "Pending", niche="Hair Care")))
        self.excel.append(store.add_video(VideoRecord(
            creator_username="@baldnomore", platform="TikTok", title="bald excel 0",
            url="https://www.tiktok.com/@baldnomore/video/7300000000000000000", niche="Hair Care")))

    def _reset(self):
        import app.storage.creator_store as creator_module
        import app.storage.library_store as library_module

        for widget in self.widgets:
            widget.online.shutdown(2000)
            widget.close()
            widget.deleteLater()
        self.app.processEvents()
        self.env.stop()
        creator_module._store = None
        library_module._store = None

    def _fetcher(self, **kwargs):
        videos = kwargs.pop("videos", None) or {
            "@hairdoc": _online("@hairdoc", 6, "youtube"),
            # first 3 ids = the 3 Excel videos above -> deduped (shown once, as Excel cards)
            "@drgrafts": _online("@drgrafts", 5, "facebook"),
            "@baldnomore": _online("@baldnomore", 2, "tiktok"),
        }
        return FakeFetcher(videos, **kwargs)

    def _page(self, fetcher=None, width=1440):
        from app.pages.videos import VideosPage

        page = VideosPage()
        page.choose_asset = lambda handle, names: self.fail("chooser not expected")
        if fetcher is not None:
            page.online.fetcher = fetcher
            page.online.enabled = True
        page.resize(width, 900)
        page.show()
        self.app.processEvents()
        self.widgets.append(page)
        return page

    def _ready(self, fetcher=None):
        fetcher = fetcher or self._fetcher()
        page = self._page(fetcher)
        page.set_asset(ASSET)
        page.flush_online()
        return page, fetcher


class OnlineMixPageTests(_PageBase):
    def test_no_asset_means_old_behaviour_and_no_fetching(self):
        fetcher = self._fetcher()
        page = self._page(fetcher)
        self.assertTrue(page.source_switch.isHidden())
        self.assertTrue(page.online_strip.isHidden())
        self.assertEqual(fetcher.calls, [])
        self.assertFalse(any(v.source == "online" for v in page._filtered_videos()))
        self.assertFalse(any(v.source for v in page.page_records))          # no badges without an asset
        page.set_asset(ASSET)
        page.flush_online()
        self.assertFalse(page.source_switch.isHidden())
        self.assertEqual(page.source_switch.source, "both")
        self.assertEqual(sorted(fetcher.calls), sorted(LINKED))
        page.set_asset("")
        self.assertTrue(page.source_switch.isHidden())
        self.assertEqual(page.online_videos, [])

    def test_disabled_controller_never_fetches(self):
        page = self._page()                       # offscreen + CMP_OFFLINE_MEDIA=1: online disabled
        self.assertFalse(page.online.enabled)
        page.set_asset(ASSET)
        self.assertEqual(page.online.fetch_count, 0)
        self.assertTrue(page.online_strip.isHidden())
        self.assertEqual({v.username for v in page._filtered_videos()}, {"@drgrafts", "@baldnomore"})

    def test_dedupe_keeps_only_the_excel_card(self):
        page, _ = self._ready()
        online_urls = {v.url for v in page.online_videos}
        excel_urls = {record.url for record in self.excel}
        self.assertFalse(online_urls & excel_urls)
        drgrafts_online = [v for v in page.online_videos if v.username == "@drgrafts"]
        self.assertEqual(len(drgrafts_online), 2)                       # 5 online - 3 already in the library
        self.assertEqual(len([v for v in page.online_videos if v.username == "@baldnomore"]), 1)
        self.assertEqual(len([v for v in page.online_videos if v.username == "@hairdoc"]), 6)
        both = page._filtered_videos(ignore_tab=True)
        self.assertEqual(len(both), 4 + 9)
        self.assertEqual(len({v.url for v in both}), len(both))

    def test_source_toggle_filters(self):
        page, _ = self._ready()
        page.set_source_mode("excel")
        self.assertEqual({v.source or "excel" for v in page._filtered_videos()}, {"excel"})
        self.assertEqual(len(page._filtered_videos()), 4)
        self.assertTrue(page.online_strip.isHidden())
        page.set_source_mode("online")
        records = page._filtered_videos()
        self.assertEqual({v.source for v in records}, {"online"})
        self.assertEqual(len(records), 9)
        self.assertTrue(all(card.video.source == "online" for card in page.grid.visible_cards()))
        page.set_source_mode("both")
        self.assertEqual(len(page._filtered_videos()), 13)
        sources = {card.thumb.source for card in page.grid.visible_cards()}
        self.assertEqual(sources, {"excel", "online"})
        card = next(c for c in page.grid.visible_cards() if c.thumb.source == "online")
        self.assertEqual(card.thumb.source_badge.text(), "Online")
        self.assertEqual(card.download_pill.full_text, "Not in library")
        self.assertTrue(card.upload_pill.isHidden())
        excel_card = next(c for c in page.grid.visible_cards() if c.thumb.source == "excel")
        self.assertEqual(excel_card.thumb.source_badge.text(), "Excel")
        self.assertFalse(excel_card.upload_pill.isHidden())

    def test_mixed_interleaves_online_rows(self):
        page, _ = self._ready()
        names = [v.username for v in page._filtered_videos()][:6]
        self.assertEqual(names, ["@hairdoc", "@drgrafts", "@baldnomore", "@hairdoc", "@drgrafts", "@baldnomore"])
        first_dr = next(v for v in page._filtered_videos() if v.username == "@drgrafts")
        self.assertEqual(first_dr.source, "")                          # each creator: Excel rows first
        page.set_mix_mode("creator")
        grouped = [v.username for v in page._filtered_videos()]
        self.assertEqual(grouped, sorted(grouped, key=lambda n: n.lstrip("@").lower()))
        seed = page.shuffle_mix(77)
        order = [v.identifier for v in page._filtered_videos()]
        self.assertEqual(order, [v.identifier for v in page._filtered_videos()])   # stable for the seed
        self.assertEqual(seed, 77)
        # pagination covers online rows too: 13 rows / 10 per page = 2 pages (v1.48.1: default is 100 / page)
        page.set_rows_per_page(10)
        page.go_to_page(2)
        self.assertEqual(page.current_page, 2)
        self.assertEqual(len([v for v in page.page_records if v.import_state != "loading"]), 3)

    def test_tab_counts_and_status_filters(self):
        page, _ = self._ready()
        texts = {label: button.text() for label, button in page.status_buttons.items()}
        self.assertEqual(texts["All Videos"], "All Videos (13)")
        self.assertEqual(texts["Pending Download"], "Pending Download (12)")   # 3 Excel pending + 9 online
        self.assertEqual(texts["Downloaded"], "Downloaded (1)")
        self.assertEqual(texts["Pending Upload"], "Pending Upload (4)")       # online rows are not uploadable
        page.set_filter("upload", "Pending")
        self.assertFalse(any(v.source == "online" for v in page._filtered_videos()))
        page.set_filter("upload", "All Upload Status")
        page.set_filter("download", "Pending")
        self.assertEqual(len([v for v in page._filtered_videos() if v.source == "online"]), 9)
        page.set_filter("download", "All Download Status")
        page.set_search("baldnomore online")
        self.assertEqual([v.username for v in page._filtered_videos()], ["@baldnomore"])

    def test_dropdown_counts_and_strip(self):
        fetcher = self._fetcher(errors={"@baldnomore": "the platform blocked this connection (IP blocked)"})
        page, _ = self._ready(fetcher)
        creator = page.filter_combos["creator"]
        self.assertEqual(creator.source_text("@hairdoc"), "Excel 0 · Online 6")
        self.assertEqual(creator.source_text("@drgrafts"), "Excel 3 · Online 2")
        self.assertEqual(creator.source_text("@baldnomore"), "Excel 1 · Online !")
        creator.showPopup()
        self.app.processEvents()
        self.assertGreaterEqual(creator.popup.width(), 380)
        creator.popup.list.viewport().grab()                        # paints the tags without errors
        creator.popup.hide()
        self.assertFalse(page.online_strip.isHidden())
        text = page.online_strip_text()
        self.assertIn("Online: 8 videos from 2 creators", text)
        self.assertIn("2 creators from Excel", text)
        self.assertIn("@baldnomore: the platform blocked this connection (IP blocked)", text)

    def test_loading_skeletons_and_strip(self):
        fetcher = self._fetcher(block=("@baldnomore",))
        page = self._page(fetcher)
        page.set_asset(ASSET)
        deadline = time.monotonic() + 5
        while len(fetcher.calls) < 3 or page.online.state("@hairdoc") != "ok" or \
                page.online.state("@drgrafts") != "ok":
            page.online.pool.waitForDone(20)
            self.app.processEvents()
            self.assertLess(time.monotonic(), deadline)
        page.refresh_all()
        self.assertEqual(page.online.state("@baldnomore"), "loading")
        self.assertIn("1 creator loading from profile", page.online_strip_text())
        self.assertTrue(page.online_spinner.isVisibleTo(page.online_strip))
        skeletons = [card for card in page.grid.visible_cards() if card.video.import_state == "loading"]
        self.assertEqual(len(skeletons), 1)
        self.assertTrue(skeletons[0].pending)
        self.assertEqual(skeletons[0].thumb.source, "online")
        self.assertEqual(page.filter_combos["creator"].source_text("@baldnomore"), "Excel 1 · Online …")
        self.assertEqual(page.status_buttons["All Videos"].text(), "All Videos (12)")   # skeleton not counted
        self.assertFalse(any(v.import_state == "loading" for v in page.table.videos))
        fetcher.release.set()
        page.flush_online()
        self.assertFalse(any(card.video.import_state == "loading" for card in page.grid.visible_cards()))
        self.assertNotIn("loading", page.online_strip_text())

    def test_cache_ttl_and_refresh(self):
        from app.services import online_videos as ov

        page, fetcher = self._ready()
        self.assertEqual(len(fetcher.calls), 3)
        files = sorted(ov.cache_dir().glob("*.json"))
        self.assertEqual(len(files), 3)
        # a second page (app reopened) reads the disk cache: no fetch
        fetcher2 = self._fetcher()
        page2 = self._page(fetcher2)
        page2.set_asset(ASSET)
        page2.flush_online()
        self.assertEqual(fetcher2.calls, [])
        self.assertEqual(len(page2.online_videos), 9)
        # older than the TTL -> fetched again
        for path in files:
            data = json.loads(path.read_text(encoding="utf-8"))
            data["fetched_at"] = time.time() - ov.CACHE_TTL_S - 5
            path.write_text(json.dumps(data), encoding="utf-8")
        fetcher3 = self._fetcher()
        page3 = self._page(fetcher3)
        page3.set_asset(ASSET)
        page3.flush_online()
        self.assertEqual(len(fetcher3.calls), 3)
        # "Refresh online" forces a fetch even with a fresh cache
        page3.online_refresh_button.click()
        page3.flush_online()
        self.assertEqual(len(fetcher3.calls), 6)
        target = ov.OnlineTarget("@hairdoc", "youtube", "https://www.youtube.com/@hairdoc")
        self.assertIsNotNone(ov.load_cached(target))
        self.assertIsNone(ov.load_cached(target, now=time.time() + ov.CACHE_TTL_S + 60))

    def test_errors_are_not_cached_and_do_not_crash(self):
        from app.services import online_videos as ov

        def broken(target):
            raise RuntimeError("boom")

        page = self._page(broken)
        page.set_asset(ASSET)
        page.flush_online()
        self.assertEqual({page.online.state(n) for n in LINKED}, {"error"})
        self.assertEqual(list(ov.cache_dir().glob("*.json")) if ov.cache_dir().exists() else [], [])
        self.assertIn("3 creators failed", page.online_strip_text())
        self.assertEqual(len(page._filtered_videos()), 4)               # Excel rows still there
        # switching the source does not hammer the failing profiles; "Refresh online" retries them
        started = page.online.fetch_count
        page.set_source_mode("online")
        page.set_source_mode("both")
        self.assertEqual(page.online.fetch_count, started)
        self.assertIn("3 creators failed", page.online_strip_text())
        page.refresh_online()
        page.flush_online()
        self.assertEqual(page.online.fetch_count, started + 3)

    def test_download_converts_online_card_into_library_card(self):
        from app.data.video_data import SAVED_VIDEO_OFFSET
        from app.services import download_settings
        from app.services.downloader import DownloadResult
        from app.storage.library_store import library_store

        master = Path(self.data) / "master"
        download_settings.set_master_folder(str(master))
        page, _ = self._ready()

        def fake(url, out_dir, progress=None, cancel=None):
            Path(out_dir).mkdir(parents=True, exist_ok=True)
            target = Path(out_dir) / "yt_fake.mp4"
            target.write_bytes(b"x" * 64)
            return DownloadResult(True, str(target), "id", "Title", "Hair tips")

        page.download_queue.download_fn = fake
        online = next(v for v in page.online_videos if v.username == "@hairdoc")
        before = len(library_store().list_videos())
        page.download_video(online.identifier)
        records = library_store().list_videos()
        self.assertEqual(len(records), before + 1)
        record = next(r for r in records if r.url == online.url)
        self.assertEqual(record.creator_username, "@hairdoc")
        self.assertEqual(record.asset_name, ASSET)
        self.assertNotIn(online.url, {v.url for v in page.online_videos})    # deduped now: one Excel card
        page.flush_downloads()
        saved = page._video(SAVED_VIDEO_OFFSET + record.id)
        self.assertEqual(saved.download_status, "Downloaded")
        self.assertTrue(Path(saved.local_path).is_file())
        self.assertEqual(Path(saved.local_path).parent, master / ASSET / "@hairdoc")
        self.assertEqual(library_store().get_video(record.id).download_status, "Downloaded")

    def test_download_all_and_add_to_library_and_favorite(self):
        from app.storage.library_store import library_store

        page, _ = self._ready()
        page.download_queue.download_fn = lambda url, out_dir, progress=None, cancel=None: __import__(
            "app.services.downloader", fromlist=["DownloadResult"]).DownloadResult(False, error="offline test")
        # ⋮ menu of an online card: limited actions
        online = page.online_videos[0]
        menu = page.table.row_menu(online.identifier, page, online)
        self.assertEqual([a.text() for a in menu.actions()],
                         ["Download to library", "Add to library", "Add to Favorites", "Open on platform", "Copy link"])
        new_id = page.add_to_library(online.identifier)
        self.assertIsNotNone(new_id)
        self.assertEqual(page._video(new_id).source, "")
        self.assertEqual(page._video(new_id).download_status, "Pending")
        favorite = page.online_videos[0]
        page.toggle_favorite(favorite.identifier)
        saved = next(r for r in library_store().list_videos() if r.url == favorite.url)
        self.assertEqual(saved.favorite, 1)
        # Download All in Online mode queues every remaining online row (each added to the library first)
        page.set_source_mode("online")
        remaining = len(page._filtered_videos())
        queued = page.download_filtered(confirm=False)
        self.assertEqual(queued, remaining)
        page.flush_downloads()
        page.set_source_mode("both")
        self.assertEqual(page.online_videos, [])

    def test_clear_filters_resets_source_to_both(self):
        page, _ = self._ready()
        page.set_source_mode("online")
        page.clear_filters()
        self.assertEqual(page.source_mode, "both")
        self.assertEqual(page.asset_name, "")
        self.assertTrue(page.source_switch.isHidden())
        self.assertTrue(page.online_strip.isHidden())
        self.assertFalse(any(v.source == "online" for v in page._filtered_videos()))
        page.set_asset(ASSET)
        self.assertEqual(page.source_switch.source, "both")

    def test_row_fits_with_source_toggle(self):
        page, _ = self._ready()
        content = page.filter_scroll.widget()
        layout = page.filter_layout
        widgets = [layout.itemAt(i).widget() for i in range(layout.count()) if layout.itemAt(i).widget()]
        self.assertEqual(widgets.index(page.source_switch) + 1, widgets.index(page.mix_switch))
        self.assertLessEqual(content.minimumSizeHint().width(), page.filter_scroll.viewport().width())


if __name__ == "__main__":
    unittest.main()
