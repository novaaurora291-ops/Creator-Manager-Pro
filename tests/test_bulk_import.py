"""Tests for Add Creator > Auto Import (bulk): link detection, duplicates, file import, min followers,
queue persistence / resume and the pause / stop / retry state machine.

No network: every fetch / analysis / save is a fake. Data goes to a CMP_DATA_DIR temp folder.
"""

import os as _cmp_os  # v1.56.1: cmp_* temp folders of this module are removed when the tests end
import sys as _cmp_sys
_cmp_sys.path.insert(0, _cmp_os.path.dirname(_cmp_os.path.abspath(__file__)))
import _temp_cleanup  # noqa: E402,F401
import os

os.environ.setdefault("CMP_DEMO_DATA", "1")  # v1.46.2: these tests use the built-in sample data

import csv
import os
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
if not os.environ.get("CMP_DATA_DIR"):
    os.environ["CMP_DATA_DIR"] = tempfile.mkdtemp(prefix="cmp_tests_bulk_")
if sys.platform == "win32":
    os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(os.environ.get("WINDIR", r"C:\\Windows"), "Fonts"))

try:
    from PySide6.QtWidgets import QApplication

    QT_ERROR = ""
except ImportError as error:  # pragma: no cover
    QT_ERROR = str(error)

requires_qt = unittest.skipIf(bool(QT_ERROR), f"Qt not available on this machine: {QT_ERROR}")


def _app():
    return QApplication.instance() or QApplication([])


class LinkDetectionTests(unittest.TestCase):
    def test_detect_platforms_and_normalize(self):
        from app.services.import_links import detect_link

        cases = {
            "https://www.instagram.com/Braid.Studio/": ("instagram", "braid.studio"),
            "instagram.com/celestebarber?igsh=abc": ("instagram", "celestebarber"),
            "https://www.tiktok.com/@Khaby.Lame?lang=en": ("tiktok", "khaby.lame"),
            "https://m.tiktok.com/@fresh_fade/video/123": ("tiktok", "fresh_fade"),
            "https://www.youtube.com/@MrBeast/videos": ("youtube", "@mrbeast"),
            "https://youtube.com/channel/UCX6OQ3DkcsbYNE6H8uQQuVA": ("youtube", "channel/UCX6OQ3DkcsbYNE6H8uQQuVA"),
            "https://www.youtube.com/c/SomeBarber": ("youtube", "c/somebarber"),
            "https://www.youtube.com/user/OldName": ("youtube", "user/oldname"),
            "https://www.facebook.com/natgeo/": ("facebook", "natgeo"),
            "https://www.facebook.com/profile.php?id=100044623170418": ("facebook", "100044623170418"),
            "https://web.facebook.com/pg/SomePage/about": ("facebook", "somepage"),
        }
        for url, (platform, handle) in cases.items():
            with self.subTest(url=url):
                link = detect_link(url)
                self.assertEqual((link.platform, link.handle), (platform, handle))
        self.assertEqual(detect_link("https://www.youtube.com/@MrBeast").store_username, "mrbeast")
        self.assertEqual(detect_link("https://www.youtube.com/@MrBeast").url, "https://www.youtube.com/@MrBeast")

    def test_invalid_links(self):
        from app.services.import_links import LinkError, detect_link

        for bad in ("hello", "https://www.instagram.com/p/ABC123/", "https://www.tiktok.com/video/1",
                    "https://www.youtube.com/watch?v=abc", "https://example.com/user", "https://www.facebook.com/groups/x",
                    "https://www.facebook.com/profile.php?id=abc", "https://www.instagram.com/bad name!/"):
            with self.subTest(bad=bad):
                with self.assertRaises(LinkError):
                    detect_link(bad)

    def test_split_and_duplicates(self):
        from app.services.import_links import analyze_links, split_entries

        text = ("https://www.instagram.com/celestebarber/, https://www.instagram.com/braid.studio/\n"
                "https://www.tiktok.com/@khaby.lame https://www.instagram.com/Braid.Studio\n"
                "not-a-link\n\n https://www.youtube.com/@MrBeast ; https://www.facebook.com/natgeo")
        self.assertEqual(len(split_entries(text)), 7)
        saved = {("Instagram", "celestebarber")}
        report = analyze_links(text, lambda platform, name: (platform, name) in saved)
        self.assertEqual(len(report.valid), 4)
        self.assertEqual(len(report.duplicates), 2)  # 1 already saved + 1 repeated in list
        self.assertEqual(len(report.invalid), 1)
        self.assertEqual({entry.duplicate for entry in report.duplicates}, {"saved", "list"})
        counts = report.platform_counts()
        self.assertEqual((counts["instagram"], counts["tiktok"], counts["youtube"], counts["facebook"]), (1, 1, 1, 1))
        self.assertEqual(report.summary(), "4 valid links • 2 duplicates • 1 invalid")

    def test_parse_count(self):
        from app.services.import_links import parse_count

        self.assertEqual(parse_count("51M followers"), 51_000_000)
        self.assertEqual(parse_count("1,234"), 1234)
        self.assertEqual(parse_count("12.5K"), 12_500)
        self.assertEqual(parse_count("1.2 million subscribers"), 1_200_000)
        self.assertIsNone(parse_count("Unknown"))
        self.assertIsNone(parse_count(""))


