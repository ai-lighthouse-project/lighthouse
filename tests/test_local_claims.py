"""This machine's own claims store (galaxia/agents/execution/runtime/local_claims.py), not in use by default: made
once and bound to its instance and copy, never taken for empty when missing, replaced or another's; one decision at a
time whoever asks; a holder that may still run never taken for gone; the mirror's order; and the callers' refusals
(the launcher, a model call's hook, the runtime's hold and holder) where it cannot decide. Deterministic: who runs
is said by the test."""

import asyncio
import json
import os
import shutil
import signal
import sqlite3
import sys
import tempfile
import threading
import unittest
import unittest.mock

TESTS = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(TESTS))
sys.path.insert(0, TESTS)

import _suite_home  # noqa: E402,F401 - the suite's home, never the user's, before anything reads one
from galaxia.agents.execution.runtime import claims, local_claims as lc  # noqa: E402

A, B, C = ({"pid": n, "started": f"boot:{n}"} for n in (101, 202, 303))


class Processes:
    """Which processes run, as the test says; what was signalled."""

    def __init__(self, *running):
        self.running = {(p["pid"], p["started"]) for p in running}
        self.unknown = set()
        self.signalled = []
        self.dies_on_signal = True
        self.signal_fails = False

    def alive(self, pid, started):
        if (pid, started) in self.unknown:
            return None
        return (pid, started) in self.running

    def kill(self, pid, sig):
        self.signalled.append((pid, sig))
        if self.signal_fails:
            raise PermissionError("not permitted")
        if self.dies_on_signal:
            self.running = {p for p in self.running if p[0] != pid}


