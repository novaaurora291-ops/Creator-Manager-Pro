"""Free offline provider: synthesizes a simple beat at the detected BPM/key.
Only for testing the pipeline without spending Kie.ai credits. Not meant for publishing."""
from __future__ import annotations

from pathlib import Path

import numpy as np
import soundfile as sf

from ..ffmpeg_utils import SR
from .base import MusicProvider, MusicRequest, Progress

_NOTES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]


def _root_hz(key: str) -> tuple[float, bool]:
    name = (key or "A minor").split()
    idx = _NOTES.index(name[0]) if name and name[0] in _NOTES else 9
    minor = len(name) > 1 and name[1].startswith("min")
    return 55.0 * 2 ** ((idx - 9) / 12), minor


def synth(duration: float, bpm: float, key: str, seed: int = 0) -> np.ndarray:
    rng = np.random.default_rng(seed)
    bpm = bpm or 90
    n = int(duration * SR)
    t = np.arange(n) / SR
    beat = 60.0 / bpm
    out = np.zeros(n, dtype=np.float32)
    root, minor = _root_hz(key)
    prog = [0, 8, 3, 10] if minor else [0, 7, 9, 5]
    if seed % 2:
        prog = prog[::-1]
    # kick + hat
    for i in range(int(duration / beat) + 1):
        s = int(i * beat * SR)
        if s >= n:
            break
        L = min(int(0.25 * SR), n - s)
        tt = np.arange(L) / SR
        kick = np.sin(2 * np.pi * (50 + 80 * np.exp(-tt * 30)) * tt) * np.exp(-tt * 9)
        out[s:s + L] += 0.8 * kick if i % 2 == 0 else 0.35 * kick
        h = int((i + 0.5) * beat * SR)
        if h < n:
            Lh = min(int(0.05 * SR), n - h)
            out[h:h + Lh] += 0.12 * rng.standard_normal(Lh) * np.exp(-np.arange(Lh) / SR * 80)
    # pad chords, one per bar
    bar = beat * 4
    for b in range(int(duration / bar) + 1):
        s, e = int(b * bar * SR), min(n, int((b + 1) * bar * SR))
        if s >= n:
            break
        f0 = root * 4 * 2 ** (prog[b % 4] / 12)
        tt = t[s:e] - t[s]
        third = 3 if minor else 4
        chord = sum(np.sin(2 * np.pi * f0 * 2 ** (iv / 12) * tt) for iv in (0, third, 7)) / 3
        env = np.minimum(1, tt * 4) * np.minimum(1, (tt[-1] - tt + 1e-3) * 4)
        out[s:e] += 0.18 * chord * env
        out[s:e] += 0.3 * np.sin(2 * np.pi * f0 / 4 * tt) * env
    out /= max(1e-6, np.abs(out).max()) / 0.8
    return np.stack([out, out])


class OfflineTestProvider(MusicProvider):
    name = "offline_test"

    def generate(self, req: MusicRequest, out_dir: Path, progress: Progress | None = None) -> list[Path]:
        out_dir.mkdir(parents=True, exist_ok=True)
        files = []
        for i in range(2):
            p = out_dir / f"variant_{i + 1}.wav"
            sf.write(str(p), synth(req.duration + 4, req.profile.bpm, req.profile.key, seed=i).T, SR)
            files.append(p)
            if progress:
                progress((i + 1) / 2, f"Offline test track {i + 1}/2")
        return files
