"""SQLite storage for saved videos, managed assets and sync history.

Lives in the SAME database file as the creator store (``<data_dir>/creators.db``), so the
``CMP_DATA_DIR`` override used by tests applies here too. Nothing is seeded: an empty
database stays empty until the user (or another page) saves real rows.

Other pages can use it like::

    from app.storage.library_store import library_store
    library_store().add_video(VideoRecord(creator_username="@braid.queen", platform="Instagram", title="..."))
    library_store().log_sync("Videos", "45 videos added", "Success")
"""

import sqlite3
from dataclasses import asdict, dataclass, fields, replace
from datetime import datetime
from pathlib import Path

from app.storage.creator_store import _ensure_taxonomy, data_dir

MONETIZATION_STATUSES = ("Monetized", "Not Monetized", "Suspended")
SYNC_STATUSES = ("Success", "Failed")

_SCHEMA = """
CREATE TABLE IF NOT EXISTS videos (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    creator_username TEXT NOT NULL DEFAULT '',
    platform         TEXT NOT NULL DEFAULT '',
    title            TEXT NOT NULL DEFAULT '',
    url              TEXT NOT NULL DEFAULT '',
    thumbnail_path   TEXT NOT NULL DEFAULT '',
    thumbnail_url    TEXT NOT NULL DEFAULT '',
    views            INTEGER NOT NULL DEFAULT 0,
    likes            INTEGER NOT NULL DEFAULT 0,
    download_status  TEXT NOT NULL DEFAULT 'Pending',
    upload_status    TEXT NOT NULL DEFAULT 'Pending',
    asset_id         INTEGER,
    created_at       TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS video_asset_files (
    video_id     INTEGER NOT NULL,
    asset_name   TEXT NOT NULL,
    path         TEXT NOT NULL DEFAULT '',
    uploaded_at  TEXT NOT NULL DEFAULT '',
    PRIMARY KEY (video_id, asset_name)
);
CREATE TABLE IF NOT EXISTS assets (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    name                TEXT NOT NULL DEFAULT '',
    platform            TEXT NOT NULL DEFAULT '',
    followers           INTEGER NOT NULL DEFAULT 0,
    monetization_status TEXT NOT NULL DEFAULT 'Not Monetized',
    monthly_earnings    REAL NOT NULL DEFAULT 0,
    incomplete          INTEGER NOT NULL DEFAULT 0,
    url                 TEXT NOT NULL DEFAULT '',
    created_at          TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS creator_extras (
    creator_id INTEGER PRIMARY KEY,
    yt_status  TEXT NOT NULL DEFAULT 'Unknown',
    notes      TEXT NOT NULL DEFAULT '',
    updated_at TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS sync_history (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp TEXT NOT NULL,
    source    TEXT NOT NULL DEFAULT '',
    details   TEXT NOT NULL DEFAULT '',
    status    TEXT NOT NULL DEFAULT 'Success'
);
CREATE TABLE IF NOT EXISTS video_snapshots (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    asset_id     INTEGER NOT NULL,
    video_id     TEXT NOT NULL,
    title        TEXT NOT NULL DEFAULT '',
    published_at TEXT NOT NULL DEFAULT '',
    url          TEXT NOT NULL DEFAULT '',
    views        INTEGER,
    likes        INTEGER,
    source       TEXT NOT NULL DEFAULT '',
    source_url   TEXT NOT NULL DEFAULT '',
    captured_at  TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_video_snapshots_asset ON video_snapshots (asset_id, video_id, captured_at);
CREATE TABLE IF NOT EXISTS asset_metrics (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    asset_id    INTEGER NOT NULL,
    metric      TEXT NOT NULL,
    value       INTEGER NOT NULL,
    source      TEXT NOT NULL DEFAULT '',
    source_url  TEXT NOT NULL DEFAULT '',
    captured_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS deleted_demo_assets (
    demo_id    INTEGER PRIMARY KEY,
    deleted_at TEXT NOT NULL DEFAULT ''
);
"""

