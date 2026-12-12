"""Country name helpers (v1.39.0) - the ONE place that maps a saved country text to the flag drawn for it.

Pure functions, no Qt and no network. The flag artwork for a code lives in `app.resources.flags` (code-drawn SVG, no
image files); the combo / label icons in `app.resources.icons.country_icon` / `country_pixmap`.

- ``country_code(text)``: "United States" / "USA" / "U.S." / "uk" / "Türkiye" -> ISO-3166 alpha-2 code ("us", "gb"
  ...); "" when the text is empty, "Unknown" / "Other" or a country without a drawn flag.
- ``is_all_countries(text)``: "All Countries" / "All" (the filter's catch-all option, drawn as a globe).
"""

import re
import unicodedata

ALL_COUNTRIES_LABELS = ("all countries", "all")
UNKNOWN_LABELS = ("", "unknown", "other", "none", "n/a", "na", "-", "—", "not set", "not detected")

# normalised name -> ISO 3166-1 alpha-2 code (lower case). Only countries app.resources.flags can draw.
_NAMES = {
    "united states": "us", "united states of america": "us", "usa": "us", "us": "us", "america": "us",
    "united kingdom": "gb", "uk": "gb", "great britain": "gb", "britain": "gb", "gb": "gb",
    "england": "gb-eng", "scotland": "gb-sct", "wales": "gb",
    "canada": "ca", "brazil": "br", "brasil": "br", "germany": "de", "deutschland": "de", "ghana": "gh",
    "puerto rico": "pr", "turkey": "tr", "turkiye": "tr", "pakistan": "pk",
    "united arab emirates": "ae", "uae": "ae", "emirates": "ae", "dubai": "ae",
    "india": "in", "nigeria": "ng", "france": "fr", "italy": "it", "ireland": "ie", "belgium": "be",
    "netherlands": "nl", "holland": "nl", "the netherlands": "nl", "russia": "ru", "russian federation": "ru",
    "spain": "es", "portugal": "pt", "mexico": "mx", "colombia": "co", "argentina": "ar", "australia": "au",
    "new zealand": "nz", "jamaica": "jm", "south africa": "za", "japan": "jp", "south korea": "kr", "korea": "kr",
    "republic of korea": "kr", "china": "cn", "philippines": "ph", "egypt": "eg", "saudi arabia": "sa", "ksa": "sa",
    "kenya": "ke", "sweden": "se", "norway": "no", "denmark": "dk", "finland": "fi", "switzerland": "ch",
    "poland": "pl", "ukraine": "ua", "indonesia": "id", "austria": "at", "greece": "gr", "israel": "il",
    "dominican republic": "do", "haiti": "ht", "trinidad and tobago": "tt", "trinidad": "tt", "cuba": "cu",
    "bangladesh": "bd", "morocco": "ma", "venezuela": "ve", "peru": "pe", "chile": "cl", "vietnam": "vn",
    "viet nam": "vn", "thailand": "th", "singapore": "sg", "ethiopia": "et", "senegal": "sn",
    "ivory coast": "ci", "cote d'ivoire": "ci", "cote divoire": "ci", "cameroon": "cm", "bahamas": "bs",
    "the bahamas": "bs", "barbados": "bb", "iran": "ir", "hungary": "hu", "romania": "ro", "czech republic": "cz",
    "czechia": "cz", "lebanon": "lb", "qatar": "qa", "uganda": "ug", "malaysia": "my", "sri lanka": "lk",
    "afghanistan": "af", "algeria": "dz", "tunisia": "tn", "iraq": "iq", "jordan": "jo", "kuwait": "kw",
    "bahrain": "bh", "oman": "om", "nepal": "np", "tanzania": "tz", "rwanda": "rw", "somalia": "so",
    "sierra leone": "sl", "liberia": "lr", "guyana": "gy", "honduras": "hn", "guatemala": "gt",
    "el salvador": "sv", "costa rica": "cr", "panama": "pa", "ecuador": "ec", "bolivia": "bo", "paraguay": "py",
    "uruguay": "uy", "luxembourg": "lu", "estonia": "ee", "lithuania": "lt", "latvia": "lv", "bulgaria": "bg",
    "croatia": "hr", "serbia": "rs", "slovenia": "si", "slovakia": "sk", "iceland": "is", "mali": "ml",
    "guinea": "gn", "chad": "td", "gabon": "ga", "benin": "bj", "burkina faso": "bf", "niger": "ne",
    "botswana": "bw", "zambia": "zm", "zimbabwe": "zw", "namibia": "na", "angola": "ao", "mozambique": "mz",
    "congo": "cg", "yemen": "ye", "syria": "sy", "kazakhstan": "kz", "uzbekistan": "uz", "taiwan": "tw",
    "hong kong": "hk", "cambodia": "kh", "myanmar": "mm", "laos": "la", "mongolia": "mn", "armenia": "am",
    "georgia": "ge", "azerbaijan": "az", "belarus": "by", "moldova": "md", "monaco": "mc", "malta": "mt",
    "cyprus": "cy", "albania": "al", "north macedonia": "mk", "bosnia and herzegovina": "ba", "kosovo": "xk",
    "nicaragua": "ni", "belize": "bz", "suriname": "sr", "grenada": "gd", "saint lucia": "lc", "st lucia": "lc",
    "antigua and barbuda": "ag", "dominica": "dm", "papua new guinea": "pg", "fiji": "fj", "samoa": "ws",
    "tonga": "to", "libya": "ly", "sudan": "sd", "south sudan": "ss", "eritrea": "er", "djibouti": "dj",
    "madagascar": "mg", "mauritius": "mu", "malawi": "mw", "lesotho": "ls", "eswatini": "sz", "gambia": "gm",
    "the gambia": "gm", "togo": "tg", "cape verde": "cv", "maldives": "mv", "bhutan": "bt", "brunei": "bn",
    "north korea": "kp", "kyrgyzstan": "kg", "tajikistan": "tj", "turkmenistan": "tm", "andorra": "ad",
    "liechtenstein": "li", "san marino": "sm", "montenegro": "me", "vatican": "va", "palestine": "ps",
}


def normalize_country(text: str | None) -> str:
    """Lower case, accents stripped, dots / extra spaces dropped, "&" -> "and" ("U.S.A." -> "usa")."""
    value = unicodedata.normalize("NFKD", (text or "").strip()).encode("ascii", "ignore").decode("ascii").lower()
    value = value.replace("&", " and ").replace("’", "'").replace(".", "")
    return re.sub(r"\s+", " ", value).strip()


def is_all_countries(text: str | None) -> bool:
    return normalize_country(text) in ALL_COUNTRIES_LABELS


def is_unknown_country(text: str | None) -> bool:
    return normalize_country(text) in UNKNOWN_LABELS


def country_code(text: str | None) -> str:
    """Flag code for a saved country text; "" when unknown / not a country with a drawn flag."""
    from app.resources.flags import FLAG_CODES   # pure-Python SVG table (Qt renders it in app.resources.icons)

    name = normalize_country(text)
    if name in UNKNOWN_LABELS or name in ALL_COUNTRIES_LABELS:
        return ""
    code = _NAMES.get(name, "")
    if not code and len(name) == 2 and name.isalpha():   # a bare ISO code saved as the country ("de", "pk")
        code = name
    return code if code in FLAG_CODES else ""
