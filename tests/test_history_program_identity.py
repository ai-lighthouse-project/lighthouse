"""Program rows stay independent until the channel has unique direct-call evidence."""
import os
import sqlite3
import unittest
from contextlib import closing
from uuid import uuid4

import _suite_home  # noqa: F401 - isolate the test home before Chat is imported
import chat_backend
import test_platform_files as file_events
from test_history_programs import CODE, EXEC, grep, run_records, say
from lighthouse.agents.knowledge.history import turn_files
from lighthouse.agents.knowledge.history.program_identity import ProgramRows


class IdentityTest(unittest.TestCase):
    setUp = file_events.FilesTest.setUp
    add = file_events.FilesTest.add

    def check_transition(self, harness):
        channel, slot = "mixed", "call-one"
        legacy, exact, conflict = [str(uuid4()) for _ in range(3)]
        hint = {"harness": harness, "call_id": slot}
        if harness == "claude":
            call = file_events.call(slot, EXEC, {"code": CODE})
            result = file_events.result(slot, "raw answer")
        else:
            call = ("tool_call", {"type": "function_call", "id": "item-one", "call_id": slot, "name": EXEC,
                                  "arguments": '{"code":"same"}'})
            result = ("tool_output", {"type": "function_call_output", "call_id": slot, "output": "raw answer"})
            hint["item_id"] = "item-one"
        self.add(("model_call", {"kind": "turn", "harness": harness}), file_events.asked("Test"), call,
                 *run_records(legacy, CODE, [grep("legacy")]), result, channel=channel)
        backend = chat_backend.backend()
        backend.forget(channel)
        state = os.path.join(self.tmp.name, "chat-cache.json")

        def check(replies, commands):
            with closing(sqlite3.connect(self.db)) as db:
                rows = turn_files.files(db, channel, turn_files.Span(1), "/w")["commands"]
                self.assertEqual([(r["id"], r["output"].strip()) for r in rows], commands)
                current = backend.view(db, channel, None, 0)["turns"]
                self.assertEqual(current[-1]["calls"], len(rows))
                self.assertEqual([r["text"] for r in current[-1]["replies"] if r["kind"] == "text"], replies)
                if os.path.exists(state):
                    backend.forget(channel)
                    self.assertTrue(backend.load(channel, state)["loaded"])
                    self.assertEqual(backend.view(db, channel, None, 0)["turns"], current)
                self.assertEqual(backend.view(db, channel, None, 0, mode="whole")["turns"], current)
                self.assertEqual(backend.view(db, channel, None, 0, mode="fresh")["turns"], current)
                backend.save(channel, state)

        legacy_row = (legacy + ":1", "legacy")
        raw = (slot, "raw answer")
        check([], [raw, legacy_row])
        # The end and duplicated child arrive after Chat saved the unmatched output.
        child, message, end = run_records(exact, CODE, [grep("exact"), say("seen")])
        end[1]["native_call"] = hint
        self.add(end, end, child, child, message, channel=channel)
        exact_rows = [(exact + ":1", "exact"), (exact + ":2", "Shown.")]
        check(["seen"], [*exact_rows, legacy_row])
        another = run_records(conflict, CODE, [grep("different")])
        another[-1][1]["native_call"] = hint
        self.add(*another, channel=channel)
        check(["seen"], [raw, legacy_row, *exact_rows, (conflict + ":1", "different")])

    def test_claude_late_end_without_start(self):
        self.check_transition("claude")

    def test_codex_direct_slot(self):
        self.check_transition("codex")

    def test_same_call_id_on_two_harnesses_in_one_channel_keeps_both_runs(self):
        channel, slot = "switched", "shared-call"
        claude_run, codex_run = str(uuid4()), str(uuid4())
        old = run_records(claude_run, CODE, [grep("old")])
        old[-1][1]["native_call"] = {"harness": "claude", "call_id": slot}
        new = run_records(codex_run, CODE, [grep("new")])
        new[-1][1]["native_call"] = {"harness": "codex", "call_id": slot, "item_id": "item"}
        self.add(file_events.call(slot, EXEC, {"code": CODE}), *old, file_events.result(slot, "old raw"),
                 ("tool_call", {"type": "function_call", "call_id": slot, "id": "item", "name": EXEC}),
                 *new, ("tool_output", {"type": "function_call_output", "call_id": slot}), channel=channel)
        with closing(sqlite3.connect(self.db)) as db:
            index = ProgramRows(db, channel)
            self.assertEqual(index.match(("claude", slot)), claude_run)
            self.assertEqual(index.match(("codex", slot)), codex_run)

    def test_only_the_proven_slot_changes_in_a_multi_result_message(self):
        channel, run = "parallel", str(uuid4())
        call = file_events.call("one", EXEC, {"code": CODE})
        call[1]["content"] += file_events.call("two", EXEC, {"code": CODE})[1]["content"]
        result = file_events.result("one", "first raw")
        result[1]["content"] += file_events.result("two", "second raw")[1]["content"]
        self.add(("model_call", {"kind": "turn", "harness": "claude"}), file_events.asked("Test"),
                 call, result, channel=channel)
        backend = chat_backend.backend()
        backend.forget(channel)
        with closing(sqlite3.connect(self.db)) as db:
            self.assertEqual(backend.view(db, channel, None, 0)["turns"][-1]["calls"], 2)
            rec = run_records(run, CODE, [grep("native"), say("bound")])
            rec[-1][1]["native_call"] = {"harness": "claude", "call_id": "two"}
            self.add(*rec, channel=channel)
            cmds = turn_files.files(db, channel, turn_files.Span(1), "/w")["commands"]
            self.assertEqual([(c["id"], c["output"].strip()) for c in cmds],
                             [("one", "first raw"), (run + ":1", "native"), (run + ":2", "Shown.")])
            self.assertEqual(backend.view(db, channel, None, 0)["turns"][-1]["calls"], 3)
            self.add(file_events.call("two", "Read", {"file_path": "other.py"}), channel=channel)
            current = backend.view(db, channel, None, 0)["turns"]
            self.assertEqual(current, backend.view(db, channel, None, 0, mode="fresh")["turns"])
            cmds = turn_files.files(db, channel, turn_files.Span(1), "/w")["commands"]
            self.assertIn(("two", "second raw"), [(c["id"], c["output"].strip()) for c in cmds])

    def test_shared_wrapper_item_does_not_name_a_nested_result(self):
        channel = "wrapped"
        wrapper = {"type": "custom_tool_call", "call_id": "outer", "id": "item", "name": "exec",
                   "input": 'await tools.mcp__ag_apps__lighthouse_exec({code:"a"}); '
                            'await tools.mcp__ag_apps__lighthouse_exec({code:"b"});'}
        raw = "raw [lighthouse-exec-run=" + str(uuid4()) + "]"
        self.add(("model_call", {"kind": "turn", "harness": "codex"}), file_events.asked("test"),
                 ("tool_call", wrapper), ("tool_output", {"type": "custom_tool_call_output", "call_id": "outer",
                                                          "output": raw}), channel=channel)
        for n in range(2):
            rec = run_records(str(uuid4()), CODE, [grep(str(n))])
            rec[-1][1]["native_call"] = {"harness": "codex", "call_id": f"inner-{n}", "item_id": "item"}
            self.add(*rec, channel=channel)
        with closing(sqlite3.connect(self.db)) as db:
            commands = turn_files.files(db, channel, turn_files.Span(1), "/w")["commands"]
            self.assertEqual([c["output"].strip() for c in commands], [raw, "0", "1"])
