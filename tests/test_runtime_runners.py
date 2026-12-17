"""The runtime's runners (lighthouse/agents/execution/runtime/runner.py): a runner per session, each with its own lock, its commands run
in order on its own thread, handed to it by the registry (registry.py) -- so two sessions' commands run at once, and one
session's slow step (a terminal waiting for its message box) holds up its own commands only: not another session's, nor
the list. A fake ag runs each agent (test_platform_sessions.py's); no real agent runs."""

import os
import sys
import threading
import time
import unittest
import unittest.mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import _suite_home  # noqa: E402,F401 - the suite's home, never the user's, before anything reads one
from lighthouse.agents.execution.harnesses.base import Box  # noqa: E402
from lighthouse.agents.execution.runtime import registry, runner, sessions  # noqa: E402
from lighthouse.agents.knowledge.agents.agents import session_of  # noqa: E402
from test_platform_sessions import SessionsBase  # noqa: E402


class QuestionCancellationTest(unittest.TestCase):
    def test_refused_question_cancellation_neither_queues_esc_nor_records_input(self):
        from io import StringIO
        from lighthouse.agents.execution.runtime.drivers.terminal import Terminal

        for case, message in (
                ("busy", "busy"), ("startup", "has not started"),
                ("stale", "changed"), ("write failed", "terminal is gone")):
            with self.subTest(case=case):
                t = Terminal(0, -1, StringIO())
                t.answering = case == "busy"
                t.at_start = unittest.mock.Mock(return_value=case == "startup")
                t.write = unittest.mock.Mock(side_effect=(
                    sessions.SessionError("the terminal is gone") if case == "write failed" else None))
                current = unittest.mock.Mock(return_value=case != "stale")
                with unittest.mock.patch.object(t, "_type_after") as deferred, \
                        unittest.mock.patch.object(t, "_typed") as recorded:
                    with self.assertRaisesRegex(sessions.SessionError, message):
                        t.cancel_question(time.time(), current)
                    deferred.assert_not_called()
                    recorded.assert_not_called()
                    if case == "write failed":
                        t.write.assert_called_once_with(b"\x1b")
                    else:
                        t.write.assert_not_called()
                    if case in ("stale", "write failed"):
                        current.assert_called_once_with()
                    else:
                        current.assert_not_called()


class RunnersBase(SessionsBase):
    def typed(self):
        """What the fake ag's terminals read, every one's, in order."""
        return "".join(x.get("typed", "") for x in self.logged()) if os.path.exists(self.log) else ""

    def opened(self):
        """A session with its terminal open, its message box empty."""
        sid = self.s.create("g", self.work, harness="claude").id
        self.s.terminal(sid, 100, 30)
        self.until(lambda: self.term(sid) is not None and self.term(sid).box() == Box.EMPTY)
        self.ready(sid)
        return sid

    def stuck_at_box(self, sid):
        """The session's terminal's `at_box` held until `let_go` is set, `reached` once a command is in it: a terminal
        that waits for its message box. -> (the patch, reached, let_go)."""
        t = self.term(sid)
        real, reached, let_go = t.at_box, threading.Event(), threading.Event()

        def waiting(s):
            reached.set()
            let_go.wait(20)
            return real(s)
        return unittest.mock.patch.object(t, "at_box", waiting), reached, let_go

    def in_thread(self, call, *args):
        """`call(*args)` on a thread of its own -> (the thread, what it returned or raised, as a list once it has)."""
        got = []

        def run():
            try:
                got.append(call(*args))
            except Exception as exc:  # noqa: BLE001 - what the test looks at
                got.append(exc)
        thread = threading.Thread(target=run, daemon=True)
        thread.start()
        return thread, got


