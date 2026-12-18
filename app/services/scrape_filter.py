"""v1.47.0 Scrape filter for the Video Manager "Online mix" (Qt-free).

Semantics ported from Clipro (``core/config.py`` get_max_videos / get_match_limit / get_min_*,
``instagram._passes_engagement_filter``, ``workers/extract_worker.py`` _extract_youtube / _extract_tiktok,
clone ``E:\\ToolProjects\\Downloading Tester - Creator Manager Pro\\clipro`` @ ec6107c):

- **Top videos N** (default, Online mix = Top 30): the scan stops after the first N videos in PROFILE ORDER (newest
  first, as the platform lists them). It is not "most viewed". The view / like filters then keep the matching ones
  of those N.
- **All videos**: the whole profile (scan cap ``ALL_SCAN_CAP`` = 9999). ``max_videos`` (0 = no limit): without a
  view / like filter the first N videos are kept and the scan stops there; with a filter the whole profile is scanned
  and the first N MATCHING videos are kept (Clipro D-026, "match cap").
- **Min views / Min likes**: a video is dropped only when its count is KNOWN and below the minimum (unknown = kept).
  YouTube's flat listing has no likes, so Min likes never drops a YouTube video (Clipro behaviour).
- New in CMP (owner-approved mockup mock_1, not in Clipro): **Max views** (0 = no limit; dropped only when the views
  are known and above it), **Sort** Newest (profile order) | Most views (sorted after filtering, unknown views last;
  with Top N it sorts those N, it does not search the whole profile), **Type** Shorts | Videos | Both (YouTube: which
  channel tabs are read; the other platforms list short-form videos only, so Type does not drop anything there).

Settings (QSettings, same store as the rest of CMP): ``scrape/default_filter`` (JSON), ``scrape/per_asset`` (bool,
per-asset override allowed), ``scrape/asset_filters`` (JSON {asset name: filter}).
"""

from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, replace

TOP = "top"
ALL = "all"
SORT_NEWEST = "newest"
SORT_VIEWS = "views"
KIND_SHORTS = "shorts"
KIND_VIDEOS = "videos"
KIND_BOTH = "both"
DEFAULT_TOP_N = 30            # owner: Online mix default stays Top 30 (fast); Full scrape is separate
ALL_SCAN_CAP = 9999           # Clipro get_all_videos_limit()
MAX_COUNT = 2_000_000_000


def parse_count(text) -> int:
    """'1.5K' -> 1500, '2M' -> 2_000_000, '' / '∞' / 'off' -> 0 (= no limit / off). Never raises."""
    if text is None:
        return 0
    if isinstance(text, (int, float)) and not isinstance(text, bool):
        return max(0, min(MAX_COUNT, int(text)))
    raw = str(text).strip().lower().replace(",", "").replace(" ", "")
    if raw in ("", "∞", "inf", "off", "none", "-", "—", "0"):
        return 0
    match = re.fullmatch(r"(\d+(?:\.\d+)?)([kmb]?)", raw)
    if not match:
        return 0
    value = float(match.group(1)) * {"": 1, "k": 1e3, "m": 1e6, "b": 1e9}[match.group(2)]
    return max(0, min(MAX_COUNT, int(round(value))))


def format_limit(value: int, zero: str = "∞") -> str:
    """0 -> '∞' (or ``zero``); 10000 -> '10K'; 1500 -> '1.5K'."""
    value = int(value or 0)
    if value <= 0:
        return zero
    for size, unit in ((1_000_000_000, "B"), (1_000_000, "M"), (1_000, "K")):
        if value >= size:
            number = value / size
            text = f"{number:.1f}".rstrip("0").rstrip(".")
            return f"{text}{unit}"
    return str(value)


