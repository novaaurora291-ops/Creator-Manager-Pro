
"""My Assets > Add Asset > Auto Import: link parsing, background fetch + Gemini analysis, saving to library_store.

Pure parts (no Qt, no network) are easy to test:
- `parse_asset_lines(text, exists)`: one URL per line -> `AssetLine`s (platform auto-detected, invalid lines and
  duplicates flagged: repeated in the list, or already in My Assets).
- `summary_text(lines)`: "3 valid links detected • Auto-detect platform" (+ duplicates / invalid counts).
- `AssetFetchJob`: fetch the profile (name, handle, followers, avatar) with the same fetchers as bulk Add Creator
  (`platform_profiles.fetch_profile`), save the avatar locally, then (optional) Gemini suggests niche + country
  with the same analysis path (`creator_analysis.analyze_creator`). Gemini failures never fail the row: niche /
  country stay "Unknown".
- `record_from_row` / `record_from_values` / `asset_from_record`: the bridge between the dialog / page `Asset` model
  and `library_store.AssetRecord` (the table Reports and Excel Sync use).
`AssetImportRunner` (QObject) runs jobs on its own QThreadPool so the dialog never blocks.
"""

import random
import threading
import time
from dataclasses import dataclass, replace
from datetime import datetime
from pathlib import Path
from typing import Callable

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal

from app.services.import_links import LinkError, ParsedLink, detect_link
from app.services.platform_profiles import CreatorProfile, ProfileFetchError, download_picture, format_count

UNKNOWN = "Unknown"

# row states
QUEUED, FETCHING, ANALYZING, READY, DUPLICATE, FAILED, INVALID = (
    "queued", "fetching", "analyzing", "ready", "duplicate", "failed", "invalid")
IN_FLIGHT = (FETCHING, ANALYZING)

PAGE_TYPE_BY_PLATFORM = {"YouTube": "Channel", "Facebook": "Page", "Instagram": "Profile", "TikTok": "Profile"}
STORE_TYPE_BY_PLATFORM = {"YouTube": "YouTube Channel", "Instagram": "Instagram", "TikTok": "TikTok",
                          "Facebook": "Facebook Page"}  # = excel_sync.PLATFORM_TO_TYPE (Excel template values)
PAGE_TO_STORE_MONETIZATION = {"Monetized": "Monetized", "Non-Monetized": "Not Monetized", "Pending": "Not Monetized"}
STORE_TO_PAGE_MONETIZATION = {"Monetized": "Monetized", "Not Monetized": "Non-Monetized", "Suspended": "Non-Monetized"}
STORE_ID_OFFSET = 10_000  # page identifiers of saved assets (demo rows use 1..n)


# ---------------------------------------------------------------------------------------------- parsing
@dataclass
class AssetLine:
    raw: str
    link: ParsedLink | None = None
    error: str = ""
    duplicate: str = ""  # "" | reason ("Duplicate link in this list" / "Already in My Assets")

    @property
    def key(self) -> tuple[str, str]:
        return self.link.key if self.link else ("invalid", self.raw.strip().lower())


def parse_asset_lines(text: str, exists: Callable[[ParsedLink], bool] | None = None) -> list[AssetLine]:
    """One URL per line (blank lines ignored). `exists(link)` -> True when the asset is already in My Assets."""
    lines: list[AssetLine] = []
    seen: set[tuple[str, str]] = set()
    for raw in (text or "").splitlines():
        raw = raw.strip()
        if not raw:
            continue
        try:
            link = detect_link(raw)
        except LinkError as error:
            lines.append(AssetLine(raw, None, str(error)))
            continue
        line = AssetLine(raw, link)
        if link.key in seen:
            line.duplicate = "Duplicate link in this list"
        elif exists is not None and exists(link):
            line.duplicate = "Already in My Assets"
        seen.add(link.key)
        lines.append(line)
    return lines


def summary_text(lines: list[AssetLine]) -> str:
    valid = sum(1 for line in lines if line.link and not line.duplicate)
    duplicates = sum(1 for line in lines if line.link and line.duplicate)
    invalid = sum(1 for line in lines if line.link is None)
    parts = [f"{valid} valid link{'s' if valid != 1 else ''} detected"]
    if duplicates:
        parts.append(f"{duplicates} duplicate{'s' if duplicates != 1 else ''}")
    if invalid:
        parts.append(f"{invalid} invalid")
    parts.append("Auto-detect platform")
    return " • ".join(parts)


