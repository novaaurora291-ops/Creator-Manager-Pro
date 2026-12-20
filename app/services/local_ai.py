"""v1.49.0 Caption pipeline step 4 "Local AI" (free, offline) + the Caption card's "Local AI" menu status. Qt-free.

Ported from Clipro (``core/local_ai.py`` hardware check + model catalog, ``core/local_caption.py`` llama-server
caption), read-only source ``D:\\clipro_v1.3_final`` (the E: clone has no Local AI yet).

What is ported: the GPU check (nvidia-smi, then the Windows display-driver registry for AMD / Intel VRAM), the
model tier for that VRAM (8 / 12 / 16 / 24 GB, under 8 GB = not supported), the "installed?" check of a models
folder, and the caption itself: ~12 frames (ffmpeg) -> llama-server (llama.cpp, OpenAI-style chat with images) ->
one ``Title emoji | #tags`` line.

v1.54.0 (owner: "Local AI like Clipro") adds, ported from Clipro's plain source (``D:\\clipro_v1.3_final`` HEAD
cfac0e3 ``core/local_ai.py`` + ``workers/local_ai_worker.py`` + ``ui/local_ai_menu.py``; the ``build\\pyarmor_src``
copies are the same files Pyarmor-obfuscated, unreadable):
- the model download: Hugging Face URLs + pinned SHA-256 (Clipro's, read from the HF API 2026-12-14), resumable
  ``.part`` files, pause / resume / cancel, disk-space check, checksum check (``download_tier`` / ``run_job``). CMP
  downloads only the vision files of a tier (8 GB GPU: Qwen3-VL 8B Q4 + mmproj = 5.8 GB); Whisper / YAMNet stay out.
- the llama.cpp engine download (``install_engine``): Clipro's optional CUDA engine for NVIDIA (build b12977, CUDA
  12.4 + cudart, 767 MB) and the Vulkan build Clipro bundles in ``bin\\llama\\vulkan`` (39 MB, every GPU), unpacked
  into ``<models>\\runtime\\cuda`` / ``\\vulkan`` with a ``VERSION`` file.
- importing an existing Clipro model folder (``find_clipro_models`` / ``import_models``): Clipro's saved models
  folder (registry ``HKCU\\Software\\Clipro\\Clipro\\local_ai\\models_dir``) or ``%APPDATA%\\Clipro\\local_ai_models``
  is copied into CMP's own folder (``<data dir>\\local_ai_models``, outside the repo) - hard links when both are on
  one drive (no second 5.8 GB), else a chunked copy with progress / cancel. The Clipro folder is only read.
Not ported: Whisper speech and the YAMNet music detector (Clipro's audio layer). The server log goes to
``<data dir>\\logs\\llama_server.log``.
"""

from __future__ import annotations

import base64
import glob
import hashlib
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
import zipfile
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
    url: str = ""          # v1.54.0: download URL (Hugging Face / GitHub release)
    sha256: str = ""       # v1.54.0: pinned SHA-256 (HF LFS oid / GitHub asset digest)
    subdir: str = ""       # v1.54.0: '' = <models>/<tier.key>, else <models>/<subdir>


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


_HF = "https://huggingface.co"


def _hf(repo: str, name: str, size: int, sha: str) -> ModelFile:
    return ModelFile(name, size, f"{_HF}/{repo}/resolve/main/{name}", sha)


# Clipro core/local_ai.py: sizes + SHA-256 = Hugging Face LFS oid (read from the HF API by Clipro 2026-12-14)
_QWEN_VL8 = "Qwen/Qwen3-VL-8B-Instruct-GGUF"
_MINICPM = "openbmb/MiniCPM-V-4.7-35B-A3B-gguf"
_QWEN27 = "unsloth/Qwen3.8-27B-GGUF"
_QWEN_MMPROJ = _hf(_QWEN_VL8, "mmproj-Qwen3VL-8B-Instruct-Q8_0.gguf", 752289728,
                   "c6ba85508d82f42590e6eb77d5340369ab6fecf107a7561d809523d8aa5f3bfd")
