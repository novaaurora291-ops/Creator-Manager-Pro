"""YouTube channel sync for My Assets (v1.12.0) — public RSS only, no API key.

`sync_asset(store, asset_id)` reads the channel's public uploads feed
(``https://www.youtube.com/feeds/videos.xml?channel_id=UC...``, latest 15 uploads) and saves, per video, one dated
snapshot in library_store (`video_snapshots`): title, publish date, views (``None`` when the feed has no count),
likes, the feed URL as its source and the UTC capture time. Nothing is ever overwritten, so a 24h gain is the
difference between two dated snapshots of the same video.

A failed sync (network, HTTP, bad XML) keeps the last saved snapshots and marks the asset ``Stale`` with the error.
Subscribers / channel total views are not in the RSS feed, so the sync never invents them; they are only shown
when a source saved them in `asset_metrics`.
"""

import re
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Callable

FEED_URL = "https://www.youtube.com/feeds/videos.xml?channel_id={channel_id}"
SOURCE_NAME = "YouTube RSS"
USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) CreatorManagerPro/1.12"
TIMEOUT = 20
STATUS_OK, STATUS_STALE = "OK", "Stale"
GAIN_WINDOW = timedelta(hours=24)
GAIN_MAX_AGE = timedelta(hours=48)   # an "old" count older than this is not a 24h gain any more

_NS = {"a": "http://www.w3.org/2005/Atom", "yt": "http://www.youtube.com/xml/schemas/2015",
       "media": "http://search.yahoo.com/mrss/"}
_CHANNEL_ID = re.compile(r"\b(UC[0-9A-Za-z_-]{22})\b")

Fetcher = Callable[[str], str]


class YouTubeSyncError(Exception):
    pass


@dataclass(frozen=True)
class FeedVideo:
    video_id: str
    title: str
    published_at: str       # ISO 8601 from the feed (UTC offset kept)
    url: str
    views: int | None       # None = the feed had no view count
    likes: int | None


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def http_get(url: str) -> str:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept-Language": "en-US,en;q=0.8"})
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
            return response.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as error:
        raise YouTubeSyncError(f"HTTP {error.code} from {url}") from error
    except (urllib.error.URLError, TimeoutError, OSError) as error:
        raise YouTubeSyncError(f"Network error: {getattr(error, 'reason', error)}") from error


def extract_channel_id(text: str) -> str:
    """'UC…' id from a bare id or any /channel/UC… URL; '' when the text has none."""
    match = _CHANNEL_ID.search(text or "")
    return match.group(1) if match else ""


def resolve_channel_id(text: str, fetch: Fetcher = http_get) -> str:
    """Channel ID from an ID, a /channel/ URL, or a @handle / handle URL (reads the public channel page)."""
    text = (text or "").strip()
    found = extract_channel_id(text)
    if found:
        return found
    handle = text.rstrip("/").rsplit("/", 1)[-1] if "youtube.com" in text else text
    handle = handle.lstrip("@").strip()
    if not handle or not re.fullmatch(r"[0-9A-Za-z._-]{3,100}", handle):
        raise YouTubeSyncError("Not a YouTube channel ID, channel link or @handle")
    html = fetch(f"https://www.youtube.com/@{handle}")
    for pattern in (r'<link rel="canonical" href="https://www\.youtube\.com/channel/(UC[0-9A-Za-z_-]{22})"',
                    r'"externalId":"(UC[0-9A-Za-z_-]{22})"', r'"channelId":"(UC[0-9A-Za-z_-]{22})"'):
        match = re.search(pattern, html)
        if match:
            return match.group(1)
    raise YouTubeSyncError(f"Could not find the channel ID for @{handle}")


def _int_attr(element, name: str) -> int | None:
    if element is None:
        return None
    value = element.get(name)
    try:
        return int(value) if value not in (None, "") else None
    except ValueError:
        return None


def parse_feed(xml_text: str) -> tuple[str, list[FeedVideo]]:
    """(channel title, videos) from a YouTube Atom feed. Raises YouTubeSyncError on anything that is not a feed."""
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError as error:
        raise YouTubeSyncError(f"Feed is not valid XML: {error}") from error
    if root.tag != f"{{{_NS['a']}}}feed":
        raise YouTubeSyncError("Response is not a YouTube feed")
    title = root.findtext("a:title", "", _NS)
    videos = []
    for entry in root.findall("a:entry", _NS):
        video_id = entry.findtext("yt:videoId", "", _NS)
        if not video_id:
            continue
        link = entry.find("a:link", _NS)
        group = entry.find("media:group", _NS)
        community = group.find("media:community", _NS) if group is not None else None
        videos.append(FeedVideo(
            video_id=video_id,
            title=entry.findtext("a:title", "", _NS),
            published_at=entry.findtext("a:published", "", _NS),
            url=link.get("href", "") if link is not None else f"https://www.youtube.com/watch?v={video_id}",
            views=_int_attr(community.find("media:statistics", _NS) if community is not None else None, "views"),
            likes=_int_attr(community.find("media:starRating", _NS) if community is not None else None, "count"),
        ))
    return title, videos


