"""v1.49.0 Caption pipeline step 4 "Local AI" (free, offline) + the Caption card's "Local AI" menu status. Qt-free.

Ported from Clipro (``core/local_ai.py`` hardware check + model catalog, ``core/local_caption.py`` llama-server
caption), read-only source ``D:\\clipro_v1.3_final`` (the E: clone has no Local AI yet).

What is ported: the GPU check (nvidia-smi, then the Windows display-driver registry for AMD / Intel VRAM), the
model tier for that VRAM (8 / 12 / 16 / 24 GB, under 8 GB = not supported), the "installed?" check of a models
folder, and the caption itself: ~12 frames (ffmpeg) -> llama-server (llama.cpp, OpenAI-style chat with images) ->
one ``Title emoji | #tags`` line.

What is NOT ported (heavy, owner decision pending - BACKLOG): the multi-GB model download (Hugging Face, SHA-256,
pause / resume), the CUDA engine download, Whisper speech and the YAMNet music detector. CMP finds a model folder
the owner already has (Advanced > Local AI models folder, e.g. Clipro's ``local_ai_models``) and llama-server.exe
in ``<models>\\runtime\\cuda``, ``<data dir>\\tools\\llama`` or ``<models>\\..\\bin\\llama``. Without them the
status is "Not installed" and step 4 is skipped. Nothing is ever written into that folder (the server log goes to
``<data dir>\\logs\\llama_server.log``).
"""

from __future__ import annotations

import base64
import glob
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from dataclasses import dataclass
from typing import Callable, Optional

GIB = 1024 ** 3
NO_WINDOW = 0x08000000 if os.name == "nt" else 0
FRAMES = 12
FRAME_SIDE = 448
CTX = 4096
SYSTEM = ("You write short social media titles for videos. Look only at what the frames show. "
          "Reply with exactly one line and nothing else.")
LOCAL_PROMPT = ("Write one mobile-friendly title line for this video.\n"
                "Format: [Catchy Title] [emoji emoji] | #hashtag1 #hashtag2 #hashtag3\n"
                "- Title under 60 characters, 1-3 emojis, then ' | ' and exactly {n} relevant hashtags\n"
                "- Describe only what the frames show; never use song lyrics\n"
                "- {lang}\n"
                "Return only the title line.")


class LocalAIError(RuntimeError):
    pass


# ---------------------------------------------------------------- catalog (Clipro, files of the vision model only)
@dataclass(frozen=True)
class ModelFile:
    name: str
    size: int


@dataclass(frozen=True)
class ModelTier:
    key: str
    min_vram_gib: float
    title: str
    note: str
    files: tuple

    @property
    def size(self) -> int:
        return sum(f.size for f in self.files)


_QWEN_MMPROJ = ModelFile("mmproj-Qwen3VL-8B-Instruct-Q8_0.gguf", 752289728)
CATALOG = (
    ModelTier("vram8", 7.5, "Qwen3-VL 8B (Q4)", "Best for 8 GB GPUs",
              (ModelFile("Qwen3VL-8B-Instruct-Q4_K_M.gguf", 5027784800), _QWEN_MMPROJ)),
    ModelTier("vram12", 11.0, "Qwen3-VL 8B (Q8)", "Best for 12 GB GPUs",
              (ModelFile("Qwen3VL-8B-Instruct-Q8_0.gguf", 8709519456), _QWEN_MMPROJ)),
    ModelTier("vram16", 15.0, "MiniCPM-V 4.7 (IQ3)", "Best for 16 GB GPUs",
              (ModelFile("MiniCPM-V-4_7-35B-A3B-IQ3_XS.gguf", 14483689408), ModelFile("mmproj-model-f16.gguf", 1119575840))),
    ModelTier("vram24", 22.0, "Qwen3.8 27B (Q4)", "Best for 24 GB+ GPUs",
              (ModelFile("Qwen3.8-27B-UD-Q4_K_M.gguf", 16564259744), ModelFile("mmproj-F16.gguf", 927607488))),
)


def tier_for_vram(vram_gib: float) -> Optional[ModelTier]:
    best = None
    for tier in CATALOG:
        if vram_gib >= tier.min_vram_gib:
            best = tier
    return best


# ---------------------------------------------------------------- hardware (Clipro)
@dataclass(frozen=True)
class Gpu:
    name: str
    vram_bytes: int
    vendor: str

    @property
    def vram_gib(self) -> float:
        return self.vram_bytes / GIB


def _vendor(name: str) -> str:
    low = name.lower()
    if "nvidia" in low or "geforce" in low or "rtx" in low or "quadro" in low:
        return "nvidia"
    if "amd" in low or "radeon" in low:
        return "amd"
    if "intel" in low or "arc" in low.split():
        return "intel"
    return "other"


