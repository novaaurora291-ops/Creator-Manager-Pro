"""Tests for v1.43.0 (test file v151): startup splash screen, design "B" (app/splash.py)."""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("CMP_DATA_DIR", tempfile.mkdtemp(prefix="cmp_tests_v151_"))
os.environ["CMP_SPLASH_NO_WAIT"] = "1"

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402


class SplashTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_builds_offscreen_with_design_parts(self):
        from app import APP_VERSION
        from app.splash import ILLUSTRATION, StartupSplash, start_splash
        self.assertTrue(ILLUSTRATION.is_file())
        splash = start_splash(force=True)
        self.assertIsInstance(splash, StartupSplash)
        self.assertTrue(splash.isVisible())
        self.assertTrue(splash.testAttribute(Qt.WidgetAttribute.WA_TranslucentBackground))
        self.assertEqual(splash.title.text(), "Creator Manager Pro")
        self.assertEqual(splash.tagline.text(), "Manage creators, videos & assets")
        self.assertEqual(splash.version.text(), f"v{APP_VERSION}")
        self.assertFalse(splash._illustration.isNull())
        self.assertIn("SplashProgress", splash.styleSheet())   # rules come from theme.qss
        # every child is parented (no stray top-level windows -> no blank flash)
        tops = [w for w in QApplication.topLevelWidgets() if w.isVisible() and w is not splash]
        self.assertEqual(tops, [])
        image = splash.grab()
        self.assertFalse(image.isNull())
        splash.finish()

    def test_progress_and_status_updates_and_never_go_back(self):
        from app.splash import start_splash
        splash = start_splash(force=True)
        splash.step(50, "Loading creators…")
        self.assertEqual((splash.progress.value(), splash.status.text()), (50, "Loading creators…"))
        splash.step(30, "Building interface…")
        self.assertEqual((splash.progress.value(), splash.status.text()), (50, "Building interface…"))
        splash.step(250, "Ready")
        self.assertEqual(splash.progress.value(), 100)
        splash.finish()

    def test_finish_closes_it(self):
        from PySide6.QtWidgets import QWidget
        from app.splash import start_splash
        splash = start_splash(force=True)
        window = QWidget()
        window.show()
        splash.finish(window)
        self.assertFalse(splash.isVisible())
        QApplication.processEvents()
        import shiboken6
        from PySide6.QtCore import QCoreApplication, QEvent
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        self.assertFalse(shiboken6.isValid(splash))   # WA_DeleteOnClose: freed, nothing left behind
        window.close()

    def test_skip_rules(self):
        from app import splash as mod
        with mock.patch.dict(os.environ, {"CMP_NO_SPLASH": "1", "QT_QPA_PLATFORM": "windows"}):
            self.assertFalse(mod.splash_enabled())
            self.assertIsInstance(mod.start_splash(), mod.NullSplash)
        with mock.patch.dict(os.environ, {"CMP_NO_SPLASH": "", "QT_QPA_PLATFORM": "offscreen"}):
            self.assertFalse(mod.splash_enabled())
        with mock.patch.dict(os.environ, {"CMP_NO_SPLASH": "", "QT_QPA_PLATFORM": "windows"}):
            self.assertFalse(mod.splash_enabled())   # unittest is imported -> test run
        null = mod.NullSplash()
        null.step(10, "x")
        null.finish(None)

    def test_main_py_wiring(self):
        text = (ROOT / "main.py").read_text(encoding="utf-8")
        self.assertIn("splash = start_splash()", text)
        self.assertLess(text.index("start_splash()"), text.index("from app.main_window import MainWindow"))
        self.assertIn("splash.finish(window)", text)
        self.assertNotIn("\nfrom app.main_window import", text)   # heavy import happens after the splash is up


if __name__ == "__main__":
    unittest.main()