def normalize_handle(text: str) -> str:
    return (text or "").strip().lstrip("@").replace(" ", "").lower()


def link_matches(link: ParsedLink, platform: str, handle: str, url: str = "") -> bool:
    """True when a saved asset (platform label, handle, url) is the same profile as `link`."""
    if platform != link.platform_label:
        return False
    if url and url.rstrip("/").lower() == link.url.rstrip("/").lower():
        return True
    wanted = {normalize_handle(link.store_username), normalize_handle(link.handle.split("/")[-1])}
    return bool(handle) and normalize_handle(handle) in wanted


# ---------------------------------------------------------------------------------------------- row model
@dataclass
class AssetRow:
    id: int
    raw: str
    link: ParsedLink | None = None
    status: str = QUEUED
    error: str = ""  # failure / duplicate / invalid reason (status tooltip)
    note: str = ""  # non-fatal note (e.g. Gemini unavailable)
    name: str = ""
    handle: str = ""
    platform: str = ""  # label: Instagram / TikTok / YouTube / Facebook
    followers: int | None = None
    followers_text: str = ""
    niche: str = ""
    country: str = ""
    avatar_path: str = ""
    profile_url: str = ""
    edited: bool = False
    analyzed: bool = False

    @property
    def key(self) -> tuple[str, str]:
        return self.link.key if self.link else ("invalid", self.raw.strip().lower())

    @property
    def display_name(self) -> str:
        return self.name or (self.handle.lstrip("@") if self.handle else self.raw)

    @property
    def display_handle(self) -> str:
        if self.handle:
            return "@" + self.handle.lstrip("@")
        return self.link.display_handle if self.link else ""

    @property
    def followers_display(self) -> str:
        if self.followers_text:
            return self.followers_text
        return format_count(self.followers) if self.followers is not None else UNKNOWN

    @property
    def niche_display(self) -> str:
        return self.niche or UNKNOWN

    @property
    def country_display(self) -> str:
        return self.country or UNKNOWN


def row_from_line(row_id: int, line: AssetLine) -> AssetRow:
    row = AssetRow(row_id, line.raw, line.link)
    if line.link is None:
        row.status, row.error = INVALID, line.error or "Not a profile, page or channel link"
        return row
    row.platform = line.link.platform_label
    row.handle = line.link.display_handle.lstrip("@") if line.link.platform != "facebook" else line.link.store_username
    row.profile_url = line.link.url
    if line.duplicate:
        row.status, row.error = DUPLICATE, line.duplicate
    return row


def initials(name: str) -> str:
    words = [word for word in (name or "").replace("&", " ").replace("_", " ").replace(".", " ").split() if word]
    text = "".join(word[0] for word in words[:2]).upper()
    return text or "?"


# ---------------------------------------------------------------------------------------------- services
def asset_photos_dir() -> Path:
    from app.storage.creator_store import data_dir

    path = data_dir() / "asset_photos"
    path.mkdir(parents=True, exist_ok=True)
    return path


@dataclass
class AssetServices:
    """Everything a job needs from the outside world; tests swap in fakes."""

    fetch: Callable[[ParsedLink], CreatorProfile] | None = None
    analyze: Callable | None = None  # (bio, captions, username, audio_hints) -> CreatorAnalysis
    backend_ready: Callable[[], bool] | None = None
    web_mode: Callable[[], bool] | None = None
    photos_dir: Callable[[], Path] = asset_photos_dir
    download: Callable[[str, str], bytes] = download_picture
    sleep: Callable[[float], None] = time.sleep


def default_services() -> AssetServices:
    from app import gemini_config
    from app.services.creator_analysis import analyze_creator
    from app.services.platform_profiles import fetch_profile

    return AssetServices(
        fetch=fetch_profile,
        analyze=lambda bio, captions, username, hints: analyze_creator(bio, captions, username, audio_hints=hints),
        backend_ready=gemini_config.backend_ready,
        web_mode=lambda: gemini_config.preferred_mode() == gemini_config.MODE_WEB,
    )


class Cancelled(Exception):
    pass


