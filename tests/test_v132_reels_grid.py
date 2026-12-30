"""Tests for v1.32.0: Video Manager Reels Grid view (default) + Grid | List toggle.

- Default view = Grid, Video Details closed; segmented toggle (lime active / white inactive); the choice is saved.
- Grid and List share data, search, filters, status counts, page and selection; switching keeps them.
- Cards: 4 columns at desktop width, fewer when narrow or with Details open, thumbnails always 9:16.
- Platform tab geometry / radii / colour; overlay rows order + contents from records; creator photo 20 px, 1.5 px
  white border, 6 px gap, initials fallback (missing / broken), elided long handle with tooltip, unlinked handle.
- Footer: status pills, action order Play / Download / Favorite / 3-dots through the table's own signals + handlers.
- v1.33.0: thumbnail click plays inside the card; Grid View never opens Video Details (List View only).
- Lazy thumbnails (portrait cache), card reuse across pages, Favorite saved for library videos.

Temp CMP_DATA_DIR only; no network.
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
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
if not os.environ.get("CMP_DATA_DIR"):
    os.environ["CMP_DATA_DIR"] = tempfile.mkdtemp(prefix="cmp_tests_v132_")
if sys.platform == "win32":
    os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(os.environ.get("WINDIR", r"C:\\Windows"), "Fonts"))

try:
    from PySide6.QtCore import QPoint, QPointF, QRectF, Qt
    from PySide6.QtGui import QColor, QImage, QPainter, QRegion
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication, QWidget

    QT_ERROR = ""
except ImportError as error:  # pragma: no cover
    QT_ERROR = str(error)

requires_qt = unittest.skipIf(bool(QT_ERROR), f"Qt not available on this machine: {QT_ERROR}")

TAG = "zqv132"   # unique search token for this module's saved videos


def _app():
    app = QApplication.instance() or QApplication(sys.argv[:1])
    if not app.styleSheet():
        app.setStyleSheet((ROOT / "app" / "styles" / "theme.qss").read_text(encoding="utf-8"))
    return app


def _wait(condition, timeout: float = 8.0) -> bool:
    app = _app()
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        app.processEvents()
        if condition():
            return True
        time.sleep(0.01)
    app.processEvents()
    return condition()


def _photo(path: Path, color: str, size=(256, 256)) -> str:
    image = QImage(size[0], size[1], QImage.Format.Format_RGB32)
    image.fill(QColor(color))
    image.save(str(path))
    return str(path)


def _frame(path: Path, color: str) -> str:
    image = QImage(720, 1280, QImage.Format.Format_RGB32)
    image.fill(QColor(color))
    image.save(str(path), "JPG")
    return str(path)


_SEEDED = {}


def _seed():
    """Saved creators + videos for this module (once): photo, missing photo, broken photo, long handle."""
    if _SEEDED:
        return _SEEDED
    from app.data.sample_data import Creator
    from app.storage.creator_store import creator_store
    from app.storage.library_store import VideoRecord, library_store

    folder = Path(os.environ["CMP_DATA_DIR"]) / "v132_media"
    folder.mkdir(parents=True, exist_ok=True)
    broken = folder / "broken.png"
    broken.write_bytes(b"not an image at all")
    long_handle = "@" + "averyveryverylongcreatorhandle" * 3
    store = creator_store()
    creators = [
        ("@ZqPhoto", "Zq Photo", _photo(folder / "photo.png", "#E23B2E"), "Comedy & Skits", ("Voice-over",)),
        ("@zqnophoto", "Zq Nophoto", "", "Barber & Modern Cuts", ()),
        ("@zqbroken", "Zq Broken", str(broken), "", ("Voice-over",)),
        (long_handle, "Long Handle", _photo(folder / "long.png", "#2E7BE2"), "Comedy & Skits", ("Voice-over",)),
    ]
    for handle, name, photo, niche, audio in creators:
        store.add(Creator(username=handle, niche=niche, followers="1K", views="0", videos=0, pending=0, avatar=1,
                          platform="Instagram", display_name=name, source="manual", photo_path=photo,
                          audio_types=audio))
    lib = library_store()
    rows = [
        ("zqphoto", "https://www.tiktok.com/@zqphoto/video/7300000000000000001", "TikTok", 3_000_000, 11_700,
         "Downloaded", "Pending", "Comedy & Skits", _frame(folder / "f1.jpg", "#33AA55")),
        ("ZQNOPHOTO", "https://www.youtube.com/shorts/zqv132abcde", "YouTube", 136_000, 1_600, "Pending", "Pending",
         "Barber & Modern Cuts", ""),
        ("@zqbroken", "https://www.facebook.com/reel/7300000000000001", "Facebook", 299_000, 7_800, "Failed",
         "Uploaded", "", ""),
        (long_handle, "https://example.com/zqv132/clip.mp4", "", 172_000, 1_700, "Downloaded", "Scheduled",
         "Comedy & Skits", ""),
        ("@zqstranger", "https://www.instagram.com/reel/ZQV132stranger/", "Instagram", 1_000, 10, "Pending",
         "Pending", "Lifestyle & Food", ""),
        ("@zqnoplatform", "https://example.com/zqv132/other.mp4", "", 5, 1, "Pending", "Pending", "", ""),
    ]
    saved = []
    for handle, url, platform, views, likes, dl, ul, niche, thumb in rows:
        saved.append(lib.add_video(VideoRecord(creator_username=handle, platform=platform, title=f"{TAG} {handle}",
                                               url=url, views=views, likes=likes, download_status=dl,
                                               upload_status=ul, niche=niche, thumbnail_path=thumb)))
    _SEEDED.update(long_handle=long_handle, saved=saved, folder=folder)
    return _SEEDED


def _reset_view_setting():
    from app.pages.videos import VIEW_SETTING, _view_settings

    settings = _view_settings()
    settings.remove(VIEW_SETTING)
    settings.sync()


@requires_qt
class ReelsGridTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        _app()
        _seed()

    def setUp(self):
        _reset_view_setting()
        self.pages = []

    def tearDown(self):
        for page in self.pages:
            page.close()
            page.deleteLater()
        _app().processEvents()
        _reset_view_setting()

    def page(self, width=1700, height=1000):
        from app.pages.videos import VideosPage

        page = VideosPage()
        page.resize(width, height)
        page.show()
        _app().processEvents()
        self.pages.append(page)
        return page

    def tag_page(self, width=1700, height=1000):
        page = self.page(width, height)
        page.search.setText(TAG)
        _app().processEvents()
        return page

    def card(self, page, handle_part: str):
        return next(c for c in page.grid.visible_cards() if handle_part.lower() in c.video.username.lower())

    # ------------------------------------------------------------------ default + toggle
    def test_default_view_is_grid_with_details_closed(self):
        page = self.page()
        self.assertEqual(page.view_mode, "grid")
        self.assertIs(page.view_stack.currentWidget(), page.grid)
        self.assertTrue(page.view_switch.grid_button.isChecked())
        self.assertFalse(page.view_switch.list_button.isChecked())
        self.assertTrue(page.details_scroll.isHidden())
        self.assertIsNone(page.selected_video_id)
        self.assertEqual(len(page.grid.visible_cards()), len(page.page_records))
        # the toggle sits right next to the search box
        layout = page.controls.layout()
        self.assertEqual(layout.indexOf(page.view_switch) + 1, layout.indexOf(page.search))

    def test_toggle_colours_and_saved_choice(self):
        page = self.page()
        switch = page.view_switch

        def colour(button):
            image = button.grab().toImage()
            return image.pixelColor(image.width() // 2, 3)

        lime, white = QColor("#D7FF59"), QColor("#FFFFFF")
        self.assertEqual(colour(switch.grid_button).name(), lime.name())
        self.assertEqual(colour(switch.list_button).name(), white.name())
        switch.list_button.click()
        _app().processEvents()
        self.assertEqual(page.view_mode, "list")
        self.assertIs(page.view_stack.currentWidget(), page.table)
        self.assertEqual(colour(switch.list_button).name(), lime.name())
        self.assertEqual(colour(switch.grid_button).name(), white.name())
        from app.pages.videos import load_view_mode

        self.assertEqual(load_view_mode(), "list")
        self.assertEqual(self.page().view_mode, "list")       # last choice comes back
        switch.grid_button.click()
        self.assertEqual(load_view_mode(), "grid")

    def test_switching_views_keeps_search_filters_page_and_selection(self):
        page = self.page()
        page.filter_combos["download"].setCurrentText("Downloaded")
        page.search.setText("e")
        page.set_rows_per_page(10)          # v1.48.1: the default is 100 / page - keep two pages for this test
        page.go_to_page(2)
        _app().processEvents()
        self.assertEqual(page.current_page, 2)
        grid_ids = [c.video.identifier for c in page.grid.visible_cards()]
        self.assertTrue(grid_ids)
        counts = {k: b.text() for k, b in page.status_buttons.items()}
        page.select_video(grid_ids[0])
        page.view_switch.list_button.click()
        _app().processEvents()
        self.assertEqual(page.current_page, 2)
        self.assertEqual(page.search.text(), "e")
        self.assertEqual(page.filters["download"], "Downloaded")
        self.assertEqual([v.identifier for v in page.table.videos], grid_ids)
        self.assertEqual(page.table.rowCount(), len(grid_ids))
        self.assertEqual({k: b.text() for k, b in page.status_buttons.items()}, counts)
        self.assertEqual(page.selected_video_id, grid_ids[0])
        self.assertEqual(page.table.currentRow(), 0)
        page.view_switch.grid_button.click()
        _app().processEvents()
        self.assertEqual(page.current_page, 2)
        self.assertEqual([c.video.identifier for c in page.grid.visible_cards()], grid_ids)
        self.assertEqual(page.selected_video_id, grid_ids[0])

    # ------------------------------------------------------------------ layout
    def test_four_columns_on_desktop_fewer_when_narrow_or_details_open_always_9_16(self):
        page = self.page(1700, 1000)

        def check_ratio():
            for card in page.grid.visible_cards():
                self.assertLessEqual(abs(card.thumb.height() - card.thumb.width() * 16 / 9), 1.0)

        self.assertEqual(page.grid.columns, 4)
        widths = {c.width() for c in page.grid.visible_cards()}
        self.assertEqual(len(widths), 1)                      # equal columns
        xs = sorted({c.x() for c in page.grid.visible_cards()})
        self.assertEqual(len(xs), 4)
        check_ratio()
        page.select_video(page.page_records[0].identifier)
        _app().processEvents()
        self.assertLess(page.grid.columns, 4)
        check_ratio()
        page.clear_selection()
        _app().processEvents()
        self.assertEqual(page.grid.columns, 4)
        page.resize(900, 900)
        _app().processEvents()
        self.assertLess(page.grid.columns, 4)
        check_ratio()

    def test_narrow_window_never_squeezes_cards_below_minimum_width(self):
        from app import ui_scale
        from app.widgets import reels_grid as rg
        page = self.page(1120, 900)
        _app().processEvents()
        self.assertLess(page.grid.columns, 4)
        self.assertGreaterEqual(page.grid.card_width, ui_scale.px(rg.MIN_CARD_WIDTH))
        for width in (1300, 1120, 1000, 900, 760):
            self.assertLessEqual(page.grid.column_count(width), max(1, (width - 2 * rg.GRID_MARGIN + rg.GRID_GAP) // (ui_scale.px(rg.MIN_CARD_WIDTH) + rg.GRID_GAP)))

    # ------------------------------------------------------------------ platform tab
    def test_platform_tab_geometry_radii_colour_and_logo(self):
        from app.widgets.reels_grid import PlatformTab

        page = self.tag_page()
        expected = {"zqphoto": "tiktok", "zqnophoto": "youtube", "zqbroken": "facebook",
                    "averyvery": "instagram",          # unknown host -> the linked creator's platform
                    "zqstranger": "instagram", "zqnoplatform": ""}   # nothing known -> neutral logo
        for part, platform in expected.items():
            self.assertEqual(self.card(page, part).thumb.platform_tab.platform, platform, part)
        tab = self.card(page, "zqphoto").thumb.platform_tab
        self.assertEqual(tab.geometry().topLeft(), QPoint(0, 0))
        self.assertEqual((tab.width(), tab.height()), (28, 28))
        self.assertEqual(PlatformTab.RADII, (12, 0, 10, 0))
        self.assertEqual(PlatformTab.BACKGROUND.alpha(), 140)   # rgba(0,0,0,0.55)
        self.assertEqual(PlatformTab.BACKGROUND.rgb() & 0xFFFFFF, 0)
        shape = tab.shape()
        self.assertFalse(shape.contains(QPointF(1, 1)))         # 12 px top-left radius
        self.assertTrue(shape.contains(QPointF(27.6, 0.4)))      # square top-right
        self.assertFalse(shape.contains(QPointF(27.2, 27.2)))    # 10 px bottom-right radius
        self.assertTrue(shape.contains(QPointF(0.4, 27.6)))      # square bottom-left
        self.assertEqual(tab.logo_rect(), QRectF(7, 7, 14, 14))
        image = QImage(28, 28, QImage.Format.Format_ARGB32_Premultiplied)
        image.fill(Qt.GlobalColor.transparent)
        tab.render(image, QPoint(), QRegion(), QWidget.RenderFlag(0))
        pixel = image.pixelColor(3, 14)
        self.assertTrue(130 <= pixel.alpha() <= 160, pixel.alpha())
        self.assertLess(max(pixel.red(), pixel.green(), pixel.blue()), 40)
        logo = image.pixelColor(14, 14)
        self.assertGreater(logo.alpha(), 200)
        neutral = self.card(page, "zqnoplatform").thumb.platform_tab
        self.assertFalse(neutral.logo().isNull())

    # ------------------------------------------------------------------ overlay
    def test_overlay_rows_order_and_contents_from_records(self):
        page = self.tag_page()
        card = self.card(page, "zqphoto")
        overlay = card.thumb.overlay
        rows = overlay.rows()
        self.assertEqual([w.text() for w in rows[:1]], ["3M"])
        self.assertEqual(overlay.likes_label.text(), "11.7K")
        self.assertIs(rows[1], overlay.handle)
        self.assertEqual(overlay.handle.full_text, "@ZqPhoto")           # handle from the creator record
        self.assertEqual(overlay.meta_text, "Comedy & Skits · Voice-over")
        self.assertLess(rows[0].y(), rows[1].y())
        self.assertLess(rows[1].y(), rows[2].y())
        # missing niche -> only the reel type; nothing at all -> no third row
        self.assertEqual(self.card(page, "zqbroken").thumb.overlay.meta_text, "Voice-over")
        self.assertEqual(self.card(page, "zqnophoto").thumb.overlay.meta_text, "Barber & Modern Cuts")
        stranger = self.card(page, "zqstranger").thumb.overlay
        self.assertEqual(stranger.meta_text, "Lifestyle & Food")
        nothing = self.card(page, "zqnoplatform").thumb.overlay
        self.assertFalse(nothing.meta_visible)
        self.assertEqual(len(nothing.rows()), 2)
        # overlay sits on the bottom part of the thumbnail
        self.assertGreater(overlay.y(), card.thumb.height() * 0.6)

    def test_creator_photo_border_gap_fallbacks_elision_and_unlinked_handle(self):
        from app.widgets.reels_grid import CreatorDot

        page = self.tag_page()
        overlay = self.card(page, "zqphoto").thumb.overlay
        dot = overlay.dot
        self.assertFalse(dot.isHidden())
        self.assertEqual((dot.width(), dot.height()), (20, 20))
        self.assertEqual(CreatorDot.BORDER, 1.5)
        self.assertFalse(dot.shows_initials)
        self.assertEqual(overlay.handle.x() - (dot.x() + dot.width()), 6)
        self.assertLessEqual(abs(dot.geometry().center().y() - overlay.handle.geometry().center().y()), 1)
        image = QImage(20, 20, QImage.Format.Format_ARGB32_Premultiplied)
        image.fill(Qt.GlobalColor.transparent)
        dot.render(image, QPoint(), QRegion(), QWidget.RenderFlag(0))
        centre = image.pixelColor(10, 10)
        self.assertGreater(centre.red(), 180)                 # the creator's real (red) photo
        self.assertLess(centre.green(), 90)
        edge = image.pixelColor(10, 0)
        self.assertGreater(min(edge.red(), edge.green(), edge.blue()), 200)   # white border
        self.assertEqual(image.pixelColor(0, 0).alpha(), 0)                  # circular
        # missing and broken photo -> initials circle, same size; handle still shown
        for part in ("zqnophoto", "zqbroken"):
            other = self.card(page, part).thumb.overlay
            self.assertFalse(other.dot.isHidden())
            self.assertTrue(other.dot.shows_initials, part)
            self.assertEqual(other.dot.size(), dot.size())
            self.assertTrue(other.handle.text())
        # case-insensitive link, "@" optional: "ZQNOPHOTO" -> creator "@zqnophoto"
        self.assertEqual(self.card(page, "zqnophoto").thumb.overlay.handle.full_text, "@zqnophoto")
        # long handle elides with "…" and keeps the full handle as tooltip
        long_overlay = self.card(page, "averyvery").thumb.overlay
        self.assertTrue(long_overlay.handle.is_elided())
        self.assertTrue(long_overlay.handle.text().endswith("…"))
        self.assertEqual(long_overlay.handle.toolTip(), _seed()["long_handle"])
        self.assertLessEqual(long_overlay.handle.geometry().right(), long_overlay.width())
        # no linked creator -> stored handle text, no photo
        stranger = self.card(page, "zqstranger").thumb.overlay
        self.assertTrue(stranger.dot.isHidden())
        self.assertEqual(stranger.handle.full_text, "@zqstranger")
        self.assertEqual(stranger.handle.x(), 0)

    def test_no_handle_hides_creator_row(self):
        from dataclasses import replace

        from app.widgets.reels_grid import CreatorInfo, ReelCard

        page = self.tag_page()
        video = replace(self.card(page, "zqstranger").video, username="")
        card = ReelCard()
        card.set_card_width(340)
        card.set_video(video, CreatorInfo(video))
        self.assertFalse(card.thumb.overlay.creator_visible)
        self.assertEqual(len(card.thumb.overlay.rows()), 2)
        card.deleteLater()

    # ------------------------------------------------------------------ footer
    def test_footer_pills_and_action_order_use_existing_handlers(self):
        from app.services.video_media import StreamInfo
        from app.widgets.video_table import STATUS_COLORS

        page = self.tag_page()
        card = self.card(page, "zqphoto")
        identifier = card.video.identifier
        self.assertEqual(card.download_pill.text(), "Downloaded")
        self.assertEqual(card.upload_pill.text(), "Upload pending")
        self.assertIn(STATUS_COLORS["Downloaded"][0], card.download_pill.styleSheet())
        self.assertIn(STATUS_COLORS["Pending"][1], card.upload_pill.styleSheet())
        layout = card.footer.layout()
        order = [layout.itemAt(i).widget() for i in range(layout.count()) if layout.itemAt(i).widget()]
        self.assertEqual(order, [card.download_pill, card.upload_pill, card.buttons["music"],      # v1.65.6 music
                                 card.buttons["download"],   # v1.53.0: no Play
                                 card.buttons["favorite"], card.buttons["more"]])
        played, downloaded, favorited = [], [], []
        page.table.playRequested.connect(played.append)
        page.table.downloadRequested.connect(downloaded.append)
        page.table.favoriteRequested.connect(favorited.append)
        resolver = mock.Mock(return_value=StreamInfo(False, error="test: no stream"))
        with mock.patch("app.widgets.reels_grid.ReelInlinePlayer.resolver", resolver):
            card.thumb.playClicked.emit()      # v1.33.0: plays inside the card, Details stays closed (v1.53.0: the
            #                                  footer Play is gone - the big Play circle is the one play control)
            _app().processEvents()
        self.assertEqual(played, [])
        self.assertTrue(card.thumb.inline)
        self.assertTrue(page.details_scroll.isHidden())
        page.grid.inline_player.stop()
        # Download -> same handler as the table (download_video)
        nophoto = self.card(page, "zqnophoto")
        nophoto_id = nophoto.video.identifier
        # v1.44.0: Download is real (background queue) - a fake downloader writes a small file, no network
        from app.services import download_settings
        from app.services.downloader import DownloadResult

        download_settings.set_master_folder(str(Path(os.environ["CMP_DATA_DIR"]) / "v132_master"))

        def fake_download(url, out_dir, progress=None, cancel=None):
            Path(out_dir).mkdir(parents=True, exist_ok=True)
            target = Path(out_dir) / "yt_fake.mp4"
            target.write_bytes(b"x" * 64)
            return DownloadResult(True, str(target), "fake", "Fake", "Fake caption #test")

        page.download_queue.download_fn = fake_download
        nophoto.buttons["download"].click()
        page.flush_downloads()
        _app().processEvents()
        self.assertEqual(downloaded, [nophoto_id])
        self.assertEqual(page._video(nophoto_id).download_status, "Downloaded")
        self.assertEqual(self.card(page, "zqnophoto").download_pill.text(), "Downloaded")
        # Favorite -> star fills, Favorites count follows
        before = page.status_buttons["Favorites"].text()
        self.card(page, "zqphoto").buttons["favorite"].click()
        _app().processEvents()
        self.assertEqual(favorited, [identifier])
        self.assertTrue(page._video(identifier).favorite)
        self.assertTrue(self.card(page, "zqphoto").buttons["favorite"].property("favorite"))
        self.assertNotEqual(page.status_buttons["Favorites"].text(), before)
        # 3-dots -> the table's own row menu
        card = self.card(page, "zqphoto")
        card.buttons["more"].click()
        _app().processEvents()
        menu = page.last_row_menu
        texts = [a.text() for a in menu.actions()]
        table_menu = page.table.row_menu(identifier, None, page._video(identifier))
        table_texts = [a.text() for a in table_menu.actions()]
        self.assertEqual(texts, table_texts)
        self.assertIn("Remove from Favorites", texts)
        menu.hide()
        next(a for a in menu.actions() if a.text() == "Remove from Favorites").trigger()
        _app().processEvents()
        self.assertFalse(page._video(identifier).favorite)
        # same actions from the List View (row menu) reach the same handler
        page.view_switch.list_button.click()
        _app().processEvents()
        row = [v.identifier for v in page.table.videos].index(identifier)
        more = page.table.cellWidget(row, 11).layout().itemAt(3).widget()
        next(a for a in more.menu().actions() if a.text() == "Add to Favorites").trigger()
        _app().processEvents()
        self.assertTrue(page._video(identifier).favorite)

    def test_compact_footer_on_narrow_cards(self):
        page = self.tag_page()
        card = self.card(page, "zqphoto")
        card.set_card_width(250)
        self.assertEqual(card.upload_pill.full_text, "Pending")          # may elide below the grid minimum
        self.assertEqual(card.upload_pill.toolTip(), "Upload status: Pending")
        _app().processEvents()
        for pill in (card.download_pill, card.upload_pill):                 # never clipped, only elided
            self.assertLessEqual(pill.fontMetrics().horizontalAdvance(pill.text()), pill.contentsRect().width() + 2)
        card.set_card_width(360)
        _app().processEvents()                                              # footer layout widens the pills
        self.assertEqual(card.upload_pill.text(), "Upload pending")

    def test_favorite_is_saved_for_library_videos(self):
        from app.storage.library_store import library_store

        page = self.tag_page()
        card = self.card(page, "zqbroken")
        saved_id = card.video.saved_id
        self.assertIsNotNone(saved_id)
        page.toggle_favorite(card.video.identifier)
        self.assertEqual(library_store().get_video(saved_id).favorite, 1)
        again = self.tag_page()
        self.assertTrue(self.card(again, "zqbroken").video.favorite)
        again.toggle_favorite(self.card(again, "zqbroken").video.identifier)
        self.assertEqual(library_store().get_video(saved_id).favorite, 0)

    # ------------------------------------------------------------------ details open / close
    def test_thumbnail_click_plays_in_card_and_never_opens_details(self):
        """v1.33.0: Grid View has no Video Details panel - a card click plays inside the card instead."""
        from app.services.video_media import StreamInfo

        page = self.tag_page()
        card = self.card(page, "zqnophoto")
        resolver = mock.Mock(return_value=StreamInfo(False, error="test: no stream"))
        with mock.patch("app.widgets.reels_grid.ReelInlinePlayer.resolver", resolver):
            QTest.mouseClick(card.thumb, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, QPoint(30, 120))
            _app().processEvents()
            self.assertTrue(card.thumb.inline)
            self.assertTrue(page.details_scroll.isHidden())
            self.assertTrue(page.focus_preview.isHidden())
            self.assertEqual(page.grid.columns, 4)
            other = self.card(page, "zqphoto")
            QTest.mouseClick(other.thumb, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
                             other.thumb.play_rect().center().toPoint())
            _app().processEvents()
        self.assertFalse(card.thumb.inline)
        self.assertTrue(other.thumb.inline)
        self.assertTrue(page.details_scroll.isHidden())

    def test_grid_click_keeps_columns_and_scroll(self):
        from app.services.video_media import StreamInfo

        page = self.page(1700, 900)
        page.rows_combo.setCurrentText("20 / page")
        _app().processEvents()
        self.assertTrue(_wait(lambda: page.grid.verticalScrollBar().maximum() > 800))
        page.grid.set_scroll_value(700)
        _app().processEvents()
        visible = next(c for c in page.grid.visible_cards() if c.y() + c.height() > 700 and c.y() < 700 + 600)
        resolver = mock.Mock(return_value=StreamInfo(False, error="test: no stream"))
        with mock.patch("app.widgets.reels_grid.ReelInlinePlayer.resolver", resolver):
            QTest.mouseClick(visible.thumb, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, QPoint(20, 60))
            _app().processEvents()
        self.assertTrue(page.details_scroll.isHidden())
        self.assertEqual(page.grid.columns, 4)
        self.assertEqual(page.grid.scroll_value(), 700)
        page.grid.inline_player.stop()

    # ------------------------------------------------------------------ performance
    def test_lazy_portrait_thumbnails_and_card_reuse(self):
        from app.widgets.reels_grid import PORTRAIT_SIZE, portrait_cache_path

        page = self.tag_page(1700, 700)
        card = self.card(page, "zqphoto")
        self.assertTrue(_wait(lambda: card.thumb.has_real_thumbnail, 8))
        cached = QImage(str(portrait_cache_path(card.key)))
        self.assertEqual((cached.width(), cached.height()), (PORTRAIT_SIZE.width(), PORTRAIT_SIZE.height()))
        self.assertGreater(cached.pixelColor(200, 400).green(), 120)
        page.search.setText("")
        page.rows_combo.setCurrentText("50 / page")
        _app().processEvents()
        page.grid.load_visible()
        total = len(page.grid.visible_cards())
        self.assertGreater(total, 12)
        self.assertLess(page.grid.requested_count(), total)    # only cards near the viewport asked for media
        cards_before = list(page.grid.cards)
        page.go_to_page(2)
        _app().processEvents()
        self.assertEqual(page.grid.cards[:len(cards_before)], cards_before)   # pooled, re-bound
        started = time.perf_counter()
        page.go_to_page(1)
        _app().processEvents()
        self.assertLess(time.perf_counter() - started, 2.0)


if __name__ == "__main__":
    unittest.main()
