"""v1.49.0 Caption pipeline step 3 "Gemini" (free, watches the video) + the Gemini Login row of the Caption card.

Ported from the read-only Clipro clone (``modules/caption_gemini_web.py`` + ``modules/gemini_core.py``): a fresh
Gemini chat gets the downloaded video (a small 360/480/720p copy when ffmpeg is there, the original otherwise), the
caption prompt plus Clipro's ``CAPTION_START_<id> ... CAPTION_END_<id>`` marker rule, and the marked line of the
reply is the caption. Selectors, marker parsing, reply waiting and Gemini error texts are Clipro's.

Browser: CMP's OWN Gemini profile (``app.services.gemini_web``: Google Chrome with ``<data dir>\\gemini_chrome_profile``,
the same sign-in as Settings > Platform Accounts > Gemini AI Web Chat). Clipro's own CDP browser, focus guard and
crash-recovery watchdogs are NOT ported (CMP runs one headless Playwright context per caption, one at a time via
``gemini_web._lock``); a crashed / timed-out try is retried in a new chat (Advanced > Retry if Failed).

Never logs or stores cookies; the account name / e-mail shown in the card come from the page's account button.
"""

from __future__ import annotations

import hashlib
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time
from pathlib import Path

GEMINI_URL = "https://gemini.google.com/app"
MARK_START, MARK_END = "CAPTION_START", "CAPTION_END"

# Gemini changes its website often. If a step fails, update the selectors here (Clipro SEL).
SEL = {
    "editor": ['rich-textarea div.ql-editor[contenteditable="true"]', 'div.ql-editor[contenteditable="true"]',
               'div[contenteditable="true"][role="textbox"]', "textarea"],
    "upload_menu": ['button[aria-label*="upload file menu" i]', 'button[aria-label*="Add files" i]',
                    'button[aria-label*="Open upload" i]', 'button[aria-label*="upload" i]',
                    'button[aria-label*="Add" i]'],
    "upload_item": ['[data-test-id="local-images-files-uploader-button"]',
                    '[data-test-id*="local" i][data-test-id*="upload" i]',
                    '[role="menuitem"]:has-text("Upload files")', 'button:has-text("Upload files")',
                    '[role="menuitem"]:has-text("Upload")', 'button:has-text("Upload")'],
    "agree": ['button:has-text("Agree")', 'button:has-text("I agree")', 'button:has-text("Got it")',
              'button:has-text("Not now")', 'button:has-text("No thanks")'],
    "send": ['button[aria-label*="Send message" i]', "button.send-button", 'button[aria-label*="Send" i]'],
    "stop": ['button[aria-label*="Stop" i]'],
    "response_box": ["model-response"],
    "response": ["model-response message-content", "message-content", ".model-response-text", "model-response"],
}
CHAT_AREAS = ("user-query, model-response, message-content, .conversation-container, .query-content, "
              ".file-preview-container")
SKIP_CHAT_KEYS = {"upload_menu", "send", "stop", "agree"}
DONE_SEL = ["message-actions", '[data-test-id="copy-button"]', 'button[aria-label="Copy" i]',
            'button[aria-label="Copy response" i]', 'button[aria-label*="Good response" i]',
            'button[aria-label*="Redo" i]']
GEMINI_ERRORS = ("could not be opened", "couldn't be opened", "unable to open", "something went wrong",
                 "i can't help", "i cannot help", "couldn't process", "could not process", "unable to process",
                 "can't process", "try again later", "i'm not able to", "i am not able to", "file couldn't",
                 "upload failed", "isn't supported", "not supported", "encountered an error",
                 "encountering an error", "having a hard time", "something else instead", "could you try again",
                 "can i try something else")
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")


class Cancelled(RuntimeError):
    pass


class LoginRequired(RuntimeError):
    pass


