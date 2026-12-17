"""The context service (lighthouse/agents/context/service.py, step 22.2): a pool's front on run/context.sock and its
workers, all a scratch supervisor's, ensured as the agent service ensures it (core/services) -- each group's requests
answered by one worker, the groups spread over them; the protocol's typed clients (model_calls/reach.py's Context, never
raising; the threads' client, as the agent layer asks a build); a read cut off logged as a gap in the read log; a
service gone answering {"error"} at once, and found again once it is back; a worker killed mid-call answered "lost", a
gap recorded, the next call served by a worker started again; the home's log service down, a call answered with an
error too; a change told reaching a follower; pi's and opencode's plugin client in Node. (The clients of before step
22.2, answered in their lines by legacy.py, went with step 22.5b's full restart.) Each test's
supervisor ends with it, and everything it ran."""

import asyncio
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unittest

TESTS = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(TESTS)
sys.path.insert(0, ROOT)

import _suite_home  # noqa: E402,F401 - the suite's home, never the user's, before anything reads one
from joined import joined  # noqa: E402
from lighthouse.testing.home import add_group, build  # noqa: E402
from lighthouse.agents.context import service  # noqa: E402
from lighthouse.agents.protocols import context_client  # noqa: E402
from lighthouse.core import home as homes  # noqa: E402
from lighthouse.core import services  # noqa: E402
from lighthouse.core.clients import supervisor as sv  # noqa: E402
from lighthouse.utils import rpc  # noqa: E402



def events(n: int, prefix: str) -> list:
    from lighthouse.agents.execution.harnesses.codex import adaptor as codex
    items = []
    for k in range(1, n + 1):
        items += [{"type": "message", "role": "user", "id": f"{prefix}u{k}",
                   "content": [{"type": "input_text", "text": f"question {k}"}]},
                  {"type": "message", "role": "assistant", "id": f"{prefix}a{k}",
                   "content": [{"type": "output_text", "text": f"answer {k}"}]}]
    return codex.to_events(items)


def until(test, wait=15.0):
    end = time.time() + wait
    while time.time() < end:
        got = test()
        if got:
            return got
        time.sleep(0.05)
    return test()


class ServiceBase(unittest.TestCase):
    WORKERS = 2

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="gx-ctx-")
        self.home = os.path.join(self.tmp, "h")
        self.saved = {k: os.environ.get(k) for k in ("LIGHTHOUSE_HOME", service.ENV, "LIGHTHOUSE_LOG_SOCKET")}
        build(self.home, "g", cwd=self.tmp)
        add_group("g2", (), cwd=self.tmp)
        os.environ["LIGHTHOUSE_HOME"] = self.home
        os.environ.pop("LIGHTHOUSE_LOG_SOCKET", None)
        env = {k: v for k, v in os.environ.items() if not k.startswith("LIGHTHOUSE_") or k == "LIGHTHOUSE_HOME"}
        self.proc = sv.start(self.home, watch_stdin=True, env=env)
        self.client = sv.connect(self.home)
        from lighthouse.core.log import service as log_service
        said = services.ensure(log_service.declared(), self.home, self.client, services.environment(self.home, env))
        self.assertTrue(said.answers, said.said)
        self.path = homes.context_socket(self.home)
        self.start()

    def start(self):
        said = service.ensure(self.home, self.client, workers=self.WORKERS)
        self.assertTrue(rpc.ping(self.path, 2.0), said)
        self.assertEqual(os.environ[service.ENV], self.path)

    def tearDown(self):
        try:
            self.client.close()
        except Exception:  # noqa: BLE001
            pass
        if self.proc.poll() is None:
            try:
                self.proc.stdin.close()                             # it ends everything, then itself
                self.proc.wait(30)
            except (OSError, subprocess.TimeoutExpired):
                pass
        if self.proc.poll() is None:
            os.killpg(self.proc.pid, signal.SIGKILL)
            self.proc.wait()
        for k, v in self.saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        shutil.rmtree(self.tmp, ignore_errors=True)

    def run_with(self, make):
        """`make(context)` -> a coroutine, run with a hook's Context of the home's service."""
        from lighthouse.agents.execution.model_calls.reach import Context

        async def go():
            c = Context()
            try:
                return await make(c)
            finally:
                await c.close()
        return asyncio.run(go())

    def pool(self) -> dict:
        c = rpc.Client(self.path, timeout=5.0, reconnect=False)
        try:
            return c.call("pool")
        finally:
            c.close()

    def worker_of(self, group: str) -> dict:
        found = self.pool()
        n = found["keys"][group]
        return next(w for w in found["workers"] if w["n"] == n)

    def reads(self, channel: str) -> list:
        from lighthouse.agents.context.store import paths
        conn = joined(paths.db_path("g"))
        try:
            return conn.execute("SELECT read_id, manager, run FROM _reads WHERE p_channel = ? ORDER BY read_id",
                                (channel,)).fetchall()
        finally:
            conn.close()


