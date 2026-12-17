"""logo.py: draws the mark -- a lighthouse at night on a rounded square of sky (the gatherer): an octagonal tower of
yellow brick, after Split Rock's, at the edge of a sheer cliff, pines behind it; and the three robot agents (sky, pink,
teal) out at sea, each at the bow of a sailboat of its own (the hull and pennant in its colour), an app on its cream
sail, the lighthouse's beam sweeping out over the sea above them -- with the avatars' own kit
(avatars/kit.py: its palette, its kawaii face), and writes it where it is used:

- frontend/compositor/src/app/logo.ts, between /*LOGO*/ and /*/LOGO*/: the mark in the page's top bar (the App draws it:
  src/app/Chrome.tsx); it brings its own sky, so it is the same on the light and dark themes, and a frame in the robots'
  colours round it, so it stands apart from a bar as dark as it;
- frontend/compositor/index.html, between <!--FAVICON--> and <!--/FAVICON-->: the same, framed, as the page's icon;
- frontend/compositor/public/icons/lighthouse.svg: that icon, as a file;
- the app's icon, the sky the icon itself (no frame: the Dock's own edge is its), as pictures (PNG, drawn by a headless Chrome: $CHROME, else where it is
  installed): frontend/compositor/public/icons/, what the page's manifest names -- the icon a browser installs the page as an app
  with, as Chrome's "Install" does, and puts in the Dock or the task bar -- and frontend/desktop/icon.png, the desktop app's
  in the Dock, drawn as a macOS app's icon is (its rounded square inset, a shadow under it), with frontend/desktop/icon.icns,
  the same as its bundle's icon file (made by macOS's iconutil).

    python3 frontend/packages/ui/art/logo.py
"""

import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
from urllib.parse import quote

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "avatars"))
from kit import CREAM, P, face, shine  # noqa: E402

ROOT = os.path.join(HERE, "..", "..", "..", "..")
PAGE = os.path.join(ROOT, "frontend", "compositor", "index.html")
MARK = os.path.join(ROOT, "frontend", "compositor", "src", "app", "logo.ts")
ICON = os.path.join(ROOT, "frontend", "compositor", "public", "icons", "lighthouse.svg")
ICONS = os.path.join(ROOT, "frontend", "compositor", "public", "icons")
DESKTOP_ICON = os.path.join(ROOT, "frontend", "desktop", "icon.png")
DESKTOP_ICNS = os.path.join(ROOT, "frontend", "desktop", "icon.icns")

# the app's icons (the server's manifest names each, api/page.py): (file, how it is drawn, its size in pixels) --
# "tile", the sky to the canvas's edges, its corners rounded, for where an icon is shown as it is; "full", the sky square
# to its edges, the galaxy inside the middle 80% every mask keeps (a "maskable" icon: Chrome on macOS cuts it to the
# Dock's rounded square, Safari to its own)
APP_ICONS = [("lighthouse-192.png", "tile", 192), ("lighthouse-512.png", "tile", 512), ("lighthouse-maskable-192.png", "full", 192),
             ("lighthouse-maskable-512.png", "full", 512), ("apple-touch-icon.png", "full", 180)]

f = lambda v: f"{v:.2f}".rstrip("0").rstrip(".")  # noqa: E731

NIGHT = "#1c1f48"  # the cut round the lighthouse, each robot and boat, so it stands apart from what is behind it
YELLOW, PURPLE, BLUE = P("yellow"), P("purple"), P("blue")
SEA = 40  # the horizon: the sea's top
ROUNDED = '<rect x=".5" y=".5" width="63" height="63" rx="14"/>'  # the sky's shape, as an app's icon is
SQUARE = '<rect width="64" height="64"/>'  # the sky to the edges, for a mask to cut


