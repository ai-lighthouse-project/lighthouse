"""Whether a session is still going: the hook server finds the harness's process on the other end
of each call's connection (lighthouse/utils/processes/peer.py), ag keeps it with the call's read (`_reads.pid`,
`pid_started`), and the platform asks whether that process still runs and whether its turn is
over -- RUNNING, IDLE, or CLOSED."""
import os
import socket
import subprocess
import sys
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import _suite_home  # noqa: E402,F401 - the suite's home, never the user's, before anything reads one
from lighthouse.agents.context.store import operations as store  # noqa: E402
from lighthouse.utils.processes import peer, recorded  # noqa: E402
from lighthouse.agents.model.state import StatusCode  # noqa: E402
from lighthouse.agents.model import status as status_words
from lighthouse.agents.knowledge.agents import home as view_home
from lighthouse.agents.knowledge.state import status as view_status
from lighthouse.agents.knowledge.state import step as reducer  # noqa: E402
from lighthouse.agents.execution.runtime import sessions  # noqa: E402
from lighthouse.core import home as platform_home  # noqa: E402
from channels import ch  # noqa: E402
from scripted import agent, user  # noqa: E402
from test_platform import HomeBase  # noqa: E402
import codex_items  # noqa: E402
from replies import answered, insert, turn  # noqa: E402
from session_rows import listed, listed_all  # noqa: E402
from test_state_step import event  # noqa: E402

#: Where the process can be told: Linux (/proc), macOS (its kernel: lighthouse/utils/processes/darwin.py, 2026-12-09).
TOLD = sys.platform.startswith("linux") or sys.platform == "darwin"


@unittest.skipUnless(TOLD, "neither Linux nor macOS: the process cannot be told")
class PeerTest(unittest.TestCase):
    def test_the_process_on_the_other_end_of_a_connection(self):
        self.connected("127.0.0.1", socket.AF_INET)

    def test_over_ipv6_too(self):
        try:
            with socket.socket(socket.AF_INET6) as s:
                s.bind(("::1", 0))
        except OSError:
            self.skipTest("no IPv6 loopback here")
        self.connected("::1", socket.AF_INET6)

    def connected(self, host, family):
        server = socket.socket(family)
        server.bind((host, 0))
        server.listen()
        self.addCleanup(server.close)
        child = subprocess.Popen([sys.executable, "-c", "import socket, sys, time; s = socket.create_connection("
                                  f"('{host}', {server.getsockname()[1]})); print('up', flush=True); time.sleep(30)"],
                                 stdout=subprocess.PIPE, text=True)
        self.addCleanup(child.kill)
        self.assertEqual(child.stdout.readline().strip(), "up")
        conn, addr = server.accept()
        self.addCleanup(conn.close)
        found = peer.process_of(addr, conn.getsockname())
        self.assertEqual(found, recorded.identity(child.pid))
        self.assertTrue(recorded.alive(found["pid"], found["started"], start_unreadable=False))   # as the hook server asks
        self.assertTrue(recorded.alive(found["pid"], found["started"]))                       # as the agent layer asks
        child.kill()
        child.wait()
        self.assertFalse(recorded.alive(found["pid"], found["started"], start_unreadable=False))
        self.assertFalse(recorded.alive(found["pid"], found["started"]))

    def test_a_pid_given_to_another_process_is_not_it(self):
        me = recorded.identity(os.getpid())
        self.assertFalse(recorded.alive(me["pid"], me["started"] + "0", start_unreadable=False))
        other = me["started"].split(":")[0] + ":1" if ":" in me["started"] else "1.000000"     # (Linux's, macOS's)
        self.assertFalse(recorded.alive(me["pid"], other))
        self.assertIsNone(recorded.alive(None, None))                        # nothing recorded

    def test_no_such_connection_no_process(self):
        self.assertIsNone(peer.process_of(("127.0.0.1", 1), ("127.0.0.1", 2)))
        self.assertIsNone(peer.process_of(None, None))


