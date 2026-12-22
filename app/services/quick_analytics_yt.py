"""v1.64.0 Quick Creator Analytics - YouTube reader (runs INSIDE the YouTube channel page of the in-app browser).

Probed live 2026-12-22 (@MKBHD): everything comes from YouTube's own web API on the same origin, with the page's own
``ytcfg`` (no API key of ours, no login needed):

* channel page HTML -> ``ytInitialData`` -> channel id + the header's browse continuations; one of them answers the
  About panel (``aboutChannelViewModel``: subscribers, total views, country, description, video count);
* ``/youtubei/v1/browse`` Videos tab (``EgZ2aWRlb3PyBgQKAjoA``) and, when that is empty, Shorts tab -> newest ids;
* each of the newest 12: its watch page -> ``ytInitialPlayerResponse`` (length, views, publish date, keywords,
  caption tracks: an automatic ``asr`` track = speech) + ``ytInitialData`` (likes, comment count, title).

Returns the same raw shape as the Instagram reader so ``quick_analytics.compute`` handles both.
"""

import json

READ_JS = r"""
(() => {
  const S = window.__cmpQa = {state: 'running', error: '', done: false, user: null, posts: [], reels: []};
  const BASE = %BASE%;
  const fail = (code) => { S.state = 'error'; S.error = code; S.done = true; };
  const num = (t) => { if (t == null) { return null; } const m = String(t).replace(/,/g, '').match(/([\d.]+)\s*([KMB])?/i);
    if (!m) { return null; } const f = {K: 1e3, M: 1e6, B: 1e9}[(m[2] || '').toUpperCase()] || 1; return Math.round(parseFloat(m[1]) * f); };
  const cfg = (k) => { try { return window.ytcfg.get(k); } catch (e) { return null; } };
  const json = (html, name) => { const m = html.match(new RegExp('(?:var |window\\["?)' + name + '"?\\]?\\s*=\\s*(\\{.*?\\});\\s*(?:var |</script>|if \\()', 's'));
    try { return m ? JSON.parse(m[1]) : null; } catch (e) { return null; } };
  (async () => {
    try {
      const ctx = cfg('INNERTUBE_CONTEXT');
      if (!ctx) { return fail('no_ytcfg'); }
      const post = async (ep, body) => { const r = await fetch('/youtubei/v1/' + ep + '?prettyPrint=false', {method: 'POST',
        credentials: 'include', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(Object.assign({context: ctx}, body))});
        if (r.status === 429) { throw new Error('rate_limited'); } if (!r.ok) { throw new Error('http_' + r.status); } return r.json(); };
      const page = await (await fetch(BASE, {credentials: 'include'})).text();
      const init = json(page, 'ytInitialData') || {};
      const s = JSON.stringify(init);
      const cid = (s.match(/"externalId":"(UC[\w-]+)"/) || s.match(/"browseId":"(UC[\w-]+)"/) || [])[1];
      if (!cid) { return fail('no_channel'); }
      const meta = (init.metadata || {}).channelMetadataRenderer || {};
      let about = null;
      const toks = [...s.matchAll(/"continuationCommand":\{"token":"([^"]+)","request":"CONTINUATION_REQUEST_TYPE_BROWSE"/g)].map((x) => x[1]);
      for (const t of toks.slice(0, 6)) {
        const j = JSON.stringify(await post('browse', {continuation: t}));
        const i = j.indexOf('"aboutChannelViewModel":');
        if (i >= 0) { const t2 = j.slice(i, i + 6000); const g = (k) => (t2.match(new RegExp('"' + k + '":"((?:[^"\\\\]|\\\\.)*)"')) || [])[1];
          about = {country: g('country'), subscriberCountText: g('subscriberCountText'), viewCountText: g('viewCountText'),
                   videoCountText: g('videoCountText'), description: (() => { try { return JSON.parse('"' + (g('description') || '') + '"'); } catch (e) { return meta.description || ''; } })()};
          break; }
      }
      const subsText = (about && about.subscriberCountText) || (s.match(/"([\d.,]+[KMB]?) subscribers"/) || [])[1] || '';
      S.user = {id: cid, username: (meta.vanityChannelUrl || BASE).split('/').pop().replace(/^@/, ''), full_name: meta.title || '',
        followers: num(subsText), posts: num(about && about.videoCountText), bio: (about && about.description) || meta.description || '',
        category: '', city: '', country: (about && about.country) || '', total_views: num(about && about.viewCountText),
        url: '', pic: ((meta.avatar || {}).thumbnails || []).slice(-1).map((x) => x.url)[0] || '', keywords: meta.keywords || ''};
      let ids = [];
      for (const params of ['EgZ2aWRlb3PyBgQKAjoA', 'EgZzaG9ydHPyBgUKA5oBAA%3D%3D']) {
        const j = JSON.stringify(await post('browse', {browseId: cid, params: params}));
        const found = [...new Set([...j.matchAll(/"(?:videoId|contentId)":"([\w-]{11})"/g)].map((x) => x[1]))];
        if (found.length) { ids = found.slice(0, 12); S.kind = params.startsWith('EgZ2') ? 'video' : 'short'; break; }
      }
      const one = async (id) => {
        const html = await (await fetch('/watch?v=' + id, {credentials: 'include'})).text();
        const pr = json(html, 'ytInitialPlayerResponse') || {}; const di = JSON.stringify(json(html, 'ytInitialData') || {});
        const vd = pr.videoDetails || {}; const mf = (pr.microformat || {}).playerMicroformatRenderer || {};
        const tracks = ((pr.captions || {}).playerCaptionsTracklistRenderer || {}).captionTracks || [];
        const asr = tracks.find((c) => c.kind === 'asr');
        const date = String(mf.publishDate || mf.uploadDate || '').match(/\d{4}-\d\d-\d\d/);
        S.posts.push({code: id, type: 2, product: S.kind, duration: num(vd.lengthSeconds), views: num(vd.viewCount),
          likes: num((di.match(/"likeCountIfIndifferentNumber":"(\d+)"/) || di.match(/like this video along with ([\d,]+) other/) || [])[1]),
          comments: num((di.match(/"commentCount":\{"simpleText":"([^"]+)"/) || di.match(/"contextualInfo":\{"runs":\[\{"text":"([^"]+)"/) || [])[1]),
          t: date ? Math.round(Date.parse(date[0] + 'T12:00:00Z') / 1000) : 0,
          caption: ((vd.title || '') + '\n' + (vd.shortDescription || '')).slice(0, 600) + ' ' + (vd.keywords || []).slice(0, 12).map((k) => '#' + String(k).replace(/\s+/g, '')).join(' '),
          audio: tracks.length ? (asr ? 'original' : 'music') : '', lang: asr ? asr.languageCode : (tracks[0] && tracks[0].languageCode) || '',
          location: '', pinned: false});
      };
      for (let i = 0; i < ids.length; i += 4) {
        await Promise.all(ids.slice(i, i + 4).map((id) => one(id).catch(() => null)));
      }
      S.posts.sort((a, b) => b.t - a.t);
      S.state = 'done'; S.done = true;
    } catch (e) { fail(String(e && e.message || e)); }
  })();
  return 'started';
})()
"""


def read_js(base: str) -> str:
    return READ_JS.replace("%BASE%", json.dumps(base))
