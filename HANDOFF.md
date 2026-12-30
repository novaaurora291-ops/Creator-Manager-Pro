


# HANDOFF.md — Latest State & Next Steps

> Keep this file 100% current. Rewrite it at the end of every milestone.
> Any AI agent: read `AGENTS.md` → this file → `NEXT_AGENT_PROMPT.md` → `PROJECT_GUIDE.md`.

**Last updated:** 2026-12-20 PKT
**Version:** 1.65.7
**Branch:** `main` — GitHub `novaaurora291-ops/Creator-Manager-Pro` (private)

## LAST CHANGE - v1.65.6 + v1.65.7 Music Swap UI: Video Manager cards + creator page reel menu (2026-12-30 PKT)
Owner approved mock_ms_card.png (8abbafd9) and mock_creator_menu.png (6bcecce2: "implement, all functional, every
video its own status, the UI must never hang while music is made").
- app/services/music_swap.py: queue order / position / cancel (queued or running, watcher kills the engine), progress
  dict + step_of() (1 Finding music, 2 Generating, 3 Mixing), changed signal, BELOW_NORMAL priority + thread cap
  (cpu-2), original_of / restore_original, ACTIVE / TAB statuses.
- app/widgets/music_strip.py (painted strip on the card picture), app/widgets/music_review.py (CmpMessageDialog).
- reels_grid.ReelCard: "music" footer button (only Downloaded + saved), set_music(), right-click contextRequested.
- video_table.row_menu: Play / Open folder / Swap music / for N selected / Review / Restore / Cancel.
- VideosPage: swap_music(_many/_selected), cancel_music, review_music, restore_music, play_from_menu, Music Swap tab,
  music_pill (right of the tabs row), _music_progress repaints one card only, music_from_page (creator page acts),
  Download + swap (_swap_after_keys -> forced replace after the download).
- Video.music_status / music_note (from library rows).
- Creator page: video_marks MARKS_JS reel menu (#cmp-cmenu, hover dots + contextmenu), music pills / progress /
  ready row, legend chip (opts.mq); ACTIONS ms dlms msx rev rest play link notnew vm; controller music_for(),
  musicActionRequested / notNewRequested; creators.musicFromPageRequested -> main_window.music_from_creator_page.
- Tests: test_v186_music_swap_ui.py, test_v187_creator_reel_menu.py. Visual: offscreen grid shot + Edge headless
  render of the overlay menu (C:\Users\Public\cmp_v149_work\menu_test.html).
- Next: v1.65.8 review dialog with timeline (mock_m3); creator page drag lag not measured yet.

## PREVIOUS CHANGE - v1.65.5 Smooth drag out of Video Manager (2026-12-30 PKT)
Owner (7912dc04 voice): "UI lags a lot while I drag a video / drag it to upload on a platform; the whole interface
hangs". Real-screen probe (C:\Users\Public\cmp_v149_work\draglag.py: demo CMP, SendInput-driven OLE drag, 5 ms
QTimer gap logger): card.grab() for the drag picture took 310-780 ms on the UI thread; DoDragDrop itself, drag over
CMP and over other windows stayed under 45 ms per tick; refresh_all after the drop 50-120 ms.
- app/pages/videos.py drag_picture(card): the card's cached ReelThumbnail._picture() scaled to 110 px (Fast), never
  card.grab(). After: first tick 23 ms after QDrag.exec, no gap over 50 ms during the drag.
- tests/test_v185_drag_lag.py (grab patched to fail).
- Not covered yet: drag from the creator page (DragGrip over WebView2) - owner asked where the hang shows.

## OLDER CHANGE - v1.65.4 Light / Dark switch live, no restart (2026-12-29 PKT)
Owner (a4c80b01 voice + screenshot of the v1.65.3 restart question): "why restart? switch without restart, like a
professional tool, even if each theme needs its own code".
- app/theme.py: _patch_inline_sheets() installed at start in both modes. Patched QWidget.setStyleSheet keeps the light
  original on the widget (property cmpLightSheet); QAbstractButton.setIcon / QAction.setIcon / QLabel.setPixmap keep the
  icon's recipe (cmpIconRecipe) when it came from icons / lucide_icons (theme.remember(cacheKey -> recipe)).
  apply() = palette + app sheet + restyle_widgets(): re-maps every own sheet, rebuilds every recipe icon / pixmap,
  restores / re-applies the dark icons on lime (cmpOrigIcon), repaints. install_icon_fix() always installed.
- icons.py / lucide_icons.py: renders cached per mapped colour, icon() cached per mode (_icon(..., dark)).
- theme.PILL_ACTIVE icon colour token: lime in light, dark olive in dark (Settings tab bar checked icon).
- AppearanceCard: no dialog, no Restart button; choose() = set_mode + apply.
- Checked: light -> dark and dark -> light -> dark live screenshots of every page match a cold start in that mode.
  test_v182_appearance 9/9 (LiveSwitchTests).
- Not live (rare): colours built once into module constants / cached pictures (asset avatar ring) - they switch on
  the next start.

## PREVIOUS CHANGE - v1.65.3 Dark / Light mode done properly (2026-12-29 PKT)
Owner (b1c6a556 voice + Settings screenshot): dark mode breaks in many places after switching; do dark / light properly,
remove System, keep only Dark and Light; test, commit, push.
- app/theme.py: MODES = (light, dark); a saved legacy "system" reads as Windows' current mode; apply() repaints all widgets.
- Settings AppearanceCard: two tiles; choose() asks "CMP restarts to switch" (Yes = save + restart, No = keep). Offscreen
  (tests) switches in place (ask_restart False). Reason: a live switch kept icons rendered earlier (sidebar, header,
  row actions) and inline-styled pills in the old mode.
- ~100 Python-painted colours wrapped with theme.c() at paint time (rings in common.py / reports.py / charts.py, storage
  bar track, creator / niche / asset filters, creator picker, report date picker, selection + Excel checkboxes, toggles,
  pagination, avatar, asset performance chart, main window frame). Colours on pictures / thumbnails / video stay.
- Storage bar segments keep the legend colours. Toggle knobs stay white.
- Checked by screenshots (dark + light, Dashboard / Creators / Video Manager / Assets / Excel / Reports / Settings);
  test_v182_appearance 7/7.

## PREVIOUS CHANGE - v1.65.2 Music Swap: generate even when Gemini gives no style (2026-12-26 PKT)
Owner (21f7db2e voice): test real Fal.ai generation end to end on every platform and audio type.
- Live (tunnel PC, CPU, real Fal.ai Stable Audio 3 + Gemini): FB video (voice over music, 63 s, pop) OK; TikTok song with
  lyrics (22 s whole song, pop) OK; IG reel (voice + music, 29 s) OK; YouTube Zack D style voiceover + bg music (27 s) OK;
  YouTube motivational edit voice then song (63 s, cinematic) OK; YouTube satisfying instrumental: only 27.8-36 s found
  (music under the ASMR sounds in 0-27.8 s was NOT detected - open item, BACKLOG P1).
- Bug fixed: in 3 of 6 videos Gemini answered without a genre, the engine refused to spend money and the video was
  "Failed". music_swap_bridge.run now retries generate once with require_gemini_style=False (local BPM/key profile);
  RESULT carries style_fallback.

## PREVIOUS CHANGE - v1.65.1 Music Swap engine bundled in CMP + Install engine (2026-12-25 PKT)
Owner (dbec71e5 voice): the main PC has no D:\musicswap; everything must come with CMP (sync and use).
- music_engine/ = MusicSwap AI v1.13 app/core + config (copied from the owner's tool; config.app_root -> parents[1]),
  requirements-engine.txt (no PySide6). Never imported by CMP; runs only in the engine venv via the bridge.
- music_swap.py: engine_dir '' = built-in (venv <data dir>\music_engine\venv, engine_arg 'builtin', cwd = repo);
  a folder = outside MusicSwap install. install_engine(): venv (CMP's base Python 3.11-3.13, else py launcher) ->
  pip -> torch/torchaudio cu128 -> requirements-engine -> demucs 4.0.1 --no-deps -> ffmpeg essentials to
  <data dir>\tools (skipped when ffprobe is found). gemini_login() (engine's own Gemini window).
- Bridge: --engine builtin (music_engine.core), gemini-login / gemini-check.
- Settings > Music Swap: Engine card (Install engine / Repair, step x of 6 + last pip line, Use another folder… /
  Use built-in, Check again), Gemini login button + chip in Detection.
- Live on the tunnel PC (throwaway data dir): install 633 s ok; built-in engine on an IG reel: 29 s music, offline beat,
  108 s on CPU (no CUDA on that PC). ffmpeg zip download checked separately.
- Main PC steps: sync -> Settings > Music Swap > Install engine -> Fal.ai key Save & test -> Gemini login (optional).

## OLDER CHANGE - v1.65.0 Music Swap engine + auto check after download + Settings tab (2026-12-25 PKT)
Owner (c5d76253 / 033a39c0 voice): port D:\musicswap (MusicSwap AI v1.13, owner's own tool) into CMP: after a download,
check for copyrighted music; replace it with new AI music. Plan + mockups C:\Users\Public\cmp_v165_mockups\mock_m1..m3
approved ("implementation start karo"). Defaults chosen (owner did not pick): engine stays in the MusicSwap folder with its
own .venv; Replace with new music; new audio written INTO the downloaded file (hard links follow) + original copied to
<folder>\Originals\.
- app/services/music_swap_bridge.py: runs inside the engine's python (status | set-key | run); PROGRESS/RESULT lines.
- app/services/music_swap.py: settings music_swap/*, engine_python/engine_ready/ffprobe_dir/engine_env, run_swap,
  apply_output, outcome, MusicSwapQueue (one at a time, writes videos.music_status / music_note).
- videos.music_status + music_note columns (migration). pages/videos.py `_download_finished` queues it when auto is on
  and the engine is ready; toast when done.
- Settings > Music Swap tab: app/widgets/music_swap_settings.py (Auto check / Detection / New music (Fal.ai key Save &
  test via bridge) / Mix). Gemini = the engine's own Gemini login (not CMP's).
- Live 2026-12-25 on the tunnel PC (no CUDA there: CPU mode, needs ffprobe - gyan essentials used for the test):
  IG reel 43.8 s -> 29 s music found (local), offline test beat, 120 s, file + hard link replaced, Originals backup ok.
- NEXT: v1.65.1 Video Manager Music column / Music Swap tab / running pill (mock_m2); v1.65.2 review dialog (mock_m3).

## PREVIOUS CHANGE - v1.64.2 Facebook reels in Quick Creator Analytics (2026-12-22 PKT)
Owner (2aba58d9 voice): every platform must fully work. `quick_analytics_fb.reels(base)` (worker thread, like TikTok):
hidden headless browser with the saved FB session opens <page>/reels/ -> newest 12 tiles (id + views); each reel page
fetched as a normal navigation (urllib, Sec-Fetch-Mode navigate; in-page fetch / iframe give nothing) -> first
creation_time, unified_reactors.count, total_comment_count, playable_duration_in_ms. Read JS sets needsPosts when
signed in. Live MrBeast6000: 12 reels in 17 s; engagement 2.0%, avg views 700.1K, length 9:16, total 8.4M, pace
0.1/week. Audio + country still "—" on Facebook (not on the page).

## PREVIOUS CHANGE - v1.64.1 Link Assets list with pictures + Facebook signed-in layout (2026-12-22 PKT)
Owner (b7771889 voice + screenshot): the Link Assets dropdown should show each asset's real picture and the platform
logo (not the word); new TikTok + Facebook cookies given -> saved via platform_sessions.save_cookies (both checked
"alive": FB David Son, TikTok danish19314) and the test run again.
* `widgets/quick_analytics._assets` sends each asset's avatar_path as a small data: URL (`_photo_uri`, cached);
  `quick_analytics_card` draws the picture (initial when none) + YouTube / Facebook / Instagram / TikTok marks
  (inline SVG) in the list and on the chips.
* `quick_analytics_fb`: Facebook's signed-in 2026 layout has no <h1>: name = line above "N followers", bio = header
  lines + Details / Intro. Reels tab cannot be framed (contentDocument null) or fetched (no data in HTML): views /
  engagement / length / pace stay "Facebook does not show it" (BACKLOG P2: read reels via GraphQL or per-reel).
Live: TikTok @khaby.lame 5.4 s (signed in; region still not given), FB MrBeast6000 signed in -> name, 1.4M,
category, niche, language.

## PREVIOUS CHANGE - v1.64.0 Quick Creator Analytics card (2026-12-22 PKT)
Owner request ebb34063 (+ his own mockup files/uploads/image-d3d197bab3cf.webp, TubeSpy zip as reference): a
TubeSpy-style card under the profile header of Instagram / YouTube / TikTok / Facebook creator pages in the in-app
browser, 10 REAL metrics, "Link Assets" multi-select and "+ Add & Link Creator". Chrome extension NOT built (later).
* `app/services/quick_analytics.py` - `compute(raw)` -> 10 metrics (engagement = (avg likes + avg comments) /
  followers * 100 over the newest 12 videos; avg / total views; audio = original sound vs music share; language =
  speech-caption code or script / word scores; avg length; followers; niche via CMP taxonomy keywords; country (YT
  About, TikTok region, IG city / post locations / bio); upload pace from post dates). Missing = "—" + reason, never
  NaN / demo.
* Readers (raw shape: user, posts, reels): `quick_analytics_ig.py` (in-page GraphQL replay: PolarisProfilePageContentQuery,
  PolarisProfilePostsQuery, reels connection for views; doc ids + providedVariables from page modules),
  `quick_analytics_yt.py` (in-page: channel HTML, About continuation, Videos / Shorts browse, 12 watch pages),
  `quick_analytics_tt.py` (in-page user-detail JSON + yt-dlp flat listing in a worker thread; TikTok signs item_list),
  `quick_analytics_fb.py` (page DOM + hidden same-origin Reels frame; FB shows no likes / length / date on tiles ->
  "Facebook does not show it"; signed out -> "sign in to see").
* `quick_analytics_card.py` - in-page card (Trusted Types policy for YouTube), anchors per platform, FB placed above
  the Intro | Posts columns; `widgets/quick_analytics.py` QuickAnalyticsController (poll, per-user result cache,
  redraw after SPA re-render). Creators page: `add_and_link_from_page` -> `save_quick_creator` (new or update keeping
  user-set niche / audio / country, photo, asset links) -> reload + card status.
Live E2E 2026-12-22 (Playwright, owner sessions, throwaway CMP_DATA_DIR): IG @prinshells_hands 3 s, YT @MKBHD 4-5 s,
TikTok @khaby.lame 8.6 s, FB MrBeast6000 (FB session signed out -> followers / niche only). All saved + linked.
Tests: tests/test_v183_quick_analytics.py (+ fixture tests/fixtures/qa_instagram_sample.json).

## PREVIOUS CHANGE - v1.63.0 Appearance: Light / Dark / System (2026-12-22 PKT)
Owner asked for dark mode; mockups a1 / a2 approved (C:\Users\Public\cmp_v161_mockups\mock_a1.png, mock_a2.png).
* `app/theme.py`: saved mode (QSettings `appearance/mode`), System = Windows AppsUseLightTheme. Dark is GENERATED from
  the light QSS by `to_dark()` (white cards -> charcoal, page -> near black, text -> light, borders -> dark, pale tints
  -> dark tints; lime stays, text on lime stays black, black pills / buttons -> lime). Keep writing light QSS only.
* Inline `setStyleSheet` colours are mapped too (QWidget.setStyleSheet patched while dark; sheets marked `/*cmp-dark*/`
  so nothing is mapped twice). White text stays white (it sits on pictures).
* Icons: `icons.render_svg` / `lucide_icons._render` map dark strokes via `theme.icon_color`; icons on lime (object
  names whose QSS background is lime - `lime_object_names` - plus Primary/Lime/Accent, the checked SidebarButton, the
  crown logo `onLime`) are re-filled dark by an app Show filter (`install_icon_fix`).
* Painted colours: `theme.c(color, role)` helper; used in `status_tabs.py`. Other paintEvent colours (charts, storage
  bar, some custom widgets) still light-design (BACKLOG P2).
* Settings > General > Appearance card (`AppearanceCard`, tiles `SetThemeTile`): click applies at once + saves; a
  "Restart CMP" button appears after a light<->dark switch (icons / inline colours switch fully after restart).
* main.py: `theme.prepare(stylesheet)`, palette, `install_icon_fix` before `ui_scale.install`.
Tests: tests/test_v182_appearance.py. Offscreen dark screenshots checked: Settings, Creators, Video Manager, Dashboard,
My Assets.

## OLDER CHANGE - v1.62.0 Reel seek bar (2026-12-22 PKT)
Owner: Instagram reels in the in-app browser cannot be moved forward / back. Mockup s1 approved
(C:\Users\Public\cmp_v161_mockups\mock_s1.png): a compact bar over the bottom of the reel the mouse is on - time,
lime seek line (click / drag) and ONE volume icon, nothing else. `app/services/reel_seek.py` `SEEK_JS` installs once
per page (Instagram only) and is run with `ProfileBrowserPanel._poll_url` (SEEK_JS + URL_JS). It lives in a fixed
layer on document.body (Instagram's click handlers never see it); hides 1.5 s after the mouse leaves. Live-tested with
the owner's Instagram session (Playwright): click 75% and drag 50% moved currentTime, mute toggles.
Tests: tests/test_v181_reel_seek.py.

## PREVIOUS CHANGE - v1.61.2 Instagram NEW by publish date (2026-12-22 PKT)
Owner: @curlingmekrazy (opened many times) showed "187 new videos" and 27 NEW tiles. Instagram shortcodes carry the
post's publish time (`marks_store.posted_at`, verified against the live reels list on 2026-12-21). An Instagram video is
now NEW only when it was posted AFTER CMP's first check of that creator (page order stays the fallback for other
platforms). `MarksStore.heal_new` (run by `new_videos`) clears wrong old NEW tags automatically - no Clear press needed.
Tests: tests/test_v180_new_by_date.py (3). test_v167 / v179 / v135 pass.

## PREVIOUS CHANGE - v1.61.1 CMP list reader fixed (2026-12-21 PKT)
Owner test of v1.61.0: "Instagram did not return this profile". Tested on the owner's PC with his saved Instagram
session (headless, read-only): /api/v1/users/web_profile_info, /api/v1/clips/user/ and /api/v1/feed/user/ now answer
404. The reader now uses the reels tab's own GraphQL query `PolarisProfileReelsTabContentQuery_connection`
(POST /graphql/query, 12 per page, doc id from `require('..._instagramRelayOperation')`, fallback
`creator_feed.REELS_DOC_ID`; fb_dtsg / lsd from the page HTML; user id = `profile_id` in the HTML). Media has no
taken_at: the date comes from the media pk (`(pk >> 23) + 1314220021721` ms). Live result: @looney_blendz 689 reels in
66 s; refresh 1 request (2 s). "N new" = real new posts (pinned posts come back every refresh).

## PREVIOUS CHANGE - v1.61.0 CMP list (2026-12-21 PKT)
Owner approved mockup mk175/mock_k1 ("CMP list"): finding the last uploaded video by scrolling Instagram was too slow.
- `app/services/creator_feed.py` (Qt-free): in-page reader script (`start_js`, `POLL_JS`, `STOP_JS`) run in the
  creator page's own WebView2 (signed in): `web_profile_info` -> user id, then `POST /api/v1/clips/user/` (50 per
  page, 0.7 s pause; falls back to `GET /api/v1/feed/user/<id>/`, videos only). Refresh passes the known codes and
  stops at the first page that reaches a known, not pinned post. `merge` (newest first by taken_at), `index_of`,
  `window` (anchor + 30 older / newer), `FeedStore` = `<data dir>\creator_feed.db` (own file, not creators.db).
- `app/widgets/creator_feed_view.py`: `CreatorFeedView` (header "Continue from last uploaded #N of M", Newer / Older /
  Refresh, status line, responsive grid of `FeedTile`: thumbnail (disk cache cache\feed_thumbs), views + date, Last
  uploaded / #N / Downloaded / Uploaded / NEW chips, hover Download + Mark uploaded, click = open the reel in the
  Instagram view) and `FeedController` (runs the reader, polls 800 ms, saves, re-draws on marks changes).
- `ProfileBrowserPanel`: toggle "Instagram | CMP list" (`mode_toggle`, Instagram creators only, set by
  `CreatorsPage.open_creator_page` -> `set_feed_available`), `feed_view` page in `content`, `show_feed` / `show_web`
  / `open_from_feed`; CMP list mode sticks for the next Instagram creator. Downloads / Mark uploaded reuse
  `download_from_page` / `mark_only_from_page`.
- NOT verified live: Instagram's list API responses (field names play_count / taken_at / image_versions2) - check
  on the owner's PC first; YouTube / TikTok / Facebook not wired yet.
- Tests: tests/test_v179_creator_feed.py (5).

## PREVIOUS CHANGE - v1.60.5 Last uploaded fast jump (2026-12-21 PKT)
Owner (voice 2026-12-21): finding the last uploaded video took 10-15+ slow scrolls. `MARKS_JS M.jumpLast` with a
target (opts.lastUp) now jumps straight to the page end every 250 ms as soon as Instagram adds posts, nudges the
loader when it stalls, shows "N posts loaded (press again to stop)", stops on a second press (`M.finding`), at the
end of the feed (no growth 10 s) or after 10 min. Next (awaiting approval): "CMP list" mode = mockup mk175/mock_k1.png.

## PREVIOUS CHANGE - v1.60.4 NEW detection fix + Show new / Not new (2026-12-21 PKT)
Owner (voice + screenshot 2026-12-21): videos he had already seen were tagged NEW; wants a second button to see them.
- `MarksStore.record_seen`: the links come in page order (top first); an unknown video is NEW only when it sits
  ABOVE a known one (the last known one in the batch, so pinned posts do not hide new posts under them). Unknown
  videos below every known one are older posts the page lazy-loaded while scrolling -> stored as seen, never NEW.
  `MarksStore.clear_new(key, video_keys=None)`.
- Creator Details new-videos card: "Download new" + "Show new" (`showNewRequested` -> `CreatorsPage.show_new`:
  opens the creator page if needed and runs `__cmpMarks.jumpNew(0)`: scroll to the topmost NEW video, flash all
  NEW ones 5 s) + "Not new? Clear" (`clearNewRequested` -> `CreatorsPage.clear_new`). QSS CreatorShowNewButton /
  CreatorClearNewButton. Old wrong NEW tags stay until the owner presses "Not new? Clear".
- Tests: test_v167 (store order rules, controller order, buttons).

## PREVIOUS CHANGE - v1.60.3 "Last uploaded" finds the exact video (2026-12-21 PKT)
- Owner asked how the jump finds the video and approved a targeted search: `video_marks.last_uploaded_key(records,
  creator_key)` = the creator's newest Uploaded library video (max uploaded_at); `VideoMarksController.last_uploaded`
  sends it as overlay option `lastUp`. `M.jumpLast` keeps loading older posts (scroll to bottom every 1.2 s, up to
  80 times, stops when the page height stays the same 6 times = end of feed) until that exact video (key or its id in
  a link) is on the page, then scrolls to it and flashes it. Without `lastUp` the v1.60.2 behaviour stays.

## PREVIOUS CHANGE - v1.60.2 "Last uploaded" jump + asset pictures in the ticks dialog (2026-12-21 PKT)
- Creator page count bar (`video_marks.MARKS_JS`): new lime button "↓ Last uploaded" (`button.cmp-last`,
  `M.jumpLast`): smooth-scrolls to the newest Uploaded/Done video on the page (by upload time `mark["t"]` =
  uploaded_at, from `mark_for`), turns Hide done off if that video was hidden, flashes it (`.cmp-mk.cmp-flash`, 4 s)
  and notes "Jumped to your last uploaded video · <date>". None loaded yet -> scrolls down and looks again (10x).
  The Hide done button is now found by `button.cmp-hide`. Owner approved mock_j1 (/workspace/work/mk175/mock_j1.png).
- "Which assets did you upload it to?" rows show the asset's My Assets picture + platform badge
  (`drag_confirm.asset_pictures`).
- Not verified on a real screen yet (owner check).

## PREVIOUS CHANGE - v1.60.1 Per-asset Uploaded UI (mock_h1) (2026-12-21 PKT)
- `VideosPage.asset_upload_state / set_asset_uploads / ask_asset_uploads`: ticks per linked asset
  (`video_asset_files.uploaded_at`). All ticked -> Uploaded + every asset's file moves (once free); some ticked ->
  stays Pending, `Video.asset_uploads` "1/2" -> card pill "Uploaded 1/2" (blue, clickable -> ticks dialog,
  `StatusPill.clicked`, `ReelCard/ReelsGrid.uploadsRequested`); un-tick after Uploaded -> Pending, files back.
- Drag: Video Manager drag of a multi-asset video and the creator page drag (`CreatorsPage.file_dragged_from_page`,
  new signal `markAssetsUploadedRequested(key, assets)` -> `mark_uploaded_by_key(key, assets)`) ask "Which assets
  did you upload it to?" (`drag_confirm.MarkUploadedDialog(assets=...)`, `ask_asset_uploads`, QSS `MarkUpAsset`).
- Tests: test_v152 `test_per_asset_uploaded_ticks`, `test_asset_ticks_dialog`.
- Not done: creator page overlay chip "Uploaded 1/2" (mock_h1 C) - the page still shows Uploaded only when all done.

## PREVIOUS CHANGE - v1.60.0 One video, several assets (hard links) + safe Uploaded move + Recent Videos thumbnails (2026-12-21 PKT)
Owner voice notes 2026-12-21 (plan approved):
- A creator linked to 2+ assets is no longer asked "which asset": the video downloads once into the primary asset
  (remembered choice, else the first linked) and `download_paths.place_link` hard-links it (NTFS, no extra disk;
  copy fallback) into every other linked asset's `<Master>\<Asset>\<@creator>\`, .txt caption copied.
  `DownloadJob.link_dirs`, `JobResult.links`, `run_job` wraps `_run_job`. Records: new table `video_asset_files`
  (video_id, asset_name, path, uploaded_at) - `LibraryStore.asset_files / all_asset_files / set_asset_file`.
- Mark Uploaded moves every asset's copy into its own Uploaded\ (`VideosPage._move_links`, Undo `_unmove_links`).
- Safe move (owner: moving a file a browser is still uploading breaks the upload): `download_paths.note_drag`
  (called by `start_file_drag`), `recently_dragged` (30 min), `is_file_busy` (Windows CreateFileW share 0 ->
  sharing violation). Mark Uploaded moves at once only when not dragged lately and not busy; otherwise the move
  waits >= 60 s and needs the file free on 3 checks in a row (timer every 15 s). Leftover moves at start too.
- Creator Details > Recent Videos: real thumbnails via `reel_thumbnail_provider` + platform badge
  (`creator_details.recent_thumb`, 44x58 portrait).
- NOT YET (stage 2, approved mock_h1): per-asset Uploaded UI (Uploaded 1/2 chip + ticks popup in Video Manager,
  ticks in the drag "Mark as Uploaded?" dialog, creator page chip). Today one mark = all assets.
- Tests: tests/test_v178_asset_links.py; test_v152 multi-asset test updated (no chooser, links + Uploaded moves).

## PREVIOUS CHANGE - v1.59.3 File & caption (Clipro General Download Settings) + asset chooser path (2026-12-21 PKT)
Owner voice notes + Clipro screenshots 2026-12-21 (plan approved "hn"):
- Settings > Download: new card "File & caption" (`download_settings_ui.FileCaptionCard`, left column under Quality):
  File format (Video ID + .txt [default, old behaviour] / Only Title + Hashtags (rename video, no .txt) / Video ID
  Only (no caption, pipeline skipped)), Caption length (60/80/100/120/150 = `captions/limit`, shared with the AI
  caption limit), Limit hashtags (0 = all; AI captions use 1-3, else 3 -> `caption_rules.N_TAGS`), Remove @mention.
- Logic copied from Clipro core/config.py into `app/services/caption_format.py` (fit_caption_length,
  process_caption_text, build_caption_title, caption_filename_stem, rename_to_caption_title + helpers). Keys:
  captions/file_format, captions/limit_hashtags, captions/remove_mention.
- `download_queue.run_job`: mode 2 returns before the pipeline; otherwise `finish_caption` (original caption ->
  build_caption_title, then process_caption_text) -> .txt (mode 0) or rename (mode 1, "2.<name>" on duplicates).
  Note: a renamed file is not found by skip-existing (same as Clipro).
- Asset chooser ("Save downloads under which asset?") shows "Saves to: <Master>\<Asset>\<@creator>\" for the
  picked asset (owner asked where the download goes).
- Tests: tests/test_v177_file_caption.py; test_v160 (captions card one-column row 4).

## PREVIOUS CHANGE - v1.59.2 CMP popups everywhere, mark Uploaded without a download, copy caption (2026-12-21 PKT)
Owner voice notes 2026-12-21 (liked the v1.59.1 dialog; approved mockup mock_g1):
- Every `QMessageBox.question / information / warning / critical` in CMP (~50 calls) now shows
  `app/widgets/cmp_message.py` `CmpMessageDialog` (same card as MarkUploadedDialog; badge per kind, confirm button
  named from the title - "Delete" / "Reset" / "Download" -, destructive = red, Enter = default (No for deletes),
  Esc = No/Cancel). `cmp_message.install()` in main.py patches the four statics, so call sites and tests are
  unchanged. "Choose asset folder" (AssetChooserDialog) restyled the same way. Styles: theme.qss `CmpMsg*`.
- Creator page: on a video CMP has NOT downloaded, hover (and the opened-video control) shows "Mark uploaded"
  (white pill; blue "Uploaded" = click to undo) and a copy-caption button. Overlay sends `{k, act}` requests
  (`video_marks.action_requests`: up / unup / cap) -> `VideoMarksController.handle_action` ->
  `markOnlyRequested(url, key, on)` -> `CreatorsPage.mark_only_from_page` -> main window ->
  `VideosPage.mark_uploaded_online(url, handle, platform, on)`: existing row = upload_status Uploaded (download
  untouched), else a new row (download Pending, notes MARK_ONLY_NOTE); undo deletes a mark-only row or clears the
  upload. Asset = `resolve_asset` (one link / remembered / chooser once). Download later still works (same row).
- Copy caption: saved caption (or the file's .txt) at once, else `app/services/online_caption.py`
  `caption_for_url` = `downloader.fetch_original_caption` (yt-dlp metadata, no download) -> `captions.make_caption`
  (Original rules -> DeepSeek -> External; video steps skipped), session cache, background thread; page notes
  "Making caption..." / "Caption copied".
- File drags: path normalised (Clipro `build_mime`); files only since v1.59.1.
- Tests: tests/test_v175_cmp_message.py, tests/test_v176_mark_only.py, test_v167 (parse_collect has "actions").
- NOT verified on the real screen: overlay button placement; Facebook drop (owner to test).

## PREVIOUS CHANGE - v1.59.1 Drag-out polish + CMP taskbar icon (2026-12-21 PKT)
Owner voice notes + screenshots (2026-12-21):
- "Mark as Uploaded?" after a drag out of the creator page was a plain Windows message box. Now
  `app/widgets/drag_confirm.py` `MarkUploadedDialog` (frameless rounded card, shadow, lime upload badge, the video's
  thumbnail + file name, "Caption copied" chip, "Don't ask again" switch (turns Settings > Creator Browser "Ask before
  marking" off), Not now / Mark as Uploaded; Enter = Mark, Esc = Not now). `CreatorsPage.ask_mark_uploaded` (tests
  patch it). Styles: theme.qss `MarkUp*`.
- Drag out of the creator page now copies the video's caption to the clipboard first (saved final caption -> caption
  .txt next to the file -> title), page note "Caption copied"; `VideoMarksController.drag_caption`, `last_drag`;
  `video_marks.library_index` keeps `caption` / `title`.
- "Notification comes but Facebook shows no upload": `start_file_drag` now carries ONLY the files (no text/plain copy
  of the paths - Explorer-like) and keeps the drag data alive 60 s after the drop (`_LIVE_DRAGS`). NOT verified on
  Facebook (needs the owner: drop on the composer's dashed "Add photos or videos" box). Video Manager uses the same
  function.
- Taskbar showed Python's icon: `app/app_identity.py` - `set_windows_app_id()` (AppUserModelID
  NovaAurora.CreatorManagerPro, before any window) + `app_icon()` (lime tile + black crown, 16-256 px), used in
  main.py. Real check: a test window got the lime crown tile on the taskbar.
- Tests: test_v171 (+caption, files-only drag, dialog), test_v172 (dialog answers + Don't ask again),
  tests/test_v174_app_identity.py.

## PREVIOUS CHANGE - v1.59.0 CMP Channel Insights in the in-app browser (2026-12-20 PKT)
Owner request (voice note + nexlev screenshot, 2026-12-20): CMP's OWN analytics on a YouTube channel page, like a
YouTube analytics extension. Mockups mock_f1 (card + thumbnail scores) / mock_f2 (Details report) in
C:\Users\Public\cmp_v149_mockups\; owner said "done karde".
- On any YouTube CHANNEL page opened in the in-app browser (Creators page and My Assets asset page - both use
  `ProfileBrowserPanel`): a "CMP Channel Insights" card under the channel header (Views of new uploads 7d + % vs the
  7 days before, Subscribers + % change once CMP has a reading >= 7 days old, Avg / Short (or / video) 30d,
  Uploads / week, Engagement 30d ((likes + comments) / views, change in points), Best day (median views by weekday,
  90d, >= 5 videos)); Details (lime), Refresh and collapse buttons.
- Every listed video thumbnail: outlier badge (views / median views of the channel's listed videos of the same kind;
  lime dot >= 1.0x) + "Views/day N · Likes N%" strip.
- Details: in-page report (7d / 30d / 90d), KPI tiles, "Views by upload day" area chart, "Uploads per week" bars, video
  table (title, published, views, views/day, likes %, outlier, open), Refresh, Export CSV (Save dialog).
- Data (CMP's own reads, no extension / third party): yt-dlp flat listing of the newest 30 Videos + 30 Shorts, then a
  per-video read (date, views, likes, comments) of the newest 15 per kind (30 when the channel has one kind), 4 in
  parallel, already-read videos re-read after 24 h; subscribers from the channel page (`accessibilityLabel` of the
  2026 header, "1.35 million subscribers"). Saved in `<data dir>/channel_insights.db` (+ one subscriber snapshot per
  day); shown at once from the cache, re-read in the background after 30 min. Estimated revenue / RPM NOT shown (no
  reliable source).
- Settings > Creator Browser: new "Channel insights" card, "Show channel insights" (default on).
- Real check on the dev PC (visible panel, @Think_With_Yash/shorts): read in ~20 s, card + 30 badges + strips,
  Details 30d = 12 videos, screen grabs looked at.
- Files: app/services/channel_insights.py, app/services/channel_insights_js.py, app/widgets/channel_insights.py,
  profile_browser.py (`self.insights`), browser_settings.py (`show_insights`), settings_tabs.py; tests
  tests/test_v173_channel_insights.py (+ test_v172 defaults).
- Tests: full suite (each module alone, offscreen, skip test_v130 / test_v131) 73 modules, 959 tests; only the known
  test_v124 reel fallback fails (test_youtube_sync passed this run).
- Next ideas (not built, ask the owner): TikTok / Instagram channels; daily views growth from snapshots.

## PREVIOUS CHANGE - v1.58.0 Settings redesign - COMPLETE (2026-12-20 PKT; session 1 partial, session 2 finished it)
Status: committed + pushed as a WORKING state (app starts, Settings opens, all 5 tabs work offscreen; relevant test
modules pass - see "Tests"). NOT yet done: real visible-app check on the dev PC, 125 % / narrow-window screenshot pass,
side-by-side polish against the mockups, real creator-browser toggle checks. Continue from "REMAINING" below.

### SESSION 2 - finished 2026-12-20 PKT (status: COMPLETE)
- Fixed `test_v160_v149.test_cards_save_and_columns` (real bug): `DownloadTabPanel` forced the two-column width
  (~1394 px) as its minimum, so the Settings scroll area never narrowed it and it never dropped to one column
  (horizontal scroll at narrow windows). Now: grid `SetNoConstraint`, `minimumSizeHint()` = widest card,
  `two_column_minimum()` / `one_column_minimum()`; two columns only when design width >= 860 AND width >= the
  two-column minimum (~1192 px). Caption card notes (`CapSectionNote`, Gemini "Google account, no API key") clip with a
  tooltip instead of widening the card (card min 848 -> 642 px). `test_v164` resize 1000 -> 800 (same threshold).
- Gemini card painted EMPTY on the real screen (confirmed): the card-mode blocks were only placed in `showEvent`, after
  the drop-shadow effect had cached an empty widget. `GeminiBar(card=True)` now places its blocks in `__init__`.
- Storage legend: real 14 px painted dots (`LegendDot`), the four entries in one row like the mockup.
- Creator Browser: the Status marks preview moves UNDER the toggles when the card is narrower than 760 design px
  (`CreatorBrowserPanel.PREVIEW_SIDE_WIDTH`, `marks_inner` QBoxLayout) - labels no longer squeezed at ~1366 px.
- Full suite (each module in its own process, offscreen, skip test_v130/test_v131): 73 modules, 946 tests, only the
  known fails test_v124 (reel fallback) and test_youtube_sync (label); v164 fixed and re-run OK.
- VISIBLE app on the dev PC (temp CMP_DATA_DIR, screenshots looked at, deleted): all 5 tabs at 1680x960 (the screen's
  minimum window), 1366x768 and 1024x700 (window minimum lowered only for the check) and at 125 %
  (QT_SCALE_FACTOR=1.25): no clipping / overlap; Local AI on the AMD RX 580 = "8 GB total VRAM" ring, Vulkan only,
  "Setup needed" chip, no errors.
- REAL Creator Browser check (visible ProfileBrowserPanel, YouTube @NASA/videos, 30 page keys, library faked for 6
  keys): default = pills + bar + "Download again 1080p"; Show status marks OFF = no pills, bar hidden, hover still
  works; hover OFF = no Download again (drag grip stays); Hide done ON = done video hidden; Download again quality 720
  = chip "720p"; opened video (watch page) control ON = shown, OFF = hidden. Drag-out (`file_dragged_from_page`):
  setting on -> Uploaded requested; off -> nothing; Ask on + Yes -> requested; Ask on + No -> nothing.
- REAL "Clean temp & cache" (GeneralPanel button, temp data folder with WebView2 / Gemini profile caches + cookies +
  Login Data + DB + model + CMP temp folders): freed 7 MB; caches gone; Cookies, Login Data, DB, thumbnails, model kept;
  cmp_* temp older than 1 h removed, a fresh one kept.
- Note: the in-app WebView2 profile lives in `<data dir>\WebView2` only for the default data dir (the Qt plugin uses
  the app's AppData location); with a custom CMP_DATA_DIR its cache is elsewhere and is not counted.
- NOT done (needs the owner's other PC): Local AI tab on the RTX 4060 PC (free-VRAM ring, Ready / Busy).

### Owner design spec (approved mockups; the PNGs are NOT in the repo - this text is the spec)
Owner complaint: old Settings looked "basic / old-fashioned, like 1900s". Pure PySide6 + theme.qss, no HTML UI. Keep the
app's sidebar and header unchanged. Look: background #F4F3EE; page title "Settings" 28 px bold; big rounded WHITE cards
(radius ~22 px, 1 px #ECEBE5 border, soft drop shadow), generous padding (24 px), card titles 24 px bold, row labels
15 px; iOS-style toggles with LIME track #D4F94E and white knob (off = light grey track); thin dividers between toggle
rows; lime primary buttons, light-grey ghost buttons, radius 12. Sticky bottom bar under the scrolling content:
right-aligned "Reset to defaults" (ghost) + lime "Save changes".
Tab bar: ONE white pill containing exactly 5 tabs with line icons: General (gear), Platform Accounts (database),
Download (download arrow), Creator Browser (globe), Local AI (cpu). The active tab is a dark charcoal (#1F1F1D) pill
with white text and a LIME icon. No other tabs (Upload / Storage / Appearance / Notifications / Advanced removed).
No dead / disabled placeholder controls anywhere.
1. General: left column "Data folder" card (read-only path field + "Open folder" + "Copy path" buttons) and "Storage"
   card (horizontal stacked bar Database / Thumbnails / Temp & cache (+ Logins, models & tools), total size on the
   right, legend with sizes, lime "Clean temp & cache" button, hint "Never touches your downloads, database or
   cookies"); right column "About" card ("Version x.y.z", divider, "Open GitHub" button). Owner: no fake "Up to date"
   chip unless an update check is really implemented. Real values only.
2. Platform Accounts: left "Platforms" card with header buttons Cookie help / Test all and 4 COMPACT tiles 2x2
   (brand logo, name 22 px bold, status chip e.g. "● Connected", one status line). Clicking a tile expands that
   platform's FULL existing cookie panel under the tiles (masked cookie field + Show, Paste Cookies, Import File,
   Test, Clear, cookie help link, last tested / account name) - second click collapses. Right "Gemini AI" card in
   lavender gradient: title + status pill, Preferred AI Mode segmented API | Web Chat (full width), toggle "Analyze
   creator profiles", full-width Sign in / Set API Key, Test connection, Logout / Remove key. Keep ALL old functions.
3. Download: left column "Video selection" card (Top N / All big options, Max videos, Min views, Min likes spin
   boxes, Sort Newest | Most views) and "Quality" card (segmented 720p | 1080p | Best = the download resolution);
   right column "Downloads" card (master folder + Browse, Folder structure combo, Parallel downloads) and "Caption
   pipeline" card (the full existing Caption card: Open Gemini, Advanced dropdown, AI CAPTION pill, 4 pipeline steps
   with switches, DeepSeek / External API keys, Gemini login). Keep every existing control, add nothing without a
   backend ("Convert AV1 to H.264" from the mockup was NOT added - no backend).
4. Creator Browser (new): "Status marks" card (toggle Show status marks; toggle Hide done videos by default; small
   static preview of video tiles with NEW / Downloaded / Uploaded badges on the right); "Hover download" card (toggle
   Show hover download button; toggle Show control on opened video; dropdown "Download again quality: 1080p");
   "Drag & upload" card (hatched drag tile; toggle "Mark as Uploaded when dragged out" with a small NEW badge,
   DEFAULT ON - owner decision: a drag from the creator page marks the video Uploaded like Video Manager's drag;
   toggle "Ask before marking" DEFAULT OFF, when on a small confirm is shown). Owner change: NO "NEW detection"
   card / setting - backend stays fixed: first visit = every video counts as seen, only later new videos are NEW.
5. Local AI (new): "Your GPU" card (GPU name big, "8 GB VRAM", ring gauge of FREE VRAM, Ready / Busy chip);
   "Model" card (name "Qwen3-VL 8B · Q4", size, Installed / Not installed state, lime progress bar, Download with
   Pause / Resume / Cancel (v1.54 code), Remove, "Choose model folder…" (pick a folder that already has the model
   files; validated), the EXPECTED model path + "Open folder" + "Copy path" so the owner / his team can copy the
   files there by hand); "Engine" card (segmented CUDA | Vulkan, "Build b12977 · Installed", download engine);
   "Caption quality" card (toggles "Repair missing emoji with DeepSeek" ON, "Warn when GPU memory is busy" ON).
   Owner: "Import from Clipro" REMOVED from the UI entirely. Any Local AI control elsewhere moved here (no duplicates).
   Dev PC has an AMD RX 580: must show a sensible non-NVIDIA state (no CUDA, free VRAM not readable) without errors.

### DONE in this commit
- `app/pages/settings.py` rewritten: `TABS` / `ACTIVE_TABS` = the 5 tabs; `SettingsTabBar` = white pill, wraps on
  narrow windows, active tab icon turns lime; `SettingsPage` holds `general_panel`, `platform_panel` (Platforms card
  `platform_section` with `PlatformTile`s + `open_platform(key)` + Gemini card), `download_panel`, `browser_panel`,
  `local_ai_panel`; `show_settings_tab()` (default General; "Scraping" -> Download); staged values API
  `has_changes / save_changes / reset_defaults`. `SettingsPageContainer` is now a QWidget = scroll area (`.scroll`,
  `.page`) + sticky `SettingsBottomBar` (`bar.save_button`, `bar.reset_button`, `bar.state` "Unsaved changes").
  Staged (Save writes, Reset restores defaults after a confirm): Creator Browser, Local AI caption quality, Download
  video selection filter. Everything else still saves at once (folders, cookies, keys, Gemini, pipeline switches,
  resolution, structure, parallel).
- NEW `app/widgets/settings_ui.py`: `Toggle` (painted lime switch, animated), `SetCard`, `ToggleRow`,
  `rows_with_dividers`, `Segmented`, `StatusChip`, `GaugeRing`, `ghost_button`, `primary_button`, `shadow`.
- NEW `app/widgets/settings_tabs.py`: `GeneralPanel`, `CreatorBrowserPanel` (+ `MarksPreview`, `DragTile`),
  `LocalAIPanel` (uses `caption_card_ui.local_ai_jobs()` for download / pause / resume / cancel / engine jobs).
- NEW `app/services/browser_settings.py` (QSettings `browser/*`, defaults show_marks=1 hide_done=0 hover_download=1
  open_control=1 again_quality=1080 drag_uploaded=1 drag_ask=0; `overlay_options()`).
- NEW `app/services/data_storage.py`: `usage()` and SAFE `clean_cache()` (only Cache / Code Cache / GPUCache /
  ShaderCache / Dawn* / GPUPersistentCache folders inside `<data>/WebView2` and `<data>/gemini_chrome_profile`, plus
  `%TEMP%\cmp_lai_*` / `cmp_ytdlp_*` older than 1 h; never DB, thumbnails, cookies / Login Data, models, downloads).
- Creator Browser wiring: `video_marks.apply_js(..., options)`; MARKS_JS reads `payload.opts` (marks on/off incl.
  count bar + Hide done, hover button on/off - drag grip stays, opened-video control on/off, Hide done start value
  replaces the old per-site localStorage, "Download again" default quality); `VideoMarksController` re-sends options
  when the saved settings change (live on the open page). Drag-out: `CreatorsPage.file_dragged_from_page` (connected
  to `marks.fileDragged`) -> `markUploadedRequested(key)` -> `main_window` -> `VideosPage.mark_uploaded_by_key(key)`
  (same `mark_uploaded_many(move_now=False)` as a Video Manager drag). "Ask before marking" = QMessageBox.question.
- Local AI: the Caption card's "Local AI ▾" button + `LocalAIDropdown` were REMOVED (moved to the tab; `LocalAIJobs` /
  `local_ai_jobs()` stay in `caption_card_ui.py`). `local_ai.expected_model_dir()`, `local_ai.choose_model_folder()`
  (accepts the models folder or its `vram8` folder), `local_ai.vram_warn_enabled()`. Caption values
  `local_ai_repair` / `vram_warn` (`download_settings.caption_value`, `CaptionSettings`), gated in `captions.py`
  (DeepSeek repair of a Local AI answer) and `local_ai.caption_raw` (VRAM warning). In the Model card "Remove" deletes
  the downloaded model from CMP's folder; when a custom folder is chosen it becomes "Use default folder" (never deletes
  someone else's files).
- Download: `DlCard` restyled (no icon tile / divider, shadow, big title); resolution moved to new `QualityCard`
  (segmented; the old `resolution_combo` stays hidden as the value model); `DownloadTabPanel` 2 columns from 860
  design px: Video selection + Quality | Downloads + Caption pipeline; its footer Save is hidden (bottom bar saves;
  `has_changes / reset_defaults` added). Caption card title "Caption pipeline", no icon tile.
- Platform Accounts: `PlatformAccountCard.pillChanged` signal + `pill_style`; `GeminiBar(card=True)` one-column card
  layout (`_layout_mode == "card"`).
- theme.qss: new block "v1.58.0 Settings redesign" at the END of the file (objectNames `Set*`, `SettingsTab`,
  `SettingsTabBar`, `SettingsBottomBar`, `GeminiBar[card="true"]`, `DlCard`).
- Tests: NEW `tests/test_v172_settings_redesign.py`; updated test_smoke, test_v134, test_v159, test_v160 for the new
  layout; `test_v166_local_ai.DropdownTests` skipped (dropdown replaced; covered by test_v172).

### REMAINING from session 1 (all DONE in session 2 above, except the RTX 4060 Local AI check)
1. Run the FULL suite serially (QT_QPA_PLATFORM=offscreen; skip test_v130/test_v131; known fails test_v124,
   test_youtube_sync) and fix anything new. In this session only the Settings / marks / Local AI modules were run.
2. Real check with the VISIBLE app on the dev PC (temp copy of the data folder is fine, delete after): open every
   tab, screenshot, compare with the spec above at 100 % and 125 % scaling and a narrow window; fix clipping /
   overlap. Known rough spots from offscreen shots: Creator Browser left column labels get narrow next to the badge
   preview at ~1366 px (consider moving the preview under the toggles below ~1200 px); the Gemini card was once
   painted empty in a full-window offscreen grab (rendered fine standalone - verify on screen); Storage legend dots.
3. Creator Browser real checks in the in-app creator browser: marks hidden when "Show status marks" off; hover button
   gone when off; opened-video control gone when off; Hide done default; Download again chip starts at the chosen
   quality; drag-out marks Uploaded when on, not when off, confirm when "Ask before marking" on.
4. Local AI tab on the AMD dev PC (expected: RX 580 8 GB, Vulkan only, "total VRAM" ring, chip "Setup needed" until a
   model + engine exist) and, if possible, on the RTX 4060 PC (free VRAM ring, Ready / Busy).
5. General: verify "Clean temp & cache" on a real data folder copy (files in use by a running WebView2 are skipped).
6. Update docs + PROJECT_GUIDE.md (new modules), commit, push, verify against origin/main.

## LAST CHANGE - v1.57.0 Drag a downloaded video out of the creator page (2026-12-20 PKT)
- Owner: drag a downloaded video file straight from the in-app creator page (grid card or the opened video's control)
  into a browser upload box, Explorer, WhatsApp / Telegram - the way Video Manager cards already drag (v1.44.0).
- Problem: the creator page is a native WebView2 surface (another process), so a press on the page never reaches Qt
  and Qt cannot start a real file drag (CF_HDROP) from inside the page.
- `app/services/video_marks.py`: `library_index` entries now carry `path` (the `local_path` of the newest Downloaded
  row of that video). MARKS_JS: a lime round grip (`.cmp-grip`, "move" icon) at the bottom-right of a hovered
  Downloaded / Done grid card and beside the Downloaded pill in the opened-video control (`#cmp-open`);
  `M.grip()` returns the grip's CSS rect + its card / player rect + innerWidth; `M.holdGrip(k)` keeps that card
  hovered while the mouse sits on CMP's native window (page `mouseleave` ignored while held); `M.note(text)` shows a
  short `#cmp-note` toast inside the page for 3.5 s (Qt widgets would be hidden under the native surface).
  Python helpers: `GRIP_JS`, `hold_js(key)`, `parse_grip(result)` (None = no grip on screen), `note_js(text)`,
  `DRAG_PROBLEMS` + `drag_problem_text(reason)` (one text per `drag_files.file_problem` reason: missing / not_done /
  partial / empty).
- `app/widgets/video_marks.py`: `VideoMarksController.drag_timer` (80 ms, runs ONLY while a Downloaded / Done mark was
  sent to the page) polls `GRIP_JS`; `to_global()` maps the grip's CSS px to global Qt px (`panel.container` width /
  innerWidth); `DragGrip` = a tiny frameless, always-on-top, non-activating Tool window painted with alpha 1 (invisible
  but takes the mouse) placed exactly over the lime grip. Press + move past startDragDistance -> `start_drag(key)`:
  `drag_path()` reads the library path + `file_problem()`; a problem -> in-page message (e.g. "Video file not found -
  it was moved, renamed or deleted. Download it again."), no drag; else `download_ui.start_file_drag` (same COPY drag
  as Video Manager) with `drag_preview()` = the card / player grabbed from the screen + the file name in lime.
  A plain click on the grip shows "Drag this onto a browser upload box, a folder or a chat to use the video file".
  New signal `fileDragged(key, accepted)` (nothing connected to it yet - see BACKLOG owner choice).
- Tests: new `tests/test_v171_drag_out.py` (13 tests: parse_grip shapes / no grip, hold_js / note_js escaping,
  drag_problem_text for every drag_files reason, library_index newest path, overlay JS parts, drag_preview, controller
  with a fake view + fake container: CSS px -> global rect, grip window shown / hidden + hold released, drag timer only
  with Downloaded marks, drag_path + missing-file message without a drag, real-file drag through a patched
  start_file_drag -> fileDragged(key, True/False)); temp files live in the module's own `cmp_tests_v171_*` folder,
  removed after. `tests/test_v167_video_marks.py` passes unchanged with `path` in the index.
  Full suite (71 modules, 925 tests, serial, skip v130/v131): only the 2 known fails (test_v124, test_youtube_sync).
- REAL CHECK 2026-12-20 (dev PC, visible ProfileBrowserPanel + controller in a temp CMP_DATA_DIR, real mouse):
  drag from a Downloaded card's grip and from the opened-video control into Windows Explorer and onto a Chrome page's
  drop zone / `<input type=file>` -> the real file arrived (accepted=True). Missing file: YouTube @BestHaircuts /shorts,
  the downloaded Short's file renamed, real mouse drag from its grip -> no drag started, page toast "Video file not
  found - it was moved, renamed or deleted. Download it again." (screenshot looked at, then deleted); file restored.
  All test files, the temp data dir and the test Chrome profile were deleted afterwards.
- Limits: a drag from the creator page does NOT mark the video Uploaded (Video Manager's drag does) - owner choice
  open in BACKLOG. The grip follows the page every 80 ms, so after a very fast scroll it can lag one tick.

## LAST CHANGE - v1.56.2 Opened video: one clean control, no grid overlays over the player (2026-12-20 PKT)
- Owner: marks from v1.55.0 leaked over the player when a video was opened (IG reel modal, TikTok video modal, YouTube
  Shorts, Facebook reel). Wanted: hide every grid overlay while a video is open and show ONE control for THAT video
  (keyed by its own id) at the player's top-right, not over platform controls.
- `app/services/video_marks.py`: `opened_key(page_url)` = key of the opened video (YouTube `/watch?v=` + `/shorts/<id>`,
  TikTok `/@u/video|photo/<id>`, Instagram `/reel|reels|p|tv/<code>` also under `/<user>/`, Facebook `/reel/<id>`,
  `/watch/?v=`, `/<page>/videos/<id>`; tab / grid URLs -> ""). `apply_js(..., opened)` adds `open: {k, h}`.
  MARKS_JS: `VIEWER_RE` (same rules, tested against opened_key) -> `M.viewing()`; while viewing, render hides the
  layer + bar and `renderOpen` draws `#cmp-open` (only when `open.h === location.href`): NEW / Uploaded pills, lime
  round download button, or Downloaded + quality chip (menu Best / 1080p / 720p) + Download again + "Already downloaded
  <date> · download again?" tip, or "Downloading…". Position: `player()` = biggest visible `<video>`, else the media
  box under the centre (YouTube Shorts shows a thumbnail before the video moves in); spots tried in order = inside the
  player's top-right stepping down 44 px, then just outside the corner, then the page top-right; `freeAt` rejects a
  spot over a small clickable platform element (link / button / field / role / cursor:pointer, <= 220x140).
  After the player closes (`wasViewing`) marks are redrawn at 200 / 600 / 1500 / 3000 ms (modal close changes only
  styles). popstate also redraws. Duplicate links of one video: the on-screen copy gets the mark.
- `app/widgets/video_marks.py`: `handle()` reads `opened_key(href)` (same platform only), maps its URL in `urls` (so a
  click on the control goes through `downloadRequested` -> CreatorsPage.download_from_page -> normal queue), adds
  its mark to the marks sent, sends `open` only when it changed (`sent_open`, reset on a fresh document / end).
- Tests: new `tests/test_v170_opened_video.py` (opened_key per platform + grid pages, JS regex agrees, payload,
  controller with a fake view: opened reel mark + key, request -> downloadRequested, downloaded post, back to grid,
  other platform ignored). Full suite (70 modules, 912 tests, serial, skip v130/v131): only the 2 known fails
  (test_v124, test_youtube_sync).
- REAL CHECK 2026-12-20 (dev PC, visible ProfileBrowserPanel + VideoMarksController in a temp CMP_DATA_DIR with the
  owner's saved sessions copied, real mouse via SetCursorPos/mouse_event, downloads with `downloader.download_video`
  into a temp folder; screenshots looked at, then deleted): **YouTube @BestHaircuts /shorts** -> click a Short: grid
  marks + bar hidden, lime button beside the player's top-right; click -> "Downloading…" -> Downloaded + 1080p chip +
  Download again + tooltip (10 s, file OK); browser Back -> grid card ring + Downloaded + date, bar "1 Downloaded".
  **TikTok @nasa** -> video modal: button inside the stage's top-right under TikTok's "…" (not over search / avatar);
  download OK (4 s) -> Download again + chip; close X -> 15 grid marks back. **Instagram nasa /reels/** -> reel modal:
  control inside the video's top-right; download OK -> Downloaded + chip (chip got a light border: dark chip was
  invisible on dark video) ; close X -> grid marks + bar back. **Facebook NASA /videos/** -> reel page: control inside
  top-right; download OK (17 s), chip -> 720p -> Download again sent (720, again=True); close X -> grid, Downloaded
  mark on the Latest Videos card (needed the on-screen-copy fix).
- Limits: the YouTube session on the dev PC shows signed out (Shorts still play); the control follows the biggest
  on-screen `<video>`, so a page with two big players picks the bigger; position is re-checked on every redraw.

## NEXT TASK - owner queue (2026-12-20 PKT)
1. Owner: SYNC (+ `pip install -r requirements.txt`) and check v1.56.0 / v1.56.1 (Local AI caption on the RTX 4060
   PC) / v1.56.2 (opened video control) / v1.57.0 (on a creator page hover a Downloaded card -> lime grip at its
   bottom-right, or open a downloaded video -> grip beside "Downloaded"; drag it into a browser upload box, Explorer,
   WhatsApp / Telegram).
2. Owner choice (BACKLOG): should a drag from the creator page also mark the video Uploaded like Video Manager's drag?
   If yes: connect `VideoMarksController.fileDragged(key, accepted)` in CreatorsPage to the same mark-uploaded path
   Video Manager uses (only when accepted=True), then `invalidate_library()`.

## LAST CHANGE - v1.56.1 Local AI fixes: ffmpeg fallback, emoji repair, VRAM-busy warning, test temp cleanup (2026-12-20 PKT)
- From the v1.54 Local AI test on the owner's RTX 4060 PC (rtx-pc, test-only clone): CMP had no ffmpeg; good Local
  AI captions were rejected only for "no emoji"; a busy GPU made starts slow with no hint.
- `requirements.txt`: `imageio-ffmpeg>=0.5`. `gemini_caption.ffmpeg_candidates()` / `ffmpeg_exe()` = PATH ->
  imageio_ffmpeg.get_ffmpeg_exe() -> `data_dir()/tools/ffmpeg.exe` -> `%LOCALAPPDATA%\Clipro\bin\ffmpeg.exe` (first
  existing file). `downloader.ffmpeg_path()` falls back to it; new `downloader.ffmpeg_location()` passes the binary
  path itself to yt-dlp when its name is not ffmpeg.exe (imageio's `ffmpeg-win-x86_64-v7.1.exe`).
- `captions.make_caption` Local AI step: on an unusable answer it now calls `_repair_with_deepseek` (DeepSeek /
  External API, same as the Gemini step); if that gives nothing and the reason is "no emoji", `with_safe_emoji()`
  rebuilds the line with ✨ after the title and re-checks it with `rules.fit_model_answer` (still strict: no title /
  too few hashtags -> still rejected). Labels: "Local AI (format fixed by DeepSeek / External API)" / "Local AI
  (emoji added)".
- `local_ai.vram_warning(tier, vendor)` (nvidia-smi memory.free vs model size + 768 MB) runs before LlamaServer starts
  in `caption_raw`; non-blocking: logged to `cmp.local_ai` and returned via `take_warning()` into the caption notes.
- `tests/_temp_cleanup.py` (imported at the top of every test module) wraps tempfile.mkdtemp / mkstemp, removes the
  `cmp*` paths under %TEMP% at exit (a hidden delayed `rd` for folders Windows still locks).
- Tests: new `tests/test_v169_local_ai_fixes.py`. Full suite (69 modules, 906 tests, 4 in parallel, skip v130/v131):
  only the known test_v124 + test_youtube_sync fails (test_smoke compile check can fail ONLY when modules run in
  parallel - compileall force-writes the same .pyc; it passes alone). After the run no `cmp*` temp folders were left.
- Not checked for real here (dev PC has an AMD RX 580, no CUDA): the owner should run a Local AI caption on the RTX
  4060 PC after SYNC (pip install -r requirements.txt for imageio-ffmpeg).

## LAST CHANGE - v1.56.0 Clipro parity scraping (2026-12-20 PKT)
- Owner (repeated many times): copy Clipro's scraping logic EXACTLY for YouTube, TikTok, Instagram, Facebook. Clipro
  read-only sources diffed side by side: `E:\ToolProjects\Downloading Tester - Creator Manager Pro\clipro` (ec6107c)
  and `D:\clipro_v1.3_final` on the dev PC (extract_worker / instagram / facebook / facebook_edges are byte-identical
  to ec6107c; only youtube.py + config.py are newer). Owner decisions (final): a Shorts / Reels URL returns ONLY
  shorts / reels; NO photo / slideshow posts on TikTok / FB / IG (skipped, never counted).
- YouTube (`online_videos.youtube_scrape_urls` + new `youtube_url_tab`): Clipro reads the URL as given, so a tab URL
  (`/@x/shorts`, `/videos`, `/streams`, `/live` -> streams) lists ONLY that tab; a bare channel URL keeps the Videos ->
  Shorts -> Live walk (= Clipro's channel home order). Shorts listing has no counts (Clipro shows "—"); CMP's v1.51
  stats pass fills views + likes.
- TikTok: `online_videos.is_tiktok_photo_entry` - a photo / slideshow item in yt-dlp's flat listing has thumbnails
  `cover` + `originCover` but never `dynamicCover` (real videos always have it; checked on 236 posts of @nasa /
  @khaby.lame / @bellapoarch with yt-dlp's own `imagePost` flag: 0 misses). `entry_to_video` returns None for them
  (and for `/photo/` URLs), so Top N counts videos only. Comments now carried from the listing (`comment_count`,
  Clipro emits them). Downloader: `/photo/` URLs are refused and an audio-only result (`.m4a` etc. or vcodec none)
  is deleted and returned as `DownloadResult(skipped=True, error=PHOTO_POST_ERROR)`; `JobResult.skipped` passes it
  on (never a success).
- Instagram (`profile_scrape.run_instagram`): Clipro's `fetch_counts_for` ported (`JS_FETCH_COUNTS`,
  `shortcode_to_media_id`, `ig_fill_counts`, the page's own signed `/api/v1/` headers captured from requests) - reels
  whose views / likes did not come with the scroll payload are read from media/info (batches of 10, stop at
  feedback_required). Comments carried. NOTE: on the dev PC with the owner's session the scroll payload already had
  views + likes for 30/30 (nasa, behindthechair_com, khaby00); missing IG views on the owner's PC most likely came
  from the no-session fallback route (`list_instagram`, first 12 posts, views only) - the strip note tells when.
- Facebook (`profile_scrape.run_facebook`): Clipro Phase 2 ported - `fb_probe` opens each reel whose views / likes are
  missing after the scroll (`www` then `m.` host, 1800 ms), Clipro HTML_COUNT_RES / COUNT_TEXT_RES regexes,
  `fb_likes_from_dom` (Like control number, else the count above the comment count in the action rail,
  `fb_display_matches` for rounded "7.3K"), and the grid tile view count (`_fb_collect` dom_views: bare count line or
  "1.2M views" in the tile's parents) = Clipro's `dom_views`. Order: edges > /videos/ nodes > probe > tile.
  `facebook_url_tab`: a `/reels/` URL never falls back to the Videos tab (owner: reels only); a `/videos/` URL opens
  the Videos tab (Clipro opens the URL as given); a bare page URL keeps v1.54.1 (reels, then videos when empty).
  Comments carried into OnlineVideo (`_scrolled_videos`).
- Max N stop (owner: "where Clipro stops once enough matches are found, do the same"): Clipro stops YouTube / TikTok
  at the match cap, Instagram / Facebook kept scrolling (its rows were just dropped). CMP now stops IG / FB too:
  `scroll_collect(enough=)` + `match_counter` (only videos whose counts are KNOWN and pass count; unknown counts never
  trigger the stop). `scroll_profile` / `scrape_instagram` / `scrape_facebook` take `match_cap` + `passes`
  (`scrape_creator` passes them for All + Min views/likes + Max N).
- Download quality (`downloader.CLIPRO_FORMATS` / `clipro_format`): TikTok / Instagram / Facebook use Clipro's exact
  per-resolution format strings (1080 / 720 / best, `height<=N`, Facebook avc1 first) and no format_sort; YouTube
  unchanged (`bv*+ba/b` + `res:N` = Clipro youtube.py). Without ffmpeg the single-file format stays. Facebook:
  Clipro `ensure_h264` ported (`downloader.ensure_h264` / `video_codec` via `ffmpeg -i`, no ffprobe needed):
  non-H.264 (AV1 1080p) is re-encoded in place, libx264 crf 23 preset fast, AAC, +faststart.
- Tests: new `tests/test_v168_clipro_parity.py` (25), `test_v165` FB edge test runs with `probe=False`, `test_v160`
  format test updated for the Clipro strings (ffmpeg mocked). Own TemporaryDirectory, removed in tearDownModule.
- PC test run 2026-12-20 (each module in its own process, temp CMP_DATA_DIR in a TemporaryDirectory, 4 parallel,
  test_v130 / test_v131 skipped): 68 modules, 896+ tests, all OK except the 2 known pre-existing fails (test_v124 reel
  fallback, test_youtube_sync "YouTube RSS" label).
- REAL CHECK 2026-12-20 (dev PC, owner's saved cookies copied into a temp CMP_DATA_DIR, deleted after):

  | Platform | URL + filter | Scrape | Views / likes / comments | Shorts-only | Photo posts | Download (ffmpeg -i) |
  |---|---|---|---|---|---|---|
  | YouTube | @NASA/shorts, Top 30, >=10K | 30 in 2.3 s (only /shorts asked) | listing 0/0 -> stats pass 30/30 views + likes (73 s, 3 parallel), comments 6 | 30/30 /shorts/ | n/a | 2x 1080x1920 h264 + aac, ~15 s each |
  | TikTok | @nasa, Top 30, >=100K | 30 in 9.8 s | 30/30/30 from the listing | 30/30 /video/ | skipped (e.g. 7720374260904037646); a photo URL download -> skipped, no file | 1080x1920 hevc, 720x1280 hevc (max available) |
  | Instagram | nasa/reels, Top 30, >=1M | 30 in 18.7 s | 30/30 views + likes from the scroll | 30/30 /reel/ | none (reels tab) | 2x 720x1280 h264 (IG max) |
  | Instagram | nasa/reels, All >=5M max 15 | 15 kept, 40 read, **21 s** (was 173 s / 500 posts) | 15/15 | yes | - | - |
  | Facebook | MrBeast6000/reels, Top 30, >=100K | 30 found in 19.5-22.7 s, 28 kept | 28/28/28; with every 3rd reel's edge counts hidden on purpose: 30/30 via probe + tile (100.8 s) | 30/30 /reel/ | none | AV1 1920x1080 -> re-encoded h264 1080p (26-min "reel", 493 s); 720p h264 (avc1 picked first) |
- Clipro behaviour compared: YouTube = Clipro's flat listing (Clipro shows "—" views for Shorts; CMP adds the stats
  pass); TikTok = Clipro's yt-dlp listing + 3 tries (+ photo skip, owner); Instagram / Facebook = Clipro's scroll
  (wheel 3000 + scrollBy 1500, stop after 8 rounds without new + 4 without growth) + count fill, plus the Max N stop
  Clipro has only on YouTube / TikTok. Not ported (unchanged): Clipro's caption pool / per-reel caption reads (titles),
  Facebook GPU transcode queue, the full facebook_capture record parser (CMP uses FacebookEdgeStore + the probe).

## LAST CHANGE - v1.55.0 Video status marks + hover download on the creator page (2026-12-20 PKT)
- Owner-approved designs (lime theme): `cmp_marks_design.png` (badges / count bar / "N new videos" card) and the
  owner addition `cmp_marks_hover_design.png` (one-click download on hover). Goal: on a creator's page in the in-app
  browser (Creators > Open Creator Page) see which videos are NEW, already Downloaded, already Uploaded.
- How the embedded browser works: native Qt WebView2 (`QWebView`, `QT_WEBVIEW_PLUGIN=webview2`) - **no web channel**,
  only `runJavaScript(script, callback)` (the callback is REQUIRED: a call without one does nothing). So the overlay
  is a script that polls: `app/widgets/video_marks.py` `VideoMarksController` (one per `ProfileBrowserPanel`, OFF
  until `CreatorsPage.open_creator_page` calls `begin(creator_key, profile_url, platform)`; My Assets' use of the panel
  stays without marks) runs every 1.5 s `MARKS_JS` (installs once per document) + `__cmpMarks.collect()` -> new video
  links + `location.href` + queued hover clicks; Python maps links to keys and answers with
  `__cmpMarks.apply({keys, marks, res})`.
- `app/services/video_marks.py` (Qt-free): `link_key` = `clipboard_import.parse_video_link` key (YouTube
  `/watch?v=` + `/shorts/<id>`, TikTok `/@u/video/<id>`, Instagram `/reel|/p|/tv/<code>` also under `/<user>/`,
  Facebook `/reel/<id>`, `/<page>/videos/<id>`, `/watch/?v=`; short links vm.tiktok / fb.watch / share -> no key);
  `library_index` (Downloaded / Uploaded / Downloading + dates from `library_store` videos, the same rows Video
  Manager + Uploads use); `status_for` done > up > dl > new; `mark_for` -> `{s, d, b}` (date = uploaded, else
  downloaded; b = Downloading); `on_profile`; `pending_new`; `new_card_text` / `relative_time`; `parse_collect` /
  `download_requests`; `MARKS_JS` = the overlay: own fixed layer (pointer-events none) clipped under the platform's
  fixed top bar, per card ring + glassy pills (orange NEW with glowing dot, green ✓ Downloaded, blue ↑ Uploaded,
  lime "Downloading…" spinner) + dark date chip + Done frost/check for downloaded+uploaded; floating white/lime count
  bar (N New / N Downloaded / N Uploaded / Hide done toggle, stored in the page's localStorage `cmp_hide_done`; Hide
  done sets display:none on the card's grid item); hover: round lime download button top-right (not downloaded) or
  "1080p ▾" quality chip (Best / 1080p / 720p, default = Settings > Download > Resolution) + lime "Download again"
  pill + "Already downloaded <date> · download again?" tooltip; re-draws on scroll / resize / MutationObserver.
  **No innerHTML / HTML strings** (YouTube Trusted Types): every node is built with createElement(NS).
- NEW rule (documented choice): `app/storage/marks_store.py` (tables `creator_checks`, `creator_seen` in creators.db,
  key `"<platform>:<handle key>"`). The FIRST time a creator page is opened is the **baseline**: every video seen is
  stored as known, nothing is NEW. Later visits store videos not seen before as NEW (`is_new` 1, `first_seen`). Only
  links seen while the page is the creator's own page (`on_profile`) are recorded. A NEW video stays NEW until it is
  downloaded or uploaded (no expiry, no "mark as seen" - ask the owner if he wants one).
- Creator Details: warm card "● N new videos since last check · <relative time of when they were found>" + lime
  **Download new** under Recent Videos (`CreatorDetailsPanel.set_new_videos`, `downloadNewRequested`;
  `QFrame#CreatorNewVideosCard` in theme.qss); hidden at 0. `CreatorsPage.download_new` / `download_from_page` emit
  `downloadUrlsRequested(handle, platform, urls, resolution, force)` -> `MainWindow.download_creator_urls` ->
  `VideosPage.download_urls` (adds library rows like the online mix, then `enqueue_downloads`: normal queue, folder,
  caption, parallel settings). Queue jobStarted / jobFinished -> `CreatorsPage.library_changed` (marks + details live).
- Download pipeline: `DownloadJob.resolution` ('' = setting) + `force`; `run_job` passes `resolution` to a
  downloader that takes it (`downloader.download_video(..., resolution=)` -> `build_ydl_opts`) and for `force` renames
  the existing file to `<file>.cmp-old` (yt-dlp has no-overwrites), deletes it after a good download, restores it on a
  failure; `enqueue_downloads(..., resolution, force)` (force skips the "already downloaded" skip).
- Tests: new `tests/test_v167_video_marks.py` (15: link keys per platform + non-video links, on_profile, statuses /
  marks / counts / pending / texts, collect + requests parsing, overlay script checks, marks store baseline -> NEW,
  controller with a fake view (baseline, NEW, other-creator page ignored, hover request, fresh document), run_job
  resolution + download again (set aside / restore), details card, CreatorsPage signals, VideosPage.download_urls with a
  fake downloader incl. download again). Own TemporaryDirectory, cleaned (gc + DeferredDelete first: open sqlite
  connections lock creators.db on Windows).
- PC test run 2026-12-20 (every module separately, offscreen, temp CMP_DATA_DIR per module, 4 parallel, test_v130 /
  test_v131 skipped, temp runner deleted): 67 modules, 872 tests, all OK except the 2 known pre-existing fails
  (test_v124 reel fallback, test_youtube_sync "YouTube RSS" label).
- REAL CHECK 2026-12-20 (dev PC, visible window, temp CMP_DATA_DIR + temp download folder, owner's saved cookies copied
  in memory into the temp settings, real mouse hover / clicks via SetCursorPos, screenshots compared with both designs
  then deleted): **YouTube @BestHaircuts /shorts**: 46-48 cards keyed, baseline 48 known / 0 NEW; hover -> lime round
  button; click -> "Downloading…" -> Downloaded + green ring + "Dec 20" chip, file 1080x1920; hover on it -> "1080p ▾"
  + Download again + tooltip; quality menu -> 720p -> Download again -> same file re-downloaded at **720x1280**, no
  .cmp-old left; 3 seen videos forgotten -> second visit: 3 NEW (orange ring + pill), bar "3 New 2 Downloaded 0
  Uploaded", details card "3 new videos since last check · just now"; one video set Uploaded -> Done frost + both pills;
  Hide done hid 1 card, toggle back restored it; **Download new** queued 3 -> "Downloading…" pills -> all Downloaded,
  card gone, bar "0 New 5 Downloaded 1 Uploaded". **TikTok @nasa**: 29 keyed, hover download OK (HEVC 1080x1920), 3
  NEW on revisit + card. **Instagram nasa /reels/**: 12 keyed, hover download OK (720x1280), 3 NEW + card.
  **Facebook NASA /videos/**: 21 keyed (cards below the fold - scrolled), hover download OK (1080p), 2 NEW + card;
  the count bar now sits under Facebook's fixed top bar (elementFromPoint clip fix).
- Known limits: NEW needs the page scrolled far enough for the grid to load (only cards the page rendered are seen);
  TikTok photo posts (`/photo/`) get no marks/hover; Facebook carousel cards ("Latest Videos") get hover only when they
  link to a video id; library rows added by Download new / hover have the URL as their title (the card title is not
  read); overlay sizes follow the page zoom (WebView2 zoom < 1 in CMP, so pills look smaller than in the mockup);
  PRE-EXISTING: Creators page looks creators up by handle only, so two saved creators with the same handle on
  different platforms (TikTok @nasa + Instagram nasa) open the first one's page (not changed).

## NEXT TASK - owner check of v1.55.0 (2026-12-20 PKT)
1. Owner: SYNC, open a creator (Creators > Open Creator Page) twice: first visit = baseline (no NEW), later
   visits mark new uploads; try hover download / Download again (quality chip) / Hide done / Download new.
2. Owner decisions (BACKLOG): should NEW expire or get a "mark as seen"? read the card title for library rows?
   Creators with the same handle on two platforms (pre-existing lookup by handle).
3. The earlier queue below (v1.53 / v1.54 owner checks, download parity) is still open.

## REAL SCRAPE TEST - v1.54.1 (2026-12-20 PKT, dev PC, owner's fresh cookies)
Owner gave fresh IG / FB / TikTok / YouTube cookies; saved through `platform_sessions` exactly like Settings >
Platform Accounts (check_session -> save_cookies -> record_result; DPAPI; never printed): all four **Connected**.
Tested through CMP's own code (`online_videos.scrape_creator` force, no store; `OnlineVideosController` stats pass;
`download_robust.download_with_retries` + `downloader.download_video`, Resolution setting 1080):
- YouTube @NASA: Top 30 most views 30 in 6.3 s; All max 60 -> 60 (2.8 s); All >=500K max 20 -> 20 (3.8 s, 97
  listed); Top 30 >=100K -> 21 of the first 30 (Clipro rule). Stats pass (controller): 30/30 views + likes in 80 s
  (3 parallel); **comments never come for YouTube** (yt-dlp gives no comment_count even on a full extract). Min likes
  keeps every YouTube row until the stats pass (listing has no likes - Clipro rule). Download 1080p h264+aac OK.
- TikTok @nasa: Top 30 most views 30 (8.3 s); All max 60 -> 60 newest-first by date; All >=50K likes max 15 -> 15 (48
  listed). Listing has views + likes (no stats pass). Download 1080x1920 **HEVC**; a photo/slideshow post downloads as
  `.m4a` (audio only) and counts as OK (Clipro does the same).
- Instagram nasa: profile URL and /reels/ both work. Top 30 most views 30 (20.5 s); All max 60 -> 60 (29 s); Top 30
  >=100K likes -> 9; All >=5M max 15 -> 15 but **173 s** (the scroll reads 500 posts before the match cap applies -
  spec "with a filter the whole profile is scanned"). Download 720x1280 h264 (Instagram's best).
- Facebook: MrBeast6000 (has a Reels tab) Top 30 30 (19 s), All max 60 -> 60 (27 s). **NASA (no Reels tab) gave 21
  from the HTTP fallback -> fixed in v1.54.1** (now 30 / 60 via the Videos tab, ~45-50 s). Downloads 1080p h264 for
  reels; a NASA /videos/ video came as **720p h264 because its 1080p/1440p exist only as AV1** (FB format string
  prefers avc1, Clipro rule). **416 stuck .part -> fixed in v1.54.1.**
- NASA's /videos/ tab starts with a few 2019-2023 "featured" videos after the newest 6 (Newest = page order).
- YouTube `/@x/shorts` and `/@x/videos` URLs read the same Videos -> Shorts -> Live walk as `/@x` (v1.49 Type removed),
  so a /shorts URL gives long videos first.

## NEXT TASK - owner queue (2026-12-19 PKT): owner checks of v1.53 / v1.54 on his PC, then download parity

v1.53.0 (profile scroll like Clipro, no footer Play) and v1.54.0 (Local AI like Clipro: download, engine, Clipro
import) are BUILT and pushed. Next:
1. **Owner check of v1.54.0 on the RTX 4060 PC** (has Clipro's model): Settings > Download > Caption > "Local AI ▾"
   must show "GPU: NVIDIA GeForce RTX 4060 · 8 GB VRAM", model Qwen3-VL 8B (Q4) · 5.8 GB, "Clipro's model found" +
   **Import from Clipro** (hard links when Clipro's folder is on the same drive as `%LOCALAPPDATA%`, else a copy),
   then Installed; engine "llama.cpp (CUDA) ✓" when Clipro had the CUDA engine, else **Get CUDA · 767 MB**; turn on
   step 4 and download one video with Gemini off -> the caption must come from Local AI (`llama_server.log` in the
   CMP data dir `logs`). Real GPU inference was NOT run by the agent (dev PC: RX 580, no model).
2. Still open from the owner's v1.53 ask (item 3, not built): DOWNLOAD parity with Clipro per platform (aria2c for
   files > 20 MB, Facebook no-formats retry, H.264 re-encode for Facebook, URL grouping, URL-history dedupe) - plan
   `C:\Users\Public\cmp_clipro_port_plan.md`, Clipro `modules/*.get_ydl_opts`, `workers/download_worker.py`.
3. DONE 2026-12-20 (v1.54.1): fresh IG / FB / TikTok / YouTube cookies saved on the dev PC, real scrape + stats +
   1080p download test on all four platforms - see "REAL SCRAPE TEST" above. Open product decisions listed there
   and in BACKLOG (YouTube /shorts URL, TikTok photo posts, Facebook AV1 1080p vs H.264 720p, IG/FB match-cap stop,
   comments count).

## LAST CHANGE - v1.54.0 Local AI like Clipro: model download, llama.cpp engine, import Clipro's model (2026-12-19 PKT)
- Owner (2026-12-19): the Caption card's "Local AI ▾" said "Not installed … model download is not built into CMP
  yet"; build it like Clipro: GPU detection, model selection (Qwen3-VL 8B Q4 for 8 GB), model folder incl.
  importing / copying Clipro's `local_ai_models` into a CMP-owned folder, the download, the caption step. Do not
  download the 5.8 GB model on the dev PC.
- Source: `D:\clipro_v1.3_final` HEAD cfac0e3 plain files (read-only): `core/local_ai.py` (20 KB),
  `workers/local_ai_worker.py`, `ui/local_ai_menu.py`, `tools/bin_fetch.py` (Vulkan pin). The `build\pyarmor_src`
  copies named in the queue are the SAME files Pyarmor-obfuscated (unreadable) - the plain ones are the real source.
- `app/services/local_ai.py` (Qt-free): `ModelFile` gains url / sha256 / subdir; CATALOG = Clipro's HF URLs + pinned
  SHA-256 (vision files only: 8 GB tier = Qwen3VL-8B-Instruct-Q4_K_M.gguf + mmproj Q8_0 = 5.8 GB; Whisper / YAMNet
  not ported); `download_tier` (Clipro: .part resume via HTTP Range, server-ignores-Range restart, size + SHA-256
  check, Stopped on pause / cancel), `downloaded_bytes` / `delete_partial` / `delete_tier` / `free_bytes` /
  `progress_text`; `ENGINES` cuda (llama b12977 win-cuda-12.4 + cudart, 767 MB, Clipro's optional CUDA engine) +
  vulkan (b12977 win-vulkan-x64, 39 MB, what Clipro bundles in bin\llama\vulkan), `install_engine` (unzip exe +
  dll into `<models>\runtime\<kind>` + VERSION, staging, retry os.replace), `engine_installed`, `delete_engines`;
  Clipro import: `clipro_models_candidates` (registry `HKCU\Software\Clipro\Clipro\local_ai\models_dir`, then
  `%APPDATA%\Clipro\local_ai_models`), `scan_models` / `find_clipro_models` (complete tier only, never the CMP folder),
  `import_models` (vision files of each installed tier + Clipro's engines; hard link on the same drive, else chunked
  .part copy with progress / cancel; the Clipro folder is only read); `run_job(kind, ...)` = Clipro worker logic
  (disk check, ok / paused / cancelled / error). `server_exe` also finds `<models>\runtime\vulkan` and Clipro's
  install `%LOCALAPPDATA%\Clipro\bin\llama`. `Status` gains vendor / tier_key / engine; the not-installed text now
  says "Download … or import the model Clipro already downloaded". Default models folder (unchanged) =
  `<CMP data dir>\local_ai_models` (`%LOCALAPPDATA%\...`, outside the repo). Caption step 4 (`caption_raw`,
  llama-server, 12 frames) unchanged.
- `app/widgets/caption_card_ui.py`: `LocalAIJobs` (app-wide QObject, one job at a time on a daemon thread; keeps
  running when the dropdown closes; Clipro's LocalAIController) + `LocalAIDropdown`: Download · 5.8 GB / Resume /
  Installed, progress bar + text, Pause, Cancel; "Engine: llama.cpp (CUDA|Vulkan) ✓" or Get CUDA · 767 MB (NVIDIA) /
  Get Vulkan · 39 MB; "Clipro's model found" + Import from Clipro; Browse, Delete (model + engines, asks first);
  Check again. Header dot is orange while a job runs. `theme.qss`: `QProgressBar#CapLaBar`.
- Tests: new `tests/test_v166_local_ai.py` (13: catalog / URLs / SHA, progress text, resume + Range + checksum,
  pause / cancel / disk space, Vulkan engine unzip + server_exe, engine without server, Clipro candidates, find +
  import (untouched source, skip on re-run), copy fallback + cancel without .part, status texts, caption_raw with a
  fake server, dropdown states, pause -> Resume -> Cancel on a thread, engine / import jobs).
- Real checks on the dev PC 2026-12-19 (temp folder, deleted): GPU check = "AMD Radeon RX 580 2048SP · 8 GB VRAM" ->
  Qwen3-VL 8B (Q4); no Clipro model folder on this PC (`%APPDATA%\Clipro\local_ai_models` missing); the real Vulkan
  engine download (39 MB, SHA-256 OK) unpacked and `llama-server.exe --version` = "build 12977"; the real Hugging
  Face Q4 model URL: first 3 MB -> Pause, Resume continued from 3 MB (Range) to 5 MB, Cancel removed the .part. NOT
  run: the full 5.8 GB download, a GPU caption, the Clipro import with a real model, the CUDA engine download.
- `tests/test_v165_profile_scrape.py` hardened: the settings-wiring test resets the saved default filter first
  and sets Min likes to 0 before stepUp (it failed when a full run shares one CMP_DATA_DIR).
- PC test run 2026-12-19 (every module separately, offscreen, one shared temp CMP_DATA_DIR, test_v130 / test_v131
  skipped, temp runner deleted): 66 modules, 854 tests, 852 pass, 2 fail = the known pre-existing test_v124 (reel
  fallback) + test_youtube_sync ("YouTube RSS" label); test_v165 re-run green after the fix above.

## LAST CHANGE - v1.53.0 Profile scrape gets every video (Instagram / Facebook scroll like Clipro), no footer Play (2026-12-19 PKT)
- Owner (2026-12-19): (1) remove the Play icon next to Download on Video Manager grid cards; (2) BUG "a profile
  scrape shows only ~9-10 videos"; (3) scraping like Clipro for every platform, incl. profile vs reels / shorts tab URL
  formats (owner hint).
- (1) `app/widgets/reels_grid.py` `ReelCard`: `ACTIONS` = download, favorite, more (the footer Play button, its icon
  and `_footer_play` are gone). The thumbnail / big Play circle still plays inside the card (`thumb.playClicked` /
  `clicked` -> `_inline`), so nothing depended on the footer button alone. Tests updated: test_v132 (footer order,
  play via the Play circle), test_v133 (`test_play_circle_plays_inline_and_footer_has_no_play`), test_v159
  (`test_footer_play_removed_play_circle_still_plays`, volume test plays via the Play circle).
- (2) Root cause (reproduced 2026-12-19 with `online_videos.scrape_creator`, temp data dir): YouTube @NASA and TikTok
  @nasa were complete (Top 30 = 30, All max 60 = 60). Instagram: `instagram_profile.fetch_with_session` keeps only
  the FIRST timeline GraphQL response (12 posts; the videos among them = the 9-10 cards) and the public route returns
  the same 12 - nothing scrolls. Facebook: `list_facebook` parses only the first screen of /videos/ (NASA: 21, also
  21 logged-out in a real browser: the rest needs a login).
- (3) New `app/services/profile_scrape.py` (Qt-free, Clipro @ ec6107c ported, no import from Clipro): `clean_url`
  (core/url_normalize), `profile_tab_url(platform, url)` (Instagram `/<user>/reels/` from any profile / tab form,
  Facebook `/<page>/reels/` with /videos|/reels|/posts|/about stripped, m./mbasic. -> www., `profile.php?id=N` ->
  `&sk=reels_tab`; TikTok `@user` without video / query; YouTube channel base), `is_single_video_url`, Instagram
  payload walk (`ig_walk`: shortcode -> views / likes / caption / is_video / thumbnail from graphql + /api/v1/ +
  embedded JSON), `FacebookEdgeStore` (aggregated_fb_shorts edges, for(;;) bodies, raw fallback), DOM link scans,
  `scroll_collect` (Clipro loop: wheel 3000 + scrollBy 1500, stop at the cap or after 8 rounds without new items AND
  4 without page growth, cancel, progress), `verify_session` (home page first, login form / no logged-in nav =
  expired), `has_session` (Instagram `sessionid`, Facebook `c_user` + `xs`), `open_browser` (installed Edge / Chrome
  via browser_runtime, headless, cookies in memory only), `run_instagram` / `run_facebook` (testable on a page
  object), `scrape_instagram` / `scrape_facebook`. Not ported: Clipro's per-reel caption pool / reel-page probe (the
  v1.51 stats pass fills missing counts).
- `app/services/online_videos.py`: `browser_scrape_enabled()` (off when CMP_OFFLINE_MEDIA=1, i.e. unit tests),
  `scroll_profile(platform, url, limit, cookies, cancel, progress)` -> OnlineVideos (kind "reel", Instagram photos
  dropped); `scrape_creator` uses it for Instagram / Facebook when a session is saved (cap = scan cap, max 500;
  `complete` from the scroll), else / on failure the old first-page routes; the reason is kept in the new
  `OnlineResult.note` (not cached) and logged on `cmp.online` (never cookies). TikTok scrapes
  `profile_tab_url("tiktok", url)`.
- Video Selection & Filters wiring re-checked: `filter_for_asset` -> default filter (Top N / Max videos / Min views /
  Min likes / Sort) and Resolution -> `downloader.build_ydl_opts` `format_sort res:N` (test added).
- Tests: new `tests/test_v165_profile_scrape.py` (18: URL formats, clean_url, single-video patterns, IG walk, FB edge
  store + ids, IG scroll past 12 / whole feed / login + limit pages / cancel + progress, FB scroll + edges, session
  pre-flight + verify, scrape_creator session route Top 30 = 30 sorted, All cap 500 + complete, blocked -> fallback +
  note, tests / no session -> old route, TikTok URL cleaned, Settings -> scrape + download wiring, footer without Play).
- Real checks on the dev PC 2026-12-19 (temp data dirs, deleted): Settings card saved -> real scrape: YouTube @NASA
  Top 30 most views = 30 sorted; All >=100K max 40 = 40 (56 listed); TikTok @nasa 30 / 40, same checks. Instagram /
  Facebook through the new route with the only sessions on this PC (Clipro's, Dec 4, read in memory, never printed):
  both EXPIRED -> `verify_session` caught it, Facebook fell back to 21 (first screen), Instagram reported the expired
  session. Logged-in scrolling itself was verified only with fake pages.
- PC test run 2026-12-19 (every module separately, offscreen, test_v130 / test_v131 skipped, temp runner deleted):
  65 modules, 840 tests, 838 pass, 2 fail = the known pre-existing test_v124 (reel fallback) + test_youtube_sync
  ("YouTube RSS" label). Re-checked by the next agent before the commit: YouTube @NASA (channel URL) Top 30 = 30.

## LAST CHANGE - v1.52.0 Scrape filter number fields are spin boxes (arrows + typing) (2026-12-19 PKT)
- Owner request (Urdu voice note + screenshot, 2026-12-19): the "Scrape filter" popover number fields must have up /
  down arrows and still take a typed number; then (same day) the same for Settings > Download "Video Selection &
  Filters".
- `app/widgets/scrape_filter_ui.py`: new `CountSpinBox(QSpinBox)` (low, high, step, empty): `validate` accepts
  "750", "10K", "1.5M", "2B" (`scrape_filter.parse_count`), an empty box and "∞"; `valueFromText` (empty = ``empty``:
  Top 30, others 0; clamped), `setText(text)` kept for old callers / tests (= setValue(parse)), `wheelEvent` only
  with focus (StrongFocus) so scrolling a page never changes a filter, accelerated arrows, CorrectToNearestValue.
  `spin_arrow_style(*objectNames)` = chevron-up / -down PNGs (code-drawn, saved once to the temp folder as
  `cmp_scrape_spin_up.png` / `_down.png`, like bulk_import's arrows) -> `::up-arrow` / `::down-arrow` rules set on
  the form / card. `ScrapeFilterForm`: Top videos (`ScrapeTopField`, 1-9999, step 5, 72 px), Max videos (0-9999,
  step 5, special value "∞" = no limit), Min views (0-2,000,000,000, step 1,000), Min likes (0-2,000,000,000, step
  100), fields 84 -> 112 px, popover `WIDTH` 392 -> 432. `valueChanged` drives `changed` (Top's arrows / typing also
  switch to Top mode as before); `set_filter` sets values with signals blocked (as the old setText did);
  `filter()` calls `interpretText()` then reads `value()`. Same ScrapeFilter semantics / stored values.
- `app/widgets/download_settings_ui.py` `VideoSelectionCard`: Top videos field (`DlModeField`, 84 px) and Max videos /
  Min views / Min likes (`DlSpin`, min width 96 so the 2-billion maximum never stops the one-column reflow) are
  CountSpinBoxes with the same ranges / steps / "∞"; save / reload unchanged.
- `app/styles/theme.qss`: `QSpinBox#ScrapeField` / `#ScrapeTopField` / `#DlSpin` / `#DlModeField` (were QLineEdit
  rules), up / down buttons (grey #EEF0E6, lime #D4F94E hover, #C2E63F pressed, divider left), disabled look.
- Tests: new `tests/test_v164_filter_spinboxes.py` (7: typed counts incl. K / M, letters refused, empty -> 30 / 0,
  clamp, arrows step, wheel ignored without focus, popover widgets + steps + "∞", arrows / typing reach `filter()`,
  set_filter silent + round trip, Apply + Save as default round trip, Settings card spin boxes + Save changes +
  one-column reflow at 1000 px).
- PC run 2026-12-19: every module separately (offscreen; test_v130 / test_v131 skipped; temp runner, deleted):
  64 modules, 822 tests, all OK except the 2 known fails (test_v124 reel fallback, test_youtube_sync "YouTube RSS").
- Verified offscreen (screenshots, deleted): popover 432 x 337 with arrows on all four fields, "∞" in Max videos,
  1,500,000,000 fits; Settings card arrows on Top / Max / Min views / Min likes. Not checked: the owner's real screen.

## LAST CHANGE - v1.51.0 Online mix stats pass: views + likes per video, live on the cards (2026-12-19 PKT)
- Owner-approved (chat 2026-12-19). Closes BACKLOG P2 "Online mix: YouTube Shorts flat-playlist entries have no view /
  like counts". Cause: listings use yt-dlp `extract_flat` (YouTube flat = rounded views, Shorts none, never likes).
- `app/services/online_videos.py`: `OnlineVideo` gained `comments` (int | None) + `stats_at` (time read, 0 = never) and
  the property `needs_stats` (url, not read yet, views or likes missing). New `video_counts(platform, url, ydl_class,
  cookies, cancel)` = the old `tiktok_video_counts` body generalised: extract_flat False, ignoreerrors False,
  `ignore_no_formats_error`, `extract_info(..., process=False)` (no format selection), platform options (TikTok
  impersonation, YouTube `youtube_options()` WITHOUT the listing's `player_client web,tv` - that raises
  UnboundLocalError `new_player_ytcfg` for single videos in yt-dlp 2026.12.06, FB / IG desktop headers), saved cookies
  in yt-dlp's in-memory jar, `cancel_event` on the exe backend (Stop kills the process). Raises on failure.
  `fetch_video_stats(video, cancel)` = counts without None; `tiktok_video_counts` now calls `video_counts` (same
  result shape, never raises). `scrape_creator` saves with `reset_stats=full or force`.
- `app/services/ytdlp_exe.py` `opts_to_args`: `ignore_no_formats_error` -> `--ignore-no-formats-error`.
- `app/storage/online_store.py`: `online_items.comments` + `stats_at` (SCHEMA_VERSION 2; old files get them with
  ALTER TABLE in `__init__`), `load` reads them, `save(key, videos, complete, full, reset_stats=False)` carries filled
  counts (views / likes / comments / stats_at) to videos listed again (a later quick scrape keeps exact counts;
  Full scrape / Refresh online = reset -> read again), `update_stats(video_key, views, likes, comments)` (COALESCE,
  every target listing that video).
- `app/services/online_queue.py` `OnlineVideosController`: stats pass. `_done` (not stopped results) and the disk-cache
  path of `request` call `queue_stats(key)` (shown videos with `needs_stats`, not running / tried this session).
  Own `stats_pool` (`stats_parallel` = `download_settings.parallel_downloads()`, fallback `STATS_PARALLEL` 3),
  `_pump_stats` picks `stats_priority()` keys first (page = online cards on the current page), `_StatsTask` (worker):
  `stats_pacer` = `download_robust.Pacer()` (TikTok 1.5-2.5 s / Instagram 0.8-1.4 s, cancel-aware wait), fetch,
  `online_store().update_stats` in the worker, signal `filled` -> `_stats_filled` (GUI thread) sets the counts on the
  in-memory result, re-applies the scrape filter when it filters / sorts by views (`flt.passes` / `flt.sorted`: a
  filled count below Min views / Min likes drops the card, unknown counts stay as before), re-saves the JSON cache,
  emits `statsChanged(handle_key)`; `statsChanged("")` when the pass ends / is stopped. Errors: logged on logger
  `cmp.online` ("stats skipped for youtube:<id>: <friendly_error>", no cookies), marked tried (not retried this
  session). `stop()` also calls `stop_stats()` (queue cleared, cancel event set and replaced), `shutdown()` stops +
  waits the stats pool. `stats_enabled` = enabled and (real fetcher or a test `stats_fetcher`): old tests with a fake
  `fetcher` never start network stats. Full scrape / Refresh forget the creator's tried keys. `stats_pending()`,
  `wait_stats(ms)` (tests), `stats_count`, `stats_store` (tests switch the DB write off).
- `app/pages/videos.py`: `statsChanged` -> `_online_stats_changed` (key: `_rebuild_online` + debounced
  `_schedule_refresh` = grid cards + List View; "": strip only), `stats_priority = _visible_online_keys`, strip text
  adds " · updating stats…" while `stats_pending()` (no new widgets / styles).
- Tests: new `tests/test_v163_mix_stats.py` (15: fetch options / process=False / errors, needs_stats, exe flag, store
  keep + reset + old-DB migration, scrape_creator refresh resets, controller fill + signals, skip filled / known, Stop,
  errors logged + skipped, filter uses filled counts, visible first, stats off for old fake fetchers, page grid card +
  List View update live + strip text, Stop button stops the pass). Temp dirs removed in cleanup.
- PC run 2026-12-19: every module separately (temp CMP_DATA_DIR, offscreen; test_v130 / test_v131
  skipped; temp runner, deleted): 63 modules, 815 tests, all OK except the 2 known fails (test_v124 reel fallback,
  test_youtube_sync "YouTube RSS" label).
- Real check on the PC (temp CMP_DATA_DIR, deleted): @NASA Top 4 -> listed 2 s (views rounded / one None, likes None),
  stats pass 13 s -> exact views + likes on all 4 (e.g. 1,762,714 views / 24,062 likes), same values in
  online_scrape.db; comments came back None for YouTube with process=False. Library backend (no exe in the temp dir).
- Not checked: the real screen (owner after SYNC_FROM_GITHUB.bat), TikTok / Instagram / Facebook stats on real profiles.

## LAST CHANGE - v1.50.0 Performance opens as a full page inside My Assets with Back (2026-12-19 PKT)
- Owner-approved mockup B (`docs/mockups/v1.50_performance_page_B.png`). Recent Performance "Details ›" / chart click
  no longer opens the floating frameless `PerformanceDialog`.
- `app/widgets/asset_performance.py`: `PerformancePage(QWidget)` (objectName `PerformancePage`) replaces the dialog
  class; `PerformanceDialog = PerformancePage` alias kept for old imports. Signals `openVideoRequested(url)`,
  `syncRequested`, new `backRequested` (Back button `back_button` / Esc in `keyPressEvent`, also from a focused child).
  Top row: `back_button` ("← Back", `PerfBackButton`) + `breadcrumb` (`ElidedLabel#PerfBreadcrumb`, text in
  `breadcrumb_text` = "My Assets › <asset> › Performance", full text as tooltip). Header (logo, `title`, `subtitle`,
  `range_combo`), 4 KPI cards (`kpi`), charts (`area`, `upload_chart`, now follow the page UI scale), Videos table
  (`rows`, `headers`; the card stretches to fill the page), footer card (`last_sync`, `sync_button`, `export_button`).
  X close button, `_fit_parent`, modal / window flags removed. Content (KPIs, ranges, table, CSV) unchanged.
- `app/pages/assets.py`: new `view_stack` (QStackedWidget `AssetsViewStack`) = `browse_view` (`AssetsBrowseView`,
  holds the old root row: `center_stack` grid / asset browser + `details_scroll`) + the PerformancePage while open,
  so the page hides the grid AND the Details panel without touching them (selection, Details, grid scroll kept).
  `open_performance(identifier)` -> page (None when nothing synced), `close_performance()` = Back (shows
  `browse_view`, deletes the page), `_drop_performance_page()`, `performance_open` property, `performance_page`
  attribute with `performance_dialog` property alias (getter / setter). Open video -> page closes, in-app browser
  (`center_stack` -> `asset_browser`) as before; Sync Now refreshes the open page (`_refresh_performance_dialog`).
- `app/styles/theme.qss` (block "Asset Details > Recent Performance card + Performance window"): `QDialog#PerformanceDialog`
  and `PerfCloseButton` rules removed; new `QWidget#PerformancePage`, `QPushButton#PerfBackButton`, `QLabel#PerfBreadcrumb`;
  header transparent, scroll / host `#F7F6F0`, footer = white rounded card.
- Tests: new `tests/test_v162_performance_page.py` (8: page not dialog / no new window, breadcrumb + header, Back
  restores grid + selection + Details + scroll, Esc (page + child), reopen replaces page + Open stays in app, Sync Now,
  min size fits 900 px, qss names). Updated `tests/test_v147_asset_performance.py` (PerformancePage, not a window,
  Back instead of X).
- PC run 2026-12-19 (every module separately, temp CMP_DATA_DIR, offscreen; test_v130 / test_v131 skipped; the old
  runner `C:\Users\Public\cmp_runtests.py` no longer exists, a temp copy of the same runner was used and deleted):
  62 modules, 800 tests, all OK except the 2 known fails (test_v124 reel fallback, test_youtube_sync "YouTube RSS" label).
- Verified offscreen screenshot at 1180 px (matches mockup B) and Back -> grid + Details; shots were deleted.
- Not checked: the real screen (owner to look after SYNC_FROM_GITHUB.bat).

## LAST CHANGE - v1.49.1 External API key = real BACKUP for DeepSeek in the caption pipeline (2026-12-18 PKT)
- Owner-approved. `app/services/captions.py`: step 2 now has a backup. When DeepSeek **fails** (no DeepSeek key,
  `CaptionAIError` = HTTP error incl. 402 no balance / 401 / 5xx, network error / timeout, or any exception) and the
  External API key is saved, the SAME rewrite (`_deepseek_step`: strict fit, one retry with the error, CTA strip,
  language check) runs through `call_external(settings, system, user, used)` before Gemini. Route gets `2b`
  ("1>2>2b>3"), `CaptionResult.layer = "external"`. DeepSeek "UNCLEAR" / unusable answer is NOT a failure (straight
  to Gemini, as before). DeepSeek step switched off = no External either. The Gemini wrong-format repair
  (`_repair_with_deepseek(..., ai, external)`) also falls back to the External API.
- `call_external` routing (no plugin, no SDK, urllib): `captions/external_base_url` set (settings.ini only, no UI) ->
  that OpenAI-compatible `/chat/completions` with `captions/external_model`; key `sk-or-...` -> OpenRouter
  (`OPENROUTER_URL`, model `OPENROUTER_MODEL` = `deepseek/deepseek-chat` unless `external_model`); any other key ->
  DeepSeek's endpoint with the DeepSeek model (a 2nd DeepSeek key), then OpenRouter on 401/403 only (same order as
  `api_balance.fetch_balance(..., "auto")`).
- Provider recorded: `CaptionResult.note` (-> `JobResult.caption_note`) now starts with "caption by DeepSeek" /
  "caption by External API (OpenRouter|DeepSeek|OpenAI-compatible)" / "caption by Gemini" / "caption by Local AI",
  followed by the earlier failures ("DeepSeek failed: HTTP 402 (insufficient balance)"); plus one INFO line on logger
  `cmp.captions`. Keys never in notes, errors or logs.
- What "External API" is in Clipro (read-only D:\clipro_v1.3_final): the "Random API" row (`ai/random_api_key`),
  "UI only, pipeline does not use it". Its Test goes through the optional plugin `plugins/ext_helper.py` = **2Captcha**
  (reCAPTCHA solver for the Gemini browser login, api.2captcha.com) when present, else the DeepSeek / OpenRouter
  balance check. A 2Captcha key cannot write captions: with one saved, the backup simply fails ("External API failed:
  HTTP 401 ...") and Gemini runs as before. CMP's External row was already DeepSeek / OpenRouter (balance "auto").
- Settings: `CaptionSettings.external_base_url / external_model` (+ `caption_value` / `set_caption_value` keys);
  `ready_state()` / `ai_ready` count the External key as a step-2 key (no "Add DeepSeek key" warning when it is saved).
- Caption card: step 2 sub line shows the backup subtly when the External key is saved ("≈Rs 0.04 · backup: External
  API"; narrow step -> "≈Rs 0.04 · + External" / "+ External", full text in the step tooltip); External key field
  tooltip says it is the step-2 backup; saving it refreshes the pill + sub line (`StepBox.set_backup`, `_fit_sub`).
- Tests: `tests/test_v161_v1491.py` (15: fake callers + fake urlopen; DeepSeek fail -> External ok, both fail ->
  Gemini -> Local AI, UNCLEAR not a failure, no key, routing sk-or / auto 401 / custom base URL, timeout, repair,
  settings + Ready, card sub line). Sandbox screenshots `/workspace/work/cmp1491/shots/`.
- Not checked (needs the owner's keys): a real DeepSeek failure + real OpenRouter / 2nd DeepSeek key answer.

## LAST CHANGE - v1.49.0 Settings > Download redesign (mock_1) + Clipro caption pipeline / Caption card (2026-12-18 PKT)
- Owner-approved mockup `C:\Users\Public\cmp_v149_mockups\mock_1.png` (sandbox `/workspace/work/mock_v149/mock_1.png`);
  the Captions card follows the owner's screenshot of Clipro's Caption card instead of the mockup's simpler one.
- **Download tab** (`app/widgets/download_settings_ui.py`): `DownloadTabPanel` = `VideoSelectionCard` (`filter_card`,
  also `page.scrape_filter_card`; Top N | All `ModeOption`s, Max videos (enabled with All only, "after filtering"),
  Min views, Min likes, Resolution combo, Sort `Segment`), `DownloadsSettingsCard` (master folder + Browse, Folder
  structure combo + path hint, `ParallelControl` 1-8 default 3) and `CaptionCard` (`captions_card`), "Save changes"
  (`panel.save_button`, saves the filter; everything else saves at once). Two columns when design width >= 1100
  (left: cards 1 + 2, right: Caption + Save), else one column. Cards: `QFrame#DlCard` + `icon_tile` (QLabel#DlIconTile,
  black line icons; new icons thumbs-up / hd / sort / sitemap / wallet / flask / log-out / bot / cpu / ruler / message /
  type). All styling in theme.qss block "v1.49.0" (`Dl*`, `Cap*`).
- **Removed** (owner): Max views + Type (Shorts / Videos / Both) everywhere - `ScrapeFilter` has no `max_views` /
  `kind` fields any more (`kind` is a read-only "both" property, `kind_ok` always True, `full_scan_of` = FULL_SCRAPE);
  `from_dict` ignores the old saved keys; the Video Manager popover form (`scrape_filter_ui.ScrapeFilterForm`) has
  no Max views / Type row. The yt-dlp engine card (background self-update in main.py unchanged, logged) and the
  Per-asset override card (`scrape_filter.per_asset_enabled()` now always True) are gone from the UI;
  `scrape_settings_ui.ScrapeDefaultsCard` / `PerAssetOverrideCard` remain as unused helpers.
- **Resolution** (`download_settings.resolution()`, `downloads/resolution` best | 1080 | 720, default 1080):
  `downloader.build_ydl_opts(..., resolution=None)` puts `res:N` first in `format_sort` (exe: `-S res:N,...`).
  **Folder structure** (`downloads/structure` asset_creator | creator | asset): `download_paths.creator_folder(master,
  asset, handle, structure)`; `VideosPage.enqueue_downloads` passes `download_settings.folder_structure()`.
- **Caption pipeline** (`app/services/captions.py` `make_caption(raw, settings, ai=, video=, cancel=, gemini=, local=)`),
  ported from Clipro `modules/caption_layers.run_pipeline` (read-only clones E: and D:\clipro_v1.3_final):
  1 Original (`caption_rules.layer1_rule_based`) -> 2 DeepSeek (`call_deepseek`, `DEEPSEEK_URL`, thinking off, strict
  fit, one retry with the error, CTA / question strip, language-mismatch check) -> 3 Gemini (`gemini_caption.caption_video`,
  only when the downloaded file exists; empty / CTA-only captions skip DeepSeek; wrong format -> DeepSeek repair;
  `gemini_retries` extra tries; LoginRequired stops Gemini) -> 4 Local AI (`local_ai.caption_raw`, 2 tries) ->
  fallback = cleaned original (`source="original"`, notes like "DeepSeek: no API key · Gemini: not logged in").
  `CaptionResult` gained `layer` (original / deepseek / gemini / local_ai) and `route` ("1>2>3"). `download_queue.run_job`
  passes `video=result.path, cancel=` to caption functions that accept `video` (old 2-argument fakes still work).
- **Settings** (`app/services/download_settings.py`): `CaptionSettings` (+ `original_on / deepseek_on / gemini_on /
  local_ai_on`, `deepseek_key`, `deepseek_model`, `external_key`, `gemini_wait / quality / retries`, `local_ai_dir`,
  `effective_deepseek_key`, `ready_state()`), `step_enabled / set_step_enabled` (`captions/step_<step>`; defaults
  on, on, on, off), `caption_value / set_caption_value` (Advanced), `secret / save_secret` ("deepseek" / "external",
  DPAPI on Windows, memory elsewhere; never logged). Migration: a v1.44 `captions/api_key` with provider DeepSeek is
  read as the DeepSeek key. The v1.44 Gemini-API rewrite is no longer used (Gemini = web).
- **Gemini** (`app/services/gemini_caption.py`): uses CMP's existing Gemini Web Chat profile (`gemini_web`:
  Chrome, `<data dir>\gemini_chrome_profile`, headless Playwright, `_lock` = one at a time). Upload copy via ffmpeg
  (360/480/720p, original when no ffmpeg), Clipro SEL / upload_file / CAPTION_START_<id> markers / wait_reply /
  error texts. Skipped without a browser start while `gemini_config.web_signed_in()` is False. `check_account()`
  reads name / e-mail from the account button + saves its picture to `<data dir>\gemini_account_avatar.png`;
  `logout()` deletes the profile. Not ported: Clipro's CDP browser, focus guard, crash-recovery watchdogs.
- **Local AI** (`app/services/local_ai.py`, from D:\clipro_v1.3_final core/local_ai.py + local_caption.py): GPU check
  (nvidia-smi, display-driver registry), tiers 8/12/16/24 GB, `status(folder)` -> Installed / Not installed / Not
  supported / Runtime missing, llama-server caption from 12 ffmpeg frames. NOT ported: model / CUDA downloads,
  Whisper speech, YAMNet. Models folder = setting `captions/local_ai_dir` (Local AI ▾ > Browse), default
  `<data dir>\local_ai_models`; llama-server.exe looked up in `<models>\runtime\cuda`, `<data dir>\tools\llama`,
  `<models>\..\bin\llama`. Nothing is written into the models folder (log: `<data dir>\logs\llama_server.log`).
- **Caption card** (`app/widgets/caption_card_ui.py` `CaptionCard`): header buttons Open Gemini (`gemini_web.open_login_window`),
  Advanced ▾ (`AdvancedDropdown`, Qt.Popup, auto-saved), Local AI ▾ (`LocalAIDropdown`, status on a thread, dot on
  the button); `ready_pill`; `steps` {original, deepseek, gemini, local_ai} -> `StepBox` with `SmallToggle` (2 x 2 when
  the card is < 790 design px); `deepseek_field` / `external_field` = `KeyField` (saved on editingFinished / Test,
  eye toggle, Test = `api_balance.test_deepseek_key` / balance, balance button = `api_balance.fetch_balance`, all on
  threads; first show fetches the balance only when a key exists); Gemini row `account_box` (avatar, name, e-mail,
  Connected, Refresh = `gemini_caption.check_account`, Logout) or `signed_out` (Not logged in + Login + Refresh).
  External API is Test + balance only, like Clipro (the pipeline does not use it - owner to decide). [v1.49.1: now the DeepSeek backup]
- `app/services/api_balance.py`: Clipro core/api_balance.py + test_deepseek_key on urllib (DeepSeek /user/balance,
  /models; OpenRouter /api/v1/credits; auto = DeepSeek then OpenRouter; keys never in errors).
- Real checks 2026-12-18 (PC, temp CMP_DATA_DIR, `C:\Users\Public\cmp_v149_work\real149.py`, `login149.py`): defaults
  steps on/on/on/off, Ready pill "Add DeepSeek key", resolution 1080, structure asset_creator; clean caption ->
  rules (0.01 s); messy caption -> cleaned original "DeepSeek: no API key · Gemini: no video file"; real YouTube
  download jNQXAC9IVRw 629,172 bytes in 5.9 s -> the pipeline got the file, caption "Me at the zoo" (original,
  "DeepSeek: no API key · Gemini: not logged in", no browser started), sidecar written; Local AI on this PC:
  "Not installed" (AMD Radeon RX 580 2048SP · 8 GB -> Qwen3-VL 8B (Q4)); Gemini account check on the temp profile
  (headless) -> not signed in in 3.2 s. The visible login window: Chrome starts on CMP's profile but exits at once
  from the agent's non-interactive session (only Crashpad written) - owner to click Login on the real screen.
  Not checked (needs the owner's keys / login): DeepSeek rewrite + balance, External API balance, Gemini video
  caption, Local AI caption.
- Tests: new `tests/test_v160_v149.py` (21); updated `test_v157` (no Max views / Type, old keys ignored, per-asset
  always on), `test_v159` (no engine / override cards). PC run 2026-12-18 (runner `C:\Users\Public\cmp_runtests.py`,
  every module separately, temp CMP_DATA_DIR, offscreen; test_v130 / test_v131 skipped): 60 modules, 777 tests, all
  OK except the 2 known fails (test_v124 reel fallback, test_youtube_sync "YouTube RSS" label).
- Shots: `C:\Users\Public\cmp_v149_shots\` (sandbox `/workspace/work/shots_v149/`): settings_download_wide,
  settings_download_narrow, captions_card, captions_card_advanced_open, advanced_dropdown, local_ai_dropdown.

## LAST CHANGE - v1.48.1 yt-dlp.exe engine + Download tab merge + card volume + 100 / page + footer Play + List View download states (mock_7) + Dashboard real photos (2026-12-18 PKT)
- **Settings > Download** (`app/widgets/download_settings_ui.py` `DownloadTabPanel`, `app/pages/settings.py`): the v1.47
  "Scraping" tab is REMOVED (`ACTIVE_TABS = ("Platform Accounts", "Download")`; `show_settings_tab("Scraping")` opens
  Download). Download tab = two columns on a wide window (left: Downloads, yt-dlp engine, Per-asset override; right:
  Default scrape filter + Save changes), AI & Captions full width below; one column < 1100 design px. ONE parallel
  downloads control (`scrape_settings_ui.ParallelControl` slider 1-8 + number box, default 3) inside the Downloads
  card (the old combo is gone). The "Cookies status" card is REMOVED (cookies stay in Platform Accounts;
  `cookie_state()` helper kept). Cards: `ScrapeDefaultsCard`, `PerAssetOverrideCard` (`scrape_settings_ui.py`),
  `YtDlpEngineCard` (version + state pill + "Update now", background thread). Page attrs: `download_panel`,
  `downloads_card`, `captions_card`, `engine_card`, `scrape_filter_card`, `override_card`.
- **yt-dlp.exe engine** (`app/services/ytdlp_exe.py`, studied from the read-only Clipro clone: `core/config.py`
  bin\yt-dlp.exe, `tools/bin_fetch.py` pinned SHA-256 + `--version` check; Clipro's runtime self-update is disabled,
  CMP's is new): exe at `<data dir>\tools\yt-dlp.exe`; `start_background_update()` is called from `main.py` right after
  the "Checking data…" splash step on a daemon thread (never blocks; `CMP_NO_YTDLP_UPDATE=1` turns it off): missing ->
  install latest GitHub release, older -> download next to it, verify against the release's `SHA2-256SUMS` + "MZ" +
  `--version`, then `os.replace` (retries while a run holds the file; no swap while an exe process is active).
  Failures silent, logged to `<data dir>\logs\ytdlp.log`. `youtube_dl_class()` = `ExeYoutubeDL` when the exe works,
  else the `yt_dlp` library (fallback; `CMP_YTDLP_BACKEND=library` forces it). `ExeYoutubeDL` implements the
  YoutubeDL subset CMP uses, so `downloader.download_video` / `online_videos` (YouTube + TikTok listings, TikTok count
  lookups, FB public caption) kept their code: options -> flags (`opts_to_args`), downloads parse
  `--newline --progress --progress-template "download:CMPP …"` into the same progress hooks (card rings unchanged) and
  read the final info from `--print after_move:CMPJ %()j`; listings run `-j` (+ `--flat-playlist`, `--lazy-playlist`,
  `-I :N`) and stream line by line (`process=False` = lazy generator, process killed when the scan stops). TikTok:
  `downloader.impersonate_value()` -> `--impersonate chrome` only when the exe lists the chrome target. Cookies
  (Platform Accounts) go to a Netscape file in a private temp folder for that run only and are deleted right after
  (never logged). Cancel: `ydl.cancel_event` stops the exe even during extraction; on Windows the whole process tree is
  killed (`taskkill /T /F` - the one-file exe has a child process). `video_media.resolve_stream` (inline preview)
  still uses the library.
- **Grid card volume** (`reels_grid.ReelVolumePopup`, `ReelMiniBar.volume_popup`): hover or press on the mini bar's
  volume icon opens a small vertical slider (0-100) above it (child of the card thumbnail, hides 450 ms after the
  mouse leaves); click still toggles mute; slider 0 = muted, unmute from 0 -> 50; last volume kept for the session in
  `reels_grid._session_volume` (all cards / grids; default 80). `ReelInlinePlayer.volume` / `set_volume`.
- **Video Manager page size**: `VIDEO_PAGE_SIZES = (25, 50, 100, 200, 500)`, `VIDEO_DEFAULT_PAGE_SIZE = 100` (Grid and
  List share it).
- **Card footer Play**: connected to `pressed` (`ReelCard._footer_play`) - starts playback in the card on the press
  itself, NoFocus buttons. The original bug could NOT be reproduced offscreen (synthetic window-level clicks always
  played); a real-mouse check on the owner's screen was not possible from the agent (window not in front). Owner:
  please confirm after SYNC.
- **List View download states** (owner mockup mock_7; `app/widgets/list_download.py` `ListDownloadCell`,
  `video_thumbs.ThumbnailCell.set_download_state`, `VideoTable.refresh_download_state`): Download Status cell = thin
  lime bar + "Downloading 42%" / "Queued" chip (clock) / lime "✓ Downloaded" pill / red "Failed · Retry" (Retry button)
  / plain status pill; row thumbnail = small lime ring + "42%" tag, dim ring when queued, lime check badge when
  downloaded, red ring + retry arrow when failed; failed rows light red (`failedRow` property, theme.qss). Click on
  the bar / text / Queued chip / thumbnail of an active row -> the same "Cancel download" menu as the card ring
  (`VideoTable.cancelRequested` -> `VideosPage.cancel_download`); Retry / failed thumbnail -> download again. State
  source: `VideosPage.download_state_for(id)` -> (state, %, note, status) (queue first). Download Status column 140
  design px. Each row's download button (`VideoRowDownload`) queues that single video. Header master box ticks /
  unticks every row on the current page IN PLACE (`set_page_checked`, no table rebuild); Download Selected (bulk bar)
  and Download All work from the List View (tested).
- **"All Creators" dropdown lists EVERY creator** (bug, owner screenshot: only the 2 creators with videos were listed):
  `VideosPage._creator_usernames()` = the videos' handles first (their spelling matches the videos), then every
  saved creator from the Creators tab (DB) without a video yet, A-Z (deduped by `handle_key`); real photos via
  `creator_photo` (initials otherwise), searchable and numbered as before. With no asset picked each row shows its
  video count on the right (`_all_creator_counts`, 0 = muted grey; `creator_filter` paints counts whenever
  `button.counts` is set). The asset scope is unchanged.
- **Dashboard real images** (`app/widgets/creators.py` `creator_photo_source` / `creator_initials`,
  `avatar.Avatar(initials=)`, `app/widgets/videos.py` `thumb_pixmap` + `thumbnail_provider`): Recent Creators cards
  and Top Performing Creators rows draw the creator's saved `photo_path` (the Creators tab source, usually
  `<data dir>\creator_photos\`), else initials on a light lime circle (+ platform badge on the cards; demo mode keeps
  the sample faces); Recent Videos thumbnails come from Video Manager's thumbnail provider (local file / saved
  thumbnail / platform), neutral grey tile while loading. Recent Creators / Top creators **Videos / Pending** are
  now counted from the library (`dashboard_data.build_dashboard_data`: Pending = not downloaded) - the saved creator
  counters were never updated (always 0).
- Real checks 2026-12-18 (PC, temp CMP_DATA_DIR, owner data untouched; `C:\Users\Public\cmp_v1481_real.py`,
  `cmp_v1481_cancel.py`): install when missing -> yt-dlp 2026.12.12 (30 s, 23.7 MB), impersonate chrome available;
  downgrade to 2026.12.06 then check -> updated to 2026.12.12 (16 s); again -> current; background start returns in
  0.000 s. YouTube `jNQXAC9IVRw` via the exe -> ok 8.6 s, 629,172 bytes, 10 progress ticks 0 -> 100, caption read.
  Cancel at 1.5 s / 6 s (extraction phase) -> "cancelled" 3.0 s / 7.6 s total, 0 leftover yt-dlp.exe processes.
  TikTok @nasa Top 10 via the exe -> 10 videos with views in 11.7 s; YouTube @NASA Top 30 -> 30 in 4.1 s.
- Tests: new `tests/test_v159_v1481.py` (17 tests); updated `test_v135` (pager mechanics patched to 10 / page),
  `test_v132` / `test_v152` / `test_v154` (page size), `test_v157` (Download tab instead of Scraping), `test_v158`
  (List View cell text).
- Shots: `C:\Users\Public\cmp_v1481_shots\` (sandbox `/workspace/work/shots_v1481/`): settings_download_tab(_narrow),
  grid_card_volume_slider, grid_page_volume, page_size_100_menu, list_view_download_states, dashboard_real_photos,
  all_creators_dropdown.

## LAST CHANGE - v1.48.0 Card download progress (ring / Queued / Downloaded / Failed + Retry, per-download Cancel) + Clipro download robustness (2026-12-18 PKT)
- Owner approved mockup `C:\Users\Public\cmp_v147_mockups\mock_6.png` (sandbox copy `/workspace/work/mock_v147/mock_6.png`).
  No side panel (mock_4 stays rejected). List View got only a simple live text (a List View mockup is being made
  separately - do not design beyond that).
- **Grid card states** (`app/widgets/reels_grid.py`), driven by the existing v1.44 queue (Download / Download Selected /
  Download All / online cards' Download to library): `ReelCard.download_state` = `downloading` (lime `#D4F94E` arc
  ring around the Play circle on a dim track + big "42%" under it; a retry / offline note replaces the % text),
  `queued` (dim full ring + dark "Queued" chip with clock top-left under the platform tab), `downloaded` (lime check
  badge top-right under the Reels icon + lime "Downloaded" chip above the stats), `failed` (red ring, retry arrow in
  the circle, "Retry" under it, red card outline). Painted in `ReelThumbnail._paint_download` (ring geometry
  `ring_rect()` = Play circle + `RING_GAP` 7 px, width 5); chips / badge / outline are widgets styled ONLY in
  theme.qss block "v1.48.0" (`ReelQueuedChip`, `ReelDoneBadge`, `ReelDownloadedChip`, `ReelFailedOutline`,
  `ReelCancelMenu`). The thin v1.44 bottom progress bar is kept as an object but stays hidden (the ring replaced it).
  Footer pill: "Downloading" / "Queued" while in the queue (was "42%"). Online (not-in-library) cards never show
  Downloaded / Failed.
- **Clicks**: ring (+ the text under it) of a queued / downloading card -> `ReelCard.show_cancel_menu()` (QMenu
  "Downloading 42%" / "Queued" header + "Cancel download", opens right of the ring, `cancel_menu_anchor()`) ->
  `cancelRequested` -> `ReelsGridView.cancelRequested` -> `VideosPage.cancel_download(id)` (toast "Download
  cancelled."; the video goes back to Pending, as before for cancels). Failed ring / "Retry" -> `downloadRequested`
  (= `download_video`, Failed = retry). Clicks elsewhere still play inline.
- **Per-download cancel** (`app/services/download_queue.py`): each job has its own `threading.Event`;
  `DownloadQueue.cancel(id)` - a queued job is taken out of the pool (`QThreadPool.tryTake`) and finishes as
  "cancelled" at once; a running one stops at its next progress tick / retry pause (yt-dlp's extraction phase before
  the first progress tick cannot be interrupted). New: `is_queued`, `notes`, signal `jobStatus(id, text)`,
  `pacer`. `shutdown` sets every job's event. `run_job(..., pacer=, status=, robust=True)`.
- **Clipro download robustness** (`app/services/download_robust.py`, ported from the read-only clone
  `E:\ToolProjects\Downloading Tester - Creator Manager Pro\clipro` core/net_recovery.py, workers/download_worker.py,
  workers/bulk_download_worker.py): network-error word list; up to **3 attempts** on a network error with a 3 s
  cancel-aware pause (note "Network error · retry 1/2"); an **offline** failure (network error + TCP probe to
  google / 1.1.1.1 / msftconnecttest fails) waits for the internet (poll 3 s, try anyway after 60 s, note "Waiting
  for internet") and does NOT count as an attempt; **pacing** of video starts across all workers: TikTok 1.5-2.5 s,
  Instagram 0.8-1.4 s (+ TikTok cool-down after each finish); **skip already downloaded**: `<prefix>_<video id>.<ext>`
  already in the target folder -> reused without a request (`DownloadResult.already`), its `.txt` caption sidecar is
  kept (no caption pipeline overwrite). `DownloadResult` gained `raw_error` (yt-dlp text, never shown) and
  `already`. Not ported (BACKLOG): aria2c, FB "no formats" retry, FB H.264, cookie-pool rotation.
- Parallel downloads = Settings value (1-8, default 3, v1.47) - `enqueue_downloads` re-reads it each time.
- **List View**: Download Status column shows "42%" / "Queued" / "Retrying" while in the queue
  (`VideoTable.download_text_for` = `VideosPage.download_live_text`, `VideoTable.set_download_text`).
- demo_mode respected (no sample data added); styling only in theme.qss.
- Real download check 2026-12-18 (PC, `C:\Users\Public\cmp_v148_realdl.py`, temp CMP_DATA_DIR + temp folder, owner
  data dir untouched): YouTube `jNQXAC9IVRw` (19 s) through `DownloadQueue` -> ok in 6.7 s, `yt_jNQXAC9IVRw.mp4`
  629,172 bytes, 10 progress ticks 0 -> 100, caption sidecar written; same job again -> skipped as already downloaded
  in 0.10 s (same file, sidecar kept); a long video (`aqz-KE-bpKQ`) cancelled right after start -> "cancelled" in 5.8 s.
- Tests: new `tests/test_v158_card_download_state.py` (14: network words, 3 attempts + pauses + notes, recover on 2nd,
  no retry on other errors, offline wait not counted, cancel in a retry pause, pacing slots TikTok / Instagram only,
  pacing wait + cool-down, video ids + skip existing + sidecar kept, queue cancel queued (immediate) + running,
  jobStatus + parallel setting, the 4 card states + Retry + online card, ring hit + Cancel menu, page cancel / fail ->
  Retry -> Downloaded / List View text). `test_v152_downloads.test_card_progress_and_selection` now checks the ring.
  Results 2026-12-18 (PC, offscreen, temp CMP_DATA_DIR per module, `C:\Users\Public\cmp_runtests.py`, log
  `C:\Users\Public\cmp_v148_tests.log`, every module except test_v131_linked_creators / test_v130_responsive):
  58 modules, 739 tests; 56 modules OK incl. test_v158_card_download_state 14/14, test_v152_downloads 16,
  test_v154_online_mix 18, test_v132_reels_grid 15, test_v157_scrape_quicklink 24, test_smoke 31. 2 failures, both
  PRE-EXISTING (same as v1.46.2 / v1.47.0): test_v124_video_media.test_failed_resolution_shows_message_and_reel_fallback
  and test_youtube_sync.test_sync_now_fills_recent_performance.
- Screenshots (offscreen, CMP_DEMO_DATA=1, temp data dir): `C:\Users\Public\cmp_v148_shots\` v148_0_grid_four_states,
  v148_1_downloading, v148_2_queued, v148_3_downloaded, v148_4_failed, v148_5_cancel_menu, v148_6_list_status (.png;
  script `C:\Users\Public\cmp_v148_shots.py`).
- Next (BACKLOG): List View design (mockup in progress), aria2c for big files, FB no-formats retry, IG / FB full
  scrape (v1.49 / v1.50), resume (v1.51).

## LAST CHANGE - v1.47.0 Online mix scrape filter + Clipro YouTube / TikTok scraping + dropdown scrape status + Settings > Scraping + Quick Link (2026-12-18 PKT)
- Owner approved this scope from mockups `C:\Users\Public\cmp_v147_mockups\mock_1/2/3/5.png` (mock_4 downloads queue
  side panel REJECTED - not built; card progress rings = separate mockup in progress). Plan:
  `C:\Users\Public\cmp_clipro_port_plan.md` (v1.47.0 row; IG / FB full scrape, download parity, resume = later rows).
- **Quick Link (mock_5)**: My Assets > Asset Details > Linked Creators: lime "Quick Link" next to "Manage"
  (`widgets/assets.py` `QuickLinkButton`, hover tooltip "Clipboard: instagram.com/x"). Click -> `AssetsPage.quick_link`
  -> `services/quick_link.py`: clipboard parsed with the Creators parser (`import_links.clipboard_entries` +
  `detect_link`; YouTube / TikTok / Instagram / Facebook profile URLs), creator added with the Add Creator save path
  (`import_queue.save_creator_values`: platform, @username, profile URL, source manual) unless
  `creator_store.find_duplicate` finds it, then linked through the normal `_change_links` path (cards, Asset Details,
  link event). Light toast `QuickLinkToast`: "Linked @handle · added to Creators" / "… · already in Creators" /
  "… is already linked"; invalid / empty clipboard -> red friendly toast. `AssetsPage.creatorAdded` -> MainWindow
  reloads Creators. Demo assets (CMP_DEMO_DATA=1) link in memory like the Manage dialog.
- **Scrape filter (mock_1)**: `services/scrape_filter.py` `ScrapeFilter(mode top|all, top_n=30, max_videos, min_views,
  max_views, min_likes, sort newest|views, kind shorts|videos|both)`. Clipro semantics (clone `E:\ToolProjects\
  Downloading Tester - Creator Manager Pro\clipro` @ ec6107c): Top N = first N in profile order (not most viewed);
  All = whole profile (cap 9999), Max videos = first N (no filter) / first N MATCHING (with a filter, "match cap");
  a count filter drops a video only when the count is known (YouTube flat has no likes -> Min likes never drops).
  CMP extras the owner approved in the mockup: Max views (known-only), Sort Most views (sorts the kept rows; Top N
  sorts those N), Type (YouTube tabs; other platforms ignore it). Settings keys: `scrape/default_filter` (JSON),
  `scrape/per_asset` (default on), `scrape/asset_filters` (JSON by asset name). `filter_for_asset`: asset filter >
  default. Online mix strip: chip "Scrape: Top 30 ▾" (`widgets/scrape_filter_ui.py` `ScrapeFilterChip` /
  `ScrapeFilterPopover` / `ScrapeFilterForm`) -> Apply (= the asset's own filter when the per-asset override is on,
  else this session only) / Save as default (global; drops the asset's own). The strip now stays visible whenever an
  asset's online mix is on (so the chip is reachable); its text gains "N found · N matched" while scraping.
- **Clipro scraping ported** into `services/online_videos.py` (`scrape_creator(target, flt, full, force, progress,
  cancel)`): YouTube = `scrape_youtube` (flat + lazy, player_client web,tv, cookies in memory; tabs Videos -> Shorts
  -> Live walked in order in ONE session, next tab opened only while the cap is not reached - a channel home URL made
  yt-dlp resolve every tab first = 123 s for @NASA, so the tabs are walked explicitly; Type picks the tabs; missing
  tab skipped; nested playlists / flat tab entries still walked by `_youtube_walk`). TikTok = `scrape_tiktok`
  (flat + curl_cffi impersonation, 3 tries with 2 s / 4 s backoff on an empty listing, IP-block / not-found not
  retried, `tiktok_video_counts` per-video lookup ONLY when the filter needs a missing count). Shared Clipro stop rules
  in `_scan`. Instagram / Facebook keep the v1.46 fetch (filter applied to what it returns). `fetch_creator` (v1.46
  API) = Top N without the store.
- **Stored results**: `storage/online_store.py` -> `<data dir>/online_scrape.db` (own file; creators.db untouched):
  `scrape_runs` (mode quick|full, filter, status running|done|stopped|failed, found/checked/matched, complete),
  `online_items` (every LISTED video per target in profile order with counts), `online_targets` (complete flag,
  full_at / quick_at). target_key = platform|url|Type. A complete (Full) scrape answers "All" and any filter at any
  age (no re-scrape); Top N uses stored rows younger than 6 h; a quick scrape on top of a complete one merges (new
  uploads first). The v1.46 JSON cache stays (now carries `filter_key`).
- **Controller** `services/online_queue.py`: `filter_for(handle)` (page = `VideosPage.scrape_filter()`), results
  reused only with the same filter key, `progress` per creator (`scrapeProgress` signal), `full_scrape(target)`,
  `retry(target)`, `stop()` (cancel events; Stop keeps what was found), `status(handle)` / `batch_summary()`.
  A test fetcher taking only `target` still works.
- **Creator dropdown (mock_2)**, inside the existing linked-creators dropdown (`widgets/creator_filter.py`): status
  column (lime ✓ "N scraped" (+ "· full"), ⟳ "scraping x/y" + thin bar, ⚠ "failed" + Retry, "N kept · stopped",
  "not scraped") + "Full scrape" button per row (rects shared by paint + click filter, a button click never ticks the
  row), footer "Full scrape · 1 of 3 creators · 212 found · 37 matched" + bar + Stop while a batch runs; popup
  540 px. `set_scrape_status`, `scrape_text` (tests). Excel / Online counts moved to the row tooltip.
- **Settings > Scraping (mock_3)**: new "Scraping" tab in the EXISTING Settings tab bar (after Download),
  `widgets/scrape_settings_ui.py` `ScrapingSettingsPanel`: Default scrape filter (same form), Per-asset override
  switch, Cookies status per platform from Platform Accounts (`platform_sessions.has_cookies` / `stored_result`, no
  cookie value read; Manage -> Platform Accounts tab), Downloads parallel slider + box 1-8 (default 3 = Clipro; was
  1-4 / 2: `download_settings.MAX_PARALLEL` 8, `DEFAULT_PARALLEL` 3; the Download tab combo shows 1-8 and re-reads),
  Save changes. Styles: theme.qss "v1.47.0" block (Scrape*, CreatorScrape*, Cookie*, Parallel*, QuickLink*).
- Folder naming unchanged. demo_mode respected (no sample data added).
- Real fetch check 2026-12-18 (PC, script `C:\Users\Public\cmp_v147_fetch.py`, temp CMP_DATA_DIR, no saved cookies,
  owner data dir untouched): YouTube @NASA Top 30 + Min views 10K -> 30 listed / 30 kept (29 with views, lowest
  45K; 1 without a count kept), 2.4 s (was 107 s before the lazy `process=False` listing); Top 30 Shorts -> 30 Shorts
  in 1.1 s (Shorts flat entries carry no views); same filter again -> served from online_scrape.db in 0.0 s; All +
  Max 60 + Min 100K + Videos -> 99 listed, first 60 matching kept, 2.4 s. TikTok @nasa Top 30 -> 30 (views + likes
  known) 6.3 s; Top 10 + Min 100K + Max 1M -> 10 listed, 7 kept, 5.8 s (no per-video lookup needed).
- Tests: new `tests/test_v157_scrape_quicklink.py` (24: filter semantics, settings, YouTube tab walk /
  lazy stop / Type, nested walk, All match cap, TikTok 3 tries + backoff + no retry on block, lookup only with a
  filter, store full -> filters without re-scrape, Stop keeps found, controller filter / progress / full / stop /
  old fetcher, page chip + popover Apply / Save as default, dropdown status + Full scrape click (row not toggled) +
  footer + Retry, Stop button, Settings Scraping tab, cookie states, Quick Link service + page). Results 2026-12-18 (PC, offscreen, temp CMP_DATA_DIR, one module per process, every module except test_v131_linked_creators / test_v130_responsive): 57 modules, 725 tests; 55 modules OK incl. test_v157_scrape_quicklink 24/24 and test_v154_online_mix 18/18. 2 failures, both PRE-EXISTING (same as v1.46.2): test_v124_video_media.test_failed_resolution_shows_message_and_reel_fallback and test_youtube_sync.test_sync_now_fills_recent_performance. Re-run after the last UI fix: test_v157 24, test_v154 18, test_v152 16, test_v151_splash 10, test_v146_window_size 10, test_v134_fit_window 7, test_smoke 31 = all OK.
- Screenshots (offscreen, CMP_DEMO_DATA=1, temp data dir, fake fetcher): `C:\Users\Public\cmp_v147_shots\`
  v147_1_scrape_filter.png, v147_1b_filter_applied.png, v147_2_creator_dropdown.png, v147_3_settings_scraping.png,
  v147_5_quick_link.png (script `C:\Users\Public\cmp_v147_shots.py`).
- Not in v1.47.0 (next, see BACKLOG): downloads queue side panel (mock_4 rejected), card progress rings (new mockup
  pending), Instagram / Facebook full scrape (Playwright port, plan v1.49 / v1.50), download parity (aria2c,
  retries, pacing - plan v1.48), resume after crash (checkpoint), multi-account cookie pool, per-creator filter
  override, YouTube Shorts view counts (flat listing has none).

## LAST CHANGE - v1.46.2 "Real data only": no dummy / sample data in the app (2026-12-18 PKT)
- Owner (approved 2026-12-18): "jab main sync karun to dummy data hat jaye sara" - after SYNC_FROM_GITHUB.bat only
  real data shows. The sample data was only in code (never in the DB), so this is a code release; no DB rows were
  written or deleted.
- Switch: `app/data/demo_mode.py` `demo_data_enabled()` - OFF by default, ON only with env `CMP_DEMO_DATA=1`
  (read on every call). The sample constants stay in `sample_data.py` / `asset_data.py` / `video_data.py`; the app
  reads them only through accessors that return `[]` / `{}` when OFF: `demo_creator_records()`,
  `demo_video_library()`, `header_profile()` (sample_data), `demo_video_records()`, `demo_video_creators()`
  (video_data; `creator_for` uses it), `demo_asset_records()` (asset_data).
- With demo OFF: Creators = DB creators only ("No creators yet" empty state, no Clear Filters button when nothing is
  saved); Creator Details = no fake Recent Videos; Video Manager = library videos only (no 32 /reel/DEMO videos, no
  sample creators in the Add Video list / online-mix lookup; "No videos yet" grid text; a saved video's source link
  opens in the browser instead of the "Demo Source URL" popup); My Assets = saved assets only ("No assets yet", no made-up "+8.4% this month" follower trend);
  Asset filter + download-folder resolution (`services/asset_folders.py`) = saved assets only; Dashboard = computed
  from the DB by `app/services/dashboard_data.py` (`load_dashboard_data()` -> stat cards, platform donut from saved
  assets, Video Activity from downloaded_at / uploaded_at of the last 14 days, Today's Tasks, Recent Activity from
  creators added / downloads / uploads / sync history, newest creators, top creators by followers, newest videos;
  zeros + "No … yet" empty states when empty; "Demo data" pill hidden; date button "All Time / Your saved data";
  re-read each time the Dashboard is shown (`DashboardPage.refresh_data`, read-only)); header = "You / This PC"
  (no "Media Manager / Admin"); sidebar "Demo storage" card hidden. Reports were already real.
- `deleted_demo_assets` table left as it is (only used in demo mode). Dashboard cards gained `set_*` methods
  (`TopCreatorsCard.set_creators`, `RecentCreatorsCard.set_creators`, `RecentVideosCard.set_videos`,
  `TasksCard.set_tasks`, `RecentActivityCard.set_activities`, `ActivityBarChart.set_items` + auto y-scale
  `activity_maximum`). New style: `QLabel#DashboardEmptyText` in theme.qss.
- One-time safety copy: `app/services/data_backup.py` `run_pre_v1462_backup()` (called from `main.py` before
  MainWindow, never from tests / MainWindow) copies `creators.db` (+ -wal / -shm), `creator_photos/`, `asset_photos/`
  to `<data dir>\backups\pre_v1462_<timestamp>\` with `BACKUP_INFO.txt`; copy only, once (skips when any
  `backups\pre_v1462_*` exists), missing items skipped, never raises. Agents did NOT run it against the owner's folder.
- Demo mode for tests / screenshots: every existing test module sets `os.environ.setdefault("CMP_DEMO_DATA", "1")`
  at the top (so they keep their sample rows); run the app with sample data: `set CMP_DEMO_DATA=1` then RUN_APP.bat.
- Tests: new `tests/test_v156_real_data_only.py` (20: switch, accessors off/on, asset folders, Creators / Video Manager
  / My Assets / Creator Details off/on, Dashboard zeros off / sample on / real-row counts, header + storage off/on,
  backup copy-once / empty / never-raises + main.py wiring). Results 2026-12-18 (PC, offscreen, temp CMP_DATA_DIR, one module per process, every module except test_v131_linked_creators / test_v130_responsive): 56 modules, 701 tests; 54 modules OK incl. test_v156_real_data_only 20/20. 2 failures, both PRE-EXISTING (same result on an untouched a3cd09f worktree): test_v124_video_media.test_failed_resolution_shows_message_and_reel_fallback (fallback button hidden) and test_youtube_sync.test_sync_now_fills_recent_performance (last-sync label elided before 'YouTube RSS').

## LAST CHANGE - v1.46.1 Linked creator click opens the Creator Page directly (2026-12-18 PKT)
- Owner: in My Assets > Asset Details > Linked Creators, clicking a creator (avatar or @handle) should still go to the
  Creators tab, but ALSO open that creator's page directly so it is obvious. Before (v1.31.0) the click only switched to
  Creators and selected the creator (grid page, card scrolled into view, Creator Details open).
- Now ONE click: Creators tab -> creator selected (filters that hide it cleared, its grid page, card scrolled into view,
  Creator Details open) -> its **Creator Page** opens in the centre area, exactly like Creator Details > Open Creator
  Page (v1.38.0 in-app profile browser, saved platform session, Back / Forward, URL bar). "Back to Creators" returns to
  the gallery with that creator still selected and its card in view. Clicking another linked creator while a page is
  open closes the first page and opens the new one (Back still lands on the gallery, not on the first page).
  Unknown handle (demo asset creator never saved) -> unchanged "Creator not found" notice, stays on My Assets. A creator
  without a valid profile URL shows the panel's normal "Can't open this creator's page" card (Back works).
- Code: `CreatorsPage.show_creator_page(handle)` (+ `_open_page_of_selected`) in `app/pages/creators.py`: closes an
  open Creator Page, calls `show_creator`, then opens `open_creator_page` on the next event-loop turn (after the card
  scroll, so the Back state keeps it, and the lazy WebView2 is created while Creators is on screen).
  `MainWindow.open_creator_profile` now calls `show_creator_page`. Tooltip of the tile avatar / handle:
  "Open @x's Creator Page in Creators" (`app/widgets/assets.py`). No new styles (theme.qss unchanged).
- Tests: new `tests/test_v155_linked_creator_page.py` (5; real CreatorsPage + test_v138 fake WebView2, no MainWindow
  because test_v131_linked_creators hangs offscreen). Results 2026-12-18 (PC, offscreen, temp CMP_DATA_DIR, one module per process): test_v155_linked_creator_page 5, test_v138_profile_browser 20, test_v150_browser_nav 17, test_v143_asset_details 6, test_smoke 31 (19 skipped), test_v151_splash 10, test_v146_asset_browser 8, test_asset_linked_picker 6, test_creator_selection 11, test_v135_creator_details_pagination 11, test_v126_asset_context_menu 10 = 135 tests, all OK.

## LAST CHANGE - v1.46.0 Video Manager "Online mix": linked creators' profile videos mixed with Excel videos (2026-12-16 ~10:05 PKT)
- Owner-approved mockups `C:\Users\Public\cmp_v145_mix_mockups\mock_7.png` (grid) / `mock_8.png` (creator dropdown).
  With an Asset picked, linked creators without Excel videos left the grid empty; now each linked creator's ONLINE
  videos (latest `ONLINE_LIMIT` = 30 from their profile page) are mixed with the Excel / library (DB) videos.
- Fetching = `app/services/online_videos.py` (Qt-free, never raises; no new scraper where one existed):
  YouTube + TikTok = yt-dlp `extract_flat="in_playlist"` (= --flat-playlist) with the v1.24 / v1.44 options: Platform
  Accounts cookies in yt-dlp's in-memory jar (`video_media.platform_cookies`), `_SilentLogger`, TikTok curl_cffi
  impersonation + desktop UA (`downloader`); YouTube reads `/shorts` then `/videos`. Instagram =
  `instagram_profile.fetch_instagram_profile` (Bulk Import's fetch: saved session in headless Edge/Chrome, else public
  API; yt-dlp instagram:user is broken). Facebook = yt-dlp has no page list ("Unsupported URL"), so the page's
  `/videos/` tab is read like `platform_profiles.fetch_facebook` (`platform_sessions._request`, NAVIGATE_HEADERS, saved
  FB cookies) and `parse_facebook_videos` reads the embedded video nodes (id, permalink, thumb, play_count, reactions,
  duration, publish_time). Profile URL = `profile_urls.resolve_creator` of the saved / demo creator (`target_for`).
  Disk cache `<data dir>/online_videos/*.json` (CMP_DATA_DIR-aware), TTL `CACHE_TTL_S` 6 h, only successes cached.
- Background = `app/services/online_queue.py` `OnlineVideosController` (own QThreadPool, 2 parallel; memory -> disk
  cache -> fetch; generation guard; failed creators retried after `ERROR_RETRY_S` 10 min or "Refresh online";
  `enabled` False offscreen / CMP_OFFLINE_MEDIA=1 unless a fetcher is injected -> no network in unit tests).
- Page (`app/pages/videos.py`): `source_mode` + `SourceSwitch` "Excel | Online | Both" (asset only, default Both, before
  Mixed | By creator; `asset_filter.SourceSwitch`), `online_videos` rows (`Video.source="online"`, ids from
  `ONLINE_ID_BASE`, upload_status "" so upload filters / Pending Upload tab skip them, download_status "Pending" =
  counted as Pending Download), `_source_pool` feeds `_filtered_videos` (Mixed / By creator / Shuffle, pagination,
  tab counts, search, niche / audio / download filters, Download All all work on the mix), dedupe `_rebuild_online`
  (clipboard_import.video_key id / URL match -> only the Excel card), skeleton cards (`import_state="loading"`, page 1,
  grid only, not counted), info strip `OnlineInfoStrip` (spinner, "Online: N creators loading from profile… · M
  creators from Excel", per-creator error / "N creators failed" + tooltip, "Refresh online" -> `refresh_online()`),
  creator dropdown tags "Excel N · Online N" (`CreatorFilterButton.set_source_counts`, popup 380 px, "…" loading, "!"
  error). Download / Download All / bulk on an online card -> `_materialize_online` (VideoRecord like "+ Add Video",
  asset_name = picked asset, existing URL reused) -> v1.44 queue into `<Master>\<picked asset>\<@creator>\`; card
  turns into an Excel card. ⋮ menu of an online card: Download to library, Add to library, Add to Favorites, Open on
  platform (browser), Copy link; Favorite star adds to the library first; Edit / Delete / Mark uploaded refused with a
  toast. Clear Filters -> Both. No asset = old behaviour, nothing fetched. Filter-row widths compact while an asset is
  picked (`FILTER_WIDTHS`, spacing 6) so the row still fits 1400 px.
- Cards (`reels_grid.py`): `ReelThumbnail.set_source` badge `ReelSourceBadge` ("Excel" white / "Online" lime + globe)
  right of the platform tab; online footer = one grey "Not in library" pill (`StatusPill.set_custom`), skeleton
  "Loading…" + grey bars. List View: "Not in library" / "—" pills, limited row menu (`addToLibraryRequested`).
  Styles: theme.qss block "Online mix (v1.46.0)".
- Tests: new `tests/test_v154_online_mix.py` (18, fetcher always mocked). PC offscreen, temp CMP_DATA_DIR, one detached
  process per module (`E:\ToolProjects\cmp_verify\runtests146.ps1`): test_v154_online_mix 18, test_v153_asset_filter 21,
  test_smoke 31, test_v141_popups 18, test_v152_downloads 16, test_v123_pagination_creator_filter 11,
  test_v132_reels_grid 15, test_v148_vm_status_tabs 7 = 137 OK (+ test_v151_splash 10 for the version). test_v131_linked_creators skipped (known hang).
- Real fetch (PC, temp data dir = no cookies, `E:\ToolProjects\cmp_verify\realfetch146.py`): YouTube @NASA 30 videos
  in 3.1 s (Shorts: no view counts in flat mode -> "—"); Facebook /NASA 21 videos in 6.1 s (views + reactions +
  duration; the /videos/ tab order, oldest-first highlights for this page); TikTok @nasa 30 videos in 5.3 s (views +
  likes, not IP-blocked this time); Instagram @nasa -> "rate-limiting anonymous requests" (needs Instagram cookies).
- Screenshots `C:\Users\Public\cmp_v146_shots\vm_v146_*.png` (both_grid, dropdown_open, online_only,
  online_only_footer, both_scrolled_skeleton, excel_only, both_loaded, list_both); script
  `E:\ToolProjects\cmp_verify\shot146.py <outdir>` (mocked fetcher, 1 creator loading, 1 failing).
- Open: YouTube Shorts flat entries carry no views / likes; Instagram online cards have no thumbnail URL (the card
  resolves it through yt-dlp when the session allows) and need the Instagram session; Facebook lists only what the
  page's first /videos/ screen embeds (~20); no per-creator "retry" button (Refresh online retries all).

## LAST CHANGE - v1.45.1 Asset filter shows each asset's real logo (2026-12-16 ~04:00 PKT)
- Owner: the Video Manager Asset dropdown showed only a generic platform icon per asset and a layers icon on the
  closed button. Now every asset row = **round avatar of the asset's real logo + small platform badge** (IG / YT / FB /
  TikTok, white ring, lower-right corner, like the creator dropdown) + name + "N creators" (+ tick); no saved logo ->
  My Assets' initials circle (same palette) + badge. Closed button: picked asset -> its 20 px round logo + badge
  (QSS `[logo="true"]` padding 7 px); "All Assets" keeps the layers icon. Search box + counts unchanged.
- Logo source = the SAME one My Assets uses: `AssetRecord.avatar_path` (local file under `<data dir>/asset_photos/`,
  saved at import by `asset_import._save_avatar`), drawn with `widgets.assets.avatar_pixmap` (round crop cached by
  path + mtime, `round_photo` lru_cache). No network fetch anywhere in the filter. Demo assets have no picture ->
  initials (palette `Asset.color`); saved assets palette = `(STORE_ID_OFFSET + id) % 6` like `asset_from_record`.
- Code: `app/services/asset_folders.py` `AssetLink` + `avatar_path`, `palette` (defaults keep the old 3-arg form);
  `asset_links()` fills them (merged names: first picture wins, a later one fills an empty one).
  `app/widgets/asset_filter.py`: `asset_has_logo(link)`, `asset_logo_pixmap(link, size, badge=True)` (cached per
  name/path/mtime/palette/platform/size), `LOGO_SIZE` 28, `BUTTON_LOGO` 20, `ROW_HEIGHT` 38 -> 42,
  `AssetFilterButton._refresh_icon` / `icon_kind` ("layers" | "logo"), icon re-read on every popup open.
- Tests: `tests/test_v153_asset_filter.py` + `AssetLogoTests` (5): links carry the picture + palette, logo pixels used
  with badge corner, initials fallback (no picture / missing file), rows paint the logo, closed-button icon follows the
  pick. Verified offscreen (temp CMP_DATA_DIR, one process per module): test_v153_asset_filter 21, test_smoke 31,
  test_v141_popups 18, test_v152_downloads 16, test_v123_pagination_creator_filter 11 = 97 OK.
  `test_v131_linked_creators` skipped (known hang).
- Screenshots: `C:\Users\Public\cmp_v145_shots\v1451_*.png` (all_assets_closed, dropdown_open, closed_selected,
  dropdown_open_selected, closed_no_logo + `_zoom` crops); script `E:\ToolProjects\cmp_verify\shot1451.py <outdir>`.
- Open: assets without a saved picture (demo assets, assets created by hand or imported when the profile photo could
  not be saved) show initials; there is no "fetch logo" action for them yet (BACKLOG).

## LAST CHANGE - v1.45.0 Video Manager asset mix: Asset filter + asset-aware creators + Mixed / By creator + Shuffle (2026-12-16 ~03:15 PKT)
- Owner-approved mockups `C:\Users\Public\cmp_v145_mix_mockups\mock_5.png` (dropdown open) / `mock_6.png` (closed).
  Filter row now: **Asset** (first, layers icon, "All Assets") · creator · All Niches · Audio · Download · Upload ·
  [Mixed | By creator] · Shuffle · Clear Filters. The **"All Sub-Niches" combo is removed**; "All Niches" stays and
  still filters on its own (its cascade flyout can still pick a sub-niche; `filters["sub_niche"]` kept).
- `app/widgets/asset_filter.py` (new): `AssetFilterButton` (popup = "All Assets" + every asset with platform logo and
  "N creators", search when > 8 rows; provider re-read on each open), `MixModeSwitch` ("Mixed | By creator", lime
  checked half), pure ordering `mixed_order` (round-robin by creator in the dropdown order, each creator's normal
  order), `shuffled_order(videos, seed)` (md5(seed:id) rank = stable across pages / refreshes, a status change does not
  move the others), `by_creator_order` (creators A-Z case/@-insensitive, normal order inside). `CHIP_SUFFIX`.
- `app/services/asset_folders.py`: `AssetLink(name, platform, handles)` + `asset_links()` = saved assets then the
  non-deleted demo assets (same source as `linked_asset_names`), merged by name, handles de-duplicated.
- `app/widgets/creator_filter.py` `CreatorFilterButton`: asset scope `set_asset_scope(options, counts, keep)` /
  `clear_asset_scope(options)` / `set_counts` / `set_mix_label` / `effective_selection()` / `stack_options()`. In scope:
  top row "All linked (Mixed)" (lit when all), creator rows = checkbox + avatar + @name + video count (no serials, no
  search when <= 7), empty selection = all linked, unticking the last one is a no-op, ticking every one = All linked.
  Closed label "3 creators · Mixed" / "@name" / "2 creators · Mixed" ("3 creators" in By creator) with up to 3 stacked
  avatars (QSS `[stack="1|2|3"]` padding). Without an asset it behaves exactly as before.
- `app/pages/videos.py`: `asset_filter`, `mix_switch`, `shuffle_button`, `asset_name`, `mix_mode`, `mix_seed`;
  `set_asset`, `set_mix_mode`, `shuffle_mix(seed=None)` (new seed, back to Mixed, page 1), `_allowed_creator_keys`
  (handle_key match), `_mix_ordered`, `_asset_creator_options` (asset order, videos' spelling), `_asset_creator_counts`
  (other filters + search, creator + tab ignored), `_filtered_videos(ignore_tab, ignore_creator)` (mix order only when
  an asset is picked and the tab applies -> tab counts, pagination, Download All, show_saved_video all follow).
  `clear_filters` resets asset, creators, mode, seed (toggle + Shuffle hidden). `link_events().changed` ->
  `_asset_links_changed` (creator list follows My Assets link edits). Widths: asset 170, creator 185, niche 140,
  audio 140, download 160, upload 145, switch 150, shuffle 92 -> min row 1355 px vs 1400 px viewport at 1440 px page
  (factor 1.0); narrower windows scroll the row horizontally as before. `_sync_sub_niche_combo` removed.
- Styles: theme.qss block "Asset mix filter (v1.45.0)" + transparent filter-row background (`VideoFilterRow`, viewport).
  Icon `shuffle` (Lucide) in `icons._PATHS`.
- Tests: new `tests/test_v153_asset_filter.py` (16). `test_v127_niche_cascade`: sub-niche combo asserts replaced
  (`test_sub_niche_selection_without_the_combo`); flyout-right test now measures room inside the 1400 px host window
  (the offscreen screen is narrower and All Niches moved right).
- Verified (offscreen, temp CMP_DATA_DIR, one process per module): test_v153_asset_filter 16, test_v127_niche_cascade 12,
  test_v123_pagination_creator_filter 11, test_smoke 31, test_v152_downloads 16, test_v151_splash 10,
  test_v141_popups 18, test_v148_vm_status_tabs 7, test_v132_reels_grid 15, test_v141_icons 16, test_video_import 11,
  test_v134_fit_window 7 = 170 OK; earlier pass also test_v129_filter_taxonomy 10, test_video_import_downloader 13,
  test_reports 12, test_creator_picker 11, test_v133_grid_inline_playback 7, test_v136_clipboard_import 15 OK.
  Pre-existing: `test_v130_responsive` hangs at `test_saved_zoom_is_ignored` on v1.44.0 HEAD too (git archive copy);
  `test_v131_linked_creators` skipped (known hang).
- Screenshots (widget grab, temp data dir, asset "Laugh Factory Page" + 3 linked creators):
  `C:\Users\Public\cmp_v145_shots\vm_v145_closed_mixed.png`, `vm_v145_dropdown_open.png`, `vm_v145_by_creator.png`,
  `vm_v145_asset_dropdown.png`, `vm_v145_no_asset.png`; script `E:\ToolProjects\cmp_verify\shot145.py <outdir>`.
- Open: By creator = grouped ORDER only (no per-creator section headers in the grid); Shuffle state is not saved
  across restarts (asset / mode / seed reset with the page).

## LAST CHANGE - v1.44.0 Real downloads + caption pipeline + folder structure + drag-out / uploaded tracking (2026-12-14 ~23:30 PKT)
- **Download is real now** (card Download button, row Download, Video Details, bulk bar "Download Selected", header
  "Download All" = every Pending / Failed video of the current filters + tab, asks first above 20). Background
  `app/services/download_queue.py` (`DownloadQueue`, own QThreadPool, Settings > Downloads > parallel 1-4, default 2) ->
  `run_job` = `app/services/downloader.py` (yt-dlp with Clipro's per-platform options, ported; cookies = Platform
  Accounts in the in-memory cookie jar; TikTok `impersonate=chrome` via curl_cffi; FB public caption fallback; ffmpeg
  merge when on PATH else progressive) -> `app/services/captions.py` -> `<video>.txt` sidecar. DB writes on the UI
  thread in `VideosPage._download_finished`. Statuses: Pending -> Downloading (pill "Queued" / "42%", lime bar at the
  thumbnail bottom) -> Downloaded / Failed (download_error saved; Download button / menu "Retry download" retries).
  Rows left "Downloading" by a closed app go back to Pending on start (`library_store.reset_stale_downloads`).
- **Folders** (`app/services/download_paths.py`): `<Master>\<Asset>\<@creator>\<platform>_<id>.mp4` (+ `.txt`), uploaded
  -> `...\Uploaded\`, no asset -> `<Master>\_Unassigned\<@creator>\`. Master folder default `D:\CMP Videos`
  (Settings > Download tab). `sanitize_name` for Windows. Asset choice: `app/services/asset_folders.py` (one link -> it;
  several -> `AssetChooserDialog` once, remembered in settings `downloads/creator_assets`; saved + non-deleted demo assets).
- **Captions** (`app/services/caption_rules.py` = ported Clipro Layer 1 rules + Layer 2 prompt / parser): original caption
  from metadata -> rules (clean caption finished without API) -> AI (Gemini / DeepSeek / OpenAI-compatible base URL;
  Settings > AI & Captions: on/off, provider, model, base URL, key (DPAPI, masked, `captions/api_key`), max length,
  prompt) -> fallback original caption cleaned. Gemini with no own key uses the Gemini AI key. Saved in DB
  (`videos.caption_text`, `caption_source`, `original_caption`) + sidecar.
- **Drag-out**: press + drag a Downloaded card thumbnail (Ctrl+click selects cards = same set as the table ticks; a
  ticked card drags every ticked downloaded file; rules = ported Clipro `app/services/drag_files.py`). Drag start copies
  the caption + toast "Caption copied". An accepted drop -> Uploaded at once, but the FILE moves to Uploaded\ only after
  `DROP_MOVE_DELAY_S` (10 min; the browser may still be reading it) via `move_due_uploads` (60 s timer; leftovers from
  an earlier session move at start). "Mark as Uploaded" (menu / bulk / details) moves at once. Toast
  "Uploaded to <Asset> · Undo" (`ActionToast`); Undo moves file + .txt back and restores statuses. Only files inside the
  master folder are ever moved; nothing is deleted. Card / row ⋮ menu: + Copy caption, Open folder, Retry download.
- New columns (`_MIGRATIONS` videos): caption_text, caption_source, original_caption, download_error, asset_name,
  downloaded_at, uploaded_at. New deps: curl_cffi, yt-dlp-ejs (installed in .venv). Styles: theme.qss block
  "Downloads, captions, drag-out (v1.44.0)".
- Real download check (temp master): YouTube jNQXAC9IVRw 629 KB in 7 s + `.txt`; Facebook /facebook/videos/10153231379946729
  5.4 MB in 4 s + caption; TikTok test video -> "Your IP address is blocked from accessing this post" (TikTok side).
- Tests: `tests/test_v152_downloads.py` (15); `test_v132_reels_grid` download step now uses a fake downloader.
- Settings: the "Download" tab is enabled now (`SettingsPage.show_settings_tab`) and holds the Downloads + AI & Captions
  cards; Platform Accounts tab unchanged (keeps the maximized-window fit of test_v134).
- Open: no per-job Cancel button;
  the drag image is the card snapshot; AI provider calls untested against live APIs (no key here, by design).

## LAST CHANGE - v1.43.1 No blink before splash, arrow cursor on splash (2026-12-14 ~05:30 PKT)
- What blinked (measured: all visible top-level windows system-wide every ~5 ms, launch via ShellExecute exactly like a
  double-click): (1) `cmd.exe` `ConsoleWindowClass` "Creator Manager Pro" from `RUN_APP.bat`, visible 1.1-3 s (the slow
  `python -c "import PySide6, playwright, openpyxl, yt_dlp"` check) before the splash; (2) after the splash, 5 x 136x56
  `Qt6113QWindowIcon` windows = parentless niche `_TagPill` in `CreatorGalleryCard` (app/widgets/creators.py) made visible
  before being parented -> now `setParent(self)` first.
- Launcher: `Creator Manager Pro.vbs` (repo root) -> `.venv\Scripts\pythonw.exe main.py`, no console; falls back to
  `RUN_APP.bat` for first run / repair. Desktop shortcut `C:\Users\PC LINK\Desktop\Creator Manager Pro.lnk` = wscript.exe +
  that vbs, icon `app/resources/app.ico`. `RUN_APP.bat` requirements check = folder exists (fast), not imports.
- Cursor: GetCursorInfo while hovering the splash (SetCursorPos) was IDC_WAIT because `MainWindow()` (~7-8 s on the
  owner's PC, app-wide event filters + QSS polish) never pumped messages -> Windows ghosted the splash "Not Responding".
  `app.splash.keep_alive()` (PeekMessageW PM_NOREMOVE, throttled, only while the splash is up) is called after every page
  in `MainWindow.__init__`; splash `setCursor(Qt.ArrowCursor)`. Now ARROW the whole splash time; only a ~150 ms wait cursor
  remains during `window.show()` at the hand-over (WebView2 / native window creation), not over the splash build.
- Tests: tests/test_v151_splash.py `V1431LaunchTests` (arrow cursor, keep_alive, pill parent, launcher).
- Open: MainWindow build is slow (~7-8 s real vs ~1.7 s without the app-wide event filters) - see BACKLOG.

## LAST CHANGE - v1.43.0 Splash screen design B (2026-12-14 ~04:30 PKT)

**Maqsad (owner ne design "B" approve kiya, mockup `C:\Users\Public\cmp_splash_mockups\splash_B.png`):** launch par
foran ek splash card, main window banne tak progress + status.
**Kya hua:** naya `app/splash.py` (`StartupSplash`, `NullSplash`, `start_splash`, `splash_enabled`): frameless rounded
card 660x390 (radius 20, painted soft shadow, translucent window), left 40% lime `#D7FF59` + line illustration
`app/resources/splash_illustration.png` (mockup se crop, transparent black lines, HiDPI smooth scale), right: lime crown
tile, "Creator Manager Pro", tagline, `SplashProgress` bar, status, `v{APP_VERSION}`. Styles: `splash:start/end` block
at the end of `theme.qss` (splash khud apply karta hai, app stylesheet se pehle dikhta hai). `app/__init__.py`
`APP_VERSION = "1.43.0"` (header version label + QApplication bhi isi se). `main.py`: splash QApplication ke foran baad,
heavy imports (`app.main_window`, icons, popup_position) ab `main()` ke andar splash ke baad; stages Starting ->
Checking WebView2 -> Loading settings -> Loading creators (import) -> Building interface (MainWindow()) -> Ready ->
`window.show()` -> `splash.finish(window)` (min 0.8 s total, WA_DeleteOnClose). Skip: `CMP_NO_SPLASH=1`,
`QT_QPA_PLATFORM=offscreen/minimal`, ya `unittest`/`pytest` loaded; `CMP_SPLASH_NO_WAIT=1` min-wait band.
**Verify:** real launch probe (EnumWindows, temp CMP_DATA_DIR): sirf splash 704x434 (t 0.39 s) + main 1680x960 + shadow,
koi flash nahi. Screenshot `C:\Users\Public\cmp_v143_shots\splash_live.png`. Tests `tests/test_v151_splash.py`.
**Caveat:** `MainWindow()` ~6-7 s leta hai aur us dauran event loop nahi chalta, isliye bar 70 % "Building interface…"
par rukta hai (progress ke liye MainWindow ke andar stages chahiye hon to agla kaam).

## LAST CHANGE - v1.42.4 No blank window flash on launch (2026-12-14 ~03:30 PKT)

**Maqsad:** app launch par main window se pehle chhoti blank window (crown icon, "Cre...", min/max/close) flash hoti thi.
**Wajah:** `app/widgets/filter_controls.py` `SubNicheChecklist.set_entries` har sub-niche `IconCheck` bina parent ke
banata tha aur `_reflow()` grid mein add karne se pehle `item.setVisible(True)` karta tha -> har item ek lamhe ke liye
alag top-level native window ban jata tha (MainWindow() banate waqt, Creators > Advanced Filter).
**Fix:** item banate hi `item.setParent(self.options)`. Real launch probe (EnumWindows, temp CMP_DATA_DIR): pehle ~10
216x61 windows, ab sirf main window + shadow.

## LAST CHANGE - v1.42.3 In-app browser Back / Forward + full editable URL bar (2026-12-14 ~02:45 PKT)

**Maqsad (owner ne voice se approve kiya):** Creators > Open Creator Page (aur My Assets > Open Asset, same panel) ke
toolbar mein browser jaisa Back ← / Forward → (web history, history na ho to grey), Refresh wahi, address bar mein
POORA current URL (video kholo to `https://www.youtube.com/watch?v=...`), select / copy ho, naya URL paste / type +
Enter se khule (`https://` khud lage), Esc current URL wapas. Lamba URL unfocused right par elide, focus par poora +
tooltip.

**Kya hua (DONE, pushed):**
1. `app/widgets/profile_browser.py`: `nav_back_button` / `nav_forward_button` (`ProfileBrowserNav`, `nav_icon()` grey
   Disabled pixmap) "Back to ..." aur address bar ke beech; `go_back()` / `go_forward()` / `can_go_back()` /
   `can_go_forward()` = apni step counting (`_back_steps` / `_forward_steps`, `_track_url`, `_nav_pending`) AND view
   ka `canGoBack()` / `canGoForward()`; history sirf is open ki (first load ke baad `_history_ready`), kabhi
   about:blank boot page / pichle creator tak nahi (guard: back about:blank par pohanche to `goForward`).
   `UrlField(QLineEdit)` (`url()`, `set_url()`, elide, focus par poora + select all, Enter -> `urlEntered` ->
   `navigate_to()`, Esc -> `restore()`, typing ke dauran page URL overwrite nahi karta). `normalize_typed_url()`.
2. ROOT CAUSE (real window mein mila): webview2 plugin pushState (YouTube video click) par `urlChanged` nahi bhejta
   aur `view.url()` purana rehta hai -> `url_poll` QTimer (`URL_POLL_MS` 700) `location.href` runJavaScript se.
   `current_url()` ab `_nav_url` deta hai (Open External sahi page kholta hai).
3. `app/resources/icons.py` `arrow-right`; `theme.qss` block "In-app browser Back / Forward ... (v1.42.3)".

**Verification:** tests (offscreen, temp CMP_DATA_DIR, har module alag process): test_v150_browser_nav 17,
test_v138_profile_browser 20, test_v139_profile_browser_session 9, test_v140_profile_browser_desktop_ua 7,
test_v146_asset_browser 8, test_v141_icons 16, test_smoke 31, test_v147_asset_performance 16, test_v141_popups 18,
test_v143_asset_details 6 - OK. Real window `E:\ToolProjects\cmp_verify\verify1423.py <outdir>` (temp
CMP_DATA_DIR, @MrBeast YouTube): profile load (arrows grey) -> video click (URL = watch?v=..., Back on) -> Back
(profile, Forward on) -> Forward (video) -> paste `www.youtube.com/@MrBeast/shorts` + Enter (https added) -> Esc
restore. Shots `C:\Users\Public\cmp_v1423_shots\` (widget.grab: WebView2 content is a native surface, so the
viewport is white in grabs).

**Pending / risks:** pushState URL 0.7 s tak late; replaceState wali sites par Back ek step zyada enable ho sakta hai
(guard about:blank se wapas forward). Address bar sirf http / https.

## LAST CHANGE - v1.42.2 Frameless two-panel Edit Asset dialog (2026-12-14 ~01:05 PKT)

**Maqsad (owner ne design approve kiya):** Edit Asset ko frameless rounded card banao: soft shadow, apna ×, Esc,
header se drag, dim backdrop, native title bar nahi. Header = avatar, "Edit Asset", asset name, platform chip, status
chip. Left ~60 % form (sab fields, line icons), right ~40 % light-grey Linked Creators panel (count badge, numbered
rows, × unlink, search, lime "+ Link", already linked = grey "Linked"); link / unlink sirf Save par. Width 960-1200,
screen se kabhi bara nahi; lambe naam elide + tooltip; panels andar scroll. Footer outlined Cancel + lime Save Asset.

**Kya hua (DONE, pushed):**
1. `app/pages/assets.py`: `AssetDialog` dobara likha (frameless + translucent window jo main window ko cover karti hai,
   backdrop + shadow `paintEvent` mein, rangen QSS `qproperty-backdropColor` / `qproperty-shadowColor`; `card` child
   widget, `header` eventFilter se drag -> `drag_card_to()` clamp; `close_button`, `name_label` / `platform_chip` /
   `status_chip` (form ke saath live), `form_panel` | `linked_panel` 3 : 2, `cancel_button` / `save_button`
   (`AssetFooterSecondary` / `AssetFooterPrimary`), `subtitle` footer note). `edit_card_size(available, ref_width)`.
   `AssetForm(..., linked_panel=True)` picker ko form mein nahi daalta; captions = icon + text (`CAPTION_ICONS`,
   `_caption()`, QSS `AssetFormCaption`). `_accept` / `values()` / page ka `edit_asset` same.
2. `app/widgets/link_creators.py`: `PickerRow` ("+ Link" `check` QPushButton checkable, linked = disabled "Linked",
   row grey; followers handle ke saath doosri line par), naya `LinkedRow` (number, avatar, naam, ×),
   `LinkedCreatorsPicker(creators, fill=)` (count_badge, linked list = har entry ka ek LinkedRow pool, show / hide +
   reorder, `unlink()`, `linked_keys()`; `count_label` "N selected", `handles()` order same).
3. `app/resources/icons.py` `mail`; `theme.qss` blocks "v1.42.2 Linked Creators panel" + "Edit Asset dialog:
   frameless two-panel card (v1.42.2)"; `PickerFollowers` 12 px.

**Verification:** tests (offscreen, temp CMP_DATA_DIR, har module alag process): test_v149_edit_asset_dialog 12,
test_asset_linked_picker 6, test_smoke 31, test_assets_multiselect 9, test_asset_creator_photos 5, test_asset_import
13, test_link_creators 9, test_link_manage 8, test_v126_asset_context_menu 10, test_v141_icons 16, test_v141_popups 18,
test_v143_asset_details 6, test_v146_link_asset_picker 7, test_v146_asset_browser 8, test_v147_asset_performance 16,
test_creator_picker 11, test_v146_window_size 10, test_creator_selection 11, test_quick_add 12 - OK; test_youtube_sync 15/16
(`test_sync_now_fills_recent_performance` pehle se fail, baseline 2208351 par bhi). Real window
`E:\ToolProjects\cmp_verify\verify1422.py <scale> <maximized|restored> <outdir>` (QT_SCALE_FACTOR 1 / 1.25 / 1.5):
shots `C:\Users\Public\cmp_v1422_shots\` (edit_dialog, edit_card_only, edit_card_linked_search,
edit_dialog_dragged, add_asset_manual_scrolled).

**Pending / risks:** card logical px mein (max 1200 x 860); 2560 px @ 100 % par app ka auto UI scale fonts bara karta
hai to Linked Creators lists kam rows dikhati hain (scroll hoti hain). Backdrop sirf main window par. Translucent
dialog sirf is dialog ke liye (main window opaque hi hai - WebView2 rule safe).

## LAST CHANGE - v1.42.1 Video Manager underline status tabs (2026-12-13 ~19:10 PKT)

**Maqsad (owner mockup A):** Video Manager ke status chips (boxed) ki jagah saaf underline tabs: icon + label + count
pill, active = bold + 3 px lime underline + lime pill, row ke neeche halki baseline.

**Kya hua (DONE, pushed):** `app/widgets/status_tabs.py` (naya `StatusTab`, khud paint karta hai; `text()` ab bhi
"Label (count)"), `app/pages/videos.py` `_build_status_tabs()` StatusTab use karta hai (`StatusTabsScroll` /
`StatusTabsRow`), icons `alert-triangle` / `cloud-check` / `star`, QSS block "Video Manager underline status tabs".
Narrow width par row horizontal scroll hoti hai (elide nahi). Filtering / counts / filter row same.

**Verification:** CHANGELOG 1.42.1. Shots `v1421_vm_tabs_100.png` / `_150.png` (verify148.py, QT_SCALE_FACTOR emulation).

## LAST CHANGE - v1.42.0 Compact Asset performance card + in-app Performance window (2026-12-13 ~18:40 PKT)

**Maqsad (owner mockups B + detail):** Asset Details > Recent Performance mein har synced video ki lambi list aur
Reach / Engagement / Earnings dash tiles + khali "Monthly earnings" chart ki jagah ek compact card; "Details ›" se
in-app Performance window.

**Kya hua (DONE, pushed):**
1. `app/services/asset_performance.py` (naya): `performance_videos(store.video_snapshots(id))`, `summarize(videos,
   days, now, weeks)` (30d total, prev-period change sirf jab synced list us period tak pohanchti ho, weekly buckets,
   best, avg, engagement = likes/views), `format_compact`, `relative_date`, `export_csv`.
2. `app/widgets/asset_performance.py` (naya): `BarChart`, `AreaChart`, `Sparkline`, `AssetPerformanceCard`,
   `PerformanceDialog` (QPainter, koi chart library nahi). `app/widgets/assets.py`: `EarningsChart` +
   `YouTubePerformanceBox` + demo tiles hata diye; `AssetDetailsPanel.performance` (alias `youtube_card`),
   `performanceRequested`. `app/pages/assets.py`: `youtube_state()` mein `perf_videos`, `open_performance()`,
   `close_performance()`, `open_performance_video()` (in-app browser), sync ke baad khula window refresh.
3. QSS `theme.qss` "Recent Performance card + Performance window (v1.42.0)" block; icon `heart`.

**Real vs not available:** views / likes / publish date / capture time = YouTube RSS snapshots (real). 30d views =
us period mein publish hui videos ke views (RSS mein per-day views nahi). Engagement = RSS like count / views (likes na
hon to "—"). Trend = har sync ka dated count (2+ counts par). Instagram / TikTok / Facebook ke liye koi sync source
nahi -> empty state, Sync Now nahi.

**Verification:** tests CHANGELOG 1.42.0 mein. Shots `E:\ToolProjects\cmp_shots_v142\` (verify147.py, 100 % / 150 %
QT_SCALE_FACTOR emulation).

**Pending / risks:** Performance window ek dialog hai, is liye app ke auto UI scale se bara nahi hota (baqi dialogs
jaisa); bohot bari screen par text chhota lagta hai. Thumbnails real network se aate hain (offline -> placeholder).

## LAST CHANGE - v1.41.0 In-app Open Asset, no Interface size, min window, Link Asset guard, Reports fixes (2026-12-13 ~13:15 PKT)

**Maqsad (owner Urdu voice note, 6 items):** (1) Asset Details "Open Asset" app ke andar khule (Creators profile jaisa),
external browser nahi; (2) Settings se "Interface Size" hatao, har Windows scale par UI theek, minimum window = default
design size (screen se bara ho to screen tak cap); (3) Link Asset picker mein pehle se linked asset grey / disabled
"Already linked"; (4) Reports "All Creators" / "All Assets" dropdown mein search box; (5) From / To date selection
reliable; (6) Top 5 Videos ka Link Video Manager mein video dikhaye / chalaye, external browser nahi.

**Kya hua (DONE, pushed):**
1. `app/pages/assets.py`: `center_stack` (grid `main` | `asset_browser` = `ProfileBrowserPanel(back_text="Back to
   Assets", loading_text="Loading page…")`), `open_asset()` in-app, `close_asset_page()`, `asset_browser_open`;
   delete band karta hai. `app/widgets/assets.py`: `asset_target(asset)` (ProfileTarget; YouTube channel id fallback);
   `open_asset_url` + `QDesktopServices` hata diye. Panel ka "Open in external browser" button (user ki marzi) waisa hi.
2. `app/ui_scale.py`: `ZOOM_CHOICES` / `set_user_zoom` / `save_zoom` hata diye, `load_zoom()` hamesha 1.0 aur purani
   `ui/zoom` value delete (koi bhi type). `DESIGN_WINDOW_SIZE = (1680, 960)` + `minimum_window_size(available)`.
   `app/main_window.py`: `_apply_minimum_size()` (screen ke availableGeometry tak cap, `screenChanged` par dobara),
   start size = wahi, centred. `app/pages/settings.py`: Interface size control hata, `SettingsTabBar(trailing=None)`.
3. `app/widgets/link_creators.py`: `already_linked()`, `AssetPickRow.set_linked()` (disabled, 50 % opacity, "Already
   linked", tooltip), `AssetPickerDialog(..., handles=)`, `linked_ids()`; `creators.py` `link_to_asset` handles pass
   karta hai. Reverse (Manage Linked Creators) pehle se linked ko sirf Unlink deta hai - test add kiya.
4. `app/widgets/reports.py`: `SearchableCombo` + `ComboSearchPopup` + `ComboFilterModel`; `reports.py` creator /
   asset combos ab `SearchableCombo("Search creators" / "Search assets")`. QSS `reports.qss`.
5. `app/widgets/report_controls.py`: `MiniCalendar.target` ("from" / "to"), `DateField.activated` (tap), active field
   highlight (`RptDateEdit[active="true"]`), From pick -> To par chala jata hai, From > To kabhi nahi.
6. `OpenLinkButton(url, video_id=)` -> `openRequested`; `ReportsPage.openVideoRequested`; `MainWindow.open_video()`;
   `VideosPage.show_saved_video(saved_id, play=True)` (List View, row select, details, in-app play).

**Verification:** tests table CHANGELOG 1.41.0 / NEXT_AGENT_PROMPT mein (34 modules / 396 tests, sab OK siwaye pehle se fail
`test_v124_video_media::test_failed_resolution_shows_message_and_reel_fallback` - baseline HEAD 57e5ef7 par bhi fail).
Real window `E:\ToolProjects\cmp_verify\verify146.py` (temp CMP_DATA_DIR, app widgets only): 100 / 125 / 150 %
maximized + 200 % restored (QT_SCALE_FACTOR emulation). Shots `E:\ToolProjects\cmp_shots_v1410\`.

**Pending / risks:** real 125 % / 150 % Windows scaling sirf emulation se check hua. 1680 x 960 se chhoti screens par
window ka minimum screen tak cap hota hai (wahan layout breakpoints ab bhi chalte hain). Video Manager mein Top 5
link List View par switch karta hai (saved view mode bhi List ho jata hai).

## LAST CHANGE - v1.40.0 Dashboard: platform donut with in-ring logos + richer Recent Creators (2026-12-13 ~12:30 PKT)

**Maqsad (owner mockup V3, `cmp_mockups\mockup_dashboard_v3.png`):** sirf do Dashboard areas: (1) Platform
Distribution = bada round donut left mein, brand-colour segments + white seams, har platform ka logo apne segment ke
andar ring par, beech mein total + "Total Assets", legend right side bharta hua (logo tile, naam, bold "count (pct%)",
brand underline); (2) Recent Creators tiles = bold display name, @handle, followers (YouTube = Subscribers), niche
chip, avatar corner par platform badge, Videos / Pending, ⋮.

**Kya hua (DONE, pushed):**
- `app/widgets/charts.py`: `DonutChart` naya (square widget, filled segment paths, Instagram conical gradient, seams,
  `logo_rects()` - logo ring ki middle line par, corners ring ke andar, chhote segment par logo hide) + pure helpers
  `format_percent` / `platform_slices` / `donut_geometry` / `segment_angles` / `logo_rects`.
- `app/pages/dashboard.py`: `PlatformLegendRow` + `PlatformDistributionCard.set_items(items)` (donut left ~38 %
  centred, legend 62 %; 5 rows = compact). `CHART_HEIGHT` 162 (158 tha).
- `app/resources/icons.py`: `platform_logo(platform, size, color, knockout)` (white single-colour logos),
  `platform_color`, `PLATFORM_BRAND_COLORS`.
- `app/widgets/creators.py`: `CreatorGalleryCard` - `name` (display name, fallback @handle), naya `handle`,
  `followers_text(value, platform)` (Subscribers for YouTube), `handle_text`, niche tag slimmer, height 114.
  `RecentCreatorsCard` ab `RECENT_CREATORS` dikhata hai.
- `app/data/sample_data.py`: `RECENT_CREATORS` (5 fictional multi-platform demo creators). `CREATORS` same rakha (Recent
  Videos / Top Performing / doosre pages aur purane tests usi par).
- `theme.qss`: `RecentCreatorHandle`, `PlatformLegendName/Count` 14 px, `PlatformLegendEmpty`.

**Data note:** Dashboard pehle bhi aur ab bhi sample data (`PLATFORMS`, demo badge) se chalta hai - koi saved-DB
wiring nahi thi. Ab percentages counts se compute hote hain aur card `set_items()` se real counts le sakta hai
(wiring baqi - BACKLOG).

**Verification:** 20 modules, 248 tests OK (smoke 31, creator_picker 11, v123 11, v127 12, dashboard_layout 4,
v130 19, v134 7, v135-v140 76, v141_* 48, v142 5, v143 6, v144 4, v145 14). Real window `E:\ToolProjects\cmp_verify\verify140.py`
(temp CMP_DATA_DIR, sirf app widgets): 100 % max + restored, 125 % / 150 % max (QT_SCALE_FACTOR emulation) - logos ring
ke andar, legend squeeze nahi, label clipping nahi, maximized par scrollbar nahi. Shots `E:\ToolProjects\cmp_shots_v140\`.

**Pending / risks:** 150 % par Video Activity x-labels / Recent Videos 5th row ka clipping pehle se hai (v1.39.3 shots
mein bhi) - is change ka hissa nahi. Restored 1280 x 800 par 5th creator tile doosri row mein (pehle jaisa).

## LAST CHANGE - v1.39.3 Dashboard: Recent Videos + Top Performing Creators in one row (2026-12-13 ~03:20 PKT)

**Maqsad (owner voice note):** Dashboard par Recent Videos (left) aur Top Performing Creators (right) ek hi row mein,
tops / heights barabar, saaf spacing.

**Kya hua (DONE, pushed):** `app/pages/dashboard.py`: naya `videos_row` (QGridLayout, stretch 2 : 1) +
`_set_videos_row_columns` (page width >= 1240 design px -> ek row, warna stacked); `_set_insights_columns` ab sirf
Today's Tasks + Recent Activity (2 columns / stacked). `app/widgets/creators.py` `TopCreatorsCard` height 200.

**Verification:** test_v144_dashboard_row 4/4 + test_dashboard_layout 4/4; v130_responsive + v134_fit_window 26 OK;
smoke + creator_picker + v127 + v123 + v142 + v143 76 OK; v135-v140 76 OK; v141_* 48 OK. Real window
`E:\ToolProjects\cmp_verify\verify144.py`: 100 % max (ek row), restored 1280 x 800 (stacked - wahan 2/3 width mein
table ke columns poore nahi aate), 150 % max (ek row). Shots `E:\ToolProjects\cmp_shots_v1393\`.

**Pending / risks:** 150 % maximized par fit-window factor Recent Videos ki 5th row aur Video Activity chart ke x-labels
ko thoda kaat-ta hai (card height pehle jaisi; is change se nahi lagta - inferred, base par alag se check nahi kiya).
Restored window mein bhi ek row chahiye to owner bataye (table ko horizontal scroll ya kam columns chahiye honge).

## LAST CHANGE - v1.39.2 My Assets: Asset Details layout, Linked Creators grid, Quick Actions (2026-12-13 ~02:50 PKT)

**Maqsad (owner mockup):** Asset Details ke neeche khali padding khatam, Linked Creators 3 + 2 centred grid, Recent
Performance ko zyada jagah, Quick Actions = Open Asset | Link Creator + full-width Delete Asset.

**Kya hua (DONE, pushed):** sirf `app/widgets/assets.py` (+ `theme.qss` mein `AssetPerformanceCard` style):
trailing stretch hata, spare height Recent Performance card / chart ko; `LINKED_COLUMNS = 3` + `linked_grid_cell()`
(6 half-columns, short row centred); `delete_button` attribute; `monetize_button` / `edit_button` panel se hataye
(signals + page logic `toggle_monetization` / `edit_asset` rakhe; edit Basic Information "Edit" + right-click se).

**Verification:** test_v143_asset_details 6/6; asset_creator_photos + asset_import + asset_linked_picker +
youtube_sync 46 OK; assets_multiselect + v126 + link_creators + link_manage 36 OK; smoke + creator_picker + v127 +
v123 + v142 70 OK; v135-v140 76 OK; v141_* 48 OK. Real window `E:\ToolProjects\cmp_verify\verify143.py`: 100 % max /
restored / chhota window (andar scroll) + 150 % max. Shots `E:\ToolProjects\cmp_shots_v1392b\` (repo mein nahi).

**Pending / risks:** monetization ab sirf Edit Asset form se badalta hai (Quick Action button owner ke kehne par hata).

## LAST CHANGE - v1.39.1 Creators: category strip removed, niche / Favorites via Filter Creators (2026-12-13 ~02:30 PKT)

**Maqsad (owner mockup):** Creators page ke header ke neeche wali poori category chip strip ("All (N)", niche chips,
"Favorites") + uska horizontal scrollbar + extra gap hatao; Grid / List aur Creator Details header ke foran neeche,
tops aligned. Niche aur Favorites filter sirf Filter Creators (funnel) panel se.

**Kya hua (DONE, pushed):**
- `app/pages/creators.py`: strip ka sara code nikala (`_build_chips` -> `_build_active_filters` jisme sirf active-filter
  chips row bachi; `chip_scroll`, `category_buttons`, `favorites_button`, `set_category`, `set_favorites_only`,
  page-level `category` / `favorites_only`, `CreatorsViewState.category / favorites_only`, `refresh_counts` ke chip
  counts). Filtering ab sirf `advanced_filters` se (Main Niche = DB taxonomy `matches_main_niche`, Favorites =
  `favorites_only` -> `creator.favorite`). Funnel panel mein "Favorites / Favorite Creators Only" aur "Main Niche"
  pehle se the - Apply / Reset / Clear Filters / active chips / funnel active state sab un ko handle karte hain.
- `theme.qss` ke `CategoryChip` / `FavoriteChip` / `CategoryScroll` styles rakhe (Video Manager + My Assets use karte).

**Verification:** test_v142_creators_no_strip 5/5 + creator_selection + v123 = 27 OK; smoke + creator_picker + v127 +
v129_filter_taxonomy 64 OK; v135-v137 40 OK; v138-v140 36 OK; v141_* 48 OK. Real window
`E:\ToolProjects\cmp_verify\verify142.py` (repo ke bahar, sirf app widgets grab): 100 % max + restored, 125 % restored,
150 % max - strip nahi, gallery top == details top, gap 10-17 px. Shots `E:\ToolProjects\cmp_shots_v1392\` (repo mein nahi).

**Pending / risks:** test_v131 `test_x_click_does_not_navigate` hang (pre-existing). Niche filter ab DB taxonomy
mapping use karta hai (strip exact niche text match karti thi) - jaan boojh kar, funnel jaisa.

## LAST CHANGE - v1.39.0 App-wide icons and popup placement + Reports filters / date popover (2026-12-13 ~00:20 PKT)

**Maqsad (owner):** sahi platform logos / flags / icons har jagah; har dropdown / menu / submenu apne control se anchored
aur app / dialog ke bounds ke andar; Reports filters (logos / avatars), ek shared date popover, Top 5 thumbnails;
maximized + restored, 100 / 125 / 150 % par verify.

**Kya hua (DONE, pushed):**
- `app/widgets/popup_position.py` (naya): pure geometry (`dropdown_rect`, `submenu_rect`, `point_menu_rect`) +
  app-wide event filter `install(app)` (main.py) jo har QComboBox list aur QMenu ko anchor / flip / clamp karta hai;
  `mark_bounds(widget)` se panel bounds (Filter Creators). `theme.qss`: `combobox-popup: 0`, lime rows dark text.
  creator_filter / creator_picker / niche_filter isi helper par.
- Icons: `app/resources/icons.py` (platform / neutral / country pixmaps), `app/resources/flags.py` (code-drawn flags),
  `app/services/countries.py` (name / alias -> ISO). Platform logo har dropdown option + selected value, Creator
  Details row (logo value ke saath), forms, assets, link creators, imports. Instagram fallback hata -> Unknown.
- Reports: `app/widgets/report_controls.py` (naya) - `DateRangePopover` (header button + range field dono ke liye ek;
  purana CustomRangeDialog khatam), `MiniCalendar`, `ReportVideoThumb` (Top 5 real thumbnails), creator / asset menu
  icons. `app/pages/reports.py`, `app/widgets/reports.py`, `app/services/report_export.py`, `app/styles/reports.qss`.

**Verification:** test_v141_icons 16/16, test_v141_popups 18/18, test_v141_reports 14/14, creator_picker +
v123 22/22, v127 + smoke 43/43, v135 + v136 + v137 40/40, v138 + v139 + v140 + reports 48/48, asset modules
(asset_creator_photos, asset_import, asset_linked_picker) 24/24, assets_multiselect + v126 19/19, bulk_import +
bulk_import_v110 + link_creators 44/44, link_manage 8/8, video_import + downloader 24/24, test_v131 14/15 ok +
1 HANG (`test_x_click_does_not_navigate`) - PRE-EXISTING: wahi hang base 92964ab par bhi (git archive copy se
check kiya), is change se nahi. Real-window `E:\ToolProjects\cmp_verify\verify141.py` (repo ke bahar, sirf app ke
widgets grab, kabhi desktop nahi): maximized + restored x 100 / 125 / 150 % (QT_SCALE_FACTOR se emulate, Windows
display scaling asal mein nahi badla) - sab menus + dono popovers anchored, inside window, keyboard / Escape /
outside-click OK, Top 5 thumbs OK. Shots: `E:\ToolProjects\cmp_shots_v139\` (repo mein nahi).

**Pending / risks:** asli Windows 125 / 150 % display setting par owner ek dafa dekh le; test_v131
`test_x_click_does_not_navigate` hang (pre-existing) theek karna; full discover ab bhi test_v129 par atakta hai.

**Owner ko:** "Milestone pushed - SYNC_FROM_GITHUB.bat chalao, phir app restart."

## LAST CHANGE - v1.38.2 Profile browser shows the desktop web (Facebook desktop layout) (2026-12-12 ~08:30 PKT)
- Bug (owner screenshot): Creators > Open Creator Page showed Facebook (@absopretty) in the MOBILE layout
  (m.facebook.com-style header "<  Amanda B  search ...", grey cover, blue "Open app" bar).
- Root cause: `app/webview2_mobile.configure_mobile_emulation()` (main.py, for the Video Manager Reel preview) puts
  an iPhone `--user-agent` + `--force-device-scale-factor` into `WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS`. Those flags
  are PROCESS-WIDE: every QWebView of the app shares one WebView2 browser process, so the profile browser got the
  iPhone UA too. Order does not matter (same flags at every view creation).
- Why the dev PC showed desktop before: its WebView2 runtime (158.0.4370.61) IGNORES the environment variable
  entirely (also when set in the shell before python starts; the msedgewebview2.exe command line has none of the
  flags, `navigator.userAgent` = desktop, `devicePixelRatio` = 1). The owner's runtime honours it -> mobile.
  So behaviour depended on the runtime; it is now deterministic.
- Fix (option a, per-view user agent): Qt WebView 6.11 exposes `QWebView.setHttpUserAgentString`
  (= `ICoreWebView2Settings2.UserAgent`, per view, applied when the controller is created; overrides the process
  default). New in `app/webview2_mobile.py`: `desktop_user_agent()` (Windows Edge UA with the installed runtime's
  major version from the EdgeUpdate registry `pv`, fallback 131), `apply_user_agent(view, agent)`.
  `app/widgets/profile_browser.py` `_start_load`: the new view gets the desktop UA before its about:blank boot load
  (all platforms in that view are desktop now). `app/instagram_session.py` `InstagramSession.browser()`: the Reel
  preview view gets `MOBILE_USER_AGENT` per view, so it stays mobile even on runtimes that ignore the flags.
  `configure_mobile_emulation()` itself is unchanged (still sets the flags; scale factor stays process-wide).
- Device scale: `--force-device-scale-factor` cannot be set per view. On runtimes that honour it the profile browser
  renders at that factor (290 x system scale / 390, e.g. 0.93 at 125 %), i.e. slightly smaller text and MORE CSS px,
  so the desktop layout fits the ~1150 px centre area even better. On the dev PC it is ignored (dpr 1, 1506 CSS px).
- Files: `app/webview2_mobile.py`, `app/widgets/profile_browser.py`, `app/instagram_session.py`; new
  `tests/test_v140_profile_browser_desktop_ua.py` (7).
- Tests (offscreen, fresh temp CMP_DATA_DIR each): test_v140 7/7, test_v139 9/9, test_v138 20/20, test_v137 14/14,
  test_v135 11/11, test_smoke 31/31, test_v133_grid_inline_playback 7/7, test_v124_video_media 14/14,
  test_platform_sessions 17/17. Full discover NOT run (known v129 stall).
- Real-app check: `E:\ToolProjects\cmp_verify\verify140.py before|after` (real MainWindow + WebView2 + main.py's
  flags, DB/settings COPY, owner's cookies imported like Settings, separate WebView2 profile CmpVerify140; order:
  Video Manager preview FIRST -> Facebook -> Instagram -> preview again). Because the dev PC runtime ignores the flag,
  `EXP_OWNER_UA=1` emulates the owner's runtime (the profile view starts on the iPhone UA). Before: Facebook = the
  owner's mobile page with "Open app" (reproduced exactly). After: Facebook = www.facebook.com desktop layout, logged
  in (top nav + search, cover, Subscribe / Follow, All / About / Reels / Photos tabs, Contact info + Posts columns);
  Instagram = desktop layout, logged in (left icon rail, profile header, grid); Video Manager preview UA = iPhone
  before and after the profile pages. Temp cookie copies + test profiles deleted afterwards.
- Owner: run SYNC_FROM_GITHUB.bat and restart the app. Facebook / Instagram / YouTube / TikTok in Open Creator Page
  now show the normal desktop site; the Video Manager Reel preview stays the phone view.

## LAST CHANGE - v1.38.1 Profile browser uses the saved Facebook / Instagram session (2026-12-12 ~07:00 PKT)
- Bug (owner screenshot): Open Creator Page showed "Login required" for Facebook (@absopretty) and Instagram creators
  although live cookies were saved in Settings > Platform Accounts. Not a false positive: the pages really loaded
  logged out. Cookies WERE stored (facebook: 11 cookies incl. c_user / xs, domain ".facebook.com"; instagram: 11
  incl. sessionid / ds_user_id, saved by `instagram_auth` WITHOUT a domain) and `load_cookies` was asked for the
  right keys ("facebook" / "instagram").
- Root cause 1 (Instagram, always): cookies without a domain were handed to `QWebView.setCookie` as "instagram.com".
  WebView2 treats a domain without the leading dot as a HOST-ONLY cookie, so www.instagram.com never received
  sessionid (document.cookie on the page showed only csrftoken / wd) -> logged-out page + "Log in" dialog.
  Fix: `profile_browser.cookie_domain()` -> always a domain cookie (".instagram.com", ".facebook.com", ...) when the
  saved domain is missing or the bare platform domain; explicit sub-domains are kept.
- Root cause 2 (Facebook, ~50 % of opens): on the FIRST open the QWebView was created, cookies set and the profile
  navigated in the same tick. WebView2's AddOrUpdateCookie is asynchronous and raced the first page request; Facebook
  then answered logged out and deleted c_user / xs (a plain reload did not recover). Measured on the real WebView2:
  4 of 9 fresh opens failed before, 6 of 6 succeeded after.
  Fix: a new view first loads about:blank (boot), the cookies are set when that load reports back (or after
  `WARMUP_TIMEOUT_MS` = 4 s), and the profile loads `COOKIE_SETTLE_MS` = 400 ms later (`_start_load` -> `_warmed` ->
  `_navigate` -> `_load_target`). An existing view re-applies the cookies and loads after the same settle delay.
  Opening another creator while booting loads only the latest; Back during boot loads nothing.
- Mobile UA: not the cause. With the session, www.facebook.com/<page> stays on www (no m.facebook.com / login
  redirect). The PAGE_STATE_JS detection was correct in every run (password form only on the logged-out page).
- Files: `app/widgets/profile_browser.py`; tests: new `tests/test_v139_profile_browser_session.py` (9), updated
  `tests/test_v138_profile_browser.py` (fake view finishes about:blank like WebView2, settle delay 0, page loads
  checked without the boot load).
- Tests: test_v139 9/9, test_v138 20/20, test_v137 14/14, test_v135 11/11 (fresh CMP_DATA_DIR; a reused old temp
  dir double-counts videos), test_platform_sessions 17/17, test_smoke 31/31. Full discover NOT run (known v129 stall).
- Real-app check (real MainWindow + WebView2, DB copy `E:\ToolProjects\cmp_verify\db_copy_139` + settings.ini there,
  owner's cookies imported with `platform_sessions.save_cookies` like Settings, separate WebView2 profile):
  `E:\ToolProjects\cmp_verify\verify139.py` -> `E:\ToolProjects\cmp_verify\shots_139\`: Facebook @absopretty
  logged in (avatar, 146K followers, own account menu) and Instagram @safro_fades logged in (posts / followers /
  "Followed by ..."). Temp cookie copies and the test WebView2 profiles were deleted afterwards.
- Owner: run SYNC_FROM_GITHUB.bat and restart the app. Saved cookies stay valid (no re-import needed) unless
  Facebook already logged that session out; if Facebook still shows the login card once, export fresh cookies and
  Save them again in Settings > Platform Accounts.

## LAST CHANGE - v1.38.0 In-app creator profile browser (2026-12-12 ~05:20 PKT)
- Creators > Creator Details > "Open Creator Page" no longer launches the default browser: the centre Grid / List area
  (only) becomes a browser card (`CreatorsPage.center_stack`: `gallery_panel` | `profile_browser`); header, niche
  chips and Creator Details stay. Bar: "Back to Creators", read-only URL bar (lock + domain), Refresh (reloads the
  CURRENT page), Open External (CURRENT page URL via `QDesktopServices.openUrl`).
- Reuses the existing native Qt WebView2 integration (`PySide6.QtWebView.QWebView`, `QT_WEBVIEW_PLUGIN=webview2`,
  same plugin check `instagram_session.find_native_webview2_plugin` and WebView2 profile as the Video Manager preview).
  Same surface rules as `video_preview.FocusVideoPreview`: QWebView created lazily on the first open; its native
  container is a child of the top-level window, never hidden, moved onto the viewport when the page is shown and parked
  1x1 px on the window's bottom edge otherwise (states, Back, other pages, Advanced Filter panel open).
  No QtWebEngine. Offscreen sessions refuse to create a WebView2 (tests use a fake view via `view_factory`).
- Saved sessions (Settings > Platform Accounts, `platform_sessions.load_cookies`) are handed to the view with
  `setCookie` in memory before load (never logged / stored).
- URLs: new `app/services/profile_urls.py` (`resolve_profile` / `resolve_creator`): saved profile URL validated per
  platform (host + profile path, https), else built from platform + username ONLY when `platforms.platform_key` confirms
  the platform, else error card. `login_required_url` (instagram accounts/login + challenge, accounts.google.com,
  tiktok /login, facebook /login + /checkpoint).
- States (`app/widgets/profile_browser.py`): Loading card -> Ready (on WebView2 "succeeded", or after 12 s) ->
  page inspection at 1.2 s / 5 s (`PAGE_STATE_JS`: password form, Instagram logged-out "Log in" dialog without the
  ds_user_id cookie, "page isn't available") -> Login required / Page error cards, each with Open External (+ Try Again,
  + "Sign in here" to show the platform's sign-in page inside the app).
- Back to Creators restores `CreatorsViewState` (Grid/List mode, search text, niche chip, favorites, advanced filters,
  page, page size, scroll, selected creator, details open). Changing search / chip / filters / view WHILE the browser
  is open returns to the gallery with the new results (snapshot dropped). Deleting the browsed creator closes it.
- Files: new `app/services/profile_urls.py`, `app/widgets/profile_browser.py`, `tests/test_v138_profile_browser.py`;
  changed `app/pages/creators.py`, `app/styles/theme.qss` (ProfileBrowser* objectNames),
  `tests/test_v135_creator_details_pagination.py` (Open Creator Page now opens the in-app browser).
  `app/widgets/creator_details.py` unchanged (its existing `openRequested` signal is reused).
- Tests: test_v138 20/20; test_v135 11/11; test_v137 14/14; test_v130_responsive 19/19 (~280 s, same as baseline);
  test_smoke 31/31; combined creators run (smoke, selection, picker, v123, quick add, v131, link creators,
  v137, v135, v138) 145/145 OK. Full discover NOT run
  (known v129 stall).
- Real-app check (real WebView2, DB COPY `E:\ToolProjects\cmp_verify\db_copy_browser`):
  `E:\ToolProjects\cmp_verify_browser.py prep|run` -> `E:\ToolProjects\cmp_verify\browser_shots\`.
  Instagram without a saved session -> Login required card (expected); YouTube @mrbeast renders live; Refresh /
  Open External (logged, not launched) / Back (List, search "a", page 2 of 6/page, scroll 141, selection) verified.
- Limits: the app-wide WebView2 flags from `webview2_mobile.py` (iPhone user agent, device scale factor) apply to this
  browser too, so Instagram / TikTok get their mobile layout; no back/forward history buttons (Back = Creators);
  the browser state is not remembered after a restart.

## LAST CHANGE - v1.37.0 Creator platform badges (2026-12-12 ~04:40 PKT)
- Bug: every creator showed the Instagram badge (CreatorAvatar hard-coded `instagram_badge`, `Creator.platform`
  defaulted to "Instagram"). Fix: one helper `app/services/platforms.py` (normalize aliases -> profile URL -> "" unknown)
  + `artwork.platform_badge()` / `icons.platform_pixmap()`; used by Grid / List cards, Dashboard recent creators,
  Creator Details header badge + Basic Information Platform row, Add / Edit dialog preview.
- Files: new `app/services/platforms.py`, `tests/test_v137_platform_badges.py`; changed `app/widgets/avatar.py`,
  `app/widgets/creator_cards.py`, `app/widgets/creators.py`, `app/widgets/creator_details.py`,
  `app/pages/creator_dialog.py`, `app/resources/artwork.py`, `app/resources/icons.py` (+ `globe`),
  `app/storage/creator_store.py` (normalize on read, canonical label on write, normalized duplicate check),
  `app/data/sample_data.py` (default platform "", demo keeps Instagram), `app/services/creator_photos.py`.
- No DB migration: old values ("yt", "IG", "", ...) are normalized on read; the row is rewritten only when edited.
- Unknown platform: neutral grey globe badge + "Unknown"; Edit dialog opens with a blank Platform and Save asks for one.
- Not changed (out of scope): Video Manager `pages/videos.py` creator options still use `creator.platform or "Instagram"`.
- Verify script: `E:\ToolProjects\cmp_verify_platform.py prep|shoot|verify` (copy DB only).

## LAST CHANGE - v1.36.0 Video Manager clipboard import (2026-12-12 ~00:50 PKT)
- Files: new `app/services/clipboard_import.py`, `app/widgets/import_state.py`, `tests/test_v136_clipboard_import.py`;
  changed `app/pages/videos.py`, `app/widgets/reels_grid.py`, `app/widgets/video_table.py`,
  `app/services/video_media.py`, `app/data/video_data.py`, `app/styles/theme.qss`.
- Entry: `VideosPage.import_from_clipboard(text=None)`; shared `page.clipboard_import`; `page.retry_import(id)`.
- Limits: in-flight/failed cards sit above page 1 (not counted until saved); failed cards can't be dismissed (gone on
  restart); after restart an empty count shows 0 (store keeps 0); importer lives on the Video Manager page.
- Instagram "not found" is reported as "asked for a login" (existing error mapping).

## LAST CHANGE - v1.35.1 Creator Details panel polish (2026-12-11 ~21:00 PKT)
- Files: `app/widgets/creator_details.py`, `app/styles/theme.qss`, `app/pages/creators.py` (Details scroll area
  top-aligned), `tests/test_v135_creator_details_pagination.py`.
- Header 80 px DP + badge, compact Active/@username/niche stack; stats grid with equal columns and dividers.
- Gaps fixed compact (`GAP_BASES`); card capped to natural height (no stretched gaps on tall windows).
- Known: full `unittest discover` stalls in `test_v129_filter_taxonomy...test_cascade_reads_db_names_and_saved_video_links`
  (Video Manager, unrelated to this panel) - investigate next. Panel module passes 11/11.
- Next steps: check at 125%/150% Windows scale; look at the v129 test stall.

## CURRENT STATE — 2026-12-11 19:20 PKT (wrap-up handoff, low usage) — READ THIS FIRST

**Maqsad:** Creator Manager Pro — a Windows desktop app (Python / PySide6) to track creators across Instagram,
TikTok, YouTube and Facebook, manage their videos and assets, and analyze them with Gemini, built to the owner's mockups.

**Where**
- Machine: owner's Windows PC `Team_Hunters_Workstation` (reached by Hark through MCP "mypc" = Desktop Commander,
  tunnel URL changes when the trycloudflare tunnel restarts; fixed ngrok option in `D:\agent2_tunnel\START_AGENT2_NGROK.bat`).
- Repo: github.com/novaaurora291-ops/Creator-Manager-Pro (private), pushed as `novaaurora291-ops`.
- Latest commit: `fbf30b5` = v1.35.0 (2026-12-11 18:49 PKT). origin/main AND origin/feat/creator-details-pagination both = `fbf30b5`.
- Main clone: `E:\ToolProjects\Creator Manager Pro` (branch main). Worktree: `E:\ToolProjects\cmp_wt_reels`
  (branch `feat/creator-details-pagination`, clean). Python: main clone `.venv`.
- No passwords or keys in this file. Cookies / sessions live in the app's Settings > Platform Accounts storage.

**Owner's standing rules (as given across sessions)**
- Match the owner's mockups exactly; verify on the REAL screen (visible window, temp demo data, 2-3 s pauses) + screenshots.
- Tests offscreen with a temp `CMP_DATA_DIR`; the real creators.db / user data is READ-ONLY during tests.
- Commit explicit paths only (never `git add .` / `-A`). Each release: bump version + CHANGELOG, HANDOFF,
  NEXT_AGENT_PROMPT, BACKLOG, PROJECT_GUIDE; push to main; remove finished worktree + local branch.
- PowerShell 5 on the PC: use `;`, not `&&`.

**Done since the older sections below (all committed + pushed, nothing uncommitted)**
- v1.32.0 Reels Grid (97f1bd5) · v1.33.0 Grid inline card playback (3ea2b2d) · v1.34.0 Auto (fits window) sizing,
  pages fit a maximized window (e7e666f) · v1.35.0 Creator Details panel fills column + real library videos,
  Video Manager compact bottom-left pagination shared by Grid/List (fbf30b5). Details: CHANGELOG.md.

**Uncommitted / half-done:** none. Both checkouts clean at wrap-up. Main clone was 12 commits behind origin
(only needs `git pull --ff-only`; nothing local to lose).

**Verification**
- PASS (per the v1.35 commit): new `tests/test_v135_creator_details_pagination.py` (11 tests) and updated test_v132.
- NOT re-run in this wrap-up: full PC suite, real-screen screenshots of v1.33–v1.35 vs mockups,
  125% / 150% Windows scaling, real-network thumbnails.

**Pending, by priority**
1. Re-run full PC test suite on `fbf30b5`; fix any FAIL.
2. Visual check of v1.33–v1.35 against the owner's mockups (real screen, screenshots).
3. Instagram session keeps expiring (Dec 6, 8, 9): dedicated Chrome profile with one manual IG login (like Gemini Web Chat) — offered, owner not yet answered.
4. P2 BACKLOG: hide/remove the 32 demo videos once real imports are used (owner decides).
5. Remaining P3 items in BACKLOG.md (remember page size / filters after restart, creator-ID link for imported videos, etc.).
6. Clean up: remove worktree `E:\ToolProjects\cmp_wt_reels` + local branch once main clone is pulled.

**Risks / known issues**
- Tunnel URL changes on restart (trycloudflare) -> the MCP key must be re-saved for the new host.
- IG cookies expire -> Instagram fetch/photo refresh fails ("session may be limited", HTTP 302).
- yt-dlp needs regular `pip install -U yt-dlp`; DASH-only sources play without audio in the in-panel player.

**Next agent's exact first step**
```
cd "E:\ToolProjects\Creator Manager Pro"; git pull --ff-only; .\.venv\Scripts\python -m unittest discover -s tests -v
```
Then open `AGENTS.md` -> this file -> `NEXT_AGENT_PROMPT.md` -> `BACKLOG.md`.

---

## Reels Grid v1.32.0 - MERGED to main 2026-12-11 06:05 PKT (was: Reels Grid WIP (v1.32.0)) — branch `feat/reels-grid`, merged to main on owner's request (2026-12-11 ~06:05 PKT). Done since WIP: rebased on 916f116, narrow fix (MIN_CARD_WIDTH 280 via ui_scale), no clipped card text under ui_scale; test_v132 15/15 + test_v130_responsive 19/19 on PC. Still open: screenshots vs mockup, real-network thumbnails, 125%/150% Windows scale

**Maqsad (goal):** Video Manager ko owner ke mockup (`image-38c664dd2227.webp`) jaisa Reels Grid view dena — default
Grid with 9:16 portrait video cards, aur purani table List View ban jaye, ek Grid | List toggle se.

**Where**
- PC folder (worktree): `E:\ToolProjects\cmp_wt_reels`, branch `feat/reels-grid` (pushed to origin).
- Repo: github.com/novaaurora291-ops/Creator-Manager-Pro
- Base SHA: `1e66160` (v1.31.0). First WIP commit: `e50630c`; this docs update is the next commit on the branch.
- origin/main is now `916f116` (responsive / HiDPI v1.30.0 on top of v1.31.0). NOT rebased yet (on purpose, to avoid a
  half-done rebase at wrap-up).
- Main clone `E:\ToolProjects\Creator Manager Pro` not touched (only git fetch / worktree add). Python: main `.venv`.

**Owner's key rules (as given)**
- Grid = default view; Video Details panel closed at start so the grid uses full width.
- Rounded two-button toggle right next to "Search videos...": left 4-square Grid icon, right List icon; active =
  lime green, inactive = white. Existing table = List View.
- 4 equal columns on desktop, thumbnails always 9:16; fewer columns on a narrow window or when Details is open.
- Click thumbnail or its Play -> that exact video's Video Details + player; closing restores view + scroll position.
- Top-left platform tab: 28x28 px, border-radius 12px 0 10px 0, background rgba(0,0,0,0.55), centred 14px brand
  logo of the real source platform (Instagram / TikTok / YouTube / Facebook, neutral fallback). Top-right white
  Reels icon. Centre dark translucent circle + white Play.
- Bottom overlay on dark gradient: line 1 Views + Likes with icons (3M, 11.7K) -> line 2 creator DP 20x20 circle,
  1.5px solid white border, cover-cropped, HiDPI-crisp, 6px gap, @username (missing/broken DP -> initials circle;
  long handle elides "…" + tooltip; no linked creator -> stored handle) -> line 3 "Niche · Reel Type" from records.
  Never placeholder numbers/handles.
- White footer: Download Status + Upload Status pills, then Play, Download, Favorite (star, filled), 3-dots — same
  handlers as the List View; 3-dots = the table's row menu.
- Switching views keeps search, filters, page (and selection where sensible). Lazy loading, smooth at 50 rows/page.
- Visual checks on the REAL screen (visible window, temp demo data, 2-3 s pauses), screenshots to
  `C:\Users\Public\cmp_v132_shots\`. Tests offscreen with a temp CMP_DATA_DIR. Real creators.db / user data READ-ONLY.
- Commit explicit paths only (never `git add .` / `-A`). On release: v1.32.0 + CHANGELOG, HANDOFF, NEXT_AGENT_PROMPT,
  BACKLOG, PROJECT_GUIDE; push to main; then remove worktree + local branch.

**Done (all committed on feat/reels-grid, nothing uncommitted)**
- `app/widgets/reels_grid.py` (new): `ViewModeSwitch`, `ReelsGridView` (pooled cards, 4 cols / 3 with Details,
  lazy thumbnails near the viewport), `ReelCard`, `ReelThumbnail`, `PlatformTab`, `ReelOverlay`, `CreatorDot`,
  `StatusPill`, `ReelThumbnailProvider` (v1.24 loader + own portrait cache `<key>_9x16.jpg` 432x768), Lucide icons
  drawn in code (ISC).
- `app/pages/videos.py`: toggle next to search; `view_stack` (grid | table) above shared pagination; Grid default,
  Details closed (`selected_video_id=None`); view saved in settings key `video_manager/view_mode` (ini in
  CMP_DATA_DIR when set); only the visible view builds widgets; card actions chained to the table's own signals;
  `show_row_menu`, `toggle_favorite`, grid scroll remember/restore around Details; "Back to Grid"/"Back to List";
  saved videos link to creators case-insensitively ("@" optional); unlinked videos no longer get a fake "Instagram".
- `app/widgets/video_table.py`: `favoriteRequested` signal + `row_menu()` (adds Add to / Remove from Favorites).
- `app/storage/library_store.py`: `videos.favorite` column (idempotent ALTER migration) + `VideoRecord.favorite`.
- `tests/test_v132_reels_grid.py` (new, 14 tests).

**Verification**
- PASS: `tests.test_v132_reels_grid` 14/14 on the PC (.venv, offscreen, temp CMP_DATA_DIR) and in Linux.
- PASS (Linux sandbox only): test_v123/v124/v125/v127/v129, video_import(+downloader), assets, creators, reports,
  link, quick_add, v126, v131, youtube_sync, bulk_import, platform_*. (Linux-only env failures, also on old main:
  test_smoke gemini chrome, test_excel_sync template.)
- NOT FINISHED: full PC suite was stopped at wrap-up (~390 log lines, no FAIL/ERROR seen) -> must be re-run.
- PASS: py_compile of all 5 edited Python files on the PC.
- Real-screen demo PASS (visible window, temp data, 2.6 s pauses, script `C:\Users\Public\cmp_v132_shots\live.py`):
  grid 1920x1080 + maximized 4 per row; search "Reel #" + Upload Pending; page 2; List and back (same page / ids);
  thumbnail click -> same video in Details (3 cols); Back -> 4 cols + scroll 640 restored; Favorite / Download /
  3-dots in grid and list; narrow window; missing/broken DP -> initials; long handle elided + tooltip.
  Screenshots `C:\Users\Public\cmp_v132_shots\v132_01..15_*.png` — NOT yet visually compared with the mockup.
- Not tested: real network thumbnails (demo was offline), on top of v1.30.0 scaling, a 125%/150% Windows scale.

**Pending, by priority**
1. Rebase onto origin/main `916f116` (v1.30.0 heavily edits `app/pages/videos.py`, `video_table.py`,
   `video_thumbs.py`, `avatar.py`, adds `app/ui_scale.py`): keep BOTH sides; use `app/ui_scale.py` tokens for card /
   tab / DP / footer sizes where they fit.
2. Fix narrow layout bug: at a 1120 px window the grid still made 4 columns of 230 px -> raise `MIN_CARD_WIDTH` in
   `reels_grid.py` (~280) or cap columns by width; re-check compact footer pills.
3. Pull screenshots (sandbox helper `work/v132/pullshot.py`), compare with the mockup, tune overlay fonts / footer.
4. Full suite on PC: `python -m unittest discover -s tests` (offscreen, temp CMP_DATA_DIR, detached, ~16+ min).
5. Re-run the real-screen demo after the rebase (update `ROOT` in live.py if needed).
6. Release v1.32.0: CHANGELOG, HANDOFF, NEXT_AGENT_PROMPT, BACKLOG, PROJECT_GUIDE; explicit-path commit;
   `$env:GIT_TERMINAL_PROMPT=0; git push origin HEAD:main`; then `git worktree remove` + delete local branch.

**Risks / known issues**
- Rebase conflicts expected in `videos.py` / `video_table.py`.
- Narrow window column count (item 2).
- List View Favorite only in the row 3-dots menu (no star column).
- Pills say "Download pending" / "Upload pending" (mockup wording), "Pending" on cards < 300 px.
- Built-in demo rows have no media -> cartoon placeholder on their cards.
- New DB column `videos.favorite` is added automatically when the real app opens creators.db (normal migration).

**Next agent's first command**
`cd E:\ToolProjects\cmp_wt_reels; git fetch origin; git status; git rebase origin/main`

## Current state
- Complete PySide6 desktop UI: Dashboard, Creators, Video Manager, My Assets, Settings > Platform Accounts.
- Excel Sync (v1.7.0) and Reports (v1.4.0) are real. Other Settings tabs are disabled ("Not included in this UI milestone").
- Creators are stored permanently in SQLite (`creator_store`); My Assets shows saved assets from `library_store` (v1.8.0)
  above the in-memory demo assets; Video Manager still shows in-memory demo data.
- My Assets > Add Asset (v1.8.0): Auto Import (links -> real fetch -> Gemini niche/country -> Detected Assets table ->
  Save only Ready rows) + Manual Add (original form).
- My Assets multi-select (v1.11.0): drag box / Ctrl+click / checkbox on selected cards, right-click Select All /
  Unselect All / Delete Assets (N). Single and bulk delete share `AssetsPage._delete_assets`; deleted demo assets stay
  deleted after restart (`library_store` table `deleted_demo_assets`).
- Add Creator has a bulk **Auto Import** tab (v1.6.0, layout rebuilt to the owner's mockup in v1.10.0): URL Queue card
  (text box + Paste List / Import File / Clear / Add to Queue + queued URL list) | Import Results table + Import Settings
  (Saving mode) and Gemini Analysis (Gemini AI analysis, Headless mode) cards -> persisted queue with parallel workers,
  Pause / Resume / Stop / Retry Failed / Save All, restart resume.
- Instagram reel preview works through native WebView2 with imported cookies (lazy browser creation fix in place).
- Settings > Platform Accounts (v1.9.0, owner's mockup): header Cookie Help + Test All Connections, 2x2 cards with brand
  logos, status line + pill, always-visible Credential Setup (Paste Cookies / Import File / Clear / Test / Save), Gemini AI
  bar below. All four platforms save (DPAPI-encrypted), clear and test cookie sessions (`platform_sessions.py`).
- Live 2026-12-06 (fresh owner cookies saved into the real app storage): Instagram, TikTok, YouTube, Facebook all
  Connected; Gemini Web Chat signed in.
- Floating window frame: rounded corners + separate soft shadow window (latest change before GitHub import).
- Download / upload / Excel import buttons only change in-memory status or show demo messages.
- `RUN_APP.bat`: double-click launcher (creates `.venv` + installs requirements on first run, starts the app with `pythonw`, no console).

- My Assets YouTube sync (v1.12.0): saved YouTube assets store a Channel ID; details > Recent Performance has Sync Now
  (public RSS, 15 latest uploads), Last Sync + source, per-video title / publish date / views (— when missing), dated
  snapshots in `video_snapshots`, Stale on failure (old data kept), 24h gain once two counts ~24 h apart exist.

- My Assets Link Creators (v1.13.0, redesigned v1.20.0): details Manage / Link Creator and right-click "Link Creator"
  open the "Manage Linked Creators" dialog (tabs All / Linked (N) / Available, row + bulk Link / Unlink, saved at once).
- Creators multi-select (v1.20.0): drag box / Ctrl+click / right-click Select, Unselect, Select All, Unselect All,
  Link to Asset (pick one saved asset; group or single target; duplicates skipped; My Assets refreshes at once).
- Video Manager Import Excel (v1.19.0, polished v1.21.0): downloader export headers, 3M / 11.7K counts, Profile +
  Platform creator match, editable mapping, duplicates skipped; imported videos live in `library_store.videos`.
  v1.22.0: "Assign unmatched" is a searchable creator picker (name / @handle, avatar + platform badge, keyboard,
  selection by creator ID).
- v1.23.0: Creators has a pagination bar centred under the cards grid (counter "Showing 1–30 of 34 creators",
  Prev / Next, lime active page, "30 / page" selector; back to page 1 on search / filter / page-size change).
  Video Manager "All Creators" is a multi-select dropdown (search, checkbox + serial + avatar/badge + @username,
  OR filter, ticks kept across searches, "All Creators" resets).
- v1.24.0: Video Manager thumbnails are real (local-file frame or platform thumbnail, disk cache, async, Play icon on
  each thumbnail), checkbox column fixed (40 px, equal centred 18 px boxes), and Video Details plays the video inside
  the panel (local file, else yt-dlp stream with the saved platform cookies; Instagram fallback = old Reel preview).
- v1.25.0: Video Details player has a translucent overlay control bar (Play/Pause, time, lime seek bar, total, mute +
  volume, Expand / Collapse; no Stop), a working seek bar (click = jump, drag = scrub), Expand inside the panel (details
  hidden, header + Back to List kept, same media = position / state kept) and an idle poster with the selected video's
  real blurred thumbnail + Play icon + "Play Video" only.
- v1.26.0: My Assets cards have no 3-dot button; selected cards show a lime border + lime checkbox (top-right); the
  right-click menu is Select All / Unselect All / Open Asset / Edit Asset / Link / Unlink Creator / Delete Assets (N)
  with icons and two dividers; Open / Edit are disabled at 40 % when 2+ cards are selected; Link / Unlink works on all
  selected assets.
- v1.27.0: Video Manager "All Niches" is a cascading menu (icons, pale-lime hover, Hair & Beauty sub-niche flyout,
  heights clamped to the app window); sub-niche pick filters + syncs the All Sub-Niches control both ways. Niches,
  sub-niches and icons come from one module: `app/data/niche_taxonomy.py::get_taxonomy()`.
- v1.29.0: niche taxonomy lives in the database (10 main niches, 83 sub-niches, Lucide icons; `taxonomy_store`
  seeds + migrates idempotently, original niche texts untouched). Filter Creators panel rebuilt to the owner's mockup
  (Audio Type / Country | Platform / Favorites | Main Niche rows, searchable two-column Sub-Niches list with icons and
  live counts). Creators and Video Manager use the same DB mapping.
- v1.31.0: My Assets > Asset Details > Linked Creators: each avatar has a circular "×" badge (top-right, tooltip
  "Unlink @handle") -> confirm "Unlink @creator from this asset?" Cancel / Unlink (saved at once, counts / card
  refresh, creator kept); avatar or @handle click opens that creator in Creators (right page, selected, details open).
- 2026-12-10: the owner's Instagram TEST account cookies were saved into the real Platform Accounts settings
  (Connected); settings backup in `<data dir>/settings_backups/settings_before_v124_ig_cookie_20261210_183322.json`.

- v1.30.0: responsive / HiDPI layout - one shared UI scale (`app/ui_scale.py`), fluid base font,
  Settings > Interface size zoom (removed in v1.41.0), balanced grids, min window 900 x 640 (v1.41.0: 1680 x 960
  capped to the screen), sharp HiDPI icons.

## In progress / queue
- Bulk import live E2E done (v1.6.0, see below). 3 rows failed only on Gemini Web Chat errors and wait in the queue
  for Retry Failed once Gemini works again (owner: Re-login in Settings or add a Gemini API key).
- Instagram cookies were refreshed 2026-12-06 (Connected): the earlier failed Instagram rows (bulk queue / Add Asset)
  can now be retried with Retry Failed — not run yet.
- Next P1: wire the Video Manager page to `library_store` (My Assets done in v1.8.0).
- Creators Auto Import queue footer shows the latest failure reason (v1.8.1, done).
- Add Creator > Auto Import mockup layout (v1.10.0, done). Live check: Instagram fetches failed "session may be limited"
  (Instagram session check answered HTTP 302 on 2026-12-06 ~22:00 PKT) — owner: Test Instagram in Settings, refresh
  cookies if it is not Connected, then Retry Failed.

## Last change — v1.31.0 Asset Details Linked Creators: unlink "×" + open creator (2026-12-11)
- Owner request (mockup `image-6f01eaaa049a.webp`; its 3-dot card buttons ignored on purpose, removed in v1.26): "×"
  badge on each linked creator avatar with an app-style confirm, live + persisted unlink; avatar / @handle opens the
  creator's profile in Creators (page it, select it, open details); "×" must not navigate; Manage unchanged.
- Files: `app/widgets/assets.py` (`UnlinkBadge`, `LinkedCreatorTile`, `UnlinkCreatorDialog`, `AssetDetailsPanel`
  signals + `_creator_tile`), `app/pages/assets.py` (`openCreatorRequested`, `confirm_unlink_creator`, signal wiring),
  `app/pages/creators.py` (`find_creator`, `show_creator`, `_scroll_to_card`), `app/main_window.py`
  (`creators_page` / `assets_page`, `open_creator_profile`), `app/styles/theme.qss` (v1.31.0 block), new
  `tests/test_v131_linked_creators.py` (15 tests).
- Verified ON THE REAL SCREEN (visible maximized window 2560x1400, temp demo data: 34 creators, asset "The Legend
  Barber" linked to @bussinchat + @besthaircuts, ~2.6 s pauses): hover "×" (tooltip), "×" -> dialog -> Cancel (still
  2), "×" -> Unlink (DB "@besthaircuts", "Linked Creators (1)", "1 creator", card updated, 34 creators kept), click
  @besthaircuts -> Creators page 2/2, @besthaircuts selected + details open. Screenshots
  `C:\Users\Public\cmp_v131_shots\v131_*.png`.
- Tests: full suite 353 tests, 353 passed, 0 failed, 0 skipped (`python -m unittest discover -s tests`, offscreen, fresh temp CMP_DATA_DIR; real data not touched).
- Note: built in worktree `cmp_wt_linked` in parallel with the responsive / HiDPI branch (v1.30.0).

## Previous change — v1.30.0 Responsive / HiDPI layout (2026-12-11)
- Owner request: the app must look right on any monitor / Windows display scale, from the 900 x 640 minimum window
  to 4K, without clipped text.
- Files: new `app/ui_scale.py`, `tests/test_v130_responsive.py`; edited `main.py`, `app/main_window.py`,
  `app/pages/{dashboard,creators,videos,assets,settings,creator_dialog}.py`,
  `app/widgets/{creators,video_table,video_thumbs,avatar,bulk_import,gemini_bar}.py`, `app/resources/{icons,artwork}.py`,
  `app/styles/theme.qss` (FilterComboBox padding), `tests/test_smoke.py` (platform cards 4-in-a-row on wide windows).
- How: sizes in code / QSS are design px; `ui_scale` turns the window width into one factor (clamp(13px, 0.85vw, 18px)
  / 13 x user zoom) and rescales QSS + widget sizes; Qt handles Windows DPI (PassThrough). New page code: breakpoints
  with `ui_scale.design_width()`, sizes set in code with `ui_scale.px()`, widgets sized by hand get
  `ui_scale.set_no_scale()`.
- Filter Creators panel (`app/widgets/advanced_filter.py`): width in design px (350-390) via `ui_scale.px`, re-fits
  on `UiScaler.changed`. v1.31 Linked Creators tiles (`app/widgets/assets.py` `LinkedCreatorTile._fit`, `UnlinkBadge`)
  likewise (avatar, x badge, host; opted out of the automatic scaling with `set_no_scale(..., "all")`).
- Released after v1.31.0 (rebased onto it); CHANGELOG keeps 1.31.0 above 1.30.0.
- Verified on the real screen (temp demo data) at 900 x 640 with QT_SCALE_FACTOR 1.5 / 2, at 1920 x 1080 (100 %) and
  maximized (2560 x 1440 monitor): My Assets, Settings (incl. Gemini bar), Filter Creators panel - no clipping. Not tested: dragging the window between two real monitors
  with different DPI.

## Previous change — v1.29.0 DB-backed niche taxonomy + Filter Creators panel (2026-12-11)
- Owner request (mockup `image-642123c8fb15.webp`): Filter Creators panel under Creator Status with Audio Type,
  Country | Platform, Favorites | Main Niche rows and a searchable Sub-Niches list (checkbox, Lucide icon, live
  count); All Niches shows all sub-niches, a niche shows only its own and clears incompatible ticks; Creators and Video
  Manager share one DB-backed taxonomy.
- Files: new `app/data/niches_taxonomy.json`, `app/storage/taxonomy_store.py`, `app/resources/lucide/` (+ LICENSE),
  `app/resources/lucide_icons.py`, `app/widgets/filter_controls.py`, `tests/test_v129_filter_taxonomy.py`; rewritten
  `app/data/niche_taxonomy.py`, `app/widgets/advanced_filter.py`; edited `app/pages/creators.py`, `app/pages/videos.py`,
  `app/widgets/niche_filter.py`, `app/data/sample_data.py`, `app/data/video_data.py`, `app/storage/creator_store.py`,
  `app/storage/library_store.py`, `app/styles/theme.qss`, `tests/test_v127_niche_cascade.py`.
- Data safety: stored `creators.niche` / `sub_niches` / `videos.niche` are never rewritten; mappings live in link tables
  (NULL niche_slug = unmatched -> keeps its own text and an extra filter row). Seed rows are never deleted.
- Migration dry run on a COPY of `%LOCALAPPDATA%\CreatorManagerPro\NativeWebView2PreviewTest` (original hash checked
  unchanged): 14 creators -> Barber Cuts 8, Comedy & Skits 3, Transformations 1, Hair Styling 1, Lifestyle & Food 1,
  unmatched 0; 5 sub-niche links; 0 videos. Second run: 0 updates. No data folder with ~687 videos exists on this PC
  (every creators.db on all drives was checked; only test / temp copies) -> still open, see BACKLOG.
- Verified ON THE REAL SCREEN (temp demo data: 14 creators with legacy niches, 28 saved videos; ~2.6 s pauses, real
  pointer glides): panel opened, search "braid" -> 5 subs, Box Braids ticked during search kept after clearing,
  Main Niche Braids & Locs -> only its 10 subs and Taper/Fade unticked, Twists + Dreadlocks ticked, Apply -> 3
  creators + chips, Reset -> 14 creators (panel stays open); Video Manager cascade: 10 niches, Braids & Locs flyout,
  Dreadlocks -> 5 rows. Screenshots `C:\Users\Public\cmp_v129_shots\v129_*.png`.
- Tests: full suite 338 tests, 338 passed, 0 failed, 0 skipped (`python -m unittest discover -s tests`, offscreen, fresh temp CMP_DATA_DIR, 857 s; real data not touched).

## Previous change — v1.27.0 Video Manager "All Niches" cascading menu (2026-12-10)
- Owner request (mockup `image-605bb3ce7548.webp`): menu under the All Niches button, outline icons, pale lime hover +
  chevron, flyout of Hair & Beauty sub-niches right of the row (slim scrollbar, lime selected), sub-niche pick filters
  and syncs All Sub-Niches, "All Hair Sub-Niches" clears only the sub-niche, "All Niches" resets both, heights inside
  the window, flyout flips left on overflow.
- Files: new `app/data/niche_taxonomy.py`, new `app/widgets/niche_filter.py`, `app/pages/videos.py` (`_niche_filter`,
  `set_niche_selection`, `_sync_sub_niche_combo`, `refresh_niche_filter`, `set_filter` sub-niche sync, `niche_matches`
  in `_filtered_videos`, Clear Filters), `app/resources/icons.py` (5 icons), `app/styles/theme.qss` (NicheFilter
  block), new `tests/test_v127_niche_cascade.py` (12 tests).
- Design: both panels live in ONE `Qt.Popup` window (union geometry + window mask, a click in the gap = outside), so
  pointer moves between menu and flyout need no nested popup grabs; the flyout opens/switches after a 140 ms hover.
- Mapping decisions (stored data unchanged): Hair & Beauty = the 5 `HAIR_NICHES` categories (+ "Hair & Beauty" /
  "Hair" / "Beauty"); sub-niches = every `HAIR_NICHES` sub-niche, mockup seven first. Comedy & Skits = Comedy;
  Lifestyle = Lifestyle, Fashion, Food, Travel, Motivation; Tech & Gaming = Tech, Gaming; Fitness = Fitness, Health.
  Free-text niches match by keyword; unmatched niches (Education, Automotive, Art & Design, custom) become extra rows
  ("tag" icon) only while videos use them. Only Hair & Beauty has sub-niches in the data model -> only it has a chevron.
- Verified ON THE REAL SCREEN (PC, temp data dir seeded with 8 saved videos in Comedy / Lifestyle / Fashion / Tech /
  Fitness, real pointer glide + clicks, ~2.6 s pauses) at 1280x760 and maximized 2560x1400: menu below the button
  inside the window, hover opened the flyout, Edge Control -> 3 rows + All Sub-Niches "Edge Control", reopen shows the
  selection lime, All Hair Sub-Niches -> 32 rows, All Sub-Niches "Box Braids" -> cascade synced (8 rows), All Niches
  -> 40 rows, Comedy & Skits -> 2 rows. Screenshots `C:\Users\Public\cmp_v127_shots\`.
- Tests: full suite 328 tests, 328 passed, 0 failed, 0 skipped (`python -m unittest discover -s tests`, offscreen,
  fresh temp CMP_DATA_DIR, 731 s, after rebase on v1.26.0; real data not touched).
- Next: the owner plans a DB-backed taxonomy (10 main niches + sub-niches, Lucide icons) shared by the Creators filter
  panel and Video Manager — replace `get_taxonomy()`'s body; the widgets need no change.

## Previous change — v1.26.0 My Assets: no 3-dot buttons, lime selected cards, new right-click menu (2026-12-10)
- Owner request (mockup: two lime-selected cards + right-click menu): remove the cards' 3-dot buttons; selected cards
  lime border + lime checkbox top-right; right-click keeps the selection; menu Select All, Unselect All, divider, Open
  Asset, Edit Asset, Link / Unlink Creator, divider, Delete Assets (N) with icons; Open / Edit 40 % + disabled at 2+.
- Files: `app/widgets/assets.py` (`AssetCard`: `_menu_button` + its 4 signals removed), `app/pages/assets.py`
  (`selection_menu`, `menu_icon`, `menu_targets`, `_menu_open`, `_menu_edit`, `link_creators_for`,
  `group_link_asset`, `_change_group_links`, `link_creators_group`), `app/styles/theme.qss` (AssetCardMenu rules
  removed, disabled item colour rgba(23,23,23,102), divider #E4E4DD), `tests/test_assets_multiselect.py`,
  `tests/test_link_creators.py` (new order / label), new `tests/test_v126_asset_context_menu.py` (10 tests).
- Right-click rule chosen (file-manager convention, same as v1.11.0): selected card -> keep the whole selection;
  unselected card -> select only it (replaces the selection, also when nothing was selected); empty space -> keep.
- Multi Link / Unlink: the existing Manage Linked Creators dialog opened for the group ("Link to N selected assets");
  Linked = linked to every selected asset; Link adds to each asset missing it, Unlink removes from all; saved at once.
- Behaviour changes: Mark as Monetized / Non-Monetized is no longer on the card (details Quick Actions only); "Link
  Creator" renamed "Link / Unlink Creator", moved below Edit Asset, also offered from empty space (acts on the selection).
- On-screen verification (owner request: watch it live): the real app window was launched visibly on the owner's
  desktop (normal Windows platform, maximized, temp `CMP_DATA_DIR` + separate QSettings org so real data stayed
  untouched) and driven with ~2.6 s pauses: My Assets -> Ctrl+click card 1 -> right-click (menu, "Delete Assets (1)",
  all enabled) -> Ctrl+click card 2 -> right-click the selected card 2 (selection kept [1, 2], "Delete Assets (2)",
  Open / Edit disabled at 40 %) -> held ~5 s -> closed. Screenshots of the real screen (`QScreen.grabWindow`, 2560x1400)
  in PC `C:\Users\Public\cmp_v126_shots\live_00..05_*.png` (`live_02_single_select_menu.png`,
  `live_04_multi_select_menu.png`). Earlier offscreen renders `01_/02_/03_*.png` are kept there too.
- Tests: full suite 316 tests, 316 passed, 0 failed, 0 skipped (offscreen, temp CMP_DATA_DIR; real data untouched).
- Caveats: the demo used demo assets only (temp data); the mockup's rounded menu corners are not reproduced (square
  QMenu with the theme border, as in v1.11.0).

## Previous change — v1.25.0 Video Details player: control bar, Expand / Collapse, seek fix, thumbnail poster (2026-12-10)
- Owner request (3 reference screenshots): remove Stop, add white Expand icon at the bar's right; Expand fills the Video
  Details panel from under the header to the bottom (aspect kept, details hidden, header + Back to List visible), white
  inward-arrows Collapse restores everything; dark translucent bar in both modes; fix the seek bar (click / drag did not
  move the video) and the total time; idle preview = selected video's real thumbnail (blur + tint, cover crop) with ▶
  + "Play Video" only (no "Streams here from the Source URL" subtitle), updating on selection change.
- Files: `app/widgets/video_player.py` (`PlayerPoster`, `blurred_background`, `SeekSlider`, `_PlayerPage` overlay
  layout, `InlineVideoPlayer.set_expanded / toggle_expanded / expandedChanged`, seek state `_pending_seek` /
  `_scrubbed` / `_seek_released` / `_show_position`, duration fallback, `_reconnect`), `app/widgets/video_details.py`
  (`details_body`, `_set_expanded`, `expanded`, `back_button`, `header_title`), `app/services/video_media.py`
  (`pick_format`: no `fragments`, Facebook "hd" preferred), `app/resources/icons.py` (`expand`, `collapse`),
  `app/styles/theme.qss` (v1.25.0 block), `tests/test_v124_video_media.py` (subtitle assertions -> hidden),
  new `tests/test_v125_player.py` (12 tests).
- Seek root cause: UI, not the media. The QSlider had a millisecond range with the default pageStep 10; a groove click
  was a page step (+10 ms) and `actionTriggered` then called `setPosition(current + 10 ms)` -> "nothing happens";
  dragging only worked when grabbing the 10 px handle. Probing on the PC showed every source seekable
  (`isSeekable() True`) with exact `setPosition`: local MP4, Instagram progressive MP4 (yt-dlp `…v-0`, not DASH),
  Facebook progressive "sd"/"hd". Durations were correct (43 828 / 58 089 / 81 870 / 522 560 ms); the owner's
  "0:24 / 0:24" screenshot looks like a 24 s clip near its end (could not open that Facebook row: the creators.db
  in `%LOCALAPPDATA%\CreatorManagerPro\NativeWebView2PreviewTest` holds 0 videos, so the owner's 687 videos live in
  another data dir).
- Live on the PC (temp data dir `C:\Users\Public\cmp_v125_live_data`, Instagram cookies copied in memory only;
  slider clicked with real mouse events at the pixel nearest 0:24 / 0:10 / 0:18; "frame" = startTime of the first
  decoded frame after the seek):
  local NASA DeTUk4sDSp- (43.8 s) normal: 24221→24221 (frame 24200), 9804→9804 (9833), 17877→17877 (17900);
  expanded: 24001→24001 (24033), 9913→9913 (9933), 17740→17740 (17766).
  Instagram stream natgeo Dgayao6B9VA (58.1 s) normal: 23694→23694 (23732), 9936→9936 (9968), 18344→18344 (18727);
  expanded: 24204→24204 (24232), 9682→9682 (9718), 17980→17980 (18018). Every seek: new frame rendered, time label and
  slider matched. Expand while playing: position unchanged and still advancing, same QMediaPlayer + source; pause ->
  Collapse: still paused at the same ms; Back to List while expanded -> collapsed, details visible, idle.
  One earlier run hit a transient CDN timeout on the stream after the first seek (FFmpeg tcp error -138) -> added the
  one-time re-resolve + resume (`_reconnect`); the rerun was clean.
- Screenshots (PC `C:\Users\Public\cmp_v125_shots\`): idle poster with real thumbnail, normal bar, normal + expanded
  after seek to 0:18 (local + stream), expanded view.
- Tests: full suite 306 tests, 306 passed, 0 failed, 0 skipped (`python -m unittest discover -s tests`, offscreen,
  fresh temp CMP_DATA_DIR, 656 s; the real creators.db was not touched). New: `tests/test_v125_player.py` (12).
- Caveats: verified offscreen on the PC (not clicked by the owner on the real screen yet); the bar is always visible
  (no auto-hide) and covers the bottom 40 px of the video; expanded is inside the panel, not OS fullscreen; Facebook
  seek verified at the player level only (no Facebook row in the reachable data).

## Previous change — v1.24.0 Video Manager real thumbnails + visible checkboxes + in-panel player (2026-12-10)
- Owner request (two reference screenshots): real thumbnail per row with a small centred Play icon that triggers the
  row's Play action; header + row checkboxes fully visible and centred; the circled Video Details player must really
  play (local downloaded file, else stream from the Source URL with the Platform Accounts cookies; old "opens the
  Reel" behaviour only as a fallback with a clear message). Also: add the owner's Instagram TEST cookie to Platform
  Accounts.
- Files: new `app/services/video_media.py` (media keys, local file lookup, thumb cache paths, in-memory platform
  cookies, `pick_format`, `resolve_stream`, `fetch_image_bytes`, `remote_media_enabled`), new
  `app/widgets/video_thumbs.py` (`VideoThumbnailProvider`, `FrameGrabber`, `ThumbnailCell`, `thumbnail_provider()`),
  new `app/widgets/video_player.py` (`InlineVideoPlayer`, `FrameView`), `app/widgets/video_table.py` (`CheckCell`,
  `sized_checkbox`, `playRequested`, thumbnail cells, `_place_select_all`), `app/widgets/video_details.py` (player +
  `play_inline`), `app/pages/videos.py` (`play_video`, stop on Reel preview / Back to List, local/thumbnail fields),
  `app/data/video_data.py` (`local_path`, `thumbnail_url`, `thumbnail_path`), `app/storage/library_store.py`
  (`videos.local_path` migration), `app/styles/theme.qss`, `requirements.txt` (yt-dlp), `RUN_APP.bat`, new
  `tests/test_v124_video_media.py`, new `tests/video_fixture.py`.
- Decision (Play semantics): the Actions Play button used to show the demo "Source URL" popup; it now selects the row
  and plays in Video Details, the same as the thumbnail Play icon and the panel's Play Video. Open Source URL stays.
- Tests: full suite 294 tests, 294 passed, 0 failed, 0 skipped (`python -m unittest discover -s tests`, offscreen,
  fresh temp CMP_DATA_DIR, 691 s; the real creators.db was not touched).
- Live on the PC (temp data dir `C:\Users\Public\cmp_v124_live_data`, Instagram cookies copied in memory from the real
  Platform Accounts settings): 4 saved Instagram reels (NASA DeTUk4sDSp- downloaded locally, natgeo Dgayao6B9VA /
  Deo3af3k8JJ / DemLxMGgoL_) -> 4/4 real thumbnails fetched + cached; natgeo Dgayao6B9VA (not downloaded) resolved
  with the IG session and played in the panel (PlayingState, position 0 -> 2923 ms in 3 s, 720x1280 frames, 58 s);
  the local NASA file played (0 -> 2923 ms, 718x1276). Screenshots: `C:\Users\Public\cmp_v124_shots\`.
- Not done / caveats: Download Video still only flips the status (no real downloader writes files yet; a file placed
  in `video_downloads/<media_key>.mp4` or a `local_path` is picked up); DASH-only pages play video without audio;
  thumbnail disk cache has no eviction; Facebook / TikTok streams depend on yt-dlp support + saved cookies.

## Previous change — v1.23.0 Creators pagination bar + Video Manager "All Creators" multi-select (2026-12-10)
- Owner request (with two reference screenshots): (1) Creators pagination bar at the bottom-centre of the cards grid,
  live counter, Prev / Next, lime active page, "30 / page"; 34 creators -> "Showing 1–30 of 34 creators" on page 1 and
  "Showing 31–34 of 34 creators" on page 2; reset to page 1 on search / filter / page-size change. (2) Video Manager
  "All Creators" dropdown below the button, 310–340 px, full-width "Search creator...", slim scrollbar, "All Creators"
  first, rows = checkbox / serial / avatar with platform badge / full @username, pale lime selected rows, lime checkbox
  with dark tick, multi-select OR filter, ticks kept across searches, "All Creators" resets.
- Files: new `app/widgets/pagination.py`, new `app/widgets/creator_filter.py`, `app/pages/creators.py`
  (`gallery_panel`, `pagination`, `current_page` / `page_size`, `_ordered_creators`, `page_creators`, `go_to_page`,
  `set_page_size`, selection across pages, hidden old result label, `_sync_result_row`), `app/pages/videos.py`
  (`CreatorFilterButton`, `_creator_filter_options`, `selected_creators`, `set_creator_filter`,
  `refresh_creator_filter`, shared `page_numbers`), `app/resources/icons.py` (`chevron-left`), `app/styles/theme.qss`
  (CreatorFilter + PaginationBar blocks), new `tests/test_v123_pagination_creator_filter.py` (11 tests).
- Tests: full suite 280 tests, 280 passed, 0 failed, 0 skipped (`python -m unittest discover -s tests`, offscreen, fresh temp CMP_DATA_DIR; the real
  creators.db was not touched).
- Verified offscreen on the PC (temp CMP_DATA_DIR seeded with 34 test creators, widgets grabbed to PNG): Creators
  page 1 "Showing 1–30 of 34 creators" with lime "1", page 2 "Showing 31–34 of 34 creators" with 4 cards, bar centred
  under the grid beside the details panel; Video Manager dropdown 320 px directly below the button, "All Creators"
  first, serial numbers, portrait / photo avatars with the Instagram / platform badge, ticked rows pale lime, search
  "braid" -> 3 rows, two ticks -> "2 creators" and 6 videos. Matches the owner's reference screenshots in layout.
  Not clicked through on the real screen by the owner yet.

## Previous change — v1.22.0 Import Excel "Assign unmatched" searchable creator picker (2026-12-10)
- Owner request: rebuild the "Select creator…" dropdown next to "Assign unmatched" (no mockup image was supplied; built
  from the written description): popup directly below the trigger, search box with magnifying glass + placeholder
  "Search name or @username...", rows = small round avatar (photo or initials) with platform logo on its corner, bold
  name, grey "@handle • IG"; search by name and username (with / without @); click or Enter picks, Up / Down move,
  Esc closes; preview updates at once; selection by creator ID (same-name creators stay apart).
- Files: new `app/widgets/creator_picker.py`; `app/widgets/video_import.py` (bulk picker, `_option_index` by creator
  ID); `app/services/video_import.py` (`CreatorOption.name / photo_path / palette` + `label`, `short_platform`,
  `creator_search_rank`, `filter_creators`); `app/services/creator_photos.py` (`creator_photo`); `app/pages/videos.py`
  (`creator_options` fills name / photo / palette); `app/styles/video_import.qss` (picker block); new
  `tests/test_creator_picker.py`.
- Tests: full suite 269 tests, 269 passed, 0 failed, 0 skipped (`python -m unittest discover -s tests`, offscreen, temp CMP_DATA_DIR; the real
  creators.db was not touched). Offscreen render checked (popup, trigger, filtered list); not yet clicked through by
  the owner on the real screen.
- Per-row Creator dropdowns in the preview table are unchanged (plain combos) — ask the owner if they want the
  picker there too.

## Previous change — v1.21.0 Video Manager Import Excel polish (2026-12-10)
- Files: `app/services/video_import.py` (`clean_header`, `_known_header_hits` header-row scan, `is_index_column`,
  `parse_metric`, Profile + Platform `match_creator`, `url_key` host prefixes, `CORE_FIELDS` / `OPTIONAL_FIELDS`,
  `ImportRow.duplicate`, summary `selected`), `app/widgets/video_import.py` (mockup layout, chips, Assign unmatched,
  select-all, lazy `_build_row` / `_build_visible`, `change_file`), new `app/styles/video_import.qss` (loaded onto the
  dialog only), `app/pages/videos.py` (`save_import` duplicate guard, `page_numbers` pagination), tests
  `tests/test_video_import.py` (updated) + new `tests/test_video_import_downloader.py`.
- Live on the PC with the owner's real downloader file (688 rows, `clipro_links_20261030_022607.xlsx`, temp copy only,
  deleted after) and a temp copy of the real creators.db: mapping auto-detected (# ignored); 688/688 rows parsed
  exactly vs openpyxl (title with emojis/hashtags, full URL, views, likes, Facebook, Pending). With the 14 saved
  creators: 0 matched / 688 Needs creator (`@kingzaythatruth` is not saved). After saving `@kingzaythatruth`
  (Facebook) in the copy: 688 matched, 688 imported, All Videos tab + creator filter show 688 rows of that creator.
  Re-import: 688 Duplicate, Import disabled, 0 saved, no duplicate URLs in the DB.
- Owner action: save the creator `@kingzaythatruth` (Facebook) in Creators before importing that file, or pick a
  creator in "Assign unmatched".

## Previous change — v1.20.0 Creators multi-select + Link to Asset; Manage Linked Creators redesign (2026-12-10)
- Files: new `app/widgets/selection.py` (shared SelectCheck / SelectionBand / RubberBandHost + selection math), new
  `app/services/creator_links.py` (handle rules + `link_events()`), `app/storage/library_store.py`
  (`link_creators` / `unlink_creators`), `app/widgets/creator_cards.py` (checked state, Ctrl+click, right-click),
  `app/pages/creators.py` (GalleryContainer = RubberBandHost, `checked_usernames`, `selection_menu`,
  `link_to_asset`, `link_creators_to_asset`, "N selected" row), `app/widgets/link_creators.py` (redesigned
  `LinkCreatorsDialog` + `AssetPickerDialog`), `app/pages/assets.py` (`_change_links`, `unlink_creators`,
  `linkedCreatorsChanged`, link-event reload), `app/widgets/assets.py` (re-exports from selection.py),
  `app/resources/icons.py` (link / unlink), `app/styles/theme.qss` (v1.20.0 blocks), tests
  `test_creator_selection.py`, `test_link_manage.py`, updated `test_link_creators.py`.
- Live on a temp copy of the real data (14 creators, 0 saved assets -> one temp asset "Daily Styles" added in the
  copy): drag selected 2 cards (box visible while dragging), Ctrl toggle, Select All on the "Barber & Modern Cuts" tab
  = 8 of 14, Link to Asset single (1 added) + bulk group of 3 (2 added, 1 already linked), Manage row Link / Unlink,
  mixed selection (Unlink Selected (1) / Link Selected (2)), bulk link + unlink, Asset Details showed Linked Creators
  (6); a new process re-opened the data with the same 6 links.

## Previous change — v1.19.0 Video Manager real Import Excel (2026-12-10)
- New `app/services/video_import.py` (detect / parse / match) + `app/widgets/video_import.py` (preview dialog).
- `app/pages/videos.py`: `import_excel()`, `save_import()`, saved videos from `library_store` (ids offset
  `SAVED_VIDEO_OFFSET`), `refresh_creator_filter()`, `_persist()`. `app/data/video_data.py`: `creator_for()`,
  `SAVED_VIDEO_CREATORS`, Video.saved_id / photo_path. `VideoDialog(creators=...)`.
- Verified on the PC with a 7-row xlsx (headers Link / Caption / Account / Plays / Hearts / Status): all fields
  auto-detected, 3M / 11.7K parsed, 3 matched + 3 needing a creator + 1 duplicate; after picks 6 imported and the
  @ali.reels filter showed only its 2 videos.

## Previous change — v1.18.0 Dashboard brand icons + Recent Creators tiles (2026-12-09)
- Files: `app/pages/dashboard.py` (brand legend, gallery 5 columns from 760 px), `app/widgets/creators.py`
  (`followers_text`, `CreatorGalleryCard` rebuilt), `app/styles/theme.qss` (Recent Creators / legend block),
  new `tests/test_dashboard_layout.py`. Screenshots rendered on the PC at 1660 and 1400 px: tiles 176 / 212 px wide.
- Note: Video Manager "Import Excel" is still a demo popup (real import lives in Excel Sync); asked the owner whether to wire it.

## Previous change — v1.17.1 Quick Add duplicate-queue fix (2026-12-09)
- Files: `app/services/import_queue.py` (`SkippedLink`, `cooldown_left`, `_row_for_link`, `skip_reason`, dedup in
  `add_links(keep_skipped=)`, `last_added`, cooldown payload in `_on_done`, `retry_failed(row_ids=)`,
  `_drop_stale_duplicates`), `app/pages/creators.py` (`quick_add` dedup, `quick_retry_failed`, Retry button),
  `app/services/import_links.py` (capitalized reasons), `app/widgets/bulk_import.py` (footer cooldown),
  `app/widgets/creator_cards.py` (no empty niche pill), `app/styles/theme.qss`, `tests/test_quick_add.py`.
- Live (temp data folder, owner's spare Instagram test account, session Connected; cookies removed after the run):
  khyelijah single link + 4 repeat clicks + /reels/ while fetching -> 1 row, 1 fetch, saved 646.6K; khyelijah /reels/
  + safro_fades /reels/ -> "Already in Creators", 0 fetches; zachking with a forced rate-limit -> real error, re-paste
  shows "Failed earlier … Retry Failed in 8s", retry blocked during cooldown, then the same row id retried and saved 31.8M.

## Previous change — v1.17.0 Creators Quick Add + masked cookies Show / Hide (2026-12-09)
- Files: `app/pages/creators.py` (Quick Add button, `quick_add`, batch state, `pending_cards`, progress row + notice,
  `queue_factory`, `_fresh_ids` shown first), `app/widgets/creator_cards.py` (`Spinner`, `PendingCreatorCard`),
  `app/services/import_links.py` (`clipboard_entries`, `short_reason`, `link_for_row_display`),
  `app/widgets/platform_accounts.py` (`DISPLAY_COOKIES`, `display_pairs`, `SavedCookieView`, `cookie_stack`,
  `mask_values`, `hideEvent`), `app/styles/theme.qss` (Quick Add + masked view blocks), new `tests/test_quick_add.py`,
  `tests/test_platform_accounts.py`.
- Live check (copy of the real db, Gemini off): clipboard with 7 links -> 2 queued, 5 skipped (3 already in Creators,
  1 post link, 1 repeated); Think With Yash saved with photo (1.3M) and shown first, a fake TikTok handle failed
  "not found"; skeleton + "Adding 2/2" captured mid-run. Platform Accounts: all 4 cards show masked names, Show
  reveals one platform only, leaving the screen masks again; the owner's real saved cookies list the expected names.

## Previous change — v1.15.0 linked-creator photos + v1.16.0 cookie auto-test (2026-12-09)
- v1.15.0 files: new `app/services/creator_photos.py`, `app/widgets/assets.py` (`set_creator_photo_index`,
  `linked_creator_pixmap`, `LinkedCreatorAvatar`, `round_photo` 3x), `app/pages/assets.py` (`update_creator_photos`,
  `_PhotoEmitter`, `photo_refresher`), new `tests/test_asset_creator_photos.py`.
- v1.16.0 files: `app/widgets/platform_accounts.py` (`CandidateTestThread`, `CookieEditor`, auto-test `save_cookies`,
  `_on_candidate_tested`, instant `clear_cookies`), `tests/test_platform_accounts.py`, `tests/test_platform_sessions.py`.
- Live photo check on a copy of the real db: 14/14 saved creators have a real photo; card + details show it, a linked
  handle with no saved creator shows initials.

## Previous change — Edit Asset Linked Creators picker (2026-12-09, v1.14.0)
- Files: `app/widgets/link_creators.py` (`PickerRow`, `LinkedCreatorsPicker`, `picker_followers`), `app/pages/assets.py`
  (`saved_creator_list`, `AssetForm(creators=)`, `AssetDialog(creators=)`, edit_asset passes `saved_creators()`),
  `app/styles/theme.qss` (picker block), new `tests/test_asset_linked_picker.py`.

## Previous change — Link Creators dialog (2026-12-09, v1.13.0)
- Files: new `app/widgets/link_creators.py`, `app/pages/assets.py` (`saved_creators`, `link_creator`, `link_creators`,
  Link Creator item in `selection_menu`), `app/styles/theme.qss` (Link Creators block), new `tests/test_link_creators.py`.
- Live screenshot rendered on the PC (temp data folder). Tests: see CHANGELOG / NEXT_AGENT_PROMPT.

## Previous change — My Assets YouTube channel sync (2026-12-09, v1.12.0)
- Files: new `app/services/youtube_sync.py` (`parse_feed`, `resolve_channel_id`, `sync_asset`, `recent_performance`,
  `gain_24h`), `app/storage/library_store.py` (tables `video_snapshots`, `asset_metrics`; asset columns
  `youtube_channel_id`, `last_sync_at`, `sync_status`, `sync_error`, `sync_attempt_at`; `save_video_snapshots`,
  `video_snapshots`, `set_asset_metric`, `asset_metrics`), `app/data/asset_data.py` (`Asset.youtube_channel_id`),
  `app/services/asset_import.py` (channel id in record/asset mapping), `app/widgets/assets.py`
  (`YouTubePerformanceBox`, `AssetDetailsPanel.syncRequested` / `set_youtube_state`), `app/pages/assets.py`
  (YouTube Channel ID form field, `youtube_state`, `sync_now`, `_on_sync_finished`), new `tests/test_youtube_sync.py`.
- Rules: views never invented (missing = NULL = "—"); every count keeps its source URL + UTC capture time; 24h gain only
  from two dated counts 24–48 h apart; subscribers / channel views only from `asset_metrics` (none written yet).
- Live 2026-12-09 ~02:10 PKT on a temp data folder: Think With Yash (`UCTlqYXP37sSJL5wE0MEbEYw`) Sync Now saved 15 videos; 3 view counts matched an independent fetch of the same public RSS (3,482,167 / 1,163,328 / 1,231,388); a new process re-opened the data and showed the same 15 rows + Last Sync; a simulated network failure showed Stale with all 15 rows kept.
- Not done: no auto / scheduled sync (Sync Now only); no subscribers source; RSS shows only the latest 15 uploads.

## Earlier — My Assets multi-select + persistent delete (2026-12-07, v1.11.0)
- Files: `app/pages/assets.py` (multi-select state `checked_ids`, `_on_band`, `toggle_checked`, `select_all`,
  `clear_selection`, `selection_menu` / `open_selection_menu`, `delete_selected`, shared `_delete_assets`,
  `_demo_assets`; `delete_asset` now calls `_delete_assets`), `app/widgets/assets.py` (`SelectCheck`, `SelectionBand`,
  `AssetGridHost`; `AssetCard.set_checked`, Ctrl+click `toggleRequested`, right-click `contextRequested`, left press
  accepted), `app/storage/library_store.py` (table `deleted_demo_assets` + `deleted_demo_assets()` /
  `add_deleted_demo_assets()` / `restore_deleted_demo_assets()`), `app/resources/icons.py` (`check-square`, `square`),
  `app/styles/theme.qss` (`AssetCard[checked="true"]`, `QMenu#AssetSelectionMenu`), new
  `tests/test_assets_multiselect.py` (9 tests).
- Behaviour choices: plain click on a card = open details (unchanged) and clear the multi-selection; Ctrl+click or the
  card checkbox toggles; drag only starts on empty grid space (gaps / below cards), Ctrl+drag adds; Esc or a click on
  empty space clears. Right-click on an unselected card selects just that card, then shows the menu; right-click on
  empty space shows the menu for the current selection. Select All = only what the tab / platform / type / search
  filters show; changing filters drops hidden cards from the selection. Confirm: "Delete N selected assets?" + saved /
  demo counts; No keeps everything.
- Tests: 157 pass (RUN_TESTS.bat, was 148). Covers drag box, checkbox visibility, Ctrl+click, Esc, Select All with
  filters, Unselect All, confirm text, Cancel, single delete demo + saved, details Delete, mixed bulk delete + counts,
  page re-open and a fresh MainWindow on the same CMP_DATA_DIR.
- Screenshot: 1440 x 900, temp data, 4 cards selected + right-click menu open — no clipping. Real app data not touched.

## Earlier — Add Creator > Auto Import rebuilt to the owner's mockup (2026-12-06, v1.10.0)
- Files: `app/widgets/bulk_import.py` (BulkImportPanel rebuilt: `_build_url_card`, `add_to_queue`, `_highlight_invalid`,
  `_rebuild_url_list`, `_build_gemini_card`, `toggle_pause` / `resume_import`, Saving mode combo, new `reflow` grid),
  `app/storage/import_queue_store.py` (`ImportSettings.gemini_headless`, default True), `app/services/import_queue.py`
  (`_accepts_headless`, analyze gets `headless=`; `restore()` re-saves settings after clearing a finished queue),
  `app/services/creator_analysis.py` (`analyze_creator(headless=)` -> `gemini_web.ask(headless=)`),
  `app/pages/creator_dialog.py` (bulk dialog default 1280 x 880 capped to the screen), `app/styles/theme.qss`
  (v1.10.0 block), tests: new `tests/test_bulk_import_v110.py` (13), `tests/test_bulk_import.py` (dialog test updated).
  Not touched: `gemini_web.py`, `gemini_config.py`, `gemini_card.py`, `instagram_session.py`, `instagram_auth.py`.
- Behaviour: Add to Queue queues valid + duplicate links (duplicates flagged as before) and removes them from the box;
  invalid lines stay highlighted with a note. Clear = text box only. Start Import adds links left in the box, then runs
  the queue; "Running…" while active. Pause <-> Resume in one button. Save All (N) saves Ready-to-review rows. Hidden
  options (download photos, detect audio, skip duplicates, detect niche, detect country) keep saved values and apply.
  Headless mode is saved in the same settings JSON (creators.db `import_queue_meta`) and restored after restart.
- Tests: 148 pass (RUN_TESTS.bat, was 135).
- Live (temp copy of the real data, `%TEMP%\cmp_live_bulk110_data`, deleted afterwards): queued vicblends, khaby.lame,
  braid.studio + one invalid line (kept in box). TikTok khaby.lame -> 163M, Gemini Web Chat headless niche "Comedy" ->
  Ready to review -> Save All saved it. Pause / Resume / Stop / Start again / Retry Failed all behaved. Both Instagram
  links Failed "Instagram didn't load this profile (session may be limited)"; footer "Instagram rate limited"; a direct
  Instagram session check on the same copy returned "Couldn't reach Instagram (HTTP 302)".
- Screens: 1280 x 880 (side by side) and 1000 x 880 (stacked) checked, no clipping.

## Earlier — Settings > Platform Accounts & AI redesign + wiring (2026-12-06, v1.9.0)
- Files: `app/pages/settings.py` (header buttons, cards grid, GeminiBar below, right help panel removed),
  `app/widgets/platform_accounts.py` (new card layout, inline messages, Paste from clipboard, Import File validation,
  `CookieHelpDialog`), new `app/widgets/gemini_bar.py` (GeminiBar + GeminiKeyDialog; reuses `gemini_card` threads),
  new `app/resources/brand_logos.py`, `app/resources/icons.py` (help-circle, save, key), `app/styles/theme.qss` (v1.9.0
  block), `app/services/platform_sessions.py` (`detect_format`, persisted unreachable attempt `last_attempt`,
  `format_date`, Instagram check fix), tests: new `tests/test_platform_accounts.py`, updated `test_platform_sessions.py`,
  `test_smoke.py`. Not touched: `instagram_session.py`, `instagram_auth.py`, `gemini_web.py`, `gemini_card.py`,
  `gemini_config.py`.
- Instagram fix: `web_form_data` no longer returns the username -> `status: ok` + `form_data` = Connected; username
  best-effort via `/api/v1/users/<ds_user_id>/info/` (came back empty live, so the IG card shows no account name).
- Tests: 135 pass (RUN_TESTS.bat). Live: Import File -> Save -> Test All with the owner's fresh exports in the real storage:
  all four Connected; temp data copy: Save -> restart, invalid import, Clear only one platform verified. Cookie files
  were copied to `%TEMP%\cmp_cookies` only and deleted afterwards.
- Layout: Gemini bar is one row only from ~1250 px bar width (two rows at 1440 / 1280 window width; no clipping).

## Earlier — Import Queue footer shows the latest failure reason (2026-12-06, v1.8.1)
- Files: `app/widgets/bulk_import.py` (`short_failure_reason()`, `BulkImportPanel.latest_failed_row()`,
  `_refresh_footer_status()`; `alert-circle` icon path registered there), `tests/test_bulk_import.py`
  (`FailingWorld`, `FooterFailureReasonTests`, 5 tests). No change to `import_queue.py`, `import_queue_store.py`,
  `theme.qss`, `icons.py`.
- Behaviour: bottom-left footer line = short reason of the most recently failed row (stored `updated_at`; ties ->
  order seen) + red alert icon, full `@handle: error` as tooltip; long text mapped / cut to 48 chars + "…". No Failed
  rows -> the old green progress line. Restored queues (restart) show the latest reason from creators.db.
- Tests: 124 pass (RUN_TESTS.bat). Screenshot (1280 px, fake fetcher, temp data): "Instagram session expired" + red icon.

## Earlier — Add Asset dialog: Auto Import + Manual Add (2026-12-06, v1.8.0)
- Files: `app/pages/assets.py` (AssetForm, AssetDialog, AddAssetDialog, page reads/writes library_store),
  `app/widgets/asset_import.py` (Auto Import tab UI), `app/services/asset_import.py` (parsing, jobs, runner, bridge),
  `app/widgets/assets.py` (round photo avatars), `app/data/asset_data.py` (Asset.store_id / avatar_path),
  `app/storage/library_store.py` (8 new asset columns), `app/styles/theme.qss`, `tests/test_asset_import.py`.
- Behaviour: one URL per line; auto platform detect; duplicates (list / already on page) and invalid lines flagged;
  Gemini Auto-Analyze ON = auto fetch + analyze 800 ms after typing stops, OFF = Fetch Details only (Unknown niche /
  country); Failed rows show the reason on hover; pencil edits a row -> Ready; Save stores only Ready rows and the page
  reloads. Avatars in `<data dir>/asset_photos/`.
- Tests: 119 pass. Live on temp data copy: TikTok + YouTube Ready with Gemini niche, duplicate flagged, both Instagram
  links Failed (expired Instagram session). Screenshot checked at 1440 px (no clipping).

## Earlier — Excel Sync (2026-12-04, v1.7.0)
- Files: `app/services/excel_template.py` (4 sheets Videos / Creators / My Assets / Sync History, validation, CF,
  autofilter), template `templates/Creator_Manager_Pro.xlsx`, `app/services/excel_sync.py` (preview / apply engine),
  `app/widgets/excel_sync.py` + `app/pages/excel_sync.py` + `app/styles/excel_sync.qss` (page UI),
  `app/storage/library_store.py` (`creator_extras` table), `app/main_window.py`, `main.py` (page wiring).
- Design: stable IDs `CRE-001…`/`VID-001…`/`AST-001…` (= DB id); per-field snapshot hashes on each side decide who
  changed; conflicts (and unsnapshotted differences) go to the preview: Keep Excel / Keep Tool / Skip. Missing rows on
  one side are reported and never deleted automatically. Before apply: workbook re-checked, locked file refused,
  workbook + DB backed up to `excel_backups/`; cells edited in place; atomic save, DB restored on failure; Sync History
  appended to the workbook and DB. Auto Update applies safe changes only (conflicts wait). Locked / invalid template
  give clear errors (Validate Template).
- Tests: 106 pass (29 in `tests/test_excel_sync.py`). Live E2E on a temp copy of real data: 15/15.
- Known limits: Video Manager / My Assets pages still show in-memory demo data (videos/assets that come from Excel are visible in Reports only); Creator YT Status / Notes are stored in the `library_store` `creator_extras` table; followers come back from the tool in short form (e.g. "9.4M"); sheets use autofilter + conditional formatting, not Excel Table objects; clearing required cells in Excel can flag a row Invalid.

## Earlier — Bulk Add Creator / Auto Import queue (2026-12-03, v1.6.0)
- Architecture: `app/pages/creator_dialog.py` has tabs Auto Import (bulk, `app/widgets/bulk_import.py`) and Manual Add
  (unchanged form). `app/services/import_links.py` detects platform + normalises handles, flags invalid links and
  duplicates (in the list and in creators.db), reads URLs from .xlsx/.csv/.txt. `app/services/platform_profiles.py`
  fetches real profiles: Instagram (saved session), TikTok (headless Edge/Chrome, login cookies only), YouTube (public
  `ytInitialData`), Facebook (saved session). `app/services/import_queue.py` = `ImportQueue` state machine on a
  QThreadPool (Parallel workers 1-10, default 3; headless fetches max 2; Gemini Web Chat 1 at a time, API 2; retries
  with backoff). `app/storage/import_queue_store.py` persists every row in creators.db (`import_queue`,
  `import_queue_meta`); after a restart in-flight rows go back to Queued and the dialog offers Resume.
  Saving goes through the same CreatorStore path as Manual Add; "Review before saving" keeps rows as Ready to review.
- Also changed: `app/pages/creators.py` (reload after bulk close / when a row finishes), `app/resources/icons.py`
  (platform + queue icons), `app/styles/theme.qss` (bulk dialog styles), `tests/test_smoke.py` (one line: manual mode).
- Live on the owner's PC: 4 added (IG vicblends 4.5M, IG bradmondonyc 2.2M, TikTok khaby.lame 162.9M, YouTube MrBeast
  529M); duplicates celestebarber / safro_fades detected; braid.studio not found; TikTok vicblends, YouTube BradMondo,
  Facebook natgeo failed on Gemini Web Chat errors (in queue for Retry Failed); invalid + in-list duplicate detected;
  min followers, pause/resume, stop, retry, crash-restart resume verified. Screens checked at 1100 / 1600 px.
- Tests: 77 pass (17 new in `tests/test_bulk_import.py`; run excludes the in-progress `tests/test_excel_sync.py`).
- Known limits: Gemini Web Chat currently answers "Sorry, something went wrong" for most prompts (owner should
  Re-login in Settings or add a Gemini API key); TikTok analysis uses the bio only (no video grid for headless
  browsers); YouTube / Facebook follower counts are the sites' rounded text; YouTube country is not fetched; import
  settings apply queue-wide (changing Minimum followers affects rows still queued).

## Earlier — Real cookie session tests (2026-12-03, v1.5.0)
- New `app/services/platform_sessions.py`: parse (JSON / Netscape / header) + domain filter + required cookies,
  encrypted storage (Instagram through `instagram_auth`, so Auto Import shares it), real HTTPS checks, persisted
  status / username / last-tested time in QSettings keys `platform_sessions/<platform>/…` (no cookie values).
- `PlatformAccountCard`: status pill (Connected / Expired / Invalid Cookies / Verification Required / Not Connected /
  Testing… / Not Tested), "Account · Last tested" line, masked cookie summary (names + count). Save = validate ->
  encrypt -> clear editor -> test. Test runs in `SessionTestThread` (QThread). Network / 429 / 5xx keep the previous
  status with "Couldn't reach X — try again". Invalid input is not saved and previous cookies are kept.
- Settings: Test All Connections = four platform tests + Gemini, no popups; all demo texts/popups removed.
- Live on the owner's PC 2026-12-03 12:50 PKT: Instagram Connected (mireyaa270), TikTok Connected (danish19314),
  Facebook Connected (David Son), YouTube Expired (provided cookies are logged out, confirmed in headless Edge too).
  The test cookies stay imported in the real app data; the source cookie files were deleted. Tests: 60 pass.

## Earlier — Gemini Web Chat on Google Chrome only (2026-12-03, v1.4.1)
- Sign in opens Google Chrome (never Edge) with `--user-data-dir=<app data>/gemini_chrome_profile`; Playwright reuses
  that profile via `executable_path`. Chrome missing -> clear error. Instagram import still prefers Edge.
- Verified on the owner's PC 2026-12-03: login, persistence across restart, check_session and ask() all OK.

## Earlier — Reports page (2026-12-03, v1.4.0)
- Real data only: creators from `creator_store`; videos / assets / sync history from `library_store` (new tables).
  Video Manager and My Assets still use in-memory demo data, so those Reports sections stay empty until they save
  through `library_store` (next P1). Pending = downloaded, not uploaded. Monthly Avg. Earnings = sum of assets'
  `monthly_earnings` in the filter. Trends compare with the previous equal period (hidden for All Time / no data).
- Export Report: Excel (Summary, Platforms, Top Videos, Earnings, Sync History) or PDF via a save dialog.

## Earlier — Gemini two AI modes + Instagram session Auto Import (2026-12-03, v1.3.0)
- Gemini card: Preferred AI Mode (API / Web Chat). API: model, key, Test, Save, Disconnect. Web Chat: Sign in /
  Re-login opens a separate Edge/Chrome window on `<app data>/gemini_web_profile`; Test Connection; Logout.
- Instagram Auto Import uses the saved cookie session (headless Edge + Instagram GraphQL) — verified live:
  celestebarber 9,411,839 followers, safro_fades 1,123,786, with photos and reel audio types.
- Secrets: API key + Instagram cookies DPAPI-encrypted in QSettings; Gemini web profile in app data. Nothing in git.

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
000. Owner (v1.46.0 Online mix): pick an asset on the real screen; check the online cards / strip / dropdown counts,
   that Download turns an online card into an Excel card in the asset folder, and whether YouTube should read Shorts
   first (current) or long videos; save Instagram cookies so Instagram profiles can be read.
00. Owner: confirm the v1.26.0 multi-asset Link / Unlink rule (Linked = linked to every selected asset).
0. Owner: click a thumbnail Play icon and the Video Details Play Video on the real screen (v1.24.0, verified
   offscreen only); confirm the Actions Play button should play in the panel (it did show a demo popup before).
1. Instagram: Test in Settings; if not Connected, paste fresh cookies; then Retry Failed on the bulk / Add Asset rows.
2. Ask the owner whether the Auto Import tab needs a "Clear queue" action (Clear is text-box only since v1.10.0) and
   whether a third Saving mode is wanted.
3. Owner: click through the v1.23.0 Creators pagination and the Video Manager "All Creators" dropdown on the real
   screen; ask whether the page size and the creator ticks should be remembered after a restart.
4. Decide whether to drop the demo assets on My Assets and the 32 demo videos in Video Manager.
5. Ask the owner whether My Assets needs a "Restore deleted demo assets" action, Shift+click range select or Ctrl+A.
6. Then P2 items from `BACKLOG.md`.

## Known risks / gotchas
- Never create `QWebView` eagerly; never make the main window translucent (see `AGENTS.md` §3).
- PySide6 must stay on 6.11.x (WebView2 plugin).
- Gemini key: never log it; only `gemini_config` reads/writes it.
- Cookie tests use unofficial web endpoints (see `platform_sessions._check_*`); YouTube's Connected branch is only
  unit-tested (test cookies were logged out). Never log/print cookie values; tests use fake fetchers only.
- Gemini Web Chat drives gemini.google.com with selectors in `gemini_web.py`; if Google changes the page, update them.
- Instagram GraphQL keys (`xdt_api__v1__feed__user_timeline_graphql_connection`, `data.user`) can change; see
  `instagram_profile.parse_graphql_*`. Public endpoint returns 429 often.
- Excel Sync: never bypass the snapshot/conflict logic or delete rows automatically; keep backups before apply.
- Bulk import parsers depend on page JSON (TikTok `__UNIVERSAL_DATA_FOR_REHYDRATION__`, YouTube `ytInitialData`,
  Facebook `profile_social_context`); see `platform_profiles.parse_*` when a platform changes.
