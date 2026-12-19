"""Tests for v1.49.0 (Settings > Download redesign + Clipro caption pipeline):

- Scrape filter: Max views and Type removed (old saved keys ignored), popover form without them.
- Downloads: Resolution (yt-dlp format sort), Folder structure (creator_folder), settings saved at once.
- Caption pipeline (app/services/captions.py): 1 Original -> 2 DeepSeek (retry) -> 3 Gemini (video, DeepSeek format
  repair) -> 4 Local AI -> cleaned original; steps on / off; AI off; empty caption goes straight to Gemini; the
  download job hands the video file to the pipeline (old 2-argument caption functions still work).
- Keys: DPAPI / memory only (never plain text in settings.ini), v1.44 DeepSeek key migration, Ready pill states.
- api_balance (fake opener), gemini_caption parsing (markers, account label), local_ai detection / status.
- UI: Video Selection & Filters, Downloads, Caption card (steps, key fields, Advanced + Local AI dropdowns, Gemini
  account row), two columns wide / one narrow.

Temp CMP_DATA_DIR only; no network, no browser (every API / Gemini / GPU call is faked).
"""

import os as _cmp_os  # v1.56.1: cmp_* temp folders of this module are removed when the tests end
import sys as _cmp_sys
_cmp_sys.path.insert(0, _cmp_os.path.dirname(_cmp_os.path.abspath(__file__)))
import _temp_cleanup  # noqa: E402,F401
import io
import json
import os
import sys
import tempfile
import time
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
if not os.environ.get("CMP_DATA_DIR"):
    os.environ["CMP_DATA_DIR"] = tempfile.mkdtemp(prefix="cmp_tests_v160_")
os.environ.setdefault("CMP_OFFLINE_MEDIA", "1")
os.environ.setdefault("CMP_NO_YTDLP_UPDATE", "1")
if sys.platform == "win32":
    os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(os.environ.get("WINDIR", r"C:\\Windows"), "Fonts"))

from PySide6.QtWidgets import QApplication  # noqa: E402

from app.services import captions, download_settings as ds  # noqa: E402

MESSY = "so this is what i do every morning... you guys asked lol"
CLEAN = "Silk press transformation on natural hair ✨ #silkpress #naturalhair #hair"
GOOD = "Morning routine for healthy curls 🌿 | #curls #naturalhair #routine"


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


class Fresh(unittest.TestCase):
    """Every test starts with empty settings."""

    def setUp(self):
        from app import gemini_config

        settings = gemini_config._settings()
        settings.clear()
        settings.sync()
        ds._memory_secrets.clear()
        ds._memory_key = ""
        self.video = Path(tempfile.mkdtemp(prefix="cmp_v160_vid_")) / "yt_abc.mp4"
        self.video.write_bytes(b"\x00" * 2048)


def _settings(**changes):
    base = dict(enabled=True, deepseek_key="sk-test", gemini_on=True, local_ai_on=True, gemini_retries=0)
    base.update(changes)
    return ds.CaptionSettings(**base)


# --------------------------------------------------------------------------- scrape filter
class FilterTests(Fresh):
    def test_max_views_and_type_are_gone_and_old_keys_ignored(self):
        from app.services import scrape_filter as sf

        self.assertNotIn("max_views", sf.ScrapeFilter().to_dict())
        self.assertNotIn("kind", sf.ScrapeFilter().to_dict())
        sf._set("scrape/default_filter", json.dumps({"top_n": 40, "max_views": 900, "kind": "shorts", "min_views": 5}))
        loaded = sf.default_filter()
        self.assertEqual((loaded.top_n, loaded.min_views, loaded.kind), (40, 5, "both"))
        self.assertTrue(loaded.passes(10_000_000, None))
        self.assertEqual(sf.full_scan_of(loaded), sf.FULL_SCRAPE)

    def test_popover_form_has_no_max_views_or_type(self):
        _app()
        from app.widgets.scrape_filter_ui import ScrapeFilterForm, ScrapeFilterPopover

        form = ScrapeFilterForm(compact=True)
        self.assertEqual(set(form.fields), {"max_videos", "min_views", "min_likes"})
        self.assertFalse(hasattr(form, "kind"))
        popover = ScrapeFilterPopover()
        labels = [w.text() for w in popover.findChildren(__import__("PySide6.QtWidgets").QtWidgets.QLabel)]
        self.assertNotIn("Type:", labels)
        self.assertNotIn("Max views", labels)


