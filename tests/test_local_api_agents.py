"""LocalAgentAPI's agents (lighthouse/agents/service/handlers/agents.py): each call done with today's sessions, groups,
names and coordinator agents, its refusals AgentAPI's, and the transitional calls today's routes and saved.py read. A
fake ag answers each message (test_platform_sessions.py's); no real agent runs."""

import json
import os
import sqlite3
import sys
import time
import unittest
import unittest.mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import _suite_home  # noqa: E402,F401 - the suite's home, never the user's, before anything reads one
from lighthouse.agents.model.ask import Asked, Choice  # noqa: E402
from lighthouse.agents.execution import harnesses  # noqa: E402
from lighthouse.agents.execution.harnesses.claude import ClaudeCode  # noqa: E402
from lighthouse.agents.model.agent import COORDINATOR
from lighthouse.agents.protocols.agent_api import Harness, Renamed, Sent, StartSpec, Started
from lighthouse.agents.model.errors import Invalid, NotFound, Refused  # noqa: E402
from lighthouse.agents.model.ports import NoApplication  # noqa: E402
from lighthouse.agents.service import callers  # noqa: E402
from lighthouse.utils import rpc  # noqa: E402
from lighthouse.agents.service.handlers import AgentParts, LocalAgentAPI, build  # noqa: E402
from lighthouse.agents.model.agent import Agent, HarnessName  # noqa: E402
from lighthouse.agents.organization import groups, members
from lighthouse.agents.organization import reach as crew_reach  # noqa: E402
from lighthouse.agents.service import listing as view_actors
from lighthouse.agents.knowledge.agents import agents as view_agents
from lighthouse.agents.knowledge.agents import home as view_home
from lighthouse.agents.knowledge.state import status as view_status
from lighthouse.agents.execution.runtime import actions, agents as runtime_agents, launch, sessions  # noqa: E402
from lighthouse.agents.knowledge import feed  # noqa: E402
from test_platform_sessions import SessionsBase  # noqa: E402


class AgentsBase(SessionsBase):
    """The sessions tests' home and fake ag, with LocalAgentAPI over their Sessions: its hub a real one, so a command's
    version is the count of what it rang."""

    def setUp(self):
        super().setUp()
        self.keeps_log("g")                           # where a name's event is put in
        self.hub = feed.Hub()
        self.coordination = unittest.mock.Mock()
        self.asks = {}                                # what each session's terminal asks now (the Server's `dialog`)
        self.api = LocalAgentAPI(AgentParts(sessions=self.s, hub=self.hub, coordination=self.coordination,
                                            dialog=self.asks.get))

    def made(self, **spec):
        return self.api.start(StartSpec(**{"group": "g", "cwd": self.work, "harness": "claude", **spec})).agent


