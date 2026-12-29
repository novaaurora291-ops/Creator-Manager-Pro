
from functools import lru_cache

from PySide6.QtCore import QByteArray, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer


_PATHS = {
    "home": '<path d="m3 10 9-7 9 7v10a1 1 0 0 1-1 1h-5v-7H9v7H4a1 1 0 0 1-1-1Z"/>',
    "user": '<circle cx="12" cy="8" r="4"/><path d="M4 21a8 8 0 0 1 16 0"/>',
    "users": '<path d="M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2"/><circle cx="9" cy="7" r="4"/><path d="M22 21v-2a4 4 0 0 0-3-3.87M16 3.13a4 4 0 0 1 0 7.75"/>',
    "video": '<rect x="3" y="5" width="18" height="14" rx="3"/><path d="m10 9 5 3-5 3Z"/>',
    "play": '<path d="m8 5 11 7-11 7Z"/>',
    "download": '<path d="M12 3v12m-5-5 5 5 5-5M5 15v4a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2v-4"/>',
    "upload": '<path d="M12 16V4m-5 5 5-5 5 5M5 15v4a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2v-4"/>',
    "upload-cloud": '<path d="M16 16l-4-4-4 4m4-4v9"/><path d="M20.4 17.5A5 5 0 0 0 18 8h-1.3A8 8 0 1 0 4 16.3"/>',
    "layers": '<path d="m12 2 10 5-10 5L2 7Z"/><path d="m2 12 10 5 10-5M2 17l10 5 10-5"/>',
    "file": '<path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8Z"/><path d="M14 2v6h6M8 13h8M8 17h6"/>',
    "chart": '<path d="M4 20V10m6 10V4m6 16v-7m5 7H2"/>',
    "settings": '<circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.7 1.7 0 0 0 .34 1.88l.06.06-2.83 2.83-.06-.06a1.7 1.7 0 0 0-1.88-.34 1.7 1.7 0 0 0-1.03 1.56V21h-4v-.08A1.7 1.7 0 0 0 9 19.37a1.7 1.7 0 0 0-1.88.34l-.06.06-2.83-2.83.06-.06A1.7 1.7 0 0 0 4.63 15 1.7 1.7 0 0 0 3.08 14H3v-4h.08A1.7 1.7 0 0 0 4.63 9a1.7 1.7 0 0 0-.34-1.88l-.06-.06 2.83-2.83.06.06A1.7 1.7 0 0 0 9 4.63h.01A1.7 1.7 0 0 0 10 3.08V3h4v.08A1.7 1.7 0 0 0 15 4.63a1.7 1.7 0 0 0 1.88-.34l.06-.06 2.83 2.83-.06.06A1.7 1.7 0 0 0 19.37 9v.01A1.7 1.7 0 0 0 20.92 10H21v4h-.08A1.7 1.7 0 0 0 19.4 15Z"/>',
    "bell": '<path d="M18 8a6 6 0 0 0-12 0c0 7-3 7-3 9h18c0-2-3-2-3-9M10 21h4"/>',
    "search": '<circle cx="11" cy="11" r="7"/><path d="m20 20-4-4"/>',
    "calendar": '<rect x="3" y="5" width="18" height="16" rx="2"/><path d="M16 3v4M8 3v4M3 10h18M8 14h.01M12 14h.01M16 14h.01M8 18h.01M12 18h.01"/>',
    "chevron-down": '<path d="m6 9 6 6 6-6"/>',
    "chevron-up": '<path d="m6 15 6-6 6 6"/>',
    "chevron-right": '<path d="m9 18 6-6-6-6"/>',
    "chevron-left": '<path d="m15 18-6-6 6-6"/>',
    "more": '<circle cx="12" cy="5" r="1" fill="currentColor"/><circle cx="12" cy="12" r="1" fill="currentColor"/><circle cx="12" cy="19" r="1" fill="currentColor"/>',
    "plus": '<path d="M12 5v14M5 12h14"/>',
    "folder": '<path d="M3 6a2 2 0 0 1 2-2h5l2 3h7a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2Z"/>',
    "check-circle": '<circle cx="12" cy="12" r="9"/><path d="m8 12 3 3 5-6"/>',
    "refresh": '<path d="M20 7v5h-5M4 17v-5h5"/><path d="M6.1 8A7 7 0 0 1 18 6l2 6M4 12l2 6a7 7 0 0 0 11.9-2"/>',
    "money": '<circle cx="12" cy="12" r="9"/><path d="M16 8h-6a2 2 0 0 0 0 4h4a2 2 0 0 1 0 4H8m4-11v14"/>',
    "database": '<ellipse cx="12" cy="5" rx="8" ry="3"/><path d="M4 5v7c0 1.7 3.6 3 8 3s8-1.3 8-3V5M4 12v7c0 1.7 3.6 3 8 3s8-1.3 8-3v-7"/>',
    "arrow-up": '<path d="m18 15-6-6-6 6"/>',
    "user-plus": '<path d="M15 21v-2a4 4 0 0 0-4-4H5a4 4 0 0 0-4 4v2M19 8v6m3-3h-6"/><circle cx="8" cy="7" r="4"/>',
    "instagram": '<rect x="3" y="3" width="18" height="18" rx="5"/><circle cx="12" cy="12" r="4"/><path d="M17.5 6.5h.01"/>',
    "clock": '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
    "check": '<path d="m5 12 4 4L19 6"/>',
    "copy": '<rect x="8" y="8" width="12" height="12" rx="2"/><path d="M16 8V5a2 2 0 0 0-2-2H5a2 2 0 0 0-2 2v9a2 2 0 0 0 2 2h3"/>',
    "image": '<rect x="3" y="3" width="18" height="18" rx="2"/><circle cx="8.5" cy="8.5" r="1.5"/><path d="m21 15-5-5L5 21"/>',
    "minimize": '<path d="M5 12h14"/>',
    "maximize": '<rect x="5" y="5" width="14" height="14" rx="1"/>',
    "restore": '<rect x="8" y="8" width="12" height="12" rx="1"/><path d="M16 8V5a1 1 0 0 0-1-1H5a1 1 0 0 0-1 1v10a1 1 0 0 0 1 1h3"/>',
    "close": '<path d="m6 6 12 12M18 6 6 18"/>',
    "bookmark-star": '<path d="M6 4a2 2 0 0 1 2-2h8a2 2 0 0 1 2 2v18l-6-4-6 4Z"/><path d="m12 6 1.3 2.6 2.9.4-2.1 2 .5 2.9-2.6-1.4-2.6 1.4.5-2.9-2.1-2 2.9-.4Z" fill="currentColor" stroke="none"/>',
    "grid": '<rect x="3" y="3" width="7" height="7" rx="1"/><rect x="14" y="3" width="7" height="7" rx="1"/><rect x="3" y="14" width="7" height="7" rx="1"/><rect x="14" y="14" width="7" height="7" rx="1"/>',
    "list": '<path d="M8 6h13M8 12h13M8 18h13M3 6h.01M3 12h.01M3 18h.01"/>',
    "filter": '<path d="M3 4h18l-7 8v6l-4 2v-8Z"/>',
    "pencil": '<path d="m14 4 6 6M4 20l4-1 11-11a2.1 2.1 0 0 0-3-3L5 16Z"/><path d="m13 20 7-7"/>',
    "arrow-left": '<path d="m15 18-6-6 6-6M9 12h12"/>',
    "arrow-right": '<path d="m9 18 6-6-6-6M15 12H3"/>',
    "alert-triangle": '<path d="m21.73 18-8-14a2 2 0 0 0-3.48 0l-8 14A2 2 0 0 0 4 21h16a2 2 0 0 0 1.73-3"/><path d="M12 9v4M12 17h.01"/>',
    "cloud-check": '<path d="m17 15-5.5 5.5L9 18"/><path d="M5 17.743A7 7 0 1 1 15.71 10h1.79a4.5 4.5 0 0 1 1.5 8.742"/>',
    "star": '<path d="M11.5 2.3a.5.5 0 0 1 .9 0l2.3 4.7a2 2 0 0 0 1.5 1.1l5.2.8a.5.5 0 0 1 .3.9l-3.8 3.7a2 2 0 0 0-.6 1.8l.9 5.2a.5.5 0 0 1-.7.5l-4.6-2.5a2 2 0 0 0-1.9 0l-4.6 2.5a.5.5 0 0 1-.7-.5l.9-5.2a2 2 0 0 0-.6-1.8L2.3 9.8a.5.5 0 0 1 .3-.9l5.2-.8A2 2 0 0 0 9.3 7Z"/>',
    "heart": '<path d="M19 14c1.5-1.5 3-3.2 3-5.5A5.5 5.5 0 0 0 16.5 3c-1.8 0-3 .5-4.5 2-1.5-1.5-2.7-2-4.5-2A5.5 5.5 0 0 0 2 8.5c0 2.3 1.5 4 3 5.5l7 7Z"/>',
    "external-link": '<path d="M14 3h7v7M10 14 21 3M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6"/>',
    "trash": '<path d="M3 6h18M8 6V4h8v2M19 6l-1 15H6L5 6M10 11v6M14 11v6"/>',
    # v1.49.0 Settings > Download cards + Caption card (black / white line icons)
    "thumbs-up": '<path d="M7 10v11M15 5.9 14 10h5.8a2 2 0 0 1 2 2.3l-1.4 7A2 2 0 0 1 18.4 21H4a1 1 0 0 1-1-1v-9a1 1 0 0 1 1-1h3l4-8a3 3 0 0 1 4 3.9Z"/>',
    "hd": '<rect x="2" y="5" width="20" height="14" rx="3"/><path d="M6.5 9v6M10.5 9v6M6.5 12h4M14 9v6h1.8a2.6 2.6 0 0 0 0-6Z"/>',
    "sort": '<path d="m3 8 4-4 4 4M7 4v16M21 16l-4 4-4-4M17 20V4"/>',
    "sitemap": '<rect x="9" y="2" width="6" height="5" rx="1"/><rect x="2" y="17" width="6" height="5" rx="1"/><rect x="16" y="17" width="6" height="5" rx="1"/><path d="M12 7v5M5 17v-3h14v3"/>',
    "wallet": '<path d="M19 7V5a2 2 0 0 0-2-2H5a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2v-3"/><path d="M21 9h-5a3 3 0 0 0 0 6h5Z"/><path d="M16 12h.01"/>',
    "flask": '<path d="M9 3h6M10 3v6L4.5 18.5A2 2 0 0 0 6.2 21h11.6a2 2 0 0 0 1.7-2.5L14 9V3"/><path d="M7 15h10"/>',
    "log-out": '<path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4M16 17l5-5-5-5M21 12H9"/>',
    "bot": '<rect x="4" y="8" width="16" height="12" rx="3"/><path d="M12 8V4M9 4h6M9 13v1M15 13v1M9.5 17h5M2 13v2M22 13v2"/>',
    "music": '<path d="M9 18V5l12-2v13"/><circle cx="6" cy="18" r="3"/><circle cx="18" cy="16" r="3"/>',
    "cpu": '<rect x="5" y="5" width="14" height="14" rx="2"/><rect x="9" y="9" width="6" height="6" rx="1"/><path d="M9 2v3M15 2v3M9 19v3M15 19v3M2 9h3M2 15h3M19 9h3M19 15h3"/>',
    "ruler": '<path d="M3 17 17 3l4 4L7 21Z"/><path d="m7.5 12.5 2 2M10.5 9.5l2 2M13.5 6.5l2 2"/>',
    "message": '<path d="M21 12a8 8 0 0 1-11.6 7.1L3 21l1.9-6.4A8 8 0 1 1 21 12Z"/>',
    "type": '<path d="M4 7V5h16v2M9 19h6M12 5v14"/>',
    "pause": '<rect x="6" y="4" width="4" height="16" rx="1"/><rect x="14" y="4" width="4" height="16" rx="1"/>',
    "tag": '<path d="M20 13 13 20a2 2 0 0 1-3 0l-7-7V4h9l8 8a1 1 0 0 1 0 1Z"/><circle cx="8" cy="8" r="1.5"/>',
    "volume": '<path d="m11 5-6 4H2v6h3l6 4Z"/><path d="M15.5 8.5a5 5 0 0 1 0 7M18.5 5.5a9 9 0 0 1 0 13"/>',
    "volume-x": '<path d="m11 5-6 4H2v6h3l6 4Z"/><path d="m16 9 6 6m0-6-6 6"/>',
    "map-pin": '<path d="M20 10c0 5-8 12-8 12S4 15 4 10a8 8 0 1 1 16 0Z"/><circle cx="12" cy="10" r="2.5"/>',
    "shield": '<path d="M12 3 4 6v6c0 4.5 3.4 8.3 8 9 4.6-.7 8-4.5 8-9V6Z"/><path d="m9 12 2 2 4-4"/>',
    "lock": '<rect x="5" y="11" width="14" height="10" rx="2"/><path d="M8 11V8a4 4 0 0 1 8 0v3"/>',
    "sparkle": '<path d="M12 3c.6 4.8 2.7 7.6 9 9-6.3 1.4-8.4 4.2-9 9-.6-4.8-2.7-7.6-9-9 6.3-1.4 8.4-4.2 9-9Z"/>',
    "eye": '<path d="M2 12s3.6-7 10-7 10 7 10 7-3.6 7-10 7S2 12 2 12Z"/><circle cx="12" cy="12" r="3"/>',
    "eye-off": '<path d="M2 12s3.6-7 10-7c2 0 3.8.7 5.2 1.6M22 12s-3.6 7-10 7c-2 0-3.8-.7-5.2-1.6"/><path d="M9.9 9.9a3 3 0 0 0 4.2 4.2M3 3l18 18"/>',
    "info": '<circle cx="12" cy="12" r="9"/><path d="M12 11v6M12 7.5h.01"/>',
    "tiktok": '<path d="M14 3v11.5a3.5 3.5 0 1 1-3.5-3.5"/><path d="M14 3c.5 2.7 2.3 4.4 5 4.6"/>',
    "expand": '<path d="M15 3h6v6M9 21H3v-6M21 3l-7 7M3 21l7-7"/>',
    "collapse": '<path d="M4 14h6v6M20 10h-6V4M14 10l7-7M3 21l7-7"/>',
    "stop": '<rect x="6" y="6" width="12" height="12" rx="2"/>',
    "check-square": '<rect x="3" y="3" width="18" height="18" rx="3"/><path d="m7.5 12 3 3 6-6"/>',
    "square": '<rect x="3" y="3" width="18" height="18" rx="3"/>',
    "x-circle": '<circle cx="12" cy="12" r="9"/><path d="m15 9-6 6M9 9l6 6"/>',
    "zap": '<path d="M13 2 4 14h7l-1 8 9-12h-7Z"/>',
    "clipboard": '<rect x="8" y="2" width="8" height="4" rx="1"/><path d="M16 4h2a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2h2"/>',
    "loader": '<path d="M12 3a9 9 0 1 0 9 9"/>',
    "help-circle": '<circle cx="12" cy="12" r="9"/><path d="M9.5 9a2.6 2.6 0 0 1 5 .9c0 1.7-2.5 2.3-2.5 3.6M12 17h.01"/>',
    "save": '<path d="M5 3h11l5 5v11a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2Z"/><path d="M7 3v5h8V3M7 21v-7h10v7"/>',
    "key": '<circle cx="7.5" cy="15.5" r="4.5"/><path d="m10.7 12.3 9.8-9.8M17 6l3 3M14.5 8.5l2 2"/>',
    "list-ordered": '<path d="M10 6h11M10 12h11M10 18h11M4 6h1M4 12h1M4 18h1"/>',
    "link": '<path d="M10 13a5 5 0 0 0 7.5.5l3-3a5 5 0 0 0-7-7l-1.7 1.7"/><path d="M14 11a5 5 0 0 0-7.5-.5l-3 3a5 5 0 0 0 7 7l1.7-1.7"/>',
    "unlink": '<path d="m18.8 12.3 1.7-1.7a5 5 0 0 0-7-7l-1.7 1.7"/><path d="m5.2 11.7-1.7 1.7a5 5 0 0 0 7 7l1.7-1.7"/><path d="M8 2v3M2 8h3M16 22v-3M22 16h-3"/>',
    # v1.27.0 Video Manager "All Niches" cascade
    "scissors": '<circle cx="6" cy="6" r="3"/><circle cx="6" cy="18" r="3"/><path d="M20 4 8.12 15.88M14.47 14.48 20 20M8.12 8.12 12 12"/>',
    "smile": '<circle cx="12" cy="12" r="9"/><path d="M8 14s1.5 2 4 2 4-2 4-2M9 9.5h.01M15 9.5h.01"/>',
    "coffee": '<path d="M17 8h1a4 4 0 1 1 0 8h-1"/><path d="M3 8h14v9a4 4 0 0 1-4 4H7a4 4 0 0 1-4-4Z"/><path d="M6 2v2M10 2v2M14 2v2"/>',
    "gamepad": '<path d="M6 11h4M8 9v4M15 12h.01M18 10h.01"/><path d="M17.3 5H6.7a4 4 0 0 0-4 3.6C2.6 9.4 2 14.5 2 16a3 3 0 0 0 3 3c1 0 1.5-.5 2-1l1.4-1.4A2 2 0 0 1 9.8 16h4.4a2 2 0 0 1 1.4.6L17 18c.5.5 1 1 2 1a3 3 0 0 0 3-3c0-1.5-.6-6.6-.7-7.3A4 4 0 0 0 17.3 5Z"/>',
    # v1.37.0 neutral platform badge / "Unknown" platform row (Lucide globe)
    "globe": '<circle cx="12" cy="12" r="10"/><path d="M12 2a14.5 14.5 0 0 0 0 20 14.5 14.5 0 0 0 0-20"/><path d="M2 12h20"/>',
    "dumbbell": '<rect x="5" y="6.5" width="3" height="11" rx="1"/><rect x="16" y="6.5" width="3" height="11" rx="1"/><path d="M2.5 10v4M21.5 10v4M8 12h8"/>',
    "flag": '<path d="M5 21V4m0 0h11l-1.5 4L16 12H5"/>',
    "circle-help": '<circle cx="12" cy="12" r="9"/><path d="M9.5 9a2.6 2.6 0 0 1 5 .9c0 1.7-2.5 2.3-2.5 3.6M12 17h.01"/>',
    # v1.42.2 Edit Asset form caption (Lucide mail)
    "mail": '<rect x="2" y="4" width="20" height="16" rx="2"/><path d="m22 7-10 6L2 7"/>',
    # v1.59.3 Settings > Download "File & caption" (Lucide hash / at-sign)
    "hash": '<path d="M4 9h16M4 15h16M10 3 8 21M16 3l-2 18"/>',
    "at-sign": '<circle cx="12" cy="12" r="4"/><path d="M16 8v5a3 3 0 0 0 6 0v-1a10 10 0 1 0-4 8"/>',
    # v1.45.0 Video Manager asset mix "Shuffle" (Lucide shuffle)
    "shuffle": '<path d="m18 14 4 4-4 4"/><path d="m18 2 4 4-4 4"/><path d="M2 18h1.4c1.3 0 2.5-.6 3.3-1.7l6.1-8.6c.7-1.1 2-1.7 3.3-1.7H22"/><path d="M2 6h1.9c1.5 0 2.9.9 3.6 2.2"/><path d="M22 18h-5.9c-1.3 0-2.6-.7-3.3-1.8l-.5-.8"/>',
}


