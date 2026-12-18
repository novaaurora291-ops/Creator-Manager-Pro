"""Centralized fictional demo data for the GUI-only application."""

from dataclasses import dataclass, field, replace

from app.data.demo_mode import demo_data_enabled


# v1.46.2: everything below is fictional sample data, shown only with CMP_DEMO_DATA=1 (app/data/demo_mode.py).
# Use the demo_*() accessors at the bottom of this module, never the raw lists, for anything the app shows.
DEMO = {
    "label": "Demo data",
    "date_range_label": "Last 30 Days",
    "historical_dates": "15 Dec 2024 - 14 Jan 2025",
    "profile": {"name": "Media Manager", "role": "Admin", "avatar": 1},
    "storage": {"used_gb": 128, "capacity_gb": 500, "percent": 26},
}


@dataclass(frozen=True)
class Creator:
    username: str
    niche: str
    followers: str
    views: str
    videos: int
    pending: int
    avatar: int
    status: str = "Active"
    favorite: bool = False
    platform: str = ""  # v1.37.0: no Instagram default - "" = not confirmed (neutral badge, "Unknown")
    country: str = "United States"
    joined: str = "12 Jan 2025"
    photo_path: str = ""
    total_views: str | None = None
    sub_niches: tuple[str, ...] = ()
    audio_types: tuple[str, ...] = ()
    # Real-creator fields (SQLite, app/storage/creator_store.py). Demo records keep the defaults.
    id: int | None = None
    display_name: str = ""
    bio: str = ""
    posts: str = ""
    language: str = ""
    profile_url: str = ""
    source: str = "demo"  # "demo" | "auto_import" | "manual"
    # DB niche links (app/storage/taxonomy_store.py) loaded with saved creators; None = not loaded (demo records):
    # app.data.niche_taxonomy maps the niche / sub_niches texts on the fly with the same rules. "" = unmatched.
    # Derived data, excluded from == (compare=False) so a stored creator equals the same record built in code.
    niche_slug: str | None = field(default=None, compare=False)
    sub_niche_slugs: tuple[str, ...] | None = field(default=None, compare=False)


HAIR_NICHES = {
    "Protective & Textured": ["Dreadlocks", "Silk Press", "Box Braids", "Twists", "Wigs/Weaves"],
    "Barber & Modern Cuts": ["Taper/Fade", "Buzz Cut", "360 Waves", "Line-Up", "Hair Tattoo"],
    "Transformations": ["Before/After", "Big Chop", "Hair Fibers"],
    "Styling & Care": ["Durags/Bonnets", "Edge Control", "Co-Washing"],
    "Female Kids Styles": ["Bubble Braids", "Space Buns", "Silk Press Kids", "Ponytails & Puffs", "Box Braids Kids", "Heart Braids"],
}
AUDIO_VOICE_OVER = "Voice-over"
AUDIO_NON_VOICE_OVER = "Non Voice-over / Aesthetic"
AUDIO_TYPES = (AUDIO_VOICE_OVER, AUDIO_NON_VOICE_OVER)


CREATORS = [
    Creator("@ali.reels", "Comedy", "125K", "1.2M", 24, 18, 0),
    Creator("@sana.style", "Fashion", "84K", "860K", 32, 7, 1),
    Creator("@techwithhamza", "Tech", "210K", "750K", 28, 12, 2),
    Creator("@foodie.girl", "Food", "96K", "530K", 18, 5, 3),
    Creator("@fit_umar", "Fitness", "150K", "420K", 36, 11, 4),
]