CATALOG = (
    ModelTier("vram8", 7.5, "Qwen3-VL 8B (Q4)", "Best for 8 GB GPUs", (
        _hf(_QWEN_VL8, "Qwen3VL-8B-Instruct-Q4_K_M.gguf", 5027784800,
            "67d1659bfe71b89d50b45a4ad1a9e5b997e5bb16ce5da66a6a6167abd569e9e2"), _QWEN_MMPROJ)),
    ModelTier("vram12", 11.0, "Qwen3-VL 8B (Q8)", "Best for 12 GB GPUs", (
        _hf(_QWEN_VL8, "Qwen3VL-8B-Instruct-Q8_0.gguf", 8709519456,
            "0d264b3941185d00a74f75c4245521dae088ff1efc90ab8d1754e83f5844adb0"), _QWEN_MMPROJ)),
    ModelTier("vram16", 15.0, "MiniCPM-V 4.7 (IQ3)", "Best for 16 GB GPUs", (
        _hf(_MINICPM, "MiniCPM-V-4_7-35B-A3B-IQ3_XS.gguf", 14483689408,
            "a01df9378ee4c53ad2f7c2fda93bb2e2ece8a40112a81687b204717ed8896d32"),
        _hf(_MINICPM, "mmproj-model-f16.gguf", 1119575840,
            "bff3b688e14c300eca273092c37c50a0ddfcc2054e079af1a0480edeed5d20f1"))),
    ModelTier("vram24", 22.0, "Qwen3.8 27B (Q4)", "Best for 24 GB+ GPUs", (
        _hf(_QWEN27, "Qwen3.8-27B-UD-Q4_K_M.gguf", 16564259744,
            "1bce504dfecd84153666928a41d8a66706f0158d3a317bc5196b72819d7dc529"),
        _hf(_QWEN27, "mmproj-F16.gguf", 927607488,
            "cbb841a9ee0636b2ec172f5bb8df2ea8dfeb01e90fe7c6126581d662a0b4e43e"))),
)

# Clipro: llama.cpp engine, pinned release + GitHub asset SHA-256 (CUDA: core/local_ai.py; Vulkan: tools/bin_fetch.py)
LLAMA_BUILD = "b12977"
_LLAMA_DL = f"https://github.com/ggml-org/llama.cpp/releases/download/{LLAMA_BUILD}/"
_ENGINE_DL = "runtime/_download"
ENGINES = {
    "cuda": ModelTier("cuda", 0.0, "CUDA engine", "About 2x faster on NVIDIA", (
        ModelFile(f"llama-{LLAMA_BUILD}-bin-win-cuda-12.4-x64.zip", 375547503,
                  _LLAMA_DL + f"llama-{LLAMA_BUILD}-bin-win-cuda-12.4-x64.zip",
                  "0a95aeee1a1289fb88b982f40885d9a404a5d924d127c8f8b75e6242a24a9591", _ENGINE_DL),
        ModelFile("cudart-llama-bin-win-cuda-12.4-x64.zip", 391443627,
                  _LLAMA_DL + "cudart-llama-bin-win-cuda-12.4-x64.zip",
                  "8c79a9b226de4b3cacfd1f83d24f962d0773be79f1e7b75c6af4ded7e32ae1d6", _ENGINE_DL))),
    "vulkan": ModelTier("vulkan", 0.0, "Vulkan engine", "Every GPU (NVIDIA / AMD / Intel)", (
        ModelFile(f"llama-{LLAMA_BUILD}-bin-win-vulkan-x64.zip", 38599391,
                  _LLAMA_DL + f"llama-{LLAMA_BUILD}-bin-win-vulkan-x64.zip",
                  "7eb25d19b6279242eadcd6bca45a1ffb2660b7de7fe074014ae6e2dc739c511f", _ENGINE_DL),)),
}
CUDA_PACK = ENGINES["cuda"]


