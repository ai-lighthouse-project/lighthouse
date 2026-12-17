"""A message to the user before a turn's last one, through the platform's chat_say (lighthouse/agents/model/message_types.py):
its call read as the agent's message, its type the call's -- in knowledge's parts.py for every harness, the events'
page without its result, the context policies' reading of a turn -- and what a turn keeps of its messages: its
persistent ones and its last where that gave no type (its reply). A Codex code-mode script's chat_say call (as one was
recorded live: Codex 0.169.1, gpt-6-luna) the same, the script's command row without it; and what a harness whose model
is not shown the tools one by one is told at launch (launch.py's `told_of_tools`). The platform's side (the tool, its
answer, what agents are told) is held by lighthouse/platform/test/agent_tools.test.ts."""
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import _suite_home  # noqa: E402,F401 - the suite's home, never the user's, before anything reads one
from lighthouse.agents.context.policies.toolkit import segmentation, summarize
from lighthouse.agents.context.policies.toolkit.history import Entry, Turn
from lighthouse.agents.execution import harnesses
from lighthouse.agents.execution.harnesses import contract
from lighthouse.agents.execution.runtime import launch
from lighthouse.agents.knowledge.history import calls, events, group as group_history
from lighthouse.agents.knowledge.history.parts import parts
from lighthouse.agents.model.agent import Agent, GroupId
from lighthouse.agents.protocols.agent_api import Contributions, ToolServer
from lighthouse.agents.model.message_types import PERSISTENT_MESSAGE, PROGRESS_UPDATE, kept, said, said_in
from lighthouse.agents.service import listing
import test_platform_files as files_test  # noqa: E402 - its group of a test's own, its events

NAME = "mcp__ag-apps__chat_say"
FOUND = {"text": "Found it: the relay drops the marker.", "type": PERSISTENT_MESSAGE}


def say(cid, text, typed, name=NAME):
    return files_test.call(cid, name, {"text": text, "type": typed})


class SaidTest(unittest.TestCase):
    def test_a_call_of_chat_say_after_any_prefix_with_a_type_and_words(self):
        for name in ("chat_say", NAME, "ag-apps.chat_say", "ag-apps/chat_say"):
            self.assertEqual(said(name, FOUND), (PERSISTENT_MESSAGE, FOUND["text"]), name)
        self.assertEqual(said(NAME, json.dumps({"text": "Looking.", "type": PROGRESS_UPDATE})), (PROGRESS_UPDATE, "Looking."))
        for name, given in ((NAME, {"text": "x", "type": "final"}), (NAME, {"text": "  ", "type": PERSISTENT_MESSAGE}),
                            (NAME, {"type": PERSISTENT_MESSAGE}), (NAME, "not json"), (NAME, ["x"]),
                            ("mcp__ag-apps__actors_send", FOUND), ("say", FOUND), ("chat_says", FOUND)):
            self.assertIsNone(said(name, given), (name, given))

    def test_as_the_logs_readable_text_writes_a_call(self):
        self.assertEqual(said_in(f"{NAME}({json.dumps(FOUND)})"), (PERSISTENT_MESSAGE, FOUND["text"]))
        self.assertEqual(said_in(f"chat_say({json.dumps({'text': 'a (b)', 'type': PROGRESS_UPDATE})})"), (PROGRESS_UPDATE, "a (b)"))
        for text in ("Bash({\"command\": \"ls\"})", "chat_say", "I said chat_say({})", None, ""):
            self.assertIsNone(said_in(text), text)


class KeptTest(unittest.TestCase):
    def test_its_persistent_messages_and_its_last_where_that_gave_no_type(self):
        P, U = PERSISTENT_MESSAGE, PROGRESS_UPDATE
        self.assertEqual(kept([(U, "a"), (P, "X"), (None, "b"), (U, "c"), (None, "Done.")]), ["X", "Done."])
        self.assertEqual(kept([(None, "a"), (None, "b")]), ["b"])            # (a: plain text before the last folds)
        self.assertEqual(kept([(P, "X"), (U, "c")]), ["X"])                  # (b: a chat_say last keeps its type)
        self.assertEqual(kept([(U, "a"), (U, "b")]), [])
        self.assertEqual(kept([(P, "X"), (P, "Y")]), ["X", "Y"])
        self.assertEqual(kept([]), [])


