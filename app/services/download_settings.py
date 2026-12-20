"""Settings for real downloads and the caption pipeline (v1.44.0).

Stored in the same QSettings as the rest of CMP (``CMP_DATA_DIR/settings.ini`` in tests, the registry otherwise):

- ``downloads/master_folder``  root of the folder layout (``app.services.download_paths``), default D:\\CMP Videos
- ``downloads/parallel``       videos downloaded at the same time (1-8, default 3; v1.47.0, was 1-4 / 2)
- ``downloads/creator_assets`` JSON {creator key: asset name} = the asset picked once for a creator linked to several
- ``downloads/resolution``     v1.49.0: best | 1080 | 720 (yt-dlp format sort ``res:N``; default 1080, "recommended")
- ``downloads/structure``      v1.49.0: asset_creator (<Master>\\<Asset>\\<@creator>, default) | creator | asset
- ``captions/*``               v1.49.0 Caption card (Clipro port): AI caption on/off, pipeline step switches
                               (original / deepseek / gemini / local_ai), DeepSeek key + model, External API key,
                               Gemini wait / upload quality / retries, Local AI models folder, custom prompt, max length

Keys (DeepSeek, External API, the v1.44 key) are encrypted with Windows DPAPI (same helper as the Gemini key,
``app.gemini_config.protect_text``) and never logged or printed. Off Windows they are kept in memory only.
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


# v1.49.0 Settings > Download > Video Selection & Filters: Resolution; Downloads: Folder structure
RESOLUTIONS = (("best", "Best available"), ("1080", "1080p (recommended)"), ("720", "720p"))
DEFAULT_RESOLUTION = "1080"
STRUCTURES = (("asset_creator", "Asset \\ Creator", "<Master>\\<Asset>\\<@creator>\\"),
              ("creator", "Creator only", "<Master>\\<@creator>\\"),
              ("asset", "Asset only", "<Master>\\<Asset>\\"))
DEFAULT_STRUCTURE = "asset_creator"


def resolution() -> str:
    value = str(_get("downloads/resolution", DEFAULT_RESOLUTION) or DEFAULT_RESOLUTION).strip().lower()
    return value if value in dict(RESOLUTIONS) else DEFAULT_RESOLUTION


def set_resolution(value: str) -> None:
    _set("downloads/resolution", value if value in dict(RESOLUTIONS) else DEFAULT_RESOLUTION)


def folder_structure() -> str:
    value = str(_get("downloads/structure", DEFAULT_STRUCTURE) or DEFAULT_STRUCTURE).strip().lower()
    return value if value in {key for key, _l, _h in STRUCTURES} else DEFAULT_STRUCTURE


def set_folder_structure(value: str) -> None:
    _set("downloads/structure", value if value in {key for key, _l, _h in STRUCTURES} else DEFAULT_STRUCTURE)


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


# ---------------------------------------------------------------- Caption card (v1.49.0, Clipro port)
DEEPSEEK_MODELS = ("deepseek-flash", "deepseek-v4-pro")       # Clipro caption_layers.DEEPSEEK_MODELS
WAIT_ITEMS = ((2, "2 minutes"), (3, "3 minutes"), (5, "5 minutes"), (10, "10 minutes"))
QUALITY_ITEMS = ((360, "360p"), (480, "480p"), (720, "720p"))
RETRY_ITEMS = ((0, "No retry"), (1, "1 time"), (2, "2 times"), (3, "3 times"))
STEPS = ("original", "deepseek", "gemini", "local_ai")
STEP_DEFAULTS = {"original": True, "deepseek": True, "gemini": True, "local_ai": False}   # Clipro AI_DEFAULTS
SECRET_KEYS = {"deepseek": "captions/deepseek_key", "external": "captions/external_key"}
_memory_secrets: dict[str, str] = {}


@dataclass(frozen=True)
class CaptionSettings:
    """What the caption pipeline needs (``app.services.captions.make_caption``). Built by ``caption_settings()``.

    ``provider`` / ``api_key`` are the v1.44 single-provider fields, still accepted: a DeepSeek ``api_key`` works as
    the DeepSeek key when ``deepseek_key`` is empty."""
    enabled: bool = True
    provider: str = "DeepSeek"
    base_url: str = ""
    model: str = ""
    api_key: str = ""
    prompt: str = ""                       # Advanced > Custom prompt (added to every AI prompt)
    limit: int = DEFAULT_CAPTION_LIMIT
    original_on: bool = True               # step 1 (rules)
    deepseek_on: bool = True               # step 2
    gemini_on: bool = True                 # step 3 (Gemini web, logged-in browser profile)
    local_ai_on: bool = False              # step 4 (offline model)
    deepseek_key: str = ""
    deepseek_model: str = "deepseek-flash"
    external_key: str = ""                 # External API (Clipro "Random API"); v1.49.1: backup for step 2 DeepSeek
    external_base_url: str = ""            # v1.49.1: optional OpenAI-compatible base URL for it (settings.ini only)
    external_model: str = ""               # v1.49.1: model for that URL / OpenRouter ('' = default)
    gemini_wait: int = 3                   # minutes per try
    gemini_quality: int = 480              # upload copy height
    gemini_retries: int = 1
    local_ai_dir: str = ""
    local_ai_repair: bool = True           # v1.58.0 Settings > Local AI: repair a Local AI caption with DeepSeek
    vram_warn: bool = True                 # v1.58.0 Settings > Local AI: warn when GPU memory is busy

    @property
    def effective_base_url(self) -> str:
        return (self.base_url or PROVIDER_DEFAULTS.get(self.provider, PROVIDER_DEFAULTS["OpenAI-compatible"])[0]
                ).rstrip("/")

    @property
    def effective_model(self) -> str:
        return self.model or PROVIDER_DEFAULTS.get(self.provider, PROVIDER_DEFAULTS["OpenAI-compatible"])[1]

    @property
    def effective_deepseek_key(self) -> str:
        key = (self.deepseek_key or "").strip()
        if not key and self.provider == "DeepSeek":
            key = (self.api_key or "").strip()
        return key

    @property
    def ai_ready(self) -> bool:
        """At least one AI step can run (DeepSeek with a key, Gemini web, Local AI)."""
        return self.enabled and ((self.deepseek_on and bool(self.effective_deepseek_key or self.external_key.strip()))
                                 or self.gemini_on
                                 or self.local_ai_on)

    def ready_state(self) -> tuple[str, str]:
        """(pill text, kind) like Clipro's AI CAPTION pill: Ready / Off / Add DeepSeek key / Rules only."""
        if not self.enabled:
            return "Off", "muted"
        if self.deepseek_on and not self.effective_deepseek_key and not self.external_key.strip():
            return "Add DeepSeek key", "warn"
        if not (self.deepseek_on or self.gemini_on or self.local_ai_on):
            return "Rules only", "warn"
        return "Ready", "ok"


