"""What the platform makes of the antigravity harness's events: Antigravity's CLI (agy) on its Gemini API route, its
calls and results drawn, its notes and command labels, what it asks answered by its own dialog. The shapes are agy
1.4.12's, from a live run, trimmed. ag's own tests of the harness (harness_kit's reading, its adaptor, its hook) are
ag's own suite's (tests/context/test_antigravity.py)."""

import json
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import _suite_home  # noqa: E402,F401 - the suite's home, never the user's, before anything reads one
from lighthouse.agents.execution import harnesses  # noqa: E402
from lighthouse.agents.execution.harnesses import Action, CallKind, Kind  # noqa: E402
from lighthouse.agents.execution.harnesses.launching import LaunchError  # noqa: E402
from lighthouse.agents.execution.harnesses.agy.adaptor import AntigravityAdaptor  # noqa: E402
from lighthouse.agents.execution.harnesses.agy.adaptor import ag_message  # noqa: E402
from lighthouse.agents.execution.harnesses.agy.launcher import instructions_of, session_args  # noqa: E402
from lighthouse.agents.execution.model_calls.trace import response_of, streamed_of  # noqa: E402

AGY = harnesses.get("antigravity")
CONVERSATION = "73dbf702-17a8-4782-a076-b522c70d64ff"
SYSTEM = ("<identity>\nYou are Antigravity.\n</identity>\n<user_information>\nThe USER's OS version is linux.\n"
          "Command Working Directory: /work/here\nConversation ID: " + CONVERSATION + "\n</user_information>")
TURN_PATH = "/v1beta/models/gemini-3.1-pro-preview:streamGenerateContent?alt=sse"
USER = {"role": "user", "parts": [{"text": "<USER_REQUEST>\nCreate hello.txt\n</USER_REQUEST>\n<ADDITIONAL_METADATA>\n"
                                           "The current local time is: 2026-10-30T21:11:42-04:00.\n</ADDITIONAL_METADATA>"}]}
CALL = {"role": "model", "parts": [{"functionCall": {"args": {"Content": "hi", "Path": "/work/here/hello.txt"},
                                                     "id": "call_1047612", "name": "write_file"},
                                    "thoughtSignature": "EqEDCp4D"}]}
RESULT = {"role": "model", "parts": [{"functionResponse": {"id": "call_1047612", "name": "write_file",
                                                           "response": {"output": "Created file."}}}]}
DENIED = {"role": "model", "parts": [{"functionResponse": {"id": "call_2476", "name": "run_command",
                                                           "response": {"error": "permission check failed"}}}]}
NOTICE = {"role": "user", "parts": [{"text": "The following is a <SYSTEM_MESSAGE> not actually sent by the user. It is "
                                             "provided by the system as important information to pay attention to.\n\n"
                                             "<SYSTEM_MESSAGE>\n[Message] sender=system\n</SYSTEM_MESSAGE>"}]}


def body(contents, system=SYSTEM):
    return {"contents": contents, "systemInstruction": {"parts": [{"text": system}]}, "tools": []}


def sse(*chunks):
    return "".join("data: " + json.dumps(c) + "\r\n\r\n" for c in chunks).encode()


def chunk(*parts, finish=None, usage=None):
    out = {"candidates": [{"content": {"role": "model", "parts": list(parts)}, "index": 0}], "responseId": "r1"}
    if finish:
        out["candidates"][0]["finishReason"] = finish
    if usage:
        out["usageMetadata"] = usage
    return out


PARENT = CONVERSATION
CHILD = "483a8f62-a915-44c3-aa25-f0022e60ea6b"
SUB_SYSTEM = (SYSTEM.replace(CONVERSATION, CHILD) + '\n<subagent_reminder>\nYou are running as a subagent, invoked by a '
              f'caller agent (name: "parent", id: "{PARENT}"). You MUST use send_message to communicate all results.'
              '\n</subagent_reminder>')
