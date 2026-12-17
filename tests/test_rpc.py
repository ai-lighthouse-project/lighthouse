"""The request protocol (lighthouse/utils/rpc/): frames with large bodies, the hello and its refusals, calls checked
against the interface and answered with their errors' kinds, who may call, lanes (one lane's in order, lanes side by
side, a key's hold when its basis changes), a request told when its client hangs up or cancels it, feeds and their
cancel, tells, calls back, a graceful stop, the asyncio client, and the generated clients up to date. The server is the
test interface's (tests/rpc_echo/), in the test's own process."""

import asyncio
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from contextlib import closing
from typing import Any, Dict, Hashable, List, Optional

TESTS = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(TESTS)
sys.path.insert(0, ROOT)
sys.path.insert(0, TESTS)

import _suite_home  # noqa: E402,F401 - the suite's home, never the user's, before anything reads one
from lighthouse.utils import rpc  # noqa: E402
from lighthouse.utils.rpc import aio, frames  # noqa: E402
from lighthouse.utils.rpc.server import HeaderLanes, Request  # noqa: E402
from rpc_echo import echo_client  # noqa: E402
from rpc_echo.service import INTERFACE, Echo  # noqa: E402


def until(test, wait=5.0):
    end = time.time() + wait
    while time.time() < end:
        got = test()
        if got:
            return got
        time.sleep(0.01)
    return test()


def said_of_itself(path, caller):
    """`secret` asked over a connection of its own whose hello says no caller, its request's header saying `caller`:
    the answer's header."""
    sock = socket.socket(socket.AF_UNIX)
    sock.connect(path)
    try:
        frames.send(sock, {"id": 1, "op": "hello"}, frames.dumps({"protocol": frames.PROTOCOL}))
        reader = frames.Reader(sock)
        reader.read()
        frames.send(sock, {"id": 2, "op": "secret", "caller": caller})
        return reader.read()[0]
    finally:
        sock.close()


class Kept(Echo):
    """Echo, counting the feeds it closed."""

    def __init__(self):
        super().__init__()
        self.closed_feeds = 0

    def count(self, n, every=0):
        try:
            yield from super().count(n, every)
        finally:
            self.closed_feeds += 1


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="rpc-")             # (short: a socket's path has a limit)
        self.path = os.path.join(self.tmp, "s.sock")
        self.servers: List[rpc.Server] = []
        self.clients: List[Any] = []

    def tearDown(self):
        for c in self.clients:
            try:
                c.close()
            except Exception:  # noqa: BLE001
                pass
        for s in self.servers:
            s.stop(0.5)
        shutil.rmtree(self.tmp, ignore_errors=True)

    def serve(self, handlers=None, path=None, **options) -> rpc.Server:
        options.setdefault("check_answers", True)
        server = rpc.serve(path or self.path, INTERFACE, handlers if handlers is not None else Echo(), **options)
        self.servers.append(server)
        return server

    def echo(self, **options) -> echo_client.Client:
        client = echo_client.connect(self.path, **options)
        self.clients.append(client.rpc)
        return client

    def raw(self, **options) -> rpc.Client:
        client = rpc.connect(self.path, **options)
        self.clients.append(client)
        return client


