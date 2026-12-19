"""Tests for v1.33.0: Grid View inline playback (no Video Details side panel in Grid View).

- Grid card click (picture / Play circle / footer Play) plays inside that 9:16 card: Play circle + dark text overlay
  hidden, compact translucent mini bar (Play/Pause, seek bar, Mute/Unmute) at the card bottom; Details stays closed
  and the grid keeps its 4 columns.
- Clicking another card stops the first (back to its thumbnail state) and plays the new one; mute is kept.
- Leaving Grid View (List View) stops playback; List View still opens Video Details; going back to Grid closes it.
- Page change stops playback; unplayable rows show a message inside the card.

Temp CMP_DATA_DIR only; no network (stream resolver patched).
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
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
if not os.environ.get("CMP_DATA_DIR"):
    os.environ["CMP_DATA_DIR"] = tempfile.mkdtemp(prefix="cmp_tests_v133_")
if sys.platform == "win32":
    os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(os.environ.get("WINDIR", r"C:\\Windows"), "Fonts"))

try:
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtGui import QColor, QImage
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication

    QT_ERROR = ""
except ImportError as error:  # pragma: no cover
    QT_ERROR = str(error)

requires_qt = unittest.skipIf(bool(QT_ERROR), f"Qt not available on this machine: {QT_ERROR}")

TAG = "zqv133"


def _app():
    app = QApplication.instance() or QApplication(sys.argv[:1])
    if not app.styleSheet():
        app.setStyleSheet((ROOT / "app" / "styles" / "theme.qss").read_text(encoding="utf-8"))
    return app


def _wait(condition, timeout: float = 5.0) -> bool:
    app = _app()
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        app.processEvents()
        if condition():
            return True
        time.sleep(0.01)
    app.processEvents()
    return condition()


_SEEDED = {}


def _seed():
    if _SEEDED:
        return _SEEDED
    from app.storage.library_store import VideoRecord, library_store

    lib = library_store()
    rows = [
        ("@zqa133", "https://www.tiktok.com/@zqa133/video/7300000000000000133"),
        ("@zqb133", "https://www.youtube.com/shorts/zqv133bbbbb"),
        ("@zqc133", "https://www.instagram.com/reel/ZQV133ccc/"),
    ]
    for handle, url in rows:
        lib.add_video(VideoRecord(creator_username=handle, platform="", title=f"{TAG} {handle}", url=url, views=10,
                                  likes=1, download_status="Pending", upload_status="Pending", niche=""))
    _SEEDED["ok"] = True
    return _SEEDED


def _fail_resolver():
    from app.services.video_media import StreamInfo

    return mock.Mock(return_value=StreamInfo(False, error="test: no stream"))


@requires_qt
class GridInlinePlaybackTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        _app()
        _seed()

    def setUp(self):
        from app.pages.videos import VIEW_SETTING, _view_settings

        settings = _view_settings()
        settings.remove(VIEW_SETTING)
        settings.sync()
        self.pages = []
        self.patcher = mock.patch("app.widgets.reels_grid.ReelInlinePlayer.resolver", _fail_resolver())
        self.resolver = self.patcher.start()

    def tearDown(self):
        self.patcher.stop()
        for page in self.pages:
            page.grid.inline_player.stop()
            page.close()
            page.deleteLater()
        _app().processEvents()

    def page(self, width=1700, height=1000):
        from app.pages.videos import VideosPage

        page = VideosPage()
        page.resize(width, height)
        page.show()
        _app().processEvents()
        page.search.setText(TAG)
        _app().processEvents()
        self.pages.append(page)
        return page

    def card(self, page, part):
        return next(c for c in page.grid.visible_cards() if part in c.video.username.lower())

    def click(self, card, point=None):
        QTest.mouseClick(card.thumb, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
                         point or QPoint(30, 100))
        _app().processEvents()

    def test_click_plays_inside_card_with_mini_bar_and_no_details_panel(self):
        page = self.page()
        card = self.card(page, "zqa133")
        self.assertTrue(card.thumb.overlay.isVisibleTo(card.thumb))
        self.click(card)
        thumb = card.thumb
        self.assertTrue(thumb.inline)
        self.assertFalse(thumb.overlay.isVisibleTo(thumb))              # dark text overlay hidden
        self.assertTrue(thumb.mini_bar.isVisibleTo(thumb))              # mini player bar shown
        bar = thumb.mini_bar
        self.assertEqual(bar.y() + bar.height(), thumb.height() - 8)    # at the card bottom
        self.assertEqual(bar.width(), thumb.width() - 16)
        layout = bar.layout()
        order = [layout.itemAt(i).widget() for i in range(layout.count())]
        self.assertEqual(order, [bar.play_button, bar.seek, bar.mute_button])
        self.assertTrue(page.details_scroll.isHidden())
        self.assertTrue(page.focus_preview.isHidden())
        self.assertIsNone(page.selected_video_id)
        self.assertEqual(page.grid.columns, 4)
        self.assertEqual(page.grid.inline_player.identifier, card.video.identifier)
        self.resolver.assert_called_once()

    def test_play_circle_plays_inline_and_footer_has_no_play(self):
        page = self.page()
        card = self.card(page, "zqb133")
        self.click(card, card.thumb.play_rect().center().toPoint())
        self.assertTrue(card.thumb.inline)
        page.grid.inline_player.stop()
        self.assertFalse(card.thumb.inline)
        self.assertNotIn("play", card.buttons)      # v1.53.0 (owner): the footer Play icon is removed
        card.thumb.playClicked.emit()
        _app().processEvents()
        self.assertTrue(card.thumb.inline)
        self.assertTrue(page.details_scroll.isHidden())

    def test_other_card_stops_first_and_restores_thumbnail(self):
        page = self.page()
        first, second = self.card(page, "zqa133"), self.card(page, "zqb133")
        self.click(first)
        page.grid.inline_player.toggle_mute()
        self.assertTrue(first.thumb.mini_bar.mute_button.toolTip() == "Unmute")
        self.click(second)
        self.assertFalse(first.thumb.inline)
        self.assertTrue(first.thumb.overlay.isVisibleTo(first.thumb))
        self.assertFalse(first.thumb.mini_bar.isVisibleTo(first.thumb))
        self.assertTrue(second.thumb.inline)
        self.assertEqual(page.grid.inline_player.identifier, second.video.identifier)
        self.assertEqual(second.thumb.mini_bar.mute_button.toolTip(), "Unmute")   # mute kept across cards
        self.assertEqual(sum(c.thumb.inline for c in page.grid.visible_cards()), 1)

    def test_unresolvable_stream_shows_message_in_card(self):
        page = self.page()
        card = self.card(page, "zqc133")
        self.click(card)
        player = page.grid.inline_player
        self.assertTrue(_wait(lambda: player.state == "error"))
        self.assertIn("Can't play this video here", card.thumb.status_text)
        self.assertTrue(card.thumb.inline)
        self.assertTrue(page.details_scroll.isHidden())

    def test_frames_paint_inside_card(self):
        page = self.page()
        card = self.card(page, "zqa133")
        self.click(card)
        frame = QImage(720, 1280, QImage.Format.Format_RGB32)
        frame.fill(QColor("#22AA44"))
        card.thumb.set_frame(frame)
        image = card.thumb.grab().toImage()
        center = image.pixelColor(image.width() // 2, image.height() // 3)
        self.assertGreater(center.green(), 120)
        self.assertLess(center.red(), 80)

    def test_list_view_stops_playback_and_still_opens_details(self):
        page = self.page()
        card = self.card(page, "zqa133")
        identifier = card.video.identifier
        self.click(card)
        page.set_view_mode("list")
        _app().processEvents()
        self.assertFalse(card.thumb.inline)
        self.assertIsNone(page.grid.inline_player.identifier)
        page.table.videoSelected.emit(identifier)
        _app().processEvents()
        self.assertFalse(page.details_scroll.isHidden())
        page.set_view_mode("grid")
        _app().processEvents()
        self.assertTrue(page.details_scroll.isHidden())       # Details panel is List View only
        self.assertEqual(page.grid.columns, 4)

    def test_search_change_stops_playback(self):
        page = self.page()
        card = self.card(page, "zqa133")
        self.click(card)
        page.search.setText(TAG + " @zqb133")
        _app().processEvents()
        self.assertIsNone(page.grid.inline_player.identifier)
        self.assertFalse(any(c.thumb.inline for c in page.grid.visible_cards()))


if __name__ == "__main__":
    unittest.main()
