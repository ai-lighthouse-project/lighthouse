"""What the reader feels of Notifications (DESIGN.md, "The end", step 6: what wants the reader, its pop-ups, ported to
the `lighthouse` interface, then moved into a first party app drawn in the screen's corner), measured in Chrome on
checkouts side by side -- each its own platform on the browser tests' home (tests/web_home.py --serve: the test apps
installed, Notepad among them), its page as that checkout built it -- a round of each in turn, from a fresh page load:
Notifications ready (the page's start to its first home taken), an app's notification sent to its pop-up drawn, and
the pop-up pressed to the app's panel shown (notify_speed.mjs says each). Needs each page built and Chrome; run by
hand, not by the suite:

    python tests/probe/notify_speed.py out.json --checkout before=<checkout> [--checkout ...] [--rounds N]

This checkout is always measured, as "this". Measured 2026-11-26 (step 6): see DESIGN.md, "The end", step 6's as
built."""
import argparse
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
W = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, HERE)

from views_speed import serve  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("out")
    ap.add_argument("--checkout", action="append", default=[], metavar="NAME=PATH",
                    help="another checkout to measure beside this one (its page built)")
    ap.add_argument("--rounds", type=int, default=12)
    ap.add_argument("--port", type=int, default=53960, help="the first's; each next 5 more")
    a = ap.parse_args()
    checkouts = [tuple(c.split("=", 1)) for c in a.checkout] + [("this", W)]
    procs, urls = [], []
    try:
        for i, (name, path) in enumerate(checkouts):
            procs.append(serve(path, a.port + 5 * i))
            urls.append(f"{name}=http://127.0.0.1:{a.port + 5 * i}/")
        env = {**os.environ, "PLATFORMS": ",".join(urls), "OUT": a.out, "ROUNDS": str(a.rounds)}
        return subprocess.run(["node", os.path.join(HERE, "notify_speed.mjs")],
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
