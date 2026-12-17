"""Keystroke to echo and output throughput of an agent's terminal in the page (DESIGN.md, "The end", step 3), through the
page's `lighthouse` (the old way, the page's own routes over the /api/ws mux, went in step 15.0) (agents.type and agents.terminal over /_lighthouse/ws, bytes in binary frames) -- the page's own code for
each (window.agPage's stream and lighthouse), in Chrome, alternately, five rounds: each 50 keys typed one at a time (after
ten to warm up), each timed till its echo shows, and 8 MB printed at once, timed to its last byte. On a black-box
platform (lighthouse.testing) on a scratch home, its terminal's harness a stand-in (terminal_speed_ag.py).
Needs the page built and Chrome; run by hand, not by the suite:

    python tests/probe/terminal_speed.py out.json

Measured 2026-11-25 (step 3, an M-series Mac with other test runs going): echo median 2.2 -> 1.6 ms (p95 4.0 -> 2.7),
1.3 -> 1.0 ms with the machine quieter; throughput 2.1-2.4 MB/s both ways, bounded by the terminal's pty, not the
transport."""
import json, os, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
W, OUT = os.path.dirname(os.path.dirname(HERE)), sys.argv[1]
sys.path[:0] = [W, os.path.join(W, "lighthouse/sdk")]
os.environ.pop("LIGHTHOUSE_PLATFORM", None); os.environ.pop("LIGHTHOUSE_AGENT", None)
tmp = tempfile.mkdtemp(prefix="lighthouse-measure-")
os.environ["LIGHTHOUSE_HOME"] = os.path.join(tmp, "home")     # Lighthouse's home, ag's in its ag/
os.environ["LIGHTHOUSE_HOME"] = os.path.join(tmp, "home")
os.environ["LIGHTHOUSE_STUB_HARNESS"] = f"{sys.executable} {os.path.join(HERE, 'terminal_speed_ag.py')}"
os.environ["CLAUDE_CONFIG_DIR"] = os.path.join(tmp, "claude")
import contextlib, io
from lighthouse.testing.home import build
from lighthouse.testing import Platform
with contextlib.redirect_stderr(io.StringIO()):
    build(os.environ["LIGHTHOUSE_HOME"], "g", cwd=tmp)
work = os.path.join(tmp, "work"); os.makedirs(work)
with open(os.path.join(os.environ["LIGHTHOUSE_HOME"], "config.toml"), "w") as fh:
    fh.write('[agents]\nchat = "terminal"\n')
d = Platform(live_updates=True)
try:
    sid = d.post("/api/sessions", {"gatherer": "g", "cwd": work, "harness": "claude"})["session_id"]
    with d.system() as page:                                                 # its terminal opened, as the page opens it
        page.call("agents.terminal", {"channel": sid, "cols": 120, "rows": 40, "open": True})
    env = {**os.environ, "DASH": d.url, "SID": sid, "OUT": OUT}
    r = subprocess.run(["node", os.path.join(HERE, "terminal_speed.mjs")], cwd=os.path.join(W, "frontend/compositor"), env=env)
    sys.exit(r.returncode)
finally:
    d.close()
