"""Tests for v1.54.0 Local AI like Clipro (app/services/local_ai.py + the Caption card's Local AI dropdown):

- catalog: Clipro's Hugging Face URLs + pinned SHA-256, the 8 GB tier = Qwen3-VL 8B Q4 (5.8 GB), the llama.cpp
  engines (CUDA 12.4 + cudart, Vulkan) pinned to build b12977.
- download_tier: resume with HTTP Range, server ignoring Range, checksum mismatch, pause / cancel (run_job).
- install_engine: zip unpacked (exe + dll only), VERSION, staging + download folder removed.
- Clipro import: saved folder (registry) / %APPDATA% candidates, complete model only, never the CMP folder itself,
  hard link or copy, engines copied, the Clipro folder never changed, cancel leaves no .part.
- status / server_exe with the downloaded Vulkan engine; caption_raw (the pipeline's step 4) with a fake server.
- UI: Download / Resume / Installed, Get CUDA / Get Vulkan, Import from Clipro, jobs on a thread, pause -> Resume.

Temp folders and a temp CMP_DATA_DIR only; no network (fake opener), no GPU, no model download.
"""

import os as _cmp_os  # v1.56.1: cmp_* temp folders of this module are removed when the tests end
import sys as _cmp_sys
_cmp_sys.path.insert(0, _cmp_os.path.dirname(_cmp_os.path.abspath(__file__)))
import _temp_cleanup  # noqa: E402,F401
import hashlib
import io
import os
import shutil
import sys
import tempfile
import time
import unittest
import zipfile
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
if not os.environ.get("CMP_DATA_DIR"):
    os.environ["CMP_DATA_DIR"] = tempfile.mkdtemp(prefix="cmp_tests_v166_")
os.environ.setdefault("CMP_OFFLINE_MEDIA", "1")
os.environ.setdefault("CMP_NO_YTDLP_UPDATE", "1")
if sys.platform == "win32":
    os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(os.environ.get("WINDIR", r"C:\\Windows"), "Fonts"))

from PySide6.QtWidgets import QApplication  # noqa: E402

from app.services import download_settings as ds  # noqa: E402
from app.services import local_ai as la  # noqa: E402


def _app():
    app = QApplication.instance() or QApplication(sys.argv[:1])
    if not app.styleSheet():
        app.setStyleSheet((ROOT / "app" / "styles" / "theme.qss").read_text(encoding="utf-8"))
    return app


def _pump(n: int = 5):
    app = _app()
    for _ in range(n):
        app.processEvents()
        time.sleep(0.01)


class FakeResponse(io.BytesIO):
    def __init__(self, data: bytes, status: int = 200):
        super().__init__(data)
        self.status = status

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        self.close()


class FakeOpener:
    """url -> bytes; honours Range unless ``ignore_range``; records the requests."""

    def __init__(self, files: dict, ignore_range: bool = False):
        self.files, self.ignore_range, self.requests = files, ignore_range, []

    def open(self, request, timeout=30):
        self.requests.append((request.full_url, request.get_header("Range")))
        data = self.files[request.full_url]
        rng = request.get_header("Range")
        if rng and not self.ignore_range:
            start = int(rng.split("=")[1].rstrip("-"))
            return FakeResponse(data[start:], 206)
        return FakeResponse(data, 200)


def _file(name: str, data: bytes, subdir: str = "", sha: str | None = None) -> la.ModelFile:
    return la.ModelFile(name, len(data), f"https://example.test/{name}",
                        hashlib.sha256(data).hexdigest() if sha is None else sha, subdir)


class Temp(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="cmp_v166_"))
        self.addCleanup(shutil.rmtree, self.root, True)


