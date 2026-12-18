"""Background download queue (v1.44.0): a few parallel workers, live progress, never blocks the UI.

``DownloadQueue.enqueue(job)`` runs ``run_job`` on its own ``QThreadPool`` (Settings > Downloads > parallel, 1-8 since v1.47.0).
Signals arrive on the UI thread (queued connections):

    jobStarted(identifier)            the worker picked the job up
    jobProgress(identifier, percent)  0-100, from yt-dlp's progress hook
    jobFinished(identifier, result)   ``JobResult`` (ok + file + caption, or the error)

``run_job`` itself is Qt-free: download (``app.services.downloader``) -> caption pipeline
(``app.services.captions``) -> ``<video>.txt`` sidecar. Database writes stay on the UI thread (the page).
``download_fn`` / ``caption_fn`` can be replaced (tests use a fake downloader, no network).
"""

from __future__ import annotations

import threading
from dataclasses import dataclass

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal

from app.services import download_paths


@dataclass(frozen=True)
class DownloadJob:
    identifier: int
    url: str
    out_dir: str
    handle: str = ""
    asset: str = ""               # asset name ('' = _Unassigned)


@dataclass(frozen=True)
class JobResult:
    ok: bool
    path: str = ""
    caption: str = ""
    caption_source: str = ""      # rules | ai | original | none
    caption_note: str = ""
    original_caption: str = ""
    sidecar: str = ""
    error: str = ""
    asset: str = ""


def run_job(job: DownloadJob, progress=None, cancel: threading.Event | None = None, download_fn=None,
            caption_fn=None, settings=None) -> JobResult:
    """Download + caption + sidecar for one job. Never raises."""
    from app.services import captions, downloader

    try:
        result = (download_fn or downloader.download_video)(job.url, job.out_dir, progress=progress, cancel=cancel)
    except Exception as error:  # noqa: BLE001 - a broken downloader must not kill the worker
        return JobResult(False, error=f"download failed ({type(error).__name__})", asset=job.asset)
    if not result.ok:
        return JobResult(False, error=result.error or "download failed", asset=job.asset)
    if settings is None:
        try:
            from app.services.download_settings import caption_settings

            settings = caption_settings()
        except Exception:  # noqa: BLE001
            settings = None
    try:
        caption = (caption_fn or captions.make_caption)(result.original_caption, settings)
    except Exception:  # noqa: BLE001
        caption = captions.CaptionResult(captions.clean_original(result.original_caption), "original",
                                         result.original_caption, "caption pipeline failed")
    sidecar = ""
    try:
        sidecar = download_paths.write_sidecar(result.path, caption.text)
    except OSError:
        sidecar = ""
    return JobResult(True, result.path, caption.text, caption.source, caption.note, result.original_caption, sidecar,
                     asset=job.asset)


class _Signals(QObject):
    started = Signal(int)
    progress = Signal(int, int)
    finished = Signal(int, object)


class _Runner(QRunnable):
    def __init__(self, queue: "DownloadQueue", job: DownloadJob):
        super().__init__()
        self.setAutoDelete(True)
        self.queue = queue
        self.job = job
        self.signals = queue._signals
        self.cancel = queue._cancel

    def run(self) -> None:
        job = self.job
        if self.cancel.is_set():
            self.signals.finished.emit(job.identifier, JobResult(False, error="cancelled", asset=job.asset))
            return
        self.signals.started.emit(job.identifier)
        result = run_job(job, lambda pct: self.signals.progress.emit(job.identifier, int(pct)), self.cancel,
                         self.queue.download_fn, self.queue.caption_fn)
        self.signals.finished.emit(job.identifier, result)


class DownloadQueue(QObject):
    jobStarted = Signal(int)
    jobProgress = Signal(int, int)
    jobFinished = Signal(int, object)

    def __init__(self, parallel: int = 2, parent: QObject | None = None):
        super().__init__(parent)
        self.pool = QThreadPool(self)
        self.pool.setMaxThreadCount(max(1, int(parallel)))
        self.download_fn = None
        self.caption_fn = None
        self.jobs: dict[int, DownloadJob] = {}       # queued or running
        self.running: set[int] = set()
        self.progress: dict[int, int] = {}
        self._cancel = threading.Event()
        self._signals = _Signals()
        self._signals.started.connect(self._started)
        self._signals.progress.connect(self._progress)
        self._signals.finished.connect(self._finished)

    def set_parallel(self, parallel: int) -> None:
        self.pool.setMaxThreadCount(max(1, int(parallel)))

    def is_active(self, identifier: int) -> bool:
        return identifier in self.jobs

    def enqueue(self, job: DownloadJob) -> bool:
        """Queue a job; False when that video is already queued / downloading."""
        if job.identifier in self.jobs:
            return False
        self._cancel.clear()
        self.jobs[job.identifier] = job
        self.pool.start(_Runner(self, job))
        return True

    def shutdown(self, wait_ms: int = 3000) -> None:
        """Stop: queued jobs are dropped, running ones are cancelled at their next progress tick."""
        self._cancel.set()
        self.pool.clear()
        self.pool.waitForDone(wait_ms)

    def wait(self, ms: int = 30000) -> bool:
        return self.pool.waitForDone(ms)

    def _started(self, identifier: int) -> None:
        self.running.add(identifier)
        self.progress[identifier] = 0
        self.jobStarted.emit(identifier)

    def _progress(self, identifier: int, percent: int) -> None:
        if identifier in self.jobs:
            self.progress[identifier] = percent
            self.jobProgress.emit(identifier, percent)

    def _finished(self, identifier: int, result: JobResult) -> None:
        self.jobs.pop(identifier, None)
        self.running.discard(identifier)
        self.progress.pop(identifier, None)
        self.jobFinished.emit(identifier, result)
