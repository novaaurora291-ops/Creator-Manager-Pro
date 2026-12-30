"""Video status marks (v1.55.0): NEW / Downloaded / Uploaded badges on a creator's own page in the in-app browser.

The owner downloads a creator's videos, uploads them to his pages, and later opens the creator again: which videos are
new, which are already downloaded, which are already posted? This module answers that, Qt-free:

* ``link_key(href)`` - the video id key of a link on the page (``clipboard_import.parse_video_link``: YouTube
  ``/watch?v=`` + ``/shorts/<id>``, TikTok ``/@user/video/<id>``, Instagram ``/reel/`` + ``/p/`` + ``/tv/`` shortcode,
  Facebook ``/reel/<id>``, ``/<page>/videos/<id>``, ``/watch/?v=<id>``) - the same key the library dedupe uses.
* ``library_index(records)`` - Downloaded / Uploaded (+ dates) per video key, from the Video Manager library rows
  (``library_store`` videos: ``download_status`` / ``upload_status`` / ``downloaded_at`` / ``uploaded_at``).
* ``status_for`` - ``done`` (downloaded + uploaded) > ``up`` > ``dl`` > ``new`` > ``""``.
* NEW = first seen on the creator's own page AFTER the baseline visit (``marks_store``): the first time a creator is
  opened every video on it is recorded as known (nothing is marked NEW), so only videos that appear later are NEW.
  A NEW video stays NEW until it is downloaded or uploaded (then it shows that mark instead).
* Hover download (owner addition): every video card gets a round lime download button (top-right) on hover; a
  downloaded card gets a "1080p ▾" quality chip + lime "Download again" pill + "Already downloaded <date> · download
  again?" tooltip. A click is queued in the page (``__cmpMarks.requests``) and picked up by the next ``collect()``;
  CMP downloads it through the normal Video Manager pipeline (``download_requests``), the badge shows
  "Downloading…" (``b``) and then Downloaded.
* ``MARKS_JS`` - the overlay injected into the page (``runJavaScript`` only; the Qt WebView2 plugin has no web
  channel): ``window.__cmpMarks.collect()`` returns the video links not reported yet, ``apply(payload)`` hands back
  each link's key + status; the overlay draws the badges / ring / date chip / Done frost in its own fixed layer
  (pointer-events: none, the platform's DOM is never restyled except ``display: none`` for "Hide done"), the
  floating count bar, and re-draws on scroll / resize / DOM changes (MutationObserver) because grids lazy-load.
"""

from __future__ import annotations

import json
import urllib.parse
from datetime import datetime

from app.services.clipboard_import import VideoLinkError, parse_video_link

NEW, DOWNLOADED, UPLOADED, DONE = "new", "dl", "up", "done"
QUALITIES = ("best", "1080", "720")      # the hover "1080p ▾" chip = Settings > Download > Resolution values
MAX_LINKS_PER_POLL = 400


def link_key(href: str) -> str:
    """Video key (``"youtube:<id>"`` ...) of a link on a platform page; "" when the link is not a video."""
    try:
        key = parse_video_link(href or "").key
    except VideoLinkError:
        return ""
    # short-link forms (vm.tiktok.com, fb.watch, /share/) carry no video id: they never match a library row
    platform, _, ident = key.partition(":")
    return key if ident and "/" not in ident else ""


def canonical_url(href: str) -> str:
    """The clean video URL that is saved / downloaded (``https://www.youtube.com/shorts/<id>`` ...)."""
    try:
        return parse_video_link(href or "").url
    except VideoLinkError:
        return href or ""


def _parse_dt(text: str) -> datetime | None:
    text = (text or "").strip()
    if not text:
        return None
    try:
        value = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    return value.replace(tzinfo=None) if value.tzinfo is None else value.astimezone().replace(tzinfo=None)


def short_date(text: str) -> str:
    """``2026-12-14T10:00:00`` -> ``Dec 14`` ("" when it can't be read)."""
    value = _parse_dt(text)
    return f"{value.strftime('%b')} {value.day}" if value else ""


def relative_time(text: str, now: datetime | None = None) -> str:
    """``just now`` / ``5 min ago`` / ``3 h ago`` / ``yesterday`` / ``4 days ago`` / ``Dec 14``."""
    value = _parse_dt(text)
    if value is None:
        return ""
    seconds = max(0, int(((now or datetime.now()) - value).total_seconds()))
    if seconds < 60:
        return "just now"
    if seconds < 3600:
        return f"{seconds // 60} min ago"
    if seconds < 86400:
        return f"{seconds // 3600} h ago"
    days = seconds // 86400
    if days == 1:
        return "yesterday"
    if days < 30:
        return f"{days} days ago"
    return short_date(text)


def library_index(records) -> dict[str, dict]:
    """``{video_key: {downloaded, uploaded, downloaded_at, uploaded_at}}`` from library ``VideoRecord`` rows."""
    index: dict[str, dict] = {}
    for record in records or ():
        key = link_key(getattr(record, "url", "") or "")
        if not key:
            continue
        entry = index.setdefault(key, {"downloaded": False, "uploaded": False, "downloaded_at": "", "uploaded_at": "",
                                       "downloading": False})
        if getattr(record, "id", None) is not None and "id" not in entry:
            entry["id"] = record.id                   # v1.65.7 the library row (Music Swap queue key)
        music = (getattr(record, "music_status", "") or "").strip()
        if music:
            entry["music"] = music
        if (getattr(record, "download_status", "") or "").strip().lower() == "downloading":
            entry["downloading"] = True
        if (getattr(record, "download_status", "") or "").strip().lower() == "downloaded":
            entry["downloaded"] = True
            when = getattr(record, "downloaded_at", "") or ""
            if when >= entry["downloaded_at"] or not entry.get("path"):
                entry["path"] = getattr(record, "local_path", "") or ""   # v1.57.0 the file a drag carries (newest)
                # v1.59.1 (owner): the caption a drag copies to the clipboard (final caption, else the title)
                entry["caption"] = (getattr(record, "caption_text", "") or "").strip()
                entry["title"] = (getattr(record, "title", "") or "").strip()
            entry["downloaded_at"] = max(entry["downloaded_at"], when)
        if (getattr(record, "upload_status", "") or "").strip().lower() == "uploaded":
            entry["uploaded"] = True
            entry["uploaded_at"] = max(entry["uploaded_at"], getattr(record, "uploaded_at", "") or "")
    return index


def status_for(key: str, library: dict[str, dict], new_keys) -> str:
    entry = library.get(key) or {}
    downloaded, uploaded = bool(entry.get("downloaded")), bool(entry.get("uploaded"))
    if downloaded and uploaded:
        return DONE
    if uploaded:
        return UPLOADED
    if downloaded:
        return DOWNLOADED
    if key in (new_keys or ()):
        return NEW
    return ""


def mark_for(key: str, library: dict[str, dict], new_keys, music: dict | None = None) -> dict:
    """``{"s": status, "d": "Dec 14", "b": 0|1}`` for the overlay (date = uploaded date, else downloaded date;
    ``b`` = queued / downloading in Video Manager right now)."""
    status = status_for(key, library, new_keys)
    entry = library.get(key) or {}
    date = ""
    if status in (DONE, UPLOADED):
        date = short_date(entry.get("uploaded_at", "")) or short_date(entry.get("downloaded_at", ""))
    elif status == DOWNLOADED:
        date = short_date(entry.get("downloaded_at", ""))
    mark = {"s": status, "d": date, "b": 1 if entry.get("downloading") else 0}
    if status in (DONE, UPLOADED) and entry.get("uploaded_at"):
        mark["t"] = str(entry.get("uploaded_at"))       # v1.60.2 "Last uploaded" jump: the newest upload wins
    if entry.get("id") is not None:
        mark["l"] = 1                                   # v1.65.7 in the library (menu: Open in Video Manager)
    if music:
        mark["mu"] = music
    return mark


def music_mark(entry: dict | None, queue_state: str = "", fraction: float = 0.0, position: int = 0,
               has_original: bool = False) -> dict:
    """v1.65.7 Music Swap state of one video for the page overlay: ``{"st": queued|running|ready|done|failed,
    "p": percent, "q": queue place, "o": 1 when the original is kept}`` ({} = nothing to show)."""
    entry = entry or {}
    music = {}
    if queue_state == "running":
        music = {"st": "running", "p": int(max(0.0, min(1.0, fraction)) * 100)}
    elif queue_state == "queued":
        music = {"st": "queued", "q": int(position or 1)}
    else:
        state = {"New music": "ready", "Muted": "ready", "Music kept": "done", "Failed": "failed",
                 "Paused": "failed"}.get(entry.get("music", ""), "")
        if state:
            music = {"st": state}
    if has_original:
        music["o"] = 1
    return music


def last_uploaded_key(records, creator_key: str) -> str:
    """v1.60.3 (owner): the video key of the creator's newest upload (library ``uploaded_at``) - the creator page's
    "Last uploaded" button loads the page until exactly this video appears. "" = none uploaded yet."""
    from app.storage.creator_store import normalize_username

    platform, _, handle = (creator_key or "").partition(":")
    if not handle:
        return ""
    best_at, best_key = "", ""
    for record in records or ():
        at = getattr(record, "uploaded_at", "") or ""
        if not at or (getattr(record, "upload_status", "") or "") != "Uploaded":
            continue
        if normalize_username(getattr(record, "creator_username", "") or "") != handle:
            continue
        key = link_key(getattr(record, "url", "") or "")
        if not key or (platform and key.partition(":")[0] != platform):
            continue
        if at > best_at:
            best_at, best_key = at, key
    return best_key


def counts(statuses) -> dict[str, int]:
    """Count chips: New / Downloaded / Uploaded (a Done video counts as Downloaded AND Uploaded)."""
    result = {"new": 0, "downloaded": 0, "uploaded": 0, "done": 0}
    for status in statuses:
        if status == NEW:
            result["new"] += 1
        elif status == DOWNLOADED:
            result["downloaded"] += 1
        elif status == UPLOADED:
            result["uploaded"] += 1
        elif status == DONE:
            result["downloaded"] += 1
            result["uploaded"] += 1
            result["done"] += 1
    return result