CREATOR_RECORDS = [
    replace(CREATORS[0], favorite=True, total_views="2.4M"),
    replace(CREATORS[1], country="United Kingdom", joined="18 Jan 2025"),
    replace(CREATORS[2], status="Paused", country="Pakistan", joined="22 Jan 2025"),
    replace(CREATORS[3], favorite=True, country="Canada", joined="25 Jan 2025"),
    replace(CREATORS[4], joined="28 Jan 2025"),
    Creator("@travelwithzara", "Travel", "68K", "310K", 22, 9, 1, favorite=True, country="United Arab Emirates", joined="2 Feb 2025"),
    Creator("@motivmind", "Motivation", "72K", "280K", 15, 6, 5, status="Pending", country="Pakistan", joined="5 Feb 2025"),
    Creator("@lifestyle.ayesha", "Lifestyle", "110K", "610K", 27, 8, 3, favorite=True, country="Pakistan", joined="8 Feb 2025"),
    Creator("@dailyfacts", "Education", "95K", "480K", 31, 9, 0, joined="11 Feb 2025"),
    Creator("@healthbyamna", "Health", "62K", "220K", 20, 6, 3, status="Paused", favorite=True, country="Pakistan", joined="14 Feb 2025"),
    Creator("@carsworld", "Automotive", "88K", "390K", 26, 10, 4, joined="17 Feb 2025"),
    Creator("@artistry.pk", "Art & Design", "70K", "260K", 19, 7, 1, favorite=True, country="Pakistan", joined="20 Feb 2025"),
    Creator("@braid.queen", "Protective & Textured", "210K", "1.2M", 24, 6, 1, favorite=True, sub_niches=("Box Braids", "Twists"), audio_types=(AUDIO_VOICE_OVER,)),
    Creator("@locs.by.lena", "Protective & Textured", "132K", "890K", 28, 4, 3, country="United Kingdom", joined="16 Jan 2025", sub_niches=("Dreadlocks",), audio_types=(AUDIO_NON_VOICE_OVER,)),
    Creator("@silkpress.diary", "Protective & Textured", "95K", "530K", 18, 4, 1, status="Paused", country="Canada", joined="19 Jan 2025", sub_niches=("Silk Press",), audio_types=AUDIO_TYPES),
    Creator("@protective.hair", "Protective & Textured", "98K", "420K", 12, 3, 3, joined="21 Jan 2025", sub_niches=("Box Braids", "Wigs/Weaves"), audio_types=(AUDIO_VOICE_OVER,)),
    Creator("@braids.diary", "Protective & Textured", "140K", "680K", 18, 4, 3, country="United Kingdom", joined="23 Jan 2025", sub_niches=("Box Braids",), audio_types=(AUDIO_VOICE_OVER,)),
    Creator("@fade.master", "Barber & Modern Cuts", "180K", "860K", 32, 9, 2, platform="TikTok", joined="26 Jan 2025", sub_niches=("Taper/Fade",), audio_types=AUDIO_TYPES),
    Creator("@waves.world", "Barber & Modern Cuts", "160K", "720K", 24, 6, 0, favorite=True, platform="YouTube", country="United Kingdom", joined="29 Jan 2025", sub_niches=("360 Waves",), audio_types=(AUDIO_VOICE_OVER,)),
    Creator("@lineup.legend", "Barber & Modern Cuts", "74K", "280K", 16, 5, 4, status="Pending", country="Pakistan", joined="1 Feb 2025", sub_niches=("Line-Up", "Hair Tattoo"), audio_types=(AUDIO_NON_VOICE_OVER,)),
    Creator("@transformed.by.t", "Transformations", "145K", "1.1M", 22, 5, 3, country="Canada", joined="4 Feb 2025", sub_niches=("Before/After", "Big Chop"), audio_types=AUDIO_TYPES),
    Creator("@edges.on.fleek", "Styling & Care", "88K", "390K", 19, 4, 1, joined="7 Feb 2025", sub_niches=("Edge Control",), audio_types=(AUDIO_NON_VOICE_OVER,)),
    Creator("@kidstyles.co", "Female Kids Styles", "120K", "750K", 28, 7, 3, favorite=True, country="United Kingdom", joined="10 Feb 2025", sub_niches=("Bubble Braids", "Space Buns"), audio_types=(AUDIO_VOICE_OVER,)),
    Creator("@heartbraids.kids", "Female Kids Styles", "106K", "680K", 21, 5, 1, joined="13 Feb 2025", sub_niches=("Heart Braids", "Box Braids Kids"), audio_types=AUDIO_TYPES),
]

