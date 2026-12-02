"""Smoke tests for Creator Manager Pro.

Run from the project root:  python -m unittest discover -s tests -v
(RUN_TESTS.bat does this automatically.)

These tests never open a visible window and never create a WebView2 browser:
the GUI test uses Qt's "offscreen" platform and only builds the main window.
"""

import compileall
import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
if sys.platform == "win32":  # offscreen Qt has no font dir; use Windows fonts (silences QFontDatabase warning)
    os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(os.environ.get("WINDIR", r"C:\\Windows"), "Fonts"))

try:  # Qt needs native libraries; on Windows with requirements installed this always works.
    import PySide6.QtWebView  # noqa: F401
    import PySide6.QtWidgets  # noqa: F401

    QT_ERROR = ""
except ImportError as error:  # pragma: no cover - depends on the machine
    QT_ERROR = str(error)

requires_qt = unittest.skipIf(bool(QT_ERROR), f"Qt not available on this machine: {QT_ERROR}")


class SyntaxTests(unittest.TestCase):
    def test_all_python_files_compile(self):
        ok = compileall.compile_dir(str(ROOT / "app"), quiet=1, force=True)
        self.assertTrue(ok, "One or more files under app/ have syntax errors")
        self.assertTrue(compileall.compile_file(str(ROOT / "main.py"), quiet=1, force=True))


class DataTests(unittest.TestCase):
    def test_navigation_keys(self):
        from app.data.sample_data import NAVIGATION

        keys = [key for key, _label, _icon in NAVIGATION]
        for required in ("dashboard", "creators", "videos", "assets", "settings"):
            self.assertIn(required, keys)
        self.assertEqual(len(keys), len(set(keys)), "Duplicate navigation keys")

    def test_demo_records_exist(self):
        from app.data.asset_data import ASSET_PLATFORMS
        from app.data.sample_data import CREATOR_PLATFORMS, CREATOR_RECORDS
        from app.data.video_data import VIDEO_RECORDS

        self.assertTrue(CREATOR_RECORDS)
        self.assertTrue(VIDEO_RECORDS)
        self.assertEqual(set(ASSET_PLATFORMS), set(CREATOR_PLATFORMS))

    def test_format_helpers(self):
        from app.data.asset_data import format_count, format_money

        self.assertIsInstance(format_count(1500), str)
        self.assertIsInstance(format_money(2500), str)


@requires_qt
class CookieParsingTests(unittest.TestCase):
    def test_rejects_empty(self):
        from app.instagram_session import CookieFormatError, _parse_cookies

        with self.assertRaises(CookieFormatError):
            _parse_cookies("   ")

    def test_parses_json_array(self):
        from app.instagram_session import _parse_cookies

        entries = _parse_cookies('[{"domain": ".instagram.com", "name": "sessionid", "value": "x"}]')
        self.assertEqual(entries[0]["name"], "sessionid")

    def test_domain_allow_list(self):
        from app.instagram_session import _allowed_instagram_domain

        self.assertTrue(_allowed_instagram_domain(".instagram.com"))
        self.assertTrue(_allowed_instagram_domain("www.instagram.com"))
        self.assertFalse(_allowed_instagram_domain("evil-instagram.com"))
        self.assertFalse(_allowed_instagram_domain("example.com"))


@requires_qt
class GeminiConfigTests(unittest.TestCase):
    def test_key_shape_check(self):
        from app.gemini_config import looks_like_api_key

        self.assertFalse(looks_like_api_key(""))
        self.assertFalse(looks_like_api_key("short"))
        self.assertFalse(looks_like_api_key("AIza" + "x" * 20 + " " + "y" * 14))
        self.assertTrue(looks_like_api_key("AIza" + "x" * 35))

    def test_parse_models_response(self):
        from app.gemini_config import parse_models_response

        payload = {
            "models": [
                {"name": "models/gemini-2.5-flash", "supportedGenerationMethods": ["generateContent"]},
                {"name": "models/text-embedding-004", "supportedGenerationMethods": ["embedContent"]},
                {"name": "models/gemini-2.5-pro", "supportedGenerationMethods": ["generateContent", "countTokens"]},
            ]
        }
        self.assertEqual(parse_models_response(payload), ["gemini-2.5-flash", "gemini-2.5-pro"])
        self.assertEqual(parse_models_response({}), [])

    def test_invalid_key_rejected_without_network(self):
        from app.gemini_config import verify_api_key

        ok, _message, models = verify_api_key("not a key")
        self.assertFalse(ok)
        self.assertEqual(models, [])

    def test_auto_model_resolves(self):
        from app.gemini_config import AUTO_MODEL, DEFAULT_MODELS, resolve_model

        self.assertEqual(resolve_model(AUTO_MODEL), DEFAULT_MODELS[0])
        self.assertEqual(resolve_model("gemini-2.5-pro"), "gemini-2.5-pro")


@requires_qt
class GuiSmokeTests(unittest.TestCase):
    """Builds the main window offscreen and visits every page."""

    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication

        cls.app = QApplication.instance() or QApplication(sys.argv[:1])
        stylesheet = ROOT / "app" / "styles" / "theme.qss"
        cls.app.setStyleSheet(stylesheet.read_text(encoding="utf-8"))

    def test_main_window_builds_and_navigates(self):
        from app.data.sample_data import NAVIGATION
        from app.main_window import MainWindow

        window = MainWindow()
        try:
            for key, _label, _icon in NAVIGATION:
                window.navigate(key)
                self.app.processEvents()
                self.assertEqual(window.stack.currentIndex(), window.pages[key])
            for width in (900, 1280, 1680):
                window.resize(width, 800)
                self.app.processEvents()
        finally:
            window.close()
            window.deleteLater()
            self.app.processEvents()

    def test_platform_accounts_redesign(self):
        from PySide6.QtWidgets import QPushButton

        from app.pages.settings import SettingsPageContainer
        from app.widgets.gemini_card import GeminiCard

        container = SettingsPageContainer()
        container.show()  # offscreen: needed so resize events reach the page
        try:
            page = container.page
            self.assertEqual(set(page.platform_cards), {"instagram", "tiktok", "youtube", "facebook"})
            self.assertIsInstance(page.gemini_card, GeminiCard)
            for card in page.platform_cards.values():
                texts = {button.text().strip() for button in card.findChildren(QPushButton)}
                for removed in ("Preview", "Download", "Upload"):
                    self.assertNotIn(removed, texts)
                for required in ("Paste Cookies", "Import File", "Test", "Save", "Clear"):
                    self.assertIn(required, texts)
                self.assertFalse(card.details.isVisibleTo(card))
                card.set_expanded(True)
                self.assertTrue(card.details.isVisibleTo(card))
                card.set_expanded(False)
            for width in (900, 1280, 1680):
                container.resize(width, 900)
                self.app.processEvents()
            container.resize(1680, 900)
            self.app.processEvents()
            section = page.platform_section.cards_grid
            self.assertEqual(section.getItemPosition(section.indexOf(page.platform_cards["facebook"]))[:2], (1, 1))
        finally:
            container.close()
            container.deleteLater()
            self.app.processEvents()


if __name__ == "__main__":
    unittest.main(verbosity=2)
