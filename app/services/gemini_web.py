"""Gemini Web Chat mode: creator analysis through the owner's own gemini.google.com chat.

How it stays safe and permitted:
- Google Chrome ONLY (never Edge or another Chromium browser). Sign-in happens in a normal Chrome window started
  WITHOUT automation, using a dedicated profile folder that belongs to this app
  (`<app data>/gemini_chrome_profile`). The owner types their own Google login there; the app never sees or
  stores the password. The personal Chrome profile and Edge are never touched. If Chrome is missing, a clear
  error is shown — there is no Edge fallback.
- Analysis and Test Connection run Playwright on that same Chrome profile (headless): it opens gemini.google.com, types the prompt into the
  chat box like a person would, and reads the reply. No captcha solving, no security bypass, no cookie copying.
- Session expiry is detected (no signed-in Google account on the page) and reported so the owner can Re-login.
- The profile folder lives in the app data directory (never in the repo). Logout deletes it.
"""

import shutil
import subprocess
import threading
import time
from pathlib import Path

from app import gemini_config
from app.services.browser_runtime import BrowserUnavailable, require_chrome

GEMINI_URL = "https://gemini.google.com/app"
_ACCOUNT_SELECTOR = 'a[aria-label^="Google Account"], a[href*="SignOutOptions"]'
_SIGN_IN_SELECTOR = 'a[href*="ServiceLogin"], a[aria-label="Sign in"], button:has-text("Sign in")'
_EDITOR_SELECTOR = 'rich-textarea div[contenteditable="true"], div.ql-editor[contenteditable="true"], div[contenteditable="true"][role="textbox"]'
_RESPONSE_SELECTOR = "model-response"
_RESPONSE_TEXT_SELECTOR = "message-content, .markdown"
_STOP_SELECTOR = 'button[aria-label*="Stop"]'

_lock = threading.Lock()
_login_process: subprocess.Popen | None = None


class GeminiWebError(RuntimeError):
    def __init__(self, message: str, kind: str = "error"):
        super().__init__(message)
        self.kind = kind  # expired | busy | unavailable | timeout | error


def profile_dir() -> Path:
    from app.storage.creator_store import data_dir

    return data_dir() / "gemini_chrome_profile"


def _remove_legacy_profile() -> None:
    """v1.3.0 created `gemini_web_profile` (possibly with Edge). It is app-owned; drop it so only Chrome is used."""
    from app.storage.creator_store import data_dir

    legacy = data_dir() / "gemini_web_profile"
    if legacy.exists():
        shutil.rmtree(legacy, ignore_errors=True)


def _chrome() -> str:
    try:
        return require_chrome()
    except BrowserUnavailable as error:
        raise GeminiWebError(str(error), "unavailable") from error


def has_profile() -> bool:
    path = profile_dir()
    return path.exists() and any(path.iterdir())


def _profile_locked() -> bool:
    """Chromium keeps <profile>/lockfile open while a browser uses the profile."""
    lock = profile_dir() / "lockfile"
    if not lock.exists():
        return False
    try:
        with open(lock, "a"):
            return False
    except OSError:
        return True


def login_window_open() -> bool:
    if _login_process is None:
        return False
    return _login_process.poll() is None or _profile_locked()


def open_login_window() -> subprocess.Popen:
    """Plain browser window (no automation) on the app's own profile. The owner signs in manually, then closes it."""
    global _login_process
    if login_window_open():
        return _login_process
    executable = _chrome()
    _remove_legacy_profile()
    path = profile_dir()
    path.mkdir(parents=True, exist_ok=True)
    # --user-data-dir makes this a separate Chrome instance: own window, own cookies, independent of personal Chrome.
    _login_process = subprocess.Popen(
        [executable, f"--user-data-dir={path}", "--no-first-run", "--no-default-browser-check", "--new-window", GEMINI_URL]
    )
    return _login_process


def wait_for_login_window(poll: float = 1.0, timeout: float = 30 * 60) -> None:
    """Blocks until the sign-in window is closed (run off the GUI thread)."""
    started = time.monotonic()
    while login_window_open() and time.monotonic() - started < timeout:
        time.sleep(poll)
    time.sleep(1.5)  # let the browser release the profile lock


def _launch(playwright, headless: bool = True):
    executable = _chrome()
    if login_window_open() or _profile_locked():
        raise GeminiWebError("Close the Gemini sign-in window first, then try again.", "busy")
    profile = profile_dir()
    profile.mkdir(parents=True, exist_ok=True)
    try:
        return playwright.chromium.launch_persistent_context(
            str(profile), executable_path=executable, headless=headless, locale="en-US", viewport={"width": 1280, "height": 900}
        )
    except Exception as error:  # profile locked by another window, browser missing, ...
        first = str(error).splitlines()[0][:160]
        raise GeminiWebError(f"Could not start the Gemini browser profile ({first}). Close other Gemini windows and retry.", "busy") from error


