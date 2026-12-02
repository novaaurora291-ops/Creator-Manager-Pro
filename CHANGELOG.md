# CHANGELOG.md

All notable changes. Newest first. Format: `## [version] - YYYY-MM-DD` then Added / Changed / Fixed / Removed.

## [1.0.3] - 2026-12-03
### Changed
- `AGENTS.md` §8: mid-run tasks & parallel work rule (split into independent pieces, one worker per file, feature branches,
  lead integrates, tests, pushes). HANDOFF now has an "In progress / queue" section.

## [1.0.2] - 2026-12-02
### Added
- `RUN_APP.bat` — double-click launcher (auto `.venv`, auto `pip install -r requirements.txt`, starts with `pythonw`).
- `NEXT_AGENT_PROMPT.md` — copy-paste prompt for the next AI agent.
### Changed
- `AGENTS.md`: permanent rules — update HANDOFF / NEXT_AGENT_PROMPT / CHANGELOG / BACKLOG and commit+push after every
  change (§6); low-usage (~15%) wrap-up rule (§7).

## [1.0.1] - 2026-11-14
### Fixed
- Tests: offscreen GUI test uses Windows fonts folder, removing the harmless QFontDatabase warning.

## [1.0.0] - 2026-11-14 — GitHub repository & handover system
### Added
- Project imported to private GitHub repo `Creator-Manager-Pro` (from the latest Google Drive folder).
- Docs: `AGENTS.md`, `PROJECT_GUIDE.md`, `HANDOFF.md`, `BACKLOG.md`, `CHANGELOG.md`.
- `tests/test_smoke.py` (syntax, data, cookie parsing, offscreen MainWindow/page navigation).
- `RUN_TESTS.bat`, `SYNC_FROM_GITHUB.bat` (safe sync with backups), `.gitignore`, `.gitattributes`.
### Changed
- Nothing in application code.

## [pre-GitHub] — history before this repo
- GUI milestone: Dashboard, Creators (hair niches, sub-niches, audio type, advanced filter), Video Manager
  (focus/details modes, WebView2 Instagram reel preview, cookie import), My Assets, Settings > Platform Accounts.
- Fix: WebView2 created lazily on first Play (black/frozen preview root cause).
- Floating window frame: rounded corners + separate shadow window; preview anchor moved to bottom-centre.
