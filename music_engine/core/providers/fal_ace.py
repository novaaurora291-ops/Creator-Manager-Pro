"""Fal.ai ACE-Step provider (fal.ai/models/fal-ai/ace-step, checked Dec 2026).
Queue REST API:
  POST https://queue.fal.run/fal-ai/ace-step                 -> {request_id, status_url, response_url}
  GET  status_url                                            -> {status: IN_QUEUE | IN_PROGRESS | COMPLETED}
  GET  response_url                                          -> {audio: {url}, seed, tags, lyrics}
  GET  https://api.fal.ai/v1/account/billing?expand=credits  -> balance (sirf BILLING/READONLY/FULL key se)
Header: "Authorization: Key <FAL_KEY>". Price: $0.0002 per generated second (60 s = $0.012), steps ka farq nahi.
Original music kabhi upload nahi hota: sirf text tags + naye lyrics jaate hain."""
from __future__ import annotations

import concurrent.futures as cf
import json
import random
import re
import time
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import requests

from ..models import MusicProfile
from .base import MusicProvider, MusicRequest, Progress, ProviderError

ENDPOINT = "fal-ai/ace-step"
QUEUE = "https://queue.fal.run"
BILLING = "https://api.fal.ai/v1/account/billing"
PRICE_PER_SEC = 0.0002
MAX_DUR, MIN_DUR = 240.0, 5.0
# Local correction track ko 1.25x tak tez kar sakti hai (correct.RATIO_HI). Track itni lambi mangao ke tez karne ke
# baad bhi zaroorat poori ho aur loop na karna pade. 20% = ~$0.002 extra ek 50 s track par.
LENGTH_MARGIN = 0.20

# Pehle test mein vocals music se ~15-18 dB dabe hue the aur words bigad rahe the. A/B test (tools/test_fal.py, 30 s rap,
# 4 seeds, Demucs vocals-vs-music RMS + Whisper se lyrics kitne samajh aaye):
#   lyric_guidance 1.5 (fal default): -11.4 dB, 65% words  |  3: ~-6 dB, 81%  |  5: -4.7 dB, 89%  |  7: -2.1 dB, 90%
# Clarity tags akele se farq nahi para (lgs 1.5 par same), lekin nuksan bhi nahi; isliye 7 + tags.
VOCAL_CLARITY_TAGS = ["clear upfront lead vocals", "vocals loud in mix", "clear diction"]
# Dec 2026 review (ChatGPT GPT-6.3 Astra ne upstream ACE-Step v1 code padha): jab tag_guidance_scale > 1 AUR
# lyric_guidance_scale > 1 dono hon to ACE-Step "double condition" guidance chalata hai aur apg/cfg wala rasta
# bypass ho jata hai. fal ke defaults (5 / 1.5) yehi karte the. Upstream UI ke defaults: 60 steps, euler, apg,
# guidance 15, dono alag scales 0. fal per generated SECOND charge karta hai, steps ka paisa nahi -> 60 (max).
DEFAULT_PARAMS = {
    "number_of_steps": 60,
    "scheduler": "euler",
    "guidance_type": "apg",
    "granularity_scale": 10,
    "guidance_interval": 0.5,
    "guidance_interval_decay": 0,
    "guidance_scale": 15,
    "minimum_guidance_scale": 3,
    "tag_guidance_scale": 0,
    "lyric_guidance_scale": 0,
}
# Vocals (opt-in): purana tested rasta (double condition) - lyric 7 par words 90% samajh aaye the.
VOCAL_PARAMS = {"tag_guidance_scale": 5.0, "lyric_guidance_scale": 7.0}
# Section selection ke liye lamba track: 48 s ka $0.0096. Is mein se best hissa chuna jata hai.
MIN_GEN_SECONDS = 48.0
# Original mein vocals the lekin hum instrumental bana rahe hain: vocal ka kaam lead instrument kare.
HOOK_TAGS = ["catchy instrumental hook", "memorable lead melody"]
_JUNK_TAGS = ("mix", "master", "quality", "studio", "hi-fi", "hifi", "fidelity", "professional", "grammy")

