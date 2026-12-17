"""A terminal's tools, as its runner knows them (runner.py's `_tools_state`, `_gated`, `kept_gate`, `take_gate`): what
is typed into a run waits for the tools that run was launched with; what is known of them is the run's own, kept for
the agent service that takes it back; and where it is not known, nothing is typed."""
import io
import os
import sys
import threading
import time
import unittest
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import _suite_home  # noqa: E402,F401

from lighthouse.agents.execution.runtime import registry, runner  # noqa: E402
from lighthouse.agents.execution.runtime.drivers import terminal  # noqa: E402
from lighthouse.agents.model.ports import Contributions, ToolServer  # noqa: E402

APPS = ToolServer("ag-apps", "http://127.0.0.1:9/mcp/0123456789abcdef?token=SECRET")
OTHER = ToolServer("fake-tools", "http://127.0.0.1:9/other")


def term(tools="waiting", gate=(APPS,), pid=4242):
    t = terminal.Terminal(pid, -1, io.StringIO(), cols=80, rows=24)
    t.harness, t.group, t.session_id = "claude", "g", "s1"
    t.tools, t.gate = tools, list(gate) if tools == "waiting" else None
    t.run = "run-1"
    t.since = time.time() - 100                                 # (started a while ago: what lists after is not ahead)
    return t


class Bed:
    """A runner's own methods on the terminal `t`; the application's `listed` and what it gives an agent now stood in
    for (`listings`: server name -> when it last listed; `now`: the servers given now, or an exception)."""

    def __init__(self, t, listings=None, now=()):
        self.t, self.listings, self.now, self.not_given, self.changed = t, dict(listings or {}), now, [], 0
        r = self.r = runner.Runner.__new__(runner.Runner)
        r.terminal, r.lock, r.closing, r.sent, r.later, r.unsent = t, threading.RLock(), False, [], [], []
        self.row = SimpleNamespace(harness="claude", group="g", id="s1", session=lambda: "s1")
        r.row = lambda: self.row
        r._not_given = lambda texts, why, log=None: self.not_given.append((list(texts), why))
        r._changed = lambda group: setattr(self, "changed", self.changed + 1)

        def launch(session):
            if isinstance(self.now, Exception):
                raise self.now
            return Contributions(tools=list(self.now))
        r.registry = SimpleNamespace(contributions=SimpleNamespace(
            listed=lambda s, server: self.listings.get(server.name), launch=launch))

    def state(self, upto=None):
        with mock.patch.object(runner.launch, "taken_tools", lambda given, row: list(given.tools)):
            return self.r._tools_state(self.t, self.row, upto)

    def gated(self, at=True):
        with mock.patch.object(runner.launch, "taken_tools", lambda given, row: list(given.tools)):
            return self.r._gated(self.t, self.row, at, "its first message")


