"""v1.46.2 Dashboard data: computed from the real database, like Reports (zeros and empty lists when it is empty).

``load_dashboard_data()`` returns everything the Dashboard shows (stat cards, platform donut, video activity bars,
Today's Tasks, Recent Activity, Recent Creators, Top Performing Creators, Recent Videos):

* ``CMP_DEMO_DATA=1`` (app/data/demo_mode.py) -> the old fictional sample values from ``app/data/sample_data.py``.
* otherwise -> counts from ``creators.db`` (creator_store + library_store). Nothing is invented and nothing is written.

The structures match the old sample constants so the Dashboard widgets draw both the same way.
"""

from dataclasses import dataclass, field, replace
from datetime import date, datetime, timedelta

from app.data.demo_mode import demo_data_enabled

TASK_DESTINATIONS = ("downloader", "uploads", "uploads", "creators", "reports")
ACTIVITY_LIMIT = 6
RECENT_LIMIT = 5
ACTIVITY_DAYS = 14      # Video Activity (Last 14 Days)
ACTIVITY_BUCKET = 2     # days per bar group -> 7 groups


@dataclass
class DashboardData:
    demo: bool
    statistics: list[dict]
    platforms: list[tuple]
    video_activity: list[tuple[str, int, int]]
    tasks: list[tuple[str, str, str]]
    activities: list[tuple[str, str, str]]
    recent_creators: list = field(default_factory=list)
    top_creators: list = field(default_factory=list)
    recent_videos: list[dict] = field(default_factory=list)
    period_title: str = "All Time"
    period_detail: str = ""


# --------------------------------------------------------------------------- demo (CMP_DEMO_DATA=1)

def demo_dashboard_data() -> DashboardData:
    from app.data import sample_data as sample

    return DashboardData(
        demo=True, statistics=[dict(item) for item in sample.STATISTICS], platforms=list(sample.PLATFORMS),
        video_activity=list(sample.VIDEO_ACTIVITY), tasks=list(sample.TASKS), activities=list(sample.ACTIVITIES),
        recent_creators=list(sample.RECENT_CREATORS), top_creators=list(sample.CREATORS),
        recent_videos=[dict(item) for item in sample.VIDEOS],
        period_title=sample.DEMO["date_range_label"], period_detail=f"Demo • {sample.DEMO['historical_dates']}",
    )


def empty_dashboard_data(today: date | None = None) -> DashboardData:
    """What an empty database shows (also the fallback when the database can not be read)."""
    return build_dashboard_data([], [], [], [], [], today=today)


# --------------------------------------------------------------------------- helpers

