"""Core's declared processes (lighthouse/core/services/) against a real supervisor on a scratch home: a service ensured
once and waited for, its spec made in one place; services started in the order of their needs; a job run, its output
logged and its exit status collected; and a POOL -- a front and its workers, all the supervisor's: one key's requests
answered by one worker, in order, under load from many connections and keys and lanes; a key let go of once idle; a
worker killed mid-request, its request answered "lost" at once and the worker started again; a client hanging up
cancelling its request at the worker; callers and versions through the front; a front killed taking its workers back;
and a pool stopped, front and workers. The services are the test interface's (tests/rpc_echo/service.py). Each test's
supervisor ends with the test, its process group killed."""

import asyncio
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from typing import Any, Dict, List

TESTS = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(TESTS)
sys.path.insert(0, ROOT)
sys.path.insert(0, TESTS)

import _suite_home  # noqa: E402,F401 - the suite's home, never the user's, before anything reads one
from lighthouse.core import home as homes  # noqa: E402
from lighthouse.core import services  # noqa: E402
from lighthouse.core.clients import supervisor as sv  # noqa: E402
from lighthouse.utils import rpc  # noqa: E402
from rpc_echo import echo_client  # noqa: E402
from test_rpc import said_of_itself  # noqa: E402

RUN = "rpc_echo.service"


def until(test, wait=10.0):
    end = time.time() + wait
    while time.time() < end:
        got = test()
        if got:
            return got
        time.sleep(0.02)
    return test()


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="gx-svc-")              # (short: its sockets are in the home)
        self.home = os.path.join(self.tmp, "h")
        os.makedirs(self.home)
        self.env = {k: v for k, v in os.environ.items() if not k.startswith("LIGHTHOUSE_")}
        self.env["PYTHONPATH"] = TESTS                              # (where the test's service is; core's first)
        self.proc = sv.start(self.home, watch_stdin=True, env=dict(self.env))
        self.client = sv.connect(self.home)
        self.clients: List[Any] = []

    def tearDown(self):
        for c in self.clients:
            try:
                c.close()
            except Exception:  # noqa: BLE001
                pass
        try:
            self.client.close()
        except Exception:  # noqa: BLE001
            pass
        if self.proc.poll() is None:
            try:
                self.proc.stdin.close()                             # it ends everything, then itself
                self.proc.wait(20)
            except (OSError, subprocess.TimeoutExpired):
                pass
        if self.proc.poll() is None:
            os.killpg(self.proc.pid, signal.SIGKILL)
            self.proc.wait()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def ensure(self, service, **options):
        got = services.ensure(service, self.home, self.client, env=self.env, **options)
        self.assertTrue(got.answers, got.said)
        return got

    def echo(self, path, **options) -> echo_client.Client:
        c = echo_client.connect(path, **options)
        self.clients.append(c.rpc)
        return c

    def listed(self, name):
        return next((p for p in self.client.list() if p["name"] == name), None)

    def log(self, name):
        try:
            with open(os.path.join(homes.logs(self.home), name), encoding="utf-8") as fh:
                return fh.read()
        except OSError:
            return ""