class PartsTest(unittest.TestCase):
    def test_a_chat_say_call_is_the_agents_message_with_its_type_whatever_its_harness(self):
        want = [{"kind": "text", "role": "assistant", "text": FOUND["text"], "message_type": PERSISTENT_MESSAGE, "id": "s1"}]
        claude = json.dumps({"role": "assistant", "content": [{"type": "tool_use", "id": "s1", "name": NAME, "input": FOUND}]})
        self.assertEqual(parts("tool_call", claude, None, harness="claude"), want)
        codex = json.dumps({"type": "function_call", "call_id": "s1", "name": NAME, "arguments": json.dumps(FOUND)})
        self.assertEqual(parts("tool_call", codex, None, harness="codex"), want)
        pi = json.dumps({"role": "assistant", "content": [{"type": "tool_use", "id": "s1", "name": NAME, "input": FOUND}]})
        self.assertEqual(parts("tool_call", pi, None, harness="pi"), want)        # (a format no rules read: its blocks)

    def test_a_call_the_platform_refuses_stays_a_call(self):
        bad = json.dumps({"role": "assistant", "content": [{"type": "tool_use", "id": "s2", "name": NAME,
                                                             "input": {"text": "x", "type": "final"}}]})
        got = parts("tool_call", bad, None, harness="claude")
        self.assertEqual([(p["kind"], p["name"]) for p in got], [("call", NAME)])


class EventsTest(unittest.TestCase):
    """The events' page Chat's backend reads: a chat_say call a message of the agent's, its "Shown." left out."""

    setUp = files_test.FilesTest.setUp
    add = files_test.FilesTest.add

    def page(self, channel):
        return events.events(GroupId("g"), channel).to_dict()["events"]

    def test_its_call_reads_as_the_message_and_its_result_is_left_out(self):
        self.add(("model_call", {"kind": "turn", "harness": "claude"}), files_test.asked("fix it"),
                 say("s1", FOUND["text"], PERSISTENT_MESSAGE), files_test.call("b1", "Bash", {"command": "ls"}),
                 files_test.result("s1", "Shown."), files_test.result("b1", "a.py"),
                 say("s2", "Running the tests.", PROGRESS_UPDATE), files_test.result("s2", "Shown."),
                 files_test.said("Fixed."), channel="c2")
        got = [(p["kind"], p.get("text") if p["kind"] != "call" else p["name"], p.get("message_type"))
               for e in self.page("c2") for p in e["parts"] if e["type"] != "user_message"]
        self.assertEqual(got, [("text", FOUND["text"], PERSISTENT_MESSAGE), ("call", "Bash", None),
                               ("result", "a.py", None), ("text", "Running the tests.", PROGRESS_UPDATE),
                               ("text", "Fixed.", None)])

    def test_a_result_on_a_later_page_than_its_call_is_left_out_too(self):
        self.add(("model_call", {"kind": "turn", "harness": "claude"}), files_test.asked("fix it"),
                 say("s3", "Looking.", PROGRESS_UPDATE), channel="c3")
        first = self.page("c3")
        events._CALLS.clear()                        # (a page read later, its calls kept nowhere: found in the log)
        self.add(files_test.result("s3", "Shown."), channel="c3")
        after = events.events(GroupId("g"), "c3", after=first[-1]["row"]).to_dict()["events"]
        self.assertEqual([p for e in after for p in e["parts"]], [])

    def test_the_latest_turns_words_are_what_it_keeps(self):
        self.add(("model_call", {"kind": "turn", "harness": "claude"}), files_test.asked("fix it"),
                 say("s1", "Found it.", PERSISTENT_MESSAGE), files_test.result("s1", "Shown."),
                 say("s2", "Testing.", PROGRESS_UPDATE), files_test.result("s2", "Shown."),
                 files_test.said("Fixed and tested."), channel="c4")
        self.assertEqual(listing.latest(GroupId("g"), "c4", "").said, "Found it.\n\nFixed and tested.")
        self.add(("model_call", {"kind": "turn", "harness": "claude"}), files_test.asked("go on"),
                 files_test.said("Plain words before."), say("s3", "Still going.", PROGRESS_UPDATE),
                 files_test.result("s3", "Shown."), channel="c5")
        self.assertEqual(listing.latest(GroupId("g"), "c5", "").said, "Still going.")   # (nothing kept: its last)

    def test_the_groups_feed_shows_its_words_not_the_call(self):
        self.add(("model_call", {"kind": "turn", "harness": "claude"}), files_test.asked("fix it"),
                 say("s1", "Found  it.\nThe relay.", PERSISTENT_MESSAGE), channel="c6")
        got = [e["text"] for e in group_history.events(GroupId("g"), "c6")["events"] if e["type"] == "tool_call"]
        self.assertEqual(got, ["Found it. The relay."])


