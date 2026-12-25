"""Builds the final soundtrack.
KEEP          -> original audio, untouched
MUSIC_ONLY    -> new music only (original muted)
MUSIC_VOICE   -> separated voice + new music ducked under the voice
Boundaries use equal-power crossfades. New music is level-matched to the original music in that segment."""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from .ffmpeg_utils import SR
from .models import Kind, Segment


@dataclass
class MixParams:
    music_gain_db: float = -1.0      # relative to the ORIGINAL music level in that segment
    duck_db: float = -10.0
    crossfade_s: float = 1.0
    loudness_lufs: float = -14.0     # 0 = off (sirf jab match_original_loudness False ho)
    keep_sfx: bool = False
    sfx_gain_db: float = -3.0
    track_offset_s: float = 0.0
    # track mutes (render par asar). old_music default muted = replaced hisse mein purana music nahi.
    mute_original: bool = False      # non-replaced hisse: original audio band (voice stem phir bhi chalega)
    mute_voice: bool = False         # separated voice/vocals band
    mute_old_music: bool = True      # replaced hisse mein purana music wapas mat daalo
    mute_new_music: bool = False     # AI music band (sirf check karne ke liye)
    match_original_loudness: bool = True   # final mix = original video ki integrated LUFS (fixed -14 nahi)
    voice_mid_only: bool = True      # narration stem ka sirf center: wide (side) mein bachi original backing vocals hatao
    match_width: bool = True         # AI track ki stereo width original jitni (ACE-Step output bohat wide/phasey hota hai)
    width_tolerance_db: float = 3.0  # original se itna zyada wide chalega


def db(x: float) -> float:
    return 10 ** (x / 20)


def rms(x: np.ndarray) -> float:
    return float(np.sqrt(np.mean(x ** 2) + 1e-12))


def loudness_db(x: np.ndarray, sr: int = SR) -> float:
    """Kaan jaisi loudness (LUFS, K-weighted, gated) jahan ho sake; bohat chhota/khamosh ho to RMS dBFS.
    x: (ch, n). RMS bass-heavy 808 tracks ko zyada loud samajhta hai, LUFS nahi."""
    try:
        if x.shape[1] >= int(0.5 * sr):
            import pyloudnorm as pyln
            v = pyln.Meter(sr).integrated_loudness(x.T.astype(np.float64))
            if np.isfinite(v) and v > -70:
                return float(v)
    except Exception:
        pass
    return 20 * np.log10(rms(x))


