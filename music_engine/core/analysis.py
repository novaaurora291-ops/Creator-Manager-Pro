"""Local BPM + key (with confidence) from the accompaniment stem, and Gemini vs local reconciliation.

Tempo: onset autocorrelation at fine resolution (hop 128), comb over 4 beat multiples, librosa's tempo prior
picks the octave, folded into 70-150. Confidence = how far the tempo peak stands above the rest of the
tempo curve, reduced when the 3/2 (triplet) alternative is almost as strong.
Key: Krumhansl-Kessler profiles on the harmonic part's chroma. Confidence = best correlation and its margin
over the next key that is NOT the relative major/minor (relative keys share notes, so the margin between
them says nothing about the pitch set)."""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from .ffmpeg_utils import SR
from .models import Segment

_MAJOR = np.array([6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88])
_MINOR = np.array([6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17])
_NOTES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]
_FLATS = {"DB": "C#", "EB": "D#", "GB": "F#", "AB": "G#", "BB": "A#", "CB": "B", "FB": "E", "E#": "F", "B#": "C"}

BPM_LO, BPM_HI = 70.0, 150.0
TEMPO_CONF_OK = 0.35          # is se kam = local tempo par bharosa nahi
KEY_CORR_OK = 0.70            # KK correlation
KEY_MARGIN_OK = 0.08


@dataclass
class TempoInfo:
    bpm: float = 0.0              # folded 70-150, 0.1 precision
    conf: float = 0.0             # 0..1
    alt: float = 0.0              # 3/2 or 2/3 alternative (folded)
    alt_ratio: float = 0.0        # alt strength / main strength


@dataclass
class KeyInfo:
    key: str = ""
    corr: float = 0.0
    margin: float = 0.0
    top: list = field(default_factory=list)

    @property
    def confident(self) -> bool:
        return bool(self.key) and self.corr >= KEY_CORR_OK and self.margin >= KEY_MARGIN_OK


# ---------------------------------------------------------------- helpers
def fold(bpm: float, lo: float = BPM_LO, hi: float = BPM_HI) -> float:
    if not bpm or bpm <= 0:
        return 0.0
    while bpm >= hi:
        bpm /= 2
    while bpm < lo:
        bpm *= 2
    return bpm


def parse_key(key: str) -> tuple[int, str] | None:
    """'A# minor' / 'Bb major' / 'F#m' -> (pitch class, 'major'|'minor')."""
    if not key:
        return None
    parts = str(key).strip().replace("♯", "#").replace("♭", "b").split()
    if not parts:
        return None
    note = parts[0]
    mode = parts[1].lower() if len(parts) > 1 else ""
    if len(note) > 1 and note.endswith("m") and not mode:
        note, mode = note[:-1], "minor"
    n = note[0].upper() + note[1:]
    n = _FLATS.get(n.upper(), n) if len(n) > 1 else n
    if n not in _NOTES:
        return None
    return _NOTES.index(n), ("minor" if mode.startswith("min") or mode == "m" else "major")


def key_name(pc: int, mode: str) -> str:
    return f"{_NOTES[pc % 12]} {mode}"


def relative_of(key: str) -> str:
    k = parse_key(key)
    if not k:
        return ""
    pc, mode = k
    return key_name(pc + 3, "major") if mode == "minor" else key_name(pc - 3, "minor")


def tonic_major_pc(key: str) -> int | None:
    """Pitch set ka id: major key ka root (minor ka relative major)."""
    k = parse_key(key)
    if not k:
        return None
    pc, mode = k
    return (pc + 3) % 12 if mode == "minor" else pc


# ---------------------------------------------------------------- audio
def _music_audio(accomp: np.ndarray, segs: list[Segment], sr: int = 22050) -> np.ndarray:
    import librosa
    mono = accomp.mean(0) if accomp.ndim == 2 else accomp
    parts = [mono[int(s.start * SR): int(s.end * SR)] for s in segs if s.replaced]
    y = np.concatenate(parts) if parts else mono
    return librosa.resample(y, orig_sr=SR, target_sr=sr) if len(y) else y


