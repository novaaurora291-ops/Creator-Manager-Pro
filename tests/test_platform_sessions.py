"""Tests for platform cookie sessions (Settings > Platform Accounts): parsing, required cookies, masking,
status mapping from fake HTTP answers (incl. 429 / network errors -> never Expired), storage and the card UI.

No real network request is made: every check uses a fake `fetch`. Settings go to a CMP_DATA_DIR temp folder,
never the owner's registry. The fake cookie values below are made up.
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
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
if not os.environ.get("CMP_DATA_DIR"):
    os.environ["CMP_DATA_DIR"] = tempfile.mkdtemp(prefix="cmp_tests_sessions_")
if sys.platform == "win32":
    os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(os.environ.get("WINDIR", r"C:\\Windows"), "Fonts"))

try:
    import PySide6.QtWidgets  # noqa: F401

    QT_ERROR = ""
except ImportError as error:  # pragma: no cover
    QT_ERROR = str(error)

requires_qt = unittest.skipIf(bool(QT_ERROR), f"Qt not available on this machine: {QT_ERROR}")

NETSCAPE_FB = (
    "# Netscape HTTP Cookie File\n"
    ".facebook.com\tTRUE\t/\tTRUE\t1999999999\tc_user\t100000000000001\n"
    "#HttpOnly_.facebook.com\tTRUE\t/\tTRUE\t1999999999\txs\tfake-xs-value-1234\n"
    ".example.com\tTRUE\t/\tTRUE\t1999999999\tother\tdropped\n"
)
JSON_TIKTOK = '[{"domain": ".tiktok.com", "name": "sessionid", "value": "fakefakefake9876"}, ' \
              '{"domain": ".tiktok.com", "name": "tt_csrf_token", "value": "abc"}]'


def response(status=200, body="", location="", url="https://example.test/"):
    from app.services.platform_sessions import HttpResponse

    return HttpResponse(status, url, location, body)


def fake_fetch(*answers):
    """fetch() that returns the given answers in order (an Exception instance is raised)."""
    queue = list(answers)
    calls = []

    def fetch(url, headers, data=None):
        calls.append((url, headers))
        answer = queue.pop(0) if len(queue) > 1 else queue[0]
        if isinstance(answer, Exception):
            raise answer
        return answer

    fetch.calls = calls
    return fetch


@requires_qt
class ParsingTests(unittest.TestCase):
    def test_netscape_with_domain_filter(self):
        from app.services import platform_sessions as ps

        cookies = ps.parse_cookies("facebook", NETSCAPE_FB)
        self.assertEqual(sorted(c["name"] for c in cookies), ["c_user", "xs"])

    def test_json_and_header_formats(self):
        from app.services import platform_sessions as ps

        self.assertEqual(len(ps.parse_cookies("tiktok", JSON_TIKTOK)), 2)
        header = ps.parse_cookies("instagram", "Cookie: sessionid=abc123def456; csrftoken=zz")
        self.assertEqual({c["name"] for c in header}, {"sessionid", "csrftoken"})
        youtube = ps.parse_cookies("youtube", '{"cookies": [{"host": ".google.com", "name": "SID", "value": "x1"}]}')
        self.assertEqual(youtube[0]["name"], "SID")

    def test_required_cookie_missing_is_invalid(self):
        from app.services import platform_sessions as ps

        for platform, raw in (
            ("instagram", "csrftoken=abc; mid=x"),
            ("tiktok", "tt_csrf_token=abc"),
            ("youtube", "PREF=f1; LOGIN_INFO=abc"),
            ("facebook", "c_user=1001"),  # xs missing
        ):
            with self.assertRaises(ps.CookieParseError, msg=platform):
                ps.parse_cookies(platform, raw)
        self.assertEqual(ps.check_session("facebook", [{"name": "c_user", "value": "1"}], fetch_never()).status, ps.INVALID)

    def test_unparsable_and_wrong_domain(self):
        from app.services import platform_sessions as ps

        for raw in ("", "   ", "[not json", "just some words"):
            with self.assertRaises(ps.CookieParseError):
                ps.parse_cookies("tiktok", raw)
        with self.assertRaises(ps.CookieParseError):  # Facebook cookies pasted into the TikTok card
            ps.parse_cookies("tiktok", NETSCAPE_FB)

    def test_masking_never_shows_values(self):
        from app.services import platform_sessions as ps

        cookies = ps.parse_cookies("facebook", NETSCAPE_FB)
        summary = ps.masked_summary(cookies)
        self.assertIn("2 cookies", summary)
        self.assertIn("c_user", summary)
        self.assertNotIn("100000000000001", summary)
        self.assertNotIn("fake-xs-value", summary)
        self.assertEqual(ps.mask_value("fake-xs-value-1234"), "••••••1234")
        self.assertEqual(ps.mask_value("short"), "••••••")

    def test_time_format(self):
        from app.services import platform_sessions as ps

        self.assertEqual(ps.format_time("2026-12-03T09:05:00"), "03 Dec 2026 09:05")
        self.assertEqual(ps.format_time("garbage"), "")


def fetch_never():
    def fetch(*_args, **_kwargs):
        raise AssertionError("no request expected")

    return fetch


@requires_qt
class StatusMappingTests(unittest.TestCase):
    IG = [{"name": "sessionid", "value": "1%3Afake"}, {"name": "csrftoken", "value": "c"}]
    TT = [{"name": "sessionid", "value": "fake"}]
    YT = [{"name": "SID", "value": "fake", "domain": ".youtube.com"}, {"name": "SAPISID", "value": "s", "domain": ".youtube.com"}]
    FB = [{"name": "c_user", "value": "1001"}, {"name": "xs", "value": "fake"}]

    def check(self, platform, cookies, *answers):
        from app.services import platform_sessions as ps

        return ps.check_session(platform, cookies, fake_fetch(*answers))

    def test_instagram(self):
        from app.services import platform_sessions as ps

        alive = self.check("instagram", self.IG, response(200, '{"form_data": {"username": "demo.user"}, "status": "ok"}'))
        self.assertEqual((alive.status, alive.username), (ps.ALIVE, "demo.user"))
        self.assertTrue(alive.checked_at)
        self.assertEqual(self.check("instagram", self.IG, response(302, location="https://www.instagram.com/accounts/login/?next=x")).status, ps.EXPIRED)
        self.assertEqual(self.check("instagram", self.IG, response(302, location="/challenge/action/?x")).status, ps.VERIFICATION)
        self.assertEqual(self.check("instagram", self.IG, response(400, '{"message": "checkpoint_required", "checkpoint_url": "/c"}')).status, ps.VERIFICATION)
        self.assertEqual(self.check("instagram", self.IG, response(403, '{"message": "login_required"}')).status, ps.EXPIRED)
        # Dec 2026 answer: form_data without a username -> still signed in; username from the user's info (best effort)
        new_shape = '{"form_data": {"first_name": "", "profile_edit_params": {"username": {}}}, "status": "ok"}'
        ig = self.IG + [{"name": "ds_user_id", "value": "12345"}]
        alive = self.check("instagram", ig, response(200, new_shape), response(200, '{"user": {"username": "demo.user"}}'))
        self.assertEqual((alive.status, alive.username), (ps.ALIVE, "demo.user"))
        alive = self.check("instagram", self.IG, response(200, new_shape))  # no ds_user_id: no second request
        self.assertEqual((alive.status, alive.username), (ps.ALIVE, ""))
        odd = self.check("instagram", self.IG, response(200, '{"status": "ok"}'))
        self.assertEqual(odd.status, ps.UNREACHABLE)  # unknown answer is never Connected or Expired

    def test_tiktok(self):
        from app.services import platform_sessions as ps

        alive = self.check("tiktok", self.TT, response(200, '{"message": "success", "data": {"username": "tt.user", "user_id": 1}}'))
        self.assertEqual((alive.status, alive.username), (ps.ALIVE, "tt.user"))
        expired = self.check("tiktok", self.TT, response(200, '{"data": {"error_code": 13, "name": "session_expired"}, "message": "error"}'))
        self.assertEqual(expired.status, ps.EXPIRED)

    def test_youtube(self):
        from app.services import platform_sessions as ps

        expired = self.check("youtube", self.YT, response(303, location="https://accounts.google.com/ServiceLogin?service=youtube"))
        self.assertEqual(expired.status, ps.EXPIRED)
        verify = self.check("youtube", self.YT, response(302, location="https://accounts.google.com/v3/signin/challenge/pwd"))
        self.assertEqual(verify.status, ps.VERIFICATION)
        page = '{"LOGGED_IN":true} ... "channelHandle":{"simpleText":"@demochannel"}'
        alive = self.check("youtube", self.YT, response(200, page))
        self.assertEqual((alive.status, alive.username), (ps.ALIVE, "@demochannel"))
        signed_out = self.check("youtube", self.YT, response(200, '{"key":"logged_in","value":"0"}'))
        self.assertEqual(signed_out.status, ps.EXPIRED)

    def test_facebook(self):
        from app.services import platform_sessions as ps

        alive = self.check("facebook", self.FB, response(200, '"USER_ID":"1001","NAME":"Jos\\u00e9 Demo","SHORT_NAME":"Jos\\u00e9"'))
        self.assertEqual((alive.status, alive.username), (ps.ALIVE, "José Demo"))
        self.assertEqual(self.check("facebook", self.FB, response(302, location="https://www.facebook.com/login.php?next=x")).status, ps.EXPIRED)
        self.assertEqual(self.check("facebook", self.FB, response(302, location="https://www.facebook.com/checkpoint/123/")).status, ps.VERIFICATION)

    def test_cookie_header_only_for_matching_domain(self):
        from app.services import platform_sessions as ps

        fetch = fake_fetch(response(303, location="https://accounts.google.com/ServiceLogin"))
        cookies = self.YT + [{"name": "NID", "value": "g", "domain": ".google.com"}]
        ps.check_session("youtube", cookies, fetch)
        url, headers = fetch.calls[0]
        self.assertIn("youtube.com", url)
        self.assertIn("SID=", headers["Cookie"])
        self.assertNotIn("NID=", headers["Cookie"])

    def test_rate_limit_and_network_errors_are_never_expired(self):
        from app.services import platform_sessions as ps

        for platform, cookies in (("instagram", self.IG), ("tiktok", self.TT), ("youtube", self.YT), ("facebook", self.FB)):
            for answer in (response(429, "Too Many Requests"), response(503, "busy"), ps.NetworkError("timeout"),
                           response(200, "<html>unexpected</html>")):
                result = self.check(platform, cookies, answer)
                self.assertEqual(result.status, ps.UNREACHABLE, f"{platform} {answer}")
                self.assertIn("try again", result.message)

    def test_no_cookies_is_not_connected(self):
        from app.services import platform_sessions as ps

        self.assertEqual(ps.check_session("tiktok", [], fetch_never()).status, ps.NOT_CONNECTED)


@requires_qt
class StorageTests(unittest.TestCase):
    def setUp(self):
        from app.services import platform_sessions as ps

        ps.clear_cookies("facebook")

    def tearDown(self):
        from app.services import platform_sessions as ps

        ps.clear_cookies("facebook")

    def test_save_load_record_clear(self):
        from app import gemini_config
        from app.services import platform_sessions as ps

        self.assertEqual(ps.stored_result("facebook").status, ps.NOT_CONNECTED)
        ps.save_cookies("facebook", NETSCAPE_FB)
        self.assertTrue(ps.has_cookies("facebook"))
        self.assertEqual(ps.stored_result("facebook").status, ps.SAVED)
        if gemini_config.can_persist_key():  # encrypted at rest: the raw value is not in the settings file
            ini = Path(os.environ["CMP_DATA_DIR"]) / "settings.ini"
            gemini_config._settings().sync()
            self.assertNotIn("fake-xs-value", ini.read_text(encoding="utf-8", errors="ignore"))
        alive = ps.test_saved("facebook", fake_fetch(response(200, '"USER_ID":"1001","NAME":"Demo Name"')))
        stored = ps.stored_result("facebook")
        self.assertEqual((stored.status, stored.username), (ps.ALIVE, "Demo Name"))
        self.assertEqual(stored.checked_at, alive.checked_at)
        ps.test_saved("facebook", fake_fetch(response(429)))  # rate limited: previous status is kept
        self.assertEqual(ps.stored_result("facebook").status, ps.ALIVE)
        ps.test_saved("facebook", fake_fetch(response(302, location="https://www.facebook.com/login.php")))
        stored = ps.stored_result("facebook")
        self.assertEqual((stored.status, stored.username), (ps.EXPIRED, ""))
        ps.clear_cookies("facebook")
        self.assertFalse(ps.has_cookies("facebook"))
        self.assertEqual(ps.stored_result("facebook").status, ps.NOT_CONNECTED)

    def test_invalid_input_keeps_previous_cookies(self):
        from app.services import platform_sessions as ps

        ps.save_cookies("facebook", NETSCAPE_FB)
        with self.assertRaises(ps.CookieParseError):
            ps.save_cookies("facebook", "c_user=1")
        self.assertTrue(ps.has_cookies("facebook"))


@requires_qt
class CardTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication

        cls.app = QApplication.instance() or QApplication(sys.argv[:1])

    def tearDown(self):
        from app.services import platform_sessions as ps

        ps.clear_cookies("tiktok")

    def wait_for(self, card, seconds=10):
        deadline = time.time() + seconds
        while card.is_testing and time.time() < deadline:
            self.app.processEvents()
            time.sleep(0.02)
        self.app.processEvents()

    def test_save_masks_and_tests_in_background(self):
        from app.services import platform_sessions as ps
        from app.widgets.platform_accounts import PLATFORMS, PlatformAccountCard

        card = PlatformAccountCard(next(s for s in PLATFORMS if s.key == "tiktok"))
        try:
            self.assertIn("Not Set Up", card.status.text())
            answer = response(200, '{"message": "success", "data": {"username": "tt.user", "user_id": 1}}')
            with mock.patch("app.services.platform_sessions.urllib_fetch", fake_fetch(answer)):
                card.load_cookie_text(JSON_TIKTOK, "cookies.json")
                card.save_cookies()
                self.wait_for(card)
                self.assertEqual(card.editor.toPlainText(), "")  # stored values are never shown again
            self.assertIn("Connected", card.status.text())
            self.assertEqual(card.account_name.text(), "tt.user")
            self.assertIn("Last tested", card.status_line)
            self.assertIn("tt.user", card.status_line)
            self.assertNotIn("fakefakefake9876", card.cookie_summary.text() + card.status_line + card.face_meta.toolTip())
            with mock.patch("app.services.platform_sessions.urllib_fetch", fake_fetch(response(429))):
                card.test_connection()
                self.wait_for(card)
            self.assertIn("Connected", card.status.text())  # not Expired
            self.assertEqual(card.status_line, "Couldn't verify connection")
            self.assertIn("Couldn't reach TikTok", card.message.text())
            with mock.patch("app.widgets.platform_accounts.QMessageBox.warning") as warning:
                card.load_cookie_text("tt_csrf_token=abc")
                card.save_cookies()
            warning.assert_not_called()  # errors are shown inline now
            self.assertIn("Not saved", card.message.text())
            self.assertIn("Saved cookies kept", card.message.text())
            self.assertTrue(ps.has_cookies("tiktok"))  # previous cookies kept
            from PySide6.QtWidgets import QMessageBox

            with mock.patch("app.widgets.platform_accounts.QMessageBox.question", return_value=QMessageBox.StandardButton.Yes):
                card.clear_cookies()
            self.assertFalse(ps.has_cookies("tiktok"))
            self.assertIn("Not Set Up", card.status.text())
            self.assertEqual(card.status_line, "Not set up")
        finally:
            card.close()
            card.deleteLater()

    def test_test_all_runs_without_modal(self):
        from app.pages.settings import SettingsPageContainer
        from app.services import platform_sessions as ps

        ps.save_cookies("tiktok", JSON_TIKTOK)
        container = SettingsPageContainer()
        try:
            page = container.page
            answer = response(200, '{"message": "success", "data": {"username": "tt.user", "user_id": 1}}')
            with mock.patch("app.services.platform_sessions.urllib_fetch", fake_fetch(answer)), \
                    mock.patch("PySide6.QtWidgets.QMessageBox.information") as info, \
                    mock.patch("PySide6.QtWidgets.QMessageBox.warning") as warning:
                page.test_all_connections()
                self.wait_for(page.platform_cards["tiktok"])
            info.assert_not_called()
            warning.assert_not_called()
            self.assertIn("Connected", page.platform_cards["tiktok"].status.text())
            self.assertTrue(page.test_all_button.isEnabled())
        finally:
            container.close()
            container.deleteLater()
            self.app.processEvents()


if __name__ == "__main__":
    unittest.main()
