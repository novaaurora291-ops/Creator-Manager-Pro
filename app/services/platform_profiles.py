"""Real creator profile fetchers for Bulk Import (Instagram, TikTok, YouTube, Facebook).

Every value comes from the platform's own page for that profile; anything the page does not give stays empty
(None / ""), it is never guessed:
- Instagram: existing `instagram_profile.fetch_instagram_profile` (saved cookie session via headless Edge/Chrome).
- TikTok: headless Edge/Chrome opens tiktok.com/@user with only the login cookies of the saved TikTok session
  (full cookie exports trigger HTTP 403) and reads `__UNIVERSAL_DATA_FOR_REHYDRATION__` (exact follower / video
  count, nickname, bio, avatar). TikTok does not render the video grid for headless browsers, so captions are
  usually unavailable and Gemini analyses the bio only.
- YouTube: the public channel page (no login needed) -> `ytInitialData` (title, description, avatar, rounded
  subscriber / video count as YouTube shows it) + recent video titles from the /videos tab.
- Facebook: the page/profile with the saved Facebook cookie session -> name, "51M followers" (rounded as shown),
  intro text, profile picture and recent post texts.
Blocking network calls: run them off the GUI thread. Cookie values are never logged.
"""

import json
import re
import threading
import urllib.error
import urllib.request
from dataclasses import dataclass, field

from app.services.import_links import ParsedLink, parse_count

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/131.0.0.0 Safari/537.36"
)
TIKTOK_LOGIN_COOKIES = {
    "sessionid", "sessionid_ss", "sid_tt", "sid_guard", "uid_tt", "uid_tt_ss", "sid_ucp_v1", "ssid_ucp_v1",
}
# Headless browsers are heavy and Instagram/TikTok rate-limit bursts: at most 2 browser fetches at a time.
BROWSER_SLOTS = threading.BoundedSemaphore(2)


class ProfileFetchError(RuntimeError):
    def __init__(self, message: str, kind: str = "error"):
        super().__init__(message)
        self.kind = kind  # not_found | private | rate_limited | login_required | network | invalid | error

    @property
    def retryable(self) -> bool:
        return self.kind in ("rate_limited", "network")


@dataclass
class CreatorProfile:
    platform: str  # instagram | tiktok | youtube | facebook
    handle: str  # username stored in creators.db (no @)
    display_name: str = ""
    bio: str = ""
    followers: int | None = None
    followers_text: str = ""  # exactly as shown when the platform rounds it ("51M")
    posts_count: int | None = None
    profile_url: str = ""
    avatar_url: str = ""
    picture_bytes: bytes = b""
    captions: list[str] = field(default_factory=list)
    audio_hints: list[str] = field(default_factory=list)
    is_private: bool = False
    is_verified: bool = False


def format_count(value: int | None) -> str:
    if value is None:
        return ""
    if value >= 1_000_000_000:
        text = f"{value / 1_000_000_000:.1f}B"
    elif value >= 1_000_000:
        text = f"{value / 1_000_000:.1f}M"
    elif value >= 1_000:
        text = f"{value / 1_000:.1f}K"
    else:
        return str(value)
    return text.replace(".0B", "B").replace(".0M", "M").replace(".0K", "K")


def _js_unescape(text: str) -> str:
    try:
        return json.loads(f'"{text}"')
    except ValueError:
        return text.replace("\\/", "/")


def _http_get(url: str, headers: dict | None = None, timeout: float = 25.0) -> tuple[int, str, str]:
    request = urllib.request.Request(url, headers={
        "User-Agent": USER_AGENT,
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.9",
        **(headers or {}),
    })
    try:
        with urllib.request.urlopen(request, timeout=timeout) as reply:
            return reply.status, reply.geturl(), reply.read(8_000_000).decode("utf-8", "replace")
    except urllib.error.HTTPError as error:
        if error.code == 404:
            raise ProfileFetchError("Profile not found (HTTP 404).", "not_found") from error
        if error.code == 429:
            raise ProfileFetchError("Rate limited (HTTP 429) — retrying later.", "rate_limited") from error
        if error.code >= 500:
            raise ProfileFetchError(f"Server error (HTTP {error.code}).", "network") from error
        raise ProfileFetchError(f"HTTP {error.code}.", "error") from error
    except (urllib.error.URLError, TimeoutError, OSError) as error:
        raise ProfileFetchError("Network error — check the internet connection.", "network") from error


