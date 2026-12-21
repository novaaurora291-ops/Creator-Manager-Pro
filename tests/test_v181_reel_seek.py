"""v1.62.0 reel seek bar: the overlay script and its injection with the in-app browser's URL poll."""
import os as _cmp_os
import sys as _cmp_sys
_cmp_sys.path.insert(0, _cmp_os.path.dirname(_cmp_os.path.abspath(__file__)))
import _temp_cleanup  # noqa: E402,F401
import inspect
import unittest

from app.services.reel_seek import SEEK_JS


class ReelSeekTests(unittest.TestCase):
    def test_script_is_compact_and_instagram_only(self):
        for text in ("window.__cmpSeek", "instagram\\.com", "currentTime", "muted", "#D4F94E", "cmp-seek"):
            self.assertIn(text, SEEK_JS)
        # owner: only time, seek line and volume - no skip / speed buttons
        for text in ("playbackRate", "+5", "-5s"):
            self.assertNotIn(text, SEEK_JS)

    def test_injected_with_url_poll(self):
        from app.widgets import profile_browser
        source = inspect.getsource(profile_browser.ProfileBrowserPanel._poll_url)
        self.assertIn("SEEK_JS", source)
        self.assertIn("URL_JS", source)


if __name__ == "__main__":
    unittest.main()
