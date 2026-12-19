"""v1.48.1 standalone yt-dlp.exe (like Clipro's bin\\yt-dlp.exe): downloads AND profile listings run the official
yt-dlp executable as a subprocess instead of the Python ``yt_dlp`` library. Qt-free.

- Location: ``<data dir>\\tools\\yt-dlp.exe`` (``creator_store.data_dir()``, CMP_DATA_DIR-aware). Clipro keeps it in
  ``bin\\`` next to the app and pins it by SHA-256; CMP downloads the official GitHub release and checks it against
  that release's ``SHA2-256SUMS`` + the "MZ" PE header + a ``--version`` run before it replaces anything.
- Auto-update: ``start_background_update()`` (main.py, after the splash's first steps) runs ONE daemon thread:
  missing exe -> install the latest release; older than the latest release -> download it next to the old one and
  swap it in atomically (``os.replace``). Never blocks startup; every failure is silent and goes to
  ``<data dir>\\logs\\ytdlp.log``. No swap while a download / listing process is running.
- Fallback: when the exe is missing or broken (``--version`` fails) ``youtube_dl_class()`` returns the library's
  ``yt_dlp.YoutubeDL``, so nothing breaks. ``CMP_YTDLP_BACKEND=library`` forces the library.
- ``ExeYoutubeDL`` is a small stand-in with the part of the ``YoutubeDL`` API CMP uses (context manager,
  ``cookiejar.set_cookie``, ``params``, ``extract_info(url, download, process)``, ``prepare_filename``), so
  ``downloader`` / ``online_videos`` keep their code paths: the options dict is turned into command-line flags
  (``opts_to_args``). Progress comes from ``--newline --progress-template`` lines and is fed to the same
  ``progress_hooks``; the final info is printed with ``--print after_move:%()j``. Listings use ``-j`` with
  ``--flat-playlist`` / ``--lazy-playlist`` and are read line by line (``process=False`` = lazy, the process is
  killed as soon as the scan stops).
- Cookies (Settings > Platform Accounts) are written to a Netscape cookie file in a private temp folder for the
  run only and deleted right after the process ends (never logged, never kept). TikTok gets ``--impersonate chrome``
  when the exe lists the chrome target (the official exe bundles curl_cffi).
"""

from __future__ import annotations

import hashlib
import http.cookiejar
import json
import logging
import os
import queue
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from pathlib import Path

GITHUB_LATEST = "https://api.github.com/repos/yt-dlp/yt-dlp/releases/latest"
DOWNLOAD_URL = "https://github.com/yt-dlp/yt-dlp/releases/download/{tag}/{asset}"
EXE_NAME = "yt-dlp.exe" if sys.platform == "win32" else "yt-dlp"
ASSET_NAME = "yt-dlp.exe" if sys.platform == "win32" else "yt-dlp_linux"
PROGRESS_TAG = "CMPP"
INFO_TAG = "CMPJ"
PROGRESS_TEMPLATE = (f"download:{PROGRESS_TAG} %(progress.status)s|%(progress.downloaded_bytes)s|"
                     "%(progress.total_bytes)s|%(progress.total_bytes_estimate)s")
NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0
_lock = threading.RLock()
_version_cache: dict[str, tuple[float, str]] = {}
_impersonate_cache: dict[str, bool] = {}
_active = 0                                  # running exe processes (no swap while > 0)
_update_state = {"running": False, "last": "", "error": ""}
log = logging.getLogger("cmp.ytdlp")


# ---------------------------------------------------------------- paths / logging
def tools_dir() -> Path:
    from app.storage.creator_store import data_dir

    return Path(data_dir()) / "tools"


def exe_path() -> Path:
    override = os.environ.get("CMP_YTDLP_EXE", "").strip()
    return Path(override) if override else tools_dir() / EXE_NAME


def _log(message: str) -> None:
    """One line in <data dir>/logs/ytdlp.log (never a cookie / token; failures only say what failed)."""
    try:
        from app.storage.creator_store import data_dir

        folder = Path(data_dir()) / "logs"
        folder.mkdir(parents=True, exist_ok=True)
        with open(folder / "ytdlp.log", "a", encoding="utf-8") as handle:
            handle.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {message}\n")
    except OSError:
        pass
    log.info(message)


def _run(args: list[str], timeout: float = 60) -> subprocess.CompletedProcess:
    return subprocess.run(args, capture_output=True, timeout=timeout, creationflags=NO_WINDOW,
                          env=_child_env(), stdin=subprocess.DEVNULL)


