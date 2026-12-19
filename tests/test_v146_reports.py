"""Tests for v1.41.0 (test file v146) items 4-6: Reports tab.

4. "All Creators" / "All Assets" dropdowns: a search box at the top filters the list as you type (case-insensitive,
   "@" optional, "All ..." row kept on top); Up / Down / Enter pick, Esc closes, a pick applies the report filter.
5. Date popover From / To: tapping From makes calendar clicks set From (then it moves on to To), tapping To makes
   them set To; the picked field always gets exactly that day and From never ends after To.
6. Top 5 Videos > Link: never the system browser - it asks the app to show the video in the Video Manager (List
   View, row selected, Video Details open, playing in the in-app player).

Offscreen QPA, temp CMP_DATA_DIR and temp databases only.
"""

import os as _cmp_os  # v1.56.1: cmp_* temp folders of this module are removed when the tests end
import sys as _cmp_sys
_cmp_sys.path.insert(0, _cmp_os.path.dirname(_cmp_os.path.abspath(__file__)))
import _temp_cleanup  # noqa: E402,F401
import os

os.environ.setdefault("CMP_DEMO_DATA", "1")  # v1.46.2: these tests use the built-in sample data

from datetime import date

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
if not os.environ.get("CMP_DATA_DIR"):
    os.environ["CMP_DATA_DIR"] = tempfile.mkdtemp(prefix="cmp_tests_v146_")
if sys.platform == "win32":
    os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(os.environ.get("WINDIR", r"C:\\Windows"), "Fonts"))

try:
    from PySide6.QtCore import QObject, QTimer, QUrl, Signal
    from PySide6.QtWidgets import QApplication, QWidget

    QT_ERROR = ""
except ImportError as error:  # pragma: no cover
    QT_ERROR = str(error)

requires_qt = unittest.skipIf(bool(QT_ERROR), f"Qt not available on this machine: {QT_ERROR}")


def _app():
    app = QApplication.instance() or QApplication(sys.argv[:1])
    if not app.styleSheet():
        styles = ROOT / "app" / "styles"
        app.setStyleSheet((styles / "theme.qss").read_text(encoding="utf-8")
                          + (styles / "reports.qss").read_text(encoding="utf-8"))
    return app


def _pump(times: int = 6):
    for _ in range(times):
        _app().processEvents()


def _seed(tmp: Path):
    from app.data.sample_data import Creator
    from app.storage.creator_store import CreatorStore
    from app.storage.library_store import AssetRecord, LibraryStore, VideoRecord

    store = LibraryStore(tmp / "creators.db")
    creators = CreatorStore(store.path)
    for name in ("@ayesha.cooks", "@techwithhamza", "@saramalik.style", "@usmanfit", "@zara.wanders"):
        creators.add(Creator(name, "Food", "1K", "0", 0, 0, 2, platform="Instagram"))
    first = store.add_asset(AssetRecord("Hamza Tech Channel", "YouTube", 10, "Monetized", 5))
    store.add_asset(AssetRecord("Zara Travel Page", "Facebook", 10, "Monetized", 5))
    store.add_asset(AssetRecord("Ayesha Kitchen", "Instagram", 10, "Monetized", 5))
    video = store.add_video(VideoRecord("@ayesha.cooks", "YouTube", "Best Biryani",
                                        "https://www.youtube.com/watch?v=abcdefghijk", views=900, likes=50,
                                        asset_id=first.id))
    return store, video


