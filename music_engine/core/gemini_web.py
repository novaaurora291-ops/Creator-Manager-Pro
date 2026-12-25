
"""Gemini WEB chat automation with Playwright (no Gemini API).

Flow per video: new chat -> upload video -> send fixed prompt -> wait until the answer stops
changing -> read only the JSON between unique markers -> validate.
Every failure is raised as GeminiError with a category, so the queue can decide what to do:
  service    Gemini said "I encountered an error" etc.      -> retry in a new chat
  parse      answer had no valid JSON                         -> ask again once
  validation JSON times make no sense                         -> fall back to local detection
  session    login page / signed out                          -> pause queue, user logs in
  quota      daily / upload limit message                     -> skip Gemini, local only
  ui         a selector was not found (Gemini UI changed)     -> screenshot saved, local only
  busy       the Gemini browser profile is held by a window we could not attach to / close -> pause queue
  browser    Chrome/Playwright could not start at all          -> pause queue
"""
from __future__ import annotations

import json
import os
import random
import re
import subprocess
import sys
import time
import uuid
from pathlib import Path
from typing import Callable

from .config import config_dir, data_dir

Log = Callable[[str], None]


class GeminiError(Exception):
    def __init__(self, category: str, message: str, screenshot: str = ""):
        super().__init__(f"[{category}] {message}")
        self.category = category
        self.screenshot = screenshot


def profile_dir() -> Path:
    d = data_dir() / "gemini_profile"
    d.mkdir(parents=True, exist_ok=True)
    return d


def shots_dir() -> Path:
    d = data_dir() / "logs" / "gemini_screens"
    d.mkdir(parents=True, exist_ok=True)
    return d


def load_selectors() -> dict:
    return json.loads((config_dir() / "gemini_selectors.json").read_text(encoding="utf-8"))


def build_prompt(duration: float) -> tuple[str, str, str]:
    tag = uuid.uuid4().hex[:8]
    start, end = f"<<<JSON_START_{tag}>>>", f"<<<JSON_END_{tag}>>>"
    tpl = (config_dir() / "prompts" / "gemini_analysis.txt").read_text(encoding="utf-8")
    return tpl.format(duration=f"{duration:.1f}", marker_start=start, marker_end=end), start, end


# ---------------- profile lock handling (pure parts unit-tested) ----------------
# Same gemini_profile ko ek waqt mein sirf EK Chrome khol sakta hai. Settings > 'Gemini login' wali window khuli
# reh jaye (ya band hone ke baad Chrome process latka rahe) to Playwright ka launch_persistent_context
# "Opening in existing browser session ... profile is already in use" de kar fail hota hai.
# Ilaaj: (1) har launch --remote-debugging-port=0 ke saath, taake Chrome profile mein DevToolsActivePort likhe;
# profile busy ho to usi khuli window se CDP par jud jao (naya tab). (2) Na jud sako to SIRF wo Chrome processes
# band karo jin ki command line mein yehi gemini_profile folder hai (user ka apna Chrome kabhi nahi), stale lock
# files hatao, aur ek dafa dobara launch karo.
_IN_USE_MARKERS = ("existing browser session", "already in use", "processsingleton", "profile appears to be in use",
                   "user data directory is already")
_LOCK_FILES = ("SingletonLock", "SingletonCookie", "SingletonSocket", "lockfile")
_BROWSER_EXES = ("chrome.exe", "msedge.exe", "chromium.exe", "chrome", "chromium", "msedge", "chrome-headless-shell.exe",
                 "headless_shell.exe")


def is_profile_in_use(err) -> bool:
    t = str(err).lower()
    return any(m in t for m in _IN_USE_MARKERS)


def _norm(p) -> str:
    return str(p).replace("/", "\\").rstrip("\\").lower()


def pids_for_profile(procs: list[tuple[int, str, str]], profile) -> list[int]:
    """procs = [(pid, exe name, command line)]. Sirf browser processes jin ki command line mein ISI profile ka
    --user-data-dir ho. Doosre Chrome profiles (user ka roz wala Chrome) kabhi match nahi hote."""
    want = _norm(profile)
    out = []
    for pid, name, cmd in procs:
        if (name or "").lower() not in _BROWSER_EXES or not cmd:
            continue
        c = cmd.replace("/", "\\").lower()
        for m in re.finditer(r"--user-data-dir=", c):
            rest, quoted = c[m.end():], m.start() > 0 and c[m.start() - 1] == '"'
            if rest.startswith('"'):                      # --user-data-dir="C:\x y\p"
                got = rest[1:].split('"', 1)[0]
            elif quoted:                                  # "--user-data-dir=C:\x y\p"
                got = rest.split('"', 1)[0]
            else:
                got = rest.split(None, 1)[0] if rest.strip() else ""
            if got.rstrip("\\") == want:
                out.append(int(pid))
                break
    return out


def _list_processes() -> list[tuple[int, str, str]]:
    if sys.platform == "win32":
        ps = ("Get-CimInstance Win32_Process -Filter \"Name='chrome.exe' or Name='msedge.exe' or Name='chromium.exe' "
              "or Name='chrome-headless-shell.exe' or Name='headless_shell.exe'\" | "
              "ForEach-Object { \"$($_.ProcessId)`t$($_.Name)`t$($_.CommandLine)\" }")
        r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps], capture_output=True,
                           text=True, encoding="utf-8", errors="replace", timeout=30,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        rows = []
        for line in r.stdout.splitlines():
            parts = line.split("\t", 2)
            if len(parts) == 3 and parts[0].strip().isdigit():
                rows.append((int(parts[0]), parts[1].strip(), parts[2]))
        return rows
    r = subprocess.run(["ps", "-eo", "pid=,comm=,args="], capture_output=True, text=True, timeout=15)
    rows = []
    for line in r.stdout.splitlines():
        parts = line.split(None, 2)
        if len(parts) == 3 and parts[0].isdigit():
            rows.append((int(parts[0]), os.path.basename(parts[1]), parts[2]))
    return rows


