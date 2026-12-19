"""Tests for v1.36.0: Video Manager one-click clipboard import ("+ Add Video").

- the old Add Video popup is gone; the lime "+ Add Video" button reads the clipboard once (exact tooltip)
- video URL parsing: single / multiple / invalid / profile links, normalized duplicate keys
- duplicates vs links saved in library_store and vs links still fetching
- fetching -> Ready updates the SAME card (Grid) / row (List); failure -> reason + Retry
- Ready videos are saved to library_store and are there after a restart (new store instance)
- Grid and List share one import state; totals / status chip counts / pagination follow a save

The network fetch is always mocked. Temp CMP_DATA_DIR only (the real creators.db is never touched).
"""

import os as _cmp_os  # v1.56.1: cmp_* temp folders of this module are removed when the tests end
import sys as _cmp_sys
_cmp_sys.path.insert(0, _cmp_os.path.dirname(_cmp_os.path.abspath(__file__)))
import _temp_cleanup  # noqa: E402,F401
import os

os.environ.setdefault("CMP_DEMO_DATA", "1")  # v1.46.2: these tests use the built-in sample data

import os
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
if not os.environ.get("CMP_DATA_DIR"):
    os.environ["CMP_DATA_DIR"] = tempfile.mkdtemp(prefix="cmp_tests_v136_")
if sys.platform == "win32":
    os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(os.environ.get("WINDIR", r"C:\\Windows"), "Fonts"))

try:
    from PySide6.QtWidgets import QApplication

    QT_ERROR = ""
except ImportError as error:  # pragma: no cover
    QT_ERROR = str(error)

requires_qt = unittest.skipIf(bool(QT_ERROR), f"Qt not available on this machine: {QT_ERROR}")

IG_1 = "https://www.instagram.com/reel/ZQv136AAA1/?igsh=abc"
IG_2 = "https://www.instagram.com/p/ZQv136BBB2/"
YT_1 = "https://youtube.com/shorts/zqv136ccc03?feature=share"
FB_1 = "https://www.facebook.com/reel/1361360001"


def _app():
    app = QApplication.instance() or QApplication(sys.argv[:1])
    if not app.styleSheet():
        app.setStyleSheet((ROOT / "app" / "styles" / "theme.qss").read_text(encoding="utf-8"))
    return app


def _meta(url, **values):
    from app.services.video_media import VideoMeta

    defaults = dict(title="He heard the treat bag", thumbnail_url="", views=136_000, likes=1_600,
                    uploader="zqv136creator", published_date="2026-12-01")
    defaults.update(values)
    return VideoMeta(True, url, **defaults)


class GatedFetcher:
    """Mocked network fetch: blocks until ``release()`` so the "Fetching..." state can be inspected."""

    def __init__(self, results=None):
        self.results = results or {}
        self.calls: list[str] = []
        self.gate = threading.Event()

    def __call__(self, url):
        self.calls.append(url)
        from app.services.clipboard_import import video_key

        self.gate.wait(10)
        result = next((value for link, value in self.results.items() if video_key(link) == video_key(url)), None)
        if callable(result):
            return result(url)
        return result if result is not None else _meta(url)

    def release(self):
        self.gate.set()


def _wait(controller, timeout=10.0):
    app = _app()
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        controller.pool.waitForDone(50)
        app.processEvents()
        if not controller.busy():
            app.processEvents()
            return True
    return False


