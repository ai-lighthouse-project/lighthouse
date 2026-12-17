"""The context service's operations (lighthouse/agents/context/ops.py): the manager functions on generic events, the
same for every harness -- asked as the clients of before ask (the tests' lines: context_lines.py, in the test's
process). (Over stdio, as the context server of before ran its workers, until step 22.5b's full restart ended them.)"""

import io
import json
import os
import sqlite3
import _suite_home  # noqa: E402,F401 - the suite's home, never the user's, before anything reads one
from joined import joined  # noqa: E402
import subprocess
import sys
import tempfile
import time
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, REPO)

from lighthouse.agents.context import building as ag_home  # noqa: E402
from context_lines import serve  # noqa: E402
from context_lines import server_for  # noqa: E402
from lighthouse.agents.context.store import paths  # noqa: E402
from lighthouse.agents.execution.harnesses.codex import adaptor as codex  # noqa: E402

DEV = {"type": "message", "role": "developer", "content": [{"type": "input_text", "text": "instructions"}]}


def user(text, n):
    return {"type": "message", "role": "user", "id": f"u{n}", "content": [{"type": "input_text", "text": text}]}


def agent(text, n):
    return {"type": "message", "role": "assistant", "id": f"a{n}",
            "content": [{"type": "output_text", "text": text}]}


def cat(name, n):
    """The agent's own call reading `name`, and its output: what makes a file seen for a notice."""
    return [{"type": "function_call", "id": f"fc{n}", "call_id": f"c{n}", "name": "exec_command",
             "arguments": json.dumps({"cmd": f"cat {name}"})},
            {"type": "function_call_output", "id": f"fco{n}", "call_id": f"c{n}", "output": "x = 1"}]


def events(*items):
    return codex.to_events(list(items))


def without_guide(context):
    """A read's context without the gatherer guide the default policy opens every context with."""
    return [e for e in context if e.get("name") != "gatherer_guide"]


class HomeBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = self.tmp.name
        self.saved = paths.TRACE_DIR, paths.HOME
        paths.HOME, paths.TRACE_DIR = self.root, os.path.join(self.root, "groups")
        ag_home._HOMES.clear()

    def tearDown(self):
        paths.TRACE_DIR, paths.HOME = self.saved
        ag_home._HOMES.clear()
        self.tmp.cleanup()

    def ask(self, *requests):
        out = io.StringIO()
        serve(server_for(), [json.dumps(dict(r, id=i)) for i, r in enumerate(requests, 1)], out)
        answers = [json.loads(line) for line in out.getvalue().splitlines()]
        return sorted(answers, key=lambda a: a["id"])        # as asked: each comes out as it is ready


class LatestTest(HomeBase):
    """`latest`: where a harness that gives its events ids of its own making picks up its history."""

    def test_counted_types_alone_count_and_the_rest_come_among_them(self):
        sent = events(user("q", 1), DEV, *cat("a.py", 2))         # user_message, context, tool_call, tool_output
        self.ask({"op": "insert", "gatherer": "s", "properties": {"channel": "c"}, "events": sent})
        base = {"op": "latest", "gatherer": "s", "properties": {"channel": "c"},
                "types": ["user_message", "context", "tool_call", "tool_output"]}
        plain, counted = self.ask(dict(base, n=3), dict(base, n=3, counted=["user_message", "tool_call", "tool_output"]))
        self.assertEqual([e["id"] for e in plain["events"]], [e["id"] for e in sent[1:]])
        self.assertEqual([e["id"] for e in counted["events"]], [e["id"] for e in sent])


