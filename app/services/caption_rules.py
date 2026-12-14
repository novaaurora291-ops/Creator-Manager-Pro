# ported from clipro ec6107c modules/caption_layers.py (Layer 1 rule-based caption + Layer 2 prompt / answer parsing)
"""Caption rules (v1.44.0), ported Qt-free from Clipro's 3-layer caption pipeline.

Only the parts that need no network, no browser and no Clipro config were taken:
  * Layer 1 (rule-based): ``layer1_rule_based(raw, limit)`` turns an original caption into
    ``Title emoji | #tag1 #tag2 #tag3`` when it is clean enough;
  * the Layer 2 prompt (``DEEPSEEK_SYSTEM`` / ``DEEPSEEK_PROMPT``) and the answer parser
    (``parse_model_line`` / ``fit_model_answer``) used by ``app.services.captions`` for any
    OpenAI-compatible or Gemini API.
Layer 3 (Gemini web + Playwright) and Clipro's licence / telemetry hooks are NOT ported.
Comments in Roman Urdu are Clipro's originals.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field

FORCE_LANG = ""      # "" = same language as the caption (tested default)
EXTRA_PROMPT = ""    # set per call by app.services.captions (Settings > AI & Captions > Prompt)

# =====================================================================
#  Common helpers
# =====================================================================
# Hashtag body: har script ke letters + combining marks (Hindi matra, Arabic harakat, Persian ZWNJ)
_TAG_CH = r"[^\W]|[\u0300-\u036f\u0483-\u0489\u0591-\u05c7\u0610-\u061a\u064b-\u065f\u0670" \
          r"\u06d6-\u06ed\u0900-\u0dff\u0e00-\u0e7f\u1ab0-\u1aff\u200c\u200d\u3099\u309a\u30fc]"
HASHTAG_RE = re.compile(r"#(?:%s)+" % _TAG_CH, re.UNICODE)
HASHTAG_ANY_RE = re.compile(r"#[^\s#]+", re.UNICODE)          # hashtag + chipka hua emoji/punct
MENTION_RE = re.compile(r"@[\w.]+", re.UNICODE)
URL_RE = re.compile(r"https?://\S+|www\.\S+|\b[\w-]+\.(?:com|net|org|co|io|shop|store|pk|in|uk)(?:/\S*)?\b", re.I)
EMAIL_RE = re.compile(r"\b[\w.+-]+@[\w-]+\.[\w.]+\b")

# Emoji: flag pair | emoji + skin tone / variation / ZWJ sequence
_EMO = r"[\U0001F000-\U0001FAFF\u2600-\u27BF\u2B00-\u2BFF\u2300-\u23FF\u2190-\u21FF\u3297\u3299\u00A9\u00AE\u203C\u2049\u2122\u2139]"
EMOJI_RE = re.compile(r"[\U0001F1E6-\U0001F1FF]{2}|%s(?:[\uFE0F\U0001F3FB-\U0001F3FF]|\u200D%s)*\uFE0F?" % (_EMO, _EMO))
# Yeh emojis title ke liye nahi (CTA / pointer / location / shipping)
BAD_EMOJI = set("👇👆👉👈⬆⬇➡⬅🔗📲📞☎📍📌📅📆🛍🚚📦💲💰✔☑🗣‼⁉©®™ℹ")

# Generic hashtags: rakhte hain lekin aakhir mein (pehle topic wale)
GENERIC_TAGS = {"fyp", "fy", "foryou", "foryoupage", "fypage", "fypシ", "viral", "viralvideo", "trending", "trend",
                "explore", "explorepage", "explorepage✨", "reels", "reel", "reelsinstagram", "instagood",
                "instagram", "tiktok", "xyzbca", "capcut", "foryourpage", "viralreels", "trendingreels", "shorts"}

# ---- Promotional / CTA lines ----
JUNK_PATTERNS = [
    r"\blink (is )?in (my |the )?(bio|description|profile|comments?)\b", r"\b(link|links) (below|above)\b",
    r"\bfollow (me|us|for|my|our|@|along|the page|this page|page)\b", r"\bfollow\s*👉", r"\bdon'?t forget to follow\b",
    r"\bsubscribe\b", r"\bdm (me|us|for|to)\b", r"\b(dm|inbox) (me|us)\b", r"\bdm\b\s*$",
    r"\bcomment (below|down|your|if|and|for|\"|“|')", r"\bdrop a\b", r"\bleave a\b", r"\btag (a|your|someone)\b",
    r"\bturn on (post )?notifications?\b", r"\blike,? (and|&|\+)? ?(share|subscribe|comment|follow)\b",
    r"\bsave (this|for later)\b", r"\bshare (this|with)\b", r"\bbooks? (are |is )?(now )?open\b",
    r"\b(use|with|apply) (my |the )?code\b", r"\bpromo ?code\b", r"\bdiscount\b", r"\b\d+\s?% ?off\b",
    r"\bsale\b", r"\b(shop|order|buy|book|grab|get) (now|yours|it now|here|today)\b", r"\bshop (at|on|our|my)\b",
    r"\bcheck out (my|our|the link)\b", r"\b(click|tap) (the )?(link|here)\b", r"\bavailable (now|on|at)\b",
    r"\bfree shipping\b", r"\bships? (from|worldwide)\b", r"\bdelivered in\b", r"\bdownload (the|our|my)\b",
    r"\bvisit (us|our|my)\b", r"\bin stock\b", r"\blimited (time|offer|stock|slots?)\b", r"\boffer\b",
    r"\bno copyright\b", r"\bcopyright\b", r"\ball rights reserved\b", r"\bnot (sponsored|endorsed|affiliated)\b",
    r"\b(ai-generated|al-generated) suggestions\b", r"\bpaid partnership\b", r"^\W*#?ad\W*$", r"\bsponsored\b",
    r"\bcredits?\s*[:\-]|\bcredit to\b|\bdc\s*:|\bcc\s*:", r"\bjoin (my|our)\b", r"\bsubscription\b",
    r"\bfor more (content|videos|tips)\b", r"\bmore on (my|our)\b", r"\bwatch (full|the full|till|until)\b",
    r"^\W*(following|follow|message|more|original audio|see translation|translate)\W*$", r"\boriginal audio\b",
    r"\bsign up\b", r"\bregister (now|here|today)\b", r"^\W*(see|show|read) (more|less)\W*$", r"^\W*\.{2,}\s*more\W*$",
    # Urdu / Persian / Arabic CTA
    r"(فالو|سبسکرائب|سبسکرایب|لنک|لینک|رابطہ|آرڈر|سفارش|کامنت|دایرکت|پیج|قسط|واتساپ|واٹس ?ایپ|تماس|"
    r"تابعونا|تابعني|اشترك|رابط|للطلب|للحجز|واتساب|السعر|قیمت|ارسال رایگان|تخفیف|اپلیکیشن|تهیه کنید|خرید)",
    r"\b(follow karo|like karo|share karo|subscribe karo|link bio mein)\b",
]
JUNK_RE = re.compile("|".join(JUNK_PATTERNS), re.I)

# CTA hashtags: final caption mein nahi
CTA_TAGS = {"linkinbio", "followme", "follow", "followforfollow", "follow4follow", "like4like", "likeforlike",
            "l4l", "f4f", "comment", "subscribe", "dm", "dmme", "bookingnow", "booknow", "linkinprofile", "shopnow"}
# Line ke andar chhupe CTA / credit hisse (poori line nahi, sirf yeh hissa hatao)
INLINE_CTA_RE = re.compile(
    r"\b(?:link|links|booking|bookings|book|shop|order|info|details|tickets?|menu)\s+(?:is\s+|are\s+)?in\s+"
    r"(?:my\s+|the\s+|our\s+)?(?:bio|profile|description|comments?)\b"
    r"|\b(?:ig|insta|instagram|tiktok|tt|yt|youtube|fb)\s*[:\-]?\s*@?(?=[a-z0-9._]*[a-z])[a-z0-9._]{5,}\b(?!\s*&)",
    re.I)

# ---- Conversational / booking / contact lines ----
CONVO_PATTERNS = [
    r"[?？؟]\s*[!\W]*$", r"[?？؟]!", r"^\W*¿", r"\bwhich (one|look|style|color|colour|is|do|would)\b",
    r"\bwhat do you (think|guys|prefer)\b", r"\b(let me know|tell me|vote|thoughts)\b", r"\bwould you\b",
    r"\bshould i\b", r"\bdo you (like|want|prefer|love)\b", r"\bwho'?s next\b", r"\bwho wants\b",
    r"\b(kaun ?sa|kaunsi|batao|bataen|bataiye|pasand aya|comment karo)\b",
    r"\b(now booking|book (now|today|your|an?|with|online|via|through|appointment)|booking (link|now|open|available)|"
    r"bookings? (are |is )?open|appointments? (available|open|only)|(dm|call|text) (for|to book)|"
    r"slots? (available|left|open)|reserve (now|your)|reservations? (open|available)|availability|booked solid)\b",
    r"\bfor (appointments?|bookings?|orders?|inquiries)\b", r"\bopen (and available )?for booking\b",
    r"\bnow accepting\b", r"\b(new|accepting) clients\b", r"\bwalk-?ins?\b",
    r"\b(contact|call|text|whatsapp|wa\.me|inquir(y|ies)|enquir(y|ies)|hotline|email us|e-mail)\b",
    r"\b(price|prices|pricing|rate|rates|pkr|rs\.?|usd|starting at|only)\s*[:$\d]",
    r"\b(only|starting|starts|from|just|for|at|price)\s*:?\s*[$€£₹]\s?\d", r"[$€£₹]\s?\d+(\.\d\d)?\s*(only|each|per|/|off)\b",
    r"\b(only|for|at|price|rate)\s*:?\s*\d+\s?(rs|pkr|usd|dollars)\b", r"\b(price|pricing)\b",
    r"\b(now open|open now|order now|visit us|opening hours|mon-?fri|open daily)\b",
    r"\+?\d[\d\s\-().]{8,}\d",
]
CONVO_RE = re.compile("|".join(CONVO_PATTERNS), re.I)

# ---- Address / standalone location ----
ADDRESS_RE = re.compile(
    r"\b\d{1,6}\s+(?:[\w.'-]+\s+){0,5}?(?:dr|drive|st|street|ave|avenue|rd|road|blvd|boulevard|ln|lane|way|ct|court|"
    r"pl|place|pkwy|parkway|hwy|highway|sq|square|suite|ste|plaza|cir|circle|ter|terrace)\b\.?"
    r"|\b(?:suite|ste|unit|apt|floor)\s*#?\s*\d+|\bp\.?\s?o\.?\s?box\b|\b[A-Z]{2}\s+\d{5}(?:-\d{4})?\b"
    r"|\b(?:block|sector|phase|plot|shop)\s*#?\s*[\w-]*\d|\bzip\s*:?\s*\d", re.I)
COUNTRIES = {
    "usa", "us", "u.s.", "u.s.a.", "united states", "united states of america", "america", "uk", "u.k.",
    "united kingdom", "england", "scotland", "wales", "ireland", "canada", "mexico", "brazil", "argentina",
    "colombia", "peru", "chile", "spain", "france", "germany", "italy", "portugal", "netherlands", "belgium",
    "switzerland", "austria", "sweden", "norway", "denmark", "finland", "poland", "greece", "turkey", "türkiye",
    "russia", "ukraine", "egypt", "morocco", "nigeria", "ghana", "kenya", "south africa", "ethiopia",
    "saudi arabia", "uae", "dubai", "qatar", "kuwait", "oman", "bahrain", "iran", "iraq", "jordan", "lebanon",
    "israel", "pakistan", "india", "bangladesh", "sri lanka", "nepal", "afghanistan", "china", "japan",
    "korea", "south korea", "vietnam", "thailand", "malaysia", "indonesia", "philippines", "singapore",
    "australia", "new zealand", "jamaica", "trinidad", "puerto rico", "dominican republic", "haiti", "cuba",
    "پاکستان", "ایران", "مصر", "السعودية", "भारत",
}
US_STATES = set("al ak az ar ca co ct de fl ga hi id il in ia ks ky la me md ma mi mn ms mo mt ne nv nh nj nm ny "
                "nc nd oh ok or pa ri sc sd tn tx ut vt va wa wv wi wy dc".split())
LOCATION_WORDS = re.compile(r"\b(based|located|location|serving|area|county|city|downtown|uptown|near me)\b", re.I)

# Label lines ("Keywords:", "Hashtags:", "Ingredients:" ...) - label skip, neeche wali list
TAG_LABEL_RE = re.compile(r"^\W*(keywords?|hashtags?|tags?|seo tags?|search terms?)\s*[:：\-]\s*(.*)$", re.I)
LABEL_RE = re.compile(r"^\W*[\w][\w '&/()-]{0,30}[:：]\s*$")   # koi bhi chhoti line jo ':' par khatam ho
CREDIT_WORDS = re.compile(r"\b(products? used|glam by|makeup by|mua|hair by|wearing|outfit|dress|shot by|filmed by|"
                          r"edit(ed)? by|music|song|audio|sound|model|photographer|stylist|nails by|lashes by|"
                          r"brows by|using|detangler|shampoo|conditioner|tools?)\b", re.I)


def normalize(text: str) -> str:
    """𝗕𝗼𝗹𝗱 / 𝘪𝘵𝘢𝘭𝘪𝘤 unicode letters ko normal karo, smart quotes theek karo."""
    # CJK punctuation (、。；，！？) jaisi hai waisi rakho, baqi NFKC (bold/italic letters normal)
    parts = re.split(r"([\u3000-\u303f\uff01-\uff0f\uff1a-\uff20\uff3b-\uff40\uff5b-\uff65]+)", text or "")
    t = "".join(x if i % 2 else unicodedata.normalize("NFKC", x) for i, x in enumerate(parts))
    if not _is_cjk(t):  # CJK nahi -> fullwidth punctuation bhi normal
        t = unicodedata.normalize("NFKC", t)
    t = re.sub("[\u200b\u200e\u200f\u202a-\u202e\u2066-\u2069\ufeff\u00ad]", "", t)
    t = t.replace("\u2019", "'").replace("\u2018", "'").replace("\u201c", '"').replace("\u201d", '"')
    return t.replace("\r\n", "\n").replace("\r", "\n")


def clean_tag(raw: str) -> str:
    m = HASHTAG_RE.match(raw.strip().replace("シ", "").replace("ツ", ""))
    return m.group(0) if m and len(m.group(0)) > 1 else ""


def extract_hashtags(text: str) -> list[str]:
    seen, out = set(), []
    for h in HASHTAG_ANY_RE.findall(normalize(text)):
        h = clean_tag(h)
        if h and h.lower() not in seen and not h[1:].isdigit():
            seen.add(h.lower())
            out.append(h)
    return out


_GENERIC_RE = re.compile(r"^(fyp|fy|foryou|viral|trend|explore|reels?|growmy|tiktok|insta|xyz|capcut|shorts)|"
                         r"(viral|fyp|foryou|foryoupage|trending)$|viral", re.I)


def is_generic(tag: str) -> bool:
    k = tag.lower().lstrip("#")
    return k in GENERIC_TAGS or bool(_GENERIC_RE.search(k))


def order_tags(tags: list[str]) -> list[str]:
    """Topic hashtags pehle, #fyp #viral jaise generic aakhir mein. Duplicate hatao."""
    seen, good, generic = set(), [], []
    for t in tags:
        k = t.lower()
        if k in seen or k.lstrip("#") in CTA_TAGS:
            continue
        seen.add(k)
        (generic if is_generic(k) else good).append(t)
    return good + generic


