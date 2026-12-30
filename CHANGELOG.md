


# CHANGELOG.md

All notable changes. Newest first. Format: `## [version] - date - title`.

## [1.65.7] - 2026-12-30 - Creator page reel menu + Music Swap on reels
### Added
- Creator page (in-app browser): every reel gets a three-dots button on hover, and right-click on a reel opens the
  same CMP menu: Download / Download again, Download + swap music, Swap music, Play in CMP, Cancel music swap,
  Review new music, Restore original music, Copy caption, Copy link, Mark as uploaded / not uploaded, Mark as not
  new, Open in Video Manager, Open on Instagram (TikTok / YouTube / Facebook).
- Music Swap status on the reels: "In queue #1", "Swapping" with a "Making new music 45%" bar, "New music ready"
  with Play new / Review, "New music" after keeping it, "Music swap failed"; the legend bar shows
  "Music: 1 running · 1 in queue". Same queue as Video Manager.

## [1.65.6] - 2026-12-30 - Music Swap in Video Manager
### Added
- Lime music button on each downloaded card, and right-click on a card opens its menu (Play, Open folder, Swap
  music, Swap music for N selected, Review new music, Restore original music, Cancel music swap ...).
- Every video is its own job; the queue runs one at a time. The card shows "In queue #2 · Cancel", "Making new
  music 62%" with Step 1-3 (Finding music / Generating / Mixing), "New music ready" with Play new / Review.
- Music Swap tab with its count, and a "Music Swap: 1 running · 2 in queue" pill (click = the tab).
- Review new music: Play new / Play original / Restore original / Keep new music. Restore puts the kept original
  (Originals folder) back.
### Changed
- The Music Swap engine runs below normal priority and leaves two CPU cores free; progress repaints only its own
  card (no page refresh) - CMP stays smooth while music is made. Cancel stops a running engine at once.

## [1.65.5] - 2026-12-30 - Smooth drag out of Video Manager
### Fixed
- Dragging a video out of Video Manager (to a browser upload box, a folder, a chat) no longer freezes CMP at the start
  of the drag: the drag picture now comes from the card's ready thumbnail instead of re-drawing the whole card
  (measured 0.3-0.8 s freeze before, about 0.02 s now).

## [1.65.4] - 2026-12-29 - Light / Dark switch live, no restart
### Changed
- Clicking Light or Dark in Settings > General > Appearance switches the whole running app at once, like a
  professional tool: page styles, every icon (sidebar, header, buttons, row actions), charts and rings, pills and
  inline colours. No restart and no question.
### Fixed
- Dark mode: the checked Settings tab shows its icon (dark on the lime pill).

## [1.65.3] - 2026-12-29 - Dark / Light mode done properly
### Changed
- Settings > General > Appearance has only Light and Dark (System removed). An old saved "System" opens in the mode
  Windows uses now.
- Switching mode asks once and restarts CMP, so every icon, chart and pill is built in the new mode (a live re-style
  left sidebar / header icons and some pills in the old colours). No keeps the current mode.
### Fixed
- Dark mode: colours painted in code now follow the mode (Dashboard / Reports / Assets rings and their %, chart grid and
  labels, Settings storage bar track, filter popups, date picker, checkboxes and toggles, pagination arrows, avatars).

## [1.65.2] - 2026-12-26
### Fixed
- Music Swap no longer fails a video when Gemini returns no music style: it makes the new music from the video's own
  tempo and key instead.

## [1.65.1] - 2026-12-25
### Changed
- Music Swap engine is now built into CMP: no MusicSwap folder needed. Settings > Music Swap > Install engine sets up
  PyTorch CUDA, Demucs and ffmpeg inside CMP's data folder (about 3 GB, safe to run again as Repair).
- Gemini login button for Music Swap's Gemini double-check.

## [1.65.0] - 2026-12-25
### Added
- Music Swap: every downloaded video is checked for copyrighted background music (MusicSwap AI engine: Demucs
  separation, local + Gemini detection) and the music is replaced with new AI music (Fal.ai), muted, or only marked.
- Settings > Music Swap tab: auto check, what to do when music is found, keep the original, detection, Fal.ai key,
  songs-with-lyrics model, mix (music level, duck, crossfade, loudness), engine folder.

## [1.64.2] - 2026-12-22
### Added
- Facebook analytics read the page's newest 12 reels: views, engagement, length, total views and upload pace.

## [1.64.1] - 2026-12-22
### Changed
- Link Assets list shows each asset's picture and platform logo; Facebook signed-in profile layout read correctly.

## [1.64.0] - 2026-12-22
### Added
- Quick Creator Analytics card on Instagram, YouTube, TikTok and Facebook creator pages in the in-app browser: 10 real metrics, Link Assets and + Add & Link Creator.

## [1.63.0] - 2026-12-22
### Added
- Appearance in Settings > General: Light, Dark or System (follows Windows). Dark mode is made from the light design, lime stays.

## [1.62.0] - 2026-12-22
### Added
- Reel seek bar on Instagram reels in the in-app browser: time, lime seek line (click or drag) and a volume icon.

## [1.61.2] - 2026-12-22
### Fixed
- Instagram NEW tags: a video is NEW only if it was posted after CMP first checked the creator; old wrong NEW tags clear themselves.

## [1.61.1] - 2026-12-21
### Fixed
- CMP list: reads Instagram's current reels list (the old API answered 404) - tested: 689 reels in about a minute.

## [1.61.0] - 2026-12-21
### Added
- Creator page "Instagram | CMP list": CMP reads the creator's whole reel list in the background (views, likes, date,
  thumbnail) and opens its own grid straight at your last uploaded video, with the 30 older or newer ones; Refresh
  reads only new posts. Download / Mark uploaded on each tile; click opens the reel.

## [1.60.5] - 2026-12-21
### Changed
- Last uploaded: fast jump - the page jumps to the end as soon as new posts load (about 3x faster); press again to stop.

## [1.60.4] - 2026-12-21
### Fixed
- NEW tags: only posts above the videos CMP already knows count as new (older posts loaded while scrolling do not).
### Added
- Creator Details: "Show new" highlights the new videos on the page; "Not new? Clear" removes wrong NEW tags.

## [1.60.3] - 2026-12-21
### Changed
- "Last uploaded" now goes to the creator's newest upload from the library, loading older posts until it is found.

## [1.60.2] - 2026-12-21 - Last uploaded jump
### Added
- Creator page bar: "Last uploaded" scrolls to the newest video you uploaded and highlights it.
- The which-assets question shows each asset's picture and platform icon.

## [1.60.1] - 2026-12-21 - Uploaded per asset
### Added
- "Uploaded 1/2" on Video Manager cards for creators in several assets; click to tick the assets.
- After a drag, "Which assets did you upload it to?" with one tick per asset.

## [1.60.0] - 2026-12-21 - One video, several assets
### Added
- A creator linked to several assets: one download, hard-linked into every asset's folder (no extra disk space).
- Mark Uploaded moves a file only when no program is using it (a running browser upload is never broken).
- Creator Details > Recent Videos shows the real thumbnail with the platform icon.

## [1.59.3] - 2026-12-21 - File & caption settings (Clipro)
### Added
- Settings > Download > File & caption: File format (Video ID + .txt / Title + Hashtags rename / Video ID only),
  Caption length, Limit hashtags, Remove @mention - Clipro's logic.
- "Save downloads under which asset?" shows the folder the download goes to.

## [1.59.2] - 2026-12-21 - CMP popups, mark Uploaded without download, copy caption
### Changed
- Every message box (delete, warning, info, ~50) is a CMP-styled card; "Choose asset folder" too.
### Added
- Creator page: "Mark uploaded" on videos CMP has not downloaded (undo by clicking "Uploaded"); Download still works.
- Creator page: copy-caption button - the caption pipeline runs on the platform caption without a download.

## [1.59.1] - 2026-12-21 - Drag-out polish, own taskbar icon
### Changed
- "Mark as Uploaded?" after a drag out of the creator page is a CMP-styled dialog (thumbnail, file name, Caption
  copied, Don't ask again).
- A drag out of the creator page copies the video's caption to the clipboard.
- File drags carry only the files (like Explorer) and their data stays alive after the drop (Facebook upload box).
- CMP has its own taskbar entry and lime crown icon instead of Python's.

## [1.59.0] - 2026-12-20 - CMP Channel Insights
### Added
- YouTube channel pages in the in-app browser (Creators and My Assets) show a "CMP Channel Insights" card (views of new
  uploads, subscribers, average per Short / video, uploads per week, engagement, best day), an outlier score and a
  views/day + likes strip on every video thumbnail, and a Details report (7d / 30d / 90d, charts, video table, Refresh,
  Export CSV). Data from CMP's own reads, cached in channel_insights.db.
- Settings > Creator Browser: "Show channel insights" (default on).
- Tests: tests/test_v173_channel_insights.py.

## [1.58.0] - 2026-12-20 - Settings redesign
### Changed
- Settings has exactly five working tabs in a pill bar (General, Platform Accounts, Download, Creator Browser,
  Local AI); the active tab is a charcoal pill with a lime icon. Placeholder tabs (Upload, Storage, Appearance,
  Notifications, Advanced) removed. Rounded white cards with soft shadows, lime iOS-style toggles, sticky bottom bar
  with "Reset to defaults" and "Save changes".
- Platform Accounts: compact platform tiles (logo, name, status); a click opens the full cookie panel (all old
  controls). Gemini AI is a one-column lavender card.
- Download: cards Video selection, Quality (720p | 1080p | Best), Downloads, Caption pipeline (all old controls kept).
- The Caption card's "Local AI ▾" dropdown moved to Settings > Local AI; "Import from Clipro" removed from the UI.
### Added
- General tab: data folder (Open / Copy path), storage usage and a safe "Clean temp & cache" (browser caches + CMP
  temp only), About (version, Open GitHub).
- Creator Browser tab: Show status marks, Hide done videos by default, Show hover download button, Show control on
  opened video, Download again quality, Mark as Uploaded when dragged out (default on), Ask before marking (default
  off). A drag of a downloaded video out of the creator page now marks it Uploaded like Video Manager's drag.
- Local AI tab: GPU card (free-VRAM ring on NVIDIA, Ready / Busy), Model card (download / pause / resume / cancel,
  remove, Choose model folder…, expected path + Open folder / Copy path), Engine card (CUDA / Vulkan), Caption quality
  toggles (Repair missing emoji with DeepSeek, Warn when GPU memory is busy).
- Tests: tests/test_v172_settings_redesign.py.
### Fixed (session 2)
- Download tab drops to one column on narrow windows instead of a horizontal scroll (two-column minimum no longer
  forced; long Caption card notes clip with a tooltip).
- Gemini AI card no longer paints empty the first time Platform Accounts opens.
- Storage legend has clear colour dots in one row; Creator Browser preview moves under the toggles when narrow.

## [1.57.0] - 2026-12-20 - Drag a downloaded video out of the creator page
### Added
- **Drag a downloaded video file straight from the creator page**: hover a Downloaded card (or open a downloaded
  video) and a lime grip appears at the card's bottom-right (beside "Downloaded" on an opened video). Drag the grip
  onto a browser upload box, a folder in Explorer, or a chat (WhatsApp / Telegram) - the real video file is copied,
  the same as dragging a card in Video Manager. The drag shows the video's picture and file name.
- If the file was moved, renamed or deleted, nothing is dragged and the page says "Video file not found - it was
  moved, renamed or deleted. Download it again." A plain click on the grip explains how to use it.

## [1.56.2] - 2026-12-20 - Opened video: one clean control, no grid overlays over the player
### Fixed
- **No more creator-page marks over a playing video**: when a video is opened on the creator page (Instagram reel
  window or /reel/, TikTok video, YouTube Short or watch page, Facebook reel / video), the grid frames, date chips,
  hover buttons and the count bar are hidden.
### Added
- **One control for the opened video** at the player's top-right (moved down / beside it when the platform's own
  buttons are there): its status (NEW / Downloaded / Uploaded) and a lime download button, or for a downloaded video
  "Download again" with the quality chip (default from Settings) and "Already downloaded <date>". The download goes
  through the normal queue and the control updates live; back on the grid the cards show the right marks.
### Fixed
- Facebook: a video shown twice on the page (Latest Videos + the Videos grid) now gets its mark on the copy you see.

## [1.56.1] - 2026-12-20 - Local AI fixes: ffmpeg fallback, emoji repair, VRAM-busy warning, test temp cleanup
### Fixed
- **ffmpeg on a fresh install**: `imageio-ffmpeg` is now in requirements; downloads, captions and Local AI find ffmpeg
  on PATH, else the imageio-ffmpeg binary, else `<data dir>/tools/ffmpeg.exe`, else Clipro's
  `%LOCALAPPDATA%\Clipro\bin\ffmpeg.exe` (found on the RTX 4060 test: no ffmpeg for CMP).
- **Local AI captions without an emoji are no longer thrown away**: they are repaired by DeepSeek / External API like
  Gemini answers; with no key, one neutral emoji (✨) is added when the emoji is the only thing missing.
- Tests no longer leave hundreds of `cmp_*` folders in %TEMP%.
### Added
- Warning (non-blocking) when the NVIDIA GPU has too little free memory for the Local AI model before llama-server
  starts (shown in the caption note and the log).

## [1.56.0] - 2026-12-20 - Clipro parity scraping
### Changed
- **Scraping now follows Clipro exactly** on YouTube, TikTok, Instagram and Facebook.
- **A Shorts / Reels link gives only Shorts / Reels**: a YouTube `/@channel/shorts` link lists only the Shorts tab
  (no long videos or lives first); `/videos` and `/streams` likewise. A Facebook `/reels/` link gives only reels.
- **No photo / slideshow posts**: TikTok photo posts are skipped while listing (they no longer take a place in your
  Top 30) and a photo post is never downloaded as an audio-only file - it is reported as skipped, not as a success.
- **"All + Min views / likes + Max N" stops as soon as N matching videos are found** on Instagram and Facebook too
  (Instagram nasa, 15 videos with 5M+ views: 21 s instead of 173 s).
- **Download quality like Clipro**: TikTok / Instagram / Facebook use Clipro's resolution formats; Facebook videos
  that are not H.264 (e.g. 1080p AV1) are converted to H.264 after the download, like Clipro does.
### Fixed
- Instagram reels whose views / likes did not come with the profile page are read one by one (Clipro media/info).
- Facebook reels without counts in the page data get their reel page opened (Clipro): views from the grid, likes
  from the reel's action rail, comments from the page - every row has views and likes.
- TikTok and Facebook comments counts are kept.

## [1.55.0] - 2026-12-20 - Video status marks + one-click download on the creator page
### Added
- **Creators > Open Creator Page now marks every video on the creator's page** (YouTube, TikTok, Instagram,
  Facebook): orange **NEW** (appeared since you last checked and not downloaded yet), green **✓ Downloaded**, blue
  **↑ Uploaded**, and a frosted **Done** card when a video is both downloaded and uploaded, with a coloured ring and
  the download / upload date. Marks follow your Video Manager library, so they update live.
- **Floating count bar** on the page: N New · N Downloaded · N Uploaded and a **Hide done** switch that hides the
  videos you already downloaded and uploaded.
- **Creator Details: "● N new videos since last check"** card with **Download new**, which downloads those videos
  with your normal download settings (folder, resolution, caption).
- **One-click download on hover**: hover a video and press the round lime download button. A video you already
  downloaded shows **Download again** with a quality chip (**1080p ▾**: Best / 1080p / 720p, default = Settings >
  Download > Resolution) and "Already downloaded <date> · download again?". The card shows "Downloading…" and then
  Downloaded.
### Notes
- The first time you open a creator's page CMP only remembers the videos already there (nothing is marked NEW); from
  the next visit on, videos that were not there before are NEW until you download (or upload) them.
- Videos appear on the page as you scroll, so CMP sees (and marks) the videos the page has loaded.

## [1.54.1] - 2026-12-20 - Real scrape test fixes: Facebook pages without a Reels tab, stuck Facebook downloads
### Fixed
- **Facebook pages without a Reels tab (e.g. NASA) showed only the first screen** (21 videos for Top 30, never more
  for "All"). The Reels tab of such a page is empty, so CMP now scrolls the page's **Videos** tab instead, with views,
  likes and date for every video. Real test: NASA Top 30 -> 30, All · max 60 -> 60 (was 21 / 21).
- **A Facebook video could never download again after one broken try** ("HTTP Error 416: Request range not
  satisfiable" in ~4 s on every retry, because of the leftover `.part` file). CMP now deletes that video's partial file
  once and downloads it again from the start (real test: the stuck 16-min MrBeast reel then downloaded, 1080p).

## [1.54.0] - 2026-12-19 - Local AI captions like Clipro: download, engine, import from Clipro
### Added
- **Settings > Download > Caption > "Local AI ▾"** now works like Clipro's Local AI menu: it shows your GPU and the
  model for it (8 GB GPU: Qwen3-VL 8B Q4, 5.8 GB) with **Download** (progress, speed, time left, Pause / Resume /
  Cancel; checked against Clipro's pinned checksums), the llama.cpp engine (**Get CUDA · 767 MB** on NVIDIA, about
  2x faster, or **Get Vulkan · 39 MB** for any GPU), and **Import from Clipro** when Clipro already downloaded the
  model: it is copied into CMP's own models folder (instantly, without a second copy, when both are on the same
  drive) and Clipro's folder is left as it is. **Delete** removes the model and engine again.
- Downloads keep running when the menu closes; the Local AI dot turns orange while one runs.
### Changed
- "Not installed" now says "Download … or import the model Clipro already downloaded" instead of "the model download
  is not built into CMP yet".

## [1.53.0] - 2026-12-19 - Profile scrapes read the whole profile; no Play icon in the card footer
### Fixed
- **Online mix showed only ~9-10 videos of an Instagram creator.** CMP read only the first 12 posts of the profile
  (the videos among them). Now, with your Instagram cookies saved in Settings > Platform Accounts, CMP opens the
  creator's Reels tab in the background browser and scrolls it like Clipro does until Top N (or Max videos / the
  whole profile for "All") is reached. Facebook pages work the same way with saved Facebook cookies (their Reels tab);
  without cookies Facebook still shows the first screen only.
- When the saved Instagram / Facebook session has expired, CMP says so instead of quietly showing a short list.
- TikTok profile links that point at one video or carry extra "?lang=…" parts are cleaned to the profile first.
### Changed
- **Video Manager grid cards: the Play icon next to Download is removed.** Click the thumbnail or the big Play
  circle to play a video inside its card, as before.

## [1.52.0] - 2026-12-19 - Scrape filter number boxes get arrows
### Changed
- **Scrape filter popover (Video Manager "Scrape: …") and Settings > Download "Video Selection & Filters":** Top
  videos, Max videos, Min views and Min likes are now spin boxes - click the up / down arrows to change the number
  (Top / Max videos by 5, Min views by 1,000, Min likes by 100; hold for faster steps) or type any number as before
  (500, 10K, 1.5M also work). Max videos shows "∞" for no limit. Apply, Save as default and Save changes keep the
  same saved values.
