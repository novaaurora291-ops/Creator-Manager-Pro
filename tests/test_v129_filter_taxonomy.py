"""Tests for v1.29: DB-backed niche taxonomy + Filter Creators panel (owner's mockup).

* taxonomy_store: seed idempotency (run twice -> no duplicates), migration of existing assignments into link tables
  without touching the original niche / sub-niche texts, links recomputed only when the source texts change.
* niche_taxonomy.get_taxonomy() reads the database (a DB edit shows up; JSON seed only as fallback).
* Filter Creators panel: sub-niche list filtered by the Main Niche (incompatible ticks cleared), search keeps ticks,
  live counts, Apply Filters / Reset Filters on the creators grid.
* Video Manager cascade reads the same DB taxonomy and the saved-video niche links.

Temp CMP_DATA_DIR / databases only (real data never touched).
"""

import os as _cmp_os  # v1.56.1: cmp_* temp folders of this module are removed when the tests end
import sys as _cmp_sys
_cmp_sys.path.insert(0, _cmp_os.path.dirname(_cmp_os.path.abspath(__file__)))
import _temp_cleanup  # noqa: E402,F401
import os

os.environ.setdefault("CMP_DEMO_DATA", "1")  # v1.46.2: these tests use the built-in sample data

import json
import os
import sqlite3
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
    os.environ["CMP_DATA_DIR"] = tempfile.mkdtemp(prefix="cmp_tests_v129_")
if sys.platform == "win32":
    os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(os.environ.get("WINDIR", r"C:\\Windows"), "Fonts"))

try:
    from PySide6.QtWidgets import QApplication, QVBoxLayout, QWidget

    QT_ERROR = ""
except ImportError as error:  # pragma: no cover
    QT_ERROR = str(error)

requires_qt = unittest.skipIf(bool(QT_ERROR), f"Qt not available on this machine: {QT_ERROR}")

NICHES = ["barber-cuts", "braids-locs", "hair-styling", "kids-hair", "transformations", "comedy-skits",
          "fashion-beauty", "lifestyle-food", "fitness", "tech-gaming"]


def _app():
    app = QApplication.instance() or QApplication(sys.argv[:1])
    if not app.styleSheet():
        app.setStyleSheet((ROOT / "app" / "styles" / "theme.qss").read_text(encoding="utf-8"))
    return app


def _creator(username, niche, subs=(), **extra):
    from app.data.sample_data import Creator

    return Creator(username=username, niche=niche, followers="1K", views="1K", videos=0, pending=0, avatar=0,
                   sub_niches=tuple(subs), source="manual", **extra)


class _TempData(unittest.TestCase):
    """Fresh CMP_DATA_DIR + store singletons per test."""

    def setUp(self):
        import app.storage.creator_store as creator_module
        import app.storage.library_store as library_module
        from app.data import niche_taxonomy

        self.data = tempfile.mkdtemp(prefix="cmp_v129_")
        self.env = mock.patch.dict(os.environ, {"CMP_DATA_DIR": self.data})
        self.env.start()
        creator_module._store = None
        library_module._store = None
        niche_taxonomy.invalidate_cache()
        self.addCleanup(self._reset)
        self.db_path = Path(self.data) / "creators.db"

    def _reset(self):
        import app.storage.creator_store as creator_module
        import app.storage.library_store as library_module
        from app.data import niche_taxonomy

        self.env.stop()
        creator_module._store = None
        library_module._store = None
        niche_taxonomy.invalidate_cache()

    def _rows(self, sql, args=()):
        with sqlite3.connect(self.db_path) as db:
            return db.execute(sql, args).fetchall()


