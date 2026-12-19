"""Tests for v1.42.0 (test file v147): compact Asset Details > Recent Performance card + in-app Performance window.

Numbers come only from synced snapshots (library_store.video_snapshots): Total views (30d) = views of the videos
published in the last 30 days, change vs the previous 30 days (only when that period is covered), 8 weekly buckets,
Videos / Best / Avg. Views | Uploads toggle, empty state, Details opens the Performance page (v1.50.0, was a dialog), dialog KPIs / table, Open stays
in the app (no QDesktopServices / webbrowser), CSV export. Temp LibraryStore / CMP_DATA_DIR only; no network.
"""

import os as _cmp_os  # v1.56.1: cmp_* temp folders of this module are removed when the tests end
import sys as _cmp_sys
_cmp_sys.path.insert(0, _cmp_os.path.dirname(_cmp_os.path.abspath(__file__)))
import _temp_cleanup  # noqa: E402,F401
import os

os.environ.setdefault("CMP_DEMO_DATA", "1")  # v1.46.2: these tests use the built-in sample data

import csv
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
if not os.environ.get("CMP_DATA_DIR"):
    os.environ["CMP_DATA_DIR"] = tempfile.mkdtemp(prefix="cmp_tests_v147_")
if sys.platform == "win32":
    os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(os.environ.get("WINDIR", r"C:\\Windows"), "Fonts"))

try:
    from PySide6.QtWidgets import QApplication

    QT_ERROR = ""
except ImportError as error:  # pragma: no cover
    QT_ERROR = str(error)

requires_qt = unittest.skipIf(bool(QT_ERROR), f"Qt not available on this machine: {QT_ERROR}")

NOW = datetime.now(timezone.utc).replace(microsecond=0)
# (video id, days ago published, views, likes)
SAMPLE = [("v01", 2, 1_000, 50), ("v02", 9, 2_000, 100), ("v03", 16, 3_000, None), ("v04", 25, 4_000, 200),
          ("v05", 33, 500, 10), ("v06", 40, 1_500, None), ("v07", 50, 3_000, 30), ("v08", 70, 900, None)]


def _app():
    app = QApplication.instance() or QApplication(sys.argv[:1])
    if not app.styleSheet():
        app.setStyleSheet((ROOT / "app" / "styles" / "theme.qss").read_text(encoding="utf-8"))
    return app


def _pump(times: int = 6):
    for _ in range(times):
        _app().processEvents()


class _V:
    def __init__(self, video_id, days, views, likes):
        self.video_id, self.views, self.likes = video_id, views, likes
        self.title = f"Video {video_id}"
        self.published_at = (NOW - timedelta(days=days)).isoformat()
        self.url = f"https://www.youtube.com/watch?v={video_id}"


def seed(store, asset_id, rows=SAMPLE, captured=None, extra_capture=None):
    captured = captured or (NOW - timedelta(hours=1)).isoformat()
    feed = "https://www.youtube.com/feeds/videos.xml?channel_id=UCx"
    store.save_video_snapshots(asset_id, [(_V(*row), feed) for row in rows], captured, "YouTube RSS")
    if extra_capture:   # an older count of every video (-> trend sparkline)
        older = [(vid, days, int(views * .8) if views else views, likes) for vid, days, views, likes in rows]
        store.save_video_snapshots(asset_id, [(_V(*row), feed) for row in older], extra_capture, "YouTube RSS")


def grouped(rows=SAMPLE):
    out = {}
    for index, (vid, days, views, likes) in enumerate(rows):
        out[vid] = [{"id": index, "video_id": vid, "title": f"Video {vid}",
                     "published_at": (NOW - timedelta(days=days)).isoformat(), "url": f"https://youtu.be/{vid}",
                     "views": views, "likes": likes, "captured_at": NOW.isoformat(), "source": "YouTube RSS",
                     "source_url": "feed"}]
    return out


