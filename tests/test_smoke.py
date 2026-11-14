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


if __name__ == "__main__":
    unittest.main(verbosity=2)
