"""Creator profile page URLs for the in-app profile browser (v1.38.0).

Pure functions, no Qt and no network. The platform decision itself is ``app.services.platforms`` (v1.37.0); this
module only answers "which page do we open for this creator?":

- ``valid_profile_url(key, url)``: the saved URL, cleaned to https, when it is a real profile / channel page of that
  platform (host on the platform's domain + a profile path), else "".
- ``build_profile_url(key, username)``: the canonical profile URL from a username, only for a confirmed platform and
  a username that is valid there, else "".
- ``resolve_profile(platform, profile_url, username)``: ``ProfileTarget`` - the saved URL when valid, else one built
  from the username when the platform is confirmed, else an error message for the error state.
- ``login_required_url(url)``: the URL is a sign-in / checkpoint page (Instagram accounts/login, Google sign-in, ...).
- ``display_domain(url)``: "instagram.com" for the read-only URL bar (www. / m. dropped).
"""

import re
import urllib.parse
from dataclasses import dataclass

from app.services.platforms import PLATFORM_LABELS, normalize_platform, platform_from_url, platform_key

_HOSTS = {
    "instagram": ("instagram.com",),
    "tiktok": ("tiktok.com",),
    "youtube": ("youtube.com",),
    "facebook": ("facebook.com",),
}
_USERNAME = {
    "instagram": re.compile(r"^[A-Za-z0-9._]{1,30}$"),
    "tiktok": re.compile(r"^[A-Za-z0-9._]{2,24}$"),
    "youtube": re.compile(r"^[A-Za-z0-9._\-]{3,30}$"),
    "facebook": re.compile(r"^[A-Za-z0-9.\-]{1,50}$"),
}
_BUILD = {
    "instagram": "https://www.instagram.com/{}/",
    "tiktok": "https://www.tiktok.com/@{}",
    "youtube": "https://www.youtube.com/@{}",
    "facebook": "https://www.facebook.com/{}",
}
# first path segments that are never a profile
_RESERVED = {
    "instagram": {"p", "reel", "reels", "tv", "explore", "accounts", "stories", "direct", "challenge", "about",
                  "legal", "developer", "web", "api"},
    "tiktok": {"login", "signup", "foryou", "explore", "tag", "music", "discover", "search", "live"},
    "youtube": {"watch", "shorts", "results", "feed", "playlist", "embed", "redirect", "signin", "account"},
    "facebook": {"login", "login.php", "checkpoint", "recover", "watch", "reel", "share", "sharer", "dialog",
                 "photo.php", "story.php", "groups", "events", "marketplace", "gaming", "help", "privacy", "policies"},
}
_LOGIN_PATHS = {
    "instagram.com": ("/accounts/login", "/challenge", "/accounts/suspended", "/accounts/onetap"),
    "tiktok.com": ("/login",),
    "facebook.com": ("/login", "/checkpoint"),
    "youtube.com": ("/signin",),
}
_LOGIN_HOSTS = ("accounts.google.com",)


@dataclass(frozen=True)
class ProfileTarget:
    ok: bool
    url: str = ""
    platform: str = ""     # key: "instagram" / "tiktok" / "youtube" / "facebook" / "" unknown
    source: str = ""       # "saved" (profile URL) / "built" (platform + username) / ""
    error: str = ""

    @property
    def label(self) -> str:
        return PLATFORM_LABELS.get(self.platform, "Unknown")


def _split(url: str | None) -> urllib.parse.ParseResult | None:
    text = (url or "").strip().strip("<>\"'")
    if not text or any(ch.isspace() for ch in text):
        return None
    if not re.match(r"^[a-z][a-z0-9+.\-]*://", text, re.IGNORECASE):
        text = "https://" + text
    try:
        parts = urllib.parse.urlparse(text)
        parts.port  # noqa: B018 - raises ValueError on a bad port
    except ValueError:
        return None
    if parts.scheme.lower() not in ("http", "https") or not parts.hostname or "@" in parts.netloc:
        return None
    return parts