# --------------------------------------------------------------------------- catalog
class CatalogTests(unittest.TestCase):
    def test_clipro_catalog_and_engines(self):
        tier = la.tier_for_vram(la.parse_nvidia_smi("NVIDIA GeForce RTX 4060, 8188")[0].vram_gib)
        self.assertEqual((tier.key, tier.title), ("vram8", "Qwen3-VL 8B (Q4)"))
        self.assertEqual(la.fmt_gb(tier.size), "5.8 GB")
        self.assertEqual([f.name for f in tier.files], ["Qwen3VL-8B-Instruct-Q4_K_M.gguf",
                                                        "mmproj-Qwen3VL-8B-Instruct-Q8_0.gguf"])
        for item in (f for t in la.CATALOG for f in t.files):
            self.assertTrue(item.url.startswith("https://huggingface.co/") and item.url.endswith("/" + item.name))
            self.assertEqual(len(item.sha256), 64)
        self.assertEqual(tier.files[0].url, "https://huggingface.co/Qwen/Qwen3-VL-8B-Instruct-GGUF/resolve/main/"
                                            "Qwen3VL-8B-Instruct-Q4_K_M.gguf")
        self.assertEqual(la.tier_by_key("vram12").title, "Qwen3-VL 8B (Q8)")
        self.assertEqual(la.fmt_gb(la.ENGINES["cuda"].size), "0.8 GB")
        self.assertEqual(la.ENGINES["vulkan"].files[0].size, 38599391)
        for pack in la.ENGINES.values():
            for item in pack.files:
                self.assertIn("/b12977/", item.url)
                self.assertEqual(item.subdir, "runtime/_download")

    def test_progress_text(self):
        self.assertEqual(la.progress_text(1_000_000_000, 5_000_000_000, 0), "Downloading… 1.0 GB / 5.0 GB")
        self.assertIn("40 MB/s", la.progress_text(1_000_000_000, 5_000_000_000, 40e6))
        self.assertEqual(la.eta_text(0, 6_000_000_000, 50e6), "2 min left")
        self.assertEqual(la.eta_text(0, 1, 0), "")


# --------------------------------------------------------------------------- download
class DownloadTests(Temp):
    def tier(self, *files):
        return la.ModelTier("vram8", 7.5, "Test", "note", tuple(files))

    def test_download_resume_and_checksum(self):
        main, proj = b"M" * 5000, b"P" * 1200
        tier = self.tier(_file("model.gguf", main), _file("mmproj.gguf", proj))
        folder = str(self.root / "models")
        part = Path(la.file_path(folder, tier, tier.files[0]) + ".part")
        part.parent.mkdir(parents=True)
        part.write_bytes(main[:2000])                                       # an earlier paused run
        self.assertEqual(la.downloaded_bytes(folder, tier), 2000)
        opener = FakeOpener({"https://example.test/model.gguf": main, "https://example.test/mmproj.gguf": proj})
        seen = []
        la.download_tier(folder, tier, lambda d, t, s: seen.append((d, t)), lambda: False, opener, chunk=700)
        self.assertEqual(opener.requests[0], ("https://example.test/model.gguf", "bytes=2000-"))
        self.assertTrue(la.tier_installed(folder, tier))
        self.assertFalse(part.exists())
        self.assertEqual(seen[-1], (6200, 6200))
        # server ignores Range -> starts over, still correct
        shutil.rmtree(folder)
        part.parent.mkdir(parents=True)
        part.write_bytes(main[:100])
        la.download_tier(folder, tier, lambda *_: None, lambda: False,
                         FakeOpener(opener.files, ignore_range=True))
        self.assertEqual(Path(la.file_path(folder, tier, tier.files[0])).read_bytes(), main)
        # checksum mismatch -> removed
        bad = self.tier(_file("bad.gguf", b"X" * 300, sha="0" * 64))
        with self.assertRaises(ValueError):
            la.download_tier(folder, bad, lambda *_: None, lambda: False,
                             FakeOpener({"https://example.test/bad.gguf": b"X" * 300}))
        self.assertFalse(os.path.exists(la.file_path(folder, bad, bad.files[0]) + ".part"))

    def test_run_job_pause_cancel_space(self):
        data = b"D" * (3 * 1024 * 1024)                                       # 3 chunks of 1 MB
        tier = self.tier(_file("m.gguf", data))
        folder = str(self.root / "m")
        opener = FakeOpener({"https://example.test/m.gguf": data})
        reason = {"value": None}

        def progress(done, _total, _speed):
            if done >= 1000:
                reason["value"] = "pause"

        self.assertEqual(la.run_job("model", folder, tier, progress, lambda: reason["value"], opener=opener),
                         ("paused", "Paused"))
        self.assertGreater(la.downloaded_bytes(folder, tier), 0)              # .part kept for Resume
        reason["value"] = "cancel"
        self.assertEqual(la.run_job("model", folder, tier, lambda *_: None, lambda: reason["value"],
                                    opener=opener)[0], "cancelled")
        self.assertEqual(la.downloaded_bytes(folder, tier), 0)                # cancel deletes the .part
        reason["value"] = None
        self.assertEqual(la.run_job("model", folder, tier, lambda *_: None, lambda: None, opener=opener),
                         ("ok", "Installed"))
        with mock.patch.object(la, "free_bytes", return_value=10):
            status, message = la.run_job("model", str(self.root / "n"), tier)
        self.assertEqual(status, "error")
        self.assertIn("Not enough disk space", message)


