"""Tests for v1.48.1:

- yt-dlp.exe engine (app/services/ytdlp_exe.py): options -> flags, install / update with checksum check (fake
  release, no network), library fallback, the exe stand-in's progress / info / lazy listing / temp cookie file (a
  Python child process plays the exe).
- Settings: the "Scraping" tab is merged into "Download" (no Cookies status card), one parallel control, yt-dlp card.
- Grid card player: volume popup above the volume icon, session volume, 0 = muted; footer Play starts on one press.
- Video Manager: 100 / page by default, sizes 25-500.
- List View (mock_7): status cell states + thumbnail ring + failed row tint, Retry / Cancel, row Download button,
  header master box selects the page in place, Download Selected / Download All from the List View.
- Dashboard: real creator photos (else initials), real video thumbnails, Videos / Pending counts from the library.

Temp CMP_DATA_DIR only; no network.
"""

import os

import hashlib
import http.cookiejar
import sys
import tempfile
import time
import unittest
from dataclasses import replace
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
if not os.environ.get("CMP_DATA_DIR"):
    os.environ["CMP_DATA_DIR"] = tempfile.mkdtemp(prefix="cmp_tests_v159_")
os.environ.setdefault("CMP_OFFLINE_MEDIA", "1")
if sys.platform == "win32":
    os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(os.environ.get("WINDIR", r"C:\\Windows"), "Fonts"))

from PySide6.QtCore import QEvent, QPoint, Qt  # noqa: E402
from PySide6.QtGui import QColor, QImage  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402


def _app():
    app = QApplication.instance() or QApplication(sys.argv[:1])
    if not app.styleSheet():
        app.setStyleSheet((ROOT / "app" / "styles" / "theme.qss").read_text(encoding="utf-8"))
    return app


def _pump(n: int = 5):
    app = _app()
    for _ in range(n):
        app.processEvents()
        time.sleep(0.01)