class SummaryTests(unittest.TestCase):
    def test_30d_total_change_best_avg(self):
        from app.services.asset_performance import performance_videos, summarize

        videos = performance_videos(grouped())
        self.assertEqual([v.video_id for v in videos][:2], ["v01", "v02"])     # newest published first
        s = summarize(videos, 30, NOW, weeks=8)
        self.assertEqual(s.total_views, 10_000)                                  # v01..v04
        self.assertEqual(s.uploads, 4)
        self.assertEqual(s.best, 4_000)
        self.assertEqual(s.avg, 2_500)
        self.assertEqual(s.prev_views, 5_000)                                    # v05..v07 (30-60 days)
        self.assertEqual(s.change, 100.0)
        self.assertEqual(s.engagement, round(350 * 100 / 7_000, 1))             # only videos with likes
        self.assertEqual(len(s.buckets), 8)
        self.assertEqual(sum(b.uploads for b in s.buckets), 7)                   # v08 (70d) is older than 8 weeks
        self.assertEqual(s.buckets[-1].views, 1_000)                             # latest week = v01
        self.assertEqual(s.buckets[-2].views, 2_000)

    def test_no_change_without_previous_period(self):
        from app.services.asset_performance import performance_videos, summarize

        s = summarize(performance_videos(grouped(SAMPLE[:4])), 30, NOW)
        self.assertIsNone(s.prev_views)
        self.assertIsNone(s.change)

    def test_change_hidden_when_feed_does_not_reach_previous_period(self):
        from app.services.asset_performance import performance_videos, summarize

        rows = [(f"n{i:02d}", i, 100, None) for i in range(1, 15)] + [("old", 35, 100, None)]   # 15 = feed limit
        s = summarize(performance_videos(grouped(rows)), 30, NOW)
        self.assertIsNone(s.change)   # the 15-video list only reaches 35 days back, not 60

    def test_engagement_none_without_likes_and_compact_format(self):
        from app.services.asset_performance import format_compact, performance_videos, summarize

        rows = [(vid, days, views, None) for vid, days, views, _ in SAMPLE]
        self.assertIsNone(summarize(performance_videos(grouped(rows)), 30, NOW).engagement)
        self.assertEqual(format_compact(6_800_000), "6.8M")
        self.assertEqual(format_compact(456_000), "456K")
        self.assertEqual(format_compact(999), "999")
        self.assertEqual(format_compact(None), "—")

    def test_csv_export(self):
        from app.services.asset_performance import CSV_HEADER, export_csv, performance_videos

        path = Path(tempfile.mkdtemp(prefix="cmp_v147_csv_")) / "out.csv"
        videos = performance_videos(grouped(SAMPLE[:3]))
        self.assertEqual(export_csv(path, videos), 3)
        with open(path, encoding="utf-8-sig", newline="") as handle:
            rows = list(csv.reader(handle))
        self.assertEqual(tuple(rows[0]), CSV_HEADER)
        self.assertEqual(rows[1][0], "Video v01")
        self.assertEqual(rows[1][2], "1000")
        self.assertEqual(rows[3][3], "")          # no like count -> empty cell, never invented