def download_picture(url: str, referer: str, timeout: float = 20.0, max_bytes: int = 10 * 1024 * 1024) -> bytes:
    if not url.lower().startswith("https://"):
        raise ProfileFetchError("Profile picture URL is not https.", "error")
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Referer": referer})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as reply:
            kind = reply.headers.get("Content-Type", "")
            data = reply.read(max_bytes + 1)
    except (urllib.error.URLError, TimeoutError, OSError) as error:
        raise ProfileFetchError("Profile picture could not be downloaded.", "network") from error
    if not data or len(data) > max_bytes or (kind and not kind.startswith("image/")):
        raise ProfileFetchError("Profile picture link did not return an image.", "error")
    return data


# ---------------------------------------------------------------- Instagram
def fetch_instagram(link: ParsedLink) -> CreatorProfile:
    from app.services.instagram_profile import InstagramFetchError, fetch_instagram_profile

    with BROWSER_SLOTS:
        try:
            profile = fetch_instagram_profile(link.handle)
        except InstagramFetchError as error:
            raise ProfileFetchError(str(error), error.kind) from error
    reels = profile.recent_reels(5)
    hints = []
    for post in reels:
        if post.audio_kind == "music":
            hints.append(f"licensed music track{(': ' + post.audio_title) if post.audio_title else ''}")
        elif post.audio_kind == "original":
            hints.append(f"creator's original sound{(' (' + post.audio_title + ')') if post.audio_title else ''}")
        else:
            hints.append("")
    return CreatorProfile(
        platform="instagram",
        handle=profile.username or link.handle,
        display_name=profile.full_name,
        bio=profile.biography,
        followers=profile.followers,
        posts_count=profile.posts_count,
        profile_url=profile.profile_url,
        avatar_url=profile.profile_pic_url,
        picture_bytes=profile.picture_bytes,
        captions=[post.caption for post in reels],
        audio_hints=hints,
        is_private=profile.is_private,
        is_verified=profile.is_verified,
    )


# ---------------------------------------------------------------- TikTok
TIKTOK_NOT_FOUND_CODES = {10202, 10221, 10223}


def parse_tiktok_universal(html: str, handle: str) -> CreatorProfile:
    match = re.search(r'<script id="__UNIVERSAL_DATA_FOR_REHYDRATION__"[^>]*>(.*?)</script>', html, re.S)
    if not match:
        raise ProfileFetchError("TikTok didn't return profile data (verification page?). Try again later.", "rate_limited")
    try:
        data = json.loads(match.group(1))
    except ValueError as error:
        raise ProfileFetchError("TikTok returned unreadable profile data.", "error") from error
    detail = ((data.get("__DEFAULT_SCOPE__") or {}).get("webapp.user-detail")) or {}
    code = int(detail.get("statusCode") or 0)
    info = detail.get("userInfo") or {}
    user = info.get("user") or {}
    if code in TIKTOK_NOT_FOUND_CODES or not user.get("uniqueId"):
        raise ProfileFetchError(f"@{handle} was not found on TikTok.", "not_found")
    stats = info.get("statsV2") or info.get("stats") or {}
    followers = stats.get("followerCount")
    videos = stats.get("videoCount")
    return CreatorProfile(
        platform="tiktok",
        handle=str(user.get("uniqueId") or handle).lower(),
        display_name=str(user.get("nickname") or ""),
        bio=str(user.get("signature") or ""),
        followers=int(followers) if followers not in (None, "") else None,
        posts_count=int(videos) if videos not in (None, "") else None,
        profile_url=f"https://www.tiktok.com/@{user.get('uniqueId') or handle}",
        avatar_url=str(user.get("avatarLarger") or user.get("avatarMedium") or ""),
        is_private=bool(user.get("privateAccount")),
        is_verified=bool(user.get("verified")),
    )


