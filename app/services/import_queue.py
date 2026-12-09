"""Bulk Import engine: background fetch -> photo -> Gemini analysis -> save, with a persisted queue.

`ImportQueue` (QObject, GUI thread) owns the rows and the state machine:
    idle -> running <-> paused ; running/paused -> stopping -> stopped ; running -> finished
- Pause: in-flight rows finish, no new row starts. Resume: dispatching continues.
- Stop: queued rows become "cancelled"; in-flight rows stop at their next step (nothing half-saved).
  Resume after Stop re-queues the cancelled rows.
- Retry Failed: failed rows go back to "queued" (and the queue starts if it is not running).
Work runs in a private QThreadPool (Parallel workers 1-10). Service limits:
- headless browser fetches (Instagram / TikTok): at most 2 at a time (`platform_profiles.BROWSER_SLOTS`),
- Gemini Web Chat is one Chrome profile: analysis is fully serialized (`ANALYSIS_LOCK`); API mode allows 2,
- rate limits / network errors are retried with backoff + jitter (3 attempts).
Every row change is written to `import_queue` in creators.db, so an unfinished queue resumes after a restart.
"""

import inspect
import random
import threading
import time
from dataclasses import dataclass, replace
from datetime import datetime
from pathlib import Path
from typing import Callable

from PySide6.QtCore import QObject, QRunnable, Qt, QThreadPool, Signal

from app import gemini_config
from app.services.import_links import PLATFORM_LABELS, LinkError, LinkReport, ParsedLink, detect_link
from app.services.platform_profiles import CreatorProfile, ProfileFetchError, download_picture, fetch_profile, format_count
from app.storage import import_queue_store as qs
from app.storage.import_queue_store import ImportQueueStore, ImportRow, ImportSettings

WEB_ANALYSIS_LOCK = threading.BoundedSemaphore(1)
API_ANALYSIS_SLOTS = threading.BoundedSemaphore(2)
FETCH_ATTEMPTS = 3
ANALYSIS_BACKOFF = (12, 30, 60)  # seconds before analysis attempts 2, 3 and 4
RATE_LIMIT_COOLDOWN = 120.0  # v1.17.1: seconds a rate-limited row waits before Retry Failed queues it again


@dataclass
class SkippedLink:
    """v1.17.1: a link add_links() did not turn into a new row (dedup happens before any row is created)."""

    raw: str
    link: ParsedLink | None
    reason: str  # short, shown inline ("Already in the import queue (Fetching…)", "Failed earlier: …")
    row_id: int | None = None  # the existing queue row it matched
    kind: str = ""  # queue | failed | saved | list | invalid


STATUS_WORDS = {
    qs.QUEUED: "Queued", qs.FETCHING: "Fetching…", qs.ANALYZING: "Analyzing…", qs.SAVING: "Saving…",
    qs.READY: "waiting for review", qs.CANCELLED: "stopped",
}


def cooldown_left(row: ImportRow, now: float | None = None) -> float:
    """Seconds until a rate-limited failed row may be retried (0 when it may be retried now)."""
    retry_after = (row.payload or {}).get("retry_after") if row.status == qs.FAILED else None
    if not retry_after:
        return 0.0
    return max(0.0, float(retry_after) - (time.time() if now is None else now))

IDLE, RUNNING, PAUSED, STOPPING, STOPPED, FINISHED = "idle", "running", "paused", "stopping", "stopped", "finished"


class Cancelled(Exception):
    pass


@dataclass
class Services:
    """Everything a row needs from the outside world; tests swap in fakes."""

    fetch: Callable[[ParsedLink], CreatorProfile] = fetch_profile
    analyze: Callable | None = None  # (bio, captions, username, audio_hints) -> CreatorAnalysis
    backend_ready: Callable[[], bool] = gemini_config.backend_ready
    web_mode: Callable[[], bool] = lambda: gemini_config.preferred_mode() == gemini_config.MODE_WEB
    find_existing: Callable | None = None  # (platform_label, username) -> Creator | None
    save: Callable | None = None  # (values: dict, ai: dict | None, existing_id: int | None) -> Creator
    photos_dir: Callable[[], Path] | None = None
    sleep: Callable[[float], None] = time.sleep
    download: Callable[[str, str], bytes] = download_picture
    backoff_scale: float = 1.0  # tests use 0


