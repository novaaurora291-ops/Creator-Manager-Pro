"""Gemini analysis of a creator profile: main niche, sub-niches, audio type, content language, country.

Input is real fetched data only: bio + captions of up to 5 recent reels/videos. Gemini only sees text, so
audio type is an inference from captions (e.g. "voiceover", talking tutorials) and is always shown as
"AI suggested" for the user to confirm. Country stays "Unknown" unless the text gives explicit evidence.
"""

import json
import re
import urllib.error
import urllib.request
from dataclasses import dataclass, field

from app import gemini_config
from app.data.sample_data import (
    AUDIO_NON_VOICE_OVER,
    AUDIO_VOICE_OVER,
    COUNTRY_UNKNOWN,
    CREATOR_LANGUAGES,
    CREATOR_NICHES,
    HAIR_NICHES,
)

GENERATE_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"


class AnalysisError(RuntimeError):
    pass


@dataclass
class CreatorAnalysis:
    main_niche: str = ""
    sub_niches: list[str] = field(default_factory=list)
    audio_types: list[str] = field(default_factory=list)
    language: str = ""
    country: str = COUNTRY_UNKNOWN
    country_evidence: str = ""
    confidence: str = ""
    reels_analyzed: int = 0
    model: str = ""

    def to_dict(self) -> dict:
        return dict(self.__dict__)


def build_prompt(bio: str, captions: list[str], username: str = "", audio_hints: list[str] | None = None) -> str:
    niche_lines = "\n".join(f"- {niche}: {', '.join(subs)}" for niche, subs in HAIR_NICHES.items())
    other = [niche for niche in CREATOR_NICHES if niche not in HAIR_NICHES]
    hints = list(audio_hints or [])
    lines = []
    for index, caption in enumerate(captions, 1):
        hint = hints[index - 1] if index - 1 < len(hints) and hints[index - 1] else ""
        lines.append(f"{index}. {caption.strip()[:600] or '(no caption)'}" + (f"\n   [Instagram audio label: {hint}]" if hint else ""))
    caption_lines = "\n".join(lines) or "(no captions available)"
    return f"""You classify short-form video creators for a creator-management app.
Use ONLY the profile text below. Do not invent facts.

Creator: @{username}
Bio:
{bio.strip() or "(empty)"}

Captions of up to 5 recent reels:
{caption_lines}

Allowed main niches with their sub-niches:
{niche_lines}
Other allowed main niches (no sub-niches): {", ".join(other)}

Allowed audio types: "{AUDIO_VOICE_OVER}" (creator talks / narrates / tutorial voice-over) and
"{AUDIO_NON_VOICE_OVER}" (music / aesthetic, no talking). You cannot hear audio. Use the Instagram audio
labels when given: a licensed music track means no voice-over on that reel; the creator's original sound
often means talking/narration but can also be ambient clipper sounds, so combine it with the caption
wording. Choose both when the reels are mixed or it is unclear.

Allowed content languages: {", ".join(CREATOR_LANGUAGES)} (the language the captions/bio are written in).

Country: give a country ONLY if the bio or captions state it explicitly (a city or country name, a flag
emoji clearly about the creator's location, or a local phone code). Otherwise use "{COUNTRY_UNKNOWN}".
Put the exact words you relied on in country_evidence (empty when Unknown).

Return JSON with keys: main_niche (one allowed main niche), sub_niches (list, only sub-niches of that main
niche, may be empty), audio_types (list of allowed audio types), language, country, country_evidence,
confidence ("high", "medium" or "low")."""


def extract_json(text: str) -> str:
    """The JSON object inside a chat answer (handles ```json fences and surrounding prose)."""
    text = (text or "").strip()
    fenced = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.DOTALL)
    if fenced:
        return fenced.group(1)
    start, end = text.find("{"), text.rfind("}")
    return text[start : end + 1] if start != -1 and end > start else text


