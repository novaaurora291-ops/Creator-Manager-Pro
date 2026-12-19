"""v1.48.0 card download progress (owner mockup mock_6): ring / Queued / Downloaded / Failed + Retry on the Video
Manager grid cards, per-download Cancel, List View live text, and the Clipro download robustness (skip a file
already there, TikTok / Instagram pacing, 3 attempts on a network error, offline wait not counted).
Temp CMP_DATA_DIR + temp master folder; fake downloaders only, no network."""

import os as _cmp_os  # v1.56.1: cmp_* temp folders of this module are removed when the tests end
import sys as _cmp_sys
_cmp_sys.path.insert(0, _cmp_os.path.dirname(_cmp_os.path.abspath(__file__)))
import _temp_cleanup  # noqa: E402,F401
import os

os.environ.setdefault("CMP_DEMO_DATA", "1")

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
os.environ["CMP_DATA_DIR"] = tempfile.mkdtemp(prefix="cmp_tests_v158_")
os.environ["CMP_OFFLINE_MEDIA"] = "1"
if sys.platform == "win32":
    os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(os.environ.get("WINDIR", r"C:\\Windows"), "Fonts"))

from app.services import download_robust, download_settings  # noqa: E402
from app.services.download_queue import DownloadJob, DownloadQueue, run_job  # noqa: E402
from app.services.downloader import DownloadResult  # noqa: E402

MASTER = Path(os.environ["CMP_DATA_DIR"]) / "master"


def _app():
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


def _pump(ms: int = 50) -> None:
    from PySide6.QtWidgets import QApplication

    deadline = time.monotonic() + ms / 1000
    while time.monotonic() < deadline:
        QApplication.processEvents()
        time.sleep(0.005)