class ServiceTest(Base):
    def test_a_service_is_started_once_through_the_supervisor_and_waited_for(self):
        service = services.Service("echo", RUN, "echo.sock", labels={"kind": "test_echo"})
        spec = services.spec(service, self.home, dict(self.env, LIGHTHOUSE_SUPERVISOR="x", LIGHTHOUSE_SUPERVISOR_TOKEN="y"))
        self.assertEqual(spec["argv"][1:5], ["-P", "-m", RUN, "--home"])
        self.assertNotIn("LIGHTHOUSE_SUPERVISOR_TOKEN", spec["env"])
        self.assertEqual(spec["env"]["PYTHONPATH"].split(os.pathsep)[:2], [ROOT, TESTS])
        self.assertEqual((spec["env"]["LIGHTHOUSE_HOME"], spec["log"]), (self.home, os.path.join(homes.logs(self.home),
                                                                                                "echo.log")))
        got = self.ensure(service)
        self.assertTrue(got.started)
        self.assertEqual(got.socket, services.socket_path(self.home, "echo.sock"))
        self.assertEqual(self.echo(got.socket).add(2, 3), 5)
        again = self.ensure(service)
        self.assertEqual((again.started, again.said, again.pid), (False, "", got.pid))
        listed = self.listed("echo")
        self.assertEqual((listed["labels"]["kind"], listed["labels"]["process"], listed["restart"]),
                         ("test_echo", "service", "always"))
        self.assertIn("echo serving", self.log("echo.log"))
        running = services.status(self.client, [service, services.Service("other", RUN, "other.sock")])
        self.assertEqual([(r.name, r.process, r.state) for r in running],
                         [("echo", "service", "running"), ("other", "service", "absent")])

    def test_a_service_that_ends_before_it_answers_is_said_so(self):
        broken = services.Service("broken", "rpc_echo.no_such_module", "broken.sock", restart="never", start_wait=5)
        got = services.ensure(broken, self.home, self.client, env=self.env)
        self.assertFalse(got.answers)
        self.assertIn("ended (1) before it answered", got.said)
        self.assertIn("No module named", self.log("broken.log"))

    def test_services_start_in_the_order_of_their_needs(self):
        a = services.Service("a", RUN, "a.sock", needs=("b",))
        b = services.Service("b", RUN, "b.sock")
        c = services.Service("c", RUN, "c.sock", needs=("a",))
        self.assertEqual([s.name for s in services.in_order([c, a, b])], ["b", "a", "c"])
        with self.assertRaises(ValueError):
            services.in_order([a])                                  # b is not declared
        with self.assertRaises(ValueError):
            services.in_order([services.Service("x", RUN, "x.sock", needs=("y",)),
                               services.Service("y", RUN, "y.sock", needs=("x",))])
        results = services.start_all([c, a, b], self.home, self.client, env=self.env)
        self.assertEqual([(r.service, r.answers) for r in results], [("b", True), ("a", True), ("c", True)])
        started = {p["name"]: p["started"] for p in self.client.list()}
        self.assertLessEqual(started["b"], started["a"])
        self.assertLessEqual(started["a"], started["c"])
        broken = services.Service("d", "rpc_echo.no_such_module", "d.sock", restart="never", start_wait=3)
        after = services.Service("e", RUN, "e.sock", needs=("d",))
        results = services.start_all([broken, after], self.home, self.client, env=self.env)
        self.assertEqual([r.answers for r in results], [False, False])
        self.assertIn("not started: d does not answer", results[1].said)
        self.assertIsNone(self.listed("e"))

    def test_a_need_another_supervisor_runs_is_waited_for_at_its_socket_never_started(self):
        """(DESIGN.md, step 42) A split home's instance: what its services need of its server's -- run by the
        server's own supervisor, its socket in the server's folder (`data`) -- waited for there, never started."""
        folder = os.path.join(self.tmp, "s")
        os.makedirs(folder)
        homes.point_data(self.home, folder)
        theirs = sv.start(folder, watch_stdin=True, env=dict(self.env))
        try:
            b = services.Service("b", RUN, "b.sock", data=True)
            a = services.Service("a", RUN, "a.sock", needs=("b",))
            other = sv.connect(folder)
            try:
                self.assertTrue(services.ensure(b, folder, other, env=self.env).answers)
            finally:
                other.close()
            self.assertEqual(services.service_socket(self.home, b), services.socket_path(folder, "b.sock"))
            with self.assertRaises(ValueError):
                services.in_order([a])                              # (b: not among them, nor outside)
            self.assertEqual([s.name for s in services.in_order([a], outside=[b])], ["a"])
            results = services.start_all([a], self.home, self.client, env=self.env, outside=[b])
            self.assertEqual([(r.service, r.started, r.answers) for r in results], [("b", False, True),
                                                                                    ("a", True, True)])
            self.assertIsNone(self.listed("b"))                     # (never this supervisor's)
            c = services.Service("c", RUN, "c.sock", data=True, start_wait=0.5)
            d = services.Service("d2", RUN, "d2.sock", needs=("c",))
            results = services.start_all([d], self.home, self.client, env=self.env, outside=[b, c])
            self.assertEqual([(r.service, r.answers) for r in results], [("c", False), ("d2", False)])
            self.assertEqual(results[0].said, f"the server's c service does not answer at "
                                              f"{services.socket_path(folder, 'c.sock')}: start it with lighthouse "
                                              "server start")
            self.assertIn("not started: c does not answer", results[1].said)
            self.assertIsNone(self.listed("c"))
            self.assertIsNone(self.listed("d2"))
        finally:
            theirs.stdin.close()
            try:
                theirs.wait(20)
            except subprocess.TimeoutExpired:
                os.killpg(theirs.pid, signal.SIGKILL)
                theirs.wait()