def _svg(name: str, color: str) -> QByteArray:
    if name == "crown":
        body = '<path d="m3 6 4 4 5-7 5 7 4-4-2 13H5Z" fill="' + color + '" stroke="none"/>'
    elif name == "bookmark-star-filled":
        body = (
            '<path d="M6 4a2 2 0 0 1 2-2h8a2 2 0 0 1 2 2v18l-6-4-6 4Z" fill="' + color + '"/>'
            '<path d="m12 6 1.3 2.6 2.9.4-2.1 2 .5 2.9-2.6-1.4-2.6 1.4.5-2.9-2.1-2 2.9-.4Z" fill="#FFFFFF" stroke="#FFFFFF" stroke-width=".7"/>'
        )
    elif name == "youtube":
        body = ('<rect x="2" y="5" width="20" height="14" rx="4" fill="' + color + '" stroke="none"/>'
                '<path d="m10 9 5 3-5 3Z" fill="#FFFFFF" stroke="none"/>')
    elif name == "facebook":
        body = ('<circle cx="12" cy="12" r="10" fill="' + color + '" stroke="none"/>'
                '<path d="M13.2 21v-7h2.4l.4-2.8h-2.8V9.5c0-.8.3-1.4 1.4-1.4H16V5.6c-.3 0-1.1-.1-2-.1-2 0-3.4 1.2-3.4 3.5v2.2H8.3V14h2.3v7"'
                ' fill="#FFFFFF" stroke="none"/>')
    else:
        body = _PATHS.get(name, _PATHS["image"])
    markup = (
        '<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" '
        'viewBox="0 0 24 24" fill="none" stroke="' + color + '" '
        'stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" '
        'color="' + color + '">' + body + '</svg>'
    )
    return QByteArray(markup.encode("utf-8"))


