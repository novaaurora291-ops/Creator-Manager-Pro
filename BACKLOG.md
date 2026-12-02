# BACKLOG.md — Pending Bugs & Improvements

Format: `- [ ] [P1/P2/P3] [area] description`. Tick `[x]` and move to CHANGELOG when done.

## Features (not built yet)
- [ ] [P1] [data] Persistent storage for videos and assets (creators done in v1.2.0).
- [ ] [P1] [gemini] Two modes: API + Web Chat (Playwright persistent profile), Preferred AI Mode selector.
- [ ] [P2] [instagram] Auto Import via the logged-in session cookies when the public endpoint rate-limits/needs login.
- [ ] [P1] [excel] Excel Sync page — real import/export (now a placeholder; Video Manager "Import" shows a demo message).
- [ ] [P2] [videos] Real video download pipeline (Download / Bulk Download only flip status to "Downloaded").
- [ ] [P2] [videos] Real upload / scheduling (Mark Uploaded / Bulk Upload are status-only).
- [ ] [P2] [reports] Reports page (placeholder).
- [ ] [P2] [settings] Settings tabs: General, Download, Upload, Storage, Appearance, Notifications, Advanced (disabled).
- [ ] [P3] [settings] "Test connection" for Facebook / YouTube / TikTok (currently capability demo messages).
- [ ] [P3] [dashboard] Date range button and statistics wired to real data.

- [ ] [P3] [gemini] In-app Google OAuth sign-in for Gemini (needs a registered Google OAuth client); today the button opens AI Studio.
- [ ] [P3] [settings] Real connection tests for TikTok / YouTube / Facebook cookies.

## Technical debt / possible bugs
- [ ] [P3] [config] `WEBVIEW2_APPLICATION = "NativeWebView2PreviewTest"` (QApplication app name) differs from the QSettings
      name "Creator Manager Pro" — rename carefully (changing it moves the WebView2 profile/cookie folder).
- [ ] [P3] [build] No packaged .exe yet (PyInstaller/Nuitka) — WebView2 plugin DLLs must be bundled.
- [ ] [P3] [tests] Add tests per page (filters, add/edit/delete flows) as features become real.

## Done (recent)
- [x] [P1] [creators] Add Creator redesign, Instagram Auto Import, Gemini analysis, SQLite storage (2026-12-03).
- [x] [P1] [settings] Platform Accounts & AI redesign + Gemini key setup (2026-12-03).
- [x] [P3] [process] Parallel-work / mid-run task rule in AGENTS.md §8 (2026-12-03).
- [x] [P3] [run] One-click launcher `RUN_APP.bat` (2026-12-02).

## Bugs reported by owner
- (none recorded yet)