def _child_env() -> dict:
    env = dict(os.environ)
    env["PYTHONUTF8"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    return env


# ---------------------------------------------------------------- version
def version_key(text: str) -> tuple[int, ...]:
    """'2026.11.23' / '2026.11.23.1' -> (2026, 11, 23, 0 / 1). Unknown -> ()."""
    numbers = re.findall(r"\d+", text or "")
    if len(numbers) < 3:
        return ()
    values = [int(n) for n in numbers[:4]]
    return tuple(values + [0] * (4 - len(values)))


def installed_version(path: Path | None = None) -> str:
    """``yt-dlp.exe --version`` ('' = missing / broken). Cached per file mtime."""
    path = Path(path or exe_path())
    try:
        stamp = path.stat().st_mtime
    except OSError:
        return ""
    with _lock:
        cached = _version_cache.get(str(path))
        if cached and cached[0] == stamp:
            return cached[1]
    try:
        result = _run([str(path), "--version"], timeout=60)
        text = result.stdout.decode("utf-8", "replace").strip().splitlines()
        version = text[-1].strip() if result.returncode == 0 and text else ""
    except (OSError, subprocess.SubprocessError):
        version = ""
    if not version_key(version):
        version = ""
    with _lock:
        _version_cache[str(path)] = (stamp, version)
    return version


def exe_usable() -> bool:
    return bool(installed_version())


def backend() -> str:
    """'exe' or 'library' (what the next download / listing uses)."""
    if os.environ.get("CMP_YTDLP_BACKEND", "").strip().lower() == "library":
        return "library"
    return "exe" if exe_usable() else "library"


def youtube_dl_class():
    """The class downloads / listings use: ``ExeYoutubeDL`` when the exe works, else the library (fallback)."""
    if backend() == "exe":
        return ExeYoutubeDL
    import yt_dlp

    return yt_dlp.YoutubeDL


def supports_impersonate(target: str = "chrome") -> bool:
    path = exe_path()
    key = f"{path}|{installed_version(path)}|{target}"
    with _lock:
        if key in _impersonate_cache:
            return _impersonate_cache[key]
    ok = False
    try:
        result = _run([str(path), "--ignore-config", "--list-impersonate-targets"], timeout=60)
        for line in result.stdout.decode("utf-8", "replace").splitlines():
            if line.strip().lower().startswith(target) and "unavailable" not in line.lower():
                ok = True
                break
    except (OSError, subprocess.SubprocessError):
        ok = False
    with _lock:
        _impersonate_cache[key] = ok
    return ok


# ---------------------------------------------------------------- install / update
def _http_get(url: str, timeout: float = 30) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": "CreatorManagerPro", "Accept": "*/*"})
    with urllib.request.urlopen(request, timeout=timeout) as response:   # noqa: S310 - fixed https URLs
        return response.read()


def latest_release(fetch=_http_get) -> str:
    """Tag of the latest official release, e.g. '2026.12.10'."""
    data = json.loads(fetch(GITHUB_LATEST, 20).decode("utf-8"))
    tag = str(data.get("tag_name") or "").strip()
    if not version_key(tag):
        raise ValueError("no release tag")
    return tag


def expected_sha256(tag: str, fetch=_http_get) -> str:
    text = fetch(DOWNLOAD_URL.format(tag=tag, asset="SHA2-256SUMS"), 30).decode("utf-8", "replace")
    for line in text.splitlines():
        parts = line.split()
        if len(parts) == 2 and parts[1].lstrip("*") == ASSET_NAME and re.fullmatch(r"[0-9a-fA-F]{64}", parts[0]):
            return parts[0].lower()
    raise ValueError("no checksum for the asset")


def install_release(tag: str, fetch=_http_get, target: Path | None = None) -> str:
    """Download ``tag``, verify it (SHA-256 of the release, PE header, ``--version``) and swap it in atomically.
    Returns the installed version. Raises on any problem (the old exe is kept)."""
    target = Path(target or exe_path())
    target.parent.mkdir(parents=True, exist_ok=True)
    want = expected_sha256(tag, fetch)
    blob = fetch(DOWNLOAD_URL.format(tag=tag, asset=ASSET_NAME), 300)
    if hashlib.sha256(blob).hexdigest() != want:
        raise ValueError("SHA-256 mismatch")
    if sys.platform == "win32" and not blob.startswith(b"MZ"):
        raise ValueError("not a Windows executable")
    temp = target.with_name(f"{target.name}.new-{os.getpid()}")
    temp.write_bytes(blob)
    try:
        if sys.platform != "win32":
            temp.chmod(0o755)
        got = installed_version(temp)
        if version_key(got) != version_key(tag):
            raise ValueError(f"the new file reports version {got or 'none'}")
        last = None
        for _ in range(10):
            with _lock:
                busy = _active > 0
            if not busy:
                try:
                    os.replace(temp, target)
                    last = None
                    break
                except OSError as error:       # the old exe is still running (Windows locks it)
                    last = error
            time.sleep(1.0)
        if last is not None or temp.exists():
            raise OSError(f"could not replace the old yt-dlp.exe ({last or 'busy'})")
    finally:
        if temp.exists():
            try:
                temp.unlink()
            except OSError:
                pass
    with _lock:
        _version_cache.pop(str(target), None)
        _impersonate_cache.clear()
    return installed_version(target)


def check_and_update(fetch=_http_get, force: bool = False) -> dict:
    """Install when missing, update when older than the latest release. Never raises.
    Returns {'action': 'installed'|'updated'|'current'|'failed', 'version': str, 'latest': str, 'error': str}."""
    current = installed_version()
    result = {"action": "failed", "version": current, "latest": "", "error": ""}
    try:
        latest = latest_release(fetch)
        result["latest"] = latest
        if current and not force and version_key(current) >= version_key(latest):
            result["action"] = "current"
            _log(f"yt-dlp {current} is up to date")
            return result
        result["version"] = install_release(latest, fetch)
        result["action"] = "updated" if current else "installed"
        _log(f"yt-dlp {result['action']}: {current or 'none'} -> {result['version']}")
    except Exception as error:  # noqa: BLE001 - silent + logged, the app keeps working (library fallback)
        result["error"] = str(error)[:200]
        _log(f"yt-dlp update failed: {result['error']}")
    return result


def update_state() -> dict:
    with _lock:
        return dict(_update_state)


def start_background_update(done=None, force: bool = False) -> threading.Thread | None:
    """One daemon thread (startup or Settings > Download > Update now). ``done(result)`` runs on that thread.
    ``CMP_NO_YTDLP_UPDATE=1`` turns the startup check off."""
    if not force and os.environ.get("CMP_NO_YTDLP_UPDATE", "").strip().lower() in ("1", "true", "yes", "on"):
        return None
    with _lock:
        if _update_state["running"]:
            return None
        _update_state["running"] = True

    def work():
        result = {"action": "failed", "version": "", "latest": "", "error": "unexpected"}
        try:
            result = check_and_update(force=False)
        finally:
            with _lock:
                _update_state.update(running=False, last=result.get("action", ""), error=result.get("error", ""))
            if done is not None:
                try:
                    done(result)
                except Exception:  # noqa: BLE001
                    pass

    thread = threading.Thread(target=work, name="cmp-ytdlp-update", daemon=True)
    thread.start()
    return thread


# ---------------------------------------------------------------- options -> command line
def _target_name(value) -> str:
    text = str(value or "").strip()
    if not text:
        return ""
    return text.split(":")[0].split("-")[0].lower() or "chrome"


def opts_to_args(opts: dict) -> list[str]:
    """The YoutubeDL options CMP uses, as yt-dlp command-line flags (unknown keys are ignored)."""
    args: list[str] = ["--ignore-config", "--no-color", "--encoding", "utf-8"]
    get = opts.get
    if get("format"):
        args += ["-f", str(get("format"))]
    if get("outtmpl"):
        args += ["-o", str(get("outtmpl"))]
    for key, flag in (("retries", "--retries"), ("fragment_retries", "--fragment-retries"),
                      ("extractor_retries", "--extractor-retries"), ("socket_timeout", "--socket-timeout"),
                      ("concurrent_fragment_downloads", "-N")):
        if get(key) is not None:
            args += [flag, str(get(key))]
    if get("ignoreerrors"):
        args.append("-i")
    if get("ignore_no_formats_error"):
        args.append("--ignore-no-formats-error")     # v1.51.0 stats pass: counts of a video with no formats
    if get("noplaylist"):
        args.append("--no-playlist")
    if get("nooverwrites"):
        args.append("--no-overwrites")
    if get("windowsfilenames"):
        args.append("--windows-filenames")
    if get("outtmpl_na_placeholder"):
        args += ["--output-na-placeholder", str(get("outtmpl_na_placeholder"))]
    if get("merge_output_format"):
        args += ["--merge-output-format", str(get("merge_output_format"))]
    if get("ffmpeg_location"):
        args += ["--ffmpeg-location", str(get("ffmpeg_location"))]
    if get("format_sort"):
        args += ["-S", ",".join(str(item) for item in get("format_sort"))]
        if get("format_sort_force"):
            args.append("--format-sort-force")
    for component in sorted(get("remote_components") or ()):
        args += ["--remote-components", str(component)]
    for runtime in (get("js_runtimes") or {}):
        args += ["--js-runtimes", str(runtime)]
    for processor in get("postprocessors") or ():
        if isinstance(processor, dict) and processor.get("key") == "FFmpegVideoRemuxer":
            args += ["--remux-video", str(processor.get("preferedformat") or "mp4")]
    for name, value in (get("http_headers") or {}).items():
        if name.lower() == "user-agent":
            args += ["--user-agent", str(value)]
        else:
            args += ["--add-header", f"{name}:{value}"]
    for extractor, values in (get("extractor_args") or {}).items():
        parts = [f"{key}={','.join(str(v) for v in (vals if isinstance(vals, (list, tuple)) else [vals]))}"
                 for key, vals in (values or {}).items()]
        if parts:
            args += ["--extractor-args", f"{extractor}:{';'.join(parts)}"]
    target = _target_name(get("impersonate"))
    if target and supports_impersonate(target):
        args += ["--impersonate", target]
    if get("playlistend"):
        args += ["-I", f":{int(get('playlistend'))}"]
    if get("extract_flat"):
        args.append("--flat-playlist")
    if get("lazy_playlist"):
        args.append("--lazy-playlist")
    return args


def write_cookie_file(cookies, folder: str) -> str:
    """Netscape cookie file for one run ('' = no cookies). The caller deletes ``folder`` right after the run."""
    cookies = list(cookies or [])
    if not cookies:
        return ""
    path = os.path.join(folder, "cookies.txt")
    jar = http.cookiejar.MozillaCookieJar(path)
    for cookie in cookies:
        jar.set_cookie(cookie)
    jar.save(ignore_discard=True, ignore_expires=True)
    return path


class ExeError(Exception):
    pass


class _CookieBag:
    def __init__(self):
        self.cookies: list = []

    def set_cookie(self, cookie) -> None:
        self.cookies.append(cookie)

    def __iter__(self):
        return iter(self.cookies)


def _error_from(lines: list[str]) -> str:
    errors = [line.strip() for line in lines if line.strip().startswith("ERROR")]
    if errors:
        return errors[-1]
    tail = [line.strip() for line in lines if line.strip()]
    return tail[-1] if tail else "yt-dlp failed"


class ExeYoutubeDL:
    """The ``yt_dlp.YoutubeDL`` subset CMP uses, run through the standalone exe (see the module docstring)."""

    def __init__(self, params: dict | None = None):
        self.params = dict(params or {})
        self.cookiejar = _CookieBag()
        self.cancel_event = None          # downloader sets it: stops the process even before the first progress tick
        self._procs: list[subprocess.Popen] = []
        self._temp_dirs: list[str] = []

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        self.close()
        return False

    def close(self) -> None:
        for proc in self._procs:
            _kill(proc)
        self._procs.clear()
        for folder in self._temp_dirs:
            shutil.rmtree(folder, ignore_errors=True)
        self._temp_dirs.clear()

    # ------------------------------------------------------------ helpers
    def _command(self, extra: list[str], url: str) -> tuple[list[str], str]:
        folder = tempfile.mkdtemp(prefix="cmp_ytdlp_")
        self._temp_dirs.append(folder)
        args = [str(exe_path()), *opts_to_args(self.params), "--cache-dir", os.path.join(str(tools_dir()), "cache")]
        cookie_file = write_cookie_file(self.cookiejar, folder)
        if cookie_file:
            args += ["--cookies", cookie_file]
        return [*args, *extra, "--", url], folder

    def _start(self, command: list[str]) -> subprocess.Popen:
        global _active
        proc = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                                creationflags=NO_WINDOW, env=_child_env())
        with _lock:
            _active += 1
        proc._cmp_counted = True  # noqa: SLF001
        self._procs.append(proc)
        return proc

    def _lines(self, proc: subprocess.Popen):
        """Output lines (stdout + stderr merged), polling the cancel event every 0.2 s."""
        lines: queue.Queue = queue.Queue()

        def pump():
            try:
                for raw in iter(proc.stdout.readline, b""):
                    lines.put(raw.decode("utf-8", "replace").rstrip("\r\n"))
            except (OSError, ValueError):
                pass
            lines.put(None)

        threading.Thread(target=pump, daemon=True).start()
        while True:
            if self.cancel_event is not None and self.cancel_event.is_set():
                _kill(proc)
                from app.services.downloader import Cancelled

                raise Cancelled("Cancelled by user")
            try:
                line = lines.get(timeout=0.2)
            except queue.Empty:
                continue
            if line is None:
                return
            yield line

    def _finish(self, proc: subprocess.Popen) -> int:
        try:
            code = proc.wait(timeout=30)
        except subprocess.TimeoutExpired:
            _kill(proc)
            code = -1
        _release(proc)
        return code

    # ------------------------------------------------------------ API
    def extract_info(self, url: str, download: bool = True, process: bool = True, **_kwargs):
        if download:
            return self._download(url)
        return self._list(url, lazy=not process)

    def _download(self, url: str) -> dict:
        command, _folder = self._command(["--newline", "--progress", "--progress-template", PROGRESS_TEMPLATE,
                                          "--print", f"after_move:{INFO_TAG} %()j", "--no-simulate"], url)
        proc = self._start(command)
        hooks = list(self.params.get("progress_hooks") or [])
        info: dict = {}
        other: list[str] = []
        try:
            for line in self._lines(proc):
                if line.startswith(PROGRESS_TAG + " "):
                    data = _progress_data(line[len(PROGRESS_TAG) + 1:])
                    for hook in hooks:
                        hook(data)                 # may raise Cancelled
                elif line.startswith(INFO_TAG + " "):
                    try:
                        info = json.loads(line[len(INFO_TAG) + 1:])
                    except ValueError:
                        pass
                else:
                    other.append(line)
                    del other[:-60]
        except BaseException:
            _kill(proc)
            _release(proc)
            raise
        code = self._finish(proc)
        if not info:
            raise ExeError(_error_from(other) if code else "the download finished but no video file was found")
        return info

    def _list(self, url: str, lazy: bool):
        command, _folder = self._command(["-j"], url)
        proc = self._start(command)
        other: list[str] = []
        stream = self._lines(proc)

        def records():
            for line in stream:
                text = line.strip()
                if text.startswith("{"):
                    try:
                        yield json.loads(text)
                    except ValueError:
                        continue
                else:
                    other.append(text)
                    del other[:-60]

        rows = records()
        first = next(rows, None)
        if first is None:
            code = self._finish(proc)
            if code:
                raise ExeError(_error_from(other))
            return {"_type": "playlist", "entries": []}
        if not _is_entry(first):
            for _ in rows:                         # a single video: drain and stop
                pass
            self._finish(proc)
            return first

        def entries():
            try:
                yield first
                yield from rows
            finally:
                _kill(proc)
                _release(proc)

        if lazy:
            return {"_type": "playlist", "id": first.get("playlist_id"), "title": first.get("playlist_title"),
                    "webpage_url": url, "entries": entries()}
        listed = list(entries())
        return {"_type": "playlist", "id": first.get("playlist_id"), "title": first.get("playlist_title"),
                "webpage_url": url, "entries": listed}

    def prepare_filename(self, info: dict) -> str:
        return str(info.get("filepath") or info.get("_filename") or "")


def _is_entry(record: dict) -> bool:
    """A flat-playlist line (part of a listing) rather than the info of one single video."""
    return bool(record.get("playlist_id") or record.get("playlist_index") or record.get("_type") == "url"
                or record.get("playlist"))


def _number(text: str) -> float:
    try:
        return float(text)
    except (TypeError, ValueError):
        return 0.0


def _progress_data(text: str) -> dict:
    status, *rest = (text.split("|") + ["", "", ""])[:4]
    done, total, estimate = (_number(value) for value in rest)
    return {"status": status.strip() or "downloading", "downloaded_bytes": done,
            "total_bytes": total or None, "total_bytes_estimate": estimate or None}


def _kill(proc: subprocess.Popen) -> None:
    """Stop the run. On Windows the whole process TREE (the official yt-dlp.exe is a one-file bundle: its launcher
    starts a child that would keep downloading when only the launcher is killed)."""
    try:
        if proc.poll() is None:
            if sys.platform == "win32":
                try:
                    subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"], capture_output=True, timeout=15,
                                   creationflags=NO_WINDOW, stdin=subprocess.DEVNULL)
                except (OSError, subprocess.SubprocessError):
                    pass
            if proc.poll() is None:
                proc.kill()
            proc.wait(timeout=10)
    except (OSError, subprocess.SubprocessError):
        pass
    _release(proc)


def _release(proc: subprocess.Popen) -> None:
    global _active
    if proc.poll() is not None and proc.stdout is not None:
        try:
            proc.stdout.close()
        except (OSError, ValueError):
            pass
    if getattr(proc, "_cmp_counted", False):
        proc._cmp_counted = False  # noqa: SLF001
        with _lock:
            _active = max(0, _active - 1)
