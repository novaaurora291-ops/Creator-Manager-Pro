"""Smoke tests for Creator Manager Pro.

Run from the project root:  python -m unittest discover -s tests -v
(RUN_TESTS.bat does this automatically.)

These tests never open a visible window and never create a WebView2 browser:
the GUI test uses Qt's "offscreen" platform and only builds the main window.
"""

import os as _cmp_os  # v1.56.1: cmp_* temp folders of this module are removed when the tests end
import sys as _cmp_sys
_cmp_sys.path.insert(0, _cmp_os.path.dirname(_cmp_os.path.abspath(__file__)))
import _temp_cleanup  # noqa: E402,F401
import os

os.environ.setdefault("CMP_DEMO_DATA", "1")  # v1.46.2: these tests use the built-in sample data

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


class InstagramSessionRouteTests(unittest.TestCase):
    def test_graphql_user_and_timeline(self):
        from app.services.instagram_profile import parse_graphql_timeline, parse_graphql_user

        user_payload = {"data": {"user": {"username": "safro_fades", "full_name": "Chief Safro", "biography": "Culture. Craft.",
                                          "follower_count": 1123784, "media_count": 470, "profile_pic_url": "https://x/p.jpg",
                                          "is_private": False, "is_verified": True}}}
        user = parse_graphql_user(user_payload, "Safro_Fades")
        self.assertEqual((user["followers"], user["posts_count"]), (1123784, 470))
        self.assertIsNone(parse_graphql_user(user_payload, "someone_else"))
        timeline_payload = {"data": {"xdt_api__v1__feed__user_timeline_graphql_connection": {"edges": [
            {"node": {"code": "A1", "media_type": 2, "product_type": "clips", "user": {"username": "safro_fades"},
                      "caption": {"text": "Fade tutorial"}, "clips_metadata": {"audio_type": "original_sounds",
                      "original_sound_info": {"original_audio_title": "Original audio"}}}},
            {"node": {"code": "A2", "media_type": 2, "product_type": "clips", "user": {"username": "safro_fades"},
                      "caption": None, "clips_metadata": {"audio_type": "licensed_music",
                      "music_info": {"music_asset_info": {"title": "Song", "display_artist": "Artist"}}}}},
            {"node": {"code": "B1", "media_type": 1, "user": {"username": "safro_fades"}, "caption": {"text": "photo"}}},
        ]}}}
        posts = parse_graphql_timeline(timeline_payload, "safro_fades")
        self.assertEqual([post.audio_kind for post in posts], ["original", "music", ""])
        self.assertEqual(posts[1].audio_title, "Song – Artist")
        self.assertEqual(len([post for post in posts if post.is_video]), 2)
        self.assertIsNone(parse_graphql_timeline({"data": {"user": {}}}, "safro_fades"))

    @requires_qt
    def test_session_cookie_parsing(self):
        from app.instagram_session import CookieFormatError
        from app.services.instagram_auth import parse_session_cookies

        netscape = ".instagram.com\tTRUE\t/\tTRUE\t0\tsessionid\tabc%3A1\n.instagram.com\tTRUE\t/\tTRUE\t0\tcsrftoken\tt1\n.example.com\tTRUE\t/\tTRUE\t0\tother\tx\n"
        names = {cookie["name"] for cookie in parse_session_cookies(netscape)}
        self.assertEqual(names, {"sessionid", "csrftoken"})
        with self.assertRaises(CookieFormatError):
            parse_session_cookies("csrftoken=abc; mid=1")