@dataclass(frozen=True)
class SyncResult:
    ok: bool
    videos: int
    captured_at: str
    error: str = ""


def sync_asset(store, asset_id: int, fetch: Fetcher = http_get, now: Callable[[], str] = utc_now) -> SyncResult:
    """Sync one asset. Success saves snapshots + Last Sync; failure keeps old data and marks it Stale."""
    asset = store.get_asset(asset_id)
    if asset is None:
        raise YouTubeSyncError(f"Asset {asset_id} not found")
    captured_at = now()
    try:
        channel_id = extract_channel_id(asset.youtube_channel_id)
        if not channel_id:
            hint = asset.youtube_channel_id or asset.url or asset.handle
            if not hint:
                raise YouTubeSyncError("No YouTube Channel ID saved for this asset")
            channel_id = resolve_channel_id(hint, fetch)   # @handle saved: resolve once, then keep the UC id
            store.update_asset(asset_id, youtube_channel_id=channel_id)
        feed_url = FEED_URL.format(channel_id=channel_id)
        _title, videos = parse_feed(fetch(feed_url))
        store.save_video_snapshots(asset_id, [(v, feed_url) for v in videos], captured_at, SOURCE_NAME)
    except Exception as error:  # every failure keeps the last saved data
        message = str(error) or error.__class__.__name__
        store.update_asset(asset_id, sync_status=STATUS_STALE, sync_error=message, sync_attempt_at=captured_at)
        store.log_sync("YouTube", f"{asset.name}: {message}", "Failed")
        return SyncResult(False, 0, captured_at, message)
    store.update_asset(asset_id, sync_status=STATUS_OK, sync_error="", sync_attempt_at=captured_at,
                       last_sync_at=captured_at)
    store.log_sync("YouTube", f"{asset.name}: {len(videos)} videos from {SOURCE_NAME}", "Success")
    return SyncResult(True, len(videos), captured_at)


# --------------------------------------------------------------------------------------- read side (UI)
@dataclass(frozen=True)
class VideoPerformance:
    video_id: str
    title: str
    published_at: str
    url: str
    views: int | None
    captured_at: str
    source: str
    source_url: str
    gain_24h: int | None = None          # None = no pair of dated counts ~24h apart yet
    gain_since: str = ""                 # capture time of the older count used for the gain


def _parse(stamp: str) -> datetime | None:
    try:
        value = datetime.fromisoformat(stamp.replace("Z", "+00:00"))
    except (AttributeError, ValueError):
        return None
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def gain_24h(snapshots: list[dict]) -> tuple[int | None, str]:
    """(gain, older capture time) from one video's snapshots (any order). Needs the newest count and a count captured
    24-48 hours before it, both with views; otherwise (None, "")."""
    dated = [(s, _parse(s["captured_at"])) for s in snapshots if s.get("views") is not None]
    dated = [(s, t) for s, t in dated if t is not None]
    if len(dated) < 2:
        return None, ""
    dated.sort(key=lambda pair: pair[1])
    latest, latest_at = dated[-1]
    older = [(s, t) for s, t in dated if GAIN_WINDOW <= latest_at - t <= GAIN_MAX_AGE]
    if not older:
        return None, ""
    base, _ = older[-1]  # closest to 24h
    return latest["views"] - base["views"], base["captured_at"]


def recent_performance(store, asset_id: int, limit: int = 15) -> list[VideoPerformance]:
    """Latest snapshot per video (newest published first) with its 24h gain when available."""
    rows = []
    grouped = store.video_snapshots(asset_id)
    for video_id, snaps in grouped.items():
        latest = max(snaps, key=lambda s: (s["captured_at"], s["id"]))
        gain, since = gain_24h(snaps)
        rows.append(VideoPerformance(video_id, latest["title"], latest["published_at"], latest["url"], latest["views"],
                                     latest["captured_at"], latest["source"], latest["source_url"], gain, since))
    rows.sort(key=lambda r: r.published_at, reverse=True)
    return rows[:limit]


def format_local(stamp: str, fmt: str = "%d %b %Y, %I:%M %p") -> str:
    value = _parse(stamp)
    return value.astimezone().strftime(fmt) if value else "—"


def format_views(value: int | None) -> str:
    return "—" if value is None else f"{value:,}"
