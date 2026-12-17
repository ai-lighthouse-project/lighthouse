"""Live relay previews appear before the provider closes its text item."""

import asyncio
import json
from pathlib import Path
from types import SimpleNamespace
import tempfile
import time
import unittest
from unittest.mock import AsyncMock, patch

import _suite_home  # noqa: F401 - use a test home when run directly

from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

from lighthouse.agents.context import service
from lighthouse.agents.context.ops import Ops
from lighthouse.agents.execution.harnesses.claude.hook import ClaudeHook
from lighthouse.agents.execution.harnesses.codex.hook import CodexHook
from lighthouse.agents.execution.model_calls import relay
from lighthouse.agents.execution.model_calls.hook import ProxyHook
from lighthouse.agents.execution.model_calls.reach import Context
from lighthouse.agents.knowledge import feed
from lighthouse.utils import rpc
from lighthouse.agents.knowledge.live_replies import LiveReplies


def sse(event: dict) -> bytes:
    return f"data: {json.dumps(event, ensure_ascii=False)}\n\n".encode()


class RelayTest(unittest.IsolatedAsyncioTestCase):
    async def run_stream(self, start, delta, end, interrupted=False, content_type="text/event-stream"):
        send_more = asyncio.Event()
        finish = asyncio.Event()
        updates = asyncio.Queue()
        previews = LiveReplies()
        reader = previews.follow("group", "actor")

        class Hook:
            async def __call__(self, request):
                request.state["test"] = True

            def preview(self, request):
                async def publish(preview):
                    previews.update("group", "actor", {"call": "call", "began": 1, "preview": preview})
                    await updates.put(preview)

                return publish

            async def answered(self, request, status, answer):
                if not interrupted:
                    request.live_saved = 42

        async def upstream(req):
            response = web.StreamResponse(headers={"Content-Type": content_type} if content_type else {})
            if content_type is None:
                # aiohttp otherwise fills in application/octet-stream for a response without a type.
                response.headers["Content-Type"] = ""
            await response.prepare(req)
            await response.write(sse(start))
            first = sse(delta("[type=persistent_"))
            second = sse(delta("message]\nHéllo"))
            # The marker and a non-ASCII character straddle transport chunks.
            split = second.index("é".encode()) + 1
            await response.write(first + second[:split])
            await response.write(second[split:])
            await send_more.wait()
            await response.write(sse(delta(" world")))
            await finish.wait()
            try:
                await response.write(sse(end))
            except ConnectionResetError:
                pass
            return response

        app = web.Application()
        app.router.add_post("/", upstream)
        async with TestServer(app) as server:
            async with TestClient(TestServer(relay.make_app(str(server.make_url("/")).rstrip("/"), Hook()))) as client:
                self.assertEqual(next(reader), {"live_reply": None})
                try:
                    response = await client.post("/", json={})
                    first = await asyncio.wait_for(updates.get(), 3)
                    self.assertEqual(first, {"part": "test-answer:0", "text": "Héllo",
                                             "message_type": "persistent_message"})
                    self.assertEqual(next(reader), {"live_reply": first})
                    send_more.set()
                    whole = await asyncio.wait_for(updates.get(), 3)
                    self.assertEqual(whole["text"], "Héllo world")
                    if interrupted:
                        response.close()
                    else:
                        finish.set()
                        await response.read()
                    last = await asyncio.wait_for(updates.get(), 3)
                    self.assertEqual(last, None if interrupted else {**whole, "saved": 42})
                    self.assertEqual(next(reader), {"live_reply": last})
                finally:
                    send_more.set()
                    finish.set()
                    reader.close()

    async def test_claude_content_block(self):
        await self.run_stream(
            {"type": "message_start", "message": {"id": "test-answer"}},
            lambda text: {"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": text}},
            {"type": "message_stop"},
        )

    async def test_codex_response_item(self):
        await self.run_stream(
            {"type": "response.created", "response": {"id": "test-answer"}},
            lambda text: {"type": "response.output_text.delta", "output_index": 0, "delta": text},
            {"type": "response.completed", "response": {"id": "test-answer"}},
        )

    async def test_codex_chatgpt_response_without_an_sse_content_type(self):
        await self.run_stream(
            {"type": "response.created", "response": {"id": "test-answer"}},
            lambda text: {"type": "response.output_text.delta", "output_index": 0, "delta": text},
            {"type": "response.completed", "response": {"id": "test-answer"}},
            content_type=None,
        )

    async def test_interrupted_reply_clears_the_preview(self):
        await self.run_stream(
            {"type": "response.created", "response": {"id": "test-answer"}},
            lambda text: {"type": "response.output_text.delta", "output_index": 0, "delta": text},
            {"type": "response.completed", "response": {"id": "test-answer"}},
            interrupted=True,
        )


