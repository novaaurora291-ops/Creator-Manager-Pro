"""Cookie sessions for Instagram, TikTok, YouTube and Facebook (Settings > Platform Accounts).

Per platform this module
- parses the user's own cookies (JSON export, Netscape TXT, or "a=b; c=d"), keeping only that platform's domains,
- checks the required login cookies (missing -> "Invalid Cookies"),
- stores them encrypted with Windows DPAPI in the app settings (memory-only off Windows),
- runs a real session check with plain HTTPS requests and maps the server's answer to a status,
- remembers the last status, verified username and test time (never the cookie values) in the settings.

Cookie values are secrets: they are never logged, printed, shown, or written anywhere unencrypted.
Instagram cookies are stored through `instagram_auth` so Instagram Auto Import keeps sharing the same session.
The network checks are blocking - run them off the GUI thread (see PlatformAccountCard's worker thread).
"""

import hashlib
import json
import re
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from datetime import datetime
from typing import Callable

from app import gemini_config

PLATFORM_NAMES = {"instagram": "Instagram", "tiktok": "TikTok", "youtube": "YouTube", "facebook": "Facebook"}
PLATFORM_KEYS = tuple(PLATFORM_NAMES)

# Cookies from other domains in a full-browser export are dropped.
DOMAINS = {
    "instagram": ("instagram.com", "instagr.am"),
    "tiktok": ("tiktok.com",),
    "youtube": ("youtube.com", "google.com"),
    "facebook": ("facebook.com",),
}

# Each inner tuple is "at least one of these names"; every group must be present.
REQUIRED = {
    "instagram": (("sessionid",),),
    "tiktok": (("sessionid", "sessionid_ss", "sid_tt"),),
    "youtube": (("SID", "__Secure-1PSID", "__Secure-3PSID"),),
    "facebook": (("c_user",), ("xs",)),
}

MAX_COOKIE_BYTES = 5 * 1024 * 1024
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/131.0.0.0 Safari/537.36"
)
INSTAGRAM_APP_ID = "936619743392459"  # public id of the instagram.com web client

# ---------------------------------------------------------------- statuses
ALIVE = "alive"
EXPIRED = "expired"
INVALID = "invalid"
VERIFICATION = "verification"
NOT_CONNECTED = "not_connected"
TESTING = "testing"
UNREACHABLE = "unreachable"  # network error / timeout / 429 / 5xx: never treated as expired
SAVED = "saved"  # cookies saved, not tested yet

STATUS_LABELS = {
    ALIVE: "Connected",
    EXPIRED: "Expired",
    INVALID: "Invalid Cookies",
    VERIFICATION: "Verification Required",
    NOT_CONNECTED: "Not Connected",
    TESTING: "Testing…",
    SAVED: "Not Tested",
}
STORED_STATUSES = (ALIVE, EXPIRED, INVALID, VERIFICATION, NOT_CONNECTED)

_memory_cookies: dict[str, list[dict]] = {}  # non-Windows fallback, never persisted


class CookieParseError(ValueError):
    """The input could not be read as cookies, or required login cookies are missing."""


@dataclass
class CheckResult:
    status: str
    message: str = ""
    username: str = ""
    checked_at: str = ""  # ISO "YYYY-MM-DDTHH:MM:SS" local time

    @property
    def label(self) -> str:
        return STATUS_LABELS.get(self.status, "Couldn't reach")


@dataclass
class HttpResponse:
    status: int
    url: str
    location: str = ""
    body: str = ""


class NetworkError(OSError):
    pass


Fetch = Callable[..., HttpResponse]


# ---------------------------------------------------------------- parsing
def _allowed(platform: str, domain: str) -> bool:
    host = domain.lower().strip().lstrip(".")
    if not host:
        return True  # "a=b; c=d" header text has no domain: it belongs to the platform being edited
    return any(host == allowed or host.endswith("." + allowed) for allowed in DOMAINS[platform])