# --------------------------------------------------------------------------- yt-dlp.exe engine
class YtDlpExeTests(unittest.TestCase):
    def setUp(self):
        from app.services import ytdlp_exe

        self.mod = ytdlp_exe
        self.dir = tempfile.mkdtemp(prefix="cmp_v159_tools_")
        self.exe = Path(self.dir) / ytdlp_exe.EXE_NAME
        self.env = mock.patch.dict(os.environ, {"CMP_YTDLP_EXE": str(self.exe)})
        self.env.start()

    def tearDown(self):
        self.env.stop()

    def test_version_key_and_missing_exe_falls_back_to_library(self):
        self.assertEqual(self.mod.version_key("2026.11.23"), (2026, 11, 23, 0))
        self.assertGreater(self.mod.version_key("2026.12.01"), self.mod.version_key("2026.11.23.1"))
        self.assertEqual(self.mod.version_key("garbage"), ())
        self.assertEqual(self.mod.installed_version(), "")
        self.assertEqual(self.mod.backend(), "library")
        import yt_dlp

        self.assertIs(self.mod.youtube_dl_class(), yt_dlp.YoutubeDL)

    def test_options_become_flags(self):
        from app.services import downloader

        with mock.patch.object(self.mod, "supports_impersonate", return_value=True):
            opts = downloader.build_ydl_opts("youtube", self.dir)
            opts["impersonate"] = "chrome"
            args = self.mod.opts_to_args(opts)
        joined = " ".join(args)
        self.assertIn("--ignore-config", args)
        self.assertEqual(args[args.index("-o") + 1], opts["outtmpl"])
        for flag in ("--no-playlist", "--no-overwrites", "--windows-filenames", "--retries", "--socket-timeout"):
            self.assertIn(flag, args)
        self.assertIn("--remote-components ejs:github", joined)
        self.assertIn("--impersonate chrome", joined)
        listing = self.mod.opts_to_args({"extract_flat": True, "lazy_playlist": True, "playlistend": 30,
                                         "extractor_args": {"youtube": {"player_client": ["web", "tv"]}},
                                         "http_headers": {"User-Agent": "UA", "Accept": "x"}})
        self.assertIn("--flat-playlist", listing)
        self.assertIn("--lazy-playlist", listing)
        self.assertEqual(listing[listing.index("-I") + 1], ":30")
        self.assertEqual(listing[listing.index("--extractor-args") + 1], "youtube:player_client=web,tv")
        self.assertEqual(listing[listing.index("--user-agent") + 1], "UA")
        self.assertEqual(listing[listing.index("--add-header") + 1], "Accept:x")
        with mock.patch.object(self.mod, "supports_impersonate", return_value=False):
            self.assertNotIn("--impersonate", self.mod.opts_to_args({"impersonate": "chrome"}))

    def _fake_release(self, blob: bytes, tag: str = "2026.12.10", bad_sum: bool = False):
        digest = "0" * 64 if bad_sum else hashlib.sha256(blob).hexdigest()

        def fetch(url, _timeout=30):
            if url == self.mod.GITHUB_LATEST:
                return ('{"tag_name": "%s"}' % tag).encode()
            if url.endswith("SHA2-256SUMS"):
                return f"{digest}  {self.mod.ASSET_NAME}\nffff  other\n".encode()
            if url.endswith(self.mod.ASSET_NAME):
                return blob
            raise AssertionError(url)
        return fetch

    def test_install_when_missing_then_current(self):
        blob = b"MZ fake yt-dlp"
        versions = {}

        def fake_version(path=None):
            path = Path(path or self.exe)
            return "2026.12.10" if path.exists() and path.read_bytes() == blob else versions.get(str(path), "")

        with mock.patch.object(self.mod, "installed_version", side_effect=fake_version):
            result = self.mod.check_and_update(self._fake_release(blob))
            self.assertEqual(result["action"], "installed", result)
            self.assertEqual(self.exe.read_bytes(), blob)
            self.assertEqual(list(Path(self.dir).glob("*.new-*")), [])
            again = self.mod.check_and_update(self._fake_release(blob))
            self.assertEqual(again["action"], "current")

    def test_update_refuses_a_bad_checksum_and_keeps_the_old_exe(self):
        self.exe.write_bytes(b"MZ old")
        with mock.patch.object(self.mod, "installed_version", return_value="2026.01.01"):
            result = self.mod.check_and_update(self._fake_release(b"MZ new", bad_sum=True))
        self.assertEqual(result["action"], "failed")
        self.assertIn("SHA-256", result["error"])
        self.assertEqual(self.exe.read_bytes(), b"MZ old")
        log = Path(os.environ["CMP_DATA_DIR"]) / "logs" / "ytdlp.log"
        self.assertIn("update failed", log.read_text(encoding="utf-8"))

    def test_background_update_never_blocks(self):
        gate = __import__("threading").Event()
        with mock.patch.object(self.mod, "check_and_update", side_effect=lambda **_k: gate.wait(5) and {}
                               or {"action": "current", "version": "x", "latest": "x", "error": ""}):
            start = time.monotonic()
            thread = self.mod.start_background_update(force=True)
            self.assertLess(time.monotonic() - start, 0.5)
            self.assertTrue(self.mod.update_state()["running"])
            gate.set()
            thread.join(5)
        self.assertFalse(self.mod.update_state()["running"])
        with mock.patch.dict(os.environ, {"CMP_NO_YTDLP_UPDATE": "1"}):
            self.assertIsNone(self.mod.start_background_update())

    # ---- the exe stand-in, with a Python child process in place of yt-dlp.exe
    def _ydl(self, script: str, params=None):
        ydl = self.mod.ExeYoutubeDL(params or {})
        seen = {}

        def command(extra, url):
            folder = tempfile.mkdtemp(prefix="cmp_ytdlp_test_")
            ydl._temp_dirs.append(folder)
            seen["cookie"] = self.mod.write_cookie_file(ydl.cookiejar, folder)
            seen["extra"] = extra
            return [sys.executable, "-c", script], folder

        ydl._command = command
        return ydl, seen

    def test_download_parses_progress_and_final_info(self):
        script = ("import json,sys\n"
                  "for d in (0, 500, 1000):\n"
                  "    print('CMPP downloading|%d|1000|NA' % d, flush=True)\n"
                  "print('[download] other line')\n"
                  "print('CMPJ ' + json.dumps({'id': 'abc', 'title': 'T', 'requested_downloads': "
                  "[{'filepath': 'C:/x/yt_abc.mp4'}]}), flush=True)\n")
        ticks = []
        ydl, seen = self._ydl(script, {"progress_hooks": [lambda d: ticks.append(
            (d["status"], d["downloaded_bytes"], d["total_bytes"]))]})
        cookie = http.cookiejar.Cookie(0, "sid", "SECRETVALUE", None, False, ".youtube.com", True, True, "/", True,
                                       True, None, False, None, None, {})
        with ydl:
            ydl.cookiejar.set_cookie(cookie)
            info = ydl.extract_info("https://www.youtube.com/watch?v=abc", download=True)
            cookie_file = seen["cookie"]
            self.assertTrue(Path(cookie_file).is_file())
        self.assertFalse(Path(cookie_file).exists())                         # deleted right after the run
        self.assertEqual(info["id"], "abc")
        self.assertEqual(ticks, [("downloading", 0.0, 1000.0), ("downloading", 500.0, 1000.0),
                                 ("downloading", 1000.0, 1000.0)])
        self.assertIn("--progress-template", seen["extra"])
        self.assertEqual(self.mod._active, 0)

    def test_download_error_and_cancel(self):
        ydl, _ = self._ydl("import sys\nprint('ERROR: [youtube] abc: Video unavailable')\nsys.exit(1)\n")
        with ydl, self.assertRaises(self.mod.ExeError) as caught:
            ydl.extract_info("https://www.youtube.com/watch?v=abc")
        self.assertIn("Video unavailable", str(caught.exception))
        from app.services.downloader import Cancelled

        event = __import__("threading").Event()
        event.set()
        ydl, _ = self._ydl("import time\ntime.sleep(20)\n")
        ydl.cancel_event = event
        start = time.monotonic()
        with ydl, self.assertRaises(Cancelled):
            ydl.extract_info("https://www.youtube.com/watch?v=abc")
        self.assertLess(time.monotonic() - start, 5)

    def test_lazy_listing_streams_and_stops(self):
        script = ("import json,time\n"
                  "for n in range(1000):\n"
                  "    print(json.dumps({'_type': 'url', 'id': 'v%04d' % n, 'playlist_id': 'UC1', "
                  "'url': 'https://www.youtube.com/shorts/v%04d' % n}), flush=True)\n"
                  "    time.sleep(0.01)\n")
        ydl, seen = self._ydl(script, {"extract_flat": True, "lazy_playlist": True})
        start = time.monotonic()
        with ydl:
            info = ydl.extract_info("https://www.youtube.com/@x/shorts", download=False, process=False)
            first = []
            for entry in info["entries"]:
                first.append(entry["id"])
                if len(first) == 5:
                    break
        self.assertEqual(first, ["v0000", "v0001", "v0002", "v0003", "v0004"])
        self.assertLess(time.monotonic() - start, 5)                          # not all 1000 lines
        self.assertEqual(seen["extra"], ["-j"])
        single, _ = self._ydl("import json\nprint(json.dumps({'id': 'one', 'view_count': 5, 'like_count': 2}))\n")
        with single:
            data = single.extract_info("https://www.tiktok.com/@x/video/1", download=False)
        self.assertEqual((data["id"], data["view_count"]), ("one", 5))