ASK = {"role": "model", "parts": [{"functionCall": {"name": "ask_question", "id": "call_356537", "args": {"questions": [
    {"is_multi_select": False, "question": "Which color do you like?", "options": ["(Recommended) Red", "Blue"]},
    {"is_multi_select": True, "question": "Which pets do you have?", "options": ["(Recommended) Cat", "Dog", "Fish"]}]}}}]}
ANSWERED = {"role": "model", "parts": [{"functionResponse": {"id": "call_356537", "name": "ask_question", "response": {
    "output": "Created At: 2026-10-31T16:35:06-07:00\nCompleted At: 2026-10-31T16:35:33-07:00\nA1: Blue\nA2: (Recommended) Cat, Fish"}}}]}
RUN = {"role": "model", "parts": [{"functionCall": {"name": "run_command", "id": "call_9", "args": {
    "CommandLine": "sleep 25", "WaitMsBeforeAsync": 100, "toolSummary": "Wait 25 s"}}}]}
TASK = f"{PARENT}/task-18"
BACKGROUNDED = {"role": "model", "parts": [{"functionResponse": {"id": "call_9", "name": "run_command", "response": {
    "output": f"Created At: 2026-10-31T16:36:58-07:00\nTool is running as a background task with task id: {TASK}\n"
              "Task Description: sleep 25\nTask logs are available at: file:///home/u/.gemini/antigravity-cli/brain/"
              f"{PARENT}/.system_generated/tasks/task-18.log\nYOU MUST TAKE ONE OF THE FOLLOWING TWO ACTIONS"}}}]}


def system_message(sender, content):
    return {"role": "user", "parts": [{"text": "The following is a <SYSTEM_MESSAGE> not actually sent by the user. It is "
                                               "provided by the system as important information to pay attention to.\n\n"
                                               f"<SYSTEM_MESSAGE>\n[Message] timestamp=2026-10-31T23:37:36Z sender={sender} "
                                               f"priority=MESSAGE_PRIORITY_HIGH content={content}\n</SYSTEM_MESSAGE>"}]}


FINISHED = system_message(TASK, f'Task id "{TASK}" finished with result:\nCommand exited with code 0.\n\nNo output.')
INVOKE = {"role": "model", "parts": [{"functionCall": {"name": "invoke_subagent", "id": "call_243119", "args": {
    "Role": "Math Calculator", "TypeName": "self", "Prompt": "Calculate 17 times 23."}}}]}
SPAWNED = {"role": "model", "parts": [{"functionResponse": {"id": "call_243119", "name": "invoke_subagent", "response": {
    "output": 'Created At: x\nCompleted At: x\nCreated the following subagent:\n{\n  "conversationId":  "' + CHILD
              + '",\n  "logAbsoluteUri":  "file:///home/u/.gemini/antigravity-cli/brain/' + CHILD
              + '/.system_generated/logs/transcript.jsonl",\n  "workspaceUris":  [\n    "file:///work/here"\n  ]\n}\nThe s'}}}]}
REPORT = system_message(CHILD, "The numerical answer is 391.")
SUMMARY_PROMPT = {"role": "user", "parts": [{"text": "You have been working on the task described above but have not yet "
                                                     "completed\nit. Write a continuation summary that will allow you ..."}]}
COMPACT = {"role": "user", "parts": [{"text": "<USER_REQUEST>\n/compact\n</USER_REQUEST>\n<ADDITIONAL_METADATA>\nx\n"
                                              "</ADDITIONAL_METADATA>"}]}
SUMMARY = {"role": "user", "parts": [{"text": "<CONTEXT_SUMMARY>\nThe following is a summary of the conversation ..."}]}


def agy_screen(box_row, cursor=True):
    """agy's screen as its message box shows (its prompt row between two rules), the cursor in it or hidden."""
    from lighthouse.utils.terminal.screen import Screen
    screen = Screen(60, 8)
    rule_ = "─" * 60
    rows = ["  Antigravity CLI 1.4.12", "> earlier message", "  answer", rule_, box_row, rule_, "? for shortcuts"]
    screen.feed(("\r\n".join(rows) + f"\x1b[5;{len(box_row) + 1}H" + ("" if cursor else "\x1b[?25l")).encode())
    return screen