def _parse_entries(raw: str) -> list[dict]:
    if len(raw.encode("utf-8")) > MAX_COOKIE_BYTES:
        raise CookieParseError("Cookie input is larger than 5 MB.")
    raw = raw.strip().lstrip("\ufeff")
    if not raw:
        raise CookieParseError("Paste cookies or choose your cookie export file first.")
    if raw.startswith(("[", "{")):
        try:
            payload = json.loads(raw)
        except json.JSONDecodeError as error:
            raise CookieParseError("Invalid JSON cookie export.") from error
        if isinstance(payload, dict):
            payload = payload.get("cookies")
        if not isinstance(payload, list):
            raise CookieParseError("Expected a cookie JSON array or an object containing a cookies array.")
        return [
            {"name": entry.get("name"), "value": entry.get("value"), "domain": entry.get("domain") or entry.get("host") or ""}
            for entry in payload
            if isinstance(entry, dict)
        ]
    if raw.lower().startswith("cookie:"):
        raw = raw[7:].strip()
    if "\n" not in raw and "\t" not in raw and "=" in raw:
        return [
            {"name": part.split("=", 1)[0].strip(), "value": part.split("=", 1)[1].strip(), "domain": ""}
            for part in raw.split(";")
            if "=" in part and part.split("=", 1)[0].strip()
        ]
    entries = []
    for line in raw.splitlines():
        line = line.strip()
        if line.startswith("#HttpOnly_"):
            line = line[len("#HttpOnly_"):]
        elif not line or line.startswith("#"):
            continue
        cells = line.split("\t", 6)
        if len(cells) == 7 and cells[5]:
            entries.append({"domain": cells[0], "name": cells[5], "value": cells[6]})
    if not entries:
        raise CookieParseError("No usable cookies were found (expected JSON, Netscape TXT, or name=value; pairs).")
    return entries


def detect_format(raw: str, allow_header: bool = True) -> str:
    """'json' (cookie array / EditThisCookie / {"cookies": [...]}), 'netscape' (cookies.txt) or 'header' (a=b; c=d).

    Raises CookieParseError when the text is none of these (or has no cookie entries). Values are not checked here;
    `parse_cookies` checks the platform's required login cookies.
    """
    entries = _parse_entries(raw)
    text = raw.strip().lstrip("\ufeff")
    if text.startswith(("[", "{")):
        if not any(entry.get("name") for entry in entries):
            raise CookieParseError("The JSON file has no cookie entries (expected objects with name and value).")
        return "json"
    if any(entry.get("domain") for entry in entries) and "\t" in text:
        return "netscape"
    if not allow_header:
        raise CookieParseError("Unsupported cookie file: use a JSON cookie export or a Netscape cookies.txt file.")
    return "header"


def missing_required(platform: str, names) -> list[str]:
    """Readable list of the required cookie groups that are missing (empty when all are present)."""
    names = set(names)
    return [" / ".join(group) for group in REQUIRED[platform] if not names.intersection(group)]


def parse_cookies(platform: str, raw: str) -> list[dict]:
    """[{name, value, domain}] for one platform. Raises CookieParseError when unreadable or incomplete."""
    if platform not in DOMAINS:
        raise ValueError(f"Unknown platform: {platform}")
    found: dict[tuple[str, str], dict] = {}
    for entry in _parse_entries(raw):
        name = str(entry.get("name") or "").strip()
        value = "" if entry.get("value") is None else str(entry.get("value")).strip()
        domain = str(entry.get("domain") or "").strip()
        if not name or not value or not _allowed(platform, domain):
            continue
        if any(character in name + value for character in ("\r", "\n", "\x00")):
            continue
        found[(name, domain.lower().lstrip("."))] = {"name": name, "value": value, "domain": domain}
    cookies = list(found.values())
    if not cookies:
        raise CookieParseError(f"No {PLATFORM_NAMES[platform]} cookies were found in this input.")
    missing = missing_required(platform, (cookie["name"] for cookie in cookies))
    if missing:
        raise CookieParseError(
            f"Missing required {PLATFORM_NAMES[platform]} login cookie: {', '.join(missing)}. "
            f"Sign in to {PLATFORM_NAMES[platform]} in your browser, then export the cookies again."
        )
    return cookies