class FileImportTests(unittest.TestCase):
    def setUp(self):
        self.folder = Path(tempfile.mkdtemp(prefix="cmp_bulk_files_"))

    def test_txt_and_csv(self):
        from app.services.import_links import extract_links_from_file

        txt = self.folder / "list.txt"
        txt.write_text("Creators:\nhttps://www.instagram.com/a.one/ great\nwww.tiktok.com/@b_two\n", encoding="utf-8")
        self.assertEqual(extract_links_from_file(txt), ["https://www.instagram.com/a.one/", "www.tiktok.com/@b_two"])
        path = self.folder / "list.csv"
        with open(path, "w", newline="", encoding="utf-8") as handle:
            writer = csv.writer(handle)
            writer.writerow(["name", "link", "notes"])
            writer.writerow(["A", "https://www.youtube.com/@abc", "see https://www.facebook.com/natgeo too"])
        self.assertEqual(extract_links_from_file(path), ["https://www.youtube.com/@abc", "https://www.facebook.com/natgeo"])

    def test_xlsx_any_cell(self):
        try:
            from openpyxl import Workbook
        except ImportError:
            self.skipTest("openpyxl not installed")
        from app.services.import_links import extract_links_from_file

        workbook = Workbook()
        sheet = workbook.active
        sheet["A1"] = "Creator"
        sheet["C5"] = "https://www.instagram.com/x.y/"
        second = workbook.create_sheet("More")
        second["B2"] = "profile: https://www.tiktok.com/@zz.top"
        path = self.folder / "list.xlsx"
        workbook.save(path)
        self.assertEqual(extract_links_from_file(path), ["https://www.instagram.com/x.y/", "https://www.tiktok.com/@zz.top"])