class ContextServiceTest(ServiceBase):
    def test_each_group_is_answered_by_one_worker_the_groups_spread_over_them(self):
        async def two(c):
            return await asyncio.gather(c.rewrite(group="g", events=events(2, "a"), properties={"channel": "c1"}),
                                        c.rewrite(group="g2", events=events(3, "b"), properties={"channel": "c2"}))
        a, b = self.run_with(two)
        self.assertFalse(a.get("error") or b.get("error"), (a, b))
        self.assertTrue(a["context"] and b["context"])
        self.assertIn("4 events in", a["note"])
        found = self.pool()
        self.assertLessEqual({"g", "g2"}, set(found["keys"]))                 # ("home": the change feed's)
        self.assertNotEqual(found["keys"]["g"], found["keys"]["g2"])            # each to the least busy
        self.assertEqual([w["up"] for w in found["workers"]], [True] * self.WORKERS)
        status = services.status(self.client, [service.declared(self.WORKERS)])
        self.assertEqual(sorted(r.process for r in status if r.service == "context"), ["service", "worker", "worker"])

    def test_with_the_log_service_down_a_call_is_an_error_built_from_nothing_until_it_is_back(self):
        """Its workers write events through the log service alone; while it is down a model call's insert fails at
        once, and the call is answered with an error and no context -- the harness's own messages go out."""
        from lighthouse.core.log import service as log_service
        self.client.stop(log_service.NAME)
        self.client.wait(log_service.NAME, 15)
        began = time.monotonic()
        got = self.run_with(lambda c: c.rewrite(group="g", events=events(2, "d"), properties={"channel": "c1"}))
        self.assertLess(time.monotonic() - began, 3.0)
        self.assertIsNone(got["context"])
        self.assertIn("log service is down", got["error"])
        self.client.collect(log_service.NAME)
        services.ensure(log_service.declared(), self.home, self.client, services.environment(self.home))
        got = self.run_with(lambda c: c.rewrite(group="g", events=events(2, "d"), properties={"channel": "c1"}))
        self.assertFalse(got.get("error"), got)
        self.assertTrue(got["context"])

    def test_the_agent_layer_asks_it_for_a_build(self):
        from lighthouse.agents.execution.runtime import builds
        self.run_with(lambda c: c.rewrite(group="g", events=events(2, "a"), properties={"channel": "c1"}))
        saved = homes.LIGHTHOUSE
        homes.LIGHTHOUSE = self.home
        try:
            got = builds.build("g", "c1")
        finally:
            homes.LIGHTHOUSE = saved
        self.assertIsInstance(got, dict)
        self.assertNotIn("error", got)
        client = context_client.connect(self.path)
        try:
            self.assertIsInstance(client.build(group="none-such", properties={}), dict)      # one log: no error
        finally:
            client.rpc.close()

    def test_a_gap_is_logged_in_the_read_log(self):
        self.run_with(lambda c: c.rewrite(group="g", events=events(2, "a"), properties={"channel": "c1"}))
        got = self.run_with(lambda c: c.gap(group="g", properties={"channel": "c1"}, at="2026-11-29T10:00:00+00:00",
                                            run="r9", lost="rewrite"))
        self.assertIsInstance(got.get("read_id"), int, got)
        from lighthouse.agents.context.store import paths
        conn = joined(paths.db_path("g"))
        try:
            row = conn.execute("SELECT manager, run, read_at, p_channel FROM _reads WHERE read_id = ?",
                               (got["read_id"],)).fetchone()
            stays = conn.execute("SELECT count(*) FROM _stays WHERE from_read = ?", (got["read_id"],)).fetchone()[0]
        finally:
            conn.close()
        self.assertEqual(row, ("gap", "r9", "2026-11-29T10:00:00+00:00", "c1"))
        self.assertEqual(stays, 0)                                  # what the read before made goes on
        for group, channel in (("g", "c1"), ("h", "c2")):           # the calls after it read as before
            got = self.run_with(lambda c: c.rewrite(group=group, events=events(2, "b"), properties={"channel": channel}))
            self.assertFalse(got.get("error"), got)
            self.assertTrue(got.get("context"), got)

    def test_a_service_gone_answers_an_error_at_once_and_is_found_again(self):
        self.run_with(lambda c: c.event_types(group="g"))
        services.stop(service.declared(self.WORKERS), self.client)
        t0 = time.time()
        got = self.run_with(lambda c: c.rewrite(group="g", events=events(1, "x"), properties={"channel": "c"}))
        self.assertEqual(got.get("error_kind"), "lost", got)
        self.assertLess(time.time() - t0, 3)
        self.start()
        got = self.run_with(lambda c: c.rewrite(group="g", events=events(1, "x"), properties={"channel": "c"}))
        self.assertTrue(got.get("context"), got)
        self.assertNotIn("gap", [r[1] for r in self.reads("c")])     # (none was cut off: nothing in flight)

    def test_a_worker_killed_mid_call_answers_lost_a_gap_is_recorded_and_the_next_call_served(self):
        async def cut(c):
            await c.rewrite(group="g", events=events(1, "w"), properties={"channel": "cw"}, run="r1")
            worker = self.worker_of("g")
            os.kill(worker["pid"], signal.SIGSTOP)                    # held: the next call is in flight there
            call = asyncio.ensure_future(c.rewrite(group="g", events=events(2, "w"), properties={"channel": "cw"},
                                                   run="r2"))
            await asyncio.sleep(0.3)
            self.assertFalse(call.done())
            os.kill(worker["pid"], signal.SIGKILL)
            os.kill(worker["pid"], signal.SIGCONT)
            got = await asyncio.wait_for(call, 10)
            await asyncio.sleep(0.5)                                  # (the gap told, in the background)
            return worker, got
        worker, got = self.run_with(cut)
        self.assertEqual(got.get("error_kind"), "lost", got)
        self.assertIsNone(got.get("context"))
        self.assertTrue(until(lambda: any(r[1] == "gap" and r[2] == "r2" for r in self.reads("cw"))), self.reads("cw"))
        got = self.run_with(lambda c: c.rewrite(group="g", events=events(3, "w"), properties={"channel": "cw"}))
        self.assertTrue(got.get("context"), got)                     # served: by the other, or the one started again
        self.assertTrue(until(lambda: all(w["up"] for w in self.pool()["workers"])))
        self.assertNotEqual(next(w["pid"] for w in self.pool()["workers"] if w["n"] == worker["n"]), worker["pid"])

    def test_a_latest_counting_no_type_is_refused(self):
        """`latest` with a `counted` that names no event type is refused, not answered with the channel's whole history
        (n events of no type: a hook's list of the types it counts, emptied by mistake, read every event of the channel
        on every call)."""
        self.run_with(lambda c: c.insert(group="g", properties={"channel": "c1"}, events=events(3, "a")))
        client = context_client.connect(self.path, timeout=10.0, reconnect=False)
        try:
            with self.assertRaises(rpc.Invalid) as refused:
                client.latest(group="g", n=2, properties={"channel": "c1"}, types=["user_message"], counted=[])
            self.assertIn("`counted` names no event type", refused.exception.message)
            got = client.latest(group="g", n=2, properties={"channel": "c1"}, types=["user_message", "agent_message"],
                                counted=["user_message"])
            self.assertEqual([e["id"] for e in got["events"]], ["au2", "aa2", "au3", "aa3"])
        finally:
            client.rpc.close()
        answer = self.run_with(lambda c: c.latest(group="g", n=2, properties={"channel": "c1"}, counted=[]))
        self.assertEqual(answer.get("error_kind"), "invalid", answer)      # a hook's: said, never raised

    def test_a_read_hung_up_on_stops_waiting_and_answers(self):
        got = self.run_with(lambda c: c.hung_up(group="g", properties={"channel": "c1"}))
        self.assertEqual(got, {"stopped": False})                    # none runs there


