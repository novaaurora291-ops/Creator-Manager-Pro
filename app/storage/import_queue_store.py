"""Persistent Bulk Import queue (Add Creator > Auto Import), stored in creators.db next to the creators table.

Tables: `import_queue` (one row per link) and `import_queue_meta` (settings of the run as JSON).
The queue survives app restarts: rows that were in flight when the app closed go back to "queued" on load.
"""

import json
import sqlite3
from dataclasses import asdict, dataclass, field, fields
from datetime import datetime
from pathlib import Path

from app.storage.creator_store import data_dir

_SCHEMA = """
CREATE TABLE IF NOT EXISTS import_queue (
    id            INTEGER PRIMARY KEY,
    position      INTEGER NOT NULL,
    raw           TEXT NOT NULL DEFAULT '',
    url           TEXT NOT NULL DEFAULT '',
    platform      TEXT NOT NULL DEFAULT '',
    handle        TEXT NOT NULL DEFAULT '',
    status        TEXT NOT NULL DEFAULT 'queued',
    error         TEXT NOT NULL DEFAULT '',
    ai_status     TEXT NOT NULL DEFAULT '',
    followers     INTEGER,
    followers_text TEXT NOT NULL DEFAULT '',
    display_name  TEXT NOT NULL DEFAULT '',
    niche         TEXT NOT NULL DEFAULT '',
    sub_niches    TEXT NOT NULL DEFAULT '[]',
    photo_path    TEXT NOT NULL DEFAULT '',
    creator_id    INTEGER,
    attempts      INTEGER NOT NULL DEFAULT 0,
    payload       TEXT NOT NULL DEFAULT '',
    updated_at    TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS import_queue_meta (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL DEFAULT ''
);
"""

# Row statuses
QUEUED = "queued"
FETCHING = "fetching"
ANALYZING = "analyzing"
SAVING = "saving"
ADDED = "added"
UPDATED = "updated"
READY = "ready"  # verified, waiting for Review before saving
SKIPPED_MIN = "skipped_min"
DUPLICATE = "duplicate"
FAILED = "failed"
CANCELLED = "cancelled"
SKIPPED = "skipped"  # skipped by the user in review
INVALID = "invalid"

IN_FLIGHT = (FETCHING, ANALYZING, SAVING)
FINISHED = (ADDED, UPDATED, SKIPPED_MIN, DUPLICATE, FAILED, CANCELLED, SKIPPED, INVALID)
INCOMPLETE = (QUEUED, FETCHING, ANALYZING, SAVING, READY, CANCELLED)


@dataclass
class ImportRow:
    id: int
    position: int
    raw: str = ""
    url: str = ""
    platform: str = ""  # instagram | tiktok | youtube | facebook | "" (invalid)
    handle: str = ""
    status: str = QUEUED
    error: str = ""
    ai_status: str = ""  # "" | queued | analyzing | analyzed | failed | skipped | off
    followers: int | None = None
    followers_text: str = ""
    display_name: str = ""
    niche: str = ""
    sub_niches: list[str] = field(default_factory=list)
    photo_path: str = ""
    creator_id: int | None = None
    attempts: int = 0
    payload: dict = field(default_factory=dict)  # {"values": {...}, "ai": {...}} for review rows
    updated_at: str = ""


@dataclass
class ImportSettings:
    min_followers: int = 0
    workers: int = 3
    download_photos: bool = True
    detect_audio: bool = True
    gemini: bool = True
    skip_duplicates: bool = True
    detect_niche: bool = True
    auto_save: bool = True
    detect_country: bool = True
    review_before_saving: bool = False
    gemini_headless: bool = True  # v1.10.0: Gemini Web Chat runs Chrome headless (False = visible window)

    @classmethod
    def from_dict(cls, data: dict) -> "ImportSettings":
        names = {item.name for item in fields(cls)}
        settings = cls(**{key: value for key, value in (data or {}).items() if key in names})
        settings.workers = max(1, min(10, int(settings.workers)))
        settings.min_followers = max(0, int(settings.min_followers))
        return settings