class KeptTest(unittest.TestCase):
    def test_what_is_kept_is_the_run_s_own_and_carries_no_address_or_token(self):
        t = term(gate=(APPS, OTHER))
        t.gate_wait, t.waiting = t.since + 3, "waiting for its tools: Lighthouse's tools, fake-tools"
        kept = runner.kept_gate(t)
        for word in ("SECRET", "127.0.0.1", "http", "mcp/", "4242"):
            self.assertNotIn(word, repr(kept))
        self.assertEqual((kept["run"], kept["tools"], [s["name"] for s in kept["servers"]]),
                         ("run-1", "waiting", ["ag-apps", "fake-tools"]))
        back = term("none")
        runner.take_gate(back, kept)
        self.assertEqual((back.tools, [(s.name, s.url) for s in back.gate], back.gate_wait, back.waiting),
                         ("waiting", [("ag-apps", ""), ("fake-tools", "")], t.gate_wait, t.waiting))
        self.assertEqual(runner.kept_gate(back), kept)           # (taken back again before any is found: the same)

    def test_each_state_comes_back_as_itself(self):
        for state in ("none", "local", "listed"):
            t = term(state)
            back = term("waiting")
            runner.take_gate(back, runner.kept_gate(t))
            self.assertEqual((back.tools, back.gate, back.gate_wait), (state, None, None))

    def test_the_same_process_id_is_not_the_same_run(self):
        t = term()
        kept = runner.kept_gate(t)
        other = term("none", pid=4242)                           # the same pid, and started at the same moment
        other.since, other.run = t.since, "run-2"
        runner.take_gate(other, kept)
        self.assertEqual((other.tools, other.gate), ("unknown", None))
        for run in ("", None):                                   # a run with no id of its own, or none kept: neither
            unnamed = term("none")
            unnamed.run = run or ""
            runner.take_gate(unnamed, dict(kept, run=run))
            self.assertEqual(unnamed.tools, "unknown", run)

    def test_none_kept_or_any_part_of_it_not_understood_is_not_known(self):
        t = term(gate=(APPS, OTHER))
        t.gate_wait = t.since + 3
        good = runner.kept_gate(t)
        ok = good["servers"]
        for kept in (None, {}, "x", dict(good, run="run-9"), dict(good, tools="ready"), dict(good, tools=None),
                     dict(good, servers=[]), dict(good, servers=None), dict(good, servers="ag-apps"),
                     dict(good, servers=[ok[0], {"name": "fake-tools"}]),            # one good, one without its id
                     dict(good, servers=[ok[0], "fake-tools"]), dict(good, servers=[ok[0], {"id": ok[1]["id"]}]),
                     dict(good, servers=[ok[0], {"name": "fake-tools", "id": "http://127.0.0.1:9/other"}]),
                     dict(good, servers=[ok[0], {"name": "", "id": ok[1]["id"]}]), dict(good, servers=[ok[0], None]),
                     dict(good, wait="soon"), dict(good, wait=True), dict(good, wait=-1), dict(good, waiting=7),
                     dict(good, tools="listed"), dict(good, tools="none"),           # servers still waited for: not so
                     dict(good, tools="listed", servers=[]), dict(good, tools="local", servers=[], waiting="x")):
            back = term("none")
            back.gate_wait, back.waiting = 5.0, "x"
            runner.take_gate(back, kept)
            self.assertEqual((back.tools, back.gate, back.gate_ids, back.gate_wait, back.waiting),
                             ("unknown", None, None, None, None), kept)

    def test_a_wait_that_could_not_have_begun_is_not_taken(self):
        t = term()
        t.gate_wait = time.time() - 20
        good = runner.kept_gate(t)
        for wait in (float("inf"), float("-inf"), float("nan"), time.time() + 3600, 1e300, 0, -5):
            back = term("none")
            runner.take_gate(back, dict(good, wait=wait))
            self.assertEqual((back.tools, back.gate_wait), ("unknown", None), wait)
        back = term("none")
        runner.take_gate(back, dict(good, wait=time.time() - 3600))     # long over: taken, and ends at the next look
        self.assertEqual(back.tools, "waiting")
        b = Bed(back, now=[APPS])
        back.first = "hi"
        with mock.patch.object(runner, "TOOLS_TAKEN", 0.0):
            self.assertIsNone(b.gated())
        self.assertEqual([texts for texts, _ in b.not_given], [["hi"]])

    def test_a_run_not_known_comes_back_not_known_with_no_wait(self):
        t = term("unknown")
        kept = runner.kept_gate(t)
        self.assertEqual((kept["tools"], kept["wait"], kept["servers"]), ("unknown", None, []))
        back = term("none")
        runner.take_gate(back, kept)
        self.assertEqual((back.tools, back.gate, back.gate_wait, back.waiting), ("unknown", None, None, None))
        runner.take_gate(back, dict(kept, wait=time.time() - 5))        # (a wait on one not known: not understood)
        self.assertEqual((back.tools, back.gate_wait), ("unknown", None))