# --------------------------------------------------------------------------- engine
class EngineTests(Temp):
    def test_install_vulkan_engine(self):
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w") as archive:
            archive.writestr("build/bin/llama-server.exe", b"exe")
            archive.writestr("build/bin/ggml-vulkan.dll", b"dll")
            archive.writestr("build/bin/README.txt", b"txt")
        data = buffer.getvalue()
        pack = la.ModelTier("vulkan", 0.0, "Vulkan engine", "", (_file("llama-vulkan.zip", data,
                                                                       "runtime/_download"),))
        folder = str(self.root / "models")
        with mock.patch.dict(la.ENGINES, {"vulkan": pack}):
            self.assertEqual(la.run_job("vulkan", folder, opener=FakeOpener({pack.files[0].url: data})),
                             ("ok", "Installed"))
        engine = Path(la.engine_dir(folder, "vulkan"))
        self.assertEqual(sorted(p.name for p in engine.iterdir()), ["VERSION", "ggml-vulkan.dll", "llama-server.exe"])
        self.assertTrue(la.engine_installed(folder, "vulkan"))
        self.assertFalse(la.cuda_installed(folder))
        self.assertFalse((Path(folder) / "runtime" / "_download").exists())
        self.assertFalse(Path(str(engine) + ".new").exists())
        with mock.patch.object(la, "detect_gpus", return_value=[]):
            self.assertEqual(la.server_exe("amd", folder), str(engine / "llama-server.exe"))
        la.delete_engines(folder)
        self.assertFalse(engine.exists())

    def test_engine_without_server_is_an_error(self):
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w") as archive:
            archive.writestr("x.dll", b"dll")
        data = buffer.getvalue()
        pack = la.ModelTier("cuda", 0.0, "CUDA engine", "", (_file("cuda.zip", data, "runtime/_download"),))
        with mock.patch.dict(la.ENGINES, {"cuda": pack}):
            status, message = la.run_job("cuda", str(self.root / "m"), opener=FakeOpener({pack.files[0].url: data}))
        self.assertEqual(status, "error")
        self.assertIn("llama-server.exe missing", message)


# --------------------------------------------------------------------------- import Clipro's folder
class ImportTests(Temp):
    def setUp(self):
        super().setUp()
        self.tier = la.ModelTier("vram8", 7.5, "Qwen3-VL 8B (Q4)", "Best for 8 GB GPUs",
                                 (la.ModelFile("model.gguf", 3000), la.ModelFile("mmproj.gguf", 500)))
        patcher = mock.patch.object(la, "CATALOG", (self.tier,))
        patcher.start()
        self.addCleanup(patcher.stop)
        self.clipro = self.root / "Clipro" / "local_ai_models"
        (self.clipro / "vram8").mkdir(parents=True)
        (self.clipro / "vram8" / "model.gguf").write_bytes(b"m" * 3000)
        (self.clipro / "vram8" / "mmproj.gguf").write_bytes(b"p" * 500)
        (self.clipro / "speech").mkdir()
        (self.clipro / "speech" / "ggml-small-q8_0.bin").write_bytes(b"w" * 10)      # Clipro-only, not copied
        cuda = self.clipro / "runtime" / "cuda"
        cuda.mkdir(parents=True)
        (cuda / "llama-server.exe").write_bytes(b"exe")
        (cuda / "ggml-cuda.dll").write_bytes(b"dll" * 10)
        (cuda / "VERSION").write_text(la.LLAMA_BUILD, encoding="utf-8")
        self.dest = str(self.root / "cmp" / "local_ai_models")

    def test_candidates_registry_then_appdata(self):
        with mock.patch.object(la, "_clipro_saved_dir", return_value=r"E:\AI\Clipro_models"), \
                mock.patch.dict(os.environ, {"APPDATA": r"C:\Users\me\AppData\Roaming"}):
            self.assertEqual(la.clipro_models_candidates(),
                             [r"E:\AI\Clipro_models", os.path.join(r"C:\Users\me\AppData\Roaming", "Clipro",
                                                                   "local_ai_models")])

    def test_find_and_import(self):
        before = sorted((p.relative_to(self.clipro), p.stat().st_size) for p in self.clipro.rglob("*") if p.is_file())
        self.assertIsNone(la.find_clipro_models(str(self.clipro), [str(self.clipro)]))   # never the CMP folder
        self.assertIsNone(la.find_clipro_models(self.dest, [str(self.root / "missing")]))
        (self.clipro / "vram8" / "mmproj.gguf").write_bytes(b"p" * 499)                    # incomplete -> no
        self.assertIsNone(la.find_clipro_models(self.dest, [str(self.clipro)]))
        (self.clipro / "vram8" / "mmproj.gguf").write_bytes(b"p" * 500)
        source = la.find_clipro_models(self.dest, [str(self.clipro)])
        self.assertEqual((source.tiers, source.engines), ((self.tier,), ("cuda",)))
        status, message = la.run_job("import", self.dest, source=source)
        self.assertEqual(status, "ok")
        self.assertIn("Imported from Clipro", message)
        self.assertTrue(la.tier_installed(self.dest, self.tier))
        self.assertTrue(la.cuda_installed(self.dest))
        self.assertFalse((Path(self.dest) / "speech").exists())
        after = sorted((p.relative_to(self.clipro), p.stat().st_size) for p in self.clipro.rglob("*") if p.is_file())
        self.assertEqual(before, after)                                                  # Clipro folder untouched
        counts = la.import_models(source, self.dest, lambda *_: None, lambda: False)
        self.assertEqual(counts["skipped"], 5)                                           # second run: nothing to do
        with self.assertRaises(ValueError):
            la.import_models(la.ImportSource(self.dest, (self.tier,), ()), self.dest, lambda *_: None, lambda: False)

    def test_copy_when_no_hard_link_and_cancel(self):
        source = la.find_clipro_models(self.dest, [str(self.clipro)])
        with mock.patch.object(la.os, "link", side_effect=OSError("other drive")):
            counts = la.import_models(source, self.dest, lambda *_: None, lambda: False)
        self.assertEqual(counts["copied"], 5)
        self.assertEqual(Path(la.file_path(self.dest, self.tier, self.tier.files[0])).read_bytes(), b"m" * 3000)
        shutil.rmtree(self.dest)
        calls = {"n": 0}

        def stop():
            calls["n"] += 1
            return calls["n"] > 1

        with mock.patch.object(la.os, "link", side_effect=OSError("other drive")):
            status, _message = la.run_job("import", self.dest, source=source, stop_reason=lambda: "cancel"
                                          if stop() else None)
        self.assertEqual(status, "cancelled")
        self.assertEqual([p for p in Path(self.dest).rglob("*.part")], [])


