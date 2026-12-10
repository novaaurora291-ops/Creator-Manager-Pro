"""In-panel video player for Video Manager > Video Details (v1.24.0).

The poster area (Play Video) now plays the selected video right there with
QMediaPlayer (Qt's bundled FFmpeg backend):

- Downloaded video -> its local file (``video_media.local_video_path``).
- Otherwise -> the Source URL is resolved on a worker thread to a direct stream with yt-dlp, using the matching
  Settings > Platform Accounts cookies in memory (``video_media.resolve_stream``).
- Resolution / playback failure -> a clear message in the same area with Try Again and, for Instagram Reels,
  "Open Reel Preview" = the previous behaviour (WebView2 phone-frame preview, ``fallbackRequested``).

Frames are painted from a QVideoSink by a plain QWidget (no native QVideoWidget window), so the frameless, masked
main window and the WebView2 rules in AGENTS.md section 3 are unaffected.

v1.25.0:
- Idle poster (``PlayerPoster``) = the selected video's real thumbnail (same ``thumbnail_provider()`` cache as the
  table) as a blurred, tinted, cover-cropped background + white circular Play icon + "Play Video" (no subtitle).
- Control bar = dark translucent overlay at the bottom of the video: Play/Pause, time, lime ``SeekSlider``, total,
  mute + volume, Expand / Collapse (no Stop button). Expand grows this same widget inside Video Details (the panel
  hides its details); the media is never reloaded, so position and play/pause state are kept.
- Seek fix: ``SeekSlider`` jumps to the clicked position (QSlider's default groove click was a page step of 10 ms on
  a millisecond range, so a click "did nothing" and dragging only worked on the 10 px handle); while dragging,
  positionChanged no longer moves the slider, and a pending seek ignores stale positions until the player lands.
"""

from PySide6.QtCore import QObject, QRectF, QRunnable, QSize, Qt, QThreadPool, QTimer, QUrl, Signal
from PySide6.QtGui import QColor, QCursor, QImage, QPainter, QPainterPath, QPixmap
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer, QVideoSink
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QSlider,
    QStackedLayout,
    QStyle,
    QStyleOptionSlider,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from app.resources.icons import icon
from app.services import video_media
from app.widgets.reel_thumbnail import PlayCircleButton
from app.widgets.video_preview import _valid_reel_url
from app.widgets.video_thumbs import thumbnail_provider

PLAYER_HEIGHT = 280
CONTROLS_HEIGHT = 40
WIDGET_MAX = 16777215


