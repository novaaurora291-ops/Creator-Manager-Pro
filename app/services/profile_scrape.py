"""v1.53.0 Clipro profile scraping ported into CMP (Qt-free, no import from Clipro).

Owner (2026-12-19): an Online mix scrape showed only ~9-10 videos of a profile. Root causes found:
- Instagram: ``instagram_profile.fetch_with_session`` keeps ONLY the first timeline GraphQL response (12 posts, the
  videos among them = the 9-10 cards) and the public route returns the same first 12; nothing ever scrolled.
- Facebook: ``online_videos.list_facebook`` parses only the JSON embedded in the first screen of the /videos/ tab.
Clipro (``modules/instagram.py`` / ``modules/facebook.py`` ``extract_profile_links``, ``modules/facebook_edges.py``,
``core/url_normalize.py``, clipro @ ec6107c) opens the profile in a real browser with the saved session and SCROLLS
the grid until the cap is reached or the feed ends, reading the links from the page and the counts from the GraphQL
responses the page loads. That logic is ported here:

- ``clean_url`` / ``url_key``: Clipro ``core/url_normalize`` (tracking parameters dropped, per-site rules).
- ``profile_tab_url(platform, url)``: profile vs tab URL formats per platform. Every Online mix scrape reads the
  creator's VIDEO tab: Instagram ``instagram.com/<user>/reels/`` (from ``/<user>``, ``/@<user>``, ``/<user>/reels``,
  ``/<user>/tagged`` ...), Facebook ``facebook.com/<page>/reels/`` (``/videos`` / ``/reels`` / ``/posts`` / ``/about``
  stripped; ``profile.php?id=N`` -> ``profile.php?id=N&sk=reels_tab``), TikTok ``tiktok.com/@user`` (a video / query
  stripped), YouTube the channel base (``/videos`` -> ``/shorts`` -> ``/streams`` are walked by online_videos).
- ``is_single_video_url(platform, url)``: Clipro's single-post patterns (a profile scrape never starts from one).
- ``scrape_instagram(...)``: Clipro Instagram scroll (Phase 1): grid anchors ``/p/`` / ``/reel/`` in page order,
  likes / views / caption / is_video from graphql + ``/api/v1/`` responses and embedded JSON (``_walk``), scroll
  ``mouse.wheel(3000)`` + ``scrollBy(1500)``, stop at the cap or after 8 rounds without new posts and 4 without page
  growth, login / rate-limit detection. Not ported: Clipro's per-reel caption pool (CMP's stats pass reads counts
  later; the caption comes from the payload when it has one).
- ``scrape_facebook(...)``: Clipro Facebook scroll with ``FacebookEdgeStore`` (aggregated_fb_shorts edges: views,
  likes, comments, caption per reel) + the DOM link scan (``/reel/<id>``, ``/videos/<id>``, ``watch?v=``). Not
  ported: Clipro's per-reel page probe (``facebook_capture`` 2,000 lines) - missing counts stay unknown and the
  stats pass fills them.

Cookies: the saved Platform Accounts session (DPAPI store) is put into the browser context in memory only - never
written to a file or logged (AGENTS rule 5). Browser: the installed Edge / Chrome (``browser_runtime``), headless.
"""

from __future__ import annotations

import json
import re
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

SCROLL_LIMIT = 400                 # safety: scroll rounds per run (Clipro 9999; the cap stops it first)
NO_NEW_ROUNDS = 8                  # Clipro: stop after 8 rounds without new posts ...
NO_GROWTH_ROUNDS = 4               # ... and 4 rounds without the page growing
USER_AGENT = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
              "Chrome/131.0.0.0 Safari/537.36")


class ScrapeBlocked(RuntimeError):
    """Login needed / session expired / rate-limited. ``kind`` = login_required | rate_limited | browser."""

    def __init__(self, message: str, kind: str = "login_required"):
        super().__init__(message)
        self.kind = kind


# ---------------------------------------------------------------- URL formats (Clipro core/url_normalize)
_TRAIL = ".,;:!?)]}>'\"`"
_LEAD = "(<[{'\"`"
_KNOWN = ("youtube.com", "youtu.be", "tiktok.com", "instagram.com", "facebook.com", "fb.watch", "fb.com")


def _site(host: str) -> str:
    host = (host or "").lower()
    for domain in _KNOWN:
        if host == domain or host.endswith("." + domain):
            return domain
    return ""


