"""Tests for v1.35.0: Creator Details panel (owner mockup) + Video Manager compact pagination footer.

Creator Details: no Pause button, the eight Basic Information rows (icon + label left, value right), "Recent Videos
(@user)" + View All in one row, "No videos fetched yet" card for a creator without fetched videos, the creator's real
library videos otherwise, one 50/50 Quick Actions row (Open Creator Page / Delete Creator, equal heights) wired to the
existing open handler and delete confirmation, panel filling the whole column height with even section gaps and
scrolling only when the window is too short.
Video Manager: one bottom-left group "Showing a–b of N videos ‹ 1 2 3 4 … N › 10 / page", no "Rows per page",
Prev / Next disabled on the first / last page, page-size change, counts from the FILTERED list, ellipsis, Grid and
List sharing one pagination state.

Temp CMP_DATA_DIR / temp stores only (the real creators.db is never touched).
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
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
if not os.environ.get("CMP_DATA_DIR"):
    os.environ["CMP_DATA_DIR"] = tempfile.mkdtemp(prefix="cmp_tests_v135_")
if sys.platform == "win32":
    os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(os.environ.get("WINDIR", r"C:\\Windows"), "Fonts"))

try:
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication, QLabel, QPushButton

    QT_ERROR = ""
except ImportError as error:  # pragma: no cover
    QT_ERROR = str(error)

requires_qt = unittest.skipIf(bool(QT_ERROR), f"Qt not available on this machine: {QT_ERROR}")

TAG = "zqv135pg"           # unique search token for this module's Video Manager videos
VIDEO_COUNT = 125          # 13 pages of 10 -> "1 2 3 4 … 13"


def _app():
    app = QApplication.instance() or QApplication(sys.argv[:1])
    if not app.styleSheet():
        app.setStyleSheet((ROOT / "app" / "styles" / "theme.qss").read_text(encoding="utf-8"))
    return app


def _pump(times: int = 4):
    app = _app()
    for _ in range(times):
        app.processEvents()


# ---------------------------------------------------------------------------------------------- Creator Details
@requires_qt
class CreatorDetailsPanelTests(unittest.TestCase):
    def setUp(self):
        from app.data.sample_data import Creator
        from app.storage.creator_store import CreatorStore
        from app.storage.library_store import LibraryStore, VideoRecord

        self.app = _app()
        self.tmp = Path(tempfile.mkdtemp(prefix="cmp_v135_details_"))
        self.store = CreatorStore(self.tmp / "creators.db")
        self.library = LibraryStore(self.tmp / "library.db")
        self.store.add(Creator(username="@zqempty", niche="Protective & Textured", followers="99.1K", views="0",
                               videos=0, pending=0, avatar=1, platform="Instagram", source="manual",
                               sub_niches=("Silk Press",), audio_types=("Voice-over",), country="United States",
                               profile_url="https://www.instagram.com/zqempty/"))
        self.store.add(Creator(username="@zqbusy", niche="Barber & Modern Cuts", followers="1.8M", views="0",
                               videos=0, pending=0, avatar=2, platform="Instagram", source="manual"))
        for index in range(5):
            self.library.add_video(VideoRecord(creator_username="ZQBUSY" if index % 2 else "@zqbusy",
                                               platform="Instagram", title=f"busy clip {index}",
                                               url=f"https://example.com/zqbusy/{index}", views=1000 * (index + 1),
                                               likes=10 * (index + 1),
                                               download_status="Downloaded" if index % 2 else "Pending",
                                               created_at=f"2026-12-0{index + 1}T10:00:00"))
        self.library.add_video(VideoRecord(creator_username="@someoneelse", title="not mine",
                                           url="https://example.com/other/1"))
        self.widgets = []

    def tearDown(self):
        for widget in self.widgets:
            widget.close()
            widget.deleteLater()
        self.app.processEvents()

    def _page(self, width=1700, height=1100):
        from app.pages import creators as module

        with mock.patch.object(module, "creator_store", lambda: self.store):
            page = module.CreatorsPage()
        page.library = self.library
        page.resize(width, height)
        page.show()
        _pump()
        self.widgets.append(page)
        return page

    def _select(self, page, username):
        page.select_creator(username)
        _pump(6)
        page.details.balance()
        _pump()
        return page.details

    def test_no_pause_button_and_basic_information_rows(self):
        page = self._page()
        details = self._select(page, "@zqempty")
        texts = [button.text().strip() for button in details.findChildren(QPushButton)]
        self.assertFalse(any("Pause" in text or "Resume" in text for text in texts), texts)
        self.assertFalse(hasattr(details, "pause_button"))
        self.assertEqual([details.info_captions[key].text() for _i, _l, key in details.INFO_ROWS],
                         ["Username", "Main Niche", "Sub-Niches", "Audio Type", "Platform", "Country", "Status",
                          "Joined Date"])
        self.assertEqual(details.info_values["username"].text(), "@zqempty")
        self.assertEqual(details.info_values["niche"].text(), "Protective & Textured")
        self.assertEqual(details.info_values["sub_niches"].text(), "Silk Press")
        self.assertEqual(details.info_values["audio_types"].text(), "Voice-over")
        self.assertEqual(details.info_values["country"].text(), "United States")
        self.assertIn("Active", details.info_status.text())
        for key, value in details.info_values.items():   # value right-aligned, label left of it
            self.assertTrue(value.alignment() & Qt.AlignmentFlag.AlignRight, key)
            self.assertLess(details.info_captions[key].x(), value.x() + 1, key)
        # tabs in one row
        bar = details.tabs.tabBar()
        self.assertEqual([bar.tabText(i) for i in range(bar.count())],
                         ["Overview", "Videos (0)", "Downloads", "Uploads", "Notes"])
        self.assertEqual(len({bar.tabRect(i).top() for i in range(bar.count())}), 1)
        self.assertLessEqual(bar.tabRect(bar.count() - 1).right(), bar.width())

    def test_empty_videos_card(self):
        page = self._page()
        details = self._select(page, "@zqempty")
        self.assertEqual(details.recent_title.text(), "Recent Videos (@zqempty)")
        self.assertFalse(details.videos_empty.isHidden())
        self.assertEqual(details.videos_empty_text.text(), "No videos fetched yet")
        self.assertEqual(details.recent_videos, [])
        self.assertTrue(details.video_rows_host.isHidden())
        # heading row: title and View All on one line
        title, view_all = details.recent_title, details.view_all_button
        self.assertLess(abs(title.mapTo(details, title.rect().center()).y()
                            - view_all.mapTo(details, view_all.rect().center()).y()), 4)

    def test_creator_videos_listed_from_library(self):
        page = self._page()
        details = self._select(page, "@zqbusy")
        self.assertTrue(details.videos_empty.isHidden())
        self.assertEqual([video["caption"] for video in details.recent_videos],
                         ["busy clip 4", "busy clip 3", "busy clip 2"])   # newest first, handle match ignores case / @
        self.assertEqual(details.tabs.tabText(1), "Videos (5)")
        self.assertEqual(details.stat_values[2].text(), "5")
        self.assertGreaterEqual(len(details.visible_video_rows()), 1)

    def test_quick_actions_row_wired_to_existing_handlers(self):
        from app.pages import creators as module

        page = self._page()
        details = self._select(page, "@zqempty")
        open_button, delete_button = details.open_button, details.delete_button
        self.assertEqual(open_button.text().strip(), "Open Creator Page")
        self.assertEqual(delete_button.text().strip(), "Delete Creator")
        self.assertEqual(open_button.objectName(), "OpenCreatorButton")
        self.assertEqual(delete_button.objectName(), "DangerButton")
        self.assertEqual(open_button.height(), delete_button.height())
        self.assertEqual(open_button.y(), delete_button.y())
        self.assertLessEqual(abs(open_button.width() - delete_button.width()), 2)
        self.assertLess(open_button.x(), delete_button.x())
        # v1.38.0: Open Creator Page opens the in-app profile browser (centre area) on the saved profile URL
        with mock.patch.object(page.profile_browser, "open") as opened:
            open_button.click()
        opened.assert_called_once()
        self.assertEqual(opened.call_args[0][0].url, "https://www.instagram.com/zqempty/")
        self.assertTrue(page.profile_browser_open)
        page.close_creator_page()
        self.assertFalse(page.profile_browser_open)
        with mock.patch.object(module.QMessageBox, "question", return_value=module.QMessageBox.StandardButton.No) as ask:
            delete_button.click()
        ask.assert_called_once()
        self.assertIsNotNone(page._creator("@zqempty"))
        with mock.patch.object(module.QMessageBox, "question", return_value=module.QMessageBox.StandardButton.Yes):
            delete_button.click()
        _pump()
        self.assertIsNone(page._creator("@zqempty"))
        self.assertNotIn("@zqempty", [creator.username for creator in self.store.list_creators()])

    def test_panel_fills_height_with_even_gaps(self):
        page = self._page(1700, 1100)
        details = self._select(page, "@zqempty")
        scroll = page.details_scroll
        self.assertEqual(scroll.verticalScrollBar().maximum(), 0)
        self.assertLessEqual(details.height(), scroll.viewport().height())
        gaps = details.section_gap_heights()
        self.assertEqual(len(gaps), 4)
        # every gap stays compact on a tall window (no spare height pushed into the sections)
        self.assertEqual(gaps, [details._gap_base(index) for index in range(4)])
        from app import ui_scale
        self.assertEqual(gaps[2], gaps[3], gaps)
        self.assertTrue(ui_scale.px(12) <= gaps[2] <= ui_scale.px(16), gaps)
        # the card ends right under Quick Actions with a small inset
        bottom = details.delete_button.mapTo(details, details.delete_button.rect().bottomLeft()).y()
        self.assertGreater(bottom, details.height() - 40)
        self.assertLess(bottom, details.height() - 4)

    def test_short_window_scrolls(self):
        page = self._page(1700, 560)
        details = self._select(page, "@zqbusy")
        self.assertGreater(page.details_scroll.verticalScrollBar().maximum(), 0)
        gaps = details.section_gap_heights()
        self.assertEqual(gaps, [details._gap_base(index) for index in range(4)])   # minimum gaps only
        self.assertEqual(len(details.visible_video_rows()), 1)   # fewer recent rows before scrolling
        # the panel is exactly its natural height (hidden rows leave no stray space between the sections)
        details.content_layout.invalidate()
        self.assertLessEqual(abs(details.height() - details._natural_height), 1)
        profile_bottom = details.avatar.mapTo(details, details.avatar.rect().bottomLeft()).y()
        stats_top = details.stat_values[0].mapTo(details, details.stat_values[0].rect().topLeft()).y()
        self.assertLess(stats_top - profile_bottom, 30)
        page.resize(1700, 1300)
        _pump(6)
        details.balance()
        _pump()
        self.assertEqual(page.details_scroll.verticalScrollBar().maximum(), 0)
        self.assertEqual(len(details.visible_video_rows()), 3)


# ---------------------------------------------------------------------------------------------- Video Manager
_SEEDED = {}


def _seed_videos():
    if _SEEDED:
        return _SEEDED
    from app.storage.library_store import VideoRecord, library_store

    lib = library_store()
    for index in range(VIDEO_COUNT):
        lib.add_video(VideoRecord(creator_username=f"@{TAG}creator{index % 5}", platform="Instagram",
                                  title=f"{TAG} clip {index:03d}", url=f"https://example.com/{TAG}/{index}",
                                  views=100 + index, likes=index,
                                  download_status="Downloaded" if index % 3 == 0 else "Pending"))
    _SEEDED["downloaded"] = sum(1 for index in range(VIDEO_COUNT) if index % 3 == 0)
    return _SEEDED


@requires_qt
class VideoManagerPaginationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        _app()
        _seed_videos()

    def setUp(self):
        self.pages = []
        # v1.48.1 the real defaults are 100 / page (25-500); these tests keep checking the pager mechanics at 10 / page
        self._sizes = mock.patch.multiple("app.pages.videos", VIDEO_PAGE_SIZES=(10, 20, 50), VIDEO_DEFAULT_PAGE_SIZE=10)
        self._sizes.start()

    def tearDown(self):
        self._sizes.stop()
        for page in self.pages:
            page.close()
            page.deleteLater()
        _app().processEvents()

    def page(self, width=1700, height=1000):
        from app.pages.videos import VideosPage

        page = VideosPage()
        page.set_view_mode("grid")
        page.resize(width, height)
        page.show()
        page.search.setText(TAG)
        _pump()
        self.pages.append(page)
        return page

    @staticmethod
    def gaps(bar):
        return [label for label in bar.findChildren(QLabel) if label.objectName() == "PageGap" and label.isVisible()]

    def test_first_page_footer_group(self):
        page = self.page()
        bar = page.pagination
        self.assertEqual(len(page._filtered_videos()), VIDEO_COUNT)
        self.assertEqual(bar.counter.text(), f"Showing 1–10 of {VIDEO_COUNT} videos")
        self.assertEqual(bar.page_labels(), ["1", "2", "3", "4", "13"])
        self.assertEqual(len(self.gaps(bar)), 1)                        # ellipsis before the last page
        self.assertEqual(bar.active_page_button().text(), "1")
        self.assertFalse(bar.prev_button.isEnabled())
        self.assertTrue(bar.next_button.isEnabled())
        self.assertEqual(bar.size_combo.currentText(), "10 / page")
        self.assertEqual([bar.size_combo.itemData(i) for i in range(bar.size_combo.count())], [10, 20, 50])
        # one compact group at the bottom-left: summary, ‹, numbers, ›, "10 / page" in that order, tightly packed
        self.assertLess(bar.x(), 4)
        order = [bar.counter, bar.prev_button, *bar.page_buttons, bar.next_button, bar.size_combo]
        xs = [widget.x() for widget in order]
        self.assertEqual(xs, sorted(xs))
        self.assertLess(bar.size_combo.x() - bar.next_button.geometry().right(), 20)
        self.assertLess(bar.prev_button.x() - bar.counter.geometry().right(), 24)
        self.assertGreater(bar.y(), page.view_stack.geometry().bottom() - 1)
        self.assertFalse([l for l in page.findChildren(QLabel) if "Rows per page" in l.text()])

    def test_last_page_and_navigation(self):
        page = self.page()
        bar = page.pagination
        bar.page_buttons[-1].click()
        _pump()
        self.assertEqual(page.current_page, 13)
        self.assertEqual(bar.counter.text(), f"Showing 121–{VIDEO_COUNT} of {VIDEO_COUNT} videos")
        self.assertEqual(bar.page_labels(), ["1", "10", "11", "12", "13"])
        self.assertEqual(bar.active_page_button().text(), "13")
        self.assertTrue(bar.prev_button.isEnabled())
        self.assertFalse(bar.next_button.isEnabled())
        bar.next_button.click()                                        # disabled: no change
        self.assertEqual(page.current_page, 13)
        self.assertEqual(len(page.page_records), 5)
        bar.prev_button.click()
        _pump()
        self.assertEqual(page.current_page, 12)
        self.assertEqual(bar.counter.text(), f"Showing 111–120 of {VIDEO_COUNT} videos")

    def test_page_size_change(self):
        page = self.page()
        bar = page.pagination
        bar.next_button.click()
        bar.size_combo.setCurrentIndex(bar.size_combo.findData(50))
        _pump()
        self.assertEqual(page.rows_per_page, 50)
        self.assertEqual(page.current_page, 1)
        self.assertEqual(bar.counter.text(), f"Showing 1–50 of {VIDEO_COUNT} videos")
        self.assertEqual(bar.page_labels(), ["1", "2", "3"])
        self.assertEqual(self.gaps(bar), [])
        self.assertEqual(len(page.page_records), 50)
        page.set_rows_per_page("20")                                   # legacy text API still works
        self.assertEqual(bar.size_combo.currentText(), "20 / page")
        self.assertEqual(bar.page_labels(), ["1", "2", "3", "4", "5", "6", "7"])   # up to 7 pages: no gap

    def test_counts_follow_filters(self):
        page = self.page()
        bar = page.pagination
        page.set_filter("download", "Downloaded")
        _pump()
        downloaded = _SEEDED["downloaded"]
        self.assertEqual(len(page._filtered_videos()), downloaded)
        pages = -(-downloaded // 10)
        self.assertEqual(bar.counter.text(), f"Showing 1–10 of {downloaded} videos")
        self.assertEqual(bar.page_labels()[-1], str(pages))
        bar.page_buttons[-1].click()
        _pump()
        self.assertFalse(bar.next_button.isEnabled())
        self.assertEqual(bar.counter.text(), f"Showing {(pages - 1) * 10 + 1}–{downloaded} of {downloaded} videos")
        page.search.setText(TAG + " clip 00")                         # 10 matches -> one page, both arrows off
        _pump()
        self.assertEqual(bar.counter.text(), f"Showing 1–{len(page._filtered_videos())} of "
                                             f"{len(page._filtered_videos())} videos")
        self.assertFalse(bar.prev_button.isEnabled())
        self.assertFalse(bar.next_button.isEnabled())

    def test_grid_and_list_share_pagination(self):
        page = self.page()
        bar = page.pagination
        bar.size_combo.setCurrentIndex(bar.size_combo.findData(20))
        page.go_to_page(3)
        _pump()
        summary = bar.counter.text()
        grid_ids = [video.identifier for video in page.page_records]
        page.set_view_mode("list")
        _pump()
        self.assertIs(page.view_stack.currentWidget(), page.table)
        self.assertEqual(page.current_page, 3)
        self.assertEqual(page.rows_per_page, 20)
        self.assertEqual(bar.counter.text(), summary)
        self.assertEqual([video.identifier for video in page.table.videos], grid_ids)
        self.assertEqual(bar.active_page_button().text(), "3")
        bar.next_button.click()
        _pump()
        page.set_view_mode("grid")
        _pump()
        self.assertEqual(page.current_page, 4)
        self.assertEqual(bar.active_page_button().text(), "4")
        self.assertEqual([card.video.identifier for card in page.grid.visible_cards()],
                         [video.identifier for video in page.page_records])


if __name__ == "__main__":
    unittest.main()