@requires_qt
class SearchableDropdownTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        _app()

    def setUp(self):
        from app.pages.reports import ReportsPage

        self.tmp = Path(tempfile.mkdtemp(prefix="cmp_v146_reports_"))
        self.store, self.video = _seed(self.tmp)
        self.page = ReportsPage(store=self.store)
        self.page.resize(1600, 1000)
        self.page.show()
        self.page.set_filters(preset="All Time")
        _pump()

    def tearDown(self):
        for combo in (self.page.creator_combo, self.page.asset_combo):
            combo.hidePopup()
        self.page.close()
        self.page.deleteLater()
        _pump()

    def _open(self, combo):
        combo.showPopup()
        _pump()
        return combo.search_popup

    def test_creator_dropdown_has_a_search_box_on_top(self):
        from app.widgets.reports import SearchableCombo

        combo = self.page.creator_combo
        self.assertIsInstance(combo, SearchableCombo)
        popup = self._open(combo)
        self.assertTrue(popup.isVisible())
        self.assertTrue(popup.search.hasFocus() or popup.search.isVisible())
        self.assertEqual(popup.search.placeholderText(), "Search creators")
        self.assertLess(popup.search.mapTo(popup, popup.search.rect().topLeft()).y(),
                        popup.list.mapTo(popup, popup.list.rect().topLeft()).y())   # search sits above the list
        self.assertEqual(popup.visible_texts()[0], "All Creators")
        self.assertEqual(len(popup.visible_texts()), combo.count())
        self.assertGreaterEqual(popup.width(), combo.width())

    def test_typing_filters_the_list(self):
        popup = self._open(self.page.creator_combo)
        popup.search.setText("HAMZA")
        self.assertEqual(popup.visible_texts(), ["All Creators", "@techwithhamza"])
        popup.search.setText("@zara")
        self.assertEqual(popup.visible_texts(), ["All Creators", "@zara.wanders"])
        popup.search.setText("a.")
        self.assertEqual(set(popup.visible_texts()[1:]), {"@ayesha.cooks", "@zara.wanders"})
        popup.search.setText("nobody here")
        self.assertEqual(popup.visible_texts(), ["All Creators"])
        self.assertTrue(popup.empty.isVisible())
        popup.search.clear()
        self.assertEqual(len(popup.visible_texts()), self.page.creator_combo.count())
        self.assertFalse(popup.empty.isVisible())

    def test_enter_picks_the_first_match_and_filters_the_report(self):
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest

        popup = self._open(self.page.creator_combo)
        QTest.keyClicks(popup.search, "usman")
        QTest.keyClick(popup.search, Qt.Key.Key_Return)
        _pump()
        self.assertFalse(popup.isVisible())
        self.assertEqual(self.page.filters.creator, "@usmanfit")
        self.assertEqual(self.page.creator_combo.currentData(), "@usmanfit")

    def test_arrow_keys_click_and_escape(self):
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest

        combo = self.page.asset_combo
        popup = self._open(combo)
        self.assertEqual(popup.search.placeholderText(), "Search assets")
        popup.search.setText("page")
        self.assertEqual(popup.visible_texts(), ["All Assets", "Zara Travel Page"])
        QTest.keyClick(popup.search, Qt.Key.Key_Up)
        self.assertEqual(popup.list.currentIndex().row(), 0)
        QTest.keyClick(popup.search, Qt.Key.Key_Down)
        self.assertEqual(popup.list.currentIndex().row(), 1)
        QTest.keyClick(popup.search, Qt.Key.Key_Escape)
        self.assertFalse(popup.isVisible())
        self.assertIsNone(self.page.filters.asset_id)               # Esc picks nothing
        popup = self._open(combo)
        self.assertEqual(popup.search.text(), "")                    # a fresh open starts unfiltered
        popup.search.setText("kitchen")
        popup.choose(popup.proxy.index(1, 0))                        # a click on the row
        _pump()
        self.assertEqual(combo.currentText(), "Ayesha Kitchen")
        self.assertEqual(self.page.filters.asset_id, combo.currentData())
        popup = self._open(combo)
        popup.choose(popup.proxy.index(0, 0))                        # back to All Assets
        _pump()
        self.assertIsNone(self.page.filters.asset_id)

    def test_popup_stays_inside_the_window(self):
        popup = self._open(self.page.creator_combo)
        window = self.page.window()
        top_left = window.mapToGlobal(window.rect().topLeft())
        self.assertGreaterEqual(popup.y(), top_left.y())
        self.assertLessEqual(popup.y() + popup.height(), top_left.y() + window.height() + 1)


