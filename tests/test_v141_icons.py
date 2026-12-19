"""Tests for v1.39.0 (test file v141): one platform / country icon mapping everywhere.

- Platform: brand logo for every known platform (labels, keys, aliases, domains), neutral outline "layers" for the
  "Platform" field / "All Platforms", neutral grey "?" for an unknown platform (never Instagram, never the globe).
- Country: code-drawn flags (no network, no image files), globe for "All Countries", grey flag for Unknown / Other.
- Every Platform / Country combo (Filter Creators, Add / Edit Creator, assets, link creators, reports, asset import)
  gives each option and the selected value its icon; Creator Details shows the logo / flag next to the value.
- The Instagram fallbacks are gone (Video Manager creator options, asset import, video import, demo data).

Offscreen QPA, temp CMP_DATA_DIR only (the real creators.db / settings are never touched).
"""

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

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
if not os.environ.get("CMP_DATA_DIR"):
    os.environ["CMP_DATA_DIR"] = tempfile.mkdtemp(prefix="cmp_tests_v141_icons_")
if sys.platform == "win32":
    os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(os.environ.get("WINDIR", r"C:\\Windows"), "Fonts"))

try:
    from PySide6.QtWidgets import QApplication, QComboBox, QWidget

    QT_ERROR = ""
except ImportError as error:  # pragma: no cover
    QT_ERROR = str(error)

requires_qt = unittest.skipIf(bool(QT_ERROR), f"Qt not available on this machine: {QT_ERROR}")


def _app():
    app = QApplication.instance() or QApplication(sys.argv[:1])
    if not app.styleSheet():
        app.setStyleSheet((ROOT / "app" / "styles" / "theme.qss").read_text(encoding="utf-8"))
    return app


def _img(pixmap):
    return pixmap.toImage()


def _icon_img(qicon, size=16):
    return qicon.pixmap(size, size).toImage()


# ---------------------------------------------------------------------------------------------- pure helpers
class CountryHelperTests(unittest.TestCase):
    def test_country_codes(self):
        from app.services.countries import country_code, is_all_countries, is_unknown_country

        cases = {"United States": "us", "USA": "us", "U.S.A.": "us", "uk": "gb", "United Kingdom": "gb",
                 "Türkiye": "tr", "turkey": "tr", "Pakistan": "pk", "  pakistan ": "pk", "UAE": "ae",
                 "United Arab Emirates": "ae", "Puerto Rico": "pr", "Côte d'Ivoire": "ci", "de": "de",
                 "Unknown": "", "Other": "", "": "", None: "", "All Countries": "", "Atlantis": ""}
        for text, expected in cases.items():
            self.assertEqual(country_code(text), expected, text)
        self.assertTrue(is_all_countries("All Countries"))
        self.assertTrue(is_all_countries("all"))
        self.assertFalse(is_all_countries("Pakistan"))
        self.assertTrue(is_unknown_country("Unknown"))
        self.assertTrue(is_unknown_country(""))

    def test_every_named_country_has_a_flag(self):
        from app.resources.flags import FLAG_CODES, flag_svg
        from app.services import countries

        self.assertEqual(set(countries._NAMES.values()) - FLAG_CODES, set())
        for code in FLAG_CODES:
            markup = flag_svg(code)
            self.assertTrue(markup.startswith(b"<svg"), code)
            self.assertNotIn(b"http://www.w3.org/1999/xlink", markup)   # self-contained, nothing to fetch
            self.assertNotIn(b"href", markup, code)
        self.assertIsNone(flag_svg("zz"))

    def test_app_country_list_is_covered(self):
        from app.data.sample_data import CREATOR_COUNTRIES
        from app.services.countries import country_code

        for name in CREATOR_COUNTRIES:
            if name != "Other":
                self.assertTrue(country_code(name), name)