def fetch_tiktok(link: ParsedLink, timeout: float = 45.0) -> CreatorProfile:
    from app.services import platform_sessions
    from app.services.browser_runtime import BrowserUnavailable, require_browser

    try:
        channel, _ = require_browser()
    except BrowserUnavailable as error:
        raise ProfileFetchError(str(error), "error") from error
    from playwright.sync_api import Error as PlaywrightError
    from playwright.sync_api import sync_playwright

    cookies = [c for c in platform_sessions.load_cookies("tiktok") if c.get("name") in TIKTOK_LOGIN_COOKIES]
    items: list[dict] = []

    def on_response(response) -> None:
        if "/api/post/item_list" not in response.url:
            return
        try:
            items.extend((response.json() or {}).get("itemList") or [])
        except Exception:  # empty / signed-out body
            pass

    with BROWSER_SLOTS:
        try:
            with sync_playwright() as playwright:
                browser = playwright.chromium.launch(channel=channel, headless=True)
                try:
                    version = browser.version
                    agent = (f"Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
                             f"Chrome/{version} Safari/537.36" + (f" Edg/{version}" if channel == "msedge" else ""))
                    html, picture = "", b""
                    for use_cookies in ((True, False) if cookies else (False,)):
                        context = browser.new_context(locale="en-US", viewport={"width": 1280, "height": 900}, user_agent=agent)
                        if use_cookies:
                            context.add_cookies([
                                {"name": c["name"], "value": c["value"], "domain": c.get("domain") or ".tiktok.com",
                                 "path": c.get("path") or "/", "secure": True}
                                for c in cookies
                            ])
                        page = context.new_page()
                        page.on("response", on_response)
                        try:
                            reply = page.goto(link.url, wait_until="domcontentloaded", timeout=timeout * 1000)
                        except PlaywrightError as error:
                            if "ERR_HTTP_RESPONSE_CODE_FAILURE" in str(error) and use_cookies:
                                context.close()
                                continue  # session cookies refused -> public view
                            raise
                        if reply is not None and reply.status == 429:
                            raise ProfileFetchError("TikTok is rate limiting (HTTP 429).", "rate_limited")
                        page.wait_for_timeout(2500)
                        html = page.content()
                        if "__UNIVERSAL_DATA_FOR_REHYDRATION__" not in html and use_cookies:
                            context.close()
                            continue
                        page.wait_for_timeout(2500)  # give the video list a chance (usually blocked headless)
                        profile = parse_tiktok_universal(html, link.handle)
                        if profile.avatar_url.startswith("https://"):
                            try:
                                got = context.request.get(profile.avatar_url, timeout=20000)
                                if got.ok and got.headers.get("content-type", "").startswith("image/"):
                                    picture = got.body()
                            except PlaywrightError:
                                pass
                        context.close()
                        profile.picture_bytes = picture
                        captions = [str(item.get("desc") or "") for item in items[:5]]
                        profile.captions = [caption for caption in captions if caption.strip()]
                        profile.audio_hints = [
                            ("creator's original sound" if (item.get("music") or {}).get("original") else "licensed music track")
                            for item in items[:5] if str(item.get("desc") or "").strip()
                        ]
                        return profile
                    raise ProfileFetchError("TikTok didn't load the profile (HTTP 403 / verification). Try again later.", "rate_limited")
                finally:
                    browser.close()
        except ProfileFetchError:
            raise
        except PlaywrightError as error:
            raise ProfileFetchError(f"The browser could not open TikTok ({str(error).splitlines()[0][:120]}).", "network") from error


# ---------------------------------------------------------------- YouTube
def _yt_initial_data(html: str) -> dict:
    match = re.search(r"var ytInitialData = (\{.*?\});</script>", html, re.S) or re.search(
        r'window\["ytInitialData"\] = (\{.*?\});', html, re.S)
    if not match:
        return {}
    try:
        return json.loads(match.group(1))
    except ValueError:
        return {}