def parse_analysis(text: str) -> CreatorAnalysis:
    try:
        data = json.loads(extract_json(text))
    except (ValueError, TypeError) as error:
        raise AnalysisError("Gemini returned an unreadable answer.") from error
    if not isinstance(data, dict):
        raise AnalysisError("Gemini returned an unexpected answer.")
    main = str(data.get("main_niche") or "").strip()
    main = next((niche for niche in CREATOR_NICHES if niche.lower() == main.lower()), "")
    allowed_subs = HAIR_NICHES.get(main, [])
    subs = [sub for sub in allowed_subs if any(str(value).strip().lower() == sub.lower() for value in data.get("sub_niches") or [])]
    audio = [kind for kind in (AUDIO_VOICE_OVER, AUDIO_NON_VOICE_OVER) if any(str(value).strip().lower() == kind.lower() for value in data.get("audio_types") or [])]
    language = str(data.get("language") or "").strip()
    language = next((item for item in CREATOR_LANGUAGES if item.lower() == language.lower()), "Other" if language else "")
    evidence = str(data.get("country_evidence") or "").strip()
    country = str(data.get("country") or "").strip() or COUNTRY_UNKNOWN
    if not evidence or country.lower() in ("unknown", "n/a", "none", ""):
        country, evidence = COUNTRY_UNKNOWN, ""
    return CreatorAnalysis(
        main_niche=main,
        sub_niches=subs,
        audio_types=audio,
        language=language,
        country=country,
        country_evidence=evidence[:200],
        confidence=str(data.get("confidence") or "").lower(),
    )


def analyze_creator(bio: str, captions: list[str], username: str = "", timeout: float = 45.0,
                    audio_hints: list[str] | None = None, mode: str | None = None,
                    headless: bool = True) -> CreatorAnalysis:
    """Blocking — run it off the GUI thread. Uses the user's Preferred AI Mode (API or Web Chat).

    `headless` only matters for Web Chat: True = hidden Chrome (default), False = visible Chrome window.
    """
    if not bio.strip() and not any(caption.strip() for caption in captions):
        raise AnalysisError("No bio or captions were available to analyze.")
    prompt = build_prompt(bio, captions, username, audio_hints)
    mode = mode or gemini_config.preferred_mode()
    if mode == gemini_config.MODE_WEB:
        from app.services import gemini_web

        try:
            answer = gemini_web.ask(prompt + "\n\nReply with only the JSON object, no other text.", headless=headless)
        except gemini_web.GeminiWebError as error:
            raise AnalysisError(str(error)) from error
        analysis = parse_analysis(answer)
        analysis.reels_analyzed = len(captions)
        analysis.model = "Gemini Web Chat"
        return analysis
    return _analyze_with_api(prompt, captions, timeout)


def _analyze_with_api(prompt: str, captions: list[str], timeout: float) -> CreatorAnalysis:
    key = gemini_config.load_api_key()
    if not key or not gemini_config.is_verified():
        raise AnalysisError("Gemini API isn't connected. Add and verify your API key in Settings > Platform Accounts.")
    model = gemini_config.resolve_model()
    body = {
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        "generationConfig": {"temperature": 0.2, "responseMimeType": "application/json"},
    }
    request = urllib.request.Request(
        GENERATE_URL.format(model=model),
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json", "x-goog-api-key": key},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as error:
        if error.code in (401, 403):
            raise AnalysisError("Gemini rejected the API key. Re-verify it in Settings.") from error
        if error.code == 429:
            raise AnalysisError("Gemini quota exceeded. Try Reanalyze later.") from error
        if error.code == 404:
            raise AnalysisError(f"Model '{model}' isn't available for this key. Pick another model in Settings.") from error
        raise AnalysisError(f"Gemini returned HTTP {error.code}.") from error
    except (urllib.error.URLError, TimeoutError, OSError) as error:
        raise AnalysisError("Could not reach Gemini. Check your internet connection.") from error
    except (ValueError, UnicodeError) as error:
        raise AnalysisError("Unexpected response from Gemini.") from error
    try:
        text = payload["candidates"][0]["content"]["parts"][0]["text"]
    except (KeyError, IndexError, TypeError) as error:
        raise AnalysisError("Gemini returned no analysis (the content may have been blocked).") from error
    analysis = parse_analysis(text)
    analysis.reels_analyzed = len([caption for caption in captions if caption is not None])
    analysis.model = model
    return analysis
