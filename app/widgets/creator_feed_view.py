"""v1.61.0 (owner, mockup mk175/mock_k1) "CMP list" on the creator page: the creator's whole video list read in the
background (``app.services.creator_feed``), shown as CMP's own reels grid that opens straight at the owner's LAST
UPLOADED video - no page scrolling. Newer / Older switch which side of it is shown; Refresh reads new posts.

``FeedController`` runs the reader inside the creator page's WebView2 view (signed in to Instagram) and keeps the
list in ``creator_feed.db``; ``CreatorFeedView`` is the grid. Tiles: thumbnail, views + date, Downloaded / Uploaded
badges (same library status as the page overlay), hover Download + Mark uploaded, click = open the reel.
"""

from __future__ import annotations

import hashlib
import time
from pathlib import Path

from PySide6.QtCore import QObject, QRectF, QSize, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QColor, QCursor, QFont, QLinearGradient, QPainter, QPainterPath, QPixmap
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from app import theme
from app.services import creator_feed as cf
from app.services import video_marks as vm

POLL_MS = 800
TILE_MIN_W = 190
TILE_RATIO = 1.36
LIME, INK = QColor("#D4F94E"), QColor("#171717")


def _thumb_dir() -> Path:
    from app.storage.creator_store import data_dir

    path = data_dir() / "cache" / "feed_thumbs"
    path.mkdir(parents=True, exist_ok=True)
    return path


class ThumbLoader(QObject):
    """Thumbnails of the list (Instagram CDN), cached on disk by shortcode."""

    loaded = Signal(str, QPixmap)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._net = None
        self._pending: set[str] = set()
        self.cache: dict[str, QPixmap] = {}

    def get(self, code: str, url: str) -> QPixmap | None:
        if code in self.cache:
            return self.cache[code]
        path = _thumb_dir() / (hashlib.sha1(code.encode()).hexdigest()[:20] + ".jpg")
        if path.exists():
            picture = QPixmap(str(path))
            if not picture.isNull():
                self.cache[code] = picture
                return picture
        if url and code not in self._pending:
            self._fetch(code, url, path)
        return None

    def _fetch(self, code: str, url: str, path: Path) -> None:
        from PySide6.QtNetwork import QNetworkAccessManager, QNetworkRequest

        if self._net is None:
            self._net = QNetworkAccessManager(self)
        self._pending.add(code)
        request = QNetworkRequest(QUrl(url))
        request.setRawHeader(b"Referer", b"https://www.instagram.com/")
        reply = self._net.get(request)

        def done() -> None:
            self._pending.discard(code)
            data = bytes(reply.readAll())
            reply.deleteLater()
            picture = QPixmap()
            if data and picture.loadFromData(data):
                try:
                    path.write_bytes(data)
                except OSError:
                    pass
                self.cache[code] = picture
                self.loaded.emit(code, picture)

        reply.finished.connect(done)


