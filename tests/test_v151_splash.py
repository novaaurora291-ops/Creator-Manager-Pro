"""Tests for v1.43.0 (test file v151): startup splash screen, design "B" (app/splash.py)."""

import os as _cmp_os  # v1.56.1: cmp_* temp folders of this module are removed when the tests end
import sys as _cmp_sys
_cmp_sys.path.insert(0, _cmp_os.path.dirname(_cmp_os.path.abspath(__file__)))
import _temp_cleanup  # noqa: E402,F401
import os

os.environ.setdefault("CMP_DEMO_DATA", "1")  # v1.46.2: these tests use the built-in sample data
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


class V1431LaunchTests(unittest.TestCase):
    """v1.43.1: nothing blinks before / over the splash, arrow cursor on the splash."""

    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_splash_uses_arrow_cursor(self):
        from app.splash import start_splash
        splash = start_splash(force=True)
        self.assertEqual(splash.cursor().shape(), Qt.CursorShape.ArrowCursor)
        self.assertIsNone(QApplication.overrideCursor())   # no app-wide wait cursor during startup
        splash.finish()

    def test_keep_alive_tracks_the_active_splash(self):
        from app import splash as mod
        mod.keep_alive()                    # no splash: no-op, never raises
        splash = mod.start_splash(force=True)
        self.assertIs(mod._ACTIVE, splash)
        mod.keep_alive()                    # peeks the queue (PM_NOREMOVE), dispatches nothing
        self.assertTrue(splash.isVisible())
        splash.finish()
        self.assertIsNone(mod._ACTIVE)

    def test_main_window_keeps_the_splash_responsive(self):
        text = (ROOT / "app" / "main_window.py").read_text(encoding="utf-8")
        self.assertIn("from app.splash import keep_alive as splash_keep_alive", text)
        loop = text[text.index("for key, label, icon_name in NAVIGATION:"):text.index("body.addWidget(self.stack")]
        self.assertIn("splash_keep_alive()", loop)

    def test_gallery_card_niche_pill_is_never_a_top_level_window(self):
        from app.data.sample_data import RECENT_CREATORS
        from app.widgets.creators import CreatorGalleryCard
        before = set(QApplication.topLevelWidgets())
        creator = next(c for c in RECENT_CREATORS if (c.niche or "").strip())
        card = CreatorGalleryCard(creator)
        self.assertIs(card.niche.parentWidget(), card)
        self.assertFalse(card.niche.isWindow())
        stray = [w for w in QApplication.topLevelWidgets() if w not in before and w is not card and w.isVisible()]
        self.assertEqual(stray, [])
        card.deleteLater()

    def test_launcher_starts_pythonw_without_console(self):
        vbs = (ROOT / "Creator Manager Pro.vbs").read_text(encoding="utf-8")
        self.assertIn(r"\.venv\Scripts\pythonw.exe", vbs)
        self.assertIn("main.py", vbs)
        self.assertIn("RUN_APP.bat", vbs)            # first run / repair falls back to the setup script
        self.assertTrue((ROOT / "app" / "resources" / "app.ico").is_file())
        bat = (ROOT / "RUN_APP.bat").read_text(encoding="utf-8")
        self.assertNotIn('-c "import PySide6', bat)  # the slow import check kept the console up for seconds
        self.assertIn('start "" ".venv\\Scripts\\pythonw.exe" main.py', bat)


if __name__ == "__main__":
    unittest.main()
