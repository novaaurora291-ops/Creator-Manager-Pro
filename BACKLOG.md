# BACKLOG.md — Pending Bugs & Improvements

Format: `- [ ] [P1/P2/P3] [area] description`. Tick `[x]` and move to CHANGELOG when done.

## Features (not built yet)
- [ ] [P1] [data] Video Manager + My Assets: save through `library_store` (tables exist since v1.4.0) and call `log_sync()`; Reports reads them.
- [ ] [P1] [excel] Excel Sync page — real import/export (now a placeholder; Video Manager "Import" shows a demo message).
- [ ] [P2] [videos] Real video download pipeline (Download / Bulk Download only flip status to "Downloaded").
- [ ] [P2] [videos] Real upload / scheduling (Mark Uploaded / Bulk Upload are status-only).
- [ ] [P2] [settings] Settings tabs: General, Download, Upload, Storage, Appearance, Notifications, Advanced (disabled).
- [ ] [P3] [dashboard] Date range button and statistics wired to real data.

## Technical debt / possible bugs
- [ ] [P3] [config] `WEBVIEW2_APPLICATION = "NativeWebView2PreviewTest"` (QApplication app name) differs from the QSettings
      name "Creator Manager Pro" — rename carefully (changing it moves the WebView2 profile/cookie folder).
- [ ] [P3] [build] No packaged .exe yet (PyInstaller/Nuitka) — WebView2 plugin DLLs must be bundled.
- [ ] [P3] [gemini] Web Chat selectors may break when gemini.google.com changes — keep `gemini_web.py` tests current.
- [ ] [P3] [settings] Cookie checks use unofficial web endpoints (Instagram web_form_data, TikTok passport account
      info, YouTube /account, Facebook /settings); if a platform changes them, update `platform_sessions._check_*`.
- [ ] [P3] [settings] YouTube "Connected" branch (handle extraction) is unit-tested only: the provided test cookies were
      logged out. Re-verify live with fresh YouTube cookies.
- [ ] [P3] [settings] Imported Instagram cookies reach WebView2 only in memory until the preview browser is created
      (unchanged behaviour); the session test uses HTTPS, not WebView2.
- [ ] [P3] [tests] Add tests per page (filters, add/edit/delete flows) as features become real.

## Done (recent)
- [x] [P2] [settings] Real cookie Test / Save / Clear + Test All for Instagram, TikTok, YouTube, Facebook; demo texts removed (2026-12-03, v1.5.0).
- [x] [P1] [gemini] Web Chat sign-in opened Edge -> Google Chrome only, dedicated profile (2026-12-03, v1.4.1).
- [x] [P2] [reports] Reports page with real data + Excel/PDF export (2026-12-03, v1.4.0).
- [x] [P1] [gemini] Two modes: API + Web Chat, Preferred AI Mode selector (2026-12-03, v1.3.0).
- [x] [P2] [instagram] Auto Import via the saved cookie session (2026-12-03, v1.3.0).
- [x] [P1] [creators] Add Creator redesign, Instagram Auto Import, Gemini analysis, SQLite storage (2026-12-03).
- [x] [P1] [settings] Platform Accounts & AI redesign + Gemini key setup (2026-12-03).
- [x] [P3] [process] Parallel-work / mid-run task rule in AGENTS.md §8 (2026-12-03).
- [x] [P3] [run] One-click launcher `RUN_APP.bat` (2026-12-02).

## Bugs reported by owner
- (none recorded yet)
