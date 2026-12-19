"""Settings > Platform Accounts & AI (v1.9.0 layout): Import File / Paste / Save / Clear / Test / Test All wiring and the
Gemini AI bar (mode + Analyze toggle persistence, background Test Connection).

No real network request is made (fake checks / fake fetch). Settings go to a CMP_DATA_DIR temp folder, never the owner's
registry; QMessageBox, QFileDialog and the clipboard are mocked. The cookie values below are made up.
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
    os.environ["CMP_DATA_DIR"] = tempfile.mkdtemp(prefix="cmp_tests_accounts_")
if sys.platform == "win32":
    os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(os.environ.get("WINDIR", r"C:\\Windows"), "Fonts"))

try:
    import PySide6.QtWidgets  # noqa: F401

    QT_ERROR = ""
except ImportError as error:  # pragma: no cover
    QT_ERROR = str(error)

requires_qt = unittest.skipIf(bool(QT_ERROR), f"Qt not available on this machine: {QT_ERROR}")

JSON_TIKTOK = ('[{"domain": ".tiktok.com", "name": "sessionid", "value": "fake-tt-session-0001"}, '
               '{"domain": ".tiktok.com", "name": "tt_csrf_token", "value": "abc"}]')
EDITTHISCOOKIE_TIKTOK = ('[{"domain": ".tiktok.com", "hostOnly": false, "httpOnly": true, "name": "sessionid", '
                         '"path": "/", "sameSite": "no_restriction", "secure": true, "session": false, '
                         '"storeId": "0", "value": "fake-tt-session-0002", "id": 1}]')
NETSCAPE_FB = (
    "# Netscape HTTP Cookie File\n"
    ".facebook.com\tTRUE\t/\tTRUE\t1999999999\tc_user\t100000000000001\n"
    "#HttpOnly_.facebook.com\tTRUE\t/\tTRUE\t1999999999\txs\tfake-xs-value-1234\n"
)
TIKTOK_OK = '{"message": "success", "data": {"username": "tt.user", "user_id": 1}}'


def response(status=200, body=""):
    from app.services.platform_sessions import HttpResponse

    return HttpResponse(status, "https://example.test/", "", body)


def fetch_returning(answer):
    def fetch(url, headers, data=None):
        return answer

    return fetch


def spec(key):
    from app.widgets.platform_accounts import PLATFORMS

    return next(s for s in PLATFORMS if s.key == key)


@requires_qt
class PlatformAccountsWiringTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication

        cls.app = QApplication.instance() or QApplication(sys.argv[:1])
        cls.tmp = tempfile.TemporaryDirectory(prefix="cmp_cookie_files_")

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def setUp(self):
        self.widgets = []

    def tearDown(self):
        from app.services import platform_sessions as ps

        for widget in self.widgets:
            self.wait_idle(widget)
            widget.close()
            widget.deleteLater()
        self.app.processEvents()
        for key in ("tiktok", "facebook", "youtube"):
            ps.clear_cookies(key)

    # ---------------------------------------------------------------- helpers
    def card(self, key):
        from app.widgets.platform_accounts import PlatformAccountCard

        card = PlatformAccountCard(spec(key))
        self.widgets.append(card)
        return card

    def wait_idle(self, widget, seconds=10):
        cards = list(getattr(getattr(widget, "page", None), "platform_cards", {}).values()) or [widget]
        deadline = time.time() + seconds
        while any(getattr(c, "is_testing", False) for c in cards) and time.time() < deadline:
            self.app.processEvents()
            time.sleep(0.02)
        self.app.processEvents()

    def write(self, name, text):
        path = Path(self.tmp.name) / name
        path.write_text(text, encoding="utf-8")
        return str(path)

    # ---------------------------------------------------------------- import / paste
    def test_import_json_and_netscape_fill_editor(self):
        card = self.card("tiktok")
        path = self.write("tiktok.json", JSON_TIKTOK)
        never = mock.patch("app.services.platform_sessions.urllib_fetch", fetch_returning(response(429)))
        with never, mock.patch("app.widgets.platform_accounts.QFileDialog.getOpenFileName",
                               return_value=(path, "")) as dialog:
            card.import_cookies()
            dialog.assert_called_once()
            self.assertEqual(card.editor.toPlainText(), JSON_TIKTOK)
            self.assertEqual(card.message.text(), "Testing…")  # auto-test started at once
            self.wait_idle(card)
            self.assertTrue(card.import_file(self.write("etc.json", EDITTHISCOOKIE_TIKTOK)))
            self.assertEqual(card.editor.toPlainText(), EDITTHISCOOKIE_TIKTOK)
            self.wait_idle(card)

            facebook = self.card("facebook")
            self.assertTrue(facebook.import_file(self.write("cookies.txt", NETSCAPE_FB)))
            self.assertEqual(facebook.editor.toPlainText(), NETSCAPE_FB)
            self.wait_idle(facebook)

    def test_invalid_import_shows_error_and_keeps_editor(self):
        card = self.card("tiktok")
        card.load_cookie_text("keep this text")
        for name, text in (("bad.txt", "hello world, not cookies"), ("bad.json", "{not json"),
                           ("empty.json", '{"foo": 1}'), ("header.txt", "sessionid=abc; other=1")):
            self.assertFalse(card.import_file(self.write(name, text)), name)
            self.assertEqual(card.editor.toPlainText(), "keep this text", name)
            self.assertFalse(card.message.isHidden(), name)
            self.assertIn("Nothing was imported", card.message.text(), name)
        with mock.patch("app.widgets.platform_accounts.QFileDialog.getOpenFileName", return_value=("", "")):
            card.import_cookies()  # cancelled dialog: nothing changes
        self.assertEqual(card.editor.toPlainText(), "keep this text")

    def test_paste_cookies_from_clipboard(self):
        card = self.card("tiktok")
        clipboard = mock.Mock()
        clipboard.text.return_value = JSON_TIKTOK
        with mock.patch("app.widgets.platform_accounts.QApplication.clipboard", return_value=clipboard), \
                mock.patch("app.services.platform_sessions.urllib_fetch", fetch_returning(response(429))):
            card.paste_from_clipboard()
            self.assertEqual(card.editor.toPlainText(), JSON_TIKTOK)
            self.wait_idle(card)
        clipboard.text.return_value = "   "
        with mock.patch("app.widgets.platform_accounts.QApplication.clipboard", return_value=clipboard):
            card.paste_from_clipboard()
        self.assertEqual(card.editor.toPlainText(), JSON_TIKTOK)  # empty clipboard / failed test keeps the editor
        self.assertIn("clipboard is empty", card.message.text())

    # ---------------------------------------------------------------- save / restart
    def test_save_validates_then_restart_shows_saved_state_and_last_result(self):
        from app.services import platform_sessions as ps

        card = self.card("tiktok")
        card.load_cookie_text('[{"domain": ".tiktok.com", "name": "tt_csrf_token", "value": "abc"}]')
        self.assertFalse(card.save_cookies())  # missing sessionid
        self.assertIn("sessionid", card.message.text())
        self.assertFalse(ps.has_cookies("tiktok"))
        card.load_cookie_text(JSON_TIKTOK)
        with mock.patch("app.services.platform_sessions.urllib_fetch", fetch_returning(response(200, TIKTOK_OK))):
            self.assertTrue(card.save_cookies())
            self.assertIn("Testing", card.status.text())
            self.wait_idle(card)
        self.assertEqual(card.editor.toPlainText(), "")  # never shown again
        self.assertIn("Connected", card.status.text())
        self.assertTrue(ps.has_cookies("tiktok"))

        restarted = self.card("tiktok")  # a new widget = app restart (settings are re-read)
        self.assertIn("Connected", restarted.status.text())
        self.assertTrue(restarted.status_line.startswith("Last tested "))
        self.assertIn("tt.user", restarted.status_line)
        self.assertEqual(restarted.editor.toPlainText(), "")
        self.assertIn("Saved cookies (encrypted)", restarted.editor.placeholderText())
        self.assertNotIn("fake-tt-session", restarted.status_line + restarted.face_meta.toolTip())

        with mock.patch("app.services.platform_sessions.urllib_fetch", fetch_returning(response(429))):
            restarted.test_connection()
            self.wait_idle(restarted)
        again = self.card("tiktok")
        self.assertIn("Connected", again.status.text())  # 429 never marks Expired
        self.assertEqual(again.status_line, "Couldn't verify connection")  # persisted across restart

    # ---------------------------------------------------------------- clear
    def test_clear_removes_only_that_platform(self):
        from app.services import platform_sessions as ps

        ps.save_cookies("tiktok", JSON_TIKTOK)
        ps.save_cookies("facebook", NETSCAPE_FB)
        tiktok, facebook = self.card("tiktok"), self.card("facebook")
        tiktok.load_cookie_text("draft")
        with mock.patch("app.widgets.platform_accounts.QMessageBox") as box:
            tiktok.clear_cookies()
        self.assertEqual(box.method_calls, [])  # no confirmation popup (v1.16.0)
        self.assertFalse(ps.has_cookies("tiktok"))
        self.assertEqual(tiktok.editor.toPlainText(), "")
        self.assertEqual(tiktok.status_line, "Not set up")
        self.assertIn("Not Set Up", tiktok.status.text())
        self.assertTrue(ps.has_cookies("facebook"))
        facebook.refresh_status()
        self.assertIn("Not Tested", facebook.status.text())
        self.assertEqual(self.card("facebook").status_line, "Cookies saved · not tested yet")

    # ---------------------------------------------------------------- test / test all
    def test_test_all_updates_each_card_in_background(self):
        from app.pages.settings import SettingsPageContainer
        from app.services import platform_sessions as ps

        ps.save_cookies("tiktok", JSON_TIKTOK)
        ps.save_cookies("facebook", NETSCAPE_FB)

        def slow(status, name="", delay=0.4):
            def check(cookies, fetch):
                time.sleep(delay)
                return ps.CheckResult(status, f"fake {status}", name)

            return check

        checks = {"tiktok": slow(ps.ALIVE, "tt.user", 0.3), "facebook": slow(ps.EXPIRED, delay=0.6)}
        container = SettingsPageContainer()
        self.widgets.append(container)
        page = container.page
        with mock.patch.dict(ps.CHECKS, checks), \
                mock.patch("PySide6.QtWidgets.QMessageBox.information") as info, \
                mock.patch("PySide6.QtWidgets.QMessageBox.warning") as warning:
            started = time.time()
            page.test_all_connections()
            self.assertLess(time.time() - started, 0.25)  # returned at once: checks run in threads
            self.assertIn("Testing", page.platform_cards["tiktok"].status.text())
            self.assertIn("Testing", page.platform_cards["facebook"].status.text())
            self.assertFalse(page.test_all_button.isEnabled())
            deadline = time.time() + 10
            while page.platform_cards["tiktok"].is_testing and time.time() < deadline:
                self.app.processEvents()
                time.sleep(0.02)
            self.assertIn("Connected", page.platform_cards["tiktok"].status.text())
            self.assertTrue(page.platform_cards["facebook"].is_testing)  # independent: still running
            self.wait_idle(container)
        info.assert_not_called()
        warning.assert_not_called()
        self.assertIn("Expired", page.platform_cards["facebook"].status.text())
        self.assertIn("Not Set Up", page.platform_cards["youtube"].status.text())
        self.assertTrue(page.test_all_button.isEnabled())
        self.assertEqual(ps.stored_result("facebook").status, ps.EXPIRED)  # persisted

    def test_single_card_test_runs_in_background(self):
        from app.services import platform_sessions as ps

        ps.save_cookies("facebook", NETSCAPE_FB)
        card = self.card("facebook")

        def check(cookies, fetch):
            time.sleep(0.3)
            return ps.CheckResult(ps.ALIVE, "ok", "Fake Name")

        with mock.patch.dict(ps.CHECKS, {"facebook": check}):
            self.assertTrue(card.test_connection())
            self.assertIn("Testing", card.status.text())
            self.assertEqual(card.status_line, "Testing connection…")
            self.wait_idle(card)
        self.assertIn("Connected", card.status.text())
        self.assertIn("Fake Name", card.status_line)

    def test_cookie_help_dialog_opens(self):
        from app.pages.settings import SettingsPageContainer
        from app.widgets.platform_accounts import CookieHelpDialog

        container = SettingsPageContainer()
        self.widgets.append(container)
        with mock.patch.object(CookieHelpDialog, "exec", return_value=0) as shown:
            container.page.cookie_help_button.click()
        shown.assert_called_once()

    # ---------------------------------------------------------------- v1.16.0 auto-test flow
    def test_ctrl_v_autotests_and_saves_on_success(self):
        from PySide6.QtCore import QMimeData

        from app.services import platform_sessions as ps

        card = self.card("tiktok")
        self.assertFalse(hasattr(card, "save_button"))
        mime = QMimeData()
        mime.setText(JSON_TIKTOK)
        with mock.patch("app.services.platform_sessions.urllib_fetch", fetch_returning(response(200, TIKTOK_OK))):
            card.editor.insertFromMimeData(mime)  # what Ctrl+V / context-menu Paste call
            self.assertIn("Testing", card.status.text())
            self.assertFalse(ps.has_cookies("tiktok"))  # nothing stored before the test passes
            self.wait_idle(card)
        self.assertTrue(ps.has_cookies("tiktok"))
        self.assertIn("Connected", card.status.text())
        self.assertIn("cookies saved (encrypted)", card.message.text())
        self.assertEqual(card.editor.toPlainText(), "")

    def test_failed_autotest_keeps_saved_cookies(self):
        from app.services import platform_sessions as ps

        ps.save_cookies("tiktok", JSON_TIKTOK)
        before = ps.load_cookies("tiktok")
        card = self.card("tiktok")
        other = JSON_TIKTOK.replace("fake-tt-session", "other-tt-session")
        card.load_cookie_text(other)
        with mock.patch("app.services.platform_sessions.urllib_fetch", fetch_returning(response(429))):
            self.assertTrue(card.save_cookies())
            self.wait_idle(card)
        self.assertIn("Not saved:", card.message.text())
        self.assertIn("Saved cookies kept", card.message.text())
        self.assertEqual(ps.load_cookies("tiktok"), before)
        card.load_cookie_text('[{"domain": ".tiktok.com", "name": "tt_csrf_token", "value": "abc"}]')
        self.assertFalse(card.save_cookies())  # bad format: short reason, no test, saved cookies kept
        self.assertIn("sessionid", card.message.text())
        self.assertEqual(ps.load_cookies("tiktok"), before)

    def test_clear_cancels_pending_test(self):
        import threading

        from app.services import platform_sessions as ps

        gate = threading.Event()
        ok = fetch_returning(response(200, TIKTOK_OK))

        def slow(url, headers, data=None):
            gate.wait(5)
            return ok(url, headers, data)

        card = self.card("tiktok")
        card.load_cookie_text(JSON_TIKTOK)
        with mock.patch("app.services.platform_sessions.urllib_fetch", slow):
            card.save_cookies()
            self.assertTrue(card.is_testing)
            card.clear_cookies()
            self.assertFalse(card.is_testing)
            self.assertIn("Not Set Up", card.status.text())
            self.assertEqual(card.editor.toPlainText(), "")
            gate.set()
            deadline = time.time() + 5
            while time.time() < deadline:
                self.app.processEvents()
                time.sleep(0.02)
        self.assertFalse(ps.has_cookies("tiktok"))  # the cancelled test never saves
        self.assertIn("Not Set Up", card.status.text())

    # ---------------------------------------------------------------- v1.17.0 masked view + Show / Hide
    def test_saved_cookies_show_masked_and_reveal_only_that_platform(self):
        from app.services import platform_sessions as ps
        from app.widgets.platform_accounts import MASK

        ps.save_cookies("tiktok", JSON_TIKTOK)
        ps.save_cookies("facebook", NETSCAPE_FB)
        tiktok, facebook = self.card("tiktok"), self.card("facebook")
        for card in (tiktok, facebook):
            card.resize(620, 260)
            card.show()
        self.app.processEvents()
        self.assertTrue(tiktok.showing_saved_view)
        self.assertEqual(tiktok.cookie_view.names, ["sessionid", "tt_csrf_token"])
        self.assertEqual(facebook.cookie_view.names, ["c_user", "xs"])
        self.assertEqual(tiktok.cookie_view.shown_text, f"sessionid = {MASK}\ntt_csrf_token = {MASK}")
        self.assertNotIn("fake-tt-session-0001", tiktok.cookie_view.toolTip())
        self.assertEqual(tiktok.cookie_view.reveal_button.text(), "Show")
        tiktok.cookie_view.reveal_button.click()
        self.assertEqual(tiktok.cookie_view.reveal_button.text(), "Hide")
        self.assertIn("fake-tt-session-0001", tiktok.cookie_view.shown_text)
        self.assertNotIn("100000000000001", facebook.cookie_view.shown_text)  # other platform stays masked
        self.assertIn(MASK, facebook.cookie_view.shown_text)
        tiktok.hide()  # leaving the screen masks again
        self.assertFalse(tiktok.cookie_view.revealed)
        self.assertNotIn("fake-tt-session-0001", tiktok.cookie_view.shown_text)
        self.assertEqual(tiktok.cookie_view.reveal_button.text(), "Show")

    def test_ctrl_v_on_masked_view_autotests_and_failure_keeps_saved_view(self):
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        from PySide6.QtWidgets import QApplication

        from app.services import platform_sessions as ps

        ps.save_cookies("tiktok", JSON_TIKTOK)
        before = ps.load_cookies("tiktok")
        card = self.card("tiktok")
        card.show()
        self.app.processEvents()
        card.cookie_view.set_revealed(True)
        other = JSON_TIKTOK.replace("fake-tt-session", "other-tt-session")
        QApplication.clipboard().setText(other)
        with mock.patch("app.services.platform_sessions.urllib_fetch", fetch_returning(response(429))):
            QTest.keyClick(card.cookie_view, Qt.Key.Key_V, Qt.KeyboardModifier.ControlModifier)
            self.assertTrue(card.is_testing)
            self.assertIn("Testing", card.status.text())
            self.assertFalse(card.cookie_view.revealed)  # a new paste masks again
            self.assertNotIn("other-tt-session", card.cookie_view.shown_text)
            self.wait_idle(card)
        self.assertIn("Not saved:", card.message.text())
        self.assertEqual(ps.load_cookies("tiktok"), before)
        self.assertTrue(card.showing_saved_view)  # old saved cookies, masked
        card.cookie_view.set_revealed(True)
        self.assertIn("fake-tt-session-0001", card.cookie_view.shown_text)

    def test_clear_during_test_masks_and_shows_empty_editor(self):
        import threading

        from app.services import platform_sessions as ps

        ps.save_cookies("tiktok", JSON_TIKTOK)
        gate = threading.Event()
        ok = fetch_returning(response(200, TIKTOK_OK))

        def slow(url, headers, data=None):
            gate.wait(5)
            return ok(url, headers, data)

        card = self.card("tiktok")
        card.show()
        self.app.processEvents()
        card.cookie_view.set_revealed(True)
        with mock.patch("app.services.platform_sessions.urllib_fetch", slow):
            card.load_cookie_text(JSON_TIKTOK.replace("fake-tt-session", "new-tt-session"))
            card.save_cookies()
            self.assertTrue(card.is_testing)
            card.clear_button.click()
            self.assertFalse(card.is_testing)
            self.assertFalse(card.showing_saved_view)
            self.assertFalse(card.cookie_view.revealed)
            self.assertEqual(card.editor.toPlainText(), "")
            self.assertIn("Not Set Up", card.status.text())
            gate.set()
            deadline = time.time() + 3
            while time.time() < deadline:
                self.app.processEvents()
                time.sleep(0.02)
        self.assertFalse(ps.has_cookies("tiktok"))
        self.assertFalse(card.showing_saved_view)

    def test_typing_on_masked_view_switches_to_editor(self):
        from PySide6.QtTest import QTest

        from app.services import platform_sessions as ps

        ps.save_cookies("tiktok", JSON_TIKTOK)
        card = self.card("tiktok")
        card.show()
        self.app.processEvents()
        QTest.keyClicks(card.cookie_view, "s")
        self.assertFalse(card.showing_saved_view)
        self.assertEqual(card.editor.toPlainText(), "s")


@requires_qt
class GeminiBarTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication

        cls.app = QApplication.instance() or QApplication(sys.argv[:1])

    def setUp(self):
        patcher = mock.patch("app.services.browser_runtime.chrome_status", return_value=(True, "Google Chrome"))
        patcher.start()
        self.addCleanup(patcher.stop)

    def tearDown(self):
        from app import gemini_config

        gemini_config.set_preferred_mode(gemini_config.MODE_API)
        gemini_config.set_analyze_profiles(False)
        gemini_config.set_web_signed_in(False)
        gemini_config.clear_api_key()

    def bar(self):
        from app.widgets.gemini_bar import GeminiBar

        bar = GeminiBar()
        self.addCleanup(bar.deleteLater)
        return bar

    def test_mode_and_toggle_persist_across_restart(self):
        from app import gemini_config

        bar = self.bar()
        bar.set_mode(gemini_config.MODE_WEB)
        bar.analyze_toggle.setChecked(True)  # Web Chat not signed in -> refused, no popup
        self.assertFalse(bar.analyze_toggle.isChecked())
        self.assertFalse(gemini_config.analyze_profiles_enabled())
        from app.services import gemini_web

        profile = gemini_web.profile_dir()  # temp data dir: a fake (empty-file) app profile
        profile.mkdir(parents=True, exist_ok=True)
        (profile / "marker").write_text("x", encoding="utf-8")
        self.addCleanup(lambda: __import__("shutil").rmtree(profile, ignore_errors=True))
        gemini_config.set_web_signed_in(True, "someone")
        bar.refresh()
        self.assertEqual(bar.state, "web_signed_in")
        self.assertIn("Web Chat signed in", bar.status.text())
        bar.analyze_toggle.setChecked(True)
        self.assertTrue(gemini_config.analyze_profiles_enabled())

        restarted = self.bar()
        self.assertEqual(restarted.mode, gemini_config.MODE_WEB)
        self.assertTrue(restarted.mode_buttons[gemini_config.MODE_WEB].isChecked())
        self.assertFalse(restarted.mode_buttons[gemini_config.MODE_API].isChecked())
        self.assertTrue(restarted.analyze_toggle.isChecked())
        self.assertEqual(restarted.logout_button.text(), "Logout")

        restarted.set_mode(gemini_config.MODE_API)  # API not connected -> analysis switched off
        self.assertEqual(self.bar().mode, gemini_config.MODE_API)
        self.assertFalse(gemini_config.analyze_profiles_enabled())
        self.assertEqual(restarted.signin_button.text(), "Set API Key")
        self.assertEqual(restarted.state, "not_connected")

    def test_api_test_connection_runs_in_background(self):
        from app import gemini_config

        key = "AIza" + "x" * 35  # made-up key
        gemini_config.save_api_key(key)
        bar = self.bar()
        bar.set_mode(gemini_config.MODE_API)
        self.assertEqual(bar.state, "api_unverified")

        def verify(k, timeout=12.0):
            time.sleep(0.3)
            return True, "Gemini API key verified.", ["gemini-2.5-flash"]

        with mock.patch("app.gemini_config.verify_api_key", side_effect=verify):
            self.assertTrue(bar.test_connection())
            self.assertEqual(bar.state, "checking")
            deadline = time.time() + 10
            while bar.state == "checking" and time.time() < deadline:
                self.app.processEvents()
                time.sleep(0.02)
        self.assertEqual(bar.state, "api_set")
        self.assertIn("API key set", bar.status.text())
        self.assertNotIn(key, bar.info_label.toolTip() + bar.status.text())
        from PySide6.QtWidgets import QMessageBox

        with mock.patch("app.widgets.gemini_bar.QMessageBox.question", return_value=QMessageBox.StandardButton.Yes):
            bar.logout()  # API mode: Remove Key
        self.assertFalse(gemini_config.has_api_key())
        self.assertEqual(bar.state, "not_connected")

    def test_web_logout_asks_first_and_runs_existing_logout(self):
        from PySide6.QtWidgets import QMessageBox

        from app import gemini_config

        gemini_config.set_preferred_mode(gemini_config.MODE_WEB)
        bar = self.bar()
        with mock.patch("app.widgets.gemini_bar.QMessageBox.question",
                        return_value=QMessageBox.StandardButton.No), \
                mock.patch("app.services.gemini_web.logout") as logout:
            bar.logout()
        logout.assert_not_called()
        with mock.patch("app.widgets.gemini_bar.QMessageBox.question",
                        return_value=QMessageBox.StandardButton.Yes), \
                mock.patch("app.services.gemini_web.logout") as logout:
            bar.logout()
            deadline = time.time() + 10
            while bar._web_thread is not None and time.time() < deadline:
                self.app.processEvents()
                time.sleep(0.02)
        logout.assert_called_once()
        self.assertFalse(gemini_config.web_signed_in())


if __name__ == "__main__":
    unittest.main()