def _keep(query: str, names: tuple) -> str:
    pairs = parse_qsl(query, keep_blank_values=False)
    out = []
    for name in names:
        for key, value in pairs:
            if key == name:
                out.append((key, value))
                break
    return urlencode(out, safe=":/@")


def clean_url(url: str) -> str:
    """Clipro clean_url: the same link without tracking / extra query strings (host never changed)."""
    text = (url or "").strip().lstrip(_LEAD).rstrip(_TRAIL).strip()
    if not text:
        return text
    if not re.match(r"^[a-z][a-z0-9+.-]*://", text, re.I):
        if _site(text.split("/", 1)[0].lower().split(":")[0]):
            text = "https://" + text
        else:
            return text
    try:
        parts = urlsplit(text)
    except ValueError:
        return text
    site = _site(parts.hostname or "")
    if not site:
        return text
    path, query, low = parts.path, parts.query, parts.path.lower()
    if site in ("facebook.com", "fb.com"):
        if low.startswith("/share/"):
            return text
        if low.rstrip("/") == "/profile.php":
            query = _keep(query, ("id", "sk"))
        elif low.startswith("/watch") or low.rstrip("/").endswith("video.php"):
            query = _keep(query, ("v",))
        elif low.rstrip("/") in ("/story.php", "/permalink.php"):
            query = _keep(query, ("story_fbid", "id"))
        else:
            query = ""
    elif site == "youtube.com":
        if low.rstrip("/") == "/watch":
            query = _keep(query, ("v",))
        elif low.rstrip("/") == "/playlist":
            query = _keep(query, ("list",))
        else:
            query = ""
    else:
        query = ""
    return urlunsplit((parts.scheme.lower(), parts.netloc, path, query, ""))


_SINGLE = {
    "instagram": [r"instagram\.com/(?:p|reels?|tv)/[\w-]+", r"instagram\.com/[\w.]+/(?:p|reels?|tv)/[\w-]+"],
    "facebook": [r"facebook\.com/watch/?\?v=\d+", r"facebook\.com/watch/live/?\?v=\d+",
                 r"facebook\.com/(?:video\.php|video/video\.php)\?.*v=\d+", r"facebook\.com/[\w.]+/videos/\d+",
                 r"facebook\.com/[\w.]+/posts/(?:pfbid[A-Za-z0-9]+|\d+)", r"facebook\.com/reel/\d+",
                 r"facebook\.com/share/(?:v|r)/[\w-]+", r"facebook\.com/[\w.]+/reels/\d+",
                 r"facebook\.com/story\.php\?.*story_fbid=", r"facebook\.com/permalink\.php\?.*story_fbid=",
                 r"fb\.watch/[A-Za-z0-9]+"],
    "tiktok": [r"tiktok\.com/@[\w.]+/(?:video|photo)/\d+", r"vm\.tiktok\.com/\w+", r"vt\.tiktok\.com/\w+",
               r"tiktok\.com/t/\w+"],
    "youtube": [r"youtube\.com/watch\?.*v=[\w-]+", r"youtube\.com/shorts/[\w-]+", r"youtu\.be/[\w-]+"],
}


def is_single_video_url(platform: str, url: str) -> bool:
    """Clipro's single video / post patterns (a profile scrape must not start from one)."""
    return any(re.search(pattern, url or "", re.I) for pattern in _SINGLE.get(platform, ()))


_IG_RESERVED = {"p", "reel", "reels", "tv", "explore", "stories", "accounts", "direct", "about", "legal"}
_FB_TABS = ("videos", "reels", "posts", "about", "photos", "videos_by", "reels_tab", "featured", "live_videos")


def instagram_username(url: str) -> str:
    match = re.search(r"instagram\.com/@?([A-Za-z0-9_.]+)", url or "", re.I)
    name = match.group(1) if match else str(url or "").strip().lstrip("@").strip("/")
    return "" if name.lower() in _IG_RESERVED else name