# ---------------------------------------------------------------- pure helpers (Clipro, unit-tested)
def video_id(path: str) -> str:
    """Short unique ID per video (hash of size + first/last 1 MB)."""
    digest = hashlib.sha1()
    size = os.path.getsize(path)
    digest.update(str(size).encode())
    with open(path, "rb") as handle:
        digest.update(handle.read(1 << 20))
        if size > (2 << 20):
            handle.seek(-(1 << 20), os.SEEK_END)
            digest.update(handle.read(1 << 20))
    return "V" + digest.hexdigest()[:8].upper()


def marker_rule(vid: str) -> str:
    return (f"\n\nThis video's ID is: {vid}\n"
            "IMPORTANT: Write whatever you like, but ALSO give the final caption (title + emojis + hashtags) "
            "on ONE line in exactly this format, with the ID:\n"
            f"{MARK_START}_{vid} final caption here {MARK_END}_{vid}")


def find_marked(text: str, vid: str | None = None) -> str:
    if vid:
        pattern = rf"{MARK_START}_{vid}\s*[:\-]?\s*(.+?)\s*{MARK_END}_{vid}"
    else:
        pattern = rf"{MARK_START}(?:_V[0-9A-F]{{8}})?\s*[:\-]?\s*(.+?)\s*{MARK_END}(?:_V[0-9A-F]{{8}})?"
    found = re.findall(pattern, text or "", re.S)
    if not found:   # START without END: the rest of that line
        start = rf"{MARK_START}_{vid}" if vid else rf"{MARK_START}(?:_V[0-9A-F]{{8}})?"
        found = [re.sub(rf"\s*{MARK_END}\S*.*$", "", x) for x in re.findall(start + r"\s*[:\-]?\s*([^\n]+)", text or "")]
    if found:
        caption = " ".join(found[-1].split())
        caption = re.sub(rf"(?:{MARK_START}|{MARK_END})(?:_V[0-9A-F]{{8}})?\s*[:\-]?", " ", caption).strip()
        caption = caption.replace("**", "").replace("`", "").strip().strip('"').strip("'").strip()
        if caption and "final caption here" not in caption.lower():
            return caption
    return ""


def find_marked_complete(text: str, vid: str) -> str:
    if not text or not vid or f"{MARK_END}_{vid}" not in text:
        return ""
    if not re.search(rf"{MARK_START}_{vid}\s*[:\-]?\s*(.+?)\s*{MARK_END}_{vid}", text, re.S):
        return ""
    return find_marked(text, vid)


_INTRO = re.compile(r"^(here is|here's|here are|sure|okay|ok|certainly)\b", re.I)
_HEAD = re.compile(r"(title|caption|heading)", re.I)


def _strip_md(line: str) -> str:
    line = re.sub(r"^(?:[#>]+\s+|[*\-\u2022]\s+|\d+[.)]\s+)", "", line.strip())
    return line.replace("**", "").replace("__", "").replace("`", "").strip().strip('"').strip("'").strip()


def clean_caption(text: str, vid: str | None = None) -> str:
    text = (text or "").strip()
    if not text:
        return ""
    caption = (find_marked(text, vid) if vid else "") or find_marked(text)
    if caption:
        return caption
    lines = [line for line in (x.strip() for x in text.splitlines()) if line]
    for index, line in enumerate(lines[:-1]):
        if _HEAD.search(line) and len(line) < 80:
            following = _strip_md(lines[index + 1])
            if following and not following.endswith(":"):
                if index + 2 < len(lines):
                    words = lines[index + 2].split()
                    if words and all(w.startswith("#") and len(w) > 1 for w in words):
                        following += " " + " ".join(words)
                return following
    for line in lines:
        cleaned = _strip_md(line)
        if cleaned and not cleaned.endswith(":") and not _INTRO.match(cleaned):
            return cleaned
    return _strip_md(lines[0])


