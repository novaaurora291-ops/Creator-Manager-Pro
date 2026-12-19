"""v1.46.2 "Real data only": the built-in sample data is OFF unless CMP_DEMO_DATA=1.

Demo off (the owner's default): Creators, Video Manager, My Assets, the Asset filter / download folders, Creator
Details, Dashboard and the header show only database rows (zeros / empty states when it is empty). Demo on: the old
sample behaviour. Plus the one-time pre-v1.46.2 backup (copy only, once, missing items skipped).

Each test sets CMP_DEMO_DATA itself (other test modules default it to "1"). Temp CMP_DATA_DIR only - the real
creators.db is never touched; no network.
"""

import os as _cmp_os  # v1.56.1: cmp_* temp folders of this module are removed when the tests end
import sys as _cmp_sys
_cmp_sys.path.insert(0, _cmp_os.path.dirname(_cmp_os.path.abspath(__file__)))
import _temp_cleanup  # noqa: E402,F401
import os
import sys
import tempfile
import unittest
from datetime import date, datetime
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
if not os.environ.get("CMP_DATA_DIR"):
    os.environ["CMP_DATA_DIR"] = tempfile.mkdtemp(prefix="cmp_tests_v156_")
os.environ["CMP_OFFLINE_MEDIA"] = "1"
if sys.platform == "win32":
    os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(os.environ.get("WINDIR", r"C:\\Windows"), "Fonts"))

DEMO_OFF = {"CMP_DEMO_DATA": ""}
DEMO_ON = {"CMP_DEMO_DATA": "1"}


def _app():
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


class _FreshStores:
    """Point creator_store / library_store at an empty temp data folder for one test (restored afterwards)."""

    def __enter__(self):
        from app.storage import creator_store as cs
        from app.storage import library_store as ls

        self.cs, self.ls = cs, ls
        self.saved = (getattr(cs, "_store", None), ls._store)
        self.dir = tempfile.mkdtemp(prefix="cmp_v156_data_")
        self.env = mock.patch.dict(os.environ, {"CMP_DATA_DIR": self.dir})
        self.env.start()
        if hasattr(cs, "_store"):
            cs._store = None
        ls._store = None
        return self

    def __exit__(self, *exc):
        if hasattr(self.cs, "_store"):
            self.cs._store = self.saved[0]
        self.ls._store = self.saved[1]
        self.env.stop()
        return False


class DemoSwitchTests(unittest.TestCase):
    def test_off_by_default_on_only_with_env(self):
        from app.data.demo_mode import demo_data_enabled

        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("CMP_DEMO_DATA", None)
            self.assertFalse(demo_data_enabled())
        for value, expected in (("1", True), ("true", True), ("0", False), ("", False), ("no", False)):
            with mock.patch.dict(os.environ, {"CMP_DEMO_DATA": value}):
                self.assertEqual(demo_data_enabled(), expected, value)

    def test_accessors_empty_when_off(self):
        from app.data.asset_data import demo_asset_records
        from app.data.sample_data import demo_creator_records, demo_video_library, header_profile
        from app.data.video_data import creator_for, demo_video_creators, demo_video_records

        with mock.patch.dict(os.environ, DEMO_OFF):
            self.assertEqual(demo_creator_records(), [])
            self.assertEqual(demo_video_records(), [])
            self.assertEqual(demo_asset_records(), [])
            self.assertEqual(demo_video_creators(), {})
            self.assertEqual(demo_video_library(), {})
            self.assertNotIn("Admin", header_profile().values())
            self.assertNotEqual(header_profile()["name"], "Media Manager")
            self.assertEqual(creator_for("@braid.queen").source, "manual")   # no sample creator behind a handle

    def test_accessors_full_when_on(self):
        from app.data.asset_data import demo_asset_records
        from app.data.sample_data import demo_creator_records, header_profile
        from app.data.video_data import creator_for, demo_video_records

        with mock.patch.dict(os.environ, DEMO_ON):
            self.assertEqual(len(demo_creator_records()), 24)
            self.assertEqual(len(demo_video_records()), 32)
            self.assertEqual(len(demo_asset_records()), 12)
            self.assertEqual(header_profile()["role"], "Admin")
            self.assertEqual(creator_for("@braid.queen").source, "demo")


