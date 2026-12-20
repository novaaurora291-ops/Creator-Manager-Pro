"""v1.59.3 (owner: "copy Clipro's General Download Settings exactly"): File Format, Caption Length, Limit Hashtags and
Remove @mention - the caption / file-name logic copied from Clipro ``core/config.py`` (functions ``fit_caption_length``,
``cut_text_keep_hashtags``, ``process_caption_text``, ``build_caption_title``, ``caption_filename_stem``,
``rename_to_caption_title`` and their helpers, [CAPTION FIT 2026-11-29]), with Clipro's QSettings getters replaced by
CMP's settings (``download_settings`` keys ``captions/file_format``, ``captions/limit``, ``captions/limit_hashtags``,
``captions/remove_mention``).

File Format (Clipro ``general/caption_mode``):
    0  Video ID (caption .txt file)          -> <id>.mp4 + <id>.txt (CMP's behaviour before v1.59.3, the default)
    1  Only Title + Hashtags (rename video)  -> "<caption>.mp4", no .txt
    2  Video ID Only                         -> <id>.mp4, no caption (the caption pipeline is skipped)
"""

from __future__ import annotations

import os
from typing import Optional

FILE_FORMATS = ((0, "Video ID (caption .txt file)"), (1, "Only Title + Hashtags (rename video)"),
                (2, "Video ID Only"))
LENGTHS = (60, 80, 100, 120, 150)
MAX_HASHTAGS = 50


def _ds():
    from app.services import download_settings

    return download_settings


def get_caption_mode() -> int:
    try:
        value = int(_ds()._get("captions/file_format", 0))
    except (TypeError, ValueError):
        return 0
    return value if value in (0, 1, 2) else 0


def set_caption_mode(value: int) -> None:
    _ds()._set("captions/file_format", int(value) if int(value) in (0, 1, 2) else 0)


def is_remove_mention_enabled() -> bool:
    return str(_ds()._get("captions/remove_mention", "false")).lower() in ("true", "1", "yes")


def set_remove_mention(on: bool) -> None:
    _ds()._set("captions/remove_mention", "true" if on else "false")


def get_hashtag_limit() -> int:
    """0 = keep all hashtags."""
    try:
        return max(0, min(MAX_HASHTAGS, int(_ds()._get("captions/limit_hashtags", 0))))
    except (TypeError, ValueError):
        return 0


def set_hashtag_limit(value: int) -> None:
    _ds()._set("captions/limit_hashtags", max(0, min(MAX_HASHTAGS, int(value))))


def get_caption_length() -> int:
    """Clipro ``ai/max_len``; CMP keeps it in ``captions/limit`` (the AI caption limit too)."""
    try:
        n = int(_ds().caption_value("limit"))
    except Exception:  # noqa: BLE001
        n = 100
    return n if n >= 20 else 100


def ai_hashtag_count() -> int:
    """How many hashtags an AI caption has: Limit Hashtags when it is 1-3, else 3 (Clipro)."""
    n = get_hashtag_limit()
    return n if 1 <= n <= 3 else 3


def fit_caption_length(text: str, limit: Optional[int] = None) -> str:
    """[CAPTION FIT 2026-11-29] Make *text* at most *limit* characters (default: the user's
    Caption Length), counted on its one-line form (whitespace runs = 1 character, so the
    .txt and the file name agree; hashtags and emojis count). Hashtags go first, last one
    first, whole; then the rest is cut at a word boundary. A word or hashtag is never cut
    in half ('' when not even one whole word fits, so callers keep the video ID)."""
    import re
    if not text:
        return text
    if limit is None:
        limit = get_caption_length()
    if not limit or limit <= 0:
        return text

    def flat(s: str) -> str:
        return re.sub(r'\s+', ' ', s).strip()

    def tidy(s: str) -> str:
        s = re.sub(r'[ \t]+', ' ', s)
        s = re.sub(r' *\n *', '\n', s)
        s = re.sub(r'\n{3,}', '\n\n', s)
        return s.strip().rstrip(' \t\n|\u00b7\u2022-\u2013\u2014,;:').strip()

    t = text
    while len(flat(t)) > limit:
        tags = list(re.finditer(r'#\w+(?!\w)', t))
        if not tags:
            break
        m = tags[-1]
        t = tidy(t[:m.start()] + t[m.end():])
    if len(flat(t)) <= limit:
        return t
    f = flat(t)
    cut = f[:limit]
    if limit < len(f) and not f[limit].isspace():
        sp = cut.rfind(' ')
        cut = cut[:sp] if sp > 0 else ''
    cut = tidy(cut)
    if cut.split() and cut.split()[-1].startswith('#') and cut.split()[-1] not in f.split():
        cut = tidy(cut.rsplit(' ', 1)[0]) if ' ' in cut else ''
    return cut