class Base(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.mkdtemp(prefix="gx-lc-")
        self.addCleanup(shutil.rmtree, self.home, True)
        self.bound = unittest.mock.patch.object(lc, "_binding", return_value=("inst-1", "gen-1"))
        self.bound.start()
        self.addCleanup(self.bound.stop)
        self.ps = Processes(A, B, C)

    def cut_over(self, *sessions):
        lc.establish(self.home, "inst-1", "gen-1", enabled=True)
        for s in sessions:
            lc.convert(self.home, s)

    def claim(self, session, process, **more):
        return lc.claim(self.home, session, process, "test", alive=self.ps.alive, kill=self.ps.kill,
                        sleep=lambda _s: None, **more)


class BindingTest(Base):
    def test_no_cutover_decides_nothing_and_the_server_table_goes_on(self):
        self.assertFalse(lc.decides(self.home, "s1"))                       # no marker at all
        lc.establish(self.home, "inst-1", "gen-1")                          # made, not enabled: still nothing
        self.assertFalse(lc.decides(self.home, "s1"))
        self.assertEqual(lc.pending(self.home), [])
        with self.assertRaises(lc.Unavailable):
            self.claim("s1", A)

    def test_a_store_is_made_once_and_never_over_another(self):
        lc.establish(self.home, "inst-1", "gen-1", enabled=True)
        with self.assertRaises(FileExistsError):
            lc.establish(self.home, "inst-1", "gen-1", enabled=True)
        os.unlink(lc.folder(self.home) / lc.MARKER)                         # (either file there refuses)
        with self.assertRaises(FileExistsError):
            lc.establish(self.home, "inst-1", "gen-1", enabled=True)

    def test_a_missing_replaced_or_foreign_store_is_never_an_empty_one(self):
        self.cut_over("s1")
        self.assertTrue(self.claim("s1", A)["claimed"])
        db = lc.folder(self.home) / lc.DB
        kept = db.read_bytes()
        os.unlink(db)                                                       # lost
        for ask in (lambda: lc.decides(self.home, "s1"), lambda: self.claim("s1", B),
                    lambda: lc.holder(self.home, "s1"), lambda: lc.hold(self.home, "s1", A, True)):
            with self.assertRaises(lc.Unavailable):
                ask()
        other = tempfile.mkdtemp(prefix="gx-lc-other-")                     # made anew: another store's id
        self.addCleanup(shutil.rmtree, other, True)
        lc.establish(other, "inst-1", "gen-1", enabled=True)
        shutil.copyfile(lc.folder(other) / lc.DB, db)
        with self.assertRaisesRegex(lc.Unavailable, "not the one its marker names"):
            self.claim("s1", B)
        db.write_bytes(kept)                                                # its own again: the claim was kept
        self.assertEqual(self.claim("s1", B), {"claimed": False, "holder": unittest.mock.ANY})
        for now in (("inst-2", "gen-1"), ("inst-1", "gen-2")):              # another instance; another copy
            with unittest.mock.patch.object(lc, "_binding", return_value=now):
                with self.assertRaisesRegex(lc.Unavailable, "another instance or another copy"):
                    self.claim("s1", B)
        with unittest.mock.patch.object(lc, "_binding", side_effect=lc.Unavailable("no confirmed instance")):
            with self.assertRaises(lc.Unavailable):
                lc.decides(self.home, "s1")
        (lc.folder(self.home) / lc.MARKER).write_text("{not json")
        with self.assertRaises(lc.Unavailable):
            lc.decides(self.home, "s1")

    def test_on_a_cut_over_home_a_session_not_handed_over_cannot_be_opened(self):
        self.cut_over("s1")
        self.assertTrue(lc.decides(self.home, "s1"))
        with self.assertRaisesRegex(lc.Unavailable, "has not been handed"):
            lc.decides(self.home, "legacy")
        with self.assertRaises(lc.Unavailable):
            self.claim("legacy", A)


class DecisionTest(Base):
    def test_one_running_process_a_session_in_either_order(self):
        for first, second in ((A, B), (B, A)):
            with self.subTest(first=first["pid"]):
                self.setUp()
                self.cut_over("s1")
                self.assertEqual(self.claim("s1", first), {"claimed": True})
                got = self.claim("s1", second)
                self.assertFalse(got["claimed"])
                self.assertEqual(got["holder"]["pid"], first["pid"])
                self.assertEqual(lc.holder(self.home, "s1", alive=self.ps.alive)["pid"], first["pid"])
                self.assertEqual(self.claim("s1", first), {"claimed": True})    # its own again: no change
                self.assertEqual(self.ps.signalled, [])

    def test_two_claims_at_once_one_wins(self):
        self.cut_over("s1")
        for _round in range(5):
            start = threading.Barrier(8)
            got = []

            def ask(n):
                start.wait()
                got.append(self.claim("s1", {"pid": 1000 + n, "started": f"boot:{_round}:{n}"})["claimed"])

            self.ps.running |= {(1000 + n, f"boot:{_round}:{n}") for n in range(8)}
            threads = [threading.Thread(target=ask, args=(n,)) for n in range(8)]
            for t in threads:
                t.start()
            for t in threads:
                t.join(20)
            self.assertEqual(sorted(got), [False] * 7 + [True])
            self.ps.running = {p for p in self.ps.running if p[0] < 1000}       # (that round's all ended)

    def test_a_holder_that_ended_or_whose_pid_is_another_process_now_is_gone(self):
        self.cut_over("s1")
        self.claim("s1", A)
        self.ps.running.discard((A["pid"], A["started"]))                   # ended
        self.assertIsNone(lc.holder(self.home, "s1", alive=self.ps.alive))
        self.assertEqual(self.claim("s1", B), {"claimed": True})
        self.ps.running.discard((B["pid"], B["started"]))
        self.ps.running.add((B["pid"], "another-boot:7"))                   # the pid again, another start: not it
        self.assertEqual(self.claim("s1", C), {"claimed": True})
        self.assertEqual(self.ps.signalled, [])                             # never signalled: not the claimer

    def test_a_holder_whose_running_cannot_be_told_holds(self):
        self.cut_over("s1")
        self.claim("s1", A)
        lc.hold(self.home, "s1", A, True)                                   # even one that yields
        self.ps.unknown.add((A["pid"], A["started"]))
        self.assertFalse(self.claim("s1", B)["claimed"])
        self.assertEqual(self.ps.signalled, [])
        self.assertEqual(lc.holder(self.home, "s1", alive=self.ps.alive)["known"], False)

    def test_a_yielding_holder_is_taken_only_once_it_is_gone(self):
        self.cut_over("s1")
        self.claim("s1", A)
        self.assertTrue(lc.hold(self.home, "s1", A, True))
        got = self.claim("s1", B)
        self.assertTrue(got["claimed"])
        self.assertEqual(got["took_over"]["pid"], A["pid"])
        self.assertEqual(self.ps.signalled, [(A["pid"], signal.SIGTERM)])
        self.assertFalse(lc.hold(self.home, "s1", A, False))                # the one stopped no longer has it
        # one that does not end in time: refused, nothing changed
        self.assertTrue(lc.hold(self.home, "s1", B, True))
        self.ps.dies_on_signal = False
        got = self.claim("s1", C, wait=0.05)
        self.assertEqual((got["claimed"], got["holder"]["pid"]), (False, B["pid"]))
        self.assertEqual(lc.holder(self.home, "s1", alive=self.ps.alive)["pid"], B["pid"])
        # a signal that fails: refused, nothing changed
        self.ps.signal_fails = True
        self.assertFalse(self.claim("s1", C, wait=0.05)["claimed"])
        self.assertEqual(lc.holder(self.home, "s1", alive=self.ps.alive)["pid"], B["pid"])

    def test_a_claimant_that_cannot_be_identified_is_refused(self):
        self.cut_over("s1")
        for process in (None, {}, {"pid": 5, "started": ""}, {"pid": None, "started": "b"}):
            with self.assertRaises(lc.Unavailable):
                self.claim("s1", process)
            with self.assertRaises(lc.Unavailable):
                lc.hold(self.home, "s1", process, True)

    def test_a_process_holds_one_session(self):
        self.cut_over("s1", "s2")
        self.claim("s1", A)
        self.claim("s2", A)
        self.assertIsNone(lc.holder(self.home, "s1", alive=self.ps.alive))
        self.assertEqual(lc.holder(self.home, "s2", alive=self.ps.alive)["pid"], A["pid"])

    def test_a_store_locked_past_its_wait_refuses(self):
        self.cut_over("s1")
        other = sqlite3.connect(lc.folder(self.home) / lc.DB, isolation_level=None)
        self.addCleanup(other.close)
        other.execute("BEGIN IMMEDIATE")
        with unittest.mock.patch.object(lc, "LOCK_WAIT", 0.1):
            with self.assertRaisesRegex(lc.Unavailable, "could not be locked"):
                self.claim("s1", A)


class MirrorTest(Base):
    def test_a_delayed_write_never_stands_for_a_newer_claim(self):
        self.cut_over("s1", "s2")
        self.claim("s1", A)
        first = lc.pending(self.home)
        self.assertEqual([(p["session"], p["claim"]["pid"]) for p in first], [("s1", A["pid"])])
        self.ps.running.discard((A["pid"], A["started"]))
        self.claim("s1", B)                                                 # a newer decision, before the first was told
        newer = lc.pending(self.home)
        self.assertEqual([(p["session"], p["claim"]["pid"]) for p in newer], [("s1", B["pid"])])
        self.assertGreater(newer[0]["seq"], first[0]["seq"])
        self.assertFalse(lc.mirrored(self.home, "s1", first[0]["seq"]))     # the delayed one's answer clears nothing
        self.assertEqual(len(lc.pending(self.home)), 1)
        self.assertTrue(lc.mirrored(self.home, "s1", newer[0]["seq"]))
        self.assertEqual(lc.pending(self.home), [])
        self.claim("s2", B)                                                 # s1 let go: told too, as no claim
        told = {p["session"]: p["claim"] for p in lc.pending(self.home)}
        self.assertIsNone(told["s1"])
        self.assertEqual(told["s2"]["pid"], B["pid"])


class CallersTest(Base):
    """claims.py's own calls, and those who ask them, on a home that decides its claims."""

    def setUp(self):
        super().setUp()
        real = {"alive": lc._alive, "kill": lc._sigterm}                    # (the store's own, put back after)
        for name, fn in (("_alive", self.ps.alive), ("_sigterm", self.ps.kill)):
            p = unittest.mock.patch.object(lc, name, fn)
            p.start()
            self.addCleanup(p.stop)
        for fn in (lc.claim, lc.holder):                                    # (their defaults, bound at definition)
            fn.__kwdefaults__["alive"] = self.ps.alive
        lc.claim.__kwdefaults__["kill"] = self.ps.kill
        self.addCleanup(lc.claim.__kwdefaults__.update, real)
        self.addCleanup(lc.holder.__kwdefaults__.update, {"alive": real["alive"]})

    def test_claims_py_asks_this_store_for_a_session_handed_to_it_and_no_server(self):
        self.cut_over("s1")
        with unittest.mock.patch.object(claims.db, "transaction", side_effect=AssertionError("the server's table")), \
                unittest.mock.patch.object(claims.db, "reading", side_effect=AssertionError("the server's table")):
            self.assertEqual(claims.claim("s1", A, "launcher", home=self.home), {"claimed": True})
            self.assertFalse(claims.claim("s1", B, "call", home=self.home)["claimed"])
            self.assertTrue(claims.hold("s1", A, True, home=self.home))
            self.assertEqual(claims.holder("s1", home=self.home)["pid"], A["pid"])
            with self.assertRaises(lc.Unavailable):                         # not handed over: never the old path
                claims.claim("legacy", A, "launcher", home=self.home)

    def test_the_launcher_refuses_what_cannot_be_decided(self):
        from galaxia.agents.execution.harnesses import launching
        self.cut_over("s1")
        os.unlink(lc.folder(self.home) / lc.DB)
        with unittest.mock.patch.object(launching, "claim", wraps=launching.claim), \
                unittest.mock.patch("galaxia.utils.processes.recorded.identity", return_value=A), \
                unittest.mock.patch.object(claims, "kept", return_value=True):
            with self.assertRaisesRegex(launching.LaunchError, "cannot be opened: .*missing"):
                launching.claim(self.home, "g", "s1", A["pid"])

    def test_a_model_call_is_refused_not_let_through(self):
        from galaxia.agents.execution.harnesses.claude import hook as claude_ag
        from galaxia.agents.execution.model_calls.relay import Answer
        logged = []
        hook = claude_ag.ClaudeHook(cwd="/w", context=None, log=lambda g, line: logged.append(line))
        with unittest.mock.patch.object(claude_ag, "_claimed", side_effect=lc.Unavailable("the store is missing")), \
                unittest.mock.patch.object(claims, "kept", return_value=True):
            out = asyncio.run(hook.refused(None, "g", "s1", A))
        self.assertIsInstance(out, Answer)
        self.assertEqual(out.status, 400)
        self.assertIn("cannot be used now: the store is missing", out.body["error"]["message"])
        with unittest.mock.patch.object(claude_ag, "_claimed", side_effect=sqlite3.OperationalError("locked")), \
                unittest.mock.patch.object(claims, "kept", return_value=True):
            self.assertIsNone(asyncio.run(hook.refused(None, "g", "s1", A)))    # the server's table: as before

    def test_the_runtime_s_hold_and_holder_never_say_free(self):
        from galaxia.agents.execution.runtime import sessions
        from galaxia.agents.execution.runtime.errors import SessionError
        with unittest.mock.patch.object(claims, "hold", side_effect=lc.Unavailable("the store is missing")), \
                unittest.mock.patch("galaxia.utils.processes.recorded.identity", return_value=A):
            with self.assertRaisesRegex(SessionError, "cannot be established on this machine: the store is missing"):
                sessions.hold("g", "s1", A["pid"], False)                       # said why: never "taken", never kept
        with unittest.mock.patch.object(claims, "holder", side_effect=lc.Unavailable("the store is missing")):
            with self.assertRaisesRegex(SessionError, "cannot be opened now: the store is missing"):
                sessions.holder("g", "s1")


    def test_the_runner_says_why_and_the_accepted_message_is_told_not_sent(self):
        """A message taken for an agent that was giving way, when whose the session is cannot be established: none of
        it is given its harness, each is told not sent with the real reason (the runner's `_not_given`: Chat's
        "not sent: <why>", kept in the session's `unsent`), and the session says the same -- never that another
        process took over."""
        from types import SimpleNamespace
        from galaxia.agents.execution.runtime import runner
        from galaxia.agents.execution.runtime.errors import SessionError
        why = "which process has the session open cannot be established on this machine: the store is missing"
        me = unittest.mock.MagicMock()
        me._hold.side_effect = SessionError(why)
        a = SimpleNamespace(queue=["first", "second"], yielding=True, unsure=False, taken=False, log=None, driver=None,
                            keys=0, write=unittest.mock.MagicMock())
        with unittest.mock.patch.object(runner.sessions, "decided_here", return_value=False):
            runner.Runner._next(me, a)
        me._not_given.assert_called_once_with(["first", "second"], why, None)
        self.assertEqual(me._set.call_args.kwargs["last_error"], why)
        self.assertEqual((a.queue, a.taken), ([], False))
        a.write.assert_not_called()                                         # nothing reached the harness

    def test_after_an_idle_hold_that_could_not_be_established_nothing_is_written_until_one_answers(self):
        """The agent's turn ends and its giving way cannot be recorded (the store unusable): it is not yielding, and
        its next message is still asked for -- refused while that stays so, taken as another's where the store says
        so, and written to the harness only after a hold that answers it has the session."""
        from types import SimpleNamespace
        from galaxia.agents.execution.runtime import runner
        from galaxia.agents.execution.runtime.errors import SessionError
        from galaxia.agents.execution.runtime.drivers import headless
        self.assertIs(headless.HeadlessAgent.__init__.__code__.co_names.__contains__("unsure"), True)
        why = "which process has the session open cannot be established on this machine: the store is missing"
        me = unittest.mock.MagicMock()
        written = []
        a = SimpleNamespace(queue=[], yielding=False, unsure=True, taken=False, log=None, keys=0, given=[],
                            driver=SimpleNamespace(message=lambda text, key: text.encode(), steers=False),
                            write=written.append, busy=False)
        # (as the reader leaves it when the idle hold raised: not yielding, unsure)
        a.queue = ["one"]
        me._hold.side_effect = SessionError(why)
        with unittest.mock.patch.object(runner.sessions, "decided_here", return_value=False), \
                unittest.mock.patch.object(runner.sessions, "holder", return_value=object()):
            runner.Runner._next(me, a)
        me._not_given.assert_called_once_with(["one"], why, None)
        self.assertEqual((written, a.unsure, a.queue), ([], True, []))
        me._hold.assert_called_once_with(a, False)
        # the store answers again, and says another took it
        me.reset_mock()
        me._hold.side_effect = None
        me._hold.return_value = False
        a.queue = ["two"]
        with unittest.mock.patch.object(runner.sessions, "decided_here", return_value=False), \
                unittest.mock.patch.object(runner.sessions, "holder", return_value=object()):
            runner.Runner._next(me, a)
        me._not_given.assert_called_once_with(["two"], "another process took over the session", None)
        self.assertEqual((written, a.taken), ([], True))
        # it cannot be told (None): still nothing written
        me.reset_mock()
        a.taken, a.unsure = False, True
        me._hold.return_value = None
        a.queue = ["three"]
        with unittest.mock.patch.object(runner.sessions, "decided_here", return_value=False), \
                unittest.mock.patch.object(runner.sessions, "holder", return_value=object()):
            runner.Runner._next(me, a)
        self.assertEqual(me._not_given.call_args.args[0], ["three"])
        self.assertEqual((written, a.unsure), ([], True))
        # recovered: it has the session -- the message is written, once
        me.reset_mock()
        me._hold.return_value = True
        a.queue = ["four"]
        with unittest.mock.patch.object(runner.sessions, "decided_here", return_value=False), \
                unittest.mock.patch.object(runner.sessions, "holder", return_value=object()):
            runner.Runner._next(me, a)
        me._not_given.assert_not_called()
        self.assertEqual((written, a.unsure, a.yielding), ([b"four"], False, False))

    def test_on_a_home_that_keeps_its_claims_every_message_asks_first_even_of_an_agent_that_never_claimed(self):
        """The cutover's regression: an idle agent started before the home kept its own claims never claimed, so it
        is neither yielding nor unsure -- and its next message was simply written. On a home that decides, each
        message is written only after a hold that answers this process has the session; whatever else is answered,
        or not answered, it is told not sent, with what is the case."""
        from types import SimpleNamespace
        from galaxia.agents.execution.runtime import runner
        from galaxia.agents.execution.runtime.errors import SessionError
        written = []

        def agent():
            return SimpleNamespace(queue=["m"], yielding=False, unsure=False, taken=False, log=None, keys=0, given=[],
                                   driver=SimpleNamespace(message=lambda text, key: text.encode(), steers=False),
                                   write=written.append, busy=False)

        def run(a, decided, hold, holder=None):
            me = unittest.mock.MagicMock()
            if isinstance(hold, Exception):
                me._hold.side_effect = hold
            else:
                me._hold.return_value = hold
            decide = {"side_effect": decided} if isinstance(decided, Exception) else {"return_value": decided}
            with unittest.mock.patch.object(runner.sessions, "decided_here", **decide), \
                    unittest.mock.patch.object(runner.sessions, "holder", return_value=holder):
                runner.Runner._next(me, a)
            return me

        a = agent()                                                         # never claimed: the store has no row of it
        me = run(a, True, False)
        self.assertIn("does not have the session open as this machine keeps it", me._not_given.call_args.args[1])
        self.assertEqual((written, a.taken, a.unsure), ([], False, True))
        a = agent()                                                         # another process has it
        me = run(a, True, False, holder=object())
        self.assertEqual(me._not_given.call_args.args[1], "another process took over the session")
        self.assertEqual((written, a.taken), ([], True))
        a = agent()                                                         # not answered
        me = run(a, True, None)
        self.assertIn("cannot be established", me._not_given.call_args.args[1])
        self.assertEqual(written, [])
        a = agent()                                                         # the hold itself cannot be made
        me = run(a, True, SessionError("the store is locked"))
        self.assertEqual(me._not_given.call_args.args[1], "the store is locked")
        self.assertEqual(written, [])
        a = agent()                                                         # whether it decides cannot be said
        me = run(a, SessionError("lost its marker"), True)
        self.assertEqual(me._not_given.call_args.args[1], "lost its marker")
        me._hold.assert_not_called()
        self.assertEqual(written, [])
        a = agent()                                                         # it has it: written, once
        me = run(a, True, True)
        me._not_given.assert_not_called()
        self.assertEqual(written, [b"m"])
        written.clear()
        a = agent()                                                         # a home never cut over: as before, unasked
        me = run(a, False, AssertionError("not asked"))
        me._hold.assert_not_called()
        self.assertEqual(written, [b"m"])

    def test_an_unidentified_process_is_refused_at_the_entry_points_of_a_home_that_decides(self):
        from galaxia.agents.execution.harnesses import launching
        from galaxia.agents.execution.harnesses.claude import hook as claude_ag
        from galaxia.agents.execution.model_calls.relay import Answer
        hook = claude_ag.ClaudeHook(cwd="/w", context=None, log=lambda g, line: None)
        galaxia_home = unittest.mock.patch("galaxia.core.home.galaxia", return_value=self.home)
        with unittest.mock.patch("galaxia.utils.processes.recorded.identity", return_value=None), \
                unittest.mock.patch.object(claims, "kept", return_value=True), galaxia_home, \
                unittest.mock.patch.object(claims, "claim", side_effect=AssertionError("not asked")):
            # a home never cut over: as before -- nothing claimed, the launch and the call go on
            self.assertIsNone(launching.claim(self.home, "g", "s1", 4242))
            self.assertIsNone(asyncio.run(hook.refused(None, "g", "s1", None)))
            lc.establish(self.home, "inst-1", "gen-1", enabled=True)
            lc.convert(self.home, "s1")
            with self.assertRaisesRegex(launching.LaunchError, "cannot be identified on this machine"):
                launching.claim(self.home, "g", "s1", 4242)
            out = asyncio.run(hook.refused(None, "g", "s1", None))
            self.assertIsInstance(out, Answer)
            self.assertIn("cannot be identified on this machine", out.body["error"]["message"])
            os.unlink(lc.folder(self.home) / lc.MARKER)                     # local proof gone: refused, not the old way
            with self.assertRaisesRegex(launching.LaunchError, "lost its marker"):
                launching.claim(self.home, "g", "s1", 4242)
            self.assertIn("lost its marker", asyncio.run(hook.refused(None, "g", "s1", None)).body["error"]["message"])


class StateTest(Base):
    """A store that is not whole, matching and plainly enabled or plainly never enabled decides nothing -- and is
    never read as "not cut over"."""

    def marker(self, **change):
        path = lc.folder(self.home) / lc.MARKER
        got = json.loads(path.read_text())
        for key, value in change.items():
            if value is None:
                got.pop(key, None)
            else:
                got[key] = value
        path.write_text(json.dumps(got))

    def refused(self, words):
        for ask in (lambda: lc.active(self.home), lambda: lc.decides(self.home, "s1"),
                    lambda: claims.claim("s1", A, "launcher", home=self.home),
                    lambda: claims.holder("s1", home=self.home)):
            with self.assertRaisesRegex(lc.Unavailable, words):
                ask()

    def test_never_cut_over_or_made_and_never_enabled_is_the_server_s(self):
        self.assertFalse(lc.active(self.home))
        lc.establish(self.home, "inst-1", "gen-1")
        self.assertFalse(lc.active(self.home))
        self.assertFalse(lc.decides(self.home, "s1"))

    def test_a_marker_lost_while_its_database_stays_is_not_no_cutover(self):
        self.cut_over("s1")
        os.unlink(lc.folder(self.home) / lc.MARKER)
        self.refused("lost its marker")

    def test_a_marker_that_does_not_say_plainly_is_not_disabled(self):
        self.cut_over("s1")
        for value in (None, "yes", 1, 0, "false"):
            self.marker(enabled=value)
            self.refused("does not say whether it is in use")

    def test_a_marker_turned_off_over_a_store_that_was_in_use_is_refused(self):
        self.cut_over("s1")
        self.marker(enabled=False)                                          # the database still says it was enabled
        self.refused("replaced, restored or changed")
        self.marker(enabled=True)
        self.assertTrue(lc.active(self.home))
        lc_disabled = tempfile.mkdtemp(prefix="gx-lc-off-")                 # and the reverse: enabled by its marker alone
        self.addCleanup(shutil.rmtree, lc_disabled, True)
        lc.establish(lc_disabled, "inst-1", "gen-1")
        path = lc.folder(lc_disabled) / lc.MARKER
        path.write_text(json.dumps(dict(json.loads(path.read_text()), enabled=True)))
        with self.assertRaisesRegex(lc.Unavailable, "replaced, restored or changed"):
            lc.active(lc_disabled)


class LivenessTest(unittest.TestCase):
    """The store's own reading of whether a process runs (not the tests' stand-in): what cannot be read is not
    known, never "gone"."""

    def test_this_process_another_start_and_no_such_process(self):
        from galaxia.utils.processes import recorded
        me = recorded.identity(os.getpid())
        if me is None:
            self.skipTest("a process cannot be identified on this system")
        self.assertIs(lc._alive(me["pid"], me["started"]), True)
        self.assertIs(lc._alive(me["pid"], me["started"] + "x"), False)     # the pid, another start: not it
        child = __import__("subprocess").Popen([sys.executable, "-c", "pass"])
        gone = recorded.identity(child.pid)
        child.wait()
        if gone is not None:
            self.assertIs(lc._alive(gone["pid"], gone["started"]), False)

    def linux(self):
        """recorded.py reading a /proc of the test's own."""
        from galaxia.utils.processes import recorded
        proc = tempfile.mkdtemp(prefix="gx-proc-")
        self.addCleanup(shutil.rmtree, proc, True)
        os.makedirs(os.path.join(proc, "sys", "kernel", "random"))
        with open(os.path.join(proc, "sys", "kernel", "random", "boot_id"), "w") as fh:
            fh.write("boot-1\n")
        for patch in (unittest.mock.patch.object(recorded, "SYSTEM", "linux"),
                      unittest.mock.patch.object(recorded, "PROC", proc)):
            patch.start()
            self.addCleanup(patch.stop)
        return proc

    def process(self, proc, pid, start="777", fields=40):
        os.makedirs(os.path.join(proc, str(pid)), exist_ok=True)
        rest = ["S"] + ["0"] * 18 + [start] + ["0"] * (fields - 20)        # after "(comm)": state, ..., starttime 20th
        with open(os.path.join(proc, str(pid), "stat"), "w") as fh:
            fh.write(f"{pid} (a name) with) spaces) " + " ".join(rest[:fields]) + "\n")

    def test_on_linux_only_a_process_surely_gone_or_another_is_not_alive(self):
        from galaxia.utils.processes import recorded
        proc = self.linux()
        self.process(proc, 500)
        self.assertEqual(recorded.identity(500), {"pid": 500, "started": "boot-1:777"})
        self.assertIs(lc._alive(500, "boot-1:777"), True)
        self.assertIs(lc._alive(500, "boot-1:778"), False)                  # the pid again, another start
        self.assertIs(lc._alive(500, "boot-0:777"), False)                  # another boot
        self.assertIs(lc._alive(501, "boot-1:777"), False)                  # no process has that pid
        self.assertIsNone(lc._alive("500", "boot-1:777"))                   # nothing recorded
        # its stat there and not readable: recorded.py says "no such process", a claim must not
        stat = os.path.join(proc, "500", "stat")
        real_open = open

        def denied(path, *a, **k):
            if str(path) == stat:
                raise PermissionError(13, "Permission denied", stat)
            return real_open(path, *a, **k)

        with unittest.mock.patch("builtins.open", denied):
            self.assertIs(recorded.alive(500, "boot-1:777", start_unreadable=False), False)   # (its other callers')
            self.assertIsNone(lc._alive(500, "boot-1:777"))

        def flaky(path, *a, **k):
            if str(path) == stat:
                raise OSError(5, "Input/output error", stat)
            return real_open(path, *a, **k)

        with unittest.mock.patch("builtins.open", flaky):
            self.assertIsNone(lc._alive(500, "boot-1:777"))                 # a read that failed: not known

        def vanished(path, *a, **k):
            if str(path) == stat:
                raise ProcessLookupError(3, "No such process", stat)
            return real_open(path, *a, **k)

        with unittest.mock.patch("builtins.open", vanished):
            self.assertIs(lc._alive(500, "boot-1:777"), False)              # gone as it was read
        self.process(proc, 502, fields=10)                                  # a stat too short: its start not read
        self.assertIsNone(lc._alive(502, "boot-1:777"))
        os.unlink(os.path.join(proc, "sys", "kernel", "random", "boot_id"))
        self.assertIsNone(lc._alive(500, "boot-1:777"))                     # the boot's id unreadable

    def test_a_holder_that_cannot_be_read_keeps_its_claim_in_the_store(self):
        """The production reading, through a claim: a holder whose /proc entry cannot be read is neither freed nor
        taken over, even one that yields."""
        proc = self.linux()
        self.process(proc, 500)
        self.process(proc, 600, start="888")
        home = tempfile.mkdtemp(prefix="gx-lc-")
        self.addCleanup(shutil.rmtree, home, True)
        holder, taker = {"pid": 500, "started": "boot-1:777"}, {"pid": 600, "started": "boot-1:888"}
        signalled = []
        with unittest.mock.patch.object(lc, "_binding", return_value=("inst-1", "gen-1")):
            lc.establish(home, "inst-1", "gen-1", enabled=True)
            lc.convert(home, "s1")
            self.assertTrue(lc.claim(home, "s1", holder, "test")["claimed"])
            self.assertTrue(lc.hold(home, "s1", holder, True))
            stat = os.path.join(proc, "500", "stat")
            real_open = open

            def denied(path, *a, **k):
                if str(path) == stat:
                    raise PermissionError(13, "Permission denied", stat)
                return real_open(path, *a, **k)

            with unittest.mock.patch("builtins.open", denied):
                got = lc.claim(home, "s1", taker, "test", kill=lambda pid, sig: signalled.append(pid))
                self.assertEqual((got["claimed"], got["holder"]["pid"]), (False, 500))
                self.assertEqual(lc.holder(home, "s1")["known"], False)
            self.assertEqual(signalled, [])
            self.assertEqual(lc.holder(home, "s1")["pid"], 500)

    def test_on_macos_what_the_kernel_would_not_say_is_unknown(self):
        from galaxia.utils.processes import recorded
        with unittest.mock.patch.object(recorded, "SYSTEM", "darwin"), \
                unittest.mock.patch.object(recorded, "_darwin_started", side_effect=OSError("not permitted")):
            self.assertIsNone(lc._alive(4242, "boot:7"))
        with unittest.mock.patch.object(recorded, "SYSTEM", "darwin"), \
                unittest.mock.patch.object(recorded, "_darwin_started", return_value=None):
            self.assertIs(lc._alive(4242, "boot:7"), False)                 # the kernel says: no such process


if __name__ == "__main__":
    unittest.main()
