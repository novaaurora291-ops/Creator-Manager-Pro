import os
import sys
from pathlib import Path

os.environ["QT_WEBVIEW_PLUGIN"] = "webview2"

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont, QGuiApplication
from PySide6.QtWebView import QtWebView
from PySide6.QtWidgets import QApplication, QMessageBox

from app import APP_VERSION, ui_scale
from app.instagram_session import WEBVIEW2_APPLICATION, WEBVIEW2_ORGANIZATION, find_native_webview2_plugin
from app.splash import start_splash
from app.webview2_mobile import configure_mobile_emulation


def main() -> int:
    # v1.59.1: CMP's own taskbar entry + icon (not python.exe's) - must run before the first window
    from app.app_identity import set_windows_app_id
    set_windows_app_id()
    # v1.30.0: honour Windows display scaling exactly (125 % / 150 % / 175 %), see app/ui_scale.py.
    # Escape hatch: CMP_DPI_ROUNDING=floor restores the old RoundPreferFloor behaviour.
    if os.environ.get("CMP_DPI_ROUNDING", "").lower() == "floor":
        QGuiApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.RoundPreferFloor)
    else:
        ui_scale.configure_high_dpi()
    QApplication.setOrganizationName(WEBVIEW2_ORGANIZATION)
    QApplication.setApplicationName(WEBVIEW2_APPLICATION)
    configure_mobile_emulation()
    # Only the WebView2 container becomes a native HWND; its siblings stay
    # alien Qt widgets, so they can never cover or reorder above it.
    QApplication.setAttribute(Qt.ApplicationAttribute.AA_DontCreateNativeWidgetSiblings)
    QtWebView.initialize()
    app = QApplication(sys.argv)
    app.setApplicationDisplayName("Creator Manager Pro")
    app.setApplicationVersion(APP_VERSION)
    app.setStyle("Fusion")
    app.setFont(QFont("Segoe UI", 10))
    from app.app_identity import app_icon
    app.setWindowIcon(app_icon())               # v1.59.1 lime crown tile at every taskbar / title size
    from app.widgets import cmp_message
    cmp_message.install()                       # v1.59.2 every QMessageBox helper shows the CMP-styled dialog
    # v1.43.0: splash first (before the heavy page imports and MainWindow construction); skipped by CMP_NO_SPLASH=1,
    # offscreen and tests. Progress follows the real startup stages below.
    splash = start_splash()
    splash.step(10, "Starting…")

    from app.widgets import popup_position

    splash.step(20, "Checking WebView2…")
    available, message = find_native_webview2_plugin()
    if not available:
        splash.finish()
        QMessageBox.critical(None, "WebView2 Unavailable", message)
        return 2

    splash.step(35, "Loading settings…")
    styles = Path(__file__).parent / "app" / "styles"
    stylesheet = (styles / "theme.qss").read_text(encoding="utf-8")
    for page_qss in ("reports.qss", "excel_sync.qss"):  # page styles, kept separate from theme.qss
        page_file = styles / page_qss
        if page_file.is_file():
            stylesheet += "\n" + page_file.read_text(encoding="utf-8")
    # v1.30.0: one scale system - the design QSS is regenerated for the window's fluid factor (clamp(13px, 0.85vw,
    # 18px) base font, capped by the window height; v1.41.0: no user zoom) and re-applied, debounced, on resize.
    # v1.63.0 Appearance: the saved Light / Dark / System mode (dark = the light design mapped by app/theme.py)
    from app import theme
    stylesheet = theme.prepare(stylesheet)
    app.setPalette(theme.palette(theme.is_dark()))
    theme.install_icon_fix(app)
    ui_scale.install(app, stylesheet, window_width=1680)
    # v1.39.0: every combo popup / menu / submenu anchored to its control and kept inside the app window
    popup_position.install(app)

    splash.step(45, "Checking data…")
    # v1.46.2: one-time copy of creators.db + photos to <data dir>/backups/pre_v1462_<timestamp>/ (copy only, once)
    from app.services.data_backup import run_pre_v1462_backup
    run_pre_v1462_backup()
    # v1.48.1: install / update the standalone yt-dlp.exe (<data dir>\tools) on a daemon thread - never blocks
    # startup; failures are silent and logged, downloads fall back to the yt_dlp library meanwhile
    try:
        from app.services.ytdlp_exe import start_background_update
        start_background_update()
    except Exception:  # noqa: BLE001
        pass

    splash.step(50, "Loading creators…")
    from app.main_window import MainWindow   # heavy: every page module, stores, services

    splash.step(70, "Building interface…")
    window = MainWindow()
    splash.step(100, "Ready")
    window.show()
    splash.finish(window)
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