def pending_new(new_videos: list[dict], library: dict[str, dict]) -> list[dict]:
    """The NEW videos still to handle (not downloaded and not uploaded yet), newest first."""
    return [video for video in new_videos if status_for(video.get("key", ""), library, {video.get("key", "")}) == NEW]


def new_card_text(count: int, found_at: str, now: datetime | None = None) -> str:
    """Creator Details card: ``3 new videos since last check · 2 days ago``."""
    words = f"{count} new video{'s' if count != 1 else ''} since last check"
    when = relative_time(found_at, now)
    return f"{words} · {when}" if when else words


def _segments(url: str) -> tuple[str, list[str], dict]:
    parts = urllib.parse.urlparse((url or "").strip())
    host = (parts.hostname or "").lower()
    for prefix in ("www.", "m.", "web.", "mobile.", "mbasic."):
        if host.startswith(prefix):
            host = host[len(prefix):]
            break
    return host, [p for p in (parts.path or "").split("/") if p], urllib.parse.parse_qs(parts.query)


def on_profile(page_url: str, profile_url: str) -> bool:
    """True when ``page_url`` is the creator's own page (any tab of it): same site and the same first path part
    (``/@BestHaircuts/shorts`` vs ``/@BestHaircuts``), or the same ``profile.php?id``. Only videos seen there are
    recorded as known / NEW, never videos of other creators the user browsed to."""
    page_host, page_path, page_query = _segments(page_url)
    home_host, home_path, home_query = _segments(profile_url)
    if not page_host or page_host != home_host or not home_path:
        return False
    if home_path[0].lower() == "profile.php":
        return bool(page_path) and page_path[0].lower() == "profile.php" \
            and page_query.get("id") == home_query.get("id")
    if home_path[0].lower() in ("channel", "c", "user") and len(home_path) > 1:
        return len(page_path) > 1 and [p.lower() for p in page_path[:2]] == [p.lower() for p in home_path[:2]]
    return bool(page_path) and page_path[0].lower() == home_path[0].lower()


def parse_collect(result) -> dict:
    """``collect()`` result (JSON text, possibly JSON-quoted twice by the plugin) -> ``{"href", "links", "fresh"}``
    (``fresh`` = the overlay was just installed in a new document, so every mark must be sent again)."""
    data = result
    for _ in range(2):
        if isinstance(data, str):
            try:
                data = json.loads(data)
            except ValueError:
                return {"href": "", "links": [], "fresh": False, "requests": [], "actions": []}
    if not isinstance(data, dict):
        return {"href": "", "links": [], "fresh": False, "requests": [], "actions": []}
    links = [str(link) for link in data.get("links") or [] if isinstance(link, str)]
    return {"href": str(data.get("href") or ""), "links": links[:MAX_LINKS_PER_POLL], "fresh": bool(data.get("fresh")),
            "requests": download_requests(data.get("requests")), "actions": action_requests(data.get("requests"))}


# v1.65.7 (owner mock_creator_menu.png) the reel menu: swap music (ms), download + swap (dlms), review (rev), restore
# the original (rest), play the new file (play), copy link (link), not new (notnew), open in Video Manager (vm)
ACTIONS = ("up", "unup", "cap", "ms", "dlms", "msx", "rev", "rest", "play", "link", "notnew", "vm")


def action_requests(items) -> list[dict]:
    """v1.59.2 overlay clicks that are not downloads -> ``[{"key", "act"}]``: ``up`` mark Uploaded without a download,
    ``unup`` undo that, ``cap`` copy the pipeline caption."""
    result = []
    for item in items or []:
        if isinstance(item, dict) and str(item.get("act") or "") in ACTIONS:
            key = str(item.get("k") or "")
            if key and ":" in key:
                result.append({"key": key, "act": str(item["act"])})
    return result


def download_requests(items) -> list[dict]:
    """Hover download clicks queued by the overlay -> ``[{"key", "resolution", "again"}]`` (bad entries dropped;
    an unknown quality falls back to "" = the Settings > Download resolution)."""
    result = []
    for item in items or []:
        if not isinstance(item, dict) or item.get("act"):
            continue
        key = str(item.get("k") or "")
        if not key or ":" not in key:
            continue
        resolution = str(item.get("res") or "").lower()
        result.append({"key": key, "resolution": resolution if resolution in QUALITIES else "",
                       "again": bool(item.get("again"))})
    return result


# ---------------------------------------------------------------- v1.57.0 drag a downloaded video out of the page
GRIP_JS = "(window.__cmpMarks && window.__cmpMarks.grip ? window.__cmpMarks.grip() : '')"
# app.services.drag_files.file_problem reasons -> the message shown inside the page
DRAG_PROBLEMS = {
    "missing": "Video file not found - it was moved, renamed or deleted. Download it again.",
    "not_done": "This video is not downloaded yet",
    "partial": "This video is still downloading",
    "empty": "The video file is empty - download it again",
}


def hold_js(key: str) -> str:
    """Keep the card ``key`` hovered while the mouse is on CMP's native drag grip ('' = release)."""
    return f"window.__cmpMarks && window.__cmpMarks.holdGrip && window.__cmpMarks.holdGrip({json.dumps(key)});"


def parse_grip(result) -> dict | None:
    """``grip()`` result -> ``{"key", "l", "t", "w", "h", "cl", "ct", "cw", "ch", "iw"}`` (CSS px of the lime drag
    grip and of its card / player, the page width) or None when no grip is on screen."""
    data = result
    for _ in range(2):
        if isinstance(data, str):
            try:
                data = json.loads(data)
            except ValueError:
                return None
    if not isinstance(data, dict):
        return None
    key = str(data.get("k") or "")
    if ":" not in key:
        return None
    out = {"key": key}
    for name in ("l", "t", "w", "h", "cl", "ct", "cw", "ch", "iw"):
        try:
            out[name] = float(data.get(name) or 0)
        except (TypeError, ValueError):
            out[name] = 0.0
    if out["w"] <= 0 or out["h"] <= 0 or out["iw"] <= 0:
        return None
    return out


def drag_problem_text(problem: str) -> str:
    return DRAG_PROBLEMS.get(problem, "This video can't be dragged")


def note_js(text: str) -> str:
    """A short message shown inside the page (Qt widgets sit under the native browser surface)."""
    return f"window.__cmpMarks && window.__cmpMarks.note({json.dumps(str(text), ensure_ascii=True)});"


def opened_key(page_url: str) -> str:
    """v1.56.2 the video OPENED in the browser (its own page or a modal that changed the URL: YouTube
    ``/watch?v=`` + ``/shorts/<id>``, TikTok ``/@u/video/<id>``, Instagram ``/reel/`` ``/p/`` ``/tv/`` (also under
    ``/<user>/``), Facebook ``/reel/<id>``, ``/watch/?v=``, ``/<page>/videos/<id>``) -> its key; "" on a grid /
    profile page (``/@x/shorts``, ``/<user>/reels/``, ``/<page>/reels/`` are tabs, not videos)."""
    host, path, query = _segments(page_url)
    if not path and not query.get("v"):
        return ""
    lowered = [p.lower() for p in path]
    if "youtube.com" in host or host == "youtu.be":
        if not (lowered[:1] == ["watch"] and query.get("v")) and not (lowered[:1] == ["shorts"] and len(path) > 1) \
                and host != "youtu.be":
            return ""
    elif "tiktok.com" in host:
        if len(lowered) < 3 or lowered[1] not in ("video", "photo"):
            return ""
    elif "instagram.com" in host:
        tail = lowered[-2:] if len(lowered) >= 2 else []
        if len(tail) < 2 or tail[0] not in ("reel", "reels", "p", "tv"):
            return ""
    elif "facebook.com" in host or "fb.watch" in host:
        if not (len(lowered) >= 2 and lowered[-2] in ("reel", "videos")) and not (lowered[:1] == ["watch"]
                                                                                  and query.get("v")):
            return ""
    else:
        return ""
    return link_key(page_url)


def apply_js(keys: dict[str, str], marks: dict[str, dict], resolution: str = "", opened: dict | None = None,
             options: dict | None = None) -> str:
    """The ``__cmpMarks.apply(...)`` call for ``runJavaScript`` (``resolution`` = the hover quality default;
    ``opened`` = v1.56.2 ``{"k": key, "h": page URL}`` of the video opened in the browser, {"k": ""} = none;
    ``options`` = v1.58.0 Settings > Creator Browser, ``browser_settings.overlay_options()``)."""
    data = {"keys": keys, "marks": marks}
    if resolution:
        data["res"] = resolution
    if opened is not None:
        data["open"] = opened
    if options is not None:
        data["opts"] = options
    payload = json.dumps(data, ensure_ascii=True)
    return f"window.__cmpMarks && window.__cmpMarks.apply({payload});"


COLLECT_JS = "(window.__cmpMarks ? window.__cmpMarks.collect() : '')"
REMOVE_JS = "window.__cmpMarks && window.__cmpMarks.remove();"

