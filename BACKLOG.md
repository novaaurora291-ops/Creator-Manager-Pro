# BACKLOG.md — Pending Bugs & Improvements

- P1 (v1.61.0 follow-up): verify CMP list live on the owner's PC (Instagram list API fields); then YouTube / TikTok
  via the existing scrapers, and drag-out from CMP list tiles.
- P2 (mock_h1 C): creator page overlay "Uploaded 1/2" chip (Video Manager chip + drag ticks done in v1.60.1).

Format: `- [ ] [P1/P2/P3] [area] description`. Tick `[x]` and move to CHANGELOG when done.

## Features (not built yet)

- [x] [P1] [creators] v1.55.0 Video status marks on the in-app creator page (NEW / Downloaded / Uploaded / Done, count
      bar + Hide done, Creator Details "N new videos since last check" + Download new) and one-click hover download /
      Download again with a quality chip - YouTube, TikTok, Instagram, Facebook verified for real (CHANGELOG 1.55.0).
- [x] [P1] [ai] v1.56.1 Local AI fixes (CHANGELOG 1.56.1): imageio-ffmpeg + ffmpeg fallback chain, Local AI caption
      emoji repair (DeepSeek / External API, else ✨), NVIDIA VRAM-busy warning, tests clean their cmp_* temp folders.
- [x] [P1] [videos] v1.56.2 opened video on the creator page (CHANGELOG 1.56.2): grid overlays hidden while a video is
      open, one control (status + download / Download again + quality) at the player; real check on all 4 platforms.
- [x] [P1] [creators] v1.57.0 drag a downloaded video out of the creator page (lime grip on Downloaded grid cards and
      in the opened-video control -> real file drag to browsers / Explorer / chats; missing-file message) (CHANGELOG 1.57.0).
- [x] [P2] [creators] OWNER CHOICE (v1.57.0) decided in v1.58.0: a creator-page drag marks the video Uploaded (Settings
      > Creator Browser "Mark as Uploaded when dragged out", default on; "Ask before marking" default off).
- [x] [P1] [settings] v1.58.0 Settings redesign finished 2026-12-20 (session 2): full suite, visible check 100 % / 125 % /
      narrow, Creator Browser toggles + drag-out real check, Clean temp & cache real check (see HANDOFF).
- [ ] [P2] [settings] Local AI tab check on the RTX 4060 PC (free-VRAM ring, Ready / Busy chip).
- [x] [P2] [assets] v1.59.0 CMP Channel Insights on YouTube channel pages (card, thumbnail outliers, Details report).
- [ ] [P1] [assets] Owner idea (2026-12-21): a creator linked to 2+ assets - each video is uploaded to EVERY asset;
      track Uploaded per asset (Video Manager + creator page). Design/mockup first, then approval.
- [ ] [P2] [assets] Marks legend bar (New/Downloaded/Uploaded/Hide done) overlaps the Insights card when scrolled.
- [ ] [P1] [assets] Owner check v1.59.1: drag a downloaded video from the creator page onto Facebook's "Add photos or
      videos" box - does it upload now? (files-only drag data; not verifiable without the owner)
- [ ] [P2] [assets] Owner check of v1.59.0 on his PC (several channels, My Assets + Creators, Export CSV).
- [ ] [P3] [assets] Channel insights for TikTok / Instagram / Facebook pages; daily views growth from snapshots
      (ask the owner first).
- [ ] [P3] [settings] Mockup items NOT built (no backend): Download "Convert AV1 to H.264" toggle; General "Up to date"
      update check. Ask the owner before adding a backend for them.
- [ ] [P2] [creators] Owner check of v1.57.0 drag-out on his PC (grid card grip + opened video, browser upload box,
      Explorer, WhatsApp / Telegram).
- [ ] [P2] [creators] Owner check of v1.55.0 on his PC (baseline first visit, NEW on later visits, hover download).
- [ ] [P2] [creators] Owner decision: NEW stays until downloaded / uploaded - add expiry or a "mark as seen"?
- [ ] [P3] [creators] Videos added by Download new / hover download get the URL as their library title (read the card
      title from the page, or update the title from yt-dlp's info after the download).
- [ ] [P3] [creators] PRE-EXISTING: Creators page looks creators up by handle only - two saved creators with the same
      handle on different platforms (TikTok @nasa + Instagram nasa) open / show the first one.
- [ ] [P3] [creators] TikTok photo posts (`/photo/`) get no mark / hover download (not videos).

- [x] [P1] [videos] v1.52.0 Scrape filter popover + Settings "Video Selection & Filters": Top videos / Max videos /
      Min views / Min likes are spin boxes (arrows + typing, "∞" = no limit, wheel only with focus) (CHANGELOG 1.52.0).
- [x] [P1] [videos] v1.53.0 grid card footer Play icon removed; profile scrape "only 9-10 videos" fixed (Instagram /
      Facebook reels tab scrolled like Clipro with the saved session, URL formats per platform) (CHANGELOG 1.53.0).
- [x] [P1] [videos] Real scrape test with the owner's fresh cookies, all 4 platforms (2026-12-20, HANDOFF "REAL SCRAPE
      TEST"): fixed in v1.54.1 - Facebook pages without a Reels tab (NASA) scroll the Videos tab; HTTP 416 stuck .part.
- [x] [P1] [videos] v1.56.0 Clipro parity scraping (CHANGELOG 1.56.0): YouTube tab URL = only that tab (/shorts =
      Shorts only); TikTok photo posts skipped in the listing + refused by the downloader (skipped, not OK); IG / FB
      stop at Max N matches (IG All >=5M max 15: 21 s, was 173 s); IG media/info count fill; FB reel-page probe +
      grid-tile views + rail likes (Clipro Phase 2); Clipro format strings for TT / IG / FB; Facebook ensure_h264;
      TikTok / FB comments kept. Real check of all 4 platforms in HANDOFF "LAST CHANGE - v1.56.0".
- [ ] [P2] [download] Facebook ensure_h264 (Clipro) re-encodes on the CPU in the download thread: a 26-min 1080p AV1
      "reel" (MrBeast6000) took 493 s. Clipro has a GPU (hw_accel) queue for it - port if the owner wants it faster.
- [ ] [P3] [download] Clipro's `height<=1080` format strings (TT / IG / FB) skip vertical video-only formats taller
      than 1080 (e.g. 1080x1920) and fall to `best`; same result as Clipro, kept on purpose (owner: Clipro wins).
- [ ] [P3] [videos] YouTube comments: yt-dlp gives a comment count only for some videos (6 of 30 @NASA Shorts);
      Instagram comments come only when media/info is read. TikTok / Facebook comments are complete.
- [ ] [P3] [videos] Facebook probe likes are the rounded rail number ("7.3K" -> 7300), like Clipro.
- [ ] [P1] [download] Download parity with Clipro still open (owner 2026-12-19 item 3): aria2c > 20 MB, Facebook
      no-formats retry, H.264 for Facebook, URL grouping, URL-history dedupe.
- [ ] [P2] [videos] Instagram / Facebook scroll: Clipro's per-reel caption pool / reel-page probe not ported (counts
      come from the scroll payload, then the stats pass); show `OnlineResult.note` (expired session) in the strip.
