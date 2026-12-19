"""v1.42.2 Edit Asset dialog: frameless rounded card (own ×, Esc, drag by header, dim backdrop), header (avatar, title,
elided name, platform + status chips), form left / Linked Creators panel right (count badge, numbered rows, × unlink,
search, "+ Link", greyed "Linked"), link / unlink only on Save, size limits, Add Asset still uses the picker inline.
Offscreen, temp stores, exec patched."""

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

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
if not os.environ.get("CMP_DATA_DIR"):
    os.environ["CMP_DATA_DIR"] = tempfile.mkdtemp(prefix="cmp_tests_v149_")

try:
    from PySide6.QtCore import QEvent, QPoint, QPointF, QSize, Qt
    from PySide6.QtGui import QKeyEvent, QMouseEvent
    from PySide6.QtWidgets import QApplication, QDialog

    QT_ERROR = ""
except ImportError as error:  # pragma: no cover
    QT_ERROR = str(error)

requires_qt = unittest.skipIf(bool(QT_ERROR), f"Qt not available: {QT_ERROR}")

CREATORS = (("braid.queen", "Braid Queen", "48.2K"), ("silkpress.diary", "Silk Press Diary", "26400"),
            ("locs.by.lena", "Locs by Lena", "13.8K"),
            ("curl.theory", "Curl Theory With A Very Long Display Name That Must Elide In The Row", "9100"))
LONG_NAME = "The Extremely Long Official Braids And Silk Press Community Page For Testing Elision " * 2


def _app():
    app = QApplication.instance() or QApplication(sys.argv[:1])
    if not app.styleSheet():
        app.setStyleSheet((ROOT / "app" / "styles" / "theme.qss").read_text(encoding="utf-8"))
    return app


@requires_qt
class CardSizeTests(unittest.TestCase):
    def test_limits(self):
        from app.pages.assets import edit_card_size

        self.assertEqual(edit_card_size(QSize(1920, 1040), 1920).width(), 1200)
        self.assertEqual(edit_card_size(QSize(1920, 1040), 1920).height(), 860)
        self.assertEqual(edit_card_size(QSize(1366, 728), 1366).width(), int(1366 * .72))
        self.assertEqual(edit_card_size(QSize(1366, 728), 1366).height(), 728 - 48)
        self.assertEqual(edit_card_size(QSize(1600, 900), 1000).width(), 960)  # min width
        small = edit_card_size(QSize(900, 600), 900)  # never larger than the screen
        self.assertLessEqual(small.width(), 900 - 48)
        self.assertLessEqual(small.height(), 600 - 48)


