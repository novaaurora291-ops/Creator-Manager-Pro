import json
import sys
from pathlib import Path

from PySide6.QtCore import QDateTime, QLibraryInfo, QObject, QPluginLoader, QSettings, Signal
from PySide6.QtWebView import QWebView


WEBVIEW2_ORGANIZATION = "CreatorManagerPro"
WEBVIEW2_APPLICATION = "NativeWebView2PreviewTest"
MAX_COOKIE_BYTES = 5 * 1024 * 1024


class CookieFormatError(ValueError):
    pass


def _settings() -> QSettings:
    return QSettings("Creator Manager Pro", "Creator Manager Pro")


def find_native_webview2_plugin() -> tuple[bool, str]:
    if sys.platform != "win32":
        return False, "Microsoft Edge WebView2 preview requires Windows 10/11."
    folder = Path(QLibraryInfo.path(QLibraryInfo.LibraryPath.PluginsPath)) / "webview"
    if not folder.is_dir():
        return False, "Qt WebView plugins are missing. Install PySide6 6.11 with Addons."
    for library in folder.glob("*.dll"):
        metadata = QPluginLoader(str(library)).metaData()
        keys = metadata.get("MetaData", {}).get("Keys", [])
        if "webview2" in keys or "native" in keys:
            return True, str(library)
    return False, "The native Qt WebView2 plugin is missing. QWebEngine fallback is disabled."


def _allowed_instagram_domain(domain: str) -> bool:
    host = domain.lower().strip().strip(".")
    return any(host == allowed or host.endswith("." + allowed) for allowed in ("instagram.com", "instagr.am"))


def _parse_cookies(raw: str) -> list[dict]:
    if len(raw.encode("utf-8")) > MAX_COOKIE_BYTES:
        raise CookieFormatError("Cookie input is larger than 5 MB.")
    raw = raw.strip().lstrip("\ufeff")
    if not raw:
        raise CookieFormatError("Paste cookies or choose your cookie export file first.")
    if raw.startswith(("[", "{")):
        try:
            payload = json.loads(raw)
        except json.JSONDecodeError as error:
            raise CookieFormatError("Invalid JSON cookie export.") from error
        if isinstance(payload, dict):
            payload = payload.get("cookies")
        if not isinstance(payload, list):
            raise CookieFormatError("Expected a cookie JSON array or an object containing a cookies array.")
        return [entry for entry in payload if isinstance(entry, dict)]
    if raw.lower().startswith("cookie:"):
        raw = raw[7:].strip()
    if "\n" not in raw and "\t" not in raw and "=" in raw:
        return [
            {
                "name": part.split("=", 1)[0].strip(),
                "value": part.split("=", 1)[1].strip(),
                "domain": "",
            }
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
        raise CookieFormatError("No usable cookies were found.")
    return entries


class InstagramSession(QObject):
    sessionChanged = Signal(str)
    cookiesApplied = Signal()
    cookiesCleared = Signal()

    def __init__(self):
        super().__init__()
        self._browser: QWebView | None = None
        # Cookies imported before the first Play are held in memory only and
        # handed to WebView2 when the browser is created (never logged/saved).
        self._pending_cookies: list[tuple[str, str, str]] = []
        self._pending_clear = False
        self._state = "cookies_imported" if self.cookies_configured else "not_connected"

    @property
    def cookies_configured(self) -> bool:
        return _settings().value("webview2/instagram_cookies_imported", False, type=bool)

    @property
    def state(self) -> str:
        return self._state

    def browser(self) -> QWebView:
        if self._browser is None:
            available, message = find_native_webview2_plugin()
            if not available:
                raise RuntimeError(message)
            self._browser = QWebView()
            # v1.38.2: the Reel preview keeps its iPhone UA per view (the app-wide flag is ignored by some runtimes).
            from app.webview2_mobile import MOBILE_USER_AGENT, apply_user_agent

            apply_user_agent(self._browser, MOBILE_USER_AGENT)
            if self._pending_clear:
                self._browser.deleteAllCookies()
            for domain, name, value in self._pending_cookies:
                self._browser.setCookie(domain, name, value)
            self._pending_cookies.clear()
            self._pending_clear = False
        return self._browser

    @property
    def has_browser(self) -> bool:
        return self._browser is not None

    def set_state(self, state: str) -> None:
        if state != self._state:
            self._state = state
            self.sessionChanged.emit(state)

    def mark_login_verified(self) -> None:
        self.set_state("login_verified")

    def mark_login_required(self) -> None:
        self.set_state("session_expired" if self.cookies_configured else "not_connected")

    def import_cookies(self, raw: str) -> int:
        entries = _parse_cookies(raw)
        browser = self._browser          # do NOT create WebView2 here (hidden HWND)
        count = 0
        for entry in entries:
            domain = str(entry.get("domain") or "instagram.com").strip().lower()
            name = entry.get("name")
            value = entry.get("value")
            if not _allowed_instagram_domain(domain) or not isinstance(name, str) or not name or value is None:
                continue
            value = str(value)
            if any(character in name + value for character in ("\r", "\n", "\x00")):
                continue
            if browser is not None:
                browser.setCookie(domain, name, value)
            else:
                self._pending_cookies.append((domain, name, value))
            count += 1
        if not count:
            raise CookieFormatError("No valid Instagram cookies were found.")
        settings = _settings()
        settings.setValue("webview2/instagram_cookies_imported", True)
        settings.setValue("webview2/instagram_cookies_updated", QDateTime.currentDateTime().toString("dd MMM yyyy"))
        settings.sync()
        self.set_state("cookies_imported")
        self.cookiesApplied.emit()
        return count

    def clear(self) -> None:
        if self._browser is not None:
            self._browser.deleteAllCookies()
        else:
            self._pending_cookies.clear()
            self._pending_clear = True
        settings = _settings()
        settings.remove("webview2/instagram_cookies_imported")
        settings.remove("webview2/instagram_cookies_updated")
        settings.sync()
        self.set_state("not_connected")
        self.cookiesCleared.emit()


_session: InstagramSession | None = None


def instagram_session() -> InstagramSession:
    global _session
    if _session is None:
        _session = InstagramSession()
    return _session


def instagram_cookies_configured() -> bool:
    return instagram_session().cookies_configured


def instagram_cookies_updated() -> str:
    return _settings().value("webview2/instagram_cookies_updated", "", type=str)


def save_instagram_cookies(text: str, _cookie_format: str = "json") -> int:
    return instagram_session().import_cookies(text)


def clear_instagram_cookies() -> None:
    instagram_session().clear()