class StateTest(unittest.TestCase):
    def setUp(self):
        p = mock.patch.object(runner, "TOOLS_TAKEN", 0.0)
        p.start()
        self.addCleanup(p.stop)

    def test_a_run_given_none_or_started_without_its_server_is_ready_and_asks_nothing(self):
        for state in ("none", "local", "listed"):
            b = Bed(term(state), now=RuntimeError("not asked"))
            b.r.registry.contributions.listed = mock.Mock(side_effect=AssertionError("not asked"))
            self.assertEqual(b.state(), ("ready", []))

    def test_it_waits_for_every_server_it_was_launched_with_listed_since_its_start(self):
        t = term(gate=(APPS, OTHER))
        b = Bed(t, {"ag-apps": t.since - 5})                    # (listed to the run before: not this one)
        self.assertEqual(b.state(), ("waiting", [APPS, OTHER]))
        b.listings["ag-apps"] = t.since + 0.1                   # one of the two
        self.assertEqual(b.state(), ("waiting", [OTHER]))
        self.assertEqual(t.tools, "waiting")
        b.listings["fake-tools"] = t.since + 0.2
        self.assertEqual(b.state(), ("ready", []))
        self.assertEqual((t.tools, t.gate), ("listed", None))   # and stays so: asked no more
        b.listings.clear()
        self.assertEqual(b.state(), ("ready", []))

    def test_what_an_agent_is_given_now_is_not_what_this_run_waits_for(self):
        t = term(gate=(APPS,))
        b = Bed(t, {"fake-tools": t.since + 0.1}, now=[OTHER])  # (its contributions changed since it was launched)
        self.assertEqual(b.state(), ("waiting", [APPS]))
        b.now = RuntimeError("the application is away")
        self.assertEqual(b.state(), ("waiting", [APPS]))
        b.now = []
        self.assertEqual(b.state(), ("waiting", [APPS]))

    def test_not_known_stays_not_known_whatever_is_given_or_listed_now(self):
        t = term("unknown")
        for now, listings in ((RuntimeError("away"), {}), ([], {}), ([APPS], {}), ([APPS], {"ag-apps": t.since - 1}),
                              ([APPS], {"ag-apps": t.since + 1}),          # all of today's listed by this run: still
                              ([APPS, OTHER], {"ag-apps": t.since + 1, "fake-tools": t.since + 1})):
            b = Bed(t, listings, now)
            b.r.registry.contributions.launch = mock.Mock(side_effect=AssertionError("today's set is not asked"))
            self.assertEqual(b.state(), ("unknown", []), (now, listings))
            self.assertEqual(t.tools, "unknown")

    def test_launched_with_two_one_listed_the_other_withdrawn_since_it_still_waits_for_both(self):
        old = term(gate=(APPS, OTHER))
        t = term("none")
        runner.take_gate(t, runner.kept_gate(old))               # taken back: by name and id, no address
        b = Bed(t, {"ag-apps": t.since + 1}, now=[APPS])         # today an agent is given A alone, and A has listed
        self.assertEqual(b.state(), ("waiting", [ToolServer("fake-tools", "")]))
        self.assertEqual((t.tools, [s.url for s in t.gate]), ("waiting", [APPS.url, ""]))    # A's address found by id
        b.now = RuntimeError("the application is away")          # (found once: kept for the run)
        self.assertEqual(b.state(), ("waiting", [ToolServer("fake-tools", "")]))
        b.now = [APPS, ToolServer("fake-tools", "http://127.0.0.1:9/another")]   # the name again, another address:
        b.listings["fake-tools"] = t.since + 2                                    # not the one it was launched with
        self.assertEqual(b.state()[0], "waiting")
        b.now = [APPS, OTHER]                                    # the very one back, and listed: ready
        self.assertEqual(b.state(), ("ready", []))

    def test_a_lookup_that_fails_is_not_a_listing(self):
        t = term()
        b = Bed(t)
        b.r.registry.contributions.listed = mock.Mock(side_effect=OSError("away"))
        self.assertEqual(b.state(), ("waiting", [APPS]))


