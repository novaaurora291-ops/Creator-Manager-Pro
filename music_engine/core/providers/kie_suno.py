"""Kie.ai Suno provider (docs.kie.ai, checked Nov 2026).
POST https://api.kie.ai/api/v1/jobs/createTask   {"model": "ai-music-api/generate", "input": {...}}
GET  https://api.kie.ai/api/v1/jobs/recordInfo?taskId=...   state: waiting|queuing|generating|success|fail
GET  https://api.kie.ai/api/v1/chat/credit
Original music is NEVER uploaded (no cover / extend endpoints)."""
from __future__ import annotations

import json
import time
from pathlib import Path

import requests

from .base import MusicProvider, MusicRequest, Progress, ProviderError, negative_tags, style_prompt

BASE = "https://api.kie.ai/api/v1"


def find_audio_urls(obj) -> list[str]:
    """resultJson shape differs between models; collect every audio url we can find."""
    urls: list[str] = []

    def walk(x):
        if isinstance(x, str):
            s = x.strip()
            if s.startswith("{") or s.startswith("["):
                try:
                    walk(json.loads(s))
                except Exception:
                    pass
            return
        if isinstance(x, dict):
            for k in ("audio_url", "audioUrl", "source_audio_url", "sourceAudioUrl"):
                v = x.get(k)
                if isinstance(v, str) and v.startswith("http"):
                    urls.append(v)
                    break
            for k, v in x.items():
                if k == "resultUrls" and isinstance(v, list):
                    urls.extend(u for u in v if isinstance(u, str) and u.startswith("http"))
                elif isinstance(v, (dict, list, str)) and k not in ("audio_url", "audioUrl", "source_audio_url", "sourceAudioUrl", "param"):
                    walk(v)
        elif isinstance(x, list):
            for v in x:
                walk(v)

    walk(obj)
    seen, out = set(), []
    for u in urls:
        if u not in seen and not u.lower().split("?")[0].endswith((".jpg", ".jpeg", ".png", ".webp")):
            seen.add(u); out.append(u)
    return out


class KieSunoProvider(MusicProvider):
    name = "kie_suno"

    def __init__(self, api_key: str, model: str = "V6", timeout_s: int = 600, session: requests.Session | None = None,
                 style_weight: float = 0.8, weirdness: float = 0.25, variety: int = 1):
        self.style_weight, self.weirdness, self.variety = style_weight, weirdness, variety
        if not api_key:
            raise ProviderError("Kie.ai API key set nahi hai (Settings mein daalo)", retryable=False)
        self.key = api_key
        self.model = model
        self.timeout_s = timeout_s
        self.http = session or requests.Session()

    def _h(self) -> dict:
        return {"Authorization": f"Bearer {self.key}", "Content-Type": "application/json"}

    def _check(self, r: requests.Response) -> dict:
        try:
            j = r.json()
        except Exception:
            raise ProviderError(f"Kie.ai HTTP {r.status_code}: {r.text[:200]}")
        code = j.get("code", r.status_code)
        if code == 200:
            return j
        msg = j.get("msg") or j.get("message") or str(j)[:200]
        if code == 401:
            raise ProviderError("Kie.ai API key galat hai (401)", retryable=False)
        if code == 402:
            raise ProviderError("Kie.ai credits khatam hain (402)", retryable=False)
        if code == 429:
            raise ProviderError("Kie.ai rate limit (429), thodi der baad", retryable=True)
        raise ProviderError(f"Kie.ai error {code}: {msg}", retryable=code >= 500)

    def credits(self) -> float | None:
        r = self.http.get(f"{BASE}/chat/credit", headers=self._h(), timeout=20)
        return float(self._check(r).get("data") or 0)

    def build_payload(self, req: MusicRequest) -> dict:
        duration = int(min(360, max(10, -(-req.duration // 1) + 1)))   # zaroorat + 1 s (Kie min 10 s)
        vocals = bool(req.vocals and (req.profile.lyrics or "").strip())
        payload = {
            "model": "ai-music-api/generate",
            "input": {
                "custom_mode": True,
                "instrumental": not vocals,
                "model": self.model,
                "title": (req.profile.title or req.title or "Background")[:80],
                "style": style_prompt(req.profile, req.default_style, vocals=vocals),
                "negative_tags": negative_tags(req.profile, vocals=vocals),
                "duration": duration,
                # docs: custom mode only. style_weight = style ko kitna follow kare,
                # weirdness = kitna experimental, variety 0-4 (1 = normal)
                "style_weight": round(min(1, max(0, self.style_weight)), 2),
                "weirdness_constraint": round(min(1, max(0, self.weirdness)), 2),
                "variety": int(min(4, max(0, self.variety))),
            },
        }
        if vocals:
            # docs: V6 custom mode, instrumental=false -> "lyrics" (max 5000) gaaye jaate hain
            payload["input"]["lyrics"] = req.profile.lyrics.strip()[:4800]
            if req.profile.vocal_gender in ("m", "f"):
                payload["input"]["vocal_gender"] = req.profile.vocal_gender
        return payload

    def generate(self, req: MusicRequest, out_dir: Path, progress: Progress | None = None) -> list[Path]:
        out_dir.mkdir(parents=True, exist_ok=True)
        payload = self.build_payload(req)
        r = self.http.post(f"{BASE}/jobs/createTask", headers=self._h(), json=payload, timeout=30)
        task_id = (self._check(r).get("data") or {}).get("taskId")
        if not task_id:
            raise ProviderError("Kie.ai ne taskId nahi diya")
        (out_dir / "kie_task.json").write_text(json.dumps({"taskId": task_id, "payload": payload}, indent=2))
        if progress:
            progress(0.05, f"Kie.ai task {task_id[:8]}… queue mein")

        start, delay = time.time(), 3.0
        while True:
            time.sleep(delay)
            delay = min(delay * 1.4, 15)
            r = self.http.get(f"{BASE}/jobs/recordInfo", headers=self._h(), params={"taskId": task_id}, timeout=30)
            d = self._check(r).get("data") or {}
            state = (d.get("state") or "").lower()
            if progress:
                pr = d.get("progress")
                frac = (float(pr) / 100) if isinstance(pr, (int, float)) else min(0.9, (time.time() - start) / 120)
                progress(0.05 + 0.85 * frac, f"Kie.ai: {state or 'waiting'}")
            if state == "success":
                urls = find_audio_urls(d.get("resultJson") or d)
                if not urls:
                    raise ProviderError("Kie.ai success, lekin audio URL nahi mila")
                break
            if state == "fail":
                raise ProviderError(f"Kie.ai generation fail: {d.get('failMsg') or d.get('failCode')}")
            if time.time() - start > self.timeout_s:
                raise ProviderError("Kie.ai timeout (10 min)")

        files = []
        for i, u in enumerate(urls[:4]):
            ext = ".mp3" if ".mp3" in u.lower() else ".wav" if ".wav" in u.lower() else ".mp3"
            p = out_dir / f"variant_{i + 1}{ext}"
            with self.http.get(u, stream=True, timeout=120) as resp:
                resp.raise_for_status()
                with open(p, "wb") as f:
                    for chunk in resp.iter_content(1 << 16):
                        f.write(chunk)
            files.append(p)
        if progress:
            progress(1.0, f"{len(files)} variants download ho gaye")
        return files