class FramesTest(unittest.TestCase):
    def pair(self):
        a, b = socket.socketpair(socket.AF_UNIX)
        frames.tune(a)
        frames.tune(b)
        self.addCleanup(a.close)
        self.addCleanup(b.close)
        return a, b

    def test_a_frame_is_a_header_line_then_its_bytes(self):
        a, b = self.pair()
        bodies = [b"", b"x", os.urandom(160_000), os.urandom(1_600_000), os.urandom(20_000_000)]

        def write():
            for n, body in enumerate(bodies):
                frames.send(a, {"id": n, "op": "echo", "key": "k"}, body)
        writer = threading.Thread(target=write)
        writer.start()
        reader = frames.Reader(b)
        for n, body in enumerate(bodies):
            header, got = reader.read()
            self.assertEqual(header["id"], n)
            self.assertEqual(header.get("bytes", 0), len(body))
            self.assertEqual(got, body)
        writer.join()
        a.shutdown(socket.SHUT_WR)
        self.assertIsNone(reader.read())                           # its end, between frames

    def test_a_body_too_long_is_dropped_and_the_connection_goes_on(self):
        a, b = self.pair()
        frames.send(a, {"id": 1, "op": "x"}, b"y" * 5000)
        frames.send(a, {"id": 2, "op": "x"}, b"z")
        reader = frames.Reader(b, body_limit=1000)
        with self.assertRaises(frames.TooLarge) as caught:
            reader.read()
        self.assertEqual(caught.exception.header["id"], 1)
        self.assertEqual(reader.read(), ({"id": 2, "op": "x", "bytes": 1}, b"z"))

    def test_what_is_not_a_frame_ends_it(self):
        for wrong in (b"not json\n", b"[1, 2]\n", b'{"bytes": -1}\n', b"{" + b" " * 70_000):
            a, b = self.pair()
            a.sendall(wrong)
            a.shutdown(socket.SHUT_WR)
            with self.assertRaises((frames.FrameError, EOFError)):
                frames.Reader(b).read()

    def test_an_end_within_a_frame_is_an_eof(self):
        a, b = self.pair()
        a.sendall(b'{"id": 1, "bytes": 10}\nabc')
        a.shutdown(socket.SHUT_WR)
        with self.assertRaises(EOFError):
            frames.Reader(b).read()