def profile_tab_url(platform: str, url: str) -> str:
    """The URL a profile scrape opens (see the module doc). Unknown input is returned cleaned."""
    url = clean_url(url)
    if platform == "instagram":
        name = instagram_username(url)
        return f"https://www.instagram.com/{name}/reels/" if name else url
    if platform == "facebook":
        parts = urlsplit(url)
        if parts.path.lower().rstrip("/") == "/profile.php":
            ident = dict(parse_qsl(parts.query)).get("id", "")
            return f"https://www.facebook.com/profile.php?id={ident}&sk=reels_tab" if ident else url
        segments = [s for s in parts.path.split("/") if s]
        while segments and segments[-1].lower() in _FB_TABS:
            segments.pop()
        if not segments:
            return url
        host = parts.netloc if parts.netloc else "www.facebook.com"
        host = re.sub(r"^(?:m|mobile|mbasic|web)\.", "www.", host, flags=re.I)
        return f"https://{host}/{'/'.join(segments)}/reels/"
    if platform == "tiktok":
        match = re.search(r"tiktok\.com/(@[\w.]+)", url, re.I)
        return f"https://www.tiktok.com/{match.group(1)}" if match else url
    if platform == "youtube":
        base = url.split("?")[0].rstrip("/")
        parts = base.split("/")
        if parts and parts[-1].lower() in ("videos", "shorts", "streams", "featured", "playlists", "live",
                                           "community", "about", "podcasts"):
            base = "/".join(parts[:-1])
        return base
    return url


# ---------------------------------------------------------------- Instagram payload walk (Clipro modules/instagram)
_GRID_HREF_RE = re.compile(r"(?:instagram\.com)?/(?:[\w.]+/)?(?:p|reels?)/([A-Za-z0-9_-]+)", re.I)
VIEW_KEYS = ("play_count", "video_view_count", "view_count", "ig_play_count")
MERGE_KEYS = ("likes", "views", "caption", "is_video", "thumbnail")


def _int_or_none(value):
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    return value


def _ig_caption(node: dict):
    cap = node.get("caption")
    if isinstance(cap, dict) and isinstance(cap.get("text"), str) and cap["text"].strip():
        return cap["text"]
    if isinstance(cap, str) and cap.strip():
        return cap
    edges = (node.get("edge_media_to_caption") or {}).get("edges") if isinstance(
        node.get("edge_media_to_caption"), dict) else None
    if isinstance(edges, list) and edges and isinstance(edges[0], dict):
        text = (edges[0].get("node") or {}).get("text")
        if isinstance(text, str) and text.strip():
            return text
    return None


def _ig_node(node) -> tuple[str, dict] | None:
    """Clipro _extract_from_node: shortcode -> likes / views / is_video (+ caption / thumbnail for CMP)."""
    if not isinstance(node, dict):
        return None
    code = node.get("shortcode") or node.get("code")
    if not isinstance(code, str) or not code:
        return None
    likes = _int_or_none(node.get("like_count"))
    if likes is None:
        for key in ("edge_media_preview_like", "edge_liked_by"):
            if isinstance(node.get(key), dict):
                likes = _int_or_none(node[key].get("count"))
                if likes is not None:
                    break
    views = None
    for key in VIEW_KEYS:
        views = _int_or_none(node.get(key))
        if views is not None:
            break
    if node.get("video_versions") or node.get("is_video") is True or node.get("media_type") == 2 or \
            node.get("product_type") == "clips":
        is_video = True
    elif node.get("is_video") is False or node.get("media_type") in (1, 8):
        is_video = False
    else:
        is_video = None
    thumb = None
    candidates = (node.get("image_versions2") or {}).get("candidates") if isinstance(
        node.get("image_versions2"), dict) else None
    if isinstance(candidates, list) and candidates and isinstance(candidates[0], dict):
        thumb = candidates[0].get("url")
    thumb = thumb or node.get("display_url") or node.get("thumbnail_src")
    caption = _ig_caption(node)
    if likes is None and views is None and is_video is None and caption is None:
        return None
    return code, {"likes": likes, "views": views, "caption": caption, "is_video": is_video,
                  "thumbnail": thumb if isinstance(thumb, str) else None}


def ig_walk(obj, counts: dict, depth: int = 0) -> None:
    """Clipro _walk: merge every media node of a JSON tree into ``counts`` by shortcode (first value wins)."""
    if depth > 60:
        return
    if isinstance(obj, dict):
        record = _ig_node(obj)
        if record:
            code, data = record
            old = counts.get(code)
            if old is None:
                counts[code] = data
            else:
                for key in MERGE_KEYS:
                    if old.get(key) is None:
                        old[key] = data.get(key)
        for value in obj.values():
            ig_walk(value, counts, depth + 1)
    elif isinstance(obj, list):
        for item in obj:
            ig_walk(item, counts, depth + 1)


def _ig_response(response, counts: dict) -> None:
    try:
        url = response.url or ""
        if "graphql" not in url and "/api/v1/" not in url:
            return
        ig_walk(response.json(), counts)
    except Exception:  # noqa: BLE001 - a non-JSON / streamed body
        return