ICON_SCALES = (1.0, 2.0, 3.0, 4.0)   # v1.30.0: QIcon variants so 100 %-300 % displays and a scaled UI stay sharp


def render_svg(name: str, color: str, size: int, scale: float) -> QPixmap:
    """The SVG drawn straight at ``size * scale`` device pixels (never an upscaled bitmap)."""
    from app.theme import icon_color
    return _render_svg(name, icon_color(color), size, scale)   # v1.63.0 dark: dark strokes light; cached per colour


@lru_cache(maxsize=2048)
def _render_svg(name: str, color: str, size: int, scale: float) -> QPixmap:
    pixels = max(1, int(round(size * scale)))
    image = QPixmap(pixels, pixels)
    image.setDevicePixelRatio(scale)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    QSvgRenderer(_svg(name, color)).render(painter, QRectF(0, 0, size, size))
    painter.end()
    return image


def pixmap(name: str, color: str = "#171717", size: int = 20) -> QPixmap:
    """Icon pixmap of ``size`` logical px at the sharpest screen's device-pixel ratio x the UI factor (min 2x)."""
    from app import theme
    from app.ui_scale import render_scale

    result = render_svg(name, color, size, render_scale())
    theme.remember(result, "icons.pixmap", name, color, size)   # v1.65.4: rebuilt on a live mode switch
    return result


