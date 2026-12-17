import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import _suite_home  # noqa: F401
from test_local_api_agents import AgentsBase
from lighthouse.agents.execution.harnesses.claude.hook import ClaudeHook
from lighthouse.agents.execution.harnesses.codex.hook import CodexHook
from lighthouse.agents.execution.model_calls.live_text import LiveText
from lighthouse.agents.knowledge.live_replies import LiveReplies
from test_live_reply import sse


class StreamingHandoff(AgentsBase):
    def test_streaming_before_and_after_a_switch_uses_the_same_chat_channel(self):
        for source, target in (("claude", "codex"), ("codex", "claude")):
            with self.subTest(source=source, target=target):
                channel = self.made(harness=source)
                live = LiveReplies()
                asyncio.run(self.stream(source, channel, live, "before", 41))
                self.s.switch_harness(channel, target, lambda: True)
                self.assertEqual(self.s._row(channel).id, channel)
                self.assertEqual(self.s._row(channel).harness, target)
                asyncio.run(self.stream(target, channel, live, "after", 42))

    async def stream(self, harness, channel, live, answer, row):
        updates = asyncio.Queue()

        async def changed(*, what, group, properties):
            self.assertEqual(what, "live_reply")
            self.assertEqual(properties["channel"], channel)
            live.update(group, channel, properties)
            await updates.put(properties["preview"])

        hook_type = ClaudeHook if harness == "claude" else CodexHook
        hook = hook_type(context=SimpleNamespace(changed=changed), count="off")
        hook.sessions = None
        request = SimpleNamespace(state={hook.ANSWERED: ("g", channel, None), hook.CALL: answer})
        publish = hook.preview(request)
        self.assertIsNotNone(publish)
        request.live_text = stream = LiveText(publish)
        if harness == "claude":
            start = {"type": "message_start", "message": {"id": answer}}
            delta = {"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": "Visible"}}
            items = [{"type": "text", "text": "Visible"}]
        else:
            start = {"type": "response.created", "response": {"id": answer}}
            delta = {"type": "response.output_text.delta", "output_index": 0, "delta": "Visible"}
            items = [{"type": "message", "role": "assistant", "id": "m-" + answer,
                      "content": [{"type": "output_text", "text": "Visible"}]}]
        stream.feed(sse(start) + sse(delta))
        shown = await asyncio.wait_for(updates.get(), 3)
        self.assertEqual((shown["part"], shown["text"]), (answer + ":0", "Visible"))
        with patch.object(hook, "recorded", AsyncMock(return_value={"last": row})) as recorded:
            await hook.reply(request, {"response_id": answer, "output_items": items, "status": "completed"}, True)
            parts = recorded.await_args.args[2]
        self.assertEqual([p["payload"]["preview"] for p in parts if p["payload"].get("text")], [answer + ":0"])
        await stream.close(request.live_saved)
        saved = await asyncio.wait_for(updates.get(), 3)
        reader = live.follow("g", channel)
        try:
            self.assertEqual(next(reader), {"live_reply": saved})
            self.assertEqual(saved["saved"], row)
        finally:
            reader.close()
