
"""Combine local detection with Gemini's answer.
Rules: local energy decides WHERE music is. Gemini decides WHAT it is (speech vs singing, SFX, style).
If they disagree about a music region, the segment gets review=True (shown with a flag in the UI)."""
from __future__ import annotations

from .analysis import KeyInfo, TempoInfo, reconcile_bpm, reconcile_key
from .models import Kind, MusicProfile, Segment


def _overlap(a0, a1, b0, b1) -> float:
    return max(0.0, min(a1, b1) - max(a0, b0))


def _union(iv: list[tuple[float, float]], gap: float) -> list[tuple[float, float]]:
    out: list[list[float]] = []
    for a, b in sorted(iv):
        if out and a <= out[-1][1] + gap:
            out[-1][1] = max(out[-1][1], b)
        else:
            out.append([a, b])
    return [(a, b) for a, b in out]


def gemini_union(local: list[Segment], gemini: dict, duration: float, gap: float = 1.5,
                 min_len: float = 1.5) -> list[Segment]:
    """Local + Gemini music ranges ka union. Jahan bhi creator ka music hai wahan segment bane."""
    g_music = [(float(m["start"]), float(m["end"])) for m in gemini.get("music_segments", [])]
    g_speech = gemini.get("speech_segments", [])
    iv = [(x.start, x.end) for x in local if x.replaced] + g_music
    rep = [(a, min(b, duration)) for a, b in _union(iv, gap) if b - a >= min_len]
    if rep and rep[0][0] < gap:                       # start/end ke chhote gaps band karo
        rep[0] = (0.0, rep[0][1])
    if rep and duration - rep[-1][1] < gap:
        rep[-1] = (rep[-1][0], duration)
    out: list[Segment] = []
    t = 0.0
    for a, b in rep:
        if a - t > 0.05:
            out.append(Segment(round(t, 2), round(a, 2), Kind.KEEP))
        speech = sum(_overlap(a, b, m["start"], m["end"]) for m in g_speech) / max(b - a, 1e-6)
        out.append(Segment(round(a, 2), round(b, 2), Kind.MUSIC_VOICE if speech > 0.15 else Kind.MUSIC_ONLY))
        t = b
    if duration - t > 0.05:
        out.append(Segment(round(t, 2), round(duration, 2), Kind.KEEP))
    return out


def pick_bpm(local: float, gem: float, local_conf: float = 0.5, gem_conf: str = "") -> float:
    """Local tempo precise hai magar octave nahi jaanta (70-150 mein fold). Gemini se sirf octave (x2 / x0.5) lo;
    3/2 multiple (triplet hats) sirf tab jab local ka bharosa kam ho. Tafseel: analysis.reconcile_bpm."""
    return reconcile_bpm(local, local_conf, gem, gem_conf)[0]


def merge(local: list[Segment], gemini: dict | None, profile: MusicProfile,
          trust_gemini_ranges: bool = True, tempo: TempoInfo | None = None,
          key: KeyInfo | None = None) -> tuple[list[Segment], MusicProfile]:
    """tempo/key: local analysis with confidence. Na hon to profile.bpm/key medium bharose wale maane jaate hain."""
    if not gemini:
        return local, profile
    keep_kinds = bool(gemini.get("keep_kinds"))     # external JSON bina speech ranges: segments local ke rehne do
    if trust_gemini_ranges and gemini.get("music_segments") and local and not keep_kinds:
        duration = max(x.end for x in local)
        local = gemini_union(local, gemini, duration)
    g_music = gemini.get("music_segments", [])
    g_speech = gemini.get("speech_segments", [])
    out: list[Segment] = []
    for s in local:
        s = Segment(s.start, s.end, s.kind, s.review, s.note)
        if s.replaced:
            g_cover = sum(_overlap(s.start, s.end, m["start"], m["end"]) for m in g_music) / max(s.length, 1e-6)
            speech = sum(_overlap(s.start, s.end, m["start"], m["end"]) for m in g_speech) / max(s.length, 1e-6)
            if g_cover < 0.4:
                s.review = True
                s.note = f"Gemini: music sirf {g_cover:.0%} hissa mein"
            # Gemini knows if the "voice" in the stem is the song's singing or real talk
            if not keep_kinds:
                s.kind = Kind.MUSIC_VOICE if speech > 0.15 else Kind.MUSIC_ONLY
        else:
            g_cover = sum(_overlap(s.start, s.end, m["start"], m["end"]) for m in g_music) / max(s.length, 1e-6)
            if g_cover > 0.6 and s.length > 3:
                s.review = True
                s.note = "Gemini ke mutabiq yahan bhi music hai"
        out.append(s)

    p = MusicProfile.from_dict(profile.to_dict())
    p.genre = gemini.get("genre") or p.genre
    p.mood = gemini.get("mood") or p.mood
    p.energy = gemini.get("energy") or p.energy
    p.instruments = gemini.get("instruments") or p.instruments
    p.sfx = gemini.get("sfx") or []
    p.suno_style = gemini.get("suno_style") or ""
    p.suno_negative = gemini.get("suno_negative_tags") or ""
    p.is_rap = bool(gemini.get("is_rap_song"))
    p.title = gemini.get("title") or ""
    p.has_lyrics = bool(gemini.get("has_lyrics"))
    p.lyrics = gemini.get("lyrics") or ""
    p.vocal_gender = gemini.get("vocal_gender") or ""
    p.suno_vocal_style = gemini.get("suno_vocal_style") or ""
    p.subgenre = gemini.get("subgenre") or ""
    p.tempo_feel = gemini.get("tempo_feel") or ""
    p.vocal_style = gemini.get("vocal_style") or ""
    p.language = gemini.get("language") or ""
    p.ace_tags = gemini.get("ace_tags") or ""
    p.time_signature = gemini.get("time_signature") or p.time_signature
    p.structure = gemini.get("song_structure") or p.structure
    g_bpm = float(gemini.get("bpm_estimate") or 0)
    g_key = gemini.get("key_estimate") or ""
    l_conf = tempo.conf if tempo else (0.5 if p.bpm else 0.0)
    local_bpm = (tempo.bpm if tempo else p.bpm) or 0.0
    if key is None and p.key:
        key = KeyInfo(p.key, 0.75, 0.1)                     # purana rasta: confidence maloom nahi
    p.gemini_bpm, p.gemini_key = g_bpm, g_key
    p.local_bpm, p.local_key = float(local_bpm), (key.key if key else "")
    p.local_bpm_conf, p.local_key_conf = float(l_conf), float(key.corr if key else 0.0)
    src = str(gemini.get("analyzer") or "gemini")
    trusted = src == "external"                       # user/producer ne naap kar diya (Gemini web sirf andaza lagata hai)
    p.bpm, p.bpm_reason = reconcile_bpm(local_bpm, l_conf, g_bpm, gemini.get("bpm_confidence", ""),
                                        trusted=trusted, src=src)
    k, p.key_reason = reconcile_key(key, g_key, gemini.get("key_confidence", ""), trusted=trusted, src=src)
    p.key = k or p.key
    p.source = f"local+{src}"
    return out, p
