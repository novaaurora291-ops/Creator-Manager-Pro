"""The user's own Instagram session cookies for Auto Import.

Saved together with the WebView2 preview session (Settings > Platform Accounts > Instagram > Save), but kept
separately: encrypted with Windows DPAPI in the app settings, never logged, never written to the repo.
`instagram_session.py` (WebView2) is not modified; its cookie parser is reused read-only.
"""

import json

from app import gemini_config
from app.instagram_session import CookieFormatError, _allowed_instagram_domain, _parse_cookies

SETTINGS_KEY = "instagram/http_cookies_dpapi"
REQUIRED = "sessionid"

_memory_cookies: list[dict] | None = None  # non-Windows fallback, never persisted


def parse_session_cookies(raw: str) -> list[dict]:
    """Instagram cookies from JSON / Netscape / 'a=b; c=d' text. Raises CookieFormatError without a sessionid."""
    cookies = {}
    for entry in _parse_cookies(raw):
        name = str(entry.get("name") or "").strip()
        value = str(entry.get("value") or "").strip()
        domain = str(entry.get("domain") or "")
        if not name or not value or (domain and not _allowed_instagram_domain(domain)):
            continue
        cookies[name] = value
    if REQUIRED not in cookies:
        raise CookieFormatError("These cookies have no Instagram 'sessionid' (sign in to instagram.com, then export again).")
    return [{"name": name, "value": value} for name, value in cookies.items()]


def save_cookies(raw: str) -> int:
    global _memory_cookies
    cookies = parse_session_cookies(raw)
    text = json.dumps(cookies)
    if gemini_config.can_persist_key():
        settings = gemini_config._settings()
        settings.setValue(SETTINGS_KEY, gemini_config.protect_text(text))
        settings.sync()
        _memory_cookies = None
    else:
        _memory_cookies = cookies
    return len(cookies)


def load_cookies() -> list[dict]:
    if _memory_cookies:
        return list(_memory_cookies)
    stored = gemini_config._settings().value(SETTINGS_KEY, "", type=str)
    text = gemini_config.unprotect_text(stored)
    try:
        cookies = json.loads(text) if text else []
    except ValueError:
        return []
    return [cookie for cookie in cookies if isinstance(cookie, dict) and cookie.get("name") and cookie.get("value")]


def has_session() -> bool:
    return any(cookie["name"] == REQUIRED for cookie in load_cookies())


def clear() -> None:
    global _memory_cookies
    _memory_cookies = None
    settings = gemini_config._settings()
    settings.remove(SETTINGS_KEY)
    settings.sync()
