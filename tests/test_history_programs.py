"""A lighthouse_exec program's run as the history reader pairs it with its call (DESIGN.md, "Step 33", 7;
lighthouse/agents/knowledge/history/programs.py, events.py's `_read`): the platform's records of it (exec_call, exec_ended:
lighthouse/platform/src/agents/exec.ts, whose own test is lighthouse/platform/test/exec.test.ts) read at the call's result --
its calls, each with its own result, as a Codex script's are, in Chat's commands (its backend: chat_backend.py), each
saying which program it is of (its row: its line, its code, what it printed); its chat_say calls commands in their
place, and the agent's messages, after them all, once, not again where the agent repeats one itself. Direct native slots can identify a run. Legacy rows and Code Mode wrappers retain their own outputs."""
import hashlib
import json
import os
import sqlite3
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import _suite_home  # noqa: E402,F401 - the suite's home, never the user's, before anything reads one
from lighthouse.agents.knowledge.history import events, programs, turn_files
from lighthouse.agents.model.agent import GroupId
from lighthouse.agents.model.message_types import PERSISTENT_MESSAGE, PROGRESS_UPDATE
import chat_backend  # noqa: E402
import test_platform_files as files_test  # noqa: E402 - its group of a test's own, its events

EXEC = "mcp__ag-apps__lighthouse_exec"
CODE = "n = lighthouse.machine.run(command='grep -c TODO a.py')['output']\nlighthouse.app('notes').add(page='TODOs', markdown=n)\nprint(n)"


def run_records(run, code, calls, ok=True):
    """A run's records as the platform writes them: each call {tool, kind, short, input, ok, output}, then its end."""
    out = [("exec_call", {"run": run, "n": n, "took": 0.01, **c}) for n, c in enumerate(calls, 1)]
    out.append(("exec_ended", {"run": run, "code_sha256": hashlib.sha256(code.encode("utf-8")).hexdigest(), "ok": ok,
                               "exit": 0 if ok else 1, "took": 0.2, "calls": len(calls)}))
    return out


RUN_ONE = "00000000-0000-4000-8000-000000000001"
RUN_TWO = "00000000-0000-4000-8000-000000000002"


def native_records(run, slot, code, calls, ok=True):
    events = run_records(run, code, calls, ok)
    events[-1][1]["native_call"] = {"harness": "claude", "call_id": slot}
    return events


def grep(output="2\n"):
    return {"tool": "executor_run", "kind": "machine", "short": "run", "input": {"command": "grep -c TODO a.py"},
            "ok": True, "output": json.dumps({"output": output, "code": 0})}


def notes(output="added"):
    return {"tool": "notes_add", "kind": "app", "short": "add", "input": {"page": "TODOs", "markdown": "2"},
            "ok": True, "output": output}


def read(path="/w/a.py", content="# TODO one\n"):
    return {"tool": "executor_read", "kind": "machine", "short": "read", "input": {"path": path}, "ok": True,
            "output": json.dumps({"content": content})}


def say(text, typed=PROGRESS_UPDATE):
    return {"tool": "chat_say", "kind": "platform", "short": None, "input": {"text": text, "type": typed},
            "ok": True, "output": "Shown."}


