"""v1.60.0 (owner): one download for a creator linked to several assets, hard-linked into every asset's folder
(no extra disk space), per-asset file records, and an "Uploaded" move that waits until the file is free (a browser
still uploading it is never broken)."""

import os as _cmp_os  # cmp_* temp folders of this module are removed when the tests end
import sys as _cmp_sys

_cmp_sys.path.insert(0, _cmp_os.path.dirname(_cmp_os.path.abspath(__file__)))
import _temp_cleanup  # noqa: E402,F401
import os
import sys
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
_OLD = {}


def setUpModule():
    _OLD["dir"] = os.environ.get("CMP_DATA_DIR")
    os.environ["CMP_DATA_DIR"] = tempfile.mkdtemp(prefix="cmp_v178_")


def tearDownModule():
    if _OLD.get("dir") is None:
        os.environ.pop("CMP_DATA_DIR", None)
    else:
        os.environ["CMP_DATA_DIR"] = _OLD["dir"]


class LinkTests(unittest.TestCase):
    def test_place_link_is_a_hard_link_with_caption(self):
        from app.services import download_paths as dp

        root = Path(tempfile.mkdtemp(prefix="cmp_v178_l_"))
        source = root / "A" / "@me" / "yt_x.mp4"
        source.parent.mkdir(parents=True)
        source.write_bytes(b"video" * 100)
        dp.sidecar_path(source).write_text("cap #a", encoding="utf-8")
        placed = Path(dp.place_link(source, root / "B" / "@me"))
        self.assertTrue(placed.is_file())
        self.assertEqual(placed.read_bytes(), source.read_bytes())
        self.assertEqual(os.stat(source).st_nlink, 2)              # same file, no extra space
        self.assertEqual(dp.sidecar_path(placed).read_text(encoding="utf-8"), "cap #a")
        self.assertEqual(dp.place_link(source, root / "B" / "@me"), str(placed))   # again -> reused
        moved = dp.move_to_uploaded(placed)                     # moving one asset's copy leaves the other
        self.assertTrue(moved.ok)
        self.assertTrue(source.is_file())

    def test_run_job_links_other_assets(self):
        from app.services import caption_format as cf
        from app.services import download_queue as dq
        from app.services.captions import CaptionResult
        from app.services.downloader import DownloadResult

        cf.set_caption_mode(0)
        root = Path(tempfile.mkdtemp(prefix="cmp_v178_j_"))
        folder = root / "Diva" / "@me"
        folder.mkdir(parents=True)
        path = folder / "yt_abcdefghijk.mp4"
        path.write_bytes(b"v")
        job = dq.DownloadJob(1, "https://www.youtube.com/shorts/abcdefghijk", str(folder), "@me", "Diva",
                             link_dirs=(("Hair", str(root / "Hair" / "@me")),))
        out = dq.run_job(job, download_fn=lambda *a, **k: DownloadResult(True, str(path), "abcdefghijk", "t", "raw"),
                         caption_fn=lambda raw, settings: CaptionResult("cap", "ai", raw, ""), settings=object(),
                         robust=False)
        self.assertTrue(out.ok)
        self.assertEqual(len(out.links), 1)
        self.assertEqual(out.links[0][0], "Hair")
        self.assertTrue(Path(out.links[0][1]).is_file())
        self.assertTrue((root / "Hair" / "@me" / "yt_abcdefghijk.txt").is_file())

    def test_store_asset_files(self):
        from app.storage.library_store import LibraryStore

        store = LibraryStore(Path(tempfile.mkdtemp(prefix="cmp_v178_db_")) / "c.db")
        store.set_asset_file(5, "Diva", path="a.mp4")
        store.set_asset_file(5, "Hair", path="b.mp4")
        store.set_asset_file(5, "Hair", uploaded_at="2026-12-21T03:00:00")
        files = store.asset_files(5)
        self.assertEqual(files["Hair"], {"path": "b.mp4", "uploaded_at": "2026-12-21T03:00:00"})
        self.assertEqual(store.all_asset_files()[5]["Diva"]["path"], "a.mp4")


