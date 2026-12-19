"""Tests for v1.39.0 (test file v141): Reports filters, the shared date popover and Top 5 thumbnails.

B. "All Platforms" / "All Creators" / "All Assets" menus: brand logos, saved creator avatars, saved asset pictures
   (initials fallback), the picked option's icon in the closed field.
C. ONE date popover for the header button and the filter-row range field: anchored under the clicked control (above
   it without room), presets from the current date, Custom Range in the same popover (the old dialog is gone),
   Apply updates the filters and both labels, Cancel / Escape keep the applied range.
D. Top 5 Videos thumbnails from the shared cached loader (matched by URL / local file), neutral fallback.

Offscreen QPA, temp CMP_DATA_DIR and temp databases only.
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
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
if not os.environ.get("CMP_DATA_DIR"):
    os.environ["CMP_DATA_DIR"] = tempfile.mkdtemp(prefix="cmp_tests_v141_reports_")
if sys.platform == "win32":
    os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(os.environ.get("WINDIR", r"C:\\Windows"), "Fonts"))

try:
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QColor, QIcon, QImage
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication, QPushButton, QWidget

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


def _img(qicon, size=20):
    return qicon.pixmap(size, size).toImage()


def _seed(tmp: Path):
    from app.data.sample_data import Creator
    from app.storage.creator_store import CreatorStore
    from app.storage.library_store import AssetRecord, LibraryStore, VideoRecord

    store = LibraryStore(tmp / "creators.db")
    photo = tmp / "face.png"
    image = QImage(64, 64, QImage.Format.Format_RGB32)
    image.fill(QColor("#3366CC"))
    image.save(str(photo))
    creators = CreatorStore(store.path)
    creators.add(Creator("@with.photo", "Hair", "1K", "0", 0, 0, 2, platform="YouTube", photo_path=str(photo)))
    creators.add(Creator("@no.photo", "Hair", "1K", "0", 0, 0, 3, platform="TikTok"))
    with_pic = store.add_asset(AssetRecord("Pic Channel", "YouTube", 10, "Monetized", 5, avatar_path=str(photo)))
    store.add_asset(AssetRecord("Plain Page", "Facebook", 10, "Monetized", 5))
    store.add_video(VideoRecord("@with.photo", "YouTube", "Clip", "https://www.youtube.com/watch?v=abcdefghijk",
                                views=100, likes=5, asset_id=with_pic.id))
    return store, photo


# ---------------------------------------------------------------------------------------------- pure
class PresetTests(unittest.TestCase):
    def test_presets_follow_the_current_date(self):
        from app.services.report_export import POPOVER_PRESETS, make_period
        from app.widgets.report_controls import preset_range

        today = date(2026, 12, 12)
        self.assertEqual(POPOVER_PRESETS, ("Today", "Last 7 Days", "Last 30 Days", "This Month", "Custom"))
        self.assertEqual(preset_range("Today", today), (today, today))
        self.assertEqual(preset_range("Last 7 Days", today), (date(2026, 12, 6), today))
        self.assertEqual(preset_range("Last 30 Days", today), (date(2026, 11, 13), today))
        self.assertEqual(preset_range("This Month", today), (date(2026, 12, 1), today))
        self.assertEqual(make_period("Today", today=today).range_text, "Today (12 Dec 2026 - 12 Dec 2026)")
        custom = make_period("Custom", date(2026, 12, 9), date(2026, 12, 2), today)
        self.assertEqual(custom.range_text, "Custom Range (2 Dec 2026 - 9 Dec 2026)")   # sorted, valid range

    def test_old_dialog_removed(self):
        source = (ROOT / "app" / "pages" / "reports.py").read_text(encoding="utf-8")
        self.assertNotIn("CustomRangeDialog", source)
        self.assertNotIn("Custom date range", source)


@requires_qt
class DatePopoverTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        _app()

    def setUp(self):
        from app.widgets.report_controls import DateRangePopover

        self.window = QWidget()
        self.window.setWindowFlag(Qt.WindowType.FramelessWindowHint)
        avail = _app().primaryScreen().availableGeometry()
        self.window.setGeometry(avail.x() + 10, avail.y() + 10, min(1100, avail.width() - 20),
                                min(760, avail.height() - 20))
        self.top = QPushButton("Last 30 Days", self.window)
        self.top.setGeometry(600, 20, 240, 42)
        self.bottom = QPushButton("range", self.window)
        self.bottom.setGeometry(40, self.window.height() - 60, 300, 40)
        self.window.show()
        self.popover = DateRangePopover(self.window)
        self.applied = []
        self.popover.applied.connect(lambda *args: self.applied.append(args))
        _pump()

    def tearDown(self):
        self.popover.hide()
        self.window.close()
        self.window.deleteLater()
        _pump()

    def _inside(self, widget):
        from app.widgets import popup_position as pp

        rect, bounds = pp.global_rect(widget), pp.window_bounds(self.window)
        return (rect[0] >= bounds[0] and rect[1] >= bounds[1] and rect[0] + rect[2] <= bounds[0] + bounds[2]
                and rect[1] + rect[3] <= bounds[1] + bounds[3])

    def test_opens_under_the_clicked_control_and_flips_up(self):
        today = date.today()
        self.popover.open_for(self.top, "Last 30 Days", today - timedelta(days=29), today)
        _pump()
        self.assertTrue(self.popover.isVisible())
        anchor = self.top.mapToGlobal(self.top.rect().bottomLeft())
        self.assertEqual(self.popover.side, "below")
        self.assertGreaterEqual(self.popover.y(), anchor.y())
        self.assertLessEqual(self.popover.y() - anchor.y(), 10)
        self.assertTrue(self._inside(self.popover))
        self.assertTrue(self.popover.preset_buttons["Last 30 Days"].isChecked())
        self.popover.hide()
        self.popover.open_for(self.bottom, "Last 30 Days", today - timedelta(days=29), today)
        _pump()
        self.assertEqual(self.popover.side, "above")
        self.assertLessEqual(self.popover.y() + self.popover.height(), self.bottom.mapToGlobal(self.bottom.rect().topLeft()).y())
        self.assertTrue(self._inside(self.popover))

    def test_preset_then_apply(self):
        today = date.today()
        self.popover.open_for(self.top, "Last 30 Days", today - timedelta(days=29), today)
        self.popover.choose_preset("Last 7 Days")
        self.assertEqual(self.popover.range(), (today - timedelta(days=6), today))
        self.assertEqual(self.popover.from_edit.date().toPython(), today - timedelta(days=6))
        self.popover.apply_button.click()
        self.assertEqual(self.applied, [("Last 7 Days", today - timedelta(days=6), today)])
        self.assertFalse(self.popover.isVisible())

    def test_custom_range_in_the_same_popover(self):
        self.popover.open_for(self.top, "Last 30 Days", date(2026, 11, 13), date(2026, 12, 12))
        self.popover.calendar.set_range(date(2026, 12, 1), date(2026, 12, 1))
        self.popover.calendar.pick(date(2026, 12, 3))   # v1.41.0: From first (active field), then To
        self.popover.calendar.pick(date(2026, 12, 9))
        self.assertEqual(self.popover.preset, "Custom")
        self.assertTrue(self.popover.preset_buttons["Custom"].isChecked())
        self.assertEqual(self.popover.range(), (date(2026, 12, 3), date(2026, 12, 9)))
        self.assertEqual(self.popover.to_edit.date().toPython(), date(2026, 12, 9))
        self.popover.to_edit.setDate(self.popover.to_edit.date().addDays(2))         # typing in To
        self.assertEqual(self.popover.range(), (date(2026, 12, 3), date(2026, 12, 11)))
        QTest.keyClick(self.popover, Qt.Key.Key_Return)
        self.assertEqual(self.applied, [("Custom", date(2026, 12, 3), date(2026, 12, 11))])

    def test_month_arrows_and_keyboard(self):
        self.popover.open_for(self.top, "Last 30 Days", date(2026, 11, 13), date(2026, 12, 12))
        self.assertEqual(self.popover.calendar.title(), "December 2026")
        self.popover.calendar.shift_month(1)
        self.assertEqual(self.popover.calendar.title(), "January 2027")
        self.popover.calendar.shift_month(-2)
        self.assertEqual(self.popover.calendar.title(), "November 2026")
        self.popover.calendar.set_range(date(2026, 12, 12), date(2026, 12, 12))
        QTest.keyClick(self.popover.calendar, Qt.Key.Key_Right, Qt.KeyboardModifier.ShiftModifier)
        self.assertEqual(self.popover.range(), (date(2026, 12, 12), date(2026, 12, 13)))

    def test_escape_and_cancel_keep_the_applied_range(self):
        self.popover.open_for(self.top, "Last 30 Days", date(2026, 11, 13), date(2026, 12, 12))
        self.popover.choose_preset("Today")
        QTest.keyClick(self.popover, Qt.Key.Key_Escape)
        self.assertFalse(self.popover.isVisible())
        self.popover.open_for(self.top, "Last 30 Days", date(2026, 11, 13), date(2026, 12, 12))
        self.popover.choose_preset("This Month")
        self.popover.cancel_button.click()
        self.assertEqual(self.applied, [])
        self.assertFalse(self.popover.isVisible())


@requires_qt
class ReportsPageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        _app()

    def setUp(self):
        from app.pages.reports import ReportsPage

        self.tmp = Path(tempfile.mkdtemp(prefix="cmp_v141_reports_db_"))
        self.store, self.photo = _seed(self.tmp)
        self.page = ReportsPage(store=self.store)
        self.page.resize(1500, 1000)
        self.page.show()
        self.page.set_filters(preset="All Time")
        _pump()

    def tearDown(self):
        self.page.date_popover.hide()
        self.page.close()
        self.page.deleteLater()
        _pump()

    def test_filter_menus_have_logos_and_avatars(self):
        from app.resources.icons import platform_icon
        from app.widgets.assets import avatar_pixmap

        page = self.page
        platforms = [page.platform_combo.itemText(i) for i in range(page.platform_combo.count())]
        self.assertEqual(platforms[0], "All Platforms")
        for index, text in enumerate(platforms):
            self.assertEqual(_img(page.platform_combo.itemIcon(index)), _img(platform_icon(text, 20)), text)
        creators = {page.creator_combo.itemData(i): i for i in range(page.creator_combo.count())}
        photo, is_photo = avatar_pixmap("with.photo", str(self.photo), 20, 2)
        self.assertTrue(is_photo)
        self.assertEqual(_img(page.creator_combo.itemIcon(creators["@with.photo"])), _img(QIcon(photo)))
        initials, is_photo = avatar_pixmap("no.photo", "", 20, 3)
        self.assertFalse(is_photo)
        self.assertEqual(_img(page.creator_combo.itemIcon(creators["@no.photo"])), _img(QIcon(initials)))
        for combo in (page.platform_combo, page.creator_combo, page.asset_combo):
            for index in range(combo.count()):
                self.assertFalse(combo.itemIcon(index).isNull(), combo.itemText(index))
        assets = [page.asset_combo.itemText(i) for i in range(page.asset_combo.count())]
        self.assertEqual(assets[:1], ["All Assets"])
        self.assertIn("Pic Channel", assets)

    def test_selected_option_icon_in_closed_field(self):
        page = self.page
        index = page.creator_combo.findData("@with.photo")
        page.creator_combo.setCurrentIndex(index)
        page.creator_combo.activated.emit(index)
        _pump()
        current = page.creator_combo.currentIndex()
        self.assertEqual(page.creator_combo.itemData(current), "@with.photo")
        self.assertFalse(page.creator_combo.itemIcon(current).isNull())
        self.assertEqual(page.creator_combo.iconSize().width(), 20)

    def test_both_triggers_share_one_popover(self):
        page = self.page
        page.set_filters(preset="Last 30 Days")
        page.open_date_popover(page.range_button)
        _pump()
        popover = page.date_popover
        self.assertTrue(popover.isVisible())
        self.assertIs(popover.anchor, page.range_button)
        anchor = page.range_button.mapToGlobal(page.range_button.rect().bottomLeft())
        if popover.side == "below":
            self.assertGreaterEqual(popover.y(), anchor.y())
        popover.cancel()
        page.preset_button.click()
        _pump()
        self.assertTrue(popover.isVisible())
        self.assertIs(popover.anchor, page.preset_button)
        self.assertIs(page.date_popover, popover)

    def test_apply_updates_filters_and_both_labels_escape_keeps(self):
        page = self.page
        page.set_filters(preset="Last 30 Days")
        page.open_date_popover(page.preset_button)
        popover = page.date_popover
        popover.calendar.set_range(date(2026, 12, 1), date(2026, 12, 1))
        popover.calendar.pick(date(2026, 12, 2))
        popover.calendar.pick(date(2026, 12, 9))
        popover.apply()
        _pump()
        self.assertEqual((page.filters.preset, page.filters.custom_start, page.filters.custom_end),
                         ("Custom", date(2026, 12, 2), date(2026, 12, 9)))
        self.assertEqual(page.preset_button.text(), "Custom Range")
        self.assertEqual(page.range_button.text(), "Custom Range (2 Dec 2026 - 9 Dec 2026)")
        page.open_date_popover(page.range_button)
        popover.choose_preset("Today")
        QTest.keyClick(popover, Qt.Key.Key_Escape)
        _pump()
        self.assertEqual(page.filters.preset, "Custom")                 # Escape kept the applied range
        page.open_date_popover(page.range_button)
        self.assertEqual(popover.range(), (date(2026, 12, 2), date(2026, 12, 9)))
        popover.choose_preset("Last 7 Days")
        popover.apply()
        _pump()
        self.assertEqual(page.filters.preset, "Last 7 Days")
        self.assertEqual(page.preset_button.text(), "Last 7 Days")
        self.assertTrue(page.range_button.text().startswith("Last 7 Days ("))

    def test_top_videos_use_the_report_thumbnail(self):
        from app.widgets.report_controls import ReportVideoThumb

        thumbs = self.page.videos_holder.findChildren(ReportVideoThumb) if hasattr(self.page, "videos_holder") else []
        if not thumbs:
            thumbs = self.page.findChildren(ReportVideoThumb)
        self.assertEqual(len(thumbs), 1)


@requires_qt
class VideoThumbTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        _app()

    def _wait(self, predicate, rounds=200):
        for _ in range(rounds):
            if predicate():
                return True
            QTest.qWait(10)
        return predicate()

    def test_real_thumbnail_from_the_shared_loader(self):
        from app.storage.library_store import VideoRecord
        from app.widgets.report_controls import ReportVideoThumb
        from app.widgets.video_thumbs import VideoThumbnailProvider

        tmp = Path(tempfile.mkdtemp(prefix="cmp_v141_thumb_"))
        frame = tmp / "frame.jpg"
        image = QImage(160, 90, QImage.Format.Format_RGB32)
        image.fill(QColor("#C03020"))
        image.save(str(frame))
        provider = VideoThumbnailProvider()
        video = VideoRecord("@x", "YouTube", "Clip", "https://www.youtube.com/watch?v=v141thumb01",
                            thumbnail_path=str(frame))
        thumb = ReportVideoThumb(video, provider=provider)
        self.assertTrue(thumb.key)
        self.assertTrue(self._wait(lambda: thumb.has_photo))
        same = ReportVideoThumb(video, provider=provider)               # second row: served from the cache
        self.assertTrue(self._wait(lambda: same.has_photo))
        self.assertIn(thumb.key, provider.cache)
        center = thumb.pixmap().toImage().pixelColor(thumb.pixmap().width() // 2, thumb.pixmap().height() // 2)
        self.assertGreater(center.lightness(), 200)                     # crisp white play mark in the middle

    def test_neutral_fallback(self):
        from app.storage.library_store import VideoRecord
        from app.widgets.report_controls import ReportVideoThumb
        from app.widgets.video_thumbs import VideoThumbnailProvider

        thumb = ReportVideoThumb(VideoRecord("@x", "YouTube", "No media", ""), provider=VideoThumbnailProvider())
        _pump()
        self.assertEqual(thumb.key, "")
        self.assertFalse(thumb.has_photo)
        self.assertFalse(thumb.pixmap().isNull())


if __name__ == "__main__":
    unittest.main()