class EventPropertiesTest(HomeBase):
    """What a harness's rules read of each event (its kind, the user's words, a call's action and id) is kept with it,
    declared on its type the first time it is seen: no policy declares them."""

    def test_an_event_s_own_properties_are_kept_and_declared_on_its_type(self):
        sent = events(DEV, user("q", 1), *cat("a.py", 2))
        self.assertEqual([e.get("properties") for e in sent],
                         [{"kind": "environment", "native_preamble": "yes"}, {"kind": "user", "words": "q"},
                          {"kind": "tool_call", "action": "shell", "call_id": "c2"}, {"kind": "tool_result", "call_id": "c2"}])
        inserted, read = self.ask({"op": "insert", "gatherer": "s", "properties": {"channel": "c"}, "events": sent},
                                  {"op": "read", "gatherer": "s", "properties": {"channel": "c"}, "row": 5})
        self.assertEqual(inserted["rows"], [2, 3, 4, 5])                    # (row 1: the channel's `group` record)
        self.assertEqual(len(without_guide(read["context"])), 4)            # a read naming none of them sees them all
        conn = joined(paths.db_path("s"))
        rows = conn.execute("SELECT p_channel, p_kind, p_words, p_action, p_call_id, p_native_preamble "
                            "FROM events ORDER BY row_id").fetchall()
        declared = {r[0] for r in conn.execute("SELECT p.name FROM event_type_properties p JOIN event_types t "
                                                "USING (event_type_id) WHERE t.name = 'tool_call'")}
        context_declared = {r[0] for r in conn.execute("SELECT p.name FROM event_type_properties p JOIN event_types t "
                                                        "USING (event_type_id) WHERE t.name = 'context'")}
        conn.close()
        self.assertEqual(rows, [("c", None, None, None, None, None),             # its `group` record
                                ("c", "environment", None, None, None, "yes"), ("c", "user", "q", None, None, None),
                                ("c", "tool_call", None, "shell", "c2", None), ("c", "tool_result", None, None, "c2", None)])
        self.assertLessEqual({"kind", "action", "call_id"}, declared)
        self.assertIn("native_preamble", context_declared)

    def test_the_request_s_properties_win(self):
        sent = [{"type": "context", "id": "x", "payload": {}, "properties": {"channel": "other", "kind": "note"}}]
        self.ask({"op": "insert", "gatherer": "s", "properties": {"channel": "c"}, "events": sent})
        conn = joined(paths.db_path("s"))
        self.assertEqual(conn.execute("SELECT p_channel, p_kind FROM events").fetchall(),
                         [("c", None), ("c", "note")])     # (first, the channel's `group` record: the home's one log)
        conn.close()