def parse_nvidia_smi(text: str) -> list[Gpu]:
    """'NVIDIA GeForce RTX 4060, 8188' (MiB) lines -> [Gpu]."""
    gpus = []
    for line in (text or "").splitlines():
        match = re.match(r"\s*(.+?)\s*,\s*(\d+)\s*$", line)
        if match:
            gpus.append(Gpu(match.group(1), int(match.group(2)) * 1024 * 1024, "nvidia"))
    return gpus


def parse_reg_query(text: str) -> list[Gpu]:
    gpus, desc, mem = [], "", 0
    for line in (text or "").splitlines():
        stripped = line.strip()
        if stripped.startswith("HKEY_"):
            if desc and mem:
                gpus.append(Gpu(desc, mem, _vendor(desc)))
            desc, mem = "", 0
            continue
        match = re.match(r"(\S+)\s+REG_\w+\s+(.*)$", stripped)
        if not match:
            continue
        key, value = match.group(1), match.group(2).strip()
        if key == "DriverDesc":
            desc = value
        elif key == "HardwareInformation.qwMemorySize":
            try:
                mem = int(value, 16) if value.lower().startswith("0x") else int(value)
            except ValueError:
                mem = 0
    if desc and mem:
        gpus.append(Gpu(desc, mem, _vendor(desc)))
    return gpus


def _run(command: list[str], timeout: float = 8) -> str:
    return subprocess.check_output(command, text=True, encoding="utf-8", errors="ignore", timeout=timeout,
                                   stdin=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=NO_WINDOW)


_DISPLAY_CLASS = r"HKLM\SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}"


def _merge_reg(desc_text: str, mem_text: str) -> list[Gpu]:
    def by_key(text):
        result, key = {}, None
        for line in text.splitlines():
            stripped = line.strip()
            if stripped.startswith("HKEY_"):
                key = stripped
            elif key and "REG_" in stripped:
                result.setdefault(key, []).append(stripped)
        return result

    first, second = by_key(desc_text), by_key(mem_text)
    lines = []
    for key in first:
        lines.append(key)
        lines += first[key] + second.get(key, [])
    return parse_reg_query("\n".join(lines))


def detect_gpus() -> list[Gpu]:
    gpus: list[Gpu] = []
    try:
        gpus = parse_nvidia_smi(_run(["nvidia-smi", "--query-gpu=name,memory.total", "--format=csv,noheader,nounits"]))
    except Exception:  # noqa: BLE001 - no NVIDIA driver
        gpus = []
    if sys.platform == "win32":
        try:
            names = _run(["reg", "query", _DISPLAY_CLASS, "/s", "/v", "DriverDesc"])
            memory = _run(["reg", "query", _DISPLAY_CLASS, "/s", "/v", "HardwareInformation.qwMemorySize"])
            for gpu in _merge_reg(names, memory):
                if gpu.vendor != "nvidia" and not any(g.name == gpu.name for g in gpus):
                    gpus.append(gpu)
        except Exception:  # noqa: BLE001
            pass
    return gpus


@dataclass(frozen=True)
class Check:
    gpu: Optional[Gpu]
    tier: Optional[ModelTier]

    @property
    def supported(self) -> bool:
        return self.tier is not None

    def gpu_line(self) -> str:
        if not self.gpu:
            return "GPU: not found"
        return f"GPU: {self.gpu.name} · {round(self.gpu.vram_gib)} GB VRAM"


def best_gpu(gpus: list[Gpu]) -> Optional[Gpu]:
    if not gpus:
        return None
    return sorted(gpus, key=lambda g: (g.vendor == "nvidia", g.vram_bytes), reverse=True)[0]


_check_cache: dict = {}


def check_hardware(gpus: Optional[list] = None, fresh: bool = False) -> Check:
    if gpus is None and not fresh and "check" in _check_cache:
        return _check_cache["check"]
    gpu = best_gpu(detect_gpus() if gpus is None else gpus)
    result = Check(gpu, tier_for_vram(gpu.vram_gib) if gpu else None)
    if gpus is None:
        _check_cache["check"] = result
    return result


# ---------------------------------------------------------------- folders
def default_models_dir() -> str:
    from app.storage.creator_store import data_dir

    return str(data_dir() / "local_ai_models")


def models_dir(saved: str = "") -> str:
    return (saved or "").strip() or default_models_dir()


def tier_installed(folder: str, tier: ModelTier) -> bool:
    return all(os.path.isfile(os.path.join(folder, tier.key, f.name))
               and os.path.getsize(os.path.join(folder, tier.key, f.name)) == f.size for f in tier.files)


def installed_tier(folder: str, check: Check) -> Optional[ModelTier]:
    """The tier for this GPU when installed, else any smaller installed tier that still fits."""
    if not check.supported:
        return None
    fitting = [t for t in CATALOG if t.min_vram_gib <= check.tier.min_vram_gib]
    for tier in reversed(fitting):
        if tier_installed(folder, tier):
            return tier
    return None


