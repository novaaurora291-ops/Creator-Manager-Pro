"""v1.64.0 Quick Creator Analytics - Instagram reader (runs INSIDE the signed-in Instagram page of the in-app browser).

Tested live on 2026-12-22 with the owner's session: Instagram's old REST endpoints answer 404, the profile page uses
GraphQL queries. The reader replays the page's own queries with the page's own tokens:

* ``PolarisProfilePageContentQuery``  (id)        -> user: follower_count, media_count, biography, category, city ...
* ``PolarisProfilePostsQuery``        (username)  -> recent posts: caption, video_duration, like / comment count,
                                                     taken_at, clips_metadata (music vs original audio), location
* ``PolarisProfileReelsTabContentQuery_connection`` -> play_count of the recent reels (views)

Doc ids come from the page modules (``require(<name>_instagramRelayOperation)``) and the required "provided
variables" from ``require(<name>.graphql).params.providedVariables`` - so nothing is hard-coded that Instagram rotates.
The script only collects raw numbers / text; ``quick_analytics.compute`` turns them into the 10 metrics.
"""

import json

READ_JS = r"""
(() => {
  const S = window.__cmpQa = {state: 'running', error: '', done: false, user: null, posts: [], reels: []};
  const USER = %USER%;
  const grab = (text, re) => ((text || '').match(re) || [])[1] || '';
  const fail = (code) => { S.state = 'error'; S.error = code; S.done = true; };
  const html = document.documentElement.innerHTML;
  const dt = grab(html, /"DTSGInitialData",\[\],\{"token":"([^"]+)"/);
  const lsd = grab(html, /"LSD",\[\],\{"token":"([^"]+)"/);
  const csrf = decodeURIComponent(grab(document.cookie, /(?:^|; )csrftoken=([^;]*)/));
  const gql = async (name, vars, fallbackDoc, fallbackProvided) => {
    let doc = '', q = null;
    try { doc = String(window.require(name + '_instagramRelayOperation')); } catch (e) { doc = ''; }
    try { q = window.require(name + '.graphql'); } catch (e) { q = null; }
    if (!/^\d+$/.test(doc)) { doc = fallbackDoc || ''; }
    if (!/^\d+$/.test(doc)) { throw new Error('no_doc:' + name); }
    if (!q && fallbackProvided) { Object.assign(vars, fallbackProvided); }
    const provided = (q && q.params && q.params.providedVariables) || {};
    for (const key of Object.keys(provided)) {
      try { vars[key] = provided[key].get(); } catch (e) { vars[key] = false; }
    }
    const body = new URLSearchParams({fb_dtsg: dt, lsd: lsd, doc_id: doc, variables: JSON.stringify(vars),
      fb_api_req_friendly_name: name, fb_api_caller_class: 'RelayModern', server_timestamps: 'true', __a: '1', __comet_req: '7'});
    const r = await fetch('/graphql/query', {method: 'POST', credentials: 'include', body: body.toString(),
      headers: {'Content-Type': 'application/x-www-form-urlencoded', 'X-FB-LSD': lsd, 'X-CSRFToken': csrf,
                'X-IG-App-ID': '936619743392459', 'X-FB-Friendly-Name': name}});
    if (r.status === 429) { throw new Error('rate_limited'); }
    if (!r.ok) { throw new Error('http_' + r.status); }
    const j = await r.json();
    if (!j || !j.data) { throw new Error('no_data:' + name + ':' + JSON.stringify((j && j.errors || [])[0] || {}).slice(0, 120)); }
    return j.data;
  };
  const find = (o, test, depth) => {
    if (!o || typeof o !== 'object' || depth > 7) { return null; }
    if (test(o)) { return o; }
    for (const v of Object.values(o)) { const r = find(v, test, depth + 1); if (r) { return r; } }
    return null;
  };
  const capText = (c) => (c && typeof c === 'object') ? (c.text || '') : (typeof c === 'string' ? c : '');
  (async () => {
    try {
      if (!dt) { return fail('signed_out'); }
      let uid = location.pathname.toLowerCase().startsWith('/' + USER.toLowerCase() + '/') ? grab(html, /"profile_id":"(\d+)"/) : '';
      if (!uid) {
        const page = await (await fetch('/' + encodeURIComponent(USER) + '/', {credentials: 'include'})).text();
        uid = grab(page, /"profile_id":"(\d+)"/);
      }
      if (!uid) { return fail('no_user'); }
      const pdata = await gql('PolarisProfilePageContentQuery', {enable_integrity_filters: true, id: uid});
      const u = find(pdata, (o) => 'follower_count' in o, 0) || {};
      S.user = {id: uid, username: u.username || USER, full_name: u.full_name || '', followers: u.follower_count ?? null,
                following: u.following_count ?? null, posts: u.media_count ?? null, bio: u.biography || '',
                category: u.category || '', city: u.city_name || '', url: u.external_url || '',
                business: !!u.is_business, pic: u.hd_profile_pic_url_info && u.hd_profile_pic_url_info.url || u.profile_pic_url || ''};
      let after = null;
      for (let page = 0; page < 4; page++) {
        const data = await gql('PolarisProfilePostsQuery', {data: {count: 12, include_reel_media_seen_timestamp: true,
          include_relationship_info: true, latest_besties_reel_media: true, latest_reel_media: true}, username: S.user.username,
          after: after, before: null, first: 12, last: null});
        const conn = find(data, (o) => Array.isArray(o.edges), 0);
        if (!conn) { break; }
        for (const edge of conn.edges) {
          const n = edge && edge.node; if (!n || !n.code) { continue; }
          const cm = n.clips_metadata || {};
          const music = cm.music_info ? 'music' : (cm.original_sound_info ? 'original' : (cm.audio_type || ''));
          S.posts.push({code: n.code, pk: String(n.pk || ''), type: n.media_type, product: n.product_type || '',
            duration: n.video_duration ?? null, likes: n.like_count ?? null, comments: n.comment_count ?? null,
            views: n.play_count ?? n.ig_play_count ?? n.view_count ?? null, t: n.taken_at || 0,
            caption: capText(n.caption).slice(0, 600), audio: music, has_audio: n.has_audio ?? null,
            location: (n.location && n.location.name) || '', pinned: !!(n.timeline_pinned_user_ids || []).length});
        }
        const videos = S.posts.filter((p) => p.type === 2).length;
        const info = conn.page_info || {};
        if (videos >= 12 || !info.has_next_page || !info.end_cursor) { break; }
        after = info.end_cursor;
        await new Promise((r) => setTimeout(r, 400));
      }
      try {
        const rdata = await gql('PolarisProfileReelsTabContentQuery_connection', {after: null, before: null,
          data: {include_feed_video: true, page_size: 12, target_user_id: uid}, first: 12, last: null,
          showProductTagBadge: true, id: uid}, %REELS_DOC%, {
          __relay_internal__pv__PolarisProductTagIndicatorEnabledrelayprovider: true,
          __relay_internal__pv__PolarisFeaturesViewCountEnabledrelayprovider: true,
          __relay_internal__pv__PolarisShortDramaEnabledrelayprovider: true});
        const conn = find(rdata, (o) => Array.isArray(o.edges), 0);
        for (const edge of (conn && conn.edges) || []) {
          const m = edge && edge.node && (edge.node.media || edge.node); if (!m || !m.code) { continue; }
          S.reels.push({code: m.code, pk: String(m.pk || ''), views: m.play_count ?? m.view_count ?? null,
                        likes: m.like_count ?? null, comments: m.comment_count ?? null,
                        pinned: (m.clips_tab_pinned_user_ids || []).length > 0});
        }
      } catch (e) { S.reelsError = String(e && e.message || e); }
      S.state = 'done'; S.done = true;
    } catch (e) { fail(String(e && e.message || e)); }
  })();
  return 'started';
})()
"""

POLL_JS = "JSON.stringify(window.__cmpQa ? {state: window.__cmpQa.state, done: window.__cmpQa.done, " \
          "error: window.__cmpQa.error, user: window.__cmpQa.done ? window.__cmpQa.user : null, " \
          "posts: window.__cmpQa.done ? window.__cmpQa.posts : [], reels: window.__cmpQa.done ? window.__cmpQa.reels : [], " \
          "reelsError: window.__cmpQa.reelsError || '', needsPosts: !!window.__cmpQa.needsPosts} : null)"


def read_js(username: str) -> str:
    from app.services.creator_feed import REELS_DOC_ID

    return READ_JS.replace("%USER%", json.dumps((username or "").lstrip("@"))).replace("%REELS_DOC%",
                                                                                         json.dumps(REELS_DOC_ID))


def parse_poll(result) -> dict:
    if isinstance(result, str):
        try:
            result = json.loads(result)
        except ValueError:
            return {}
        if isinstance(result, str):
            try:
                result = json.loads(result)
            except ValueError:
                return {}
    return result if isinstance(result, dict) else {}
