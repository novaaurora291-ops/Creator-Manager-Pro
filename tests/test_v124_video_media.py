"""Tests for v1.24.0: real Video Manager thumbnails, square/visible checkboxes and the in-panel Video Details player.

- video_media: media keys, local file lookup, format picking, stream resolution (extractor mocked), cookies passed in
  memory only, signed URLs never echoed.
- Thumbnails: a frame is extracted from a real local video file (MJPEG AVI written by tests/video_fixture.py), cached
  on disk, served again from memory / disk; remote thumbnail path with mocked resolver + fetcher; the Play icon on a
  thumbnail emits the same playRequested as the Actions Play button.
- Checkbox geometry: header Select-All and row boxes are the same size, fully inside their cells and centred.
- Player: a local file plays inside Video Details (position advances), the stream path (resolver mocked) plays, a
  failed resolution shows a clear message + Open Reel Preview fallback, a new selection stops playback.

Temp CMP_DATA_DIR only; no network (remote thumbnails are off offscreen, resolvers are mocked).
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
import time
import unittest
from dataclasses import replace
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(ROOT / "tests") not in sys.path:
    sys.path.insert(0, str(ROOT / "tests"))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
if not os.environ.get("CMP_DATA_DIR"):
    os.environ["CMP_DATA_DIR"] = tempfile.mkdtemp(prefix="cmp_tests_v124_")
if sys.platform == "win32":
    os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(os.environ.get("WINDIR", r"C:\\Windows"), "Fonts"))

try:
    from PySide6.QtCore import QPoint, QPointF, Qt, QUrl
    from PySide6.QtGui import QColor, QImage, QMouseEvent
    from PySide6.QtWidgets import QApplication, QStyle, QStyleOptionButton

    QT_ERROR = ""
except ImportError as error:  # pragma: no cover
    QT_ERROR = str(error)

requires_qt = unittest.skipIf(bool(QT_ERROR), f"Qt not available on this machine: {QT_ERROR}")


def _app():
    app = QApplication.instance() or QApplication(sys.argv[:1])
    if not app.styleSheet():
        app.setStyleSheet((ROOT / "app" / "styles" / "theme.qss").read_text(encoding="utf-8"))
    return app


def _wait(condition, timeout: float = 10.0) -> bool:
    app = _app()
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        app.processEvents()
        if condition():
            return True
        time.sleep(0.01)
    app.processEvents()
    return bool(condition())


def _video(identifier: int = 900, url: str = "https://www.instagram.com/reel/TESTabc123/", local_path: str = ""):
    from app.data.video_data import VIDEO_RECORDS

    return replace(VIDEO_RECORDS[0], identifier=identifier, url=url, local_path=local_path, caption=f"Video {identifier}")


def _close(color: QColor, target: str, tolerance: int = 40) -> bool:
    expected = QColor(target)
    return all(abs(a - b) <= tolerance for a, b in ((color.red(), expected.red()), (color.green(), expected.green()),
                                                    (color.blue(), expected.blue())))


class VideoMediaServiceTests(unittest.TestCase):
    def test_media_key_and_demo(self):
        from app.services import video_media as vm

        self.assertEqual(vm.media_key("https://www.instagram.com/reel/DeTUk4sDSp-/"), "ig_DeTUk4sDSp-")
        self.assertEqual(vm.media_key("https://www.instagram.com/natgeo/reel/Deo3af3k8JJ"), "ig_Deo3af3k8JJ")
        self.assertTrue(vm.media_key("https://www.facebook.com/reel/123").startswith("v_"))
        self.assertEqual(vm.media_key(""), "")
        self.assertTrue(vm.is_demo_url("https://www.instagram.com/reel/DEMO0001/"))
        self.assertEqual(vm.platform_for_url("https://m.facebook.com/x"), "facebook")
        self.assertEqual(vm.platform_for_url("https://youtu.be/x"), "youtube")

    def test_local_video_path_by_column_and_by_download_folder(self):
        from app.services import video_media as vm

        url = "https://www.instagram.com/reel/LOCALkey01/"
        self.assertEqual(vm.local_video_path(url), "")
        file = vm.downloads_dir() / "ig_LOCALkey01.mp4"
        file.write_bytes(b"x" * 10)
        try:
            self.assertEqual(vm.local_video_path(url), str(file))
            other = Path(os.environ["CMP_DATA_DIR"]) / "elsewhere.mp4"
            other.write_bytes(b"y")
            self.assertEqual(vm.local_video_path(url, str(other)), str(other))
            self.assertEqual(vm.local_video_path(url, str(other) + ".missing"), str(file))
        finally:
            file.unlink(missing_ok=True)

    def test_pick_format_prefers_progressive(self):
        from app.services.video_media import pick_format

        formats = [
            {"format_id": "dash-a", "url": "https://a/audio", "vcodec": "none", "acodec": "mp4a", "protocol": "https"},
            {"format_id": "dash-v", "url": "https://a/video", "vcodec": "vp09", "acodec": "none", "height": 1908},
            {"format_id": "123v-0", "url": "https://a/prog", "vcodec": None, "acodec": None, "height": 1276},
            {"format_id": "hls", "url": "https://a/m3u8", "protocol": "m3u8_native", "height": 1920},
        ]
        self.assertEqual(pick_format(formats), ("https://a/prog", True))
        self.assertEqual(pick_format(formats[:2]), ("https://a/video", False))
        self.assertEqual(pick_format([]), ("", False))

    def test_resolve_stream_uses_platform_cookies_in_memory(self):
        from app.services import platform_sessions
        from app.services import video_media as vm

        vm.clear_stream_cache()
        seen = {}

        def extractor(url, cookies):
            seen["url"] = url
            seen["cookies"] = {(cookie.name, cookie.domain) for cookie in cookies}
            return {"title": "t", "thumbnail": "https://cdn/thumb.jpg", "duration": 12,
                    "formats": [{"format_id": "1", "url": "https://cdn/v.mp4", "height": 1280}]}

        fake = [{"name": "sessionid", "value": "secret-value"}, {"name": "csrftoken", "value": "x"}]
        with mock.patch.object(platform_sessions, "load_cookies", return_value=fake) as loader:
            info = vm.resolve_stream("https://www.instagram.com/reel/COOKIEtest1/", extractor=extractor)
        loader.assert_called_with("instagram")
        self.assertTrue(info.ok)
        self.assertEqual(info.stream_url, "https://cdn/v.mp4")
        self.assertEqual(info.thumbnail_url, "https://cdn/thumb.jpg")
        self.assertIn(("sessionid", ".instagram.com"), seen["cookies"])
        self.assertNotIn("secret-value", repr(info))
        # cached: the extractor is not called again
        again = vm.resolve_stream("https://www.instagram.com/reel/COOKIEtest1/", extractor=lambda *_: {})
        self.assertEqual(again.stream_url, "https://cdn/v.mp4")

    def test_resolve_stream_failures_are_short_and_never_echo_urls(self):
        from app.services import video_media as vm

        vm.clear_stream_cache()

        def broken(url, cookies):
            raise vm.StreamError(vm._short_error("ERROR: [Instagram] x: Requested content is not available, "
                                                 "rate-limit reached or login required https://cdn/signed?oh=abc"))

        info = vm.resolve_stream("https://www.instagram.com/reel/FAILtest01/", extractor=broken)
        self.assertFalse(info.ok)
        self.assertIn("login", info.error)
        self.assertNotIn("https://", info.error)
        self.assertFalse(vm.resolve_stream("https://www.instagram.com/reel/DEMO0003/").ok)
        self.assertFalse(vm.resolve_stream("not a url").ok)


@requires_qt
class ThumbnailTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        _app()
        from video_fixture import write_mjpeg_avi

        cls.folder = Path(tempfile.mkdtemp(prefix="cmp_v124_media_"))
        cls.red = write_mjpeg_avi(cls.folder / "red.avi", "#E01010")

    def test_local_file_frame_extraction_and_cache(self):
        from app.services import video_media as vm
        from app.widgets.video_thumbs import VideoThumbnailProvider

        url = "https://www.instagram.com/reel/THUMBlocal1/"
        provider = VideoThumbnailProvider()
        results = []
        provider.ready.connect(lambda key, image: results.append((key, image)))
        key = provider.request(url, self.red)
        self.assertEqual(key, "ig_THUMBlocal1")
        self.assertTrue(_wait(lambda: results, 15), "no thumbnail extracted from the local video")
        image = results[-1][1]
        self.assertFalse(image.isNull())
        self.assertTrue(_close(image.pixelColor(image.width() // 2, image.height() // 2), "#E01010"))
        self.assertTrue(vm.thumb_cache_path(key).is_file())
        # memory cache
        results.clear()
        provider.request(url, self.red)
        self.assertTrue(_wait(lambda: results, 2))
        # disk cache: a new provider never grabs a frame again
        fresh = VideoThumbnailProvider()
        loaded = []
        fresh.ready.connect(lambda k, img: loaded.append(img))
        with mock.patch.object(fresh.grabber, "grab", side_effect=AssertionError("grabbed again")):
            fresh.request(url, self.red)
            self.assertTrue(_wait(lambda: loaded, 5))
        self.assertFalse(loaded[-1].isNull())

    def test_remote_thumbnail_path_mocked(self):
        from app.services import video_media as vm
        from app.widgets.video_thumbs import VideoThumbnailProvider
        from video_fixture import jpeg_frame

        calls = []

        def resolver(url):
            calls.append(url)
            return vm.StreamInfo(True, "https://cdn/v.mp4", "https://cdn/t.jpg")

        provider = VideoThumbnailProvider(resolver=resolver, fetcher=lambda url: jpeg_frame("#1040E0", 90, 160))
        results = []
        provider.ready.connect(lambda key, image: results.append(image))
        with mock.patch.dict(os.environ, {"CMP_ONLINE_MEDIA": "1"}):
            key = provider.request("https://www.instagram.com/reel/REMOTEthumb/")
        self.assertTrue(_wait(lambda: results, 10))
        self.assertEqual(calls, ["https://www.instagram.com/reel/REMOTEthumb/"])
        self.assertTrue(_close(results[-1].pixelColor(96, 66), "#1040E0"))
        self.assertTrue(vm.thumb_cache_path(key).is_file())

    def test_demo_rows_keep_placeholder_without_network(self):
        from app.widgets.video_thumbs import VideoThumbnailProvider

        provider = VideoThumbnailProvider(resolver=mock.Mock(side_effect=AssertionError("network")))
        results = []
        provider.ready.connect(lambda key, image: results.append(image))
        provider.request("https://www.instagram.com/reel/DEMO0001/")
        self.assertTrue(_wait(lambda: results, 3))
        self.assertTrue(results[-1].isNull())

    def test_play_icon_and_actions_play_emit_play_requested(self):
        from app.widgets.video_table import VideoTable

        table = VideoTable()
        table.resize(1100, 500)
        table.show()
        videos = [_video(901), _video(902, "https://www.instagram.com/reel/TESTdef456/")]
        table.set_videos(videos)
        _app().processEvents()
        played = []
        table.playRequested.connect(played.append)
        cell = table.thumb_cells[902]
        center = cell.play_rect().center()
        for kind in (QMouseEvent.Type.MouseButtonPress, QMouseEvent.Type.MouseButtonRelease):
            event = QMouseEvent(kind, center, cell.mapToGlobal(center.toPoint()), Qt.MouseButton.LeftButton,
                                Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
            QApplication.sendEvent(cell, event)
        self.assertEqual(played, [902])
        # a click away from the icon is not a play click (the table selects the row instead)
        corner = QPointF(3, 3)
        event = QMouseEvent(QMouseEvent.Type.MouseButtonRelease, corner, cell.mapToGlobal(QPoint(3, 3)),
                            Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
        QApplication.sendEvent(cell, event)
        self.assertEqual(played, [902])
        actions = table.cellWidget(0, 11)
        play_button = actions.layout().itemAt(0).widget()
        play_button.click()
        self.assertEqual(played, [902, 901])
        table.close()


@requires_qt
class CheckboxGeometryTests(unittest.TestCase):
    @staticmethod
    def _indicator(checkbox):
        option = QStyleOptionButton()
        checkbox.initStyleOption(option)
        return checkbox.style().subElementRect(QStyle.SubElement.SE_CheckBoxIndicator, option, checkbox)

    def test_boxes_fully_visible_equal_and_centred(self):
        from app.widgets.video_table import VideoTable

        _app()
        table = VideoTable()
        table.resize(1280, 640)
        table.show()
        table.set_videos([_video(910 + index) for index in range(6)])
        _app().processEvents()
        header = table.horizontalHeader()
        sizes = set()
        for row in range(6):
            cell = table.cellWidget(row, 0)
            box = cell.checkbox
            indicator = self._indicator(box)
            sizes.add((box.width(), box.height(), indicator.width(), indicator.height()))
            self.assertTrue(box.rect().contains(indicator), "indicator clipped by its checkbox")
            top_left = box.mapTo(table.viewport(), indicator.topLeft())
            rect = indicator.translated(top_left - indicator.topLeft())
            cell_rect = table.visualRect(table.model().index(row, 0))
            self.assertTrue(cell_rect.adjusted(1, 1, -1, -1).contains(rect), f"row {row} box not inside its cell")
            self.assertLessEqual(abs(rect.center().x() - cell_rect.center().x()), 1)
            self.assertLessEqual(abs(rect.center().y() - cell_rect.center().y()), 1)
            self.assertGreaterEqual(rect.left() - cell_rect.left(), 8, "not enough left padding")
        header_box = table.select_all
        indicator = self._indicator(header_box)
        sizes.add((header_box.width(), header_box.height(), indicator.width(), indicator.height()))
        self.assertEqual(len(sizes), 1, f"boxes differ in size: {sizes}")
        width, height, iw, ih = sizes.pop()
        self.assertGreaterEqual(iw, 16)
        section_left = header.sectionViewportPosition(0)
        center_x = header_box.x() + indicator.center().x()
        self.assertLessEqual(abs(center_x - (section_left + header.sectionSize(0) / 2)), 1.5)
        self.assertLessEqual(abs(header_box.y() + indicator.center().y() - header.height() / 2), 1.5)
        self.assertTrue(header.rect().contains(header_box.geometry()))
        # Select-All toggles every row; unticking one row clears the header (no partial state, as before)
        header_box.setChecked(True)
        _app().processEvents()
        self.assertEqual(table.checked_ids, {910 + index for index in range(6)})
        self.assertTrue(all(table.cellWidget(row, 0).checkbox.isChecked() for row in range(6)))
        table.cellWidget(2, 0).checkbox.setChecked(False)
        self.assertFalse(header_box.isChecked())
        self.assertEqual(len(table.checked_ids), 5)
        header_box.setChecked(True)                 # re-tick: all again, then untick clears the page
        self.assertEqual(len(table.checked_ids), 6)
        header_box.setChecked(False)
        self.assertEqual(table.checked_ids, set())
        table.close()


@requires_qt
class InlinePlayerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        _app()
        from video_fixture import write_mjpeg_avi

        cls.folder = Path(tempfile.mkdtemp(prefix="cmp_v124_player_"))
        cls.green = write_mjpeg_avi(cls.folder / "green.avi", "#20C040", frames=150)

    def _panel(self):
        from app.widgets.video_details import VideoDetailsPanel

        panel = VideoDetailsPanel()
        panel.resize(380, 900)
        panel.show()
        return panel

    def _assert_playing(self, player):
        self.assertTrue(_wait(lambda: player.state == "playing", 15), f"state={player.state} {player.last_error}")
        first = player.player.position()
        self.assertTrue(_wait(lambda: player.player.position() > first + 200, 10), "position did not advance")
        self.assertTrue(_wait(lambda: not player.frame_view.image.isNull(), 5))
        frame = player.frame_view.image
        self.assertTrue(_close(frame.pixelColor(frame.width() // 2, frame.height() // 2), "#20C040"))

    def test_local_file_plays_inside_the_panel(self):
        panel = self._panel()
        resolver = mock.Mock(side_effect=AssertionError("no stream for a local file"))
        with mock.patch("app.widgets.video_player.InlineVideoPlayer.resolver", resolver):
            panel.set_video(_video(920, local_path=self.green))
            player = panel.preview
            self.assertEqual(player.state, "idle")
            self.assertTrue(player.poster.hint.isHidden())        # v1.25.0: no subtitle under "Play Video"
            self.assertTrue(player.poster.play_button.isEnabled())
            player.poster.play_button.click()
            self.assertEqual(player.source_kind, "local")
            self._assert_playing(player)
            player.toggle_playback()
            self.assertTrue(_wait(lambda: player.state == "paused", 5))
            player.toggle_playback()
            self.assertTrue(_wait(lambda: player.state == "playing", 5))
            player.seek(3000)
            self.assertTrue(_wait(lambda: player.player.position() >= 2900, 5))
            player.toggle_mute()
            self.assertTrue(player.audio.isMuted())
            player.volume_slider.setValue(30)
            self.assertAlmostEqual(player.audio.volume(), 0.3, places=2)
            # switching the selection stops the previous playback
            panel.set_video(_video(921))
            self.assertEqual(player.state, "idle")
            self.assertEqual(player.player.source(), QUrl())
        panel.close()

    def test_stream_resolution_path_mocked(self):
        from app.services.video_media import StreamInfo

        panel = self._panel()
        stream = QUrl.fromLocalFile(self.green).toString()
        resolver = mock.Mock(return_value=StreamInfo(True, stream, "", "t", 5.0))
        with mock.patch("app.widgets.video_player.InlineVideoPlayer.resolver", resolver):
            panel.set_video(_video(930, "https://www.instagram.com/reel/STREAMtest1/"))
            self.assertTrue(panel.preview.poster.hint.isHidden())  # v1.25.0: no "Streams here" subtitle
            panel.play_inline()
            self.assertEqual(panel.preview.source_kind, "stream")
            self._assert_playing(panel.preview)
        resolver.assert_called_once_with("https://www.instagram.com/reel/STREAMtest1/")
        panel.close()

    def test_failed_resolution_shows_message_and_reel_fallback(self):
        from app.services.video_media import StreamInfo

        panel = self._panel()
        fallback = []
        panel.playRequested.connect(fallback.append)
        resolver = mock.Mock(return_value=StreamInfo(False, error="the platform asked for a login"))
        with mock.patch("app.widgets.video_player.InlineVideoPlayer.resolver", resolver):
            panel.set_video(_video(940, "https://www.instagram.com/reel/FAILplay01/"))
            panel.play_inline()
            self.assertTrue(_wait(lambda: panel.preview.state == "error", 5))
        self.assertIn("asked for a login", panel.preview.message_label.text())
        self.assertFalse(panel.preview.fallback_button.isHidden())
        panel.preview.fallback_button.click()
        self.assertEqual(fallback, [940])          # old WebView2 Reel preview (VideosPage.show_focus_preview)
        self.assertEqual(panel.preview.state, "idle")
        panel.close()

    def test_page_row_play_selects_and_plays_in_panel(self):
        from app.pages.videos import VideosPage
        from app.services.video_media import StreamInfo

        page = VideosPage()
        page.resize(1500, 900)
        page.show()
        _app().processEvents()
        target = page.table.videos[1]
        resolver = mock.Mock(return_value=StreamInfo(False, error="this is a demo row without a real video"))
        with mock.patch("app.widgets.video_player.InlineVideoPlayer.resolver", resolver):
            page.table.playRequested.emit(target.identifier)
            self.assertEqual(page.selected_video_id, target.identifier)
            self.assertFalse(page.details_scroll.isHidden())
            self.assertTrue(_wait(lambda: page.details.preview.state == "error", 5))
        self.assertIn("demo row", page.details.preview.message_label.text())
        page.clear_selection()
        self.assertEqual(page.details.preview.state, "idle")
        page.close()


if __name__ == "__main__":
    unittest.main()