def is_gemini_error(text: str, vid: str = "") -> bool:
    low = (text or "").lower()
    return not find_marked(text, vid or None) and any(x in low for x in GEMINI_ERRORS)


def parse_account_label(label: str) -> tuple[str, str]:
    """'Google Account: Aziz Tech\\n(me@gmail.com)' -> ('Aziz Tech', 'me@gmail.com')."""
    text = " ".join(str(label or "").replace("Google Account:", "").split())
    text = text.split(", Google")[0].strip()
    match = _EMAIL.search(text)
    email = match.group(0) if match else ""
    name = _EMAIL.sub("", text).replace("()", "").strip(" ()|,") if email else text
    return name, email


# ---------------------------------------------------------------- ffmpeg upload copy (Clipro compress_video)
def ffmpeg_candidates() -> list[str]:
    """v1.56.1 (fresh install had no ffmpeg): ffmpeg on PATH, the imageio-ffmpeg binary (requirements), CMP's own
    ``<data dir>/tools/ffmpeg.exe``, then Clipro's ``%LOCALAPPDATA%\\Clipro\\bin\\ffmpeg.exe``."""
    found: list[str] = []
    on_path = shutil.which("ffmpeg")
    if on_path:
        found.append(on_path)
    try:
        import imageio_ffmpeg  # type: ignore

        found.append(imageio_ffmpeg.get_ffmpeg_exe())
    except Exception:  # noqa: BLE001 - not installed / no binary for this platform
        pass
    try:
        from app.storage.creator_store import data_dir

        found.append(str(data_dir() / "tools" / "ffmpeg.exe"))
    except Exception:  # noqa: BLE001
        pass
    local = os.environ.get("LOCALAPPDATA", "")
    if local:
        found.append(os.path.join(local, "Clipro", "bin", "ffmpeg.exe"))
    return found


def ffmpeg_exe() -> str:
    for path in ffmpeg_candidates():
        if path and os.path.isfile(path):
            return path
    return ""


def scale_filter(height: int) -> str:
    """Short side = height (portrait 480p = 480x854), aspect kept, never upscaled, even sizes."""
    h = int(height)
    return (f"scale='if(gt(iw,ih),-2,min({h},iw))':'if(gt(iw,ih),min({h},ih),-2)'")


def compress_video(src: str, height: int, fps: int = 24, cancel=None) -> str:
    """A small temporary copy for the upload (the original is never touched). Returns its path; raises on failure."""
    ffmpeg = ffmpeg_exe()
    if not ffmpeg:
        raise RuntimeError("ffmpeg not found")
    handle, name = tempfile.mkstemp(prefix="cmp_gemini_", suffix=".mp4")
    os.close(handle)
    command = [ffmpeg, "-y", "-loglevel", "error", "-i", src, "-vf", scale_filter(height), "-r", str(fps),
               "-c:v", "libx264", "-preset", "veryfast", "-crf", "30", "-c:a", "aac", "-b:a", "64k", "-ac", "1",
               "-movflags", "+faststart", name]
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    ok = False
    try:
        process = subprocess.Popen(command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=flags)
        try:
            while process.poll() is None:
                if cancel is not None and cancel():
                    raise Cancelled("stopped")
                time.sleep(0.1)
        finally:
            if process.poll() is None:
                process.kill()
                process.wait(5)
        if process.returncode != 0 or not os.path.getsize(name):
            raise RuntimeError("compression failed")
        ok = True
        return name
    finally:
        if not ok:
            _remove(name)


def _remove(path: str) -> None:
    try:
        os.remove(path)
    except OSError:
        pass


# ---------------------------------------------------------------- page helpers (Clipro)
def _wait(seconds: float, cancel=None) -> None:
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if cancel is not None and cancel():
            raise Cancelled("stopped")
        time.sleep(min(0.1, max(0.0, end - time.monotonic())))


def _in_chat_history(element) -> bool:
    try:
        return bool(element.evaluate(f"e => !!e.closest({CHAT_AREAS!r})"))
    except Exception:  # noqa: BLE001
        return False