# --------------------------------------------------------------------------- status + pipeline step
class StatusTests(Temp):
    def test_status_texts_and_vendor(self):
        check = la.check_hardware(gpus=la.parse_nvidia_smi("NVIDIA GeForce RTX 4060, 8188"))
        folder = str(self.root / "m")
        with mock.patch.object(la, "server_exe", return_value=None):
            missing = la.status(folder, check)
        self.assertEqual((missing.state, missing.vendor, missing.tier_key), ("not_installed", "nvidia", "vram8"))
        self.assertIn("Download Qwen3-VL 8B (Q4) (5.8 GB)", missing.detail)
        self.assertIn("import", missing.detail)
        self.assertNotIn("not built into CMP", missing.detail)
        with mock.patch.object(la, "tier_installed", return_value=True), \
                mock.patch.object(la, "server_exe", return_value=r"X:\m\runtime\cuda\llama-server.exe"):
            ready = la.status(folder, check)
        self.assertEqual((ready.state, ready.engine), ("ready", r"X:\m\runtime\cuda\llama-server.exe"))

    def test_caption_raw_runs_the_server_with_the_tier_files(self):
        check = la.check_hardware(gpus=la.parse_nvidia_smi("NVIDIA GeForce RTX 4060, 8188"))
        frames = [str(self.root / "f00.jpg")]
        Path(frames[0]).write_bytes(b"jpg")
        started = []

        class FakeServer:
            def __init__(self, exe, model, mmproj, log_path=""):
                started.append((exe, os.path.basename(model), os.path.basename(mmproj)))
                self.proc = mock.Mock(poll=mock.Mock(return_value=None))

            def start(self, stop=None):
                pass

            def chat(self, prompt, images):
                return "Sunset drive 🌅 | #sunset #drive #roadtrip"

            def stop(self):
                pass

        la.stop_server()
        with mock.patch.object(la, "check_hardware", return_value=check), \
                mock.patch.object(la, "installed_tier", return_value=check.tier), \
                mock.patch.object(la, "server_exe", return_value="llama-server.exe"), \
                mock.patch.object(la, "extract_frames", return_value=frames), \
                mock.patch.object(la, "LlamaServer", FakeServer), mock.patch.object(la, "_arm_idle"):
            result = la.caption_raw(str(self.root / "m"), "video.mp4", "prompt")
        la._SHARED["srv"] = la._SHARED["key"] = None
        self.assertEqual(result["raw"], "Sunset drive 🌅 | #sunset #drive #roadtrip")
        self.assertEqual(started, [("llama-server.exe", "Qwen3VL-8B-Instruct-Q4_K_M.gguf",
                                    "mmproj-Qwen3VL-8B-Instruct-Q8_0.gguf")])


