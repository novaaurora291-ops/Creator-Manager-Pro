"""Shared Playwright helpers (Instagram Auto Import with the user's session, Gemini Web Chat).

Playwright drives a browser already installed on Windows, so no extra browser download is needed.
- Instagram Auto Import: Microsoft Edge first, then Google Chrome (`find_browser`).
- Gemini Web Chat: Google Chrome ONLY (`find_chrome` / `require_chrome`), never Edge or other Chromium forks. Everything here is optional: when Playwright or a browser is missing, callers get a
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


def _registry_chrome_paths() -> list[str]:
    """Chrome's App Paths registration. Other Chromium browsers (e.g. Cent Browser) also register "chrome.exe",
    so only paths inside a Google\\Chrome\\Application folder are accepted."""
    if sys.platform != "win32":
        return []
    import winreg

    found = []
    for hive in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
        try:
            with winreg.OpenKey(hive, r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\chrome.exe") as key:
                value = str(winreg.QueryValue(key, None) or "").strip('"')
        except OSError:
            continue
        if value and r"google\chrome\application" in value.lower():
            found.append(value)
    return found


def find_chrome() -> str:
    """Path of the installed Google Chrome, or "" when it is not installed. Never returns Edge or a Chromium fork."""
    if sys.platform != "win32":
        return ""
    for path in (*CHROME_PATHS, *_local_chrome_paths(), *_registry_chrome_paths()):
        if path and Path(path).is_file():
            return path
    return ""


CHROME_MISSING = (
    "Google Chrome is not installed on this PC. Gemini Web Chat needs Google Chrome — install it from "
    "https://www.google.com/chrome/ and try again (Microsoft Edge is not used for Gemini). Or switch to API mode."
)


def chrome_status() -> tuple[bool, str]:
    """(ready, message) for Gemini Web Chat."""
    if not playwright_installed():
        return False, "Playwright is not installed. Run RUN_APP.bat once (it installs requirements) or: pip install playwright"
    if not find_chrome():
        return False, CHROME_MISSING
    return True, "Google Chrome"


def require_chrome() -> str:
    ready, message = chrome_status()
    if not ready:
        raise BrowserUnavailable(message)
    return find_chrome()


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