def first_visible(page, key: str, timeout: float = 0, cancel=None):
    end = time.monotonic() + timeout
    while True:
        if cancel is not None and cancel():
            raise Cancelled("stopped")
        for selector in SEL[key]:
            try:
                locator = page.locator(selector)
                for index in range(min(locator.count(), 12)):
                    element = locator.nth(index)
                    if element.is_visible():
                        if key in SKIP_CHAT_KEYS and _in_chat_history(element):
                            continue
                        return element
            except Exception:  # noqa: BLE001
                pass
        if time.monotonic() >= end:
            return None
        _wait(0.5, cancel)


def last_response_text(page) -> tuple[str, int]:
    for selector in SEL["response"]:
        locator = page.locator(selector)
        count = locator.count()
        if count:
            try:
                return locator.nth(count - 1).inner_text().strip(), count
            except Exception:  # noqa: BLE001
                pass
    return "", 0


def all_response_texts(page) -> list[str]:
    for selector in SEL["response"]:
        locator = page.locator(selector)
        count = locator.count()
        if count:
            texts = []
            for index in range(count):
                try:
                    texts.append(locator.nth(index).inner_text())
                except Exception:  # noqa: BLE001
                    pass
            return texts
    return []


def _send_ready(button) -> bool:
    try:
        return button.is_enabled() and button.get_attribute("aria-disabled") != "true"
    except Exception:  # noqa: BLE001
        return False


def _click_agree(page) -> None:
    button = first_visible(page, "agree")
    if button is not None:
        try:
            button.click()
            time.sleep(1)
        except Exception:  # noqa: BLE001
            pass


def _close_viewer(page) -> None:
    for _ in range(2):
        try:
            page.keyboard.press("Escape")
        except Exception:  # noqa: BLE001
            pass
        time.sleep(0.4)


def upload_file(page, path: str, cancel=None) -> None:
    file_input = page.locator('input[type="file"]')
    if file_input.count():
        file_input.first.set_input_files(path)
        return
    menu = first_visible(page, "upload_menu", timeout=10, cancel=cancel)
    if menu is None:
        raise RuntimeError("Gemini upload button not found")
    menu.click()
    _wait(1, cancel)
    _click_agree(page)
    file_input = page.locator('input[type="file"]')
    if file_input.count():
        file_input.first.set_input_files(path)
        return
    item = first_visible(page, "upload_item", timeout=8, cancel=cancel)
    if item is None:
        raise RuntimeError("'Upload files' option not found in Gemini")
    with page.expect_file_chooser(timeout=10000) as chooser:
        item.click()
    chooser.value.set_files(path)


def _is_generating(page) -> bool:
    return first_visible(page, "stop") is not None


def _response_done(page) -> bool:
    try:
        boxes = page.locator(SEL["response_box"][0])
        count = boxes.count()
        if not count:
            return False
        box = boxes.nth(count - 1)
        return any(box.locator(sel).count() and box.locator(sel).first.is_visible() for sel in DONE_SEL)
    except Exception:  # noqa: BLE001
        return False


