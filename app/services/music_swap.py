"""v1.65.0 Music Swap: after a video downloads, check it for copyrighted background music and replace it with new
AI music (or mute it / only mark it). Port of the owner's MusicSwap AI tool (``D:\\musicswap``, v1.13).

The engine code (Demucs separation, local + Gemini web detection, Fal.ai Stable Audio 3 / MiniMax Music 2, the
mixer) is bundled in CMP as ``music_engine/`` (v1.65.1, owner: the main PC has no MusicSwap folder). Its heavy
libraries (torch CUDA ~2.5 GB, Demucs, librosa, Playwright) live in their own venv at
``<data dir>\\music_engine\\venv``, made by Settings > Music Swap > Install engine (``install_engine``), plus
ffmpeg/ffprobe in ``<data dir>\\tools``. CMP runs ``music_swap_bridge.py`` with that Python (one video at a time -
the GPU is shared) and reads its ``PROGRESS`` / ``RESULT`` lines. ``engine_dir`` '' = the bundled engine; a folder =
an outside MusicSwap AI install (``<folder>\\.venv``). Keys (Fal.ai) and the Gemini login are the engine's own (Windows Credential Manager /
its Gemini Chrome profile); ``set_fal_key`` writes the key there.

Settings (``music_swap/*`` in CMP's settings): auto, mode (replace | mute | mark), keep_original, engine_dir,
separator, threshold, use_gemini, provider, vocal_provider, music_gain, duck, crossfade, match_loudness.

Result on the video row (``videos.music_status`` / ``music_note``): Checking · Swapping · New music · Muted ·
Music found · No music · Failed · Paused. A new track is written INTO the downloaded file (same file, so the
v1.60 hard links in the other assets' folders get it too); the original goes to ``<folder>\\Originals\\`` first.
"""

from __future__ import annotations

import json
import os
import queue as _queue
import shutil
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

from PySide6.QtCore import QObject, Signal

from app.services import download_settings as ds

BRIDGE = Path(__file__).with_name("music_swap_bridge.py")
DEFAULTS = {"auto": True, "mode": "replace", "keep_original": True, "engine_dir": "",
            "separator": "demucs", "threshold": -32.0, "use_gemini": True, "provider": "fal_sa3",
            "vocal_provider": "fal_minimax2", "music_gain": -1.0, "duck": -5.0, "crossfade": 0.25,
            "match_loudness": True}
MODES = (("replace", "Replace with new music"), ("mute", "Mute music only"), ("mark", "Only mark it"))
SEPARATORS = (("demucs", "Demucs (GPU)"), ("roformer", "BS-RoFormer (cleaner voice)"))
PROVIDERS = (("fal_sa3", "Fal.ai Stable Audio 3 Small"), ("fal_sa3m", "Fal.ai Stable Audio 3 Medium"),
             ("fal_ace", "Fal.ai ACE-Step"), ("kie_suno", "Kie.ai Suno"), ("offline_test", "Offline test beat (free)"))
VOCAL_PROVIDERS = (("fal_minimax2", "MiniMax Music 2"), ("fal_lyria3", "Lyria 3"), ("fal_ace", "ACE-Step"))
PRICE = {"fal_sa3": "About $0.02 per video", "fal_sa3m": "About $0.04 per video", "fal_ace": "About $0.01 per video",
         "kie_suno": "Kie.ai credits per song", "offline_test": "Free (test beat only)"}
STATUS_KIND = {"New music": "ok", "Muted": "muted", "Music found": "warn", "No music": "muted", "Failed": "bad",
               "Paused": "warn", "Checking": "busy", "Swapping": "busy", "Waiting": "busy"}
NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0


# ---------------------------------------------------------------- settings
def value(name: str):
    default = DEFAULTS[name]
    raw = ds._get(f"music_swap/{name}", None)
    if raw is None or raw == "":
        return default
    if isinstance(default, bool):
        return ds._bool(raw)
    if isinstance(default, float):
        try:
            return float(raw)
        except (TypeError, ValueError):
            return default
    return str(raw)