def cut_text_keep_hashtags(text: str, limit: int) -> str:
    """Shorten *text* to *limit* characters without cutting a hashtag.

    A hashtag that would be cut by the character limit is dropped whole.
    """
    import re
    if not text or len(text) <= limit:
        return text
    clipped = text[:limit]
    if not text[limit].isspace():
        # The cut landed inside a token; drop it when it is a hashtag.
        match = re.search(r'#\S*$', clipped)
        if match:
            clipped = clipped[:match.start()]
    return clipped.rstrip()


def process_caption_text(text: str, limit: Optional[int] = None) -> str:
    """Apply *Remove @ Mention*, *Limit Hashtags* and (since [CAPTION FIT 2026-11-29])
    *Caption Length* settings to *text*."""
    import re
    if not text:
        return text

    if is_remove_mention_enabled():
        text = re.sub(r'@[\w.]+', '', text)

    tag_limit = get_hashtag_limit()   # [CAPTION FIT 2026-11-29] (was `limit`; that name is the length now)
    if tag_limit > 0:
        hashtags = re.findall(r'#\w+', text)
        for tag in hashtags[tag_limit:]:
            # Whole-tag boundary: removing '#hair' must not eat the start
            # of '#hairtransformation'.
            text = re.sub(re.escape(tag) + r'(?!\w)', '', text, count=1)

    text = re.sub(r'[ \t]+', ' ', text)
    text = re.sub(r'\n{3,}', '\n\n', text)
    return fit_caption_length(text.strip(), limit)   # [CAPTION FIT 2026-11-29]


# ---------------------------------------------------------------------------
# Caption title picker (Instagram, Facebook, TikTok caption modes)
# ---------------------------------------------------------------------------
CAPTION_TITLE_LIMIT = 100

_PLACE_NAMES = frozenset(n.lower() for n in (
    'Afghanistan', 'Albania', 'Algeria', 'Andorra', 'Angola', 'Argentina', 'Armenia',
    'Australia', 'Austria', 'Azerbaijan', 'Bahamas', 'Bahrain', 'Bangladesh', 'Barbados',
    'Belarus', 'Belgium', 'Belize', 'Benin', 'Bhutan', 'Bolivia', 'Bosnia',
    'Bosnia and Herzegovina', 'Botswana', 'Brazil', 'Brunei', 'Bulgaria', 'Burkina Faso',
    'Burundi', 'Cambodia', 'Cameroon', 'Canada', 'Cape Verde', 'Chad', 'Chile', 'China',
    'Colombia', 'Comoros', 'Congo', 'Costa Rica', 'Croatia', 'Cuba', 'Cyprus', 'Czechia',
    'Czech Republic', 'Denmark', 'Djibouti', 'Dominica', 'Dominican Republic', 'Ecuador',
    'Egypt', 'El Salvador', 'England', 'Eritrea', 'Estonia', 'Eswatini', 'Ethiopia',
    'Fiji', 'Finland', 'France', 'Gabon', 'Gambia', 'Georgia', 'Germany', 'Ghana',
    'Greece', 'Grenada', 'Guatemala', 'Guinea', 'Guyana', 'Haiti', 'Honduras',
    'Hong Kong', 'Hungary', 'Iceland', 'India', 'Indonesia', 'Iran', 'Iraq', 'Ireland',
    'Israel', 'Italy', 'Ivory Coast', 'Jamaica', 'Japan', 'Jordan', 'Kazakhstan', 'Kenya',
    'Kiribati', 'Korea', 'South Korea', 'North Korea', 'Kosovo', 'Kuwait', 'Kyrgyzstan',
    'Laos', 'Latvia', 'Lebanon', 'Lesotho', 'Liberia', 'Libya', 'Liechtenstein',
    'Lithuania', 'Luxembourg', 'Macau', 'Madagascar', 'Malawi', 'Malaysia', 'Maldives',
    'Mali', 'Malta', 'Mauritania', 'Mauritius', 'Mexico', 'Micronesia', 'Moldova',
    'Monaco', 'Mongolia', 'Montenegro', 'Morocco', 'Mozambique', 'Myanmar', 'Namibia',
    'Nauru', 'Nepal', 'Netherlands', 'New Zealand', 'Nicaragua', 'Niger', 'Nigeria',
    'North Macedonia', 'Norway', 'Oman', 'Pakistan', 'Palau', 'Palestine', 'Panama',
    'Papua New Guinea', 'Paraguay', 'Peru', 'Philippines', 'Poland', 'Portugal',
    'Puerto Rico', 'Qatar', 'Romania', 'Russia', 'Rwanda', 'Samoa', 'San Marino',
    'Saudi Arabia', 'Scotland', 'Senegal', 'Serbia', 'Seychelles', 'Sierra Leone',
    'Singapore', 'Slovakia', 'Slovenia', 'Somalia', 'South Africa', 'South Sudan',
    'Spain', 'Sri Lanka', 'Sudan', 'Suriname', 'Sweden', 'Switzerland', 'Syria',
    'Taiwan', 'Tajikistan', 'Tanzania', 'Thailand', 'Togo', 'Tonga',
    'Trinidad and Tobago', 'Tunisia', 'Turkey', 'Türkiye', 'Turkmenistan', 'Tuvalu',
    'Uganda', 'Ukraine', 'United Arab Emirates', 'UAE', 'United Kingdom', 'UK',
    'Great Britain', 'United States', 'United States of America', 'USA', 'US',
    'America', 'Uruguay', 'Uzbekistan', 'Vanuatu', 'Vatican', 'Venezuela', 'Vietnam',
    'Wales', 'Yemen', 'Zambia', 'Zimbabwe',
    # US states — common in location lines such as "Austin, Texas".
    'Alabama', 'Alaska', 'Arizona', 'Arkansas', 'California', 'Colorado', 'Connecticut',
    'Delaware', 'Florida', 'Hawaii', 'Idaho', 'Illinois', 'Indiana', 'Iowa', 'Kansas',
    'Kentucky', 'Louisiana', 'Maine', 'Maryland', 'Massachusetts', 'Michigan',
    'Minnesota', 'Mississippi', 'Missouri', 'Montana', 'Nebraska', 'Nevada',
    'New Hampshire', 'New Jersey', 'New Mexico', 'New York', 'North Carolina',
    'North Dakota', 'Ohio', 'Oklahoma', 'Oregon', 'Pennsylvania', 'Rhode Island',
    'South Carolina', 'South Dakota', 'Tennessee', 'Texas', 'Utah', 'Vermont',
    'Virginia', 'Washington', 'West Virginia', 'Wisconsin', 'Wyoming',
))

