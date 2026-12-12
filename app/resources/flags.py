"""Code-drawn country flags (v1.39.0) - simplified artwork for 16-20 px icons, no image files, no network.

Every flag is an SVG body on a 30 x 20 canvas, built from a few primitives (stripes, hoist triangles, Nordic crosses,
stars, crescents, a Union Jack canton). The art is drawn for this app (no third-party flag set, no licence), detailed
just enough to be recognisable at icon size: emblems and coats of arms are reduced to simple shapes.

- ``FLAG_CODES``: the ISO 3166-1 alpha-2 codes (lower case, plus "gb-eng" / "gb-sct" / "xk") with a drawn flag.
- ``flag_svg(code)``: the complete SVG markup (bytes) for a code, or None.

Pure Python (no Qt); ``app.resources.icons.country_pixmap`` renders it with rounded corners and a hairline border.
"""

from __future__ import annotations

import math

W, H = 30, 20


# ---------------------------------------------------------------- primitives
def _rect(x, y, w, h, c) -> str:
    return f'<rect x="{x:g}" y="{y:g}" width="{w:g}" height="{h:g}" fill="{c}"/>'


def _bg(c) -> str:
    return _rect(0, 0, W, H, c)


def _h(*colors, w=None) -> str:
    """Horizontal stripes (equal, or by ``w`` weights)."""
    weights = w or [1] * len(colors)
    total, y, out = sum(weights), 0.0, []
    for color, weight in zip(colors, weights):
        height = H * weight / total
        out.append(_rect(0, round(y, 3), W, round(height + 0.05, 3), color))
        y += height
    return "".join(out)


def _v(*colors, w=None) -> str:
    weights = w or [1] * len(colors)
    total, x, out = sum(weights), 0.0, []
    for color, weight in zip(colors, weights):
        width = W * weight / total
        out.append(_rect(round(x, 3), 0, round(width + 0.05, 3), H, color))
        x += width
    return "".join(out)


def _poly(c, *pts) -> str:
    return '<polygon points="' + " ".join(f"{x:g},{y:g}" for x, y in pts) + f'" fill="{c}"/>'


def _tri(c, depth=13.0) -> str:
    """Hoist triangle pointing into the flag."""
    return _poly(c, (0, 0), (depth, H / 2), (0, H))


def _circle(cx, cy, r, c) -> str:
    return f'<circle cx="{cx:g}" cy="{cy:g}" r="{r:g}" fill="{c}"/>'


def _ring(cx, cy, r, c, width=0.8) -> str:
    return f'<circle cx="{cx:g}" cy="{cy:g}" r="{r:g}" fill="none" stroke="{c}" stroke-width="{width:g}"/>'


def _star(cx, cy, r, c, points=5, inner=0.4, rotate=0.0) -> str:
    pts = []
    for i in range(points * 2):
        radius = r if i % 2 == 0 else r * inner
        angle = math.radians(-90 + rotate + i * 180 / points)
        pts.append((round(cx + radius * math.cos(angle), 2), round(cy + radius * math.sin(angle), 2)))
    return _poly(c, *pts)


def _crescent(cx, cy, r, c, bg, dx=0.3, dy=0.0) -> str:
    """Crescent opening to the right (``dx`` > 0): a circle minus an offset circle of the field colour."""
    return _circle(cx, cy, r, c) + _circle(cx + r * dx, cy + r * dy, r * 0.82, bg)


def _nordic(bg, cross, inner=None) -> str:
    out = _bg(bg) + _rect(8, 0, 5, H, cross) + _rect(0, 7.5, W, 5, cross)
    if inner:
        out += _rect(9.25, 0, 2.5, H, inner) + _rect(0, 8.75, W, 2.5, inner)
    return out


def _line(x1, y1, x2, y2, c, width) -> str:
    return (f'<line x1="{x1:g}" y1="{y1:g}" x2="{x2:g}" y2="{y2:g}" stroke="{c}" stroke-width="{width:g}" '
            'stroke-linecap="butt"/>')


def _diag(c, width, rising=True) -> str:
    return _line(0, H, W, 0, c, width) if rising else _line(0, 0, W, H, c, width)


def _stripes(c1, c2, n) -> str:
    return _h(*[(c1 if i % 2 == 0 else c2) for i in range(n)])


def _union() -> str:
    return (_bg("#012169") + _line(0, 0, W, H, "#FFFFFF", 4) + _line(W, 0, 0, H, "#FFFFFF", 4)
            + _line(0, 0, W, H, "#C8102E", 1.4) + _line(W, 0, 0, H, "#C8102E", 1.4)
            + _rect(12, 0, 6, H, "#FFFFFF") + _rect(0, 7, W, 6, "#FFFFFF")
            + _rect(13.2, 0, 3.6, H, "#C8102E") + _rect(0, 8.2, W, 3.6, "#C8102E"))


def _canton_union() -> str:
    return '<g transform="scale(0.5)">' + _union() + "</g>"


def _quarters(tl, tr, bl, br) -> str:
    return _rect(0, 0, 15, 10, tl) + _rect(15, 0, 15, 10, tr) + _rect(0, 10, 15, 10, bl) + _rect(15, 10, 15, 10, br)


# ---------------------------------------------------------------- flags
WHITE, BLACK = "#FFFFFF", "#000000"