def _ig_html_blobs(page, counts: dict) -> None:
    try:
        blobs = page.query_selector_all('script[type="application/json"]')
    except Exception:  # noqa: BLE001
        return
    for blob in blobs:
        try:
            text = blob.inner_text()
        except Exception:  # noqa: BLE001
            continue
        if "shortcode" not in text and '"code"' not in text:
            continue
        try:
            ig_walk(json.loads(text), counts)
        except Exception:  # noqa: BLE001
            continue


def _ig_collect(page, ordered: list, seen: set) -> None:
    """Clipro _collect_grid_posts: newly visible /p/ and /reel/ links in page order."""
    try:
        anchors = page.query_selector_all("a[href]")
    except Exception:  # noqa: BLE001
        return
    for anchor in anchors:
        try:
            href = anchor.get_attribute("href") or ""
        except Exception:  # noqa: BLE001
            continue
        match = _GRID_HREF_RE.search(href)
        if not match or match.group(1) in seen:
            continue
        code = match.group(1)
        seen.add(code)
        kind = "reel" if re.search(r"/reels?/", href, re.I) else "p"
        ordered.append((code, kind))


# ---------------------------------------------------------------- Facebook edges (Clipro modules/facebook_edges)
def parse_compact(value):
    """1234, '1,234', '1.2K', '3M' -> int; None when not a count."""
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return int(value)
    if not isinstance(value, str):
        return None
    match = re.fullmatch(r"(\d[\d,]*(?:\.\d+)?)\s*([KMB])?", value.replace("\u00a0", " ").strip(), re.I)
    if not match:
        return None
    number = float(match.group(1).replace(",", ""))
    return int(number * {"K": 1_000, "M": 1_000_000, "B": 1_000_000_000}.get((match.group(2) or "").upper(), 1))


def _recursive_count(obj, keys: set, depth: int = 0):
    if depth > 20:
        return None
    if isinstance(obj, dict):
        for key in keys:
            if key in obj:
                value = obj.get(key)
                parsed = parse_compact(value.get("count")) if isinstance(value, dict) else parse_compact(value)
                if parsed is not None:
                    return parsed
        for value in obj.values():
            found = _recursive_count(value, keys, depth + 1)
            if found is not None:
                return found
    elif isinstance(obj, list):
        for item in obj:
            found = _recursive_count(item, keys, depth + 1)
            if found is not None:
                return found
    return None


def _digits(value) -> str | None:
    value = str(value) if isinstance(value, int) else value
    return value if isinstance(value, str) and value.isdigit() else None


def _story_video_id(story: dict):
    tracking = story.get("tracking")
    if isinstance(tracking, str):
        try:
            payload = json.loads(tracking)
        except ValueError:
            payload = None
        if isinstance(payload, dict):
            found = _digits(payload.get("video_id") or payload.get("top_level_post_id"))
            if found:
                return found
    if isinstance(story.get("video"), dict):
        found = _digits(story["video"].get("id"))
        if found:
            return found
    for attachment in story.get("attachments") or []:
        if isinstance(attachment, dict) and isinstance(attachment.get("media"), dict):
            found = _digits(attachment["media"].get("id"))
            if found:
                return found
    return None


_VIEW_KEYS = {"play_count", "play_count_reduced", "video_view_count", "view_count"}
_LIKE_KEYS = {"unified_reactors", "likers", "aggregated_reaction_count", "ig_reaction_count", "reaction_count",
              "like_count", "total_reaction_count"}
_COMMENT_KEYS = {"total_comment_count", "comment_count", "comments_count", "aggregated_comment_count"}


def _fb_payloads(text: str) -> list:
    """GraphQL bodies: plain JSON, ``for(;;);`` prefixed, or one JSON per line."""
    text = (text or "").strip()
    if text.startswith("for(;;);"):
        text = text[len("for(;;);"):].lstrip()
    try:
        return [json.loads(text)]
    except ValueError:
        pass
    out = []
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("for(;;);"):
            line = line[len("for(;;);"):].lstrip()
        if not line:
            continue
        try:
            out.append(json.loads(line))
        except ValueError:
            continue
    return out