class AssetFolderTests(unittest.TestCase):
    def test_no_sample_assets_in_filter_or_download_folders_when_off(self):
        from app.services import asset_folders

        with _FreshStores(), mock.patch.dict(os.environ, DEMO_OFF):
            self.assertEqual(asset_folders.asset_links(), [])
            self.assertEqual(asset_folders.linked_asset_names("@braid.queen"), [])

    def test_sample_assets_back_when_on(self):
        from app.services import asset_folders

        with _FreshStores(), mock.patch.dict(os.environ, DEMO_ON):
            names = {link.name for link in asset_folders.asset_links()}
            self.assertIn("Braid Queen Official", names)
            self.assertIn("Braid Queen Official", asset_folders.linked_asset_names("@braid.queen"))


class PagesTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = _app()

    def test_creators_page_empty_when_off(self):
        from app.pages import creators as module

        with _FreshStores(), mock.patch.dict(os.environ, DEMO_OFF):
            page = module.CreatorsPage()
            self.assertEqual(page.creators, [])
            self.assertFalse(page.using_demo)
            self.assertEqual(page.video_library, {})
            page.refresh_all()
            self.assertEqual(page.empty_title.text(), "No creators yet")
            self.assertTrue(page.empty_clear.isHidden())
            page.deleteLater()

    def test_creators_page_sample_when_on(self):
        from app.pages import creators as module

        with _FreshStores(), mock.patch.dict(os.environ, DEMO_ON):
            page = module.CreatorsPage()
            self.assertEqual(len(page.creators), 24)
            self.assertTrue(page.using_demo)
            page.deleteLater()

    def test_creator_details_no_fake_videos_when_off(self):
        from app.data.sample_data import CREATOR_RECORDS
        from app.widgets.creator_details import CreatorDetailsPanel

        with mock.patch.dict(os.environ, DEMO_OFF):
            panel = CreatorDetailsPanel()
            panel.set_creator(CREATOR_RECORDS[0])
            self.assertEqual(panel.recent_videos, [])
            panel.deleteLater()

    def test_video_manager_no_sample_videos_when_off(self):
        from app.pages.videos import VideosPage

        with _FreshStores(), mock.patch.dict(os.environ, DEMO_OFF):
            page = VideosPage()
            self.assertEqual(page.videos, [])
            self.assertFalse(any("/reel/DEMO" in v.url for v in page.videos))
            self.assertEqual(page._dialog_creators(), [])
            page.refresh_all()
            self.assertTrue(page.grid.empty_label.text().startswith("No videos yet"))
            page.deleteLater()

    def test_video_manager_sample_videos_when_on(self):
        from app.pages.videos import VideosPage

        with _FreshStores(), mock.patch.dict(os.environ, DEMO_ON):
            page = VideosPage()
            self.assertEqual(len([v for v in page.videos if v.identifier < 100_000]), 32)
            page.deleteLater()

    def test_my_assets_no_sample_assets_when_off_and_deleted_list_untouched(self):
        from app.pages.assets import AssetsPage
        from app.storage.library_store import LibraryStore

        with _FreshStores() as fresh, mock.patch.dict(os.environ, DEMO_OFF):
            store = LibraryStore(Path(fresh.dir) / "creators.db")
            store.add_deleted_demo_assets([3, 5])
            page = AssetsPage(store=store)
            self.assertEqual(page.assets, [])
            self.assertTrue(page.empty_label.text().startswith("No assets yet"))
            self.assertNotIn("+8.4%", " ".join(spec["detail"] for spec in page._stat_specs()))
            self.assertEqual(store.deleted_demo_assets(), {3, 5})   # left alone (no DB writes / deletes)
            page.deleteLater()

    def test_my_assets_sample_assets_when_on(self):
        from app.pages.assets import AssetsPage
        from app.storage.library_store import LibraryStore

        with _FreshStores() as fresh, mock.patch.dict(os.environ, DEMO_ON):
            store = LibraryStore(Path(fresh.dir) / "creators.db")
            store.add_deleted_demo_assets([3])
            page = AssetsPage(store=store)
            ids = {a.identifier for a in page.assets if a.store_id is None}
            self.assertEqual(ids, set(range(1, 13)) - {3})
            page.deleteLater()


class DashboardTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = _app()

    def test_dashboard_zeros_and_empty_states_when_off(self):
        from PySide6.QtWidgets import QLabel

        from app.pages.dashboard import DashboardPage

        with _FreshStores(), mock.patch.dict(os.environ, DEMO_OFF):
            page = DashboardPage()
            self.assertFalse(page.data.demo)
            values = [card.findChildren(QLabel, "StatValue")[0].text() for card in page.stat_cards]
            self.assertEqual(values, ["0", "0", "0", "0", "0", "$0"])
            self.assertEqual(page.recent_creators.cards, [])
            self.assertEqual(page.top_creators.creators, [])
            self.assertEqual(page.recent_videos.videos, [])
            self.assertEqual(page.data.activities, [])
            self.assertEqual(page.platform_card.slices, [])
            self.assertTrue(all(down == 0 and up == 0 for _l, down, up in page.activity_chart_card.chart.items))
            self.assertTrue(all(count == "0" for _i, _t, count in page.data.tasks))
            self.assertTrue(page.demo_pill.isHidden())
            self.assertEqual(page.date_button.title_label.text(), "All Time")
            self.assertNotIn("Demo", page.date_button.detail_label.text())
            page.refresh_data()   # re-read works on an empty database too
            self.assertEqual(page.recent_creators.cards, [])
            page.deleteLater()

    def test_dashboard_sample_when_on(self):
        from PySide6.QtWidgets import QLabel

        from app.pages.dashboard import DashboardPage

        with mock.patch.dict(os.environ, DEMO_ON):
            page = DashboardPage()
            self.assertTrue(page.data.demo)
            values = [card.findChildren(QLabel, "StatValue")[0].text() for card in page.stat_cards]
            self.assertEqual(values[:2], ["12", "248"])
            self.assertEqual(len(page.recent_creators.cards), 5)
            self.assertEqual(len(page.recent_videos.videos), 5)
            self.assertFalse(page.demo_pill.isHidden())
            page.deleteLater()

    def test_dashboard_counts_real_rows(self):
        from app.data.sample_data import Creator
        from app.services.dashboard_data import build_dashboard_data
        from app.storage.library_store import AssetRecord, SyncRecord, VideoRecord

        now = datetime(2026, 12, 18, 12, 0, 0)
        creators = [Creator("@real.one", "Comedy", "2.5K", "0", 0, 0, 1, id=1),
                    Creator("@real.two", "Food", "120K", "0", 0, 0, 2, id=2)]
        videos = [
            VideoRecord(creator_username="@real.one", title="Clip A", download_status="Downloaded",
                        upload_status="Uploaded", downloaded_at="2026-12-17T10:00:00", uploaded_at="2026-12-18T09:00:00",
                        views=1200, id=1),
            VideoRecord(creator_username="@real.one", title="Clip B", download_status="Downloaded",
                        downloaded_at="2026-12-16T10:00:00", id=2),
            VideoRecord(creator_username="@real.one", title="Clip C", id=3),
        ]
        assets = [AssetRecord(name="Page", platform="Instagram", monthly_earnings=150, id=1),
                  AssetRecord(name="Chan", platform="YouTube", monthly_earnings=50, id=2)]
        sync = [SyncRecord("2026-12-18T11:00:00", "Excel", "3 videos imported", "Success")]
        data = build_dashboard_data(creators, [("@real.one", datetime(2026, 12, 15, 8, 0))], videos, assets, sync,
                                    today=date(2026, 12, 18), now=now)
        stats = {item["label"]: item["value"] for item in data.statistics}
        self.assertEqual(stats["Total Creators"], "2")
        self.assertEqual(stats["Total Videos"], "3")
        self.assertEqual(stats["Downloaded"], "2")
        self.assertEqual(stats["Uploaded"], "1")
        self.assertEqual(stats["Managed Assets"], "2")
        self.assertEqual(stats["Est. Monthly Earnings"], "$200")
        self.assertEqual(sorted(data.platforms), [("Instagram", 1), ("YouTube", 1)])
        self.assertEqual(sum(d for _l, d, _u in data.video_activity), 2)
        self.assertEqual(sum(u for _l, _d, u in data.video_activity), 1)
        tasks = {title: count for _i, title, count in data.tasks}
        self.assertEqual(tasks, {"Videos to Download": "1", "Videos to Upload": "1", "Scheduled Uploads": "0",
                                 "Creators Without Videos": "1", "Uploaded Today": "1"})
        self.assertEqual(data.activities[0][1], "Excel: 3 videos imported")
        self.assertEqual([c.username for c in data.top_creators], ["@real.two", "@real.one"])
        self.assertEqual([c.username for c in data.recent_creators], ["@real.two", "@real.one"])
        self.assertEqual([v["caption"] for v in data.recent_videos], ["Clip C", "Clip B", "Clip A"])


class HeaderTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = _app()

    def _texts(self, window):
        from PySide6.QtWidgets import QLabel

        return {label.text() for label in window.findChildren(QLabel)}

    def test_header_neutral_and_no_demo_storage_when_off(self):
        from app.main_window import MainWindow

        with _FreshStores(), mock.patch.dict(os.environ, DEMO_OFF):
            window = MainWindow()
            texts = self._texts(window)
            self.assertNotIn("Admin", texts)
            self.assertNotIn("Media Manager", texts)
            self.assertTrue(window.sidebar.storage.isHidden())
            window.close()
            window.deleteLater()

    def test_header_demo_profile_when_on(self):
        from app.main_window import MainWindow

        with _FreshStores(), mock.patch.dict(os.environ, DEMO_ON):
            window = MainWindow()
            self.assertIn("Admin", self._texts(window))
            self.assertFalse(window.sidebar.storage.isHidden())
            window.close()
            window.deleteLater()


class BackupTests(unittest.TestCase):
    def test_copies_once_and_never_changes_the_data(self):
        from app.services.data_backup import backup_pre_v1462, existing_backup

        data = Path(tempfile.mkdtemp(prefix="cmp_v156_backup_"))
        (data / "creators.db").write_bytes(b"db-bytes")
        (data / "creator_photos").mkdir()
        (data / "creator_photos" / "a.jpg").write_bytes(b"jpg")
        target = backup_pre_v1462(data, now=datetime(2026, 12, 18, 17, 30, 0))
        self.assertEqual(target, data / "backups" / "pre_v1462_20261218_173000")
        self.assertEqual((target / "creators.db").read_bytes(), b"db-bytes")
        self.assertEqual((target / "creator_photos" / "a.jpg").read_bytes(), b"jpg")
        self.assertFalse((target / "asset_photos").exists())          # missing -> skipped
        self.assertIn("asset_photos/", (target / "BACKUP_INFO.txt").read_text(encoding="utf-8"))
        self.assertEqual((data / "creators.db").read_bytes(), b"db-bytes")   # original untouched
        self.assertTrue((data / "creator_photos" / "a.jpg").is_file())
        self.assertEqual(existing_backup(data), target)
        self.assertIsNone(backup_pre_v1462(data))                     # once only
        self.assertEqual(len(list((data / "backups").iterdir())), 1)

    def test_empty_folder_gets_info_only(self):
        from app.services.data_backup import backup_pre_v1462

        data = Path(tempfile.mkdtemp(prefix="cmp_v156_backup_empty_"))
        target = backup_pre_v1462(data)
        self.assertEqual(sorted(p.name for p in target.iterdir()), ["BACKUP_INFO.txt"])

    def test_start_hook_never_raises_and_is_wired_in_main(self):
        from app.services import data_backup

        with mock.patch.object(data_backup, "backup_pre_v1462", side_effect=OSError("disk full")):
            self.assertIsNone(data_backup.run_pre_v1462_backup())
        text = (ROOT / "main.py").read_text(encoding="utf-8")
        self.assertIn("run_pre_v1462_backup()", text)
        self.assertLess(text.index("run_pre_v1462_backup()"), text.index("from app.main_window import MainWindow"))


if __name__ == "__main__":
    unittest.main()
