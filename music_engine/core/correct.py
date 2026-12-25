"""Free local correction of a generated track: time-stretch to the target BPM and pitch-shift to the target key.
Backend order: rubberband CLI (pyrubberband ka engine) > ffmpeg ka rubberband filter > librosa (phase vocoder).
Har faisla log hota hai; detection ka bharosa kam ho to woh hissa skip."""
from __future__ import annotations

import json
import math
import shutil
import subprocess
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Callable

import numpy as np

from . import analysis as A

Log = Callable[[str], None]

# Dec 2026: pehle 0.8-1.25 tha; reel2 x0.817 stretch par transients/bass dhundle ho gaye. Original music poora
# hat jata hai, isliye exact BPM ki zaroorat nahi: track apne tempo par zyada achha lagta hai.
# 5% tak (vocals wale track 3%) stretch, warna native tempo.
MAX_STRETCH = 0.05
MAX_STRETCH_VOCAL = 0.03
RATIO_LO, RATIO_HI = 0.8, 1.25      # stretch_ratio ki bahar wali hadd (policy = max_stretch, neeche)
RATIO_TOL = 0.01                    # 1% se kam farq: kuch mat karo
MAX_SEMITONES = 3                   # key_shift ki hadd JAB pitch shift on ho; correct_track mein default band (0)
TEMPO_CONF_MIN = 0.35


def stretch_ratio(measured: float, target: float, lo: float = RATIO_LO, hi: float = RATIO_HI,
                  tol: float = RATIO_TOL) -> float | None:
    """Tempo factor (target / measured) jo track par lagana hai. Half/double time ka khayal: measured x2 / x0.5 mein
    se jo target ke sab se qareeb ho. 1.0 = pehle se theek. None = farq bohat zyada (skip)."""
    if not measured or not target or measured <= 0 or target <= 0:
        return None
    best = min((target / (measured * m) for m in (1.0, 2.0, 0.5)), key=lambda r: abs(math.log(r)))
    if abs(best - 1.0) < tol:
        return 1.0
    if lo <= best <= hi:
        return round(best, 4)
    return None


def key_shift(measured: str, target: str, max_st: int = MAX_SEMITONES) -> int | None:
    """Sab se chhota semitone shift jo measured key ke notes ko target key ke notes par le aaye.
    Relative major/minor ko ek hi notes-set maana jata hai (A minor = C major). None = 3 se zyada / maloom nahi."""
    a, b = A.tonic_major_pc(measured), A.tonic_major_pc(target)
    if a is None or b is None:
        return None
    d = (b - a) % 12
    if d > 6:
        d -= 12
    if d == 6:                       # tritone: dono taraf barabar, neeche jao
        d = -6
    return d if abs(d) <= max_st else None


@dataclass
class Correction:
    target_bpm: float = 0.0
    target_key: str = ""
    raw_bpm: float = 0.0
    raw_bpm_conf: float = 0.0
    raw_key: str = ""
    raw_key_corr: float = 0.0
    tempo: float = 1.0               # applied tempo factor
    semitones: int = 0
    backend: str = ""
    after_bpm: float = 0.0
    after_key: str = ""
    notes: list[str] = field(default_factory=list)
    out: str = ""

    @property
    def applied(self) -> bool:
        return self.tempo != 1.0 or self.semitones != 0

    def summary(self) -> str:
        parts = []
        if self.tempo != 1.0:
            parts.append(f"tempo x{self.tempo:.3f} ({self.raw_bpm:g}→{self.target_bpm:g} BPM)")
        if self.semitones:
            parts.append(f"pitch {self.semitones:+d} st ({self.raw_key}→{self.target_key})")
        txt = ", ".join(parts) if parts else "no change"
        if self.notes:
            txt += " · " + "; ".join(self.notes)
        return txt


def _have_rubberband_cli() -> str | None:
    return shutil.which("rubberband") or shutil.which("rubberband-r3")


