"""What a page load costs each first-party panel (DESIGN.md, "The end": every app's panel a frame, each on its own
origin), measured in a browser on several checkouts side by side -- each its own platform on the browser tests' home
(tests/web_home.py --serve), its page as that checkout built it -- a round of each in turn, each round two page loads in
a browser that loaded the page before (its localStorage kept, as one reloading has): the page with its own list, then
with the Sidebar's (`?sidebar`). From the page's navigation: the page's own first draws (its tab, its list), Chat's
pane's (the actor shown at load), the Sidebar's, and each panel connected (Lighthouse.connect resolved, in each frame);
then, in the second load, each panel's first opening -- a new tab's page (the Launcher's: "+" pressed at --launch-at ms
from the navigation, or as soon as the list and Chat are drawn: `drawn`), the Monitor (for the overlay's apps: Groups'
rows need a home of merged groups), Settings -- from the press (its event's own time) to the first frame that shows
it. Needs each page built; run by hand, not by the suite:

    python tests/probe/panel_start_speed.py out.json --side main=<checkout> --side step1=<checkout> ...
                                            [--rounds N] [--port P] [--launch-at MS|drawn] [--engine chromium]

Measured 2026-11-27 (each panel's start): see DESIGN.md, "The end", step 11's as built."""
import argparse
import json
import os
import subprocess
import sys
import time
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
W = os.path.dirname(os.path.dirname(HERE))


def serve(checkout: str, port: int) -> subprocess.Popen:
    """`checkout`'s platform on the browser tests' home at `port`, until stopped."""
    env = {k: v for k, v in os.environ.items() if k not in ("LIGHTHOUSE_PLATFORM", "LIGHTHOUSE_AGENT")}
    env["PYTHONPATH"] = os.pathsep.join([checkout, os.path.join(checkout, "lighthouse/sdk")])
    env["LIGHTHOUSE_APPS_INDEX"] = ""
    proc = subprocess.Popen([sys.executable, os.path.join(checkout, "tests/web_home.py"), "--serve", str(port)],
                            cwd=checkout, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL)
    end = time.time() + 120
    while time.time() < end:
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{port}/api/home", timeout=2).read()
            return proc
        except OSError:
            time.sleep(0.5)
    proc.kill()
    raise SystemExit(f"{checkout}: no platform at {port}")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("out")
    ap.add_argument("--side", action="append", required=True, metavar="NAME=CHECKOUT",
                    help="a checkout measured (its page built), by the name its numbers go under")
    ap.add_argument("--rounds", type=int, default=9)
    ap.add_argument("--port", type=int, default=35040, help="the first side's; each next one's 5 more")
    ap.add_argument("--launch-at", default="1500", help="when '+' is pressed: ms from the navigation, or `drawn`")
    ap.add_argument("--engine", default="chromium", choices=["chromium", "firefox", "webkit"])
    a = ap.parse_args()
    sides = [s.split("=", 1) for s in a.side]
    procs = []
    try:
        urls = {}
        for i, (name, checkout) in enumerate(sides):
            procs.append(serve(os.path.abspath(checkout), a.port + 5 * i))
            urls[name] = f"http://127.0.0.1:{a.port + 5 * i}/"
        env = {**os.environ, "SIDES": json.dumps(urls), "OUT": a.out, "ROUNDS": str(a.rounds),
               "LAUNCH_AT": a.launch_at, "ENGINE": a.engine}
        return subprocess.run(["node", os.path.join(HERE, "panel_start_speed.mjs")],
                              cwd=os.path.join(W, "frontend/compositor"), env=env).returncode
    finally:
        for p in procs:
            p.terminate()                   # serve.py stops its platform and daemon, and removes its home
            try:
                p.wait(60)
            except subprocess.TimeoutExpired:
                p.kill()


if __name__ == "__main__":
    sys.exit(main())