def _walk(node, key: str):
    if isinstance(node, dict):
        for name, value in node.items():
            if name == key:
                yield value
            yield from _walk(value, key)
    elif isinstance(node, list):
        for value in node:
            yield from _walk(value, key)


def parse_youtube_channel(html: str, link: ParsedLink) -> CreatorProfile:
    data = _yt_initial_data(html)
    meta = (data.get("metadata") or {}).get("channelMetadataRenderer") or {}
    if not meta:
        if "This channel does not exist" in html or "404 Not Found" in html:
            raise ProfileFetchError(f"{link.display_handle} was not found on YouTube.", "not_found")
        raise ProfileFetchError("YouTube didn't return channel data (consent / verification page).", "rate_limited")
    vanity = str(meta.get("vanityChannelUrl") or "")
    handle_match = re.search(r"/@([^/?#]+)", vanity)
    handle = handle_match.group(1) if handle_match else (link.store_username or str(meta.get("externalId") or ""))
    followers_text, videos_text = "", ""
    header = data.get("header") or {}
    for part in _walk(header, "metadataParts"):
        for item in part if isinstance(part, list) else []:
            text = str(((item or {}).get("text") or {}).get("content") or "")
            if "subscriber" in text.lower() and not followers_text:
                followers_text = text
            elif re.search(r"\bvideos?\b", text.lower()) and not videos_text:
                videos_text = text
    if not followers_text:  # older c4TabbedHeaderRenderer
        for value in _walk(header, "subscriberCountText"):
            followers_text = str((value or {}).get("simpleText") or "") if isinstance(value, dict) else ""
            if followers_text:
                break
    thumbs = ((meta.get("avatar") or {}).get("thumbnails")) or []
    avatar = str(thumbs[-1].get("url") or "") if thumbs else ""
    count_text = followers_text.split(" ")[0] if followers_text else ""
    return CreatorProfile(
        platform="youtube",
        handle=handle.lower() if handle_match else handle,
        display_name=str(meta.get("title") or ""),
        bio=str(meta.get("description") or ""),
        followers=parse_count(count_text) if count_text else None,
        followers_text=count_text,
        posts_count=parse_count(videos_text.split(" ")[0]) if videos_text else None,
        profile_url=f"https://www.youtube.com/@{handle}" if handle_match else link.url,
        avatar_url=avatar,
        is_verified="Verified" in json.dumps(header)[:20000],
    )


def youtube_video_titles(html: str, limit: int = 5) -> list[str]:
    data = _yt_initial_data(html)
    titles: list[str] = []
    for renderer in _walk(data, "videoRenderer"):
        runs = ((renderer or {}).get("title") or {}).get("runs") or []
        text = "".join(str(run.get("text") or "") for run in runs).strip()
        if text and text not in titles:
            titles.append(text)
        if len(titles) >= limit:
            return titles
    for lockup in _walk(data, "lockupMetadataViewModel"):
        text = str(((lockup or {}).get("title") or {}).get("content") or "").strip()
        if text and text not in titles:
            titles.append(text)
        if len(titles) >= limit:
            break
    return titles


def fetch_youtube(link: ParsedLink) -> CreatorProfile:
    profile = None
    for _attempt in range(3):  # YouTube A/B-tests the header; some variants omit the subscriber line
        _status, _url, html = _http_get(link.url + ("" if "?" in link.url else "?hl=en&gl=US"))
        profile = parse_youtube_channel(html, link)
        if profile.followers is not None:
            break
    try:
        _s, _u, videos_html = _http_get(link.url.rstrip("/") + "/videos?hl=en&gl=US")
        profile.captions = youtube_video_titles(videos_html)
    except ProfileFetchError:
        profile.captions = []
    if profile.avatar_url:
        try:
            profile.picture_bytes = download_picture(profile.avatar_url, "https://www.youtube.com/")
        except ProfileFetchError:
            pass
    return profile


