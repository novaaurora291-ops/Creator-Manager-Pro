"""v1.65.0 Music Swap: bridge protocol, result mapping, in-place file swap (hard links follow, Originals backup),
the one-at-a-time queue and the Settings > Music Swap tab."""

import os as _cmp_os
import sys as _cmp_sys
_cmp_sys.path.insert(0, _cmp_os.path.dirname(_cmp_os.path.abspath(__file__)))
import _temp_cleanup  # noqa: E402,F401
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["CMP_OFFLINE_MEDIA"] = "1"
_TEMP = tempfile.TemporaryDirectory(prefix="cmp_tests_v184_", ignore_cleanup_errors=True)
os.environ["CMP_DATA_DIR"] = _TEMP.name

from app.services import music_swap as ms  # noqa: E402
from app.services import music_swap_bridge as bridge  # noqa: E402

RESULT = {"music": True, "segments": [[0, 4, "keep"], [4, 31, "music_voice"], [31, 38, "music_only"]],
          "profile": {"genre": "hip-hop trap", "bpm": 92, "key": "C minor"}, "output": "x.mp4", "error": ""}


class ProtocolTests(unittest.TestCase):
    def test_parse_lines(self):
        self.assertEqual(ms.parse_line("PROGRESS 0.450 Detecting - local\n"), ("progress", 0.45, "Detecting - local"))
        self.assertEqual(ms.parse_line('RESULT {"music": false}'), ("result", {"music": False}))
        self.assertEqual(ms.parse_line("LOG hi")[0], "log")
        self.assertIsNone(ms.parse_line("random"))
        self.assertEqual(ms.parse_line("RESULT {bad")[0], "result")

    def test_outcome(self):
        self.assertEqual(ms.outcome(RESULT, "replace"), ("New music", "34 s of music · hip-hop trap, 92 BPM, C minor"))
        self.assertEqual(ms.outcome(RESULT, "mute")[0], "Muted")
        self.assertEqual(ms.outcome({**RESULT, "output": ""}, "mark")[0], "Music found")
        self.assertEqual(ms.outcome({"music": False}, "replace"), ("No music", ""))
        self.assertEqual(ms.outcome({"error": "boom"}, "replace"), ("Failed", "boom"))
        self.assertEqual(ms.outcome({"error": "login", "paused": True}, "replace")[0], "Paused")

    def test_engine_opts_names(self):
        opts = ms.engine_opts(dict(ms.DEFAULTS))
        self.assertEqual(set(opts), {k for k in bridge.OVERRIDES if k not in ("lyrics_mode", "device")})
        self.assertEqual(opts["music_threshold_db"], -32.0)

    def test_run_swap_reads_progress_and_result(self):
        seen = []

        class Proc:
            stdout = iter(["noise\n", "PROGRESS 0.1 Extracting\n", "PROGRESS 0.6 Generating\n",
                           'RESULT {"music": true, "output": "o.mp4"}\n'])

            def wait(self):
                return 0

        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as engine:
            (Path(engine) / ".venv" / "Scripts").mkdir(parents=True)
            (Path(engine) / ".venv" / "Scripts" / "python.exe").write_text("")
            calls = []
            result = ms.run_swap("v.mp4", "replace", lambda f, t: seen.append((f, t)), folder=engine,
                                 settings=dict(ms.DEFAULTS), popen=lambda args, **kw: calls.append(args) or Proc())
        self.assertEqual(result["output"], "o.mp4")
        self.assertEqual(seen, [(0.1, "Extracting"), (0.6, "Generating")])
        self.assertIn("--mode", calls[0])
        self.assertFalse(ms.run_swap("v.mp4", folder=str(Path(_TEMP.name) / "nope"))["music"])


class BuiltinEngineTests(unittest.TestCase):
    def test_bundled_engine_code(self):
        self.assertTrue((ms.BUILTIN / "core" / "pipeline.py").is_file())
        self.assertTrue((ms.BUILTIN / "config" / "gemini_selectors.json").is_file())
        self.assertIn("parents[1]", (ms.BUILTIN / "core" / "config.py").read_text(encoding="utf-8"))
        self.assertEqual(ms.engine_arg(""), "builtin")
        self.assertFalse(ms.engine_ready(""))          # fresh data dir: nothing installed yet
        self.assertIn(_TEMP.name, str(ms.venv_dir()))

    def test_install_steps_and_run(self):
        steps = ms.install_steps()
        self.assertEqual([label for label, _ in steps][-1], "ffmpeg + ffprobe")
        self.assertIn("--index-url", steps[2][1])
        seen, lines = [], []

        class Proc:
            def __init__(self, ok=True):
                self.stdout = iter(["Collecting torch\n", "done\n"])
                self.ok = ok

            def kill(self):
                pass

            def wait(self):
                return 0 if self.ok else 1

        ok, message = ms.install_engine(lambda i, n, label: seen.append(label), lines.append,
                                        popen=lambda *a, **k: Proc(), ffmpeg=lambda on_line=None: True)
        self.assertTrue(ok, message)
        self.assertEqual(len(seen), len(steps))
        self.assertIn("done", lines)
        ok, message = ms.install_engine(popen=lambda *a, **k: Proc(False), ffmpeg=lambda on_line=None: True)
        self.assertFalse(ok)
        self.assertIn("failed", message)


