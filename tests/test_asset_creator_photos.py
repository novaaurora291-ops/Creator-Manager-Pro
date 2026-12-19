"""Linked-creator photos on My Assets (v1.15.0): handle -> saved creator photo on card + details, initials when missing,
link / unlink updates both at once, survives restart (new page on same db), generic photo refreshed once via the
injected refresher (no network)."""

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
    os.environ["CMP_DATA_DIR"] = tempfile.mkdtemp(prefix="cmp_tests_cphoto_")

try:
    from PySide6.QtGui import QColor, QImage, QPainter
    from PySide6.QtWidgets import QApplication

    QT_ERROR = ""
except ImportError as error:  # pragma: no cover
    QT_ERROR = str(error)

requires_qt = unittest.skipIf(bool(QT_ERROR), f"Qt not available: {QT_ERROR}")


def _app():
    return QApplication.instance() or QApplication(sys.argv[:1])


def _photo(path: Path, flat: bool = False, size: int = 320) -> str:
    image = QImage(size, size, QImage.Format.Format_RGB32)
    image.fill(QColor("#9A9A9A"))
    if not flat:
        p = QPainter(image)
        for i in range(0, size, 8):
            p.fillRect(i, 0, 8, size, QColor.fromHsv((i * 7) % 360, 180, 200))
        p.end()
    image.save(str(path))
    return str(path)


