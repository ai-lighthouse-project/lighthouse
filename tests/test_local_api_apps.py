"""The apps on AgentAPI (DESIGN.md, stage 2), the agent layer's side: its own writes of events (lighthouse/core/log/
writer.py, what AgentAPI's `insert` did before step 19); the groups and the files' writers, its transitional calls; an
app's message to its agent, typed as the person's; and no app's role among its own. (The platform's side -- the apps'
host putting its events in and reading them back by `app_events`, an app's own agents started, messaged and named, who
may use an instance, the apps' MCP server -- is the platform's own tests'; the Python server's went with it, step
15.12a.)"""
import json
import os
import sqlite3
import _suite_home  # noqa: E402,F401 - the suite's home, never the user's, before anything reads one
from joined import joined  # noqa: E402
import sys
import tempfile
import threading
import unittest
import unittest.mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from lighthouse.agents.execution import harnesses  # noqa: E402
from lighthouse.agents.model.type_declaration import EventType, Property  # noqa: E402
from lighthouse.agents.model.errors import Invalid, Refused  # noqa: E402
from lighthouse.agents.service.handlers import AgentParts, LocalAgentAPI  # noqa: E402
from lighthouse.agents.service.handlers import app_events as local_app_events  # noqa: E402
from lighthouse.agents.organization import groups  # noqa: E402
from lighthouse.agents.organization import members as store_groups
from lighthouse.agents.knowledge.history import files  # noqa: E402
from lighthouse.agents.execution.runtime import sessions  # noqa: E402
from lighthouse.testing.home import HomeBase  # noqa: E402
from lighthouse.core.home import db_path  # noqa: E402
from test_local_api_agents import AgentsBase  # noqa: E402
from session_rows import listed  # noqa: E402


def here() -> LocalAgentAPI:
    """AgentAPI over none of a server's parts: its calls of the log and the groups, which need none."""
    return LocalAgentAPI(AgentParts(sessions=None, hub=None))


def insert(group, events, *, agent=None, properties=None, types=()):
    """The agent layer's own write (lighthouse/core/log/writer.py), as AgentAPI's `insert` did it before step 19 (the apps'
    are the platform's now: test_log_service.py): under the group ag runs the group's writes under."""
    from lighthouse.core.log import writer
    from lighthouse.core.log.writes import plain_type
    from lighthouse.core import home
    return writer.insert(home.lighthouse(), store_groups.runs_under(group), list(events),
                         {**(properties or {}), **({"channel": agent} if agent else {})}, [plain_type(t) for t in types])


