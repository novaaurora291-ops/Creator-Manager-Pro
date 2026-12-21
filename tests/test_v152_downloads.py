"""v1.44.0 real downloads: folder layout, sanitizing, queue states (fake downloader), caption fallback, sidecar,
Mark uploaded move + Undo, drag-out. Temp CMP_DATA_DIR + temp master folder; no network."""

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

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["CMP_DATA_DIR"] = tempfile.mkdtemp(prefix="cmp_tests_v152_")
os.environ["CMP_OFFLINE_MEDIA"] = "1"
if sys.platform == "win32":
    os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(os.environ.get("WINDIR", r"C:\\Windows"), "Fonts"))

from app.services import captions, download_paths, download_settings  # noqa: E402
from app.services.downloader import DownloadResult, build_ydl_opts  # noqa: E402

MASTER = Path(os.environ["CMP_DATA_DIR"]) / "master"


def _app():
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


class PathTests(unittest.TestCase):
    def test_sanitize_name(self):
        self.assertEqual(download_paths.sanitize_name('My: "Asset" <Page>?'), "My_ _Asset_ _Page__")
        self.assertEqual(download_paths.sanitize_name("name. . "), "name")
        self.assertEqual(download_paths.sanitize_name("CON"), "_CON")
        self.assertEqual(download_paths.sanitize_name("nul.txt"), "_nul.txt")
        self.assertEqual(download_paths.sanitize_name("   "), "Unknown")
        self.assertEqual(download_paths.sanitize_name("a/b\\c|d*e"), "a_b_c_d_e")
        self.assertLessEqual(len(download_paths.sanitize_name("x" * 300)), download_paths.MAX_NAME)

    def test_creator_folder_layout(self):
        self.assertEqual(download_paths.creator_folder("D:\\CMP Videos", "Braid Queen", "@kingzay"),
                         Path("D:\\CMP Videos") / "Braid Queen" / "@kingzay")
        self.assertEqual(download_paths.creator_folder(MASTER, "", "kingzay"), MASTER / "_Unassigned" / "@kingzay")
        self.assertEqual(download_paths.creator_folder(MASTER, "A:B", "@x"), MASTER / "A_B" / "@x")
        self.assertEqual(download_paths.uploaded_folder(MASTER / "A" / "@x" / "v.mp4"), MASTER / "A" / "@x" / "Uploaded")

    def test_sidecar_and_unique_path(self):
        folder = MASTER / "sidecar"
        folder.mkdir(parents=True, exist_ok=True)
        video = folder / "fb_1.mp4"
        video.write_bytes(b"v")
        path = download_paths.write_sidecar(video, "Hello world 😀 | #a #b")
        self.assertEqual(Path(path), folder / "fb_1.txt")
        self.assertEqual(download_paths.read_sidecar(video), "Hello world 😀 | #a #b")
        self.assertEqual(download_paths.write_sidecar(video, "  "), "")
        self.assertEqual(download_paths.unique_path(video), folder / "fb_1 (2).mp4")

    def test_move_to_uploaded_and_undo(self):
        folder = MASTER / "Asset" / "@mover"
        folder.mkdir(parents=True, exist_ok=True)
        video = folder / "yt_m.mp4"
        video.write_bytes(b"data")
        download_paths.write_sidecar(video, "cap")
        moved = download_paths.move_to_uploaded(video)
        self.assertTrue(moved.ok)
        self.assertEqual(Path(moved.video_path), folder / "Uploaded" / "yt_m.mp4")
        self.assertTrue((folder / "Uploaded" / "yt_m.txt").is_file())
        self.assertFalse(video.exists())
        back = download_paths.undo_move(moved)
        self.assertTrue(back.ok)
        self.assertTrue(video.is_file())
        self.assertTrue((folder / "yt_m.txt").is_file())
        self.assertFalse((folder / "Uploaded" / "yt_m.mp4").exists())
        self.assertFalse(download_paths.move_to_uploaded(folder / "missing.mp4").ok)