class AnalysisParsingTests(unittest.TestCase):
    def test_extract_json_from_chat_answer(self):
        from app.services.creator_analysis import parse_analysis

        chat = 'Here you go:\n```json\n{"main_niche": "Barber & Men\'s Cuts", "audio_types": ["Voice-over"], "language": "English", "country": "Unknown"}\n```'
        result = parse_analysis(chat)
        self.assertEqual(result.audio_types, ["Voice-over"])
        self.assertEqual(result.country, "Unknown")

    def test_prompt_contains_audio_labels(self):
        from app.services.creator_analysis import build_prompt

        prompt = build_prompt("bio", ["cap one", "cap two"], "user", ["licensed music track: Song", ""])
        self.assertIn("[Instagram audio label: licensed music track: Song]", prompt)
        self.assertEqual(prompt.count("Instagram audio label:"), 1)

    @requires_qt
    def test_web_mode_uses_gemini_web(self):
        from unittest import mock

        from app.services import creator_analysis, gemini_web

        with mock.patch.object(gemini_web, "ask", return_value='{"main_niche": "Fitness", "language": "English"}') as ask:
            result = creator_analysis.analyze_creator("gym bio", ["leg day"], "u", mode="web")
        self.assertEqual((result.main_niche, result.model), ("Fitness", "Gemini Web Chat"))
        self.assertIn("leg day", ask.call_args[0][0])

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
class GeminiModeTests(unittest.TestCase):
    def test_preferred_mode_and_readiness(self):
        from app import gemini_config

        gemini_config.set_preferred_mode("web")
        self.assertEqual(gemini_config.preferred_mode(), "web")
        gemini_config.set_web_signed_in(True, "me@example.com")
        self.assertTrue(gemini_config.backend_ready())
        self.assertEqual(gemini_config.web_account(), "me@example.com")
        gemini_config.set_web_signed_in(False)
        self.assertFalse(gemini_config.backend_ready())
        self.assertIn("Web Chat", gemini_config.not_ready_message())
        gemini_config.set_preferred_mode("bogus")
        self.assertEqual(gemini_config.preferred_mode(), "api")
        self.assertTrue(gemini_config._settings().fileName().endswith("settings.ini"))  # isolated from the registry

    def test_gemini_web_chrome_only(self):
        from unittest import mock

        from app.services import browser_runtime, gemini_web

        with mock.patch.object(browser_runtime, "find_chrome", return_value=""), \
                mock.patch.object(gemini_web.subprocess, "Popen") as popen:
            with self.assertRaises(gemini_web.GeminiWebError) as raised:
                gemini_web.open_login_window()
            popen.assert_not_called()  # no Edge fallback
        self.assertEqual(raised.exception.kind, "unavailable")
        self.assertIn("Google Chrome", str(raised.exception))
        with mock.patch.object(browser_runtime, "find_chrome", return_value=r"C:\\Chrome\\chrome.exe"), \
                mock.patch.object(gemini_web, "login_window_open", return_value=False), \
                mock.patch.object(gemini_web.subprocess, "Popen") as popen:
            gemini_web.open_login_window()
            args = popen.call_args[0][0]
        self.assertEqual(args[0], r"C:\\Chrome\\chrome.exe")
        self.assertIn(f"--user-data-dir={gemini_web.profile_dir()}", args)
        self.assertEqual(gemini_web.profile_dir().name, "gemini_chrome_profile")
        gemini_web._login_process = None
        self.assertEqual(gemini_web._clean_account("Google Account: AZ T  \n(a@b.com), Google membership"), "AZ T (a@b.com)")

    def test_web_profile_outside_repo(self):
        from app.services import gemini_web

        repo = Path(__file__).resolve().parents[1]
        self.assertNotIn(str(repo), str(gemini_web.profile_dir().resolve()))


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
        from app.widgets.gemini_bar import GeminiBar

        container = SettingsPageContainer()
        container.show()  # offscreen: needed so resize events reach the page
        try:
            page = container.page
            self.assertEqual(set(page.platform_cards), {"instagram", "tiktok", "youtube", "facebook"})
            self.assertIsInstance(page.gemini_card, GeminiBar)
            for card in page.platform_cards.values():
                texts = {button.text().strip() for button in card.findChildren(QPushButton)}
                for removed in ("Preview", "Download", "Upload", "Save"):  # Save removed in v1.16.0 (auto-test)
                    self.assertNotIn(removed, texts)
                for required in ("Paste Cookies", "Import File", "Test", "Clear"):
                    self.assertIn(required, texts)
                self.assertTrue(card.details.isVisibleTo(card))  # Credential Setup is always visible (v1.9.0)
                card.set_expanded(False)
                self.assertTrue(card.details.isVisibleTo(card))
            for width in (900, 1280, 1680):
                container.resize(width, 900)
                self.app.processEvents()
            container.resize(1680, 900)
            self.app.processEvents()
            section = page.platform_section
            # v1.58.0: compact platform tiles 2 x 2 (one column when narrow); a tile opens the full cookie card
            tile = next(t for t in section.tiles if t.key == "facebook")
            expected = (1, 1) if section.columns_for(section.width()) == 2 else (3, 0)
            self.assertEqual(section.cards_grid.getItemPosition(section.cards_grid.indexOf(tile))[:2], expected)
        finally:
            container.close()
            container.deleteLater()
            self.app.processEvents()

    def test_gemini_card_two_modes(self):
        from PySide6.QtWidgets import QPushButton

        from app import gemini_config
        from app.widgets.gemini_card import GeminiCard

        card = GeminiCard()
        card.resize(900, 300)
        card.show()
        try:
            texts = {button.text() for button in card.findChildren(QPushButton)}
            for required in ("API", "Web Chat", "Test", "Save", "Disconnect", "Test Connection", "Logout"):
                self.assertIn(required, texts)
            card.set_mode("api")
            self.assertTrue(card.inner.isVisibleTo(card))
            self.assertFalse(card.web_panel.isVisibleTo(card))
            card.set_mode("web")
            self.assertEqual(gemini_config.preferred_mode(), "web")
            self.assertFalse(card.inner.isVisibleTo(card))
            self.assertTrue(card.web_panel.isVisibleTo(card))
            from unittest import mock

            with mock.patch("app.widgets.gemini_card.QMessageBox.information") as info:
                card.analyze_toggle.setChecked(True)  # not signed in -> refused with a message
            self.assertFalse(card.analyze_toggle.isChecked())
            info.assert_called_once()
            card.resize(600, 400)
            self.app.processEvents()
        finally:
            card.set_mode("api")
            card.close()
            card.deleteLater()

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
            dialog.set_mode("manual")  # v1.6.0: Auto Import is the bulk importer; the form lives in Manual Add
            dialog.username_input.setText("dup")
            self.assertTrue(dialog.duplicate_banner.isVisibleTo(dialog))
            dialog.username_input.setText("fresh")
            self.assertFalse(dialog.duplicate_banner.isVisibleTo(dialog))
        finally:
            dialog.deleteLater()


if __name__ == "__main__":
    unittest.main(verbosity=2)