- The mouse wheel changes a number only after you click into its box, so scrolling the page never changes a filter
  by accident.

## [1.51.0] - 2026-12-19 - Online mix cards fill in their views and likes
### Added
- **Video Manager > Online mix: views and likes now appear on the online cards.** After a scrape (and for online
  cards already stored that still show "—"), each video's own page is read in the background and its exact views and
  likes (and comments, stored for later) fill in on the Grid cards and in the List View one by one, cards on screen
  first. The app never waits for it; the strip shows "· updating stats…" while it runs.
- The counts are saved with the stored scrape results, so they are read only once; a Full scrape or "Refresh online"
  reads them again.
- Min views / Min likes in the Scrape filter and the "Most views" sort use the filled counts as soon as they arrive
  (a video whose count is still unknown stays in, as before).
- Uses the same saved Platform Accounts cookies and yt-dlp setup as the listing, the download "Parallel" setting
  (default 3) and the TikTok / Instagram pacing of the downloads. Stop (scrape footer) and closing the app stop it; a
  video that cannot be read is skipped quietly (logged without any cookie values).

## [1.50.0] - 2026-12-19 - Performance opens as a page with Back
### Changed
- **My Assets > Recent Performance "Details ›" now opens Performance as a full page inside My Assets** (owner-approved
  mockup B) instead of a floating window over the grid. The page hides the asset grid and the Asset Details panel and
  shows a "← Back" button with the breadcrumb "My Assets › <asset> › Performance".
- **Back (or Esc) returns exactly where you were**: same asset selected, Details panel open, grid scroll kept.
- Same content as before: header with the platform logo and range (Last 30 days / 90 days / All), 4 KPI cards, Views
  over time + Upload frequency charts, the Videos table (now fills the page width and height), Last sync / Source,
  Sync Now and Export CSV. The X close button is gone (Back replaces it). A video's Open still shows it in the app's
  own browser.

## [1.49.1] - 2026-12-18 - External API key is a backup for DeepSeek captions
### Changed
- **Captions: the External API key is now a real backup for step 2 (DeepSeek).** When DeepSeek fails (no key, an
  error, no balance, a timeout), the same caption rewrite runs with the External API key before Gemini. It works with
  an OpenRouter key (sk-or-...) or a second DeepSeek key; an OpenAI-compatible address can be set in settings.ini
  (`captions/external_base_url`, `captions/external_model`). If both fail, Gemini and Local AI run as before.
- The caption result now records which provider wrote it ("caption by DeepSeek", "caption by External API
  (OpenRouter)", "caption by Gemini" ...) together with why an earlier step failed. Keys are never shown or logged.
- Settings > Download > Caption: step 2 shows "backup: External API" when that key is saved; the Ready pill no longer
  asks for a DeepSeek key when the External API key is there.
### Note
- In Clipro this row's optional plugin is a 2Captcha (captcha solver) key; such a key cannot write captions, so with
  it the backup just fails and Gemini runs.

## [1.49.0] - 2026-12-18 - Download tab redesign + Clipro caption pipeline
### Added
- **Settings > Download redesign** (owner-approved mockup mock_1): Clipro-style cards with line icons in rounded
  tiles - "Video Selection & Filters" (Top videos N | All videos, Max videos after filtering, Min views, Min likes,
  Resolution, Sort Newest | Most views), "Downloads" (master folder, folder structure, parallel 1-8, default 3) and
  "Caption". Two columns on a wide window, one when narrow.
- **Resolution** (Best / 1080p recommended / 720p): downloads take the best quality up to that height.
- **Folder structure**: Asset \ Creator (as before), Creator only, or Asset only.
- **Caption card ported from Clipro**: Open Gemini, Advanced ▾ (AI caption on/off, max length, DeepSeek model,
  Gemini wait / upload quality / retry, custom prompt), Local AI ▾ (GPU, model, models folder, status); AI CAPTION
  status pill (Ready / Off / Add DeepSeek key / Rules only); PIPELINE FLOW 1 Original → 2 DeepSeek → 3 Gemini →
  4 Local AI with on/off switches; ACCOUNTS: DeepSeek key and External API key (masked, eye, Test, balance) and the
  Gemini login (account name, e-mail, picture, Connected, Refresh, Logout - or Login).
- **New caption pipeline** after each download, in order with fallback: the original caption cleaned by rules,
  DeepSeek rewrite (one retry with the mistake), Gemini watching the downloaded video in CMP's own Chrome profile
  (no API key), the offline Local AI model (when installed), else the original caption (cleaned). Every caption
  is checked against the strict "Title emoji | #a #b #c" format.
### Changed
- The "Max views" field and the "Type Shorts / Videos / Both" option are removed (Settings and the Video Manager
  scrape popover). Old saved filters still load (those values are ignored).
- The yt-dlp version / "Update now" card is gone; yt-dlp still updates itself in the background at startup.
- The Per-asset override card is gone; each asset's own scrape filter is always allowed.
- The v1.44 single "AI provider + API key" captions are replaced by the pipeline (a saved DeepSeek key keeps working).
### Not included yet
- Local AI model download (several GB) - CMP uses a models folder that already has the model (e.g. Clipro's).

## [1.48.1] - 2026-12-18 - yt-dlp.exe engine, one Download settings tab, card volume, List View download states, Dashboard photos
### Added
- Downloads and profile scraping now run through the standalone **yt-dlp.exe** (kept in CMP's tools folder, like
  Clipro). It installs itself when missing and updates itself in the background at startup (verified against the
  official checksums; never slows the start). If it is missing or broken the built-in library is used, so nothing
  breaks. Settings > Download shows the yt-dlp version and an **Update now** button.
- Grid card player: hover or click the volume icon for a small vertical **volume slider**; click still mutes; the
  last volume is remembered while the app is open.
- **List View download states** (owner mockup mock_7): thin lime bar "Downloading 42%", "Queued" chip, lime
  "✓ Downloaded", red "Failed · Retry" with a light red row; a small progress ring on the row thumbnail. Click a
  running / queued row's status to cancel it, Retry downloads again.
- Every List View row has its own Download button (downloads just that video).
### Changed
- Settings: the separate "Scraping" tab is gone - Default scrape filter, Per-asset override and parallel downloads are
  in the **Download** tab (one parallel downloads control). The "Cookies status" card was removed (cookies stay in
  Platform Accounts).
- Video Manager shows **100 videos per page** by default (options 25 / 50 / 100 / 200 / 500), Grid and List.
- The ▷ button in a card's footer starts playback in the card on a single click.
- The List View header checkbox selects / clears every row on the page at once (no table rebuild); Download
  Selected and Download All work from the List View.
- Video Manager "All Creators" dropdown lists every creator from the Creators tab (with photos, search and numbers),
  not only creators that already have videos; each row shows its video count (a muted 0 when it has none).
- Dashboard: Recent Creators and Top Performing Creators show each creator's real profile photo (initials when there
  is none); Recent Videos show each video's real thumbnail; Recent Creators "Videos / Pending" counts come from the
  library (they always showed 0 before).

## [1.48.0] - 2026-12-18 - Card download progress on the Video Manager grid + Clipro download robustness
### Added
- Video Manager grid cards show the download state on the picture (owner mockup mock_6): a lime progress ring around
  the Play circle with the percentage while downloading, a dim ring + "Queued" chip while waiting, a lime check badge
  + "Downloaded" chip when done, a red ring + "Retry" (and a red card outline) when it failed - click Retry to try
  again.
- Click the ring of a queued / downloading video -> "Cancel download" (cancels just that video; it goes back to
  Pending).
- List View: the Download Status column shows the live percentage / "Queued" while a video is in the queue.
### Changed
- Downloads are more robust (ported from Clipro): up to 3 tries on a network error, waiting for the internet when it
  drops (that wait does not use up a try), TikTok / Instagram downloads start a little apart to avoid rate limits, and
  a video whose file is already in its folder is not downloaded again (its caption file is kept).
- The thin progress bar at the bottom of a card was replaced by the ring; the footer pill says "Downloading" /
  "Queued".

## [1.47.0] - 2026-12-18 - Online mix scrape filter, Clipro YouTube / TikTok scraping, Settings > Scraping, Quick Link
### Added
- My Assets > Asset Details > Linked Creators: lime **Quick Link** next to Manage. Copy a creator's profile link
  (YouTube, TikTok, Instagram, Facebook), click: the creator is added to Creators when new and linked to the asset;
  a toast says "Linked @handle · added to Creators" (or "already in Creators"). A clipboard without a profile link
  shows a friendly message.
- Video Manager Online mix: **"Scrape: Top 30 ▾"** chip with a filter popover - Top videos N | All videos, Max videos,
  Min views, Max views, Min likes, Sort Newest | Most views, Type Shorts | Videos | Both, Apply / Save as default.
  Clipro rules: Top N = newest N in profile order; a count the platform does not show never drops a video.
- Linked-creators dropdown: per-creator scrape status (✓ N scraped / ⟳ scraping x/y with a bar / ⚠ failed + Retry /
  not scraped), a **Full scrape** button per creator (whole profile, stored), footer progress + **Stop** (keeps what
  was found).
- Settings > **Scraping** tab (in the existing tab bar): default scrape filter, per-asset override switch, cookies
  status per platform (from Platform Accounts, Manage opens it), parallel downloads 1-8.
- Scrape results are stored (`online_scrape.db` in the data folder), so changing the filter or asking for "All" after a
  Full scrape needs no new scrape.
### Changed
- YouTube / TikTok profile listing ported from Clipro: YouTube tabs Videos -> Shorts -> Live read lazily (Top 30 of a
  big channel ~2 s), TikTok 3 tries with backoff and a per-video count lookup only when a filter needs it.
  Instagram / Facebook keep the v1.46 fetch for now.
- Parallel downloads: 1-8, default 3 (was 1-4, default 2).
- The Online mix strip stays visible while an asset's online mix is on (the Scrape chip is always reachable); the
  dropdown's Excel / Online counts moved to the row tooltip.
### Tests
- `tests/test_v157_scrape_quicklink.py`.

## [1.46.2] - 2026-12-18 - Real data only (no dummy / sample data)
### Changed
- The built-in sample data is off: Creators, Video Manager, My Assets, the Asset filter / download folders, Creator
  Details and the Dashboard show only what is saved in your database (empty states when nothing is saved yet).
- Dashboard numbers, charts, tasks, recent activity, recent / top creators and recent videos are computed from your
  saved data (like Reports) and refresh each time the Dashboard opens.
- Header shows "You / This PC" instead of the sample "Media Manager / Admin"; the sample "Storage Usage" card is hidden.
- My Assets: the made-up "+8.4% this month" follower trend is gone.
- A saved video's source link opens in the browser (the "Demo Source URL" popup is demo-mode only).
### Added
- One-time safety copy on first start: creators.db + creator_photos + asset_photos to
  `<data dir>\backups\pre_v1462_<timestamp>\` (copy only, nothing changed or deleted).
- `CMP_DEMO_DATA=1` turns the sample data back on (tests / screenshots).
### Tests
- `tests/test_v156_real_data_only.py` (20); existing tests opt in to sample data with `CMP_DEMO_DATA=1`.

## [1.46.1] - 2026-12-18 - Linked creator click opens the Creator Page directly
### Changed
- My Assets > Asset Details > Linked Creators: clicking a creator (avatar or @handle) switches to Creators, selects
  the creator (its page of the grid, card in view, Creator Details open) AND opens its Creator Page in the centre area
  (like Creator Details > Open Creator Page). Back to Creators returns to the gallery with the creator selected.
### Tests
- `tests/test_v155_linked_creator_page.py` (5).

## [1.46.0] - 2026-12-16 - Video Manager "Online mix" (linked creators' profile videos next to Excel videos)
### Added
- With an Asset picked, the Video Manager also shows each linked creator's latest online videos (up to 30, read from
  their YouTube / TikTok / Facebook / Instagram profile in the background, cached for 6 hours) mixed with the Excel /
  library videos. A video that is already in the library shows only once (its Excel card).
- "Excel | Online | Both" toggle before "Mixed | By creator" (asset only, default Both; Clear Filters resets it).
- Card badge "Excel" / "Online" (lime, globe) next to the platform logo; online cards show views / likes, @creator and a
  "Not in library" pill; Play works in the card; Download adds the video to the library and downloads it into the
  asset's creator folder (it becomes an Excel card); ⋮ menu: Download to library, Add to library, Add to Favorites,
  Open on platform, Copy link.
- Info strip above the grid: "Online: N creators loading from profile… · M creators from Excel", failures (e.g. TikTok
  IP block) per creator, "Refresh online". Skeleton cards while a creator loads.
- Creator dropdown rows show "Excel N · Online N" (lime globe tag; "…" while loading, "!" on failure).
### Changed
- Mixed / By creator / Shuffle, pagination, tab counts, search, niche / audio / download filters and Download All
  include online videos (they count as Pending Download; upload filters leave them out).
- Filter row widths tighten a little while an asset is picked so the longer row still fits.

## [1.45.1] - 2026-12-16 - Asset filter shows each asset's real logo
### Changed
- Video Manager Asset dropdown: each asset row shows the asset's real logo (the same picture My Assets shows) as a
  round avatar with a small platform badge (IG / YT / FB / TikTok) on its corner; assets without a saved picture show
  My Assets' initials circle with the badge. The closed button shows the picked asset's small round logo ("All Assets"
  keeps the layers icon). Local files only, nothing downloaded.

## [1.45.0] - 2026-12-16 - Video Manager asset mix (Asset filter, asset-aware creators, Mixed / By creator, Shuffle)
### Added
- Asset filter as the first item of the Video Manager filter row (layers icon, "All Assets" + every My Assets asset
  with its platform logo and linked-creator count).
- Asset-aware creator filter: with an asset picked it lists only that asset's linked creators (checkbox, avatar, video
  count) under "All linked (Mixed)"; pick all, several or one; closed label "3 creators · Mixed" / "@name" with stacked
  avatars. Without an asset it is the old "All Creators" filter.
- "Mixed | By creator" toggle and "Shuffle" (shown only with an asset): Mixed = the selected creators' videos
  interleaved round-robin in one grid, Shuffle = a new random order that stays the same across pages until shuffled
  again, By creator = grouped by creator. Tab counts, pagination, audio / download / upload / niche filters and search
  combine with it; Clear Filters resets asset, creators, mode and shuffle.
### Removed
- "All Sub-Niches" combo from the Video Manager filter row ("All Niches" stays and keeps working).
### Changed
- Filter row widths tightened so the row fits at the normal window width; no grey band behind the filter row.

## [1.44.0] - 2026-12-14 - Real downloads, caption pipeline, folder structure, drag-out + uploaded tracking
### Added
- Real video downloads (yt-dlp, Clipro's per-platform options ported; Platform Accounts cookies in memory; TikTok
  curl_cffi impersonation; Facebook public-caption fallback) in a background queue (1-4 parallel, Settings >
  Downloads). Card / row / Video Details Download, bulk "Download Selected", header "Download All" (current filters +
  tab). Live progress on the card ("Queued" / "42%" pill + lime bar); Pending -> Downloading -> Downloaded / Failed
  (retry with the same button or the menu).
- Folder structure: `<Master>\<Asset>\<@creator>\` (+ `Uploaded\`, `_Unassigned\`), Windows-safe names, Master folder
  in Settings (default `D:\CMP Videos`); asset chooser once per creator linked to several assets (remembered).
- Caption pipeline ported from Clipro (rules -> AI -> cleaned original): Settings > AI & Captions (on/off, Gemini /
  DeepSeek / OpenAI-compatible base URL, model, masked DPAPI key, max length, prompt) - Settings "Download" tab
  (now enabled) holds Downloads + AI & Captions. Caption saved in the DB and as
  `<video>.txt` next to the file.
- Drag-out of downloaded cards (Ctrl+click multi-select) into a browser upload page / Explorer (copy only); caption copied
  on drag start ("Caption copied"). Mark uploaded (menu + bulk) / accepted drop -> Uploaded with asset + time, file moved
  into `Uploaded\` (after 10 min for a drop), toast "Uploaded to <Asset> · Undo". Menu: Copy caption, Open folder,
  Retry download. Files are never deleted.
### Changed
- `requirements.txt`: + curl_cffi, yt-dlp-ejs. `videos` table: + caption_text, caption_source, original_caption,
  download_error, asset_name, downloaded_at, uploaded_at.

## [1.43.1] - 2026-12-14 - No blink before the splash, arrow cursor on the splash
### Fixed
- Launch blink before the splash: the app was started with `RUN_APP.bat` (no Desktop / Start Menu shortcut existed),
  so a `cmd.exe` console (`ConsoleWindowClass`, title "Creator Manager Pro") was on screen for 1-3 s while the bat
  import-checked PySide6 / Playwright / openpyxl / yt_dlp, then closed when `pythonw main.py` started. New launcher
  `Creator Manager Pro.vbs` (wscript, no window) starts `.venv\Scripts\pythonw.exe main.py` directly (falls back to
  `RUN_APP.bat` when `.venv` / PySide6 is missing); Desktop shortcut "Creator Manager Pro" (icon `app/resources/app.ico`)
  points to it. `RUN_APP.bat` now checks the package folders instead of importing them (console ~50 ms instead of 1-3 s).
- Five tiny "Creator Manager Pro" windows (136x56, `Qt6113QWindowIcon`) blinked over the splash: Dashboard > Recent
  Creators `CreatorGalleryCard` called `niche.setVisible()` before the niche `_TagPill` had a parent. Now parented first.
- Busy cursor over the splash: `MainWindow()` runs several seconds with no event loop, so after ~5 s Windows replaced the
  splash with a "Not Responding" ghost window (wait cursor). `app.splash.keep_alive()` (PeekMessage, PM_NOREMOVE, nothing
  dispatched) is called after each page is built; the splash also sets `Qt.ArrowCursor`.

## [1.43.0] - 2026-12-14 - Splash screen (design B)
### Added
- Startup splash (`app/splash.py`): frameless rounded card centred where the main window opens - lime panel with a
  creator / platforms line illustration (`app/resources/splash_illustration.png`), crown logo, name, tagline, thin
  lime progress bar, status ("Starting…", "Checking WebView2…", "Loading settings…", "Loading creators…", "Building
  interface…", "Ready") and version. Shown right after QApplication, before the heavy imports and `MainWindow()`;
  closes when the main window is shown (at least 0.8 s). Skipped with `CMP_NO_SPLASH=1`, offscreen and tests.
  Styles: `splash:start/end` block in `theme.qss`.
- `APP_VERSION` in `app/__init__.py` (1.43.0) - shown in the splash, the header (was a fixed "v1.0.0") and
  `QApplication.applicationVersion`.

## [1.42.4] - 2026-12-14 - No blank window flash on launch
### Fixed
- Launch no longer flashes tiny blank "Creator Manager Pro" windows before the main window. Cause:
  `SubNicheChecklist.set_entries` (app/widgets/filter_controls.py, built by Creators > Advanced Filter while
  `MainWindow()` is constructed) created each sub-niche `IconCheck` without a parent, and `_reflow()` called
  `item.setVisible(True)` before `grid.addWidget` adopted it, so every sub-niche briefly became its own native
  top-level window (216x61, title bar + crown icon). Items are now parented to the options widget at creation.

## [1.42.3] - 2026-12-14 - In-app browser Back / Forward and full editable URL bar
### Added (owner-approved by voice)
- In-app browser toolbar (Creators > Open Creator Page and My Assets > Open Asset share
  `app.widgets.profile_browser.ProfileBrowserPanel`): browser-style Back ← / Forward → arrows between
  "Back to Creators" / "Back to Assets" and the address bar. They step through the pages / videos visited inside the
  panel and are greyed out when there is no history in that direction. They never step back past the page the panel
  opened (the WebView2 boot about:blank page / an earlier creator); a guard steps forward again if that ever happens.
- Address bar (`UrlField`) shows the FULL current URL (e.g. `https://www.youtube.com/watch?v=...`) and updates on
  every navigation, including in-page (pushState) navigation. It is selectable / copyable; type or paste a URL and
  press Enter to open it in the panel (`https://` is added when the scheme is missing; only http / https web
  addresses, anything else restores the current URL); Esc restores the current URL. Long URLs elide at the right
  while not focused; full text on focus + tooltip. Placeholder "Type or paste a URL".
- New `arrow-right` line icon; QSS block "In-app browser Back / Forward ..." (`QToolButton#ProfileBrowserNav`, lime
  hover).
### Fixed (root cause found during the real-window check)
- The Qt webview2 plugin emits `urlChanged` / updates `QWebView.url()` only for new documents. YouTube (and Instagram /
  TikTok / Facebook) open videos with pushState, so the panel now polls `location.href` every 700 ms while a page is
  shown (`URL_POLL_MS`, `_poll_url`). `current_url()` (Open External) now returns that page too.
### Unchanged
- "Back to Creators" / "Back to Assets", Refresh (reload of the page on screen), Open External, login / error cards,
  session cookies, native surface rules.
### Tests
- New `tests/test_v150_browser_nav.py` (17): arrow placement, enable state, back / forward steps, forward cleared by a
  new navigation, never back into an earlier open, pushState picked up by the poll, full URL + tooltip, elide / full
  on focus, Enter navigates + scheme added, invalid text restores, Esc restores, typing not clobbered, shared panel.
- `test_v138_profile_browser` / `test_v146_asset_browser`: URL bar assertions now expect the full URL (was domain).

## [1.42.2] - 2026-12-14 - Frameless two-panel Edit Asset dialog
### Changed (owner-approved design)
- My Assets > Edit Asset (`app.pages.assets.AssetDialog`) is a frameless rounded card (no native title bar) on a dim
  backdrop with a soft shadow: own × (top right), Esc closes, drag the card by its header (it stays inside the
  backdrop). The dialog window covers the main window (translucent, backdrop + shadow painted; colours from theme.qss
  `qproperty-backdropColor` / `qproperty-shadowColor`); the card is a child widget.
- Header: asset picture (lime initials fallback), "Edit Asset", asset name (elided + full-name tooltip, follows the
  Asset name field), platform chip (logo + name) and status chip (Active green / Paused amber / Reviewing blue).
- Body: left ~60 % "Asset details" = the same AssetForm (every field kept, same order) with a line icon before each
  caption (new `mail` icon); right ~40 % light-grey Linked Creators panel. Both scroll on their own.
- Linked Creators (`LinkedCreatorsPicker`, also used by Add Asset > Manual Add): title + lime count badge, linked
  creators as numbered rows with × unlink, "Add creators" + "N selected", search box, every creator with a lime
  "+ Link"; an already-linked creator stays listed greyed out with a disabled "Linked". Link / unlink are applied only
  when Save Asset is clicked (Cancel / × / Esc discard). Followers moved under the name ("@handle · N followers") so long
  names elide instead of pushing the button out.
- Size: card width = 72 % of the main window, min 960, max 1200, height up to 860, never larger than the screen's
  available area (minus a 24 px margin) - `edit_card_size()`.
- Footer: save-location note, outlined Cancel + lime "Save Asset". Validation, `values()` and the page's save path
  are unchanged; save order of linked handles unchanged (existing first, then new in list order).
- Asset name field now shows the start of a long name (cursor at 0) when the dialog opens.
- Add Asset > Manual Add keeps the picker inline (compact: linked list up to 3 rows, then it scrolls; result list 3
  rows) - same component, checked visually. Form captions: inline style moved to theme.qss (`AssetFormCaption`).
### Tests
- New `tests/test_v149_edit_asset_dialog.py` (12): card size limits, frameless + translucent, × / Esc, header elide +
  chips, all fields + two panels, card never larger than the screen + drag clamp, header drag, badge / numbered rows /
  "+ Link" / greyed "Linked" / × unlink, link-unlink only on Save, validation unchanged, long creator name, Add Asset
  inline picker.
- Offscreen, temp CMP_DATA_DIR, one module per process: see HANDOFF LAST CHANGE v1.42.2 for the list (all OK except
  the pre-existing `test_youtube_sync::test_sync_now_fills_recent_performance` - also fails on 2208351).
- Real window `E:\ToolProjects\cmp_verify\verify1422.py` (temp CMP_DATA_DIR, app widgets only; QT_SCALE_FACTOR 1 /
  1.25 / 1.5, maximized + restored): shots `C:\Users\Public\cmp_v1422_shots\`.

## [1.42.1] - 2026-12-13 - Video Manager underline status tabs
### Changed (owner mockup A)
- Video Manager status row (All Videos, Pending Download, Downloading, Downloaded, Failed, Pending Upload, Scheduled,
  Uploaded, Favorites) = clean underline tabs (`app.widgets.status_tabs.StatusTab`) instead of boxed chips: small
  status icon (list, clock, download, check, alert-triangle, upload, calendar, cloud-check, star - `alert-triangle`,
  `cloud-check`, `star` added to the icon set), label in dark grey, count in a small rounded pill (light grey; Failed
  soft red; Downloading soft blue), active tab bold black with a 3 px lime underline and a lime pill, thin light-grey
  baseline under the row (`QWidget#StatusTabsRow`). Width of the bold label is reserved, so tabs don't jump.
- One line; at narrow widths the row scrolls horizontally (thin 5 px scrollbar) - tabs are never elided or squeezed.
- Behaviour unchanged: `status_buttons`, `set_status_tab`, filtering, counts, `text()` = "Label (count)".
  Filter dropdown row unchanged. `QPushButton#CategoryChip` styling stays (My Assets / Creators chips use it).
### Tests
- New `tests/test_v148_vm_status_tabs.py` (7). No old test asserted the Video Manager chip styling (they read
  `status_buttons[...].text()`, kept).
- test_v148 + test_v132_reels_grid + test_v136_clipboard_import + test_v141_icons + test_smoke + test_creator_picker +
  test_v123 + test_v127 118/118; test_dashboard_layout + test_v134 + test_v135-v140 87/87; test_v141_popups +
  test_v141_reports + test_v142-v146_* + test_v147 115/115; test_v130_responsive 19/19 (alone, 256 s) - all OK.
- Real window `E:\ToolProjects\cmp_verify\verify148.py` (temp CMP_DATA_DIR, app widgets only, QT_SCALE_FACTOR 1 /
  1.5): `v1421_vm_tabs_100.png`, `v1421_vm_tabs_150.png`.

## [1.42.0] - 2026-12-13 - Compact Asset performance card + in-app Performance window
### Changed (owner mockups B + detail)
- My Assets > Asset Details > Recent Performance is one compact card (`app.widgets.asset_performance.
  AssetPerformanceCard`): "Total views (30d)" + "▲/▼ x% vs prev." chip (hidden when the previous 30 days are not covered
  by the synced list or had no views), Views | Uploads segmented toggle, 8-week bar chart (lime, latest week dark green,
  small week labels, click = Details), Videos / Best video / Avg/video, muted "Last sync: … · Source: YouTube RSS" +
  "Details ›". Replaces the long list of every synced video AND the Reach / Engagement / Earnings Δ tiles + "Monthly
  earnings" chart (`EarningsChart`, `YouTubePerformanceBox` removed). Saved subscribers / channel views (only when a
  source saved them) show as one muted line. No synced data -> one-line empty state "No performance data yet" (+ Sync
  Now for saved YouTube channels; Instagram / TikTok / Facebook / demo assets say sync is YouTube-only). The panel no
  longer stretches Recent Performance; Quick Actions follow right below it.
