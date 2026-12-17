"""Several Lighthouse instances of one server (DESIGN.md, step 43, I1; lighthouse/agents/execution/runtime/instances.py):
each instance kept, by its home's id; every agent kept with the instance that started it, those of before taken as the
first instance's; only an agent's own instance holds and drives it -- another's registry refuses it, naming the
instance that runs it, and never makes a runner (so never a process) for it; what a process from before left running is
stopped at a start only where it was this instance's. (I3) The home's read says where another instance's agent runs,
and lists it not running while the server's router says that instance is down; a whole home's say nothing new. Every
test on a server's folder and two instance homes of its own (core's home.py `point_at`), never the user's."""

import os
import sys
import tempfile
import unittest

TESTS = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(TESTS)
sys.path.insert(0, ROOT)
sys.path.insert(0, TESTS)

import _suite_home  # noqa: E402,F401 - the suite's home, never the user's, before anything reads one

from lighthouse.agents import db  # noqa: E402
from lighthouse.agents.execution.runtime import agents, instances  # noqa: E402
from lighthouse.agents.execution.runtime.errors import SessionError  # noqa: E402
from lighthouse.agents.model.agent import Agent, RunPhase  # noqa: E402
from lighthouse.core import home as homes  # noqa: E402
from lighthouse.core.machines.found import home_id  # noqa: E402


def agent(aid: str, status: RunPhase = RunPhase.STOPPED) -> Agent:
    return Agent(id=aid, group="g", started_in="g", harness="claude", cwd="/tmp", permission_mode="auto",
                 created_at="2026-12-09T00:00:00+00:00", status=status)


