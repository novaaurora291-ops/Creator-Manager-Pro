"""Tests for v1.37.0: creator platform badges follow the creator's REAL platform (no Instagram default).

One shared helper (app.services.platforms) decides the platform: the saved value normalized ("yt", "youtube.com",
"IG", "Insta", "fb", "tik tok"), else the saved profile URL's domain, else "" = neutral globe badge + "Unknown".
Every Creators view uses it: Grid card badge, List View badge, Creator Details header badge + Basic Information
"Platform" row (icon + label), Add / Edit dialog preview. Editing the platform updates every view at once and the
value survives a new store instance.

Temp CMP_DATA_DIR / temp stores only (the real creators.db is never touched).
"""

import os as _cmp_os  # v1.56.1: cmp_* temp folders of this module are removed when the tests end
import sys as _cmp_sys
_cmp_sys.path.insert(0, _cmp_os.path.dirname(_cmp_os.path.abspath(__file__)))
import _temp_cleanup  # noqa: E402,F401
import os

os.environ.setdefault("CMP_DEMO_DATA", "1")  # v1.46.2: these tests use the built-in sample data

import os
import sqlite3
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
    os.environ["CMP_DATA_DIR"] = tempfile.mkdtemp(prefix="cmp_tests_v137_")
if sys.platform == "win32":
    os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(os.environ.get("WINDIR", r"C:\\Windows"), "Fonts"))

try:
    from PySide6.QtWidgets import QApplication, QDialog

    QT_ERROR = ""
except ImportError as error:  # pragma: no cover
    QT_ERROR = str(error)

requires_qt = unittest.skipIf(bool(QT_ERROR), f"Qt not available on this machine: {QT_ERROR}")


def _app():
    app = QApplication.instance() or QApplication(sys.argv[:1])
    if not app.styleSheet():
        app.setStyleSheet((ROOT / "app" / "styles" / "theme.qss").read_text(encoding="utf-8"))
    return app


def _pump(times: int = 4):
    app = _app()
    for _ in range(times):
        app.processEvents()


def _same(shown, expected) -> bool:
    """``shown`` (a QLabel's pixmap) is ``expected`` as a QLabel draws it (QLabel keeps it at the screen's ratio)."""
    from PySide6.QtWidgets import QLabel

    reference = QLabel()
    reference.setPixmap(expected)
    return shown.toImage() == reference.pixmap().toImage()


# ---------------------------------------------------------------------------------------------- pure helper
class PlatformHelperTests(unittest.TestCase):
    def test_normalize_aliases(self):
        from app.services.platforms import normalize_platform

        cases = {
            "YouTube": "youtube", "youtube": "youtube", " YOUTUBE ": "youtube", "yt": "youtube", "YT": "youtube",
            "youtube.com": "youtube", "www.youtube.com": "youtube", "Instagram": "instagram", "IG": "instagram",
            "Insta": "instagram", "instagram.com": "instagram", "fb": "facebook", "FaceBook": "facebook",
            "facebook.com": "facebook", "TikTok": "tiktok", "tik tok": "tiktok", "Tik-Tok": "tiktok",
            "tiktok.com": "tiktok", "": "", None: "", "Other": "", "Snapchat": "", "example.com": "",
        }
        for text, expected in cases.items():
            self.assertEqual(normalize_platform(text), expected, text)

    def test_url_detection(self):
        from app.services.platforms import platform_from_url

        cases = {
            "https://www.youtube.com/@MrBeast": "youtube", "youtu.be/abc": "youtube", "https://m.youtube.com/c/x": "youtube",
            "https://www.instagram.com/besthaircuts/": "instagram", "instagr.am/x": "instagram",
            "https://www.tiktok.com/@khaby.lame": "tiktok", "https://vm.tiktok.com/ZM123/": "tiktok",
            "https://www.facebook.com/somepage": "facebook", "https://fb.watch/x": "facebook", "https://m.facebook.com/p": "facebook",
            "https://notyoutube.com/@x": "", "https://example.com/instagram.com": "", "": "", None: "",
        }
        for url, expected in cases.items():
            self.assertEqual(platform_from_url(url), expected, url)

    def test_saved_platform_wins_then_url_then_unknown(self):
        from app.services.platforms import canonical_platform, platform_key, platform_label

        self.assertEqual(platform_key("YouTube", "https://www.instagram.com/x/"), "youtube")
        self.assertEqual(platform_key("", "https://www.youtube.com/@x"), "youtube")
        self.assertEqual(platform_key("garbage", "https://www.tiktok.com/@x"), "tiktok")
        self.assertEqual(platform_key("", ""), "")
        self.assertEqual(platform_label(""), "Unknown")
        self.assertEqual(platform_label("yt"), "YouTube")
        self.assertEqual(canonical_platform("", ""), "")
        self.assertEqual(canonical_platform("Insta"), "Instagram")

    def test_dataclass_has_no_instagram_default(self):
        from app.data.sample_data import CREATOR_RECORDS, CREATORS, Creator

        creator = Creator(username="@x", niche="", followers="", views="0", videos=0, pending=0, avatar=0)
        self.assertEqual(creator.platform, "")
        # v1.39.0: the demo data no longer fills in Instagram either - a creator without a stated platform stays ""
        platforms = {record.platform for record in [*CREATORS, *CREATOR_RECORDS]}
        self.assertLessEqual(platforms, {"", "Instagram", "TikTok", "YouTube", "Facebook"})
        self.assertIn("", platforms)


