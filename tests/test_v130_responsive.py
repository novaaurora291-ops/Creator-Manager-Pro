"""v1.30.0 responsive + HiDPI: shared scale tokens, fluid base font, grid columns, panel widths, no clipping."""

import os as _cmp_os  # v1.56.1: cmp_* temp folders of this module are removed when the tests end
import sys as _cmp_sys
_cmp_sys.path.insert(0, _cmp_os.path.dirname(_cmp_os.path.abspath(__file__)))
import _temp_cleanup  # noqa: E402,F401
import os

os.environ.setdefault("CMP_DEMO_DATA", "1")  # v1.46.2: these tests use the built-in sample data
import os
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("CMP_DATA_DIR", tempfile.mkdtemp(prefix="cmp_v130_tests_"))
if os.name == "nt" and os.environ.get("QT_QPA_PLATFORM") == "offscreen":
    # the offscreen platform has no font database of its own; without it text metrics are not the real ones
    os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts"))

from app import ui_scale  # noqa: E402

try:
    from PySide6.QtCore import QSize
    from PySide6.QtWidgets import QAbstractButton, QApplication, QComboBox, QLabel, QLineEdit

    QT_ERROR = ""
except Exception as error:  # pragma: no cover - machines without Qt
    QT_ERROR = str(error)

requires_qt = unittest.skipIf(bool(QT_ERROR), f"Qt not available: {QT_ERROR}")
ROOT = Path(__file__).resolve().parents[1]


class TokenMathTests(unittest.TestCase):
    def test_fluid_font_is_css_clamp_13_085vw_18(self):
        self.assertEqual(ui_scale.fluid_font_px(900), 13)
        self.assertEqual(ui_scale.fluid_font_px(1366), 13)            # 11.6 -> 13
        self.assertAlmostEqual(ui_scale.fluid_font_px(1920), 16.32)
        self.assertEqual(ui_scale.fluid_font_px(2560), 18)            # 21.8 -> 18
        self.assertEqual(ui_scale.fluid_font_px(3840), 18)

    def test_scale_factor_quantised_with_zoom(self):
        self.assertEqual(ui_scale.scale_factor(1366), 1.0)
        self.assertEqual(ui_scale.scale_factor(1536), 1.0)            # 1080p @ 125 %
        self.assertEqual(ui_scale.scale_factor(1707), 1.1)            # 1440p @ 150 %
        self.assertEqual(ui_scale.scale_factor(1920), 1.25)           # 4K @ 200 % / 1080p @ 100 %
        self.assertEqual(ui_scale.scale_factor(2560), 1.4)            # 18 / 13
        self.assertEqual(ui_scale.scale_factor(1366, zoom=1.25), 1.25)
        self.assertEqual(ui_scale.scale_factor(1366, zoom=0.9), 0.9)
        self.assertEqual(ui_scale.scale_factor(3840, zoom=1.25), ui_scale.MAX_FACTOR)
        for width in range(900, 4000, 37):
            factor = ui_scale.scale_factor(width)
            self.assertAlmostEqual(factor / ui_scale.SCALE_STEP, round(factor / ui_scale.SCALE_STEP))

    def test_tokens_scale_from_design_values(self):
        design = ui_scale.tokens(1.0)
        self.assertEqual(design.font_base, 13)
        self.assertEqual(design.rem, 13)
        self.assertEqual(design.table_row_h, 56)
        big = ui_scale.tokens(1.4)
        self.assertEqual(big.font_base, 18)
        self.assertEqual(big.space, 18)
        self.assertEqual(big.button_h, 50)
        self.assertEqual(big.icon_md, 28)
        self.assertGreater(big.details_max, big.details_min)

    def test_scaled_never_collapses_and_keeps_sign(self):
        self.assertEqual(ui_scale.scaled(0, 1.4), 0)
        self.assertEqual(ui_scale.scaled(1, 0.5), 1)
        self.assertEqual(ui_scale.scaled(-6, 1.4), -8)
        self.assertEqual(ui_scale.scaled(13, 1.25), 16)

    def test_scale_qss_scales_sizes_but_keeps_hairlines(self):
        qss = "QWidget { font-size: 13px; border: 1px solid #E5E5DE; padding: 8px 14px 8px 38px; margin-top: -6px; }"
        out = ui_scale.scale_qss(qss, 1.4)
        self.assertIn("font-size: 18px", out)
        self.assertIn("border: 1px solid #E5E5DE", out)
        self.assertIn("padding: 11px 20px 11px 53px", out)
        self.assertIn("margin-top: -8px", out)
        self.assertEqual(ui_scale.scale_qss(qss, 1.0), qss)
        self.assertIn("font-size: 13pt", ui_scale.scale_qss("font-size: 10pt;", 1.3))

    def test_scale_qss_on_the_real_theme(self):
        theme = (ROOT / "app" / "styles" / "theme.qss").read_text(encoding="utf-8")
        out = ui_scale.scale_qss(theme, 1.4)
        self.assertEqual(theme.count("px"), out.count("px"))
        self.assertIn("font-size: 18px", out)
        self.assertNotIn("font-size: 13px", out.split("}")[0])

    def test_grid_columns(self):
        self.assertEqual(ui_scale.grid_columns(0, 200, 13), 1)
        self.assertEqual(ui_scale.grid_columns(400, 200, 13), 1)
        self.assertEqual(ui_scale.grid_columns(413, 200, 13), 2)
        self.assertEqual(ui_scale.grid_columns(1380, 195, 13), 6)
        self.assertEqual(ui_scale.grid_columns(5000, 195, 13, max_columns=8), 8)
        widths = range(300, 3000, 50)
        columns = [ui_scale.grid_columns(w, 195, 13, 8) for w in widths]
        self.assertEqual(columns, sorted(columns))  # never fewer columns on a wider area

    def test_side_panel_and_nav_widths(self):
        self.assertEqual(ui_scale.side_panel_width(800, 340, 460), 340)
        self.assertEqual(ui_scale.side_panel_width(1500, 340, 460), 405)
        self.assertEqual(ui_scale.side_panel_width(4000, 340, 460), 460)
        self.assertEqual(ui_scale.side_panel_width(900, 340, 460, min_main=700), 340)
        self.assertEqual(ui_scale.nav_width(1000), 74)
        self.assertEqual(ui_scale.nav_width(1300), 218)
        self.assertEqual(ui_scale.nav_width(1600), 252)
        self.assertEqual(ui_scale.nav_width(2000), 280)
        self.assertEqual(ui_scale.nav_width(4000), 288)
        for width in range(900, 4000, 25):
            self.assertLessEqual(ui_scale.details_width(width), ui_scale.DESIGN_TOKENS["details_max"])
            self.assertGreaterEqual(ui_scale.details_width(width), ui_scale.DESIGN_TOKENS["details_min"])

    def test_cover_source_rect_keeps_aspect(self):
        x, y, w, h = ui_scale.cover_source_rect(1920, 1080, 64, 64)
        self.assertAlmostEqual(w, 1080)
        self.assertAlmostEqual(x, 420)
        self.assertEqual((y, h), (0.0, 1080.0))
        x, y, w, h = ui_scale.cover_source_rect(400, 800, 64, 44)
        self.assertAlmostEqual(w / h, 64 / 44)
        self.assertEqual(x, 0.0)


