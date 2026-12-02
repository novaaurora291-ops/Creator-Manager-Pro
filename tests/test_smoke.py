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
# Never touch the owner's real creator database / photos from tests.
import tempfile  # noqa: E402

os.environ["CMP_DATA_DIR"] = tempfile.mkdtemp(prefix="cmp_tests_")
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


class InstagramParsingTests(unittest.TestCase):
    def test_username_from_url_and_handle(self):
        from app.services.instagram_profile import parse_instagram_username

        self.assertEqual(parse_instagram_username("https://www.instagram.com/Braid.Studio/"), "braid.studio")
        self.assertEqual(parse_instagram_username("instagram.com/braid_studio?igsh=x"), "braid_studio")
        self.assertEqual(parse_instagram_username("@braid.studio"), "braid.studio")

    def test_rejects_bad_input(self):
        from app.services.instagram_profile import InstagramFetchError, parse_instagram_username

        for bad in ("", "https://www.instagram.com/p/ABC123/", "https://example.com/user", "bad name!"):
            with self.assertRaises(InstagramFetchError):
                parse_instagram_username(bad)

    def test_parse_payload(self):
        from app.services.instagram_profile import format_count, parse_profile_payload

        payload = {"data": {"user": {
            "username": "braid.studio", "full_name": "Braid Studio", "biography": "Braids • London",
            "edge_followed_by": {"count": 48200}, "profile_pic_url_hd": "https://x/y.jpg", "is_private": False,
            "edge_owner_to_timeline_media": {"count": 286, "edges": [
                {"node": {"is_video": True, "product_type": "clips", "video_view_count": 10,
                          "edge_media_to_caption": {"edges": [{"node": {"text": "Box braids tutorial"}}]}}},
                {"node": {"is_video": False, "edge_media_to_caption": {"edges": []}}},
            ]},
        }}}
        profile = parse_profile_payload(payload)
        self.assertEqual(profile.followers, 48200)
        self.assertEqual(profile.posts_count, 286)
        self.assertEqual([post.caption for post in profile.recent_reels()], ["Box braids tutorial"])
        self.assertEqual(format_count(48200), "48.2K")
        self.assertEqual(format_count(1_000_000), "1M")


class AnalysisParsingTests(unittest.TestCase):
    def test_country_unknown_without_evidence(self):
        from app.services.creator_analysis import parse_analysis

        result = parse_analysis('{"main_niche": "protective & textured", "sub_niches": ["Box Braids", "Fade"], '
                                '"audio_types": ["Voice-over"], "language": "english", "country": "United States", '
                                '"country_evidence": ""}')
        self.assertEqual(result.main_niche, "Protective & Textured")
        self.assertEqual(result.sub_niches, ["Box Braids"])
        self.assertEqual(result.language, "English")
        self.assertEqual(result.country, "Unknown")

    def test_country_kept_with_evidence(self):
        from app.services.creator_analysis import parse_analysis

        result = parse_analysis('{"main_niche": "Fitness", "country": "United Kingdom", "country_evidence": "London"}')
        self.assertEqual(result.country, "United Kingdom")
        self.assertEqual(result.sub_niches, [])


@requires_qt
class CreatorStoreTests(unittest.TestCase):
    def setUp(self):
        from app.storage.creator_store import CreatorStore

        self.directory = tempfile.mkdtemp(prefix="cmp_store_")
        self.store = CreatorStore(Path(self.directory) / "test.db")

    def _creator(self, username="@braid.studio", platform="Instagram"):
        from app.data.sample_data import Creator

        return Creator(username=username, niche="Protective & Textured", followers="48.2K", views="0", videos=0,
                       pending=0, avatar=0, platform=platform, sub_niches=("Box Braids",), audio_types=("Voice-over",),
                       language="English", source="manual")

    def test_add_list_update_delete_persist(self):
        from dataclasses import replace

        from app.storage.creator_store import CreatorStore

        saved = self.store.add(self._creator(), {"main_niche": "Protective & Textured"})
        self.assertIsNotNone(saved.id)
        reopened = CreatorStore(self.store.path)  # simulates app restart
        self.assertEqual([c.username for c in reopened.list_creators()], ["@braid.studio"])
        self.assertEqual(reopened.list_creators()[0].sub_niches, ("Box Braids",))
        updated = reopened.update(replace(saved, status="Paused", favorite=True))
        self.assertEqual((updated.status, updated.favorite), ("Paused", True))
        self.assertEqual(reopened.ai_analysis(saved.id)["main_niche"], "Protective & Textured")
        reopened.delete(saved.id)
        self.assertEqual(reopened.count(), 0)

    def test_duplicates_blocked_case_insensitive(self):
        from app.storage.creator_store import DuplicateCreatorError

        self.store.add(self._creator())
        self.assertIsNotNone(self.store.find_duplicate("Instagram", "BRAID.STUDIO"))
        self.assertIsNone(self.store.find_duplicate("TikTok", "braid.studio"))
        with self.assertRaises(DuplicateCreatorError):
            self.store.add(self._creator("braid.studio"))
        self.store.add(self._creator(platform="TikTok"))  # same name on another platform is allowed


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

    def test_creator_dialog_manual_and_ai_merge(self):
        from app.pages.creator_dialog import CreatorDialog
        from app.services.creator_analysis import CreatorAnalysis

        dialog = CreatorDialog(duplicate_check=lambda platform, name: None)
        try:
            dialog.set_mode("manual")
            dialog.username_input.setText("@new.creator")
            dialog.followers_input.setText("12K")
            dialog._mark_manual("country")
            dialog.country_input.setCurrentText("Pakistan")
            dialog.apply_analysis(CreatorAnalysis("Protective & Textured", ["Twists"], ["Voice-over"], "Urdu", "United Kingdom", "London"))
            values = dialog.values()
            self.assertEqual(values["username"], "@new.creator")
            self.assertEqual(values["niche"], "Protective & Textured")
            self.assertEqual(values["sub_niches"], ("Twists",))
            self.assertEqual(values["audio_types"], ("Voice-over",))
            self.assertEqual(values["country"], "Pakistan")  # manual edit kept
            self.assertEqual(values["language"], "Urdu")
            dialog.keep_manual.setChecked(False)
            dialog.apply_analysis(CreatorAnalysis("Protective & Textured", [], ["Voice-over"], "Urdu", "Unknown", ""))
            self.assertEqual(dialog.values()["country"], "Unknown")
        finally:
            dialog.deleteLater()

    def test_duplicate_blocks_dialog(self):
        from app.pages.creator_dialog import CreatorDialog

        dialog = CreatorDialog(duplicate_check=lambda platform, name: "exists" if name.lstrip("@") == "dup" else None)
        try:
            dialog.username_input.setText("dup")
            self.assertTrue(dialog.duplicate_banner.isVisibleTo(dialog))
            dialog.username_input.setText("fresh")
            self.assertFalse(dialog.duplicate_banner.isVisibleTo(dialog))
        finally:
            dialog.deleteLater()


if __name__ == "__main__":
    unittest.main(verbosity=2)