def fmt_gb(n: float) -> str:
    return f"{n / 1e9:.1f} GB"


def tier_by_key(key: str) -> Optional[ModelTier]:
    return next((t for t in CATALOG if t.key == key), None)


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


def file_path(folder: str, tier: ModelTier, item: ModelFile) -> str:
    """Where one file of a tier / engine pack lives (Clipro layout: <models>/<tier.key>/<file>)."""
    return os.path.join(folder, item.subdir if item.subdir else tier.key, item.name)


def tier_installed(folder: str, tier: ModelTier) -> bool:
    return all(os.path.isfile(file_path(folder, tier, f)) and os.path.getsize(file_path(folder, tier, f)) == f.size
               for f in tier.files)


def installed_tier(folder: str, check: Check) -> Optional[ModelTier]:
    """The tier for this GPU when installed, else any smaller installed tier that still fits."""
    if not check.supported:
        return None
    fitting = [t for t in CATALOG if t.min_vram_gib <= check.tier.min_vram_gib]
    for tier in reversed(fitting):
        if tier_installed(folder, tier):
            return tier
    return None


def clipro_install_dirs() -> list[str]:
    """Clipro's installed app folder(s) (Inno Setup: {localappdata}\\Clipro) - their bin\\llama has the Vulkan build."""
    base = os.environ.get("LOCALAPPDATA", "")
    return [os.path.join(base, name) for name in ("Clipro", os.path.join("Programs", "Clipro"))] if base else []


def server_exe(vendor: str, folder: str) -> Optional[str]:
    """llama-server.exe: the CUDA engine in the models folder (NVIDIA), the Vulkan engine in the models folder
    (v1.54.0 download), CMP's tools\\llama, Clipro's bin\\llama next to the models folder or in Clipro's install."""
    from app.storage.creator_store import data_dir

    candidates = []
    if vendor == "nvidia":
        candidates.append(os.path.join(folder, "runtime", "cuda", "llama-server.exe"))
    candidates.append(os.path.join(folder, "runtime", "vulkan", "llama-server.exe"))
    subs = ["cuda", "vulkan"] if vendor == "nvidia" else ["vulkan"]
    roots = [str(data_dir() / "tools" / "llama"), os.path.join(os.path.dirname(folder.rstrip("\\/")), "bin", "llama")]
    roots += [os.path.join(path, "bin", "llama") for path in clipro_install_dirs()]
    for root in roots:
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
    vendor: str = ""    # v1.54.0: nvidia / amd / intel / other ('' = no GPU)
    tier_key: str = ""  # v1.54.0: CATALOG key of the model for this GPU
    engine: str = ""    # v1.54.0: path of llama-server.exe ('' = none found)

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
    vendor = check.gpu.vendor if check.gpu else ""
    if not check.supported:
        return Status("unsupported", "Not supported", check.gpu_line(), "", folder,
                      "Needs a GPU with 8 GB+ VRAM. Gemini is used instead.", vendor)
    exe = server_exe(vendor, folder) or ""
    tier = installed_tier(folder, check)
    if tier is None:
        return Status("not_installed", "Not installed", check.gpu_line(), tier_name, folder,
                      f"No model in this folder. Download {check.tier.title} ({fmt_gb(check.tier.size)}) or "
                      "import the model Clipro already downloaded.", vendor, check.tier.key, exe)
    if not exe:
        return Status("runtime_missing", "Runtime missing", check.gpu_line(), tier.title, folder,
                      "llama-server.exe (llama.cpp) was not found. Get the engine below.", vendor, tier.key, exe)
    return Status("ready", "Installed", check.gpu_line(), tier.title, folder, "", vendor, tier.key, exe)


