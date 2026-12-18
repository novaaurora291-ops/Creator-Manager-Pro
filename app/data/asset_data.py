"""Fictional demo data for the My Assets page (in-memory) + the Asset model the page also uses for saved assets."""

from dataclasses import dataclass, field

from app.data.demo_mode import demo_data_enabled


ASSET_PLATFORMS = ["Instagram", "Facebook", "YouTube", "TikTok"]
ASSET_TYPES = ["Page", "Profile", "Channel", "Group"]
MONETIZATION_STATES = ["Monetized", "Non-Monetized", "Pending"]
ASSET_STATUSES = ["Active", "Paused", "Under Review"]

# brand colour, light tint, text colour on tint
PLATFORM_STYLES = {
    "Instagram": ("#E1306C", "#FDE7F0", "#B0245A"),
    "Facebook": ("#1877F2", "#E4EFFE", "#1660C2"),
    "YouTube": ("#FF0000", "#FFE5E5", "#C41E1E"),
    "TikTok": ("#111111", "#ECECEA", "#2A2A28"),
}
MONETIZATION_COLORS = {
    "Monetized": ("#E7FBD2", "#4E7A26"),
    "Non-Monetized": ("#F0F0E9", "#66665E"),
    "Pending": ("#FFF4DF", "#A77A38"),
}
ASSET_STATUS_COLORS = {
    "Active": ("#E7FBD2", "#5A7F35"),
    "Paused": ("#FFF4DF", "#A77A38"),
    "Under Review": ("#E1F4FD", "#3486A0"),
}
MONTHS = ("May", "Jun", "Jul", "Aug", "Sep", "Oct")


@dataclass
class Asset:
    identifier: int
    name: str
    handle: str
    platform: str
    asset_type: str
    monetization: str
    followers: int
    avg_earnings: int              # USD per month
    creators: tuple[str, ...]
    status: str
    niche: str
    country: str
    created: str
    email: str
    notes: str
    performance: tuple[int, ...] = field(default=())   # monthly earnings, last 6 months
    reach: str = "—"
    engagement: str = "—"
    color: int = 0                 # logo palette index
    store_id: int | None = None    # library_store assets.id when the asset is saved (None = demo row)
    avatar_path: str = ""          # local profile picture, "" = initials avatar
    youtube_channel_id: str = ""   # v1.12.0: "UC…" id of a saved YouTube asset (Sync Now reads its public RSS)


def format_count(value: int) -> str:
    if value >= 1_000_000:
        text = f"{value / 1_000_000:.1f}".rstrip("0").rstrip(".")
        return text + "M"
    if value >= 1_000:
        text = f"{value / 1_000:.1f}".rstrip("0").rstrip(".")
        return text + "K"
    return str(value)


def format_money(value: int) -> str:
    return f"${value:,}" if value else "$0"


def _asset(*args, **kwargs) -> Asset:
    return Asset(*args, **kwargs)


