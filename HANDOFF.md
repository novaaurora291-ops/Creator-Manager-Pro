# HANDOFF.md — Latest State & Next Steps

> Keep this file 100% current. Rewrite it at the end of every milestone.
> Any AI agent: read `AGENTS.md` → this file → `NEXT_AGENT_PROMPT.md` → `PROJECT_GUIDE.md`.

**Last updated:** 2026-12-03
**Version:** 1.0.3
**Branch:** `main` — GitHub `novaaurora291-ops/Creator-Manager-Pro` (private)

## Current state
- Complete PySide6 desktop UI: Dashboard, Creators, Video Manager, My Assets, Settings > Platform Accounts.
- Excel Sync and Reports are placeholder pages. Other Settings tabs are disabled ("Not included in this UI milestone").
- All data is fictional demo data in memory (lost on restart). No database yet.
- Instagram reel preview works through native WebView2 with imported cookies (lazy browser creation fix in place).
- Floating window frame: rounded corners + separate soft shadow window (latest change before GitHub import).
- Download / upload / Excel import buttons only change in-memory status or show demo messages.
- `RUN_APP.bat`: double-click launcher (creates `.venv` + installs requirements on first run, starts the app with `pythonw`, no console).

## In progress / queue
- Running: nothing.
- Queued: P1 persistence (awaiting owner OK).

## Last change — Parallel-work rule (2026-12-03)
- `AGENTS.md` §8: owner can send tasks mid-run; lead agent splits work across parallel workers, one file per worker,
  feature branches, lead integrates + tests + pushes. No application code changed.

## Earlier milestone — Launcher + workflow rules (2026-12-02)
- Added `RUN_APP.bat` (tested on the owner's PC: fresh `.venv` created, PySide6 installed, app launched).
- Added `NEXT_AGENT_PROMPT.md` (ready-to-paste prompt for the next agent).
- `AGENTS.md`: new permanent rules §6 (update 4 handover files + commit/push after every change) and
  §7 (stop new work at ~15% remaining usage, wrap up, test, document, push).
- No application code changed. Tests: 8 tests in `tests/test_smoke.py` (run result recorded in CHANGELOG).

## Previous milestone — Repository & handover setup (2026-11-14)
- Docs, tests, RUN_TESTS.bat, SYNC_FROM_GITHUB.bat added; all 8 tests pass on Windows (Python 3.12.1).

## Next steps (suggested order — confirm with owner)
1. P1: persistence layer (`app/storage/`, SQLite) without changing UI behaviour — proposed on a new branch, awaiting owner OK.
2. P1: Excel Sync page — real import/export.
3. Then P2 items from `BACKLOG.md`.

## Known risks / gotchas
- Never create `QWebView` eagerly; never make the main window translucent (see `AGENTS.md` §3).
- PySide6 must stay on 6.11.x (WebView2 plugin).
