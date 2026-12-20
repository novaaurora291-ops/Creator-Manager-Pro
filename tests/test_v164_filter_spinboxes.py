"""Tests for v1.52.0 (owner): the scrape-filter number fields are spin boxes (up / down arrows + typing).

Both places that edit the scrape filter:
- Video Manager "Scrape: ..." popover (``app.widgets.scrape_filter_ui.ScrapeFilterForm`` / ``ScrapeFilterPopover``)
- Settings > Download "Video Selection & Filters" (``app.widgets.download_settings_ui.VideoSelectionCard``)

Covered: the widgets are QSpinBox (``CountSpinBox``) with arrows; steps / ranges; typed numbers ("750", "10K",
"1.5M") still work; Max videos 0 shows "∞" and means no limit; an emptied box falls back (Top -> 30, others -> 0);
arrows step the value; the wheel does nothing without focus; Apply / Save as default / Save changes round-trip the
same stored filter values. Temp CMP_DATA_DIR only, offscreen, no network.
"""

import os as _cmp_os  # v1.56.1: cmp_* temp folders of this module are removed when the tests end
import sys as _cmp_sys
_cmp_sys.path.insert(0, _cmp_os.path.dirname(_cmp_os.path.abspath(__file__)))
import _temp_cleanup  # noqa: E402,F401
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
if not os.environ.get("CMP_DATA_DIR"):
    os.environ["CMP_DATA_DIR"] = tempfile.mkdtemp(prefix="cmp_tests_v164_")
os.environ.setdefault("CMP_OFFLINE_MEDIA", "1")
os.environ.setdefault("CMP_NO_YTDLP_UPDATE", "1")
if sys.platform == "win32":
    os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(os.environ.get("WINDIR", r"C:\\Windows"), "Fonts"))

from PySide6.QtCore import QPoint, QPointF, Qt  # noqa: E402
from PySide6.QtGui import QWheelEvent  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QAbstractSpinBox, QApplication, QSpinBox  # noqa: E402

from app.services import scrape_filter as sf  # noqa: E402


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


def _type(spin: QSpinBox, text: str) -> None:
    spin.lineEdit().selectAll()
    QTest.keyClick(spin.lineEdit(), Qt.Key.Key_Delete)
    QTest.keyClicks(spin.lineEdit(), text)


class CountSpinBoxTests(unittest.TestCase):
    def setUp(self):
        _app()

    def test_typed_counts_and_empty(self):
        from app.widgets.scrape_filter_ui import CountSpinBox

        spin = CountSpinBox(0, sf.MAX_COUNT, 1000, 0)
        self.assertIsInstance(spin, QSpinBox)
        self.assertEqual(spin.buttonSymbols(), QAbstractSpinBox.ButtonSymbols.UpDownArrows)
        self.assertGreaterEqual(spin.maximum(), 2_000_000_000)
        _type(spin, "750")
        self.assertEqual(spin.value(), 750)
        _type(spin, "10K")
        spin.interpretText()
        self.assertEqual(spin.value(), 10_000)
        _type(spin, "1.5M")
        spin.interpretText()
        self.assertEqual(spin.value(), 1_500_000)
        spin.lineEdit().end(False)
        QTest.keyClicks(spin.lineEdit(), "xyz")  # letters are refused
        spin.interpretText()
        self.assertEqual(spin.value(), 1_500_000)
        spin.setText("")                         # empty = off
        self.assertEqual(spin.value(), 0)
        top = CountSpinBox(1, sf.ALL_SCAN_CAP, 5, sf.DEFAULT_TOP_N)
        top.setValue(80)
        top.setText("")                          # empty Top = the default 30
        self.assertEqual(top.value(), sf.DEFAULT_TOP_N)
        top.setText("99999")                     # clamped to the scan cap
        self.assertEqual(top.value(), sf.ALL_SCAN_CAP)

    def test_steps_and_wheel_needs_focus(self):
        from app.widgets.scrape_filter_ui import CountSpinBox

        spin = CountSpinBox(0, sf.MAX_COUNT, 100, 0)
        spin.stepUp()
        spin.stepUp()
        self.assertEqual(spin.value(), 200)
        spin.stepDown()
        self.assertEqual(spin.value(), 100)
        self.assertEqual(spin.focusPolicy(), Qt.FocusPolicy.StrongFocus)
        wheel = QWheelEvent(QPointF(5, 5), QPointF(5, 5), QPoint(0, 0), QPoint(0, 120), Qt.MouseButton.NoButton,
                            Qt.KeyboardModifier.NoModifier, Qt.ScrollPhase.NoScrollPhase, False)
        spin.wheelEvent(wheel)                   # not focused: ignored, value unchanged
        self.assertFalse(wheel.isAccepted())
        self.assertEqual(spin.value(), 100)