class StartTest(AgentsBase):
    def test_a_new_session_in_its_group_on_the_default_harness_where_none_is_named(self):
        got = self.api.start(StartSpec(group="g", cwd=self.work, permission_mode="plan", model="sonnet"))  # (none named)
        self.assertIsInstance(got, Started)
        row = self.api.session(got.agent)
        self.assertEqual([row[k] for k in ("gatherer", "cwd", "harness", "permission_mode", "model", "role")],
                         ["g", self.work, harnesses.DEFAULT, "plan", "sonnet", None])
        self.assertEqual(got.v, self.hub.version)

    def test_fresh_history_scope_excludes_unproved_and_moved_sessions(self):
        from dataclasses import replace

        created = self.made()
        row = self.s.listed(created).agent
        self.assertNotIn(created, self.s.runners)
        self.api.events(created, group="g", scoped=True)
        with self.assertRaises(NotFound):
            self.api.events(created, group="other", scoped=True)
        for actor, owner in (("stale", runtime_agents.own_instance), ("foreign", "other-instance")):
            with unittest.mock.patch.object(runtime_agents, "own_instance", owner):
                runtime_agents.add(replace(row, id=actor))
            self.assertNotIn(actor, self.s.runners)
            with self.assertRaises(NotFound, msg=actor):
                self.api.events(actor, group="g", scoped=True)
        members.insert("g", [{"type": "group", "properties": {"channel": created},
                              "payload": {"group": "other", "was": "g"}}])
        with self.assertRaises(NotFound):
            self.api.events(created, group="g", scoped=True)
        self.assertIsNotNone(self.api.events(created, group="other", scoped=True).source)

    def test_fresh_startup_proof_cannot_override_revoked_replica_scope(self):
        agent = self.made()
        self.assertIsNone(self.api.events(agent, group="g", scoped=True).source)
        from lighthouse.core.db import changes
        with unittest.mock.patch.object(changes, "held", return_value={"scope": "filtered", "channels": []}):
            with self.assertRaises(NotFound):
                self.api.events(agent, group="g", scoped=True)

    def test_scoped_history_resumes_after_fresh_session_has_a_placement(self):
        agent = self.made()
        self.assertIsNone(self.api.events(agent, group="g", scoped=True).source)
        members.insert("g", [{"type": "group", "properties": {"channel": agent}, "payload": {"group": "g"}}])
        page = self.api.events(agent, group="g", scoped=True)
        self.assertIsNotNone(page.source)
        self.assertGreater(page.next, 0)
        self.assertFalse(self.api.parts.created_here(agent, "g"))

    def test_creation_proof_is_retired_at_close_discard_or_eviction(self):
        with unittest.mock.patch.object(runtime_agents, "own_instance", None):
            self.api = build(live_updates=False)
            try:
                discarded, closed, unqueried = (self.made() for _ in range(3))
                for agent in (discarded, closed, unqueried):
                    self.assertTrue(self.api.parts.created_here(agent, "g"))
                self.api.parts.execution.discard(discarded)
                self.assertFalse(self.api.parts.created_here(discarded, "g"))
                runtime_agents.change(closed, kept=1)
                self.api.parts.execution.stop(closed)
                self.assertFalse(self.api.parts.created_here(closed, "g"))
                for index in range(256):
                    self.api.parts.remember_creation(f"new-{index}", "g")
                self.assertFalse(self.api.parts.created_here(unqueried, "g"))
                with self.assertRaises(NotFound):
                    self.api.events(unqueried, group="g", scoped=True)
            finally:
                self.api.parts.sessions.close()

    def test_service_restart_requires_placement_and_then_recovers_its_history(self):
        with unittest.mock.patch.object(runtime_agents, "own_instance", None):
            self.api = build(live_updates=False)
            try:
                agent = self.made()
                members.insert("g", [
                    {"type": "group", "properties": {"channel": "other-agent"}, "payload": {"group": "other"}},
                    {"type": "user_message", "properties": {"channel": "other-agent"}, "payload": "other group's turn"},
                ])
                foreign = self.api.events("other-agent", group="other", scoped=True, stored=True)
                self.assertIn("other group's turn", [event.payload for event in foreign.events])
                first_page = self.api.events(agent, group="g", scoped=True, stored=True, tail=10, openings=True)
                self.assertEqual((first_page.events, first_page.source, first_page.next), ([], None, 0))
            finally:
                self.api.parts.sessions.close()
            self.api = build(live_updates=False)
            try:
                self.assertEqual(self.api.session(agent)["gatherer"], "g")
                for group in ("g", "other"):
                    with self.assertRaises(NotFound):
                        self.api.events(agent, group=group, scoped=True)
                members.insert("g", [
                    {"type": "group", "properties": {"channel": agent}, "payload": {"group": "g"}},
                    {"type": "user_message", "properties": {"channel": agent}, "payload": "first stored turn"},
                ])
                recovered = self.api.events(agent, group="g", scoped=True, stored=True)
                self.assertIsNotNone(recovered.source)
                self.assertEqual([event.payload for event in recovered.events if event.type == "user_message"],
                                 ["first stored turn"])
                with self.assertRaises(NotFound):
                    self.api.events(agent, group="other", scoped=True)
            finally:
                self.api.parts.sessions.close()

    def test_context_write_outage_does_not_block_an_ordinary_creation(self):
        with unittest.mock.patch.object(actions, "start_record", side_effect=RuntimeError("context unavailable")) as write:
            agent = self.made()
        write.assert_not_called()
        self.assertEqual(self.api.events(agent, group="g", scoped=True).events, [])
        self.assertIsNone(self.api.events(agent, group="g", scoped=True).source)
        with self.assertRaises(NotFound):
            self.api.events(agent, group="g", after=1, scoped=True)
        self.api.discard(agent)
        with self.assertRaises(NotFound):
            self.api.events(agent, group="g", scoped=True)

    def test_one_naming_none_runs_on_the_home_s_harness_and_says_whether_an_executor_can_run_its_tools(self):
        """Step 25: "" is the home's harness (the runtime's `start_harness`: [start] harness where it runs); `machine`,
        whether the harness has a machine part -- Claude Code and Codex have one, Antigravity none -- so the platform
        opens the agent's own executor."""
        with unittest.mock.patch.object(sessions, "start_harness", return_value=HarnessName("codex")):
            got = self.api.start(StartSpec(group="g", cwd=self.work, harness=""))
        self.assertEqual((self.api.session(got.agent)["harness"], got.machine), ("codex", True))
        for harness, machine in (("claude", True), ("antigravity", False)):
            self.assertEqual(self.api.start(StartSpec(group="g", cwd=self.work, harness=harness)).machine, machine)

    def test_today_s_refusals_are_refused(self):
        with self.assertRaisesRegex(Refused, "a gatherer name can only contain"):
            self.made(group="a b")
        with self.assertRaisesRegex(Refused, "harness 'nope'"):
            self.made(harness="nope")
        self.assertEqual(self.api.sessions(), [])

    def test_an_app_job_keeps_its_private_group_at_launch(self):
        owner = self.made()
        private = f"self:{owner}"
        members.insert("g", [{"type": "group", "properties": {"channel": owner},
                              "payload": {"group": private, "was": "g"}}])
        got = self.api.start(StartSpec(group=private, cwd=self.work, harness="claude"))
        self.assertEqual(self.api.session(got.agent)["gatherer"], private)
        self.assertEqual(members.now(records=True)[got.agent], private)
        self.assertEqual(launch.launch_group(Agent.from_session(self.api.session(got.agent))), "g")
        self.api.send(got.agent, "pick today's papers", sender="paper_news",
                      said={"kind": "pick", "fields": {"day": "Friday"}, "shared": "none", "kept": "line"})
        self.until(lambda: os.path.exists(self.log) and {"message": "pick today's papers"} in self.logged())

    def test_an_app_on_its_own_can_start_its_first_job(self):
        with unittest.mock.patch.object(members, "group_names", return_value=["g"]):
            got = self.api.start(StartSpec(group="self:app:example", cwd=self.work, harness="claude"))
        self.assertEqual(members.now(records=True)[got.agent], "self:app:example")
        self.assertEqual(launch.launch_group(Agent.from_session(self.api.session(got.agent))), "g")

    def test_failure_to_record_a_private_group_leaves_no_new_agent(self):
        with unittest.mock.patch.object(members, "runs_under", return_value="g"), \
                unittest.mock.patch.object(actions, "insert", side_effect=RuntimeError("write failed")):
            with self.assertRaisesRegex(Refused, "write failed"):
                self.api.start(StartSpec(group="self:app:example", cwd=self.work, harness="claude"))
        self.assertEqual(self.api.sessions(), [])

    def test_on_its_own_it_is_started_by_groups(self):
        row = self.s.create("g", self.work, "acceptEdits", harness="codex", model="m1", alone=True)
        with unittest.mock.patch.object(groups, "start_alone", return_value=row) as alone:
            got = self.made(alone=True, harness="codex", permission_mode="acceptEdits", model="m1")
        alone.assert_called_once_with(self.s, "g", self.work, "codex", "acceptEdits", "m1")
        self.assertEqual(got, row.id)
        refusal = groups.GroupError("no group 'g' to run it under")
        with unittest.mock.patch.object(groups, "start_alone", side_effect=refusal):
            with self.assertRaisesRegex(Refused, "no group 'g'"):
                self.made(alone=True)

    def test_a_coordinator_is_started_in_its_group_or_on_its_own(self):
        row = self.s.create("g", self.work, role=COORDINATOR, harness="claude")
        self.coordination.start.return_value = row
        got = self.api.start(StartSpec(group="g", cwd="", role=COORDINATOR))
        self.coordination.start.assert_called_once_with("g", None, harnesses.DEFAULT, None, alone=False)
        self.assertEqual(got.agent, row.id)
        self.coordination.start.side_effect = crew_reach.CoordinationError("an actor on its own has no coordinator agent")
        with self.assertRaisesRegex(Refused, "no coordinator agent"):
            self.api.start(StartSpec(group="self:x", cwd=self.work, harness="codex", role=COORDINATOR, alone=True))
        self.assertEqual(self.coordination.start.call_args.args, ("self:x", self.work, "codex", None))
        self.api.parts.coordination = None
        with self.assertRaisesRegex(Refused, "no coordinator agents"):
            self.api.start(StartSpec(group="g", cwd="", role=COORDINATOR))