@requires_qt
class DatePopoverFieldTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        _app()

    def setUp(self):
        from PySide6.QtCore import Qt
        from PySide6.QtWidgets import QPushButton

        from app.widgets.report_controls import DateRangePopover

        self.window = QWidget()
        self.window.setWindowFlag(Qt.WindowType.FramelessWindowHint)
        avail = _app().primaryScreen().availableGeometry()
        self.window.setGeometry(avail.x() + 10, avail.y() + 10, min(1100, avail.width() - 20),
                                min(760, avail.height() - 20))
        self.anchor = QPushButton("Last 30 Days", self.window)
        self.anchor.setGeometry(40, 20, 240, 42)
        self.window.show()
        self.popover = DateRangePopover(self.window)
        self.applied = []
        self.popover.applied.connect(lambda *args: self.applied.append(args))
        self.popover.open_for(self.anchor, "Last 30 Days", date(2026, 11, 13), date(2026, 12, 12))
        _pump()

    def tearDown(self):
        self.popover.hide()
        self.window.close()
        self.window.deleteLater()
        _pump()

    def _fields(self):
        return self.popover.from_edit.date().toPython(), self.popover.to_edit.date().toPython()

    def _click_day(self, day):
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest

        calendar = self.popover.calendar
        calendar.month = date(day.year, day.month, 1)
        index = calendar.days().index(day)
        QTest.mouseClick(calendar, Qt.MouseButton.LeftButton, pos=calendar._cell_rect(index).center().toPoint())

    def _tap(self, field):
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest

        QTest.mouseClick(field, Qt.MouseButton.LeftButton, pos=field.rect().center())

    def test_opens_on_from_and_moves_on_to_to(self):
        popover = self.popover
        self.assertEqual(popover.target, "from")
        self.assertEqual(popover.from_edit.property("active"), "true")
        self.assertEqual(popover.to_edit.property("active"), "false")
        self._click_day(date(2026, 12, 3))
        self.assertEqual(self._fields(), (date(2026, 12, 3), date(2026, 12, 12)))
        self.assertEqual(popover.target, "to")                        # From picked -> To is next
        self.assertEqual(popover.to_edit.property("active"), "true")
        self._click_day(date(2026, 12, 20))
        self.assertEqual(self._fields(), (date(2026, 12, 3), date(2026, 12, 20)))
        self.assertEqual(popover.range(), (date(2026, 12, 3), date(2026, 12, 20)))
        self.assertEqual(popover.preset, "Custom")

    def test_tap_to_then_pick_sets_to(self):
        popover = self.popover
        self._tap(popover.to_edit)
        self.assertEqual(popover.target, "to")
        self.assertEqual(popover.calendar.title(), "December 2026")   # the To field's month
        self._click_day(date(2026, 12, 5))
        self.assertEqual(self._fields(), (date(2026, 11, 13), date(2026, 12, 5)))   # From untouched
        self._click_day(date(2026, 12, 7))                            # still To
        self.assertEqual(self._fields(), (date(2026, 11, 13), date(2026, 12, 7)))
        self._tap(popover.from_edit)
        self.assertEqual(popover.target, "from")
        self.assertEqual(popover.calendar.title(), "November 2026")   # the From field's month
        self._click_day(date(2026, 11, 20))
        self.assertEqual(self._fields(), (date(2026, 11, 20), date(2026, 12, 7)))   # To untouched

    def test_from_never_after_to(self):
        popover = self.popover
        self._tap(popover.from_edit)
        self._click_day(date(2026, 12, 25))           # From after To -> To follows
        self.assertEqual(self._fields(), (date(2026, 12, 25), date(2026, 12, 25)))
        self._tap(popover.to_edit)
        self._click_day(date(2026, 12, 1))            # To before From -> From follows
        self.assertEqual(self._fields(), (date(2026, 12, 1), date(2026, 12, 1)))
        popover.apply()
        self.assertEqual(self.applied, [("Custom", date(2026, 12, 1), date(2026, 12, 1))])

    def test_typed_dates_keep_the_typed_field(self):
        from PySide6.QtCore import QDate

        popover = self.popover
        popover.to_edit.setDate(QDate(2026, 11, 1))     # typed To before From -> From follows
        self.assertEqual(self._fields(), (date(2026, 11, 1), date(2026, 11, 1)))
        popover.to_edit.setDate(QDate(2026, 11, 30))
        popover.from_edit.setDate(QDate(2026, 12, 9))   # typed From after To -> To follows
        self.assertEqual(self._fields(), (date(2026, 12, 9), date(2026, 12, 9)))
        self.assertEqual(popover.range(), self._fields())

    def test_reopen_starts_on_from_again(self):
        popover = self.popover
        self._tap(popover.to_edit)
        popover.cancel()
        popover.open_for(self.anchor, "Last 30 Days", date(2026, 11, 13), date(2026, 12, 12))
        _pump()
        self.assertEqual(popover.target, "from")
        self.assertEqual(self._fields(), (date(2026, 11, 13), date(2026, 12, 12)))


