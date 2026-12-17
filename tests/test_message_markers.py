"""The relay's taking of a message type's marker off an answer as it streams to the harness, and its putting it back
on the harness's next request (lighthouse/agents/execution/model_calls/message_markers.py): only a whole marker at a text
block's very start, held until whole; anything else byte for byte as it came; restored exactly, or passed untouched."""
import json
import os
import tempfile
import unittest

import _suite_home  # noqa: E402,F401 - the suite's home, never the user's, before anything reads one
try:
    from aiohttp import web
    from aiohttp.test_utils import TestClient, TestServer
except ImportError:  # pragma: no cover - the relay needs aiohttp
    web = None

from lighthouse.agents.execution.model_calls import relay
from lighthouse.agents.execution.model_calls.message_markers import Markers, Stripper, could_be


def sse(*events):
    return b"".join(b"event: " + e["type"].encode() + b"\ndata: " + json.dumps(e).encode() + b"\n\n" for e in events)


def start(i, kind="text", **block):
    return {"type": "content_block_start", "index": i, "content_block": {"type": kind, **({"text": ""} if kind == "text" else {}), **block}}


def text(i, t):
    return {"type": "content_block_delta", "index": i, "delta": {"type": "text_delta", "text": t}}


def stop(i):
    return {"type": "content_block_stop", "index": i}


HEAD = [{"type": "message_start", "message": {"id": "msg_1", "role": "assistant", "content": []}}]
TAIL = [{"type": "message_delta", "delta": {"stop_reason": "end_turn"}}, {"type": "message_stop"}]


def run(stream, pieces=None):
    """The stream through a Stripper, in `pieces` (None: one chunk) -> (what the harness got, what was kept)."""
    kept = []
    s = Stripper(lambda words, marker: kept.append((words, marker)))
    chunks = [stream] if pieces is None else [stream[i:i + pieces] for i in range(0, len(stream), pieces)]
    out = b"".join(s.feed(c) for c in chunks) + s.end()
    return out, kept


def texts(out):
    """Each text block's words as the harness reads them, by index."""
    got = {}
    for raw in out.split(b"\n\n"):
        for line in raw.decode().splitlines():
            if line.startswith("data:"):
                d = json.loads(line[5:])
                if d.get("type") == "content_block_delta" and d["delta"].get("type") == "text_delta":
                    got[d["index"]] = got.get(d["index"], "") + d["delta"]["text"]
    return got


