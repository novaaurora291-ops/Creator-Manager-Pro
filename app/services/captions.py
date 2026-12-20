"""Caption pipeline for downloaded videos. Qt-free.

v1.49.0: Clipro's 4-step pipeline (``modules/caption_layers.run_pipeline``, read-only clones E: / D:), steps switched
on / off in Settings > Download > Caption > PIPELINE FLOW and run IN ORDER with fallback:

    1 Original   rules on the creator's caption (``caption_rules.layer1_rule_based``)          free, no API
    2 DeepSeek   DeepSeek API rewrites a messy caption (strict format, one retry with the error)  DeepSeek key
      backup     v1.49.1: DeepSeek failed (no key, HTTP error, 402 no balance, timeout) -> the same rewrite through
                 the External API key (``call_external``: OpenRouter for "sk-or-" keys, else DeepSeek's endpoint then
                 OpenRouter; or an OpenAI-compatible ``captions/external_base_url``) before Gemini
    3 Gemini     Gemini web watches the downloaded video (``app.services.gemini_caption``)     Gemini login
    4 Local AI   offline vision model on the GPU (``app.services.local_ai``)                   installed model
    fallback     the original caption, cleaned (CMP keeps v1.44's fallback; Clipro used the Video ID)

Like Clipro: a clean caption is finished by step 1 alone; an empty / emoji-only / call-to-action caption skips
DeepSeek and goes straight to Gemini; DeepSeek "UNCLEAR" or an invalid answer goes on to Gemini; a Gemini answer in
the wrong format is re-written by DeepSeek (text only) before giving up; every answer passes the strict
``Title emoji | #a #b #c`` check (``caption_rules.fit_model_answer``). The result is saved by the download job as
``<video>.txt`` next to the file and in the database (``videos.caption_text``).

Keys are sent only in request headers and never appear in errors, notes or logs.
"""

from __future__ import annotations

import json
import logging
import os
import re
import urllib.error
import urllib.request
from dataclasses import dataclass

from app.services import caption_rules as rules

_LOG = logging.getLogger("cmp.captions")
AI_TIMEOUT = 45
MAX_FALLBACK = 2200          # Facebook / Instagram caption limits are far above this; keeps sidecars sane
_GENERIC_TITLES = {"facebook", "instagram", "tiktok", "youtube", "video", "reel", "reels", "watch"}
_URL = re.compile(r"https?://\S+|www\.\S+", re.I)


@dataclass(frozen=True)
class CaptionResult:
    text: str
    source: str              # "rules" | "ai" | "original" | "none"
    original: str = ""
    note: str = ""           # why the AI was skipped / failed (short, no secrets)
    layer: str = ""          # v1.49.0: "original" | "deepseek" | "external" (v1.49.1) | "gemini" | "local_ai" | ""
    route: str = ""          # v1.49.0: steps that ran, e.g. "1>2>3"; v1.49.1: "2b" = the External API backup


# ---------------------------------------------------------------- original caption from metadata
def _real(text, video_id: str = "") -> str:
    text = str(text or "").strip()
    if not text or text.lower() in _GENERIC_TITLES or (video_id and text == video_id):
        return ""
    if re.fullmatch(r"(video|reel) by \S+", text, re.I):
        return ""
    return text


def original_caption(info: dict | None, platform: str = "") -> str:
    """The creator's own caption from yt-dlp metadata: the description (Instagram / TikTok / Facebook), for YouTube
    the title plus the description's hashtags. '' when the platform gave none."""
    info = info or {}
    video_id = str(info.get("id") or "")
    description = _real(info.get("description"), video_id)
    title = _real(info.get("title") or info.get("fulltitle"), video_id)
    if platform == "youtube":
        tags = rules.extract_hashtags(description) if description else []
        return (title + ("\n" + " ".join(tags[:8]) if tags else "")).strip() or description
    return description or title


def clean_original(raw: str, limit: int = MAX_FALLBACK) -> str:
    """The original caption with links, @mentions-only / call-to-action / contact / address lines removed and the
    whitespace tidied (Clipro's line rules). Never empty when ``raw`` had words."""
    text = rules.normalize(raw or "").strip()
    if not text:
        return ""
    kept = []
    for line in text.split("\n"):
        line = line.strip()
        if not line:
            continue
        why = rules.classify_line(line)
        if why in ("CTA/promo", "sawal/booking/contact", "address", "@mentions/credits", "label"):
            continue
        line = re.sub(r"\s{2,}", " ", _URL.sub("", line)).strip()
        if line:
            kept.append(line)
    result = "\n".join(kept).strip() or re.sub(r"\s{2,}", " ", _URL.sub("", text)).strip()
    if len(result) > limit:
        result = result[:limit].rsplit(" ", 1)[0].rstrip() + "…"
    return result