_FLAGS: dict[str, str] = {
    "us": _stripes("#B22234", WHITE, 13) + _rect(0, 0, 12, 10.77, "#3C3B6E")
    + "".join(_circle(2 + 2.7 * i, 2 + 2.6 * j, 0.55, WHITE) for i in range(4) for j in range(3)),
    "gb": _union(),
    "gb-eng": _bg(WHITE) + _rect(13, 0, 4, H, "#CE1124") + _rect(0, 8, W, 4, "#CE1124"),
    "gb-sct": _bg("#005EB8") + _line(0, 0, W, H, WHITE, 3.4) + _line(W, 0, 0, H, WHITE, 3.4),
    "ca": _v("#D52B1E", WHITE, "#D52B1E", w=[1, 2, 1]) + _star(15, 10.4, 4.6, "#D52B1E", points=7, inner=0.55)
    + _rect(14.5, 12.5, 1, 3.5, "#D52B1E"),
    "br": _bg("#009C3B") + _poly("#FFDF00", (3, 10), (15, 2.2), (27, 10), (15, 17.8)) + _circle(15, 10, 4.7, "#002776")
    + _line(10.5, 9, 19.5, 11, WHITE, 0.8),
    "de": _h(BLACK, "#DD0000", "#FFCE00"),
    "gh": _h("#CE1126", "#FCD116", "#006B3F") + _star(15, 10.3, 3.2, BLACK),
    "pr": _stripes("#ED0000", WHITE, 5) + _tri("#0050F0", 13) + _star(4.6, 10.2, 2.7, WHITE),
    "tr": _bg("#E30A17") + _crescent(11, 10, 5, WHITE, "#E30A17", dx=0.26) + _star(17.6, 10, 2.5, WHITE, rotate=-18),
    "pk": _bg("#01411C") + _rect(0, 0, 7.5, H, WHITE) + _crescent(19, 10.6, 5.6, WHITE, "#01411C", dx=0.25, dy=-0.2)
    + _star(21.6, 7.4, 1.9, WHITE, rotate=15),
    "ae": _h("#00732F", WHITE, BLACK) + _rect(0, 0, 7.5, H, "#FF0000"),
    "in": _h("#FF9933", WHITE, "#138808") + _ring(15, 10, 2.5, "#000080", 0.7) + _circle(15, 10, 0.6, "#000080"),
    "ng": _v("#008751", WHITE, "#008751"),
    "fr": _v("#0055A4", WHITE, "#EF4135"),
    "it": _v("#009246", WHITE, "#CE2B37"),
    "ie": _v("#169B62", WHITE, "#FF883E"),
    "be": _v(BLACK, "#FDDA24", "#EF3340"),
    "nl": _h("#AE1C28", WHITE, "#21468B"),
    "ru": _h(WHITE, "#0039A6", "#D52B1E"),
    "es": _h("#AA151B", "#F1BF00", "#AA151B", w=[1, 2, 1]) + _rect(6.5, 7.5, 3, 5, "#AA151B"),
    "pt": _v("#006600", "#FF0000", w=[2, 3]) + _circle(12, 10, 3.6, "#FFE600") + _rect(10.4, 8, 3.2, 4, "#FF0000")
    + _rect(11.1, 8.7, 1.8, 2.6, WHITE),
    "mx": _v("#006847", WHITE, "#CE1126") + _circle(15, 10, 2.6, "#8C5A2B") + _circle(15, 10, 1.4, "#5C8A2B"),
    "co": _h("#FCD116", "#003893", "#CE1126", w=[2, 1, 1]),
    "ar": _h("#74ACDF", WHITE, "#74ACDF") + _circle(15, 10, 2.2, "#F6B40E"),
    "au": _bg("#012169") + _canton_union() + _star(7.5, 15, 2.6, WHITE, points=7)
    + "".join(_star(x, y, r, WHITE, points=7) for x, y, r in ((22.5, 4.2, 1.3), (26.5, 8.6, 1.3), (22.5, 16.4, 1.4),
                                                                (19, 9.4, 1.3), (24.5, 11.6, 0.8))),
    "nz": _bg("#012169") + _canton_union()
    + "".join(_star(x, y, r, WHITE) + _star(x, y, r * 0.7, "#C8102E") for x, y, r in
              ((22.5, 4.4, 1.7), (26, 8.8, 1.6), (22.5, 16, 1.8), (19.2, 9.6, 1.5))),
    "jm": _bg("#009B3A") + _poly(BLACK, (0, 0), (12.5, 10), (0, 20)) + _poly(BLACK, (30, 0), (17.5, 10), (30, 20))
    + _line(0, 0, W, H, "#FED100", 3) + _line(W, 0, 0, H, "#FED100", 3),
    "za": _h("#E03C31", "#001489") + _poly(WHITE, (0, 0), (4, 0), (13, 7), (30, 7), (30, 13), (13, 13), (4, 20), (0, 20))
    + _poly("#007749", (0, 1.8), (2.4, 0), (2.8, 0), (12, 8.4), (30, 8.4), (30, 11.6), (12, 11.6), (2.8, 20),
            (2.4, 20), (0, 18.2))
    + _poly("#FFB612", (0, 3.6), (8, 10), (0, 16.4)) + _poly(BLACK, (0, 5), (6.4, 10), (0, 15)),
    "jp": _bg(WHITE) + _circle(15, 10, 6, "#BC002D"),
    "kr": _bg(WHITE) + '<path d="M10.5 10a4.5 4.5 0 0 1 9 0Z" fill="#CD2E3A"/>'
    + '<path d="M10.5 10a4.5 4.5 0 0 0 9 0Z" fill="#0047A0"/>' + _circle(12.75, 10, 2.25, "#CD2E3A")
    + _circle(17.25, 10, 2.25, "#0047A0")
    + _line(4, 5.2, 7, 2.2, BLACK, 1.2) + _line(23, 2.2, 26, 5.2, BLACK, 1.2) + _line(4, 14.8, 7, 17.8, BLACK, 1.2)
    + _line(23, 17.8, 26, 14.8, BLACK, 1.2),
    "cn": _bg("#EE1C25") + _star(6, 6, 3.6, "#FFFF00")
    + "".join(_star(x, y, 1.1, "#FFFF00") for x, y in ((11, 2.4), (13, 4.6), (13, 7.6), (11, 9.8))),
    "ph": _h("#0038A8", "#CE1126") + _poly(WHITE, (0, 0), (17.3, 10), (0, 20)) + _circle(6, 10, 2.2, "#FCD116")
    + "".join(_star(x, y, 0.9, "#FCD116") for x, y in ((1.8, 2.6), (1.8, 17.4), (13.6, 10))),
    "eg": _h("#CE1126", WHITE, BLACK) + _circle(15, 10, 1.7, "#C09300"),
    "sa": _bg("#006C35") + _rect(8, 6.2, 14, 1.3, WHITE) + _rect(9.5, 8.5, 11, 1, WHITE)
    + _rect(8, 13, 14, 0.9, WHITE),
    "ke": _h(BLACK, WHITE, "#BB0000", WHITE, "#006600", w=[6, 1, 6, 1, 6])
    + '<ellipse cx="15" cy="10" rx="2.6" ry="5.6" fill="#BB0000" stroke="#000000" stroke-width="0.7"/>',
    "se": _nordic("#006AA7", "#FECC00"),
    "no": _nordic("#BA0C2F", WHITE, "#00205B"),
    "dk": _nordic("#C8102E", WHITE),
    "fi": _nordic(WHITE, "#002F6C"),
    "is": _nordic("#02529C", WHITE, "#DC1E35"),
    "ch": _bg("#DA291C") + _rect(13.25, 4.5, 3.5, 11, WHITE) + _rect(9.5, 8.25, 11, 3.5, WHITE),
    "pl": _h(WHITE, "#DC143C"),
    "ua": _h("#0057B7", "#FFD700"),
    "id": _h("#CE1126", WHITE),
    "at": _h("#C8102E", WHITE, "#C8102E"),
    "gr": _stripes("#0D5EAF", WHITE, 9) + _rect(0, 0, 11.1, 11.1, "#0D5EAF") + _rect(4.45, 0, 2.2, 11.1, WHITE)
    + _rect(0, 4.45, 11.1, 2.2, WHITE),
    "il": _bg(WHITE) + _rect(0, 2, W, 3, "#0038B8") + _rect(0, 15, W, 3, "#0038B8")
    + '<path d="M15 6.4 18.1 11.8H11.9Z M15 13.6 11.9 8.2H18.1Z" fill="none" stroke="#0038B8" stroke-width="0.8"/>',
    "do": _bg(WHITE) + _rect(0, 0, 13, 8, "#002D62") + _rect(17, 0, 13, 8, "#CE1126") + _rect(0, 12, 13, 8, "#CE1126")
    + _rect(17, 12, 13, 8, "#002D62"),
    "ht": _h("#00209F", "#D21034") + _rect(11, 7, 8, 6, WHITE) + _circle(15, 10, 1.6, "#016A16"),
    "tt": _bg("#DA1A35") + _line(4, 0, 26, 20, WHITE, 7) + _line(4, 0, 26, 20, BLACK, 4.6),
    "cu": _stripes("#002A8F", WHITE, 5) + _tri("#CF142B", 13) + _star(4.6, 10.2, 2.7, WHITE),
    "bd": _bg("#006A4E") + _circle(13.5, 10, 5.6, "#F42A41"),
    "ma": _bg("#C1272D") + '<polygon points="15,5.6 16.2,9.1 19.8,9.1 16.9,11.3 18,14.8 15,12.6 12,14.8 13.1,11.3 '
    '10.2,9.1 13.8,9.1" fill="none" stroke="#006233" stroke-width="0.9"/>',
    "ve": _h("#FFCC00", "#00247D", "#CF142B")
    + "".join(_circle(15 + 5 * math.cos(math.radians(a)), 11.6 - 4.2 * math.sin(math.radians(a)), 0.5, WHITE)
              for a in range(30, 151, 20)),
    "pe": _v("#D91023", WHITE, "#D91023"),
    "cl": _h(WHITE, "#D52B1E") + _rect(0, 0, 10, 10, "#0039A6") + _star(5, 5.2, 2.6, WHITE),
    "vn": _bg("#DA251D") + _star(15, 10.6, 6, "#FFFF00"),
    "th": _h("#A51931", WHITE, "#2D2A4A", WHITE, "#A51931", w=[1, 1, 2, 1, 1]),
    "sg": _h("#EF3340", WHITE) + _crescent(6, 5, 3.5, WHITE, "#EF3340", dx=0.32)
    + "".join(_star(x, y, 0.8, WHITE) for x, y in ((10.4, 2.6), (12, 4), (11.4, 6.2), (9.4, 6.2), (8.8, 4))),
    "et": _h("#078930", "#FCDD09", "#DA121A") + _circle(15, 10, 3.6, "#0F47AF")
    + '<polygon points="15,7.2 15.8,9.4 18.1,9.4 16.2,10.8 16.9,13 15,11.7 13.1,13 13.8,10.8 11.9,9.4 14.2,9.4" '
    'fill="none" stroke="#FCDD09" stroke-width="0.6"/>',
    "sn": _v("#00853F", "#FDEF42", "#E31B23") + _star(15, 10.4, 2.8, "#00853F"),
    "ci": _v("#F77F00", WHITE, "#009E60"),
    "cm": _v("#007A5E", "#CE1126", "#FCD116") + _star(15, 10.4, 2.8, "#FCD116"),
    "bs": _h("#00778B", "#FFC72C", "#00778B") + _tri(BLACK, 13),
    "bb": _v("#00267F", "#FFC726", "#00267F")
    + '<path d="M15 4.5V15.5M12 6.5c0 3.5 1.2 4.6 3 4.6s3-1.1 3-4.6" fill="none" stroke="#000000" stroke-width="1"/>',
    "ir": _h("#239F40", WHITE, "#DA0000") + _circle(15, 10, 1.8, "#DA0000"),
    "hu": _h("#CE2939", WHITE, "#477050"),
    "ro": _v("#002B7F", "#FCD116", "#CE1126"),
    "cz": _h(WHITE, "#D7141A") + _tri("#11457E", 15),
    "lb": _h("#ED1C24", WHITE, "#ED1C24", w=[1, 2, 1]) + _poly("#00A651", (15, 5.6), (19.6, 13.4), (10.4, 13.4)),
    "qa": _bg("#8A1538") + _poly(WHITE, (0, 0), (8, 0), *[(11 if i % 2 == 0 else 8, 1.11 * (i + 1)) for i in range(17)],
                                 (8, 20), (0, 20)),
    "ug": _h(BLACK, "#FCDC04", "#D90000", BLACK, "#FCDC04", "#D90000") + _circle(15, 10, 3.6, WHITE)
    + _circle(15, 10, 1.4, "#9CA69C"),
    "my": _stripes("#CC0001", WHITE, 14) + _rect(0, 0, 15, 11.43, "#010066")
    + _crescent(5.6, 5.7, 3.8, "#FFCC00", "#010066", dx=0.28) + _star(10.6, 5.7, 2.4, "#FFCC00", points=14, inner=0.45),
    "lk": _bg("#FFB700") + _rect(1, 1, 3.8, 18, "#00534E") + _rect(4.8, 1, 3.8, 18, "#FF7300")
    + _rect(9.6, 1, 19.4, 18, "#8D153A") + _circle(19.3, 10, 3, "#FFB700"),
    "af": _v(BLACK, "#D32011", "#007A36") + _ring(15, 10, 3.6, WHITE, 0.8),
    "dz": _v("#006233", WHITE) + _crescent(15.5, 10, 5, "#D21034", WHITE, dx=0.25) + _star(18, 10, 2.2, "#D21034"),
    "tn": _bg("#E70013") + _circle(15, 10, 5.2, WHITE) + _crescent(14.4, 10, 3.8, "#E70013", WHITE, dx=0.28)
    + _star(16.2, 10, 1.9, "#E70013", rotate=-18),
    "iq": _h("#CE1126", WHITE, BLACK) + _rect(10, 9, 2.2, 2, "#007A3D") + _rect(13.9, 9, 2.2, 2, "#007A3D")
    + _rect(17.8, 9, 2.2, 2, "#007A3D"),
    "jo": _h(BLACK, WHITE, "#007A3D") + _tri("#CE1126", 15) + _star(5.2, 10, 1.6, WHITE, points=7),
    "kw": _h("#007A3D", WHITE, "#CE1126") + _poly(BLACK, (0, 0), (7.5, 6.67), (7.5, 13.33), (0, 20)),
    "bh": _bg("#CE1126") + _poly(WHITE, (0, 0), (7, 0), *[(10 if i % 2 == 0 else 7, 2 * (i + 1)) for i in range(9)],
                                 (7, 20), (0, 20)),
    "om": _bg("#DB161B") + _rect(9, 0, 21, 6.67, WHITE) + _rect(9, 13.33, 21, 6.67, "#008000") + _circle(4, 4, 1.8, WHITE),
    "np": '<path d="M4 1 21 11.2H10.6L21 19H4Z" fill="#DC143C" stroke="#003893" stroke-width="1.2" '
    'stroke-linejoin="miter"/>' + _circle(8.4, 7.8, 1.3, WHITE) + _star(8.4, 15, 1.9, WHITE, points=12, inner=0.6),
    "tz": _poly("#1EB53A", (0, 0), (30, 0), (0, 20)) + _poly("#00A3DD", (30, 0), (30, 20), (0, 20))
    + _diag("#FCD116", 7.4) + _diag(BLACK, 5),
    "rw": _h("#00A1DE", "#FAD201", "#20603D", w=[2, 1, 1]) + _circle(24.5, 4.6, 2.2, "#FAD201"),
    "so": _bg("#4189DD") + _star(15, 10.5, 5.4, WHITE),
    "sl": _h("#1EB53A", WHITE, "#0072C6"),
    "lr": _stripes("#BF0A30", WHITE, 11) + _rect(0, 0, 9.1, 9.1, "#002868") + _star(4.55, 4.8, 2.8, WHITE),
    "gy": _bg("#009E49") + _poly(WHITE, (0, 0), (30, 10), (0, 20)) + _poly("#FCD116", (0, 1.3), (27, 10), (0, 18.7))
    + _poly(BLACK, (0, 0), (15, 10), (0, 20)) + _poly("#CE1126", (0, 1.6), (12.8, 10), (0, 18.4)),
    "hn": _h("#0073CF", WHITE, "#0073CF")
    + "".join(_star(x, y, 0.9, "#0073CF") for x, y in ((15, 10), (11.5, 8.6), (11.5, 11.4), (18.5, 8.6), (18.5, 11.4))),
    "gt": _v("#4997D0", WHITE, "#4997D0") + _ring(15, 10, 2.6, "#5C8A2B", 0.9),
    "sv": _h("#0F47AF", WHITE, "#0F47AF") + _ring(15, 10, 2.2, "#C8A400", 0.8),
    "cr": _h("#002B7F", WHITE, "#CE1126", WHITE, "#002B7F", w=[1, 1, 2, 1, 1]),
    "pa": _quarters(WHITE, "#DA121A", "#072357", WHITE) + _star(7.5, 5.2, 2.4, "#072357") + _star(22.5, 15.2, 2.4, "#DA121A"),
    "ec": _h("#FFDD00", "#034EA2", "#ED1C24", w=[2, 1, 1]) + _circle(15, 9, 2.3, "#8C6D2C"),
    "bo": _h("#D52B1E", "#F9E300", "#007934"),
    "py": _h("#D52B1E", WHITE, "#0038A8") + _ring(15, 10, 2, "#0038A8", 0.6),
    "uy": _stripes(WHITE, "#0038A8", 9) + _rect(0, 0, 11.1, 11.1, WHITE) + _star(5.55, 5.55, 3.4, "#FCD116", points=16,
                                                                               inner=0.6),
    "lu": _h("#EF3340", WHITE, "#00A3E0"),
    "ee": _h("#0072CE", BLACK, WHITE),
    "lt": _h("#FDB913", "#006A44", "#C1272D"),
    "lv": _h("#9E3039", WHITE, "#9E3039", w=[2, 1, 2]),
    "bg": _h(WHITE, "#00966E", "#D62612"),
    "hr": _h("#FF0000", WHITE, "#171796") + _rect(12.5, 5.5, 5, 6.5, "#FF0000")
    + "".join(_rect(12.5 + 1.25 * i, 5.5 + 1.3 * j, 1.25, 1.3, WHITE) for i in range(4) for j in range(5) if (i + j) % 2),
    "rs": _h("#C6363C", "#0C4076", WHITE) + _rect(8, 5, 4, 6, "#C6363C") + _rect(9.4, 5.6, 1.2, 4.8, WHITE),
    "si": _h(WHITE, "#005DA4", "#ED1C24") + '<path d="M7 4.5h5v4.5a2.5 2.5 0 0 1-5 0Z" fill="#005DA4" stroke="#ED1C24"'
    ' stroke-width="0.6"/>',
    "sk": _h(WHITE, "#0B4EA2", "#EE1C25") + '<path d="M7 5h6.4v5.4a3.2 3.2 0 0 1-6.4 0Z" fill="#EE1C25" stroke="#FFFFFF"'
    ' stroke-width="0.7"/>' + _rect(9.7, 6, 1, 6, WHITE) + _rect(8.4, 7.6, 3.6, 0.9, WHITE),
    "ml": _v("#14B53A", "#FCD116", "#CE1126"),
    "gn": _v("#CE1126", "#FCD116", "#009460"),
    "td": _v("#002664", "#FECB00", "#C60C30"),
    "ga": _h("#009E60", "#FCD116", "#3A75C4"),
    "bj": _h("#FCD116", "#E8112D") + _rect(0, 0, 12, H, "#008751"),
    "bf": _h("#EF2B2D", "#009E49") + _star(15, 10.3, 3, "#FCD116"),
    "ne": _h("#E05206", WHITE, "#0DB02B") + _circle(15, 10, 2.1, "#E05206"),
    "bw": _bg("#75AADB") + _rect(0, 7, W, 6, WHITE) + _rect(0, 8.2, W, 3.6, BLACK),
    "zm": _bg("#198A00") + _rect(18, 8, 4, 12, "#DE2010") + _rect(22, 8, 4, 12, BLACK) + _rect(26, 8, 4, 12, "#EF7D00")
    + _circle(24, 4.5, 1.6, "#EF7D00"),
    "zw": _h("#006400", "#FFD200", "#D40000", BLACK, "#D40000", "#FFD200", "#006400")
    + _poly(BLACK, (0, 0), (11.5, 10), (0, 20)) + _poly(WHITE, (0, 0.9), (10.4, 10), (0, 19.1))
    + _star(4.4, 10, 2.4, "#D40000"),
    "na": _poly("#003580", (0, 0), (30, 0), (0, 20)) + _poly("#009543", (30, 0), (30, 20), (0, 20))
    + _diag(WHITE, 7) + _diag("#D21034", 5) + _star(5.4, 5, 2.6, "#FFCE00", points=12, inner=0.6),
    "ao": _h("#CC092F", BLACK) + _ring(15, 10, 2.6, "#FFCB00", 0.9) + _line(13, 12.5, 17.5, 7.5, "#FFCB00", 0.9),
    "mz": _h("#007168", BLACK, "#FCE100") + _rect(0, 6.4, W, 0.8, WHITE) + _rect(0, 12.8, W, 0.8, WHITE)
    + _tri("#D21034", 12) + _star(4.2, 10, 2.4, "#FCE100"),
    "cg": _poly("#009543", (0, 0), (30, 0), (0, 20)) + _poly("#DC241F", (30, 0), (30, 20), (0, 20)) + _diag("#FBDE4A", 6),
    "ye": _h("#CE1126", WHITE, BLACK),
    "sy": _h("#CE1126", WHITE, BLACK) + _star(11, 10, 1.9, "#007A3D") + _star(19, 10, 1.9, "#007A3D"),
    "kz": _bg("#00AFCA") + _star(15, 9, 4.6, "#FEC50C", points=16, inner=0.72) + _circle(15, 9, 2.8, "#FEC50C")
    + _rect(1.5, 1, 1.4, 18, "#FEC50C"),
    "uz": _h("#0099B5", WHITE, "#1EB53A") + _rect(0, 6.4, W, 0.7, "#CE1126") + _rect(0, 12.9, W, 0.7, "#CE1126")
    + _crescent(4.4, 3.4, 2.2, WHITE, "#0099B5", dx=0.35),
    "tw": _bg("#FE0000") + _rect(0, 0, 15, 10, "#000095") + _star(7.5, 5, 3.4, WHITE, points=12, inner=0.6)
    + _circle(7.5, 5, 1.6, "#000095") + _circle(7.5, 5, 1.2, WHITE),
    "hk": _bg("#DE2910") + "".join(
        f'<ellipse cx="{15 + 2.6 * math.cos(math.radians(-90 + 72 * i)):.2f}" '
        f'cy="{10 + 2.6 * math.sin(math.radians(-90 + 72 * i)):.2f}" rx="1.6" ry="2.6" '
        f'transform="rotate({72 * i} {15 + 2.6 * math.cos(math.radians(-90 + 72 * i)):.2f} '
        f'{10 + 2.6 * math.sin(math.radians(-90 + 72 * i)):.2f})" fill="#FFFFFF"/>' for i in range(5)),
    "kh": _h("#032EA1", "#E00025", "#032EA1", w=[1, 2, 1]) + _rect(10.5, 9, 9, 4, WHITE)
    + _poly(WHITE, (12, 9), (13, 6.5), (14, 9)) + _poly(WHITE, (14, 9), (15, 5.5), (16, 9))
    + _poly(WHITE, (16, 9), (17, 6.5), (18, 9)),
    "mm": _h("#FECB00", "#34B233", "#EA2839") + _star(15, 10.8, 6.2, WHITE),
    "la": _h("#CE1126", "#002868", "#CE1126", w=[1, 2, 1]) + _circle(15, 10, 4, WHITE),
    "mn": _v("#C4272F", "#015197", "#C4272F") + _circle(5, 5.5, 1.3, "#F9CF02") + _rect(3.8, 8, 2.4, 7, "#F9CF02"),
    "am": _h("#D90012", "#0033A0", "#F2A800"),
    "ge": _bg(WHITE) + _rect(13, 0, 4, H, "#FF0000") + _rect(0, 8, W, 4, "#FF0000")
    + "".join(_rect(x - 0.5, y - 1.6, 1, 3.2, "#FF0000") + _rect(x - 1.6, y - 0.5, 3.2, 1, "#FF0000")
              for x, y in ((6.5, 4), (23.5, 4), (6.5, 16), (23.5, 16))),
    "az": _h("#00B5E2", "#EF3340", "#509E2F") + _crescent(14.2, 10, 2.8, WHITE, "#EF3340", dx=0.3)
    + _star(17.6, 10, 1.4, WHITE, points=8),
    "by": _h("#C8313E", "#4AA657", w=[2, 1]) + _rect(0, 0, 3.4, H, WHITE)
    + "".join(_poly("#C8313E", (1.7, y), (2.9, y + 1.25), (1.7, y + 2.5), (0.5, y + 1.25)) for y in range(0, 20, 3)),
    "md": _v("#0046AE", "#FFD200", "#CC092F") + _rect(13.4, 7, 3.2, 5, "#8C5A2B") + _circle(15, 7, 1.2, "#8C5A2B"),
    "mc": _h("#CE1126", WHITE),
    "mt": _v(WHITE, "#CF142B") + _rect(2.4, 1.6, 3.2, 1.1, "#A0A0A0") + _rect(3.45, 0.55, 1.1, 3.2, "#A0A0A0"),
    "cy": _bg(WHITE) + '<path d="M8 8.5c3-1.5 6.5-2.6 13-3.8-1.2 1.6-3.4 3.6-6.4 4.4-2 .6-4.4.4-6.6-.6Z" fill="#D57800"/>'
    + '<path d="M11 14.5c1.6 1.2 2.8 1.4 4 1.4s2.4-.2 4-1.4" fill="none" stroke="#4E5B31" stroke-width="1"/>',
    "al": _bg("#E41E20") + '<path d="M15 4.5 17.2 6.6 21 6 19 9 21.5 11.5 18 12 17 15.5H13L12 12 8.5 11.5 11 9 9 6 '
    '12.8 6.6Z" fill="#000000"/>',
    "mk": _bg("#D20000") + _line(0, 0, 30, 20, "#FFE600", 2.2) + _line(30, 0, 0, 20, "#FFE600", 2.2)
    + _rect(13.5, 0, 3, H, "#FFE600") + _rect(0, 8.5, W, 3, "#FFE600") + _circle(15, 10, 3.4, "#D20000")
    + _circle(15, 10, 2.6, "#FFE600"),
    "ba": _bg("#002395") + _poly("#FECB00", (8, 0), (22, 0), (22, 20))
    + "".join(_star(6.5 + 2.1 * i, 0.4 + 3 * i, 0.9, WHITE) for i in range(7)),
    "xk": _bg("#244AA5") + '<path d="M11 8.5 14 7l2.5.5L19.5 8 20 11l-2 3.5-3 1-2.5-2-2-2Z" fill="#D0A650"/>'
    + "".join(_star(15 + 6 * math.cos(math.radians(a)), 7.6 - 2.6 * math.sin(math.radians(a)), 0.75, WHITE)
              for a in range(30, 151, 24)),
    "ni": _h("#0067C6", WHITE, "#0067C6") + _poly("#5AA7E6", (15, 7.6), (17.4, 12), (12.6, 12)),
    "bz": _bg("#171696") + _rect(0, 0, W, 2, "#CE1126") + _rect(0, 18, W, 2, "#CE1126") + _circle(15, 10, 5, WHITE)
    + _ring(15, 10, 4.2, "#2E8B57", 0.9),
    "sr": _h("#377E3F", WHITE, "#B40A2D", WHITE, "#377E3F", w=[2, 1, 4, 1, 2]) + _star(15, 10.3, 3.2, "#ECC81D"),
    "gd": _bg("#CE1126") + _poly("#FCD116", (2.5, 2.5), (27.5, 2.5), (15, 10)) + _poly("#FCD116", (2.5, 17.5),
                                                                                      (27.5, 17.5), (15, 10))
    + _poly("#007A5E", (2.5, 2.5), (15, 10), (2.5, 17.5)) + _poly("#007A5E", (27.5, 2.5), (15, 10), (27.5, 17.5))
    + _circle(15, 10, 2.4, "#CE1126") + _star(15, 10, 1.6, "#FCD116"),
    "lc": _bg("#66CCFF") + _poly(WHITE, (8.5, 17.5), (15, 2.5), (21.5, 17.5))
    + _poly(BLACK, (10, 17.5), (15, 5), (20, 17.5)) + _poly("#FCD116", (8.5, 17.5), (15, 10.5), (21.5, 17.5)),
    "ag": _bg("#CE1126") + _poly(BLACK, (0, 0), (30, 0), (15, 20)) + _circle(15, 7, 3.6, "#FCD116")
    + _poly(BLACK, (0, 0), (30, 0), (30, 7), (0, 7)) + _poly("#CE1126", (0, 0), (15, 20), (0, 20))
    + _poly("#CE1126", (30, 0), (30, 20), (15, 20)) + _poly("#0072C6", (5.25, 7), (24.75, 7), (20.25, 13), (9.75, 13))
    + _poly(WHITE, (9.75, 13), (20.25, 13), (15, 20)) + _rect(0, 0, 4, 7, "#CE1126") + _rect(26, 0, 4, 7, "#CE1126")
    + _poly("#CE1126", (4, 0), (4, 5.33), (0, 0)),
    "dm": _bg("#006B3F") + _rect(12, 0, 6, H, "#FCD116") + _rect(0, 7, W, 6, "#FCD116") + _rect(14, 0, 2, H, BLACK)
    + _rect(0, 9, W, 2, BLACK) + _rect(16, 0, 2, H, WHITE) + _rect(0, 11, W, 2, WHITE) + _circle(15, 10, 4, "#D41C30"),
    "pg": _poly(BLACK, (0, 0), (0, 20), (30, 20)) + _poly("#CE1126", (0, 0), (30, 0), (30, 20))
    + "".join(_star(x, y, 0.9, WHITE) for x, y in ((6, 11), (9, 13.5), (6, 16.5), (3.6, 14), (7.4, 14.8)))
    + _circle(20, 6, 2, "#FCD116"),
    "fj": _bg("#68BFE5") + _canton_union() + _rect(19.5, 6, 6, 7, WHITE) + _rect(19.5, 6, 6, 2, "#CE1126")
    + _rect(22, 8, 1, 5, "#CE1126"),
    "ws": _bg("#CE1126") + _rect(0, 0, 15, 10, "#002B7F")
    + "".join(_star(x, y, r, WHITE) for x, y, r in ((7.5, 2.3, 1.2), (4.6, 5, 1.2), (10.3, 4.6, 1.2), (7.5, 8, 1.4))),
    "to": _bg("#C10000") + _rect(0, 0, 12, 8.6, WHITE) + _rect(5.1, 1.4, 1.8, 5.8, "#C10000")
    + _rect(3.1, 3.4, 5.8, 1.8, "#C10000"),
    "ly": _h("#E70013", BLACK, "#239E46", w=[1, 2, 1]) + _crescent(14.2, 10, 2.8, WHITE, BLACK, dx=0.3)
    + _star(17.4, 10, 1.4, WHITE),
    "sd": _h("#D21034", WHITE, BLACK) + _tri("#007229", 10),
    "ss": _h(BLACK, WHITE, "#DA121A", WHITE, "#078930", w=[6, 1, 6, 1, 6]) + _tri("#0F47AF", 13)
    + _star(4.4, 10, 2.4, "#FCDD09"),
    "er": _poly("#12AD2B", (0, 0), (30, 0), (30, 10)) + _poly("#4189DD", (0, 20), (30, 20), (30, 10))
    + _poly("#EA0437", (0, 0), (30, 10), (0, 20)) + _ring(7.6, 10, 3, "#FFC726", 0.9),
    "dj": _h("#6AB2E7", "#12AD2B") + _tri(WHITE, 13) + _star(4.6, 10, 2.2, "#D7141A"),
    "mg": _rect(10, 0, 20, 10, "#FC3D32") + _rect(10, 10, 20, 10, "#007E3A") + _rect(0, 0, 10, H, WHITE),
    "mu": _h("#EB2336", "#141A6B", "#FFD500", "#00A551"),
    "mw": _h(BLACK, "#CE1126", "#339E35") + _circle(15, 6.6, 3, "#CE1126")
    + "".join(_line(15, 6.6, 15 + 4.4 * math.cos(math.radians(a)), 6.6 - 4.4 * math.sin(math.radians(a)), "#CE1126",
                    0.6) for a in range(0, 181, 20)) + _rect(0, 6.6, W, 0.1, BLACK),
    "ls": _h("#00209F", WHITE, "#009543", w=[3, 4, 3]) + '<path d="M15 6.4 18.6 12.6H11.4Z" fill="#000000"/>',
    "sz": _h("#3E5EB9", "#FFD900", "#B10C0C", "#FFD900", "#3E5EB9", w=[3, 1, 7, 1, 3])
    + '<ellipse cx="15" cy="10" rx="5" ry="2.4" fill="#FFFFFF" stroke="#000000" stroke-width="0.6"/>'
    + '<path d="M15 7.6a5 2.4 0 0 1 0 4.8 5 2.4 0 0 1 0-4.8" fill="#000000"/>',
    "gm": _h("#CE1126", WHITE, "#0C1C8C", WHITE, "#3A7728", w=[6, 1, 4, 1, 6]),
    "tg": _stripes("#006A4E", "#FFCE00", 5) + _rect(0, 0, 12, 12, "#D21034") + _star(6, 6.2, 3.4, WHITE),
    "cv": _bg("#003893") + _rect(0, 10, W, 1.67, WHITE) + _rect(0, 11.67, W, 1.67, "#CF2027")
    + _rect(0, 13.33, W, 1.67, WHITE)
    + "".join(_star(11 + 4.2 * math.cos(math.radians(36 * i)), 12.5 + 4.2 * math.sin(math.radians(36 * i)), 0.7,
                    "#F7D116") for i in range(10)),
    "mv": _bg("#D21034") + _rect(7, 5, 16, 10, "#007E3A") + _crescent(15.6, 10, 3, WHITE, "#007E3A", dx=0.3),
    "bt": _poly("#FFD520", (0, 0), (30, 0), (0, 20)) + _poly("#FF4E12", (30, 0), (30, 20), (0, 20))
    + '<path d="M8 13c2-3 5-1 7-4s5-2 7-1c-1 2-3 3-5 3s-3 2-5 3-3 0-4-1Z" fill="#FFFFFF"/>',
    "bn": _bg("#F7E017") + _poly(WHITE, (0, 4), (0, 8.5), (30, 16), (30, 11.5)) + _poly(BLACK, (0, 8.5), (0, 12),
                                                                                       (30, 19.5), (30, 16))
    + _circle(15, 10, 2.8, "#CF1126"),
    "kp": _h("#024FA2", WHITE, "#ED1C27", WHITE, "#024FA2", w=[3, 1, 12, 1, 3]) + _circle(10.5, 10, 3.6, WHITE)
    + _star(10.5, 10.2, 3.3, "#ED1C27"),
    "kg": _bg("#E8112D") + _star(15, 10, 5.4, "#FFEF00", points=20, inner=0.7) + _circle(15, 10, 2.8, "#E8112D")
    + _circle(15, 10, 2, "#FFEF00"),
    "tj": _h("#CC0000", WHITE, "#006600", w=[2, 3, 2]) + _poly("#F8C300", (12.5, 11), (13.5, 8.6), (15, 10), (16.5, 8.6),
                                                                (17.5, 11)),
    "tm": _bg("#00843D") + _rect(4, 0, 5, H, "#D22630")
    + "".join(_circle(6.5, 2.5 + 3.75 * i, 1.1, "#FFC836") for i in range(5))
    + _crescent(14.5, 5, 2.6, WHITE, "#00843D", dx=0.32),
    "ad": _v("#10069F", "#FEDF00", "#D50032", w=[8, 9, 8]) + _rect(13, 7, 4, 5, "#D50032")
    + _rect(13.6, 7.6, 2.8, 3.8, "#FEDF00"),
    "li": _h("#002B7F", "#CE1126") + _poly("#FFD83D", (5, 6.4), (5.6, 3.2), (7.5, 4.8), (9.4, 3.2), (10, 6.4)),
    "sm": _h(WHITE, "#5EB6E4") + _rect(13.4, 7, 3.2, 6, "#D0A650") + _rect(14.2, 8.2, 1.6, 2.4, "#5EB6E4"),
    "me": _bg("#D4AF37") + _rect(1, 1, 28, 18, "#C40308") + _circle(15, 10, 3.4, "#D4AF37")
    + _rect(13.5, 8.5, 3, 3, "#1D5E91"),
    "va": _v("#FFE000", WHITE) + _line(20.5, 7, 24.5, 13, "#D0A650", 1) + _line(24.5, 7, 20.5, 13, "#A9A9A9", 1),
    "ps": _h(BLACK, WHITE, "#007A3D") + _tri("#CE1126", 12),
}

FLAG_CODES = frozenset(_FLAGS)


def flag_svg(code: str | None) -> bytes | None:
    """Full SVG for a flag code (30 x 20 viewBox), or None when no flag is drawn for it."""
    body = _FLAGS.get((code or "").lower())
    if body is None:
        return None
    return ('<svg xmlns="http://www.w3.org/2000/svg" width="30" height="20" viewBox="0 0 30 20">'
            + body + "</svg>").encode("utf-8")
