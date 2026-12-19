"""Tests for the My Assets YouTube channel sync (v1.12.0): public RSS parsing (missing views -> None), dated
snapshots with source + capture time, Last Sync, Stale on failure (old data kept), 24h gain only with two dated
counts, channel ID resolve, persistence across a store / page re-open, and the Recent Performance panel.

Network is never used: every fetch is a fake. Each test has its own temp LibraryStore; QMessageBox is not shown.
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
    os.environ["CMP_DATA_DIR"] = tempfile.mkdtemp(prefix="cmp_tests_ytsync_")

try:
    from PySide6.QtWidgets import QApplication

    QT_ERROR = ""
except ImportError as error:  # pragma: no cover
    QT_ERROR = str(error)

requires_qt = unittest.skipIf(bool(QT_ERROR), f"Qt not available on this machine: {QT_ERROR}")

CHANNEL = "UCTlqYXP37sSJL5wE0MEbEYw"


def _entry(video_id, title, published, views=None, likes=None):
    stats = f'<media:statistics views="{views}"/>' if views is not None else ""
    rating = f'<media:starRating count="{likes}" average="5.00" min="1" max="5"/>' if likes is not None else ""
    return f"""<entry><id>yt:video:{video_id}</id><yt:videoId>{video_id}</yt:videoId>