# ---------------------------------------------------------------- AI providers
class CaptionAIError(Exception):
    pass


def _post(url: str, body: dict, headers: dict) -> dict:
    data = json.dumps(body).encode("utf-8")
    request = urllib.request.Request(url, data=data, method="POST",
                                     headers={"Content-Type": "application/json", **headers})
    try:
        with urllib.request.urlopen(request, timeout=AI_TIMEOUT) as response:  # noqa: S310 - https API
            return json.loads(response.read().decode("utf-8") or "{}")
    except urllib.error.HTTPError as error:
        reason = {400: "bad request", 401: "invalid API key", 402: "insufficient balance", 403: "API key not allowed",
                  404: "model not found", 429: "rate limit"}.get(error.code, "server error")
        raise CaptionAIError(f"HTTP {error.code} ({reason})") from None
    except (urllib.error.URLError, TimeoutError, OSError) as error:
        raise CaptionAIError(f"network error ({getattr(error, 'reason', error)})") from None
    except ValueError:
        raise CaptionAIError("the API answered with invalid JSON") from None


def call_ai(settings, system: str, user: str) -> str:
    """One chat request to the configured provider; returns the model's text. Raises CaptionAIError."""
    key = settings.api_key.strip()
    if not key:
        raise CaptionAIError("no API key")
    base = settings.effective_base_url
    model = settings.effective_model
    if settings.provider == "Gemini":
        payload = _post(f"{base}/models/{model}:generateContent",
                        {"systemInstruction": {"parts": [{"text": system}]},
                         "contents": [{"role": "user", "parts": [{"text": user}]}],
                         "generationConfig": {"temperature": 0.6, "maxOutputTokens": 400}},
                        {"x-goog-api-key": key})
        try:
            parts = payload["candidates"][0]["content"]["parts"]
            return "".join(str(part.get("text") or "") for part in parts).strip()
        except (KeyError, IndexError, TypeError):
            raise CaptionAIError("the model returned no text") from None
    body = {"model": model, "temperature": 0.6, "max_tokens": 200, "stream": False,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]}
    if settings.provider == "DeepSeek":
        body["thinking"] = {"type": "disabled"}   # Clipro: thinking off = fast and cheap for one line
    url = base if base.endswith("/chat/completions") else f"{base}/chat/completions"
    payload = _post(url, body, {"Authorization": f"Bearer {key}"})
    try:
        return str(payload["choices"][0]["message"].get("content") or "").strip()
    except (KeyError, IndexError, TypeError):
        raise CaptionAIError("the model returned no text") from None


# ---------------------------------------------------------------- v1.49.0 steps
DEEPSEEK_URL = "https://api.deepseek.com/chat/completions"
GEMINI_WEB_PROMPT = """Watch this video carefully (visuals, on-screen text and speech) and write ONE social media
caption line for it, in exactly this format:
Catchy Title EMOJI EMOJI | {tag_format}

Rules:
- Title: short and catchy (about 3-9 words), what actually happens in the video. Do not invent facts.
- No questions, no follow/like/subscribe/comment, no "link in bio", no prices, no @mentions, no hashtags in the title.
- 1 or 2 emojis (required) right after the title, then " | ", then EXACTLY {n_tags} relevant hashtag(s) (topic first; never generic tags like #fyp #foryou #viral #trending #reels #explore).
- Language of title and hashtags: {lang}
- Whole line max {limit} characters. If too long, shorten the title, never drop hashtags."""
REPAIR_NOTE = ("The text above is a short description of the VIDEO written by another AI that watched it "
               "(it may lack emojis or '#'). Use only what it says (do not invent). Write the caption line in the "
               "same language as that description. Never answer UNCLEAR here.")