class GatedTest(unittest.TestCase):
    def setUp(self):
        for name, value in (("TOOLS_TAKEN", 0.0), ("TOOLS_WAIT", 10.0), ("TOOLS_GIVE_UP", 60.0)):
            p = mock.patch.object(runner, name, value)
            p.start()
            self.addCleanup(p.stop)

    def held(self, tools="waiting"):
        t = term(tools)
        t.first, t.held, t.draining = "hi", ["second"], True
        return t

    def test_its_wait_begins_with_its_composer_ready_and_ends_whatever_has_the_keys_then(self):
        t = self.held()
        b = Bed(t)
        self.assertIs(b.gated(at=False), False)
        self.assertIsNone(t.gate_wait)                          # (not at its box yet: its clock not started)
        self.assertIs(b.gated(at=True), False)
        began = t.gate_wait
        self.assertIsNotNone(began)
        with mock.patch.object(runner.time, "time", lambda: began + 11):
            self.assertIs(b.gated(at=False), False)             # a dialog over its box now: still said, at 10 s
        self.assertEqual(t.waiting, "waiting for its tools: Lighthouse's tools")
        self.assertEqual((b.changed, t.gate_wait), (1, began))
        with mock.patch.object(runner.time, "time", lambda: began + 61):
            self.assertIsNone(b.gated(at=False))                # its box without the keys: its wait ends all the same
        self.assertEqual([texts for texts, _why in b.not_given], [["hi", "second"]])
        why = b.not_given[0][1]
        self.assertIn("its tools (Lighthouse's tools) were not listed after 60s of waiting for them", why)
        self.assertIn("one sent again waits for them too", why)
        self.assertNotIn("SECRET", why)
        self.assertEqual((t.first, t.held, t.draining, t.waiting, t.gate_wait), (None, [], False, None, None))
        self.assertEqual(t.tools, "waiting")                    # the run still waits: the next one sent too

    def test_tools_listed_after_its_wait_ended_do_not_win_and_those_listed_within_it_do(self):
        t = self.held()
        b = Bed(t)
        b.gated(at=True)
        began = t.gate_wait
        b.listings["ag-apps"] = began + 61                      # listed a second too late, seen later still
        with mock.patch.object(runner.time, "time", lambda: began + 62):
            self.assertIsNone(b.gated(at=True))
        self.assertEqual(len(b.not_given), 1)
        self.assertEqual(t.tools, "waiting")
        with mock.patch.object(runner.time, "time", lambda: began + 63):   # the next one sent: they are there now
            self.assertIs(b.gated(at=True), True)
        t = self.held()
        b = Bed(t)
        b.gated(at=True)
        began = t.gate_wait
        b.listings["ag-apps"] = began + 59                      # in time, though looked at after
        with mock.patch.object(runner.time, "time", lambda: began + 62):
            self.assertIs(b.gated(at=True), True)
        self.assertEqual(b.not_given, [])

    def test_taken_back_it_keeps_the_wait_it_had(self):
        old = self.held()
        b = Bed(old)
        b.gated(at=True)
        began = old.gate_wait
        new = self.held("none")
        runner.take_gate(new, runner.kept_gate(old))
        b = Bed(new, now=[OTHER])                               # (what an agent is given now: not what it waits for)
        with mock.patch.object(runner.time, "time", lambda: began + 30):
            self.assertIs(b.gated(at=False), False)             # redrawn, not at its box yet: its clock runs on
            self.assertEqual(new.gate_wait, began)
        with mock.patch.object(runner.time, "time", lambda: began + 61):
            self.assertIsNone(b.gated(at=False))
        self.assertIn("Lighthouse's tools", b.not_given[0][1])

    def test_not_known_is_told_not_sent_at_once_in_order_and_so_is_every_send_after(self):
        for at in (True, False):                                 # (whatever has the keys: nothing is typed either way)
            t = self.held("unknown")
            b = Bed(t, {"ag-apps": t.since + 1}, now=[APPS])     # today's set, listed by this run: not asked
            self.assertIsNone(b.gated(at=at))
            self.assertEqual([texts for texts, _ in b.not_given], [["hi", "second"]])
            why = b.not_given[0][1]
            self.assertEqual(why, runner.UNKNOWN_TOOLS)
            self.assertIn("close the agent (Close session, at the top of its pane), open it again from Closed in the "
                          "list, then send the message again", why)                 # (what to do, exactly)
            self.assertIn("Sending again without reopening will not go through", why)
            self.assertEqual((t.first, t.held, t.draining, t.gate_wait, t.waiting, t.tools),
                             (None, [], False, None, None, "unknown"))
            t.held = ["third"]                                   # sent after: the same, at once
            self.assertIsNone(b.gated(at=at))
            self.assertEqual([texts for texts, _ in b.not_given], [["hi", "second"], ["third"]])
            self.assertEqual(t.exited, None)                     # its terminal left as it is

    def test_not_known_taken_back_again_is_still_told_at_once(self):
        t = self.held("unknown")
        for _ in range(3):
            again = self.held("none")
            runner.take_gate(again, runner.kept_gate(t))
            b = Bed(again)
            self.assertIsNone(b.gated(at=False))
            self.assertEqual(b.not_given, [(["hi", "second"], runner.UNKNOWN_TOOLS)])
            t = again
        unlabelled = self.held("none")                           # a terminal from before runs had ids
        unlabelled.run = ""
        runner.take_gate(unlabelled, None)
        b = Bed(unlabelled)
        self.assertIsNone(b.gated(at=True))
        self.assertEqual(b.not_given, [(["hi", "second"], runner.UNKNOWN_TOOLS)])

    def test_what_was_told_not_sent_is_not_typed_when_its_tools_come_after_a_handoff(self):
        t = self.held()
        b = Bed(t)
        b.gated(at=True)
        began = t.gate_wait
        with mock.patch.object(runner.time, "time", lambda: began + 61):
            self.assertIsNone(b.gated(at=True))
        kept = runner.kept_gate(t)
        self.assertEqual((kept["tools"], kept["wait"], t.first, t.held), ("waiting", None, None, []))
        back = term("none")                                      # taken back with nothing held
        runner.take_gate(back, kept)
        b2 = Bed(back, {"ag-apps": began + 70}, now=[APPS])
        with mock.patch.object(runner.time, "time", lambda: began + 80):
            self.assertIs(b2.gated(at=True), True)               # its tools there now: for what is sent next
        self.assertEqual((back.first, back.held, b2.not_given), (None, [], []))    # nothing of before comes back

    def test_ready_clears_what_chat_was_told_it_waits_for(self):
        t = self.held()
        b = Bed(t)
        b.gated(at=True)
        began = t.gate_wait
        with mock.patch.object(runner.time, "time", lambda: began + 11):
            b.gated(at=True)
        self.assertTrue(t.waiting)
        b.listings["ag-apps"] = began + 12
        with mock.patch.object(runner.time, "time", lambda: began + 13):
            self.assertIs(b.gated(at=True), True)
        self.assertEqual((t.waiting, t.gate_wait, b.changed), (None, None, 2))


