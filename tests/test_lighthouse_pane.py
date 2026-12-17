"""An agent's pane as an app (DESIGN.md, "Apps: plan" G, step 1): the system tier's calls behind `chat`
(definition.SYSTEM) -- what the page's own pane reads and does, of any agent of the home -- each answered by what
answers the page's route, refused to any app not first party (shipped with Lighthouse; a test's: its folder in one
LIGHTHOUSE_FIRST_PARTY_APPS names) whatever it asks, and to one that does not ask `chat`; kept out of the public contract
(its schema, recorded per version; calls.py; lighthouse.d.ts). Through FakeLighthouse, and through a real platform on a test home, as a panel calls
them (and a backend): the view stream and its versions, the terminal stream's bytes and its start over from all that
is kept, Chat's send and Esc, the reads, the agent renamed, closed, reopened and discarded, the group's model run over
picked history and what it made saved where a harness reads it."""
import json
import os
import sqlite3
import _suite_home  # noqa: E402,F401 - the suite's home, never the user's, before anything reads one
from joined import joined  # noqa: E402
import sys
import tempfile
import time
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from lighthouse.testing import Platform, HomeBase, Panel, until, write_app  # noqa: E402
from lighthouse_app import calls as public_calls  # noqa: E402
from lighthouse_app import system  # noqa: E402
from lighthouse_interface import capabilities as rules  # noqa: E402
from lighthouse_interface import definition  # noqa: E402
from lighthouse_interface.errors import Refused  # noqa: E402
from lighthouse_interface.manifest import load, parse  # noqa: E402
from lighthouse_app.testing import FakeLighthouse  # noqa: E402
from lighthouse.core.home import db_path  # noqa: E402
from lighthouse.agents.execution.runtime import runner  # noqa: E402

PANE = [c for c in definition.SYSTEM.values() if c.capability == "chat"    # an agent's pane (the shell's apps':
        and c.where != definition.PANEL]                                  # test_lighthouse_shell.py), served by the
OWN = [c for c in PANE if c.name not in definition.CALLS]        # platform; those of the system tier alone (not
                                                                 # named as a public call)
#: An agent pane's calls of the page around it (its app's manifest's [panel] slot "agent"), answered by the page.
PAGE_ANSWERS = [c for c in definition.SYSTEM.values() if c.capability == "chat" and c.where == definition.PANEL]
SAMPLE = {"string": "x", "boolean": True, "integer": 1, "number": 1.0, "object": {}, "array": [], "bytes": b"x"}

TOML = """
name = "{name}"
label = "{label}"
version = "1"
lighthouse = "1.3"
instances = "many"
[backend]
command = ["python", "backend.py"]
[panel]
entry = "panel/index.html"
[[tools]]
name = "detail"
description = "An agent's detail, read by the backend."
input_schema = {{ type = "object", properties = {{ channel = {{ type = "string" }} }}, required = ["channel"] }}
[[tools]]
name = "events"
description = "An agent's newest user message, read by the backend bound to no instance."
input_schema = {{ type = "object", properties = {{ channel = {{ type = "string" }} }}, required = ["channel"] }}
[capabilities]
{caps}
"""

BACKEND = '''
from lighthouse_app import connect, system


def setup(lighthouse):
    @lighthouse.tools.handle("detail")
    def detail(here, args, caller):
        return system.at(here).agents.detail(args["channel"])

    @lighthouse.tools.handle("events")
    def events(here, args, caller):
        return system.of(lighthouse).agents.events(args["channel"], group="g", types=["user_message"], limit=1)


if __name__ == "__main__":
    lighthouse = connect()
    setup(lighthouse)
    lighthouse.run()
'''


def _setup(lighthouse):
    scope = {"__name__": "pane_backend"}
    exec(compile(BACKEND.split("if __name__")[0], "pane-backend", "exec"), scope)
    scope["setup"](lighthouse)


def required(c: definition.Call) -> dict:
    return {p.rstrip("?"): SAMPLE[t] for p, t in c.params.items() if not p.endswith("?")}


def app(root: str, name: str, caps: str = "chat = true") -> str:
    return write_app(root, name, TOML.format(name=name, label=name.capitalize(), caps=caps), BACKEND)