@unittest.skipUnless(sessions.TERMINALS, "a terminal needs a Unix pseudo-terminal")
class SideBySideTest(RunnersBase):
    def setUp(self):
        super().setUp()
        self.chat(None)                       # a message opens its session's terminal

    def test_a_terminal_waiting_for_its_box_holds_up_no_other_agent_nor_the_list(self):
        stuck, other = self.opened(), self.opened()
        held, reached, let_go = self.stuck_at_box(stuck)
        with held:
            thread, sent = self.in_thread(self.s.send, stuck, "first")
            self.assertTrue(reached.wait(10))                   # its send waits on its box, in its runner
            begun = time.time()
            self.assertTrue(self.s.lock.acquire(timeout=1))     # the registry's lock is not held meanwhile
            self.s.lock.release()
            self.assertTrue(session_of(self.s.send(other, "second"))["terminal"])    # another session's message: typed at once
            self.assertEqual(len(self.s.list()), 2)
            self.s.type(other, "x")
            self.assertLess(time.time() - begun, 3)
            self.until(lambda: "\x1b[200~second\x1b[201~" in self.typed() and "x" in self.typed())
            self.assertEqual(sent, [])                          # still waiting
            self.assertNotIn("first", self.typed())
            let_go.set()
            thread.join(10)
        self.assertEqual(sent[0].agent.id, stuck)
        self.until(lambda: "\x1b[200~first\x1b[201~\r" in self.typed())

    def test_question_cancellation_refuses_a_busy_runner_instead_of_waiting_for_its_next_turn(self):
        from lighthouse.agents.model.ask import QUESTION, Asked

        sid = self.opened()
        ask = Asked("q1", QUESTION, "claude", at=time.time())
        held, reached, let_go = self.stuck_at_box(sid)
        with held, unittest.mock.patch.object(self.term(sid), "cancel_question") as cancel:
            thread, sent = self.in_thread(self.s.send, sid, "first")
            try:
                self.assertTrue(reached.wait(10))
                with self.assertRaisesRegex(sessions.SessionError, "busy"):
                    self.s.cancel_question(sid, ask, lambda: True)
            finally:
                let_go.set()
                thread.join(10)
            self.assertEqual(sent[0].agent.id, sid)
            cancel.assert_not_called()

    def test_question_cancellation_checks_input_kept_before_a_reattach(self):
        from lighthouse.agents.knowledge.agents import agent_records
        from lighthouse.agents.model.ask import QUESTION, Asked

        sid = self.opened()
        at = time.time()
        ask = Asked("q1", QUESTION, "claude", at=at)
        t = self.term(sid)
        self.assertLess(t.typed, at)
        with unittest.mock.patch.object(agent_records, "typed_at", return_value=at + 1), \
                unittest.mock.patch.object(t, "cancel_question") as cancel:
            with self.assertRaisesRegex(sessions.SessionError, "something was typed"):
                self.s.cancel_question(sid, ask, lambda: True)
            cancel.assert_not_called()

    def test_two_sessions_slow_steps_run_at_once(self):
        """Each send asks, under its runner's lock, whether a process outside has its session (`holder`): both are in
        that step at once -- with one lock over every session, the first would wait there for the second, in vain."""
        self.chat("headless")
        first, second = (self.s.create("g", self.work, harness="claude").id for _ in range(2))
        both = threading.Barrier(2, timeout=5)

        def held(gatherer, session_id):
            both.wait()                                         # BrokenBarrierError: the other never came
            return None
        with unittest.mock.patch.object(sessions, "holder", side_effect=held):
            sends = [self.in_thread(self.s.send, sid, "hi") for sid in (first, second)]
            for thread, _ in sends:
                thread.join(10)
        self.assertEqual([got[0].agent.id for _, got in sends], [first, second])
        self.until(lambda: all(self.session(sid)["turns"] == 1 for sid in (first, second)))


@unittest.skipUnless(sessions.TERMINALS, "a terminal needs a Unix pseudo-terminal")
class InOrderTest(RunnersBase):
    def test_one_session_s_commands_run_in_order_one_at_a_time(self):
        sid = self.opened()
        mine = self.s.runners[sid]
        entered, let_go = threading.Event(), threading.Event()

        def slow():                                             # a command that takes long
            entered.set()
            let_go.wait(10)
        first, _ = self.in_thread(mine.call, slow)
        self.assertTrue(entered.wait(10))
        typing = []
        for key in "abc":                                       # each handed to it after the one before
            typing.append(self.in_thread(self.s.type, sid, key))
            self.until(lambda: len(mine._commands) == len(typing))
        time.sleep(0.3)
        self.assertEqual(self.typed(), "")                      # none run while the one before runs
        let_go.set()
        for thread, got in [(first, None)] + typing:
            thread.join(10)
        self.until(lambda: self.typed() == "abc")               # in the order they came
        self.assertEqual([got for _, got in typing], [[None]] * 3)

    def test_a_command_of_its_own_runs_at_once_and_one_that_fails_raises_where_it_was_asked(self):
        sid = self.opened()
        mine = self.s.runners[sid]
        self.assertEqual(mine.call(lambda: mine.call(lambda: "inside")), "inside")    # on its thread: not queued
        self.s.stop(sid)
        with self.assertRaisesRegex(sessions.SessionError, "the session has no terminal open"):
            self.s.type(sid, "x")                               # raised in its runner, where it was asked
        self.assertEqual(mine.call(lambda: "after"), "after")   # it goes on


