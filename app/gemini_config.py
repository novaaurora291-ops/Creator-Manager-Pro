"""Gemini AI credentials and settings.

- The API key is encrypted with Windows DPAPI (per Windows user) before it is written to QSettings.
  On non-Windows machines the key is kept in memory only (never written to disk in plain text).
- The key is never logged or printed.
- `verify_api_key` makes one real HTTPS request to the Gemini API (list models) to prove the key works.
- AI analysis features must call `ai_analysis_ready()` before doing any work.
"""

import base64
import json
import os
import sys
import urllib.error
import urllib.request

from PySide6.QtCore import QDateTime, QSettings

GEMINI_MODELS_URL = "https://generativelanguage.googleapis.com/v1beta/models?pageSize=200"
GEMINI_API_KEY_PAGE = "https://aistudio.google.com/app/apikey"
DEFAULT_MODELS = ("gemini-2.5-flash", "gemini-2.5-pro", "gemini-2.5-flash-lite", "gemini-2.0-flash")
AUTO_MODEL = "Auto"

_memory_key: str | None = None  # non-Windows fallback, never persisted


def _settings() -> QSettings:
    override = os.environ.get("CMP_DATA_DIR")  # tests: keep settings away from the owner's registry
    if override:
        return QSettings(os.path.join(override, "settings.ini"), QSettings.Format.IniFormat)
    return QSettings("Creator Manager Pro", "Creator Manager Pro")


# ---------------------------------------------------------------- DPAPI (Windows)
def _dpapi(data: bytes, protect: bool) -> bytes:
    import ctypes
    from ctypes import wintypes

    class DATA_BLOB(ctypes.Structure):
        _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]

    buffer = ctypes.create_string_buffer(data, len(data))
    blob_in = DATA_BLOB(len(data), ctypes.cast(buffer, ctypes.POINTER(ctypes.c_char)))
    blob_out = DATA_BLOB()
    crypt32 = ctypes.windll.crypt32
    function = crypt32.CryptProtectData if protect else crypt32.CryptUnprotectData
    ok = function(ctypes.byref(blob_in), None, None, None, None, 0x1, ctypes.byref(blob_out))  # 0x1 = UI_FORBIDDEN
    if not ok:
        raise OSError("Windows could not protect/unprotect the API key.")
    try:
        return ctypes.string_at(blob_out.pbData, blob_out.cbData)
    finally:
        ctypes.windll.kernel32.LocalFree(blob_out.pbData)


def can_persist_key() -> bool:
    return sys.platform == "win32"


def protect_text(text: str) -> str:
    """Encrypt a secret for this Windows user (DPAPI) -> base64 text. Raises OSError off Windows."""
    if not can_persist_key():
        raise OSError("Secure storage is only available on Windows.")
    return base64.b64encode(_dpapi(text.encode("utf-8"), protect=True)).decode("ascii")


def unprotect_text(stored: str) -> str:
    if not stored or not can_persist_key():
        return ""
    try:
        return _dpapi(base64.b64decode(stored), protect=False).decode("utf-8")
    except (OSError, ValueError, UnicodeError):
        return ""


# ---------------------------------------------------------------- key storage
def looks_like_api_key(key: str) -> bool:
    key = key.strip()
    return 30 <= len(key) <= 200 and not any(character.isspace() for character in key)


def save_api_key(key: str) -> bool:
    """Store the key. Returns True when it was persisted (encrypted), False when kept in memory only."""
    global _memory_key
    key = key.strip()
    if can_persist_key():
        encrypted = _dpapi(key.encode("utf-8"), protect=True)
        settings = _settings()
        settings.setValue("gemini/api_key_dpapi", base64.b64encode(encrypted).decode("ascii"))
        settings.sync()
        _memory_key = None
        return True
    _memory_key = key
    return False


def load_api_key() -> str:
    if _memory_key:
        return _memory_key
    stored = _settings().value("gemini/api_key_dpapi", "", type=str)
    if not stored or not can_persist_key():
        return ""
    try:
        return _dpapi(base64.b64decode(stored), protect=False).decode("utf-8")
    except (OSError, ValueError, UnicodeError):
        return ""


def has_api_key() -> bool:
    return bool(load_api_key())


def clear_api_key() -> None:
    global _memory_key
    _memory_key = None
    settings = _settings()
    for name in ("gemini/api_key_dpapi", "gemini/verified", "gemini/verified_at", "gemini/analyze_profiles"):
        settings.remove(name)
    settings.sync()


# ---------------------------------------------------------------- preferences
def is_verified() -> bool:
    return has_api_key() and _settings().value("gemini/verified", False, type=bool)


def set_verified(verified: bool) -> None:
    settings = _settings()
    settings.setValue("gemini/verified", verified)
    settings.setValue("gemini/verified_at", QDateTime.currentDateTime().toString("dd MMM yyyy HH:mm") if verified else "")
    settings.sync()