class HelloTest(Base):
    def test_a_server_serves_its_major_and_its_minor_or_older(self):
        self.serve()
        for version in ("1.0", "1.2"):
            self.assertEqual(self.raw(interface="echo", version=version).server["version"], "1.2")
        for version, why in (("1.3", "1.2, its client speaks 1.3"), ("2.0", "its client speaks 2.0")):
            with self.assertRaises(rpc.Mismatch) as caught:
                rpc.connect(self.path, interface="echo", version=version)
            self.assertIn(why, caught.exception.message)
        with self.assertRaises(rpc.Mismatch) as caught:
            rpc.connect(self.path, interface="other", version="1.0")
        self.assertIn("serves echo, not other", caught.exception.message)

    def test_a_fail_fast_client_asks_once_while_nothing_listens_and_never_keeps_an_old_answer(self):
        """(fail_fast) Nothing listening: the first connect waits `connect_wait`, each later one asks once; callers
        that waited behind a try share what it found. A server there again is connected to at the next call; one that
        refuses the hello is refused by its own words, to every caller, whatever was found before."""
        dials: List[float] = []

        def dial(path: str, wait: float) -> socket.socket:
            dials.append(wait)
            return rpc.client.open_socket(path, wait)

        client = rpc.Client(self.path, interface="echo", version="1.0", lazy=True, connect_wait=0.4, fail_fast=True,
                            open_connection=dial)
        self.addCleanup(client.close)
        began = time.monotonic()
        with self.assertRaises(rpc.Lost):
            client.connect()
        self.assertGreaterEqual(time.monotonic() - began, 0.35)
        began = time.monotonic()
        for _ in range(5):
            with self.assertRaises(rpc.Lost):
                client.connect()
        self.assertLess(time.monotonic() - began, 0.2)
        self.assertEqual(dials, [0.4] + [0.0] * 5)                      # each asked the socket itself, once

        # callers side by side: one try made, the others told what it found
        slow = threading.Event()

        def held(path: str, wait: float) -> socket.socket:
            dials.append(wait)
            slow.wait(5)
            return rpc.client.open_socket(path, wait)

        client._open_connection = held
        del dials[:]
        got: List[BaseException] = []

        def ask() -> None:
            try:
                client.connect()
            except rpc.Error as exc:
                got.append(exc)

        callers = [threading.Thread(target=ask) for _ in range(6)]
        for t in callers:
            t.start()
        until(lambda: len(dials) == 1)
        time.sleep(0.1)                                                 # (the others wait behind it)
        slow.set()
        for t in callers:
            t.join(5)
        self.assertEqual(len(got), 6)
        self.assertTrue(all(isinstance(e, rpc.Lost) for e in got))
        self.assertEqual(len(dials), 1)

        # a server that refuses the hello: each caller is refused by it, none told "nothing listens"
        self.serve()
        client._open_connection = dial
        del dials[:], got[:]
        other = rpc.Client(self.path, interface="other", version="1.0", lazy=True, connect_wait=0.4, fail_fast=True)
        self.addCleanup(other.close)
        other._down, other._tries = "nothing answered before", 3       # (as left by an outage)
        refused: List[BaseException] = []

        def ask_other() -> None:
            try:
                other.connect()
            except rpc.Error as exc:
                refused.append(exc)

        callers = [threading.Thread(target=ask_other) for _ in range(6)]
        for t in callers:
            t.start()
        for t in callers:
            t.join(5)
        self.assertEqual(len(refused), 6)
        self.assertTrue(all(isinstance(e, rpc.Mismatch) for e in refused), refused)
        self.assertIsNone(other._down)

        # and the first client, found away before, connects at its next call
        self.assertEqual(client.call("add", {"a": 1, "b": 2}), 3)
        self.assertIsNone(client._down)

    def test_an_ordinary_client_waits_for_each_connect_as_before(self):
        dials: List[float] = []

        def dial(path: str, wait: float) -> socket.socket:
            dials.append(wait)
            return rpc.client.open_socket(path, wait)

        client = rpc.Client(self.path, interface="echo", version="1.0", lazy=True, connect_wait=0.15,
                            open_connection=dial)
        self.addCleanup(client.close)
        for _ in range(3):
            with self.assertRaises(rpc.Lost):
                client.connect()
        self.assertEqual(dials, [0.15] * 3)

    def test_another_protocol_is_refused_and_so_is_a_request_before_the_hello(self):
        self.serve()
        for first in ({"id": 1, "op": "hello"}, {"id": 1, "op": "add"}):
            sock = socket.socket(socket.AF_UNIX)
            sock.connect(self.path)
            frames.send(sock, first, frames.dumps({"protocol": 99}) if first["op"] == "hello" else frames.dumps({"a": 1}))
            reader = frames.Reader(sock)
            header, _ = reader.read()
            self.assertEqual(header["error"], "mismatch")
            self.assertIsNone(reader.read())                       # and closed
            sock.close()

    def test_a_bounded_hello_times_out_and_closes_its_socket(self):
        local, peer = socket.socketpair()
        with closing(local), closing(peer):
            peer.settimeout(2)
            started = time.monotonic()
            with self.assertRaisesRegex(rpc.Lost, "no answer to the hello"):
                rpc.connect(self.path, connect_timeout=0.1, open_connection=lambda path, wait: local)
            self.assertLess(time.monotonic() - started, 2)
            reader = frames.Reader(peer)
            self.assertEqual(reader.read()[0]["op"], "hello")
            self.assertIsNone(reader.read())

    def test_a_bounded_hello_has_only_the_dial_s_remaining_time(self):
        local, peer = socket.socketpair()
        with closing(local), closing(peer):
            peer.settimeout(2)

            def slow_dial(path, wait):
                self.assertGreater(wait, 0)
                self.assertLessEqual(wait, 0.1)
                time.sleep(wait + 0.01)
                return local

            with self.assertRaises(rpc.Lost):
                rpc.connect(self.path, connect_timeout=0.1, open_connection=slow_dial)
            self.assertEqual(peer.recv(1), b"")

    def test_a_bounded_dial_to_an_unavailable_socket_stops(self):
        started = time.monotonic()
        with self.assertRaisesRegex(rpc.Lost, "nothing answers"):
            rpc.connect(self.path, connect_timeout=0.1)
        self.assertLess(time.monotonic() - started, 2)

    def test_a_ping_says_the_server_s_hello(self):
        self.assertIsNone(rpc.ping(self.path, 0.2))                # nothing there
        self.serve()
        said = rpc.ping(self.path)
        self.assertEqual((said["interface"], said["version"], said["pong"], said["pid"]), ("echo", "1.2", True,
                                                                                           os.getpid()))


