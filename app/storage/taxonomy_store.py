"""DB-backed niche taxonomy + niche links for creators and videos (same database as creator_store: creators.db).

Runs automatically whenever ``CreatorStore`` or ``LibraryStore`` opens a database (``ensure(path)``), idempotent:

* ``niches`` / ``sub_niches`` / ``niche_aliases`` are upserted by slug (alias by kind + text) from the bundled seed
  ``app/data/niches_taxonomy.json``; re-running inserts nothing new (rows are only updated when the seed changes,
  detected by its SHA-256 in ``taxonomy_meta``). Rows are never deleted.
* Existing assignments are migrated without touching the original text: ``creator_niche_links`` (one row per creator:
  mapped ``niche_slug`` - NULL = unmatched - + the source texts it was computed from + method),
  ``creator_sub_niche_links`` (creator_id, sub_niche_slug; primary key = no duplicates) and ``video_niche_links``
  (one row per saved video). A link is (re)computed only when it is missing or its source texts changed, so
  re-running is a no-op and edits made in the app are followed. Links of deleted rows are removed.

Mapping rules live in ``app.data.niche_taxonomy`` (``resolve_niche`` / ``resolve_sub_slug``).
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
from datetime import datetime
from pathlib import Path

from app.data import niche_taxonomy as nt

SCHEMA = """
CREATE TABLE IF NOT EXISTS niches (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    slug       TEXT NOT NULL UNIQUE,
    name       TEXT NOT NULL,
    icon       TEXT NOT NULL DEFAULT 'tag',
    sort_order INTEGER NOT NULL DEFAULT 0,
    updated_at TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS sub_niches (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    slug       TEXT NOT NULL UNIQUE,
    niche_slug TEXT NOT NULL REFERENCES niches(slug),
    name       TEXT NOT NULL,
    icon       TEXT NOT NULL DEFAULT 'tag',
    sort_order INTEGER NOT NULL DEFAULT 0,
    updated_at TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_sub_niches_parent ON sub_niches (niche_slug, sort_order);
CREATE TABLE IF NOT EXISTS niche_aliases (
    kind   TEXT NOT NULL,              -- 'niche' | 'sub_niche'
    alias  TEXT NOT NULL,              -- old stored text (case-insensitive match)
    slug   TEXT NOT NULL,
    source TEXT NOT NULL DEFAULT '',   -- legacy_map | legacy_sub_map | alias
    PRIMARY KEY (kind, alias)
);
CREATE TABLE IF NOT EXISTS taxonomy_meta (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS creator_niche_links (
    creator_id        INTEGER PRIMARY KEY,
    niche_slug        TEXT,                      -- NULL = unmatched (the creator keeps its own niche text)
    source_niche      TEXT NOT NULL DEFAULT '',
    source_sub_niches TEXT NOT NULL DEFAULT '[]',
    method            TEXT NOT NULL DEFAULT '',
    updated_at        TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS creator_sub_niche_links (
    creator_id     INTEGER NOT NULL,
    sub_niche_slug TEXT NOT NULL,
    source_text    TEXT NOT NULL DEFAULT '',
    PRIMARY KEY (creator_id, sub_niche_slug)
);
CREATE INDEX IF NOT EXISTS idx_creator_sub_niche_links_slug ON creator_sub_niche_links (sub_niche_slug);
CREATE TABLE IF NOT EXISTS video_niche_links (
    video_id     INTEGER PRIMARY KEY,
    niche_slug   TEXT,
    source_niche TEXT NOT NULL DEFAULT '',
    source_sub_niches TEXT NOT NULL DEFAULT '[]',
    method       TEXT NOT NULL DEFAULT '',
    updated_at   TEXT NOT NULL DEFAULT ''
);
"""


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _connect(path: Path) -> sqlite3.Connection:
    connection = sqlite3.connect(path)
    connection.row_factory = sqlite3.Row
    return connection


def _has_table(db: sqlite3.Connection, name: str) -> bool:
    return db.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?", (name,)).fetchone() is not None


def seed_hash(seed_path: Path | None = None) -> str:
    data = Path(seed_path or nt.SEED_PATH).read_bytes()
    extra = json.dumps(nt.SUB_ALIASES, sort_keys=True).encode()
    return hashlib.sha256(data + extra).hexdigest()


def seed(db: sqlite3.Connection, seed_path: Path | None = None, force: bool = False) -> dict:
    """Upsert the taxonomy by slug. Returns counts {'niches', 'sub_niches', 'aliases', 'skipped'}."""
    db.executescript(SCHEMA)
    digest = seed_hash(seed_path)
    row = db.execute("SELECT value FROM taxonomy_meta WHERE key = 'seed_hash'").fetchone()
    filled = db.execute("SELECT COUNT(*) FROM niches").fetchone()[0] > 0
    if not force and filled and row and row["value"] == digest:
        return {"niches": 0, "sub_niches": 0, "aliases": 0, "skipped": True}
    niches, subs, aliases = nt.seed_rows(nt.load_seed(seed_path))
    now = _now()
    db.executemany(
        "INSERT INTO niches (slug, name, icon, sort_order, updated_at) VALUES (:slug, :name, :icon, :sort_order, "
        f"'{now}') ON CONFLICT(slug) DO UPDATE SET name = excluded.name, icon = excluded.icon, "
        "sort_order = excluded.sort_order, updated_at = excluded.updated_at", niches)
    db.executemany(
        "INSERT INTO sub_niches (slug, niche_slug, name, icon, sort_order, updated_at) VALUES (:slug, :niche_slug, "
        f":name, :icon, :sort_order, '{now}') ON CONFLICT(slug) DO UPDATE SET niche_slug = excluded.niche_slug, "
        "name = excluded.name, icon = excluded.icon, sort_order = excluded.sort_order, updated_at = excluded.updated_at",
        subs)
    db.executemany(
        "INSERT INTO niche_aliases (kind, alias, slug, source) VALUES (:kind, :alias, :slug, :source) "
        "ON CONFLICT(kind, alias) DO UPDATE SET slug = excluded.slug, source = excluded.source", aliases)
    db.execute("INSERT INTO taxonomy_meta (key, value) VALUES ('seed_hash', ?) "
               "ON CONFLICT(key) DO UPDATE SET value = excluded.value", (digest,))
    # a changed taxonomy can change mappings: recompute every link on the next sync
    db.execute("INSERT INTO taxonomy_meta (key, value) VALUES ('links_hash', '') "
               "ON CONFLICT(key) DO UPDATE SET value = ''")
    return {"niches": len(niches), "sub_niches": len(subs), "aliases": len(aliases), "skipped": False}


def load_groups(path: Path) -> tuple[nt.NicheGroup, ...]:
    """Taxonomy from the database at ``path`` (seeded first when needed)."""
    with _connect(path) as db:
        seed(db)
        return _groups(db)


def _groups(db: sqlite3.Connection) -> tuple[nt.NicheGroup, ...]:
    niches = db.execute("SELECT slug, name, icon FROM niches ORDER BY sort_order, id").fetchall()
    subs = db.execute("SELECT s.slug, s.name, s.icon, s.niche_slug FROM sub_niches s "
                      "JOIN niches n ON n.slug = s.niche_slug ORDER BY n.sort_order, s.sort_order, s.id").fetchall()
    aliases = db.execute("SELECT kind, alias, slug FROM niche_aliases ORDER BY rowid").fetchall()
    return nt.groups_from_rows(niches, subs, aliases)


def _subs_json(raw: str) -> list[str]:
    try:
        value = json.loads(raw or "[]")
    except ValueError:
        return []
    return [str(item) for item in value] if isinstance(value, list) else []


def sync_creator_links(db: sqlite3.Connection, force: bool = False) -> dict:
    """Create / refresh creator niche links. Returns {'creators', 'updated', 'matched', 'unmatched', 'sub_links'}."""
    stats = {"creators": 0, "updated": 0, "matched": 0, "unmatched": 0, "sub_links": 0, "removed": 0}
    if not _has_table(db, "creators"):
        return stats
    db.executescript(SCHEMA)
    groups = _groups(db)
    rows = db.execute("SELECT id, niche, sub_niches FROM creators").fetchall()
    links = {row["creator_id"]: row for row in db.execute(
        "SELECT creator_id, niche_slug, source_niche, source_sub_niches FROM creator_niche_links")}
    now = _now()
    ids = set()
    for row in rows:
        ids.add(row["id"])
        stats["creators"] += 1
        subs = _subs_json(row["sub_niches"])
        source_subs = json.dumps(subs)
        link = links.get(row["id"])
        if not force and link is not None and link["source_niche"] == (row["niche"] or "") \
                and link["source_sub_niches"] == source_subs:
            stats["matched" if link["niche_slug"] else "unmatched"] += 1
            continue
        slug, method = nt.resolve_niche(row["niche"] or "", subs, groups)
        db.execute(
            "INSERT INTO creator_niche_links (creator_id, niche_slug, source_niche, source_sub_niches, method, "
            "updated_at) VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT(creator_id) DO UPDATE SET niche_slug = excluded.niche_slug,"
            " source_niche = excluded.source_niche, source_sub_niches = excluded.source_sub_niches, "
            "method = excluded.method, updated_at = excluded.updated_at",
            (row["id"], slug, row["niche"] or "", source_subs, method, now))
        db.execute("DELETE FROM creator_sub_niche_links WHERE creator_id = ?", (row["id"],))
        for text in subs:
            sub_slug = nt.resolve_sub_slug(text, groups)
            if sub_slug:
                db.execute("INSERT OR IGNORE INTO creator_sub_niche_links (creator_id, sub_niche_slug, source_text) "
                           "VALUES (?, ?, ?)", (row["id"], sub_slug, text))
        stats["updated"] += 1
        stats["matched" if slug else "unmatched"] += 1
    stale = [creator_id for creator_id in links if creator_id not in ids]
    for creator_id in stale:
        db.execute("DELETE FROM creator_niche_links WHERE creator_id = ?", (creator_id,))
        db.execute("DELETE FROM creator_sub_niche_links WHERE creator_id = ?", (creator_id,))
    stats["removed"] = len(stale)
    db.execute("DELETE FROM creator_sub_niche_links WHERE creator_id NOT IN (SELECT id FROM creators)")
    stats["sub_links"] = db.execute("SELECT COUNT(*) FROM creator_sub_niche_links").fetchone()[0]
    return stats


def _creator_subs_by_username(db: sqlite3.Connection) -> dict[str, list[str]]:
    if not _has_table(db, "creators"):
        return {}
    out: dict[str, list[str]] = {}
    for row in db.execute("SELECT username_key, sub_niches FROM creators ORDER BY id"):
        out.setdefault(row["username_key"], _subs_json(row["sub_niches"]))
    return out


def sync_video_links(db: sqlite3.Connection, force: bool = False) -> dict:
    """Create / refresh saved-video niche links (video niche text + its creator's sub-niches, same rules)."""
    stats = {"videos": 0, "updated": 0, "matched": 0, "unmatched": 0, "removed": 0}
    if not _has_table(db, "videos"):
        return stats
    columns = {row["name"] for row in db.execute("PRAGMA table_info(videos)")}
    if "niche" not in columns:
        return stats
    db.executescript(SCHEMA)
    groups = _groups(db)
    creator_subs = _creator_subs_by_username(db)
    links = {row["video_id"]: row for row in db.execute(
        "SELECT video_id, niche_slug, source_niche, source_sub_niches FROM video_niche_links")}
    now = _now()
    ids = set()
    for row in db.execute("SELECT id, niche, creator_username FROM videos").fetchall():
        ids.add(row["id"])
        stats["videos"] += 1
        subs = creator_subs.get((row["creator_username"] or "").strip().lstrip("@").strip().lower(), [])
        source_subs = json.dumps(subs)
        link = links.get(row["id"])
        if not force and link is not None and link["source_niche"] == (row["niche"] or "") \
                and link["source_sub_niches"] == source_subs:
            stats["matched" if link["niche_slug"] else "unmatched"] += 1
            continue
        slug, method = nt.resolve_niche(row["niche"] or "", subs, groups)
        db.execute(
            "INSERT INTO video_niche_links (video_id, niche_slug, source_niche, source_sub_niches, method, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT(video_id) DO UPDATE SET niche_slug = excluded.niche_slug, "
            "source_niche = excluded.source_niche, source_sub_niches = excluded.source_sub_niches, "
            "method = excluded.method, updated_at = excluded.updated_at",
            (row["id"], slug, row["niche"] or "", source_subs, method, now))
        stats["updated"] += 1
        stats["matched" if slug else "unmatched"] += 1
    stale = [video_id for video_id in links if video_id not in ids]
    for video_id in stale:
        db.execute("DELETE FROM video_niche_links WHERE video_id = ?", (video_id,))
    stats["removed"] = len(stale)
    return stats


def _links_force(db: sqlite3.Connection) -> bool:
    """True once after the seed changed (mapping rules / taxonomy may give other results)."""
    row = db.execute("SELECT value FROM taxonomy_meta WHERE key = 'links_hash'").fetchone()
    return not row or row["value"] != seed_hash()


def _mark_links(db: sqlite3.Connection) -> None:
    db.execute("INSERT INTO taxonomy_meta (key, value) VALUES ('links_hash', ?) "
               "ON CONFLICT(key) DO UPDATE SET value = excluded.value", (seed_hash(),))


def ensure(path: Path) -> dict:
    """Seed + migrate the database at ``path`` (idempotent). Called whenever the app opens a store."""
    with _connect(path) as db:
        seeded = seed(db)
        force = _links_force(db)
        creators = sync_creator_links(db, force=force)
        videos = sync_video_links(db, force=force)
        _mark_links(db)
    nt.invalidate_cache()
    return {"seed": seeded, "creators": creators, "videos": videos}


def creator_links(path: Path) -> dict[int, tuple[str, tuple[str, ...]]]:
    """creator id -> (niche slug or "" when unmatched, sub-niche slugs in the creator's order). Syncs first."""
    with _connect(path) as db:
        seed(db)
        sync_creator_links(db)
        main = {row["creator_id"]: (row["niche_slug"] or "", row["source_sub_niches"]) for row in db.execute(
            "SELECT creator_id, niche_slug, source_sub_niches FROM creator_niche_links")}
        subs: dict[int, list[str]] = {}
        for row in db.execute("SELECT creator_id, sub_niche_slug, source_text FROM creator_sub_niche_links"):
            subs.setdefault(row["creator_id"], []).append((row["source_text"], row["sub_niche_slug"]))
    out = {}
    for creator_id, (slug, source_subs) in main.items():
        order = {text: index for index, text in enumerate(_subs_json(source_subs))}
        ordered = sorted(subs.get(creator_id, []), key=lambda item: order.get(item[0], 1_000))
        out[creator_id] = (slug, tuple(dict.fromkeys(sub_slug for _text, sub_slug in ordered)))
    return out


def video_links(path: Path) -> dict[int, str]:
    """saved video id -> niche slug ("" = unmatched). Syncs first."""
    with _connect(path) as db:
        seed(db)
        sync_video_links(db)
        return {row["video_id"]: row["niche_slug"] or "" for row in db.execute(
            "SELECT video_id, niche_slug FROM video_niche_links")}


def counts(path: Path) -> dict:
    """Table counts (used by tests and the migration report)."""
    with _connect(path) as db:
        out = {}
        for table in ("niches", "sub_niches", "niche_aliases", "creator_niche_links", "creator_sub_niche_links",
                      "video_niche_links", "creators", "videos"):
            out[table] = db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] if _has_table(db, table) else None
        if _has_table(db, "creator_niche_links"):
            out["creators_unmatched"] = db.execute(
                "SELECT COUNT(*) FROM creator_niche_links WHERE niche_slug IS NULL").fetchone()[0]
        if _has_table(db, "video_niche_links"):
            out["videos_unmatched"] = db.execute(
                "SELECT COUNT(*) FROM video_niche_links WHERE niche_slug IS NULL").fetchone()[0]
    return out
