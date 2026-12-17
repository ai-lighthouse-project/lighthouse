"""ag's hook following the harness's own record of each session (lighthouse/agents/execution/harnesses/session_files.py):
what the record says, recorded as events of the session as it is written -- each the same event however often it is
read -- and the launchers naming the harness's own folder in the hook server's URL, where the hook looks for it."""
import asyncio
import json
import os
import socket
import sys
import tempfile
import textwrap
import time
import unittest
import unittest.mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

import _suite_home  # noqa: E402,F401 - the suite's home, never the user's, before anything reads one
from lighthouse.agents.execution.harnesses import Codex  # noqa: E402
from lighthouse.agents.execution.harnesses.claude import ClaudeCode  # noqa: E402
from lighthouse.agents.execution.harnesses.base import Facts, follow  # noqa: E402
from lighthouse.agents.execution.harnesses.claude import record as claude_rules_record
from lighthouse.agents.execution.harnesses.codex import record as codex_rules_record

from lighthouse.agents.execution.harnesses.claude.launcher import base_url  # noqa: E402
from lighthouse.agents.execution.model_calls.relays import config_part  # noqa: E402
from lighthouse.agents.execution.harnesses.codex.launcher import Plan  # noqa: E402
from lighthouse.agents.execution.harnesses import records, session_files  # noqa: E402
from lighthouse.agents.execution.harnesses.session_files import SessionFiles  # noqa: E402
from context_lines import Typed  # noqa: E402

try:
    import aiohttp
    from aiohttp import web
except ImportError:  # pragma: no cover
    aiohttp = None

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SESSION = "0e1d2c3b-0000-4000-8000-000000000009"
#: Claude Code's record of a turn it gave up once the stream of its answer broke after some of it came (2.1.336).
CUT_OFF = {"type": "assistant", "isApiErrorMessage": True, "apiError": "connection_failed", "error": "server_error",
           "truncatedAfterOutput": True, "streamCutCause": "stale_connection",
           "message": {"role": "assistant", "content": [{"type": "text", "text": "API Error: Connection lost "
                                                         "mid-response. The response above may be incomplete."}]}}
THREAD = "01a17625-344f-7ce2-8c1e-dd7931e0e2d9"


def stamp(at=None):
    return time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime(time.time() if at is None else at))


class Server(Typed):
    """The gatherer's server, as the hook sees it: each `insert` kept, each event once by its id -- the next `locked`
    inserts failing as a locked database fails them."""

    def __init__(self):
        self.inserted, self.ids, self.lanes = [], set(), []
        self.locked = self.failed = 0

    def client(self, gatherer):
        return self

    async def request(self, op, body=None, timeout=None):
        assert op == "insert", op
        self.lanes.append(body.get("lane"))
        if self.locked:
            self.locked -= 1
            self.failed += 1
            return {"error": "OperationalError: database is locked"}
        for e in body["events"]:
            if e["id"] not in self.ids:
                self.ids.add(e["id"])
                self.inserted.append((body["properties"]["channel"], e))
        return {"rows": [1] * len(body["events"])}

    def types(self):
        return [e["type"] for _, e in self.inserted]


class FollowTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.config = os.path.join(self.tmp.name, "claude config")
        self.cwd = "/work/repo"
        self.path = os.path.join(self.config, "projects", "-work-repo", f"{SESSION}.jsonl")
        os.makedirs(os.path.dirname(self.path))
        self.server = Server()
        self.files = SessionFiles(self.server, lambda g, line: None, poll=0.01, quiet=60)

    async def asyncTearDown(self):
        await self.files.close()

    def write(self, *lines):
        with open(self.path, "a") as fh:
            for line in lines:
                fh.write(json.dumps(line) + "\n")

    def op(self, operation, text=None, **more):
        line = {"type": "queue-operation", "operation": operation, "timestamp": stamp()}
        return {**line, **({"content": text} if text is not None else {}), **more}

    def follow(self, files=None):
        (files or self.files).follow("g", SESSION, ClaudeCode(), SESSION, self.cwd, self.config)

    async def until(self, check, seconds=2.0):
        end = time.time() + seconds
        while not check():
            if time.time() > end:
                self.fail(f"not in time: {self.server.types()}")
            await asyncio.sleep(0.01)

    async def test_what_it_says_is_recorded_as_it_is_written(self):
        self.write(self.op("enqueue", "also do b"))
        self.follow()
        await self.until(lambda: self.server.types() == ["session_file", "message_queued"])
        channel, first = self.server.inserted[0]
        self.assertEqual((channel, first["payload"]), (SESSION, {"harness": "claude", "path": self.path}))
        queued = self.server.inserted[1][1]
        self.assertRegex(queued["id"], rf"^message_queued:{SESSION}\.jsonl:0\.[0-9a-f]{{8}}$")   # its line: where, and its bytes
        self.assertEqual((queued["payload"]["words"], queued["payload"]["queued"]), ("also do b", queued["id"].rsplit(":", 1)[1]))
        self.write(self.op("remove", "also do b", reason="absorbed_mid_turn"))           # no call: still followed
        await self.until(lambda: self.server.types()[-1:] == ["message_sent"])
        self.assertEqual(self.server.inserted[-1][1]["payload"]["how"], "mid_turn")
        self.assertEqual(set(self.server.lanes), {"records"})              # beside the session's reads, not behind them

    async def test_an_insert_that_fails_is_made_again_until_it_is_stored(self):
        self.write(self.op("enqueue", "also do b"))
        self.follow()
        await self.until(lambda: self.server.types() == ["session_file", "message_queued"])
        self.server.locked = 3                                             # the database locked a while
        with unittest.mock.patch.object(records, "RETRY_SECONDS", 0.02):
            self.write(self.op("remove", "also do b", reason="absorbed_mid_turn"))
            await self.until(lambda: self.server.failed >= 1)
            self.write(self.op("enqueue", "and c"))                       # read on meanwhile: after it, in order
            await self.until(lambda: len(self.server.inserted) == 4)
        self.assertEqual(self.server.types(), ["session_file", "message_queued", "message_sent", "message_queued"])
        self.assertEqual(self.server.failed, 3)

    async def test_read_again_from_its_start_it_is_the_same_events(self):
        self.write(self.op("enqueue", "one"), self.op("dequeue"))
        self.follow()
        await self.until(lambda: len(self.server.inserted) == 3)
        before = [e["id"] for _, e in self.server.inserted]
        again = Server()
        files = SessionFiles(again, lambda g, line: None, poll=0.01)                   # a hook server started again
        self.addAsyncCleanup(files.close)
        files.follow("g", SESSION, ClaudeCode(), SESSION, self.cwd, self.config)
        await self.until(lambda: len(again.inserted) >= len(before))                    # read again, as far
        self.assertEqual([e["id"] for _, e in again.inserted], before)                  # the server stores none twice

    async def test_claude_code_s_name_for_it_recorded_once_however_often_written_or_read(self):
        title = {"type": "ai-title", "aiTitle": "Lighthouse keeper story", "sessionId": SESSION}
        self.write(self.op("enqueue", "one"), title, title)
        self.follow()
        await self.until(lambda: self.server.types() == ["session_file", "message_queued", "name"])
        self.assertEqual(self.server.inserted[-1][1]["payload"], {"at": None, "text": "Lighthouse keeper story", "by": "claude"})
        self.write(title)                                                  # it rewrites its metadata: the same name
        await asyncio.sleep(0.1)
        self.assertEqual(self.server.types().count("name"), 1)
        again = Server()
        files = SessionFiles(again, lambda g, line: None, poll=0.01)                   # a hook server started again
        self.addAsyncCleanup(files.close)
        files.follow("g", SESSION, ClaudeCode(), SESSION, self.cwd, self.config)
        await asyncio.sleep(0.1)
        self.assertEqual([e["id"] for _, e in again.inserted], [e["id"] for _, e in self.server.inserted])

    async def test_quiet_it_is_followed_no_more_until_the_next_call(self):
        self.files.quiet = 0.05
        self.write(self.op("enqueue", "one"))
        self.follow()
        await self.until(lambda: len(self.server.inserted) == 2)
        task = self.files.followed[("g", SESSION)].task
        await self.until(lambda: task.done())
        self.write(self.op("enqueue", "two"))
        await asyncio.sleep(0.1)
        self.assertEqual(len(self.server.inserted), 2)                                  # not followed: not read
        self.follow()                                                                    # the session's next call
        await self.until(lambda: self.server.types()[-1:] == ["message_queued"] and len(self.server.inserted) == 3)
        self.assertEqual(self.server.inserted[-1][1]["payload"]["words"], "two")       # read on from where it was

    async def test_none_yet_it_is_looked_for_a_while_then_with_the_next_call(self):
        os.rmdir(os.path.dirname(self.path))
        self.files.find = 0.02
        self.follow()
        await asyncio.sleep(0.05)
        self.assertEqual(self.server.inserted, [])
        os.makedirs(os.path.dirname(self.path))
        self.write(self.op("enqueue", "one"))
        self.follow()
        await self.until(lambda: self.server.types() == ["session_file", "message_queued"])

    async def test_written_only_after_the_call_it_is_found_still(self):
        os.rmdir(os.path.dirname(self.path))
        self.follow()                                  # `claude -p`: its one call, the record written after it
        await asyncio.sleep(0.05)
        os.makedirs(os.path.dirname(self.path))
        self.write({"type": "assistant", "isApiErrorMessage": True, "apiErrorStatus": 401, "timestamp": stamp(),
                    "message": {"role": "assistant", "content": [{"type": "text", "text": "Invalid API key"}]}})
        await self.until(lambda: self.server.types() == ["session_file", "turn_stopped"])     # no next call needed
        self.assertEqual(self.server.inserted[-1][1]["payload"]["status"], 401)

    async def test_a_running_task_s_output_growing_is_its_activity_until_it_ends(self):
        self.write(self.op("enqueue", "one"))
        self.follow()
        await self.until(lambda: len(self.server.inserted) == 2)
        out = os.path.join(self.tmp.name, "b1.output")
        with open(out, "w") as fh:
            fh.write("...")
        now = time.time()
        os.utime(out, (now - 30, now - 30))
        with unittest.mock.patch.object(session_files, "ACTIVITY_SECONDS", 0.0):
            self.files.task("g", SESSION, "b1", out)                   # the hook saw it start
            await self.until(lambda: self.server.types()[-1:] == ["task_activity"])
            self.assertEqual((self.server.inserted[-1][1]["payload"]["task"], round(self.server.inserted[-1][1]["payload"]["at"])),
                             ("b1", round(now - 30)))
            os.utime(out, (now, now))                                   # written again
            await self.until(lambda: self.server.types().count("task_activity") == 2)
            self.files.task("g", SESSION, "b1", None)                  # it ended
            os.utime(out, (now + 5, now + 5))
            await asyncio.sleep(0.1)
            self.assertEqual(self.server.types().count("task_activity"), 2)

    async def test_written_anew_it_is_read_from_its_start(self):
        self.write(self.op("enqueue", "a long first message"))
        self.follow()
        await self.until(lambda: len(self.server.inserted) == 2)
        with open(self.path, "w") as fh:
            fh.write(json.dumps(self.op("enqueue", "x")) + "\n")
        await self.until(lambda: len(self.server.inserted) == 3)
        self.assertEqual(self.server.inserted[-1][1]["payload"]["words"], "x")

    async def test_codex_s_rollout_by_its_thread(self):
        home = os.path.join(self.tmp.name, "codex")
        d = os.path.join(home, "sessions", "2026", "10", "26")
        os.makedirs(d)
        path = os.path.join(d, f"rollout-2026-10-26T10-00-00-{THREAD}.jsonl")
        with open(path, "w") as fh:
            for p in ({"type": "task_started", "turn_id": "t1"}, {"type": "turn_aborted", "turn_id": "t1"}):
                fh.write(json.dumps({"timestamp": stamp(), "type": "event_msg", "payload": p}) + "\n")
        self.files.follow("g", THREAD, Codex(), THREAD, None, home)
        await self.until(lambda: self.server.types() == ["session_file", "turn_stopped"])
        self.assertEqual(self.server.inserted[-1][1]["payload"]["how"], "interrupted")


    def kept(self):
        return os.path.join(self.tmp.name, "run", "hook_servers", "followed", "4113.json")

    def kept_channels(self):
        with open(self.kept()) as fh:
            return [e["channel"] for e in json.load(fh)["followed"]]

    async def test_started_again_it_follows_what_the_one_before_followed_with_no_call(self):
        self.files.keep_in(self.kept())
        self.write(self.op("enqueue", "one"))
        self.follow()
        await self.until(lambda: len(self.server.inserted) == 2)
        await self.files.close()                       # the hook server stopped: the answer's stream broken ...
        self.write({**CUT_OFF, "timestamp": stamp()})  # ... the turn given up, and no other call made
        again = Server()
        files = SessionFiles(again, lambda g, line: None, poll=0.01, kept=self.kept())    # the one started next
        self.addAsyncCleanup(files.close)
        self.assertEqual(await files.resume(ClaudeCode()), 1)
        await self.until(lambda: "turn_stopped" in again.types())
        stop = next(e for _, e in again.inserted if e["type"] == "turn_stopped")
        self.assertEqual((stop["payload"]["how"], stop["payload"]["error"]),
                         ("error", "API Error: Connection lost mid-response. The response above may be incomplete."))
        self.assertEqual(self.kept_channels(), [SESSION])                  # kept for the one after it in turn

    async def test_started_again_a_quiet_record_is_not_followed(self):
        self.files.keep_in(self.kept())
        self.write(self.op("enqueue", "one"))
        self.follow()
        await self.until(lambda: len(self.server.inserted) == 2)
        await self.files.close()
        os.utime(self.path, (time.time() - 7200, time.time() - 7200))      # unchanged for two hours
        again = Server()
        files = SessionFiles(again, lambda g, line: None, poll=0.01, quiet=3600, kept=self.kept())
        self.addAsyncCleanup(files.close)
        self.assertEqual(await files.resume(ClaudeCode()), 0)
        await asyncio.sleep(0.05)
        self.assertEqual(again.inserted, [])
        self.assertEqual(self.kept_channels(), [])
        self.assertEqual(await files.resume(Codex()), 0)                   # nor another harness's

    async def test_what_is_kept_is_what_is_followed_now(self):
        self.files.keep_in(self.kept())
        self.files.quiet = 0.05
        self.write(self.op("enqueue", "one"))
        self.follow()
        await self.until(lambda: len(self.server.inserted) == 2)
        self.assertEqual(self.kept_channels(), [SESSION])
        task = self.files.followed[("g", SESSION)].task
        await self.until(lambda: task.done())                              # quiet: followed no more
        self.assertEqual(self.kept_channels(), [])
        self.follow()                                                      # its next call
        self.assertEqual(self.kept_channels(), [SESSION])