class FacebookEdgeStore:
    """Clipro FacebookEdgeStore: reel metadata keyed by video id, each Story parsed on its own (no mixing)."""

    def __init__(self):
        self.results: dict[str, dict] = {}
        self.order: list[str] = []

    def ingest(self, text: str) -> None:
        try:
            for payload in _fb_payloads(text):
                self._walk(payload)
            self._raw_fallback(text)
        except Exception:  # noqa: BLE001 - never raises
            pass

    def get(self, video_id: str, key: str):
        return (self.results.get(video_id) or {}).get(key)

    def _store(self, row: dict) -> None:
        old = self.results.get(row["video_id"])
        if old is None:
            self.results[row["video_id"]] = row
            self.order.append(row["video_id"])
            return
        for key, value in row.items():
            if key != "video_id" and old.get(key) in (None, "") and value not in (None, ""):
                old[key] = value

    def _merge_story(self, story: dict) -> None:
        video_id = _story_video_id(story)
        if not video_id:
            return
        views = None
        for attachment in story.get("attachments") or []:
            media = attachment.get("media") if isinstance(attachment, dict) else None
            if isinstance(media, dict):
                for key in ("play_count", "play_count_reduced", "video_view_count", "view_count"):
                    views = parse_compact(media.get(key))
                    if views is not None:
                        break
            if views is not None:
                break
        if views is None:
            views = _recursive_count(story, _VIEW_KEYS)
        message = story.get("message")
        caption = message.get("text") if isinstance(message, dict) else message if isinstance(message, str) else None
        self._store({"video_id": video_id, "views": views, "likes": _recursive_count(story, _LIKE_KEYS),
                     "comments": _recursive_count(story, _COMMENT_KEYS),
                     "caption": caption.strip() if isinstance(caption, str) and caption.strip() else None})

    def _walk(self, obj, depth: int = 0) -> None:
        if depth > 50:
            return
        if isinstance(obj, dict):
            aggregated = obj.get("aggregated_fb_shorts")
            if isinstance(aggregated, dict):
                for edge in aggregated.get("edges") or []:
                    if not isinstance(edge, dict):
                        continue
                    story = (edge.get("profile_reel_node") or {}).get("node") if isinstance(
                        edge.get("profile_reel_node"), dict) else None
                    if story is None and isinstance(edge.get("node"), dict):
                        nested = edge["node"].get("profile_reel_node")
                        story = nested.get("node") if isinstance(nested, dict) else None
                    if isinstance(story, dict):
                        self._merge_story(story)
            for value in obj.values():
                self._walk(value, depth + 1)
        elif isinstance(obj, list):
            for item in obj:
                self._walk(item, depth + 1)

    def _raw_fallback(self, text: str) -> None:
        marker = '"profile_reel_node"'
        if marker not in (text or ""):
            return
        for part in text.split(marker)[1:]:
            block = part[:500000]
            video_id = None
            for pattern in (r'\\"video_id\\":\\"(\d+)\\"', r'"video_id"\s*:\s*"(\d+)"',
                            r'"shareable_url"\s*:\s*"[^"]*?/reel\\?/(\d+)', r'"video"\s*:\s*\{\s*"id"\s*:\s*"(\d+)"'):
                match = re.search(pattern, block, re.I)
                if match:
                    video_id = match.group(1)
                    break
            if not video_id:
                continue
            row = {"video_id": video_id, "views": None, "likes": None, "comments": None, "caption": None}
            match = re.search(r'"play_count_reduced"\s*:\s*"([^"]+)"', block, re.I) or re.search(
                r'"(?:play_count|video_view_count|view_count)"\s*:\s*"?([\d.,KMB]+)', block, re.I)
            if match:
                row["views"] = parse_compact(match.group(1))
            match = re.search(r'"(?:unified_reactors|likers)"\s*:\s*\{\s*"count"\s*:\s*(\d+)', block, re.I)
            if match:
                row["likes"] = int(match.group(1))
            match = re.search(r'"(?:total_comment_count|comments_count|comment_count)"\s*:\s*(\d+)', block, re.I)
            if match:
                row["comments"] = int(match.group(1))
            self._store(row)


_FB_ID_PATTERNS = (r"/reel/(\d+)", r"/reels/(\d+)", r"/videos/(?:[\w.-]+/)?(\d+)", r"[?&]v=(\d+)")


def facebook_video_id(href: str) -> str:
    for pattern in _FB_ID_PATTERNS:
        match = re.search(pattern, href or "")
        if match:
            return match.group(1)
    return ""


