

# PROJECT_GUIDE.md — Creator Manager Pro: Architecture & Technical Guide

## 1. What the app is
**Creator Manager Pro** is a Windows desktop app (Python 3.12 + PySide6 6.11) for managing social-media
creators, their videos/reels, and the owner's own monetized assets (Instagram, Facebook, YouTube, TikTok
pages/profiles/channels/groups). The current build is a **GUI milestone**: the UI is complete and
interactive, data is **fictional demo data held in memory** (changes are lost on restart), and the
Instagram reel preview runs in a real embedded **Microsoft Edge WebView2** browser.

## 2. Run it
```bat
py -3.12 -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python main.py
```
Tests: `RUN_TESTS.bat` (or `python -m unittest discover -s tests -v`).
Requirements: Windows 10/11 with the Edge WebView2 Runtime (pre-installed on Win 11), PySide6 6.11.x
**with Addons** (the `QtWebView` webview2 plugin ships in `PySide6-Addons`).

## 3. Folder structure
```
main.py                     Entry point: env setup, WebView2 check, theme, MainWindow
requirements.txt            PySide6>=6.11,<6.12, playwright, openpyxl, yt-dlp, curl_cffi, yt-dlp-ejs
app/
  main_window.py            Frameless rounded MainWindow, HeaderBar, Sidebar, StorageCard, WindowShadow, page stack
  instagram_session.py      Singleton InstagramSession: cookie import/parse/clear, lazy QWebView, WebView2 plugin check
  webview2_mobile.py        WebView2 browser args: iPhone UA, device scale, anti-occlusion flags
  splash.py                 v1.43.0 startup splash card (StartupSplash, start_splash; CMP_NO_SPLASH=1 skips)
  data/
    sample_data.py          Creator dataclass, niches (hair niches, audio types), demo creators, stats, NAVIGATION
    video_data.py           Video dataclass, download/upload statuses, demo VIDEO_RECORDS
    asset_data.py           Asset dataclass (+ store_id / avatar_path for saved assets), platforms/types, demo assets, formatters
  pages/
    dashboard.py            Dashboard: stats, platform donut, video activity, tasks, recent activity (responsive)
    creators.py             Creators: search, grid/list view, Filter Creators funnel (niche, favourites...), details panel
    creator_dialog.py       Add/Edit creator dialog: Auto Import (bulk) + Manual Add tabs; edit/review form (+ CreatorComboBox)
    videos.py               Video Manager: filters, status tabs, bulk bar, table, pagination, focus/details modes
    video_dialog.py         Add/Edit video dialog
    assets.py               My Assets: stat cards, filters/tabs, asset cards, details panel, add/edit/delete, monetization toggle;
                            AssetForm (Manual Add / Edit form), AssetDialog (edit), AddAssetDialog (Auto Import + Manual Add tabs).
                            Saved assets = library_store rows (listed first), demo assets stay in memory (deleted demo ids
                            are remembered in library_store `deleted_demo_assets`); multi-select + right-click menu (v1.11.0, menu rebuilt v1.26.0);
                            Linked Creators unlink "×" + open creator in Creators (v1.31.0)
    settings.py             Settings: tabs (only "Platform Accounts" enabled); Platform Accounts & AI section (header with
                            Cookie Help + Test All Connections, 2x2 platform cards) + Gemini AI bar below it (v1.9.0)
    excel_sync.py           Excel Sync page (connect workbook, Validate Template, preview/conflicts, Sync Now, Auto Update, history)
    placeholder.py          Placeholder pages (legacy)
  widgets/
    common.py               Card, IconLabel, ElidedLabel, IconTile, IconButton, Pill, StatCard, ProgressRing, SparkBars...
    charts.py               DonutChart, ActivityBarChart (QPainter)
    avatar.py               Avatar / CreatorAvatar
    creators.py, creator_cards.py, creator_details.py   Creator cards, badges, details panel
    advanced_filter.py      Slide-in Filter Creators panel (v1.29 mockup layout) + AdvancedFilterState
    filter_controls.py      IconCheck (checkbox + Lucide icon + text) and SubNicheList (search + two-column list, counts)
    niche_fields.py         SubNicheSelector, AudioTypeSelector
    video_table.py, videos.py, video_details.py         Video table and details
    download_ui.py          v1.44.0 AssetChooserDialog, ActionToast (Undo), start_file_drag (QDrag local file URLs, Copy)
    download_settings_ui.py v1.49.0 DownloadTabPanel (the whole Settings > Download tab, mock_1): VideoSelectionCard
                            (Top N | All, Max videos, Min views / likes, Resolution, Sort), DownloadsSettingsCard
                            (master folder, folder structure, parallel 1-8) + "Save changes"; two columns / one
    caption_card_ui.py      v1.49.0 CaptionCard (Clipro Caption card port): pipeline steps with switches, KeyField
                            (masked key, eye, Test, balance), Gemini login row, Advanced + Local AI dropdowns
                            (v1.54.0 LocalAIDropdown: Download / Pause / Resume / Cancel, Get CUDA / Vulkan,
                            Import from Clipro, Delete; jobs in the app-wide LocalAIJobs)
    list_download.py        v1.48.1 ListDownloadCell: List View Download Status cell (bar / Queued / Downloaded /
                            Failed · Retry, Cancel menu) - mock_7
    profile_browser.py      ProfileBrowserPanel (v1.38.0): Creators centre-area browser card for Open Creator Page
                            (native WebView2 QWebView, lazy + never-hidden surface; Loading / Login / Error states)
    video_marks.py          v1.55.0 VideoMarksController: polls the creator page (runJavaScript) for the NEW /
                            Downloaded / Uploaded overlay + hover download requests (app/services/video_marks.py)
    video_preview.py        FocusVideoPreview: phone-frame Instagram reel player on WebView2 (v1.24.0: fallback only);
                            (VideoPreview poster no longer used since v1.25.0: PlayerPoster replaced it)
    video_player.py         InlineVideoPlayer (v1.24.0): Video Details in-panel QMediaPlayer (local file or resolved
                            stream), FrameView (QVideoSink frames painted by a plain widget), controls, error page;
                            v1.25.0: PlayerPoster (real blurred thumbnail), SeekSlider, overlay bar, Expand/Collapse
    video_thumbs.py         (v1.48.1: ThumbnailCell.set_download_state ring / badge) Video table thumbnails (v1.24.0): VideoThumbnailProvider (memory/disk cache, local-file
                            FrameGrabber, remote worker jobs), ThumbnailCell (frame + centred Play icon)
    reel_thumbnail.py       Async thumbnail loader (host allow-list, 8 MB cap), poster/play button
    assets.py               Asset cards, platform logos, earnings chart, AssetDetailsPanel
    platform_accounts.py    PlatformAccountCard (brand logo, status line + pill, always-visible Credential Setup: editor,
                            Paste Cookies / Import File / Clear / Test / Save, inline messages), SessionTestThread (QThread),
                            CookieHelpDialog (step-by-step export guide); CookieSecurityPanel kept but no longer shown
    gemini_bar.py           Gemini AI bar (v1.9.0): status pill, Preferred AI Mode API | Web Chat, Analyze toggle, Sign in /
                            Set API Key (GeminiKeyDialog), Test Connection, Logout / Remove Key; reuses gemini_card threads
    gemini_card.py          Older full Gemini card (unchanged; still provides ToggleSwitch, GeminiLogo, _WebThread, _VerifyThread)
    excel_sync.py           Excel Sync widgets: status cards, change preview / conflict table (Keep Excel / Keep Tool / Skip)
    bulk_import.py          Add Creator > Auto Import (v1.10.0): URL Queue (text box + queued URL list) | Import Results
                            table + Import Settings / Gemini Analysis cards, footer
    asset_performance.py    v1.42.0 Asset Details Recent Performance card + v1.50.0 PerformancePage (My Assets page, Back) (QPainter charts)
    status_tabs.py          v1.42.1 Video Manager underline status tabs (icon + label + count pill)
    asset_import.py         Add Asset > Auto Import tab: URLs box, Gemini Auto-Analyze toggle, Detected Assets table, Edit dialog
    creator_picker.py       Searchable creator picker (v1.22.0): CreatorPicker trigger + popup (search, avatar + platform
                            badge, name, "@handle • IG"), Up / Down / Enter / Esc, choice kept by creator ID
    creator_filter.py       Video Manager "All Creators" multi-select dropdown (v1.23.0): CreatorFilterButton + popup
                            (search, checkbox / serial / avatar + badge / @username rows, OR filter, QComboBox-like API)
    asset_filter.py         Video Manager asset mix (v1.45.0): AssetFilterButton + popup, MixModeSwitch ("Mixed | By
                            creator"), mixed_order / shuffled_order / by_creator_order; creator_filter asset scope
    niche_filter.py         Video Manager "All Niches" cascading menu (v1.27.0): NicheFilterButton (QComboBox-like API)
                            + NicheCascadePopup (menu + flyout in one masked Qt.Popup, window-clamped, flips left)
    pagination.py           Shared pagination (v1.23.0): PaginationBar (counter, Prev / pages / Next, "30 / page"),
                            page_bounds, showing_text, page_numbers (also used by VideosPage.page_numbers)
  resources/brand_logos.py  Full-colour Instagram / TikTok / YouTube / Facebook logos as inline SVG (BrandLogo, brand_pixmap)
  resources/splash_illustration.png  Splash line art (transparent, drawn on the lime panel)
  services/
    video_media.py          Video Manager media (v1.24.0): media_key, local_video_path, thumb cache paths,
                            platform_cookies (memory only), pick_format, resolve_stream (yt-dlp), fetch_image_bytes
    import_links.py         Bulk import link parsing: platform detection, handle normalisation, duplicates, xlsx/csv/txt
    platform_profiles.py    Real profile fetchers: Instagram (session), TikTok (headless browser), YouTube (public), Facebook (session)
    excel_template.py       Workbook layout: 4 sheets, headers, validation, conditional formatting, autofilter; create_template()
    excel_sync.py           Two-way sync engine: preview(), apply(), snapshots, backups, Sync History
    import_queue.py         ImportQueue state machine + QThreadPool workers (fetch -> photo -> Gemini -> save), service limits
    asset_performance.py    v1.42.0 performance numbers from synced snapshots only (30d / change / weekly / CSV)
    asset_import.py         Add Asset Auto Import: per-line link parsing + duplicates, AssetFetchJob (fetch -> avatar -> Gemini
                            niche/country), AssetImportRunner (shared QThreadPool), AssetRecord <-> Asset bridge, save_ready_rows
  storage/
    marks_store.py          v1.55.0 creator_checks + creator_seen (videos seen on a creator page: baseline / NEW)
    library_store.py        Videos / assets / sync_history + creator_extras (YT Status, Notes) + deleted_demo_assets (v1.11.0);
                            video_snapshots + asset_metrics (YouTube sync, v1.12.0);
                            assets has page columns since
                            v1.8.0 (handle, niche, country, email, status, avatar_path, page_type, page_monetization)
    taxonomy_store.py       v1.29 niche taxonomy tables (niches / sub_niches / niche_aliases / taxonomy_meta) seeded from
                            app/data/niches_taxonomy.json + niche link tables for creators / videos; ensure(path) is
                            idempotent and runs whenever creator_store / library_store open creators.db
    import_queue_store.py   Persistent queue: tables import_queue / import_queue_meta in creators.db (resume after restart)
  resources/
    icons.py                Inline SVG icon set -> QIcon/QPixmap
    artwork.py              Code-drawn avatars, thumbnails, badges (no image files)
  styles/theme.qss          Whole app stylesheet
  styles/excel_sync.qss     Excel Sync page styles
templates/Creator_Manager_Pro.xlsx   Bundled empty Excel Sync template
screenshots/                Reference UI screenshots per milestone (documentation only)
tests/test_smoke.py         Smoke tests (syntax, data, cookie parsing, offscreen MainWindow + all pages)
tests/test_excel_sync.py    Excel Sync: template, preview/apply, conflicts, backups, locked/invalid workbook
tests/test_bulk_import.py   Bulk import: link detection, duplicates, files, parsers, queue state machine (fake fetchers)
tests/test_bulk_import_v110.py  Auto Import v1.10.0 layout: Add to Queue / Paste / Import File / Clear, URL list, settings
                            persistence (Saving mode, Gemini, Headless), hidden options, footer actions
tests/test_asset_import.py  Add Asset Auto Import: parsing, fetch/Gemini jobs, dialog rows + statuses, edit, save, page refresh
tests/test_creator_picker.py  Import Excel "Assign unmatched" picker: name / @handle search, same-name by ID, keyboard, assign
tests/test_v123_pagination_creator_filter.py  Creators pagination (34 creators: counter, Prev / Next, reset to page 1)
                            + Video Manager creator multi-select (search, OR filter, ticks across searches, All reset)
tests/test_v153_asset_filter.py  v1.45.0 Video Manager asset mix: asset -> linked creators, Mixed / Shuffle / By creator
                            order, multi-select subset, filters + tab counts, Clear Filters, niche filter, no sub combo
tests/test_v127_niche_cascade.py  "All Niches" cascade: rows/icons order, placement, flyout side, height clamp, filter
                            sync both ways, reset semantics, keyboard, extra niche rows, central taxonomy
tests/test_v124_video_media.py  Thumbnails (local frame, cache, remote mocked, Play icon), checkbox geometry, in-panel
                            player (local plays, stream mocked, failure + fallback, page row Play); fixture video_fixture.py
```

