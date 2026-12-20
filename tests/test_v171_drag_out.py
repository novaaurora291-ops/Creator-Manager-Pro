"""Tests for v1.57.0 drag a downloaded video out of the creator page (in-app browser).

- app.services.video_marks: ``parse_grip`` (the overlay's grip() result), ``hold_js`` / ``note_js`` /
  ``drag_problem_text`` (one text for every ``drag_files.file_problem`` reason), ``library_index`` carries the newest
  downloaded file's ``path``, the injected overlay script has the grip / hold / note parts.
- app.widgets.video_marks: ``drag_preview`` picture, VideoMarksController with a fake web view + fake container:
  grip CSS px -> global Qt rect, the invisible DragGrip window shown / hidden, the fast grip timer only while a
  Downloaded mark is on the page, ``drag_path`` / ``start_drag`` (missing file -> in-page message, no drag; a real
  file -> start_file_drag + fileDragged).

Every temporary file / folder is made under this module's own ``cmp_tests_v171_*`` folder and removed afterwards.
"""

import os as _cmp_os  # cmp_* temp folders of this module are removed when the tests end
import sys as _cmp_sys
_cmp_sys.path.insert(0, _cmp_os.path.dirname(_cmp_os.path.abspath(__file__)))
import _temp_cleanup  # noqa: E402,F401
import os

os.environ.setdefault("CMP_DEMO_DATA", "1")

import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
_TEMP = tempfile.TemporaryDirectory(prefix="cmp_tests_v171_", ignore_cleanup_errors=True)
_OLD_DATA_DIR = None

try:
    from PySide6.QtCore import QPoint, QRect, Qt
    from PySide6.QtGui import QColor, QPixmap
    from PySide6.QtWidgets import QApplication, QWidget

    QT_ERROR = ""
except ImportError as error:  # pragma: no cover
    QT_ERROR = str(error)

requires_qt = unittest.skipIf(bool(QT_ERROR), f"Qt not available on this machine: {QT_ERROR}")


def setUpModule():
    # set here (not at import) so another module's import-time CMP_DATA_DIR is restored exactly after this module
    global _OLD_DATA_DIR
    _OLD_DATA_DIR = os.environ.get("CMP_DATA_DIR")
    os.environ["CMP_DATA_DIR"] = _TEMP.name


def tearDownModule():
    import gc
    import time

    if not QT_ERROR and QApplication.instance() is not None:
        from PySide6.QtCore import QCoreApplication, QEvent

        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    gc.collect()
    if _OLD_DATA_DIR is None:
        os.environ.pop("CMP_DATA_DIR", None)
    else:
        os.environ["CMP_DATA_DIR"] = _OLD_DATA_DIR
    for _ in range(10):
        shutil.rmtree(_TEMP.name, ignore_errors=True)
        if not os.path.exists(_TEMP.name):
            break
        gc.collect()
        time.sleep(0.3)
    _TEMP.cleanup()


def _app():
    return QApplication.instance() or QApplication(sys.argv[:1])


def _scratch(case: unittest.TestCase) -> str:
    """A folder inside the module temp folder, removed when the test ends."""
    folder = tempfile.mkdtemp(prefix="cmp_drag_", dir=_TEMP.name)
    case.addCleanup(shutil.rmtree, folder, True)
    return folder


class _Rec:
    def __init__(self, url, download_status="Pending", upload_status="Pending", downloaded_at="", uploaded_at="",
                 local_path=""):
        self.url, self.download_status, self.upload_status = url, download_status, upload_status
        self.downloaded_at, self.uploaded_at, self.local_path = downloaded_at, uploaded_at, local_path


GRIP = {"k": "youtube:aaaaaaaaaaa", "l": 100, "t": 50, "w": 30, "h": 30, "cl": 10, "ct": 20, "cw": 200, "ch": 350,
        "iw": 800}


