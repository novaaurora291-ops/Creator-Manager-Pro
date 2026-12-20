"""v1.59.0 Channel insights (Qt-free): CMP's own analytics for a YouTube channel opened in the in-app browser.

Owner request 2026-12-20 (mockups mock_f1 / mock_f2): a "CMP Channel Insights" card under the channel header (like a
YouTube analytics extension), an outlier score + views/day on every video thumbnail, and a Details report
(7d / 30d / 90d, charts, a video table, Refresh, Export CSV). Everything comes from CMP's own reads - no extension,
no third-party service:

* ``list_channel``   - the channel's newest videos and Shorts (yt-dlp flat listing, one session, the Clipro options)
                       + the subscriber count yt-dlp reports for the channel tab;
* ``video_details``  - one video's views / likes / comments / upload date (yt-dlp, ``process=False``);
* ``gather``         - listing + details of the newest videos (a few in parallel), saved in ``channel_insights.db``;
* ``compute``        - the numbers the page shows (pure function of the saved rows, testable);
* ``InsightsStore``  - ``<data dir>/channel_insights.db``: videos per channel + one subscriber snapshot per day, so
                       the subscriber change appears once CMP has an older reading (never invented).

Outlier = a video's views / the median views of the channel's listed videos of the same kind (Shorts vs videos).
Estimated revenue / RPM are NOT shown: there is no reliable source for them.
"""

from __future__ import annotations

import re
import sqlite3
import statistics
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path

PER_TAB = 30                  # newest videos listed per tab (Videos, Shorts)
DETAIL_PER_TAB = 15           # of those, the newest N per kind get a per-video read (date, likes) ...
DETAIL_TOTAL = 30             # ... and up to this many when the channel has only one kind (a Shorts-only channel)
DETAIL_WORKERS = 4
STALE_S = 30 * 60             # cached insights older than this are refreshed in the background
RANGES = (7, 30, 90)
WEEKDAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")

_CHANNEL_RE = re.compile(r"^https?://(?:www\.|m\.)?youtube\.com/(@[^/?#]+|channel/UC[\w-]{20,}|c/[^/?#]+|user/[^/?#]+)"
                         r"(?:/([^/?#]*))?", re.I)
_NOT_CHANNEL_TABS = {"watch", "shorts", "playlist", "results", "feed", "post"}


# ---------------------------------------------------------------- channel URL
def channel_base(url: str) -> str:
    """``https://www.youtube.com/@name`` (or ``/channel/UC…``) when ``url`` is a YouTube CHANNEL page (any tab),
    else "" (a watch / shorts player page, search, home feed …)."""
    match = _CHANNEL_RE.match((url or "").strip())
    if not match:
        return ""
    ident = match.group(1)
    if ident.lower().startswith("@") and len(ident) < 2:
        return ""
    return f"https://www.youtube.com/{ident}"


def channel_key(base: str) -> str:
    return "youtube:" + base.rsplit("/", 1)[-1].lower() if base else ""


# ---------------------------------------------------------------- rows
@dataclass
class InsightVideo:
    key: str                       # youtube:<id>
    url: str
    title: str = ""
    thumb: str = ""
    kind: str = "video"            # video | short | live
    views: int | None = None
    likes: int | None = None
    comments: int | None = None
    published: str = ""            # yyyy-mm-dd ("" = not read yet)
    duration: float = 0.0
    position: int = 0              # order in the channel listing (0 = newest)
    read_at: float = 0.0           # time the per-video details were read (0 = listing only)


@dataclass
class ChannelData:
    base: str
    key: str
    title: str = ""
    followers: int | None = None
    updated_at: float = 0.0
    videos: list[InsightVideo] = field(default_factory=list)
    snapshots: list[tuple[str, int]] = field(default_factory=list)   # (yyyy-mm-dd, followers), oldest first
    error: str = ""


# ---------------------------------------------------------------- store
_SCHEMA = """
CREATE TABLE IF NOT EXISTS channels (
    channel TEXT PRIMARY KEY, base TEXT, title TEXT, followers INTEGER, updated_at REAL, error TEXT
);
CREATE TABLE IF NOT EXISTS channel_videos (
    channel TEXT, key TEXT, url TEXT, title TEXT, thumb TEXT, kind TEXT, views INTEGER, likes INTEGER,
    comments INTEGER, published TEXT, duration REAL, position INTEGER, read_at REAL,
    PRIMARY KEY (channel, key)
);
CREATE TABLE IF NOT EXISTS channel_snapshots (
    channel TEXT, day TEXT, followers INTEGER, PRIMARY KEY (channel, day)
);
"""