class Split(unittest.TestCase):
    """A server's folder and instance homes A and B, each with data.json naming it; the agent layer pointed at A."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="gx-instances-")
        self.addCleanup(self.tmp.cleanup)
        self.server = os.path.join(self.tmp.name, "srv")
        self.a, self.b = os.path.join(self.tmp.name, "a"), os.path.join(self.tmp.name, "b")
        homes.mark_server(self.server)
        for h in (self.a, self.b):
            os.makedirs(h)
            homes.point_data(h, self.server)
        self.saved = homes.point_at(self.a)
        self.addCleanup(homes.point_at, self.saved)
        was = agents.own_instance
        self.addCleanup(setattr, agents, "own_instance", was)
        agents.own_instance = None

    def at(self, home):
        homes.point_at(home)
        return instances.register(home)


class RegisterTest(Split):
    def test_each_instance_kept_by_its_homes_id_in_the_servers_database(self):
        ia = self.at(self.a)
        ib = self.at(self.b)
        self.assertEqual((ia, ib), (home_id(self.a), home_id(self.b)))
        self.assertNotEqual(ia, ib)
        self.assertEqual([r["id"] for r in instances.every()], [ia, ib])          # the first first
        self.assertEqual(instances.get(ia)["home"], self.a)
        self.assertEqual(instances.get(ib)["name"], "b")
        # a hidden folder's name without its dot (~/.lighthouse: lighthouse); one that is only dots, as it is
        self.assertEqual([instances._name(h) for h in ("/u/.lighthouse", "/u/.lighthouse/", "/u/clients/vm-full", "/u/..")],
                         ["lighthouse", "lighthouse", "vm-full", ".."])
        self.assertTrue(os.path.exists(os.path.join(self.server, "agents", "agents.db")))
        self.assertFalse(os.path.exists(os.path.join(self.a, "agents", "agents.db")))
        again = self.at(self.a)                                                    # a restart: the same row
        self.assertEqual(again, ia)
        self.assertEqual(len(instances.every()), 2)
        self.assertEqual(instances.every()[0]["id"], ia)                           # still the first

    def test_the_agents_of_before_are_the_first_instances(self):
        agents.add(agent("old-1"))                                                 # (no instance registered yet)
        agents.add(agent("old-2"))
        self.assertIsNone(agents.instance_of("old-1"))
        ia = self.at(self.a)
        self.assertEqual(agents.instance_of("old-1"), ia)
        self.assertEqual(agents.instance_of("old-2"), ia)
        self.at(self.b)                                                            # a second: takes none of them
        self.assertEqual(agents.instance_of("old-1"), ia)

    def test_an_agent_is_kept_with_the_instance_that_started_it(self):
        ia = self.at(self.a)
        agents.add(agent("of-a"))
        ib = self.at(self.b)
        agents.add(agent("of-b"))
        self.assertEqual(agents.instance_of("of-a"), ia)
        self.assertEqual(agents.instance_of("of-b"), ib)
        self.assertTrue(agents.mine("of-b"))
        self.assertFalse(agents.mine("of-a"))
        self.assertTrue(agents.mine("not-kept"))                                   # (one to take in: adopt)

    def test_a_whole_home_is_its_own_only_instance_as_before(self):
        whole = os.path.join(self.tmp.name, "w")
        os.makedirs(whole)
        homes.point_at(whole)
        agents.add(agent("w-1"))
        iw = instances.register(whole)
        self.assertEqual(agents.instance_of("w-1"), iw)
        self.assertTrue(agents.mine("w-1"))
        self.assertEqual([r["id"] for r in instances.every()], [iw])


class HoldTest(Split):
    def test_another_instances_agent_is_refused_and_no_runner_made(self):
        from lighthouse.agents.execution.runtime.registry import Sessions
        self.at(self.a)
        agents.add(agent("of-a"))
        self.at(self.b)
        registry = Sessions()
        with self.assertRaises(SessionError) as got:
            registry._runner("of-a")
        said = str(got.exception)
        self.assertIn("of-a", said)
        self.assertIn("another Lighthouse instance of this server", said)
        self.assertIn(f"a, at {self.a}", said)
        self.assertNotIn("of-a", registry.runners)
        with self.assertRaises(SessionError):
            registry.terminal("of-a")                                              # (the page's commands: refused)
        with self.assertRaises(SessionError):
            registry.send("of-a", "hello")
        self.assertNotIn("of-a", registry.runners)

    def test_what_a_start_finds_left_running_is_stopped_only_where_it_was_its_own(self):
        self.at(self.a)
        agents.add(agent("of-a", RunPhase.TERMINAL))
        self.at(self.b)
        agents.add(agent("of-b", RunPhase.TERMINAL))
        stopped, known = agents.left_running([])                                   # B's start, holding nothing
        self.assertEqual(stopped, ["of-b"])
        self.assertEqual(agents.get("of-a").status, RunPhase.TERMINAL)             # A's: A's to say
        self.assertEqual(known, {"of-a", "of-b"})


class PlacesTest(Split):
    """(I3) Where each agent of another instance runs, and whether that instance is up: the router's word."""

    def setUp(self):
        super().setUp()
        self.addCleanup(instances.told_by, None)
        instances.told_by(None)

    def test_another_instances_agents_named_with_where_they_run(self):
        ia = self.at(self.a)
        agents.add(agent("of-a"))
        self.at(self.b)
        agents.add(agent("of-b"))
        self.assertEqual(agents.others(), {"of-a": ia})
        self.assertEqual(instances.places(), {"of-a": {"name": "a", "home": self.a, "up": None}})   # (no router told)

    def test_agentapis_session_says_another_instances_terminal_is_open(self):
        """AgentAPI's `session` and `sessions`, asked of B, of A's agent whose terminal is open there (its row's
        "terminal"): open -- the platform sizes it at the page's size, and Chat's Terminal view shows and types into
        it; B's own agent with the same row, which B's runtime runs nothing of: not open."""
        from types import SimpleNamespace
        from lighthouse.agents.knowledge.part import KNOWN
        from lighthouse.agents.model.agent import Listed, NOTHING_RUNNING
        from lighthouse.agents.service.handlers.agents import AgentsCalls
        self.at(self.a)
        agents.add(agent("of-a", RunPhase.TERMINAL))
        self.at(self.b)
        agents.add(agent("of-b", RunPhase.TERMINAL))

        class Registry:                                  # B's runtime: it runs nothing
            def listed(self, sid):
                return Listed(agents.get(sid), NOTHING_RUNNING)

            def list(self):
                return [self.listed("of-b"), self.listed("of-a")]
        calls = AgentsCalls()
        calls.parts = SimpleNamespace(knowledge=KNOWN, sessions=Registry())
        self.assertTrue(calls.session("of-a")["terminal"])
        self.assertFalse(calls.session("of-b")["terminal"])
        self.assertEqual({s["session_id"]: s["terminal"] for s in calls.sessions()}, {"of-a": True, "of-b": False})

    def test_up_as_the_router_says_it(self):
        ia = self.at(self.a)
        agents.add(agent("of-a"))
        ib = self.at(self.b)
        said = {ia: False, ib: True}
        instances.told_by(lambda: (said, True))
        self.assertIs(instances.places()["of-a"]["up"], False)
        said[ia] = True                                     # kept UP_KEPT s between reads (the home's reads)
        self.assertIs(instances.places()["of-a"]["up"], False)
        instances.told_by(lambda: (said, True))
        self.assertIs(instances.places()["of-a"]["up"], True)
        instances.told_by(lambda: None)                     # the router did not answer: not known, never down
        self.assertIsNone(instances.places()["of-a"]["up"])
        instances.told_by(lambda: {}.__getitem__("nothing"))   # the link failed: the same
        self.assertIsNone(instances.places()["of-a"]["up"])

    def test_one_the_router_never_saw_is_down_once_it_has_run_past_its_grace(self):
        self.at(self.a)
        agents.add(agent("of-a"))
        ib = self.at(self.b)
        instances.told_by(lambda: ({ib: True}, False))      # a router just started: A may be joining again
        self.assertIsNone(instances.places()["of-a"]["up"])
        instances.told_by(lambda: ({ib: True}, True))       # past its grace: A is not running
        self.assertIs(instances.places()["of-a"]["up"], False)

    def test_a_whole_home_and_an_instance_alone_have_none(self):
        self.at(self.a)
        agents.add(agent("of-a"))
        self.assertEqual(instances.places(), {})                     # only its own
        whole = os.path.join(self.tmp.name, "w")
        os.makedirs(whole)
        homes.point_at(whole)
        agents.own_instance = None
        agents.add(agent("w-1"))
        self.assertEqual(agents.others(), {})                        # (none registered yet)
        instances.register(whole)
        self.assertEqual(instances.places(), {})


