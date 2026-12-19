"""Tests for v1.39.2: My Assets > Asset Details layout (owner mockup).

Quick Actions = "Open Asset" | "Link Creator" (one row, equal width) + red-outline "Delete Asset" full width directly
below (no "Mark as Monetized" / "Edit Asset"; editing stays on Basic Information "Edit" and the right-click menu);
Linked Creators in rows of three, a short last row centred (5 -> 3 + 2), reflowing by the saved count; no empty band
under Quick Actions (v1.42.0: compact Recent Performance, Quick Actions right below it); a short panel scrolls inside its scroll area.
Temp LibraryStore + CreatorStore only (the real creators.db is never touched).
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
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
if not os.environ.get("CMP_DATA_DIR"):
    os.environ["CMP_DATA_DIR"] = tempfile.mkdtemp(prefix="cmp_tests_v143_")
if sys.platform == "win32":
    os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(os.environ.get("WINDIR", r"C:\\Windows"), "Fonts"))

try:
    from PySide6.QtWidgets import QApplication

    QT_ERROR = ""
except ImportError as error:  # pragma: no cover
    QT_ERROR = str(error)

requires_qt = unittest.skipIf(bool(QT_ERROR), f"Qt not available on this machine: {QT_ERROR}")

HANDLES = ("@peren.coilltons", "@robbworiginal", "@thobarber", "@j_alwaysfresh", "@jatdondonden", "@sixth.one",
           "@seventh.one")


def _app():
    app = QApplication.instance() or QApplication(sys.argv[:1])
    if not app.styleSheet():
        app.setStyleSheet((ROOT / "app" / "styles" / "theme.qss").read_text(encoding="utf-8"))
    return app


class LinkedGridCellTests(unittest.TestCase):
    def test_rows_of_three_short_row_centred(self):
        from app.widgets.assets import linked_grid_cell

        cells = lambda n: [linked_grid_cell(i, n) for i in range(n)]  # noqa: E731
        self.assertEqual(cells(1), [(0, 2, 2)])
        self.assertEqual(cells(2), [(0, 1, 2), (0, 3, 2)])
        self.assertEqual(cells(3), [(0, 0, 2), (0, 2, 2), (0, 4, 2)])
        self.assertEqual(cells(4)[3], (1, 2, 2))
        self.assertEqual(cells(5)[3:], [(1, 1, 2), (1, 3, 2)])
        self.assertEqual(cells(6)[3:], [(1, 0, 2), (1, 2, 2), (1, 4, 2)])
        self.assertEqual(cells(7)[6], (2, 2, 2))


@requires_qt
class AssetDetailsLayoutTests(unittest.TestCase):
    def setUp(self):
        from app.data.sample_data import Creator
        from app.storage.creator_store import CreatorStore
        from app.storage.library_store import AssetRecord, LibraryStore

        self.app = _app()
        self.tmp = Path(tempfile.mkdtemp(prefix="cmp_v143_"))
        self.store = LibraryStore(self.tmp / "creators.db")
        cstore = CreatorStore(self.tmp / "creators.db")
        for index, handle in enumerate(HANDLES):
            cstore.add(Creator(username=handle, niche="Barber & Modern Cuts", followers="10K", views="0", videos=0,
                               pending=0, avatar=index % 6, platform="Instagram", source="manual"))
        self.creators = cstore.list_creators()
        self.record = self.store.add_asset(AssetRecord(
            name="Think With Yash", platform="YouTube", handle="@think_with_yash", page_type="Channel",
            followers=1_319_000, notes="Added with Auto import.", linked_creators=", ".join(HANDLES[:5])))
        self.patch = mock.patch("app.pages.assets.QMessageBox")
        self.message_box = self.patch.start()
        self.widgets = []

    def tearDown(self):
        self.patch.stop()
        for widget in self.widgets:
            widget.close()
            widget.deleteLater()
        self.app.processEvents()

    def _page(self, width=1600, height=1000):
        from app.pages.assets import AssetsPage
        from app.services.asset_import import STORE_ID_OFFSET

        page = AssetsPage(store=self.store)
        page.creators_override = self.creators
        page.resize(width, height)
        page.show()
        self.widgets.append(page)
        self.ident = STORE_ID_OFFSET + self.record.id
        page.select_asset(self.ident)
        self._pump()
        return page

    def _pump(self, rounds=4):
        for _ in range(rounds):
            self.app.processEvents()

    def _relink(self, page, count):
        self.store.update_asset(self.record.id, linked_creators=", ".join(HANDLES[:count]))
        page.reload_saved()
        page.select_asset(self.ident)
        self._pump()

    @staticmethod
    def _tiles(page):
        from app.widgets.assets import LinkedCreatorTile

        grid = page.details.creators_grid
        tiles = [grid.itemAt(i).widget() for i in range(grid.count())]
        return [t for t in tiles if isinstance(t, LinkedCreatorTile)]

    def _rows(self, page):
        """Tiles grouped by their y position (rows), each row as [(x_centre, tile)] left to right."""
        rows: dict[int, list] = {}
        for tile in self._tiles(page):
            top = tile.mapTo(page.details, tile.rect().topLeft()).y()
            rows.setdefault(top, []).append((tile.mapTo(page.details, tile.rect().center()).x(), tile))
        return [sorted(rows[key], key=lambda item: item[0]) for key in sorted(rows)]

    def test_quick_actions_set(self):
        from PySide6.QtWidgets import QPushButton

        page = self._page()
        details = page.details
        self.assertFalse(hasattr(details, "monetize_button"))
        self.assertFalse(hasattr(details, "edit_button"))
        texts = {b.text().strip() for b in details.content.findChildren(QPushButton) if b.isVisible()}
        self.assertNotIn("Mark as Monetized", texts)
        self.assertNotIn("Mark Non-Monetized", texts)
        self.assertNotIn("Edit Asset", texts)
        open_b, link_b, delete_b = details.open_button, details.link_button, details.delete_button
        self.assertEqual((open_b.text().strip(), link_b.text().strip(), delete_b.text().strip()),
                         ("Open Asset", "Link Creator", "Delete Asset"))
        self.assertEqual(delete_b.objectName(), "DangerButton")
        self.assertEqual(open_b.y(), link_b.y())                              # one row
        self.assertLessEqual(abs(open_b.width() - link_b.width()), 2)        # equal width
        self.assertLess(open_b.x(), link_b.x())
        self.assertGreater(delete_b.y(), open_b.y() + open_b.height() - 1)  # directly below
        self.assertLessEqual(delete_b.y() - (open_b.y() + open_b.height()), 14)
        self.assertEqual(delete_b.x(), open_b.x())                            # full width of the two
        self.assertLessEqual(abs(delete_b.geometry().right() - link_b.geometry().right()), 1)

        fired = []
        details.deleteRequested.connect(fired.append)
        delete_b.click()                                   # the page's existing confirmation (answered "No" here)
        self.assertEqual(fired, [self.ident])
        self.assertEqual(self.message_box.question.call_count, 1)
        self.assertIsNotNone(self.store.get_asset(self.record.id))
        # editing stays reachable: Basic Information "Edit" still emits editRequested
        edits = []
        details.editRequested.disconnect(page.edit_asset)   # no modal Edit Asset form in the test
        details.editRequested.connect(edits.append)
        edit_info = next(b for b in details.content.findChildren(type(details.sync_button))
                         if b.text().strip() == "Edit")
        edit_info.click()
        self.assertEqual(edits, [self.ident])

    def test_five_creators_three_plus_two_centred(self):
        page = self._page()
        rows = self._rows(page)
        self.assertEqual([len(row) for row in rows], [3, 2])
        top, bottom = rows
        gaps = [top[1][0] - top[0][0], top[2][0] - top[1][0]]
        self.assertLessEqual(abs(gaps[0] - gaps[1]), 2)                      # evenly spaced
        centre_top = top[1][0]
        centre_bottom = (bottom[0][0] + bottom[1][0]) / 2
        self.assertLessEqual(abs(centre_top - centre_bottom), 2)             # second row centred
        self.assertLessEqual(abs((bottom[1][0] - bottom[0][0]) - gaps[0]), 2)
        for row in rows:                                                       # badges never overlap a neighbour
            for (_, left), (_, right) in zip(row, row[1:]):
                badge = left.unlink_button
                badge_right = badge.mapTo(page.details, badge.rect().topRight()).x()
                right_avatar = right.avatar.mapTo(page.details, right.avatar.rect().topLeft()).x()
                self.assertLess(badge_right, right_avatar)
        for tile in self._tiles(page):                                        # handles readable (not elided to "…")
            self.assertGreaterEqual(tile.name.width(), tile.name.fontMetrics().horizontalAdvance("@j_alwaysfresh") - 2)

    def test_grid_reflows_by_count(self):
        page = self._page()
        for count, shape in ((1, [1]), (2, [2]), (3, [3]), (4, [3, 1]), (6, [3, 3]), (7, [3, 3, 1])):
            self._relink(page, count)
            self.assertEqual(page.details.creators_title.text(), f"Linked Creators ({count})")
            rows = self._rows(page)
            self.assertEqual([len(row) for row in rows], shape, count)
            first_centre = sum(x for x, _ in rows[0]) / len(rows[0])
            last_centre = sum(x for x, _ in rows[-1]) / len(rows[-1])
            self.assertLessEqual(abs(first_centre - last_centre), 2, count)   # every row centred on one axis

    def test_quick_actions_follow_compact_performance(self):
        # v1.42.0: Recent Performance is a compact card (no stretching chart); Quick Actions sit right below it
        page = self._page(1600, 1000)
        details, scroll = page.details, page.details_scroll
        self.assertEqual(scroll.verticalScrollBar().maximum(), 0)
        card = details.performance
        card_bottom = card.mapTo(details, card.rect().bottomLeft()).y()
        actions_top = details.open_button.mapTo(details, details.open_button.rect().topLeft()).y()
        self.assertLess(actions_top - card_bottom, 60)
        self.assertLess(card.height(), 120)                                   # nothing synced: one-line empty state

    def test_small_height_scrolls_inside(self):
        page = self._page(1300, 560)
        scroll = page.details_scroll
        bar = scroll.verticalScrollBar()
        self.assertGreater(bar.maximum(), 0)
        bar.setValue(bar.maximum())
        self._pump()
        delete = page.details.delete_button
        bottom = delete.mapTo(scroll.viewport(), delete.rect().bottomLeft()).y()
        self.assertLessEqual(bottom, scroll.viewport().height())               # reachable by scrolling
        self.assertGreaterEqual(bottom, 0)


if __name__ == "__main__":
    unittest.main()
