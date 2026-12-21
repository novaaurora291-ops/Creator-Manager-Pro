"""v1.61.2: Instagram NEW is decided by the post's own publish time (from its shortcode), not page order."""
import os as _cmp_os
import sys as _cmp_sys
_cmp_sys.path.insert(0, _cmp_os.path.dirname(_cmp_os.path.abspath(__file__)))
import _temp_cleanup  # noqa: E402,F401
import sqlite3
import tempfile
import unittest
from datetime import datetime
from pathlib import Path


from app.storage.marks_store import MarksStore, posted_at

_A = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_"


def code_for(moment: datetime) -> str:
    number = (int(moment.timestamp() * 1000) - 1314220021721) << 23
    chars = ""
    while number:
        chars = _A[number % 64] + chars
        number //= 64
    return chars


class NewByDateTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.store = MarksStore(Path(self.tmp.name) / "creators.db")
        self.key = "instagram:someone"
        self.store.start_check(self.key, "2026-12-01T10:00:00")

    def tearDown(self):
        self.tmp.cleanup()

    def test_real_shortcode_date(self):
        # checked live on 2026-12-21: DhLhi5PSJII was posted on 2026-12-20, CgSD5lGLHXY in July 2022
        self.assertEqual(posted_at("instagram:DhLhi5PSJII").date().isoformat()[:7], "2026-12")
        self.assertEqual(posted_at("instagram:CgSD5lGLHXY").year, 2022)
        self.assertIsNone(posted_at("youtube:abcdefghijk"))

    def test_old_posts_never_new_even_above_known(self):
        old = "instagram:" + code_for(datetime(2026, 11, 1))
        newer = "instagram:" + code_for(datetime(2026, 12, 5))
        known = "instagram:" + code_for(datetime(2026, 10, 1))
        self.store.record_seen(self.key, {known: "u"}, baseline=False)
        added = self.store.record_seen(self.key, {old: "a", newer: "b", known: "u"}, baseline=False)
        self.assertEqual(added, [newer])

    def test_heal_clears_wrong_old_tags(self):
        old = "instagram:" + code_for(datetime(2026, 11, 1))
        newer = "instagram:" + code_for(datetime(2026, 12, 5))
        with sqlite3.connect(self.store.path) as db:
            db.executemany("INSERT INTO creator_seen (creator_key, video_key, url, first_seen, is_new) VALUES (?,?,?,?,1)",
                           [(self.key, old, "a", "2026-12-02"), (self.key, newer, "b", "2026-12-06")])
        self.assertEqual([v["key"] for v in self.store.new_videos(self.key)], [newer])


if __name__ == "__main__":
    unittest.main()