@requires_qt
class ScalerTests(unittest.TestCase):
    """The live scaler on the real main window (offscreen)."""

    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        styles = ROOT / "app" / "styles"
        cls.base_qss = "".join(
            (styles / name).read_text(encoding="utf-8") + "\n"
            for name in ("theme.qss", "reports.qss", "excel_sync.qss") if (styles / name).is_file()
        )
        cls.previous_qss = cls.app.styleSheet()
        from PySide6.QtGui import QFont

        cls.previous_font = cls.app.font()
        cls.app.setFont(QFont("Segoe UI", 10))  # the app font main.py sets (text metrics drive the breakpoints)

    @classmethod
    def tearDownClass(cls):
        ui_scale.uninstall()
        cls.app.setStyleSheet(cls.previous_qss)
        cls.app.setFont(cls.previous_font)

    def setUp(self):
        self.scaler = ui_scale.install(self.app, self.base_qss, zoom=1.0, debounce_ms=0)
        from app.main_window import MainWindow

        self.window = MainWindow()
        self.window.resize(1366, 768)
        self.window.show()
        self._settle()

    def tearDown(self):
        self.window.close()
        self.window.window_shadow.close()
        self.window.deleteLater()
        ui_scale.uninstall()
        self.app.processEvents()

    def _settle(self):
        for _ in range(3):
            self.app.processEvents()
        self.scaler.flush()
        for _ in range(3):
            self.app.processEvents()

    def _resize(self, width, height):
        self.window.resize(width, height)
        self._settle()

    def test_factor_follows_window_width_debounced(self):
        self.assertEqual(ui_scale.current_factor(), 1.0)
        self._resize(1920, 1080)
        # v1.34.0: "Auto (fits window)" is also capped by the window height (1080 / 1000 -> 1.05; was 1.25 = width only)
        self.assertEqual(ui_scale.current_factor(), 1.05)
        self._resize(2400, 1600)
        self.assertEqual(ui_scale.current_factor(), 1.4)  # tall window: the width (18 px cap) decides again
        self._resize(2560, 1400)
        self.assertEqual(ui_scale.current_factor(), 1.4)
        self.assertIn("font-size: 18px", self.window.header.styleSheet())  # scoped scaled QSS
        self.assertIn("font-size: 18px", self.window.stack.currentWidget().styleSheet())
        self.assertEqual(self.app.styleSheet(), self.base_qss)            # the app-wide sheet stays the design
        self._resize(1366, 768)
        self.assertEqual(ui_scale.current_factor(), 1.0)

    def test_saved_zoom_is_ignored(self):
        """v1.41.0: Settings > Interface size is gone - a zoom an older version saved is ignored (and removed)."""
        settings = ui_scale._settings()
        settings.setValue(ui_scale.ZOOM_SETTING_KEY, 1.25)
        settings.sync()
        self.assertEqual(ui_scale.load_zoom(), 1.0)
        self.assertFalse(ui_scale._settings().contains(ui_scale.ZOOM_SETTING_KEY))
        self.assertFalse(hasattr(ui_scale, "set_user_zoom"))
        self._settle()
        self.assertEqual(ui_scale.current_factor(), 1.0)

    def test_sizes_round_trip_without_drift(self):
        sidebar_button = next(iter(self.window.sidebar.buttons.values()))
        header_height = self.window.header.height()
        button_height = sidebar_button.height()
        icon_size = sidebar_button.iconSize()
        self._resize(2560, 1400)
        self.assertEqual(self.window.header.height(), ui_scale.scaled(61, 1.4))
        self.assertEqual(sidebar_button.height(), ui_scale.scaled(44, 1.4))
        self.assertEqual(sidebar_button.iconSize(), QSize(32, 32))
        self._resize(1920, 1080)
        self._resize(1366, 768)
        self.assertEqual(self.window.header.height(), header_height)
        self.assertEqual(sidebar_button.height(), button_height)
        self.assertEqual(sidebar_button.iconSize(), icon_size)

    def test_left_nav_min_max_widths(self):
        for width, design_nav in ((1000, 74), (1366, 218), (1920, 252), (2560, 288), (3840, 288)):
            self._resize(width, 900)
            factor = ui_scale.current_factor()
            expected = ui_scale.scaled(ui_scale.nav_width(ui_scale.design_width(width)), factor)
            self.assertEqual(self.window.sidebar.width(), expected, width)
            self.assertLessEqual(self.window.sidebar.width(), ui_scale.scaled(288, factor))
            self.assertLess(self.window.sidebar.width(), width * 0.2)

    def test_details_panels_stay_inside_min_max_and_content_fills(self):
        self.window.navigate("creators")
        page = self.window.stack.currentWidget().page
        page.select_creator(page.cards[0].creator.username)
        page.details_scroll.show()
        for width in (1366, 1920, 2560, 3840):
            self._resize(width, 1000)
            page._apply_layout(page.width())
            self.app.processEvents()
            factor = ui_scale.current_factor()
            details = page.details_scroll.width()
            self.assertGreaterEqual(details, ui_scale.scaled(360, factor) - 1, width)
            self.assertLessEqual(details, ui_scale.scaled(460, factor) + 1, width)
            self.assertGreater(page.gallery_panel.width(), details, width)
        self.window.navigate("videos")
        videos = self.window.stack.currentWidget().page
        videos.details_scroll.show()
        for width in (1366, 2560):
            self._resize(width, 1000)
            videos._apply_layout(videos.width())
            self.app.processEvents()
            factor = ui_scale.current_factor()
            self.assertLessEqual(videos.details_scroll.width(), ui_scale.scaled(460, factor) + 1)
            self.assertGreaterEqual(videos.details_scroll.width(), ui_scale.scaled(350, factor) - 1)

    def test_grid_columns_grow_with_width(self):
        results = []
        for width in (1000, 1366, 1920, 3840):
            self._resize(width, 1000)
            self.window.navigate("assets")
            assets = self.window.stack.currentWidget().page
            assets.hide_details()
            self.app.processEvents()
            assets._apply_layout()
            self.window.navigate("creators")
            creators = self.window.stack.currentWidget().page
            creators.details_scroll.hide()
            self.app.processEvents()
            creators._apply_layout(creators.width())
            results.append((creators._gallery_columns, assets._card_columns))
        self.assertEqual([c for c, _ in results], sorted(c for c, _ in results))
        self.assertEqual([a for _, a in results], sorted(a for _, a in results))
        self.assertGreater(results[-1][0], results[0][0])
        self.assertGreater(results[-1][1], results[0][1])

    def test_video_table_caption_stretches_and_rows_scale(self):
        self.window.navigate("videos")
        table = self.window.stack.currentWidget().page.table
        self._resize(1366, 900)
        narrow_caption = table.columnWidth(3)
        self._resize(2560, 1400)
        factor = ui_scale.current_factor()
        self.assertGreater(table.columnWidth(3), narrow_caption)
        self.assertEqual(table.columnWidth(9), ui_scale.scaled(112, factor))
        if table.rowCount():
            self.assertEqual(table.rowHeight(0), ui_scale.scaled(56, factor))

    def test_settings_platform_cards_use_balanced_columns(self):
        self.window.navigate("settings")
        settings = self.window.stack.currentWidget().page
        for width in (1000, 1366, 3840):
            self._resize(width, 1000)
            settings.apply_ui_scale()
            self.assertIn(settings.platform_section._columns, (1, 2, 4))
        self.assertFalse(hasattr(settings, "ui_scale_combo"))   # v1.41.0: Interface size removed

    def test_key_controls_are_not_clipped(self):
        failures = []
        for width, height in ((1366, 768), (1920, 1080), (2560, 1400)):
            self._resize(width, height)
            for key in ("dashboard", "creators", "videos", "assets", "settings"):
                self.window.navigate(key)
                self.app.processEvents()
                failures += [f"{width} {key}: {issue}" for issue in clipped_controls(self.window)]
        self.assertEqual(failures, [], "\n".join(failures[:40]))

    def test_my_assets_narrow_column_wraps_chips_and_scrolls_stats(self):
        """900 x 640 minimum window with Details open: chips 2 x 2, search below the combos, stats scroll."""
        self.window.navigate("assets")
        assets = self.window.stack.currentWidget().page
        if assets.cards:
            assets.select_asset(assets.cards[0].asset.identifier)
        assets.details_scroll.show()
        self._resize(900, 640)
        assets._apply_layout()
        self.app.processEvents()
        self.assertLess(assets._main_width(), 520)
        self.assertEqual(assets._chip_columns, 2)
        self.assertTrue(assets._tools_stacked)
        self.assertIs(assets.stats_box.parentWidget(), assets.cards_host)
        for button in assets.tab_buttons.values():  # every chip fits inside the list column
            right = button.mapTo(assets.main, button.rect().topRight()).x()
            self.assertLessEqual(right, assets.main.width(), button.text())
        self._resize(1920, 1080)
        assets.hide_details()
        self.app.processEvents()
        assets._apply_layout()
        self.assertEqual(assets._chip_columns, len(assets.FILTER_TABS))
        self.assertFalse(assets._tools_stacked)
        self.assertIs(assets.stats_box.parentWidget(), assets.main)