class StripperTest(unittest.TestCase):
    def test_thinking_text_and_a_tool_call_the_text_s_marker_alone_taken_off(self):
        thinking = [start(0, "thinking", thinking=""), {"type": "content_block_delta", "index": 0,
                    "delta": {"type": "thinking_delta", "thinking": "[type=progress_update] not words"}}, stop(0)]
        tool = [start(2, "tool_use", id="toolu_1", name="Bash", input={}),
                {"type": "content_block_delta", "index": 2, "delta": {"type": "input_json_delta", "partial_json": "{}"}}, stop(2)]
        stream = sse(*HEAD, *thinking, start(1), text(1, "[type=progress_update]\n\nChecking the logs."), stop(1), *tool, *TAIL)
        out, kept = run(stream)
        self.assertEqual(texts(out), {1: "Checking the logs."})
        self.assertEqual(kept, [("Checking the logs.", "[type=progress_update]\n\n")])
        self.assertIn(sse(*thinking), out)                       # thinking and the tool call byte for byte
        self.assertIn(sse(*tool, *TAIL), out)

    def test_a_marker_split_across_deltas_held_until_whole_at_any_chunking(self):
        stream = sse(*HEAD, start(0), text(0, "[ty"), {"type": "ping"}, text(0, "pe=persistent_"),
                     text(0, "message]\n"), text(0, "\nHel"), text(0, "lo."), stop(0), *TAIL)
        for pieces in (None, 1, 7, 50):
            out, kept = run(stream, pieces)
            self.assertEqual(texts(out), {0: "Hello."}, pieces)
            self.assertEqual(kept, [("Hello.", "[type=persistent_message]\n\n")], pieces)
            self.assertNotIn(b"[ty", out)
            self.assertIn(b'"type": "ping"', out)                 # what came meanwhile, still there

    def test_a_text_that_only_begins_like_one_or_has_one_later_passes_byte_for_byte(self):
        for words in (["[type=final] Done."], ["[ty", "pe=other] x"], ["[typo] x"], ["Done [type=progress_update]"],
                      ["   ", "plain"], ["[type=progress_update", "x] no"]):
            stream = sse(*HEAD, start(0), *(text(0, w) for w in words), stop(0), *TAIL)
            out, kept = run(stream)
            self.assertEqual(out, stream, words)
            self.assertEqual(kept, [], words)

    def test_two_text_blocks_each_its_own_marker(self):
        stream = sse(*HEAD, start(0), text(0, "[type=progress_update] Looking."), stop(0),
                     start(1), text(1, "[type=persistent_message]\nFound it."), stop(1), *TAIL)
        out, kept = run(stream)
        self.assertEqual(texts(out), {0: "Looking.", 1: "Found it."})
        self.assertEqual(kept, [("Looking.", "[type=progress_update] "), ("Found it.", "[type=persistent_message]\n")])

    def test_a_stream_cut_mid_marker_gives_what_was_held_as_it_came(self):
        cut = sse(*HEAD, start(0), text(0, "[type=persis"))
        s = Stripper(lambda *a: None)
        self.assertEqual(s.feed(cut), sse(*HEAD, start(0)))      # its start held
        self.assertEqual(s.end(), sse(text(0, "[type=persis")))  # (Esc: the harness given it as it came)

    def test_the_prefix_test(self):
        for t in ("", "  ", "[", "[ty", "[type", "[type =", "[type=pro", "[type=progress_update", "[type=progress_update "):
            self.assertTrue(could_be(t), t)
        for t in ("x", "[x", "[type:", "[type=prog x", "[type=other", "[" + " " * 70):
            self.assertFalse(could_be(t), t)


class MarkersTest(unittest.TestCase):
    def body(self, *said):
        return {"model": "m", "messages": [{"role": "user", "content": "[type=persistent_message] mine"},
                                           *({"role": "assistant", "content": s} for s in said)]}

    def test_restored_exactly_on_the_text_the_harness_got_anything_else_untouched(self):
        m = Markers()
        stream = sse(*HEAD, start(0), text(0, "[type=persistent_message]\n\nFixed it."), stop(0), *TAIL)
        out, kept = run(stream)
        for words, marker in kept:
            m.add("live", words, marker)
        body = self.body([{"type": "thinking", "thinking": "t", "signature": "s"},
                          {"type": "text", "text": texts(out)[0]},
                          {"type": "tool_use", "id": "toolu_1", "name": "Bash", "input": {}}],
                         [{"type": "text", "text": "A summary after a compaction."}], "Fixed it.")
        before = json.loads(json.dumps(body))
        self.assertTrue(m.restore("live", body))
        self.assertEqual(body["messages"][1]["content"][1]["text"], "[type=persistent_message]\n\nFixed it.")
        self.assertEqual(body["messages"][3]["content"], "[type=persistent_message]\n\nFixed it.")   # (a string's too)
        before["messages"][1]["content"][1]["text"] = body["messages"][1]["content"][1]["text"]
        before["messages"][3]["content"] = body["messages"][3]["content"]
        self.assertEqual(body, before)                           # nothing else changed: the user's, the summary
        self.assertFalse(m.restore("other", self.body("Fixed it.")))   # another relay label's: not its
        self.assertFalse(Markers().restore("live", self.body("Fixed it.")))

    def test_kept_across_a_restart_in_its_file(self):
        with tempfile.TemporaryDirectory() as home:
            Markers.of_home(home).add("live", "Done.", "[type=persistent_message]\n")
            again = Markers.of_home(home)
            body = self.body("Done.")
            self.assertTrue(again.restore("live", body))
            self.assertEqual(body["messages"][1]["content"], "[type=persistent_message]\nDone.")
            with open(os.path.join(home, "run", "message_markers.jsonl")) as fh:
                line = fh.read()
            self.assertNotIn("Done.", line)                       # its hash kept, never the words


