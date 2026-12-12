import ctypes
import functools
import os
import sys


MOBILE_CSS_WIDTH = 390
REFERENCE_SCREEN_WIDTH = 290
MOBILE_USER_AGENT = (
    "Mozilla/5.0 (iPhone; CPU iPhone OS 17_5 like Mac OS X) "
    "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.5 Mobile/15E148 Safari/604.1"
)
# v1.38.2: the in-app profile browser (Open Creator Page) is a desktop browser. The --user-agent flag below is
# PROCESS-WIDE (every QWebView of the app shares one WebView2 browser process), so each view now sets its own user
# agent with QWebView.setHttpUserAgentString (ICoreWebView2Settings2.UserAgent): desktop Edge for the profile browser,
# the iPhone one for the Video Manager preview. Some WebView2 runtimes ignore WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS
# (e.g. 158 on the dev PC), others honour it (the owner's PC), so the per-view value is what makes it deterministic.
DESKTOP_USER_AGENT_TEMPLATE = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/{major}.0.0.0 Safari/537.36 Edg/{major}.0.0.0"
)
FALLBACK_RUNTIME_MAJOR = 131
_WEBVIEW2_RUNTIME_CLIENT = r"SOFTWARE\WOW6432Node\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}"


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


def webview2_runtime_major() -> int:
    """Major version of the installed WebView2 runtime (so the desktop UA matches the browser's client hints)."""
    if sys.platform == "win32":
        try:
            import winreg

            for hive, key in ((winreg.HKEY_LOCAL_MACHINE, _WEBVIEW2_RUNTIME_CLIENT),
                              (winreg.HKEY_CURRENT_USER, _WEBVIEW2_RUNTIME_CLIENT.replace("\\WOW6432Node", ""))):
                try:
                    with winreg.OpenKey(hive, key) as handle:
                        major = int(str(winreg.QueryValueEx(handle, "pv")[0]).split(".")[0])
                    if major > 0:
                        return major
                except (OSError, ValueError):
                    continue
        except ImportError:
            pass
    return FALLBACK_RUNTIME_MAJOR


@functools.lru_cache(maxsize=1)
def desktop_user_agent() -> str:
    """Desktop Edge (Windows) user agent for the in-app profile browser."""
    return DESKTOP_USER_AGENT_TEMPLATE.format(major=webview2_runtime_major())


def apply_user_agent(view, agent: str) -> bool:
    """Set ``agent`` on this one QWebView (other views keep theirs). False when the view can't take it."""
    setter = getattr(view, "setHttpUserAgentString", None)
    if setter is None or not agent:
        return False
    try:
        setter(agent)
    except (RuntimeError, TypeError):
        return False
    return True
