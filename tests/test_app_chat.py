"""Chat's backend (apps/chat/backend: TypeScript, on @lighthouse/app), built as such an app's is -- one file,
backend/dist/backend.mjs, its manifest's command `node backend/dist/backend.mjs` -- passes the conformance check, and
runs in a platform from the repository's apps/ (a source checkout's): its panel's routes answered for History's records
and the reader's own chat views, kept in its data folder -- and a record running marked the platform's (the process
that started the backend), one left by a platform that is gone shown failed. The cases of the server's routes these
replace (test_platform_history.py's RecordRoutesTest)."""
import json
import os
import sys
import time
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import _suite_home  # noqa: E402,F401 - the suite's home, never the user's, before anything reads one
import lighthouse  # noqa: E402,F401 - this checkout's lighthouse_app first (lighthouse/sdk)
from lighthouse.testing import Platform, HomeBase  # noqa: E402
from lighthouse_app import conformance  # noqa: E402
from node_apps import CHAT, CHAT_BACKEND, built  # noqa: E402

COMMAND = ["node", "backend/dist/backend.mjs"]
REC = {"id": "0123456789ab", "gatherer": "g", "kind": "summary", "status": "done", "output": "## Done", "created": 2}


def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


class ConformanceTest(unittest.TestCase):
    def test_chat_s_backend_conforms(self):
        built(CHAT_BACKEND)
        got = conformance.check(COMMAND, CHAT)
        self.assertTrue(all(passed for _, passed, _ in got), got)
        self.assertEqual([name for name, _, _ in got][:2], ["hello", "open"])
        self.assertIn("@lighthouse/app", got[0][2])