# ---------------------------------------------------------------------------------------------- storage
class PlatformStorageTests(unittest.TestCase):
    def setUp(self):
        from app.data.sample_data import Creator
        from app.storage.creator_store import CreatorStore

        self.tmp = Path(tempfile.mkdtemp(prefix="cmp_v137_store_"))
        self.path = self.tmp / "creators.db"
        self.store = CreatorStore(self.path)
        self.Creator = Creator

    def _make(self, username, platform="", url=""):
        return self.Creator(username=username, niche="Transformations", followers="1K", views="0", videos=0, pending=0,
                            avatar=0, platform=platform, profile_url=url, source="manual")

    def _raw(self, creator_id, platform, url=None):
        with sqlite3.connect(self.path) as db:
            db.execute("UPDATE creators SET platform = ? WHERE id = ?", (platform, creator_id))
            if url is not None:
                db.execute("UPDATE creators SET profile_url = ? WHERE id = ?", (url, creator_id))

    def test_old_values_normalized_on_read_without_rewriting(self):
        from app.storage.creator_store import CreatorStore

        saved = {name: self.store.add(self._make(name, "Instagram")) for name in ("@a1", "@a2", "@a3", "@a4", "@a5", "@a6")}
        self._raw(saved["@a1"].id, "yt")
        self._raw(saved["@a2"].id, "youtube.com")
        self._raw(saved["@a3"].id, "IG")
        self._raw(saved["@a4"].id, "tik tok")
        self._raw(saved["@a5"].id, "", "https://www.facebook.com/a5page")
        self._raw(saved["@a6"].id, "", "")
        fresh = {c.username: c.platform for c in CreatorStore(self.path).list_creators()}
        self.assertEqual(fresh, {"@a1": "YouTube", "@a2": "YouTube", "@a3": "Instagram", "@a4": "TikTok",
                                 "@a5": "Facebook", "@a6": ""})
        with sqlite3.connect(self.path) as db:   # normalize on READ: stored text untouched
            self.assertEqual(db.execute("SELECT platform FROM creators WHERE id = ?", (saved["@a1"].id,)).fetchone()[0], "yt")

    def test_alias_row_still_counts_as_duplicate(self):
        saved = self.store.add(self._make("@dup", "YouTube"))
        self._raw(saved.id, "yt")
        self.assertIsNotNone(self.store.find_duplicate("YouTube", "@dup"))
        self.assertIsNone(self.store.find_duplicate("Instagram", "@dup"))

    def test_platform_persists_across_new_store_instance(self):
        from app.storage.creator_store import CreatorStore

        saved = self.store.add(self._make("@besthaircuts", "YouTube"))
        self.assertEqual(CreatorStore(self.path).get(saved.id).platform, "YouTube")
        from dataclasses import replace

        self.store.update(replace(saved, platform="TikTok"))
        self.assertEqual(CreatorStore(self.path).get(saved.id).platform, "TikTok")

    def test_quick_add_save_path_keeps_detected_platform(self):
        from app.services import import_queue
        from app.storage import creator_store as module

        with mock.patch.object(module, "creator_store", lambda: self.store):
            saved = import_queue.save_creator_values({
                "username": "@mrbeast", "niche": "", "sub_niches": (), "audio_types": (), "platform": "YouTube",
                "country": "Unknown", "followers": "1M", "status": "Active", "photo_path": "", "display_name": "",
                "bio": "", "posts": "", "language": "", "profile_url": "https://www.youtube.com/@MrBeast",
                "source": "auto_import"})
        self.assertEqual(saved.platform, "YouTube")