# --------------------------------------------------------------------------- downloads
class DownloadSettingsTests(Fresh):
    def test_resolution_setting_and_format_sort(self):
        from app.services import downloader

        self.assertEqual(ds.resolution(), "1080")
        opts = downloader.build_ydl_opts("youtube", tempfile.gettempdir())
        self.assertEqual(opts["format_sort"][0], "res:1080")
        self.assertIn("fps", opts["format_sort"])
        ds.set_resolution("720")
        # v1.56.0: with ffmpeg TikTok / Instagram / Facebook use Clipro's format strings (test_v168); without ffmpeg
        # (no merge) the single-file format keeps the res:N sort
        with mock.patch.object(downloader, "ffmpeg_path", return_value=""):
            self.assertEqual(downloader.build_ydl_opts("tiktok", tempfile.gettempdir())["format_sort"], ["res:720"])
        with mock.patch.object(downloader, "ffmpeg_path", return_value="ffmpeg.exe"):
            self.assertEqual(downloader.build_ydl_opts("tiktok", tempfile.gettempdir())["format"],
                             downloader.CLIPRO_FORMATS[("tiktok", "720")])
        ds.set_resolution("best")
        self.assertNotIn("format_sort", downloader.build_ydl_opts("tiktok", tempfile.gettempdir()))
        self.assertEqual(downloader.build_ydl_opts("youtube", tempfile.gettempdir())["format_sort"][0], "res")
        ds.set_resolution("4k")
        self.assertEqual(ds.resolution(), "1080")

    def test_folder_structure(self):
        from app.services import download_paths as dp

        self.assertEqual(ds.folder_structure(), "asset_creator")
        master = Path("M")
        self.assertEqual(dp.creator_folder(master, "Hair", "@kim"), master / "Hair" / "@kim")
        self.assertEqual(dp.creator_folder(master, "Hair", "kim", "creator"), master / "@kim")
        self.assertEqual(dp.creator_folder(master, "Hair", "kim", "asset"), master / "Hair")
        self.assertEqual(dp.creator_folder(master, "", "kim", "asset"), master / dp.UNASSIGNED)
        ds.set_folder_structure("creator")
        self.assertEqual(ds.folder_structure(), "creator")
        ds.set_folder_structure("nope")
        self.assertEqual(ds.folder_structure(), "asset_creator")