def _load_secret(key: str) -> str:
    from app import gemini_config

    if not gemini_config.can_persist_key():
        return _memory_secrets.get(key, "")
    try:
        return gemini_config.unprotect_text(str(_get(key, "") or ""))
    except Exception:  # noqa: BLE001 - a key from another Windows user cannot be read
        return ""


def _save_secret(key: str, value: str) -> bool:
    from app import gemini_config

    value = (value or "").strip()
    if not gemini_config.can_persist_key():
        _memory_secrets[key] = value
        return False
    _set(key, gemini_config.protect_text(value) if value else "")
    return bool(value)


def saved_api_key() -> str:
    """The v1.44 AI & Captions key (decrypted in memory only). '' when none is saved."""
    global _memory_key
    from app import gemini_config

    if not gemini_config.can_persist_key():
        return _memory_key
    return gemini_config.unprotect_text(str(_get("captions/api_key", "") or ""))


def has_saved_api_key() -> bool:
    return bool(saved_api_key())


def save_api_key(key: str) -> bool:
    """Save (or with '' clear) the v1.44 key. Returns True when it is stored on disk (DPAPI)."""
    global _memory_key
    from app import gemini_config

    key = (key or "").strip()
    if not gemini_config.can_persist_key():
        _memory_key = key
        return False
    _set("captions/api_key", gemini_config.protect_text(key) if key else "")
    return bool(key)


def secret(name: str) -> str:
    """'deepseek' / 'external' key, decrypted in memory only. The DeepSeek key falls back to the v1.44 key when the
    old provider was DeepSeek (migration, nothing is rewritten)."""
    value = _load_secret(SECRET_KEYS[name])
    if not value and name == "deepseek" and str(_get("captions/provider", "") or "") == "DeepSeek":
        value = saved_api_key()
    return value


def save_secret(name: str, value: str) -> bool:
    return _save_secret(SECRET_KEYS[name], value)


def step_enabled(step: str) -> bool:
    return _bool(_get(f"captions/step_{step}", "true" if STEP_DEFAULTS[step] else "false"))


