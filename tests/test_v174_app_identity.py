"""v1.59.1 CMP's own Windows taskbar identity (AppUserModelID) and multi-size app icon."""

import os
import sys
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


class AppIdentityTests(unittest.TestCase):
    def test_app_id_call(self):
        from app import app_identity

        if sys.platform != "win32":
            self.assertFalse(app_identity.set_windows_app_id())
            return
        import ctypes

        with mock.patch.object(ctypes.windll.shell32, "SetCurrentProcessExplicitAppUserModelID", return_value=0) as call:
            self.assertTrue(app_identity.set_windows_app_id())
        call.assert_called_once_with("NovaAurora.CreatorManagerPro")

    def test_icon_sizes(self):
        from PySide6.QtWidgets import QApplication

        QApplication.instance() or QApplication([])
        from app.app_identity import ICON_SIZES, app_icon, icon_pixmap

        icon = app_icon()
        self.assertEqual(sorted(size.width() for size in icon.availableSizes()), sorted(ICON_SIZES))
        image = icon_pixmap(64).toImage()
        self.assertEqual(image.pixelColor(32, 4).name(), "#d4f94e")       # lime tile
        self.assertEqual(image.pixelColor(0, 0).alpha(), 0)               # rounded corner
        self.assertLess(image.pixelColor(32, 34).lightness(), 60)         # black crown in the middle

    def test_main_sets_identity_before_windows(self):
        from pathlib import Path

        text = (Path(__file__).resolve().parent.parent / "main.py").read_text(encoding="utf-8")
        self.assertLess(text.index("set_windows_app_id()"), text.index("QApplication(sys.argv)"))
        self.assertLess(text.index("app.setWindowIcon(app_icon())"), text.index("start_splash()"))


if __name__ == "__main__":
    unittest.main()