class ProgramsTest(unittest.TestCase):
    setUp = files_test.FilesTest.setUp
    add = files_test.FilesTest.add

    def page(self, channel):
        return events.events(GroupId("g"), channel).to_dict()["events"]

    @staticmethod
    def commands(channel):
        """Chat's commands of the channel's latest turn, whole: a program's calls each one, with its own result."""
        return chat_backend.files("g", channel, cwd="/w", whole=True)["commands"]

    def test_its_calls_each_with_its_own_result_in_chats_commands(self):
        self.add(("model_call", {"kind": "turn", "harness": "claude"}), files_test.asked("count the TODOs"),
                 files_test.call("x1", EXEC, {"code": CODE}),
                 *native_records(RUN_ONE, "x1", CODE, [grep(), notes()]),
                 files_test.result("x1", "2\n"), files_test.said("Two."), channel="p1")
        got = self.commands("p1")
        self.assertEqual([(c["call"]["name"], c["text"], c["output"], c["error"]) for c in got],
                         [("executor_run", "grep -c TODO a.py", "2\n", False),
                          ("notes_add", "notes_add", "added", False)])               # (each its own output)
        self.assertEqual(got[0]["call"]["view"]["command"], "grep -c TODO a.py")
        # which program each is of: its row's line (none given: "Program"), and -- its first -- its code and what it
        # printed, the row opened
        self.assertEqual([c["program"] for c in got],
                         [{"id": "x1", "n": 0, "of": 2, "text": "Program", "error": False, "code": CODE, "output": "2\n"},
                          {"id": "x1", "n": 1, "of": 2, "text": "Program", "error": False}])

    def test_its_kind_and_its_line_say_which_program_it_is_of_its_first_whole_its_code_and_output(self):
        # what Chat draws first (turn_files' "head": the latest by their lines, those before by their kind alone) and a
        # run of lines say which program each is of, so the program's row is drawn before the rest comes; its code and
        # what it printed come with its first command whole ("one"), as the row is opened
        given = {"code": CODE, "description": "Count the TODOs"}
        self.add(("model_call", {"kind": "turn", "harness": "claude"}), files_test.asked("count the TODOs"),
                 files_test.call("x1", EXEC, given), *native_records(RUN_ONE, "x1", CODE, [grep(), notes(), grep("3\n")]),
                 files_test.result("x1", "2\n"), files_test.said("Two."), channel="p20")
        conn = sqlite3.connect(self.db)
        start = conn.execute(
            "SELECT min(row_id) FROM events WHERE p_channel = 'p20' AND event_type_id = "
            "(SELECT event_type_id FROM event_types WHERE name = 'user_message')").fetchone()[0]
        span = turn_files.Span(start)
        head = turn_files.files(conn, "p20", span, "/w", "head")["commands"]
        lines = turn_files.files(conn, "p20", span, "/w", "lines")["commands"]
        one = turn_files.files(conn, "p20", span, "/w", "one", index=0)["command"]
        conn.close()
        light = [{"id": "x1", "n": k, "of": 3, "text": "Count the TODOs", "error": False} for k in range(3)]
        self.assertEqual([c["have"] for c in head], ["kind", "line", "line"])
        self.assertEqual([c["program"] for c in head], light)
        self.assertEqual([c["program"] for c in lines], light)
        self.assertEqual(one["program"], {**light[0], "code": CODE, "output": "2\n"})

    def test_its_calls_ids_are_their_run_s_so_their_executor_s_records_pair_with_them(self):
        # each call's id `<run>:<n>` (exec.ts's CALL_ID): the one the executor's records carry (a machine call is made
        # with it) -- read for its file tools' calls (call_files.py's `executor_own`); chat_say's place counted, as
        # exec.ts counts it. A command's record of what was found on disk (File activity's, in logs from before
        # step 40) is not read: what a command did to files is what it says (step 39)
        self.add(("model_call", {"kind": "turn", "harness": "claude"}), files_test.asked("count the TODOs"),
                 files_test.call("x1", EXEC, {"code": CODE}),
                 *native_records(RUN_ONE, "x1", CODE, [say("Counting."), read(), grep(), notes()]),
                 ("file_touched", {"call": RUN_ONE + ":2", "path": "/w/a.py", "how": "read", "checked": True, "named": True,
                                   "detail": {"lines": [[3, ["# TODO one"]], [7, ["# TODO two"]]]}}),
                 ("file_touched", {"call": RUN_ONE + ":3", "path": "/w/built.txt", "how": "created", "checked": True,
                                   "named": False, "detail": {"lines": ["made"]}}),
                 files_test.result("x1", "2\n"), files_test.said("Two."), channel="p8")
        got = chat_backend.files("g", "p8", cwd="/w", whole=True)
        self.assertEqual([(f["path"], [s["via"] for s in f["sources"]]) for f in got["files"]],
                         [("/w/a.py", ["executor_read"])])
        self.assertEqual([c["files"] for c in got["commands"]], [[], ["/w/a.py"], [], []])   # (its say: a command)
        self.assertEqual([(b["t"], b["start"]) for f in got["files"] for s in f["sources"] for b in s["blocks"]],
                         [("lines", 3), ("lines", 7)])                       # its record's, by its id

    def test_a_program_a_codex_script_runs_is_its_calls_there(self):
        # a Codex agent calls lighthouse_exec from its code-mode script (its own commands refused under the switch): the
        # program's calls in the lighthouse_exec call's place among the script's, each its own row, its lighthouse.say the
        # agent's message, the executor's record of a call paired with its row by `<run>:<n>`
        source = ("await tools.mcp__ag_apps__chat_say({text:\"Counting.\", type:\"progress_update\"});\n"
                  f"const r = await tools.mcp__ag_apps__lighthouse_exec({{code: {json.dumps(CODE)}}});\ntext(r);\n")
        printed = json.dumps({"content": [{"type": "text", "text": "2\n"}], "isError": False})
        self.add(("model_call", {"kind": "turn", "harness": "codex"}), files_test.asked("count the TODOs"),
                 *run_records("r1", CODE, [say("Two to find.", PERSISTENT_MESSAGE), grep(), notes()]),
                 ("tool_call", {"type": "custom_tool_call", "call_id": "x1", "name": "exec", "input": source}),
                 ("tool_output", {"type": "custom_tool_call_output", "call_id": "x1", "output": [
                     {"type": "input_text", "text": "Script completed\nWall time 0.4 seconds\nOutput:\n"},
                     {"type": "input_text", "text": printed}]}),
                 files_test.said("Two."), channel="p9")
        page = self.page("p9")
        call = next(p for e in page for p in e["parts"] if p["kind"] == "call")
        self.assertEqual([c["name"] for c in call["calls"]], ["chat_say", "executor_run", "notes_add"])  # counted as
        # commands: the program's say too (the script's own, the agent's message alone)
        got = self.commands("p9")
        self.assertEqual([(c["call"]["name"], c["output"]) for c in got],
                         [("chat_say", "Shown."), ("executor_run", "2\n"),
                          ("notes_add", "added"), ("exec", got[-1]["output"])])
        self.assertIn(printed, got[-1]["output"])
        self.assertEqual([c["program"]["id"] for c in got[:-1]], ["r1"] * 3)
        self.assertNotIn("program", got[-1])
        said = [(p.get("text"), p.get("message_type")) for e in page for p in e["parts"]
                if p["kind"] == "text" and p.get("message_type")]
        self.assertCountEqual(said, [("Counting.", PROGRESS_UPDATE), ("Two to find.", PERSISTENT_MESSAGE)])

    def test_a_program_by_its_mcp_name_and_from_codex_s_code_mode_is_one_too(self):
        # an agent calls lighthouse_exec by its MCP name (Claude Code's tool) and from Codex's code-mode script: its
        # program's calls in its place
        self.add(("model_call", {"kind": "turn", "harness": "claude"}), files_test.asked("count the TODOs"),
                 files_test.call("x1", "mcp__ag-apps__lighthouse_exec", {"code": CODE}),
                 *native_records(RUN_ONE, "x1", CODE, [grep(), notes()]),
                 files_test.result("x1", "2\n"), files_test.said("Two."), channel="n1")
        self.assertEqual([c["call"]["name"] for c in self.commands("n1")], ["executor_run", "notes_add"])
        source = f"const r = await tools.mcp__ag_apps__lighthouse_exec({{code: {json.dumps(CODE)}}});\ntext(r);\n"
        printed = json.dumps({"content": [{"type": "text", "text": "2\n"}], "isError": False})
        self.add(("model_call", {"kind": "turn", "harness": "codex"}), files_test.asked("count the TODOs"),
                 *run_records("r3", CODE, [grep(), notes()]),
                 ("tool_call", {"type": "custom_tool_call", "call_id": "x2", "name": "exec", "input": source}),
                 ("tool_output", {"type": "custom_tool_call_output", "call_id": "x2", "output": [
                     {"type": "input_text", "text": "Script completed\nWall time 0.4 seconds\nOutput:\n"},
                     {"type": "input_text", "text": printed}]}),
                 files_test.said("Two."), channel="n2")
        got = self.commands("n2")
        self.assertEqual([c["call"]["name"] for c in got], ["executor_run", "notes_add", "exec"])
        self.assertEqual([c["program"]["id"] for c in got[:-1]], ["r3"] * 2)

    def test_a_command_s_description_is_its_line_as_bash_s_is_in_a_program_and_in_a_codex_script_s(self):
        # lighthouse.machine.run(..., description=...): the user's (exec.ts's DESCRIBED), kept in its record's input, never
        # the executor's: its view's description and Chat's line for it, as Bash's -- a Claude Code program's and one a
        # Codex script runs (events.py's _programs_in) alike; a command given none, or an empty one, its own line
        described = {**grep(), "input": {"command": "grep -c TODO a.py", "description": "Count the TODOs"}}
        empty = {**grep(), "input": {"command": "grep -c TODO a.py", "description": "  "}}
        self.add(("model_call", {"kind": "turn", "harness": "claude"}), files_test.asked("count the TODOs"),
                 files_test.call("x1", EXEC, {"code": CODE}),
                 *native_records(RUN_ONE, "x1", CODE, [described, empty, notes()]),
                 files_test.result("x1", "2\n"), files_test.said("Two."), channel="p10")
        got = self.commands("p10")
        self.assertEqual(got[0]["call"]["view"]["description"], "Count the TODOs")
        self.assertNotIn("description", got[1]["call"]["view"])
        self.assertEqual([c["text"] for c in got], ["Count the TODOs", "grep -c TODO a.py", "notes_add"])
        source = f"const r = await tools.mcp__ag_apps__lighthouse_exec({{code: {json.dumps(CODE)}}});\ntext(r);\n"
        printed = json.dumps({"content": [{"type": "text", "text": "2\n"}], "isError": False})
        self.add(("model_call", {"kind": "turn", "harness": "codex"}), files_test.asked("count the TODOs"),
                 *run_records("r2", CODE, [described, notes()]),
                 ("tool_call", {"type": "custom_tool_call", "call_id": "x2", "name": "exec", "input": source}),
                 ("tool_output", {"type": "custom_tool_call_output", "call_id": "x2", "output": [
                     {"type": "input_text", "text": "Script completed\nWall time 0.4 seconds\nOutput:\n"},
                     {"type": "input_text", "text": printed}]}),
                 files_test.said("Two."), channel="p11")
        got = chat_backend.files("g", "p11", cwd="/w")["commands"]
        self.assertEqual([c["text"] for c in got[:-1]], ["Count the TODOs", "notes_add"])
        self.assertIn(printed, got[-1]["output"])

    def test_codex_script_commands_keep_readable_labels_with_computed_arguments(self):
        source = ('const dir = "/another";\n'
                  'const r = await Promise.all([tools.exec_command({cmd:"cat notes.txt", workdir:dir}),\n'
                  '  tools.exec_command({cmd:"cat " + picked}),\n'
                  '  tools.exec_command({cmd:"set -e\\ngit status --short\\ngit diff --stat"})]);\ntext(r);')
        self.add(("model_call", {"kind": "turn", "harness": "codex"}), files_test.asked("check the workspace"),
                 ("tool_call", {"type": "custom_tool_call", "call_id": "script", "name": "exec", "input": source}),
                 ("tool_output", {"type": "custom_tool_call_output", "call_id": "script", "output": "Script completed\n"}),
                 channel="shell-labels")
        got = self.commands("shell-labels")
        self.assertEqual([c["text"] for c in got], ["cat notes.txt", "Bash", "set -e · git status --short…"])
        # A display preview with a computed working directory cannot attribute the read to the session's directory.
        self.assertEqual(got[0]["call"]["view"]["code"], "cat notes.txt")
        self.assertEqual(got[0]["files"], [])
        self.assertEqual(got[2]["call"]["view"]["command"], "set -e\ngit status --short\ngit diff --stat")

    def test_an_edit_is_shown_as_its_files_edit_each_replacement_its_own_as_replace_s_one_is(self):
        # lighthouse.machine.edit(path, [(old, new), {old, new, all}]): as its record keeps what the program gave (JSON:
        # a tuple a list), each pair an edit of the view; replace's its one
        edit = {"tool": "executor_edit", "kind": "machine", "short": "edit", "ok": True, "output": "{}",
                "input": {"path": "/w/a.py", "edits": [["a", "b"], {"old": "c", "new": "d", "all": True}, "junk"]}}
        self.assertEqual(programs.view(edit), {"shape": "edit", "title": "executor_edit", "path": "/w/a.py",
                                               "all": True, "edits": [{"old": "a", "new": "b"},
                                                                      {"old": "c", "new": "d"}]})
        one = {**edit, "input": {"path": "/w/a.py", "edits": [["a", "b"]]}}
        self.assertFalse(programs.view(one)["all"])
        replace = {**edit, "tool": "executor_replace", "short": "replace",
                   "input": {"path": "/w/a.py", "old": "a", "new": "b"}}
        self.assertEqual({k: v for k, v in programs.view(replace).items() if k != "title"},
                         {k: v for k, v in programs.view(one).items() if k != "title"})
        self.add(("model_call", {"kind": "turn", "harness": "claude"}), files_test.asked("fix it"),
                 files_test.call("x1", EXEC, {"code": CODE}), *native_records(RUN_ONE, "x1", CODE, [edit]),
                 files_test.result("x1", ""), files_test.said("Done."), channel="p12")
        got = self.commands("p12")
        self.assertEqual((got[0]["call"]["view"]["shape"], got[0]["call"]["view"]["path"]), ("edit", "/w/a.py"))

    def test_a_program_s_description_is_its_line_while_it_runs_and_after_its_calls_rows_their_own(self):
        # lighthouse_exec(code, description): the user's (the platform's told.ts) -- the program's line (calls.py's
        # `label`: the turn's last action, Chat's running line and its collapsed commands), while it runs and once its
        # calls are known, in place of "ag-apps · lighthouse_exec" and of its calls' lines joined; its calls still each
        # its own row in Chat's commands. One given none, or only spaces, keeps today's line.
        said = {"code": CODE, "description": "Count the\n TODOs  in a.py"}
        self.add(("model_call", {"kind": "turn", "harness": "claude"}), files_test.asked("count the TODOs"),
                 files_test.call("x1", EXEC, said), channel="p12")                     # (running: no run yet)
        self.assertEqual(self.call_part("p12", "x1")["label"], "Count the TODOs in a.py")
        self.assertEqual(chat_backend.files("g", "p12", cwd="/w")["turns"][-1]["now"]["text"], "Count the TODOs in a.py")
        self.add(*native_records(RUN_ONE, "x1", CODE, [grep(), notes()]), files_test.result("x1", "2\n"), channel="p12")
        self.assertEqual(self.call_part("p12", "x1")["label"], "Count the TODOs in a.py")
        got = chat_backend.files("g", "p12", cwd="/w")
        self.assertEqual([c["text"] for c in got["commands"]], ["grep -c TODO a.py", "notes_add"])
        self.assertEqual(got["turns"][-1]["last"]["text"], "Count the TODOs in a.py")   # (the turn's last action)
        # Claude Code's call stored as it is now, with the next request, after its program ran: its run already there
        none, blank = {"code": CODE}, {"code": CODE, "description": " \n "}
        for channel, given, want in (("p13", said, "Count the TODOs in a.py"), ("p14", none, "grep -c TODO a.py · notes_add"),
                                     ("p15", blank, "grep -c TODO a.py · notes_add")):
            self.add(("model_call", {"kind": "turn", "harness": "claude"}), files_test.asked("count the TODOs"),
                     *native_records(RUN_ONE, "x1", CODE, [grep(), notes()]), files_test.call("x1", EXEC, given),
                     files_test.result("x1", "2\n"), channel=channel)
            self.assertEqual(self.call_part(channel, "x1")["label"], want)
            self.assertEqual(chat_backend.files("g", channel, cwd="/w")["turns"][-1]["last"]["text"], want)
        for channel, given in (("p16", none), ("p17", blank)):                          # (running: none known yet)
            self.add(("model_call", {"kind": "turn", "harness": "claude"}), files_test.asked("count the TODOs"),
                     files_test.call("x1", EXEC, given), channel=channel)
            self.assertEqual(self.call_part(channel, "x1")["label"], "ag-apps · lighthouse_exec")

    def test_a_program_s_description_a_codex_script_runs_is_its_place_in_the_script_s_line(self):
        # a Codex agent's lighthouse_exec, from its code-mode script (events.py's _programs_in): the script's line its
        # calls' lines, a described program's its description in place of its calls' (its calls each still its own
        # row); a script whose programs were given none, today's line -- its programs' calls' lines
        def script(given):
            return ("await tools.mcp__ag_apps__chat_say({text:\"Counting.\", type:\"progress_update\"});\n"
                    f"const r = await tools.mcp__ag_apps__lighthouse_exec({json.dumps(given)});\ntext(r);\n")
        printed = json.dumps({"content": [{"type": "text", "text": "2\n"}], "isError": False})
        lines = {}
        for channel, given in (("p18", {"code": CODE, "description": "Count the TODOs"}), ("p19", {"code": CODE})):
            self.add(("model_call", {"kind": "turn", "harness": "codex"}), files_test.asked("count the TODOs"),
                     *run_records("r1", CODE, [grep(), notes()]),
                     ("tool_call", {"type": "custom_tool_call", "call_id": "x1", "name": "exec", "input": script(given)}),
                     ("tool_output", {"type": "custom_tool_call_output", "call_id": "x1", "output": [
                         {"type": "input_text", "text": "Script completed\nWall time 0.4 seconds\nOutput:\n"},
                         {"type": "input_text", "text": printed}]}),
                     files_test.said("Two."), channel=channel)
            call = self.call_part(channel, "x1")
            self.assertNotIn("calls", call)
            commands = self.commands(channel)
            self.assertEqual([c["text"] for c in commands[:2]], ["grep -c TODO a.py", "notes_add"])
            self.assertIn(printed, commands[-1]["output"])
            lines[channel] = call["label"]
        self.assertEqual(lines["p18"], "Count the TODOs")

    def test_codex_programs_keep_their_description_when_the_code_is_assembled_in_javascript(self):
        source = ('const command = "grep -c TODO a.py";\n'
                  'await tools.mcp__ag_apps__lighthouse_exec({code: `print(${JSON.stringify(command)})`,'
                  ' description: "Count the TODOs"});')
        self.add(("model_call", {"kind": "turn", "harness": "codex"}), files_test.asked("count"),
                 ("tool_call", {"type": "custom_tool_call", "call_id": "x1", "name": "exec", "input": source}),
                 channel="dynamic")
        self.assertEqual(self.call_part("dynamic", "x1")["label"], "Count the TODOs")
        self.assertEqual(chat_backend.files("g", "dynamic", cwd="/w")["turns"][-1]["now"]["text"], "Count the TODOs")

    def test_codex_raw_python_template_recovers_its_recorded_commands(self):
        code = r"print('two\r\n')"
        source = ('await tools.mcp__ag_apps__lighthouse_exec({'
                  f'code: String.raw`{code}`, description: "Count the TODOs"' '});')
        self.add(("model_call", {"kind": "turn", "harness": "codex"}), files_test.asked("count"),
                 *run_records("r1", code, [grep()]),
                 ("tool_call", {"type": "custom_tool_call", "call_id": "x1", "name": "exec", "input": source}),
                 ("tool_output", {"type": "custom_tool_call_output", "call_id": "x1", "output": [
                     {"type": "input_text", "text": "Script completed\nWall time 0.4 seconds\nOutput:\n"}]}),
                 channel="raw")
        self.assertEqual(self.call_part("raw", "x1")["label"], "Count the TODOs")
        command, wrapper = self.commands("raw")
        self.assertEqual(command["text"], "grep -c TODO a.py")
        self.assertIn("Script completed", wrapper["output"])

    def test_codex_runtime_programs_show_before_the_transcript_and_keep_parallel_runs_distinct(self):
        source = ('await Promise.all(names.map(name => tools.mcp__ag_apps__lighthouse_exec('
                  '{code: programs[name], description: names[name]})));')
        call = {"type": "custom_tool_call", "call_id": "x1", "name": "exec", "input": source}
        channel = "live-codex"
        self.add(("model_call", {"kind": "turn", "harness": "codex"}), files_test.asked("count"),
                 ("reply_part", {"type": "tool_call", "payload": call}),
                 ("exec_started", {"run": "r1", "code": CODE, "description": "First program"}),
                 ("exec_started", {"run": "r2", "code": CODE, "description": "Second program"}), channel=channel)
        pending = self.commands(channel)
        self.assertIsNone(pending[0].get("program"))                  # a loop can make unrecorded calls
        self.assertTrue(pending[0]["running"])
        self.assertEqual([(c["text"], c["running"]) for c in pending[1:]],
                         [("First program", True), ("Second program", True)])
        self.assertEqual(chat_backend.files("g", channel, cwd="/w")["turns"][-1]["now"]["text"], "Second program")
        with sqlite3.connect(self.db) as conn:
            backend = chat_backend.backend()
            active = backend.view(conn, channel, None, 0, mode="first")["turns"][-1]
            self.assertEqual(active["now"]["text"], "Second program")
            before_command = active["program_at"]
            self.add(("exec_call", {"run": "r2", "n": 1, "chat": True, **notes()}), channel=channel)
            active = backend.view(conn, channel, None, 0, mode="follow")["turns"][-1]
            self.assertEqual(active["now"]["text"], "Second program")
            self.assertEqual(active["calls"], 3)
            self.assertGreater(active["program_at"], before_command)
        got = self.commands(channel)
        self.assertTrue(got[2]["program"]["running"])
        self.assertEqual([(c["program"]["id"], c["text"], c["running"]) for c in got[1:]],
                         [("r1", "First program", True), ("r2", "notes_add", False)])
        self.add(("exec_call", {"run": "r1", "n": 1, "chat": True, **grep()}),
                 ("exec_ended", {"run": "r1", "ok": True, "chat": True, "output": "2"}),
                 ("exec_ended", {"run": "r2", "ok": False, "chat": True, "output": "Failed"}),
                 ("tool_call", call),
                 ("tool_output", {"type": "custom_tool_call_output", "call_id": "x1", "output": "Script completed"}),
                 files_test.said("Two."), channel=channel)
        got = self.commands(channel)
        self.assertEqual(len(got), 3)
        self.assertEqual([(c["program"]["text"], c["program"]["output"], c["program"]["error"]) for c in got if "program" in c],
                         [("First program", "2", False), ("Second program", "Failed", True)])
        turn = chat_backend.files("g", channel, cwd="/w")["turns"][-1]
        self.assertIsNone(turn["now"])
        self.assertEqual(turn["calls"], 3)

    def test_a_codex_program_that_answers_before_its_first_command_keeps_the_wrapper_output(self):
        call = {"type": "custom_tool_call", "call_id": "x1", "name": "exec",
                "input": ('const program = String.raw`print(2)`; const label = "Start counting";'
                          'const got = await tools.mcp__ag_apps__lighthouse_exec({code: program, description: label});'
                          'text(got.content);')}
        result = {"type": "custom_tool_call_output", "call_id": "x1", "output": "Script completed"}
        channel = "early-codex"
        self.add(("model_call", {"kind": "turn", "harness": "codex"}), files_test.asked("count"),
                 ("reply_part", {"type": "tool_call", "payload": call}),
                 ("exec_started", {"run": "early", "code": "print(2)", "description": "Start counting"}), channel=channel)
        wrapper, pending = self.commands(channel)
        self.assertTrue(wrapper["running"])
        self.assertTrue(pending["running"])
        self.assertEqual(pending["program"]["of"], 0)
        self.add(("exec_ended", {"run": "early", "ok": True, "chat": True, "calls": 0, "output": "Counting in background"}),
                 ("tool_call", call), ("tool_output", result),
                 ("exec_call", {"run": "early", "n": 1, **grep()}),
                 ("exec_ended", {"run": "early", "ok": True, "calls": 1}),
                 files_test.said("Started."), channel=channel)
        answered, wrapper = self.commands(channel)
        self.assertIn("Script completed", wrapper["output"])
        self.assertEqual((answered["program"]["id"], answered["program"]["of"], answered["program"]["output"]),
                         ("early", 0, "Counting in background"))
        self.assertFalse(answered["running"])
        turn = chat_backend.files("g", channel, cwd="/w")["turns"][-1]
        self.assertEqual(turn["calls"], 2)
        self.assertIsNone(turn["now"])
        self.assertEqual([(r["text"], r["after"]) for r in turn["replies"] if r["kind"] == "text"], [("Started.", 2)])

    def test_a_codex_wrapper_keeps_its_printed_result_with_a_trailing_newline(self):
        source = ('const r=await tools.mcp__ag_apps__lighthouse_exec({'
                  'description:"Count the TODOs",code:`print(2)`});text(r.content);\n')
        call = {"type": "custom_tool_call", "call_id": "x1", "name": "exec", "input": source}
        channel = "codex-trailing-newline"
        self.add(("model_call", {"kind": "turn", "harness": "codex"}), files_test.asked("count"),
                 ("reply_part", {"type": "tool_call", "payload": call}),
                 ("exec_started", {"run": "r1", "code": "print(2)", "description": "Count the TODOs"}),
                 channel=channel)
        wrapper, pending = self.commands(channel)
        self.assertTrue(wrapper["running"])
        self.assertEqual(pending["text"], "Count the TODOs")
        self.assertTrue(pending["running"])

        self.add(("exec_call", {"run": "r1", "n": 1, "chat": True, **grep()}),
                 ("exec_ended", {"run": "r1", "ok": True, "chat": True, "output": "2"}),
                 ("model_call", {"kind": "turn", "harness": "codex"}), ("tool_call", call),
                 ("tool_output", {"type": "custom_tool_call_output", "call_id": "x1", "output": "Script completed"}),
                 channel=channel)
        command, wrapper = self.commands(channel)
        self.assertIn("Script completed", wrapper["output"])
        self.assertEqual(command["text"], "grep -c TODO a.py")
        self.assertEqual(command["program"]["text"], "Count the TODOs")
        self.assertFalse(command["running"])

    def test_a_codex_wrapper_with_interpolated_code_uses_the_recorded_descriptions(self):
        source = ('const cmd = "grep -c TODO a.py";\n'
                  'const r = await tools.mcp__ag_apps__lighthouse_exec({description: "Find TODOs",'
                  'code: `print(lighthouse.machine.run(${JSON.stringify(cmd)}, description="Count TODOs"))`});\n'
                  'text(r.content)\n')
        code = 'print(lighthouse.machine.run("grep -c TODO a.py", description="Count TODOs"))'
        call = {"type": "custom_tool_call", "call_id": "x1", "name": "exec", "input": source}
        channel = "codex-interpolation"
        self.add(("model_call", {"kind": "turn", "harness": "codex"}), files_test.asked("count"),
                 ("reply_part", {"type": "tool_call", "payload": call}),
                 ("exec_started", {"run": "r1", "code": code, "description": "Find TODOs"}), channel=channel)
        wrapper, pending = self.commands(channel)
        self.assertTrue(wrapper["running"])
        self.assertEqual(pending["text"], "Find TODOs")
        self.assertTrue(pending["running"])
        self.assertEqual(chat_backend.files("g", channel, cwd="/w")["turns"][-1]["now"]["text"], "Find TODOs")

        command = grep()
        command["input"]["description"] = "Count TODOs"
        self.add(("exec_call", {"run": "r1", "n": 1, "chat": True, **command}),
                 ("exec_ended", {"run": "r1", "ok": True, "chat": True, "output": "2"}),
                 ("model_call", {"kind": "turn", "harness": "codex"}), ("tool_call", call),
                 ("tool_output", {"type": "custom_tool_call_output", "call_id": "x1", "output": "Script completed"}),
                 channel=channel)
        done, wrapper = self.commands(channel)
        self.assertIn("Script completed", wrapper["output"])
        self.assertEqual(done["text"], "Count TODOs")
        self.assertEqual(done["program"]["text"], "Find TODOs")
        self.assertEqual(done["call"]["view"]["command"], "grep -c TODO a.py")
        self.assertFalse(done["running"])

    def test_a_yielded_codex_wrapper_stays_visible_when_the_runtime_start_arrives_late(self):
        source = ('const command = "grep -c TODO a.py";\n'
                  'const r = await tools.mcp__ag_apps__lighthouse_exec({description: "Find TODOs",'
                  'code: `print(${JSON.stringify(command)})`}); text(r.content);')
        call = {"type": "custom_tool_call", "call_id": "x1", "name": "exec", "input": source}
        yielded = {"type": "custom_tool_call_output", "call_id": "x1",
                   "output": "Script running with cell ID 33\nWall time 1.0 seconds\nOutput:\n"}
        poll = {"type": "function_call", "call_id": "x2", "name": "wait", "arguments": '{"cell_id":"33"}'}
        channel = "codex-yielded-program"
        transcript = (
            ("model_call", {"kind": "turn", "harness": "codex"}), files_test.asked("count"),
            ("reply_part", {"type": "tool_call", "payload": call}),
            ("model_call", {"kind": "turn", "harness": "codex"}), ("tool_call", call), ("tool_output", yielded),
        )
        self.add(*transcript, channel=channel)
        with sqlite3.connect(self.db) as conn:
            backend = chat_backend.backend()
            before = backend.view(conn, channel, None, 0, mode="first")["turns"][-1]
            self.assertEqual(before["calls"], 1)
            self.add(("exec_started", {"run": "r1", "code": 'print("grep -c TODO a.py")',
                                       "description": "Find TODOs"}), channel=channel)
            after = backend.view(conn, channel, None, 0, mode="follow")["turns"][-1]
            self.assertEqual(after["calls"], 2)
            self.assertEqual(after["now"]["text"], "Find TODOs")

        self.add(("reply_part", {"type": "tool_call", "payload": poll}),
                 ("exec_call", {"run": "r1", "n": 1, "chat": True, **grep()}),
                 ("exec_ended", {"run": "r1", "ok": True, "chat": True, "output": "2"}),
                 ("model_call", {"kind": "turn", "harness": "codex"}), ("tool_call", poll),
                 ("tool_output", {"type": "function_call_output", "call_id": "x2",
                                  "output": "Script completed\nWall time 0.0 seconds\nOutput:\n2"}),
                 files_test.said("Two."), channel=channel)
        commands = self.commands(channel)
        # the wait is no command of its own: its result, the script's end, is the wrapper's
        self.assertEqual(commands[0]["output"], "Script completed\nWall time 0.0 seconds\nOutput:\n2")
        self.assertEqual([c["text"] for c in commands[1:]], ["grep -c TODO a.py"])
        self.assertEqual(commands[1]["program"]["text"], "Find TODOs")
        self.assertEqual(chat_backend.files("g", channel, cwd="/w")["turns"][-1]["calls"], 2)

        different = "codex-yielded-different-program"
        self.add(*transcript, ("exec_started", {"run": "r2", "code": "print(3)", "description": "Find TODOs"}),
                 channel=different)
        self.assertEqual(len(self.commands(different)), 2)

    # ---- codex's code mode: a script still at work after its yield time answers "Script running with cell ID N", and
    # the model calls `wait` on that cell till it ends -- each wait no command of its own, its result the script's

    TURN = ("model_call", {"kind": "turn", "harness": "codex"})
    SOURCE = 'const r = await tools.exec_command({cmd: "sleep 3; grep -c TODO a.py"}); text(r.output);'

    @staticmethod
    def script(cid, source=SOURCE):
        return {"type": "custom_tool_call", "call_id": cid, "name": "exec", "input": source}

    @staticmethod
    def wait(cid, cell="21"):
        return {"type": "function_call", "call_id": cid, "name": "wait",
                "arguments": json.dumps({"cell_id": cell, "yield_time_ms": 1000})}

    @staticmethod
    def running(cell="21", printed=""):
        return f"Script running with cell ID {cell}\nWall time 1.0 seconds\nOutput:\n{printed}"

    @staticmethod
    def completed(printed="", how="completed"):
        return f"Script {how}\nWall time 0.0 seconds\nOutput:\n{printed}"

    def called(self, call, output):
        """A call as it comes (its piece of the reply, then stored with the next model call) and its result."""
        kind = "custom_tool_call_output" if call["type"] == "custom_tool_call" else "function_call_output"
        return (("reply_part", {"type": "tool_call", "payload": call}), self.TURN, ("tool_call", call),
                ("tool_output", {"type": kind, "call_id": call["call_id"], "output": output}))

    def drawn(self, channel, after=0, cold=False):
        """The calls and results of the channel's page after row `after`: (kind, id, a result's text) -- `cold`: read
        with nothing kept of an earlier read."""
        if cold:
            events._CALLS.clear()
        page = events.events(GroupId("g"), channel, after=after).to_dict()["events"]
        seen, out = set(), []
        for e in page:
            for p in e["parts"]:
                if p["kind"] in ("result", "progress"):
                    out.append((p["kind"], p["id"], p["text"]))
                elif p["kind"] == "call" and p["id"] not in seen:        # (a call: its piece, then as stored)
                    seen.add(p["id"])
                    out.append(("call", p["id"]))
        return out

    def top(self):
        with sqlite3.connect(self.db) as conn:
            return conn.execute("SELECT max(row_id) FROM events").fetchone()[0]

    def test_a_codex_wait_on_a_yielded_script_is_no_command_and_its_end_is_the_script_s_result(self):
        channel = "codex-waits"
        self.add(self.TURN, files_test.asked("count"), *self.called(self.script("s1"), self.running()),
                 *self.called(self.wait("w1"), self.running()), channel=channel)
        got = self.commands(channel)
        self.assertEqual([(c["text"], c["output"]) for c in got], [("sleep 3; grep -c TODO a.py", "")])
        with sqlite3.connect(self.db) as conn:                 # still at work: the script is what it is doing now
            now = chat_backend.backend().view(conn, channel, None, 0, mode="first")["turns"][-1]
        self.assertEqual((now["calls"], now["now"]["text"]), (1, "sleep 3; grep -c TODO a.py"))
        self.assertEqual(self.drawn(channel), [("call", "s1")])
        self.add(*self.called(self.wait("w2"), self.completed("2\n")), files_test.said("Two."), channel=channel)
        got = self.commands(channel)
        self.assertEqual([(c["text"], c["output"], c["error"]) for c in got], [("sleep 3; grep -c TODO a.py", "2\n", False)])
        self.assertEqual(chat_backend.files("g", channel, cwd="/w")["turns"][-1]["calls"], 1)
        self.assertEqual(self.drawn(channel), [("call", "s1"), ("result", "s1", self.completed("2\n"))])

    def test_a_codex_script_that_fails_after_its_yield_is_a_failed_command(self):
        channel = "codex-waits-failed"
        self.add(self.TURN, files_test.asked("count"), *self.called(self.script("s1"), self.running()),
                 *self.called(self.wait("w1"), self.completed("boom\n", "failed")), channel=channel)
        self.assertEqual([(c["text"], c["error"]) for c in self.commands(channel)], [("sleep 3; grep -c TODO a.py", True)])
        self.assertEqual(self.drawn(channel), [("call", "s1"), ("result", "s1", self.completed("boom\n", "failed"))])

    def test_another_tool_s_output_with_a_yield_s_words_keeps_its_result_and_is_no_script_to_wait_on(self):
        # only a code-mode script's own status head says it yielded: a command that prints the same words is over, its
        # result its own, and a wait on that cell number waits on nothing known -- a command of its own, as before
        channel = "codex-lookalike"
        shell = {"type": "function_call", "call_id": "c1", "name": "exec_command",
                 "arguments": json.dumps({"cmd": "cat log.txt"})}
        self.add(self.TURN, files_test.asked("read"), *self.called(shell, self.running()),
                 *self.called(self.wait("w1"), self.completed("2\n")), channel=channel)
        self.assertEqual(self.drawn(channel), [("call", "c1"), ("result", "c1", self.running()),
                                               ("call", "w1"), ("result", "w1", self.completed("2\n"))])
        self.assertEqual(self.drawn(channel, cold=True), self.drawn(channel))
        self.assertEqual([c["text"] for c in self.commands(channel)], ["cat log.txt", "wait"])
        # words that are not the head -- no "Wall time", mid-output -- say nothing of a script either
        other = "codex-lookalike-script"
        self.add(self.TURN, files_test.asked("read"),
                 *self.called(self.script("s1"), self.completed("Script running with cell ID 21\n")),
                 *self.called(self.wait("w1"), "Script running with cell ID 21"), channel=other)
        self.assertEqual(self.drawn(other), [("call", "s1"), ("result", "s1", self.completed("Script running with cell ID 21\n")),
                                             ("call", "w1"), ("result", "w1", "Script running with cell ID 21")])

    # ---- a script that yielded and is never waited on again: its transcript never says it ended, so each of its
    # calls of an app's tool is ended by that app's own record of it (turn_files.py's `ended`)

    @staticmethod
    def app_run(command, cwd="/w"):
        return f'const r=await tools.mcp__ag_apps__executor_run({{cwd:"{cwd}",command:`{command}`}});text(r.content[0].text);'

    EDIT = 'const e=await tools.mcp__ag_apps__executor_edit({path:"/w/a.py",edits:[{old:"1",new:"2"}]});text(e.content[0].text);'

    @staticmethod
    def ran(command, code=0, cwd="/w"):
        return ("executor.ran", {"id": "executor-1", "command": command, "cwd": cwd, "code": code, "seconds": 0.1,
                                 "background": False})

    def app_called(self, channel, tool, ok=True, app="executor"):
        """The platform's record of an app's tool called by the channel's agent: its app the record's property."""
        self.add(("app_call", {"tool": tool, "ok": ok, "at": 0}), channel=channel)
        with sqlite3.connect(self.db) as conn:
            if "p_app" not in [r[1] for r in conn.execute("PRAGMA table_info(events)")]:
                conn.execute("ALTER TABLE events ADD COLUMN p_app")
            conn.execute("UPDATE events SET p_app = ? WHERE row_id = (SELECT max(row_id) FROM events)", (app,))

    def state(self, channel):
        return [(c["running"], c["error"], c["exit"]) for c in self.commands(channel)]

    def test_a_yielded_script_never_waited_on_is_ended_by_its_executor_s_record_of_its_command(self):
        channel = "codex-unwaited"
        self.add(self.TURN, files_test.asked("test"), *self.called(self.script("s1", self.app_run("make test")), self.running()),
                 *self.called(self.script("s2", self.app_run("ls")), self.completed("a.py\n")), channel=channel)
        self.assertEqual(self.state(channel), [(True, False, None), (False, False, None)])
        self.add(self.ran("make test", 2, cwd="/elsewhere"), channel=channel)         # (another folder's: not its)
        self.add(self.ran("make test", 0), channel="another-session")                 # (another session's: not its)
        self.assertEqual(self.state(channel)[0], (True, False, None))
        self.add(self.ran("make test", 2), channel=channel)
        self.assertEqual(self.state(channel), [(False, False, 2), (False, False, None)])
        # a wait on it at last: the script's own result is the call's, as before
        self.add(*self.called(self.wait("w1"), self.completed("2 failed\n", "failed")), channel=channel)
        got = self.commands(channel)
        self.assertEqual([(c["running"], c["error"], c["output"]) for c in got][0], (False, True, "2 failed\n"))
        self.assertEqual(self.drawn(channel)[:2], [("call", "s1"), ("call", "s2")])   # (the page's events as they were)

    def test_only_the_command_its_record_ends_is_over_not_the_script_s_other_calls(self):
        channel = "codex-unwaited-siblings"
        both = self.app_run("make test") + self.EDIT
        self.add(self.TURN, files_test.asked("test"), *self.called(self.script("s1", both), self.running()),
                 self.ran("make test"), channel=channel)
        self.assertEqual([(c["running"], c["exit"]) for c in self.commands(channel)], [(False, 0), (True, None)])

    def test_the_same_command_run_by_two_scripts_is_over_only_once_each_has_a_record(self):
        channel = "codex-unwaited-same"
        self.add(self.TURN, files_test.asked("test"), *self.called(self.script("s1", self.app_run("make test")), self.running("1")),
                 *self.called(self.script("s2", self.app_run("make test")), self.running("2")),
                 self.ran("make test", 1), channel=channel)                # one ended: which is not known
        self.assertEqual([c["running"] for c in self.commands(channel)], [True, True])
        self.add(self.ran("make test", 0), channel=channel)                # both: over, whose code is whose not known
        self.assertEqual(self.state(channel), [(False, False, None)] * 2)
        # run again after both ended: that record is the new call's own
        self.add(*self.called(self.script("s3", self.app_run("make test")), self.running("3")), self.ran("make test", 3),
                 channel=channel)
        self.assertEqual(self.state(channel)[2], (False, False, 3))

    def test_a_command_that_names_no_folder_leaves_the_same_line_in_a_named_folder_unended(self):
        channel = "codex-unwaited-unplaced"
        nowhere = 'const r=await tools.mcp__ag_apps__executor_run({command:`make test`});text(r.content[0].text);'
        self.add(self.TURN, files_test.asked("test"), *self.called(self.script("s1", nowhere), self.running("1")),
                 *self.called(self.script("s2", self.app_run("make test")), self.running("2")),
                 self.ran("make test"), channel=channel)                   # (s1's, run in /w, or s2's)
        self.assertEqual([c["running"] for c in self.commands(channel)], [True, True])

    def test_a_record_of_a_call_with_a_result_ends_no_other_call(self):
        channel = "codex-unwaited-answered"
        self.add(self.TURN, files_test.asked("test"), *self.called(self.script("s1", self.app_run("make test")), self.running("1")),
                 *self.called(self.script("s2", self.app_run("make test")), self.completed("ok\n")),
                 self.ran("make test"), channel=channel)                   # (s2's, or s1's: one record, two calls)
        self.assertEqual([c["running"] for c in self.commands(channel)], [True, False])

    def test_another_tool_of_an_app_is_ended_by_the_platform_s_record_of_its_call_failed_where_it_says(self):
        for ok in (True, False):
            channel = f"codex-unwaited-edit-{ok}"
            self.add(self.TURN, files_test.asked("edit"), *self.called(self.script("s1", self.EDIT), self.running()),
                     channel=channel)
            self.app_called(channel, "run")                                # (another tool's: not its)
            self.app_called(channel, "edit", app="docwriter")              # (another app's: not its)
            self.assertEqual([(c["running"], c["error"]) for c in self.commands(channel)], [(True, False)])
            self.app_called(channel, "edit", ok)
            self.assertEqual([(c["running"], c["error"]) for c in self.commands(channel)], [(False, not ok)])

    def test_edits_at_work_together_one_failed_are_not_ended_which_failed_not_known(self):
        channel = "codex-unwaited-edits"
        self.add(self.TURN, files_test.asked("edit"), *self.called(self.script("s1", self.EDIT), self.running("1")),
                 *self.called(self.script("s2", self.EDIT), self.running("2")), channel=channel)
        self.app_called(channel, "edit", True)
        self.app_called(channel, "edit", False)
        self.assertEqual([c["running"] for c in self.commands(channel)], [True, True])

    def test_a_record_of_the_next_turn_ends_no_call_of_this_one(self):
        channel = "codex-unwaited-next"
        self.add(self.TURN, files_test.asked("test"), *self.called(self.script("s1", self.app_run("make test")), self.running()),
                 channel=channel)
        self.add(files_test.said("Left."), files_test.asked("again"), self.ran("make test"), channel=channel)
        with sqlite3.connect(self.db) as conn:
            rows = [r[0] for r in conn.execute("SELECT e.row_id FROM events e JOIN event_types t USING (event_type_id) "
                                               "WHERE t.name = 'user_message' AND e.p_channel = ? ORDER BY 1", (channel,))]
            got = turn_files.files(conn, channel, turn_files.Span(rows[0], rows[1]), "/w", "all")["commands"]
        self.assertEqual([c["running"] for c in got], [True])

    def test_waits_on_interleaved_scripts_each_end_their_own(self):
        channel = "codex-interleaved"
        self.add(self.TURN, files_test.asked("two"), *self.called(self.script("s1"), self.running("1")),
                 *self.called(self.script("s2"), self.running("2")),
                 *self.called(self.wait("w1", "2"), self.running("2")), *self.called(self.wait("w2", "1"), self.running("1")),
                 *self.called(self.wait("w3", "2"), self.completed("B\n")),
                 *self.called(self.wait("w4", "1"), self.completed("A\n")), channel=channel)
        want = [("call", "s1"), ("call", "s2"), ("result", "s2", self.completed("B\n")), ("result", "s1", self.completed("A\n"))]
        self.assertEqual(self.drawn(channel), want)
        self.assertEqual(self.drawn(channel, cold=True), want)
        # a cell's number used again by a later script: a wait is on the latest that yielded with it before the wait
        self.add(*self.called(self.script("s3"), self.running("1")), *self.called(self.wait("w5", "1"), self.completed("C\n")),
                 channel=channel)
        self.assertEqual(self.drawn(channel, cold=True), want + [("call", "s3"), ("result", "s3", self.completed("C\n"))])

    def shown(self, channel):
        """What Chat shows of the channel's latest turn, read afresh: (its commands: (line, running, failed, output);
        its head: (what it does now, its calls counted, its last call running, that call's output)) -- the head read
        as history rebuilt and read on from a view kept before the channel's last event, the two the same."""
        def head(turn):
            last = turn.get("last") or {}
            return (turn["now"] or {}).get("text"), turn["calls"], last.get("running"), last.get("output")
        events._CALLS.clear()
        commands = [(c["text"], c["running"], c["error"], c["output"]) for c in self.commands(channel)]
        events._CALLS.clear()
        with sqlite3.connect(self.db) as conn:
            rebuilt = head(chat_backend.backend().view(conn, channel, None, 0, mode="first")["turns"][-1])
            if channel in self.following:                      # read on: the view kept at the step before, then the new
                on = head(self.following[channel].view(conn, channel, None, 0, mode="follow")["turns"][-1])
                self.assertEqual(on, rebuilt)
            else:
                self.following[channel] = chat_backend.Backend()
                self.following[channel].view(conn, channel, None, 0, mode="first")
        self.assertEqual(self.drawn(channel, cold=True), self.drawn(channel))
        return commands, rebuilt

    following: dict = {}

    def test_what_a_script_printed_shows_as_it_runs_and_only_its_end_settles_it(self):
        # a wait answers only what is new; an answer that says the script still runs is no result but its progress:
        # all it printed so far, the command still running -- till the wait that says it ended, its one result
        channel = "codex-partial"
        line = 'Script text("one"); await sleep(2000); text("two"); await sleep(2000); text("three");'
        one, two = self.running(printed="one\n"), self.running(printed="one\ntwo\n")
        self.add(self.TURN, files_test.asked("count"), *self.called(self.script("s1", line[len("Script "):]), one),
                 channel=channel)
        self.assertEqual(self.drawn(channel), [("call", "s1"), ("progress", "s1", one)])     # first yield
        self.assertEqual(self.shown(channel), ([(line, True, False, one)], (line, 1, True, one)))
        self.add(*self.called(self.wait("w1"), self.running()), channel=channel)             # an empty poll
        self.assertEqual(self.shown(channel), ([(line, True, False, one)], (line, 1, True, one)))
        self.add(*self.called(self.wait("w2"), self.running(printed="two\n")), channel=channel)   # new output
        self.assertEqual(self.drawn(channel), [("call", "s1"), ("progress", "s1", one), ("progress", "s1", two)])
        self.assertEqual(self.shown(channel), ([(line, True, False, two)], (line, 1, True, two)))
        refused = "wait was rejected by the user"
        self.add(*self.called(self.wait("w3"), refused), channel=channel)                    # a refused poll
        commands, head = self.shown(channel)
        self.assertEqual(commands, [(line, True, False, two), ("wait", False, False, refused)])
        self.assertEqual(head[1], 2)
        mark = self.top()
        self.add(*self.called(self.wait("w4"), self.completed("three\n")), channel=channel)  # its end
        whole = self.completed("one\ntwo\nthree\n")
        self.assertEqual(self.drawn(channel, after=mark, cold=True), [("result", "s1", whole)])   # a page after the script
        commands, head = self.shown(channel)
        self.assertEqual(commands, [(line, False, False, whole), ("wait", False, False, refused)])   # once, no duplicate
        self.assertEqual(head[:2], (None, 2))
        self.assertEqual([x for x in self.drawn(channel) if x[0] == "result" and x[1] == "s1"], [("result", "s1", whole)])

    def test_a_script_that_fails_after_printing_is_settled_failed_with_all_it_printed(self):
        channel = "codex-partial-failed"
        line = "sleep 3; grep -c TODO a.py"
        two = self.running(printed="one\ntwo\n")
        self.add(self.TURN, files_test.asked("count"), *self.called(self.script("s1"), self.running(printed="one\n")),
                 *self.called(self.wait("w1"), self.running(printed="two\n")), channel=channel)
        self.assertEqual(self.shown(channel), ([(line, True, False, two)], (line, 1, True, two)))
        self.add(*self.called(self.wait("w2"), self.completed("boom\n", "failed")), channel=channel)
        commands, head = self.shown(channel)
        self.assertEqual([(c[1], c[2]) for c in commands], [(False, True)])
        self.assertEqual(self.drawn(channel)[-1], ("result", "s1", self.completed("one\ntwo\nboom\n", "failed")))
        self.assertEqual(head[:2], (None, 1))

    def test_a_turn_that_ends_with_no_final_wait_keeps_what_its_script_printed(self):
        channel = "codex-partial-left"
        line = "sleep 3; grep -c TODO a.py"
        two = self.running(printed="one\ntwo\n")
        self.add(self.TURN, files_test.asked("count"), *self.called(self.script("s1"), self.running(printed="one\n")),
                 *self.called(self.wait("w1"), self.running(printed="two\n")), files_test.said("Left it running."),
                 channel=channel)
        commands, _ = self.shown(channel)
        self.assertEqual(commands, [(line, True, False, two)])
        self.add(self.TURN, files_test.asked("and now?"), files_test.said("Still going."), channel=channel)
        with sqlite3.connect(self.db) as conn:
            start = conn.execute("SELECT min(row_id) FROM events WHERE p_channel = ?", (channel,)).fetchone()[0] + 1
            nxt = conn.execute("SELECT max(row_id) FROM events WHERE p_channel = ? AND event_type_id = (SELECT "
                               "event_type_id FROM event_types WHERE name = 'user_message')", (channel,)).fetchone()[0]
            earlier = turn_files.files(conn, channel, turn_files.Span(start, nxt), "/w", "all")["commands"]
        self.assertEqual([(c["text"], c["output"]) for c in earlier], [(line, two)])

    def test_a_poll_beyond_the_lookback_leaves_the_script_what_it_printed(self):
        channel = "codex-partial-far"
        one = self.running(printed="one\n")
        shell = lambda k: {"type": "function_call", "call_id": f"c{k}", "name": "exec_command",   # noqa: E731
                           "arguments": json.dumps({"cmd": "true"})}
        self.add(self.TURN, files_test.asked("count"), *self.called(self.script("s1"), one),
                 *[x for k in range(events.WAITS_LOOKED_AT) for x in self.called(shell(k), "ok")],
                 *self.called(self.wait("w1"), self.completed("two\n")), channel=channel)
        got = self.drawn(channel, cold=True)
        self.assertEqual(got[:2], [("call", "s1"), ("progress", "s1", one)])
        self.assertEqual(got[-2:], [("call", "w1"), ("result", "w1", self.completed("two\n"))])
        commands = self.commands(channel)
        self.assertEqual((commands[0]["output"], commands[0]["running"]), (one, True))

    def test_a_refused_wait_is_its_own_command_and_the_script_runs_on(self):
        # a wait whose result is under no status head of the script's (refused, an error of the tool's) says nothing of
        # the script: it is not its end -- the wait's call is put back with its own result, the script still running
        channel = "codex-refused"
        refused = "wait was rejected by the user"
        self.add(self.TURN, files_test.asked("count"), *self.called(self.script("s1"), self.running()),
                 *self.called(self.wait("w1"), refused), channel=channel)
        want = [("call", "s1"), ("call", "w1"), ("result", "w1", refused)]
        self.assertEqual(self.drawn(channel), want)
        self.assertEqual(self.drawn(channel, cold=True), want)
        self.assertEqual([(c["text"], c["output"]) for c in self.commands(channel)],
                         [("sleep 3; grep -c TODO a.py", ""), ("wait", refused)])
        self.add(*self.called(self.wait("w2"), self.completed("2\n")), channel=channel)
        self.assertEqual(self.drawn(channel, cold=True), want + [("result", "s1", self.completed("2\n"))])
        # a wait after the script ended waits on nothing known: a command of its own, whatever it answers
        self.add(*self.called(self.wait("w3"), self.completed("")), channel=channel)
        self.assertEqual(self.drawn(channel, cold=True)[-2:], [("call", "w3"), ("result", "w3", self.completed(""))])

    def test_a_wait_whose_script_is_not_found_stays_a_command_of_its_own(self):
        channel = "codex-unmatched"
        self.add(self.TURN, files_test.asked("count"), *self.called(self.wait("w1", "99"), self.completed("2\n")),
                 *self.called(self.wait("w2", "98"), self.running("98")), channel=channel)
        want = [("call", "w1"), ("result", "w1", self.completed("2\n")), ("call", "w2"), ("result", "w2", self.running("98"))]
        self.assertEqual(self.drawn(channel), want)
        self.assertEqual(self.drawn(channel, cold=True), want)
        # its script further back than the results looked at: not certain, so as it is
        far = "codex-far"
        shell = lambda k: {"type": "function_call", "call_id": f"c{k}", "name": "exec_command",   # noqa: E731
                           "arguments": json.dumps({"cmd": "true"})}
        self.add(self.TURN, files_test.asked("count"), *self.called(self.script("s1"), self.running()),
                 *[x for k in range(events.WAITS_LOOKED_AT) for x in self.called(shell(k), "ok")],
                 *self.called(self.wait("w1"), self.completed("2\n")), channel=far)
        self.assertEqual(self.drawn(far, cold=True)[-2:], [("call", "w1"), ("result", "w1", self.completed("2\n"))])

    def test_a_late_program_does_not_match_an_earlier_codex_binding(self):
        source = ('const r = await tools.mcp__ag_apps__lighthouse_exec({code: "print(2)"});'
                  'text(r.content);')
        call = {"type": "custom_tool_call", "call_id": "old", "name": "exec", "input": source}
        channel = "codex-rebound"
        self.add(("model_call", {"kind": "turn", "harness": "codex"}), files_test.asked("count"),
                 ("reply_part", {"type": "tool_call", "payload": call}),
                 ("harness", {"switched_from": "codex", "harness": "claude"}),
                 ("harness", {"switched_from": "claude", "harness": "codex"}),
                 ("model_call", {"kind": "turn", "harness": "codex"}),
                 ("exec_started", {"run": "new", "code": "print(2)"}), channel=channel)
        event = next(e for e in self.page(channel) if e["type"] == "exec_started")
        runtime, = event["parts"]
        self.assertEqual(runtime["id"], "new")
        self.assertNotIn("parent", runtime)

    def test_a_mixed_codex_script_keeps_its_other_tool_and_wrapper_result(self):
        source = ('await tools.mcp__ag_apps__lighthouse_exec({code: program, description: label});'
                  'await tools.exec_command({cmd: "pwd"});')
        call = {"type": "custom_tool_call", "call_id": "x1", "name": "exec", "input": source}
        channel = "mixed-codex"
        self.add(("model_call", {"kind": "turn", "harness": "codex"}), files_test.asked("count"),
                 ("reply_part", {"type": "tool_call", "payload": call}),
                 ("exec_started", {"run": "r1", "code": CODE, "description": "Count TODOs"}),
                 ("exec_call", {"run": "r1", "n": 1, "chat": True, **grep()}),
                 ("exec_ended", {"run": "r1", "ok": True, "chat": True, "output": "2"}),
                 ("model_call", {"kind": "turn", "harness": "codex"}), ("tool_call", call),
                 ("tool_output", {"type": "custom_tool_call_output", "call_id": "x1", "output": "Script completed"}),
                 channel=channel)
        got = self.commands(channel)
        self.assertEqual([c["text"] for c in got[:2]], ["grep -c TODO a.py", "pwd"])
        self.assertEqual((got[-1]["id"], got[-1]["output"]), ("x1", "Script completed"))
        self.assertEqual(got[0]["program"]["text"], "Count TODOs")
        self.assertEqual(chat_backend.files("g", channel, cwd="/w")["turns"][-1]["calls"], 3)

    def test_a_codex_wrapper_keeps_the_output_of_an_unrecognized_tool(self):
        sources = [
            'const command = tools.exec_command; await tools.mcp__ag_apps__lighthouse_exec({code: "print(2)"});'
            'const result = await command({cmd: "pwd"}); text(result.output);',
            'await tools.mcp__ag_apps__lighthouse_exec({code: "print(2)"});'
            'const result = await tools["exec_command"]({cmd: "pwd"}); text(result.output);',
            'const cwd = `${(await tools["exec_command"]({cmd: "pwd"})).output}`;'
            'await tools.mcp__ag_apps__lighthouse_exec({code: "print(2)"}); text(cwd);',
            'const cmd = "pwd";'
            'await tools.mcp__ag_apps__lighthouse_exec({'
            'code: `print(${(await tools["exec_command"]({cmd})).output})`});',
        ]
        for n, source in enumerate(sources):
            with self.subTest(source=source):
                self.check_codex_wrapper_output(f"hidden-tool-{n}", source, "/work/codex")

    def test_a_codex_wrapper_keeps_a_refusal_without_a_runtime_start(self):
        source = ('await tools.mcp__ag_apps__lighthouse_exec({code: "print(2)"});'
                  'const result = await tools.mcp__ag_apps__lighthouse_exec({code: ""}); text(result.content);')
        self.check_codex_wrapper_output("refused", source, "lighthouse_exec: `code`, the Python program to run")

    def check_codex_wrapper_output(self, channel, source, output):
        call = {"type": "custom_tool_call", "call_id": "x1", "name": "exec", "input": source}
        result = {"type": "custom_tool_call_output", "call_id": "x1", "output": f"Script completed\nOutput:\n{output}"}
        self.add(("model_call", {"kind": "turn", "harness": "codex"}), files_test.asked("count"),
                 ("reply_part", {"type": "tool_call", "payload": call}),
                 ("exec_started", {"run": "r1", "code": "print(2)", "description": "Count TODOs"}),
                 ("exec_ended", {"run": "r1", "ok": True, "chat": True, "output": "2"}),
                 ("model_call", {"kind": "turn", "harness": "codex"}), ("tool_call", call), ("tool_output", result),
                 channel=channel)
        got = self.commands(channel)
        self.assertEqual(len(got), 2)
        self.assertEqual(got[0]["program"]["id"], "r1")
        self.assertIn(output, got[1]["output"])
        with sqlite3.connect(self.db) as conn:
            turn = chat_backend.backend().view(conn, channel, None, 0, mode="first")["turns"][-1]
        self.assertEqual(turn["calls"], 2)

    def call_part(self, channel, cid):
        return next(p for e in self.page(channel) for p in e["parts"] if p["kind"] == "call" and p.get("id") == cid)

    def test_a_cut_output_is_not_its_call_s_whole(self):
        cut = {**grep(), "output": '{"output": "2\\n' + "x" * 10 + '\n... [9000 characters cut] ...'}
        self.assertEqual(programs.cut(cut), True)
        self.assertEqual(programs.cut(grep()), False)
        (_, _, _, got), = programs.split({"run": "r1", "calls": [{**cut, "run": "r1", "n": 1}]})[0]
        self.assertEqual(got[2:], (False,))                       # not its own: what it read of a file, not known where

    def test_its_calls_count_as_commands_so_its_messages_and_the_reply_come_after_them(self):
        # Chat places a message after the commands before it (heads.ts: `after`); a program's call carries its calls,
        # as a script's does, so they count each -- not the program as one, its messages put among its calls
        self.add(("model_call", {"kind": "turn", "harness": "claude"}), files_test.asked("count"),
                 *native_records(RUN_ONE, "x1", CODE, [say("Counting."), grep(), notes(), say("Two found.", PERSISTENT_MESSAGE)]),
                 files_test.call("x1", EXEC, {"code": CODE}), files_test.result("x1", "2\n"),
                 files_test.said("Done."), channel="p7")                   # (the call stored after its run: live order)
        call = next(p for e in self.page("p7") for p in e["parts"] if p["kind"] == "call")
        self.assertEqual([c["name"] for c in call["calls"]], ["chat_say", "executor_run", "notes_add", "chat_say"])
        got = chat_backend.files("g", "p7", cwd="/w")
        self.assertEqual([c["text"] for c in got["commands"]],              # its says each a command in its place
                         ["chat_say: Counting.", "grep -c TODO a.py", "notes_add", "chat_say: Two found."])
        self.assertEqual(got["turns"][-1]["calls"], 4)
        self.assertEqual([(r.get("text"), r.get("after")) for r in got["turns"][-1]["replies"] if r.get("kind") == "text"],
                         [("Counting.", 4), ("Two found.", 4), ("Done.", 4)])   # and its messages after them all

    def test_its_calls_are_never_cut_from_a_page_so_a_long_write_still_counts_each(self):
        # a page's preview cuts a long body (events.py's `cut`) -- but never a program's calls as a list, only each
        # call's own strings: else a program that wrote a long file counted as its first call alone, and Chat placed
        # the reply before the rest of its commands (25b7ac4e: 76 commands after the reply)
        long = "x" * (events.PREVIEW * 2)
        writes = [{"tool": "executor_write", "kind": "machine", "short": "write",
                   "input": {"path": f"/w/{name}", "content": long}, "ok": True, "output": "written"}
                  for name in ("a.py", "b.py")]
        self.add(("model_call", {"kind": "turn", "harness": "claude"}), files_test.asked("write them"),
                 *native_records(RUN_ONE, "x1", CODE, [*writes, grep()]),
                 files_test.call("x1", EXEC, {"code": CODE}), files_test.result("x1", "2\n"),
                 files_test.said("Written."), channel="p12")
        e = next(e for e in self.page("p12") if any(p["kind"] == "call" for p in e["parts"]))
        k, call = next((k, p) for k, p in enumerate(e["parts"]) if p["kind"] == "call")
        self.assertEqual([c["name"] for c in call["calls"]], ["executor_write", "executor_write", "executor_run"])
        self.assertNotIn(["parts", k, "calls"], [c["path"] for c in e["cut"]])            # the list whole
        self.assertIn(["parts", k, "calls", 1, "input", "content"], [c["path"] for c in e["cut"]])   # its strings cut
        self.assertEqual(len(call["calls"][1]["input"]["content"]), events.PREVIEW)
        got = chat_backend.files("g", "p12", cwd="/w")
        self.assertEqual(len(got["commands"]), 3)
        self.assertEqual(got["turns"][-1]["calls"], 3)
        self.assertEqual([(r.get("text"), r.get("after")) for r in got["turns"][-1]["replies"] if r.get("kind") == "text"],
                         [("Written.", 3)])                                   # after all three, none left after it

    def test_a_program_that_printed_nothing_leaves_its_last_calls_own_output(self):
        self.add(("model_call", {"kind": "turn", "harness": "claude"}), files_test.asked("count"),
                 files_test.call("x1", EXEC, {"code": CODE}), *native_records(RUN_ONE, "x1", CODE, [notes(), grep("3\n")]),
                 files_test.result("x1", "(no output)"), channel="p6")
        got = chat_backend.files("g", "p6", cwd="/w")["commands"]
        self.assertEqual([(c["text"], c["output"]) for c in got], [("notes_add", "added"), ("grep -c TODO a.py", "3\n")])

    def test_a_retry_of_the_same_code_takes_its_own_run_the_latest_before_its_result(self):
        self.add(("model_call", {"kind": "turn", "harness": "claude"}), files_test.asked("count"),
                 files_test.call("x1", EXEC, {"code": CODE}), *native_records(RUN_ONE, "x1", CODE, [grep("1\n")], ok=False),
                 files_test.result("x1", "failed", True),
                 files_test.call("x2", EXEC, {"code": CODE}), *native_records(RUN_TWO, "x2", CODE, [grep("2\n"), notes()]),
                 files_test.result("x2", "2\n"), channel="p2")
        events._CALLS.clear()                        # (read again, its calls kept nowhere: found in the log)
        got = self.commands("p2")
        self.assertEqual([(c["call"]["name"], c["output"]) for c in got],          # each program its own run's
                         [("executor_run", "1\n"), ("executor_run", "2\n"), ("notes_add", "added")])
        self.assertEqual([(c["program"]["id"], c["program"]["error"], c["program"].get("output")) for c in got],
                         [("x1", True, "failed"), ("x2", False, "2\n"), ("x2", False, None)])   # (each program's
        # row: how it went, what it printed)
        conn = sqlite3.connect(self.db)
        rows = {cid: row for row, cid in conn.execute(
            "SELECT row_id, json_extract(payload_json, '$.content[0].tool_use_id') FROM events WHERE p_channel = 'p2' "
            "AND event_type_id = (SELECT event_type_id FROM event_types WHERE name = 'tool_output')")}
        self.assertEqual(programs.run_of(conn, "p2", rows["x1"], {"code": CODE})["run"], RUN_ONE)
        self.assertEqual(programs.run_of(conn, "p2", rows["x2"], {"code": CODE})["run"], RUN_TWO)
        self.assertIsNone(programs.run_of(conn, "p2", rows["x2"], {"code": CODE + "\n# another"}))
        conn.close()

    def result_row(self, conn, channel, cid):
        return conn.execute(
            "SELECT row_id FROM events WHERE p_channel = ? AND json_extract(payload_json, '$.content[0].tool_use_id') = ? "
            "AND event_type_id = (SELECT event_type_id FROM event_types WHERE name = 'tool_output')",
            (channel, cid)).fetchone()[0]

    def test_its_run_is_read_back_from_its_result_not_through_every_row_of_a_long_session(self):
        # its run a few rows before its result, found reading those alone however long the session before them: read
        # through the channel's own index for a span of rows, a lookup read every row the channel has (80 ms on a
        # session of 45,000 rows, two for each lighthouse_exec call a page holds -- a long session's first read in Chat)
        def steps(channel):
            conn = sqlite3.connect(self.db)
            row, n = self.result_row(conn, channel, "x1"), [0]

            def step():
                n[0] += 1
            conn.set_progress_handler(step, 100)
            got = programs.run_of(conn, channel, row, {"code": CODE})
            conn.close()
            return (got["run"], [c["n"] for c in got["calls"]]), n[0]
        program = (files_test.call("x1", EXEC, {"code": CODE}), *run_records("r1", CODE, [grep(), notes()]),
                   files_test.result("x1", "2\n"))
        self.add(("model_call", {"kind": "turn", "harness": "claude"}), files_test.asked("count"), *program,
                 channel="p9")
        self.add(("model_call", {"kind": "turn", "harness": "claude"}), files_test.asked("count"),
                 *[files_test.said(f"step {k}") for k in range(3000)], *program, channel="p10")
        (short, few), (long, many) = steps("p9"), steps("p10")
        self.assertEqual(short, ("r1", [1, 2]))
        self.assertEqual(long, ("r1", [1, 2]))
        self.assertLess(many, 2 * few + 20)

    def test_a_call_recorded_after_its_runs_end_is_still_its(self):
        # a call still in flight as its program ended is cancelled, and recorded as refused once the run's end is:
        # still before the result, and its run's (its end counts it), read back from the result
        self.add(("model_call", {"kind": "turn", "harness": "claude"}), files_test.asked("count"),
                 files_test.call("x1", EXEC, {"code": CODE}), *run_records("r1", CODE, [grep(), notes(), notes()])[:2],
                 run_records("r1", CODE, [grep(), notes(), notes()])[-1],
                 ("exec_call", {"run": "r1", "n": 3, "took": 0.01, **notes("notes_add: cancelled"), "ok": False}),
                 files_test.result("x1", "2\n"), channel="p11")
        conn = sqlite3.connect(self.db)
        got = programs.run_of(conn, "p11", self.result_row(conn, "p11", "x1"), {"code": CODE})
        conn.close()
        self.assertEqual([(c["n"], c["ok"]) for c in got["calls"]], [(1, True), (2, True), (3, False)])

    def test_another_channels_run_of_the_same_code_is_never_its(self):
        self.add(("model_call", {"kind": "turn", "harness": "claude"}), files_test.asked("count"),
                 files_test.call("x1", EXEC, {"code": CODE}), channel="p3")
        self.add(*run_records("theirs", CODE, [grep("9\n"), notes()]), channel="other")   # (between its call and result)
        self.add(files_test.result("x1", "(no output)"), channel="p3")
        got = chat_backend.files("g", "p3", cwd="/w")["commands"]
        self.assertEqual([(c["text"], c["output"]) for c in got], [("ag-apps · lighthouse_exec", "(no output)")])

    def test_its_say_is_the_agents_message_at_its_result_once_not_again_when_the_agent_repeats_it(self):
        self.add(("model_call", {"kind": "turn", "harness": "claude"}), files_test.asked("count the TODOs"),
                 files_test.call("x1", EXEC, {"code": CODE}),
                 *native_records(RUN_ONE, "x1", CODE, [say("Counting the TODOs."), grep(), say("Two found.", PERSISTENT_MESSAGE)]),
                 files_test.result("x1", "2\n"),
                 files_test.call("s1", "mcp__ag-apps__chat_say", {"text": "Two found.", "type": PERSISTENT_MESSAGE}),
                 files_test.result("s1", "Shown."),
                 files_test.call("s2", "mcp__ag-apps__chat_say", {"text": "Done counting.", "type": PROGRESS_UPDATE}),
                 files_test.result("s2", "Shown."), files_test.said("Two TODOs, in a.py."), channel="p4")
        # the page: its messages before its result, in the program's order; the call's own chat_say after
        said = [(p.get("text"), p.get("message_type")) for e in self.page("p4") for p in e["parts"]
                if p["kind"] == "text" and p.get("role") == "assistant"]
        self.assertEqual(said, [("Counting the TODOs.", PROGRESS_UPDATE), ("Two found.", PERSISTENT_MESSAGE),
                                ("Two found.", PERSISTENT_MESSAGE), ("Done counting.", PROGRESS_UPDATE),
                                ("Two TODOs, in a.py.", None)])
        # Chat: once each, where the program said it -- the agent's repeat left out, its other message kept
        replies = chat_backend.files("g", "p4", cwd="/w")["turns"][-1]["replies"]
        self.assertEqual([(r.get("text"), r.get("message_type")) for r in replies if r.get("kind") == "text"],
                         [("Counting the TODOs.", PROGRESS_UPDATE), ("Two found.", PERSISTENT_MESSAGE),
                          ("Done counting.", PROGRESS_UPDATE), ("Two TODOs, in a.py.", None)])
        self.assertTrue(all("_byCall" not in r for r in replies))
        # and its commands: its says each one in its place, among its calls; the agent's own chat_say calls none
        self.assertEqual([c["text"] for c in chat_backend.files("g", "p4", cwd="/w")["commands"]],
                         ["chat_say: Counting the TODOs.", "grep -c TODO a.py", "chat_say: Two found."])

    def test_a_say_the_platform_refused_is_a_failed_command_and_no_message(self):
        # lighthouse.say where the platform has no chat_say (Chat not installed: "no such tool"): the program's command,
        # failed, in its place -- never the agent's message, which no one was shown
        refused = {**say("Counted."), "ok": False, "output": "chat_say: no such tool of the apps installed (lighthouse)"}
        self.add(("model_call", {"kind": "turn", "harness": "claude"}), files_test.asked("count"),
                 *native_records(RUN_ONE, "x1", CODE, [grep(), refused], ok=False), files_test.call("x1", EXEC, {"code": CODE}),
                 files_test.result("x1", "Traceback ...", True), files_test.said("Done."),
                 channel="p21")                                              # (the call stored after its run: live order)
        got = chat_backend.files("g", "p21", cwd="/w")
        self.assertEqual([(c["text"], c["error"]) for c in got["commands"]],
                         [("grep -c TODO a.py", False), ("chat_say: Counted.", True)])
        self.assertEqual([(r.get("text"), r.get("after")) for r in got["turns"][-1]["replies"] if r.get("kind") == "text"],
                         [("Done.", 2)])

    def test_a_program_with_no_run_recorded_is_its_call_alone(self):
        self.add(("model_call", {"kind": "turn", "harness": "claude"}), files_test.asked("count"),
                 files_test.call("x1", EXEC, {"code": CODE}), files_test.result("x1", "refused"), channel="p5")
        self.assertEqual([(c["text"], c["output"]) for c in self.commands("p5")], [("ag-apps · lighthouse_exec", "refused")])
        self.assertTrue(programs.is_program("mcp__ag-apps__lighthouse_exec") and programs.is_program("ag-apps/lighthouse_exec"))
        self.assertTrue(programs.is_program("mcp__ag-apps__galaxia_exec"))  # (stored before the rename)
        self.assertFalse(programs.is_program("lighthouse_exec_x") or programs.is_program("Bash"))


if __name__ == "__main__":
    unittest.main()