# --------------------------------------------------------------------------- caption pipeline
class PipelineTests(Fresh):
    def test_clean_caption_is_finished_by_step_1(self):
        calls = []
        result = captions.make_caption(CLEAN, _settings(), ai=lambda *a: calls.append(a) or GOOD, video=str(self.video))
        self.assertEqual((result.source, result.layer, result.route), ("rules", "original", "1"))
        self.assertEqual(calls, [])

    def test_original_off_goes_to_deepseek(self):
        result = captions.make_caption(CLEAN, _settings(original_on=False), ai=lambda *a: GOOD)
        self.assertEqual((result.source, result.layer, result.text), ("ai", "deepseek", GOOD))

    def test_deepseek_retry_with_the_error(self):
        answers = iter(["just a sentence without format", GOOD])
        prompts = []

        def fake(_settings, _system, user):
            prompts.append(user)
            return next(answers)

        result = captions.make_caption(MESSY, _settings(), ai=fake)
        self.assertEqual((result.layer, result.text), ("deepseek", GOOD))
        self.assertEqual(len(prompts), 2)
        self.assertIn("Your previous answer was", prompts[1])

    def test_unclear_goes_to_gemini_then_local_ai(self):
        gem_calls, local_calls = [], []

        def gemini(video, prompt, settings, cancel, log=None):
            gem_calls.append((video, prompt))
            return GOOD

        result = captions.make_caption(MESSY, _settings(), ai=lambda *a: "UNCLEAR", video=str(self.video), gemini=gemini,
                                       local=lambda *a: local_calls.append(a) or GOOD)
        self.assertEqual((result.layer, result.route, result.text), ("gemini", "1>2>3", GOOD))
        self.assertEqual(gem_calls[0][0], str(self.video))
        self.assertIn("Watch this video", gem_calls[0][1])
        self.assertEqual(local_calls, [])

        def login_error(*_a, **_k):
            from app.services.gemini_caption import LoginRequired

            raise LoginRequired("not logged in")

        result = captions.make_caption(MESSY, _settings(), ai=lambda *a: "UNCLEAR", video=str(self.video),
                                       gemini=login_error, local=lambda *a: GOOD)
        self.assertEqual((result.layer, result.route), ("local_ai", "1>2>3>4"))

    def test_everything_fails_keeps_the_cleaned_original_with_notes(self):
        result = captions.make_caption(MESSY + " https://x.co/a", _settings(), ai=lambda *a: "UNCLEAR",
                                       video=str(self.video), gemini=lambda *a, **k: "nonsense",
                                       local=lambda *a: (_ for _ in ()).throw(RuntimeError("model not downloaded")))
        self.assertEqual(result.source, "original")
        self.assertNotIn("https://", result.text)
        self.assertIn("DeepSeek: caption unclear", result.note)
        self.assertIn("Local AI: model not downloaded", result.note)
        self.assertNotIn("sk-test", result.note)

    def test_gemini_wrong_format_is_repaired_by_deepseek(self):
        answers = iter(["UNCLEAR", GOOD])
        result = captions.make_caption(MESSY, _settings(local_ai_on=False), ai=lambda *a: next(answers),
                                       video=str(self.video),
                                       gemini=lambda *a, **k: "A girl shows her morning curl routine with products")
        self.assertEqual((result.layer, result.text), ("gemini", GOOD))

    def test_steps_off_ai_off_and_no_key(self):
        off = captions.make_caption(MESSY, _settings(enabled=False), ai=lambda *a: GOOD)
        self.assertEqual((off.source, off.note), ("original", "AI captions are off"))
        nokey = captions.make_caption(MESSY, _settings(deepseek_key="", gemini_on=False, local_ai_on=False))
        self.assertIn("DeepSeek: no API key", nokey.note)
        gem_off = captions.make_caption(MESSY, _settings(deepseek_on=False, gemini_on=False, local_ai_on=False),
                                        ai=lambda *a: GOOD)
        self.assertEqual(gem_off.source, "original")
        self.assertIn("Gemini off", gem_off.note)

    def test_empty_caption_skips_deepseek_and_uses_the_video(self):
        calls = []
        result = captions.make_caption("", _settings(), ai=lambda *a: calls.append(1) or GOOD, video=str(self.video),
                                       gemini=lambda *a, **k: GOOD)
        self.assertEqual((result.layer, calls), ("gemini", []))
        self.assertEqual(captions.make_caption("", _settings()).source, "none")         # no video: nothing to do

    def test_download_job_hands_the_video_to_the_pipeline(self):
        from app.services import download_queue as dq

        result_obj = mock.Mock(ok=True, path=str(self.video), original_caption=MESSY, already=False, error="")
        seen = {}

        def new_style(raw, settings, video="", cancel=None):
            seen.update(raw=raw, video=video, cancel=cancel)
            return captions.CaptionResult(GOOD, "ai", raw, "", "gemini")

        job = dq.DownloadJob(1, "https://x", str(self.video.parent))
        out = dq.run_job(job, download_fn=lambda *a, **k: result_obj, caption_fn=new_style, settings=_settings(),
                         robust=False)
        self.assertEqual((out.caption, seen["video"]), (GOOD, str(self.video)))
        out = dq.run_job(job, download_fn=lambda *a, **k: result_obj, robust=False, settings=_settings(),
                         caption_fn=lambda raw, settings: captions.CaptionResult("old", "rules", raw))
        self.assertEqual(out.caption, "old")