def close_profile_browsers(profile=None, log: Log | None = None) -> int:
    """App ke apne Gemini Chrome (is profile wale) band karo + stale lock files hatao. Kitne process band hue."""
    profile = Path(profile or profile_dir())
    try:
        pids = pids_for_profile(_list_processes(), profile)
    except Exception as e:
        pids = []
        log and log(f"Gemini: browser processes list nahi hui ({type(e).__name__})")
    for pid in pids:
        try:
            if sys.platform == "win32":
                subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True, timeout=20,
                               creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            else:
                os.kill(pid, 9)
        except Exception:
            pass
    if pids:
        log and log(f"Gemini: purani Gemini browser window band ki ({len(pids)} process)")
        time.sleep(2.0)
    clear_stale_locks(profile)
    return len(pids)


def clear_stale_locks(profile=None) -> list[str]:
    profile = Path(profile or profile_dir())
    gone = []
    for n in _LOCK_FILES + ("DevToolsActivePort",):
        f = profile / n
        try:
            if f.exists() or f.is_symlink():
                f.unlink()
                gone.append(n)
        except Exception:
            pass                       # zinda Chrome ne pakra hua hai: theek, launch phir batayega
    return gone


def devtools_port(profile=None) -> int | None:
    f = Path(profile or profile_dir()) / "DevToolsActivePort"
    try:
        line = f.read_text(encoding="utf-8", errors="ignore").splitlines()[0].strip()
        port = int(line)
        return port if 0 < port < 65536 else None
    except Exception:
        return None


class _Session:
    """Ek Gemini browser session: ya to humne khud launch kiya (owned) ya pehle se khuli Gemini window se CDP par
    jude (attached; us window ko band nahi karte, sirf apna tab)."""

    def __init__(self, ctx, page, browser=None):
        self.ctx, self.page, self.browser = ctx, page, browser
        self.attached = browser is not None
        self.navigated = False            # attach ne page pehle hi Gemini par khol diya

    @property
    def pages(self):
        return self.ctx.pages

    def close(self):
        try:
            if self.attached:
                try:
                    if not self.page.is_closed():
                        self.page.close()
                finally:
                    self.browser.close()          # CDP: sirf disconnect, window khuli rehti hai
            else:
                self.ctx.close()
        except Exception:
            pass


# ---------------- parsing (pure, unit-tested) ----------------
def extract_json(text: str, start: str, end: str) -> dict:
    body = None
    if start in text and end in text:
        body = text.split(start, 1)[1].split(end, 1)[0]
    if body is None:
        # Gemini sometimes drops the markers; take the largest {...} block
        m = re.findall(r"\{[\s\S]*\}", text)
        if not m:
            raise GeminiError("parse", "Jawab mein JSON nahi mila")
        body = max(m, key=len)
    body = body.replace(start, "").replace(end, "")
    body = re.sub(r"```(?:json)?", "", body).strip()
    body = re.sub(r",\s*([}\]])", r"\1", body)            # trailing commas
    try:
        return json.loads(body)
    except json.JSONDecodeError as e:
        raise GeminiError("parse", f"JSON tuta hua hai: {e}")


def _num(v) -> float:
    try:
        return float(re.findall(r"[\d.]+", str(v))[0]) if v not in (None, "") else 0.0
    except Exception:
        return 0.0


_KEY_RE = re.compile(r"^\s*([A-Ga-g])\s*([#♯b♭]?)\s*(maj(?:or)?|min(?:or)?|m)?\b", re.I)
_FLATS = {"Db": "C#", "Eb": "D#", "Gb": "F#", "Ab": "G#", "Bb": "A#"}


_MODE_MAJOR = ("mixolydian", "lydian", "ionian")
_MODE_MINOR = ("dorian", "phrygian", "aeolian", "locrian")


def _key(v) -> str:
    """'F# min', 'Bbm', 'a minor', 'B-flat minor', 'E♭ Mixolydian' -> 'F# minor', 'A# minor', 'A minor', 'A# minor',
    'D# major' (analysis.py wala format). Modes: mixolydian/lydian = major, dorian/phrygian/aeolian = minor."""
    t = str(v or "").strip()
    t = re.sub(r"\s*-?\s*flat\b", "b", t, flags=re.I)
    t = re.sub(r"\s*-?\s*sharp\b", "#", t, flags=re.I)
    low = t.lower()
    mode_word = ""
    if any(w in low for w in _MODE_MAJOR):
        mode_word = "major"
    elif any(w in low for w in _MODE_MINOR):
        mode_word = "minor"
    m = _KEY_RE.match(t)
    if not m:
        return ""
    note = m.group(1).upper() + m.group(2).replace("♯", "#").replace("♭", "b")
    note = _FLATS.get(note, note)
    q = (m.group(3) or "").lower()
    if q:
        mode = "minor" if q.startswith("min") or q == "m" else "major"
    else:
        mode = mode_word or "major"
    return f"{note} {mode}"


def _cut(text: str, n: int) -> str:
    """n characters tak, lekin lafz ke beech se nahi (comma ya space par)."""
    text = " ".join(str(text or "").split())
    if len(text) <= n:
        return text
    cut = text[:n]
    i = max(cut.rfind(","), cut.rfind(" "))
    return cut[:i].strip(" ,") if i > 0 else cut


