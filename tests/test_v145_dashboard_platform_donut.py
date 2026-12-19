"""Tests for v1.40.0: Dashboard Platform Distribution donut (owner's mockup V3) and the richer Recent Creators tiles.

- the donut is round, on the left of the card, brand-coloured segments; each platform's logo sits inside its own
  segment (corners between the ring's inner and outer edge, inside the segment's angles) and is hidden when the segment
  is too small; total + "Total Assets" in the hole; 0 assets and a single platform (full ring) work;
- the legend (logo, name, bold "count (pct%)", brand underline) fills the right side, vertically centred with the
  donut; percentages come from the counts ("12.5%");
- Recent Creators tiles: bold display name, @handle, followers ("Subscribers" for YouTube), niche tag, platform badge
  on the avatar, Videos / Pending, options button; long names elide.
"""

import os as _cmp_os  # v1.56.1: cmp_* temp folders of this module are removed when the tests end
import sys as _cmp_sys
_cmp_sys.path.insert(0, _cmp_os.path.dirname(_cmp_os.path.abspath(__file__)))
import _temp_cleanup  # noqa: E402,F401
import os

os.environ.setdefault("CMP_DEMO_DATA", "1")  # v1.46.2: these tests use the built-in sample data

import math
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
if not os.environ.get("CMP_DATA_DIR"):
    os.environ["CMP_DATA_DIR"] = tempfile.mkdtemp(prefix="cmp_tests_v145_")
if sys.platform == "win32":
    os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(os.environ.get("WINDIR", r"C:\\Windows"), "Fonts"))

try:
    from PySide6.QtWidgets import QApplication

    QT_ERROR = ""
except ImportError as error:  # pragma: no cover
    QT_ERROR = str(error)

requires_qt = unittest.skipIf(bool(QT_ERROR), f"Qt not available on this machine: {QT_ERROR}")

DEMO_ROWS = [("Instagram", 4), ("Facebook", 2), ("YouTube", 1), ("TikTok", 1)]


class PercentAndSliceTests(unittest.TestCase):
    def test_format_percent(self):
        from app.widgets.charts import format_percent

        self.assertEqual(format_percent(4, 8), "50%")
        self.assertEqual(format_percent(2, 8), "25%")
        self.assertEqual(format_percent(1, 8), "12.5%")
        self.assertEqual(format_percent(1, 3), "33.3%")
        self.assertEqual(format_percent(3, 3), "100%")
        self.assertEqual(format_percent(0, 0), "0%")

    def test_slices_from_counts_merge_aliases_and_unknown_last(self):
        from app.widgets.charts import platform_slices

        slices = platform_slices([("unknown thing", 1), ("IG", 2), ("TikTok", 0), ("instagram", 1), ("yt", 2)])
        self.assertEqual([(s.label, s.count, s.percent) for s in slices],
                         [("Instagram", 3, "50%"), ("YouTube", 2, "33.3%"), ("Unknown", 1, "16.7%")])
        self.assertEqual(slices[0].color, "#E1306C")
        self.assertEqual(slices[1].color, "#FF0000")
        self.assertEqual(platform_slices([]), [])

    def test_demo_data_percents(self):
        from app.data.sample_data import PLATFORMS
        from app.widgets.charts import platform_slices

        self.assertEqual([f"{s.count} ({s.percent})" for s in platform_slices(PLATFORMS)],
                         ["4 (50%)", "2 (25%)", "1 (12.5%)", "1 (12.5%)"])


