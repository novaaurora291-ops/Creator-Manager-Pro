"""v1.64.0 Quick Creator Analytics: the 10 metrics of the analytics card, computed from REAL page data.

The platform readers (``quick_analytics_ig`` for Instagram) return raw numbers and text; ``compute`` turns them into
cards. Nothing is invented: a metric the data cannot answer is ``"—"`` with a reason, never a guess or a demo value.

Row 1  Engagement rate · Avg. views · Audio type · Primary language · Avg. video length
Row 2  Followers · Main niche (+ sub) · Country · Total views (recent videos) · Upload pace

Heuristics (shown as "auto-detected" on the card):
* Audio type: Instagram tells per reel whether its sound is licensed MUSIC or the creator's ORIGINAL audio. Original
  audio is counted as talking (voice-over), music as non voice-over. Majority wins (with the split as the sub text).
* Language: script (Urdu / Arabic / Devanagari / ...) and common-word scores over the bio + recent captions.
* Niche: CMP's own taxonomy (``niche_taxonomy``): keyword hits in bio, category, captions and hashtags.
* Country: the profile city, the posts' locations, then country / US-state / city names in the bio.
"""

from __future__ import annotations

import re
import time
from collections import Counter

DASH = "—"
# card audio value -> the Creator's audio_types (sample_data AUDIO_VOICE_OVER / AUDIO_NON_VOICE_OVER)
AUDIO_LABELS = {"Voice-over": ("Voice-over",), "Non Voice-over": ("Non Voice-over / Aesthetic",)}
RECENT = 12

US_STATES = {
    "AL": "Alabama", "AK": "Alaska", "AZ": "Arizona", "AR": "Arkansas", "CA": "California", "CO": "Colorado",
    "CT": "Connecticut", "DE": "Delaware", "FL": "Florida", "GA": "Georgia", "HI": "Hawaii", "ID": "Idaho",
    "IL": "Illinois", "IN": "Indiana", "IA": "Iowa", "KS": "Kansas", "KY": "Kentucky", "LA": "Louisiana", "ME": "Maine",
    "MD": "Maryland", "MA": "Massachusetts", "MI": "Michigan", "MN": "Minnesota", "MS": "Mississippi", "MO": "Missouri",
    "MT": "Montana", "NE": "Nebraska", "NV": "Nevada", "NH": "New Hampshire", "NJ": "New Jersey", "NM": "New Mexico",
    "NY": "New York", "NC": "North Carolina", "ND": "North Dakota", "OH": "Ohio", "OK": "Oklahoma", "OR": "Oregon",
    "PA": "Pennsylvania", "RI": "Rhode Island", "SC": "South Carolina", "SD": "South Dakota", "TN": "Tennessee",
    "TX": "Texas", "UT": "Utah", "VT": "Vermont", "VA": "Virginia", "WA": "Washington", "WV": "West Virginia",
    "WI": "Wisconsin", "WY": "Wyoming", "DC": "District of Columbia",
}
COUNTRIES = (
    "United States", "USA", "United Kingdom", "UK", "England", "Scotland", "Wales", "Ireland", "Canada", "Australia",
    "New Zealand", "Nigeria", "Ghana", "Kenya", "South Africa", "Jamaica", "Trinidad", "Barbados", "Bahamas", "Haiti",
    "Dominican Republic", "Puerto Rico", "Mexico", "Brazil", "Colombia", "Argentina", "Chile", "Peru", "Venezuela",
    "France", "Germany", "Spain", "Italy", "Portugal", "Netherlands", "Belgium", "Sweden", "Norway", "Denmark",
    "Poland", "Turkey", "Pakistan", "India", "Bangladesh", "Sri Lanka", "Nepal", "UAE", "Dubai", "Saudi Arabia",
    "Qatar", "Egypt", "Morocco", "Philippines", "Indonesia", "Malaysia", "Singapore", "Japan", "Korea", "China",
    "Vietnam", "Thailand",
)
COUNTRY_ALIASES = {"USA": "United States", "UK": "United Kingdom", "England": "United Kingdom",
                   "Scotland": "United Kingdom", "Wales": "United Kingdom", "Dubai": "UAE", "Trinidad":
                   "Trinidad and Tobago", "Korea": "South Korea"}
