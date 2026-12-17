"""What the reader feels of the list of actors (DESIGN.md, "The end", step 11: the list ported to the page's `lighthouse`,
then the Sidebar, a first party app in the side slot), measured in Chrome on two checkouts side by side -- each its own
platform on the browser tests' home (tests/web_home.py --serve: the Claude Code and Codex actors of recorded
sessions), its page as that checkout built it -- a round of each in turn, from a fresh page load: the list's first
draw, a row pressed to its actor's pane shown (and its row marked), a change of the home arriving in a row, a hover
card shown (and following the pointer to the next row), the rail folded and the list opened again; with --long N, a
round of each with N actors more in the group (never started: POST /api/sessions). Each timed from the press (or the
request sent, or the page's navigation) to the first frame that shows it, where it draws: the page, or the Sidebar's
frame (its card a popup's). Needs both pages built and Chrome; run by hand, not by the suite:

    python tests/probe/sidebar_speed.py out.json --before <checkout> [--after <checkout>] [--rounds N] [--port P]
                                         [--long N] [--after-query ?sidebar] [--only-first] [--fresh]

Measured 2026-11-26 (step 11): see DESIGN.md, "The end", step 11's as built."""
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
    ap.add_argument("--port", type=int, default=36040, help="the before's; the after's 5 more")
    ap.add_argument("--long", type=int, default=0, help="a round of the long list, this many actors in its group")
    ap.add_argument("--after-query", default="", help="the after's page opened with it: ?sidebar, the Sidebar's frame")
    ap.add_argument("--only-first", action="store_true", help="each round its first draw only (the long's too)")
    ap.add_argument("--fresh", action="store_true", help="each round's browser kept nothing of an earlier load")
    a = ap.parse_args()
    procs = [serve(a.before, a.port), serve(a.after, a.port + 5)]
    try:
        env = {**os.environ, "BEFORE": f"http://127.0.0.1:{a.port}/", "AFTER": f"http://127.0.0.1:{a.port + 5}/",
               "OUT": a.out, "ROUNDS": str(a.rounds), "LONG": str(a.long), "AFTER_QUERY": a.after_query,
               "ONLY_FIRST": "1" if a.only_first else "", "FRESH": "1" if a.fresh else ""}
        return subprocess.run(["node", os.path.join(HERE, "sidebar_speed.mjs")], cwd=os.path.join(W, "frontend/compositor"),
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