class DefinitionTest(unittest.TestCase):
    def test_the_pane_s_calls_are_the_system_tier_s_both_sides_behind_chat(self):
        self.assertLessEqual({"agents.view", "agents.terminal", "agents.type", "agents.resize", "agents.upload",
                              "agents.image", "agents.history",
                              "agents.context", "agents.detail", "agents.rename", "agents.reopen",
                              "agents.discard", "agents.group_events", "agents.tasks", "agents.find",
                              "agents.picked_events", "agents.stored_events", "agents.event_parts",
                              "history.build", "history.complete", "history.job", "history.stop",
                              "history.save"}, {c.name for c in OWN})
        # (1.19) agents.close is a public call too -- an app closes its own agents -- Chat's any agent, as agents.send
        self.assertIn("agents.close", definition.CALLS)
        self.assertEqual(definition.SYSTEM["agents.close"].capability, "chat")
        for c in PANE:
            with self.subTest(c.name):
                self.assertEqual((c.where, c.capability), (definition.BOTH, "chat"))
        self.assertTrue(definition.SYSTEM["agents.view"].stream and definition.SYSTEM["agents.terminal"].stream)
        self.assertEqual([p for p in definition.SYSTEM["agents.send"].params if p.endswith("?")],
                         ["kind?", "fields?", "cid?", "said?", "note?", "cols?", "rows?", "fullscreen?", "group?"])
        self.assertEqual(definition.SYSTEM_CAPABILITIES[0], "chat")             # the first (the shell's after it)
        self.assertEqual(definition.call("agents.send").params,
                         {"channel": "string", "text": "string", "kind?": "string", "fields?": "object"})   # (1.11)
        self.assertIs(definition.call("agents.send", system=True), definition.SYSTEM["agents.send"])

    def test_an_agent_pane_s_calls_of_the_page_are_the_page_s_alone(self):
        """The agent slot's (Chat's): its pane told it (ui.pane), its view kept (ui.set_view), its agent's turn opened
        before ag stored it (ui.set_opened), when its conversation is ready (ui.pane_ready), every group's actors
        (ui.all_actors), the theme with how an actor at work is
        drawn (ui.theme, named as the public one), its moves (ui.move) -- answered by the page, never over a panel's
        connection (PlatformTest: not in its hello); refused to an app not first party."""
        self.assertEqual({c.name for c in PAGE_ANSWERS},
                         {"ui.pane", "ui.pane_ready", "ui.set_view", "ui.set_opened", "ui.all_actors", "ui.theme", "ui.move"})
        self.assertEqual(definition.SYSTEM["ui.theme"].params, definition.CALLS["ui.theme"].params)

    def test_the_public_contract_has_none_of_it(self):
        """Not in the public calls nor any recorded version of the public schema -- the system tier's alone named
        nowhere, a public call it extends recorded as it was -- nor in calls.py or the kit's lighthouse.d.ts."""
        import glob
        own = {c.name for c in OWN}
        self.assertEqual(own & set(definition.CALLS), set())
        self.assertEqual(own & set(definition.schema()["calls"]), set())
        self.assertNotIn("chat", json.dumps({n: c["capability"] for n, c in definition.schema()["calls"].items()}))
        for path in glob.glob(os.path.join(ROOT, "tests", "lighthouse_schema", "*.json")):
            with open(path) as fh:
                recorded = json.load(fh)
            with self.subTest(os.path.basename(path)):
                self.assertEqual(own & set(recorded["calls"]), set())
                self.assertEqual(recorded["calls"]["agents.send"]["params"]["required"], ["channel", "text"])
                # its own (1.11: kind and fields besides), none of the system tier's
                since = tuple(map(int, recorded["protocol"].split("."))) >= (1, 11)
                self.assertEqual(list(recorded["calls"]["agents.send"]["params"]["properties"]),
                                 ["channel", "text"] + (["kind", "fields"] if since else []))
                self.assertNotIn('"capability": "chat"', json.dumps(recorded))
        with open(os.path.join(ROOT, "tests", "lighthouse_schema", "1.3.json")) as fh, \
                open(os.path.join(ROOT, "tests", "lighthouse_schema", "1.2.json")) as before:
            added = set(json.load(fh)["calls"]) - set(json.load(before)["calls"])
        self.assertIn("instances.close", added)                  # 1.3's public addition of this work
        self.assertEqual(added & own, set())                     # and none of the system tier's, whatever else 1.3 adds
        self.assertEqual(set(definition.system_schema()["calls"]), set(definition.SYSTEM))
        self.assertFalse(hasattr(public_calls.HereAgents, "view"))
        self.assertTrue(callable(system.SystemAgents.view) and callable(system.SystemHistory.complete))
        js = os.path.join(ROOT, "frontend", "packages", "kit")              # the panel kit's declarations
        with open(os.path.join(js, "lighthouse.d.ts")) as fh:
            public_dts = fh.read()
        with open(os.path.join(js, "lighthouse-system.d.ts")) as fh:
            system_dts = fh.read()
        for name in ("terminal(", "upload(", "complete(", "readonly history", "readonly system"):
            self.assertNotIn(name, public_dts)
            if name != "readonly system":
                self.assertIn(name, system_dts)


class CheckTest(unittest.TestCase):
    """The one check (lighthouse_interface's capabilities.py), as the platform makes it: of an app's manifest, first party
    or not, bound to an instance an agent `c-attached` is attached to."""

    def setUp(self):
        self.root = tempfile.mkdtemp()
        first = os.path.join(self.root, "first")
        self.env = mock.patch.dict(os.environ, {rules.FIRST_PARTY_ENV: first})
        self.env.start()
        self.addCleanup(self.env.stop)
        self.pane = load(app(first, "pane"))                                   # first party, asking chat
        self.elsewhere = load(app(os.path.join(self.root, "path"), "pane"))  # asking chat, not first party
        self.plain = load(app(first, "plain", "message_agents = true\ntranscript = true"))

    def check(self, m, call, args, side="backend"):
        rules.check(m, call, args, ["c-attached"], side, rules.first_party(m))

    def refused(self, m, call, args, said, side="backend"):
        with self.assertRaises(Refused) as ctx:                             # (a call's error "refused": 403)
            self.check(m, call, args, side)
        self.assertIn(said, str(ctx.exception), call)

    def test_every_system_call_refused_to_an_app_not_first_party_whatever_it_asks(self):
        every = parse({"name": "pane", "label": "Pane", "capabilities": {
            k: (["tool_call"] if k == "reads" else True) for k in ("reads", "message_agents", "message_actors",
                                                                   "actors", "transcript", "notify", "docs", "chat")}})
        for c in OWN:
            for side in ("backend", "panel"):
                with self.subTest(call=c.name, side=side):
                    self.check(self.pane, c.name, required(c), side)
                    self.refused(self.plain, c.name, required(c), "capabilities.chat", side)
                    self.refused(self.elsewhere, c.name, required(c), "only an app that comes with Lighthouse", side)
                    self.refused(every, c.name, required(c), "only an app that comes with Lighthouse", side)

    def test_with_chat_any_agent_of_the_home(self):
        for call, args in (("agents.send", {"channel": "c-other", "text": "hi"}),
                           ("agents.answer", {"channel": "c-other", "call": "q", "choice": {}}),
                           ("agents.interrupt", {"channel": "c-other"}),
                           ("agents.state", {"channel": "c-other"}),
                           ("agents.transcript", {"channel": "c-other"})):
            with self.subTest(call):
                self.check(self.pane, call, args)                                  # no other capability asked
                with self.assertRaises(Refused):
                    self.check(self.plain, call, args)                             # not attached: refused, as before
                with self.assertRaises(Refused):
                    self.check(self.elsewhere, call, args)

    def test_chat_s_own_arguments_need_it(self):
        for call, args in (("agents.send", {"channel": "c-attached", "text": "hi", "cid": "k1"}),
                           ("agents.send", {"channel": "c-attached", "text": "hi", "cols": 80}),
                           ("agents.send", {"channel": "c-attached", "text": "hi", "group": "other"}),
                           ("agents.transcript", {"channel": "c-attached", "group": "other"})):
            with self.subTest(args=args):
                self.check(self.pane, call, args)
                self.refused(self.plain, call, args, "capabilities.chat")          # its own arguments: refused
                self.refused(self.elsewhere, call, args, "only an app that comes with Lighthouse")
        self.check(self.plain, "agents.send", {"channel": "c-attached", "text": "hi"})     # the public one, as before
        self.check(self.plain, "agents.transcript", {"channel": "c-attached", "after": 9})

    def test_the_rules_alone_raise_refused(self):
        with self.assertRaises(Refused):
            rules.check(self.elsewhere, "agents.view", {"channel": "c"}, first_party=False)
        rules.check(self.elsewhere, "agents.view", {"channel": "c"}, first_party=True)   # (the caller says which)
        self.assertFalse(rules.first_party(parse({"name": "pane", "capabilities": {"chat": True}})))


