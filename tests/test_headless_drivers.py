"""Running a harness headless through its Driver (lighthouse/agents/execution/harnesses/driver.py; DESIGN.md, "Headless
drivers"): Claude Code's stream-json control protocol (StreamDriver) and codex's app server (AppServerDriver) -- fed
the lines each writes, and played back against what each wrote when the installed one was driven (headless_runs/:
Claude Code 2.1.336 and codex 0.169.1, recorded through these drivers, paths and ids made plain). No process runs."""
import json
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

import _suite_home  # noqa: E402,F401 - the suite's home, never the user's, before anything reads one
from lighthouse.agents.execution import harnesses  # noqa: E402
from lighthouse.agents.execution.harnesses import contract  # noqa: E402
from lighthouse.agents.execution.harnesses import driver as drive  # noqa: E402
from lighthouse.agents.execution.harnesses.base import AnswerError  # noqa: E402
from lighthouse.agents.execution.harnesses.claude.driver import DENIED  # noqa: E402
from lighthouse.agents.execution.harnesses.claude.launcher import DRIVER_ARGS  # noqa: E402
from lighthouse.agents.execution.harnesses.codex.terminal import IMPLEMENT  # noqa: E402

RUNS = os.path.join(HERE, "headless_runs")


def lines(got):
    return [json.loads(x) for x in got]


def written(facts):
    return [json.loads(f[drive.WRITE]) for f in facts if drive.WRITE in f]


class ContractTest(unittest.TestCase):
    def test_every_harness_has_a_driver_and_only_those_with_a_protocol_steer_and_interrupt(self):
        self.assertEqual(contract.VERSION, "9")
        for name, kind, more in (("claude", "StreamDriver", True), ("codex", "AppServerDriver", True),
                                 ("antigravity", "Driver", False)):
            with self.subTest(name):
                d = harnesses.get(name).headless_driver("s1")
                self.assertEqual((type(d).__name__, d.steers, d.interrupts), (kind, more, more))
        with self.assertRaises(AnswerError):                    # the base asks nothing
            harnesses.get("antigravity").headless_driver("s1").answer(drive.Ask("1", drive.PERMISSION), {})