def server_exe(vendor: str, folder: str) -> Optional[str]:
    """llama-server.exe: Clipro's CUDA engine in the models folder (NVIDIA), CMP's tools\\llama, or Clipro's
    bin\\llama next to the models folder."""
    from app.storage.creator_store import data_dir

    candidates = []
    if vendor == "nvidia":
        candidates.append(os.path.join(folder, "runtime", "cuda", "llama-server.exe"))
    subs = ["cuda", "vulkan"] if vendor == "nvidia" else ["vulkan"]
    for root in (str(data_dir() / "tools" / "llama"), os.path.join(os.path.dirname(folder.rstrip("\\/")), "bin", "llama")):
        for sub in subs:
            candidates += glob.glob(os.path.join(root, sub, "**", "llama-server.exe"), recursive=True)
    return next((path for path in candidates if os.path.isfile(path)), None)


@dataclass(frozen=True)
class Status:
    state: str          # ready | not_installed | unsupported | runtime_missing
    text: str           # pill text
    gpu_line: str
    tier: str           # model for this GPU ('' when unsupported)
    folder: str
    detail: str = ""

    @property
    def ready(self) -> bool:
        return self.state == "ready"


def status(saved_folder: str = "", check: Optional[Check] = None) -> Status:
    """What the Local AI menu shows. Never raises."""
    folder = models_dir(saved_folder)
    try:
        check = check or check_hardware()
    except Exception:  # noqa: BLE001
        check = Check(None, None)
    tier_name = check.tier.title if check.tier else ""
    if not check.supported:
        return Status("unsupported", "Not supported", check.gpu_line(), "", folder,
                      "Needs a GPU with 8 GB+ VRAM. Gemini is used instead.")
    tier = installed_tier(folder, check)
    if tier is None:
        return Status("not_installed", "Not installed", check.gpu_line(), tier_name, folder,
                      f"No model in this folder. Needs {check.tier.title} ({check.tier.size / 1e9:.1f} GB). "
                      "The model download is not built into CMP yet: pick a folder that already has it "
                      "(e.g. Clipro's local_ai_models).")
    if not server_exe(check.gpu.vendor, folder):
        return Status("runtime_missing", "Runtime missing", check.gpu_line(), tier.title, folder,
                      "llama-server.exe (llama.cpp) was not found.")
    return Status("ready", "Installed", check.gpu_line(), tier.title, folder, "")


def available(saved_folder: str = "") -> str:
    """'' when step 4 can run, else the reason."""
    current = status(saved_folder)
    return "" if current.ready else current.text.lower()


# ---------------------------------------------------------------- caption (Clipro local_caption)
def _ffmpeg() -> str:
    from app.services.gemini_caption import ffmpeg_exe

    return ffmpeg_exe()


def duration(video: str) -> float:
    output = subprocess.run([_ffmpeg(), "-hide_banner", "-i", video], capture_output=True, text=True, errors="replace",
                            creationflags=NO_WINDOW).stderr
    match = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", output)
    return (int(match.group(1)) * 3600 + int(match.group(2)) * 60 + float(match.group(3))) if match else 0.0


def extract_frames(video: str, out_dir: str, count: int = FRAMES) -> list[str]:
    if not _ffmpeg():
        return []
    length = duration(video) or 10.0
    scale = "scale='if(gt(iw,ih),%d,-2)':'if(gt(iw,ih),-2,%d)'" % (FRAME_SIDE, FRAME_SIDE)
    paths = []
    for index in range(count):
        at = length * (0.03 + 0.94 * index / max(1, count - 1))
        path = os.path.join(out_dir, "f%02d.jpg" % index)
        subprocess.run([_ffmpeg(), "-hide_banner", "-loglevel", "error", "-y", "-ss", "%.2f" % at, "-i", video,
                        "-frames:v", "1", "-vf", scale, "-q:v", "4", path], capture_output=True, creationflags=NO_WINDOW)
        if os.path.isfile(path) and os.path.getsize(path) > 0:
            paths.append(path)
    return paths


def build_prompt(user_prompt: str, frames: int) -> str:
    return "These %d images are frames from one short video, in time order.\n" % frames + user_prompt.strip()


def _free_port() -> int:
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    return port