def available(saved_folder: str = "") -> str:
    """'' when step 4 can run, else the reason."""
    current = status(saved_folder)
    return "" if current.ready else current.text.lower()


# ---------------------------------------------------------------- download (v1.54.0, Clipro core/local_ai.py)
class Stopped(Exception):
    """Pause or cancel pressed."""


ProgressCb = Callable[[int, int, float], None]       # done, total, bytes/s


def downloaded_bytes(folder: str, tier: ModelTier) -> int:
    """Finished files + .part files (for the Resume label)."""
    total = 0
    for item in tier.files:
        path = file_path(folder, tier, item)
        for candidate in (path, path + ".part"):
            if os.path.isfile(candidate):
                total += min(os.path.getsize(candidate), item.size)
                break
    return total


def used_bytes(folder: str) -> int:
    total = 0
    for root, _dirs, files in os.walk(folder):
        for name in files:
            try:
                total += os.path.getsize(os.path.join(root, name))
            except OSError:
                pass
    return total


def free_bytes(path: str) -> int:
    probe = path
    while probe and not os.path.exists(probe):
        parent = os.path.dirname(probe)
        if parent == probe:
            break
        probe = parent
    try:
        return shutil.disk_usage(probe or ".").free
    except OSError:
        return 0


def delete_tier(folder: str, tier: ModelTier) -> None:
    shutil.rmtree(os.path.join(folder, tier.key), ignore_errors=True)


def delete_partial(folder: str, tier: ModelTier) -> None:
    for item in tier.files:
        part = file_path(folder, tier, item) + ".part"
        if os.path.isfile(part):
            os.remove(part)


def _sha256(path: str, stop: Callable[[], bool]) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        while True:
            if stop():
                raise Stopped()
            block = handle.read(4 * 1024 * 1024)
            if not block:
                return digest.hexdigest()
            digest.update(block)


def download_tier(folder: str, tier: ModelTier, progress: ProgressCb, stop: Callable[[], bool], opener=None,
                  chunk: int = 1024 * 1024) -> None:
    """Clipro download_tier: every file of the tier into its folder, resuming .part files (HTTP Range).

    Raises Stopped on pause / cancel (the .part stays for Resume; cancel deletes it via delete_partial) and ValueError
    when a file is incomplete or its SHA-256 is wrong (the file is removed)."""
    opener = opener or urllib.request.build_opener()
    total = tier.size
    done_before = 0
    started, base = time.monotonic(), 0
    speed = 0.0
    for item in tier.files:
        final = file_path(folder, tier, item)
        os.makedirs(os.path.dirname(final), exist_ok=True)
        if os.path.isfile(final) and os.path.getsize(final) == item.size:
            done_before += item.size
            progress(done_before, total, speed)
            continue
        part = final + ".part"
        have = os.path.getsize(part) if os.path.isfile(part) else 0
        if have > item.size:
            os.remove(part)
            have = 0
        if have < item.size:
            request = urllib.request.Request(item.url, headers={"User-Agent": "CreatorManagerPro"})
            if have:
                request.add_header("Range", f"bytes={have}-")
            with opener.open(request, timeout=30) as response:
                if have and getattr(response, "status", 206) != 206:     # the server ignored Range
                    have = 0
                with open(part, "ab" if have else "wb") as out:
                    while True:
                        if stop():
                            raise Stopped()
                        block = response.read(chunk)
                        if not block:
                            break
                        out.write(block)
                        have += len(block)
                        now = time.monotonic()
                        if now - started >= 0.5:
                            speed = (have + done_before - base) / (now - started) if base else speed
                            started, base = now, have + done_before
                        progress(done_before + have, total, speed)
        if os.path.getsize(part) != item.size:
            raise ValueError(f"{item.name}: download incomplete")
        if item.sha256 and _sha256(part, stop) != item.sha256:
            os.remove(part)
            raise ValueError(f"{item.name}: checksum mismatch, file removed")
        os.replace(part, final)
        done_before += item.size
        progress(done_before, total, speed)