_VOCAL_WORDS = ("vocal", "singing", "singer", "sung", "rap", "rapper", "lyrics", "voice", "choir", "spoken",
                "acapella", "a cappella", "verse", "chorus", "hook", "ad-lib", "adlib", "diction", "flow")
_NOT_TAGS = ("no long intro", "stay consistent", "consistent", "no intro", "loopable", "short-form")


# ---------------------------------------------------------------- tags + lyrics
def _split_tags(text: str) -> list[str]:
    out = []
    for t in re.split(r"[,;\n]+", text or ""):
        t = " ".join(t.replace("“", "").replace("”", "").replace('"', "").split()).strip(" .")
        if t:
            out.append(t)
    return out


def _is_vocal(tag: str) -> bool:
    low = tag.lower()
    if low in ("no vocals", "instrumental"):
        return False
    # "rap" sirf poora lafz (rapper/rapping bhi), "rapid hi-hats" vocal nahi
    return any(re.search(rf"\brap(s|per|pers|ping)?\b" if w == "rap" else rf"\b{re.escape(w)}", low)
               for w in _VOCAL_WORDS)


def ace_tags(p: MusicProfile, default_style: str = "", vocals: bool = False, clarity: bool = True,
             max_chars: int = 600, max_style: int = 14) -> str:
    """ACE-Step ko chhote comma-separated tags pasand hain: genre, sub-genre, instruments, mood, BPM, key, vocal type.
    Priority: user ka style > Gemini ace_tags > Gemini fields (genre/subgenre/instruments/mood) > suno_style > default."""
    tags: list[str] = []
    seen: set[str] = set()

    def add(t: str, keep_case: bool = False):
        t = " ".join(str(t or "").split()).strip(" ,.")
        if not keep_case:
            t = t.lower()                               # ACE-Step ke training tags lowercase hain
        if not t or len(t) > 60:
            return
        low = t.lower()
        if not keep_case and any(re.search(rf"\b{j}", low) for j in _JUNK_TAGS):   # "crisp modern mix" = khaali shor
            return
        if low in seen or any(x in low for x in _NOT_TAGS):
            return
        if any(re.search(rf"\b{re.escape(low)}\b", s) for s in seen):   # "kick" jab "punchy kick" pehle se hai
            return
        if not vocals and _is_vocal(t) and low not in HOOK_TAGS:
            return
        if vocals and low in ("instrumental", "no vocals", "no lyrics", "instrumental only"):
            return
        seen.add(low)
        tags.append(t)

    override = (getattr(p, "style_override", "") or "").strip()
    gem_tags = _split_tags(getattr(p, "ace_tags", ""))
    for t in _split_tags(override):
        add(t)
    for t in gem_tags:
        add(t)
    add(getattr(p, "subgenre", ""))
    for g in _split_tags(p.genre):
        add(g)
    for ins in (p.instruments or [])[:8]:
        add(ins)
    for tf in _split_tags(getattr(p, "tempo_feel", ""))[:3]:
        if len(tf.split()) <= 5:                       # lambi jumla-numa description tag nahi
            add(tf)
    if p.mood:
        for m in _split_tags(p.mood)[:3]:
            add(m)
    if p.energy and p.energy.lower() in ("low", "medium", "high"):
        add(f"{p.energy.lower()} energy")
    if not override and not gem_tags:
        # purane jawab: Suno style text se chhote tags nikaalo
        src = (getattr(p, "suno_vocal_style", "") if vocals else "") or p.suno_style
        for t in _split_tags(src)[:14]:
            if len(t.split()) <= 6:
                add(t)
    if not tags and default_style:
        for t in _split_tags(default_style):
            add(t)
    # Musical facts (BPM, key, meter) audio analysis + Gemini reconcile se aate hain; ACE-Step inhein
    # "92 bpm" / "A major" / "6/8 time" jaise tags se samajhta hai. Gemini ke purane tempo/key tags hata do.
    protected: list[str] = []
    if p.bpm:
        tags[:] = [t for t in tags if not re.search(r"\bbpm\b", t.lower())]
        protected.append(f"{int(round(p.bpm))} bpm")
    if p.key:
        other = "major" if "minor" in p.key.lower() else "minor"
        tags[:] = [t for t in tags if not re.fullmatch(rf"{other}( key| tonality| harmony)?", t.lower())
                   and not re.fullmatch(r"(key of )?[a-g][#b]? (major|minor)", t.lower())]
        protected.append(p.key)
    ts = (getattr(p, "time_signature", "") or "").strip()
    if ts and ts != "4/4":
        protected.append(f"{ts} time")
    seen.clear()
    seen.update(t.lower() for t in tags)
    del tags[max_style:]                                  # 10-15 tags: zyada = conditioning patla
    for t in protected:
        add(t, keep_case=True)
    if vocals:
        g = {"m": "male", "f": "female"}.get(getattr(p, "vocal_gender", ""), "")
        vstyle = _split_tags(getattr(p, "vocal_style", ""))
        for v in vstyle[:4]:
            add(v)
        if not any(re.search(r"\b(vocals?|rap)\b", t.lower()) for t in tags):
            add(f"{g + ' ' if g else ''}{'rap' if p.is_rap else 'lead'} vocals")
        elif g and not any(g in t.lower() for t in tags):
            add(f"{g} vocals")
        if getattr(p, "language", "") and p.language.lower() not in ("english", "en", ""):
            add(f"{p.language} lyrics")
        if clarity:
            for t in VOCAL_CLARITY_TAGS:
                add(t, keep_case=True)
    else:
        add("instrumental")
        if "instrumental" not in (t.lower() for t in tags):  # "catchy instrumental hook" ki wajah se dedupe na ho
            tags.append("instrumental")
        if getattr(p, "has_lyrics", False):               # original gaane mein vocals the: hook instrument se
            for t in HOOK_TAGS:
                add(t)
    # length cap: BPM/key/meter aur vocal/instrumental tags kabhi nahi katte; style tags peeche se kaato.
    # BPM/key/meter tags SABSE AAGE: ACE-Step list ke shuru wale tags ko zyada wazan deta hai (peeche rakha
    # "93 bpm" ignore ho kar 144.5 BPM track bana tha).
    keep = {t.lower() for t in protected}
    first_tail = next((i for i, t in enumerate(tags) if t.lower() in keep), len(tags))
    front = [t for t in tags[first_tail:] if t.lower() in keep]
    style = tags[:first_tail]
    tail = [t for t in tags[first_tail:] if t.lower() not in keep]
    while style and len(", ".join(front + style + tail)) > max_chars and len(style) > 1:
        style.pop()
    return ", ".join(front + style + tail)


