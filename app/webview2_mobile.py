import ctypes
import os
import sys


MOBILE_CSS_WIDTH = 390
REFERENCE_SCREEN_WIDTH = 290
MOBILE_USER_AGENT = (
    "Mozilla/5.0 (iPhone; CPU iPhone OS 17_5 like Mac OS X) "
    "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.5 Mobile/15E148 Safari/604.1"
)


def _system_scale() -> float:
    if sys.platform != "win32":
        return 1.0
    try:
        try:
            ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
        except Exception:
            pass
        dpi = ctypes.windll.user32.GetDpiForSystem()
        return max(1.0, dpi / 96.0) if dpi else 1.0
    except Exception:
        return 1.0


def configure_mobile_emulation() -> None:
    factor = round(REFERENCE_SCREEN_WIDTH * _system_scale() / MOBILE_CSS_WIDTH, 3)
    arguments = [
        f'--user-agent="{MOBILE_USER_AGENT}"',
        f"--force-device-scale-factor={factor}",
        # The Qt WebView2 plugin never calls put_IsVisible(); without these,
        # Chromium may treat the parked/child HWND as occluded, stop painting
        # (stale Qt pixels show in the phone frame) and Instagram pauses.
        "--disable-features=CalculateNativeWinOcclusion",
        "--disable-backgrounding-occluded-windows",
        "--disable-renderer-backgrounding",
        "--disable-background-timer-throttling",
        "--autoplay-policy=no-user-gesture-required",
    ]
    existing = os.environ.get("WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS", "").strip()
    os.environ["WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS"] = " ".join(
        ([existing] if existing else []) + arguments
    )