- [x] [P1] [captions] v1.54.0 Local AI like Clipro: model download (HF, SHA-256, pause / resume / cancel), llama.cpp
      engine download (CUDA / Vulkan b12977), Import from Clipro (hard link / copy), Delete (see CHANGELOG 1.54.0).
- [ ] [P1] [captions] Owner: test v1.54.0 on the RTX 4060 PC (Import from Clipro, engine, step 4 caption on a real
      video) - checklist in HANDOFF "NEXT TASK" item 1. Not run by the agent (no NVIDIA GPU / model on the dev PC).
- [ ] [P3] [captions] Local AI: Whisper speech + YAMNet music detector (Clipro's audio layer) not ported; only one
      Local AI job at a time (Clipro lets the CUDA download run next to the model download).
- [x] [P1] [assets] v1.50.0 Performance "Details ›" opens as a full page inside My Assets (`← Back` + breadcrumb
      "My Assets › <asset> › Performance", Back / Esc restore grid + selection + Details + scroll; no dialog, no X)
      (mockup `docs/mockups/v1.50_performance_page_B.png`, see CHANGELOG 1.50.0).
- [ ] [P2] [assets] Owner to check the v1.50.0 Performance page on the real screen (900 / 1280 / 1680 px, Back, Esc).
- [x] [P1] [videos] v1.47.0 Online mix scrape filter (mock_1), Clipro YouTube / TikTok listing, stored results
      (online_scrape.db), dropdown scrape status + Full scrape / Retry / Stop (mock_2), Settings > Scraping (mock_3),
      parallel downloads 1-8 default 3, My Assets Quick Link (mock_5) (see CHANGELOG 1.47.0).
- [x] [P1] [videos] v1.48.0 Card download progress (mock_6): ring + % / Queued chip / Downloaded badge + chip / Failed
      red ring + Retry, ring click -> Cancel download (per-job cancel), List View live text; Clipro network retries x3 +
      offline wait, TikTok / Instagram pacing, skip already downloaded (see CHANGELOG 1.48.0). Downloads queue side
      panel (mock_4) was REJECTED by the owner - do not build it.
- [x] [P1] [videos] v1.48.1 List View download states (mock_7): bar + % / Queued chip / Downloaded pill / Failed ·
      Retry + red row, thumbnail ring, cancel / retry, row Download button, header master box, bulk downloads from
      the List View (see CHANGELOG 1.48.1).
- [x] [P1] [download] v1.48.1 standalone yt-dlp.exe for downloads + YouTube / TikTok listings (tools folder, startup
      self-update with checksum check, library fallback, Settings > Download version + Update now).
- [x] [P1] [settings] v1.48.1 Scraping tab merged into Download (one parallel control, no Cookies status card).
- [x] [P1] [videos] v1.48.1 grid card volume slider, 100 / page default (25-500), footer Play on one press.
- [x] [P1] [videos] v1.48.1 "All Creators" dropdown lists every saved creator (not only those with videos), counts
      with a muted 0.
- [x] [P1] [dashboard] v1.48.1 real creator photos (initials fallback), real video thumbnails, Videos / Pending counts
      from the library.
- [x] [P1] [settings] v1.49.0 Settings > Download redesign (mock_1): Video Selection & Filters, Downloads (folder
      structure, resolution), Caption card; Max views + Type removed (Settings + popover); yt-dlp card and Per-asset
      override card removed from the UI (see CHANGELOG 1.49.0).
- [x] [P1] [captions] v1.49.0 Clipro caption pipeline 1 Original -> 2 DeepSeek -> 3 Gemini (video) -> 4 Local AI with
      switches, DeepSeek / External API keys (Test + balance), Gemini login row, Advanced + Local AI dropdowns.
- [x] [P1] [captions] v1.49.1 External API key = backup for DeepSeek (step 2): DeepSeek fails -> same rewrite via
      the External key (OpenRouter / 2nd DeepSeek key / settings.ini OpenAI-compatible URL) -> then Gemini; provider
      recorded in the caption note; "backup: External API" on step 2.
- [ ] [P2] [captions] owner to verify with real keys: DeepSeek 402 / no balance -> External API caption; decide if
      `captions/external_base_url` / model need UI (now settings.ini only) and whether Clipro's 2Captcha plugin
      should be ported for the Gemini login (not done).
- [ ] [P1] [captions] Owner: add the DeepSeek key, Test it, log in to Gemini (Caption > Login, then Refresh) and check
      real AI captions after a download (only the no-key path was verified by the agent).
- [x] [P2] [captions] Local AI model download + CUDA engine ported in v1.54.0 (Whisper speech still not ported).
- [ ] [P2] [captions] External API key is Test + balance only (as in Clipro); ask the owner whether the pipeline
      should use it (e.g. as an OpenRouter / DeepSeek fallback for step 2).
- [ ] [P3] [captions] Clipro's Gemini crash recovery (tab reload / browser restart / hang watchdog) and "Run at once"
      (parallel Gemini captions) are not ported; CMP runs one headless Gemini caption at a time.
- [ ] [P3] [captions] "Open Gemini" / "Login" window could not be seen from the agent session (Chrome exits at once
      there); owner to confirm it opens on the real screen.
- [ ] [P2] [videos] Footer ▷ "needs more than one click" could not be reproduced offscreen (v1.48.1 switched it to
      start on press); owner to confirm on the real screen after SYNC.
- [ ] [P3] [download] Inline card / Video Details preview stream (`video_media.resolve_stream`) still uses the yt_dlp
      library, not the exe (only downloads + listings were switched in v1.48.1).
- [ ] [P3] [download] yt-dlp.exe startup costs ~1-2 s per run (one-file exe unpacks itself); many TikTok per-video
      count lookups (filters needing likes) are slower than with the library. Consider the yt-dlp onedir build.
- [ ] [P3] [videos] 500 / page builds 500 table rows / cards with widgets - slow on big libraries; consider a
      model/view table or lazy card creation if the owner uses it.
- [ ] [P2] [videos] Clipro port next rows (plan C:\Users\Public\cmp_clipro_port_plan.md): download parity rest
      (aria2c > 20 MB, FB no-formats retry, H.264 for FB, URL grouping, URL-history dedupe), v1.49 Instagram full
      scrape (Playwright port), v1.50 Facebook full scrape, v1.51 resume (scrape checkpoint) + per-creator filter
      override.
- [ ] [P3] [videos] (v1.48.1: with yt-dlp.exe a Cancel also stops the extraction phase; with the library fallback it
      still waits for the next progress tick.) A "Cancel download" entry in the ⋮ / row menu and a "Cancel all" are
      not built.
- [ ] [P3] [videos] Card ring tooltip shows the generic "Download failed - click Retry"; the saved download_error
      reason is not on the Video model yet (List View / Video Details show it).
- [ ] [P2] [videos] Online mix: a Full scrape of a very large YouTube channel lists every video page by page (all
      tabs); there is no ETA (cap unknown -> "scraping N"). Consider showing the channel's video count when yt-dlp gives
      `playlist_count`.
- [ ] [P3] [videos] Quick Link saves only platform / @username / profile URL; niche, followers and photo stay empty
      until the creator is edited or re-imported (Auto Import would fetch them - could be queued after Quick Link).
- [x] [P1] [assets] v1.46.1 Linked Creators click opens the creator's Creator Page directly (Creators tab + selected +
      in-app page), Back returns to the gallery (see CHANGELOG 1.46.1).