- New in-app modal `PerformanceDialog` ("Performance — <asset> (<platform type>)", platform logo, close X, Last 30 / 90
  days / All): KPI cards Total Views (+ change), Avg. Views / Video (+ change), Uploads, Engagement (likes ÷ views from
  the RSS like counts; "—" + tooltip "Not available from this source" when no like counts), "Views over time" area
  chart (lime line + gradient), "Upload frequency" bars, Videos table (thumbnail via the shared thumbnail provider /
  placeholder, title, published, views, Trend sparkline only when a video has 2+ dated counts - else the column is
  dropped, Open). Open = the video page in the app's own browser (`AssetsPage.open_performance_video`, same
  `ProfileBrowserPanel` as Open Asset), never the system browser. Footer: Last sync · Source, Sync Now (refreshes the
  open window), lime Export CSV (save dialog; `asset_performance.export_csv`). Frameless, sized relative to the main
  window, scrolls inside.
- Numbers only from synced snapshots (`app.services.asset_performance`): a video's views/likes = newest snapshot;
  "views in a period" = views of the videos PUBLISHED in it (the RSS feed has lifetime counts only). `heart` icon added.
### Tests
- New `tests/test_v147_asset_performance.py` (16). Updated `test_youtube_sync` (panel tests now check the card),
  `test_v143_asset_details` (Quick Actions follow the compact card instead of "no empty band").
- test_v147_asset_performance 16/16, test_youtube_sync + test_v143_asset_details + test_v146_asset_browser + test_v141_icons 46/46, test_smoke + test_assets_multiselect + test_asset_creator_photos + test_v126_asset_context_menu + test_asset_linked_picker 61/61, test_creator_picker 11, test_v123 11, test_v127 12, test_dashboard_layout 4, test_v130_responsive 19 (245 s, run alone), test_v134_fit_window 7, test_v135-v140 76/76, test_v141_popups + test_v141_reports + test_v142 + test_v144 + test_v145 + test_v146_link_asset_picker + test_v146_reports + test_v146_window_size 85/85 - all OK. Pre-existing failure `test_v124_video_media::test_failed_resolution_shows_message_and_reel_fallback` not run
  / not touched (fails on older commits too).
- Real window `E:\ToolProjects\cmp_verify\verify147.py` (temp CMP_DATA_DIR with sample sync data, app widgets only,
  QT_SCALE_FACTOR 1 / 1.5 emulation): shots `v1420_*` in `E:\ToolProjects\cmp_shots_v142\`.

## [1.41.0] - 2026-12-13 - In-app Open Asset, no Interface size, minimum window, Link Asset guard, Reports search / dates / Top 5
### Changed (owner voice note, 6 items)
- My Assets > Asset Details "Open Asset" (and the card right-click "Open Asset") opens the asset's page INSIDE the
  app, never the system browser: the same `ProfileBrowserPanel` (WebView2 + saved platform session, Refresh, URL bar)
  Creators uses for "Open Creator Page", shown in place of the asset grid (`AssetsPage.center_stack`) with the Asset
  Details panel kept on the right; "Back to Assets" stops the page and restores the grid; deleting the open asset
  closes its page. URL from `app.widgets.assets.asset_target(asset)` (platform + handle, YouTube channel id fallback,
  error card when there is no valid page). `open_asset_url` / `QDesktopServices` removed from the asset code.
  `ProfileBrowserPanel(back_text=, loading_text=)` (defaults unchanged for Creators).
- Settings: the "Interface size" control is gone (`SettingsPage.ui_scale_combo`, `ui_scale.ZOOM_CHOICES`,
  `set_user_zoom`, `save_zoom` removed). The scale is always automatic (fluid width + window-height fit + Windows
  scaling). A zoom saved by an older version under QSettings `ui/zoom` is ignored and deleted by `load_zoom()`
  (any value, even a broken one - old settings can't crash). `SettingsTabBar(tabs, trailing=None)`.
- Main window minimum size = the default design size **1680 x 960** (`ui_scale.DESIGN_WINDOW_SIZE`,
  `minimum_window_size(available)`), capped to the screen's available area so it always fits on screen (2560x1440 at
  150 % -> 1680 x 933; 1920x1080 at 125 % -> 1536 x ~824, at 150 % -> 1280 x ~688); re-capped when the window moves to
  another screen. The window starts at that size, centred in the available area, and may grow freely (was min
  900 x 640, start 1680 x 960).
- Creators > right-click > Link to Asset: an asset the creator (every target creator, for a group) is already linked
  to is greyed out (50 % opacity, grey row, "Already linked" instead of "N linked", tooltip) and can't be chosen
  (click, double-click, Link button). `AssetPickerDialog(records, count, parent, handles=())`,
  `AssetPickRow.set_linked`, `already_linked(asset, handles)`, `linked_ids()`. Reverse direction (My Assets > Link
  Creator = Manage Linked Creators) already shows linked creators as "Linked" with Unlink only and "Link Selected"
  skips them - unchanged, now covered by a test.
- Reports "All Creators" / "All Assets": the dropdown has a search box at the top that filters the list as you type
  (case-insensitive, "@" optional, "All ..." row kept on top, avatars / pictures kept, "No matches", the list shrinks
  to the matches). Up / Down / PageUp / PageDown move, Enter picks, Esc closes, a click picks; a pick applies the
  report filter like before. `app.widgets.reports.SearchableCombo` / `ComboSearchPopup` / `ComboFilterModel`;
  styles in `reports.qss` (`RptComboPopup`, `RptComboSearch`, `RptComboList`, `RptComboEmpty`).
- Reports date popover From / To: tapping From makes calendar clicks set From (it then moves on to To), tapping To
  makes them set To; the active field is highlighted (lime border). The picked field always gets exactly that day;
  picking From after To moves To with it, picking To before From moves From (same for typed dates). A fresh open
  starts on From. `MiniCalendar.target` / `set_target`, `DateRangePopover.set_target`, `DateField.activated` (replaces
  the old first-click / second-click anchor that mixed the two up). Captions sit right on their fields.
- Reports > Top 5 Videos > Link ("Open" with a play icon): never the system browser - `ReportsPage.openVideoRequested`
  -> `MainWindow.open_video(id)` -> Video Manager `VideosPage.show_saved_video(id)`: List View, filters / search /
  tab cleared only when they hide the video, its page, row selected, Video Details open and the video playing in the
  in-app player (after the page is on screen). Unknown video -> short notice.
### Tests
- New: `tests/test_v146_asset_browser.py` (8), `test_v146_window_size.py` (10), `test_v146_link_asset_picker.py` (7),
  `test_v146_reports.py` (13). Updated: `test_v130_responsive.py` (saved zoom ignored, no Interface size),
  `test_v134_fit_window.py` (tab row without the combo), `test_v141_reports.py` (From then To),
  `test_creator_selection.py` (already-linked asset refused in the picker).
- Runs (offscreen, temp data dir, one module per process, final code): smoke 31, creator_picker 11, v123 11, v127 12,
  dashboard_layout 4, v130_responsive 19, v134_fit_window 7, v135 11, v136 15, v137 14, v138 20, v139 9, v140 7,
  v141_icons 16, v141_popups 18, v141_reports 14, v142 5, v143 6, v144 4, v145 14, v146_asset_browser 8,
  v146_window_size 10, v146_link_asset_picker 7, v146_reports 13, creator_selection 11, reports 12, v126 10,
  link_creators 9, link_manage 8, assets_multiselect 9, v125 12, v133 7, platform_accounts 18 - all OK; v124_video_media
  14 with 1 failure that also fails on 57e5ef7 (`test_failed_resolution_shows_message_and_reel_fallback`, not touched).
  396 tests in 34 modules.
- Real-window check (outside the repo, `E:\ToolProjects\cmp_verify\verify146.py`, temp data dir, app widgets only,
  WebView2 page captured with PrintWindow of the app's own HWND): 100 % / 125 % / 150 % maximized and 200 % restored,
  scaling emulated with `QT_SCALE_FACTOR`.

## [1.40.0] - 2026-12-13 - Dashboard: platform donut with in-ring logos, richer Recent Creators
### Changed (owner mockup V3)
- Platform Distribution: a larger round donut on the left of the card (centred in the left ~38 %, ~122-171 px at
  100 %), brand-coloured segments (Instagram pink-purple-orange gradient, Facebook blue, YouTube red, TikTok black,
  unknown grey) with faint white seams; each platform's white logo sits inside its own segment on the ring's middle
  line (corners never past either ring edge), hidden when a segment is too short to hold it. Total + "Total Assets"
  in the hole. The legend fills the right side, vertically centred with the donut: brand logo tile, name, bold
  "count (pct%)" right-aligned, thin brand-coloured underline per row. Percentages are computed from the counts with
  one decimal ("1 (12.5%)", was "12%"); 0 assets = grey ring + "No assets yet"; one platform = full ring, one logo;
  5 rows (unknown bucket) switch to compact rows. New pure helpers in `app/widgets/charts.py`: `format_percent`,
  `platform_slices`, `donut_geometry`, `segment_angles`, `logo_rects`; `PlatformDistributionCard.set_items(items)`.
- Shared `app.resources.icons.platform_logo(platform, size, color, knockout)` (single-colour logos for drawing on a
  brand colour) + `platform_color()` / `PLATFORM_BRAND_COLORS`.
- Recent Creators tiles: bold display name, @handle, followers ("Subscribers" for YouTube), niche tag, the platform
  logo badge on the avatar corner, Videos / Pending, options button; long names / handles elide (tooltip keeps the
  full text). Tile height 114 (was 112). Avatars stay the app's code-drawn ones (no photos).
- Demo data: new `RECENT_CREATORS` in `app/data/sample_data.py` (fictional: Ayesha Khan @ayesha.cooks Instagram
  482K Food, Tech With Hamza @techwithhamza YouTube 1.2M Tech, Sara Malik @saramalik.style TikTok 2.4M Fashion, Usman
  Fitness @usmanfit Facebook 310K Fitness, Zara Travels @zara.wanders Instagram 156K Travel) feeds the Recent
  Creators row; `CREATORS` (Recent Videos / Top Performing Creators / other pages) is unchanged.
- `CHART_HEIGHT` 162 (was 158) for the larger donut; the maximized Dashboard still fits without a scrollbar.
### Tests
- New `tests/test_v145_dashboard_platform_donut.py` (14): percent formatting, slices (aliases merged, unknown last),
  logos inside the ring and their segment at 5 sizes, tiny segment hides its logo, single platform, logo pixmaps,
  round donut left / legend right + centred + filling, legend values / bold / underline / not squeezed, white logo
  pixels inside the rendered segments, empty + single + 5-platform states, Recent Creators fields + badges, elision,
  saved creator without display name. `tests/test_dashboard_layout.py` updated (handle line, Subscribers).
- Runs (offscreen, temp data dir, one module per process): smoke 31, creator_picker 11, v123 11, v127 12,
  dashboard_layout 4, v130_responsive 19, v134_fit_window 7, v135 11, v136 15, v137 14, v138 20, v139 9, v140 7,
  v141_icons 16, v141_popups 18, v141_reports 14, v142 5, v143 6, v144 4, v145 14 - all OK (248).
- Real-window check (outside the repo, `E:\ToolProjects\cmp_verify\verify140.py`, temp data dir, app widgets
  only): 100 % maximized + restored, 125 % and 150 % maximized emulated with `QT_SCALE_FACTOR`.

## [1.39.3] - 2026-12-13 - Dashboard: Recent Videos and Top Performing Creators in one row
### Changed (owner request)
- Dashboard: Recent Videos (left, ~2/3 width) and Top Performing Creators (right, ~1/3 - the old three-card bottom row
  proportion) now share one row (`DashboardPage.videos_row`, 10 px gap like the other rows), equal top edges and
  heights (`TopCreatorsCard` 200 px = Recent Videos, was 190). The bottom row is Today's Tasks + Recent Activity (two
  equal columns; stacked when narrow). Below ~1240 design px of page width (e.g. a 1280 x 800 restored window) the
  two cards stack, Recent Videos first, so the video table never needs a horizontal scrollbar. Values unchanged.
### Tests
- New `tests/test_v144_dashboard_row.py` (4): same row + order + equal top / height + 2 : 1 split + edges aligned,
  row order and the two-card bottom row, Top Performing Creators text not clipped, narrow stacking.
  `tests/test_dashboard_layout.py` bottom-row test updated (two cards now).
- Real-window check (outside the repo, `E:\ToolProjects\cmp_verify\verify144.py`): 100 % maximized (one row,
  table without horizontal scroll), 100 % restored (stacked), 150 % maximized (one row).

## [1.39.2] - 2026-12-13 - My Assets: Asset Details layout, Linked Creators grid and Quick Actions
### Changed (owner mockup)
- Asset Details no longer ends in an empty band: the trailing stretch under Quick Actions is gone and the spare panel
  height goes to Recent Performance, so Quick Actions sit at the panel's normal bottom inset. A short window scrolls
  the panel inside its scroll area (unchanged `VideoDetailsScroll`).
- Linked Creators: rows of three evenly spaced tiles, a short last row centred (5 -> 3 + 2; 1 / 2 centred; 4 -> 3 + 1;
  7 -> 3 + 3 + 1) via `linked_grid_cell` (6 equal half-columns, every tile spans two). Handles 11 px (was 10).
- Recent Performance: YouTube data in a bordered `AssetPerformanceCard` that grows with the panel; the earnings chart
  (non-YouTube assets) is taller (min 92 px, was 56) and grows up to a cap. Same saved values as before.
- Quick Actions: "Open Asset" | "Link Creator" in one row (equal width, 34 px), red-outline "Delete Asset" full width
  directly below (same page confirmation). "Mark as Monetized" and "Edit Asset" removed from this card; editing
  (incl. the Monetization field) stays on Basic Information "Edit", the card right-click "Edit Asset" and the Edit
  Asset form. `editRequested` / `monetizationRequested` and `AssetsPage.toggle_monetization` are kept.
### Tests
- New `tests/test_v143_asset_details.py` (6): quick actions set / order / equal width / delete below + confirmation,
  5 creators -> 3 + 2 centred with even gaps and no badge overlap, reflow for 1-7, no empty band, small-height scroll.
- Real-window check (outside the repo, `E:\ToolProjects\cmp_verify\verify143.py`, temp data dir, app widgets only):
  100 % maximized (fits, no scroll, 18 px under Delete), restored and a 1180 x 600 window (scrolls inside), 150 %
  maximized (fits).

## [version] - YYYY-MM-DD` then Added / Changed / Fixed / Removed.

