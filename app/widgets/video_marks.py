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

import os
import time

from PySide6.QtCore import QObject, QPoint, QRect, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QGuiApplication, QPainter, QPainterPath, QPixmap
from PySide6.QtWidgets import QApplication, QWidget

from app.services import video_marks as vm

POLL_MS = 1500
DRAG_POLL_MS = 80          # v1.57.0 where the lime drag grip is (only while a Downloaded card / video is shown)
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


def _overlay_options() -> dict:
    """v1.58.0 Settings > Creator Browser (read on every poll, so a saved change shows on the open page)."""
    try:
        from app.services import browser_settings

        return browser_settings.overlay_options()
    except Exception:  # noqa: BLE001
        return {}


def _ignore(_result) -> None:
    return None


def drag_preview(thumb: QPixmap | None, name: str) -> QPixmap:
    """v1.57.0 drag picture: the card's thumbnail (what was under the mouse) above the file name."""
    width = 150
    shot = None
    if thumb is not None and not thumb.isNull():
        shot = thumb.scaled(width - 12, 170, Qt.AspectRatioMode.KeepAspectRatio,
                            Qt.TransformationMode.SmoothTransformation)
    font = QFont("Segoe UI", 9)
    font.setWeight(QFont.Weight.DemiBold)
    metrics = QFontMetrics(font)
    text = metrics.elidedText(name, Qt.TextElideMode.ElideMiddle, width - 16)
    shot_h = shot.height() if shot is not None else 0
    height = 6 + shot_h + (6 if shot_h else 0) + metrics.height() + 8
    pixmap = QPixmap(width, height)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    path = QPainterPath()
    path.addRoundedRect(QRectF(0, 0, width, height), 10, 10)
    painter.fillPath(path, QColor(23, 23, 23, 225))
    y = 6
    if shot is not None:
        painter.drawPixmap((width - shot.width()) // 2, y, shot)
        y += shot_h + 6
    painter.setFont(font)
    painter.setPen(QColor(215, 255, 89))
    painter.drawText(QRect(8, y, width - 16, metrics.height()), Qt.AlignmentFlag.AlignCenter, text)
    painter.end()
    return pixmap


class VideoMarksController(QObject):
    changed = Signal()
    # v1.55.0 hover download: (video URL, resolution "" = setting | best | 1080 | 720, again = download it again)
    downloadRequested = Signal(str, str, bool)
    # v1.57.0 a downloaded video's file was dragged out of the page: (video key, drop accepted)
    fileDragged = Signal(str, bool)
    # v1.59.2 (video URL, key, on): mark Uploaded WITHOUT a download from the hover / opened-video control (on=False:
    # undo); captionReady (key, caption) comes back from the caption worker thread
    markOnlyRequested = Signal(str, str, bool)
    captionReady = Signal(str, str)
    # v1.65.7 reel menu (mock_creator_menu.png): (video URL, key, act) for ms / dlms / msx / rev / rest / play / vm
    musicActionRequested = Signal(str, str, str)
    notNewRequested = Signal(str)            # video key: not new (its NEW tag goes away)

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
        self.sent_opts: dict | None = None       # v1.58.0 Settings > Creator Browser options last handed over
        self._library: dict[str, dict] = {}
        self._library_at = 0.0
        self._busy = False
        self.timer = QTimer(self)
        self.timer.setInterval(POLL_MS)
        self.timer.timeout.connect(self.poll)
        self.drag_timer = QTimer(self)               # v1.57.0 fast check for a drag on a Downloaded card
        self.drag_timer.setInterval(DRAG_POLL_MS)
        self.drag_timer.timeout.connect(self.poll_drag)
        self._drag_busy = False
        self.dragging = False
        self.last_drag: dict = {}            # v1.59.1 the video of the last drag (for the Mark as Uploaded dialog)
        self._caption_jobs: set[str] = set()  # v1.59.2 keys whose caption is being made in the background
        self.captionReady.connect(self._caption_done)
        self._grip: DragGrip | None = None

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
        self.drag_timer.stop()
        self.hide_grip()
        self.enabled = False
        self.keys, self.urls, self.page_keys, self.sent = {}, {}, set(), {}
        self.sent_open = None
        self.sent_opts = None
        self._busy = False

    def invalidate_library(self) -> None:
        """A download / upload finished: the next poll re-reads the library (and re-sends changed marks)."""
        self._library_at = 0.0

    def library(self) -> dict[str, dict]:
        if time.monotonic() - self._library_at > LIBRARY_TTL_S:
            self._library = vm.library_index(_library_records())
            self._library_at = time.monotonic()
        return self._library

    def last_uploaded(self) -> str:
        """Video key of this creator's newest upload (re-read with the library)."""
        if getattr(self, "_last_up_at", -1.0) != self._library_at:
            self.library()
            self._last_up = vm.last_uploaded_key(_library_records(), self.creator_key)
            self._last_up_at = self._library_at
        return getattr(self, "_last_up", "")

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
            self.sent_opts = None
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
        for action in data.get("actions", []):
            self.handle_action(action["key"], action["act"])
        for request in data.get("requests", []):
            url = self.urls.get(request["key"])
            if not url:
                continue
            self.sent.pop(request["key"], None)     # the overlay shows "Downloading…" until the real state comes
            self.downloadRequested.emit(url, request["resolution"], request["again"])
        library = self.library()
        marks = {}
        queue = self._music_queue()
        for key in self.page_keys | ({open_key} if open_key else set()):
            mark = vm.mark_for(key, library, self.new_keys, self.music_for(key, library, queue))
            if self.sent.get(key) != mark:
                marks[key] = mark
        opened = {"k": open_key, "h": page_href if open_key else ""}
        send_open = opened != self.sent_open
        options = dict(_overlay_options())
        options["lastUp"] = self.last_uploaded()       # v1.60.3 "Last uploaded" goes to exactly this video
        options["mq"] = self.music_queue_text(queue)    # v1.65.7 "Music: 1 running · 1 in queue" on the legend bar
        send_opts = options != self.sent_opts
        if not new_map and not marks and not send_open and not send_opts:
            return ""
        self.sent.update(marks)
        self.sent_open = opened
        self.sent_opts = options
        self._update_drag_timer()
        script = vm.apply_js(new_map, marks, _setting_resolution(), opened if send_open else None,
                             options if send_opts else None)
        try:
            self.panel.view.runJavaScript(script, _ignore)   # the Qt WebView2 plugin needs a callback
        except (RuntimeError, TypeError, AttributeError):
            for key in marks:                     # not delivered: send again next poll
                self.sent.pop(key, None)
            self.sent_open = None
            self.sent_opts = None
        return script

    # ----- v1.57.0 drag a downloaded video out of the page
    def _update_drag_timer(self) -> None:
        """The fast grip check runs only while the page shows a Downloaded card or a downloaded opened video."""
        wanted = self.enabled and any(mark.get("s") in (vm.DOWNLOADED, vm.DONE) for mark in self.sent.values())
        if wanted and not self.drag_timer.isActive():
            self.drag_timer.start()
        elif not wanted:
            self.drag_timer.stop()
            self.hide_grip()

    def poll_drag(self) -> None:
        panel = self.panel
        if not self.enabled or self._drag_busy or self.dragging:
            return
        if not panel.page_ready() or not panel.isVisible():
            self.hide_grip()
            return
        self._drag_busy = True
        try:
            panel.view.runJavaScript(vm.GRIP_JS, self._grip_found)
        except (RuntimeError, TypeError, AttributeError):
            self._drag_busy = False

    def _grip_found(self, result) -> None:
        self._drag_busy = False
        if not self.enabled or self.dragging:
            return
        data = vm.parse_grip(result)
        handle = self.handle_widget()
        if data is None:
            if handle.isVisible() and handle.underMouse():
                return                              # the mouse is on the grip: keep it until it leaves
            self.hide_grip()
            return
        rect = self.to_global(data["l"], data["t"], data["w"], data["h"], data["iw"])
        if rect is None:
            self.hide_grip()
            return
        handle.key, handle.card = data["key"], data
        if handle.geometry() != rect:
            handle.setGeometry(rect)
        if not handle.isVisible():
            handle.show()
            handle.raise_()

    def to_global(self, left: float, top: float, width: float, height: float, inner_width: float) -> QRect | None:
        """CSS px of the page -> global Qt px (the native browser surface's container on screen)."""
        container = getattr(self.panel, "container", None)
        if container is None or container.width() <= 10 or inner_width <= 0:
            return None
        scale = container.width() / inner_width
        origin = container.mapToGlobal(QPoint(0, 0))
        return QRect(int(origin.x() + left * scale), int(origin.y() + top * scale),
                     max(1, int(round(width * scale))), max(1, int(round(height * scale))))

    def handle_widget(self) -> "DragGrip":
        if self._grip is None:
            self._grip = DragGrip(self)
        return self._grip

    def hide_grip(self) -> None:
        if self._grip is not None and self._grip.isVisible():
            self._grip.hide()
            self.hold("")

    def hold(self, key: str) -> None:
        try:
            self.panel.view.runJavaScript(vm.hold_js(key), _ignore)
        except (RuntimeError, TypeError, AttributeError):
            pass

    def drag_path(self, key: str) -> tuple[str, str]:
        """(file path, problem) of a video key; problem '' = the file can be dragged."""
        from app.services.drag_files import file_problem

        entry = self.library().get(key) or {}
        path = str(entry.get("path") or "")
        return path, file_problem(path, bool(entry.get("downloaded")))

    # ------------------------------------------------------------------ v1.59.2 mark-only / copy caption
    # ------------------------------------------------------------------ v1.65.7 Music Swap on the creator page
    def _music_queue(self):
        try:
            from app.services.music_swap import music_queue

            queue = music_queue()
        except Exception:  # noqa: BLE001
            return None
        if not getattr(self, "_music_hooked", False):
            queue.jobFinished.connect(lambda *_: self.invalidate_library())
            self._music_hooked = True
        return queue

    def music_for(self, key: str, library: dict, queue=None) -> dict:
        entry = library.get(key) or {}
        saved = entry.get("id")
        if saved is None:
            return {}
        state, fraction, position = "", 0.0, 0
        if queue is not None:
            state = queue.state(saved)
            if state == "running":
                fraction = (queue.progress.get(saved) or (0.0, ""))[0]
            elif state == "queued":
                position = queue.position(saved)
        original = False
        if entry.get("music") or state:
            from app.services.music_swap import original_of

            original = bool(original_of(entry.get("path", "")))
        return vm.music_mark(entry, state, fraction, position, original)

    @staticmethod
    def music_queue_text(queue) -> str:
        if queue is None:
            return ""
        running, waiting = queue.counts()
        parts = ([f"{running} running"] if running else []) + ([f"{waiting} in queue"] if waiting else [])
        return " \u00b7 ".join(parts)

    def handle_action(self, key: str, act: str) -> None:
        url = self.urls.get(key, "")
        if act in ("ms", "dlms", "msx", "rev", "rest", "play", "vm"):
            if url:
                self.sent.pop(key, None)
                self.musicActionRequested.emit(url, key, act)
            return
        if act == "link":
            if url:
                self._copy(url)
                self.note("Link copied")
            return
        if act == "notnew":
            self.new_keys.discard(key)
            self.sent.pop(key, None)
            self.notNewRequested.emit(key)
            return
        if act in ("up", "unup"):
            if url:
                self.sent.pop(key, None)
                self.markOnlyRequested.emit(url, key, act == "up")
            return
        if act == "cap":
            self.copy_caption(key)

    def copy_caption(self, key: str) -> str:
        """Copy the video's caption: the saved one (downloaded / made before) at once, else the caption pipeline runs
        on the platform's caption in the background (no download) and copies when ready. -> the text copied now."""
        entry = self.library().get(key) or {}
        text = str(entry.get("caption") or "").strip()
        if not text and entry.get("path"):
            text = self.drag_caption(key, str(entry.get("path")))
        url = self.urls.get(key, "")
        if not text and url:
            from app.services import online_caption

            text = online_caption.cached(url)
            if not text:
                if key in self._caption_jobs:
                    return ""
                self._caption_jobs.add(key)
                self.note("Making caption\u2026")
                import threading

                def work(k=key, u=url):
                    try:
                        made, _source = online_caption.caption_for_url(u)
                    except Exception:  # noqa: BLE001
                        made = ""
                    self.captionReady.emit(k, made)

                threading.Thread(target=work, name="cmp-caption", daemon=True).start()
                return ""
        self._copy(text)
        return text

    def _caption_done(self, key: str, text: str) -> None:
        self._caption_jobs.discard(key)
        self._copy(text)

    def _copy(self, text: str) -> None:
        if text:
            from PySide6.QtGui import QGuiApplication

            QGuiApplication.clipboard().setText(text)
            self.note("Caption copied")
        else:
            self.note("No caption found for this video")

    def note(self, text: str) -> None:
        try:
            self.panel.view.runJavaScript(vm.note_js(text), _ignore)
        except (RuntimeError, TypeError, AttributeError):
            pass

    def card_shot(self, card: dict | None) -> QPixmap | None:
        """The card / player of the grip, grabbed from the screen for the drag picture."""
        if not card:
            return None
        rect = self.to_global(card.get("cl", 0), card.get("ct", 0), card.get("cw", 0), card.get("ch", 0),
                              card.get("iw", 0))
        if rect is None or rect.width() < 20 or rect.height() < 20:
            return None
        try:
            screen = QGuiApplication.screenAt(rect.center()) or QGuiApplication.primaryScreen()
            geo = screen.geometry()
            rect = rect.intersected(geo)
            return screen.grabWindow(0, rect.x() - geo.x(), rect.y() - geo.y(), rect.width(), rect.height())
        except Exception:  # noqa: BLE001
            return None

    def drag_caption(self, key: str, path: str = "") -> str:
        """v1.59.1 (owner): the caption copied when a video is dragged out - the saved final caption, else the
        caption .txt next to the file, else the video title (same order as Video Manager's drag)."""
        entry = self.library().get(key) or {}
        caption = str(entry.get("caption") or "")
        if not caption and path:
            try:
                from app.services import download_paths

                caption = download_paths.read_sidecar(path)
            except Exception:  # noqa: BLE001
                caption = ""
        return caption or str(entry.get("title") or "")

    def start_drag(self, key: str, source=None, card: dict | None = None):
        """Drag the real local file of ``key`` (COPY: Explorer, browser upload boxes, chat apps). The video's
        caption goes to the clipboard first (v1.59.1), like Video Manager's drag."""
        from app.widgets.download_ui import start_file_drag

        path, problem = self.drag_path(key)
        if problem:
            self.note(vm.drag_problem_text(problem))
            return None
        shot = self.card_shot(card)
        pixmap = drag_preview(shot, os.path.basename(path))
        caption = self.drag_caption(key, path)
        if caption:
            QGuiApplication.clipboard().setText(caption)
            self.note("Caption copied")
        self.last_drag = {"key": key, "path": path, "thumb": shot, "caption": caption}
        self.dragging = True
        try:
            action = start_file_drag(source or self.panel, [os.path.normpath(path)], pixmap)
        finally:
            self.dragging = False
        accepted = action in (Qt.DropAction.CopyAction, Qt.DropAction.MoveAction, Qt.DropAction.LinkAction)
        self.fileDragged.emit(key, accepted)
        self.hide_grip()
        return action


class DragGrip(QWidget):
    """v1.57.0 a tiny native window exactly over the page's lime grip: the press lands in CMP (not in the browser
    process), so Qt can start a real file drag (CF_HDROP) the way Video Manager does."""

    def __init__(self, controller: VideoMarksController):
        super().__init__(None, Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint |
                         Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.WindowDoesNotAcceptFocus)
        self.controller = controller
        self.key = ""
        self.card: dict | None = None
        self._press: QPoint | None = None
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setCursor(Qt.CursorShape.OpenHandCursor)
        self.setToolTip("Drag the video file out - browser upload box, a folder, WhatsApp / Telegram")
        controller.destroyed.connect(self.deleteLater)

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor(0, 0, 0, 1))   # alpha 1: Windows sends clicks to it, it stays invisible
        painter.end()

    def enterEvent(self, event) -> None:
        if self.key:
            self.controller.hold(self.key)                   # the card under the grip stays hovered
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        if not self.controller.dragging:
            self.controller.hold("")
        super().leaveEvent(event)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._press = event.position().toPoint()
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
        event.accept()

    def mouseMoveEvent(self, event) -> None:
        if self._press is not None and event.buttons() & Qt.MouseButton.LeftButton and \
                (event.position().toPoint() - self._press).manhattanLength() >= QApplication.startDragDistance():
            self._press = None
            self.setCursor(Qt.CursorShape.OpenHandCursor)
            self.controller.start_drag(self.key, self, self.card)
        event.accept()

    def mouseReleaseEvent(self, event) -> None:
        if self._press is not None:                        # a click, not a drag: say how it works
            self.controller.note("Drag this onto a browser upload box, a folder or a chat to use the video file")
        self._press = None
        self.setCursor(Qt.CursorShape.OpenHandCursor)
        event.accept()
