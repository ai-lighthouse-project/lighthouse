"""LocalAgentAPI's history calls (lighthouse/agents/service/handlers/history.py): each answers what the view's function
does -- the reads of a group's log (lighthouse/agents/knowledge/: events.py's, reads.py's, group.py's, tasks.py's,
files.py's), a group with no log's error included -- ag asked to build an agent's history (runtime/builds.py), the
group's model asked of a prompt as a job (runtime/jobs.py), and their errors as AgentAPI's."""
import json
import os
import sqlite3
import sys
import tempfile
import threading
import unittest
import unittest.mock
import urllib.error
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import _suite_home  # noqa: E402,F401 - the suite's home, never the user's, before anything reads one
from lighthouse.agents.execution.runtime import builds  # noqa: E402
from lighthouse.agents.knowledge.history import events as view_events
from lighthouse.agents.knowledge.history import reads as view_reads
from lighthouse.agents.execution.runtime import jobs  # noqa: E402
from lighthouse.agents.knowledge.history import files, group as group_view, parts, tasks as view_tasks  # noqa: E402
from lighthouse.core import home as platform_home  # noqa: E402
from lighthouse.agents.model.errors import NotFound, Refused  # noqa: E402
from lighthouse.agents.service.handlers import AgentParts, LocalAgentAPI  # noqa: E402
from test_platform import HomeBase  # noqa: E402
from test_platform_files import asked, call, result, said  # noqa: E402
from test_platform_history import HistoryBase  # noqa: E402


def local_api(calls=None) -> LocalAgentAPI:
    """LocalAgentAPI with no sessions: the history calls need none (`calls`: the Server's call log, if any)."""
    return LocalAgentAPI(AgentParts(sessions=None, hub=None, calls=calls))


class CallLog:
    """The Server's call log (server.py's `_Calls`), holding the calls given."""

    def __init__(self, calls):
        self.calls = calls

    def get(self):
        return self.calls


class AgentReadsTest(HomeBase):
    """One agent's reads of a home's gatherer g: c1 with reads, a build and tasks; c2 with an event."""

    def setUp(self):
        super().setUp()
        self.agents = local_api()

    def test_detail_is_data_s_agent_with_the_server_s_call_log(self):
        self.assertEqual(self.agents.detail("c1", group="g"), view_reads.agent("g", "c1"))
        self.log_call("1-a-1-summarize.json", purpose="summarize", model="openai/gpt-4o-mini", seconds=1.0, error=None,
                      started="2000-01-01T00:00:00+00:00", usage={"prompt_tokens": 10, "completion_tokens": 1},
                      job={"gatherer": "g", "job": "build", "id": 1, "properties": {"channel": "c1"}})
        self.assertEqual(self.agents.detail("c1", group="g")["llm"]["total"]["calls"], 1)     # the log, read now
        kept = local_api(CallLog([]))                                                          # the Server's, as it has it
        self.assertEqual(kept.detail("c1", group="g"), view_reads.agent("g", "c1", []))
        self.assertEqual(kept.detail("c1", group="g")["llm"]["total"]["calls"], 0)
        self.assertNotIn("error", self.agents.detail("c1", group="nope"))   # one log: any group's name reads it

    def test_the_call_log_kept_between_reads_reads_only_the_files_new_or_changed(self):
        """reads.py's CallLog keeps each file's call between reads: a new file read, one changed read again, one gone
        let go of, one half written read once whole, the rest not opened again -- each read what a whole read gives."""
        log = view_reads.CallLog()
        folder = os.path.join(platform_home.agent_folder(platform_home.HOME), "logs", "llm")
        call = dict(purpose="summarize", model="m", seconds=1.0, error=None, started="2000-01-01T00:00:00+00:00",
                    usage={"prompt_tokens": 10, "completion_tokens": 1},
                    job={"gatherer": "g", "job": "build", "id": 1, "properties": {"channel": "c1"}})
        opened, counting = [], [False]
        real = view_reads._call_of

        def call_of(path):
            if counting[0]:
                opened.append(os.path.basename(path))
            return real(path)

        def read():
            """The call log read again now: [each call's seconds], and the files it opened."""
            log.changed()                                    # (as a call logged tells it: read again at once)
            counting[0] = True
            got = log.get()
            counting[0] = False
            self.assertEqual(got, view_reads.llm_calls())   # what a read whole gives
            seen = sorted(opened)
            opened.clear()
            return [c["seconds"] for c in got], seen
        with unittest.mock.patch.object(view_reads, "_call_of", side_effect=call_of):
            self.log_call("1-a-1-summarize.json", **call)
            self.log_call("2-a-2-summarize.json", **{**call, "seconds": 2.0})
            self.assertEqual(read(), ([1.0, 2.0], ["1-a-1-summarize.json", "2-a-2-summarize.json"]))
            self.assertEqual(read(), ([1.0, 2.0], []))                                    # nothing changed: none opened
            self.log_call("3-a-3-summarize.json", **{**call, "seconds": 3.0})            # a new one
            self.assertEqual(read(), ([1.0, 2.0, 3.0], ["3-a-3-summarize.json"]))
            self.log_call("2-a-2-summarize.json", **{**call, "seconds": 22.0, "error": "it failed"})   # changed
            self.assertEqual(read(), ([1.0, 22.0, 3.0], ["2-a-2-summarize.json"]))
            os.remove(os.path.join(folder, "1-a-1-summarize.json"))                       # gone
            self.assertEqual(read(), ([22.0, 3.0], []))
            with open(os.path.join(folder, "4-a-4-summarize.json"), "w") as fh:          # half written: not yet a call
                fh.write('{"purpose": "summ')
            self.assertEqual(read(), ([22.0, 3.0], ["4-a-4-summarize.json"]))
            self.assertEqual(read(), ([22.0, 3.0], []))                                    # (as it was: not again)
            self.log_call("4-a-4-summarize.json", **{**call, "seconds": 4.0})            # written whole
            self.assertEqual(read(), ([22.0, 3.0, 4.0], ["4-a-4-summarize.json"]))

    def test_a_read_item_by_item_or_by_kind(self):
        last = self.reads[-1]
        self.assertEqual(self.agents.read(last, group="g"), view_reads.context("g", last))
        self.assertTrue(self.agents.read(last, group="g")["items"])
        self.assertEqual(self.agents.read_by_kind(last, group="g"), view_reads.read("g", last))
        self.assertTrue(self.agents.read_by_kind(last, group="g")["groups"])

    def test_the_transcript_and_the_agent_s_own_history(self):
        everything = self.agents.transcript("c1", group="g")
        self.assertEqual(everything, view_events.transcript("g", "c1"))
        rows = [i["row_id"] for i in everything["items"]]
        self.assertEqual(self.agents.transcript("c1", group="g", after=rows[0]), view_events.transcript("g", "c1", after=rows[0]))
        self.assertEqual(self.agents.transcript("c1", group="g", before=rows[-1]),
                         view_events.transcript("g", "c1", before=rows[-1]))
        self.assertEqual(self.agents.agent_history("c1", 1, 5, group="g"), view_reads.history("g", "c1", 1, 5))
        self.assertEqual(self.agents.agent_history("c1", 3, group="g"), view_reads.history("g", "c1", 3))