class FakeTest(unittest.TestCase):
    """FakeLighthouse answers each pane call of a first party app, and refuses them to one that is not."""

    def setUp(self):
        self.root = tempfile.mkdtemp()
        first = os.path.join(self.root, "first")
        env = mock.patch.dict(os.environ, {rules.FIRST_PARTY_ENV: first})
        env.start()
        self.addCleanup(env.stop)
        self.fake = FakeLighthouse(_setup, folder=app(first, "pane"))
        self.addCleanup(self.fake.close)
        self.inst = self.fake.open(folder=self.root)
        self.here = self.fake.lighthouse.at(self.inst)

    def test_the_view_as_it_changes(self):
        self.fake.set_detail("c9", {"calls": []})
        self.assertTrue(self.fake.lighthouse.has("agents.view"))                       # served to it (its hello)
        pane = system.at(self.here)
        stream = pane.agents.view("c9", detail=True)
        self.assertEqual(stream.get(5), {"detail": {"calls": []}})
        self.fake.set_detail("c9", {"calls": [1]})
        self.assertEqual(stream.get(5), {"detail": {"calls": [1]}})
        stream.close()
        again = pane.agents.view("c9", detail=True)
        self.assertEqual(again.get(5), {"detail": {"calls": [1]}})                  # subscribed again: all of it
        again.close()

    def test_the_terminal_its_bytes_and_its_end(self):
        self.fake.set_terminal("c9", b"\x1b[2Jready")
        pane = system.at(self.here)
        stream = pane.agents.terminal("c9", 80, 24)
        self.assertEqual(stream.get(5), {"data": b"\x1b[2Jready", "at": 9, "reset": True})
        self.fake.print_to("c9", b"\xff more")
        self.assertEqual(stream.get(5), {"data": b"\xff more", "at": 15, "reset": False})
        pane.agents.type("c9", b"\x1b[A")
        pane.agents.resize("c9", 90, 20)
        self.assertEqual(self.fake.typed, [("c9", b"\x1b[A")])
        self.assertEqual(self.fake.resized[-1], ("c9", 90, 20))
        self.fake.exit_terminal("c9", 3)
        self.assertEqual(stream.get(5), {"exit": 3})
        none = pane.agents.terminal("c8", 80, 24)
        self.assertEqual(none.get(5), {"exit": None, "none": True})

    def test_send_upload_and_the_rest(self):
        pane = system.at(self.here)
        self.assertEqual(pane.agents.send("c9", "hi", cid="k1"), {"channel": "c9", "queued": False,
                                                                   "terminal": False})
        self.assertEqual(self.fake.sent, [("c9", "hi")])
        self.assertEqual(self.fake.calls[-1], ("agents.send", {"channel": "c9", "text": "hi", "cid": "k1",
                                                               "instance": self.inst.id}))
        path = pane.agents.upload(b"\x89PNG", type="image/png")["path"]
        with open(path, "rb") as fh:
            self.assertEqual(fh.read(), b"\x89PNG")
        self.fake.answers["history.save"] = lambda args: {"plan": args["kind"]}
        self.assertEqual(pane.history.save("agents", {"output": "x"}, "user"), {"plan": "agents"})
        self.assertIsNone(pane.agents.close("c9"))

    def test_an_app_not_first_party_is_refused(self):
        other = FakeLighthouse(_setup, folder=app(os.path.join(self.root, "path"), "pane"))
        self.addCleanup(other.close)
        here = other.lighthouse.at(other.open(folder=self.root))
        self.assertFalse(other.lighthouse.has("agents.view"))                          # not served to it
        with self.assertRaisesRegex(Refused, "only an app that comes with Lighthouse"):
            system.at(here).agents.detail("c9")
        with self.assertRaisesRegex(Refused, "only an app that comes with Lighthouse"):
            system.at(here).agents.send("c9", "hi", cid="k1")


#: The state's own code of a status in the page's words, for a record from before records carried it.
CODES = {"running": "running", "background": "background", "asking": "asking", "idle": "idle", "error": "error",
         "closed": "closed"}


