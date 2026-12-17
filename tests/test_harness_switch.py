"""Switching a Lighthouse channel between Claude Code and Codex."""
import asyncio
import concurrent.futures
from types import SimpleNamespace
from unittest import mock

import _suite_home  # noqa: F401
from test_harness_launch import until
from test_local_api_agents import AgentsBase
from lighthouse.agents import db
from lighthouse.agents.context.interface import Ref
from lighthouse.agents.context.interface.policy import Context
from lighthouse.agents.context.response import as_events
from lighthouse.agents.execution import handoff
from lighthouse.agents.execution.harnesses.claude.adaptor import ClaudeAdaptor, Continuity
from lighthouse.agents.execution.harnesses.claude.hook import ClaudeHook
from lighthouse.agents.execution.harnesses.claude.transcript import REQUEST_CLASS_HEADER, SESSION_HEADER
from lighthouse.agents.execution.harnesses.codex.adaptor import CodexAdaptor
from lighthouse.agents.execution.harnesses.codex.hook import CodexHook
from lighthouse.agents.execution.harnesses.records import reply_end, reply_parts
from lighthouse.agents.execution.model_calls.relay import Request
from lighthouse.agents.execution.runtime import sessions
from lighthouse.agents.execution.runtime.errors import SessionError
from lighthouse.agents.model import harness_history
from lighthouse.agents.organization import members