# Injected once per document (installs itself again after a full reload). Styles live in a <style> owned by the
# overlay; the page's own elements only get display:none (data-cmp-hidden) while "Hide done" is on.
MARKS_JS = r"""
(() => {
  if (window.__cmpMarks) { return 'ok'; }
  const VIDEO_RE = /\/(watch\/?\?v=|shorts\/|video\/|reels?\/|p\/|tv\/|videos\/)/i;
  // v1.56.2: an OPENED video (its own page or a modal that changed the URL) - grid overlays are hidden then
  const VIEWER_RE = /youtube\.com\/(?:watch\?|shorts\/[\w-]{6,})|youtu\.be\/|tiktok\.com\/@[^/]+\/(?:video|photo)\/\d+|instagram\.com\/(?:[\w.]+\/)?(?:reels?|p|tv)\/[\w-]{5,}|facebook\.com\/(?:reel\/\d+|watch\/?\?v=|(?:[^/?#]+\/)?videos\/(?:[^/?#]+\/)?\d+)/i;
  const C = { new: '#F97316', dl: '#22C55E', up: '#3B82F6', done: '#A3A3A3' };
  const NS = 'http://www.w3.org/2000/svg';
  // no HTML strings anywhere: YouTube enforces Trusted Types, so every node is built with createElement(NS)
  const ICON = {
    check: [13, '2.6', '#circle', 'm8 12.5 2.6 2.6L16 9.6'],
    up: [13, '2.6', 'M12 19V6', 'm6 11 6-6 6 6', 'M5 20h14'],
    done: [22, '2.6', 'm6.5 12.5 3.8 3.8L17.5 8.8'],
    dl: [17, '2.5', 'M12 4v11', 'm7 10 5 5 5-5', 'M5 20h14'],
    dls: [14, '2.5', 'M12 4v11', 'm7 10 5 5 5-5', 'M5 20h14'],
    upl: [14, '2.5', 'M12 19V7', 'm7 11 5-5 5 5', 'M5 4h14'],
    cap: [15, '2.2', 'M9 4h9a2 2 0 0 1 2 2v11', 'M6 8h9a2 2 0 0 1 2 2v9a1 1 0 0 1-1 1H6a2 2 0 0 1-2-2v-8a2 2 0 0 1 2-2Z'],
    move: [15, '2.4', 'M12 3v18', 'm9 6 3-3 3 3', 'm9 18 3 3 3-3', 'M3 12h18', 'm6 9-3 3 3 3', 'm18 9 3 3-3 3'],
    music: [13, '2.4', 'M9 18V5l12-2v13', '#c6-18', '#c18-16'],
    more: [17, '2.8', 'M5 12h.01', 'M12 12h.01', 'M19 12h.01'],
    folder: [15, '2', 'M20 20a2 2 0 0 0 2-2V8a2 2 0 0 0-2-2h-7.9a2 2 0 0 1-1.69-.9L9.6 3.9A2 2 0 0 0 7.93 3H4a2 2 0 0 0-2 2v13a2 2 0 0 0 2 2Z'],
    play: [15, '2', 'm7 4 12 8-12 8Z'],
    eye: [15, '2', 'M2 12s3-7 10-7 10 7 10 7-3 7-10 7-10-7-10-7Z', '#c12-12'],
    undo: [15, '2', 'M3 7v6h6', 'M21 17a9 9 0 0 0-9-9 9 9 0 0 0-6 2.3L3 13'],
    link: [15, '2', 'M10 13a5 5 0 0 0 7.54.54l3-3a5 5 0 0 0-7.07-7.07l-1.72 1.71', 'M14 11a5 5 0 0 0-7.54-.54l-3 3a5 5 0 0 0 7.07 7.07l1.71-1.71'],
    x: [15, '2', 'M18 6 6 18', 'm6 6 12 12'],
    grid: [15, '2', 'M3 3h7v7H3Z', 'M14 3h7v7h-7Z', 'M14 14h7v7h-7Z', 'M3 14h7v7H3Z'],
    ext: [15, '2', 'M15 3h6v6', 'M10 14 21 3', 'M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6']
  };
  const QLABEL = { best: 'Best', '1080': '1080p', '720': '720p' };
  const QUALITIES = ['best', '1080', '720'];
  const svg = (name, color) => {
    const [size, width, ...paths] = ICON[name];
    const root = document.createElementNS(NS, 'svg');
    for (const [k, v] of [['viewBox', '0 0 24 24'], ['width', size], ['height', size], ['fill', 'none'],
      ['stroke', color || 'currentColor'], ['stroke-width', width], ['stroke-linecap', 'round'], ['stroke-linejoin', 'round']]) {
      root.setAttribute(k, String(v));
    }
    for (const d of paths) {
      const dot = /^#c(\d+)-(\d+)$/.exec(d);
      const node = d === '#circle' || dot ? document.createElementNS(NS, 'circle') : document.createElementNS(NS, 'path');
      if (d === '#circle') { node.setAttribute('cx', '12'); node.setAttribute('cy', '12'); node.setAttribute('r', '9.5'); }
      else if (dot) { node.setAttribute('cx', dot[1]); node.setAttribute('cy', dot[2]); node.setAttribute('r', '3'); }
      else { node.setAttribute('d', d); }
      root.appendChild(node);
    }
    return root;
  };
  const node = (tag, cls, ...kids) => {
    const el = document.createElement(tag);
    if (cls) { el.className = cls; }
    for (const kid of kids) { el.appendChild(typeof kid === 'string' ? document.createTextNode(kid) : kid); }
    return el;
  };
  const M = window.__cmpMarks = {
    sent: new Set(), keyOf: {}, marks: {}, els: {}, raf: 0, scanTimer: 0, fresh: true,
    hover: '', menu: '', quality: {}, requests: [], res: '1080', px: -1, py: -1, rects: {}, openKey: '', openHref: '',
    openSig: '', hide: false, hideUser: false,
    // v1.58.0 Settings > Creator Browser (apply payload.opts): marks / hover download / opened-video control on-off,
    // "Hide done" default, "Download again" quality default
    opts: { marks: 1, hideDone: 0, hover: 1, ctl: 1, again: '1080' }
  };
  const optSig = () => [M.opts.marks, M.opts.hover, M.opts.again].join('');
  const againQ = (k) => M.quality[k] || M.opts.again || M.res;
  const css = `
  #cmp-marks-layer{position:fixed;left:0;right:0;bottom:0;top:0;pointer-events:none;z-index:2147482000;overflow:hidden}
  .cmp-mk{position:absolute;border-radius:12px;box-sizing:border-box;pointer-events:none}
  .cmp-mk .cmp-ring{position:absolute;inset:0;border-radius:12px;border:2.5px solid var(--c);box-shadow:0 0 0 1px rgba(255,255,255,.35) inset,0 0 14px -2px var(--c)}
  .cmp-mk .cmp-badges{position:absolute;left:8px;top:8px;display:flex;flex-direction:column;align-items:flex-start;gap:5px}
  .cmp-pill{display:inline-flex;align-items:center;gap:5px;height:24px;padding:0 10px;border-radius:999px;font:600 12px/1 "Segoe UI",system-ui,sans-serif;letter-spacing:.1px;white-space:nowrap;backdrop-filter:blur(8px) saturate(1.4);-webkit-backdrop-filter:blur(8px) saturate(1.4);box-shadow:0 2px 8px rgba(0,0,0,.18),inset 0 1px 0 rgba(255,255,255,.45)}
  .cmp-pill.new{background:linear-gradient(180deg,rgba(251,146,60,.95),rgba(234,88,12,.92));color:#fff;border:1px solid rgba(255,255,255,.35)}
  .cmp-pill.new i{width:8px;height:8px;border-radius:50%;background:#FFF7D6;box-shadow:0 0 0 2px rgba(255,255,255,.35),0 0 10px 3px #FFD27A;display:inline-block}
  .cmp-pill.dl{background:rgba(220,252,231,.88);color:#15803D;border:1px solid rgba(34,197,94,.55)}
  .cmp-pill.up{background:rgba(219,234,254,.88);color:#1D4ED8;border:1px solid rgba(59,130,246,.55)}
  .cmp-date{position:absolute;left:8px;bottom:8px;height:20px;padding:0 8px;border-radius:7px;background:rgba(17,17,17,.72);color:#fff;font:600 11px/20px "Segoe UI",system-ui,sans-serif;backdrop-filter:blur(6px);-webkit-backdrop-filter:blur(6px)}
  .cmp-frost{position:absolute;inset:0;border-radius:12px;background:rgba(245,245,240,.38);backdrop-filter:blur(2.5px) saturate(.55) brightness(1.04);-webkit-backdrop-filter:blur(2.5px) saturate(.55) brightness(1.04);display:flex;flex-direction:column;align-items:center;justify-content:center;gap:6px}
  .cmp-frost b{width:44px;height:44px;border-radius:50%;background:rgba(255,255,255,.92);display:flex;align-items:center;justify-content:center;box-shadow:0 4px 14px rgba(0,0,0,.25)}
  .cmp-frost span{color:#fff;font:700 13px/1 "Segoe UI",system-ui,sans-serif;text-shadow:0 1px 4px rgba(0,0,0,.55)}
  #cmp-marks-bar{position:fixed;left:50%;transform:translateX(-50%);z-index:2147483000;display:none;align-items:center;gap:14px;padding:8px 10px 8px 12px;background:#fff;border:2px solid #D7FF59;border-radius:14px;box-shadow:0 10px 28px rgba(23,23,23,.16),0 2px 6px rgba(23,23,23,.08);font:500 13px/1 "Segoe UI",system-ui,sans-serif;color:#171717;pointer-events:auto;user-select:none}
  #cmp-marks-bar .cmp-c{display:inline-flex;align-items:center;gap:7px;white-space:nowrap}
  #cmp-marks-bar .cmp-c em{font-style:normal;min-width:22px;height:22px;padding:0 6px;box-sizing:border-box;border-radius:6px;display:inline-flex;align-items:center;justify-content:center;font-weight:700;font-size:12px}
  #cmp-marks-bar .cmp-c.new em{background:#F97316;color:#fff}
  #cmp-marks-bar .cmp-c.dl em{background:#BBF7D0;color:#166534}
  #cmp-marks-bar .cmp-c.up em{background:#3B82F6;color:#fff}
  #cmp-marks-bar button{all:unset;cursor:pointer;display:inline-flex;align-items:center;gap:7px;height:30px;padding:0 14px;border-radius:9px;background:#171717;color:#fff;font:600 13px/1 "Segoe UI",system-ui,sans-serif;white-space:nowrap}
  #cmp-marks-bar button[data-on="1"]{background:#D7FF59;color:#171717}
  #cmp-marks-bar button i{font-style:normal;font-weight:700}
  #cmp-marks-bar button.cmp-last{background:#D7FF59;color:#171717;border:2px solid #171717;height:26px}
  .cmp-mk.cmp-flash{outline:4px solid #C6F135;outline-offset:-2px;box-shadow:0 0 0 6px rgba(198,241,53,.35)}
  .cmp-pill.busy{background:rgba(215,255,89,.95);color:#171717;border:1px solid rgba(23,23,23,.12)}
  .cmp-pill.busy i{width:10px;height:10px;border-radius:50%;border:2px solid #171717;border-right-color:transparent;display:inline-block;animation:cmpspin .8s linear infinite}
  @keyframes cmpspin{to{transform:rotate(360deg)}}
  .cmp-hov{display:none !important}
  .cmp-mk.hov .cmp-hov{display:flex !important}
  .cmp-mk.hov.has-again .cmp-date{display:none}
  :where(.cmp-mk button){all:unset;box-sizing:border-box}
  .cmp-mk button{cursor:pointer;pointer-events:auto}
  .cmp-dlbtn{position:absolute;right:8px;top:8px;width:34px;height:34px;border-radius:50%;background:#D7FF59;align-items:center;justify-content:center;box-shadow:0 3px 10px rgba(0,0,0,.28),inset 0 1px 0 rgba(255,255,255,.6)}
  .cmp-dlbtn:hover{background:#C9F348;transform:scale(1.06)}
  .cmp-upbtn{position:absolute;right:8px;top:48px;display:inline-flex;align-items:center;gap:6px;height:28px;padding:0 11px;border-radius:999px;background:#fff;color:#171717;border:1px solid rgba(23,23,23,.12);font:700 12px/28px "Segoe UI",system-ui,sans-serif;white-space:nowrap;box-shadow:0 3px 10px rgba(0,0,0,.25)}
  .cmp-upbtn:hover{background:#F4F3EE}
  .cmp-upbtn.on{background:#E6EEFF;color:#2850C8;border-color:#AABEF5}
  .cmp-capbtn{position:absolute;right:8px;top:84px;width:30px;height:30px;border-radius:50%;background:#fff;align-items:center;justify-content:center;border:1px solid rgba(23,23,23,.12);box-shadow:0 3px 10px rgba(0,0,0,.25)}
  .cmp-capbtn:hover{background:#F4F3EE}
  .cmp-undo{display:inline-flex;align-items:center;height:28px;padding:0 11px;border-radius:999px;background:#fff;color:#171717;border:1px solid rgba(23,23,23,.12);font:700 12px/28px "Segoe UI",system-ui,sans-serif;box-shadow:0 3px 10px rgba(0,0,0,.25)}
  .cmp-again{position:absolute;left:8px;right:8px;bottom:8px;flex-direction:column;align-items:center;gap:7px;pointer-events:none}
  .cmp-q{align-self:flex-end;display:inline-flex;align-items:center;height:24px;padding:0 9px;border-radius:7px;background:rgba(17,17,17,.78);color:#fff;font:600 12px/24px "Segoe UI",system-ui,sans-serif;backdrop-filter:blur(6px);-webkit-backdrop-filter:blur(6px)}
  .cmp-again-btn{display:inline-flex;align-items:center;justify-content:center;gap:6px;height:32px;padding:0 14px;border-radius:999px;background:#D7FF59;color:#171717;font:700 13px/32px "Segoe UI",system-ui,sans-serif;white-space:nowrap;box-shadow:0 3px 10px rgba(0,0,0,.25)}
  .cmp-again-btn:hover{background:#C9F348}
  .cmp-menu{position:absolute;right:8px;bottom:74px;display:flex;flex-direction:column;padding:4px;border-radius:9px;background:rgba(17,17,17,.92);box-shadow:0 6px 18px rgba(0,0,0,.3);pointer-events:auto}
  .cmp-menu button{color:#fff;font:600 12px/26px "Segoe UI",system-ui,sans-serif;padding:0 12px;border-radius:6px}
  .cmp-menu button:hover,.cmp-menu button[data-on="1"]{background:rgba(215,255,89,.25)}
  .cmp-tip{position:absolute;left:4px;top:-44px;flex-direction:column;align-items:center;padding:5px 9px;border-radius:7px;background:rgba(255,255,255,.97);color:#171717;font:500 11px/14px "Segoe UI",system-ui,sans-serif;font-style:italic;white-space:nowrap;box-shadow:0 3px 12px rgba(0,0,0,.22)}
  .cmp-mk.tipdown .cmp-tip{top:40px}
  #cmp-open{position:fixed;z-index:2147483000;display:none;flex-direction:column;align-items:flex-end;gap:7px;pointer-events:none}
  #cmp-open .cmp-row{display:flex;align-items:center;gap:7px}
  :where(#cmp-open button){all:unset;box-sizing:border-box}
  #cmp-open button{cursor:pointer;pointer-events:auto}
  #cmp-open .cmp-dlbtn{position:static;display:flex}
  #cmp-open .cmp-upbtn,#cmp-open .cmp-capbtn{position:static;display:inline-flex}
  #cmp-open .cmp-q,#cmp-open .cmp-again-btn{display:inline-flex}
  #cmp-open .cmp-q{border:1px solid rgba(255,255,255,.6);box-shadow:0 2px 8px rgba(0,0,0,.3)}
  .cmp-grip{position:absolute;right:8px;bottom:8px;width:30px;height:30px;border-radius:50%;background:#D7FF59;align-items:center;justify-content:center;box-shadow:0 2px 10px rgba(0,0,0,.3),inset 0 1px 0 rgba(255,255,255,.6)}
  #cmp-open .cmp-grip{position:static;display:flex;width:28px;height:28px}
  #cmp-note{position:fixed;left:50%;bottom:28px;transform:translateX(-50%);z-index:2147483001;display:none;padding:9px 16px;border-radius:10px;background:rgba(23,23,23,.92);color:#fff;font:600 13px/18px "Segoe UI",system-ui,sans-serif;box-shadow:0 6px 20px rgba(0,0,0,.3);pointer-events:none}
  #cmp-open .cmp-menu{position:static;display:flex}
  #cmp-open .cmp-tip{position:static;display:none;flex-direction:column;align-items:flex-end}
  #cmp-open .cmp-row:hover + .cmp-tip,#cmp-open .cmp-row:hover ~ .cmp-tip{display:flex}
  .cmp-pill.mq{background:rgba(23,23,23,.78);color:#fff;border:1px solid rgba(255,255,255,.25)}
  .cmp-pill.mr{background:rgba(23,23,23,.85);color:#fff;border:1px solid rgba(215,255,89,.7)}
  .cmp-pill.mready,.cmp-pill.mdone{background:rgba(215,255,89,.96);color:#171717;border:1px solid rgba(23,23,23,.15)}
  .cmp-pill.mfail{background:rgba(254,226,226,.92);color:#B91C1C;border:1px solid rgba(239,68,68,.5)}
  .cmp-mprog{position:absolute;left:8px;right:8px;bottom:84px;padding:7px 9px;border-radius:9px;background:rgba(17,17,15,.82);color:#fff;font:600 11px/14px "Segoe UI",system-ui,sans-serif;backdrop-filter:blur(6px);-webkit-backdrop-filter:blur(6px)}
  .cmp-mprog .t{display:flex;justify-content:space-between;gap:6px}
  .cmp-mprog .bar{margin-top:5px;height:4px;border-radius:2px;background:rgba(255,255,255,.25);overflow:hidden}
  .cmp-mprog .bar i{display:block;height:100%;background:#D7FF59;border-radius:2px}
  .cmp-mready-row{position:absolute;left:8px;right:8px;bottom:84px;display:flex;gap:6px;pointer-events:auto}
  .cmp-mready-row button{flex:1;display:inline-flex;align-items:center;justify-content:center;height:28px;border-radius:8px;background:#fff;color:#171717;font:700 12px/28px "Segoe UI",system-ui,sans-serif;box-shadow:0 3px 10px rgba(0,0,0,.25)}
  .cmp-mready-row button.p{background:#D7FF59}
  .cmp-morebtn{position:absolute;right:8px;top:8px;width:30px;height:30px;border-radius:50%;background:#fff;align-items:center;justify-content:center;border:1px solid rgba(23,23,23,.12);box-shadow:0 3px 10px rgba(0,0,0,.25)}
  .cmp-morebtn.left{right:48px;top:10px}
  .cmp-morebtn:hover{background:#F4F3EE}
  #cmp-cmenu{position:fixed;z-index:2147483002;display:none;flex-direction:column;min-width:252px;padding:6px;border-radius:12px;background:#fff;color:#171717;border:1px solid rgba(23,23,23,.1);box-shadow:0 14px 36px rgba(0,0,0,.22),0 2px 6px rgba(0,0,0,.08);font:500 13px/1 "Segoe UI",system-ui,sans-serif;pointer-events:auto;user-select:none}
  :where(#cmp-cmenu button){all:unset;box-sizing:border-box}
  #cmp-cmenu .hd{display:flex;align-items:center;gap:8px;padding:6px 8px 8px;font-weight:700;font-size:12px;color:#55554E;border-bottom:1px solid #EFEFEA;margin-bottom:4px}
  #cmp-cmenu .gt{padding:8px 10px 4px;font-weight:700;font-size:11px;color:#8A8A82;letter-spacing:.3px}
  #cmp-cmenu button{cursor:pointer;display:flex;align-items:center;gap:10px;height:32px;padding:0 10px;border-radius:8px;font:500 13px/32px "Segoe UI",system-ui,sans-serif;color:#171717}
  #cmp-cmenu button:hover{background:#EEF8C8}
  #cmp-cmenu button[disabled]{opacity:.38;cursor:default;background:transparent}
  #cmp-cmenu .sep{height:1px;background:#EFEFEA;margin:4px 6px}
  #cmp-cmenu .ft{padding:8px 10px 4px;font-size:11px;color:#8A8A82;border-top:1px solid #EFEFEA;margin-top:4px}
  #cmp-marks-bar .cmp-c.music{display:none;height:26px;padding:0 10px;border-radius:999px;border:2px solid #C8F23C;background:#FBFDF3;font-weight:600;font-size:12px}
  `;
  M.install = () => {
    if (!document.body) { return false; }
    if (!document.getElementById('cmp-marks-style')) {
      const style = document.createElement('style');
      style.id = 'cmp-marks-style';
      style.textContent = css;
      (document.head || document.documentElement).appendChild(style);
    }
    if (!document.getElementById('cmp-marks-layer')) {
      M.layer = document.createElement('div');
      M.layer.id = 'cmp-marks-layer';
      document.body.appendChild(M.layer);
      M.els = {};
    }
    if (!document.getElementById('cmp-marks-bar')) {
      M.bar = document.createElement('div');
      M.bar.id = 'cmp-marks-bar';
      const chip = (cls, label) => node('span', 'cmp-c ' + cls, node('em', '', '0'), label);
      M.bar.append(chip('new', 'New'), chip('dl', 'Downloaded'), chip('up', 'Uploaded'));
      M.bar.appendChild(node('span', 'cmp-c music', svg('music', '#171717'), node('b', '', '')));   // v1.65.7
      // v1.60.2 (owner, mock_j1): jump to the newest video marked Uploaded / Done, then scroll by hand from there
      const last = node('button', 'cmp-last', node('i', '', '\u2193'), 'Last uploaded');
      last.type = 'button';
      last.title = 'Scroll to the last video you uploaded';
      last.addEventListener('click', (event) => { event.preventDefault(); event.stopPropagation(); M.jumpLast(0); }, true);
      M.bar.appendChild(last);
      const toggle = node('button', 'cmp-hide', node('i', '', '\u2014'), 'Hide done');
      toggle.type = 'button';
      toggle.title = 'Hide videos that are downloaded and uploaded';
      M.bar.appendChild(toggle);
      M.bar.querySelector('button.cmp-hide').addEventListener('click', (event) => {
        event.preventDefault(); event.stopPropagation();
        M.hide = !M.hide;
        M.hideUser = true;          // this page keeps the user's choice; the setting is only the start value
        M.schedule();
      }, true);
      document.body.appendChild(M.bar);
    }
    M.layer = document.getElementById('cmp-marks-layer');
    M.bar = document.getElementById('cmp-marks-bar');
    return true;
  };
  M.collect = () => {
    M.install();
    const out = [];
    const anchors = document.querySelectorAll('a[href]');
    for (const a of anchors) {
      const h = a.href;
      if (!h || M.sent.has(h) || !VIDEO_RE.test(h)) { continue; }
      if (out.length >= 400) { break; }
      M.sent.add(h);
      out.push(h);
    }
    const fresh = M.fresh;
    M.fresh = false;
    const requests = M.requests.splice(0);
    return JSON.stringify({ href: location.href, links: out, fresh: fresh, requests: requests });
  };
  M.apply = (payload) => {
    if (!payload) { return; }
    Object.assign(M.keyOf, payload.keys || {});
    Object.assign(M.marks, payload.marks || {});
    if (payload.res) { M.res = payload.res; }
    if (payload.open) { M.openKey = payload.open.k || ''; M.openHref = payload.open.h || ''; }
    if (payload.opts) {
      M.opts = Object.assign({}, M.opts, payload.opts);
      if (!M.hideUser) { M.hide = !!M.opts.hideDone; }
    }
    M.schedule();
  };
  M.viewing = () => VIEWER_RE.test(location.href);
  // v1.57.0 drag a downloaded video out: the lime grip (hovered Downloaded card, or the opened video's control) is
  // covered by a tiny native CMP window that starts a real file drag; grip() tells CMP where the grip is
  M.hold = '';
  M.grip = () => {
    let g = null, k = '', box = null;
    if (M.viewing()) {
      const b = document.getElementById('cmp-open');
      g = b && b.style.display !== 'none' ? b.querySelector('.cmp-grip') : null;
      k = g ? M.openKey : '';
      box = g ? player(topClip()) : null;
    } else if (M.hover && M.els[M.hover]) {
      g = M.els[M.hover].querySelector('.cmp-grip');
      k = M.hover;
      box = M.els[M.hover].getBoundingClientRect();
    }
    if (!g || !k) { return ''; }
    const r = g.getBoundingClientRect();
    if (r.width < 4 || r.height < 4) { return ''; }
    const c = box || r;
    return JSON.stringify({ k: k, l: r.left, t: r.top, w: r.width, h: r.height, cl: c.left, ct: c.top, cw: c.width,
      ch: c.height, iw: innerWidth });
  };
  M.holdGrip = (k) => { M.hold = k || ''; if (!M.hold) { M.schedule(); } };
  M.note = (text) => {
    let el = document.getElementById('cmp-note');
    if (!el) { el = document.createElement('div'); el.id = 'cmp-note'; document.body.appendChild(el); }
    el.textContent = text;
    el.style.display = 'block';
    clearTimeout(M.noteTimer);
    M.noteTimer = setTimeout(() => { el.style.display = 'none'; }, 3500);
  };
  M.schedule = () => { if (!M.raf) { M.raf = requestAnimationFrame(M.render); } };
  const topClip = () => {
    let bottom = 0;
    for (const el of document.querySelectorAll('#masthead-container, [role="banner"], header, [data-e2e="top-bar"]')) {
      const style = getComputedStyle(el);
      if (style.position !== 'fixed' && style.position !== 'sticky') { continue; }
      const r = el.getBoundingClientRect();
      if (r.height > 0 && r.height < 160 && r.top <= 1 && r.width > innerWidth * 0.5) { bottom = Math.max(bottom, r.bottom); }
    }
    // a fixed top bar without a known selector (Facebook): the fixed / sticky ancestor of what sits at the very top
    for (const x of [innerWidth * 0.5, innerWidth * 0.3]) {
      let el = document.elementFromPoint(x, 2);
      while (el && el !== document.body && el !== document.documentElement) {
        const pos = getComputedStyle(el).position;
        if (pos === 'fixed' || pos === 'sticky') {
          const r = el.getBoundingClientRect();
          if (r.top <= 1 && r.height > 0 && r.height < 160) { bottom = Math.max(bottom, r.bottom); }
          break;
        }
        el = el.parentElement;
      }
    }
    return bottom;
  };
  const thumbRect = (a) => {
    const r = a.getBoundingClientRect();
    let best = null, area = 0;
    for (const el of a.querySelectorAll('img, video, picture, yt-image, canvas')) {
      const q = el.getBoundingClientRect();
      const s = q.width * q.height;
      if (s > area) { area = s; best = q; }
    }
    return best && area > r.width * r.height * 0.3 ? best : r;
  };
  const container = (a) => {
    const known = a.closest('ytd-rich-item-renderer, ytd-grid-video-renderer, ytd-reel-item-renderer, ytd-video-renderer, ytm-shorts-lockup-view-model-v2, ytm-shorts-lockup-view-model, [class*="DivItemContainer"], [data-e2e="user-post-item"]');
    if (known) { return known; }
    let el = a;
    for (let i = 0; i < 3; i++) {
      const p = el.parentElement;
      if (!p || p.childElementCount !== 1 || p === document.body) { break; }
      el = p;
    }
    return el;
  };
  const tap = (el, fn) => {
    el.addEventListener('click', (event) => { event.preventDefault(); event.stopPropagation(); fn(); }, true);
    for (const name of ['mousedown', 'pointerdown', 'mouseup', 'pointerup', 'dblclick']) {
      el.addEventListener(name, (event) => { event.stopPropagation(); }, true);
    }
    return el;
  };
  const request = (k, res, again) => {
    M.requests.push({ k: k, res: res, again: again });
    M.marks[k] = Object.assign({}, M.marks[k], { b: 1 });
    M.menu = '';
    M.schedule();
  };
  // v1.59.2 mark Uploaded without a download / undo it / copy the pipeline caption (handled by CMP)
  const act = (k, a) => {
    M.requests.push({ k: k, act: a });
    M.menu = '';
    M.schedule();
  };
  const upButton = (k, status, cls) => {
    const on = status === 'up';
    const b = tap(node('button', cls + ' cmp-upbtn' + (on ? ' on' : ''), svg('upl', on ? '#2850C8' : '#171717'),
      on ? 'Uploaded' : 'Mark uploaded'), () => act(k, on ? 'unup' : 'up'));
    b.title = on ? 'Marked uploaded without a download \u00b7 click to undo' : 'Already uploaded? Mark it Uploaded (no download)';
    return b;
  };
  const capButton = (k, cls) => {
    const b = tap(node('button', cls + ' cmp-capbtn', svg('cap', '#171717')), () => act(k, 'cap'));
    b.title = 'Copy caption (made by your caption pipeline)';
    return b;
  };
  const build = (el, k, mark) => {
    const status = mark.s, date = mark.d;
    while (el.firstChild) { el.removeChild(el.firstChild); }
    el.classList.remove('has-again');
    const show = !!M.opts.marks, hover = !!M.opts.hover;
    if (show && status === 'done') { el.appendChild(node('div', 'cmp-frost', node('b', '', svg('done', '#171717')), node('span', '', 'Done'))); }
    if (show && status) { el.appendChild(node('div', 'cmp-ring')); }
    const badges = node('div', 'cmp-badges');
    if (!show) { /* v1.58.0 Show status marks off: no badges / ring / date / frost */ }
    else if (status === 'new') { badges.appendChild(node('span', 'cmp-pill new', node('i'), 'NEW')); }
    if (show && (status === 'dl' || status === 'done')) { badges.appendChild(node('span', 'cmp-pill dl', svg('check'), 'Downloaded')); }
    if (show && (status === 'up' || status === 'done')) { badges.appendChild(node('span', 'cmp-pill up', svg('up'), 'Uploaded')); }
    if (mark.b) { badges.appendChild(node('span', 'cmp-pill busy', node('i'), 'Downloading\u2026')); }
    const mu = mark.mu || {};
    if (mu.st === 'queued') { badges.appendChild(node('span', 'cmp-pill mq', svg('music', '#fff'), 'In queue #' + (mu.q || 1))); }
    if (mu.st === 'running') { badges.appendChild(node('span', 'cmp-pill mr', svg('music', '#D7FF59'), 'Swapping')); }
    if (mu.st === 'ready') { badges.appendChild(node('span', 'cmp-pill mready', svg('music', '#171717'), 'New music ready')); }
    if (mu.st === 'done') { badges.appendChild(node('span', 'cmp-pill mdone', svg('music', '#171717'), 'New music')); }
    if (mu.st === 'failed') { badges.appendChild(node('span', 'cmp-pill mfail', svg('music', '#B91C1C'), 'Music swap failed')); }
    el.appendChild(badges);
    if (show && date) { el.appendChild(node('div', 'cmp-date', date)); }
    if (mu.st === 'running') {
      const bar = node('div', 'cmp-mprog', node('div', 't', node('span', '', 'Making new music'), node('span', '', (mu.p || 0) + '%')),
        node('div', 'bar', node('i')));
      bar.querySelector('.bar i').style.width = (mu.p || 0) + '%';
      el.appendChild(bar);
    } else if (mu.st === 'ready') {
      el.appendChild(node('div', 'cmp-mready-row',
        tap(node('button', '', 'Play new'), () => act(k, 'play')), tap(node('button', 'p', 'Review'), () => act(k, 'rev'))));
    }
    // v1.65.7 (owner mock_creator_menu.png): the reel menu - three dots on hover, the same menu on right-click
    const more = tap(node('button', 'cmp-hov cmp-morebtn' + ((status === 'dl' || status === 'done' || mark.b) ? '' : ' left'),
      svg('more', '#171717')), () => { const r = more.getBoundingClientRect(); M.openMenu(k, r.right, r.bottom + 4, true); });
    more.title = 'More: download, music swap, copy caption, mark uploaded\u2026';
    el.appendChild(more);
    if (mark.b) { return; }
    if ((status === 'dl' || status === 'done') && !hover) {
      el.appendChild(node('span', 'cmp-hov cmp-grip', svg('move', '#171717')));   // drag still works
    } else if (status === 'dl' || status === 'done') {
      // hover on a downloaded card: "1080p \u25BE" quality chip + lime "Download again" pill + tooltip
      const q = againQ(k);
      el.classList.add('has-again');
      const chip = tap(node('button', 'cmp-q', (QLABEL[q] || q) + ' \u25BE'), () => { M.menu = M.menu === k ? '' : k; M.schedule(); });
      chip.title = 'Quality for this download';
      const again = tap(node('button', 'cmp-again-btn', svg('dls'), 'Download again'), () => request(k, q, true));
      again.title = 'Already downloaded' + (date ? ' ' + date : '') + ' \u00b7 download again?';
      el.appendChild(node('div', 'cmp-hov cmp-again', chip, again));
      el.appendChild(node('span', 'cmp-hov cmp-grip', svg('move', '#171717')));   // v1.57.0 drag the file out
      if (M.menu === k) {
        const menu = node('div', 'cmp-hov cmp-menu');
        for (const value of QUALITIES) {
          const item = tap(node('button', '', QLABEL[value]), () => { M.quality[k] = value; M.menu = ''; M.schedule(); });
          item.dataset.on = value === q ? '1' : '0';
          menu.appendChild(item);
        }
        el.appendChild(menu);
      }
      el.appendChild(node('div', 'cmp-hov cmp-tip', node('span', '', 'Already downloaded'),
        node('span', '', (date ? date + ' \u00b7 ' : '') + 'download again?')));
    } else if (hover) {
      const button = tap(node('button', 'cmp-hov cmp-dlbtn', svg('dl', '#171717')), () => request(k, M.res, false));
      button.title = 'Download with CMP';
      el.appendChild(button);
      el.appendChild(upButton(k, status, 'cmp-hov'));
      el.appendChild(capButton(k, 'cmp-hov'));
    }
  };
  const hit = () => {
    if (M.px < 0) { return ''; }
    for (const k of Object.keys(M.rects)) {
      const r = M.rects[k];
      if (M.px >= r.left && M.px <= r.right && M.py >= r.top && M.py <= r.bottom) { return k; }
    }
    return '';
  };
  const player = (clip) => {
    let best = null, area = 0;
    for (const v of document.querySelectorAll('video')) {
      const r = v.getBoundingClientRect();
      const st = getComputedStyle(v);
      if (st.visibility === 'hidden' || st.display === 'none' || r.width < 120 || r.height < 120) { continue; }
      const w = Math.min(r.right, innerWidth) - Math.max(r.left, 0);
      const h = Math.min(r.bottom, innerHeight) - Math.max(r.top, clip);
      if (w <= 0 || h <= 0) { continue; }
      if (w * h > area) { area = w * h; best = r; }
    }
    if (best) { return best; }
    // no <video> on screen yet (YouTube Shorts shows the reel's thumbnail first): the media box under the centre
    let e = document.elementFromPoint(innerWidth / 2, clip + (innerHeight - clip) / 2);
    while (e && e !== document.body) {
      const r = e.getBoundingClientRect();
      if (r.width >= 200 && r.height >= 300 && r.width < innerWidth * 0.9 && !(M.openBox && M.openBox.contains(e))) { return r; }
      e = e.parentElement;
    }
    return null;
  };
  const buildOpen = (box, k, mark) => {
    while (box.firstChild) { box.removeChild(box.firstChild); }
    const status = mark.s, date = mark.d;
    const row = node('div', 'cmp-row');
    if (status === 'new') { row.appendChild(node('span', 'cmp-pill new', node('i'), 'NEW')); }
    if (status === 'up' || status === 'done') { row.appendChild(node('span', 'cmp-pill up', svg('up'), 'Uploaded')); }
    if (mark.b) {
      row.appendChild(node('span', 'cmp-pill busy', node('i'), 'Downloading\u2026'));
      box.appendChild(row);
      return;
    }
    if (status === 'dl' || status === 'done') {
      const q = againQ(k);
      row.appendChild(node('span', 'cmp-pill dl', svg('check'), 'Downloaded'));
      row.appendChild(node('span', 'cmp-grip', svg('move', '#171717')));   // v1.57.0 drag the file out
      const chip = tap(node('button', 'cmp-q', (QLABEL[q] || q) + ' \u25BE'), () => { M.menu = M.menu === k ? '' : k; M.schedule(); });
      chip.title = 'Quality for this download';
      const again = tap(node('button', 'cmp-again-btn', svg('dls'), 'Download again'), () => request(k, q, true));
      row.append(chip, again);           // its tooltip is the 'Already downloaded <date>' card below (no native title)
      box.appendChild(row);
      if (M.menu === k) {
        const menu = node('div', 'cmp-menu');
        for (const value of QUALITIES) {
          const item = tap(node('button', '', QLABEL[value]), () => { M.quality[k] = value; M.menu = ''; M.schedule(); });
          item.dataset.on = value === q ? '1' : '0';
          menu.appendChild(item);
        }
        box.appendChild(menu);
      }
      box.appendChild(node('div', 'cmp-tip', node('span', '', 'Already downloaded' + (date ? ' ' + date : '')),
        node('span', '', 'download again?')));
      return;
    }
    const button = tap(node('button', 'cmp-dlbtn', svg('dl', '#171717')), () => request(k, M.res, false));
    button.title = 'Download this video with CMP';
    row.appendChild(capButton(k, ''));
    row.appendChild(upButton(k, mark.s, ''));
    row.appendChild(button);
    box.appendChild(row);
  };
  const CONTROL = 'a[href],button,input,textarea,select,[role="button"],[role="link"],[role="slider"],[contenteditable="true"]';
  const control = (el) => {
    // a small clickable thing (a link / button / field, or anything with a pointer cursor such as TikTok's "..."
    // div); the big player surface itself (click = pause) does not count
    for (let e = el, i = 0; e && e !== document.body && i < 4; e = e.parentElement, i++) {
      const r = e.getBoundingClientRect();
      if (r.width > 220 || r.height > 140) { return false; }
      if (e.matches(CONTROL) || getComputedStyle(e).cursor === 'pointer') { return true; }
    }
    return false;
  };
  const freeAt = (x, y, w, h) => {
    for (const [px, py] of [[x + 2, y + 2], [x + w - 2, y + 2], [x + w / 2, y + h / 2], [x + 2, y + h - 2], [x + w - 2, y + h - 2]]) {
      for (const el of document.elementsFromPoint(px, py)) {
        if (M.openBox && M.openBox.contains(el)) { continue; }
        if (control(el)) { return false; }            // a platform button / link / field under the control
        break;
      }
    }
    return true;
  };
  M.renderOpen = (clip) => {
    let box = document.getElementById('cmp-open');
    if (!box) { box = M.openBox = document.createElement('div'); box.id = 'cmp-open'; document.body.appendChild(box); }
    const k = M.openHref === location.href ? M.openKey : '';
    const mark = k && M.opts.ctl ? M.marks[k] : null;      // v1.58.0 "Show control on opened video" off: none
    if (!mark) { box.style.display = 'none'; return; }
    const sig = [k, mark.s || '', mark.d || '', mark.b ? 1 : 0, againQ(k), M.menu === k ? 1 : 0].join('|');
    if (box.dataset.sig !== sig) { box.dataset.sig = sig; buildOpen(box, k, mark); }
    const r = player(clip);
    box.style.display = 'flex';
    const width = box.offsetWidth || 40, height = (box.firstChild && box.firstChild.offsetHeight) || 34;
    // spots in order: inside the player's top-right corner (stepping down past the platform's own top controls),
    // then just outside that corner, else the page's top-right; the first one over no platform control wins
    const spots = [];
    if (r) {
      const edge = Math.min(r.right, innerWidth), top0 = Math.max(clip, r.top);
      for (let dy = 12; dy < Math.min(r.height - height, 300); dy += 44) { spots.push([edge - 12 - width, top0 + dy]); }
      spots.push([edge + 12, top0 + 4]);
    }
    spots.push([innerWidth - 24 - width, clip + 12]);
    const ok = ([x, y]) => x >= 4 && x + width <= innerWidth - 4 && y + height <= innerHeight && freeAt(x, y, width, height);
    const spot = spots.find(ok) || spots[spots.length - 1];
    box.style.top = spot[1] + 'px';
    box.style.right = (innerWidth - spot[0] - width) + 'px';
  };
  M.render = () => {
    M.raf = 0;
    if (!M.install()) { return; }
    if (M.viewing()) {
      // v1.56.2 (owner): a video is open - no grid frames / dates / hover buttons / count bar over it; one control
      // for THAT video (its own status + download) sits at the player's top-right corner instead.
      const clip = topClip();
      M.layer.style.display = 'none';
      M.bar.style.display = 'none';
      M.hover = '';
      M.rects = {};
      M.renderOpen(clip);
      M.wasViewing = true;
      return;
    }
    if (M.wasViewing) {
      // the player just closed: the platform brings the grid back over the next moments (TikTok / Instagram modal
      // close changes only styles, which the MutationObserver does not see) - draw the marks again as it settles
      M.wasViewing = false;
      for (const ms of [200, 600, 1500, 3000]) { setTimeout(M.schedule, ms); }
    }
    M.layer.style.display = '';
    const openBox = document.getElementById('cmp-open');
    if (openBox) { openBox.style.display = 'none'; }
    const best = {};
    const all = {};
    for (const a of document.querySelectorAll('a[href]')) {
      const k = M.keyOf[a.href];
      if (!k) { continue; }
      if (!M.marks[k]) { continue; }
      (all[k] = all[k] || []).push(a);
    }
    const n = { new: 0, dl: 0, up: 0 };
    M.rects = {};
    for (const k of Object.keys(all)) {
      const s = M.marks[k].s || '';
      if (s === 'new') { n.new++; }
      if (s === 'dl' || s === 'done') { n.dl++; }
      if (s === 'up' || s === 'done') { n.up++; }
      const hideIt = M.hide && M.opts.marks && s === 'done';
      for (const a of all[k]) {
        const c = container(a);
        if (hideIt) {
          if (c.dataset.cmpHidden !== '1') { c.dataset.cmpHidden = '1'; c.style.setProperty('display', 'none', 'important'); }
        } else if (c.dataset.cmpHidden === '1') {
          delete c.dataset.cmpHidden; c.style.removeProperty('display');
        }
      }
      if (hideIt) { continue; }
      let pick = null, area = 0;
      for (const a of all[k]) {
        const r = thumbRect(a);
        // v1.56.2 the same video twice on a page (Facebook "Latest Videos" + the Videos grid): the copy on screen wins
        const seen = Math.max(0, Math.min(r.right, innerWidth) - Math.max(r.left, 0)) *
          Math.max(0, Math.min(r.bottom, innerHeight) - Math.max(r.top, 0));
        const s2 = seen > 0 ? 1e9 + seen : r.width * r.height;
        if (s2 > area) { area = s2; pick = r; }
      }
      if (pick && pick.width >= 60 && pick.height >= 60) { best[k] = pick; }
    }
    for (const el of document.querySelectorAll('[data-cmp-hidden="1"]')) {
      if (!M.hide || !M.opts.marks) { delete el.dataset.cmpHidden; el.style.removeProperty('display'); }
    }
    const clip = topClip();
    M.layer.style.top = clip + 'px';
    for (const k of Object.keys(M.els)) {
      if (!best[k]) { M.els[k].remove(); delete M.els[k]; }
    }
    for (const k of Object.keys(best)) {
      const r = best[k];
      if (r.bottom < clip || r.top > innerHeight || r.right < 0 || r.left > innerWidth) {
        if (M.els[k]) { M.els[k].style.display = 'none'; }
        continue;
      }
      const mark = M.marks[k];
      let el = M.els[k];
      const mu = mark.mu || {};
      const sig = [mark.s, mark.d || '', mark.b ? 1 : 0, againQ(k), M.menu === k ? 1 : 0, optSig(), mu.st || '', mu.p || 0,
        mu.q || 0].join('|');
      if (!el) { el = M.els[k] = document.createElement('div'); el.className = 'cmp-mk'; M.layer.appendChild(el); }
      if (el.dataset.sig !== sig) { el.dataset.sig = sig; build(el, k, mark); el.style.setProperty('--c', C[mark.s] || '#A3A3A3'); }
      M.rects[k] = { left: r.left, right: r.right, top: Math.max(r.top, clip), bottom: r.bottom };
      el.classList.toggle('tipdown', r.top - clip < 46);
      el.style.display = 'block';
      el.style.left = r.left + 'px'; el.style.top = (r.top - clip) + 'px';
      el.style.width = r.width + 'px'; el.style.height = r.height + 'px';
    }
    const over = M.hold && M.els[M.hold] ? M.hold : hit();   // v1.57.0 the mouse is on CMP's drag grip
    if (over !== M.hover) { M.hover = over; if (M.menu && M.menu !== over) { M.menu = ''; M.schedule(); } }
    for (const k of Object.keys(M.els)) {
      M.els[k].classList.toggle('hov', k === M.hover);
      M.els[k].classList.toggle('cmp-flash', (k === M.flashKey || (M.flashKeys || []).indexOf(k) >= 0) &&
        Date.now() < (M.flashUntil || 0));
    }
    const total = Object.keys(all).filter((k) => M.marks[k].s).length;
    M.bar.style.display = total && M.opts.marks ? 'flex' : 'none';
    M.bar.style.top = (clip + 10) + 'px';
    const em = M.bar.querySelectorAll('em');
    const put = (el, text) => { if (el.textContent !== String(text)) { el.textContent = String(text); } };
    put(em[0], n.new); put(em[1], n.dl); put(em[2], n.up);
    const music = M.bar.querySelector('.cmp-c.music');
    if (music) { music.style.display = M.opts.mq ? 'inline-flex' : 'none'; put(music.querySelector('b'), 'Music: ' + (M.opts.mq || '')); }
    const button = M.bar.querySelector('button.cmp-hide');
    button.dataset.on = M.hide ? '1' : '0';
    put(button.querySelector('i'), M.hide ? '\u2713' : '\u2014');
    M.counts = n;
  };
  // v1.60.2 "Last uploaded": the newest Uploaded / Done video on the page (by upload time, else the lowest one on
  // the page); older posts load as the page scrolls, so when none is loaded yet the page scrolls down and looks again
  M.jumpLast = (tries) => {
    // v1.60.3 (owner): CMP knows the creator's newest upload (opts.lastUp, from the library) - keep loading older
    // posts until exactly that video is on the page, then go to it
    const target = (M.opts && M.opts.lastUp) || '';
    if (target) {
      const id = target.split(':').slice(1).join(':');
      let hit = null;
      for (const a of document.querySelectorAll('a[href]')) {
        if (M.keyOf[a.href] === target || (id && a.href.indexOf('/' + id) >= 0)) { hit = a; break; }
      }
      if (!hit) {
        // v1.60.5 (owner: 10-15+ scrolls was too slow) fast jump: jump straight to the end of the page the moment
        // Instagram adds the next posts (checked every 250 ms), nudge it when loading stalls, stop when the video
        // shows up, the feed ends (no growth for 10 s) or the owner presses the button again
        if (tries === 0 && M.finding) { M.finding = false; M.note('Stopped looking'); return; }
        if (tries === 0) { M.finding = true; M.findStart = Date.now(); M.grewAt = Date.now(); M.lastH = 0; }
        if (!M.finding) { return; }
        const height = document.documentElement.scrollHeight;
        if (height !== M.lastH) { M.lastH = height; M.grewAt = Date.now(); }
        const idle = Date.now() - M.grewAt;
        if (idle > 10000 || Date.now() - M.findStart > 600000) {
          M.finding = false;
          M.note(idle > 10000 ? 'Reached the end of the page - your last uploaded video is not on it' :
            'Could not reach your last uploaded video yet - press again to keep looking');
          return;
        }
        if (idle > 1500 && idle % 2000 < 260) { scrollBy(0, -600); }        // stalled: nudge Instagram's loader
        else { scrollTo(0, height); }
        const posts = Object.keys(M.keyOf || {}).length;
        if (tries % 4 === 0) {
          M.note('Finding your last uploaded video\u2026 ' + (posts ? posts + ' posts loaded' : 'loading') +
            ' (press again to stop)');
        }
        setTimeout(() => M.jumpLast(tries + 1), 250);
        return;
      }
      M.finding = false;
      if (M.hide && M.marks[target] && M.marks[target].s === 'done') { M.hide = false; M.hideUser = true; }
      const box = container(hit);
      if (box && box.dataset.cmpHidden === '1') { delete box.dataset.cmpHidden; box.style.removeProperty('display'); }
      (box || hit).scrollIntoView({ behavior: 'smooth', block: 'center' });
      M.flashKey = target; M.flashKeys = []; M.flashUntil = Date.now() + 4000;
      for (const ms of [0, 400, 900, 1500, 4100]) { setTimeout(M.schedule, ms); }
      const dd = M.marks[target] && M.marks[target].d;
      M.note('Jumped to your last uploaded video' + (dd ? ' \u00b7 ' + dd : ''));
      return;
    }
    let bestK = '', bestT = '', bestA = null, bestY = -1;
    for (const a of document.querySelectorAll('a[href]')) {
      const k = M.keyOf[a.href];
      const m = k ? M.marks[k] : null;
      if (!m || (m.s !== 'up' && m.s !== 'done')) { continue; }
      const t = m.t || '';
      const y = a.getBoundingClientRect().top + scrollY;
      if (t > bestT || (t === bestT && y > bestY)) { bestK = k; bestT = t; bestA = a; bestY = y; }
    }
    if (!bestA) {
      if (tries < 10) {
        if (!tries) { M.note('Looking for your last uploaded video\u2026'); }
        scrollTo({ top: document.documentElement.scrollHeight, behavior: 'smooth' });
        setTimeout(() => M.jumpLast(tries + 1), 1200);
      } else { M.note('No uploaded video on this page yet'); }
      return;
    }
    if (M.hide && M.marks[bestK].s === 'done') { M.hide = false; M.hideUser = true; }   // it must be visible
    const c = container(bestA);
    if (c && c.dataset.cmpHidden === '1') { delete c.dataset.cmpHidden; c.style.removeProperty('display'); }
    (c || bestA).scrollIntoView({ behavior: 'smooth', block: 'center' });
    M.flashKey = bestK; M.flashKeys = []; M.flashUntil = Date.now() + 4000;
    for (const ms of [0, 400, 900, 1500, 4100]) { setTimeout(M.schedule, ms); }
    const d = M.marks[bestK].d;
    M.note('Jumped to your last uploaded video' + (d ? ' \u00b7 ' + d : ''));
  };
  // v1.60.4 (owner) Creator Details "Show new": scroll to the NEW videos (topmost first) and flash all of them
  M.jumpNew = (tries) => {
    const keys = Object.keys(M.marks).filter((k) => M.marks[k].s === 'new');
    let first = null, firstY = Infinity;
    const seen = [];
    for (const a of document.querySelectorAll('a[href]')) {
      const k = M.keyOf[a.href];
      if (!k || keys.indexOf(k) < 0) { continue; }
      if (seen.indexOf(k) < 0) { seen.push(k); }
      const y = a.getBoundingClientRect().top + scrollY;
      if (y < firstY) { firstY = y; first = a; }
    }
    if (!first) {
      if (tries < 6) { setTimeout(() => M.jumpNew(tries + 1), 1000); return; }
      M.note('No new videos on this page right now');
      return;
    }
    const c = container(first);
    (c || first).scrollIntoView({ behavior: 'smooth', block: 'center' });
    M.flashKeys = seen; M.flashKey = ''; M.flashUntil = Date.now() + 5000;
    for (const ms of [0, 400, 900, 1500, 5100]) { setTimeout(M.schedule, ms); }
    M.note(seen.length + ' new video' + (seen.length === 1 ? '' : 's') + ' highlighted');
  };
  // ---------------------------------------------------------------- v1.65.7 reel menu (hover dots / right-click)
  const PLAT = () => /tiktok\./.test(location.host) ? 'TikTok' : /youtube\./.test(location.host) ? 'YouTube' :
    /facebook\./.test(location.host) ? 'Facebook' : 'Instagram';
  M.closeMenu = () => { const m = document.getElementById('cmp-cmenu'); if (m) { m.style.display = 'none'; } M.menuKey = ''; };
  M.openMenu = (k, x, y, alignRight) => {
    const mark = M.marks[k] || {};
    const mu = mark.mu || {};
    let box = document.getElementById('cmp-cmenu');
    if (!box) {
      box = document.createElement('div'); box.id = 'cmp-cmenu'; document.body.appendChild(box);
      for (const name of ['mousedown', 'pointerdown', 'click', 'contextmenu', 'mouseup']) {
        box.addEventListener(name, (event) => { event.stopPropagation(); if (name === 'contextmenu') { event.preventDefault(); } }, true);
      }
    }
    while (box.firstChild) { box.removeChild(box.firstChild); }
    const s = mark.s || '', down = s === 'dl' || s === 'done', busy = mu.st === 'queued' || mu.st === 'running';
    const item = (icon, label, a, enabled) => {
      const b = node('button', '', svg(icon, '#171717'), label);
      b.type = 'button';
      if (enabled === false) { b.disabled = true; b.setAttribute('disabled', ''); }
      else { b.addEventListener('click', (event) => { event.preventDefault(); event.stopPropagation(); M.closeMenu(); a(); }, true); }
      return b;
    };
    const group = (title) => box.appendChild(node('div', 'gt', title));
    const href = (Object.keys(M.keyOf).find((h) => M.keyOf[h] === k)) || '';
    const id = k.split(':').slice(1).join(':');
    box.appendChild(node('div', 'hd', svg('music', '#55554E'), (PLAT() + ' video ' + id).slice(0, 40) + (mark.d ? ' \u00b7 ' + mark.d : '')));
    group('DOWNLOAD');
    box.appendChild(item('dls', down ? 'Download again' : 'Download', () => request(k, down ? againQ(k) : M.res, down), !mark.b));
    box.appendChild(item('music', down ? 'Swap music' : 'Download + swap music', () => act(k, down ? 'ms' : 'dlms'), !mark.b && !busy));
    if (down) { box.appendChild(item('dls', 'Download again + swap music', () => act(k, 'dlms'), !mark.b && !busy)); }
    box.appendChild(item('play', 'Play in CMP', () => act(k, 'play'), down));
    group('MUSIC');
    if (busy) { box.appendChild(item('x', mu.st === 'running' ? 'Cancel music swap (' + (mu.p || 0) + '%)' : 'Cancel music swap', () => act(k, 'msx'))); }
    box.appendChild(item('eye', 'Review new music', () => act(k, 'rev'), mu.st === 'ready' || mu.st === 'done'));
    box.appendChild(item('undo', 'Restore original music', () => act(k, 'rest'), !!mu.o && !busy));
    group('UPLOAD');
    box.appendChild(item('cap', 'Copy caption', () => act(k, 'cap')));
    box.appendChild(item('link', 'Copy link', () => act(k, 'link')));
    const up = s === 'up' || s === 'done';
    box.appendChild(item('upl', up ? 'Mark as not uploaded' : 'Mark as uploaded', () => act(k, up ? 'unup' : 'up')));
    box.appendChild(item('check', 'Mark as not new', () => act(k, 'notnew'), s === 'new'));
    group('GO TO');
    box.appendChild(item('grid', 'Open in Video Manager', () => act(k, 'vm'), !!mark.l));
    box.appendChild(item('ext', 'Open on ' + PLAT(), () => { if (href) { location.href = href; } }, !!href));
    box.appendChild(node('div', 'ft', 'Right-click any reel for this menu'));
    box.style.display = 'flex';
    const w = box.offsetWidth, h = box.offsetHeight;
    let left = alignRight ? x - w : x, top = y;
    if (left + w > innerWidth - 6) { left = innerWidth - 6 - w; }
    if (top + h > innerHeight - 6) { top = Math.max(6, innerHeight - 6 - h); }
    box.style.left = Math.max(6, left) + 'px'; box.style.top = top + 'px';
    M.menuKey = k;
  };
  M.ctx = (event) => {
    if (M.viewing()) { return; }
    const box = document.getElementById('cmp-cmenu');
    if (box && box.contains(event.target)) { return; }
    M.px = event.clientX; M.py = event.clientY;
    const k = hit();
    if (!k) { M.closeMenu(); return; }
    event.preventDefault(); event.stopPropagation();
    M.openMenu(k, event.clientX, event.clientY, false);
  };
  M.away = (event) => {
    const box = document.getElementById('cmp-cmenu');
    if (box && box.style.display !== 'none' && !box.contains(event.target)) { M.closeMenu(); }
  };
  M.key = (event) => { if (event.key === 'Escape') { M.closeMenu(); } };
  addEventListener('contextmenu', M.ctx, true);
  addEventListener('mousedown', M.away, true);
  addEventListener('keydown', M.key, true);
  M.remove = () => {
    for (const el of document.querySelectorAll('[data-cmp-hidden="1"]')) { delete el.dataset.cmpHidden; el.style.removeProperty('display'); }
    for (const id of ['cmp-marks-layer', 'cmp-marks-bar', 'cmp-marks-style', 'cmp-open', 'cmp-cmenu', 'cmp-note']) { const el = document.getElementById(id); if (el) { el.remove(); } }
    removeEventListener('contextmenu', M.ctx, true);
    removeEventListener('mousedown', M.away, true);
    removeEventListener('keydown', M.key, true);
    removeEventListener('popstate', M.schedule);
    if (M.observer) { M.observer.disconnect(); }
    removeEventListener('scroll', M.schedule, true);
    removeEventListener('resize', M.schedule);
    removeEventListener('mousemove', M.move, true);
    document.documentElement.removeEventListener('mouseleave', M.leave);
    delete window.__cmpMarks;
  };
  addEventListener('scroll', M.schedule, { capture: true, passive: true });
  M.move = (event) => {
    M.px = event.clientX; M.py = event.clientY;
    const k = hit();
    if (k !== M.hover) { M.schedule(); }
  };
  M.leave = () => { if (M.hold) { return; } M.px = -1; M.py = -1; M.schedule(); };
  addEventListener('mousemove', M.move, { capture: true, passive: true });
  document.documentElement.addEventListener('mouseleave', M.leave);
  addEventListener('resize', M.schedule, { passive: true });
  addEventListener('popstate', M.schedule);   // v1.56.2 a modal opened / closed by the platform's own router
  const ours = (record) => (M.layer && M.layer.contains(record.target)) || (M.bar && M.bar.contains(record.target)) ||
    (M.openBox && M.openBox.contains(record.target));
  M.observer = new MutationObserver((records) => {
    if (M.scanTimer || records.every(ours)) { return; }
    M.scanTimer = setTimeout(() => { M.scanTimer = 0; M.schedule(); }, 250);
  });
  M.observer.observe(document.documentElement, { childList: true, subtree: true });
  M.install();
  M.schedule();
  return 'installed';
})()
"""