def set_value(name: str, new) -> None:
    if name in DEFAULTS:
        ds._set(f"music_swap/{name}", ("true" if new else "false") if isinstance(DEFAULTS[name], bool) else new)


def values() -> dict:
    return {name: value(name) for name in DEFAULTS}


def engine_opts(settings: dict | None = None) -> dict:
    """CMP's Music Swap values under the engine's own setting names."""
    v = settings or values()
    return {"separator": v["separator"], "music_threshold_db": float(v["threshold"]), "use_gemini": bool(v["use_gemini"]),
            "provider": v["provider"], "vocal_provider": v["vocal_provider"], "music_gain_db": float(v["music_gain"]),
            "duck_db": float(v["duck"]), "crossfade_s": float(v["crossfade"]),
            "match_original_loudness": bool(v["match_loudness"])}


# ---------------------------------------------------------------- engine
REPO = Path(__file__).resolve().parents[2]
BUILTIN = REPO / "music_engine"


def _folder(folder: str | None) -> str:
    return value("engine_dir") if folder is None else folder


def venv_dir() -> Path:
    from app.storage.creator_store import data_dir

    return Path(data_dir()) / "music_engine" / "venv"


def tools_dir() -> Path:
    from app.storage.creator_store import data_dir

    return Path(data_dir()) / "tools"


def engine_python(folder: str | None = None) -> str:
    folder = _folder(folder)
    base = venv_dir() if not folder else Path(folder) / ".venv"
    for rel in (r"Scripts\python.exe", "bin/python"):
        candidate = base / rel
        if candidate.is_file():
            return str(candidate)
    return ""


def engine_arg(folder: str | None = None) -> str:
    return _folder(folder) or "builtin"


def engine_cwd(folder: str | None = None) -> str:
    return _folder(folder) or str(REPO)


def ffprobe_dir(folder: str | None = None) -> str:
    """A folder with ffmpeg.exe + ffprobe.exe for the engine (it needs both): PATH, the engine's own ffmpeg\\bin,
    CMP's <data dir>\\tools, WinGet packages, Clipro's bin."""
    found = shutil.which("ffprobe")
    if found:
        return str(Path(found).parent)
    folder = _folder(folder)
    places = [Path(folder or BUILTIN) / "ffmpeg" / "bin"]
    try:
        places.append(tools_dir())
    except Exception:  # noqa: BLE001
        pass
    local = os.environ.get("LOCALAPPDATA", "")
    if local:
        places.append(Path(local) / "Clipro" / "bin")
        packages = Path(local) / "Microsoft" / "WinGet" / "Packages"
        if packages.is_dir():
            places.extend(p.parent for p in packages.glob("*ffmpeg*/*/bin/ffprobe.exe"))
    for place in places:
        if (place / "ffprobe.exe").is_file() or (place / "ffprobe").is_file():
            return str(place)
    return ""


def engine_env(folder: str | None = None) -> dict:
    env = dict(os.environ)
    extra = ffprobe_dir(folder)
    if extra:
        env["PATH"] = extra + os.pathsep + env.get("PATH", "")
    env["PYTHONIOENCODING"] = "utf-8"
    return env


def engine_ready(folder: str | None = None) -> bool:
    folder = _folder(folder)
    code = (BUILTIN / "core") if not folder else (Path(folder) / "app" / "core")
    return bool(engine_python(folder)) and (code / "pipeline.py").is_file()


def parse_line(line: str):
    """('progress', fraction, text) | ('result', dict) | ('log', text) | None."""
    line = (line or "").rstrip("\r\n")
    if line.startswith("PROGRESS "):
        parts = line[9:].split(" ", 1)
        try:
            return ("progress", max(0.0, min(1.0, float(parts[0]))), parts[1] if len(parts) > 1 else "")
        except ValueError:
            return None
    if line.startswith("RESULT "):
        try:
            return ("result", json.loads(line[7:]))
        except ValueError:
            return ("result", {"error": "bad engine answer", "music": False})
    if line.startswith("LOG "):
        return ("log", line[4:])
    return None