class SeedAndMigrationTests(_TempData):
    def test_seed_is_idempotent(self):
        from app.storage import taxonomy_store

        first = taxonomy_store.ensure(self.db_path)
        self.assertFalse(first["seed"]["skipped"])
        before = taxonomy_store.counts(self.db_path)
        self.assertEqual((before["niches"], before["sub_niches"]), (10, 83))
        second = taxonomy_store.ensure(self.db_path)
        self.assertTrue(second["seed"]["skipped"])                     # unchanged seed -> nothing re-inserted
        with sqlite3.connect(self.db_path) as db:                      # even a forced re-seed upserts by slug
            taxonomy_store.seed(db, force=True)
        self.assertEqual(taxonomy_store.counts(self.db_path), before)
        self.assertEqual(self._rows("SELECT COUNT(*), COUNT(DISTINCT slug) FROM niches")[0], (10, 10))
        self.assertEqual(self._rows("SELECT COUNT(*), COUNT(DISTINCT slug) FROM sub_niches")[0], (83, 83))
        self.assertEqual([row[0] for row in self._rows("SELECT slug FROM niches ORDER BY sort_order")], NICHES)
        self.assertEqual(self._rows("SELECT COUNT(*) FROM niche_aliases GROUP BY kind, alias HAVING COUNT(*) > 1"), [])

    def test_migration_keeps_original_text_and_assignments(self):
        from app.storage import taxonomy_store
        from app.storage.creator_store import creator_store

        store = creator_store()
        records = [
            _creator("@braids", "Protective & Textured", ("Box Braids", "Twists")),
            _creator("@press", "Protective & Textured", ("Silk Press",)),
            _creator("@fade", "Barber & Modern Cuts", ("Taper/Fade", "Buzz Cut")),
            _creator("@kids", "Female Kids Styles", ("Bubble Braids", "Durags/Bonnets")),
            _creator("@lol", "Comedy"),
            _creator("@teach", "Education"),
        ]
        for record in records:
            store.add(record)
        raw_before = self._rows("SELECT id, niche, sub_niches FROM creators ORDER BY id")
        taxonomy_store.ensure(self.db_path)
        again = taxonomy_store.ensure(self.db_path)
        self.assertEqual(again["creators"]["updated"], 0)              # nothing recomputed when nothing changed
        self.assertEqual(self._rows("SELECT id, niche, sub_niches FROM creators ORDER BY id"), raw_before)
        self.assertEqual(self._rows("SELECT COUNT(*) FROM creator_niche_links")[0][0], len(records))
        self.assertEqual(self._rows("SELECT COUNT(*) FROM (SELECT creator_id, sub_niche_slug FROM "
                                    "creator_sub_niche_links GROUP BY 1, 2 HAVING COUNT(*) > 1)")[0][0], 0)
        by_name = {creator.username: creator for creator in store.list_creators()}
        expected = {"@braids": "braids-locs", "@press": "hair-styling", "@fade": "barber-cuts", "@kids": "kids-hair",
                    "@lol": "comedy-skits", "@teach": ""}
        self.assertEqual({name: c.niche_slug for name, c in by_name.items()}, expected)
        self.assertEqual(by_name["@braids"].sub_niche_slugs, ("box-braids", "twists"))
        self.assertEqual(by_name["@fade"].sub_niche_slugs, ("taper-fade", "buzz-and-crop"))
        self.assertEqual(by_name["@kids"].sub_niche_slugs, ("puffs-and-ponytails",))
        # original texts are still what the app shows
        self.assertEqual(by_name["@braids"].niche, "Protective & Textured")
        self.assertEqual(by_name["@kids"].sub_niches, ("Bubble Braids", "Durags/Bonnets"))
        self.assertEqual(by_name["@teach"].niche, "Education")
        stats = taxonomy_store.counts(self.db_path)
        self.assertEqual(stats["creators_unmatched"], 1)
        # an edit in the app is followed: only that creator's link is recomputed
        store.update(replace(by_name["@lol"], niche="Fitness", sub_niches=("Home Workouts",)))
        link = self._rows("SELECT niche_slug, source_niche, method FROM creator_niche_links WHERE creator_id = ?",
                          (by_name["@lol"].id,))[0]
        self.assertEqual(link, ("fitness", "Fitness", "name"))
        with sqlite3.connect(self.db_path) as db:
            db.row_factory = sqlite3.Row
            self.assertEqual(taxonomy_store.sync_creator_links(db)["updated"], 0)   # already in sync
        updated = {c.username: c for c in store.list_creators()}["@lol"]
        self.assertEqual((updated.niche_slug, updated.sub_niche_slugs), ("fitness", ("home-workouts",)))
        store.delete(updated.id)
        taxonomy_store.ensure(self.db_path)
        self.assertEqual(self._rows("SELECT COUNT(*) FROM creator_niche_links WHERE creator_id = ?",
                                    (updated.id,))[0][0], 0)

    def test_creator_equality_ignores_loaded_links(self):
        from app.storage.creator_store import creator_store

        saved = creator_store().add(_creator("@eq", "Comedy", ("Pranks",)))
        loaded = creator_store().get(saved.id)
        self.assertEqual(loaded.niche_slug, "comedy-skits")
        self.assertEqual(loaded, replace(loaded, niche_slug=None, sub_niche_slugs=None))

    def test_get_taxonomy_reads_the_database(self):
        from app.data import niche_taxonomy
        from app.storage import taxonomy_store

        taxonomy_store.ensure(self.db_path)
        groups = niche_taxonomy.get_taxonomy()
        self.assertEqual([group.slug for group in groups], NICHES)
        self.assertEqual(sum(len(group.subs) for group in groups), 83)
        with sqlite3.connect(self.db_path) as db:
            db.execute("UPDATE niches SET name = 'Braids, Locs & Twists', icon = 'sparkles' WHERE slug = 'braids-locs'")
            db.execute("UPDATE sub_niches SET name = 'Box Braids XL' WHERE slug = 'box-braids'")
        niche_taxonomy.invalidate_cache()
        group = niche_taxonomy.group_by_slug("braids-locs")
        self.assertEqual((group.label, group.icon), ("Braids, Locs & Twists", "sparkles"))
        self.assertIn("Box Braids XL", group.sub_niches)
        self.assertEqual(niche_taxonomy.resolve_sub_slug("Box Braids XL"), "box-braids")
        # a database that cannot be read falls back to the bundled seed (same shape)
        with mock.patch("app.storage.taxonomy_store.load_groups", side_effect=sqlite3.OperationalError("locked")):
            niche_taxonomy.invalidate_cache()
            self.assertEqual([g.slug for g in niche_taxonomy.get_taxonomy()], NICHES)
        seed = json.loads((ROOT / "app" / "data" / "niches_taxonomy.json").read_text(encoding="utf-8"))
        self.assertEqual([niche["slug"] for niche in seed["niches"]], NICHES)


