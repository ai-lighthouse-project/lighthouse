"""What the reader feels of Manage groups (DESIGN.md, "The end", step 10: Groups ported to the page's `lighthouse`, then a
first party app in the overlay slot), measured in Chrome on two checkouts side by side -- each its own platform on the
browser tests' home made the home's one database (`ag home merge`: Manage groups is there only then), with a group
`Lab` and a folder `Work` in `demo` made through its routes -- a round of each in turn, from a fresh page load: Manage
groups opened (the press on its button to the first frame that shows its rows), an actor's row dragged onto another
group's (the drop to the move's question drawn with the server's plan), a folder named in a row (Enter to its row
drawn, the server's answer and the home it changed), and a folder renamed elsewhere (the rename sent to the platform
to its new name drawn). Each timed in the page (or in its frame, where Manage groups draws in one), by the browser's
one clock. Needs both pages built and Chrome; run by hand, not by the suite:

    python tests/probe/groups_speed.py out.json --before <checkout> [--rounds N] [--port P]

Measured 2026-11-26 (step 10): see DESIGN.md, "The end", step 10's as built."""
import argparse
import os
import subprocess
import sys
import time
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
W = os.path.dirname(os.path.dirname(HERE))


def merged_home() -> None:
    """(run in the checkout's own Python, as serve's `before`) the home just built made the home's one database."""
    subprocess.run([sys.executable, "-m", "lighthouse.agents.context.home", "merge"], check=True, stdout=subprocess.DEVNULL,
                   env={**os.environ, "LIGHTHOUSE_HOME": os.environ["LIGHTHOUSE_HOME"]})


def serve(checkout: str, port: int) -> subprocess.Popen:
    """`checkout`'s platform on a merged browser tests' home at `port`, until stopped."""
    env = {k: v for k, v in os.environ.items() if k not in ("LIGHTHOUSE_PLATFORM", "LIGHTHOUSE_AGENT", "ANTHROPIC_BASE_URL")}
    env["PYTHONPATH"] = os.pathsep.join([checkout, os.path.join(checkout, "lighthouse/sdk"), HERE])
    code = ("import sys, groups_speed; sys.path.insert(0, sys.argv[1]); from lighthouse.testing import serve; "
            "serve.serve(int(sys.argv[2]), before=groups_speed.merged_home)")
    proc = subprocess.Popen([sys.executable, "-c", code, checkout, str(port)], cwd=checkout, env=env,
                            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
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
    ap.add_argument("--rounds", type=int, default=9)
    ap.add_argument("--port", type=int, default=56180, help="the before's; the after's 5 more")
    a = ap.parse_args()
    procs = [serve(a.before, a.port), serve(W, a.port + 5)]
    try:
        env = {**os.environ, "BEFORE": f"http://127.0.0.1:{a.port}/", "AFTER": f"http://127.0.0.1:{a.port + 5}/",
               "OUT": a.out, "ROUNDS": str(a.rounds)}
        return subprocess.run(["node", os.path.join(HERE, "groups_speed.mjs")],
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
