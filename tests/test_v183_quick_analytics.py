"""v1.64.0 Quick Creator Analytics: metrics from a REAL Instagram read (fixture recorded 2026-12-22 from
@prinshells_hands with the owner's session), the in-page scripts, the controller and "+ Add & Link Creator"."""

import os as _cmp_os
import sys as _cmp_sys
_cmp_sys.path.insert(0, _cmp_os.path.dirname(_cmp_os.path.abspath(__file__)))
import _temp_cleanup  # noqa: E402,F401
import copy
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["CMP_OFFLINE_MEDIA"] = "1"
_TEMP = tempfile.TemporaryDirectory(prefix="cmp_tests_v183_", ignore_cleanup_errors=True)
os.environ["CMP_DATA_DIR"] = _TEMP.name

from app.services import quick_analytics as qa  # noqa: E402
from app.services import quick_analytics_card as card  # noqa: E402
from app.services import quick_analytics_ig as ig  # noqa: E402

RAW = json.loads((ROOT / "tests" / "fixtures" / "qa_instagram_sample.json").read_text(encoding="utf-8"))
NOW = 1797600000


class ComputeTests(unittest.TestCase):
    def test_ten_real_metrics(self):
        result = qa.compute(copy.deepcopy(RAW), now=NOW)
        metrics = {m["key"]: m for m in result["metrics"]}
        self.assertEqual(len(result["metrics"]), 10)
        for metric in result["metrics"]:
            for field in ("value", "sub"):
                self.assertNotIn(str(metric[field]).lower(), ("nan", "none", "undefined", ""))
        self.assertEqual(metrics["followers"]["value"], qa.short(RAW["user"]["followers"]))
        self.assertTrue(metrics["engagement"]["value"].endswith("%"))
        self.assertEqual(metrics["audio"]["value"], "Voice-over")
        self.assertEqual(metrics["language"]["value"], "English")
        self.assertEqual(metrics["country"]["value"], "United States")
        self.assertRegex(metrics["length"]["value"], r"^\d+:\d\d$")
        self.assertRegex(metrics["pace"]["value"], r"^\d+\.\d / week$")
        self.assertNotEqual(metrics["avg_views"]["value"], qa.DASH)
        self.assertEqual(result["user"]["username"], "prinshells_hands")

    def test_engagement_formula(self):
        raw = {"user": {"followers": 1000}, "posts": [
            {"code": "a", "type": 2, "likes": 50, "comments": 10, "views": 900, "duration": 30, "t": 100000},
            {"code": "b", "type": 2, "likes": 30, "comments": 10, "views": 1100, "duration": 60, "t": 100000 + 604800}],
            "reels": []}
        metrics = {m["key"]: m for m in qa.compute(raw, now=100000 + 604800)["metrics"]}
        self.assertEqual(metrics["engagement"]["value"], "5.0%")          # (40 + 10) / 1000 * 100
        self.assertEqual(metrics["avg_views"]["value"], "1K")
        self.assertEqual(metrics["total_views"]["value"], "2K")
        self.assertEqual(metrics["length"]["value"], "0:45")
        self.assertEqual(metrics["pace"]["value"], "1.0 / week")

    def test_missing_data_is_dash_not_nan(self):
        metrics = qa.compute({"user": {}, "posts": [], "reels": []})["metrics"]
        self.assertTrue(all(m["value"] == qa.DASH for m in metrics))

    def test_detectors(self):
        self.assertEqual(qa.detect_language(["یہ بہت اچھا ہے، ٹھیک ہے، کیسے ہیں آپ؟ میں ٹھیک ہوں"])[0], "Urdu")
        self.assertEqual(qa.detect_language(["यह बहुत अच्छा है"])[0], "Hindi")
        self.assertEqual(qa.detect_language(["yaar ye kya hai bhai, mein nahi aa raha"])[0], "Urdu (Roman)")
        self.assertEqual(qa.detect_country({"city": "Lagos, Nigeria"}, [])[0], "Nigeria")
        self.assertEqual(qa.detect_country({"bio": "Barber in Atlanta, GA"}, [])[0], "United States")
        self.assertEqual(qa.detect_country({"bio": "just vibes"}, [])[0], qa.DASH)
        self.assertEqual(qa.detect_audio([{"audio": "music"}, {"audio": "music"}, {"audio": "original"}])[0],
                         "Non Voice-over")