def format_ms(ms: int) -> str:
    seconds = max(0, int(ms or 0) // 1000)
    minutes, seconds = divmod(seconds, 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours}:{minutes:02d}:{seconds:02d}" if hours else f"{minutes}:{seconds:02d}"


def blurred_background(image: QImage) -> QImage:
    """Light blur + dark tint for the idle poster (works on the small cached table thumbnail)."""
    if image is None or image.isNull():
        return QImage()
    smooth = Qt.TransformationMode.SmoothTransformation
    ignore = Qt.AspectRatioMode.IgnoreAspectRatio
    width = 384
    height = max(1, round(image.height() * width / max(1, image.width())))
    base = image.convertToFormat(QImage.Format.Format_RGB32).scaled(width, height, ignore, smooth)
    for factor in (7, 5):
        base = base.scaled(max(1, width // factor), max(1, height // factor), ignore, smooth).scaled(
            width, height, ignore, smooth)
    painter = QPainter(base)
    painter.fillRect(base.rect(), QColor(0, 0, 0, 96))
    painter.end()
    return base


class PlayerPoster(QFrame):
    """Idle state of the in-panel player: real thumbnail background (async, cached) + Play icon + "Play Video"."""

    playRequested = Signal()
    RADIUS = 6

    def __init__(self, parent: QWidget | None = None, provider=None):
        super().__init__(parent)
        self.setObjectName("PlayerPoster")
        self.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.provider = provider or thumbnail_provider()
        self.provider.ready.connect(self._thumbnail_ready)
        self.thumb_key = ""
        self.background: QPixmap | None = None
        self._blurred: dict[str, QPixmap] = {}
        self._can_play = False
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 16, 12, 16)
        layout.setSpacing(8)
        layout.addStretch()
        self.play_button = PlayCircleButton(self)
        self.play_button.clicked.connect(self._play)
        layout.addWidget(self.play_button, alignment=Qt.AlignmentFlag.AlignHCenter)
        self.title = QLabel("Play Video")
        self.title.setObjectName("PlayerPosterTitle")
        self.title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.title.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        layout.addWidget(self.title)
        # Only for rows that cannot play at all (demo rows); playable rows show just the icon + "Play Video".
        self.hint = QLabel("")
        self.hint.setObjectName("PlayerPosterHint")
        self.hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.hint.setWordWrap(True)
        self.hint.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.hint.hide()
        layout.addWidget(self.hint)
        layout.addStretch()

    def clear(self) -> None:
        self.thumb_key = ""
        self.background = None
        self.set_playable(False, "Select a video to preview")
        self.update()

    def set_playable(self, playable: bool, hint: str = "") -> None:
        self._can_play = playable
        self.play_button.setEnabled(playable)
        self.hint.setText("" if playable else hint)
        self.hint.setVisible(not playable and bool(hint))

    def set_video(self, video) -> None:
        """Show ``video``'s thumbnail: memory cache now, otherwise the dark placeholder until the async load lands."""
        self.background = None
        self.thumb_key = ""
        if video is not None:
            self.thumb_key = self.provider.request(video.url, video.local_path, video.thumbnail_url,
                                                   video.thumbnail_path)
            cached = self.provider.image(self.thumb_key) if self.thumb_key else None
            if cached is not None:
                self._apply(self.thumb_key, cached)
        self.update()

    def _thumbnail_ready(self, key: str, image: QImage) -> None:
        if key and key == self.thumb_key:      # results for a previous row are ignored
            self._apply(key, image)

    def _apply(self, key: str, image: QImage | None) -> None:
        if image is None or image.isNull():
            self.background = None
        else:
            pixmap = self._blurred.get(key)
            if pixmap is None:
                pixmap = QPixmap.fromImage(blurred_background(image))
                if len(self._blurred) > 64:
                    self._blurred.clear()
                self._blurred[key] = pixmap
            self.background = pixmap
        self.update()

    @property
    def has_thumbnail(self) -> bool:
        return self.background is not None

    def _play(self) -> None:
        if self._can_play:
            self.playRequested.emit()

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self.rect().contains(event.position().toPoint()):
            self._play()
        super().mouseReleaseEvent(event)

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        rect = QRectF(self.rect())
        path = QPainterPath()
        path.addRoundedRect(rect, self.RADIUS, self.RADIUS)
        painter.setClipPath(path)
        painter.fillRect(rect, QColor("#0B0E0C"))
        if self.background is not None and not self.background.isNull():
            width, height = self.background.width(), self.background.height()
            scale = max(rect.width() / width, rect.height() / height)     # cover: fill + centre crop
            target = QRectF(rect.center().x() - width * scale / 2, rect.center().y() - height * scale / 2,
                            width * scale, height * scale)
            painter.drawPixmap(target, self.background, QRectF(0, 0, width, height))
        painter.end()


class SeekSlider(QSlider):
    """Millisecond seek bar: a click jumps straight to that point, dragging scrubs, release commits.

    ``scrubbed(ms)`` while the button is down, ``seekRequested(ms)`` on release. Keyboard / wheel steps go through
    QSlider's own actions (``actionTriggered``), which the player turns into seeks.
    """

    scrubbed = Signal(int)
    seekRequested = Signal(int)

    def __init__(self, parent: QWidget | None = None):
        super().__init__(Qt.Orientation.Horizontal, parent)
        self.setRange(0, 0)
        self.setSingleStep(1000)
        self.setPageStep(5000)
        self.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.dragging = False

    def value_at(self, x: float) -> int:
        option = QStyleOptionSlider()
        self.initStyleOption(option)
        style = self.style()
        groove = style.subControlRect(QStyle.ComplexControl.CC_Slider, option, QStyle.SubControl.SC_SliderGroove, self)
        handle = style.subControlRect(QStyle.ComplexControl.CC_Slider, option, QStyle.SubControl.SC_SliderHandle, self)
        if groove.width() <= 0:
            groove = self.rect()
        start = groove.x() + handle.width() / 2
        span = max(1, groove.width() - handle.width())
        return QStyle.sliderValueFromPosition(self.minimum(), self.maximum(), round(x - start), span,
                                              option.upsideDown)

    def mousePressEvent(self, event):
        if event.button() != Qt.MouseButton.LeftButton:
            super().mousePressEvent(event)
            return
        event.accept()
        if self.maximum() <= self.minimum():       # nothing loaded yet
            return
        self.dragging = True
        self.setSliderDown(True)
        self._move_to(event.position().x())

    def mouseMoveEvent(self, event):
        if self.dragging:
            self._move_to(event.position().x())
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if self.dragging and event.button() == Qt.MouseButton.LeftButton:
            self._move_to(event.position().x())
            self.dragging = False
            self.setSliderDown(False)
            self.seekRequested.emit(self.value())
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def _move_to(self, x: float) -> None:
        value = self.value_at(x)
        self.blockSignals(True)
        self.setValue(value)
        self.blockSignals(False)
        self.update()
        self.scrubbed.emit(value)


class _PlayerPage(QFrame):
    """Video frame filling the page with the control bar overlaid on its bottom edge."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.background_widgets: list[QWidget] = []
        self.controls: QWidget | None = None

    def resizeEvent(self, event):
        super().resizeEvent(event)
        for widget in self.background_widgets:
            widget.setGeometry(self.rect())
        if self.controls is not None:
            self.controls.setGeometry(0, self.height() - CONTROLS_HEIGHT, self.width(), CONTROLS_HEIGHT)
            self.controls.raise_()


class FrameView(QWidget):
    """Paints the latest decoded frame, aspect-fit on black."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.image = QImage()

    def set_frame(self, frame) -> None:
        if frame is None or not frame.isValid():
            return
        image = frame.toImage()
        if not image.isNull():
            self.image = image
            self.update()

    def clear(self) -> None:
        self.image = QImage()
        self.update()

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor("#000000"))
        if not self.image.isNull():
            painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            size = self.image.size().scaled(self.size(), Qt.AspectRatioMode.KeepAspectRatio)
            target = QRectF((self.width() - size.width()) / 2, (self.height() - size.height()) / 2,
                            size.width(), size.height())
            painter.drawImage(target, self.image)
        painter.end()