def eta_text(done: int, total: int, speed: float) -> str:
    if speed <= 0 or done >= total:
        return ""
    seconds = int((total - done) / speed)
    if seconds >= 3600:
        return f"{seconds // 3600} h {seconds % 3600 // 60} min left"
    if seconds >= 60:
        return f"{seconds // 60} min left"
    return f"{seconds} s left"


def progress_text(done: int, total: int, speed: float, verb: str = "Downloading") -> str:
    parts = [f"{verb}… {fmt_gb(done)} / {fmt_gb(total)}"]
    if speed > 0:
        parts.append(f"{speed / 1e6:.0f} MB/s")
        eta = eta_text(done, total, speed)
        if eta:
            parts.append(eta)
    return " · ".join(parts)


# ---------------------------------------------------------------- engine (llama.cpp) download
def engine_dir(folder: str, kind: str) -> str:
    return os.path.join(folder, "runtime", kind)


def engine_installed(folder: str, kind: str) -> bool:
    """Clipro cuda_installed: runtime/<kind>/VERSION == the pinned build and llama-server.exe is there."""
    path = engine_dir(folder, kind)
    try:
        with open(os.path.join(path, "VERSION"), encoding="utf-8") as handle:
            ok = handle.read().strip() == LLAMA_BUILD
    except OSError:
        return False
    return ok and os.path.isfile(os.path.join(path, "llama-server.exe"))


def cuda_installed(folder: str) -> bool:
    return engine_installed(folder, "cuda")


def install_engine(folder: str, kind: str, progress: ProgressCb, stop: Callable[[], bool], opener=None) -> None:
    """Clipro install_cuda (and the Vulkan zip Clipro bundles): download (resumable, SHA-256) and unpack every
    .exe / .dll into runtime/<kind>/; the zips are deleted after."""
    pack = ENGINES[kind]
    download_tier(folder, pack, progress, stop, opener)
    target = engine_dir(folder, kind)
    staging = target + ".new"
    shutil.rmtree(staging, ignore_errors=True)
    os.makedirs(staging)
    for item in pack.files:
        with zipfile.ZipFile(file_path(folder, pack, item)) as archive:
            for info in archive.infolist():
                base = info.filename.replace("\\", "/").split("/")[-1]
                if info.is_dir() or not base or not base.lower().endswith((".exe", ".dll")):
                    continue
                with open(os.path.join(staging, base), "wb") as out:
                    out.write(archive.read(info))
    if not os.path.isfile(os.path.join(staging, "llama-server.exe")):
        shutil.rmtree(staging, ignore_errors=True)
        raise ValueError(f"llama-server.exe missing in the {pack.title} download")
    with open(os.path.join(staging, "VERSION"), "w", encoding="utf-8") as handle:
        handle.write(LLAMA_BUILD)
    shutil.rmtree(target, ignore_errors=True)
    for attempt in range(20):        # Windows: antivirus / indexer holds fresh files for a moment (WinError 5)
        try:
            os.replace(staging, target)
            break
        except OSError:
            if attempt == 19:
                raise
            time.sleep(1.5)
    shutil.rmtree(os.path.join(folder, "runtime", "_download"), ignore_errors=True)


def delete_engines(folder: str) -> None:
    shutil.rmtree(os.path.join(folder, "runtime"), ignore_errors=True)


# ---------------------------------------------------------------- import Clipro's model folder (v1.54.0)
def _clipro_saved_dir() -> str:
    """Clipro's chosen models folder: QSettings('Clipro', 'Clipro') 'local_ai/models_dir' (Windows registry)."""
    if sys.platform != "win32":
        return ""
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Clipro\Clipro\local_ai") as key:
            value, _kind = winreg.QueryValueEx(key, "models_dir")
        return str(value or "").strip()
    except OSError:
        return ""