class ScriptTests(unittest.TestCase):
    def test_reader_and_card_scripts(self):
        js = ig.read_js("@prinshells_hands")
        for text in ('"prinshells_hands"', "PolarisProfilePageContentQuery", "PolarisProfilePostsQuery",
                     "PolarisProfileReelsTabContentQuery_connection", "providedVariables", "DTSGInitialData"):
            self.assertIn(text, js)
        self.assertNotIn("%USER%", js)
        self.assertNotIn("%REELS_DOC%", js)
        script = card.render_js({"state": "ready", "key": "instagram:x", "metrics": []})
        self.assertIn("cmp-qa-card", script)
        self.assertIn("+ Add & Link Creator", script)
        self.assertEqual(ig.parse_poll('"{\\"done\\": true}"'), {"done": True})

    def test_profile_urls(self):
        from app.widgets.quick_analytics import profile_of

        self.assertEqual(profile_of("https://www.instagram.com/prinshells_hands/"), ("instagram", "prinshells_hands"))
        self.assertEqual(profile_of("https://www.instagram.com/prinshells_hands/reels/"),
                         ("instagram", "prinshells_hands"))
        self.assertEqual(profile_of("https://www.instagram.com/reel/ABC123/"), ("", ""))
        self.assertEqual(profile_of("https://www.instagram.com/explore/"), ("", ""))
        self.assertEqual(profile_of("https://www.youtube.com/@MKBHD/videos"), ("youtube", "@MKBHD"))
        self.assertEqual(profile_of("https://www.youtube.com/watch?v=abcdefghijk"), ("", ""))
        self.assertEqual(profile_of("https://www.tiktok.com/@khaby.lame"), ("tiktok", "khaby.lame"))
        self.assertEqual(profile_of("https://www.tiktok.com/@khaby.lame/video/7721813467463978271"), ("", ""))
        self.assertEqual(profile_of("https://www.facebook.com/MrBeast6000/reels/"), ("facebook", "MrBeast6000"))
        self.assertEqual(profile_of("https://www.facebook.com/profile.php?id=1000123"),
                         ("facebook", "profile.php?id=1000123"))
        self.assertEqual(profile_of("https://www.facebook.com/watch/?v=1"), ("", ""))
        self.assertEqual(profile_of("https://www.facebook.com/reel/123"), ("", ""))


class OtherPlatformTests(unittest.TestCase):
    def test_youtube_shape(self):
        raw = {"user": {"username": "mkbhd", "followers": 21500000, "posts": 1876, "country": "United States",
                        "total_views": 5972333498, "bio": "Quality Tech Videos"},
               "posts": [{"code": f"v{i}", "type": 2, "duration": 800, "likes": 100000, "comments": 5000,
                          "views": 5000000, "t": 1797595200 - i * 300000, "audio": "original", "lang": "en"}
                         for i in range(12)], "reels": []}
        metrics = {m["key"]: m for m in qa.compute(raw, now=1797600000)["metrics"]}
        self.assertEqual(metrics["country"]["value"], "United States")
        self.assertEqual(metrics["total_views"]["sub"], "all-time channel views")
        self.assertEqual(metrics["language"]["sub"], "from speech captions")
        self.assertIn("videos", metrics["followers"]["sub"])

    def test_tiktok_region_and_posts(self):
        from app.services import quick_analytics_tt as tt

        raw = {"user": {"username": "a", "followers": 1000, "country": "NG", "language": "en"}, "posts": [], "reels": []}
        self.assertEqual({m["key"]: m for m in qa.compute(raw)["metrics"]}["country"]["value"], "Nigeria")

        class Ydl:
            def __init__(self, options):
                self.options = options

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def extract_info(self, url, download=False):
                return {"entries": [{"id": "1", "view_count": 10, "like_count": 2, "comment_count": 1, "duration": 9,
                                     "timestamp": 100, "track": "original sound", "description": "hi"},
                                    {"id": "2", "track": "Song - Artist"}]}

        posts = tt.videos("a", ydl_class=Ydl)
        self.assertEqual([p["audio"] for p in posts], ["original", "music"])
        self.assertIn("__UNIVERSAL_DATA_FOR_REHYDRATION__", tt.read_js("@a"))

    def test_facebook_partial_is_honest(self):
        raw = {"user": {"username": "page", "followers": 1400000, "bio": "Lives in Atlanta, Georgia",
                        "city": "Atlanta, Georgia", "note": "Facebook does not show it"},
               "posts": [], "reels": [{"code": "1", "views": 1000}, {"code": "2", "views": 3000}]}
        metrics = {m["key"]: m for m in qa.compute(raw)["metrics"]}
        self.assertEqual(metrics["avg_views"]["value"], "2K")
        self.assertEqual(metrics["engagement"]["sub"], "Facebook does not show it")
        self.assertEqual(metrics["country"]["value"], "United States")


class ControllerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication

        cls.app = QApplication.instance() or QApplication([])

    def test_flow(self):
        from PySide6.QtWidgets import QWidget

        from app.widgets.quick_analytics import QuickAnalyticsController

        panel = QWidget()
        ran = []

        class View:
            def runJavaScript(self, script, callback):
                ran.append(script)

        panel.view = View()
        panel.page_ready = lambda: True
        control = QuickAnalyticsController(panel)
        control.in_cmp_check = lambda platform, username: False
        control.can_add = True
        added = []
        control.addRequested.connect(lambda summary, assets: added.append((summary, assets)))
        url = "https://www.instagram.com/prinshells_hands/"
        self.assertEqual(control.handle({"href": url, "header": False}), "")        # still loading: nothing
        control.handle({"href": url, "header": True, "present": False})
        self.assertIn("instagram:prinshells_hands", control.reading)
        self.assertTrue(any("PolarisProfilePostsQuery" in s for s in ran))
        self.assertTrue(any("Reading real data" in s or "cmp-qa-card" in s for s in ran))
        control.handle({"href": url, "header": True, "present": True}, {"done": True, "state": "done", **RAW})
        self.assertEqual(control.results["instagram:prinshells_hands"]["state"], "ready")
        self.assertEqual(control.handle({"href": url, "header": True, "present": True,
                                         "action": {"type": "add", "assets": [3, 5]}}), "add")
        self.assertEqual(added[0][1], [3, 5])
        self.assertEqual(added[0][0]["username"], "prinshells_hands")
        control.saved("instagram", "prinshells_hands", True, "Added to Creators")
        self.assertTrue(control.payload("instagram:prinshells_hands")["inCmp"])
        self.assertTrue(control.handle({"href": "https://www.instagram.com/reel/ABC123/"}).startswith("window.__cmpQaCard"))


class FacebookReelTests(unittest.TestCase):
    def test_reel_page_and_tiles(self):
        from app.services import quick_analytics_fb as fb

        html = ('"creation_time":1783364451,"unified_reactors":{"count":7271},"total_comment_count":715,'
                '"playable_duration_in_ms":74699,"creation_time":1,"unified_reactors":{"count":9}')
        self.assertEqual(fb.parse_reel_page(html), {"t": 1783364451, "likes": 7271, "comments": 715, "duration": 74.7})
        self.assertEqual(fb.parse_reel_page("")["likes"], None)

        class Page:
            mouse = type("M", (), {"wheel": staticmethod(lambda *a: None)})

            def set_viewport_size(self, *a):
                pass

            def goto(self, *a, **k):
                pass

            def wait_for_timeout(self, *a):
                pass

            def evaluate(self, js):
                return [{"h": "/reel/?s=tab", "t": ""}, {"h": "/reel/11/?s=x", "t": "360K"}, {"h": "/reel/11/", "t": ""},
                        {"h": "/reel/12/", "t": "1.3M"}]

        posts = fb.reels("https://www.facebook.com/p", cookies=[{"name": "a", "value": "b"}],
                         open_browser=lambda c, d: (None, None, None, Page()), fetch=lambda url, headers: html)
        self.assertEqual([(p["code"], p["views"], p["likes"]) for p in posts], [("11", 360000, 7271), ("12", 1300000, 7271)])
        self.assertIn("needsPosts", fb.read_js("https://www.facebook.com/p"))


class AssetListTests(unittest.TestCase):
    def test_asset_picture_and_platform(self):
        from PySide6.QtGui import QColor, QImage
        from PySide6.QtWidgets import QApplication

        QApplication.instance() or QApplication([])
        from app.widgets.quick_analytics import _photo_uri

        path = Path(tempfile.mkdtemp(dir=_TEMP.name)) / "logo.png"
        image = QImage(120, 120, QImage.Format.Format_RGB32)
        image.fill(QColor("#D4F94E"))
        image.save(str(path))
        self.assertTrue(_photo_uri(str(path)).startswith("data:image/jpeg;base64,"))
        self.assertEqual(_photo_uri(""), "")
        script = card.render_js({"state": "ready", "key": "k", "metrics": [],
                                 "assets": [{"id": 1, "name": "A", "platform": "youtube", "photo": ""}]})
        self.assertIn("#FF0000", script)          # YouTube mark drawn next to the asset
        self.assertIn("#1877F2", script)          # Facebook mark


class SaveTests(unittest.TestCase):
    def test_add_and_link(self):
        from app.pages.creators import save_quick_creator
        from app.storage.creator_store import CreatorStore
        from app.storage.library_store import AssetRecord, LibraryStore

        folder = Path(tempfile.mkdtemp(dir=_TEMP.name))
        store = CreatorStore(folder / "creators.db")
        library = LibraryStore(folder / "creators.db")
        asset = library.add_asset(AssetRecord(name="Hair Hub", platform="YouTube"))
        summary = qa.compute(copy.deepcopy(RAW), now=NOW)["user"]
        summary["platform"] = "instagram"
        message = save_quick_creator(summary, [asset.id], library, download=lambda url, ref: b"", store=store)
        self.assertIn("Added to Creators", message)
        self.assertIn("Hair Hub", message)
        saved = store.find_duplicate("Instagram", "@prinshells_hands")
        self.assertIsNotNone(saved)
        self.assertEqual(saved.country, "United States")
        self.assertIn("prinshells_hands", library.get_asset(asset.id).linked_creators)
        again = save_quick_creator(summary, [], library, download=lambda url, ref: b"", store=store)
        self.assertIn("Updated in CMP", again)


if __name__ == "__main__":
    unittest.main()
