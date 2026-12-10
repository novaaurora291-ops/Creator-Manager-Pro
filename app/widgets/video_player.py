"""In-panel video player for Video Manager > Video Details (v1.24.0).

The black poster area (``VideoPreview``: Play Video button + hint) now plays the selected video right there with
QMediaPlayer (Qt's bundled FFmpeg backend):

- Downloaded video -> its local file (``video_media.local_video_path``).
- Otherwise -> the Source URL is resolved on a worker thread to a direct stream with yt-dlp, using the matching
  Settings > Platform Accounts cookies in memory (``video_media.resolve_stream``).
- Resolution / playback failure -> a clear message in the same area with Try Again and, for Instagram Reels,
  "Open Reel Preview" = the previous behaviour (WebView2 phone-frame preview, ``fallbackRequested``).

Frames are painted from a QVideoSink by a plain QWidget (no native QVideoWidget window), so the frameless, masked
main window and the WebView2 rules in AGENTS.md section 3 are unaffected.
"""

from PySide6.QtCore import QObject, QRectF, QRunnable, QSize, Qt, QThreadPool, QUrl, Signal
from PySide6.QtGui import QColor, QCursor, QImage, QPainter
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer, QVideoSink
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QSlider,
    QStackedLayout,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from app.resources.icons import icon
from app.services import video_media
from app.widgets.video_preview import VideoPreview, _valid_reel_url

PLAYER_HEIGHT = 280


