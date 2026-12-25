
"""One video, end to end. Every stage writes its result into the video's work folder, so
re-running skips finished stages (resume after crash, and fast re-render after edits)."""
from __future__ import annotations

import hashlib
import json
import random
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

import numpy as np
import soundfile as sf

from . import analysis, detector, ffmpeg_utils as ff, separator
from .config import Settings, get_secret
from .errors import friendly
from .gemini_web import GeminiError, GeminiWeb, polite_delay
from .merge import merge
from .mixer import MixParams, mix
from .models import Kind, MusicProfile, Segment, Variant
from .providers.base import MusicRequest, ProviderError

Progress = Callable[[float, str], None]
Log = Callable[[str], None]

STAGES = ["Waiting", "Extracting", "Separating", "Detecting", "Gemini scan", "Generating", "Mixing", "Exporting", "Done"]


def trim_to_need(wav: Path, need: float, ref: np.ndarray | None = None, ref_sr: int | None = None,
                 log: Log | None = None) -> Path:
    """AI track ko utna hi lamba karo jitna video mein chahiye.
    ref (original music, (n, ch)) diya ho: lambe track mein se woh hissa jo original ki energy se sab se zyada mile
    (section.pick_section). Warna purana tareeqa: shuru ka silence skip, end par chhota fade.
    Natija '<stem>.fit<need>.wav' cache hota hai (fit_variants bina ref ke wahi file uthata hai)."""
    out = wav.with_name(wav.stem.replace(".decoded", "") + f".fit{int(round(need * 10))}.wav")
    if out.exists():
        return out
    x, sr = sf.read(str(wav), always_2d=True)
    if ref is not None:
        try:
            from .section import cut, pick_section
            pk = pick_section(x, sr, need, ref, ref_sr)
            y = cut(x, sr, pk.start, need)
            sf.write(str(out), y, sr)
            out.with_suffix(".json").write_text(json.dumps(pk.__dict__), encoding="utf-8")
            if log:
                log(pk.summary())
            return out
        except Exception as e:  # selection kabhi pipeline na roke
            if log:
                log(f"section selection skip ({type(e).__name__}: {e})")
    mono = np.abs(x).mean(1)
    hop = int(0.05 * sr)
    frames = mono[: len(mono) // hop * hop].reshape(-1, hop).mean(1) if len(mono) >= hop else mono
    thr = (frames.max() if len(frames) else 0) * 0.1
    lead = int(np.argmax(frames > thr)) * hop if len(frames) and frames.max() > 0 else 0
    lead = min(lead, int(3 * sr))                    # 3 s se zyada intro kabhi skip nahi
    n = int(round(need * sr))
    y = x[lead: lead + n]
    if len(y) < n:
        y = x[:n]
    fo = min(int(0.4 * sr), len(y) // 4)
    if fo > 0:
        y = y.copy()
        y[-fo:] *= np.linspace(1, 0, fo)[:, None]
    sf.write(str(out), y, sr)
    return out


def prompt_preview(profile: MusicProfile, s: Settings) -> str:
    """Jo text provider ko jayega (Editor mein dikhane ke liye)."""
    from .providers.base import style_prompt, wants_vocals
    vocals = wants_vocals(profile, getattr(s, "lyrics_mode", "auto"))
    if vocals and s.provider.startswith("fal_") and getattr(s, "vocal_provider", "fal_minimax2") != "fal_ace":
        from .providers.fal_song import song_lyrics, song_prompt
        return song_prompt(profile, s.default_style) + "\n\n" + song_lyrics(profile.lyrics, 30.0, rap=profile.is_rap)
    if s.provider == "fal_ace" or (vocals and s.provider.startswith("fal_")):
        from .providers.fal_ace import ace_tags
        return ace_tags(profile, s.default_style, vocals=vocals)
    if s.provider in ("fal_sa3", "fal_sa3m"):
        from .providers.fal_stable import sa_prompt
        return sa_prompt(profile, s.default_style)
    return style_prompt(profile, s.default_style, vocals=vocals)


def provider_label(s: Settings) -> str:
    return {"fal_ace": "Fal.ai · ACE-Step", "fal_sa3": "Fal.ai · Stable Audio 3 Small",
            "fal_sa3m": "Fal.ai · Stable Audio 3 Medium", "kie_suno": f"Kie.ai · Suno {s.suno_model}",
            "offline_test": "Offline test"}.get(s.provider, s.provider)


VOCAL_MODELS = {  # id: (label, $ per gaana; ACE-Step per second)
    "fal_minimax2": ("MiniMax Music 2", 0.03),
    "fal_lyria3": ("Lyria 3", 0.04),
    "fal_ace": ("ACE-Step", 0.0),
}


def vocal_label(s: Settings) -> str:
    return "Fal.ai " + VOCAL_MODELS.get(getattr(s, "vocal_provider", "fal_minimax2"), ("MiniMax Music 2", 0))[0]


def track_price_usd(s: Settings, vocals: bool, seconds: float) -> float:
    """Ek track ka andaza (Regenerate dialog / cost): lyrics wala = vocal model, warna main provider."""
    vp = getattr(s, "vocal_provider", "fal_minimax2")
    if vocals and s.provider.startswith("fal_") and vp in ("fal_minimax2", "fal_lyria3"):
        return VOCAL_MODELS[vp][1]
    if vocals and s.provider.startswith("fal_"):
        return max(48.0, seconds * 1.2 + 1) * 0.0002
    return {"fal_sa3": 0.0217, "fal_sa3m": 0.0376}.get(s.provider, seconds * 0.0002)


class QueuePaused(Exception):
    """Raised when the user must act (Gemini login, Kie.ai key/credits)."""


DEFAULT_MUTES = {"original": False, "voice": False, "old_music": True, "new_music": False}


@dataclass
class Job:
    video: str
    status: str = "Waiting"
    progress: float = 0.0
    error: str = ""
    duration: float = 0.0
    info: dict = field(default_factory=dict)
    segments: list[Segment] = field(default_factory=list)
    profile: MusicProfile = field(default_factory=MusicProfile)
    variants: list[Variant] = field(default_factory=list)
    chosen: int = 0
    output: str = ""
    gemini_status: str = ""
    review: bool = False
    mutes: dict = field(default_factory=lambda: dict(DEFAULT_MUTES))

    @property
    def name(self) -> str:
        return Path(self.video).name

    def work(self, s: Settings) -> Path:
        p = Path(self.video)
        st = p.stat()
        h = hashlib.sha1(f"{p.resolve()}|{st.st_size}|{int(st.st_mtime)}".encode()).hexdigest()[:12]
        d = Path(s.work_dir) / f"{p.stem[:40]}_{h}"
        d.mkdir(parents=True, exist_ok=True)
        return d

    # ------- persistence of user-visible state -------
    def save_state(self, s: Settings) -> None:
        d = self.work(s)
        (d / "segments.json").write_text(json.dumps([x.to_dict() for x in self.segments], indent=2))
        (d / "profile.json").write_text(json.dumps(self.profile.to_dict(), indent=2))
        (d / "variants.json").write_text(json.dumps({"chosen": self.chosen, "items": [v.__dict__ for v in self.variants]}, indent=2))
        (d / "mutes.json").write_text(json.dumps(self.mutes))

    def load_state(self, s: Settings) -> bool:
        d = self.work(s)
        try:
            self.segments = [Segment.from_dict(x) for x in json.loads((d / "segments.json").read_text())]
            self.profile = MusicProfile.from_dict(json.loads((d / "profile.json").read_text()))
            v = json.loads((d / "variants.json").read_text()) if (d / "variants.json").exists() else {}
            self.variants = [Variant(**{k: x[k] for k in x if k in Variant.__dataclass_fields__})
                             for x in v.get("items", []) if Path(x["path"]).exists()]
            self.chosen = min(v.get("chosen", 0), max(0, len(self.variants) - 1))
            if (d / "mutes.json").exists():
                self.mutes = {**DEFAULT_MUTES, **json.loads((d / "mutes.json").read_text())}
            return True
        except Exception:
            return False


class Pipeline:
    def __init__(self, settings: Settings, log: Log | None = None):
        self.s = settings
        self.log = log or print
        self.skip_gemini_for_session = False

    # --------------------------------------------------------------
    def provider(self, vocals: bool = False):
        if self.s.provider == "offline_test":
            from .providers.offline_test import OfflineTestProvider
            return OfflineTestProvider()
        vp = getattr(self.s, "vocal_provider", "fal_minimax2") or "fal_minimax2"
        if vocals and self.s.provider.startswith("fal_") and vp != "fal_ace":
            # lyrics wala gaana: Stable Audio vocals nahi ga sakta -> MiniMax Music 2 (ya Lyria 3)
            from .providers.fal_song import PROVIDER_IDS, FalSongProvider
            return FalSongProvider(get_secret("fal_key"), model=PROVIDER_IDS.get(vp, "minimax2"),
                                   variants=max(1, self.s.variants_to_keep))
        if vocals and self.s.provider.startswith("fal_") and vp == "fal_ace":
            from .providers.fal_ace import FalAceProvider
            return FalAceProvider(get_secret("fal_key"), variants=max(1, self.s.variants_to_keep),
                                  steps=int(getattr(self.s, "fal_steps", 60) or 60),
                                  lyric_guidance=float(getattr(self.s, "fal_lyric_guidance", 7.0) or 7.0),
                                  length_margin=float(getattr(self.s, "fal_length_margin", 0.2)),
                                  min_seconds=float(getattr(self.s, "fal_min_seconds", 48.0) or 0.0))
        if self.s.provider in ("fal_sa3", "fal_sa3m"):
            from .providers.fal_stable import FalStableAudioProvider
            return FalStableAudioProvider(get_secret("fal_key"), model="medium" if self.s.provider == "fal_sa3m" else "small",
                                          variants=max(1, self.s.variants_to_keep),
                                          length_margin=float(getattr(self.s, "fal_length_margin", 0.2)),
                                          min_seconds=float(getattr(self.s, "fal_min_seconds", 48.0) or 0.0))
        if self.s.provider == "fal_ace":
            from .providers.fal_ace import FalAceProvider
            return FalAceProvider(get_secret("fal_key"), variants=max(1, self.s.variants_to_keep),
                                  steps=int(getattr(self.s, "fal_steps", 60) or 60),
                                  lyric_guidance=float(getattr(self.s, "fal_lyric_guidance", 7.0) or 7.0),
                                  length_margin=float(getattr(self.s, "fal_length_margin", 0.2)),
                                  min_seconds=float(getattr(self.s, "fal_min_seconds", 48.0) or 0.0))
        from .providers.kie_suno import KieSunoProvider
        return KieSunoProvider(get_secret("kie_api_key"), model=self.s.suno_model,
                                   style_weight=self.s.suno_style_weight, weirdness=self.s.suno_weirdness,
                                   variety=self.s.suno_variety)

    def _stage(self, job: Job, name: str, frac: float, cb: Progress | None, msg: str = ""):
        job.status = name
        job.progress = frac
        if cb:
            cb(frac, msg or name)

    # --------------------------------------------------------------
    def analyze(self, job: Job, cb: Progress | None = None) -> Job:
        s = self.s
        wd = job.work(s)
        info = ff.probe(job.video)
        job.duration, job.info = info.duration, info.__dict__
        if not info.has_audio:
            raise RuntimeError("Is video mein audio track nahi hai")

        self._stage(job, "Extracting", 0.03, cb)
        wav = wd / "original.wav"
        if not wav.exists():
            ff.extract_audio(job.video, wav)
        thumb = wd / "thumb.jpg"
        if not thumb.exists():
            try:
                ff.thumbnail(job.video, thumb, at=min(2.0, info.duration / 3))
            except Exception:
                pass

        self._stage(job, "Separating", 0.08, cb)
        stems = separator.separate(
            wav, wd / "stems", backend=s.separator, device=s.device, demucs_model=s.demucs_model,
            roformer_model=s.roformer_model,
            progress=lambda f, m: cb and cb(0.08 + 0.35 * f, m))

        self._stage(job, "Detecting", 0.45, cb)
        seg_file = wd / "segments.json"
        user_file = wd / "segments_user.json"
        local = detector.detect(stems, info.duration, s.music_threshold_db, s.min_music_seconds, s.merge_gap_seconds)
        tinfo, kinfo = analysis.analyze_full(stems["accomp"], local)
        bpm, key = round(float(tinfo.bpm)), kinfo.key
        profile = MusicProfile(bpm=bpm, key=key, local_bpm=float(tinfo.bpm), local_key=key,
                               local_bpm_conf=float(tinfo.conf), local_key_conf=float(kinfo.corr))
        (wd / "local.json").write_text(json.dumps({
            "segments": [x.to_dict() for x in local], "bpm": float(tinfo.bpm), "bpm_conf": tinfo.conf,
            "bpm_alt": float(tinfo.alt), "bpm_alt_ratio": tinfo.alt_ratio, "key": key, "key_corr": kinfo.corr,
            "key_margin": kinfo.margin, "key_top": kinfo.top}, indent=2))
        self.log(f"{job.name}: local {tinfo.bpm:g} BPM (conf {tinfo.conf:.2f}, 3/2 alt {tinfo.alt:g} @ {tinfo.alt_ratio:.2f}), "
                 f"{key or '?'} (corr {kinfo.corr:.2f}, margin {kinfo.margin:.2f})")

        gem = self._gemini(job, wd, cb)
        segs, profile = merge(local, gem, profile, s.trust_gemini_ranges, tempo=tinfo, key=kinfo)
        if gem:
            self.log(f"{job.name}: {gem.get('analyzer', 'gemini')} {gem.get('bpm_estimate') or '?'} BPM ({gem.get('bpm_confidence') or '?'}), "
                     f"{gem.get('key_estimate') or '?'} ({gem.get('key_confidence') or '?'}), "
                     f"{gem.get('time_signature') or '?'} → final {profile.bpm:g} BPM [{profile.bpm_reason}], "
                     f"{profile.key} [{profile.key_reason}]")
        if user_file.exists():                                   # user's manual edits win
            segs = [Segment.from_dict(x) for x in json.loads(user_file.read_text())]
        job.segments, job.profile = segs, profile
        job.review = any(x.review for x in segs)
        seg_file.write_text(json.dumps([x.to_dict() for x in segs], indent=2))
        job.save_state(s)
        return job

    def _gemini(self, job: Job, wd: Path, cb: Progress | None) -> dict | None:
        """Music analysis (style, BPM, key, speech/music ranges). Order: external .analysis.json > Gemini web
        (free plan, best unlocked model e.g. Auto) > local librosa BPM/key only. (ChatGPT analyzer hata diya, Dec 2026.)"""
        s = self.s
        ext = self._external(job, wd)
        if ext is not None:
            return ext
        cache = wd / "gemini.json"
        if cache.exists():
            job.gemini_status = "cached"
            return json.loads(cache.read_text())
        if not s.use_gemini or self.skip_gemini_for_session:
            job.gemini_status = "skipped"
            return None
        self._stage(job, "Gemini scan", 0.5, cb, "Gemini web par video bhej rahe hain")
        upload = Path(job.video)
        if s.gemini_compress:
            proxy = wd / "gemini_proxy.mp4"
            try:
                if not proxy.exists():
                    self._stage(job, "Gemini scan", 0.5, cb, "Gemini ke liye video chhoti kar rahe hain")
                    ff.gemini_proxy(job.video, proxy, s.gemini_proxy_height)
                a, b = Path(job.video).stat().st_size, proxy.stat().st_size
                self.log(f"Gemini proxy: {a / 1e6:.1f} MB -> {b / 1e6:.1f} MB")
                upload = proxy
            except Exception as e:  # compression fail ho to original bhej do
                self.log(f"Proxy nahi bani ({e}); original upload hogi")
        gw = GeminiWeb(s.gemini_browser_channel, s.gemini_headless, s.gemini_timeout_s, log=self.log,
                       thinking=s.gemini_thinking)
        attempts = 0
        while True:
            attempts += 1
            try:
                res = gw.analyze(upload, job.duration)
                cache.write_text(json.dumps(res, indent=2))
                job.gemini_status = "ok (guest, login karo)" if getattr(gw, "guest", False) else "ok"
                time.sleep(polite_delay(s.gemini_delay_min_s, s.gemini_delay_max_s))
                return res
            except GeminiError as e:
                self.log(f"Gemini [{e.category}]: {e}" + (f"  (screenshot: {e.screenshot})" if e.screenshot else ""))
                self._log_gemini(e, job)
                if e.category == "session":
                    job.gemini_status = "login needed"
                    job.error = friendly(e)
                    raise QueuePaused(job.error)
                if e.category in ("busy", "browser"):         # har video par yahi hoga: queue roko, user theek kare
                    job.gemini_status = "browser busy" if e.category == "busy" else "browser error"
                    job.error = friendly(e)
                    raise QueuePaused(job.error)
                if e.category == "service" and attempts <= 2:
                    wait = random.uniform(30, 60)
                    self.log(f"Gemini service error, {wait:.0f}s baad naye chat mein retry ({attempts}/2)")
                    time.sleep(wait)
                    continue
                if e.category == "quota":
                    self.skip_gemini_for_session = True
                job.gemini_status = f"{e.category} → local only"
                return None
            except Exception as e:  # kuch bhi aur (Playwright/driver): pipeline na gire, local BPM/key par chalo
                import traceback
                self.log(f"Gemini: {type(e).__name__}: {e}\n{traceback.format_exc()}")
                job.gemini_status = "error → local only"
                return None

    def _external(self, job: Job, wd: Path) -> dict | None:
        from . import external_analysis as xa
        f = xa.find(job.video, wd)
        if f is None:
            return None
        try:
            res = xa.load(f, job.duration, Path(job.video).name)
        except GeminiError as e:
            self.log(f"{job.name}: external analysis {f.name} nahi chali ({e}); web analyzer use hoga")
            return None
        job.gemini_status = f"external ({f.name})"
        self.log(f"{job.name}: external analysis {f.name}: {res.get('bpm_estimate') or '?'} BPM, "
                 f"{res.get('key_estimate') or '?'}, {res.get('genre') or '?'}")
        return res

    def _log_gemini(self, e: GeminiError, job: Job):
        from .config import data_dir
        f = data_dir() / "logs" / "gemini_errors.csv"
        f.parent.mkdir(parents=True, exist_ok=True)
        new = not f.exists()
        with open(f, "a", encoding="utf-8") as fh:
            if new:
                fh.write("time,video,category,message,screenshot\n")
            msg = str(e).replace(",", ";").replace("\n", " ")[:300]
            fh.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')},{job.name.replace(',', ' ')},{e.category},{msg},{e.screenshot}\n")

    # --------------------------------------------------------------
    def generate(self, job: Job, cb: Progress | None = None, force: bool = False) -> Job:
        s = self.s
        wd = job.work(s)
        rep = [x for x in job.segments if x.replaced]
        if not rep:
            job.variants = []
            return job
        vdir = wd / "variants"
        existing = sorted(f for f in vdir.glob("variant_*.*") if vdir.exists()
                          and not any(x in f.name for x in (".decoded", ".fit", ".corrected", ".tmp"))) if vdir.exists() else []
        if existing and not force and job.variants:
            return job
        if force and vdir.exists():
            for f in vdir.glob("*"):
                f.unlink()
            existing = []
        from .providers.base import style_source
        if (s.provider in ("kie_suno", "fal_ace", "fal_sa3", "fal_sa3m") and s.use_gemini and s.require_gemini_style
                and style_source(job.profile) == "default"):
            raise RuntimeError("Gemini analysis nahi mili (" + (job.gemini_status or "?") + "), isliye paise bachane ke "
                               "liye music nahi banaya. Logs dekho aur Retry dabao, ya Editor ke Style box mein style likho.")
        self._stage(job, "Generating", 0.55, cb)
        need = max(x.length for x in rep)          # crossfade segment ke andar hai, extra nahi chahiye
        from .providers.base import wants_vocals
        vocals = wants_vocals(job.profile, getattr(s, "lyrics_mode", "auto"))
        if vocals and any(x.kind == Kind.MUSIC_VOICE for x in rep) and getattr(job.profile, "track_mode", "auto") != "lyrics":
            # creator bol raha hai: AI singer + narration + bachi hui original singing = teen awaazein. Instrumental.
            vocals = False
            self.log(f"{job.name}: narration wala hissa hai, isliye instrumental (lyrics track_mode se force karo)")
        req = MusicRequest(job.profile, need, title=Path(job.video).stem[:60], default_style=s.default_style,
                           vocals=vocals)
        self.log(f"{job.name}: " + (f"lyrics wala gaana ban raha hai ({vocal_label(s)})" if vocals
                                    else "instrumental track ban raha hai"))
        if not existing:
            try:
                files = self.provider(vocals=vocals).generate(req, vdir, progress=lambda f, m: cb and cb(0.55 + 0.25 * f, m))
            except ProviderError as e:
                if not e.retryable:
                    raise QueuePaused(str(e))
                raise
        else:
            files = existing
        ref = self._music_reference(job, wd, rep) if getattr(s, "select_best_section", True) else None
        variants = []
        for f in files:
            if f.suffix.lower() == ".json":
                continue
            wav = f.with_suffix(".decoded.wav") if f.suffix.lower() != ".wav" else f
            if wav != f and not wav.exists():
                ff.decode_to_wav(f, wav)
            full = wav
            corr = None
            if getattr(s, "correct_generated", True):
                try:
                    from .correct import correct_track
                    from .correct import MAX_STRETCH_VOCAL
                    mx = float(getattr(s, "correct_max_stretch", 0.05) or 0.0)
                    corr = correct_track(wav, job.profile.bpm, job.profile.key, log=lambda m: self.log(f"{job.name}: {m}"),
                                         max_st=int(getattr(s, "correct_max_semitones", 0) or 0),
                                         max_stretch=min(mx, MAX_STRETCH_VOCAL) if vocals else mx)
                    if corr.out:
                        from .correct import ensure_length
                        full = ensure_length(Path(corr.out), need, log=lambda m: self.log(f"{job.name}: {m}"))
                except Exception as e:  # correction kabhi pipeline na roke
                    self.log(f"{job.name}: correction skip ({type(e).__name__}: {e})")
            vdb = None
            if vocals and getattr(s, "log_vocal_level", True):
                try:
                    from .correct import vocal_level_db
                    vdb = vocal_level_db(full, s.device)
                    self.log(f"{job.name}: vocals vs music {vdb:+.1f} dB" if vdb is not None else
                             f"{job.name}: vocals vs music: vocals nahi mile")
                except Exception as e:
                    self.log(f"{job.name}: vocal level naap nahi saka ({type(e).__name__}: {e})")
            if s.trim_variants:
                wav = trim_to_need(full, need, ref=ref, ref_sr=ff.SR, log=lambda m: self.log(f"{job.name}: {m}"))
            else:
                wav = full
            bpm, key, dur = analysis.analyze_file(str(wav))
            if corr is not None:                              # poori track ka naap trim se zyada bharosemand
                bpm, key = corr.after_bpm or bpm, corr.after_key or key
            sc = analysis.match_score(job.profile.bpm, job.profile.key, bpm, key)
            if dur + 0.5 < need:
                sc -= 5
            variants.append(Variant(str(wav), f.stem, dur, bpm, key, sc, source=str(full),
                                    raw_bpm=corr.raw_bpm if corr else bpm, raw_key=corr.raw_key if corr else key,
                                    correction=corr.summary() if corr else "", vocal_db=vdb))
        variants.sort(key=lambda v: -v.match)
        job.variants = variants[: max(1, s.variants_to_keep)]
        job.chosen = 0
        job.save_state(s)
        return job

    def _music_reference(self, job: Job, wd: Path, rep: list[Segment]) -> np.ndarray | None:
        """Sab se lambe replaced hisse ka original music (n, ch): MUSIC_ONLY = poora original (gaane ke vocals
        bhi music the), MUSIC_VOICE = sirf accomp stem (vocals stem creator ki awaaz hai)."""
        try:
            seg = max(rep, key=lambda x: x.length)
            a, b = int(seg.start * ff.SR), int(seg.end * ff.SR)
            if seg.kind == Kind.MUSIC_VOICE:
                acc = separator.load_stems(wd / "stems")["accomp"]
                return np.asarray(acc[:, a:b]).T
            x, sr = sf.read(str(wd / "original.wav"), dtype="float32", always_2d=True)
            return x[int(seg.start * sr):int(seg.end * sr)] if sr == ff.SR else None
        except Exception as e:
            self.log(f"{job.name}: reference nahi mila ({type(e).__name__}); simple trim")
            return None

    def fit_variants(self, job: Job) -> None:
        """Segment ki length badle (ya purane jobs) to AI track ko dobara exact length par kaato. Credits nahi lagte."""
        rep = [x for x in job.segments if x.replaced]
        if not rep or not job.variants or not self.s.trim_variants:
            return
        need = max(x.length for x in rep)
        changed = False
        for v in job.variants:
            src = v.source or v.path
            if not Path(src).exists():
                continue
            if not v.source:
                v.source = src
            target = trim_to_need(Path(src), need)
            if str(target) != v.path:
                v.path = str(target)
                v.duration = round(need, 2)
                changed = True
        if changed:
            job.save_state(self.s)
            self.log(f"{job.name}: AI track {need:.1f}s par fit ki")

    # --------------------------------------------------------------
    def render(self, job: Job, cb: Progress | None = None) -> Job:
        s = self.s
        wd = job.work(s)
        self._stage(job, "Mixing", 0.82, cb)
        orig = sf.read(str(wd / "original.wav"), dtype="float32", always_2d=True)[0].T
        stems = separator.load_stems(wd / "stems")
        m = {**DEFAULT_MUTES, **(job.mutes or {})}
        self.fit_variants(job)
        if not any(m.values()) and (not any(x.replaced for x in job.segments) or not job.variants):
            out_audio = orig
        else:
            if job.variants:
                v = job.variants[min(job.chosen, len(job.variants) - 1)]
                track = sf.read(v.path, dtype="float32", always_2d=True)[0].T
            else:
                track = np.zeros((2, ff.SR * 2), dtype=np.float32)
            if track.shape[0] == 1:
                track = np.repeat(track, 2, axis=0)
            params = MixParams(s.music_gain_db, s.duck_db, s.crossfade_s, s.loudness_lufs,
                               s.keep_sfx_in_replaced, s.sfx_gain_db,
                               mute_original=m["original"], mute_voice=m["voice"],
                               mute_old_music=m["old_music"], mute_new_music=m["new_music"],
                               match_original_loudness=bool(getattr(s, "match_original_loudness", True)),
                               voice_mid_only=bool(getattr(s, "voice_mid_only", True)),
                               match_width=bool(getattr(s, "match_stereo_width", True)))
            out_audio = mix(orig, stems, job.segments, track, params, job.profile.sfx)
            self.log(f"{job.name}: mutes {', '.join(k for k, v in m.items() if v) or 'none'}")
        mix_wav = wd / "mix.wav"
        sf.write(str(mix_wav), out_audio.T, ff.SR, subtype="FLOAT")

        self._stage(job, "Exporting", 0.92, cb)
        out_dir = Path(s.output_dir)
        out = out_dir / f"{Path(job.video).stem}{s.suffix}.mp4"
        ff.mux(job.video, mix_wav, out, s.audio_bitrate)
        job.output = str(out)
        self._stage(job, "Done", 1.0, cb, "Export complete")
        job.save_state(s)
        return job

    def run(self, job: Job, cb: Progress | None = None) -> Job:
        try:
            if not job.segments:
                self.analyze(job, cb)
            self.generate(job, cb)
            self.render(job, cb)
            job.error = ""
        except QueuePaused as e:
            job.status = "Paused"
            job.error = friendly(e)
            raise
        except Exception as e:
            import traceback
            job.status = "Error"
            job.error = friendly(e)                       # Queue tooltip / dialog: chhoti saaf line
            self.log(f"{job.name}: ERROR {type(e).__name__}: {e}\n{traceback.format_exc()}")   # poori detail Logs mein
        return job