def tempo_info(y: np.ndarray, sr: int = 22050) -> TempoInfo:
    import librosa
    if len(y) < sr * 3:
        return TempoInfo()
    hop = 128
    fps = sr / hop
    oe = librosa.onset.onset_strength(y=y, sr=sr, hop_length=hop)
    oe = oe - oe.mean()
    max_lag = int(fps * 60 / 45 * 4) + 4
    ac = librosa.autocorrelate(oe, max_size=min(len(oe), max_lag))
    if ac[0] <= 0:
        return TempoInfo()
    ac = ac / ac[0]
    lags = np.arange(len(ac))

    def strength(b: float) -> float:
        if b <= 0:
            return 0.0
        lag = fps * 60 / b
        ks = [k for k in (1, 2, 3, 4) if k * lag < len(ac) - 1]
        return float(np.mean([np.interp(k * lag, lags, ac) for k in ks])) if ks else 0.0

    grid = np.arange(45.0, 220.0, 0.25)
    s = np.array([strength(b) for b in grid])
    # octave: librosa prior (120 ke aas paas) se, phir fine peak
    coarse = float(np.atleast_1d(librosa.feature.tempo(y=y, sr=sr, aggregate=np.median))[0])
    t0 = fold(coarse)
    fam = [t0 * m for m in (0.5, 1, 2) if 45 <= t0 * m < 220]
    best_b, best_s = t0, -1.0
    for c in fam:
        win = grid[(grid >= c * 0.96) & (grid <= c * 1.04)]
        for b in win:
            v = strength(b)
            if v > best_s:
                best_b, best_s = b, v
    bpm = round(fold(best_b), 1)
    med, sd = float(np.median(s)), float(np.std(s)) + 1e-9
    z = (best_s - med) / sd
    conf = float(np.clip((z - 1.0) / 3.0, 0, 1))
    # 3/2 ghalti: triplet hats / dotted rhythm
    alts = []
    for m in (1.5, 2 / 3):
        c = fold(bpm * m)
        win = grid[(grid >= c * 0.97) & (grid <= c * 1.03)]
        fam2 = list(win) + list(win * 2) + list(win / 2)
        alts.append((max(strength(b) for b in fam2), c))
    alt_s, alt = max(alts)
    main_s = max(strength(bpm), strength(bpm * 2), strength(bpm / 2))
    alt_ratio = float(alt_s / main_s) if main_s > 0 else 0.0
    if alt_ratio > 0.85:
        conf *= float(np.clip((1.0 - alt_ratio) / 0.15, 0.2, 1.0))
    return TempoInfo(bpm, round(conf, 2), round(alt, 1), round(alt_ratio, 2))


def key_info(y: np.ndarray, sr: int = 22050) -> KeyInfo:
    import librosa
    if len(y) < sr * 3:
        return KeyInfo()
    h = librosa.effects.harmonic(y, margin=3)
    chroma = librosa.feature.chroma_cqt(y=h, sr=sr, bins_per_octave=36).mean(1)
    if not np.isfinite(chroma).all() or chroma.std() < 1e-6:
        return KeyInfo()
    res = []
    for i in range(12):
        for prof, mode in ((_MAJOR, "major"), (_MINOR, "minor")):
            res.append((float(np.corrcoef(np.roll(prof, i), chroma)[0, 1]), key_name(i, mode)))
    res.sort(reverse=True)
    best_c, best = res[0]
    rel = relative_of(best)
    other = next((c for c, k in res[1:] if k != rel), 0.0)
    return KeyInfo(best, round(best_c, 3), round(best_c - other, 3), [(k, round(c, 3)) for c, k in res[:4]])


def estimate_bpm(y: np.ndarray, sr: int = 22050) -> float:
    return round(tempo_info(y, sr).bpm)


def estimate_key(y: np.ndarray, sr: int = 22050) -> str:
    return key_info(y, sr).key


def analyze_full(accomp: np.ndarray, segs: list[Segment]) -> tuple[TempoInfo, KeyInfo]:
    y = _music_audio(accomp, segs)
    return tempo_info(y), key_info(y)


def analyze(accomp: np.ndarray, segs: list[Segment]) -> tuple[float, str]:
    t, k = analyze_full(accomp, segs)
    return round(t.bpm), k.key


def analyze_file(path: str) -> tuple[float, str, float]:
    """BPM, key, duration of a generated track (used to score variants)."""
    import librosa
    y, sr = librosa.load(path, sr=22050, mono=True)
    return round(tempo_info(y, sr).bpm, 1), key_info(y, sr).key, len(y) / sr


def analyze_file_full(path: str) -> tuple[TempoInfo, KeyInfo, float]:
    import librosa
    y, sr = librosa.load(path, sr=22050, mono=True)
    return tempo_info(y, sr), key_info(y, sr), len(y) / sr