def entry(row, type_, text, is_user=False):
    return Entry(row_id=row, type=type_, text=text, payload=None, tokens=1, is_user=is_user)


class PoliciesTest(unittest.TestCase):
    def turn(self, *items):
        return Turn(index=1, entries=[entry(1, "user_message", "fix it", True),
                                      *(entry(2 + i, typ, t) for i, (typ, t) in enumerate(items))])

    def test_segmentation_reads_a_chat_say_call_as_a_message_and_not_as_a_call(self):
        found = ("tool_call", f"{NAME}({json.dumps(FOUND)})")
        got = segmentation.render_turn(self.turn(("agent_message", "Plain first."), found,
                                                 ("tool_call", 'Bash({"command": "ls"})'), ("tool_output", "a.py"),
                                                 ("agent_message", "Done.")))
        self.assertIn(f"AGENT: {FOUND['text']}\n\nDone.", got)
        self.assertNotIn("Plain first.", got)
        self.assertIn("(1 tool call)", got)

    def test_summarizing_sees_its_words_as_the_agents(self):
        got = summarize.render_turn_full(self.turn(("tool_call", f"{NAME}({json.dumps(FOUND)})"), ("tool_output", "Shown.")))
        self.assertIn(f"AGENT: {FOUND['text']}", got)
        self.assertNotIn("[tool call]", got)


#: A code-mode script as Codex 0.169.1 (gpt-6-luna) sent it live, told to call chat_say: its call and its result
SCRIPT = ("const a = await tools.mcp__ag_apps__chat_say({text:\"Checking the folder again.\", type:\"progress_update\"});\n"
          "const b = await tools.exec_command({cmd:\"ls\", workdir:\"/w\"});\ntext(JSON.stringify({chat:a, ls:b.output}));\n")
SCRIPT_OUT = [{"type": "input_text", "text": "Script completed\nWall time 0.3 seconds\nOutput:\n"},
              {"type": "input_text", "text": '{"chat":{"content":[{"type":"text","text":"Shown."}],"isError":false},"ls":"b.txt\\n"}'}]
#: One whose only call is chat_say
SAID_ONLY = "await tools.mcp__ag_apps__chat_say({text:\"Found it.\", type:\"persistent_message\"});\n"


def script(cid, source):
    return ("tool_call", {"type": "custom_tool_call", "call_id": cid, "name": "exec", "input": source, "status": "completed"})


def script_out(cid, output):
    return ("tool_output", {"type": "custom_tool_call_output", "call_id": cid, "output": output})


