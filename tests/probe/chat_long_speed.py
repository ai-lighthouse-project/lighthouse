"""A very long session's pane in Chat, measured in Chrome on one checkout's page and server: the pane's first open (a
click on its row to its conversation drawn: the agent layer reading it for the first time), the page loaded again with
it open (to the conversation drawn), a second page with it open, and pulls up past the top to earlier turns
(the wheel to the turn above drawn) -- with what came for its view (agents.view's `chat`: its size). On a copy of HOME, a
long_session.py home (cloned: HOME is never written), served by the checkout's platform at PORT (its bundle on Node),
which reaches the checkout's agent service, started before it and stopped after. Run by hand, not by the suite, from the checkout to measure (LIGHTHOUSE: its folder; this one's by
default), with this one's driver, Chrome and Playwright:

    python tests/probe/long_session.py /tmp/long --events 100000
    LIGHTHOUSE=/path/to/other/checkout python tests/probe/chat_long_speed.py /tmp/long before.json [--port 32050]
    python tests/probe/chat_long_speed.py /tmp/long after.json

The checkout's page and platform must be built (`node build.mjs`)."""
import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
W = os.path.abspath(os.environ.get("LIGHTHOUSE") or os.path.dirname(os.path.dirname(HERE)))

ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
ap.add_argument("home")
ap.add_argument("out")
ap.add_argument("--port", type=int, default=32050)
ap.add_argument("--rounds", type=int, default=3)
a = ap.parse_args()
made = json.load(open(os.path.join(a.home, "long_session.json")))
tmp = tempfile.mkdtemp(prefix="gx-long-")                  # (short: the daemon's socket is in the home)
home = os.path.join(tmp, "home")                           # Lighthouse's, ag's in its ag/
subprocess.run(["cp", "-cR", a.home, home], check=True)    # a clone (APFS): HOME itself never written
env = {k: v for k, v in os.environ.items() if k not in ("LIGHTHOUSE_PLATFORM", "LIGHTHOUSE_AGENT", "ANTHROPIC_BASE_URL")}
env.update(LIGHTHOUSE_HOME=home, LIGHTHOUSE_DAEMON_STOPS_WITH_PLATFORM="1",
           CLAUDE_CONFIG_DIR=os.path.join(tmp, "claude"),
           PYTHONPATH=os.pathsep.join([W, os.path.join(W, "lighthouse/sdk")]))
ready = os.path.join(tmp, "address")
log = open(os.path.join(tmp, "server.log"), "wb")
agents = subprocess.Popen([sys.executable, "-P", "-m", "lighthouse.agents.service", "--home", home], cwd=W, env=env,
                          stdout=log, stderr=subprocess.STDOUT)
server = subprocess.Popen(["node", "--disable-warning=ExperimentalWarning",
                           os.path.join(W, "lighthouse", "platform", "dist", "platform.mjs"), "--home", home, "--host",
                           "127.0.0.1", "--port", str(a.port), "--no-open", "--no-build", "--no-first-run",
                           "--live-updates", "--ready-file", ready], cwd=W,
                          env={**env, "LIGHTHOUSE_PLATFORM_PYTHON": sys.executable}, stdout=log, stderr=subprocess.STDOUT)
try:
    for _ in range(600):
        if os.path.exists(ready) or server.poll() is not None:
            break
        time.sleep(0.1)
    if not os.path.exists(ready):
        raise SystemExit(f"the server did not start: {os.path.join(tmp, 'server.log')}")
    dash = f"http://127.0.0.1:{a.port}/"
    r = subprocess.run(["node", os.path.join(HERE, "chat_long_speed.mjs")],
                       cwd=os.path.join(os.path.dirname(os.path.dirname(HERE)), "frontend/compositor"),
                       env={**env, "DASH": dash, "CHANNEL": made["channel"], "GROUP": made["group"], "OUT": a.out,
                            "WHICH": W, "ROUNDS": str(a.rounds), "EVENTS": str(made["events"]),
                            "TURNS": str(made["turns"])})
    sys.exit(r.returncode)
finally:
    server.terminate()
    try:
        server.wait(30)
    except subprocess.TimeoutExpired:
        server.kill()
    subprocess.run([sys.executable, "-m", "lighthouse.agents.service", "--home", home, "--stop"], cwd=W, env=env,
                   capture_output=True, timeout=60)
    shutil.rmtree(tmp, ignore_errors=True)