class ParserTests(unittest.TestCase):
    def test_tiktok_universal(self):
        from app.services.import_links import detect_link
        from app.services.platform_profiles import ProfileFetchError, parse_tiktok_universal

        html = ('<script id="__UNIVERSAL_DATA_FOR_REHYDRATION__" type="application/json">'
                '{"__DEFAULT_SCOPE__":{"webapp.user-detail":{"statusCode":0,"userInfo":{"user":{"uniqueId":"khaby.lame",'
                '"nickname":"Khabane lame","signature":"laugh","avatarLarger":"https://p16/a.jpg"},'
                '"stats":{"followerCount":162900000,"videoCount":1362}}}}}</script>')
        profile = parse_tiktok_universal(html, "khaby.lame")
        self.assertEqual((profile.followers, profile.posts_count, profile.display_name), (162_900_000, 1362, "Khabane lame"))
        missing = html.replace('"statusCode":0', '"statusCode":10221').replace('"uniqueId":"khaby.lame",', "")
        with self.assertRaises(ProfileFetchError) as caught:
            parse_tiktok_universal(missing, "nobody")
        self.assertEqual(caught.exception.kind, "not_found")
        _ = detect_link

    def test_youtube_channel(self):
        import json

        from app.services.import_links import detect_link
        from app.services.platform_profiles import parse_youtube_channel, youtube_video_titles

        data = {
            "metadata": {"channelMetadataRenderer": {"title": "MrBeast", "description": "SUBSCRIBE",
                                                     "vanityChannelUrl": "http://www.youtube.com/@MrBeast",
                                                     "avatar": {"thumbnails": [{"url": "https://yt3/a=s900"}]}}},
            "header": {"pageHeaderRenderer": {"content": {"metadataRows": [{"metadataParts": [
                {"text": {"content": "529M subscribers"}}, {"text": {"content": "1K videos"}}]}]}}},
            "contents": {"x": [{"videoRenderer": {"videoId": "1", "title": {"runs": [{"text": "Video one"}]}}}]},
        }
        html = f"<script>var ytInitialData = {json.dumps(data)};</script>"
        profile = parse_youtube_channel(html, detect_link("https://www.youtube.com/@MrBeast"))
        self.assertEqual((profile.handle, profile.followers, profile.followers_text, profile.posts_count),
                         ("mrbeast", 529_000_000, "529M", 1000))
        self.assertEqual(youtube_video_titles(html), ["Video one"])

    def test_facebook_page(self):
        from app.services.import_links import detect_link
        from app.services.platform_profiles import parse_facebook_page

        html = ('{"__typename":"User","name":"National Geographic","profilePicLarge":{"uri":"https:\\/\\/scontent\\/p.jpg"},'
                '"profile_social_context":{"content":[{"text":{"ranges":[],"text":"51M followers"}},{"text":{"text":"2 following"}}]}}'
                '"best_description":{"text":"Step into wonder"}')
        profile = parse_facebook_page(html, detect_link("https://www.facebook.com/natgeo"))
        self.assertEqual((profile.display_name, profile.followers, profile.followers_text, profile.bio),
                         ("National Geographic", 51_000_000, "51M", "Step into wonder"))
        self.assertEqual(profile.avatar_url, "https://scontent/p.jpg")


# ---------------------------------------------------------------------- queue engine with fakes
class FakeWorld:
    def __init__(self, followers=None, fail=(), gate: threading.Event | None = None):
        from app.services.platform_profiles import CreatorProfile

        self.Profile = CreatorProfile
        self.followers = followers or {}
        self.fail = set(fail)
        self.gate = gate
        self.saved: dict[tuple[str, str], SimpleNamespace] = {}
        self.fetches: list[str] = []
        self.lock = threading.Lock()
        self.analyses = 0
        self.max_parallel = 0
        self._parallel = 0
        self.photo_dir = Path(tempfile.mkdtemp(prefix="cmp_bulk_photos_"))

    def fetch(self, link):
        from app.services.platform_profiles import ProfileFetchError

        with self.lock:
            self.fetches.append(link.store_username)
            self._parallel += 1
            self.max_parallel = max(self.max_parallel, self._parallel)
        try:
            if self.gate is not None:
                self.gate.wait(5)
            else:
                time.sleep(0.02)
            if link.store_username in self.fail:
                raise ProfileFetchError("not found", "not_found")
            return self.Profile(platform=link.platform, handle=link.store_username, display_name=link.store_username.title(),
                                bio="Box braids tutorials", followers=self.followers.get(link.store_username, 50_000),
                                profile_url=link.url, picture_bytes=b"\xff\xd8fakejpeg")
        finally:
            with self.lock:
                self._parallel -= 1

    def analyze(self, bio, captions, username, hints):
        from app.services.creator_analysis import CreatorAnalysis

        with self.lock:
            self.analyses += 1
        return CreatorAnalysis("Protective & Textured", ["Box Braids"], ["Voice-over"], "English", "Unknown", "")

    def find(self, platform, username):
        return self.saved.get((platform, username.lstrip("@").lower()))

    def save(self, values, ai, existing_id):
        with self.lock:
            key = (values["platform"], values["username"].lstrip("@").lower())
            creator = SimpleNamespace(id=len(self.saved) + 1, photo_path=values["photo_path"], niche=values["niche"],
                                      sub_niches=values["sub_niches"], followers=values["followers"], display_name="")
            self.saved[key] = creator
            return creator

    def services(self):
        from app.services.import_queue import Services

        return Services(fetch=self.fetch, analyze=self.analyze, backend_ready=lambda: True, web_mode=lambda: True,
                        find_existing=self.find, save=self.save, photos_dir=lambda: self.photo_dir,
                        sleep=lambda seconds: time.sleep(min(seconds, 0.01)), backoff_scale=0)