class ParseGripTests(unittest.TestCase):
    def test_valid_shapes(self):
        from app.services.video_marks import parse_grip

        expected = {"key": "youtube:aaaaaaaaaaa", "l": 100.0, "t": 50.0, "w": 30.0, "h": 30.0, "cl": 10.0,
                    "ct": 20.0, "cw": 200.0, "ch": 350.0, "iw": 800.0}
        self.assertEqual(parse_grip(json.dumps(GRIP)), expected)
        self.assertEqual(parse_grip(json.dumps(json.dumps(GRIP))), expected)   # the plugin may quote it again
        self.assertEqual(parse_grip(dict(GRIP)), expected)
        partial = dict(GRIP, cl="x", ct=None)
        partial.pop("ch")
        got = parse_grip(partial)
        self.assertEqual((got["cl"], got["ct"], got["ch"]), (0.0, 0.0, 0.0))   # bad / missing numbers -> 0

    def test_no_grip(self):
        from app.services.video_marks import parse_grip

        for result in (None, "", "''", "not json", "[1, 2]", 42, json.dumps(dict(GRIP, k="nokey")),
                       json.dumps(dict(GRIP, k="")), json.dumps(dict(GRIP, w=0)), json.dumps(dict(GRIP, h=-3)),
                       json.dumps(dict(GRIP, iw=0))):
            self.assertIsNone(parse_grip(result), repr(result))


class ScriptTextTests(unittest.TestCase):
    def test_hold_and_note_js(self):
        from app.services import video_marks as vm

        self.assertEqual(vm.hold_js("youtube:abc"),
                         'window.__cmpMarks && window.__cmpMarks.holdGrip && window.__cmpMarks.holdGrip("youtube:abc");')
        self.assertIn('holdGrip("")', vm.hold_js(""))
        script = vm.note_js('It\'s "gone" \u2013 </script>')
        self.assertTrue(script.startswith("window.__cmpMarks && window.__cmpMarks.note("))
        self.assertIn('\\"gone\\"', script)          # quotes escaped by json
        self.assertIn("\\u2013", script)             # ASCII only
        self.assertTrue(script.isascii())
        self.assertIn('note("5")', vm.note_js(5))

    def test_drag_problem_text(self):
        from app.services import drag_files
        from app.services import video_marks as vm

        for reason in (drag_files.MISSING, drag_files.NOT_DONE, drag_files.PARTIAL, drag_files.EMPTY):
            self.assertIn(reason, vm.DRAG_PROBLEMS)
            self.assertNotEqual(vm.drag_problem_text(reason), "This video can't be dragged")
        self.assertIn("not found", vm.drag_problem_text(drag_files.MISSING))
        self.assertEqual(vm.drag_problem_text("weird"), "This video can't be dragged")

    def test_overlay_script_parts(self):
        from app.services import video_marks as vm

        self.assertIn("__cmpMarks.grip()", vm.GRIP_JS)
        for part in ("M.grip = ", "M.holdGrip = ", "M.note = ", "'cmp-grip'", "cmp-hov cmp-grip", ".cmp-grip{",
                     "#cmp-note{", "move: [", "M.hold && M.els[M.hold]", "if (M.hold) { return; }", "'cmp-note']"):
            self.assertIn(part, vm.MARKS_JS, part)
        self.assertNotIn("innerHTML", vm.MARKS_JS)


class LibraryPathTests(unittest.TestCase):
    def test_newest_download_path(self):
        from app.services.video_marks import library_index

        index = library_index([
            _Rec("https://www.youtube.com/shorts/aaaaaaaaaaa", "Downloaded", downloaded_at="2026-12-10T10:00:00",
                 local_path="C:/v/old.mp4"),
            _Rec("https://youtu.be/aaaaaaaaaaa", "Downloaded", downloaded_at="2026-12-14T10:00:00",
                 local_path="C:/v/new.mp4"),
            _Rec("https://www.youtube.com/watch?v=aaaaaaaaaaa", "Downloaded", downloaded_at="2026-12-12T10:00:00",
                 local_path="C:/v/middle.mp4"),
            _Rec("https://www.youtube.com/shorts/bbbbbbbbbbb", "Downloaded", local_path="C:/v/b.mp4"),
            _Rec("https://www.youtube.com/shorts/ccccccccccc", upload_status="Uploaded", uploaded_at="2026-12-13"),
            _Rec("https://www.youtube.com/shorts/ddddddddddd", "Downloading", local_path="C:/v/d.part"),
        ])
        self.assertEqual(index["youtube:aaaaaaaaaaa"]["path"], "C:/v/new.mp4")
        self.assertEqual(index["youtube:aaaaaaaaaaa"]["downloaded_at"], "2026-12-14T10:00:00")
        self.assertEqual(index["youtube:bbbbbbbbbbb"]["path"], "C:/v/b.mp4")          # no date: still its file
        self.assertNotIn("path", index["youtube:ccccccccccc"])                         # never downloaded
        self.assertNotIn("path", index["youtube:ddddddddddd"])                         # still downloading

    def test_dated_row_beats_undated_path(self):
        from app.services.video_marks import library_index

        index = library_index([
            _Rec("https://www.youtube.com/shorts/aaaaaaaaaaa", "Downloaded", local_path="C:/v/undated.mp4"),
            _Rec("https://www.youtube.com/shorts/aaaaaaaaaaa", "Downloaded", downloaded_at="2026-12-14",
                 local_path="C:/v/dated.mp4"),
        ])
        self.assertEqual(index["youtube:aaaaaaaaaaa"]["path"], "C:/v/dated.mp4")


