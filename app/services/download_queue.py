"""Background download queue (v1.44.0): a few parallel workers, live progress, never blocks the UI.

``DownloadQueue.enqueue(job)`` runs ``run_job`` on its own ``QThreadPool`` (Settings > Downloads > parallel, 1-8 since v1.47.0).
Signals arrive on the UI thread (queued connections):

    jobStarted(identifier)            the worker picked the job up
    jobProgress(identifier, percent)  0-100, from yt-dlp's progress hook
    jobFinished(identifier, result)   ``JobResult`` (ok + file + caption, or the error)
    jobStatus(identifier, text)       v1.48.0: "Network error · retry 1/2", "Waiting for internet", "" (cleared)

v1.48.0: ``cancel(identifier)`` cancels ONE job (a queued job is taken out of the pool at once and finishes as
"cancelled"; a running one stops at its next progress tick / retry pause). Every download goes through
``app.services.download_robust`` (Clipro: skip a file already in the folder, TikTok / Instagram start pacing shared by
all workers, 3 attempts on a network error, offline wait not counted).

``run_job`` itself is Qt-free: download (``app.services.downloader``) -> caption pipeline
(``app.services.captions``) -> ``<video>.txt`` sidecar. Database writes stay on the UI thread (the page).
``download_fn`` / ``caption_fn`` can be replaced (tests use a fake downloader, no network).
"""

from __future__ import annotations

import functools
import os
import threading
from dataclasses import replace, dataclass

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal

from app.services import download_paths, download_robust


@dataclass(frozen=True)
class DownloadJob:
    identifier: int
    url: str
    out_dir: str
    handle: str = ""
    asset: str = ""               # asset name ('' = _Unassigned)
    resolution: str = ""          # v1.55.0 hover quality chip: best | 1080 | 720 ('' = Settings > Download)
    force: bool = False           # v1.55.0 "Download again": fetch it again even when the file is already there
    link_dirs: tuple = ()         # v1.60.0 ((asset, creator folder), ...) of the creator's OTHER linked assets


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
    skipped: bool = False         # v1.56.0 a photo / slideshow post: nothing downloaded, never counted as a success
    links: tuple = ()             # v1.60.0 ((asset, path), ...) hard links in the other linked assets' folders


def run_job(job: DownloadJob, *args, **kwargs) -> JobResult:
    """Download + caption + sidecar for one job, then (v1.60.0) the same file hard-linked into every other asset the
    creator is linked to. Never raises."""
    out = _run_job(job, *args, **kwargs)
    if not out.ok or not out.path or not job.link_dirs:
        return out
    links = []
    for asset, folder in job.link_dirs:
        placed = download_paths.place_link(out.path, folder)
        if placed:
            links.append((asset, placed))
    return replace(out, links=tuple(links))


