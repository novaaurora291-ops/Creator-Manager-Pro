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


_IG_ALPHABET = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_"
_IG_EPOCH_MS = 1314220021721


def posted_at(video_key: str) -> datetime | None:
    """v1.61.2: when an Instagram post was published, read from its shortcode (the shortcode is the media id in
    base 64 and the media id carries its time: ``(id >> 23) + 1314220021721`` ms). Checked live on 2026-12-21 against
    Instagram's own list. None for other platforms or an unreadable key."""
    platform, _, code = (video_key or "").partition(":")
    if platform != "instagram" or len(code) < 10:
        return None
    number = 0
    for char in code[:11]:
        index = _IG_ALPHABET.find(char)
        if index < 0:
            return None
        number = number * 64 + index
    try:
        moment = datetime.fromtimestamp(((number >> 23) + _IG_EPOCH_MS) / 1000)
    except (OverflowError, OSError, ValueError):
        return None
    return moment if 2010 <= moment.year <= datetime.now().year + 1 else None


def _parse(text: str) -> datetime | None:
    try:
        return datetime.fromisoformat(text) if text else None
    except ValueError:
        return None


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
        # v1.60.4 (owner: videos he had already seen were tagged NEW): a creator's new post appears at the TOP of
        # its grid, above the videos CMP already knows. ``videos`` is in page order (top first), so only unknown
        # videos ABOVE a known one are new (the LAST known one counts, so pinned posts at the top do not hide new
        # posts under them); unknown videos below every known one are older posts the page loaded later while
        # scrolling (lazy loading) and are stored as already seen.
        # v1.61.2 (owner: a creator page he had opened many times showed 187 NEW): an Instagram post carries its own
        # publish time, so it is NEW only when it was posted AFTER CMP first checked this creator; page order is the
        # fallback for other platforms.
        order = [video_key for video_key in videos if video_key]
        known_at = [i for i, video_key in enumerate(order) if video_key in known]
        first_known = known_at[-1] if known_at else None
        first_check = _parse((self.check(key) or {}).get("first_checked", ""))
        for index, video_key in enumerate(order):
            if video_key in known:
                continue
            posted = posted_at(video_key)
            if posted is not None and first_check is not None:
                is_new = not baseline and posted > first_check
            else:
                is_new = not baseline and first_known is not None and index < first_known
            rows.append((key, video_key, videos.get(video_key) or "", now, 1 if is_new else 0))
            if is_new:
                added.append(video_key)
        if rows:
            with self._connect() as db:
                db.executemany("INSERT OR IGNORE INTO creator_seen (creator_key, video_key, url, first_seen, is_new) "
                               "VALUES (?, ?, ?, ?, ?)", rows)
        return added

    def heal_new(self, key: str) -> int:
        """v1.61.2: Instagram videos wrongly tagged NEW by older versions (posted BEFORE the creator's first check)
        become already seen. Returns how many were fixed."""
        first_check = _parse((self.check(key) or {}).get("first_checked", ""))
        if first_check is None:
            return 0
        with self._connect() as db:
            rows = db.execute("SELECT video_key FROM creator_seen WHERE creator_key = ? AND is_new = 1", (key,)).fetchall()
            wrong = [row[0] for row in rows if (posted_at(row[0]) or first_check) < first_check]
            if wrong:
                db.executemany("UPDATE creator_seen SET is_new = 0 WHERE creator_key = ? AND video_key = ?",
                               [(key, video_key) for video_key in wrong])
        return len(wrong)

    def new_videos(self, key: str) -> list[dict]:
        """Videos first seen after the baseline (``is_new`` = 1), newest first: dicts with key / url / first_seen."""
        self.heal_new(key)
        with self._connect() as db:
            rows = db.execute("SELECT video_key, url, first_seen FROM creator_seen WHERE creator_key = ? AND is_new = 1 "
                              "ORDER BY first_seen DESC, rowid ASC", (key,)).fetchall()
        return [{"key": row["video_key"], "url": row["url"], "first_seen": row["first_seen"]} for row in rows]

    def clear_new(self, key: str, video_keys=None) -> int:
        """v1.60.4 "Not new": the creator's NEW videos (or only ``video_keys``) become already seen."""
        with self._connect() as db:
            if video_keys:
                marks = ",".join("?" for _ in video_keys)
                cursor = db.execute(f"UPDATE creator_seen SET is_new = 0 WHERE creator_key = ? AND video_key IN ({marks})",
                                    (key, *video_keys))
            else:
                cursor = db.execute("UPDATE creator_seen SET is_new = 0 WHERE creator_key = ? AND is_new = 1", (key,))
            return cursor.rowcount

    def forget_creator(self, key: str) -> None:
        with self._connect() as db:
            db.execute("DELETE FROM creator_seen WHERE creator_key = ?", (key,))
            db.execute("DELETE FROM creator_checks WHERE creator_key = ?", (key,))


def marks_store() -> MarksStore:
    return MarksStore()