ANSWER = sse(*HEAD, start(0), text(0, "[type=persistent"), text(0, "_message]\n\nAll 6 tests pass."), stop(0), *TAIL)
RESPONSES = (b'event: response.output_text.delta\ndata: {"type": "response.output_text.delta", "delta": "[type=x] hi"}\n\n'
             b'event: response.completed\ndata: {"type": "response.completed"}\n\n')


@unittest.skipIf(web is None, "the relay needs aiohttp")
class RelayTest(unittest.IsolatedAsyncioTestCase):
    """Through the relay: the harness given the answer without its marker, the model sent it back with it."""

    async def asyncSetUp(self):
        self.received, self.hooked = [], []

        async def upstream(request):
            raw = await request.read()
            self.received.append(json.loads(raw) if raw else None)
            resp = web.StreamResponse(headers={"Content-Type": "text/event-stream"})
            await resp.prepare(request)
            for piece in (ANSWER if request.path.endswith("/messages") else RESPONSES).split(b"\n\n")[:-1]:
                await resp.write(piece + b"\n\n")
            await resp.write_eof()
            return resp
        app = web.Application()
        app.router.add_route("*", "/{tail:.*}", upstream)
        self.upstream = TestServer(app)
        await self.upstream.start_server()

        async def hook(given):
            self.hooked.append(json.loads(json.dumps(given.body)))
            return None                                   # (passed through: the body sent as restored)
        self.markers = Markers()
        self.client = TestClient(TestServer(relay.make_app(str(self.upstream.make_url("")).rstrip("/"), hook,
                                                           markers=self.markers)))
        await self.client.start_server()

    async def asyncTearDown(self):
        await self.client.close()
        await self.upstream.close()

    async def post(self, path, body):
        resp = await self.client.post(path, json=body)
        return await resp.read()

    async def test_the_harness_never_sees_it_and_the_model_gets_it_back(self):
        got = await self.post("/h/live/v1/messages", {"model": "m", "stream": True,
                                                      "messages": [{"role": "user", "content": "run the tests"}]})
        self.assertEqual(texts(got), {0: "All 6 tests pass."})          # Claude Code's terminal: no marker
        nxt = {"model": "m", "stream": True, "messages": [
            {"role": "user", "content": "run the tests"},
            {"role": "assistant", "content": [{"type": "text", "text": "All 6 tests pass."}]},   # as it kept it
            {"role": "user", "content": "thanks"}]}
        await self.post("/h/live/v1/messages", nxt)
        want = "[type=persistent_message]\n\nAll 6 tests pass."
        self.assertEqual(self.received[-1]["messages"][1]["content"][0]["text"], want)     # the model: as it wrote it
        self.assertEqual(self.hooked[-1]["messages"][1]["content"][0]["text"], want)       # the hook (Lighthouse's events)
        nxt["messages"][1]["content"][0]["text"] = want
        self.assertEqual(self.received[-1], nxt)                         # and nothing else changed
        await self.post("/h/other/v1/messages", {"model": "m", "messages": [
            {"role": "assistant", "content": "All 6 tests pass."}]})
        self.assertEqual(self.received[-1]["messages"][0]["content"], "All 6 tests pass.")  # another label's: as it came

    async def test_another_api_s_stream_and_a_request_it_knows_nothing_of_pass_as_they_came(self):
        self.assertEqual(await self.post("/v1/responses", {"model": "m", "input": []}), RESPONSES)
        body = {"model": "m", "messages": [{"role": "assistant", "content": [{"type": "text", "text": "Hi."}]}]}
        await self.post("/v1/messages", body)
        self.assertEqual(self.received[-1], body)


if __name__ == "__main__":
    unittest.main()
