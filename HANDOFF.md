# HANDOFF.md — Latest State & Next Steps

> Keep this file 100% current. Rewrite it at the end of every milestone.
> Any AI agent: read `AGENTS.md` → this file → `PROJECT_GUIDE.md`.

**Last updated:** 2026-11-14
**Version:** 1.0.0 (GUI milestone)
**Branch:** `main` — GitHub `novaaurora291-ops/Creator-Manager-Pro` (private)

## Current state
- Complete PySide6 desktop UI: Dashboard, Creators, Video Manager, My Assets, Settings > Platform Accounts.
- Excel Sync and Reports are placeholder pages. Other Settings tabs are disabled ("Not included in this UI milestone").
- All data is fictional demo data in memory (lost on restart). No database yet.
- Instagram reel preview works through native WebView2 with imported cookies (lazy browser creation fix in place).
- Floating window frame: rounded corners + separate soft shadow window (latest change before GitHub import).
- Download / upload / Excel import buttons only change in-memory status or show demo messages.

## Last milestone — Repository & handover setup (2026-11-14)
- Imported the latest project from Google Drive (loose folder files; they are newer than the bundled
  `Creator Manager Pro.rar` — `main_window.py` floating frame + `video_preview.py` bottom-centre anchor).
- Added `AGENTS.md`, `PROJECT_GUIDE.md`, `HANDOFF.md`, `BACKLOG.md`, `CHANGELOG.md`.
- Pushed to private GitHub repo as the first commit on `main`.
- Added `tests/test_smoke.py`, `RUN_TESTS.bat`, `SYNC_FROM_GITHUB.bat`, `.gitignore`, `.gitattributes`.
- No application code was changed.
- Tests: syntax + data tests pass in the Linux sandbox; Qt tests are skipped there (no EGL) and must be
  confirmed on the Windows PC with `RUN_TESTS.bat`.

## Next steps (suggested order — confirm with owner)
1. Owner: run `SYNC_FROM_GITHUB.bat` in `Clipro`, then `RUN_TESTS.bat` — confirm all 8 tests pass on Windows.
2. Decide the next feature milestone from `BACKLOG.md` (likely: real local persistence, then Excel Sync).
3. Add persistence layer (`app/storage/`, SQLite or JSON) without changing the UI behaviour.

## Known risks / gotchas
- Never create `QWebView` eagerly; never make the main window translucent (see `AGENTS.md` §3).
- PySide6 must stay on 6.11.x (WebView2 plugin).