def robot(hue, kind):
    """A robot on the avatars' 64x64 canvas, no circle: its antenna, head, ear bolts, a cream screen, the face on it; and
    where its antenna's bulb is."""
    p, s = P(hue), []
    if kind == "box":  # a square head
        s.append(f'<path d="M32 13.5 V7.5" stroke="{p.dark}" stroke-width="2.4" stroke-linecap="round"/>')
        s.append(f'<circle cx="32" cy="6.6" r="3.6" fill="{p.light}" stroke="{p.dark}" stroke-width="1.6"/>')
        s.append(f'<rect x="5.5" y="27" width="7" height="13" rx="3" fill="{p.dark}"/>'
                 f'<rect x="51.5" y="27" width="7" height="13" rx="3" fill="{p.dark}"/>')
        s.append(f'<rect x="10" y="13" width="44" height="40" rx="13" fill="{p.main}"/>')
        s.append(shine(19, 18.5, 4.6, 2.3))
        s.append(f'<rect x="16" y="22" width="32" height="24" rx="9" fill="{CREAM}"/>')
        s.append(face(32, 32.5, gap=7.6, r=2.6, cheek_dx=10.4, cheek_dy=4.2, mouth_dy=4))
        bulb = (32, 6.6)
    elif kind == "dome":  # a round head
        s.append(f'<path d="M32 14 V8" stroke="{p.dark}" stroke-width="2.4" stroke-linecap="round"/>')
        s.append(f'<circle cx="32" cy="6.6" r="3.6" fill="{p.light}" stroke="{p.dark}" stroke-width="1.6"/>')
        s.append(f'<ellipse cx="9.5" cy="34" rx="4" ry="6.5" fill="{p.dark}"/>'
                 f'<ellipse cx="54.5" cy="34" rx="4" ry="6.5" fill="{p.dark}"/>')
        s.append(f'<ellipse cx="32" cy="34" rx="23" ry="21" fill="{p.main}"/>')
        s.append(shine(20, 21, 5, 2.4))
        s.append(f'<ellipse cx="32" cy="35.5" rx="16.5" ry="12.5" fill="{CREAM}"/>')
        s.append(face(32, 34.5, gap=7, r=2.6, cheek_dx=10.2, cheek_dy=4, mouth_dy=4))
        bulb = (32, 6.6)
    else:  # "tv": a wide head, a short antenna on a little base, a cat's mouth
        s.append(f'<path d="M32 11 V6.6" stroke="{p.dark}" stroke-width="2.6" stroke-linecap="round"/>')
        s.append(f'<circle cx="32" cy="5.2" r="3.9" fill="{p.light}" stroke="{p.dark}" stroke-width="1.6"/>')
        s.append(f'<rect x="27.5" y="9.6" width="9" height="3.6" rx="1.5" fill="{p.dark}"/>')
        s.append(f'<circle cx="7.5" cy="34" r="4.2" fill="{p.dark}"/><circle cx="56.5" cy="34" r="4.2" fill="{p.dark}"/>')
        s.append(f'<rect x="8" y="12" width="48" height="42" rx="15" fill="{p.main}"/>')
        s.append(shine(18, 17.5, 4.6, 2.3))
        s.append(f'<rect x="15" y="22" width="34" height="25" rx="10" fill="{CREAM}"/>')
        s.append(face(32, 33, gap=8, r=2.6, cheek_dx=11, cheek_dy=4.2, mouth_dy=4, mouth="w"))
        bulb = (32, 5.2)
    return "".join(s), bulb


def silhouette(body):
    """`body` as a silhouette in the night's colour, a little fatter: drawn under it, it parts it from what is behind."""
    plain = re.sub(r' (?:fill|stroke|stroke-width|stroke-linecap|stroke-linejoin|opacity)="[^"]*"', "", body)
    return re.sub(r"<(path|circle|ellipse|rect)\b",
                  rf'<\1 fill="{NIGHT}" stroke="{NIGHT}" stroke-width="6" stroke-linejoin="round" stroke-linecap="round"',
                  plain)