def db_path() -> Path:
    from app.storage.creator_store import data_dir

    return data_dir() / "channel_insights.db"


class InsightsStore:
    def __init__(self, path: Path | None = None):
        self.path = Path(path) if path else db_path()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        with self._connect() as db:
            db.executescript(_SCHEMA)

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.path, timeout=10)
        connection.row_factory = sqlite3.Row
        return connection

    def load(self, base: str) -> ChannelData | None:
        key = channel_key(base)
        with self._connect() as db:
            row = db.execute("SELECT * FROM channels WHERE channel = ?", (key,)).fetchone()
            if row is None:
                return None
            data = ChannelData(base=row["base"] or base, key=key, title=row["title"] or "", followers=row["followers"],
                               updated_at=row["updated_at"] or 0.0, error=row["error"] or "")
            for item in db.execute("SELECT * FROM channel_videos WHERE channel = ? ORDER BY position", (key,)):
                data.videos.append(InsightVideo(
                    key=item["key"], url=item["url"] or "", title=item["title"] or "", thumb=item["thumb"] or "",
                    kind=item["kind"] or "video", views=item["views"], likes=item["likes"], comments=item["comments"],
                    published=item["published"] or "", duration=item["duration"] or 0.0,
                    position=item["position"] or 0, read_at=item["read_at"] or 0.0))
            data.snapshots = [(r["day"], r["followers"]) for r in db.execute(
                "SELECT day, followers FROM channel_snapshots WHERE channel = ? ORDER BY day", (key,))]
        return data

    def save(self, data: ChannelData, today: date | None = None) -> None:
        today = today or date.today()
        with self._lock, self._connect() as db:
            db.execute("INSERT OR REPLACE INTO channels VALUES (?, ?, ?, ?, ?, ?)",
                       (data.key, data.base, data.title, data.followers, data.updated_at, data.error))
            if data.videos:
                db.execute("DELETE FROM channel_videos WHERE channel = ?", (data.key,))
                db.executemany("INSERT OR REPLACE INTO channel_videos VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)", [
                    (data.key, v.key, v.url, v.title, v.thumb, v.kind, v.views, v.likes, v.comments, v.published,
                     v.duration, v.position, v.read_at) for v in data.videos])
            if data.followers:
                db.execute("INSERT OR REPLACE INTO channel_snapshots VALUES (?, ?, ?)",
                           (data.key, today.isoformat(), int(data.followers)))
        data.snapshots = [(d, f) for d, f in data.snapshots if d != today.isoformat()]
        if data.followers:
            data.snapshots.append((today.isoformat(), int(data.followers)))
            data.snapshots.sort()


_store: InsightsStore | None = None


def insights_store() -> InsightsStore:
    global _store
    path = db_path()
    if _store is None or _store.path != path:
        _store = InsightsStore(path)
    return _store


# ---------------------------------------------------------------- reading (worker thread)
def _ov():
    from app.services import online_videos

    return online_videos


def list_channel(base: str, per_tab: int = PER_TAB, ydl_class=None, cookies=None, cancel=None
                 ) -> tuple[list[InsightVideo], int | None, str, str]:
    """Newest ``per_tab`` videos of the Videos and Shorts tabs -> (videos, followers, channel title, error)."""
    ov = _ov()
    try:
        ydl_class = ov._yt_dlp_class(ydl_class)
    except ImportError:
        return [], None, "", "yt-dlp is not installed (run RUN_APP.bat)"
    if cookies is None:
        try:
            from app.services import video_media

            cookies = video_media.platform_cookies("youtube")
        except Exception:  # noqa: BLE001
            cookies = []
    videos: list[InsightVideo] = []
    followers: int | None = None
    title = ""
    errors: list[str] = []
    seen: set[str] = set()
    try:
        with ov._ydl(ydl_class, ov.youtube_options(), cookies) as ydl:
            for tab in ("videos", "shorts"):
                if cancel is not None and cancel.is_set():
                    break
                try:
                    info = ov._lazy_listing(ydl, f"{base}/{tab}", per_tab)
                except Exception as exc:  # noqa: BLE001 - yt-dlp raises many types
                    errors.append(str(exc))
                    continue
                if not isinstance(info, dict):
                    continue
                if followers is None:
                    followers = ov._count(info.get("channel_follower_count"))
                title = title or str(info.get("channel") or info.get("uploader") or "")
                count = 0
                for tab_kind, entry in ov._youtube_walk(ydl, info, ov._tab_kind(tab)):
                    video = ov.entry_to_video(entry, "youtube", "", tab_kind or ov._tab_kind(tab))
                    if video is None or video.key in seen:
                        continue
                    seen.add(video.key)
                    videos.append(InsightVideo(video.key, video.url, video.title, video.thumbnail_url,
                                               video.kind or ("short" if tab == "shorts" else "video"), video.views,
                                               video.likes, video.comments, video.published, video.duration))
                    count += 1
                    if count >= per_tab:
                        break
    except Exception as exc:  # noqa: BLE001
        errors.append(str(exc))
    error = "" if videos else (ov.friendly_error(errors[0]) if errors else "no public videos on this channel")
    return videos, followers, title, error