def mask_value(value: str) -> str:
    """Never more than the last 4 characters; short values are fully hidden."""
    value = str(value or "")
    return "••••••" + value[-4:] if len(value) >= 12 else "••••••"


def masked_summary(cookies: list[dict], limit: int = 4) -> str:
    """Names and count only, e.g. '13 cookies saved: sessionid, csrftoken, ds_user_id +10'. No values."""
    names = []
    for cookie in cookies:
        name = str(cookie.get("name") or "")
        if name and name not in names:
            names.append(name)
    if not names:
        return "No cookies saved"
    priority = sorted(names, key=lambda n: (0 if any(n in group for groups in REQUIRED.values() for group in groups) else 1))
    shown = ", ".join(priority[:limit])
    extra = len(names) - limit
    return f"{len(cookies)} cookie{'s' if len(cookies) != 1 else ''} saved: {shown}{f' +{extra}' if extra > 0 else ''}"


# ---------------------------------------------------------------- storage
def _key(platform: str, field: str) -> str:
    return f"platform_sessions/{platform}/{field}"


def save_cookies(platform: str, raw: str) -> list[dict]:
    """Validate + store encrypted. Raises CookieParseError (nothing stored) when invalid. Returns the cookies."""
    cookies = parse_cookies(platform, raw)
    if platform == "instagram":
        from app.services import instagram_auth

        instagram_auth.save_cookies(raw)  # shared with Instagram Auto Import (same DPAPI key as before)
    elif gemini_config.can_persist_key():
        settings = gemini_config._settings()
        settings.setValue(_key(platform, "cookies_dpapi"), gemini_config.protect_text(json.dumps(cookies)))
        settings.sync()
        _memory_cookies.pop(platform, None)
    else:
        _memory_cookies[platform] = cookies
    settings = gemini_config._settings()
    settings.setValue(_key(platform, "saved_at"), _now())
    for field in ("status", "username", "checked_at", "message", "attempt_at", "attempt_message"):
        settings.remove(_key(platform, field))
    settings.sync()
    return cookies


def load_cookies(platform: str) -> list[dict]:
    if platform == "instagram":
        from app.services import instagram_auth

        return instagram_auth.load_cookies()
    if _memory_cookies.get(platform):
        return list(_memory_cookies[platform])
    stored = gemini_config._settings().value(_key(platform, "cookies_dpapi"), "", type=str)
    text = gemini_config.unprotect_text(stored)
    try:
        cookies = json.loads(text) if text else []
    except ValueError:
        return []
    return [cookie for cookie in cookies if isinstance(cookie, dict) and cookie.get("name") and cookie.get("value")]


def has_cookies(platform: str) -> bool:
    return bool(load_cookies(platform))


def clear_cookies(platform: str) -> None:
    if platform == "instagram":
        from app.services import instagram_auth

        instagram_auth.clear()
    _memory_cookies.pop(platform, None)
    settings = gemini_config._settings()
    for field in ("cookies_dpapi", "saved_at", "status", "username", "checked_at", "message", "attempt_at",
                  "attempt_message"):
        settings.remove(_key(platform, field))
    settings.sync()


def saved_at(platform: str) -> str:
    return gemini_config._settings().value(_key(platform, "saved_at"), "", type=str)


# ---------------------------------------------------------------- status persistence
def _now() -> str:
    return datetime.now().strftime("%Y-%m-%dT%H:%M:%S")


def format_date(iso: str) -> str:
    """'03 Dec 2026' (English month names regardless of locale)."""
    return format_time(iso)[:11]


def format_time(iso: str) -> str:
    """'03 Dec 2026 12:45' (English month names regardless of locale)."""
    try:
        moment = datetime.strptime(iso, "%Y-%m-%dT%H:%M:%S")
    except (TypeError, ValueError):
        return ""
    months = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
    return f"{moment.day:02d} {months[moment.month - 1]} {moment.year} {moment.hour:02d}:{moment.minute:02d}"


