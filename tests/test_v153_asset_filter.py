"""v1.45.0 Video Manager asset mix: Asset filter first in the row, asset-aware creator filter ("All linked (Mixed)",
checkboxes, video counts, "3 creators · Mixed"), Mixed (round-robin) / By creator ordering, seeded Shuffle that stays
stable across pages, filters / tab counts combined, Clear Filters reset, All Niches still filtering on its own and the
All Sub-Niches combo gone.

Temp CMP_DATA_DIR per test (the real creators.db / settings are never touched); no network.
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
from types import SimpleNamespace
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
if not os.environ.get("CMP_DATA_DIR"):
    os.environ["CMP_DATA_DIR"] = tempfile.mkdtemp(prefix="cmp_tests_v153_")
os.environ["CMP_OFFLINE_MEDIA"] = "1"
if sys.platform == "win32":
    os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(os.environ.get("WINDIR", r"C:\\Windows"), "Fonts"))

ASSET = "Laugh Factory Page"
LINKED = ("@kingzay", "@funnyguy", "@desicomedy")
COUNTS = {"@kingzay": 5, "@funnyguy": 3, "@desicomedy": 2, "@outsider.v153": 2}


def _app():
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


class OrderingTests(unittest.TestCase):
    """Pure ordering helpers (no Qt widgets)."""

    @staticmethod
    def _videos():
        rows, ident = [], 0
        for name, count in (("@a", 4), ("@b", 2), ("@c", 1)):
            for _ in range(count):
                ident += 1
                rows.append(SimpleNamespace(identifier=ident, username=name))
        return rows

    def test_mixed_round_robin_follows_creator_order(self):
        from app.widgets.asset_filter import mixed_order

        names = [v.username for v in mixed_order(self._videos(), ["@c", "@A", "b"])]
        self.assertEqual(names, ["@c", "@a", "@b", "@a", "@b", "@a", "@a"])
        ids = [v.identifier for v in mixed_order(self._videos(), ["@a", "@b", "@c"])]
        self.assertEqual(ids, [1, 5, 7, 2, 6, 3, 4])                 # each creator keeps its own order
        self.assertEqual(ids, [v.identifier for v in mixed_order(self._videos(), ["@a", "@b", "@c"])])

    def test_shuffle_is_seeded_and_stable(self):
        from app.widgets.asset_filter import shuffled_order

        videos = self._videos() * 1
        first = [v.identifier for v in shuffled_order(videos, 1234)]
        self.assertEqual(first, [v.identifier for v in shuffled_order(list(reversed(videos)), 1234)])
        self.assertEqual(sorted(first), list(range(1, 8)))
        others = {tuple(v.identifier for v in shuffled_order(videos, seed)) for seed in range(1, 30)}
        self.assertGreater(len(others), 5)                            # different seeds -> different orders
        # dropping one video does not move the others relative to each other
        fewer = [v.identifier for v in shuffled_order([v for v in videos if v.identifier != 3], 1234)]
        self.assertEqual(fewer, [i for i in first if i != 3])

    def test_by_creator_groups_alphabetically_keeping_normal_order(self):
        from app.widgets.asset_filter import by_creator_order

        rows = [SimpleNamespace(identifier=i, username=n) for i, n in
                enumerate(["@Zed", "@amy", "@zed", "@Amy", "@bob"], start=1)]
        self.assertEqual([v.identifier for v in by_creator_order(rows)], [2, 4, 5, 1, 3])


class AssetFilterPageTests(unittest.TestCase):
    def setUp(self):
        import app.storage.creator_store as creator_module
        import app.storage.library_store as library_module

        self.app = _app()
        self.data = tempfile.mkdtemp(prefix="cmp_v153_")
        self.env = mock.patch.dict(os.environ, {"CMP_DATA_DIR": self.data})
        self.env.start()
        creator_module._store = None
        library_module._store = None
        self.addCleanup(self._reset)
        self.widgets = []
        from app.storage.library_store import AssetRecord, VideoRecord, library_store

        store = library_store()
        store.add_asset(AssetRecord(name=ASSET, platform="Facebook", linked_creators=", ".join(LINKED)))
        store.add_asset(AssetRecord(name="Solo Asset v153", platform="YouTube", linked_creators="@funnyguy"))
        number = 0
        for name, count in COUNTS.items():
            for index in range(count):
                number += 1
                status = "Downloaded" if index == 0 else "Pending"
                store.add_video(VideoRecord(creator_username=name, platform="Facebook", title=f"{name} clip {index}",
                                            url=f"https://www.facebook.com/reel/{9000 + number}",
                                            download_status=status, niche="Comedy"))

    def _reset(self):
        import app.storage.creator_store as creator_module
        import app.storage.library_store as library_module

        for widget in self.widgets:
            widget.close()
            widget.deleteLater()
        self.app.processEvents()
        self.env.stop()
        creator_module._store = None
        library_module._store = None

    def _page(self, width=1440):
        from app.pages.videos import VideosPage

        page = VideosPage()
        page.resize(width, 900)
        page.show()
        self.app.processEvents()
        self.widgets.append(page)
        return page

    @staticmethod
    def _names(page):
        return [video.username for video in page._filtered_videos()]

    def _pick_asset(self, page, name=ASSET):
        page.asset_filter.showPopup()
        popup = page.asset_filter.popup
        self.assertIn(name, popup.row_texts())
        item = popup.list.item(popup.row_texts().index(name))
        popup.activate_item(item)
        self.app.processEvents()

    # ------------------------------------------------------------------ row layout
    def test_row_order_sub_niche_combo_gone_and_asset_list(self):
        page = self._page()
        layout = page.filter_layout
        widgets = [layout.itemAt(i).widget() for i in range(layout.count()) if layout.itemAt(i).widget()]
        self.assertIs(widgets[0], page.asset_filter)
        self.assertIs(widgets[1], page.filter_combos["creator"])
        self.assertIs(widgets[2], page.filter_combos["niche"])
        self.assertNotIn("sub_niche", page.filter_combos)
        self.assertFalse(any(getattr(w, "currentText", lambda: "")() == "All Sub-Niches" for w in widgets))
        self.assertEqual(page.asset_filter.currentText(), "All Assets")
        self.assertEqual(page.filter_combos["niche"].currentText(), "All Niches")
        self.assertTrue(page.mix_switch.isHidden())
        self.assertTrue(page.shuffle_button.isHidden())
        page.asset_filter.showPopup()
        texts = page.asset_filter.popup.row_texts()
        self.assertEqual(texts[0], "All Assets")
        self.assertIn(ASSET, texts)
        self.assertIn("Braid Queen Official", texts)                  # demo assets of My Assets too
        page.asset_filter.popup.hide()
        self.assertEqual(page.asset_filter.link(ASSET).handles, LINKED)

    def test_row_fits_without_scrolling_at_normal_width(self):
        page = self._page(1440)
        page.set_asset(ASSET)
        self.app.processEvents()
        content = page.filter_scroll.widget()
        self.assertLessEqual(content.minimumSizeHint().width(), page.filter_scroll.viewport().width())
        bar = page.filter_scroll.horizontalScrollBar()
        self.assertEqual(bar.maximum(), 0)

    # ------------------------------------------------------------------ asset -> creators
    def test_asset_lists_only_its_linked_creators_with_counts(self):
        from app.widgets.creator_filter import ALL_LINKED_LABEL

        page = self._page()
        creator = page.filter_combos["creator"]
        all_before = creator.usernames()
        self.assertIn("@outsider.v153", all_before)
        self._pick_asset(page)
        self.assertEqual(page.asset_name, ASSET)
        self.assertTrue(creator.scoped)
        self.assertEqual(creator.usernames(), list(LINKED))
        self.assertEqual(creator.currentText(), "3 creators · Mixed")
        self.assertEqual(len(creator.stack_options()), 3)
        creator.showPopup()
        texts = creator.popup.row_texts()
        self.assertEqual(texts, [ALL_LINKED_LABEL, "@kingzay (5)", "@funnyguy (3)", "@desicomedy (2)"])
        self.assertTrue(creator.popup.search.isHidden())
        creator.popup.hide()
        self.assertFalse(page.mix_switch.isHidden())
        self.assertFalse(page.shuffle_button.isHidden())
        self.assertEqual(sorted(set(self._names(page))), sorted(LINKED))
        self.assertEqual(page.status_buttons["All Videos"].text(), "All Videos (10)")
        # back to All Assets: every creator again, toggle + Shuffle hidden
        self._pick_asset(page, "All Assets")
        self.assertFalse(creator.scoped)
        self.assertEqual(creator.usernames(), all_before)
        self.assertEqual(creator.currentText(), "All Creators")
        self.assertTrue(page.mix_switch.isHidden())

    def test_single_linked_creator_label(self):
        page = self._page()
        page.set_asset("Solo Asset v153")
        self.assertEqual(page.filter_combos["creator"].currentText(), "@funnyguy")
        self.assertEqual(set(self._names(page)), {"@funnyguy"})

    def test_mixed_interleaves_round_robin(self):
        page = self._page()
        page.set_asset(ASSET)
        names = self._names(page)
        self.assertEqual(names, ["@kingzay", "@funnyguy", "@desicomedy"] * 2 + ["@kingzay", "@funnyguy"]
                         + ["@kingzay"] * 2)
        # each creator's own videos keep the normal order
        normal = [v.identifier for v in page.videos if v.username == "@kingzay"]
        self.assertEqual([v.identifier for v in page._filtered_videos() if v.username == "@kingzay"], normal)
        self.assertEqual([v.username for v in page.page_records], names)   # 10 / page: all on page 1

    def test_multi_select_subset_and_all_linked(self):
        page = self._page()
        page.set_asset(ASSET)
        creator = page.filter_combos["creator"]
        creator.showPopup()
        popup = creator.popup
        popup.activate_item(popup.item_for("@desicomedy"))            # untick one -> 2 creators
        self.assertEqual(creator.currentText(), "2 creators · Mixed")
        self.assertEqual(self._names(page), ["@kingzay", "@funnyguy"] * 3 + ["@kingzay"] * 2)
        self.assertEqual(page.status_buttons["All Videos"].text(), "All Videos (8)")
        popup.activate_item(popup.item_for("@funnyguy"))
        self.assertEqual(creator.currentText(), "@kingzay")
        self.assertEqual(set(self._names(page)), {"@kingzay"})
        popup.activate_item(popup.item_for("@kingzay"))               # the last one stays picked
        self.assertEqual(creator.currentText(), "@kingzay")
        self.assertTrue(popup.isVisible())                            # multi-select: the dropdown stays open
        popup.activate_item(popup.item_for(None))                     # "All linked (Mixed)"
        self.assertEqual(creator.currentText(), "3 creators · Mixed")
        self.assertEqual(len(self._names(page)), 10)
        popup.activate_item(popup.item_for("@funnyguy"))
        popup.activate_item(popup.item_for("@funnyguy"))              # ticking every one again = All linked
        self.assertEqual(creator.selected_usernames(), [])
        popup.hide()
        creator.set_selected({"@desicomedy"})
        self.assertEqual(set(self._names(page)), {"@desicomedy"})

    def test_by_creator_groups(self):
        from app.widgets.asset_filter import BY_CREATOR

        page = self._page()
        page.set_asset(ASSET)
        page.mix_switch.creator_button.click()
        self.assertEqual(page.mix_mode, BY_CREATOR)
        self.assertTrue(page.mix_switch.creator_button.isChecked())
        self.assertFalse(page.mix_switch.mixed_button.isChecked())
        names = self._names(page)
        self.assertEqual(names, ["@desicomedy"] * 2 + ["@funnyguy"] * 3 + ["@kingzay"] * 5)
        normal = [v.identifier for v in page.videos if v.username == "@funnyguy"]
        self.assertEqual([v.identifier for v in page._filtered_videos() if v.username == "@funnyguy"], normal)
        self.assertEqual(page.filter_combos["creator"].currentText(), "3 creators")     # grouped: no "· Mixed"
        page.mix_switch.mixed_button.click()
        self.assertEqual(self._names(page)[:3], ["@kingzay", "@funnyguy", "@desicomedy"])

    def test_shuffle_is_stable_across_pagination_until_shuffled_again(self):
        page = self._page()
        page.set_asset(ASSET)
        page.set_rows_per_page(10)
        deterministic = [v.identifier for v in page._filtered_videos()]
        found = None
        for seed in range(1, 40):                                    # a seed whose order differs from round-robin
            page.shuffle_mix(seed)
            if [v.identifier for v in page._filtered_videos()] != deterministic:
                found = seed
                break
        self.assertIsNotNone(found)
        order = [v.identifier for v in page._filtered_videos()]
        self.assertEqual(sorted(order), sorted(deterministic))
        self.assertEqual(page.shuffle_button.property("active"), True)
        page.rows_per_page = 4
        page.current_page = 1
        page.refresh_all()
        seen = []
        for number in (1, 2, 3):
            page.go_to_page(number)
            seen.extend(v.identifier for v in page.page_records)
        self.assertEqual(seen, order)                                 # pages = one stable order
        page.go_to_page(1)
        page.refresh_all()
        self.assertEqual([v.identifier for v in page._filtered_videos()], order)
        old = page.mix_seed
        new = page.shuffle_mix()
        self.assertNotEqual(new, old)
        self.assertEqual(page.current_page, 1)
        # Shuffle from By creator goes back to Mixed
        from app.widgets.asset_filter import BY_CREATOR, MIXED

        page.set_mix_mode(BY_CREATOR)
        page.shuffle_button.click()
        self.assertEqual(page.mix_mode, MIXED)
        self.assertTrue(page.mix_switch.mixed_button.isChecked())

    def test_other_filters_tabs_and_search_combine(self):
        page = self._page()
        page.set_asset(ASSET)
        self.assertEqual(page.status_buttons["Downloaded"].text(), "Downloaded (3)")
        self.assertEqual(page.status_buttons["Pending Download"].text(), "Pending Download (7)")
        page.set_status_tab("Downloaded")
        self.assertEqual(sorted(self._names(page)), sorted(LINKED))
        page.set_status_tab("All Videos")
        page.filter_combos["download"].setCurrentText("Pending")
        self.assertEqual(len(self._names(page)), 7)
        creator = page.filter_combos["creator"]
        self.assertEqual(creator.counts, {"@kingzay": 4, "@funnyguy": 2, "@desicomedy": 1})
        page.search.setText("kingzay")
        self.assertEqual(set(self._names(page)), {"@kingzay"})
        self.assertEqual(page.status_buttons["All Videos"].text(), "All Videos (4)")
        page.search.setText("")
        page.filter_combos["download"].setCurrentIndex(0)
        page.filter_combos["niche"].pick("Braids & Locs", "All")       # a niche none of them has
        self.assertEqual(self._names(page), [])
        self.assertEqual(page.status_buttons["All Videos"].text(), "All Videos (0)")

    def test_clear_filters_resets_asset_creators_mode_and_shuffle(self):
        from app.widgets.asset_filter import MIXED

        page = self._page()
        everyone = page.filter_combos["creator"].usernames()
        page.set_asset(ASSET)
        page.filter_combos["creator"].set_selected({"@kingzay"})
        page.shuffle_mix(77)
        page.set_mix_mode("creator")
        page.clear_filters()
        creator = page.filter_combos["creator"]
        self.assertEqual(page.asset_name, "")
        self.assertEqual(page.asset_filter.currentText(), "All Assets")
        self.assertFalse(creator.scoped)
        self.assertEqual(creator.usernames(), everyone)
        self.assertEqual(creator.currentText(), "All Creators")
        self.assertEqual((page.mix_mode, page.mix_seed), (MIXED, None))
        self.assertTrue(page.mix_switch.isHidden())
        self.assertTrue(page.shuffle_button.isHidden())
        self.assertEqual(len(page._filtered_videos()), len(page.videos))

    def test_no_asset_creator_filter_unchanged(self):
        page = self._page()
        creator = page.filter_combos["creator"]
        creator.setCurrentText("@outsider.v153")
        self.assertEqual(set(self._names(page)), {"@outsider.v153"})
        self.assertEqual(creator.currentText(), "@outsider.v153")
        creator.set_selected({"@outsider.v153", "@kingzay"})
        self.assertEqual(creator.currentText(), "2 creators")       # plain label, no "· Mixed" without an asset
        # without an asset the order stays the normal order
        expected = [v.identifier for v in page.videos if v.username in {"@outsider.v153", "@kingzay"}]
        self.assertEqual([v.identifier for v in page._filtered_videos()], expected)

    def test_niche_filter_still_works_on_its_own(self):
        from app.data.niche_taxonomy import matches_main_niche

        page = self._page()
        button = page.filter_combos["niche"]
        button.pick("Braids & Locs", "All")
        rows = page._filtered_videos(ignore_tab=True)
        expected = [v for v in page.videos if matches_main_niche(v, "braids-locs")]
        self.assertTrue(0 < len(rows) < len(page.videos))
        self.assertEqual(len(rows), len(expected))
        button.pick("All", "All")
        self.assertEqual(len(page._filtered_videos(ignore_tab=True)), len(page.videos))

    def test_links_changed_elsewhere_follow(self):
        from app.services.creator_links import notify_changed
        from app.storage.library_store import library_store

        page = self._page()
        page.set_asset(ASSET)
        store = library_store()
        asset = next(a for a in store.list_assets() if a.name == ASSET)
        store.link_creators(asset.id, ["@outsider.v153"])
        notify_changed(asset.id)
        self.app.processEvents()
        self.assertIn("@outsider.v153", page.filter_combos["creator"].usernames())
        self.assertEqual(page.status_buttons["All Videos"].text(), "All Videos (12)")


class AssetLogoTests(unittest.TestCase):
    """v1.45.1: real asset logo (the My Assets picture) + platform badge in the rows, initials fallback, closed button
    shows the picked asset's logo."""

    RED = (220, 20, 30)

    def setUp(self):
        import app.storage.creator_store as creator_module
        import app.storage.library_store as library_module

        self.app = _app()
        self.data = tempfile.mkdtemp(prefix="cmp_v1451_")
        self.env = mock.patch.dict(os.environ, {"CMP_DATA_DIR": self.data})
        self.env.start()
        creator_module._store = None
        library_module._store = None
        self.addCleanup(self._reset)
        self.widgets = []
        from PySide6.QtGui import QColor, QImage

        photo_dir = Path(self.data) / "asset_photos"
        photo_dir.mkdir(parents=True, exist_ok=True)
        self.photo = str(photo_dir / "logo_v1451.png")
        image = QImage(120, 120, QImage.Format.Format_RGB32)
        image.fill(QColor(*self.RED))
        self.assertTrue(image.save(self.photo))
        from app.storage.library_store import AssetRecord, library_store

        store = library_store()
        store.add_asset(AssetRecord(name="Logo Asset v1451", platform="Instagram", linked_creators="@kingzay",
                                    avatar_path=self.photo))
        store.add_asset(AssetRecord(name="Plain Asset v1451", platform="YouTube", linked_creators="@funnyguy"))
        store.add_asset(AssetRecord(name="Gone Logo v1451", platform="Facebook", linked_creators="@desicomedy",
                                    avatar_path=str(photo_dir / "missing.png")))

    def _reset(self):
        import app.storage.creator_store as creator_module
        import app.storage.library_store as library_module

        for widget in self.widgets:
            widget.close()
            widget.deleteLater()
        self.app.processEvents()
        self.env.stop()
        creator_module._store = None
        library_module._store = None

    @staticmethod
    def _rgb(pix, x, y):
        image = pix.toImage()
        ratio = pix.devicePixelRatio()
        color = image.pixelColor(int(x * ratio), int(y * ratio))
        return color.red(), color.green(), color.blue()

    def _is_red(self, rgb):
        return all(abs(a - b) <= 12 for a, b in zip(rgb, self.RED))

    def _link(self, name):
        from app.services.asset_folders import asset_links

        return next(link for link in asset_links() if link.name == name)

    def test_asset_links_carry_the_my_assets_picture(self):
        from app.services.asset_import import STORE_ID_OFFSET
        from app.storage.library_store import library_store

        link = self._link("Logo Asset v1451")
        self.assertEqual(link.avatar_path, self.photo)
        record = next(a for a in library_store().list_assets() if a.name == "Plain Asset v1451")
        plain = self._link("Plain Asset v1451")
        self.assertEqual(plain.avatar_path, "")
        self.assertEqual(plain.palette, (STORE_ID_OFFSET + record.id) % 6)   # same palette as My Assets
        self.assertEqual(self._link("Braid Queen Official").avatar_path, "")      # demo assets: initials

    def test_logo_used_when_available_with_platform_badge(self):
        from app.widgets.asset_filter import LOGO_SIZE, asset_has_logo, asset_logo_pixmap

        link = self._link("Logo Asset v1451")
        self.assertTrue(asset_has_logo(link))
        pix = asset_logo_pixmap(link, LOGO_SIZE)
        self.assertEqual(round(pix.width() / pix.devicePixelRatio()), LOGO_SIZE)
        self.assertTrue(self._is_red(self._rgb(pix, LOGO_SIZE * .35, LOGO_SIZE * .35)))        # the real picture
        self.assertFalse(self._is_red(self._rgb(pix, LOGO_SIZE - 6, LOGO_SIZE - 6)))           # badge corner
        self.assertEqual(pix.toImage().pixelColor(0, 0).alpha(), 0)                           # round crop

    def test_fallback_initials_when_no_logo_or_missing_file(self):
        from app.widgets.asset_filter import LOGO_SIZE, asset_has_logo, asset_logo_pixmap
        from app.widgets.assets import asset_avatar

        for name in ("Plain Asset v1451", "Gone Logo v1451"):
            link = self._link(name)
            self.assertFalse(asset_has_logo(link))
            pix = asset_logo_pixmap(link, LOGO_SIZE)
            initials = asset_avatar(link.name, link.palette, LOGO_SIZE)
            point = (LOGO_SIZE * .2, LOGO_SIZE * .5)
            got, want = self._rgb(pix, *point), self._rgb(initials, *point)                    # My Assets initials
            self.assertTrue(all(abs(g - w) <= 10 for g, w in zip(got, want)), (got, want))
            self.assertNotEqual(self._rgb(pix, LOGO_SIZE - 6, LOGO_SIZE - 6),
                                self._rgb(initials, LOGO_SIZE - 6, LOGO_SIZE - 6))            # + platform badge

    def test_rows_draw_the_logo(self):
        from app.widgets.asset_filter import AssetFilterButton
        from app.services.asset_folders import asset_links

        button = AssetFilterButton(asset_links)
        self.widgets.append(button)
        button.resize(170, 34)
        button.show()
        button.showPopup()
        self.app.processEvents()
        popup = button.popup
        row = popup.row_texts().index("Logo Asset v1451")
        popup.list.scrollToItem(popup.list.item(row))
        self.app.processEvents()
        rect = popup.list.visualItemRect(popup.list.item(row))
        grab = popup.list.viewport().grab(rect).toImage()
        ratio = grab.devicePixelRatio() or 1
        reds = sum(1 for x in range(0, int(50 * ratio)) for y in range(grab.height())
                   if self._is_red((grab.pixelColor(x, y).red(), grab.pixelColor(x, y).green(),
                                    grab.pixelColor(x, y).blue())))
        self.assertGreater(reds, 100)
        popup.hide()

    def test_closed_button_icon_follows_the_pick(self):
        from app.widgets.asset_filter import BUTTON_LOGO, AssetFilterButton
        from app.services.asset_folders import asset_links

        button = AssetFilterButton(asset_links)
        self.widgets.append(button)
        self.assertEqual(button.icon_kind, "layers")
        layers = button.icon().pixmap(16, 16).toImage()
        button.set_asset("Logo Asset v1451")
        self.assertEqual(button.icon_kind, "logo")
        self.assertEqual(button.iconSize().width(), BUTTON_LOGO)
        self.assertTrue(button.property("logo"))
        pix = button.icon().pixmap(BUTTON_LOGO, BUTTON_LOGO)
        self.assertTrue(self._is_red(self._rgb(pix, BUTTON_LOGO / 2, BUTTON_LOGO / 2)))
        button.set_asset("Plain Asset v1451")                              # no picture -> initials, still a logo
        self.assertEqual(button.icon_kind, "logo")
        self.assertFalse(self._is_red(self._rgb(button.icon().pixmap(BUTTON_LOGO, BUTTON_LOGO), 10, 10)))
        button.set_asset("")
        self.assertEqual(button.icon_kind, "layers")
        self.assertFalse(button.property("logo"))
        self.assertEqual(button.icon().pixmap(16, 16).toImage(), layers)
        self.assertEqual(button.currentText(), "All Assets")


if __name__ == "__main__":
    unittest.main()