_SECTION_MAP = {"hook": "chorus", "refrain": "chorus", "pre-hook": "pre-chorus", "post-chorus": "chorus",
                "intro": "intro", "outro": "outro", "bridge": "bridge", "verse": "verse", "chorus": "chorus",
                "pre-chorus": "pre-chorus", "break": "bridge", "drop": "bridge"}


def ace_lyrics(text: str, duration: float = 0.0, rap: bool = False) -> str:
    """Suno style [Verse]/[Hook] ko ACE-Step ke [verse]/[chorus] mein badlo, aur lyrics ko duration ke hisaab
    se chhota karo (zyada words = ACE-Step jaldi jaldi gaata hai aur words bigad jaate hain)."""
    t = (text or "").replace("\r", "").strip()
    if not t:
        return "[inst]"

    def sec(m):
        name = m.group(1).strip().lower()
        name = re.sub(r"\s*\d+$", "", name)
        base = name.split(":")[0].strip()
        return f"[{_SECTION_MAP.get(base, 'verse')}]"
    t = re.sub(r"^\s*\[([^\]]+)\]\s*$", sec, t, flags=re.M)
    if not re.match(r"\s*\[", t):
        t = "[verse]\n" + t
    if duration > 0:
        rate = 2.3 if rap else 1.6                           # words per second jo saaf gaaye ja sakein
        budget = max(12, int((duration - 4) * rate))
        blocks = re.split(r"\n(?=\[)", t)
        kept, words = [], 0
        for b in blocks:
            n = len(re.sub(r"\[[^\]]+\]", "", b).split())
            if kept and words + n > budget:
                break
            kept.append(b)
            words += n
        t = "\n".join(kept)
        if words > budget * 1.4:                             # pehla block hi bohat lamba hai: lines kaato
            lines, out, w = t.split("\n"), [], 0
            for ln in lines:
                n = len(ln.split()) if not ln.startswith("[") else 0
                if w + n > budget and w > 0:
                    break
                out.append(ln)
                w += n
            t = "\n".join(out)
    t = re.sub(r"\n{3,}", "\n\n", t).strip()
    return t[:4500]