class StatusTest(unittest.TestCase):
    """The rule, as the reducer has it (lighthouse/agents/knowledge/state/step.py), with what a read sees of the
    process."""

    @staticmethod
    def status(alive, over, ago, now=1_000_000.0):
        """The status of an agent whose turn is `over` or not, its last event `ago` seconds before `now`, whose process
        is `alive` (None: not known)."""
        events = [event("user_message", 1, now - ago, "c", text="go")]
        if over:
            events.append(event("agent_message", 2, now - ago, "c"))
        state = reducer.step_all(None, events)
        return reducer.as_read(state, "c", now, None, reducer.Outside(alive=alive))[0].status

    def test_the_rule(self):
        self.assertEqual(self.status(False, False, 0), StatusCode.CLOSED)          # gone, mid-turn or not
        self.assertEqual(self.status(False, True, 0), StatusCode.CLOSED)
        self.assertEqual(self.status(True, True, 0), StatusCode.IDLE)
        self.assertEqual(self.status(True, False, 99999), StatusCode.RUNNING)     # alive: no time limit
        self.assertEqual(self.status(None, False, 10), StatusCode.RUNNING)        # not known: recent
        self.assertEqual(self.status(None, False, reducer.STALE_SECONDS + 1), StatusCode.IDLE)


class AgentsTest(HomeBase):
    """Status as the home lists it, from what the gatherer holds."""

    def status(self, channel="c1"):
        a = next(a for g in view_home.home(sessions.stored())["gatherers"] for a in g["agents"] if a["channel"] == channel)
        return a["status"], a["turn_over"], a["alive"]

    def pend(self, events, stop=None, channel="c1"):
        """An answer recorded as it came (`reply_part`, its `reply_end`), no call having carried it back yet."""
        self.answers = getattr(self, "answers", 0) + 1
        answered(self.m, "g", ch(channel), events, f"a{self.answers}", stop)

    def carried(self, channel="c1"):
        """The next call carried the answer back: stored as conversation, so no longer pending."""
        self.answers = getattr(self, "answers", 0) + 1
        codex_items.CodexItems(self.m).insert("g", agent(f"carried {self.answers}", 200 + self.answers), channel_id=channel)

    def facts(self, *facts, channel="c1"):
        """What the hook recorded an answer asks, or its result (`asked`, `ask_settled`)."""
        insert(self.m, "g", ch(channel), [{"type": t, "id": f"{t}:{f.get('call') or f.get('at')}",
                                           "payload": {"at": time.time(), **f}} for t, f in facts])

    def test_an_agent_read_alone_is_as_the_home_lists_it(self):
        started = [{"session_id": "c1", "gatherer": "g", "cwd": "/", "harness": "codex", "status": "terminal", "pid": 42,
                    "created_at": "2026-10-24T00:00:00+00:00", "kept": 0, "ended": 0}]
        for stop in ("tool_use", "end_turn"):
            self.carried()
            self.pend([{"type": "tool_call" if stop == "tool_use" else "agent_message", "payload": {}, "text": "x"}], stop)
            whole = next(a for a in view_home.home(listed_all(started))["gatherers"][0]["agents"] if a["channel"] == "c1")
            alone = view_home.actors("g", {"c1"}, listed_all(started))
            self.assertEqual([a["channel"] for a in alone], ["c1"])          # c2 not read
            self.assertEqual(alone[0], whole, stop)
        # A stored actor can be read without a running session, through its own group's scope.
        self.assertEqual([a["channel"] for a in view_home.actors("g", {"c1"}, [])], ["c1"])
        self.assertEqual(view_home.actors("none", {"c1"}, []), [])

    def test_a_session_taken_up_again_after_long_runs_from_its_message_on(self):
        """Its process not known, its turn unfinished and its last call long ago: over. A new message stored -- as its
        call's read began, the read recorded only once ag has checked and built for it -- and it runs, at once."""
        stale = reducer.STALE_SECONDS
        reducer.STALE_SECONDS = 0.5
        self.addCleanup(setattr, reducer, "STALE_SECONDS", stale)
        self.carried()
        codex_items.CodexItems(self.m).insert("g", user("go on", 300), channel_id="c1")   # the turn unfinished
        self.assertEqual(self.status()[:2], (status_words.RUNNING, False))
        time.sleep(0.6)
        self.assertEqual(self.status()[:2], (status_words.IDLE, False))                # long ago, no process known: over
        codex_items.CodexItems(self.m).insert("g", user("and now this", 301), channel_id="c1")   # taken up again
        self.assertEqual(self.status()[:2], (status_words.RUNNING, False))

    def test_the_turn_from_the_pending_answer_and_its_stop_reason(self):
        self.pend([{"type": "agent_message", "payload": {}, "text": "Done."}], "end_turn")
        self.assertEqual(self.status()[:2], (status_words.IDLE, True))
        self.carried()
        self.pend([{"type": "agent_message", "payload": {}, "text": "Writing the file."}], "streaming")
        self.assertEqual(self.status()[:2], (status_words.RUNNING, False))      # what it wrote, the rest still streaming
        self.carried()
        self.pend([{"type": "agent_message", "payload": {}, "text": "Running the tests."},
                   {"type": "tool_call", "payload": {}, "text": "pytest"}], "tool_use")
        self.assertEqual(self.status()[1], False)
        self.carried()
        self.pend([{"type": "tool_call", "payload": {}, "text": "ls"}], "completed")     # codex: by its last event
        self.assertEqual(self.status()[1], False)
        self.carried()
        self.pend([{"type": "agent_message", "payload": {}, "text": "Done."}], "completed")
        self.assertEqual(self.status()[1], True)

    def test_a_turn_that_asks_the_user_waits_for_them(self):
        """What it asks, as its hook recorded it (`asked`), until the record says it has its result (`ask_settled`)."""
        turn(self.m, "g", ch("c1"), "claude")                                    # a Claude Code session's call
        question = {"type": "tool_use", "id": "t1", "name": "AskUserQuestion", "input": {"questions": [
            {"header": "Layout", "question": "Which layout?", "multiSelect": False,
             "options": [{"label": "Side by side", "description": "Two panes"}, {"label": "Tabs"}]}]}}
        self.pend([{"type": "agent_message", "payload": {}, "text": "One question first."},
                   {"type": "tool_call", "payload": {"role": "assistant", "content": [question]}, "text": "AskUserQuestion(...)"}],
                  "tool_use")
        self.facts(("asked", {"call": "t1", "kind": "question", "questions": question["input"]["questions"], "async": False}))
        a = next(a for a in view_home.home(sessions.stored())["gatherers"][0]["agents"] if a["channel"] == "c1")
        self.assertEqual((a["status"], a["running"], a["turn_over"]), (status_words.ASKING, False, False))
        self.assertEqual((a["asking"]["kind"], a["asking"]["call"]), ("question", "t1"))
        self.assertEqual(a["asking"]["questions"], [{"id": None, "header": "Layout", "question": "Which layout?", "multiSelect": False,
                                                     "options": [{"label": "Side by side", "description": "Two panes"},
                                                                 {"label": "Tabs", "description": None}]}])
        self.facts(("ask_settled", {"call": "t1", "how": "answered", "result": '"Which layout?"="Tabs"'}))
        self.carried()                                                          # answered: the next call carried it
        self.pend([{"type": "tool_call", "payload": {"role": "assistant", "content": [
            {"type": "tool_use", "id": "t2", "name": "Bash", "input": {"command": "ls"}}]}, "text": "Bash(ls)"}], "tool_use")
        self.assertEqual(self.status()[0], status_words.RUNNING)                         # any other tool: it runs
        self.carried()
        self.pend([{"type": "tool_call", "payload": {"role": "assistant", "content": [
            {"type": "tool_use", "id": "t3", "name": "ExitPlanMode", "input": {"plan": "1. Split the pane"}}]}, "text": "ExitPlanMode"}],
                  "tool_use")
        self.facts(("asked", {"call": "t3", "kind": "plan", "plan": "1. Split the pane", "async": False}))
        a = next(a for a in view_home.home(sessions.stored())["gatherers"][0]["agents"] if a["channel"] == "c1")
        self.assertEqual((a["status"], a["asking"]["kind"], a["asking"]["plan"]), (status_words.ASKING, "plan", "1. Split the pane"))
        self.assertIsNone(next(a for a in view_home.home(sessions.stored())["gatherers"][0]["agents"] if a["channel"] == "c2")["asking"])

    def test_a_turn_opened_since_it_asked_leaves_its_question(self):
        """Its session closed as it asked, then resumed: Claude Code keeps no unanswered call, and its record never says
        how the question ended -- a message that opens a turn after it (`message_sent`) leaves it behind; the turn's own
        message, or one held for its end, does not."""
        turn(self.m, "g", ch("c1"), "claude")
        self.pend([{"type": "tool_call", "payload": {"role": "assistant", "content": [
            {"type": "tool_use", "id": "t1", "name": "AskUserQuestion", "input": {"questions": []}}]}, "text": "AskUserQuestion"}],
            "tool_use")
        asked = time.time()
        self.facts(("asked", {"at": asked, "call": "t1", "kind": "question", "questions": [], "async": False}),
                   ("message_sent", {"at": asked - 5, "how": "prompt", "joins": False, "text": "add a README"}),  # stored late
                   ("message_sent", {"at": asked + 5, "how": "next", "joins": True, "text": "and a license"}))   # held for its end
        self.assertEqual(self.status()[0], status_words.ASKING)
        self.facts(("message_sent", {"at": asked + 60, "how": "prompt", "joins": False, "text": "now the tests"}))
        self.carried()                                          # the new turn's call: the question not in it
        self.pend([{"type": "tool_call", "payload": {"role": "assistant", "content": [
            {"type": "tool_use", "id": "t2", "name": "Bash", "input": {"command": "ls"}}]}, "text": "Bash(ls)"}], "tool_use")
        a = next(a for a in view_home.home(sessions.stored())["gatherers"][0]["agents"] if a["channel"] == "c1")
        self.assertEqual((a["status"], a["asking"]), (status_words.RUNNING, None))
        self.assertIsNone(view_status.asking_of("g", "c1"))

    def test_an_earlier_answer_s_question_is_not_asked_again(self):
        ask = {"type": "tool_call", "payload": {"content": [{"type": "tool_use", "id": "t1", "name": "AskUserQuestion",
                                                             "input": {"questions": []}}]}}
        self.pend([ask], "tool_use")
        self.facts(("asked", {"call": "t1", "kind": "question", "questions": [], "async": False}),
                   ("ask_settled", {"call": "t1", "how": "answered", "result": "ok"}))
        self.pend([{"type": "tool_call", "payload": {"content": [
            {"type": "tool_use", "id": "t2", "name": "Bash", "input": {}}]}}], "tool_use")   # answered, not yet stored
        self.assertEqual(self.status()[0], status_words.RUNNING)

    def test_with_none_pending_from_the_newest_event(self):
        items = codex_items.CodexItems(self.m)
        items.insert("g", agent("all done", 95), channel_id="c1")
        self.assertEqual(self.status()[1], True)
        items.insert("g", user("and now?", 96), channel_id="c1")                      # a call in flight
        self.assertEqual(self.status()[1], False)

    @unittest.skipUnless(TOLD, "neither Linux nor macOS")
    def test_a_closed_process_is_closed_whatever_its_turn(self):
        child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
        self.addCleanup(child.kill)
        process = recorded.identity(child.pid)
        items = codex_items.CodexItems(self.m)
        items.insert("g", user("run the long job", 97), channel_id="c1")
        self.m._context("g", store.high_water(self.m._conn("g")), ch("c1"), process=process)
        self.pend([{"type": "tool_call", "payload": {}, "text": "make"}], "tool_use")
        self.assertEqual(self.status(), (status_words.RUNNING, False, True))
        child.kill()
        child.wait()
        self.assertEqual(self.status(), (status_words.CLOSED, False, False))

    def test_a_read_keeps_its_process_and_an_older_file_gets_the_columns(self):
        process = {"pid": 4242, "started": "boot:123"}
        read_id = self.m._context("g", store.high_water(self.m._conn("g")), ch("c1"), process=process)[1]
        row = self.m._conn("g").execute("SELECT pid, pid_started FROM _reads WHERE read_id = ?", (read_id,)).fetchone()
        self.assertEqual(tuple(row), (4242, "boot:123"))