def _run_job(job: DownloadJob, progress=None, cancel: threading.Event | None = None, download_fn=None,
            caption_fn=None, settings=None, pacer: download_robust.Pacer | None = None, status=None,
            robust: bool = True) -> JobResult:
    """Download + caption + sidecar for one job. Never raises."""
    from app.services import captions, downloader

    fn = download_fn or downloader.download_video
    if job.resolution and _takes(fn, "resolution"):      # v1.55.0 per-download quality (hover "1080p ▾" chip)
        fn = functools.partial(fn, resolution=job.resolution)
    backup = _set_aside(job) if job.force else ""
    try:
        if robust:
            result = download_robust.download_with_retries(job.url, job.out_dir, fn, progress=progress, cancel=cancel,
                                                           status=status, pacer=pacer, skip_existing=not job.force)
        else:
            result = fn(job.url, job.out_dir, progress=progress, cancel=cancel)
    except Exception as error:  # noqa: BLE001 - a broken downloader must not kill the worker
        _restore(backup, False)
        return JobResult(False, error=f"download failed ({type(error).__name__})", asset=job.asset)
    _restore(backup, result.ok)
    if not result.ok:
        return JobResult(False, error=result.error or "download failed", asset=job.asset,
                         skipped=bool(getattr(result, "skipped", False)))
    if getattr(result, "already", False):     # v1.48.0: file already in the folder - keep its caption sidecar
        kept = download_paths.read_sidecar(result.path)
        if kept:
            return JobResult(True, result.path, kept, "original", "already downloaded", "",
                             str(download_paths.sidecar_path(result.path)), asset=job.asset)
    from app.services import caption_format

    mode = caption_format.get_caption_mode()          # v1.59.3 Clipro File Format (0 .txt / 1 rename / 2 ID only)
    if mode == 2:
        return JobResult(True, result.path, "", "none", "File Format: Video ID Only", result.original_caption, "",
                         asset=job.asset)
    if settings is None:
        try:
            from app.services.download_settings import caption_settings

            settings = caption_settings()
        except Exception:  # noqa: BLE001
            settings = None
    try:
        from app.services import caption_rules

        caption_rules.N_TAGS = caption_format.ai_hashtag_count()     # Clipro: AI hashtags follow Limit Hashtags
    except Exception:  # noqa: BLE001
        pass
    try:
        function = caption_fn or captions.make_caption
        if _takes_video(function):     # v1.49.0: Gemini / Local AI watch the downloaded file
            caption = function(result.original_caption, settings, video=result.path,
                               cancel=(cancel.is_set if cancel is not None else None))
        else:
            caption = function(result.original_caption, settings)
    except Exception:  # noqa: BLE001
        caption = captions.CaptionResult(captions.clean_original(result.original_caption), "original",
                                         result.original_caption, "caption pipeline failed")
    text = finish_caption(caption.text, caption.source, result.original_caption)
    path, sidecar = result.path, ""
    if mode == 1:                                     # Only Title + Hashtags: the video is renamed, no .txt
        try:
            path = caption_format.rename_to_caption_title(result.path, text) or result.path
        except OSError:
            path = result.path
    else:
        try:
            sidecar = download_paths.write_sidecar(result.path, text)
        except OSError:
            sidecar = ""
    return JobResult(True, path, text, caption.source, caption.note, result.original_caption, sidecar,
                     asset=job.asset)


def finish_caption(text: str, source: str, raw: str) -> str:
    """v1.59.3 Clipro's last step on every caption: an original (non-AI) caption becomes title + hashtags
    (``build_caption_title``), then Remove @mention, Limit Hashtags and Caption Length (``process_caption_text``)."""
    from app.services import caption_format

    text = (text or "").strip()
    try:
        if source in ("original", "none") and raw:
            text = caption_format.build_caption_title(raw) or text
        return caption_format.process_caption_text(text) if text else text
    except Exception:  # noqa: BLE001 - a rule bug must not lose the caption
        return text


def _set_aside(job: DownloadJob) -> str:
    """v1.55.0 "Download again": the file already in the folder is renamed to ``<file>.cmp-old`` so yt-dlp (no
    overwrites) fetches the video again; ``_restore`` deletes it after a good download, else puts it back."""
    old = download_robust.existing_download(job.url, job.out_dir)
    if not old:
        return ""
    backup = old + ".cmp-old"
    try:
        os.replace(old, backup)
    except OSError:
        return ""
    return backup


def _restore(backup: str, ok: bool) -> None:
    if not backup:
        return
    original = backup[: -len(".cmp-old")]
    try:
        if ok or os.path.exists(original):
            os.remove(backup)
        else:
            os.replace(backup, original)
    except OSError:
        pass


def _takes(function, name: str) -> bool:
    import inspect

    try:
        parameters = inspect.signature(function).parameters
    except (TypeError, ValueError):
        return False
    return name in parameters or any(p.kind == p.VAR_KEYWORD for p in parameters.values())


def _takes_video(function) -> bool:
    import inspect

    try:
        parameters = inspect.signature(function).parameters
    except (TypeError, ValueError):
        return False
    return "video" in parameters or any(p.kind == p.VAR_KEYWORD for p in parameters.values())


class _Signals(QObject):
    started = Signal(int)
    progress = Signal(int, int)
    finished = Signal(int, object)
    status = Signal(int, str)


class _Runner(QRunnable):
    def __init__(self, queue: "DownloadQueue", job: DownloadJob, cancel: threading.Event):
        super().__init__()
        self.setAutoDelete(True)
        self.queue = queue
        self.job = job
        self.signals = queue._signals
        self.cancel = cancel

    def run(self) -> None:
        job = self.job
        if self.cancel.is_set():
            self.signals.finished.emit(job.identifier, JobResult(False, error="cancelled", asset=job.asset))
            return
        self.signals.started.emit(job.identifier)
        result = run_job(job, lambda pct: self.signals.progress.emit(job.identifier, int(pct)), self.cancel,
                         self.queue.download_fn, self.queue.caption_fn, pacer=self.queue.pacer,
                         status=lambda text: self.signals.status.emit(job.identifier, str(text or "")))
        self.signals.finished.emit(job.identifier, result)


