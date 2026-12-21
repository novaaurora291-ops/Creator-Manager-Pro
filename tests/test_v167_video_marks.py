"""Tests for v1.55.0 video status marks + hover download on the creator page (in-app browser).

- app.services.video_marks: link -> video key per platform, own-profile check, library index (Downloaded /
  Uploaded / Downloading + dates), status + mark + counts, pending NEW, card text / relative time, collect parsing,
  hover download requests, the injected overlay script (no innerHTML: YouTube Trusted Types).
- app.storage.marks_store: baseline visit (nothing NEW) -> later visits record NEW videos.
- app.widgets.video_marks.VideoMarksController with a fake web view: baseline, NEW, marks sent to the overlay,
  hover download request -> downloadRequested(url, resolution, again).
- app.services.download_queue.run_job: per-download resolution + "Download again" (old file set aside, restored on
  failure, removed on success).
- Creator Details "N new videos" card + Download new, CreatorsPage.download_new / download_from_page signals,
  VideosPage.download_urls queues through the normal pipeline (fake downloader, no network).

Everything runs in this module's own temporary CMP_DATA_DIR, removed afterwards.
"""

import os as _cmp_os  # v1.56.1: cmp_* temp folders of this module are removed when the tests end
import sys as _cmp_sys
_cmp_sys.path.insert(0, _cmp_os.path.dirname(_cmp_os.path.abspath(__file__)))
import _temp_cleanup  # noqa: E402,F401
import os

os.environ.setdefault("CMP_DEMO_DATA", "1")

import json
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
_TEMP = tempfile.TemporaryDirectory(prefix="cmp_tests_v167_", ignore_cleanup_errors=True)
_OLD_DATA_DIR = os.environ.get("CMP_DATA_DIR")
os.environ["CMP_DATA_DIR"] = _TEMP.name

try:
    from PySide6.QtCore import QObject
    from PySide6.QtWidgets import QApplication, QWidget

    QT_ERROR = ""
except ImportError as error:  # pragma: no cover
    QT_ERROR = str(error)

requires_qt = unittest.skipIf(bool(QT_ERROR), f"Qt not available on this machine: {QT_ERROR}")


def tearDownModule():
    import gc
    import shutil
    import time

    if not QT_ERROR and QApplication.instance() is not None:
        from PySide6.QtCore import QCoreApplication, QEvent

        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)   # pages -> their stores
    gc.collect()                       # sqlite connections still open keep creators.db locked on Windows
    if _OLD_DATA_DIR is None:
        os.environ.pop("CMP_DATA_DIR", None)
    else:
        os.environ["CMP_DATA_DIR"] = _OLD_DATA_DIR
    for _ in range(10):
        shutil.rmtree(_TEMP.name, ignore_errors=True)
        if not os.path.exists(_TEMP.name):
            break
        gc.collect()
        time.sleep(0.3)
    _TEMP.cleanup()


def _app():
    app = QApplication.instance() or QApplication(sys.argv[:1])
    if not app.styleSheet():
        app.setStyleSheet((ROOT / "app" / "styles" / "theme.qss").read_text(encoding="utf-8"))
    return app


class _Rec:
    def __init__(self, url, download_status="Pending", upload_status="Pending", downloaded_at="", uploaded_at=""):
        self.url, self.download_status, self.upload_status = url, download_status, upload_status
        self.downloaded_at, self.uploaded_at = downloaded_at, uploaded_at