def stored_result(platform: str) -> CheckResult:
    """Last known status. No cookies -> Not Connected."""
    settings = gemini_config._settings()
    if not has_cookies(platform):
        return CheckResult(NOT_CONNECTED, f"No {PLATFORM_NAMES[platform]} cookies saved.")
    status = settings.value(_key(platform, "status"), "", type=str)
    if status not in STORED_STATUSES or status == NOT_CONNECTED:
        return CheckResult(SAVED, "Cookies saved — not tested yet. Choose Test.", "", "")
    return CheckResult(
        status,
        settings.value(_key(platform, "message"), "", type=str),
        settings.value(_key(platform, "username"), "", type=str),
        settings.value(_key(platform, "checked_at"), "", type=str),
    )


def last_attempt(platform: str) -> tuple[str, str]:
    """(time, message) of the newest test that couldn't reach the platform, when it is newer than the last real result.

    Persisted so "Couldn't verify connection" survives a restart; the status itself is never changed by it.
    """
    settings = gemini_config._settings()
    at = settings.value(_key(platform, "attempt_at"), "", type=str)
    if not at or at < settings.value(_key(platform, "checked_at"), "", type=str):
        return "", ""
    return at, settings.value(_key(platform, "attempt_message"), "", type=str)


def record_result(platform: str, result: CheckResult) -> CheckResult:
    """Persist a finished check. Unreachable results keep the previous status (never mark Expired)."""
    if result.status == TESTING:
        return result
    settings = gemini_config._settings()
    if result.status == UNREACHABLE:
        settings.setValue(_key(platform, "attempt_at"), result.checked_at or _now())
        settings.setValue(_key(platform, "attempt_message"), result.message)
        settings.sync()
        return result
    settings.remove(_key(platform, "attempt_at"))
    settings.remove(_key(platform, "attempt_message"))
    settings.setValue(_key(platform, "status"), result.status)
    settings.setValue(_key(platform, "message"), result.message)
    settings.setValue(_key(platform, "checked_at"), result.checked_at or _now())
    if result.status == ALIVE and result.username:
        settings.setValue(_key(platform, "username"), result.username)
    elif result.status != ALIVE:
        settings.remove(_key(platform, "username"))
    settings.sync()
    return result


# ---------------------------------------------------------------- HTTP
class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def urllib_fetch(url: str, headers: dict, data: bytes | None = None, timeout: float = 20.0) -> HttpResponse:
    """One request, redirects NOT followed. Raises NetworkError for connection problems/timeouts."""
    opener = urllib.request.build_opener(_NoRedirect)
    request = urllib.request.Request(url, headers=headers, data=data, method="POST" if data is not None else "GET")
    try:
        with opener.open(request, timeout=timeout) as reply:
            body = reply.read(4_000_000).decode("utf-8", "replace")
            return HttpResponse(reply.status, reply.geturl(), reply.headers.get("Location", "") or "", body)
    except urllib.error.HTTPError as error:
        try:
            body = error.read(500_000).decode("utf-8", "replace")
        except OSError:
            body = ""
        return HttpResponse(error.code, url, error.headers.get("Location", "") or "", body)
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as error:
        raise NetworkError(type(error).__name__) from None


def _cookie_header(cookies: list[dict], url: str) -> str:
    host = urllib.request.urlparse(url).hostname or ""
    pairs = {}
    for cookie in cookies:
        domain = str(cookie.get("domain") or "").lower().lstrip(".")
        if domain and not (host == domain or host.endswith("." + domain)):
            continue
        pairs[cookie["name"]] = cookie["value"]
    return "; ".join(f"{name}={value}" for name, value in pairs.items())


NAVIGATE_HEADERS = {
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
    "Sec-Fetch-Site": "none",
    "Sec-Fetch-Mode": "navigate",
    "Sec-Fetch-Dest": "document",
    "Sec-Fetch-User": "?1",
    "Upgrade-Insecure-Requests": "1",
}