def _conf(v) -> str:
    """'high' / 'medium' / 'low'. ChatGPT likhta hai 'very high', 'medium-high', 'high for tonic, medium for mode':
    pehla pehchana hua lafz lo; 'medium-high' = medium (ehtiyat)."""
    v = str(v or "").strip().lower()
    if v in ("high", "medium", "low"):
        return v
    if v.startswith("very high") or v.startswith("very-high"):
        return "high"
    m = re.search(r"\b(high|medium|low)\b", v)
    return m.group(1) if m else ""


def _ts(v) -> str:
    m = re.search(r"(\d{1,2})\s*/\s*(\d{1,2})", str(v or ""))
    return f"{int(m.group(1))}/{int(m.group(2))}" if m else ""


def _structure(items, duration: float) -> list[dict]:
    out = []
    for it in items or []:
        try:
            s, e = max(0.0, float(it["start"])), min(duration, float(it["end"]))
        except Exception:
            continue
        sec = " ".join(str(it.get("section", "")).split()).lower()[:20]
        if e - s >= 0.5 and sec:
            out.append({"start": round(s, 1), "end": round(e, 1), "section": sec})
    return sorted(out, key=lambda x: x["start"])[:20]


def _tags(v) -> str:
    """List ya string -> 'a, b, c' (khali aur duplicate hata kar)."""
    items = v if isinstance(v, list) else re.split(r"[,;\n]+", str(v or ""))
    out, seen = [], set()
    for t in items:
        t = " ".join(str(t).split()).strip(" .")
        if t and t.lower() not in seen:
            seen.add(t.lower())
            out.append(t)
    return ", ".join(out)


def validate(data: dict, duration: float) -> dict:
    def clean(items, need_type=False):
        out = []
        for it in items or []:
            try:
                s, e = float(it["start"]), float(it["end"])
            except Exception:
                continue
            s, e = max(0.0, s), min(duration, e)
            if e - s >= 0.3:
                d = {"start": round(s, 2), "end": round(e, 2)}
                if "has_singing" in it:
                    d["has_singing"] = bool(it["has_singing"])
                if need_type:
                    d["type"] = str(it.get("type", "sfx"))
                out.append(d)
        return sorted(out, key=lambda x: x["start"])

    if not isinstance(data, dict) or "music_segments" not in data:
        raise GeminiError("validation", "music_segments field missing")
    raw_music = data.get("music_segments") or []
    if any(float(m.get("start", 0)) > duration + 2 for m in raw_music if isinstance(m, dict)):
        raise GeminiError("validation", "Timestamps video ki length se bahar hain")
    res = {
        "music_segments": clean(raw_music),
        "speech_segments": clean(data.get("speech_segments")),
        "sfx": clean(data.get("sfx"), need_type=True),
        "genre": str(data.get("genre", ""))[:80],
        "mood": str(data.get("mood", ""))[:80],
        "energy": str(data.get("energy", ""))[:20],
        "instruments": [str(x) for x in (data.get("instruments") or []) if str(x).strip()][:8],
        "bpm_estimate": _num(data.get("bpm_estimate")),
        "is_rap_song": bool(data.get("is_rap_song", False)),
        "suno_style": " ".join(str(data.get("suno_style", "")).split())[:950],
        "suno_negative_tags": " ".join(str(data.get("suno_negative_tags", "")).split())[:300],
        "title": " ".join(str(data.get("title", "")).split())[:60],
        "subgenre": " ".join(str(data.get("subgenre", "")).split())[:60],
        "key_estimate": _key(data.get("key_estimate")),
        "tempo_feel": _cut(_tags(data.get("tempo_feel")), 80),
        "ace_tags": _tags(data.get("ace_tags"))[:600],
        "bpm_confidence": _conf(data.get("bpm_confidence")),
        "key_confidence": _conf(data.get("key_confidence")),
        "time_signature": _ts(data.get("time_signature")),
        "song_structure": _structure(data.get("song_structure"), duration),
    }
    if "has_lyrics" in data:
        has_lyrics = bool(data.get("has_lyrics"))
    else:   # purana jawab: singing/rap flags se andaza
        has_lyrics = res["is_rap_song"] or any(m.get("has_singing") for m in res["music_segments"])
    lyrics = str(data.get("lyrics") or "").replace("\r", "").strip()
    lyrics = "\n".join(l.rstrip() for l in lyrics.split("\n"))[:4800]
    vg = str(data.get("vocal_gender") or "").strip().lower()[:1]
    res.update({
        "has_lyrics": has_lyrics,
        "lyrics": lyrics if has_lyrics else "",
        "vocal_gender": vg if vg in ("m", "f") else "",
        "suno_vocal_style": " ".join(str(data.get("suno_vocal_style", "")).split())[:950] if has_lyrics else "",
        "vocal_style": _tags(data.get("vocal_style"))[:200] if has_lyrics else "",
        "language": " ".join(str(data.get("language") or "").split())[:30] if has_lyrics else "",
    })
    return res


def classify_text(text: str, sel: dict) -> str | None:
    low = text.lower()
    if any(p.lower() in low for p in sel.get("quota_phrases", [])) and len(text) < 600:
        return "quota"
    if any(p.lower() in low for p in sel.get("error_phrases", [])) and "{" not in text:
        return "service"
    return None


