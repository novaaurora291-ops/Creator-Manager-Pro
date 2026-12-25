"""Tests for v1.58.0 "Settings redesign".

- Settings page: exactly five working tabs (General, Platform Accounts, Download, Creator Browser, Local AI), no
  placeholder tabs, the sticky bottom bar (Save changes / Reset to defaults) with staged values.
- app.services.browser_settings: defaults, save / reload, overlay options.
- Creator Browser wiring: ``apply_js`` carries the options, the overlay script reads them, VideoMarksController sends
  them again when a saved setting changes; a drag out of the creator page asks Video Manager to mark the video
  Uploaded only when "Mark as Uploaded when dragged out" is on (and "Ask before marking" asks first).
- Local AI tab: non-NVIDIA (AMD) state without errors, "Choose model folderâ€¦" validation, no "Import from Clipro";
  the old Caption card "Local AI" dropdown is gone (no duplicate controls).
- Caption quality toggles reach the pipeline (``local_ai_repair``) and the VRAM warning (``vram_warn``).
- app.services.data_storage: usage groups and "Clean temp & cache" deletes only browser caches / CMP temp folders.

Every temporary file / folder is made under this module's own ``cmp_tests_v172_*`` folder and removed afterwards.
"""

import os as _cmp_os  # cmp_* temp folders of this module are removed when the tests end
import sys as _cmp_sys
_cmp_sys.path.insert(0, _cmp_os.path.dirname(_cmp_os.path.abspath(__file__)))
import _temp_cleanup  # noqa: E402,F401
import os

import json
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
_TEMP = tempfile.TemporaryDirectory(prefix="cmp_tests_v172_", ignore_cleanup_errors=True)
_OLD_DATA_DIR = None

try:
    from PySide6.QtWidgets import QApplication, QLabel, QMessageBox, QPushButton

    QT_ERROR = ""
except ImportError as error:  # pragma: no cover
    QT_ERROR = str(error)

requires_qt = unittest.skipIf(bool(QT_ERROR), f"Qt not available on this machine: {QT_ERROR}")


def setUpModule():
    global _OLD_DATA_DIR
    _OLD_DATA_DIR = os.environ.get("CMP_DATA_DIR")
    os.environ["CMP_DATA_DIR"] = _TEMP.name


def tearDownModule():
    import gc

    if not QT_ERROR and QApplication.instance() is not None:
        from PySide6.QtCore import QCoreApplication, QEvent

        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    gc.collect()
    if _OLD_DATA_DIR is None:
        os.environ.pop("CMP_DATA_DIR", None)
    else:
        os.environ["CMP_DATA_DIR"] = _OLD_DATA_DIR
    for _ in range(10):
        shutil.rmtree(_TEMP.name, ignore_errors=True)
        if not os.path.exists(_TEMP.name):
            break
        gc.collect()
        time.sleep(0.3)
    _TEMP.cleanup()


def _app():
    return QApplication.instance() or QApplication(sys.argv[:1])


def _pump(app, rounds=5):
    for _ in range(rounds):
        app.processEvents()


def _scratch(case: unittest.TestCase) -> str:
    folder = tempfile.mkdtemp(prefix="cmp_set_", dir=_TEMP.name)
    case.addCleanup(shutil.rmtree, folder, True)
    return folder


def _clear_settings():
    from app import gemini_config
    from app.services import browser_settings

    settings = gemini_config._settings()
    settings.clear()
    settings.sync()
    browser_settings.reload()