def call_deepseek(settings, system: str, user: str) -> str:
    """One DeepSeek chat request with the Caption card's DeepSeek key + model. Raises CaptionAIError."""
    key = (getattr(settings, "effective_deepseek_key", "") or "").strip()
    if not key:
        raise CaptionAIError("no API key")
    body = {"model": getattr(settings, "deepseek_model", "") or "deepseek-flash", "temperature": 0.6,
            "max_tokens": 200, "stream": False, "thinking": {"type": "disabled"},
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]}
    payload = _post(DEEPSEEK_URL, body, {"Authorization": f"Bearer {key}"})
    try:
        return str(payload["choices"][0]["message"].get("content") or "").strip()
    except (KeyError, IndexError, TypeError):
        raise CaptionAIError("the model returned no text") from None


# ---------------------------------------------------------------- v1.49.1 External API = backup for DeepSeek
OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"
OPENROUTER_MODEL = "deepseek/deepseek-chat"
EXTERNAL_LABEL = "External API"


def _chat(url: str, key: str, model: str, system: str, user: str, deepseek: bool = False) -> str:
    body = {"model": model, "temperature": 0.6, "max_tokens": 200, "stream": False,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]}
    if deepseek:
        body["thinking"] = {"type": "disabled"}
    payload = _post(url, body, {"Authorization": f"Bearer {key}"})
    try:
        return str(payload["choices"][0]["message"].get("content") or "").strip()
    except (KeyError, IndexError, TypeError):
        raise CaptionAIError("the model returned no text") from None


def external_ready(settings) -> bool:
    return bool((getattr(settings, "external_key", "") or "").strip())


def call_external(settings, system: str, user: str, used: list | None = None) -> str:
    """One chat request with the Caption card's External API key (Clipro "Random API" row; CMP's Test reads it as a
    DeepSeek or OpenRouter key). ``captions/external_base_url`` set -> that OpenAI-compatible endpoint (model
    ``captions/external_model``); key "sk-or-..." -> OpenRouter; else DeepSeek's endpoint first, then OpenRouter on
    401/403 (same order as ``api_balance.fetch_balance(..., "auto")``). The provider that answered is appended to
    ``used``. Raises CaptionAIError (never with the key in it)."""
    key = (getattr(settings, "external_key", "") or "").strip()
    if not key:
        raise CaptionAIError("no API key")
    used = used if used is not None else []
    base = (getattr(settings, "external_base_url", "") or "").strip().rstrip("/")
    model = (getattr(settings, "external_model", "") or "").strip()
    if base:
        url = base if base.endswith("/chat/completions") else f"{base}/chat/completions"
        text = _chat(url, key, model or OPENROUTER_MODEL.split("/")[-1], system, user)
        used.append("OpenAI-compatible")
        return text
    if not key.startswith("sk-or-"):
        try:
            text = _chat(DEEPSEEK_URL, key, getattr(settings, "deepseek_model", "") or "deepseek-flash", system, user,
                         deepseek=True)
            used.append("DeepSeek")
            return text
        except CaptionAIError as error:
            if not str(error).startswith(("HTTP 401", "HTTP 403")):
                raise
    text = _chat(OPENROUTER_URL, key, model or OPENROUTER_MODEL, system, user)
    used.append("OpenRouter")
    return text


def lang_mismatch(title: str, caption: str) -> str:
    """Clipro: the title's language differs from the caption's (both clearly known) -> reason, else ''."""
    if rules.FORCE_LANG:
        return ""
    want, got = rules.detect_language(caption), rules.detect_language(title)
    if rules.main_script(title) and rules.main_script(caption) and rules.main_script(title) != rules.main_script(caption):
        return f"script changed ({rules.main_script(caption)} -> {rules.main_script(title)})"
    concrete = set(rules._WORDS) - {"Roman Urdu/Hindi (Latin letters)"}
    if want in concrete and got in concrete and want != got and len(title.split()) >= 3:
        words = re.findall(r"(?<![0-9])[a-zà-ÿçğışöüß']+", rules.strip_emojis(title).lower())
        if sum(1 for w in words if w in rules._WORDS[got]) >= 2 and sum(1 for w in words if w in rules._WORDS[want]) == 0:
            return f"wrong language ({want} expected, got {got})"
    return ""


def strip_cta_question(title: str) -> str:
    text = rules.INLINE_CTA_RE.sub(" ", title)
    parts = [p for p in re.split(r"(?<=[.!?¿？])\s+", text) if p.strip()]
    keep = [p for p in parts if not (rules._is_question(p) or rules.JUNK_RE.search(p))]
    text = " ".join(keep) if keep else re.sub(r"[¿?？]", "", text)
    return re.sub(r"\s{2,}", " ", text).strip()