def icon(name: str, color: str = "#171717", size: int = 20) -> QIcon:
    from app import theme

    return _icon(name, color, size, theme.dark_now())


@lru_cache(maxsize=512)
def _icon(name: str, color: str, size: int, dark: bool) -> QIcon:
    from app import theme

    result = QIcon()
    for scale in ICON_SCALES:
        result.addPixmap(render_svg(name, color, size, scale))
    theme.remember(result, "icons.icon", name, color, size)
    return result


# v1.37.0 / v1.39.0: the ONE platform -> icon mapping. Known platforms (key from app.services.platforms: saved platform ->
# profile URL) get their full-colour brand logo (app.resources.brand_logos); an unconfirmed platform gets a neutral grey
# "?" (never Instagram); the "Platform" field / "All Platforms" option get the neutral outline "layers" icon.
NEUTRAL_ICON_COLOR = "#55554E"      # outline icons of fields / "All ..." options
UNKNOWN_ICON_COLOR = "#8A8A80"      # unknown platform / country
PLATFORM_FIELD_ICON = "layers"
COUNTRY_FIELD_ICON = "globe"
PLATFORM_ICONS = {
    "instagram": ("instagram", "#E1306C"),
    "youtube": ("youtube", "#FF0000"),
    "facebook": ("facebook", "#1877F2"),
    "tiktok": ("tiktok", "#121212"),
    "": ("circle-help", UNKNOWN_ICON_COLOR),
}
ALL_LABELS = ("all", "all platforms", "all countries")