def _parse_dt(text) -> datetime | None:
    if not text:
        return None
    try:
        parsed = datetime.fromisoformat(str(text).strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed.replace(tzinfo=None) if parsed.tzinfo else parsed


def time_ago(moment: datetime, now: datetime) -> str:
    seconds = max(0, int((now - moment).total_seconds()))
    if seconds < 60:
        return "just now"
    if seconds < 3600:
        return f"{seconds // 60} min ago"
    if seconds < 86400:
        hours = seconds // 3600
        return f"{hours} hour{'s' if hours != 1 else ''} ago"
    days = seconds // 86400
    if days < 30:
        return f"{days} day{'s' if days != 1 else ''} ago"
    return f"{moment.day} {moment:%b %Y}"


def _handle(name: str) -> str:
    text = (name or "").strip()
    return text if not text or text.startswith("@") or " " in text or "/" in text else "@" + text


def _short(text: str, limit: int = 34) -> str:
    text = " ".join((text or "").split())
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def _progress(part: int, total: int) -> int:
    return round(part * 100 / total) if total else 0


# --------------------------------------------------------------------------- real data

def build_dashboard_data(creators, creator_rows, videos, assets, sync, today: date | None = None,
                         now: datetime | None = None) -> DashboardData:
    """Pure calculation from saved rows: ``creators`` = creator_store Creators, ``creator_rows`` = (username,
    created_at datetime | None), ``videos`` / ``assets`` / ``sync`` = library_store records."""
    from app.services.report_export import format_count, format_money, parse_count

    now = now or datetime.now()
    today = today or now.date()
    total_videos = len(videos)
    downloaded = sum(v.is_downloaded for v in videos)
    uploaded = sum(v.is_uploaded for v in videos)
    earnings = sum(float(a.monthly_earnings or 0) for a in assets)
    statistics = [
        {"label": "Total Creators", "value": f"{len(creators):,}", "icon": "users", "detail": "Saved creators"},
        {"label": "Total Videos", "value": f"{total_videos:,}", "icon": "video", "detail": "In your library"},
        {"label": "Downloaded", "value": f"{downloaded:,}", "icon": "download",
         "detail": f"{downloaded:,} / {total_videos:,}", "progress": _progress(downloaded, total_videos)},
        {"label": "Uploaded", "value": f"{uploaded:,}", "icon": "upload-cloud",
         "detail": f"{uploaded:,} / {total_videos:,}", "progress": _progress(uploaded, total_videos)},
        {"label": "Managed Assets", "value": f"{len(assets):,}", "icon": "layers", "detail": "Your accounts"},
        {"label": "Est. Monthly Earnings", "value": format_money(earnings), "icon": "money",
         "detail": "From your saved assets"},
    ]

    counts: dict[str, int] = {}
    for asset in assets:
        name = (asset.platform or "").strip() or "Other"
        counts[name] = counts.get(name, 0) + 1
    platforms = [(name, count) for name, count in counts.items()]

    # Video Activity: 7 groups of 2 days over the last 14 days (downloaded_at / uploaded_at)
    first = today - timedelta(days=ACTIVITY_DAYS - 1)
    groups = [[first + timedelta(days=i * ACTIVITY_BUCKET), 0, 0] for i in range(ACTIVITY_DAYS // ACTIVITY_BUCKET)]
    for video in videos:
        for column, stamp in ((1, video.downloaded_at if video.is_downloaded else ""),
                              (2, video.uploaded_at if video.is_uploaded else "")):
            moment = _parse_dt(stamp)
            if moment is None or not first <= moment.date() <= today:
                continue
            groups[min(len(groups) - 1, (moment.date() - first).days // ACTIVITY_BUCKET)][column] += 1
    video_activity = [(f"{day.day} {day:%b}", down, up) for day, down, up in groups]

    with_videos = {(v.creator_username or "").strip().lstrip("@").lower() for v in videos}
    tasks = [
        ("download", "Videos to Download", str(sum(not v.is_downloaded for v in videos))),
        ("upload-cloud", "Videos to Upload", str(sum(v.is_pending_upload for v in videos))),
        ("video", "Scheduled Uploads", str(sum((v.upload_status or "").strip().lower() == "scheduled" for v in videos))),
        ("refresh", "Creators Without Videos",
         str(sum((c.username or "").strip().lstrip("@").lower() not in with_videos for c in creators))),
        ("check-circle", "Uploaded Today",
         str(sum(v.is_uploaded and (_parse_dt(v.uploaded_at) or datetime.min).date() == today for v in videos))),
    ]

    events: list[tuple[datetime, str, str]] = []
    for username, created in creator_rows:
        if created is not None:
            events.append((created, "user-plus", f"New creator added: {_handle(username)}"))
    for video in videos:
        who = f" ({_handle(video.creator_username)})" if video.creator_username else ""
        title = _short(video.title or video.url or "video")
        moment = _parse_dt(video.downloaded_at) if video.is_downloaded else None
        if moment is not None:
            events.append((moment, "download", f"Downloaded: {title}{who}"))
        moment = _parse_dt(video.uploaded_at) if video.is_uploaded else None
        if moment is not None:
            events.append((moment, "upload", f"Uploaded: {title}{who}"))
    for record in sync:
        moment = _parse_dt(record.timestamp)
        if moment is not None:
            text = f"{record.source or 'Sync'}: {record.details}" if record.details else (record.source or "Sync")
            events.append((moment, "file", _short(text, 60)))
    events.sort(key=lambda e: e[0], reverse=True)
    activities = [(icon_name, text, time_ago(moment, now)) for moment, icon_name, text in events[:ACTIVITY_LIMIT]]

    # v1.48.1: Videos / Pending per creator come from the library (the saved creator row's counters are never
    # updated, they were always 0); Pending = not downloaded yet, like "Videos to Download"
    per_creator: dict[str, list[int]] = {}
    for video in videos:
        key = (video.creator_username or "").strip().lstrip("@").lower()
        if key:
            counts = per_creator.setdefault(key, [0, 0])
            counts[0] += 1
            counts[1] += not video.is_downloaded

    def with_counts(creator):
        total, pending = per_creator.get((creator.username or "").strip().lstrip("@").lower(), (0, 0))
        try:
            return replace(creator, videos=total, pending=pending)
        except TypeError:
            return creator

    recent_creators = [with_counts(c) for c in sorted(creators, key=lambda c: c.id or 0, reverse=True)[:RECENT_LIMIT]]
    top_creators = [with_counts(c) for c in sorted(
        creators, key=lambda c: (-parse_count(c.followers), (c.username or "").lower()))[:RECENT_LIMIT]]
    avatars = {(c.username or "").strip().lstrip("@").lower(): c.avatar for c in creators}
    recent_videos = []
    for video in sorted(videos, key=lambda v: v.id or 0, reverse=True)[:RECENT_LIMIT]:
        status = "Uploaded" if video.is_uploaded else "Ready" if video.is_downloaded else "Queued"
        recent_videos.append({
            "creator": int(avatars.get((video.creator_username or "").strip().lstrip("@").lower(), 0) or 0),
            "username": _handle(video.creator_username), "caption": video.title or video.url,
            "views": format_count(video.views or 0), "likes": format_count(video.likes or 0),
            "download": video.download_status or "Pending", "upload": video.upload_status or "Pending",
            "status": status,
            # v1.48.1: the video's real thumbnail (the same sources Video Manager uses)
            "url": video.url or "", "local_path": getattr(video, "local_path", "") or "",
            "thumbnail_url": getattr(video, "thumbnail_url", "") or "",
            "thumbnail_path": getattr(video, "thumbnail_path", "") or "",
        })

    return DashboardData(
        demo=False, statistics=statistics, platforms=platforms, video_activity=video_activity, tasks=tasks,
        activities=activities, recent_creators=recent_creators, top_creators=top_creators,
        recent_videos=recent_videos, period_title="All Time",
        period_detail=f"Your saved data • {today.day} {today:%b %Y}",
    )


def real_dashboard_data(today: date | None = None) -> DashboardData:
    """Read-only: creators.db through creator_store / library_store (the same file Reports reads)."""
    try:
        from app.services.report_export import _load_creators
        from app.storage.creator_store import creator_store
        from app.storage.library_store import library_store

        store = library_store()
        creators = creator_store().list_creators()
        creator_rows = [(row.username, row.created_at) for row in _load_creators(store.path)]
        return build_dashboard_data(creators, creator_rows, store.list_videos(), store.list_assets(),
                                    store.list_sync(), today=today)
    except Exception:  # noqa: BLE001 - an unreadable database shows an empty Dashboard, never a crash
        return empty_dashboard_data(today)


def load_dashboard_data(today: date | None = None) -> DashboardData:
    return demo_dashboard_data() if demo_data_enabled() else real_dashboard_data(today)