# Columns added after v1.4.0 (Excel Sync, v1.7.0). Added to old databases with ALTER TABLE on open.
_MIGRATIONS = {
    "videos": (("niche", "TEXT NOT NULL DEFAULT ''"), ("published_date", "TEXT NOT NULL DEFAULT ''"),
               ("notes", "TEXT NOT NULL DEFAULT ''"),
               # v1.24.0: downloaded video file used by the Video Details player + table thumbnails
               ("local_path", "TEXT NOT NULL DEFAULT ''"),
               # v1.32.0: Favorite star (Reels Grid card / table row menu)
               ("favorite", "INTEGER NOT NULL DEFAULT 0"),
               # v1.44.0: real downloads + caption pipeline + upload tracking (app/services/download_queue.py)
               ("caption_text", "TEXT NOT NULL DEFAULT ''"), ("caption_source", "TEXT NOT NULL DEFAULT ''"),
               ("original_caption", "TEXT NOT NULL DEFAULT ''"), ("download_error", "TEXT NOT NULL DEFAULT ''"),
               ("asset_name", "TEXT NOT NULL DEFAULT ''"), ("downloaded_at", "TEXT NOT NULL DEFAULT ''"),
               ("uploaded_at", "TEXT NOT NULL DEFAULT ''"),
               # v1.65.0: Music Swap (app/services/music_swap.py) result for the downloaded file
               ("music_status", "TEXT NOT NULL DEFAULT ''"), ("music_note", "TEXT NOT NULL DEFAULT ''")),
    "assets": (("asset_type", "TEXT NOT NULL DEFAULT ''"), ("linked_creators", "TEXT NOT NULL DEFAULT ''"),
               ("notes", "TEXT NOT NULL DEFAULT ''"),
               # v1.8.0: My Assets page fields (Add Asset dialog: Auto Import + Manual Add)
               ("handle", "TEXT NOT NULL DEFAULT ''"), ("niche", "TEXT NOT NULL DEFAULT ''"),
               ("country", "TEXT NOT NULL DEFAULT ''"), ("email", "TEXT NOT NULL DEFAULT ''"),
               ("status", "TEXT NOT NULL DEFAULT ''"), ("avatar_path", "TEXT NOT NULL DEFAULT ''"),
               ("page_type", "TEXT NOT NULL DEFAULT ''"), ("page_monetization", "TEXT NOT NULL DEFAULT ''"),
               # v1.12.0: YouTube channel sync (public RSS)
               ("youtube_channel_id", "TEXT NOT NULL DEFAULT ''"), ("last_sync_at", "TEXT NOT NULL DEFAULT ''"),
               ("sync_status", "TEXT NOT NULL DEFAULT ''"), ("sync_error", "TEXT NOT NULL DEFAULT ''"),
               ("sync_attempt_at", "TEXT NOT NULL DEFAULT ''")),
}
YT_STATUSES = ("Yes", "No", "Unknown")


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


@dataclass(frozen=True)
class VideoRecord:
    creator_username: str = ""
    platform: str = ""
    title: str = ""
    url: str = ""
    thumbnail_path: str = ""
    thumbnail_url: str = ""
    views: int = 0
    likes: int = 0
    download_status: str = "Pending"
    upload_status: str = "Pending"
    asset_id: int | None = None
    created_at: str = ""
    niche: str = ""
    published_date: str = ""   # ISO date (yyyy-mm-dd) or ""
    notes: str = ""
    local_path: str = ""       # v1.24.0: downloaded video file ('' = not on disk)
    favorite: int = 0          # v1.32.0: Video Manager Favorite star (1 = favorite)
    # v1.44.0: real downloads (caption = final caption also saved as <video>.txt; asset_name = folder asset)
    caption_text: str = ""
    caption_source: str = ""   # rules | ai | original | none
    original_caption: str = ""
    download_error: str = ""
    asset_name: str = ""       # asset the file was saved / uploaded under ('' = _Unassigned)
    downloaded_at: str = ""
    uploaded_at: str = ""
    music_status: str = ""     # v1.65.0 Music Swap: Checking | Swapping | New music | Muted | Music found | No music | Failed
    music_note: str = ""
    id: int | None = None

    @property
    def is_downloaded(self) -> bool:
        return self.download_status.strip().lower() == "downloaded"

    @property
    def is_uploaded(self) -> bool:
        return self.upload_status.strip().lower() == "uploaded"

    @property
    def is_pending_upload(self) -> bool:
        """Downloaded but not uploaded yet."""
        return self.is_downloaded and not self.is_uploaded