HOOK = textwrap.dedent('''
    """A proxy hook whose context service writes what it is asked to store to a file: each call followed."""
    import json
    from lighthouse.agents.execution.harnesses.claude import ClaudeCode
    from lighthouse.agents.execution.model_calls.hook import ProxyHook


    class FileContext:
        def __init__(self, out):
            self.out = out

        async def insert(self, group, events, properties=None, lane=None):
            with open(self.out, "a") as fh:
                for e in events:
                    fh.write(json.dumps(e) + "\\n")
            return {"rows": [1] * len(events)}

        async def close(self):
            pass


    class Hook(ProxyHook):
        harness = ClaudeCode()

        def __init__(self, out, config, cwd, session):
            super().__init__(FileContext(out), lambda group, line: print(f"[{group}] {line}", flush=True))
            self.config, self.cwd, self.session = config, cwd, session

        async def __call__(self, request):
            self.sessions.follow("g", self.session, self.harness, self.session, self.cwd, self.config)
            return None
''')


@unittest.skipIf(aiohttp is None, "no aiohttp")
class RelayRestartTest(unittest.IsolatedAsyncioTestCase):
    """A hook relay killed as an answer streams through it, and started again on its port -- as updating the platform
    restarts it under running agents: the harness's turn given up with no other call (Claude Code: "Connection lost
    mid-response"), its record says so, and the relay started again records it at once."""

    async def asyncSetUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        t = self.tmp.name
        self.home, self.config, self.out = os.path.join(t, "home"), os.path.join(t, "claude"), os.path.join(t, "out")
        self.record = os.path.join(self.config, "projects", "-work-repo", f"{SESSION}.jsonl")
        os.makedirs(os.path.dirname(self.record))
        with open(self.record, "w") as fh:
            fh.write(json.dumps({"type": "user", "origin": {"kind": "human"}, "timestamp": stamp(),
                                 "message": {"role": "user", "content": "Draw the view"}}) + "\n")
        with open(os.path.join(t, "restart_hook.py"), "w") as fh:
            fh.write(HOOK)
        self.done = asyncio.Event()

        async def stream(request):                     # the model's answer: its start, then the rest never comes
            resp = web.StreamResponse(headers={"Content-Type": "text/event-stream"})
            await resp.prepare(request)
            await resp.write(b"event: message_start\ndata: {}\n\n")
            await self.done.wait()
            return resp
        app = web.Application()
        app.router.add_post("/v1/messages", stream)
        self.upstream = web.AppRunner(app)
        await self.upstream.setup()
        site = web.TCPSite(self.upstream, "127.0.0.1", 0)
        await site.start()
        self.upstream_url = f"http://127.0.0.1:{site._server.sockets[0].getsockname()[1]}"
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            self.port = s.getsockname()[1]
        self.relays = []

    async def asyncTearDown(self):
        for proc in self.relays:
            if proc.returncode is None:
                proc.kill()
                await proc.wait()
        self.done.set()
        await self.upstream.cleanup()

    async def relay(self):
        env = {k: v for k, v in os.environ.items() if not k.startswith(("LIGHTHOUSE_", "AG_", "ANTHROPIC_"))}
        env.update(LIGHTHOUSE_HOME=self.home, PYTHONPATH=REPO)
        log = open(os.path.join(self.tmp.name, f"relay{len(self.relays)}.log"), "w")
        self.addCleanup(log.close)
        proc = await asyncio.create_subprocess_exec(
            sys.executable, "-m", "lighthouse.agents.execution.model_calls.relay", "--hook", "restart_hook:Hook",
            "--path", self.tmp.name, "--port", str(self.port), "--upstream", self.upstream_url,
            "--option", f"out={self.out}", "--option", f"config={self.config}", "--option", "cwd=/work/repo",
            "--option", f"session={SESSION}", env=env, stdout=log, stderr=asyncio.subprocess.STDOUT)
        self.relays.append(proc)
        await self.until(lambda: self.listening(), 30)
        return proc

    def listening(self):
        with socket.socket() as s:
            return s.connect_ex(("127.0.0.1", self.port)) == 0

    def stored(self):
        try:
            with open(self.out) as fh:
                return [json.loads(line) for line in fh if line.strip()]
        except OSError:
            return []

    async def until(self, check, seconds=15.0):
        end = time.time() + seconds
        while not check():
            if time.time() > end:
                self.fail(f"not in time: {[e['type'] for e in self.stored()]}")
            await asyncio.sleep(0.05)

    async def test_a_turn_cut_off_by_the_relay_s_restart_is_seen_to_stop_with_no_other_call(self):
        first = await self.relay()
        async with aiohttp.ClientSession() as session, \
                session.post(f"http://127.0.0.1:{self.port}/v1/messages", json={"stream": True}) as resp:
            self.assertIn(b"message_start", await resp.content.readuntil(b"\n\n"))     # the answer streaming
            await self.until(lambda: "session_file" in [e["type"] for e in self.stored()])
            first.kill()                                                          # the relay restarted under it
            await first.wait()
            with self.assertRaises(aiohttp.ClientError):
                await resp.content.read()                                         # its stream broken
        with open(self.record, "a") as fh:                                        # the harness gives the turn up
            fh.write(json.dumps({**CUT_OFF, "timestamp": stamp()}) + "\n")
        await self.relay()                                                        # started again: no call comes
        await self.until(lambda: "turn_stopped" in [e["type"] for e in self.stored()])
        stop = next(e for e in self.stored() if e["type"] == "turn_stopped")
        self.assertEqual(stop["payload"]["how"], "error")
        with open(os.path.join(self.home, "run", "hook_servers", "followed", f"{self.port}.json")) as fh:
            self.assertEqual([e["session"] for e in json.load(fh)["followed"]], [SESSION])


