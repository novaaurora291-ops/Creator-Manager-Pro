"""Tests for Excel Sync: template, validation, two-way sync, conflicts, deletions, locks, backups, history,
auto update and the Excel Sync page.

Every test uses its own temporary data folder / database / workbook (CMP_DATA_DIR points at a temp folder before
any app import), so the owner's real data is never touched.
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
from dataclasses import replace
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
if not os.environ.get("CMP_DATA_DIR"):
    os.environ["CMP_DATA_DIR"] = tempfile.mkdtemp(prefix="cmp_tests_excel_")
if sys.platform == "win32":
    os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(os.environ.get("WINDIR", r"C:\\Windows"), "Fonts"))

try:
    import openpyxl  # noqa: F401
    from openpyxl import load_workbook

    XLSX_ERROR = ""
except ImportError as error:  # pragma: no cover
    XLSX_ERROR = str(error)

try:
    from PySide6.QtWidgets import QApplication

    QT_ERROR = ""
except ImportError as error:  # pragma: no cover
    QT_ERROR = str(error)

requires_xlsx = unittest.skipIf(bool(XLSX_ERROR), f"openpyxl not available: {XLSX_ERROR}")
requires_qt = unittest.skipIf(bool(QT_ERROR or XLSX_ERROR), f"Qt/openpyxl not available: {QT_ERROR or XLSX_ERROR}")


class Env:
    """A temp data folder with creators.db + a fresh template workbook."""

    def __init__(self):
        from app.services import excel_sync as xs
        from app.services import excel_template as tpl
        from app.storage.creator_store import CreatorStore
        from app.storage.library_store import LibraryStore

        self.dir = Path(tempfile.mkdtemp(prefix="cmp_excel_case_"))
        self.db = self.dir / "creators.db"
        self.creators = CreatorStore(self.db)
        self.library = LibraryStore(self.db)
        self.workbook = self.dir / "Creator_Manager_Pro.xlsx"
        tpl.create_template(self.workbook)
        self.xs = xs

    def engine(self, **rules):
        return self.xs.ExcelSync(self.workbook, self.creators, self.library, self.dir, self.xs.SyncRules(**rules))

    def add_creator(self, handle, platform="Instagram", followers="125K", country="United States", niche="Hair"):
        from app.data.sample_data import Creator

        return self.creators.add(Creator(handle, niche, followers, "0", 0, 0, 0, platform=platform, country=country,
                                         profile_url=f"https://instagram.com/{handle.lstrip('@')}"))

    def seed(self):
        from app.storage.library_store import AssetRecord, VideoRecord

        self.c1 = self.add_creator("@ayesha_hair")
        self.c2 = self.add_creator("@zain_clips", "TikTok", "1.2M", "United Kingdom", "Comedy")
        self.a1 = self.library.add_asset(AssetRecord("Hair Trends YT", "YouTube", 1_200_000, "Monetized", 2100,
                                                     url="https://youtube.com/c/hairtrends"))
        self.v1 = self.library.add_video(VideoRecord("@ayesha_hair", "Instagram", "Braids tutorial",
                                                     "https://instagram.com/p/abc", views=125_000, likes=8_200,
                                                     asset_id=self.a1.id, download_status="Downloaded"))

    def sync(self, decide=None, **rules):
        engine = self.engine(**rules)
        plan = engine.preview()
        if decide:
            for item in plan.items:
                choice = decide(item)
                if choice is not None:
                    item.decision = choice
        return plan, engine.apply(plan)

    def wb(self):
        return load_workbook(self.workbook)

    def edit(self, sheet, cells: dict):
        wb = self.wb()
        for ref, value in cells.items():
            wb[sheet][ref] = value
        wb.save(self.workbook)

    def rows(self, sheet):
        wb = self.wb()
        return [row for row in wb[sheet].iter_rows(min_row=2, values_only=True) if any(v not in (None, "") for v in row)]


def clear_row(env, sheet, row):
    """Delete a row's contents the way Excel's 'Delete row' does (values and links)."""
    wb = env.wb()
    for cell in wb[sheet][row]:
        cell.value = None
        cell.hyperlink = None
    wb.save(env.workbook)


@requires_xlsx
class TemplateTests(unittest.TestCase):
    def test_template_layout(self):
        from app.services import excel_template as tpl

        env = Env()
        wb = env.wb()
        self.assertEqual(wb.sheetnames, ["Videos", "Creators", "My Assets", "Sync History"])
        expected = {
            "Videos": ["Video ID", "Video Title", "Creator ID", "Creator Handle", "Creator Country", "Asset ID (Target)",
                       "Asset Name (Target)", "Platform", "Source URL (Video Link)", "Niche", "Views", "Likes",
                       "Download Status", "Upload Status", "Published Date", "Notes"],
            "Creators": ["Creator ID", "Creator Handle", "Creator Country", "Platform", "Profile URL", "Niche",
                         "Followers", "Creator YT Status", "Notes"],
            "My Assets": ["#", "Asset ID", "Asset Name", "Asset Type", "Link (URL)", "Monetization Status",
                          "Followers / Subscribers", "Monthly Average Earnings", "Linked Creators", "Notes"],
            "Sync History": ["Sync ID", "Date & Time", "Sheet", "Record ID", "Action", "Updated Fields", "Status",
                             "Details"],
        }
        for name, headers in expected.items():
            ws = wb[name]
            self.assertEqual([c.value for c in ws[1]], headers)
            self.assertEqual(ws.freeze_panes, "A2")
            self.assertTrue(ws.auto_filter.ref.startswith("A1:"))
            self.assertTrue(ws["A1"].font.b)
            self.assertNotEqual(ws["A1"].fill.fgColor.rgb, "00000000")
            self.assertEqual(env.rows(name), [], "template must be empty")
            self.assertGreater(len(list(ws.conditional_formatting)), 0)
        videos = wb["Videos"]
        formulas = [dv.formula1 for dv in videos.data_validations.dataValidation]
        self.assertIn('"Pending,Downloading,Downloaded,Failed"', formulas)
        self.assertIn('"Instagram,TikTok,YouTube,Facebook"', formulas)
        self.assertEqual(videos["K2"].number_format, tpl.COUNT_FORMAT)
        self.assertEqual(videos["O2"].number_format, "yyyy-mm-dd")
        assets = [dv.formula1 for dv in wb["My Assets"].data_validations.dataValidation]
        self.assertIn('"Monetized,Not Monetized,Monetization Suspended"', assets)
        self.assertIn('"Yes,No,Unknown"', [dv.formula1 for dv in wb["Creators"].data_validations.dataValidation])
        self.assertEqual(tpl.template_version(wb), tpl.TEMPLATE_VERSION)

    def test_repo_template_is_valid(self):
        from app.services import excel_template as tpl

        path = ROOT / "templates" / "Creator_Manager_Pro.xlsx"
        self.assertTrue(path.is_file(), "templates/Creator_Manager_Pro.xlsx must be in the repo")
        health = tpl.validate_workbook(path)
        self.assertTrue(health.ok, health.issues())
        self.assertEqual(sum(health.rows.values()), 0)

    def test_validation_reports_problems(self):
        from app.services import excel_template as tpl

        env = Env()
        self.assertTrue(tpl.validate_workbook(env.workbook).ok)
        wb = env.wb()
        wb["Creators"]["C1"] = "Country"                    # renamed column
        wb["My Assets"].title = "Assets"                     # wrong sheet name
        wb["Videos"]["A2"], wb["Videos"]["B2"], wb["Videos"]["H2"] = "VID-001", "One", "YouTube"
        wb["Videos"]["A3"], wb["Videos"]["B3"] = "VID-001", "Two"   # duplicate ID + missing platform
        wb.save(env.workbook)
        health = tpl.validate_workbook(env.workbook)
        self.assertFalse(health.ok)
        self.assertEqual(health.missing_sheets, ["My Assets"])
        self.assertEqual(health.missing_columns["Creators"], ["Creator Country"])
        self.assertEqual(health.duplicate_ids["Videos"], ["VID-001"])
        self.assertEqual(health.missing_required["Videos"], 1)
        issues = " ".join(health.issues())
        self.assertIn("Sheet 'My Assets' not found", issues)
        self.assertIn("Creator Country", issues)

    def test_not_a_workbook(self):
        from app.services import excel_template as tpl

        bad = Path(tempfile.mkdtemp()) / "bad.xlsx"
        bad.write_text("not excel")
        self.assertFalse(tpl.validate_workbook(bad).ok)
        self.assertFalse(tpl.validate_workbook(bad.with_name("missing.xlsx")).ok)


@requires_xlsx
class ValueTests(unittest.TestCase):
    def test_parsing(self):
        from app.services import excel_sync as xs

        self.assertEqual(xs.parse_count("125K"), 125_000)
        self.assertEqual(xs.parse_count("1.2M"), 1_200_000)
        self.assertEqual(xs.parse_count("9,411,839"), 9_411_839)
        self.assertIsNone(xs.parse_count("n/a"))
        self.assertEqual(xs.compact_count(125_300), "125.3K")
        self.assertEqual(xs.parse_id("Creators", "CRE-007"), 7)
        self.assertEqual(xs.parse_id("Creators", "cre-0012"), 12)
        self.assertEqual(xs.parse_id("My Assets", "A-003"), 3)
        self.assertEqual(xs.parse_id("Videos", 4), 4)
        self.assertIsNone(xs.parse_id("Videos", "abc"))
        self.assertEqual(xs.format_id("Videos", 5), "VID-005")
        spec = xs.FieldSpec("x", "X", "choice", ("Yes", "No"))
        self.assertEqual(xs.normalize(spec, "yes"), "Yes")
        self.assertEqual(xs.normalize(xs.FieldSpec("d", "D", "date"), "03/12/2026"), "2026-12-03")
        self.assertEqual(xs.normalize(xs.FieldSpec("m", "M", "money"), "$2,100.50"), "2100.5")


@requires_xlsx
class SyncTests(unittest.TestCase):
    def setUp(self):
        self.env = Env()
        self.env.seed()

    def first_sync(self):
        plan, result = self.env.sync()
        self.assertEqual({i.action for i in plan.items}, {self.env.xs.ADD_EXCEL})
        return result

    def test_first_sync_exports_tool_data(self):
        result = self.first_sync()
        self.assertEqual(len(result.applied), 4)
        creators = self.env.rows("Creators")
        self.assertEqual(creators[0][:4], ("CRE-001", "@ayesha_hair", "United States", "Instagram"))
        self.assertEqual(creators[1][6], 1_200_000)
        videos = self.env.rows("Videos")
        self.assertEqual(videos[0][:8], ("VID-001", "Braids tutorial", "CRE-001", "@ayesha_hair", "United States",
                                         "AST-001", "Hair Trends YT", "Instagram"))
        assets = self.env.rows("My Assets")
        self.assertEqual(assets[0][:6], (1, "AST-001", "Hair Trends YT", "YouTube Channel",
                                         "https://youtube.com/c/hairtrends", "Monetized"))
        wb = self.env.wb()
        link = wb["Videos"]["I2"]
        self.assertEqual(link.hyperlink.target, "https://instagram.com/p/abc")
        self.assertEqual(wb["Videos"].auto_filter.ref, "A1:P2")
        # second preview: nothing to do
        self.assertEqual(self.env.engine().preview().items, [])
        self.assertEqual(result.rows_synced, 4)

    def test_excel_edit_updates_tool_and_tool_edit_updates_excel(self):
        self.first_sync()
        before = self.env.wb()["Creators"]
        style = (before["F2"].font.name, before["F2"].border.left.style, before["G2"].number_format)
        dv_count = len(before.data_validations.dataValidation)
        self.env.edit("Creators", {"F2": "Hair Styling", "H2": "Yes", "I2": "Top creator"})
        self.env.edit("Videos", {"K2": 130_000})
        self.env.creators.update(replace(self.env.creators.get(self.env.c2.id), niche="Entertainment"))
        self.env.library.update_video(self.env.v1.id, likes=9_000)
        self.env.library.update_asset(self.env.a1.id, monthly_earnings=2500.5)
        plan, result = self.env.sync()
        directions = {(i.sheet, i.record_id): i.direction_text for i in plan.items}
        self.assertEqual(directions[("Creators", "CRE-001")], "Excel → Tool")
        self.assertEqual(directions[("Creators", "CRE-002")], "Tool → Excel")
        self.assertEqual(directions[("Videos", "VID-001")], "Both ways")
        self.assertEqual(self.env.creators.get(self.env.c1.id).niche, "Hair Styling")
        self.assertEqual(self.env.library.creator_extras()[self.env.c1.id], {"yt_status": "Yes", "notes": "Top creator"})
        self.assertEqual(self.env.library.get_video(self.env.v1.id).views, 130_000)
        wb = self.env.wb()
        self.assertEqual(wb["Creators"]["F3"].value, "Entertainment")
        self.assertEqual(wb["Videos"]["L2"].value, 9_000)
        self.assertEqual(wb["My Assets"]["H2"].value, 2500.5)
        after = wb["Creators"]
        self.assertEqual((after["F3"].font.name, after["F3"].border.left.style, after["G3"].number_format), style)
        self.assertEqual(len(after.data_validations.dataValidation), dv_count)
        self.assertEqual(self.env.engine().preview().items, [])
        # preserved DB fields not in Excel
        self.assertEqual(self.env.creators.get(self.env.c1.id).profile_url, "https://instagram.com/ayesha_hair")

    def test_new_rows_on_both_sides_get_ids(self):
        self.first_sync()
        self.env.edit("Creators", {"B4": "@new_guy", "D4": "YouTube", "G4": "68K", "C4": "Canada"})
        self.env.edit("Videos", {"B3": "Fresh video", "D3": "@new_guy", "H3": "YouTube", "G3": "Hair Trends YT"})
        self.env.add_creator("@tool_side", "TikTok")
        plan, result = self.env.sync()
        actions = sorted((i.sheet, i.action) for i in plan.items)
        self.assertIn(("Creators", self.env.xs.ADD_TOOL), actions)
        self.assertIn(("Creators", self.env.xs.ADD_EXCEL), actions)
        self.assertIn(("Videos", self.env.xs.ADD_TOOL), actions)
        handles = {c.username: c for c in self.env.creators.list_creators()}
        self.assertIn("@new_guy", handles)
        self.assertEqual(handles["@new_guy"].followers, "68K")
        creators = self.env.rows("Creators")
        self.assertEqual(creators[2][0], f"CRE-{handles['@new_guy'].id:03d}")
        self.assertEqual(creators[3][:2], (f"CRE-{handles['@tool_side'].id:03d}", "@tool_side"))
        video = [v for v in self.env.library.list_videos() if v.title == "Fresh video"][0]
        self.assertEqual(video.asset_id, self.env.a1.id)
        row = self.env.rows("Videos")[1]
        self.assertEqual(row[0], f"VID-{video.id:03d}")
        self.assertEqual(row[2], f"CRE-{handles['@new_guy'].id:03d}")
        self.assertEqual(row[5], "AST-001")
        self.env.edit("My Assets", {"C3": "Typed link", "D3": "TikTok", "E3": "https://tiktok.com/@typed"})
        self.env.sync()
        self.assertEqual(self.env.wb()["My Assets"]["E3"].hyperlink.target, "https://tiktok.com/@typed")
        self.assertEqual(self.env.engine().preview().items, [])

    def test_conflict_needs_decision_each_way(self):
        self.first_sync()
        xs = self.env.xs
        self.env.edit("Creators", {"C2": "Canada"})
        self.env.creators.update(replace(self.env.creators.get(self.env.c1.id), country="Pakistan"))
        plan = self.env.engine().preview()
        self.assertEqual([(i.action, i.record_id) for i in plan.items], [(xs.CONFLICT, "CRE-001")])
        change = plan.items[0].fields[0]
        self.assertEqual((change.excel, change.tool), ("Canada", "Pakistan"))
        self.assertTrue(plan.items[0].needs_decision)
        # undecided -> skipped, nothing overwritten, conflict comes back
        _, result = self.env.sync()
        self.assertEqual(len(result.skipped), 1)
        self.assertEqual(self.env.creators.get(self.env.c1.id).country, "Pakistan")
        self.assertEqual(self.env.wb()["Creators"]["C2"].value, "Canada")
        self.assertEqual([i.action for i in self.env.engine().preview().items], [xs.CONFLICT])
        # keep tool
        self.env.sync(lambda item: xs.KEEP_TOOL)
        self.assertEqual(self.env.wb()["Creators"]["C2"].value, "Pakistan")
        self.assertEqual(self.env.engine().preview().items, [])
        # keep excel
        self.env.edit("Creators", {"C2": "Mexico"})
        self.env.creators.update(replace(self.env.creators.get(self.env.c1.id), country="Brazil"))
        self.env.sync(lambda item: xs.KEEP_EXCEL)
        self.assertEqual(self.env.creators.get(self.env.c1.id).country, "Mexico")
        self.assertEqual(self.env.engine().preview().items, [])

    def test_rows_deleted_in_excel_are_not_deleted_silently(self):
        self.first_sync()
        xs = self.env.xs
        clear_row(self.env, "Creators", 3)
        plan, result = self.env.sync()
        self.assertEqual([(i.action, i.decision) for i in plan.items], [(xs.MISSING_EXCEL, xs.SKIP)])
        self.assertIsNotNone(self.env.creators.get(self.env.c2.id))
        self.assertEqual(self.env.engine().preview().items[0].action, xs.MISSING_EXCEL)
        # restore
        self.env.sync(lambda item: xs.RESTORE_EXCEL)
        self.assertIn("@zain_clips", [r[1] for r in self.env.rows("Creators")])
        self.assertEqual(self.env.engine().preview().items, [])
        # delete again, this time delete from the tool explicitly
        wb = self.env.wb()
        row = [r for r in range(2, 6) if wb["Creators"].cell(row=r, column=2).value == "@zain_clips"][0]
        clear_row(self.env, "Creators", row)
        self.env.sync(lambda item: xs.DELETE_TOOL)
        self.assertIsNone(self.env.creators.get(self.env.c2.id))
        self.assertEqual(self.env.engine().preview().items, [])

    def test_record_deleted_in_tool(self):
        self.first_sync()
        xs = self.env.xs
        self.env.library.delete_video(self.env.v1.id)
        plan = self.env.engine().preview()
        self.assertEqual([(i.action, i.decision) for i in plan.items], [(xs.MISSING_TOOL, xs.SKIP)])
        self.env.sync(lambda item: xs.DELETE_EXCEL)
        self.assertEqual(self.env.rows("Videos"), [])
        self.assertEqual(self.env.engine().preview().items, [])

    def test_restore_to_tool(self):
        self.first_sync()
        xs = self.env.xs
        self.env.library.delete_asset(self.env.a1.id)
        self.env.sync(lambda item: xs.RESTORE_TOOL if item.action == xs.MISSING_TOOL else None)
        assets = self.env.library.list_assets()
        self.assertEqual(len(assets), 1)
        self.assertEqual(self.env.rows("My Assets")[0][1], f"AST-{assets[0].id:03d}")

    def test_duplicates_are_prevented(self):
        self.first_sync()
        xs = self.env.xs
        self.env.edit("Creators", {"B4": "AYESHA_HAIR", "D4": "Instagram"})   # same platform + handle, no ID
        plan = self.env.engine().preview()
        self.assertEqual([(i.action, i.choices) for i in plan.items], [(xs.DUPLICATE, (xs.SKIP,))])
        self.env.sync()
        self.assertEqual(len(self.env.creators.list_creators()), 2)
        clear_row(self.env, "Creators", 4)
        # a tool creator not yet in Excel + the same creator typed into Excel without an ID
        other = self.env.add_creator("@tool_dup", "TikTok")
        self.env.edit("Creators", {"B4": "@Tool_Dup", "D4": "TikTok"})
        plan = self.env.engine().preview()
        self.assertEqual([i.action for i in plan.items], [xs.DUPLICATE])      # no "Add to Excel" either
        plan, _ = self.env.sync(match_ids_only=False)
        self.assertEqual([i.action for i in plan.items], [xs.LINK])
        self.assertEqual(len(self.env.creators.list_creators()), 3)
        self.assertEqual(self.env.wb()["Creators"]["A4"].value, f"CRE-{other.id:03d}")

    def test_duplicate_ids_in_excel(self):
        self.first_sync()
        self.env.edit("Creators", {"A4": "CRE-001", "B4": "@other", "D4": "TikTok"})
        plan = self.env.engine().preview()
        self.assertIn(self.env.xs.DUPLICATE, [i.action for i in plan.items])
        self.env.sync()
        self.assertEqual(len(self.env.creators.list_creators()), 2)

    def test_locked_workbook(self):
        xs = self.env.xs
        plan = self.env.engine().preview()
        with mock.patch("builtins.open", side_effect=PermissionError("locked")):
            with self.assertRaises(xs.WorkbookLockedError) as caught:
                self.env.engine().apply(plan)
        self.assertIn("Close the workbook in Excel", str(caught.exception))
        self.assertEqual(self.env.rows("Creators"), [])

    @unittest.skipUnless(sys.platform == "win32", "Windows byte-range lock")
    def test_locked_workbook_real_lock(self):
        import msvcrt

        xs = self.env.xs
        handle = os.open(self.env.workbook, os.O_RDWR)
        try:
            msvcrt.locking(handle, msvcrt.LK_NBLCK, os.path.getsize(self.env.workbook))
            with self.assertRaises(xs.WorkbookLockedError):
                self.env.engine().preview()
        finally:
            os.lseek(handle, 0, 0)
            msvcrt.locking(handle, msvcrt.LK_UNLCK, os.path.getsize(self.env.workbook))
            os.close(handle)

    def test_save_failure_restores_database(self):
        self.first_sync()
        self.env.edit("Creators", {"F2": "Changed"})
        engine = self.env.engine()
        plan = engine.preview()
        with mock.patch.object(engine, "_save", side_effect=self.env.xs.WorkbookLockedError("locked")):
            with self.assertRaises(self.env.xs.WorkbookLockedError):
                engine.apply(plan)
        self.assertEqual(self.env.creators.get(self.env.c1.id).niche, "Hair")

    def test_stale_preview(self):
        engine = self.env.engine()
        plan = engine.preview()
        self.env.edit("Creators", {"B9": "@late"})
        with self.assertRaises(self.env.xs.StalePreviewError):
            engine.apply(plan)

    def test_missing_column_and_wrong_sheet(self):
        self.first_sync()
        wb = self.env.wb()
        wb["Creators"]["F1"] = "Category"
        wb["My Assets"].title = "Assets"
        wb.save(self.env.workbook)
        plan = self.env.engine().preview()
        self.assertIn("Niche", plan.blocked["Creators"])
        self.assertIn("not found", plan.blocked["My Assets"])
        # preserve structure off -> missing column added back at the end
        plan, result = self.env.sync(preserve_structure=False)
        headers = [c.value for c in self.env.wb()["Creators"][1]]
        self.assertIn("Niche", headers)
        self.assertEqual(headers[-1], "Niche")

    def test_backups_and_history(self):
        _, result = self.env.sync()
        self.assertTrue(Path(result.backup_workbook).is_file())
        self.assertTrue(Path(result.backup_database).is_file())
        self.assertEqual(Path(result.backup_workbook).parent, self.env.dir / "excel_backups")
        history = self.env.rows("Sync History")
        self.assertEqual(len(history), 5)          # 4 changes + summary row
        self.assertEqual(history[0][0], "SYN-0001")
        self.assertEqual(history[-1][4], "Sync")
        logged = self.env.library.list_sync()
        self.assertEqual(logged[0].source, "Excel Sync")
        self.assertIn("SYN-0001", logged[0].details)
        self.env.edit("Creators", {"F2": "New"})
        _, second = self.env.sync()
        self.assertEqual(second.sync_id, "SYN-0002")
        _, none = self.env.sync(backup_before_sync=False, log_history=False)
        self.assertEqual(none.backup_workbook, "")
        self.assertEqual(len(self.env.rows("Sync History")), 7)

    def test_tool_signature_and_sub_plan(self):
        xs = self.env.xs
        before = xs.tool_signature(self.env.creators, self.env.library)
        self.env.library.update_video(self.env.v1.id, likes=1)
        self.assertNotEqual(before, xs.tool_signature(self.env.creators, self.env.library))
        plan = self.env.engine().preview()
        part = xs.sub_plan(plan, ("Creators",))
        self.assertEqual({i.sheet for i in part.items}, {"Creators"})
        self.assertEqual(xs.needs_review(part.items), [])

    def test_state_round_trip(self):
        xs = self.env.xs
        state = xs.SyncState.load(self.env.dir)
        self.assertEqual(state.workbook, "")
        state.workbook = str(self.env.workbook)
        state.auto["Videos"] = True
        state.rules["add_new_rows"] = False
        _, result = self.env.sync()
        state.record_result(result)
        state.save(self.env.dir)
        loaded = xs.SyncState.load(self.env.dir)
        self.assertEqual(loaded.workbook, str(self.env.workbook))
        self.assertTrue(loaded.auto["Videos"])
        self.assertFalse(loaded.rules["add_new_rows"])
        self.assertEqual(loaded.last_status, "Success")
        self.assertEqual(loaded.rows_synced, 4)
        self.assertTrue(loaded.activity)


@requires_qt
class ExcelSyncPageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def make_page(self, env):
        from app.pages.excel_sync import ExcelSyncPage

        return ExcelSyncPage(env.dir, env.creators, env.library)

    def test_page_flow_and_persistence(self):
        env = Env()
        env.seed()
        page = self.make_page(env)
        self.assertEqual(page.stats["workbook"].value.text(), "Not connected")
        self.assertFalse(page.run_button.isEnabled())
        page.set_workbook(env.workbook)
        self.assertEqual(page.stats["workbook"].value.text(), "Connected")
        self.assertEqual(page.stats["sheets"].value.text(), "4")
        self.assertEqual(page.sheet_rows["Creators"].mapping.text(), "Mapped")
        self.assertEqual(len(page.plan.items), 4)
        # first Run Sync only previews, second applies
        self.assertIsNone(page.run_sync())
        self.assertEqual(page.run_button.text(), "Apply Sync")
        result = page.run_sync()
        self.assertIsNotNone(result)
        self.assertEqual(page.stats["last"].value.text(), "Success")
        self.assertEqual(page.stats["rows"].value.text(), "4")
        self.assertEqual(page.sheet_rows["Creators"].rows.text(), "2 rows")
        self.assertEqual(page.details["status"].pill.text(), "Healthy")
        self.assertTrue(page.health_rows[0].text.text().startswith("Required sheets found"))
        page.set_auto("Creators", True)
        page.rule_tiles["add_new_rows"].check.setChecked(False)
        page.deleteLater()
        again = self.make_page(env)  # "restart": state comes back from disk
        self.assertEqual(again.state.workbook, str(env.workbook))
        self.assertTrue(again.sheet_rows["Creators"].toggle.isChecked())
        self.assertFalse(again.rule_tiles["add_new_rows"].check.isChecked())
        self.assertEqual(again.stats["last"].value.text(), "Success")
        self.assertIn("Auto Update", again.details["mode"].value.text())

    def test_conflict_preview_and_decision(self):
        from app.widgets.excel_sync import DecisionCombo

        env = Env()
        env.seed()
        page = self.make_page(env)
        page.set_workbook(env.workbook)
        page.run_sync(apply_now=True)
        env.edit("Creators", {"C2": "Canada"})
        env.creators.update(replace(env.creators.get(env.c1.id), country="Pakistan"))
        page.refresh(preview=True)
        self.assertEqual(page.plan.items[0].action, env.xs.CONFLICT)
        combos = page.findChildren(DecisionCombo)
        self.assertTrue(combos)
        combo = combos[0]
        self.assertEqual(combo.currentText(), "Needs decision")
        combo.setCurrentIndex(combo.findData(env.xs.KEEP_EXCEL))
        page.run_sync(apply_now=True)
        self.assertEqual(env.creators.get(env.c1.id).country, "Canada")

    def test_locked_file_shows_clear_error(self):
        env = Env()
        env.seed()
        page = self.make_page(env)
        page.set_workbook(env.workbook)
        with mock.patch("app.services.excel_sync.ensure_writable",
                        side_effect=env.xs.WorkbookLockedError(env.xs.LOCKED_MESSAGE)), \
                mock.patch("app.pages.excel_sync.QMessageBox.warning") as warning:
            self.assertIsNone(page.run_sync(apply_now=True))
        self.assertTrue(warning.called)
        self.assertIn("Close the workbook in Excel", page.banner_text.text())
        self.assertEqual(page.state.last_status, "Failed")

    def test_validate_template_and_health(self):
        env = Env()
        page = self.make_page(env)
        page.set_workbook(env.workbook)
        self.assertTrue(page.validate_template().ok)
        wb = env.wb()
        wb["Videos"]["J1"] = "Category"
        wb["Creators"].title = "People"
        wb.save(env.workbook)
        health = page.validate_template()
        self.assertFalse(health.ok)
        self.assertEqual(page.sheet_rows["Creators"].mapping.text(), "Not found")
        self.assertEqual(page.sheet_rows["Videos"].mapping.text(), "Missing columns")
        self.assertIn("Niche", page.health_issues.text())
        self.assertEqual(page.stats["sheets"].value.text(), "2")

    def test_auto_update_on_file_change(self):
        env = Env()
        env.seed()
        page = self.make_page(env)
        page.set_workbook(env.workbook)
        page.run_sync(apply_now=True)
        page.set_auto("Creators", True)
        env.edit("Creators", {"F2": "Auto niche"})
        result = page.auto_check()
        self.assertIsNotNone(result)
        self.assertEqual(env.creators.get(env.c1.id).niche, "Auto niche")
        # a conflict is never auto-resolved
        env.edit("Creators", {"C2": "Canada"})
        env.creators.update(replace(env.creators.get(env.c1.id), country="Pakistan"))
        self.assertIsNone(page.auto_check())
        self.assertEqual(env.creators.get(env.c1.id).country, "Pakistan")
        self.assertIn("need your decision", page.banner_text.text())
        # a row deleted in Excel stays a pending decision, but other safe changes still auto-sync
        env.sync(lambda item: env.xs.KEEP_TOOL)
        page._remember_signatures()
        clear_row(env, "Creators", 3)
        env.edit("Creators", {"I2": "Auto note"})
        history_before = len(env.rows("Sync History"))
        self.assertIsNotNone(page.auto_check())
        self.assertEqual(env.library.creator_extras()[env.c1.id]["notes"], "Auto note")
        self.assertIsNotNone(env.creators.get(env.c2.id))
        self.assertEqual([i.action for i in env.engine().preview().items], [env.xs.MISSING_EXCEL])
        self.assertEqual(len(env.rows("Sync History")), history_before + 2)   # 1 change + summary, no skip row
        env.sync(lambda item: env.xs.RESTORE_EXCEL)
        page._remember_signatures()
        # tool-side change on an auto sheet is pushed to Excel
        env.creators.update(replace(env.creators.get(env.c2.id), niche="Auto tool"))
        self.assertIsNotNone(page.auto_check())
        row = [r for r in env.rows("Creators") if r[1] == "@zain_clips"][0]
        self.assertEqual(row[5], "Auto tool")

    def test_export_backup_and_create_workbook(self):
        env = Env()
        page = self.make_page(env)
        target = env.dir / "new" / "Fresh.xlsx"
        target.parent.mkdir()
        with mock.patch("app.pages.excel_sync.QFileDialog.getSaveFileName", return_value=(str(target), "")):
            page.create_workbook()
        self.assertTrue(target.is_file())
        self.assertEqual(page.state.workbook, str(target))
        backup = env.dir / "copy.xlsx"
        with mock.patch("app.pages.excel_sync.QFileDialog.getSaveFileName", return_value=(str(backup), "")):
            page.export_backup()
        self.assertTrue(backup.is_file())
        self.assertEqual(page.state.last_backup, str(backup))

    def test_layout_widths(self):
        env = Env()
        page = self.make_page(env)
        for width in (900, 1100, 1280, 1600):
            page.resize(width, 1200)
            page._apply_layout(width)
            self.app.processEvents()
        page._apply_layout(1600)
        self.assertTrue(page._layout_mode.startswith("True"))
        page._apply_layout(1000)
        self.assertTrue(page._layout_mode.startswith("False"))


if __name__ == "__main__":
    unittest.main()
