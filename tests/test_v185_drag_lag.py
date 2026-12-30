"""v1.65.5 (owner 2026-12-30: UI hangs while dragging a video out): the drag picture comes from the card's cached
thumbnail, never ``card.grab()`` (a full repaint that froze the UI 0.3-0.8 s at drag start)."""
import os as _cmp_os
import sys as _cmp_sys
_cmp_sys.path.insert(0, _cmp_os.path.dirname(_cmp_os.path.abspath(__file__)))
import _temp_cleanup  # noqa: E402,F401
import tempfile
import unittest
from unittest import mock

_TMP = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
_cmp_os.environ["CMP_DATA_DIR"] = _TMP.name
_cmp_os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
_cmp_os.environ["CMP_DEMO_DATA"] = "1"


class DragPictureTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication

        cls.app = QApplication.instance() or QApplication([])

    def test_picture_from_thumbnail_without_grab(self):
        from app.pages.videos import VideosPage, drag_picture

        page = VideosPage()
        page.resize(1400, 900)
        page.show()
        for _ in range(10):
            self.app.processEvents()
        card = page.grid.card_for(page.videos[0].identifier)
        self.assertIsNotNone(card)
        with mock.patch.object(type(card), "grab", side_effect=AssertionError("no grab")):
            picture = drag_picture(card)
        self.assertIsNotNone(picture)
        self.assertFalse(picture.isNull())
        self.assertLessEqual(picture.deviceIndependentSize().width(), 111)

    def test_no_thumbnail_no_picture(self):
        from app.pages.videos import drag_picture

        self.assertIsNone(drag_picture(object()))


if __name__ == "__main__":
    unittest.main()
