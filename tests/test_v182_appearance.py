"""v1.63.0 Appearance (app/theme.py) and the Settings > General card; v1.65.3: Light / Dark only, painted colours."""
import os as _cmp_os
import sys as _cmp_sys
_cmp_sys.path.insert(0, _cmp_os.path.dirname(_cmp_os.path.abspath(__file__)))
import _temp_cleanup  # noqa: E402,F401
import tempfile
import unittest
from pathlib import Path
from unittest import mock

_TMP = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
_cmp_os.environ["CMP_DATA_DIR"] = _TMP.name
_cmp_os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from app import theme  # noqa: E402

LIGHT = (Path(__file__).resolve().parents[1] / "app" / "styles" / "theme.qss").read_text(encoding="utf-8")


class ThemeMappingTests(unittest.TestCase):
    def test_colors(self):
        self.assertEqual(theme.dark_color("#D4F94E"), "#D4F94E")             # lime stays
        self.assertLess(int(theme.dark_color("#FFFFFF")[1:3], 16), 0x30)    # white card -> charcoal
        self.assertGreater(int(theme.dark_color("#171717")[1:3], 16), 0xD0)  # dark text -> light
        self.assertEqual(theme.dark_color("#171717", "bg"), theme.LIME)     # black pill -> lime
        self.assertEqual(theme.dark_color("rgba(0, 0, 0, 0.2)"), "rgba(0, 0, 0, 0.2)")

    def test_text_on_lime_stays_dark(self):
        sheet = theme.to_dark("QPushButton#X { background: #D7FF59; color: #171717; }\n"
                              "QPushButton#Y { background: #171717; color: #FFFFFF; }")
        self.assertIn("background: #D7FF59; color: #171717;", sheet)
        self.assertIn("background: #D4F94E; color: #111111;", sheet)

    def test_whole_theme_maps(self):
        dark = theme.to_dark(LIGHT)
        self.assertEqual(dark.count("{"), LIGHT.count("{"))
        self.assertNotIn("background: #FFFFFF", dark)

    def test_mode_saved(self):
        self.assertEqual(theme.mode(), "light")
        theme.set_mode("dark")
        self.assertEqual(theme.mode(), "dark")
        self.assertTrue(theme.is_dark())
        theme.set_mode("bogus")
        self.assertEqual(theme.mode(), "light")

    def test_no_system_mode(self):
        self.assertEqual(theme.MODES, ("light", "dark"))
        theme._settings().setValue(theme.SETTING_KEY, "system")          # saved by v1.63.0 - v1.65.2
        with mock.patch.object(theme, "windows_dark", return_value=True):
            self.assertEqual(theme.mode(), "dark")
        with mock.patch.object(theme, "windows_dark", return_value=False):
            self.assertEqual(theme.mode(), "light")
        theme.set_mode("system")                                          # never saved again
        self.assertEqual(theme.mode(), "light")

    def test_painted_colour_follows_mode(self):
        theme._dark_now = False
        self.assertEqual(theme.c("#EFEFEA"), "#EFEFEA")
        theme._dark_now = True
        try:
            self.assertLess(int(theme.c("#EFEFEA")[1:3], 16), 0x40)       # light storage-bar track -> dark
            self.assertEqual(theme.c("#D4F94E"), "#D4F94E")               # lime stays
        finally:
            theme._dark_now = False


class AppearanceCardTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication

        cls.app = QApplication.instance() or QApplication([])

    def test_card_applies_and_saves(self):
        from app.widgets.settings_tabs import AppearanceCard, GeneralPanel

        theme.set_mode("light")
        theme.prepare("QWidget { background: #FFFFFF; color: #171717; }")
        card = AppearanceCard()
        self.assertEqual(set(card.tiles), {"light", "dark"})
        self.assertFalse(hasattr(card, "restart_box"))                    # v1.65.4: no restart
        self.assertTrue(card.tiles["light"].isChecked())
        card.tiles["dark"].click()
        self.assertEqual(theme.mode(), "dark")
        self.assertTrue(card.tiles["dark"].isChecked())
        self.assertNotIn("#FFFFFF", self.app.styleSheet())
        card.tiles["light"].click()
        self.assertIn("#FFFFFF", self.app.styleSheet())
        panel = GeneralPanel()
        self.assertIsInstance(panel.appearance_card, AppearanceCard)
        self.app.setStyleSheet("")


class LiveSwitchTests(unittest.TestCase):
    """v1.65.4: switching never needs a restart - own sheets and icons follow the mode."""

    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication

        cls.app = QApplication.instance() or QApplication([])

    def tearDown(self):
        theme.set_mode("light")
        theme.apply(self.app, "light")
        self.app.setStyleSheet("")

    def test_inline_sheet_and_icon_follow(self):
        from PySide6.QtWidgets import QLabel, QPushButton

        from app.resources import icons, lucide_icons

        theme.set_mode("light")
        theme.prepare("QWidget { background: #FFFFFF; }")
        theme.apply(self.app, "light")
        label = QLabel("x")
        label.setStyleSheet("color: #171717;")
        button = QPushButton()
        button.setIcon(lucide_icons.icon("search", "#171717", 18))
        picture = QLabel()
        picture.setPixmap(icons.pixmap("search", "#171717", 18))
        light_icon = button.icon().cacheKey()
        theme.apply(self.app, "dark")
        self.assertNotIn("#171717", label.styleSheet())                    # own sheet mapped
        self.assertNotEqual(button.icon().cacheKey(), light_icon)          # icon rebuilt with light strokes
        self.assertEqual(tuple(button.property(theme.ICON_RECIPE))[0], "lucide.icon")
        dark_picture = picture.pixmap().cacheKey()
        theme.apply(self.app, "light")
        self.assertEqual(label.styleSheet(), "color: #171717;")            # back to the light original
        self.assertEqual(button.icon().cacheKey(), light_icon)
        self.assertNotEqual(picture.pixmap().cacheKey(), dark_picture)

    def test_icon_cache_per_mode(self):
        from app.resources import lucide_icons

        theme._dark_now = False
        light = lucide_icons.icon("search", "#171717", 18).cacheKey()
        theme._dark_now = True
        try:
            self.assertNotEqual(lucide_icons.icon("search", "#171717", 18).cacheKey(), light)
        finally:
            theme._dark_now = False


if __name__ == "__main__":
    unittest.main()
