
"""Shared data types."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import Enum


class Kind(str, Enum):
    MUSIC_ONLY = "music_only"      # mute original, new music only
    MUSIC_VOICE = "music_voice"    # keep separated voice (+SFX), new music under it
    KEEP = "keep"                  # untouched original audio


@dataclass
class Segment:
    start: float
    end: float
    kind: Kind = Kind.KEEP
    review: bool = False           # local and Gemini disagreed
    note: str = ""

    @property
    def length(self) -> float:
        return max(0.0, self.end - self.start)

    @property
    def replaced(self) -> bool:
        return self.kind != Kind.KEEP

    def to_dict(self) -> dict:
        d = asdict(self)
        d["kind"] = self.kind.value
        return d

    @classmethod
    def from_dict(cls, d: dict) -> "Segment":
        return cls(float(d["start"]), float(d["end"]), Kind(d.get("kind", "keep")),
                   bool(d.get("review", False)), d.get("note", ""))


@dataclass
class MusicProfile:
    bpm: float = 0.0
    key: str = ""
    genre: str = ""
    mood: str = ""
    energy: str = ""
    instruments: list[str] = field(default_factory=list)
    sfx: list[dict] = field(default_factory=list)        # [{"start","end","type"}]
    source: str = "local"                                 # local | local+gemini
    style_override: str = ""                              # user ka apna style prompt (Editor se)
    suno_style: str = ""                                  # Gemini ka likha hua Suno style prompt
    suno_negative: str = ""                               # Gemini ke negative tags
    is_rap: bool = False
    title: str = ""
    has_lyrics: bool = False                              # Gemini: original gaane mein lyrics/rap hai
    lyrics: str = ""                                      # Gemini ke likhe naye original lyrics
    vocal_gender: str = ""                                # m | f
    suno_vocal_style: str = ""                            # vocals wale version ka style prompt
    track_mode: str = "auto"                              # per video: auto | lyrics | instrumental
    subgenre: str = ""                                    # Gemini: exact sub-genre (drill, phonk, boom bap...)
    tempo_feel: str = ""                                  # Gemini: half-time, four-on-the-floor, swing...
    vocal_style: str = ""                                 # Gemini: "male rap, confident flow, autotune"
    language: str = ""                                    # original gaane ki zubaan (lyrics isi mein)
    ace_tags: str = ""                                    # Gemini ke ACE-Step tags (chhote comma-separated)
    time_signature: str = ""                              # Gemini: "4/4", "6/8", "3/4"
    structure: list[dict] = field(default_factory=list)   # Gemini: [{"start","end","section"}]
    gemini_bpm: float = 0.0                               # Gemini ka khaam jawab (reconcile se pehle)
    gemini_key: str = ""
    local_bpm: float = 0.0                                # audio analysis (accomp stem)
    local_key: str = ""
    local_bpm_conf: float = 0.0                           # 0..1
    local_key_conf: float = 0.0                           # KK correlation
    bpm_reason: str = ""                                  # final BPM kyun chuna (log/UI)
    key_reason: str = ""

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict) -> "MusicProfile":
        m = cls()
        for k, v in (d or {}).items():
            if hasattr(m, k):
                setattr(m, k, v)
        return m


@dataclass
class Variant:
    path: str
    title: str = ""
    duration: float = 0.0
    bpm: float = 0.0
    key: str = ""
    match: float = 0.0          # 0..100, how close BPM/key are to the original
    segment_index: int = 0
    source: str = ""            # poori AI track (trim se pehle; correction ke baad wali)
    raw_bpm: float = 0.0        # generation ke foran baad (correction se pehle)
    raw_key: str = ""
    correction: str = ""        # kya kiya: "tempo x1.034, pitch -2 st" / "skip: ..."
    vocal_db: float | None = None   # vocals - music (dB), sirf log ke liye