def default_services() -> Services:
    from app.services.creator_analysis import analyze_creator
    from app.storage.creator_store import creator_store, photos_dir

    def analyze(bio, captions, username, audio_hints, headless: bool = True):
        return analyze_creator(bio, captions, username, audio_hints=audio_hints, headless=headless)

    return Services(
        analyze=analyze,
        find_existing=lambda platform, username: creator_store().find_duplicate(platform, username),
        save=save_creator_values,
        photos_dir=photos_dir,
    )


def save_creator_values(values: dict, ai: dict | None = None, existing_id: int | None = None):
    """Same save path as Add Creator: photo kept in creator_photos, row in creators.db. Returns the saved Creator."""
    from app.data.sample_data import Creator
    from app.storage.creator_store import creator_store, store_local_photo

    store = creator_store()
    values = dict(values)
    if values.get("photo_path"):
        values["photo_path"] = store_local_photo(values["photo_path"], values["platform"], values["username"])
    if existing_id is not None:
        existing = store.get(existing_id)
        if existing is not None:
            keep = {key: value for key, value in values.items() if value not in ("", None, (), [])}
            return store.update(replace(existing, **keep), ai or None)
    creator = Creator(**values, views="0", videos=0, pending=0, avatar=store.count() % 6, joined="")
    return store.add(creator, ai or None)


def _accepts_headless(func) -> bool:
    """True when an analyze callable takes the `headless` keyword (fakes in tests usually don't)."""
    try:
        parameters = inspect.signature(func).parameters
    except (TypeError, ValueError):
        return False
    return "headless" in parameters or any(item.kind == inspect.Parameter.VAR_KEYWORD for item in parameters.values())


# ---------------------------------------------------------------------- row pipeline (worker thread)
class _FetchFailed(Exception):
    def __init__(self, error: ProfileFetchError | None):
        super().__init__(str(error) if error else "Fetch failed")
        self.error = error