def _ffmpeg_has_rubberband() -> bool:
    try:
        from .ffmpeg_utils import _bin
        p = subprocess.run([_bin("ffmpeg"), "-hide_banner", "-filters"], capture_output=True, text=True, timeout=30,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return " rubberband " in p.stdout
    except Exception:
        return False


def apply(src: Path, dst: Path, tempo: float, semitones: int, backend: str = "auto") -> str:
    """Track ko stretch/shift karke dst likho. Returns backend ka naam."""
    rb = _have_rubberband_cli() if backend in ("auto", "rubberband") else None
    if rb:
        cmd = [rb, "-3", "-T", f"{tempo:.6f}", "-p", f"{semitones}", "--centre-focus", "-q", str(src), str(dst)]
        if semitones:
            cmd.insert(-2, "--formant")
        p = subprocess.run(cmd, capture_output=True, text=True,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if p.returncode == 0 and dst.exists():
            return "rubberband-cli"
    if backend in ("auto", "ffmpeg") and _ffmpeg_has_rubberband():
        from .ffmpeg_utils import _bin, run
        pitch = 2 ** (semitones / 12)
        af = (f"rubberband=tempo={tempo:.6f}:pitch={pitch:.6f}:pitchq=quality"
              f"{':formant=preserved' if semitones else ''}"
              f":transients=crisp:detector=compound:phase=laminar:window=standard:channels=together")
        run([_bin("ffmpeg"), "-y", "-v", "error", "-i", str(src), "-af", af, "-c:a", "pcm_f32le", str(dst)])
        return "ffmpeg-rubberband"
    import librosa
    import soundfile as sf
    x, sr = sf.read(str(src), dtype="float32", always_2d=True)
    chans = []
    for c in range(x.shape[1]):
        y = x[:, c]
        if tempo != 1.0:
            y = librosa.effects.time_stretch(y, rate=tempo)
        if semitones:
            y = librosa.effects.pitch_shift(y, sr=sr, n_steps=semitones)
        chans.append(y)
    n = min(len(c) for c in chans)
    sf.write(str(dst), np.stack([c[:n] for c in chans], 1), sr, subtype="FLOAT")
    return "librosa"


def correct_track(src: Path, target_bpm: float, target_key: str, log: Log | None = None,
                  max_st: int = 0, backend: str = "auto", max_stretch: float = MAX_STRETCH) -> Correction:
    """Generated track ko naapo, zaroorat ho to src ke saath '<stem>.corrected.wav' banao. Report bhi JSON mein."""
    log = log or (lambda m: None)
    c = Correction(target_bpm=float(target_bpm or 0), target_key=target_key or "")
    t, k, _ = A.analyze_file_full(str(src))
    c.raw_bpm, c.raw_bpm_conf = float(t.bpm), float(t.conf)
    c.raw_key, c.raw_key_corr = k.key, float(k.corr)
    tempo, st = 1.0, 0
    if not c.target_bpm:
        c.notes.append("tempo: target BPM nahi")
    elif not t.bpm or t.conf < TEMPO_CONF_MIN:
        c.notes.append(f"tempo skip: detection kamzor (conf {t.conf:.2f})")
    else:
        r = stretch_ratio(t.bpm, c.target_bpm, lo=1 - max_stretch, hi=1 + max_stretch)
        if r is None:
            c.notes.append(f"tempo native: {t.bpm:g} vs {c.target_bpm:g} farq {max_stretch:.0%} se zyada (stretch nahi)")
        else:
            tempo = r
    if max_st <= 0:
        c.notes.append("key: pitch shift band (Settings)")
    elif not c.target_key:
        c.notes.append("key: target key nahi")
    elif not k.confident:
        c.notes.append(f"key skip: detection kamzor (corr {k.corr:.2f}, margin {k.margin:.2f})")
    else:
        d = key_shift(k.key, c.target_key, max_st)
        if d is None:
            c.notes.append(f"key skip: {k.key}→{c.target_key} {max_st} semitone se zyada")
        else:
            st = d
    c.tempo, c.semitones = tempo, st
    if c.applied:
        dst = src.with_name(src.stem.replace(".decoded", "") + ".corrected.wav")
        try:
            c.backend = apply(src, dst, tempo, st, backend)
            c.out = str(dst)
            t2, k2, _ = A.analyze_file_full(str(dst))
            c.after_bpm, c.after_key = float(t2.bpm), k2.key
        except Exception as e:  # correction fail = original track hi use karo
            c.notes.append(f"correction fail: {type(e).__name__}: {str(e)[:120]}")
            c.tempo, c.semitones, c.out = 1.0, 0, ""
    if not c.out:
        c.after_bpm, c.after_key = c.raw_bpm, c.raw_key
    log(f"Correction: raw {c.raw_bpm:g} BPM (conf {c.raw_bpm_conf:.2f}) {c.raw_key or '?'} (corr {c.raw_key_corr:.2f}) "
        f"→ target {c.target_bpm:g} BPM {c.target_key or '?'} → {c.summary()}"
        + (f" [{c.backend}] → after {c.after_bpm:g} BPM {c.after_key}" if c.out else ""))
    try:
        src.with_name(src.stem.replace(".decoded", "") + ".correct.json").write_text(
            json.dumps(asdict(c), indent=2), encoding="utf-8")
    except Exception:
        pass
    return c


def ensure_length(path: Path, need: float, log: Log | None = None) -> Path:
    """Tempo tez karne se track chhota ho jata hai (56 s x1.2 = 46 s). Zaroorat se chhota ho to crossfade loop se
    lamba karo (muft; naya generation nahi)."""
    import soundfile as sf
    from .providers.fal_ace import extend_audio
    info = sf.info(str(path))
    have = info.frames / info.samplerate
    if have + 0.3 >= need:
        return path
    out = path.with_name(path.stem + ".long.wav")
    x, sr = sf.read(str(path), dtype="float32", always_2d=True)
    sf.write(str(out), extend_audio(x, sr, need + 1.0), sr, subtype="FLOAT")
    if log:
        log(f"Track {have:.1f}s tha (correction ke baad), loop karke {need + 1.0:.1f}s kiya")
    return out


def vocal_level_db(path: Path, device: str = "auto", model: str = "htdemucs") -> float | None:
    """Vocals vs music RMS (dB) sirf log ke liye (Demucs se alag karke, jahan music baj raha ho)."""
    import soundfile as sf
    from . import separator
    from .ffmpeg_utils import SR
    src = Path(path)
    x, sr = sf.read(str(src), dtype="float32", always_2d=True)
    if sr != SR:
        import librosa
        x = librosa.resample(x.T, orig_sr=sr, target_sr=SR).T
        tmp = src.with_name(src.stem + ".sr.tmp.wav")
        sf.write(str(tmp), x, SR)
        src = tmp
    try:
        stems = separator._demucs(src, model, separator.pick_device(device), None)
    finally:
        if src != Path(path) and src.exists():
            src.unlink()
    v, m = stems["vocals"].mean(0), stems["accomp"].mean(0)
    hop = SR // 10
    n = min(len(v), len(m)) // hop * hop
    if n == 0:
        return None
    ve = np.sqrt((v[:n].reshape(-1, hop) ** 2).mean(1))
    me = np.sqrt((m[:n].reshape(-1, hop) ** 2).mean(1))
    act = ve > ve.max() * 0.1                       # sirf jahan vocals hain
    if not act.any():
        return None
    return round(20 * math.log10((ve[act].mean() + 1e-9) / (me[act].mean() + 1e-9)), 1)