def _wait(predicate, timeout=10.0):
    app = _app()
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        app.processEvents()
        if predicate():
            return True
        time.sleep(0.01)
    app.processEvents()
    return predicate()


LINKS = "\n".join([
    "https://www.instagram.com/one.a/", "https://www.instagram.com/two.b/", "https://www.tiktok.com/@three_c",
    "https://www.youtube.com/@fourd", "https://www.facebook.com/fivee", "https://www.instagram.com/one.a/",
    "garbage_line",
])


@requires_qt
class QueueTests(unittest.TestCase):
    def setUp(self):
        _app()
        from app.storage.import_queue_store import ImportQueueStore

        self.db = Path(tempfile.mkdtemp(prefix="cmp_bulk_db_")) / "creators.db"
        self.store = ImportQueueStore(self.db)

    def _queue(self, world, **settings):
        from app.services.import_links import analyze_links
        from app.services.import_queue import ImportQueue
        from app.storage.import_queue_store import ImportSettings

        queue = ImportQueue(self.store, world.services())
        queue.set_settings(ImportSettings(**settings))
        queue.add_links(analyze_links(LINKS, world.find))
        return queue

    def test_full_run_saves_and_flags(self):
        from app.storage import import_queue_store as qs

        world = FakeWorld(followers={"two.b": 900})
        world.saved[("Facebook", "fivee")] = SimpleNamespace(id=99, followers="1M", display_name="", niche="", sub_niches=(), photo_path="")
        queue = self._queue(world, workers=3, min_followers=1000)
        statuses = [row.status for row in queue.rows]
        self.assertEqual(statuses.count(qs.INVALID), 1)
        self.assertEqual(statuses.count(qs.DUPLICATE), 2)  # saved facebook + repeated instagram
        queue.start()
        self.assertTrue(_wait(lambda: queue.state == "finished"))
        by_handle = {row.handle: row for row in queue.rows if row.status != qs.INVALID and row.status != qs.DUPLICATE}
        self.assertEqual(by_handle["two.b"].status, qs.SKIPPED_MIN)
        self.assertEqual(by_handle["one.a"].status, qs.ADDED)
        self.assertEqual(by_handle["one.a"].niche, "Protective & Textured")
        self.assertEqual(by_handle["one.a"].ai_status, "analyzed")
        self.assertEqual(queue.counts()["added"], 3)
        self.assertNotIn(("Instagram", "two.b"), world.saved)
        self.assertLessEqual(world.max_parallel, 3)
        self.assertEqual(world.fetches.count("one.a"), 1)

    def test_pause_resume_stop_and_retry(self):
        from app.storage import import_queue_store as qs

        gate = threading.Event()
        world = FakeWorld(fail={"fourd"}, gate=gate)
        queue = self._queue(world, workers=1)
        queue.start()
        self.assertTrue(_wait(lambda: queue.counts()["processing"] == 1))
        queue.pause()
        gate.set()
        self.assertTrue(_wait(lambda: queue.counts()["processing"] == 0))
        self.assertEqual(queue.state, "paused")
        self.assertEqual(queue.counts()["added"], 1)
        queued_before = queue.counts()["queued"]
        self.assertGreater(queued_before, 0)
        _wait(lambda: False, 0.2)
        self.assertEqual(queue.counts()["queued"], queued_before)  # nothing new started while paused
        gate.clear()
        queue.resume()
        self.assertTrue(_wait(lambda: queue.counts()["processing"] == 1))
        queue.stop()
        self.assertEqual(queue.state, "stopping")
        gate.set()
        self.assertTrue(_wait(lambda: queue.state == "stopped"))
        self.assertEqual(queue.counts()["queued"], 0)
        self.assertTrue(any(row.status == qs.CANCELLED for row in queue.rows))
        queue.resume()  # re-queues the cancelled rows
        self.assertTrue(_wait(lambda: queue.state == "finished"))
        self.assertEqual(queue.counts()["failed"], 1)
        world.fail.clear()
        self.assertEqual(queue.retry_failed(), 1)
        self.assertTrue(_wait(lambda: queue.state == "finished"))
        self.assertEqual(queue.counts()["failed"], 0)
        self.assertEqual(queue.counts()["added"], 5)

    def test_persistence_and_restart_resume(self):
        from app.services.import_queue import ImportQueue
        from app.storage import import_queue_store as qs
        from app.storage.import_queue_store import ImportQueueStore

        world = FakeWorld()
        queue = self._queue(world, workers=2, min_followers=5)
        # simulate a crash: two rows were in flight when the app died
        queue.rows[0].status = qs.FETCHING
        queue.rows[1].status = qs.ANALYZING
        queue.rows[1].ai_status = "analyzing"
        self.store.save_rows(queue.rows[:2])
        restarted = ImportQueue(ImportQueueStore(self.db), world.services())
        self.assertTrue(restarted.restore())
        self.assertEqual(restarted.state, "paused")
        self.assertEqual(restarted.settings.min_followers, 5)
        self.assertEqual(restarted.settings.workers, 2)
        self.assertEqual([row.status for row in restarted.rows[:2]], [qs.QUEUED, qs.QUEUED])
        self.assertEqual(restarted.rows[1].ai_status, "queued")
        restarted.resume()
        self.assertTrue(_wait(lambda: restarted.state == "finished"))
        self.assertEqual(restarted.counts()["added"], 5)
        # failed rows survive a restart (Retry Failed), a fully finished queue is not offered again
        restarted.rows[0].status = qs.FAILED
        self.store.save_rows(restarted.rows[:1])
        kept = ImportQueue(ImportQueueStore(self.db), world.services())
        self.assertTrue(kept.restore())
        self.assertEqual(kept.counts()["failed"], 1)
        kept.rows[0].status = qs.ADDED
        self.store.save_rows(kept.rows[:1])
        again = ImportQueue(ImportQueueStore(self.db), world.services())
        self.assertFalse(again.restore())
        self.assertEqual(again.rows, [])

    def test_orphan_photos_from_a_crash_are_removed(self):
        from app.services.import_queue import ImportQueue
        from app.storage.creator_store import CreatorStore
        from app.storage.import_queue_store import ImportQueueStore

        CreatorStore(self.db)  # creators table in the same db
        world = FakeWorld()
        orphan = world.photo_dir / "tiktok_someone_20261203134500123456.jpg"
        manual = world.photo_dir / "instagram_kept_20261203134500.jpg"  # not a bulk-import name
        orphan.write_bytes(b"x")
        manual.write_bytes(b"x")
        ImportQueue(ImportQueueStore(self.db), world.services()).restore()
        self.assertFalse(orphan.exists())
        self.assertTrue(manual.exists())

    def test_review_before_saving(self):
        from app.storage import import_queue_store as qs

        world = FakeWorld()
        queue = self._queue(world, workers=2, review_before_saving=True)
        queue.start()
        self.assertTrue(_wait(lambda: queue.state == "finished"))
        ready = queue.ready_rows()
        self.assertEqual(len(ready), 5)
        self.assertEqual(world.saved, {})
        self.assertEqual(queue.save_ready(ready[0].id, None), "")
        queue.skip_ready(ready[1].id)
        self.assertEqual(queue.row(ready[0].id).status, qs.ADDED)
        self.assertEqual(queue.row(ready[1].id).status, qs.SKIPPED)
        self.assertEqual(len(world.saved), 1)

    def test_gemini_hiccup_is_retried(self):
        from app.services.creator_analysis import AnalysisError

        world = FakeWorld()
        original = world.analyze
        calls = {"n": 0}

        def flaky(*args):
            calls["n"] += 1
            if calls["n"] == 1:
                raise AnalysisError("Gemini returned an unreadable answer.")
            return original(*args)

        world.analyze = flaky
        queue = self._queue(world, workers=1)
        queue.start()
        self.assertTrue(_wait(lambda: queue.state == "finished"))
        self.assertEqual(queue.counts()["failed"], 0)
        self.assertEqual(queue.counts()["added"], 5)
        self.assertEqual(calls["n"], 6)

    def test_settings_bounds(self):
        from app.storage.import_queue_store import ImportSettings

        self.assertEqual(ImportSettings.from_dict({"workers": 50, "min_followers": -3}).workers, 10)
        self.assertEqual(ImportSettings.from_dict({"workers": 0}).workers, 1)
        defaults = ImportSettings()
        self.assertEqual((defaults.workers, defaults.review_before_saving, defaults.skip_duplicates), (3, False, True))