class SendTest(AgentsBase):
    def test_a_message_starts_its_agent_and_one_while_it_works_waits(self):
        os.environ["FAKE_AG_DELAY"] = "1"
        sid = self.made()
        first = self.api.send(sid, "hello", cid="c1")
        self.assertEqual((type(first), first.queued), (Sent, False))
        second = self.api.send(sid, "and then")
        self.assertTrue(second.queued)
        self.until(lambda: os.path.exists(self.log) and {"message": "and then"} in self.logged())
        self.assertEqual([x["cid"] for x in self.api.session(sid)["sent"]][:1], ["c1"])

    def test_one_not_started_here_is_taken_in_by_its_group_first(self):
        sid = self.made()
        with unittest.mock.patch.object(self.s, "adopt", return_value=Agent.from_session(self.api.session(sid))) as adopted:
            self.api.send(sid, "hi", group="g")
        adopted.assert_called_once_with("g", sid)
        with self.assertRaisesRegex(Refused, "not a session of a gatherer"):
            self.api.send("not a channel", "hi", group="g")

    def test_while_its_terminal_asks_about_its_plan_the_message_is_what_to_change(self):
        sid = self.made()
        self.asks[sid] = Asked.of({"kind": "plan", "id": "p1", "harness": "codex"}, HarnessName("codex"))
        with unittest.mock.patch.object(self.s, "answer") as answered:
            got = self.api.send(sid, "make step 2\nsay goodbye")
        answered.assert_called_once_with(sid, self.asks[sid], Choice({"plan": "change", "text": "make step 2 say goodbye"}))
        self.assertEqual(got.queued, False)

    def test_refused_while_its_terminal_asks_a_question_or_with_nothing_to_send(self):
        sid = self.made()
        self.asks[sid] = Asked.of({"kind": "question", "id": "q1", "harness": "codex"}, HarnessName("codex"))
        with self.assertRaisesRegex(Refused, "Codex is asking a question in the terminal"):
            self.api.send(sid, "hi")
        del self.asks[sid]
        with self.assertRaisesRegex(Refused, "the message is empty"):
            self.api.send(sid, "  ")
        with self.assertRaisesRegex(Refused, "no session nope started from the platform"):
            self.api.send("nope", "hi")

    def test_a_message_its_terminal_cannot_take_says_what_its_box_holds(self):
        sid = self.made()
        with unittest.mock.patch.object(self.s, "send", side_effect=sessions.NotAtBox("a dialog has the keys", "away")):
            with self.assertRaises(Refused) as refused:
                self.api.send(sid, "hi")
        self.assertEqual((str(refused.exception), refused.exception.details),
                         ("a dialog has the keys", {"box": "away"}))