@requires_qt
class DragPreviewTests(unittest.TestCase):
    def test_preview_with_and_without_thumb(self):
        _app()
        from app.widgets.video_marks import drag_preview

        plain = drag_preview(None, "a_very_long_video_file_name_that_needs_eliding_1234567890.mp4")
        self.assertEqual(plain.width(), 150)
        self.assertFalse(plain.isNull())
        thumb = QPixmap(200, 360)
        thumb.fill(QColor(200, 30, 30))
        shot = drag_preview(thumb, "clip.mp4")
        self.assertEqual(shot.width(), 150)
        self.assertGreater(shot.height(), plain.height() + 100)                       # the thumbnail is on it
        self.assertEqual(drag_preview(QPixmap(), "x.mp4").height(), plain.height())   # null thumb = no picture


@requires_qt
class ControllerDragTests(unittest.TestCase):
    class FakeView:
        def __init__(self):
            self.scripts = []
            self.reply = ""

        def runJavaScript(self, script, callback=None):
            self.scripts.append(script)
            if callback is not None:
                callback(self.reply)

    class FakePanel(QWidget):
        def __init__(self):
            super().__init__()
            self.view = ControllerDragTests.FakeView()
            self.container = QWidget(self)           # the native browser surface's host
            self.container.setGeometry(20, 30, 400, 300)

        def page_ready(self):
            return True

    def _controller(self, library=None):
        _app()
        from app.widgets.video_marks import VideoMarksController

        panel = self.FakePanel()
        panel.resize(500, 400)
        panel.move(100, 50)
        self.addCleanup(panel.deleteLater)
        controller = VideoMarksController(panel)
        controller.library = lambda: dict(library or {})
        controller.enabled = True
        self.addCleanup(controller.end)
        return panel, controller

    def test_to_global_maps_css_px(self):
        panel, controller = self._controller()
        panel.show()
        self.addCleanup(panel.hide)
        origin = panel.container.mapToGlobal(QPoint(0, 0))
        # page 800 CSS px wide in a 400 px container: scale 0.5
        self.assertEqual(controller.to_global(100, 50, 30, 30, 800),
                         QRect(origin.x() + 50, origin.y() + 25, 15, 15))
        self.assertEqual(controller.to_global(0, 0, 1, 1, 400).size().width(), 1)     # never 0 px
        self.assertIsNone(controller.to_global(1, 1, 1, 1, 0))
        panel.container.resize(5, 300)
        self.assertIsNone(controller.to_global(1, 1, 1, 1, 800))                        # no surface yet
        panel.container = None
        self.assertIsNone(controller.to_global(1, 1, 1, 1, 800))

    def test_grip_found_shows_and_hides_handle(self):
        panel, controller = self._controller()
        panel.show()
        self.addCleanup(panel.hide)
        panel.view.reply = json.dumps(GRIP)
        controller.poll_drag()
        handle = controller.handle_widget()
        self.assertTrue(handle.isVisible())
        self.assertEqual(handle.key, "youtube:aaaaaaaaaaa")
        self.assertEqual(handle.card["cw"], 200.0)
        self.assertEqual(handle.geometry(), controller.to_global(100, 50, 30, 30, 800))
        self.assertIn("grip()", panel.view.scripts[-1])
        self.assertFalse(controller._drag_busy)
        panel.view.reply = ""                       # grip gone (mouse left the card)
        controller.poll_drag()
        self.assertFalse(handle.isVisible())
        self.assertIn('holdGrip("")', panel.view.scripts[-1])                      # page hover released
        panel.hide()
        panel.view.reply = json.dumps(GRIP)
        count = len(panel.view.scripts)
        controller.poll_drag()                      # hidden page: no script, no handle
        self.assertEqual(len(panel.view.scripts), count)
        self.assertFalse(handle.isVisible())

    def test_drag_timer_only_with_downloaded_marks(self):
        from app.services import video_marks as vm

        _panel, controller = self._controller()
        controller.sent = {"youtube:a": {"s": vm.NEW}, "youtube:b": {"s": ""}}
        controller._update_drag_timer()
        self.assertFalse(controller.drag_timer.isActive())
        controller.sent["youtube:c"] = {"s": vm.DOWNLOADED}
        controller._update_drag_timer()
        self.assertTrue(controller.drag_timer.isActive())
        controller.sent = {"youtube:c": {"s": vm.DONE}}
        controller._update_drag_timer()
        self.assertTrue(controller.drag_timer.isActive())
        controller.end()
        self.assertFalse(controller.drag_timer.isActive())

    def test_drag_path_and_missing_file_message(self):
        from app.services import video_marks as vm

        folder = _scratch(self)
        good = os.path.join(folder, "clip.mp4")
        with open(good, "wb") as handle:
            handle.write(b"\0" * 64)
        gone = os.path.join(folder, "moved.mp4")
        library = {"youtube:good": {"downloaded": True, "path": good},
                   "youtube:gone": {"downloaded": True, "path": gone},
                   "youtube:busy": {"downloaded": False, "downloading": True}}
        panel, controller = self._controller(library)
        self.assertEqual(controller.drag_path("youtube:good"), (good, ""))
        self.assertEqual(controller.drag_path("youtube:gone"), (gone, "missing"))
        self.assertEqual(controller.drag_path("youtube:busy"), ("", "not_done"))
        self.assertEqual(controller.drag_path("youtube:unknown"), ("", "not_done"))
        dragged = []
        controller.fileDragged.connect(lambda *args: dragged.append(args))
        self.assertIsNone(controller.start_drag("youtube:gone"))
        self.assertEqual(panel.view.scripts[-1], vm.note_js(vm.drag_problem_text("missing")))
        self.assertEqual(dragged, [])
        self.assertFalse(controller.dragging)

    def test_start_drag_real_file(self):
        import app.widgets.download_ui as download_ui

        folder = _scratch(self)
        good = os.path.join(folder, "clip.mp4")
        with open(good, "wb") as handle:
            handle.write(b"\0" * 64)
        _panel, controller = self._controller({"youtube:good": {"downloaded": True, "path": good}})
        calls = []

        def fake_drag(source, paths, pixmap=None):
            calls.append((source, paths, pixmap.width() if pixmap is not None else 0, controller.dragging))
            return Qt.DropAction.CopyAction

        original = download_ui.start_file_drag
        download_ui.start_file_drag = fake_drag
        self.addCleanup(setattr, download_ui, "start_file_drag", original)
        dragged = []
        controller.fileDragged.connect(lambda *args: dragged.append(args))
        action = controller.start_drag("youtube:good", None, None)
        self.assertEqual(action, Qt.DropAction.CopyAction)
        self.assertEqual(calls[0][1], [os.path.normpath(good)])
        self.assertEqual(calls[0][2], 150)            # drag picture
        self.assertTrue(calls[0][3])                  # dragging while the drag runs
        self.assertFalse(controller.dragging)
        self.assertEqual(dragged, [("youtube:good", True)])
        download_ui.start_file_drag = lambda *_args, **_kw: Qt.DropAction.IgnoreAction
        controller.start_drag("youtube:good")
        self.assertEqual(dragged[-1], ("youtube:good", False))   # dropped nowhere