def verified_at() -> str:
    return _settings().value("gemini/verified_at", "", type=str)


def selected_model() -> str:
    return _settings().value("gemini/model", AUTO_MODEL, type=str) or AUTO_MODEL


def set_selected_model(model: str) -> None:
    _settings().setValue("gemini/model", model or AUTO_MODEL)


def resolve_model(model: str | None = None) -> str:
    """Model id to call. 'Auto' maps to the fast default."""
    model = model or selected_model()
    return DEFAULT_MODELS[0] if model == AUTO_MODEL else model


def analyze_profiles_enabled() -> bool:
    return _settings().value("gemini/analyze_profiles", False, type=bool)


def set_analyze_profiles(enabled: bool) -> None:
    _settings().setValue("gemini/analyze_profiles", bool(enabled))


# ---------------------------------------------------------------- AI mode (API / Web Chat)
MODE_API = "api"
MODE_WEB = "web"
MODE_LABELS = {MODE_API: "Gemini API", MODE_WEB: "Gemini Web Chat"}


def preferred_mode() -> str:
    mode = _settings().value("gemini/mode", MODE_API, type=str)
    return mode if mode in MODE_LABELS else MODE_API


def set_preferred_mode(mode: str) -> None:
    settings = _settings()
    settings.setValue("gemini/mode", mode if mode in MODE_LABELS else MODE_API)
    settings.sync()


def web_signed_in() -> bool:
    """Last known Web Chat session state (set by Test Connection / analysis runs)."""
    return _settings().value("gemini/web_signed_in", False, type=bool)


def set_web_signed_in(signed_in: bool, account: str = "") -> None:
    settings = _settings()
    settings.setValue("gemini/web_signed_in", bool(signed_in))
    settings.setValue("gemini/web_checked_at", QDateTime.currentDateTime().toString("dd MMM yyyy HH:mm"))
    if account or not signed_in:
        settings.setValue("gemini/web_account", account if signed_in else "")
    settings.sync()


def web_checked_at() -> str:
    return _settings().value("gemini/web_checked_at", "", type=str)


def web_account() -> str:
    return _settings().value("gemini/web_account", "", type=str)


def mode_ready(mode: str | None = None) -> bool:
    mode = mode or preferred_mode()
    return is_verified() if mode == MODE_API else web_signed_in()


def backend_ready() -> bool:
    """True when the user's preferred AI mode is connected (verified key / signed-in Web Chat session)."""
    return mode_ready(preferred_mode())


def backend_label() -> str:
    mode = preferred_mode()
    return f"Gemini API · {resolve_model()}" if mode == MODE_API else "Gemini Web Chat"


def not_ready_message() -> str:
    if preferred_mode() == MODE_WEB:
        return "Gemini Web Chat isn't signed in — open Settings > Platform Accounts > Gemini AI and Sign in."
    return "Gemini API isn't connected — add and verify your API key in Settings > Platform Accounts."


def ai_analysis_ready() -> bool:
    """True only when the preferred mode is connected AND the user enabled creator-profile analysis."""
    return backend_ready() and analyze_profiles_enabled()


# ---------------------------------------------------------------- verification
def parse_models_response(payload: dict) -> list[str]:
    models = []
    for entry in payload.get("models", []) if isinstance(payload, dict) else []:
        if not isinstance(entry, dict):
            continue
        methods = entry.get("supportedGenerationMethods") or []
        name = str(entry.get("name", ""))
        if "generateContent" in methods and name.startswith("models/gemini"):
            models.append(name.removeprefix("models/"))
    return sorted(set(models))


def verify_api_key(key: str, timeout: float = 12.0) -> tuple[bool, str, list[str]]:
    """One real request to the Gemini API. Returns (ok, message, models). Blocking — run off the GUI thread."""
    key = key.strip()
    if not looks_like_api_key(key):
        return False, "This doesn't look like a Gemini API key.", []
    request = urllib.request.Request(GEMINI_MODELS_URL, headers={"x-goog-api-key": key, "Accept": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as error:
        if error.code in (400, 401, 403):
            return False, "Google rejected this API key (invalid, restricted or disabled).", []
        if error.code == 429:
            return False, "Gemini quota exceeded for this key. Try again later.", []
        return False, f"Gemini API returned HTTP {error.code}.", []
    except (urllib.error.URLError, TimeoutError, OSError):
        return False, "Could not reach the Gemini API. Check your internet connection.", []
    except (ValueError, UnicodeError):
        return False, "Unexpected response from the Gemini API.", []
    models = parse_models_response(payload)
    if not models:
        return False, "The key works but no Gemini text models are available for it.", []
    return True, f"API key verified — {len(models)} Gemini models available.", models