class StopAnswerDiscardTest(AgentsBase):
    def test_stopped_its_agent_ends(self):
        sid = self.made()
        self.api.send(sid, "hi")
        self.until(lambda: self.api.session(sid)["status"] == "idle")
        self.assertIsInstance(self.api.stop(sid), int)
        self.until(lambda: self.api.session(sid)["status"] == "stopped")
        with self.assertRaisesRegex(Refused, "no session nope"):
            self.api.stop("nope")

    def test_an_answer_goes_to_what_it_asks_by_its_id(self):
        sid = self.made()
        asked = {"id": "q1", "kind": "question", "at": 1.0}
        with unittest.mock.patch.object(view_status, 'asking_of', return_value=asked) as asking, \
                unittest.mock.patch.object(self.s, "answer") as answered:
            self.assertIsInstance(self.api.answer(sid, "q1", {"answers": [{"text": "Mango"}]}), int)
            answered.assert_called_once_with(sid, Asked.of(asked, harnesses.DEFAULT), Choice({"answers": [{"text": "Mango"}]}))
            asking.assert_called_once_with("g", sid, self.work, None)     # (no follower: none watching)
            for other in ("q2", ""):
                with self.assertRaisesRegex(Refused, "that question is no longer open"):
                    self.api.answer(sid, other, {})
        shown = {"id": "d1", "kind": "dialog"}           # a dialog only its screen shows, by its id
        with unittest.mock.patch.object(view_status, 'shown_ask', return_value=shown), \
                unittest.mock.patch.object(view_status, 'asking_of') as asking, \
                unittest.mock.patch.object(self.s, "answer") as answered:
            self.api.answer(sid, "d1", {"pick": 1})
        answered.assert_called_once_with(sid, Asked.of(shown, harnesses.DEFAULT), Choice({"pick": 1}))   # (its agent's)
        asking.assert_not_called()
        with self.assertRaises(NotFound):
            self.api.answer("nope", "q1", {})

    def test_an_answer_today_s_terminal_refuses_is_refused(self):
        sid = self.made()
        with unittest.mock.patch.object(view_status, 'asking_of', return_value={"id": "q1", "kind": "question"}):
            with self.assertRaisesRegex(Refused, "doesn't run this session's terminal"):
                self.api.answer(sid, "q1", {})

    def test_one_never_started_is_forgotten(self):
        sid = self.made()
        before = self.hub.version
        self.assertEqual(self.api.discard(sid), self.hub.version)
        self.assertGreater(self.hub.version, before)                 # every open page's list told
        self.assertEqual(self.api.sessions(), [])
        with self.assertRaises(NotFound):
            self.api.discard(sid)

    def test_one_with_a_conversation_is_kept(self):
        sid = self.made()
        with unittest.mock.patch.object(view_agents, 'has_conversation', return_value=True):
            with self.assertRaisesRegex(Refused, "already has a conversation"):
                self.api.discard(sid)
        self.api.send(sid, "hi")
        self.until(lambda: self.api.session(sid)["turns"] == 1)
        with self.assertRaisesRegex(Refused, "it's running|already had a turn"):
            self.api.discard(sid)