class PopoverSpinBoxTests(unittest.TestCase):
    def setUp(self):
        _app()
        sf.save_default_filter(sf.ScrapeFilter())

    def test_popover_fields_are_spin_boxes(self):
        from app.widgets.scrape_filter_ui import CountSpinBox, ScrapeFilterForm

        form = ScrapeFilterForm(compact=True)
        self.assertIsInstance(form.mode.top_field, CountSpinBox)
        self.assertEqual(form.mode.top_field.value(), sf.DEFAULT_TOP_N)
        self.assertEqual(form.mode.top_field.singleStep(), 5)
        for key, step in (("max_videos", 5), ("min_views", 1000), ("min_likes", 100)):
            self.assertIsInstance(form.fields[key], CountSpinBox)
            self.assertEqual(form.fields[key].singleStep(), step)
        self.assertEqual(form.fields["max_videos"].text(), "∞")        # 0 = no limit
        self.assertEqual(form.fields["min_views"].text(), "0")
        self.assertEqual(form.filter(), sf.ScrapeFilter().normalized())
        self.assertIn("up-arrow", form.styleSheet())                    # arrow images installed

    def test_arrows_and_typing_reach_the_filter(self):
        from app.widgets.scrape_filter_ui import ScrapeFilterForm

        form = ScrapeFilterForm(compact=True)
        events = []
        form.changed.connect(lambda: events.append(1))
        form.mode.all_button.click()
        form.fields["max_videos"].stepUp()                               # ∞ -> 5
        form.fields["min_views"].stepUp()                                # 0 -> 1000
        _type(form.fields["min_likes"], "2.5K")
        flt = form.filter()
        self.assertEqual((flt.mode, flt.max_videos, flt.min_views, flt.min_likes), (sf.ALL, 5, 1000, 2500))
        self.assertTrue(events)
        form.fields["max_videos"].stepDown()                             # back to ∞
        self.assertEqual(form.fields["max_videos"].text(), "∞")
        self.assertEqual(form.filter().max_videos, 0)
        form.mode.top_field.stepUp()                                     # arrows on Top switch to Top mode
        self.assertEqual(form.mode.mode, sf.TOP)
        self.assertEqual(form.filter().top_n, sf.DEFAULT_TOP_N + 5)

    def test_set_filter_is_silent_and_round_trips(self):
        from app.widgets.scrape_filter_ui import ScrapeFilterForm

        form = ScrapeFilterForm(compact=True)
        flt = sf.ScrapeFilter(mode=sf.ALL, top_n=45, max_videos=120, min_views=25_000, min_likes=300,
                              sort=sf.SORT_VIEWS)
        form.set_filter(flt)
        self.assertEqual(form.mode.mode, sf.ALL)                         # setting Top's value did not flip the mode
        self.assertEqual(form.filter(), flt.normalized())

    def test_apply_and_save_default(self):
        from app.widgets.scrape_filter_ui import ScrapeFilterPopover

        popover = ScrapeFilterPopover()
        applied, saved = [], []
        popover.applied.connect(applied.append)
        popover.savedDefault.connect(saved.append)
        popover.form.set_filter(sf.ScrapeFilter())
        _type(popover.form.mode.top_field, "12")
        popover.form.fields["min_views"].setText("5K")
        popover.apply_button.click()
        self.assertEqual((applied[-1].mode, applied[-1].top_n, applied[-1].min_views), (sf.TOP, 12, 5000))
        popover.form.sort.buttons[sf.SORT_VIEWS].click()
        popover.default_button.click()
        self.assertEqual(saved[-1].sort, sf.SORT_VIEWS)
        sf.save_default_filter(saved[-1])
        self.assertEqual(sf.default_filter(), saved[-1])
        popover.form.set_filter(sf.default_filter())
        self.assertEqual(popover.form.filter(), saved[-1])


class SettingsCardSpinBoxTests(unittest.TestCase):
    def setUp(self):
        _app()
        sf.save_default_filter(sf.ScrapeFilter())

    def test_video_selection_card(self):
        from app.widgets.download_settings_ui import DownloadTabPanel
        from app.widgets.scrape_filter_ui import CountSpinBox

        panel = DownloadTabPanel()
        panel.resize(1700, 1100)
        panel.show()
        _pump()
        card = panel.filter_card
        self.assertIsInstance(card.top_field, CountSpinBox)
        for key in ("max_videos", "min_views", "min_likes"):
            self.assertIsInstance(card.fields[key], CountSpinBox)
        self.assertEqual(card.fields["max_videos"].text(), "∞")
        self.assertIn("up-arrow", card.styleSheet())
        card.all_option.clicked.emit()
        card.fields["max_videos"].stepUp()
        card.fields["max_videos"].stepUp()
        _type(card.fields["min_views"], "20K")
        card.fields["min_likes"].stepUp()
        panel.save_button.click()
        saved = sf.default_filter()
        self.assertEqual((saved.mode, saved.max_videos, saved.min_views, saved.min_likes), (sf.ALL, 10, 20_000, 100))
        card.top_option.clicked.emit()
        _type(card.top_field, "50")
        panel.save_button.click()
        self.assertEqual((sf.default_filter().mode, sf.default_filter().top_n), (sf.TOP, 50))
        panel.resize(800, 1100)                   # spin boxes must not stop the one-column reflow (v1.58.0: 2 columns from 860)
        _pump()
        self.assertEqual(panel._columns, 1)
        panel.close()


if __name__ == "__main__":
    unittest.main()
