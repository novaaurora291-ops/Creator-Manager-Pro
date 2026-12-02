# AGENTS.md — Permanent Instructions for Every AI Agent / Developer

> Read this file FIRST, then `HANDOFF.md`, `NEXT_AGENT_PROMPT.md`, then `PROJECT_GUIDE.md`, before touching any code.
> These rules are permanent. They override any default habit of the agent.

## 1. Source of truth
- **GitHub repo `novaaurora291-ops/Creator-Manager-Pro` (branch `main`) is the single source of truth.**
- Never develop from an old ZIP/RAR/Drive copy. Always start from the latest `main`.
- The owner's Windows PC (`Clipro` folder) is updated ONLY via `SYNC_FROM_GITHUB.bat`.
  So anything not pushed to GitHub does not exist for the owner.

## 2. Golden rules
1. **Never remove or break existing functionality** unless the owner explicitly asks. Refactor only when needed, and keep behaviour identical.
2. Make the **smallest change that solves the task**. No surprise rewrites, renames or restyles.
3. Keep the app **runnable after every commit** (`python main.py` must start on Windows).
4. **Never commit secrets**: Instagram/Facebook/TikTok cookies, session IDs, tokens, passwords, `.env`, personal exports. `.gitignore` blocks the common ones; still check `git status` before every commit.
5. Never log, print or persist cookie *values*. Cookies are handed to WebView2 in memory only; QSettings stores only the "imported" flag + date.
6. When unsure about the owner's intent, ask — don't guess on product decisions.

## 3. Tech constraints (do not change without approval)
- Target OS: **Windows 10/11**. Python **3.12**.
- GUI: **PySide6 pinned `>=6.11,<6.12`** (see `requirements.txt`).
- Video preview uses the **native Qt WebView2 plugin** (`QT_WEBVIEW_PLUGIN=webview2`). The QWebEngine fallback is **intentionally disabled** — don't re-add it.
- **Do not create `QWebView` eagerly.** It must be created lazily on first Play, when its host is visible (see the ROOT CAUSE FIX comments in `app/widgets/video_preview.py`). Eager creation = black/frozen preview.
- Main window is **opaque + frameless with a mask**; the shadow is a separate click-through window (`WindowShadow`). Never make the main window translucent (WebView2 stops painting in layered windows).
- `AA_DontCreateNativeWidgetSiblings` must stay set in `main.py`.

## 4. Coding rules
- Follow the existing structure: `app/pages/` = full pages, `app/widgets/` = reusable widgets, `app/data/` = data models + demo data, `app/resources/` = icons/artwork (code-drawn, no binary assets), `app/styles/theme.qss` = all styling.
- Styling goes in `theme.qss` via `objectName`s; inline `setStyleSheet` only for one-off tweaks.
- Icons via `app.resources.icons.icon(name, color, size)`; add new SVG paths to `_PATHS`.
- Responsive layouts use the existing `_apply_layout(width)` / `set_window_width()` breakpoint pattern; test at 900, 1280 and 1680 px wide.
- Type hints, `from __future__`-free modern syntax (`str | None`), 4-space indent, ~120 char lines.
- Demo data is fictional and in-memory. When adding real persistence, add it behind a clear module (e.g. `app/storage/`) and document it in `PROJECT_GUIDE.md`.

## 5. Milestone workflow (mandatory, every milestone)
1. `git pull` / start from latest `main`.
2. Implement the change.
3. **Test**: run `RUN_TESTS.bat` (or `python -m unittest discover -s tests -v`). Add/extend tests in `tests/` for new logic. Manually launch `python main.py` for UI changes when possible.
4. **Update docs**:
   - `HANDOFF.md` — always rewrite "Current state", "Last milestone" and "Next steps" so it is 100% current.
   - `CHANGELOG.md` — add an entry under a new version/date.
   - `BACKLOG.md` — tick off fixed items, add newly found bugs/ideas.
   - `NEXT_AGENT_PROMPT.md` — rewrite so the next agent can continue with zero re-discovery.
   - `PROJECT_GUIDE.md` — update if architecture, files or flows changed.
5. **Commit & push** to `main` with a clear message: `type: short summary` (types: `feat`, `fix`, `refactor`, `docs`, `test`, `chore`, `style`).
6. Tell the owner: "Milestone pushed — run SYNC_FROM_GITHUB.bat".

## 6. After EVERY change (permanent rule, owner request 2026-12-02)
Not only at milestones: after **every** change, however small:
1. Run the tests (`RUN_TESTS.bat` or `python -m unittest discover -s tests -v`).
2. Update **all four** handover files so they are 100% current:
   `HANDOFF.md`, `NEXT_AGENT_PROMPT.md`, `CHANGELOG.md`, `BACKLOG.md`.
3. `git status` (no secrets), then **commit and push to GitHub** (`main`, or the feature branch the owner approved).
Work that is not pushed does not exist for the owner or the next agent.

## 7. Low-usage wrap-up rule (permanent, owner request 2026-12-02)
When the agent's remaining daily usage / quota / context budget drops to about **15% or less**:
1. **Do not start any new task.**
2. Bring the current task to a safe, runnable stopping point (no half-written files, app still starts).
   If it can't be finished safely, revert or stash the unfinished part and describe it instead.
3. Run the tests and record the result.
4. Document in `HANDOFF.md` and `NEXT_AGENT_PROMPT.md`: what was completed, what is pending
   (with exact files/functions), known bugs, test status, and the exact next steps.
   Also update `CHANGELOG.md` and `BACKLOG.md`.
5. Commit and push, then tell the owner the work is wrapped up and pushed.
Goal: the next agent continues from exactly where this one stopped, without re-reading everything.

## 8. Mid-run tasks & parallel work (permanent, owner request 2026-12-03)
Goal: finish the tool as fast as possible without breaking it.
1. **The owner may send new tasks while you are still working.** Never ignore or drop them, and never make the owner wait
   until the current job ends. For each new message decide:
   - a correction to the current task → apply it to the running work;
   - a separate task → queue it, or start it in parallel if it is independent.
2. **Split work into independent pieces** and, if your tooling supports sub-agents / parallel workers, run them in
   parallel (e.g. one on `app/storage/`, one on the Excel Sync page, one on tests). One lead agent owns the plan.
3. **Never let two workers edit the same file at the same time.** Give each worker its own files/area; if they must
   touch a shared file (`main_window.py`, `theme.qss`, docs), the lead agent makes that edit after they finish.
4. Bigger parallel features go on their own branch (`feat/<name>`); the lead merges into `main` only after tests pass.
5. The lead agent integrates the results, runs all tests, then applies §6 (update the 4 handover files, commit, push).
6. Track the queue in `HANDOFF.md` → "In progress / queue" so the owner and the next agent see what is running and pending.

## 9. Language
- Code, comments and docs: English. Communication with the owner: Roman Urdu / English, as the owner writes.