# --------------------------------------------------------------------------- Settings > Download
class SettingsDownloadTabTests(unittest.TestCase):
    def test_one_download_tab_without_cookie_status(self):
        _app()
        from app.pages.settings import ACTIVE_TABS, SettingsPage

        self.assertEqual(ACTIVE_TABS, ("Platform Accounts", "Download"))
        page = SettingsPage()
        self.assertNotIn("Scraping", page.settings_tabs)
        page.show_settings_tab("Download")
        panel = page.download_panel
        for card in (panel.downloads_card, panel.engine_card, panel.override_card, panel.filter_card,
                     panel.captions_card):
            self.assertTrue(card.isVisibleTo(page))
        titles = [label.text() for label in panel.findChildren(__import__("PySide6.QtWidgets").QtWidgets.QLabel)]
        self.assertNotIn("Cookies status", titles)
        self.assertIn("yt-dlp engine", titles)
        self.assertFalse(hasattr(page.downloads_card, "parallel_combo"))          # one parallel control only
        self.assertEqual(len([w for w in panel.findChildren(__import__("PySide6.QtWidgets").QtWidgets.QSlider)
                              if w.objectName() == "ParallelSlider"]), 1)
        panel.engine_card._show({"version": "2026.12.10", "action": "current", "done": True})
        self.assertEqual(panel.engine_card.version_label.text(), "2026.12.10")
        self.assertEqual(panel.engine_card.state_label.text(), "Up to date")
        panel.engine_card._show({"version": "", "action": "failed", "error": "x", "done": True})
        self.assertIn("built-in library", panel.engine_card.version_label.text())
        with mock.patch("app.services.ytdlp_exe.start_background_update", return_value=object()) as start:
            panel.engine_card.update_button.click()
        self.assertTrue(start.call_args.kwargs["force"])
        self.assertFalse(panel.engine_card.update_button.isEnabled())