class StreamDriverTest(unittest.TestCase):
    def setUp(self):
        self.d = harnesses.get("claude").headless_driver("s1")

    def asked(self, request_id, tool, inp, **more):
        [f] = self.d.read({"type": "control_request", "request_id": request_id,
                           "request": {"subtype": "can_use_tool", "tool_name": tool, "input": inp, **more}})
        return f[drive.ASK]

    def test_its_options_ask_over_stdio_and_echo_each_message_taken_in(self):
        args = harnesses.get("claude").headless_args("s1", permission_mode="auto")
        self.assertEqual(args[6:6 + len(DRIVER_ARGS)], DRIVER_ARGS)                 # after -p and stream-json
        self.assertEqual(args[args.index("--permission-prompt-tool") + 1], "stdio")
        self.assertNotIn("--permission-prompts", args)                  # its headless runs' "none": replaced
        self.assertEqual(lines(self.d.opening()), [{"type": "control_request", "request_id": "g-1",
                                                    "request": {"subtype": "initialize"}}])

    def test_messages_are_taken_in_in_order_and_a_turn_ends_with_its_result(self):
        self.assertTrue(self.d.steers and self.d.interrupts)
        self.assertEqual(lines(self.d.message("one", 1)),
                         [{"type": "user", "message": {"role": "user", "content": "one"}}])
        self.d.message("two", 2)
        self.assertEqual(self.d.read({"type": "system", "subtype": "init"}), [{drive.BEGAN: True}])
        self.assertEqual(self.d.read({"type": "system", "subtype": "init"}), [])          # the same turn
        self.assertEqual(self.d.read({"type": "user", "isReplay": True, "message": {}}), [{drive.TOOK: 1}])
        self.assertEqual(self.d.read({"type": "user", "message": {}}), [])               # a tool's result: no message
        self.assertEqual(self.d.read({"type": "user", "isReplay": True, "message": {}}), [{drive.TOOK: 2}])
        self.assertEqual(self.d.read({"type": "result", "subtype": "success", "is_error": False}),
                         [{drive.ENDED: True, "stopped": False, "error": None}])
        self.d.read({"type": "system", "subtype": "init"})
        self.assertEqual(self.d.read({"type": "result", "subtype": "error_max_turns", "is_error": True, "result": "x"}),
                         [{drive.ENDED: True, "stopped": False, "error": "x"}])

    def test_a_message_taken_in_with_no_turn_under_way_begins_one(self):
        self.d.message("one", 1)
        self.assertEqual(self.d.read({"type": "user", "isReplay": True, "message": {"content": "one"}}),
                         [{drive.TOOK: 1}, {drive.BEGAN: True}])
        self.assertEqual(self.d.read({"type": "system", "subtype": "init"}), [])         # the same turn
        self.assertEqual(lines(self.d.interrupt())[0]["request"], {"subtype": "interrupt"})

    def test_an_interrupt_stops_the_turn_and_its_end_says_so(self):
        self.assertEqual(self.d.interrupt(), [])                                         # nothing runs
        self.d.message("one", 1)
        self.assertEqual(lines(self.d.interrupt())[0]["request"], {"subtype": "interrupt"})   # before it began, too
        self.d.read({"type": "system", "subtype": "init"})
        self.d.read({"type": "user", "isReplay": True, "message": {"content": "one"}})   # taken in, then stopped
        self.assertEqual(self.d.read({"type": "result", "subtype": "error_during_execution", "is_error": True}),
                         [{drive.ENDED: True, "stopped": True, "error": None}])
        self.assertEqual(self.d.read({"type": "control_response", "response": {"subtype": "error", "error": "no"}}),
                         [{drive.FAILED: "no"}])

    def test_an_echo_is_its_own_message_and_one_never_taken_in_is_dropped_with_the_turn(self):
        """Esc as it started: the turn ends with "Hello" never echoed -- dropped, not taken in -- and the next message's
        echo is that message's, not the oldest one's."""
        self.d.message("Hello", 1)
        [stop] = lines(self.d.interrupt())
        self.d.read({"type": "control_response", "response": {"subtype": "success", "request_id": stop["request_id"],
                                                               "response": {"still_queued": []}}})
        self.d.read({"type": "system", "subtype": "init"})
        self.assertEqual(self.d.read({"type": "result", "subtype": "error_during_execution", "is_error": True}),
                         [{drive.DROPPED: 1}, {drive.ENDED: True, "stopped": True, "error": None}])
        self.d.message("Hlleo", 2)
        self.d.message("again", 3)
        self.assertEqual(self.d.read({"type": "user", "isReplay": True, "message": {"content": "again"}}),
                         [{drive.TOOK: 3}, {drive.BEGAN: True}])                 # (no turn under way: one begun)
        self.assertEqual(self.d.read({"type": "user", "isReplay": True, "message": {"content": [
            {"type": "text", "text": "Hlleo"}]}}), [{drive.TOOK: 2}])

    def test_a_message_still_queued_or_written_after_the_stop_is_not_dropped(self):
        self.d.message("one", 1)
        self.d.message("two", 2)
        [stop] = lines(self.d.interrupt())
        self.d.message("three", 3)                                           # after the stop
        self.d.read({"type": "control_response", "response": {"subtype": "success", "request_id": stop["request_id"],
                                                               "response": {"still_queued": [{"content": "two"}]}}})
        self.d.read({"type": "system", "subtype": "init"})
        got = self.d.read({"type": "result", "subtype": "error_during_execution", "is_error": True})
        self.assertEqual([f for f in got if drive.DROPPED in f], [{drive.DROPPED: 1}])

    def test_a_permission_is_asked_and_answered_or_refused(self):
        ask = self.asked("r1", "Bash", {"command": "rm x"}, tool_use_id="toolu_1", description="Remove x")
        self.assertEqual((ask.kind, ask.tool, ask.call, ask.said), (drive.PERMISSION, "Bash", "toolu_1", "Remove x"))
        [allow] = lines(self.d.answer(ask, {"allow": True}))
        self.assertEqual(allow, {"type": "control_response", "response": {"subtype": "success", "request_id": "r1",
                                 "response": {"behavior": "allow", "updatedInput": {"command": "rm x"}}}})
        ask = self.asked("r2", "Bash", {"command": "rm y"})
        self.assertEqual(lines(self.d.answer(ask, {"allow": False, "text": "keep y"}))[0]["response"]["response"],
                         {"behavior": "deny", "message": "keep y"})
        ask = self.asked("r3", "Bash", {"command": "rm z"})
        self.assertEqual(lines(self.d.answer(ask, {"allow": False}))[0]["response"]["response"]["message"], DENIED)
        with self.assertRaises(AnswerError):
            self.d.answer(ask, {"yes": 1})

    def test_a_stand_in_of_its_machine_tools_is_asked_as_the_tool_it_stands_in_for(self):
        """With an executor (step 23) its Bash is the relay's stand-in, mcp__machine__Bash: shown as its own Bash."""
        ask = self.asked("r1", "mcp__machine__Bash", {"command": "ls"}, tool_use_id="toolu_2")
        self.assertEqual((ask.kind, ask.tool, ask.view["title"], ask.view["command"]),
                         (drive.PERMISSION, "mcp__machine__Bash", "Bash", "ls"))

    def test_a_question_is_answered_with_its_labels_or_the_reader_s_words(self):
        q = {"questions": [{"question": "Tea or coffee?", "header": "Drink", "multiSelect": False,
                            "options": [{"label": "Tea", "description": ""}, {"label": "Coffee", "description": ""}]},
                           {"question": "Which?", "header": "Pick", "multiSelect": True,
                            "options": [{"label": "A", "description": ""}, {"label": "B", "description": ""}]}]}
        ask = self.asked("r1", "AskUserQuestion", q, tool_use_id="toolu_9")
        self.assertEqual((ask.kind, ask.call, [x["question"] for x in ask.questions]),
                         (drive.QUESTION, "toolu_9", ["Tea or coffee?", "Which?"]))
        [got] = lines(self.d.answer(ask, {"answers": [{"options": [1]}, {"options": [0, 1]}]}))
        self.assertEqual(got["response"]["response"]["updatedInput"]["answers"],
                         {"Tea or coffee?": "Coffee", "Which?": "A, B"})
        [got] = lines(self.d.answer(ask, {"answers": [{"options": [], "text": "Water"}, {"options": [0]}]}))
        self.assertEqual(got["response"]["response"]["updatedInput"]["answers"]["Tea or coffee?"], "Water")

    def test_a_plan_approved_switches_its_permission_mode_or_is_sent_back(self):
        ask = self.asked("r1", "ExitPlanMode", {"plan": "1. do it"})
        self.assertEqual((ask.kind, ask.plan), (drive.PLAN, "1. do it"))
        allow, mode = lines(self.d.answer(ask, {"plan": "manual"}))
        self.assertEqual(allow["response"]["response"]["behavior"], "allow")
        self.assertEqual(mode["request"], {"subtype": "set_permission_mode", "mode": "default"})
        self.assertEqual(lines(self.d.answer(ask, {"plan": "change", "text": "smaller"}))[0]["response"]["response"],
                         {"behavior": "deny", "message": "smaller"})
        with self.assertRaises(AnswerError):
            self.d.answer(ask, {"plan": "change", "text": " "})

    def test_what_it_asked_is_settled_when_taken_back_or_with_the_turn_s_end(self):
        self.asked("r1", "Bash", {})
        self.asked("r2", "Bash", {})
        self.assertEqual(self.d.read({"type": "control_cancel_request", "request_id": "r1"}), [{drive.SETTLED: "r1"}])
        self.assertEqual(self.d.read({"type": "control_cancel_request", "request_id": "r1"}), [])
        got = self.d.read({"type": "result", "subtype": "success"})
        self.assertEqual(got[0], {drive.SETTLED: "r2"})

    def test_what_it_asks_is_recorded_by_itself_and_shown_as_its_tool_shows_the_call(self):
        ask = self.asked("r1", "Bash", {"command": "ls -la"}, tool_use_id="toolu_1")
        self.assertTrue(ask.recorded)                              # its hook (a permission), its record (a question)
        self.assertEqual((ask.view["title"], ask.view["command"]), ("Bash", "ls -la"))
        self.assertEqual(set(ask.as_row()), {"id", "kind", "tool", "call", "said", "input", "questions", "plan", "view",
                                             "at"})

    def test_a_request_nothing_answers_is_refused(self):
        got = written(self.d.read({"type": "control_request", "request_id": "e1",
                                   "request": {"subtype": "elicitation", "message": "?"}}))
        self.assertEqual(got[0]["response"]["subtype"], "error")
        self.assertEqual(got[0]["response"]["request_id"], "e1")


