"""v1.56.1 test temp cleanup (owner: tests left hundreds of ``cmp_*`` folders in %TEMP%).

Imported at the top of every test module that makes temp folders / files. It wraps ``tempfile.mkdtemp`` /
``tempfile.mkstemp`` (``TemporaryDirectory`` uses mkdtemp too) and remembers every path whose name starts with
``cmp``; when the test process ends they are removed. A folder Windows still locks at that moment (an sqlite file
an app singleton keeps open) is removed by a small hidden ``cmd`` that waits until this process has exited.
Importing it twice is harmless. Nothing outside the system temp folder is ever touched.
"""

from __future__ import annotations

import atexit
import gc
import os
import shutil
import subprocess
import sys
import tempfile

_PATHS: list[str] = []
_TEMP_ROOT = os.path.normcase(os.path.abspath(tempfile.gettempdir()))


def _tracked(path: str) -> bool:
    full = os.path.normcase(os.path.abspath(path))
    return os.path.basename(full).startswith("cmp") and os.path.dirname(full).startswith(_TEMP_ROOT)


def _remember(path) -> None:
    try:
        text = os.fsdecode(path)
    except TypeError:
        return
    if _tracked(text) and text not in _PATHS:
        _PATHS.append(text)


def _wrap() -> None:
    if getattr(tempfile, "_cmp_cleanup_installed", False):
        return
    real_mkdtemp, real_mkstemp = tempfile.mkdtemp, tempfile.mkstemp

    def mkdtemp(*args, **kwargs):
        path = real_mkdtemp(*args, **kwargs)
        _remember(path)
        return path

    def mkstemp(*args, **kwargs):
        handle, path = real_mkstemp(*args, **kwargs)
        _remember(path)
        return handle, path

    tempfile.mkdtemp, tempfile.mkstemp = mkdtemp, mkstemp
    tempfile._cmp_cleanup_installed = True
    atexit.register(cleanup)


def _close_qt() -> None:
    """Let Qt delete pending objects (an open QWebView / sqlite owner) before the folders are removed."""
    try:
        from PySide6.QtCore import QCoreApplication, QEvent

        app = QCoreApplication.instance()
        if app is not None:
            QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
            app.processEvents()
    except Exception:  # noqa: BLE001
        pass


def _later(paths: list[str]) -> None:
    if not paths or sys.platform != "win32":
        return
    parts = []
    for path in paths:
        quoted = path.replace('"', "")
        parts.append(f'(if exist "{quoted}\\" (rd /s /q "{quoted}") else (del /f /q "{quoted}"))')
    script = "ping -n 4 127.0.0.1 >nul & " + " & ".join(parts)
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "DETACHED_PROCESS", 0)
    try:
        subprocess.Popen(["cmd.exe", "/c", script], creationflags=flags, close_fds=True,
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except Exception:  # noqa: BLE001
        pass


def cleanup() -> list[str]:
    """Remove every remembered path; returns the ones left for the delayed remover."""
    _close_qt()
    gc.collect()
    left = []
    for path in reversed(_PATHS):
        try:
            if os.path.isdir(path):
                shutil.rmtree(path, ignore_errors=True)
            elif os.path.exists(path):
                os.remove(path)
        except OSError:
            pass
        if os.path.exists(path):
            left.append(path)
    _PATHS.clear()
    _later(left)
    return left


_wrap()