class ApplyTests(unittest.TestCase):
    def test_new_audio_goes_into_the_same_file(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as root:
            video = Path(root) / "Asset" / "clip.mp4"
            video.parent.mkdir()
            video.write_bytes(b"old")
            link = Path(root) / "clip_link.mp4"
            os.link(video, link)
            new = Path(root) / "new.mp4"
            new.write_bytes(b"new audio")
            backup = ms.apply_output(str(video), str(new), True, also=[str(link)])
            self.assertEqual(video.read_bytes(), b"new audio")
            self.assertEqual(link.read_bytes(), b"new audio")
            self.assertEqual(Path(backup).read_bytes(), b"old")
            self.assertEqual(Path(backup).parent.name, "Originals")


class QueueTests(unittest.TestCase):
    def test_one_at_a_time_and_statuses(self):
        writes = []

        class Store:
            def update_video(self, video_id, **changes):
                writes.append((video_id, changes["music_status"]))

        def runner(path, mode, progress, cancel, settings=None):
            progress(0.2, "Separating")
            progress(0.7, "Generating")
            return {"music": path.endswith("music.mp4"), "segments": [[0, 5, "music_only"]], "output": ""}

        queue = ms.MusicSwapQueue(store=Store(), runner=runner)
        self.assertTrue(queue.enqueue(1, "a_music.mp4", mode="mark"))
        self.assertFalse(queue.enqueue(1, "a_music.mp4"))
        queue.enqueue(2, "b_plain.mp4", mode="mark")
        deadline = time.time() + 5
        while queue.pending and time.time() < deadline:
            time.sleep(0.05)
        self.assertIn((1, "Waiting"), writes)
        self.assertIn((1, "Checking"), writes)
        self.assertEqual({w for w in writes if w[1] in ("Music found", "No music")}, {(1, "Music found"), (2, "No music")})


class SettingsTabTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication

        cls.app = QApplication.instance() or QApplication([])

    def test_panel_values_and_reset(self):
        from app.widgets.music_swap_settings import MusicSwapPanel

        panel = MusicSwapPanel(status_fn=lambda folder: {"ok": True, "gpu": "RTX 4060", "cuda": True,
                                                         "fal_key": True, "version": "1.13"})
        self.assertFalse(panel.has_changes())
        panel.mode.set_current("mute")
        panel.gain.set_value(-3)
        self.assertTrue(panel.has_changes())
        panel.save()
        self.assertEqual(ms.value("mode"), "mute")
        self.assertEqual(ms.value("music_gain"), -3.0)
        panel.reset_defaults()
        self.assertEqual(panel.values()["mode"], "replace")
        panel._show_status({"ok": True, "gpu": "RTX 4060", "cuda": True, "fal_key": True, "version": "1.13"})
        self.assertIn("CUDA ready", panel.gpu_line.text())
        self.assertEqual(panel.key_chip.text(), "Key saved")
        panel._show_status({"ok": False, "error": "not found"})
        self.assertEqual(panel.engine_chip.text(), "Not found")
        panel._show_status({"ok": False, "error": "not installed"})
        self.assertEqual(panel.engine_chip.text(), "Not installed")
        self.assertTrue(panel.install_button.isVisibleTo(panel))
        panel._install_step(2, 6, "PyTorch with CUDA (~2.5 GB)")
        self.assertIn("Step 3 of 6", panel.install_label.text())
        panel._gemini_done({"ok": True, "signed_in": True})
        self.assertEqual(panel.gemini_chip.text(), "Gemini signed in")
        self.assertEqual(panel.crossfade.value_label.text(), "0.25 s")

    def test_settings_page_has_tab(self):
        from app.pages.settings import SettingsPage

        page = SettingsPage()
        page.show_settings_tab("Music Swap")
        self.assertTrue(page.music_swap_panel.isVisibleTo(page))
        self.assertIn(page.music_swap_panel, page.staged_panels())


if __name__ == "__main__":
    unittest.main()
