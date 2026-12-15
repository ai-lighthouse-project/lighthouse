"""working.py: draws Lighthouse's mark for an actor at work -- three meteors in the robots' colours (pink, sky, teal)
orbiting a small silver sun, each on an orbit of its own, the nearest fastest, each with a tail of where it just was --
and writes it where it is used:

- frontend/packages/tokens/working.css: `--orbit`, the picture that moves, and `--orbit-still`, the same at rest (for
  reduced motion), as CSS variables. The page (frontend/compositor) and the panels that show an actor at work (Sidebar,
  Monitor, Chat) load that sheet after the theme's and draw it, each in its own places, a box 1em square.

No yellow in it: yellow is a waiting actor's (the theme's --warning). Its colours are several and it moves, so it
reads as none of the states' single, still dots.

It moves itself: an SVG animation (SMIL) in the picture, not a turn the page gives it, so the page needs no clock for
it. A browser draws every copy of one picture from one document, so all of them go round in step: on the page, in a
panel and across panels (their frames on 127.0.0.1's ports, one site to it).

    python3 frontend/packages/ui/art/working.py
"""

import os
from urllib.parse import quote

HERE = os.path.dirname(os.path.abspath(__file__))
SHEET = os.path.join(HERE, "..", "..", "tokens", "working.css")

PINK, SKY, TEAL = "#f472b6", "#38bdf8", "#14b8a6"  # the robots' colours (avatars/kit.py's main shades)
SILVER, SILVER_EDGE, SILVER_LIGHT = "#e2e8f0", "#64748b", "#ffffff"  # the sun: light grey, a slate edge, a white glint
C = 12  # the middle of the 24-square picture
SUN_R = 2.3  # the sun's radius
# the meteors, nearest first: (colour, distance from the sun, head's radius, dots in its tail, degrees between them,
# seconds a turn, degrees round from the top it starts at); each goes round clockwise, its tail behind it
METEORS = [
    (PINK, 5.3, 1.8, 7, 15, 0.9, 0),
    (SKY, 7.6, 2.1, 8, 10, 1.4, 120),
    (TEAL, 9.7, 2.2, 9, 8, 2.1, 240),
]


def f(x):
    return f"{x:.3f}".rstrip("0").rstrip(".") or "0"


def sun():
    return (
        f"<circle cx='{C}' cy='{C}' r='{f(SUN_R)}' fill='{SILVER}' stroke='{SILVER_EDGE}' stroke-width='.8'/>"
        f"<circle cx='{f(C - SUN_R * 0.32)}' cy='{f(C - SUN_R * 0.32)}' r='{f(SUN_R * 0.34)}' fill='{SILVER_LIGHT}'/>"
    )


def meteor(colour, dist, head, tail, step, at):
    """A meteor `at` degrees round from the top: its tail behind it, each dot smaller and fainter, then its head."""
    dots = []
    for i in range(tail, 0, -1):
        k = 1 - i / tail
        dots.append(
            f"<g transform='rotate({f(at - i * step)} {C} {C})'><circle cx='{C}' cy='{f(C - dist)}' "
            f"r='{f(0.6 + (head - 0.6) * k * 0.9)}' fill='{colour}' opacity='{f(0.12 + 0.68 * k)}'/></g>"
        )
    dots.append(
        f"<g transform='rotate({f(at)} {C} {C})'><circle cx='{C}' cy='{f(C - dist)}' r='{f(head)}' "
        f"fill='{colour}'/></g>"
    )
    return "".join(dots)


def moving():
    """Each meteor going round once every its own seconds."""
    return "".join(
        f"<g><animateTransform attributeName='transform' type='rotate' from='0 {C} {C}' to='360 {C} {C}' "
        f"dur='{f(turn)}s' repeatCount='indefinite'/>{meteor(colour, dist, head, tail, step, at)}</g>"
        for colour, dist, head, tail, step, turn, at in METEORS
    )


def still():
    """The meteors where they start."""
    return "".join(meteor(colour, dist, head, tail, step, at) for colour, dist, head, tail, step, _, at in METEORS)


def picture(meteors):
    return f"<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24'>{sun()}{meteors}</svg>"


def uri(svg):
    return "data:image/svg+xml," + quote(svg, safe="/:=' ,.-()")


def sheet():
    return f"""/* AN ACTOR AT WORK, Lighthouse's mark for it: three meteors in the robots' colours (pink, sky, teal)
   orbiting a small silver sun, each on an orbit of its own, the nearest fastest, each with a tail of where it just
   was; no yellow (a waiting actor's). Written by frontend/packages/ui/art/working.py (draw it there, not here).
   Where an actor is at work, each place draws var(--orbit) in a box 1em square, and var(--orbit-still) instead under
   reduced motion. It moves itself (an animation in the picture), so every copy, on the page and in its panels, goes
   round in step. */
:root {{
  --orbit: url("{uri(picture(moving()))}");
  --orbit-still: url("{uri(picture(still()))}");
}}
"""


def main():
    with open(SHEET, "w") as fh:
        fh.write(sheet())
    print(f"wrote {os.path.relpath(SHEET)} ({os.path.getsize(SHEET)} bytes)")


if __name__ == "__main__":
    main()