def record_now(group, record):
    """An agent's record as the home lists it, as agents.now answers it (AgentNow's fields): its `status` and the rest,
    its `state` (the state's own words), its `session` (the runtime's row)."""
    state, s = record.get("state") or {}, record.get("session") or {}
    status = str(record.get("status") or "idle")
    return {"agent": str(record["channel"]), "group": group, "status": status,
            "code": str(state.get("code") or CODES.get(status, "idle")),
            "turn_over": bool(record.get("turn_over", True)), "running": bool(record.get("running")),
            "stopped": record.get("stopped"), "cut_off": state.get("cut_off"), "cut": state.get("cut"),
            "stop": state.get("stop"), "failing": record.get("failing"), "asking": record.get("asking"),
            "background": list(record.get("background") or []), "taken_back": record.get("taken_back"),
            "queued": [str(q) for q in s.get("queued") or []], "sent": list(s.get("sent") or []),
            "unsent": list(s.get("unsent") or []),
            "waiting_for": str(s["waiting_for"]) if s.get("waiting_for") else None,     # (11.14: what its held
            "native_only": bool(s.get("native_only")),                                  #  messages wait for; its
            "ended": float(s.get("ended") or 0.0),                                      #  run without our tools)
            "terminal": {"open": bool(s.get("terminal")), "shown": s.get("shown"), "box": s.get("box"),
                         "stopped_at": s.get("stopped_at"), "typed": s.get("typed"),
                         "answered": (record.get("answer") or s.get("answer") or {}).get("at")},
            "harness": record.get("harness") or None, "esc_takes_back": bool(state.get("takes_back")),
            "queue_ends_with_process": bool(state.get("queue_ends")), "as_of": int(state.get("as_of") or 0),
            "todos": list(record.get("todos") or []), "todos_at": record.get("todos_at")}