<yt:channelId>{CHANNEL}</yt:channelId><title>{title}</title>
<link rel="alternate" href="https://www.youtube.com/shorts/{video_id}"/>
<published>{published}</published><updated>{published}</updated>
<media:group><media:title>{title}</media:title><media:community>{rating}{stats}</media:community></media:group>
</entry>"""


def feed(*entries):
    return ('<?xml version="1.0" encoding="UTF-8"?><feed xmlns:yt="http://www.youtube.com/xml/schemas/2015" '
            'xmlns:media="http://search.yahoo.com/mrss/" xmlns="http://www.w3.org/2005/Atom">'
            f"<title>Think With Yash</title>{''.join(entries)}</feed>")


FEED_1 = feed(_entry("aaa11111111", "First &amp; best", "2026-12-07T13:49:00+00:00", 1000, 50),
              _entry("bbb22222222", "No views here", "2026-12-06T10:00:00+00:00"),
              _entry("ccc33333333", "Third", "2026-12-05T10:00:00+00:00", 300))
FEED_2 = feed(_entry("aaa11111111", "First &amp; best", "2026-12-07T13:49:00+00:00", 1600, 60),
              _entry("bbb22222222", "No views here", "2026-12-06T10:00:00+00:00"),
              _entry("ccc33333333", "Third", "2026-12-05T10:00:00+00:00", 310))


class Clock:
    def __init__(self, *stamps):
        self.stamps = list(stamps)

    def __call__(self):
        return self.stamps.pop(0)


def fetch_ok(text):
    def fetch(url):
        assert url == f"https://www.youtube.com/feeds/videos.xml?channel_id={CHANNEL}", url
        return text
    return fetch


def fetch_fail(url):
    from app.services.youtube_sync import YouTubeSyncError

    raise YouTubeSyncError("Network error: timed out")


class YouTubeSyncServiceTests(unittest.TestCase):
    def setUp(self):
        from app.storage.library_store import AssetRecord, LibraryStore

        self.tmp = Path(tempfile.mkdtemp(prefix="cmp_ytsync_"))
        self.store = LibraryStore(self.tmp / "creators.db")
        self.asset = self.store.add_asset(AssetRecord(name="Think With Yash", platform="YouTube",
                                                      handle="@Think_With_Yash", youtube_channel_id=CHANNEL))

    def test_parse_feed_missing_views_is_none(self):
        from app.services.youtube_sync import parse_feed

        title, videos = parse_feed(FEED_1)
        self.assertEqual(title, "Think With Yash")
        self.assertEqual([v.video_id for v in videos], ["aaa11111111", "bbb22222222", "ccc33333333"])
        self.assertEqual(videos[0].title, "First & best")
        self.assertEqual(videos[0].views, 1000)
        self.assertEqual(videos[0].likes, 50)
        self.assertIsNone(videos[1].views)
        self.assertEqual(videos[0].url, "https://www.youtube.com/shorts/aaa11111111")

    def test_bad_feed_raises(self):
        from app.services.youtube_sync import YouTubeSyncError, parse_feed

        with self.assertRaises(YouTubeSyncError):
            parse_feed("<html>consent</html>")
        with self.assertRaises(YouTubeSyncError):
            parse_feed("not xml at all <")

    def test_sync_saves_snapshots_with_source_and_time(self):
        from app.services.youtube_sync import SOURCE_NAME, recent_performance, sync_asset

        result = sync_asset(self.store, self.asset.id, fetch_ok(FEED_1), Clock("2026-12-08T20:00:00+00:00"))
        self.assertTrue(result.ok)
        self.assertEqual(result.videos, 3)
        record = self.store.get_asset(self.asset.id)
        self.assertEqual(record.sync_status, "OK")
        self.assertEqual(record.last_sync_at, "2026-12-08T20:00:00+00:00")
        snaps = self.store.video_snapshots(self.asset.id)
        self.assertEqual(len(snaps), 3)
        first = snaps["aaa11111111"][0]
        self.assertEqual(first["source"], SOURCE_NAME)
        self.assertEqual(first["source_url"], f"https://www.youtube.com/feeds/videos.xml?channel_id={CHANNEL}")
        self.assertEqual(first["captured_at"], "2026-12-08T20:00:00+00:00")
        self.assertIsNone(snaps["bbb22222222"][0]["views"])
        rows = recent_performance(self.store, self.asset.id)
        self.assertEqual([r.video_id for r in rows], ["aaa11111111", "bbb22222222", "ccc33333333"])
        self.assertTrue(all(r.gain_24h is None for r in rows))  # one dated count only
        self.assertEqual(self.store.list_sync()[0].status, "Success")

    def test_failure_keeps_last_data_and_marks_stale(self):
        from app.services.youtube_sync import recent_performance, sync_asset

        sync_asset(self.store, self.asset.id, fetch_ok(FEED_1), Clock("2026-12-08T20:00:00+00:00"))
        result = sync_asset(self.store, self.asset.id, fetch_fail, Clock("2026-12-08T21:00:00+00:00"))
        self.assertFalse(result.ok)
        record = self.store.get_asset(self.asset.id)
        self.assertEqual(record.sync_status, "Stale")
        self.assertIn("timed out", record.sync_error)
        self.assertEqual(record.last_sync_at, "2026-12-08T20:00:00+00:00")  # last good sync kept
        self.assertEqual(record.sync_attempt_at, "2026-12-08T21:00:00+00:00")
        self.assertEqual(len(recent_performance(self.store, self.asset.id)), 3)
        self.assertEqual(self.store.list_sync()[0].status, "Failed")
        # next good sync clears Stale
        sync_asset(self.store, self.asset.id, fetch_ok(FEED_1), Clock("2026-12-08T22:00:00+00:00"))
        self.assertEqual(self.store.get_asset(self.asset.id).sync_status, "OK")

    def test_24h_gain_only_with_two_dated_counts(self):
        from app.services.youtube_sync import recent_performance, sync_asset

        sync_asset(self.store, self.asset.id, fetch_ok(FEED_1), Clock("2026-12-08T20:00:00+00:00"))
        sync_asset(self.store, self.asset.id, fetch_ok(FEED_2), Clock("2026-12-09T08:00:00+00:00"))  # 12h later
        rows = {r.video_id: r for r in recent_performance(self.store, self.asset.id)}
        self.assertIsNone(rows["aaa11111111"].gain_24h)
        self.assertEqual(rows["aaa11111111"].views, 1600)
        sync_asset(self.store, self.asset.id, fetch_ok(FEED_2), Clock("2026-12-09T20:30:00+00:00"))  # 24.5h
        rows = {r.video_id: r for r in recent_performance(self.store, self.asset.id)}
        self.assertEqual(rows["aaa11111111"].gain_24h, 600)
        self.assertEqual(rows["aaa11111111"].gain_since, "2026-12-08T20:00:00+00:00")
        self.assertEqual(rows["ccc33333333"].gain_24h, 10)
        self.assertIsNone(rows["bbb22222222"].gain_24h)   # no views in either count

    def test_gain_ignores_counts_older_than_48h(self):
        from app.services.youtube_sync import gain_24h

        snaps = [{"views": 10, "captured_at": "2026-12-01T00:00:00+00:00"},
                 {"views": 90, "captured_at": "2026-12-05T00:00:00+00:00"}]
        self.assertEqual(gain_24h(snaps), (None, ""))

    def test_restart_reads_same_data(self):
        from app.services.youtube_sync import recent_performance, sync_asset
        from app.storage.library_store import LibraryStore

        sync_asset(self.store, self.asset.id, fetch_ok(FEED_1), Clock("2026-12-08T20:00:00+00:00"))
        reopened = LibraryStore(self.tmp / "creators.db")
        self.assertEqual(reopened.get_asset(self.asset.id).youtube_channel_id, CHANNEL)
        self.assertEqual(reopened.get_asset(self.asset.id).last_sync_at, "2026-12-08T20:00:00+00:00")
        self.assertEqual(len(recent_performance(reopened, self.asset.id)), 3)

    def test_missing_channel_id_resolves_handle(self):
        from app.services.youtube_sync import resolve_channel_id, sync_asset
        from app.storage.library_store import AssetRecord

        page = f'<link rel="canonical" href="https://www.youtube.com/channel/{CHANNEL}">'

        def fetch(url):
            if url == "https://www.youtube.com/@Think_With_Yash":
                return page
            return fetch_ok(FEED_1)(url)

        self.assertEqual(resolve_channel_id(f"https://www.youtube.com/channel/{CHANNEL}"), CHANNEL)
        self.assertEqual(resolve_channel_id("@Think_With_Yash", fetch), CHANNEL)
        other = self.store.add_asset(AssetRecord(name="Yash", platform="YouTube", handle="@Think_With_Yash",
                                                 youtube_channel_id="@Think_With_Yash"))
        self.assertTrue(sync_asset(self.store, other.id, fetch).ok)
        self.assertEqual(self.store.get_asset(other.id).youtube_channel_id, CHANNEL)

    def test_no_channel_marks_stale(self):
        from app.services.youtube_sync import sync_asset
        from app.storage.library_store import AssetRecord

        bare = self.store.add_asset(AssetRecord(name="Nothing", platform="YouTube"))
        result = sync_asset(self.store, bare.id, fetch_ok(FEED_1))
        self.assertFalse(result.ok)
        self.assertEqual(self.store.get_asset(bare.id).sync_status, "Stale")

    def test_metrics_only_when_saved_and_delete_cleans_up(self):
        self.assertEqual(self.store.asset_metrics(self.asset.id), {})
        self.store.set_asset_metric(self.asset.id, "subscribers", 1290000, "vidIQ", "https://vidiq.com/",
                                    "2026-12-08T20:00:00+00:00")
        self.assertEqual(self.store.asset_metrics(self.asset.id)["subscribers"]["value"], 1290000)
        self.store.delete_asset(self.asset.id)
        self.assertEqual(self.store.asset_metrics(self.asset.id), {})
        self.assertEqual(self.store.video_snapshots(self.asset.id), {})

    def test_old_database_gets_new_columns(self):
        import sqlite3

        from app.storage.library_store import LibraryStore

        path = self.tmp / "old.db"
        with sqlite3.connect(path) as db:
            db.execute("CREATE TABLE assets (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL DEFAULT '', "
                       "platform TEXT NOT NULL DEFAULT '', followers INTEGER NOT NULL DEFAULT 0, "
                       "monetization_status TEXT NOT NULL DEFAULT 'Not Monetized', monthly_earnings REAL NOT NULL "
                       "DEFAULT 0, incomplete INTEGER NOT NULL DEFAULT 0, url TEXT NOT NULL DEFAULT '', "
                       "created_at TEXT NOT NULL)")
            db.execute("INSERT INTO assets (name, created_at) VALUES ('Old', '2026-01-01T00:00:00')")
        store = LibraryStore(path)
        self.assertEqual(store.list_assets()[0].youtube_channel_id, "")
        self.assertEqual(store.list_assets()[0].sync_status, "")


@requires_qt
class YouTubePanelTests(unittest.TestCase):
    def setUp(self):
        from app.storage.library_store import AssetRecord, LibraryStore

        self.app = QApplication.instance() or QApplication(sys.argv[:1])
        self.tmp = Path(tempfile.mkdtemp(prefix="cmp_ytpanel_"))
        self.store = LibraryStore(self.tmp / "creators.db")
        self.asset = self.store.add_asset(AssetRecord(name="Think With Yash", platform="YouTube",
                                                      handle="@Think_With_Yash", youtube_channel_id=CHANNEL,
                                                      page_type="Channel", status="Active"))
        self.pages = []

    def tearDown(self):
        for page in self.pages:
            page.close()
            page.deleteLater()
        self.app.processEvents()

    def _page(self, fetch=None):
        from app.pages.assets import AssetsPage
        from app.services.asset_import import STORE_ID_OFFSET

        page = AssetsPage(store=self.store)
        page.sync_in_background = False
        page.youtube_fetch = fetch
        page.resize(1440, 900)
        page.show()
        page.select_asset(STORE_ID_OFFSET + self.asset.id)
        self.app.processEvents()
        self.pages.append(page)
        return page

    @staticmethod
    def _texts(box):
        from PySide6.QtWidgets import QLabel

        return [label.text() for label in box.findChildren(QLabel) if label.isVisibleTo(box)]

    def test_sync_now_fills_recent_performance(self):
        # v1.42.0: the compact performance card replaced the synced-video list (rows -> metrics + Details window)
        page = self._page(fetch_ok(FEED_1))
        card = page.details.performance
        self.assertTrue(card.isVisibleTo(page.details))
        self.assertTrue(card.empty.isVisibleTo(card))                     # nothing synced yet
        self.assertIn("Never synced", card.last_sync.text())
        page.details.sync_button.click()
        self.app.processEvents()
        card = page.details.performance
        self.assertTrue(card.last_sync.text().startswith("Last sync:"))
        self.assertIn("YouTube RSS", card.last_sync.text())
        self.assertTrue(card.body.isVisibleTo(card))
        self.assertEqual(len(card.state["perf_videos"]), 3)
        views = {v.video_id: v.views for v in card.state["perf_videos"]}
        self.assertEqual(views["aaa11111111"], 1000)
        self.assertIsNone(views["bbb22222222"])                           # missing views stay None
        self.assertFalse(card.stale.isVisibleTo(card))
        self.assertFalse(card.channel_metrics.isVisibleTo(card))         # no subscribers / channel views from RSS

    def test_failed_sync_shows_stale_with_old_data_and_survives_reopen(self):
        page = self._page(fetch_ok(FEED_1))
        page.details.sync_button.click()
        page.youtube_fetch = fetch_fail
        page.details.sync_button.click()
        self.app.processEvents()
        card = page.details.performance
        self.assertTrue(card.stale.isVisibleTo(card))
        self.assertIn("timed out", card.error.text())
        self.assertEqual(len(card.state["perf_videos"]), 3)
        reopened = self._page()
        card = reopened.details.performance
        self.assertTrue(card.stale.isVisibleTo(card))
        self.assertEqual(len(card.state["perf_videos"]), 3)
        self.assertTrue(card.last_sync.text().startswith("Last sync:"))

    def test_metrics_shown_only_when_source_saved_them(self):
        self.store.set_asset_metric(self.asset.id, "subscribers", 1290000, "vidIQ", "https://vidiq.com/")
        page = self._page(fetch_ok(FEED_1))
        page.details.sync_button.click()
        self.app.processEvents()
        card = page.details.performance
        self.assertTrue(card.channel_metrics.isVisibleTo(card))
        self.assertIn("1,290,000", card.channel_metrics.text())

    def test_demo_assets_show_empty_state(self):
        from app.pages.assets import AssetsPage

        page = AssetsPage(store=self.store)
        self.pages.append(page)
        demo = next(a for a in page.assets if a.store_id is None)
        page.select_asset(demo.identifier)
        card = page.details.performance
        self.assertTrue(card.empty.isVisibleTo(card))
        self.assertFalse(card.body.isVisibleTo(card))
        self.assertFalse(page.details.sync_button.isVisibleTo(page.details))

    def test_form_saves_channel_id(self):
        from app.pages.assets import AssetForm

        form = AssetForm()
        form.youtube_channel.setText(f"https://www.youtube.com/channel/{CHANNEL}")
        self.assertEqual(form.values()["youtube_channel_id"], CHANNEL)
        form.youtube_channel.setText("@Think_With_Yash")
        self.assertEqual(form.values()["youtube_channel_id"], "@Think_With_Yash")


if __name__ == "__main__":
    unittest.main()
