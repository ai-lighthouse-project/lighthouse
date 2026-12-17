"""What the reader feels of the agent pane's views (DESIGN.md, "The end", step 4: History, Details, Messages and the
Transcript), drawn by the page itself or by Chat's panel in a frame of its own (step 4c: ?chat-frame, before the
switch), measured in Chrome on one platform of this checkout on the browser tests' home (tests/web_home.py --serve:
the Claude Code and Codex actors of recorded sessions), a round of each in turn, from a fresh page load: an actor's
pane first opened (a click on its row to its Chat drawn), the other actor switched to and back, Details opened (to its
Actor part, which needs the agent's detail), History opened (to its rows) and switched to the other actor (to its
turns), the Transcript and Messages opened from Details. Each timed from the press to the first frame that shows it,
where the pane draws. Needs the page built and Chrome; run by hand, not by the suite:

    python tests/probe/views_speed.py out.json [--rounds N] [--port P]

Each actor's latest message -- what says its pane is drawn -- read on the page's own connection (agents.events of its
user messages; GET /api/history before step 15.0 dropped it); the list in the Sidebar's frame, Chat's pane in its own
(the page drawing neither since). LIGHTHOUSE_TEST_SERVER: another platform's command in place of this checkout's (its
bundle on Node: lighthouse/cli/supervised.py's `ts_command`), as the harness takes it.

Measured 2026-11-25 (step 4a, two checkouts) and 2026-11-26 (step 4c, page and frame): DESIGN.md, "The end", step 4."""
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


def latest_asks(port: int) -> dict:
    """{channel: the first words (30 characters of its first line) of its latest message}, of each actor of the
    platform at `port`: what Chat shows of it."""
    sys.path.insert(0, W)
    from lighthouse.testing.system import System
    with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/home", timeout=30) as answer:
        home = json.load(answer)
    page = System(port, f"http://127.0.0.1:{port}", timeout=60)
    out = {}
    try:
        for g in home["gatherers"]:
            for a in g["agents"]:
                got = page.call("agents.events", {"channel": a["channel"], "group": g["name"],
                                                  "types": ["user_message"], "limit": 50, "preview": 0})
                words = [((e.get("properties") or {}).get("words") or e.get("text") or "").strip()
                         for e in (got.get("value") or {}).get("events") or []]
                words = [w for w in words if w]
                out[a["channel"]] = words[-1].split("\n")[0][:30] if words else ""
    finally:
        page.close()
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("out")
    ap.add_argument("--rounds", type=int, default=7)
    ap.add_argument("--port", type=int, default=54510)
    a = ap.parse_args()
    proc = serve(W, a.port)
    try:
        env = {**os.environ, "DASH": f"http://127.0.0.1:{a.port}/", "OUT": a.out, "ROUNDS": str(a.rounds),
               "ASKS": json.dumps(latest_asks(a.port))}
        return subprocess.run(["node", os.path.join(HERE, "views_speed.mjs")], cwd=os.path.join(W, "frontend/compositor"),
                              env=env).returncode
    finally:
        proc.terminate()                    # serve.py stops its platform and daemon, and removes its home
        try:
            proc.wait(60)
        except subprocess.TimeoutExpired:
            proc.kill()


if __name__ == "__main__":
    sys.exit(main())