class LinkKeyTests(unittest.TestCase):
    def test_platform_links(self):
        from app.services.video_marks import canonical_url, link_key

        self.assertEqual(link_key("https://www.youtube.com/watch?v=jNQXAC9IVRw&t=3"), "youtube:jNQXAC9IVRw")
        self.assertEqual(link_key("https://www.youtube.com/shorts/abcdefghijk"), "youtube:abcdefghijk")
        self.assertEqual(canonical_url("https://www.youtube.com/shorts/abcdefghijk?feature=x"),
                         "https://www.youtube.com/shorts/abcdefghijk")
        self.assertEqual(link_key("https://www.tiktok.com/@nasa/video/7301234567890123456?lang=en"),
                         "tiktok:7301234567890123456")
        self.assertEqual(link_key("https://www.instagram.com/reel/C1a2b3c4d5/"), "instagram:C1a2b3c4d5")
        self.assertEqual(link_key("https://www.instagram.com/nasa/reel/C1a2b3c4d5/"), "instagram:C1a2b3c4d5")
        self.assertEqual(link_key("https://www.instagram.com/p/DXyz12345/"), "instagram:DXyz12345")
        self.assertEqual(link_key("https://www.facebook.com/reel/1234567890123/?s=ifu"), "facebook:1234567890123")
        self.assertEqual(link_key("https://www.facebook.com/NASA/videos/987654321098/"), "facebook:987654321098")
        self.assertEqual(link_key("https://www.facebook.com/watch/?v=55555555555"), "facebook:55555555555")

    def test_non_video_links_have_no_key(self):
        from app.services.video_marks import link_key

        for href in ("https://www.youtube.com/@NASA/shorts", "https://www.youtube.com/watch?v=short",
                     "https://www.instagram.com/nasa/", "https://www.tiktok.com/@nasa", "https://vm.tiktok.com/ZMabc/",
                     "https://www.facebook.com/share/v/abc123/", "https://example.com/video/123", "", "javascript:0"):
            self.assertEqual(link_key(href), "", href)

    def test_on_profile(self):
        from app.services.video_marks import on_profile

        self.assertTrue(on_profile("https://www.youtube.com/@BestHaircuts/shorts", "https://www.youtube.com/@besthaircuts"))
        self.assertFalse(on_profile("https://www.youtube.com/shorts/abcdefghijk", "https://www.youtube.com/@BestHaircuts"))
        self.assertFalse(on_profile("https://www.youtube.com/@Other/shorts", "https://www.youtube.com/@BestHaircuts"))
        self.assertTrue(on_profile("https://www.instagram.com/nasa/reels/", "https://www.instagram.com/nasa/"))
        self.assertTrue(on_profile("https://m.facebook.com/NASA/videos/", "https://www.facebook.com/NASA"))
        self.assertTrue(on_profile("https://www.facebook.com/profile.php?id=42&sk=reels_tab",
                                   "https://www.facebook.com/profile.php?id=42"))
        self.assertFalse(on_profile("https://www.facebook.com/profile.php?id=43", "https://www.facebook.com/profile.php?id=42"))
        self.assertTrue(on_profile("https://www.youtube.com/channel/UC123/videos", "https://www.youtube.com/channel/UC123"))
        self.assertFalse(on_profile("https://www.tiktok.com/@nasa", "https://www.instagram.com/nasa"))