def tower(cx, base, h, w0, w1, defs):
    """The lighthouse, after Split Rock's: an octagonal tower of yellow brick tapering up `h` from `base` (its edges, a
    shade down its right, a door and a window), a gallery, the lantern room glowing, a dome and on top the vent ball.
    Returns its glow (drawn behind everything), the tower, and the lamp (the lantern room's middle, its beam's start)."""
    top = base - h
    lr = top - 4.2  # the lantern room's top
    body = (f'M{f(cx - w0 / 2)} {f(base)} L{f(cx - w1 / 2)} {f(top)} L{f(cx + w1 / 2)} {f(top)} '
            f'L{f(cx + w0 / 2)} {f(base)}Z')
    defs.append(f'<clipPath id="logo-tower"><path d="{body}"/></clipPath>'
                f'<radialGradient id="logo-glow"><stop offset="0" stop-color="#fff7da" stop-opacity=".95"/>'
                f'<stop offset=".35" stop-color="{YELLOW.light}" stop-opacity=".45"/>'
                f'<stop offset="1" stop-color="{YELLOW.light}" stop-opacity="0"/></radialGradient>')
    glow = f'<circle cx="{f(cx)}" cy="{f(lr + 2)}" r="9" fill="url(#logo-glow)"/>'
    edges = "".join(f'<path d="M{f(cx + k * w0 * .2)} {f(base)} L{f(cx + k * w1 * .2)} {f(top)}" stroke="#000" '
                    'stroke-width=".35" opacity=".18"/>' for k in (-1, 1))
    s = (f'<path d="{body}" fill="{NIGHT}" stroke="{NIGHT}" stroke-width="2.2" stroke-linejoin="round"/>'
         f'<rect x="{f(cx - w1 / 2 - 1.6)}" y="{f(lr - 1.2)}" width="{f(w1 + 3.2)}" height="{f(top - lr + 2)}" rx="1.2" '
         f'fill="{NIGHT}"/>'
         f'<path d="M{f(cx)} {f(lr - 1)} V{f(lr - 4.4)}" stroke="{NIGHT}" stroke-width="2.2" stroke-linecap="round"/>'
         f'<path d="{body}" fill="#f3c76b"/><g clip-path="url(#logo-tower)">{edges}'
         f'<rect x="{f(cx + w0 * .12)}" y="{f(top)}" width="{f(w0)}" height="{f(h)}" fill="#000" opacity=".12"/>'
         f'<rect x="{f(cx - .9)}" y="{f(base - 3.2)}" width="1.8" height="3.2" rx=".9" fill="{NIGHT}"/>'
         f'<rect x="{f(cx - .5)}" y="{f(top + h * .38)}" width="1" height="1.4" rx=".3" fill="{NIGHT}" opacity=".8"/></g>'
         f'<rect x="{f(cx - w1 / 2 - .9)}" y="{f(top - 1)}" width="{f(w1 + 1.8)}" height="1.3" rx=".5" fill="{NIGHT}"/>'
         f'<rect x="{f(cx - w1 / 2 + .4)}" y="{f(lr + .4)}" width="{f(w1 - .8)}" height="{f(top - lr - 1.3)}" rx=".8" '
         'fill="#fff4c7"/>'
         f'<path d="M{f(cx - w1 / 2 + .4)} {f(lr + .4)} H{f(cx + w1 / 2 - .4)}" stroke="{NIGHT}" stroke-width=".5"/>'
         f'<path d="M{f(cx)} {f(lr + .4)} V{f(top - 1)}" stroke="{NIGHT}" stroke-width=".4" opacity=".7"/>'
         f'<path d="M{f(cx - w1 / 2)} {f(lr + .6)} Q{f(cx)} {f(lr - 3)} {f(cx + w1 / 2)} {f(lr + .6)}Z" fill="{NIGHT}"/>'
         f'<path d="M{f(cx)} {f(lr - 1.2)} V{f(lr - 4)}" stroke="{NIGHT}" stroke-width=".8" stroke-linecap="round"/>'
         f'<circle cx="{f(cx)}" cy="{f(lr - 4.6)}" r="1.4" fill="{YELLOW.light}" stroke="{YELLOW.dark}" stroke-width=".6"/>')
    return glow, s, (cx, lr + 2)


