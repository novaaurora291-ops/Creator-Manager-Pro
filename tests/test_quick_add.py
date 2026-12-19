"""v1.17.0 Creators > Quick Add: clipboard links go through the shared import queue, invalid / duplicate links are
skipped with a short reason, skeleton cards show while rows are in flight and the live "Adding n/N" progress.

No network: fetches are fakes. Data goes to a CMP_DATA_DIR temp folder.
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
import threading
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
if not os.environ.get("CMP_DATA_DIR"):
    os.environ["CMP_DATA_DIR"] = tempfile.mkdtemp(prefix="cmp_tests_quick_")
if sys.platform == "win32":
    os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(os.environ.get("WINDIR", r"C:\\Windows"), "Fonts"))

try:
    from PySide6.QtWidgets import QApplication

    QT_ERROR = ""
except ImportError as error:  # pragma: no cover
    QT_ERROR = str(error)

requires_qt = unittest.skipIf(bool(QT_ERROR), f"Qt not available on this machine: {QT_ERROR}")


class ClipboardParsingTests(unittest.TestCase):
    def test_link_like_pieces_and_short_reasons(self):
        from app.services.import_links import analyze_links, clipboard_entries, short_reason

        text = ("Check these: https://www.instagram.com/new.one/, hello world\n"
                "https://www.instagram.com/p/ABC123/ google.com/x https://www.instagram.com/New.One")
        entries = clipboard_entries(text)
        self.assertEqual(entries, ["https://www.instagram.com/new.one/", "https://www.instagram.com/p/ABC123/",
                                   "google.com/x", "https://www.instagram.com/New.One"])
        report = analyze_links("\n".join(entries))
        reasons = [short_reason(entry) for entry in report.entries]
        self.assertEqual(reasons, ["", "Not a profile link", "Not a supported platform", "Repeated in the clipboard"])
        saved = analyze_links("https://www.tiktok.com/@a.b", lambda platform, name: True)
        self.assertEqual(short_reason(saved.entries[0]), "Already in Creators")
        from app.services.import_links import detect_link
        self.assertEqual(detect_link("https://www.instagram.com/KhyElijah/reels/").key,
                         detect_link("https://www.instagram.com/khyelijah/").key)


@requires_qt
class QuickAddPageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication(sys.argv[:1])

    def setUp(self):
        from app.services import import_queue as iq
        from app.services.platform_profiles import CreatorProfile, ProfileFetchError
        from app.storage.creator_store import creator_store
        from app.storage.import_queue_store import ImportQueueStore, ImportSettings

        self.store = creator_store()
        self.before_ids = {creator.id for creator in self.store.list_creators()}
        self.gate = threading.Event()
        self.fetches = []
        self.rate_limited = False
        self.tmp = tempfile.TemporaryDirectory(prefix="cmp_quick_queue_", ignore_cleanup_errors=True)

        def fetch(link):
            self.fetches.append(link.store_username)
            if "ratelim" in link.handle and self.rate_limited:
                raise ProfileFetchError("Instagram didn't load this profile (session may be limited).", "rate_limited")
            if link.handle.startswith("slow"):
                self.gate.wait(10)
            if "fail" in link.handle:
                raise ProfileFetchError("Profile not found", "not_found")
            return CreatorProfile(platform=link.platform, handle=link.store_username, display_name=link.store_username,
                                  followers=12_300, profile_url=link.url)

        services = iq.Services(fetch=fetch, analyze=None, backend_ready=lambda: False, web_mode=lambda: False,
                               find_existing=lambda platform, name: creator_store().find_duplicate(platform, name),
                               save=iq.save_creator_values, photos_dir=None, sleep=lambda s: None,
                               download=lambda url, ref: b"", backoff_scale=0)
        self.queue = iq.ImportQueue(ImportQueueStore(Path(self.tmp.name) / "queue.db"), services)
        self.queue.set_settings(ImportSettings(workers=3, gemini=False, download_photos=False))

        from app.pages.creators import CreatorsPage

        self.page = CreatorsPage()
        self.page.queue_factory = lambda: self.queue
        self.page.resize(1400, 900)
        self.page.show()
        self.app.processEvents()

    def tearDown(self):
        self.gate.set()
        self.wait(lambda: not self.queue.is_busy())
        self.queue.shutdown(2000)
        self.page.close()
        self.page.deleteLater()
        self.app.processEvents()
        for creator in self.store.list_creators():
            if creator.id not in self.before_ids:
                self.store.delete(creator.id)
        self.tmp.cleanup()

    def wait(self, condition, seconds=10):
        deadline = time.time() + seconds
        while not condition() and time.time() < deadline:
            self.app.processEvents()
            time.sleep(0.02)
        self.app.processEvents()
        return condition()

    def _saved(self, handle):
        return next((c for c in self.store.list_creators() if c.username.lstrip("@").lower() == handle), None)

    def test_button_sits_left_of_add_creator(self):
        layout = self.page.controls_layout
        quick = layout.getItemPosition(layout.indexOf(self.page.quick_add_button))
        add = layout.getItemPosition(layout.indexOf(self.page.add_button))
        self.assertEqual(quick[0], add[0])
        self.assertEqual(quick[1] + 1, add[1])
        self.assertIn("Quick Add", self.page.quick_add_button.text())

    def test_single_link_from_clipboard(self):
        QApplication.clipboard().setText("https://www.instagram.com/qa.single.one/")
        self.page.quick_add_button.click()
        self.assertEqual(len(self.page.pending_cards), 1)
        self.assertIs(self.page._gallery_items()[0], next(iter(self.page.pending_cards.values())))
        self.assertTrue(self.page.quick_progress_row.isVisibleTo(self.page))
        self.assertEqual(self.page.quick_status.text(), "Adding 1/1 from clipboard...")
        self.assertTrue(self.wait(lambda: not self.page.quick_running))
        self.assertIsNotNone(self._saved("qa.single.one"))
        self.assertEqual(self.page.pending_cards, {})
        self.assertEqual(self.page.cards[0].creator.username.lstrip("@"), "qa.single.one")  # real card at the start
        self.assertEqual(self.page.quick_status.text(), "Added 1 of 1 from clipboard")
        self.assertFalse(self.page.quick_notice.isVisibleTo(self.page))

    def test_bulk_links_duplicates_invalid_and_failed_fetch(self):
        from app.data.sample_data import Creator

        self.store.add(Creator(username="@qa.existing", niche="", followers="1K", views="0", videos=0, pending=0,
                               avatar=0, platform="Instagram", source="manual"))
        self.page.reload_creators()
        text = ("new ones: https://www.instagram.com/qa.bulk.one/ https://www.tiktok.com/@slow_qa "
                "instagram.com/qa.existing https://www.instagram.com/p/ABC/ google.com/x "
                "https://www.instagram.com/QA.Bulk.One hello www.youtube.com/@qafailchan")
        finished = []
        self.page.quickAddFinished.connect(finished.append)
        result = self.page.quick_add(text)
        self.assertEqual(result["queued"], 3)
        self.assertEqual(sorted(reason for _raw, reason in result["skipped"]),
                         ["Already in Creators", "Not a profile link", "Not a supported platform",
                          "Repeated in the clipboard"])
        self.assertTrue(self.page.quick_notice.isVisibleTo(self.page))
        self.assertIn("Skipped 4", self.page.quick_notice_text.text())
        self.assertEqual(len(self.page.pending_cards), 3)
        self.assertTrue(self.page.quick_status.text().startswith("Adding 1/3"))
        # two finish, the slow one stays in flight with its skeleton card first in the grid
        self.assertTrue(self.wait(lambda: len(self.page._batch["done"]) == 2))
        self.assertEqual(list(self.page.pending_cards), [self.page._batch["ids"][1]])
        slow_card = next(iter(self.page.pending_cards.values()))
        self.assertIs(self.page._gallery_items()[0], slow_card)
        self.assertEqual(slow_card.badge_label, "Fetching...")
        self.assertTrue(slow_card.spinner.spinning)
        self.assertEqual(self.page.quick_status.text(), "Adding 3/3 from clipboard...")
        self.assertIsNotNone(self._saved("qa.bulk.one"))
        # a second Quick Add while running joins the same batch (actual numbers)
        more = self.page.quick_add("https://www.facebook.com/qa.more.page")
        self.assertEqual(more["queued"], 1)
        self.assertEqual(len(self.page._batch["ids"]), 4)
        self.gate.set()
        self.assertTrue(self.wait(lambda: not self.page.quick_running))
        self.assertEqual(self.page.pending_cards, {})
        self.assertEqual(self.page.quick_status.text(), "Added 3 of 4 from clipboard · 1 failed")
        self.assertIn("Failed 1: @qafailchan (Profile not found)", self.page.quick_notice_text.text())
        self.assertEqual(self.fetches.count("qa.bulk.one"), 1)
        self.assertEqual(len(finished), 1)
        firsts = {card.creator.username.lstrip("@") for card in self.page.cards[:3]}
        self.assertEqual(firsts, {"qa.bulk.one", "slow_qa", "qa.more.page"})
        self.assertIsNone(self._saved("qafailchan"))
        # nothing duplicated
        self.assertEqual(sum(c.username.lstrip("@") == "qa.bulk.one" for c in self.store.list_creators()), 1)

    # ---------------------------------------------------------------- v1.17.1 dedup before rows
    def test_profile_and_reels_tab_are_one_creator(self):
        result = self.page.quick_add("https://www.instagram.com/slow.reel/ https://www.instagram.com/Slow.Reel/reels/")
        self.assertEqual(result["queued"], 1)
        self.assertEqual(result["skipped"], [("@slow.reel", "Repeated in the clipboard")])
        self.assertEqual(len(self.queue.rows), 1)
        self.assertEqual(len(self.page.pending_cards), 1)

    def test_rapid_repeat_clicks_create_no_new_rows(self):
        QApplication.clipboard().setText("https://www.instagram.com/slow.repeat/")
        for _ in range(4):
            self.page.quick_add_button.click()
            self.app.processEvents()
        reel = self.page.quick_add("https://www.instagram.com/slow.repeat/reels/")
        self.assertEqual(reel["queued"], 0)
        self.assertTrue(reel["skipped"][0][1].startswith("Already in the import queue ("))
        self.assertEqual(len(self.queue.rows), 1)  # one row, no Duplicate rows
        self.assertEqual(len(self.page.pending_cards), 1)
        self.assertEqual(self.page.quick_status.text(), "Adding 1/1 from clipboard...")
        self.assertIn("Skipped 4", self.page.quick_notice_text.text())
        self.gate.set()
        self.assertTrue(self.wait(lambda: not self.page.quick_running))
        self.assertEqual(self.fetches.count("slow.repeat"), 1)
        self.assertEqual(sum(c.username.lstrip("@") == "slow.repeat" for c in self.store.list_creators()), 1)

    def test_second_quick_add_after_finished_queue_starts(self):
        self.gate.set()
        self.page.quick_add("https://www.instagram.com/qa.first.done/")
        self.assertTrue(self.wait(lambda: not self.page.quick_running))
        result = self.page.quick_add("https://www.instagram.com/qa.second.run/")
        self.assertEqual(result["queued"], 1)  # the finished queue was cleared, row ids restart
        self.assertTrue(self.wait(lambda: not self.page.quick_running))
        self.assertIsNotNone(self._saved("qa.second.run"))
        self.assertEqual(self.page.quick_status.text(), "Added 1 of 1 from clipboard")

    def test_saved_creator_skipped_before_fetch(self):
        from app.data.sample_data import Creator

        self.store.add(Creator(username="@qa.saved.reel", niche="", followers="1K", views="0", videos=0, pending=0,
                               avatar=0, platform="Instagram", source="manual"))
        self.page.reload_creators()
        result = self.page.quick_add("https://www.instagram.com/qa.saved.reel/reels/")
        self.assertEqual(result, {"queued": 0, "skipped": [("@qa.saved.reel", "Already in Creators")]})
        self.assertEqual(self.queue.rows, [])
        self.assertEqual(self.page.pending_cards, {})
        self.assertEqual(self.fetches, [])
        self.assertIn("Already in Creators", self.page.quick_notice_text.text())

    def test_rate_limit_shows_real_error_and_retries_same_row_after_cooldown(self):
        self.queue.cooldown = 1.2
        self.rate_limited = True
        self.page.quick_add("https://www.instagram.com/qa.ratelim/")
        self.assertTrue(self.wait(lambda: not self.page.quick_running))
        [row] = self.queue.rows
        self.assertEqual(row.status, "failed")
        self.assertIn("session may be limited", self.page.quick_notice_text.text())
        self.assertTrue(self.page.quick_retry_button.isVisibleTo(self.page))
        self.assertFalse(self.page.quick_retry_button.isEnabled())
        self.assertIn("Retry in", self.page.quick_retry_button.text())
        # pasting it again: the old row's real error, no new row / skeleton / fetch
        fetched = len(self.fetches)
        again = self.page.quick_add("https://www.instagram.com/qa.ratelim/reels/")
        self.assertEqual(again["queued"], 0)
        self.assertTrue(again["skipped"][0][1].startswith("Failed earlier: Instagram didn't load this profile"))
        self.assertIn("Retry Failed in", again["skipped"][0][1])
        self.assertEqual(len(self.queue.rows), 1)
        self.assertEqual(self.page.pending_cards, {})
        self.assertEqual(self.page.quick_retry_failed(), 0)  # still cooling down
        self.assertGreater(self.queue.last_retry_wait, 0)
        self.assertEqual(len(self.fetches), fetched)
        self.assertTrue(self.wait(lambda: self.page.quick_retry_button.isEnabled(), 5))
        self.rate_limited = False
        self.assertEqual(self.page.quick_retry_failed(), 1)
        self.assertEqual([r.id for r in self.queue.rows], [row.id])  # the same row
        self.assertEqual(len(self.page.pending_cards), 1)
        self.assertTrue(self.wait(lambda: not self.page.quick_running))
        self.assertEqual(self.queue.rows[0].status, "added")
        self.assertIsNotNone(self._saved("qa.ratelim"))
        self.assertFalse(self.page.quick_retry_button.isVisibleTo(self.page))
        self.assertEqual(self.page.quick_status.text(), "Added 1 of 1 from clipboard")

    def test_queue_add_links_dedups_and_restore_drops_stale_duplicates(self):
        from app.services.import_links import analyze_links
        from app.storage import import_queue_store as qs
        from app.storage.import_queue_store import ImportRow

        self.queue.add_links(analyze_links("https://www.tiktok.com/@slow_q"))
        self.queue.add_links(analyze_links("https://www.tiktok.com/@SLOW_Q"))
        self.assertEqual(len(self.queue.rows), 1)
        self.assertEqual(self.queue.last_skipped[0].kind, "queue")
        stale = ImportRow(id=99, position=99, raw="x", url="https://www.tiktok.com/@slow_q", platform="tiktok",
                          handle="slow_q", status=qs.DUPLICATE, error="Repeated in the list")
        self.queue.store.save_rows([stale])
        self.queue.restore()
        self.assertEqual([r.id for r in self.queue.rows], [self.queue.rows[0].id])
        self.assertNotIn(99, [r.id for r in self.queue.store.load()])

    def test_empty_clipboard_and_no_links(self):
        self.assertEqual(self.page.quick_add("")["queued"], 0)
        self.assertIn("Clipboard is empty", self.page.quick_notice_text.text())
        self.assertEqual(self.page.quick_add("just some words")["queued"], 0)
        self.assertIn("No creator links", self.page.quick_notice_text.text())
        self.assertEqual(self.page.pending_cards, {})
        self.assertFalse(self.page.quick_progress_row.isVisibleTo(self.page))

    def test_skeleton_cards_follow_view_mode(self):
        self.page.quick_add("https://www.tiktok.com/@slow_view")
        card = next(iter(self.page.pending_cards.values()))
        self.assertEqual(card.height(), 250)
        self.page.set_view_mode("list")
        card = next(iter(self.page.pending_cards.values()))
        self.assertTrue(card.list_mode)
        self.assertEqual(card.height(), 102)
        self.assertIs(self.page._gallery_items()[0], card)
        self.page.set_view_mode("grid")


if __name__ == "__main__":
    unittest.main()