class JobTest(Base):
    def test_a_job_runs_through_the_supervisor_its_output_logged_its_status_collected(self):
        data = os.path.join(self.tmp, "data.json")
        with open(data, "w") as fh:
            json.dump({"b": 1, "a": [1, 2]}, fh)
        job = services.Job("pretty", "json.tool")
        run = services.run_job(job, ["--sort-keys", data], self.home, self.client, wait=30)
        self.assertEqual(run.code, 0)
        self.assertEqual(run.log, os.path.join(homes.logs(self.home), "jobs", "pretty.log"))
        with open(run.log, encoding="utf-8") as fh:
            self.assertIn('"a": [', fh.read())
        self.assertIsNone(self.listed(run.name))                     # collected
        failed = services.run_job(job, [os.path.join(self.tmp, "none.json")], self.home, self.client, wait=30)
        self.assertNotEqual(failed.code, 0)
        later = services.run_job(services.Job("helped", "rpc_echo.service"), ["--help"], self.home, self.client,
                                 wait=0, env=self.env)
        self.assertIsNone(later.code)
        self.assertEqual(services.job_done(self.client, later, 30).code, 0)
        with open(later.log, encoding="utf-8") as fh:
            self.assertIn("--socket SOCKET", fh.read())
        self.assertEqual([(r.process, r.job) for r in services.status(self.client) if r.process == "job"], [])


class PoolBase(Base):
    WORKERS = 3
    IDLE = 30.0

    def setUp(self):
        super().setUp()
        self.service = services.Service("pool", RUN, "pool.sock", stop_wait=3.0,
                                        pool=services.Pool(workers=self.WORKERS, idle=self.IDLE))
        self.front = self.ensure(self.service)

    def pool(self) -> Dict[str, Any]:
        c = rpc.connect(self.front.socket)
        try:
            return c.call("pool")
        finally:
            c.close()

    def worker(self, n) -> echo_client.Client:
        """A client of worker `n` itself, past the front."""
        return self.echo(services.worker_socket(self.home, self.service, n))