@requires_qt
class DialogTests(unittest.TestCase):
    def test_bulk_dialog_validation_and_layout(self):
        _app()
        from unittest import mock

        from app.pages.creator_dialog import CreatorDialog
        from app.services.import_queue import ImportQueue
        from app.storage.import_queue_store import ImportQueueStore

        world = FakeWorld()
        queue = ImportQueue(ImportQueueStore(Path(tempfile.mkdtemp(prefix="cmp_bulk_dlg_")) / "creators.db"), world.services())
        with mock.patch("app.pages.creator_dialog.QMessageBox"):
            dialog = CreatorDialog(duplicate_check=lambda platform, name: None, queue=queue)
            try:
                self.assertEqual(dialog.windowTitle(), "Bulk Import - Creator Manager Pro")
                self.assertEqual(dialog.mode, "auto")
                dialog.bulk.links_edit.setPlainText(LINKS)
                dialog.bulk._validate_links()
                self.assertIn("5 valid links", dialog.bulk.validation_label.text())
                self.assertIn("1 duplicate", dialog.bulk.validation_label.text())
                self.assertEqual(dialog.bulk.workers_spin.value(), 3)
                self.assertEqual((dialog.bulk.workers_spin.minimum(), dialog.bulk.workers_spin.maximum()), (1, 10))
                self.assertEqual(dialog.bulk.saving_mode_key(), "auto")  # defaults: auto-save verified creators
                for width in (1100, 1600):
                    dialog.resize(width, 860)
                    dialog._reflow(width)
                dialog.bulk.start_import()
                self.assertTrue(_wait(lambda: queue.state == "finished"))
                self.assertEqual(dialog.bulk.queue_table.rowCount(), 6)  # v1.10.0: invalid lines stay in the text box
                self.assertEqual(dialog.bulk.links_edit.toPlainText(), "garbage_line")
                self.assertIn("of 6 completed", dialog.bulk.progress_label.text())
                dialog.set_mode("manual")
                self.assertTrue(dialog.username_input.isVisibleTo(dialog))
            finally:
                dialog.deleteLater()