@requires_qt
class CreatorPhotoTests(unittest.TestCase):
    def setUp(self):
        from app.data.sample_data import Creator
        from app.storage.creator_store import CreatorStore
        from app.storage.library_store import AssetRecord, LibraryStore

        self.app = _app()
        self.tmp = Path(tempfile.mkdtemp(prefix="cmp_cphoto_"))
        self.db = self.tmp / "creators.db"
        self.store = LibraryStore(self.db)
        self.cstore = CreatorStore(self.db)
        photo = _photo(self.tmp / "queen.png")
        for username, name, path in (("itscrownofaqueen", "Crown of a Queen", photo), ("no.photo", "No Photo", ""),
                                     ("flat.pic", "Flat Pic", _photo(self.tmp / "flat.png", flat=True))):
            self.cstore.add(Creator(username="@" + username, niche="Styling & Care", followers="10K", views="0",
                                    videos=0, pending=0, avatar=2, platform="Instagram", display_name=name,
                                    source="manual", photo_path=path))
        self.record = self.store.add_asset(AssetRecord(name="gemmologodutturc", platform="Facebook",
                                                       handle="@gemmologodutturc",
                                                       linked_creators="@itscrownofaqueen"))
        self.pages = []

    def tearDown(self):
        from app.widgets.assets import set_creator_photo_index

        for page in self.pages:
            page.close()
            page.deleteLater()
        set_creator_photo_index(None)
        self.app.processEvents()

    def _page(self, refresher=None):
        from app.pages.assets import AssetsPage
        from app.storage.library_store import LibraryStore

        page = AssetsPage.__new__(AssetsPage)
        with mock.patch.object(AssetsPage, "update_creator_photos", lambda self: None):
            AssetsPage.__init__(page, store=LibraryStore(self.db))
        page.creators_override = None
        page.saved_creators = lambda: self.cstore.list_creators()
        page.photo_refresher = refresher or (lambda creator: "")
        page.resize(1440, 900)
        self.pages.append(page)
        page.refresh_all()
        return page

    def _ident(self):
        from app.services.asset_import import STORE_ID_OFFSET

        return STORE_ID_OFFSET + self.record.id

    @staticmethod
    def _avatars(widget):
        from app.widgets.assets import LinkedCreatorAvatar

        return {a.username: a for a in widget.findChildren(LinkedCreatorAvatar)}

    def _card(self, page):
        return next(c for c in page.cards if c.asset.identifier == self._ident())

    def test_photo_on_card_and_details(self):
        page = self._page()
        page.select_asset(self._ident())
        card = self._avatars(self._card(page))["@itscrownofaqueen"]
        detail = self._avatars(page.details)["@itscrownofaqueen"]
        self.assertTrue(card.is_photo)
        self.assertTrue(detail.is_photo)
        self.assertLess(card.width(), detail.width())
        from app.widgets.assets import linked_creator_pixmap

        pixmap, is_photo = linked_creator_pixmap("@ItsCrownOfAQueen", 24)
        self.assertTrue(is_photo)
        self.assertEqual(pixmap.width(), 72)  # rendered at 3x from the full-size file

    def test_link_unlink_updates_both_and_restart(self):
        page = self._page()
        page.select_asset(self._ident())
        page.link_creators(self._ident(), ["@no.photo", "@flat.pic"])
        card = self._avatars(self._card(page))
        details = self._avatars(page.details)
        self.assertEqual(set(details), {"@itscrownofaqueen", "@no.photo", "@flat.pic"})
        self.assertFalse(details["@no.photo"].is_photo)  # initials
        self.assertTrue(details["@itscrownofaqueen"].is_photo)
        self.assertEqual(len(card), 3)
        restarted = self._page()
        restarted.select_asset(self._ident())
        self.assertTrue(self._avatars(restarted.details)["@itscrownofaqueen"].is_photo)
        self.assertEqual(len(self._avatars(restarted.details)), 3)
        self.store.update_asset(self.record.id, linked_creators="@no.photo")
        restarted.reload_saved()
        restarted.select_asset(self._ident())
        self.assertEqual(set(self._avatars(restarted.details)), {"@no.photo"})

    def test_generic_detection(self):
        from app.services.creator_photos import is_generic_photo

        self.assertTrue(is_generic_photo(""))
        self.assertTrue(is_generic_photo(str(self.tmp / "missing.jpg")))
        self.assertTrue(is_generic_photo(str(self.tmp / "flat.png")))
        self.assertTrue(is_generic_photo(_photo(self.tmp / "tiny.png", size=40)))
        self.assertFalse(is_generic_photo(str(self.tmp / "queen.png")))

    def test_generic_photo_refreshed_once(self):
        self.store.update_asset(self.record.id, linked_creators="@itscrownofaqueen, @no.photo, @flat.pic")
        calls = []
        fresh = _photo(self.tmp / "fresh.png")

        def refresher(creator):
            calls.append(creator.username)
            if creator.username.endswith("flat.pic"):
                from dataclasses import replace

                self.cstore.update(replace(creator, photo_path=fresh))
                return fresh
            raise RuntimeError("private")

        page = self._page(refresher)
        for thread in page.photo_threads:
            thread.join(5)
        for _ in range(20):
            self.app.processEvents()
        self.assertEqual(sorted(c.lstrip("@") for c in calls), ["flat.pic", "no.photo"])
        page.select_asset(self._ident())
        details = self._avatars(page.details)
        self.assertTrue(details["@flat.pic"].is_photo)
        self.assertFalse(details["@no.photo"].is_photo)
        page.refresh_all()  # no second attempt this session
        self.assertEqual(len(calls), 2)

    def test_refresh_creator_photo_saves(self):
        from app.services.creator_photos import refresh_creator_photo
        from app.services.platform_profiles import CreatorProfile

        creator = next(c for c in self.cstore.list_creators() if c.username.endswith("flat.pic"))
        data = (self.tmp / "queen.png").read_bytes()
        with mock.patch("app.storage.creator_store.photos_dir", return_value=self.tmp):
            path = refresh_creator_photo(creator, fetch=lambda link: CreatorProfile("instagram", "flat.pic",
                                                                                    picture_bytes=data),
                                         store=self.cstore)
        self.assertTrue(Path(path).is_file())
        self.assertEqual(self.cstore.get(creator.id).photo_path, path)


if __name__ == "__main__":
    unittest.main()
