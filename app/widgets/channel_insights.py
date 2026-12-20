"""v1.59.0 Channel insights in the in-app browser (Creators page + My Assets asset page share ``ProfileBrowserPanel``).

``InsightsController`` polls the page every ``POLL_MS``:

1. inject ``INSIGHTS_JS`` (a no-op once installed) + ``collect()`` -> the page URL + the buttons pressed;
2. on a YouTube channel page: show the saved insights at once (``channel_insights.db``) and read the channel again
   in a worker thread when there are none or they are older than ``STALE_S``; the result is handed to the page;
3. ``refresh`` re-reads now, ``export:<days>`` saves a CSV (Save dialog);
4. Settings > Creator Browser "Show channel insights" off (or any other page) removes the overlay.
"""

from __future__ import annotations

import csv
import threading
import time

from PySide6.QtCore import QObject, QTimer, Signal
from PySide6.QtWidgets import QFileDialog

from app.services import channel_insights as ci
from app.services import channel_insights_js as cjs

POLL_MS = 2500


def _enabled() -> bool:
    try:
        from app.services import browser_settings

        return bool(browser_settings.value("show_insights"))
    except Exception:  # noqa: BLE001
        return True


def _ignore(_result) -> None:
    pass


class InsightsController(QObject):
    readDone = Signal(str, object)           # base, ChannelData (from the worker thread)

    gather = staticmethod(ci.gather)          # tests swap these
    save_path = staticmethod(lambda parent, name: QFileDialog.getSaveFileName(
        parent, "Export channel insights", name, "CSV files (*.csv)")[0])

    def __init__(self, panel):
        super().__init__(panel)
        self.panel = panel
        self.timer = QTimer(self)
        self.timer.setInterval(POLL_MS)
        self.timer.timeout.connect(self.poll)
        self.readDone.connect(self._read_done)
        self.base = ""                       # channel on screen ("" = none)
        self.data: dict[str, ci.ChannelData] = {}
        self.payloads: dict[str, dict] = {}
        self.reading: set[str] = set()
        self.sent_sig = None
        self.shown = False
        self._busy = False
        self._cancel = threading.Event()
        self.last_export = ""
        self.page_subs: dict[str, int] = {}    # subscriber count read from the channel header
        self.tried: dict[str, float] = {}      # last automatic read per channel (no retry loop on failures)

    # ----- session
    def start(self) -> None:
        self._cancel.clear()
        self.sent_sig = None
        self.timer.start()

    def stop(self) -> None:
        self.timer.stop()
        self._cancel.set()
        self.base = ""
        self.sent_sig = None
        self.shown = False
        self._busy = False

    # ----- polling
    def poll(self) -> None:
        panel = self.panel
        if self._busy or not panel.page_ready() or not panel.isVisible():
            return
        self._busy = True
        try:
            panel.view.runJavaScript(cjs.INSIGHTS_JS + "\n;" + cjs.COLLECT_JS, self._collected)
        except (RuntimeError, TypeError, AttributeError):
            self._busy = False

    def _collected(self, result) -> None:
        self._busy = False
        if not self.panel.page_ready():
            return
        self.handle(cjs.parse_collect(result))

    def _run(self, script: str) -> bool:
        try:
            self.panel.view.runJavaScript(script, _ignore)   # the Qt WebView2 plugin needs a callback
            return True
        except (RuntimeError, TypeError, AttributeError):
            return False

    def handle(self, data: dict) -> str:
        """One poll result -> the script that was run ("" when nothing had to be sent)."""
        href = data.get("href") or ""
        base = ci.channel_base(href) if _enabled() else ""
        if not base:
            self.base = ""
            if self.shown:
                self.shown = False
                self.sent_sig = None
                self._run(cjs.REMOVE_JS)
                return cjs.REMOVE_JS
            return ""
        if base != self.base:
            self.base = base
            self.sent_sig = None
            if base not in self.data:
                try:
                    stored = ci.insights_store().load(base)
                except Exception:  # noqa: BLE001
                    stored = None
                if stored is not None:
                    self.data[base] = stored
        subs = ci.parse_followers(data.get("subs", ""))
        if subs:
            self.page_subs[base] = subs
            self._use_page_subs(base)
        for request in data.get("req", []):
            if request == "refresh":
                self.read(base, force=True)
            elif request.startswith("export:"):
                self.export(base, request.partition(":")[2])
        current = self.data.get(base)
        if current is None or (time.time() - current.updated_at > ci.STALE_S):
            self.read(base)
        status = "Reading channel…" if base in self.reading else ""
        payload = self.payload(base)
        sig = (base, current.updated_at if current else 0, status, current.followers if current else None)
        if sig == self.sent_sig:
            return ""
        script = cjs.apply_js(payload, status)
        if self._run(script):
            self.sent_sig = sig
            self.shown = True
        return script

    def payload(self, base: str) -> dict:
        current = self.data.get(base)
        if current is None:
            return {"channel": ci.channel_key(base), "base": base, "listed": 0, "read": 0, "videos": [],
                    "ranges": {}, "error": "", "updated": 0, "title": "", "followers": None, "followers_txt": "",
                    "followers_pct": None}
        cached = self.payloads.get(base)
        if cached is None or cached.get("updated") != current.updated_at:
            cached = ci.compute(current)
            self.payloads[base] = cached
        return cached

    # ----- reading
    def read(self, base: str, force: bool = False) -> bool:
        if base in self.reading:
            return False
        current = self.data.get(base)
        if not force and current is not None and time.time() - current.updated_at <= ci.STALE_S:
            return False
        if not force and time.time() - self.tried.get(base, 0.0) <= ci.STALE_S:
            return False
        self.tried[base] = time.time()
        self.reading.add(base)
        self.sent_sig = None
        cancel = self._cancel
        gather = self.gather

        def work():
            try:
                result = gather(base, current, cancel=cancel)
                try:
                    ci.insights_store().save(result)
                except Exception:  # noqa: BLE001 - the store is a cache; the page still gets the numbers
                    pass
            except Exception as exc:  # noqa: BLE001
                result = current or ci.ChannelData(base=base, key=ci.channel_key(base), updated_at=time.time())
                result.error = str(exc)[:200]
            self.readDone.emit(base, result)

        threading.Thread(target=work, name="cmp-insights", daemon=True).start()
        return True

    def _use_page_subs(self, base: str) -> bool:
        """yt-dlp gave no subscriber count: use the header's (saved, so the daily snapshot builds the % change)."""
        current = self.data.get(base)
        subs = self.page_subs.get(base)
        if current is None or not subs or current.followers:
            return False
        current.followers = subs
        try:
            ci.insights_store().save(current)
        except Exception:  # noqa: BLE001
            pass
        self.payloads.pop(base, None)
        self.sent_sig = None
        return True

    def _read_done(self, base: str, result) -> None:
        self.reading.discard(base)
        if isinstance(result, ci.ChannelData):
            if not result.updated_at:
                result.updated_at = time.time()
            self.data[base] = result
            self.payloads.pop(base, None)
            self._use_page_subs(base)
        self.sent_sig = None
        if base == self.base:
            self._push(base)

    def _push(self, base: str) -> str:
        """Hand the channel's numbers to the page now (after a read; the next poll would also do it)."""
        current = self.data.get(base)
        status = "Reading channel…" if base in self.reading else ""
        script = cjs.apply_js(self.payload(base), status)
        if self._run(script):
            self.sent_sig = (base, current.updated_at if current else 0, status, current.followers if current else None)
            self.shown = True
        return script

    # ----- export
    def export(self, base: str, days: str) -> str:
        payload = self.payload(base)
        try:
            span = int(days)
        except ValueError:
            span = 30
        name = (ci.channel_key(base).partition(":")[2] or "channel").lstrip("@") + f"_insights_{span}d.csv"
        path = self.save_path(self.panel, name)
        if not path:
            return ""
        with open(path, "w", newline="", encoding="utf-8-sig") as handle:
            csv.writer(handle).writerows(ci.csv_rows(payload, span))
        self.last_export = path
        return path
