"""The Monitor's cards of every actor (apps/monitor/backend: cards.ts's `card`, the platform's monitor.py until step
15): each actor's latest turn made small for its card -- what it was asked, what it is doing now, its newest calls, what
it said last, how many files it worked on of each kind -- of recorded turns: the agent layer's pages of them (events.py,
as AgentAPI's `events` answers), the turn's files and commands as @lighthouse/turns makes them (tests/chat_backend.py: its
driver), then the card as the Monitor's backend makes it, in Node. (The route, its refusals and several actors at once:
the backend's own cards.test.ts.)"""
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import _suite_home  # noqa: E402,F401 - the suite's home, never the user's, before anything reads one
from lighthouse.core import home as platform_home  # noqa: E402
import chat_backend  # noqa: E402
from test_platform_files import asked, call, result, said, thought  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CARDS = os.path.join(ROOT, "apps", "monitor", "backend", "src", "cards.ts")
SAID_CHARS = 600                                         # (cards.ts's)


def card(gatherer: str, channel: str, cwd: str = "") -> dict:
    """The actor's card, as the Monitor's backend makes it of what @lighthouse/turns read of its latest turn."""
    got = chat_backend.files(gatherer, channel, None, cwd)
    done = subprocess.run(["node", "--experimental-strip-types", "--no-warnings", "--input-type=module", "-e",
                           f"import {{ card }} from {json.dumps(CARDS)}; let s = ''; process.stdin.on('data', (d) => "
                           "(s += d)); process.stdin.on('end', () => console.log(JSON.stringify(card(JSON.parse(s)))));"],
                          input=json.dumps(got), capture_output=True, text=True, timeout=60,
                          cwd=os.path.dirname(os.path.dirname(CARDS)))
    if done.returncode:
        raise RuntimeError(done.stderr)
    return json.loads(done.stdout)


@unittest.skipUnless(shutil.which("node"), "no Node on PATH")
class MonitorTest(unittest.TestCase):
    """Gatherer `g` of the test's own: c1 at work in its second turn, c2 done."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.saved = platform_home.point_at(self.tmp.name)   # Lighthouse's home; ag's its ag/
        self.addCleanup(setattr, platform_home, "HOME", self.saved)
        os.makedirs(os.path.join(platform_home.HOME, "groups"))
        open(os.path.join(platform_home.HOME, "groups", "g.toml"), "w").close()
        self.db = os.path.join(platform_home.HOME, "log.db")
        conn = sqlite3.connect(self.db)
        conn.executescript("""CREATE TABLE event_types (event_type_id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE, created_at TEXT NOT NULL);
            CREATE TABLE events (row_id INTEGER PRIMARY KEY, inserted_at TEXT NOT NULL, event_id TEXT, event_type_id INTEGER NOT NULL,
              payload_json TEXT NOT NULL, tokens INTEGER NOT NULL, text TEXT, counted INTEGER, p_channel);""")
        conn.close()
        self.add("c1", asked("look at a.py"), said("It returns 1."),
                 asked("make g return 3"), thought("Read it, then edit."),
                 call("r1", "Read", {"file_path": "/w/a.py"}), result("r1", "1\tdef g():\n2\t    return 2"),
                 call("e1", "Edit", {"file_path": "/w/a.py", "old_string": "    return 2", "new_string": "    return 3"}), result("e1", "ok"),
                 call("s1", "Bash", {"command": "cat > /tmp/x/scratch.txt <<'EOF'\nx\nEOF", "description": "Note it"}), result("s1", ""),
                 call("t1", "Bash", {"command": "python3 -m unittest", "description": "Run the tests"}), result("t1", "FAILED", True),
                 said("A test fails; fixing it."),
                 call("g1", "Grep", {"pattern": "def g", "path": "/w"}), result("g1", "/w/a.py:1:def g():"),
                 call("t2", "Bash", {"command": "python3 -m unittest", "description": "Run the tests again"}),
                 *[("file_touched", {"call": c, "path": p, "how": h, "checked": True, "named": True, "detail": d})   # ag's hook's
                   for c, p, h, d in (("r1", "/w/a.py", "read", {"lines": [[1, ["def g():", "    return 2"]]]}),
                                      ("e1", "/w/a.py", "modified", {"hunks": [{"at": 2, "old": ["    return 2"],
                                                                                "new": ["    return 3"]}]}),
                                      ("s1", "/tmp/x/scratch.txt", "created", {"lines": ["x"]}),
                                      ("g1", "/w/a.py", "hit", {"hits": [[1, "def g():"]]}))])
        self.add("c2", asked("hello"), said("Hi! " + "word " * 200))

    def add(self, channel, *events):
        conn = sqlite3.connect(self.db)
        for typ, payload in events:
            got = conn.execute("SELECT event_type_id FROM event_types WHERE name = ?", (typ,)).fetchone()
            tid = got[0] if got else conn.execute("INSERT INTO event_types (name, created_at) VALUES (?, '')", (typ,)).lastrowid
            eid = f"file_touched:{payload['call']}:{payload['how']}:{payload['path']}" \
                if typ == "file_touched" else None             # (a touch's id, as ag's hook makes it)
            conn.execute("INSERT INTO events (inserted_at, event_id, event_type_id, payload_json, tokens, p_channel) VALUES "
                         "('2026-10-26 08:00:00', ?, ?, ?, 1, ?)", (eid, tid, json.dumps(payload), channel))
        conn.commit()
        conn.close()

    def test_an_actor_at_work(self):
        got = card("g", "c1", "/w")
        self.assertEqual((got["turns"], got["asked"], got["more"]), (2, "make g return 3", 0))
        self.assertEqual(got["now"], {"kind": "call", "text": "Run the tests again"})
        self.assertEqual(got["said"], "A test fails; fixing it.")          # the last it said in this turn
        self.assertEqual(got["calls"], 6)
        self.assertEqual(got["steps"], [                                    # its newest, oldest first
            {"text": "Note it", "running": False, "error": False},
            {"text": "Run the tests", "running": False, "error": True},
            {"text": "Grep def g", "running": False, "error": False},
            {"text": "Run the tests again", "running": True, "error": False}])
        self.assertEqual(got["files"], {"read": 1, "edit": 1})            # not the temporary file, nor the search's hit
        self.assertEqual(got["work"]["doing"], "test")

    def test_an_actor_done_and_one_with_nothing_yet(self):
        got = card("g", "c2")
        self.assertIsNone(got["now"])
        self.assertEqual(got["asked"], "hello")
        self.assertTrue(got["said"].startswith("Hi! word") and got["said"].endswith("…"))
        self.assertLessEqual(len(got["said"]), SAID_CHARS + 1)
        self.assertEqual((got["steps"], got["calls"], got["files"]), ([], 0, {}))
        self.assertEqual(card("g", "nobody"), {"turns": 0})


if __name__ == "__main__":
    unittest.main()