ASSET_RECORDS: list[Asset] = [
    _asset(1, "Braid Queen Official", "@braidqueen.official", "Instagram", "Profile", "Monetized", 482_000, 3_850,
           ("@braid.queen", "@braids.diary", "@protective.hair"), "Active", "Protective & Textured", "United States",
           "12 Jan 2025", "braidqueen.media@example.com",
           "Main protective-styles page. Reels repost box braids, knotless and twists from linked creators with credit.",
           (2900, 3100, 3350, 3600, 3720, 3850), "2.1M", "6.8%", 0),
    _asset(2, "Natural Hair Daily", "Natural Hair Daily", "Facebook", "Page", "Monetized", 356_000, 2_420,
           ("@silkpress.diary", "@locs.by.lena"), "Active", "Protective & Textured", "United Kingdom",
           "03 Feb 2025", "naturalhair.daily@example.com",
           "In-stream ads enabled. Best performers: silk press transformations and loc retwists.",
           (1800, 1950, 2100, 2240, 2300, 2420), "1.4M", "4.9%", 1),
    _asset(3, "Fade Masters TV", "@fademasterstv", "YouTube", "Channel", "Monetized", 218_000, 4_120,
           ("@fade.master", "@waves.world", "@lineup.legend"), "Active", "Barber & Modern Cuts", "United States",
           "21 Nov 2024", "fademasters.tv@example.com",
           "Shorts + weekly compilation. YPP approved; long-form barber compilations earn the most.",
           (3300, 3450, 3700, 3820, 4010, 4120), "3.6M", "7.4%", 2),
    _asset(4, "Kids Hair Ideas", "@kidshairideas", "TikTok", "Profile", "Monetized", 640_000, 1_980,
           ("@kidstyles.co", "@heartbraids.kids"), "Active", "Female Kids Styles", "Canada",
           "08 Mar 2025", "kidshair.ideas@example.com",
           "Creator Rewards active. Heart braids and bubble braids drive most views.",
           (1200, 1380, 1520, 1700, 1850, 1980), "5.2M", "9.1%", 3),
    _asset(5, "Silk Press Studio", "@silkpress.studio", "Instagram", "Profile", "Non-Monetized", 94_500, 0,
           ("@silkpress.diary",), "Active", "Protective & Textured", "United States",
           "17 Apr 2025", "silkpress.studio@example.com",
           "Growing page; apply for monetization after 100K followers.",
           (0, 0, 0, 0, 0, 0), "410K", "5.2%", 4),
    _asset(6, "Waves & Fades", "Waves & Fades", "Facebook", "Page", "Pending", 128_000, 0,
           ("@waves.world", "@fade.master"), "Under Review", "Barber & Modern Cuts", "Pakistan",
           "29 Apr 2025", "wavesfades@example.com",
           "Monetization review submitted 14 Oct. Avoid reposting unlicensed music until approved.",
           (0, 0, 0, 0, 0, 0), "620K", "3.8%", 5),
    _asset(7, "Transformation Tuesday", "@transformation.tue", "TikTok", "Profile", "Pending", 287_000, 0,
           ("@transformed.by.t",), "Active", "Transformations", "United States",
           "05 May 2025", "transformation.tue@example.com",
           "Creator Rewards application pending; before/after reels average 300K views.",
           (0, 0, 0, 0, 0, 0), "2.8M", "8.3%", 0),
    _asset(8, "Loc Journey", "Loc Journey Channel", "YouTube", "Channel", "Non-Monetized", 41_200, 0,
           ("@locs.by.lena",), "Paused", "Protective & Textured", "United Kingdom",
           "18 Jun 2025", "locjourney@example.com",
           "Paused while watch hours build up. Resume uploads after the retwist series is edited.",
           (0, 0, 0, 0, 0, 0), "96K", "3.1%", 1),
    _asset(9, "Edge Control Club", "Edge Control Club", "Facebook", "Group", "Non-Monetized", 23_800, 0,
           ("@edges.on.fleek",), "Active", "Styling & Care", "United States",
           "02 Jul 2025", "edgecontrol.club@example.com",
           "Community group for tips; used to test captions before posting on main pages.",
           (0, 0, 0, 0, 0, 0), "58K", "11.2%", 2),
    _asset(10, "Barber Line-Up", "@barber.lineup", "Instagram", "Profile", "Monetized", 173_000, 1_260,
           ("@lineup.legend", "@fade.master"), "Active", "Barber & Modern Cuts", "United Arab Emirates",
           "14 Aug 2024", "barberlineup@example.com",
           "Bonuses + brand deals with clipper brands. Post line-up reels Mon/Wed/Fri.",
           (980, 1040, 1100, 1180, 1220, 1260), "780K", "5.9%", 3),
    _asset(11, "Box Braids Hub", "@boxbraids.hub", "TikTok", "Profile", "Non-Monetized", 58_900, 0,
           ("@braids.diary", "@braid.queen"), "Active", "Protective & Textured", "Pakistan",
           "11 Sep 2025", "boxbraids.hub@example.com",
           "New account; needs 10K more followers for Creator Rewards.",
           (0, 0, 0, 0, 0, 0), "330K", "7.0%", 4),
    _asset(12, "Hair Care Shorts", "Hair Care Shorts", "YouTube", "Channel", "Pending", 112_000, 0,
           ("@edges.on.fleek", "@silkpress.diary"), "Under Review", "Styling & Care", "Canada",
           "26 Sep 2025", "haircare.shorts@example.com",
           "YPP application under review. Shorts views qualify; reused-content check pending.",
           (0, 0, 0, 0, 0, 0), "1.1M", "4.4%", 5),
]


def demo_asset_records() -> list[Asset]:
    """v1.46.2: the 12 sample assets (ids 1-12, no store id) - [] unless CMP_DEMO_DATA=1 (app/data/demo_mode.py)."""
    return list(ASSET_RECORDS) if demo_data_enabled() else []


def platform_distribution(assets: list[Asset]) -> dict[str, dict]:
    """Per-platform asset count, followers and follower share (%). Kept for reports/panels."""
    total = sum(a.followers for a in assets) or 1
    result = {}
    for platform in ASSET_PLATFORMS:
        items = [a for a in assets if a.platform == platform]
        followers = sum(a.followers for a in items)
        result[platform] = {"count": len(items), "followers": followers, "share": round(followers * 100 / total)}
    return result