#: A context model of the test's own ([context.model] `class`, a plugin): its answer made of what it was asked, each
#: call logged as the policies' are; "fail" answers nothing, "sleep" takes a minute.
ECHO = '''
import time
from lighthouse.agents.context.interface import LLM
from lighthouse.agents.context.models.calllog import CallLog


class Echo(LLM):
    def __init__(self, log_dir=None, home=None):
        self.log = CallLog(log_dir, home=home)

    def complete(self, prompt, *, system=None, model, effort, timeout, purpose):
        if prompt.startswith("sleep"):
            time.sleep(60)
        text = "" if prompt == "fail" else f"{model}|{system}|{effort}|{timeout:g}|{purpose}|{prompt[::-1]}"
        self.log.write(purpose, model, effort, None, 0.0, None if text else "it failed", text, system, prompt)
        return text
'''


class CompleteTest(ServiceBase):
    """The context model asked once (`complete`): a job of the service's own through the supervisor, waited for."""
    WORKERS = 1

    def setUp(self):
        super().setUp()
        from lighthouse.agents.context import building
        os.makedirs(os.path.join(self.home, "plugins"), exist_ok=True)
        with open(os.path.join(self.home, "plugins", "echo_model.py"), "w") as fh:
            fh.write(ECHO)
        building.set_table_keys(os.path.join(self.home, "config.toml"), "context.model",
                                {"model": "test/echo", "file": "echo_model.py", "class": "Echo"})
        self.ask = context_client.connect(self.path, timeout=90.0)
        self.addCleanup(self.ask.rpc.close)

    def jobs(self):
        return [p for p in self.client.list() if (p.get("labels") or {}).get("job") == "context-complete"]

    def test_answered_by_a_job_its_output_logged_its_call_put_to_the_agent(self):
        got = self.ask.complete(group="g", prompt="hello", system="be brief", purpose="summarize", effort="low",
                                seconds=30, properties={"channel": "c1"}, job="j1")
        self.assertEqual(got, {"text": "test/echo|be brief|low|30|summarize|olleh", "model": "test/echo", "error": ""})
        with open(os.path.join(homes.logs(self.home), "jobs", "context-complete.log")) as fh:
            self.assertIn("complete (summarize) for g: answered", fh.read())
        folder = os.path.join(self.home, "agents", "logs", "llm")
        calls = [n for n in os.listdir(folder) if n.endswith("-summarize.json")]
        with open(os.path.join(folder, calls[-1])) as fh:
            self.assertEqual(json.load(fh)["job"], {"gatherer": "g", "job": "summarize", "id": "j1",
                                                    "properties": {"channel": "c1"}})
        self.assertEqual(until(lambda: not self.jobs()), True)                 # its exit collected

    def test_no_answer_said_as_its_error(self):
        got = self.ask.complete(group="g", prompt="fail", purpose="memory")
        self.assertEqual(got, {"text": "", "model": "test/echo", "error": "it failed"})
        got = self.ask.complete(group="g", prompt="  ")
        self.assertEqual(got["error"], "no prompt")

    def test_a_caller_that_hangs_up_stops_the_job(self):
        import threading
        said = []

        def ask():
            try:
                self.ask.complete(group="g", prompt="sleep", timeout=5.0)        # the call cancelled on the way
            except rpc.TimedOut as exc:
                said.append(exc)
        begun = time.monotonic()
        asking = threading.Thread(target=ask)
        asking.start()
        running = until(lambda: self.jobs(), 10.0)                             # the supervisor's, while it waits
        self.assertEqual([p["labels"]["process"] for p in running], ["job"])
        asking.join(30)
        self.assertEqual(len(said), 1)
        self.assertTrue(until(lambda: not self.jobs(), 20.0))                  # the job stopped, not its minute out
        self.assertLess(time.monotonic() - begun, 30.0)