class StatusTests(unittest.TestCase):
    def setUp(self):
        from app.services import video_marks as vm

        self.vm = vm
        self.library = vm.library_index([
            _Rec("https://www.youtube.com/shorts/aaaaaaaaaaa", "Downloaded", downloaded_at="2026-12-14T10:00:00"),
            _Rec("https://youtu.be/bbbbbbbbbbb", "Downloaded", "Uploaded", "2026-12-10T10:00:00", "2026-12-14T09:00:00"),
            _Rec("https://www.youtube.com/watch?v=ccccccccccc", upload_status="Uploaded", uploaded_at="2026-12-13T09:00"),
            _Rec("https://www.youtube.com/watch?v=ddddddddddd", "Downloading"),
            _Rec("not a url"),
        ])

    def test_library_index_and_status(self):
        vm = self.vm
        new = {"youtube:eeeeeeeeeee", "youtube:aaaaaaaaaaa"}
        self.assertEqual(vm.status_for("youtube:aaaaaaaaaaa", self.library, new), vm.DOWNLOADED)   # dl beats NEW
        self.assertEqual(vm.status_for("youtube:bbbbbbbbbbb", self.library, new), vm.DONE)
        self.assertEqual(vm.status_for("youtube:ccccccccccc", self.library, new), vm.UPLOADED)
        self.assertEqual(vm.status_for("youtube:eeeeeeeeeee", self.library, new), vm.NEW)
        self.assertEqual(vm.status_for("youtube:fffffffffff", self.library, new), "")
        self.assertEqual(vm.mark_for("youtube:aaaaaaaaaaa", self.library, new), {"s": "dl", "d": "Dec 14", "b": 0})
        self.assertEqual(vm.mark_for("youtube:bbbbbbbbbbb", self.library, new)["d"], "Dec 14")   # uploaded date
        self.assertEqual(vm.mark_for("youtube:ddddddddddd", self.library, new), {"s": "", "d": "", "b": 1})
        self.assertEqual(vm.counts(["new", "dl", "done", "up", "", "new"]),
                         {"new": 2, "downloaded": 2, "uploaded": 2, "done": 1})

    def test_pending_new_and_card_text(self):
        vm = self.vm
        new = [{"key": "youtube:eeeeeeeeeee", "url": "u1", "first_seen": "2026-12-18T10:00:00"},
               {"key": "youtube:aaaaaaaaaaa", "url": "u2", "first_seen": "2026-12-18T10:00:00"}]
        self.assertEqual([v["url"] for v in vm.pending_new(new, self.library)], ["u1"])
        now = datetime(2026, 12, 20, 10, 0, 0)
        self.assertEqual(vm.new_card_text(3, "2026-12-18T09:00:00", now), "3 new videos since last check · 2 days ago")
        self.assertEqual(vm.new_card_text(1, "", now), "1 new video since last check")
        self.assertEqual(vm.relative_time("2026-12-20T09:59:30", now), "just now")
        self.assertEqual(vm.relative_time("2026-12-20T09:30:00", now), "30 min ago")
        self.assertEqual(vm.relative_time("2026-12-20T05:00:00", now), "5 h ago")
        self.assertEqual(vm.relative_time("2026-12-19T09:00:00", now), "yesterday")
        self.assertEqual(vm.relative_time("2026-10-01T09:00:00", now), "Oct 1")
        self.assertEqual(vm.short_date("bad"), "")

    def test_collect_and_requests(self):
        vm = self.vm
        raw = json.dumps({"href": "https://www.youtube.com/@x/shorts", "links": ["a", 3, "b"], "fresh": True,
                          "requests": [{"k": "youtube:aaaaaaaaaaa", "res": "720", "again": True},
                                       {"k": "youtube:bbbbbbbbbbb", "res": "4k"}, {"k": ""}, "junk"]})
        data = vm.parse_collect(json.dumps(raw))           # the plugin may hand back JSON-quoted text
        self.assertEqual(data["links"], ["a", "b"])
        self.assertTrue(data["fresh"])
        self.assertEqual(data["requests"], [{"key": "youtube:aaaaaaaaaaa", "resolution": "720", "again": True},
                                            {"key": "youtube:bbbbbbbbbbb", "resolution": "", "again": False}])
        self.assertEqual(vm.parse_collect("not json"), {"href": "", "links": [], "fresh": False, "requests": [], "actions": []})
        script = vm.apply_js({"h": "youtube:x"}, {"youtube:x": {"s": "new", "d": "", "b": 0}}, "1080")
        payload = json.loads(script[script.index("apply(") + 6: script.rindex(")")])
        self.assertEqual(payload["res"], "1080")
        self.assertEqual(payload["marks"]["youtube:x"]["s"], "new")

    def test_overlay_script(self):
        js = self.vm.MARKS_JS
        self.assertNotIn("innerHTML", js)                  # YouTube Trusted Types would throw
        for text in ("jumpNew", "flashKeys", "Hide done", "Download again", "Already downloaded", "download again?", "MutationObserver",
                     "requests", "cmp-dlbtn", "'1080'", "NEW", "Done"):
            self.assertIn(text, js)