def video_details(url: str, ydl_class=None, cookies=None) -> dict:
    """Views / likes / comments / upload date / duration of one video. Raises on failure."""
    ov = _ov()
    opts = ov.youtube_options()
    opts.pop("extractor_args", None)       # see online_videos.video_counts
    opts["extract_flat"] = False
    opts["ignoreerrors"] = False
    opts["ignore_no_formats_error"] = True
    with ov._ydl(ov._yt_dlp_class(ydl_class), opts, cookies or []) as ydl:
        try:
            data = ydl.extract_info(url, download=False, process=False)
        except TypeError:
            data = ydl.extract_info(url, download=False)
    data = data if isinstance(data, dict) else {}
    try:
        duration = float(data.get("duration") or 0)
    except (TypeError, ValueError):
        duration = 0.0
    return {"views": ov._count(data.get("view_count")), "likes": ov._count(data.get("like_count")),
            "comments": ov._count(data.get("comment_count")), "published": ov._date(data), "duration": duration,
            "title": str(data.get("title") or "")}


def channel_followers(base: str) -> int | None:
    """Subscribers from the channel page itself (same read as Add Asset; yt-dlp's flat listing rarely has them)."""
    from app.services.import_links import detect_link
    from app.services.platform_profiles import _http_get, parse_youtube_channel

    link = detect_link(base)
    for _attempt in range(2):        # YouTube A/B-tests the header; some variants omit the subscriber line
        try:
            _status, _url, html = _http_get(base + "?hl=en&gl=US")
        except Exception:  # noqa: BLE001
            continue
        try:
            followers = parse_youtube_channel(html, link).followers
        except Exception:  # noqa: BLE001
            followers = None
        followers = followers or followers_from_label(html)
        if followers:
            return int(followers)
    return None


_LABEL_RE = re.compile(r'"accessibilityLabel":"([\d.,]+)\s*(thousand|million|billion|K|M|B)?\s*subscribers?', re.I)
_SCALE = {"thousand": 1e3, "k": 1e3, "million": 1e6, "m": 1e6, "billion": 1e9, "b": 1e9}


def followers_from_label(html: str) -> int | None:
    """2026 header: the count is only in ``"accessibilityLabel":"1.35 million subscribers, 262 videos"``."""
    match = _LABEL_RE.search(html or "")
    if not match:
        return None
    try:
        number = float(match.group(1).replace(",", ""))
    except ValueError:
        return None
    return int(round(number * _SCALE.get((match.group(2) or "").lower(), 1)))