def keyword_to_tag(kw: str) -> str:
    kw = re.sub(r"[\"'.!]", "", kw.strip())
    if not kw or len(kw) > 30 or len(kw.split()) > 3:
        return ""
    return clean_tag("#" + re.sub(r"[\s\-/&]+", "", kw))


def find_emojis(text: str) -> list[str]:
    return [e for e in EMOJI_RE.findall(text or "") if e.rstrip("\uFE0F") not in BAD_EMOJI]


def strip_emojis(text: str) -> str:
    return EMOJI_RE.sub(" ", text or "")


def strip_tags(text: str) -> str:
    t = HASHTAG_ANY_RE.sub(" ", text or "")
    t = EMAIL_RE.sub(" ", t)
    t = MENTION_RE.sub(" ", t)
    t = URL_RE.sub(" ", t)
    return re.sub(r"\s+", " ", t).strip(" -|•·.,_~*")


def has_letters(text: str) -> bool:
    return bool(re.search(r"[^\W\d_]", strip_emojis(strip_tags(text))))


def _is_cjk(text: str) -> bool:  # noqa: E302
    return bool(re.search(r"[\u3040-\u30ff\u4e00-\u9fff\uac00-\ud7af\u0e00-\u0e7f]", text))


def word_count(text: str) -> int:
    t = strip_emojis(text)
    if _is_cjk(t):  # Japanese/Chinese/Thai mein spaces nahi -> 3 chars = ~1 word
        return max(1, len(re.findall(r"[^\W\d_]", t)) // 3)
    return len([w for w in re.split(r"\s+", t) if re.search(r"[^\W\d_]", w)])


_DANGLING = {"and", "with", "the", "of", "for", "to", "a", "an", "in", "on", "at", "by", "from", "or", "&",
             "my", "your", "our", "is", "are", "so", "very", "this", "that", "but", "plus", "just", "aur", "ke", "ki", "ka", "ko", "se", "y", "de", "la", "el", "con",
             "into", "onto", "over", "under", "about", "as", "than", "like", "every", "each", "after", "before",
             "during", "while", "when", "who", "which", "where", "because", "if", "without", "through", "between",
             "its", "their", "his", "her", "was", "were", "be", "been", "will", "can", "has", "have", "had",
             "turns", "turn", "becomes", "makes", "gets", "goes", "vs", "versus", "not", "no", "more", "most",
             "en", "del", "los", "las", "un", "una", "para", "por", "que", "e", "o", "et", "le", "les", "des", "du",
             "da", "do", "em", "com", "mein", "par", "aur", "ya", "jo", "ne"}


def _cut_words(text: str, max_len: int) -> str:
    """Word boundary par kaato (adhura word nahi), aakhir ke 'and/with/the' hatao."""
    text = text.strip()
    if len(text) <= max_len:
        return text
    if " " not in text:  # CJK - character par kaato, punctuation par ho sake to
        cut = text[:max_len]
        m = re.search(r"^(.*[、。，,!！？?\s])", cut)
        return (m.group(1) if m and len(m.group(1)) > max_len // 2 else cut).strip(" 、，,")
    out = ""
    for w in text.split(" "):
        nxt = (out + " " + w).strip()
        if len(nxt) > max_len:
            break
        out = nxt
    words = out.split(" ")
    while len(words) > 2 and words[-1].lower().strip(",;:-") in _DANGLING:
        words.pop()
    return " ".join(words).rstrip(",;:-–—&")


def clean_title(text: str) -> str:
    t = strip_emojis(strip_tags(normalize(text)))
    t = re.sub(r"\s+", " ", t).strip(" -|•·,_~*:;")
    t = re.sub(r"^\(?\d{1,2}(?:[:dhm.]\d{1,2})+s?\)?\s+", "", t)   # "0d14s to ..." / "0:14 ..." timestamp
    t = re.sub(r"\s+([!?.,])", r"\1", t)
    t = re.sub(r"(?:\s*\.){4,}", " ", t)           # ". . . . ." spacer dots
    t = re.sub(r"(^|\s)#(?=\s|$)", " ", t)         # akela "#"
    t = re.sub(r"\.{3,}", "…", t)                 # NFKC ne … ko ... banaya tha, wapas
    t = re.sub(r"([!?])[!?]+", r"\1", t)          # "!!!" / "?!" -> "!"
    t = re.sub(r"\s*…\s*$", "", t)
    t = re.sub(r"\s*[|/\\]+\s*$", "", t)
    t = re.sub(r"\s*\|\s*", " - ", t)               # title ke andar "|" nahi (separator sirf ek)
    t = re.sub(r"(^|\s)['\"](?=\s|$)", " ", t).strip()  # akela ' ya " (adhura quote)
    if t.count('"') == 1:
        t = t.replace('"', "")
    return t.strip()


def build_caption(title: str, emojis: list[str], tags: list[str], limit: int, keep_title: bool = False) -> str:
    """[Title] [emoji emoji] | #tag #tag #tag  - limit ke andar, kuch adhura nahi."""
    title = clean_title(title)
    emo, seen = [], set()
    for e in emojis or []:
        if e not in seen:
            seen.add(e)
            emo.append(e)
        if len(emo) == 2:
            break
    emo_s = "".join(emo)
    tags = order_tags([t for t in (clean_tag(x) for x in tags or []) if t])

    if not title:  # sirf hashtags
        out = ""
        for t in tags:
            nxt = (out + " " + t).strip()
            if len(nxt) <= limit:
                out = nxt
        return out

    room = limit - (len(emo_s) + 1 if emo_s else 0)
    if tags and not keep_title:  # title itna lamba na ho ke ek bhi hashtag na aaye: 2 tags ki jagah rakho (title min 30)
        reserve = 3 + len(" ".join(tags[:2]))
        room = max(min(room, 30), room - reserve)
    title = _cut_words(title, max(10, room))
    base = f"{title} {emo_s}".strip()
    if len(base) > limit:
        base = title
    out, first = base, True
    for t in tags:
        nxt = out + (" | " if first else " ") + t
        if len(nxt) <= limit:
            out, first = nxt, False
    return out


# ---- STRICT FINAL FORMAT (2026-11-04): har SUCCESS caption mein yeh sab lazmi ----
N_TAGS = 3          # exactly N hashtags; [CAPTION FIT 2026-11-29] set from Limit Hashtags (1-3) by gemini_queue.build_pipeline_cfg
EMO_MIN, EMO_MAX = 1, 2


def _tag_format(n: int) -> str:
    """'#hashtag1 #hashtag2 #hashtag3' for n hashtags (prompt format line)."""
    return " ".join(f"#hashtag{i}" for i in range(1, max(1, n) + 1))
_FILLER = {"very", "really", "so", "just", "actually", "literally", "super", "totally", "honestly", "basically",
           "truly", "simply", "absolutely", "completely"}


_LEAD_BAD = {"to", "and", "with", "of", "or", "but", "for", "by", "from", "at"}


_PARTICLES = {"on", "in", "over", "up", "off", "out", "down", "away", "back", "through", "about"}
_PHRASAL_VERBS = {"move", "moving", "moved", "carry", "carrying", "hold", "turn", "turned", "log", "sign", "come",
                  "comes", "go", "goes", "keep", "keeps", "check", "try", "tried", "put", "switch", "show", "shows",
                  "give", "take", "takes", "get", "gets", "let", "lets", "take", "pass", "glow", "level", "grow",
                  "grows", "glam", "slay", "chill", "work", "warm", "cool", "dress", "freshen", "spice", "touch"}


def is_meaningful_title(title: str) -> bool:
    """Title mein asli baat ho: kam se kam 2 asli words (CJK: 4 letters), sirf number/naam-code nahi."""
    t = strip_emojis(title or "").strip()
    if not t or t.startswith("#"):
        return False
    letters = re.findall(r"[^\W\d_]", t)
    if _is_cjk(t):
        return len(letters) >= 4
    words = [w for w in t.split() if re.search(r"[^\W\d_]{2,}", w)]
    if len(words) < 2 or len(letters) < 6:
        return False
    raw_words = [w.lower().strip(",.!:;-") for w in t.split()]
    phrasal = len(raw_words) >= 2 and raw_words[-1] in _PARTICLES and raw_words[-2] in _PHRASAL_VERBS
    if raw_words and (raw_words[0] in _LEAD_BAD or (raw_words[-1] in _DANGLING and not phrasal)):
        return False   # "to Benito Juárez" / "A little dance with" = adhura ("move on" theek)
    non_space = len(re.sub(r"\s", "", t))
    return len(letters) / max(1, non_space) >= 0.5


TECH_RE = re.compile(r"CAPTION_(?:START|END)|\bV[0-9A-F]{8}\b|```|[{}<>]|\\n|\bnull\b|\bundefined\b|"
                     r"\b(?:title|caption|hashtags?)\s*[:=]", re.I)
SERVICE_ERR_RE = re.compile(
    r"encounter(?:ed|ing)? an error|something went wrong|try again|having a hard time|can i help you with "
    r"something else|i can'?t help|i cannot help|i'?m (?:not able|unable)|i am (?:not able|unable)|"
    r"(?:couldn'?t|could not|unable to|can'?t) (?:process|access|watch|view|open|analy[sz]e)|upload failed|"
    r"not supported|isn'?t supported|as an ai|i'?m just a language model|i don'?t have the ability", re.I)


def is_service_error(text: str) -> bool:
    """Gemini/DeepSeek ka 'I encountered an error...' jaisa jawab (caption nahi, service error)."""
    return bool(SERVICE_ERR_RE.search(text or ""))


def strip_markers(text: str) -> str:
    t = re.sub(r"CAPTION_(?:START|END)(?:_V[0-9A-F]{8})?\s*[:\-]?", " ", text or "")
    return re.sub(r"[ \t]{2,}", " ", t).strip()


def split_caption(cap: str) -> tuple[str, str]:
    if " | " in cap:
        a, _, b = cap.partition(" | ")
        return a, b
    if cap.startswith("#"):
        return "", cap
    return cap, ""


def check_format(cap: str, limit: int) -> list[str]:
    """STRICT final check (khaali list = valid). Har SUCCESS isi se guzarta hai."""
    issues = []
    if not cap:
        return ["empty"]
    if len(cap) > limit:
        issues.append(f"{len(cap)}>{limit} chars")
    if "\n" in cap:
        issues.append("multi-line")
    if cap.count(" | ") > 1 or (("|" in cap) and " | " not in cap):
        issues.append("wrong separator")
    title, tagpart = split_caption(cap)
    if not title:
        issues.append("no title (hashtags only)")
    elif not is_meaningful_title(title):
        issues.append("title is not meaningful")
    if title and HASHTAG_ANY_RE.search(title):
        issues.append("hashtag in the title")
    if title and (MENTION_RE.search(title) or URL_RE.search(title)):
        issues.append("@mention or link in the title")
    n_emo = len(EMOJI_RE.findall(title)) if title else 0
    if title and n_emo < EMO_MIN:
        issues.append("no emoji")
    if n_emo > EMO_MAX:
        issues.append(f"{n_emo} emoji (max {EMO_MAX})")
    if title and any(e.rstrip("\uFE0F") in BAD_EMOJI for e in EMOJI_RE.findall(title)):
        issues.append("CTA emoji (👇📍🔗...)")
    toks = tagpart.split()
    bad_tok = [t for t in toks if not clean_tag(t) or clean_tag(t) != t]
    if bad_tok:
        issues.append(f"invalid tag: {bad_tok[0]}")
    if len(toks) != N_TAGS:
        issues.append(f"{len(toks)} hashtags (exactly {N_TAGS} required)")
    low = [t.lower().lstrip("#") for t in toks]
    if len(set(low)) != len(low):
        issues.append("duplicate hashtag")
    if any(t in CTA_TAGS for t in low):
        issues.append("CTA hashtag")
    gen = [t for t in toks if is_generic(t)]
    if gen:
        issues.append(f"generic hashtag ({' '.join(gen)})")
    if title and (JUNK_RE.search(title) or CONVO_RE.search(strip_emojis(title))):
        issues.append("call to action or question in the title")
    if TECH_RE.search(cap):
        issues.append("technical text (marker/code)")
    if title and is_service_error(title):
        issues.append("Gemini/AI error text")
    return issues


def _title_variants(title: str) -> list[str]:
    """Title chhota karne ke 'samajhdar' tareeqe (word kaatne se pehle)."""
    out = [title]
    t = re.sub(r"\s*[\(\[\{][^)\]\}]*[\)\]\}]\s*", " ", title).strip()       # (..) [..] hatao
    out.append(re.sub(r"\s{2,}", " ", t))
    for sep in (" - ", " – ", " — ", ": ", "; ", ", ", "! ", ". "):
        if sep in t:
            first = t.split(sep)[0].strip()
            out.append(first + ("!" if sep == "! " else ""))
    words = [w for w in t.split() if w.lower().strip(",.!") not in _FILLER]
    out.append(" ".join(words))
    seen, res = set(), []
    for v in out:
        v = v.strip(" ,;:-–—")
        if v and v not in seen and is_meaningful_title(v):
            seen.add(v)
            res.append(v)
    return res


def pick_tags(tags: list[str]) -> list[str]:
    """Saaf, unique, CTA-free, relevant hashtags. #fyp/#viral/#trending jaise generic bilkul nahi."""
    return [t for t in order_tags([t for t in (clean_tag(x) for x in tags or []) if t and not t[1:].isdigit()])
            if not is_generic(t)]


def fit_caption(title: str, emojis: list[str], tags: list[str], limit: int, allow_cut: bool = True) -> tuple[str, str]:
    """STRICT: 'Title emo(1-2) | #a #b #c' <= limit. Hashtags kabhi kam nahi hote: pehle title
    samajhdari se chhota (brackets, clause, filler, phir word boundary), phir chhote hashtags.
    Returns (caption, "") ya ("", wajah)."""
    title = clean_title(title)
    if not title:
        return "", "no title"
    if not is_meaningful_title(title):
        return "", f"title is not meaningful ({title[:40]})"
    emo, seen = [], set()
    for e in emojis or []:
        if e not in seen and e.rstrip("\uFE0F") not in BAD_EMOJI:
            seen.add(e)
            emo.append(e)
    if not emo:
        return "", "no emoji"
    tags = pick_tags(tags)
    if len(tags) < N_TAGS:
        return "", f"only {len(tags)} relevant hashtags (exactly {N_TAGS} required; #fyp/#viral do not count)"
    good = [t for t in tags if not is_generic(t)]
    sets = [tags[:N_TAGS]]
    pool = (good if len(good) >= N_TAGS else tags)[:8]
    short = sorted(pool, key=len)[:N_TAGS]
    short = [t for t in pool if t in short][:N_TAGS]      # asli order
    if short != sets[0]:
        sets.append(short)
    variants = _title_variants(title)
    for ts in sets:                            # pehle bina kaate: poora/samajhdar chhota title, phir chhote tags
        tail = " | " + " ".join(ts)
        for v in variants:
            for e in (emo[:2], emo[:1]):
                cap = f"{v} {''.join(e)}{tail}"
                if len(cap) <= limit:
                    return cap, ""
    if not allow_cut:
        return "", f"too long: shorten the title (max ~{limit - len(' | ' + ' '.join(sets[-1])) - 3} chars)"
    for ts in sets:
        tail = " | " + " ".join(ts)
        for v in variants:                     # aakhri raasta: word boundary par kaato (adhura nahi)
            room = limit - len(tail) - len(emo[0]) - 1
            if room < 8:
                break
            cut = _cut_words(v, room)
            if cut and is_meaningful_title(cut) and len(cut.split()) >= max(3, int(len(v.split()) * 0.6)):
                cap = f"{cut} {emo[0]}{tail}"
                if len(cap) <= limit:
                    return cap, ""
    return "", f"does not fit in {limit} characters (title + {N_TAGS} hashtags)"


# =====================================================================
#  Layer 1 - Rule-based
# =====================================================================
@dataclass
class Layer1Result:
    status: str                 # "title" (strict valid) | "next" (Layer 2) | "empty" (Layer 3)
    caption: str = ""
    reason: str = ""
    title: str = ""
    skipped: list = field(default_factory=list)   # (line, reason) - log/report ke liye

    @property
    def ok(self) -> bool:
        return self.status == "title"


def _is_location_line(line: str, clean: str) -> bool:
    """Standalone jagah wali line ("Knoxville TN 📍", "United States", "Peterborough, England based")."""
    c = re.sub(r"[^\w\s,.'-]", " ", strip_emojis(clean)).strip(" ,.-")
    c = re.sub(r"\s+", " ", c)
    low = c.lower()
    if not low:
        return False
    if low in COUNTRIES:
        return True
    parts = [p.strip() for p in re.split(r"[,]| - ", low) if p.strip()]
    words = low.replace(",", " ").split()
    if "📍" in line and len(words) <= 6:
        return True
    if len(words) <= 5 and LOCATION_WORDS.search(low) and not re.search(r"\b(is|are|was|my|i|we)\b", low):
        return True
    # "Knoxville TN", "Austin, TX", "Houston Texas USA", "Lahore, Pakistan"
    if len(words) <= 5 and (words[-1] in US_STATES or (parts and parts[-1] in COUNTRIES)) \
            and all(w[:1].isupper() or w.isupper() for w in c.replace(",", " ").split()):
        return True
    return False


def classify_line(line: str) -> str:
    """Line kyun skip hui; '' = candidate line (title ban sakti hai)."""
    raw = line.strip()
    if not raw:
        return "empty"
    clean = strip_tags(raw)
    if not clean and HASHTAG_ANY_RE.search(raw):
        return "hashtags only"
    if not has_letters(raw):
        return "emoji/symbol/bullet"
    if TAG_LABEL_RE.match(raw) or LABEL_RE.match(raw):
        return "label"
    if ADDRESS_RE.search(clean):
        return "address"
    if _is_location_line(raw, clean):
        return "location"
    n_ment = len(MENTION_RE.findall(raw))
    words_wo = word_count(strip_tags(raw))
    if n_ment and (raw.lstrip().startswith("@") and words_wo < 6 or n_ment >= 2 and words_wo < 8
                   or words_wo <= 3 or (CREDIT_WORDS.search(raw) and words_wo < 8)):
        return "@mentions/credits"
    if JUNK_RE.search(clean) or (URL_RE.search(raw) and word_count(clean) < 2):
        return "CTA/promo"
    if CONVO_RE.search(clean) or EMAIL_RE.search(raw):
        return "sawal/booking/contact"
    if word_count(clean) < 2 and not _is_cjk(clean):
        return "too short (1 word)"
    return ""


_Q_RE = re.compile(r"[?？؟]|^\W*¿")
GREETING_RE = re.compile(r"^\W*(dear|hi|hello|hey|hola|salam|assalam\w*|good (?:morning|evening|night)|"
                         r"hi guys|hey guys|hello everyone|namaste)\b", re.I)


def _is_question(s: str) -> bool:
    c = strip_tags(s)
    return bool(_Q_RE.search(c)) and not re.search(
        r"\b(book|booking|appointment|call|text|whatsapp|contact|price|dm|email)\b", c, re.I)


def layer1_rule_based(raw: str, limit: int) -> Layer1Result:
    text = normalize(raw).strip()
    tags = extract_hashtags(text)
    kw_tags: list[str] = []
    skipped = []
    title_line, messy = "", ""
    list_mode = ""          # "tags" (Keywords:/Hashtags: ke neeche) | "other" (Ingredients: ke neeche)
    content_seen = False    # koi asli content line (sawal / chhoti line) thi? warna sab junk -> Layer 3
    # Copy kiye gaye profile ke naam ("Cliff Vmir · Original audio") - wohi naam wali line skip
    names = {m.group(1).strip().lower() for m in re.finditer(r"^(.{2,40}?)\s*[·•]\s*original audio", text, re.I | re.M)}

    for line in text.split("\n"):
        s = line.strip()
        if not s:
            list_mode = ""
            continue
        if names and s.lower() in names:
            skipped.append((s, "profile naam"))
            continue
        if not title_line and not messy and GREETING_RE.match(strip_emojis(s)):
            content_seen = True
            messy = "greeting or address line (Dear/Hi...); the real text is on the next lines"
            skipped.append((s, "greeting"))
            continue
        s2 = re.sub(r"\s{2,}", " ", INLINE_CTA_RE.sub(" ", s)).strip()
        if s2 != s and not TAG_LABEL_RE.match(s):
            skipped.append((s, "call to action or credit part removed"))
            s = s2
            if not s:
                continue
        m = TAG_LABEL_RE.match(s)
        if m:
            list_mode = "tags"
            rest = m.group(2).strip()
            if rest and not HASHTAG_ANY_RE.search(rest):
                kw_tags += [keyword_to_tag(k) for k in re.split(r"[,;|•]", rest)]
            skipped.append((s, "label (" + m.group(1) + ")"))
            continue
        if LABEL_RE.match(s) and not HASHTAG_ANY_RE.search(s):
            list_mode = "other"
            skipped.append((s, "label"))
            continue
        if list_mode == "tags":
            if not HASHTAG_ANY_RE.search(s):
                kw_tags += [keyword_to_tag(k) for k in re.split(r"[,;|•]", s)]
            skipped.append((s, "keywords list"))
            continue
        if list_mode == "other":
            skipped.append((s, "label ke neeche list"))
            continue
        if title_line or messy:
            continue  # title mil gaya, baqi lines sirf hashtags ke liye (upar collect ho gaye)
        why = classify_line(s)
        if why in ("CTA/promo", "sawal/booking/contact"):
            # Line mein content sentence + sawal/CTA sentence ho -> sirf achhe sentences rakho
            parts = [p for p in re.split(r"(?<=[.!?。！？…])\s+", s) if p.strip()]
            good = [p for p in parts if not classify_line(p)]
            if good and len(good) < len(parts):
                skipped.append((s, why + " (only this part removed)"))
                s, why = " ".join(good), ""
        if why == "sawal/booking/contact" and _is_question(s) and not title_line and has_letters(s):
            # Sawal hi asli content hai (jaise "¿Hubo Conquista ...") -> DeepSeek isay statement banaye
            content_seen = True
            if not re.search(r"[?？؟]", s) or word_count(strip_tags(s)) >= 3:
                messy = "sawal wali line (DeepSeek statement banayega)"
                skipped.append((s, why))
                continue
        if why:
            if why == "too short (1 word)" or (why == "@mentions/credits" and not CREDIT_WORDS.search(s)
                                                 and word_count(strip_tags(s)) >= 3):
                content_seen = True
            skipped.append((s, why))
            continue
        content_seen = True
        # Candidate line: chhoti aur saaf -> title, warna messy (Layer 2)
        t = clean_title(s)
        sentences = len(re.findall(r"[.!?。！？](\s|$)", t))
        # @mention line ke aakhir mein (sirf tags/emoji baad mein) = strip ok; beech mein = messy
        mid_mention = any(has_letters(s[mm.end():]) for mm in MENTION_RE.finditer(s))
        # "text#tag text" - hashtags sentence ke beech chipke hon = messy
        glued = bool(re.search(r"\w#\w|#\S+\s+[^\W\d_]{3,}\b(?!\s*#)", s.split("#")[0] and s or ""))
        glued = glued and bool(re.search(r"#\S+\s+[^#\s]*[^\W\d_]{3,}", s))
        max_title = limit - 20
        if mid_mention:
            messy = f"line contains an @mention ({s[:40]}...)"
        elif len(t) > max_title:
            messy = f"first clean line is too long ({len(t)} characters)"
        elif sentences > 2:
            messy = "first line has several sentences"
        elif re.search(r"[,،、，]\s*$", t):
            messy = "line is incomplete (ends with a comma and continues on the next line)"
        elif re.search(r"(…|\.\.\.)\s*$", strip_emojis(HASHTAG_ANY_RE.sub(" ", s)).strip()):
            messy = "line ends with '…' (teaser; text continues on the next line)"
        elif re.search(r"[?？؟]", strip_tags(s)):
            messy = "line is a question (DeepSeek will rewrite it as a statement)"
        elif glued:
            messy = "hashtags are mixed into the sentence"
        else:
            title_line = s

    kw_tags = [k for k in kw_tags if k]
    all_tags = tags + [k for k in kw_tags if k.lower() not in {t.lower() for t in tags}]

    if title_line:
        rest = [l for l in text.split("\n") if l.strip() and l.strip() != title_line.strip()
                and has_letters(l) and word_count(strip_tags(l)) >= 4 and not classify_line(l.strip())]
        if word_count(clean_title(title_line)) < 3 and rest:
            return Layer1Result("next", reason="title is too short or generic; the caption has more text",
                                title=clean_title(title_line), skipped=skipped)
        emo = find_emojis(title_line) or find_emojis(text.split("\n")[0])
        cap, why = fit_caption(clean_title(title_line), emo, all_tags, limit)
        if cap and not check_format(cap, limit):
            return Layer1Result("title", cap, f"clean line + emoji + {N_TAGS} hashtags", clean_title(title_line), skipped)
        why = why or ", ".join(check_format(cap, limit))
        return Layer1Result("next", reason=f"title found but the format is incomplete ({why})",
                            title=clean_title(title_line), skipped=skipped)
    if messy:
        return Layer1Result("next", reason=messy, skipped=skipped)
    if all_tags:   # sirf hashtags kabhi SUCCESS nahi -> DeepSeek (UNCLEAR ho to Gemini)
        return Layer1Result("next", reason="hashtags only, no title", skipped=skipped)
    if has_letters(text) and (content_seen or not skipped):
        return Layer1Result("next", reason="no clean line or hashtag found (text only)", skipped=skipped)
    if has_letters(text):
        return Layer1Result("empty", reason="only call to action, address, location or credits; no real caption, so the video is used",
                            skipped=skipped)
    return Layer1Result("empty", reason="caption is empty or only emoji/symbols", skipped=skipped)


# =====================================================================
#  Language detect (script + common words, koi library nahi)
# =====================================================================
_URDU_ONLY = set("ٹڈڑںےۓھ")          # sirf Urdu mein (Persian/Arabic mein nahi)
_PERSIAN_HINT = set("پچژگ")           # Persian + Urdu, Arabic mein nahi
_PERSIAN_WORDS = {"است", "می", "را", "های", "برای", "شما", "این", "که", "میشم", "دارید", "کنید", "هم", "میتونید",
                  "بمونه", "نیست", "تورو", "مارو", "باشید"}
_WORDS = {
    "Roman Urdu/Hindi (Latin letters)": {"hai", "hain", "ka", "ki", "ke", "ko", "mein", "mai", "nahi", "nhi", "kya",
                                         "aur", "bhi", "tha", "thi", "humne", "hum", "apni", "apna", "wala", "wali",
                                         "sach", "bohat", "bahut", "yaar", "kar", "karo", "kiya", "ye", "yeh", "woh",
                                         "ho", "se", "jo", "ab", "aaj", "sab", "bilkul", "zaroor", "kaise", "ne",
                                         "itni", "itna", "kuch", "phir", "lekin", "agar", "tum", "mera", "meri"},
    "English": {"the", "and", "is", "my", "this", "with", "for", "you", "to", "of", "it", "in", "so", "was",
                "are", "your", "on", "that", "what", "how", "when", "we", "i", "me", "by", "at", "from",
                "new", "our", "just", "all", "look", "day", "time", "hair", "love", "her", "his", "she", "he"},
    "Spanish": {"el", "la", "los", "las", "que", "y", "en", "para", "con", "por", "muy", "es", "una", "del", "mi",
                "pero", "como", "más", "hoy", "esta", "este", "qué", "quién", "ustedes", "les", "lo", "al", "su", "se",
                "parte", "cómo", "está", "también", "siempre", "tiene", "razón", "hay", "ser", "todo", "todos",
                "nuevo", "nueva", "porque", "cuando", "ahora", "quien", "aguanta", "estas", "estos", "pelo"},
    "Portuguese": {"o", "os", "as", "que", "e", "em", "para", "com", "muito", "uma", "do", "da", "não", "meu",
                   "você", "isso", "mais", "hoje", "não", "são", "está", "também", "então", "vocês", "ela", "ele"},
    "French": {"le", "les", "des", "et", "est", "pour", "avec", "une", "du", "mon", "ma", "pas", "très", "c'est",
               "je", "nous", "dans", "sur", "votre", "vous", "avis", "quoi", "mais", "qui", "cette", "ce"},
    "German": {"der", "die", "das", "und", "ist", "mit", "für", "ich", "nicht", "ein", "eine", "auf", "auch"},
    "Italian": {"il", "che", "di", "per", "con", "una", "sono", "della", "questo", "molto", "anche", "è"},
    "Indonesian/Malay": {"yang", "dan", "ini", "itu", "dengan", "untuk", "aku", "kamu", "tidak", "sangat", "di"},
    "Turkish": {"ve", "bir", "bu", "çok", "için", "ile", "ama", "gibi", "ben", "sen", "kimin", "en", "mi", "ne",
                "nasıl", "neden", "şimdi", "bugün", "değil", "var", "yok"},
}
_SCRIPT_NAMES = {"devanagari": "Hindi (Devanagari script)", "bengali": "Bengali (Bengali script)",
                 "gurmukhi": "Punjabi (Gurmukhi script)", "cyrillic": "Russian/Cyrillic (Cyrillic script)",
                 "thai": "Thai (Thai script)", "hangul": "Korean (Hangul)", "kana": "Japanese",
                 "cjk": "Chinese (Chinese characters)", "hebrew": "Hebrew (Hebrew script)",
                 "greek": "Greek (Greek script)"}


def script_counts(t: str) -> dict:
    counts = {}
    for ch in t:
        o = ord(ch)
        k = ("arabic" if 0x0600 <= o <= 0x06FF or 0x0750 <= o <= 0x077F or 0xFB50 <= o <= 0xFEFF else
             "devanagari" if 0x0900 <= o <= 0x097F else
             "bengali" if 0x0980 <= o <= 0x09FF else
             "gurmukhi" if 0x0A00 <= o <= 0x0A7F else
             "cyrillic" if 0x0400 <= o <= 0x04FF else
             "greek" if 0x0370 <= o <= 0x03FF else
             "hebrew" if 0x0590 <= o <= 0x05FF else
             "thai" if 0x0E00 <= o <= 0x0E7F else
             "hangul" if 0xAC00 <= o <= 0xD7AF or 0x1100 <= o <= 0x11FF else
             "kana" if 0x3040 <= o <= 0x30FF else
             "cjk" if 0x4E00 <= o <= 0x9FFF else
             "latin" if ch.isalpha() and o < 0x0250 else None)
        if k:
            counts[k] = counts.get(k, 0) + 1
    return counts


def main_script(text: str) -> str:
    c = script_counts(strip_emojis(strip_tags(normalize(text))))
    if not c:
        return ""
    s = max(c, key=c.get)
    return "cjk" if s == "kana" else s


def detect_language(text: str) -> str:
    """Caption ki language/script ka andaza. Skip hone wali lines (CTA/address) ko kam wazan."""
    text = normalize(text)
    useful = [l for l in text.split("\n") if not classify_line(l)]
    t = strip_emojis(strip_tags(" ".join(useful) or text))
    if not has_letters(t):
        t = " ".join(h.lstrip("#") for h in extract_hashtags(text))
    if not t.strip():
        return "same as the caption"
    if script_counts(t).get("kana", 0) <= 3:   # "#viralreelsシ" - シ/ツ smiley hai, Japanese nahi
        t = re.sub("[シツｼﾂ]", "", t)
    counts = script_counts(t)
    if not counts:
        return "same as the caption"
    script = max(counts, key=counts.get)
    if script == "arabic":
        if any(c in _URDU_ONLY for c in t):
            return "Urdu (Urdu script)"
        if any(w in _PERSIAN_WORDS for w in re.findall(r"\w+", t)) or any(c in _PERSIAN_HINT for c in t):
            return "Persian/Farsi (Persian script)"
        return "Arabic (Arabic script)"
    if counts.get("kana"):   # Japanese mein kanji (CJK) bhi hote hain - kana ho to Japanese
        return "Japanese"
    if script in _SCRIPT_NAMES:
        return _SCRIPT_NAMES[script]
    if re.search("[ğışİĞŞ]", t):
        return "Turkish"
    words = re.findall(r"(?<![0-9])[a-zà-ÿçğışöüß']+", t.lower())   # "2da" -> 'da' nahi
    if not words:
        return "English"
    score = {lang: sum(1 for w in words if w in ws) for lang, ws in _WORDS.items()}
    if re.search("[¿¡ñÑ]", t):      # sirf Spanish mein
        score["Spanish"] += 3
    if re.search("[ãõÃÕ]|ção|ções", t):   # Portuguese
        score["Portuguese"] += 3
    best = max(score, key=score.get)
    if score[best] == 0:   # Latin, koi pehchan nahi: ASCII = English, accents = same as caption
        return "English" if re.fullmatch(r"[\x00-\x7f]*", t) else "same language as the caption (do not translate)"
    ru = score["Roman Urdu/Hindi (Latin letters)"]
    if ru >= 2 and ru >= score["English"] * 0.5:
        return "Roman Urdu/Hindi (Latin letters)"
    return best



DEEPSEEK_URL = "https://api.deepseek.com/chat/completions"
DEEPSEEK_MODELS = ["deepseek-flash", "deepseek-v4-pro"]   # docs: api-docs.deepseek.com (2026-11)
DEEPSEEK_ERRORS = {400: "invalid format", 401: "invalid API key", 402: "insufficient balance (please recharge)",
                   422: "invalid parameters", 429: "rate limit, thora ruko", 500: "server error",
                   503: "server busy, please try again"}

DEEPSEEK_SYSTEM = ("You turn messy social media captions into one clean, catchy, mobile-friendly caption line. "
                   "You never translate and never change the script. You output only the final line.")

DEEPSEEK_PROMPT = """Raw caption (between the markers):
<<<
{caption}
>>>

Caption language: {lang}

Write ONE line in exactly this format:
Catchy Title EMOJI EMOJI | {tag_format}

Rules:
1. Title = what the video actually shows, short, catchy, natural (about 3-9 words). Keep the real meaning and
   who-did-what exactly as in the caption. Do not invent facts.
2. Write the title AND hashtags in {lang}, in the same script as the caption. Do not translate.
   (Roman Urdu stays Roman Urdu in Latin letters, Urdu script stays Urdu script, English stays English.)
3. 1 or 2 emojis (required) right after the title, then " | ", then the hashtags.
4. The title is a statement, never a question (turn "¿...?" or "...?" into a short statement).
   Never put these in the title: questions to viewers, follow/like/subscribe/comment, link in bio, DM,
   booking/appointment/"books open", price, discount/offer/code, phone, email, website, standalone address
   or location, @mentions. Keep a place name only if the video is about that place (travel/food/street tour).
5. Hashtags: EXACTLY {n_tags} relevant hashtag(s). Prefer relevant original ones (topic first; never generic tags like #fyp #foryou #viral #trending #reels #explore).
   If there are fewer than {n_tags}, or they are in another language, make the rest relevant in {lang}. No spaces inside a hashtag.
   New hashtags must come only from what the caption actually says (its words and topic). Never guess a niche
   the caption does not mention (e.g. do not add #skincare to a caption that never talks about skin).
6. Whole line max {limit} characters. If it is too long, shorten the TITLE, never drop hashtags. Never cut a word.
7. If the caption has no understandable content about the video at all, reply only: UNCLEAR

Examples of the format:
Golden hour balayage on long waves ✨💛 | #balayage #hairgoals #salon
Ammi ki secret biryani recipe 😋🔥 | #biryani #desifood #recipe
امی کے ہاتھ کی بریانی 😋 | #بریانی #دیسی_کھانا #پاکستانی_کھانا

Output only the line."""

def parse_model_line(raw: str) -> tuple[str, list[str], list[str], bool]:
    """Model ka jawab -> (title, emojis, hashtags, format_tha_ya_nahi). Quotes/labels/extra lines hatao."""
    lines = [l.strip() for l in normalize(raw).split("\n") if l.strip()]
    line = next((l for l in lines if "|" in l), lines[0] if lines else "")
    line = line.strip().strip('"\'`“”')
    line = re.sub(r"^(final caption|caption|title|output|final)\s*[:：]\s*", "", line, flags=re.I).strip().strip('"\'`“”')
    followed = bool(re.match(r"^[^|#]+\s\|\s#", line))
    left, sep, right = line.partition("|")
    if not sep:
        left, right = line, ""
    tags = extract_hashtags(right) + extract_hashtags(left)
    if not tags and len(lines) > 1:
        tags = extract_hashtags(" ".join(lines[1:]))
    return clean_title(left), find_emojis(left), tags, followed


def is_unclear(raw: str) -> bool:
    return bool(re.match(r"^\W*unclear\W*$", (raw or "").strip(), re.I))


# =====================================================================
#  Layer 3 - Gemini WEB (gemini.google.com, Playwright, API key nahi)

HASHTAG_ONLY_NOTE = ("NOTE: this caption has only hashtags. Write a title only if the hashtags clearly say what the "
                     "video shows (no guessing). Otherwise reply only: UNCLEAR")


def fit_model_answer(raw: str, caption: str, limit: int, allow_cut: bool = True) -> tuple[str, str]:
    """Model ki line -> strict caption. Hashtags kam hon to original caption ke hashtags se poore.
    Returns (caption, '') ya ('', wajah)."""
    if is_service_error(raw) and " | #" not in raw:
        return "", "SERVICE ERROR: " + " ".join(raw.split())[:120]
    title, emo, tags, _ = parse_model_line(strip_markers(raw))
    orig_tags = extract_hashtags(caption or "")
    have = {t.lower() for t in tags}
    tags = tags + [t for t in orig_tags if t.lower() not in have]
    emo = emo or find_emojis(caption or "")
    cap, why = fit_caption(title, emo, tags, limit, allow_cut=allow_cut)
    if cap:
        bad = check_format(cap, limit)
        if bad:
            return "", ", ".join(bad)
    return cap, why



def build_prompt(caption: str, limit: int, extra: str = "") -> tuple[str, str]:
    """(system, user) prompt for a chat model - Clipro's Layer 2 text (no image)."""
    lang = FORCE_LANG or detect_language(caption)
    text = DEEPSEEK_PROMPT.format(caption=normalize(caption).strip()[:4000], limit=limit, lang=lang,
                                  n_tags=N_TAGS, tag_format=_tag_format(N_TAGS))
    if N_TAGS != 3:
        text += f"\n\nThe examples above show 3 hashtags; your answer must have EXACTLY {N_TAGS}."
    tags_only = not has_letters(caption) and bool(extract_hashtags(caption))
    if tags_only:
        text += "\n\n" + HASHTAG_ONLY_NOTE
    extra = (extra or EXTRA_PROMPT or "").strip()
    if extra:
        text += "\n\nExtra user instructions (the format rules above still win): " + extra
    return DEEPSEEK_SYSTEM, text