class HarnessSwitchTest(AgentsBase):
    def test_idle_round_trip_keeps_channel_and_starts_fresh_native_session(self):
        channel = self.made(model="sonnet")
        with mock.patch.object(self.api.parts.runtime, "available", return_value=["claude", "codex"]):
            self.api.switch_harness(channel, "codex")
            codex = self.s._row(channel)
            self.assertEqual((codex.id, codex.harness, codex.harness_id), (channel, "codex", None))
            self.assertFalse(sessions.resumes(codex))
            members.insert("g", [{"type": "model_call", "properties": {"channel": channel},
                                  "payload": {"harness": "codex", "session": "thread-one"}}])
            self.assertEqual(sessions.own_id(codex), "thread-one")
            self.assertTrue(sessions.resumes(codex))
            self.api.switch_harness(channel, "claude")
        claude = self.s._row(channel)
        self.assertEqual((claude.id, claude.harness, claude.cwd, claude.model), (channel, "claude", self.work, None))
        self.assertNotEqual(sessions.own_id(claude), channel)
        self.assertFalse(sessions.resumes(claude))

    def test_resumed_claude_claims_the_actor_after_a_startup_side_call(self):
        channel = self.made(harness="codex")
        self.s.switch_harness(channel, "claude", lambda: True)
        native = sessions.own_id(self.s._row(channel))
        self.assertNotEqual(native, channel)

        body = {"model": "test", "tools": [{"name": "Read"}],
                "messages": [{"role": "user", "content": "Continue."}]}

        async def run(native_hint):
            hook = ClaudeHook(context=SimpleNamespace(), cwd=self.work, log=lambda *_: None)

            def request(session, headers=None):
                return Request("POST", "/v1/messages", "g", body=body,
                               headers={SESSION_HEADER: session, **(headers or {})},
                               actor=channel, run="123", native_session=native_hint)

            with (
                mock.patch.object(hook, "called") as called,
                mock.patch.object(hook, "following") as following,
                mock.patch.object(hook, "refused", new=mock.AsyncMock(return_value=None)) as refused,
                mock.patch.object(hook, "continuity", new=mock.AsyncMock(return_value=Continuity())),
                mock.patch.object(hook, "turn", new=mock.AsyncMock(return_value=(None, {}))) as turn,
            ):
                self.assertIsNone(await hook(request("startup-session", {REQUEST_CLASS_HEADER: "auxiliary"})))
                called.assert_called_once()
                self.assertEqual(called.call_args.args[:2], ("g", channel))
                refused.assert_not_awaited()
                following.assert_not_called()

                if native_hint:
                    self.assertEqual(hook.where(request("another-session"), "another-session"),
                                     ("g", "another-session"))
                await hook(request(native))
                _, group, followed_channel, call = following.call_args.args
                self.assertEqual((group, followed_channel, call.session), ("g", channel, native))
                refused.assert_awaited_once_with(hook.context, "g", channel, None)
                self.assertEqual(turn.await_args.args[2:4], ("g", channel))

                # A real conversation opened separately inside Claude keeps its own channel.
                await hook(request("another-session"))
                self.assertEqual(refused.await_args.args[1:3], ("g", "another-session"))
                self.assertEqual(turn.await_args.args[2:4], ("g", "another-session"))

        for native_hint in (native, None):
            with self.subTest(native_hint=native_hint):
                asyncio.run(run(native_hint))

    def test_switch_can_be_retried_after_the_boundary_store_is_unavailable(self):
        channel = self.made()
        original = handoff.record_boundary
        with mock.patch.object(handoff, "record_boundary", side_effect=RuntimeError("Context unavailable.")):
            with self.assertRaisesRegex(SessionError, "still uses claude"):
                self.s.switch_harness(channel, "codex", lambda: True)
        self.assertEqual(self.s._row(channel).harness, "claude")
        self.assertIsNone(self.s._row(channel).switch_id)
        with mock.patch.object(handoff, "record_boundary", wraps=original) as recorded:
            self.s.switch_harness(channel, "codex", lambda: True)
            recorded.assert_called_once()
        self.assertEqual(self.s._row(channel).harness, "codex")
        with db.kept_group_db("g") as conn:
            self.assertEqual(len(harness_history.boundaries(conn, channel)), 1)

    def test_active_claude_switch_waits_for_the_next_call_and_records_tool_results(self):
        items = [
            {"role": "user", "content": "Check the result."},
            {"role": "assistant", "content": [{"type": "tool_use", "id": "toolu_1", "name": "Read",
                                               "input": {"file_path": "sample.txt"}}]},
            {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "toolu_1",
                                           "content": "The file contains maple."}]},
        ]
        self.check_active("claude", "codex", ClaudeHook, "/v1/messages", "X-Claude-Code-Session-Id",
                          {"model": "test", "tools": [{"name": "Read"}], "messages": items})

    def test_active_codex_switch_waits_for_the_next_call_and_records_tool_results(self):
        items = [
            {"type": "message", "role": "user", "content": [{"type": "input_text", "text": "Check it."}]},
            {"type": "function_call", "call_id": "call_one", "name": "exec_command",
             "arguments": "{}"},
            {"type": "function_call_output", "call_id": "call_one", "output": "The file contains maple."},
        ]
        self.check_active("codex", "claude", CodexHook, "/v1/responses", "thread-id",
                          {"model": "test", "input": items})

    def check_active(self, source, target, implementation, endpoint, session_header, body):
        self.chat("terminal")
        channel = self.made(harness=source)
        self.s.terminal(channel)
        runner = self.s._runner_of(channel)
        until(lambda: self.s.output(channel, -1) and b"fake terminal" in self.s.output(channel, -1)[0])
        terminal = runner.terminal
        run = str(terminal.pid)
        path = handoff.request_path(channel, run)
        client = SimpleNamespace(insert=mock.AsyncMock(return_value={"rows": [1, 2, 3]}),
                                 latest=mock.AsyncMock(return_value={"events": []}))
        hook = implementation(context=client, cwd=self.work, log=lambda *_: None)
        hook.sessions = None
        headers = {session_header: channel if source == "claude" else "native-thread"}
        request = Request("POST", endpoint, "g", headers=headers, body=body, run=run, actor=channel)
        with (
            mock.patch.object(hook, "refused", new=mock.AsyncMock(return_value=None), create=True),
            mock.patch.object(runner, "_take", wraps=runner._take) as continue_turn,
            concurrent.futures.ThreadPoolExecutor() as threads,
        ):
            switched = threads.submit(self.s.switch_harness, channel, target, lambda: False)
            until(path.exists)
            self.assertFalse(switched.done())
            answer = asyncio.run(hook(request))
            switched.result(timeout=12)
            continue_turn.assert_called_once_with(harness_history.CONTINUE, 120, 32, False)
        self.assertEqual(answer.status, 409)
        self.assertEqual(self.s._row(channel).harness, target)
        self.assertIsNot(runner.terminal, terminal)
        self.assertEqual(runner.terminal.harness, target)
        until(lambda: any(harness_history.CONTINUE in " ".join(e.get("argv", ())) + e.get("typed", "")
                          for e in self.logged()))
        stored = client.insert.await_args.kwargs
        self.assertEqual(stored["properties"]["channel"], channel)
        self.assertTrue(any(e["type"] == "tool_output" and "maple" in e["text"] for e in stored["events"]))
        self.assertFalse(path.exists())

    def test_final_streamed_reply_is_in_the_new_context_once(self):
        channel = self.made()
        properties = {"channel": channel}
        old = ClaudeAdaptor().to_events([{"role": "user", "content": "Remember maple."}])
        response = ClaudeAdaptor().to_events([{"role": "assistant", "content": "Maple is remembered."}])
        events = old + reply_parts("answer-one", response) + [reply_end("answer-one", "end_turn")]
        start, *_ = members.insert("g", [dict(e, properties={**e.get("properties", {}), **properties}) for e in events])
        self.s.switch_harness(channel, "codex", lambda: True)
        next_items = [{"type": "message", "role": "user", "content": [{"type": "input_text", "text": "Which tree?"}]}]
        end, = members.insert("g", [dict(e, properties=properties) for e in CodexAdaptor().to_events(next_items)])
        with db.kept_group_db("g") as conn:
            switches = harness_history.boundaries(conn, channel)
            self.assertEqual(switches[0].final_reply, ("Maple is remembered.",))
            ctx = Context(items=[None, None], refs=[Ref(row_id=start), Ref(row_id=end)])
            stored = as_events(conn, ctx, properties=properties)
        rendered = CodexAdaptor().to_messages(stored, next_items)
        words = [part["text"] for item in rendered for part in item["content"]]
        self.assertEqual(sum("Remember maple." in word for word in words), 1)
        self.assertEqual(sum("Maple is remembered." in word for word in words), 1)
        self.assertEqual(words[-1], "Which tree?")
        self.assertTrue(all(item["role"] == "user" for item in rendered))

    def test_portable_response_uses_only_the_requesting_channels_switch(self):
        first, second = self.made(), self.made()

        def event(channel, event_id, kind, payload):
            return {"id": event_id, "type": kind, "payload": payload, "properties": {"channel": channel}}

        rows = members.insert("g", [
            {**event(first, "first-old", "user_message", "First history."), "text": "First history."},
            {**event(second, "second-old", "user_message", "Second history."), "text": "Second history."},
            event(first, "first-switch", "harness",
                  {"harness": "codex", "switched_from": "claude", "final_reply": ["First reply."]}),
            event(second, "second-switch", "harness",
                  {"harness": "codex", "switched_from": "claude", "final_reply": ["Second reply."]}),
            event(first, "first-next", "user_message", "First next question."),
            event(second, "second-next", "user_message", "Second next question."),
        ])
        ctx = Context(items=[None] * 4, refs=[Ref(row_id=r) for r in [*rows[:2], *rows[4:]]])
        with db.kept_group_db("g") as conn:
            native = as_events(conn, ctx)
            self.assertEqual([e["id"] for e in native], ["first-old", "second-old", "first-next", "second-next"])
            self.assertNotIn("after_harness_switch", native[0])
            for channel, own, other, label in ((first, 0, 1, "First"), (second, 1, 0, "Second")):
                with self.subTest(channel=channel):
                    got = as_events(conn, ctx, properties={"channel": channel})
                    self.assertTrue(got[0]["after_harness_switch"])
                    self.assertEqual(got[other], {**native[other], "after_harness_switch": True}
                                     if other == 0 else native[other])
                    self.assertEqual([e["text"] for e in (got[own], got[2])],
                                     [f"User: {label} history.", f"Assistant: {label} reply."])
                    self.assertEqual(got[3:], native[2:])

    def test_return_to_codex_uses_the_current_threads_tools_and_instructions(self):
        channel = self.made(harness="codex")
        properties = {"channel": channel}

        def store(items):
            return members.insert("g", [dict(event, properties={**event.get("properties", {}), **properties})
                                        for event in CodexAdaptor().to_events(items)])

        def prefix(thread):
            return [{"type": "additional_tools", "role": "developer", "id": f"{thread}-tools",
                     "tools": [{"name": "functions", "type": "namespace", "tools": []}]},
                    {"type": "message", "role": "developer", "id": f"{thread}-rules",
                     "content": [{"type": "input_text", "text": f"Instructions for {thread}"}]}]

        old_prefix = store(prefix("first"))
        self.s.switch_harness(channel, "claude", lambda: True)
        self.s.switch_harness(channel, "codex", lambda: True)
        question = {"type": "message", "role": "user", "id": "question",
                    "content": [{"type": "input_text", "text": "Continue"}]}
        current = [*prefix("second"), question]
        *fresh_prefix, ask = store(current)
        with db.kept_group_db("g") as conn:
            # A build can select the first preamble and zero, some or all of the new one.
            for selected in ([], fresh_prefix[:1], fresh_prefix):
                ctx = Context(items=[None] * (len(old_prefix) + len(selected) + 1),
                              refs=[Ref(row_id=r) for r in [*old_prefix, *selected, ask]])
                events = as_events(conn, ctx, properties=properties)
                self.assertEqual(CodexAdaptor().to_messages(events, current), current)

            empty = as_events(conn, Context(), properties=properties)
            self.assertEqual(CodexAdaptor().to_messages(empty, current), current)
            # All selected rows can precede the boundary and be filtered out.
            filtered = as_events(conn, Context(items=[None] * len(old_prefix),
                                                       refs=[Ref(row_id=r) for r in old_prefix]), properties=properties)
            self.assertEqual(CodexAdaptor().to_messages(filtered, current), current)

        # A newer call drops an entire tool and changes the instructions under another id.
        old_tools, old_rules = current[:2]
        old_tools["tools"][0]["tools"].append({"name": "obsolete", "type": "custom"})
        old_tools["id"] = "extra-tools"
        notice = {"type": "message", "role": "developer", "content": [{"type": "input_text", "text": "Historical notice"}]}
        extra_tools, *_, historical_notice = store([old_tools, old_rules, question, notice])
        prior = [extra_tools, fresh_prefix[1], ask, historical_notice]
        revised = [*prefix("revised"), question, notice]
        newer = store(revised)
        with db.kept_group_db("g") as conn:
            ctx = Context(items=[None] * (len(prior) + 2),
                          refs=[Ref(row_id=r) for r in [*prior, *newer[:2]]])
            self.assertEqual(CodexAdaptor().to_messages(as_events(conn, ctx, properties=properties), revised), revised)

    def test_fresh_claude_ids_are_isolated_from_an_earlier_native_session(self):
        messages = [{"role": "user", "content": "Check this."}]
        first, = ClaudeAdaptor().for_channel(Continuity(seed="first")).to_events(messages)
        second, = ClaudeAdaptor().for_channel(Continuity(seed="second")).to_events(messages)
        self.assertNotEqual(first["id"], second["id"])