_STREET_WORDS = (
    'St', 'Street', 'Dr', 'Drive', 'Ave', 'Avenue', 'Rd', 'Road', 'Blvd', 'Boulevard',
    'Ln', 'Lane', 'Hwy', 'Highway', 'Pkwy', 'Parkway', 'Ct', 'Court', 'Pl', 'Place',
    'Cir', 'Circle', 'Ter', 'Terrace', 'Way', 'Sq', 'Square', 'Suite', 'Ste',
)
_STREET_ALT = '|'.join(sorted({w for s in _STREET_WORDS for w in (s, s.upper())},
                              key=len, reverse=True))


def _caption_regexes():
    import re
    return {
        # "123 Main St", "4500 W Sunset Blvd", "77 MASSACHUSETTS AVE"
        'address': re.compile(
            r'\b\d{1,6}[A-Za-z]?\s+(?:[A-Z0-9][\w.\'-]*\s+){0,4}(?:' + _STREET_ALT + r')\b'
        ),
        'tag_link': re.compile(
            r'https?://(?:[\w-]+\.)*(?:facebook|instagram|tiktok)\.com/'
            r'(?:hashtag|explore/tags|tag)/([^/?#\s)\]]+)\S*',
            re.I,
        ),
        'md_link': re.compile(r'\[([^\]]*)\]\([^)]*\)'),
        'tag_tail': re.compile(r'(#\w+)[?&/][^\s#]*'),
        'url': re.compile(r'(?:https?://|www\.)\S+', re.I),
        'hashtag': re.compile(r'#\w+'),
        'trailing_tags': re.compile(r'(?:\s*#\w+)+\s*$'),
    }


def _strip_caption_links(text: str) -> str:
    """Turn linked hashtags into plain '#tag' text and drop any other links."""
    from urllib.parse import unquote
    rx = _caption_regexes()
    text = rx['md_link'].sub(lambda m: m.group(1), text)
    text = rx['tag_link'].sub(lambda m: '#' + unquote(m.group(1)), text)
    text = rx['tag_tail'].sub(lambda m: m.group(1), text)
    return rx['url'].sub('', text)


def _is_place_label(text: str) -> bool:
    import re
    words = re.sub(r'[^\w\s,]', ' ', text).replace('_', ' ')
    parts = [re.sub(r'\s+', ' ', p).strip().lower() for p in words.split(',')]
    parts = [p for p in parts if p]
    if not parts or len(' '.join(parts).split()) > 5:
        return False
    # "France", "USA", "Austin, Texas", "Paris, France"
    return parts[-1] in _PLACE_NAMES