# ====================================================================== browser_settings
class BrowserSettingsTests(unittest.TestCase):
    def setUp(self):
        _clear_settings()

    def test_defaults(self):
        from app.services import browser_settings as bs

        self.assertEqual(bs.values(), {"show_marks": True, "hide_done": False, "hover_download": True,
                                       "open_control": True, "again_quality": "1080", "drag_uploaded": True,
                                       "drag_ask": False, "show_insights": True})
        self.assertNotIn("first_visit_seen", bs.DEFAULTS)          # owner: NEW detection has no setting
        self.assertEqual(bs.overlay_options(), {"marks": 1, "hideDone": 0, "hover": 1, "ctl": 1, "again": "1080"})

    def test_save_reload_and_reset(self):
        from app.services import browser_settings as bs

        bs.save({"show_marks": False, "again_quality": "720", "drag_ask": True, "bogus": 1})
        bs.reload()                                                  # read back from settings.ini, not the cache
        self.assertFalse(bs.value("show_marks"))
        self.assertEqual(bs.value("again_quality"), "720")
        self.assertTrue(bs.value("drag_ask"))
        bs.set_value("again_quality", "4k")                         # unknown -> default
        self.assertEqual(bs.value("again_quality"), "1080")
        bs.reset()
        bs.reload()
        self.assertEqual(bs.values(), bs.DEFAULTS)
        with self.assertRaises(KeyError):
            bs.value("nope")


# ====================================================================== overlay wiring
class OverlayOptionsTests(unittest.TestCase):
    def test_apply_js_carries_options(self):
        from app.services import video_marks as vm

        script = vm.apply_js({}, {}, "1080", None, {"marks": 0, "hideDone": 1, "hover": 0, "ctl": 0, "again": "720"})
        payload = json.loads(script[script.index("apply(") + 6:-2])
        self.assertEqual(payload["opts"], {"marks": 0, "hideDone": 1, "hover": 0, "ctl": 0, "again": "720"})
        self.assertNotIn("opts", vm.apply_js({}, {}, "1080"))

    def test_overlay_script_reads_the_options(self):
        from app.services import video_marks as vm

        js = vm.MARKS_JS
        for part in ("payload.opts", "M.opts.marks", "M.opts.ctl", "M.opts.hover", "M.opts.hideDone", "againQ(k)",
                     "M.hideUser"):
            self.assertIn(part, js)
        self.assertNotIn("localStorage", js)            # Hide done starts from the setting, not a per-site value


class _FakeView:
    def __init__(self):
        self.scripts = []

    def runJavaScript(self, script, callback=None):  # noqa: N802 - Qt name
        self.scripts.append(script)


class _FakePanel:
    def __init__(self):
        from PySide6.QtCore import QObject

        self.view = _FakeView()
        self._qobject = QObject()

    def page_ready(self):
        return True

    def isVisible(self):  # noqa: N802
        return True


@requires_qt
class ControllerOptionsTests(unittest.TestCase):
    def setUp(self):
        _app()
        _clear_settings()

    def test_options_sent_once_and_again_after_a_change(self):
        from PySide6.QtWidgets import QWidget

        from app.services import browser_settings as bs
        from app.widgets.video_marks import VideoMarksController

        host = QWidget()
        self.addCleanup(host.deleteLater)
        panel = _FakePanel()
        controller = VideoMarksController(host)
        controller.panel = panel
        controller.enabled, controller.platform, controller.profile_url = True, "youtube", "https://www.youtube.com/@x"
        first = controller.handle({"href": "https://www.youtube.com/@x", "links": [], "fresh": True, "requests": []})
        self.assertIn('"opts"', first)
        self.assertEqual(controller.handle({"href": "https://www.youtube.com/@x", "links": [], "fresh": False,
                                            "requests": []}), "")          # nothing changed: nothing sent
        bs.save({"show_marks": False})
        again = controller.handle({"href": "https://www.youtube.com/@x", "links": [], "fresh": False, "requests": []})
        self.assertIn('"marks": 0', again)