def _bridge(command: str, *extra: str, folder: str | None = None, stdin: str | None = None, timeout: int = 180,
            runner=None) -> dict:
    folder = _folder(folder)
    python = engine_python(folder)
    if not python:
        return {"ok": False, "error": "not installed"}
    args = [python, str(BRIDGE), command, "--engine", engine_arg(folder), *extra]
    run = runner or subprocess.run
    try:
        done = run(args, input=stdin, capture_output=True, text=True, encoding="utf-8", errors="replace",
                   timeout=timeout, creationflags=NO_WINDOW, cwd=engine_cwd(folder), env=engine_env(folder))
    except Exception as error:  # noqa: BLE001
        return {"ok": False, "error": str(error)[:300]}
    for line in reversed((done.stdout or "").splitlines()):
        parsed = parse_line(line)
        if parsed and parsed[0] == "result":
            return parsed[1]
    return {"ok": False, "error": ((done.stderr or "").strip().splitlines() or ["no answer"])[-1][:300]}


def status(folder: str | None = None, runner=None) -> dict:
    """GPU, CUDA, Fal.ai key present, engine version. Blocking (a few seconds: imports torch)."""
    info = _bridge("status", folder=folder, runner=runner)
    info["ffprobe"] = bool(ffprobe_dir(folder))
    return info


def gemini_login(folder: str | None = None, runner=None) -> dict:
    """Opens the engine's own Gemini window (sign in, then close it). Blocking until the window closes."""
    return _bridge("gemini-login", folder=folder, timeout=1800, runner=runner)


def set_fal_key(key: str, folder: str | None = None, runner=None) -> bool:
    return bool(_bridge("set-key", "--name", "fal_key", folder=folder, stdin=key, timeout=60, runner=runner).get("ok"))


def run_swap(path: str, mode: str | None = None, on_progress=None, cancel: threading.Event | None = None,
             folder: str | None = None, settings: dict | None = None, popen=None) -> dict:
    """Run the engine on one video. Blocking - call it from a worker thread."""
    settings = settings or values()
    folder = settings["engine_dir"] if folder is None else folder
    python = engine_python(folder)
    if not python:
        return {"music": False, "error": "Music Swap engine not installed (Settings > Music Swap > Install engine)"}
    out_dir = tempfile.mkdtemp(prefix="cmp_musicswap_")
    args = [python, str(BRIDGE), "run", "--engine", engine_arg(folder), "--video", str(path), "--mode", mode or settings["mode"],
            "--out", out_dir, "--opts", json.dumps(engine_opts(settings))]
    start = popen or subprocess.Popen
    result: dict = {"music": False, "error": "engine stopped"}
    try:
        process = start(args, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8",
                        errors="replace", creationflags=NO_WINDOW, cwd=engine_cwd(folder), env=engine_env(folder))
    except Exception as error:  # noqa: BLE001
        return {"music": False, "error": str(error)[:300]}
    for line in process.stdout:
        if cancel is not None and cancel.is_set():
            process.kill()
            result = {"music": False, "error": "cancelled"}
            break
        parsed = parse_line(line)
        if parsed is None:
            continue
        if parsed[0] == "progress" and on_progress:
            on_progress(parsed[1], parsed[2])
        elif parsed[0] == "result":
            result = parsed[1]
    process.wait()
    result["out_dir"] = out_dir
    return result


# ---------------------------------------------------------------- install (Settings > Music Swap > Install engine)
FFMPEG_ZIP = "https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip"
TORCH_INDEX = "https://download.pytorch.org/whl/cu128"


def base_python() -> list[str]:
    """A Python 3.11-3.13 to make the venv from: CMP's own base interpreter, else the py launcher."""
    base = getattr(sys, "_base_executable", "") or sys.executable
    if (3, 11) <= sys.version_info[:2] <= (3, 13) and base and Path(base).is_file():
        return [base]
    for version in ("3.12", "3.11", "3.13"):
        try:
            if subprocess.run(["py", f"-{version}", "-c", "import sys"], capture_output=True, timeout=30,
                              creationflags=NO_WINDOW).returncode == 0:
                return ["py", f"-{version}"]
        except Exception:  # noqa: BLE001
            break
    return []


