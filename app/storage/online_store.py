"""v1.47.0 Stored scrape results of the Video Manager "Online mix" (SQLite, Qt-free, thread-safe per call).

File: ``<data dir>/online_scrape.db`` (CMP_DATA_DIR-aware; its own file, creators.db / the library DB are not touched).

- ``scrape_runs``: one row per scrape (creator target, platform, profile URL, Type, mode quick | full, filter JSON,
  status running | done | stopped | failed, found / checked / matched, complete = the whole profile was listed, error,
  started / finished time).
- ``online_items``: every video a scrape LISTED (before the view / like filter), per target in profile order
  (``position``), with its counts. Filters are re-applied to these rows, so changing Min views or asking for "All"
  after a Full scrape needs no new scrape. v1.51.0: ``comments`` + ``stats_at`` = the per-video stats pass read the
  video's own page (exact views, likes, comments); a later quick scrape keeps those counts, a Full scrape / "Refresh
  online" (``reset_stats``) clears them so they are read again.

``target_key`` = platform | profile URL | Type (YouTube reads other tabs per Type). A quick (Top N) scrape after a
complete one MERGES: fresh counts for known videos, new uploads on top, the complete flag stays.
"""

from __future__ import annotations

import sqlite3
import time
from dataclasses import dataclass
from pathlib import Path

_SCHEMA = """
CREATE TABLE IF NOT EXISTS scrape_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    target_key TEXT NOT NULL,
    handle TEXT NOT NULL DEFAULT '',
    platform TEXT NOT NULL DEFAULT '',
    profile_url TEXT NOT NULL DEFAULT '',
    kind TEXT NOT NULL DEFAULT 'both',
    mode TEXT NOT NULL DEFAULT 'quick',
    filter_json TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'running',
    found INTEGER NOT NULL DEFAULT 0,
    checked INTEGER NOT NULL DEFAULT 0,
    matched INTEGER NOT NULL DEFAULT 0,
    complete INTEGER NOT NULL DEFAULT 0,
    error TEXT NOT NULL DEFAULT '',
    started_at REAL NOT NULL DEFAULT 0,
    finished_at REAL NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_runs_target ON scrape_runs(target_key, id);
CREATE TABLE IF NOT EXISTS online_items (
    target_key TEXT NOT NULL,
    video_key TEXT NOT NULL,
    position INTEGER NOT NULL DEFAULT 0,
    platform TEXT NOT NULL DEFAULT '',
    video_id TEXT NOT NULL DEFAULT '',
    url TEXT NOT NULL DEFAULT '',
    title TEXT NOT NULL DEFAULT '',
    thumbnail_url TEXT NOT NULL DEFAULT '',
    views INTEGER,
    likes INTEGER,
    duration REAL NOT NULL DEFAULT 0,
    published TEXT NOT NULL DEFAULT '',
    kind TEXT NOT NULL DEFAULT '',
    comments INTEGER,
    stats_at REAL NOT NULL DEFAULT 0,
    first_seen REAL NOT NULL DEFAULT 0,
    last_seen REAL NOT NULL DEFAULT 0,
    PRIMARY KEY (target_key, video_key)
);
CREATE TABLE IF NOT EXISTS online_targets (
    target_key TEXT PRIMARY KEY,
    complete INTEGER NOT NULL DEFAULT 0,
    full_at REAL NOT NULL DEFAULT 0,
    quick_at REAL NOT NULL DEFAULT 0,
    count INTEGER NOT NULL DEFAULT 0
);
"""
SCHEMA_VERSION = 2
_V2_COLUMNS = (("comments", "INTEGER"), ("stats_at", "REAL NOT NULL DEFAULT 0"))   # v1.51.0 per-video stats pass


@dataclass
class StoredScrape:
    target_key: str
    videos: list            # OnlineVideo, profile order
    complete: bool = False  # the whole profile was listed (a Full scrape / All that reached the end)
    full_at: float = 0.0
    quick_at: float = 0.0

    @property
    def updated_at(self) -> float:
        return max(self.full_at, self.quick_at)


def target_key(platform: str, url: str, kind: str = "both") -> str:
    kind = kind if platform == "youtube" else "both"
    return f"{platform}|{(url or '').split('?')[0].rstrip('/').lower()}|{kind}"


def db_path() -> Path:
    from app.storage.creator_store import data_dir

    return data_dir() / "online_scrape.db"


