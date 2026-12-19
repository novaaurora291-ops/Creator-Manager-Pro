"""Tests for v1.56.1 "Local AI fixes" (found on the owner's RTX 4060 test PC).

1. ffmpeg on a fresh install: ``gemini_caption.ffmpeg_exe`` falls back to the imageio-ffmpeg binary (now in
   requirements.txt), ``<data dir>/tools/ffmpeg.exe`` and Clipro's ``%LOCALAPPDATA%\\Clipro\\bin\\ffmpeg.exe``;
   downloads use the same fallback (``downloader.ffmpeg_path`` / ``ffmpeg_location``).
2. A Local AI caption that failed only because it had no emoji is repaired by DeepSeek (like the Gemini step) or,
   without DeepSeek, gets one safe emoji instead of being dropped.
3. VRAM-busy warning before llama-server starts (nvidia-smi free memory below what the model needs), non-blocking.
4. Tests leave no ``cmp_*`` temp folders: every test module that makes temp folders imports ``_temp_cleanup``.

No GPU, no network, no model. Own TemporaryDirectory, removed after the module.
"""

import os as _cmp_os  # v1.56.1: cmp_* temp folders of this module are removed when the tests end
import sys as _cmp_sys
_cmp_sys.path.insert(0, _cmp_os.path.dirname(_cmp_os.path.abspath(__file__)))
import _temp_cleanup  # noqa: E402,F401
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

_TEMP = tempfile.TemporaryDirectory(prefix="cmp_v169_")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
if not os.environ.get("CMP_DATA_DIR"):
    os.environ["CMP_DATA_DIR"] = _TEMP.name
os.environ.setdefault("CMP_OFFLINE_MEDIA", "1")

from app.services import captions, downloader, gemini_caption, local_ai  # noqa: E402
from app.services import download_settings as ds  # noqa: E402


def tearDownModule():  # noqa: N802
    _TEMP.cleanup()


MESSY = "so this is what i do every morning... you guys asked lol"
NO_EMOJI = "Silk press morning routine | #silkpress #naturalhair #hairroutine"
GOOD = "Silk press morning routine ✨ | #silkpress #naturalhair #hairroutine"


class FfmpegFallbackTests(unittest.TestCase):
    def test_requirements_has_imageio_ffmpeg(self):
        text = (ROOT / "requirements.txt").read_text(encoding="utf-8")
        self.assertRegex(text, r"(?m)^imageio-ffmpeg>=0\.5")

    def test_fallback_order(self):
        with tempfile.TemporaryDirectory(prefix="cmp_v169_ff_") as folder:
            data = Path(folder) / "data"
            clipro = Path(folder) / "local" / "Clipro" / "bin"
            clipro.mkdir(parents=True)
            (clipro / "ffmpeg.exe").write_bytes(b"x")
            env = {"CMP_DATA_DIR": str(data), "LOCALAPPDATA": str(Path(folder) / "local")}
            with mock.patch.dict(os.environ, env), mock.patch.object(gemini_caption.shutil, "which", return_value=None), \
                    mock.patch.dict(sys.modules, {"imageio_ffmpeg": None}):
                self.assertEqual(gemini_caption.ffmpeg_exe(), str(clipro / "ffmpeg.exe"))
                (data / "tools").mkdir(parents=True)
                (data / "tools" / "ffmpeg.exe").write_bytes(b"x")
                self.assertEqual(gemini_caption.ffmpeg_exe(), str(data / "tools" / "ffmpeg.exe"))
                fake = mock.Mock(get_ffmpeg_exe=lambda: str(clipro / "ffmpeg.exe"))
                with mock.patch.dict(sys.modules, {"imageio_ffmpeg": fake}):
                    self.assertEqual(gemini_caption.ffmpeg_candidates()[0], str(clipro / "ffmpeg.exe"))
                (clipro / "ffmpeg.exe").unlink()
                (data / "tools" / "ffmpeg.exe").unlink()
                self.assertEqual(gemini_caption.ffmpeg_exe(), "")
            with mock.patch.object(gemini_caption.shutil, "which", return_value=r"C:\bin\ffmpeg.exe"), \
                    mock.patch.object(gemini_caption.os.path, "isfile", return_value=True):
                self.assertEqual(gemini_caption.ffmpeg_exe(), r"C:\bin\ffmpeg.exe")     # PATH first

    def test_downloads_use_the_fallback(self):
        binary = r"C:\venv\imageio_ffmpeg\binaries\ffmpeg-win-x86_64-v7.1.exe"
        with mock.patch.object(downloader.shutil, "which", return_value=None), \
                mock.patch("app.services.gemini_caption.ffmpeg_exe", return_value=binary):
            self.assertEqual(downloader.ffmpeg_path(), binary)
            opts = downloader.build_ydl_opts("youtube", "out", resolution="1080")
        self.assertEqual(opts["ffmpeg_location"], binary)               # yt-dlp takes the binary path itself
        self.assertEqual(opts["merge_output_format"], "mp4")
        self.assertEqual(downloader.ffmpeg_location(r"C:\ff\bin\ffmpeg.exe"), r"C:\ff\bin")