@dataclass(frozen=True)
class AssetRecord:
    name: str = ""
    platform: str = ""
    followers: int = 0
    monetization_status: str = "Not Monetized"
    monthly_earnings: float = 0.0
    incomplete: bool = False
    url: str = ""
    created_at: str = ""
    asset_type: str = ""        # e.g. "YouTube Channel", "Facebook Page" (Excel Sync)
    linked_creators: str = ""   # comma-separated handles
    notes: str = ""
    # v1.8.0 — fields the My Assets page shows (not part of the Excel template)
    handle: str = ""            # "@handle" or page name
    niche: str = ""
    country: str = ""
    email: str = ""
    status: str = ""            # Active / Paused / Under Review (page status)
    avatar_path: str = ""       # local profile picture (<data dir>/asset_photos/...)
    page_type: str = ""         # Page / Profile / Channel / Group (page asset type)
    page_monetization: str = ""  # Monetized / Non-Monetized / Pending (page label; "Pending" has no store status)
    # v1.12.0 — YouTube channel sync (app/services/youtube_sync.py)
    youtube_channel_id: str = ""  # "UC…" channel id
    last_sync_at: str = ""        # UTC ISO time of the last SUCCESSFUL sync
    sync_status: str = ""         # "" never synced / "OK" / "Stale" (last attempt failed, old data kept)
    sync_error: str = ""          # last failure message
    sync_attempt_at: str = ""     # UTC ISO time of the last attempt (success or failure)
    id: int | None = None

    @property
    def is_incomplete(self) -> bool:
        """Flagged incomplete, or a required field (name, platform, monetization status) is missing."""
        return bool(self.incomplete) or not self.name.strip() or not self.platform.strip() \
            or self.monetization_status not in MONETIZATION_STATUSES


@dataclass(frozen=True)
class SyncRecord:
    timestamp: str
    source: str
    details: str
    status: str
    id: int | None = None


def _columns(record_type) -> list[str]:
    return [f.name for f in fields(record_type) if f.name != "id"]