# ---------------- browser ----------------
class GeminiWeb:
    def __init__(self, channel: str = "chrome", headless: bool = False, timeout_s: int = 240, log: Log | None = None,
                 thinking: str = "high"):
        self.thinking = (thinking or "off").lower()
        self.guest = False
        self.model_used = ""              # picker mein jo model chuna gaya (log/report ke liye)
        self.thinking_available = True    # free account par 'Thinking level' option hota hi nahi
        self.channel = None if channel in ("", "chromium") else channel
        self.headless = headless
        self.timeout_s = timeout_s
        self.log = log or (lambda m: None)
        self.sel = load_selectors()

    def _launch_raw(self, pw, headless: bool):
        return pw.chromium.launch_persistent_context(
            user_data_dir=str(profile_dir()), channel=self.channel, headless=headless,
            args=["--disable-blink-features=AutomationControlled", "--start-maximized",
                  "--remote-debugging-port=0"],          # DevToolsActivePort: doosra kaam isi window se jud sake
            no_viewport=True, ignore_default_args=["--enable-automation"],
        )

    def _attach(self, pw) -> _Session | None:
        """Khuli Gemini window (jo --remote-debugging-port ke saath khuli thi) mein naya tab. Tab ko Gemini tak
        le ja kar check karte hain: jo window kisi atke hue Playwright ke paas ho us ke naye tab load hi nahi hote
        (target 'debugger ka intezar' mein ruka rehta hai), aise mein None -> caller window band karke khud kholta hai."""
        port = devtools_port()
        if not port:
            return None
        try:
            browser = pw.chromium.connect_over_cdp(f"http://127.0.0.1:{port}", timeout=8000)
        except Exception:
            return None
        page = None
        try:
            ctx = browser.contexts[0] if browser.contexts else browser.new_context()
            page = ctx.new_page()
            page.goto(self.sel["url"], wait_until="domcontentloaded", timeout=25000)
        except Exception as e:
            self.log(f"Gemini: khuli window se jud nahi sake ({type(e).__name__})")
            for fn in ((lambda: page.close()) if page is not None else None, browser.close):
                try:
                    fn and fn()
                except Exception:
                    pass
            return None
        self.log("Gemini: browser pehle se khula tha (Gemini login window), usi mein naya tab khol kar kaam ho raha hai")
        sess = _Session(ctx, page, browser)
        sess.navigated = True
        return sess

    def _open(self, pw, headless: bool, attach: bool = True) -> _Session:
        """Profile busy ho to: khuli Gemini window se jud jao -> warna sirf apni Gemini Chrome band karke dobara.
        Har nakaami GeminiError (busy / browser) ban kar nikalti hai, chhoti saaf line ke saath."""
        last = None
        for attempt in (1, 2):
            try:
                ctx = self._launch_raw(pw, headless)
                page = ctx.pages[0] if ctx.pages else ctx.new_page()
                return _Session(ctx, page)
            except Exception as e:
                last = e
                if not is_profile_in_use(e):
                    raise GeminiError("browser", browser_error_hint(e)) from e
            if attach:
                sess = self._attach(pw)
                if sess is not None:
                    return sess
            if attempt == 1:
                self.log("Gemini: profile kisi aur Gemini browser window ke paas hai; usay band karke dobara khol rahe hain")
                close_profile_browsers(log=self.log)
        raise GeminiError("busy", "Gemini browser pehle se khula hai (profile busy). Gemini/Chrome ki 'Google Gemini' "
                                  "window band karo, phir Retry dabao.") from last

    # backwards compat (scratch scripts)
    def _launch(self, pw, headless: bool):
        return self._open(pw, headless).ctx

    # one-time login: visible browser, user signs in, then closes the window
    def login_interactive(self) -> None:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as pw:
            sess = self._open(pw, headless=False)
            ctx, page = sess.ctx, sess.page
            if not sess.navigated:
                page.goto(self.sel["url"])
            try:
                page.bring_to_front()
            except Exception:
                pass
            self.log("Browser khul gaya. Google account se login karo, phir browser window band kar do.")
            try:
                # window band hone par kabhi kabhi chrome process chalta rehta hai (profile lock), isliye
                # apne page ke band hone par bhi ruk jao
                # page.wait_for_timeout (time.sleep NAHI): Playwright ke events chalte rahen. Warna jab analysis is
                # khuli window mein naya tab kholta hai to wo tab kabhi load nahi hota (Playwright ka intezar).
                while ctx.pages and not page.is_closed():
                    try:
                        page.wait_for_timeout(1000)
                    except Exception:
                        break
            finally:
                sess.close()
        if not sess.attached:
            # Chrome kabhi kabhi window band hone ke baad bhi chalta rehta hai -> agla analysis "profile in use".
            time.sleep(1.5)
            close_profile_browsers(log=self.log)

    def check_session(self) -> bool:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as pw:
            sess = self._open(pw, headless=True)
            try:
                page = sess.page
                if not sess.navigated:
                    page.goto(self.sel["url"], wait_until="domcontentloaded", timeout=45000)
                page.wait_for_timeout(3000)
                return not self._logged_out(page) and self._first(page, "prompt_input", 8000) is not None
            finally:
                sess.close()

    def _logged_out(self, page) -> bool:
        if "accounts.google.com" in page.url:
            return True
        for s in self.sel["login_markers"]:
            try:
                if page.locator(s).first.is_visible(timeout=500):
                    return True
            except Exception:
                pass
        return False

    def _guest(self, page) -> bool:
        """Gemini bina login ke bhi chalta hai (guest), lekin kamzor model ke saath. Sirf warning ke liye."""
        for s in self.sel.get("guest_markers", []):
            try:
                if page.locator(s).first.is_visible(timeout=500):
                    return True
            except Exception:
                pass
        return False

    def _first(self, page, key: str, timeout_ms: int = 10000):
        deadline = time.time() + timeout_ms / 1000
        while time.time() < deadline:
            for s in self.sel[key]:
                try:
                    loc = page.locator(s).first
                    if loc.count() and loc.is_visible():
                        return loc
                except Exception:
                    pass
            page.wait_for_timeout(300)
        return None

    def _any_visible(self, page, key: str) -> bool:
        for s in self.sel[key]:
            try:
                loc = page.locator(s)
                if loc.count() and loc.first.is_visible():
                    return True
            except Exception:
                pass
        return False

    def _responses(self, page) -> list[str]:
        for s in self.sel["response_blocks"]:
            try:
                loc = page.locator(s)
                n = loc.count()
                if n:
                    return [loc.nth(i).inner_text() for i in range(n)]
            except Exception:
                pass
        return []

    def _shot(self, page, name: str) -> str:
        p = shots_dir() / f"{time.strftime('%Y%m%d_%H%M%S')}_{name}.png"
        try:
            page.screenshot(path=str(p), full_page=True)
            (p.with_suffix(".html")).write_text(page.content(), encoding="utf-8")
        except Exception:
            return ""
        return str(p)

    def analyze(self, video: Path, duration: float, followup_on_parse_error: bool = True) -> dict:
        from playwright.sync_api import sync_playwright
        prompt, m_start, m_end = build_prompt(duration)
        with sync_playwright() as pw:
            sess = self._open(pw, headless=self.headless)
            page = sess.page
            try:
                if not sess.navigated:
                    page.goto(self.sel["url"], wait_until="domcontentloaded", timeout=60000)
                page.wait_for_timeout(2500)
                if self._logged_out(page):
                    raise GeminiError("session", "Gemini mein login nahi hai", self._shot(page, "session"))
                box = self._first(page, "prompt_input", 20000)
                if box is None:
                    raise GeminiError("ui", "Prompt box nahi mila", self._shot(page, "no_input"))
                self.guest = self._guest(page)
                if self.guest:
                    self.log("Gemini: WARNING sign-in nahi hai (guest mode, sirf 'Auto' model, thinking level nahi). "
                             "BPM/key kam accurate honge. Settings > 'Gemini login' se sign in karo.")

                if not self.guest:                         # guest mode mein model/thinking menu hota hi nahi
                    self._set_model(page)
                    self._set_thinking(page)
                self.log("Gemini: video upload ho rahi hai")
                self._upload(page, video)
                if (not self.guest and self.thinking in self._LEVEL_TEXT and self.thinking_available
                        and not self._verify_level(page, self.thinking)):
                    self.log("Gemini: upload ke baad level reset hua, dobara set kar rahe hain")
                    self._set_thinking(page)

                before = len(self._responses(page))
                box = self._first(page, "prompt_input", 10000) or box
                box.click()
                page.keyboard.insert_text(prompt)
                page.wait_for_timeout(500)
                send = self._first(page, "send_button", 5000)
                if send is not None and send.is_enabled():
                    send.click()
                else:
                    page.keyboard.press("Enter")
                self.log("Gemini: jawab ka intezar")
                text = self._wait_answer(page, before)

                cat = classify_text(text, self.sel)
                if cat:
                    raise GeminiError(cat, text[:200], self._shot(page, cat))
                try:
                    return validate(extract_json(text, m_start, m_end), duration)
                except GeminiError as e:
                    if e.category != "parse" or not followup_on_parse_error:
                        raise
                    self.log("Gemini: JSON sahi nahi aaya, dobara maang rahe hain")
                    before = len(self._responses(page))
                    box = self._first(page, "prompt_input", 10000)
                    box.click()
                    page.keyboard.insert_text(f"Reply again with ONLY valid JSON between {m_start} and {m_end}. No other text.")
                    page.keyboard.press("Enter")
                    text = self._wait_answer(page, before)
                    return validate(extract_json(text, m_start, m_end), duration)
            except GeminiError:
                raise
            except Exception as e:  # playwright timeouts etc.
                if "has been closed" in str(e):
                    raise GeminiError("ui", "Gemini browser window analysis ke beech band ho gayi") from e
                raise GeminiError("ui", f"{type(e).__name__}: {short_playwright(e)}", self._shot(page, "exception")) from e
            finally:
                sess.close()

    # ---------------- model / thinking level ----------------
    # Asli Gemini DOM (browser se check kiya, Nov 2026): picker = button[data-test-id='bard-mode-menu-button']
    # (aria-label "Open mode picker, currently ..."), items = <gem-menu-item role="menuitem">,
    # selected item par class "selected"/"active" hoti hai, aria-checked NAHI hota. Menu cdk overlay
    # ke bahar bhi ho sakta hai, isliye poore page par visible items JS se dhoondte hain aur
    # asli mouse se coordinates par click karte hain.
    _LEVEL_TEXT = {"high": ("High", "Extra thorough"), "medium": ("Medium", "Balanced depth"),
                   "low": ("Low", "Quick and efficient")}

    _MENU_JS = r"""
    () => {
      const sel = "gem-menu-item, [role='menuitem'], [role='menuitemradio'], [role='menuitemcheckbox'], [role='option'], .mat-mdc-menu-item";
      const out = []; const seen = new Set();
      for (const el of document.querySelectorAll(sel)) {
        let top = el;  // nested matches (button inside gem-menu-item) ko ek hi gino
        while (top.parentElement && top.parentElement.closest(sel)) top = top.parentElement.closest(sel);
        if (seen.has(top)) continue; seen.add(top);
        const r = top.getBoundingClientRect(); const cs = getComputedStyle(top);
        if (r.width < 4 || r.height < 4 || cs.visibility === 'hidden' || cs.display === 'none' || +cs.opacity === 0) continue;
        const txt = (top.innerText || top.textContent || '').replace(/\s+/g, ' ').trim();
        const cls = (top.className && top.className.baseVal !== undefined) ? top.className.baseVal : (top.className || '');
        const html = top.outerHTML.toLowerCase();
        const selected = top.getAttribute('aria-checked') === 'true' || top.getAttribute('aria-selected') === 'true'
          || /\b(selected|active|is-selected|mat-mdc-menu-item-highlighted-checked)\b/.test(cls)
          || !!top.querySelector("[aria-checked='true'], .selected-icon, mat-icon[fonticon='check'], mat-icon[data-mat-icon-name='check']")
          || /<mat-icon[^>]*>\s*check\s*</.test(html);
        const disabled = top.getAttribute('aria-disabled') === 'true' || top.hasAttribute('disabled') || /\bdisabled\b/.test(cls);
        const mode = top.getAttribute('data-mode-id') || '';
        const locked = /^upsell/i.test(mode) || !!top.querySelector("mat-icon[fonticon='lock'], mat-icon[data-mat-icon-name='lock']");
        const sub = top.getAttribute('aria-haspopup') === 'true' || top.getAttribute('aria-haspopup') === 'menu'
          || /submenu|chevron_right|arrow_right/.test(html);
        out.push({text: txt, x: r.x + r.width / 2, y: r.y + r.height / 2, selected, disabled, sub, locked, mode, cls: String(cls).slice(0, 80)});
      }
      return out;
    }"""

    def _visible(self, loc) -> bool:
        try:
            return loc.count() > 0 and loc.first.is_visible()
        except Exception:
            return False

    def _find_picker(self, page):
        """Prompt box ke saath wala 'Gemini Auto ⌄' button."""
        for sel in self.sel.get("mode_picker_button", []):
            loc = page.locator(sel)
            try:
                for i in range(loc.count() - 1, -1, -1):
                    if loc.nth(i).is_visible():
                        return loc.nth(i)
            except Exception:
                continue
        pat = re.compile(r"^\s*(Gemini|Fast|Flash|Pro|Thinking|Auto)\b", re.I)
        try:
            h = (page.viewport_size or {}).get("height") or page.evaluate("window.innerHeight") or 800
            cand = page.get_by_role("button").filter(has_text=pat)
            best = None
            for i in range(min(cand.count(), 20)):
                el = cand.nth(i)
                if not el.is_visible():
                    continue
                box = el.bounding_box() or {}
                txt = (el.inner_text() or "").strip()
                low = box.get("y", 0) > h * 0.35
                mode = bool(re.search(r"Auto|Pro|Flash|Thinking|Fast|\d", txt, re.I))
                score = low * 2 + mode
                if best is None or score > best[0]:
                    best = (score, el)
            if best and best[0] > 0:
                return best[1]
        except Exception:
            pass
        return None

    def _menu_items(self, page) -> list[dict]:
        try:
            return page.evaluate(self._MENU_JS) or []
        except Exception:
            return []

    @staticmethod
    def _match(item: dict, words: tuple[str, ...]) -> bool:
        t = item.get("text", "")
        return any(re.search(rf"(^|\b){re.escape(w)}\b", t, re.I) for w in words)

    def _items_str(self, items: list[dict]) -> str:
        return " | ".join(f"{i['text'][:40]}{' [x]' if i.get('selected') else ''}{' [lock]' if i.get('locked') else ''}"
                          for i in items) or "(koi item nahi)"

    def _open_picker(self, page) -> bool:
        picker = self._find_picker(page)
        if picker is None:
            return False
        try:
            picker.scroll_into_view_if_needed(timeout=3000)
        except Exception:
            pass
        lbl = ""
        try:
            lbl = (picker.get_attribute("aria-label") or picker.inner_text() or "").strip()
        except Exception:
            pass
        self.log(f"Gemini: picker mila ('{lbl[:60]}'), khol rahe hain")
        for _ in range(2):
            picker.click()
            for _ in range(10):
                page.wait_for_timeout(250)
                if self._menu_items(page):
                    return True
        return False

    def _close_menus(self, page) -> None:
        for _ in range(3):
            if not self._menu_items(page):
                return
            page.keyboard.press("Escape")
            page.wait_for_timeout(300)

    def _level_items(self, page, lvl: str) -> list[dict]:
        words = self._LEVEL_TEXT[lvl]
        return [i for i in self._menu_items(page) if self._match(i, words) and not self._match(i, ("Thinking level",))]

    def _open_thinking_sub(self, page) -> bool:
        """'Thinking level' par hover (submenu khulta hai). Na khule to click. Click toggle bhi kar sakta hai, isliye har step ke baad check."""
        items = self._menu_items(page)
        trig = [i for i in items if self._match(i, ("Thinking level",))] or \
               [i for i in items if self._match(i, ("Thinking",)) and i.get("sub")]
        if not trig:
            return False
        t = trig[0]
        page.mouse.move(t["x"] - 30, t["y"])
        page.mouse.move(t["x"], t["y"], steps=5)
        for step in ("hover", "click", "hover", "click"):
            if step == "click":
                page.mouse.click(t["x"], t["y"])
            for _ in range(8):
                page.wait_for_timeout(200)
                if any(self._match(i, ("High", "Medium", "Low", "Extra thorough")) and not self._match(i, ("Thinking level",))
                       for i in self._menu_items(page)):
                    return True
            if step == "hover":
                page.mouse.move(t["x"] + 20, t["y"], steps=3)
        page.keyboard.press("ArrowRight")  # keyboard se submenu
        page.wait_for_timeout(600)
        return any(self._match(i, ("High", "Extra thorough")) and not self._match(i, ("Thinking level",))
                   for i in self._menu_items(page))

    def _dump_menu(self, page, tag: str) -> str:
        shot = self._shot(page, f"thinking_{tag}")
        try:
            html = page.evaluate("""() => Array.from(document.querySelectorAll(
                ".cdk-overlay-container, [role='menu'], gem-menu, mat-menu, .mat-mdc-menu-panel, button[data-test-id='bard-mode-menu-button']"))
                .map(e => e.outerHTML).join('\\n<!-- ---- -->\\n')""") or ""
            html = f"<!-- items: {self._items_str(self._menu_items(page))} -->\n" + html
            if shot:
                Path(shot).with_name(Path(shot).stem + "_menu.html").write_text(html, encoding="utf-8")
        except Exception:
            pass
        return shot

    def _model_rank(self, item: dict) -> int:
        """model_preference list mein jitna upar, utna behtar (0 = best). List mein na ho to bohat neeche."""
        for n, word in enumerate(self.sel.get("model_preference", [])):
            if self._match(item, (word,)):
                return n
        return 999

    def _set_model(self, page) -> str:
        """Picker mein sab se behtar UNLOCKED model chuno (gemini_selectors.json -> model_preference).
        Lock wale (upsell / paid) items par kabhi click nahi karte, warna 'Upgrade' popup aata hai."""
        try:
            self._close_menus(page)
            if not self._open_picker(page):
                self.log("Gemini: model picker nahi khula, jo model hai wahi chalega")
                return ""
            items = [i for i in self._menu_items(page) if i.get("text")]
            self.log(f"Gemini models: {self._items_str(items)}")
            usable = [i for i in items if not i.get("locked") and not i.get("disabled")
                      and not self._match(i, ("Thinking level",)) and not i.get("sub")]
            if not usable:
                return ""
            best = min(usable, key=self._model_rank)
            cur = next((i for i in usable if i.get("selected")), None)
            if cur is not None and self._model_rank(cur) <= self._model_rank(best):
                best = cur
            name = best["text"][:40]
            locked = [i["text"][:25] for i in items if i.get("locked")]
            if best.get("selected"):
                self.log(f"Gemini: model = {name} (pehle se chuna hua)"
                         + (f"; locked (paid plan): {', '.join(locked)}" if locked else ""))
            else:
                page.mouse.move(best["x"] - 10, best["y"], steps=4)
                page.mouse.click(best["x"], best["y"])
                page.wait_for_timeout(800)
                self.log(f"Gemini: model = {name} chuna" + (f"; locked (paid plan): {', '.join(locked)}" if locked else ""))
            self.model_used = name
            return name
        except Exception as e:
            self.log(f"Gemini: model chunne mein error ({type(e).__name__}: {str(e)[:100]})")
            return ""
        finally:
            try:
                self._close_menus(page)
            except Exception:
                pass

    def _set_thinking(self, page) -> bool:
        """'Gemini Auto' -> 'Thinking level' -> 'High'. Har step log hota hai; fail ho to screenshot + menu HTML."""
        lvl = self.thinking
        if lvl not in self._LEVEL_TEXT:
            return True
        for attempt in (1, 2):
            try:
                self._close_menus(page)
                if not self._open_picker(page):
                    shot = self._dump_menu(page, "no_picker")
                    self.log(f"Gemini: model picker nahi khula, try {attempt}/2 (screenshot: {shot})")
                    continue
                items = self._menu_items(page)
                self.log(f"Gemini menu: {self._items_str(items)}")
                if not any(self._match(i, ("Thinking level", "Thinking")) for i in items):
                    self.thinking_available = False
                    self.log("Gemini: is account/model par 'Thinking level' option nahi hai (free plan) - skip")
                    return False
                if not self._open_thinking_sub(page):
                    shot = self._dump_menu(page, "no_thinking_item")
                    self.log(f"Gemini: 'Thinking level' submenu nahi khula, try {attempt}/2 (screenshot: {shot})")
                    continue
                lv = self._level_items(page, lvl)
                self.log(f"Gemini submenu: {self._items_str(self._menu_items(page))}")
                if not lv:
                    shot = self._dump_menu(page, "no_level")
                    self.log(f"Gemini: '{lvl}' option nahi mila, try {attempt}/2 (screenshot: {shot})")
                    continue
                target = lv[-1]
                if target.get("selected"):
                    self.log(f"Gemini: thinking level pehle se {lvl} hai")
                    self._close_menus(page)
                    return True
                page.mouse.move(target["x"] - 10, target["y"], steps=4)
                page.wait_for_timeout(150)
                page.mouse.click(target["x"], target["y"])
                page.wait_for_timeout(700)
                self._close_menus(page)
                ok = self._verify_level(page, lvl)
                self.log(f"Gemini: thinking level = {lvl}" + (" (verify ho gaya)" if ok else " (click hua, tick verify nahi hua)"))
                if ok:
                    return True
            except Exception as e:
                self.log(f"Gemini: thinking level error ({type(e).__name__}: {str(e)[:100]}), try {attempt}/2")
            finally:
                try:
                    self._close_menus(page)
                except Exception:
                    pass
        self._dump_menu(page, "failed")
        return False

    def _verify_level(self, page, lvl: str) -> bool:
        """Menu dobara khol kar dekho ke tick (class selected/active ya check icon) sahi level par hai."""
        try:
            self._close_menus(page)
            if not self._open_picker(page):
                return False
            if not self._open_thinking_sub(page):
                return False
            lv = self._level_items(page, lvl)
            ok = any(i.get("selected") for i in lv)
            if not ok:
                others = [i for i in self._menu_items(page) if i.get("selected")]
                self.log(f"Gemini verify: tick yahan hai -> {self._items_str(others)}")
            return ok
        except Exception:
            return False
        finally:
            try:
                self._close_menus(page)
            except Exception:
                pass

    def test_thinking(self) -> str:
        """Settings ka 'Thinking test' button: browser khol kar level set karo aur result batao."""
        from playwright.sync_api import sync_playwright
        with sync_playwright() as pw:
            sess = self._open(pw, headless=False)
            try:
                page = sess.page
                if not sess.navigated:
                    page.goto(self.sel["url"], wait_until="domcontentloaded", timeout=60000)
                page.wait_for_timeout(3000)
                if self._logged_out(page):
                    return "Gemini mein login nahi hai"
                self._first(page, "prompt_input", 20000)
                lines: list[str] = []
                orig = self.log
                self.log = lambda m: (lines.append(m), orig(m))
                try:
                    model = self._set_model(page)
                    ok = self._set_thinking(page)
                finally:
                    self.log = orig
                ver = self._verify_level(page, self.thinking) if ok else False
                page.wait_for_timeout(1500)
                detail = "\n".join(lines[-6:])
                head = f"Model: {model or '(picker nahi mila)'}\n"
                if self._guest(page):
                    return head + "Guest mode (sign-in nahi): sirf 'Auto', thinking level nahi.\n\n" + detail
                if not self.thinking_available:
                    return (head + "Is Google account par 'Thinking level' option nahi hai (free plan; Neon/Carbon "
                            "jaise models lock hain). Best available model use hoga, thinking skip.\n\n" + detail)
                if self.thinking not in self._LEVEL_TEXT:
                    return head + f"Thinking level '{self.thinking}' (off) - kuch set nahi kiya.\n\n" + detail
                if ok and ver:
                    return head + f"Thinking level '{self.thinking}' set aur verify ho gaya\n\n{detail}"
                if ok:
                    return head + f"'{self.thinking}' par click ho gaya, lekin tick verify nahi hua.\n\n{detail}"
                return head + f"Set nahi hua. Ye text + screenshots folder ki thinking_*.png aur _menu.html bhejo.\n\n{detail}"
            finally:
                sess.close()

    def _upload(self, page, video: Path) -> None:
        done = False
        menu = self._first(page, "upload_menu_button", 8000)
        if menu is not None:
            try:
                menu.click()
                page.wait_for_timeout(800)
                item = self._first(page, "upload_files_item", 5000)
                if item is not None:
                    with page.expect_file_chooser(timeout=10000) as fc:
                        item.click()
                    fc.value.set_files(str(video))
                    done = True
            except Exception:
                done = False
        if not done:
            inputs = page.locator("input[type='file']")
            if inputs.count():
                inputs.first.set_input_files(str(video))
                done = True
        if not done:
            raise GeminiError("ui", "Upload button nahi mila", self._shot(page, "no_upload"))
        # wait for the file chip, then for the spinner to go away
        if self._first(page, "uploaded_file_chip", 30000) is None:
            raise GeminiError("ui", "Upload ke baad file preview nahi dikha", self._shot(page, "no_chip"))
        deadline = time.time() + self.timeout_s
        page.wait_for_timeout(1500)
        while self._any_visible(page, "upload_in_progress"):
            if time.time() > deadline:
                raise GeminiError("ui", "Upload time out", self._shot(page, "upload_timeout"))
            page.wait_for_timeout(1000)
        page.wait_for_timeout(1500)

    def _wait_answer(self, page, before: int) -> str:
        deadline = time.time() + self.timeout_s
        while len(self._responses(page)) <= before:
            if self._logged_out(page):
                raise GeminiError("session", "Beech mein logout ho gaya", self._shot(page, "session"))
            if time.time() > deadline:
                raise GeminiError("service", "Gemini ne jawab nahi diya (timeout)", self._shot(page, "no_answer"))
            page.wait_for_timeout(1000)
        last, stable_since = "", time.time()
        while True:
            texts = self._responses(page)
            cur = texts[-1] if texts else ""
            generating = self._any_visible(page, "stop_button")
            if cur != last:
                last, stable_since = cur, time.time()
            elif not generating and cur.strip() and time.time() - stable_since >= 3:
                return cur
            if time.time() > deadline:
                if cur.strip():
                    return cur
                raise GeminiError("service", "Jawab adhoora reh gaya (timeout)", self._shot(page, "timeout"))
            page.wait_for_timeout(700)


def short_playwright(e) -> str:
    """Playwright ka lamba message (Browser logs / Call log ke saath) -> pehli kaam ki line."""
    t = str(e).strip()
    for cut in ("\nBrowser logs:", "\nCall log:", "\n=====", "\n<launching>"):
        if cut in t:
            t = t.split(cut, 1)[0]
    t = t.splitlines()[0] if t else t
    return t[:200]


def browser_error_hint(e) -> str:
    t = str(e).lower()
    if "executable doesn't exist" in t or "is not found at" in t or "chromium distribution" in t:
        return ("Gemini ke liye browser nahi mila. Chrome install karo, ya Settings > Browser mein "
                "'Playwright Chromium' chuno (phir 'playwright install chromium').")
    if "has been closed" in t:
        return "Gemini browser khulte hi band ho gaya. Saari 'Google Gemini' windows band karke Retry dabao."
    return "Gemini browser nahi khula: " + short_playwright(e)


def polite_delay(min_s: int, max_s: int) -> float:
    return random.uniform(min_s, max(min_s, max_s))
