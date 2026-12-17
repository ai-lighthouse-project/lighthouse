"""An event's payload kept with its keys in the order its harness sent them (the context store's `row_of`), and the
Claude hook's requests append-only byte for byte because of it: a model reads a tool call's arguments in the order
they are sent, and a stored tool_use re-sent with its input's keys sorted -- lighthouse_exec's description before its
code, Edit's old_string before its new_string -- changed the prompt once that call was no longer the newest, so the
prompt cache read no further than the call before it (DESIGN.md, "Step 33", 33.3's 4th task, found 1). An event stays
the same event by its id whichever order its payload was stored in."""
import asyncio
import json
import os
import sqlite3
import sys
import tempfile
import unittest
from types import SimpleNamespace

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

import _suite_home  # noqa: E402,F401 - the suite's home, never the user's, before anything reads one
from lighthouse.agents.context.store import connection  # noqa: E402
from lighthouse.agents.context import building as ag_home  # noqa: E402
from context_lines import server_for, Typed, Requests  # noqa: E402
from lighthouse.agents.context.store import operations as store  # noqa: E402
from lighthouse.agents.context.store import paths, schema  # noqa: E402
from lighthouse.agents.context.interface import Event  # noqa: E402
from lighthouse.agents.execution.harnesses.claude import hook as claude_hook  # noqa: E402
from lighthouse.agents.execution.harnesses.claude import adaptor as claude_adaptor  # noqa: E402

#: A tool call whose arguments the model wrote out of alphabetical order, as lighthouse_exec's usually are.
CALL = {"type": "tool_use", "id": "toolu_1", "name": "mcp__ag-apps__lighthouse_exec",
        "input": {"description": "List the files", "code": "print(lighthouse.machine.list())"}}


class StoreTest(unittest.TestCase):
    def setUp(self):
        self.addCleanup(connection.release)
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.conn = sqlite3.connect(os.path.join(self.tmp.name, "g.db"))
        self.addCleanup(self.conn.close)
        schema.create(self.conn)
        self.conn.execute("INSERT INTO event_types (name, created_at) VALUES ('tool_call', '')")
        self.type_id = self.conn.execute("SELECT event_type_id FROM event_types WHERE name = 'tool_call'").fetchone()[0]
        self.tok = SimpleNamespace(count=lambda text: len(text.split()))

    def add(self, event_id, payload):
        return store.insert(self.conn, Event(self.type_id, payload, id=event_id), self.tok)

    def test_a_payload_is_stored_and_read_back_with_its_keys_in_the_order_given(self):
        self.add("a", CALL)
        raw = self.conn.execute("SELECT payload_json FROM events").fetchone()[0]
        self.assertEqual(raw, json.dumps(CALL, ensure_ascii=False))
        payload = store.rows(self.conn)[0].payload
        self.assertEqual(list(payload), ["type", "id", "name", "input"])
        self.assertEqual(list(payload["input"]), ["description", "code"])

    def test_an_event_stored_sorted_before_and_sent_again_in_its_own_order_is_the_same_event(self):
        """Stored before this change (its payload's keys sorted), the event the harness sends again is recognised by
        its id: one row, its text as stored. Two events are never one for their payloads' order alone."""
        before = json.loads(json.dumps(CALL, sort_keys=True))
        first = self.add("a", before)
        self.assertIsNotNone(first)
        self.assertIsNone(self.add("a", CALL))                               # the same event: not stored again
        self.assertEqual(self.conn.execute("SELECT count(*) FROM events").fetchone()[0], 1)
        self.assertEqual(self.conn.execute("SELECT payload_json FROM events").fetchone()[0],
                         json.dumps(before, ensure_ascii=False))
        self.assertIsNotNone(self.add("b", CALL))                            # another id: another event
        self.assertEqual(self.conn.execute("SELECT count(*) FROM events").fetchone()[0], 2)

    def test_a_piece_s_id_does_not_depend_on_its_keys_order(self):
        """The Claude adaptor's ids -- Continuity's matching of stored events to the request -- hash the piece with its
        keys sorted: a piece stored sorted before this change and the same piece in Claude Code's order are one."""
        sorted_call = json.loads(json.dumps(CALL, sort_keys=True))
        self.assertEqual(claude_adaptor.piece_key(CALL), claude_adaptor.piece_key(sorted_call))


def bare(value):
    """`value` without cache_control anywhere: Claude Code moves its markers from call to call."""
    if isinstance(value, dict):
        return {k: bare(v) for k, v in value.items() if k != "cache_control"}
    if isinstance(value, list):
        return [bare(v) for v in value]
    return value


class HookTest(unittest.TestCase):
    """The Claude hook, the real context manager server behind it, on a throwaway home: a three-call tool loop."""

    def setUp(self):
        self.addCleanup(connection.release)
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        saved = paths.TRACE_DIR, paths.HOME
        paths.HOME = self.tmp.name
        paths.TRACE_DIR = os.path.join(paths.HOME, "groups")
        ag_home._HOMES.clear()
        self.addCleanup(lambda: (setattr(paths, "TRACE_DIR", saved[0]), setattr(paths, "HOME", saved[1]),
                                 ag_home._HOMES.clear()))
        server = server_for()

        class Local(Typed):
            async def request(self, op, body=None, timeout=None):
                return server.answer(dict(body or {}, op=op, id=1))

            async def stop(self):
                pass

        self.hook = claude_hook.ClaudeHook(context=Requests(lambda gatherer: Local()), log=lambda g, l: None,
                                           count="off", files="off")

    def send(self, messages):
        req = SimpleNamespace(method="POST", path="/v1/messages", label="g", headers={"X-Claude-Code-Session-Id": "s"},
                              body={"model": "m", "tools": [{"name": "mcp__ag-apps__lighthouse_exec"}],
                                    "messages": messages}, state={})
        out = asyncio.run(self.hook(req))
        self.assertIsNotNone(out, "ag's context, not the request as it came")
        return out["messages"]

    def test_each_request_starts_with_the_one_before_byte_for_byte(self):
        def call(n):
            return {"role": "assistant", "content": [
                {"type": "thinking", "thinking": "", "signature": f"sig{n}"},
                {"type": "tool_use", "id": f"toolu_{n}", "name": "mcp__ag-apps__lighthouse_exec",
                 "input": {"description": f"Step {n}", "code": f"print({n})"}}]}

        def result(n):
            return {"role": "user", "content": [{"type": "tool_result", "tool_use_id": f"toolu_{n}",
                                                 "content": [{"type": "text", "text": f"{n}\n"}],
                                                 "cache_control": {"type": "ephemeral"}}]}
        first = [{"role": "user", "content": [{"type": "text", "text": "Do the three steps.",
                                               "cache_control": {"type": "ephemeral"}}]}]
        requests = [first + [call(1), result(1)],
                    first + [call(1), result(1), call(2), result(2)],
                    first + [call(1), result(1), call(2), result(2), call(3), result(3)]]
        sent = [self.send(json.loads(json.dumps(r))) for r in requests]
        for before, after in zip(sent, sent[1:]):
            for i, message in enumerate(before):            # serialized as sent: no sorting, the markers left out
                self.assertEqual(json.dumps(bare(after[i]), ensure_ascii=False),
                                 json.dumps(bare(message), ensure_ascii=False), f"message {i} changed")
        inputs = [b["input"] for m in sent[-1] for b in m["content"] if isinstance(b, dict) and b.get("type") == "tool_use"]
        self.assertEqual([list(i) for i in inputs], [["description", "code"]] * 3)


if __name__ == "__main__":
    unittest.main()