# --------------------------------------------------------------------------- keys + settings
class KeyTests(Fresh):
    def test_secrets_never_plain_and_legacy_deepseek_key(self):
        ds.save_secret("deepseek", "sk-deep-1234567890abcdef")
        ds.save_secret("external", "sk-or-ext-1234567890")
        ini = Path(os.environ["CMP_DATA_DIR"]) / "settings.ini"
        text = ini.read_text(encoding="utf-8", errors="ignore") if ini.exists() else ""
        self.assertNotIn("sk-deep-1234567890abcdef", text)
        self.assertNotIn("sk-or-ext-1234567890", text)
        self.assertEqual(ds.secret("deepseek"), "sk-deep-1234567890abcdef")
        self.assertEqual(ds.caption_settings().external_key, "sk-or-ext-1234567890")
        ds.save_secret("deepseek", "")
        ds._set("captions/provider", "DeepSeek")
        ds.save_api_key("sk-legacy-1234567890")
        self.assertEqual(ds.secret("deepseek"), "sk-legacy-1234567890")         # v1.44 key works as DeepSeek key
        self.assertEqual(ds.caption_settings().effective_deepseek_key, "sk-legacy-1234567890")

    def test_ready_states_and_saved_values(self):
        self.assertEqual(ds.caption_settings().ready_state(), ("Add DeepSeek key", "warn"))
        ds.save_secret("deepseek", "sk-x")
        self.assertEqual(ds.caption_settings().ready_state(), ("Ready", "ok"))
        for step in ("deepseek", "gemini", "local_ai"):
            ds.set_step_enabled(step, False)
        self.assertEqual(ds.caption_settings().ready_state(), ("Rules only", "warn"))
        ds.set_caption_value("enabled", False)
        self.assertEqual(ds.caption_settings().ready_state(), ("Off", "muted"))
        ds.set_caption_value("limit", 5000)
        ds.set_caption_value("wait", 5)
        ds.set_caption_value("retries", 9)
        settings = ds.caption_settings()
        self.assertEqual((settings.limit, settings.gemini_wait, settings.gemini_retries), (2200, 5, 1))
        self.assertFalse(ds.step_enabled("local_ai") or settings.local_ai_on)