def is_all_option(text: str | None) -> bool:
    """True for a filter's catch-all option ("All Platforms", "All Countries", "All")."""
    return (text or "").strip().lower() in ALL_LABELS


def platform_icon_spec(platform: str) -> tuple[str, str]:
    """(outline icon name, colour) for a platform key / label / alias; the neutral "?" when it is unknown."""
    from app.services.platforms import normalize_platform

    return PLATFORM_ICONS[normalize_platform(platform)]


def _brand(platform: str | None, size: int) -> QPixmap | None:
    from app.resources.brand_logos import brand_pixmap, has_brand
    from app.services.platforms import normalize_platform

    key = normalize_platform(platform)
    return brand_pixmap(key, size) if key and has_brand(key) else None


def platform_pixmap(platform: str, size: int = 20) -> QPixmap:
    """Brand logo of a platform (key / label / alias / domain); "All Platforms" -> outline layers; unknown -> grey "?"."""
    if is_all_option(platform):
        return pixmap(PLATFORM_FIELD_ICON, NEUTRAL_ICON_COLOR, size)
    brand = _brand(platform, size)
    if brand is not None:
        return brand
    name, color = PLATFORM_ICONS[""]
    return pixmap(name, color, size)


def platform_icon(platform: str, size: int = 16) -> QIcon:
    """QIcon of ``platform_pixmap`` (combo items, buttons, table cells)."""
    if is_all_option(platform):
        return icon(PLATFORM_FIELD_ICON, NEUTRAL_ICON_COLOR, size)
    brand = _brand(platform, size)
    if brand is not None:
        return QIcon(brand)
    name, color = PLATFORM_ICONS[""]
    return icon(name, color, size)


