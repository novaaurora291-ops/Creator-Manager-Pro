"""Error ko chhota, insaan ke parhne layak banao (1-2 lines: masla kya hai + kaise theek ho).
Poora traceback / Playwright log hamesha Logs mein jata hai; UI (dialog, Queue tooltip) sirf ye line dikhata hai."""
from __future__ import annotations

import re

MAX = 220

_GEMINI = {
    "session": "Gemini mein login nahi hai. Settings > 'Gemini login' dabao, sign in karo, window band karo, phir Retry.",
    "quota": "Gemini ki limit khatam ho gayi (free plan). Kuch der baad Retry karo, ya video ke saath .analysis.json rakho.",
}


def _first_line(text: str) -> str:
    t = str(text or "").strip()
    for cut in ("\nBrowser logs:", "\nCall log:", "\n=====", "\n<launching>", "\nTraceback"):
        if cut in t:
            t = t.split(cut, 1)[0]
    lines = [x.strip() for x in t.splitlines() if x.strip()]
    return lines[0] if lines else ""


def _clip(t: str, n: int = MAX) -> str:
    t = re.sub(r"\s+", " ", t).strip()
    return t if len(t) <= n else t[: n - 1].rstrip() + "…"


def friendly(e: BaseException | str) -> str:
    """Kisi bhi exception (ya pehle se bani error string) ki chhoti saaf line."""
    if isinstance(e, str):
        return _from_text(e)
    from .gemini_web import GeminiError, is_profile_in_use
    if isinstance(e, GeminiError):
        if e.category in _GEMINI:
            return _GEMINI[e.category]
        msg = re.sub(r"^\[\w+\]\s*", "", str(e))
        if e.category in ("busy", "browser"):
            return _clip(_first_line(msg))
        return _clip(f"Gemini analysis nahi chali: {_first_line(msg).rstrip('.')}. Retry dabao; detail Logs mein.")
    if is_profile_in_use(e):
        return ("Gemini browser pehle se khula hai (profile busy). 'Google Gemini' window band karo, phir Retry dabao.")
    if isinstance(e, FileNotFoundError) and "ffmpeg" in str(e).lower():
        return "ffmpeg nahi mila. install.bat dobara chalao (ya ffmpeg PATH mein daalo)."
    if isinstance(e, MemoryError):
        return "Memory khatam ho gayi. Doosre programs band karke Retry karo (ya Settings > Device = cpu)."
    name = type(e).__name__
    line = _first_line(str(e))
    if name in ("RuntimeError", "QueuePaused", "ProviderError", "Exception") or not line:
        return _clip(line or name)
    return _clip(f"{name}: {line}")


def _from_text(t: str) -> str:
    low = t.lower()
    if any(m in low for m in ("existing browser session", "profile is already in use", "processsingleton")):
        return "Gemini browser pehle se khula hai (profile busy). 'Google Gemini' window band karo, phir Retry dabao."
    return _clip(_first_line(t))