class InsertTest(HomeBase):
    """The agent layer's writes: what `ag home insert` did, done by its log writer with ag's own code in this process
    (lighthouse/core/log/writer.py), under the group ag runs the group's writes under -- the same events, in the order
    asked, the doorbell rung after each (no log service here), nothing of ag's database left open."""

    def read(self, sql, args=()):
        conn = joined(db_path("g"))                       # (ag's own is this thread's: not closed here)
        conn.row_factory = sqlite3.Row
        try:
            return [dict(r) for r in conn.execute(sql, args)]
        finally:
            conn.close()

    def stored(self, kind):
        return [{k: v for k, v in r.items() if v is not None} for r in self.read(
            "SELECT e.* FROM events e JOIN event_types t ON t.event_type_id = e.event_type_id WHERE t.name = ? "
            "ORDER BY e.row_id", (kind,))]

    def declared(self, kind):
        return {r["name"]: (r["required"], r["identifies"]) for r in self.read(
            "SELECT p.name, p.required, p.identifies FROM event_type_properties p JOIN event_types t "
            "ON t.event_type_id = p.event_type_id WHERE t.name = ?", (kind,))}

    def test_its_events_in_the_agent_s_channel_with_their_properties_their_types_declared(self):
        declared = EventType("app_attached", (Property("app", required=True), Property("instance"),
                                              Property("channel", identifies=True)))
        with unittest.mock.patch.object(store_groups, "runs_under", lambda g: "g" if g == "self:c1" else g):
            rows = insert("self:c1", [{"type": "app_attached", "payload": {"n": 1}},
                                      {"type": "app_attached", "payload": {"n": 2}, "properties": {"by": "x"}}],
                          agent="c1", properties={"app": "notes", "instance": "i1"}, types=[declared])
        self.assertEqual(len(rows), 2)
        got = self.stored("app_attached")
        self.assertEqual([(json.loads(r["payload_json"])["n"], r["p_channel"], r["p_app"], r["p_instance"])
                          for r in got], [(1, "c1", "notes", "i1"), (2, "c1", "notes", "i1")])  # the group it left
        self.assertEqual({k: v for k, v in self.declared("app_attached").items() if k != "by"},   # ag's EventType
                         {"app": (1, 0), "instance": (0, 0), "channel": (0, 1)})                 # of the spec
        read = here().app_events("g", ["app_attached"], properties={"app": "notes"})
        self.assertEqual([e.properties.get("by") for e in read], [None, "x"])  # an event's own property, declared

    def test_what_json_would_not_carry_is_refused(self):
        from lighthouse.core.log import writer
        from lighthouse.core import home
        with self.assertRaisesRegex(ValueError, "not JSON"):
            writer.insert(home.lighthouse(), "g", [{"type": "x.y", "payload": {"what": object()}}])
        self.assertEqual(self.stored("x.y"), [])

    def test_ag_s_refusal_in_its_own_words(self):
        from lighthouse.core.log import writer
        with tempfile.TemporaryDirectory() as empty, \
                self.assertRaisesRegex(writer.NoLog, "no database for gatherer nowhere"):     # a home with no log yet
            writer.insert(empty, "nowhere", [{"type": "x.y", "payload": {}}])
        self.assertFalse(os.path.exists(os.path.join(self.home, "groups", "nowhere.toml")))   # none made of it
        with self.assertRaisesRegex(writer.NotWritten, "not an event"):
            insert("g", [{"type": "", "payload": {}}])
        with self.assertRaisesRegex(writer.NotWritten, "declares no property"):
            insert("g", [{"type": "x.z", "payload": {}}], properties={"app": "a"},
                   types=[EventType("x.z", (Property("instance"),))])

    def test_written_where_the_agent_layer_keeps_to_whatever_ag_s_paths_said(self):
        from lighthouse.agents.context.store import paths
        elsewhere = os.path.join(self.tmp.name, "elsewhere")
        with unittest.mock.patch.object(paths, "TRACE_DIR", os.path.join(elsewhere, "groups")), \
                unittest.mock.patch.object(paths, "HOME", elsewhere):
            insert("g", [{"type": "x.y", "payload": {"n": 1}}])
            self.assertEqual((paths.HOME, paths.TRACE_DIR), (elsewhere, os.path.join(elsewhere, "groups")))
        self.assertEqual(len(self.stored("x.y")), 1)                       # (and ag's paths as they were, after)
        self.assertFalse(os.path.exists(elsewhere))

    def test_inserts_asked_at_once_each_whole_in_order(self):
        """Several callers at once (the daemon answers each call in a thread of its own): each one's events in its
        order, and every one written."""
        def batch(n):
            insert("g", [{"type": "x.y", "payload": {"batch": n, "i": i}} for i in range(5)])
        threads = [threading.Thread(target=batch, args=(n,)) for n in range(6)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(30)
        got = [json.loads(r["payload_json"]) for r in self.stored("x.y")]
        self.assertEqual(len(got), 30)
        for n in range(6):
            self.assertEqual([p["i"] for p in got if p["batch"] == n], list(range(5)))
        first = [p["batch"] for p in got][::5]                             # one batch's whole, then the next's
        self.assertEqual([p["batch"] for p in got], [b for b in first for _ in range(5)])

    def test_nothing_of_ag_s_database_is_held_between_inserts(self):
        from lighthouse.core.log import writer
        from lighthouse.agents.context.store import connection
        insert("g", [{"type": "x.y", "payload": {}}])
        opened = []
        done = threading.Event()

        def look():
            opened.append(connection.opened("g"))
            done.set()
        with unittest.mock.patch.object(writer, "_write", lambda asked: look() or []):
            insert("g", [{"type": "x.y", "payload": {}}])
        done.wait(5)
        self.assertEqual(opened, [None])                                   # on the writer's thread: let go


    def test_app_events_reads_by_types_properties_channels_and_rows(self):
        declared = EventType("notes.added", (Property("app", required=True), Property("instance"),
                                             Property("channel", identifies=True)))
        for n in range(3):                                                 # as the platform writes an app's events
            insert("g", [{"type": "notes.added", "payload": {"n": n}}], agent="c1",
                   properties={"app": "notes", "instance": "i1"}, types=[declared])
        api, own = here(), {"app": "notes", "instance": "i1"}
        got = api.app_events("g", ["notes.added"], properties=own)
        self.assertEqual([e.payload["n"] for e in got], [0, 1, 2])
        self.assertEqual((got[0].agent, got[0].properties["app"], got[0].type), ("c1", "notes", "notes.added"))
        self.assertEqual([e.payload["n"] for e in api.app_events("g", ["notes.added"], after=got[0].row, limit=1)],
                         [1])
        self.assertEqual(len(api.app_events("g", ["notes.added"], agents=["c1", "c9"])), 3)
        self.assertEqual(api.app_events("g", ["notes.added"], agents=[]), [])
        self.assertEqual(api.app_events("g", ["notes.added"], agent="c2"), [])
        self.assertEqual(api.app_events("g", ["notes.added"], properties={"nothing_kept": "x"}), [])
        self.assertEqual(api.app_events("g", ["no.such"]), [])
        with self.assertRaises(Invalid):
            api.app_events("g", ["notes.added"], properties={"a b": "x"})


class TransitionalTest(unittest.TestCase):
    """The apps' transitional calls, each today's answer."""

    def test_each_answers_as_today_s_code_does(self):
        api = here()
        with unittest.mock.patch.object(store_groups, 'group_names', return_value=["g", "h"]):
            self.assertEqual(api.group_names(), ["g", "h"])
        with unittest.mock.patch.object(store_groups, "runs_under", lambda g: "a" if g == "self:c1" else g):
            self.assertEqual((api.runs_under("self:c1"), api.runs_under("g")), ("a", "g"))
        with unittest.mock.patch.object(sessions, "has_calls", lambda g, c: (g, c) == ("g", "c1")):
            self.assertEqual((api.has_calls("c1", group="g"), api.has_calls("c2", group="g")), (True, False))
        found = {"x.py": [{"gatherer": "g", "channel": "c1", "at": 1.0, "how": "modified"}]}
        with unittest.mock.patch.object(files, "writers", return_value=found) as writers:
            self.assertEqual(api.writers(("/w",), 5.0), found)
        writers.assert_called_once_with(["/w"], 5.0)

    def test_an_agent_s_role_is_the_agent_layer_s_own_never_an_app_s(self):
        """A role is the agent layer's own -- a coordinator agent's, or none -- never an app's: an app's own agent is the
        platform's to record. The transitional `set_role` that took an app's went at protocol 7; step 26's (a running
        agent made a coordinator agent, or ordinary again) takes the agent layer's alone, checked before anything."""
        from lighthouse.agents.model import roles
        app_s = json.dumps({"app": "files", "key": "ab" * 8})          # (the platform's form of one)
        with self.assertRaisesRegex(ValueError, "the platform's to record"):     # (an app's own agent: the platform's)
            roles.parse(app_s)
        api = here()
        for role in (app_s, "files", "app"):
            with self.assertRaisesRegex(Invalid, "a role is 'coordinator' or none"):
                api.set_role("a1", role)
        for role in ("coordinator", None):      # taken: on to coordination, which this one runs none of
            with self.assertRaisesRegex(Refused, "runs no coordination"):
                api.set_role("a1", role)


class SendTest(AgentsBase):
    """An app's message to its agent (`send` with a sender): typed as the person's, never what to change of a plan."""

    def test_it_is_typed_as_the_person_s_never_taken_as_what_to_change_of_a_plan(self):
        sid = self.made()
        self.asks[sid] = {"kind": "plan", "id": "p1", "harness": "codex"}
        with unittest.mock.patch.object(self.s, "send", return_value=listed({})) as sent, \
                unittest.mock.patch.object(self.s, "answer") as answered:
            got = self.api.send(sid, "summarize", sender="pager", fullscreen=None)
        answered.assert_not_called()
        self.assertEqual(sent.call_args.args, (sid, "summarize", 120, 32, harnesses.get("claude").fullscreen, None))
        self.assertIsNone(sent.call_args.kwargs["sender"])          # (the user's words it carries: typed as theirs)
        self.assertFalse(got.queued)

    def test_an_app_s_own_message_is_kept_as_the_app_s(self):
        """Step 30: with `said`, the message is the app's own (the executor's note of a command's end) -- kept beside it
        as who it is from, a Sender of `from` "app": its kind and fields as given, plain; a kind or fields of the wrong
        shape left out."""
        sid = self.made()
        fields = {"command": "make test", "code": 0, "seconds": 12.5}
        with unittest.mock.patch.object(self.s, "send", return_value=listed({})) as sent:
            self.api.send(sid, " Background command ended. ", sender="executor",
                          said={"kind": "command_ended", "fields": fields})
            self.api.send(sid, "x", sender="executor", said={"kind": 3, "fields": ["no"]})   # (not as declared)
            self.api.send(sid, "water the plants", sender="notes", said={"kind": "line", "by_user": True})
        self.assertEqual(sent.call_args_list[0].kwargs["sender"],
                         {"from": "app", "id": "executor", "name": None, "kind": "command_ended", "fields": fields,
                          "by_user": False, "text": "Background command ended."})
        self.assertEqual(sent.call_args_list[1].kwargs["sender"],
                         {"from": "app", "id": "executor", "name": None, "kind": None, "fields": {},
                          "by_user": False, "text": "x"})
        self.assertTrue(sent.call_args_list[2].kwargs["sender"]["by_user"])     # (the user's words, a Notes line)

    def test_an_app_s_note_is_kept_never_typed_nor_waking_and_once_per_id(self):
        """10.12: with `note`, an app's message is kept in the agent's channel as a note its next model call carries --
        a context_stream from the stream so named, who it is from beside it -- never typed into its terminal, so never
        waking it; stored once per `cid`, as two windows sending it alike would; none that is not an app's own."""
        sid = self.made()
        said = {"kind": "page_error", "fields": {"error": "SyntaxError: x", "line": 2}}
        with unittest.mock.patch.object(self.s, "send") as typed:
            got = self.api.send(sid, " The page in your reply failed. ", sender="chat", said=said, note="Chat", cid="pe1")
            self.api.send(sid, "The page in your reply failed.", sender="chat", said=said, note="Chat", cid="pe1")
            self.api.send(sid, "Another page failed.", sender="chat", said=said, note="Chat", cid="pe2")
            with self.assertRaises(Invalid):
                self.api.send(sid, "no said", sender="chat", note="Chat")      # (the user's words: never a note)
            with self.assertRaises(Invalid):
                self.api.send(sid, "no sender", said=said, note="Chat")
        typed.assert_not_called()                                               # (never typed: never a turn)
        self.assertFalse(got.queued)
        conn = joined(db_path("g"))
        rows = conn.execute(
            "SELECT e.payload_json, e.p_channel FROM events e JOIN event_types t USING (event_type_id) "
            "WHERE t.name = 'context_stream' ORDER BY e.row_id").fetchall()
        self.assertEqual([json.loads(r[0])["text"] for r in rows],
                         ["The page in your reply failed.", "Another page failed."])   # (pe1 once)
        self.assertEqual({r[1] for r in rows}, {sid})
        first = json.loads(rows[0][0])
        self.assertEqual((first["stream"], first["author"]), ("Chat", "Chat"))
        self.assertEqual(first["said"], {"kind": "page_error", "fields": said["fields"], "by_user": False})
        self.assertEqual(first["sender"], {"from": "app", "id": "chat", "name": None, "kind": "page_error",
                                           "fields": said["fields"], "by_user": False,
                                           "text": "The page in your reply failed."})

    def test_a_note_s_words_are_cut(self):
        """A note's words are kept to NOTE_CHARS, its stream's name to NOTE_LABEL, on one line."""
        from lighthouse.agents.service.handlers.agents import NOTE_CHARS, NOTE_LABEL
        sid = self.made()
        self.api.send(sid, "y" * (NOTE_CHARS + 500), sender="chat", said={"kind": "page_error"},
                      note="Chat\n" + "z" * 200, cid="long")
        conn = joined(db_path("g"))
        got = json.loads(conn.execute(
            "SELECT e.payload_json FROM events e JOIN event_types t USING (event_type_id) "
            "WHERE t.name = 'context_stream' ORDER BY e.row_id DESC LIMIT 1").fetchone()[0])
        self.assertEqual(len(got["text"]), NOTE_CHARS)
        self.assertEqual(len(got["stream"]), NOTE_LABEL)
        self.assertNotIn("\n", got["stream"])


if __name__ == "__main__":
    unittest.main()