class CodexScriptTest(unittest.TestCase):
    """A chat_say call a Codex code-mode script makes: the agent's message, before the script's call, which no longer
    lists it; a script that only said, its messages alone -- in the parts, the events' page, its command rows."""

    setUp = files_test.FilesTest.setUp
    add = files_test.FilesTest.add

    def test_its_parts_a_typed_text_before_the_script_that_keeps_its_other_calls(self):
        got = parts("tool_call", json.dumps(script("x1", SCRIPT)[1]), None, harness="codex")
        self.assertEqual([(p["kind"], p.get("message_type"), p.get("text")) for p in got],
                         [("text", PROGRESS_UPDATE, "Checking the folder again."), ("call", None, None)])
        self.assertNotIn("id", got[0])
        self.assertEqual([(c["name"], c["view"]["shape"]) for c in got[1]["calls"]], [("exec_command", "shell")])
        only = parts("tool_call", json.dumps(script("x2", SAID_ONLY)[1]), None, harness="codex")
        self.assertEqual(only, [{"kind": "text", "role": "assistant", "text": "Found it.", "message_type": PERSISTENT_MESSAGE,
                                 "id": "x2"}])

    def test_the_page_its_command_rows_and_the_feed(self):
        self.add(("model_call", {"kind": "turn", "harness": "codex"}), files_test.asked("look"),
                 script("x1", SCRIPT), script_out("x1", SCRIPT_OUT), script("x2", SAID_ONLY),
                 script_out("x2", [{"type": "input_text", "text": "Script completed\nWall time 0.1 seconds\nOutput:\n"}]),
                 files_test.said("One file: b.txt."), channel="x")
        page = events.events(GroupId("g"), "x").to_dict()["events"]
        got = [(p["kind"], p.get("message_type"), p.get("text") if p["kind"] != "call" else p["name"])
               for e in page for p in e["parts"] if e["type"] != "user_message"]
        self.assertEqual(got, [("text", PROGRESS_UPDATE, "Checking the folder again."), ("call", None, "exec"),
                               ("result", None, got[2][2]), ("text", PERSISTENT_MESSAGE, "Found it."),
                               ("text", None, "One file: b.txt.")])      # (the second script's result left out)
        call = next(p for e in page for p in e["parts"] if p["kind"] == "call")
        result = next(p for e in page for p in e["parts"] if p["kind"] == "result")
        rows = calls.opened(harnesses.get("codex"), call, result)
        self.assertEqual([(q["name"], q["view"].get("shape"), q["input"]) for q, _ in rows],
                         [("exec_command", "shell", {"cmd": "ls", "workdir": "/w"})])
        self.assertEqual([(q["id"], r["text"], r.get("own")) for q, r in rows], [("x1#2", "b.txt\n", None)])  # ls's
        # own output, at its key of what the script printed (`{chat: a, ls: b.output}`): its id the one after chat_say's
        self.assertEqual(listing.latest(GroupId("g"), "x", "").said, "Found it.\n\nOne file: b.txt.")
        feed = [e["text"] for e in group_history.events(GroupId("g"), "x")["events"] if e["type"] == "tool_call"]
        self.assertEqual(feed[1], "Found it.")
        self.assertTrue(feed[0].startswith("Checking the folder again."), feed[0])


class ToldTest(unittest.TestCase):
    """What an agent is told of chat_say at launch where its model is not shown the tool (the harness contract's 7)."""

    def test_codex_is_told_the_rule_by_the_name_its_scripts_call_it_claude_code_nothing(self):
        self.assertGreaterEqual(int(contract.VERSION), 7)          # (its `model_tool_name`: 7's; the pin is
                                                                    # test_headless_drivers.py's)
        codex, claude = harnesses.get("codex"), harnesses.get("claude")
        self.assertEqual(codex.model_tool_name("ag-apps", "chat_say"), "tools.mcp__ag_apps__chat_say")
        self.assertIsNone(claude.model_tool_name("ag-apps", "chat_say"))
        words = launch.told_of_tools(codex, ["ag-apps"])
        self.assertIn("`tools.mcp__ag_apps__chat_say({text, type})`", words)
        for typed in (PERSISTENT_MESSAGE, PROGRESS_UPDATE):
            self.assertIn(f'"{typed}"', words)
        self.assertEqual(launch.told_of_tools(claude, ["ag-apps"]), "")
        self.assertEqual(launch.told_of_tools(codex, []), "")

        class Six:                                           # a harness written to 6: no model_tool_name
            pass
        self.assertEqual(launch.told_of_tools(Six(), ["ag-apps"]), "")

    def test_a_codex_actor_gets_it_among_its_developer_instructions_a_role_its_own_words_alone(self):
        given = Contributions(tools=[ToolServer("ag-apps", "http://127.0.0.1:9/mcp/c1")], hooks=[], instructions="")
        actor = Agent.from_session({"session_id": "c1", "gatherer": "g", "harness": "codex"})
        args = launch.contributed_args(given, actor)
        told = [a for a in args if a.startswith("developer_instructions=")]
        self.assertEqual(len(told), 1)
        self.assertEqual(json.loads(told[0].split("=", 1)[1]), launch.told_of_tools(harnesses.get("codex"), ["ag-apps"]))
        with_words = launch.contributed_args(Contributions(tools=given.tools, hooks=[], instructions="Use book."), actor)
        both = json.loads(next(a for a in with_words if a.startswith("developer_instructions=")).split("=", 1)[1])
        self.assertTrue(both.startswith("Use book.\n\n") and "tools.mcp__ag_apps__chat_say" in both, both)
        self.assertFalse(any(a.startswith("developer_instructions=") for a in launch.contributed_args(given, actor, own=True)))
        claude = Agent.from_session({"session_id": "c1", "gatherer": "g", "harness": "claude"})
        self.assertFalse(any("chat_say({text" in a for a in launch.contributed_args(given, claude)))


if __name__ == "__main__":
    unittest.main()
