"""SQLite storage for real creators.

Database: <AppDataLocation>/creators.db  (Windows: %LOCALAPPDATA%/CreatorManagerPro/Creator Manager Pro/)
Photos:   <AppDataLocation>/creator_photos/
The location can be overridden with the CMP_DATA_DIR environment variable (used by tests).
"""

import json
import os
import shutil
import sqlite3
from dataclasses import replace
from datetime import datetime
from pathlib import Path

from app.data.sample_data import Creator
from app.services.platforms import canonical_platform, normalize_platform

SCHEMA_VERSION = 1

_SCHEMA = """
CREATE TABLE IF NOT EXISTS creators (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    platform      TEXT NOT NULL,
    username      TEXT NOT NULL,
    username_key  TEXT NOT NULL,
    display_name  TEXT NOT NULL DEFAULT '',
    followers     TEXT NOT NULL DEFAULT '',
    posts         TEXT NOT NULL DEFAULT '',
    bio           TEXT NOT NULL DEFAULT '',
    niche         TEXT NOT NULL DEFAULT '',
    sub_niches    TEXT NOT NULL DEFAULT '[]',
    audio_types   TEXT NOT NULL DEFAULT '[]',
    country       TEXT NOT NULL DEFAULT 'Unknown',
    language      TEXT NOT NULL DEFAULT '',
    status        TEXT NOT NULL DEFAULT 'Active',
    favorite      INTEGER NOT NULL DEFAULT 0,
    photo_path    TEXT NOT NULL DEFAULT '',
    profile_url   TEXT NOT NULL DEFAULT '',
    source        TEXT NOT NULL DEFAULT 'manual',
    views         TEXT NOT NULL DEFAULT '0',
    videos        INTEGER NOT NULL DEFAULT 0,
    pending       INTEGER NOT NULL DEFAULT 0,
    avatar        INTEGER NOT NULL DEFAULT 0,
    ai_analysis   TEXT NOT NULL DEFAULT '',
    joined        TEXT NOT NULL DEFAULT '',
    created_at    TEXT NOT NULL,
    updated_at    TEXT NOT NULL,
    UNIQUE(platform, username_key)
);
"""


class DuplicateCreatorError(ValueError):
    pass


def data_dir() -> Path:
    override = os.environ.get("CMP_DATA_DIR")
    if override:
        path = Path(override)
    else:
        from PySide6.QtCore import QStandardPaths

        location = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppLocalDataLocation)
        path = Path(location) if location else Path.home() / ".creator_manager_pro"
    path.mkdir(parents=True, exist_ok=True)
    return path


def photos_dir() -> Path:
    path = data_dir() / "creator_photos"
    path.mkdir(parents=True, exist_ok=True)
    return path


def normalize_username(username: str) -> str:
    return username.strip().lstrip("@").strip().lower()


def display_username(username: str) -> str:
    name = username.strip().lstrip("@").strip()
    return f"@{name}" if name else ""


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


