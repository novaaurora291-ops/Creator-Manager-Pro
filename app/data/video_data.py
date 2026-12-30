from dataclasses import dataclass, field

from app.data.demo_mode import demo_data_enabled
from app.data.sample_data import CREATOR_RECORDS, Creator


DOWNLOAD_STATUSES = ["Pending", "Downloading", "Downloaded", "Failed"]
UPLOAD_STATUSES = ["Pending", "Scheduled", "Uploaded"]


@dataclass(frozen=True)
class Video:
    identifier: int
    caption: str
    username: str
    niche: str
    sub_niches: tuple[str, ...]
    audio_types: tuple[str, ...]
    platform: str
    country: str
    views: str
    likes: str
    url: str
    download_status: str
    upload_status: str
    date_added: str
    thumbnail: int
    duration: str
    favorite: bool = False
    saved_id: int | None = None   # v1.19.0: id in library_store.videos (None = demo row)
    photo_path: str = ""          # saved creator's local photo
    local_path: str = ""          # v1.24.0: downloaded video file (library_store videos.local_path)
    thumbnail_url: str = ""       # v1.24.0: platform thumbnail URL saved with the video (optional)
    thumbnail_path: str = ""      # v1.24.0: local thumbnail image saved with the video (optional)
    niche_slug: str | None = field(default=None, compare=False)  # DB niche link (video_niche_links; "" = unmatched); None = map niche on the fly
    # v1.36.0 clipboard import ("+ Add Video"): "" = normal row; "fetching" | "failed" = placeholder card / row of
    # app.services.clipboard_import; "ready" = just imported (Ready badge). import_error = the failure reason.
    import_state: str = field(default="", compare=False)
    import_error: str = field(default="", compare=False)
    # v1.60.0 a creator linked to several assets: "done/total" assets this video is uploaded to ("" = one asset)
    asset_uploads: str = field(default="", compare=False)
    # v1.46.0 Online mix (asset picked): "excel" = library / Excel row, "online" = read from the creator's profile
    # (not in the library yet), "" = no source badge (no asset picked). A skeleton card = "online" + import_state
    # "loading".
    source: str = field(default="", compare=False)
    # v1.65.6 Music Swap result of the downloaded file (library_store videos.music_status / music_note)
    music_status: str = field(default="", compare=False)
    music_note: str = field(default="", compare=False)


SAVED_VIDEO_OFFSET = 100_000  # identifiers of saved videos = offset + library id (never clash with demo ids)


VIDEO_CREATORS: dict[str, Creator] = {creator.username: creator for creator in CREATOR_RECORDS}
SAVED_VIDEO_CREATORS: dict[str, Creator] = {}  # filled by the Video Manager from creators.db ("@name" -> Creator)


def demo_video_creators() -> dict[str, Creator]:
    """v1.46.2: the sample creators by handle - {} unless CMP_DEMO_DATA=1 (app/data/demo_mode.py)."""
    return VIDEO_CREATORS if demo_data_enabled() else {}


def creator_for(username: str) -> Creator:
    """Demo creator, saved creator, or a plain placeholder so a row never crashes on an unknown handle."""
    found = demo_video_creators().get(username) or SAVED_VIDEO_CREATORS.get(username)
    if found is not None:
        return found
    return Creator(username=username, niche="", followers="", views="0", videos=0, pending=0, avatar=0,
                   country="Unknown", source="manual")