class AssetFetchJob:
    """Blocking (worker thread): fetch -> avatar -> optional Gemini. `report(changes)` sends progress."""

    def __init__(self, link: ParsedLink, gemini: bool, services: AssetServices, cancel: threading.Event,
                 report: Callable[[dict], None]):
        self.link, self.gemini, self.services, self.cancel, self.report = link, gemini, services, cancel, report

    def _check(self) -> None:
        if self.cancel.is_set():
            raise Cancelled()

    def run(self) -> dict:
        try:
            return self._run()
        except Cancelled:
            return {"status": QUEUED, "error": "", "cancelled": True}
        except ProfileFetchError as error:
            return {"status": FAILED, "error": str(error) or "Could not fetch this profile"}
        except Exception as error:  # never let a worker die silently
            return {"status": FAILED, "error": f"Unexpected error: {str(error)[:160]}"}

    def _fetch(self) -> CreatorProfile:
        fetch = self.services.fetch
        if fetch is None:
            raise ProfileFetchError("No profile fetcher available.")
        for attempt in (1, 2):
            self._check()
            try:
                return fetch(self.link)
            except ProfileFetchError as error:
                if not error.retryable or attempt == 2:
                    raise
                self.report({"status": FETCHING, "error": f"{error} — retrying…"})
                self.services.sleep(3 + random.uniform(0, 2))
        raise ProfileFetchError("Could not fetch this profile")  # pragma: no cover

    def _save_avatar(self, profile: CreatorProfile) -> str:
        data = profile.picture_bytes
        if not data and profile.avatar_url:
            referer = {"instagram": "https://www.instagram.com/", "tiktok": "https://www.tiktok.com/",
                       "youtube": "https://www.youtube.com/", "facebook": "https://www.facebook.com/"}.get(
                profile.platform, "")
            try:
                data = self.services.download(profile.avatar_url, referer)
            except ProfileFetchError:
                data = b""
        if not data:
            return ""
        safe = "".join(ch for ch in (profile.handle or self.link.store_username or "asset")
                       if ch.isalnum() or ch in "._-")[:60] or "asset"
        target = Path(self.services.photos_dir()) / f"{self.link.platform}_{safe}_{datetime.now():%Y%m%d%H%M%S%f}.jpg"
        try:
            target.write_bytes(data)
        except OSError:
            return ""
        return str(target)

    def _run(self) -> dict:
        self.report({"status": FETCHING, "error": ""})
        profile = self._fetch()
        self._check()
        handle = profile.handle or self.link.store_username
        if self.link.platform == "youtube" and handle.startswith("UC") and self.link.handle.startswith("@"):
            handle = self.link.store_username
        base = {
            "name": profile.display_name or "",
            "handle": handle.lstrip("@"),
            "followers": profile.followers,
            "followers_text": profile.followers_text or format_count(profile.followers),
            "profile_url": profile.profile_url or self.link.url,
            "avatar_path": self._save_avatar(profile),
        }
        self.report({**base, "status": ANALYZING if self.gemini else FETCHING})
        niche, country, note, analyzed = "", "", "", False
        if self.gemini:
            niche, country, note, analyzed = self._analyze(profile)
        return {**base, "status": READY, "niche": niche, "country": country, "note": note, "error": "",
                "analyzed": analyzed}

    def _analyze(self, profile: CreatorProfile) -> tuple[str, str, str, bool]:
        services = self.services
        if services.analyze is None or (services.backend_ready is not None and not services.backend_ready()):
            return "", "", "Gemini isn't connected (Settings > Platform Accounts) — niche / country left Unknown", False
        if not profile.bio.strip() and not any(caption.strip() for caption in profile.captions):
            return "", "", "No bio or posts to analyze — niche / country left Unknown", False
        from app.services.creator_analysis import AnalysisError
        from app.services.import_queue import API_ANALYSIS_SLOTS, WEB_ANALYSIS_LOCK

        slots = WEB_ANALYSIS_LOCK if services.web_mode and services.web_mode() else API_ANALYSIS_SLOTS
        last = ""
        for attempt in (1, 2):
            while not slots.acquire(timeout=0.5):
                self._check()
            try:
                self._check()
                self.report({"status": ANALYZING})
                analysis = services.analyze(profile.bio, profile.captions, profile.handle, profile.audio_hints)
                country = analysis.country if analysis.country and analysis.country != UNKNOWN else ""
                return analysis.main_niche or "", country, "", True
            except AnalysisError as error:
                last = str(error)
                transient = any(word in last.lower() for word in ("busy", "in time", "reach", "unreadable", "unexpected"))
                if not transient or attempt == 2:
                    break
            finally:
                slots.release()
            services.sleep(4 + random.uniform(0, 2))
        return "", "", f"Gemini analysis failed: {last} — niche / country left Unknown", False