def _deepseek_step(raw: str, settings, limit: int, ai) -> tuple[str, str]:
    """Clipro layer 2: (caption, '') or ('', why) with why = 'UNCLEAR' / invalid reason. Raises CaptionAIError."""
    system, user = rules.build_prompt(raw, limit, getattr(settings, "prompt", ""))
    answer = ai(settings, system, user)
    if rules.is_unclear(answer):
        return "", "UNCLEAR"
    caption, why = rules.fit_model_answer(answer, raw, limit, allow_cut=False)
    if caption and lang_mismatch(rules.split_caption(caption)[0], raw):
        caption, why = "", lang_mismatch(rules.split_caption(caption)[0], raw)
    if caption:
        return caption, ""
    lang = rules.FORCE_LANG or rules.detect_language(raw)          # one retry, telling the model its mistake
    fix = (f"\n\nYour previous answer was: {answer}\nIt is wrong: {why}. Rules: a meaningful statement title (no "
           f"question, no call to action), 1-2 emojis, ' | ', EXACTLY {rules.N_TAGS} relevant hashtag(s), max {limit} "
           "characters (shorten the title, never drop hashtags). No generic hashtags (#fyp #viral #trending #foryou "
           f"#reels). Language: {lang}. Same format.")
    answer = ai(settings, system, user + fix)
    if rules.is_unclear(answer):
        return "", "UNCLEAR"
    caption, why2 = rules.fit_model_answer(answer, raw, limit)
    if caption and lang_mismatch(rules.split_caption(caption)[0], raw):
        caption, why2 = "", lang_mismatch(rules.split_caption(caption)[0], raw)
    if not caption:          # last try: the tool removes the call to action / question itself
        title, emojis, tags, _followed = rules.parse_model_line(answer)
        caption, _why = rules.fit_model_answer(f"{strip_cta_question(title)} {''.join(emojis)} | {' '.join(tags)}",
                                               raw, limit)
    return (caption, "") if caption else ("", why2 or why)


def gemini_prompt(limit: int, extra: str = "") -> str:
    prompt = GEMINI_WEB_PROMPT.format(limit=limit, n_tags=rules.N_TAGS, tag_format=rules._tag_format(rules.N_TAGS),
                                      lang="the main language spoken or written in the video (English if there is none)")
    extra = (extra or "").strip()
    if extra:
        prompt += "\n- Extra user instructions (the rules above still win): " + extra
    return prompt


def _repair_with_deepseek(raw_answer: str, raw: str, settings, limit: int, ai, external=None) -> str:
    """Clipro repair_gemini_with_deepseek: Gemini understood the video but the format is wrong. v1.49.1: ``ai`` /
    ``external`` are the callers to try in order (None = not available); the External API is the backup."""
    callers = [c for c in (ai, external) if c is not None]
    if not (getattr(settings, "deepseek_on", False) and callers):
        return ""
    if not raw_answer or rules.is_service_error(raw_answer) or not rules.has_letters(raw_answer):
        return ""
    source = rules.strip_markers(raw_answer)
    tags = rules.pick_tags(rules.extract_hashtags(raw or ""))
    if tags:
        source += "\n" + " ".join(tags)
    system, user = rules.build_prompt(source, limit, getattr(settings, "prompt", ""))
    answer = ""
    for call in callers:
        try:
            answer = call(settings, system, user + "\n\n" + REPAIR_NOTE)
            break
        except Exception:  # noqa: BLE001 - try the backup, else give up the repair
            answer = ""
    if not answer:
        return ""
    if rules.is_unclear(answer):
        return ""
    caption, _why = rules.fit_model_answer(answer, source, limit)
    return caption


SAFE_EMOJI = "\u2728"        # ✨ - neutral, never a call-to-action emoji


def with_safe_emoji(answer: str, raw: str, limit: int) -> str:
    """v1.56.1 a model line that is right except for the emoji -> the same line with one neutral emoji after the
    title ('' when it still does not pass the strict format, e.g. no title / too few hashtags)."""
    if not answer or rules.is_service_error(answer):
        return ""
    title, emojis, tags, _followed = rules.parse_model_line(rules.strip_markers(answer))
    if not title or emojis:
        return ""
    caption, _why = rules.fit_model_answer(f"{title} {SAFE_EMOJI} | {' '.join(tags)}", raw, limit)
    return caption