def _fb_collect(page, ordered: list, links: dict) -> None:
    """Clipro capture.scan_dom: video / reel links in page order."""
    try:
        anchors = page.query_selector_all('a[href*="/videos/"], a[href*="/watch"], a[href*="/reel/"], '
                                          'a[href*="/reels/"]')
    except Exception:  # noqa: BLE001
        return
    for anchor in anchors:
        try:
            href = anchor.get_attribute("href") or ""
        except Exception:  # noqa: BLE001
            continue
        video_id = facebook_video_id(href)
        if not video_id:
            continue
        if video_id not in links:
            ordered.append(video_id)
            if href.startswith("/"):
                href = "https://www.facebook.com" + href
            base, _, query = href.partition("#")[0].partition("?")
            if base.rstrip("/").endswith("/watch"):
                links[video_id] = f"{base}?v={video_id}"
            else:
                links[video_id] = base if base.startswith("http") else f"https://www.facebook.com/reel/{video_id}/"


# ---------------------------------------------------------------- the scroll loop (shared)
def _cancelled(cancel) -> bool:
    try:
        return bool(cancel()) if callable(cancel) else bool(cancel is not None and cancel.is_set())
    except Exception:  # noqa: BLE001
        return False


def scroll_collect(page, collect, count, cap: int, cancel=None, progress=None, wait_ms: int = 2200,
                   max_rounds: int = SCROLL_LIMIT, after_scroll=None) -> bool:
    """Clipro's scroll loop: collect, stop at ``cap``; scroll (wheel 3000 + scrollBy 1500), wait; end after
    ``NO_NEW_ROUNDS`` rounds without new items AND ``NO_GROWTH_ROUNDS`` without page growth. Returns True when the
    feed ended (complete), False when the cap / cancel / round limit stopped it."""
    no_new = no_growth = 0
    previous_height = 0
    for _round in range(max_rounds):
        if _cancelled(cancel):
            return False
        before = count()
        collect()
        if progress is not None:
            try:
                progress(min(count(), cap))
            except Exception:  # noqa: BLE001
                pass
        if count() >= cap:
            return False
        no_new = no_new + 1 if count() == before else 0
        try:
            page.mouse.wheel(0, 3000)
        except Exception:  # noqa: BLE001
            pass
        try:
            page.evaluate("window.scrollBy(0, 1500)")
        except Exception:  # noqa: BLE001
            pass
        page.wait_for_timeout(wait_ms)
        if after_scroll is not None:
            after_scroll()
        try:
            height = page.evaluate("document.body.scrollHeight")
        except Exception:  # noqa: BLE001
            height = previous_height
        no_growth = no_growth + 1 if height == previous_height else 0
        previous_height = height
        if no_new >= NO_NEW_ROUNDS and no_growth >= NO_GROWTH_ROUNDS:
            collect()
            return True
    return False


def _playwright_cookies(cookies, domain: str) -> list[dict]:
    out = []
    for cookie in cookies or []:
        name = cookie.get("name") if isinstance(cookie, dict) else getattr(cookie, "name", None)
        value = cookie.get("value") if isinstance(cookie, dict) else getattr(cookie, "value", None)
        if name and value is not None:
            out.append({"name": str(name), "value": str(value), "domain": domain, "path": "/", "secure": True})
    return out


def open_browser(cookies, domain: str):
    """(playwright manager, browser, context, page) - the installed Edge / Chrome, headless, cookies in memory."""
    from app.services.browser_runtime import BrowserUnavailable, require_browser

    try:
        channel, _path = require_browser()
    except BrowserUnavailable as error:
        raise ScrapeBlocked(str(error), "browser") from error
    from playwright.sync_api import sync_playwright

    manager = sync_playwright().start()
    try:
        browser = manager.chromium.launch(channel=channel, headless=True,
                                          args=["--disable-blink-features=AutomationControlled"])
        context = browser.new_context(user_agent=USER_AGENT, locale="en-US", viewport={"width": 1920, "height": 1080})
        jar = _playwright_cookies(cookies, domain)
        if jar:
            context.add_cookies(jar)
        page = context.new_page()
        page.add_init_script("Object.defineProperty(navigator, 'webdriver', {get: () => undefined});")
    except Exception:
        manager.stop()
        raise
    return manager, browser, context, page


def _close(manager, browser) -> None:
    for action in (lambda: browser.close(), lambda: manager.stop()):
        try:
            action()
        except Exception:  # noqa: BLE001
            pass


