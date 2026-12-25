"""Common interface so Kie.ai can be swapped for ElevenLabs / Lyria later without touching the pipeline."""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from ..models import MusicProfile

Progress = Callable[[float, str], None]


class ProviderError(Exception):
    def __init__(self, message: str, retryable: bool = True):
        super().__init__(message)
        self.retryable = retryable


@dataclass
class MusicRequest:
    profile: MusicProfile
    duration: float
    title: str = "Background"
    default_style: str = ""
    vocals: bool = False          # True = lyrics wala gaana (instrumental=false + lyrics)


def _bpm_key(p: MusicProfile, base: str) -> list[str]:
    extra = []
    low = base.lower()
    if p.bpm and "bpm" not in low:
        extra.append(f"{int(round(p.bpm))} BPM")
    if p.key and p.key.lower() not in low:
        extra.append(f"in {p.key}")
    return extra


_VOCAL_WORDS = ("vocal", "singing", "sing", "rap vocals", "lyrics", "voice", "choir", "spoken word", "acapella")


def wants_vocals(p: MusicProfile, lyrics_mode: str = "auto") -> bool:
    """Lyrics wala track banana hai? Per-video track_mode > setting. Lyrics na hon to hamesha instrumental."""
    if not (getattr(p, "lyrics", "") or "").strip():
        return False
    mode = getattr(p, "track_mode", "auto") or "auto"
    if mode == "lyrics":
        return True
    if mode == "instrumental":
        return False
    return lyrics_mode != "off" and bool(getattr(p, "has_lyrics", False))


def track_label(p: MusicProfile, lyrics_mode: str = "auto") -> str:
    if wants_vocals(p, lyrics_mode):
        g = {"m": "male", "f": "female"}.get(getattr(p, "vocal_gender", ""), "")
        return f"Lyrics wala track ({g + ' vocals, ' if g else ''}{len(p.lyrics.split())} words)"
    if getattr(p, "track_mode", "auto") == "lyrics":
        return "Instrumental (Gemini ne lyrics nahi likhe, Re-analyze karo)"
    return "Instrumental"


def style_source(p: MusicProfile) -> str:
    if getattr(p, "style_override", ""):
        return "user"
    if getattr(p, "suno_style", ""):
        return "gemini"
    if p.genre:
        return "gemini-basic"
    return "default"


def _strip_instrumental(text: str) -> str:
    tags = [t.strip() for t in text.split(",")]
    bad = ("instrumental", "no vocals", "no lyrics", "without vocals", "vocal-free", "no singing")
    return ", ".join(t for t in tags if t and not any(b in t.lower() for b in bad))


def vocal_style_prompt(p: MusicProfile, default_style: str = "") -> str:
    """Lyrics wale track ka style: user override > Gemini suno_vocal_style > suno_style (instrumental hata kar)."""
    base = (getattr(p, "style_override", "") or getattr(p, "suno_vocal_style", "") or p.suno_style
            or ", ".join(x for x in [p.genre, ", ".join(p.instruments[:6]), p.mood and f"{p.mood} mood"] if x)
            or default_style)
    base = _strip_instrumental(base.strip().rstrip(","))
    parts = [base]
    low = base.lower()
    if "vocal" not in low and "rap" not in low and "sing" not in low:
        g = {"m": "male", "f": "female"}.get(getattr(p, "vocal_gender", ""), "")
        parts.append(f"{g + ' ' if g else ''}{'rap' if p.is_rap else 'lead'} vocals, clear diction")
    parts += _bpm_key(p, base)
    return ", ".join(x for x in parts if x)[:990]


def style_prompt(p: MusicProfile, default_style: str = "", vocals: bool = False) -> str:
    """Suno style text. Priority: user override > Gemini suno_style > Gemini genre fields > default style."""
    if vocals:
        return vocal_style_prompt(p, default_style)
    src = style_source(p)
    if src in ("user", "gemini"):
        base = (p.style_override if src == "user" else p.suno_style).strip().rstrip(",")
        parts = [base] + _bpm_key(p, base)
        if "instrumental" not in base.lower():
            parts.insert(0, "instrumental")
        return ", ".join(parts)[:990]
    parts = ["instrumental"]
    if p.genre:
        parts.append(p.genre)
        if p.instruments:
            parts.append(", ".join(p.instruments[:6]))
    elif default_style:
        parts.append(default_style)
    if p.mood:
        parts.append(f"{p.mood} mood")
    if p.energy:
        parts.append(f"{p.energy} energy")
    parts += _bpm_key(p, " ".join(parts))
    parts.append("no vocals, no lyrics")
    return ", ".join(parts)[:990]


BASE_NEGATIVE = ["vocals", "singing", "rap vocals", "lyrics", "voice", "choir", "spoken word"]
NEGATIVE_TAGS = ", ".join(BASE_NEGATIVE + ["lo-fi", "ambient", "corporate"])


def negative_tags(p: MusicProfile, vocals: bool = False) -> str:
    """Instrumental: Gemini ke negative tags + vocals wale tags. Lyrics wala: vocals wale tags hata do."""
    extra = getattr(p, "suno_negative", "")
    if vocals:
        tags = [t.strip() for t in (extra or "lo-fi, ambient, corporate").split(",") if t.strip()]
        tags = [t for t in tags if not any(w in t.lower() for w in _VOCAL_WORDS)]
        return (", ".join(tags + ["explicit lyrics"]))[:990]
    if not extra:
        return NEGATIVE_TAGS
    tags = [t.strip() for t in extra.split(",") if t.strip()]
    low = {t.lower() for t in tags}
    tags += [t for t in BASE_NEGATIVE if t not in low]
    return ", ".join(tags)[:990]


class MusicProvider(ABC):
    name = "base"

    @abstractmethod
    def generate(self, req: MusicRequest, out_dir: Path, progress: Progress | None = None) -> list[Path]:
        """Return paths of downloaded audio files (usually 2 variants)."""

    def credits(self) -> float | None:
        return None
