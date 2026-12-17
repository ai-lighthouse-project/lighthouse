"""The context service's lanes (lighthouse/agents/context/ops.py's ContextLanes, in rpc's server): a session's requests
answered one at a time, in the order they came; different sessions' side by side, so a read that waits holds up only
its own -- asked as the clients of before ask (legacy.py's lines, in the test's process: context_lines.serve)."""

import io
import json
import os
import random
import sqlite3
import _suite_home  # noqa: E402,F401 - the suite's home, never the user's, before anything reads one
from joined import joined  # noqa: E402
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, REPO)

from lighthouse.agents.context import building as ag_home  # noqa: E402
from context_lines import Server, serve  # noqa: E402
from context_lines import server_for  # noqa: E402
from lighthouse.agents.context.store import connection, paths  # noqa: E402
from lighthouse.agents.execution.harnesses.codex import adaptor as codex  # noqa: E402

WAIT = 10        # seconds: how long a test waits for what should come at once


class Stub:
    """A manager whose reads the test controls: `read_logged` runs `hold(properties, row)` first."""

    name = "stub"

    def __init__(self, hold, handled):
        self.hold, self.handled = hold, handled

    def init(self, gatherer):
        pass

    def set_pollers(self, pollers):
        pass

    def read_logged(self, gatherer, row, *, properties=None, **_):
        self.hold(properties, row)
        self.handled.append(((properties or {}).get("channel"), row))
        return [{"type": "x", "id": str(row), "payload": {"row": row, "pad": "y" * 20000}}], row, {}


class StubServer(Server):
    """A gatherer whose sessions are told apart by `channel` (as one whose types declare it identifying)."""

    def __init__(self, hold=lambda properties, row: None):
        self.handled = []
        super().__init__(lambda gatherer: Stub(hold, self.handled))

    def identifying(self, gatherer):
        return ("channel",)


def read(channel, row, **more):
    request = {"op": "read", "gatherer": "g", "row": row, **more}
    if channel is not None:
        request["properties"] = {"channel": channel}
    return request


class Out(io.StringIO):
    """stdout as the harness reads it: each write in pieces, the thread switching between them -- a line
    two lanes wrote at once would come out mixed -- and each whole line seen, as it is."""

    def __init__(self):
        super().__init__()
        self.seen, self.changed = [], threading.Condition()

    def write(self, text):
        for i in range(0, len(text), 4096):
            super().write(text[i:i + 4096])
            time.sleep(0)
        return len(text)

    def flush(self):
        with self.changed:
            self.seen = [json.loads(line) for line in self.getvalue().splitlines()]
            self.changed.notify_all()

    def wait_for(self, ids):
        """Once every one of `ids` is answered (failing the test after WAIT seconds)."""
        with self.changed:
            if not self.changed.wait_for(lambda: set(ids) <= {a["id"] for a in self.seen}, WAIT):
                raise AssertionError(f"not answered: {sorted(set(ids) - {a['id'] for a in self.seen})}")


def in_background(server, requests, out, **kwargs):
    lines = [json.dumps(dict(r, id=i)) for i, r in enumerate(requests, 1)] if isinstance(requests, list) else requests
    done = threading.Thread(target=serve, args=(server, lines, out), kwargs=kwargs, daemon=True)
    done.start()
    return done


