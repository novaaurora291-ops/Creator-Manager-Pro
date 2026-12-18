"""v1.46.0 Online mix: background fetching of linked creators' profile videos (``online_videos.fetch_creator``).

``OnlineVideosController`` owns its own ``QThreadPool`` (``FETCH_PARALLEL`` = 2 creators at a time), never blocks the
UI thread and keeps one result per creator (handle key). ``request(targets)`` uses, in order: the in-memory result
(still fresh), the disk cache (``online_videos.load_cached``, 6 h) and only then a network fetch; ``force=True``
("Refresh online") skips both. A result that arrives for an older request (the creator was re-requested meanwhile)
is dropped. ``enabled`` is False in offscreen test runs / CMP_OFFLINE_MEDIA=1 (no network in unit tests) unless a
test injects its own ``fetcher``.

v1.47.0 (owner mockups mock_1 / mock_2): every request carries the creator's ScrapeFilter (``filter_for(handle)``,
set by the page = asset filter or the default). A result read with another filter is not reused as it is (the worker
re-applies the new filter to the stored rows of ``online_scrape.db`` when they cover it, else scrapes). Live progress
per creator (``progress`` signal: found / checked / matched / cap), ``full_scrape(target)`` (the whole profile, stored
complete), ``retry`` and ``stop()`` (running scrapes stop and keep what they found, Clipro rule). A test fetcher that
takes only ``target`` keeps working (no filter / progress arguments are passed to it).
"""

from __future__ import annotations

import inspect
import threading
import time
from dataclasses import dataclass
from typing import Callable

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal

from app.services import online_videos as ov
from app.services import scrape_filter as sf

ERROR_RETRY_S = 10 * 60      # a failed creator is fetched again after 10 min (or at once with "Refresh online")


@dataclass
class ScrapeProgress:
    found: int = 0
    checked: int = 0
    matched: int = 0
    cap: int = 0              # 0 = unknown (All videos)
    full: bool = False


def _accepts_options(fetcher: Callable) -> bool:
    """True when the fetcher takes the v1.47 keywords (flt, full, force, progress, cancel)."""
    try:
        parameters = inspect.signature(fetcher).parameters
    except (TypeError, ValueError):
        return False
    return "flt" in parameters or any(p.kind == p.VAR_KEYWORD for p in parameters.values())


def default_fetcher(target, flt=None, full=False, force=False, progress=None, cancel=None):
    return ov.scrape_creator(target, flt, full=full, force=force, progress=progress, cancel=cancel)


class _Signals(QObject):
    done = Signal(str, int, object)        # handle key, generation, OnlineResult
    progress = Signal(str, int, int, int, int, int)   # handle key, generation, found, checked, matched, cap


class _FetchTask(QRunnable):
    def __init__(self, key: str, generation: int, target: ov.OnlineTarget, fetcher: Callable, signals: _Signals,
                 flt: sf.ScrapeFilter | None = None, full: bool = False, force: bool = False,
                 cancel: threading.Event | None = None):
        super().__init__()
        self.key, self.generation, self.target, self.fetcher, self.signals = key, generation, target, fetcher, signals
        self.flt, self.full, self.force = flt, full, force
        self.cancel = cancel or threading.Event()
        self.setAutoDelete(True)

    def _progress(self, found: int, checked: int, matched: int, cap: int) -> None:
        try:
            self.signals.progress.emit(self.key, self.generation, int(found), int(checked), int(matched), int(cap))
        except RuntimeError:
            pass

    def run(self) -> None:
        try:
            if _accepts_options(self.fetcher):
                result = self.fetcher(self.target, flt=self.flt, full=self.full, force=self.force,
                                      progress=self._progress, cancel=self.cancel)
            else:
                result = self.fetcher(self.target)
        except Exception as exc:  # noqa: BLE001 - never let a worker die silently
            result = ov.OnlineResult(self.target.handle, self.target.platform, self.target.url,
                                     error=ov.friendly_error(str(exc)), fetched_at=time.time())
        try:
            self.signals.done.emit(self.key, self.generation, result)
        except RuntimeError:      # the page (and its signals object) is gone
            pass