# ---------------------------------------------------------------------------------------------- parsing
class ParsingTests(unittest.TestCase):
    def test_single_supported_links(self):
        from app.services.clipboard_import import parse_video_link

        cases = {
            "https://www.instagram.com/reel/DeTUk4sDSp-/?igsh=x": ("instagram", "instagram:DeTUk4sDSp-"),
            "instagram.com/p/ABCDE12345/": ("instagram", "instagram:ABCDE12345"),
            "https://www.instagram.com/someuser/reel/ABCDE12345/": ("instagram", "instagram:ABCDE12345"),
            "https://www.tiktok.com/@name.x/video/7300000000000000001?lang=en": ("tiktok", "tiktok:7300000000000000001"),
            "https://vm.tiktok.com/ZMabc123/": ("tiktok", "tiktok:vm.tiktok.com/ZMabc123"),
            "https://youtu.be/dQw4w9WgXcQ?t=3": ("youtube", "youtube:dQw4w9WgXcQ"),
            "https://www.youtube.com/watch?v=dQw4w9WgXcQ&list=x": ("youtube", "youtube:dQw4w9WgXcQ"),
            "https://m.youtube.com/shorts/dQw4w9WgXcQ": ("youtube", "youtube:dQw4w9WgXcQ"),
            "https://www.facebook.com/reel/123456789012": ("facebook", "facebook:123456789012"),
            "https://www.facebook.com/watch/?v=123456789012": ("facebook", "facebook:123456789012"),
            "https://www.facebook.com/somepage/videos/123456789012/": ("facebook", "facebook:123456789012"),
            "https://fb.watch/abcDEF12/": ("facebook", "facebook:watch/abcDEF12"),
        }
        for raw, (platform, key) in cases.items():
            with self.subTest(raw=raw):
                link = parse_video_link(raw)
                self.assertEqual((link.platform, link.key), (platform, key))
                self.assertTrue(link.url.startswith("https://"))

    def test_same_video_different_forms_share_one_key(self):
        from app.services.clipboard_import import video_key

        self.assertEqual(video_key("https://www.instagram.com/reel/ABCDE12345/?igsh=1"),
                         video_key("instagram.com/p/ABCDE12345"))
        self.assertEqual(video_key("https://youtu.be/dQw4w9WgXcQ"),
                         video_key("https://www.youtube.com/watch?v=dQw4w9WgXcQ&t=1"))

    def test_invalid_and_profile_links_are_rejected(self):
        from app.services.clipboard_import import VideoLinkError, parse_video_link

        for raw in ("https://www.instagram.com/someuser/", "https://www.tiktok.com/@someone",
                    "https://www.youtube.com/@channel", "https://www.facebook.com/somepage",
                    "https://example.com/video/1", "not a link"):
            with self.subTest(raw=raw):
                with self.assertRaises(VideoLinkError):
                    parse_video_link(raw)

    def test_multiple_links_with_noise_and_repeats(self):
        from app.services.clipboard_import import split_clipboard

        text = (f"check these:\n{IG_1}\n{YT_1}, {FB_1}; https://example.com/x\n"
                f"https://www.instagram.com/reel/ZQv136AAA1/  (again)\nhttps://www.instagram.com/someuser/")
        split = split_clipboard(text)
        self.assertEqual([link.platform for link in split.new], ["instagram", "youtube", "facebook"])
        self.assertEqual([reason for _url, reason in split.duplicates], ["repeated"])
        self.assertEqual(len(split.invalid), 2)   # example.com + a profile link; plain words are ignored

    def test_duplicates_vs_saved_and_inflight(self):
        from app.services.clipboard_import import split_clipboard, video_key

        split = split_clipboard(f"{IG_1}\n{IG_2}\n{YT_1}", saved_keys={video_key(IG_2)}, inflight_keys={video_key(YT_1)})
        self.assertEqual([link.url for link in split.new], ["https://www.instagram.com/reel/ZQv136AAA1/"])
        self.assertEqual(sorted(reason for _url, reason in split.duplicates), ["fetching", "saved"])

    def test_fetch_video_meta_maps_yt_dlp_fields(self):
        from app.services import video_media

        info = {"title": "Video by kingzaythatruth", "description": "He heard the treat bag\n#dogs",
                "thumbnail": "https://cdn.example.com/t.jpg", "view_count": 136000, "like_count": None,
                "channel": "kingzaythatruth", "uploader_id": "123456", "upload_date": "20261201"}
        meta = video_media.fetch_video_meta("https://www.instagram.com/reel/ABCDE12345/", extractor=lambda u, c: info)
        self.assertTrue(meta.ok)
        self.assertEqual((meta.title, meta.views, meta.likes, meta.uploader, meta.published_date),
                         ("He heard the treat bag", 136000, None, "kingzaythatruth", "2026-12-01"))

        def boom(url, cookies):
            raise video_media.StreamError("the platform asked for a login (check Settings > Platform Accounts)")

        failed = video_media.fetch_video_meta("https://www.instagram.com/reel/ABCDE12345/", extractor=boom)
        self.assertFalse(failed.ok)
        self.assertIn("login", failed.error)


