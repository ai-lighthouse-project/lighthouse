"""What the user feels of Chat in the page (DESIGN.md, "The end", step 4: Chat ported to the page's `lighthouse`), measured
in Chrome on one checkout's page and server: a pane's first open (the page loaded to its first actor's conversation
drawn), switching to an actor not shown on the page yet and to one shown before (a click on its row to its conversation
drawn), a sent message (Enter to the message drawn, to the server's view of the conversation having it, to the
agent's harness having it in its terminal, and to the group's log keeping it: its `chat_sent`), a question answered
(the page's agents.answer to the platform's answer, to the harness having its key, and to its `answer_given` kept) and
Esc (the key to the platform's answer); and the pane's own costs where it is Chat's panel (step 4c): a key typed in its
message box to the frame showing it, a global shortcut from there, a press in it to the page marking it focused
(focusPress) and to its frame drawing that mark (focusShown), and the memory of four panes side by side. Each measured
where the pane draws -- the page, or Chat's frame -- on a clock both share. On a black-box platform
(lighthouse.testing) on a scratch home -- the test home's two actors and their conversations, and a session of
its own whose terminal's harness is a stand-in (terminal_speed_ag.py, which says when it read what) -- the checkout's
own page and platform, built. Run by hand, not by the suite, once for each checkout to compare (LIGHTHOUSE: its folder;
this one's by default: its harness, and so its platform's bundle, first on the path), from that checkout's folder,
with this one's page, Chrome and Playwright:

    cd /path/to/other/checkout && LIGHTHOUSE=$PWD python /path/to/this/tests/probe/chat_speed.py before.json
    python tests/probe/chat_speed.py after.json

The platform reaches its agents as `lighthouse` runs it, through the home's agent service (the harness runs a supervisor
since step 15.0; step 4a's numbers had them in its process). `ag home insert`, where the checkout's
platform still runs it for its own writes, is ag's own (the stand-in's PROBE_REAL_INSERT): what it costs is in the
numbers. PROBE_SERVER: the server's command instead (a profiling wrapper, say), the harness's flags after it.

Measured 2026-11-25 (step 4a): DESIGN.md's step 4 says the numbers; 2026-11-26 (step 13b's follow-up: the agent
layer's own writes in its process), DESIGN.md's step 13b."""
import contextlib
import io
import os
import shlex
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
W = os.path.abspath(os.environ.get("LIGHTHOUSE") or os.path.dirname(os.path.dirname(HERE)))
OUT = os.path.abspath(sys.argv[1])
PATHS = [W, os.path.join(W, "lighthouse/sdk")]
sys.path[:0] = PATHS
os.environ["PYTHONPATH"] = os.pathsep.join(PATHS)          # the server's, its daemon's, the stand-in's ag: this checkout's
os.environ.pop("LIGHTHOUSE_PLATFORM", None)
os.environ.pop("LIGHTHOUSE_AGENT", None)
tmp = tempfile.mkdtemp(prefix="gx-chat-")                  # (short: the daemon's socket is in the home)
os.environ["LIGHTHOUSE_HOME"] = os.path.join(tmp, "home")     # Lighthouse's home, ag's in its ag/
os.environ["LIGHTHOUSE_HOME"] = os.path.join(tmp, "home")
os.environ["LIGHTHOUSE_STUB_HARNESS"] = f"{sys.executable} {os.path.join(HERE, 'terminal_speed_ag.py')}"
os.environ["CLAUDE_CONFIG_DIR"] = os.path.join(tmp, "claude")
os.environ["PROBE_GOT"] = os.path.join(tmp, "got.jsonl")
os.environ["PROBE_REAL_INSERT"] = "1"
os.environ.setdefault("PROBE_BOX", "1")                  # "0": no message box (step 4a's stand-in)
os.environ["LIGHTHOUSE_DAEMON_STOPS_WITH_PLATFORM"] = "1"
agents = "supervised"
if os.environ.get("PROBE_SERVER"):
    os.environ["LIGHTHOUSE_TEST_SERVER"] = os.environ["PROBE_SERVER"]
from lighthouse.testing.home import build  # noqa: E402
from lighthouse.testing import Platform  # noqa: E402

with contextlib.redirect_stderr(io.StringIO()):
    build(os.environ["LIGHTHOUSE_HOME"], "g", cwd=tmp)
work = os.path.join(tmp, "work")
os.makedirs(work)
d = Platform(live_updates=True)
try:
    sid = d.post("/api/sessions", {"gatherer": "g", "cwd": work, "harness": "claude"})["session_id"]
    with d.system() as page:                                                 # its terminal open: a message typed there
        page.call("agents.terminal", {"channel": sid, "cols": 120, "rows": 40, "open": True})
    sid2 = d.post("/api/sessions", {"gatherer": "g", "cwd": work, "harness": "claude"})["session_id"]   # a fourth pane's
    home = d.get("/api/home")
    actors = [a["channel"] for g in home["gatherers"] if g["name"] == "g" for a in g["agents"]
              if a["channel"] not in (sid, sid2)]
    env = {**os.environ, "DASH": d.url, "SID": sid, "SID2": sid2, "ACTORS": ",".join(actors), "OUT": OUT, "WHICH": W,
           "AGENTS": agents, "PYTHON": sys.executable, "ASK": os.path.join(HERE, "chat_speed_ask.py")}
    r = subprocess.run(["node", os.path.join(HERE, "chat_speed.mjs")],
                       cwd=os.path.join(os.path.dirname(os.path.dirname(HERE)), "frontend/compositor"), env=env)
    sys.exit(r.returncode)
finally:
    d.close()
    shutil.rmtree(tmp, ignore_errors=True)