@dataclass(frozen=True)
class ScrapeFilter:
    mode: str = TOP               # top | all
    top_n: int = DEFAULT_TOP_N    # Top videos N (1-9999)
    max_videos: int = 0           # All videos: keep at most N (0 = no limit)
    min_views: int = 0            # 0 = off
    max_views: int = 0            # 0 = no limit
    min_likes: int = 0            # 0 = off
    sort: str = SORT_NEWEST       # newest | views
    kind: str = KIND_BOTH         # shorts | videos | both

    # ---------------------------------------------------------------- normalising
    def normalized(self) -> "ScrapeFilter":
        return ScrapeFilter(
            mode=self.mode if self.mode in (TOP, ALL) else TOP,
            top_n=max(1, min(ALL_SCAN_CAP, int(self.top_n or DEFAULT_TOP_N))),
            max_videos=max(0, min(ALL_SCAN_CAP, int(self.max_videos or 0))),
            min_views=max(0, min(MAX_COUNT, int(self.min_views or 0))),
            max_views=max(0, min(MAX_COUNT, int(self.max_views or 0))),
            min_likes=max(0, min(MAX_COUNT, int(self.min_likes or 0))),
            sort=self.sort if self.sort in (SORT_NEWEST, SORT_VIEWS) else SORT_NEWEST,
            kind=self.kind if self.kind in (KIND_SHORTS, KIND_VIDEOS, KIND_BOTH) else KIND_BOTH,
        )

    def to_dict(self) -> dict:
        return asdict(self.normalized())

    @classmethod
    def from_dict(cls, data) -> "ScrapeFilter":
        if not isinstance(data, dict):
            return cls()
        values = {}
        for key, default in asdict(cls()).items():
            value = data.get(key, default)
            values[key] = parse_count(value) if isinstance(default, int) else str(value or default)
        if "top_n" in data and parse_count(data.get("top_n")) <= 0:
            values["top_n"] = DEFAULT_TOP_N
        return cls(**values).normalized()

    def key(self) -> str:
        """Stable identity of the filter (results fetched with another filter are not reused as they are)."""
        return json.dumps(self.to_dict(), sort_keys=True)

    # ---------------------------------------------------------------- Clipro caps
    @property
    def filtering(self) -> bool:
        """A count filter is on (Clipro: rows appear only when they match)."""
        return self.min_views > 0 or self.min_likes > 0 or self.max_views > 0

    def scan_cap(self) -> int:
        """How many profile videos are read at most (Clipro get_max_videos)."""
        if self.mode == TOP:
            return self.top_n
        if self.max_videos and not self.filtering:
            return self.max_videos           # no filter: the first N videos, the scan stops there
        return ALL_SCAN_CAP

    def match_cap(self) -> int:
        """Matching videos kept at most (0 = no cap). Clipro get_match_limit: All + Max videos + a filter."""
        if self.mode == ALL and self.max_videos:
            return self.max_videos
        return 0

    def needs_whole_profile(self) -> bool:
        return self.mode == ALL

    # ---------------------------------------------------------------- per video
    def passes(self, views, likes) -> bool:
        """Clipro _passes_engagement_filter: drop only when the count is known and outside the limits."""
        if self.min_views > 0 and views is not None and views < self.min_views:
            return False
        if self.max_views > 0 and views is not None and views > self.max_views:
            return False
        if self.min_likes > 0 and likes is not None and likes < self.min_likes:
            return False
        return True

    def needs_lookup(self, views, likes) -> bool:
        """TikTok: a count the filter needs is missing from the listing -> one per-video lookup (Clipro)."""
        return ((self.min_views > 0 or self.max_views > 0) and views is None) or (self.min_likes > 0 and likes is None)

    def kind_ok(self, platform: str, kind: str) -> bool:
        """Type filter: only YouTube rows carry a reliable kind (short / video / live)."""
        if self.kind == KIND_BOTH or platform != "youtube" or not kind:
            return True
        return kind == "short" if self.kind == KIND_SHORTS else kind != "short"

    # ---------------------------------------------------------------- whole lists
    def apply(self, videos: list, complete: bool = True) -> list:
        """Clipro semantics on an already-read list in PROFILE ORDER (stored / cached rows): Type, then the scan cap,
        the count filter and the match cap, then the sort. ``videos`` items need .platform/.views/.likes/.kind."""
        rows = [video for video in videos if self.kind_ok(getattr(video, "platform", ""), getattr(video, "kind", ""))]
        rows = rows[: self.scan_cap()]
        kept = [video for video in rows if self.passes(getattr(video, "views", None), getattr(video, "likes", None))]
        cap = self.match_cap()
        if cap:
            kept = kept[:cap]
        return self.sorted(kept)

    def sorted(self, videos: list) -> list:
        if self.sort != SORT_VIEWS:
            return list(videos)
        return sorted(videos, key=lambda video: (getattr(video, "views", None) is None,
                                                 -(getattr(video, "views", None) or 0)))

    def served_by(self, stored_count: int, complete: bool, matched_in_prefix: int = 0) -> bool:
        """Can stored rows (``stored_count`` in profile order, ``complete`` = the whole profile was read) answer this
        filter without a new scrape?"""
        if complete:
            return True
        if self.mode == TOP:
            return stored_count >= self.top_n
        cap = self.match_cap()
        if cap and not self.filtering:
            return stored_count >= cap
        return bool(cap) and matched_in_prefix >= cap

    # ---------------------------------------------------------------- text
    def summary(self) -> str:
        """Chip text: 'Top 30', 'All', 'All · ≥10K views · max 200', 'Top 30 · Shorts · most views'."""
        parts = [f"Top {self.top_n}" if self.mode == TOP else "All"]
        if self.min_views:
            parts.append(f"≥{format_limit(self.min_views)} views")
        if self.max_views:
            parts.append(f"≤{format_limit(self.max_views)} views")
        if self.min_likes:
            parts.append(f"≥{format_limit(self.min_likes)} likes")
        if self.mode == ALL and self.max_videos:
            parts.append(f"max {self.max_videos}")
        if self.kind != KIND_BOTH:
            parts.append("Shorts" if self.kind == KIND_SHORTS else "Videos")
        if self.sort == SORT_VIEWS:
            parts.append("most views")
        return " · ".join(parts)