class _ResolveSignals(QObject):
    resolved = Signal(int, object)   # generation, StreamInfo


class _ResolveJob(QRunnable):
    def __init__(self, generation: int, url: str, resolver, signals: _ResolveSignals):
        super().__init__()
        self.generation, self.url, self.resolver, self.signals = generation, url, resolver, signals

    def run(self):
        try:
            info = self.resolver(self.url)
        except Exception as error:  # noqa: BLE001
            info = video_media.StreamInfo(False, error=type(error).__name__)
        self.signals.resolved.emit(self.generation, info)


class InlineVideoPlayer(QFrame):
    """Poster (Play Video) -> in-panel player -> message page. One video at a time; new selection stops playback."""

    fallbackRequested = Signal()      # "Open Reel Preview" (old WebView2 behaviour)
    playbackStateChanged = Signal(str)
    expandedChanged = Signal(bool)    # v1.25.0: Expand / Collapse inside Video Details

    resolver = staticmethod(video_media.resolve_stream)   # tests patch this

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("InlineVideoPlayer")
        self.setFixedHeight(PLAYER_HEIGHT)
        self.setMinimumWidth(0)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.video = None
        self._video_key: tuple = ()
        self.local_path = ""
        self.source_kind = ""            # "local" | "stream" | ""
        self.last_error = ""
        self._generation = 0
        self._seeking = False
        self._pending_seek: int | None = None
        self._scrub_target: int | None = None
        self._fallback_duration = 0
        self._resume_at: int | None = None      # reconnect: position to restore once the new stream is loaded
        self._resume_paused = False
        self._auto_retried = False
        self._awaiting_stream = False
        self.expanded = False
        self._seek_guard = QTimer(self)
        self._seek_guard.setSingleShot(True)
        self._seek_guard.timeout.connect(self._clear_pending_seek)
        self._scrub_timer = QTimer(self)
        self._scrub_timer.setSingleShot(True)
        self._scrub_timer.setInterval(140)
        self._scrub_timer.timeout.connect(self._live_scrub)
        self.stack = QStackedLayout(self)
        self.stack.setContentsMargins(0, 0, 0, 0)

        self.poster = PlayerPoster()
        self.poster.playRequested.connect(self.play)
        self.stack.addWidget(self.poster)
        self.player_page = self._build_player_page()
        self.stack.addWidget(self.player_page)
        self.message_page = self._build_message_page()
        self.stack.addWidget(self.message_page)

        self.player: QMediaPlayer | None = None
        self.audio: QAudioOutput | None = None
        self.sink: QVideoSink | None = None
        self.signals = _ResolveSignals()
        self.signals.resolved.connect(self._resolved)

    # ------------------------------------------------------------------ UI
    def _build_player_page(self) -> QWidget:
        page = _PlayerPage()
        page.setObjectName("InlinePlayerPage")
        self.frame_view = FrameView(page)
        self.frame_view.mouseReleaseEvent = lambda event: self.toggle_playback()
        self.status_label = QLabel("Loading video…", page)
        self.status_label.setObjectName("InlinePlayerStatus")
        self.status_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.status_label.setWordWrap(True)
        self.status_label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        page.background_widgets = [self.frame_view, self.status_label]

        controls = QFrame(page)
        controls.setObjectName("InlinePlayerControls")
        self.controls = controls
        row = QHBoxLayout(controls)
        row.setContentsMargins(8, 4, 8, 4)
        row.setSpacing(6)
        self.play_button = self._control("pause", "Pause", self.toggle_playback)
        row.addWidget(self.play_button)
        self.time_label = QLabel("0:00")
        self.time_label.setObjectName("InlinePlayerTime")
        self.time_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.time_label.setMinimumWidth(30)
        row.addWidget(self.time_label)
        self.position_slider = SeekSlider()
        self.position_slider.setObjectName("InlinePlayerSlider")
        self.position_slider.scrubbed.connect(self._scrubbed)
        self.position_slider.seekRequested.connect(self._seek_released)
        self.position_slider.actionTriggered.connect(self._slider_action)
        row.addWidget(self.position_slider, stretch=1)
        self.duration_label = QLabel("0:00")
        self.duration_label.setObjectName("InlinePlayerTime")
        self.duration_label.setMinimumWidth(30)
        row.addWidget(self.duration_label)
        self.mute_button = self._control("volume", "Mute", self.toggle_mute)
        row.addWidget(self.mute_button)
        self.volume_slider = QSlider(Qt.Orientation.Horizontal)
        self.volume_slider.setObjectName("InlinePlayerVolume")
        self.volume_slider.setRange(0, 100)
        self.volume_slider.setValue(80)
        self.volume_slider.setFixedWidth(56)
        self.volume_slider.setToolTip("Volume")
        self.volume_slider.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.volume_slider.valueChanged.connect(self.set_volume)
        row.addWidget(self.volume_slider)
        row.addSpacing(2)
        self.expand_button = self._control("expand", "Expand", self.toggle_expanded, "#FFFFFF")
        self.expand_button.setObjectName("InlinePlayerExpand")
        row.addWidget(self.expand_button)
        page.controls = controls
        return page

    def _build_message_page(self) -> QWidget:
        page = QFrame()
        page.setObjectName("InlinePlayerMessage")
        layout = QVBoxLayout(page)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(8)
        layout.addStretch()
        title = QLabel("Can't play this video here")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        title.setStyleSheet("color:#FFFFFF;font-size:15px;font-weight:700;background:transparent;")
        layout.addWidget(title)
        self.message_label = QLabel()
        self.message_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.message_label.setWordWrap(True)
        self.message_label.setStyleSheet("color:#E6E6DF;font-size:11px;background:transparent;")
        layout.addWidget(self.message_label)
        buttons = QHBoxLayout()
        buttons.setSpacing(8)
        buttons.addStretch()
        self.retry_button = QPushButton("Try Again")
        self.retry_button.setObjectName("SecondaryButton")
        self.retry_button.setFixedHeight(30)
        self.retry_button.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.retry_button.clicked.connect(lambda: self.play(force_refresh=True))
        buttons.addWidget(self.retry_button)
        self.fallback_button = QPushButton("Open Reel Preview")
        self.fallback_button.setObjectName("PrimaryButton")
        self.fallback_button.setFixedHeight(30)
        self.fallback_button.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.fallback_button.setToolTip("Opens the Reel in the large 9:16 phone-frame preview (previous behaviour)")
        self.fallback_button.clicked.connect(self._fallback)
        buttons.addWidget(self.fallback_button)
        buttons.addStretch()
        layout.addLayout(buttons)
        layout.addStretch()
        return page

    @staticmethod
    def _control(icon_name: str, tooltip: str, slot, color: str = "#F7F6F0") -> QToolButton:
        button = QToolButton()
        button.setObjectName("VideoPreviewControl")
        button.setIcon(icon(icon_name, color, 16))
        button.setIconSize(QSize(16, 16))
        button.setFixedSize(28, 28)
        button.setToolTip(tooltip)
        button.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        button.clicked.connect(slot)
        return button

    # ------------------------------------------------------------------ state
    def _ensure_player(self) -> None:
        if self.player is not None:
            return
        self.player = QMediaPlayer(self)
        self.audio = QAudioOutput(self)
        self.audio.setVolume(self.volume_slider.value() / 100)
        self.player.setAudioOutput(self.audio)
        self.sink = QVideoSink(self)
        self.player.setVideoSink(self.sink)
        self.sink.videoFrameChanged.connect(self._frame)
        self.player.positionChanged.connect(self._position_changed)
        self.player.durationChanged.connect(self._duration_changed)
        self.player.playbackStateChanged.connect(self._state_changed)
        self.player.mediaStatusChanged.connect(self._media_status)
        self.player.errorOccurred.connect(self._player_error)

    @property
    def state(self) -> str:
        if self.stack.currentWidget() is self.message_page:
            return "error"
        if self.stack.currentWidget() is self.poster:
            return "idle"
        if self.player is None:
            return "loading"
        return {QMediaPlayer.PlaybackState.PlayingState: "playing",
                QMediaPlayer.PlaybackState.PausedState: "paused"}.get(self.player.playbackState(), "loading")

    def set_video(self, video) -> None:
        """Show the poster for ``video`` (None clears). A different video stops the current playback."""
        key = (video.identifier, video.url, video.local_path) if video is not None else ()
        if key == self._video_key and video is not None:
            self.video = video
            return
        self.stop()
        self.video = video
        self._video_key = key
        if video is None:
            self.local_path = ""
            self.poster.clear()
            return
        self.local_path = video_media.local_video_path(video.url, video.local_path)
        self.poster.set_video(video)
        can_stream = video.url.startswith(("http://", "https://")) and not video_media.is_demo_url(video.url)
        playable = bool(self.local_path) or can_stream or self._is_reel()
        self.poster.set_playable(playable, "" if playable else "No playable video for this row")

    def _is_reel(self) -> bool:
        return self.video is not None and self.video.platform.strip().lower() == "instagram" \
            and _valid_reel_url(QUrl(self.video.url.strip()))

    def play(self, force_refresh: bool = False, resume_at: int | None = None) -> None:
        if self.video is None:
            return
        self._generation += 1
        self.last_error = ""
        self._resume_at = resume_at
        if resume_at is None:
            self._auto_retried = False
            self._resume_paused = False
        self._ensure_player()
        self.player.stop()
        self.frame_view.clear()
        self._clear_pending_seek()
        self._fallback_duration = 0
        self.position_slider.setRange(0, 0)
        self.time_label.setText("0:00")
        self.duration_label.setText("0:00")
        self.stack.setCurrentWidget(self.player_page)
        self.status_label.setVisible(True)
        self.local_path = video_media.local_video_path(self.video.url, self.video.local_path)
        if self.local_path:
            self.source_kind = "local"
            self.status_label.setText("Loading video…")
            self._start(QUrl.fromLocalFile(self.local_path))
            return
        self.source_kind = "stream"
        self._awaiting_stream = True
        self.status_label.setText("Reconnecting to the video stream…" if resume_at else "Getting the video stream…")
        if force_refresh:
            video_media.clear_stream_cache()
        QThreadPool.globalInstance().start(_ResolveJob(self._generation, self.video.url, type(self).resolver,
                                                       self.signals))
        self.playbackStateChanged.emit("loading")

    def _resolved(self, generation: int, info) -> None:
        if generation != self._generation or self.video is None:
            return
        if not info.ok:
            self.show_error(f"In-app playback failed: {info.error or 'the stream could not be resolved'}.")
            return
        self.status_label.setText("Loading video…")
        self._fallback_duration = int(max(0.0, info.duration or 0.0) * 1000)
        self._start(QUrl(info.stream_url))

    def _start(self, url: QUrl) -> None:
        self._awaiting_stream = False
        if self._fallback_duration > 0 and self.position_slider.maximum() <= 0:
            self._duration_changed(0)                  # usable seek bar before the stream reports its duration
        self.player.setSource(url)
        self.player.play()

    def stop(self) -> None:
        self._generation += 1
        self._awaiting_stream = False
        self.set_expanded(False)
        self._clear_pending_seek()
        if self.player is not None:
            self.player.stop()
            self.player.setSource(QUrl())
        self.frame_view.clear()
        self.source_kind = ""
        if self.stack.currentWidget() is not self.poster:
            self.stack.setCurrentWidget(self.poster)
            self.playbackStateChanged.emit("idle")

    def show_error(self, message: str) -> None:
        self._generation += 1
        self.set_expanded(False)
        if self.player is not None:
            self.player.stop()
            self.player.setSource(QUrl())
        self.last_error = message
        reel = self._is_reel()
        self.message_label.setText(message + (" You can open the Reel preview instead." if reel else ""))
        self.fallback_button.setVisible(reel)
        self.stack.setCurrentWidget(self.message_page)
        self.playbackStateChanged.emit("error")

    def _fallback(self) -> None:
        self.stop()
        self.fallbackRequested.emit()

    # ------------------------------------------------------------------ controls
    def toggle_playback(self) -> None:
        if self.player is None or self.stack.currentWidget() is not self.player_page:
            return
        if self.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState:
            self.player.pause()
        else:
            self.player.play()

    def toggle_mute(self) -> None:
        if self.audio is None:
            return
        self.audio.setMuted(not self.audio.isMuted())
        muted = self.audio.isMuted()
        self.mute_button.setIcon(icon("volume-x" if muted else "volume", "#F7F6F0", 16))
        self.mute_button.setToolTip("Unmute" if muted else "Mute")

    def set_volume(self, value: int) -> None:
        if self.audio is not None:
            self.audio.setVolume(max(0, min(100, value)) / 100)

    def toggle_expanded(self) -> None:
        self.set_expanded(not self.expanded)

    def set_expanded(self, expanded: bool) -> None:
        """Grow / shrink this same widget (the media keeps playing untouched: no reload, same position/state)."""
        expanded = bool(expanded)
        if expanded == self.expanded:
            return
        self.expanded = expanded
        if expanded:
            self.setMinimumHeight(PLAYER_HEIGHT)
            self.setMaximumHeight(WIDGET_MAX)
            self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        else:
            self.setFixedHeight(PLAYER_HEIGHT)
            self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.expand_button.setIcon(icon("collapse" if expanded else "expand", "#FFFFFF", 16))
        self.expand_button.setToolTip("Collapse" if expanded else "Expand")
        self.updateGeometry()
        self.expandedChanged.emit(expanded)

    def seek(self, ms: int) -> None:
        """Jump to ``ms``; the slider + time label show the target at once and stale positions are ignored."""
        if self.player is None:
            return
        maximum = self.position_slider.maximum()
        ms = max(0, int(ms))
        if maximum > 0:
            ms = min(ms, maximum)
        self._pending_seek = ms
        self._seek_guard.start(2500)
        self._show_position(ms)
        self.player.setPosition(ms)

    def _clear_pending_seek(self) -> None:
        self._pending_seek = None
        self._scrub_target = None
        self._seeking = False
        self._seek_guard.stop()
        self._scrub_timer.stop()

    def _scrubbed(self, value: int) -> None:
        self._seeking = True
        self.time_label.setText(format_ms(value))
        self._scrub_target = value
        if not self._scrub_timer.isActive():
            self._scrub_timer.start()      # throttled live seek so the frame follows the drag

    def _live_scrub(self) -> None:
        if self._seeking and self._scrub_target is not None and self.player is not None:
            self.player.setPosition(self._scrub_target)

    def _seek_released(self, value: int) -> None:
        self._scrub_timer.stop()
        self._scrub_target = None
        self._seeking = False
        self.seek(value)

    def _slider_action(self, action) -> None:
        if not self._seeking and action != QSlider.SliderAction.SliderMove:   # keyboard / wheel steps
            self.seek(self.position_slider.sliderPosition())

    def _show_position(self, position: int) -> None:
        if position > self.position_slider.maximum() and self._fallback_duration <= 0 \
                and (self.player is None or self.player.duration() <= 0):
            self.position_slider.setMaximum(position)      # duration unknown: never pin the handle at the end
        self.position_slider.blockSignals(True)
        self.position_slider.setValue(position)
        self.position_slider.blockSignals(False)
        self.time_label.setText(format_ms(position))

    # ------------------------------------------------------------------ player signals
    def _frame(self, frame) -> None:
        if self.stack.currentWidget() is self.player_page:
            self.frame_view.set_frame(frame)
            if self.status_label.isVisible() and frame.isValid():
                self.status_label.setVisible(False)

    def _position_changed(self, position: int) -> None:
        if self._seeking or self.position_slider.dragging:
            return                                     # the user is dragging: the slider follows the mouse only
        if self._pending_seek is not None:
            if abs(position - self._pending_seek) > 1200 and self._seek_guard.isActive():
                return                                 # a position from before the seek landed
            self._pending_seek = None
            self._seek_guard.stop()
        self._show_position(position)

    def _duration_changed(self, duration: int) -> None:
        duration = int(duration or 0)
        if duration <= 0:
            duration = self._fallback_duration         # yt-dlp's duration when the stream reports none
        if duration <= 0:
            return
        self.position_slider.setRange(0, duration)
        self.duration_label.setText(format_ms(duration))

    def _state_changed(self, state) -> None:
        playing = state == QMediaPlayer.PlaybackState.PlayingState
        self.play_button.setIcon(icon("pause" if playing else "play", "#F7F6F0", 16))
        self.play_button.setToolTip("Pause" if playing else "Play")
        if self.stack.currentWidget() is self.player_page:
            self.playbackStateChanged.emit(self.state)

    def _media_status(self, status) -> None:
        if status == QMediaPlayer.MediaStatus.EndOfMedia and self.player is not None:
            self.player.setPosition(0)
            self.player.pause()
        elif status in (QMediaPlayer.MediaStatus.LoadedMedia, QMediaPlayer.MediaStatus.BufferedMedia) \
                and self._resume_at is not None and self.player is not None:
            resume, self._resume_at = self._resume_at, None
            self.seek(resume)                       # reconnected stream continues where it stopped
            if self._resume_paused:
                self.player.pause()
        elif status == QMediaPlayer.MediaStatus.InvalidMedia:
            if self._awaiting_stream or self._reconnect():
                return
            self.show_error("The video file could not be decoded.")

    def _reconnect(self) -> bool:
        """v1.25.0: a stream that drops (CDN timeout, expired signed link) is re-resolved once and resumed."""
        if self.source_kind != "stream" or self._auto_retried or self.player is None or self.video is None:
            return False
        self._auto_retried = True
        position = max(self.player.position(), self._pending_seek or 0)
        self._resume_paused = self.player.playbackState() == QMediaPlayer.PlaybackState.PausedState
        self._awaiting_stream = True                # late errors of the dropped stream are ignored
        self.status_label.setText("Reconnecting to the video stream…")
        self.status_label.setVisible(True)
        generation = self._generation
        QTimer.singleShot(0, lambda: self.play(force_refresh=True, resume_at=max(1, position))
                          if generation == self._generation else None)
        return True

    def _player_error(self, error, message: str = "") -> None:
        if error == QMediaPlayer.Error.NoError or self.stack.currentWidget() is not self.player_page:
            return
        if self._awaiting_stream or self._reconnect():
            return
        text = (message or "playback error").split("http")[0].strip().rstrip(":")   # never show signed URLs
        self.show_error(f"The video could not be played ({text or 'playback error'}).")

    def hideEvent(self, event) -> None:
        # Back to List / page switch / Reel preview: never keep playing (or downloading) out of sight.
        if self.stack.currentWidget() is self.player_page:
            self.stop()
        super().hideEvent(event)