class OnlineVideosController(QObject):
    changed = Signal(str)          # handle key whose state / videos changed ("" = several)
    scrapeProgress = Signal(str)   # v1.47.0 handle key whose live found / matched counts changed

    def __init__(self, parent: QObject | None = None, fetcher: Callable | None = None, enabled: bool | None = None):
        super().__init__(parent)
        from app.services.video_media import remote_media_enabled

        self.pool = QThreadPool(self)
        self.pool.setMaxThreadCount(ov.FETCH_PARALLEL)
        self.fetcher = fetcher or default_fetcher
        self.enabled = (remote_media_enabled() or fetcher is not None) if enabled is None else bool(enabled)
        self.ttl = ov.CACHE_TTL_S
        self.results: dict[str, ov.OnlineResult] = {}
        self.loading: set[str] = set()
        self.targets: dict[str, ov.OnlineTarget] = {}
        self._generation: dict[str, int] = {}
        self._signals = _Signals(self)
        self._signals.done.connect(self._done)
        self._signals.progress.connect(self._progress)
        self.fetch_count = 0       # network fetches started (tests: cache hits do not count)
        # v1.47.0 scrape filter, live progress, Full scrape, Stop
        self.filter_for: Callable[[str], sf.ScrapeFilter] = lambda _handle: sf.DEFAULT_FILTER
        self.progress: dict[str, ScrapeProgress] = {}
        self.full_running: set[str] = set()
        self._cancels: dict[str, threading.Event] = {}
        self.batch: set[str] = set()          # creators of the current scrape batch (dropdown footer "1 of 3")
        self.batch_done: set[str] = set()
        self._running_key: dict[str, str] = {}

    # ---------------------------------------------------------------- requests
    def _filter(self, handle: str) -> sf.ScrapeFilter:
        try:
            return (self.filter_for(handle) or sf.DEFAULT_FILTER).normalized()
        except Exception:  # noqa: BLE001
            return sf.DEFAULT_FILTER

    def _fresh(self, result: ov.OnlineResult | None, flt: sf.ScrapeFilter | None = None) -> bool:
        """A result that needs no new fetch: a success within the TTL, a failure within ``ERROR_RETRY_S`` (switching
        Excel | Online | Both or the creator ticks must not hammer a blocked profile; "Refresh online" retries).
        v1.47.0: read with the same scrape filter."""
        if result is None:
            return False
        if flt is not None and (result.filter_key or sf.DEFAULT_FILTER.key()) != flt.key():
            return False
        age = time.time() - result.fetched_at
        return age <= (self.ttl if result.ok else ERROR_RETRY_S)

    def request(self, targets: list[ov.OnlineTarget], force: bool = False) -> int:
        """Make sure every target has a result (memory -> disk cache -> fetch). Returns the fetches started."""
        if not self.enabled:
            return 0
        started = 0
        changed = False
        for target in targets:
            key = ov.handle_key(target.handle)
            if not key:
                continue
            flt = self._filter(target.handle)
            previous = self.targets.get(key)
            same = previous is not None and (previous.platform, previous.url) == (target.platform, target.url)
            self.targets[key] = target
            if not force and same:
                if key in self.loading:
                    if key in self.full_running or self._running_key.get(key) == flt.key():
                        continue                      # already running (a Full scrape keeps running)
                elif self._fresh(self.results.get(key), flt):
                    continue
            if not force:
                cached = ov.load_cached(target, self.ttl, filter_key=flt.key())
                if cached is not None:
                    self.results[key] = cached
                    self._generation[key] = self._generation.get(key, 0) + 1
                    self.loading.discard(key)
                    changed = True
                    continue
            if target.error or not target.url:       # nothing to fetch: show the reason at once
                self._generation[key] = self._generation.get(key, 0) + 1
                self.loading.discard(key)
                self.results[key] = ov.OnlineResult(target.handle, target.platform, target.url,
                                                    error=target.error or "no profile URL saved for this creator",
                                                    fetched_at=time.time())
                changed = True
                continue
            self._start(key, target, flt, full=False, force=force)
            started += 1
            changed = True
        if changed:
            self.changed.emit("")
        return started

    def _start(self, key: str, target: ov.OnlineTarget, flt: sf.ScrapeFilter, full: bool, force: bool) -> None:
        old = self._cancels.pop(key, None)
        if old is not None:
            old.set()                                # a newer request replaces a running one
        generation = self._generation.get(key, 0) + 1
        self._generation[key] = generation
        self.loading.add(key)
        if full:
            self.full_running.add(key)
        else:
            self.full_running.discard(key)
        if not ((self.loading - {key}) & self.batch):  # nothing else of the last batch runs: a new batch starts
            self.batch, self.batch_done = set(), set()
        self.batch.add(key)
        self.batch_done.discard(key)
        self.progress[key] = ScrapeProgress(0, 0, 0, 0 if flt.mode == sf.ALL or full else flt.top_n, full)
        self._running_key[key] = flt.key()
        cancel = threading.Event()
        self._cancels[key] = cancel
        self.fetch_count += 1
        self.pool.start(_FetchTask(key, generation, target, self.fetcher, self._signals, flt, full, force, cancel))

    def refresh(self, targets: list[ov.OnlineTarget]) -> int:
        return self.request(targets, force=True)

    def full_scrape(self, target: ov.OnlineTarget) -> bool:
        """"Full scrape" one creator: the whole profile is listed and stored (filters then apply to it)."""
        if not self.enabled or target.error or not target.url:
            return False
        key = ov.handle_key(target.handle)
        if not key:
            return False
        self.targets[key] = target
        self._start(key, target, self._filter(target.handle), full=True, force=True)
        self.changed.emit(key)
        return True

    def retry(self, target: ov.OnlineTarget) -> int:
        return self.request([target], force=True)

    def stop(self, handle: str | None = None) -> int:
        """Stop running scrapes (all, or one creator). They end soon and keep what they found."""
        keys = [ov.handle_key(handle)] if handle else list(self.loading)
        stopped = 0
        for key in keys:
            event = self._cancels.get(key)
            if event is not None and not event.is_set():
                event.set()
                stopped += 1
        return stopped

    def _progress(self, key: str, generation: int, found: int, checked: int, matched: int, cap: int) -> None:
        if self._generation.get(key) != generation or key not in self.loading:
            return
        state = self.progress.get(key) or ScrapeProgress()
        self.progress[key] = ScrapeProgress(found, checked, matched, cap or state.cap, key in self.full_running)
        self.scrapeProgress.emit(key)

    def _done(self, key: str, generation: int, result: ov.OnlineResult) -> None:
        if self._generation.get(key) != generation:
            return                                   # an older request: a newer one is running / done
        self.loading.discard(key)
        self.full_running.discard(key)
        self._cancels.pop(key, None)
        self.batch_done.add(key)
        if not result.filter_key:
            result.filter_key = self._filter(result.handle or key).key()
        self.results[key] = result
        target = self.targets.get(key)
        if target is not None:
            ov.save_cached(target, result)
        self.changed.emit(key)
        if target is not None and result.ok and result.filter_key != self._filter(target.handle).key():
            self.request([target])                   # the filter changed while it ran: re-apply (stored rows)

    # ---------------------------------------------------------------- state
    def state(self, handle: str) -> str:
        """'loading' | 'error' | 'ok' | '' (never requested / disabled)."""
        key = ov.handle_key(handle)
        if key in self.loading:
            return "loading"
        result = self.results.get(key)
        if result is None:
            return ""
        return "ok" if result.ok else "error"

    def result(self, handle: str) -> ov.OnlineResult | None:
        return self.results.get(ov.handle_key(handle))

    def videos(self, handle: str) -> list[ov.OnlineVideo]:
        result = self.result(handle)
        return list(result.videos) if result is not None and result.ok else []

    def error(self, handle: str) -> str:
        result = self.result(handle)
        return result.error if result is not None and not result.ok else ""

    def is_loading(self) -> bool:
        return bool(self.loading)

    # ---------------------------------------------------------------- v1.47.0 scrape status
    def status(self, handle: str) -> dict:
        """Dropdown row status: state scraping | failed | scraped | stopped | not_scraped, count (shown videos),
        found / cap (live), full (a Full scrape is running), complete (the whole profile is stored), error."""
        key = ov.handle_key(handle)
        result = self.results.get(key)
        if key in self.loading:
            progress = self.progress.get(key) or ScrapeProgress()
            return {"state": "scraping", "found": progress.found, "matched": progress.matched, "cap": progress.cap,
                    "full": key in self.full_running, "count": 0, "complete": False, "error": ""}
        if result is None:
            return {"state": "not_scraped", "count": 0, "found": 0, "matched": 0, "cap": 0, "full": False,
                    "complete": False, "error": ""}
        state = "scraped" if result.ok else "stopped" if result.stopped else "failed"
        if result.stopped and result.ok:
            state = "stopped"
        return {"state": state, "count": len(result.videos), "found": result.found, "matched": result.matched,
                "cap": 0, "full": False, "complete": result.complete, "error": result.error}

    def batch_summary(self) -> dict:
        """Footer: creators in the current batch, how many finished, live found / matched totals, full or quick."""
        batch = set(self.batch)
        found = matched = 0
        for key in batch:
            if key in self.loading:
                progress = self.progress.get(key) or ScrapeProgress()
                found += progress.found
                matched += progress.matched
            else:
                result = self.results.get(key)
                if result is not None:
                    found += result.found
                    matched += len(result.videos)
        return {"total": len(batch), "done": len(self.batch_done & batch), "running": bool(self.loading & batch),
                "full": bool(self.full_running & batch), "found": found, "matched": matched}

    def wait(self, ms: int = 10000) -> None:
        """Tests / scripts: wait for running fetches and deliver their results."""
        from PySide6.QtWidgets import QApplication

        deadline = time.monotonic() + ms / 1000
        while self.loading and time.monotonic() < deadline:
            self.pool.waitForDone(20)
            QApplication.processEvents()
        QApplication.processEvents()

    def shutdown(self, ms: int = 1500) -> None:
        self.stop()
        self.pool.clear()
        self.pool.waitForDone(ms)
