"""v1.55.0 video status marks in the in-app creator browser (Qt side of ``app.services.video_marks``).

``VideoMarksController`` belongs to one ``ProfileBrowserPanel``. It is OFF until the Creators page calls
``begin(creator_key, profile_url)`` for the creator whose page it opened (My Assets reuses the panel without marks).
While on, it polls the page every ``POLL_MS`` (the Qt WebView2 plugin has no web channel, only ``runJavaScript``):

1. inject ``MARKS_JS`` (a no-op once installed) + ``collect()`` -> the video links not reported yet + ``location.href``;
2. map each link to its video key (``video_marks.link_key``); when the page is the creator's own page
   (``video_marks.on_profile``) remember the keys in ``marks_store`` (baseline on the first visit, NEW afterwards);
3. hand the overlay every key's mark (NEW / Downloaded / Uploaded / Done + date) from the library + NEW set.

``changed`` is emitted when the creator's NEW list may have changed (Creator Details "N new videos" card).
"""

from __future__ import annotations

import time

from PySide6.QtCore import QObject, QTimer, Signal

from app.services import video_marks as vm

POLL_MS = 1500
LIBRARY_TTL_S = 3.0


def _library_records() -> list:
    try:
        from app.storage.library_store import library_store

        return library_store().list_videos()
    except Exception:  # noqa: BLE001 - a broken library DB must never break the browser
        return []


def _setting_resolution() -> str:
    try:
        from app.services.download_settings import resolution

        return resolution()
    except Exception:  # noqa: BLE001
        return "1080"


def _ignore(_result) -> None:
    return None


class VideoMarksController(QObject):
    changed = Signal()
    # v1.55.0 hover download: (video URL, resolution "" = setting | best | 1080 | 720, again = download it again)
    downloadRequested = Signal(str, str, bool)

    def __init__(self, panel):
        super().__init__(panel)
        self.panel = panel
        self.enabled = False
        self.creator_key = ""
        self.profile_url = ""
        self.platform = ""
        self.baseline = False
        self.keys: dict[str, str] = {}          # href -> video key (every link reported in this session)
        self.urls: dict[str, str] = {}          # video key -> clean video URL (what a hover download fetches)
        self.page_keys: set[str] = set()         # video keys seen on the page(s) in this session
        self.new_keys: set[str] = set()
        self.sent: dict[str, dict] = {}          # key -> mark last handed to the overlay
        self.sent_open: dict | None = None       # v1.56.2 the opened video last handed to the overlay
        self._library: dict[str, dict] = {}
        self._library_at = 0.0
        self._busy = False
        self.timer = QTimer(self)
        self.timer.setInterval(POLL_MS)
        self.timer.timeout.connect(self.poll)

    # ----- session
    def begin(self, creator_key: str, profile_url: str, platform: str = "") -> None:
        from app.storage.marks_store import marks_store

        self.end()
        self.enabled = True
        self.creator_key = creator_key
        self.profile_url = profile_url
        self.platform = (platform or creator_key.partition(":")[0]).lower()
        try:
            store = marks_store()
            self.baseline = store.start_check(creator_key)
            self.new_keys = {video["key"] for video in store.new_videos(creator_key)}
        except Exception:  # noqa: BLE001
            self.baseline, self.new_keys = False, set()
        self.timer.start()
        self.changed.emit()

    def end(self) -> None:
        self.timer.stop()
        self.enabled = False
        self.keys, self.urls, self.page_keys, self.sent = {}, {}, set(), {}
        self.sent_open = None
        self._busy = False

    def invalidate_library(self) -> None:
        """A download / upload finished: the next poll re-reads the library (and re-sends changed marks)."""
        self._library_at = 0.0

    def library(self) -> dict[str, dict]:
        if time.monotonic() - self._library_at > LIBRARY_TTL_S:
            self._library = vm.library_index(_library_records())
            self._library_at = time.monotonic()
        return self._library

    # ----- polling
    def poll(self) -> None:
        panel = self.panel
        if not self.enabled or self._busy or not panel.page_ready() or not panel.isVisible():
            return
        self._busy = True
        try:
            panel.view.runJavaScript(vm.MARKS_JS + "\n;" + vm.COLLECT_JS, self._collected)
        except (RuntimeError, TypeError, AttributeError):
            self._busy = False

    def _collected(self, result) -> None:
        self._busy = False
        if not self.enabled or not self.panel.page_ready():
            return
        self.handle(vm.parse_collect(result))

    def handle(self, data: dict) -> str:
        """One poll result -> the ``apply`` script that was run ("" when nothing had to be sent)."""
        if data.get("fresh"):
            self.sent = {}                       # a new document: its overlay starts empty
            self.sent_open = None
        page_href = data.get("href", "")
        open_key = vm.opened_key(page_href)           # v1.56.2 the video opened in the browser ("" on a grid)
        if open_key and open_key.partition(":")[0] != self.platform:
            open_key = ""
        if open_key:
            self.urls.setdefault(open_key, vm.canonical_url(page_href))
        new_map: dict[str, str] = {}
        found: dict[str, str] = {}
        for href in data.get("links", []):
            key = vm.link_key(href)
            new_map[href] = key
            self.keys[href] = key
            if key and key.partition(":")[0] == self.platform:
                self.page_keys.add(key)
                found.setdefault(key, vm.canonical_url(href))
                self.urls.setdefault(key, found[key])
        if found and vm.on_profile(data.get("href", ""), self.profile_url):
            try:
                from app.storage.marks_store import marks_store

                added = marks_store().record_seen(self.creator_key, found, self.baseline)
            except Exception:  # noqa: BLE001
                added = []
            if added:
                self.new_keys.update(added)
                self.changed.emit()
        for request in data.get("requests", []):
            url = self.urls.get(request["key"])
            if not url:
                continue
            self.sent.pop(request["key"], None)     # the overlay shows "Downloading…" until the real state comes
            self.downloadRequested.emit(url, request["resolution"], request["again"])
        library = self.library()
        marks = {}
        for key in self.page_keys | ({open_key} if open_key else set()):
            mark = vm.mark_for(key, library, self.new_keys)
            if self.sent.get(key) != mark:
                marks[key] = mark
        opened = {"k": open_key, "h": page_href if open_key else ""}
        send_open = opened != self.sent_open
        if not new_map and not marks and not send_open:
            return ""
        self.sent.update(marks)
        self.sent_open = opened
        script = vm.apply_js(new_map, marks, _setting_resolution(), opened if send_open else None)
        try:
            self.panel.view.runJavaScript(script, _ignore)   # the Qt WebView2 plugin needs a callback
        except (RuntimeError, TypeError, AttributeError):
            for key in marks:                     # not delivered: send again next poll
                self.sent.pop(key, None)
            self.sent_open = None
        return script
