"""The History view's agent-layer reads: an event as the transcript shows it (lighthouse/agents/knowledge/history/
parts.py); ag asked to build an actor's history (lighthouse/agents/execution/runtime/builds.py); and the context model
asked once (`Home.complete`, what the context service's `complete` job runs for AgentAPI's `complete`), as a policy
asks it. (The view itself, Chat's backend's -- its outline, search, export and model run, apps/chat/backend/src/history/
-- went through the Python server's system tier here until step 15.12a; what the model made, the History view's
records, are Chat's backend's too, tested with it: tests/test_app_chat.py.)"""
import json
import os
import shutil
import sqlite3
import sys
import tempfile
import unittest
import unittest.mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import _suite_home  # noqa: E402,F401 - the suite's home, never the user's, before anything reads one
from lighthouse.agents.service.handlers import AgentParts, LocalAgentAPI  # noqa: E402
from lighthouse.agents.execution.runtime import builds  # noqa: E402
from lighthouse.core import home as platform_home  # noqa: E402
from lighthouse.agents.knowledge.history import parts  # noqa: E402


def said(role, text):
    return {"role": role, "content": [{"type": "text", "text": text}]}


EVENTS = [   # (channel, type, payload, text)
    ("c1", "context", said("system", "You are Claude Code."), None),
    ("c1", "user_message", said("user", "deploy the site"), "deploy the site"),
    ("c1", "tool_call", {"role": "assistant", "content": [{"type": "tool_use", "id": "t1", "name": "Bash",
                                                           "input": {"command": "make deploy"}}]}, None),
    ("c1", "tool_output", {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "t1",
                                                        "content": "deployed ```fenced``` ok"}]}, None),
    ("c1", "agent_message", said("assistant", "Deployed with make deploy."), "Deployed with make deploy."),
    ("c2", "user_message", said("user", "what is the weather"), "what is the weather"),
    ("c1", "user_message", said("user", "now roll it back"), "now roll it back"),
    ("c1", "agent_message", said("assistant", "Rolled back."), "Rolled back."),
]


class HistoryBase(unittest.TestCase):
    """Gatherer g: actor c1 in two turns, ag's two tasks over them; actor c2 with one message."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.saved = platform_home.point_at(self.tmp.name)   # Lighthouse's home; ag's its ag/
        self.addCleanup(platform_home.point_at, self.saved)
        self.agents = LocalAgentAPI(AgentParts(sessions=None, hub=None))      # the history calls need no session
        os.makedirs(os.path.join(platform_home.HOME, "groups"))
        open(os.path.join(platform_home.HOME, "groups", "g.toml"), "w").close()
        conn = sqlite3.connect(os.path.join(platform_home.HOME, "log.db"))
        conn.executescript("""CREATE TABLE event_types (event_type_id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE, created_at TEXT NOT NULL);
            CREATE TABLE events (row_id INTEGER PRIMARY KEY, inserted_at TEXT NOT NULL, event_id TEXT, event_type_id INTEGER NOT NULL,
              payload_json TEXT NOT NULL, tokens INTEGER NOT NULL, text TEXT, counted INTEGER, p_channel);
            CREATE TABLE tasks (channel_key TEXT NOT NULL, task_index INTEGER NOT NULL, name TEXT NOT NULL, description TEXT,
              first_row INTEGER NOT NULL, last_row INTEGER NOT NULL, tokens INTEGER, retention_json TEXT,
              PRIMARY KEY (channel_key, task_index));""")
        types = {}
        for ch, typ, payload, text in EVENTS:
            if typ not in types:
                types[typ] = conn.execute("INSERT INTO event_types (name, created_at) VALUES (?, '')", (typ,)).lastrowid
            conn.execute("INSERT INTO events (inserted_at, event_type_id, payload_json, tokens, text, p_channel) "
                         "VALUES ('2026-10-24T10:00:00+00:00', ?, ?, 5, ?, ?)", (types[typ], json.dumps(payload), text, ch))
        conn.executemany("INSERT INTO tasks VALUES ('c1', ?, ?, ?, ?, ?, 10, '{}')",
                         [(0, "Deploy", "Deploying the site", 1, 5), (1, "Roll back", "Undoing it", 7, 8)])
        conn.commit()
        conn.close()


@unittest.skipUnless(shutil.which("node"), "Chat's backend runs on Node")
class ViewTest(HistoryBase):
    def test_a_build_is_ag_s_to_start(self):
        class Done:
            returncode, stdout, stderr = 0, '{"few": 4}\n', ""
        with unittest.mock.patch.object(builds.subprocess, "run", return_value=Done()) as run, \
                unittest.mock.patch.object(builds.sessions, "home_command", return_value=["home"]):
            self.assertEqual(builds.build("g", "c1"), {"few": 4})
        self.assertEqual(run.call_args[0][0], ["home", "build", "g", "--properties", '{"channel": "c1"}', "--min-messages", "10"])
        with self.assertRaises(builds.BuildError):
            builds.build("g", "")

    def test_one_event_as_the_transcript_shows_it(self):
        got = parts.event_parts("g", 3)
        self.assertEqual([{k: p[k] for k in ("kind", "id", "name", "input")} for p in got["parts"]],
                         [{"kind": "call", "id": "t1", "name": "Bash", "input": {"command": "make deploy"}}])
        self.assertEqual(got["parts"][0]["view"]["command"], "make deploy")                 # as its harness shows it
        self.assertIn("error", parts.event_parts("g", 99))


class CompleteTest(unittest.TestCase):
    """The context model asked once (building.py's `Home.complete`: what the context service's `complete` job runs)."""

    def setUp(self):
        from lighthouse.agents.context.building import Home
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.h = Home(self.tmp.name)

    def ask(self, prompt, *args, llm=None):
        with unittest.mock.patch.object(self.h, "llm", return_value=llm), \
                unittest.mock.patch.object(self.h, "model", return_value="m/x"):
            return self.h.complete(prompt, *args)

    def test_the_answer_or_why_there_is_none(self):
        class Echo:
            def complete(self, prompt, *, system, model, effort, timeout, purpose):
                self.asked = (prompt, system, model, effort, timeout, purpose)
                return "answer to " + prompt

        llm = Echo()
        self.assertEqual(self.ask("the prompt", "be brief", "ask", "", 30, llm=llm),
                         {"text": "answer to the prompt", "model": "m/x", "error": ""})
        self.assertEqual(llm.asked, ("the prompt", "be brief", "m/x", "", 30, "ask"))
        self.assertEqual(self.ask("  ", "", "ask", "", 30, llm=llm), {"text": "", "model": "m/x", "error": "no prompt"})

        class Silent:
            def complete(self, prompt, **kw):
                return ""

        self.assertEqual(self.ask("x", "", "ask", "", 30, llm=Silent())["error"], "the model answered nothing")


if __name__ == "__main__":
    unittest.main()