@requires_qt
class DragMarksUploadedTests(unittest.TestCase):
    def setUp(self):
        _app()
        _clear_settings()

    def _page(self):
        from app.pages.creators import CreatorsPage

        page = CreatorsPage()
        self.addCleanup(page.deleteLater)
        got = []
        page.markUploadedRequested.connect(got.append)
        return page, got

    def test_drag_marks_uploaded_by_default(self):
        page, got = self._page()
        self.assertTrue(page.file_dragged_from_page("youtube:abcdefghijk", True))
        self.assertEqual(got, ["youtube:abcdefghijk"])
        self.assertFalse(page.file_dragged_from_page("youtube:abcdefghijk", False))   # drop refused: nothing
        self.assertEqual(len(got), 1)

    def test_setting_off_and_ask_first(self):
        from app.services import browser_settings as bs

        page, got = self._page()
        bs.save({"drag_uploaded": False})
        self.assertFalse(page.file_dragged_from_page("youtube:abcdefghijk", True))
        self.assertEqual(got, [])
        bs.save({"drag_uploaded": True, "drag_ask": True})
        with mock.patch.object(page, "ask_mark_uploaded", return_value=(False, False)) as asked:
            self.assertFalse(page.file_dragged_from_page("youtube:abcdefghijk", True))
        asked.assert_called_once()
        with mock.patch.object(page, "ask_mark_uploaded", return_value=(True, False)):
            self.assertTrue(page.file_dragged_from_page("youtube:abcdefghijk", True))
        self.assertEqual(got, ["youtube:abcdefghijk"])
        self.assertTrue(bs.value("drag_ask"))
        with mock.patch.object(page, "ask_mark_uploaded", return_value=(True, True)):   # v1.59.1 Don't ask again
            self.assertTrue(page.file_dragged_from_page("youtube:abcdefghijk", True))
        self.assertFalse(bs.value("drag_ask"))