# v1.40.0: single-colour platform logos (white by default) drawn ON a brand-coloured surface - the Dashboard Platform
# Distribution donut puts one inside each platform's ring segment. Same artwork family as the brand logos above.
PLATFORM_BRAND_COLORS = {
    "instagram": "#E1306C", "facebook": "#1877F2", "youtube": "#FF0000", "tiktok": "#121212", "": "#A3A39A",
}


def platform_color(platform: str | None) -> str:
    """Brand colour of a platform key / label / alias; neutral grey when it is unknown."""
    from app.services.platforms import normalize_platform

    return PLATFORM_BRAND_COLORS[normalize_platform(platform)]


def _glyph_svg(key: str, color: str, knockout: str) -> QByteArray:
    from app.resources.brand_logos import _TIKTOK_NOTE

    if key == "instagram":
        body = (f'<rect x="3" y="3" width="18" height="18" rx="5.5" fill="none" stroke="{color}" stroke-width="2.2"/>'
                f'<circle cx="12" cy="12" r="4.3" fill="none" stroke="{color}" stroke-width="2.2"/>'
                f'<circle cx="17.4" cy="6.6" r="1.35" fill="{color}"/>')
    elif key == "youtube":
        body = (f'<rect x="1.5" y="5" width="21" height="14.5" rx="4.2" fill="{color}"/>'
                f'<path d="m9.8 8.9 5.6 3.35-5.6 3.35Z" fill="{knockout}"/>')
    elif key == "facebook":
        body = (f'<path d="M13.4 22v-8.6h2.9l.45-3.4h-3.35V7.85c0-1 .3-1.65 1.7-1.65h1.8v-3a24 24 0 0 0-2.6-.15'
                f'c-2.6 0-4.35 1.6-4.35 4.5V10H7.05v3.4h2.9V22Z" fill="{color}"/>')
    elif key == "tiktok":
        body = f'<g transform="translate(2.4 1.6) scale(.82)"><path d="{_TIKTOK_NOTE}" fill="{color}"/></g>'
    else:
        body = (f'<circle cx="12" cy="12" r="9" fill="none" stroke="{color}" stroke-width="2"/>'
                f'<path d="M9.5 9a2.6 2.6 0 0 1 5 .9c0 1.7-2.5 2.3-2.5 3.6M12 17h.01" fill="none" stroke="{color}"'
                ' stroke-width="2" stroke-linecap="round"/>')
    return QByteArray(('<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24">'
                       + body + "</svg>").encode())