## 3.1 Responsive / HiDPI scale (v1.30.0)
- `app/ui_scale.py`: every size in `theme.qss` and widget code is a design px at a 13 px base font. `UiScaler`
  (installed in `main.py`) turns the main window width into one factor - CSS `clamp(13px, 0.85vw, 18px)` / 13, capped
  by the window height (v1.34.0), quantised to 0.05, clamped 0.85-1.75 (v1.41.0: no user zoom any more - Settings >
  Interface size was removed, a legacy QSettings `ui/zoom` is ignored and deleted) - and, debounced, applies
  scaled QSS to the header / nav / pages and scales fixed / min / max sizes, icon sizes, margins and spacing from each
  widget's remembered design values.
- Windows DPI is Qt's job: `configure_high_dpi()` (high-DPI, PassThrough rounding; `CMP_DPI_ROUNDING=floor` = old
  behaviour). Pixmaps are drawn at `render_scale()`.
- Page rules: breakpoints on `design_width(real)`, sizes set in code with `px(design)`, hand-sized widgets marked
  `set_no_scale(widget)`, grids with `grid_columns()`, Details panels with `details_width()` / `side_panel_width()`.
  Pages may expose `apply_ui_scale()`; `MainWindow._on_ui_scale_changed` re-runs every page layout.
- v1.41.0: minimum window = the default design size 1680 x 960 (`ui_scale.minimum_window_size`), capped to the
  screen's available area. Older note: minimum window 900 x 640 (must stay clip-free; My Assets wraps chips 2 x 2, stacks the search and scrolls its summary
  cards when the list column is narrow).

## 4. Navigation
`app/data/sample_data.py::NAVIGATION` drives the sidebar and the `QStackedWidget` in `MainWindow`:
`dashboard`, `creators`, `videos` (Video Manager), `assets` (My Assets), `excel` (Excel Sync),
`reports` (placeholder), `settings`. `MainWindow.navigate(key)` switches pages (`downloader` aliases to `videos`).
Pages emit `navigateRequested(str)` to jump between pages.

## 5. Data layer
- Plain `@dataclass` models: `Creator`, `Video`, `Asset`. Lists live in module-level constants
  (`CREATOR_RECORDS`, `VIDEO_RECORDS`, asset list) and pages copy/modify them in memory.
- **No database / file persistence yet.** Only QSettings (`HKCU\Software\Creator Manager Pro`) stores
  Instagram cookie *flags* (`webview2/instagram_cookies_imported`, `..._updated`), never values.
- Creator niches include hair niches with sub-niches and audio type (Voice-over / Non Voice-over).