def _request(fetch: Fetch, url: str, cookies: list[dict], extra: dict | None = None, data: bytes | None = None,
             max_redirects: int = 4, stop: Callable[[str], bool] | None = None) -> HttpResponse:
    """GET/POST following up to `max_redirects` redirects by hand; stops early when `stop(location)` is True."""
    for _ in range(max_redirects + 1):
        headers = {"User-Agent": USER_AGENT, "Accept-Language": "en-US,en;q=0.9", **(extra or {})}
        cookie = _cookie_header(cookies, url)
        if cookie:
            headers["Cookie"] = cookie
        response = fetch(url, headers, data)
        if response.status not in (301, 302, 303, 307, 308) or not response.location:
            return response
        location = urllib.request.urljoin(url, response.location)
        if stop and stop(location):
            return HttpResponse(response.status, url, location, response.body)
        url, data = location, None
    return response


def _transient(response: HttpResponse) -> bool:
    return response.status == 429 or response.status >= 500 or response.status in (0, 408)


def _unreachable(platform: str, detail: str) -> CheckResult:
    return CheckResult(UNREACHABLE, f"Couldn't reach {PLATFORM_NAMES[platform]} ({detail}) — try again.")


def _json(body: str):
    try:
        return json.loads(body.lstrip(")]}'\n"))
    except ValueError:
        return None


def _decode_js_string(text: str) -> str:
    try:
        return json.loads(f'"{text}"')
    except ValueError:
        return text


# ---------------------------------------------------------------- platform checks
def _instagram_username(cookies: list[dict], headers: dict, fetch: Fetch) -> str:
    user_id = next((c["value"] for c in cookies if c["name"] == "ds_user_id"), "")
    if not user_id.isdigit():
        return ""
    try:
        response = _request(fetch, f"https://www.instagram.com/api/v1/users/{user_id}/info/", cookies, headers,
                            max_redirects=0)
    except NetworkError:
        return ""
    payload = _json(response.body) if response.status == 200 else None
    user = payload.get("user") if isinstance(payload, dict) else None
    return str(user.get("username") or "") if isinstance(user, dict) else ""


def _check_instagram(cookies: list[dict], fetch: Fetch) -> CheckResult:
    csrf = next((c["value"] for c in cookies if c["name"] == "csrftoken"), "")
    headers = {
        "Accept": "*/*",
        "X-IG-App-ID": INSTAGRAM_APP_ID,
        "X-Requested-With": "XMLHttpRequest",
        "Referer": "https://www.instagram.com/accounts/edit/",
        "Sec-Fetch-Site": "same-origin",
        "Sec-Fetch-Mode": "cors",
        "Sec-Fetch-Dest": "empty",
    }
    if csrf:
        headers["X-CSRFToken"] = csrf
    response = _request(fetch, "https://www.instagram.com/api/v1/accounts/edit/web_form_data/", cookies, headers,
                        max_redirects=0)
    location = response.location.lower()
    if "/challenge" in location or "/checkpoint" in location or "/auth_platform" in location:
        return CheckResult(VERIFICATION, "Instagram wants you to confirm it's you. Open Instagram in your browser, "
                                         "complete the check, then export fresh cookies.")
    if "/accounts/login" in location:
        return CheckResult(EXPIRED, "Instagram redirected to the login page — the session is logged out. Export fresh cookies.")
    if _transient(response):
        return _unreachable("instagram", "rate limited" if response.status == 429 else f"server error {response.status}")
    payload = _json(response.body)
    if isinstance(payload, dict):
        message = str(payload.get("message") or "").lower()
        if payload.get("checkpoint_url") or message in ("checkpoint_required", "challenge_required") or "two_factor" in message:
            return CheckResult(VERIFICATION, "Instagram wants you to confirm it's you (checkpoint / 2FA). Complete it in your browser.")
        if message == "login_required" or payload.get("require_login"):
            return CheckResult(EXPIRED, "Instagram says login is required — the session has expired.")
        if "wait a few minutes" in message or payload.get("spam"):
            return _unreachable("instagram", "rate limited")
        form = payload.get("form_data") or payload.get("user") or {}
        username = str(form.get("username") or "") if isinstance(form, dict) else ""
        if response.status == 200 and username:
            return CheckResult(ALIVE, "Instagram accepted the session.", username)
        # Since Dec 2026 web_form_data no longer carries the username; an "ok" answer with form_data still means
        # the session is signed in. The username then comes from the user's own info (best effort).
        if response.status == 200 and isinstance(form, dict) and form and payload.get("status") == "ok":
            return CheckResult(ALIVE, "Instagram accepted the session.", _instagram_username(cookies, headers, fetch))
    if response.status in (401, 403):
        return CheckResult(EXPIRED, "Instagram rejected the session (logged out).")
    return _unreachable("instagram", f"unexpected answer, HTTP {response.status}")