class CreatorStore:
    def __init__(self, path: Path | None = None):
        self.path = Path(path) if path else data_dir() / "creators.db"
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as db:
            db.executescript(_SCHEMA)
            db.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
        _ensure_taxonomy(self.path)

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.path)
        connection.row_factory = sqlite3.Row
        return connection

    # ------------------------------------------------------------------ mapping
    @staticmethod
    def _to_creator(row: sqlite3.Row) -> Creator:
        return Creator(
            username=row["username"],
            niche=row["niche"],
            followers=row["followers"],
            views=row["views"],
            videos=row["videos"],
            pending=row["pending"],
            avatar=row["avatar"],
            status=row["status"],
            favorite=bool(row["favorite"]),
            # v1.37.0: normalize on read ("yt" / "youtube.com" / "IG" -> label; missing -> profile URL's platform;
            # still unknown -> ""). The stored text itself is not rewritten here.
            platform=canonical_platform(row["platform"], row["profile_url"]),
            country=row["country"],
            joined=row["joined"],
            photo_path=row["photo_path"],
            sub_niches=tuple(json.loads(row["sub_niches"] or "[]")),
            audio_types=tuple(json.loads(row["audio_types"] or "[]")),
            id=row["id"],
            display_name=row["display_name"],
            bio=row["bio"],
            posts=row["posts"],
            language=row["language"],
            profile_url=row["profile_url"],
            source=row["source"],
        )

    @staticmethod
    def _to_row(creator: Creator) -> dict:
        return {
            "platform": canonical_platform(creator.platform) or (creator.platform or "").strip(),
            "username": display_username(creator.username),
            "username_key": normalize_username(creator.username),
            "display_name": creator.display_name,
            "followers": creator.followers,
            "posts": creator.posts,
            "bio": creator.bio,
            "niche": creator.niche,
            "sub_niches": json.dumps(list(creator.sub_niches)),
            "audio_types": json.dumps(list(creator.audio_types)),
            "country": creator.country or "Unknown",
            "language": creator.language,
            "status": creator.status,
            "favorite": int(creator.favorite),
            "photo_path": creator.photo_path,
            "profile_url": creator.profile_url,
            "source": creator.source if creator.source != "demo" else "manual",
            "views": creator.views,
            "videos": creator.videos,
            "pending": creator.pending,
            "avatar": creator.avatar,
            "joined": creator.joined,
        }

    def _with_links(self, creators: list[Creator]) -> list[Creator]:
        """Attach the DB niche links (taxonomy_store) - kept in sync with the stored niche texts."""
        try:
            from app.storage import taxonomy_store

            links = taxonomy_store.creator_links(self.path)
        except Exception:  # noqa: BLE001 - niche links are an add-on; never block loading creators
            return creators
        return [replace(creator, niche_slug=links[creator.id][0], sub_niche_slugs=links[creator.id][1])
                if creator.id in links else creator for creator in creators]

    # ------------------------------------------------------------------ queries
    def list_creators(self) -> list[Creator]:
        with self._connect() as db:
            rows = db.execute("SELECT * FROM creators ORDER BY id").fetchall()
        return self._with_links([self._to_creator(row) for row in rows])

    def count(self) -> int:
        with self._connect() as db:
            return db.execute("SELECT COUNT(*) FROM creators").fetchone()[0]

    def get(self, creator_id: int) -> Creator | None:
        with self._connect() as db:
            row = db.execute("SELECT * FROM creators WHERE id = ?", (creator_id,)).fetchone()
        return self._with_links([self._to_creator(row)])[0] if row else None

    def find_duplicate(self, platform: str, username: str, exclude_id: int | None = None) -> Creator | None:
        key = normalize_username(username)
        if not key:
            return None
        wanted = normalize_platform(platform) or (platform or "").strip().lower()
        with self._connect() as db:
            rows = db.execute(
                "SELECT * FROM creators WHERE username_key = ? AND id IS NOT ?", (key, exclude_id),
            ).fetchall()
        # v1.37.0: compare normalized platforms so an old "yt" row still counts as a YouTube duplicate
        for row in rows:
            if (normalize_platform(row["platform"]) or (row["platform"] or "").strip().lower()) == wanted:
                return self._to_creator(row)
        return None

    # ------------------------------------------------------------------ writes
    def add(self, creator: Creator, ai_analysis: dict | None = None) -> Creator:
        if self.find_duplicate(creator.platform, creator.username):
            raise DuplicateCreatorError(f"{display_username(creator.username)} already exists on {creator.platform}.")
        row = self._to_row(creator)
        row["joined"] = row["joined"] or datetime.now().strftime("%d %b %Y").lstrip("0")
        row["ai_analysis"] = json.dumps(ai_analysis) if ai_analysis else ""
        row["created_at"] = row["updated_at"] = _now()
        columns = ", ".join(row)
        marks = ", ".join(f":{name}" for name in row)
        try:
            with self._connect() as db:
                cursor = db.execute(f"INSERT INTO creators ({columns}) VALUES ({marks})", row)
                new_id = cursor.lastrowid
        except sqlite3.IntegrityError as error:
            raise DuplicateCreatorError(f"{display_username(creator.username)} already exists on {creator.platform}.") from error
        return self.get(new_id)

    def update(self, creator: Creator, ai_analysis: dict | None = None) -> Creator:
        if creator.id is None:
            raise ValueError("Only saved creators can be updated.")
        if self.find_duplicate(creator.platform, creator.username, exclude_id=creator.id):
            raise DuplicateCreatorError(f"{display_username(creator.username)} already exists on {creator.platform}.")
        row = self._to_row(creator)
        row["updated_at"] = _now()
        assignments = ", ".join(f"{name} = :{name}" for name in row)
        if ai_analysis is not None:
            assignments += ", ai_analysis = :ai_analysis"
            row["ai_analysis"] = json.dumps(ai_analysis)
        row["id"] = creator.id
        try:
            with self._connect() as db:
                db.execute(f"UPDATE creators SET {assignments} WHERE id = :id", row)
        except sqlite3.IntegrityError as error:
            raise DuplicateCreatorError(f"{display_username(creator.username)} already exists on {creator.platform}.") from error
        return self.get(creator.id)

    def delete(self, creator_id: int, remove_photo: bool = True) -> None:
        creator = self.get(creator_id)
        with self._connect() as db:
            db.execute("DELETE FROM creators WHERE id = ?", (creator_id,))
        if remove_photo and creator and creator.photo_path:
            photo = Path(creator.photo_path)
            try:
                if photo.parent.resolve() == photos_dir().resolve():
                    photo.unlink(missing_ok=True)
            except OSError:
                pass

    def ai_analysis(self, creator_id: int) -> dict:
        with self._connect() as db:
            row = db.execute("SELECT ai_analysis FROM creators WHERE id = ?", (creator_id,)).fetchone()
        try:
            return json.loads(row["ai_analysis"]) if row and row["ai_analysis"] else {}
        except ValueError:
            return {}


def _ensure_taxonomy(path: Path) -> None:
    """Seed the niche taxonomy + migrate niche links whenever a database is opened (idempotent, see taxonomy_store)."""
    try:
        from app.storage import taxonomy_store

        taxonomy_store.ensure(path)
    except Exception as error:  # noqa: BLE001 - the app must still open when the taxonomy step fails
        print(f"[taxonomy] seed/migration skipped: {error}")


def store_local_photo(source_path: str, platform: str, username: str) -> str:
    """Copy a photo the user picked into the app's photo folder; returns the stored path."""
    source = Path(source_path)
    if not source.is_file():
        return ""
    if source.parent.resolve() == photos_dir().resolve():
        return str(source)
    suffix = source.suffix.lower() if source.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp", ".bmp") else ".jpg"
    target = photos_dir() / f"{platform.lower()}_{normalize_username(username) or 'creator'}_{datetime.now():%Y%m%d%H%M%S}{suffix}"
    shutil.copyfile(source, target)
    return str(target)


_store: CreatorStore | None = None


def creator_store() -> CreatorStore:
    global _store
    if _store is None:
        _store = CreatorStore()
    return _store


def with_id(creator: Creator, creator_id: int) -> Creator:
    return replace(creator, id=creator_id)
