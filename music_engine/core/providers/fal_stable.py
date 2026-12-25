"""Fal.ai Stable Audio 3 provider (instrumental only). Checked on fal 22 Dec 2026 (api.fal.ai/v1/models/pricing):
  fal-ai/stable-audio-3/small/music/text-to-audio   $0.0217 per audio (flat, up to 120 s)
  fal-ai/stable-audio-3/medium/text-to-audio        $0.0376 per audio (flat, up to 380 s)
Input: {prompt, negative_prompt, duration, seed, output_format}. Output: {audio: {url}}.
Same Fal.ai key + queue API as ACE-Step (FalAceProvider), sirf endpoint, payload aur price alag.

A/B test 22 Dec 2026 (D:\\musicswap_tests\\test_models.py, analysis.tempo_info / key_info):
  reel3 target 78 BPM:  ACE-Step 112 | SA3 small 77.5 / 78.0 (2 seeds) | SA3 medium 104 (alt 78) | CassetteAI 90
  reel1 target 143 BPM: ACE-Step 107 | SA3 small 143.0             | SA3 medium 143 (71.5 half) | CassetteAI 115
  Key: small ne key follow nahi ki (C#/F major vs Eb, A minor vs F minor); medium ne reel1 par F minor theek di.
Tempo prompt mein "Tempo: N BPM" ke roop mein jata hai (Stable Audio isi metadata par trained hai). Vocals nahi ga sakta:
lyrics wala track maanga jaye to bhi instrumental banta hai."""
from __future__ import annotations

import re

from ..models import MusicProfile
from .base import MusicRequest
from .fal_ace import FalAceProvider, MIN_DUR, ace_tags

MODELS = {
    # id: (endpoint, $ per generation, max seconds, label)
    "small": ("fal-ai/stable-audio-3/small/music/text-to-audio", 0.0217, 120.0, "Stable Audio 3 Small"),
    "medium": ("fal-ai/stable-audio-3/medium/text-to-audio", 0.0376, 380.0, "Stable Audio 3 Medium"),
}
NEGATIVE = "vocals, singing, voice, speech, lyrics, choir, low quality, distorted, muffled, noise"
_META = re.compile(r"(\bbpm\b|^instrumental$|\btime$|^[a-g][#b]?\s+(major|minor)$|-?(flat|sharp)\s+\w+$|"
                   r"\b(mixolydian|dorian|lydian|phrygian|aeolian|ionian|locrian)\b|^no vocals$)", re.I)


def _key_text(key: str) -> str:
    """'E-flat Mixolydian' -> 'E-flat major' (Stable Audio ko major/minor samajh aata hai)."""
    k = (key or "").strip()
    k = re.sub(r"\b(mixolydian|lydian|ionian)\b", "major", k, flags=re.I)
    k = re.sub(r"\b(dorian|phrygian|aeolian|locrian)\b", "minor", k, flags=re.I)
    return k


def sa_prompt(p: MusicProfile, default_style: str = "") -> str:
    """Natural-language Stable Audio prompt: style tags, phir Key/Tempo metadata, aur 'no vocals'."""
    tags = [t.strip() for t in ace_tags(p, default_style, vocals=False, clarity=False, max_chars=700).split(",")]
    style = [t for t in tags if t and not _META.search(t)]
    parts = [", ".join(style) + "." if style else ""]
    parts.append("Instrumental, no vocals.")
    if p.key:
        parts.append(f"Key: {_key_text(p.key)}.")
    if p.bpm:
        bpm = int(round(p.bpm))
        parts.append(f"Tempo: {bpm} BPM. Steady {bpm} BPM groove throughout.")
    ts = (getattr(p, "time_signature", "") or "").strip()
    if ts and ts != "4/4":
        parts.append(f"{ts} time.")
    return " ".join(x for x in parts if x)[:1500]


class FalStableAudioProvider(FalAceProvider):
    name = "fal_sa3"

    def __init__(self, api_key: str, model: str = "small", **kw):
        kw.pop("steps", None)
        kw.pop("lyric_guidance", None)
        super().__init__(api_key, **kw)
        self.model = model if model in MODELS else "small"
        self.endpoint, self.price, self.max_dur, self.label = MODELS[self.model]
        self.label = f"Fal.ai {self.label}"

    def build_input(self, req: MusicRequest, seed: int | None = None) -> dict:
        p = req.profile
        dur = req.duration * (1.0 + self.length_margin) + 1.0
        if self.min_seconds:                     # flat price: lamba track muft hai, best hissa chuna jata hai
            dur = max(dur, min(self.min_seconds, req.duration * 2.2 + 2.0))
        dur = round(min(self.max_dur, max(MIN_DUR, dur)), 2)
        neg = NEGATIVE
        extra = (getattr(p, "suno_negative", "") or "").strip()
        if extra:
            neg = f"{extra}, {neg}"[:600]
        inp = {"prompt": sa_prompt(p, req.default_style), "negative_prompt": neg, "duration": dur,
               "output_format": "wav"}
        if seed is not None:
            inp["seed"] = int(seed)
        return inp

    def estimate(self, inputs: list[dict]) -> float:
        return len(inputs) * self.price

    def spent_usd(self) -> float:
        return self.spent_runs * self.price
