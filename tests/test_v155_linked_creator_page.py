"""Tests for v1.46.1: My Assets > Linked Creators click opens the creator's Creator Page directly.

One click on a linked creator (avatar / @handle) switches to Creators, selects the creator (its grid page, card in
view, Creator Details open) AND opens its Creator Page in the centre area, like Creator Details > Open Creator Page.
Back to Creators returns to the gallery with the creator still selected.

No MainWindow here (test_v131_linked_creators builds the full window and is known to hang offscreen): the Creators
page is real, the native WebView2 is the fake view from test_v138, and MainWindow.open_creator_profile is called on a
small stand-in. Temp CMP_DATA_DIR / temp stores only.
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
for path in (ROOT, ROOT / "tests"):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
if not os.environ.get("CMP_DATA_DIR"):
    os.environ["CMP_DATA_DIR"] = tempfile.mkdtemp(prefix="cmp_tests_v155_")
if sys.platform == "win32":
    os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(os.environ.get("WINDIR", r"C:\\Windows"), "Fonts"))

import test_v138_profile_browser as v138  # noqa: E402  (fake WebView2 + helpers)

requires_qt = unittest.skipIf(bool(v138.QT_ERROR), f"Qt not available on this machine: {v138.QT_ERROR}")


def setUpModule():
    v138.setUpModule()


def tearDownModule():
    v138.tearDownModule()


@requires_qt
class LinkedCreatorPageTests(unittest.TestCase):
    def setUp(self):
        from app.data.sample_data import Creator
        from app.storage.creator_store import CreatorStore
        from app.storage.library_store import LibraryStore

        self.app = v138._app()
        self.tmp = Path(tempfile.mkdtemp(prefix="cmp_v155_page_"))
        self.store = CreatorStore(self.tmp / "creators.db")
        self.library = LibraryStore(self.tmp / "library.db")
        for index in range(30):
            self.store.add(Creator(username=f"@zqcut{index:02d}", niche="Barber & Modern Cuts", followers="1K",
                                   views="0", videos=0, pending=0, avatar=index % 6, platform="Instagram",
                                   source="manual", profile_url=f"https://www.instagram.com/zqcut{index:02d}/"))
        self.store.add(Creator(username="@mrbeast", niche="Comedy", followers="300M", views="0", videos=0, pending=0,
                               avatar=1, platform="YouTube", source="manual"))
        self.views = []
        self.page = None

    def tearDown(self):
        if self.page is not None:
            self.page.close()
            self.page.deleteLater()
        v138._pump()

    def _page(self):
        from app.pages import creators as module

        with mock.patch.object(module, "creator_store", lambda: self.store):
            page = module.CreatorsPage()
        page.library = self.library
        page.profile_browser.view_factory = v138._factory(self.views)
        page.profile_browser.open_external_url = lambda url: None
        page.resize(1700, 1000)
        page.show()
        v138._pump(6)
        self.page = page
        return page

    def test_one_call_selects_and_opens_the_creator_page(self):
        page = self._page()
        page.set_page_size(10)
        v138._pump()
        self.assertTrue(page.show_creator_page("ZQCUT25"))          # case / @ insensitive, on grid page 3
        v138._pump(8)
        self.assertEqual(page.selected_username, "@zqcut25")
        self.assertEqual(page.current_page, 3)
        self.assertFalse(page.details_scroll.isHidden())           # Creator Details open too
        self.assertEqual(page.details.creator.username, "@zqcut25")
        self.assertTrue(page.profile_browser_open)
        self.assertEqual(page.profile_browser.username, "@zqcut25")
        self.assertEqual(v138._loads(self.views[-1])[0], ("setUrl", "https://www.instagram.com/zqcut25/"))

    def test_back_returns_to_the_gallery_with_the_creator_selected(self):
        page = self._page()
        page.show_creator_page("@mrbeast")
        v138._pump(8)
        self.assertTrue(page.profile_browser_open)
        self.views[-1].finish()
        page.profile_browser.back_button.click()
        v138._pump(6)
        self.assertFalse(page.profile_browser_open)
        self.assertEqual(page.selected_username, "@mrbeast")
        self.assertTrue(any(card.creator.username == "@mrbeast" for card in page.cards))

    def test_second_click_switches_to_the_other_creator(self):
        page = self._page()
        page.show_creator_page("@zqcut01")
        v138._pump(8)
        page.show_creator_page("@mrbeast")
        v138._pump(8)
        self.assertTrue(page.profile_browser_open)
        self.assertEqual(page.selected_username, "@mrbeast")
        self.assertEqual(page.profile_browser.username, "@mrbeast")
        self.assertEqual(v138._loads(self.views[-1])[-1], ("setUrl", "https://www.youtube.com/@mrbeast"))
        page.profile_browser.back_button.click()                    # Back -> the gallery, not the first page
        v138._pump(6)
        self.assertFalse(page.profile_browser_open)
        self.assertEqual(page.selected_username, "@mrbeast")

    def test_unknown_handle_opens_nothing(self):
        page = self._page()
        self.assertFalse(page.show_creator_page("@nobody.here"))
        v138._pump(4)
        self.assertFalse(page.profile_browser_open)
        self.assertEqual(self.views, [])

    def test_main_window_click_handler_uses_the_creator_page(self):
        from app.main_window import MainWindow

        page = self._page()
        navigated = []
        stand_in = type("W", (), {})()
        stand_in.creators_page = page
        stand_in.navigate = navigated.append
        self.assertTrue(MainWindow.open_creator_profile(stand_in, "@zqcut04"))
        v138._pump(8)
        self.assertEqual(navigated, ["creators"])
        self.assertTrue(page.profile_browser_open)
        self.assertEqual(page.selected_username, "@zqcut04")
        with mock.patch("app.main_window.QMessageBox") as box:
            self.assertFalse(MainWindow.open_creator_profile(stand_in, "@nobody.here"))
        box.information.assert_called_once()
        self.assertEqual(navigated, ["creators"])                   # unknown -> stays on My Assets


if __name__ == "__main__":
    unittest.main()
