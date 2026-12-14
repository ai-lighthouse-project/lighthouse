"""logo.py: draws Galaxia's mark -- a city at night on a rounded square of sky: three app towers (mail, chat, calendar),
each with its sign and an antenna on its roof, and three robot agents (sky, pink, teal), each inside a building of its
own, looking out of a big lit window, its antenna up through the roof; every agent's antenna wired straight to every
app's, the apps' joined to each other -- with the avatars' own kit (avatars/kit.py: its palette, its kawaii face), and
writes it where it is used:

- frontend/compositor/src/app/logo.ts, between /*LOGO*/ and /*/LOGO*/: the mark in the page's top bar (the App draws it:
  src/app/Chrome.tsx); it brings its own sky, so it is the same on the light and dark themes, and a frame in the robots'
  colours round it, so it stands apart from a bar as dark as it;
- frontend/compositor/index.html, between <!--FAVICON--> and <!--/FAVICON-->: the same, framed, as the page's icon;
- frontend/compositor/public/icons/galaxia.svg: that icon, as a file;
- the app's icon, the sky the icon itself (no frame: the Dock's own edge is its), as pictures (PNG, drawn by a headless Chrome: $CHROME, else where it is
  installed): frontend/compositor/public/icons/, what the page's manifest names -- the icon a browser installs the page as an app
  with, as Chrome's "Install" does, and puts in the Dock or the task bar -- and frontend/desktop/icon.png, the desktop app's
  in the Dock, drawn as a macOS app's icon is (its rounded square inset, a shadow under it), with frontend/desktop/icon.icns,
  the same as its bundle's icon file (made by macOS's iconutil).

    python3 frontend/packages/ui/art/logo.py
"""

import os
import random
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
ICON = os.path.join(ROOT, "frontend", "compositor", "public", "icons", "galaxia.svg")
ICONS = os.path.join(ROOT, "frontend", "compositor", "public", "icons")
DESKTOP_ICON = os.path.join(ROOT, "frontend", "desktop", "icon.png")
DESKTOP_ICNS = os.path.join(ROOT, "frontend", "desktop", "icon.icns")

# the app's icons (the server's manifest names each, api/page.py): (file, how it is drawn, its size in pixels) --
# "tile", the sky to the canvas's edges, its corners rounded, for where an icon is shown as it is; "full", the sky square
# to its edges, the galaxy inside the middle 80% every mask keeps (a "maskable" icon: Chrome on macOS cuts it to the
# Dock's rounded square, Safari to its own)
APP_ICONS = [("galaxia-192.png", "tile", 192), ("galaxia-512.png", "tile", 512), ("galaxia-maskable-192.png", "full", 192),
             ("galaxia-maskable-512.png", "full", 512), ("apple-touch-icon.png", "full", 180)]

f = lambda v: f"{v:.2f}".rstrip("0").rstrip(".")  # noqa: E731

NIGHT = "#1c1f48"  # the cut round each building, so it stands apart from the sky and the building behind it
YELLOW, PURPLE, BLUE = P("yellow"), P("purple"), P("blue")
LINE = "#dcd6ff"  # the faint line joining the apps' antennas
GROUND = 57  # the street's top: the buildings stand on it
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