_LOGGED_IN = {
    "instagram": ('svg[aria-label="Home"]', 'a[href*="/direct/inbox"]', 'div[role="navigation"]'),
    "facebook": ('div[role="navigation"] a[href*="/me"]', 'div[aria-label="Facebook"] a[aria-current]',
                 'div[role="navigation"]'),
}
_LOGIN_FORM = {"instagram": 'input[name="username"]', "facebook": 'input[name="email"]'}
_HOME = {"instagram": "https://www.instagram.com/", "facebook": "https://www.facebook.com/"}


def verify_session(page, platform: str, wait_ms: int = 3000) -> None:
    """Clipro: open the home page first and confirm a logged-in element; a login form / redirect = expired."""
    page.goto(_HOME[platform], wait_until="domcontentloaded", timeout=30000)
    page.wait_for_timeout(wait_ms)
    landed = (page.url or "").lower()
    name = "Instagram" if platform == "instagram" else "Facebook"
    if "/login" in landed or "checkpoint" in landed or page.query_selector(_LOGIN_FORM[platform]) is not None or \
            not any(page.query_selector(selector) for selector in _LOGGED_IN[platform]):
        raise ScrapeBlocked(f"The saved {name} session has expired - save fresh {name} cookies in Settings > "
                            "Platform Accounts", "login_required")


def has_session(platform: str, cookies) -> bool:
    """Clipro's pre-flight: Instagram needs ``sessionid``, Facebook ``c_user`` + ``xs``."""
    names = {c.get("name") if isinstance(c, dict) else getattr(c, "name", "") for c in cookies or []}
    return "sessionid" in names if platform == "instagram" else {"c_user", "xs"} <= names


# ---------------------------------------------------------------- Instagram
def run_instagram(page, url: str, cap: int, cancel=None, progress=None, wait_ms: int = 2200) -> tuple[list[dict], bool]:
    """The Clipro Instagram scroll on an open page. Returns (items in grid order, complete)."""
    counts: dict[str, dict] = {}
    page.on("response", lambda response: _ig_response(response, counts))
    page.goto(url, wait_until="domcontentloaded", timeout=45000)
    page.wait_for_timeout(4000)
    landed = page.url or ""
    if "/accounts/login" in landed or page.query_selector('input[name="username"]') is not None:
        raise ScrapeBlocked("Instagram asked for a login - save fresh Instagram cookies in Settings > Platform "
                            "Accounts", "login_required")
    if re.match(r"https?://www\.instagram\.com/?(?:[?#].*)?$", landed):
        raise ScrapeBlocked("Instagram is limiting this account for now (the profile bounced to the home feed) - "
                            "try again later", "rate_limited")
    _ig_html_blobs(page, counts)
    ordered: list[tuple[str, str]] = []
    seen: set[str] = set()
    complete = scroll_collect(page, lambda: _ig_collect(page, ordered, seen), lambda: len(ordered), cap, cancel,
                              progress, wait_ms, after_scroll=lambda: _ig_html_blobs(page, counts))
    _ig_html_blobs(page, counts)
    items = []
    for code, kind in ordered[:cap]:
        data = counts.get(code) or {}
        link = f"https://www.instagram.com/{'reel' if kind == 'reel' else 'p'}/{code}/"
        items.append({"id": code, "url": link, "views": data.get("views"), "likes": data.get("likes"),
                      "caption": data.get("caption") or "", "thumbnail": data.get("thumbnail") or "",
                      "is_video": True if kind == "reel" else data.get("is_video")})
    return items, complete


def scrape_instagram(url: str, cap: int, cookies, cancel=None, progress=None) -> tuple[list[dict], bool]:
    """Instagram reels tab of ``url`` (profile_tab_url) with the saved session. Raises ScrapeBlocked."""
    if not has_session("instagram", cookies):
        raise ScrapeBlocked("Instagram needs your session to scroll a profile - save the Instagram cookies in "
                            "Settings > Platform Accounts", "login_required")
    manager, browser, _context, page = open_browser(cookies, ".instagram.com")
    try:
        verify_session(page, "instagram")
        return run_instagram(page, profile_tab_url("instagram", url), cap, cancel, progress)
    finally:
        _close(manager, browser)


# ---------------------------------------------------------------- Facebook
def facebook_videos_tab_url(reels_url: str) -> str:
    """v1.54.1 the page's /videos/ tab for a reels tab URL (``profile.php?id=N&sk=reels_tab`` -> ``sk=videos``)."""
    if "sk=reels_tab" in reels_url:
        return reels_url.replace("sk=reels_tab", "sk=videos")
    base = reels_url.split("?")[0].rstrip("/")
    if base.lower().endswith("/reels"):
        base = base[: -len("/reels")]
    return base + "/videos/"