# ---------------------------------------------------------------------------------------------- Qt runner
class _Emitter(QObject):
    update = Signal(int, int, dict)  # generation, row id, changes
    done = Signal(int, int, dict)


class _Task(QRunnable):
    def __init__(self, generation: int, row_id: int, job: AssetFetchJob, emitter: _Emitter):
        super().__init__()
        self.setAutoDelete(True)
        self.generation, self.row_id, self.job, self.emitter = generation, row_id, job, emitter

    def run(self) -> None:
        result = self.job.run()
        self.emitter.done.emit(self.generation, self.row_id, result)


_POOL: QThreadPool | None = None


def _shared_pool(workers: int) -> QThreadPool:
    """One app-wide pool, never owned by a dialog: closing the dialog must not wait for a slow fetch."""
    global _POOL
    if _POOL is None:
        _POOL = QThreadPool()
        _POOL.setMaxThreadCount(max(1, workers))
    return _POOL


class AssetImportRunner(QObject):
    """Owns the dialog rows and runs fetch jobs on a shared QThreadPool (3 workers)."""

    rowChanged = Signal(int)
    rowsChanged = Signal()

    def __init__(self, services: AssetServices | None = None, workers: int = 3, parent: QObject | None = None):
        super().__init__(parent)
        self.services = services or default_services()
        self.rows: list[AssetRow] = []
        self.pool = _shared_pool(workers)
        self._emitter = _Emitter()  # no parent: running tasks keep it alive after the dialog is gone
        self._emitter.update.connect(self._on_update)
        self._emitter.done.connect(self._on_done)
        self._cancels: dict[int, threading.Event] = {}
        self._generation = 0
        self._next_id = 1
        self._kept_photos: set[str] = set()

    # ----- rows
    def row(self, row_id: int) -> AssetRow | None:
        return next((row for row in self.rows if row.id == row_id), None)

    def sync_lines(self, lines: list[AssetLine]) -> bool:
        """Make the rows match the parsed lines (same order). Existing rows keep their state. True if changed."""
        pool: dict[tuple, list[AssetRow]] = {}
        for row in self.rows:
            pool.setdefault((row.key, row.status == DUPLICATE), []).append(row)
        new_rows: list[AssetRow] = []
        for line in lines:
            candidates = pool.get((line.key, bool(line.duplicate)), [])
            if candidates:
                row = candidates.pop(0)
                if line.duplicate and row.error != line.duplicate:
                    row.error = line.duplicate
                new_rows.append(row)
                continue
            new_rows.append(row_from_line(self._next_id, line))
            self._next_id += 1
        removed = [row for row in self.rows if row not in new_rows]
        changed = bool(removed) or [row.id for row in new_rows] != [row.id for row in self.rows]
        for row in removed:
            self._drop(row)
        self.rows = new_rows
        if changed:
            self.rowsChanged.emit()
        return changed

    def remove_row(self, row_id: int) -> None:
        row = self.row(row_id)
        if row is None:
            return
        self._drop(row)
        self.rows.remove(row)
        self.rowsChanged.emit()

    def clear(self) -> None:
        for row in list(self.rows):
            self._drop(row)
        self.rows = []
        self.rowsChanged.emit()

    def _drop(self, row: AssetRow) -> None:
        cancel = self._cancels.pop(row.id, None)
        if cancel is not None:
            cancel.set()
        self._discard_photo(row.avatar_path)

    def _discard_photo(self, path: str) -> None:
        if path and path not in self._kept_photos:
            try:
                Path(path).unlink(missing_ok=True)
            except OSError:
                pass

    def update_row(self, row_id: int, **changes) -> None:
        row = self.row(row_id)
        if row is None:
            return
        for key, value in changes.items():
            setattr(row, key, value)
        self.rowChanged.emit(row_id)

    # ----- jobs
    def busy(self) -> bool:
        return any(row.status in IN_FLIGHT for row in self.rows)

    def start(self, gemini: bool, retry_failed: bool = False) -> int:
        """Start fetching every queued (and, with retry_failed, failed) row. Returns how many started."""
        started = 0
        for row in self.rows:
            if row.link is None or row.id in self._cancels:
                continue
            if row.status == QUEUED or (retry_failed and row.status == FAILED):
                self._start_row(row, gemini)
                started += 1
        return started

    def _start_row(self, row: AssetRow, gemini: bool) -> None:
        cancel = threading.Event()
        self._cancels[row.id] = cancel
        row.status, row.error, row.note = FETCHING, "", ""
        self.rowChanged.emit(row.id)
        generation, row_id = self._generation, row.id

        def report(changes: dict, _gen=generation, _rid=row_id) -> None:
            self._emitter.update.emit(_gen, _rid, dict(changes))

        job = AssetFetchJob(row.link, gemini, self.services, cancel, report)
        self.pool.start(_Task(generation, row.id, job, self._emitter))

    def _apply(self, row: AssetRow, changes: dict) -> None:
        for key, value in changes.items():
            if key == "avatar_path" and value != row.avatar_path:
                self._discard_photo(row.avatar_path)
            if row.edited and key in ("name", "handle", "followers", "followers_text", "niche", "country"):
                if getattr(row, key):
                    continue  # keep what the user typed
            if hasattr(row, key):
                setattr(row, key, value)

    def _on_update(self, generation: int, row_id: int, changes: dict) -> None:
        row = self.row(row_id)
        if row is None or generation != self._generation or row_id not in self._cancels:
            return
        self._apply(row, changes)
        self.rowChanged.emit(row_id)

    def _on_done(self, generation: int, row_id: int, result: dict) -> None:
        row = self.row(row_id)
        cancel = self._cancels.get(row_id)
        if row is None or cancel is None or cancel.is_set() or generation != self._generation:
            path = result.get("avatar_path") or ""
            if path and (row is None or row.avatar_path != path):
                self._discard_photo(path)
            return
        self._cancels.pop(row_id, None)
        result = {key: value for key, value in result.items() if key != "cancelled"}
        self._apply(row, result)
        self.rowChanged.emit(row_id)

    def ready_rows(self) -> list[AssetRow]:
        return [row for row in self.rows if row.status == READY]

    def keep_photo(self, path: str) -> None:
        if path:
            self._kept_photos.add(path)

    def shutdown(self, wait_ms: int = 0) -> None:
        """Cancel running jobs; unsaved avatars are deleted."""
        self._generation += 1
        for cancel in self._cancels.values():
            cancel.set()
        self._cancels.clear()
        for row in self.rows:
            self._discard_photo(row.avatar_path)
        if wait_ms:
            self.pool.waitForDone(wait_ms)