## [1.39.1] - 2026-12-13 - Creators: category strip removed, niche and Favorites via Filter Creators
### Removed
- Creators page: the category chip strip under the page header ("All (N)", every niche chip, "Favorites") and its
  horizontal scrollbar are gone (owner mockup). `CreatorsPage._build_chips`, `chip_scroll`, `category_buttons`,
  `category_group`, `favorites_button`, `set_category`, `set_favorites_only`, the page-level `category` /
  `favorites_only` state and the matching `CreatorsViewState` fields are removed (strip-only code). The shared
  `CategoryChip` / `FavoriteChip` / `CategoryScroll` styles stay (Video Manager and My Assets use them).
### Changed
- The Creator Grid / List and the Creator Details panel now start directly under the header (same row, top edges
  aligned; no strip-sized gap). The active-filter chips row (only when a funnel filter is on) is unchanged.
- Niche and Favorites filtering live only in the top-right Filter Creators (funnel) panel: Main Niche (DB taxonomy)
  and "Favorite Creators Only" (already there, same `creator.favorite` check the chip used). Apply, Reset Filters,
  the empty-state Clear Filters and the active-filter chips handle both; the funnel's active state counts them
  (`AdvancedFilterState.is_active`). Back from the profile browser restores them via `advanced_filters`.
### Tests
- New `tests/test_v142_creators_no_strip.py` (5): strip gone, Favorites via the funnel (apply / toggle / reset /
  active state), niche via the funnel (+ favourites, Clear Filters), grid + list top aligned under the header,
  view state. `test_creator_selection`, `test_v123_pagination_creator_filter`, `test_v138_profile_browser` now set
  the niche through `apply_advanced_filters` instead of the removed `set_category` / strip.
- Real-window check (outside the repo, `E:\ToolProjects\cmp_verify\verify142.py`, fresh temp data dir, app widgets
  only): 100 % maximized + restored, 125 % restored, 150 % maximized (`QT_SCALE_FACTOR`) - no strip, gallery and
  Creator Details tops equal, header-to-content gap 10-17 px, funnel Niche + Favorites apply.

## [1.39.0] - 2026-12-13 - App-wide icons and popup placement + Reports filters / date popover
### Fixed
- Dropdowns opened OVER their control and ran out of the Filter Creators panel / window (Fusion style lists the combo
  on top of the current item). New shared `app/widgets/popup_position.py`: every `QComboBox` list, button menu,
  submenu and context menu is anchored to its control (below, or above when there is too little room), side submenus
  open on the opposite side at the edge, long lists get a capped height and scroll, everything is clamped inside the
  app window / marked panel (`mark_bounds`) and the screen. Installed once in `main.py` (`popup_position.install`);
  `theme.qss` sets `combobox-popup: 0` and readable lime-highlight rows. Creator filter, creator picker and niche
  cascade use the same helper.
- Platform icons: one platform -> logo mapping everywhere (filters, Add / Edit Creator form, Creator Details row with
  the logo beside the value, My Assets, Link Creators, Reports, bulk / video / asset import). "Platform" label,
  "All Platforms" and unknown values use a neutral outline icon. The leftover "Instagram" guesses
  (`videos.py`, `asset_import.py`, `video_import.py`, demo data) now give the neutral Unknown badge.
- Country dropdowns: "All Countries" shows a globe, every country its flag (code-drawn in `app/resources/flags.py`,
  no image files / network; names and aliases mapped in `app/services/countries.py`).
### Changed (Reports, owner mockup)
- Reports filter menus: platform logos in the Platform menu, creator avatars (saved photo, initials fallback) in the
  Creator menu, channel / page pictures in the Asset menu (`ReportData.creator_photos` / `asset_photos`).
- ONE shared date popover (`app/widgets/report_controls.py` `DateRangePopover`) for the header "Last 30 Days" button
  and the filter-row range field: presets (Today, Last 7 Days, Last 30 Days, This Month, Custom Range), From / To
  fields and a mini month calendar, Cancel / Apply; anchored under the clicked control inside the window; Escape /
  outside click keep the applied range. It replaces the old "Custom date range" dialog. `make_period` knows "Today";
  a custom period is labelled "Custom Range (d Mon yyyy - d Mon yyyy)".
- Top 5 Videos rows show the video's real thumbnail (shared cached thumbnail loader) with a play mark, neutral tile
  when there is no image. Reports styles in `reports.qss`.
### Tests
- New `tests/test_v141_icons.py` (16), `tests/test_v141_popups.py` (18), `tests/test_v141_reports.py` (14);
  `tests/test_v137_platform_badges.py` adjusted to the Unknown fallback.
- Real-window check (outside the repo, `E:\ToolProjects\cmp_verify\verify141.py`, fresh temp data dir, app widgets
  only): maximized + restored at 100 / 125 / 150 % (scaling emulated with `QT_SCALE_FACTOR`) - all menus and both date
  popovers anchored and inside the window, keyboard / Escape / outside click OK, Top 5 thumbnails shown.

## [1.38.2] - 2026-12-12 - Profile browser shows the desktop web (Facebook desktop layout)
### Fixed
- Open Creator Page showed Facebook in the mobile layout (grey cover, "Open app" bar): the iPhone user agent that
  `configure_mobile_emulation()` sets for the Video Manager preview is process-wide in WebView2 and also reached the
  profile browser on runtimes that honour `WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS` (others ignore it, so it was not
  seen on every PC). The profile browser now sets a desktop Edge (Windows) user agent on its own view
  (`QWebView.setHttpUserAgentString`); Instagram / YouTube / TikTok there are desktop too.
### Changed
- The Video Manager Reel preview sets its iPhone user agent on its own view as well, so it stays mobile on every
  runtime. `app/webview2_mobile.py`: `desktop_user_agent()`, `apply_user_agent()`.
### Tests
- New `tests/test_v140_profile_browser_desktop_ua.py` (7): desktop UA format / runtime version fallback, the profile
  view gets the desktop UA before any load and keeps it across platforms, the Reel preview keeps the iPhone UA,
  app-wide flags unchanged.

## [1.38.1] - 2026-12-12 - Profile browser: saved Facebook / Instagram sessions really log in
### Fixed
- Open Creator Page showed "Login required" for Instagram creators with a saved session: the session (saved without a
  cookie domain) was handed to WebView2 as a host-only "instagram.com" cookie that www.instagram.com never receives.
  Cookies now always go in as domain cookies (".instagram.com", ".facebook.com", ...).
- Facebook creators often showed "Login required" on the first open: the cookies raced the first page request of a new
  WebView2 and Facebook answered logged out. A new in-app browser now boots on about:blank, then the saved cookies are
  set, then the profile loads 400 ms later (also when another creator is opened in the same view).
### Tests
- New `tests/test_v139_profile_browser_session.py` (9): cookie domains, boot -> cookies -> profile order, settle delay,
  boot timeout fallback, re-applied cookies on an existing view, open / Back during boot, Settings save path.
  `tests/test_v138_profile_browser.py` adjusted to the boot load.

## [1.38.0] - 2026-12-12 - In-app creator profile browser (Open Creator Page)
### Added
- Creators > Creator Details > "Open Creator Page" opens the creator's real platform page INSIDE the app: only the
  centre Grid / List area is replaced by a rounded browser card (header, niche chips and Creator Details stay), per the
  owner's mockup. Bar: "Back to Creators", read-only URL bar (lock icon + domain), Refresh (reloads the current page),
  Open External (opens the CURRENT page URL in the default browser).
- Reuses the existing native Qt WebView2 integration (QtWebView + webview2 plugin, same WebView2 profile as the Video
  Manager preview; lazy creation and never-hidden native surface, as in `video_preview.py`). No QtWebEngine.
- Saved platform sessions (Settings > Platform Accounts) are handed to the web view in memory, so a page renders logged
  in when a session exists.
- `app/services/profile_urls.py`: saved profile URL validated per platform (Instagram / TikTok / YouTube / Facebook),
  else built from platform + username only when the platform is confirmed (`app.services.platforms`), else an error card;
  login-redirect detection.
- `app/widgets/profile_browser.py`: Loading, Login required (login redirect, login form, Instagram logged-out dialog)
  and Page error states, each with Open External (+ Try Again, + "Sign in here").
- "Back to Creators" restores Grid/List mode, search, niche chip, favorites, advanced filters, page, page size, scroll
  position and the selected creator.
### Changed
- `CreatorsPage.open_creator_page` no longer calls `QDesktopServices.openUrl` directly (Open External in the browser bar
  does). Changing search / chips / filters / view while the browser is open returns to the gallery with the new results.
### Tests
- New `tests/test_v138_profile_browser.py` (20): URL validation / building per platform, login detection, page
  inspection, states, Refresh / Open External wiring (fake web view, mocked QDesktopServices), state save / restore.
  `test_v135` updated for the in-app browser.

## [1.37.0] - 2026-12-12 - Creator platform badges follow the real platform (no Instagram default)
### Fixed
- Creators tab: every creator showed the Instagram badge (Grid card, List View, Creator Details header) even when its
  saved platform was YouTube / TikTok / Facebook (e.g. @besthaircuts = YouTube). Root cause: `CreatorAvatar` always drew
  `instagram_badge()`, the Details "Platform" row used a fixed Instagram icon, the dialog preview only had an Instagram
  badge, and `Creator.platform` defaulted to "Instagram".
### Added
- `app/services/platforms.py` - one shared helper: `normalize_platform` (case / aliases "yt", "youtube.com", "IG",
  "Insta", "fb", "tik tok"...), `platform_from_url` (profile / channel URL domain), `platform_key` (saved value first,
  then the profile URL, else "" = unknown), `creator_platform`, `platform_label` ("Unknown" when unconfirmed).
- `app.resources.artwork.platform_badge(platform, size)` (Instagram badge unchanged; red YouTube, Facebook, TikTok and a
  neutral grey globe badge, same size / rounding / white outline) and `app.resources.icons.platform_pixmap` +
  a `globe` icon in `_PATHS` (also gives the Advanced Filter Country field a real globe instead of the image fallback).
### Changed
- `CreatorAvatar(..., platform=)` + `set_platform()`; used by Grid / List cards, Dashboard recent creators and the
  Creator Details header. Details "Platform" row shows the platform's icon + label ("Unknown" + globe when unconfirmed).
- Add / Edit dialog preview badge follows the selected platform (Manual: Platform dropdown; edit > Auto Import: refetch
  combo). An unconfirmed platform opens blank ("Select platform") instead of silently becoming Instagram; Save requires
  a platform. Auto Import sets the platform from the fetched profile URL.
- `creator_store`: platform normalized on READ (stored text not rewritten), written as the canonical label on save,
  duplicate check compares normalized platforms. `Creator.platform` default is now "" (demo records keep Instagram
  explicitly). `creator_photos.refresh_creator_photo` uses the helper (no Instagram guess).
### Tests
- New `tests/test_v137_platform_badges.py` 14/14 (normalization, URL detection, unknown fallback, card / list /
  details badge, Platform row, dialog preview, dashboard card, edit -> all views update, persistence across a new store
  instance, Quick Add save path). Related modules pass: smoke, creator_selection, quick_add, bulk_import,
  bulk_import_v110, creator_picker, dashboard_layout, asset_creator_photos, v123, v130 (19), v134, v135, v136 (15),
  excel_sync, video_import, video_import_downloader, reports, link_creators, asset_linked_picker.
- Real app (`E:\ToolProjects\cmp_verify_platform.py`, copy of the real DB in `E:\ToolProjects\cmp_verify\db_copy_platform`):
  15 creators (Instagram, YouTube, TikTok, Facebook, aliases, URL-only, Unknown) - Grid, List, Details badge and Platform
  row all match, maximized + 900 px; @celestebarber edited to TikTok through the dialog Save path; fresh process after
  restart: 0 mismatches. Screenshots in `E:\ToolProjects\cmp_verify\platform_shots\`.

## [1.36.0] - 2026-12-12 - Video Manager one-click clipboard import (owner mockup)
### Added
- Video Manager "+ Add Video" (tooltip "Auto-fetches valid URLs from clipboard") reads the clipboard once and imports
  every supported video link (Instagram reel/p/tv, TikTok, YouTube watch/shorts/youtu.be/live, Facebook reel/watch/
  videos/fb.watch). Invalid links skipped; duplicates (by video id) vs the library, in-flight and the same paste are
  skipped; a short toast when nothing new (or "Fetching N videos · skipped M invalid").
- `app/services/clipboard_import.py` (`ClipboardImportController`, `parse_video_link`, `video_key`,
  `split_clipboard`), `app/widgets/import_state.py`; `video_media.fetch_video_meta()` (yt-dlp, 3-worker pool, saved
  Platform Accounts cookies in memory only).
- New cards/rows appear at the top of Grid and List (one shared state): Fetching... (lime spinner, placeholder, "—"
  counts, actions disabled) -> the same card turns Ready (thumbnail, caption, views, likes) or Failed with the reason
  and Retry. Ready videos are saved to `library_store`; totals, status chips and pagination refresh.
### Removed
- The old Add Video popup / manual fields from the Video Manager header (`VideoDialog` stays for row menu > Edit Video).
### Tests
- `tests/test_v136_clipboard_import.py` 15/15; related modules (v123, v124, v130, v131, v132, v133, v134, v135,
  video_import, video_import_downloader, smoke) pass. Real app verified with `E:\ToolProjects\cmp_verify_clipboard.py
  --copy-db`: single, multiple + invalid, duplicates (toast, nothing added), failure (reason + Retry), Grid/List same
  state, restart (saved videos present in a fresh process).

## [1.35.1] - 2026-12-11 - Creator Details panel polish (owner final screenshot)
### Changed
- Profile header: real DP as an 80 px circle with the platform badge bottom-right; Active pill, @username (21 px bold,
  elided with tooltip) and niche badge in one compact stack vertically centred on the DP; pencil edit unchanged.
- Stats row: `QFrame#CreatorDetailsStats` grid - Followers / Total Views / Total Videos in three equal columns with
  1 px dividers, numbers and labels on shared baselines, 6 px padding; values from the selected creator's record.
- Spacing: all four section gaps are now fixed and compact (`GAP_BASES = (10, 12, 12, 12)` design px). Spare height
  is no longer pushed into the gaps - the card is capped at its natural height and top-aligned in the Details scroll
  area, so it ends right under Quick Actions with a small inset (`ui_scale.set_no_scale(panel, "size")` so the
  scaler does not re-scale that real-px max height).
- Thin dividers above Recent Videos and Quick Actions; Quick Actions footer (`_QuickActionsFooter`) keeps the 50/50
  lime "Open Creator Page" / red-outline "Delete Creator" row, switching to short labels + tooltip only when too
  narrow; trash icon colour matches the outline. Existing open / delete-confirm handlers reused.
### Tests
- `test_v135_creator_details_pagination`: tall-window test now expects compact gaps and the card ending under Quick
  Actions (11/11 OK). Verified in the real app (maximized 2560x1400 and 900x700) with @celestebarber and
  @iam_celebrity_barber via `E:\ToolProjects\cmp_verify_details.py`.

