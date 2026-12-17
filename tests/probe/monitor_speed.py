"""What the reader feels of the Monitor (DESIGN.md, "The end", step 8: the Monitor ported to the page's `lighthouse`, then
a first party app in the overlay slot), measured in Chrome on two checkouts side by side -- each its own platform on
the browser tests' home (tests/web_home.py --serve: the Claude Code and Codex actors of recorded sessions), its page as
that checkout built it -- a round of each in turn, from a fresh page load: the Monitor opened from the top bar (its
cards drawn; each card's turn read and drawn), an update arriving (the group hidden from the list, its cards gone, and
shown again), a card pressed (the Monitor gone, its actor the one shown), and the Monitor opened again. Each timed from
the press (or the request sent) to the first frame that shows it, where the Monitor draws: the page, or its app's
frame. Needs both pages built and Chrome; run by hand, not by the suite:

    python tests/probe/monitor_speed.py out.json --before <checkout> [--after <checkout>] [--rounds N] [--port P]

Measured 2026-11-26 (step 8): see DESIGN.md, "The end", step 8's as built."""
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
    ap.add_argument("--before", required=True, help="the checkout to compare with (its page built)")
    ap.add_argument("--after", default=W, help="the checkout compared (its page built): this one by default")
    ap.add_argument("--rounds", type=int, default=9)
    ap.add_argument("--port", type=int, default=55640, help="the before's; the after's 5 more")
    a = ap.parse_args()
    procs = [serve(a.before, a.port), serve(a.after, a.port + 5)]
    try:
        env = {**os.environ, "BEFORE": f"http://127.0.0.1:{a.port}/", "AFTER": f"http://127.0.0.1:{a.port + 5}/",
               "OUT": a.out, "ROUNDS": str(a.rounds)}
        return subprocess.run(["node", os.path.join(HERE, "monitor_speed.mjs")], cwd=os.path.join(W, "frontend/compositor"),
                              env=env).returncode
    finally:
        for p in procs:
            p.terminate()                   # serve.py stops its platform and daemon, and removes its home
            try:
                p.wait(60)
            except subprocess.TimeoutExpired:
                p.kill()


if __name__ == "__main__":
    sys.exit(main())
