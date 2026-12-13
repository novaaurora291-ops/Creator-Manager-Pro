"""Asset performance numbers from REAL synced data only (v1.42.0).

Input is ``library_store.video_snapshots(asset_id)`` (one dated row per video and sync, written by
``youtube_sync.sync_asset`` from the public YouTube RSS feed). Nothing here invents a value:

* a video's views / likes are those of its newest snapshot (``None`` when the feed had no count);
* "views in a period" = the summed views of the videos PUBLISHED in that period (the RSS feed only has each video's
  lifetime count, not per-day views), so the weekly bars attribute a video's views to the week it was published;
* the "vs prev." change is only given when the previous period is covered by the synced list (the feed lists the
  latest 15 uploads, so a list that does not reach back that far would understate it) and had views;
* engagement = likes / views of the videos that have both counts (the RSS like count); ``None`` when none have;
* a video's trend is its dated view counts across syncs, only when it has two or more.
"""

import csv
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

FEED_LIMIT = 15          # the YouTube RSS feed lists the latest 15 uploads
WEEKS = 8                # Recent Performance bar chart
RANGES = (("Last 30 days", 30), ("Last 90 days", 90), ("All", 0))


def parse_stamp(stamp: str) -> datetime | None:
    try:
        value = datetime.fromisoformat((stamp or "").replace("Z", "+00:00"))
    except (AttributeError, ValueError):
        return None
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


@dataclass(frozen=True)
class PerfVideo:
    video_id: str
    title: str
    published: datetime
    url: str
    views: int | None
    likes: int | None
    captured_at: str
    source: str
    source_url: str
    history: tuple[tuple[datetime, int], ...] = ()   # (capture time, views) per sync, oldest first

    @property
    def thumbnail_url(self) -> str:
        return f"https://i.ytimg.com/vi/{self.video_id}/mqdefault.jpg" if self.video_id else ""

    @property
    def has_trend(self) -> bool:
        return len(self.history) >= 2


def performance_videos(grouped: dict[str, list[dict]]) -> list[PerfVideo]:
    """Newest snapshot per video (newest published first); videos without a readable publish date are skipped."""
    videos = []
    for video_id, snaps in (grouped or {}).items():
        if not snaps:
            continue
        latest = max(snaps, key=lambda s: (s.get("captured_at") or "", s.get("id") or 0))
        published = parse_stamp(latest.get("published_at", ""))
        if published is None:
            continue
        history = []
        for snap in sorted(snaps, key=lambda s: (s.get("captured_at") or "", s.get("id") or 0)):
            at = parse_stamp(snap.get("captured_at", ""))
            if at is not None and snap.get("views") is not None:
                history.append((at, int(snap["views"])))
        videos.append(PerfVideo(video_id, latest.get("title") or video_id, published, latest.get("url") or "",
                                latest.get("views"), latest.get("likes"), latest.get("captured_at") or "",
                                latest.get("source") or "", latest.get("source_url") or "", tuple(history)))
    videos.sort(key=lambda v: v.published, reverse=True)
    return videos


def _in(videos, start: datetime | None, end: datetime) -> list[PerfVideo]:
    return [v for v in videos if (start is None or v.published >= start) and v.published < end]


def _views(videos) -> int:
    return sum(v.views for v in videos if v.views is not None)


def change_pct(current: float, previous: float | None) -> float | None:
    if previous is None or previous <= 0:
        return None
    return round((current - previous) * 100 / previous, 1)


@dataclass
class Bucket:
    start: datetime
    end: datetime
    views: int
    uploads: int


@dataclass
class Summary:
    days: int                      # 0 = all synced videos
    videos: list[PerfVideo]        # published in the period, newest first
    total_views: int
    uploads: int
    best: int | None               # max views of one video (None = no counts)
    avg: int | None                # views / videos with a count
    prev_views: int | None         # None = previous period not covered by the synced list or no views there
    change: float | None
    avg_change: float | None
    engagement: float | None       # likes / views in % (None = no like counts from this source)
    buckets: list[Bucket] = field(default_factory=list)

    @property
    def has_trend(self) -> bool:
        return any(v.has_trend for v in self.videos)