def gather(base: str, previous: ChannelData | None = None, *, ydl_class=None, cookies=None, cancel=None,
           details=video_details, now: float | None = None, workers: int = DETAIL_WORKERS,
           followers_lookup=channel_followers) -> ChannelData:
    """Fresh read of one channel (worker thread, never raises). Details already read for a video are kept and only
    its views are refreshed from the listing, so a refresh reads mostly new videos."""
    now = time.time() if now is None else now
    data = ChannelData(base=base, key=channel_key(base), updated_at=now)
    if cookies is None:
        try:
            from app.services import video_media

            cookies = video_media.platform_cookies("youtube")
        except Exception:  # noqa: BLE001
            cookies = []
    try:
        listed, followers, title, error = list_channel(base, ydl_class=ydl_class, cookies=cookies, cancel=cancel)
    except Exception as exc:  # noqa: BLE001
        listed, followers, title, error = [], None, "", str(exc)
    if not followers and listed and followers_lookup is not None:
        try:
            followers = followers_lookup(base)
        except Exception:  # noqa: BLE001
            followers = None
    data.followers = followers if followers else (previous.followers if previous else None)
    data.title = title or (previous.title if previous else "")
    data.error = error
    if not listed:
        if previous is not None:
            previous.error = error
            return previous
        return data
    old = {v.key: v for v in (previous.videos if previous else [])}
    for index, video in enumerate(listed):
        video.position = index
        known = old.get(video.key)
        if known is not None and known.read_at:
            video.published = video.published or known.published
            video.likes = video.likes if video.likes is not None else known.likes
            video.comments = video.comments if video.comments is not None else known.comments
            video.duration = video.duration or known.duration
            video.read_at = known.read_at
            if video.views is None:
                video.views = known.views
    todo: list[InsightVideo] = []
    kinds = [kind for kind in ("video", "short", "live") if any(v.kind == kind for v in listed)]
    per_kind = DETAIL_TOTAL if len(kinds) == 1 else DETAIL_PER_TAB
    for kind in kinds:
        rows = [v for v in listed if v.kind == kind][:per_kind]
        todo += [v for v in rows if not v.read_at or now - v.read_at > 24 * 3600 or not v.published]

    def read(video: InsightVideo) -> None:
        if cancel is not None and cancel.is_set():
            return
        try:
            info = details(video.url, ydl_class=ydl_class, cookies=cookies)
        except Exception:  # noqa: BLE001 - one video failing never stops the rest
            return
        for name in ("views", "likes", "comments"):
            if info.get(name) is not None:
                setattr(video, name, info[name])
        video.published = info.get("published") or video.published
        video.duration = info.get("duration") or video.duration
        video.title = video.title or info.get("title", "")
        video.read_at = now

    if todo:
        with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
            list(pool.map(read, todo))
    data.videos = listed
    data.snapshots = list(previous.snapshots) if previous else []
    return data


# ---------------------------------------------------------------- numbers (pure)
def _days_old(published: str, today: date) -> int | None:
    try:
        day = datetime.strptime(published, "%Y-%m-%d").date()
    except (TypeError, ValueError):
        return None
    return max(0, (today - day).days)


def _median(values) -> float:
    values = [v for v in values if v]
    return float(statistics.median(values)) if values else 0.0


def compact(n) -> str:
    """1234 -> "1.2K", 33_400_000 -> "33.4M" (same style as YouTube)."""
    if n is None:
        return "—"
    n = float(n)
    for size, suffix in ((1e9, "B"), (1e6, "M"), (1e3, "K")):
        if abs(n) >= size:
            text = f"{n / size:.1f}".rstrip("0").rstrip(".")
            return text + suffix
    return f"{int(round(n))}"


def followers_text(n) -> str:
    """Subscribers the way YouTube writes them: 1.35M, 288K, 12.4M."""
    if not n:
        return ""
    for size, suffix in ((1e9, "B"), (1e6, "M"), (1e3, "K")):
        if n >= size:
            value = n / size
            digits = 2 if value < 10 else 1 if value < 100 else 0
            return f"{value:.{digits}f}".rstrip("0").rstrip(".") + suffix
    return str(int(n))


def parse_followers(text: str) -> int | None:
    """The header's "1.35M" -> 1350000 (None when it is not a count)."""
    try:
        from app.services.platform_profiles import parse_count

        value = parse_count((text or "").strip())
    except Exception:  # noqa: BLE001
        return None
    return int(value) if value else None


def _pct(new, old) -> float | None:
    if not old or new is None:
        return None
    return round((new - old) / old * 100.0, 1)


def _engagement(rows) -> float | None:
    rows = [v for v in rows if v.views and v.likes is not None]
    views = sum(v.views for v in rows)
    if not views:
        return None
    return round(sum((v.likes or 0) + (v.comments or 0) for v in rows) / views * 100.0, 1)


def _best_day(rows) -> str:
    by_day: dict[int, list[int]] = {}
    for video, day in rows:
        if video.views:
            by_day.setdefault(day.weekday(), []).append(video.views)
    if sum(len(v) for v in by_day.values()) < 5:
        return ""
    best = max(by_day.items(), key=lambda item: (statistics.median(item[1]), len(item[1])))
    return WEEKDAYS[best[0]]


def follower_change(snapshots, followers, today: date, days: int = 30) -> float | None:
    """% change against the newest snapshot at least ``days`` days old (else the oldest one at least 7 days old)."""
    if not followers:
        return None
    older = [(d, f) for d, f in snapshots if f and (today - date.fromisoformat(d)).days >= 7]
    if not older:
        return None
    exact = [(d, f) for d, f in older if (today - date.fromisoformat(d)).days >= days]
    pick = exact[-1] if exact else older[0]
    return _pct(followers, pick[1])