# --------------------------------------------------------------------------- grid card player + page size
class _VideoPageCase(unittest.TestCase):
    TAG = "zqv159"

    @classmethod
    def setUpClass(cls):
        _app()
        from app.storage.library_store import VideoRecord, library_store

        cls.ids = {}
        for name in ("alpha", "bravo", "charlie"):
            cls.ids[name] = library_store().add_video(VideoRecord(
                creator_username=f"@{name}159", platform="", title=f"{cls.TAG} {name}",
                url=f"https://www.youtube.com/shorts/{cls.TAG}{name[:3]}", views=10, likes=1,
                download_status="Pending", upload_status="Pending", niche=""))

    def setUp(self):
        from app.services.video_media import StreamInfo

        self.pages = []
        self.patch = mock.patch("app.widgets.reels_grid.ReelInlinePlayer.resolver",
                                mock.Mock(return_value=StreamInfo(False, error="test: no stream")))
        self.patch.start()

    def tearDown(self):
        self.patch.stop()
        for page in self.pages:
            page.grid.inline_player.stop()
            page.download_queue.shutdown(1000)
            page.close()
            page.deleteLater()
        _pump()

    def page(self, mode="grid", width=1700, height=1400):
        from app.pages.videos import VideosPage

        page = VideosPage()
        page.set_view_mode(mode)
        page.resize(width, height)
        page.show()
        page.search.setText(self.TAG)
        _pump(10)
        self.pages.append(page)
        return page

    def card(self, page, part):
        return next(c for c in page.grid.visible_cards() if part in c.video.username)

    def ident(self, page, part):
        return next(v.identifier for v in page.videos if part in v.username)