## [1.35.0] - 2026-12-11 - Creator Details panel + Video Manager compact pagination (owner mockup)
### Changed
- Creators > Creator Details (`app/widgets/creator_details.py`): the panel fills the whole column height; the spare
  height is shared evenly between the profile header, the stats, Basic Information, Recent Videos and Quick Actions
  (a maximized window shows everything with no scrollbar; a shorter window keeps minimum gaps, shows fewer Recent
  Videos rows and the Details panel scrolls). Larger, crisper username / stats / info text; tabs Overview, Videos,
  Downloads, Uploads, Notes spread over one aligned row.
- Basic Information rows: Username, Main Niche, Sub-Niches, Audio Type, Platform, Country, Status, Joined Date with
  icon + label on the left and the value right-aligned.
- "Recent Videos (@username)" + View All in one heading row. A saved creator's recent videos are its real videos
  from the Video Manager library (handle match, case / "@" insensitive, newest first; Videos tab / Total Videos
  show that count); with none, a subtle card with a video icon and "No videos fetched yet".
- Quick Actions: one 50/50 row at the bottom of the panel - lime "Open Creator Page" (external-link icon) and
  red-outline "Delete Creator" (trash icon), equal heights, small inset below; wired to the existing open handler
  and the existing delete confirmation.
- Video Manager footer (`app/pages/videos.py`): the old centred page buttons and the bottom-right
  "Rows per page" control are replaced by one compact bottom-LEFT group
  `Showing 1–10 of 687 videos  ‹ 1 2 3 4 … 69 ›  10 / page` (the shared `PaginationBar`, as on Creators):
  lime active page, Prev disabled on the first page, Next on the last, summary / page numbers / last page from the
  FILTERED count and the page size (10 / 20 / 50 as before); Grid and List share one pagination state.
### Removed
- "Pause Creator" button from the Creator Details panel.
### Tests
- New `tests/test_v135_creator_details_pagination.py` (11): no Pause button, Basic Information rows, empty-videos
  text, library videos, Quick Actions wiring (open URL, delete confirm No / Yes), full height with even gaps,
  scrolling in a short window; footer order / left alignment, first / last page enable state, ellipsis, page-size
  change, filtered counts, Grid / List shared state.