def wait_reply(page, vid: str, before: int, wait_min: int, cancel=None) -> str:
    """Clipro wait_reply: the reply after Send ('' when none). Ends when the marked caption is complete, or the
    reply stopped changing for 3 s while Gemini is not generating."""
    sent = time.monotonic()
    end = sent + max(1, int(wait_min)) * 60
    last, stable, started, resent = "", time.monotonic(), False, False
    while time.monotonic() < end:
        _wait(0.5 if started else 1.5, cancel)
        text, count = last_response_text(page)
        generating = _is_generating(page)
        if generating or count > before:
            started = True
        if not started:
            waited = time.monotonic() - sent
            if waited > 20 and not resent:          # Send had no effect -> once more
                resent = True
                _click_agree(page)
                button = first_visible(page, "send")
                try:
                    if button is not None and _send_ready(button):
                        button.click()
                    else:
                        page.keyboard.press("Enter")
                except Exception:  # noqa: BLE001
                    pass
            elif waited > 90:
                raise TimeoutError("Gemini is not responding: no answer started within 90 seconds")
            continue
        if count <= before or not text:
            continue
        changed = text != last
        if changed:
            last, stable = text, time.monotonic()
        if find_marked_complete(text, vid):
            if not generating or _response_done(page) or (not changed and time.monotonic() - stable >= 2.0):
                return text
            continue
        if find_marked(text, vid) and not generating:
            return text
        if not changed and not generating and time.monotonic() - stable > 3:
            break
    return last


# ---------------------------------------------------------------- one caption
def caption_video(path: str, prompt: str, quality: int = 480, wait_min: int = 3, cancel=None, log=None) -> dict:
    """Upload ``path`` to a new Gemini chat with ``prompt`` (+ the marker rule). Returns {'caption', 'raw',
    'seconds'}. Raises LoginRequired (not signed in), Cancelled, GeminiWebError (busy / unavailable) or
    RuntimeError / TimeoutError."""
    from app.services import gemini_web

    def say(text: str) -> None:
        if log is not None:
            log("Gemini: " + text)

    from app import gemini_config

    if not os.path.isfile(path):
        raise RuntimeError("video file not found")
    if not gemini_config.web_signed_in():          # Clipro: after a login error Gemini is skipped (no browser start)
        raise LoginRequired("Gemini is not logged in (Settings > Download > Caption > Login)")
    started = time.monotonic()
    vid = video_id(path)
    upload, temp = path, ""
    try:
        small = compress_video(path, quality, cancel=cancel)
        if os.path.getsize(small) < os.path.getsize(path):
            upload = temp = small
        else:
            _remove(small)
    except Cancelled:
        raise
    except Exception:  # noqa: BLE001 - no ffmpeg / failed: upload the original
        say("uploading the original video (no smaller copy)")
    full_prompt = prompt + marker_rule(vid)
    gemini_web._chrome()                                    # GeminiWebError("unavailable") without Chrome
    from playwright.sync_api import sync_playwright

    if not gemini_web._lock.acquire(timeout=600):
        raise gemini_web.GeminiWebError("Gemini is busy with another request.", "busy")
    try:
        with sync_playwright() as playwright:
            context = gemini_web._launch(playwright, True)
            try:
                page = context.pages[0] if context.pages else context.new_page()
                page.goto(GEMINI_URL, wait_until="domcontentloaded", timeout=60000)
                editor = first_visible(page, "editor", timeout=25, cancel=cancel)
                if editor is None or "accounts.google.com" in page.url:
                    gemini_config.set_web_signed_in(False)
                    raise LoginRequired("Gemini is not logged in (Settings > Download > Caption > Login)")
                _click_agree(page)
                _close_viewer(page)
                say("upload …")
                upload_file(page, upload, cancel=cancel)
                editor = first_visible(page, "editor", timeout=10, cancel=cancel)
                if editor is None:
                    _close_viewer(page)
                    editor = first_visible(page, "editor", timeout=10, cancel=cancel)
                if editor is None:
                    raise RuntimeError("Gemini text box not found")
                editor.click()
                page.keyboard.insert_text(full_prompt)
                deadline = time.monotonic() + 600
                while True:                                   # the Send button turns on when the upload is done
                    if time.monotonic() > deadline:
                        raise RuntimeError("upload did not finish within 10 minutes")
                    _click_agree(page)
                    send = first_visible(page, "send")
                    if send is not None and _send_ready(send):
                        break
                    _wait(1.5, cancel)
                _text, before = last_response_text(page)
                _wait(1, cancel)
                send.click()
                say("Gemini is writing …")
                last = wait_reply(page, vid, before, wait_min, cancel)
                if not last:
                    raise TimeoutError(f"Gemini did not respond within {wait_min} minutes")
                if is_gemini_error(last, vid):
                    raise RuntimeError("Gemini error: " + " ".join(last.split())[:150])
                caption = ""
                for text in reversed(all_response_texts(page)):
                    caption = find_marked(text, vid)
                    if caption:
                        break
                caption = caption or clean_caption(last, vid)
                if not caption:
                    raise RuntimeError("Gemini returned an empty response")
                return {"caption": caption, "raw": last, "seconds": round(time.monotonic() - started, 1)}
            finally:
                context.close()
    finally:
        gemini_web._lock.release()
        if temp:
            _remove(temp)


