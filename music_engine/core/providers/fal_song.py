"""Fal.ai lyrics-wale gaane (vocals) — jab original background music mein gaaye/rap kiye hue words hon.
Prices checked 22 Dec 2026 (api.fal.ai/v1/models/pricing):
  fal-ai/minimax-music/v2   $0.03 per generation (flat). Input {prompt (style, max ~300 chars), lyrics_prompt
                            ([Verse]/[Chorus]... 10-3000 chars)}. Duration ka parameter NAHI: lambai lyrics se tay hoti hai.
  fal-ai/lyria3             $0.04 per audio (flat), hamesha ~30 s. Lyrics prompt ke andar.
  (minimax/music-3 $0.002/s, minimax-music v2.5/v2.6 $0.15, lyria3/pro $0.08: budget se bahar.)

Test 22 Dec 2026 (D:\\musicswap_tests\\test_vocal.py; Demucs vocals + faster-whisper small.en, words jo lyrics se mile):
  reel1 (male melodic rap, 143 BPM F minor, 21 s):  MiniMax v2 71.8 (=143 half-time) F minor, 28.8 s, words 87%, vocals +1.7 dB
                                                    Lyria 3   118.8 BPM F# major, 30.8 s, words 100%
  reel3 (female R&B, 78 BPM Eb, 44 s):              MiniMax v2 78.0 D#(=Eb) minor, 59.5 s, words 97%, vocals +2.1 dB
                                                    Lyria 3   78.0 D major, 30.8 s (44 s se chhota), words 51%
  MiniMax lambai: ~1.7 words/s rap, ~1.5 words/s singing (49 words -> 28.8 s, 90 words -> 59.5 s).
Original music kabhi upload nahi hota: sirf style text + naye original lyrics jaate hain."""
from __future__ import annotations

import json
import re
from pathlib import Path

from ..models import MusicProfile
from .base import MusicRequest, ProviderError
from .fal_ace import FalAceProvider, _SECTION_MAP, _split_tags, ace_tags
from .fal_stable import _META, _key_text

MODELS = {
    # id: (endpoint, $ per generation, label, max seconds or 0 = lyrics se)
    "minimax2": ("fal-ai/minimax-music/v2", 0.03, "MiniMax Music 2", 0.0),
    "lyria3": ("fal-ai/lyria3", 0.04, "Lyria 3", 30.0),
}
PROVIDER_IDS = {"fal_minimax2": "minimax2", "fal_lyria3": "lyria3"}
MM_PROMPT_MAX = 300
WORDS_PER_S = {True: 1.7, False: 1.5}          # rap / singing (MiniMax v2 test, upar dekho)
TARGET_FACTOR, TARGET_PAD = 1.3, 5.0           # track ~30% + 5 s lambi: best hissa chunne aur tempo fix ke liye
_TITLE = {"verse": "Verse", "chorus": "Chorus", "pre-chorus": "Pre-Chorus", "bridge": "Bridge", "intro": "Intro",
          "outro": "Outro"}


def _words(block: str) -> int:
    return len(re.sub(r"\[[^\]]+\]|\([^)]*\)", " ", block).split())


def song_lyrics(text: str, need: float, rap: bool = False, max_s: float = 0.0) -> str:
    """Analysis ke lyrics -> MiniMax/Lyria format: [Verse]/[Chorus] apni line par, shuru mein [Intro] nahi (vocals foran),
    aur words itne ke gaana need*1.3+5 s ke qareeb bane. Kam hon to chorus dohrao, zyada hon to blocks kaato."""
    t = (text or "").replace("\r", "").strip()
    if not t:
        return ""

    def sec(m):
        name = re.sub(r"\s*\d+$", "", m.group(1).strip().lower()).split(":")[0].strip()
        return f"[{_TITLE.get(_SECTION_MAP.get(name, 'verse'), 'Verse')}]"

    t = re.sub(r"^\s*\[([^\]]+)\]\s*$", sec, t, flags=re.M)
    t = re.sub(r"^\s*\[Intro\]\s*\n", "", t)                    # intro = khaali music; vocals shuru se chahiye
    if not t.lstrip().startswith("["):
        t = "[Verse]\n" + t
    blocks = [b.strip() for b in re.split(r"\n\s*(?=\[)", t) if b.strip()]
    blocks = [b for b in blocks if _words(b) > 0] or blocks
    rate = WORDS_PER_S[bool(rap)]
    target = need * TARGET_FACTOR + TARGET_PAD
    if max_s:
        target = min(target, max_s)
    budget = max(8, int(target * rate))
    kept, n = [], 0
    for b in blocks:
        w = _words(b)
        if kept and n + w > budget:
            lines, part, pw = b.split("\n"), [], 0           # block ka shuru wala hissa jo budget mein aaye
            for ln in lines:
                lw = _words(ln)
                if part and n + pw + lw > budget:
                    break
                part.append(ln)
                pw += lw
            if pw >= 8:
                kept.append("\n".join(part))
                n += pw
            break
        kept.append(b)
        n += w
    floor = int(min(target, need) * rate)                       # itne words se kam = gaana zaroorat se chhota
    hook = next((b for b in kept if b.startswith("[Chorus]")), kept[-1] if kept else "")
    reps = 0
    while hook and n < floor and reps < 3:
        kept.append(hook)
        n += _words(hook)
        reps += 1
    out = re.sub(r"\n{3,}", "\n\n", "\n\n".join(kept)).strip()
    return out[:2900]