def _clean_account(label: str) -> str:
    """'Google Account: NAME\n(email), Google membership' -> 'NAME (email)'."""
    text = " ".join(label.replace("Google Account:", "").split())
    return text.split(", Google")[0].strip()


def _account_on_page(page, timeout_ms: int = 15000) -> tuple[bool, str]:
    """(signed_in, account label) once the page shows either the Google account button or a Sign in link."""
    waited = 0
    while waited < timeout_ms:
        account = page.locator(_ACCOUNT_SELECTOR).first
        if account.count():
            label = account.get_attribute("aria-label") or ""
            return True, _clean_account(label)
        if page.locator(_SIGN_IN_SELECTOR).first.count():
            return False, ""
        page.wait_for_timeout(500)
        waited += 500
    return False, ""


def check_session(headless: bool = True) -> tuple[bool, str]:
    """Opens Gemini with the app profile and reports (signed_in, account). Saves the result in settings."""
    _chrome()
    from playwright.sync_api import sync_playwright

    if not _lock.acquire(timeout=1):
        raise GeminiWebError("Gemini Web Chat is busy with another request.", "busy")
    try:
        with sync_playwright() as playwright:
            context = _launch(playwright, headless)
            try:
                page = context.pages[0] if context.pages else context.new_page()
                page.goto(GEMINI_URL, wait_until="domcontentloaded", timeout=45000)
                signed_in, account = _account_on_page(page)
            finally:
                context.close()
    finally:
        _lock.release()
    gemini_config.set_web_signed_in(signed_in, account)
    return signed_in, account


def _last_response_text(page) -> str:
    responses = page.locator(_RESPONSE_SELECTOR)
    count = responses.count()
    if not count:
        return ""
    body = responses.nth(count - 1).locator(_RESPONSE_TEXT_SELECTOR).first
    return (body.inner_text() if body.count() else responses.nth(count - 1).inner_text()).strip()


def ask(prompt: str, timeout: float = 150.0, headless: bool = True, require_sign_in: bool = True) -> str:
    """Sends one prompt in a fresh Gemini chat and returns the reply text. Blocking — run off the GUI thread."""
    _chrome()
    from playwright.sync_api import Error as PlaywrightError
    from playwright.sync_api import sync_playwright

    if not _lock.acquire(timeout=5):
        raise GeminiWebError("Gemini Web Chat is busy with another request.", "busy")
    try:
        with sync_playwright() as playwright:
            context = _launch(playwright, headless)
            try:
                page = context.pages[0] if context.pages else context.new_page()
                page.goto(GEMINI_URL, wait_until="domcontentloaded", timeout=45000)
                signed_in, account = _account_on_page(page)
                if require_sign_in and not signed_in:
                    gemini_config.set_web_signed_in(False)
                    raise GeminiWebError("Gemini Web Chat session expired — Re-login in Settings > Platform Accounts > Gemini AI.", "expired")
                editor = page.locator(_EDITOR_SELECTOR).first
                editor.wait_for(state="visible", timeout=20000)
                before = page.locator(_RESPONSE_SELECTOR).count()
                editor.click()
                page.keyboard.insert_text(prompt)
                page.wait_for_timeout(400)
                page.keyboard.press("Enter")
                deadline = time.monotonic() + timeout
                while page.locator(_RESPONSE_SELECTOR).count() <= before:
                    if time.monotonic() > deadline:
                        raise GeminiWebError("Gemini didn't answer in time. Try Reanalyze.", "timeout")
                    page.wait_for_timeout(500)
                last, stable_since = "", time.monotonic()
                while time.monotonic() < deadline:
                    page.wait_for_timeout(700)
                    text = _last_response_text(page)
                    generating = page.locator(_STOP_SELECTOR).first.count() > 0
                    if text != last:
                        last, stable_since = text, time.monotonic()
                    elif text and not generating and time.monotonic() - stable_since > 2.5:
                        break
                else:
                    raise GeminiWebError("Gemini didn't finish answering in time. Try Reanalyze.", "timeout")
                if signed_in:
                    gemini_config.set_web_signed_in(True, account)
                return last
            except PlaywrightError as error:
                raise GeminiWebError(f"Gemini page error: {str(error).splitlines()[0][:160]}", "error") from error
            finally:
                context.close()
    finally:
        _lock.release()


def logout() -> None:
    """Signs the app out of Gemini Web Chat by deleting its private browser profile (personal browser untouched)."""
    global _login_process
    if login_window_open():
        _login_process.terminate()
        try:
            _login_process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            _login_process.kill()
        time.sleep(1.5)
    _login_process = None
    with _lock:
        shutil.rmtree(profile_dir(), ignore_errors=True)
        _remove_legacy_profile()
    gemini_config.set_web_signed_in(False)