def _settings(**changes):
    base = dict(enabled=True, deepseek_key="", gemini_on=False, local_ai_on=True, gemini_retries=0)
    base.update(changes)
    return ds.CaptionSettings(**base)


class LocalAICaptionTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory(prefix="cmp_v169_vid_")
        self.addCleanup(self.folder.cleanup)
        self.video = Path(self.folder.name) / "tt_1.mp4"
        self.video.write_bytes(b"\x00" * 2048)

    def test_missing_emoji_gets_a_safe_emoji_without_deepseek(self):
        result = captions.make_caption(MESSY, _settings(), video=str(self.video), local=lambda *a: NO_EMOJI)
        self.assertEqual(result.layer, "local_ai")
        self.assertIn(captions.SAFE_EMOJI, result.text)
        self.assertIn("#silkpress", result.text)
        self.assertIn("emoji added", result.note)

    def test_missing_emoji_repaired_by_deepseek(self):
        answers = iter(["UNCLEAR", GOOD])
        result = captions.make_caption(MESSY, _settings(deepseek_key="sk-test"), ai=lambda *a: next(answers),
                                       video=str(self.video), local=lambda *a: NO_EMOJI)
        self.assertEqual((result.layer, result.text), ("local_ai", GOOD))
        self.assertIn("format fixed by DeepSeek", result.note)

    def test_bad_answer_still_rejected(self):
        result = captions.make_caption(MESSY, _settings(), video=str(self.video), local=lambda *a: "lol")
        self.assertEqual(result.source, "original")
        self.assertEqual(captions.with_safe_emoji("#a #b #c", MESSY, 100), "")

    def test_vram_warning_reaches_the_note(self):
        def local(*_a):
            local_ai.LAST_WARNING.text = "GPU memory is busy: 1.0 GB free"
            return GOOD

        result = captions.make_caption(MESSY, _settings(), video=str(self.video), local=local)
        self.assertEqual(result.layer, "local_ai")
        self.assertIn("GPU memory is busy", result.note)
        self.assertEqual(local_ai.take_warning(), "")                    # read once


class VramWarningTests(unittest.TestCase):
    def test_warning_only_when_free_vram_is_short(self):
        tier = local_ai.CATALOG[0]
        need_mib = local_ai.vram_needed(tier) // (1024 * 1024)
        busy = local_ai.vram_warning(tier, "nvidia", run=lambda args: f"{need_mib - 2000}\n")
        self.assertIn("GPU memory is busy", busy)
        self.assertIn("needs about", busy)
        self.assertEqual(local_ai.vram_warning(tier, "nvidia", run=lambda args: f"{need_mib + 100}\n"), "")
        self.assertEqual(local_ai.vram_warning(tier, "amd", run=lambda args: "10\n"), "")
        self.assertEqual(local_ai.vram_warning(None, "nvidia", run=lambda args: "10\n"), "")

        def broken(args):
            raise FileNotFoundError("nvidia-smi")

        self.assertEqual(local_ai.vram_warning(tier, "nvidia", run=broken), "")
        self.assertIsNone(local_ai.nvidia_free_bytes(run=lambda args: "N/A"))


class TempCleanupTests(unittest.TestCase):
    def test_child_process_removes_its_cmp_folders(self):
        keep = tempfile.mkdtemp(prefix="keep_v169_")
        self.addCleanup(lambda: os.path.isdir(keep) and os.rmdir(keep))
        code = ("import sys, tempfile, pathlib; sys.path.insert(0, sys.argv[1]); import _temp_cleanup; "
                "d = tempfile.mkdtemp(prefix='cmp_v169_child_'); pathlib.Path(d, 'x.db').write_text('x'); "
                "t = tempfile.TemporaryDirectory(prefix='cmp_v169_tdir_'); print(d)")
        done = subprocess.run([sys.executable, "-c", code, str(ROOT / "tests")], capture_output=True, text=True,
                              timeout=60)
        made = done.stdout.strip()
        self.assertTrue(made)
        self.assertFalse(os.path.exists(made))
        self.assertTrue(os.path.isdir(keep))                             # only cmp* folders are touched

    def test_every_temp_making_test_module_imports_the_cleanup(self):
        missing = []
        for path in sorted((ROOT / "tests").glob("test_*.py")):
            text = path.read_text(encoding="utf-8")
            if re.search(r"mkdtemp|TemporaryDirectory\(|mkstemp", text) and "import _temp_cleanup" not in text:
                missing.append(path.name)
        self.assertEqual(missing, [])


if __name__ == "__main__":
    unittest.main()