def glyph(name, x, y, s, color):
    """An app's glyph, about `s` across, centred on (x, y), in `color`: a chat bubble, an envelope, a calendar page."""
    k, w = s / 2, s * .14
    st = f'fill="none" stroke="{color}" stroke-width="{f(w)}" stroke-linecap="round" stroke-linejoin="round"'
    X = lambda u: f(x + u * k)  # noqa: E731
    Y = lambda v: f(y + v * k)  # noqa: E731
    if name == "chat":
        return (f'<path d="M{X(-.8)} {Y(-.55)} Q{X(-.8)} {Y(-.8)} {X(-.55)} {Y(-.8)} L{X(.55)} {Y(-.8)} Q{X(.8)} {Y(-.8)} '
                f'{X(.8)} {Y(-.55)} L{X(.8)} {Y(.2)} Q{X(.8)} {Y(.45)} {X(.55)} {Y(.45)} L{X(-.1)} {Y(.45)} L{X(-.5)} '
                f'{Y(.8)} L{X(-.45)} {Y(.45)} Q{X(-.8)} {Y(.45)} {X(-.8)} {Y(.2)}Z" fill="{color}"/>'
                + "".join(f'<circle cx="{X(u)}" cy="{Y(-.18)}" r="{f(k * .12)}" fill="{CREAM}"/>' for u in (-.38, 0, .38)))
    if name == "mail":
        return (f'<rect x="{X(-.85)}" y="{Y(-.6)}" width="{f(1.7 * k)}" height="{f(1.2 * k)}" rx="{f(.18 * k)}" {st}/>'
                f'<path d="M{X(-.8)} {Y(-.5)} L{X(0)} {Y(.12)} L{X(.8)} {Y(-.5)}" {st}/>')
    # "calendar"
    return (f'<rect x="{X(-.8)}" y="{Y(-.65)}" width="{f(1.6 * k)}" height="{f(1.45 * k)}" rx="{f(.25 * k)}" {st}/>'
            f'<path d="M{X(-.8)} {Y(-.22)} L{X(.8)} {Y(-.22)}" {st}/>'
            f'<path d="M{X(-.4)} {Y(-.85)} L{X(-.4)} {Y(-.5)} M{X(.4)} {Y(-.85)} L{X(.4)} {Y(-.5)}" {st}/>'
            + "".join(f'<circle cx="{X(u)}" cy="{Y(v)}" r="{f(k * .1)}" fill="{color}"/>' for u in (-.4, 0, .4)
                      for v in (.12, .45)))


def outline(x0, x1, top, roof):
    """A building's outline, down past the canvas's foot: a flat roof with rounded corners, a round one or a gable."""
    w = x1 - x0
    if roof == "round":
        return f'M{f(x0)} 64 L{f(x0)} {f(top + w / 2)} A{f(w / 2)} {f(w / 2)} 0 0 1 {f(x1)} {f(top + w / 2)} L{f(x1)} 64Z'
    if roof == "gable":
        return f'M{f(x0)} 64 L{f(x0)} {f(top + 3)} L{f((x0 + x1) / 2)} {f(top)} L{f(x1)} {f(top + 3)} L{f(x1)} 64Z'
    return (f'M{f(x0)} 64 L{f(x0)} {f(top + 2)} Q{f(x0)} {f(top)} {f(x0 + 2)} {f(top)} L{f(x1 - 2)} {f(top)} '
            f'Q{f(x1)} {f(top)} {f(x1)} {f(top + 2)} L{f(x1)} 64Z')


def windows(x0, x1, y0, hue, seed):
    """Rows of small windows down a building's front from `y0`, some lit; the same each time (`seed`)."""
    p, w, s = P(hue), x1 - x0, []
    y = y0
    while y < GROUND - 2:
        for u in (x0 + w * .2, x0 + w * .5 - .6, x0 + w * .8 - 1.2):
            lit = random.Random(int(u * seed + y * 7)).random() < .55
            s.append(f'<rect x="{f(u)}" y="{f(y)}" width="1.2" height="1.6" rx=".4" '
                     f'fill="{YELLOW.light if lit else p.deep}" opacity="{".95" if lit else ".5"}"/>')
        y += 3.2
    return "".join(s)


def building(x0, x1, top, roof, hue, fill, defs, key):
    """A building's antenna (its bulb in the hue's colours), the night cut round it, its body in `fill` and a shade down its
    right side; returns them and where its bulb is."""
    p, w, cx = P(hue), x1 - x0, (x0 + x1) / 2
    path, ant = outline(x0, x1, top, roof), top - 4.4
    defs.append(f'<clipPath id="logo-{key}"><path d="{path}"/></clipPath>')
    return (f'<path d="M{f(cx)} {f(top + .5)} V{f(ant)}" stroke="{NIGHT}" stroke-width="2.6" stroke-linecap="round"/>'
            f'<path d="{path}" fill="{NIGHT}" stroke="{NIGHT}" stroke-width="2.2" stroke-linejoin="round"/>'
            f'<path d="M{f(cx)} {f(top + .5)} V{f(ant)}" stroke="{p.dark}" stroke-width="1" stroke-linecap="round"/>'
            f'<circle cx="{f(cx)}" cy="{f(ant - .3)}" r="1.45" fill="{p.light}" stroke="{p.dark}" stroke-width=".7"/>'
            f'<path d="{path}" fill="{fill}"/>'
            f'<rect x="{f(x1 - w * .27)}" y="{f(top - 1)}" width="{f(w * .27 + 1)}" height="{f(66 - top)}" '
            f'fill="{p.dark if fill == p.main else "#000"}" opacity="{".22" if fill == p.main else ".15"}" '
            f'clip-path="url(#logo-{key})"/>'), (cx, ant - .3)