# ====================================================================== v1.59.1 caption copy, Explorer-like data, dialog
class CaptionIndexTests(unittest.TestCase):
    def test_library_index_keeps_caption_and_title(self):
        from app.services import video_marks as vm

        rec = _Rec("https://www.youtube.com/shorts/abcdefghijk", "Downloaded", "", "2026-12-20T10:00:00", "",
                   "C:/x/a.mp4")
        rec.caption_text = "Final caption #shorts"
        rec.title = "Title"
        entry = vm.library_index([rec])["youtube:abcdefghijk"]
        self.assertEqual((entry["caption"], entry["title"]), ("Final caption #shorts", "Title"))


@requires_qt
class CaptionCopyTests(unittest.TestCase):
    _controller = ControllerDragTests._controller
    FakePanel = ControllerDragTests.FakePanel
    def test_drag_copies_caption_first(self):
        import app.widgets.download_ui as download_ui
        from PySide6.QtGui import QGuiApplication

        folder = _scratch(self)
        good = os.path.join(folder, "clip.mp4")
        with open(good, "wb") as handle:
            handle.write(b"\0" * 64)
        with open(os.path.join(folder, "clip.txt"), "w", encoding="utf-8") as handle:
            handle.write("Sidecar caption")
        library = {"youtube:cap": {"downloaded": True, "path": good, "caption": "Saved caption", "title": "T"},
                   "youtube:side": {"downloaded": True, "path": good, "caption": "", "title": "T"},
                   "youtube:title": {"downloaded": True, "path": os.path.join(folder, "none.mp4"), "caption": "",
                                     "title": "Only title"}}
        panel, controller = self._controller(library)
        self.assertEqual(controller.drag_caption("youtube:cap", good), "Saved caption")
        self.assertEqual(controller.drag_caption("youtube:side", good), "Sidecar caption")
        self.assertEqual(controller.drag_caption("youtube:title", os.path.join(folder, "none.mp4")), "Only title")
        seen = []
        original = download_ui.start_file_drag
        download_ui.start_file_drag = lambda *a, **k: seen.append(QGuiApplication.clipboard().text()) or \
            Qt.DropAction.CopyAction
        self.addCleanup(setattr, download_ui, "start_file_drag", original)
        QGuiApplication.clipboard().setText("old")
        controller.start_drag("youtube:cap")
        self.assertEqual(seen, ["Saved caption"])                 # on the clipboard before the drop
        self.assertEqual(controller.last_drag["caption"], "Saved caption")
        self.assertIn(vm_note("Caption copied"), panel.view.scripts)