class ServerTest(HomeBase):
    def test_the_server_keeps_a_rewrite_s_process_and_refuses_a_bad_one(self):
        from context_lines import Server
        srv = Server(lambda gatherer: self.m)
        for given, kept in (({"pid": 77, "started": "b:1"}, (77, "b:1")), ({"pid": "x"}, (None, None)), (None, (None, None))):
            body = {"op": "rewrite", "gatherer": "g", "properties": ch("c1"), "cwd": None,
                    "events": [{"type": "user_message", "id": f"u-{time.time_ns()}", "payload": {"role": "user", "content": "hi"},
                                "text": "hi"}]}
            if given is not None:
                body["process"] = given
            answer = srv.handle(body)
            row = self.m._conn("g").execute("SELECT pid, pid_started FROM _reads WHERE read_id = ?",
                                            (answer["read_id"],)).fetchone()
            self.assertEqual(tuple(row), kept, given)


    def test_the_server_keeps_a_rewrite_s_run_and_refuses_a_bad_one(self):
        from context_lines import Server
        srv = Server(lambda gatherer: self.m)
        for given, kept in (("4242", "4242"), ("bad run", None), (17, None), (None, None)):
            body = {"op": "rewrite", "gatherer": "g", "properties": ch("c1"), "cwd": None,
                    "events": [{"type": "user_message", "id": f"u-{time.time_ns()}", "payload": {"role": "user", "content": "hi"},
                                "text": "hi"}]}
            if given is not None:
                body["run"] = given
            answer = srv.handle(body)
            row = self.m._conn("g").execute("SELECT run FROM _reads WHERE read_id = ?", (answer["read_id"],)).fetchone()
            self.assertEqual(row[0], kept, given)


if __name__ == "__main__":
    unittest.main()