# ---------------------------------------------------------------- Facebook
def parse_facebook_page(html: str, link: ParsedLink) -> CreatorProfile:
    marker = html.find('"profile_social_context"')
    if marker < 0:
        if 'id="login_form"' in html or "/login/?next" in html[:20000]:
            raise ProfileFetchError("Facebook asked for a login — refresh the Facebook cookies in Settings.", "login_required")
        if "This content isn't available" in html or "This page isn't available" in html or "content_not_found" in html:
            raise ProfileFetchError(f"{link.display_handle} was not found on Facebook.", "not_found")
        raise ProfileFetchError("Facebook didn't return this page's profile data.", "error")
    before = html[max(0, marker - 8000):marker]
    names = re.findall(r'"name":"((?:[^"\\]|\\.){1,120})"', before)
    name = _js_unescape(names[-1]) if names else ""
    social = html[marker:marker + 4000]
    followers_text = ""
    texts = [_js_unescape(text) for text in re.findall(r'"text":"((?:[^"\\]|\\.){1,60})"', social)]
    for text in texts:
        if "follower" in text.lower():
            followers_text = text
            break
    if not followers_text:
        followers_text = next((text for text in texts if " like" in text.lower()), "")
    count_text = followers_text.split(" ")[0] if followers_text else ""
    bio_match = re.search(r'"best_description":\{"text":"((?:[^"\\]|\\.)*)"', html) or re.search(
        r'"profile_status_text":\{"text":"((?:[^"\\]|\\.)*)"', html)
    picture = re.search(r'"profilePicLarge":\{"uri":"((?:[^"\\]|\\.)+)"', html) or re.search(
        r'"profilePic160":\{"uri":"((?:[^"\\]|\\.)+)"', html)
    posts = []
    for text in re.findall(r'"message":\{[^{}]{0,120}"text":"((?:[^"\\]|\\.){10,600})"', html):
        value = _js_unescape(text).strip()
        if value and value not in posts:
            posts.append(value)
        if len(posts) >= 5:
            break
    return CreatorProfile(
        platform="facebook",
        handle=link.store_username,
        display_name=name,
        bio=_js_unescape(bio_match.group(1)) if bio_match else "",
        followers=parse_count(count_text) if count_text else None,
        followers_text=count_text,
        profile_url=link.url,
        avatar_url=_js_unescape(picture.group(1)) if picture else "",
        captions=posts,
    )


def fetch_facebook(link: ParsedLink) -> CreatorProfile:
    from app.services import platform_sessions

    cookies = platform_sessions.load_cookies("facebook")
    if not cookies:
        raise ProfileFetchError("Facebook isn't connected — save Facebook cookies in Settings > Platform Accounts.", "login_required")
    try:
        response = platform_sessions._request(
            platform_sessions.urllib_fetch, link.url, cookies, platform_sessions.NAVIGATE_HEADERS,
            stop=lambda location: any(part in location.lower() for part in ("/login", "/checkpoint")),
        )
    except platform_sessions.NetworkError as error:
        raise ProfileFetchError("Could not reach Facebook.", "network") from error
    if response.location and any(part in response.location.lower() for part in ("/login", "/checkpoint")):
        raise ProfileFetchError("Facebook asked for a login — refresh the Facebook cookies in Settings.", "login_required")
    if response.status == 404:
        raise ProfileFetchError(f"{link.display_handle} was not found on Facebook.", "not_found")
    if response.status == 429:
        raise ProfileFetchError("Facebook is rate limiting (HTTP 429).", "rate_limited")
    if response.status >= 500:
        raise ProfileFetchError(f"Facebook server error (HTTP {response.status}).", "network")
    profile = parse_facebook_page(response.body, link)
    if profile.avatar_url:
        try:
            profile.picture_bytes = download_picture(profile.avatar_url, "https://www.facebook.com/")
        except ProfileFetchError:
            pass
    return profile


FETCHERS = {"instagram": fetch_instagram, "tiktok": fetch_tiktok, "youtube": fetch_youtube, "facebook": fetch_facebook}


def fetch_profile(link: ParsedLink) -> CreatorProfile:
    """Blocking. Raises ProfileFetchError."""
    return FETCHERS[link.platform](link)