# ====================================================================== Settings page
@requires_qt
class SettingsPageTests(unittest.TestCase):
    def setUp(self):
        self.app = _app()
        _clear_settings()
        from app.pages.settings import SettingsPageContainer

        self.container = SettingsPageContainer()
        self.container.resize(1500, 950)
        self.container.show()
        _pump(self.app)
        self.page = self.container.page

    def tearDown(self):
        self.container.close()
        self.container.deleteLater()
        _pump(self.app)

    def test_five_working_tabs(self):
        from app.pages.settings import ACTIVE_TABS

        self.assertEqual(list(self.page.settings_tabs), ["General", "Platform Accounts", "Download",
                                                         "Creator Browser", "Local AI", "Music Swap"])
        self.assertEqual(ACTIVE_TABS, tuple(self.page.settings_tabs))
        for name, button in self.page.settings_tabs.items():
            self.assertTrue(button.isEnabled(), name)
            button.click()
            _pump(self.app, 2)
            self.assertTrue(self.page.panels[name].isVisibleTo(self.page), name)
            for other, panel in self.page.panels.items():
                if other != name:
                    self.assertFalse(panel.isVisibleTo(self.page), (name, other))
        for removed in ("Upload", "Storage", "Appearance", "Notifications", "Advanced"):
            self.assertNotIn(removed, self.page.settings_tabs)
        disabled = [b.text() for b in self.page.findChildren(QPushButton) if not b.isEnabled() and b.isVisibleTo(
            self.page) and "Test" not in b.text() and "Remove" not in b.text()]
        self.assertEqual(disabled, [])

    def test_creator_browser_save_and_reset(self):
        from app.services import browser_settings as bs

        panel = self.page.browser_panel
        self.page.show_settings_tab("Creator Browser")
        self.assertEqual(self.container.bar.state.text(), "")
        panel.show_marks.toggle.click()
        panel.quality_combo.setCurrentIndex(panel.quality_combo.findData("best"))
        self.assertEqual(self.container.bar.state.text(), "Unsaved changes")
        self.assertTrue(bs.value("show_marks"))                       # staged, not saved yet
        self.container.bar.save_button.click()
        bs.reload()
        self.assertFalse(bs.value("show_marks"))
        self.assertEqual(bs.value("again_quality"), "best")
        with mock.patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.Yes):
            self.container.bar.reset_button.click()
        self.assertTrue(panel.show_marks.toggle.isChecked())
        self.assertEqual(panel.values(), bs.DEFAULTS)
        self.container.save()
        bs.reload()
        self.assertEqual(bs.values(), bs.DEFAULTS)
        labels = [label.text() for label in panel.findChildren(QLabel)]
        self.assertNotIn("NEW detection", labels)                    # owner: card removed

    def test_local_ai_caption_quality_saved(self):
        from app.services import download_settings as ds

        panel = self.page.local_ai_panel
        self.assertTrue(ds.caption_value("local_ai_repair") and ds.caption_value("vram_warn"))
        panel.repair_row.toggle.click()
        panel.warn_row.toggle.click()
        self.assertTrue(self.page.has_changes())
        self.container.save()
        self.assertFalse(ds.caption_value("local_ai_repair"))
        self.assertFalse(ds.caption_value("vram_warn"))
        self.assertFalse(ds.caption_settings().local_ai_repair)
        panel.reset_defaults()
        self.container.save()
        self.assertTrue(ds.caption_value("local_ai_repair") and ds.caption_value("vram_warn"))

    def test_no_import_from_clipro_and_no_caption_dropdown(self):
        texts = " ".join(b.text() for b in self.page.findChildren(QPushButton))
        self.assertNotIn("Import from Clipro", texts)
        self.assertNotIn("Import model", texts)
        card = self.page.captions_card
        self.assertFalse(hasattr(card, "local_menu"))
        self.assertFalse(hasattr(card, "local_button"))

    def test_download_filter_saved_by_bottom_bar(self):
        from app.services import scrape_filter as sf

        self.page.show_settings_tab("Download")
        card = self.page.scrape_filter_card
        card.fields["min_views"].setValue(5000)
        self.assertTrue(self.page.download_panel.has_changes())
        self.container.save()
        self.assertEqual(sf.default_filter().min_views, 5000)
        self.assertFalse(self.page.download_panel.has_changes())
        self.page.download_panel.quality_card.segment.buttons["720"].click()
        from app.services import download_settings as ds

        self.assertEqual(ds.resolution(), "720")
        self.assertEqual(card.resolution_combo.currentData(), "720")

    def test_platform_tile_opens_its_cookie_panel(self):
        self.page.show_settings_tab("Platform Accounts")
        _pump(self.app)
        tiles = self.page.platform_section.tiles
        self.assertEqual([t.key for t in tiles], ["instagram", "tiktok", "youtube", "facebook"])
        self.assertFalse(self.page.platform_detail.isVisibleTo(self.page))
        self.page.open_platform(tiles[1].key)
        self.assertTrue(self.page.platform_cards["tiktok"].isVisibleTo(self.page))
        self.assertFalse(self.page.platform_cards["instagram"].isVisibleTo(self.page))
        texts = {b.text().strip() for b in self.page.platform_cards["tiktok"].findChildren(QPushButton)}
        for required in ("Paste Cookies", "Import File", "Test", "Clear"):
            self.assertIn(required, texts)
        self.page.open_platform(tiles[1].key)                       # second click closes it
        self.assertFalse(self.page.platform_detail.isVisibleTo(self.page))
        self.assertEqual(self.page.gemini_bar._layout_mode, "card")

    def test_layout_fits_narrow_and_wide(self):
        for width in (900, 1280, 1680):
            self.container.resize(width, 900)
            for name in self.page.settings_tabs:
                self.page.show_settings_tab(name)
                _pump(self.app, 3)
                self.assertLessEqual(self.page.width(), self.container.scroll.viewport().width() + 1, (width, name))


class _LeftClick:
    def button(self):
        from PySide6.QtCore import Qt

        return Qt.MouseButton.LeftButton

    def __getattr__(self, name):
        return lambda *a, **k: None