def app_tower(x0, x1, top, roof, hue, name, defs):
    """An app: a tower in its hue, its glyph on a cream sign near the top, lit windows under it, an antenna."""
    p, w, cx = P(hue), x1 - x0, (x0 + x1) / 2
    s, bulb = building(x0, x1, top, roof, hue, p.main, defs, name)
    sign = min(w - 2.4, 7.5)
    sy = top + (w / 2 if roof == "round" else 3.2) + .6
    s += (f'<rect x="{f(cx - sign / 2)}" y="{f(sy)}" width="{f(sign)}" height="{f(sign)}" rx="{f(sign * .28)}" '
          f'fill="{CREAM}"/>' + glyph(name, cx, sy + sign / 2, sign * .68, p.dark) + windows(x0, x1, sy + sign + 2, hue, 10))
    return s, bulb


def agent_house(x0, x1, top, roof, hue, kind, defs):
    """An agent: a building in its hue's dark, a big lit window near the top with the robot inside at the sill, looking
    out, the warm light of its room round its head; the antenna on the roof its; lit windows under it."""
    p, w, cx = P(hue), x1 - x0, (x0 + x1) / 2
    s, bulb = building(x0, x1, top, roof, hue, p.dark, defs, hue)
    ww = w - 2.6
    wy, wh = top + (w / 2 - 1 if roof == "round" else 3.4), ww * 1.08
    rx = ww * .3
    defs.append(f'<radialGradient id="logo-room-{hue}" cx=".5" cy=".4" r=".75"><stop offset="0" stop-color="#fff7da"/>'
                f'<stop offset="1" stop-color="#ffd98a"/></radialGradient>'
                f'<clipPath id="logo-window-{hue}"><rect x="{f(cx - ww / 2)}" y="{f(wy)}" width="{f(ww)}" height="{f(wh)}" '
                f'rx="{f(rx)}"/></clipPath>')
    head, _ = robot(hue, kind)
    scale = ww / 54
    cy = wy + wh + .6 - ({"dome": 55, "box": 53, "tv": 54}[kind] - 32) * scale
    s += (f'<rect x="{f(cx - ww / 2 - .7)}" y="{f(wy - .7)}" width="{f(ww + 1.4)}" height="{f(wh + 1.4)}" '
          f'rx="{f(rx + .5)}" fill="{p.main}"/>'
          f'<rect x="{f(cx - ww / 2)}" y="{f(wy)}" width="{f(ww)}" height="{f(wh)}" rx="{f(rx)}" fill="url(#logo-room-{hue})"/>'
          f'<g clip-path="url(#logo-window-{hue})"><g transform="translate({f(cx)} {f(cy)}) scale({f(scale)}) '
          f'translate(-32 -32)">{head}</g></g>'
          f'<rect x="{f(cx - ww / 2 - .7)}" y="{f(wy + wh - .4)}" width="{f(ww + 1.4)}" height="1.3" rx=".6" fill="{p.light}"/>'
          + windows(x0, x1, wy + wh + 2.2, hue, 17))
    return s, bulb


# the skyline, left to right: (app or agent, its left and right, its roof's top, the roof, its hue, the app or robot kind)
CITY = (("app", 3, 11.5, 32, "flat", "orange", "mail"), ("agent", 11, 22, 26, "round", "sky", "dome"),
        ("app", 21.5, 30, 14, "flat", "purple", "chat"), ("agent", 30, 41, 30, "flat", "teal", "tv"),
        ("app", 40.5, 49, 21, "round", "yellow", "calendar"), ("agent", 49, 60, 24, "gable", "pink", "box"))
STARS = ((6, 8, .5), (14, 4.5, .45), (26, 6, .4), (38, 3.5, .5), (47, 7, .4), (58, 5, .55), (4, 18, .4), (60, 16, .45),
         (20, 13, .35), (52, 12, .35))
FRAME = 1.6  # the frame's width, inside the sky's edge