@requires_qt
class IconMappingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        _app()

    def test_known_platforms_use_brand_logos(self):
        from app.resources.brand_logos import brand_pixmap
        from app.resources.icons import platform_pixmap

        for text, key in (("Instagram", "instagram"), ("YouTube", "youtube"), ("yt", "youtube"),
                          ("facebook.com", "facebook"), ("TikTok", "tiktok"), ("tik tok", "tiktok")):
            self.assertEqual(_img(platform_pixmap(text, 18)), _img(brand_pixmap(key, 18)), text)

    def test_unknown_and_all_are_neutral(self):
        from app.resources.icons import (NEUTRAL_ICON_COLOR, PLATFORM_FIELD_ICON, UNKNOWN_ICON_COLOR, pixmap,
                                         platform_icon_spec, platform_pixmap)

        self.assertEqual(platform_icon_spec("Snapchat"), ("circle-help", UNKNOWN_ICON_COLOR))
        unknown = _img(platform_pixmap("Snapchat", 16))
        self.assertEqual(unknown, _img(platform_pixmap("", 16)))
        for brand in ("Instagram", "YouTube", "TikTok", "Facebook"):
            self.assertNotEqual(unknown, _img(platform_pixmap(brand, 16)), brand)
        self.assertNotEqual(unknown, _img(pixmap("globe", UNKNOWN_ICON_COLOR, 16)))   # globe = All Countries only
        for label in ("All Platforms", "All platforms", "All"):
            self.assertEqual(_img(platform_pixmap(label, 16)), _img(pixmap(PLATFORM_FIELD_ICON, NEUTRAL_ICON_COLOR, 16)))

    def test_country_pixmaps(self):
        from app.resources.icons import NEUTRAL_ICON_COLOR, UNKNOWN_ICON_COLOR, country_icon, country_pixmap, pixmap

        self.assertEqual(_img(country_pixmap("All Countries", 16)), _img(pixmap("globe", NEUTRAL_ICON_COLOR, 16)))
        self.assertEqual(_img(country_pixmap("Unknown", 16)), _img(pixmap("flag", UNKNOWN_ICON_COLOR, 16)))
        self.assertEqual(_img(country_pixmap("Other", 16)), _img(country_pixmap("Unknown", 16)))
        names = ["United States", "United Kingdom", "Pakistan", "Canada", "United Arab Emirates", "India", "Germany",
                 "Puerto Rico", "Brazil", "Nigeria", "France", "Italy", "Japan", "Ghana", "Turkey", "Unknown"]
        images = [bytes(_img(country_pixmap(name, 16)).constBits()) for name in names]
        self.assertEqual(len(set(images)), len(names))           # every flag is its own drawing
        self.assertEqual(_img(country_pixmap("USA", 16)), _img(country_pixmap("United States", 16)))
        self.assertFalse(country_icon("Pakistan", 16).isNull())
        self.assertEqual(country_pixmap("Pakistan", 16).deviceIndependentSize().width(), 16)

    def test_flags_render_every_code(self):
        from PySide6.QtCore import QByteArray
        from PySide6.QtSvg import QSvgRenderer

        from app.resources.flags import FLAG_CODES, flag_svg

        for code in sorted(FLAG_CODES):
            self.assertTrue(QSvgRenderer(QByteArray(flag_svg(code))).isValid(), code)

    def test_install_value_icons_covers_later_rows(self):
        from app.resources.icons import install_value_icons, platform_icon

        combo = QComboBox()
        combo.addItems(["All Platforms", "Instagram"])
        install_value_icons(combo, "platform")
        combo.addItem("YouTube")
        combo.insertItem(1, "Snapchat")
        for index in range(combo.count()):
            self.assertFalse(combo.itemIcon(index).isNull(), combo.itemText(index))
        self.assertEqual(_icon_img(combo.itemIcon(3)), _icon_img(platform_icon("YouTube", 16)))
        self.assertEqual(_icon_img(combo.itemIcon(1)), _icon_img(platform_icon("", 16)))
        combo.clear()
        combo.addItems(["All Platforms", "TikTok"])          # refilled later (reports, filter panel)
        self.assertEqual(_icon_img(combo.itemIcon(1)), _icon_img(platform_icon("TikTok", 16)))