class InAPlatformTest(HomeBase):
    def setUp(self):
        super().setUp()
        built(CHAT_BACKEND)
        data = self.data_folder("chat")                       # what Chat keeps in its data folder: a record, a view
        _write(os.path.join(data, "records", "00000000abcd.json"), json.dumps({**REC, "id": "00000000abcd", "created": 1}))
        _write(os.path.join(data, "views", "mine.js"), "window.mine = 1;")
        self.d = Platform(apps=[CHAT]).within(self)
        self.inst = self.d.open("chat", "g", self.tmp.name)

    def ask(self, method, path, body=None):
        status, got, _ = self.d.app_ask("chat", self.inst, method, path, body)
        return status, got

    def test_its_panel_s_requests_name_no_instance(self):
        """Every agent's pane is Chat's panel, bound to no instance (the agent slot): its requests name none, and are
        answered all the same -- the records and the views are Chat's, not an instance's."""
        self.assertEqual(self.d.app_ask("chat", None, "POST", "records", {"record": REC})[:2], (200, REC))
        self.assertEqual(self.d.app_ask("chat", None, "GET", f"records/{REC['id']}")[:2], (200, REC))
        self.assertEqual(self.d.app_ask("chat", None, "GET", "views")[:2], (200, ["mine.js"]))
        self.assertEqual(self.d.app_ask("chat", None, "DELETE", f"records/{REC['id']}")[:2], (200, {"id": REC["id"]}))

    def test_history_s_records(self):
        self.assertEqual(self.ask("GET", "records?group=g"), (200, [{**REC, "id": "00000000abcd", "created": 1}]))
        self.assertEqual(self.ask("POST", "records", {"record": REC}), (200, REC))
        self.assertEqual(self.ask("GET", f"records/{REC['id']}"), (200, REC))
        self.assertEqual([r["id"] for r in self.ask("GET", "records?group=g")[1]], ["0123456789ab", "00000000abcd"])
        self.assertEqual(self.ask("DELETE", f"records/{REC['id']}"), (200, {"id": REC["id"]}))
        self.assertEqual(self.ask("GET", f"records/{REC['id']}"), (200, None))
        self.assertEqual(self.ask("GET", "records?group=h"), (200, []))
        status, got = self.ask("POST", "records", {"record": {**REC, "kind": "poem"}})
        self.assertEqual((status, got["error"]), (400, "invalid"))
        data = self.d.data_folder("chat")
        self.assertEqual(sorted(os.listdir(os.path.join(data, "records"))), ["00000000abcd.json"])

    def test_a_running_record_is_the_platform_s(self):
        status, kept = self.ask("POST", "records", {"record": {**REC, "status": "running", "created": time.time()}})
        self.assertEqual((status, kept["server"]), (200, self.d.pid))      # the platform that started the backend
        _write(os.path.join(self.d.data_folder("chat"), "records", "0123456789ac.json"),
               json.dumps({**REC, "id": "0123456789ac", "status": "running", "server": 2 ** 22 + 12345}))
        listed = {r["id"]: r for r in self.ask("GET", "records?group=g")[1]}
        self.assertEqual(listed["0123456789ab"]["status"], "running")
        self.assertEqual((listed["0123456789ac"]["status"], listed["0123456789ac"]["error"]),
                         ("failed", "the platform stopped before the model answered"))

    def test_an_agent_s_view_made_of_its_events_through_the_platform(self):
        """Step 11b: Chat's view of an agent made by the backend, of its events -- read through the system tier bound
        to no instance (its panels are bound to none) -- and its status from agents.now: the same as the view its
        driver makes of the same home read here (tests/chat_backend.py). The source identifies the scoped event log,
        while the revision belongs to Chat's running projection. A turn range uses the same source and revision.
        The projection is kept in its data folder, with a turn's files beside it."""
        import chat_backend
        from lighthouse.agents.knowledge.history import events

        for channel in ("c1", "c2"):
            with self.subTest(channel):
                want = chat_backend.of("g", channel, None)
                self.assertTrue(want["turns"])
                source = events.events("g", channel, limit=1, scoped=True).source
                self.assertTrue(source)
                until = time.time() + 10
                while True:      # (its earlier turns by their messages, what each did counted a moment after: step 36)
                    status, got, _ = self.d.app_ask("chat", None, "GET", f"chat/{channel}?group=g")
                    self.assertEqual(status, 200, got)
                    self.assertEqual(got["source"], source)
                    revision = got["history_revision"]
                    self.assertIsInstance(revision, str)
                    self.assertTrue(revision)
                    diff = chat_backend.differences(*chat_backend.held(want, got),
                                                    own=(*chat_backend.OWN, "source", "history_revision"))
                    if not diff or time.time() > until:
                        break
                    time.sleep(0.2)
                self.assertEqual(diff, [])
                for summary in ("", "&summaries=1"):
                    status, earlier, _ = self.d.app_ask("chat", None, "GET",
                                                       f"chat/{channel}?group=g&from=0&to=1{summary}")
                    self.assertEqual(status, 200, earlier)
                    self.assertEqual((earlier["turns_from"], [t["n"] for t in earlier["turns"]]), (0, [0]))
                    self.assertEqual((earlier["source"], earlier["history_revision"]), (source, revision))
        self.assertEqual(self.d.app_ask("chat", None, "GET", "chat/c2")[0], 400)          # whose group?
        status, got, _ = self.d.app_ask("chat", None, "GET", "chat/c2/files?group=g&cwd=/w")
        self.assertEqual((status, got["turn"], got["turns_count"]), (200, got["turns_count"] - 1, len(want["turns"])))
        kept = os.path.join(self.d.data_folder("chat"), "chats", "g", "c2.json")
        until = time.time() + 10
        while not os.path.exists(kept) and time.time() < until:
            time.sleep(0.1)
        self.assertTrue(os.path.exists(kept))

    def test_the_reader_s_own_views(self):
        self.assertEqual(self.ask("GET", "views"), (200, ["mine.js"]))
        status, body, headers = self.d.app_ask("chat", self.inst, "GET", "views/mine.js")
        self.assertEqual((status, body, headers["content-type"]),
                         (200, b"window.mine = 1;", "text/javascript; charset=utf-8"))
        self.assertEqual(self.d.app_ask("chat", self.inst, "GET", "views/none.js")[0], 404)


if __name__ == "__main__":
    unittest.main()