class CaptionTests(unittest.TestCase):
    def test_rules_then_original_without_key(self):
        settings = download_settings.CaptionSettings(enabled=True, api_key="")
        clean = captions.make_caption("Silk press transformation on natural hair ✨ #silkpress #naturalhair #hair", settings)
        self.assertEqual(clean.source, "rules")
        self.assertIn("| #silkpress", clean.text)
        messy = captions.make_caption("omg 😂\nFollow me for more!! link in bio https://x.co/abc", settings)
        self.assertEqual(messy.source, "original")
        self.assertNotIn("https://", messy.text)
        self.assertIn("no API key", messy.note)
        self.assertEqual(captions.make_caption("", settings).source, "none")

    def test_ai_rewrite_with_fake_provider(self):
        settings = download_settings.CaptionSettings(enabled=True, api_key="test-key", provider="DeepSeek")
        calls = []

        def fake_ai(cfg, system, user):
            calls.append(user)
            return "Morning routine for healthy curls 🌿 | #curls #naturalhair #routine"

        result = captions.make_caption("so this is what i do every morning... you guys asked lol", settings, ai=fake_ai)
        self.assertEqual(result.source, "ai")
        self.assertEqual(result.text, "Morning routine for healthy curls 🌿 | #curls #naturalhair #routine")
        self.assertEqual(len(calls), 1)
        unclear = captions.make_caption("so this is what i do every morning... you guys asked lol", settings,
                                        ai=lambda *a: "UNCLEAR")
        self.assertEqual(unclear.source, "original")

    def test_original_caption_from_metadata(self):
        self.assertEqual(captions.original_caption({"id": "1", "title": "Facebook", "description": "Real cap"}),
                         "Real cap")
        self.assertEqual(captions.original_caption({"id": "1", "title": "Facebook"}, "facebook"), "")
        self.assertEqual(captions.original_caption({"title": "Short", "description": "x #a #b"}, "youtube"),
                         "Short\n#a #b")

    def test_api_key_never_stored_in_plain_text(self):
        download_settings.save_api_key("sk-test-1234567890abcdef1234567890")
        text = (Path(os.environ["CMP_DATA_DIR"]) / "settings.ini").read_text(encoding="utf-8", errors="ignore") \
            if (Path(os.environ["CMP_DATA_DIR"]) / "settings.ini").exists() else ""
        self.assertNotIn("sk-test-1234567890abcdef1234567890", text)
        self.assertEqual(download_settings.saved_api_key(), "sk-test-1234567890abcdef1234567890")
        download_settings.save_api_key("")
        self.assertEqual(download_settings.saved_api_key(), "")


class SettingsTabTests(unittest.TestCase):
    def test_download_tab_shows_download_and_caption_cards(self):
        _app()
        from app.pages.settings import SettingsPage

        page = SettingsPage()
        self.assertFalse(page.downloads_card.isVisibleTo(page))       # v1.48.1: the Download tab panel is hidden
        self.assertTrue(page.settings_tabs["Download"].isEnabled())
        page.settings_tabs["Download"].click()
        self.assertTrue(page.downloads_card.isVisibleTo(page))
        self.assertTrue(page.captions_card.isVisibleTo(page))
        self.assertTrue(page.platform_section.isHidden())
        page.settings_tabs["Platform Accounts"].click()
        self.assertFalse(page.platform_section.isHidden())
        self.assertFalse(page.captions_card.isVisibleTo(page))
        self.assertEqual(page.downloads_card.folder_field.text(), download_settings.master_folder())


class DownloaderOptionTests(unittest.TestCase):
    def test_options_per_platform(self):
        opts = build_ydl_opts("tiktok", str(MASTER))
        self.assertTrue(opts["outtmpl"].endswith("tt_%(id)s.%(ext)s"))
        self.assertTrue(opts["nooverwrites"])
        self.assertIsNone(opts["cookiefile"])
        try:
            import curl_cffi  # noqa: F401
            self.assertIn("impersonate", opts)
        except ImportError:
            self.assertNotIn("impersonate", opts)
        self.assertIn("User-Agent", build_ydl_opts("facebook", str(MASTER))["http_headers"])
        self.assertTrue(build_ydl_opts("youtube", str(MASTER))["outtmpl"].endswith("yt_%(id)s.%(ext)s"))


class PageDownloadTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        _app()
        download_settings.set_master_folder(str(MASTER))
        from app.storage.library_store import AssetRecord, VideoRecord, library_store

        store = library_store()
        store.add_asset(AssetRecord(name="Asset One", platform="Facebook", linked_creators="@solo.v152"))
        store.add_asset(AssetRecord(name="Multi A", platform="Facebook", linked_creators="@multi.v152"))
        store.add_asset(AssetRecord(name="Multi B", platform="YouTube", linked_creators="@multi.v152"))
        cls.records = {
            "solo": store.add_video(VideoRecord(creator_username="@solo.v152", platform="Facebook", title="Solo",
                                                url="https://www.facebook.com/reel/111")),
            "multi": store.add_video(VideoRecord(creator_username="@multi.v152", platform="YouTube", title="Multi",
                                                 url="https://www.youtube.com/shorts/abc")),
            "retry": store.add_video(VideoRecord(creator_username="@solo.v152", platform="Facebook", title="Retry",
                                                 url="https://www.facebook.com/reel/222")),
            "none": store.add_video(VideoRecord(creator_username="@nobody.v152", platform="TikTok", title="None",
                                                url="https://www.tiktok.com/@nobody/video/1")),
        }

    def _page(self):
        from app.pages.videos import VideosPage

        page = VideosPage()
        page.resize(1400, 900)
        page.choose_asset = lambda handle, names: self.fail("chooser not expected")
        return page

    @staticmethod
    def _fake(ok=True, caption="Box braids tutorial for beginners 💛 #boxbraids #braids #hair"):
        def download(url, out_dir, progress=None, cancel=None):
            if progress:
                progress(50)
            if not ok:
                return DownloadResult(False, error="the video is unavailable")
            Path(out_dir).mkdir(parents=True, exist_ok=True)
            target = Path(out_dir) / f"fake_{abs(hash(url)) % 100000}.mp4"
            target.write_bytes(b"x" * 128)
            return DownloadResult(True, str(target), "id", "Title", caption)
        return download

    def _video(self, page, key):
        from app.data.video_data import SAVED_VIDEO_OFFSET

        return page._video(SAVED_VIDEO_OFFSET + self.records[key].id)

    def test_resolve_asset_rules(self):
        from app.services.asset_folders import resolve_asset

        self.assertEqual(resolve_asset("@nobody.v152"), "")
        self.assertEqual(resolve_asset("@SOLO.v152"), "Asset One")
        asked = []
        self.assertIsNone(resolve_asset("@multi.v152", lambda h, n: asked.append(n) or None))
        self.assertEqual(resolve_asset("@multi.v152", lambda h, n: asked.append(n) or "Multi B"), "Multi B")
        self.assertEqual(resolve_asset("@multi.v152", lambda h, n: self.fail("asked twice")), "Multi B")
        self.assertEqual(asked[0], ["Multi A", "Multi B"])
        download_settings.remember_asset("@multi.v152", "")

    def test_queue_states_folder_caption_and_retry(self):
        from app.storage.library_store import library_store

        page = self._page()
        page.download_queue.download_fn = self._fake(ok=False)
        video0 = self._video(page, "retry")
        page.download_video(video0.identifier)
        self.assertEqual(self._video(page, "retry").download_status, "Downloading")
        self.assertEqual(library_store().get_video(video0.saved_id).download_status, "Downloading")
        page.flush_downloads()
        self.assertEqual(self._video(page, "retry").download_status, "Failed")
        self.assertEqual(library_store().get_video(video0.saved_id).download_error, "the video is unavailable")
        # retry (same Download button) -> Downloaded into <Master>\Asset One\@solo.v152 with a .txt caption
        page.download_queue.download_fn = self._fake()
        page.download_video(video0.identifier)
        page.flush_downloads()
        video = self._video(page, "retry")
        self.assertEqual(video.download_status, "Downloaded")
        self.assertEqual(Path(video.local_path).parent, MASTER / "Asset One" / "@solo.v152")
        record = library_store().get_video(video0.saved_id)
        self.assertEqual(record.caption_source, "rules")
        self.assertIn("#boxbraids", record.caption_text)
        self.assertEqual(download_paths.read_sidecar(video.local_path), record.caption_text)
        self.assertEqual(record.asset_name, "Asset One")
        self.assertIn("Downloaded (", page.status_buttons["Downloaded"].text())

    def test_unassigned_and_multi_asset_links(self):
        page = self._page()
        page.download_queue.download_fn = self._fake()
        asked = []
        page.choose_asset = lambda handle, names: asked.append(handle) or "Multi A"
        ids = [self._video(page, "none").identifier, self._video(page, "multi").identifier]
        page.table.checked_ids.update(ids)
        page.bulk_download()
        page.flush_downloads()
        none_folder = MASTER / "_Unassigned" / "@nobody.v152"   # (Uploaded\ when the drag test ran first)
        self.assertIn(Path(self._video(page, "none").local_path).parent, (none_folder, none_folder / "Uploaded"))
        self.assertEqual(Path(self._video(page, "multi").local_path).parent, MASTER / "Multi A" / "@multi.v152")
        # v1.60.0 (owner): no question any more - the same file is hard-linked into the other linked asset's folder
        self.assertEqual(asked, [])
        name = Path(self._video(page, "multi").local_path).name
        self.assertTrue((MASTER / "Multi B" / "@multi.v152" / name).is_file())
        multi = self._video(page, "multi")
        page.mark_uploaded(multi.identifier)        # not dragged, not busy -> every asset's copy moves now
        page.move_due_uploads(force=True)
        self.assertTrue((MASTER / "Multi A" / "@multi.v152" / "Uploaded" / name).is_file())
        self.assertTrue((MASTER / "Multi B" / "@multi.v152" / "Uploaded" / name).is_file())
        page.undo_upload()
        self.assertTrue((MASTER / "Multi B" / "@multi.v152" / name).is_file())
        download_settings.remember_asset("@multi.v152", "")

    def test_per_asset_uploaded_ticks(self):
        """v1.60.0 mock_h1: one video in two assets - Uploaded 1/2, then both, then one un-ticked."""
        page = self._page()
        page.download_queue.download_fn = self._fake()
        multi = self._video(page, "multi")
        if multi.download_status != "Downloaded":
            page.download_video(multi.identifier)
            page.flush_downloads()
        multi = self._video(page, "multi")
        if multi.upload_status == "Uploaded":
            page.set_asset_uploads(multi.identifier, set())
        state = page.asset_upload_state(multi.identifier)
        self.assertEqual(sorted(name for name, _up in state), ["Multi A", "Multi B"])
        self.assertEqual(page.set_asset_uploads(multi.identifier, {"Multi B"}), "1/2")
        page.reload_saved_videos()
        multi = self._video(page, "multi")
        self.assertEqual((multi.upload_status, multi.asset_uploads), ("Pending", "1/2"))
        name = Path(multi.local_path).name
        self.assertTrue((MASTER / "Multi B" / "@multi.v152" / name).is_file())        # not moved until all done
        page.set_view_mode("grid")
        page.refresh_all()
        card = page.grid.card_for(multi.identifier)
        if card is not None:
            self.assertEqual(card.upload_pill.full_text, "Uploaded 1/2")
        page.ask_assets = lambda *args: ["Multi A", "Multi B"]
        self.assertTrue(page.ask_asset_uploads(multi.identifier))
        page.move_due_uploads(force=True)
        multi = self._video(page, "multi")
        self.assertEqual(multi.upload_status, "Uploaded")
        self.assertTrue((MASTER / "Multi A" / "@multi.v152" / "Uploaded" / name).is_file())
        self.assertTrue((MASTER / "Multi B" / "@multi.v152" / "Uploaded" / name).is_file())
        page.set_asset_uploads(multi.identifier, {"Multi A"})                         # un-tick B -> Pending again
        multi = self._video(page, "multi")
        self.assertEqual(multi.upload_status, "Pending")
        self.assertTrue((MASTER / "Multi B" / "@multi.v152" / name).is_file())
        page.set_asset_uploads(multi.identifier, set())

    def test_asset_ticks_dialog(self):
        from app.widgets.drag_confirm import MarkUploadedDialog

        dialog = MarkUploadedDialog(None, "a.mp4", None, True, assets=[("Diva", True), ("Hair", False)])
        self.addCleanup(dialog.deleteLater)
        self.assertEqual(dialog.chosen(), ["Diva"])
        self.assertEqual(dialog.yes_button.text(), "Mark uploaded (1)")
        dialog.asset_boxes[1].setChecked(True)
        self.assertEqual(dialog.chosen(), ["Diva", "Hair"])
        self.assertTrue(dialog.dont_ask_box.isHidden())
        multi = MarkUploadedDialog(None, "a.mp4", None, True, assets=[("Multi A", True), ("Multi B", False)])
        self.addCleanup(multi.deleteLater)
        self.assertFalse(multi.asset_boxes[0].icon().isNull())        # asset picture + platform badge

    def test_mark_uploaded_moves_and_undo(self):
        from app.storage.library_store import library_store

        page = self._page()
        page.download_queue.download_fn = self._fake()
        solo = self._video(page, "solo")
        if solo.download_status != "Downloaded":
            page.download_video(solo.identifier)
            page.flush_downloads()
        solo = self._video(page, "solo")
        original = solo.local_path
        page.mark_uploaded(solo.identifier)
        moved = self._video(page, "solo")
        self.assertEqual(moved.upload_status, "Uploaded")
        self.assertEqual(Path(moved.local_path).parent.name, "Uploaded")
        self.assertTrue(Path(moved.local_path).is_file())
        self.assertTrue(download_paths.sidecar_path(moved.local_path).is_file())
        record = library_store().get_video(solo.saved_id)
        self.assertEqual((record.upload_status, record.asset_name), ("Uploaded", "Asset One"))
        self.assertTrue(record.uploaded_at)
        self.assertIn("Uploaded to Asset One", page.action_toast.label.text())
        page.action_toast.button.click()     # Undo
        back = self._video(page, "solo")
        self.assertEqual(back.upload_status, "Pending")
        self.assertEqual(back.local_path, original)
        self.assertTrue(Path(original).is_file())
        self.assertEqual(library_store().get_video(solo.saved_id).upload_status, "Pending")

    def test_drag_copies_caption_and_marks_uploaded_after_drop(self):
        from PySide6.QtCore import Qt
        from PySide6.QtGui import QGuiApplication

        page = self._page()
        page.download_queue.download_fn = self._fake()
        none = self._video(page, "none")
        if none.download_status != "Downloaded":
            page.download_video(none.identifier)
            page.flush_downloads()
        none = self._video(page, "none")
        dragged = []
        page.drag_files = lambda source, paths, pixmap=None: dragged.append(paths) or Qt.DropAction.CopyAction
        page.start_drag(none.identifier)
        self.assertEqual(dragged, [[str(Path(none.local_path))]])
        self.assertEqual(QGuiApplication.clipboard().text(), page.caption_for(none.identifier))
        after = self._video(page, "none")
        self.assertEqual(after.upload_status, "Uploaded")
        self.assertEqual(after.local_path, none.local_path)      # not moved yet: the browser may still read it
        self.assertEqual(page.move_due_uploads(force=True), 1)
        self.assertEqual(Path(self._video(page, "none").local_path).parent.name, "Uploaded")
        # a pending (not downloaded) video can not be dragged
        page.drag_files = lambda *a, **k: self.fail("nothing should be dragged")
        self.assertIsNone(page.start_drag(self._video(page, "multi").identifier)
                          if self._video(page, "multi").download_status != "Downloaded" else None)

    def test_card_progress_and_selection(self):
        page = self._page()
        page.set_view_mode("grid")
        page.refresh_all()
        card = page.grid.visible_cards()[0]
        card.set_progress(42)          # v1.48.0: the ring around the Play circle replaced the thin bar
        self.assertEqual(card.thumb.dl_state, "downloading")
        self.assertEqual(card.thumb.dl_percent, 42)
        self.assertTrue(card.progress_bar.isHidden())
        card.set_progress(None)
        self.assertIn(card.thumb.dl_state, ("", "downloaded", "failed"))
        page.toggle_card_selected(card.video.identifier)
        self.assertIn(card.video.identifier, page.table.checked_ids)
        self.assertTrue(card.selected)
        self.assertFalse(page.bulk_bar.isHidden())


if __name__ == "__main__":
    unittest.main()
