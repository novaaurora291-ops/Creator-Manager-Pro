"""Tests for My Assets > Add Asset (v1.8.0): Auto Import link parsing, background fetch + Gemini (faked),
duplicates / invalid / failed rows, Unknown fallbacks, initials avatars, Edit, and saving only Ready rows to
library_store + refreshing the My Assets page. Manual Add saves through the same store.

No network and no Gemini: every fetch / analysis is a fake. Data goes to a CMP_DATA_DIR temp folder.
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
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
if not os.environ.get("CMP_DATA_DIR"):
    os.environ["CMP_DATA_DIR"] = tempfile.mkdtemp(prefix="cmp_tests_assets_")
if sys.platform == "win32":
    os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(os.environ.get("WINDIR", r"C:\\Windows"), "Fonts"))

try:
    from PySide6.QtWidgets import QApplication

    QT_ERROR = ""
except ImportError as error:  # pragma: no cover
    QT_ERROR = str(error)

requires_qt = unittest.skipIf(bool(QT_ERROR), f"Qt not available on this machine: {QT_ERROR}")

LINKS = [
    "https://www.instagram.com/vicblends",
    "https://www.tiktok.com/@khaby.lame",
    "https://www.youtube.com/@MrBeast",
]
FAILING = "https://www.instagram.com/braid.studio"


def _app():
    return QApplication.instance() or QApplication([])


def _wait(condition, timeout: float = 8.0) -> bool:
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        QApplication.processEvents()
        if condition():
            return True
        time.sleep(0.01)
    QApplication.processEvents()
    return condition()


def _png_bytes() -> bytes:
    from PySide6.QtCore import QBuffer, QByteArray, QIODevice
    from PySide6.QtGui import QColor, QImage

    image = QImage(40, 40, QImage.Format.Format_ARGB32)
    image.fill(QColor("#3366CC"))
    data = QByteArray()
    buffer = QBuffer(data)
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    image.save(buffer, "PNG")
    buffer.close()
    return bytes(data)


class FakeWorld:
    """Fake fetcher + Gemini. Instagram vicblends has a photo; the others fall back to initials."""

    def __init__(self, gemini_fails: bool = False, backend: bool = True):
        self.fetched: list[str] = []
        self.analyzed: list[str] = []
        self.gemini_fails = gemini_fails
        self.backend = backend
        self.lock = threading.Lock()

    def fetch(self, link):
        from app.services.platform_profiles import CreatorProfile, ProfileFetchError

        with self.lock:
            self.fetched.append(link.url)
        if link.store_username == "braid.studio":
            raise ProfileFetchError("@braid.studio was not found on Instagram.", "not_found")
        data = {
            "vicblends": ("Vic Blends", 4_500_000, "", _png_bytes()),
            "khaby.lame": ("Khabane lame", 162_900_000, "", b""),
            "mrbeast": ("MrBeast", None, "", b""),  # followers hidden -> Unknown
        }[link.store_username]
        return CreatorProfile(platform=link.platform, handle=link.store_username, display_name=data[0],
                              bio="Barber from Philadelphia" if link.platform == "instagram" else "Comedy",
                              followers=data[1], followers_text=data[2], profile_url=link.url,
                              picture_bytes=data[3])

    def analyze(self, bio, captions, username, hints):
        from app.services.creator_analysis import AnalysisError, CreatorAnalysis

        with self.lock:
            self.analyzed.append(username)
        if self.gemini_fails:
            raise AnalysisError("Gemini Web Chat: Sorry, something went wrong")
        if username == "vicblends":
            return CreatorAnalysis(main_niche="Barber & Modern Cuts", country="United States",
                                   country_evidence="Philadelphia")
        return CreatorAnalysis(main_niche="Comedy")  # country stays Unknown

    def services(self, photos: Path):
        from app.services.asset_import import AssetServices

        return AssetServices(fetch=self.fetch, analyze=self.analyze, backend_ready=lambda: self.backend,
                             web_mode=lambda: False, photos_dir=lambda: photos, sleep=lambda _s: None)


class ParsingTests(unittest.TestCase):
    def test_mixed_links_duplicate_and_invalid(self):
        from app.services.asset_import import parse_asset_lines, summary_text

        text = "\n".join([LINKS[0], LINKS[1], "", LINKS[2], "https://instagram.com/VicBlends/", "hello world"])
        lines = parse_asset_lines(text)
        self.assertEqual(len(lines), 5)
        self.assertEqual([line.link.platform_label for line in lines[:3]], ["Instagram", "TikTok", "YouTube"])
        self.assertEqual(lines[3].duplicate, "Duplicate link in this list")
        self.assertIsNone(lines[4].link)
        self.assertTrue(lines[4].error)
        self.assertEqual(summary_text(lines), "3 valid links detected • 1 duplicate • 1 invalid • Auto-detect platform")

    def test_already_in_library_is_duplicate(self):
        from app.services.asset_import import link_matches, parse_asset_lines

        saved = [("YouTube", "@MrBeast", ""), ("Instagram", "other", "")]
        exists = lambda link: any(link_matches(link, p, h, u) for p, h, u in saved)  # noqa: E731
        lines = parse_asset_lines("\n".join(LINKS), exists)
        self.assertEqual([line.duplicate for line in lines], ["", "", "Already in My Assets"])
        self.assertFalse(link_matches(lines[0].link, "TikTok", "vicblends"))

    def test_initials(self):
        from app.services.asset_import import initials

        self.assertEqual(initials("Braid Queen Official"), "BQ")
        self.assertEqual(initials("khaby.lame"), "KL")
        self.assertEqual(initials(""), "?")


@requires_qt
class JobTests(unittest.TestCase):
    def setUp(self):
        _app()
        self.tmp = Path(tempfile.mkdtemp(prefix="cmp_asset_job_"))

    def _run(self, url: str, world: FakeWorld, gemini: bool = True) -> dict:
        from app.services.asset_import import AssetFetchJob
        from app.services.import_links import detect_link

        return AssetFetchJob(detect_link(url), gemini, world.services(self.tmp), threading.Event(), lambda _c: None).run()

    def test_failed_fetch_has_reason(self):
        from app.services.asset_import import FAILED

        result = self._run(FAILING, FakeWorld())
        self.assertEqual(result["status"], FAILED)
        self.assertIn("not found", result["error"])

    def test_ready_with_gemini_and_unknown_fallbacks(self):
        from app.services.asset_import import READY

        result = self._run(LINKS[0], FakeWorld())
        self.assertEqual(result["status"], READY)
        self.assertEqual((result["name"], result["niche"], result["country"]),
                         ("Vic Blends", "Barber & Modern Cuts", "United States"))
        self.assertTrue(Path(result["avatar_path"]).is_file())
        hidden = self._run(LINKS[2], FakeWorld())
        self.assertIsNone(hidden["followers"])
        self.assertEqual(hidden["country"], "")  # shown as Unknown

    def test_gemini_failure_keeps_row_ready(self):
        from app.services.asset_import import READY

        result = self._run(LINKS[1], FakeWorld(gemini_fails=True))
        self.assertEqual(result["status"], READY)
        self.assertEqual((result["niche"], result["country"]), ("", ""))
        self.assertIn("Gemini analysis failed", result["note"])
        off = self._run(LINKS[1], FakeWorld(backend=False))
        self.assertIn("isn't connected", off["note"])

    def test_gemini_off_skips_analysis(self):
        world = FakeWorld()
        result = self._run(LINKS[0], world, gemini=False)
        self.assertEqual(world.analyzed, [])
        self.assertEqual(result["niche"], "")


@requires_qt
class DialogTests(unittest.TestCase):
    def setUp(self):
        _app()
        from app.storage.library_store import LibraryStore

        self.tmp = Path(tempfile.mkdtemp(prefix="cmp_asset_dialog_"))
        self.store = LibraryStore(self.tmp / "creators.db")
        self.world = FakeWorld()
        self.patches = [mock.patch("app.pages.assets.QMessageBox"), mock.patch("app.widgets.asset_import.QMessageBox")]
        for patch in self.patches:
            patch.start()

    def tearDown(self):
        for patch in self.patches:
            patch.stop()

    def _dialog(self, exists=None):
        from app.pages.assets import AddAssetDialog
        from app.services.asset_import import AssetImportRunner

        runner = AssetImportRunner(self.world.services(self.tmp))
        dialog = AddAssetDialog(exists=exists, runner=runner, store=self.store)
        dialog.resize(760, 880)
        return dialog

    def _statuses(self, dialog):
        return [row.status for row in dialog.runner.rows]

    def test_fetch_details_rows_statuses_and_save_only_ready(self):
        from app.services import asset_import as ai

        dialog = self._dialog()
        panel = dialog.panel
        panel.gemini_card.switch.setChecked(False)  # only Fetch Details fetches
        panel.links_edit.setPlainText("\n".join([*LINKS, LINKS[0], "not a link", FAILING]))
        self.assertEqual(panel.status_label._full_text,
                         "4 valid links detected • 1 duplicate • 1 invalid • Auto-detect platform")
        panel.flush()
        self.assertEqual(self._statuses(dialog), [ai.QUEUED, ai.QUEUED, ai.QUEUED, ai.DUPLICATE, ai.INVALID, ai.QUEUED])
        panel.gemini_card.switch.setChecked(True)
        panel.fetch_details()
        self.assertTrue(_wait(lambda: not dialog.runner.busy()))
        self.assertEqual(self._statuses(dialog), [ai.READY, ai.READY, ai.READY, ai.DUPLICATE, ai.INVALID, ai.FAILED])
        failed = dialog.runner.rows[5]
        self.assertIn("not found", failed.error)
        status_cell = panel._row_widgets[failed.id][5]
        self.assertEqual(status_cell.pill.text(), "Failed")
        self.assertIn("not found", status_cell.pill.toolTip())
        beast = dialog.runner.rows[2]
        self.assertEqual((beast.followers_display, beast.country_display), ("Unknown", "Unknown"))
        cells = panel._row_widgets
        self.assertTrue(cells[dialog.runner.rows[0].id][0].has_photo)
        self.assertFalse(cells[dialog.runner.rows[1].id][0].has_photo)  # initials circle
        self.assertEqual(cells[dialog.runner.rows[1].id][0].avatar.pixmap().deviceIndependentSize().width(), 28)
        self.assertEqual(dialog.save_button.text(), "Save Assets (3)")

        dialog.save()
        self.assertEqual(dialog.result(), dialog.DialogCode.Accepted)
        saved = self.store.list_assets()
        self.assertEqual(len(saved), 3)
        by_name = {record.name: record for record in saved}
        vic = by_name["Vic Blends"]
        self.assertEqual((vic.platform, vic.handle, vic.followers, vic.niche, vic.country),
                         ("Instagram", "@vicblends", 4_500_000, "Barber & Modern Cuts", "United States"))
        self.assertEqual(vic.monetization_status, "Not Monetized")
        self.assertTrue(Path(vic.avatar_path).is_file())  # kept after the dialog closed
        self.assertEqual(by_name["MrBeast"].country, "")
        self.assertNotIn("braid.studio", " ".join(record.url for record in saved))

    def test_auto_fetch_after_paste_when_gemini_on(self):
        from app.services import asset_import as ai

        dialog = self._dialog()
        dialog.panel.links_edit.setPlainText(LINKS[1])
        self.assertEqual(dialog.runner.rows, [])  # debounced, nothing yet
        self.assertTrue(_wait(lambda: self._statuses(dialog) == [ai.READY]))
        self.assertEqual(self.world.analyzed, ["khaby.lame"])
        dialog.reject()

    def test_gemini_off_waits_for_fetch_details(self):
        from app.services import asset_import as ai

        dialog = self._dialog()
        dialog.panel.gemini_card.switch.setChecked(False)
        dialog.panel.links_edit.setPlainText(LINKS[0])
        _wait(lambda: False, timeout=1.2)
        self.assertEqual(self._statuses(dialog), [ai.QUEUED])
        self.assertEqual(self.world.fetched, [])
        dialog.panel.fetch_details()
        self.assertTrue(_wait(lambda: self._statuses(dialog) == [ai.READY]))
        self.assertEqual(self.world.analyzed, [])
        self.assertEqual(dialog.runner.rows[0].niche_display, "Unknown")
        dialog.reject()

    def test_edit_marks_ready_and_remove_updates_links(self):
        from app.services import asset_import as ai
        from app.widgets import asset_import as widgets

        dialog = self._dialog()
        dialog.panel.links_edit.setPlainText("\n".join([FAILING, LINKS[1]]))
        dialog.panel.fetch_details()
        self.assertTrue(_wait(lambda: not dialog.runner.busy()))
        failed = dialog.runner.rows[0]
        self.assertEqual(failed.status, ai.FAILED)

        def fake_exec(edit_dialog):
            edit_dialog.name.setText("Braid Studio")
            edit_dialog.followers.setText("84K")
            edit_dialog.niche.setCurrentText("Hair & Beauty")
            edit_dialog.country.setCurrentText("United Kingdom")
            return widgets.QDialog.DialogCode.Accepted

        with mock.patch.object(widgets.AssetEditDialog, "exec", fake_exec):
            dialog.panel.edit_row(failed.id)
        self.assertEqual((failed.status, failed.name, failed.followers, failed.niche, failed.country),
                         (ai.READY, "Braid Studio", 84_000, "Hair & Beauty", "United Kingdom"))
        self.assertEqual(dialog.save_button.text(), "Save Assets (2)")
        dialog.panel.remove_row(dialog.runner.rows[1].id)
        self.assertEqual(dialog.panel.links_edit.toPlainText(), FAILING)
        self.assertEqual(dialog.save_button.text(), "Save Assets (1)")
        dialog.reject()

    def test_page_add_asset_saves_and_refreshes(self):
        from app.pages import assets as page_module

        page = page_module.AssetsPage(store=self.store)
        page.resize(1400, 900)
        demo_total = len(page.assets)
        world = self.world

        page.import_services = world.services(self.tmp)

        def auto_exec(dialog):
            dialog.panel.links_edit.setPlainText("\n".join([LINKS[0], LINKS[2], FAILING]))
            dialog.panel.fetch_details()
            _wait(lambda: not dialog.runner.busy())
            dialog.save()
            return dialog.result()

        with mock.patch.object(page_module.AddAssetDialog, "exec", auto_exec):
            page.add_asset()
        self.assertEqual(len(self.store.list_assets()), 2)
        self.assertEqual(len(page.assets), demo_total + 2)
        self.assertEqual(page.tab_buttons["All Assets"].text(), f"All Assets ({demo_total + 2})")
        self.assertEqual(page.stat_cards[0].findChild(page_module.QLabel, "AssetStatValue").text(), str(demo_total + 2))
        saved = [asset for asset in page.assets if asset.store_id is not None]
        self.assertEqual({asset.name for asset in saved}, {"Vic Blends", "MrBeast"})
        self.assertIn(page.selected_id, {asset.identifier for asset in saved})
        self.assertTrue(any(card.asset.store_id for card in page.cards))
        self.assertTrue(page.asset_exists(SimpleNamespace(platform_label="Instagram", store_username="vicblends",
                                                          handle="vicblends", url=LINKS[0] + "/")))

        def manual_exec(dialog):
            dialog.set_mode("manual")
            dialog.form.name.setText("Fade Studio")
            dialog.form.handle.setText("@fadestudio")
            dialog.form.platform.setCurrentText("Instagram")
            dialog.form.monetization.setCurrentText("Pending")
            dialog.save()
            return dialog.result()

        with mock.patch.object(page_module.AddAssetDialog, "exec", manual_exec):
            page.add_asset()
        record = next(r for r in self.store.list_assets() if r.name == "Fade Studio")
        self.assertEqual((record.handle, record.monetization_status, record.page_monetization),
                         ("@fadestudio", "Not Monetized", "Pending"))
        fade = next(a for a in page.assets if a.name == "Fade Studio")
        self.assertEqual(fade.monetization, "Pending")

        with mock.patch.object(page_module.QMessageBox, "question", return_value=page_module.QMessageBox.StandardButton.Yes):
            page.delete_asset(fade.identifier)
        self.assertFalse(any(r.name == "Fade Studio" for r in self.store.list_assets()))

    def test_save_skips_rows_already_saved_meanwhile(self):
        from app.services import asset_import as ai

        dialog = self._dialog(exists=lambda link: link.store_username == "khaby.lame" and bool(self.store.list_assets()))
        dialog.panel.links_edit.setPlainText(LINKS[1])
        dialog.panel.fetch_details()
        self.assertTrue(_wait(lambda: self._statuses(dialog) == [ai.READY]))
        self.store.add_asset(ai.record_from_row(dialog.runner.rows[0]))
        saved, skipped = ai.save_ready_rows(dialog.runner.ready_rows(), self.store, dialog.exists)
        self.assertEqual((len(saved), len(skipped)), (0, 1))
        dialog.reject()


if __name__ == "__main__":
    unittest.main()