class ImportQueueStore:
    def __init__(self, path: Path | None = None):
        self.path = Path(path) if path else data_dir() / "creators.db"
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as db:
            db.executescript(_SCHEMA)

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.path, timeout=15)
        connection.row_factory = sqlite3.Row
        return connection

    @staticmethod
    def _to_row(record: sqlite3.Row) -> ImportRow:
        try:
            payload = json.loads(record["payload"]) if record["payload"] else {}
        except ValueError:
            payload = {}
        return ImportRow(
            id=record["id"], position=record["position"], raw=record["raw"], url=record["url"],
            platform=record["platform"], handle=record["handle"], status=record["status"], error=record["error"],
            ai_status=record["ai_status"], followers=record["followers"], followers_text=record["followers_text"],
            display_name=record["display_name"], niche=record["niche"],
            sub_niches=list(json.loads(record["sub_niches"] or "[]")), photo_path=record["photo_path"],
            creator_id=record["creator_id"], attempts=record["attempts"], payload=payload,
            updated_at=record["updated_at"],
        )

    def load(self) -> list[ImportRow]:
        """All rows in order; rows that were in flight (app closed / crashed) are reset to queued."""
        with self._connect() as db:
            db.execute(f"UPDATE import_queue SET status = ?, error = '', ai_status = CASE WHEN ai_status = 'analyzing' THEN 'queued' "
                       f"ELSE ai_status END WHERE status IN ({','.join('?' * len(IN_FLIGHT))})", (QUEUED, *IN_FLIGHT))
            records = db.execute("SELECT * FROM import_queue ORDER BY position, id").fetchall()
        return [self._to_row(record) for record in records]

    def next_id(self) -> int:
        with self._connect() as db:
            return int(db.execute("SELECT COALESCE(MAX(id), 0) + 1 FROM import_queue").fetchone()[0])

    def save_rows(self, rows: list[ImportRow]) -> None:
        if not rows:
            return
        stamp = datetime.now().isoformat(timespec="seconds")
        values = []
        for row in rows:
            row.updated_at = stamp
            data = asdict(row)
            data["sub_niches"] = json.dumps(list(row.sub_niches))
            data["payload"] = json.dumps(row.payload) if row.payload else ""
            values.append(data)
        columns = list(values[0])
        marks = ", ".join(f":{name}" for name in columns)
        with self._connect() as db:
            db.executemany(f"INSERT OR REPLACE INTO import_queue ({', '.join(columns)}) VALUES ({marks})", values)

    def delete_rows(self, ids: list[int]) -> None:
        with self._connect() as db:
            db.executemany("DELETE FROM import_queue WHERE id = ?", [(row_id,) for row_id in ids])

    def clear(self) -> None:
        with self._connect() as db:
            db.execute("DELETE FROM import_queue")
            db.execute("DELETE FROM import_queue_meta")

    def save_settings(self, settings: ImportSettings) -> None:
        with self._connect() as db:
            db.execute("INSERT OR REPLACE INTO import_queue_meta (key, value) VALUES ('settings', ?)",
                       (json.dumps(asdict(settings)),))

    def load_settings(self) -> ImportSettings | None:
        with self._connect() as db:
            record = db.execute("SELECT value FROM import_queue_meta WHERE key = 'settings'").fetchone()
        if not record:
            return None
        try:
            return ImportSettings.from_dict(json.loads(record["value"]))
        except (ValueError, TypeError):
            return None

    def has_incomplete(self) -> bool:
        with self._connect() as db:
            keep = (*INCOMPLETE, FAILED)
            marks = ",".join("?" * len(keep))
            return bool(db.execute(f"SELECT COUNT(*) FROM import_queue WHERE status IN ({marks})", keep).fetchone()[0])
