# HANDOFF.md — Latest State & Next Steps

> Keep this file 100% current. Rewrite it at the end of every milestone.
> Any AI agent: read `AGENTS.md` → this file → `NEXT_AGENT_PROMPT.md` → `PROJECT_GUIDE.md`.

**Last updated:** 2026-12-03
**Version:** 1.2.0
**Branch:** `main` — GitHub `novaaurora291-ops/Creator-Manager-Pro` (private)

## Current state
- Complete PySide6 desktop UI: Dashboard, Creators, Video Manager, My Assets, Settings > Platform Accounts.
- Excel Sync and Reports are placeholder pages. Other Settings tabs are disabled ("Not included in this UI milestone").
- Creators are stored permanently in SQLite (`creator_store`); videos/assets are still in-memory demo data.
- Instagram reel preview works through native WebView2 with imported cookies (lazy browser creation fix in place).
- Floating window frame: rounded corners + separate soft shadow window (latest change before GitHub import).
- Download / upload / Excel import buttons only change in-memory status or show demo messages.
- `RUN_APP.bat`: double-click launcher (creates `.venv` + installs requirements on first run, starts the app with `pythonw`, no console).

## In progress / queue
- Next (owner asked 2026-12-03): Gemini two modes — API mode (key, model, Test, Save, Disconnect) and Web Chat
  mode (Playwright persistent profile separate from Chrome, manual Google login, session reuse, Test / Re-login /
  Logout), "Preferred AI Mode" selector in Settings; creator analysis uses the selected mode. Secrets stay local.
- Queued: Excel Sync (P1) — waits for owner confirmation.

## Last change — Add Creator redesign + real creator storage (2026-12-03, v1.2.0)
- Dialog: Auto Import (Instagram URL/username → real fetch → photo saved locally → Gemini analysis) and Manual Add.
  All AI fields stay editable; Reanalyze; "Keep manually edited fields"; duplicate banner blocks saving.
- Storage: `creators.db` + `photos/` in the app data folder (`QStandardPaths.AppDataLocation`), never in the repo.
- Instagram endpoint is unofficial: it can rate-limit (verified 429 on 2026-12-03) or ask for login. The dialog shows
  the error and the owner can switch to Manual Add. Gemini analysis needs a verified key (Settings).
- Tests: 22 pass. Screens checked at 880 and 660 px.

## Earlier — Settings > Platform Accounts & AI redesign (2026-12-03, v1.1.0)
- `app/widgets/platform_accounts.py`: compact `PlatformAccountCard` (header + status pill + description +
  expandable **Credential Setup**: Paste Cookies, Import File, Test, Save on the card face; editor, account status
  and **Clear** inside the expandable area). Preview/Download/Upload buttons removed from the face; the same
  signals are still emitted from the card's right-click menu (functionality kept).
- Cards in a 2x2 grid (`PlatformSection` in `app/pages/settings.py`), 1 column below 760 px section width.
- New `app/widgets/gemini_card.py` (Gemini AI card under YouTube/Facebook, same container): Model combo
  (Auto + models returned by the API), Analyze creator profiles toggle (only turns on with a verified key),
  Sign in to Gemini (opens Google AI Studio — no in-app OAuth), API key field with show/hide, Test, Save.
- New `app/gemini_config.py`: key verified with a real request (`GET v1beta/models`, header `x-goog-api-key`),
  stored DPAPI-encrypted in QSettings on Windows (memory-only elsewhere); `ai_analysis_ready()` gate for AI features.
- Right panel = "Security & Connection Help", stretches to the left container's height.
- Settings tabs renamed Download / Upload; checked tab no longer clips its bold text.
- Instagram session / WebView2 code untouched (`app/instagram_session.py` unchanged).
- Tests: 13 pass on the owner's PC (new Gemini config tests + Platform Accounts redesign GUI test).
  App launched with `python main.py` without errors. Screens checked at 900 / 1280 / 1600 px.

## Earlier milestone — Launcher + workflow rules (2026-12-02)
- Added `RUN_APP.bat` (tested on the owner's PC: fresh `.venv` created, PySide6 installed, app launched).
- Added `NEXT_AGENT_PROMPT.md` (ready-to-paste prompt for the next agent).
- `AGENTS.md`: new permanent rules §6 (update 4 handover files + commit/push after every change) and
  §7 (stop new work at ~15% remaining usage, wrap up, test, document, push).
- No application code changed. Tests: 8 tests in `tests/test_smoke.py` (run result recorded in CHANGELOG).

## Previous milestone — Repository & handover setup (2026-11-14)
- Docs, tests, RUN_TESTS.bat, SYNC_FROM_GITHUB.bat added; all 8 tests pass on Windows (Python 3.12.1).

## Next steps (suggested order — confirm with owner)
1. Gemini API / Web Chat modes (owner requested 2026-12-03).
2. P1: Excel Sync page — real import/export.
3. Then P2 items from `BACKLOG.md`.

## Known risks / gotchas
- Never create `QWebView` eagerly; never make the main window translucent (see `AGENTS.md` §3).
- PySide6 must stay on 6.11.x (WebView2 plugin).
- Gemini key: never log it; only `gemini_config` reads/writes it. Google sign-in button only opens AI Studio.