DEFAULT_FILTER = ScrapeFilter()
FULL_SCRAPE = ScrapeFilter(mode=ALL)       # "Full scrape": the whole profile, no count filter


def full_scan_of(flt: ScrapeFilter) -> ScrapeFilter:
    """The scan a Full scrape runs (whole profile, the same Type so the right YouTube tabs are read)."""
    return replace(FULL_SCRAPE, kind=flt.kind)


# ---------------------------------------------------------------- settings (QSettings)
def _settings():
    from app.gemini_config import _settings as shared

    return shared()


def _get(key: str, default=""):
    try:
        value = _settings().value(key, default)
    except Exception:  # noqa: BLE001 - a broken settings file must not break the page
        return default
    return default if value is None else value


def _set(key: str, value) -> None:
    settings = _settings()
    settings.setValue(key, value)
    settings.sync()


def _load_json(key: str):
    try:
        return json.loads(str(_get(key, "") or "null"))
    except ValueError:
        return None


def default_filter() -> ScrapeFilter:
    data = _load_json("scrape/default_filter")
    return ScrapeFilter.from_dict(data) if isinstance(data, dict) else DEFAULT_FILTER


def save_default_filter(flt: ScrapeFilter) -> None:
    _set("scrape/default_filter", json.dumps(flt.to_dict()))


def per_asset_enabled() -> bool:
    return str(_get("scrape/per_asset", "true")).strip().lower() in ("1", "true", "yes", "on")


def set_per_asset_enabled(enabled: bool) -> None:
    _set("scrape/per_asset", "true" if enabled else "false")


def _asset_key(name: str) -> str:
    return " ".join(str(name or "").split()).lower()


def asset_filters() -> dict[str, dict]:
    data = _load_json("scrape/asset_filters")
    return {str(k): v for k, v in data.items() if isinstance(v, dict)} if isinstance(data, dict) else {}


def asset_override(asset: str) -> ScrapeFilter | None:
    data = asset_filters().get(_asset_key(asset))
    return ScrapeFilter.from_dict(data) if data else None


def set_asset_filter(asset: str, flt: ScrapeFilter | None) -> None:
    data = asset_filters()
    key = _asset_key(asset)
    if not key:
        return
    if flt is None:
        data.pop(key, None)
    else:
        data[key] = flt.to_dict()
    _set("scrape/asset_filters", json.dumps(data, ensure_ascii=False))


def filter_for_asset(asset: str) -> ScrapeFilter:
    """Asset filter beats the default (when the per-asset override is allowed)."""
    if asset and per_asset_enabled():
        override = asset_override(asset)
        if override is not None:
            return override
    return default_filter()
