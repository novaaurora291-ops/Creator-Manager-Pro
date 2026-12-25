"""ffmpeg / ffprobe helpers. Video is never re-encoded: we stream-copy it and only replace audio."""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

from .config import app_root

SR = 44100
_NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0


def _bin(name: str) -> str:
    exe = name + (".exe" if sys.platform == "win32" else "")
    local = app_root() / "ffmpeg" / "bin" / exe
    if local.exists():
        return str(local)
    found = shutil.which(name)
    if not found:
        raise RuntimeError(f"{name} nahi mila. ffmpeg install karo ya app ke 'ffmpeg/bin' folder mein rakho.")
    return found


def run(cmd: list[str]) -> subprocess.CompletedProcess:
    p = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace",
                       creationflags=_NO_WINDOW)
    if p.returncode != 0:
        raise RuntimeError(f"ffmpeg error ({p.returncode}): {p.stderr[-1500:]}")
    return p


@dataclass
class MediaInfo:
    duration: float
    width: int
    height: int
    fps: float
    vcodec: str
    has_audio: bool
    acodec: str
    sample_rate: int


def probe(path: str | Path) -> MediaInfo:
    p = run([_bin("ffprobe"), "-v", "error", "-print_format", "json", "-show_streams", "-show_format", str(path)])
    j = json.loads(p.stdout)
    v = next((s for s in j["streams"] if s["codec_type"] == "video"), {})
    a = next((s for s in j["streams"] if s["codec_type"] == "audio"), None)
    num, den = (v.get("avg_frame_rate") or "0/1").split("/")
    fps = float(num) / float(den) if float(den or 0) else 0.0
    return MediaInfo(
        duration=float(j["format"].get("duration", 0)),
        width=int(v.get("width", 0)), height=int(v.get("height", 0)), fps=round(fps, 3),
        vcodec=v.get("codec_name", ""), has_audio=a is not None,
        acodec=(a or {}).get("codec_name", ""), sample_rate=int((a or {}).get("sample_rate", 0) or 0),
    )


def extract_audio(video: str | Path, wav_out: str | Path) -> Path:
    run([_bin("ffmpeg"), "-y", "-v", "error", "-i", str(video), "-vn", "-ac", "2", "-ar", str(SR),
         "-c:a", "pcm_f32le", str(wav_out)])
    return Path(wav_out)


def decode_to_wav(src: str | Path, wav_out: str | Path) -> Path:
    """Any audio (mp3 from Suno etc.) -> 44.1k stereo float wav."""
    return extract_audio(src, wav_out)


def mux(video: str | Path, wav: str | Path, out: str | Path, bitrate: str = "320k") -> Path:
    """Copy the video stream bit-for-bit, replace audio with the new mix (AAC)."""
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    run([_bin("ffmpeg"), "-y", "-v", "error", "-i", str(video), "-i", str(wav),
         "-map", "0:v:0", "-map", "1:a:0", "-c:v", "copy", "-c:a", "aac", "-b:a", bitrate,
         "-ar", str(SR), "-map_metadata", "0", "-movflags", "+faststart", "-shortest", str(out)])
    return out


def thumbnail(video: str | Path, out_jpg: str | Path, at: float = 1.0, width: int = 180) -> Path:
    run([_bin("ffmpeg"), "-y", "-v", "error", "-ss", f"{at:.2f}", "-i", str(video), "-frames:v", "1",
         "-vf", f"scale={width}:-2", str(out_jpg)])
    return Path(out_jpg)


def gemini_proxy(video: str | Path, out: str | Path, height: int = 480, fps: int = 15,
                 audio_kbps: int = 128) -> Path:
    """Sirf Gemini upload ke liye chhoti copy. Duration/timestamps same rehte hain.
    Video: chhota size, kam fps, CRF 32. Audio: stereo 44.1k AAC (music sunne ke liye theek)."""
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    vf = f"scale=-2:'min({height},ih)',fps={fps}"
    run([_bin("ffmpeg"), "-y", "-v", "error", "-i", str(video), "-map", "0:v:0", "-map", "0:a:0?",
         "-vf", vf, "-c:v", "libx264", "-preset", "veryfast", "-crf", "32", "-pix_fmt", "yuv420p",
         "-c:a", "aac", "-b:a", f"{audio_kbps}k", "-ar", "44100", "-ac", "2",
         "-map_metadata", "-1", "-movflags", "+faststart", str(out)])
    return out