# ---------------------------------------------------------------------------------------------- controller
@requires_qt
class ControllerTests(unittest.TestCase):
    def setUp(self):
        from app.storage.library_store import LibraryStore

        self.app = _app()
        self.tmp = Path(tempfile.mkdtemp(prefix="cmp_v136_ctrl_"))
        self.store = LibraryStore(self.tmp / "library.db")

    def _controller(self, fetcher):
        from app.services.clipboard_import import ClipboardImportController

        return ClipboardImportController(fetcher=fetcher, store=self.store)

    def test_fetching_then_ready_saves_and_survives_restart(self):
        from app.services.clipboard_import import FETCHING, READY
        from app.storage.library_store import LibraryStore

        fetcher = GatedFetcher({IG_1: lambda u: _meta(u, likes=None)})
        controller = self._controller(fetcher)
        result = controller.import_text(IG_1)
        self.assertEqual(len(result.added), 1)
        item = result.added[0]
        self.assertEqual(item.state, FETCHING)
        self.assertLess(item.identifier, 0)
        # still fetching: the same link again is a duplicate ("fetching"), nothing new starts
        again = controller.import_text(IG_1)
        self.assertEqual((len(again.added), again.duplicates[0][1]), (0, "fetching"))
        fetcher.release()
        self.assertTrue(_wait(controller))
        self.assertIs(controller.items[0], item)
        self.assertEqual(item.state, READY)
        self.assertEqual((item.views, item.likes), (136_000, None))
        restarted = LibraryStore(self.tmp / "library.db")     # new instance = app restart
        records = restarted.list_videos()
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0].id, item.saved_id)
        self.assertEqual(records[0].url, "https://www.instagram.com/reel/ZQv136AAA1/")
        self.assertEqual((records[0].title, records[0].views, records[0].platform, records[0].creator_username),
                         ("He heard the treat bag", 136_000, "Instagram", "@zqv136creator"))
        # saved now: pasting it again is a "saved" duplicate
        third = controller.import_text("https://instagram.com/p/ZQv136AAA1")
        self.assertEqual((len(third.added), third.duplicates[0][1]), (0, "saved"))
        self.assertEqual(third.message(), "These videos are already in your library.")

    def test_failure_keeps_reason_and_retry_succeeds(self):
        from app.services.clipboard_import import FAILED, READY
        from app.services.video_media import VideoMeta

        attempts = {"n": 0}

        def flaky(url):
            attempts["n"] += 1
            if attempts["n"] == 1:
                return VideoMeta(False, url, error="the platform asked for a login (check Settings > Platform Accounts)")
            return _meta(url)

        controller = self._controller(flaky)
        item = controller.import_text(YT_1).added[0]
        self.assertTrue(_wait(controller))
        self.assertEqual(item.state, FAILED)
        self.assertIn("login", item.error)
        self.assertEqual(self.store.list_videos(), [])
        # a failed link is still on screen: pasting it again does not add a second card (use Retry)
        self.assertEqual(len(controller.import_text(YT_1).added), 0)
        self.assertTrue(controller.retry(item.identifier))
        self.assertTrue(_wait(controller))
        self.assertEqual(item.state, READY)
        self.assertEqual(len(self.store.list_videos()), 1)

    def test_empty_and_invalid_clipboard_messages(self):
        controller = self._controller(GatedFetcher())
        self.assertTrue(controller.import_text("   ").empty)
        self.assertIn("Clipboard is empty", controller.import_text("").message())
        result = controller.import_text("hello https://example.com/x https://www.instagram.com/someone/")
        self.assertEqual(result.added, [])
        self.assertEqual(result.message(), "No supported video links found in the clipboard.")


