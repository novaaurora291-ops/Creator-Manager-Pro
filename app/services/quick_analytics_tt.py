"""v1.64.0 Quick Creator Analytics - TikTok reader.

Probed live 2026-12-22 (@khaby.lame):
* the profile numbers come from the page itself: ``/@user`` HTML -> ``__UNIVERSAL_DATA_FOR_REHYDRATION__`` ->
  ``webapp.user-detail`` (followers, likes, video count, bio, region when TikTok gives it) - ``READ_JS`` in the page;
* the recent videos come from yt-dlp's TikTok user listing (``videos``; TikTok signs its own item_list calls, so the
  page's request cannot be replayed): views, likes, comments, duration, upload time, caption, sound name
  ("original sound" = the creator's own audio, anything else = a music track). Runs in a worker thread.
"""

import json

READ_JS = r"""
(() => {
  const S = window.__cmpQa = {state: 'running', error: '', done: false, user: null, posts: [], reels: [], needsPosts: true};
  const USER = %USER%;
  const fail = (code) => { S.state = 'error'; S.error = code; S.done = true; };
  (async () => {
    try {
      const html = await (await fetch('/@' + encodeURIComponent(USER) + '?lang=en', {credentials: 'include'})).text();
      const m = html.match(/<script id="__UNIVERSAL_DATA_FOR_REHYDRATION__" type="application\/json">(.*?)<\/script>/s);
      let ud = null;
      try { ud = m ? (JSON.parse(m[1]).__DEFAULT_SCOPE__ || {})['webapp.user-detail'] : null; } catch (e) { ud = null; }
      if (!ud) { const el = document.getElementById('__UNIVERSAL_DATA_FOR_REHYDRATION__');
        try { ud = el ? (JSON.parse(el.textContent).__DEFAULT_SCOPE__ || {})['webapp.user-detail'] : null; } catch (e) { ud = null; } }
      const info = (ud && ud.userInfo) || {}; const u = info.user || {}; const st = info.stats || {};
      if (!u.uniqueId) { return fail(ud && ud.statusCode ? 'no_user' : 'no_data'); }
      S.user = {id: u.id || '', username: u.uniqueId, full_name: u.nickname || '', followers: st.followerCount ?? null,
        following: st.followingCount ?? null, posts: st.videoCount ?? null, bio: u.signature || '', category: '',
        city: '', country: u.region || '', url: (u.bioLink && u.bioLink.link) || '', likes_total: st.heart ?? null,
        pic: u.avatarLarger || u.avatarMedium || '', language: u.language || ''};
      S.state = 'done'; S.done = true;
    } catch (e) { fail(String(e && e.message || e)); }
  })();
  return 'started';
})()
"""

REGIONS = {"US": "United States", "GB": "United Kingdom", "CA": "Canada", "AU": "Australia", "NG": "Nigeria",
           "GH": "Ghana", "KE": "Kenya", "ZA": "South Africa", "JM": "Jamaica", "PK": "Pakistan", "IN": "India",
           "BD": "Bangladesh", "AE": "UAE", "SA": "Saudi Arabia", "FR": "France", "DE": "Germany", "ES": "Spain",
           "IT": "Italy", "BR": "Brazil", "MX": "Mexico", "PH": "Philippines", "ID": "Indonesia", "TR": "Turkey",
           "SN": "Senegal", "NL": "Netherlands", "IE": "Ireland", "NZ": "New Zealand", "EG": "Egypt", "MA": "Morocco"}


def read_js(username: str) -> str:
    return READ_JS.replace("%USER%", json.dumps((username or "").lstrip("@")))


def videos(username: str, limit: int = 12, ydl_class=None) -> list[dict]:
    """The creator's newest videos (raw post dicts like the Instagram reader's). Blocking - run off the UI thread."""
    if ydl_class is None:
        import yt_dlp

        ydl_class = yt_dlp.YoutubeDL
    options = {"quiet": True, "no_warnings": True, "skip_download": True, "extract_flat": "in_playlist",
               "playlistend": limit, "ignoreerrors": True}
    with ydl_class(options) as ydl:
        info = ydl.extract_info(f"https://www.tiktok.com/@{username.lstrip('@')}", download=False) or {}
    posts = []
    for entry in (info.get("entries") or [])[:limit]:
        if not entry:
            continue
        track = (entry.get("track") or "").strip().lower()
        posts.append({"code": str(entry.get("id") or ""), "type": 2, "duration": entry.get("duration"),
                      "likes": entry.get("like_count"), "comments": entry.get("comment_count"),
                      "views": entry.get("view_count"), "t": int(entry.get("timestamp") or 0),
                      "caption": (entry.get("description") or "")[:600],
                      "audio": ("original" if track.startswith("original sound") or track.startswith("som original")
                                else "music") if track else "",
                      "location": entry.get("location") or "", "pinned": False})
    return posts