class RobustTests(unittest.TestCase):
    """Clipro ports in app/services/download_robust.py (Qt-free)."""

    def test_network_error_words(self):
        self.assertTrue(download_robust.looks_like_network_error("ERROR: Unable to download webpage: timed out"))
        self.assertTrue(download_robust.looks_like_network_error("[WinError 10054] connection reset by peer"))
        self.assertFalse(download_robust.looks_like_network_error("HTTP Error 404: Not Found (timed out)"))
        self.assertFalse(download_robust.looks_like_network_error("Video unavailable"))
        self.assertFalse(download_robust.looks_like_network_error(""))

    def test_three_attempts_on_network_error_then_fail(self):
        calls, sleeps, notes = [], [], []

        def fn(url, out_dir, progress=None, cancel=None):
            calls.append(url)
            return DownloadResult(False, error="network problem", raw_error="Read timed out")

        result = download_robust.download_with_retries(
            "https://www.youtube.com/watch?v=abcdefghijk", str(MASTER / "net"), fn, status=notes.append,
            sleep=sleeps.append, offline=lambda text: False)
        self.assertFalse(result.ok)
        self.assertEqual(len(calls), 3)
        self.assertEqual(round(sum(sleeps)), 6)           # 2 pauses of 3 s between the 3 attempts
        self.assertEqual(notes, ["Network error · retry 1/2", "Network error · retry 2/2"])

    def test_network_error_recovers_on_second_attempt(self):
        calls = []

        def fn(url, out_dir, progress=None, cancel=None):
            calls.append(1)
            if len(calls) == 1:
                return DownloadResult(False, error="x", raw_error="Connection reset by peer")
            return DownloadResult(True, "file.mp4")

        result = download_robust.download_with_retries("https://www.facebook.com/reel/123456789", str(MASTER),
                                                       fn, sleep=lambda s: None, offline=lambda t: False)
        self.assertTrue(result.ok)
        self.assertEqual(len(calls), 2)

    def test_other_errors_are_not_retried(self):
        calls = []

        def fn(url, out_dir, progress=None, cancel=None):
            calls.append(1)
            return DownloadResult(False, error="the video is unavailable", raw_error="Video unavailable")

        result = download_robust.download_with_retries("https://www.youtube.com/watch?v=abcdefghijk", str(MASTER),
                                                       fn, sleep=lambda s: None, offline=lambda t: False)
        self.assertFalse(result.ok)
        self.assertEqual(len(calls), 1)
        self.assertEqual(result.error, "the video is unavailable")

    def test_offline_wait_does_not_count_as_attempt(self):
        calls, notes = [], []
        state = {"offline_failures": 4}

        def fn(url, out_dir, progress=None, cancel=None):
            calls.append(1)
            if state["offline_failures"]:
                state["offline_failures"] -= 1
                return DownloadResult(False, error="x", raw_error="getaddrinfo failed")
            return DownloadResult(True, "ok.mp4")

        result = download_robust.download_with_retries(
            "https://www.youtube.com/watch?v=abcdefghijk", str(MASTER), fn, status=notes.append,
            sleep=lambda s: None, offline=lambda text: True, online=lambda: True)
        self.assertTrue(result.ok)
        self.assertEqual(len(calls), 5)                    # 4 offline failures + the good one (> 3 attempts)
        self.assertIn(download_robust.WAITING_TEXT, notes)

    def test_cancel_during_retry_pause(self):
        cancel = threading.Event()

        def fn(url, out_dir, progress=None, cancel=None):
            return DownloadResult(False, error="x", raw_error="timed out")

        def sleep(seconds):
            cancel.set()

        result = download_robust.download_with_retries("https://www.youtube.com/watch?v=abcdefghijk", str(MASTER),
                                                       fn, cancel=cancel, sleep=sleep, offline=lambda t: False)
        self.assertEqual(result.error, "cancelled")

    def test_pacing_tiktok_and_instagram_only(self):
        now = {"t": 100.0}
        pacer = download_robust.Pacer(clock=lambda: now["t"])
        self.assertEqual(pacer.delay("tiktok"), 0.0)
        second = pacer.delay("tiktok")
        self.assertGreaterEqual(second, 1.5)
        self.assertLessEqual(second, 2.5)
        third = pacer.delay("tiktok")
        self.assertGreaterEqual(third, second + 1.5)       # every parallel start gets its own slot
        self.assertEqual(pacer.delay("instagram"), 0.0)
        self.assertGreaterEqual(pacer.delay("instagram"), 0.8)
        self.assertEqual(pacer.delay("youtube"), 0.0)
        self.assertEqual(pacer.delay("youtube"), 0.0)
        self.assertEqual(pacer.delay("facebook"), 0.0)

    def test_pacing_waits_before_start_and_tiktok_cooldown(self):
        pacer = download_robust.Pacer(gaps={"tiktok": (2.0, 2.0)})
        waits = []
        ok = lambda url, out_dir, progress=None, cancel=None: DownloadResult(True, "a.mp4")  # noqa: E731
        url = "https://www.tiktok.com/@a/video/7300000000000000001"
        download_robust.download_with_retries(url, str(MASTER), ok, pacer=pacer, sleep=waits.append)
        self.assertEqual(waits, [])
        download_robust.download_with_retries(url + "2", str(MASTER), ok, pacer=pacer, sleep=waits.append)
        self.assertGreater(sum(waits), 1.5)

    def test_video_id_and_skip_existing(self):
        vid = download_robust.video_id_from_url
        self.assertEqual(vid("https://www.youtube.com/watch?v=dQw4w9WgXcQ&t=1", "youtube"), "dQw4w9WgXcQ")
        self.assertEqual(vid("https://youtu.be/dQw4w9WgXcQ", "youtube"), "dQw4w9WgXcQ")
        self.assertEqual(vid("https://www.youtube.com/shorts/abcDEF12345", "youtube"), "abcDEF12345")
        self.assertEqual(vid("https://www.tiktok.com/@x/video/7312345678901234567", "tiktok"), "7312345678901234567")
        self.assertEqual(vid("https://www.instagram.com/reel/C1a2B3c4D5e/", "instagram"), "C1a2B3c4D5e")
        self.assertEqual(vid("https://www.facebook.com/reel/1234567890", "facebook"), "1234567890")
        self.assertEqual(vid("https://www.facebook.com/page/videos/9876543210/", "facebook"), "9876543210")
        folder = MASTER / "skip"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "yt_dQw4w9WgXcQ.mp4").write_bytes(b"x" * 64)
        (folder / "yt_dQw4w9WgXcQ.txt").write_text("Kept caption #a\n", encoding="utf-8")
        called = []
        result = download_robust.download_with_retries(
            "https://www.youtube.com/watch?v=dQw4w9WgXcQ", str(folder),
            lambda *a, **k: called.append(1) or DownloadResult(False, error="should not run"))
        self.assertTrue(result.ok)
        self.assertTrue(result.already)
        self.assertEqual(called, [])
        # run_job keeps the caption sidecar of a file that was already there (no caption pipeline overwrite)
        job = DownloadJob(1, "https://www.youtube.com/watch?v=dQw4w9WgXcQ", str(folder))
        done = run_job(job, download_fn=lambda *a, **k: self.fail("no download"),
                       caption_fn=lambda *a, **k: self.fail("no caption pipeline"))
        self.assertTrue(done.ok)
        self.assertEqual(done.caption, "Kept caption #a")
        self.assertEqual((folder / "yt_dQw4w9WgXcQ.txt").read_text(encoding="utf-8").strip(), "Kept caption #a")


class QueueCancelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        _app()

    def test_cancel_queued_job_finishes_at_once(self):
        queue = DownloadQueue(1)
        gate = threading.Event()
        finished = {}
        queue.jobFinished.connect(lambda ident, result: finished.__setitem__(ident, result))

        def slow(url, out_dir, progress=None, cancel=None):
            while not gate.is_set():
                if cancel is not None and cancel.is_set():
                    return DownloadResult(False, error="cancelled")
                time.sleep(0.01)
            return DownloadResult(True, str(Path(out_dir) / "x.mp4"))

        queue.download_fn = slow
        queue.caption_fn = lambda *a, **k: __import__("app.services.captions", fromlist=["x"]).CaptionResult("", "none", "", "")
        out = str(MASTER / "q")
        queue.enqueue(DownloadJob(1, "https://www.youtube.com/watch?v=aaaaaaaaaaa", out))
        queue.enqueue(DownloadJob(2, "https://www.youtube.com/watch?v=bbbbbbbbbbb", out))
        deadline = time.monotonic() + 3
        while 1 not in queue.running and time.monotonic() < deadline:
            _pump(20)
        self.assertTrue(queue.is_queued(2))
        self.assertTrue(queue.cancel(2))
        self.assertEqual(finished[2].error, "cancelled")    # taken out of the pool, finished synchronously
        self.assertFalse(queue.is_active(2))
        # running job: cancel stops it at its next check
        self.assertTrue(queue.cancel(1))
        deadline = time.monotonic() + 3
        while 1 not in finished and time.monotonic() < deadline:
            _pump(20)
        self.assertEqual(finished[1].error, "cancelled")
        self.assertFalse(queue.cancel(99))
        gate.set()
        queue.shutdown(1000)

    def test_status_signal_and_parallel_setting(self):
        download_settings.set_parallel_downloads(5)
        self.assertEqual(download_settings.parallel_downloads(), 5)
        queue = DownloadQueue(download_settings.parallel_downloads())
        self.assertEqual(queue.pool.maxThreadCount(), 5)
        notes = []
        queue.jobStatus.connect(lambda ident, text: notes.append((ident, text)))
        state = {"n": 0}

        def flaky(url, out_dir, progress=None, cancel=None):
            state["n"] += 1
            if state["n"] == 1:
                return DownloadResult(False, error="x", raw_error="Read timed out")
            Path(out_dir).mkdir(parents=True, exist_ok=True)
            return DownloadResult(True, str(Path(out_dir) / "ok.mp4"))

        queue.download_fn = flaky
        queue.caption_fn = lambda *a, **k: __import__("app.services.captions", fromlist=["x"]).CaptionResult("", "none", "", "")
        original = download_robust.RETRY_DELAY_S
        offline = download_robust.offline_failure
        download_robust.offline_failure = lambda text: False
        try:
            queue.enqueue(DownloadJob(7, "https://www.youtube.com/watch?v=ccccccccccc", str(MASTER / "s")))
            deadline = time.monotonic() + 8
            while queue.is_active(7) and time.monotonic() < deadline:
                _pump(20)
        finally:
            download_robust.offline_failure = offline
        self.assertIn((7, "Network error · retry 1/2"), notes)
        self.assertEqual(download_robust.RETRY_DELAY_S, original)
        download_settings.set_parallel_downloads(3)