def beam(x, y, defs, angle=-6, length=60, spread=6, ident="logo-beam"):
    """The lighthouse's beam from its lamp at (`x`, `y`): a wedge `spread` degrees either side of `angle` (degrees, 0 to
    the right, up positive), `length` long, pale at the lamp and fading out. `ident`: its gradient's id."""
    a, s = math.radians(angle), math.radians(spread)
    x1, y1 = x + length * math.cos(a - s), y - length * math.sin(a - s)
    x2, y2 = x + length * math.cos(a + s), y - length * math.sin(a + s)
    defs.append(f'<linearGradient id="{ident}" gradientUnits="userSpaceOnUse" x1="{f(x)}" y1="{f(y)}" '
                f'x2="{f((x1 + x2) / 2)}" y2="{f((y1 + y2) / 2)}"><stop offset="0" stop-color="#fff7da" stop-opacity=".55"/>'
                f'<stop offset="1" stop-color="{YELLOW.light}" stop-opacity="0"/></linearGradient>')
    return f'<path d="M{f(x)} {f(y)} L{f(x1)} {f(y1)} L{f(x2)} {f(y2)}Z" fill="url(#{ident})"/>'


def pine(x, base, h):
    """A pine: three stacked triangles in a dark green on a little trunk."""
    tiers = ((base - h * .15, h * .62, h * .5), (base - h * .42, h * .48, h * .45), (base - h * .66, h * .34, h * .36))
    return (f'<rect x="{f(x - .35)}" y="{f(base - h * .2)}" width=".7" height="{f(h * .2)}" fill="#2a1f2a"/>'
            + "".join(f'<path d="M{f(x - w / 2)} {f(y)} L{f(x)} {f(y - hh)} L{f(x + w / 2)} {f(y)}Z" fill="#1f4a44"/>'
                      for y, w, hh in tiers))


def cliff(top, edge, defs):
    """A sheer cliff from the left out to `edge`, its top at `top`: the rock wall with streaks down it, grass along its top,
    foam at its foot; and the pines behind it. Its rock runs well past the canvas's left and foot, so a smaller mark (an
    inset) still meets them. Returns (the pines, the cliff)."""
    defs.append('<linearGradient id="logo-rock" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#5a5486"/>'
                '<stop offset="1" stop-color="#2a2850"/></linearGradient>')
    rim = f"M-20 {f(top - .6)} C 6 {f(top - .9)}, 12 {f(top - .3)}, {f(edge - 1)} {f(top)}"
    wall = (rim + f" C {f(edge + 1)} {f(top + .3)}, {f(edge + 1.2)} {f(top + 2)}, {f(edge + .8)} {f(top + 5)} "
            f"L {f(edge + 1.6)} {f(top + 12)} C {f(edge + 2)} {f(top + 16)}, {f(edge + 1.8)} 58, {f(edge + 2.6)} 90 L -20 90Z")
    streaks = "".join(f'<path d="M{f(x)} {f(top + a)} L{f(x + .4)} {f(top + b)}" stroke="#7a74ad" stroke-width=".6" '
                      'stroke-linecap="round" opacity=".45"/>'
                      for x, a, b in ((edge - 2, 3, 13), (edge - 7, 2, 16), (edge - 12, 3, 11), (4, 2, 14)))
    grass = (f'<path d="{rim} C {f(edge + .6)} {f(top + .4)}, {f(edge)} {f(top + 1.4)}, {f(edge - 1)} {f(top + 1.6)} '
             f'C 10 {f(top + 2)}, 4 {f(top + 1.3)}, -20 {f(top + 1.8)}Z" fill="#2f6b5c"/>'
             f'<path d="{rim}" fill="none" stroke="#5fae8c" stroke-width=".7" stroke-linecap="round"/>')
    foam = (f'<path d="M-20 {f(top + 20)} C 6 {f(top + 19.6)}, 12 {f(top + 20)}, {f(edge + 2)} {f(top + 19.2)} q 2 .8 4 .6" '
            'fill="none" stroke="#dfe9ff" stroke-width=".7" stroke-linecap="round" opacity=".5"/>')
    pines = "".join(pine(x, top - .2 + (i % 2) * .2, h) for i, (x, h) in enumerate(((2.5, 7.5), (6.5, 9), (10.5, 7))))
    return pines, f'<path d="{wall}" fill="url(#logo-rock)"/>' + streaks + grass + foam