class LlamaServer:
    def __init__(self, exe: str, model: str, mmproj: str, log_path: str = ""):
        self.exe, self.model, self.mmproj, self.log_path = exe, model, mmproj, log_path
        self.port = _free_port()
        self.proc = None

    def start(self, timeout: float = 180, stop: Callable[[], bool] = lambda: False) -> None:
        args = [self.exe, "-m", self.model, "--mmproj", self.mmproj, "--host", "127.0.0.1", "--port", str(self.port),
                "-c", str(CTX), "--no-webui", "-np", "1"]
        if os.sep + "cuda" + os.sep not in self.exe.lower():
            args += ["-ngl", "999"]
        log = open(self.log_path, "w", encoding="utf-8", errors="replace") if self.log_path else subprocess.DEVNULL
        self.proc = subprocess.Popen(args, stdout=log, stderr=subprocess.STDOUT, cwd=os.path.dirname(self.exe),
                                     creationflags=NO_WINDOW)
        end = time.time() + timeout
        while time.time() < end:
            if stop():
                self.stop()
                raise LocalAIError("cancelled")
            if self.proc.poll() is not None:
                raise LocalAIError("llama-server exited (code %s)" % self.proc.returncode)
            try:
                with urllib.request.urlopen("http://127.0.0.1:%d/health" % self.port, timeout=2) as response:
                    if response.status == 200 and b"ok" in response.read():
                        return
            except Exception:  # noqa: BLE001
                pass
            time.sleep(0.5)
        self.stop()
        raise LocalAIError("llama-server did not start in %d s" % timeout)

    def chat(self, prompt: str, images: list[str], max_tokens: int = 120, timeout: float = 240) -> str:
        content = []
        for path in images:
            with open(path, "rb") as handle:
                content.append({"type": "image_url",
                                "image_url": {"url": "data:image/jpeg;base64," + base64.b64encode(handle.read()).decode()}})
        content.append({"type": "text", "text": prompt})
        body = {"messages": [{"role": "system", "content": SYSTEM}, {"role": "user", "content": content}],
                "max_tokens": max_tokens, "temperature": 0.7, "top_p": 0.8,
                "chat_template_kwargs": {"enable_thinking": False}}
        request = urllib.request.Request("http://127.0.0.1:%d/v1/chat/completions" % self.port,
                                         data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310 - localhost
            data = json.loads(response.read())
        return (data["choices"][0]["message"].get("content") or "").strip()

    def stop(self) -> None:
        if self.proc is not None and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(10)
            except Exception:  # noqa: BLE001
                self.proc.kill()
        self.proc = None


IDLE_STOP_S = 180
_LOCK = threading.Lock()
_SHARED: dict = {"srv": None, "key": None, "last": 0.0}


def stop_server() -> None:
    with _LOCK:
        server = _SHARED["srv"]
        _SHARED["srv"] = _SHARED["key"] = None
    if server is not None:
        server.stop()


def _idle_check() -> None:
    if _SHARED["srv"] is not None and time.time() - _SHARED["last"] >= IDLE_STOP_S and not _LOCK.locked():
        stop_server()
    elif _SHARED["srv"] is not None:
        _arm_idle()


def _arm_idle() -> None:
    timer = threading.Timer(30, _idle_check)
    timer.daemon = True
    timer.start()


import atexit  # noqa: E402

atexit.register(stop_server)


def caption_raw(saved_folder: str, video: str, prompt: str, cancel: Callable[[], bool] = lambda: False) -> dict:
    """One video through the shared llama-server (one at a time) -> {'raw', 'seconds', 'frames'}."""
    folder = models_dir(saved_folder)
    check = check_hardware()
    tier = installed_tier(folder, check)
    exe = server_exe(check.gpu.vendor, folder) if (tier and check.gpu) else None
    if tier is None or exe is None:
        raise LocalAIError(available(saved_folder) or "not installed")
    started = time.time()
    tmp = tempfile.mkdtemp(prefix="cmp_lai_")
    try:
        frames = extract_frames(video, tmp)
        if not frames:
            raise LocalAIError("could not read frames (ffmpeg)")
        with _LOCK:
            if cancel():
                raise LocalAIError("cancelled")
            key = (os.path.abspath(folder), tier.key, exe)
            server = _SHARED["srv"]
            if server is None or _SHARED["key"] != key or server.proc is None or server.proc.poll() is not None:
                if server is not None:
                    server.stop()
                main = mmproj = ""
                for item in tier.files:
                    path = os.path.join(folder, tier.key, item.name)
                    if "mmproj" in item.name.lower():
                        mmproj = path
                    else:
                        main = path
                from app.storage.creator_store import data_dir

                logs = data_dir() / "logs"
                logs.mkdir(parents=True, exist_ok=True)
                server = LlamaServer(exe, main, mmproj, str(logs / "llama_server.log"))
                server.start(stop=cancel)
                _SHARED["srv"], _SHARED["key"] = server, key
                _arm_idle()
            raw = server.chat(build_prompt(prompt, len(frames)), frames)
            _SHARED["last"] = time.time()
        return {"raw": raw, "seconds": round(time.time() - started, 1), "frames": len(frames)}
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