# ---------------------------------------------------------------- Gemini vs local
def reconcile_bpm(local: float, local_conf: float, gem: float, gem_conf: str = "", trusted: bool = False,
                  src: str = "gemini") -> tuple[float, str]:
    """Returns (bpm, reason).
    - trusted=True: analyzer ne audio khud NAAP kar diya (ChatGPT Work mode / external JSON). Octave match par local
      ka precise number, warna analyzer ka (local beat tracker 3/4, 4/3 par phisalta hai: reel3 103 vs asli 78).
    - Local tempo precise hai lekin octave (x2 / x0.5) nahi jaanta: Gemini ke 8% andar wala multiple lo.
    - 3/2 multiple (triplet hats) sirf tab jab local ka bharosa kam ho ya Gemini 'high' confident ho aur local medium.
    - Bilkul alag: local confident ho to local, warna Gemini."""
    gem = float(gem or 0)
    local = float(local or 0)
    if not local:
        return (round(gem), f"{src} (local nahi)") if gem else (0.0, "none")
    if not gem:
        return round(local), f"local ({src} nahi)"
    rel = lambda b: abs(b - gem) / gem
    cand = min((local * m for m in (1, 2, 0.5)), key=rel)
    if trusted:
        if rel(cand) <= 0.03:
            return round(cand), ("agree" if cand == local else f"local x{cand / local:g} ({src} octave)")
        return round(gem), f"{src} (measured; local {local:g} nahi mila)"
    if rel(cand) <= 0.08:
        return round(cand), ("agree" if cand == local else f"local x{cand / local:g} ({src} octave)")
    trip = min((local * m for m in (1.5, 2 / 3, 3, 1 / 3)), key=rel)
    gem_high = str(gem_conf).lower() == "high"
    if rel(trip) <= 0.05 and (local_conf < TEMPO_CONF_OK or (gem_high and local_conf < 0.6)):
        return round(trip), f"local x{trip / local:.3g} (3/2, local conf {local_conf:.2f})"
    if local_conf >= TEMPO_CONF_OK:
        return round(local), f"local (conf {local_conf:.2f}; gemini {gem:g} nahi mila)"
    return round(gem), f"gemini (local conf {local_conf:.2f} kam)"


def reconcile_key(local: KeyInfo | None, gem_key: str, gem_conf: str = "", trusted: bool = False,
                  src: str = "gemini") -> tuple[str, str]:
    """Returns (key, reason). Relative major/minor (same notes) par Gemini ka mode lo; parallel ya alag key par
    local confident ho to local, warna Gemini. trusted (ChatGPT ne naapa): analyzer jeetta hai, sirf tab nahi jab
    local bohat mazboot ho aur analyzer khud 'low' kahe."""
    lk = local.key if local else ""
    g = parse_key(gem_key)
    if not g:
        return lk, f"local ({src} nahi)" if lk else "none"
    gk = key_name(*g)
    if not lk:
        return gk, f"{src} (local nahi)"
    if lk == gk:
        return lk, "agree"
    confident = local.confident
    strong = confident and local.corr >= 0.8 and local.margin >= 0.15
    if trusted:
        if strong and str(gem_conf).lower() == "low":
            return lk, f"local (strong corr {local.corr:.2f}; {src} {gk} low)"
        return gk, f"{src} (measured; local {lk} corr {local.corr:.2f})"
    if tonic_major_pc(lk) == tonic_major_pc(gk):           # relative: same notes, mode ka sawal
        rel_c = next((c for k, c in (local.top or []) if k == gk), None)
        if rel_c is not None and local.corr - rel_c >= 0.2 and str(gem_conf).lower() != "high":
            return lk, f"local (relative {gk} se {local.corr - rel_c:.2f} behtar)"
        return gk, "gemini mode (relative key, same notes)"
    if confident and (strong or str(gem_conf).lower() != "high"):
        return lk, f"local (corr {local.corr:.2f}, margin {local.margin:.2f}; gemini {gk} se mel nahi)"
    return gk, f"gemini (local {lk} kamzor: corr {local.corr:.2f}, margin {local.margin:.2f})"


def match_score(bpm_a: float, key_a: str, bpm_b: float, key_b: str) -> float:
    """0..100: how close a generated track is to the original (tempo matters most)."""
    score = 100.0
    if bpm_a and bpm_b:
        ratio = max(min(bpm_a, b) / max(bpm_a, b) for b in (bpm_b, bpm_b * 2, bpm_b / 2))   # half/double = same groove
        score -= (1 - ratio) * 200
    if key_a and key_b and key_a != key_b:
        same_root = key_a.split()[0] == key_b.split()[0]
        same_set = tonic_major_pc(key_a) == tonic_major_pc(key_b)
        score -= 5 if same_set else (8 if same_root else 15)
    return float(max(0.0, min(100.0, round(score))))