class TypingTest(unittest.TestCase):
    """`_first_message` and `_type_held` on a terminal whose box is stood in for: what is pasted, and when."""

    def setUp(self):
        for obj, name, value in ((runner, "TOOLS_TAKEN", 0.0), (runner, "TOOLS_WAIT", 0.2), (runner, "TOOLS_GIVE_UP", 0.6),
                                 (runner, "BOX_POLL", 0.02)):
            p = mock.patch.object(obj, name, value)
            p.start()
            self.addCleanup(p.stop)

    def run_first(self, t, b, at):
        pasted = []
        t.paste = lambda text, clear=False: pasted.append(text)
        b.r._at_started_box = lambda t, s, noted, what: (at[0], False)
        b.r._given = lambda text: None
        with mock.patch.object(runner.launch, "taken_tools", lambda given, row: list(given.tools)):
            thread = threading.Thread(target=b.r._first_message, args=(t, "hi"), daemon=True)
            thread.start()
            yield pasted
            t.exited = 0
            thread.join(timeout=5)

    def test_a_composer_that_lost_the_keys_is_never_typed_into_and_the_wait_still_ends(self):
        t = term()
        t.first, t.held, t.draining = "hi", ["second"], True
        b = Bed(t)
        at = [True]
        steps = self.run_first(t, b, at)
        pasted = next(steps)
        time.sleep(0.1)
        at[0] = False                                           # a dialog over its box, from here on
        b.listings["ag-apps"] = time.time()                     # its tools listed: still nothing typed into a dialog
        time.sleep(0.3)
        self.assertEqual((pasted, b.not_given), ([], []))
        at[0] = True                                            # its box again: typed, each once, in order
        deadline = time.time() + 3
        while len(pasted) < 2 and time.time() < deadline:
            time.sleep(0.02)
        self.assertEqual(pasted, ["hi", "second"])
        list(steps)

    def test_never_listed_with_a_dialog_up_at_the_end_nothing_typed_both_told_not_sent(self):
        t = term()
        t.first, t.held, t.draining = "hi", ["second"], True
        b = Bed(t)
        at = [True]
        steps = self.run_first(t, b, at)
        pasted = next(steps)
        time.sleep(0.1)
        at[0] = False
        deadline = time.time() + 3
        while not b.not_given and time.time() < deadline:
            time.sleep(0.02)
        self.assertEqual((pasted, [texts for texts, _ in b.not_given]), ([], [["hi", "second"]]))
        b.listings["ag-apps"] = time.time()                     # listed late: nothing it gave up on comes back
        at[0] = True
        time.sleep(0.3)
        self.assertEqual(pasted, [])
        list(steps)


