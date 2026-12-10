"""Tiny real video files for tests: an MJPEG AVI written in pure Python (frames encoded by Qt as JPEG).

Qt's FFmpeg multimedia backend decodes it, so tests can extract frames and play it without any binary fixture.
"""

import struct

from PySide6.QtCore import QBuffer, QByteArray, QIODevice
from PySide6.QtGui import QColor, QImage


def _chunk(fourcc: bytes, data: bytes) -> bytes:
    pad = b"\0" if len(data) % 2 else b""
    return fourcc + struct.pack("<I", len(data)) + data + pad


def _list(kind: bytes, data: bytes) -> bytes:
    return b"LIST" + struct.pack("<I", len(data) + 4) + kind + data


def jpeg_frame(color: str, width: int, height: int) -> bytes:
    image = QImage(width, height, QImage.Format.Format_RGB32)
    image.fill(QColor(color))
    data = QByteArray()
    buffer = QBuffer(data)
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    image.save(buffer, "JPG", 90)
    buffer.close()
    return bytes(data)


def write_mjpeg_avi(path, color: str = "#FF0000", frames: int = 90, fps: int = 30, width: int = 160,
                    height: int = 96) -> str:
    """Write a solid-colour MJPEG AVI (default 3 s at 30 fps) and return its path."""
    frame = jpeg_frame(color, width, height)
    avih = struct.pack("<IIIIIIIIII4I", 1_000_000 // fps, len(frame) * fps, 0, 0x10, frames, 0, 1, len(frame),
                       width, height, 0, 0, 0, 0)
    strh = b"vids" + b"MJPG" + struct.pack("<IHHIIIIIIIIhhhh", 0, 0, 0, 0, 1, fps, 0, frames, len(frame),
                                           0xFFFFFFFF, 0, 0, 0, width, height)
    strf = struct.pack("<IiiHH4sIiiII", 40, width, height, 1, 24, b"MJPG", width * height * 3, 0, 0, 0, 0)
    hdrl = _list(b"hdrl", _chunk(b"avih", avih) + _list(b"strl", _chunk(b"strh", strh) + _chunk(b"strf", strf)))
    movi_data = b""
    index = b""
    for _ in range(frames):
        offset = 4 + len(movi_data)          # relative to the 'movi' fourcc
        movi_data += _chunk(b"00dc", frame)
        index += b"00dc" + struct.pack("<III", 0x10, offset, len(frame))
    body = b"AVI " + hdrl + _list(b"movi", movi_data) + _chunk(b"idx1", index)
    with open(path, "wb") as handle:
        handle.write(b"RIFF" + struct.pack("<I", len(body)) + body)
    return str(path)