def clipro_models_candidates() -> list[str]:
    """Where Clipro keeps its models: its saved folder, else %APPDATA%\\Clipro\\local_ai_models (Clipro default)."""
    out = []
    saved = _clipro_saved_dir()
    if saved:
        out.append(saved)
    appdata = os.environ.get("APPDATA", "")
    if appdata:
        out.append(os.path.join(appdata, "Clipro", "local_ai_models"))
    unique = []
    for path in out:
        if os.path.normcase(os.path.abspath(path)) not in {os.path.normcase(os.path.abspath(p)) for p in unique}:
            unique.append(path)
    return unique


@dataclass(frozen=True)
class ImportSource:
    folder: str
    tiers: tuple                 # ModelTier installed there (complete, sizes match)
    engines: tuple               # engine kinds installed there ("cuda" / "vulkan")

    @property
    def size(self) -> int:
        return sum(t.size for t in self.tiers) + sum(_engine_bytes(self.folder, kind) for kind in self.engines)


def _engine_bytes(folder: str, kind: str) -> int:
    return used_bytes(engine_dir(folder, kind))


def _same(a: str, b: str) -> bool:
    return os.path.normcase(os.path.abspath(a)).rstrip("\\/") == os.path.normcase(os.path.abspath(b)).rstrip("\\/")


def scan_models(folder: str) -> Optional[ImportSource]:
    if not folder or not os.path.isdir(folder):
        return None
    tiers = tuple(t for t in CATALOG if tier_installed(folder, t))
    engines = tuple(kind for kind in ENGINES if engine_installed(folder, kind))
    return ImportSource(folder, tiers, engines) if tiers else None


def expected_model_dir(folder: str, tier: Optional[ModelTier]) -> str:
    """v1.58.0 where the model files of ``tier`` must be (``<models folder>\\<tier key>``) - shown in Settings > Local
    AI so the owner / his team can copy the files there by hand."""
    return os.path.join(folder, tier.key) if tier is not None else folder


def choose_model_folder(path: str) -> tuple[str, str]:
    """v1.58.0 Settings > Local AI "Choose model folder…": a folder that already holds a complete model (the models
    folder with ``<tier key>\\<files>``, or the ``<tier key>`` folder itself). Returns (models folder to use, '') or
    ('', why not). Nothing is copied or changed."""
    path = os.path.normpath((path or "").strip()) if path else ""
    if not path or not os.path.isdir(path):
        return "", "This folder does not exist."
    for candidate in (path, os.path.dirname(path)):
        if candidate and scan_models(candidate) is not None:
            if candidate != path and os.path.basename(path) not in {t.key for t in CATALOG}:
                continue
            return candidate, ""
    names = ", ".join(f.name for f in CATALOG[0].files)
    return "", (f"No complete model found here. Put the files in a '{CATALOG[0].key}' folder ({names}) and choose "
                "the folder that contains it.")


def find_clipro_models(dest: str = "", candidates: Optional[list] = None) -> Optional[ImportSource]:
    """The first Clipro models folder that holds a complete model (never ``dest`` itself)."""
    for folder in clipro_models_candidates() if candidates is None else candidates:
        if dest and _same(folder, dest):
            continue
        found = scan_models(folder)
        if found is not None:
            return found
    return None


def _copy_file(src: str, dst: str, size: int, progress: Callable[[int], None], stop: Callable[[], bool],
               chunk: int = 8 * 1024 * 1024) -> str:
    """Hard link when both are on one drive (instant, no second copy), else a chunked copy via .part.
    Returns 'skipped' | 'linked' | 'copied'."""
    if os.path.isfile(dst) and os.path.getsize(dst) == size:
        progress(size)
        return "skipped"
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    if os.path.exists(dst):
        os.remove(dst)
    try:
        os.link(src, dst)
        progress(size)
        return "linked"
    except OSError:
        pass
    part = dst + ".part"
    copied = 0
    try:
        with open(src, "rb") as reader, open(part, "wb") as writer:
            while True:
                if stop():
                    raise Stopped()
                block = reader.read(chunk)
                if not block:
                    break
                writer.write(block)
                copied += len(block)
                progress(copied)
    except BaseException:
        if os.path.isfile(part):
            os.remove(part)
        raise
    if os.path.getsize(part) != size:
        os.remove(part)
        raise ValueError(f"{os.path.basename(src)}: copy incomplete")
    os.replace(part, dst)
    return "copied"