def varint(n):
    out = b""
    while True:
        b, n = n & 0x7f, n >> 7
        out += bytes([b | (0x80 if n else 0)])
        if not n:
            return out


def pb(*fields):
    """A protobuf message of (number, value) fields: an int a varint, bytes or str length-delimited."""
    out = b""
    for n, v in fields:
        if isinstance(v, int):
            out += varint(n << 3) + varint(v)
        else:
            v = v.encode() if isinstance(v, str) else v
            out += varint(n << 3 | 2) + varint(len(v)) + v
    return out


class PlatformTest(unittest.TestCase):
    """What the platform makes of agy's events: Chat's parts, its notes and command labels, what it answers with."""

    def test_its_calls_and_results_drawn(self):
        from lighthouse.agents.knowledge.history import parts as view_parts
        [call] = view_parts.parts("tool_call", json.dumps(RUN), None, harness="antigravity")
        self.assertEqual({k: call[k] for k in ("kind", "id", "name", "input")},
                         {"kind": "call", "id": "call_9", "name": "run_command", "input": RUN["parts"][0]["functionCall"]["args"]})
        self.assertEqual((call["action"], call["view"]["shape"], call["view"]["title"]), ("shell", "shell", "Bash"))
        got = view_parts.parts("tool_output", json.dumps(BACKGROUNDED), None, harness="antigravity")
        self.assertEqual((got[0]["kind"], got[0]["id"], got[0]["error"]), ("result", "call_9", False))
        thought = {"role": "model", "parts": [{"text": "hmm", "thought": True}]}
        self.assertEqual(view_parts.parts("agent_reasoning", json.dumps(thought), None, harness="antigravity"),
                         [{"kind": "thinking", "text": "hmm"}])

    def test_a_subagents_message_a_report_and_its_calls_labelled(self):
        from lighthouse.agents.execution.harnesses import Kind
        from lighthouse.agents.knowledge.history import parts as view_parts
        from lighthouse.agents.knowledge.history import calls as readings
        note = lambda event: view_parts.parts("context", json.dumps(event), None, None, "antigravity")[0]   # noqa: E731
        said = note(REPORT)["said"]                     # (Chat's view shows a report by this: its backend's `note`)
        self.assertEqual((said["kind"], said["detail"]["from"], said["detail"]["text"]),
                         (Kind.AGENT_REPORT, CHILD, "The numerical answer is 391."))
        self.assertNotEqual((note(FINISHED).get("said") or {}).get("kind"), Kind.AGENT_REPORT)   # a task's notice
        call = lambda event: view_parts.parts("tool_call", json.dumps(event), None, None, "antigravity")[0]   # noqa: E731
        self.assertEqual(readings.label(call(INVOKE), ""), "Agent Math Calculator")
        self.assertEqual(readings.label(call(ASK), ""), "Ask: Which color do you like? + 1 more")

    def test_what_it_asks_is_answered_by_its_own_dialog(self):
        from lighthouse.agents.knowledge.state import status as view_status
        from lighthouse.agents.execution.runtime import answers  # noqa: F401
        import typed_asks
        ask = view_status.ask_view({"kind": "question", "call": "c", **AGY.read(AGY.items([ASK]))[0].tool.ask}, "antigravity")
        self.assertEqual(ask["harness"], "antigravity")
        self.assertEqual(typed_asks.expected(ask, {"answers": [{"options": [1]}, {"options": [0]}]}),
                         ["A1: Blue", "A2: (Recommended) Cat"])
        self.assertFalse(harnesses.get("antigravity").record_ends_turns)   # its record's stops read as Claude Code's


if __name__ == "__main__":
    unittest.main()