@requires_qt
class ComboWiringTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        _app()

    def setUp(self):
        self.widgets = []

    def tearDown(self):
        for widget in self.widgets:
            widget.close()
            widget.deleteLater()
        _app().processEvents()

    def _all_items_have(self, combo, kind):
        from app.resources.icons import value_icon

        self.assertGreater(combo.count(), 0)
        for index in range(combo.count()):
            text = combo.itemText(index)
            self.assertEqual(_icon_img(combo.itemIcon(index)), _icon_img(value_icon(kind, text, 16)), text)

    def test_filter_creators_panel(self):
        from dataclasses import replace

        from app.data.sample_data import CREATORS
        from app.widgets.advanced_filter import AdvancedFilterPanel

        host = QWidget()
        host.resize(1280, 800)
        self.widgets.append(host)
        panel = AdvancedFilterPanel(host)
        creators = list(CREATORS) + [replace(CREATORS[0], username="@zq.pr", country="Puerto Rico",
                                             platform="YouTube")]
        panel.update_creators(creators)
        self.assertEqual(panel.platform.itemText(0), "All Platforms")
        self.assertEqual(panel.country.itemText(0), "All Countries")
        self._all_items_have(panel.platform, "platform")
        self._all_items_have(panel.country, "country")
        self.assertIn("Puerto Rico", [panel.country.itemText(i) for i in range(panel.country.count())])
        self.assertTrue(panel.property("cmpPopupBounds"))          # its dropdowns open inside the panel

    def test_creator_dialog_combos(self):
        from app.pages.creator_dialog import CreatorDialog

        dialog = CreatorDialog(None, None, duplicate_check=None)
        self.widgets.append(dialog)
        self._all_items_have(dialog.import_platform, "platform")     # every option, not only Instagram
        self._all_items_have(dialog.platform_input, "platform")
        self._all_items_have(dialog.country_input, "country")

    def test_asset_import_country_combo(self):
        from app.services import asset_import as ai
        from app.widgets.asset_import import AssetEditDialog

        dialog = AssetEditDialog(ai.AssetRow(1, "https://www.instagram.com/x/", country="Pakistan"))
        self.widgets.append(dialog)
        self._all_items_have(dialog.country, "country")

    def test_platform_filters_on_other_screens(self):
        from app.widgets.link_creators import ALL_PLATFORMS
        from app.resources.icons import value_icon

        self.assertEqual(_icon_img(value_icon("platform", ALL_PLATFORMS, 16)),
                         _icon_img(value_icon("platform", "All Platforms", 16)))

    def test_assets_platform_logo_unknown_is_neutral(self):
        from app.resources.icons import platform_pixmap
        from app.widgets.assets import platform_logo

        self.assertNotEqual(_img(platform_logo("Snapchat", 22)), _img(platform_logo("TikTok", 22)))
        self.assertEqual(_img(platform_logo("Snapchat", 22)), _img(platform_pixmap("", 22)))

    def test_creator_details_value_icons(self):
        from app.data.sample_data import CREATORS
        from app.resources.icons import country_pixmap, platform_pixmap
        from app.widgets.creator_details import CreatorDetailsPanel

        details = CreatorDetailsPanel()
        details.resize(420, 900)
        self.widgets.append(details)
        from dataclasses import replace

        creator = replace(CREATORS[0], platform="YouTube", country="Pakistan")
        details.set_creator(creator)
        self.assertEqual(_img(details.info_values["platform"].value_pixmap()), _img(platform_pixmap("youtube", 16)))
        self.assertEqual(_img(details.info_values["country"].value_pixmap()),
                         _img(country_pixmap(creator.country or "Unknown", 16)))
        self.assertEqual(details.info_values["platform"].text(), "YouTube")


class NoInstagramFallbackTests(unittest.TestCase):
    def test_sources(self):
        checks = {
            "app/pages/videos.py": 'creator.platform or "Instagram"',
            "app/services/asset_import.py": 'record.platform or "Instagram"',
            "app/services/video_import.py": 'platform or "Instagram"',
            "app/data/sample_data.py": 'replace(creator, platform="Instagram")',
        }
        for path, needle in checks.items():
            self.assertNotIn(needle, (ROOT / path).read_text(encoding="utf-8"), path)

    def test_video_import_unknown_platform_stays_empty(self):
        from app.services import video_import as vi

        sheet = vi.Sheet("x.csv", "Sheet1", ["Title", "URL"], [["Clip", "https://example.com/v/1"]])
        rows = vi.build_rows(sheet, {"title": 0, "url": 1}, [])
        self.assertEqual(rows[0].platform, "")
        sheet = vi.Sheet("x.csv", "Sheet1", ["Title", "URL"], [["Clip", "https://www.tiktok.com/@a/video/1"]])
        rows = vi.build_rows(sheet, {"title": 0, "url": 1}, [])
        self.assertEqual(rows[0].platform, "TikTok")


if __name__ == "__main__":
    unittest.main()