CITIES = {
    "houston": "United States", "atlanta": "United States", "new york": "United States", "nyc": "United States",
    "brooklyn": "United States", "los angeles": "United States", "chicago": "United States", "dallas": "United States",
    "miami": "United States", "detroit": "United States", "charlotte": "United States", "philadelphia": "United States",
    "baltimore": "United States", "memphis": "United States", "london": "United Kingdom", "manchester": "United Kingdom",
    "birmingham": "United Kingdom", "toronto": "Canada", "montreal": "Canada", "vancouver": "Canada", "lagos":
    "Nigeria", "abuja": "Nigeria", "accra": "Ghana", "nairobi": "Kenya", "johannesburg": "South Africa", "karachi":
    "Pakistan", "lahore": "Pakistan", "islamabad": "Pakistan", "delhi": "India", "mumbai": "India", "dhaka":
    "Bangladesh", "paris": "France", "berlin": "Germany", "madrid": "Spain", "sydney": "Australia", "melbourne":
    "Australia", "kingston": "Jamaica", "sao paulo": "Brazil", "mexico city": "Mexico",
}

LANG_WORDS = {
    "English": "the and you to is for this my your it of in on with that so what all get just me are was be have".split(),
    "Spanish": "el la de que y en los las por para con una mi tu es muy pero como".split(),
    "Portuguese": "o a de que e do da em um uma para com nao muito meu minha".split(),
    "French": "le la les de et des un une pour avec est pas je tu vous mon ma".split(),
    "Urdu (Roman)": "hai hain ka ki ke ko se mein main nahi kya aur bhi yeh ye woh tum aap bhai yaar".split(),
}


def _num(value) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if number == number else None   # NaN -> None


def short(number: float | None) -> str:
    if number is None:
        return DASH
    for size, unit in ((1e9, "B"), (1e6, "M"), (1e3, "K")):
        if abs(number) >= size:
            text = f"{number / size:.1f}".rstrip("0").rstrip(".")
            return f"{text}{unit}"
    return f"{number:,.0f}"


def mmss(seconds: float | None) -> str:
    if seconds is None:
        return DASH
    seconds = int(round(seconds))
    return f"{seconds // 60}:{seconds % 60:02d}"


def _avg(values) -> float | None:
    values = [v for v in (_num(x) for x in values) if v is not None]
    return sum(values) / len(values) if values else None


# ----- detectors
LANG_CODES = {"en": "English", "ur": "Urdu", "hi": "Hindi", "ar": "Arabic", "es": "Spanish", "pt": "Portuguese",
              "fr": "French", "de": "German", "it": "Italian", "ru": "Russian", "tr": "Turkish", "id": "Indonesian",
              "bn": "Bengali", "pa": "Punjabi", "ja": "Japanese", "ko": "Korean", "zh": "Chinese", "nl": "Dutch",
              "pl": "Polish", "vi": "Vietnamese", "th": "Thai", "fil": "Filipino", "ta": "Tamil", "te": "Telugu"}


def detect_language(texts, codes=()) -> tuple[str, str]:
    codes = Counter((c or "").split("-")[0].lower() for c in codes if c)
    if codes:
        code = codes.most_common(1)[0][0]
        if code in LANG_CODES:
            return LANG_CODES[code], "from speech captions"
    text = " ".join(t for t in texts if t)
    if not text.strip():
        return DASH, "no captions"
    scripts = Counter()
    for char in text:
        code = ord(char)
        if 0x0600 <= code <= 0x06FF or 0x0750 <= code <= 0x077F:
            scripts["arabic"] += 1
        elif 0x0900 <= code <= 0x097F:
            scripts["devanagari"] += 1
        elif 0x0400 <= code <= 0x04FF:
            scripts["cyrillic"] += 1
        elif char.isalpha() and code < 0x0250:
            scripts["latin"] += 1
    total = sum(scripts.values()) or 1
    if scripts["arabic"] / total > 0.3:
        urdu = sum(text.count(c) for c in "ٹڈڑںےگچپژ")
        return ("Urdu" if urdu >= 3 else "Arabic"), "auto-detected"
    if scripts["devanagari"] / total > 0.3:
        return "Hindi", "auto-detected"
    if scripts["cyrillic"] / total > 0.3:
        return "Russian", "auto-detected"
    words = Counter(w for w in re.findall(r"[a-zà-ÿ']+", text.lower()))
    scores = {lang: sum(words[w] for w in vocab) for lang, vocab in LANG_WORDS.items()}
    lang, score = max(scores.items(), key=lambda kv: kv[1])
    if score == 0:
        return DASH, "not enough text"
    return lang, "auto-detected"


