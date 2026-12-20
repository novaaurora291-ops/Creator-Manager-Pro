"""v1.58.0 Settings > Creator Browser: how the in-app creator page shows the video status marks (Qt-free).

Stored in the same QSettings as the rest of CMP (``download_settings._get`` / ``_set``: ``CMP_DATA_DIR/settings.ini`` in
tests, the registry otherwise), keys ``browser/*``:

* ``show_marks``      NEW / Downloaded / Uploaded / Done badges, rings, dates and the count bar (default on)
* ``hide_done``       "Hide done" starts ON on every creator page (the count bar button still flips it for that page)
* ``hover_download``  the round lime download button / "Download again" on a hovered card (default on)
* ``open_control``    the one control at the opened video's player (status + download / Download again, default on)
* ``again_quality``   the quality chip's default for "Download again": best | 1080 | 720 (default 1080)
* ``drag_uploaded``   a downloaded video dragged out of the creator page (drop accepted) is marked Uploaded, like
                      Video Manager's drag (default on; owner decision v1.58.0)
* ``drag_ask``        ask "Mark as Uploaded?" first (default off)

NEW detection is fixed in the backend (owner v1.58.0, no setting): the first visit of a creator page is the baseline
(every video on it counts as seen), only videos that appear later are NEW.
"""

from __future__ import annotations

from app.services import download_settings as ds

QUALITIES = (("1080", "1080p"), ("720", "720p"), ("best", "Best"))
DEFAULTS = {
    "show_marks": True,
    "hide_done": False,
    "hover_download": True,
    "open_control": True,
    "again_quality": "1080",
    "drag_uploaded": True,
    "drag_ask": False,
    "show_insights": True,        # v1.59.0 CMP Channel Insights on YouTube channel pages
}
_cache: dict = {}


def _clean(name: str, value):
    default = DEFAULTS[name]
    if isinstance(default, bool):
        return value if isinstance(value, bool) else ds._bool(value)
    text = str(value or "").strip().lower()
    return text if text in dict(QUALITIES) else default


def value(name: str):
    if name not in DEFAULTS:
        raise KeyError(name)
    if name not in _cache:
        _cache[name] = _clean(name, ds._get(f"browser/{name}", DEFAULTS[name]))
    return _cache[name]


def values() -> dict:
    return {name: value(name) for name in DEFAULTS}


def set_value(name: str, new) -> None:
    if name not in DEFAULTS:
        raise KeyError(name)
    clean = _clean(name, new)
    ds._set(f"browser/{name}", clean if not isinstance(clean, bool) else ("true" if clean else "false"))
    _cache[name] = clean


def save(data: dict) -> None:
    for name, new in data.items():
        if name in DEFAULTS:
            set_value(name, new)


def reset() -> dict:
    save(DEFAULTS)
    return dict(DEFAULTS)


def reload() -> None:
    """Forget the cached values (another process / a test changed the settings file)."""
    _cache.clear()


def overlay_options() -> dict:
    """The options handed to the page overlay (``video_marks.apply_js``)."""
    data = values()
    return {"marks": 1 if data["show_marks"] else 0, "hideDone": 1 if data["hide_done"] else 0,
            "hover": 1 if data["hover_download"] else 0, "ctl": 1 if data["open_control"] else 0,
            "again": data["again_quality"]}