@requires_qt
class LogoGeometryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication(sys.argv[:1])

    def assert_logos_inside_ring(self, side, rows):
        from app.widgets.charts import donut_geometry, logo_rects, platform_slices, segment_angles

        slices = platform_slices(rows)
        center, outer, inner = donut_geometry(side, side)
        rects = logo_rects(side, side, slices)
        self.assertEqual(len(rects), len(slices))
        for rect, (start, span) in zip(rects, segment_angles(slices)):
            if rect is None:
                continue
            for corner in (rect.topLeft(), rect.topRight(), rect.bottomLeft(), rect.bottomRight()):
                dx, dy = corner.x() - center.x(), center.y() - corner.y()
                distance = math.hypot(dx, dy)
                self.assertGreater(distance, inner, (side, rows, corner))       # never into the hole
                self.assertLess(distance, outer, (side, rows, corner))          # never past the ring edge
                if abs(span) < 359.9:
                    behind = (start - math.degrees(math.atan2(dy, dx))) % 360   # clockwise distance from the start
                    self.assertLessEqual(behind, -span, (side, rows, corner, start, span))   # inside its own segment
        return rects

    def test_demo_logos_inside_their_segments_at_several_sizes(self):
        for side in (96, 127, 150, 179, 240):
            with self.subTest(side=side):
                rects = self.assert_logos_inside_ring(side, DEMO_ROWS)
                self.assertTrue(all(rect is not None for rect in rects))   # 12.5 % segments still hold a logo

    def test_tiny_segment_hides_its_logo(self):
        rects = self.assert_logos_inside_ring(127, [("Instagram", 60), ("TikTok", 1), ("YouTube", 20)])
        self.assertIsNotNone(rects[0])
        self.assertIsNone(rects[2])          # TikTok: 1 of 81 - too small (sorted: Instagram, YouTube, TikTok)
        self.assertIsNotNone(rects[1])

    def test_single_platform_full_ring_has_one_logo(self):
        rects = self.assert_logos_inside_ring(127, [("YouTube", 3)])
        self.assertEqual(len(rects), 1)
        self.assertIsNotNone(rects[0])

    def test_platform_logo_pixmaps(self):
        from app.resources.icons import platform_logo

        for key in ("instagram", "facebook", "youtube", "tiktok", "", "Snapchat"):
            pixmap = platform_logo(key, 18)
            self.assertFalse(pixmap.isNull(), key)
            self.assertAlmostEqual(pixmap.width() / pixmap.devicePixelRatio(), 18, delta=1)