# ---------------------------------------------------------------------------------------------- library bridge
def record_from_row(row: AssetRow):
    """AssetRecord for a Ready row (same fields the Manual Add form saves; unknown niche/country stay empty)."""
    from app.storage.library_store import AssetRecord

    platform = row.platform
    return AssetRecord(
        name=row.display_name,
        platform=platform,
        followers=int(row.followers or 0),
        monetization_status="Not Monetized",
        monthly_earnings=0.0,
        url=row.profile_url or (row.link.url if row.link else ""),
        asset_type=STORE_TYPE_BY_PLATFORM.get(platform, platform),
        handle=row.display_handle if platform != "Facebook" else (row.handle or row.display_handle),
        niche="" if row.niche in ("", UNKNOWN) else row.niche,
        country="" if row.country in ("", UNKNOWN) else row.country,
        status="Active",
        avatar_path=row.avatar_path if row.avatar_path and Path(row.avatar_path).is_file() else "",
        page_type=PAGE_TYPE_BY_PLATFORM.get(platform, "Profile"),
        page_monetization="Non-Monetized",
        notes="Added with Auto Import" + (f" ({row.note})" if row.note else ""),
        youtube_channel_id=_channel_id_from(row) if platform == "YouTube" else "",
    )


def _channel_id_from(row: AssetRow) -> str:
    from app.services.youtube_sync import extract_channel_id

    for text in (row.profile_url, row.link.url if row.link else ""):
        found = extract_channel_id(text or "")
        if found:
            return found
    return ""