# --------------------------------------------------------------------------- UI
@unittest.skip("v1.58.0: the Caption card's Local AI dropdown was replaced by Settings > Local AI (test_v172)")
class DropdownTests(Temp):
    def setUp(self):
        super().setUp()
        _app()
        from app import gemini_config

        settings = gemini_config._settings()
        settings.clear()
        settings.sync()
        ds.set_caption_value("local_ai_dir", str(self.root / "models"))

    def menu(self, state="not_installed", engine="", source=None):
        from app.widgets.caption_card_ui import LocalAIDropdown

        menu = LocalAIDropdown()
        status = la.Status(state, "Not installed" if state == "not_installed" else "Installed",
                           "GPU: NVIDIA GeForce RTX 4060 · 8 GB VRAM", "Qwen3-VL 8B (Q4)", str(self.root / "models"),
                           "", "nvidia", "vram8", engine)
        menu._show("status", (status, source))
        return menu

    def test_buttons_follow_the_state(self):
        source = la.ImportSource(r"C:\Users\me\AppData\Roaming\Clipro\local_ai_models", (la.CATALOG[0],), ("cuda",))
        menu = self.menu(source=source)
        self.assertEqual(menu.download_button.text(), " Download · 5.8 GB")
        self.assertTrue(menu.download_button.isEnabled())
        self.assertFalse(menu.cuda_button.isHidden())
        self.assertFalse(menu.vulkan_button.isHidden())
        self.assertFalse(menu.import_button.isHidden())
        self.assertIn("Clipro's model found: Qwen3-VL 8B (Q4)", menu.import_label.text())
        self.assertIn("not installed", menu.engine_label.text())
        ready = self.menu("ready", r"X:\m\runtime\cuda\llama-server.exe")
        self.assertEqual(ready.download_button.text(), " Installed")
        self.assertFalse(ready.download_button.isEnabled())
        self.assertTrue(ready.cuda_button.isHidden() and ready.vulkan_button.isHidden() and ready.import_button.isHidden())
        self.assertIn("(CUDA)", ready.engine_label.text())
        self.assertEqual(menu.vulkan_button.text(), " Get Vulkan · 39 MB")
        self.assertEqual(menu.cuda_button.text(), " Get CUDA · 767 MB")

    def test_download_job_pause_resume_on_a_thread(self):
        menu = self.menu()
        jobs = menu.jobs

        def fake_run(kind, folder, tier, progress, stop_reason, source=None, opener=None):
            progress(1_000_000_000, tier.size, 50e6)
            return "paused", "Paused"

        with mock.patch.object(la, "run_job", side_effect=fake_run) as run:
            menu.start_download()
            self.assertTrue(jobs.busy or run.called)
            jobs.wait()
            _pump(10)
        self.assertEqual(run.call_args.args[0], "model")
        self.assertEqual(run.call_args.args[2].key, "vram8")
        self.assertEqual((jobs.state, jobs.paused_kind), ("paused", "model"))
        self.assertEqual(menu.download_button.text(), " Resume · 5.8 GB")
        self.assertIn("Paused · 1.0 GB / 5.8 GB", menu.progress_label.text())
        self.assertFalse(menu.cancel_button.isHidden())
        with mock.patch.object(la, "delete_partial") as drop:
            menu.cancel_job()
        drop.assert_called_once()
        self.assertEqual(jobs.state, "idle")
        self.assertEqual(menu.download_button.text(), " Download · 5.8 GB")

    def test_engine_and_import_jobs_start(self):
        source = la.ImportSource(r"C:\Clipro\local_ai_models", (la.CATALOG[0],), ())
        menu = self.menu(source=source)
        with mock.patch.object(la, "run_job", return_value=("error", "Engine download failed. Try again.")) as run, \
                mock.patch.object(menu, "refresh"):
            menu.start_engine("cuda")
            menu.jobs.wait()
            _pump(10)
            self.assertEqual(run.call_args.args[0], "cuda")
            self.assertEqual(menu.progress_label.text(), "Engine download failed. Try again.")
            menu.start_import()
            menu.jobs.wait()
            _pump(10)
            self.assertEqual(run.call_args.args[0], "import")
            self.assertIs(run.call_args.args[5], source)


if __name__ == "__main__":
    unittest.main()