class GridPlayerTests(_VideoPageCase):
    def test_volume_popup_session_volume_and_mute(self):
        from app.widgets import reels_grid

        page = self.page()
        first = self.card(page, "alpha")
        first.buttons["play"].click()
        _pump()
        player = page.grid.inline_player
        bar = first.thumb.mini_bar
        self.assertTrue(first.thumb.inline)
        popup = bar.volume_popup
        self.assertIs(popup.parentWidget(), first.thumb)
        self.assertTrue(popup.isHidden())
        QApplication.sendEvent(bar.mute_button, QEvent(QEvent.Type.Enter))
        self.assertTrue(popup.isVisibleTo(first.thumb))
        self.assertLessEqual(popup.geometry().bottom(), bar.y())             # above the bar
        mute_center = bar.mute_button.mapTo(first.thumb, bar.mute_button.rect().center()).x()
        self.assertLessEqual(abs(popup.geometry().center().x() - mute_center), 2)
        self.assertEqual(popup.slider.value(), reels_grid.DEFAULT_VOLUME)
        popup.slider.setValue(35)
        self.assertEqual(player.volume, 35)
        self.assertAlmostEqual(player.audio.volume(), 0.35, places=2)
        self.assertFalse(player.muted)
        popup.slider.setValue(0)
        self.assertTrue(player.muted)
        self.assertEqual(bar.mute_button.toolTip(), "Unmute")
        bar.mute_button.click()                                              # unmute from 0 -> a usable level
        self.assertFalse(player.muted)
        self.assertEqual(player.volume, 50)
        bar.mute_button.click()
        self.assertTrue(player.muted)
        bar.mute_button.click()
        popup.slider.setValue(62)
        second = self.card(page, "bravo")                                    # remembered for the session
        second.buttons["play"].click()
        _pump()
        self.assertEqual(second.thumb.mini_bar.volume_popup.slider.value(), 62)
        self.assertTrue(popup.isHidden())                                    # the first card's popup closed
        self.assertEqual(reels_grid._session_volume["value"], 62)

    def test_footer_play_starts_on_a_single_press(self):
        page = self.page()
        card = self.card(page, "charlie")
        QTest.mousePress(card.buttons["play"], Qt.MouseButton.LeftButton)
        _pump()
        self.assertTrue(card.thumb.inline)
        self.assertEqual(page.grid.inline_player.identifier, card.video.identifier)
        QTest.mouseRelease(card.buttons["play"], Qt.MouseButton.LeftButton)
        _pump()
        self.assertEqual(page.grid.inline_player.identifier, card.video.identifier)   # the release does nothing more
        point = card.buttons["play"].mapTo(page.window(), card.buttons["play"].rect().center())
        page.grid.inline_player.stop()
        page.grid.ensureWidgetVisible(card.buttons["play"], 40, 60)
        _pump()
        point = card.buttons["play"].mapTo(page.window(), card.buttons["play"].rect().center())
        QTest.mouseClick(page.window().windowHandle(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
                         point)
        _pump()
        self.assertTrue(card.thumb.inline)

    def test_default_page_size_100_and_sizes_up_to_500(self):
        from app.pages.videos import VIDEO_DEFAULT_PAGE_SIZE, VIDEO_PAGE_SIZES

        self.assertEqual(VIDEO_DEFAULT_PAGE_SIZE, 100)
        self.assertEqual(VIDEO_PAGE_SIZES, (25, 50, 100, 200, 500))
        for mode in ("grid", "list"):
            page = self.page(mode)
            bar = page.pagination
            self.assertEqual(page.rows_per_page, 100)
            self.assertEqual(bar.size_combo.currentText(), "100 / page")
            self.assertEqual([bar.size_combo.itemData(i) for i in range(bar.size_combo.count())],
                             [25, 50, 100, 200, 500])
            bar.size_combo.setCurrentIndex(bar.size_combo.findData(500))
            _pump()
            self.assertEqual(page.rows_per_page, 500)


# --------------------------------------------------------------------------- List View (mock_7)
class ListViewDownloadTests(_VideoPageCase):
    def table_with_states(self, states):
        from app.widgets.video_table import VideoTable

        page = self.page("list")
        table = VideoTable()
        table.download_state_for = lambda identifier: states.get(identifier, ("", 0, "", "Pending"))
        table.resize(1500, 600)
        videos = [v for v in page.videos if self.TAG in v.caption]
        table.set_videos(videos)
        table.show()
        _pump()
        self.addCleanup(table.deleteLater)
        return table, videos

    def test_status_cell_states_ring_and_failed_tint(self):
        table, videos = self.table_with_states({})
        a, b, c = (v.identifier for v in videos[:3])
        table.download_state_for = lambda identifier: {a: ("downloading", 42, "", "Downloading"),
                                                       b: ("queued", 0, "", "Downloading"),
                                                       c: ("failed", 0, "", "Failed")}.get(identifier)
        for identifier in (a, b, c):
            table.set_download_text(identifier, "")
        self.assertEqual(table.download_cells[a].text(), "Downloading 42%")
        self.assertEqual(table.download_cells[a].bar.value(), 42)
        self.assertTrue(table.download_cells[a].bar.isVisibleTo(table.download_cells[a]))
        self.assertEqual(table.thumb_cells[a].dl_state, "downloading")
        self.assertEqual(table.thumb_cells[a].dl_percent, 42)
        self.assertEqual(table.download_cells[b].text(), "Queued")
        self.assertTrue(table.download_cells[b].queued_chip.isVisibleTo(table.download_cells[b]))
        self.assertEqual(table.download_cells[c].text(), "Failed · Retry")
        self.assertTrue(table.row_tinted(c))
        self.assertFalse(table.row_tinted(a))
        retried, cancelled = [], []
        table.downloadRequested.connect(retried.append)
        table.cancelRequested.connect(cancelled.append)
        table.download_cells[c].retry_button.click()
        self.assertEqual(retried, [c])
        menu = table.download_cells[b].show_cancel_menu()
        self.assertEqual(menu.objectName(), "ReelCancelMenu")
        menu.actions()[-1].trigger()
        self.assertEqual(cancelled, [b])
        menu.close()
        table._thumb_clicked(c)                                              # failed thumbnail = retry
        self.assertEqual(retried, [c, c])
        table.download_state_for = lambda identifier: ("downloaded", 0, "", "Downloaded") if identifier == c else None
        table.set_download_text(c, "")
        self.assertEqual(table.download_cells[c].text(), "Downloaded")
        self.assertFalse(table.row_tinted(c))
        self.assertEqual(table.thumb_cells[c].dl_state, "downloaded")
        table.download_state_for = lambda identifier: ("", 0, "", "Pending")
        table.set_download_text(a, "")
        self.assertEqual(table.download_cells[a].text(), "Pending")          # back to the plain status pill

    def test_row_download_button_and_master_box(self):
        page = self.page("list")
        table = page.table
        queued = []
        page.enqueue_downloads = lambda ids, announce=True: (queued.append(list(ids)), 0)[1]
        from PySide6.QtWidgets import QToolButton

        rows = [v.identifier for v in table.videos]
        button = next(b for b in table.cellWidget(0, 11).findChildren(QToolButton)
                      if b.objectName() == "VideoRowDownload")
        self.assertEqual(button.toolTip(), "Download this video")
        button.click()
        self.assertEqual(queued, [[rows[0]]])
        boxes_before = dict(table.row_checkboxes)
        table.select_all.click()
        self.assertEqual(table.checked_ids, set(rows))
        self.assertTrue(all(box.isChecked() for box in table.row_checkboxes.values()))
        self.assertEqual(table.row_checkboxes, boxes_before)                  # in place: no rebuild
        self.assertTrue(page.bulk_bar.isVisibleTo(page))
        page.bulk_download()                                                  # Download Selected
        self.assertEqual(sorted(queued[-1]), sorted(rows))
        table.select_all.click()
        self.assertEqual(table.checked_ids, set())
        self.assertFalse(any(box.isChecked() for box in table.row_checkboxes.values()))
        page.download_all_button.click()                                      # Download All (current filters)
        self.assertEqual(sorted(queued[-1]), sorted(rows))

    def test_page_state_source(self):
        page = self.page("list")
        identifier = self.ident(page, "alpha")
        self.assertEqual(page.download_state_for(identifier)[0], "")
        with mock.patch.object(page.download_queue, "running", {identifier}), \
                mock.patch.dict(page.download_queue.progress, {identifier: 57}):
            self.assertEqual(page.download_state_for(identifier)[:2], ("downloading", 57))


# --------------------------------------------------------------------------- All Creators lists every saved creator
class AllCreatorsDropdownTests(_VideoPageCase):
    def test_every_saved_creator_listed_with_photo_count_and_search(self):
        from app.data.sample_data import Creator
        from app.storage.creator_store import creator_store

        photo = Path(tempfile.mkdtemp(prefix="cmp_v159_cp_")) / "p.png"
        image = QImage(40, 40, QImage.Format.Format_RGB32)
        image.fill(QColor("#884422"))
        image.save(str(photo))
        for name, path in (("zqnovideo_one", str(photo)), ("zqnovideo_two", "")):
            creator_store().add(Creator(username=name, niche="", followers="1K", views="0", videos=0, pending=0,
                                        avatar=0, platform="TikTok", photo_path=path, source="manual"))
        page = self.page()
        button = page.filter_combos["creator"]
        names = button.usernames()
        self.assertIn("@zqnovideo_one", names)                              # creators without any video
        self.assertIn("@zqnovideo_two", names)
        self.assertIn("@alpha159", names)                                   # creators with videos stay listed
        self.assertLess(names.index("@alpha159"), names.index("@zqnovideo_one"))   # videos first, then A-Z
        self.assertEqual(len(names), len({n.lower() for n in names}))
        self.assertEqual(button.counts.get("@zqnovideo_one"), 0)
        self.assertGreaterEqual(button.counts.get("@alpha159"), 1)
        self.assertEqual(button.option("@zqnovideo_one").photo_path, str(photo))   # real photo
        button.showPopup()
        _pump()
        popup = button.popup
        popup.search.setText("novideo")
        _pump()
        shown = [popup.list.item(i).data(Qt.ItemDataRole.DisplayRole) for i in range(popup.list.count())]
        self.assertEqual(shown, ["@zqnovideo_one", "@zqnovideo_two"])
        from app.widgets.creator_filter import SERIAL_ROLE

        serials = [popup.list.item(i).data(SERIAL_ROLE) for i in range(popup.list.count())]
        self.assertEqual(serials, [1, 2])                                    # rows numbered
        popup.hide()
        page.set_creator_filter(["@zqnovideo_one"])
        _pump()
        self.assertEqual(page._filtered_videos(), [])                        # a 0-video creator filters to nothing


# --------------------------------------------------------------------------- Dashboard real images / counts
class DashboardRealDataTests(unittest.TestCase):
    def test_counts_photos_initials_and_thumbnails(self):
        _app()
        from app.data.sample_data import Creator
        from app.services.dashboard_data import build_dashboard_data
        from app.storage.library_store import VideoRecord
        from app.widgets.creators import CreatorGalleryCard, TopCreatorsCard
        from app.widgets.videos import RecentVideosCard

        photo = Path(tempfile.mkdtemp(prefix="cmp_v159_photo_")) / "p.png"
        image = QImage(64, 64, QImage.Format.Format_RGB32)
        image.fill(QColor("#336699"))
        image.save(str(photo))
        with_photo = Creator(username="kellyss_hair", niche="", followers="149.7K", views="0", videos=0, pending=0,
                             avatar=1, platform="Instagram", photo_path=str(photo), id=2, display_name="Kellys Hair")
        no_photo = Creator(username="folafash", niche="", followers="76.3K", views="0", videos=0, pending=0,
                           avatar=2, platform="YouTube", id=1, display_name="Fola Fash",
                           photo_path=str(photo) + ".missing")
        videos = [VideoRecord(id=n + 1, creator_username="@kellyss_hair", title=f"v{n}",
                              url=f"https://www.instagram.com/reel/X{n}/", thumbnail_path=str(photo),
                              download_status="Downloaded" if n == 0 else "Pending", upload_status="Pending")
                  for n in range(3)]
        data = build_dashboard_data([with_photo, no_photo], [], videos, [], [])
        counts = {c.username: (c.videos, c.pending) for c in data.recent_creators}
        self.assertEqual(counts, {"kellyss_hair": (3, 2), "folafash": (0, 0)})
        self.assertEqual({c.username: c.videos for c in data.top_creators}["kellyss_hair"], 3)
        row = data.recent_videos[0]
        self.assertEqual(row["thumbnail_path"], str(photo))
        self.assertTrue(row["url"].startswith("https://www.instagram.com/reel/"))

        card = CreatorGalleryCard(data.recent_creators[0])
        self.assertTrue(card.avatar.picture.has_photo)                       # real photo
        other = CreatorGalleryCard(next(c for c in data.recent_creators if c.username == "folafash"))
        self.assertFalse(other.avatar.picture.has_photo)
        self.assertEqual(other.avatar.picture.initials, "FF")                 # initials, not a fake face
        self.assertEqual(other.avatar.platform, "youtube")
        self.assertEqual([label.text() for label, _ in card.stat_labels], ["3", "2"])
        top = TopCreatorsCard(data.top_creators)
        from app.widgets.avatar import Avatar

        avatars = [a for a in top.findChildren(Avatar)]
        self.assertEqual(sorted(a.has_photo for a in avatars), [False, True])

        recent = RecentVideosCard(data.recent_videos)
        thumb = recent.table.cellWidget(0, 1)
        self.assertEqual(thumb.objectName(), "RecentVideoThumb")
        self.assertTrue(thumb.property("thumbKey"))
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            _pump(2)
            pixmap = thumb.pixmap()
            if not pixmap.isNull() and pixmap.toImage().pixelColor(int(pixmap.width() / 2),
                                                                     int(pixmap.height() / 2)) == QColor("#336699"):
                break
        center = thumb.pixmap().toImage().pixelColor(thumb.pixmap().width() // 2, thumb.pixmap().height() // 2)
        self.assertEqual(center.name(), "#336699")                            # the video's own thumbnail


if __name__ == "__main__":
    unittest.main()
