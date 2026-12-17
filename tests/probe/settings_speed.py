"""What the reader feels of Settings and the app manager (DESIGN.md, "The end", step H: Settings ported to the page's
`lighthouse`, then a first party app in a panel), measured in Chrome on two checkouts side by side -- each its own
platform on the browser tests' home (tests/web_home.py --serve), its page as that checkout built it -- a round of each
in turn, from a fresh page load: Settings opened from the logo (to its model's box showing the home's model), the app
manager opened from it (to the installed apps' rows), an app from a folder checked (to the dialog asking to install
it), installed (to the note saying so and its row), and uninstalled (to its row gone). Each timed from the press to the
first frame that shows it -- in the page, or in Settings' panel where it draws. Needs both pages built and Chrome; run
by hand, not by the suite:

    python tests/probe/settings_speed.py out.json --before <checkout> [--rounds N]

Measured 2026-11-26 (step H): see DESIGN.md, "The end", Settings' as built."""
import argparse
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
W = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, HERE)

from views_speed import serve  # noqa: E402

#: The app installed and uninstalled each round: a folder of its own, a panel and nothing else.
APP = """name = "probe_pad"
label = "Probe pad"
version = "1"
description = "an app the probe installs and uninstalls"
lighthouse = "1.3"
[panel]
entry = "panel/index.html"
"""


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("out")
    ap.add_argument("--before", required=True, help="the checkout to compare with (its page built)")
    ap.add_argument("--rounds", type=int, default=7)
    ap.add_argument("--port", type=int, default=55380, help="the before's; the after's 5 more")
    a = ap.parse_args()
    folder = os.path.join(tempfile.mkdtemp(prefix="settings-probe-"), "probe_pad")
    os.makedirs(os.path.join(folder, "panel"))
    with open(os.path.join(folder, "app.toml"), "w") as fh:
        fh.write(APP)
    with open(os.path.join(folder, "panel", "index.html"), "w") as fh:
        fh.write("<!doctype html><title>Probe pad</title>")
    procs = [serve(a.before, a.port), serve(W, a.port + 5)]
    try:
        env = {**os.environ, "BEFORE": f"http://127.0.0.1:{a.port}/", "AFTER": f"http://127.0.0.1:{a.port + 5}/",
               "OUT": a.out, "ROUNDS": str(a.rounds), "APP_FOLDER": folder}
        return subprocess.run(["node", os.path.join(HERE, "settings_speed.mjs")],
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