class PoolTest(PoolBase):
    def test_a_pool_is_a_front_and_its_workers_all_the_supervisor_s(self):
        names = {r.name: r for r in services.status(self.client)}
        self.assertEqual(set(names), {"pool", "pool.1", "pool.2", "pool.3"})
        self.assertEqual({r.process for n, r in names.items() if n != "pool"}, {"worker"})
        self.assertTrue(all(r.state == "running" for r in names.values()))
        said = rpc.ping(self.front.socket)
        self.assertEqual((said["interface"], said["version"], said["pool"]["workers"], said["up"]), ("echo", "1.2", 3, 3))
        self.assertEqual(self.listed("pool.1")["owner"], "pool")    # its front's own
        self.assertIn("serving", self.log("pool.log"))
        self.assertIn("echo worker 1 serving", self.log("pool-1.log"))

    def test_one_key_is_answered_by_one_worker_and_keys_spread(self):
        c = self.echo(self.front.socket)
        held = {}
        for _ in range(3):
            for k in range(12):
                held.setdefault(f"g{k}", set()).add(c.whoami(f"g{k}")["worker"])
        self.assertTrue(all(len(w) == 1 for w in held.values()), held)
        spread = {next(iter(w)) for w in held.values()}
        self.assertEqual(spread, {1, 2, 3})
        keys = self.pool()["keys"]
        self.assertEqual({k: v for k, v in keys.items()}, {k: next(iter(w)) for k, w in held.items()})
        status = {r.name: r for r in services.status(self.client)}
        self.assertEqual(sum(len(status[f"pool.{n}"].keys) for n in (1, 2, 3)), 12)

    def test_ordering_per_key_and_lane_under_load(self):
        keys, lanes, per = [f"g{k}" for k in range(10)], ("a", "b", "c"), 15
        answered: List[Any] = []

        async def one_connection(chosen):
            c = echo_client.aconnect(self.front.socket)
            try:
                asks = [c.record(k, n, lane=lane, hold=0.002) for n in range(per) for k in chosen for lane in lanes]
                answered.extend(await asyncio.gather(*asks))
            finally:
                await c.rpc.close()

        def connection(chosen):
            asyncio.run(one_connection(chosen))
        threads = [threading.Thread(target=connection, args=(keys[i::3],)) for i in range(3)]
        started = time.monotonic()
        for t in threads:
            t.start()
        for t in threads:
            t.join(60)
        took = time.monotonic() - started
        self.assertEqual(len(answered), len(keys) * len(lanes) * per)
        by_worker: Dict[int, List[Any]] = {n: self.worker(n).seen() for n in (1, 2, 3)}
        where: Dict[str, set] = {}
        for n, seen in by_worker.items():
            lanes_seen: Dict[Any, List[int]] = {}
            for s in seen:
                where.setdefault(s["key"], set()).add(n)
                lanes_seen.setdefault((s["key"], s["lane"]), []).append(s["n"])
            for lane, ns in lanes_seen.items():
                self.assertEqual(ns, list(range(per)), lane)           # each lane's in the order it was asked
        self.assertTrue(all(len(w) == 1 for w in where.values()), where)   # each key on one worker
        self.assertEqual(set(where), set(keys))
        self.assertLess(took, 30.0)

    def test_requests_with_no_key_go_to_the_least_busy(self):
        c = self.echo(self.front.socket)
        waits = [threading.Thread(target=c.wait, args=(0.5,)) for _ in range(3)]
        for t in waits:
            t.start()
        until(lambda: self.pool()["in_flight"] == 3)
        busy = [w["in_flight"] for w in self.pool()["workers"]]
        self.assertEqual(busy, [1, 1, 1])
        for t in waits:
            t.join()

    def test_callers_and_versions_through_the_front(self):
        self.assertEqual(self.echo(self.front.socket, caller="test").secret(), "the test's")
        with self.assertRaises(rpc.Refused):
            self.echo(self.front.socket, caller="other").secret()
        self.assertEqual(said_of_itself(self.front.socket, "test")["error"], "refused")    # (not passed on as said)
        with self.assertRaises(rpc.Mismatch):
            rpc.connect(self.front.socket, interface="echo", version="2.0")
        with self.assertRaises(echo_client.Busy):
            self.echo(self.front.socket).fail("busy")
        c = self.echo(self.front.socket)
        self.assertEqual(list(c.count(4)), [0, 1, 2, 3])
        big = "x" * 1_600_000
        self.assertEqual(c.echo(big, key="k"), big)

    def test_a_client_hanging_up_cancels_its_request_at_the_worker(self):
        client = rpc.connect(self.front.socket)
        threading.Thread(target=lambda: self.swallow(lambda: client.call("wait", {"seconds": 10, "key": "h"}, key="h")),
                         daemon=True).start()
        until(lambda: self.pool()["in_flight"] == 1)
        n = self.pool()["keys"]["h"]
        client.close()
        waited = until(lambda: self.worker(n).waits())
        self.assertEqual((waited[0]["stopped"], waited[0]["why"]), (True, "cancelled"))
        until(lambda: self.pool()["in_flight"] == 0)
        self.assertEqual(self.pool()["in_flight"], 0)

    def swallow(self, fn):
        try:
            fn()
        except rpc.Error:
            pass

    def test_a_worker_killed_mid_request_is_answered_lost_and_started_again(self):
        c = self.echo(self.front.socket)
        self.assertIsNotNone(c.whoami("k"))
        n = self.pool()["keys"]["k"]
        before = self.listed(f"pool.{n}")
        got: List[Any] = []

        def ask():
            try:
                got.append(c.wait(30, key="k"))
            except rpc.Error as exc:
                got.append(exc)
        t = threading.Thread(target=ask)
        t.start()
        until(lambda: self.pool()["in_flight"] == 1)
        killed = time.monotonic()
        os.kill(before["pid"], signal.SIGKILL)
        t.join(10)
        self.assertIsInstance(got[0], rpc.Lost)
        self.assertLess(time.monotonic() - killed, 3.0)
        self.assertIn(f"the worker {n} of pool ended while answering it", got[0].message)
        self.assertEqual(c.whoami("k")["key"], "k")                 # answered meanwhile, by another
        again = until(lambda: next((w for w in self.pool()["workers"] if w["n"] == n and w["up"]), None), 20)
        self.assertIsNotNone(again, self.log("pool.log"))
        self.assertEqual(again["restarts"], 1)
        self.assertNotEqual(again["pid"], before["pid"])
        self.assertEqual(self.listed(f"pool.{n}")["pid"], again["pid"])
        self.assertEqual(self.worker(n).add(1, 1), 2)

    def test_a_front_started_again_takes_its_workers_back(self):
        workers = {n: self.listed(f"pool.{n}")["pid"] for n in (1, 2, 3)}
        front = self.listed("pool")["pid"]
        os.kill(front, signal.SIGKILL)
        until(lambda: (self.listed("pool") or {}).get("pid") not in (None, front) and rpc.ping(self.front.socket, 0.5))
        self.assertEqual({n: self.listed(f"pool.{n}")["pid"] for n in (1, 2, 3)}, workers)
        self.assertEqual(self.echo(self.front.socket).add(2, 2), 4)
        self.assertIn("took back worker 1", self.log("pool.log"))

    def test_a_pool_stopped_is_its_front_and_its_workers(self):
        services.stop(self.service, self.client)
        self.assertEqual([p["name"] for p in self.client.list()], [])
        self.assertIsNone(rpc.ping(self.front.socket, 0.2))


class PoolIdleTest(PoolBase):
    WORKERS = 2
    IDLE = 0.5

    def test_a_key_idle_for_its_time_is_let_go_of(self):
        c = self.echo(self.front.socket)
        c.whoami("a")
        self.assertIn("a", self.pool()["keys"])
        self.assertTrue(until(lambda: "a" not in self.pool()["keys"], 5.0))
        t = threading.Thread(target=c.wait, args=(1.2,), kwargs={"key": "b"})
        t.start()
        until(lambda: "b" in self.pool()["keys"])
        time.sleep(0.9)                                              # (longer than its idle: held while in flight)
        self.assertIn("b", self.pool()["keys"])
        t.join()
        self.assertTrue(until(lambda: "b" not in self.pool()["keys"], 5.0))


if __name__ == "__main__":
    unittest.main()