class LanesTest(unittest.TestCase):
    def test_a_session_that_waits_holds_up_no_other(self):
        release = threading.Event()
        server = StubServer(lambda properties, row: release.wait(WAIT) if properties == {"channel": "a"} else None)
        out = Out()
        done = in_background(server, [read("a", 1), read("b", 2), read("b", 3), read(None, 4), {"op": "ping"}], out)
        try:
            out.wait_for([2, 3, 4, 5])                 # b's, the gatherer's with no session, and the ping
            self.assertNotIn(1, [a["id"] for a in out.seen])
        finally:
            release.set()
        done.join(WAIT)
        self.assertFalse(done.is_alive())
        self.assertEqual([a["id"] for a in out.seen][-1], 1)

    def test_a_session_s_records_are_stored_beside_its_read_not_behind_it(self):
        release = threading.Event()

        class Records(StubServer):
            def stored(self, gatherer, properties, events, manager=None):
                self.handled.append((properties.get("channel"), "insert", [e["id"] for e in events]))
                return {"rows": [], "last": None, "kept": []}

        server = Records(lambda properties, row: release.wait(WAIT))
        insert = lambda ids, **more: {"op": "insert", "gatherer": "g", "properties": {"channel": "a"},   # noqa: E731
                                      "events": [{"type": "turn_stopped", "id": i} for i in ids], **more}
        out = Out()
        done = in_background(server, [read("a", 1), insert(["f1"], lane="records"), insert(["f2"], lane="records"),
                                      insert(["e1"])], out)
        try:
            out.wait_for([2, 3])                       # the records: while the read waits
            self.assertEqual([h for h in server.handled if h[1] == "insert"],
                             [("a", "insert", ["f1"]), ("a", "insert", ["f2"])])        # in the order they came
            self.assertNotIn(4, [a["id"] for a in out.seen])                          # any other insert: behind it
        finally:
            release.set()
        done.join(WAIT)
        self.assertFalse(done.is_alive())
        self.assertEqual([a["id"] for a in out.seen][-2:], [1, 4])

    def test_a_session_s_requests_are_answered_in_the_order_they_came(self):
        def hold(properties, row):
            time.sleep(random.uniform(0, 0.01) if row % 2 else 0.03 / row)    # the later, the quicker
        server = StubServer(hold)
        requests = [read(channel, row) for row in range(1, 41) for channel in ("a", "b", "c")
                    if (row + ord(channel)) % 3]
        out = Out()
        serve(server, [json.dumps(dict(r, id=i)) for i, r in enumerate(requests, 1)], out)
        for channel in ("a", "b", "c"):
            sent = [i for i, r in enumerate(requests, 1) if r["properties"]["channel"] == channel]
            self.assertEqual([a["id"] for a in out.seen if a["id"] in sent], sent)          # answered in turn
            self.assertEqual([row for c, row in server.handled if c == channel],
                             [r["row"] for r in requests if r["properties"]["channel"] == channel])   # and run in turn

    def test_every_request_is_answered_once_whole_with_its_id(self):
        server = StubServer(lambda properties, row: time.sleep(random.uniform(0, 0.005)))
        requests = [read(f"s{n % 12}", n) for n in range(1, 121)] + [{"op": "dance", "gatherer": "g"}]
        out = Out()
        serve(server, [json.dumps(dict(r, id=i)) for i, r in enumerate(requests, 1)] + ["not json", "[1]"], out)
        lines = out.getvalue().splitlines()
        answers = [json.loads(line) for line in lines]                  # each line one JSON answer, unmixed
        self.assertEqual(len(lines), len(requests) + 2)
        self.assertEqual(sorted(a["id"] for a in answers if a["id"] is not None), list(range(1, len(requests) + 1)))
        for a in answers:
            if a["id"] is not None and a["id"] <= 120:
                self.assertEqual(a["context"][0]["payload"], {"row": a["id"], "pad": "y" * 20000})
        self.assertEqual(sum(1 for a in answers if a["id"] is None and "error" in a), 2)   # the two that are no request

    def test_serve_returns_once_every_request_is_answered(self):
        server = StubServer(lambda properties, row: time.sleep(0.2))
        out = Out()
        began = time.monotonic()
        release = connection.release

        def close_worker():
            time.sleep(0.05)
            release()

        # A worker closing its connection still belongs to the server until cleanup finishes.
        with mock.patch.object(connection, "release", close_worker):
            serve(server, [json.dumps(dict(read(c, n), id=n)) for n, c in enumerate("aabbc", 1)], out)
        self.assertEqual(sorted(a["id"] for a in out.seen), [1, 2, 3, 4, 5])
        self.assertLess(time.monotonic() - began, WAIT)                    # lanes left idle do not linger on
        self.assertEqual([t.name for t in threading.enumerate() if t.name.startswith("context-worker")], [])

    def test_requests_wait_while_the_gatherer_s_sessions_are_not_told_apart(self):
        """A new gatherer's requests run in one lane until its database says what tells its sessions
        apart; one after that waits for those before it, instead of running beside them."""
        started, release, known = threading.Event(), threading.Event(), threading.Event()

        def hold(properties, row):
            if row == 1:
                known.set()                            # its database is made, with its types
                started.set()
                release.wait(WAIT)

        class New(StubServer):
            def identifying(self, gatherer):
                return ("channel",) if known.is_set() else None

        def lines():
            yield json.dumps(dict(read("a", 1), id=1))
            started.wait(WAIT)
            yield json.dumps(dict(read("a", 2), id=2))     # a's next, and b's: by session now, after 1
            yield json.dumps(dict(read("b", 3), id=3))

        server, out = New(hold), Out()
        done = in_background(server, lines(), out)
        started.wait(WAIT)
        time.sleep(0.3)
        self.assertEqual(out.seen, [])
        self.assertEqual(server.handled, [])
        release.set()
        done.join(WAIT)
        self.assertEqual(sorted(a["id"] for a in out.seen), [1, 2, 3])
        self.assertEqual(server.handled[0], ("a", 1))

    def test_a_broken_stdout_ends_serving(self):
        class Closed(io.StringIO):
            def write(self, text):
                raise BrokenPipeError("the harness is gone")
        with self.assertRaises(BrokenPipeError):
            serve(StubServer(), [json.dumps(dict(read("a", 1), id=1)), json.dumps(dict(read("b", 2), id=2))], Closed())