def set_step_enabled(step: str, enabled: bool) -> None:
    if step in STEP_DEFAULTS:
        _set(f"captions/step_{step}", "true" if enabled else "false")


def _int_choice(key: str, items, default: int) -> int:
    try:
        value = int(_get(key, default))
    except (TypeError, ValueError):
        return default
    return value if value in {v for v, _t in items} else default


def caption_value(name: str):
    """Advanced values: wait / quality / retries / deepseek_model / local_ai_dir / prompt / limit / enabled."""
    if name == "wait":
        return _int_choice("captions/gemini_wait", WAIT_ITEMS, 3)
    if name == "quality":
        return _int_choice("captions/gemini_quality", QUALITY_ITEMS, 480)
    if name == "retries":
        return _int_choice("captions/gemini_retries", RETRY_ITEMS, 1)
    if name == "deepseek_model":
        value = str(_get("captions/deepseek_model", DEEPSEEK_MODELS[0]) or DEEPSEEK_MODELS[0]).strip()
        return value if value in DEEPSEEK_MODELS else DEEPSEEK_MODELS[0]
    if name == "local_ai_dir":
        return str(_get("captions/local_ai_dir", "") or "").strip()
    if name == "prompt":
        return str(_get("captions/prompt", "") or "")
    if name == "limit":
        try:
            return max(40, min(2200, int(_get("captions/limit", DEFAULT_CAPTION_LIMIT))))
        except (TypeError, ValueError):
            return DEFAULT_CAPTION_LIMIT
    if name == "enabled":
        return _bool(_get("captions/ai_enabled", "true"))
    if name in ("local_ai_repair", "vram_warn"):             # v1.58.0 Settings > Local AI > Caption quality
        return _bool(_get(f"captions/{name}", "true"))
    if name in ("external_base_url", "external_model"):       # v1.49.1: no UI, settings.ini only
        return str(_get(f"captions/{name}", "") or "").strip()
    raise KeyError(name)


def set_caption_value(name: str, value) -> None:
    keys = {"wait": "captions/gemini_wait", "quality": "captions/gemini_quality", "retries": "captions/gemini_retries",
            "deepseek_model": "captions/deepseek_model", "local_ai_dir": "captions/local_ai_dir",
            "prompt": "captions/prompt", "limit": "captions/limit", "enabled": "captions/ai_enabled",
            "external_base_url": "captions/external_base_url", "external_model": "captions/external_model",
            "local_ai_repair": "captions/local_ai_repair", "vram_warn": "captions/vram_warn"}
    if name == "limit":
        value = max(40, min(2200, int(value)))
    elif name in ("enabled", "local_ai_repair", "vram_warn"):
        value = "true" if value else "false"
    _set(keys[name], value)


def caption_settings() -> CaptionSettings:
    return CaptionSettings(
        enabled=caption_value("enabled"),
        provider="DeepSeek",
        prompt=caption_value("prompt"),
        limit=caption_value("limit"),
        original_on=step_enabled("original"),
        deepseek_on=step_enabled("deepseek"),
        gemini_on=step_enabled("gemini"),
        local_ai_on=step_enabled("local_ai"),
        deepseek_key=secret("deepseek"),
        deepseek_model=caption_value("deepseek_model"),
        external_key=secret("external"),
        external_base_url=caption_value("external_base_url"),
        external_model=caption_value("external_model"),
        gemini_wait=caption_value("wait"),
        gemini_quality=caption_value("quality"),
        gemini_retries=caption_value("retries"),
        local_ai_dir=caption_value("local_ai_dir"),
        local_ai_repair=caption_value("local_ai_repair"),
        vram_warn=caption_value("vram_warn"),
    )


def save_caption_settings(enabled: bool, provider: str, base_url: str, model: str, prompt: str,
                          limit: int = DEFAULT_CAPTION_LIMIT) -> None:
    """v1.44 API, kept for old callers: saves on/off, prompt and max length (provider / base URL / model are
    no longer used by the v1.49 pipeline but are stored as before)."""
    settings = _settings()
    settings.setValue("captions/ai_enabled", "true" if enabled else "false")
    settings.setValue("captions/provider", provider if provider in PROVIDERS else "Gemini")
    settings.setValue("captions/base_url", (base_url or "").strip())
    settings.setValue("captions/model", (model or "").strip())
    settings.setValue("captions/prompt", prompt or "")
    settings.setValue("captions/limit", int(limit))
    settings.sync()