class ShownTest(unittest.TestCase):
    """What the registry says of it (`_listed`): AgentNow's `waiting_for` and `native_only`."""

    def shown(self, t):
        r = SimpleNamespace(agent=None, terminal=t, answered=None, sent=[], later=[], unsent=[])
        now = registry.Sessions._listed(SimpleNamespace(), r).now
        return now.waiting_for, now.native_only

    def test_what_it_waits_for_only_while_something_is_held_and_its_terminal_lives(self):
        t = term()
        t.waiting = "waiting for its tools: Lighthouse's tools"
        self.assertEqual(self.shown(t), (None, False))           # nothing held (delivered, taken back, timed out)
        t.first = "hi"
        self.assertEqual(self.shown(t), (t.waiting, False))
        t.first, t.held = None, ["later"]
        self.assertEqual(self.shown(t), (t.waiting, False))
        t.exited = 0                                             # closed, or about to be replaced
        self.assertEqual(self.shown(t), (None, False))
        self.assertEqual(self.shown(None), (None, False))

    def test_a_run_started_without_its_server_says_so_until_another_run_has_it(self):
        t = term("local")
        self.assertEqual(self.shown(t), (None, True))
        for state in ("none", "waiting", "listed", "unknown"):   # a new launch, equipped or not: gone
            self.assertEqual(self.shown(term(state)), (None, False))
        t.exited = 0
        self.assertEqual(self.shown(t), (None, False))

    def test_names_as_chat_says_them(self):
        self.assertEqual(runner.tools_named([APPS, OTHER, APPS]), "Lighthouse's tools, fake-tools")
        self.assertEqual(runner.tools_named([]), "its tools")


if __name__ == "__main__":
    unittest.main()