class ManagerFunctionsTest(HomeBase):
    def test_insert_then_read(self):
        sent = events(DEV, user("q", 1))
        inserted, again, read = self.ask(
            {"op": "insert", "gatherer": "s", "properties": {"channel": "c"}, "events": sent},
            {"op": "insert", "gatherer": "s", "properties": {"channel": "c"}, "events": sent},
            {"op": "read", "gatherer": "s", "properties": {"channel": "c"}, "row": 3})
        # (row 1: the channel's `group` record, written first in the home's one log)
        self.assertEqual((inserted["rows"], inserted["last"]), ([2, 3], 3))
        self.assertEqual((again["rows"], again["last"]), ([None, None], 3))    # stored already; the last found
        back = without_guide(read["context"])
        self.assertEqual([{k: e[k] for k in ("type", "id", "payload")} for e in back],
                         [{"type": e["type"], "id": e["id"], "payload": e["payload"]} for e in sent])   # as they were sent
        self.assertTrue(all(e["tokens"] > 0 and e["counted"] is False for e in back))      # with their sizes as stored
        guide = read["context"][1]                                             # after the harness's own set-up
        self.assertEqual((guide["type"], guide["name"]), ("ag", "gatherer_guide"))

    def test_rewrite_is_insert_then_read(self):
        sent = events(DEV, user("q", 1))
        answer, = self.ask({"op": "rewrite", "gatherer": "s", "properties": {"channel": "c"}, "events": sent})
        self.assertEqual([e["payload"] for e in without_guide(answer["context"])], [DEV, user("q", 1)])
        self.assertIn("2 events in (event 3), 3 out (1 ag)", answer["note"])    # the guide is ag's (row 1: its group's)

    def test_a_type_the_gatherer_does_not_have_is_added(self):
        self.ask({"op": "insert", "gatherer": "s", "properties": {},
                  "events": [{"type": "robot.beep", "id": "b1", "payload": {"beep": 1}}]})
        types, = self.ask({"op": "event_types", "gatherer": "s"})
        beep, = [t for t in types["event_types"] if t["name"] == "robot.beep"]
        self.assertEqual(beep["properties"], [])
        self.assertEqual(beep["id"], len(types["event_types"]))             # the last one defined

    def test_locate_init_and_event_types(self):
        init, _, by_id, added, types = self.ask(
            {"op": "init", "gatherer": "s", "event_types": [{"name": "ticket"}]},
            {"op": "insert", "gatherer": "s", "properties": {}, "events": events(user("q", 1))},
            {"op": "locate", "gatherer": "s", "properties": {}, "event_id": "u1"},
            {"op": "add_event_type", "gatherer": "s", "name": "robot"},
            {"op": "event_types", "gatherer": "s"})
        names = [t["name"] for t in types["event_types"]]
        self.assertEqual(names[:5], ["user_message", "agent_message", "tool_call", "tool_output", "context"])
        self.assertIn("ticket", [t["name"] for t in init["event_types"]])
        self.assertEqual(by_id["row"], 1)
        self.assertEqual(added["type_id"], dict((t["name"], t["id"]) for t in types["event_types"])["robot"])
        self.assertEqual(set(types["event_types"][0]), {"id", "name", "properties"})   # no text functions

    def test_latest_is_the_channel_s_last_stored_events(self):
        sent = events(user("q", 1), user("r", 2), user("s", 3))
        self.ask({"op": "insert", "gatherer": "s", "properties": {"channel": "c"}, "events": sent},
                 {"op": "insert", "gatherer": "s", "properties": {"channel": "d"}, "events": events(user("t", 4))})
        two, every, none, bad = self.ask(
            {"op": "latest", "gatherer": "s", "properties": {"channel": "c"}, "n": 2},
            {"op": "latest", "gatherer": "s", "properties": {"channel": "c"}, "n": 10},
            {"op": "latest", "gatherer": "s", "properties": {"channel": "e"}, "n": 10},
            {"op": "latest", "gatherer": "s", "properties": {"channel": "c"}})
        self.assertEqual(two["events"], [{"id": e["id"], "payload": e["payload"]} for e in sent[1:]])   # oldest first
        self.assertEqual([e["id"] for e in every["events"]], ["group:c:first"] + [e["id"] for e in sent])   # c's alone
        # (of every type, its `group` record too: a harness asks for its adaptor's types)
        self.assertEqual(none["events"], [])
        self.assertIn("error", bad)

    def test_a_rewrite_with_no_events_responds_to_the_conversation_s_newest(self):
        sent = events(DEV, user("q", 1))
        typed = ["user_message", "agent_message", "tool_call", "tool_output", "context"]
        self.ask({"op": "insert", "gatherer": "s", "properties": {"channel": "c"}, "events": sent},
                 {"op": "insert", "gatherer": "s", "properties": {"channel": "c"},
                  "events": [{"type": "model_call", "id": "r1", "payload": {"kind": "turn"}}]},     # a record: not one
                 {"op": "insert", "gatherer": "s", "properties": {"channel": "d"}, "events": events(user("t", 4))})
        answer, plain, none = self.ask(
            {"op": "rewrite", "gatherer": "s", "properties": {"channel": "c"}, "events": [], "latest_types": typed},
            {"op": "rewrite", "gatherer": "s", "properties": {"channel": "c"}, "events": []},
            {"op": "rewrite", "gatherer": "s", "properties": {"channel": "e"}, "events": [], "latest_types": typed})
        self.assertEqual([e["payload"] for e in answer["context"] if e["type"] != "ag"], [DEV, user("q", 1)])
        self.assertIn("no events in, the conversation's last (event 3)", answer["note"])   # c's, not the record
        self.assertIsInstance(answer["read_id"], int)
        self.assertIsNone(plain["context"])                       # not asked: as before
        self.assertIn("no event to respond to", plain["note"])
        self.assertIsNone(none["context"])                        # a conversation with nothing stored

    def test_every_request_is_stateless(self):
        """No manager outlives a request: two servers on one gatherer agree."""
        self.ask({"op": "insert", "gatherer": "s", "properties": {"channel": "c"}, "events": events(user("q", 1))})
        read, = self.ask({"op": "read", "gatherer": "s", "properties": {"channel": "c"}, "row": 1})       # another server
        self.assertEqual(without_guide(read["context"])[0]["payload"], user("q", 1))

    def test_bad_requests_are_answered(self):
        answers = self.ask({"op": "read", "gatherer": "s"}, {"op": "insert", "gatherer": "s"},
                           {"op": "dance", "gatherer": "s"}, {"op": "add_event_type", "gatherer": "s"},
                           {"op": "insert", "gatherer": "s", "events": [{"payload": 1}]},      # no type
                           {"op": "rewrite", "gatherer": "s"},
                           {"op": "rewrite", "gatherer": "s", "events": [{"type": ""}]})
        self.assertEqual([("error" in a) for a in answers], [True, True, True, True, True, False, False])
        self.assertIsNone(answers[5]["context"])                               # a rewrite: send your own
        self.assertIsNone(answers[6]["context"])

    def test_the_policy_s_own_message_comes_back_as_ag(self):
        from notice_source import NoticeSource                     # a file's change told: the tests' own source
        saved = os.environ.get("LIGHTHOUSE_HOME")
        os.environ["LIGHTHOUSE_HOME"] = self.tmp.name
        source = NoticeSource(self.tmp.name)
        self.addCleanup(source.stop)
        self.addCleanup(lambda: os.environ.pop("LIGHTHOUSE_HOME") if saved is None else
                        os.environ.__setitem__("LIGHTHOUSE_HOME", saved))
        work = os.path.join(self.tmp.name, "work")
        os.makedirs(work)
        target = os.path.join(work, "a.py")
        with open(target, "w") as fh:
            fh.write("x = 1\n")
        first = [DEV, user("please read a.py", 1), *cat("a.py", 1)]
        self.ask({"op": "rewrite", "gatherer": "s", "properties": {"channel": "c"}, "cwd": work, "events": events(*first)})
        time.sleep(0.01)
        with open(target, "a") as fh:
            fh.write("y = 2\n")
        second = first + [agent("ok", 1), user("and now?", 2)]
        answer, = self.ask({"op": "rewrite", "gatherer": "s", "properties": {"channel": "c"}, "cwd": work, "events": events(*second)})
        *kept, notice = without_guide(answer["context"])
        self.assertEqual([e["payload"] for e in kept], second)
        self.assertEqual((notice["type"], notice["name"]), ("ag", "environment_update"))
        self.assertTrue(notice["text"].startswith("File a.py was changed on disk"), notice["text"])
        self.assertIn("(2 ag)", answer["note"])                               # the notice and the guide

    def test_a_session_whose_directory_changes_stores_its_history_once(self):
        """making_ag: Claude Code's working directory went back and forth, and each switch stored the
        whole re-sent history again under the other directory -- the other session was shown each of
        its requests as many times."""
        dirs = [os.path.join(self.tmp.name, d) for d in ("home", "worktree")]
        for d in dirs:
            os.makedirs(d)
        say = lambda channel, cwd, *items: self.ask({"op": "rewrite", "gatherer": "s", "properties": {"channel": channel, "cwd": cwd},  # noqa: E731
                                                     "cwd": cwd, "events": events(*items)})[0]
        history = [DEV, user("can we do the same for all the harnesses?", 1)]
        say("a", dirs[0], *history)
        say("a", dirs[1], *history, agent("yes", 1))                       # the same history, from the worktree
        say("a", dirs[0], *history, agent("yes", 1), user("and now?", 2))  # and back
        conn = joined(paths.db_path("s"))
        rows = conn.execute("SELECT event_id, p_cwd FROM events WHERE p_channel = 'a' AND event_id NOT LIKE 'group:%' "
                            "ORDER BY row_id").fetchall()                  # (its `group` record apart)
        self.assertEqual(len(rows), len({e for e, _ in rows}))                          # each event once
        self.assertEqual([c for _, c in rows], [dirs[0], dirs[0], dirs[1], dirs[0]])    # where it first came
        answer = say("b", dirs[0], DEV, user("hi", 7))
        shown = [e for e in answer["context"] if "can we do the same" in json.dumps(e)]
        self.assertEqual(len(shown), 1)                                    # shown to the other session once
        self.assertEqual(len(say("b", dirs[0], DEV, user("hi", 7))["context"]), len(answer["context"]))
        self.assertEqual(conn.execute("SELECT count(*) FROM events WHERE p_channel = 'b'").fetchone()[0], 3)   # (and its `group` record)

    def test_any_harness_may_share_a_gatherer_in_channels_of_its_own(self):
        pi_message = {"role": "user", "content": "hi from pi", "timestamp": 1}
        self.ask({"op": "insert", "gatherer": "shared", "properties": {"channel": "codex"}, "events": events(user("q", 1))},
                 {"op": "insert", "gatherer": "shared", "properties": {"channel": "pi"},
                  "events": [{"type": "user_message", "id": "p1", "payload": pi_message}]})
        codex_read, pi_read = self.ask({"op": "read", "gatherer": "shared", "properties": {"channel": "codex"}, "row": 1},
                                       {"op": "read", "gatherer": "shared", "properties": {"channel": "pi"}, "row": 2})
        own = lambda read: [e["payload"] for e in read["context"] if e["type"] != "ag"]  # noqa: E731
        self.assertEqual(own(codex_read), [user("q", 1)])
        self.assertEqual(own(pi_read), [pi_message])
        shown = lambda read: [e["name"] for e in without_guide(read["context"]) if e["type"] == "ag"]  # noqa: E731
        self.assertEqual((shown(codex_read), shown(pi_read)), (["parallel_request"], ["parallel_request"]))  # each other's

    def test_the_gatherer_s_log(self):
        self.ask({"op": "rewrite", "gatherer": "s", "properties": {"channel": "c"}, "events": events(user("q", 1))})
        with open(paths.server_log("s")) as fh:
            log = fh.read()
        self.assertIn("group s created", log)
        self.assertIn("[c] 1 events in (event 2)", log)                  # (row 1: the channel's `group` record)


if __name__ == "__main__":
    unittest.main()