class MarksStoreTests(unittest.TestCase):
    def test_baseline_then_new(self):
        from app.storage.marks_store import MarksStore, creator_key

        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
            store = MarksStore(Path(folder) / "marks.db")
            key = creator_key("youtube", "@BestHaircuts")
            self.assertEqual(key, "youtube:besthaircuts")
            self.assertTrue(store.start_check(key, "2026-12-18T10:00:00"))
            self.assertEqual(store.record_seen(key, {"youtube:a": "u_a", "youtube:b": "u_b"}, True), [])
            self.assertEqual(store.new_videos(key), [])
            self.assertFalse(store.start_check(key, "2026-12-20T10:00:00"))
            self.assertEqual(store.check(key)["first_checked"], "2026-12-18T10:00:00")
            self.assertEqual(store.check(key)["last_checked"], "2026-12-20T10:00:00")
            # v1.60.4: page order, top first - c above the known a is a NEW post; d below a is an older post the page
            # loaded later (lazy loading), never NEW; a batch with no known video at all (scrolled further) is old too
            added = store.record_seen(key, {"youtube:c": "u_c", "youtube:a": "u_a", "youtube:d": "u_d"}, False,
                                      "2026-12-20T10:00:01")
            self.assertEqual(added, ["youtube:c"])
            self.assertEqual(store.record_seen(key, {"youtube:e": "u_e"}, False), [])
            # pinned old post (b) on top, then a new post (f), then a known one (a): f is NEW
            self.assertEqual(store.record_seen(key, {"youtube:b": "", "youtube:f": "u_f", "youtube:a": ""}, False),
                             ["youtube:f"])
            self.assertEqual(store.record_seen(key, {"youtube:c": "u_c"}, False), [])     # seen once only
            self.assertEqual(store.new_videos(key)[-1], {"key": "youtube:c", "url": "u_c", "first_seen": "2026-12-20T10:00:01"})
            self.assertEqual(store.known_keys(key), {"youtube:a", "youtube:b", "youtube:c", "youtube:d", "youtube:e",
                                                     "youtube:f"})
            self.assertEqual(store.clear_new(key), 2)                                    # v1.60.4 "Not new"
            self.assertEqual(store.new_videos(key), [])
            store.forget_creator(key)
            self.assertIsNone(store.check(key))


@requires_qt
class ControllerTests(unittest.TestCase):
    class FakeView:
        def __init__(self):
            self.scripts = []
            self.reply = ""

        def runJavaScript(self, script, callback=None):
            self.scripts.append(script)
            if callback is not None:
                callback(self.reply)

    class FakePanel(QWidget):
        def __init__(self):
            super().__init__()
            self.view = ControllerTests.FakeView()

        def page_ready(self):
            return True

    def setUp(self):
        _app()
        from app.storage.marks_store import marks_store

        self.key = "youtube:ctrlcreator"
        marks_store().forget_creator(self.key)
        self.addCleanup(marks_store().forget_creator, self.key)

    def _controller(self):
        from app.widgets.video_marks import VideoMarksController

        panel = self.FakePanel()
        self.addCleanup(panel.deleteLater)
        controller = VideoMarksController(panel)
        controller.library = lambda: {}
        return panel, controller

    def test_baseline_new_marks_and_hover_request(self):
        panel, controller = self._controller()
        changed, requested = [], []
        controller.changed.connect(lambda: changed.append(1))
        controller.downloadRequested.connect(lambda *args: requested.append(args))
        profile = "https://www.youtube.com/@CtrlCreator"
        controller.begin(self.key, profile, "youtube")
        self.assertTrue(controller.baseline)
        controller.timer.stop()
        page = {"href": profile + "/shorts", "links": ["https://www.youtube.com/shorts/aaaaaaaaaaa",
                                                       "https://www.tiktok.com/@x/video/1234567890",
                                                       "https://www.youtube.com/@CtrlCreator/videos"]}
        script = controller.handle(page)
        self.assertIn('"youtube:aaaaaaaaaaa": {"s": ""', script)          # known, no mark, hover button only
        self.assertNotIn("tiktok:1234567890", controller.page_keys)       # other platform: ignored
        controller.begin(self.key, profile, "youtube")                    # second visit
        controller.timer.stop()
        self.assertFalse(controller.baseline)
        changed.clear()
        # v1.60.4: a new post is ABOVE the known ones (page order, top first)
        page["links"] = ["https://www.youtube.com/shorts/bbbbbbbbbbb", "https://www.youtube.com/shorts/aaaaaaaaaaa"]
        script = controller.handle(page)
        self.assertEqual(changed, [1])
        self.assertIn('"youtube:bbbbbbbbbbb": {"s": "new"', script)
        self.assertNotIn('"youtube:aaaaaaaaaaa": {"s": "new"', script)
        self.assertEqual(controller.handle({"href": page["href"], "links": []}), "")   # nothing changed: nothing sent
        # another creator's page: links are not recorded as known / NEW
        controller.handle({"href": "https://www.youtube.com/@Other", "links": ["https://www.youtube.com/shorts/ccccccccccc"]})
        from app.storage.marks_store import marks_store

        self.assertNotIn("youtube:ccccccccccc", marks_store().known_keys(self.key))
        # hover click queued in the page -> downloadRequested with the clean URL
        controller.handle({"href": page["href"], "links": [], "requests": [
            {"key": "youtube:bbbbbbbbbbb", "resolution": "720", "again": False},
            {"key": "youtube:zzzzzzzzzzz", "resolution": "", "again": True}]})
        self.assertEqual(requested, [("https://www.youtube.com/shorts/bbbbbbbbbbb", "720", False)])
        # a fresh document gets every mark again
        script = controller.handle({"href": page["href"], "links": [], "fresh": True})
        self.assertIn("youtube:aaaaaaaaaaa", script)
        self.assertIn("youtube:bbbbbbbbbbb", script)
        controller.end()
        self.assertFalse(controller.timer.isActive())

    def test_poll_runs_script_and_downloaded_mark(self):
        panel, controller = self._controller()
        controller.library = lambda: {"youtube:aaaaaaaaaaa": {"downloaded": True, "uploaded": False,
                                                              "downloaded_at": "2026-12-14T08:00:00"}}
        controller.begin(self.key, "https://www.youtube.com/@CtrlCreator", "youtube")
        controller.timer.stop()
        panel.show()
        panel.view.reply = json.dumps({"href": "https://www.youtube.com/@CtrlCreator/shorts",
                                       "links": ["https://www.youtube.com/shorts/aaaaaaaaaaa"]})
        controller.poll()
        self.assertTrue(panel.view.scripts[0].strip().startswith("(() =>"))
        self.assertIn('"s": "dl", "d": "Dec 14"', panel.view.scripts[-1])
        panel.hide()


