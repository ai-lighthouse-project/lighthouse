"""What the reader feels of a new tab's page (DESIGN.md, "The end", step 9: the Launcher -- the page's own new-tab page,
then the Launcher's panel in the new_tab slot), measured in Chrome on two checkouts side by side -- each its own
platform on the browser tests' home (tests/web_home.py --serve), its page as that checkout built it, a stand-in
`claude` on its PATH so a new actor can be started (none of its process is waited for) -- a round of each in turn,
from a fresh page load: a new tab opened ("+" to its box in focus, its line drawn: the first after the page loads, and
one after it), an update arriving (a group's title changed by the server, to the "In" chip saying it), an app opened
from it (a press on Notepad to its panel shown in the tab), and Enter (a new actor started, to the tab showing it).
Each timed by the documents' own clocks (performance.timeOrigin + now(): the page's and the frame's on one time
line), from the press to the first frame that shows it. Needs both pages built and Chrome; run by hand, not by the
suite:

    python tests/probe/launcher_speed.py out.json --before <checkout> [--after <checkout>] [--rounds N]

Measured 2026-11-26 (step 9): see DESIGN.md, "The end", step 9's as built."""
import argparse
import os
import stat
import subprocess
import sys
import tempfile
import time
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
W = os.path.dirname(os.path.dirname(HERE))


def serve(checkout: str, port: int, path: str) -> subprocess.Popen:
    """`checkout`'s platform on the browser tests' home at `port`, `path` first on its PATH, until stopped."""
    env = {k: v for k, v in os.environ.items() if k not in ("LIGHTHOUSE_PLATFORM", "LIGHTHOUSE_AGENT")}
    env["PYTHONPATH"] = os.pathsep.join([checkout, os.path.join(checkout, "lighthouse/sdk")])
    env["PATH"] = os.pathsep.join([path, env.get("PATH", "")])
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
    ap.add_argument("--before", required=True, help="the checkout to compare with (its page built)")
    ap.add_argument("--after", default=W, help="the checkout measured (default: this one)")
    ap.add_argument("--rounds", type=int, default=9)
    ap.add_argument("--port", type=int, default=55760, help="the before's; the after's 5 more")
    a = ap.parse_args()
    bin_dir = tempfile.mkdtemp(prefix="launcher-probe-bin-")
    stand_in = os.path.join(bin_dir, "claude")                 # a harness to start on: its process exits at once
    with open(stand_in, "w", encoding="utf-8") as fh:
        fh.write("#!/bin/sh\nexit 0\n")
    os.chmod(stand_in, os.stat(stand_in).st_mode | stat.S_IXUSR)
    procs = [serve(a.before, a.port, bin_dir), serve(a.after, a.port + 5, bin_dir)]
    try:
        env = {**os.environ, "BEFORE": f"http://127.0.0.1:{a.port}/", "AFTER": f"http://127.0.0.1:{a.port + 5}/",
               "OUT": a.out, "ROUNDS": str(a.rounds)}
        return subprocess.run(["node", os.path.join(HERE, "launcher_speed.mjs")],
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