@requires_qt
class PerformanceUiTests(unittest.TestCase):
    def setUp(self):
        from app.pages.assets import AssetsPage
        from app.services.asset_import import STORE_ID_OFFSET
        from app.storage.library_store import AssetRecord, LibraryStore
        from app.widgets.asset_performance import PerformancePage

        self.app = _app()
        PerformancePage.thumbnails_enabled = False
        self.tmp = Path(tempfile.mkdtemp(prefix="cmp_v147_"))
        self.store = LibraryStore(self.tmp / "creators.db")
        self.yt = self.store.add_asset(AssetRecord(name="GTA Daily", platform="YouTube", handle="@gtadaily",
                                                   youtube_channel_id="UCTlqYXP37sSJL5wE0MEbEYw", page_type="Channel",
                                                   last_sync_at=NOW.isoformat(), sync_status="OK"))
        self.ig = self.store.add_asset(AssetRecord(name="Mari Ramirez", platform="Instagram", handle="@mar__92",
                                                   asset_type="Profile"))
        self.empty_yt = self.store.add_asset(AssetRecord(name="New Channel", platform="YouTube", handle="@newch",
                                                         youtube_channel_id="UCaaaaaaaaaaaaaaaaaaaaaa"))
        seed(self.store, self.yt.id, extra_capture=(NOW - timedelta(days=2)).isoformat())
        self.offset = STORE_ID_OFFSET
        self.external = []
        self.patchers = [mock.patch("PySide6.QtGui.QDesktopServices.openUrl",
                                    side_effect=lambda url: self.external.append(url)),
                         mock.patch("webbrowser.open", side_effect=lambda *a, **k: self.external.append(a))]
        for patcher in self.patchers:
            patcher.start()
        self.page = AssetsPage(store=self.store)
        self.page.creators_override = []
        self.page.sync_in_background = False
        self.page.resize(1500, 950)
        self.page.show()
        _pump()

    def tearDown(self):
        from app.widgets.asset_performance import PerformancePage

        PerformancePage.thumbnails_enabled = True
        self.page.close_performance()
        for patcher in self.patchers:
            patcher.stop()
        self.page.close()
        self.page.deleteLater()
        _pump()

    def _select(self, record):
        self.page.select_asset(self.offset + record.id)
        _pump()
        return self.page.details.performance

    def test_card_shows_real_metrics(self):
        card = self._select(self.yt)
        self.assertTrue(card.body.isVisibleTo(card))
        self.assertFalse(card.empty.isVisibleTo(card))
        self.assertEqual(card.total_value.text(), "10K")
        self.assertTrue(card.change.isVisibleTo(card))
        self.assertIn("100%", card.change.text())
        self.assertEqual(card.change.property("trend"), "up")
        self.assertEqual(card.mini["videos"].text(), "4")
        self.assertEqual(card.mini["best"].text(), "4K")
        self.assertEqual(card.mini["avg"].text(), "2.5K")
        self.assertEqual(len(card.chart.values), 8)
        self.assertEqual(card.chart.values[-1], 1_000)
        self.assertIn("Source: YouTube RSS", card.last_sync.text())
        self.assertTrue(card.last_sync.text().startswith("Last sync:"))
        self.assertTrue(card.details_link.isVisibleTo(card))
        self.assertTrue(self.page.details.sync_button.isVisibleTo(self.page.details))

    def test_toggle_switches_chart_metric(self):
        card = self._select(self.yt)
        views = list(card.chart.values)
        card.uploads_button.click()
        self.assertEqual(card.chart_metric, "uploads")
        self.assertEqual(sum(card.chart.values), 7)
        self.assertNotEqual(card.chart.values, views)
        card.views_button.click()
        self.assertEqual(card.chart.values, views)

    def test_empty_states_are_compact(self):
        card = self._select(self.ig)
        self.assertFalse(card.body.isVisibleTo(card))
        self.assertTrue(card.empty.isVisibleTo(card))
        self.assertEqual(card.empty_title.text(), "No performance data yet")
        self.assertFalse(card.empty_sync.isVisibleTo(card))            # Instagram: no RSS sync
        self.assertLess(card.sizeHint().height(), 90)
        card = self._select(self.empty_yt)
        self.assertTrue(card.empty.isVisibleTo(card))
        self.assertTrue(card.empty_sync.isVisibleTo(card))             # YouTube: Sync Now right there
        self.assertIsNone(self.page.open_performance(self.offset + self.ig.id))

    def test_panel_is_shorter_than_before(self):
        card = self._select(self.yt)
        self.assertLess(card.height(), 300)
        details = self.page.details
        actions_top = details.open_button.mapTo(details, details.open_button.rect().topLeft()).y()
        card_bottom = card.mapTo(details, card.rect().bottomLeft()).y()
        self.assertLess(actions_top - card_bottom, 60)                  # Quick Actions follow right after

    def test_details_link_and_chart_click_open_dialog(self):
        from PySide6.QtCore import QPointF, Qt
        from PySide6.QtGui import QMouseEvent

        card = self._select(self.yt)
        card.details_link.click()
        _pump()
        dialog = self.page.performance_dialog
        self.assertIsNotNone(dialog)
        self.assertTrue(dialog.isVisible())
        self.assertFalse(dialog.isWindow())                        # v1.50.0: a page inside My Assets, not a window
        self.assertIn("Performance — GTA Daily", dialog.title.text())
        self.assertEqual(dialog.subtitle.text(), "(YouTube Channel)")
        dialog.back_button.click()                                 # v1.50.0: Back replaces the X
        _pump()
        self.assertIsNone(self.page.performance_dialog)
        centre = QPointF(card.chart.width() / 2, card.chart.height() / 2)
        for kind in (QMouseEvent.Type.MouseButtonPress, QMouseEvent.Type.MouseButtonRelease):
            event = QMouseEvent(kind, centre, centre, Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton,
                                Qt.KeyboardModifier.NoModifier)
            QApplication.sendEvent(card.chart, event)
        _pump()
        self.assertIsNotNone(self.page.performance_dialog)

    def test_dialog_kpis_ranges_and_table(self):
        dialog = self.page.open_performance(self.offset + self.yt.id)
        _pump()
        self.assertEqual(dialog.kpi["views"].value.text(), "10K")
        self.assertTrue(dialog.kpi["views"].change.isVisibleTo(dialog.kpi["views"]))
        self.assertEqual(dialog.kpi["avg"].value.text(), "2.5K")
        self.assertEqual(dialog.kpi["uploads"].value.text(), "4")
        self.assertEqual(dialog.kpi["engagement"].value.text(), f"{round(350 * 100 / 7000, 1):g}%")
        self.assertEqual(len(dialog.rows), 4)
        self.assertEqual(dialog.rows[0]["title"].text(), "Video v01")
        self.assertEqual(dialog.rows[0]["views"].text(), "1,000")
        self.assertIn("Trend", dialog.headers)                       # two dated counts per video
        self.assertIn("Source: YouTube RSS", dialog.last_sync.text())
        dialog.range_combo.setCurrentIndex(1)                        # 90 days
        self.assertEqual(dialog.kpi["uploads"].value.text(), "8")
        self.assertEqual(len(dialog.rows), 8)
        self.assertFalse(dialog.kpi["views"].change.isVisibleTo(dialog.kpi["views"]))   # no 90-180d data
        dialog.range_combo.setCurrentIndex(2)                        # All
        self.assertEqual(len(dialog.rows), 8)
        parent = self.page.window()
        self.assertLessEqual(dialog.width(), max(parent.width(), 760))

    def test_dialog_without_likes_or_history(self):
        from app.storage.library_store import AssetRecord

        plain = self.store.add_asset(AssetRecord(name="Plain", platform="YouTube", handle="@plain",
                                                 youtube_channel_id="UCbbbbbbbbbbbbbbbbbbbbbb"))
        seed(self.store, plain.id, rows=[(vid, d, v, None) for vid, d, v, _ in SAMPLE])
        self.page.reload_saved()
        dialog = self.page.open_performance(self.offset + plain.id)
        self.assertEqual(dialog.kpi["engagement"].value.text(), "—")
        self.assertEqual(dialog.kpi["engagement"].toolTip(), "Not available from this source")
        self.assertNotIn("Trend", dialog.headers)

    def test_open_stays_in_app(self):
        dialog = self.page.open_performance(self.offset + self.yt.id)
        opened = []
        self.page.asset_browser.open = lambda target, username="": opened.append(target)
        dialog.rows[0]["open"].click()
        _pump()
        self.assertEqual(len(opened), 1)
        self.assertEqual(opened[0].url, "https://www.youtube.com/watch?v=v01")
        self.assertTrue(opened[0].ok)
        self.assertIs(self.page.center_stack.currentWidget(), self.page.asset_browser)
        self.assertIsNone(self.page.performance_dialog)
        self.assertEqual(self.external, [])

    def test_no_external_browser_in_performance_code(self):
        for name in ("app/widgets/asset_performance.py", "app/services/asset_performance.py"):
            source = (ROOT / name).read_text(encoding="utf-8")
            self.assertNotIn("QDesktopServices", source, name)
            self.assertNotIn("webbrowser", source, name)

    def test_export_csv_through_save_dialog(self):
        dialog = self.page.open_performance(self.offset + self.yt.id)
        target = str(self.tmp / "gta")
        with mock.patch("app.widgets.asset_performance.QFileDialog.getSaveFileName", return_value=(target, "")):
            path = dialog.export()
        self.assertTrue(path.endswith(".csv"))
        with open(path, encoding="utf-8-sig", newline="") as handle:
            rows = list(csv.reader(handle))
        self.assertEqual(len(rows), 5)                                  # header + 4 videos (30 days)
        self.assertEqual(rows[1][0], "Video v01")
        with mock.patch("app.widgets.asset_performance.QFileDialog.getSaveFileName", return_value=("", "")):
            self.assertEqual(dialog.export(), "")

    def test_sync_now_from_dialog_refreshes(self):
        dialog = self.page.open_performance(self.offset + self.yt.id)
        calls = []
        self.page.youtube_fetch = lambda url: calls.append(url) or (_ for _ in ()).throw(OSError("offline"))
        dialog.sync_button.click()
        _pump()
        self.assertEqual(len(calls), 1)
        self.assertIs(self.page.performance_dialog, dialog)
        self.assertEqual(len(dialog.rows), 4)                          # failed sync keeps the saved data


if __name__ == "__main__":
    unittest.main()