class RunJobTests(unittest.TestCase):
    def _job(self, folder, **extra):
        from app.services.download_queue import DownloadJob

        return DownloadJob(1, "https://www.youtube.com/shorts/aaaaaaaaaaa", folder, "@x", "", **extra)

    def _caption(self, original, settings):
        from app.services import captions

        return captions.CaptionResult("cap", "original", original, "")

    def test_resolution_and_download_again(self):
        from app.services.download_queue import run_job
        from app.services.downloader import DownloadResult

        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
            old = Path(folder) / "yt_aaaaaaaaaaa.mp4"
            old.write_bytes(b"old")
            seen = []

            def fake(url, out_dir, progress=None, cancel=None, resolution=None):
                seen.append(resolution)
                target = Path(out_dir) / "yt_aaaaaaaaaaa.mp4"
                self.assertFalse(target.exists())          # the old file was set aside
                target.write_bytes(b"new")
                return DownloadResult(True, str(target), "aaaaaaaaaaa", "t", "c")

            result = run_job(self._job(folder, resolution="720", force=True), download_fn=fake, caption_fn=self._caption,
                             robust=False)
            self.assertTrue(result.ok)
            self.assertEqual(seen, ["720"])
            self.assertEqual(old.read_bytes(), b"new")
            self.assertFalse(Path(str(old) + ".cmp-old").exists())

            def broken(url, out_dir, progress=None, cancel=None, resolution=None):
                return DownloadResult(False, error="network")

            result = run_job(self._job(folder, force=True), download_fn=broken, caption_fn=self._caption, robust=False)
            self.assertFalse(result.ok)
            self.assertEqual(old.read_bytes(), b"new")     # restored after the failed retry
            self.assertFalse(Path(str(old) + ".cmp-old").exists())

    def test_no_force_keeps_existing_and_plain_fn(self):
        from app.services.download_queue import run_job
        from app.services.downloader import DownloadResult

        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
            calls = []

            def plain(url, out_dir, progress=None, cancel=None):     # no resolution parameter: not passed
                calls.append(url)
                target = Path(out_dir) / "yt_aaaaaaaaaaa.mp4"
                target.write_bytes(b"x")
                return DownloadResult(True, str(target), "a", "t", "c")

            result = run_job(self._job(folder, resolution="720"), download_fn=plain, caption_fn=self._caption,
                             robust=False)
            self.assertTrue(result.ok)
            self.assertEqual(len(calls), 1)