- `tests/test_v132_reels_grid.py`: page size picked as "20 / page" / "50 / page" (the selector's new item text).

## [1.34.0] - 2026-12-11 - "Auto (fits window)" sizing + every page fits a maximized window (owner's 5 mockups)
### Changed
- Interface size "Auto (fits window)" now follows the window HEIGHT as well as its width (`app/ui_scale.py`
  `notify_window_size`, called from `MainWindow.resizeEvent`): factor = min(width rule, height / 1000 design px).
  1080p maximized is now 1.0 (was 1.25, which pushed every page into its narrow layout), 1440p stays 1.4, 4K at
  100 % gets a wider 1.4 canvas. On 125 % / 150 % Windows scaling the base text never drops below 13 physical px.
- Dashboard: 6 summary cards in one row, Platform Distribution + Video Activity side by side, Recent Creators
  (compact tiles), Recent Videos (26 px rows), then Top Performing Creators, Today's Tasks and Recent Activity as one
  bottom row of three cards. The whole page fits a maximized window.
- My Assets: compact summary cards and filters; card height is computed so the visible rows fill the grid with no
  half-cut row (wheel scrolls one row per notch); result count under the grid; Asset Details compacted so its
  header, Back to List and Quick Actions are visible.
- Reports: 7 summary cards and the filter row each on one row; panels compacted; Action Required tiles 2 x 2;
  breakpoints in design px.
- Excel Sync: breakpoints in design px (4 summary cards stay in one row at 125 %).
- Settings: tabs and the Interface size selector on one aligned row (they wrap, never scroll sideways, in a narrow
  window); Platform Accounts 2 x 2; Gemini AI always two rows.
### Fixed
- Table row heights compounded on every scale change (26 -> 36 -> 50 px).
- Dashboard stat cards grew to 144 px at 1.4 (a QSS min-height fought the scaled height).
- Fixed-size icon labels were not scaled with the UI.
- Dashboard title could be clipped right after a scale change; Recent Creators niche tags were clipped.
### Tests
- `tests/test_v134_fit_window.py` (new); `test_v130_responsive.py` (1080p factor 1.05, tall-window case) and
  `test_dashboard_layout.py` (new tile layout, bottom row) updated.

## [1.33.0] - 2026-12-11 - Grid View inline playback (no Video Details side panel in Grid View)
### Changed
- Grid View: a card click (picture, Play circle or footer Play) never opens the right-side Video Details panel; the
  4-column grid keeps its full width. Video Details is List View only (switching to Grid hides it, the selection is
  kept and List View shows it again).
### Added
- Inline card playback (`app/widgets/reels_grid.py` `ReelInlinePlayer` + `ReelMiniBar`): the video plays inside the
  same 9:16 card (local downloaded file, else the Source URL resolved like Video Details). Play circle and the dark
  text overlay hide; a compact translucent mini bar at the card bottom has Play/Pause, a lime seek bar and
  Mute/Unmute. Clicking the picture plays / pauses. Portrait videos fill the card, landscape ones are fitted on black.
- Auto-stop: clicking another card stops the first one (back to its thumbnail state); one shared player, mute kept
  across cards. List View, page / search / filter changes and leaving the page stop playback. Reels loop.
- Unplayable rows show "Can't play this video here" inside the card; a video whose picture can't be decoded on the PC
  (e.g. AV1 without a decoder) shows "Playing audio only".
- Tests `tests/test_v133_grid_inline_playback.py` (7); `test_v132_reels_grid.py` updated for the new click behaviour.

## [1.32.0] - 2026-12-11 - Video Manager Reels Grid (default) + Grid | List toggle
### Added
- Video Manager Reels Grid (owner mockup `image-38c664dd2227.webp`), the default view; the old table is List View.
  Rounded Grid | List toggle next to "Search videos..." (active lime, inactive white); choice saved in
  `video_manager/view_mode`. Details panel closed at start.
- `app/widgets/reels_grid.py`: 9:16 portrait cards (4 equal columns on desktop, 3 with Details open, fewer when
  narrow; min card width 280 design px via `ui_scale`), platform tab (28x28, radii 12/0/10/0, real brand logo),
  Reels icon, Play circle, overlay (Views + Likes, creator DP 20x20 with initials fallback + elided @handle,
  "Niche · Reel Type"), white footer with Download / Upload status pills + Play, Download, Favorite, 3-dots (same
  handlers / row menu as List View). Lazy thumbnails with own 432x768 portrait cache.
- Thumbnail click / Play -> that video's Details + player; Back restores view, columns and scroll position.
  Switching views keeps search, filters, page and selection.
- Favorites: `videos.favorite` column (idempotent migration) + table row menu Add to / Remove from Favorites.
- Tests `tests/test_v132_reels_grid.py` (15).
### Changed
- Rebased on v1.30.0 responsive / HiDPI: grid card text is laid out in fixed design px (opted out of automatic font
  scaling), status pills elide with a tooltip and switch to compact "Pending" when the footer has no room.

## [1.31.0] - 2026-12-11 — Asset Details Linked Creators: unlink "×" badge + open creator in Creators
(v1.30.0 = the parallel responsive / HiDPI work, entry below.)
### Added
- My Assets > Asset Details > Linked Creators (owner mockup `image-6f01eaaa049a.webp`): every linked avatar has a
  small circular "×" badge over its top-right corner (`app/widgets/assets.py` `UnlinkBadge`: vector-painted, white
  fill, thin border, dark ×, hover / pressed states, pointing hand, tooltip "Unlink @handle", crisp at any DPR).
- "×" -> app-style confirm `UnlinkCreatorDialog` ("Unlink @creator from this asset?", Cancel (default) / red Unlink).
  Unlink = `AssetsPage.confirm_unlink_creator` -> existing `unlink_creators` / `_change_links`: link removed and saved
  at once (library_store; demo assets in memory), avatar gone, "Linked Creators (N)", Basic Information "Linked
  Creators" row, the asset card and the app-wide link event refresh live. Cancel changes nothing. Creators are never
  deleted.
- Avatar or @handle click (pointing hand, handle underlines on hover) -> `AssetsPage.openCreatorRequested` ->
  `MainWindow.open_creator_profile` -> Creators tab + `CreatorsPage.show_creator(handle)`: case / @ insensitive
  match, filters that hide it cleared, pages to the creator's page (v1.23.0 pagination), selects it, opens its
  details panel and scrolls the card into view. Unknown handle (unsaved demo creator) -> short notice, stays on My Assets.
- "×" never triggers the navigation (the badge is a button above the avatar and eats its own clicks). Manage unchanged.
- Tests `tests/test_v131_linked_creators.py` (15). Full suite 353 tests, 353 passed, 0 failed, 0 skipped.

## [1.30.0] - 2026-12-11 - Responsive / HiDPI layout (one shared UI scale)
### Added
- `app/ui_scale.py`: one scale system for the whole app. Design tokens in design px at a 13 px base font; the base font
  follows the window like CSS `clamp(13px, 0.85vw, 18px)` and becomes one factor (x Settings > "Interface size" zoom:
  Auto / 90 % / 110 % / 125 %), quantised to 0.05 and applied debounced after resizes (`UiScaler`): scoped scaled QSS,
  fixed / min / max sizes, icon sizes, margins and spacing are scaled from remembered design values (no drift).
- Windows display scaling (100 / 125 / 150 / 175 / 200 %) handled by Qt: high-DPI on, PassThrough rounding
  (`ui_scale.configure_high_dpi`, escape hatch `CMP_DPI_ROUNDING=floor`); icons / artwork / avatars / thumbnails
  rendered at the device-pixel ratio (sharp on HiDPI).
- Tests `tests/test_v130_responsive.py` (token maths, live scaler on the real main window, min/max panel widths,
  grid columns, no clipped key controls, My Assets narrow column).
### Changed
- Breakpoints use design widths: left nav grows on wide windows (max 288 design px), Details panels stay between
  their min / max widths, Creators / My Assets card grids gain columns on wide windows (`grid_columns`; Creators card
  min 215 px), Video Manager caption column stretches and rows scale, Settings platform cards balanced 1 / 2 / 4
  columns (4 in one row on wide windows). Minimum window 900 x 640.
- My Assets at a narrow list column (Details open on a small window): icon-only header buttons, filter chips 2 x 2,
  search below the two combos, summary cards scroll with the asset cards (no overlap / clipping at 900 x 640).
### Fixed
- Filter dropdowns (`QComboBox#FilterComboBox`, incl. the v1.29 Filter Creators panel) no longer reserve the chevron
  twice (padding-right 28 px + 26 px drop-down) - "All Countries" / "All Platforms" were clipped at 900 x 640.
- Filter Creators panel (v1.29) follows the shared UI scale: its width is 350-390 design px (`ui_scale.px`) and it
  re-fits when the factor changes - sub-niche / audio labels were elided ("Buzz & Crop...") at 1920 x 1080 and maximized.
- v1.31 Linked Creators tiles (Asset Details) follow the shared UI scale: avatar, "x" unlink badge (its x stroke too)
  and the tile host are sized with `ui_scale.px` and re-fit on factor changes - the scaler alone grew the badge but
  not its host, which clipped it on wide windows.
- `tests/test_v130_responsive.py` points the offscreen platform at the Windows fonts (real text metrics when the
  module runs on its own).
- Verified on the real screen at 900 x 640 with QT_SCALE_FACTOR 1.5 and 2, at 1920 x 1080 (100 %) and maximized
  (2560 x 1440 monitor) - My Assets (incl. Linked Creators x badges), Settings, Filter Creators.
## [1.29.0] - 2026-12-11 — DB-backed niche taxonomy + Filter Creators panel redesign
### Added
- DB-backed niche taxonomy: 10 main niches (Barber Cuts, Braids & Locs, Hair Styling, Kids Hairstyles, Transformations,
  Comedy & Skits, Fashion & Beauty, Lifestyle & Food, Fitness, Tech & Gaming) with 83 sub-niches and Lucide icon names,
  seeded from `app/data/niches_taxonomy.json` into `creators.db` by `app/storage/taxonomy_store.py` (tables `niches`,
  `sub_niches`, `niche_aliases`, `taxonomy_meta`, `creator_niche_links`, `creator_sub_niche_links`,
  `video_niche_links`). Runs whenever `creator_store` / `library_store` open a database; idempotent upsert by slug
  (seed SHA-256 in `taxonomy_meta`), links recomputed only when missing or their source texts changed.
- Migration of existing assignments into the link tables WITHOUT rewriting the stored niche / sub-niche texts
  (legacy_map + legacy_sub_map of the JSON, inferred `SUB_ALIASES`, keyword fallback; unmatched stays visible).
- Bundled Lucide icons (`app/resources/lucide/`, 96 SVGs, ISC licence) + `app/resources/lucide_icons.py` (recoloured,
  rendered at the screen's device pixel ratio).
- Filter Creators panel rebuilt to the owner's mockup (`app/widgets/advanced_filter.py`, new
  `app/widgets/filter_controls.py` `IconCheck` / `SubNicheList`): under Creator Status two-column rows Audio Type
  (mic Voice-over Creator | music-note Non Voice-over / Aesthetic), Country (globe All Countries) | Platform (layers
  All Platforms), Favorites (star Favorite Creators Only) | Main Niche (tag All Niches + 10 DB niches with icons);
  dropdowns with a painted chevron. Sub-Niches: search + two-column list (checkbox, Lucide icon, live creator count).
- Tests `tests/test_v129_filter_taxonomy.py` (10; full suite 338 tests, 338 passed, 0 failed, 0 skipped): seed idempotency, migration keeps texts + assignments, edits
  followed, Creator equality ignores loaded links, get_taxonomy reads the DB (JSON fallback), sub-list filtered by
  Main Niche + incompatible ticks cleared, search keeps ticks, live counts, Apply / Reset, Video Manager cascade reads
  DB names + saved-video links.
### Changed
- `app/data/niche_taxonomy.py::get_taxonomy()` reads the database (cached per DB path; bundled JSON only as fallback).
  Creators and Video Manager filter through the same mapping (`matches_main_niche`, `record_sub_slugs`).
- Main Niche "All Niches" lists every sub-niche; a specific niche shows only its sub-niches and unticks incompatible
  ones. Creator / Video dataclasses carry `niche_slug` / `sub_niche_slugs` (DB links, `compare=False`).
- Video Manager "All Niches" cascade shows the 10 DB niches, each with its own sub-niche flyout (FLYOUT_WIDTH 248).
  `tests/test_v127_niche_cascade.py` updated for the 10-niche menu (Braids & Locs / Hair Styling flyouts).
## [1.27.0] - 2026-12-10 — Video Manager "All Niches" cascading menu
### Added
- "All Niches" filter is a cascading menu (`app/widgets/niche_filter.py`, `NicheFilterButton` + `NicheCascadePopup`,
  owner's mockup): white menu directly below the button (left edges aligned) with black outline icons — All Niches
  (grid), Hair & Beauty (scissors), Comedy & Skits (smile), Lifestyle (coffee), Tech & Gaming (gamepad), Fitness
  (dumbbell); hovered row pale lime, rows with sub-niches carry a right chevron. Hair & Beauty opens a flyout right
  next to its row (left of the menu when the app window has no room) with a slim scrollbar: All Hair Sub-Niches,
  Dreadlocks, Silk Press, Box Braids, Twists, Taper/Fade, 360 Waves, Edge Control, then the other hair sub-niches;
  the selected sub-niche is lime. Both panels are clamped to the space inside the app window and scroll when needed.
  Keyboard: Up / Down / Right / Left / Enter / Esc.
- Central niche taxonomy `app/data/niche_taxonomy.py` (`get_taxonomy()`, `group_by_label`, `icon_for`,
  `group_for_niche`, `group_for_sub_niche`, `sub_niches_for`, `all_sub_niches`, `extra_niches`, `niche_matches`):
  the menu rows, icons and sub-niches all come from here (ready to be swapped for a DB-backed taxonomy).
- Icons `scissors`, `smile`, `coffee`, `gamepad`, `dumbbell`. Tests `tests/test_v127_niche_cascade.py` (12). Full suite (after
  rebase on v1.26.0): 328 tests, 328 passed, 0 failed, 0 skipped.
### Changed
- Niche filter semantics: picking a sub-niche sets niche = its group + that sub-niche and filters the table; "All Hair
  Sub-Niches" clears only the sub-niche; "All Niches" resets both. The All Sub-Niches control lists the selected
  niche's sub-niches (all of them for All Niches), shows the cascade's sub-niche, and choosing one there updates the
  cascade (its niche follows). Clear Filters resets both.
- The niche filter now matches display groups: Hair & Beauty covers the five stored hair categories; stored niches no
  group covers (Education, Automotive, custom text) get their own extra menu row while videos use them.
### Fixed
- "&" in niche names is not turned into a keyboard mnemonic on the button ("Hair & Beauty", not "Hair _Beauty").
## [1.26.0] - 2026-12-10 — My Assets: no 3-dot buttons, lime selected cards, new right-click menu
### Added
- My Assets right-click menu rebuilt to the owner's mockup (`AssetsPage.selection_menu`), in this order with black
  line icons: Select All (check-square), Unselect All (square), divider, Open Asset (external-link), Edit Asset
  (pencil), Link / Unlink Creator (user-plus), divider, Delete Assets (N) (trash). N = live selection count ("(1)" for
  one card). Open / Edit / Link reuse the details panel Quick Actions handlers (`open_asset`, `edit_asset`,
  `link_creator`); Delete Assets (N) uses the existing bulk confirm flow (`delete_selected` -> `_delete_assets`).
- With 2+ cards selected, Open Asset and Edit Asset stay visible but are disabled at 40 %: text via
  `QMenu#AssetSelectionMenu::item:disabled { color: rgba(23, 23, 23, 102) }`, icon via a Disabled-mode pixmap painted
  at 0.4 opacity (`AssetsPage.menu_icon`). One selected card: everything enabled.
- Link / Unlink Creator for 2+ selected assets: one "Manage Linked Creators" dialog for the group
  (`AssetsPage.link_creators_group`, header "Link to N selected assets" + asset names). A creator counts as Linked when
  it is linked to every selected asset; Link adds it to each selected asset that lacks it (duplicates skipped), Unlink
  removes it from all of them. Saved at once, like the single-asset dialog.
- Tests `tests/test_v126_asset_context_menu.py` (10). Full suite: 316 tests, 316 passed, 0 failed, 0 skipped.
### Changed
- Right-click selection rule (file-manager style, kept from v1.11.0 and now tested on real context-menu events):
  right-click a selected card keeps the whole multi-selection; right-click an unselected card replaces the selection
  with that card (also when nothing was selected); right-click empty grid space keeps the selection. All menu actions
  act on the selection, so "Link / Unlink Creator" is now also offered from empty space (it was card-only).
- The menu item "Link Creator" is now "Link / Unlink Creator" and sits after Edit Asset (it used to be first).
- `tests/test_assets_multiselect.py` / `tests/test_link_creators.py` updated for the new order / label.
### Removed
- The 3-dot (more) button on every asset card and its menu (Open / Edit / Mark as Monetized / Delete). No space is
  reserved for it; the selection checkbox now sits alone in the card's top-right corner. Mark as Monetized /
  Non-Monetized stays in the details panel Quick Actions. Unused `AssetCard` signals (`openRequested`,
  `editRequested`, `monetizationRequested`, `deleteRequested`) and the `QToolButton#AssetCardMenu` styles removed.

## [1.25.0] - 2026-12-10 — Video Details player: new control bar, Expand / Collapse, working seek bar, thumbnail poster
### Added
- Expand / Collapse in the Video Details player (`InlineVideoPlayer.set_expanded`, white Expand icon at the right of
  the control bar; white inward-arrows Collapse while expanded). Expanded = the same player widget grows from under
  the "Video Details" header to the bottom of the panel (video letterboxed, aspect ratio kept); caption, status pills,
  creator details, Views / Likes / Date cards, Caption, Source URL and Quick Actions are hidden (`VideoDetailsPanel.
  details_body`); the header and Back to List stay visible and working. The media is never reloaded or recreated, so
  position and play / pause state are kept. Back to List, another selection, an error or leaving the page collapses.
- Idle poster (`PlayerPoster`): the selected video's real thumbnail (same `thumbnail_provider()` memory / disk cache as
  the table) as a full-cover, centre-cropped, lightly blurred and dark-tinted background inside the existing rounded
  280 px box; white circular Play icon + only "Play Video". Updates immediately on selection change (cached) or when
  the async load lands (dark placeholder until then); results for a previous row are ignored.
- Streams that drop mid-play (CDN timeout / expired signed link) are re-resolved once and resume at the same position
  (`InlineVideoPlayer._reconnect`); a second failure shows the usual error page.
- Icons `expand`, `collapse`. Tests `tests/test_v125_player.py` (12). Full suite: 306 tests, 306 passed, 0 failed, 0 skipped.
### Changed
- Control bar is a dark translucent overlay on the bottom of the video in both modes: Play/Pause, current time, lime
  seek bar, total time, mute + volume, Expand / Collapse. The Stop button was removed (Back to List / another row
  still stop playback).
- Poster subtitles removed ("Streams here from the Source URL", "Downloaded video — plays here", "Preview unavailable
  — Play opens the Reel"); only rows that cannot play at all show "No playable video for this row".
- `video_media.pick_format`: formats with `fragments` are never picked (single seekable file only); Facebook's
  progressive "hd" now wins over "sd" when yt-dlp reports no heights (was the first = "sd").
### Fixed
- Seek bar: clicking did nothing visible and dragging only worked when grabbing the 10 px handle. Root cause: the
  plain QSlider used a millisecond range with QSlider's default pageStep (10), and a groove click is a page step on
  this style -> the click moved by 10 ms and `actionTriggered` called `setPosition(current + 10 ms)`. Players were
  seekable all along (Instagram / Facebook progressive MP4 and local files report `isSeekable() == True` and land on
  `setPosition` exactly). New `SeekSlider`: click jumps to the clicked point (`QStyle.sliderValueFromPosition` on the
  groove), drag scrubs (throttled live seek every 140 ms), release commits; positionChanged no longer moves the slider
  while dragging, and a pending seek ignores stale positions until the player lands (2.5 s guard). Keyboard / wheel
  steps are 1 s / 5 s.
- Duration / total time: always taken from `durationChanged` (measured correct: 43.8 s local, 58.1 s Reel, 81.9 s /
  522.6 s Facebook); yt-dlp's duration is used until the stream reports one, and the slider maximum grows instead of
  pinning the handle if a source never reports a duration.

## [1.24.0] - 2026-12-10 — Video Manager real thumbnails, visible checkboxes, in-panel Video Details player
### Added
- Thumbnail column shows each video's real thumbnail (new `app/widgets/video_thumbs.py`): memory cache -> disk cache
  `<data dir>/video_thumbnails/<key>.jpg` (192x132 JPEG, centre crop) -> a frame ~1 s into the downloaded local file
  (`FrameGrabber`: QMediaPlayer + QVideoSink, Qt's bundled FFmpeg, one file at a time) -> the platform thumbnail of
  the Source URL (saved `thumbnail_url`, else yt-dlp metadata with the matching Platform Accounts cookies; 3 worker
  threads, 8 MB cap, https only). Everything async; the old drawn artwork is the placeholder while loading and when
  no thumbnail exists (demo rows). A small Play icon is centred on every thumbnail; clicking it emits the same
  `VideoTable.playRequested` as the Actions-column Play button (clicks elsewhere still select the row).
- Video Details "Play Video" now plays inside the panel (new `app/widgets/video_player.py` `InlineVideoPlayer`):
  QMediaPlayer + QAudioOutput, frames painted from a QVideoSink by a plain widget (no native video window), minimal
  dark controls (play/pause, seek slider, time, mute, volume, stop). Source: the downloaded local file
  (`Video.local_path` / new `library_store.videos.local_path` column, or `<data dir>/video_downloads/<media_key>.<ext>`,
  e.g. `ig_<shortcode>.mp4`); otherwise the Source URL is resolved on a worker thread to a direct progressive stream
  (new `app/services/video_media.py` `resolve_stream`, yt-dlp, Platform Accounts cookies handed over in memory only,
  25 min cache). If resolution or playback fails: "Can't play this video here" + the reason, Try Again and — for
  Instagram Reels — "Open Reel Preview" (the previous WebView2 phone-frame preview). Selecting another video, Back to
  List, opening the Reel preview or leaving the page stops playback.
- `tests/test_v124_video_media.py` (14 tests) + `tests/video_fixture.py` (pure-Python MJPEG AVI writer, decoded by Qt).
  Full suite: 294 tests, 294 passed, 0 failed, 0 skipped.
- Dependency: `yt-dlp>=2025.1` (requirements.txt); `RUN_APP.bat` installs requirements when `yt_dlp` is missing.
### Changed
- Checkbox column 28 -> 40 px; header Select-All and row checkboxes are the same fixed 18x18 box (16 px indicator +
  border), centred horizontally and vertically, all four borders visible; the header box follows column resize /
  horizontal scroll. Select-All / per-row behaviour unchanged (no partial state, as before).
- Actions-column Play button: "Open source URL" demo popup -> selects the row and plays it in Video Details
  (`VideosPage.play_video`). The Source URL card / "Open Source URL" quick action keep their old behaviour.
- `Video` gains `local_path`, `thumbnail_url`, `thumbnail_path` (filled from `library_store` rows).
- Styles: `theme.qss` v1.24.0 block (InlineVideoPlayer, slider, time labels, `FilterCheckBox[boxOnly="true"]`).

## [1.23.0] - 2026-12-10 — Creators pagination bar + Video Manager "All Creators" multi-select dropdown
### Added
- Creators: pagination bar centred directly under the cards grid (new shared `app/widgets/pagination.py`:
  `PaginationBar`, `page_bounds`, `showing_text`, `page_numbers`): live counter ("Showing 1–30 of 34 creators" /
  "Showing 31–34 of 34 creators"), Previous / Next arrows (disabled on the first / last page), page number buttons
  with the lime active page and "…" gaps, and a "30 / page" page-size selector (12 / 24 / 30 / 60 / 100, default 30).
  `CreatorsPage.current_page / page_size / page_creators() / go_to_page() / next_page() / previous_page() /
  set_page_size()`. The page resets to 1 when the search, the niche tab, Favorites, the advanced filters / Clear
  Filters or the page size change. Only the current page's cards are built.
- Video Manager: "All Creators" filter is a multi-select dropdown (new `app/widgets/creator_filter.py`:
  `CreatorFilterButton` + `CreatorFilterPopup` + `CreatorFilterDelegate`): opens directly below the button, 320 px
  wide, full-width "Search creator..." box, slim right scrollbar, first row "All Creators", then rows with checkbox,
  serial number (1., 2., …), round avatar with the platform badge on its corner (saved photo via the v1.22.0
  `creator_avatar`, else the same drawn portrait the table uses) and the full @username. Ticked rows get a pale lime
  highlight and a lime checkbox with a dark tick; the popup stays open for more ticks. Several creators = their videos
  together (OR). Ticks survive search changes; "All Creators" clears them. Search = `video_import.filter_creators`
  (username with / without @ and display name).
- `chevron-left` icon; `tests/test_v123_pagination_creator_filter.py` (11 tests).
### Changed
- `CreatorsPage`: the old top-right "Showing X of Y creators" label is hidden (the counter lives in the bar now); the
  "N selected" row only takes space while it shows something. Multi-select now spans every page of the current
  results (Select All selects all filtered creators, paging keeps the selection; a filter change still drops creators
  it hides). Old cards are hidden before `deleteLater`, so no stale cards flash when the page changes.
- `VideosPage`: `selected_creators` (set of "@name") replaces the single `filters["creator"]` match (that key now just
  mirrors the choice); `set_creator_filter()`; `refresh_creator_filter()` keeps ticks of creators that still have
  videos; `clear_filters()` clears the ticks. `CreatorFilterButton` keeps `currentText` / `setCurrentText("@name")` /
  `setCurrentIndex(0)`, so Import Excel's "show the imported creator" step and older tests work unchanged.
  `VideosPage.page_numbers` now delegates to the shared `pagination.page_numbers` (same output).
- Styles: `app/styles/theme.qss` (CreatorFilter + PaginationBar blocks).

## [1.22.0] - 2026-12-10 — Import Excel "Assign unmatched": searchable creator picker
### Added
- New `app/widgets/creator_picker.py` (`CreatorPicker` trigger + `CreatorPickerPopup` + `CreatorRowDelegate`): clicking
  "Select creator…" opens a compact, scrollable popup directly below the trigger with a search box (magnifying-glass
  icon, placeholder "Search name or @username..."). Each row: small round avatar (saved photo, or initials circle)
  with the platform logo on its corner, bold display name, grey "@handle • IG" (short platform label). Up / Down move
  the highlight, Enter or a click picks, Esc closes; the chosen creator has a green check and is highlighted on reopen.
- Search by display name and by username, with or without "@" (`video_import.filter_creators` /
  `creator_search_rank`, uses `creator_store.normalize_username`); handle / name starts rank first; "alikhan" also
  finds "Ali Khan".
- `CreatorOption` gains display-only `name`, `photo_path`, `palette` (not part of equality) + `label`;
  `video_import.short_platform()`. `creator_photos.creator_photo(creator)` resolves one creator's name / photo /
  palette / id (used by `VideosPage.creator_options()`; `CreatorPhotoIndex.lookup` now reuses it, same result).
- New `tests/test_creator_picker.py` (name search, @handle search with / without @, same-name creators picked by ID,
  keyboard Up / Down / Enter / Esc, click pick, avatar photo / initials + badge, assigning unmatched rows + save).
### Changed
- "Assign unmatched" uses the picker (keeps the QComboBox-like API: `count` / `itemText` / `currentData` /
  `setCurrentIndex` / `currentIndexChanged`, plus `activated` and `select_creator_id`); the assignment logic
  (`apply_bulk_creator`) is unchanged and the preview updates at once. Creator combos are matched by saved creator ID
  (`VideoImportDialog._option_index`), so two creators with the same name / handle are never mixed up.
- Picker styles appended to `app/styles/video_import.qss` (theme.qss untouched). The per-row Creator dropdowns are
  unchanged.

## [1.21.0] - 2026-12-10 — Video Manager Import Excel polish (downloader headers, counts, creator match, mapping, duplicates)
### Added
- Downloader export format (`# | Title | URL | Views | Likes | Profile | Platform | Status`) maps exactly: Title ->
  title/caption, URL -> source URL, Views, Likes, Profile -> creator handle, Platform, Status. The `#` row-number
  column (also No / Sr / Index, or an unnamed 1, 2, 3 column) is never mapped (`is_index_column`).
- `parse_metric()` in `app/services/video_import.py`: 3M -> 3,000,000, 11.7K -> 11,700, 1.2B, 38,200, 38 200,
  1.234.567, 4,5K, "12K views", numeric cells; empty / N/A / — -> None.
- Import dialog redesigned to the owner's mockup (`app/widgets/video_import.py`, scoped styles in new
  `app/styles/video_import.qss`, theme.qss untouched): file bar (Excel badge, file name, Sheet picker, row count,
  Change File), left Column Mapping panel (one combo per field, Auto / Manual / Required badges, Reset, "Optional
  fields (2)" = Platform / Upload Status, "Not imported: #"), right Video Preview (chips All / Ready / Needs creator /
  Duplicate that filter rows, "Assign unmatched" creator picker, header select-all checkbox, Video cell = title +
  platform logo + domain, Views, Likes, Video Status pill, Creator dropdown, Result pill), footer "x of n selected" +
  summary + Cancel / "Import N Videos".
- New `tests/test_video_import_downloader.py` (header variants, count parsing, manual mapping, Profile + Platform match,
  duplicates, dialog chips / filters / select-all / assign, lazy rows, Change File, pagination).
### Changed
- Header row detection: first of the first 20 rows with >=2 known header names (any order, case, extra spaces), so
  title / date / blank rows above the headers are skipped; header text shown with spaces collapsed.
- Creator match = Profile + Platform: the same handle on the same platform matches automatically; a handle saved only
  on another platform is a suggestion ("Needs creator"), never auto-picked.
- Rows without a creator start unticked (Import enabled for the matched rows); picking a creator (row or Assign
  unmatched) ticks the row. Result labels: Ready / Needs creator / Duplicate / Missing title / Missing URL / Skipped.
- Big files build row widgets only for rows on screen: the real 688-row file opens in ~0.5 s (was ~9 s).
- Video Manager pagination collapses to `1 2 3 4 … 69` (`VideosPage.page_numbers`); one button per page overflowed.
### Fixed
- Duplicate URL check ignores `www.` / `m.` / `web.` hosts and the query string; `save_import()` also skips URLs
  already in the library (or repeated in the batch), so a re-import never duplicates videos.
- Titles (emojis, hashtags, zero-width joiners) and full Reel URLs (with query string) are stored exactly.

## [1.20.0] - 2026-12-10 — Creators multi-select + Link to Asset; Manage Linked Creators redesign
### Added
- Creators page multi-select (`app/pages/creators.py`, `app/widgets/creator_cards.py`): left-drag on empty grid space
  draws a dashed lime box, touched cards highlight live and stay selected on release (Ctrl+drag adds); Ctrl+click /
  the card checkbox toggles one card; plain click still opens Creator Details; click on empty space / Esc clears.
  Selected card = light lime background, lime border, lime checkbox with black tick next to the bookmark. Live
  "N selected" label left of "Showing X of Y creators".
- Creators right-click menu: Select, Unselect, Select All (current niche tab + search + filters only), Unselect All,
  divider, Link to Asset (chain icon). Right-click never changes the selection; Link to Asset acts on the whole
  selection when the clicked card is selected, otherwise only on that creator.
- `AssetPickerDialog` (`app/widgets/link_creators.py`): choose one saved asset (search, newest first, "N linked").
  Links are saved with duplicates skipped; a short result shows next to the selection count ("Linked 2 creators to
  X · 1 already linked"). My Assets refreshes at once (cards, Asset Details "Linked Creators (N)", avatar grid,
  Basic Information) through the new app-wide link event.
- `app/services/creator_links.py`: shared handle rules (`handle_key`, `merge_links`, `remove_links`) + `link_events()`
  notifier; `LibraryStore.link_creators()` / `unlink_creators()` (only the `linked_creators` relation changes).
- `app/widgets/selection.py`: shared `SelectCheck`, `SelectionBand` (solid / dashed), `RubberBandHost` and the
  selection math (`band_hits`, `band_selection`, `toggle_key`, `context_targets`); My Assets' `AssetGridHost` now
  subclasses it (behaviour unchanged). Icons `link` / `unlink`.
### Changed
- My Assets > Linked Creators > Manage (also Link Creator button + right-click Link Creator) = redesigned "Manage
  Linked Creators" dialog: window title only (inner x removed), Close button, asset photo or lime initials ("DS"),
  "Link to **Asset**" + platform icon and type ("YouTube Channel"), search + "All platforms", tabs All Creators /
  Linked (N) / Available, table with header checkbox, Creator / Platform / Followers / Status pill / Action (outlined
  Unlink, lime Link). Linked and available rows can be checked; footer "N selected", Unlink Selected (n), Link
  Selected (n) (disabled at 0; a mixed selection applies each only to its own rows). Every change saves at once;
  handles linked earlier that are not saved creators get a row so they can be unlinked.
- `AssetsPage`: `link_creators` / new `unlink_creators` share `_change_links` (re-reads the DB row, merges, saves),
  new signal `linkedCreatorsChanged(int)`. Stat cards are hidden before their deferred delete.
### Tests
- New `tests/test_creator_selection.py` (11) and `tests/test_link_manage.py` (8); `tests/test_link_creators.py`
  updated to the immediate-save dialog.

## [1.19.0] - 2026-12-10 — Video Manager: real Import Excel
### Added
- `app/services/video_import.py`: reads .xlsx / .xlsm / .csv (sheet "Videos" first, else the best-scoring sheet;
  header row optional), auto-detects Title, Video URL, Views, Likes, Status, Upload Status, Creator and Platform from
  header words AND sample values (any column names / order; bigger-number column = Views), parses 3M / 11.7K /
  38,200, maps status words (done / posted / error ...) to Download + Upload status, matches creators against
  saved creators (exact handle / profile URL / TikTok @handle in the video URL = matched; close names = "Check
  creator" with suggestions; none = "Choose creator"), flags "Already saved" / "Duplicate in file" / missing fields.
- `app/widgets/video_import.py` `VideoImportDialog`: editable Column Mapping (Auto / Manual / Not found badges,
  Reset to detected), Preview of every row with parsed values, per-row creator dropdown, "Creator for unmatched
  rows" + Apply, include tick boxes, summary; Import stays disabled until every ticked row has a creator.
### Changed
- Video Manager: Import Excel opens a file picker + the dialog; imported rows are saved in `library_store.videos`
  (one combined list), shown beside the demo rows after restart, and the creator filter lists their creators
  (single-creator imports switch the filter to that creator). Download / upload / edit / delete on saved rows
  persist. `creator_for()` replaces direct `VIDEO_CREATORS[...]` lookups (unknown handles no longer crash).
- Fixed ghost page buttons in the Video Manager pagination.
### Tests
- New `tests/test_video_import.py` (11 tests).

## [1.18.0] - 2026-12-09 — Dashboard: brand icons + Recent Creators tiles (owner's mockup)
### Changed
- Platform Distribution legend: Instagram / Facebook / YouTube / TikTok brand icons (`BrandLogo`, 22 px) replace the
  colored dots; icon, name and count share one vertical center, counts are right-aligned in one column
  (`PlatformDistributionCard.legend_rows`).
- Recent Creators (`app/widgets/creators.py` `CreatorGalleryCard`): five equal-width / equal-height tiles in one row
  (from 760 px gallery width), centered 60 px circular avatar, 10 px gap, @handle, "125K Followers"
  (`followers_text`), colored niche tag, Videos / Pending in two equal columns; the options button floats top-right so
  the avatar stays centered. Tile height 200 px (no overlap).
### Tests
- New `tests/test_dashboard_layout.py` (legend alignment, one row, equal size, vertical order / no overlap at 1250,
  1400 and 1700 px).

## [1.17.1] - 2026-12-09 — Quick Add duplicate-queue fix, rate-limit cooldown + same-row retry
### Fixed
- Repeated Quick Add clicks / pastes created extra "Duplicate" rows in the import queue. `ImportQueue.add_links()` now
  dedups BEFORE creating rows: a creator that already has a row in the queue (queued / in flight / ready / failed /
  done) never gets a new row and is reported in `last_skipped` (`SkippedLink`) with the existing row's state; a failed
  row's real error is shown ("Failed earlier: <error> — Retry Failed in Ns"). `keep_skipped=False` (Quick Add) also
  gives no row to same-paste repeats, saved creators and invalid links. Profile links and their /reels/ tab resolve to
  the same creator through the existing parser. Stale "Repeated in the list" rows from older versions are dropped on
  load. `last_added` gives the queued row ids (a second Quick Add after a finished queue started nothing before).
- Quick Add skips saved creators ("Already in Creators") before any row, skeleton or fetch.
- Cards no longer show an empty grey niche pill when no niche was detected.
### Added
- Rate-limited failures keep `payload.retry_after` (cooldown `RATE_LIMIT_COOLDOWN` = 120 s); `retry_failed(row_ids=)`
  re-queues the same rows only after the cooldown (`last_retry_wait`, `last_retried`, `cooldown_left`). Auto Import
  footer shows "— Retry Failed in Ns".
- Creators inline Quick Add notice: "Retry in Ns" / "Retry Failed (N)" button (`quick_retry_failed`) that brings the
  skeleton card back for the same row.
### Tests
- `tests/test_quick_add.py`: reels = profile, rapid repeat clicks, saved creator before fetch, rate-limit real error +
  cooldown + same-row retry, queue dedup + stale-row cleanup, second batch after a finished queue (12 tests).

## [1.17.0] - 2026-12-09 — Creators Quick Add + masked saved cookies (owner's mockups)
### Added
- Creators header: white **Quick Add** button (clipboard icon) left of Add Creator. It reads one or more creator links
  from the clipboard (`import_links.clipboard_entries`: link-like pieces only), skips invalid / repeated / already-saved
  links with a short reason (`short_reason`), and queues the rest on the shared app-wide import queue (same Auto Import
  flow: fetch, photo, optional Gemini, save). Each in-flight link shows a skeleton card at the start of the grid
  (`PendingCreatorCard`: "Fetching..." / "Analyzing..." / "Saving..." / "Queued" badge with spinner, spinner in the avatar
  slot, grey bars); the real card replaces it at the start of the grid when the row is saved. Live progress bar +
  "Adding n/N from clipboard..." (actual batch numbers; a second Quick Add while running joins the batch), then
  "Added X of N from clipboard · Y failed"; skipped / failed reasons in a dismissible notice. `quickAddFinished` signal.
- Settings > Platform Accounts: each Credential Setup box shows the saved cookie names with masked values
  (`SavedCookieView`, two key cookies per platform, fixed-length mask) and an eye **Show / Hide** toggle that reveals
  only that platform's values; the card re-masks whenever it leaves the screen (`hideEvent`), on a new paste and on
  Clear. Ctrl+V / context-menu Paste on the masked view run the same auto-test; typing switches to the editor. Cookies
  under test show masked too; a failed test returns to the old saved cookies (masked).
### Tests
- New `tests/test_quick_add.py` (6 tests: parsing, single link, bulk + duplicates + invalid + failed fetch + join batch,
  empty clipboard, skeleton in list mode); 4 new masked-view tests in `tests/test_platform_accounts.py`.

## [1.16.0] - 2026-12-09 — Platform Accounts: auto-test cookies, no Save, instant Clear
### Changed
- Settings > Platform Accounts cards (`app/widgets/platform_accounts.py`): Save button removed. Ctrl+V (any paste into
  the editor via `CookieEditor.insertFromMimeData`), Paste Cookies or Import File run one automatic test
  (`CandidateTestThread`, `check_session(cookies=...)`) with "Testing…" on the card; only a Connected result saves the
  cookies DPAPI-encrypted (+ records the result). A failed test shows "Not saved: <reason>" and keeps the previously
  saved cookies. Clear has no confirmation: it removes that platform's saved cookies and editor text at once, cancels a
  pending test (generation counter) and shows "Not Set Up". `save_cookies()` kept as the auto-test entry point.
### Tests
- 3 new tests in `tests/test_platform_accounts.py`; old Save / Clear-confirm tests updated.

## [1.15.0] - 2026-12-09 — My Assets: real linked-creator photos
### Added
- `app/services/creator_photos.py`: `CreatorPhotoIndex` (linked @handle -> saved creator id, name, photo_path),
  `is_generic_photo` (missing / unreadable / <64 px / flat placeholder), `refresh_creator_photo` (existing profile
  sync `platform_profiles.fetch_profile` + `download_picture`, saved to creator_photos and creators.db).
- Asset card bottom-right stack (24 px) and Asset Details > Linked Creators tiles (56 px, @handle under the photo) use
  `LinkedCreatorAvatar` -> `linked_creator_pixmap`: the same saved photo, sharp 3x circular crop through the existing
  `round_photo` lru cache (keyed on file mtime); initials when no photo.
- AssetsPage sets the index on every refresh (link / unlink / edit update both places at once) and refreshes generic
  photos of linked creators once per session in background threads (skipped offscreen; `photo_refresher` injectable).
- `tests/test_asset_creator_photos.py` (5 tests).

## [1.14.0] - 2026-12-09 — Edit Asset: Linked Creators picker (owner's mockup)
### Changed
- Edit Asset / Manual Add form: the demo creator list is replaced by `LinkedCreatorsPicker`
  (`app/widgets/link_creators.py`): "Linked Creators" title + live "N selected", "Search creators..." (name or @handle),
  scrollable rows of saved creators with round avatar (initials when no photo), name, @handle, "48.2K followers" (— when
  unknown) and a lime checkbox with a dark tick; checked rows get the light lime highlight. Already-linked creators open
  checked (handles not in the creator list still show, so they can be unlinked). Selections survive search changes.
- Save Asset persists link and unlink (`linked_creators`), Asset Details list + "Linked Creators (N)" update at once;
  Cancel discards.
### Added
- `tests/test_asset_linked_picker.py` (6 tests).

## [1.13.0] - 2026-12-09 — My Assets: Link Creators dialog (owner's mockup)
### Added
- `app/widgets/link_creators.py` `LinkCreatorsDialog`: header "Link to <asset>" with the asset logo; "Search name or
  @handle" + "All platforms" filter; scrollable list of every saved creator (`creator_store`) with checkbox, round photo
  (initials when missing), name + @handle, platform logo + name, right-aligned followers. Checked rows get a light lime
  highlight; header checkbox selects / unselects the visible eligible rows; creators already linked show **Linked** and
  can't be checked. Selection survives search / filter. Footer "N selected", Cancel, "Link Selected (N)" (disabled at 0).
- My Assets right-click menu: **Link Creator** (user-plus icon) at the top when a card is right-clicked; it opens the
  dialog for that card's asset (`menu.link_target`), whatever else is selected.
- `AssetsPage.link_creators(identifier, handles)`: adds all new handles in one save (`linked_creators` in
  `library_store`), skips duplicates case / @ insensitive. Demo assets keep links in memory only.
- `tests/test_link_creators.py` (10 tests).
### Changed
- Asset details **Link Creator** button opens the new dialog (the old single-creator dropdown is gone).

## [1.12.0] - 2026-12-09 — My Assets: real YouTube channel sync (public RSS)
### Added
- `app/services/youtube_sync.py`: Sync Now reads the channel's public uploads feed
  (`https://www.youtube.com/feeds/videos.xml?channel_id=UC…`, latest 15 uploads, no API key). Every sync saves one dated
  snapshot per video in the new `library_store` table `video_snapshots` (title, publish date, url, views — NULL when the
  feed has no count — likes, source name "YouTube RSS", source feed URL, UTC capture time). Snapshots are never updated.
- `assets` columns `youtube_channel_id`, `last_sync_at` (last successful sync), `sync_status` ("" / OK / Stale),
  `sync_error`, `sync_attempt_at`. A `@handle` (or handle URL) is resolved once to the UC id from the public channel page
  and saved. Edit / Manual Add form has a **YouTube Channel ID** field (UC id, /channel/ link or @handle); Auto Import
  saves the UC id when the link contains one.
- My Assets details > **Recent Performance** for saved YouTube assets: **Sync Now** button (runs on a background thread),
  "Last Sync: <local time> · Source: YouTube RSS", one row per video (title, Published date, Views or **—**, **24h ±N**
  only when the newest count and a count 24–48 h older both exist; tooltip = source URL + capture time). The demo
  Reach / Engagement / earnings chart are hidden for these assets.
- Failed sync (network / HTTP / bad XML / no channel) keeps every saved snapshot, marks the asset **Stale** (badge +
  "Sync failed <time>: <reason>. Showing the last saved data.") and logs a Failed row in Sync History. The next good
  sync clears it.
- Subscribers / channel total views are not in the RSS feed: new `asset_metrics` table (value + source + source URL +
  time); the panel shows these cards only when a source saved them. Nothing writes them yet.
- `tests/test_youtube_sync.py` (16 tests, fake fetchers only).
### Changed
- Saved assets with followers 0 show "—" in Basic Information (0 meant "unknown"). Deleting an asset also deletes its
  snapshots and metrics.
- Live 2026-12-09 ~02:10 PKT on a temp data folder: Think With Yash (`UCTlqYXP37sSJL5wE0MEbEYw`) Sync Now saved 15 videos; 3 view counts matched an independent fetch of the same public RSS (3,482,167 / 1,163,328 / 1,231,388); a new process re-opened the data and showed the same 15 rows + Last Sync; a simulated network failure showed Stale with all 15 rows kept.

## [1.11.0] - 2026-12-07 — My Assets multi-select + delete that persists
### Added
- My Assets grid multi-select (`app/pages/assets.py`, `app/widgets/assets.py`): left-drag on empty grid space draws a
  lime, semi-transparent drag box (`SelectionBand` on the new `AssetGridHost`) and selects every card it touches (Ctrl
  while dragging adds to the selection). Selected cards get a lime border + light lime tint and a code-drawn checkbox
  (`SelectCheck`: lime fill, black tick) next to the 3-dot button; clicking the checkbox unselects that card.
  Ctrl+click toggles a card. Esc or a plain click on empty grid space clears the selection.
- Right-click menu (`AssetsPage.selection_menu`, objectName `AssetSelectionMenu`): Select All, Unselect All, divider,
  Delete Assets (N), with black-and-white line icons (new `check-square` / `square` paths in `icons.py`, existing
  `trash`). Select All selects only what the current tab + platform + type + search filters show; changing a filter
  drops hidden cards from the selection. Right-click on a card that is not selected selects only that card first.
- Bulk delete asks first ("Delete N selected assets?" + how many saved / demo) — No keeps everything and the selection.
- Demo assets deleted on My Assets now stay deleted: their stable ids are stored in the new `deleted_demo_assets` table in
  `library_store` (creators.db) and filtered out of `ASSET_RECORDS` whenever the page loads
  (`LibraryStore.deleted_demo_assets / add_deleted_demo_assets / restore_deleted_demo_assets`).
- `tests/test_assets_multiselect.py` (9 tests).
### Changed
- Single delete (card 3-dot "Delete Asset" and details "Delete Asset") and bulk delete share one function,
  `AssetsPage._delete_assets`: saved assets are deleted from `library_store` (+ cached avatar), demo assets are recorded
  as deleted; then grid, stat cards, tab counts, result line and details panel refresh and the selection is cleared.
  The demo confirm text now says the asset stays hidden after restart (was "current session").
- A plain click on a card still opens the details panel; it also clears any multi-selection.

## [1.10.0] - 2026-12-06 — Add Creator > Auto Import rebuilt to the owner's mockup
### Changed
- Auto Import tab layout (`app/widgets/bulk_import.py`): left **URL Queue** card (text box "Paste profile links, one per
  line…", one aligned row Paste List / Import File / Clear / lime **+ Add to Queue**, then a "# | URL (N)" list of the
  queued URLs with platform icons and no row menu); right **Import Results** (the existing queue table, renamed; counters
  Total / Ready / Processing / Queued / Failed; progress "N of M completed"; row "⋮" actions kept); below it two
  equal-height cards **Import Settings** (Minimum followers, Parallel workers, Saving mode) and **Gemini Analysis**
  (Gemini AI analysis, Headless mode toggles). Card headers have a pale lime band. Side by side from 1100 px, stacked
  below; the bulk dialog now opens at 1280 x 880 (capped to the screen).
- Add to Queue is a separate step: valid and duplicate links are queued (duplicates flagged as before) and removed from
  the box; invalid lines stay in the box, highlighted red, with an inline note. Start Import still adds links left in
  the box, then processes the queue. Clear now clears only the text box (it no longer clears a finished queue).
- Footer: Save All (N) always shown (enabled when rows are Ready to review); Pause toggles to Resume; Start Import shows
  "Running…" while active. Bottom-left failure reason / progress line unchanged.
- Saving mode replaces the "Review before saving" / "Auto-save verified creators" checkboxes. The other checkboxes
  (download photos, detect audio, skip duplicates, detect niche, detect country) are no longer shown; their saved values
  (same keys in the creators.db settings JSON) are kept and still applied.
### Added
- Headless mode preference (`ImportSettings.gemini_headless`, default on): passed to Gemini Web Chat analysis via
  `creator_analysis.analyze_creator(headless=)` -> existing `gemini_web.ask(headless=)` (off = visible Chrome window).
  `gemini_web.py`, `gemini_config.py`, `gemini_card.py`, `instagram_session.py`, `instagram_auth.py` not modified.
- `tests/test_bulk_import_v110.py` (13 tests).
### Fixed
- Import settings were lost after a restart when the previous queue had fully finished (`ImportQueue.restore()` cleared
  the settings row too); they are now saved back.
### Verified
- Tests: 148 pass (RUN_TESTS.bat).
- Live on a temp copy of the real data (2026-12-06): TikTok khaby.lame fetched (163M) + Gemini Web Chat (headless)
  niche Comedy -> Ready to review -> Save All saved it; Pause / Resume / Stop / Start again / Retry Failed worked;
  Instagram vicblends and braid.studio failed "session may be limited" (Instagram's own session check answered HTTP 302
  at the same time), footer showed "Instagram rate limited".

## [1.9.0] - 2026-12-06 — Settings > Platform Accounts & AI redesign (mockup) + full wiring
### Changed
- Settings > Platform Accounts follows the owner's mockup: header "Platform Accounts & AI" with Cookie Help and Test All
  Connections; 2x2 cards (Instagram, TikTok, YouTube, Facebook) with real colour brand logos
  (`app/resources/brand_logos.py`, inline SVG), name, status line ("Last tested 06 Dec 2026 · account", "Couldn't verify
  connection", "Not set up", "Cookies saved · not tested yet") and status pill (Connected green, Expired / Invalid red,
  Not Tested / Not Set Up grey, Testing… blue). "Credential Setup" + "JSON / TXT" always visible (no collapse); editor
  "Paste cookies here…" (saved values never shown: "Saved cookies (encrypted) — paste new to replace"); one button row
  Paste Cookies, Import File | Clear, Test, Save (lime). Narrow cards drop button icons, then wrap to two rows.
- The right "Security & Connection Help" panel and the per-card helper texts are gone; the step-by-step export guide
  opens from Cookie Help (`CookieHelpDialog`).
- Gemini AI is a bar under the section (`app/widgets/gemini_bar.py`): status pill (Web Chat signed in / API key set /
  Not connected…), Preferred AI Mode API | Web Chat, Analyze creator profiles toggle, Sign in to Gemini (existing Chrome
  flow) or Set API Key (dialog: verified, DPAPI-encrypted, never shown again), Test Connection (background), Logout (Web
  Chat profile, asks first) or Remove Key. Mode + toggle persist (gemini_config). One row when wide enough, else two.
### Added
- Paste Cookies reads the clipboard; Import File validates the format (Netscape cookies.txt or JSON array /
  EditThisCookie / {"cookies": [...]}) with `platform_sessions.detect_format`; errors and results show inline.
- Unreachable tests are persisted (`attempt_at` / `attempt_message`, `platform_sessions.last_attempt`) so "Couldn't verify
  connection" survives a restart; the status itself is still never changed by network / 429 / 5xx.
### Fixed
- Instagram session check: Instagram's `web_form_data` no longer returns the username, so valid sessions showed
  "Couldn't reach (unexpected answer)". `status: ok` + `form_data` now = Connected; username best-effort from the user
  info endpoint.
- Gemini bar treats Web Chat as signed in only when the app's Chrome profile exists.
### Verified
- 135 tests pass on the owner's PC (RUN_TESTS.bat, was 124): 11 new in `tests/test_platform_accounts.py`, 3 new Instagram cases,
  updated card / Settings smoke tests.
- Live 2026-12-06 with the owner's fresh cookie exports (Import File -> Save into the real encrypted storage -> Test All):
  Instagram Connected, TikTok Connected (danish19314), YouTube Connected (@BsnsjajaBsnsja), Facebook Connected (David
  Son); Gemini Web Chat signed in. Temp data copy: Save -> restart shows Connected + last test, invalid file rejected with
  editor unchanged, Clear TikTok removed only TikTok; real storage untouched. Cookie files deleted from the PC.
- Screenshots at 1440 / 1280 px: no clipping, no secret values.

## [1.8.1] - 2026-12-06 — Creators Auto Import: latest failure reason in the queue footer
### Changed
- Add Creator > Auto Import > Import Queue footer (bottom-left line only, `app/widgets/bulk_import.py`): while a
  Failed row exists it shows the short reason of the LATEST failed row (newest `updated_at`, i.e. the stored failure
  time; same-second ties use the order the failures were seen) with a red alert icon (circle with "!", same stroke
  style as the icon set, colour = Failed pill red `#C24040`), e.g. "Instagram session expired". Long errors are
  mapped to short text by `short_failure_reason()` (session expired / profile not found / rate limited / login
  required / not connected / network error / Gemini error, quota, key, not connected / unexpected error), anything
  else is cut to 48 chars with an ellipsis; the full reason (`@handle: error`) is the tooltip. When no Failed row is
  left (Retry Failed succeeded, rows removed, queue cleared) the normal green "Progress saved • Resume any time" /
  "Importing in the background • Progress saved" / "Stopping…" line comes back. Works after a restart: the reason
  and time come from the persisted `import_queue.error` / `updated_at` columns. No other UI / layout change;
  `theme.qss` and `icons.py` untouched (the `alert-circle` path is registered from `bulk_import.py`).
### Verified
- 124 tests pass on the owner's PC (5 new in `tests/test_bulk_import.py` › `FooterFailureReasonTests`: reason
  mapping + truncation, failure -> short reason + red icon, two failures -> latest, Retry Failed success / removing
  rows -> normal message, restart from the same store -> queue restored + latest reason by stored time).
  Screenshot at 1280 px (fake fetcher, temp data dir): footer "Instagram session expired" with red icon, no clipping.

## [1.8.0] - 2026-12-06 — My Assets: Add Asset dialog (Auto Import + Manual Add), saved assets on the page
### Added
- **Add Asset** dialog (`AddAssetDialog`, `app/pages/assets.py`) per the owner's mockup: tabs **Auto Import** (lime,
  default) and **Manual Add** (the existing asset form, now `AssetForm`, fields unchanged). Footer Cancel +
  "Save Assets (N)" (N = Ready rows).
- Auto Import tab (`app/widgets/asset_import.py`): "Profile, page, or channel URLs" box (one URL per line) with Fetch
  Details, Paste, Clear and the line "N valid links detected • Auto-detect platform" (+ duplicates / invalid);
  "Gemini Auto-Analyze" card with toggle (ON: valid links fetch + analyze automatically 800 ms after paste/typing;
  OFF: only Fetch Details, niche / country stay Unknown); "Detected Assets" table (28 px round avatar or initials,
  bold name over @handle, Platform, Followers, Niche (Gemini), Country, Status pill, Edit pencil, Remove x).
  Statuses: Waiting, Fetching, Analyzing, Ready, Duplicate (in the list / already in My Assets), Failed (tooltip =
  reason), Invalid. Edit fixes name / handle / followers / niche / country and marks the row Ready.
- `app/services/asset_import.py`: per-line parsing (reuses `import_links.detect_link`), `AssetFetchJob` (reuses
  `platform_profiles.fetch_profile` + the bulk-import Gemini path `creator_analysis.analyze_creator` and its locks;
  Gemini errors never fail a row), `AssetImportRunner` (shared QThreadPool, 3 workers, never blocks the UI; closing
  the dialog cancels and deletes unsaved avatars), AssetRecord <-> Asset bridge, `save_ready_rows`.
- `tests/test_asset_import.py` (13 tests, fake fetcher + fake Gemini).
### Changed
- `library_store.assets`: new columns handle, niche, country, email, status, avatar_path, page_type,
  page_monetization (ALTER TABLE migration; Excel Sync / Reports unchanged).
- My Assets page lists saved assets from `library_store` (newest first) above the in-memory demo assets; Add (both
  tabs), Edit, Delete, monetization toggle and Link Creator of saved assets write to `library_store`. Asset cards and
  the details panel show the saved profile photo (initials circle when there is none).
### Verified
- 119 tests pass on the owner's PC (106 + 13 new). Live on a temp COPY of the owner's data (2026-12-06): TikTok
  khaby.lame -> Khabane lame, 163M, Comedy, Ready; YouTube MrBeast -> 529M, Lifestyle, Ready; repeated vicblends URL ->
  Duplicate; Instagram vicblends and braid.studio -> Failed "Your Instagram session has expired" (the saved Instagram
  cookies are expired). Gemini answered (niche filled; country Unknown — no explicit evidence). Saved 2 assets, page
  went from 12 to 14 assets.
### Known limits
- Unknown followers are saved as 0; Gemini country is "Unknown" unless the bio states it; demo assets are still shown
  next to saved ones; the header "Import Assets" button is still a placeholder.

## [1.7.0] - 2026-12-04 — Excel Sync (template, bidirectional sync, conflict preview, backups, history)
### Added
- Real **Excel Sync** page (`app/pages/excel_sync.py`, `app/widgets/excel_sync.py`, `app/styles/excel_sync.qss`) replacing the placeholder.
- `app/services/excel_template.py`: the 4-sheet workbook (Videos, Creators, My Assets, Sync History) with styled headers,
  data validation, conditional formatting and autofilter; bundled template `templates/Creator_Manager_Pro.xlsx`.
- `app/services/excel_sync.py`: two-way sync between the workbook and the tool (creators.db + library_store).
  Stable IDs (`CRE-001`, `VID-001`, `AST-001` = database id); per-field snapshot hashes (`excel_sync_snapshot`) decide
  which side changed; conflicts (both changed / no snapshot and different) go to a preview with Keep Excel / Keep Tool /
  Skip; new rows are added both ways; rows missing on one side are reported (Missing in Excel / Missing in Tool) and
  never deleted automatically; workbook + database are backed up (`excel_backups/`) before every apply; cells edited in
  place so styles / validations / CF / hyperlinks stay; atomic save, database restored if the workbook save fails;
  Sync History rows written to the workbook and to `library_store`; Auto Update applies safe (non-conflict) changes only;
  clear errors for a locked (open in Excel) or invalid template.
- `tests/test_excel_sync.py` (29 tests).
### Changed
- `app/storage/library_store.py`: `creator_extras` table (Creator YT Status / Notes) + sync history helpers.
- `app/main_window.py`, `main.py`: Excel Sync page wired into navigation.
### Verified
- 106 tests pass on the owner's PC (2026-12-04). Live E2E on a temp COPY of the owner's data: 15/15 steps (rerun 2026-12-04).
### Known limits
- Video Manager / My Assets pages still show in-memory demo data (videos/assets that come from Excel are visible in Reports only); Creator YT Status / Notes are stored in the `library_store` `creator_extras` table; followers come back from the tool in short form (e.g. "9.4M"); sheets use autofilter + conditional formatting, not Excel Table objects; clearing required cells in Excel can flag a row Invalid.

 - 2026-12-03 — Bulk Add Creator (Auto Import for Instagram, TikTok, YouTube, Facebook)
### Added
- Add Creator dialog redesigned like the owner's reference ("Bulk Import - Creator Manager Pro"): tabs **Auto Import**
  (bulk) and **Manual Add** (unchanged form + save path). Auto Import = "Import Creators" card (platform counters,
  multi-line link box, Paste List, Import Excel / CSV / TXT, Clear, validation line "N valid links • N duplicates •
  N invalid"), "Import Settings" card (Minimum followers, Parallel workers 1-10 default 3, Download profile photos,
  Detect audio type, Gemini AI analysis, Skip duplicates, Detect niche & sub-niches, Auto-save verified creators,
  Detect country & language, Review before saving - off by default), "Import Queue" card (Total / Added /
  Processing / Queued / Failed pills, progress bar, "x of y completed", table #, Creator (photo + platform icon +
  handle), Followers, Niche / Sub-niche, AI Analysis, Status, "…" row menu) and footer "Progress saved • Resume any
  time" + Retry Failed, Stop, Pause, Start Import / Resume, Close. Real rows only, never demo rows.