def _check_tiktok(cookies: list[dict], fetch: Fetch) -> CheckResult:
    response = _request(fetch, "https://www.tiktok.com/passport/web/account/info/?aid=1459", cookies,
                        {"Accept": "application/json, text/plain, */*", "Referer": "https://www.tiktok.com/"})
    if _transient(response):
        return _unreachable("tiktok", "rate limited" if response.status == 429 else f"server error {response.status}")
    payload = _json(response.body)
    if not isinstance(payload, dict):
        lowered = response.body.lower()
        if "captcha" in lowered or "verify" in lowered:
            return CheckResult(VERIFICATION, "TikTok asked for a verification (captcha). Open TikTok in your browser, then retry.")
        return _unreachable("tiktok", f"unexpected answer, HTTP {response.status}")
    data = payload.get("data") if isinstance(payload.get("data"), dict) else {}
    if payload.get("message") == "success" and (data.get("username") or data.get("user_id_str") or data.get("user_id")):
        return CheckResult(ALIVE, "TikTok accepted the session.", str(data.get("username") or data.get("screen_name") or ""))
    name = str(data.get("name") or "").lower()
    description = str(data.get("description") or "").lower()
    if "verif" in name or "captcha" in name or "verif" in description:
        return CheckResult(VERIFICATION, "TikTok wants you to verify this login. Complete it in your browser, then retry.")
    if name == "session_expired" or data.get("error_code") in (13, 4, 1105) or "sign in" in description or "log in" in description:
        return CheckResult(EXPIRED, "TikTok says the session expired — sign in again and export fresh cookies.")
    return _unreachable("tiktok", "unexpected answer")


def _youtube_account_menu(cookies: list[dict], fetch: Fetch) -> str:
    """Channel handle or account name of the signed-in YouTube account ('' when unavailable)."""
    sapisid = next((c["value"] for c in cookies if c["name"] in ("SAPISID", "__Secure-3PAPISID", "__Secure-1PAPISID")), "")
    if not sapisid:
        return ""
    stamp = str(int(time.time()))
    digest = hashlib.sha1(f"{stamp} {sapisid} https://www.youtube.com".encode()).hexdigest()
    body = json.dumps({"context": {"client": {"clientName": "WEB", "clientVersion": "2.20251201.01.00", "hl": "en"}}})
    try:
        response = _request(fetch, "https://www.youtube.com/youtubei/v1/account/account_menu?prettyPrint=false", cookies, {
            "Authorization": f"SAPISIDHASH {stamp}_{digest}", "Content-Type": "application/json",
            "Origin": "https://www.youtube.com", "X-Origin": "https://www.youtube.com", "X-Goog-AuthUser": "0",
        }, data=body.encode(), max_redirects=0)
    except NetworkError:
        return ""
    return _youtube_name(response.body)


def _youtube_name(text: str) -> str:
    for pattern in (r'"channelHandle":\{"simpleText":"([^"]+)"', r'"accountName":\{"simpleText":"([^"]+)"'):
        match = re.search(pattern, text)
        if match:
            return _decode_js_string(match.group(1))
    return ""