@lru_cache(maxsize=128)
def _platform_glyph(key: str, size: int, color: str, knockout: str, scale: float) -> QPixmap:
    pixels = max(1, int(round(size * scale)))
    image = QPixmap(pixels, pixels)
    image.setDevicePixelRatio(scale)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    QSvgRenderer(_glyph_svg(key, color, knockout)).render(painter, QRectF(0, 0, size, size))
    painter.end()
    return image


def platform_logo(platform: str | None, size: int = 20, color: str = "#FFFFFF", knockout: str | None = None) -> QPixmap:
    """Single-colour logo of a platform (key / label / alias) for drawing on its brand colour; unknown -> "?".

    ``knockout`` is the colour of the cut-out parts (YouTube's play triangle), default the platform's brand colour."""
    from app.services.platforms import normalize_platform
    from app.ui_scale import render_scale

    key = normalize_platform(platform)
    return _platform_glyph(key, max(1, int(size)), color, knockout or PLATFORM_BRAND_COLORS[key], render_scale())


# v1.39.0: country flags (app.resources.flags, code-drawn) - "All Countries" -> globe, a country without a drawn flag /
# "Unknown" / "Other" -> neutral grey flag outline. The name -> code mapping lives in app.services.countries.
FLAG_HEIGHT_RATIO = 0.7