- `app/services/import_links.py`: platform detection + handle normalisation from URLs (instagram.com/x,
  tiktok.com/@x, youtube.com/@x | /channel/UC… | /c/x | /user/x, facebook.com/x | profile.php?id=), split by
  lines / commas / spaces, duplicates inside the list and already in creators.db, URL extraction from any .xlsx cell
  (openpyxl, incl. hyperlinks), any CSV cell or TXT line, follower-text parsing ("51M", "1,234", "12.5K").
- `app/services/platform_profiles.py`: real fetchers. Instagram = existing session fetch; TikTok = headless
  Edge/Chrome with only the login cookies of the saved TikTok session (a full cookie export gets HTTP 403) reading
  `__UNIVERSAL_DATA_FOR_REHYDRATION__` (exact followers / videos, nickname, bio, avatar); YouTube = public channel
  page `ytInitialData` (title, description, avatar, subscriber + video count as YouTube rounds them, recent video
  titles; retried when YouTube's A/B header hides the subscriber line); Facebook = page with the saved Facebook
  session (name, "51M followers" as shown, intro text, profile picture, recent post texts). Missing values stay empty.
- `app/services/import_queue.py`: `ImportQueue` state machine (idle / running / paused / stopping / stopped /
  finished) on a private QThreadPool; per row: duplicate check -> fetch (3 attempts, backoff + jitter on 429 /
  network) -> Minimum followers ("Skipped (below min)", not saved) -> photo into creator_photos -> Gemini analysis
  (Web Chat strictly one at a time, API 2; "something went wrong" answers retried after 12 / 30 / 60 s) -> save via
  the same CreatorStore path as Manual Add, or "Ready to review" (Review & edit with the existing form, Save, Skip,
  Save All). Headless-browser fetches (Instagram / TikTok) max 2 at once. Skip duplicates off = refetch + update.
- `app/storage/import_queue_store.py`: tables `import_queue` + `import_queue_meta` in creators.db. Every row change
  is saved; after a restart / crash in-flight rows go back to Queued and the dialog offers Resume; failed rows stay
  for Retry Failed; orphan photos of rows killed mid-way are removed on restore.
- Icons: tiktok, youtube, facebook, stop, x-circle, zap, clipboard, loader, list-ordered, chevron-up.
- `tests/test_bulk_import.py` (17 tests): URL detection / normalisation, invalid links, duplicates, xlsx / csv / txt
  parsing, TikTok / YouTube / Facebook parsers, min followers, pause / resume / stop / retry state machine, Gemini
  hiccup retry, persistence + crash resume, orphan photo cleanup, review flow, settings bounds, dialog at 1100/1600 px.
### Changed
- `CreatorsPage.open_add_dialog` reloads the list after the bulk dialog closes and when a row finishes after Close.
- Close in Auto Import = Pause (in-flight rows finish and save; the rest waits for Resume).
- Edit Creator keeps the previous single-creator layout (Instagram refetch + Manual); new "Review Creator" mode for
  queue rows waiting for review.
### Verified live (owner's PC, 2026-12-03)
- 14-link mixed list (Instagram / TikTok / YouTube / Facebook + junk): 4 added — Instagram vicblends 4.5M,
  Instagram bradmondonyc 2.2M, TikTok khaby.lame 162.9M, YouTube MrBeast 529M (photos + niche saved).
- Duplicates celestebarber and safro_fades detected (already in creators.db); Instagram braid.studio not found.
- TikTok vicblends, YouTube BradMondo and Facebook natgeo fetched but failed on Gemini Web Chat errors ("Sorry,
  something went wrong" after all retries); they stay in the queue for Retry Failed.
- Invalid link and an in-list duplicate detected. Minimum followers filter, Pause / Resume, Stop, Retry Failed and
  resume after a killed app (crash-restart) verified. Queue screenshots checked at 1100 and 1600 px (no clipped text).
- Tests: 77 pass (all modules except the in-progress `tests/test_excel_sync.py`, which belongs to the Excel Sync work).

## [1.5.0] - 2026-12-03 — Real cookie session tests for Instagram, TikTok, YouTube, Facebook
### Added
- `app/services/platform_sessions.py` (pure Python): per-platform cookie parsing (JSON / Netscape TXT / "a=b; c=d"),
  domain filter (instagram.com / tiktok.com / youtube.com + google.com / facebook.com), required-cookie check
  (Instagram `sessionid`; TikTok `sessionid`/`sessionid_ss`/`sid_tt`; YouTube `SID`/`__Secure-1PSID`/`__Secure-3PSID`;
  Facebook `c_user` + `xs`), DPAPI-encrypted storage (Instagram via `instagram_auth`, shared with Auto Import),
  real HTTPS session checks and persisted last status / verified username / test time (never cookie values).
- Checks: Instagram `GET /api/v1/accounts/edit/web_form_data/` (X-IG-App-ID); TikTok
  `GET /passport/web/account/info/?aid=1459`; YouTube `GET /account` (redirect to Google sign-in = Expired, logged-in
  page -> handle via ytInitialData / `youtubei/v1/account/account_menu`); Facebook `GET /settings` with browser
  navigation headers (redirect to login = Expired, checkpoint = Verification Required, `"NAME"` = account name).
- Statuses on every card: Connected, Expired, Invalid Cookies, Verification Required, Not Connected, Testing…, Not Tested.
  Network errors, timeouts, HTTP 429 / 5xx / unexpected answers keep the previous status and show
  "Couldn't reach X (…) — try again" (never Expired).
- Cards show "Account: <username> · Last tested: dd MMM yyyy HH:mm" on the face; details show the message, a masked
  summary (cookie names + count only) and the last test time. Save validates, encrypts, clears the editor and tests.
- Test runs in a QThread; "Test All Connections" tests all four platforms + Gemini without blocking or popups.
- `tests/test_platform_sessions.py` (17 tests): parsing, required cookie -> Invalid, masking, status mapping from fake
  HTTP answers incl. 429 / 5xx / network error -> not Expired, encrypted storage, card + Test All GUI flows.
### Removed
- All demo texts and popups on the Platform Accounts cards ("Demo only…", demo import/save/test/guide messages,
  "Open a real Reel in Video Manager to verify…"), `SettingsPage.show_capability_demo` and the card's right-click
  Preview / Download / Upload demo menu (signals kept for compatibility, nothing connected).
### Verified live on the owner's PC (2026-12-03 12:50 PKT, authorized test accounts)
- Instagram Connected (mireyaa270), TikTok Connected (danish19314), Facebook Connected (David Son),
  YouTube Expired (the provided cookies are logged out: Google redirects to sign-in, also in a real headless Edge).
  Instagram Auto Import still has its session (`instagram_auth.has_session()` = True). Tests: 60 pass.

## [1.4.1] - 2026-12-03 — Gemini Web Chat uses Google Chrome only
### Fixed
- "Sign in to Gemini" opened Microsoft Edge. Gemini Web Chat now uses Google Chrome only (`browser_runtime.find_chrome`,
  `chrome_status`, `require_chrome`; other Chromium browsers that register chrome.exe, e.g. Cent Browser, are ignored).
  No Edge fallback: a clear "Google Chrome is not installed" error instead.
- Dedicated Chrome profile `<app data>/gemini_chrome_profile`, independent of personal Chrome and Edge; login window
  and Playwright (Test Connection, analysis) both use it. The old `gemini_web_profile` folder is removed.
- Signed-in account label cleaned to "NAME (email)". Verified live on the PC: manual Gmail login in the Chrome window,
  session persists after closing and in a new process, Test Connection and a Gemini prompt both work.
- Instagram Auto Import (Edge first) and API mode unchanged. Test added (43 total).

## [1.4.0] - 2026-12-03 — Reports page
### Added
- Reports page (`app/pages/reports.py`, `app/widgets/reports.py`, `app/styles/reports.qss`) matching the owner's
  reference: 7 summary cards with period trends, Platform / Creator / Asset / Date Range filters + Clear Filters,
  Assets Overview with monetization rings, Platform Summary, Top 5 Videos (thumbnail, views, likes, Open link),
  Earnings Breakdown bars, Action Required tiles, Recent Sync History (Success / Failed), responsive reflow.
- `app/storage/library_store.py`: SQLite `videos`, `assets`, `sync_history` tables in `creators.db` + `log_sync()`.
- `app/services/report_export.py`: all statistics from saved rows only; Export Report -> Excel (5 sheets) or PDF.
- `tests/test_reports.py` (13 tests). `requirements.txt`: + `openpyxl>=3.1`.

## [1.3.0] - 2026-12-03 — Gemini two AI modes + Instagram session Auto Import
### Added
- Gemini **Web Chat** mode (`app/services/gemini_web.py`): "Sign in to Gemini" opens a plain Edge/Chrome window on a
  dedicated app profile (`<app data>/gemini_web_profile`, separate from the personal browser); the owner logs in
  manually. Session reused after restart; Test Connection, Re-login (on expiry), Logout (deletes the profile).
  Analysis runs headless through Playwright on that profile — no security bypass. Fragile by nature: if Gemini
  changes its page, Web Chat may need a fix; API mode is the stable option.
- **Preferred AI Mode** (API / Web Chat) in the Gemini card; creator analysis uses the selected mode
  (`gemini_config.preferred_mode`, `backend_ready`, `not_ready_message`).
- API mode: **Disconnect** button (removes the saved key); model selector moved into the API panel.
- `app/services/browser_runtime.py`: finds installed Edge / Chrome for Playwright.
- `app/services/instagram_auth.py`: Instagram cookies for Auto Import, DPAPI-encrypted, saved automatically when
  the owner saves Instagram cookies in Settings (cleared with Clear).
- Instagram Auto Import **session route**: with saved cookies the app opens the profile headless and reads
  Instagram's own GraphQL responses (followers, posts, bio, HD photo, recent reels with captions and audio type:
  original sound / licensed music). Public endpoint stays as fallback without cookies.
- Analysis prompt gets Instagram's audio labels per reel; JSON extraction tolerant of chat formatting.
- Tests for GraphQL parsing, cookie parsing, mode helpers, web-mode routing, two-mode card (42 total incl. Reports WIP).
### Changed
- `requirements.txt`: + `playwright>=1.47,<2` (uses installed Edge/Chrome, no browser download). `RUN_APP.bat`
  reinstalls requirements if Playwright is missing.
- `gemini_config` honours `CMP_DATA_DIR` (tests use an ini file, never the owner's registry).

## [1.2.0] - 2026-12-03 — Add Creator redesign + real creator storage
### Added
- `app/storage/creator_store.py`: permanent SQLite creator storage (app data dir, or `CMP_DATA_DIR`), duplicate
  detection per platform (case-insensitive, `@` ignored), local profile photo copies, saved AI analysis per creator.
- `app/services/instagram_profile.py`: real Instagram Auto Import (public `web_profile_info` endpoint): username,
  name, followers, posts, bio, recent reels + captions, profile photo download. Clear errors for not found /
  private / login wall / rate limit (HTTP 429) / network, with manual fallback. No simulated data.
- `app/services/creator_analysis.py`: Gemini analysis of bio + 5 recent reel captions → main niche, sub-niches,
  audio type, content language; country stays "Unknown" unless the model quotes explicit evidence.
- Tests: Instagram parsing, analysis parsing, store CRUD/persistence/duplicates, dialog manual + AI merge,
  duplicate banner (22 total, all pass on the owner's PC).
### Changed
- `app/pages/creator_dialog.py` rewritten: Auto Import / Manual Add tabs, step indicators (profile fetched, photo
  saved, AI analysis), editable AI-suggested fields with badges, sub-niche chips, Reanalyze, "Keep manually edited
  fields", PC photo picker, duplicate banner, background workers (UI never freezes), responsive below 820 px.
- `app/pages/creators.py`: loads from SQLite (demo records only while the DB is empty); add / edit / favorite /
  pause / delete persist; "Open creator page" opens the real profile URL.
- `Creator` model: `id, display_name, bio, posts, language, profile_url, source`.

## [1.1.0] - 2026-12-03 — Platform Accounts & AI redesign
### Added
- Gemini AI card (`app/widgets/gemini_card.py`) + `app/gemini_config.py` (real key verification, DPAPI-encrypted storage,
  model list from API, Analyze creator profiles toggle gated on a verified key).
- Icons: shield, lock, sparkle, eye, eye-off, info.
- Tests: Gemini config tests, Platform Accounts redesign GUI test (13 total).
### Changed
- Settings > Platform Accounts redesigned to match the owner's reference: compact 2x2 platform cards with expandable
  Credential Setup, Gemini card in the same container, "Security & Connection Help" panel matching left height.
- Preview/Download/Upload moved from card buttons to the card right-click menu (signals unchanged).
- Settings tab labels: Download, Upload.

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
