"""Settings for real downloads and the caption pipeline (v1.44.0).

Stored in the same QSettings as the rest of CMP (``CMP_DATA_DIR/settings.ini`` in tests, the registry otherwise):

- ``downloads/master_folder``  root of the folder layout (``app.services.download_paths``), default D:\\CMP Videos
- ``downloads/parallel``       videos downloaded at the same time (1-8, default 3; v1.47.0, was 1-4 / 2)
- ``downloads/creator_assets`` JSON {creator key: asset name} = the asset picked once for a creator linked to several
- ``captions/*``               AI & Captions: on/off, provider, base URL, model, prompt, max length, API key

The API key is encrypted with Windows DPAPI (same helper as the Gemini key, ``app.gemini_config.protect_text``) and
is never logged. Off Windows it is kept in memory only.
"""

from __future__ import annotations

import json
from dataclasses import dataclass

from app.services.download_paths import default_master_folder

PROVIDERS = ("Gemini", "DeepSeek", "OpenAI-compatible")
PROVIDER_DEFAULTS = {
    "Gemini": ("https://generativelanguage.googleapis.com/v1beta", "gemini-2.5-flash"),
    "DeepSeek": ("https://api.deepseek.com", "deepseek-flash"),
    "OpenAI-compatible": ("https://api.openai.com/v1", "gpt-4o-mini"),
}
DEFAULT_PARALLEL = 3              # v1.47.0 (owner: Clipro default 3, max 8)
MAX_PARALLEL = 8
DEFAULT_CAPTION_LIMIT = 100        # Clipro default (Title emoji | #a #b #c fits in 100 chars)

_memory_key = ""


def _settings():
    from app.gemini_config import _settings as shared

    return shared()


def _get(key: str, default=""):
    try:
        value = _settings().value(key, default)
    except Exception:  # noqa: BLE001 - a broken settings file must not break downloads
        return default
    return default if value is None else value


def _set(key: str, value) -> None:
    settings = _settings()
    settings.setValue(key, value)
    settings.sync()


def _bool(value) -> bool:
    return str(value).strip().lower() in ("1", "true", "yes", "on")


# ---------------------------------------------------------------- downloads
def master_folder() -> str:
    return str(_get("downloads/master_folder", "") or "").strip() or default_master_folder()


def set_master_folder(path: str) -> None:
    _set("downloads/master_folder", str(path or "").strip())


def parallel_downloads() -> int:
    try:
        value = int(_get("downloads/parallel", DEFAULT_PARALLEL))
    except (TypeError, ValueError):
        value = DEFAULT_PARALLEL
    return max(1, min(MAX_PARALLEL, value))


def set_parallel_downloads(value: int) -> None:
    _set("downloads/parallel", max(1, min(MAX_PARALLEL, int(value))))


def _creator_key(handle: str) -> str:
    return str(handle or "").strip().lstrip("@").strip().lower()


def creator_assets() -> dict[str, str]:
    try:
        data = json.loads(str(_get("downloads/creator_assets", "") or "{}"))
    except ValueError:
        return {}
    return {str(k): str(v) for k, v in data.items()} if isinstance(data, dict) else {}


def remembered_asset(handle: str) -> str:
    return creator_assets().get(_creator_key(handle), "")


def remember_asset(handle: str, asset: str) -> None:
    data = creator_assets()
    key = _creator_key(handle)
    if not key:
        return
    if asset:
        data[key] = asset
    else:
        data.pop(key, None)
    _set("downloads/creator_assets", json.dumps(data, ensure_ascii=False))


# ---------------------------------------------------------------- AI & Captions
@dataclass(frozen=True)
class CaptionSettings:
    enabled: bool = True
    provider: str = "Gemini"
    base_url: str = ""
    model: str = ""
    api_key: str = ""
    prompt: str = ""                       # extra instructions added to Clipro's Layer 2 prompt
    limit: int = DEFAULT_CAPTION_LIMIT

    @property
    def effective_base_url(self) -> str:
        return (self.base_url or PROVIDER_DEFAULTS.get(self.provider, PROVIDER_DEFAULTS["OpenAI-compatible"])[0]
                ).rstrip("/")

    @property
    def effective_model(self) -> str:
        return self.model or PROVIDER_DEFAULTS.get(self.provider, PROVIDER_DEFAULTS["OpenAI-compatible"])[1]

    @property
    def ai_ready(self) -> bool:
        return self.enabled and bool(self.api_key.strip())


def saved_api_key() -> str:
    """The AI & Captions key (decrypted in memory only). '' when none is saved."""
    from app import gemini_config

    if not gemini_config.can_persist_key():
        return _memory_key
    return gemini_config.unprotect_text(str(_get("captions/api_key", "") or ""))


def has_saved_api_key() -> bool:
    return bool(saved_api_key())


def save_api_key(key: str) -> bool:
    """Save (or with '' clear) the AI & Captions key. Returns True when it is stored on disk (DPAPI)."""
    global _memory_key
    from app import gemini_config

    key = (key or "").strip()
    if not gemini_config.can_persist_key():
        _memory_key = key
        return False
    _set("captions/api_key", gemini_config.protect_text(key) if key else "")
    return bool(key)


def caption_settings() -> CaptionSettings:
    provider = str(_get("captions/provider", "Gemini") or "Gemini")
    if provider not in PROVIDERS:
        provider = "Gemini"
    key = saved_api_key()
    if not key and provider == "Gemini":
        try:   # no own key: the Gemini key of Settings > Gemini AI works too
            from app import gemini_config

            key = gemini_config.load_api_key()
        except Exception:  # noqa: BLE001
            key = ""
    try:
        limit = int(_get("captions/limit", DEFAULT_CAPTION_LIMIT))
    except (TypeError, ValueError):
        limit = DEFAULT_CAPTION_LIMIT
    return CaptionSettings(
        enabled=_bool(_get("captions/ai_enabled", "true")),
        provider=provider,
        base_url=str(_get("captions/base_url", "") or "").strip(),
        model=str(_get("captions/model", "") or "").strip(),
        api_key=key,
        prompt=str(_get("captions/prompt", "") or ""),
        limit=max(40, min(2200, limit)),
    )


def save_caption_settings(enabled: bool, provider: str, base_url: str, model: str, prompt: str,
                          limit: int = DEFAULT_CAPTION_LIMIT) -> None:
    settings = _settings()
    settings.setValue("captions/ai_enabled", "true" if enabled else "false")
    settings.setValue("captions/provider", provider if provider in PROVIDERS else "Gemini")
    settings.setValue("captions/base_url", (base_url or "").strip())
    settings.setValue("captions/model", (model or "").strip())
    settings.setValue("captions/prompt", prompt or "")
    settings.setValue("captions/limit", int(limit))
    settings.sync()