class DownloadQueue(QObject):
    jobStarted = Signal(int)
    jobProgress = Signal(int, int)
    jobFinished = Signal(int, object)
    jobStatus = Signal(int, str)         # v1.48.0: retry / offline note of a running job ('' = none)

    def __init__(self, parallel: int = 2, parent: QObject | None = None):
        super().__init__(parent)
        self.pool = QThreadPool(self)
        self.pool.setMaxThreadCount(max(1, int(parallel)))
        self.download_fn = None
        self.caption_fn = None
        self.pacer = download_robust.Pacer()
        self.jobs: dict[int, DownloadJob] = {}       # queued or running
        self.running: set[int] = set()
        self.progress: dict[int, int] = {}
        self.notes: dict[int, str] = {}              # v1.48.0: jobStatus text per running job
        self._cancels: dict[int, threading.Event] = {}
        self._runners: dict[int, _Runner] = {}
        self._signals = _Signals()
        self._signals.started.connect(self._started)
        self._signals.progress.connect(self._progress)
        self._signals.finished.connect(self._finished)
        self._signals.status.connect(self._status)

    def set_parallel(self, parallel: int) -> None:
        self.pool.setMaxThreadCount(max(1, int(parallel)))

    def is_active(self, identifier: int) -> bool:
        return identifier in self.jobs

    def is_queued(self, identifier: int) -> bool:
        """Waiting for a free worker (in the queue, not running yet)."""
        return identifier in self.jobs and identifier not in self.running

    def enqueue(self, job: DownloadJob) -> bool:
        """Queue a job; False when that video is already queued / downloading."""
        if job.identifier in self.jobs:
            return False
        cancel = threading.Event()
        runner = _Runner(self, job, cancel)
        self.jobs[job.identifier] = job
        self._cancels[job.identifier] = cancel
        self._runners[job.identifier] = runner
        self.pool.start(runner)
        return True

    def cancel(self, identifier: int) -> bool:
        """v1.48.0: cancel one queued / running job. False when it is not in the queue."""
        if identifier not in self.jobs:
            return False
        event = self._cancels.get(identifier)
        if event is not None:
            event.set()
        if identifier not in self.running:
            runner = self._runners.get(identifier)
            taken = False
            try:
                taken = runner is not None and self.pool.tryTake(runner)
            except RuntimeError:     # already picked up and deleted by the pool
                taken = False
            if taken:                # never started: finish it now (the worker will not)
                job = self.jobs[identifier]
                self._finished(identifier, JobResult(False, error="cancelled", asset=job.asset))
        return True

    def shutdown(self, wait_ms: int = 3000) -> None:
        """Stop: queued jobs are dropped, running ones are cancelled at their next progress tick."""
        for event in list(self._cancels.values()):
            event.set()
        self.pool.clear()
        self.pool.waitForDone(wait_ms)

    def wait(self, ms: int = 30000) -> bool:
        return self.pool.waitForDone(ms)

    def _started(self, identifier: int) -> None:
        if identifier not in self.jobs:
            return
        self.running.add(identifier)
        self.progress[identifier] = 0
        self.jobStarted.emit(identifier)

    def _progress(self, identifier: int, percent: int) -> None:
        if identifier in self.jobs:
            self.progress[identifier] = percent
            if percent > 0 and self.notes.get(identifier):
                self.notes.pop(identifier, None)     # bytes are flowing again: drop the retry / offline note
                self.jobStatus.emit(identifier, "")
            self.jobProgress.emit(identifier, percent)

    def _status(self, identifier: int, text: str) -> None:
        if identifier not in self.jobs:
            return
        if text:
            self.notes[identifier] = text
        else:
            self.notes.pop(identifier, None)
        self.jobStatus.emit(identifier, text)

    def _finished(self, identifier: int, result: JobResult) -> None:
        if identifier not in self.jobs:
            return                   # a cancelled-and-taken job whose late signal arrives (cannot happen; safe)
        self.jobs.pop(identifier, None)
        self.running.discard(identifier)
        self.progress.pop(identifier, None)
        self.notes.pop(identifier, None)
        self._cancels.pop(identifier, None)
        self._runners.pop(identifier, None)
        self.jobFinished.emit(identifier, result)