def _check_youtube(cookies: list[dict], fetch: Fetch) -> CheckResult:
    def stop(location: str) -> bool:
        return "accounts.google.com" in location or "/signin" in location

    response = _request(fetch, "https://www.youtube.com/account", cookies, NAVIGATE_HEADERS, stop=stop)
    location = response.location.lower()
    if location and ("challenge" in location or "speedbump" in location or "confirmidentifier" in location):
        return CheckResult(VERIFICATION, "Google wants you to confirm it's you. Sign in to YouTube in your browser, then export fresh cookies.")
    if location and stop(location):
        return CheckResult(EXPIRED, "YouTube redirected to Google sign-in — the session is logged out. Export fresh cookies.")
    if _transient(response):
        return _unreachable("youtube", "rate limited" if response.status == 429 else f"server error {response.status}")
    if response.status != 200:
        return _unreachable("youtube", f"unexpected answer, HTTP {response.status}")
    body = response.body
    logged_in = re.search(r'"key":"logged_in","value":"(\d)"', body)
    if '"LOGGED_IN":false' in body or (logged_in and logged_in.group(1) == "0"):
        return CheckResult(EXPIRED, "YouTube shows this session as signed out. Export fresh cookies.")
    if '"LOGGED_IN":true' in body or (logged_in and logged_in.group(1) == "1"):
        name = _youtube_name(body) or _youtube_account_menu(cookies, fetch)
        return CheckResult(ALIVE, "YouTube accepted the session.", name)
    return _unreachable("youtube", "unexpected answer")


def _check_facebook(cookies: list[dict], fetch: Fetch) -> CheckResult:
    def stop(location: str) -> bool:
        lowered = location.lower()
        return any(part in lowered for part in ("/login", "/checkpoint", "two_step_verification", "/recover"))

    response = _request(fetch, "https://www.facebook.com/settings", cookies, NAVIGATE_HEADERS, stop=stop)
    location = response.location.lower()
    if location and ("/checkpoint" in location or "two_step_verification" in location):
        return CheckResult(VERIFICATION, "Facebook wants you to confirm it's you (checkpoint / 2FA). Complete it in your browser.")
    if location and ("/login" in location or "/recover" in location):
        return CheckResult(EXPIRED, "Facebook redirected to the login page — the session is logged out. Export fresh cookies.")
    if _transient(response):
        return _unreachable("facebook", "rate limited" if response.status == 429 else f"server error {response.status}")
    if response.status != 200:
        return _unreachable("facebook", f"unexpected answer, HTTP {response.status}")
    body = response.body
    user_id = re.search(r'"USER_ID":"(\d+)"', body)
    if 'id="login_form"' in body or (user_id and user_id.group(1) == "0"):
        return CheckResult(EXPIRED, "Facebook shows the login form — the session is logged out.")
    if user_id:
        name = re.search(r'"NAME":"((?:[^"\\]|\\.)+)"', body)
        return CheckResult(ALIVE, "Facebook accepted the session.", _decode_js_string(name.group(1)) if name else "")
    return _unreachable("facebook", "unexpected answer")


CHECKS = {"instagram": _check_instagram, "tiktok": _check_tiktok, "youtube": _check_youtube, "facebook": _check_facebook}


def check_session(platform: str, cookies: list[dict] | None = None, fetch: Fetch | None = None) -> CheckResult:
    """Real check of the saved (or given) cookies. Never raises for network trouble: returns UNREACHABLE."""
    if cookies is None:
        cookies = load_cookies(platform)
    if not cookies:
        result = CheckResult(NOT_CONNECTED, f"No {PLATFORM_NAMES[platform]} cookies saved.")
    else:
        missing = missing_required(platform, (cookie.get("name") for cookie in cookies))
        if missing:
            result = CheckResult(INVALID, f"Missing required login cookie: {', '.join(missing)}. Export the cookies again.")
        else:
            try:
                result = CHECKS[platform](cookies, fetch or urllib_fetch)
            except NetworkError as error:
                result = _unreachable(platform, f"network: {error}")
    result.checked_at = _now()
    return result


def test_saved(platform: str, fetch: Fetch | None = None) -> CheckResult:
    """Check the saved cookies and persist the outcome (worker-thread entry point)."""
    result = check_session(platform, fetch=fetch)
    if result.status == NOT_CONNECTED:
        return result
    return record_result(platform, result)