@requires_qt
class FilterPanelTests(_TempData):
    def setUp(self):
        super().setUp()
        from app.storage.creator_store import creator_store

        self.app = _app()
        store = creator_store()
        for record in (
            _creator("@b1", "Protective & Textured", ("Box Braids", "Twists"), favorite=True),
            _creator("@b2", "Protective & Textured", ("Box Braids",)),
            _creator("@b3", "Protective & Textured", ("Dreadlocks",), status="Paused"),
            _creator("@f1", "Barber & Modern Cuts", ("Taper/Fade",)),
            _creator("@s1", "Styling & Care", ("Edge Control",)),
            _creator("@c1", "Comedy", ()),
        ):
            store.add(record)
        from app.pages.creators import CreatorsPageContainer

        self.container = CreatorsPageContainer()
        self.container.resize(1500, 950)
        self.container.show()
        self.app.processEvents()
        self.page = self.container.page
        self.page.reload_creators()
        self.container.open_filter_panel()
        self.panel = self.container.filter_panel
        self.panel.animation.stop()
        self.app.processEvents()
        self.addCleanup(self._close)

    def _close(self):
        self.container.close()
        self.container.deleteLater()
        self.app.processEvents()

    def _set_main(self, slug):
        self.panel.main_niche.setCurrentIndex(self.panel.main_niche.findData(slug))
        self.app.processEvents()

    def test_layout_rows_and_main_niche_menu(self):
        panel = self.panel
        self.assertEqual(panel.voice_over.text(), "Voice-over Creator")
        self.assertEqual(panel.non_voice_over.text(), "Non Voice-over / Aesthetic")
        self.assertEqual(panel.favorites.text(), "Favorite Creators Only")
        self.assertEqual(panel.country.currentText(), "All Countries")
        self.assertEqual(panel.platform.currentText(), "All Platforms")
        self.assertEqual(panel.main_niche.currentText(), "All Niches")
        self.assertEqual([panel.main_niche.itemData(i) for i in range(panel.main_niche.count())], ["All", *NICHES])
        self.assertEqual(len(panel.sub_niches.visible_keys()), 83)       # All Niches -> every sub-niche

    def test_main_niche_filters_sub_list_and_clears_incompatible(self):
        subs = self.panel.sub_niches
        subs.items["box-braids"].click()
        subs.items["taper-fade"].click()
        self.assertEqual(set(subs.checked()), {"box-braids", "taper-fade"})
        self._set_main("braids-locs")
        self.assertEqual(subs.visible_keys(), ["box-braids", "knotless-braids", "cornrows", "stitch-braids",
                                               "heart-braids", "twists", "dreadlocks", "faux-locs", "loc-retwist",
                                               "starter-locs"])
        self.assertEqual(subs.checked(), ("box-braids",))               # Taper/Fade is not a Braids & Locs sub
        self.assertFalse(subs.items["taper-fade"].isChecked())
        self.assertFalse(subs.items["taper-fade"].isVisible())
        self._set_main("All")
        self.assertEqual(len(subs.visible_keys()), 83)
        self.assertEqual(subs.checked(), ("box-braids",))

    def test_search_keeps_checks(self):
        subs = self.panel.sub_niches
        subs.items["box-braids"].click()
        subs.search.setText("silk")
        self.assertEqual(subs.visible_keys(), ["silk-press"])
        self.assertEqual(subs.checked(), ("box-braids",))
        subs.items["silk-press"].click()
        subs.search.setText("zzz-nothing")
        self.assertEqual(subs.visible_keys(), [])
        self.assertTrue(subs.empty_label.isVisibleTo(self.panel))
        subs.search.clear()
        self.assertEqual(set(subs.checked()), {"box-braids", "silk-press"})
        self.assertTrue(subs.items["box-braids"].isChecked())

    def test_live_counts(self):
        from app.storage.creator_store import creator_store

        subs = self.panel.sub_niches
        self.assertEqual(subs.count_for("box-braids"), 2)
        self.assertEqual(subs.count_for("dreadlocks"), 1)
        self.assertEqual(subs.count_for("cornrows"), 0)
        self.assertEqual(subs.items["box-braids"].text(), "Box Braids (2)")
        self.assertEqual(self.panel.status_checkboxes["Active"].text(), "Active (5)")
        creator_store().add(_creator("@b4", "Braids & Locs", ("Box Braids", "Cornrows")))
        self.page.reload_creators()
        self.container.open_filter_panel()
        self.panel.animation.stop()
        self.assertEqual(subs.count_for("box-braids"), 3)
        self.assertEqual(subs.items["cornrows"].text(), "Cornrows (1)")

    def test_apply_and_reset(self):
        panel = self.panel
        self._set_main("braids-locs")
        panel.sub_niches.items["box-braids"].click()
        panel.apply_button.click()
        self.app.processEvents()
        state = self.page.advanced_filters
        self.assertEqual((state.main_niche, state.sub_niches), ("braids-locs", ("box-braids",)))
        self.assertEqual(sorted(c.username for c in self.page._filtered_creators()), ["@b1", "@b2"])
        # main niche alone (no sub-niches) matches by the DB mapping of the legacy niche text
        self.page.apply_advanced_filters(replace(state, sub_niches=()))
        self.assertEqual(sorted(c.username for c in self.page._filtered_creators()), ["@b1", "@b2", "@b3"])
        self.page.apply_advanced_filters(replace(state, main_niche="hair-styling", sub_niches=()))
        self.assertEqual([c.username for c in self.page._filtered_creators()], ["@s1"])
        self.container.open_filter_panel()
        panel.animation.stop()
        panel.favorites.click()
        panel.sub_niches.search.setText("box")
        panel.reset_button.click()
        self.app.processEvents()
        self.assertFalse(self.page.advanced_filters.is_active())
        self.assertEqual(panel.main_niche.currentData(), "All")
        self.assertEqual(panel.sub_niches.checked(), ())
        self.assertEqual(panel.sub_niches.search.text(), "")
        self.assertFalse(panel.favorites.isChecked())
        self.assertEqual(len(self.page._filtered_creators()), 6)
        self.assertTrue(panel.isVisible())                                # Reset keeps the panel open