- [x] [P1] [data] v1.46.2 Real data only: sample data off unless CMP_DEMO_DATA=1, Dashboard from the DB, header /
      storage card neutral, one-time pre_v1462 backup (see CHANGELOG 1.46.2).
- [ ] [P2] [data] Owner check after SYNC: all real creators / videos / assets visible, no sample rows (agents may not
      open the real data dir).
- [ ] [P3] [assets] My Assets "Import" (spreadsheet) button is still a placeholder message ("Demo Asset Import") -
      wire it to Excel Sync or hide it.
- [x] [P1] [videos] v1.46.0 Online mix: linked creators' profile videos mixed with Excel videos (Excel | Online | Both,
      badges, strip, dropdown counts, dedupe, Download -> library) (see CHANGELOG 1.46.0).
- [x] [P2] [videos] Online mix: YouTube Shorts flat-playlist entries have no view / like counts (cards show "—"); a
      cheap per-video metadata pass (or the /videos tab) could fill them (v1.46.0). DONE v1.51.0: background stats
      pass fills views + likes per video (stored, cards update live).
- [ ] [P3] [videos] Online mix stats pass: comments are read and stored but not shown anywhere yet; YouTube
      `comment_count` is often missing with `process=False` (v1.51.0). Instagram likes need the saved IG session
      (anonymous yt-dlp post reads are often blocked - those cards keep "—", logged as skipped).
- [ ] [P2] [videos] Online mix: Instagram needs the saved Instagram session (anonymous API is rate-limited) and its
      online cards carry no thumbnail URL; Facebook lists only the ~20 videos the page's first /videos/ screen embeds
      (no scrolling / pagination) (v1.46.0).
- [x] [P3] [videos] Online mix: per-creator "Retry" for a failed profile and a setting for the per-creator cap
      (v1.47.0: dropdown Retry, Scrape filter Top N / All, Settings > Scraping).
- [x] [P1] [videos] v1.45.1 Asset filter rows / closed button show the asset's real logo (My Assets picture) + platform
      badge, initials fallback (see CHANGELOG 1.45.1).
- [ ] [P3] [assets] Assets without a saved picture (demo assets, hand-made assets, imports whose photo could not be
      saved) show initials in My Assets and the Video Manager Asset filter; a "Fetch logo" / re-sync picture action
      would fill them (v1.45.1).
- [x] [P1] [videos] v1.45.0 asset mix: Asset filter first in the row, asset-aware creator filter ("All linked (Mixed)",
      checkboxes, counts, "3 creators · Mixed"), Mixed (round-robin) | By creator toggle, seeded Shuffle, All Sub-Niches
      combo removed (All Niches kept) (see CHANGELOG 1.45.0).
- [ ] [P3] [videos] By creator mode only groups the order; per-creator section headers ("@name · 684 videos") in the grid
      / table would need ReelsGridView support (v1.45.0).
- [ ] [P3] [videos] Asset / creators / Mixed / Shuffle seed are page state only (reset on restart); persist if the owner
      wants the last mix back (v1.45.0).
- [x] [P1] [videos] v1.44.0 real downloads + caption pipeline + Master\\Asset\\Creator folders + drag-out + Mark
      uploaded move / Undo (see CHANGELOG 1.44.0).