class RenameTest(AgentsBase):
    def test_the_name_kept_in_its_group_and_given_to_its_harness(self):
        record = os.path.join(self.tmp.name, "s1.jsonl")
        with open(record, "w") as fh:
            fh.write('{"type":"user"}\n')
        before = self.hub.version
        with unittest.mock.patch.object(ClaudeCode, "record_path", lambda self, session, cwd=None, config=None: record):
            got = self.api.rename("s1", " Night\n watch ", group="g", harness="claude", cwd=self.work)
        self.assertEqual(got, Renamed(v=self.hub.version, name="Night watch", store="named in its record", error=None,
                                      terminal=False))
        self.assertGreater(self.hub.version, before)
        self.assertEqual(self.stored("name"), [("s1", {"text": "Night watch", "by": "user"})])

    def test_a_harness_that_keeps_no_name_says_why_and_the_name_is_kept_all_the_same(self):
        got = self.api.rename("s1", "x", group="g", harness="pi")
        self.assertEqual((got.name, got.store, got.error, got.terminal),
                         ("x", None, "Pi keeps no name ag can set", False))
        self.assertIn("isn't supported", self.api.rename("s1", "x", group="g").error)
        with self.assertRaisesRegex(Refused, "which actor"):
            self.api.rename("s1", "x")