# ---------------------------------------------------------------- looping for > 240 s
def extend_audio(x: np.ndarray, sr: int, need_s: float, xfade_s: float = 3.0) -> np.ndarray:
    """ACE-Step max 240 s. Lambi zaroorat ho to track ko crossfade ke saath loop karo (same song, seam nahi sunai deti).
    x: (n, ch)."""
    n_need = int(round(need_s * sr))
    if len(x) >= n_need:
        return x[:n_need]
    xf = int(xfade_s * sr)
    tail_cut = int(1.5 * sr)                                   # aakhri fade-out hata kar loop karo
    body = x[: max(xf * 2, len(x) - tail_cut)]
    start = min(int(4 * sr), len(body) // 4)                   # loop intro ke baad se
    out = body.copy()
    fade_in = np.sqrt(np.linspace(0, 1, xf))[:, None]
    fade_out = np.sqrt(np.linspace(1, 0, xf))[:, None]
    while len(out) < n_need:
        seg = body[start:]
        if len(seg) <= xf * 2:
            seg = body
        mixed = out[-xf:] * fade_out + seg[:xf] * fade_in
        out = np.concatenate([out[:-xf], mixed, seg[xf:]])
    return out[:n_need]


# ---------------------------------------------------------------- provider
@dataclass
class FalStatus:
    ok: bool
    text: str
    balance: float | None = None


class FalAceProvider(MusicProvider):
    name = "fal_ace"
    endpoint = ENDPOINT
    label = "Fal.ai ACE-Step"

    def __init__(self, api_key: str, variants: int = 1, timeout_s: int = 900, session: requests.Session | None = None,
                 steps: int = 27, lyric_guidance: float | None = None, clarity_tags: bool = True,
                 max_workers: int = 4, sleep=time.sleep, length_margin: float = LENGTH_MARGIN,
                 min_seconds: float = 0.0):
        if not api_key:
            raise ProviderError("Fal.ai API key set nahi hai (Settings > Music generation mein daalo)", retryable=False)
        self.key = api_key
        self.variants = int(min(4, max(1, variants)))
        self.timeout_s = timeout_s
        self.http = session or requests.Session()
        self.steps = steps
        self.lyric_guidance = lyric_guidance
        self.clarity_tags = clarity_tags
        self.max_workers = max_workers
        self._sleep = sleep
        self.spent_seconds = 0.0
        self.spent_runs = 0
        self.length_margin = max(0.0, min(0.5, float(length_margin or 0.0)))
        self.min_seconds = max(0.0, min(MAX_DUR, float(min_seconds or 0.0)))

    # ---------- http
    def _h(self) -> dict:
        return {"Authorization": f"Key {self.key}", "Content-Type": "application/json"}

    @staticmethod
    def _error_for(r: requests.Response) -> ProviderError | None:
        """Status code ko saaf ProviderError mein badlo. None = retry karo."""
        code = r.status_code
        body = (r.text or "")[:300]
        low = body.lower()
        if code in (200, 201, 202):
            return None
        if code == 401:
            return ProviderError("Fal.ai API key galat hai (401). fal.ai/dashboard/keys se nayi key daalo.", retryable=False)
        if code == 402 or "balance" in low or "exhausted" in low or "insufficient" in low or "locked" in low:
            return ProviderError(f"Fal.ai balance khatam hai ({code}). fal.ai/dashboard/billing par top up karo.",
                                 retryable=False)
        if code == 403:
            return ProviderError(f"Fal.ai ne ijazat nahi di (403): {body[:150]}", retryable=False)
        if code == 429 or code >= 500:
            return None
        detail = body
        try:
            j = r.json()
            detail = json.dumps(j.get("detail", j))[:250]
        except Exception:
            pass
        return ProviderError(f"Fal.ai HTTP {code}: {detail}", retryable=False)

    def _req(self, method: str, url: str, tries: int = 6, **kw) -> dict:
        """429 / 5xx / network par exponential backoff (2, 4, 8, 16, 30 s)."""
        delay, last = 2.0, ""
        for attempt in range(tries):
            try:
                r = self.http.request(method, url, headers=self._h(), timeout=60, **kw)
            except requests.RequestException as e:
                last = f"network: {e}"
            else:
                err = self._error_for(r)
                if err is None and r.status_code in (200, 201, 202):
                    try:
                        return r.json()
                    except Exception:
                        raise ProviderError(f"Fal.ai ka jawab JSON nahi: {r.text[:150]}")
                if err is not None:
                    raise err
                last = f"HTTP {r.status_code}"
                ra = r.headers.get("retry-after") if hasattr(r, "headers") else None
                if ra and str(ra).isdigit():
                    delay = max(delay, min(60.0, float(ra)))
            if attempt < tries - 1:
                self._sleep(delay)
                delay = min(delay * 2, 30)
        raise ProviderError(f"Fal.ai se rabta nahi ho saka ({last})", retryable=True)

    # ---------- status / balance
    def status(self) -> FalStatus:
        """Billing endpoint: 200 = balance, 403 = key sahi hai lekin billing parhne ki ijazat nahi (API key preset),
        401 = key galat."""
        try:
            r = self.http.get(BILLING, headers=self._h(), params={"expand": "credits"}, timeout=20)
        except requests.RequestException as e:
            return FalStatus(False, f"Fal.ai offline: {str(e)[:60]}")
        if r.status_code == 200:
            try:
                c = (r.json() or {}).get("credits") or {}
                bal = float(c.get("current_balance"))
                return FalStatus(True, f"Fal.ai connected · ${bal:,.2f}", bal)
            except Exception:
                return FalStatus(True, "Fal.ai connected")
        if r.status_code == 401:
            return FalStatus(False, "Fal.ai: API key galat hai (401)")
        if r.status_code == 403:
            return FalStatus(True, "Fal.ai connected · key OK")
        if r.status_code == 402:
            return FalStatus(False, "Fal.ai: balance khatam (402)")
        return FalStatus(False, f"Fal.ai: HTTP {r.status_code}")

    def credits(self) -> float | None:
        return self.status().balance

    # ---------- payload
    def build_input(self, req: MusicRequest, seed: int | None = None) -> dict:
        p = req.profile
        vocals = bool(req.vocals and (p.lyrics or "").strip())
        # zaroorat + margin (tempo correction ke liye) + 1 s; kam se kam min_seconds (best hissa chunne ke liye)
        dur = req.duration * (1.0 + self.length_margin) + 1.0
        if self.min_seconds:
            dur = max(dur, min(self.min_seconds, req.duration * 2.2 + 2.0))
        dur = round(min(MAX_DUR, max(MIN_DUR, dur)), 2)
        inp = {
            "tags": ace_tags(p, req.default_style, vocals=vocals, clarity=self.clarity_tags),
            "lyrics": ace_lyrics(p.lyrics, dur, rap=p.is_rap) if vocals else "[inst]",
            "duration": dur,
            **DEFAULT_PARAMS,
            "number_of_steps": self.steps,
        }
        if vocals:
            inp.update(VOCAL_PARAMS)
            if self.lyric_guidance is not None:
                inp["lyric_guidance_scale"] = self.lyric_guidance
        if seed is not None:
            inp["seed"] = int(seed)
        return inp

    # ---------- one request
    def _subscribe(self, inp: dict, tag: str, progress=None) -> tuple[str, dict]:
        sub = self._req("POST", f"{QUEUE}/{self.endpoint}", json=inp)
        rid = sub.get("request_id")
        if not rid:
            raise ProviderError(f"Fal.ai ne request_id nahi diya: {str(sub)[:150]}")
        status_url = sub.get("status_url") or f"{QUEUE}/{self.endpoint}/requests/{rid}/status"
        resp_url = sub.get("response_url") or f"{QUEUE}/{self.endpoint}/requests/{rid}"
        start, delay = time.time(), 1.5
        while True:
            self._sleep(delay)
            delay = min(delay * 1.3, 8)
            st = self._req("GET", status_url)
            s = (st.get("status") or "").upper()
            if progress:
                progress(s)
            if s == "COMPLETED":
                if st.get("error"):
                    raise ProviderError(f"Fal.ai generation fail: {str(st['error'])[:200]}")
                break
            if s in ("FAILED", "ERROR", "CANCELLED"):
                raise ProviderError(f"Fal.ai generation fail: {str(st)[:200]}")
            if time.time() - start > self.timeout_s:
                raise ProviderError(f"Fal.ai timeout ({self.timeout_s // 60} min) {tag}")
        return rid, self._req("GET", resp_url)

    @staticmethod
    def audio_url(res: dict) -> str | None:
        a = (res or {}).get("audio")
        if isinstance(a, dict) and str(a.get("url", "")).startswith("http"):
            return a["url"]
        if isinstance(a, str) and a.startswith("http"):
            return a
        for k in ("audio_url", "url"):
            v = (res or {}).get(k)
            if isinstance(v, str) and v.startswith("http"):
                return v
        return None

    def _download(self, url: str, out: Path) -> Path:
        delay = 2.0
        for attempt in range(4):
            try:
                with self.http.get(url, stream=True, timeout=180) as r:
                    r.raise_for_status()
                    with open(out, "wb") as f:
                        for chunk in r.iter_content(1 << 16):
                            f.write(chunk)
                if out.stat().st_size > 1000:
                    return out
            except Exception as e:  # CDN glitch: retry
                last = e
            self._sleep(delay)
            delay *= 2
        raise ProviderError(f"Fal.ai audio download fail: {url[:80]}")

    def _one(self, inp: dict, out_dir: Path, idx: int, need: float, report) -> Path:
        rid, res = self._subscribe(inp, f"#{idx}", progress=lambda s: report(idx, s))
        url = self.audio_url(res)
        if not url:
            raise ProviderError(f"Fal.ai: audio URL nahi mila ({str(res)[:150]})")
        ext = Path(url.split("?")[0]).suffix.lower() or ".wav"
        if ext not in (".wav", ".mp3", ".flac", ".ogg", ".m4a"):
            ext = ".wav"
        raw = out_dir / f"variant_{idx}{ext}"
        self._download(url, raw)
        self.spent_seconds += float(inp["duration"])
        self.spent_runs += 1
        (out_dir / f"variant_{idx}.fal.json").write_text(
            json.dumps({"request_id": rid, "input": inp, "seed": res.get("seed"), "audio_url": url}, indent=2),
            encoding="utf-8")
        if need + 0.5 > inp["duration"]:                    # 240 s se lambi zaroorat: loop karke lamba karo
            raw = self._extend(raw, need)
        return raw

    @staticmethod
    def _extend(path: Path, need: float) -> Path:
        import soundfile as sf
        from ..ffmpeg_utils import decode_to_wav
        src = path
        if path.suffix.lower() != ".wav":
            src = path.with_suffix(".src.wav")
            decode_to_wav(path, src)
        x, sr = sf.read(str(src), dtype="float32", always_2d=True)
        y = extend_audio(x, sr, need + 1.0)
        final = path.with_suffix(".wav")
        tmp = path.with_name(path.stem + ".long.tmp.wav")
        sf.write(str(tmp), y, sr)
        raw = path.with_name("raw_" + path.name)                  # pipeline sirf variant_* uthati hai
        if raw.exists():
            raw.unlink()
        path.rename(raw)
        if src != path and src.exists():
            src.unlink()
        if final.exists():
            final.unlink()
        tmp.rename(final)
        return final

    # ---------- cost (subclass apna price model de sakti hai)
    def estimate(self, inputs: list[dict]) -> float:
        return sum(float(i["duration"]) for i in inputs) * PRICE_PER_SEC

    def spent_usd(self) -> float:
        return self.spent_seconds * PRICE_PER_SEC

    # ---------- main entry
    def generate(self, req: MusicRequest, out_dir: Path, progress: Progress | None = None) -> list[Path]:
        out_dir.mkdir(parents=True, exist_ok=True)
        n = self.variants
        base_seed = random.randint(1, 2_000_000_000)
        inputs = [self.build_input(req, seed=(base_seed + i * 7919) % 2_147_483_647) for i in range(n)]
        est = self.estimate(inputs)
        mode = ("lyrics + music" if inputs[0].get("lyrics", "[inst]") != "[inst]" or inputs[0].get("lyrics_prompt")
                or "lyrics:" in str(inputs[0].get("prompt", "")).lower() else "instrumental")
        if progress:
            progress(0.03, f"{self.label}: {n} {'track' if n == 1 else 'variants'} ({mode}"
                     + (f", {inputs[0]['duration']:.0f}s" if 'duration' in inputs[0] else "") + f", ≈${est:.3f})")
        states: dict[int, str] = {}
        order = {"IN_QUEUE": 0.15, "IN_PROGRESS": 0.5, "COMPLETED": 0.9}

        def report(idx, s):
            states[idx] = s
            if progress:
                frac = sum(order.get(v, 0.1) for v in states.values()) / n
                progress(0.05 + 0.85 * frac, f"Fal.ai: " + ", ".join(f"#{k} {v.lower()}" for k, v in sorted(states.items())))

        files: dict[int, Path] = {}
        errors: list[ProviderError] = []
        with cf.ThreadPoolExecutor(max_workers=min(n, self.max_workers)) as ex:
            futs = {}
            for i, inp in enumerate(inputs, 1):
                futs[ex.submit(self._one, inp, out_dir, i, req.duration, report)] = i
                self._sleep(0.2)
            for f in cf.as_completed(futs):
                try:
                    files[futs[f]] = f.result()
                except ProviderError as e:
                    errors.append(e)
                except Exception as e:  # koi aur gadbad: ek variant fail, baaki chalte rahein
                    errors.append(ProviderError(f"Fal.ai: {type(e).__name__}: {e}"))
        if not files:
            hard = [e for e in errors if not e.retryable]
            raise (hard or errors or [ProviderError("Fal.ai: koi variant nahi bana")])[0]
        if progress:
            progress(1.0, f"{len(files)}/{n} variants ready (Fal.ai ≈${self.spent_usd():.3f})"
                     + (f", {len(errors)} fail" if errors else ""))
        return [files[k] for k in sorted(files)]