class GroupHistoryTest(HistoryBase):
    """A group's history: gatherer g, c1 in two turns with ag's two tasks, c2 with one message."""

    def test_the_group_s_events_its_tasks_one_event_and_a_search(self):
        api = self.agents
        self.assertEqual(api.group_events("g"), group_view.events("g"))
        light = api.group_events("g", agent="c1", after=4, limit=2, preview=4)
        self.assertEqual([(e["row_id"], e["text"]) for e in light["events"]], [(5, "Depl"), (7, "now ")])
        self.assertTrue(light["more"])
        self.assertEqual(api.group_events("nope"), {"events": [], "more": False})   # one log: a group with no records
        self.assertEqual(api.tasks("g"), view_tasks.tasks("g"))
        self.assertEqual([t["name"] for t in api.tasks("g", agent="c1")["tasks"]], ["Deploy", "Roll back"])
        self.assertEqual(api.tasks("g", agent="c2"), {"tasks": [], "builds": {"c2": {"since": 1}}})
        self.assertEqual(api.event_parts(3, group="g"), parts.event_parts("g", 3))
        self.assertIn("error", api.event_parts(99, group="g"))
        self.assertEqual(api.find("g", "ROLL"), group_view.find("g", "ROLL"))
        self.assertEqual(api.find("g", "ROLL", around=4)["hits"][0], {"row_id": 7, "text": "now roll it ",
                                                                       "before": False, "after": True})
        self.assertEqual([h["row_id"] for h in api.find("g", "make deploy", agent="c1")["hits"]], [3, 5])
        self.assertEqual(api.find("g", "deploy", agent="c2"), {"hits": [], "more": False})

    def test_picked_events_whole_or_as_stored(self):
        picked = self.agents.picked_events("g", [[2, 5], 6, 8])
        self.assertEqual(picked["rows"], [[2, 6], [8, 8]])
        self.assertEqual([(e["row_id"], e["channel"]) for e in picked["events"]],
                         [(2, "c1"), (3, "c1"), (4, "c1"), (5, "c1"), (6, "c2"), (8, "c1")])
        self.assertEqual(picked["events"][1]["parts"][0]["input"], {"command": "make deploy"})
        self.assertEqual(picked["agents"], {"c1": {"cwd": None, "user_messages": [2, 7]},
                                            "c2": {"cwd": None, "user_messages": [6]}})
        stored = self.agents.stored_events("g", [[1, 2]])
        self.assertEqual([(e["row_id"], e["type"]) for e in stored], [(1, "context"), (2, "user_message")])
        self.assertEqual(stored[1]["payload"]["content"][0]["text"], "deploy the site")       # parsed
        self.assertEqual(stored[1]["at"], "2026-10-24T10:00:00+00:00")                       # as stored
        for picked in ([], [[1, 10 ** 9]], ["x"], [[90, 99]]):
            with self.subTest(picked=picked), self.assertRaises(Refused):
                self.agents.picked_events("g", picked)
        self.assertEqual(len(self.agents.stored_events("nope", [1])), 1)   # one log: any group's name reads it

    def test_a_build_is_ag_s_and_what_it_says_came_of_it(self):
        class Done:
            returncode, stdout, stderr = 0, '{"started": 7, "messages": 12}\n', ""
        with unittest.mock.patch.object(builds.subprocess, "run", return_value=Done()) as run, \
                unittest.mock.patch.object(builds.sessions, "home_command", return_value=["home"]):
            self.assertEqual(self.agents.build("c1", group="g"), {"started": 7, "messages": 12})
        self.assertEqual(run.call_args[0][0][:3], ["home", "build", "g"])
        with self.assertRaises(Refused) as refused:
            self.agents.build("", group="g")
        self.assertEqual(str(refused.exception), "which actor's history to build")
        with unittest.mock.patch.object(builds.subprocess, "run", side_effect=OSError("no ag")), \
                unittest.mock.patch.object(builds.sessions, "home_command", return_value=["home"]):
            with self.assertRaises(Refused) as refused:
                self.agents.build("c1", group="g")
        self.assertEqual(str(refused.exception), "could not run ag: no ag")

    def asking(self, answers):
        """The context service's `complete`, as a job asks it -- a client of its own -- stood in by `answers(**args)`;
        what each was asked, and each client's close, kept."""
        from lighthouse.agents.protocols import context_client
        from lighthouse.utils import rpc
        seen = {"asked": [], "closed": threading.Event(), "connected": []}

        class Link:
            def close(self):
                seen["closed"].set()

        class Asks:
            rpc = Link()

            def complete(self, **args):
                seen["asked"].append(args)
                return answers(**args)

        def connect(path, **options):
            seen["connected"].append((path, options))
            return Asks()
        seen["rpc"] = rpc
        return seen, (unittest.mock.patch.object(context_client, "connect", connect),
                      unittest.mock.patch.object(jobs, "_socket", return_value="/run/context.sock"))

    def test_the_model_asked_of_a_prompt_is_a_job_with_its_answer_in_it(self):
        seen, patches = self.asking(lambda **args: {"text": "It deployed.", "model": "m/x", "error": ""})
        prompt = "Summarize it.\n\n# The history\n\n# Session c1 ✓"
        with patches[0], patches[1]:
            job_id = self.agents.complete("g", prompt, "Sum it up.", purpose="platform-summary", agent="c1")
            done = self.agents.job(job_id, wait=10)
        self.assertEqual({k: done[k] for k in ("id", "group", "purpose", "agent", "running", "model", "output", "error")},
                         {"id": job_id, "group": "g", "purpose": "platform-summary", "agent": "c1", "running": False,
                          "model": "m/x", "output": "It deployed.", "error": ""})
        self.assertIsNotNone(done["finished"])
        self.assertEqual(seen["asked"], [{"group": "g", "prompt": prompt, "system": "Sum it up.",
                                          "purpose": "platform-summary", "seconds": jobs.TIMEOUT,
                                          "properties": {"channel": "c1"}, "job": job_id}])   # put to the agent named
        self.assertEqual([p for p, _ in seen["connected"]], ["/run/context.sock"])          # a connection of its own
        self.assertTrue(seen["closed"].is_set())
        self.assertEqual(done["prompt_tokens"], len(prompt) // 4)
        with self.assertRaises(NotFound):
            self.agents.job("0123456789ab")
        self.agents.stop_job("0123456789ab")                                            # none: nothing to stop

    def test_no_answer_or_no_service_says_why(self):
        seen, patches = self.asking(lambda **args: {"text": "", "model": "m/x", "error": "rate limited"})
        with patches[0], patches[1]:
            done = self.agents.job(self.agents.complete("g", "# The history", "Sum it up."), wait=10)
        self.assertEqual((done["model"], done["output"], done["error"], done["agent"]), ("m/x", "", "rate limited", None))
        self.assertEqual(seen["asked"][0]["properties"], {})                            # no agent named: the group's
        with unittest.mock.patch.object(jobs, "_socket", return_value=None):
            done = self.agents.job(self.agents.complete("g", "# The history", "Sum it up."), wait=10)
        self.assertEqual(done["error"], "could not ask the context service: no context service named (the agent "
                                        "service ensures it)")

    def test_a_job_stopped_says_so(self):
        started = threading.Event()

        def waits(**args):                             # until hung up on: the service then stops its job
            started.set()
            if not seen["closed"].wait(10):
                return {"text": "too late", "model": "m/x", "error": ""}
            raise seen["rpc"].Lost("the connection ended")
        seen, patches = self.asking(waits)
        with patches[0], patches[1]:
            job_id = self.agents.complete("g", "# The history", "Sum it up.")
            self.assertTrue(started.wait(10))
            self.assertTrue(self.agents.job(job_id)["running"])
            self.agents.stop_job(job_id)
            done = self.agents.job(job_id, wait=10)
        self.assertEqual((done["running"], done["error"], done["agent"]), (False, "stopped", None))


class FilesCallsTest(unittest.TestCase):
    """An agent's files and a call's image, in a gatherer database of the test's own: c1 edited a file and read an
    image."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.saved = platform_home.point_at(self.tmp.name)   # Lighthouse's home; ag's its ag/
        self.addCleanup(setattr, platform_home, "HOME", self.saved)
        os.makedirs(os.path.join(platform_home.HOME, "groups"))
        open(os.path.join(platform_home.HOME, "groups", "g.toml"), "w").close()
        conn = sqlite3.connect(os.path.join(platform_home.HOME, "log.db"))
        conn.executescript("""CREATE TABLE event_types (event_type_id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE, created_at TEXT NOT NULL);
            CREATE TABLE events (row_id INTEGER PRIMARY KEY, inserted_at TEXT NOT NULL, event_id TEXT, event_type_id INTEGER NOT NULL,
              payload_json TEXT NOT NULL, tokens INTEGER NOT NULL, text TEXT, counted INTEGER, p_channel);""")
        image = ("tool_output", {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "i1", "content": [
            {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": "iVBORw0KGgo="}}]}]})
        for at, (kind, payload) in enumerate([
                asked("fix b"), call("e1", "Edit", {"file_path": "/w/b.py", "old_string": "x = 1", "new_string": "x = 2"}),
                result("e1", "ok"), call("i1", "Read", {"file_path": "/w/shot.png"}), image, said("Fixed.")]):
            got = conn.execute("SELECT event_type_id FROM event_types WHERE name = ?", (kind,)).fetchone()
            type_id = got[0] if got else conn.execute("INSERT INTO event_types (name, created_at) VALUES (?, '')",
                                                      (kind,)).lastrowid
            conn.execute("INSERT INTO events (inserted_at, event_type_id, payload_json, tokens, p_channel) VALUES "
                         "(?, ?, ?, 1, 'c1')", (f"2026-10-24 09:00:{at:02d}", type_id, json.dumps(payload)))
        touched = conn.execute("INSERT INTO event_types (name, created_at) VALUES ('file_touched', '')").lastrowid
        conn.execute("INSERT INTO events (inserted_at, event_id, event_type_id, payload_json, tokens, p_channel) VALUES "
                     "('2026-10-24 09:00:02', 'file_touched:e1:modified:/w/b.py', ?, ?, 1, 'c1')",   # as ag's hook records it
                     (touched, json.dumps({"call": "e1", "path": "/w/b.py", "how": "modified", "checked": True, "named": True,
                                           "detail": {"hunks": [{"at": 1, "old": ["x = 1"], "new": ["x = 2"]}]}})))
        conn.commit()
        conn.close()
        self.image_row = 5
        self.agents = local_api()

    def test_a_file_s_changes_are_chat_s_backend_s_of_the_events(self):
        import chat_backend                                  # (AgentAPI's `files` and `file_changes`: gone, step 11b)
        changed = chat_backend.changes("g", "c1", "/w/b.py", 0, "/w")
        self.assertEqual([c["call"]["input"]["new_string"] for c in changed["changes"]], ["x = 2"])
        self.assertFalse(hasattr(self.agents, "files") or hasattr(self.agents, "file_changes"))

    def test_an_image_or_none(self):
        self.assertEqual(self.agents.image(self.image_row, "i1", group="g"), ("image/png", b"\x89PNG\r\n\x1a\n"))
        for row, call_id, group in ((self.image_row, "other", "g"), (1, "i1", "g")):
            with self.subTest(row=row, call_id=call_id, group=group), self.assertRaises(NotFound):
                self.agents.image(row, call_id, group=group)


if __name__ == "__main__":
    unittest.main()