def hull(cx, wl, w, color, light):
    """A little boat's hull, its deck at the waterline `wl`, `w` across: round-bottomed, a lighter stripe, a ripple."""
    h = w * .32
    path = (f'M{f(cx - w / 2)} {f(wl - h * .55)} L{f(cx + w / 2)} {f(wl - h * .55)} '
            f'Q{f(cx + w / 2 - w * .06)} {f(wl + h * .55)} {f(cx + w * .28)} {f(wl + h * .5)} L{f(cx - w * .28)} {f(wl + h * .5)} '
            f'Q{f(cx - w / 2 + w * .06)} {f(wl + h * .55)} {f(cx - w / 2)} {f(wl - h * .55)}Z')
    return (f'<path d="{path}" fill="{NIGHT}" stroke="{NIGHT}" stroke-width="2" stroke-linejoin="round"/>'
            f'<path d="{path}" fill="{color}"/>'
            f'<path d="M{f(cx - w / 2 + .9)} {f(wl - h * .12)} L{f(cx + w / 2 - .9)} {f(wl - h * .12)}" stroke="{light}" '
            f'stroke-width="{f(h * .2)}" stroke-linecap="round" opacity=".9"/>'
            f'<path d="M{f(cx - w * .36)} {f(wl + h * .9)} q{f(w * .18)} -.8 {f(w * .36)} 0 t{f(w * .36)} 0" fill="none" '
            'stroke="#a5bffc" stroke-width=".6" stroke-linecap="round" opacity=".45"/>')


def ship(hue, kind, cx, wl, size, app):
    """An agent's sailboat: the hull and the pennant in the robot's colour, the mast, a cream sail with an app on it (a
    tile in `app`'s colour), and the robot at the bow, its whole head above the deck. Returns it and the robot's bulb."""
    p, q = P(hue), P(app)
    hw = size * 1.35
    mast_x = cx + hw * .14
    mast_top = wl - size * 1.5
    foot = wl - size * .32
    sx = mast_x + .5
    sail = (f'M{f(sx)} {f(mast_top + 1)} Q{f(sx + size * .58)} {f(mast_top + size * .45)} {f(sx + size * .8)} {f(foot)} '
            f'L{f(sx)} {f(foot)}Z')
    g = size * .3
    gx, gy = sx + size * .3, foot - (foot - mast_top) * .33
    s = (f'<path d="M{f(mast_x)} {f(wl)} V{f(mast_top)}" stroke="{NIGHT}" stroke-width="2.4" stroke-linecap="round"/>'
         f'<path d="{sail}" fill="{NIGHT}" stroke="{NIGHT}" stroke-width="2" stroke-linejoin="round"/>'
         f'<path d="M{f(mast_x)} {f(wl)} V{f(mast_top)}" stroke="{p.dark}" stroke-width=".9" stroke-linecap="round"/>'
         f'<path d="{sail}" fill="{CREAM}"/>'
         f'<path d="M{f(mast_x)} {f(mast_top - .2)} l{f(size * .42)} {f(size * .12)} l{f(-size * .42)} {f(size * .12)}Z" '
         f'fill="{p.main}"/>'
         f'<rect x="{f(gx - g / 2 - .5)}" y="{f(gy - g / 2 - .5)}" width="{f(g + 1)}" height="{f(g + 1)}" rx="{f(g * .3 + .4)}" '
         f'fill="{NIGHT}" opacity=".18"/>'
         f'<rect x="{f(gx - g / 2)}" y="{f(gy - g / 2)}" width="{f(g)}" height="{f(g)}" rx="{f(g * .3)}" fill="{q.main}"/>'
         f'<rect x="{f(gx - g * .2)}" y="{f(gy - g * .2)}" width="{f(g * .4)}" height="{f(g * .4)}" rx="{f(g * .12)}" '
         f'fill="{q.light}"/>')
    body, (bx, by) = robot(hue, kind)
    scale = size * .021
    rx = cx - hw * .2
    deck = wl - hw * .32 * .55
    ry = deck - (54.5 - 32) * scale
    at = f"translate({f(rx)} {f(ry)}) scale({f(scale)}) translate(-32 -32)"
    s += f'<g transform="{at}">{silhouette(body)}</g><g transform="{at}">{body}</g>' + hull(cx, wl, hw, p.main, p.light)
    return s, (rx + (bx - 32) * scale, ry + (by - 32) * scale)