@requires_qt
class EditAssetDialogTests(unittest.TestCase):
    def setUp(self):
        from app.data.sample_data import Creator
        from app.storage.creator_store import CreatorStore
        from app.storage.library_store import AssetRecord, LibraryStore

        self.app = _app()
        self.tmp = Path(tempfile.mkdtemp(prefix="cmp_v149_"))
        self.store = LibraryStore(self.tmp / "creators.db")
        cstore = CreatorStore(self.tmp / "creators.db")
        for username, name, followers in CREATORS:
            cstore.add(Creator(username="@" + username, niche="Styling & Care", followers=followers, views="0",
                               videos=0, pending=0, avatar=1, platform="Instagram", display_name=name,
                               source="manual"))
        self.creators = cstore.list_creators()
        self.record = self.store.add_asset(AssetRecord(name=LONG_NAME.strip(), platform="YouTube",
                                                       handle="@longpage", linked_creators="@braid.queen"))
        self.patch = mock.patch("app.pages.assets.QMessageBox")
        self.message_box = self.patch.start()
        self.widgets = []

    def tearDown(self):
        self.patch.stop()
        for widget in self.widgets:
            widget.close()
            widget.deleteLater()
        self.app.processEvents()

    def _ident(self):
        from app.services.asset_import import STORE_ID_OFFSET

        return STORE_ID_OFFSET + self.record.id

    def _page(self):
        from app.pages.assets import AssetsPage

        page = AssetsPage(store=self.store)
        page.creators_override = self.creators
        page.resize(1440, 900)
        self.widgets.append(page)
        return page

    def _dialog(self):
        from app.pages.assets import AssetDialog

        page = self._page()
        dialog = AssetDialog(page._asset(self._ident()), parent=page, creators=self.creators)
        self.widgets.append(dialog)
        return dialog

    def test_frameless_translucent_card(self):
        dialog = self._dialog()
        self.assertTrue(dialog.windowFlags() & Qt.WindowType.FramelessWindowHint)
        self.assertTrue(dialog.testAttribute(Qt.WidgetAttribute.WA_TranslucentBackground))
        self.assertEqual(dialog.card.objectName(), "EditAssetCard")
        self.assertEqual(dialog.backdropColor.alpha() > 0, True)  # dim backdrop colour comes from theme.qss
        dialog.show()
        self.app.processEvents()
        self.assertTrue(dialog.rect().contains(dialog.card.geometry()))

    def test_close_button_and_escape(self):
        dialog = self._dialog()
        dialog.show()
        dialog.close_button.click()
        self.assertEqual(dialog.result(), QDialog.DialogCode.Rejected)
        self.assertFalse(dialog.isVisible())
        dialog.show()
        dialog.setResult(-1)
        QApplication.sendEvent(dialog, QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Escape, Qt.KeyboardModifier.NoModifier))
        self.assertEqual(dialog.result(), QDialog.DialogCode.Rejected)

    def test_header_name_elided_chips(self):
        dialog = self._dialog()
        dialog.show()
        self.app.processEvents()
        self.assertEqual(dialog.title.text(), "Edit Asset")
        self.assertEqual(dialog.name_label.toolTip(), LONG_NAME.strip())
        self.assertNotEqual(dialog.name_label.text(), LONG_NAME.strip())  # elided
        self.assertLessEqual(dialog.header.sizeHint().width(), dialog.card.width() + 1)
        self.assertEqual(dialog.platform_text.text(), "YouTube")
        dialog.form.status.setCurrentText("Paused")
        self.assertEqual(dialog.status_chip.text(), "Paused")
        self.assertEqual(dialog.status_chip.property("status"), "paused")
        dialog.form.name.setText("Short")
        self.assertEqual(dialog.name_label.text(), "Short")

    def test_two_panels_all_fields(self):
        dialog = self._dialog()
        form = dialog.form
        for name in ("name", "handle", "platform", "asset_type", "monetization", "status", "niche", "country",
                     "followers", "earnings", "email", "youtube_channel", "notes"):
            self.assertTrue(form.isAncestorOf(getattr(form, name)), name)
        self.assertTrue(dialog.linked_panel.isAncestorOf(form.creators))
        self.assertFalse(form.isAncestorOf(form.creators))
        self.assertTrue(form.creators.fill)
        dialog.show()
        self.app.processEvents()
        self.assertGreater(dialog.form_panel.width(), dialog.linked_panel.width())
        self.assertEqual(dialog.save_button.text(), "Save Asset")
        self.assertEqual(dialog.save_button.objectName(), "AssetFooterPrimary")
        self.assertEqual(dialog.cancel_button.objectName(), "AssetFooterSecondary")

    def test_card_never_larger_than_screen_and_drag_clamped(self):
        dialog = self._dialog()
        dialog.show()
        self.app.processEvents()
        available = dialog._available()
        self.assertLessEqual(dialog.card.width(), min(dialog.MAX_CARD_WIDTH, available.width()))
        self.assertLessEqual(dialog.card.height(), available.height())
        dialog.drag_card_to(QPoint(-5000, -5000))
        self.assertEqual(dialog.card.pos(), QPoint(0, 0))
        dialog.drag_card_to(QPoint(5000, 5000))
        self.assertTrue(dialog.rect().contains(dialog.card.geometry()))

    def test_header_drag_moves_card(self):
        dialog = self._dialog()
        dialog._fit()
        dialog.setGeometry(0, 0, dialog.card.width() + 400, dialog.card.height() + 300)
        start = dialog.card.pos()
        local = QPointF(40, 20)
        glob = QPointF(dialog.header.mapToGlobal(local.toPoint()))
        for kind, offset, buttons in ((QEvent.Type.MouseButtonPress, 0, Qt.MouseButton.LeftButton),
                                      (QEvent.Type.MouseMove, 60, Qt.MouseButton.LeftButton),
                                      (QEvent.Type.MouseButtonRelease, 60, Qt.MouseButton.NoButton)):
            point = glob + QPointF(offset, offset / 2)
            event = QMouseEvent(kind, local, point, Qt.MouseButton.LeftButton, buttons, Qt.KeyboardModifier.NoModifier)
            dialog.eventFilter(dialog.header, event)
        self.assertEqual(dialog.card.pos(), start + QPoint(60, 30))

    def test_picker_rows_badge_link_unlink(self):
        dialog = self._dialog()
        picker = dialog.form.creators
        self.assertEqual(picker.count_badge.text(), "1")
        self.assertEqual(list(picker.linked_rows), ["braid.queen"])
        self.assertEqual(picker.linked_rows["braid.queen"].number_label.text(), "1")
        linked = picker.rows["braid.queen"]
        self.assertEqual(linked.check.text(), "Linked")
        self.assertFalse(linked.check.isEnabled())
        self.assertEqual(linked.property("checked"), "true")
        free = picker.rows["locs.by.lena"]
        self.assertEqual(free.check.text(), "+ Link")
        free.check.click()
        self.assertEqual(picker.count_badge.text(), "2")
        self.assertEqual([r.number_label.text() for r in picker.linked_rows.values()], ["1", "2"])
        self.assertEqual(free.check.text(), "Linked")
        picker.search.setText("silk")
        self.assertEqual(picker.visible_keys(), ["silkpress.diary"])
        picker.linked_rows["braid.queen"].unlink_button.click()
        self.assertEqual(picker.handles(), ("@locs.by.lena",))
        self.assertEqual(picker.rows["braid.queen"].check.text(), "+ Link")
        self.assertEqual(picker.count_label.text(), "1 selected")

    def test_long_creator_name_never_hides_link_button(self):
        dialog = self._dialog()
        dialog.show()
        self.app.processEvents()
        picker = dialog.form.creators
        long_row, short_row = picker.rows["curl.theory"], picker.rows["locs.by.lena"]
        # the long name elides: it does not make its row (and so the list) any wider than a short-name row
        self.assertLess(long_row.minimumSizeHint().width(), short_row.minimumSizeHint().width() + 20)
        self.assertNotEqual(long_row.name_label.text(), long_row.name_label.toolTip())
        self.assertEqual(dialog.form.name.cursorPosition(), 0)

    def _edit(self, page, action, accept=True):
        def fake_exec(dialog):
            action(dialog)
            if accept:
                dialog._accept()
                return dialog.result()
            dialog.reject()
            return QDialog.DialogCode.Rejected

        with mock.patch("app.pages.assets.AssetDialog.exec", fake_exec):
            page.edit_asset(self._ident())

    def test_link_unlink_applied_only_on_save(self):
        page = self._page()
        page.select_asset(self._ident())

        def change(dialog):
            picker = dialog.form.creators
            picker.linked_rows["braid.queen"].unlink_button.click()
            picker.rows["silkpress.diary"].check.click()
            self.assertEqual(self.store.get_asset(self.record.id).linked_creators, "@braid.queen")  # not yet

        self._edit(page, change, accept=False)
        self.assertEqual(self.store.get_asset(self.record.id).linked_creators, "@braid.queen")
        self._edit(page, change, accept=True)
        self.assertEqual(self.store.get_asset(self.record.id).linked_creators, "@silkpress.diary")
        self.assertEqual(page.details.creators_title.text(), "Linked Creators (1)")

    def test_validation_unchanged(self):
        dialog = self._dialog()
        dialog.form.name.setText("")
        dialog._accept()
        self.assertNotEqual(dialog.result(), QDialog.DialogCode.Accepted)
        self.message_box.warning.assert_called()
        dialog.form.name.setText("Okay")
        dialog._accept()
        self.assertEqual(dialog.result(), QDialog.DialogCode.Accepted)

    def test_add_asset_manual_keeps_inline_picker(self):
        from app.pages.assets import AddAssetDialog
        from app.widgets.link_creators import LinkedRow, PickerRow

        dialog = AddAssetDialog()
        self.widgets.append(dialog)
        dialog.set_mode("manual")
        picker = dialog.form.creators
        self.assertTrue(dialog.form.isAncestorOf(picker))
        self.assertFalse(picker.fill)
        self.assertEqual(picker.scroll.height() if picker.scroll.isVisible() else picker.scroll.maximumHeight(),
                         PickerRow.HEIGHT * 3 + 2)
        self.assertEqual(picker.linked_scroll.maximumHeight(), LinkedRow.HEIGHT + 2)
        self.assertEqual(picker.linked_empty.isHidden(), False)
        self.assertEqual(dialog.form.values()["creators"], ())


if __name__ == "__main__":
    unittest.main()
