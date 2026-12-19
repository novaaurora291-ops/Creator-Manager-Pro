"""Tests for v1.25.0: Video Details player control bar, seek bar, Expand / Collapse and the idle thumbnail poster.

- SeekSlider: a click jumps to the clicked point (no 10 ms page step), dragging scrubs, release seeks.
- Real playback (MJPEG AVI fixture): click-seek and drag-seek move the actual player; while dragging, positionChanged
  does not fight the slider; slider, time label and player position agree afterwards.
- Expand / Collapse: same player object and source, details hidden / shown, header + Back to List visible,
  position and play/pause state kept; a new selection or Back to List leaves expanded mode. No Stop button.
- Poster: the selected row's cached thumbnail is the background at once, an uncached row shows the dark placeholder
  until its async result, stale results for a previous row are ignored, only "Play Video" is shown.

Temp CMP_DATA_DIR only; no network.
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

ROOT = Path(__file__).resolve().parents[1]
for extra in (ROOT, ROOT / "tests"):
    if str(extra) not in sys.path:
        sys.path.insert(0, str(extra))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
if not os.environ.get("CMP_DATA_DIR"):
    os.environ["CMP_DATA_DIR"] = tempfile.mkdtemp(prefix="cmp_tests_v125_")
if sys.platform == "win32":
    os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(os.environ.get("WINDIR", r"C:\\Windows"), "Fonts"))

try:
    from PySide6.QtCore import QPointF, Qt
    from PySide6.QtGui import QColor, QImage, QMouseEvent
    from PySide6.QtWidgets import QApplication, QLabel, QToolButton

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


def _video(identifier: int, url: str = "", local_path: str = ""):
    from app.data.video_data import VIDEO_RECORDS

    url = url or f"https://www.instagram.com/reel/V125test{identifier}/"
    return replace(VIDEO_RECORDS[0], identifier=identifier, url=url, local_path=local_path, caption=f"Video {identifier}",
                   thumbnail_url="", thumbnail_path="")


def _mouse(widget, kind, x: float, buttons=None):
    point = QPointF(x, widget.height() / 2)
    button = Qt.MouseButton.LeftButton if kind != QMouseEvent.Type.MouseMove else Qt.MouseButton.NoButton
    held = Qt.MouseButton.LeftButton if buttons is None else buttons
    event = QMouseEvent(kind, point, widget.mapToGlobal(point), button, held, Qt.KeyboardModifier.NoModifier)
    QApplication.sendEvent(widget, event)


def _x_for(slider, value: int) -> float:
    """Pixel x of ``value`` on the slider (inverse of SeekSlider.value_at, found by scanning)."""
    best, best_x = None, 0.0
    for x in range(slider.width()):
        diff = abs(slider.value_at(x) - value)
        if best is None or diff < best:
            best, best_x = diff, float(x)
    return best_x


def _solid(color: str) -> QImage:
    image = QImage(192, 132, QImage.Format.Format_RGB32)
    image.fill(QColor(color))
    return image


@requires_qt
class SeekSliderTests(unittest.TestCase):
    def setUp(self):
        _app()
        from app.widgets.video_player import SeekSlider

        self.slider = SeekSlider()
        self.slider.setObjectName("InlinePlayerSlider")
        self.slider.resize(300, 20)
        self.slider.setRange(0, 60_000)
        self.slider.show()
        _app().processEvents()

    def tearDown(self):
        self.slider.close()

    def test_click_jumps_to_clicked_position_not_page_step(self):
        seeks, scrubs = [], []
        self.slider.seekRequested.connect(seeks.append)
        self.slider.scrubbed.connect(scrubs.append)
        x = self.slider.width() * 0.75
        _mouse(self.slider, QMouseEvent.Type.MouseButtonPress, x)
        _mouse(self.slider, QMouseEvent.Type.MouseButtonRelease, x, Qt.MouseButton.NoButton)
        self.assertEqual(len(seeks), 1)
        self.assertAlmostEqual(seeks[0], 45_000, delta=2_500)
        self.assertEqual(self.slider.value(), seeks[0])
        self.assertGreater(seeks[0], 10_000)            # v1.24 moved by one 10 ms page step
        self.assertFalse(self.slider.isSliderDown())

    def test_drag_scrubs_then_release_seeks_once(self):
        seeks, scrubs = [], []
        self.slider.seekRequested.connect(seeks.append)
        self.slider.scrubbed.connect(scrubs.append)
        _mouse(self.slider, QMouseEvent.Type.MouseButtonPress, self.slider.width() * 0.2)
        self.assertTrue(self.slider.dragging)
        _mouse(self.slider, QMouseEvent.Type.MouseMove, self.slider.width() * 0.5, Qt.MouseButton.LeftButton)
        _mouse(self.slider, QMouseEvent.Type.MouseMove, self.slider.width() * 0.6, Qt.MouseButton.LeftButton)
        self.assertEqual(seeks, [])
        self.assertGreaterEqual(len(scrubs), 3)
        self.assertLess(scrubs[0], scrubs[-1])
        _mouse(self.slider, QMouseEvent.Type.MouseButtonRelease, self.slider.width() * 0.6, Qt.MouseButton.NoButton)
        self.assertEqual(len(seeks), 1)
        self.assertAlmostEqual(seeks[0], 36_000, delta=2_500)
        self.assertFalse(self.slider.dragging)

    def test_value_at_ends(self):
        self.assertEqual(self.slider.value_at(0), 0)
        self.assertEqual(self.slider.value_at(self.slider.width()), 60_000)


@requires_qt
class PlayerSeekExpandTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        _app()
        from video_fixture import write_mjpeg_avi

        cls.folder = Path(tempfile.mkdtemp(prefix="cmp_v125_player_"))
        cls.clip = write_mjpeg_avi(cls.folder / "ten_seconds.avi", "#2060E0", frames=300)   # 10 s

    def _panel(self, height: int = 900):
        from app.widgets.video_details import VideoDetailsPanel

        panel = VideoDetailsPanel()
        panel.resize(380, height)
        panel.show()
        _app().processEvents()
        return panel

    def _play_local(self, panel, identifier: int):
        panel.set_video(_video(identifier, local_path=self.clip))
        player = panel.preview
        player.poster.play_button.click()
        self.assertTrue(_wait(lambda: player.state == "playing", 15), f"state={player.state} {player.last_error}")
        self.assertTrue(_wait(lambda: player.position_slider.maximum() > 9_000, 5), "duration never reached the bar")
        self.assertTrue(_wait(lambda: player.player.position() > 300, 5))
        return player

    def test_no_stop_button_and_bar_order(self):
        panel = self._panel()
        player = panel.preview
        tips = [button.toolTip() for button in player.controls.findChildren(QToolButton)]
        self.assertNotIn("Stop", tips)
        self.assertFalse(hasattr(player, "close_button"))
        row = player.controls.layout()
        widgets = [row.itemAt(i).widget() for i in range(row.count()) if row.itemAt(i).widget() is not None]
        self.assertEqual(widgets, [player.play_button, player.time_label, player.position_slider,
                                   player.duration_label, player.mute_button, player.volume_slider,
                                   player.expand_button])
        self.assertEqual(player.expand_button.toolTip(), "Expand")
        panel.close()

    def test_click_seek_moves_the_real_video_and_stays_in_sync(self):
        from app.widgets.video_player import format_ms

        panel = self._panel()
        player = self._play_local(panel, 1250)
        slider = player.position_slider
        _wait(lambda: slider.width() > 100, 2)
        for target in (7_000, 3_000, 5_000):
            x = _x_for(slider, target)
            wanted = slider.value_at(x)
            _mouse(slider, QMouseEvent.Type.MouseButtonPress, x)
            _mouse(slider, QMouseEvent.Type.MouseButtonRelease, x, Qt.MouseButton.NoButton)
            self.assertTrue(_wait(lambda: abs(player.player.position() - wanted) < 1_000, 5),
                            f"target {wanted} position {player.player.position()}")
            self.assertLess(abs(slider.value() - player.player.position()), 1_200)
            self.assertIn(player.time_label.text(), {format_ms(wanted), format_ms(wanted - 1000), format_ms(wanted + 1000)})
        panel.close()

    def test_drag_does_not_fight_position_updates(self):
        panel = self._panel()
        player = self._play_local(panel, 1251)
        slider = player.position_slider
        _mouse(slider, QMouseEvent.Type.MouseButtonPress, _x_for(slider, 2_000))
        _mouse(slider, QMouseEvent.Type.MouseMove, _x_for(slider, 8_000), Qt.MouseButton.LeftButton)
        held = slider.value()
        self.assertAlmostEqual(held, 8_000, delta=600)
        player._position_changed(1_000)             # a positionChanged during the drag must not move the handle
        _wait(lambda: False, 0.4)
        self.assertEqual(slider.value(), held)
        _mouse(slider, QMouseEvent.Type.MouseButtonRelease, _x_for(slider, 8_000), Qt.MouseButton.NoButton)
        self.assertTrue(_wait(lambda: abs(player.player.position() - held) < 1_000, 5))
        self.assertLess(abs(slider.value() - player.player.position()), 1_200)
        panel.close()

    def test_expand_collapse_keeps_player_state_and_toggles_details(self):
        panel = self._panel()
        player = self._play_local(panel, 1252)
        media, source = player.player, player.player.source()
        normal_height = player.height()
        player.expand_button.click()
        _wait(lambda: player.height() > normal_height + 200, 3)
        self.assertTrue(panel.expanded)
        self.assertTrue(panel.details_body.isHidden())
        self.assertTrue(panel.back_button.isVisible())
        self.assertTrue(panel.header_title.isVisible())
        self.assertGreater(player.height(), normal_height + 200)
        self.assertEqual(player.expand_button.toolTip(), "Collapse")
        self.assertIs(player.player, media)
        self.assertEqual(player.player.source(), source)
        self.assertEqual(player.state, "playing")
        before = player.player.position()
        self.assertTrue(_wait(lambda: player.player.position() > before + 200, 5))   # still playing, not reset
        player.toggle_playback()
        self.assertTrue(_wait(lambda: player.state == "paused", 5))
        paused_at = player.player.position()
        player.expand_button.click()
        _app().processEvents()
        self.assertFalse(panel.expanded)
        self.assertFalse(panel.details_body.isHidden())
        self.assertEqual(player.height(), normal_height)
        self.assertEqual(player.state, "paused")
        self.assertLess(abs(player.player.position() - paused_at), 150)
        self.assertEqual(player.player.source(), source)
        # a new selection leaves expanded mode cleanly
        player.toggle_playback()
        self.assertTrue(_wait(lambda: player.state == "playing", 5))
        player.set_expanded(True)
        panel.set_video(_video(1253))
        self.assertFalse(panel.expanded)
        self.assertFalse(panel.details_body.isHidden())
        self.assertEqual(player.state, "idle")
        panel.close()

    def test_back_to_list_leaves_expanded_mode(self):
        from app.pages.videos import VideosPage

        page = VideosPage()
        page.resize(1500, 900)
        page.show()
        _app().processEvents()
        target = page.table.videos[0]
        page.table.playRequested.emit(target.identifier)
        _app().processEvents()
        page.details.preview.set_expanded(True)
        self.assertTrue(page.details.expanded)
        page.details.back_button.click()
        _app().processEvents()
        self.assertFalse(page.details.expanded)
        self.assertFalse(page.details.details_body.isHidden())
        page.close()


@requires_qt
class PosterThumbnailTests(unittest.TestCase):
    def setUp(self):
        _app()

    def test_poster_follows_selection_and_ignores_stale_results(self):
        from app.services import video_media
        from app.widgets.video_details import VideoDetailsPanel
        from app.widgets.video_thumbs import thumbnail_provider

        provider = thumbnail_provider()
        first = _video(1260, "https://www.instagram.com/reel/V125posterA/")
        second = _video(1261, "https://www.instagram.com/reel/V125posterB/")
        key_a = video_media.thumb_cache_key(first.url)
        key_b = video_media.thumb_cache_key(second.url)
        provider.cache[key_a] = _solid("#E02020")
        panel = VideoDetailsPanel()
        panel.resize(380, 900)
        panel.show()
        poster = panel.preview.poster
        panel.set_video(first)
        self.assertTrue(poster.has_thumbnail)               # cached: shown at once
        center = poster.background.toImage().pixelColor(poster.background.width() // 2, poster.background.height() // 2)
        self.assertGreater(center.red(), center.blue() + 60)
        self.assertLess(center.red(), 0xE0)                 # dark tint applied
        panel.set_video(second)
        self.assertFalse(poster.has_thumbnail)              # dark placeholder until B arrives
        _wait(lambda: key_b not in provider.pending, 2)
        provider.ready.emit(key_a, _solid("#E02020"))       # stale result for the previous row
        _app().processEvents()
        self.assertFalse(poster.has_thumbnail)
        provider.ready.emit(key_b, _solid("#2040E0"))
        _app().processEvents()
        self.assertTrue(poster.has_thumbnail)
        center = poster.background.toImage().pixelColor(poster.background.width() // 2, poster.background.height() // 2)
        self.assertGreater(center.blue(), center.red() + 60)
        image = poster.grab().toImage()
        corner = image.pixelColor(image.width() // 2, 6)
        self.assertGreater(corner.blue(), corner.red())     # background covers the whole box (cover crop)
        panel.close()

    def test_only_play_video_text_no_subtitle(self):
        from app.widgets.video_details import VideoDetailsPanel

        panel = VideoDetailsPanel()
        panel.resize(380, 900)
        panel.show()
        for video in (_video(1270), _video(1271, local_path=str(Path(__file__)))):
            panel.set_video(video)
            _app().processEvents()
            poster = panel.preview.poster
            texts = [label.text() for label in poster.findChildren(QLabel) if label.isVisible() and label.text()]
            self.assertEqual(texts, ["Play Video"])
            self.assertTrue(poster.play_button.isEnabled())
            for banned in ("Streams here", "Downloaded video", "plays here"):
                self.assertFalse(any(banned in text for text in texts))
        panel.close()


@requires_qt
class StreamRobustnessTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        _app()
        from video_fixture import write_mjpeg_avi

        cls.folder = Path(tempfile.mkdtemp(prefix="cmp_v125_stream_"))
        cls.clip = write_mjpeg_avi(cls.folder / "stream.avi", "#20C040", frames=150)

    def test_dropped_stream_is_resolved_again_once(self):
        from unittest import mock

        from PySide6.QtCore import QUrl

        from app.services.video_media import StreamInfo
        from app.widgets.video_details import VideoDetailsPanel

        panel = VideoDetailsPanel()
        panel.resize(380, 900)
        panel.show()
        broken = QUrl.fromLocalFile(str(self.folder / "missing.mp4")).toString()
        good = QUrl.fromLocalFile(self.clip).toString()
        resolver = mock.Mock(side_effect=[StreamInfo(True, broken, "", "t", 5.0), StreamInfo(True, good, "", "t", 5.0)])
        with mock.patch("app.widgets.video_player.InlineVideoPlayer.resolver", resolver):
            panel.set_video(_video(1280))
            panel.play_inline()
            self.assertTrue(_wait(lambda: panel.preview.state == "playing", 15),
                            f"state={panel.preview.state} {panel.preview.last_error}")
        self.assertEqual(resolver.call_count, 2)
        self.assertEqual(panel.preview.last_error, "")
        panel.close()

    def test_pick_format_prefers_facebook_hd_and_skips_fragments(self):
        from app.services.video_media import pick_format

        formats = [
            {"format_id": "sd", "url": "https://f/sd", "vcodec": None, "acodec": None, "protocol": "https"},
            {"format_id": "hd", "url": "https://f/hd", "vcodec": None, "acodec": None, "protocol": "https"},
            {"format_id": "frag", "url": "https://f/frag", "vcodec": None, "acodec": None, "height": 1080,
             "fragments": [{"url": "a"}]},
        ]
        self.assertEqual(pick_format(formats), ("https://f/hd", True))


if __name__ == "__main__":
    unittest.main()