class Waits(Stub):
    """A manager whose reads wait until their harness hangs up (`stopped`), or WAIT seconds: each row's start set in
    `began`, and each read kept in `handled` as (channel, row, whether it was stopped)."""

    def __init__(self, handled, began):
        super().__init__(None, handled)
        self.began = began

    def read_logged(self, gatherer, row, *, properties=None, stopped=None, **_):
        self.began.setdefault(row, threading.Event()).set()
        end = time.monotonic() + WAIT
        while not (stopped is not None and stopped()) and time.monotonic() < end:
            time.sleep(0.01)
        self.handled.append(((properties or {}).get("channel"), row, stopped is not None and stopped()))
        return [], None, {}


class HungUpTest(unittest.TestCase):
    """`hung_up`: the harness hung up on the call a session's read is for -- that read stops waiting, at once."""

    def setUp(self):
        self.began = {r: threading.Event() for r in range(1, 5)}
        self.server = StubServer()
        self.server.factory = lambda gatherer: Waits(self.server.handled, self.began)

    def hung_up(self, channel, i):
        return json.dumps({"op": "hung_up", "gatherer": "g", "properties": {"channel": channel}, "id": i})

    def test_the_read_running_in_its_session_s_lane_stops_and_no_other(self):
        out = Out()

        def lines():
            yield json.dumps(dict(read("a", 1), id=1))
            yield json.dumps(dict(read("b", 2), id=2))
            self.began[1].wait(WAIT)
            self.began[2].wait(WAIT)
            yield self.hung_up("a", 3)
            out.wait_for([3, 1])
            yield self.hung_up("c", 4)                 # a session with no read running: nothing to stop
            out.wait_for([4])
            yield self.hung_up("b", 5)

        began = time.monotonic()
        done = in_background(self.server, lines(), out)
        done.join(WAIT)
        self.assertFalse(done.is_alive())
        self.assertLess(time.monotonic() - began, WAIT / 2)                    # neither read waited it out
        by_id = {a["id"]: a for a in out.seen}
        self.assertEqual((by_id[3]["stopped"], by_id[4]["stopped"], by_id[5]["stopped"]), (True, False, True))
        self.assertEqual([a["id"] for a in out.seen], [3, 1, 4, 5, 2])          # b's read went on until told
        self.assertEqual(sorted(self.server.handled), [("a", 1, True), ("b", 2, True)])

    def test_a_read_queued_behind_the_one_stopped_is_not_stopped_with_it(self):
        out = Out()

        def lines():
            yield json.dumps(dict(read("a", 1), id=1))
            yield json.dumps(dict(read("a", 2), id=2))     # its harness's next call, in the same lane
            self.began[1].wait(WAIT)
            yield self.hung_up("a", 3)
            self.began[2].wait(WAIT)
            time.sleep(0.3)
            self.assertNotIn(2, [a["id"] for a in out.seen])                    # still waiting
            yield self.hung_up("a", 4)

        done = in_background(self.server, lines(), out)
        done.join(WAIT)
        self.assertFalse(done.is_alive())
        self.assertEqual(self.server.handled, [("a", 1, True), ("a", 2, True)])
        self.assertEqual([a["id"] for a in out.seen], [3, 1, 4, 2])