# ====================================================================== Local AI tab
@requires_qt
class LocalAIPanelTests(unittest.TestCase):
    def setUp(self):
        _app()
        _clear_settings()

    def _panel(self):
        from app.widgets.settings_tabs import LocalAIPanel

        panel = LocalAIPanel()
        self.addCleanup(panel.deleteLater)
        return panel

    def test_amd_gpu_state(self):
        from app.services import local_ai as la

        amd = la.Check(la.Gpu("AMD Radeon RX 580 2048SP", 8 * 1024 ** 3, "amd"), la.CATALOG[0])
        panel = self._panel()
        status = la.Status("not_installed", "Not installed", amd.gpu_line(), la.CATALOG[0].title, panel.folder(),
                           "", "amd", "vram8", "")
        with mock.patch.object(la, "check_hardware", return_value=amd):
            panel._show("status", (status, None))
        self.assertIn("RX 580", panel.gpu_name.text())
        self.assertEqual(panel.gpu_vram.text(), "8 GB VRAM")
        self.assertEqual(panel.gauge.caption, "total VRAM")
        self.assertIn("NVIDIA GPUs only", panel.gpu_note.text())
        self.assertEqual(tuple(panel.engine_segment.buttons), ("vulkan",))          # no CUDA on AMD
        self.assertIn("CUDA needs an NVIDIA GPU", panel.engine_hint.text())
        self.assertFalse(panel.download_button.isHidden())
        self.assertIn(os.path.join(panel.folder(), "vram8"), panel.path_label.text())

    def test_nvidia_busy_chip(self):
        from app.services import local_ai as la

        nv = la.Check(la.Gpu("NVIDIA GeForce RTX 4060", 8 * 1024 ** 3, "nvidia"), la.CATALOG[0])
        panel = self._panel()
        status = la.Status("ready", "Installed", nv.gpu_line(), la.CATALOG[0].title, panel.folder(), "", "nvidia",
                           "vram8", r"X:\m\runtime\cuda\llama-server.exe")
        with mock.patch.object(la, "check_hardware", return_value=nv):
            panel._show("status", (status, 2 * 1024 ** 3))
            self.assertEqual(panel.gpu_chip.text(), "Busy")
            panel._show("status", (status, 7 * 1024 ** 3))
            self.assertEqual(panel.gpu_chip.text(), "Ready")
        self.assertEqual(panel.gauge.caption, "free")
        self.assertEqual(tuple(panel.engine_segment.buttons), ("cuda", "vulkan"))

    def test_choose_model_folder(self):
        from app.services import download_settings as ds
        from app.services import local_ai as la

        root = _scratch(self)
        tier = la.CATALOG[0]
        good = os.path.join(root, "models")
        os.makedirs(os.path.join(good, tier.key))
        for item in tier.files:                                   # sparse files of the exact size
            with open(os.path.join(good, tier.key, item.name), "wb") as handle:
                handle.truncate(item.size)
        self.assertEqual(la.choose_model_folder(good), (good, ""))
        self.assertEqual(la.choose_model_folder(os.path.join(good, tier.key)), (good, ""))   # the tier folder works
        folder, why = la.choose_model_folder(root)
        self.assertEqual(folder, "")
        self.assertIn("No complete model", why)
        self.assertEqual(la.choose_model_folder(os.path.join(root, "missing"))[0], "")
        panel = self._panel()
        with mock.patch.object(panel, "refresh"):
            self.assertFalse(panel.use_folder(root))
            self.assertTrue(panel.folder_message.isVisibleTo(panel))
            self.assertTrue(panel.use_folder(os.path.join(good, tier.key)))
        self.assertEqual(ds.caption_value("local_ai_dir"), good)
        self.assertTrue(panel._custom_folder())
        with mock.patch.object(panel, "refresh"):
            panel.remove_model()                                  # custom folder: just stop using it (no delete)
        self.assertEqual(ds.caption_value("local_ai_dir"), "")
        self.assertTrue(all(os.path.isfile(os.path.join(good, tier.key, f.name)) for f in tier.files))