def vm_note(text):
    from app.services import video_marks as vm

    return vm.note_js(text)


@requires_qt
class ExplorerLikeDragTests(unittest.TestCase):
    def test_files_only_and_kept_alive(self):
        _app()
        from unittest import mock

        from PySide6.QtGui import QDrag

        import app.widgets.download_ui as download_ui

        source = QWidget()
        self.addCleanup(source.deleteLater)
        before = len(download_ui._LIVE_DRAGS)
        with mock.patch.object(QDrag, "exec", return_value=Qt.DropAction.CopyAction):
            action = download_ui.start_file_drag(source, [r"C:\\x\\clip.mp4"])
        self.assertEqual(action, Qt.DropAction.CopyAction)
        self.assertEqual(len(download_ui._LIVE_DRAGS), before + 1)
        _drag, mime = download_ui._LIVE_DRAGS[-1]
        self.assertTrue(mime.hasUrls())
        self.assertNotIn("text/plain", mime.formats())         # files only, like Explorer
        download_ui._LIVE_DRAGS.clear()


@requires_qt
class MarkUploadedDialogTests(unittest.TestCase):
    def test_dialog_parts_and_answers(self):
        _app()
        from PySide6.QtCore import QTimer

        from app.widgets.drag_confirm import MarkUploadedDialog, ask_mark_uploaded

        dialog = MarkUploadedDialog(None, r"C:\\v\\My video.mp4", QPixmap(40, 70), True)
        self.addCleanup(dialog.deleteLater)
        self.assertEqual(dialog.windowTitle(), "Mark as Uploaded? - Creator Manager Pro")
        self.assertFalse(dialog.caption_chip.isHidden())
        self.assertIn("My video", dialog.name_label.toolTip())
        self.assertTrue(dialog.yes_button.isDefault())
        self.assertFalse(dialog.dont_ask)
        no_caption = MarkUploadedDialog(None, "", None, False)
        self.addCleanup(no_caption.deleteLater)
        self.assertTrue(no_caption.caption_chip.isHidden())

        def answer(yes, dont):
            def run():
                for widget in QApplication.topLevelWidgets():
                    if isinstance(widget, MarkUploadedDialog) and widget.isVisible():
                        if dont:
                            widget.dont_ask_box.setChecked(True)
                        (widget.yes_button if yes else widget.no_button).click()
            QTimer.singleShot(150, run)

        answer(True, True)
        self.assertEqual(ask_mark_uploaded(None, "a.mp4"), (True, True))
        answer(False, False)
        self.assertEqual(ask_mark_uploaded(None, "a.mp4"), (False, False))


if __name__ == "__main__":
    unittest.main()
