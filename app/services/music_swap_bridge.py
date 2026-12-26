"""v1.65.0 Music Swap bridge. Runs INSIDE the Music Swap engine's own Python (torch CUDA, Demucs, Playwright Gemini,
Fal.ai) - never imported by CMP. CMP starts it as a subprocess (``app.services.music_swap``).
v1.65.1: ``--engine builtin`` = the engine bundled in CMP (``music_engine/``, venv made by Settings > Install engine);
``--engine <folder>`` = an outside MusicSwap AI folder (``<folder>\\app\\core``).

    python music_swap_bridge.py status --engine builtin
    python music_swap_bridge.py gemini-login --engine builtin   (opens the engine's Gemini window; waits until closed)
    python music_swap_bridge.py set-key --engine D:\\musicswap --name fal_key  (the key on stdin)
    python music_swap_bridge.py run --engine D:\\musicswap --video V --mode replace|mute|mark --out DIR --opts JSON

Output: ``PROGRESS <0..1> <stage text>`` lines while it works, then one ``RESULT <json>`` line:
    {"music": bool, "segments": [[start, end, kind], ...], "output": path, "profile": {...}, "error": "", "paused": bool}
The engine's own settings (keys in Windows Credential Manager, Gemini login, models) are used; ``--opts`` only
overrides the values CMP's Settings > Music Swap tab owns.
"""

from __future__ import annotations

import argparse
import importlib
import json
import os
import sys
from pathlib import Path

PKG = "app.core"

OVERRIDES = ("use_gemini", "music_threshold_db", "separator", "provider", "vocal_provider", "lyrics_mode",
             "music_gain_db", "duck_db", "crossfade_s", "match_original_loudness", "device")


def say(kind: str, payload) -> None:
    text = json.dumps(payload, ensure_ascii=True) if kind == "RESULT" else payload
    print(f"{kind} {text}", flush=True)


def _engine(path: str) -> None:
    global PKG
    if path in ("", "builtin"):
        root = Path(__file__).resolve().parents[2]          # CMP repo root (music_engine/ lives there)
        sys.path.insert(0, str(root))
        PKG = "music_engine.core"
        os.chdir(root)
    else:
        sys.path.insert(0, os.path.abspath(path))
        PKG = "app.core"
        os.chdir(path)


def core(name: str):
    return importlib.import_module(f"{PKG}.{name}")


def status(args) -> dict:
    _engine(args.engine)
    out = {"ok": True, "gpu": "", "cuda": False, "fal_key": False, "provider": "", "version": ""}
    try:
        if PKG.startswith("music_engine"):
            out["version"] = importlib.import_module("music_engine").ENGINE_VERSION
        else:
            out["version"] = getattr(importlib.import_module("app"), "APP_VERSION", "")
    except Exception:  # noqa: BLE001
        pass
    try:
        Settings, get_secret = core("config").Settings, core("config").get_secret

        s = Settings.load()
        out["provider"] = s.provider
        out["fal_key"] = bool(get_secret("fal_key"))
    except Exception as error:  # noqa: BLE001
        out.update(ok=False, error=f"settings: {error}")
    try:
        out["gpu"] = core("separator").gpu_info()
        import torch

        out["cuda"] = bool(torch.cuda.is_available())
    except Exception as error:  # noqa: BLE001
        out["gpu_error"] = str(error)[:200]
    return out


def set_key(args) -> dict:
    _engine(args.engine)
    value = sys.stdin.read().strip()
    core("config").set_secret(args.name, value)
    return {"ok": True}


def gemini(args) -> dict:
    _engine(args.engine)
    settings = core("config").Settings.load()
    web = core("gemini_web").GeminiWeb(settings.gemini_browser_channel, False,
                                       log=lambda m: print("LOG", m, flush=True))
    if args.command == "gemini-login":
        web.login_interactive()
    return {"ok": True, "signed_in": bool(web.check_session())}


def run(args) -> dict:
    _engine(args.engine)
    Settings = core("config").Settings
    pipeline = core("pipeline")
    Job, Pipeline, QueuePaused = pipeline.Job, pipeline.Pipeline, pipeline.QueuePaused

    s = Settings.load()
    opts = json.loads(args.opts or "{}")
    for key in OVERRIDES:
        if key in opts and hasattr(s, key):
            setattr(s, key, opts[key])
    os.makedirs(args.out, exist_ok=True)
    s.output_dir = args.out
    s.suffix = "_newmusic"
    pipe = Pipeline(s, log=lambda message: print("LOG", str(message).replace("\n", " ")[:400], flush=True))
    job = Job(args.video)
    last = [""]

    def cb(fraction, message=""):
        text = f"{float(fraction or 0):.3f} {job.status}{(' - ' + message) if message else ''}"
        if text != last[0]:
            last[0] = text
            say("PROGRESS", text)

    result = {"music": False, "segments": [], "output": "", "profile": {}, "error": "", "paused": False}
    try:
        pipe.analyze(job, cb)
        replaced = [x for x in job.segments if x.replaced]
        result["segments"] = [[round(x.start, 2), round(x.end, 2), x.kind.value] for x in job.segments]
        result["music"] = bool(replaced)
        try:
            result["profile"] = {k: v for k, v in job.profile.to_dict().items()
                                 if k in ("genre", "sub_genre", "bpm", "key", "mood", "source")}
        except Exception:  # noqa: BLE001
            pass
        if not replaced or args.mode == "mark":
            return result
        if args.mode == "replace":
            try:
                pipe.generate(job, cb)
            except RuntimeError as error:
                # The engine refuses to spend money when Gemini gave no music style. In CMP's automatic queue that
                # left the video "Failed"; generate once more from the local profile (BPM, key, length) instead.
                if "paise bachane" not in str(error) or not hasattr(s, "require_gemini_style"):
                    raise
                print("LOG Gemini gave no style - generating from the local BPM/key profile", flush=True)
                s.require_gemini_style = False
                result["style_fallback"] = True
                pipe.generate(job, cb)
        else:                                   # mute: no new track - the replaced parts keep only the voice
            job.variants = []
        pipe.render(job, cb)
        result["output"] = job.output
    except QueuePaused as error:
        result.update(error=str(error), paused=True)
    except Exception as error:  # noqa: BLE001
        result["error"] = f"{type(error).__name__}: {error}"[:500]
    return result


def main(argv=None) -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:  # noqa: BLE001
        pass
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=["status", "set-key", "run", "gemini-login", "gemini-check"])
    parser.add_argument("--engine", required=True)
    parser.add_argument("--name", default="fal_key")
    parser.add_argument("--video", default="")
    parser.add_argument("--mode", default="replace", choices=["replace", "mute", "mark"])
    parser.add_argument("--out", default="")
    parser.add_argument("--opts", default="{}")
    args = parser.parse_args(argv)
    try:
        payload = {"status": status, "set-key": set_key, "run": run, "gemini-login": gemini,
                   "gemini-check": gemini}[args.command](args)
    except Exception as error:  # noqa: BLE001
        payload = {"ok": False, "music": False, "error": f"{type(error).__name__}: {error}"[:500]}
    say("RESULT", payload)
    return 0


if __name__ == "__main__":
    sys.exit(main())