class CallsTest(Base):
    def test_calls_are_checked_and_their_defaults_put_in(self):
        self.serve()
        c = self.echo()
        self.assertEqual((c.add(2, 3), c.add(2)), (5, 2))
        raw = self.raw()
        for args, said in (({"a": "x"}, "a: str, not integer"), ({"b": 1}, "a: missing"),
                           ({"a": 1, "c": 2}, "takes no c")):
            with self.assertRaises(rpc.Invalid) as caught:
                raw.call("add", args)
            self.assertIn(said, caught.exception.message)
        with self.assertRaises(rpc.Invalid):
            raw.call("nothing")

    def test_errors_come_back_as_their_kinds(self):
        self.serve()
        c = self.echo()
        with self.assertRaises(echo_client.Busy) as busy:
            c.fail("busy")
        self.assertEqual((busy.exception.kind, busy.exception.details), ("busy", {"retry": 1}))
        with self.assertRaises(rpc.NotFound):
            c.fail("not_found")
        with self.assertRaises(rpc.Error) as other:
            c.fail("anything")
        self.assertEqual((other.exception.kind, other.exception.details), ("error", {"raised": "RuntimeError"}))
        with self.assertRaises(rpc.Error) as untyped:              # a client without the interface's classes
            self.raw().call("fail", {"kind": "busy"})
        self.assertEqual(type(untyped.exception), rpc.Error)
        self.assertEqual(untyped.exception.kind, "busy")

    def test_an_answer_not_of_its_type_is_an_error_where_answers_are_checked(self):
        class Wrong(Echo):
            def add(self, a, b=0):
                return "three"
        self.serve(Wrong())
        with self.assertRaises(rpc.Error) as caught:
            self.echo().add(1, 2)
        self.assertIn("not its type", caught.exception.message)

    def test_records_unions_and_enums_cross_as_json(self):
        self.serve()
        c = self.echo()
        circle: echo_client.Circle = {"tag": "circle", "r": 2.5, "color": "red"}
        self.assertEqual(c.shape(circle, "c"), ["c", circle])
        self.assertEqual(c.shape({"tag": "square", "side": 1}), ["it", {"tag": "square", "side": 1}])
        for wrong in ({"tag": "triangle"}, {"tag": "circle", "r": 1, "color": "blue"}, {"tag": "square"}):
            with self.assertRaises(rpc.Invalid):
                c.shape(wrong)                                     # type: ignore[arg-type]

    def test_who_may_call(self):
        self.serve()
        self.assertEqual(self.echo(caller="test").secret(), "the test's")
        for caller in ("other", None):
            with self.assertRaises(rpc.Refused):
                self.echo(**({"caller": caller} if caller else {})).secret()
        self.assertEqual(self.echo(caller="other").add(1, 1), 2)  # (an op open to every caller)
        with self.assertRaises(rpc.Refused):
            rpc.connect(self.path, caller="nobody")
        self.assertEqual(said_of_itself(self.path, "test")["error"], "refused")   # a header's word is not its hello's

    def test_large_bodies_there_and_back(self):
        self.serve()
        c = self.echo()
        for size in (160_000, 1_600_000, 16_000_000):
            text = "é" * (size // 2)
            self.assertEqual(c.echo(text), text)
        rows = [{"n": n, "text": "x" * 100} for n in range(20_000)]
        self.assertEqual(c.echo(rows), rows)

    def test_calls_from_many_threads_at_once_each_get_their_own_answer(self):
        self.serve()
        c = self.echo()
        wrong: List[Any] = []

        def ask(t):
            for n in range(100):
                got = c.add(t, n)
                if got != t + n:
                    wrong.append((t, n, got))
        threads = [threading.Thread(target=ask, args=(t * 1000,)) for t in range(16)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(wrong, [])

    def test_a_tell_is_answered_by_nothing(self):
        self.serve()
        c = self.echo()
        self.assertIsNone(c.note("a"))
        c.note("b")
        self.assertEqual(sorted(until(lambda: c.notes() if len(c.notes()) == 2 else None)), ["a", "b"])

    def test_a_handler_calls_its_client_back(self):
        self.serve()
        client = rpc.connect(self.path, handlers={"double": lambda x: 2 * x})
        self.clients.append(client)
        self.assertEqual(echo_client.Client(client).ask_back(21), 42)
        with self.assertRaises(rpc.Refused):                       # (a client that answers nothing)
            self.echo().ask_back(1)

    def test_a_client_connects_again_after_its_server_has_gone(self):
        first = self.serve()
        c = self.echo()
        self.assertEqual(c.add(1), 1)
        first.stop(1.0)
        with self.assertRaises(rpc.Lost):
            c.add(1)                                               # (nothing there now)
        self.serve()
        self.assertEqual(c.add(2), 2)


class LanesTest(Base):
    def lanes_of(self, seen):
        out: Dict[Any, List[Dict[str, Any]]] = {}
        for s in seen:
            out.setdefault((s["key"], s["lane"]), []).append(s)
        return out

    def test_one_lane_s_requests_in_order_and_lanes_side_by_side(self):
        self.serve()

        async def main():
            c = echo_client.aconnect(self.path)
            try:
                ask = [c.record("k", n, lane=lane, hold=0.02) for n in range(15) for lane in ("a", "b", "c")]
                started = time.monotonic()
                await asyncio.gather(*ask)
                return time.monotonic() - started, await c.seen()
            finally:
                await c.rpc.close()
        took, seen = asyncio.run(main())
        lanes = self.lanes_of(seen)
        self.assertEqual(set(lanes), {("k", "a"), ("k", "b"), ("k", "c")})
        for lane, done in lanes.items():
            self.assertEqual([s["n"] for s in done], list(range(15)), lane)               # in order
            for before, after in zip(done, done[1:]):
                self.assertGreaterEqual(after["started"], before["ended"] - 0.001, lane)  # one at a time
        self.assertLess(took, 45 * 0.02 * 0.8)                                            # side by side

    def test_requests_in_no_lane_run_at_once(self):
        self.serve()
        c = self.echo()
        results: List[Any] = []
        started = time.monotonic()
        threads = [threading.Thread(target=lambda: results.append(c.wait(0.3))) for _ in range(10)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(len(results), 10)
        self.assertLess(time.monotonic() - started, 1.5)

    def test_the_header_s_policy(self):
        lanes = HeaderLanes(INTERFACE)

        def request(op, **header):
            return Request(None, {"id": 1, "op": op, **header}, b"")   # type: ignore[arg-type]
        self.assertEqual(lanes.lane(request("record", key="g", lane="c"), None), ("g", "c"))
        self.assertEqual(lanes.lane(request("record", key="g"), None), ("g", None))
        self.assertEqual(lanes.lane(request("record", lane="c"), None), (None, "c"))
        self.assertIsNone(lanes.lane(request("add"), None))                  # neither: none
        self.assertIsNone(lanes.lane(request("seen", key="g", lane="c"), None))  # an op not ordered: none

    def test_a_key_s_requests_wait_for_those_placed_by_its_old_basis(self):
        class Basis:
            needs_args = False

            def __init__(self):
                self.now = "A"

            def basis(self, key):
                return self.now

            def lane(self, request, basis):
                return None if request.key is None else (request.key, basis, request.lane)
        policy = Basis()
        self.serve(lanes=policy)
        c = self.echo()
        got: Dict[int, Any] = {}

        def ask(n, lane, hold):
            got[n] = c.record("g", n, lane=lane, hold=hold)
        first = [threading.Thread(target=ask, args=(1, "x", 0.2)), threading.Thread(target=ask, args=(2, "y", 0.6))]
        for t in first:
            t.start()
        time.sleep(0.05)
        policy.now = "B"                                           # found after 1 is answered, at 0.2 s
        time.sleep(0.3)
        later = [threading.Thread(target=ask, args=(3, "x", 0)), threading.Thread(target=ask, args=(4, "z", 0))]
        for t in later:
            t.start()
        for t in first + later:
            t.join()
        self.assertLess(got[1]["started"], got[2]["ended"])         # 1 and 2 side by side
        for n in (3, 4):
            self.assertGreaterEqual(got[n]["started"], got[2]["ended"] - 0.001, n)   # held behind 2, placed by A
        self.assertEqual(self.servers[0].lanes.found["g"], "B")

    def test_the_request_running_in_a_lane_can_be_stopped_from_outside_it(self):
        handlers = Kept()
        server = self.serve(handlers)
        c = self.echo()
        answer: List[Any] = []
        t = threading.Thread(target=lambda: answer.append(c.wait(5, key="g")))
        t.start()
        running = until(lambda: server.running(("g", None)))
        self.assertEqual(running.op, "wait")
        running.stop("hung_up")                                    # (as the context's `hung_up` will)
        t.join(3)
        self.assertEqual((answer[0]["stopped"], answer[0]["why"]), (True, "hung_up"))


class HangUpTest(Base):
    def test_a_client_that_hangs_up_stops_its_requests(self):
        handlers = Kept()
        self.serve(handlers)
        client = rpc.connect(self.path)
        threading.Thread(target=lambda: self.swallow(client.call, "wait", {"seconds": 5}), daemon=True).start()
        until(lambda: self.servers[0].pending())
        client.close()
        self.assertEqual(until(lambda: handlers.waits())[0]["why"], "hung up")

    def swallow(self, fn, *args):
        try:
            fn(*args)
        except rpc.Error:
            pass

    def test_a_call_timed_out_is_cancelled_at_its_server(self):
        handlers = Kept()
        self.serve(handlers)
        with self.assertRaises(rpc.TimedOut):
            self.echo().wait(5, timeout=0.2)
        self.assertEqual(until(lambda: handlers.waits())[0], {"stopped": True, "why": "cancelled", "pid": os.getpid(),
                                                             "worker": None})

    def test_feeds_and_their_cancel(self):
        handlers = Kept()
        self.serve(handlers)
        c = self.echo()
        self.assertEqual(list(c.count(5)), [0, 1, 2, 3, 4])
        feed = c.count(10_000, every=0.005)
        self.assertEqual([next(feed) for _ in range(3)], [0, 1, 2])
        feed.close()
        self.assertEqual(until(lambda: handlers.closed_feeds == 2), True)
        self.assertEqual(c.add(1), 1)                              # (the connection goes on)

    def test_a_feed_that_fails_says_why(self):
        class Breaks(Echo):
            def count(self, n, every=0):
                yield 0
                raise ValueError("no more")
        self.serve(Breaks())
        feed = self.echo().count(3)
        self.assertEqual(next(feed), 0)
        with self.assertRaises(rpc.Error) as caught:
            next(feed)
        self.assertIn("no more", caught.exception.message)


class StopTest(Base):
    def test_a_graceful_stop_answers_what_it_has_and_refuses_the_rest(self):
        server = self.serve()
        c, other = self.echo(), self.echo()
        self.assertEqual(other.add(1), 1)                          # (connected before the stop)
        answer: List[Any] = []
        t = threading.Thread(target=lambda: answer.append(c.wait(0.5)))
        t.start()
        until(lambda: server.pending())
        stopping = threading.Thread(target=server.stop, args=(5.0,))
        stopping.start()
        until(lambda: server.stopping)
        with self.assertRaises(rpc.Unavailable):
            other.add(1)
        t.join(3)
        stopping.join(3)
        self.assertEqual(answer[0]["stopped"], False)              # answered in full
        self.assertFalse(os.path.exists(self.path))
        self.assertIsNone(rpc.ping(self.path, 0.2))

    def test_a_graceful_stop_ends_a_waiting_request_where_it_is_and_waits_for_no_feed(self):
        """(37.3a) A handler that waits on something ends where it is once its server stops gracefully (`ending`), its
        answer still sent; a feed (`feeds` False) is ended, not waited for."""
        class Ending(Echo):
            def wait(self, seconds: float, key: Optional[str] = None) -> Any:
                request = rpc.current()
                assert request is not None
                end = time.time() + seconds
                while time.time() < end and not request.ending():
                    time.sleep(0.01)
                return {"stopped": request.stopped(), "why": "ending" if request.ending() else "", "pid": os.getpid(),
                        "worker": self.worker}

        server = self.serve(Ending())
        c, f = self.echo(), self.echo()
        answer: List[Any] = []
        t = threading.Thread(target=lambda: answer.append(c.wait(30)))
        t.start()
        items = iter(f.count(100_000, every=0.05))                # a feed that does not end soon
        self.assertEqual(next(items), 0)
        until(lambda: server.pending() >= 2)
        began = time.monotonic()
        server.stop(10.0, feeds=False)
        self.assertLess(time.monotonic() - began, 3.0)             # neither the wait's 30 s nor the feed waited out
        t.join(3)
        self.assertEqual((answer[0]["stopped"], answer[0]["why"]), (False, "ending"))   # answered, not hung up on
        self.assertFalse(os.path.exists(self.path))


class AsyncTest(Base):
    def test_the_asyncio_client(self):
        handlers = Kept()
        self.serve(handlers)

        async def main():
            c = echo_client.aconnect(self.path, caller="test")
            try:
                sums = await asyncio.gather(*(c.add(n, n) for n in range(50)))
                self.assertEqual(sums, [2 * n for n in range(50)])
                self.assertEqual(await c.secret(), "the test's")
                big = "x" * 1_600_000
                self.assertEqual(await c.echo(big), big)
                feed = await c.count(4)
                self.assertEqual([i async for i in feed], [0, 1, 2, 3])
                with self.assertRaises(echo_client.Busy):
                    await c.fail("busy")
                with self.assertRaises(rpc.TimedOut):
                    await c.wait(5, timeout=0.2)
                await c.note("n")
                feed = await c.count(1000, every=0.005)
                async for i in feed:
                    if i == 2:
                        break
                await feed.close()
            finally:
                await c.rpc.close()
        asyncio.run(main())
        self.assertEqual(until(lambda: handlers.waits())[0]["why"], "cancelled")
        self.assertEqual(until(lambda: handlers.closed_feeds == 2), True)

    def test_a_refusal_and_nothing_there(self):
        self.serve()

        async def main():
            with self.assertRaises(rpc.Mismatch):
                await aio.AsyncClient(self.path, interface="echo", version="9.0").ping()
            with self.assertRaises(rpc.Lost):
                await aio.AsyncClient(os.path.join(self.tmp, "none.sock"), connect_wait=0.1).ping()
        asyncio.run(main())


class InlineTest(unittest.TestCase):
    """Step 22.3's additions: an op answered on its connection's reading thread and `later`, from another thread (a log
    service's write, answered by the thread that commits it); an op declared and not served; arguments handed on
    unchecked; a client refusing a server of another version that did not refuse it."""

    DATA = {"interface": "late", "version": "2.1", "types": {}, "ops": {
        "queued": {"params": [{"name": "n", "type": "integer"}], "returns": "integer", "inline": True},
        "loose": {"params": [{"name": "n", "type": "integer"}], "returns": "any"},
        "someday": {"params": [], "returns": "null", "served": False}}}

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="rpc-", dir="/tmp")
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.interface = rpc.Interface(self.DATA)
        self.threads: List[str] = []
        work: "List[Any]" = []
        cond = threading.Condition()

        def worker() -> None:                       # (the committing thread: answers what was handed it)
            while True:
                with cond:
                    while not work:
                        cond.wait()
                    request, n = work.pop(0)
                request.answer(n * 2) if n >= 0 else request.fail(rpc.Refused(f"no {n}"))
        threading.Thread(target=worker, daemon=True).start()

        def queued(n: int) -> Any:
            self.threads.append(threading.current_thread().name)
            request = rpc.current()
            assert request is not None
            with cond:
                work.append((request, n))
                cond.notify()
            return request.later()

        handlers = {"queued": queued, "loose": lambda n: [n, type(n).__name__]}
        self.path = os.path.join(self.tmp, "s.sock")
        self.server = rpc.serve(self.path, self.interface, handlers, check_args=False)
        self.addCleanup(self.server.stop, 1.0)

    def test_inline_ops_are_answered_later_by_another_thread(self):
        client = rpc.connect(self.path, interface="late", version="2.0")
        self.addCleanup(client.close)
        self.assertEqual([client.call("queued", {"n": i}) for i in range(5)], [0, 2, 4, 6, 8])
        with self.assertRaisesRegex(rpc.Refused, "no -1"):
            client.call("queued", {"n": -1})
        self.assertTrue(all(name.endswith("-read") for name in self.threads), self.threads)   # its reading thread's
        self.assertEqual(self.server.pending(), 0)

    def test_unchecked_arguments_and_an_op_not_served(self):
        client = rpc.connect(self.path, interface="late")
        self.addCleanup(client.close)
        self.assertEqual(client.call("loose", {"n": "x"}), ["x", "str"])         # (check_args=False: as they came)
        with self.assertRaisesRegex(rpc.Invalid, "someday is declared, not served yet"):
            client.call("someday")

    def test_a_client_refuses_a_server_of_another_major_that_did_not_refuse_it(self):
        with self.assertRaisesRegex(rpc.Mismatch, "serves late 2.1, its client speaks 1.0: they refuse each other"):
            rpc.Client(self.path, version="1.0", hello={"interface": "late"}, reconnect=False)

    def test_an_interface_s_calls_back_are_its_services_ops(self):
        data = dict(self.DATA, callbacks={"app": {"doc": "the client's", "ops": {
            "titles": {"params": [{"name": "group", "type": "string"}, {"name": "all", "type": "boolean",
                                                                         "default": False, "keyword": True}],
                       "returns": {"map": "string"}}}}})
        made = rpc.Interface(data)
        self.assertEqual(list(made.callbacks["app"]), ["titles"])
        self.assertTrue(made.callbacks["app"]["titles"].param("all").keyword)
        with self.assertRaisesRegex(ValueError, "named by its place, after one named alone"):
            rpc.Interface(dict(data, ops={"x": {"params": [{"name": "a", "type": "string", "keyword": True},
                                                           {"name": "b", "type": "string"}]}}))
        with self.assertRaisesRegex(ValueError, "inline, a feed"):
            rpc.Interface(dict(data, ops={"x": {"params": [], "feed": True, "inline": True}}))


class InterfaceTest(unittest.TestCase):
    def test_an_interface_s_faults_are_each_said(self):
        bad = {"interface": "x", "version": "1", "types": {"T": {"union": ["U"]}, "U": {"fields": []}},
               "errors": {}, "callers": {},
               "ops": {"ping": {"params": []},
                       "a": {"params": [{"name": "k", "type": "integer", "default": 0}, {"name": "j", "type": "nope"}],
                             "key": "k", "errors": ["what"], "callers": ["who"]},
                       "b": {"params": [], "feed": True, "tell": True, "returns": {"list": "T", "map": "T"}},
                       "c": {"params": [], "for_agents": ["not", "text"]}}}
        with self.assertRaises(ValueError) as caught:
            rpc.Interface(bad)
        said = str(caught.exception)
        for fault in ("<major>.<minor>", "union member 'U'", "op ping: not a name", "j, required, after",
                      "no type 'nope'", "its key, k, is text", "no error 'what'", "no caller 'who'",
                      "a feed or a tell", "not a type expression", "op c: its for_agents is what a model is told"):
            self.assertIn(fault, said)

    def test_versions(self):
        self.assertTrue(rpc.compatible("1.2", "1.0"))
        self.assertTrue(rpc.compatible("1.2", "1.2"))
        self.assertFalse(rpc.compatible("1.2", "1.3"))
        self.assertFalse(rpc.compatible("2.0", "1.0"))
        self.assertFalse(rpc.compatible("1.x", "1.0"))


class GeneratedTest(unittest.TestCase):
    def interfaces(self):
        """Every interface of the tree whose clients are generated (a JSON file with "interface", "ops" and
        "generated")."""
        found = []
        for top in ("lighthouse", "tests", "application_layer", "apps"):
            for folder, dirs, files in os.walk(os.path.join(ROOT, top)):
                dirs[:] = [d for d in dirs if d not in ("node_modules", ".venv", "dist", "__pycache__")]
                for name in files:
                    if not name.endswith(".json"):
                        continue
                    path = os.path.join(folder, name)
                    try:
                        with open(path, encoding="utf-8") as fh:
                            data = json.load(fh)
                    except (OSError, ValueError, UnicodeDecodeError):
                        continue
                    if isinstance(data, dict) and {"interface", "ops", "generated"} <= set(data):
                        found.append(path)
        return found

    def test_the_generated_clients_are_what_their_interfaces_make(self):
        interfaces = self.interfaces()
        self.assertIn(os.path.join(TESTS, "rpc_echo", "echo.json"), interfaces)
        env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
        run = subprocess.run([sys.executable, "-m", "lighthouse.utils.rpc.generate", *interfaces, "--check"], cwd=ROOT,
                             env=dict(env, PYTHONPATH=ROOT), capture_output=True, text=True, timeout=60)
        self.assertEqual(run.returncode, 0, run.stderr)


if __name__ == "__main__":
    unittest.main()