@requires_qt
class DashboardDonutCardTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication(sys.argv[:1])
        cls.app.setStyleSheet((ROOT / "app/styles/theme.qss").read_text(encoding="utf-8"))

    def page(self, width):
        from app.pages.dashboard import DashboardScrollArea

        area = DashboardScrollArea()
        area.resize(width, 1100)
        area.show()
        for _ in range(6):
            self.app.processEvents()
        self.addCleanup(area.deleteLater)
        self.addCleanup(area.close)
        return area.page

    @staticmethod
    def box(widget, ref):
        point = widget.mapTo(ref, widget.rect().topLeft())
        return point.x(), point.y(), widget.width(), widget.height()

    def test_round_donut_left_legend_right_centred(self):
        from PySide6.QtWidgets import QProgressBar

        for width in (1000, 1400, 1700):
            with self.subTest(width=width):
                page = self.page(width)
                card = page.platform_card
                donut = card.donut
                self.assertEqual(card.findChildren(QProgressBar), [])                  # no horizontal bars
                self.assertEqual(donut.width(), donut.height())                         # round
                self.assertGreaterEqual(donut.height(), 110)                            # larger than v1.39 (~102)
                dx, dy, dw, dh = self.box(donut, card)
                self.assertGreater(dx, 0)
                self.assertLessEqual(dy + dh, card.height())
                rows = card.legend_widgets
                self.assertEqual(len(rows), 4)
                left = min(self.box(row, card)[0] for row in rows)
                self.assertGreater(left, dx + dw)                                       # legend right of the donut
                top = self.box(rows[0], card)[1]
                bottom = self.box(rows[-1], card)[1] + rows[-1].height()
                self.assertLessEqual(abs((top + bottom) / 2 - (dy + dh / 2)), 4)       # vertically centred
                self.assertGreaterEqual(top, dy - 1)
                for row in rows:                                                        # legend fills the right side
                    rx, _ry, rw, _rh = self.box(row, card)
                    self.assertLessEqual(card.width() - (rx + rw), 20)
                    self.assertGreater(rw, card.width() * 0.3)
                gap_left, gap_right = dx, left - (dx + dw)
                self.assertLess(gap_left, card.width() * 0.25)                          # no big empty band
                self.assertLess(gap_right, card.width() * 0.25)

    def test_legend_values_and_underline(self):
        page = self.page(1400)
        card = page.platform_card
        texts = [(name.text(), amount.text()) for _logo, name, amount in card.legend_rows]
        self.assertEqual(texts, [("Instagram", "4 (50%)"), ("Facebook", "2 (25%)"), ("YouTube", "1 (12.5%)"),
                                 ("TikTok", "1 (12.5%)")])
        self.assertEqual(card.donut.total, 8)
        for row in card.legend_widgets:
            self.assertFalse(row.logo.pixmap().isNull())
            self.assertTrue(row.amount.font().bold() or row.amount.font().weight() >= 600)
            self.assertIn(row.item.color.lower(), row.line.styleSheet().lower())
            self.assertLessEqual(row.line.height(), 3)
            self.assertGreaterEqual(row.height(), row.sizeHint().height())                    # rows never squeezed
            self.assertGreaterEqual(row.amount.width() + 1, row.amount.sizeHint().width())   # count never clipped
            lx, ly, _lw, _lh = self.box(row.line, row)
            self.assertGreaterEqual(ly, self.box(row.amount, row)[1] + row.amount.height() - 1)  # underline below

    def test_logos_drawn_inside_rendered_ring(self):
        page = self.page(1400)
        donut = page.platform_card.donut
        rects = donut.logo_rects()
        self.assertEqual(len(rects), 4)
        self.assertTrue(all(rect is not None for rect in rects))
        image = donut.grab().toImage()
        ratio = image.devicePixelRatio()
        for rect in rects:   # the logo is white on the segment: its centre area holds white-ish pixels
            whites = 0
            for fx in (0.3, 0.5, 0.7):
                for fy in (0.3, 0.5, 0.7):
                    color = image.pixelColor(int((rect.x() + rect.width() * fx) * ratio),
                                             int((rect.y() + rect.height() * fy) * ratio))
                    whites += min(color.red(), color.green(), color.blue()) > 200
            self.assertGreaterEqual(whites, 1, rect)

    def test_empty_and_single_platform(self):
        page = self.page(1400)
        card = page.platform_card
        card.set_items([])
        self.app.processEvents()
        self.assertEqual(card.donut.total, 0)
        self.assertEqual(card.legend_rows, [])
        self.assertEqual([w.text() for w in card.legend_widgets], ["No assets yet"])
        self.assertFalse(card.donut.grab().isNull())
        card.set_items([("YouTube", 3)])
        for _ in range(3):
            self.app.processEvents()
        self.assertEqual([(n.text(), a.text()) for _l, n, a in card.legend_rows], [("YouTube", "3 (100%)")])
        rects = card.donut.logo_rects()
        self.assertEqual(len(rects), 1)
        self.assertIsNotNone(rects[0])
        self.assertFalse(card.donut.grab().isNull())
        card.set_items([("Instagram", 2), ("Facebook", 2), ("YouTube", 1), ("TikTok", 1), ("Other", 1)])
        for _ in range(3):
            self.app.processEvents()
        self.assertEqual(len(card.legend_rows), 5)                                 # unknown / other bucket last
        self.assertEqual(card.legend_rows[-1][1].text(), "Unknown")
        last = card.legend_widgets[-1]
        self.assertLessEqual(self.box(last, card)[1] + last.height(), card.height())