THREAD = "019a-thread"


class AppServerDriverTest(unittest.TestCase):
    def driver(self, resume=False, mode="auto", model="gpt-x"):
        d = harnesses.get("codex").headless_driver("s1" if not resume else THREAD, resume, model, mode, "/w")
        self.opened = lines(d.opening())
        return d

    def started(self, d):
        """The thread made: its id told, the held messages given."""
        return d.read({"id": self.opened[-1]["id"], "result": {"thread": {"id": THREAD}}})

    def test_its_app_server_is_opened_with_a_thread_of_its_model_and_permissions(self):
        h = harnesses.get("codex")
        args = h.headless_args("s1", model="gpt-x", permission_mode="auto", instructions="be brief", extra=("--enable", "x"))
        self.assertEqual(args, ["--enable", "x", "-c", "developer_instructions=" + json.dumps("be brief"),
                                "--enable", "default_mode_request_user_input", "app-server"])
        self.driver()
        self.assertEqual([x["method"] for x in self.opened], ["initialize", "initialized", "thread/start"])
        self.assertEqual(self.opened[0]["params"]["capabilities"], {"experimentalApi": True})
        self.assertNotIn("id", self.opened[1])                                         # a notification
        self.assertEqual(self.opened[2]["params"], {"cwd": "/w", "model": "gpt-x", "approvalPolicy": "on-request",
                                                    "approvalsReviewer": "auto_review", "sandbox": "workspace-write"})
        self.driver(resume=True)
        self.assertEqual(self.opened[-1]["params"]["threadId"], THREAD)
        self.driver(mode="manual")
        self.assertNotIn("approvalPolicy", self.opened[-1]["params"])

    def test_app_skills_register_before_thread_start_and_resume(self):
        for resume, response in (
            (False, {"result": {}}),
            (True, {"error": {"code": -32601, "message": "Method not found"}}),
        ):
            with self.subTest(resume=resume):
                d = harnesses.get("codex").headless_driver(THREAD, resume=resume, cwd="/w")
                d.skill_root = "/app-skills"
                opened = lines(d.opening())
                self.assertEqual([item["method"] for item in opened],
                                 ["initialize", "initialized", "skills/extraRoots/set"])
                self.assertEqual(opened[-1]["params"], {"extraRoots": ["/app-skills"]})
                [thread] = written(d.read({"id": opened[-1]["id"], **response}))
                self.assertEqual(thread["method"], "thread/resume" if resume else "thread/start")

    def test_a_message_waits_for_the_thread_then_starts_a_turn_and_the_next_steers_into_it(self):
        d = self.driver()
        self.assertEqual(d.message("one", 1), [])                                     # no thread yet
        got = self.started(d)
        self.assertEqual(got[0], {drive.SESSION: THREAD})
        [start] = written(got)
        self.assertEqual((start["method"], start["params"]),
                         ("turn/start", {"threadId": THREAD, "input": [{"type": "text", "text": "one"}]}))
        self.assertEqual(d.message("two", 2), [])                                     # the turn's id not known yet
        got = d.read({"id": start["id"], "result": {"turn": {"id": "t1"}}})
        self.assertEqual(got[:2], [{drive.TOOK: 1}, {drive.BEGAN: True}])
        [steer] = written(got)
        self.assertEqual((steer["method"], steer["params"]["expectedTurnId"]), ("turn/steer", "t1"))
        self.assertEqual(d.read({"id": steer["id"], "result": {"turnId": "t1"}}), [{drive.TOOK: 2}])
        self.assertEqual(d.read({"method": "turn/started", "params": {"turn": {"id": "t1"}}}), [])   # known already
        self.assertEqual(d.read({"method": "turn/completed", "params": {"turn": {"id": "t1", "status": "completed"}}}),
                         [{drive.ENDED: True, "stopped": False, "error": None}])
        [start] = lines(d.message("three", 3))
        self.assertEqual(start["method"], "turn/start")

    def test_a_steer_refused_as_the_turn_ends_becomes_the_next_turn(self):
        d = self.driver()
        self.started(d)
        [start] = lines(d.message("one", 1))
        d.read({"id": start["id"], "result": {"turn": {"id": "t1"}}})
        [steer] = lines(d.message("two", 2))
        self.assertEqual(d.read({"id": steer["id"], "error": {"message": "no active turn"}}), [])   # held
        self.assertEqual(d.message("three", 3), [])                                   # after it, in order
        got = d.read({"method": "turn/completed", "params": {"turn": {"id": "t1", "status": "completed"}}})
        [start] = written(got)
        self.assertEqual((start["method"], start["params"]["input"][0]["text"]), ("turn/start", "two"))
        got = d.read({"id": start["id"], "result": {"turn": {"id": "t2"}}})
        [steer] = written(got)
        self.assertEqual(steer["params"]["input"][0]["text"], "three")

    def test_an_interrupt_stops_the_turn_once_it_has_an_id(self):
        d = self.driver()
        self.started(d)
        self.assertEqual(d.interrupt(), [])
        [start] = lines(d.message("one", 1))
        self.assertEqual(d.interrupt(), [])                                           # no id yet: once it has one
        [stop] = written(d.read({"id": start["id"], "result": {"turn": {"id": "t1"}}}))
        self.assertEqual((stop["method"], stop["params"]), ("turn/interrupt", {"threadId": THREAD, "turnId": "t1"}))
        self.assertEqual(d.read({"method": "turn/completed", "params": {"turn": {"id": "t1", "status": "interrupted"}}}),
                         [{drive.ENDED: True, "stopped": True, "error": None}])
        [start] = lines(d.message("two", 2))
        d.read({"id": start["id"], "result": {"turn": {"id": "t2"}}})
        failed = {"id": "t2", "status": "failed", "error": {"message": "model_not_found"}}
        self.assertEqual(d.read({"method": "turn/completed", "params": {"turn": failed}}),
                         [{drive.ENDED: True, "stopped": False, "error": "model_not_found"}])

    def test_immediate_interrupt_is_not_held_for_the_next_known_turn(self):
        d = self.driver()
        self.started(d)
        [start] = lines(d.message("one", 1))
        self.assertEqual(d.interrupt(defer=False), [])
        self.assertFalse(d.stopping)
        got = d.read({"id": start["id"], "result": {"turn": {"id": "t1"}}})
        self.assertEqual(written(got), [])
        [stop] = lines(d.interrupt(defer=False))
        self.assertEqual((stop["method"], stop["params"]["turnId"]), ("turn/interrupt", "t1"))

    def test_its_approvals_and_questions_are_asked_and_answered(self):
        d = self.driver()
        [f] = d.read({"id": 7, "method": "item/commandExecution/requestApproval",
                      "params": {"itemId": "call_1", "command": "rm x", "reason": "cleanup", "turnId": "t1"}})
        ask = f[drive.ASK]
        self.assertEqual((ask.id, ask.kind, ask.tool, ask.call, ask.said), ("7", drive.PERMISSION, "shell", "call_1",
                                                                          "cleanup"))
        self.assertEqual(lines(d.answer(ask, {"allow": True})), [{"id": 7, "result": {"decision": "accept"}}])
        [f] = d.read({"id": 8, "method": "item/fileChange/requestApproval", "params": {"itemId": "c2"}})
        self.assertEqual(lines(d.answer(f[drive.ASK], {"allow": False})), [{"id": 8, "result": {"decision": "decline"}}])
        wanted = {"network": {"enabled": True}}
        [f] = d.read({"id": 9, "method": "item/permissions/requestApproval", "params": {"permissions": wanted}})
        self.assertEqual(lines(d.answer(f[drive.ASK], {"allow": True})),
                         [{"id": 9, "result": {"permissions": wanted, "scope": "turn"}}])
        questions = [{"id": "q1", "header": "Drink", "question": "Tea or coffee?",
                      "options": [{"label": "Tea", "description": ""}, {"label": "Coffee", "description": ""}]}]
        [f] = d.read({"id": 10, "method": "item/tool/requestUserInput",
                      "params": {"itemId": "call_2", "questions": questions, "isBlocking": True}})
        ask = f[drive.ASK]
        self.assertEqual((ask.kind, ask.call, ask.said), (drive.QUESTION, "call_2", "Tea or coffee?"))
        self.assertEqual(lines(d.answer(ask, {"answers": [{"options": [1]}]})),
                         [{"id": 10, "result": {"answers": {"q1": {"answers": ["Coffee"]}}}}])
        self.assertEqual(d.read({"method": "serverRequest/resolved", "params": {"requestId": 10}}), [])   # answered
        [f] = d.read({"id": 11, "method": "item/fileChange/requestApproval", "params": {}})
        self.assertEqual(d.read({"method": "serverRequest/resolved", "params": {"requestId": 11}}),
                         [{drive.SETTLED: "11"}])

    def test_an_approval_is_its_own_to_record_and_a_question_its_rollout_s(self):
        d = self.driver()
        [f] = d.read({"id": 7, "method": "item/commandExecution/requestApproval",
                      "params": {"itemId": "call_1", "command": "rm x", "turnId": "t1"}})
        ask = f[drive.ASK]
        self.assertFalse(ask.recorded)
        self.assertEqual(ask.asked("permission:k1"), {
            "call": "permission:k1", "kind": "permission", "tool": "shell", "said": "rm x",
            "input": {"command": "rm x"}, "view": ask.view, "tool_call": "call_1", "agent": None, "async": False,
            "turn": None})
        [f] = d.read({"id": 8, "method": "item/tool/requestUserInput", "params": {"itemId": "c2", "questions": []}})
        self.assertTrue(f[drive.ASK].recorded)

    def test_a_request_nothing_answers_is_declined_or_refused(self):
        d = self.driver()
        self.assertEqual(written(d.read({"id": 5, "method": "mcpServer/elicitation/request", "params": {}})),
                         [{"id": 5, "result": {"action": "decline"}}])
        for i, method in enumerate(("item/tool/call", "openai/form", "attestation/generate"), start=6):
            [refused] = written(d.read({"id": i, "method": method, "params": {}}))
            self.assertEqual((refused["id"], refused["error"]["code"]), (i, -32601))

    def test_a_thread_that_cannot_be_resumed_is_started_anew(self):
        d = self.driver(resume=True)
        [start] = written(d.read({"id": self.opened[-1]["id"], "error": {"message": "no rollout found"}}))
        self.assertEqual(start["method"], "thread/start")
        got = d.read({"id": start["id"], "result": {"thread": {"id": "019b-new"}}})
        self.assertEqual(got, [{drive.SESSION: "019b-new"}])

    def test_an_error_it_retries_is_not_told(self):
        d = self.driver()
        self.assertEqual(d.read({"method": "error", "params": {"error": {"message": "slow"}, "willRetry": True}}), [])
        self.assertEqual(d.read({"method": "error", "params": {"error": {"message": "gone"}, "willRetry": False}}),
                         [{drive.FAILED: "gone"}])

    def test_a_plan_it_proposes_is_answered_by_a_message(self):
        h = harnesses.get("codex")
        self.assertEqual(h.answer_message({"kind": "plan"}, {"plan": "implement"}), IMPLEMENT)
        self.assertEqual(h.answer_message({"kind": "plan"}, {"plan": "change", "text": "smaller"}), "smaller")
        self.assertIsNone(h.answer_message({"kind": "question"}, {}))
        self.assertIsNone(harnesses.get("claude").answer_message({"kind": "plan"}, {"plan": "auto"}))
        with self.assertRaises(AnswerError):
            h.answer_message({"kind": "plan"}, {"plan": "auto"})