# ---------------------------------------------------------------------------------------------- page (Grid + List)
@requires_qt
class VideosPageClipboardTests(unittest.TestCase):
    def setUp(self):
        from app.pages.videos import VideosPage
        from app.storage.library_store import library_store

        self.app = _app()
        self.library = library_store()
        from app.services.clipboard_import import video_key

        ours = {video_key(url) for url in (IG_1, IG_2, YT_1, FB_1)}
        for record in self.library.list_videos():        # this module's own links: start clean
            if video_key(record.url) in ours:
                self.library.delete_video(record.id)
        self.page = VideosPage()
        self.page.set_view_mode("grid")
        self.page.resize(1500, 1000)
        self.page.show()
        self.app.processEvents()

    def tearDown(self):
        self.page.clipboard_import.pool.waitForDone(2000)
        self.page.close()
        self.page.deleteLater()
        self.app.processEvents()

    def test_add_button_has_no_popup_and_exact_tooltip(self):
        import app.pages.videos as videos

        self.assertFalse(hasattr(self.page, "open_add_dialog"))
        self.assertEqual(self.page.add_button.toolTip(), "Auto-fetches valid URLs from clipboard")
        self.assertEqual(self.page.add_button.objectName(), "AddCreatorButton")
        self.assertIn("Add Video", self.page.add_button.text())
        self.assertIn("Import Excel", self.page.import_button.text())
        self.assertTrue(hasattr(videos, "VideoDialog"))   # still used by the row menu's Edit Video

    def test_button_reads_clipboard_once(self):
        fetcher = GatedFetcher()
        self.page.clipboard_import.fetcher = fetcher
        QApplication.clipboard().setText(f"{IG_2}\n{FB_1}")
        self.page.add_button.click()
        self.assertEqual([item.url for item in self.page.clipboard_import.items],
                         ["https://www.instagram.com/p/ZQv136BBB2/", FB_1])
        fetcher.release()
        self.assertTrue(_wait(self.page.clipboard_import))
        QApplication.clipboard().setText("")
        self.page.add_button.click()
        self.assertIn("Clipboard is empty", self.page.last_toast_text)
        self.assertTrue(self.page.toast.isVisible())

    def test_fetching_card_then_ready_same_card_and_counts(self):
        from app.services.clipboard_import import READY

        fetcher = GatedFetcher({IG_1: lambda u: _meta(u, likes=None)})
        self.page.clipboard_import.fetcher = fetcher
        before_total = self.page.pagination.total if hasattr(self.page.pagination, "total") else None
        before_all = self.page.status_buttons["All Videos"].text()
        result = self.page.import_from_clipboard(IG_1)
        item = result.added[0]
        self.app.processEvents()
        card = self.page.import_card(item.identifier)
        self.assertIsNotNone(card)
        self.assertIs(card, self.page.grid.visible_cards()[0])            # on top of the grid
        self.assertEqual(card.import_state, "fetching")
        self.assertEqual(card.property("importState"), "fetching")
        self.assertTrue(card.thumb.spinner_running)
        self.assertEqual(card.thumb.state_badge.text(), "Fetching...")
        self.assertFalse(card.thumb.has_real_thumbnail)
        self.assertEqual((card.thumb.overlay.views_label.text(), card.thumb.overlay.likes_label.text()), ("—", "—"))
        self.assertTrue(all(not button.isEnabled() for button in card.buttons.values()))
        self.assertEqual(card.ensure_media(self.page.grid.provider), "")   # no media request while fetching
        self.assertEqual(self.page.status_buttons["All Videos"].text(), before_all)   # not counted until saved

        fetcher.release()
        self.assertTrue(_wait(self.page.clipboard_import))
        self.assertEqual(item.state, READY)
        ready = self.page.import_card(item.identifier)
        self.assertIs(ready, card)                                         # the SAME card widget, same place
        self.assertIs(self.page.grid.visible_cards()[0], card)
        self.assertEqual(card.import_state, "ready")
        self.assertEqual(card.thumb.state_badge.text(), "Ready")
        self.assertFalse(card.thumb.spinner_running)
        self.assertEqual(card.video.caption, "He heard the treat bag")
        self.assertEqual(card.thumb.overlay.views_label.text(), "136K")
        self.assertEqual(card.thumb.overlay.likes_label.text(), "—")       # missing count
        self.assertTrue(all(button.isEnabled() for button in card.buttons.values()))
        count = int(before_all.split("(")[1].rstrip(")"))
        self.assertEqual(self.page.status_buttons["All Videos"].text(), f"All Videos ({count + 1})")
        if before_total is not None:
            self.assertEqual(self.page.pagination.total, before_total + 1)
        self.assertIn(f"of {count + 1} videos", self.page.page_summary.text())
        saved = [record for record in self.library.list_videos() if record.id == item.saved_id]
        self.assertEqual(len(saved), 1)

    def test_failure_shows_reason_and_retry_in_grid_and_list(self):
        from app.services.video_media import VideoMeta

        calls = {"n": 0}

        def fetcher(url):
            calls["n"] += 1
            return VideoMeta(False, url, error="this video is private") if calls["n"] == 1 else _meta(url)

        self.page.clipboard_import.fetcher = fetcher
        item = self.page.import_from_clipboard(YT_1).added[0]
        self.assertTrue(_wait(self.page.clipboard_import))
        card = self.page.import_card(item.identifier)
        self.assertEqual(card.import_state, "failed")
        self.assertTrue(card.thumb.error_label.isVisibleTo(card))
        self.assertIn("this video is private", card.thumb.error_label.text())
        self.assertTrue(card.thumb.retry_button.isVisibleTo(card))
        self.assertEqual(card.thumb.state_badge.text(), "Failed")
        # same state in the List View: reason + Retry in the same row
        self.page.set_view_mode("list")
        self.app.processEvents()
        row = self.page.import_row(item.identifier)
        self.assertEqual(row, 0)
        cell = self.page.table.cellWidget(row, 3)
        self.assertEqual(cell.property("importState"), "failed")
        from PySide6.QtWidgets import QToolButton

        retry = self.page.table.cellWidget(row, 11).findChild(QToolButton, "VideoRowRetry")
        self.assertIsNotNone(retry)
        retry.click()
        self.assertTrue(_wait(self.page.clipboard_import))
        self.assertEqual(item.state, "ready")
        self.assertEqual(self.page.import_row(item.identifier), 0)
        self.assertEqual(self.page.table.cellWidget(0, 3).property("importState"), "ready")
        self.page.set_view_mode("grid")
        self.app.processEvents()
        self.assertEqual(self.page.import_card(item.identifier).import_state, "ready")

    def test_grid_and_list_share_one_state(self):
        fetcher = GatedFetcher()
        self.page.clipboard_import.fetcher = fetcher
        item = self.page.import_from_clipboard(IG_2).added[0]
        self.page.set_view_mode("list")
        self.app.processEvents()
        self.assertEqual(self.page.import_row(item.identifier), 0)
        self.assertEqual(self.page.table.cellWidget(0, 3).property("importState"), "fetching")
        # clicking Add Video in the List View with the same link adds nothing (one shared state)
        self.assertEqual(len(self.page.import_from_clipboard(IG_2).added), 0)
        self.assertIn("already fetching", self.page.last_toast_text)
        fetcher.release()
        self.assertTrue(_wait(self.page.clipboard_import))
        self.assertEqual(self.page.table.cellWidget(0, 3).property("importState"), "ready")
        self.page.set_view_mode("grid")
        self.app.processEvents()
        self.assertEqual(self.page.import_card(item.identifier).import_state, "ready")
        self.assertEqual(len(self.page.clipboard_import.items), 1)

    def test_saved_link_is_not_added_again_and_reloads_after_restart(self):
        from app.pages.videos import VideosPage
        from app.storage.library_store import LibraryStore

        fetcher = GatedFetcher()
        fetcher.release()
        self.page.clipboard_import.fetcher = fetcher
        item = self.page.import_from_clipboard(FB_1).added[0]
        self.assertTrue(_wait(self.page.clipboard_import))
        self.assertEqual(len(self.page.import_from_clipboard(FB_1 + "?mibextid=1").added), 0)
        self.assertIn("already in your library", self.page.last_toast_text)
        fresh = LibraryStore(self.library.path)
        self.assertIn(item.saved_id, [record.id for record in fresh.list_videos()])
        restarted = VideosPage()          # a new page = after restart: the video is a normal saved row
        self.assertIn(item.saved_id, [video.saved_id for video in restarted.videos])
        restarted.deleteLater()


if __name__ == "__main__":
    unittest.main()
