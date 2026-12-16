"""v1.46.0 Online mix: background fetching of linked creators' profile videos (``online_videos.fetch_creator``).

``OnlineVideosController`` owns its own ``QThreadPool`` (``FETCH_PARALLEL`` = 2 creators at a time), never blocks the
UI thread and keeps one result per creator (handle key). ``request(targets)`` uses, in order: the in-memory result
(still fresh), the disk cache (``online_videos.load_cached``, 6 h) and only then a network fetch; ``force=True``
("Refresh online") skips both. A result that arrives for an older request (the creator was re-requested meanwhile)
is dropped. ``enabled`` is False in offscreen test runs / CMP_OFFLINE_MEDIA=1 (no network in unit tests) unless a
test injects its own ``fetcher``.
"""

from __future__ import annotations

import time
from typing import Callable

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal

from app.services import online_videos as ov

ERROR_RETRY_S = 10 * 60      # a failed creator is fetched again after 10 min (or at once with "Refresh online")


class _Signals(QObject):
    done = Signal(str, int, object)        # handle key, generation, OnlineResult


class _FetchTask(QRunnable):
    def __init__(self, key: str, generation: int, target: ov.OnlineTarget, fetcher: Callable, signals: _Signals):
        super().__init__()
        self.key, self.generation, self.target, self.fetcher, self.signals = key, generation, target, fetcher, signals
        self.setAutoDelete(True)

    def run(self) -> None:
        try:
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

    def __init__(self, parent: QObject | None = None, fetcher: Callable | None = None, enabled: bool | None = None):
        super().__init__(parent)
        from app.services.video_media import remote_media_enabled

        self.pool = QThreadPool(self)
        self.pool.setMaxThreadCount(ov.FETCH_PARALLEL)
        self.fetcher = fetcher or ov.fetch_creator
        self.enabled = (remote_media_enabled() or fetcher is not None) if enabled is None else bool(enabled)
        self.ttl = ov.CACHE_TTL_S
        self.results: dict[str, ov.OnlineResult] = {}
        self.loading: set[str] = set()
        self.targets: dict[str, ov.OnlineTarget] = {}
        self._generation: dict[str, int] = {}
        self._signals = _Signals(self)
        self._signals.done.connect(self._done)
        self.fetch_count = 0       # network fetches started (tests: cache hits do not count)

    # ---------------------------------------------------------------- requests
    def _fresh(self, result: ov.OnlineResult | None) -> bool:
        """A result that needs no new fetch: a success within the TTL, a failure within ``ERROR_RETRY_S`` (switching
        Excel | Online | Both or the creator ticks must not hammer a blocked profile; "Refresh online" retries)."""
        if result is None:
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
            previous = self.targets.get(key)
            same = previous is not None and (previous.platform, previous.url) == (target.platform, target.url)
            self.targets[key] = target
            if not force and same:
                if key in self.loading or self._fresh(self.results.get(key)):
                    continue
            if not force:
                cached = ov.load_cached(target, self.ttl)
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
            generation = self._generation.get(key, 0) + 1
            self._generation[key] = generation
            self.loading.add(key)
            self.fetch_count += 1
            started += 1
            changed = True
            self.pool.start(_FetchTask(key, generation, target, self.fetcher, self._signals))
        if changed:
            self.changed.emit("")
        return started

    def refresh(self, targets: list[ov.OnlineTarget]) -> int:
        return self.request(targets, force=True)

    def _done(self, key: str, generation: int, result: ov.OnlineResult) -> None:
        if self._generation.get(key) != generation:
            return                                   # an older request: a newer one is running / done
        self.loading.discard(key)
        self.results[key] = result
        target = self.targets.get(key)
        if target is not None:
            ov.save_cached(target, result)
        self.changed.emit(key)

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

    def wait(self, ms: int = 10000) -> None:
        """Tests / scripts: wait for running fetches and deliver their results."""
        from PySide6.QtWidgets import QApplication

        deadline = time.monotonic() + ms / 1000
        while self.loading and time.monotonic() < deadline:
            self.pool.waitForDone(20)
            QApplication.processEvents()
        QApplication.processEvents()

    def shutdown(self, ms: int = 1500) -> None:
        self.pool.clear()
        self.pool.waitForDone(ms)