def fit_length(track: np.ndarray, n: int, offset: int = 0, xfade: int = int(0.5 * SR)) -> np.ndarray:
    """Take n samples from the track; loop with a crossfade if it is too short."""
    track = track[:, offset:] if offset < track.shape[1] - SR else track
    if track.shape[1] >= n:
        return track[:, :n].copy()
    out = track.copy()
    while out.shape[1] < n:
        xf = min(xfade, out.shape[1] // 4, track.shape[1] // 4)
        if xf <= 0:
            out = np.concatenate([out, track], axis=1)
            continue
        fade = np.linspace(0, 1, xf)[None]
        head = out[:, :-xf]
        mid = out[:, -xf:] * np.cos(fade * np.pi / 2) + track[:, :xf] * np.sin(fade * np.pi / 2)
        out = np.concatenate([head, mid, track[:, xf:]], axis=1)
    return out[:, :n]


def side_mid_db(x: np.ndarray) -> float:
    """Stereo width: side RMS - mid RMS (dB). Mono = -inf; jitna bara utna wide. x: (2, n)."""
    if x.shape[0] < 2:
        return -120.0
    mid, side = (x[0] + x[1]) / 2, (x[0] - x[1]) / 2
    return 20 * np.log10((rms(side) + 1e-9) / (rms(mid) + 1e-9))


def narrow_to(music: np.ndarray, ref: np.ndarray, tolerance_db: float = 3.0, floor_db: float = -20.0) -> np.ndarray:
    """Dec 2026 naap: ACE-Step tracks ka L/R correlation 0.2-0.4 (side sirf 2-4 dB mid se neeche) jabke originals
    0.84-0.99 the. Phone (mono/narrow speaker) par aisa track ~2-3 dB patla aur 'phasey' lagta hai. Side ko
    original ki width + tolerance tak kam karo (kabhi wide nahi karte)."""
    if music.shape[0] < 2 or ref.shape[0] < 2:
        return music
    want = max(side_mid_db(ref), floor_db) + tolerance_db
    have = side_mid_db(music)
    if have <= want:
        return music
    g = db(want - have)
    mid, side = (music[0] + music[1]) / 2, (music[0] - music[1]) / 2 * g
    return np.stack([mid + side, mid - side]).astype(music.dtype)


def voice_envelope(vocals: np.ndarray, hop: int = 1024, thr_db: float = -38.0) -> np.ndarray:
    mono = np.abs(vocals).mean(0)
    n = len(mono)
    frames = int(np.ceil(n / hop))
    pad = np.pad(mono, (0, frames * hop - n))
    lev = 20 * np.log10(np.sqrt((pad.reshape(frames, hop) ** 2).mean(1)) + 1e-9)
    active = np.clip((lev - thr_db) / 6.0, 0, 1)
    # attack fast, release slow
    out = np.zeros_like(active)
    a_att, a_rel = 0.5, 0.06
    for i, v in enumerate(active):
        prev = out[i - 1] if i else 0
        out[i] = prev + (a_att if v > prev else a_rel) * (v - prev)
    return np.repeat(out, hop)[:n]


def sfx_mask(n: int, sfx: list[dict], segments: list[Segment], fade_s: float = 0.15) -> np.ndarray:
    """1 inside SFX ranges that are NOT inside a replaced segment, else 0 (short fades)."""
    m = np.zeros(n, dtype=np.float32)
    for fx in sfx:
        try:
            a, b = int(float(fx["start"]) * SR), int(float(fx["end"]) * SR)
        except Exception:
            continue
        m[max(0, a):min(n, b)] = 1
    for seg in segments:
        if seg.replaced:
            m[int(seg.start * SR):int(seg.end * SR)] = 0
    k = max(1, int(fade_s * SR))
    if m.any():
        m = np.convolve(m, np.ones(k) / k, mode="same").astype(np.float32)
    return m


def _weight(n_total: int, seg: Segment, xf: float, duration: float) -> tuple[int, int, np.ndarray]:
    """Weight curve (0 = original, 1 = replaced) EXACTLY inside [seg.start, seg.end].
    Crossfade segment ke andar hota hai, bahar nahi nikalta."""
    a, b = int(seg.start * SR), min(n_total, int(seg.end * SR))
    t = np.arange(a, b) / SR
    w = np.ones(b - a)
    xf = min(xf, max(0.0, (seg.end - seg.start) / 3))
    if seg.start > 0.01 and xf > 0:
        w = np.minimum(w, np.clip((t - seg.start) / xf, 0, 1))
    if seg.end < duration - 0.01 and xf > 0:
        w = np.minimum(w, np.clip((seg.end - t) / xf, 0, 1))
    return a, b, np.sin(w * np.pi / 2)


def mix(original: np.ndarray, stems: dict[str, np.ndarray], segments: list[Segment], track: np.ndarray,
        params: MixParams, sfx: list[dict] | None = None) -> np.ndarray:
    n = original.shape[1]
    duration = n / SR
    vocals = stems["vocals"][:, :n]
    accomp = stems["accomp"][:, :n]
    if vocals.shape[1] < n:
        vocals = np.pad(vocals, ((0, 0), (0, n - vocals.shape[1])))
        accomp = np.pad(accomp, ((0, 0), (0, n - accomp.shape[1])))
    voice_on, old_on, new_on = not params.mute_voice, not params.mute_old_music, not params.mute_new_music
    if not params.mute_original and old_on and voice_on:
        out = original.astype(np.float32).copy()          # sab on = bit-identical original
    elif params.mute_original:
        out = np.zeros_like(original, dtype=np.float32)
    else:
        # Old music MUTE poori video par lagta hai: purana music kahin nahi bajega.
        # Sirf Gemini ke bataye SFX hisson (clippers, dryer...) mein accomp stem rakha jata hai.
        out = np.zeros_like(original, dtype=np.float32)
        if voice_on:
            out += vocals
        if old_on:
            out += accomp
        else:
            out += accomp * sfx_mask(n, sfx or [], segments)[None]
    offset = int(params.track_offset_s * SR)

    for seg in segments:
        if not seg.replaced or seg.length < 0.2:
            continue
        a, b, w = _weight(n, seg, params.crossfade_s, duration)
        L = b - a
        music = fit_length(track, L, offset)
        # level match (LUFS): naya music utna hi loud jitna original music tha (+ user gain).
        # MUSIC_ONLY: original gaane ke vocals bhi music ka hissa the -> poore original mix se match.
        # MUSIC_VOICE: vocals stem = creator ki awaaz -> sirf accomp (purane music) se match.
        ref = accomp[:, a:b] if seg.kind == Kind.MUSIC_VOICE else original[:, a:b]
        if params.match_width:
            music = narrow_to(music, ref, params.width_tolerance_db)
        gain_db = loudness_db(ref) - loudness_db(music) + params.music_gain_db
        music *= db(float(np.clip(gain_db, -40, 24)))

        if not new_on:
            music = music * 0
        if seg.kind == Kind.MUSIC_VOICE and voice_on:
            voice = vocals[:, a:b]
            if params.voice_mid_only and voice.shape[0] == 2:
                mid = voice.mean(0)                      # creator mic center mein; gaane ki harmonies wide
                voice = np.stack([mid, mid])
            env = voice_envelope(voice)
            duck = 1 - (1 - db(params.duck_db)) * env
            repl = music * duck[None] + voice
        else:
            repl = music
        if old_on:
            repl = repl + accomp[:, a:b]

        keep = np.sqrt(np.clip(1 - w ** 2, 0, 1))          # equal-power partner of w
        out[:, a:b] = out[:, a:b] * keep[None] + repl * w[None]

    # match_original_loudness: har replaced hissa pehle hi original ki LUFS par hai, isliye poore mix par koi gain
    # nahi (KEEP wale hisse bilkul original rehte hain); sirf peak limiter. Warna fixed LUFS target.
    target = 0.0 if params.match_original_loudness else params.loudness_lufs
    return finalize(out, target)


def limit(x: np.ndarray, ceiling: float = 0.97, sr: int = SR, attack_s: float = 0.005,
          release_s: float = 0.08) -> np.ndarray:
    """Peak limiter: sirf peaks ke aas paas gain kam (look-ahead + smooth release). Pehle poore signal par tanh
    lagta tha = har sample par distortion. x: (ch, n)."""
    from scipy.ndimage import minimum_filter1d, uniform_filter1d
    peak = np.abs(x).max(0)
    if peak.max() <= ceiling:
        return x
    need = np.minimum(1.0, ceiling / np.maximum(peak, 1e-9))
    w = max(1, int(attack_s * sr))
    g = minimum_filter1d(need, size=2 * w + 1, mode="nearest")      # look-ahead window
    g = uniform_filter1d(g, size=w, mode="nearest")                  # smooth; har jagah <= zaroori gain
    r = max(1, int(release_s * sr))
    g = np.minimum(g, uniform_filter1d(minimum_filter1d(g, size=r, mode="nearest"), size=r, mode="nearest"))
    y = x * g[None]
    over = np.abs(y).max()
    if over > ceiling:                                               # safety (numerical)
        y *= ceiling / over
    return y


def finalize(x: np.ndarray, lufs: float, ceiling: float = 0.84) -> np.ndarray:
    """ceiling 0.84 = -1.5 dBFS: AAC encode ke baad bhi true peak ~ -1 dBTP ke andar rahe."""
    if lufs and lufs < 0:
        cur = loudness_db(x)
        if np.isfinite(cur):
            x = x * db(float(np.clip(lufs - cur, -30, 20)))
    x = limit(x, ceiling)
    return x.astype(np.float32)
