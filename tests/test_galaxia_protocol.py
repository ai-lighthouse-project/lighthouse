"""galaxia_interface's protocol (galaxia/sdk/galaxia_interface/protocol.py): one JSON line per message
with raw bytes after it, requests and answers both ways matched by id, events in order, streams one way and both ways,
cancel from either side, the hellos' versions, and a peer that dies."""

import io
import os
import sys
import threading
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import _suite_home  # noqa: E402,F401 - the suite's home, never the user's, before anything reads one
import galaxia  # noqa: E402,F401 - this checkout's galaxia_app first (galaxia/sdk)
from galaxia_interface import protocol  # noqa: E402
from galaxia_interface.errors import GalaxiaError, Gone, Invalid, NotFound, Refused  # noqa: E402
from galaxia_interface.protocol import APP, GALAXIA, Connection, Stream, Streamed  # noqa: E402

WAIT = 10.0


def pair(serve_app=None, serve_galaxia=None, events=None, app_version=protocol.VERSION, reattach=False):
    """Two connected sides over pipes: (app's, galaxia's), their hellos made (the app's saying it takes a reattach,
    with `reattach`)."""
    a_r, g_w = os.pipe()
    g_r, a_w = os.pipe()
    app = Connection(os.fdopen(a_r, "rb"), os.fdopen(a_w, "wb"), APP, serve=serve_app, name="app",
                     on_event=(lambda n, a: events.append((n, a))) if events is not None else None)
    gal = Connection(os.fdopen(g_r, "rb"), os.fdopen(g_w, "wb"), GALAXIA, serve=serve_galaxia, name="galaxia")
    said = {}

    def app_hello():
        try:
            said["app"] = app.exchange({"protocol": app_version, "app": "t", "library": "test",
                                        **({"reattach": True} if reattach else {})}, first=True,
                                       check=lambda t: protocol.refusal(app_version, t.get("protocol"), "Galaxia", "t"))
        except GalaxiaError as exc:
            said["app_error"] = exc
    t = threading.Thread(target=app_hello)
    t.start()
    try:
        said["galaxia"] = gal.exchange({"protocol": protocol.VERSION, "calls": []}, first=False,
                                       check=lambda t: protocol.refusal(protocol.VERSION, t.get("protocol"), "t",
                                                                        "Galaxia"))
    except GalaxiaError as exc:
        said["galaxia_error"] = exc
    t.join(WAIT)
    return app, gal, said


class FramingTest(unittest.TestCase):
    def test_a_message_s_bytes_follow_its_line_raw_each_in_its_place(self):
        msg = {"id": 3, "call": "docs.edit", "args": {"update": b"\x00\n\xff", "more": [b"ab", {"c": b""}],
                                                       "text": "a line\nand another"}}
        raw = protocol.encode(msg)
        line, rest = raw.split(b"\n", 1)
        self.assertNotIn(b"\n", line)                              # one line, whatever the strings hold
        self.assertIn(b'"bytes":5', line)
        self.assertEqual(rest, b"\x00\n\xffab")                    # raw, never base64
        self.assertEqual(protocol.read_message(io.BytesIO(raw)), msg)

    def test_messages_one_after_another_and_the_end(self):
        stream = io.BytesIO(protocol.encode({"a": b"xy"}) + protocol.encode({"b": 1}) + b'{"cut": ')
        self.assertEqual(protocol.read_message(stream), {"a": b"xy"})
        self.assertEqual(protocol.read_message(stream), {"b": 1})
        self.assertIsNone(protocol.read_message(stream))           # cut off mid-line: the other side is gone
        self.assertIsNone(protocol.read_message(io.BytesIO(protocol.encode({"a": b"xyz"})[:-1])))   # bytes cut off

    def test_what_is_not_a_message(self):
        with self.assertRaises(Invalid):
            protocol.read_message(io.BytesIO(b"not json\n"))
        with self.assertRaises(Invalid):
            protocol.read_message(io.BytesIO(b"[1, 2]\n"))
        with self.assertRaises(TypeError):                       # (a side's send says Invalid)
            protocol.encode({"x": object()})

    def test_versions_of_one_major_work_together_and_others_refuse(self):
        self.assertIsNone(protocol.refusal("1.0", "1.7", "an app", "Galaxia"))
        said = protocol.refusal("1.0", "2.0", "an app", "Galaxia")
        self.assertIn("2.0", said)
        self.assertIn("1.0", said)
        self.assertIsNotNone(protocol.refusal("1.0", None, "an app", "Galaxia"))