def detect_audio(videos) -> tuple[str, str]:
    kinds = Counter(v.get("audio") for v in videos if v.get("audio") in ("music", "original"))
    total = sum(kinds.values())
    if not total:
        return DASH, "no audio info"
    talking = round(100 * kinds["original"] / total)
    value = "Voice-over" if talking >= 50 else "Non Voice-over"
    return value, f"{talking}% original sound / {100 - talking}% music"


def detect_country(user: dict, posts) -> tuple[str, str]:
    if user.get("country"):                            # YouTube About / TikTok region state it
        from app.services.quick_analytics_tt import REGIONS

        value = user["country"]
        value = REGIONS.get(value.upper(), value) if len(value) == 2 else value
        return COUNTRY_ALIASES.get(value, value), "channel About" if len(user["country"]) > 2 else "account region"
    candidates = [user.get("city") or ""] + [p.get("location") or "" for p in posts] + [user.get("bio") or ""]
    votes = Counter()
    where = {}
    for index, text in enumerate(candidates):
        country = _country_of(text)
        if country:
            weight = 3 if index == 0 else 1
            votes[country] += weight
            where.setdefault(country, text.strip().split("\n")[0][:40])
    if not votes:
        return DASH, "not on profile"
    country = votes.most_common(1)[0][0]
    return country, where.get(country, "")


def _country_of(text: str) -> str | None:
    if not text:
        return None
    low = text.lower()
    for name in COUNTRIES:
        if re.search(r"(?<![a-z])" + re.escape(name.lower()) + r"(?![a-z])", low):
            return COUNTRY_ALIASES.get(name, name)
    for name in US_STATES.values():
        if re.search(r"(?<![a-z])" + re.escape(name.lower()) + r"(?![a-z])", low):
            return "United States"
    match = re.search(r",\s*([A-Z]{2})\b", text)
    if match and match.group(1) in US_STATES:
        return "United States"
    for city, country in CITIES.items():
        if re.search(r"(?<![a-z])" + re.escape(city) + r"(?![a-z])", low):
            return country
    return None


def detect_niche(user: dict, posts, groups=None) -> tuple[str, str]:
    from app.data import niche_taxonomy as nt

    text = " ".join([user.get("bio") or "", user.get("category") or ""] +
                    [p.get("caption") or "" for p in posts]).lower()
    hashtags = " ".join(re.findall(r"#(\w+)", text))
    text = text + " " + hashtags
    groups = groups if groups is not None else nt.get_taxonomy()
    keyword_map = dict(nt.NICHE_KEYWORDS)
    best = None
    for group in groups:
        words = list(keyword_map.get(group.slug, ())) + [group.label.lower()]
        score = sum(text.count(w.lower()) for w in words if w)
        subs = []
        for sub in group.subs:
            name = sub.name.lower()
            hits = text.count(name) + text.count(name.replace(" ", ""))
            if hits:
                subs.append((hits, sub.name))
                score += hits
        if score and (best is None or score > best[0]):
            best = (score, group.label, [name for _hits, name in sorted(subs, reverse=True)[:2]])
    if best is None:
        return DASH, "no niche keywords"
    return best[1], ("Sub: " + ", ".join(best[2])) if best[2] else "auto-detected"