class EndsTest(RunnersBase):
    def test_a_runner_whose_process_ends_records_it_and_takes_the_next_command(self):
        self.chat("headless")
        sid = self.s.create("g", self.work, harness="claude").id
        with unittest.mock.patch.object(runner, "IDLE_SECONDS", 0.2):
            self.s.send(sid, "one")
            self.until(lambda: self.agent(sid) and self.agent(sid).yielding)
            mine = self.s.runners[sid]
            self.agent(sid).proc.kill()                         # its process gone: its end recorded by its reader
            self.until(lambda: self.agent(sid) is None and self.session(sid)["status"] == "stopped")
            self.until(lambda: mine._worker is None)            # its thread ended, with nothing to run
            self.s.send(sid, "two")                             # the next command starts another
            self.until(lambda: self.session(sid)["turns"] == 2)
        self.assertIs(self.s.runners[sid], mine)
        runs = [x["argv"] for x in self.logged() if "argv" in x]
        self.assertEqual(runs[1][runs[1].index("--resume") + 1], sid)

    @unittest.skipUnless(sessions.TERMINALS, "a terminal needs a Unix pseudo-terminal")
    def test_a_terminal_that_ends_is_gone_from_its_runner(self):
        sid = self.opened()
        self.s.type(sid, "\x04")                                # the fake ag exits on Ctrl+D
        self.until(lambda: self.term(sid) is None)
        self.assertEqual(self.session(sid)["status"], "stopped")
        self.assertIsNone(self.s.output(sid, -1))
        with self.assertRaisesRegex(sessions.SessionError, "the session has no terminal open"):
            self.s.type(sid, "x")


@unittest.skipUnless(sessions.TERMINALS, "a terminal needs a Unix pseudo-terminal")
class CloseTest(RunnersBase):
    def setUp(self):
        super().setUp()
        self.chat(None)

    def test_closed_while_a_command_waits(self):
        """The platform's end while a send waits on its terminal's box and a key waits behind it: the key refused, the
        terminal hung up and its end recorded (kept), the send given CLOSE_WAIT -- and nothing started after."""
        sid = self.opened()
        mine = self.s.runners[sid]
        held, reached, let_go = self.stuck_at_box(sid)
        with held, unittest.mock.patch.object(registry, "CLOSE_WAIT", 0.5):
            sending, sent = self.in_thread(self.s.send, sid, "hello")
            self.assertTrue(reached.wait(10))
            typing, typed = self.in_thread(self.s.type, sid, "x")
            self.until(lambda: len(mine._commands) == 1)        # waiting behind the send
            begun = time.time()
            self.s.close()
            self.assertLess(time.time() - begun, 5)
            typing.join(5)
            self.assertIsInstance(typed[0], sessions.SessionError)
            self.assertEqual(str(typed[0]), runner.CLOSING)
            row = self.session(sid)
            self.assertEqual((row["status"], row["terminal"]), ("stopped", False))
            self.assertGreater(row["kept"], 0)                  # the platform's end: kept, not closed
            with self.assertRaisesRegex(sessions.SessionError, runner.CLOSING):
                self.s.send(sid, "later")
            let_go.set()
            sending.join(10)
        self.assertIsInstance(sent[0], sessions.SessionError)  # its terminal gone, nothing started in its place
        self.assertEqual(len([x for x in self.logged() if "argv" in x]), 1)
        self.assertNotIn("hello", self.typed())

    def test_its_end_waits_for_each_end_to_be_recorded(self):
        """The platform's end returns once its terminal's end is recorded: the terminal's reader lets go of it as it
        ends, before it records that end -- and is waited for all the same."""
        sid = self.opened()
        t = self.term(sid)
        real_set, real_finish = self.s.set_fields, runner.Runner.finish_close
        recording, go = threading.Event(), threading.Event()

        def held_set(session_id, **values):
            if "ended" in values:                               # its end, as its reader records it
                recording.set()
                go.wait(10)
            return real_set(session_id, **values)

        def finish_once_recording(r):                           # the terminal let go of by then
            recording.wait(10)
            return real_finish(r)
        with unittest.mock.patch.object(self.s, "set_fields", held_set), \
                unittest.mock.patch.object(runner.Runner, "finish_close", finish_once_recording):
            closing, _ = self.in_thread(self.s.close)
            self.assertTrue(recording.wait(10))
            closing.join(0.5)
            self.assertTrue(closing.is_alive())                 # waiting for it
            go.set()
            closing.join(10)
        self.assertFalse(t.reader.is_alive())
        row = self.session(sid)
        self.assertEqual(row["status"], "stopped")
        self.assertGreater(row["kept"], 0)


if __name__ == "__main__":
    unittest.main()