def _fb_video_nodes(text: str, url: str, rows: dict) -> None:
    """v1.54.1 /videos/ tab: views / likes / date of the video nodes in one body (the page HTML or a GraphQL reply),
    read with the parser the HTTP route uses (``online_videos.parse_facebook_videos``). Never raises."""
    try:
        from app.services.online_videos import parse_facebook_videos

        for video in parse_facebook_videos(text or "", url, 100000):
            old = rows.get(video.video_id)
            if old is None or (old.views is None and video.views is not None):
                rows[video.video_id] = video
    except Exception:  # noqa: BLE001
        pass


def run_facebook(page, url: str, cap: int, cancel=None, progress=None, wait_ms: int = 1800) -> tuple[list[dict], bool]:
    """The Clipro Facebook scroll on an open page. Returns (items in page order, complete).

    v1.54.1: on a /videos/ tab (pages without a Reels tab, e.g. NASA) the counts come from the video nodes of the page
    HTML and the GraphQL replies (the reel edge store has nothing there)."""
    edges = FacebookEdgeStore()
    videos_tab = "/videos" in url.split("?")[0].lower() or "sk=videos" in url
    nodes: dict = {}

    def on_response(response) -> None:
        try:
            if "graphql" in (response.url or "").lower():
                text = response.text()
                edges.ingest(text)
                if videos_tab:
                    _fb_video_nodes(text, url, nodes)
        except Exception:  # noqa: BLE001
            pass

    page.on("response", on_response)
    page.goto(url, wait_until="domcontentloaded", timeout=60000)
    page.wait_for_timeout(4500)
    landed = (page.url or "").lower()
    if "/checkpoint" in landed or ("/login" in landed and "next=" in landed):
        raise ScrapeBlocked("Facebook asked for a login - save fresh Facebook cookies in Settings > Platform "
                            "Accounts", "login_required")
    try:
        edges.ingest(page.content())          # the first reel grid is embedded in the page HTML
    except Exception:  # noqa: BLE001
        pass
    ordered: list[str] = []
    links: dict[str, str] = {}
    complete = scroll_collect(page, lambda: _fb_collect(page, ordered, links), lambda: len(ordered), cap, cancel,
                              progress, wait_ms)
    if videos_tab:
        try:
            _fb_video_nodes(page.content(), url, nodes)
        except Exception:  # noqa: BLE001
            pass
    items = []
    for video_id in ordered[:cap]:
        node = nodes.get(video_id)
        views = edges.get(video_id, "views")
        likes = edges.get(video_id, "likes")
        items.append({"id": video_id, "url": links.get(video_id) or f"https://www.facebook.com/reel/{video_id}/",
                      "views": views if views is not None else getattr(node, "views", None),
                      "likes": likes if likes is not None else getattr(node, "likes", None),
                      "comments": edges.get(video_id, "comments"),
                      "caption": edges.get(video_id, "caption") or getattr(node, "title", "") or "",
                      "thumbnail": getattr(node, "thumbnail_url", "") or "", "published": getattr(node, "published", "")})
    return items, complete


def scrape_facebook(url: str, cap: int, cookies, cancel=None, progress=None) -> tuple[list[dict], bool]:
    """Facebook reels tab of ``url`` (profile_tab_url) with the saved session (Clipro needs c_user + xs; logged out
    Facebook shows only the first screen, which the HTTP route already reads). Raises ScrapeBlocked."""
    if not has_session("facebook", cookies):
        raise ScrapeBlocked("Facebook needs your session to scroll a page - save the Facebook cookies in Settings > "
                            "Platform Accounts", "login_required")
    manager, browser, _context, page = open_browser(cookies, ".facebook.com")
    try:
        verify_session(page, "facebook")
        tab = profile_tab_url("facebook", url)
        items, complete = run_facebook(page, tab, cap, cancel, progress)
        if not items and not _cancelled(cancel):
            # v1.54.1 (real test, NASA): a page without a Reels tab shows an empty /reels/ grid - scroll its /videos/
            # tab instead of falling back to the HTTP route's first screen (21 videos for Top 30).
            items, complete = run_facebook(page, facebook_videos_tab_url(tab), cap, cancel, progress)
        return items, complete
    finally:
        _close(manager, browser)