class FollowerTest(unittest.TestCase):
    """The harness's own followers (harness_kit), a line at a time."""

    def test_a_line_is_read_once_it_is_whole(self):
        with tempfile.NamedTemporaryFile("w", suffix=".jsonl", delete=False) as fh:
            fh.write(json.dumps({"type": "queue-operation", "operation": "enqueue", "timestamp": stamp(), "content": "a"}) + "\n")
            fh.write('{"type": "queue-operation", "operation": "enq')
        self.addCleanup(os.remove, fh.name)
        record = claude_rules_record.Record()
        facts, offset = follow(fh.name, record)
        self.assertEqual(([f.type for f in facts], offset), (["message_queued"], os.path.getsize(fh.name) - 45))
        with open(fh.name, "a") as out:
            out.write(f'ueue", "timestamp": "{stamp()}", "content": "b"}}\n')
        facts, offset = follow(fh.name, record, offset)
        self.assertEqual(([f.data["words"] for f in facts], offset), (["b"], os.path.getsize(fh.name)))

    def test_claude_code_s_question_answered_once_the_turn_goes_on_or_time_passes(self):
        record = claude_rules_record.Record()
        ask = {"type": "assistant", "timestamp": stamp(), "message": {"role": "assistant", "content": [
            {"type": "tool_use", "id": "toolu_q", "name": "AskUserQuestion", "input": {}}]}}
        answer = {"type": "user", "timestamp": stamp(), "message": {"role": "user", "content": [
            {"type": "tool_result", "tool_use_id": "toolu_q", "content": "Large"}]}}
        self.assertEqual(record.take(json.dumps(ask).encode(), "0") + record.take(json.dumps(answer).encode(), "100"), [])
        self.assertEqual(record.due(time.time()), [])                                   # Esc's note could still come
        [settled] = record.due(time.time() + claude_rules_record.SETTLE_SECONDS)
        self.assertEqual((settled.type, settled.data["how"], settled.data["result"]), (Facts.ASK_SETTLED, "answered", "Large"))

    def test_a_prompt_claude_code_scheduled_for_itself_is_delivered_from_a_schedule_as_it_fires(self):
        """Its ScheduleWakeup's prompt, fired (2.1.339's lines, in its order): queued and sent as the user's words are --
        the user line after it "isMeta", the model given the prompt bare -- and its `scheduled_task_fire` line alone
        says it is no one's: recorded as delivered from a schedule, the task's id its sender's; a subagent's not."""
        record = claude_rules_record.Record()
        prompt, at = "Check the test log and report.", time.time()
        fire = {"type": "system", "subtype": "scheduled_task_fire", "content": "Claude resuming /loop wakeup",
                "isMeta": False, "timestamp": stamp(at), "taskId": "e4bd6ede", "cron": "51 22 * * *", "prompt": prompt,
                "taskKind": "loop", "cronKind": "loop"}
        lines = [{"type": "queue-operation", "operation": "enqueue", "timestamp": stamp(at), "content": prompt},
                 {"type": "queue-operation", "operation": "dequeue", "timestamp": stamp(at)},
                 fire,
                 {"type": "user", "isMeta": True, "timestamp": stamp(at), "promptSource": "system",
                  "wakeupSource": "loop_wakeup", "turnOrigin": "scheduled", "message": {"role": "user", "content": prompt}},
                 {**fire, "isSidechain": True}]
        encoded = [json.dumps(line, separators=(",", ":")).encode() for line in lines]
        self.assertTrue(record.wanted(encoded[2]))
        facts = [f for i, line in enumerate(encoded) for f in record.take(line, str(i * 100))]
        self.assertEqual([f.type for f in facts], [Facts.MESSAGE_QUEUED, Facts.MESSAGE_SENT, Facts.DELIVERED])
        delivered = facts[-1]
        self.assertEqual((delivered.key, delivered.data), ("200", {"text": prompt, "sender": {
            "from": "schedule", "id": "e4bd6ede", "name": None, "text": prompt}}))
        self.assertAlmostEqual(delivered.at, at, delta=1.0)
        self.assertEqual(Facts.DELIVERED, "delivered")                  # the runtime's record, as another agent's is
        self.assertNotIn(Facts.DELIVERED, Facts.ALL)

    def test_a_prompt_its_firing_s_line_holds_cut_is_recorded_whole_as_its_queue_sent_it(self):
        """Its `scheduled_task_fire` line holds the prompt's first 200 characters alone (2.1.339): the delivered record
        has the prompt whole -- the message its queue sent just before, whose words start with them; with none such, the
        line's words as they are."""
        prompt, at = ("Check the full selection's log and sort its failures, mine from the load's flakes; then report "
                      "to the coordinator and ask to push. " * 3).strip(), time.time()
        cut = prompt[:claude_rules_record.PROMPT_CUT]
        fire = {"type": "system", "subtype": "scheduled_task_fire", "content": "Claude resuming /loop wakeup",
                "isMeta": False, "timestamp": stamp(at), "taskId": "7b3175cd", "cron": "37 15 * * *", "prompt": cut,
                "taskKind": "loop", "cronKind": "loop"}
        lines = [{"type": "queue-operation", "operation": "enqueue", "timestamp": stamp(at), "content": prompt},
                 {"type": "queue-operation", "operation": "dequeue", "timestamp": stamp(at)},
                 fire]
        record = claude_rules_record.Record()
        facts = [f for i, line in enumerate(lines) for f in record.take(json.dumps(line).encode(), str(i * 100))]
        self.assertEqual([f.type for f in facts], [Facts.MESSAGE_QUEUED, Facts.MESSAGE_SENT, Facts.DELIVERED])
        self.assertEqual(facts[-1].data, {"text": prompt, "sender": {
            "from": "schedule", "id": "7b3175cd", "name": None, "text": prompt}})
        [alone] = claude_rules_record.Record().take(json.dumps(fire).encode(), "0")      # (its queue's lines not read)
        self.assertEqual(alone.data["text"], cut)

    def test_claude_code_s_name_for_the_session_each_time_it_changes(self):
        record = ClaudeCode().follower(os.path.join("projects", "-work", f"{SESSION}.jsonl"))
        title = lambda text, session=SESSION: json.dumps(  # noqa: E731 - as Claude Code writes it, with no spaces
            {"type": "ai-title", "aiTitle": text, "sessionId": session}, separators=(",", ":")).encode()
        lines = [title("Lighthouse  keeper story"), title("Lighthouse keeper story"),        # written again, unchanged
                 title("Some other session", "another"), title(""), title("Night watch")]
        self.assertTrue(all(record.wanted(line) for line in lines))
        facts = [f for i, line in enumerate(lines) for f in record.take(line, str(i * 100))]
        self.assertEqual([(f.type, f.key, f.at, f.data) for f in facts],
                         [(Facts.NAMED, "0", None, {"text": "Lighthouse keeper story", "by": "claude"}),
                          (Facts.NAMED, "400", None, {"text": "Night watch", "by": "claude"})])
        self.assertFalse(record.wanted(json.dumps({"type": "custom-title", "customTitle": "Mine"}).encode()))

    def test_codex_s_subagent_report_once_its_own_rollout_has_it(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        d = os.path.join(tmp.name, "sessions", "2026", "10", "26")
        os.makedirs(d)
        parent = os.path.join(d, f"rollout-x-{THREAD}.jsonl")
        rollout = codex_rules_record.Rollout(parent)
        line = lambda p: json.dumps({"timestamp": stamp(), "type": "event_msg", "payload": p}).encode()   # noqa: E731
        rollout.take(line({"type": "task_started", "turn_id": "t1"}), "0")
        rollout.take(line({"type": "item_completed", "turn_id": "t1", "item": {
            "type": "SubAgentActivity", "kind": "started", "agent_thread_id": "sub", "agent_path": "/root/a"}}), "10")
        [ended] = rollout.take(line({"type": "item_completed", "turn_id": "t1", "item": {
            "type": "SubAgentActivity", "kind": "completed", "agent_thread_id": "sub"}}), "20")
        self.assertEqual((ended.type, ended.data["report"]), (Facts.TASK_ENDED, None))  # its rollout has none yet
        with open(os.path.join(d, "rollout-y-sub.jsonl"), "w") as fh:
            fh.write(line({"type": "task_complete", "turn_id": "s1", "last_agent_message": "done: 4"}).decode() + "\n")
        [report] = rollout.due(time.time())
        self.assertEqual((report.key, report.data["path"], report.data["report"]), ("20.report", "/root/a", "done: 4"))
        self.assertEqual(rollout.due(time.time()), [])


class URLTest(unittest.TestCase):
    """The launchers name the harness's own folder in the hook server's URL when one is set for the run."""

    def test_claude_code_s_config_folder(self):
        self.assertEqual(base_url("http://127.0.0.1:4113", "g", "/v1", 1000),
                         "http://127.0.0.1:4113/h/g/l/1000/v1")
        self.assertEqual(base_url("http://127.0.0.1:4113", "g", "/v1", 1000, "/x/claude"),
                         f"http://127.0.0.1:4113/h/g{config_part('/x/claude')}/l/1000/v1")
        self.assertEqual(base_url("http://127.0.0.1:4113", "g", "/v1", 1000, "/x/claude", "42"),   # its run: the hook
                         f"http://127.0.0.1:4113/h/g/r/42{config_part('/x/claude')}/l/1000/v1")   # server's order
        self.assertEqual(claude_rules_record.record_dir("/x/claude"), "/x/claude")
        with unittest.mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": "/y/claude"}):
            self.assertEqual(claude_rules_record.record_dir(), "/y/claude")

    def test_codex_s_home(self):
        p = Plan("openai", "https://api.openai.com", "/v1", [], "/x/codex", run="42")
        self.assertEqual(p.base_url("http://127.0.0.1:4013", "g"), "http://127.0.0.1:4013/h/g/r/42/v1")
        p.home_set = True
        self.assertEqual(p.base_url("http://127.0.0.1:4013", "g"), f"http://127.0.0.1:4013/h/g/r/42{config_part('/x/codex')}/v1")


if __name__ == "__main__":
    unittest.main()
