"""Real Instagram public-profile fetch (no simulated data).

Uses Instagram's public web profile endpoint, the same request instagram.com makes for a profile page.
Works without login for most public accounts, but Instagram may rate-limit or require login; every failure
is reported as InstagramFetchError so the UI can fall back to Manual Add.
"""

import json
import re
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path

PROFILE_ENDPOINT = "https://www.instagram.com/api/v1/users/web_profile_info/?username={username}"
WEB_APP_ID = "936619743392459"  # public id of the instagram.com web client
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/131.0.0.0 Safari/537.36"
)
_USERNAME_RE = re.compile(r"^[A-Za-z0-9._]{1,30}$")
_RESERVED_PATHS = {"p", "reel", "reels", "explore", "stories", "accounts", "tv", "direct"}


class InstagramFetchError(RuntimeError):
    def __init__(self, message: str, kind: str = "error"):
        super().__init__(message)
        self.kind = kind  # not_found | private | rate_limited | login_required | network | invalid | error


@dataclass
class InstagramPost:
    caption: str
    is_video: bool
    is_reel: bool
    views: int
    shortcode: str


@dataclass
class InstagramProfile:
    username: str
    full_name: str
    biography: str
    followers: int
    posts_count: int
    profile_pic_url: str
    is_private: bool
    is_verified: bool
    external_url: str = ""
    posts: list[InstagramPost] = field(default_factory=list)

    @property
    def profile_url(self) -> str:
        return f"https://www.instagram.com/{self.username}/"

    def recent_reels(self, limit: int = 5) -> list[InstagramPost]:
        videos = [post for post in self.posts if post.is_video]
        return videos[:limit]


def parse_instagram_username(value: str) -> str:
    """Accepts @name, name, or any instagram.com profile URL. Raises InstagramFetchError(kind='invalid')."""
    text = (value or "").strip()
    if not text:
        raise InstagramFetchError("Enter an Instagram profile URL or username.", "invalid")
    if "instagram.com" in text.lower() or text.lower().startswith(("http://", "https://", "www.")):
        if not text.lower().startswith(("http://", "https://")):
            text = "https://" + text
        parsed = urllib.parse.urlparse(text)
        host = parsed.netloc.lower().split(":")[0]
        if not (host == "instagram.com" or host.endswith(".instagram.com")):
            raise InstagramFetchError("That link is not an instagram.com profile.", "invalid")
        parts = [part for part in parsed.path.split("/") if part]
        if not parts or parts[0].lower() in _RESERVED_PATHS:
            raise InstagramFetchError("Paste the creator's profile link (instagram.com/username), not a post link.", "invalid")
        text = parts[0]
    text = text.lstrip("@").strip()
    if not _USERNAME_RE.match(text):
        raise InstagramFetchError("Instagram usernames use only letters, numbers, dots and underscores.", "invalid")
    return text.lower()


def format_count(value: int) -> str:
    if value >= 1_000_000:
        text = f"{value / 1_000_000:.1f}M"
    elif value >= 10_000:
        text = f"{value / 1_000:.1f}K"
    elif value >= 1_000:
        text = f"{value / 1_000:.1f}K"
    else:
        return str(value)
    return text.replace(".0M", "M").replace(".0K", "K")


def parse_profile_payload(payload: dict) -> InstagramProfile:
    user = (payload or {}).get("data", {}).get("user")
    if not user:
        raise InstagramFetchError("Instagram didn't return this profile.", "not_found")
    posts = []
    for edge in (user.get("edge_owner_to_timeline_media") or {}).get("edges", []):
        node = edge.get("node") or {}
        captions = (node.get("edge_media_to_caption") or {}).get("edges") or []
        caption = (captions[0].get("node") or {}).get("text", "") if captions else ""
        posts.append(
            InstagramPost(
                caption=caption or "",
                is_video=bool(node.get("is_video")),
                is_reel=node.get("product_type") == "clips",
                views=int(node.get("video_view_count") or 0),
                shortcode=str(node.get("shortcode") or ""),
            )
        )
    return InstagramProfile(
        username=str(user.get("username") or ""),
        full_name=str(user.get("full_name") or ""),
        biography=str(user.get("biography") or ""),
        followers=int((user.get("edge_followed_by") or {}).get("count") or 0),
        posts_count=int((user.get("edge_owner_to_timeline_media") or {}).get("count") or 0),
        profile_pic_url=str(user.get("profile_pic_url_hd") or user.get("profile_pic_url") or ""),
        is_private=bool(user.get("is_private")),
        is_verified=bool(user.get("is_verified")),
        external_url=str(user.get("external_url") or ""),
        posts=posts,
    )


def _request(url: str, accept: str = "application/json") -> urllib.request.Request:
    return urllib.request.Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": accept,
            "Accept-Language": "en-US,en;q=0.9",
            "X-IG-App-ID": WEB_APP_ID,
            "X-Requested-With": "XMLHttpRequest",
            "Referer": "https://www.instagram.com/",
        },
    )


def fetch_instagram_profile(username: str, timeout: float = 15.0) -> InstagramProfile:
    """Blocking network call — run it off the GUI thread."""
    username = parse_instagram_username(username)
    url = PROFILE_ENDPOINT.format(username=urllib.parse.quote(username))
    try:
        with urllib.request.urlopen(_request(url), timeout=timeout) as response:
            raw = response.read()
    except urllib.error.HTTPError as error:
        if error.code == 404:
            raise InstagramFetchError(f"@{username} was not found on Instagram.", "not_found") from error
        if error.code == 429:
            raise InstagramFetchError("Instagram is rate-limiting requests right now. Wait a few minutes or add the creator manually.", "rate_limited") from error
        if error.code in (401, 403):
            raise InstagramFetchError("Instagram asked for a login before showing this profile. Try again later or use Manual Add.", "login_required") from error
        raise InstagramFetchError(f"Instagram returned HTTP {error.code}. Use Manual Add or try again.", "error") from error
    except (urllib.error.URLError, TimeoutError, OSError) as error:
        raise InstagramFetchError("Could not reach Instagram. Check your internet connection.", "network") from error
    try:
        payload = json.loads(raw.decode("utf-8"))
    except (ValueError, UnicodeError) as error:
        raise InstagramFetchError("Instagram asked for a login before showing this profile. Try again later or use Manual Add.", "login_required") from error
    profile = parse_profile_payload(payload)
    if not profile.username:
        raise InstagramFetchError(f"@{username} was not found on Instagram.", "not_found")
    return profile


def download_image(url: str, target: Path, timeout: float = 20.0, max_bytes: int = 10 * 1024 * 1024) -> Path:
    """Download an image (profile picture) to `target`. Raises InstagramFetchError on failure."""
    if not url.lower().startswith("https://"):
        raise InstagramFetchError("Profile picture URL is not secure (https).", "error")
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Referer": "https://www.instagram.com/"})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            content_type = response.headers.get("Content-Type", "")
            data = response.read(max_bytes + 1)
    except (urllib.error.URLError, TimeoutError, OSError) as error:
        raise InstagramFetchError("Profile picture could not be downloaded.", "network") from error
    if len(data) > max_bytes or not data:
        raise InstagramFetchError("Profile picture is empty or too large.", "error")
    if content_type and not content_type.startswith("image/"):
        raise InstagramFetchError("Profile picture link did not return an image.", "error")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(data)
    return target