class QueriesTest(AgentsBase):
    def test_models_as_the_harness_lists_them(self):
        self.assertEqual(self.api.models("no such harness"), {"models": [], "default": None})

    def test_the_harnesses_the_home_can_start_as_plain_data_the_default_first(self):
        """What the application knows of harnesses (an app's `agents.harnesses`, `start` with none named) without
        harness_kit: each one the home can start, its label and how it runs."""
        with unittest.mock.patch.object(sessions, "available", return_value=["codex", harnesses.DEFAULT, "nope"]):
            got = self.api.harnesses()
        default = harnesses.get(harnesses.DEFAULT)
        self.assertEqual([h.name for h in got], [harnesses.DEFAULT, "codex"])          # one it has no rules for: none
        self.assertEqual(got[0], Harness(name=harnesses.DEFAULT, label=default.label, default=True,
                                         terminal=default.runs_in_terminal, headless=bool(default.headless)))
        self.assertEqual((got[1].label, got[1].default), (harnesses.get("codex").label, False))
        with unittest.mock.patch.object(sessions, "available", return_value=[]):
            self.assertEqual(self.api.harnesses(), [])

    def test_the_default_is_the_home_s_start_harness_where_it_runs(self):
        """Step 25: [start] harness where it runs here, else Claude Code where it runs, else the first that runs -- what
        `harnesses` puts first and `start_options` says."""
        cases = (("codex", ["claude", "codex"], "codex"), ("", ["claude", "codex"], "claude"),
                 ("codex", ["claude"], "claude"), ("", ["codex", "pi"], "codex"), ("nope", ["pi"], "pi"))
        for chosen, runs, default in cases:
            with unittest.mock.patch.object(sessions, "available", return_value=runs), \
                    unittest.mock.patch.object(sessions.home_settings, "start_harness", return_value=chosen):
                self.assertEqual(sessions.start_harness(), default, (chosen, runs))
                self.assertEqual([(h.name, h.default) for h in self.api.harnesses()][0], (default, True))
                self.assertEqual(self.api.start_options()["start_harness"], default)
        with unittest.mock.patch.object(sessions, "available", return_value=[]):
            self.assertEqual((sessions.start_harness(), self.api.start_options()["start_harness"]),
                             (harnesses.DEFAULT, ""))
        self.assertEqual(self.api.start_options()["start_group"], "default")   # (step 35: [start] group, none set)

    def test_sessions_and_one_session_as_the_table_has_them(self):
        older, newer = self.made(), self.made()
        self.assertEqual({r["session_id"] for r in self.api.sessions()}, {older, newer})
        self.assertEqual(self.api.session(older)["session_id"], older)
        self.assertIn("terminal", self.api.session(older))
        with self.assertRaisesRegex(NotFound, "no session nope"):
            self.api.session("nope")

    def test_the_home_s_records_of_some_agents_of_a_group(self):
        sid, other = self.made(), self.made()
        [record] = self.api.home_records("g", [sid])
        self.assertEqual((record["channel"], record["session"]["session_id"]), (sid, sid))
        with unittest.mock.patch.object(view_home, 'actors', side_effect=sqlite3.OperationalError("locked")):
            with self.assertRaisesRegex(Refused, "not read: locked"):
                self.api.home_records("g", [sid])

    def test_an_idle_agent_put_away_is_kept_to_resume(self):
        sid = self.made()
        self.api.send(sid, "hi")
        self.until(lambda: self.api.session(sid)["status"] == "idle")
        self.assertFalse(self.api.put_away(sid, time.time() - 3600))          # used since
        self.assertTrue(self.api.put_away(sid, time.time() + 1))
        self.until(lambda: self.api.session(sid)["status"] == "stopped")
        self.assertGreater(self.api.session(sid)["kept"], 0)


class _Request:
    """What callers.py reads of a request: its caller's kind, and an agent caller's id on its connection."""

    def __init__(self, caller, agent=None):
        self.caller = caller
        self.link = type("Link", (), {"data": {"agent": agent} if agent else {}})()


