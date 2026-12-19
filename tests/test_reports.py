"""Tests for the Reports page: library_store CRUD, report calculations, export, GUI smoke.

Never touches the owner's real database: every test uses its own temporary database file,
and CMP_DATA_DIR is pointed at a temp folder before any app import.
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
from datetime import date, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
if not os.environ.get("CMP_DATA_DIR"):
    os.environ["CMP_DATA_DIR"] = tempfile.mkdtemp(prefix="cmp_tests_reports_")
if sys.platform == "win32":
    os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(os.environ.get("WINDIR", r"C:\\Windows"), "Fonts"))

try:
    import PySide6.QtWidgets  # noqa: F401

    QT_ERROR = ""
except ImportError as error:  # pragma: no cover
    QT_ERROR = str(error)

try:
    import openpyxl  # noqa: F401

    XLSX_ERROR = ""
except ImportError as error:  # pragma: no cover
    XLSX_ERROR = str(error)

requires_qt = unittest.skipIf(bool(QT_ERROR), f"Qt not available: {QT_ERROR}")

TODAY = date(2026, 10, 31)
NOW = datetime(2026, 10, 31, 12, 0, 0)


def iso(days_ago: float) -> str:
    return (NOW - timedelta(days=days_ago)).isoformat(timespec="seconds")


def fresh_db() -> Path:
    return Path(tempfile.mkdtemp(prefix="cmp_reports_db_")) / "creators.db"


def seed(store):
    """Real rows inserted into a temp test database only."""
    from app.storage.creator_store import CreatorStore
    from app.data.sample_data import Creator
    from app.storage.library_store import AssetRecord, VideoRecord

    creators = CreatorStore(store.path)
    for name, platform in (("@braid.queen", "Instagram"), ("@fade.master", "YouTube"), ("@kid.styles", "TikTok")):
        creators.add(Creator(name, "Hair", "10K", "0", 0, 0, 0, platform=platform))
    with creators._connect() as db:  # make one creator older than the previous period
        db.execute("UPDATE creators SET created_at = ? WHERE username = ?", (iso(70), "@braid.queen"))
        db.execute("UPDATE creators SET created_at = ? WHERE username != ?", (iso(5), "@braid.queen"))

    yt = store.add_asset(AssetRecord("Fade Channel", "YouTube", 3_100_000, "Monetized", 1420, created_at=iso(80)))
    ig = store.add_asset(AssetRecord("Braid Page", "Instagram", 1_800_000, "Not Monetized", 520, created_at=iso(10)))
    store.add_asset(AssetRecord("Kids TT", "TikTok", 750_000, "Suspended", 320, created_at=iso(3)))
    store.add_asset(AssetRecord("", "Facebook", 0, "Monetized", 0, created_at=iso(2)))  # incomplete (no name)

    # current period (last 30 days): 4 videos; previous period (30-60 days ago): 2 videos
    store.add_video(VideoRecord("@fade.master", "YouTube", "Skin fade tutorial", "https://youtu.be/a", views=2_400_000,
                                likes=150_000, download_status="Downloaded", upload_status="Uploaded",
                                asset_id=yt.id, created_at=iso(1)))
    store.add_video(VideoRecord("@braid.queen", "Instagram", "Box braids", "https://instagram.com/p/b", views=1_200_000,
                                likes=75_000, download_status="Downloaded", upload_status="Pending",
                                asset_id=ig.id, created_at=iso(4)))
    store.add_video(VideoRecord("@braid.queen", "Instagram", "Knotless braids", "", views=980_000, likes=68_000,
                                download_status="Pending", created_at=iso(12)))
    store.add_video(VideoRecord("@kid.styles", "TikTok", "Heart braids", "https://tiktok.com/c", views=850_000,
                                likes=54_000, download_status="Downloaded", upload_status="Pending", created_at=iso(20)))
    store.add_video(VideoRecord("@fade.master", "YouTube", "Old fade", "", views=10, likes=1,
                                download_status="Downloaded", upload_status="Uploaded", created_at=iso(40)))
    store.add_video(VideoRecord("@fade.master", "YouTube", "Older fade", "", views=5, likes=1,
                                download_status="Downloaded", upload_status="Pending", created_at=iso(45)))

    store.log_sync("Videos", "45 videos added", "Success", timestamp=iso(2))
    store.log_sync("Creators", "5 creators updated", "Failed", timestamp=iso(6))
    store.log_sync("Creators", "old sync", "success", timestamp=iso(100))


class LibraryStoreTests(unittest.TestCase):
    def test_crud_videos_assets_sync(self):
        from app.storage.library_store import AssetRecord, LibraryStore, VideoRecord

        store = LibraryStore(fresh_db())
        self.assertEqual(store.list_videos(), [])
        self.assertEqual(store.list_assets(), [])
        self.assertEqual(store.list_sync(), [])

        video = store.add_video(VideoRecord("@a", "YouTube", "Title", "https://x", views=5, likes=2))
        self.assertIsNotNone(video.id)
        self.assertTrue(video.created_at)
        updated = store.update_video(video.id, download_status="Downloaded", views=99)
        self.assertEqual(updated.views, 99)
        self.assertTrue(updated.is_downloaded and updated.is_pending_upload)
        with self.assertRaises(ValueError):
            store.update_video(video.id, nope=1)

        asset = store.add_asset(AssetRecord("Main", "TikTok", 1200, "Monetized", 99.5))
        self.assertFalse(asset.is_incomplete)
        asset = store.update_asset(asset.id, incomplete=True, monetization_status="Suspended")
        self.assertTrue(asset.incomplete and asset.is_incomplete)
        self.assertEqual(asset.monetization_status, "Suspended")

        first = store.log_sync("Videos", "1 added", "Success", timestamp="2026-10-01T10:00:00")
        store.log_sync("Assets", "x", "anything-else", timestamp="2026-10-02T10:00:00")
        history = store.list_sync()
        self.assertEqual([r.source for r in history], ["Assets", "Videos"])  # newest first
        self.assertEqual(history[0].status, "Failed")
        self.assertEqual(first.status, "Success")
        self.assertEqual(len(store.list_sync(limit=1)), 1)

        store.delete_asset(asset.id)
        store.delete_video(video.id)
        self.assertEqual(store.list_assets(), [])
        self.assertEqual(store.list_videos(), [])

    def test_shares_creator_database(self):
        from app.storage.creator_store import CreatorStore
        from app.storage.library_store import LibraryStore

        path = fresh_db()
        CreatorStore(path)
        store = LibraryStore(path)
        self.assertEqual(store.path, path)
        with store._connect() as db:
            tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        self.assertTrue({"creators", "videos", "assets", "sync_history"} <= tables)

    def test_default_path_uses_cmp_data_dir(self):
        from app.storage.library_store import LibraryStore

        self.assertEqual(LibraryStore().path.parent, Path(os.environ["CMP_DATA_DIR"]))


class ReportCalculationTests(unittest.TestCase):
    def setUp(self):
        from app.storage.library_store import LibraryStore

        self.store = LibraryStore(fresh_db())

    def report(self, **filters):
        from app.services.report_export import ReportFilters, build_report

        return build_report(ReportFilters(**filters), self.store, today=TODAY)

    def test_empty_database_is_all_zero(self):
        report = self.report()
        for metric in report.metrics:
            self.assertEqual(metric.value, 0, metric.key)
            self.assertIsNone(metric.trend, metric.key)
        self.assertEqual(report.platforms, [])
        self.assertEqual(report.top_videos, [])
        self.assertEqual(report.earnings, [])
        self.assertEqual(report.sync, [])
        self.assertEqual(set(report.actions.values()), {0})
        self.assertEqual(report.metric("earnings").display, "$0")

    def test_summary_and_trends(self):
        seed(self.store)
        report = self.report()  # Last 30 Days
        values = {m.key: m.value for m in report.metrics}
        self.assertEqual(values["creators"], 3)
        self.assertEqual(values["videos"], 4)
        self.assertEqual(values["downloaded"], 3)
        self.assertEqual(values["uploaded"], 1)
        self.assertEqual(values["pending"], 2)
        self.assertEqual(values["assets"], 4)
        self.assertAlmostEqual(values["earnings"], 2260)
        trends = {m.key: m.trend for m in report.metrics}
        self.assertEqual(trends["videos"], 100)       # 4 vs 2
        self.assertEqual(trends["uploaded"], 0)       # 1 vs 1
        self.assertEqual(trends["pending"], 100)      # 2 vs 1
        self.assertEqual(trends["creators"], 200)     # 3 vs 1
        self.assertEqual(trends["assets"], 300)       # 4 vs 1
        self.assertEqual(trends["earnings"], 59)      # 2260 vs 1420

    def test_all_time_hides_trends(self):
        seed(self.store)
        report = self.report(preset="All Time")
        self.assertEqual(report.metric("videos").value, 6)
        self.assertTrue(all(m.trend is None for m in report.metrics))
        self.assertEqual(len(report.sync), 3)

    def test_overview_platforms_earnings_actions(self):
        seed(self.store)
        report = self.report()
        self.assertEqual(report.status_counts, {"Monetized": 2, "Not Monetized": 1, "Suspended": 1})
        self.assertEqual(report.status_percent("Monetized"), 50)
        self.assertEqual([r.platform for r in report.platforms], ["YouTube", "Instagram", "TikTok", "Facebook"])
        youtube = report.platforms[0]
        self.assertEqual((youtube.total_assets, youtube.followers, youtube.monetized), (1, 3_100_000, 1))
        self.assertEqual([e.platform for e in report.earnings][:3], ["YouTube", "Instagram", "TikTok"])
        self.assertEqual(report.earnings[0].percent, 63)
        self.assertEqual(report.actions, {"suspended": 1, "not_monetized": 1, "incomplete": 1, "pending_upload": 2})
        self.assertEqual([v.title for v in report.top_videos][:2], ["Skin fade tutorial", "Box braids"])
        self.assertEqual(len(report.top_videos), 4)
        self.assertEqual([s.details for s in report.sync], ["45 videos added", "5 creators updated"])

    def test_filters(self):
        seed(self.store)
        insta = self.report(platform="Instagram")
        self.assertEqual(insta.metric("creators").value, 1)
        self.assertEqual(insta.metric("videos").value, 2)
        self.assertEqual(insta.metric("assets").value, 1)
        self.assertEqual([r.platform for r in insta.platforms], ["Instagram"])

        creator = self.report(creator="braid.queen")  # matching ignores @ and case
        self.assertEqual(creator.metric("creators").value, 1)
        self.assertEqual(creator.metric("videos").value, 2)

        asset_id = next(a.id for a in self.store.list_assets() if a.name == "Fade Channel")
        by_asset = self.report(asset_id=asset_id)
        self.assertEqual(by_asset.metric("assets").value, 1)
        self.assertEqual(by_asset.metric("videos").value, 1)
        self.assertEqual(by_asset.total_earnings, 1420)

        week = self.report(preset="Last 7 Days")
        self.assertEqual(week.metric("videos").value, 2)
        custom = self.report(preset="Custom", custom_start=date(2026, 10, 10), custom_end=date(2026, 10, 20))
        self.assertEqual(custom.metric("videos").value, 2)  # 12 and 20 days ago
        self.assertIn("10 Oct 2026 - 20 Oct 2026", custom.period.range_text)

    def test_periods_and_helpers(self):
        from app.services.report_export import format_count, format_money, make_period, parse_count

        period = make_period("Last 30 Days", today=TODAY)
        self.assertEqual(period.range_text, "Last 30 Days (2 Oct 2026 - 31 Oct 2026)")
        self.assertEqual(period.previous().end, period.start)
        self.assertEqual(make_period("This Month", today=TODAY).start, datetime(2026, 10, 1))
        self.assertFalse(make_period("All Time").bounded)
        self.assertEqual(parse_count("48.2K"), 48200)
        self.assertEqual(parse_count("1.2M"), 1_200_000)
        self.assertEqual(parse_count("abc"), 0)
        self.assertEqual(format_count(3_100_000), "3.1M")
        self.assertEqual(format_money(1420), "$1,420")


@requires_qt
class ReportExportAndGuiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication

        cls.app = QApplication.instance() or QApplication(sys.argv[:1])
        styles = ROOT / "app" / "styles"
        cls.app.setStyleSheet((styles / "theme.qss").read_text(encoding="utf-8") + "\n"
                              + (styles / "reports.qss").read_text(encoding="utf-8"))

    def setUp(self):
        from app.storage.library_store import LibraryStore

        self.store = LibraryStore(fresh_db())
        self.out = Path(tempfile.mkdtemp(prefix="cmp_reports_out_"))

    @unittest.skipIf(bool(XLSX_ERROR), f"openpyxl not installed: {XLSX_ERROR}")
    def test_export_xlsx(self):
        from openpyxl import load_workbook

        from app.services.report_export import ReportFilters, build_report, export_xlsx

        seed(self.store)
        path = export_xlsx(build_report(ReportFilters(), self.store, today=TODAY), self.out / "report.xlsx")
        workbook = load_workbook(path)
        self.assertEqual(workbook.sheetnames, ["Summary", "Platforms", "Top Videos", "Earnings", "Sync History"])
        self.assertEqual(workbook["Summary"]["A2"].value, "Total Creators")
        self.assertEqual(workbook["Summary"]["B3"].value, 4)
        self.assertEqual(workbook["Top Videos"]["B2"].value, "Skin fade tutorial")
        self.assertEqual(workbook["Sync History"].max_row, 3)

    def test_export_pdf_and_empty(self):
        from app.services.report_export import ReportFilters, build_report, export_pdf

        empty = export_pdf(build_report(ReportFilters(), self.store, today=TODAY), self.out / "empty.pdf")
        self.assertTrue(empty.read_bytes().startswith(b"%PDF"))
        seed(self.store)
        full = export_pdf(build_report(ReportFilters(), self.store, today=TODAY), self.out / "report.pdf")
        self.assertGreater(full.stat().st_size, 1000)

    def test_reports_page_builds_and_reflows(self):
        from app.pages.reports import ReportsPage

        page = ReportsPage(store=self.store)
        try:
            page.resize(1600, 1000)
            page.show()
            self.app.processEvents()
            self.assertEqual(page.summary_cards["videos"].value.text(), "0")
            self.assertFalse(page.summary_cards["videos"].trend.isVisible())
            seed(self.store)
            page.set_filters(preset="All Time")
            self.assertEqual(page.summary_cards["videos"].value.text(), "6")
            self.assertEqual(page.creator_combo.count(), 4)  # All Creators + 3
            for width in (900, 1100, 1600):
                page.resize(width, 1000)
                self.app.processEvents()
            page.clear_filters()
            self.assertEqual(page.filters.preset, "Last 30 Days")
            path = page.export_to("pdf", self.out / "page.pdf")
            self.assertTrue(path.is_file())
        finally:
            page.close()
            page.deleteLater()
            self.app.processEvents()


if __name__ == "__main__":
    unittest.main()