class LibraryStore:
    def __init__(self, path: Path | None = None):
        self.path = Path(path) if path else data_dir() / "creators.db"
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as db:
            db.executescript(_SCHEMA)
            for table, columns in _MIGRATIONS.items():
                existing = {row[1] for row in db.execute(f"PRAGMA table_info({table})")}
                for name, definition in columns:
                    if name not in existing:
                        db.execute(f"ALTER TABLE {table} ADD COLUMN {name} {definition}")
        _ensure_taxonomy(self.path)

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.path)
        connection.row_factory = sqlite3.Row
        return connection

    # ------------------------------------------------------------------ generic helpers
    def _insert(self, table: str, record_type, record) -> int:
        row = {name: getattr(record, name) for name in _columns(record_type)}
        if "created_at" in row and not row["created_at"]:
            row["created_at"] = _now()
        if "incomplete" in row:
            row["incomplete"] = int(bool(row["incomplete"]))
        names = ", ".join(row)
        marks = ", ".join(f":{name}" for name in row)
        with self._connect() as db:
            return db.execute(f"INSERT INTO {table} ({names}) VALUES ({marks})", row).lastrowid

    def _update(self, table: str, record_type, record_id: int, changes: dict) -> None:
        allowed = set(_columns(record_type))
        unknown = set(changes) - allowed
        if unknown:
            raise ValueError(f"Unknown {table} field(s): {', '.join(sorted(unknown))}")
        if not changes:
            return
        if "incomplete" in changes:
            changes = {**changes, "incomplete": int(bool(changes["incomplete"]))}
        assignments = ", ".join(f"{name} = :{name}" for name in changes)
        with self._connect() as db:
            db.execute(f"UPDATE {table} SET {assignments} WHERE id = :id", {**changes, "id": record_id})

    def _rows(self, sql: str, params: tuple = ()) -> list[sqlite3.Row]:
        with self._connect() as db:
            return db.execute(sql, params).fetchall()

    # ------------------------------------------------------------------ videos
    @staticmethod
    def _to_video(row: sqlite3.Row) -> VideoRecord:
        data = dict(row)
        return VideoRecord(**{name: data[name] for name in _columns(VideoRecord)}, id=data["id"])

    def add_video(self, video: VideoRecord) -> VideoRecord:
        return self.get_video(self._insert("videos", VideoRecord, video))

    def get_video(self, video_id: int) -> VideoRecord | None:
        rows = self._rows("SELECT * FROM videos WHERE id = ?", (video_id,))
        return self._to_video(rows[0]) if rows else None

    def list_videos(self) -> list[VideoRecord]:
        return [self._to_video(row) for row in self._rows("SELECT * FROM videos ORDER BY id")]

    def video_niche_slugs(self) -> dict[int, str]:
        """Saved video id -> mapped main niche slug ("" = unmatched) from ``video_niche_links`` (synced first)."""
        try:
            from app.storage import taxonomy_store

            return taxonomy_store.video_links(self.path)
        except Exception:  # noqa: BLE001 - niche links are an add-on; the page maps on the fly instead
            return {}

    def update_video(self, video_id: int, **changes) -> VideoRecord | None:
        self._update("videos", VideoRecord, video_id, changes)
        return self.get_video(video_id)

    def set_download_status(self, video_ids, status: str) -> None:
        """v1.44.0: one write for many rows (bulk "Download All" queues hundreds at once)."""
        with self._connect() as db:
            db.executemany("UPDATE videos SET download_status = ? WHERE id = ?",
                           [(status, int(video_id)) for video_id in video_ids])

    def reset_stale_downloads(self) -> int:
        """v1.44.0: rows left "Downloading" by a closed app go back to "Pending" (the queue lives in memory)."""
        with self._connect() as db:
            return db.execute("UPDATE videos SET download_status = 'Pending' WHERE download_status = 'Downloading'"
                              ).rowcount

    # ------------------------------------------------ v1.60.0 one video, several assets (hard links + per-asset upload)
    def asset_files(self, video_id: int) -> dict[str, dict]:
        """asset name -> {"path", "uploaded_at"} for a video downloaded for a creator linked to several assets."""
        rows = self._rows("SELECT asset_name, path, uploaded_at FROM video_asset_files WHERE video_id = ?",
                          (int(video_id),))
        return {row["asset_name"]: {"path": row["path"], "uploaded_at": row["uploaded_at"]} for row in rows}

    def all_asset_files(self) -> dict[int, dict[str, dict]]:
        out: dict[int, dict[str, dict]] = {}
        for row in self._rows("SELECT video_id, asset_name, path, uploaded_at FROM video_asset_files"):
            out.setdefault(int(row["video_id"]), {})[row["asset_name"]] = {"path": row["path"],
                                                                           "uploaded_at": row["uploaded_at"]}
        return out

    def set_asset_file(self, video_id: int, asset_name: str, path: str | None = None,
                       uploaded_at: str | None = None) -> None:
        """Insert / update one asset's copy of a video (``None`` = keep that field)."""
        with self._connect() as db:
            db.execute("INSERT OR IGNORE INTO video_asset_files (video_id, asset_name) VALUES (?, ?)",
                       (int(video_id), str(asset_name)))
            if path is not None:
                db.execute("UPDATE video_asset_files SET path = ? WHERE video_id = ? AND asset_name = ?",
                           (str(path), int(video_id), str(asset_name)))
            if uploaded_at is not None:
                db.execute("UPDATE video_asset_files SET uploaded_at = ? WHERE video_id = ? AND asset_name = ?",
                           (str(uploaded_at), int(video_id), str(asset_name)))

    def delete_video(self, video_id: int) -> None:
        with self._connect() as db:
            db.execute("DELETE FROM videos WHERE id = ?", (video_id,))
            db.execute("DELETE FROM video_asset_files WHERE video_id = ?", (video_id,))

    # ------------------------------------------------------------------ assets
    @staticmethod
    def _to_asset(row: sqlite3.Row) -> AssetRecord:
        data = dict(row)
        values = {name: data[name] for name in _columns(AssetRecord)}
        values["incomplete"] = bool(values["incomplete"])
        return AssetRecord(**values, id=data["id"])

    def add_asset(self, asset: AssetRecord) -> AssetRecord:
        return self.get_asset(self._insert("assets", AssetRecord, asset))

    def get_asset(self, asset_id: int) -> AssetRecord | None:
        rows = self._rows("SELECT * FROM assets WHERE id = ?", (asset_id,))
        return self._to_asset(rows[0]) if rows else None

    def list_assets(self) -> list[AssetRecord]:
        return [self._to_asset(row) for row in self._rows("SELECT * FROM assets ORDER BY id")]

    def update_asset(self, asset_id: int, **changes) -> AssetRecord | None:
        self._update("assets", AssetRecord, asset_id, changes)
        return self.get_asset(asset_id)

    def link_creators(self, asset_id: int, handles) -> list[str]:
        """Add creator handles to an asset (v1.20.0). Duplicates (any case / @) are skipped; returns the added ones."""
        from app.services.creator_links import format_links, merge_links, parse_links

        record = self.get_asset(asset_id)
        if record is None:
            return []
        merged, added = merge_links(parse_links(record.linked_creators), handles)
        if added:
            self.update_asset(asset_id, linked_creators=format_links(merged))
        return added

    def unlink_creators(self, asset_id: int, handles) -> list[str]:
        """Remove creator handles from an asset (only the relation; creators / assets stay). Returns removed ones."""
        from app.services.creator_links import format_links, parse_links, remove_links

        record = self.get_asset(asset_id)
        if record is None:
            return []
        kept, removed = remove_links(parse_links(record.linked_creators), handles)
        if removed:
            self.update_asset(asset_id, linked_creators=format_links(kept))
        return removed

    def delete_asset(self, asset_id: int) -> None:
        with self._connect() as db:
            db.execute("DELETE FROM assets WHERE id = ?", (asset_id,))
            db.execute("UPDATE videos SET asset_id = NULL WHERE asset_id = ?", (asset_id,))
            db.execute("DELETE FROM video_snapshots WHERE asset_id = ?", (asset_id,))
            db.execute("DELETE FROM asset_metrics WHERE asset_id = ?", (asset_id,))

    # ------------------------------------------------------------------ YouTube sync snapshots (v1.12.0)
    def save_video_snapshots(self, asset_id: int, videos, captured_at: str, source: str) -> int:
        """One dated row per (video, source_url). Snapshots are never updated, so older counts stay for 24h gains."""
        rows = [(asset_id, v.video_id, v.title, v.published_at, v.url, v.views, v.likes, source, source_url,
                 captured_at) for v, source_url in videos]
        with self._connect() as db:
            db.executemany(
                "INSERT INTO video_snapshots (asset_id, video_id, title, published_at, url, views, likes, source, "
                "source_url, captured_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", rows)
        return len(rows)

    def video_snapshots(self, asset_id: int) -> dict[str, list[dict]]:
        """video_id -> every saved snapshot (dicts with views None when the source had no count)."""
        grouped: dict[str, list[dict]] = {}
        for row in self._rows("SELECT * FROM video_snapshots WHERE asset_id = ? ORDER BY captured_at, id", (asset_id,)):
            grouped.setdefault(row["video_id"], []).append(dict(row))
        return grouped

    def set_asset_metric(self, asset_id: int, metric: str, value: int, source: str, source_url: str,
                         captured_at: str = "") -> None:
        """Channel-level count (e.g. "subscribers", "channel_views") with its source; only saved when a source gave it."""
        with self._connect() as db:
            db.execute("INSERT INTO asset_metrics (asset_id, metric, value, source, source_url, captured_at) "
                       "VALUES (?, ?, ?, ?, ?, ?)", (asset_id, metric, int(value), source, source_url,
                                                      captured_at or _now()))

    def asset_metrics(self, asset_id: int) -> dict[str, dict]:
        """metric -> newest {value, source, source_url, captured_at}."""
        latest: dict[str, dict] = {}
        for row in self._rows("SELECT * FROM asset_metrics WHERE asset_id = ? ORDER BY captured_at, id", (asset_id,)):
            latest[row["metric"]] = dict(row)
        return latest

    # ------------------------------------------------------------------ deleted demo assets (My Assets, v1.11.0)
    def deleted_demo_assets(self) -> set[int]:
        """Stable ids (``Asset.identifier`` in ASSET_RECORDS) of demo assets the user deleted on My Assets."""
        return {int(row["demo_id"]) for row in self._rows("SELECT demo_id FROM deleted_demo_assets")}

    def add_deleted_demo_assets(self, demo_ids) -> None:
        stamp = _now()
        with self._connect() as db:
            db.executemany("INSERT OR IGNORE INTO deleted_demo_assets (demo_id, deleted_at) VALUES (?, ?)",
                           [(int(demo_id), stamp) for demo_id in demo_ids])

    def restore_deleted_demo_assets(self) -> None:
        """Bring every deleted demo asset back (no UI yet; used by tests and support)."""
        with self._connect() as db:
            db.execute("DELETE FROM deleted_demo_assets")

    # ------------------------------------------------------------------ creator extras (Excel Sync)
    def creator_extras(self) -> dict[int, dict]:
        """creator_id -> {"yt_status", "notes"} for creators that have extra Excel fields."""
        return {row["creator_id"]: {"yt_status": row["yt_status"], "notes": row["notes"]}
                for row in self._rows("SELECT * FROM creator_extras")}

    def set_creator_extras(self, creator_id: int, **changes) -> None:
        unknown = set(changes) - {"yt_status", "notes"}
        if unknown:
            raise ValueError(f"Unknown creator extra field(s): {', '.join(sorted(unknown))}")
        current = self.creator_extras().get(creator_id, {"yt_status": "Unknown", "notes": ""})
        current.update(changes)
        with self._connect() as db:
            db.execute(
                "INSERT INTO creator_extras (creator_id, yt_status, notes, updated_at) VALUES (?, ?, ?, ?) "
                "ON CONFLICT(creator_id) DO UPDATE SET yt_status = excluded.yt_status, notes = excluded.notes, "
                "updated_at = excluded.updated_at",
                (creator_id, current["yt_status"] or "Unknown", current["notes"] or "", _now()),
            )

    def delete_creator_extras(self, creator_id: int) -> None:
        with self._connect() as db:
            db.execute("DELETE FROM creator_extras WHERE creator_id = ?", (creator_id,))

    # ------------------------------------------------------------------ sync history
    def log_sync(self, source: str, details: str, status: str = "Success", timestamp: str = "") -> SyncRecord:
        status = "Success" if status.strip().lower() == "success" else "Failed"
        record = SyncRecord(timestamp=timestamp or _now(), source=source, details=details, status=status)
        with self._connect() as db:
            new_id = db.execute(
                "INSERT INTO sync_history (timestamp, source, details, status) VALUES (?, ?, ?, ?)",
                (record.timestamp, record.source, record.details, record.status),
            ).lastrowid
        return replace(record, id=new_id)

    def list_sync(self, limit: int | None = None) -> list[SyncRecord]:
        sql = "SELECT * FROM sync_history ORDER BY timestamp DESC, id DESC"
        params: tuple = ()
        if limit:
            sql += " LIMIT ?"
            params = (int(limit),)
        return [
            SyncRecord(row["timestamp"], row["source"], row["details"], row["status"], row["id"])
            for row in self._rows(sql, params)
        ]


def record_dict(record) -> dict:
    return asdict(record)


_store: LibraryStore | None = None


def library_store() -> LibraryStore:
    global _store
    if _store is None:
        _store = LibraryStore()
    return _store