def format_ms(ms: int) -> str:
    seconds = max(0, int(ms or 0) // 1000)
    minutes, seconds = divmod(seconds, 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours}:{minutes:02d}:{seconds:02d}" if hours else f"{minutes}:{seconds:02d}"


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
        self.stack = QStackedLayout(self)
        self.stack.setContentsMargins(0, 0, 0, 0)

        self.poster = VideoPreview()
        self.poster.playRequested.connect(self.play)
        self._hint = ""
        self.poster.thumbnails.ready.connect(lambda *_: self._apply_hint())   # after VideoPreview's own hint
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
        page = QFrame()
        page.setObjectName("InlinePlayerPage")
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        holder = QWidget()
        holder_layout = QStackedLayout(holder)
        holder_layout.setStackingMode(QStackedLayout.StackingMode.StackAll)
        self.frame_view = FrameView()
        self.status_label = QLabel("Loading video…")
        self.status_label.setObjectName("InlinePlayerStatus")
        self.status_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.status_label.setWordWrap(True)
        self.status_label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        holder_layout.addWidget(self.status_label)
        holder_layout.addWidget(self.frame_view)
        self.frame_view.mouseReleaseEvent = lambda event: self.toggle_playback()
        layout.addWidget(holder, stretch=1)

        controls = QFrame()
        controls.setObjectName("VideoPreviewControls")
        controls.setFixedHeight(36)
        row = QHBoxLayout(controls)
        row.setContentsMargins(6, 3, 8, 3)
        row.setSpacing(5)
        self.play_button = self._control("pause", "Pause", self.toggle_playback)
        row.addWidget(self.play_button)
        self.time_label = QLabel("0:00")
        self.time_label.setObjectName("InlinePlayerTime")
        row.addWidget(self.time_label)
        self.position_slider = QSlider(Qt.Orientation.Horizontal)
        self.position_slider.setObjectName("InlinePlayerSlider")
        self.position_slider.setRange(0, 0)
        self.position_slider.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.position_slider.sliderPressed.connect(self._seek_started)
        self.position_slider.sliderReleased.connect(self._seek_finished)
        self.position_slider.sliderMoved.connect(lambda value: self.time_label.setText(format_ms(value)))
        self.position_slider.actionTriggered.connect(self._slider_action)
        row.addWidget(self.position_slider, stretch=1)
        self.duration_label = QLabel("0:00")
        self.duration_label.setObjectName("InlinePlayerTime")
        row.addWidget(self.duration_label)
        self.mute_button = self._control("volume", "Mute", self.toggle_mute)
        row.addWidget(self.mute_button)
        self.volume_slider = QSlider(Qt.Orientation.Horizontal)
        self.volume_slider.setObjectName("InlinePlayerSlider")
        self.volume_slider.setRange(0, 100)
        self.volume_slider.setValue(80)
        self.volume_slider.setFixedWidth(52)
        self.volume_slider.setToolTip("Volume")
        self.volume_slider.valueChanged.connect(self.set_volume)
        row.addWidget(self.volume_slider)
        self.close_button = self._control("stop", "Stop", self.stop)
        row.addWidget(self.close_button)
        layout.addWidget(controls)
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
    def _control(icon_name: str, tooltip: str, slot) -> QToolButton:
        button = QToolButton()
        button.setObjectName("VideoPreviewControl")
        button.setIcon(icon(icon_name, "#F7F6F0", 16))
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
        self.poster.set_video(video.platform, video.url, video.duration)
        can_stream = video.url.startswith(("http://", "https://")) and not video_media.is_demo_url(video.url)
        playable = bool(self.local_path) or can_stream or self._is_reel()
        self.poster._can_play = playable
        self.poster.play_button.setEnabled(playable)
        if self.local_path:
            self._hint = "Downloaded video — plays here"
        elif can_stream:
            self._hint = "Streams here from the Source URL"
        elif playable:
            self._hint = "Preview unavailable — Play opens the Reel"
        else:
            self._hint = "No playable video for this row"
        self._apply_hint()

    def _apply_hint(self) -> None:
        if self.video is not None and self._hint:
            self.poster.hint.setText(self._hint)

    def _is_reel(self) -> bool:
        return self.video is not None and self.video.platform.strip().lower() == "instagram" \
            and _valid_reel_url(QUrl(self.video.url.strip()))

    def play(self, force_refresh: bool = False) -> None:
        if self.video is None:
            return
        self._generation += 1
        self.last_error = ""
        self._ensure_player()
        self.player.stop()
        self.frame_view.clear()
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
        self.status_label.setText("Getting the video stream…")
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
        self._start(QUrl(info.stream_url))

    def _start(self, url: QUrl) -> None:
        self.player.setSource(url)
        self.player.play()

    def stop(self) -> None:
        self._generation += 1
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

    def seek(self, ms: int) -> None:
        if self.player is not None:
            self.player.setPosition(max(0, int(ms)))

    def _seek_started(self) -> None:
        self._seeking = True

    def _seek_finished(self) -> None:
        self._seeking = False
        self.seek(self.position_slider.value())

    def _slider_action(self, action) -> None:
        if not self._seeking:   # click on the groove / keyboard paging
            self.seek(self.position_slider.sliderPosition())

    # ------------------------------------------------------------------ player signals
    def _frame(self, frame) -> None:
        if self.stack.currentWidget() is self.player_page:
            self.frame_view.set_frame(frame)
            if self.status_label.isVisible() and frame.isValid():
                self.status_label.setVisible(False)

    def _position_changed(self, position: int) -> None:
        if not self._seeking:
            self.position_slider.blockSignals(True)
            self.position_slider.setValue(position)
            self.position_slider.blockSignals(False)
            self.time_label.setText(format_ms(position))

    def _duration_changed(self, duration: int) -> None:
        self.position_slider.setRange(0, max(0, duration))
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
        elif status == QMediaPlayer.MediaStatus.InvalidMedia:
            self.show_error("The video file could not be decoded.")

    def _player_error(self, error, message: str = "") -> None:
        if error == QMediaPlayer.Error.NoError or self.stack.currentWidget() is not self.player_page:
            return
        text = (message or "playback error").split("http")[0].strip().rstrip(":")   # never show signed URLs
        self.show_error(f"The video could not be played ({text or 'playback error'}).")

    def hideEvent(self, event) -> None:
        # Back to List / page switch / Reel preview: never keep playing (or downloading) out of sight.
        if self.stack.currentWidget() is self.player_page:
            self.stop()
        super().hideEvent(event)