def mark(ground=ROUNDED, inset=1, frame=False):
    """The mark on a 64x64 canvas: the sky (`ground`'s shape) with a tilted haze and stars, the city's buildings, the
    wires between their antennas, the street. `inset`: the city that much smaller, about the middle (a mask's safe zone),
    the street still to the canvas's foot. `frame`: the sky's edge drawn in the robots' colours, pink at the top to sky to
    teal at the bottom, so the square stands apart from a page as dark as it (the page's mark, its icon)."""
    defs = ['<radialGradient id="logo-night" cx=".4" cy=".35" r=".8"><stop offset="0" stop-color="#2d2a6e"/>'
            '<stop offset="1" stop-color="#141634"/></radialGradient>'
            f'<radialGradient id="logo-haze"><stop offset="0" stop-color="{PURPLE.light}" stop-opacity=".6"/>'
            f'<stop offset=".55" stop-color="{BLUE.light}" stop-opacity=".22"/>'
            f'<stop offset="1" stop-color="{BLUE.light}" stop-opacity="0"/></radialGradient>'
            f'<clipPath id="logo-ground">{ground}</clipPath>']
    sky = (ground.replace("/>", ' fill="url(#logo-night)"/>')
           + '<ellipse cx="32" cy="32" rx="33" ry="24" fill="url(#logo-haze)" transform="rotate(-28 32 32)"/>'
           + "".join(f'<circle cx="{x}" cy="{y}" r="{r}" fill="#fffdf4" opacity=".8"/>' for x, y, r in STARS))
    city, bulbs = [], {}
    for kind, x0, x1, top, roof, hue, name in CITY:
        if kind == "app":
            s, bulbs[name] = app_tower(x0, x1, top, roof, hue, name, defs)
        else:
            s, bulbs[hue] = agent_house(x0, x1, top, roof, hue, name, defs)
        city.append(s)
    wires = []
    for hue in ("sky", "teal", "pink"):  # each agent wired straight to every app, in its colour fading to light
        p = P(hue)
        for app in ("mail", "chat", "calendar"):
            (ax, ay), (bx, by) = bulbs[hue], bulbs[app]
            defs.append(f'<linearGradient id="logo-{hue}-{app}" gradientUnits="userSpaceOnUse" x1="{f(ax)}" y1="{f(ay)}" '
                        f'x2="{f(bx)}" y2="{f(by)}"><stop offset="0" stop-color="{p.main}"/><stop offset="1" '
                        f'stop-color="{p.light}"/></linearGradient>')
            wires.append(f'<path d="M{f(ax)} {f(ay)} L{f(bx)} {f(by)}" stroke="url(#logo-{hue}-{app})" stroke-width=".75" '
                         'opacity=".8" stroke-linecap="round"/>')
    for a, b in (("mail", "chat"), ("chat", "calendar")):  # the apps joined to each other, faint
        (ax, ay), (bx, by) = bulbs[a], bulbs[b]
        wires.append(f'<path d="M{f(ax)} {f(ay)} L{f(bx)} {f(by)}" stroke="{LINE}" stroke-width=".6" opacity=".5" '
                     'stroke-linecap="round"/>')
    caps = "".join(f'<circle cx="{f(x)}" cy="{f(y)}" r=".75" fill="#fff" opacity=".9"/>' for x, y in bulbs.values())
    street_top = 32 + (GROUND - 32) * inset
    street = f'<rect x="0" y="{f(street_top)}" width="64" height="{f(64 - street_top)}" fill="#141634"/>'
    scene = "".join(wires) + "".join(city)
    if inset != 1:
        at = f'translate(32 32) scale({inset}) translate(-32 -32)'
        scene, caps = f'<g transform="{at}">{scene}</g>', f'<g transform="{at}">{caps}</g>'
    rim = ""
    if frame:
        defs.append(f'<linearGradient id="logo-frame" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{P("pink").main}"/>'
                    f'<stop offset=".5" stop-color="{P("sky").main}"/><stop offset="1" stop-color="{P("teal").main}"/></linearGradient>')
        rim = (f'<rect x="{f(.5 + FRAME / 2)}" y="{f(.5 + FRAME / 2)}" width="{f(63 - FRAME)}" height="{f(63 - FRAME)}" '
               f'rx="{f(14 - FRAME / 2)}" fill="none" stroke="url(#logo-frame)" stroke-width="{f(FRAME)}"/>')
    return f'<defs>{"".join(defs)}</defs><g clip-path="url(#logo-ground)">{sky}{scene}{street}{caps}</g>{rim}'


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
        kit = os.path.join(tmp, "galaxia.iconset")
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