@lru_cache(maxsize=1024)
def _flag_image(code: str, size: int, scale: float) -> QPixmap | None:
    from PySide6.QtGui import QPainterPath, QPen

    from app.resources.flags import flag_svg

    markup = flag_svg(code)
    if markup is None:
        return None
    pixels = max(1, int(round(size * scale)))
    image = QPixmap(pixels, pixels)
    image.setDevicePixelRatio(scale)
    image.fill(Qt.GlobalColor.transparent)
    height = round(size * FLAG_HEIGHT_RATIO * 2) / 2
    rect = QRectF(0.5, (size - height) / 2, size - 1, height)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    clip = QPainterPath()
    clip.addRoundedRect(rect, 1.6, 1.6)
    painter.setClipPath(clip)
    QSvgRenderer(QByteArray(markup)).render(painter, rect)
    painter.setClipping(False)
    painter.setPen(QPen(QColor(0, 0, 0, 46), 0.8))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawPath(clip)
    painter.end()
    return image


def country_icon_spec(country: str | None) -> tuple[str, str]:
    """("flag:<code>" | outline icon name, colour) for a saved country text."""
    from app.services.countries import country_code

    if is_all_option(country):
        return COUNTRY_FIELD_ICON, NEUTRAL_ICON_COLOR
    code = country_code(country)
    if code:
        return "flag:" + code, ""
    return "flag", UNKNOWN_ICON_COLOR


def country_pixmap(country: str | None, size: int = 16) -> QPixmap:
    """Flag of a country name ("All Countries" -> globe, unknown -> grey flag outline)."""
    from app.ui_scale import render_scale

    name, color = country_icon_spec(country)
    if name.startswith("flag:"):
        image = _flag_image(name[5:], size, render_scale())
        if image is not None:
            return image
    return pixmap(name, color, size)


def country_icon(country: str | None, size: int = 16) -> QIcon:
    name, color = country_icon_spec(country)
    if name.startswith("flag:"):
        result = QIcon()
        for scale in ICON_SCALES:
            image = _flag_image(name[5:], size, scale)
            if image is not None:
                result.addPixmap(image)
        if not result.isNull():
            return result
    return icon(name, color, size)


VALUE_ICON_KINDS = {"platform": platform_icon, "country": country_icon}


def value_icon(kind: str, text: str | None, size: int = 16) -> QIcon:
    """The icon a "platform" / "country" value shows in every combo, list and label."""
    return VALUE_ICON_KINDS[kind](text or "", size)


def apply_value_icons(combo, kind: str, size: int = 16) -> None:
    """Give every item of a Platform / Country combo its logo / flag (selected value included)."""
    from PySide6.QtCore import QSize

    combo.setIconSize(QSize(size, size))
    for index in range(combo.count()):
        combo.setItemIcon(index, value_icon(kind, combo.itemText(index), size))


def install_value_icons(combo, kind: str, size: int = 16) -> None:
    """``apply_value_icons`` now and whenever rows are added / renamed later (idempotent per combo)."""
    apply_value_icons(combo, kind, size)
    if combo.property("cmpValueIcons"):
        combo.setProperty("cmpValueIcons", kind)
        return
    combo.setProperty("cmpValueIcons", kind)
    model = combo.model()
    busy = {"on": False}

    def refresh(*_args) -> None:
        if busy["on"]:
            return
        busy["on"] = True
        try:
            apply_value_icons(combo, combo.property("cmpValueIcons") or kind, size)
        finally:
            busy["on"] = False

    model.rowsInserted.connect(refresh)
    model.dataChanged.connect(lambda _a, _b, roles=(): None if roles and Qt.ItemDataRole.DisplayRole not in roles
                              and Qt.ItemDataRole.EditRole not in roles else refresh())
