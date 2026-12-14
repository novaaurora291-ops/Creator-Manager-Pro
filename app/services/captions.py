"""Caption pipeline for downloaded videos (v1.44.0), ported from Clipro's caption workflow. Qt-free.

    original caption (video metadata)  ->  Layer 1 rules (``caption_rules.layer1_rule_based``)
                                         ->  Layer 2 AI rewrite (Gemini / DeepSeek / any OpenAI-compatible API)
                                         ->  fallback: the original caption, cleaned (no key, AI off or AI failed)

Like Clipro, a clean caption is finished by the rules alone (no API call, no cost); the AI only rewrites captions
the rules could not turn into ``Title emoji | #tag1 #tag2 #tag3``. The result is saved by the download job as
``<video>.txt`` next to the file and in the database (``videos.caption_text``).

The API key is sent only in the request header and never appears in errors or logs.
"""

from __future__ import annotations

import json
import re
import urllib.error
import urllib.request
from dataclasses import dataclass

from app.services import caption_rules as rules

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


# ---------------------------------------------------------------- pipeline
def make_caption(raw: str, settings, ai=None) -> CaptionResult:
    """Original caption -> final caption. ``ai(settings, system, user) -> str`` overrides the HTTP call (tests).
    Never raises."""
    raw = (raw or "").strip()
    if not raw:
        return CaptionResult("", "none", "", "the platform gave no caption")
    limit = int(getattr(settings, "limit", rules_limit()) or rules_limit())
    try:
        layer1 = rules.layer1_rule_based(raw, limit)
    except Exception:  # noqa: BLE001 - a rule bug must not lose the caption
        layer1 = rules.Layer1Result("next", reason="rules failed")
    if layer1.ok:
        return CaptionResult(layer1.caption, "rules", raw)
    note = ""
    if getattr(settings, "ai_ready", False):
        try:
            system, user = rules.build_prompt(raw, limit, getattr(settings, "prompt", ""))
            answer = (ai or call_ai)(settings, system, user)
            if rules.is_unclear(answer):
                note = "AI: caption unclear"
            else:
                caption, why = rules.fit_model_answer(answer, raw, limit)
                if caption:
                    return CaptionResult(caption, "ai", raw)
                note = f"AI answer not usable ({why or 'format'})"
        except CaptionAIError as error:
            note = f"AI failed: {error}"
        except Exception as error:  # noqa: BLE001
            note = f"AI failed: {type(error).__name__}"
    elif getattr(settings, "enabled", False):
        note = "no API key - original caption used"
    else:
        note = "AI captions are off"
    return CaptionResult(clean_original(raw), "original", raw, note)


def rules_limit() -> int:
    return 100