class EscKeptTest(unittest.TestCase):
    """Claude Code run with no terminal keeps a message Esc stopped before its answer and sends it again with its next
    call (its terminal takes it back into its box): what its hook withdraws on a hang-up is withdrawn for its terminal's
    runs alone, told apart by their User-Agent (2.1.336's, as captured)."""

    HEADLESS = "claude-cli/2.1.336 (external, sdk-cli)"
    TERMINAL = "claude-cli/2.1.336 (external, cli)"

    def test_a_run_with_no_terminal_keeps_it(self):
        from lighthouse.agents.execution.harnesses.claude.hook import keeps_on_esc
        self.assertTrue(keeps_on_esc({"User-Agent": self.HEADLESS}))
        self.assertFalse(keeps_on_esc({"user-agent": self.TERMINAL}))
        self.assertFalse(keeps_on_esc({}))

    def test_its_hook_withdraws_for_its_terminal_alone(self):
        import asyncio
        import unittest.mock
        from lighthouse.agents.execution.harnesses.claude import hook as claude_hook
        from lighthouse.agents.execution.model_calls.hook import ProxyHook
        from lighthouse.agents.execution.model_calls.turn import HUNG_UP
        h = claude_hook.ClaudeHook.__new__(claude_hook.ClaudeHook)
        h.harness_ended = unittest.mock.AsyncMock(return_value=False)
        h.log, h.context = (lambda *_: None), None
        for agent, withdraws in ((self.HEADLESS, False), (self.TERMINAL, True)):
            with self.subTest(agent), \
                    unittest.mock.patch.object(claude_hook, "report_withdrawn",
                                               unittest.mock.AsyncMock(return_value=True)) as withdrew, \
                    unittest.mock.patch.object(ProxyHook, "failed", unittest.mock.AsyncMock()) as told:
                request = unittest.mock.Mock(headers={"User-Agent": agent}, state={})
                asyncio.run(h.failed(request, HUNG_UP, "hung up"))
                self.assertEqual(withdrew.await_count, 1 if withdraws else 0)
                self.assertEqual(told.await_args.args[-1], withdraws)        # the hang-up says whether it withdrew