class SavedReplyTest(unittest.IsolatedAsyncioTestCase):
    async def test_real_adapters_keep_the_same_id_as_the_preview(self):
        cases = (
            (ClaudeHook, [{"type": "thinking", "thinking": "Private"}, {"type": "text", "text": "Hello"}]),
            (CodexHook, [{"type": "reasoning", "id": "rs_test", "summary": []},
                         {"type": "message", "role": "assistant", "id": "msg_test",
                          "content": [{"type": "output_text", "text": "Hello"}]}]),
        )
        for harness, items in cases:
            with self.subTest(harness=harness.__name__):
                hook = harness(context=Context(), count="off")
                self.addAsyncCleanup(hook.close)
                request = SimpleNamespace(state={hook.ANSWERED: ("group", "actor", None), hook.CALL: "call"},
                                          live_text=SimpleNamespace(answer="answer"))
                answer = {"response_id": "answer", "status": "completed", "output_items": items}
                with patch.object(hook, "recorded", AsyncMock(return_value={"last": 42})) as recorded:
                    await hook.reply(request, answer, ended=False)
                    await hook.reply(request, answer, ended=True)
                for record in recorded.await_args_list:
                    text = next(p for p in record.args[2] if p["payload"].get("text") == "Hello")
                    self.assertEqual(text["payload"]["preview"], "answer:1")
                self.assertEqual(request.live_saved, 42)


class ContextFeedTest(unittest.IsolatedAsyncioTestCase):
    async def test_proxy_hook_publishes_over_context_rpc_without_ringing_history(self):
        with tempfile.TemporaryDirectory(dir="/tmp") as tmp:
            path = str(Path(tmp) / "context.sock")
            ops = Ops(lambda _: self.fail("a preview must not open the event database"))
            server = rpc.serve(path, service.interface(), ops)
            ops.server = server
            self.addCleanup(server.stop, feeds=False)
            hub = feed.Hub()
            with patch.object(feed.home, "context_socket", return_value=path):
                follower = feed.ContextFollower(hub)
            self.addCleanup(follower.close)
            context = Context(path)
            self.addAsyncCleanup(context.close)
            hook = ProxyHook(context, lambda *_: None, sessions=None)
            hook.harness = type("Harness", (), {"name": "codex"})()
            request = type("Request", (), {"state": {hook.ANSWERED: ("group", "actor", None), hook.CALL: "call"}})()
            reader = hub.live_replies.follow("group", "actor")
            self.assertEqual(next(reader), {"live_reply": None})
            publish = hook.preview(request)
            preview = {"part": "reply:0", "text": "A live reply"}
            deadline = time.monotonic() + 3
            while not ops.hub.followers and time.monotonic() < deadline:
                await asyncio.sleep(0.01)
            self.assertTrue(ops.hub.followers)
            await publish(preview)
            while ("group", "actor") not in hub.live_replies.latest and time.monotonic() < deadline:
                await asyncio.sleep(0.01)
            self.assertIn(("group", "actor"), hub.live_replies.latest)
            self.assertEqual(next(reader), {"live_reply": preview})
            self.assertEqual(hub.version, 0)
            reader.close()


class FeedTest(unittest.TestCase):
    def test_reconnect_gets_latest_and_an_old_call_cannot_clear_a_new_one(self):
        previews = LiveReplies()
        old = {"part": "old:0", "text": "Old"}
        new = {"part": "new:0", "text": "New"}
        previews.update("group", "actor", {"began": 1, "call": "old", "preview": old})
        previews.update("group", "actor", {"began": 2, "call": "new", "preview": new})
        previews.update("group", "actor", {"began": 1, "call": "old", "preview": None})
        self.assertEqual(next(previews.follow("group", "actor")), {"live_reply": new})
        self.assertEqual(next(previews.follow("other", "actor")), {"live_reply": None})
        previews.reset()
        self.assertEqual(next(previews.follow("group", "actor")), {"live_reply": None})