def _local_prompt(raw: str) -> str:
    from app.services.local_ai import LOCAL_PROMPT

    plain = rules.strip_tags(raw or "")
    lang = ("Write it in the language of this text (language only, not its content): " + plain[:200]
            if rules.has_letters(plain) else "Write it in English")
    return LOCAL_PROMPT.format(n=rules.N_TAGS, lang=lang)


# ---------------------------------------------------------------- pipeline
def _setting(settings, name: str, default):
    return getattr(settings, name, default) if settings is not None else default


def make_caption(raw: str, settings, ai=None, video: str = "", cancel=None, gemini=None, local=None,
                 log=None, external=None) -> CaptionResult:
    """Original caption (+ the downloaded ``video``) -> final caption. Never raises.

    ``ai(settings, system, user) -> str`` replaces the DeepSeek call, ``gemini(video, prompt, settings, cancel) ->
    str`` the Gemini web step, ``local(video, prompt, settings, cancel) -> str`` the Local AI step and
    ``external(settings, system, user) -> str`` the External API backup of step 2 (tests)."""
    raw = (raw or "").strip()
    has_video = bool(video) and os.path.isfile(video)
    limit = int(_setting(settings, "limit", rules_limit()) or rules_limit())
    enabled = bool(_setting(settings, "enabled", False))
    stopped = (lambda: bool(cancel())) if callable(cancel) else (lambda: False)
    notes: list[str] = []
    route: list[str] = []

    def done(text, source, layer, by=""):
        # v1.49.1: the note records which provider made the caption (+ why an earlier one failed); never a key
        note = " · ".join(([f"caption by {by}"] if by else []) + notes)
        if by:
            _LOG.info("caption by %s (route %s)", by, ">".join(route))
        return CaptionResult(text, source, raw, note, layer, ">".join(route))

    ds_caller = ai or (call_deepseek if getattr(settings, "effective_deepseek_key", "") else None)
    ext_used: list[str] = []
    ext_caller = external or ((lambda s, system, user: call_external(s, system, user, ext_used))
                              if external_ready(settings) else None)

    def ext_name() -> str:
        return f"{EXTERNAL_LABEL} ({ext_used[-1]})" if ext_used else EXTERNAL_LABEL

    if not raw and not (enabled and has_video):
        return CaptionResult("", "none", "", "the platform gave no caption")
    # ---- 1 Original (rules)
    status = "next" if raw else "empty"
    if raw and _setting(settings, "original_on", True):
        route.append("1")
        try:
            layer1 = rules.layer1_rule_based(raw, limit)
        except Exception:  # noqa: BLE001 - a rule bug must not lose the caption
            layer1 = rules.Layer1Result("next", reason="rules failed")
        if layer1.ok:
            return done(layer1.caption, "rules", "original")
        status = layer1.status
    if not enabled:
        return CaptionResult(clean_original(raw), "original" if raw else "none", raw, "AI captions are off", "",
                             ">".join(route))
    # ---- 2 DeepSeek
    go_gemini = status != "next"
    if status == "next":
        if not _setting(settings, "deepseek_on", True):
            notes.append("DeepSeek off")
        else:
            failed = False                      # v1.49.1: no key / error / 402 / timeout -> External API backup
            if ds_caller is None:
                notes.append("DeepSeek: no API key")
                failed = True
            else:
                route.append("2")
                try:
                    caption, why = _deepseek_step(raw, settings, limit, ds_caller)
                    if caption:
                        return done(caption, "ai", "deepseek", "DeepSeek")
                    notes.append("DeepSeek: caption unclear" if why == "UNCLEAR"
                                 else f"DeepSeek answer not usable ({why})")
                except CaptionAIError as error:
                    notes.append(f"DeepSeek failed: {error}")
                    failed = True
                except Exception as error:  # noqa: BLE001
                    notes.append(f"DeepSeek failed: {type(error).__name__}")
                    failed = True
            if failed and ext_caller is not None and not stopped():
                route.append("2b")
                try:
                    caption, why = _deepseek_step(raw, settings, limit, ext_caller)
                    if caption:
                        return done(caption, "ai", "external", ext_name())
                    notes.append(f"{EXTERNAL_LABEL}: caption unclear" if why == "UNCLEAR"
                                 else f"{EXTERNAL_LABEL} answer not usable ({why})")
                except CaptionAIError as error:
                    notes.append(f"{EXTERNAL_LABEL} failed: {error}")
                except Exception as error:  # noqa: BLE001
                    notes.append(f"{EXTERNAL_LABEL} failed: {type(error).__name__}")
        go_gemini = True
    # ---- 3 Gemini (web, watches the video)
    if go_gemini and not stopped():
        if not _setting(settings, "gemini_on", True):
            notes.append("Gemini off")
        elif not has_video:
            notes.append("Gemini: no video file")
        else:
            route.append("3")
            tries = 1 + max(0, int(_setting(settings, "gemini_retries", 1)))
            prompt = gemini_prompt(limit, _setting(settings, "prompt", ""))
            for attempt in range(tries):
                if stopped():
                    break
                try:
                    answer = (gemini or _gemini_default)(video, prompt, settings, stopped, log)
                except Exception as error:  # noqa: BLE001
                    kind = type(error).__name__
                    if kind == "LoginRequired":
                        notes.append("Gemini: not logged in")
                        break
                    if kind == "Cancelled":
                        break
                    if attempt == tries - 1:
                        notes.append(f"Gemini failed: {str(error)[:80] or kind}")
                    continue
                caption, why = rules.fit_model_answer(answer, raw, limit)
                if caption:
                    return done(caption, "ai", "gemini", "Gemini")
                fixed = _repair_with_deepseek(answer, raw, settings, limit, ds_caller, ext_caller)
                if fixed:
                    return done(fixed, "ai", "gemini", "Gemini (format fixed by DeepSeek / External API)")
                if attempt == tries - 1:
                    notes.append(f"Gemini answer not usable ({why[:60]})")
    # ---- 4 Local AI (offline)
    if not stopped() and _setting(settings, "local_ai_on", False):
        if not has_video:
            notes.append("Local AI: no video file")
        else:
            route.append("4")
            prompt = _local_prompt(raw)
            extra = (_setting(settings, "prompt", "") or "").strip()
            if extra:
                prompt += "\n" + extra
            for attempt in range(2):
                try:
                    answer = (local or _local_default)(video, prompt, settings, stopped)
                except Exception as error:  # noqa: BLE001
                    notes.append(f"Local AI: {str(error)[:80] or type(error).__name__}")
                    break
                finally:
                    warning = _local_warning()
                    if warning and warning not in notes:
                        notes.append(warning)     # v1.56.1 VRAM-busy warning (non-blocking)
                caption, why = rules.fit_model_answer(answer, raw, limit)
                if caption:
                    return done(caption, "ai", "local_ai", "Local AI")
                # v1.56.1 (RTX 4060 test): a good Local AI caption was dropped only because it had no emoji. Repair
                # it like the Gemini step (DeepSeek / External API), else add one safe emoji when that is all it lacks.
                # v1.58.0 Settings > Local AI "Repair missing emoji with DeepSeek" (default on) switches this off
                fixed = _repair_with_deepseek(answer, raw, settings, limit, ds_caller, ext_caller) \
                    if _setting(settings, "local_ai_repair", True) else ""
                if fixed:
                    return done(fixed, "ai", "local_ai", "Local AI (format fixed by DeepSeek / External API)")
                if why == "no emoji" or "no emoji" in str(why):
                    fixed = with_safe_emoji(answer, raw, limit)
                    if fixed:
                        return done(fixed, "ai", "local_ai", "Local AI (emoji added)")
                if attempt == 1:
                    notes.append(f"Local AI answer not usable ({why[:60]})")
    note = " · ".join(notes) or "no step made a valid caption"
    if not raw:
        return CaptionResult("", "none", "", "the platform gave no caption · " + note, "", ">".join(route))
    return CaptionResult(clean_original(raw), "original", raw, note, "", ">".join(route))


def _gemini_default(video: str, prompt: str, settings, cancel, log=None) -> str:
    from app.services import gemini_caption

    result = gemini_caption.caption_video(video, prompt, int(_setting(settings, "gemini_quality", 480)),
                                          int(_setting(settings, "gemini_wait", 3)), cancel=cancel, log=log)
    return result["caption"]


def _local_default(video: str, prompt: str, settings, cancel) -> str:
    from app.services import local_ai

    return local_ai.caption_raw(_setting(settings, "local_ai_dir", ""), video, prompt, cancel)["raw"]


def _local_warning() -> str:
    try:
        from app.services import local_ai

        return local_ai.take_warning()
    except Exception:  # noqa: BLE001
        return ""


def rules_limit() -> int:
    return 100