_VIDEO_SEEDS = [
    ("Protective style for summer", "@braid.queen", "1.2M", "87.4K", "Downloaded", "Pending"),
    ("How to do box braids for beginners", "@protective.hair", "860K", "62.1K", "Downloading", "Pending"),
    ("Silk press transformation on natural hair", "@silkpress.diary", "2.4M", "110K", "Pending", "Pending"),
    ("Twist out routine for loc retwisting", "@locs.by.lena", "540K", "38.2K", "Failed", "Pending"),
    ("Knotless braids: clean parts and gentle tension", "@braids.diary", "1.1M", "76.3K", "Downloaded", "Uploaded"),
    ("Kids natural hair care routine", "@kidstyles.co", "420K", "28.1K", "Downloaded", "Scheduled"),
    ("Heart braids tutorial for school days", "@heartbraids.kids", "980K", "55.7K", "Pending", "Pending"),
    ("360 waves: daily brush and durag routine", "@waves.world", "670K", "41.9K", "Downloaded", "Uploaded"),
    ("Before and after: big chop confidence", "@transformed.by.t", "2.1M", "98.5K", "Downloading", "Pending"),
    ("Skin fade and line-up in real time", "@fade.master", "750K", "46.2K", "Pending", "Pending"),
    ("Edge control that lasts all day", "@edges.on.fleek", "615K", "44.8K", "Downloaded", "Pending"),
    ("Box braids vs twists: which protective style?", "@braid.queen", "1.5M", "92.6K", "Downloaded", "Uploaded"),
    ("Wig install prep for protective styling", "@protective.hair", "705K", "51.4K", "Pending", "Pending"),
    ("Silk press trim and glossy finish", "@silkpress.diary", "1.3M", "84.2K", "Downloaded", "Scheduled"),
    ("Calm voice-over loc retwist tutorial", "@locs.by.lena", "488K", "36.9K", "Downloaded", "Uploaded"),
    ("Heart braid festival style for kids", "@heartbraids.kids", "823K", "60.5K", "Pending", "Pending"),
    ("Bubble braids and space buns for kids", "@kidstyles.co", "1.0M", "71.3K", "Downloaded", "Uploaded"),
    ("Taper fade with a natural beard blend", "@fade.master", "690K", "47.7K", "Failed", "Pending"),
    ("360 waves wolfing routine explained", "@waves.world", "940K", "68.2K", "Downloading", "Pending"),
    ("Big chop recovery and curl definition", "@transformed.by.t", "1.8M", "103K", "Downloaded", "Uploaded"),
    ("Soft edge styling without flakes", "@edges.on.fleek", "530K", "39.1K", "Downloaded", "Scheduled"),
    ("Protective summer braids aesthetic", "@braid.queen", "2.0M", "121K", "Pending", "Pending"),
    ("Wigs and weaves: protective install basics", "@protective.hair", "780K", "58.4K", "Downloaded", "Pending"),
    ("How to part neat box braids every time", "@braids.diary", "1.4M", "89.5K", "Downloaded", "Uploaded"),
    ("Silk press heat protection checklist", "@silkpress.diary", "660K", "42.3K", "Pending", "Pending"),
    ("Space buns for a playful weekend look", "@kidstyles.co", "910K", "64.9K", "Downloaded", "Scheduled"),
    ("Beginner heart braids with clean sections", "@heartbraids.kids", "1.2M", "80.6K", "Downloaded", "Pending"),
    ("Crown work for deeper 360 waves", "@waves.world", "1.1M", "74.2K", "Downloaded", "Uploaded"),
    ("Sharp line-up and subtle hair tattoo", "@lineup.legend", "590K", "40.8K", "Pending", "Pending"),
    ("Before and after natural hair reset", "@transformed.by.t", "2.3M", "132K", "Downloading", "Pending"),
    ("Starter locs: first-month maintenance", "@locs.by.lena", "870K", "59.7K", "Downloaded", "Uploaded"),
    ("No-talk edge styling aesthetic", "@edges.on.fleek", "445K", "33.5K", "Pending", "Pending"),
]


def _duration(index: int) -> str:
    seconds = 15 + (index * 7) % 45
    return f"0:{seconds:02d}"


VIDEO_RECORDS = [
    Video(
        identifier=index,
        caption=seed[0],
        username=seed[1],
        niche=VIDEO_CREATORS[seed[1]].niche,
        sub_niches=VIDEO_CREATORS[seed[1]].sub_niches,
        audio_types=VIDEO_CREATORS[seed[1]].audio_types,
        platform=VIDEO_CREATORS[seed[1]].platform,
        country=VIDEO_CREATORS[seed[1]].country,
        views=seed[2],
        likes=seed[3],
        url=f"https://www.instagram.com/reel/DEMO{index:04d}/",
        download_status=seed[4],
        upload_status=seed[5],
        date_added=f"{12 - (index - 1) // 3} Jan 2025",
        thumbnail=(VIDEO_CREATORS[seed[1]].avatar + index - 1) % 6,
        duration=_duration(index - 1),
        favorite=index % 7 == 1 or index % 11 == 0,
    )
    for index, seed in enumerate(_VIDEO_SEEDS, start=1)
]


def demo_video_records() -> list[Video]:
    """v1.46.2: the 32 sample videos (/reel/DEMO links) - [] unless CMP_DEMO_DATA=1 (app/data/demo_mode.py)."""
    return list(VIDEO_RECORDS) if demo_data_enabled() else []
