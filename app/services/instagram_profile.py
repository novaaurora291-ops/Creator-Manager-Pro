"""Real Instagram profile fetch (no simulated data).

Two routes, both real:
1. Session route (preferred, used when the owner saved Instagram cookies in Settings): Playwright opens the
   profile in a headless Microsoft Edge with the owner's own session, exactly like a normal visit, and reads
   the JSON instagram.com itself loads (profile info + the latest posts with caption and audio info).
2. Public route (fallback, no cookies): Instagram's public web profile endpoint. Often rate-limited (HTTP 429).
Every failure is an InstagramFetchError so the UI can explain it and fall back to Manual Add.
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
    audio_kind: str = ""  # "original" (creator's own sound) | "music" (licensed track) | ""
    audio_title: str = ""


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
    picture_bytes: bytes = b""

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


def _audio_from_clips(clips: dict) -> tuple[str, str]:
    clips = clips or {}
    music = (clips.get("music_info") or {}).get("music_asset_info") or {}
    original = clips.get("original_sound_info") or {}
    kind = str(clips.get("audio_type") or "")
    if music or kind == "licensed_music":
        title = " – ".join(part for part in (music.get("title"), music.get("display_artist")) if part)
        return "music", title
    if original or kind == "original_sounds":
        return "original", str(original.get("original_audio_title") or "")
    return "", ""


def parse_graphql_user(payload: dict, username: str) -> dict | None:
    """Profile info from instagram.com's own GraphQL response (data.user with follower_count)."""
    user = ((payload or {}).get("data") or {}).get("user") if isinstance(payload, dict) else None
    if not isinstance(user, dict) or str(user.get("username", "")).lower() != username.lower():
        return None
    if "follower_count" not in user:
        return None
    hd = (user.get("hd_profile_pic_url_info") or {}).get("url")
    return {
        "username": str(user.get("username") or ""),
        "full_name": str(user.get("full_name") or ""),
        "biography": str(user.get("biography") or ""),
        "followers": int(user.get("follower_count") or 0),
        "posts_count": int(user.get("media_count") or 0),
        "profile_pic_url": str(hd or user.get("profile_pic_url") or ""),
        "is_private": bool(user.get("is_private")),
        "is_verified": bool(user.get("is_verified")),
        "external_url": str(user.get("external_url") or ""),
    }


def parse_graphql_timeline(payload: dict, username: str) -> list[InstagramPost] | None:
    """Latest posts of `username` from the profile timeline GraphQL response, or None if this isn't one."""
    data = (payload or {}).get("data") if isinstance(payload, dict) else None
    connection = (data or {}).get("xdt_api__v1__feed__user_timeline_graphql_connection")
    if not isinstance(connection, dict):
        return None
    posts = []
    for edge in connection.get("edges") or []:
        node = (edge or {}).get("node") or {}
        owner = str(((node.get("user") or {}).get("username")) or "")
        if owner and owner.lower() != username.lower():
            continue
        caption = str(((node.get("caption") or {}).get("text")) or "")
        is_video = node.get("media_type") == 2 or node.get("product_type") == "clips"
        audio_kind, audio_title = _audio_from_clips(node.get("clips_metadata"))
        posts.append(
            InstagramPost(
                caption=caption,
                is_video=bool(is_video),
                is_reel=node.get("product_type") == "clips",
                views=int(node.get("play_count") or node.get("view_count") or 0),
                shortcode=str(node.get("code") or ""),
                audio_kind=audio_kind,
                audio_title=audio_title,
            )
        )
    return posts