def _on_domain(host: str, domains: tuple[str, ...]) -> bool:
    host = host.lower().rstrip(".")
    return any(host == domain or host.endswith("." + domain) for domain in domains)


def clean_username(username: str | None) -> str:
    return (username or "").strip().lstrip("@").strip().strip("/")


def valid_profile_url(key: str, url: str | None) -> str:
    """https URL of a profile / channel page on platform ``key``; "" when it is not one."""
    key = normalize_platform(key)
    parts = _split(url)
    if not key or parts is None or not _on_domain(parts.hostname, _HOSTS[key]):
        return ""
    segments = [segment for segment in parts.path.split("/") if segment]
    first = segments[0].lower() if segments else ""
    if key == "youtube":
        ok = bool(segments) and (
            (first.startswith("@") and len(first) > 1)
            or (first in ("channel", "c", "user") and len(segments) >= 2)
        )
    elif key == "tiktok":
        ok = first.startswith("@") and len(first) > 1
    elif key == "facebook":
        ok = (first == "profile.php" and "id=" in parts.query) or (bool(first) and first not in _RESERVED[key])
    else:  # instagram
        ok = bool(first) and first not in _RESERVED[key] and bool(_USERNAME[key].match(segments[0]))
    if not ok:
        return ""
    host = parts.hostname.lower()
    return urllib.parse.urlunparse(("https", host, parts.path or "/", "", parts.query, ""))


def build_profile_url(key: str, username: str | None) -> str:
    key = normalize_platform(key)
    name = clean_username(username)
    if not key or not name or not _USERNAME[key].match(name):
        return ""
    return _BUILD[key].format(name)


def resolve_profile(platform: str | None, profile_url: str | None, username: str | None) -> ProfileTarget:
    """Which page "Open Creator Page" loads. Never guesses a platform (no Instagram fallback)."""
    key = platform_key(platform, profile_url)
    saved = (profile_url or "").strip()
    if key:
        url = valid_profile_url(key, saved)
        if url:
            return ProfileTarget(True, url, key, "saved")
        url = build_profile_url(key, username)
        if url:
            return ProfileTarget(True, url, key, "built")
        return ProfileTarget(False, "", key, "", f"No valid {PLATFORM_LABELS[key]} profile URL or username is saved "
                                                 f"for this creator. Edit the creator to add one.")
    if saved:
        return ProfileTarget(False, "", "", "", "The saved profile URL is not an Instagram, TikTok, YouTube or Facebook "
                                                 "page, and the platform is not set. Edit the creator to fix it.")
    return ProfileTarget(False, "", "", "", "This creator has no profile URL and no platform. Edit the creator to add one.")


def resolve_creator(creator) -> ProfileTarget:
    return resolve_profile(getattr(creator, "platform", ""), getattr(creator, "profile_url", ""),
                           getattr(creator, "username", ""))


def login_required_url(url: str | None) -> bool:
    """True for a sign-in / checkpoint page (the platform redirected because no logged-in session exists)."""
    parts = _split(url)
    if parts is None:
        return False
    host = parts.hostname.lower()
    if any(_on_domain(host, (login_host,)) for login_host in _LOGIN_HOSTS):
        return True
    path = parts.path.lower()
    for domain, prefixes in _LOGIN_PATHS.items():
        if _on_domain(host, (domain,)) and any(path == p or path.startswith(p + "/") or path.startswith(p + ".")
                                              or path.startswith(p + "?") for p in prefixes):
            return True
    return False


def is_web_url(url: str | None) -> bool:
    text = (url or "").strip().lower()
    return text.startswith(("http://", "https://")) and _split(url) is not None


def display_domain(url: str | None) -> str:
    parts = _split(url)
    if parts is None:
        return ""
    host = parts.hostname.lower()
    for prefix in ("www.", "m.", "mobile."):
        if host.startswith(prefix):
            host = host[len(prefix):]
            break
    return host


def same_platform(key: str, url: str | None) -> bool:
    return bool(key) and platform_from_url(url) == key