def install_steps() -> list[tuple[str, list[str] | None]]:
    """(label, command) - command None = an in-process step (ffmpeg download)."""
    venv = venv_dir()
    python = str(venv / "Scripts" / "python.exe") if sys.platform == "win32" else str(venv / "bin" / "python")
    pip = [python, "-m", "pip", "install", "--disable-pip-version-check"]
    return [("Creating the engine environment", [*base_python(), "-m", "venv", str(venv)]),
            ("Updating pip", [*pip, "--upgrade", "pip", "wheel", "setuptools"]),
            ("PyTorch with CUDA (~2.5 GB)", [*pip, "torch", "torchaudio", "--index-url", TORCH_INDEX]),
            ("Audio packages", [*pip, "-r", str(BUILTIN / "requirements-engine.txt")]),
            ("Demucs", [*pip, "demucs==4.0.1", "--no-deps"]),
            ("ffmpeg + ffprobe", None)]


def download_ffmpeg(on_line=None, fetch=None) -> bool:
    """gyan.dev essentials -> <data dir>/tools/ffmpeg.exe + ffprobe.exe (skipped when ffprobe is already found)."""
    if ffprobe_dir():
        return True
    import io
    import urllib.request
    import zipfile

    tools = tools_dir()
    tools.mkdir(parents=True, exist_ok=True)
    if on_line:
        on_line("Downloading ffmpeg essentials (about 100 MB)…")
    data = fetch(FFMPEG_ZIP) if fetch else urllib.request.urlopen(FFMPEG_ZIP, timeout=600).read()
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        for name in archive.namelist():
            base = name.rsplit("/", 1)[-1].lower()
            if "/bin/" in name and base in ("ffmpeg.exe", "ffprobe.exe"):
                (tools / base).write_bytes(archive.read(name))
    return (tools / "ffprobe.exe").is_file()


def install_engine(on_step=None, on_line=None, cancel: threading.Event | None = None, popen=None,
                   ffmpeg=download_ffmpeg) -> tuple[bool, str]:
    """Run every install step. Blocking - worker thread. Safe to run again (repairs / updates)."""
    steps = install_steps()
    if not steps[0][1] or steps[0][1][0] == "-m":
        return False, "Python 3.11-3.13 not found (install it from python.org with \"Add to PATH\")"
    start = popen or subprocess.Popen
    for index, (label, command) in enumerate(steps):
        if cancel is not None and cancel.is_set():
            return False, "cancelled"
        if on_step:
            on_step(index, len(steps), label)
        if command is None:
            try:
                if not ffmpeg(on_line):
                    return False, "ffmpeg download failed"
            except Exception as error:  # noqa: BLE001
                return False, f"ffmpeg: {error}"[:300]
            continue
        if index == 0 and engine_python(""):
            continue                                  # venv already there
        try:
            process = start(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8",
                            errors="replace", creationflags=NO_WINDOW, cwd=str(REPO))
        except Exception as error:  # noqa: BLE001
            return False, f"{label}: {error}"[:300]
        last = ""
        for line in process.stdout:
            if cancel is not None and cancel.is_set():
                process.kill()
                return False, "cancelled"
            line = line.strip()
            if line:
                last = line
                if on_line:
                    on_line(line[:160])
        if process.wait() != 0:
            return False, f"{label} failed: {last}"[:300]
    return True, "installed"


def apply_output(path: str, output: str, keep_original: bool = True, also=()) -> str:
    """Put the new audio INTO the downloaded file (same file: hard links follow). Returns the Originals backup."""
    target = Path(path)
    backup = ""
    if keep_original:
        folder = target.parent / "Originals"
        folder.mkdir(exist_ok=True)
        backup_path = folder / target.name
        if not backup_path.exists():
            shutil.copy2(target, backup_path)
        backup = str(backup_path)
    shutil.copyfile(output, target)                 # truncates the same file: every hard link sees the new audio
    for other in also:
        try:
            if other and Path(other).exists() and not os.path.samefile(other, target):
                shutil.copyfile(output, other)
        except OSError:
            pass
    return backup