- [ ] [P2] [videos] Download queue: pause, aria2c for big files (Clipro has it). (Per-job Cancel done in v1.48.0; a
      queue side panel was rejected by the owner.)
- [ ] [P2] [videos] Caption: Regenerate caption action, Clipro Layer 3 (Gemini web watching the video) not ported.
- [ ] [P3] [videos] Drop -> Uploaded file move waits 10 min (`DROP_MOVE_DELAY_S`); make it configurable if needed.
- [x] [P1] [startup] No console / tiny-window blink before or over the splash; arrow cursor on the splash, no
      "Not Responding" ghost (v1.43.1). Launch via Desktop shortcut / `Creator Manager Pro.vbs`.
- [ ] [P2] [startup] `MainWindow()` takes ~7-8 s on the owner's PC vs ~1.7 s without the app-wide `ui_scale` /
      `popup_position` / advanced_filter event filters (~107k Python eventFilter calls + QSS polish during construction).
- [x] [P1] [startup] Splash screen design B (lime illustration card, progress + status, version) (v1.43.0).
- [ ] [P3] [startup] Splash progress pauses at "Building interface…" for the ~6-7 s `MainWindow()` build (no event loop
      during construction); finer stages inside MainWindow would make it move (v1.43.0).
- [x] [P1] [startup] Tiny blank window flashed on launch: parentless sub-niche items shown in
      `SubNicheChecklist._reflow` before the grid adopted them; now parented at creation (v1.42.4).