def import_models(source: ImportSource, dest: str, progress: ProgressCb, stop: Callable[[], bool]) -> dict:
    """Copy Clipro's model files (each installed tier's vision files) and its llama.cpp engines into CMP's folder.
    The source is only read. Returns {'linked': n, 'copied': n, 'skipped': n}."""
    if _same(source.folder, dest):
        raise ValueError("This is already the models folder")
    jobs = []
    for tier in source.tiers:
        for item in tier.files:
            jobs.append((file_path(source.folder, tier, item), file_path(dest, tier, item), item.size))
    for kind in source.engines:
        root = engine_dir(source.folder, kind)
        for name in sorted(os.listdir(root)):
            path = os.path.join(root, name)
            if os.path.isfile(path):
                jobs.append((path, os.path.join(engine_dir(dest, kind), name), os.path.getsize(path)))
    total = sum(size for _src, _dst, size in jobs)
    free = free_bytes(dest)
    need = sum(size for _src, dst, size in jobs if not (os.path.isfile(dst) and os.path.getsize(dst) == size))
    counts = {"linked": 0, "copied": 0, "skipped": 0}
    done = 0
    started = time.monotonic()
    for src, dst, size in jobs:
        if stop():
            raise Stopped()

        def report(n: int, base: int = done) -> None:
            elapsed = time.monotonic() - started
            progress(base + n, total, (base + n) / elapsed if elapsed > 0.5 else 0.0)

        if counts["linked"] == 0 and counts["copied"] == 0 and free and need > free:
            # a hard link needs no space: only refuse when the first file cannot be linked either
            try:
                os.makedirs(os.path.dirname(dst), exist_ok=True)
                os.link(src, dst + ".linktest")
                os.remove(dst + ".linktest")
            except OSError:
                raise ValueError(f"Not enough disk space: {fmt_gb(need)} needed, {fmt_gb(free)} free.") from None
        counts[_copy_file(src, dst, size, report, stop)] += 1
        done += size
        progress(done, total, 0.0)
    return counts


# ---------------------------------------------------------------- one job (Clipro workers/local_ai_worker.py)
JOB_KINDS = ("model", "cuda", "vulkan", "import")


def run_job(kind: str, folder: str, tier: Optional[ModelTier] = None, progress: ProgressCb = lambda *_: None,
            stop_reason: Callable[[], Optional[str]] = lambda: None, source: Optional[ImportSource] = None,
            opener=None) -> tuple[str, str]:
    """Run one Local AI job to the end on the calling thread (the UI runs it on a worker thread).
    ``stop_reason()`` returns None, 'pause' or 'cancel'. Returns (status, message): ok / paused / cancelled / error."""
    def stop() -> bool:
        return stop_reason() is not None

    pack = tier if kind == "model" else ENGINES.get(kind)
    try:
        if kind == "model":
            if tier is None:
                return "error", "No model for this GPU"
            free = free_bytes(folder)
            need = tier.size - downloaded_bytes(folder, tier)
            if free and need > free:
                return "error", f"Not enough disk space: {fmt_gb(need)} needed, {fmt_gb(free)} free."
            download_tier(folder, tier, progress, stop, opener)
            return "ok", "Installed"
        if kind in ENGINES:
            free = free_bytes(folder)
            need = 2 * pack.size - downloaded_bytes(folder, pack)          # zips + unpacked
            if free and need > free:
                return "error", f"Not enough disk space: {fmt_gb(need)} needed."
            install_engine(folder, kind, progress, stop, opener)
            return "ok", "Installed"
        if kind == "import":
            if source is None:
                return "error", "No Clipro model folder found"
            counts = import_models(source, folder, progress, stop)
            how = "linked" if counts["linked"] and not counts["copied"] else "copied"
            return "ok", f"Imported from Clipro ({how})"
        return "error", f"Unknown job {kind}"
    except Stopped:
        if kind == "model" and stop_reason() == "pause":
            return "paused", "Paused"
        if pack is not None:
            delete_partial(folder, pack)
        return "cancelled", "Cancelled"
    except ValueError as error:
        return "error", str(error)
    except OSError:
        if kind == "import":
            return "error", "Copy failed. Check the folder and try again."
        return "error", "Download failed. Check the internet and press Resume." if kind == "model" else \
            "Engine download failed. Try again."
    except Exception:  # noqa: BLE001
        return "error", "Local AI job failed. Try again."


