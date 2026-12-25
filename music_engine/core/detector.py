"""Local music detection from stems (no internet needed).
Music present  = accompaniment stem is loud enough for long enough.
Voice present  = vocals stem is loud enough.
Result: list of Segments covering the whole video, each KEEP / MUSIC_ONLY / MUSIC_VOICE."""
from __future__ import annotations

import numpy as np

from .ffmpeg_utils import SR
from .models import Kind, Segment

HOP = 0.1  # seconds per analysis frame


def frame_db(x: np.ndarray, hop_s: float = HOP) -> np.ndarray:
    mono = x.mean(0) if x.ndim == 2 else x
    hop = int(SR * hop_s)
    n = max(1, len(mono) // hop)
    frames = mono[: n * hop].reshape(n, hop)
    rms = np.sqrt((frames ** 2).mean(1) + 1e-12)
    return 20 * np.log10(rms + 1e-9)


def _smooth(mask: np.ndarray, win: int) -> np.ndarray:
    if win <= 1:
        return mask
    k = np.ones(win) / win
    return np.convolve(mask.astype(float), k, mode="same") > 0.5


def _runs(mask: np.ndarray) -> list[tuple[int, int]]:
    out, start = [], None
    for i, v in enumerate(mask):
        if v and start is None:
            start = i
        elif not v and start is not None:
            out.append((start, i)); start = None
    if start is not None:
        out.append((start, len(mask)))
    return out


def detect(stems: dict[str, np.ndarray], duration: float, threshold_db: float = -32.0,
           min_music_s: float = 3.0, merge_gap_s: float = 4.0, rel_db: float = 18.0) -> list[Segment]:
    acc_db = frame_db(stems["accomp"])
    voc_db = frame_db(stems["vocals"])
    n = min(len(acc_db), len(voc_db))
    acc_db, voc_db = acc_db[:n], voc_db[:n]
    # music: accompaniment within `rel_db` of its own loud level (and above an absolute floor)
    acc_peak = np.percentile(acc_db, 99)
    music = _smooth(acc_db > max(threshold_db, acc_peak - rel_db), int(2.0 / HOP))
    # voice: vocals stem clearly present and not just music bleed
    voc_peak = np.percentile(voc_db, 99)
    voice = _smooth((voc_db > voc_peak - 14) & (voc_db > acc_db - 4), int(0.6 / HOP))

    runs = _runs(music)
    merged: list[list[int]] = []
    for a, b in runs:
        if merged and (a - merged[-1][1]) * HOP <= merge_gap_s:
            merged[-1][1] = b
        else:
            merged.append([a, b])
    merged = [r for r in merged if (r[1] - r[0]) * HOP >= min_music_s]

    spans = []
    for a, b in merged:
        s, e = a * HOP, min(duration, b * HOP)
        if s < 1.0:
            s = 0.0
        if duration - e < 1.0:
            e = duration
        vf = float(voice[a:b].mean()) if b > a else 0.0
        spans.append((s, e, vf))
    return build_segments(spans, duration)


def build_segments(spans: list[tuple[float, float, float]], duration: float) -> list[Segment]:
    """spans = [(start, end, voice_fraction)] of music; gaps become KEEP segments."""
    segs: list[Segment] = []
    cursor = 0.0
    for s, e, vf in sorted(spans):
        s = max(s, cursor)
        if e - s < 0.05:
            continue
        if s - cursor > 0.05:
            segs.append(Segment(cursor, s, Kind.KEEP))
        elif segs:
            s = cursor
        kind = Kind.MUSIC_VOICE if vf > 0.25 else Kind.MUSIC_ONLY
        segs.append(Segment(s, e, kind, note=f"voice {vf:.0%}"))
        cursor = e
    if duration - cursor > 0.05:
        segs.append(Segment(cursor, duration, Kind.KEEP))
    elif segs:
        segs[-1].end = duration
    if not segs:
        segs = [Segment(0.0, duration, Kind.KEEP)]
    return segs


def summary(segs: list[Segment]) -> str:
    rep = [s for s in segs if s.replaced]
    if not rep:
        return "—"
    if len(rep) == 1 and rep[0].start == 0 and rep[0].end == segs[-1].end:
        return "Full"
    return ", ".join(f"{s.start:.0f}–{s.end:.0f}" for s in rep) + "s"