@requires_qt
class TopVideosLinkTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        _app()

    def test_link_button_requests_in_app_video_not_browser(self):
        from app.pages.reports import ReportsPage
        from app.widgets.reports import OpenLinkButton

        tmp = Path(tempfile.mkdtemp(prefix="cmp_v146_top5_"))
        store, video = _seed(tmp)
        page = ReportsPage(store=store)
        page.resize(1600, 1000)
        page.show()
        page.set_filters(preset="All Time")
        _pump()
        try:
            buttons = page.videos_card.findChildren(OpenLinkButton)
            self.assertEqual(len(buttons), 1)
            button = buttons[0]
            self.assertTrue(button.isEnabled())
            self.assertEqual(button.video_id, video.id)
            self.assertIn("Video Manager", button.toolTip())
            requested = []
            page.openVideoRequested.connect(requested.append)
            with mock.patch("PySide6.QtGui.QDesktopServices.openUrl") as external:
                button.click()
            self.assertEqual(requested, [video.id])
            external.assert_not_called()
        finally:
            page.close()
            page.deleteLater()
            _pump()

    def test_no_external_browser_in_reports_code(self):
        source = (ROOT / "app" / "widgets" / "reports.py").read_text(encoding="utf-8")
        self.assertNotIn("QDesktopServices", source)

    def test_main_window_shows_and_plays_the_video_in_video_manager(self):
        from app.data.video_data import SAVED_VIDEO_OFFSET
        from app.main_window import MainWindow
        from app.storage.library_store import VideoRecord, library_store

        record = library_store().add_video(VideoRecord("@v146.creator", "YouTube", "v146 Top Video",
                                                       "https://www.youtube.com/watch?v=v146v146v14",
                                                       views=10 ** 9, likes=5))
        window = MainWindow()
        window.resize(1680, 960)
        window.show()
        _pump()
        try:
            videos = window.videos_page
            videos.search.setText("something that hides it")       # a filter that would hide the video
            _pump()
            with mock.patch.object(videos.details, "play_inline") as play, \
                    mock.patch("PySide6.QtGui.QDesktopServices.openUrl") as external:
                window.reports_page.openVideoRequested.emit(record.id)
                _pump(10)
            self.assertIs(window.stack.currentWidget().page, videos)
            self.assertEqual(videos.selected_video_id, SAVED_VIDEO_OFFSET + record.id)
            self.assertEqual(videos.view_mode, "list")
            self.assertFalse(videos.details_scroll.isHidden())
            self.assertEqual(videos.details.video.identifier, SAVED_VIDEO_OFFSET + record.id)
            self.assertIn(SAVED_VIDEO_OFFSET + record.id, [v.identifier for v in videos.page_records])
            play.assert_called()
            external.assert_not_called()
            with mock.patch("app.main_window.QMessageBox.information") as notice:
                self.assertFalse(window.open_video(10 ** 8))      # unknown video -> notice
            notice.assert_called_once()
        finally:
            window.close()
            window.window_shadow.close()
            window.deleteLater()
            _pump()


if __name__ == "__main__":
    unittest.main()