class CardStateTests(unittest.TestCase):
    """The four mock_6 states on a real VideosPage grid card + Retry / Cancel + List View text."""

    @classmethod
    def setUpClass(cls):
        _app()
        from app.storage.library_store import VideoRecord, library_store

        download_settings.set_master_folder(str(MASTER))
        store = library_store()
        cls.ids = {
            key: store.add_video(VideoRecord(creator_username="@cards.v158", platform="YouTube", title=key.title(),
                                             url=f"https://www.youtube.com/watch?v={key[:1] * 11}")).id
            for key in ("alpha", "bravo", "charlie", "delta")
        }

    def _page(self):
        from app.pages.videos import VideosPage

        page = VideosPage()
        page.resize(1500, 950)
        page.choose_asset = lambda handle, names: ""
        page.set_view_mode("grid")
        page.refresh_all()
        return page

    def _ident(self, key):
        from app.data.video_data import SAVED_VIDEO_OFFSET

        return SAVED_VIDEO_OFFSET + self.ids[key]

    def _show(self, page, *keys):
        """Put these library videos on the grid (deterministic, whatever page / filters the sample data uses)."""
        page.grid.set_videos([page._video(self._ident(key)) for key in keys])
        page._decorate_cards()
        return [page.grid.card_for(self._ident(key)) for key in keys]

    def test_states_on_card(self):
        from app.widgets.reels_grid import CreatorInfo, ReelCard
        from app.data.video_data import Video

        card = ReelCard()
        card.resize(300, 583)
        video = Video(1, "Caption", "@x", "", (), (), "YouTube", "", "1K", "1", "https://www.youtube.com/watch?v=x",
                      "Pending", "Pending", "", 0, "")
        card.set_video(video, CreatorInfo(video))
        card.set_card_width(300)
        self.assertEqual(card.download_state, "")
        card.set_progress(42)
        self.assertEqual((card.download_state, card.thumb.dl_state, card.thumb.dl_percent), ("downloading", "downloading", 42))
        self.assertTrue(card.thumb.queued_chip.isHidden())
        self.assertEqual(card.download_pill.text(), "Downloading")
        card.set_progress(None, queued=True)
        self.assertEqual(card.thumb.dl_state, "queued")
        self.assertFalse(card.thumb.queued_chip.isHidden())
        self.assertEqual(card.download_pill.text(), "Queued")
        card.set_progress(None)
        card.set_video(Video(**{**video.__dict__, "download_status": "Downloaded", "local_path": "C:/x.mp4"}),
                       CreatorInfo(video))
        self.assertEqual(card.thumb.dl_state, "downloaded")
        self.assertFalse(card.thumb.done_badge.isHidden())
        self.assertFalse(card.thumb.downloaded_chip.isHidden())
        self.assertTrue(card.failed_outline.isHidden())
        card.set_video(Video(**{**video.__dict__, "download_status": "Failed"}), CreatorInfo(video))
        self.assertEqual(card.thumb.dl_state, "failed")
        self.assertFalse(card.failed_outline.isHidden())
        self.assertTrue(card.thumb.done_badge.isHidden())
        # failed: a click on the red ring / Retry asks for the download again
        asked = []
        card.downloadRequested.connect(asked.append)
        card.thumb.retryClicked.emit()
        self.assertEqual(asked, [1])
        # an online (not in library) card shows no Downloaded / Failed state
        card.set_video(Video(**{**video.__dict__, "download_status": "Failed", "source": "online"}), CreatorInfo(video))
        self.assertEqual(card.thumb.dl_state, "")

    def test_ring_hit_and_cancel_menu(self):
        from PySide6.QtCore import QPointF
        from app.widgets.reels_grid import CreatorInfo, ReelCard
        from app.data.video_data import Video

        card = ReelCard()
        video = Video(5, "Caption", "@x", "", (), (), "YouTube", "", "1K", "1", "https://www.youtube.com/watch?v=x",
                      "Downloading", "Pending", "", 0, "")
        card.set_video(video, CreatorInfo(video))
        card.set_card_width(300)
        card.resize(card.size())
        card.thumb.resize(300, 533)
        card.set_progress(30)
        center = card.thumb.ring_rect().center()
        edge = QPointF(card.thumb.ring_rect().right() - 2, center.y())
        self.assertTrue(card.thumb._on_ring(edge))
        self.assertFalse(card.thumb._on_ring(QPointF(5, 5)))
        cancelled = []
        card.cancelRequested.connect(cancelled.append)
        menu = card.show_cancel_menu()
        self.assertIsNotNone(menu)
        texts = [action.text() for action in menu.actions() if action.text()]
        self.assertEqual(texts, ["Downloading 30%", "Cancel download"])
        menu.actions()[-1].trigger()
        self.assertEqual(cancelled, [5])
        menu.close()
        card.set_progress(None)
        self.assertIsNone(card.show_cancel_menu())      # nothing to cancel any more

    def test_page_cancel_retry_and_list_text(self):
        from app.storage.library_store import library_store

        page = self._page()
        gate = threading.Event()

        def slow(url, out_dir, progress=None, cancel=None):
            if progress:
                progress(37)
            while not gate.is_set():
                if cancel is not None and cancel.is_set():
                    return DownloadResult(False, error="cancelled")
                time.sleep(0.01)
            return DownloadResult(False, error="the video is unavailable")

        page.download_queue.set_parallel(1)
        page.download_queue.download_fn = slow
        page.download_queue.pacer = download_robust.Pacer(gaps={})
        orig_parallel = download_settings.parallel_downloads
        download_settings.parallel_downloads = lambda: 1
        try:
            alpha, bravo = self._ident("alpha"), self._ident("bravo")
            page.enqueue_downloads([alpha, bravo])
            deadline = time.monotonic() + 3
            while page.download_queue.progress.get(alpha, 0) < 37 and time.monotonic() < deadline:
                _pump(20)
            self.assertEqual(page.download_live_text(alpha), "37%")
            self.assertEqual(page.download_live_text(bravo), "Queued")
            card, queued_card = self._show(page, "alpha", "bravo")
            self.assertEqual(card.thumb.dl_state, "downloading")
            self.assertEqual(card.thumb.dl_percent, 37)
            self.assertEqual(queued_card.thumb.dl_state, "queued")
            # Cancel the queued one -> back to Pending at once
            self.assertTrue(page.cancel_download(bravo))
            _pump(30)
            self.assertEqual(page._video(bravo).download_status, "Pending")
            # the running one fails -> Failed state on its card, Retry queues it again
            gate.set()
            page.flush_downloads(5000)
            self.assertEqual(page._video(alpha).download_status, "Failed")
            self.assertEqual(library_store().get_video(self.ids["alpha"]).download_status, "Failed")
            card, = self._show(page, "alpha")
            self.assertEqual(card.thumb.dl_state, "failed")
            self.assertFalse(card.failed_outline.isHidden())

            def good(url, out_dir, progress=None, cancel=None):
                Path(out_dir).mkdir(parents=True, exist_ok=True)
                target = Path(out_dir) / "yt_ok_v158.mp4"
                target.write_bytes(b"x" * 32)
                return DownloadResult(True, str(target), "id", "T", "Caption #a")

            page.download_queue.download_fn = good
            card.thumb.retryClicked.emit()
            self.assertTrue(page.download_queue.is_active(alpha))
            page.flush_downloads(5000)
            self.assertEqual(page._video(alpha).download_status, "Downloaded")
            card, = self._show(page, "alpha")
            self.assertEqual(card.thumb.dl_state, "downloaded")
            # List View: the Download Status column shows the live text, then the status again
            page.set_view_mode("list")
            gate.clear()
            page.download_queue.download_fn = slow
            charlie = self._ident("charlie")
            page.enqueue_downloads([charlie])
            deadline = time.monotonic() + 3
            while page.download_queue.progress.get(charlie, 0) < 37 and time.monotonic() < deadline:
                _pump(20)
            page.refresh_all()
            cell = page.table.download_cells.get(charlie)
            if cell is None:      # not on the current table page: show it there
                page.table.set_videos([page._video(charlie)])
                cell = page.table.download_cells.get(charlie)
            self.assertEqual(cell.text(), "Downloading 37%")       # v1.48.1 mock_7 status cell
            self.assertTrue(page.cancel_download(charlie))
            page.flush_downloads(5000)
            self.assertEqual(page._video(charlie).download_status, "Pending")
        finally:
            gate.set()
            download_settings.parallel_downloads = orig_parallel
            page.download_queue.shutdown(1000)


if __name__ == "__main__":
    unittest.main()