# ---------------------------------------------------------------- Gemini Login row
def avatar_path() -> Path:
    from app.storage.creator_store import data_dir

    return data_dir() / "gemini_account_avatar.png"


def saved_account() -> dict:
    """Last checked account (shown at start, re-checked with Refresh): {'name', 'email', 'avatar'} or {}."""
    from app.services import download_settings as ds

    from app import gemini_config

    if not gemini_config.web_signed_in():
        return {}
    name = str(ds._get("captions/gemini_account_name", "") or "")
    email = str(ds._get("captions/gemini_account_email", "") or "")
    if not (name or email):              # signed in from Settings > Platform Accounts > Gemini AI (Web Chat)
        name, email = parse_account_label(gemini_config.web_account())
    if not (name or email):
        return {}
    avatar = avatar_path()
    return {"name": name, "email": email, "avatar": str(avatar) if avatar.is_file() else ""}


def save_account(info: dict | None) -> None:
    from app.services import download_settings as ds

    info = info or {}
    ds._set("captions/gemini_account_name", str(info.get("name") or ""))
    ds._set("captions/gemini_account_email", str(info.get("email") or ""))
    if not info:
        try:
            avatar_path().unlink()
        except OSError:
            pass


_check_lock = threading.Lock()


def check_account() -> tuple[bool, dict]:
    """(signed_in, {'name', 'email', 'avatar'}) from CMP's Gemini profile (headless, blocking: run off the UI
    thread). Saves the result. Raises GeminiWebError (busy / no Chrome)."""
    from app.services import gemini_web
    from app import gemini_config

    gemini_web._chrome()
    from playwright.sync_api import sync_playwright

    if not gemini_web._lock.acquire(timeout=2):
        raise gemini_web.GeminiWebError("Gemini is busy with a caption. Try again in a moment.", "busy")
    try:
        with sync_playwright() as playwright:
            context = gemini_web._launch(playwright, True)
            try:
                page = context.pages[0] if context.pages else context.new_page()
                page.goto(GEMINI_URL, wait_until="domcontentloaded", timeout=45000)
                signed_in, label = gemini_web._account_on_page(page)
                info: dict = {}
                if signed_in:
                    name, email = parse_account_label(label)
                    info = {"name": name, "email": email, "avatar": ""}
                    try:                              # the account button's picture (no cookies are read)
                        src = page.locator('a[aria-label^="Google Account"] img').first.get_attribute("src") or ""
                        if src.startswith("https://"):
                            response = context.request.get(src, timeout=10000)
                            if response.ok:
                                target = avatar_path()
                                target.write_bytes(response.body())
                                info["avatar"] = str(target)
                    except Exception:  # noqa: BLE001 - initials are drawn instead
                        pass
            finally:
                context.close()
    finally:
        gemini_web._lock.release()
    gemini_config.set_web_signed_in(signed_in, label if signed_in else "")
    save_account(info if signed_in else None)
    return signed_in, info


def logout() -> None:
    """Signs CMP out of Gemini (deletes CMP's own Gemini browser profile; the personal browser is untouched)."""
    from app.services import gemini_web

    gemini_web.logout()
    save_account(None)