class FailingWorld(FakeWorld):
    """FakeWorld whose failing handles raise a specific (non-retryable) error text."""

    def __init__(self, errors: dict[str, tuple[str, str]], **kwargs):
        super().__init__(**kwargs)
        self.errors = dict(errors)

    def fetch(self, link):
        from app.services.platform_profiles import ProfileFetchError

        if link.store_username in self.errors:
            message, kind = self.errors[link.store_username]
            raise ProfileFetchError(message, kind)
        return super().fetch(link)


SESSION_EXPIRED = ("Your Instagram session has expired. Paste fresh cookies in Settings > Platform Accounts > Instagram.",
                   "login_required")
YT_NOT_FOUND = ("@fourd was not found on YouTube.", "not_found")


@requires_qt
class FooterFailureReasonTests(unittest.TestCase):
    """Import Queue footer (bottom-left): latest Failed row's short reason + red alert icon, else progress text."""

    def setUp(self):
        _app()
        from unittest import mock

        from app.storage.import_queue_store import ImportQueueStore

        self.db = Path(tempfile.mkdtemp(prefix="cmp_bulk_footer_")) / "creators.db"
        self.store = ImportQueueStore(self.db)
        patcher = mock.patch("app.widgets.bulk_import.QMessageBox")
        patcher.start()
        self.addCleanup(patcher.stop)
        self.panels = []

    def tearDown(self):
        for panel in self.panels:
            panel.deleteLater()
        _app().processEvents()

    def _panel(self, queue):
        from app.widgets.bulk_import import BulkImportPanel

        panel = BulkImportPanel(queue)
        self.panels.append(panel)
        return panel

    def _run(self, world, **settings):
        from app.services.import_links import analyze_links
        from app.services.import_queue import ImportQueue
        from app.storage.import_queue_store import ImportSettings

        queue = ImportQueue(self.store, world.services())
        panel = self._panel(queue)
        queue.set_settings(ImportSettings(**{"workers": 1, **settings}))
        queue.add_links(analyze_links(LINKS, world.find))
        queue.start()
        self.assertTrue(_wait(lambda: queue.state == "finished"))
        _app().processEvents()
        return queue, panel

    @staticmethod
    def _icon_is_red(panel) -> bool:
        image = panel.saved_icon.pixmap().toImage()
        for x in range(image.width()):
            for y in range(image.height()):
                color = image.pixelColor(x, y)
                if color.alpha() > 128 and color.red() > 150 and color.green() < 110 and color.blue() < 110:
                    return True
        return False

    @staticmethod
    def _icon_is_green(panel) -> bool:
        image = panel.saved_icon.pixmap().toImage()
        for x in range(image.width()):
            for y in range(image.height()):
                color = image.pixelColor(x, y)
                if color.alpha() > 128 and color.green() > 100 and color.red() < 110 and color.blue() < 80:
                    return True
        return False

    def test_short_reason_mapping_and_truncation(self):
        from app.widgets.bulk_import import REASON_MAX_CHARS, short_failure_reason

        cases = {
            (SESSION_EXPIRED[0], "instagram"): "Instagram session expired",
            ("@x was not found on Instagram.", "instagram"): "Instagram profile not found",
            ("TikTok is rate limiting (HTTP 429).", "tiktok"): "TikTok rate limited",
            ("Facebook asked for a login — refresh the Facebook cookies in Settings.", "facebook"): "Facebook login required",
            ("Facebook isn't connected — save Facebook cookies in Settings > Platform Accounts.", "facebook"):
                "Facebook not connected",
            ("Could not reach Instagram. Check your internet connection.", "instagram"): "Network error",
            ("AI analysis failed: Gemini returned an unreadable answer.", "youtube"): "Gemini error",
            ("AI analysis failed: Gemini quota exceeded. Try Reanalyze later.", "tiktok"): "Gemini quota exceeded",
            ("Unexpected error: boom", "instagram"): "Unexpected error",
            ("", ""): "Import failed",
        }
        for (error, platform), expected in cases.items():
            with self.subTest(error=error):
                self.assertEqual(short_failure_reason(error, platform), expected)
        long_text = "A very long unusual failure message that nobody mapped to anything at all, really"
        short = short_failure_reason(long_text, "instagram")
        self.assertTrue(short.endswith("…"))
        self.assertLessEqual(len(short), REASON_MAX_CHARS)

    def test_failure_shows_short_reason_and_red_icon(self):
        queue, panel = self._run(FailingWorld({"one.a": SESSION_EXPIRED}))
        self.assertEqual(queue.counts()["failed"], 1)
        self.assertEqual(panel.saved_label.text(), "Instagram session expired")
        self.assertIn(SESSION_EXPIRED[0], panel.saved_label.toolTip())
        self.assertTrue(self._icon_is_red(panel))
        self.assertFalse(self._icon_is_green(panel))

    def test_two_failures_show_latest_then_retry_restores_progress(self):
        world = FailingWorld({"one.a": SESSION_EXPIRED, "fourd": YT_NOT_FOUND})
        queue, panel = self._run(world)
        self.assertEqual(queue.counts()["failed"], 2)
        self.assertEqual(panel.saved_label.text(), "YouTube profile not found")  # fourd failed after one.a
        world.errors.clear()
        panel.retry_failed()
        self.assertTrue(_wait(lambda: queue.state == "finished" and queue.counts()["failed"] == 0))
        _app().processEvents()
        self.assertEqual(panel.saved_label.text(), "Progress saved • Resume any time")
        self.assertEqual(panel.saved_label.toolTip(), "")
        self.assertTrue(self._icon_is_green(panel))
        self.assertFalse(self._icon_is_red(panel))

    def test_removing_failed_rows_restores_progress(self):
        world = FailingWorld({"one.a": SESSION_EXPIRED, "fourd": YT_NOT_FOUND})
        queue, panel = self._run(world)
        from app.storage import import_queue_store as qs

        latest = next(row for row in queue.rows if row.handle == "fourd")
        queue.remove_row(latest.id)
        _app().processEvents()
        self.assertEqual(panel.saved_label.text(), "Instagram session expired")  # the remaining failure
        other = next(row for row in queue.rows if row.status == qs.FAILED)
        queue.remove_row(other.id)
        _app().processEvents()
        self.assertEqual(panel.saved_label.text(), "Progress saved • Resume any time")
        self.assertTrue(self._icon_is_green(panel))

    def test_restart_restores_queue_and_latest_failed_reason(self):
        import sqlite3

        from app.services.import_queue import ImportQueue
        from app.storage import import_queue_store as qs
        from app.storage.import_queue_store import ImportQueueStore

        world = FailingWorld({"one.a": SESSION_EXPIRED, "fourd": YT_NOT_FOUND})
        queue, _panel = self._run(world)
        rows = {row.handle: row for row in queue.rows}
        # the earlier-positioned row failed LAST: the restored footer must follow the stored failure time
        with sqlite3.connect(self.db) as db:
            db.execute("UPDATE import_queue SET updated_at = ? WHERE id = ?", ("2026-12-06T10:00:05", rows["one.a"].id))
            db.execute("UPDATE import_queue SET updated_at = ? WHERE id = ?", ("2026-12-06T10:00:01", rows["fourd"].id))
        restarted = ImportQueue(ImportQueueStore(self.db), world.services())
        self.assertTrue(restarted.restore())
        self.assertEqual(restarted.counts()["failed"], 2)
        self.assertEqual([row.error for row in restarted.rows if row.status == qs.FAILED],
                         [SESSION_EXPIRED[0], YT_NOT_FOUND[0]])
        panel = self._panel(restarted)
        _app().processEvents()
        self.assertEqual(panel.queue_table.rowCount(), len(restarted.rows))
        self.assertEqual(panel.saved_label.text(), "Instagram session expired")
        self.assertIn(SESSION_EXPIRED[0], panel.saved_label.toolTip())
        self.assertTrue(self._icon_is_red(panel))


if __name__ == "__main__":
    unittest.main(verbosity=2)