class RecordedRunTest(unittest.TestCase):
    """Each driver played back against the run it drove on the installed harness: given the same messages, answers and
    interrupts, it writes what it wrote then, line for line, and reads the same facts from what the harness wrote."""

    def play(self, name, d, messages, choices):
        """The recorded run `name` played against driver `d`: (the facts it read, in order)."""
        with open(os.path.join(RUNS, name), encoding="utf-8") as fh:
            rows = [json.loads(x) for x in fh]
        ins = iter([r for r in rows if "in" in r])
        expected = lambda got: [next(ins)["in"] for _ in got]           # noqa: E731
        messages, choices = list(messages), list(choices)
        facts, asks, pending = [], [], []
        opening = lines(d.opening())
        self.assertEqual(opening, expected(opening))
        for r in rows:
            if "out" in r:
                got = d.read(r["out"])
                facts += [f for f in got if drive.WRITE not in f]
                asks += [f[drive.ASK] for f in got if drive.ASK in f]
                pending += [json.loads(f[drive.WRITE]) for f in got if drive.WRITE in f]
                continue
            why = r["why"]
            if why == "opening":
                continue
            if why == "driver":                         # a write the driver itself said to make, when it read a line
                self.assertEqual(r["in"], pending.pop(0))
                continue
            if why in ("message", "steer"):
                text, key = messages.pop(0)
                out = lines(d.message(text, key))
            elif why == "answer":
                out = lines(d.answer(asks.pop(0), choices.pop(0)))
            else:
                out = lines(d.interrupt())
            self.assertEqual(out[:1], [r["in"]], why)            # the first of what it writes: this one
            pending += out[1:]                                  # any more: the rows after, as the driver's
        self.assertEqual((messages, choices, asks, pending), ([], [], [], []))
        return facts

    @staticmethod
    def kinds(facts):
        """Each fact in short: its kind, with what tells one apart (a message's key, an ask's kind, how a turn ended)."""
        out = []
        for f in facts:
            if drive.TOOK in f:
                out.append((drive.TOOK, f[drive.TOOK]))
            elif drive.ASK in f:
                out.append((drive.ASK, f[drive.ASK].kind))
            elif drive.ENDED in f:
                out.append((drive.ENDED, f["stopped"], f["error"]))
            else:
                out.append(next(iter(f)))
        return out

    def test_claude_code_2_1_336(self):
        d = harnesses.get("claude").headless_driver("s1")
        no = {"allow": False, "text": "The user said no. Do not try again; just say done."}
        facts = self.play("claude-2.1.336.jsonl", d, [
            ("Run this exact shell command with the Bash tool: touch probe.txt -- then say done.", 1),
            ("Use the AskUserQuestion tool to ask me whether I prefer tea or coffee (two options). "
             "Then tell me my answer in one word.", 2),
            ("Run this exact Bash command and then say finished: "
             "python3 -c 'import time; [time.sleep(1) for _ in range(40)]'", 3),
            ("Say ok.", 4)], [no, {"answers": [{"options": [1]}]}, {"allow": True}])
        self.assertEqual(self.kinds(facts), [
            drive.BEGAN, (drive.TOOK, 1), (drive.ASK, drive.PERMISSION), (drive.ENDED, False, None),
            drive.BEGAN, (drive.TOOK, 2), (drive.ASK, drive.QUESTION), (drive.ENDED, False, None),
            drive.BEGAN, (drive.TOOK, 3), (drive.ASK, drive.PERMISSION), (drive.ENDED, True, None),
            drive.BEGAN, (drive.TOOK, 4), (drive.ENDED, False, None)])

    def test_codex_0_169_1(self):
        d = harnesses.get("codex").headless_driver("s1", cwd="/work")
        d.permissions = {"approvalPolicy": "untrusted", "sandbox": "workspace-write"}     # as it was driven: asked
        facts = self.play("codex-0.169.1.jsonl", d, [
            ("Create an empty file named probe.txt here with the shell command `touch probe.txt`. If you cannot, just "
             "say so.", 1),
            ("Use your request_user_input tool to ask me whether I prefer tea or coffee (two options), then tell me "
             "my answer in one word. If you have no such tool, say 'no tool'.", 2),
            ("Run this exact shell command and then say finished: "
             "python3 -c 'import time; [time.sleep(1) for _ in range(40)]'", 3),
            ("Also, when you are done, say the word banana.", 103),
            ("Say ok.", 4)], [{"allow": False}, {"answers": [{"options": [1]}]}, {"allow": True}])
        self.assertEqual(self.kinds([f for f in facts if drive.SETTLED not in f]), [
            drive.SESSION,
            (drive.TOOK, 1), drive.BEGAN, (drive.ASK, drive.PERMISSION), (drive.ENDED, False, None),
            (drive.TOOK, 2), drive.BEGAN, (drive.ASK, drive.QUESTION), (drive.ENDED, False, None),
            (drive.TOOK, 3), drive.BEGAN, (drive.ASK, drive.PERMISSION), (drive.TOOK, 103), (drive.ENDED, True, None),
            (drive.TOOK, 4), drive.BEGAN, (drive.ENDED, False, None)])


if __name__ == "__main__":
    unittest.main()