@requires_qt
class VideoManagerDbTaxonomyTests(_TempData):
    def setUp(self):
        super().setUp()
        self.app = _app()
        self.widgets = []
        self.addCleanup(self._close)

    def _close(self):
        for widget in self.widgets:
            widget.close()
            widget.deleteLater()
        self.app.processEvents()

    def _page(self):
        from app.pages.videos import VideosPage

        host = QWidget()
        layout = QVBoxLayout(host)
        page = VideosPage()
        layout.addWidget(page)
        host.resize(1400, 900)
        host.show()
        self.app.processEvents()
        self.widgets.append(host)
        return page

    def test_cascade_reads_db_names_and_saved_video_links(self):
        from app.storage import taxonomy_store
        from app.storage.creator_store import creator_store
        from app.storage.library_store import VideoRecord, library_store

        creator_store().add(_creator("@braidqueen", "Protective & Textured", ("Box Braids",)))
        store = library_store()
        store.add_video(VideoRecord(creator_username="@braidqueen", platform="Instagram", title="Box braids reel",
                                    url="https://www.instagram.com/reel/V129A/", niche="Protective & Textured"))
        store.add_video(VideoRecord(creator_username="@dailyfacts", platform="Instagram", title="Fact",
                                    url="https://www.instagram.com/reel/V129B/", niche="Education"))
        taxonomy_store.ensure(self.db_path)
        with sqlite3.connect(self.db_path) as db:
            db.execute("UPDATE niches SET name = 'Braids & Locs (DB)' WHERE slug = 'braids-locs'")
        from app.data import niche_taxonomy
        niche_taxonomy.invalidate_cache()

        page = self._page()
        saved = {video.caption: video for video in page.videos if video.saved_id}
        self.assertEqual(saved["Box braids reel"].niche_slug, "braids-locs")
        self.assertEqual(saved["Fact"].niche_slug, "")                    # unmatched: keeps its own text
        self.assertEqual(saved["Box braids reel"].niche, "Protective & Textured")
        button = page.filter_combos["niche"]
        button.showPopup()
        popup = button.popup
        texts = popup.menu_texts()
        self.assertEqual(texts[2], "Braids & Locs (DB)")
        self.assertEqual(texts[-1], "Education")
        popup.open_flyout(popup.row_for_label("Braids & Locs (DB)"))
        self.assertEqual(popup.flyout_texts()[:3], ["All Braids & Locs (DB) Sub-Niches", "Box Braids",
                                                    "Knotless Braids"])
        popup.hide()
        button.pick("Braids & Locs (DB)", "Box Braids")
        rows = page._filtered_videos(ignore_tab=True)
        self.assertIn("Box braids reel", [video.caption for video in rows])
        self.assertTrue(all(niche_taxonomy.record_niche_slug(v) == "braids-locs"
                            or "box-braids" in niche_taxonomy.record_sub_slugs(v) for v in rows))
        button.pick("Education", "All")
        self.assertEqual([video.caption for video in page._filtered_videos(ignore_tab=True)], ["Fact"])


if __name__ == "__main__":
    unittest.main()