# ---------------------------------------------------------------------------------------------- views
@requires_qt
class PlatformBadgeViewTests(unittest.TestCase):
    def setUp(self):
        from app.storage.creator_store import CreatorStore

        self.app = _app()
        self.tmp = Path(tempfile.mkdtemp(prefix="cmp_v137_views_"))
        self.path = self.tmp / "creators.db"
        self.store = CreatorStore(self.path)
        self.Creator = __import__("app.data.sample_data", fromlist=["Creator"]).Creator
        for name, platform, url in (
            ("@besthaircuts", "YouTube", "https://www.youtube.com/@besthaircuts"),
            ("@zqinsta", "Instagram", "https://www.instagram.com/zqinsta/"),
            ("@zqtiktok", "TikTok", "https://www.tiktok.com/@zqtiktok"),
            ("@zqface", "Facebook", "https://www.facebook.com/zqface"),
            ("@zqurlonly", "", "https://youtu.be/zqurlonly"),
            ("@zqunknown", "", ""),
        ):
            self.store.add(self.Creator(username=name, niche="Transformations", followers="64.2K", views="0", videos=0,
                                        pending=0, avatar=1, platform=platform, profile_url=url, source="manual",
                                        audio_types=("Voice-over",)))
        self.widgets = []

    def tearDown(self):
        for widget in self.widgets:
            widget.close()
            widget.deleteLater()
        self.app.processEvents()

    def _page(self):
        from app.pages import creators as module

        with mock.patch.object(module, "creator_store", lambda: self.store):
            page = module.CreatorsPage()
        page.resize(1700, 1100)
        page.show()
        _pump()
        self.widgets.append(page)
        return page

    def _card(self, page, username):
        return next(card for card in page.cards if card.creator.username == username)

    @staticmethod
    def _avatar(card):
        from app.widgets.avatar import CreatorAvatar

        return card.findChildren(CreatorAvatar)[0]

    def _check_all_views(self, page, username, key, label):
        from app.resources.artwork import platform_badge
        from app.resources.icons import platform_pixmap

        expected_badge = platform_badge(key, 20)
        avatar = self._avatar(self._card(page, username))
        self.assertEqual(avatar.platform, key, username)
        self.assertTrue(_same(avatar.badge.pixmap(), expected_badge), username)
        page.select_creator(username)
        _pump(6)
        details = page.details
        self.assertEqual(details.avatar.platform, key)
        self.assertTrue(_same(details.avatar.badge.pixmap(), expected_badge))
        self.assertEqual(details.info_values["platform"].text(), label)
        # v1.39.0: the row icon is the neutral field icon; the logo sits right before the value text
        self.assertEqual(details.info_values["platform"].value_pixmap().toImage(), platform_pixmap(key, 16).toImage())

    def test_badges_differ_per_platform(self):
        from app.resources.artwork import instagram_badge, platform_badge

        images = [platform_badge(key, 20).toImage() for key in ("instagram", "youtube", "tiktok", "facebook", "")]
        self.assertEqual(len({bytes(image.constBits()) for image in images}), 5)
        self.assertIs(platform_badge("Instagram", 20), instagram_badge(20))  # Instagram badge unchanged
        self.assertIs(platform_badge("yt", 20), platform_badge("youtube", 20))
        self.assertEqual(platform_badge("youtube", 20).deviceIndependentSize().width(), 20)

    def test_grid_and_details_follow_saved_platform(self):
        page = self._page()
        for username, key, label in (("@besthaircuts", "youtube", "YouTube"), ("@zqinsta", "instagram", "Instagram"),
                                     ("@zqtiktok", "tiktok", "TikTok"), ("@zqface", "facebook", "Facebook"),
                                     ("@zqurlonly", "youtube", "YouTube"), ("@zqunknown", "", "Unknown")):
            self._check_all_views(page, username, key, label)

    def test_list_view_uses_helper(self):
        from app.resources.artwork import platform_badge

        page = self._page()
        page.set_view_mode("list")
        _pump()
        for username, key in (("@besthaircuts", "youtube"), ("@zqinsta", "instagram"), ("@zqunknown", "")):
            card = self._card(page, username)
            self.assertTrue(card.list_mode)
            self.assertTrue(_same(self._avatar(card).badge.pixmap(), platform_badge(key, 20)), username)

    def test_dialog_preview_follows_form_platform(self):
        from app.pages.creator_dialog import CreatorDialog
        from app.resources.icons import platform_pixmap

        creator = next(c for c in self.store.list_creators() if c.username == "@besthaircuts")
        dialog = CreatorDialog(creator, None, duplicate_check=None)
        self.widgets.append(dialog)
        dialog.set_mode("manual")
        self.assertEqual(dialog.platform_input.currentText(), "YouTube")
        self.assertTrue(_same(dialog.preview_badge.pixmap(), platform_pixmap("youtube", 20)))
        self.assertFalse(dialog.preview_badge.isHidden())
        dialog.platform_input.setCurrentText("TikTok")
        self.assertTrue(_same(dialog.preview_badge.pixmap(), platform_pixmap("tiktok", 20)))
        self.assertEqual(dialog.values()["platform"], "TikTok")
        unknown = next(c for c in self.store.list_creators() if c.username == "@zqunknown")
        blank = CreatorDialog(unknown, None, duplicate_check=None)
        self.widgets.append(blank)
        blank.set_mode("manual")
        self.assertEqual(blank.platform_input.currentIndex(), -1)   # no silent Instagram for an unknown platform
        self.assertEqual(blank.values()["platform"], "")
        self.assertTrue(_same(blank.preview_badge.pixmap(), platform_pixmap("", 20)))

    def test_edit_platform_updates_every_view_and_persists(self):
        from app.pages import creators as module
        from app.pages.creator_dialog import CreatorDialog
        from app.storage.creator_store import CreatorStore

        class _EditTo(CreatorDialog):
            target = "Instagram"

            def exec(self):   # the real Save Changes path: form value -> accept() validation
                self.set_mode("manual")
                self.platform_input.setCurrentText(self.target)
                self.accept()
                return self.result()

        page = self._page()
        self._check_all_views(page, "@besthaircuts", "youtube", "YouTube")
        for target, key in (("Facebook", "facebook"), ("YouTube", "youtube")):
            _EditTo.target = target
            with mock.patch.object(module, "CreatorDialog", _EditTo), \
                    mock.patch("app.pages.creator_dialog.QMessageBox.warning") as warning:
                page.open_edit_dialog("@besthaircuts")
            warning.assert_not_called()
            _pump(6)
            self._check_all_views(page, "@besthaircuts", key, target)
            fresh = next(c for c in CreatorStore(self.path).list_creators() if c.username == "@besthaircuts")
            self.assertEqual(fresh.platform, target)

    def test_dashboard_gallery_card_uses_helper(self):
        from app.resources.artwork import platform_badge
        from app.widgets.creators import CreatorGalleryCard

        creator = next(c for c in self.store.list_creators() if c.username == "@besthaircuts")
        card = CreatorGalleryCard(creator)
        self.widgets.append(card)
        self.assertTrue(_same(card.avatar.badge.pixmap(), platform_badge("youtube", 20)))


if __name__ == "__main__":
    unittest.main()
