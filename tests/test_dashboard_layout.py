"""v1.18.0 Dashboard: Platform Distribution brand icons and the five equal Recent Creators tiles (owner's mockup)."""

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

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
if not os.environ.get("CMP_DATA_DIR"):
    os.environ["CMP_DATA_DIR"] = tempfile.mkdtemp(prefix="cmp_tests_dash_")
if sys.platform == "win32":
    os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(os.environ.get("WINDIR", r"C:\\Windows"), "Fonts"))

try:
    from PySide6.QtWidgets import QApplication

    QT_ERROR = ""
except ImportError as error:  # pragma: no cover
    QT_ERROR = str(error)

requires_qt = unittest.skipIf(bool(QT_ERROR), f"Qt not available on this machine: {QT_ERROR}")


class FollowersTextTests(unittest.TestCase):
    def test_format(self):
        from app.widgets.creators import followers_text

        self.assertEqual(followers_text("125K"), "125K Followers")
        self.assertEqual(followers_text("1.2M Followers"), "1.2M Followers")
        self.assertEqual(followers_text(""), "— Followers")
        self.assertEqual(followers_text("1.2M", "YouTube"), "1.2M Subscribers")  # v1.40.0


@requires_qt
class DashboardLayoutTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication(sys.argv[:1])
        style = ROOT / "app/styles/theme.qss"
        cls.app.setStyleSheet(style.read_text(encoding="utf-8"))

    def page(self, width):
        from app.pages.dashboard import DashboardScrollArea

        area = DashboardScrollArea()
        area.resize(width, 1100)
        area.show()
        for _ in range(5):
            self.app.processEvents()
        self.addCleanup(area.deleteLater)
        self.addCleanup(area.close)
        return area.page

    def test_platform_legend_uses_brand_icons_centered_and_counts_right_aligned(self):
        page = self.page(1250)
        rows = page.platform_card.legend_rows
        self.assertEqual([name.text() for _logo, name, _amount in rows], ["Instagram", "Facebook", "YouTube", "TikTok"])
        rights = set()
        for logo, name, amount in rows:
            self.assertFalse(logo.pixmap().isNull())
            centers = {round(w.mapTo(page, w.rect().center()).y()) for w in (logo, name, amount)}
            self.assertLessEqual(max(centers) - min(centers), 1)
            rights.add(amount.mapTo(page, amount.rect().topRight()).x())
            self.assertTrue(amount.alignment() & amount.alignment().AlignRight)
        self.assertEqual(len(rights), 1)

    def test_five_recent_creator_tiles_one_row_equal_and_no_overlap(self):
        """v1.34.0 (owner's "fits window" mockup): avatar on the left, the text beside it, then Videos / Pending in two
        equal columns below; the five tiles stay in one row. v1.40.0: display name / @handle / followers / niche."""
        for width in (1250, 1400, 1700):
            with self.subTest(width=width):
                page = self.page(width)
                cards = page.recent_creators.cards
                self.assertEqual(len(cards), 5)
                tops = {card.mapTo(page, card.rect().topLeft()).y() for card in cards}
                self.assertEqual(len(tops), 1)  # one horizontal row
                widths = {card.width() for card in cards}
                self.assertLessEqual(max(widths) - min(widths), 1)
                self.assertEqual({card.height() for card in cards}, {cards[0].CARD_HEIGHT})
                for card in cards:
                    self.assertTrue(card.followers.text().endswith(("Followers", "Subscribers")))
                    avatar = card.avatar.geometry()

                    def box(widget):
                        top_left = widget.mapTo(card, widget.rect().topLeft())
                        return top_left.x(), top_left.y(), top_left.x() + widget.width(), top_left.y() + widget.height()

                    for widget in (card.name, card.handle, card.followers, card.niche):  # text right of the avatar
                        self.assertGreaterEqual(box(widget)[0], avatar.right(), (card.creator.username, widget))
                    stack = [card.name, card.handle, card.followers, card.niche]
                    for upper, lower in zip(stack, stack[1:]):
                        self.assertLessEqual(box(upper)[3], box(lower)[1], (card.creator.username, upper, lower))
                    value_top = box(card.stat_labels[0][0])[1]
                    self.assertLessEqual(max(avatar.bottom(), box(card.niche)[3]), value_top + 1)  # stats below
                    (videos, _vl), (pending, _pl) = card.stat_labels
                    self.assertLessEqual(abs(videos.width() - pending.width()), 2)  # two equal columns
                    bottom = box(card.stat_labels[0][1])[3]
                    self.assertLessEqual(bottom, card.height())
                    self.assertFalse(card.more.geometry().intersects(avatar))
                    self.assertFalse(card.more.geometry().intersects(card.name.geometry()))

    def test_bottom_row_three_cards_and_compact_sections(self):
        """v1.34.0 bottom row; v1.39.3: Top Performing Creators moved up next to Recent Videos, so the bottom row is
        Today's Tasks + Recent Activity (two equal cards under that row); both charts side by side; six stats."""
        page = self.page(1600)
        cards = (page.tasks, page.activity)
        tops = {card.mapTo(page, card.rect().topLeft()).y() for card in cards}
        self.assertEqual(len(tops), 1)
        videos_bottom = page.recent_videos.mapTo(page, page.recent_videos.rect().bottomLeft()).y()
        self.assertGreater(min(tops), videos_bottom)
        widths = [card.width() for card in cards]
        self.assertLessEqual(max(widths) - min(widths), 2)
        chart_tops = {w.mapTo(page, w.rect().topLeft()).y() for w in (page.platform_card, page.activity_chart_card)}
        self.assertEqual(len(chart_tops), 1)
        stat_tops = {card.mapTo(page, card.rect().topLeft()).y() for card in page.stat_cards}
        self.assertEqual(len(stat_tops), 1)

if __name__ == "__main__":
    unittest.main()