# the cliff (its top and its edge), the lighthouse on it (its middle, its height and its widths at the foot and the
# top), and the agents' ships: (the robot's hue and kind, the ship's middle and waterline, its size, its sail's app) --
# the pink one further off, behind the others
CLIFF = (31, 20)
LIGHTHOUSE = (13.5, 14, 5.6, 4.4)
SHIPS = (("sky", "dome", 31, 49.5, 8.4, "orange"), ("pink", "box", 54, 42.5, 7, "purple"),
         ("teal", "tv", 47.5, 59.5, 9.4, "yellow"))
STARS = ((30, 6, .45), (42, 4, .5), (52, 9, .45), (59, 5, .55), (36, 13, .35), (24, 4, .4), (57, 17, .4), (47, 15, .35),
         (5, 6, .45), (27, 18, .3))
WAVES = ((5, 22, 34, .25), (9, 40, 54, .22), (14, 16, 28, .2), (17, 46, 60, .18), (3, 50, 60, .2))
FRAME = 1.6  # the frame's width, inside the sky's edge


def mark(ground=ROUNDED, inset=1, frame=False):
    """The mark on a 64x64 canvas: the sky (`ground`'s shape) with a haze and stars, the sea, the pines, the lighthouse's
    glow and its beam out over the sea, the cliff and the lighthouse on it, the ships, nearest
    last. `inset`: all but the sky and the sea
    that much smaller, about the middle (a mask's safe zone). `frame`: the sky's edge drawn in the robots' colours, pink
    at the top to sky to teal at the bottom, so the square stands apart from a page as dark as it (the page's mark, its
    icon)."""
    defs = ['<radialGradient id="logo-night" cx=".4" cy=".3" r=".85"><stop offset="0" stop-color="#2d2a6e"/>'
            '<stop offset="1" stop-color="#141634"/></radialGradient>'
            f'<radialGradient id="logo-haze"><stop offset="0" stop-color="{PURPLE.light}" stop-opacity=".55"/>'
            f'<stop offset="1" stop-color="{BLUE.light}" stop-opacity="0"/></radialGradient>'
            '<linearGradient id="logo-sea" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#263774"/>'
            '<stop offset="1" stop-color="#121a3f"/></linearGradient>'
            f'<clipPath id="logo-ground">{ground}</clipPath>']
    sea = 32 + (SEA - 32) * inset
    sky = (ground.replace("/>", ' fill="url(#logo-night)"/>')
           + '<ellipse cx="40" cy="22" rx="30" ry="18" fill="url(#logo-haze)"/>'
           + "".join(f'<circle cx="{x}" cy="{y}" r="{r}" fill="#fffdf4" opacity=".8"/>' for x, y, r in STARS)
           + f'<rect x="0" y="{f(sea)}" width="64" height="{f(64 - sea)}" fill="url(#logo-sea)"/>')
    waves = "".join(f'<path d="M{x0} {f(SEA + dy)} q{f((x1 - x0) / 4)} -1 {f((x1 - x0) / 2)} 0 t{f((x1 - x0) / 2)} 0" '
                    f'fill="none" stroke="#a5bffc" stroke-width=".6" stroke-linecap="round" opacity="{o}"/>'
                    for dy, x0, x1, o in WAVES)
    pines, rock = cliff(*CLIFF, defs)
    glow, house, lamp = tower(LIGHTHOUSE[0], CLIFF[0] + .3, *LIGHTHOUSE[1:], defs)
    ships = []
    for hue, kind, cx, wl, size, app in SHIPS:
        drawn, _ = ship(hue, kind, cx, wl, size, app)
        ships.append((wl, drawn))
    light = beam(*lamp, defs)
    scene = waves + pines + glow + light + rock + house + "".join(drawn for _, drawn in sorted(ships))
    if inset != 1:
        scene = f'<g transform="translate(32 32) scale({inset}) translate(-32 -32)">{scene}</g>'
    rim = ""
    if frame:
        defs.append(f'<linearGradient id="logo-frame" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{P("pink").main}"/>'
                    f'<stop offset=".5" stop-color="{P("sky").main}"/><stop offset="1" stop-color="{P("teal").main}"/></linearGradient>')
        rim = (f'<rect x="{f(.5 + FRAME / 2)}" y="{f(.5 + FRAME / 2)}" width="{f(63 - FRAME)}" height="{f(63 - FRAME)}" '
               f'rx="{f(14 - FRAME / 2)}" fill="none" stroke="url(#logo-frame)" stroke-width="{f(FRAME)}"/>')
    return f'<defs>{"".join(defs)}</defs><g clip-path="url(#logo-ground)">{sky}{scene}</g>{rim}'