def fetch_with_session(username: str, cookies: list[dict], timeout: float = 30.0) -> InstagramProfile:
    """Open the profile in headless Edge/Chrome with the owner's own Instagram session and read the page's data."""
    from app.services.browser_runtime import BrowserUnavailable, require_browser

    try:
        channel, _ = require_browser()
    except BrowserUnavailable as error:
        raise InstagramFetchError(str(error), "error") from error
    from playwright.sync_api import Error as PlaywrightError
    from playwright.sync_api import sync_playwright

    found: dict = {}
    timeline: list[InstagramPost] = []
    picture: dict = {}

    def on_response(response) -> None:
        if "/graphql" not in response.url or response.request.resource_type not in ("xhr", "fetch"):
            return
        try:
            payload = response.json()
        except Exception:  # non-JSON / streamed body
            return
        user = parse_graphql_user(payload, username)
        if user and not found:
            found.update(user)
        posts = parse_graphql_timeline(payload, username)
        if posts and not timeline:
            timeline.extend(posts)

    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(channel=channel, headless=True)
            try:
                context = browser.new_context(locale="en-US", viewport={"width": 1280, "height": 900})
                context.add_cookies([
                    {"name": c["name"], "value": c["value"], "domain": ".instagram.com", "path": "/", "secure": True}
                    for c in cookies
                ])
                page = context.new_page()
                page.on("response", on_response)
                page.goto(f"https://www.instagram.com/{username}/", wait_until="domcontentloaded", timeout=timeout * 1000)
                waited = 0
                while waited < timeout * 1000 and not (found and (timeline or found.get("is_private"))):
                    page.wait_for_timeout(500)
                    waited += 500
                    if waited == 6000 and found and not timeline:
                        page.mouse.wheel(0, 1200)  # nudge the grid to load like a normal scroll
                    if found and waited >= 14000:
                        break  # profile info is enough; account may have no posts
                if "/accounts/login" in page.url:
                    raise InstagramFetchError("Your Instagram session has expired. Paste fresh cookies in Settings > Platform Accounts > Instagram.", "login_required")
                if not found:
                    text = page.content()
                    if "Sorry, this page isn" in text or "Page not found" in page.title():
                        raise InstagramFetchError(f"@{username} was not found on Instagram.", "not_found")
                    raise InstagramFetchError("Instagram didn't load this profile (session may be limited). Try again in a few minutes or use Manual Add.", "rate_limited")
                if found.get("profile_pic_url"):
                    try:
                        reply = context.request.get(found["profile_pic_url"], timeout=20000)
                        if reply.ok and reply.headers.get("content-type", "").startswith("image/"):
                            picture["bytes"] = reply.body()
                    except PlaywrightError:
                        pass
            finally:
                browser.close()
    except InstagramFetchError:
        raise
    except PlaywrightError as error:
        raise InstagramFetchError(f"The browser could not open Instagram ({str(error).splitlines()[0][:120]}).", "network") from error
    profile = InstagramProfile(posts=timeline, **found)
    profile.picture_bytes = picture.get("bytes", b"")
    return profile


def fetch_instagram_profile(username: str, timeout: float = 15.0) -> InstagramProfile:
    """Blocking network call — run it off the GUI thread. Uses the saved Instagram session when there is one."""
    username = parse_instagram_username(username)
    from app.services import instagram_auth

    cookies = instagram_auth.load_cookies()
    if cookies:
        return fetch_with_session(username, cookies)
    return fetch_public_profile(username, timeout)


def fetch_public_profile(username: str, timeout: float = 15.0) -> InstagramProfile:
    username = parse_instagram_username(username)
    url = PROFILE_ENDPOINT.format(username=urllib.parse.quote(username))
    try:
        with urllib.request.urlopen(_request(url), timeout=timeout) as response:
            raw = response.read()
    except urllib.error.HTTPError as error:
        if error.code == 404:
            raise InstagramFetchError(f"@{username} was not found on Instagram.", "not_found") from error
        if error.code == 429:
            raise InstagramFetchError("Instagram is rate-limiting anonymous requests. Save your Instagram cookies in Settings > Platform Accounts (Auto Import then uses your session), or add the creator manually.", "rate_limited") from error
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
