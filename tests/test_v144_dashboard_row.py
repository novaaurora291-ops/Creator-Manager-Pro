"""Tests for v1.39.3: Dashboard - Recent Videos (left) and Top Performing Creators (right) share one row.

Equal top edges and heights, Recent Videos takes about two thirds of the width (the old three-card bottom row
proportion), same 10 px gap as the other rows, Today's Tasks + Recent Activity form the bottom row under it; narrow
widths stack the two cards (Recent Videos first). Demo / saved values unchanged.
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
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
if not os.environ.get("CMP_DATA_DIR"):
    os.environ["CMP_DATA_DIR"] = tempfile.mkdtemp(prefix="cmp_tests_v144_")
if sys.platform == "win32":
    os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(os.environ.get("WINDIR", r"C:\\Windows"), "Fonts"))

try:
    from PySide6.QtWidgets import QApplication

    QT_ERROR = ""
except ImportError as error:  # pragma: no cover
    QT_ERROR = str(error)

requires_qt = unittest.skipIf(bool(QT_ERROR), f"Qt not available on this machine: {QT_ERROR}")


@requires_qt
class DashboardVideosRowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication(sys.argv[:1])
        cls.app.setStyleSheet((ROOT / "app/styles/theme.qss").read_text(encoding="utf-8"))

    def page(self, width):
        from app.pages.dashboard import DashboardScrollArea

        area = DashboardScrollArea()
        area.resize(width, 1100)
        area.show()
        for _ in range(5):
            self.app.processEvents()
        self.addCleanup(area.deleteLater)
        self.addCleanup(area.close)
        return area.page

    @staticmethod
    def box(page, widget):
        point = widget.mapTo(page, widget.rect().topLeft())
        return point.x(), point.y(), widget.width(), widget.height()

    def test_same_row_left_and_right(self):
        page = self.page(1700)
        vx, vy, vw, vh = self.box(page, page.recent_videos)
        tx, ty, tw, th = self.box(page, page.top_creators)
        self.assertIs(page.recent_videos.parentWidget(), page.videos_row)
        self.assertIs(page.top_creators.parentWidget(), page.videos_row)
        self.assertEqual(vy, ty)                                   # equal top edges
        self.assertEqual(vh, th)                                   # heights matched
        self.assertLess(vx + vw, tx)                               # Recent Videos left, Top Creators right
        self.assertLessEqual(abs(tx - (vx + vw) - page.videos_row_layout.horizontalSpacing()), 1)
        self.assertAlmostEqual(vw / (vw + tw), 2 / 3, delta=0.03)  # 2 : 1 like the old bottom row
        self.assertEqual(vx, self.box(page, page.charts_container)[0])                 # left edges aligned
        right = lambda w: self.box(page, w)[0] + w.width()  # noqa: E731
        self.assertLessEqual(abs(right(page.top_creators) - right(page.charts_container)), 1)

    def test_rows_order_and_bottom_row(self):
        page = self.page(1700)
        creators_bottom = self.box(page, page.recent_creators)[1] + page.recent_creators.height()
        row_top = self.box(page, page.videos_row)[1]
        self.assertGreater(row_top, creators_bottom)
        tasks, activity = self.box(page, page.tasks), self.box(page, page.activity)
        self.assertEqual(tasks[1], activity[1])
        self.assertGreater(tasks[1], row_top + page.videos_row.height() - 1)
        self.assertLess(tasks[0], activity[0])
        self.assertLessEqual(abs(tasks[2] - activity[2]), 2)

    def test_top_creators_text_not_clipped(self):
        from PySide6.QtCore import QPoint
        from PySide6.QtWidgets import QLabel

        page = self.page(1700)
        card = page.top_creators
        labels = [label for label in card.findChildren(QLabel) if label.isVisible() and label.text()]
        self.assertTrue(any(label.text() == "Top Performing Creators" for label in labels))
        for label in labels:
            corner = label.mapTo(card, QPoint(0, 0))
            self.assertGreaterEqual(corner.x(), 0, label.text())
            self.assertLessEqual(corner.x() + label.width(), card.width(), label.text())
            self.assertLessEqual(corner.y() + label.height(), card.height(), label.text())
            if type(label) is QLabel:                                  # fixed texts (not the elided handles)
                self.assertGreaterEqual(label.width() + 1, label.sizeHint().width(), label.text())

    def test_narrow_width_stacks(self):
        page = self.page(1000)
        vx, vy, vw, vh = self.box(page, page.recent_videos)
        tx, ty, tw, th = self.box(page, page.top_creators)
        self.assertGreater(ty, vy + vh - 1)                        # Top Performing Creators under Recent Videos
        self.assertEqual(vx, tx)


if __name__ == "__main__":
    unittest.main()
