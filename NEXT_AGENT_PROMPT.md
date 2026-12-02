# NEXT_AGENT_PROMPT.md — paste this to the next AI agent

> Rewrite this file after every change (AGENTS.md §6) so it always matches the real state.

**Last updated:** 2026-12-03 · **Version:** 1.0.3 · **Branch:** `main`

---

You are continuing work on **Creator Manager Pro**, a Windows desktop app (Python 3.12 + PySide6 6.11.x)
in the GitHub repo `novaaurora291-ops/Creator-Manager-Pro`. Owner's PC path: `E:\ToolProjects\Creator Manager Pro`.

1. `git pull` the latest `main`.
2. Read, in order: `AGENTS.md` (permanent rules), `HANDOFF.md`, `BACKLOG.md`, `PROJECT_GUIDE.md`.
3. Run `RUN_TESTS.bat` (or `python -m unittest discover -s tests -v`) and confirm everything passes before changing code.
4. Run the app with `RUN_APP.bat` (or `python main.py`).

**Current state:** full GUI done with in-memory demo data (Dashboard, Creators, Video Manager, My Assets,
Settings > Platform Accounts). Excel Sync + Reports are placeholders. No persistence yet.

**In progress:** nothing half-done.

**Next task (P1, confirm with owner first):** add a persistence layer in `app/storage/` (SQLite) for creators,
videos and assets, keeping UI behaviour identical; then real Excel Sync import/export.

**Known bugs:** none reported. Gotchas: never create `QWebView` eagerly, never make the main window
translucent, keep PySide6 `>=6.11,<6.12` (see AGENTS.md §3).

**Rules you must follow:** after every change run tests, update `HANDOFF.md`, `NEXT_AGENT_PROMPT.md`,
`CHANGELOG.md`, `BACKLOG.md`, then commit + push (AGENTS.md §6). At ~15% remaining usage, start nothing new:
wrap up safely, test, document, push (AGENTS.md §7).
The owner may send new tasks while you work: don't drop them; split independent work across parallel workers,
one worker per file, lead agent integrates and tests (AGENTS.md §8).
