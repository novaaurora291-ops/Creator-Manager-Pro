"""Shared Playwright helpers (Instagram Auto Import with the user's session, Gemini Web Chat).

Playwright drives the Microsoft Edge (or Google Chrome) already installed on Windows, so no extra browser
download is needed. Everything here is optional: when Playwright or a browser is missing, callers get a
clear BrowserUnavailable error and the UI falls back (manual entry / API mode).
"""

import os
import sys
from pathlib import Path

EDGE_PATHS = (
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
)
CHROME_PATHS = (
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
)


class BrowserUnavailable(RuntimeError):
    pass


def playwright_installed() -> bool:
    try:
        import playwright.sync_api  # noqa: F401
    except ImportError:
        return False
    return True


def _local_chrome_paths() -> list[str]:
    local = os.environ.get("LOCALAPPDATA", "")
    return [os.path.join(local, "Google", "Chrome", "Application", "chrome.exe")] if local else []


def find_browser() -> tuple[str, str]:
    """(playwright channel, executable path) of an installed Edge/Chrome, or ("", "") when none is found."""
    if sys.platform == "win32":
        for path in EDGE_PATHS:
            if Path(path).exists():
                return "msedge", path
        for path in (*CHROME_PATHS, *_local_chrome_paths()):
            if Path(path).exists():
                return "chrome", path
    return "", ""


def browser_status() -> tuple[bool, str]:
    """(ready, message) for showing in Settings."""
    if not playwright_installed():
        return False, "Playwright is not installed. Run RUN_APP.bat once (it installs requirements) or: pip install playwright"
    channel, _ = find_browser()
    if not channel:
        return False, "Microsoft Edge or Google Chrome was not found on this PC."
    return True, "Microsoft Edge" if channel == "msedge" else "Google Chrome"


def require_browser() -> tuple[str, str]:
    ready, message = browser_status()
    if not ready:
        raise BrowserUnavailable(message)
    return find_browser()