def _cut_commas(parts: list[str], limit: int) -> str:
    out: list[str] = []
    for p in parts:
        if p and len(", ".join(out + [p])) <= limit:
            out.append(p)
    return ", ".join(out)


def song_prompt(p: MusicProfile, default_style: str = "", limit: int = MM_PROMPT_MAX) -> str:
    """Chhota style prompt: genre, singer (gender + delivery), BPM, key, phir sound tags, mood. Gender/BPM/key kabhi nahi katte."""
    style = [t for t in _split_tags(ace_tags(p, default_style, vocals=False, clarity=False, max_chars=700))
             if t and not _META.search(t) and t.lower() not in ("catchy instrumental hook", "memorable lead melody")]
    g = {"m": "male", "f": "female"}.get(getattr(p, "vocal_gender", ""), "")
    vstyle = [v.lower() for v in _split_tags(getattr(p, "vocal_style", ""))[:2] if len(v) <= 60]
    rap = bool(getattr(p, "is_rap", False))
    voice = f"{g + ' ' if g else ''}{'rap' if rap else 'lead'} vocals"
    if vstyle and g and not any(g in v for v in vstyle):
        vstyle[0] = f"{g} {vstyle[0]}" if not vstyle[0].startswith(("male", "female")) else vstyle[0]
    head = ([voice] if not vstyle or not g else []) + vstyle
    lang = (getattr(p, "language", "") or "").strip()
    if lang and lang.lower() not in ("english", "en"):
        head.append(f"{lang} lyrics")
    facts = []
    if p.bpm:
        facts.append(f"{int(round(p.bpm))} BPM")
    if p.key:
        facts.append(_key_text(p.key))
    genre = style[:1]
    rest = style[1:]
    fixed = genre + head + facts
    base = ", ".join(fixed)
    if len(base) > limit:                                         # bohat lamba vocal_style: usi ko chhota karo
        return _cut_commas(genre + head[:1] + facts, limit)
    return _cut_commas(fixed + rest + ["clear vocals"], limit)


class FalSongProvider(FalAceProvider):
    """MiniMax Music 2 (default) / Lyria 3: lyrics wala gaana. Flat price per gaana."""
    name = "fal_song"

    def __init__(self, api_key: str, model: str = "minimax2", **kw):
        for k in ("steps", "lyric_guidance", "length_margin", "min_seconds"):
            kw.pop(k, None)
        super().__init__(api_key, **kw)
        self.model = model if model in MODELS else "minimax2"
        self.endpoint, self.price, label, self.max_s = MODELS[self.model]
        self.label = f"Fal.ai {label}"

    def build_input(self, req: MusicRequest, seed: int | None = None) -> dict:
        p = req.profile
        rap = bool(getattr(p, "is_rap", False))
        lyr = song_lyrics(p.lyrics, req.duration, rap=rap, max_s=self.max_s)
        if len(lyr) < 10:
            raise ProviderError("Lyrics wala gaana: analysis ne lyrics nahi diye (Re-analyze karo ya Instrumental chuno)",
                                retryable=False)
        prompt = song_prompt(p, req.default_style)
        if self.model == "lyria3":
            return {"prompt": f"{prompt}. Vocals start right away. Sing these exact lyrics:\n{lyr}"[:4900]}
        return {"prompt": prompt, "lyrics_prompt": lyr}

    def estimate(self, inputs: list[dict]) -> float:
        return len(inputs) * self.price

    def spent_usd(self) -> float:
        return self.spent_runs * self.price

    def _one(self, inp: dict, out_dir: Path, idx: int, need: float, report) -> Path:
        rid, res = self._subscribe(inp, f"#{idx}", progress=lambda s: report(idx, s))
        url = self.audio_url(res)
        if not url:
            raise ProviderError(f"Fal.ai: audio URL nahi mila ({str(res)[:150]})")
        ext = Path(url.split("?")[0]).suffix.lower() or ".mp3"
        if ext not in (".wav", ".mp3", ".flac", ".ogg", ".m4a"):
            ext = ".mp3"
        raw = out_dir / f"variant_{idx}{ext}"
        self._download(url, raw)
        self.spent_runs += 1
        have = 0.0
        try:
            from ..ffmpeg_utils import probe
            have = float(probe(raw).duration or 0.0)
        except Exception:
            pass
        (out_dir / f"variant_{idx}.fal.json").write_text(
            json.dumps({"request_id": rid, "endpoint": self.endpoint, "input": inp, "audio_url": url,
                        "seconds": have, "price_usd": self.price}, indent=2), encoding="utf-8")
        if have and have < need + 0.5:                 # gaana zaroorat se chhota (Lyria ~30 s): crossfade loop
            raw = self._extend(raw, need)
        return raw