### 5.1 Bulk Auto Import (v1.6.0)
Add Creator > Auto Import takes many links (one per line / comma / space, or an .xlsx/.csv/.txt file).
`import_links.detect_link` detects the platform and normalises the handle; duplicates inside the list and creators
already in `creators.db` are flagged (and skipped when "Skip duplicates" is on; off = refetch + update the saved one).
`import_queue.ImportQueue` (app-wide singleton `import_queue()`) runs rows in a QThreadPool with "Parallel workers"
(1-10). Limits: headless-browser fetches (Instagram, TikTok) max 2 at once; Gemini Web Chat analysis strictly one at
a time (API mode 2); rate limits / network errors retried with backoff + jitter; Gemini Web "something went wrong"
answers retried after 12/30/60 s. Minimum followers -> "Skipped (below min)", never saved. Verified rows are saved
through `save_creator_values` (same CreatorStore + creator_photos path as Manual Add) or wait as "Ready to review"
(Review before saving / Auto-save off). Pause = in-flight rows finish, nothing new starts; Stop = queued rows ->
Cancelled, in-flight rows stop at the next step (Resume re-queues them); Retry Failed re-queues failed rows; Close =
Pause. Every change is written to `import_queue`; on the next start in-flight rows go back to Queued and the dialog
offers Resume.

**v1.10.0 layout (owner mockup).** Left card **URL Queue**: text box ("Paste profile links, one per line…"), one row
Paste List (clipboard -> text box) / Import File (xlsx/csv/txt via `extract_links_from_file` -> text box) / Clear (text box
only, the queue is never touched) / **+ Add to Queue** (`BulkImportPanel.add_to_queue`: valid + duplicate links go to the
persisted queue through `ImportQueue.add_links` and leave the box; invalid lines stay, highlighted red, with a note). Below:
"# | URL (N)" list of every queued URL with its platform icon (no row menu). Right: **Import Results** = the queue table
(counters Total / Ready / Processing / Queued / Failed, progress, # / Creator / Followers / Niche / Sub-niche / AI Analysis
/ Status, row "⋮" menu). Both are rebuilt from the same `ImportQueue` signals. Under the results: **Import Settings**
(Minimum followers, Parallel workers, Saving mode = "Review before saving" -> `review_before_saving=True` /
"Auto-save verified creators" -> `review_before_saving=False, auto_save=True`) and **Gemini Analysis** (Gemini AI analysis
-> `gemini`, Headless mode -> `gemini_headless`). The removed checkboxes (download photos, detect audio, skip duplicates,
detect niche, detect country) keep their saved values in the same settings JSON (`import_queue_meta`, creators.db) and
are still applied. Headless mode: `RowJob._analyze` passes `headless=` to the analyze service when it accepts it ->
`creator_analysis.analyze_creator(headless=)` -> the existing `gemini_web.ask(headless=)` parameter (True = hidden Chrome,
False = visible Chrome window; no effect in API mode). Footer: failure reason / progress line, Save All (N), Retry Failed,
Stop, Pause <-> Resume, Start Import ("Running…" while active; adds links still in the box first), Close. Side-by-side
from 1100 px dialog width (default size 1280 x 880, capped to the screen), stacked below.

### 5.2 Excel Sync (v1.7.0)
Workbook = `templates/Creator_Manager_Pro.xlsx` layout (Videos, Creators, My Assets, Sync History). Rows match the tool
by stable ID (`CRE-001`, `VID-001`, `AST-001` = DB id). `excel_sync_snapshot` keeps a hash of the last-synced value of
every field on each side: Excel-only change -> tool, tool-only change -> Excel, both changed (or no snapshot and
different) -> conflict shown in the preview with Keep Excel / Keep Tool / Skip. New rows are added both ways; rows
missing on one side are reported (Missing in Excel / Missing in Tool) and never deleted automatically. Apply re-checks
the workbook, refuses a locked file, backs up workbook + DB to `excel_backups/`, edits cells in place, saves atomically
(DB restored if the save fails) and appends Sync History to the workbook and `library_store`. Auto Update applies safe
changes only. Limits: Video Manager still shows in-memory demo data (videos from Excel are visible in Reports only); My Assets lists library_store assets since v1.8.0; Creator YT Status / Notes are stored in the `library_store` `creator_extras` table; followers come back from the tool in short form (e.g. "9.4M"); sheets use autofilter + conditional formatting, not Excel Table objects; clearing required cells in Excel can flag a row Invalid.

## 6. Instagram preview (WebView2) — critical design
1. `main.py` sets `QT_WEBVIEW_PLUGIN=webview2`, calls `configure_mobile_emulation()` (sets
   `WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS`) and `QtWebView.initialize()` **before** `QApplication`.
2. `find_native_webview2_plugin()` verifies the native plugin; otherwise the app shows an error and exits (code 2).
3. Cookies: user pastes/imports a JSON export, `Cookie:` header or Netscape file in Settings > Platform Accounts
   (Import File accepts only JSON / Netscape files, checked by `platform_sessions.detect_format`).
   `_parse_cookies` (5 MB cap) -> only `instagram.com`/`instagr.am` domains, no CR/LF/NUL -> handed to WebView2
   (or held in memory until the browser exists).
4. `FocusVideoPreview` creates the `QWebView` **lazily on first Play**, inside the visible top-level window,
   and only loads validated `https://(www.)instagram.com/reel(s)/<id>` URLs.
5. Session states: `not_connected`, `cookies_imported`, `login_verified`, `session_expired`.

## 7. Window frame
Frameless `QMainWindow` with rounded mask (`WINDOW_RADIUS=14`) + separate `WindowShadow` tool window
(`SHADOW_MARGIN=28`) stacked behind it via `SetWindowPos` on Windows. Custom HeaderBar handles drag,
double-click maximize, min/max/close; `QSizeGrip` bottom-right.

## 8. Testing
`tests/test_smoke.py` (stdlib `unittest`, no extra deps):
- compiles every file; checks navigation + demo data; cookie parser/domain allow-list;
- builds `MainWindow` with `QT_QPA_PLATFORM=offscreen`, visits every page, resizes to 900/1280/1680.
Qt-dependent tests auto-skip on machines without Qt libraries (e.g. Linux CI without EGL) — on the
Windows PC they run fully.

## 9. Repository & sync workflow
- GitHub `main` = source of truth. Docs: `AGENTS.md` (rules), `HANDOFF.md` (current state),
  `BACKLOG.md`, `CHANGELOG.md`, this guide.
- Owner's PC: `Clipro` folder, updated with `SYNC_FROM_GITHUB.bat` (backs up local changes before updating).
- `RUN_TESTS.bat` runs the test suite using `.venv` if present.
- `.gitignore` excludes caches, venvs, archives, logs, cookie exports, secrets and `_sync_backups/`.
- `.gitattributes` forces CRLF for `.bat` files (Windows cmd needs it).