def _is_skipped_caption_line(line: str) -> bool:
    import re
    text = line.strip()
    if not text:
        return True
    # Emoji, bullet, dash or number-only lines carry no letters.
    if not any(ch.isalpha() for ch in text):
        return True
    if re.sub(r'^[^\w#\uff03]+', '', text).startswith(('#', '\uff03')):
        return True
    if '\U0001F4CD' in text or text.startswith(('\U0001F4CC', '\U0001F5FA')):
        return True
    if _caption_regexes()['address'].search(text):
        return True
    if text.endswith((':', '\uff1a')) and len(text.split()) <= 4:
        return True
    return _is_place_label(text)


def build_caption_title(caption: str, limit: Optional[int] = None,
                        remove_mentions: Optional[bool] = None,
                        hashtag_limit: Optional[int] = None) -> str:
    """Pick a meaningful title line from *caption* and add hashtags that fit.

    Lines are checked top to bottom. Empty, emoji-only, hashtag, address,
    location-pin, bullet/dash-only and short label lines (country names,
    "Something:") are skipped; the first other line is the title. Hashtags
    from the whole caption are added whole while the result stays within
    *limit* characters. [CAPTION FIT 2026-11-29] *limit* defaults to the user's Caption
    Length; a title longer than it is cut at a word boundary (was: used in full).
    Without a title line only the hashtags are used. Returns '' when the
    caption has neither, so callers keep the video ID.
    """
    import re
    if not caption:
        return ''
    if limit is None:
        limit = get_caption_length()
    if remove_mentions is None:
        remove_mentions = is_remove_mention_enabled()
    if hashtag_limit is None:
        hashtag_limit = get_hashtag_limit()

    rx = _caption_regexes()
    text = _strip_caption_links(str(caption).replace('\r\n', '\n').replace('\r', '\n'))
    if remove_mentions:
        text = re.sub(r'@[\w.]+', '', text)

    tags: list[str] = []
    seen: set[str] = set()
    for tag in rx['hashtag'].findall(text):
        if tag.lower() not in seen:
            seen.add(tag.lower())
            tags.append(tag)

    title = ''
    for line in text.split('\n'):
        if _is_skipped_caption_line(line):
            continue
        candidate = rx['trailing_tags'].sub('', line)
        candidate = re.sub(r'\s+', ' ', candidate).strip(' \t-\u2013\u2014|\u00b7\u2022')
        if candidate and any(ch.isalpha() for ch in candidate):
            title = candidate
            break

    in_title = {t.lower() for t in rx['hashtag'].findall(title)}
    tags = [t for t in tags if t.lower() not in in_title]
    if hashtag_limit and hashtag_limit > 0:
        tags = tags[:hashtag_limit]

    if title:
        while tags and len(f"{title} {' '.join(tags)}") > limit:
            tags.pop()
        return fit_caption_length(f"{title} {' '.join(tags)}" if tags else title, limit)

    while len(tags) > 1 and len(' '.join(tags)) > limit:
        tags.pop()
    return fit_caption_length(' '.join(tags), limit)


def caption_filename_stem(text: str, max_len: int = 200) -> str:
    """Make *text* safe as a Windows filename without cutting a word.

    Only names beyond what the filesystem accepts are shortened, and then
    at the last space before *max_len*.
    """
    import re
    stem = re.sub(r'[<>:"/\\|?*\x00-\x1f]', '', text or '')
    stem = re.sub(r'\s+', ' ', stem).strip(' .')
    if len(stem) > max_len:
        cut = stem.rfind(' ', 0, max_len + 1)
        stem = stem[:cut if cut > 0 else max_len].rstrip(' .')
    return stem


def rename_to_caption_title(filepath: str, title: str) -> Optional[str]:
    """Rename *filepath* to the caption title; '2.Title.ext' on duplicates."""
    stem = caption_filename_stem(title)
    if not stem or not filepath or not os.path.exists(filepath):
        return None
    ext = os.path.splitext(filepath)[1]
    directory = os.path.dirname(filepath)
    new_path = os.path.join(directory, stem + ext)
    counter = 2
    while os.path.exists(new_path) and os.path.normcase(new_path) != os.path.normcase(filepath):
        new_path = os.path.join(directory, f'{counter}.{stem}{ext}')
        counter += 1
    if os.path.normcase(new_path) == os.path.normcase(filepath):
        return filepath
    os.rename(filepath, new_path)
    return new_path
