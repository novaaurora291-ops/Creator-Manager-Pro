"""Stem separation. Output is always: vocals + accomp (everything that is not voice).
Demucs also gives drums/bass/other, which the detector uses for better music detection."""
from __future__ import annotations

import gc
from pathlib import Path
from typing import Callable

import numpy as np
import soundfile as sf

from .ffmpeg_utils import SR

Progress = Callable[[float, str], None]
_MODEL_CACHE: dict[str, object] = {}


def pick_device(pref: str = "auto") -> str:
    try:
        import torch
        if pref in ("auto", "cuda") and torch.cuda.is_available():
            return "cuda"
    except Exception:
        pass
    return "cpu"


def gpu_info() -> str:
    try:
        import torch
        if torch.cuda.is_available():
            name = torch.cuda.get_device_name(0)
            free, total = torch.cuda.mem_get_info()
            return f"{name} · {(total - free) / 1e9:.1f} / {total / 1e9:.0f} GB"
    except Exception:
        pass
    return "CPU mode (CUDA nahi mila)"


def load_stems(folder: Path) -> dict[str, np.ndarray] | None:
    files = {p.stem: p for p in folder.glob("*.wav")}
    if "vocals" not in files or "accomp" not in files:
        return None
    return {k: sf.read(str(p), dtype="float32", always_2d=True)[0].T for k, p in files.items()}


def save_stems(stems: dict[str, np.ndarray], folder: Path) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    for k, v in stems.items():
        sf.write(str(folder / f"{k}.wav"), v.T, SR, subtype="FLOAT")


def separate(wav: Path, out_folder: Path, backend: str = "demucs", device: str = "auto",
             demucs_model: str = "htdemucs_ft", roformer_model: str = "",
             progress: Progress | None = None) -> dict[str, np.ndarray]:
    cached = load_stems(out_folder)
    if cached is not None:
        if progress:
            progress(1.0, "Stems cache se load hue")
        return cached
    dev = pick_device(device)
    if backend == "roformer":
        stems = _roformer(wav, out_folder, roformer_model, progress)
    else:
        stems = _demucs(wav, demucs_model, dev, progress)
    save_stems(stems, out_folder)
    return stems


def _demucs(wav: Path, model_name: str, dev: str, progress: Progress | None) -> dict[str, np.ndarray]:
    try:
        import torch
        from demucs.apply import apply_model
        from demucs.pretrained import get_model
    except ImportError as e:
        import sys
        raise RuntimeError(
            f"Demucs/torch install nahi hua ({e.name}). install.bat dobara chalao. Python: {sys.executable}") from e

    key = f"demucs:{model_name}:{dev}"
    model = _MODEL_CACHE.get(key)
    if model is None:
        if progress:
            progress(0.02, f"Demucs model load ho raha hai ({model_name})")
        model = get_model(model_name)
        model.to(dev).eval()
        _MODEL_CACHE.clear()
        _MODEL_CACHE[key] = model
    audio, sr = sf.read(str(wav), dtype="float32", always_2d=True)
    x = torch.from_numpy(audio.T.copy())
    ref = x.mean(0)
    mean, std = ref.mean(), ref.std() + 1e-8
    x = (x - mean) / std
    if progress:
        progress(0.1, f"Separation chal raha hai ({dev.upper()})")
    with torch.no_grad():
        out = apply_model(model, x[None], device=dev, split=True, overlap=0.25, shifts=0,
                          progress=False, segment=None)[0]
    out = (out * std + mean).cpu().numpy()
    src = list(model.sources)
    stems = {name: out[i] for i, name in enumerate(src)}
    stems["accomp"] = sum(stems[n] for n in src if n != "vocals")
    if dev == "cuda":
        torch.cuda.empty_cache()
    gc.collect()
    if progress:
        progress(1.0, "Separation complete")
    return {k: v.astype(np.float32) for k, v in stems.items()}


def _roformer(wav: Path, out_folder: Path, model_file: str, progress: Progress | None) -> dict[str, np.ndarray]:
    from audio_separator.separator import Separator

    tmp = out_folder / "_roformer"
    tmp.mkdir(parents=True, exist_ok=True)
    if progress:
        progress(0.05, "RoFormer model load ho raha hai")
    sep = Separator(output_dir=str(tmp), output_format="WAV", sample_rate=SR)
    sep.load_model(model_filename=model_file)
    if progress:
        progress(0.2, "RoFormer separation chal raha hai")
    files = [Path(f) if Path(f).is_absolute() else tmp / f for f in sep.separate(str(wav))]
    voc = next(f for f in files if "vocal" in f.name.lower())
    ins = next(f for f in files if f != voc)
    v = sf.read(str(voc), dtype="float32", always_2d=True)[0].T
    a = sf.read(str(ins), dtype="float32", always_2d=True)[0].T
    n = min(v.shape[1], a.shape[1])
    if progress:
        progress(1.0, "Separation complete")
    return {"vocals": v[:, :n], "accomp": a[:, :n]}