# ---------------------------------------------------------------- v1.56.1 VRAM-busy warning
VRAM_OVERHEAD = 768 * 1024 * 1024        # context + compute buffers on top of the model files (Q4 8B, ctx 4096)
LAST_WARNING = threading.local()


def vram_needed(tier: ModelTier) -> int:
    return int(tier.size) + VRAM_OVERHEAD


def nvidia_free_bytes(run=None) -> int | None:
    """Free VRAM of the first NVIDIA GPU (nvidia-smi), None when it cannot be read."""
    try:
        text = (run or _run)(["nvidia-smi", "--query-gpu=memory.free", "--format=csv,noheader,nounits"])
        values = [int(line.strip()) for line in str(text or "").splitlines() if line.strip().isdigit()]
    except Exception:  # noqa: BLE001
        return None
    return values[0] * 1024 * 1024 if values else None


def vram_warning(tier: ModelTier | None, vendor: str, run=None) -> str:
    """v1.56.1 (RTX 4060 test): before llama-server starts, a GPU already busy with another job (a game, another AI
    model, a render) makes the start slow or fall back to the CPU. Non-blocking: the text is logged and shown in
    the caption note; the server still starts. '' = enough free VRAM / not an NVIDIA GPU / unknown."""
    if tier is None or vendor != "nvidia":
        return ""
    free = nvidia_free_bytes(run)
    need = vram_needed(tier)
    if free is None or free >= need:
        return ""
    gib = 1024 ** 3
    return ("GPU memory is busy: %.1f GB free, the Local AI model needs about %.1f GB - close other GPU apps "
            "(games, other AI tools) or captions will be slow" % (free / gib, need / gib))


def vram_warn_enabled() -> bool:
    """v1.58.0 Settings > Local AI > Caption quality "Warn when GPU memory is busy" (default on)."""
    try:
        from app.services import download_settings as ds

        return bool(ds.caption_value("vram_warn"))
    except Exception:  # noqa: BLE001
        return True


def take_warning() -> str:
    """The VRAM warning of this thread's last caption_raw ('' = none); cleared when read."""
    text = getattr(LAST_WARNING, "text", "")
    LAST_WARNING.text = ""
    return text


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
                warning = vram_warning(tier, check.gpu.vendor) if vram_warn_enabled() else ""
                LAST_WARNING.text = warning
                if warning:
                    import logging

                    logging.getLogger("cmp.local_ai").warning(warning)
                server = LlamaServer(exe, main, mmproj, str(logs / "llama_server.log"))
                server.start(stop=cancel)
                _SHARED["srv"], _SHARED["key"] = server, key
                _arm_idle()
            raw = server.chat(build_prompt(prompt, len(frames)), frames)
            _SHARED["last"] = time.time()
        return {"raw": raw, "seconds": round(time.time() - started, 1), "frames": len(frames)}
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