@requires_qt
class RecentCreatorTileTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication(sys.argv[:1])
        cls.app.setStyleSheet((ROOT / "app/styles/theme.qss").read_text(encoding="utf-8"))

    def page(self, width):
        from app.pages.dashboard import DashboardScrollArea

        area = DashboardScrollArea()
        area.resize(width, 1100)
        area.show()
        for _ in range(6):
            self.app.processEvents()
        self.addCleanup(area.deleteLater)
        self.addCleanup(area.close)
        return area.page

    def test_demo_row_fields_and_badges(self):
        from PySide6.QtWidgets import QLabel

        from app.resources.artwork import platform_badge

        page = self.page(1700)
        cards = page.recent_creators.cards
        expected = [
            ("Ayesha Khan", "@ayesha.cooks", "482K Followers", "Food", "instagram", "64", "9"),
            ("Tech With Hamza", "@techwithhamza", "1.2M Subscribers", "Tech", "youtube", "128", "12"),
            ("Sara Malik", "@saramalik.style", "2.4M Followers", "Fashion", "tiktok", "96", "15"),
            ("Usman Fitness", "@usmanfit", "310K Followers", "Fitness", "facebook", "41", "6"),
            ("Zara Travels", "@zara.wanders", "156K Followers", "Travel", "instagram", "37", "4"),
        ]
        self.assertEqual(len(cards), 5)
        for card, (name, handle, followers, niche, key, videos, pending) in zip(cards, expected):
            with self.subTest(name=name):
                self.assertEqual(card.name.toolTip(), name)
                self.assertEqual(card.name.text(), name)                       # fits at 1700 px: not elided
                self.assertTrue(card.name.font().bold() or card.name.font().weight() >= 600)
                self.assertEqual(card.handle.text(), handle)
                self.assertEqual(card.followers.text(), followers)
                self.assertEqual(card.niche.text(), niche)
                self.assertEqual(card.avatar.platform, key)
                reference = QLabel()
                reference.setPixmap(platform_badge(key, 20))              # as a QLabel shows it (screen ratio)
                self.assertEqual(card.avatar.badge.pixmap().toImage(), reference.pixmap().toImage())
                badge = card.avatar.badge.geometry()
                self.assertGreater(badge.center().x(), card.avatar.width() / 2)  # bottom-right corner
                self.assertGreater(badge.center().y(), card.avatar.height() / 2)
                (v, vl), (p, pl) = card.stat_labels
                self.assertEqual((v.text(), vl.text(), p.text(), pl.text()), (videos, "Videos", pending, "Pending"))
                self.assertTrue(card.more.isVisible())
                self.assertEqual(card.more.toolTip(), "Creator options")

    def test_text_inside_tile_and_long_names_elide(self):
        from dataclasses import replace

        from app.data.sample_data import RECENT_CREATORS
        from app.widgets.creators import CreatorGalleryCard

        long = replace(RECENT_CREATORS[1], display_name="Tech With Hamza And Friends Official Channel",
                       username="@techwithhamza.and.friends.official")
        card = CreatorGalleryCard(long)
        card.resize(200, card.CARD_HEIGHT)
        card.show()
        self.addCleanup(card.deleteLater)
        for _ in range(4):
            self.app.processEvents()
        self.assertTrue(card.name.text().endswith("…"), card.name.text())
        self.assertTrue(card.handle.text().endswith("…"), card.handle.text())
        self.assertEqual(card.name.toolTip(), long.display_name)
        for label in (card.name, card.handle, card.followers, card.niche):
            top_left = label.mapTo(card, label.rect().topLeft())
            self.assertGreaterEqual(top_left.x(), 0)
            self.assertLessEqual(top_left.x() + label.width(), card.width())
            self.assertLessEqual(top_left.y() + label.height(), card.height())
            self.assertGreaterEqual(label.height() + 1, label.fontMetrics().height())  # not clipped vertically
        name_right = card.name.mapTo(card, card.name.rect().topRight()).x()
        self.assertLessEqual(name_right, card.more.geometry().left() + 1)          # never under the options button

    def test_saved_creator_without_display_name_shows_handle(self):
        from app.data.sample_data import Creator
        from app.widgets.creators import CreatorGalleryCard

        card = CreatorGalleryCard(Creator("plainhandle", "", "", "", 0, 0, 0))
        self.addCleanup(card.deleteLater)
        self.assertEqual(card.name.toolTip(), "@plainhandle")
        self.assertEqual(card.handle.toolTip(), "@plainhandle")
        self.assertEqual(card.followers.toolTip(), "— Followers")
        self.assertTrue(card.niche.isHidden())


if __name__ == "__main__":
    unittest.main()
