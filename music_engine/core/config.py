
"""App settings: JSON file in the user's AppData folder; API keys in Windows Credential Manager (keyring)."""
from __future__ import annotations

import json
import os
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path

APP_NAME = "MusicSwapAI"


def app_root() -> Path:
    """Folder that holds the app code (or the frozen exe)."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).parent
    return Path(__file__).resolve().parents[1]   # CMP v1.65.1: music_engine/ (config/ and ffmpeg/bin/ live here)


def data_dir() -> Path:
    base = os.environ.get("APPDATA") or str(Path.home() / ".config")
    d = Path(base) / APP_NAME
    d.mkdir(parents=True, exist_ok=True)
    return d


def config_dir() -> Path:
    return app_root() / "config"


@dataclass
class Settings:
    # folders
    output_dir: str = str(Path.home() / "Videos" / "MusicSwap Output")
    work_dir: str = str(data_dir() / "work")
    # separation
    separator: str = "demucs"            # demucs | roformer
    demucs_model: str = "htdemucs_ft"
    roformer_model: str = "model_bs_roformer_ep_317_sdr_12.9755.ckpt"
    device: str = "auto"                 # auto | cuda | cpu
    # detection
    music_threshold_db: float = -32.0    # music stem level that counts as "music present"
    min_music_seconds: float = 3.0
    merge_gap_seconds: float = 4.0
    # gemini (web, playwright)
    use_gemini: bool = True
    gemini_browser_channel: str = "chrome"   # chrome | msedge | chromium
    gemini_headless: bool = False
    gemini_timeout_s: int = 240
    gemini_delay_min_s: int = 20
    gemini_delay_max_s: int = 40
    gemini_thinking: str = "high"        # off | low | medium | high  (Gemini web ka Thinking level)
    gemini_compress: bool = True         # upload se pehle chhota proxy (sirf Gemini ke liye)
    gemini_proxy_height: int = 480       # 480p proxy; audio 128k AAC (music analysis ke liye kaafi)
    # music analysis = sirf Gemini web (ChatGPT analyzer Dec 2026 mein hata diya); off = sirf local librosa BPM/key
    gemini_only_migrated: bool = False   # ek dafa: purani 'analyzer' setting (chatgpt/gemini/local) -> use_gemini
    # music generation
    provider: str = "fal_sa3"            # fal_sa3 (Stable Audio 3 Small) | fal_sa3m (Medium) | fal_ace | kie_suno | offline_test
    stable_audio_migrated: bool = False  # ek dafa: fal_ace -> fal_sa3 (Dec 2026 test: ACE-Step BPM follow nahi karta tha)
    fal_migrated: bool = False           # ek dafa: purana kie_suno -> fal_ace (user Kie.ai chhor raha hai)
    fal_steps: int = 60                  # ACE-Step diffusion steps (upstream default 60; fal per-second charge karta hai)
    fal_min_seconds: float = 48.0        # kam se kam itna lamba track (~$0.01), phir best hissa chuna jata hai
    fal_lyric_guidance: float = 7.0      # lyrics wale track mein vocals kitne saaf/aage (1.5 fal default = dabe hue)
    fal_length_margin: float = 0.2       # track 20% lambi mangao taake tempo tez karne par loop na karna pade
    suno_model: str = "V6"
    variants_to_keep: int = 1            # Fal: har video ka 1 track (har extra variant = extra paisa)
    variants_v1_migrated: bool = False   # ek dafa: purani setting 2-4 -> 1 (Fal)
    correct_generated: bool = True       # generated track ka tempo/key naap kar stretch/shift (muft, local)
    correct_max_semitones: int = 0       # 0 = pitch shift band (original music poora hat jata hai)
    correct_max_stretch: float = 0.05    # 5% se zyada tempo farq = native tempo rakho (stretch artifacts)
    select_best_section: bool = True     # lambe AI track mein se original ki energy se milta hissa chuno
    voice_mid_only: bool = True          # narration stem ka sirf center (wide backing vocals hatao)
    match_stereo_width: bool = True      # AI track ki stereo width original jitni (ACE-Step output bohat wide hota hai)
    quality_v2_migrated: bool = False    # ek dafa: Dec 2026 quality defaults (instrumental, 60 steps, ...)
    log_vocal_level: bool = True         # lyrics wale track mein vocals vs music dB log karo (sirf log)
    suno_style_weight: float = 0.8       # Kie docs: style ko kitna strictly follow kare (0-1)
    suno_weirdness: float = 0.25         # kam = safe/genre-accurate, zyada = experimental
    suno_variety: int = 1                # 0 exact .. 4 max, 1 normal
    require_gemini_style: bool = True
    lyrics_mode: str = "auto"            # auto = original gaane mein lyrics hon to lyrics wala gaana | off = hamesha instrumental
    vocal_provider: str = "fal_minimax2" # lyrics wale gaane: fal_minimax2 (MiniMax Music 2, $0.03) | fal_lyria3 ($0.04, ~30 s) | fal_ace
    vocal_songs_migrated: bool = False   # ek dafa: lyrics_mode off -> auto (Dec 2026: MiniMax ke vocals saaf hain)
    trust_gemini_ranges: bool = True     # Gemini jahan music bataye wahan bhi replace karo (local + Gemini union)
    trim_variants: bool = True           # AI track ko exactly zaroorat jitna kaato    # Gemini fail ho to default style par credits mat jalao
    # jab Gemini genre na de (ya off ho) to ye style use hota hai. Barber Shorts = mostly rap/trap beats.
    default_style: str = "hip-hop trap beat, hard 808 bass, punchy kick and snare, rolling hi-hats, dark piano melody, rap instrumental"
    # mix
    music_gain_db: float = -1.0
    duck_db: float = -5.0                # music pehle hi original (ducked) level par match hota hai; double duck mat karo
    crossfade_s: float = 0.25
    loudness_lufs: float = -14.0         # sirf jab match_original_loudness off ho
    match_original_loudness: bool = True # export ki loudness = original video jaisi (LUFS)
    keep_sfx_in_replaced: bool = False
    sfx_gain_db: float = -3.0
    # export
    audio_bitrate: str = "320k"
    suffix: str = "_newmusic"

    @classmethod
    def path(cls) -> Path:
        return data_dir() / "settings.json"

    @classmethod
    def load(cls) -> "Settings":
        s = cls()
        p = cls.path()
        old_analyzer = ""
        if p.exists():
            try:
                raw = json.loads(p.read_text(encoding="utf-8"))
                old_analyzer = str(raw.get("analyzer") or "")
                for k, v in raw.items():
                    if hasattr(s, k):
                        setattr(s, k, v)
            except Exception:
                pass
        if not s.fal_migrated:
            if s.provider == "kie_suno":
                s.provider = "fal_ace"
            s.fal_migrated = True
        if not s.quality_v2_migrated:
            # Dec 2026 review: owner ko teeno reels ka naya music bura laga. Naye defaults (purani saved values par).
            if int(s.fal_steps or 0) == 27:
                s.fal_steps = 60
            if s.lyrics_mode == "auto":
                s.lyrics_mode = "off"
            if int(s.correct_max_semitones or 0) == 3:
                s.correct_max_semitones = 0
            if float(s.duck_db) == -10.0:
                s.duck_db = -5.0
            if float(s.crossfade_s) == 1.0:
                s.crossfade_s = 0.25
            s.quality_v2_migrated = True
            s.variants_v1_migrated = s.variants_v1_migrated   # neeche wala block save karega
            if p.exists():
                try:
                    s.save()
                except Exception:
                    pass
        if not s.stable_audio_migrated:
            if s.provider == "fal_ace":
                s.provider = "fal_sa3"
            s.stable_audio_migrated = True
            if p.exists():
                try:
                    s.save()
                except Exception:
                    pass
        if not s.vocal_songs_migrated:
            # 22 Dec 2026: owner chahti hai lyrics wale original ki jagah lyrics wala gaana (MiniMax Music 2 test pass)
            s.lyrics_mode = "auto"
            if s.vocal_provider not in ("fal_minimax2", "fal_lyria3", "fal_ace"):
                s.vocal_provider = "fal_minimax2"
            s.vocal_songs_migrated = True
            if p.exists():
                try:
                    s.save()
                except Exception:
                    pass
        if not s.gemini_only_migrated:
            # 22 Dec 2026: owner ne ChatGPT analyzer hatwaya; sirf Gemini (free plan, Auto). 'local' wale = Gemini off.
            if old_analyzer == "local":
                s.use_gemini = False
            elif old_analyzer in ("chatgpt", "gemini"):
                s.use_gemini = True
            s.gemini_only_migrated = True
            if p.exists():
                try:
                    s.save()
                except Exception:
                    pass
        if not s.variants_v1_migrated:
            if s.provider.startswith("fal_") and int(s.variants_to_keep or 1) > 1:
                s.variants_to_keep = 1
            s.variants_v1_migrated = True
            if p.exists():
                try:
                    s.save()
                except Exception:
                    pass
        return s

    def save(self) -> None:
        self.path().write_text(json.dumps(asdict(self), indent=2), encoding="utf-8")


# ---------- secrets ----------
_SERVICE = APP_NAME


def get_secret(name: str) -> str:
    env = os.environ.get(name.upper())
    if env:
        return env
    try:
        import keyring
        return keyring.get_password(_SERVICE, name) or ""
    except Exception:
        f = data_dir() / f".{name}"
        return f.read_text(encoding="utf-8").strip() if f.exists() else ""


def set_secret(name: str, value: str) -> None:
    try:
        import keyring
        if value:
            keyring.set_password(_SERVICE, name, value)
        else:
            try:
                keyring.delete_password(_SERVICE, name)
            except Exception:
                pass
    except Exception:
        f = data_dir() / f".{name}"
        if value:
            f.write_text(value, encoding="utf-8")
        elif f.exists():
            f.unlink()