class BusyTests(unittest.TestCase):
    def test_recent_drag(self):
        from app.services import download_paths as dp

        dp.note_drag([r"C:\x\y.mp4"])
        self.assertTrue(dp.recently_dragged(r"c:\X\y.mp4"))
        self.assertFalse(dp.recently_dragged(r"C:\x\z.mp4"))

    @unittest.skipUnless(sys.platform == "win32", "Windows file sharing")
    def test_busy_while_open_without_sharing(self):
        import ctypes
        from ctypes import wintypes

        from app.services import download_paths as dp

        path = Path(tempfile.mkdtemp(prefix="cmp_v178_b_")) / "f.mp4"
        path.write_bytes(b"x")
        self.assertFalse(dp.is_file_busy(path))
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.CreateFileW.restype = wintypes.HANDLE
        kernel.CreateFileW.argtypes = (wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID,
                                       wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE)
        handle = kernel.CreateFileW(str(path), 0x80000000, 0, None, 3, 0x80, None)   # read, no sharing
        try:
            self.assertTrue(dp.is_file_busy(path))
        finally:
            kernel.CloseHandle(handle)
        self.assertFalse(dp.is_file_busy(path))



class RecentThumbTests(unittest.TestCase):
    def test_recent_thumb_portrait_with_badge(self):
        from PySide6.QtGui import QColor, QPixmap
        from PySide6.QtWidgets import QApplication

        QApplication.instance() or QApplication([])
        from app.widgets.creator_details import recent_thumb

        picture = QPixmap(320, 568)
        picture.fill(QColor("#336699"))
        out = recent_thumb(picture, "instagram")
        self.assertEqual((round(out.width() / out.devicePixelRatio()), round(out.height() / out.devicePixelRatio())),
                         (44, 58))
        image = out.toImage()
        self.assertEqual(image.pixelColor(40, 40).name(), "#336699")          # the picture itself
        self.assertNotEqual(image.pixelColor(out.width() - 18, out.height() - 18).name(), "#336699")   # badge


class LastUploadedTests(unittest.TestCase):
    def test_mark_time_and_script(self):
        from app.services import video_marks as vm

        library = {"youtube:aaaaaaaaaaa": {"downloaded": True, "uploaded": True, "downloaded_at": "2026-12-20T10:00:00",
                                           "uploaded_at": "2026-12-21T03:00:00"}}
        mark = vm.mark_for("youtube:aaaaaaaaaaa", library, set())
        self.assertEqual(mark["t"], "2026-12-21T03:00:00")
        for text in ("jumpLast", "Last uploaded", "button.cmp-hide", "cmp-flash", "scrollIntoView"):
            self.assertIn(text, vm.MARKS_JS)


    def test_last_uploaded_key_of_creator(self):
        from types import SimpleNamespace as R

        from app.services import video_marks as vm

        records = [
            R(creator_username="@Looney_Blendz", url="https://www.instagram.com/reel/AAAAAAAAAAA/", upload_status="Uploaded",
              uploaded_at="2026-12-20T10:00:00"),
            R(creator_username="looney_blendz", url="https://www.instagram.com/reel/BBBBBBBBBBB/", upload_status="Uploaded",
              uploaded_at="2026-12-21T03:00:00"),
            R(creator_username="@other", url="https://www.instagram.com/reel/CCCCCCCCCCC/", upload_status="Uploaded",
              uploaded_at="2026-12-22T03:00:00"),
            R(creator_username="@looney_blendz", url="https://www.instagram.com/reel/DDDDDDDDDDD/", upload_status="Pending",
              uploaded_at=""),
        ]
        key = vm.last_uploaded_key(records, "instagram:looney_blendz")
        self.assertTrue(key.endswith("BBBBBBBBBBB"), key)
        self.assertEqual(vm.last_uploaded_key(records, "instagram:nobody"), "")
        self.assertIn("lastUp", vm.MARKS_JS)
        for text in ("M.finding", "press again to stop", "scrollTo(0, height)"):   # v1.60.5 fast jump
            self.assertIn(text, vm.MARKS_JS)


if __name__ == "__main__":
    unittest.main()