# v1.40.0: Dashboard "Recent Creators" demo row (owner's mockup V3) - fictional multi-platform creators shown with the
# app's code-drawn avatars (no photos of real people). Kept apart from CREATORS, which the other demo sections use.
RECENT_CREATORS = [
    Creator("@ayesha.cooks", "Food", "482K", "3.1M", 64, 9, 1, platform="Instagram", country="Pakistan",
            display_name="Ayesha Khan"),
    Creator("@techwithhamza", "Tech", "1.2M", "8.4M", 128, 12, 2, platform="YouTube", country="Pakistan",
            display_name="Tech With Hamza"),
    Creator("@saramalik.style", "Fashion", "2.4M", "12M", 96, 15, 3, platform="TikTok", country="Pakistan",
            display_name="Sara Malik"),
    Creator("@usmanfit", "Fitness", "310K", "1.9M", 41, 6, 4, platform="Facebook", country="Pakistan",
            display_name="Usman Fitness"),
    Creator("@zara.wanders", "Travel", "156K", "940K", 37, 4, 5, platform="Instagram", country="United Arab Emirates",
            display_name="Zara Travels"),
]

# v1.37.0: the dataclass no longer defaults to Instagram. v1.39.0: neither does the demo data - a demo creator
# without a stated platform shows the neutral "Unknown" badge like any other unconfirmed creator.

GENERAL_CREATOR_CATEGORIES = ["Comedy", "Fashion", "Tech", "Food", "Fitness", "Travel", "Motivation"]
CREATOR_CATEGORIES = [*HAIR_NICHES, *GENERAL_CREATOR_CATEGORIES]
CREATOR_NICHES = CREATOR_CATEGORIES + ["Lifestyle", "Education", "Health", "Automotive", "Art & Design"]
CREATOR_PLATFORMS = ["Instagram", "Facebook", "YouTube", "TikTok"]
CREATOR_STATUSES = ["Active", "Paused", "Pending"]
CREATOR_COUNTRIES = ["United States", "United Kingdom", "Pakistan", "Canada", "United Arab Emirates", "Other"]
COUNTRY_UNKNOWN = "Unknown"
CREATOR_LANGUAGES = ["English", "Urdu", "Hindi", "Arabic", "Spanish", "French", "Portuguese", "German", "Other", "Unknown"]

CREATOR_VIDEO_LIBRARY = {
    "@ali.reels": [
        {"caption": "Funny moment at gym", "views": "125K", "likes": "8.7K", "status": "Downloaded", "thumbnail": 0},
        {"caption": "Desi life really", "views": "98K", "likes": "6.2K", "status": "Pending", "thumbnail": 3},
        {"caption": "When mom calls", "views": "1.2M", "likes": "45K", "status": "Ready", "thumbnail": 1},
    ]
}
for _creator in CREATOR_RECORDS:
    CREATOR_VIDEO_LIBRARY.setdefault(
        _creator.username,
        [
            {"caption": f"{_creator.niche} highlight reel", "views": _creator.views, "likes": "8.7K", "status": "Downloaded", "thumbnail": _creator.avatar},
            {"caption": "Behind the scenes", "views": "98K", "likes": "6.2K", "status": "Pending", "thumbnail": (_creator.avatar + 1) % 6},
            {"caption": "Latest creator update", "views": "75K", "likes": "4.8K", "status": "Ready", "thumbnail": (_creator.avatar + 2) % 6},
        ],
    )

STATISTICS = [
    {"label": "Total Creators", "value": "12", "icon": "users", "trend": "+2 this month"},
    {"label": "Total Videos", "value": "248", "icon": "video", "trend": "+18 this week"},
    {"label": "Downloaded", "value": "186", "icon": "download", "detail": "186 / 248", "progress": 75},
    {"label": "Uploaded", "value": "142", "icon": "upload-cloud", "detail": "142 / 248", "progress": 57},
    {"label": "Managed Assets", "value": "8", "icon": "layers", "trend": "+1 this month"},
    {"label": "Est. Monthly Earnings", "value": "$320", "icon": "money", "trend": "+12%", "spark": True},
]