@requires_qt
class PagesTests(unittest.TestCase):
    def setUp(self):
        _app()

    def test_details_card(self):
        from app.data.sample_data import demo_creator_records
        from app.widgets.creator_details import CreatorDetailsPanel

        panel = CreatorDetailsPanel()
        self.addCleanup(panel.deleteLater)
        creator = demo_creator_records()[0]
        panel.set_creator(creator, [])
        self.assertTrue(panel.new_videos_card.isHidden())
        panel.set_new_videos(3, "3 new videos since last check · 2 days ago")
        self.assertFalse(panel.new_videos_card.isHidden())
        self.assertIn("3 new videos since last check", panel.new_videos_label.text())
        clicked = []
        panel.downloadNewRequested.connect(clicked.append)
        panel.download_new_button.click()
        self.assertEqual(clicked, [creator.username])
        panel.set_new_videos(3, "x", busy=True)
        self.assertFalse(panel.download_new_button.isEnabled())
        self.assertEqual(panel.download_new_button.text(), "Downloading…")
        panel.set_new_videos(0)
        self.assertTrue(panel.new_videos_card.isHidden())

    def test_creators_download_new_and_hover(self):
        from app.pages.creators import CreatorsPage
        from app.storage.marks_store import marks_store

        page = CreatorsPage()
        self.addCleanup(page.deleteLater)
        creator = next(c for c in page.creators if page.marks_target(c)[0])
        key, url, platform = page.marks_target(creator)
        self.addCleanup(marks_store().forget_creator, key)
        store = marks_store()
        store.start_check(key)
        store.start_check(key)
        video_url = {"instagram": "https://www.instagram.com/reel/NEWv167abc/",
                     "tiktok": "https://www.tiktok.com/@v167user/video/1670000000001",
                     "youtube": "https://www.youtube.com/shorts/newv167abcd",
                     "facebook": "https://www.facebook.com/reel/1670000000001"}[platform]
        from app.services.video_marks import link_key

        store.record_seen(key, {"old:v167": "u_old"}, True)
        store.record_seen(key, {link_key(video_url): video_url, "old:v167": "u_old"}, False)   # above a known one
        page.select_creator(creator.username)
        self.assertFalse(page.details.new_videos_card.isHidden())
        self.assertIn("1 new video since last check", page.details.new_videos_label.text())
        self.assertTrue(page.details.show_new_button.isEnabled())         # v1.60.4 Show new + Not new
        self.assertTrue(page.details.clear_new_button.isEnabled())
        emitted = []
        page.downloadUrlsRequested.connect(lambda *args: emitted.append(args))
        self.assertEqual(page.download_new(creator.username), 1)
        self.assertEqual(emitted[-1][2:], ([video_url], "", False))
        self.assertFalse(page.details.download_new_button.isEnabled())   # busy until the queue is empty
        page.library_changed(0)
        self.assertTrue(page.details.download_new_button.isEnabled())
        page.profile_browser.username = creator.username
        self.assertTrue(page.download_from_page(video_url, "720", True))
        self.assertEqual(emitted[-1][2:], ([video_url], "720", True))

    def test_videos_download_urls(self):
        from app.pages.videos import VideosPage
        from app.services import captions, download_settings
        from app.services.downloader import DownloadResult
        from app.storage.library_store import library_store

        download_settings.set_master_folder(str(Path(os.environ["CMP_DATA_DIR"]) / "v167_master"))
        page = VideosPage()
        self.addCleanup(page.deleteLater)
        calls = []

        def fake(url, out_dir, progress=None, cancel=None, resolution=None):
            calls.append((url, resolution))
            Path(out_dir).mkdir(parents=True, exist_ok=True)
            target = Path(out_dir) / "yt_v167abcdefg.mp4"
            target.write_bytes(b"x" * 32)
            return DownloadResult(True, str(target), "v167abcdefg", "t", "c")

        page.download_queue.download_fn = fake
        page.download_queue.caption_fn = lambda original, settings: captions.CaptionResult("c", "original", original, "")
        url = "https://www.youtube.com/shorts/v167abcdefg"
        self.assertEqual(page.download_urls("@v167creator", "YouTube", [url, url]), 1)
        page.flush_downloads()
        rows = [r for r in library_store().list_videos() if r.url == url]
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0].download_status, "Downloaded")
        self.assertTrue(rows[0].downloaded_at)
        self.assertEqual(page.download_urls("@v167creator", "YouTube", [url]), 0)      # already downloaded: skipped
        self.assertEqual(page.download_urls("@v167creator", "YouTube", [url], "720", True), 1)   # Download again
        page.flush_downloads()
        self.assertEqual(calls[-1], (url, "720"))
        self.assertEqual(len([r for r in library_store().list_videos() if r.url == url]), 1)


if __name__ == "__main__":
    unittest.main()