# --------------------------------------------------------------------------- api balance (fake opener)
class _Response(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


def _opener(routes):
    def opener(request, timeout=0):
        answer = routes[request.full_url]
        if isinstance(answer, int):
            raise urllib.error.HTTPError(request.full_url, answer, "x", {}, None)
        assert request.get_header("Authorization").startswith("Bearer ")
        return _Response(json.dumps(answer).encode())
    return opener


class BalanceTests(unittest.TestCase):
    def test_deepseek_openrouter_auto_and_errors(self):
        from app.services import api_balance as ab

        routes = {ab.DEEPSEEK_BALANCE_URL: {"is_available": True, "balance_infos": [
                      {"currency": "CNY", "total_balance": "3.10"}, {"currency": "USD", "total_balance": "1.41"}]},
                  ab.OPENROUTER_CREDITS_URL: {"data": {"total_credits": 10, "total_usage": 5.1}},
                  ab.DEEPSEEK_MODELS_URL: {"data": [{"id": "deepseek-flash"}]}}
        self.assertEqual(ab.fetch_balance("sk-1", "deepseek", opener=_opener(routes))[0], "$1.41")
        self.assertEqual(ab.fetch_balance("sk-or-1", "auto", opener=_opener(routes))[0], "$4.90")
        message, models, balance = ab.test_deepseek_key("sk-1", "deepseek-flash", opener=_opener(routes))
        self.assertEqual((models, balance), (["deepseek-flash"], "$1.41"))
        routes[ab.DEEPSEEK_BALANCE_URL] = 401
        self.assertEqual(ab.fetch_balance("sk-1", "auto", opener=_opener(routes))[0], "$4.90")    # falls to OpenRouter
        routes[ab.OPENROUTER_CREDITS_URL] = 401
        with self.assertRaises(ab.BalanceError) as caught:
            ab.fetch_balance("sk-secret-value", "auto", opener=_opener(routes))
        self.assertIn("invalid API key", str(caught.exception))
        self.assertNotIn("sk-secret-value", str(caught.exception))
        with self.assertRaises(ab.BalanceError):
            ab.fetch_balance("  ")


# --------------------------------------------------------------------------- Gemini helpers
class GeminiHelperTests(Fresh):
    def test_markers_clean_caption_and_account_label(self):
        from app.services import gemini_caption as gc

        vid = gc.video_id(str(self.video))
        self.assertRegex(vid, r"^V[0-9A-F]{8}$")
        self.assertIn(f"CAPTION_START_{vid}", gc.marker_rule(vid))
        text = f"Here you go!\n**CAPTION_START_{vid}** {GOOD} **CAPTION_END_{vid}**"
        self.assertEqual(gc.find_marked(text, vid), GOOD)
        self.assertEqual(gc.find_marked_complete(text, vid), GOOD)
        self.assertEqual(gc.find_marked(f"CAPTION_START_{vid} {GOOD}", vid), GOOD)      # END missing
        self.assertEqual(gc.clean_caption("Sure! Here is a caption:\n**Title:**\n" + GOOD), GOOD)
        self.assertTrue(gc.is_gemini_error("Something went wrong. Try again later.", vid))
        self.assertEqual(gc.parse_account_label("Google Account: Aziz Tech\n(aziz@gmail.com)"),
                         ("Aziz Tech", "aziz@gmail.com"))
        self.assertEqual(gc.parse_account_label("Google Account: Solo"), ("Solo", ""))

    def test_not_signed_in_skips_the_browser(self):
        from app.services import gemini_caption as gc

        with mock.patch("app.services.gemini_web._launch") as launch:
            with self.assertRaises(gc.LoginRequired):
                gc.caption_video(str(self.video), "prompt")
        launch.assert_not_called()
        self.assertEqual(gc.saved_account(), {})


# --------------------------------------------------------------------------- Local AI
class LocalAITests(Fresh):
    def test_gpu_parsing_tiers_and_status(self):
        from app.services import local_ai as la

        gpus = la.parse_nvidia_smi("NVIDIA GeForce RTX 4060, 8188\n")
        self.assertEqual((gpus[0].vendor, round(gpus[0].vram_gib)), ("nvidia", 8))
        reg = ("HKEY_LOCAL\\0000\n    DriverDesc    REG_SZ    AMD Radeon RX 7800 XT\n"
               "HKEY_LOCAL\\0000\n    HardwareInformation.qwMemorySize    REG_QWORD    0x400000000\n")
        merged = la._merge_reg(reg.split("HKEY_LOCAL\\0000\n    Hard")[0],
                               "HKEY_LOCAL\\0000\n    HardwareInformation.qwMemorySize    REG_QWORD    0x400000000\n")
        self.assertEqual((merged[0].vendor, round(merged[0].vram_gib)), ("amd", 16))
        self.assertIsNone(la.tier_for_vram(4))
        self.assertEqual(la.tier_for_vram(12).key, "vram12")
        unsupported = la.status("", la.check_hardware(gpus=[]))
        self.assertEqual((unsupported.state, unsupported.text), ("unsupported", "Not supported"))
        check = la.check_hardware(gpus=gpus)
        missing = la.status("", check)
        self.assertEqual((missing.state, missing.text), ("not_installed", "Not installed"))
        self.assertTrue(missing.folder.endswith("local_ai_models"))
        with mock.patch.object(la, "tier_installed", return_value=True), \
                mock.patch.object(la, "server_exe", return_value="llama-server.exe"):
            self.assertEqual(la.status("D:\\models", check).state, "ready")
        with mock.patch.object(la, "tier_installed", return_value=True), mock.patch.object(la, "server_exe",
                                                                                          return_value=None):
            self.assertEqual(la.status("D:\\models", check).text, "Runtime missing")


# --------------------------------------------------------------------------- UI
class CaptionCardTests(Fresh):
    def test_steps_keys_ready_pill_and_dropdowns(self):
        _app()
        from app.widgets.caption_card_ui import CaptionCard

        card = CaptionCard()
        card.resize(760, 640)
        card.show()
        _pump()
        self.assertEqual(list(card.steps), ["original", "deepseek", "gemini", "local_ai"])
        self.assertEqual([b.switch.isChecked() for b in card.steps.values()], [True, True, True, False])
        self.assertEqual(card.ready_pill.text(), "●  Add DeepSeek key")
        card.deepseek_field.edit.setText("sk-ui-123")
        card.deepseek_field.edit.editingFinished.emit()
        self.assertEqual(ds.secret("deepseek"), "sk-ui-123")
        self.assertEqual(card.ready_pill.text(), "●  Ready")
        self.assertEqual(card.deepseek_field.edit.echoMode(), card.deepseek_field.edit.EchoMode.Password)
        card.deepseek_field.toggle_eye()
        self.assertEqual(card.deepseek_field.edit.echoMode(), card.deepseek_field.edit.EchoMode.Normal)
        card.steps["local_ai"].switch.click()
        self.assertTrue(ds.step_enabled("local_ai"))
        card.deepseek_field._on_result("balance", ("$1.41", "DeepSeek balance: 1.41 USD"))
        self.assertEqual(card.deepseek_field.balance_button.text(), " $1.41")
        card.deepseek_field._on_result("test", RuntimeError("DeepSeek: invalid API key (401)"))
        self.assertEqual(card.deepseek_field.balance_button.property("state"), "err")
        with mock.patch("app.services.api_balance.fetch_balance", return_value=("$2.00", "x")) as fetch:
            card.deepseek_field.refresh_balance()
            for _ in range(50):
                _pump(1)
                if card.deepseek_field.balance_button.text() == " $2.00":
                    break
        fetch.assert_called_once()
        # Advanced
        card.toggle_advanced()
        _pump()
        self.assertTrue(card.advanced.isVisible())
        card.advanced.limit_field.setText("9999")
        card.advanced.limit_field.editingFinished.emit()
        self.assertEqual(ds.caption_value("limit"), 2200)
        card.advanced.retry_combo.setCurrentIndex(card.advanced.retry_combo.findData(3))
        self.assertEqual(ds.caption_value("retries"), 3)
        card.advanced.enabled_switch.click()
        self.assertFalse(ds.caption_value("enabled"))
        self.assertEqual(card.ready_pill.text(), "●  Off")
        card.advanced.prompt_edit.setPlainText("Keep it short")
        self.assertEqual(ds.caption_value("prompt"), "Keep it short")
        card.advanced.hide()
        # Local AI dropdown (status shown without a GPU check)
        from app.services import local_ai as la

        card.local_menu._show("status", la.Status("not_installed", "Not installed", "GPU: RTX 4060 · 8 GB VRAM",
                                                  "Qwen3-VL 8B (Q4)", "D:\\m", "No model"))
        self.assertEqual(card.local_menu.status_pill.text(), "●  Not installed")
        self.assertIn("RTX 4060", card.local_menu.gpu_label.text())
        # Gemini account row
        self.assertTrue(card.signed_out.isVisibleTo(card))
        card.show_account(True, {"name": "Aziz Tech", "email": "aziz@gmail.com", "avatar": ""})
        self.assertTrue(card.account_box.isVisibleTo(card))
        self.assertEqual((card.account_name.text(), card.account_email.text()), ("Aziz Tech", "aziz@gmail.com"))
        card._on_result("logout", None)
        self.assertFalse(card.account_box.isVisibleTo(card))
        card.close()


class DownloadTabTests(Fresh):
    def test_cards_save_and_columns(self):
        _app()
        from app.services import scrape_filter as sf
        from app.widgets.download_settings_ui import DownloadTabPanel

        panel = DownloadTabPanel()
        panel.resize(1700, 1100)
        panel.show()
        _pump()
        card = panel.filter_card
        self.assertEqual(set(card.fields), {"max_videos", "min_views", "min_likes"})
        self.assertFalse(card.fields["max_videos"].isEnabled())                  # Top videos: no Max videos
        card.all_option.clicked.emit()
        self.assertTrue(card.fields["max_videos"].isEnabled())
        card.fields["max_videos"].setText("50")
        card.fields["min_views"].setText("10K")
        card.sort.buttons[sf.SORT_VIEWS].click()
        panel.save_button.click()
        saved = sf.default_filter()
        self.assertEqual((saved.mode, saved.max_videos, saved.min_views, saved.sort), (sf.ALL, 50, 10_000, "views"))
        self.assertEqual(panel.saved_label.text(), "Saved")
        card.resolution_combo.setCurrentIndex(card.resolution_combo.findData("720"))
        self.assertEqual(ds.resolution(), "720")
        downloads = panel.downloads_card
        downloads.structure_combo.setCurrentIndex(downloads.structure_combo.findData("creator"))
        self.assertEqual(ds.folder_structure(), "creator")
        self.assertIn("<@creator>", downloads.structure_hint.text())
        self.assertEqual(panel._columns, 2)
        self.assertEqual(panel.grid.getItemPosition(panel.grid.indexOf(panel.captions_card))[:2], (0, 1))
        panel.resize(1000, 1100)
        _pump()
        self.assertEqual(panel._columns, 1)
        self.assertEqual(panel.grid.getItemPosition(panel.grid.indexOf(panel.captions_card))[:2], (2, 0))
        labels = [w.text() for w in panel.findChildren(__import__("PySide6.QtWidgets").QtWidgets.QLabel)]
        for gone in ("Max views", "Type", "yt-dlp engine", "Per-asset override"):
            self.assertNotIn(gone, labels)
        panel.close()


if __name__ == "__main__":
    unittest.main()