def page_mark():
    return f'<svg class="ag-logo" viewBox="0 0 64 64" aria-hidden="true">{mark(frame=True)}</svg>'


def icon():
    """The mark as a file."""
    return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">{mark(frame=True)}</svg>\n'


def put(text, name, inner, where=PAGE):
    """`text` with what is between <!--name--> and <!--/name--> replaced by `inner`."""
    pat = re.compile(f"(<!--{name}-->).*?(<!--/{name}-->)", re.S)
    if not pat.search(text):
        sys.exit(f"{where}: no <!--{name}--> ... <!--/{name}--> in it")
    return pat.sub(lambda m: m.group(1) + inner + m.group(2), text)


def put_mark(text, inner):
    """`text` (logo.ts) with the template string between /*LOGO*/ and /*/LOGO*/ made `inner`."""
    pat = re.compile(r"(/\*LOGO\*/`).*?(`;?\s*/\*/LOGO\*/)", re.S)
    if not pat.search(text):
        sys.exit(f"{MARK}: no /*LOGO*/`...`/*/LOGO*/ in it")
    return pat.sub(lambda m: m.group(1) + inner + m.group(2), text)


def app_icon(kind, px):
    """The app's icon, `px` pixels square, on a 1024 canvas: the sky is the icon. "mac": Apple's grid -- a rounded square
    824 across, 100 in, a soft shadow under it; "tile": the rounded sky to the canvas's edges; "full": the sky square to
    its edges, the galaxy and the robots inside the middle 80% (what a mask keeps)."""
    if kind == "mac":
        body = ('<filter id="drop" x="-20%" y="-20%" width="140%" height="140%"><feDropShadow dx="0" dy="10" '
                'stdDeviation="12" flood-color="#000" flood-opacity=".3"/></filter><g filter="url(#drop)">'
                f'<svg x="100" y="100" width="824" height="824" viewBox=".5 .5 63 63">{mark()}</svg></g>')
    elif kind == "tile":
        body = f'<svg width="1024" height="1024" viewBox=".5 .5 63 63">{mark()}</svg>'
    else:
        body = f'<svg width="1024" height="1024" viewBox="0 0 64 64">{mark(SQUARE, inset=.8)}</svg>'
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{px}" height="{px}" viewBox="0 0 1024 1024">{body}</svg>\n')