class ConnectionTest(unittest.TestCase):
    def setUp(self):
        self.closing = []

    def tearDown(self):
        for c in self.closing:
            c.close()

    def connect(self, **kw):
        app, gal, said = pair(**kw)
        self.closing += [app, gal]
        self.assertIn("app", said, said)
        self.assertIn("galaxia", said, said)
        app.start()
        gal.start()
        return app, gal

    def test_requests_both_ways_ids_their_own_and_a_call_back_answered_while_one_waits(self):
        seen = []

        def serve_galaxia(call, args, inc):
            seen.append(("galaxia", inc.id))
            if call == "ask_back":                                 # Lighthouse asks the app while the app waits on it
                return {"back": gal.request("double", {"n": args["n"]}, WAIT)}
            return {"echo": args}

        def serve_app(call, args, inc):
            seen.append(("app", inc.id))
            if call == "double":
                return args["n"] * 2
            raise NotFound(f"{call}: none")
        app, gal = self.connect(serve_app=serve_app, serve_galaxia=serve_galaxia)
        self.assertEqual(app.request("echo", {"b": b"\x01"}, WAIT), {"echo": {"b": b"\x01"}})
        self.assertEqual(app.request("ask_back", {"n": 21}, WAIT), {"back": 42})
        self.assertEqual(gal.request("double", {"n": 2}, WAIT), 4)
        self.assertTrue(all(i % 2 == 1 for side, i in seen if side == "galaxia"))   # the app's ids odd
        self.assertTrue(all(i % 2 == 0 for side, i in seen if side == "app"))       # Lighthouse's even
        with self.assertRaises(NotFound):                         # an error keeps its kind across
            gal.request("nope", {}, WAIT)

    def test_many_requests_at_once_each_its_own_answer(self):
        def serve(call, args, inc):
            time.sleep(0.01 * (args["n"] % 3))
            return args["n"]
        app, gal = self.connect(serve_galaxia=serve)
        got = {}
        threads = [threading.Thread(target=lambda n=n: got.__setitem__(n, app.request("x", {"n": n}, WAIT)))
                   for n in range(30)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(WAIT)
        self.assertEqual(got, {n: n for n in range(30)})

    def test_a_handler_s_bug_is_its_call_s_error_and_the_connection_goes_on(self):
        def serve(call, args, inc):
            if call == "bug":
                raise KeyError("oops")
            return "fine"
        app, gal = self.connect(serve_galaxia=serve)
        with self.assertRaises(GalaxiaError) as ctx:
            app.request("bug", {}, WAIT)
        self.assertEqual(ctx.exception.kind, "error")
        self.assertIn("KeyError", str(ctx.exception))
        self.assertEqual(app.request("ok", {}, WAIT), "fine")

    def test_events_have_no_answer_and_come_in_order(self):
        events = []
        app, gal = self.connect(events=events)
        for n in range(20):
            gal.tell("tick", {"n": n})
        self.assertEqual(gal.request("protocol.echo", {}, WAIT).__class__, Stream)   # (a request after them)
        end = time.time() + WAIT
        while len(events) < 20 and time.time() < end:
            time.sleep(0.01)
        self.assertEqual(events, [("tick", {"n": n}) for n in range(20)])

    def test_a_stream_s_items_as_they_come_then_its_end(self):
        def serve(call, args, inc):
            return Streamed(iter([{"n": 1}, b"\x00raw", {"n": 3}]))
        app, gal = self.connect(serve_galaxia=serve)
        s = app.request("frames", {}, WAIT)
        self.assertIsInstance(s, Stream)
        self.assertEqual(list(s), [{"n": 1}, b"\x00raw", {"n": 3}])
        self.assertTrue(s.ended)
        self.assertIs(s.get(0.1), Stream.END)

    def test_a_stream_that_fails_raises_where_its_items_stop(self):
        def serve(call, args, inc):
            def items():
                yield 1
                raise Refused("no more")
            return Streamed(items())
        app, gal = self.connect(serve_galaxia=serve)
        s = app.request("x", {}, WAIT)
        self.assertEqual(s.get(WAIT), 1)
        with self.assertRaises(Refused):
            s.get(WAIT)

    def test_cancel_stops_the_producer_and_tells_it(self):
        stopped = threading.Event()
        told = threading.Event()

        def serve(call, args, inc):
            def items():
                try:
                    n = 0
                    while not inc.cancelled.is_set():
                        yield n
                        n += 1
                        inc.cancelled.wait(0.01)
                finally:
                    stopped.set()
            return Streamed(items(), cancel=told.set)
        app, gal = self.connect(serve_galaxia=serve)
        s = app.request("forever", {}, WAIT)
        self.assertEqual([s.get(WAIT) for _ in range(3)], [0, 1, 2])
        s.close()
        self.assertTrue(told.wait(WAIT))
        self.assertTrue(stopped.wait(WAIT))
        self.assertIs(s.get(0.1), Stream.END)
        self.assertEqual(app.request("protocol.echo", {}, WAIT).__class__, Stream)    # still answering

    def test_a_stream_both_ways_the_echo_bytes_included(self):
        app, gal = self.connect()
        s = gal.request("protocol.echo", {}, WAIT)                 # the protocol's own: whatever the app is
        for item in ({"a": 1}, b"\x00\xff", [b"x", "y"]):
            s.send(item)
            self.assertEqual(s.get(WAIT), item)
        s.close()
        with self.assertRaises(Gone):
            s.send("after")

    def test_a_peer_that_dies_fails_what_waits_and_ends_its_streams(self):
        hold = threading.Event()

        def serve(call, args, inc):
            if call == "slow":
                hold.wait(WAIT)
                return "late"
            return Streamed(iter(lambda: hold.wait(0.05) or 1, None))
        closed = []
        app, gal = self.connect(serve_galaxia=serve)
        app._on_close = closed.append
        s = app.request("forever", {}, WAIT)
        self.assertEqual(s.get(WAIT), 1)
        waiting = {}
        t = threading.Thread(target=lambda: waiting.update(r=self.catch(lambda: app.request("slow", {}, WAIT))))
        t.start()
        time.sleep(0.1)
        gal.close()                                                # Lighthouse's end of the pipe gone
        t.join(WAIT)
        hold.set()
        self.assertIsInstance(waiting["r"], Gone)
        with self.assertRaises(Gone):
            while True:
                if s.get(WAIT) is Stream.END:
                    break
        self.assertTrue(app.closed.is_set())
        end = time.time() + WAIT
        while not closed and time.time() < end:                     # told once, after what waited was failed
            time.sleep(0.01)
        self.assertEqual(len(closed), 1)
        with self.assertRaises(Gone):
            app.request("any", {}, WAIT)

    def test_a_request_with_no_answer_in_time(self):
        def serve(call, args, inc):
            inc.cancelled.wait(WAIT)
            return "late"
        app, gal = self.connect(serve_galaxia=serve)
        with self.assertRaises(GalaxiaError) as ctx:
            app.request("slow", {}, 0.2)
        self.assertEqual(ctx.exception.kind, "timeout")

    @staticmethod
    def catch(fn):
        try:
            return fn()
        except GalaxiaError as exc:
            return exc


class HelloTest(unittest.TestCase):
    def test_another_major_and_both_refuse_saying_why(self):
        app, gal, said = pair(app_version="2.0")
        for c in (app, gal):
            self.addCleanup(c.close)
        self.assertIsInstance(said["galaxia_error"], Refused)
        self.assertIsInstance(said["app_error"], Refused)
        for side in ("galaxia_error", "app_error"):
            self.assertIn("2.0", str(said[side]))
            self.assertIn(protocol.VERSION, str(said[side]))

    def test_a_newer_minor_works(self):
        app, gal, said = pair(app_version="1.9")
        for c in (app, gal):
            self.addCleanup(c.close)
        self.assertEqual(said["galaxia"]["protocol"], "1.9")
        self.assertEqual(said["app"]["protocol"], protocol.VERSION)

    def test_a_first_message_that_is_no_hello(self):
        r, w = os.pipe()
        os.write(w, protocol.encode({"id": 1, "call": "x", "args": {}}))
        os.close(w)
        sink = open(os.devnull, "wb")
        self.addCleanup(sink.close)
        c = Connection(os.fdopen(r, "rb"), sink, GALAXIA)
        with self.assertRaises(Invalid):
            c.exchange({"protocol": protocol.VERSION}, first=False)
        self.assertTrue(c.closed.is_set())


def files_past_select_limit(test):
    """Files held open till `test` ends, so the next file opened is numbered past 1024 -- select()'s limit -- as late in
    a whole run of the suite (raising this process's limit for it, where it may)."""
    import resource
    soft, hard = resource.getrlimit(resource.RLIMIT_NOFILE)
    if soft < 1200:
        if hard != resource.RLIM_INFINITY and hard < 1200:
            test.skipTest(f"no more than {hard} files may be open")
        resource.setrlimit(resource.RLIMIT_NOFILE, (1200, hard))
        test.addCleanup(resource.setrlimit, resource.RLIMIT_NOFILE, (soft, hard))
    held = []
    test.addCleanup(lambda: [os.close(fd) for fd in held])
    while not held or held[-1] < 1030:
        held.append(os.open(os.devnull, os.O_RDONLY))


class RawGalaxia:
    """Lighthouse's side played by hand over a pipe: each message written, and each the app sends read back -- or none
    within a time (what a test of what the app must not send needs)."""

    def __init__(self, test, serve_app):
        a_r, g_w = os.pipe()
        g_r, a_w = os.pipe()
        self.out = os.fdopen(g_w, "wb")
        self.fd = g_r
        self.reader = os.fdopen(g_r, "rb", buffering=0)
        self.app = Connection(os.fdopen(a_r, "rb"), os.fdopen(a_w, "wb"), APP, serve=serve_app, name="app",
                              on_reattach=lambda theirs: self.reattached.append(theirs))
        self.reattached = []
        test.addCleanup(self.app.close)
        test.addCleanup(self.out.close)
        test.addCleanup(self.reader.close)
        said = {}
        t = threading.Thread(target=lambda: said.update(theirs=self.app.exchange(
            {"protocol": protocol.VERSION, "app": "t", "library": "test", "reattach": True}, first=True,
            check=lambda theirs: protocol.refusal(protocol.VERSION, theirs.get("protocol"), "Galaxia", "t"))))
        t.start()
        self.hello = self.read()
        self.send({"hello": {"protocol": protocol.VERSION, "calls": ["a"]}})
        t.join(WAIT)
        self.app.start()

    def send(self, msg):
        self.out.write(protocol.encode(msg))
        self.out.flush()

    def read(self, wait=WAIT):
        import selectors
        with selectors.DefaultSelector() as ready:  # (not select.select: late in a whole run its pipe is past fd 1024)
            ready.register(self.fd, selectors.EVENT_READ)
            if not ready.select(wait):
                return None
        return protocol.read_message(self.reader)


class ReattachTest(unittest.TestCase):
    """The reattach hello (DESIGN.md, step 23, 6): Lighthouse attached again mid-session -- what the app waited for fails,
    its streams end both ways, nothing it was still to send for the attachment before goes out after its hello again,
    and it serves on."""

    def connect(self, **kw):
        app, gal, said = pair(**{"reattach": True, **kw})
        self.addCleanup(app.close)
        self.addCleanup(gal.close)
        app.start()
        gal.start()
        return app, gal

    def test_the_app_says_it_takes_one_and_says_hello_again_after_nothing_of_the_attachment_before(self):
        hold, began = threading.Event(), threading.Event()

        def serve(call, args, inc):
            if call == "slow":
                began.set()
                hold.wait(WAIT)
                return "late"
            return call
        g = RawGalaxia(self, serve)
        self.assertIs(g.hello["hello"]["reattach"], True)          # its first hello: it takes a reattach
        g.send({"id": 2, "call": "slow", "args": {}})              # a call of the attachment before, answered late
        self.assertTrue(began.wait(WAIT))
        g.send({"hello": {"protocol": protocol.VERSION, "calls": ["a", "b"], "reattach": True}})
        again = g.read()
        self.assertEqual(again, {"hello": {"protocol": protocol.VERSION, "app": "t", "library": "test",
                                           "reattach": True}})
        hold.set()                                                 # its answer now: for an attachment gone
        g.send({"id": 2, "call": "fast", "args": {}})              # (a new stream's ids start again: the same id)
        self.assertEqual(g.read(), {"reply": 2, "value": "fast"})
        self.assertIsNone(g.read(0.3))                             # "late" never sent
        self.assertEqual(g.app.peer["calls"], ["a", "b"])          # the new hello's, kept
        self.assertEqual(len(g.reattached), 1)
        self.assertEqual(g.app.attachments, 2)

    def test_a_reattach_mid_call_and_with_streams_open_both_ways(self):
        hold = threading.Event()
        stopped = threading.Event()

        def serve_galaxia(call, args, inc):
            if call == "slow":
                hold.wait(WAIT)
                return "late"
            if call == "ticks":
                return Streamed(iter(lambda: None if inc.cancelled.wait(0.02) else 1, None))
            return call

        def serve_app(call, args, inc):
            if call == "feed":
                return Streamed(iter(lambda: None if inc.cancelled.wait(0.02) else 2, None), cancel=stopped.set)
            return f"app: {call}"
        app, gal = self.connect(serve_app=serve_app, serve_galaxia=serve_galaxia)
        ticks = app.request("ticks", {}, WAIT)                     # the app's: answered with a stream
        self.assertEqual(ticks.get(WAIT), 1)
        feed = gal.request("feed", {}, WAIT)                       # Lighthouse's: the app answering with a stream
        self.assertEqual(feed.get(WAIT), 2)
        waited = {}
        t = threading.Thread(target=lambda: waited.update(r=ConnectionTest.catch(lambda: app.request("slow", {},
                                                                                                       WAIT))))
        t.start()
        time.sleep(0.1)
        theirs = gal.reattach({"protocol": protocol.VERSION, "calls": ["x"]}, WAIT)
        self.assertEqual(theirs["reattach"], True)
        t.join(WAIT)
        self.assertIsInstance(waited["r"], Gone)                   # what the app waited for: gone
        with self.assertRaises(Gone):                              # the stream it was answered with: ended so
            while ticks.get(WAIT) is not Stream.END:
                pass
        self.assertTrue(stopped.wait(WAIT))                        # the one it was answering: cancelled
        with self.assertRaises(Gone):                              # (Lighthouse's side of it: ended too)
            while feed.get(WAIT) is not Stream.END:
                pass
        hold.set()
        self.assertFalse(app.closed.is_set())
        self.assertEqual(app.request("again", {}, WAIT), "again")  # both ways, as before
        self.assertEqual(gal.request("still", {}, WAIT), "app: still")
        self.assertEqual(app.peer["calls"], ["x"])

    def test_an_app_that_did_not_say_it_takes_one_is_not_reattached(self):
        app, gal = self.connect(reattach=False)
        with self.assertRaises(Refused):
            gal.reattach({"protocol": protocol.VERSION, "calls": []}, WAIT)
        self.assertEqual(gal.request("protocol.echo", {}, WAIT).__class__, Stream)    # nothing changed

    def test_another_major_on_a_reattach_is_refused_both_ways(self):
        g = RawGalaxia(self, lambda call, args, inc: call)
        g.send({"hello": {"protocol": "2.0", "calls": [], "reattach": True}})
        again = g.read()
        self.assertIn("2.0", again["hello"]["refused"])
        self.assertTrue(g.app.wait(WAIT))

    def test_its_files_numbered_past_select_s_limit(self):
        """Late in a whole run the process has many files open, so the pipes here are numbered past 1024, which
        select() refuses ("filedescriptor out of range in select()"): RawGalaxia waits on them as a selector does."""
        files_past_select_limit(self)
        g = RawGalaxia(self, lambda call, args, inc: call)
        self.assertGreater(g.fd, 1024)
        g.send({"id": 1, "call": "fast", "args": {}})
        self.assertEqual(g.read(), {"reply": 1, "value": "fast"})
        self.assertIsNone(g.read(0.2))


if __name__ == "__main__":
    unittest.main()