## 10. Local PC setup (first time)
1. Install **Git for Windows** (https://git-scm.com/download/win) — keep "Git Credential Manager" enabled.
2. Install **Python 3.12** (tick "Add python.exe to PATH").
3. Put `SYNC_FROM_GITHUB.bat` in your existing `Clipro` folder and double-click it.
   First run: it backs up the whole folder into `Clipro\_sync_backups\<timestamp>\`, links the folder to
   GitHub and brings it to the latest `main` (a browser window asks you to sign in to GitHub once).
4. Create the venv once: `py -3.12 -m venv .venv` then `.venv\Scripts\python -m pip install -r requirements.txt`.
5. Run `RUN_TESTS.bat`, then `.venv\Scripts\python main.py`.
After every milestone: just double-click `SYNC_FROM_GITHUB.bat`.

## My Assets > Add Asset (v1.8.0)
- `AddAssetDialog` (`app/pages/assets.py`): tabs **Auto Import** (lime when active) and **Manual Add** (the unchanged
  asset form, `AssetForm`). Footer: Cancel + "Save Assets (N)" (N = Ready rows) / "Save Asset" in Manual Add.
- Auto Import: one URL per line -> `asset_import.parse_asset_lines` (platform auto-detect via `import_links.detect_link`,
  duplicates in the list and already on the page, invalid lines). Gemini Auto-Analyze ON = rows start fetching 800 ms
  after typing/paste stops; OFF = only Fetch Details fetches and niche/country stay Unknown. Jobs run on a shared
  QThreadPool (3 workers; Instagram/TikTok still max 2 browsers via `platform_profiles.BROWSER_SLOTS`; Gemini shares the
  bulk import locks). Avatars go to `<data dir>/asset_photos/` (unsaved ones are deleted when the dialog closes).
- Statuses: Waiting, Fetching, Analyzing, Ready, Duplicate, Failed (tooltip = reason), Invalid. Pencil = edit name /
  handle / followers / niche / country -> Ready. X = remove the row and its line.
- Save stores only Ready rows in `library_store.assets` (monetization "Not Monetized", page type by platform, url,
  handle, niche, country, avatar_path); the page reloads (`AssetsPage.reload_saved`). Manual Add / Edit / Delete /
  monetization toggle of saved assets also write to library_store; demo assets remain in-memory.

## Linked-creator photos (v1.15.0)
- Handles resolve through `CreatorPhotoIndex(saved_creators())`, set by `AssetsPage.update_creator_photos()` at the
  start of `refresh_table()`. Draw with `linked_creator_pixmap(handle, size)`; never call the network on the UI thread.

## Creators Quick Add (v1.17.0)
- `CreatorsPage.quick_add(text=None)` -> `clipboard_entries` -> `analyze_links(exists=duplicate_message)`; only valid
  links reach `queue.add_links`. Batch = `self._batch` (ids / done / added / failed / skipped); rows settle in
  `_settle_row` from `rowChanged` / `rowsReset`. Skeletons live in `pending_cards` (row id -> `PendingCreatorCard`) and
  are placed first by `_gallery_items()`; never delete them in `refresh_gallery`. Tests set `page.queue_factory`.

## Import queue dedup + cooldown (v1.17.1)
- Never create a queue row for a creator that already has one: `add_links` checks `_row_for_link` first and fills
  `last_skipped`; read queued ids from `last_added` (ids restart after a finished queue is cleared). Rate-limit
  cooldown lives in `row.payload["retry_after"]` (epoch seconds); `retry_failed` honours it.

## Masked saved cookies (v1.17.0)
- `cookie_stack` switches the editor and `SavedCookieView`; `_refresh_cookie_view` picks candidate (under test) ->
  saved -> empty editor. Values only appear after Show; `mask_values()` on hide / paste / Clear. Never put values in
  tooltips or logs.

## Platform Accounts auto-test (v1.16.0)
- New cookies: `save_cookies()` parses -> `CandidateTestThread` -> `_on_candidate_tested` saves only on ALIVE. Bump
  `_generation` to cancel. Saved cookies are never touched by a failed test.

## Edit Asset Linked Creators picker (v1.14.0)
- `AssetForm(creators=None)` builds `LinkedCreatorsPicker(saved_creator_list())`; `load(asset.creators)` checks linked
  handles (unknown handles get an initials row); `values()["creators"] = picker.handles()` (existing order, then new).
  Row keys = lower-case handle without @. Styles: "Edit Asset > Linked Creators picker" block in `theme.qss`.

## Creators multi-select + Link to Asset, Manage Linked Creators (v1.20.0)
- Shared selection code: `app/widgets/selection.py` (`SelectCheck`, `SelectionBand(dashed=)`, `RubberBandHost` with
  bandChanged / bandFinished / emptyClicked / contextRequested; pure `band_hits`, `band_selection`, `toggle_key`,
  `context_targets`). My Assets `AssetGridHost` and Creators `GalleryContainer` both subclass `RubberBandHost`.
- Creators: `CreatorsPage.checked_usernames` (separate from `selected_username` = details). Cards accept their left
  press (drag only starts on empty space); Ctrl+click / checkbox -> `toggle_checked`; plain click -> details (selection
  kept). `refresh_gallery` keeps only visible usernames. `selection_menu(username)` -> Select / Unselect / Select All
  (`_filtered_creators()`) / Unselect All / Link to Asset; `link_targets()` = whole selection if the card is selected
  (or empty space), else that card. `link_to_asset()` -> `AssetPickerDialog(library_store().list_assets())` ->
  `link_creators_to_asset(asset_id, creators)` -> `LibraryStore.link_creators` + `notify_changed`.
- Links: `app/services/creator_links.py` (case / @-insensitive `handle_key`, `merge_links`, `remove_links`,
  `link_events().changed(asset_store_id, source)`). `AssetsPage` reloads saved assets when another source changed
  links; its own changes go through `_change_links` (DB re-read + merge + save, demo assets in memory) and emit
  `linkedCreatorsChanged(identifier)`.
- `LinkCreatorsDialog(asset, creators, parent, link=, unlink=)` = Manage Linked Creators: callbacks save at once and
  return the updated Asset; rows `ManageCreatorRow` (status pill `ManageStatusPill[status]`, `ManageLinkButton` /
  `ManageUnlinkButton`); tabs `ManageTab`; unknown linked handles get a row. Styles: "v1.20.0" blocks in `theme.qss`.

## Asset Details Linked Creators: unlink "×" + open in Creators (v1.31.0)
- `app/widgets/assets.py`: `LinkedCreatorTile(username)` (avatar host 72x64 with the 56 px `LinkedCreatorAvatar`,
  `UnlinkBadge` 20 px painted "×" moved over the avatar's top-right corner, `ElidedLabel` handle); signals
  `openRequested(handle)` (avatar / handle left-click via event filter) and `unlinkRequested(handle)` (badge only).
  `UnlinkCreatorDialog(handle, asset_name)` = confirm ("Unlink @creator from this asset?", `cancel_button` default,
  `unlink_button` red). Styles: "v1.31.0" block at the end of `theme.qss`.
- `AssetDetailsPanel` signals `unlinkCreatorRequested(int, str)` + `openCreatorRequested(str)`; `_creator_tile` is an
  instance method now (one tile per linked handle in `creators_grid`).
- `AssetsPage.confirm_unlink_creator(identifier, handle)` -> dialog (`last_unlink_dialog`) -> `unlink_creators`
  (same `_change_links` path as the Manage dialog). `AssetsPage.openCreatorRequested(str)`.
- `MainWindow.creators_page` / `assets_page` (the page objects) and `open_creator_profile(handle)`;
  `CreatorsPage.find_creator(handle)` (case / @ insensitive, reloads the store once) and `show_creator(handle)` (clears
  filters hiding it, `current_page` = its page, select + details + scroll into view).

## My Assets cards + right-click menu (v1.26.0)
- `AssetCard` has no 3-dot button any more; `set_checked(True)` = `[checked="true"]` lime border (2 px `#C6F012`) + tint
  and the `SelectCheck` box alone at the top-right of the badges row (hidden = no space reserved).
- `AssetsPage.selection_menu(identifier)` (QMenu `AssetSelectionMenu`): Select All, Unselect All, separator, Open Asset,
  Edit Asset, Link / Unlink Creator, separator, Delete Assets (N). Selection rule: card already selected -> selection
  kept; unselected card -> selection replaced with it; `None` (empty space) -> unchanged. Targets =
  `menu_targets()` (= `selected_assets()`), stored as `menu.link_targets` (+ `menu.link_target` when one).
  Open / Edit enabled only for exactly one target (`_menu_open` / `_menu_edit` -> `open_asset` / `edit_asset`);
  Link -> `link_creators_for(ids)`: one id -> `link_creator`, 2+ -> `link_creators_group` (LinkCreatorsDialog over
  `group_link_asset(ids)` = stand-in Asset whose creators are the handles linked to all; callbacks
  `_change_group_links` run `_change_links` per asset). Delete -> `delete_selected` (bulk confirm).
- Icons: `AssetsPage.menu_icon(name)` = black 18 px icon + a 40 % Disabled pixmap; disabled text colour in `theme.qss`.

## My Assets Link Creators (v1.13.0, superseded by v1.20.0 above)
- `LinkCreatorsDialog(asset, creators)` in `app/widgets/link_creators.py`; creators come from
  `AssetsPage.saved_creators()` (`creator_store().list_creators()`, tests set `creators_override`). Row keys = creator id.
  Already-linked handles (case / @ insensitive vs `asset.creators`) render read-only with a Linked badge.
- `AssetsPage.link_creator(identifier)` opens it; on accept `link_creators()` appends new handles and saves once via
  `library_store.update_asset(linked_creators=...)` (demo assets: memory only). `selection_menu(identifier)` adds
  "Link Creator" (user-plus) bound to that identifier and stores it as `menu.link_target`.
- Styles: "Link Creators dialog" block at the end of `theme.qss` (lime `#B7F12B` button, `#F1FBDC` checked row).

## My Assets YouTube sync (v1.12.0)
- `app/services/youtube_sync.py`, pure Python (urllib + ElementTree), fetcher injectable (`AssetsPage.youtube_fetch`,
  tests pass fakes; `sync_in_background=False` runs inline). `sync_asset(store, asset_id)`: resolve UC id (saved id, else
  @handle/url via the public channel page) -> `FEED_URL` -> `parse_feed` -> `store.save_video_snapshots` -> asset
  `sync_status=OK`, `last_sync_at`; any exception -> `sync_status=Stale`, `sync_error`, old snapshots untouched.
- Read side: `recent_performance` = newest snapshot per video, sorted by publish date, + `gain_24h` (newest count minus
  the count closest to 24 h earlier within 24–48 h; both must have views). UI: `YouTubePerformanceBox` in
  `AssetDetailsPanel`, filled by `AssetsPage.youtube_state(asset)`; shown only for saved assets with platform YouTube.
- Tables: `video_snapshots` (append-only), `asset_metrics` (subscribers / channel_views with source; display only).

## My Assets multi-select + delete (v1.11.0)
- Grid content widget = `AssetGridHost` (`app/widgets/assets.py`). Left-drag that starts on empty space (gaps between
  cards, below the grid) shows `SelectionBand` (lime, semi-transparent, mouse-transparent child widget) and emits the
  band rect; `AssetsPage._on_band` checks every card whose geometry intersects it (Ctrl = add to the selection at drag
  start). Cards accept their own left press, so a drag never starts on a card. Plain click on empty space / Esc
  (`QShortcut`, WidgetWithChildrenShortcut on the cards scroll area) = `clear_selection`.
- State: `AssetsPage.checked_ids` (multi-select) is separate from `selected_id` (details panel). `AssetCard.set_checked`
  sets the `checked` property (QSS `QFrame#AssetCard[checked="true"]`) and shows `SelectCheck`. Ctrl+click /
  checkbox click -> `toggle_checked`; plain click -> `select_asset` (details) + clear selection. `refresh_table` keeps
  only ids the current filters show, so Delete never removes hidden assets.
- Right-click (card or empty grid) -> `open_selection_menu` -> `selection_menu()` (Select All = `_filtered()` only,
  Unselect All, Delete Assets (N) -> `delete_selected` with a QMessageBox.question confirm).
- Persistence: `_delete_assets(assets)` is the only delete path (single + bulk). Saved -> `library_store.delete_asset`
  (+ avatar file). Demo -> `library_store.add_deleted_demo_assets(ids)` (table `deleted_demo_assets(demo_id, deleted_at)`
  in creators.db); `_demo_assets()` filters them out of `ASSET_RECORDS` on every page load.
  `restore_deleted_demo_assets()` brings them back (no UI yet).

## Settings > Platform Accounts (v1.9.0)
- Storage/checks: `app/services/platform_sessions.py` (DPAPI-encrypted cookies in QSettings `platform_sessions/<p>/…`,
  Instagram via `instagram_auth`). `record_result()` persists status/username/time; an unreachable test (network / 429 /
  5xx) never changes the status but is stored as `attempt_at` / `attempt_message` -> the card line shows "Couldn't verify
  connection" until the next real result (survives restart; `last_attempt()`).
- Card flow: Import File (QFileDialog .json/.txt -> `detect_format`, invalid -> inline error, editor unchanged) / Paste
  Cookies (clipboard) -> Save (`parse_cookies` checks required cookies: IG sessionid; TikTok sessionid / sessionid_ss /
  sid_tt; YouTube SID / __Secure-1PSID / __Secure-3PSID; Facebook c_user + xs) -> encrypted -> editor cleared (placeholder
  "Saved cookies (encrypted) — paste new to replace") -> background test. Clear asks first and removes only that platform.
- Instagram check: `web_form_data` stopped returning the username (Dec 2026): `status: ok` + `form_data` = Connected; the
  username is fetched best-effort from `/api/v1/users/<ds_user_id>/info/`.

## Dashboard tiles + brand legend (v1.18.0)
- Platform Distribution legend uses BrandLogo icons (22 px), counts right-aligned (PlatformDistributionCard.legend_rows).
- Recent Creators: CreatorGalleryCard tile, CARD_HEIGHT 200 px, 5 columns when gallery width >= 760 px (3 from 480). followers_text() gives '125K Followers'. Tests: tests/test_dashboard_layout.py.

## Video Manager Import Excel (v1.19.0)
- app/services/video_import.py: read_sheet -> detect_mapping (header words + sample values) -> build_rows (parse counts/status, match creators, duplicates) -> to_records.
- app/widgets/video_import.py: VideoImportDialog (mapping combos, preview table, per-row creator combo, bulk apply). Import disabled until every ticked row has a creator.
- VideosPage.save_import writes library_store.videos and reloads; saved rows have Video.saved_id and persist edits/deletes.
- v1.21.0: header row = first of 20 rows with >=2 known header names (`_known_header_hits`), row-number columns ignored
  (`is_index_column`), counts via `parse_metric`, `match_creator` = Profile + Platform (other-platform handle = suggestion
  only), duplicates by `url_key` (no www./m./query) in the preview AND in `save_import`. Dialog: left mapping panel
  (CORE_FIELDS + "Optional fields" = OPTIONAL_FIELDS), right preview with filter chips + Assign unmatched; rows without
  a creator start unticked; rows > `EAGER_ROWS` (60) get their widgets built when scrolled into view. Styles live in
  `app/styles/video_import.qss` (set on the dialog, not in theme.qss). Video Manager pagination: `VideosPage.page_numbers`.
- v1.22.0: "Assign unmatched" = `app/widgets/creator_picker.py` `CreatorPicker` (QComboBox-like API kept, so
  `apply_bulk_creator` is unchanged; `activated` re-applies the same creator). Popup = `Qt.Popup` frame below the
  trigger: `QLineEdit` search ("Search name or @username...", search icon action) + `QListWidget` painted by
  `CreatorRowDelegate` (`creator_avatar()` = `widgets.assets.avatar_pixmap` photo / initials + `brand_pixmap` corner
  badge). Search = `video_import.filter_creators` (display name + username with / without @ via `normalize_username`).
  `CreatorOption.name / photo_path / palette` (display only, `compare=False`) come from
  `creator_photos.creator_photo(creator)` in `VideosPage.creator_options()`. Selection is by `creator_id`
  (`select_creator_id`, `VideoImportDialog._option_index`).

## Creators pagination + Video Manager creator multi-select (v1.23.0)
- Creators: `CreatorsPage._build_body` wraps `gallery_scroll` + `PaginationBar` in `gallery_panel` (the bar is
  centred under the grid, the details panel stays beside it). `refresh_gallery` slices `_ordered_creators()` (filtered,
  Quick Add's fresh creators first) with `page_bounds(total, current_page, page_size)` and builds cards for that page
  only; Quick Add skeleton cards show on page 1 only. `set_search` /
  `apply_advanced_filters` (niche + Favorites too since v1.39.1) / `clear_filters` / `set_page_size` set `current_page = 1`. Multi-select keys are checked
  against `_filtered_creators()` (all pages), so Select All / Link to Asset cover every page of the current results.
- Video Manager: `filter_combos["creator"]` is a `CreatorFilterButton` (not a QComboBox). Options =
  `VideosPage._creator_filter_options(usernames)` -> `vi.CreatorOption` (name / photo / palette from
  `creator_photos.creator_photo(creator_for(username))`). `selectionChanged(list)` -> `VideosPage.set_creator_filter`
  -> `selected_creators` (OR match in `_filtered_videos`). QComboBox-like `currentText` / `setCurrentText` /
  `setCurrentIndex` kept for `save_import`, `clear_filters` and tests. Avatars: `creator_filter.filter_avatar`
  (saved photo -> `creator_picker.creator_avatar`; no photo -> `artwork.avatar` portrait + brand badge).

## Video Manager thumbnails + in-panel player (v1.24.0)
- Sources per row: `video_media.local_video_path(url, Video.local_path)` (column `library_store.videos.local_path`, or
  `<data dir>/video_downloads/<media_key>.<ext>`; `media_key` = `ig_<shortcode>` for Instagram, else `v_<sha1[:16]>`).
- Thumbnails: `VideoTable.set_videos` -> `thumbnail_provider().request(url, local_path, thumbnail_url, thumbnail_path)`
  -> `ready(key, QImage)` -> `ThumbnailCell.set_image`. Order: memory -> `<data dir>/video_thumbnails/<key>.jpg` ->
  saved local thumbnail -> `FrameGrabber` (local file) -> `_RemoteThumbJob` (saved `thumbnail_url` or
  `resolve_stream(url).thumbnail_url`, then `fetch_image_bytes`). Failures are remembered per session (placeholder).
  Remote fetches are skipped when `QT_QPA_PLATFORM=offscreen` (tests) unless `CMP_ONLINE_MEDIA=1`, or with
  `CMP_OFFLINE_MEDIA=1`.
- Play: thumbnail Play icon + Actions Play -> `VideoTable.playRequested` -> `VideosPage.play_video` (select row ->
  `VideoDetailsPanel.play_inline`). Poster Play Video -> `InlineVideoPlayer.play`: local file, else
  `_ResolveJob(resolve_stream)` on the global QThreadPool -> `QMediaPlayer.setSource(stream)`. Errors -> message page
  (Try Again clears the stream cache; "Open Reel Preview" -> `fallbackRequested` -> `VideoDetailsPanel.playRequested`
  -> `VideosPage.show_focus_preview` = the WebView2 phone frame, unchanged).
- Cookies: `video_media.platform_cookies(platform)` decrypts the Platform Accounts cookies (DPAPI) and hands them to
  `yt_dlp.YoutubeDL.cookiejar` in memory; no cookie file is written and errors never echo URLs.

## DB-backed niche taxonomy + Filter Creators v1.29.0
- Source of truth: `creators.db` tables `niches` (slug, name, icon, sort_order), `sub_niches` (slug, niche_slug, name,
  icon, sort_order), `niche_aliases` (kind niche|sub_niche, old text -> slug). Seeded from
  `app/data/niches_taxonomy.json` (+ `niche_taxonomy.SUB_ALIASES`) by `taxonomy_store.seed` (upsert by slug, skipped when
  the seed hash in `taxonomy_meta` is unchanged). Icons are Lucide names (`app/resources/lucide/<name>.svg`).
- Links: `creator_niche_links` (creator_id, niche_slug NULL = unmatched, source texts, method),
  `creator_sub_niche_links` (creator_id, sub_niche_slug PK), `video_niche_links` (video_id, niche_slug). Recomputed
  only when the source texts change (or once after a seed change). Stored texts are never rewritten.
- Mapping rules (`niche_taxonomy.resolve_niche`): legacy hair niche + mapped sub-niches -> sub-niche parent; exact
  name / slug; legacy_map; keyword; parent of first mapped sub-niche; else unmatched (extra filter row).
- Readers: `get_taxonomy()` (DB, cached per path, `invalidate_cache()` after writes; JSON seed fallback),
  `matches_main_niche(record, slug|label|raw)`, `record_niche_slug` / `record_sub_slugs` (loaded links first),
  `resolve_sub_slug`. Creators: `AdvancedFilterState.main_niche` slug, `sub_niches` slugs (`raw:<text>` unmatched).
  Video Manager: `filters["niche"]` = niche label (unchanged API), saved videos carry `niche_slug`.

## Niche taxonomy + "All Niches" cascade v1.27.0
- `app/data/niche_taxonomy.py` is the single source of main niches (`NicheGroup`: label, icon, stored niches it covers,
  keywords, sub-niches, "All ... Sub-Niches" label). Read it ONLY through `get_taxonomy()` and the helpers; a future
  DB-backed taxonomy replaces `get_taxonomy()` only. Stored creator / video niches are unchanged (raw strings); the
  groups are a display / filter layer (`group_for_niche`: exact member match, then keywords; else an extra row).
- `VideosPage`: `filters["niche"]` = "All" / group label / extra niche; `filters["sub_niche"]` = "All" / sub-niche.
  `NicheFilterButton.selectionChanged(niche, sub)` -> `set_niche_selection`. v1.45.0: the All Sub-Niches combo is gone;
  `set_filter("sub_niche", name)` (code / tests) still makes the niche follow the sub-niche's group. `reload_saved_videos` -> `refresh_niche_filter` (extra rows follow the videos).
- Popup geometry (global): menu at button bottom + 4, height = min(content, 12 rows, space to window bottom - 8);
  flyout top = hovered row top, height = min(content, 8 rows, window height), shifted up to fit; right of the menu,
  left when it would leave the window. One `Qt.Popup` holds both panels (union geometry + rounded mask).

## Video Details player v1.25.0 (control bar, Expand / Collapse, seek, poster)
- Poster: `PlayerPoster.set_video(video)` -> `thumbnail_provider().request(...)` (same cache as the table); memory hit
  is shown at once, otherwise the dark placeholder until `ready(key, image)` for the current `thumb_key` (others are
  ignored). `blurred_background` = downscale/upscale blur + 96/255 black tint; painted cover-cropped in the rounded box.
- Bar: `_PlayerPage.resizeEvent` puts `FrameView` + status under the whole page and `InlinePlayerControls` (40 px,
  translucent) on its bottom edge. Order: play, time, `SeekSlider`, total, mute, volume, Expand/Collapse.
- Seek: `SeekSlider` emits `scrubbed(ms)` while pressed (player: `_seeking`, label follows, throttled live
  `setPosition`) and `seekRequested(ms)` on release -> `InlineVideoPlayer.seek` (sets slider + label to the target,
  `_pending_seek` ignores positions > 1.2 s away for up to 2.5 s). Keyboard / wheel = `actionTriggered` -> seek.
- Expand: `set_expanded(True)` = min 280 px / max unlimited / Expanding policy -> `expandedChanged` ->
  `VideoDetailsPanel._set_expanded` hides `details_body` and scrolls the details scroll area to the top; the panel's
  scroll area (widgetResizable) then gives the player the rest of the viewport height. Collapse = fixed 280 px again.
  `stop()` / `show_error()` collapse, so Back to List / new selection / hide always leave expanded mode.
- Reconnect: a stream error / InvalidMedia during stream playback triggers one `play(force_refresh=True, resume_at=pos)`
  (cache cleared, re-resolved, position + paused state restored on LoadedMedia); `_awaiting_stream` ignores late
  errors of the dropped source.

## Creators in-app profile browser (v1.38.0)
- Creator Details > Open Creator Page -> `CreatorsPage.open_creator_page` -> `center_stack` shows `profile_browser`
  (`app/widgets/profile_browser.py`) with `app.services.profile_urls.resolve_creator(creator)` (saved URL validated per
  platform, else built from confirmed platform + username, else error). Back -> `close_creator_page` restores the
  `CreatorsViewState` snapshot (mode, search, chip, favorites, filters, page, page size, scroll, selection).
- WebView2: same plugin / profile as the Video Manager preview; saved Platform Accounts cookies are set in memory.
- v1.55.0 video status marks: `open_creator_page` -> `profile_browser.marks.begin(...)`; overlay script + rules in
  `app/services/video_marks.py` (Qt-free), seen videos in `app/storage/marks_store.py`, Downloaded / Uploaded from the
  library; Creator Details "N new videos" card + Download new and the hover download go `CreatorsPage
  .downloadUrlsRequested` -> `MainWindow.download_creator_urls` -> `VideosPage.download_urls` (normal queue).

## Real downloads, captions, drag-out (v1.44.0)
Services (Qt-free unless noted):
- `app/services/ytdlp_exe.py` (v1.48.1) - standalone `<data dir>\tools\yt-dlp.exe`: `start_background_update` (main.py,
  daemon thread), `check_and_update` / `install_release` (GitHub release + SHA2-256SUMS + `--version`, atomic swap,
  log `<data dir>\logs\ytdlp.log`), `youtube_dl_class()` (exe stand-in `ExeYoutubeDL` or the library fallback),
  `opts_to_args`. Used by `downloader` and `online_videos`.
- `app/services/downloader.py` - `download_video(url, out_dir, progress, cancel)` -> `DownloadResult`; yt-dlp options
  per platform ported from Clipro (`build_ydl_opts`), cookies from Platform Accounts in memory only, `friendly_error`.
- `app/services/download_robust.py` (Qt-free, v1.48.0) - Clipro download robustness used by `run_job`: network
  retries x3, offline wait (not counted), TikTok / Instagram start pacing (`Pacer`), skip a file already downloaded.
  The queue also has per-job `cancel(id)` + `jobStatus` (v1.48.0); grid cards show the state as a ring (reels_grid).
- `app/services/download_queue.py` (Qt) - `DownloadQueue` (QThreadPool, signals jobStarted / jobProgress / jobFinished),
  `run_job` = download -> caption -> sidecar. `download_fn` / `caption_fn` injectable (tests).
- `app/services/download_paths.py` - folder layout, `sanitize_name`, `move_to_uploaded` / `undo_move`, sidecar helpers.
- `app/services/asset_folders.py` - `linked_asset_names`, `resolve_asset(handle, chooser)`, `asset_links()` (v1.45.0:
  every asset + linked handles for the Video Manager Asset filter).
- `app/services/download_settings.py` - QSettings: master folder, parallel, resolution (v1.49.0), folder structure
  (v1.49.0), creator->asset choice, caption settings (pipeline steps, Advanced values), DPAPI keys (DeepSeek,
  External API, v1.44 key).
- `app/services/caption_rules.py` (ported Clipro Layer 1 + Layer 2 prompt/parser), `app/services/captions.py`
  (v1.49.0 `make_caption(raw, settings, video=, cancel=)`: Clipro pipeline 1 Original rules -> 2 DeepSeek (retry,
  CTA strip; v1.49.1 backup "2b" = same rewrite via the External API key `call_external` when DeepSeek fails) ->
  3 Gemini web (video; DeepSeek / External format repair) -> 4 Local AI -> cleaned original; `original_caption`,
  `clean_original`, legacy `call_ai`).
- v1.49.0 `app/services/gemini_caption.py` (Gemini web caption of a video file in CMP's own Chrome profile from
  `gemini_web`, Clipro selectors / markers / reply wait; account check + avatar; logout), `app/services/local_ai.py`
  (Clipro GPU check, model tiers, status, llama-server caption; v1.54.0 model download with resume + SHA-256,
  llama.cpp CUDA / Vulkan engine download into `<models>\runtime`, Clipro folder import, `run_job`), `app/services/api_balance.py`
  (DeepSeek / OpenRouter balance, DeepSeek key test; urllib).
- `app/services/drag_files.py` - ported Clipro drag rules (`drag_targets`, `split_files`, `skip_message`).
Page wiring: `VideosPage.enqueue_downloads / download_filtered / _download_finished / start_drag / mark_uploaded_many /
undo_upload / move_due_uploads`; `ReelCard.set_progress / set_selected`, thumbnail `dragStarted` / `ctrlClicked`.
Tests: `tests/test_v152_downloads.py`, `tests/test_v160_v149.py` (v1.49.0 pipeline / Caption card / Download tab).

## Video Manager Online mix (v1.46.0)
- `app/services/online_videos.py` (Qt-free): `OnlineVideo`, `OnlineTarget` (`target_for(handle, creator)` via
  `profile_urls.resolve_creator`), `OnlineResult`, `fetch_creator(target)` -> YouTube / TikTok yt-dlp flat playlist
  (`list_with_ytdlp`, `ytdlp_list_options`, cookies in memory), Facebook page `/videos/` HTML (`list_facebook`,
  `parse_facebook_videos`), Instagram `instagram_profile.fetch_instagram_profile` (`list_instagram`); disk cache
  `<data dir>/online_videos/` (`load_cached` / `save_cached`, `CACHE_TTL_S` 6 h); `ONLINE_LIMIT` 30, `FETCH_PARALLEL` 2.
- `app/services/online_queue.py` (Qt): `OnlineVideosController` (QThreadPool, `request(targets, force)`, `state`,
  `videos`, `error`, `changed` signal, `wait`; `enabled` False offscreen unless a fetcher is injected).
- Page: `VideosPage.source_mode` / `set_source_mode`, `_source_pool`, `_rebuild_online` (dedupe by
  `clipboard_import.video_key`), `_skeleton_videos`, `_asset_source_counts`, `_refresh_online_strip`,
  `refresh_online`, `flush_online`, `_materialize_online` / `add_to_library`; widgets `asset_filter.SourceSwitch`,
  `CreatorFilterButton.set_source_counts`, `ReelThumbnail.set_source`, `StatusPill.set_custom`,
  `VideoTable.addToLibraryRequested`. `Video.source` = "" | "excel" | "online". Tests: `tests/test_v154_online_mix.py`.

## Scrape filter, Clipro listing, stored results, Quick Link (v1.47.0)
- `app/services/scrape_filter.py` (Qt-free): `ScrapeFilter` (Clipro caps `scan_cap` / `match_cap`, `passes`,
  `needs_lookup`, `kind_ok`, `apply`, `served_by`, `summary`), settings `default_filter` / `save_default_filter`,
  `per_asset_enabled`, `asset_override` / `set_asset_filter`, `filter_for_asset`.
- `app/services/online_videos.py`: `scrape_creator(target, flt, full, force, progress, cancel)` (store first, then
  `scrape_youtube` / `scrape_tiktok` / v1.46 IG + FB), `_scan` (Clipro stop rules), `_lazy_listing`
  (`process=False`), `_youtube_walk`, `tiktok_video_counts`; `fetch_creator` = v1.46 API. v1.51.0:
  `video_counts(platform, url, ydl_class, cookies, cancel)` / `fetch_video_stats(video)` = one video's views / likes /
  comments (extract_flat off, `process=False`, ignore-no-formats), `OnlineVideo.comments / stats_at / needs_stats`.
  v1.53.0: `scroll_profile` (Instagram / Facebook with a saved session -> `profile_scrape`), `browser_scrape_enabled`
  (off with CMP_OFFLINE_MEDIA=1), `OnlineResult.note` (why the scroll was skipped, not cached).
- `app/services/profile_scrape.py` (v1.53.0, Qt-free, Clipro port): `clean_url`, `profile_tab_url(platform, url)`
  (IG `/<user>/reels/`, FB `/<page>/reels/` or `profile.php?id=N&sk=reels_tab`, TikTok `@user`, YouTube base),
  `is_single_video_url`, `ig_walk`, `FacebookEdgeStore`, `scroll_collect`, `verify_session`, `has_session`,
  `open_browser` (installed Edge / Chrome, cookies in memory), `run_instagram` / `run_facebook` (page object, testable
  with fakes), `scrape_instagram` / `scrape_facebook`, `ScrapeBlocked(kind)`.
- `app/storage/online_store.py`: `<data dir>/online_scrape.db` (`scrape_runs`, `online_items`, `online_targets`),
  `online_store()`, `target_key(platform, url, kind)`. v1.51.0: `online_items.comments / stats_at` (added to old
  files with ALTER TABLE), `update_stats(video_key, views, likes, comments)`, `save(..., reset_stats)`.
- `app/services/online_queue.py`: `filter_for`, `scrapeProgress`, `full_scrape`, `retry`, `stop`, `status`,
  `batch_summary`. v1.51.0 stats pass: `statsChanged`, `queue_stats`, `stop_stats`, `stats_pending`, `wait_stats`,
  `stats_priority` (page = visible cards), `stats_parallel` (= download Parallel), `stats_pacer` (TikTok / IG pace).
- UI: `app/widgets/scrape_filter_ui.py` (`ScrapeFilterForm`, `ScrapeFilterChip`, `ScrapeFilterPopover`),
  `app/widgets/scrape_settings_ui.py` (v1.48.1: `ScrapeDefaultsCard`, `PerAssetOverrideCard`, `ParallelControl` -
  shown in Settings > Download; the Scraping tab was removed), `creator_filter.py`
  (`set_scrape_status`, `scrape_rects`, footer + Stop), `VideosPage.scrape_filter / apply_scrape_filter /
  save_default_scrape_filter / full_scrape / retry_scrape / stop_scrapes`.
- Quick Link: `app/services/quick_link.py` (`parse_clipboard`, `ensure_creator`, `quick_link`),
  `AssetsPage.quick_link`, `widgets/assets.py` `QuickLinkButton` / `QuickLinkToast`, `AssetsPage.creatorAdded`.
- Tests: `tests/test_v157_scrape_quicklink.py`.

## Settings redesign (v1.58.0)
- `app/pages/settings.py`: `TABS` / `ACTIVE_TABS` (General, Platform Accounts, Download, Creator Browser, Local AI),
  `SettingsTabBar`, `SettingsPage` (`general_panel`, `platform_panel` + `platform_section` tiles + `gemini_bar`,
  `download_panel`, `browser_panel`, `local_ai_panel`, `show_settings_tab()`, staged `has_changes / save_changes /
  reset_defaults`), `SettingsPageContainer` (scroll area + sticky `SettingsBottomBar` Reset / Save).
- `app/widgets/settings_ui.py`: shared pieces - `Toggle`, `SetCard`, `ToggleRow`, `rows_with_dividers`, `Segmented`,
  `StatusChip`, `GaugeRing`, `ghost_button`, `primary_button`, `shadow`.
- `app/widgets/settings_tabs.py`: `GeneralPanel` (data folder, `StorageBar` + `LegendDot`, Clean temp & cache, About),
  `CreatorBrowserPanel` (+ `MarksPreview`, `DragTile`; preview under the toggles below 760 design px), `LocalAIPanel`
  (GPU, Model, Engine, Caption quality; jobs via `caption_card_ui.local_ai_jobs()`).
- `app/services/browser_settings.py`: QSettings `browser/*` (show_marks, hide_done, hover_download, open_control,
  again_quality, drag_uploaded, drag_ask), `values / set_value / save / reload / overlay_options()` (handed to the
  page overlay by `video_marks.apply_js(..., options)`).
- `app/services/data_storage.py`: `usage(folder)` (database / thumbnails / cache / other / total) and SAFE
  `clean_cache(folder)` (only cache folders inside `<data>/WebView2` and `<data>/gemini_chrome_profile`, plus
  `%TEMP%\cmp_lai_*` / `cmp_ytdlp_*` older than 1 h; never DB, thumbnails, cookies / Login Data, models, downloads).
- `app/widgets/download_settings_ui.py` `DownloadTabPanel`: 2 columns only when design width >= 860 and width >=
  `two_column_minimum()`; `minimumSizeHint()` = one-column minimum (so the scroll area can narrow it).
- Drag-out -> Uploaded: `CreatorsPage.file_dragged_from_page` -> `markUploadedRequested` -> `VideosPage.mark_uploaded_by_key`.
- Tests: `tests/test_v172_settings_redesign.py` (+ updated test_smoke, test_v134, test_v159, test_v160, test_v164, test_v166).

## CMP Channel Insights (v1.59.0)
- `app/services/channel_insights.py` (Qt-free): `channel_base(url)` (a YouTube channel page, any tab -> base URL,
  "" otherwise), `channel_key`, `InsightVideo`, `ChannelData`, `InsightsStore` / `insights_store()`
  (`<data dir>/channel_insights.db`: channels, channel_videos, channel_snapshots), `list_channel` (yt-dlp flat,
  newest 30 Videos + 30 Shorts), `video_details` (one video: views / likes / comments / date), `channel_followers` +
  `followers_from_label` (channel page header), `gather` (listing + details, keeps earlier reads), `compute`
  (payload: per video `o` outlier, `vpd` views/day, `lp` likes %; `ranges` 7 / 30 / 90 with KPIs, `series`, `weeks`),
  `csv_rows`, `followers_text`, `parse_followers`, `follower_change`.
- `app/services/channel_insights_js.py`: `INSIGHTS_JS` (`window.__cmpInsights`: apply / collect / remove; card after
  `yt-page-header-renderer`, badges inside each thumbnail link, `#cmp-ins-modal` report; no innerHTML - Trusted
  Types), `apply_js`, `COLLECT_JS`, `REMOVE_JS`, `parse_collect` (`href`, `req` refresh / export:<days>, `subs`).
- `app/widgets/channel_insights.py`: `InsightsController` (poll 2.5 s, cache -> page at once, background `gather`
  when missing / older than 30 min, no retry loop after a failed read, Export CSV via `save_path`), created by
  `ProfileBrowserPanel` as `self.insights` (start on `open`, stop on `stop` / close).
- Setting: `browser_settings` `show_insights` (Settings > Creator Browser > Channel insights).
- Tests: `tests/test_v173_channel_insights.py`.

## Drag-out polish + app identity (v1.59.1)
- `app/widgets/drag_confirm.py`: `MarkUploadedDialog`, `ask_mark_uploaded(parent, file, thumb, caption_copied)` ->
  (mark, dont_ask), `rounded_thumb`.
- `app/widgets/download_ui.py` `start_file_drag`: files only (no text/plain), drag kept in `_LIVE_DRAGS` 60 s.
- `VideoMarksController.drag_caption(key, path)` + clipboard copy in `start_drag`; `last_drag` for the dialog.
- `app/app_identity.py`: `set_windows_app_id()`, `app_icon()`, `icon_pixmap(size)`; main.py calls both first.

## Message boxes + mark-only (v1.59.2)
- `app/widgets/cmp_message.py`: `CmpMessageDialog`, `install()` / `uninstall()` (patches QMessageBox statics).
- `VideosPage.mark_uploaded_online`, `CreatorsPage.mark_only_from_page`, `VideoMarksController.handle_action /
  copy_caption`, `app/services/online_caption.py`, `downloader.fetch_original_caption`.

## File & caption (v1.59.3)
- `app/services/caption_format.py` (Clipro caption/file-name rules + settings), `download_queue.finish_caption`,
  `download_settings_ui.FileCaptionCard`, `AssetChooserDialog.target_folder()`.

## Several assets per creator (v1.60.0)
- One download + hard links (`download_paths.place_link`), records in `video_asset_files`; safe Uploaded move
  (`note_drag`, `recently_dragged`, `is_file_busy`, `VideosPage.move_due_uploads`).

## CMP list (v1.61.0)
Creator page toggle "Instagram | CMP list". `app/services/creator_feed.py` reads the creator's reel list inside the
signed-in Instagram view (clips/user API, feed/user fallback) into `creator_feed.db`; `app/widgets/creator_feed_view.py`
shows CMP's own grid opened at the last uploaded video (`video_marks.last_uploaded_key`), 30 older / newer at a time.



## Reel seek bar (v1.62.0)
`app/services/reel_seek.py` `SEEK_JS`: compact overlay (time, seek line, volume) on the Instagram reel under the mouse, injected with the in-app browser's URL poll.


## Appearance / dark mode (v1.63.0; v1.65.3)
`app/theme.py`: Light / Dark only (no System). Dark is generated from the light QSS (`to_dark`); write light QSS only. Python-painted colours: wrap with `QColor(theme.c(color, role))` inside paintEvent (not module constants), except colours drawn on pictures / video and white toggle knobs. Switching mode is live, no restart (v1.65.4, `theme.apply` -> `restyle_widgets`): set icons with `icons.icon/pixmap` or `lucide_icons.icon/pixmap` (they register a recipe) and own colours with `setStyleSheet` (the light original is kept), and they follow the mode; never cache a themed colour in a module constant.


## Quick Creator Analytics (v1.64.0)
Readers `app/services/quick_analytics_{ig,yt,tt,fb}.py` return raw {user, posts, reels}; `quick_analytics.compute` makes the 10 metrics; card `quick_analytics_card.py`; controller `app/widgets/quick_analytics.py`; save `pages/creators.py save_quick_creator`.

## Music Swap (v1.65.0)
app/services/music_swap.py (queue, settings, file swap) + music_swap_bridge.py (runs in the MusicSwap engine's .venv) + app/widgets/music_swap_settings.py (Settings tab). Engine code bundled in music_engine/ (v1.65.1); its venv is installed from Settings into <data dir>\\music_engine\\venv.
v1.65.6 Video Manager UI: card music button + right-click menu (video_table.row_menu), app/widgets/music_strip.py on the card picture (queued / running step 1-3 / ready / done / failed), Music Swap tab + pill, app/widgets/music_review.py. The queue (music_queue()) is keyed by the library id; one job at a time, below-normal priority, progress repaints one card. v1.65.7 creator page: video_marks MARKS_JS reel menu (#cmp-cmenu: hover dots + right-click) and music pills; actions go VideoMarksController.musicActionRequested -> CreatorsPage.musicFromPageRequested -> MainWindow.music_from_creator_page -> VideosPage.music_from_page.