def outcome(result: dict, mode: str) -> tuple[str, str]:
    """(music_status, note) for a finished run (before the file is replaced)."""
    if result.get("paused"):
        return "Paused", result.get("error", "")
    if result.get("error"):
        return "Failed", result["error"]
    if not result.get("music"):
        return "No music", ""
    seconds = sum(max(0.0, float(end) - float(start)) for start, end, kind in result.get("segments", [])
                  if kind != "keep")
    profile = result.get("profile") or {}
    style = ", ".join(str(x) for x in (profile.get("genre"), f"{profile['bpm']} BPM" if profile.get("bpm") else "",
                                       profile.get("key")) if x)
    note = f"{seconds:.0f} s of music" + (f" · {style}" if style else "")
    if mode == "mark" or not result.get("output"):
        return "Music found", note
    return ("New music" if mode == "replace" else "Muted"), note


# ---------------------------------------------------------------- queue (one video at a time)
class MusicSwapQueue(QObject):
    jobStarted = Signal(int)
    jobProgress = Signal(int, float, str)
    jobFinished = Signal(int, str, str)        # video id, music status, note

    def __init__(self, store=None, runner=None, parent: QObject | None = None):
        super().__init__(parent)
        self._store = store
        self._runner = runner or run_swap
        self._jobs: _queue.Queue = _queue.Queue()
        self.pending: dict[int, str] = {}
        self.active: int | None = None
        self.cancel_event = threading.Event()
        self._thread: threading.Thread | None = None

    def store(self):
        if self._store is None:
            from app.storage.library_store import library_store

            self._store = library_store()
        return self._store

    def counts(self) -> tuple[int, int]:
        return (1 if self.active is not None else 0), len(self.pending) - (1 if self.active in self.pending else 0)

    def enqueue(self, video_id: int, path: str, mode: str | None = None, also=()) -> bool:
        if video_id in self.pending or not path:
            return False
        self.pending[video_id] = path
        self._set(video_id, "Waiting", "")
        self._jobs.put((video_id, path, mode, tuple(also)))
        if self._thread is None or not self._thread.is_alive():
            self._thread = threading.Thread(target=self._work, name="MusicSwap", daemon=True)
            self._thread.start()
        return True

    def _set(self, video_id: int, music_status: str, note: str) -> None:
        try:
            self.store().update_video(video_id, music_status=music_status, music_note=note)
        except Exception:  # noqa: BLE001
            pass

    def _work(self) -> None:
        while True:
            try:
                video_id, path, mode, also = self._jobs.get(timeout=2)
            except _queue.Empty:
                return
            self.active = video_id
            self.cancel_event.clear()
            settings = values()
            mode = mode or settings["mode"]
            self._set(video_id, "Checking", "")
            self.jobStarted.emit(video_id)

            shown = [-1]

            def progress(fraction, text, vid=video_id):
                percent = int(fraction * 100)
                if fraction >= 0.5 and mode != "mark" and percent >= shown[0] + 5:
                    shown[0] = percent
                    self._set(vid, "Swapping", f"{percent}%")
                self.jobProgress.emit(vid, fraction, text)

            try:
                result = self._runner(path, mode, progress, self.cancel_event, settings=settings)
                music_status, note = outcome(result, mode)
                if result.get("output") and music_status in ("New music", "Muted"):
                    apply_output(path, result["output"], settings["keep_original"], also)
            except Exception as error:  # noqa: BLE001
                result, music_status, note = {}, "Failed", str(error)[:300]
            finally:
                out_dir = (locals().get("result") or {}).get("out_dir")
                if out_dir:
                    shutil.rmtree(out_dir, ignore_errors=True)
            self._set(video_id, music_status, note)
            self.pending.pop(video_id, None)
            self.active = None
            self.jobFinished.emit(video_id, music_status, note)


_QUEUE: MusicSwapQueue | None = None


def music_queue() -> MusicSwapQueue:
    global _QUEUE
    if _QUEUE is None:
        _QUEUE = MusicSwapQueue()
    return _QUEUE