class OnlineStore:
    def __init__(self, path: Path | None = None):
        self.path = Path(path) if path else db_path()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as db:
            db.executescript(_SCHEMA)
            have = {row["name"] for row in db.execute("PRAGMA table_info(online_items)")}
            for name, decl in _V2_COLUMNS:      # v1.51.0: a v1.47-v1.50 file gains the stats columns
                if name not in have:
                    db.execute(f"ALTER TABLE online_items ADD COLUMN {name} {decl}")
            db.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.path, timeout=10)
        connection.row_factory = sqlite3.Row
        return connection

    # ---------------------------------------------------------------- runs
    def start_run(self, key: str, handle: str, platform: str, url: str, kind: str, mode: str, filter_json: str) -> int:
        with self._connect() as db:
            cursor = db.execute(
                "INSERT INTO scrape_runs(target_key, handle, platform, profile_url, kind, mode, filter_json, status,"
                " started_at) VALUES (?,?,?,?,?,?,?, 'running', ?)",
                (key, handle, platform, url, kind, mode, filter_json, time.time()))
            return int(cursor.lastrowid)

    def finish_run(self, run_id: int, status: str, found: int, checked: int, matched: int, complete: bool,
                   error: str = "") -> None:
        with self._connect() as db:
            db.execute("UPDATE scrape_runs SET status=?, found=?, checked=?, matched=?, complete=?, error=?,"
                       " finished_at=? WHERE id=?",
                       (status, int(found), int(checked), int(matched), int(bool(complete)), error[:500], time.time(),
                        run_id))

    def runs(self, key: str) -> list[dict]:
        with self._connect() as db:
            rows = db.execute("SELECT * FROM scrape_runs WHERE target_key=? ORDER BY id", (key,)).fetchall()
        return [dict(row) for row in rows]

    def mark_stale_runs(self) -> int:
        """Runs a closed app left 'running' -> 'stopped' (Clipro: an interrupted scrape keeps what it found)."""
        with self._connect() as db:
            return db.execute("UPDATE scrape_runs SET status='stopped', finished_at=? WHERE status='running'",
                              (time.time(),)).rowcount

    # ---------------------------------------------------------------- items
    def load(self, key: str) -> StoredScrape | None:
        from app.services.online_videos import OnlineVideo

        with self._connect() as db:
            head = db.execute("SELECT * FROM online_targets WHERE target_key=?", (key,)).fetchone()
            if head is None:
                return None
            rows = db.execute("SELECT * FROM online_items WHERE target_key=? ORDER BY position", (key,)).fetchall()
        videos = [OnlineVideo(row["platform"], row["video_id"], row["url"], row["title"], row["thumbnail_url"],
                              row["views"], row["likes"], float(row["duration"] or 0), row["published"], row["kind"],
                              row["comments"], float(row["stats_at"] or 0))
                  for row in rows]
        return StoredScrape(key, videos, bool(head["complete"]), float(head["full_at"]), float(head["quick_at"]))

    def save(self, key: str, videos: list, complete: bool, full: bool, reset_stats: bool = False) -> StoredScrape:
        """Save a scrape's listed videos (profile order). A partial scrape on top of a complete one merges (fresh
        counts, new videos first, the rest of the stored profile kept); otherwise the rows are replaced.
        v1.51.0: counts the stats pass already read are kept for videos listed again (the listing has no likes and
        only rounded YouTube views), unless ``reset_stats`` (Full scrape / Refresh online)."""
        now = time.time()
        previous = self.load(key)
        if previous is not None and not reset_stats:
            filled = {video.key: video for video in previous.videos if video.stats_at > 0}
            for video in videos:
                old = filled.get(video.key)
                if old is None or getattr(video, "stats_at", 0) > 0:
                    continue
                video.views = old.views if old.views is not None else video.views
                video.likes = old.likes if old.likes is not None else video.likes
                video.comments = old.comments if old.comments is not None else video.comments
                video.stats_at = old.stats_at
        keep_complete = bool(complete)
        merged = list(videos)
        if previous is not None and previous.complete and not complete:
            seen = {video.key for video in videos}
            merged = list(videos) + [video for video in previous.videos if video.key not in seen]
            keep_complete = True
        first_seen = {}
        if previous is not None:
            with self._connect() as db:
                first_seen = {row["video_key"]: row["first_seen"] for row in db.execute(
                    "SELECT video_key, first_seen FROM online_items WHERE target_key=?", (key,))}
        with self._connect() as db:
            db.execute("DELETE FROM online_items WHERE target_key=?", (key,))
            db.executemany(
                "INSERT OR IGNORE INTO online_items(target_key, video_key, position, platform, video_id, url, title,"
                " thumbnail_url, views, likes, duration, published, kind, comments, stats_at, first_seen, last_seen)"
                " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                [(key, video.key, index, video.platform, video.video_id, video.url, video.title, video.thumbnail_url,
                  video.views, video.likes, float(video.duration or 0), video.published, video.kind,
                  getattr(video, "comments", None), float(getattr(video, "stats_at", 0) or 0),
                  first_seen.get(video.key, now), now) for index, video in enumerate(merged)])
            full_at = now if full else (previous.full_at if previous else 0.0)
            quick_at = now if not full else (previous.quick_at if previous else 0.0)
            db.execute("INSERT OR REPLACE INTO online_targets(target_key, complete, full_at, quick_at, count)"
                       " VALUES (?,?,?,?,?)", (key, int(keep_complete), full_at, quick_at, len(merged)))
        return StoredScrape(key, merged, keep_complete, full_at, quick_at)

    def update_stats(self, video_key: str, views=None, likes=None, comments=None, when: float | None = None) -> int:
        """v1.51.0 stats pass: store one video's counts (every target that lists it). A None count keeps the stored
        one; ``stats_at`` marks the video as read so it is not fetched again. Returns the rows updated."""
        with self._connect() as db:
            return db.execute(
                "UPDATE online_items SET views=COALESCE(?, views), likes=COALESCE(?, likes),"
                " comments=COALESCE(?, comments), stats_at=? WHERE video_key=?",
                (views, likes, comments, time.time() if when is None else float(when), video_key)).rowcount

    def forget(self, key: str) -> None:
        with self._connect() as db:
            db.execute("DELETE FROM online_items WHERE target_key=?", (key,))
            db.execute("DELETE FROM online_targets WHERE target_key=?", (key,))


_store: OnlineStore | None = None
_store_path: Path | None = None


def online_store() -> OnlineStore:
    """Shared store for the current data dir (a new CMP_DATA_DIR in tests opens a new file)."""
    global _store, _store_path
    path = db_path()
    if _store is None or _store_path != path:
        _store = OnlineStore(path)
        _store_path = path
    return _store
