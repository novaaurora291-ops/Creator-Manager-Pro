"""v1.59.2 CMP-styled message boxes replacing the QMessageBox helpers app-wide."""

import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


def _app():
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


class HelperTests(unittest.TestCase):
    def test_action_word_and_destructive(self):
        from app.widgets.cmp_message import action_word, is_destructive

        self.assertEqual(action_word("Delete Assets (3)"), "Delete")
        self.assertEqual(action_word("Reset to defaults"), "Reset")
        self.assertEqual(action_word("Download All"), "Download")
        self.assertEqual(action_word("Creator not found"), "")
        self.assertTrue(is_destructive("Delete Video"))
        self.assertTrue(is_destructive("Delete records?"))
        self.assertFalse(is_destructive("Download All", "Download 3 videos?"))


class DialogTests(unittest.TestCase):
    def setUp(self):
        _app()

    def _answer(self, pick):
        from PySide6.QtCore import QTimer
        from PySide6.QtWidgets import QApplication

        from app.widgets.cmp_message import CmpMessageDialog

        def run():
            for widget in QApplication.topLevelWidgets():
                if isinstance(widget, CmpMessageDialog) and widget.isVisible():
                    pick(widget)
        QTimer.singleShot(120, run)

    def test_install_replaces_helpers_and_returns_buttons(self):
        from PySide6.QtWidgets import QMessageBox

        from app.widgets import cmp_message

        original = QMessageBox.question
        cmp_message.install()
        self.addCleanup(cmp_message.uninstall)
        self.assertIsNot(QMessageBox.question, original)
        SB = QMessageBox.StandardButton
        self._answer(lambda d: d.button_widgets[SB.Yes].click())
        self.assertEqual(QMessageBox.question(None, "Delete Video", "Delete this saved video?",
                                              SB.Yes | SB.No, SB.No), SB.Yes)
        self._answer(lambda d: d.reject())                          # Esc / close = No
        self.assertEqual(QMessageBox.question(None, "Delete Video", "x", SB.Yes | SB.No, SB.No), SB.No)
        self._answer(lambda d: d.button_widgets[SB.Ok].click())
        self.assertEqual(QMessageBox.information(None, "Report exported", "Saved"), SB.Ok)
        self._answer(lambda d: d.reject())
        self.assertEqual(QMessageBox.warning(None, "Missing name", "Asset name is required."), SB.Ok)
        cmp_message.uninstall()
        self.assertIs(QMessageBox.question, original)

    def test_looks(self):
        from PySide6.QtWidgets import QMessageBox

        from app.widgets.cmp_message import CmpMessageDialog

        SB = QMessageBox.StandardButton
        delete = CmpMessageDialog(None, "question", "Delete Assets (3)", "Delete 3 assets?", SB.Yes | SB.No, SB.No)
        self.addCleanup(delete.deleteLater)
        self.assertEqual(delete.button_widgets[SB.Yes].text(), "Delete")
        self.assertEqual(delete.button_widgets[SB.No].text(), "Cancel")
        self.assertEqual(delete.button_widgets[SB.Yes].objectName(), "CmpMsgDanger")
        self.assertEqual(delete.badge.property("tone"), "danger")
        self.assertTrue(delete.button_widgets[SB.No].isDefault())      # Enter never deletes by accident
        ask = CmpMessageDialog(None, "question", "Download All", "Download 3?", SB.Yes | SB.No, SB.Yes)
        self.addCleanup(ask.deleteLater)
        self.assertEqual(ask.button_widgets[SB.Yes].objectName(), "CmpMsgPrimary")
        self.assertEqual(ask.badge.property("tone"), "lime")
        warn = CmpMessageDialog(None, "warning", "Import File", "Could not read the file")
        self.addCleanup(warn.deleteLater)
        self.assertEqual(warn.badge.property("tone"), "warn")
        self.assertEqual(list(warn.button_widgets), [SB.Ok])
        self.assertEqual(warn.windowTitle(), "Import File - Creator Manager Pro")
        long = CmpMessageDialog(None, "warning", "Some creators were not saved", "\n".join(f"row {i}" for i in range(30)))
        self.addCleanup(long.deleteLater)
        self.assertIsNotNone(long.findChild(__import__("PySide6.QtWidgets", fromlist=["QScrollArea"]).QScrollArea))

    def test_main_installs(self):
        from pathlib import Path

        text = (Path(__file__).resolve().parent.parent / "main.py").read_text(encoding="utf-8")
        self.assertLess(text.index("cmp_message.install()"), text.index("start_splash()"))


if __name__ == "__main__":
    unittest.main()