class GathererTest(unittest.TestCase):
    """Sessions side by side on a real gatherer: one sqlite file, written from a thread per session."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.saved = paths.TRACE_DIR, paths.HOME, os.environ.get("LIGHTHOUSE_HOME")
        paths.HOME = os.environ["LIGHTHOUSE_HOME"] = os.path.join(self.tmp.name)    # a worker started finds it too
        paths.TRACE_DIR = os.path.join(paths.HOME, "groups")
        ag_home._HOMES.clear()

    def tearDown(self):
        connection.release()
        paths.TRACE_DIR, paths.HOME, home = self.saved
        if home is None:
            os.environ.pop("LIGHTHOUSE_HOME", None)
        else:
            os.environ["LIGHTHOUSE_HOME"] = home
        ag_home._HOMES.clear()
        self.tmp.cleanup()

    @staticmethod
    def user(text, n):
        return {"type": "message", "role": "user", "id": f"u{n}", "content": [{"type": "input_text", "text": text}]}

    @staticmethod
    def agent(text, n):
        return {"type": "message", "role": "assistant", "id": f"a{n}",
                "content": [{"type": "output_text", "text": text}]}

    def ask(self, requests):
        out = io.StringIO()
        serve(server_for(), [json.dumps(dict(r, id=i)) for i, r in enumerate(requests, 1)], out)
        return sorted((json.loads(line) for line in out.getvalue().splitlines()), key=lambda a: a["id"])

    def test_sessions_write_and_read_one_gatherer_at_once(self):
        self.ask([{"op": "rewrite", "gatherer": "g", "properties": {"channel": "c0"},
                   "events": codex.to_events([self.user("start", 0)])}])            # the gatherer, made
        lanes, stored = set(), Server.stored

        def seen(server, *args, **more):
            lanes.add(threading.get_ident())
            return stored(server, *args, **more)
        requests = []
        for turn in range(1, 6):
            for c in ("c1", "c2", "c3"):
                history = [m for k in range(1, turn + 1) for m in (self.user(f"{c} {k}", k), self.agent(f"ok {k}", k))]
                session = {"gatherer": "g", "properties": {"channel": c}}
                requests += [
                    {"op": "rewrite", **session, "events": codex.to_events(history[:-1])},
                    {"op": "insert", **session, "lane": "records", "events": [         # its answer, as the hook records it
                        {"type": "reply_part", "id": f"{c}-{turn}:0", "payload": codex.to_events(history[-1:])[0],
                         "properties": {"answer_id": f"{c}-{turn}"}}]},
                    {"op": "insert", **session, "events": [{"type": f"note_{c}", "id": f"n{turn}", "payload": turn}]},
                    {"op": "latest", **session, "n": 2}]
        Server.stored = seen
        try:
            answers = self.ask(requests)
        finally:
            Server.stored = stored
        self.assertEqual([a["id"] for a in answers], list(range(1, len(requests) + 1)))
        failed = [a for a in answers if a.get("error") or ("context" in a and a["context"] is None)]
        self.assertEqual(failed, [])                                             # no "database is locked"
        self.assertGreater(len(lanes), 2)                                        # a lane per session
        conn = joined(paths.db_path("g"))
        try:
            for c in ("c1", "c2", "c3"):
                ids = [e for (e,) in conn.execute("SELECT event_id FROM events WHERE p_channel = ? AND event_id NOT LIKE "
                                                  "'group:%'", (c,))]          # (its `group` record apart)
                self.assertEqual(len(ids), len(set(ids)))                        # each event once
                self.assertEqual(len(ids), 9 + 5 + 5)           # 5 turns' messages but the last answer; 5 notes; 5 answers' parts
        finally:
            conn.close()

    def test_threads_insert_and_read_at_once(self):
        """Each thread its own connection (`connection.connection`), each waiting for the others' writes."""
        from lighthouse.agents.context.interface import Event
        ag_home.manager("g").init("g")
        errors = []

        def work(c):
            try:
                manager = ag_home.manager("g")
                manager.policy.jobs = None                  # no check or build started: reads alone
                manager.init("g")
                types = {t.name: t.id for t in manager.event_types("g")}
                for n in range(60):
                    row = manager.insert("g", Event(types["user_message"], {"n": n}, id=f"{c}-{n}",
                                                    properties={"channel": c}, text=f"message {n} of {c}"))
                    self.assertIsNotNone(row)
                    if n % 10 == 9:
                        manager.read_logged("g", row, properties={"channel": c})
            except Exception as exc:  # noqa: BLE001
                errors.append(repr(exc))
            finally:
                connection.release()
        threads = [threading.Thread(target=work, args=(f"t{i}",)) for i in range(4)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(60)
        self.assertEqual(errors, [])
        conn = joined(paths.db_path("g"))
        try:
            self.assertEqual(conn.execute("SELECT count(*) FROM events").fetchone()[0], 240)
            self.assertEqual(conn.execute("SELECT count(*) FROM _reads").fetchone()[0], 24)
        finally:
            conn.close()

    def test_a_connection_is_a_thread_s_own(self):
        here = connection.connection("g")
        self.assertIs(connection.connection("g"), here)
        there = []
        t = threading.Thread(target=lambda: (there.append(connection.connection("g")), connection.release()))
        t.start()
        t.join()
        self.assertIsNot(there[0], here)
        with self.assertRaises(sqlite3.ProgrammingError):
            there[0].execute("SELECT 1")                                # closed as its thread ended
        connection.release()
        self.assertIsNone(connection.opened("g"))


if __name__ == "__main__":
    unittest.main()