def record_from_values(values: dict, existing=None):
    """AssetRecord from the Manual Add / Edit form values (`AssetForm.values()`)."""
    from app.storage.library_store import AssetRecord

    platform = values.get("platform", "")
    page_monetization = values.get("monetization", "Non-Monetized")
    handle = values.get("handle", "")
    data = dict(
        name=values.get("name", ""),
        platform=platform,
        followers=int(values.get("followers") or 0),
        monetization_status=PAGE_TO_STORE_MONETIZATION.get(page_monetization, "Not Monetized"),
        monthly_earnings=float(values.get("avg_earnings") or 0),
        asset_type=STORE_TYPE_BY_PLATFORM.get(platform, platform),
        linked_creators=", ".join(values.get("creators") or ()),
        notes=values.get("notes", ""),
        handle=handle,
        niche="" if values.get("niche") in (None, UNKNOWN) else values.get("niche", ""),
        country="" if values.get("country") in (None, UNKNOWN) else values.get("country", ""),
        email=values.get("email", ""),
        status=values.get("status", "Active"),
        page_type=values.get("asset_type", ""),
        page_monetization=page_monetization,
    )
    if "youtube_channel_id" in values:
        data["youtube_channel_id"] = values.get("youtube_channel_id") or ""
    if existing is not None:
        return replace(existing, **data)
    url = _profile_url(platform, handle)
    return AssetRecord(url=url, **data)


def _profile_url(platform: str, handle: str) -> str:
    slug = handle.lstrip("@").replace(" ", "").lower()
    if not slug:
        return ""
    return {
        "Instagram": f"https://www.instagram.com/{slug}/",
        "Facebook": f"https://www.facebook.com/{slug}",
        "YouTube": f"https://www.youtube.com/@{slug}",
        "TikTok": f"https://www.tiktok.com/@{slug}",
    }.get(platform, "")


def _created_label(created_at: str) -> str:
    try:
        return datetime.fromisoformat(created_at).strftime("%d %b %Y")
    except (TypeError, ValueError):
        return created_at or "—"


def asset_from_record(record):
    """Page `Asset` for a saved library_store row."""
    from app.data.asset_data import ASSET_PLATFORMS, ASSET_STATUSES, ASSET_TYPES, Asset

    platform = record.platform if record.platform in ASSET_PLATFORMS else (record.platform or "")   # v1.39.0: no guess
    monetization = STORE_TO_PAGE_MONETIZATION.get(record.monetization_status, "Non-Monetized")
    if record.page_monetization and PAGE_TO_STORE_MONETIZATION.get(record.page_monetization) == record.monetization_status:
        monetization = record.page_monetization  # keeps "Pending" (no store status) unless Excel changed it
    page_type = record.page_type if record.page_type in ASSET_TYPES else PAGE_TYPE_BY_PLATFORM.get(platform, "Profile")
    status = record.status if record.status in ASSET_STATUSES else "Active"
    handle = record.handle
    if not handle and record.url:
        handle = "@" + record.url.rstrip("/").rsplit("/", 1)[-1].lstrip("@")
    creators = tuple(part.strip() for part in (record.linked_creators or "").split(",") if part.strip())
    identifier = STORE_ID_OFFSET + int(record.id or 0)
    return Asset(
        identifier=identifier,
        name=record.name or handle or "Untitled asset",
        handle=handle or "—",
        platform=platform,
        asset_type=page_type,
        monetization=monetization,
        followers=int(record.followers or 0),
        avg_earnings=int(round(record.monthly_earnings or 0)) if monetization == "Monetized" else 0,
        creators=creators,
        status=status,
        niche=record.niche or UNKNOWN,
        country=record.country or UNKNOWN,
        created=_created_label(record.created_at),
        email=record.email,
        notes=record.notes,
        performance=(0, 0, 0, 0, 0, 0),
        color=identifier % 6,
        store_id=record.id,
        avatar_path=record.avatar_path if record.avatar_path and Path(record.avatar_path).is_file() else "",
        youtube_channel_id=getattr(record, "youtube_channel_id", "") or "",
    )


def save_ready_rows(rows: list[AssetRow], store=None, exists: Callable[[ParsedLink], bool] | None = None):
    """Save only Ready rows. Returns (saved AssetRecords, skipped rows). Rows already saved meanwhile are skipped."""
    from app.storage.library_store import library_store

    store = store or library_store()
    saved, skipped = [], []
    for row in rows:
        if row.status != READY:
            skipped.append(row)
            continue
        if row.link is not None and exists is not None and exists(row.link):
            skipped.append(row)
            continue
        saved.append(store.add_asset(record_from_row(row)))
    return saved, skipped