def chrome():
    """A Chrome to draw the app's icons with: $CHROME, else Chrome or Chromium where macOS installs them, else on the
    PATH."""
    if os.environ.get("CHROME"):
        return os.environ["CHROME"]
    for top in ("/Applications", os.path.expanduser("~/Applications")):
        for app in ("Google Chrome.app/Contents/MacOS/Google Chrome", "Chromium.app/Contents/MacOS/Chromium"):
            if os.access(os.path.join(top, app), os.X_OK):
                return os.path.join(top, app)
    for name in ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser"):
        if shutil.which(name):
            return shutil.which(name)
    sys.exit("no Chrome to draw the app's icons with: set CHROME to one")


def draw(svg, px, out):
    """`svg` drawn as a PNG `px` pixels square at `out`, its background clear, by a headless Chrome of its own."""
    with tempfile.TemporaryDirectory() as tmp:
        src = os.path.join(tmp, "icon.svg")
        with open(src, "w") as fh:
            fh.write(svg)
        subprocess.run([chrome(), "--headless", "--disable-gpu", "--hide-scrollbars", "--force-device-scale-factor=1",
                        "--default-background-color=00000000", f"--window-size={px},{px}", "--no-first-run",
                        "--no-default-browser-check", f"--user-data-dir={os.path.join(tmp, 'profile')}",
                        f"--screenshot={os.path.abspath(out)}", "file://" + src],
                       check=True, capture_output=True, timeout=120)


def icns(png, out):
    """The 1024 picture `png` as a macOS icon file (.icns, every size the Finder and the Dock ask for), by macOS's own
    sips and iconutil: the desktop app's bundle's (frontend/desktop/scripts/bundle.mjs)."""
    with tempfile.TemporaryDirectory() as tmp:
        kit = os.path.join(tmp, "lighthouse.iconset")
        os.makedirs(kit)
        for px in (16, 32, 128, 256, 512):
            for scale in (1, 2):
                name = f"icon_{px}x{px}{'@2x' if scale == 2 else ''}.png"
                subprocess.run(["sips", "-z", str(px * scale), str(px * scale), png, "--out", os.path.join(kit, name)],
                               check=True, capture_output=True)
        subprocess.run(["iconutil", "-c", "icns", kit, "-o", out], check=True, capture_output=True)


def main():
    svg = icon()
    with open(ICON, "w") as fh:
        fh.write(svg)
    with open(PAGE) as fh:
        text = fh.read()
    text = put(text, "FAVICON", f'<link rel="icon" type="image/svg+xml" href="data:image/svg+xml,{quote(svg.strip(), safe=" =:;/,")}">')
    with open(PAGE, "w") as fh:
        fh.write(text)
    with open(MARK) as fh:
        text = fh.read()
    text = put_mark(text, page_mark())
    with open(MARK, "w") as fh:
        fh.write(text)
    print(f"wrote {os.path.relpath(ICON, ROOT)}, the icon in {os.path.relpath(PAGE, ROOT)} and the mark in "
          f"{os.path.relpath(MARK, ROOT)}")
    os.makedirs(ICONS, exist_ok=True)
    for name, kind, px in APP_ICONS:
        draw(app_icon(kind, px), px, os.path.join(ICONS, name))
    draw(app_icon("mac", 1024), 1024, DESKTOP_ICON)
    if shutil.which("iconutil"):
        icns(DESKTOP_ICON, DESKTOP_ICNS)
    else:
        print(f"left {os.path.relpath(DESKTOP_ICNS, ROOT)} as it was: no iconutil (macOS's) here")
    print(f"drew the app's icons in {os.path.relpath(ICONS, ROOT)}/ and {os.path.relpath(DESKTOP_ICON, ROOT)}")


if __name__ == "__main__":
    main()