PLATFORMS = [
    ("Instagram", 4, "50%", "#F252A7"),
    ("Facebook", 2, "25%", "#2498EE"),
    ("YouTube", 1, "12%", "#FF252B"),
    ("TikTok", 1, "12%", "#171717"),
]

VIDEO_ACTIVITY = [
    ("1 Jan", 18, 13),
    ("3 Jan", 27, 12),
    ("5 Jan", 24, 16),
    ("7 Jan", 36, 22),
    ("9 Jan", 20, 15),
    ("11 Jan", 31, 19),
    ("13 Jan", 27, 14),
]

TASKS = [
    ("download", "Videos to Download", "12"),
    ("upload-cloud", "Videos to Upload", "8"),
    ("video", "Pending Uploads", "18"),
    ("refresh", "Check Creator Updates", "6"),
    ("check-circle", "Completed Today", "14"),
]

VIDEOS = [
    {"creator": 0, "username": "@ali.reels", "caption": "Funny moment...", "views": "125K", "likes": "8.7K", "download": "Downloaded", "upload": "Pending", "status": "Ready"},
    {"creator": 1, "username": "@sana.style", "caption": "Morning vibe...", "views": "98K", "likes": "6.2K", "download": "Downloaded", "upload": "Pending", "status": "Ready"},
    {"creator": 2, "username": "@techwithhamza", "caption": "New gadget review", "views": "1.2M", "likes": "45K", "download": "Download", "upload": "Pending", "status": "Queued"},
    {"creator": 3, "username": "@foodie.girl", "caption": "Street food tour", "views": "530K", "likes": "22K", "download": "Download", "upload": "Pending", "status": "Queued"},
    {"creator": 4, "username": "@fit_umar", "caption": "Workout tips...", "views": "420K", "likes": "38K", "download": "Download", "upload": "Pending", "status": "Queued"},
]

ACTIVITIES = [
    ("download", "Downloaded: Funny moment... (@ali.reels)", "10 min ago"),
    ("upload", "Uploaded: Morning vibe... (@sana.style)", "1 hour ago"),
    ("user-plus", "New creator added: @techwithhamza", "3 hours ago"),
    ("file", "Excel file imported (248 videos)", "5 hours ago"),
    ("video", "Video marked as uploaded (@foodie.girl)", "7 hours ago"),
    ("settings", "Settings updated", "12 hours ago"),
]

NAVIGATION = [
    ("dashboard", "Dashboard", "home"),
    ("creators", "Creators", "user"),
    ("videos", "Video Manager", "video"),
    ("assets", "My Assets", "layers"),
    ("excel", "Excel Sync", "file"),
    ("reports", "Reports", "chart"),
    ("settings", "Settings", "settings"),
]


# --------------------------------------------------------------------------- v1.46.2 "Real data only" accessors
# The app reads the sample data only through these: [] / {} unless CMP_DEMO_DATA=1 (app/data/demo_mode.py).

def demo_creator_records() -> list[Creator]:
    """The 25 sample creators (Creators page / Add Video list) - [] unless demo data is enabled."""
    return list(CREATOR_RECORDS) if demo_data_enabled() else []


def demo_video_library() -> dict[str, list[dict]]:
    """Fake 'Recent Videos' rows of the sample creators (Creator Details) - {} unless demo data is enabled."""
    return CREATOR_VIDEO_LIBRARY if demo_data_enabled() else {}


# v1.46.2: header profile shown with real data (no fictional "Media Manager / Admin")
REAL_PROFILE = {"name": "You", "role": "This PC", "avatar": 1}


def header_profile() -> dict:
    return DEMO["profile"] if demo_data_enabled() else REAL_PROFILE
