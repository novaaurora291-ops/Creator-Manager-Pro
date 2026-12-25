"""External music analysis JSON (e.g. pasted from ChatGPT / a producer) instead of / on top of Gemini.

Where the pipeline looks (first hit wins):
  1. <video folder>/<video stem>.analysis.json      (sidecar next to the video)
  2. <work folder>/external_analysis.json

Two shapes are accepted:
  a) The Gemini/ChatGPT schema (config/prompts/gemini_analysis.txt): music_segments, speech_segments, bpm_estimate ...
  b) A simple per-reel schema (what ChatGPT gives when asked for "machine-readable JSON"):
     {music_start, music_end, genre, subgenre, bpm, bpm_confidence, key, key_confidence, time_signature,
      instruments, drum_pattern, has_vocals, vocal_type, vocal_gender, language, mood, energy, structure,
      ace_tags, ace_lyrics}  - optionally a list of these with "reel" = file name.
     Shape (b) usually has no speech ranges, so then it never changes WHERE/HOW segments are replaced
     ("keep_kinds"): local detection (or your manual edit) decides that; the JSON only gives tempo, key and style.
     Add "speech_segments": [{"start","end"}] (narration/talking) to let it decide music_voice vs music_only.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from .gemini_web import GeminiError, validate


def find(video: str | Path, work_dir: Path) -> Path | None:
    v = Path(video)
    for p in (v.with_name(v.stem + ".analysis.json"), Path(work_dir) / "external_analysis.json"):
        if p.exists():
            return p
    return None


def _energy(v) -> str:
    if isinstance(v, (int, float)):
        return "low" if v <= 3 else ("medium" if v <= 6 else "high")
    s = str(v or "").lower()
    for w in ("low", "medium", "high"):
        if w in s:
            return w
    m = re.search(r"\d+", s)
    return _energy(int(m.group())) if m else ""


def _gender(v) -> str:
    s = str(v or "").strip().lower()
    if s.startswith(("f", "woman", "girl")):
        return "f"
    if s.startswith(("m", "man", "boy")):
        return "m"
    return ""


def _pick(data, video_name: str):
    if isinstance(data, list):
        for d in data:
            if isinstance(d, dict) and str(d.get("reel", "")).lower() in (video_name.lower(), Path(video_name).stem.lower()):
                return d
        if len(data) == 1 and isinstance(data[0], dict):
            return data[0]
        raise GeminiError("validation", f"external JSON mein '{video_name}' nahi mila")
    if isinstance(data, dict) and isinstance(data.get("reels"), list):
        return _pick(data["reels"], video_name)
    return data


def convert(data, duration: float, video_name: str = "") -> dict:
    d = _pick(data, video_name)
    if not isinstance(d, dict):
        raise GeminiError("validation", "external JSON object nahi hai")
    if "music_segments" in d:                                   # shape (a)
        res = validate(d, duration)
        res["keep_kinds"] = "speech_segments" not in d
        return res
    start = float(d.get("music_start") or 0.0)
    end = float(d.get("music_end") or duration)
    lyrics = str(d.get("ace_lyrics") or d.get("lyrics") or "").strip()
    has_vocals = bool(d.get("has_vocals", bool(lyrics)))
    if re.fullmatch(r"\[?\s*(inst|instrumental)\s*\]?", lyrics.lower()):
        lyrics, has_vocals = "", False
    vtype = str(d.get("vocal_type") or "")
    instruments = d.get("instruments") or []
    if isinstance(instruments, str):
        instruments = [x.strip() for x in instruments.split(",") if x.strip()]
    tags = str(d.get("ace_tags") or "")
    # BPM/key/meter/vocal tags tool khud lagata hai (aage, sahi format mein): yahan se hata do
    parts = [t.strip() for t in tags.split(",")]
    tags = ", ".join(t for t in parts
                     if t and not re.search(r"\bbpm\b|^\d+/\d+$|\b(major|minor|mixolydian|dorian)\b", t, re.I))
    gem = {
        "music_segments": [{"start": start, "end": end, "has_singing": has_vocals}],
        "speech_segments": d.get("speech_segments") or [],
        "sfx": [],
        "genre": d.get("genre", ""),
        "subgenre": d.get("subgenre", ""),
        "mood": d.get("mood", ""),
        "energy": _energy(d.get("energy")),
        "instruments": instruments,
        "bpm_estimate": d.get("bpm", 0),
        "bpm_confidence": d.get("bpm_confidence", ""),
        "key_estimate": d.get("key", ""),
        "key_confidence": d.get("key_confidence", ""),
        "time_signature": d.get("time_signature", ""),
        "song_structure": d.get("structure") or [],
        "tempo_feel": d.get("drum_pattern", "")[:80] if isinstance(d.get("drum_pattern"), str) else "",
        "is_rap_song": "rap" in vtype.lower(),
        "ace_tags": tags,
        "has_lyrics": has_vocals and bool(lyrics),
        "lyrics": lyrics,
        "vocal_gender": _gender(d.get("vocal_gender")),
        "vocal_style": vtype,
        "language": d.get("language", ""),
        "title": d.get("title", ""),
    }
    res = validate(gem, duration)
    res["keep_kinds"] = "speech_segments" not in d       # speech ranges diye hon to woh segment kind tay karein
    return res


def load(path: Path, duration: float, video_name: str = "") -> dict:
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    except json.JSONDecodeError as e:
        raise GeminiError("parse", f"{Path(path).name}: JSON tuta hua hai ({e})")
    res = convert(data, duration, video_name)
    res["analyzer"] = "external"
    return res