class FeedTile(QFrame):
    clicked = Signal(str)                  # reel URL
    downloadClicked = Signal(str)          # reel URL
    markClicked = Signal(str, str)         # reel URL, video key

    def __init__(self, item: cf.FeedItem, status: str, label: str, last: bool, parent=None):
        super().__init__(parent)
        self.setObjectName("CreatorFeedTile")
        self.item, self.status, self.label, self.last = item, status, label, last
        self.picture: QPixmap | None = None
        self.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.setMouseTracking(True)
        self.setToolTip(item.caption[:200] or item.url)
        self.download_button = QPushButton("Download", self)
        self.download_button.setObjectName("CreatorFeedDownload")
        self.mark_button = QPushButton("Mark uploaded", self)
        self.mark_button.setObjectName("CreatorFeedMark")
        for button in (self.download_button, self.mark_button):
            button.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
            button.setFixedHeight(28)
            button.hide()
        self.download_button.clicked.connect(lambda: self.downloadClicked.emit(self.item.url))
        self.mark_button.clicked.connect(lambda: self.markClicked.emit(self.item.url, self.item.key))
        self.download_button.setText("Download again" if status in (vm.DOWNLOADED, vm.DONE) else "Download")
        self.mark_button.setVisible(False)

    def set_picture(self, picture: QPixmap | None) -> None:
        self.picture = picture
        self.update()

    def enterEvent(self, event) -> None:
        self._place_buttons()
        self.download_button.show()
        self.mark_button.setVisible(self.status not in (vm.UPLOADED, vm.DONE))
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self.download_button.hide()
        self.mark_button.hide()
        super().leaveEvent(event)

    def resizeEvent(self, event) -> None:
        self._place_buttons()
        super().resizeEvent(event)

    def _place_buttons(self) -> None:
        width = self.width() - 20
        self.download_button.setGeometry(10, self.height() // 2 - 34, width, 30)
        self.mark_button.setGeometry(10, self.height() // 2 + 4, width, 30)

    def mouseReleaseEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit(self.item.url)
        super().mouseReleaseEvent(event)

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        rect = QRectF(self.rect()).adjusted(2, 2, -2, -2)
        path = QPainterPath()
        path.addRoundedRect(rect, 10, 10)
        p.setClipPath(path)
        p.fillRect(rect, QColor(theme.c("#E9E8E1")))
        if self.picture is not None and not self.picture.isNull():
            scaled = self.picture.scaled(rect.size().toSize(), Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                                         Qt.TransformationMode.SmoothTransformation)
            p.drawPixmap(int(rect.x() - (scaled.width() - rect.width()) / 2),
                         int(rect.y() - (scaled.height() - rect.height()) / 2), scaled)
        if self.status in (vm.UPLOADED, vm.DONE) and not self.last:
            p.fillRect(rect, QColor(255, 255, 255, 110))          # done: frosted like the page overlay
        shade = QLinearGradient(0, rect.bottom() - 56, 0, rect.bottom())
        shade.setColorAt(0, QColor(0, 0, 0, 0))
        shade.setColorAt(1, QColor(0, 0, 0, 190))
        p.fillRect(QRectF(rect.x(), rect.bottom() - 56, rect.width(), 56), shade)
        font = QFont(self.font())
        font.setBold(True)
        font.setPixelSize(13)
        p.setFont(font)
        p.setPen(QColor("white"))
        views = cf.format_views(self.item.views)
        bottom = "  ·  ".join(part for part in ((views + " views") if views else "", self.item.date_text()) if part)
        p.drawText(QRectF(rect.x() + 10, rect.bottom() - 28, rect.width() - 20, 20),
                   Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, bottom)
        x = rect.x() + 8
        chips = [(self.label, LIME if self.last else QColor("white"), INK)] if self.label else []
        if self.status == vm.DOWNLOADED:
            chips.append(("Downloaded", QColor("#ECF7E2"), QColor("#327828")))
        if self.status in (vm.UPLOADED, vm.DONE):
            chips.append(("Uploaded", QColor("#E6EEFF"), QColor("#2850C8")))
        if self.status == vm.NEW:
            chips.append(("NEW", QColor("#F97316"), QColor("white")))
        font.setPixelSize(12)
        p.setFont(font)
        metrics = p.fontMetrics()
        for text, back, fore in chips:
            width = metrics.horizontalAdvance(text) + 16
            if x + width > rect.right() - 4:
                break
            chip = QRectF(x, rect.y() + 8, width, 22)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(back)
            p.drawRoundedRect(chip, 9, 9)
            p.setPen(fore)
            p.drawText(chip, Qt.AlignmentFlag.AlignCenter, text)
            x += width + 6
        p.setClipping(False)
        if self.last:
            pen = p.pen()
            pen.setColor(LIME)
            pen.setWidth(4)
            p.setPen(pen)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(rect.adjusted(1, 1, -1, -1), 10, 10)
        p.end()


class CreatorFeedView(QFrame):
    openRequested = Signal(str)
    downloadRequested = Signal(str)
    markRequested = Signal(str, str)
    refreshRequested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("CreatorFeedView")
        self.items: list[cf.FeedItem] = []
        self.anchor = -1
        self.direction = "older"
        self.statuses: dict[str, str] = {}
        self.tiles: list[FeedTile] = []
        self.loader = ThumbLoader(self)
        self.loader.loaded.connect(self._thumb_loaded)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(10)
        self.header = QFrame()
        self.header.setObjectName("CreatorFeedHeader")
        head = QHBoxLayout(self.header)
        head.setContentsMargins(16, 10, 12, 10)
        head.setSpacing(8)
        texts = QVBoxLayout()
        texts.setSpacing(2)
        self.title = QLabel("Continue from last uploaded")
        self.title.setObjectName("CreatorFeedTitle")
        self.subtitle = QLabel("")
        self.subtitle.setObjectName("CreatorFeedSubtitle")
        self.subtitle.setWordWrap(True)
        texts.addWidget(self.title)
        texts.addWidget(self.subtitle)
        head.addLayout(texts, stretch=1)
        self.newer_button = QPushButton("Newer ↑")
        self.older_button = QPushButton("Older ↓")
        self.refresh_button = QPushButton("Refresh")
        for button in (self.newer_button, self.older_button, self.refresh_button):
            button.setObjectName("CreatorFeedButton")
            button.setFixedHeight(34)
            button.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
            head.addWidget(button)
        self.newer_button.setCheckable(True)
        self.older_button.setCheckable(True)
        self.newer_button.clicked.connect(lambda: self.set_direction("newer"))
        self.older_button.clicked.connect(lambda: self.set_direction("older"))
        self.refresh_button.clicked.connect(self.refreshRequested)
        outer.addWidget(self.header)
        self.status = QLabel("")
        self.status.setObjectName("CreatorFeedStatus")
        self.status.setWordWrap(True)
        self.status.hide()
        outer.addWidget(self.status)
        self.scroll = QScrollArea()
        self.scroll.setObjectName("CreatorFeedScroll")
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.grid_host = QWidget()
        self.grid_host.setObjectName("CreatorFeedGrid")
        self.grid = QGridLayout(self.grid_host)
        self.grid.setContentsMargins(0, 0, 6, 0)
        self.grid.setSpacing(12)
        self.scroll.setWidget(self.grid_host)
        outer.addWidget(self.scroll, stretch=1)
        self._columns = 0
        self._update_direction_buttons()

    # ----- data
    def set_status(self, text: str) -> None:
        self.status.setText(text)
        self.status.setVisible(bool(text))

    def set_data(self, items: list[cf.FeedItem], anchor_key: str, statuses: dict[str, str], updated: str,
                 total: int = 0) -> None:
        self.items = list(items)
        self.statuses = dict(statuses)
        self.anchor = cf.index_of(self.items, anchor_key) if anchor_key else -1
        self._updated, self._total, self._anchor_key = updated, total, anchor_key
        self._update_subtitle()
        self.newer_button.setEnabled(self.anchor > 0)
        self.older_button.setEnabled(self.anchor >= 0)
        self._rebuild()

    def _update_subtitle(self) -> None:
        count = len(self.items)
        updated = getattr(self, "_updated", "")
        of = f"{count:,}"
        if not count:
            self.title.setText("CMP list")
            self.subtitle.setText("No videos read yet - press Refresh")
        elif self.anchor >= 0:
            item = self.items[self.anchor]
            self.title.setText("Continue from last uploaded")
            self.subtitle.setText(f"Last uploaded: #{self.anchor + 1} of {of} · {item.date_text()}     "
                                  f"Showing the next {cf.WINDOW} ({self.direction}) · {updated}")
        else:
            self.title.setText("CMP list")
            reason = ("your last uploaded video is not in this list" if getattr(self, "_anchor_key", "")
                      else "no upload marked for this creator yet")
            self.subtitle.setText(f"{of} videos · newest first ({reason}) · {updated}")

    def set_direction(self, direction: str) -> None:
        self.direction = direction
        self._update_direction_buttons()
        self._update_subtitle()
        self._rebuild()
        self.scroll.verticalScrollBar().setValue(0)

    def _update_direction_buttons(self) -> None:
        self.newer_button.setChecked(self.direction == "newer")
        self.older_button.setChecked(self.direction == "older")

    def shown_items(self) -> list[cf.FeedItem]:
        if self.anchor < 0:
            return list(self.items[:cf.WINDOW * 2])
        return cf.window(self.items, self.anchor, self.direction)

    # ----- grid
    def _clear(self) -> None:
        for tile in self.tiles:
            tile.setParent(None)
            tile.deleteLater()
        self.tiles = []

    def _rebuild(self) -> None:
        self._clear()
        for item in self.shown_items():
            last = self.anchor >= 0 and item.code == self.items[self.anchor].code
            if last:
                label = "Last uploaded"
            else:
                index = cf.index_of(self.items, item.key)
                label = f"#{index + 1}" if index >= 0 else ""
            tile = FeedTile(item, self.statuses.get(item.key, ""), label, last, self.grid_host)
            tile.clicked.connect(self.openRequested)
            tile.downloadClicked.connect(self.downloadRequested)
            tile.markClicked.connect(self.markRequested)
            tile.set_picture(self.loader.get(item.code, item.thumb))
            self.tiles.append(tile)
        self._columns = 0
        self._layout_tiles()

    def _layout_tiles(self) -> None:
        width = max(1, self.scroll.viewport().width() - 6)
        columns = max(2, min(6, (width + 12) // (TILE_MIN_W + 12)))
        if columns == self._columns and all(self.grid.indexOf(tile) >= 0 for tile in self.tiles):
            return
        self._columns = columns
        while self.grid.count():
            self.grid.takeAt(0)
        tile_w = (width - (columns - 1) * 12) // columns
        for index, tile in enumerate(self.tiles):
            tile.setFixedSize(QSize(tile_w, int(tile_w * TILE_RATIO)))
            self.grid.addWidget(tile, index // columns, index % columns)
        self.grid.setRowStretch(self.grid.rowCount(), 1)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._columns = 0
        QTimer.singleShot(0, self._layout_tiles)

    def _thumb_loaded(self, code: str, picture: QPixmap) -> None:
        for tile in self.tiles:
            if tile.item.code == code:
                tile.set_picture(picture)


class FeedController(QObject):
    """Reads / refreshes one creator's list through the creator page's view and feeds the grid."""

    def __init__(self, panel, view: CreatorFeedView):
        super().__init__(panel)
        self.panel, self.view = panel, view
        self.creator_key = ""
        self.username = ""
        self.items: list[cf.FeedItem] = []
        self.full = False
        self.running = False
        self.started_at = 0.0
        self.timer = QTimer(self)
        self.timer.setInterval(POLL_MS)
        self.timer.timeout.connect(self._poll)
        self._start_wait = 0
        view.refreshRequested.connect(self.refresh)
        self._redraw = QTimer(self)                  # library marks changed (download / upload): re-draw, throttled
        self._redraw.setSingleShot(True)
        self._redraw.setInterval(1200)
        self._redraw.timeout.connect(self._marks_changed)
        try:
            panel.marks.changed.connect(self._redraw.start)
        except AttributeError:
            pass

    @staticmethod
    def supports(platform: str) -> bool:
        return (platform or "").lower() == "instagram"

    def begin(self, creator_key: str, username: str) -> None:
        self.stop()
        self.creator_key, self.username = creator_key, (username or "").lstrip("@")
        try:
            self.items = cf.feed_store().load(creator_key)
        except Exception:  # noqa: BLE001
            self.items = []
        self.show()

    def _marks_changed(self) -> None:
        if self.creator_key and not self.running and getattr(self.panel, "feed_mode", False):
            self.show()

    def stop(self) -> None:
        if self.running:
            self._run(cf.STOP_JS)
        self.timer.stop()
        self.running = False

    def end(self) -> None:
        self.stop()
        self.creator_key = ""

    def _meta(self) -> dict:
        try:
            return cf.feed_store().meta(self.creator_key)
        except Exception:  # noqa: BLE001
            return {}

    def show(self) -> None:
        """Draw the stored list with the current library marks around the last uploaded video."""
        marks = self.panel.marks
        library = marks.library() if marks.creator_key == self.creator_key else {}
        statuses = {item.key: vm.status_for(item.key, library, marks.new_keys) for item in self.items}
        anchor = marks.last_uploaded() if marks.creator_key == self.creator_key else ""
        meta = self._meta()
        self.view.set_data(self.items, anchor, statuses, cf.updated_text(float(meta.get("updated_at") or 0)),
                           int(meta.get("total") or 0))

    def ensure_fresh(self, max_age_s: float = 600) -> None:
        """Opening CMP list: read the whole list when there is none (or it stopped half way), else read new posts
        when it is older than ``max_age_s``."""
        meta = self._meta()
        if not self.items or not meta.get("complete"):
            self.refresh()
        elif time.time() - float(meta.get("updated_at") or 0) > max_age_s:
            self.refresh()

    def refresh(self) -> None:
        if not self.creator_key or self.running:
            return
        meta = self._meta()
        self.full = not self.items or not meta.get("complete")
        known = [] if self.full else [item.code for item in self.items[:60]]
        self.running = True
        self._start_wait = 0
        self.started_at = time.monotonic()
        self.view.set_status("Reading the full video list from Instagram…" if self.full else "Checking for new videos…")
        self.view.refresh_button.setEnabled(False)
        self._script = cf.start_js(self.username, known)
        self._try_start()

    def _try_start(self) -> None:
        if not self.running:
            return
        if not self.panel.page_ready():
            self._start_wait += 1
            if self._start_wait > 40:
                self._finish("The Instagram page did not load - open the Instagram view, then Refresh")
                return
            QTimer.singleShot(500, self._try_start)
            return
        self._run(self._script)
        self.timer.start()

    def _run(self, script: str, callback=None) -> bool:
        view = getattr(self.panel, "view", None)
        if view is None:
            return False
        try:
            view.runJavaScript(script, callback or (lambda _r: None))
            return True
        except (RuntimeError, TypeError, AttributeError):
            return False

    def _poll(self) -> None:
        if not self._run(cf.POLL_JS, self._polled):
            self._finish("The creator page is closed")

    def _polled(self, result) -> None:
        if not self.running:
            return
        data = cf.parse_poll(result)
        if not data:
            if time.monotonic() - self.started_at > 20:
                self._finish("The reader did not start - press Refresh")
            return
        count = len(data["items"])
        if not data.get("done"):
            self.view.set_status(f"Reading the video list… {count:,} videos so far (about 12 per second)"
                                 if self.full else "Checking for new videos…")
            return
        if data.get("state") == "error" and not count:
            self._finish(cf.error_text(str(data.get("error") or "")))
            return
        before = len(self.items)
        self.items = cf.merge(self.items, data["items"], self.full)
        if not self.full:
            count = len(self.items) - before          # pinned posts come back every refresh: only real new ones
        complete = bool(data.get("complete")) if self.full else True
        try:
            cf.feed_store().save(self.creator_key, self.items, complete, int(data.get("total") or 0))
        except Exception:  # noqa: BLE001
            pass
        note = ""
        if data.get("state") == "error":
            note = cf.error_text(str(data.get("error") or "")) + f" - {len(self.items):,} videos kept"
        elif not self.full:
            note = f"{count} new video{'s' if count != 1 else ''}" if count else ""
        self._finish(note)

    def _finish(self, note: str) -> None:
        self.timer.stop()
        self.running = False
        self.view.refresh_button.setEnabled(True)
        self.view.set_status(note)
        if note and not note.startswith(("The ", "Instagram", "Could", "This")):
            QTimer.singleShot(5000, lambda: self.view.set_status(""))
        self.show()