class RowJob:
    """Processes one row. `report(changes)` sends intermediate updates; returns the final changes."""

    def __init__(self, row: ImportRow, settings: ImportSettings, services: Services, cancel: threading.Event,
                 report: Callable[[dict], None]):
        self.row, self.settings, self.services, self.cancel, self.report = row, settings, services, cancel, report
        self._photo = ""

    def _check(self) -> None:
        if self.cancel.is_set():
            raise Cancelled()

    def _wait(self, seconds: float) -> None:
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            self._check()
            self.services.sleep(min(0.5, max(0.0, end - time.monotonic())))

    def run(self) -> dict:
        try:
            return self._run()
        except _FetchFailed as failure:
            self._discard_photo()
            kind = failure.error.kind if failure.error else "error"
            return {"status": qs.FAILED, "error": str(failure), "ai_status": "—", "fail_kind": kind}
        except Cancelled:
            self._discard_photo()
            return {"status": qs.CANCELLED, "error": "Stopped before it finished", "ai_status": self._ai_after_cancel()}
        except Exception as error:  # never let a worker die silently
            self._discard_photo()
            return {"status": qs.FAILED, "error": f"Unexpected error: {str(error)[:160]}", "ai_status": "—"}

    def _ai_after_cancel(self) -> str:
        return "queued" if self.row.ai_status in ("queued", "analyzing") else self.row.ai_status

    def _discard_photo(self) -> None:
        if self._photo:
            try:
                Path(self._photo).unlink(missing_ok=True)
            except OSError:
                pass
            self._photo = ""

    def _run(self) -> dict:
        link = detect_link(self.row.url or self.row.raw)
        label = PLATFORM_LABELS[link.platform]
        existing = self.services.find_existing(label, link.store_username) if self.services.find_existing else None
        if existing is not None and self.settings.skip_duplicates:
            return {"status": qs.DUPLICATE, "error": "Already saved in Creators", "ai_status": "—",
                    "creator_id": existing.id, "followers_text": existing.followers}
        self._check()
        self.report({"status": qs.FETCHING, "error": ""})
        profile = self._fetch(link)
        followers_text = profile.followers_text or format_count(profile.followers)
        base = {"followers": profile.followers, "followers_text": followers_text, "display_name": profile.display_name,
                "handle": profile.handle or self.row.handle}
        if self.settings.min_followers > 0:
            if profile.followers is None:
                return {**base, "status": qs.SKIPPED_MIN, "ai_status": "—",
                        "error": "Followers hidden — can't check Minimum followers"}
            if profile.followers < self.settings.min_followers:
                return {**base, "status": qs.SKIPPED_MIN, "ai_status": "—",
                        "error": f"{followers_text} followers < minimum {self.settings.min_followers:,}"}
        self.report(base)
        self._check()
        photo_note = ""
        if self.settings.download_photos:
            photo_note = self._save_photo(profile)
        ai, ai_status, ai_note = self._analyze(profile)
        if ai_status == "failed":
            self._discard_photo()
            return {**base, "status": qs.FAILED, "ai_status": "failed", "error": ai_note}
        self._check()
        values = self._values(profile, ai)
        note = "; ".join(part for part in (photo_note, ai_note) if part)
        result = {**base, "ai_status": ai_status, "niche": values["niche"], "sub_niches": list(values["sub_niches"]),
                  "photo_path": self._photo, "error": note}
        if self.settings.review_before_saving or not self.settings.auto_save:
            photo = self._photo
            self._photo = ""  # kept for the review
            return {**result, "status": qs.READY, "photo_path": photo,
                    "payload": {"values": values, "ai": ai or {}, "existing_id": existing.id if existing else None}}
        self.report({"status": qs.SAVING})
        saved = self.services.save(values, ai or None, existing.id if existing else None)
        photo = saved.photo_path or self._photo
        if self._photo and saved.photo_path and Path(saved.photo_path) != Path(self._photo):
            self._discard_photo()
        self._photo = ""
        return {**result, "status": qs.UPDATED if existing else qs.ADDED, "creator_id": saved.id, "photo_path": photo,
                "payload": {}}

    def _fetch(self, link: ParsedLink) -> CreatorProfile:
        last: ProfileFetchError | None = None
        for attempt in range(1, FETCH_ATTEMPTS + 1):
            self._check()
            try:
                return self.services.fetch(link)
            except ProfileFetchError as error:
                last = error
                if not error.retryable or attempt == FETCH_ATTEMPTS:
                    break
                delay = (4 * attempt + random.uniform(0.5, 3.0)) * self.services.backoff_scale
                self.report({"status": qs.FETCHING, "error": f"{error} — retry {attempt + 1}/{FETCH_ATTEMPTS} in {delay:.0f}s"})
                self._wait(delay)
        raise _FetchFailed(last)

    def _save_photo(self, profile: CreatorProfile) -> str:
        if not self.services.photos_dir:
            return ""
        data = profile.picture_bytes
        if not data and profile.avatar_url:
            referer = {"instagram": "https://www.instagram.com/", "tiktok": "https://www.tiktok.com/",
                       "youtube": "https://www.youtube.com/", "facebook": "https://www.facebook.com/"}[profile.platform]
            try:
                data = self.services.download(profile.avatar_url, referer)
            except ProfileFetchError:
                data = b""
        if not data:
            return "No profile photo available"
        safe = "".join(ch for ch in (profile.handle or "creator") if ch.isalnum() or ch in "._-")[:60] or "creator"
        target = Path(self.services.photos_dir()) / f"{profile.platform}_{safe}_{datetime.now():%Y%m%d%H%M%S%f}.jpg"
        target.write_bytes(data)
        self._photo = str(target)
        return ""

    def _analyze(self, profile: CreatorProfile) -> tuple[dict, str, str]:
        wants = self.settings.detect_niche or self.settings.detect_audio or self.settings.detect_country
        if not self.settings.gemini or not wants or self.services.analyze is None:
            return {}, "off", ""
        if not self.services.backend_ready():
            return {}, "skipped", "Gemini not connected — AI fields left empty"
        if not profile.bio.strip() and not any(caption.strip() for caption in profile.captions):
            return {}, "skipped", "No bio or captions to analyze"
        from app.services.creator_analysis import AnalysisError

        self.report({"status": qs.ANALYZING, "ai_status": "queued"})  # waiting for the Gemini slot
        slots = WEB_ANALYSIS_LOCK if self.services.web_mode() else API_ANALYSIS_SLOTS
        last = ""
        attempts = len(ANALYSIS_BACKOFF) + 1
        for attempt in range(1, attempts + 1):
            while not slots.acquire(timeout=0.5):
                self._check()
            try:
                self._check()
                self.report({"status": qs.ANALYZING, "ai_status": "analyzing"})
                extra = {"headless": self.settings.gemini_headless} if _accepts_headless(self.services.analyze) else {}
                analysis = self.services.analyze(profile.bio, profile.captions, profile.handle, profile.audio_hints, **extra)
                return analysis.to_dict(), "analyzed", ""
            except AnalysisError as error:
                last = str(error)
                lowered = last.lower()
                # Web Chat sometimes answers "Sorry, something went wrong" (-> unreadable): wait and ask again.
                transient = any(word in lowered for word in ("busy", "in time", "quota", "reach", "unreadable", "unexpected"))
                if not transient or attempt == attempts:
                    break
                self.report({"ai_status": "queued", "error": f"Gemini hiccup — retry {attempt + 1}/{attempts} shortly"})
            finally:
                slots.release()
            self._wait(ANALYSIS_BACKOFF[attempt - 1] * self.services.backoff_scale + random.uniform(0.5, 3.0))
        return {}, "failed", f"AI analysis failed: {last}"

    def _values(self, profile: CreatorProfile, ai: dict) -> dict:
        from app.data.sample_data import COUNTRY_UNKNOWN

        niche = ai.get("main_niche", "") if self.settings.detect_niche else ""
        subs = tuple(ai.get("sub_niches") or ()) if self.settings.detect_niche else ()
        audio = tuple(ai.get("audio_types") or ()) if self.settings.detect_audio else ()
        country = (ai.get("country") or COUNTRY_UNKNOWN) if self.settings.detect_country else COUNTRY_UNKNOWN
        language = (ai.get("language") or "") if self.settings.detect_country else ""
        return {
            "username": f"@{profile.handle}",
            "niche": niche,
            "sub_niches": subs,
            "audio_types": audio,
            "platform": PLATFORM_LABELS[profile.platform],
            "country": country,
            "followers": profile.followers_text or format_count(profile.followers),
            "status": "Active",
            "photo_path": self._photo,
            "display_name": profile.display_name,
            "bio": profile.bio,
            "posts": format_count(profile.posts_count) if profile.posts_count is not None else "",
            "language": language,
            "profile_url": profile.profile_url,
            "source": "auto_import",
        }