class ClientsTest(ServiceBase):
    """The clients of now beside the hooks': a change told (feed.py's, and execution's claims') reaching a follower,
    and pi's and opencode's plugin client in Node. (The clients of before step 22.2 -- tests/context_before/, answered in
    their lines by legacy.py -- went with step 22.5b's full restart.)"""

    def test_a_change_told_reaches_a_follower(self):
        from lighthouse.agents.context import feed
        from lighthouse.agents.execution.runtime import claims
        client = context_client.connect(self.path, name="follower")
        following = client.follow()
        self.assertTrue(feed.changed("g", "read", {"channel": "c1"}, 7, home=self.home))
        self.assertTrue(claims.told("g", self.home))
        got = [next(following), next(following)]
        following.close()
        client.rpc.close()
        self.assertEqual([(c["group"], c["what"], c["properties"], c.get("row")) for c in got],
                         [("g", "read", {"channel": "c1"}, 7), ("g", "open", {}, None)])

    def test_the_typescript_client(self):
        from test_rpc_ts import node
        found = node()
        if not found:
            self.skipTest("no Node 22 on PATH")
        script = os.path.join(self.tmp, "clients.test.ts")
        with open(script, "w") as fh:
            fh.write(TS.replace("NOW", os.path.join(ROOT, "lighthouse", "agents", "execution", "model_calls", "reach.ts")))
        run = subprocess.run([found, "--test", "--experimental-strip-types", "--no-warnings", script], cwd=ROOT,
                             env=dict(os.environ, EVENTS=json.dumps(events(2, "t"))), capture_output=True, text=True,
                             timeout=120)
        self.assertEqual(run.returncode, 0, run.stdout[-4000:] + run.stderr[-2000:])
        self.assertIn("# pass 1", run.stdout)


TS = """
import assert from "node:assert/strict";
import { test } from "node:test";
const { Context } = await import("NOW");
const events = JSON.parse(process.env.EVENTS || "[]");

test("the plugin's client, typed", async () => {
	const c = new Context();
	try {
		const a = await c.rewrite({ group: "g", properties: { channel: "ts2" }, events });
		assert.equal(a.error, undefined, JSON.stringify(a));
		assert.ok(Array.isArray(a.context) && typeof a.read_id === "number");
		const opened = await c.open({ group: "g" });
		assert.equal(opened.group, "g");
		const none = await new Context(5000, "").rewrite({ group: "g", events });
		assert.equal(none.error_kind, "unavailable");
	} finally {
		c.stop();
	}
});
"""


if __name__ == "__main__":
    unittest.main()