# ----- the card
def compute(raw: dict, now: float | None = None, groups=None) -> dict:
    """Raw reader data -> {"metrics": [10 x {key, label, value, sub}], "user": {...}}."""
    user = raw.get("user") or {}
    posts = [p for p in raw.get("posts") or [] if isinstance(p, dict)]
    views_by_code = {r.get("code"): r.get("views") for r in raw.get("reels") or [] if isinstance(r, dict)}
    videos = [p for p in posts if p.get("type") == 2][:RECENT]
    for video in videos:
        if _num(video.get("views")) is None and video.get("code") in views_by_code:
            video["views"] = views_by_code[video["code"]]
    recent = videos or posts[:RECENT]
    followers = _num(user.get("followers"))

    likes, comments = _avg(p.get("likes") for p in recent), _avg(p.get("comments") for p in recent)
    if followers and likes is not None:
        engagement = (likes + (comments or 0)) / followers * 100
        eng_value, eng_sub = f"{engagement:.1f}%", f"last {len(recent)} {'videos' if videos else 'posts'}"
    else:
        eng_value, eng_sub = DASH, "no likes data"

    view_values = [v for v in (_num(p.get("views")) for p in videos) if v is not None]
    if not view_values:
        view_values = [v for v in (_num(r.get("views")) for r in raw.get("reels") or [] if not r.get("pinned"))
                       if v is not None][:RECENT]
    avg_views = sum(view_values) / len(view_values) if view_values else None
    total_views = sum(view_values) if view_values else None

    durations = [d for d in (_num(p.get("duration")) for p in videos) if d]
    avg_len = sum(durations) / len(durations) if durations else None

    times = sorted((int(p.get("t") or 0) for p in recent if p.get("t") and not p.get("pinned")), reverse=True)
    if len(times) >= 2 and times[0] > times[-1]:
        weeks = max((times[0] - times[-1]) / 604800, 1 / 7)
        pace = (len(times) - 1) / weeks
        pace_value = f"{pace:.1f} / week"
        last_days = ((now or time.time()) - times[0]) / 86400
        pace_sub = "last post today" if last_days < 1 else f"last post {int(last_days)} d ago"
    else:
        pace_value, pace_sub = DASH, "not enough posts"

    audio, audio_sub = detect_audio(videos)
    language, language_sub = detect_language([user.get("bio") or ""] + [p.get("caption") or "" for p in recent],
                                             [p.get("lang") for p in recent] or ([user["language"]] if user.get("language")
                                                                                else []))
    niche, niche_sub = detect_niche(user, recent, groups)
    country, country_sub = detect_country(user, posts)
    posts_count = _num(user.get("posts"))
    channel_views = _num(user.get("total_views"))
    metrics = [
        {"key": "engagement", "label": "Engagement Rate", "value": eng_value, "sub": eng_sub},
        {"key": "avg_views", "label": "Avg. Views", "value": short(avg_views),
         "sub": f"last {len(view_values)} videos" if view_values else "no views data"},
        {"key": "audio", "label": "Audio Type", "value": audio, "sub": audio_sub},
        {"key": "language", "label": "Primary Language", "value": language, "sub": language_sub},
        {"key": "length", "label": "Avg. Video Length", "value": mmss(avg_len),
         "sub": f"last {len(durations)} videos" if durations else "no videos"},
        {"key": "followers", "label": "Total Followers", "value": short(followers),
         "sub": (f"{posts_count:,.0f} total {'videos' if channel_views else 'posts'}" if posts_count is not None
                 else "")},
        {"key": "niche", "label": "Main Niche", "value": niche, "sub": niche_sub},
        {"key": "country", "label": "Country", "value": country, "sub": country_sub},
        {"key": "total_views", "label": "Total Views", "value": short(channel_views if channel_views else total_views),
         "sub": "all-time channel views" if channel_views else
         (f"across last {len(view_values)} videos" if view_values else "no views data")},
        {"key": "pace", "label": "Upload Pace", "value": pace_value, "sub": pace_sub},
    ]
    note = user.get("note") or ""
    if user.get("signedOut") and not raw.get("reels"):
        note = "sign in to see"
    for metric in metrics:                      # the platform hides it: say so instead of a technical reason
        if note and metric["value"] in (DASH, None, "") and metric["key"] in ("engagement", "audio", "length", "pace",
                                                                             "avg_views", "total_views"):
            metric["sub"] = note
    for metric in metrics:                      # never NaN / None / "undefined" on the card
        for field in ("value", "sub"):
            text = str(metric[field]) if metric[field] is not None else ""
            metric[field] = DASH if field == "value" and (not text or text.lower() in ("nan", "none", "undefined")) \
                else text
    summary = {"username": user.get("username") or "", "full_name": user.get("full_name") or "",
               "followers": int(followers) if followers is not None else None, "bio": user.get("bio") or "",
               "picture": user.get("pic") or "", "niche": niche if niche != DASH else "",
               "sub_niches": [s.strip() for s in niche_sub[5:].split(",")] if niche_sub.startswith("Sub: ") else [],
               "audio": audio if audio != DASH else "", "country": country if country != DASH else "",
               "language": language if language != DASH else "",
               "total_views": int(channel_views or total_views or 0),
               "videos": int(posts_count) if posts_count is not None else 0,
               "profile_url": user.get("profile") or ""}
    return {"metrics": metrics, "user": summary}