class _Emitter(QObject):
    update = Signal(int, int, dict)  # run id, row id, changes
    done = Signal(int, int, dict)


class _Task(QRunnable):
    def __init__(self, run_id: int, job: RowJob, emitter: _Emitter):
        super().__init__()
        self.setAutoDelete(True)
        self.run_id, self.job, self.emitter = run_id, job, emitter

    def run(self) -> None:
        result = self.job.run()
        self.emitter.done.emit(self.run_id, self.job.row.id, result)


# ---------------------------------------------------------------------- queue (GUI thread)
class ImportQueue(QObject):
    rowChanged = Signal(int)  # row id
    rowsReset = Signal()
    stateChanged = Signal(str)
    creatorSaved = Signal(object)  # Creator

    def __init__(self, store: ImportQueueStore | None = None, services: Services | None = None, parent=None):
        super().__init__(parent)
        self.store = store or ImportQueueStore()
        self.services = services or default_services()
        self.settings = self.store.load_settings() or ImportSettings()
        self.rows: list[ImportRow] = []
        self.state = IDLE
        self.restored = False
        self.last_retried: list[int] = []
        self.last_added: list[int] = []  # ids of the rows the last add_links() queued
        self.last_skipped: list[SkippedLink] = []
        self.last_retry_wait = 0.0  # seconds until the next rate-limited row may be retried (after retry_failed)
        self.cooldown = RATE_LIMIT_COOLDOWN
        self._active: dict[int, threading.Event] = {}
        self._cancel = threading.Event()
        self._run_id = 0
        self.pool = QThreadPool(self)
        self.pool.setMaxThreadCount(10)
        self._emitter = _Emitter()
        # explicit queued connections: results are always applied on the GUI thread, in emit order
        self._emitter.update.connect(self._on_update, Qt.ConnectionType.QueuedConnection)
        self._emitter.done.connect(self._on_done, Qt.ConnectionType.QueuedConnection)

    # ------------------------------------------------------------ loading
    def restore(self) -> bool:
        """Load the saved queue. Returns True when it has unfinished work (offer Resume)."""
        rows = self.store.load()
        self._cleanup_orphan_photos(rows)
        if rows and not any(row.status in qs.INCOMPLETE or row.status == qs.FAILED for row in rows):
            self.store.clear()  # everything finished last time: start fresh (failed rows stay for Retry Failed)
            self.store.save_settings(self.settings)  # keep the Import / Gemini settings across restarts
            rows = []
        rows = self._drop_stale_duplicates(rows)
        self.rows = rows
        self.restored = bool(rows)
        self._set_state(PAUSED if self.restored else IDLE)
        self.rowsReset.emit()
        return self.restored

    def _drop_stale_duplicates(self, rows: list[ImportRow]) -> list[ImportRow]:
        """v1.17.1: older versions added a 'Repeated in the list' row each time a queued link was pasted again
        (Quick Add repeat clicks). Those rows are dropped on load when the real row for the same creator is there."""
        real = {(row.platform, row.handle.lower()) for row in rows
                if row.platform and row.status not in (qs.DUPLICATE, qs.INVALID)}
        stale = [row for row in rows if row.status == qs.DUPLICATE and row.error == "Repeated in the list"
                 and (row.platform, row.handle.lower()) in real]
        if stale:
            self.store.delete_rows([row.id for row in stale])
            ids = {row.id for row in stale}
            rows = [row for row in rows if row.id not in ids]
        return rows

    def _row_for_link(self, link: ParsedLink) -> ImportRow | None:
        """The existing (real) row for this creator: active / ready / failed / done, never a duplicate marker."""
        key = (link.platform, link.store_username.lower())
        matches = [row for row in self.rows if row.platform and (row.platform, row.handle.lower()) == key
                   and row.status not in (qs.DUPLICATE, qs.INVALID)]
        if not matches:
            return None
        order = {qs.FETCHING: 0, qs.ANALYZING: 0, qs.SAVING: 0, qs.QUEUED: 1, qs.READY: 2, qs.FAILED: 3}
        return min(matches, key=lambda row: (order.get(row.status, 4), -row.id))

    def skip_reason(self, row: ImportRow) -> tuple[str, str]:
        """(kind, short reason) for a link that matches an existing queue row."""
        if row.status == qs.FAILED:
            error = " ".join((row.error or "Import failed").split())
            wait = cooldown_left(row)
            tail = f" — Retry Failed in {int(wait + 0.999)}s" if wait else " — use Retry Failed"
            return "failed", f"Failed earlier: {error}{tail}"
        if row.status in (qs.ADDED, qs.UPDATED):
            return "saved", "Already in Creators"
        if row.status in (qs.SKIPPED_MIN,):
            return "queue", f"Skipped earlier: {row.error or 'below the minimum followers'}"
        return "queue", f"Already in the import queue ({STATUS_WORDS.get(row.status, row.status)})"

    def _cleanup_orphan_photos(self, rows: list[ImportRow]) -> int:
        """Photos written by a row that was in flight when the app closed/crashed are referenced by nothing."""
        if not self.services.photos_dir:
            return 0
        import re
        import sqlite3

        folder = Path(self.services.photos_dir())
        referenced = {Path(row.photo_path).name for row in rows if row.photo_path}
        try:
            with sqlite3.connect(self.store.path) as db:
                referenced |= {Path(value).name for (value,) in db.execute("SELECT photo_path FROM creators") if value}
        except sqlite3.Error:
            return 0  # can't tell what is used: delete nothing
        pattern = re.compile(r"^(instagram|tiktok|youtube|facebook)_.+_\d{20}\.jpg$")
        removed = 0
        for path in folder.glob("*.jpg"):
            if pattern.match(path.name) and path.name not in referenced:
                _unlink(str(path))
                removed += 1
        return removed

    def row(self, row_id: int) -> ImportRow | None:
        return next((row for row in self.rows if row.id == row_id), None)

    def add_links(self, report: LinkReport, keep_skipped: bool = True) -> int:
        """Append the pasted links. A finished queue is cleared first. Returns how many rows were queued.

        v1.17.1: dedup happens BEFORE a row is created. A link whose creator already has a row in this queue
        (queued / in flight / ready / failed / done) never gets a new row; it is reported in `last_skipped` with the
        existing row's state (a failed row's real error). With keep_skipped=False (Quick Add) repeats inside the same
        paste, already-saved creators and invalid links get no row either; the Auto Import tab keeps them as
        Duplicate / Invalid rows (keep_skipped=True)."""
        self.last_skipped = []
        if self.rows and not self.is_busy() and not any(row.status in qs.INCOMPLETE or row.status == qs.FAILED
                                                        for row in self.rows):
            self.clear()
        known = {(row.platform, row.handle.lower()) for row in self.rows if row.platform and row.status not in (qs.INVALID,)}
        filtered = []
        for entry in report.entries:
            existing_row = self._row_for_link(entry.link) if entry.link is not None else None
            if existing_row is not None:
                kind, reason = self.skip_reason(existing_row)
                self.last_skipped.append(SkippedLink(entry.raw, entry.link, reason, existing_row.id, kind))
                continue
            if not keep_skipped:
                if entry.link is None:
                    self.last_skipped.append(SkippedLink(entry.raw, None, entry.error or "Invalid link", None, "invalid"))
                    continue
                key = entry.link.key
                if entry.duplicate == "list" or key in known:
                    self.last_skipped.append(SkippedLink(entry.raw, entry.link, "Repeated in the clipboard", None, "list"))
                    continue
                if entry.duplicate == "saved" and self.settings.skip_duplicates:
                    self.last_skipped.append(SkippedLink(entry.raw, entry.link, "Already in Creators", None, "saved"))
                    continue
                known.add(key)
            filtered.append(entry)
        report = LinkReport(filtered)
        known = {(row.platform, row.handle.lower()) for row in self.rows if row.platform and row.status not in (qs.INVALID,)}
        next_id = max([row.id for row in self.rows] + [self.store.next_id() - 1]) + 1
        position = max([row.position for row in self.rows] + [0]) + 1
        new_rows: list[ImportRow] = []
        queued = 0
        for entry in report.entries:
            row = ImportRow(id=next_id, position=position, raw=entry.raw)
            next_id += 1
            position += 1
            if entry.link is None:
                row.status, row.error, row.ai_status = qs.INVALID, entry.error or "Invalid link", "—"
            else:
                link = entry.link
                row.url, row.platform, row.handle = link.url, link.platform, link.store_username
                if link.key in known or entry.duplicate == "list":
                    row.status, row.error, row.ai_status = qs.DUPLICATE, "Repeated in the list", "—"
                elif entry.duplicate == "saved" and self.settings.skip_duplicates:
                    existing = self.services.find_existing(link.platform_label, link.store_username) if self.services.find_existing else None
                    row.status, row.error, row.ai_status = qs.DUPLICATE, "Already saved in Creators", "—"
                    if existing is not None:
                        row.creator_id, row.followers_text = existing.id, existing.followers
                        row.display_name, row.niche = existing.display_name, existing.niche
                        row.sub_niches, row.photo_path = list(existing.sub_niches), existing.photo_path
                else:
                    row.ai_status = "queued" if self.settings.gemini else "off"
                    queued += 1
                known.add(link.key)
            new_rows.append(row)
        self.rows.extend(new_rows)
        self.last_added = [row.id for row in new_rows if row.status == qs.QUEUED]
        if new_rows:
            self.store.save_rows(new_rows)
            self.rowsReset.emit()
        return queued

    def clear(self) -> None:
        if self.is_busy():
            return
        self.store.clear()
        self.store.save_settings(self.settings)
        self.rows = []
        self.restored = False
        self._set_state(IDLE)
        self.rowsReset.emit()

    def set_settings(self, settings: ImportSettings) -> None:
        self.settings = settings
        self.store.save_settings(settings)

    # ------------------------------------------------------------ state machine
    def _set_state(self, state: str) -> None:
        if state != self.state:
            self.state = state
            self.stateChanged.emit(state)

    def is_busy(self) -> bool:
        return bool(self._active) or self.state in (RUNNING, STOPPING)

    def counts(self) -> dict[str, int]:
        rows = [row for row in self.rows if row.status != qs.INVALID]
        return {
            "total": len(rows),
            "added": sum(row.status in (qs.ADDED, qs.UPDATED) for row in rows),
            "processing": sum(row.status in qs.IN_FLIGHT for row in rows),
            "queued": sum(row.status == qs.QUEUED for row in rows),
            "failed": sum(row.status == qs.FAILED for row in rows),
            "ready": sum(row.status == qs.READY for row in rows),
            "completed": sum(row.status in qs.FINISHED or row.status == qs.READY for row in rows),
            "invalid": sum(row.status == qs.INVALID for row in self.rows),
        }

    def start(self) -> None:
        """Start or resume. Cancelled rows (after Stop) are queued again."""
        if self.state == STOPPING:
            return
        requeue = [row for row in self.rows if row.status == qs.CANCELLED]
        for row in requeue:
            row.status, row.error = qs.QUEUED, ""
            self.rowChanged.emit(row.id)
        self.store.save_rows(requeue)
        self.store.save_settings(self.settings)
        self.restored = False
        self._cancel = threading.Event()
        self._run_id += 1
        self._set_state(RUNNING)
        self._dispatch()

    resume = start

    def pause(self) -> None:
        if self.state == RUNNING:
            self._set_state(PAUSED)
            if not self._active and not self._has_queued():
                self._finish()

    def stop(self) -> None:
        if self.state not in (RUNNING, PAUSED):
            return
        self._cancel.set()
        changed = []
        for row in self.rows:
            if row.status == qs.QUEUED:
                row.status, row.error = qs.CANCELLED, "Stopped"
                changed.append(row)
                self.rowChanged.emit(row.id)
        self.store.save_rows(changed)
        if self._active:
            self._set_state(STOPPING)
        else:
            self._set_state(STOPPED)

    def retry_failed(self, row_ids=None) -> int:
        """Queue failed rows again (the same rows, no new ones). A rate-limited row waits for its cooldown first:
        it stays Failed and `last_retry_wait` says how many seconds are left. `row_ids` limits it to those rows."""
        now = time.time()
        candidates = [row for row in self.rows if row.status == qs.FAILED and (row_ids is None or row.id in row_ids)]
        waiting = [cooldown_left(row, now) for row in candidates if cooldown_left(row, now) > 0]
        self.last_retry_wait = min(waiting) if waiting else 0.0
        failed = [row for row in candidates if cooldown_left(row, now) <= 0]
        self.last_retried = [row.id for row in failed]
        for row in failed:
            row.status, row.error = qs.QUEUED, ""
            row.payload = {}
            row.ai_status = "queued" if self.settings.gemini else "off"
            self.rowChanged.emit(row.id)
        self.store.save_rows(failed)
        if failed and self.state != RUNNING:
            self.start()
        elif failed:
            self._dispatch()
        return len(failed)

    def _has_queued(self) -> bool:
        return any(row.status == qs.QUEUED for row in self.rows)

    def _dispatch(self) -> None:
        while self.state == RUNNING and len(self._active) < self.settings.workers:
            row = next((item for item in self.rows if item.status == qs.QUEUED), None)
            if row is None:
                break
            row.status, row.error = qs.FETCHING, ""
            row.attempts += 1
            self.store.save_rows([row])
            self.rowChanged.emit(row.id)
            run_id = self._run_id
            self._active[row.id] = self._cancel
            job = RowJob(replace(row), replace(self.settings), self.services, self._cancel,
                         lambda changes, rid=row.id, run=run_id: self._emitter.update.emit(run, rid, changes))
            self.pool.start(_Task(run_id, job, self._emitter))
        if self.state == RUNNING and not self._active and not self._has_queued():
            self._finish()

    def _finish(self) -> None:
        self._set_state(FINISHED)

    def _apply(self, row: ImportRow, changes: dict) -> None:
        for key, value in changes.items():
            if hasattr(row, key) and key != "id":
                setattr(row, key, list(value) if key == "sub_niches" else value)

    def _on_update(self, _run_id: int, row_id: int, changes: dict) -> None:
        row = self.row(row_id)
        if row is None or row.status not in qs.IN_FLIGHT:
            return
        self._apply(row, changes)
        self.store.save_rows([row])
        self.rowChanged.emit(row_id)

    def _on_done(self, _run_id: int, row_id: int, result: dict) -> None:
        self._active.pop(row_id, None)
        row = self.row(row_id)
        if row is not None:
            result = dict(result)
            kind = result.pop("fail_kind", None)
            if result.get("status") == qs.FAILED:
                result["payload"] = ({"fail_kind": kind, "retry_after": time.time() + self.cooldown}
                                     if kind == "rate_limited" else {"fail_kind": kind or "error"})
            self._apply(row, result)
            self.store.save_rows([row])
            self.rowChanged.emit(row_id)
            if row.status in (qs.ADDED, qs.UPDATED) and row.creator_id is not None:
                self.creatorSaved.emit(row.creator_id)
        if self.state == STOPPING and not self._active:
            self._set_state(STOPPED)
        elif self.state == PAUSED and not self._active and not self._has_queued():
            self._finish()
        else:
            self._dispatch()

    # ------------------------------------------------------------ review
    def ready_rows(self) -> list[ImportRow]:
        return [row for row in self.rows if row.status == qs.READY]

    def save_ready(self, row_id: int, values: dict | None = None) -> str:
        """Save one 'Ready to review' row (optionally with edited values). Returns '' or an error message."""
        row = self.row(row_id)
        if row is None or row.status != qs.READY:
            return "This row is not waiting for review."
        payload = row.payload or {}
        values = dict(values or payload.get("values") or {})
        if not values:
            return "Nothing to save for this row."
        from app.storage.creator_store import DuplicateCreatorError

        try:
            saved = self.services.save(values, payload.get("ai") or None, payload.get("existing_id"))
        except DuplicateCreatorError as error:
            row.status, row.error = qs.DUPLICATE, str(error)
            self.store.save_rows([row])
            self.rowChanged.emit(row_id)
            return str(error)
        old_photo = row.photo_path
        row.status = qs.UPDATED if payload.get("existing_id") else qs.ADDED
        row.creator_id, row.payload, row.error = saved.id, {}, ""
        row.photo_path = saved.photo_path or ""
        row.niche, row.sub_niches = saved.niche, list(saved.sub_niches)
        row.followers_text = saved.followers
        if old_photo and old_photo != row.photo_path and old_photo != values.get("photo_path"):
            _unlink(old_photo)
        self.store.save_rows([row])
        self.rowChanged.emit(row_id)
        self.creatorSaved.emit(saved.id)
        return ""

    def skip_ready(self, row_id: int) -> None:
        row = self.row(row_id)
        if row is None or row.status != qs.READY:
            return
        _unlink(row.photo_path)
        row.status, row.payload, row.photo_path, row.error = qs.SKIPPED, {}, "", "Skipped in review"
        self.store.save_rows([row])
        self.rowChanged.emit(row_id)

    def remove_row(self, row_id: int) -> None:
        row = self.row(row_id)
        if row is None or row.status in qs.IN_FLIGHT:
            return
        if row.status == qs.READY:
            _unlink(row.photo_path)
        self.rows.remove(row)
        self.store.delete_rows([row_id])
        self.rowsReset.emit()

    def shutdown(self, wait_ms: int = 0) -> None:
        """Dialog closing: stop handing out work; in-flight rows finish (or stay 'queued' in the DB for resume)."""
        if self.state == RUNNING:
            self._set_state(PAUSED)
        if wait_ms:
            self.pool.waitForDone(wait_ms)


_queue: ImportQueue | None = None


def import_queue() -> ImportQueue:
    """App-wide queue: it outlives the dialog, so in-flight rows finish after Close and the queue can be resumed."""
    global _queue
    if _queue is None:
        _queue = ImportQueue()
        _queue.restore()
    return _queue


def _unlink(path: str) -> None:
    if path:
        try:
            Path(path).unlink(missing_ok=True)
        except OSError:
            pass


def link_for_row(row: ImportRow) -> ParsedLink | None:
    try:
        return detect_link(row.url or row.raw)
    except LinkError:
        return None