def clipped_controls(window) -> list[str]:
    """Visible text controls in the header, the left nav and the current page's own controls whose text does not fit."""
    from app.widgets.common import ElidedLabel

    roots = [window.header, window.sidebar, window.stack.currentWidget()]
    issues = []
    for root in roots:
        for widget in root.findChildren(QAbstractButton) + root.findChildren(QComboBox) + root.findChildren(QLineEdit) \
                + root.findChildren(QLabel):
            if not widget.isVisibleTo(window) or widget.width() <= 1 or widget.height() <= 1:
                continue
            if widget.window() is not window:
                continue
            metrics = widget.fontMetrics()
            if isinstance(widget, QLabel):
                text = widget.text()
                if not text or widget.wordWrap() or isinstance(widget, ElidedLabel) or "<" in text or "\n" in text:
                    continue
                if widget.textFormat() not in (0, 2) and "&" in text:
                    continue
                if metrics.horizontalAdvance(text) > widget.contentsRect().width() + 2:
                    issues.append(f"label {text!r} {metrics.horizontalAdvance(text)}>{widget.contentsRect().width()}")
                elif metrics.height() > widget.contentsRect().height() + 3:
                    issues.append(f"label {text!r} height {metrics.height()}>{widget.contentsRect().height()}")
                continue
            hint = widget.minimumSizeHint()
            text = widget.text() if hasattr(widget, "text") and isinstance(widget, QAbstractButton) else ""
            if isinstance(widget, QAbstractButton) and text and widget.width() + 2 < hint.width():
                issues.append(f"button {text!r} width {widget.width()}<{hint.width()}")
            if widget.height() + 2 < min(hint.height(), metrics.height() + 4):
                label = text or widget.objectName() or type(widget).__name__
                issues.append(f"{type(widget).__name__} {label!r} height {widget.height()}<{hint.height()}")
    return issues


if __name__ == "__main__":
    unittest.main()