class CaptionQualityTests(unittest.TestCase):
    def test_vram_warning_switch(self):
        from app.services import download_settings as ds
        from app.services import local_ai as la

        _clear_settings()
        self.assertTrue(la.vram_warn_enabled())
        ds.set_caption_value("vram_warn", False)
        self.assertFalse(la.vram_warn_enabled())
        ds.set_caption_value("vram_warn", True)

    def test_local_ai_repair_switch(self):
        from app.services import captions
        from app.services.download_settings import CaptionSettings

        calls = []

        def deepseek(*_a, **_k):
            calls.append(1)
            return "Fixed title ðŸ”¥ | #a #b #c"

        base = dict(enabled=True, original_on=False, deepseek_on=False, gemini_on=False, local_ai_on=True,
                    deepseek_key="sk-test")
        answer = "A title without emoji | #a #b #c"
        with mock.patch.object(captions, "_repair_with_deepseek", side_effect=deepseek):
            captions.make_caption("raw caption", CaptionSettings(**base), video=__file__, local=lambda *a: answer)
            on_calls = len(calls)
            off = captions.make_caption("raw caption", CaptionSettings(**base, local_ai_repair=False), video=__file__,
                                        local=lambda *a: answer)
        self.assertGreaterEqual(on_calls, 1)                 # on (default): DeepSeek repairs the Local AI answer
        self.assertEqual(len(calls), on_calls)               # off: DeepSeek is never asked
        self.assertNotIn("format fixed by DeepSeek", off.note)


# ====================================================================== data_storage
class DataStorageTests(unittest.TestCase):
    def _tree(self):
        root = _scratch(self)
        data = os.path.join(root, "data")
        temp = os.path.join(root, "tmp")
        files = {
            "creators.db": 1000,
            "video_thumbnails/a.jpg": 300,
            "creator_photos/b.png": 200,
            "WebView2/EBWebView/Default/Cache/Cache_Data/f_1": 5000,
            "WebView2/EBWebView/Default/Code Cache/js/x": 700,
            "WebView2/EBWebView/Default/Network/Cookies": 111,
            "gemini_chrome_profile/Default/GPUCache/data_0": 400,
            "gemini_chrome_profile/Default/Login Data": 222,
            "local_ai_models/vram8/m.gguf": 9000,
            "settings.ini": 50,
        }
        for rel, size in files.items():
            path = os.path.join(data, *rel.split("/"))
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "wb") as handle:
                handle.write(b"x" * size)
        old = os.path.join(temp, "cmp_lai_old")
        new = os.path.join(temp, "cmp_lai_new")
        other = os.path.join(temp, "someone_else")
        for folder in (old, new, other):
            os.makedirs(folder)
            with open(os.path.join(folder, "f"), "wb") as handle:
                handle.write(b"y" * 60)
        past = time.time() - 7200
        os.utime(old, (past, past))
        return data, temp

    def test_usage_groups(self):
        from app.services import data_storage

        data, temp = self._tree()
        usage = data_storage.usage(data, temp)
        self.assertEqual(usage["database"], 1000)
        self.assertEqual(usage["thumbnails"], 500)
        self.assertEqual(usage["cache"], 5000 + 700 + 400 + 60)        # only the old CMP temp folder counts
        self.assertEqual(usage["other"], 111 + 222 + 9000 + 50)
        self.assertEqual(usage["total"], sum(usage[k] for k in ("database", "thumbnails", "cache", "other")))

    def test_clean_only_caches(self):
        from app.services import data_storage

        data, temp = self._tree()
        result = data_storage.clean_cache(data, temp)
        self.assertEqual(result, {"freed": 5000 + 700 + 400 + 60, "skipped": 0})
        for keep in ("creators.db", "video_thumbnails/a.jpg", "WebView2/EBWebView/Default/Network/Cookies",
                     "gemini_chrome_profile/Default/Login Data", "local_ai_models/vram8/m.gguf", "settings.ini"):
            self.assertTrue(os.path.isfile(os.path.join(data, *keep.split("/"))), keep)
        self.assertTrue(os.path.isdir(os.path.join(data, "WebView2", "EBWebView", "Default", "Cache")))  # emptied
        self.assertFalse(os.path.exists(os.path.join(temp, "cmp_lai_old")))
        self.assertTrue(os.path.isdir(os.path.join(temp, "cmp_lai_new")))       # maybe in use: kept
        self.assertTrue(os.path.isdir(os.path.join(temp, "someone_else")))      # not CMP's
        self.assertEqual(data_storage.fmt_size(720 * 10 ** 6), "720 MB")


if __name__ == "__main__":
    unittest.main()
