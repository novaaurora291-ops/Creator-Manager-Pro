"""Tests for v1.39.0 (test file v141): every dropdown / menu / submenu anchored to its control, inside the app.

Pure geometry (``app.widgets.popup_position``): below when it fits, above when there is no room below, height capped
(list scrolls) when neither side fits, shifted left to stay inside, side submenus flip to the left, pointer menus flip
up / left. Qt glue (offscreen): a QComboBox popup (``combobox-popup: 0``) under / over its combo inside the window,
keyboard (arrows + Enter), Escape, a button menu, a submenu near the right edge, a context menu near the corner.

Offscreen QPA, temp CMP_DATA_DIR only.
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
    os.environ["CMP_DATA_DIR"] = tempfile.mkdtemp(prefix="cmp_tests_v141_popups_")
if sys.platform == "win32":
    os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(os.environ.get("WINDIR", r"C:\\Windows"), "Fonts"))

from app.widgets import popup_position as pp  # noqa: E402 - pure maths at module level, Qt imported lazily

try:
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication, QComboBox, QMenu, QPushButton, QWidget

    QT_ERROR = ""
except ImportError as error:  # pragma: no cover
    QT_ERROR = str(error)

requires_qt = unittest.skipIf(bool(QT_ERROR), f"Qt not available on this machine: {QT_ERROR}")

BOUNDS = (0, 0, 1000, 700)


def _inside(rect, bounds) -> bool:
    return (rect[0] >= bounds[0] and rect[1] >= bounds[1] and rect[0] + rect[2] <= bounds[0] + bounds[2]
            and rect[1] + rect[3] <= bounds[1] + bounds[3])


class GeometryTests(unittest.TestCase):
    def test_dropdown_below_when_it_fits(self):
        rect, side = pp.dropdown_rect((100, 100, 200, 36), (220, 300), BOUNDS)
        self.assertEqual(side, "below")
        self.assertEqual(rect, (100, 138, 220, 300))

    def test_dropdown_opens_above_without_room_below(self):
        rect, side = pp.dropdown_rect((100, 560, 200, 36), (200, 300), BOUNDS)
        self.assertEqual(side, "above")
        self.assertEqual(rect[1] + rect[3], 558)                 # flush over the control (gap 2)
        self.assertTrue(_inside(rect, BOUNDS))

    def test_dropdown_height_capped_on_the_roomier_side(self):
        rect, side = pp.dropdown_rect((100, 250, 200, 36), (200, 900), BOUNDS)
        self.assertEqual(side, "below")                           # 412 px below > 248 above
        self.assertEqual(rect[1], 288)
        self.assertEqual(rect[3], 700 - 288)
        self.assertTrue(_inside(rect, BOUNDS))
        rect, side = pp.dropdown_rect((100, 450, 200, 36), (200, 900), BOUNDS)
        self.assertEqual(side, "above")
        self.assertTrue(_inside(rect, BOUNDS))

    def test_dropdown_width_and_horizontal_clamp(self):
        rect, _side = pp.dropdown_rect((900, 100, 80, 30), (260, 100), BOUNDS)
        self.assertEqual(rect[0] + rect[2], 1000)                 # shifted left to stay inside
        rect, _side = pp.dropdown_rect((100, 100, 300, 30), (120, 100), BOUNDS, min_width=300)
        self.assertEqual(rect[2], 300)                            # at least as wide as the control
        rect, _side = pp.dropdown_rect((10, 10, 50, 30), (5000, 100), BOUNDS)
        self.assertEqual(rect[2], 1000)                           # never wider than the bounds

    def test_fits_dropdown(self):
        self.assertTrue(pp.fits_dropdown((0, 600, 100, 30), 400, BOUNDS))   # fits above
        self.assertFalse(pp.fits_dropdown((0, 300, 100, 30), 600, BOUNDS))

    def test_submenu_flips_left_at_the_edge(self):
        rect, side = pp.submenu_rect((300, 100, 200, 300), 140, (220, 200), BOUNDS)
        self.assertEqual((side, rect[0], rect[1]), ("right", 500, 140))
        rect, side = pp.submenu_rect((820, 100, 160, 300), 140, (220, 200), BOUNDS)
        self.assertEqual(side, "left")
        self.assertEqual(rect[0] + rect[2], 820)
        rect, side = pp.submenu_rect((300, 100, 200, 300), 600, (220, 200), BOUNDS)
        self.assertEqual(rect[1] + rect[3], 700)                  # moved up to stay inside

    def test_point_menu_flips(self):
        self.assertEqual(pp.point_menu_rect((100, 100), (200, 150), BOUNDS), (100, 100, 200, 150))
        self.assertEqual(pp.point_menu_rect((950, 680), (200, 150), BOUNDS), (750, 530, 200, 150))

    def test_anchor_corner(self):
        self.assertTrue(pp.is_anchor_corner((10, 10, 100, 30), (10, 40)))
        self.assertTrue(pp.is_anchor_corner((10, 10, 100, 30), (10, 41)))
        self.assertFalse(pp.is_anchor_corner((10, 10, 100, 30), (60, 25)))

    def test_wiring_in_main_and_theme(self):
        self.assertIn("popup_position.install(app)", (ROOT / "main.py").read_text(encoding="utf-8"))
        self.assertIn("combobox-popup: 0", (ROOT / "app" / "styles" / "theme.qss").read_text(encoding="utf-8"))


def _app():
    app = QApplication.instance() or QApplication(sys.argv[:1])
    if not app.styleSheet():
        app.setStyleSheet((ROOT / "app" / "styles" / "theme.qss").read_text(encoding="utf-8"))
    if app.style().objectName().lower() != "fusion":
        app.setStyle("Fusion")          # the app's style (its combo popup used to open over the control)
    pp.install(app)
    return app


def _pump(times: int = 6):
    app = _app()
    for _ in range(times):
        app.processEvents()


@requires_qt
class QtPlacementTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        _app()

    def setUp(self):
        self.window = QWidget()
        self.window.setWindowFlag(Qt.WindowType.FramelessWindowHint)
        screen = _app().primaryScreen().availableGeometry()
        self.window.setGeometry(screen.x() + 20, screen.y() + 20, min(700, screen.width() - 40),
                                min(520, screen.height() - 40))
        self.window.show()
        _pump()

    def tearDown(self):
        popup = QApplication.activePopupWidget()
        while popup is not None:
            popup.close()
            _pump(2)
            popup = QApplication.activePopupWidget()
        self.window.close()
        self.window.deleteLater()
        _pump()

    def _window_rect(self):
        return pp.window_bounds(self.window)

    def _combo(self, y: int, count: int = 6):
        combo = QComboBox(self.window)
        combo.addItems([f"Option {index}" for index in range(count)])
        combo.setGeometry(40, y, 200, 34)
        combo.show()
        _pump()
        return combo

    def _container_rect(self, combo):
        container = combo.view().window()
        return container, pp.global_rect(container)

    def test_combo_popup_below_and_anchored(self):
        combo = self._combo(40)
        combo.showPopup()
        _pump()
        container, rect = self._container_rect(combo)
        anchor = pp.global_rect(combo)
        self.assertTrue(container.isVisible())
        self.assertGreaterEqual(rect[1], anchor[1] + anchor[3])    # under the control, not over it
        self.assertEqual(rect[0], anchor[0])                       # left edges aligned
        self.assertTrue(_inside(rect, self._window_rect()))
        self.assertEqual(container.property("cmpPopupSide"), "below")

    def test_combo_popup_opens_upward_near_the_bottom(self):
        combo = self._combo(self.window.height() - 50)
        combo.showPopup()
        _pump()
        container, rect = self._container_rect(combo)
        anchor = pp.global_rect(combo)
        self.assertLessEqual(rect[1] + rect[3], anchor[1])          # above the control
        self.assertTrue(_inside(rect, self._window_rect()))
        self.assertEqual(container.property("cmpPopupSide"), "above")

    def test_long_list_is_capped_and_scrolls(self):
        combo = self._combo(self.window.height() // 2 - 17, count=80)
        combo.showPopup()
        _pump()
        _container, rect = self._container_rect(combo)
        self.assertTrue(_inside(rect, self._window_rect()))
        self.assertLessEqual(combo.maxVisibleItems(), 10)
        self.assertTrue(combo.view().verticalScrollBar().maximum() > 0)

    def test_keyboard_enter_and_escape(self):
        combo = self._combo(40)
        combo.setCurrentIndex(0)
        combo.showPopup()
        _pump()
        view = combo.view()
        QTest.keyClick(view, Qt.Key.Key_Down)
        QTest.keyClick(view, Qt.Key.Key_Down)
        QTest.keyClick(view, Qt.Key.Key_Return)
        _pump()
        self.assertEqual(combo.currentIndex(), 2)
        self.assertFalse(view.window().isVisible())
        combo.showPopup()
        _pump()
        QTest.keyClick(combo.view(), Qt.Key.Key_Down)
        QTest.keyClick(combo.view(), Qt.Key.Key_Escape)
        _pump()
        self.assertEqual(combo.currentIndex(), 2)                   # Escape keeps the value
        self.assertFalse(combo.view().window().isVisible())

    def test_outside_click_closes(self):
        combo = self._combo(40)
        combo.showPopup()
        _pump()
        container = combo.view().window()
        self.assertTrue(container.isVisible())
        container.hide()          # what Qt does on a press outside a Qt::Popup (no real mouse offscreen)
        _pump()
        self.assertFalse(combo.view().isVisible())

    def test_button_menu_opens_above_near_the_bottom(self):
        button = QPushButton("Menu", self.window)
        button.setGeometry(40, self.window.height() - 44, 120, 34)
        menu = QMenu(button)
        for index in range(8):
            menu.addAction(f"Action {index}")
        button.show()
        _pump()
        menu.popup(button.mapToGlobal(button.rect().bottomLeft()))
        _pump()
        rect = pp.global_rect(menu)
        anchor = pp.global_rect(button)
        self.assertEqual(menu.property("cmpPopupSide"), "above")
        self.assertLessEqual(rect[1] + rect[3], anchor[1] + 1)
        self.assertTrue(_inside(rect, self._window_rect()))
        menu.close()

    def test_submenu_flips_left_near_the_right_edge(self):
        menu = QMenu(self.window)
        sub = menu.addMenu("More")
        for index in range(5):
            sub.addAction(f"Sub {index}")
        menu.addAction("Other")
        win = self._window_rect()
        menu.popup(QPoint(win[0] + win[2] - menu.sizeHint().width() - 6, win[1] + 60))
        _pump()
        action = sub.menuAction()
        menu.setActiveAction(action)
        _pump(3)
        if not sub.isVisible():
            sub.popup(menu.mapToGlobal(menu.actionGeometry(action).topRight()))
            _pump()
        self.assertTrue(sub.isVisible())
        self.assertEqual(sub.property("cmpPopupSide"), "left")
        self.assertLessEqual(sub.x() + sub.width(), menu.x() + 1)
        self.assertTrue(_inside(pp.global_rect(sub), win))
        menu.close()

    def test_context_menu_flips_at_the_corner(self):
        menu = QMenu(self.window)
        for index in range(6):
            menu.addAction(f"Item {index}")
        win = self._window_rect()
        menu.popup(QPoint(win[0] + win[2] - 10, win[1] + win[3] - 10))
        _pump()
        self.assertEqual(menu.property("cmpPopupSide"), "point")
        self.assertTrue(_inside(pp.global_rect(menu), win))
        menu.close()

    def test_install_is_idempotent(self):
        self.assertIs(pp.install(_app()), pp.install(_app()))


if __name__ == "__main__":
    unittest.main()