def compute(data: ChannelData, today: date | None = None) -> dict:
    """The payload the page overlay renders (JSON-safe)."""
    today = today or date.today()
    medians = {kind: _median(v.views for v in data.videos if v.kind == kind) for kind in ("video", "short", "live")}
    videos = []
    for v in data.videos:
        age = _days_old(v.published, today)
        median = medians.get(v.kind) or 0.0
        per_day = round(v.views / max(1, age)) if (v.views is not None and age is not None) else None
        videos.append({
            "k": v.key, "u": v.url, "t": v.title, "th": v.thumb, "kind": v.kind, "v": v.views, "l": v.likes,
            "c": v.comments, "p": v.published, "age": age, "vpd": per_day,
            "lp": round(v.likes / v.views * 100.0, 1) if (v.likes is not None and v.views) else None,
            "o": round(v.views / median, 1) if (v.views and median) else None,
        })
    dated = [(v, datetime.strptime(v.published, "%Y-%m-%d").date()) for v in data.videos if v.published]
    shorts_share = sum(1 for v in data.videos if v.kind == "short") >= sum(1 for v in data.videos if v.kind != "short")
    ranges = {}
    for days in RANGES:
        start = today - timedelta(days=days)
        prev_start = start - timedelta(days=days)
        cur = [(v, d) for v, d in dated if d > start]
        prev = [(v, d) for v, d in dated if prev_start < d <= start]
        views = sum(v.views or 0 for v, _ in cur)
        prev_views = sum(v.views or 0 for v, _ in prev)
        kind_rows = [v for v, _ in cur if (v.kind == "short") == shorts_share] or [v for v, _ in cur]
        avg = round(sum(v.views or 0 for v in kind_rows) / len(kind_rows)) if kind_rows else None
        weeks = max(1.0, days / 7.0)
        eng = _engagement([v for v, _ in cur])
        prev_eng = _engagement([v for v, _ in prev])
        daily: dict[str, int] = {}
        for v, d in cur:
            daily[d.isoformat()] = daily.get(d.isoformat(), 0) + (v.views or 0)
        series = [[(start + timedelta(days=i + 1)).isoformat(), daily.get((start + timedelta(days=i + 1)).isoformat(), 0)]
                  for i in range(days)]
        bucket_days = 7 if days <= 30 else 14
        buckets = []
        edge = today
        while edge > start:
            lo = max(start, edge - timedelta(days=bucket_days))
            count = sum(1 for _, d in cur if lo < d <= edge)
            buckets.append([f"{(lo + timedelta(days=1)).strftime('%d %b')}–{edge.strftime('%d %b')}", count])
            edge = lo
        buckets.reverse()
        ranges[str(days)] = {
            "views": views if cur else None, "views_pct": _pct(views, prev_views) if (cur and prev) else None,
            "avg": avg, "avg_label": "Avg / Short" if shorts_share else "Avg / video",
            "uploads": len(cur), "per_week": round(len(cur) / weeks, 1) if cur else 0,
            "eng": eng, "eng_pct": round(eng - prev_eng, 1) if (eng is not None and prev_eng is not None) else None,
            "best": _best_day([(v, d) for v, d in dated if d > today - timedelta(days=max(days, 90))]),
            "series": series, "weeks": buckets,
        }
    return {
        "channel": data.key, "base": data.base, "title": data.title, "followers": data.followers,
        "followers_txt": followers_text(data.followers),
        "followers_pct": follower_change(data.snapshots, data.followers, today),
        "updated": data.updated_at, "error": data.error, "videos": videos, "ranges": ranges,
        "read": sum(1 for v in data.videos if v.read_at), "listed": len(data.videos),
    }


def csv_rows(payload: dict, days: int = 30) -> list[list[str]]:
    """Export CSV rows (header first) for the videos of the chosen range (``days`` = 0: every listed video)."""
    rows = [["Title", "URL", "Kind", "Published", "Views", "Views/day", "Likes", "Likes %", "Comments", "Outlier"]]
    for v in payload.get("videos", []):
        if days and (v.get("age") is None or v["age"] >= days):
            continue
        rows.append([v.get("t") or "", v.get("u") or "", v.get("kind") or "", v.get("p") or "",
                     "" if v.get("v") is None else str(v["v"]), "" if v.get("vpd") is None else str(v["vpd"]),
                     "" if v.get("l") is None else str(v["l"]), "" if v.get("lp") is None else f"{v['lp']}",
                     "" if v.get("c") is None else str(v["c"]), "" if v.get("o") is None else f"{v['o']}x"])
    return rows
