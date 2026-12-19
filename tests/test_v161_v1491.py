"""Tests for v1.49.1: the External API key is a real BACKUP for step 2 (DeepSeek) of the caption pipeline.

- DeepSeek fails (no key, HTTP error / 402 no balance, timeout) -> the same rewrite runs through the External API key
  (layer "external", route "...>2b"), the note records the provider; both fail -> Gemini (then Local AI).
- DeepSeek "UNCLEAR" / unusable answer is NOT a failure: straight to Gemini as before (no External call).
- ``call_external`` routing with a fake urlopen: "sk-or-" -> OpenRouter; other keys -> DeepSeek endpoint, then
  OpenRouter on 401/403; ``captions/external_base_url`` -> that OpenAI-compatible endpoint. Keys never in notes / logs.
- Gemini wrong-format repair falls back to the External API when DeepSeek fails.
- Ready pill + Caption card step 2 sub line ("backup: External API" only when that key is saved).

Temp CMP_DATA_DIR only; no network (every API call is faked).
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
    os.environ["CMP_DATA_DIR"] = tempfile.mkdtemp(prefix="cmp_tests_v161_")
os.environ.setdefault("CMP_OFFLINE_MEDIA", "1")
os.environ.setdefault("CMP_NO_YTDLP_UPDATE", "1")
if sys.platform == "win32":
    os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(os.environ.get("WINDIR", r"C:\\Windows"), "Fonts"))

from PySide6.QtWidgets import QApplication  # noqa: E402

from app.services import captions, download_settings as ds  # noqa: E402

MESSY = "so this is what i do every morning... you guys asked lol"
GOOD = "Morning routine for healthy curls 🌿 | #curls #naturalhair #routine"
GOOD2 = "Easy curl routine every morning 🌿 | #curls #naturalhair #routine"
DS_KEY = "sk-ds-SECRET-111"
EXT_KEY = "sk-or-SECRET-222"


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


def _settings(**changes):
    base = dict(enabled=True, deepseek_key=DS_KEY, external_key=EXT_KEY, gemini_on=True, local_ai_on=False,
                gemini_retries=0)
    base.update(changes)
    return ds.CaptionSettings(**base)


def _fail(code):
    def fake(*_a):
        raise captions.CaptionAIError(f"HTTP {code} (insufficient balance)" if code == 402 else f"HTTP {code}")
    return fake


class _Resp(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *_a):
        return False


def _answer(text):
    return json.dumps({"choices": [{"message": {"content": text}}]}).encode()


class FakeNet:
    """urlopen stand-in: routes = {url: text answer | HTTP code int | exception}; records (url, auth, body)."""

    def __init__(self, routes):
        self.routes, self.calls = routes, []

    def __call__(self, request, timeout=None):
        url = request.full_url
        self.calls.append((url, request.get_header("Authorization"), json.loads(request.data.decode())))
        result = self.routes[url]
        if isinstance(result, BaseException):
            raise result
        if isinstance(result, int):
            raise urllib.error.HTTPError(url, result, "err", {}, io.BytesIO(b"{}"))
        return _Resp(_answer(result))


class Fresh(unittest.TestCase):
    def setUp(self):
        from app import gemini_config

        settings = gemini_config._settings()
        settings.clear()
        settings.sync()
        ds._memory_secrets.clear()
        ds._memory_key = ""
        self.video = Path(tempfile.mkdtemp(prefix="cmp_v161_vid_")) / "yt_abc.mp4"
        self.video.write_bytes(b"\x00" * 2048)


# --------------------------------------------------------------------------- pipeline with fake callers
class BackupPipelineTests(Fresh):
    def test_deepseek_fails_external_succeeds(self):
        ext_calls = []
        result = captions.make_caption(MESSY, _settings(), ai=_fail(402),
                                       external=lambda *a: ext_calls.append(a) or GOOD, video=str(self.video),
                                       gemini=lambda *a, **k: self.fail("Gemini must not run"))
        self.assertEqual((result.source, result.layer, result.text, result.route), ("ai", "external", GOOD, "1>2>2b"))
        self.assertIn("caption by External API", result.note)
        self.assertIn("DeepSeek failed: HTTP 402", result.note)
        self.assertEqual(len(ext_calls), 1)

    def test_deepseek_ok_records_provider_and_skips_external(self):
        result = captions.make_caption(MESSY, _settings(), ai=lambda *a: GOOD,
                                       external=lambda *a: self.fail("External must not run"))
        self.assertEqual((result.layer, result.route), ("deepseek", "1>2"))
        self.assertEqual(result.note, "caption by DeepSeek")

    def test_both_fail_go_to_gemini_then_local(self):
        result = captions.make_caption(MESSY, _settings(), ai=_fail(500), external=_fail(401), video=str(self.video),
                                       gemini=lambda *a, **k: GOOD2)
        self.assertEqual((result.layer, result.route, result.text), ("gemini", "1>2>2b>3", GOOD2))
        self.assertIn("caption by Gemini", result.note)
        self.assertIn("DeepSeek failed: HTTP 500", result.note)
        self.assertIn("External API failed: HTTP 401", result.note)

        def login_error(*_a, **_k):
            from app.services.gemini_caption import LoginRequired

            raise LoginRequired("not logged in")

        result = captions.make_caption(MESSY, _settings(local_ai_on=True), ai=_fail(402), external=_fail(402),
                                       video=str(self.video), gemini=login_error, local=lambda *a: GOOD2)
        self.assertEqual((result.layer, result.route), ("local_ai", "1>2>2b>3>4"))

    def test_both_fail_nothing_else_keeps_original(self):
        result = captions.make_caption(MESSY, _settings(gemini_on=False), ai=_fail(402), external=_fail(402))
        self.assertEqual((result.source, result.layer), ("original", ""))
        self.assertIn("External API failed", result.note)
        self.assertNotIn("SECRET", result.note)

    def test_no_deepseek_key_uses_external(self):
        result = captions.make_caption(MESSY, _settings(deepseek_key=""), external=lambda *a: GOOD)
        self.assertEqual((result.layer, result.route), ("external", "1>2b"))
        self.assertIn("DeepSeek: no API key", result.note)

    def test_unclear_is_not_a_failure(self):
        result = captions.make_caption(MESSY, _settings(), ai=lambda *a: "UNCLEAR",
                                       external=lambda *a: self.fail("External must not run"),
                                       video=str(self.video), gemini=lambda *a, **k: GOOD)
        self.assertEqual((result.layer, result.route), ("gemini", "1>2>3"))

    def test_no_external_key_keeps_old_route(self):
        result = captions.make_caption(MESSY, _settings(external_key=""), ai=_fail(402), video=str(self.video),
                                       gemini=lambda *a, **k: GOOD)
        self.assertEqual((result.layer, result.route), ("gemini", "1>2>3"))
        nokey = captions.make_caption(MESSY, _settings(deepseek_key="", external_key="", gemini_on=False))
        self.assertIn("DeepSeek: no API key", nokey.note)
        self.assertNotIn("External", nokey.note)

    def test_deepseek_step_off_means_no_external(self):
        result = captions.make_caption(MESSY, _settings(deepseek_on=False, gemini_on=False),
                                       external=lambda *a: self.fail("External must not run"))
        self.assertIn("DeepSeek off", result.note)

    def test_gemini_repair_falls_back_to_external(self):
        result = captions.make_caption(MESSY, _settings(), ai=_fail(402), external=iter_answers(["UNCLEAR", GOOD]),
                                       video=str(self.video),
                                       gemini=lambda *a, **k: "A girl shows her morning curl routine with products")
        self.assertEqual((result.layer, result.text), ("gemini", GOOD))


def iter_answers(answers):
    it = iter(answers)
    return lambda *a: next(it)


# --------------------------------------------------------------------------- real HTTP code with a fake network
class ExternalHttpTests(Fresh):
    def test_402_deepseek_then_openrouter_external(self):
        net = FakeNet({captions.DEEPSEEK_URL: 402, captions.OPENROUTER_URL: GOOD})
        with mock.patch("urllib.request.urlopen", net), self.assertLogs("cmp.captions", "INFO") as logs:
            result = captions.make_caption(MESSY, _settings(), gemini=lambda *a, **k: self.fail("no Gemini"))
        self.assertEqual((result.layer, result.text), ("external", GOOD))
        self.assertIn("caption by External API (OpenRouter)", result.note)
        self.assertIn("HTTP 402 (insufficient balance)", result.note)
        (u1, a1, _b1), (u2, a2, b2) = net.calls
        self.assertEqual((u1, a1), (captions.DEEPSEEK_URL, f"Bearer {DS_KEY}"))
        self.assertEqual((u2, a2, b2["model"]), (captions.OPENROUTER_URL, f"Bearer {EXT_KEY}", captions.OPENROUTER_MODEL))
        self.assertTrue(any("External API (OpenRouter)" in line for line in logs.output))
        for text in [result.note, *logs.output]:
            self.assertNotIn("SECRET", text)

    def test_timeout_then_external_deepseek_style_key(self):
        calls = []

        def route(request, timeout=None):
            calls.append(request.get_header("Authorization"))
            if request.get_header("Authorization") == f"Bearer {DS_KEY}":
                raise TimeoutError("timed out")
            return _Resp(_answer(GOOD))

        with mock.patch("urllib.request.urlopen", route):
            result = captions.make_caption(MESSY, _settings(external_key="sk-second-SECRET", gemini_on=False))
        self.assertEqual((result.layer, result.text), ("external", GOOD))
        self.assertIn("External API (DeepSeek)", result.note)
        self.assertIn("network error", result.note)
        self.assertEqual(calls, [f"Bearer {DS_KEY}", "Bearer sk-second-SECRET"])
        self.assertNotIn("SECRET", result.note)

    def test_auto_key_401_on_deepseek_goes_to_openrouter(self):
        net = FakeNet({captions.DEEPSEEK_URL: 401, captions.OPENROUTER_URL: GOOD})
        with mock.patch("urllib.request.urlopen", net):
            used = []
            text = captions.call_external(_settings(external_key="abc-SECRET"), "sys", "user", used)
        self.assertEqual((text, used), (GOOD, ["OpenRouter"]))
        self.assertEqual([c[0] for c in net.calls], [captions.DEEPSEEK_URL, captions.OPENROUTER_URL])
        net = FakeNet({captions.DEEPSEEK_URL: 402})
        with mock.patch("urllib.request.urlopen", net), self.assertRaises(captions.CaptionAIError) as error:
            captions.call_external(_settings(external_key="abc-SECRET"), "sys", "user")
        self.assertIn("402", str(error.exception))
        self.assertNotIn("SECRET", str(error.exception))
        self.assertEqual(len(net.calls), 1)          # 402 on DeepSeek is a real answer, not "wrong provider"

    def test_custom_openai_compatible_base_url(self):
        url = "https://llm.example.com/v1/chat/completions"
        net = FakeNet({url: GOOD})
        with mock.patch("urllib.request.urlopen", net):
            used = []
            text = captions.call_external(_settings(external_base_url="https://llm.example.com/v1/",
                                                    external_model="my-model"), "sys", "user", used)
        self.assertEqual((text, used, net.calls[0][2]["model"]), (GOOD, ["OpenAI-compatible"], "my-model"))
        with self.assertRaises(captions.CaptionAIError):
            captions.call_external(_settings(external_key=""), "s", "u")

    def test_settings_values_and_ready(self):
        ds.set_caption_value("external_base_url", " https://x.example/v1 ")
        ds.set_caption_value("external_model", "m1")
        ds.save_secret("external", "sk-or-ui")
        settings = ds.caption_settings()
        self.assertEqual((settings.external_base_url, settings.external_model, settings.external_key),
                         ("https://x.example/v1", "m1", "sk-or-ui"))
        self.assertEqual(settings.ready_state(), ("Ready", "ok"))          # DeepSeek key missing, backup saved
        ds.save_secret("external", "")
        self.assertEqual(ds.caption_settings().ready_state(), ("Add DeepSeek key", "warn"))


# --------------------------------------------------------------------------- Caption card
class CardTests(Fresh):
    def test_step2_sub_line_shows_backup_only_with_key(self):
        _app()
        from app.widgets.caption_card_ui import CaptionCard

        card = CaptionCard()
        card.resize(760, 640)
        card.show()
        _pump()
        step = card.steps["deepseek"]
        self.assertEqual(step.sub.text(), "≈Rs 0.04")
        self.assertNotIn("Backup", step.toolTip())
        card.external_field.edit.setText("sk-or-ui-1")
        card.external_field.edit.editingFinished.emit()
        self.assertEqual(ds.secret("external"), "sk-or-ui-1")
        self.assertEqual(step.sub.text(), "≈Rs 0.04 · backup: External API")
        self.assertIn("Backup", step.toolTip())
        self.assertEqual(card.ready_pill.text(), "●  Ready")
        self.assertIn("backup for step 2", card.external_field.toolTip())
        card.external_field.edit.setText("")
        card.external_field.edit.editingFinished.emit()
        self.assertEqual(step.sub.text(), "≈Rs 0.04")
        self.assertEqual(card.ready_pill.text(), "●  Add DeepSeek key")
        card.close()


if __name__ == "__main__":
    unittest.main()
