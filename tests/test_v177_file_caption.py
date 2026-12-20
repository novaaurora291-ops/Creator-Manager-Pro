"""v1.59.3 Clipro "General Download Settings" in Settings > Download: File Format, Caption Length, Limit Hashtags,
Remove @mention (app/services/caption_format.py) + the asset chooser's "Saves to" folder."""

import os as _cmp_os  # cmp_* temp folders of this module are removed when the tests end
import sys as _cmp_sys

_cmp_sys.path.insert(0, _cmp_os.path.dirname(_cmp_os.path.abspath(__file__)))
import _temp_cleanup  # noqa: E402,F401
import os
import tempfile
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
_OLD = {}


def setUpModule():
    _OLD["dir"] = os.environ.get("CMP_DATA_DIR")
    os.environ["CMP_DATA_DIR"] = tempfile.mkdtemp(prefix="cmp_v177_")


def tearDownModule():
    if _OLD.get("dir") is None:
        os.environ.pop("CMP_DATA_DIR", None)
    else:
        os.environ["CMP_DATA_DIR"] = _OLD["dir"]


def _reset():
    from app.services import caption_format as cf
    from app.services import download_settings as ds

    cf.set_caption_mode(0)
    cf.set_hashtag_limit(0)
    cf.set_remove_mention(False)
    ds.set_caption_value("limit", 100)


class RulesTests(unittest.TestCase):
    def setUp(self):
        _reset()

    def test_settings_round_trip(self):
        from app.services import caption_format as cf

        self.assertEqual((cf.get_caption_mode(), cf.get_hashtag_limit(), cf.is_remove_mention_enabled(),
                          cf.get_caption_length()), (0, 0, False, 100))
        cf.set_caption_mode(1)
        cf.set_hashtag_limit(3)
        cf.set_remove_mention(True)
        self.assertEqual((cf.get_caption_mode(), cf.get_hashtag_limit(), cf.is_remove_mention_enabled()), (1, 3, True))
        self.assertEqual(cf.ai_hashtag_count(), 3)
        cf.set_hashtag_limit(2)
        self.assertEqual(cf.ai_hashtag_count(), 2)
        cf.set_hashtag_limit(9)
        self.assertEqual(cf.ai_hashtag_count(), 3)
        cf.set_caption_mode(7)
        self.assertEqual(cf.get_caption_mode(), 0)

    def test_process_caption_text(self):
        from app.services import caption_format as cf

        text = "Silk press day @salon.nyc #hair #silkpress #naturalhair #fyp"
        self.assertEqual(cf.process_caption_text(text), text)
        cf.set_remove_mention(True)
        cf.set_hashtag_limit(2)
        self.assertEqual(cf.process_caption_text(text), "Silk press day #hair #silkpress")
        out = cf.process_caption_text("word " * 40 + "#a #b", 60)
        self.assertLessEqual(len(out), 60)
        self.assertFalse(out.endswith("wor"))

    def test_title_and_filename(self):
        from app.services import caption_format as cf

        raw = "📍 Austin, Texas\nHigh density silk press 😍\n#silkpress #hair #hair #naturalhair"
        self.assertEqual(cf.build_caption_title(raw, limit=100), "High density silk press 😍 #silkpress #hair #naturalhair")
        self.assertEqual(cf.caption_filename_stem('A: b/c? "d"'), "A bc d")
        folder = tempfile.mkdtemp(prefix="cmp_v177_ren_")
        path = os.path.join(folder, "yt_abc.mp4")
        open(path, "wb").close()
        renamed = cf.rename_to_caption_title(path, "My title #a")
        self.assertEqual(os.path.basename(renamed), "My title #a.mp4")
        second = os.path.join(folder, "yt_def.mp4")
        open(second, "wb").close()
        self.assertEqual(os.path.basename(cf.rename_to_caption_title(second, "My title #a")), "2.My title #a.mp4")


class RunJobTests(unittest.TestCase):
    def setUp(self):
        _reset()

    def _run(self, mode):
        from app.services import caption_format as cf
        from app.services import download_queue as dq
        from app.services.captions import CaptionResult
        from app.services.downloader import DownloadResult

        cf.set_caption_mode(mode)
        folder = tempfile.mkdtemp(prefix="cmp_v177_job_")
        path = os.path.join(folder, "yt_abcdefghijk.mp4")
        open(path, "wb").close()
        calls = []

        def caption_fn(raw, settings):
            calls.append(raw)
            return CaptionResult("Great hair day #hair #silk", "ai", raw, "")

        job = dq.DownloadJob(1, "https://www.youtube.com/shorts/abcdefghijk", folder)
        out = dq.run_job(job, download_fn=lambda *a, **k: DownloadResult(True, path, "abcdefghijk", "t", "raw cap"),
                         caption_fn=caption_fn, settings=object(), robust=False)
        return out, folder, calls

    def test_mode_0_txt(self):
        out, folder, _calls = self._run(0)
        self.assertTrue(out.ok)
        self.assertTrue(out.path.endswith("yt_abcdefghijk.mp4"))
        self.assertTrue(os.path.isfile(os.path.join(folder, "yt_abcdefghijk.txt")))
        self.assertEqual(out.caption, "Great hair day #hair #silk")

    def test_mode_1_rename(self):
        out, folder, _calls = self._run(1)
        self.assertEqual(os.path.basename(out.path), "Great hair day #hair #silk.mp4")
        self.assertTrue(os.path.isfile(out.path))
        self.assertEqual([n for n in os.listdir(folder) if n.endswith(".txt")], [])

    def test_mode_2_id_only(self):
        out, folder, calls = self._run(2)
        self.assertEqual(calls, [])                               # pipeline skipped
        self.assertEqual(out.caption, "")
        self.assertEqual([n for n in os.listdir(folder) if n.endswith(".txt")], [])


class UiTests(unittest.TestCase):
    def setUp(self):
        from PySide6.QtWidgets import QApplication

        QApplication.instance() or QApplication([])
        _reset()

    def test_card_saves(self):
        from app.services import caption_format as cf
        from app.widgets.download_settings_ui import DownloadTabPanel, FileCaptionCard

        card = FileCaptionCard()
        self.addCleanup(card.deleteLater)
        card.format_combo.setCurrentIndex(card.format_combo.findData(1))
        card.length_combo.setCurrentIndex(card.length_combo.findData(80))
        card.hashtag_spin.setValue(3)
        card.mention_toggle.setChecked(True)
        self.assertEqual((cf.get_caption_mode(), cf.get_caption_length(), cf.get_hashtag_limit(),
                          cf.is_remove_mention_enabled()), (1, 80, 3, True))
        panel = DownloadTabPanel()
        self.addCleanup(panel.deleteLater)
        self.assertIn(panel.file_card, panel.cards())
        self.assertEqual(panel.file_card.format_combo.currentData(), 1)

    def test_chooser_shows_folder(self):
        from app.widgets.download_ui import AssetChooserDialog

        dialog = AssetChooserDialog("@khyelijah", ["Diva Retreat Salon", "Plastic Surgeon Of Hair"])
        self.addCleanup(dialog.deleteLater)
        self.assertIn("Diva Retreat Salon", dialog.path_label.text())
        dialog.options[1].setChecked(True)
        self.assertIn("Plastic Surgeon Of Hair", dialog.path_label.text())
        self.assertIn("khyelijah", dialog.path_label.text())


if __name__ == "__main__":
    unittest.main()