class PlatformTest(HomeBase):
    """A platform on a test home (group g: c1 on Codex, c2 on Claude Code), the fake ag of the sessions' tests run for
    an agent's terminal; the pane app first party, a copy elsewhere not, and one that does not ask `chat`."""

    def setUp(self):
        super().setUp()
        from test_platform_sessions import FAKE_AG
        fake = os.path.join(self.tmp.name, "fake_ag.py")
        with open(fake, "w") as fh:                       # (a name's event, what Chat sent: the agent layer's own
            fh.write(FAKE_AG)                             # writes, with ag's code, no `ag home insert`)
        first = os.path.join(self.tmp.name, "first")
        env = mock.patch.dict(os.environ, {
            "LIGHTHOUSE_STUB_HARNESS": f"{sys.executable} {fake}", "FAKE_AG_LOG": os.path.join(self.tmp.name, "fake.log"),
            "FAKE_AG_DELAY": "0", "CLAUDE_CONFIG_DIR": os.path.join(self.tmp.name, "claude"),
            rules.FIRST_PARTY_ENV: first})
        env.start()
        self.addCleanup(env.stop)
        self.work = tempfile.mkdtemp(dir=self.tmp.name)
        folders = [app(first, "pane"), app(os.path.join(self.tmp.name, "path"), "notpane"),
                   app(first, "plainpane", "notify = true")]          # first party, not asking chat
        self.d = Platform(apps=folders, live_updates=True).within(self)
        self.inst = self.d.open("pane", "g", self.work)
        self.p = Panel(self.d, "pane", self.inst, timeout=20)
        self.addCleanup(self.p.close)

    def value(self, call, args=None):
        got = self.p.call(call, args or {})
        self.assertNotIn("error", got, f"{call}: {got}")
        return got.get("value")

    def error(self, call, args, p=None):
        got = (p or self.p).call(call, args)
        self.assertIn("error", got, f"{call}: {got}")
        return got

    def stream(self, call, args):
        got = self.p.call(call, args)
        self.assertIn("stream", got, f"{call}: {got}")
        return got["stream"]

    def item(self, sid, test=lambda item: True, timeout=20.0):
        """The stream's next item `test` takes, those before it passed over."""
        end = time.time() + timeout
        while time.time() < end:
            got = self.p.item(sid)
            if test(got):
                return got
        self.fail(f"stream {sid}: no such item")

    def cancel(self, sid):
        self.p.say({"cancel": sid})

    def page_chat(self, channel):
        """What Chat shows of the agent now: Chat's backend's view (tests/chat_backend.py) of the home's log and its
        session as the platform lists it."""
        import chat_backend
        session = next((x for x in self.d.sessions() if x["session_id"] == channel), None)
        return chat_backend.of("g", channel, session)

    def kept_sends(self, channel):
        """The ids of the sends from Chat the group's log keeps for the agent (its `chat_sent` events)."""
        return [p.get("cid") for p in self.kept(channel, "chat_sent")]

    def kept_states(self, channel):
        """The statuses the group's log keeps for the agent's session, as the runtime's facts say them (its
        `session_state` events: lighthouse/agents/execution/runtime/facts.py, written by a thread of their own)."""
        return [p.get("status") for p in self.kept(channel, "session_state")]

    def kept(self, channel, kind):
        """The payloads of the agent's events of type `kind` the group's log keeps, in order."""
        conn = joined(db_path("g"))
        try:
            return [json.loads(p) for (p,) in conn.execute(
                "SELECT e.payload_json FROM events e JOIN event_types t ON t.event_type_id = e.event_type_id "
                "WHERE t.name = ? AND e.p_channel = ? ORDER BY e.row_id", (kind, channel))]
        except sqlite3.OperationalError:
            return []
        finally:
            conn.close()

    def session(self, channel):
        """The session the platform started, as its home lists it."""
        return next(s for s in self.d.sessions() if s["session_id"] == channel)

    def page(self, call, args):
        """`call`'s answer to the platform's own page (its connection: the compositor's, not the pane's)."""
        with self.d.system() as s:
            return s.value(call, args)

    def started(self, harness="claude"):
        """A new agent of group g started from the platform (the fake ag runs as its harness): its channel."""
        return self.d.post("/api/sessions", {"gatherer": "g", "cwd": self.work, "harness": harness})["session_id"]

    def terminal_text(self, sid, wanted, seen):
        """What the terminal stream `sid` prints, read until it holds `wanted` (`seen`: a list it is added to)."""
        def holds(item):
            if "data" in item:
                seen.append(item["data"])
            return wanted.encode() in b"".join(seen)
        self.item(sid, holds)
        return b"".join(seen).decode("utf-8", "replace")

    # -- Chat

    def test_the_detail_of_any_agent_is_the_page_s(self):
        self.assertIn("agents.view", self.p.hello["hello"]["calls"])                  # served to Lighthouse's own app
        sid = self.stream("agents.view", {"channel": "c2", "detail": True})
        first = self.item(sid, lambda i: "detail" in i)                              # c2's, not attached
        self.assertEqual(self.d.agents_of(self.inst), [])
        self.assertEqual(sorted(first["detail"]), sorted(self.page("agents.detail", {"group": "g", "channel": "c2"})))
        self.cancel(sid)

    def test_the_detail_alone_for_the_details_view(self):
        sid = self.stream("agents.view", {"channel": "c2", "detail": True})
        first = self.item(sid)
        self.assertEqual(list(first), ["detail"])                                   # what Chat shows: its backend's
        self.assertEqual(sorted(first["detail"]), sorted(self.page("agents.detail", {"group": "g", "channel": "c2"})))
        self.cancel(sid)
        self.assertEqual(self.error("agents.view", {"channel": "c2"})["error"], "invalid")       # nothing asked
        listed = self.stream("agents.view", {"channel": "c2", "actor": True})                    # the agent listed alone
        self.assertEqual(sorted(self.item(listed)) + sorted(self.item(listed)), ["actor", "harnesses"])
        self.cancel(listed)

    def test_chat_dismisses_error_and_waiting_question_in_the_actor_stream(self):
        from lighthouse.agents.execution.runtime import actions

        agent = self.started()
        terminal = self.stream("agents.terminal", {"channel": agent, "cols": 80, "rows": 24, "open": True})
        seen = []
        self.terminal_text(terminal, "fake terminal 80x24", seen)
        args = {"channel": agent, "group": "g"}
        stream = self.stream("agents.now", args)

        def kept(event):
            event["properties"] = {"channel": agent}
            actions.insert("g", [event])

        def now(code):
            return self.item(stream, lambda i: (i.get("now") or {}).get("code") == code)["now"]

        def turn(key):
            kept({"type": "user_message", "id": key, "payload": {"role": "user", "content": "Try this"}})
            kept(actions.new_event("model_call", harness="claude", kind="turn"))

        turn("dismiss-error-turn")
        stopped = actions.new_event("turn_stopped", how="error", error="The endpoint failed")
        kept(stopped)
        failed = now("error")
        self.assertEqual(failed["stopped"]["at"], stopped["payload"]["at"])
        self.assertIsNone(self.value("agents.dismiss_notice", {
            **args, "notice": {"source": "stop", "at": failed["stopped"]["at"]},
        }))
        idle = now("idle")
        self.assertEqual((idle["stopped"], idle["failing"]), (None, None))

        def question(call):
            turn("dismiss-question-turn-" + call)
            kept(actions.new_event("asked", call=call, kind="question",
                                   questions=[{"question": "Which file?", "options": [{"label": "a.py"}]}]))
            self.assertEqual(now("asking")["asking"]["id"], call)

        question("q1")                             # recorded, but the terminal is already back at its composer
        refused = self.error("agents.dismiss_notice", {**args, "notice": {"call": "q1"}})
        self.assertEqual(refused["error"], "refused")
        self.assertIn("no longer shows this question", refused["message"])
        self.assertEqual([e.get("call") for e in self.kept(agent, "notice_dismissed")], [None])

        kept(actions.new_event("ask_settled", call="q1"))
        self.value("agents.type", {"channel": agent, "data": b"\x07"})
        self.terminal_text(terminal, "Which file?", seen)
        question("q2")
        self.assertEqual(self.error("agents.dismiss_notice", {**args, "notice": {"call": "q1"}})["error"], "refused")
        self.assertIsNone(self.value("agents.dismiss_notice", {**args, "notice": {"call": "q2"}}))
        self.terminal_text(terminal, "[got ESC]", seen)
        self.assertIsNone(now("idle")["asking"])
        self.assertEqual([e.get("call") for e in self.kept(agent, "notice_dismissed")], [None, "q2"])
        self.cancel(stream)
        self.cancel(terminal)

    def test_chat_s_send_opens_a_turn_as_chat_s_view_has_it(self):
        agent = self.started()
        sent = self.value("agents.send", {"channel": agent, "text": "one more thing", "cid": "k-1", "cols": 100,
                                          "rows": 30})
        self.assertEqual((sent["channel"], sent["terminal"]), (agent, True))         # a terminal it opened
        now = self.page_chat(agent)                                                  # (Chat's backend's view)
        self.assertEqual(((now.get("opening") or {}).get("cid"), now["current"]["state"]), ("k-1", "opening"))
        self.assertTrue(until(lambda: "terminal" in self.kept_states(agent)))    # the runtime's fact of its terminal,
        self.assertTrue(until(lambda: self.kept(agent, "chat_sending")))          # what a send writes as it is taken,
        self.assertTrue(until(lambda: self.kept_sends(agent) == ["k-1"],          # and its chat_sent once typed (step 41):
                              runner.TOOLS_WAIT + 10))                          # the stub lists no tools

    def test_the_view_lists_the_agent_as_the_home_does_as_it_changes(self):
        sid = self.stream("agents.view", {"channel": "c2", "actor": True})
        seen = {}
        while not {"actor", "harnesses"} <= set(seen):
            seen.update(self.p.item(sid))
        home = self.d.get("/api/home")                                                # the page's, the same read
        listed = next(a for g in home["gatherers"] if g["name"] == "g" for a in g["agents"] if a["channel"] == "c2")
        for field in ("channel", "harness", "cwd", "avatar", "session", "asking", "taken_back"):
            self.assertEqual(seen["actor"].get(field), listed.get(field), field)
        self.assertEqual(seen["harnesses"], {"info": home["harness_info"], "default": home["harness_default"],
                                             "terminals": home["terminals"], "available": home["harnesses"]})
        self.assertIn("claude", seen["harnesses"]["info"])
        self.cancel(sid)
        agent = self.started("codex")                                                # one started from the platform
        sid = self.stream("agents.view", {"channel": agent, "actor": True})
        first = self.item(sid, lambda i: "actor" in i)["actor"]
        self.assertEqual((first["channel"], first["session"]["session_id"], first["session"]["terminal"]),
                         (agent, agent, False))
        self.value("agents.reopen", {"channel": agent, "cols": 80, "rows": 24})      # the home changed: told
        self.item(sid, lambda i: ((i.get("actor") or {}).get("session") or {}).get("terminal") is True)
        self.cancel(sid)
        none = self.stream("agents.view", {"channel": "nope", "group": "g", "actor": True})
        self.assertIsNone(self.item(none, lambda i: "actor" in i)["actor"])           # the home lists no such agent
        self.cancel(none)
        self.assertEqual(self.error("agents.view", {"channel": "c2"})["error"], "invalid")   # not asked: none

    def test_the_view_lists_the_agent_before_its_detail(self):
        # what says it can be messaged (Chat's message box) first: never held behind another read
        agent = self.started()
        sid = self.stream("agents.view", {"channel": agent, "actor": True, "detail": True})
        firsts = [list(self.item(sid)) for _ in range(3)]
        self.assertEqual(firsts, [["actor"], ["harnesses"], ["detail"]])
        self.cancel(sid)

    # -- its events, and what is its own beside them (step 11b: what Chat's backend makes its view of)

    def test_its_events_a_page_a_body_whole_and_as_they_are_stored(self):
        starts = self.value("agents.events", {"channel": "c2", "limit": 1, "openings": True})["openings"]
        page = self.value("agents.events", {"channel": "c2", "after": starts[-1]["row"] - 1, "preview": 40,
                                            "reads_after": -1})                    # its latest turn
        self.assertTrue(page["events"])
        self.assertEqual({e["agent"] for e in page["events"]}, {"c2"})
        self.assertEqual(page["next"], page["newest"])
        whole = self.value("agents.events", {"channel": "c2", "after": page["first"] - 1, "preview": 0,
                                             "stored": True})
        self.assertEqual([e["row"] for e in whole["events"]], [e["row"] for e in page["events"]])
        event, cut = next((e, k) for e in page["events"] for k in e["cut"])
        got = self.value("agents.event_body", {"channel": "c2", "row": event["row"], "path": cut["path"]})
        value = next(e for e in whole["events"] if e["row"] == event["row"])
        for step in cut["path"]:
            value = value[step]
        self.assertEqual(got, {"value": value})
        self.assertEqual(self.error("agents.event_body", {"channel": "c2", "row": event["row"],
                                                          "path": ["parts", 999]})["error"], "not_found")
        some = self.value("agents.events", {"channel": "c2", "types": ["user_message"], "limit": 1})
        self.assertEqual(([e["type"] for e in some["events"]], some["more"]), (["user_message"], True))
        agent = self.started()                                                       # its events as they come
        sid = self.stream("agents.watch_events", {"channel": agent, "reads_after": 0})
        first = self.item(sid, lambda i: "page" in i)["page"]
        self.value("agents.send", {"channel": agent, "text": "the events, please", "cid": "e-1"})
        seen = list(first["events"])
        while not any(e["type"] == "chat_sent" for e in seen):
            later = self.item(sid, lambda i: "page" in i)["page"]
            self.assertGreaterEqual(later["first"], first["next"] + 1)               # read on from the cursor
            seen += later["events"]
            first = later
        sent = next(e for e in seen if e["type"] == "chat_sent")
        self.assertEqual((sent["agent"], sent["payload"]["cid"]), (agent, "e-1"))
        rows = [e["row"] for e in seen]
        self.assertEqual(rows, sorted(set(rows)))                                  # each once, in order
        self.cancel(sid)

    def test_its_own_now_is_what_the_home_lists(self):
        def listed(channel):
            home = self.d.get("/api/home")
            record = next((a for g in home["gatherers"] if g["name"] == "g" for a in g["agents"]
                           if a["channel"] == channel), None)
            return record_now("g", record) if record is not None else None
        sid = self.stream("agents.now", {"channel": "c2"})
        now = self.item(sid, lambda i: "now" in i)["now"]
        self.assertEqual(now, {
            **listed("c2"),
            "v": 0,
            "context": {"tokens": 0, "limit": None},
            "recap": None,
        })
        self.assertEqual((now["agent"], now["group"], now["code"]), ("c2", "g", now["status"]))
        self.cancel(sid)
        agent = self.started("codex")
        sid = self.stream("agents.now", {"channel": agent})
        self.assertEqual(self.item(sid, lambda i: "now" in i)["now"]["terminal"]["open"], False)
        self.value("agents.reopen", {"channel": agent, "cols": 80, "rows": 24})      # the home changed: told
        opened = self.item(sid, lambda i: (i.get("now") or {}).get("terminal", {}).get("open") is True)["now"]
        self.assertEqual(opened["agent"], agent)
        self.assertTrue(until(lambda: listed(agent)["terminal"]["open"]))
        settled = listed(agent)                                                      # as the home lists it, settled

        def as_listed(now):
            return {k: v for k, v in now.items() if k not in {"v", "context", "recap"}}

        if as_listed(opened) != settled:
            self.item(sid, lambda i: i.get("now") is not None and as_listed(i["now"]) == settled)
        self.cancel(sid)
        none = self.stream("agents.now", {"channel": "nope", "group": "g"})
        self.assertIsNone(self.item(none, lambda i: "now" in i)["now"])              # the home lists no such agent
        self.cancel(none)

    def test_the_terminal_its_bytes_resize_keys_and_esc_and_its_start_over(self):
        agent = self.started()
        sid = self.stream("agents.terminal", {"channel": agent, "cols": 80, "rows": 24, "open": True})
        seen = []
        text = self.terminal_text(sid, "fake terminal 80x24", seen)
        self.assertIn("tty=True", text)
        self.value("agents.type", {"channel": agent, "data": "é".encode()})
        self.terminal_text(sid, "[got é]", seen)
        self.value("agents.resize", {"channel": agent, "cols": 90, "rows": 20})
        self.terminal_text(sid, "[resized 90x20]", seen)
        got = self.error("agents.interrupt", {"channel": agent})                      # idle: Esc stops nothing
        self.assertEqual(got["error"], "refused")
        self.assertIn("not at work", got["message"])
        self.cancel(sid)
        again = self.stream("agents.terminal", {"channel": agent, "cols": 90, "rows": 20})   # the one open: followed
        kept = self.item(again, lambda i: "data" in i)
        self.assertTrue(kept["reset"])                                               # from all that is kept
        self.assertIn(b"[got \xc3\xa9]", kept["data"])
        self.assertIsInstance(kept["at"], int)
        self.value("agents.type", {"channel": agent, "data": b"\x04"})                # the fake ag ends on Ctrl+D
        self.assertEqual(self.item(again, lambda i: "exit" in i), {"exit": 0})
        self.assertTrue(until(lambda: not self.session(agent)["terminal"]))           # its terminal gone
        gone = self.stream("agents.terminal", {"channel": agent, "cols": 90, "rows": 20})
        self.assertEqual(self.item(gone), {"exit": None, "none": True})

    def test_esc_stops_a_turn_a_message_opened_as_chat_s_does_harness_by_harness(self):
        for harness in ("claude", "codex"):
            channel = self.started(harness)
            with self.subTest(harness):
                sid = self.stream("agents.terminal", {"channel": channel, "cols": 80, "rows": 24, "open": True})
                seen = []
                self.terminal_text(sid, "fake terminal", seen)
                self.value("agents.send", {"channel": channel, "text": "do the thing", "cid": f"k-{channel}"})
                self.assertTrue(until(lambda: self.page_chat(channel)["current"]["state"] == "opening"))
                self.terminal_text(sid, "do the thing", seen)          # gone in once its harness started: before,
                #                                                        Esc takes it back, and is not typed
                self.assertIsNone(self.value("agents.interrupt", {"channel": channel}))
                self.terminal_text(sid, "[got ESC]", seen)                            # Esc, as Chat's is typed
                self.cancel(sid)

    def test_esc_refused_with_no_terminal_of_the_platform_s(self):
        got = self.error("agents.interrupt", {"channel": "c1"})                      # not started here
        self.assertEqual(got["error"], "not_found")

    def test_its_reads_are_the_page_s(self):
        g = "g"
        for call, args in (("agents.history", {"channel": "c2", "first": 1}),
                           ("agents.transcript", {"channel": "c2", "after": 2}),
                           ("agents.event_parts", {"row": 2})):
            with self.subTest(call):
                self.assertEqual(self.value(call, args), self.page(call, {**args, "group": g}))
        light = self.value("agents.group_events", {"channel": "c2", "limit": 1})          # the view's general reads
        self.assertEqual(([e["channel"] for e in light["events"]], light["more"]), (["c2"], True))
        self.assertEqual(set(self.value("agents.tasks", {})), {"tasks", "builds"})
        self.assertEqual(self.value("agents.find", {"q": "zzz-nowhere"}), {"hits": [], "more": False})
        picked = self.value("agents.picked_events", {"rows": [[1, 3]]})
        self.assertEqual(picked["rows"], [[1, 3]])
        self.assertEqual([e["row_id"] for e in self.value("agents.stored_events", {"rows": [[1, 3]]})["events"]],
                         [e["row_id"] for e in picked["events"]])
        detail = self.value("agents.detail", {"channel": "c1"})
        self.assertEqual(sorted(detail), sorted(self.page("agents.detail", {"group": g, "channel": "c1"})))
        reads = [r for r in (detail.get("reads") or detail.get("calls") or []) if isinstance(r, dict)
                 and r.get("read_id")]
        if reads:
            rid = reads[0]["read_id"]
            self.assertEqual(self.value("agents.context", {"read": rid}),
                             self.page("agents.context", {"group": g, "read": rid}))
        self.assertEqual(self.error("agents.image", {"row": 1, "call": "nope"})["error"], "not_found")

    def test_served_both_ways_in_to_lighthouse_s_own_apps_alone(self):
        """The pane's calls in its panel's hello (Lighthouse's own app asking `chat`), the page's own (its slot's) never;
        none of them in the hello of an app not first party, nor of one that does not ask `chat`."""
        calls = set(self.p.hello["hello"]["calls"])
        self.assertLessEqual({c.name for c in OWN}, calls)
        self.assertEqual({c.name for c in PAGE_ANSWERS} & calls, set())
        for name in ("notpane", "plainpane"):
            inst = self.d.open(name, "g", self.work)
            with Panel(self.d, name, inst) as p, self.subTest(name):
                self.assertEqual({c.name for c in OWN} & set(p.hello["hello"]["calls"]), set())

    def test_a_pasted_file_kept_for_its_agent(self):
        path = self.value("agents.upload", {"data": b"\x89PNG\r\n", "name": "shot.png"})["path"]
        self.assertTrue(path.startswith(os.path.join(self.home, "uploads")) and path.endswith(".png"))
        with open(path, "rb") as fh:
            self.assertEqual(fh.read(), b"\x89PNG\r\n")
        self.assertEqual(self.error("agents.upload", {"data": b"x", "type": "text/plain"})["error"], "invalid")

    def test_renamed_closed_reopened_and_discarded(self):
        named = self.value("agents.rename", {"channel": "c2", "name": " Parser\n fixes "})   # any agent of the home
        self.assertEqual(named["name"], "Parser fixes")
        agent = self.started("codex")
        self.assertIsNone(self.value("agents.reopen", {"channel": agent, "cols": 80, "rows": 24}))
        self.assertTrue(until(lambda: self.session(agent)["terminal"]))
        self.assertIsNone(self.value("agents.close", {"channel": agent}))
        self.assertTrue(until(lambda: not self.session(agent)["terminal"]))
        made = self.started()
        self.assertIsNone(self.value("agents.discard", {"channel": made}))
        self.assertNotIn(made, [s["session_id"] for s in self.d.sessions()])
        self.assertEqual(self.error("agents.discard", {"channel": "c1"})["error"], "not_found")  # not started here

    def test_the_group_s_model_over_a_prompt_and_what_it_made_saved(self):
        job = self.value("history.complete", {"prompt": "# The history\n\nBriefly.", "instruction": "Summarize.",
                                              "purpose": "chat-summary", "channel": "c1"})
        self.assertTrue(job["id"] and job["running"])
        self.assertEqual((job["group"], job["agent"], job["prompt_tokens"]), ("g", "c1", 5))
        done = self.value("history.job", {"job": job["id"], "wait": 30})
        self.assertFalse(done["running"])                                       # (the fake ag has no model: an error)
        self.assertIsNone(self.value("history.stop", {"job": job["id"]}))
        got = self.error("agents.picked_events", {"rows": [[1, 10_000_000]]})
        self.assertEqual(got["error"], "refused")                    # the agent layer's refusal, with its reason
        self.assertIn("events at once", got["message"])
        made = {"output": "## Commands\n- Run `make test`."}
        plan = self.value("history.save", {"kind": "agents", "made": made, "target": "dir", "directory": self.work})
        self.assertEqual([(os.path.basename(f["path"]), f["action"]) for f in plan["files"]], [("AGENTS.md", "create")])
        self.assertFalse(os.path.exists(os.path.join(self.work, "AGENTS.md")))       # the plan alone
        saved = self.value("history.save", {"kind": "agents", "made": made, "target": "dir", "directory": self.work,
                                            "version": plan["version"]})
        self.assertEqual(saved["saved"], [os.path.join(os.path.realpath(self.work), "AGENTS.md")])
        with open(saved["saved"][0]) as fh:
            self.assertIn("make test", fh.read())
        got = self.error("history.save", {"kind": "agents", "made": made, "target": "dir", "directory": self.work,
                                          "version": plan["version"]})                # it changed since that plan
        self.assertIn("changed since", got["message"])

    def test_its_backend_makes_them_too(self):
        got = self.d.tool("pane", self.inst, "detail", {"channel": "c2"}, caller=None)
        self.assertFalse(got.get("isError"), got)
        self.assertEqual(json.loads(got["content"][0]["text"])["reads"],
                         self.page("agents.detail", {"group": "g", "channel": "c2"})["reads"])

    def test_its_backend_makes_them_bound_to_no_instance(self):
        """As Chat's does: its panels are bound to none (every agent's pane), each call naming the agent's group."""
        got = self.d.tool("pane", self.inst, "events", {"channel": "c2"}, caller=None)
        self.assertFalse(got.get("isError"), got)
        self.assertEqual({e["type"] for e in json.loads(got["content"][0]["text"])["events"]}, {"user_message"})
        inst = self.d.open("notpane", "g", self.work)               # not first party: bound to none, no call of its
        got = self.d.tool("notpane", inst, "events", {"channel": "c2"}, caller=None)          # own (nor this one)
        self.assertTrue(got["isError"])
        self.assertIn("which instance", got["content"][0]["text"])

    def test_refused_to_an_app_not_first_party_or_not_asking_chat(self):
        for name, said in (("notpane", "only an app that comes with Lighthouse"), ("plainpane", "capabilities.chat")):
            inst = self.d.open(name, "g", self.work)
            with Panel(self.d, name, inst) as p:
                self.assertNotIn("agents.view", p.hello["hello"]["calls"])            # not served to it
                for call, args in (("agents.view", {"channel": "c2"}), ("agents.detail", {"channel": "c2"}),
                                   ("agents.terminal", {"channel": "c2", "cols": 80, "rows": 24}),
                                   ("history.save", {"kind": "agents", "made": {}, "target": "user"}),
                                   ("agents.send", {"channel": "c2", "text": "hi", "cid": "k"}),
                                   ("agents.interrupt", {"channel": "c2"})):
                    with self.subTest(app=name, call=call):
                        got = self.error(call, args, p)
                        self.assertEqual(got["error"], "refused")
                        if call != "agents.interrupt":
                            self.assertIn(said, got["message"])
            got = self.d.tool(name, inst, "detail", {"channel": "c2"}, caller=None)      # its backend's way in too
            self.assertTrue(got["isError"])
            self.assertIn(said, got["content"][0]["text"])


if __name__ == "__main__":
    unittest.main()
