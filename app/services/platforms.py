"""Creator platform helpers (v1.37.0) - the ONE place that decides which platform a creator belongs to.

Pure functions, no Qt and no network. Used by the Creators grid / list cards, Creator Details (header badge and the
Basic Information "Platform" row), the Add / Edit Creator dialog preview, the creator store (normalize on read) and
photo refresh. The badge / icon pixmaps for a key live in `app.resources.artwork.platform_badge` and
`app.resources.icons.platform_pixmap`.

- ``normalize_platform(text)``: "YouTube" / "yt" / "youtube.com" / "IG" / "Insta" / "fb" / "tik tok" -> key or "".
- ``platform_from_url(url)``: key from a profile / channel URL's domain ("" when it is not a known platform).
- ``platform_key(platform, profile_url)``: the saved platform first, then the profile URL, else "" (unknown).
- ``creator_platform(creator)``: ``platform_key`` of any object with ``platform`` / ``profile_url`` attributes.
- ``platform_label(key)``: "Instagram" / "TikTok" / "YouTube" / "Facebook" / "Unknown".

There is deliberately NO Instagram fallback: an unconfirmed platform is "" and shows a neutral badge + "Unknown".
"""

import re
import urllib.parse

PLATFORM_KEYS = ("instagram", "tiktok", "youtube", "facebook")
PLATFORM_LABELS = {"instagram": "Instagram", "tiktok": "TikTok", "youtube": "YouTube", "facebook": "Facebook"}
UNKNOWN_LABEL = "Unknown"

# compact spelling (lowercase, letters/digits only) -> key
_ALIASES = {
    "instagram": "instagram", "ig": "instagram", "insta": "instagram", "instagr": "instagram", "instagramcom": "instagram",
    "instagramprofile": "instagram", "igram": "instagram", "instgram": "instagram",
    "tiktok": "tiktok", "tik": "tiktok", "tt": "tiktok", "tiktokcom": "tiktok", "tiktokprofile": "tiktok",
    "youtube": "youtube", "yt": "youtube", "youtubecom": "youtube", "youtu": "youtube",
    "youtubechannel": "youtube", "ytchannel": "youtube", "youtubeshorts": "youtube", "ytshorts": "youtube",
    "facebook": "facebook", "fb": "facebook", "facebookcom": "facebook", "facebookpage": "facebook", "fbpage": "facebook",
}
_DOMAINS = {
    "instagram": ("instagram.com", "instagr.am", "ig.me"),
    "tiktok": ("tiktok.com",),
    "youtube": ("youtube.com", "youtu.be", "youtube-nocookie.com"),
    "facebook": ("facebook.com", "fb.com", "fb.me", "fb.watch"),
}


def platform_from_url(url: str | None) -> str:
    """Platform key from the URL's host ("https://www.youtube.com/@x" -> "youtube"); "" for anything else."""
    text = (url or "").strip().strip("<>\"'")
    if not text:
        return ""
    candidate = text if re.match(r"^[a-z][a-z0-9+.\-]*://", text, re.IGNORECASE) else "https://" + text
    try:
        host = urllib.parse.urlparse(candidate).netloc.lower().split("@")[-1].split(":")[0]
    except ValueError:
        return ""
    host = host.rstrip(".")
    for key, domains in _DOMAINS.items():
        if any(host == domain or host.endswith("." + domain) for domain in domains):
            return key
    return ""


def normalize_platform(value: str | None) -> str:
    """Saved platform text -> key ("" when it is empty or not a platform we know). Case / spacing / aliases ignored."""
    text = (value or "").strip().lower()
    if not text:
        return ""
    if text in PLATFORM_KEYS:
        return text
    compact = re.sub(r"[^a-z0-9]", "", text)
    if compact in _ALIASES:
        return _ALIASES[compact]
    if "." in text or "/" in text:   # a domain or URL saved in the platform column ("youtube.com", "www.tiktok.com/@x")
        return platform_from_url(text)
    return ""


def platform_key(platform: str | None = "", profile_url: str | None = "") -> str:
    """The saved platform when it is a known platform, else the profile URL's platform, else "" (unknown)."""
    return normalize_platform(platform) or platform_from_url(profile_url)


def creator_platform(creator) -> str:
    """``platform_key`` of a Creator (or any object with ``platform`` / ``profile_url``)."""
    return platform_key(getattr(creator, "platform", "") or "", getattr(creator, "profile_url", "") or "")


def platform_label(key: str | None) -> str:
    """Display label of a key (or of any raw platform text); "Unknown" when it is not confirmed."""
    return PLATFORM_LABELS.get(normalize_platform(key), UNKNOWN_LABEL)


def canonical_platform(platform: str | None = "", profile_url: str | None = "") -> str:
    """Stored label ("YouTube" ...) for a saved platform text / profile URL; "" when unknown (never a guess)."""
    key = platform_key(platform, profile_url)
    return PLATFORM_LABELS[key] if key else ""
