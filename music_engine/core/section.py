"""Pick the best part of a (longer) generated track for a replaced segment.

Pehle: track ke shuru se (silence skip karke) kaat lete the. ACE-Step ke shuru mein aksar kamzor intro hota hai aur
end par fade/abrupt khatma. Ab track ~48 s mangaya jata hai (same price range) aur yahan beat par shuru hone wale
har window ko score kiya jata hai:
  - energy match: window ka loudness envelope original music ke envelope se kitna milta hai (reel3: halka verse /
    bhaari hook / halka verse ...), 1 s smoothing ke baad correlation
  - silence / drop-outs ka penalty
  - mazboot beat par shuru (onset strength)
  - track ke aakhri 1 s (fade / kata hua end) se bacho
Pure numpy + librosa (beat tracking); unit-testable without audio files."""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

HOP_S = 0.1


@dataclass
class Pick:
    start: float
    score: float
    corr: float | None
    silence: float
    candidates: int

    def summary(self) -> str:
        c = f"energy corr {self.corr:+.2f}, " if self.corr is not None else ""
        return f"best section {self.start:.2f}s ({c}silence {self.silence:.0%}, {self.candidates} options)"


def envelope_db(mono: np.ndarray, sr: int, hop_s: float = HOP_S) -> np.ndarray:
    hop = max(1, int(hop_s * sr))
    n = len(mono) // hop
    if n == 0:
        return np.zeros(0)
    fr = mono[: n * hop].reshape(n, hop)
    return 20 * np.log10(np.sqrt((fr ** 2).mean(1)) + 1e-7)


def _smooth(x: np.ndarray, k: int) -> np.ndarray:
    if len(x) < k or k <= 1:
        return x
    pad = np.pad(x, (k // 2, k - 1 - k // 2), mode="edge")       # edge pad: kinaron par jhoota dip nahi
    return np.convolve(pad, np.ones(k) / k, mode="valid")


def _corr(a: np.ndarray, b: np.ndarray) -> float | None:
    n = min(len(a), len(b))
    if n < 10:
        return None
    a, b = a[:n], b[:n]
    if a.std() < 0.5 or b.std() < 0.5:          # dono taraf flat: correlation be-maani
        return None
    return float(np.corrcoef(a, b)[0, 1])


def candidate_starts(mono: np.ndarray, sr: int, need: float, tail_guard: float = 1.0) -> tuple[list[float], np.ndarray]:
    """Beat times (librosa) jahan se need seconds fit hon; beat tracking na chale to har 0.5 s."""
    dur = len(mono) / sr
    last = dur - need - tail_guard
    if last < 0:
        last = max(0.0, dur - need)
    onset = np.zeros(0)
    beats: list[float] = []
    try:
        import librosa
        y = mono.astype(np.float32)
        if sr > 22050:
            y = librosa.resample(y, orig_sr=sr, target_sr=22050)
            sr2 = 22050
        else:
            sr2 = sr
        onset = librosa.onset.onset_strength(y=y, sr=sr2, hop_length=512)
        _, bf = librosa.beat.beat_track(onset_envelope=onset, sr=sr2, hop_length=512)
        beats = [float(t) for t in librosa.frames_to_time(bf, sr=sr2, hop_length=512)]
        onset = np.interp(np.arange(0, dur, HOP_S), librosa.frames_to_time(np.arange(len(onset)), sr=sr2,
                                                                          hop_length=512), onset)
    except Exception:
        pass
    if len(beats) >= 4:                     # beat grid ko poore track par phailao (halke intro mein beats nahi milte)
        period = float(np.median(np.diff(beats)))
        if 0.2 < period < 2.0:
            grid = list(np.arange(beats[0], -1e-6, -period))[1:][::-1] + beats
            k = beats[-1] + period
            while k <= dur:
                grid.append(k)
                k += period
            beats = sorted(set(round(b, 4) for b in grid if b >= 0))
    starts = [t for t in beats if t <= last + 1e-6]
    if len(starts) < 3:
        starts = list(np.arange(0.0, last + 1e-6, 0.5)) or [0.0]
    return starts, onset


def pick_section(track: np.ndarray, sr: int, need: float, ref: np.ndarray | None = None,
                 ref_sr: int | None = None) -> Pick:
    """track/ref: (n,) mono or (n, ch). Returns best start (seconds)."""
    mono = track.mean(1) if track.ndim == 2 else track
    dur = len(mono) / sr
    if dur <= need + 0.05:
        return Pick(0.0, 0.0, None, 0.0, 1)
    env = envelope_db(mono, sr)
    ref_env = None
    if ref is not None and len(ref):
        rm = ref.mean(1) if ref.ndim == 2 else ref
        ref_env = _smooth(envelope_db(rm, ref_sr or sr), 10)
    starts, onset = candidate_starts(mono, sr, need)
    w = int(round(need / HOP_S))
    top = float(env.max()) if len(env) else 0.0
    onorm = onset / onset.max() if len(onset) and onset.max() > 0 else None
    best: Pick | None = None
    for s in starts:
        i = int(round(s / HOP_S))
        e = env[i:i + w]
        if len(e) < max(5, w // 2):
            continue
        silence = float(np.mean(e < top - 35))
        med = float(np.median(e))
        drops = float(np.mean(e < med - 15))
        corr = _corr(_smooth(e, 10), ref_env) if ref_env is not None else None
        on = float(onorm[i]) if onorm is not None and i < len(onorm) else 0.5
        if corr is not None:
            score = 0.45 * (corr + 1) / 2 + 0.25 * (1 - silence) + 0.15 * (1 - drops) + 0.15 * on
        else:
            score = 0.45 * (1 - silence) + 0.30 * (1 - drops) + 0.25 * on
        if s < 0.5:                       # bilkul shuru: aksar adhoora intro
            score -= 0.03
        if best is None or score > best.score:
            best = Pick(round(float(s), 3), round(score, 4), None if corr is None else round(corr, 3),
                        round(silence, 3), len(starts))
    return best or Pick(0.0, 0.0, None, 0.0, len(starts))


def cut(track: np.ndarray, sr: int, start: float, need: float, fade_in_s: float = 0.015,
        fade_out_s: float = 0.3) -> np.ndarray:
    """(n, ch) -> exactly need seconds from start, short fade-in (sirf jab beech se kaata) + fade-out."""
    a = int(round(start * sr))
    n = int(round(need * sr))
    y = track[a:a + n].copy()
    if len(y) < n:                                    # aakhir mein thoda kam: shuru se bharo
        y = track[:n].copy() if len(track) >= n else np.pad(track, ((0, n - len(track)), (0, 0)))
        a = 0
    if a > 0 and fade_in_s > 0:
        k = min(len(y), int(fade_in_s * sr))
        y[:k] *= np.linspace(0, 1, k)[:, None]
    k = min(len(y) // 4, int(fade_out_s * sr))
    if k > 0:
        y[-k:] *= np.linspace(1, 0, k)[:, None]
    return y
