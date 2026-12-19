"""SQLite storage of the v1.55.0 video status marks: which videos of a creator CMP has already seen.

Lives in the SAME database file as the creator / library stores (``<data_dir>/creators.db``, ``CMP_DATA_DIR`` aware).

* ``creator_checks``: one row per creator page (``creator_key`` = ``"<platform>:<handle key>"``) with the time it was
  first checked (the baseline visit) and the last time it was opened in the in-app browser.
* ``creator_seen``: every video id (``video_key`` = ``clipboard_import.video_key``, e.g. ``youtube:abc123DEF45``) that
  was seen on that creator's own page, with its URL, when it was first seen and whether it was NEW then
  (``is_new`` = 1 when it first showed up after the baseline visit, 0 = part of the baseline).

Downloaded / Uploaded never live here: they are read from the Video Manager library (``library_store`` videos).
"""

import sqlite3
from datetime import datetime
from pathlib import Path

from app.storage.creator_store import data_dir, normalize_username

_SCHEMA = """
CREATE TABLE IF NOT EXISTS creator_checks (
    creator_key   TEXT PRIMARY KEY,
    first_checked TEXT NOT NULL DEFAULT '',
    last_checked  TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS creator_seen (
    creator_key TEXT NOT NULL,
    video_key   TEXT NOT NULL,
    url         TEXT NOT NULL DEFAULT '',
    first_seen  TEXT NOT NULL DEFAULT '',
    is_new      INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (creator_key, video_key)
);
"""


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def creator_key(platform: str, username: str) -> str:
    """Stable key of one creator page: ``"youtube:besthaircuts"`` (platform key + case / @ insensitive handle)."""
    return f"{(platform or '').strip().lower()}:{normalize_username(username or '')}"


class MarksStore:
    def __init__(self, path: Path | None = None):
        self.path = Path(path) if path else data_dir() / "creators.db"
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as db:
            db.executescript(_SCHEMA)

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.path)
        connection.row_factory = sqlite3.Row
        return connection

    def check(self, key: str) -> dict | None:
        with self._connect() as db:
            row = db.execute("SELECT * FROM creator_checks WHERE creator_key = ?", (key,)).fetchone()
        return dict(row) if row else None

    def start_check(self, key: str, now: str = "") -> bool:
        """The creator page was opened: stamp ``last_checked``. True = first check ever (the BASELINE visit: every
        video seen during it is recorded as already known, never NEW)."""
        now = now or _now()
        with self._connect() as db:
            row = db.execute("SELECT creator_key FROM creator_checks WHERE creator_key = ?", (key,)).fetchone()
            if row is None:
                db.execute("INSERT INTO creator_checks (creator_key, first_checked, last_checked) VALUES (?, ?, ?)",
                           (key, now, now))
                return True
            db.execute("UPDATE creator_checks SET last_checked = ? WHERE creator_key = ?", (now, key))
            return False

    def known_keys(self, key: str) -> set[str]:
        with self._connect() as db:
            return {row[0] for row in db.execute("SELECT video_key FROM creator_seen WHERE creator_key = ?", (key,))}

    def record_seen(self, key: str, videos: dict[str, str], baseline: bool, now: str = "") -> list[str]:
        """Remember the videos seen on the creator's page (``{video_key: url}``). Videos not seen before are stored
        as NEW unless this is the baseline visit. Returns the video keys that were added as NEW."""
        if not videos:
            return []
        now = now or _now()
        known = self.known_keys(key)
        added: list[str] = []
        rows = []
        for video_key, url in videos.items():
            if not video_key or video_key in known:
                continue
            rows.append((key, video_key, url or "", now, 0 if baseline else 1))
            if not baseline:
                added.append(video_key)
        if rows:
            with self._connect() as db:
                db.executemany("INSERT OR IGNORE INTO creator_seen (creator_key, video_key, url, first_seen, is_new) "
                               "VALUES (?, ?, ?, ?, ?)", rows)
        return added

    def new_videos(self, key: str) -> list[dict]:
        """Videos first seen after the baseline (``is_new`` = 1), newest first: dicts with key / url / first_seen."""
        with self._connect() as db:
            rows = db.execute("SELECT video_key, url, first_seen FROM creator_seen WHERE creator_key = ? AND is_new = 1 "
                              "ORDER BY first_seen DESC, rowid ASC", (key,)).fetchall()
        return [{"key": row["video_key"], "url": row["url"], "first_seen": row["first_seen"]} for row in rows]

    def forget_creator(self, key: str) -> None:
        with self._connect() as db:
            db.execute("DELETE FROM creator_seen WHERE creator_key = ?", (key,))
            db.execute("DELETE FROM creator_checks WHERE creator_key = ?", (key,))


def marks_store() -> MarksStore:
    return MarksStore()