- [x] [P1] [browser] In-app browser Back / Forward arrows (web history, greyed when empty) + address bar with the full
      current URL, selectable, Enter opens a typed / pasted URL (https:// added), Esc restores (v1.42.3).
- [ ] [P3] [browser] In-page (pushState) URL changes are picked up by a 700 ms `location.href` poll (the webview2
      plugin sends no urlChanged for them), so the address bar / arrows can lag up to ~0.7 s (v1.42.3).
- [ ] [P3] [browser] Back / Forward count history steps from URL changes; a site that rewrites its URL with
      replaceState can make Back enabled one step too many (a guard returns forward if it reaches about:blank) (v1.42.3).
- [x] [P1] [assets] Edit Asset = frameless rounded two-panel card (form left, Linked Creators right: badge, numbered
      rows, × unlink, search, "+ Link", greyed "Linked"; applied on Save), own ×, Esc, drag, dim backdrop (v1.42.2).
- [ ] [P3] [assets] Edit Asset card is sized in logical px (max 1200 x 860) while the app's automatic UI scale makes
      fonts bigger on very wide screens (2560 px @ 100 %), so the Linked Creators lists show fewer rows there (they
      scroll); consider scaling the card with `ui_scale.current_factor()` if the owner wants (v1.42.2).
- [ ] [P3] [assets] Edit Asset dim backdrop covers the main window only (not other monitors / the taskbar) (v1.42.2).
- [x] [P2] [videos] Video Manager status chips -> underline tabs with icons and count pills (v1.42.1).
- [x] [P1] [assets] Asset Details Recent Performance = compact card (30d views + change, Views/Uploads 8-week bars,
      Videos / Best / Avg) + in-app Performance window (KPIs, charts, Videos table, in-app Open, Export CSV) (v1.42.0).
- [x] [P3] [assets] Performance window is a dialog and does not follow the automatic UI scale (v1.42.0) - fixed in
      v1.50.0: it is a page now and its charts follow the page scale.
- [ ] [P3] [assets] Instagram / TikTok / Facebook assets have no performance sync source yet (empty state) (v1.42.0).
- [x] [P1] [assets] Open Asset opens the asset page inside the app (in-app browser, like Creators), never the
      system browser (v1.41.0).
- [x] [P1] [ui] Settings > Interface size removed (automatic scale only, legacy `ui/zoom` ignored + deleted); minimum
      window = 1680 x 960 capped to the screen's available area (v1.41.0).
- [x] [P1] [creators] Link to Asset picker: already-linked asset greyed out "Already linked", not selectable (v1.41.0).
- [x] [P1] [reports] All Creators / All Assets dropdown with a search box; From / To date picking by active field;
      Top 5 Videos Link -> Video Manager (select + in-app play) (v1.41.0).
- [ ] [P3] [videos] Top 5 Link switches Video Manager to List View (Video Details is List View only) and that view
      mode is saved; owner to say if Grid View should open the inline player instead (v1.41.0).
- [ ] [P3] [ui] v1.41.0 minimum size verified only with `QT_SCALE_FACTOR` emulation (2560 x 1440 screen at 100 / 125 /
      150 / 200 %); check on a real 1920 x 1080 laptop at 125 % / 150 % Windows scaling.
- [x] [P1] [dashboard] Platform Distribution donut: larger round ring, brand segments + seams, logos inside their
      segments, centred legend with brand underlines, one-decimal percentages; Recent Creators tiles with display
      name / @handle / followers (Subscribers for YouTube) / niche / platform badge (v1.40.0).
- [ ] [P2] [dashboard] Dashboard still shows demo data (`PLATFORMS`, `RECENT_CREATORS`, `STATISTICS`): feed
      `PlatformDistributionCard.set_items()` from saved assets per platform and Recent Creators from the newest saved
      creators when the owner wants real data there (v1.40.0 made both data-driven, wiring not done).
- [x] [P1] [dashboard] Recent Videos and Top Performing Creators in one row (2 : 1), bottom row Tasks + Activity
      (v1.39.3).
- [ ] [P2] [dashboard] At 150 % (maximized) the fit-window factor clips the 5th Recent Videos row and the Video
      Activity x-labels (seen in v1.39.3 verify and again in v1.40.0 verify; not caused by these changes).
- [ ] [P3] [dashboard] Restored ~1280 x 800 window stacks Recent Videos / Top Performing Creators (2/3 width is too
      narrow for the video table's columns); owner to decide if one row is wanted there too (v1.39.3).
- [x] [P1] [assets] Asset Details: no empty bottom band, Linked Creators 3 + 2 centred grid, bigger Recent
      Performance, Quick Actions Open | Link + full-width Delete (Monetize / Edit buttons removed) (v1.39.2).
- [x] [P1] [creators] Category chip strip removed from the Creators page; niche + Favorites only via the Filter
      Creators funnel; gallery and Creator Details top-aligned under the header (v1.39.1).
- [x] [P1] [ui] Dropdowns / menus / submenus anchored to their control and inside the app / panel bounds (flip up,
      opposite-side submenus, capped height + scroll), app-wide via `popup_position.install` (v1.39.0).
- [x] [P1] [ui] One platform logo mapping everywhere (neutral icon for "Platform" / "All Platforms" / Unknown), country
      flags + "All Countries" globe (v1.39.0).
- [x] [P2] [reports] Reports filter menus with logos / avatars / asset pictures, one shared date popover (header +
      range field, replaces the Custom date range dialog), Top 5 real thumbnails (v1.39.0).
- [ ] [P2] [ui] v1.39.0 was verified at 100 / 125 / 150 % only with `QT_SCALE_FACTOR` emulation (maximized + restored);
      a check on the real Windows 125 % / 150 % display setting is still open.
- [ ] [P2] [tests] `test_v131_linked_creators...test_x_click_does_not_navigate` hangs offscreen (also on 92964ab, so
      pre-existing; found in v1.39.0).
- [x] [P1] [creators] Open Creator Page opens the creator's real platform page inside the Creators centre area
      (WebView2, Loading / Login required / Page error, Back restores the gallery state) (v1.38.0).
- [x] [P1] [creators] Profile browser showed Facebook (and others) in the mobile layout: the app-wide iPhone UA reached
      it; now a per-view desktop UA (`QWebView.setHttpUserAgentString`, which QtWebView 6.11 does have) (v1.38.2).
- [ ] [P3] [creators] Profile browser: `--force-device-scale-factor` from `webview2_mobile.py` is process-wide and still
      applies to it on runtimes that honour the flags (slightly smaller page text); per-view zoom is not exposed by
      QtWebView. Only worth doing if the owner finds the text too small (found in v1.38.2).
- [ ] [P3] [creators] Profile browser: no in-page Back / Forward buttons; browser state not remembered after restart.
- [ ] [P2] [creators] Instagram in the profile browser needs a saved Instagram session (Settings > Platform Accounts) or
      "Sign in here" once; without it the Login required card shows (expected, v1.38.0).
- [x] [P1] [creators] Profile browser showed "Login required" for Facebook / Instagram despite saved live cookies
      (host-only "instagram.com" cookie; cookies racing the first load of a new WebView2) (v1.38.1).
- [ ] [P3] [creators] Profile browser: when Facebook / Instagram rotate a cookie in the page, the next open re-applies
      the (older) saved value from Settings; harmless so far, but a session refreshed in-app is not saved back.
- [x] [P3] [webview] Desktop UA seen in v1.38.1 verification: the dev PC's WebView2 runtime 158 ignores
      `WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS` entirely (no flags on the msedgewebview2 command line); per-view UAs now
      make both views deterministic (v1.38.2).
- [ ] [P3] [webview] On runtimes that ignore `WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS` the Video Manager preview also
      loses `--force-device-scale-factor` and the occlusion / autoplay flags (UA is per view since v1.38.2). If the
      preview misbehaves on such a PC, pass the flags another way (found in v1.38.2, not changed).
- [x] [P1] [creators] Platform badge always showed Instagram (Grid / List / Details / dialog); shared platform helper,
      alias + URL detection, neutral "Unknown" badge (v1.37.0).
- [x] [P3] [videos] Video Manager creator options (`app/pages/videos.py`) no longer fall back to "Instagram" for a creator
      without a platform (`canonical_platform`, neutral Unknown) (v1.39.0).
- [ ] [P3] [creators] Old alias platform values ("yt", "IG", ...) are normalized on read only; an optional one-time
      migration could rewrite them to canonical labels (UNIQUE(platform, username_key) uses the raw text).
- [x] [P1] [videos] Video Manager "Import Excel" — real import with mapping preview + creator match (v1.19.0).
- [x] [P1] [videos] Import Excel polish: downloader headers, 3M/11.7K counts, Profile + Platform match, editable mapping,
      duplicate marks, mockup layout (v1.21.0).
- [x] [P2] [videos] Import Excel "Assign unmatched": searchable creator picker (name / @handle search, avatar + platform
      badge, keyboard, selection by creator ID) (v1.22.0).
- [x] [P2] [creators] Creators pagination bar under the cards grid (counter, Prev / Next, lime active page, "30 / page"
      selector, reset to page 1 on search / filter / page-size change) (v1.23.0).
- [x] [P2] [videos] Video Manager "All Creators" multi-select dropdown (search, checkbox + serial + avatar/badge +
      @username, OR filter, ticks kept across searches, "All Creators" reset) (v1.23.0).
- [ ] [P3] [creators] Pagination: the chosen page size is not remembered after a restart (always 30); no keyboard
      shortcut for Previous / Next page.
- [ ] [P3] [videos] "All Creators" dropdown: the ticks are not remembered after a restart, and the other Video Manager
      filters (niche, status, …) are still single-choice combos.
- [ ] [P3] [videos] Import Excel: the per-row Creator dropdowns are still plain combos; they could reuse
      `CreatorPicker` (owner to decide - one picker per row costs more widgets on big files).
- [ ] [P3] [videos] Imported videos store the creator by username (`VideoRecord.creator_username`), not by creator ID,
      so two saved creators with the same handle on different platforms share one creator filter entry.
- [ ] [P3] [videos] Import Excel: no "remember my mapping" per file layout; mapping is detected again each time.
- [ ] [P3] [videos] Import Excel: a creator missing from Creators can only be assigned to an existing creator; add
      "Create @handle" from the preview row (would call the Add Creator flow).
- [x] [P3] [videos] Real video thumbnails (local-file frame / platform thumbnail, disk cache, async) + Play icon (v1.24.0).
- [x] [P1] [videos] Video Details player really plays in the panel (local file or yt-dlp stream with saved cookies;
      Instagram fallback = Reel preview) (v1.24.0).
- [x] [P2] [videos] Header + row checkboxes clipped in the Video Manager table -> 40 px column, equal centred boxes (v1.24.0).
- [x] [P2] [videos] Video Manager "All Niches" cascading menu (icons, hover + chevron, Hair & Beauty sub-niche flyout,
      window-clamped heights, two-way sync with All Sub-Niches, reset semantics) (v1.27.0).
- [x] [P2] [data] DB-backed niche taxonomy (10 main niches, 83 sub-niches, Lucide icons) shared by the Creators
      Filter Creators panel and Video Manager; migration into link tables keeps the original texts (v1.29.0).
- [x] [P2] [creators] Filter Creators panel to the owner's mockup (Audio Type / Country | Platform / Favorites | Main
      Niche rows, searchable two-column Sub-Niches with icons + live counts, Apply / Reset) (v1.29.0).
- [ ] [P3] [videos] Niche cascade: selection not remembered after a restart; the Creators category tabs above the grid
      still list the raw stored niches ("Protective & Textured"...), not the 10 DB niches (owner to decide).
- [ ] [P3] [data] Niche taxonomy has no editor UI (add / rename niches = edit `niches_taxonomy.json` or the DB tables);
      Add / Edit Creator forms still offer the old niche list; "Durags/Bonnets" has no new sub-niche (kept as text).
- [ ] [P3] [data] A saved video whose own niche text is unmatched takes its creator's first mapped sub-niche's niche
      (rule 5 in `niche_taxonomy`); review with the owner if that is wanted.
- [ ] [P3] [videos] Thumbnail disk cache (`<data dir>/video_thumbnails`) has no size limit / eviction; failed rows are
      retried only after a restart (no "refresh thumbnail" action).
- [x] [P1] [videos] Video Details seek bar: click / drag did not move the video (QSlider ms range + pageStep 10) ->
      `SeekSlider` click-to-position, drag scrub, no positionChanged fight; durations verified (v1.25.0).
- [x] [P2] [videos] Player Stop button removed; Expand / Collapse inside the Video Details panel (details hidden,
      header + Back to List kept, playback state kept); translucent overlay control bar (v1.25.0).
- [x] [P2] [videos] Video Details idle preview shows the selected video's real blurred thumbnail + ▶ + "Play Video"
      only (subtitle removed), updates on selection change (v1.25.0).
- [ ] [P3] [videos] In-panel player: DASH-only sources (no progressive file) play without audio; Expand is inside the
      panel only (no OS fullscreen); control bar never auto-hides (covers the bottom 40 px of the video); Facebook /
      TikTok streams depend on yt-dlp support and saved cookies (Instagram verified, Facebook verified at player level).
- [ ] [P3] [videos] Poster background uses the 192x132 table thumbnail cache (fine blurred; a sharper poster would need
      a larger cached image).
- [ ] [P3] [data] The real creators.db in `%LOCALAPPDATA%\CreatorManagerPro\NativeWebView2PreviewTest` had 0 videos on
      2026-12-10 while the owner's screenshots show 687 videos: confirm which data dir / copy the owner runs.
      2026-12-11: every creators.db on every drive of the PC was listed (outside Temp only test copies; the real one
      has 14 creators / 0 videos) -> the 687-video data is not on this PC; ask the owner for the folder or a copy.
- [ ] [P3] [deps] `yt-dlp` needs regular updates when platforms change (pip install -U yt-dlp).
- [ ] [P2] [videos] Hide / remove the 32 demo videos once real imports are in use (owner to decide).
- [ ] [P3] [videos] "Add Video" still adds a session-only demo row; save it to library_store too.
- [x] [P1] [data] Video Manager reads `library_store` videos (v1.19.0; Excel Sync + Import Excel rows show there). My Assets is wired since v1.8.0.
- [x] [P2] [assets] My Assets cards: 3-dot buttons removed; selected cards = lime border + top-right lime checkbox;
      right-click menu Select All / Unselect All / Open Asset / Edit Asset / Link / Unlink Creator / Delete Assets (N)
      with icons + dividers; Open / Edit disabled at 40 % for 2+; multi-asset Link / Unlink (v1.26.0).
- [ ] [P3] [assets] Multi-asset Link / Unlink shows a creator as Linked only when every selected asset has it; there is
      no "partly linked" state (unlinking from one asset only = right-click that asset alone).
- [ ] [P3] [assets] Right-click menu has no keyboard shortcuts (Ctrl+A / Delete) and no Mark as Monetized entry
      (still in the details Quick Actions); the window version label still reads v1.0.0 (never bumped).
- [ ] [P3] [assets] My Assets still mixes the fictional demo assets (in memory) with saved assets — remove the demo rows once the owner confirms.
- [ ] [P3] [assets] No UI yet to bring back deleted demo assets (`library_store().restore_deleted_demo_assets()` exists);
      no Shift+click range select and no Ctrl+A shortcut on My Assets (drag / Ctrl+click / right-click Select All only).
- [ ] [P3] [assets] Add Asset Auto Import: unknown followers are saved as 0 (column is INTEGER NOT NULL); the 'Import Assets' header button is still a demo placeholder.
- [x] [P2] [videos] (v1.44.0 done: real queue, folders, captions, drag-out) Real video download pipeline (Download / Bulk Download only flip status to "Downloaded"). Since
      v1.24.0 the player / thumbnails already use `videos.local_path` or `<data dir>/video_downloads/<media_key>.<ext>`,
      so a downloader only has to write the file there (`video_media.resolve_stream` gives the direct URL).
- [ ] [P2] [videos] Real upload / scheduling (Mark Uploaded / Bulk Upload are status-only).
- [ ] [P2] [settings] Settings tabs: General, Download, Upload, Storage, Appearance, Notifications, Advanced (disabled).
- [ ] [P3] [dashboard] Date range button and statistics wired to real data.

- [ ] [P2] [assets] YouTube sync: add auto sync (e.g. every 6 h while the app runs) so 24h gains fill without Sync Now;
      a source for subscribers / channel total views (`asset_metrics` is ready, nothing writes it); RSS lists only the
      15 latest uploads (older videos keep their last snapshot). Instagram / TikTok / Facebook asset sync not built.

- [x] [P3] [assets] Link Creators dialog Unlink — done in v1.20.0 (Manage Linked Creators: row + bulk Unlink).
- [ ] [P3] [assets] Demo assets keep links in memory only (not saved; Creators > Link to Asset lists saved assets only).
- [ ] [P3] [creators] Creators multi-select: no Shift+click range and no Ctrl+A; a filter change drops hidden cards from
      the selection (same as My Assets). Since v1.23.0 the selection spans all pages of the current results (the drag
      box and Ctrl+click act on the cards of the current page). Creators that share a username on two platforms share one selection key.
- [ ] [P3] [creators] The owner's real data had no saved assets on 2026-12-10, so Link to Asset was verified on a temp
      copy with one added asset — the picker says "No saved assets yet" until one is added in My Assets.

## Technical debt / possible bugs
- [ ] [P3] [tests] `test_v130_responsive` hangs at `ScalerTests.test_saved_zoom_is_ignored` (also on the v1.44.0 HEAD
      copy, checked 2026-12-16); run it alone with a timeout until fixed.
- [ ] [P3] [assets] Linked Creators: a handle that is not a saved creator (demo assets' fictional creators) cannot be
      opened in Creators (short notice instead); no undo after Unlink (re-link via Manage).
- Responsive (v1.30.0): moving the window between two real monitors with different DPI was not tested on hardware
  (only QT_SCALE_FACTOR 1.5 / 2 on one 100 % screen). `clipped_controls` in the tests only checks a control's own
  width, not clipping by its parent - verify new layouts on screen.
- [ ] [P2] [gemini] Gemini Web Chat often answers "Sorry, something went wrong" / "I encountered an error" or times out
      (seen live 2026-12-03 for most prompts, even "2+2"; only very short echo prompts always work). Bulk import retries
      (12/30/60 s) and marks the row Failed with the reason; Retry Failed works later. Owner: Re-login Gemini Web Chat
      in Settings or add a Gemini API key; next agent: investigate `gemini_web.ask` (model / headless) — file is frozen.
- [ ] [P2] [tiktok] TikTok shows no video grid to headless browsers (item_list blocked) -> no captions / audio hints;
      Gemini analyses the TikTok bio only. A full TikTok cookie export gets HTTP 403, only login cookies are sent.
- [ ] [P3] [youtube] Subscriber / video counts are YouTube's rounded text ("8.89M", "1K videos"); channel country
      (About panel) is not fetched. YouTube A/B-tests the header: fetch retries up to 3x when subscribers are missing.
- [ ] [P3] [facebook] Facebook followers are the rounded "51M followers" text from the page; Facebook can change the
      page JSON (`profile_social_context`, `best_description`, `profilePicLarge`) — see `platform_profiles.parse_facebook_page`.
- [ ] [P3] [excel] Followers come back from the tool in short form ("9.4M"); sheets use autofilter + conditional formatting, not Excel Table objects; clearing required cells in Excel can flag a row Invalid.
- [ ] [P3] [excel] Creator YT Status / Notes live in `library_store.creator_extras`, not in creators.db.
- [ ] [P3] [bulk] Import settings are queue-wide: changing Minimum followers while rows are queued applies to them too.
- [ ] [P2] [instagram] Live 2026-12-06 (v1.10.0 check, temp data copy): Instagram profile fetches failed "session may be
      limited" and the Instagram session check answered HTTP 302 — re-test Settings > Instagram, refresh cookies if needed,
      then Retry Failed.
- [ ] [P3] [bulk] v1.10.0: Clear only clears the text box, so finished / failed rows are removed with "⋮" > Remove from
      queue (a finished queue is still cleared automatically by the next Add to Queue or app restart). Ask the owner if a
      "Clear queue" action is wanted. Saving mode has 2 options (no "Save all" — unverified rows can't be saved).
- [ ] [P3] [bulk] Headless mode off opens a visible Chrome window for every Gemini Web Chat analysis (by design).
- [ ] [P3] [config] `WEBVIEW2_APPLICATION = "NativeWebView2PreviewTest"` (QApplication app name) differs from the QSettings
      name "Creator Manager Pro" — rename carefully (changing it moves the WebView2 profile/cookie folder).
- [ ] [P3] [build] No packaged .exe yet (PyInstaller/Nuitka) — WebView2 plugin DLLs must be bundled.
- [ ] [P3] [gemini] Web Chat selectors may break when gemini.google.com changes — keep `gemini_web.py` tests current.
- [ ] [P3] [settings] Cookie checks use unofficial web endpoints (Instagram web_form_data, TikTok passport account
      info, YouTube /account, Facebook /settings); if a platform changes them, update `platform_sessions._check_*`.
- [ ] [P3] [settings] Instagram check: username comes back empty live (users/<id>/info best effort) — the card shows no
      account name for Instagram. Find another source for the username if wanted.
- [ ] [P3] [settings] Gemini bar is one row only when the bar is ~1250 px wide (two rows at 1280 / 1440 windows).
- [ ] [P3] [settings] Old `CookieSecurityPanel` and the full `GeminiCard` are no longer shown in Settings (kept for
      compatibility / shared helpers); remove once nothing imports them.
- [ ] [P3] [settings] Imported Instagram cookies reach WebView2 only in memory until the preview browser is created
      (unchanged behaviour); the session test uses HTTPS, not WebView2.
- [ ] [P3] [tests] Add tests per page (filters, add/edit/delete flows) as features become real.

## Done (recent)
- [x] [P2] [assets] Asset Details Linked Creators: "×" unlink badge on each avatar with Cancel / Unlink confirm (saved
      at once, counts + card refresh, creator kept); avatar / @handle opens the creator in Creators (paged, details
      open) (2026-12-11, v1.31.0).
- v1.30.0 responsive / HiDPI layout: shared UI scale, fluid base font, Interface size zoom, balanced grids,
  min window 900 x 640, My Assets narrow-column wrap, Filter dropdown chevron padding fix.
- [x] [P1] [assets] My Assets real YouTube channel sync: Channel ID saved, Sync Now (public RSS), dated snapshots with
      source + time, views "—" when missing, Last Sync, Stale on failure, 24h gain from two dated counts (2026-12-09, v1.12.0).
- [x] [P2] [assets] My Assets multi-select: drag box, Ctrl+click, checkbox on selected cards, right-click Select All /
      Unselect All / Delete Assets (N); single + bulk delete share one function; deleted demo assets stay deleted after
      restart (`deleted_demo_assets` table) (2026-12-07, v1.11.0).
- [x] [P1] [creators] Add Creator > Auto Import rebuilt per mockup: URL Queue (Add to Queue / Paste / Import File / Clear,
      URL list), Import Results, Import Settings (Saving mode) + Gemini Analysis (Gemini, Headless mode) cards
      (2026-12-06, v1.10.0).
- [x] [P1] [settings] Platform Accounts & AI per mockup: brand logos, status line + pill, always-visible Credential Setup,
      Paste / Import (validated) / Clear / Test / Save wired, Cookie Help dialog, Gemini AI bar; YouTube Connected verified
      live with fresh cookies; Instagram check fixed for the new web_form_data answer (2026-12-06, v1.9.0).
- [x] [P3] [creators] Import Queue footer shows the latest failed row's short reason with a red alert icon (tooltip = full error), restored after restart; normal progress line when no failures (2026-12-06, v1.8.1).
- [x] [P1] [assets] My Assets > Add Asset dialog: Auto Import (links -> fetch -> Gemini niche/country, Detected Assets table, Edit / Remove, Save only Ready rows) + Manual Add; saved assets in library_store and shown on the page (2026-12-06, v1.8.0).
- [x] [P1] [excel] Excel Sync: template, bidirectional sync, conflict preview, backups, Sync History, Auto Update (2026-12-04, v1.7.0).
- [x] [P1] [creators] Bulk Add Creator: Auto Import for Instagram / TikTok / YouTube / Facebook links + Excel/CSV/TXT,
      persisted queue with Pause / Resume / Stop / Retry Failed / restart resume, Review before saving (2026-12-03, v1.6.0).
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

- [ ] [P3] [assets] Linked-creator photo refresh: Instagram profile fetch needs a live IG session (dead on 2026-12-08); generic IG photos stay initials until cookies are refreshed.
- [ ] [P3] [settings] Platform Accounts: typing cookies by hand (no paste) is not auto-tested; use Test? (currently Test only checks saved cookies).
- [ ] [P3] [creators] Quick Add uses the shared import queue settings (workers, Gemini, Review before saving): with
      "Review before saving" on, rows wait in Add Creator > Auto Import ("waiting for review"). No per-row Retry on the
      skeleton; failed links are listed in the notice (Retry Failed in the Auto Import tab).

## 2026-12-11 (v1.35.1)
- [x] Creator Details: compact header/stats, fixed 12 px gaps around Recent Videos, 50/50 Quick Actions footer.
- [ ] Full test run stalls in test_v129_filter_taxonomy (VideoManagerDbTaxonomyTests.test_cascade_reads_db_names_and_saved_video_links).
- [ ] Creator Details at 125% / 150% Windows display scale.

## 2026-12-12 (v1.36.0)
- [x] Video Manager one-click clipboard import (Fetching / Ready / Failed + Retry, SQLite save).
- [ ] Dismiss button for failed import cards; keep "—" for empty counts after restart (store NULL instead of 0).
- [ ] Distinguish Instagram "not found" from "login required" in the fetch error mapping.

- [x] v1.65.3: dark mode paint colours wrapped with `theme.c()`; System mode removed.
- [x] v1.65.4: Light / Dark switch live without restart (sheets, icons, painted colours).
- [x] v1.65.5: Video Manager drag-out freeze (card.grab) fixed.
- P1 (APPROVED 2026-12-30, mock_ms_card.png): Music Swap per-card button + right-click + queue + status on cards + Music Swap tab + top pill (Video Manager).
- P1 (mockups sent 2026-12-30, waiting yes): creator page Music Swap (mock_ms_creator.png) + full reel menu (mock_creator_menu.png: Download again, Download + swap music, Swap music, Review, Restore, Copy caption/link, Mark uploaded / not uploaded / not new, Open in Video Manager / Instagram).
- P3 (dark): Video Activity legend "Uploaded" swatch is lime while the bar is light grey.
- P1 (v1.64.0 follow-up): companion Chrome extension with the same analytics card (owner asked; CMP browser first).
- P2: Facebook analytics: audio type + country not on the page (done: reels views/likes/comments/length/date in v1.64.2).
- P3: TikTok country only when TikTok gives the region.
- P1 (v1.65.6): Music Swap in Video Manager: Music column chips, Music Swap tab + count, running pill, row music button (mock_m2).
- P1 (v1.65.7): Music Swap review dialog: segment timeline edit, Original/New toggle, Regenerate, Apply & save (mock_m3).
- P1: Music Swap detection misses quiet background music under loud sound effects (satisfying/ASMR shorts; live 2026-12-26: 0-27.8 s of a 36 s miniature-cooking short kept the original music). Try a lower threshold or a Gemini segment check.
- P2: Music Swap uses the engine's Gemini profile; reuse CMP's Gemini login instead.