class ActorsCallsTest(AgentsBase):
    """`lighthouse actors`' calls (handlers/actors.py), each its own: coordination's, answered as their asker."""

    def setUp(self):
        super().setUp()
        self.coordination.application = NoApplication()

    def test_each_call_is_coordination_s_asked_as_the_actor_the_platform_names(self):
        """Its actions coordination's; what only reads (`show`, `list`, ...) the view's, on the same coordination."""
        with unittest.mock.patch.object(view_actors, "show", return_value={"actor": "b"}) as show:
            self.assertEqual(self.api.actors_show("b", actor="a1"), {"actor": "b"})
        show.assert_called_once_with(self.coordination, "a1", "b")
        self.api.actors_send("b", "hi", with_actors=["c", "2"], actor="a1")
        self.coordination.send.assert_called_once_with("a1", "b", "hi", ["c", "2"])
        self.coordination.new.return_value = {"started": True, "actor": {"id": "n1"}}
        self.api.actors_new("go", app="browser", actor="a1")
        self.assertEqual(self.coordination.new.call_args.args, ("a1", "go", None, None, None, None, None))
        self.assertEqual(self.coordination.new.call_args.kwargs, {"group": None, "browser": True})
        with self.assertRaisesRegex(Invalid, "which agent asks"):                 # the platform names one
            self.api.actors_list()

    def test_the_platform_names_whom_it_asks_as(self):
        """(37.3c: the platform the one caller) the actor named, else refused as Invalid."""
        with unittest.mock.patch.object(view_actors, "show", return_value={"actor": "b"}) as show, \
                callers.answering(_Request(callers.PLATFORM)):
            self.api.actors_show("b", actor="a7")
            with self.assertRaisesRegex(Invalid, "which agent asks"):
                self.api.actors_show("b")
        self.assertEqual([c.args for c in show.call_args_list], [(self.coordination, "a7", "b")])
        with callers.answering(_Request(callers.PLATFORM)):
            self.assertEqual(callers.asker("a1"), "a1")
        self.assertEqual(callers.calling(), (callers.PLATFORM, None))            # (none answered now: the platform's)

    def test_a_hello_names_the_platform_or_an_agent(self):
        link = type("Link", (), {"data": {}})()
        self.assertEqual(callers.caller({"caller": "platform"}, link), "platform")
        self.assertIsNone(callers.caller({}, link))                    # (one that only asks if it answers)
        for said in ({"caller": "agent:019a-b_c"}, {"caller": "agent:"}, {"caller": "someone"}):   # (37.3c: no agent's)
            with self.subTest(said), self.assertRaises(rpc.Refused):
                callers.caller(said, type("Link", (), {"data": {}})())

    def test_where_a_new_actor_goes_is_the_application_s(self):
        application = self.coordination.application = unittest.mock.Mock()
        application.app_agents.return_value = {}
        application.place.return_value = {"group": "g2", "then": 7}
        order = []

        def new(*_args, placed=None, **_kwargs):                            # as coordination's: made, then placed,
            order.append("made")                                            # then its first message
            shown = placed("n1") if placed is not None else None
            order.append("message")
            return {"started": True, "actor": {**(shown or {}), "id": "n1", "channel": "n1"}}
        self.coordination.new.side_effect = new
        application.placed.side_effect = lambda *a: order.append("placed") or {"saved": False, "folder": "F"}
        got = self.api.actors_new("go", place="F", actor="a1")
        application.place.assert_called_once_with("a1", "F", None)
        self.assertEqual(set(self.coordination.new.call_args.kwargs), {"group", "placed"})
        self.assertEqual(self.coordination.new.call_args.kwargs["group"], "g2")
        application.placed.assert_called_once_with("a1", "n1", "g2", 7)
        self.assertEqual(order, ["made", "placed", "message"])            # filed before its first message launches it
        self.assertEqual(list(got["actor"].items()), [("saved", False), ("folder", "F"), ("id", "n1"), ("channel", "n1")])
        application.place.return_value = None                                    # no platform to say
        with self.assertRaisesRegex(Refused, "no platform answers to put it in F"):
            self.api.actors_new("go", place="F", actor="a1")
        self.api.actors_new("go", actor="a1")                                    # (put nowhere: started all the same)
        self.assertEqual(self.coordination.new.call_count, 2)

    def test_an_app_s_own_agent_an_actor_starts_is_left_where_the_platform_files_it(self):
        """(DESIGN.md 44.8) `actors_new --<app>`: the app's agent filed in App agents as the platform starts it -- not in
        the asker's folder; a folder named, or a subagent, placed as any."""
        application = self.coordination.application = unittest.mock.Mock()
        application.app_agents.return_value = {}
        application.place.return_value = {"group": "g", "then": 7}
        self.coordination.new.return_value = {"started": True, "actor": {"id": "n1"}}
        self.api.actors_new("go", app="browser", actor="a1")
        application.place.assert_called_once_with("a1", None, None)
        self.assertEqual(self.coordination.new.call_args.kwargs, {"group": "g", "browser": True})   # (no `placed`)
        self.api.actors_new("go", app="browser", place="F", actor="a1")
        self.assertEqual(set(self.coordination.new.call_args.kwargs), {"group", "placed", "browser"})
        application.place.return_value = {"group": "g", "then": {"folder": 7, "subagent": True}}
        self.api.actors_new("go", app="browser", subagent=True, actor="a1")
        self.assertIn("placed", self.coordination.new.call_args.kwargs)

    def test_a_new_actor_its_filing_refused_is_started_all_the_same_unfiled(self):
        """Filing it refused before its first message (its folder deleted meanwhile, say): never left unstarted --
        sent its first message, at its group's top, as before the application was asked first; the refusal said."""
        application = self.coordination.application = unittest.mock.Mock()
        application.app_agents.return_value = {}
        application.place.return_value = {"group": "g", "then": {"folder": 7, "subagent": True}}
        application.placed.side_effect = Refused("no folder 7 in g")
        order = []

        def new(*_args, placed=None, **_kwargs):
            order.append("made")
            shown = placed("n1") if placed is not None else None
            order.append("message")
            return {"started": True, "actor": {**(shown or {}), "id": "n1", "channel": "n1"}}
        self.coordination.new.side_effect = new
        got = self.api.actors_new("go", subagent=True, actor="a1")
        self.assertEqual(order, ["made", "message"])                         # its first message sent all the same
        self.assertEqual(got["actor"], {"id": "n1", "channel": "n1"})
        self.assertIn("no folder 7 in g", got["unfiled"])
        self.assertIn("started all the same", got["unfiled"])
        application.placed.side_effect = None
        application.placed.return_value = {"saved": False, "folder": None}
        self.assertNotIn("unfiled", self.api.actors_new("go", subagent=True, actor="a1"))

    def test_an_app_s_own_agent_is_named_by_its_app_wherever_it_is_shown(self):
        application = self.coordination.application = unittest.mock.Mock()
        application.app_agents.return_value = {"x1": {"name": "docwriter", "label": "DocWriter"}}
        with unittest.mock.patch.object(view_actors, "coordinators_of", return_value={
                "you": "a1", "node": None, "over": [{"id": "x1", "channel": "x1", "gatherer_agent": False}],
                "under": [{"id": "y", "channel": "y", "gatherer_agent": False}]}):
            got = self.api.actors_coordinators(actor="a1")
        self.assertEqual(got["over"][0], {"id": "x1", "channel": "x1", "gatherer_agent": False, "docwriter": True,
                                          "app": {"name": "docwriter", "label": "DocWriter"}})
        self.assertNotIn("app", got["under"][0])

    def test_refused_as_coordination_refuses(self):
        with unittest.mock.patch.object(view_actors, "listed",
                                        side_effect=crew_reach.CoordinationError("no actor a1 in this platform's home")), \
                self.assertRaisesRegex(Refused, "no actor a1"):
            self.api.actors_list(actor="a1")
        self.api.parts.coordination = None
        with self.assertRaisesRegex(Refused, "no coordination"):
            self.api.actors_list(actor="a1")


class TypesTest(unittest.TestCase):
    def test_what_rename_answers_and_a_start_on_its_own_come_back_from_json(self):
        for value in (Renamed(v=4, name="Night watch", store="named in its record", error=None, terminal=True),
                      StartSpec(group="g", cwd="/w", harness="claude", alone=True)):
            self.assertEqual(type(value).from_dict(json.loads(json.dumps(value.to_dict()))), value)


if __name__ == "__main__":
    unittest.main()