class ListedTest(unittest.TestCase):
    """(I3) The home's read (knowledge's home.py `with_instances`, records.py `wire`): another instance's agent said so,
    and not running where its instance is down; one of this instance's -- a whole home's always -- as before."""

    def entry(self, channel, status="running"):
        from lighthouse.agents.knowledge.agents.home_reads import AgentRead
        from lighthouse.agents.knowledge.agents.records import Entry
        e = Entry(read=AgentRead(channel=channel, harness="claude", cwd="/w"))
        e.status, e.running, e.turn_over, e.stated = status, status == "running", status != "running", True
        e.asking = {"question": "?"} if status == "asking" else None
        e.background = [{"task": "t"}]
        return e

    def test_another_instances_agent_said_so_and_not_running_when_its_instance_is_down(self):
        from lighthouse.agents.knowledge.agents.home import with_instances
        from lighthouse.agents.knowledge.agents.records import wire
        mine, up, down = self.entry("mine"), self.entry("up"), self.entry("down", "asking")
        before = wire(mine)
        with_instances([{"agents": [mine, up, down]}], {
            "up": {"name": "b", "home": "/h/b", "up": True},
            "down": {"name": "b", "home": "/h/b", "up": False}})
        self.assertEqual(wire(mine), before)                         # its own: as before, no `instance`
        self.assertNotIn("instance", wire(mine))
        self.assertEqual(wire(up)["instance"], {"name": "b", "home": "/h/b", "up": True})
        self.assertEqual((up.status, up.running), ("running", True))  # up: its state as its instance wrote it
        got = wire(down)
        self.assertEqual(got["instance"]["up"], False)
        self.assertEqual((got["status"], got["running"], got["asking"], got["background"], got["turn_over"]),
                         ("idle", False, None, [], True))

    def test_another_instances_agent_is_not_closed_by_this_machines_processes(self):
        """Its harness's process runs on that instance's machine: its pid, none here (or another process's), is not
        read as its process gone -- that made it CLOSED, and each turn it ran "Interrupted" in Chat. One of this
        instance's whose process is gone is closed as before."""
        from unittest import mock
        from lighthouse.agents.knowledge.agents.home_reads import AgentRead, Process
        from lighthouse.agents.knowledge.agents.records import Entry
        from lighthouse.agents.knowledge.state import follow, status

        def entry(channel):
            e = Entry(read=AgentRead(channel=channel, harness="claude", cwd="/w"))
            e.read.took(Process(pid=424242, alive=False, called=True, since=1.0))
            return e
        here, there = entry("here"), entry("there")
        with mock.patch.object(follow, "states", return_value={}), \
                mock.patch.object(status.paths, "merged", return_value=True):
            status.with_states([{"name": "g", "agents": [here, there]}], 100.0, elsewhere={"there"})
        self.assertEqual(here.state["code"], "closed")
        self.assertNotEqual(there.state["code"], "closed")
        self.assertIsNone(there.stopped)

    def test_another_instances_terminal_read_from_its_row(self):
        """This runtime holds nothing of another instance's agent, so its session said no terminal was open while one
        ran there: Chat's Terminal view stayed under "Opening the terminal…", dropped what was typed and never sized
        it. Its terminal is open while its row says so and its instance is not known to be down; one of this
        instance's, as its runtime has it."""
        from lighthouse.agents.knowledge.agents.agents import session_of
        from lighthouse.agents.model.agent import Listed, NOTHING_RUNNING
        open_there = Listed(agent("t", RunPhase.TERMINAL), NOTHING_RUNNING)
        place = {"name": "b", "home": "/h/b"}
        self.assertTrue(session_of(open_there, {**place, "up": True})["terminal"])
        self.assertTrue(session_of(open_there, {**place, "up": None})["terminal"])     # (not known yet: as it says)
        self.assertFalse(session_of(open_there, {**place, "up": False})["terminal"])   # its instance down
        for phase in (RunPhase.RUNNING, RunPhase.IDLE, RunPhase.STOPPED):
            self.assertFalse(session_of(Listed(agent("t", phase), NOTHING_RUNNING), {**place, "up": True})["terminal"])
        self.assertFalse(session_of(open_there)["terminal"])        # its own: this runtime runs nothing of it

    def test_nothing_changes_with_no_places(self):
        from lighthouse.agents.knowledge.agents.home import with_instances
        from lighthouse.agents.knowledge.agents.records import wire
        e = self.entry("w")
        before = wire(e)
        with_instances([{"agents": [e]}], {})
        self.assertEqual(wire(e), before)


if __name__ == "__main__":
    unittest.main()