def weekly_buckets(videos, now: datetime, weeks: int, span_days: float | None = None) -> list[Bucket]:
    """``weeks`` buckets ending at ``now`` (oldest first): views + uploads of the videos published in each. Buckets
    are 7 days, or ``span_days / weeks`` days when a span is given (so they cover exactly the selected range)."""
    width = timedelta(days=(span_days / weeks) if span_days else 7)
    buckets = []
    for index in range(weeks):
        start = now - width * (weeks - index)
        end = now - width * (weeks - index - 1)
        inside = [v for v in videos if start <= v.published < end] if index < weeks - 1 else \
            [v for v in videos if start <= v.published <= now]
        buckets.append(Bucket(start, end, _views(inside), len(inside)))
    return buckets


def prev_period_covered(all_videos, prev_start: datetime) -> bool:
    """The synced list reaches back to the previous period's start (or is the channel's complete feed)."""
    if not all_videos:
        return False
    return len(all_videos) < FEED_LIMIT or min(v.published for v in all_videos) <= prev_start


def summarize(all_videos: list[PerfVideo], days: int = 30, now: datetime | None = None,
              weeks: int | None = None) -> Summary:
    """Numbers for the last ``days`` days (0 = all synced videos). ``weeks`` = bar buckets (default: fit the range)."""
    now = now or utc_now()
    end = now + timedelta(seconds=1)
    start = now - timedelta(days=days) if days else None
    current = _in(all_videos, start, end)
    counted = [v for v in current if v.views is not None]
    total = _views(current)
    prev_views = prev_avg = None
    if days:
        prev_start = now - timedelta(days=2 * days)
        previous = _in(all_videos, prev_start, start)
        prev_counted = [v for v in previous if v.views is not None]
        if prev_counted and prev_period_covered(all_videos, prev_start) and _views(previous) > 0:
            prev_views = _views(previous)
            prev_avg = prev_views / len(prev_counted)
    avg = round(total / len(counted)) if counted else None
    liked = [v for v in current if v.likes is not None and v.views]
    engagement = round(sum(v.likes for v in liked) * 100 / sum(v.views for v in liked), 1) if liked else None
    span = None
    if weeks is None:   # roughly weekly buckets that cover exactly the range
        if days:
            span = days
        else:
            oldest = min((v.published for v in all_videos), default=now)
            span = max(7, (now - oldest).total_seconds() / 86400 + 1)
        weeks = max(1, min(104, round(span / 7)))
    return Summary(days, current, total, len(current), max((v.views for v in counted), default=None), avg,
                   prev_views, change_pct(total, prev_views), change_pct(avg or 0, prev_avg) if avg is not None else None,
                   engagement, weekly_buckets(all_videos, now, weeks, span))


def format_compact(value: int | float | None) -> str:
    """6.8M / 456K / 999; '—' for None."""
    if value is None:
        return "—"
    value = float(value)
    for limit, suffix in ((1_000_000_000, "B"), (1_000_000, "M"), (1_000, "K")):
        if abs(value) >= limit:
            text = f"{value / limit:.1f}".rstrip("0").rstrip(".")
            return text + suffix
    return f"{int(round(value))}"


def relative_date(when: datetime, now: datetime | None = None) -> str:
    now = now or utc_now()
    days = (now - when).days
    if days < 0:
        return when.astimezone().strftime("%d %b %Y")
    if days == 0:
        return "Today"
    if days == 1:
        return "1 day ago"
    if days < 60:
        return f"{days} days ago"
    return when.astimezone().strftime("%d %b %Y")


CSV_HEADER = ("Title", "Published", "Views", "Likes", "URL", "Video ID", "Counted at", "Source")


def export_csv(path, videos: list[PerfVideo]) -> int:
    """Write one row per video (real values only; empty cell = the source had no count). Returns the row count."""
    with open(path, "w", newline="", encoding="utf-8-sig") as handle:
        writer = csv.writer(handle)
        writer.writerow(CSV_HEADER)
        for v in videos:
            writer.writerow((v.title, v.published.astimezone().strftime("%Y-%m-%d %H:%M"),
                             "" if v.views is None else v.views, "" if v.likes is None else v.likes, v.url,
                             v.video_id, v.captured_at, v.source))
    return len(videos)
