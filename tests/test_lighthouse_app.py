"""lighthouse_app, the library apps are written with (lighthouse/sdk): the `lighthouse` object as definition.py
defines it, the handlers an app registers on it, `at`, errors by kind, the fake Lighthouse an app is tested against, and
an app's program's stdout kept to the protocol alone."""

import inspect
import json
import os
import subprocess
import sys
import tempfile
import textwrap
import time
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import _suite_home  # noqa: E402,F401 - the suite's home, never the user's, before anything reads one
import lighthouse  # noqa: E402,F401 - this checkout's lighthouse_app first (lighthouse/sdk)
from lighthouse_app import (Caller, LighthouseError, Gone, Instance, Invalid, NotFound, Refused, Response, Stream,  # noqa: E402
                         ToolResult, definition)
from lighthouse_app.app import ANSWERED, REGISTERED, UNBOUND  # noqa: E402
from lighthouse_app.parts import SDK_NAMES  # noqa: E402
from lighthouse_interface.protocol import VERSION, encode, read_message  # noqa: E402
from lighthouse_app.testing import FakeLighthouse  # noqa: E402

TOML = """
name = "jot"
label = "Jot"
version = "1"
instances = "per-folder"

[backend]
command = ["python", "-m", "jot"]

[panel]
entry = "panel/index.html"

[[tools]]
name = "add"
description = "Add a jot."
input_schema = { type = "object", properties = { text = { type = "string" } }, required = ["text"] }

[[events]]
name = "jot.added"
properties = ["by"]

[[schedules]]
name = "tidy"
every = "1h"

[capabilities]
notify = true
"""


def app_folder(toml: str = TOML) -> str:
    folder = tempfile.mkdtemp()
    os.makedirs(os.path.join(folder, "panel"))
    with open(os.path.join(folder, "panel", "index.html"), "w") as fh:
        fh.write("<!doctype html>")
    with open(os.path.join(folder, "app.toml"), "w") as fh:
        fh.write(toml)
    return folder


class Jot:
    """A small app using every kind of handler: `setup(lighthouse)` registers them, keeping what it was told."""

    def __init__(self):
        self.seen = []
        self.links = []

    def setup(self, lighthouse):
        lighthouse.instances.on_open(lambda here, args: {"title": args.get("title", "Jot"), "data": {"n": 0}})
        lighthouse.instances.on_close(lambda here: self.seen.append(("close", here.instance.id)))
        lighthouse.instances.on_sleep(lambda here: self.seen.append(("sleep", here.instance.id)))
        lighthouse.instances.on_folded(lambda here, was, title: self.seen.append(("folded", was, title)))
        lighthouse.tools.handle("add", self.add)
        lighthouse.agents.on_attached(lambda here, channel: here.panels.tell({"hello": channel}))
        lighthouse.agents.on_detached(lambda here, channel: self.seen.append(("detached", channel)))
        lighthouse.edits.guard(lambda here, path, caller: "use jot_add" if path.endswith(".jot") else None)
        lighthouse.schedules.on("tidy", lambda due: 30.0 if due < 100 else None)
        lighthouse.requests.handle(self.request)
        lighthouse.native.on_link(self.link)
        lighthouse.takes_over(lambda instance: 5)

    def add(self, here, args, caller):
        if args.get("text") == "refuse":
            raise Refused("not that one")
        if args.get("text") == "bug":
            raise ValueError("a bug")
        here.events.insert([{"type": "jot.added", "payload": {"text": args["text"]},
                             "properties": {"by": caller.channel or "user"}}])
        return {"kept": args["text"], "jots": len(here.events.read(["jot.added"]))}

    def request(self, here, req):
        if req.path == "echo":
            return Response(201, req.body[::-1], {"X-Seen": req.method})
        if req.path == "ticks":
            return Response.events([("tick", 1), {"event": "tock", "data": [2]}])
        if req.path == "frames":
            return Response.chunks([b"\x00\x01", b"\x02"], "image/x-frames")
        if req.path == "notice":
            return {"id": here.notices.send("Look", "here")}
        if req.path == "quiet":                                    # only listed: popped up nowhere
            return {"id": here.notices.send("Listed", show=[])}
        if req.path == "secret":
            return here.agents.transcript("c1")                    # not asked for: refused
        if req.path == "file":                                     # a file the platform serves, from disk
            return Response.file_at(req.query["path"], download=bool(req.query.get("dl")), root=req.query.get("root"))
        return None

    def link(self, link):
        def take(text):
            if text is None:
                self.links.append("ended")
            else:
                link.send(text.upper())
        return take


class ObjectTest(unittest.TestCase):
    def setUp(self):
        self.folder = app_folder()
        self.jot = Jot()
        self.fake = FakeLighthouse(self.jot.setup, folder=self.folder)
        self.addCleanup(self.fake.close)
        self.inst = self.fake.open(folder=self.folder, args={"title": "Mine"})

    def test_every_handler_of_the_backend_s_is_one_an_app_registers(self):
        backend = {h.name for h in definition.HANDLERS.values() if h.where in (definition.BACKEND, definition.BOTH)}
        self.assertEqual(set(REGISTERED.values()) | set(ANSWERED), backend)  # (ANSWERED: the library's own)
        self.assertFalse(set(REGISTERED.values()) & set(ANSWERED))

    def test_the_object_follows_the_definition_one_call_per_name(self):
        here = self.fake.lighthouse.at(self.inst)
        for call in definition.CALLS.values():
            part, what = call.name.split(".", 1)
            if call.where == definition.PANEL:
                self.assertFalse(hasattr(getattr(here, part, None), what), call.name)   # the panel's alone
                continue
            fn = getattr(getattr(here, part), what)
            self.assertEqual(list(inspect.signature(fn).parameters),
                             [SDK_NAMES.get(p.rstrip("?"), p.rstrip("?")) for p in call.params], call.name)
            self.assertTrue(fn.__doc__, call.name)                # its doc, the definition's
        for name in UNBOUND:                                      # the app's own, unbound
            part, what = name.split(".")
            self.assertTrue(callable(getattr(getattr(self.fake.lighthouse, part), what)))
        with self.assertRaises(Invalid) as ctx:                   # one instance's: at(instance) first
            self.fake.lighthouse.events.insert([])
        self.assertIn("lighthouse.at(instance)", str(ctx.exception))

    def test_open_sets_its_title_and_data_and_at_binds_the_calls(self):
        self.assertEqual((self.inst.title, self.inst.data), ("Mine", {"n": 0}))
        self.assertEqual(self.fake.lighthouse.instances.list()[0]["id"], self.inst.id)
        self.assertEqual(self.fake.lighthouse.at(self.inst.id).instance.id, self.inst.id)   # by its id too
        here = self.fake.lighthouse.at(self.inst)
        here.panels.tell({"x": 1})
        self.assertEqual(self.fake.calls[-1], ("panels.tell", {"message": {"x": 1}, "instance": self.inst.id}))
        self.assertTrue(os.path.isdir(self.fake.lighthouse.data.folder()))
        with self.assertRaises(TypeError):                        # its parameters, as definition says
            here.agents.send("c1")
        with self.assertRaises(NotFound):
            self.fake.lighthouse.at("0000000000000000")

    def test_agents_list_says_which_are_its_own(self):
        """(1.18) agents.list's `own`, as the platform says it: an agent attached with own=True (as its [[agents]] are
        made) or one agents.start started attached is the instance's own; one attached plainly is not, nor, detached
        and attached again plainly, one that was."""
        folder = app_folder(TOML.replace("notify = true", "notify = true\nmessage_agents = true"))
        fake = FakeLighthouse(Jot().setup, folder=folder)
        self.addCleanup(fake.close)
        inst = fake.open(folder=folder)
        fake.attach(inst, "c1")
        fake.attach(inst, "c2", own=True)
        here = fake.lighthouse.at(inst)
        started = here.agents.start("go")
        own = lambda: {r["channel"]: r["own"] for r in here.agents.list()}  # noqa: E731
        self.assertEqual(own(), {"c1": False, "c2": True, started: True})
        fake.detach(inst, "c2")
        fake.attach(inst, "c2")
        self.assertEqual(own(), {"c1": False, "c2": False, started: True})
        self.assertTrue(all(r["agent"] == r["channel"] for r in here.agents.list()))  # (1.25: both ways)

    def jobs(self):
        """A Jot that may message its agents, open on the fake, and its bound object."""
        folder = app_folder(TOML.replace("notify = true", "notify = true\nmessage_agents = true"))
        fake = FakeLighthouse(Jot().setup, folder=folder)
        self.addCleanup(fake.close)
        inst = fake.open(folder=folder)
        return fake, inst, fake.lighthouse.at(inst)

    def test_agents_close_closes_its_own_alone(self):
        """(1.19) agents.close: one the app started (its own) closed, its state closed; one attached plainly, or none,
        refused -- as the platform refuses them."""
        fake, inst, here = self.jobs()
        fake.attach(inst, "c1")
        mine = here.agents.start("go")
        self.assertEqual(here.agents.state(mine)["status"], "starting")          # at work till its message lands
        self.assertIsNone(here.agents.close(mine))
        self.assertEqual(fake.platform.agents_closed, [mine])
        self.assertEqual(here.agents.state(mine)["status"], "closed")
        for other in ("c1", "c9"):
            with self.assertRaises(Refused):
                here.agents.close(other)
        self.assertEqual(fake.platform.agents_closed, [mine])

    def run_job(self, fake, here, **kwargs):
        """here.agents.job run in a thread of its own, as an app runs one -> (the thread, what it ended as, its
        agent's channel once started)."""
        import threading
        got, n = {}, len(fake.platform.started)
        t = threading.Thread(target=lambda: got.update(here.agents.job("sort these", **kwargs)), daemon=True)
        t.start()
        end = time.time() + 5
        while len(fake.platform.started) == n and time.time() < end:
            time.sleep(0.01)
        self.assertGreater(len(fake.platform.started), n, "the job's agent started")
        return t, got, fake.platform.started[-1]["channel"]

    def test_agents_job_starts_waits_for_its_turn_and_closes_it(self):
        """(1.19) here.agents.job: started as the instance's own with its options, waited for through its turn and
        its background tasks, done once idle, then closed."""
        from unittest import mock
        from lighthouse_app import parts
        fake, inst, here = self.jobs()
        with mock.patch.object(parts, "JOB_EVERY", 0.02):
            t, got, channel = self.run_job(fake, here, name="Sorting", model="haiku")
            self.assertEqual({k: v for k, v in fake.platform.started[-1].items() if k != "channel"},
                             {"text": "sort these", "name": "Sorting", "model": "haiku"})
            for status in ("running", "background", "asking"):
                fake.platform.set_state(channel, status=status, turn_over=status != "running")
                time.sleep(0.1)
                self.assertTrue(t.is_alive(), status)                         # goes on through each
            fake.platform.set_state(channel, status="idle", turn_over=True)
            t.join(5)
        self.assertEqual(got, {"agent": channel, "channel": channel, "ended": "done", "status": "idle"})
        self.assertEqual(fake.platform.agents_closed, [channel])

    def test_agents_job_timeout_failed_and_gone(self):
        """(1.19) At work past its timeout: closed all the same, "timeout". Could not start, or never heard from
        (agents.state not knowing it till JOB_SETTLE): closed, "failed". Closed meanwhile (by the user): "gone", not
        closed again."""
        from unittest import mock
        from lighthouse_app import parts
        fake, inst, here = self.jobs()
        with mock.patch.object(parts, "JOB_EVERY", 0.02), mock.patch.object(parts, "JOB_SETTLE", 0.3):
            got = here.agents.job("sort these", timeout=0.2)                  # (it stays "starting")
            self.assertEqual(got["ended"], "timeout")
            self.assertEqual(fake.platform.agents_closed, [got["channel"]])
            for status, ended, closed_again in (("failed", "failed", True), ("closed", "gone", False)):
                t, got, channel = self.run_job(fake, here)
                fake.platform.set_state(channel, status=status, turn_over=True)
                t.join(5)
                self.assertEqual(got["ended"], ended, status)
                self.assertEqual(channel in fake.platform.agents_closed, closed_again, status)

            def unknown(inst, args, _):
                raise NotFound(f"no agent {args['channel']}")
            with mock.patch.object(fake.platform, "_agents_state", unknown):
                t, got, channel = self.run_job(fake, here)
                time.sleep(0.15)
                self.assertTrue(t.is_alive(), "not known yet: it waits")
                t.join(5)
            self.assertEqual(got, {"agent": channel, "channel": channel, "ended": "failed", "status": ""})
            self.assertIn(channel, fake.platform.agents_closed)

    def test_a_tool_answers_and_what_it_did_is_recorded(self):
        self.fake.attach(self.inst, "c1")
        self.assertEqual(self.fake.told, [(self.inst.id, {"hello": "c1"})])
        got = self.fake.tool(self.inst, "add", {"text": "milk"}, caller="c1")
        self.assertEqual(json.loads(got["content"][0]["text"]), {"kept": "milk", "jots": 1})
        self.assertFalse(got["isError"])
        self.assertEqual(self.fake.events("jot.added"), [{"text": "milk"}])
        self.assertEqual(self.fake.rows[0]["properties"], {"by": "c1", "app": "jot", "instance": self.inst.id})
        self.fake.detach(self.inst, "c1")
        self.assertIn(("detached", "c1"), self.jot.seen)

    def test_errors_keep_their_kind(self):
        with self.assertRaises(Refused) as ctx:
            self.fake.tool(self.inst, "add", {"text": "refuse"})
        self.assertEqual(str(ctx.exception), "not that one")
        with self.assertRaises(LighthouseError) as ctx:
            self.fake.tool(self.inst, "add", {"text": "bug"})
        self.assertEqual(ctx.exception.kind, "error")
        self.assertIn("ValueError: a bug", str(ctx.exception))
        with self.assertRaises(NotFound):
            self.fake.tool(self.inst, "nosuch")
        with self.assertRaises(NotFound):
            self.fake.platform.ask("nosuch_handler", {})

    def test_a_call_refused_by_its_capabilities_is_raised_in_the_app(self):
        with self.assertRaises(Refused) as ctx:                   # raised in its handler: its request refused too
            self.fake.request(self.inst, "GET", "secret")
        self.assertIn("not an agent attached", str(ctx.exception))
        self.assertEqual([c for c, _ in self.fake.refused], ["agents.transcript"])

    def test_requests_bodies_raw_and_streams_as_they_come(self):
        r = self.fake.request(self.inst, "POST", "echo", body=b"\x00abc\xff")
        self.assertEqual((r.status, r.body, r.headers), (201, b"\xffcba\x00", {"X-Seen": "POST"}))
        r = self.fake.request(self.inst, "GET", "ticks")
        self.assertEqual(list(r.stream), [("tick", 1), ("tock", [2])])
        r = self.fake.request(self.inst, "GET", "frames")
        self.assertEqual((r.headers["Content-Type"], list(r.stream)), ("image/x-frames", [b"\x00\x01", b"\x02"]))
        self.assertEqual(self.fake.request(None, "GET", "none").status, 404)
        got = json.loads(self.fake.request(self.inst, "GET", "notice").body)
        self.assertEqual(self.fake.notices[0]["id"], got["id"])
        self.assertEqual((self.fake.notices[0]["title"], self.fake.notices[0]["show"]), ("Look", ["ag"]))
        self.fake.request(self.inst, "GET", "quiet")
        self.assertEqual(self.fake.notices[1]["show"], [])              # as the platform keeps it: none

    def test_a_file_answered_is_named_and_served_only_from_the_folders_the_app_may_serve(self):
        data = self.fake.lighthouse.data.folder()
        for where in (data, self.folder):                         # its data folder; the instance's (and its own)
            path = os.path.join(where, "kept.pdf")
            with open(path, "wb") as fh:
                fh.write(b"%PDF-1.4")
            r = self.fake.request(self.inst, "GET", "file", {"path": path, "dl": "1"})
            self.assertEqual((r.status, r.body), (200, b""))      # no bytes through the app's stdout
            self.assertEqual(r.file["path"], os.path.realpath(path))
            self.assertEqual((r.file["download"], r.file["type"], r.file["name"]), (True, "", ""))
        elsewhere = tempfile.mkdtemp()
        outside = os.path.join(elsewhere, "secret.txt")
        with open(outside, "w") as fh:
            fh.write("no")
        os.symlink(outside, os.path.join(data, "link.txt"))       # a link out of its folder: where it leads counts
        for path in (outside, os.path.join(data, "link.txt"), os.path.join(data, "..", "..", "etc"), "relative.txt"):
            with self.assertRaises(Refused, msg=path):
                self.fake.request(self.inst, "GET", "file", {"path": path})
        with self.assertRaises(NotFound):
            self.fake.request(self.inst, "GET", "file", {"path": os.path.join(data, "none.pdf")})
        with self.assertRaises(Refused) as ctx:                   # under a root of the shared files: docs, asked for
            self.fake.request(self.inst, "GET", "file", {"path": outside, "root": elsewhere})
        self.assertIn("capabilities.docs", str(ctx.exception))
        with FakeLighthouse(Jot().setup, folder=app_folder(TOML + "docs = true\n")) as fake:
            inst = fake.open(folder=self.folder)
            r = fake.request(inst, "GET", "file", {"path": outside, "root": elsewhere})
            self.assertEqual(r.file["path"], os.path.realpath(outside))

    def test_the_other_handlers(self):
        self.assertEqual(self.fake.guard(self.inst, "/a/b.jot", "c1"), "use jot_add")
        self.assertIsNone(self.fake.guard(self.inst, "/a/b.py"))
        self.assertEqual(self.fake.scheduled("tidy", 50), 30.0)
        self.assertIsNone(self.fake.scheduled("tidy", 500))
        self.assertIsNone(self.fake.scheduled("other"))            # none registered: done
        self.assertEqual(self.fake.takes_over(self.inst), 5)
        self.fake.sleep(self.inst)
        self.fake.folded(self.inst, "old", "Old group")
        self.fake.close(self.inst)
        self.assertEqual(self.jot.seen, [("sleep", self.inst.id), ("folded", "old", "Old group"),
                                              ("close", self.inst.id)])

    def test_the_desktop_link_both_ways(self):
        link = self.fake.native()
        self.assertIsInstance(link, Stream)
        link.send('{"method": "a"}')
        self.assertEqual(link.get(10), '{"METHOD": "A"}')
        link.close()
        end = time.time() + 10
        while "ended" not in self.jot.links and time.time() < end:
            time.sleep(0.01)
        self.assertEqual(self.jot.links, ["ended"])

    def test_a_streamed_call_and_has(self):
        here = self.fake.lighthouse.at(self.inst)
        with here.events.subscribe(["jot.added"]) as sub:
            self.fake.tool(self.inst, "add", {"text": "a"})
            self.fake.tool(self.inst, "add", {"text": "b"})
            self.assertEqual([sub.get(10)["payload"]["text"] for _ in range(2)], ["a", "b"])
        self.fake.attach(self.inst, "c2")
        with here.agents.states() as states:
            self.assertEqual(states.get(10), {"channel": "c2", "agent": "c2", "state": self.fake.platform._state("c2")})
            self.fake.set_state("c2", status="running")
            self.assertEqual(states.get(10)["state"]["status"], "running")
        self.assertTrue(self.fake.lighthouse.has("agents.interrupt"))
        self.assertFalse(self.fake.lighthouse.has("ui.show"))         # the panel's: never served the backend
        self.assertEqual(self.fake.lighthouse.protocol, VERSION)


class FakeTest(unittest.TestCase):
    def test_what_the_fake_says_it_serves(self):
        with FakeLighthouse(Jot().setup, folder=app_folder(), calls=["agents.send"]) as fake:
            self.assertTrue(fake.lighthouse.has("agents.send"))
            self.assertFalse(fake.lighthouse.has("agents.interrupt"))

    def test_with_no_manifest_every_call_is_allowed(self):
        with FakeLighthouse(Jot().setup) as fake:
            inst = fake.open()
            self.assertEqual(fake.request(inst, "GET", "secret").status, 200)

    def test_an_app_whose_setup_fails(self):
        def broken(lighthouse):
            raise RuntimeError("no setup")
        with self.assertRaises(RuntimeError):
            FakeLighthouse(broken)

    def test_tool_results_from_what_a_handler_returns(self):
        self.assertEqual(ToolResult.of("hi").to_dict(), {"content": [{"type": "text", "text": "hi"}], "isError": False})
        self.assertEqual(ToolResult.of(None).content[0]["text"], "done")
        self.assertEqual(ToolResult.of({"content": [], "isError": True}).is_error, True)
        self.assertEqual(json.loads(ToolResult.of([1, 2]).content[0]["text"]), [1, 2])
        self.assertEqual(Response.of("x").headers["Content-Type"], "text/plain; charset=utf-8")
        self.assertEqual(Response.of(b"\x00").body, b"\x00")
        self.assertEqual(Response.of(None).status, 404)
        self.assertEqual(Instance.from_dict({"id": "a"}).gatherer, "")
        self.assertEqual(Caller.from_dict(None), Caller())

    def test_a_caller_names_its_agent_both_ways(self):
        """(1.25) The platform hands a caller its agent as `agent` and `channel`; one with either alone is read alike
        (a platform before 1.25 says `channel` alone), and it says both again as it is handed back (edits.check)."""
        for said in ({"agent": "c1", "channel": "c1"}, {"agent": "c1"}, {"channel": "c1"}):
            c = Caller.from_dict({**said, "gatherer": "g"})
            self.assertEqual((c.agent, c.channel), ("c1", "c1"), said)
            self.assertEqual(c.to_dict(), {"channel": "c1", "agent": "c1", "gatherer": "g", "harness": None,
                                           "folder": None}, said)
        self.assertEqual(Caller().to_dict()["agent"], None)            # (the user's, from a panel)


class CancelledTest(unittest.TestCase):
    """(2026-12-10) A tool call the platform cancels -- its agent's harness stopped waiting for it -- seen by the app's
    handler as `caller.cancelled` set (the protocol's {"cancel": id} of a plain call), so a handler that waits ends at
    once; a call not cancelled as before; a cancel after the answer nothing. FakeLighthouse's `tool(cancelled=...)`."""

    def setUp(self):
        self.seen = []

        def setup(lighthouse):
            def wait(here, args, caller):
                self.seen.append(caller.cancelled)
                stopped = caller.cancelled.wait(float(args.get("seconds", 5)))
                return "stopped: cancelled" if stopped else "waited"
            lighthouse.tools.handle("wait", wait)

        self.fake = FakeLighthouse(setup)
        self.addCleanup(self.fake.close)
        self.inst = self.fake.open()

    def test_a_cancelled_call_stops_its_handler_at_once(self):
        import threading
        cancel = threading.Event()
        threading.Timer(0.2, cancel.set).start()
        began = time.monotonic()
        with self.assertRaises(LighthouseError) as got:
            self.fake.tool(self.inst, "wait", {"seconds": 10}, "c1", cancelled=cancel)
        self.assertEqual(got.exception.kind, "cancelled")
        self.assertLess(time.monotonic() - began, 3)
        for _ in range(100):                                   # (the handler's own end, told the cancel)
            if self.seen and self.seen[0].is_set():
                break
            time.sleep(0.02)
        self.assertTrue(self.seen[0].is_set())

    def test_a_call_not_cancelled_is_as_before_and_a_late_cancel_is_nothing(self):
        import threading
        cancel = threading.Event()
        got = self.fake.tool(self.inst, "wait", {"seconds": 0.1}, "c1", cancelled=cancel)
        self.assertEqual(got["content"][0]["text"], "waited")
        self.assertFalse(self.seen[0].is_set())
        cancel.set()                                           # after its answer: nothing sent, nothing raised
        self.assertEqual(self.fake.tool(self.inst, "wait", {"seconds": 0.1}, "c1")["content"][0]["text"], "waited")
        self.assertFalse(self.seen[1].is_set())                # (each call its own)

    def test_the_caller_keeps_its_event_out_of_what_it_says(self):
        import threading
        c = Caller(channel="c1", cancelled=threading.Event())
        self.assertNotIn("cancelled", c.to_dict())
        self.assertEqual(c, Caller(channel="c1"))              # (not compared)
        self.assertEqual(Caller.from_dict(c.to_dict()).cancelled, None)


class ReattachTest(unittest.TestCase):
    """The platform attaching the app again mid-session (the protocol's reattach hello, DESIGN.md step 23, 6): the
    app's calls waiting fail (Gone), its streams end, and its handlers, followers and state go on -- the process the
    same."""

    def setUp(self):
        self.folder = app_folder()
        self.jot = Jot()
        self.fake = FakeLighthouse(self.jot.setup, folder=self.folder)
        self.addCleanup(self.fake.close)
        self.inst = self.fake.open(folder=self.folder, args={"title": "Mine"})

    def test_its_first_hello_says_it_takes_one_and_its_hello_again_is_the_same(self):
        first = self.fake.platform.conn.peer
        self.assertIs(first["reattach"], True)
        again = self.fake.reattach(calls=["agents.send", "events.read", "events.insert", "instances.list"])
        self.assertEqual(again, first)
        self.assertTrue(self.fake.lighthouse.has("agents.send"))     # what the new hello says it serves, kept
        self.assertFalse(self.fake.lighthouse.has("agents.interrupt"))

    def test_its_hello_again_comes_once_it_has_taken_the_new_one_in(self):
        """However late the app takes the platform's new hello in, its hello again waits for it: the platform, given
        that hello, may ask at once, and what the app's handlers find is the new hello's (its calls). Before, the
        hello again went first, and on a busy machine this test's first found the hello before's calls."""
        import unittest.mock
        from lighthouse_app import app as app_module
        real = app_module.Session.reattached

        def late(session, peer):
            time.sleep(0.3)
            real(session, peer)
        with unittest.mock.patch.object(app_module.Session, "reattached", late):   # (bound as the app connects)
            fake = FakeLighthouse(Jot().setup, folder=self.folder)
            self.addCleanup(fake.close)
            fake.open(folder=self.folder)
            fake.reattach(calls=["agents.send", "events.read", "events.insert", "instances.list"])
            self.assertFalse(fake.lighthouse.has("agents.interrupt"))
            self.assertTrue(fake.lighthouse.has("agents.send"))

    def test_a_call_waiting_fails_and_its_handlers_answer_on(self):
        import threading
        hold, asked = threading.Event(), threading.Event()
        real = self.fake.platform._events_read

        def slow(inst, args, incoming):                            # the platform slow to answer events.read
            asked.set()
            hold.wait(10)
            return real(inst, args, incoming)
        self.fake.platform._events_read = slow
        here = self.fake.lighthouse.at(self.inst)
        got = {}
        t = threading.Thread(target=lambda: got.update(r=self._catch(lambda: here.events.read(["jot.added"]))))
        t.start()
        self.assertTrue(asked.wait(10))
        self.fake.reattach()
        t.join(10)
        hold.set()
        self.assertIsInstance(got["r"], Gone)                     # mid-call: gone
        self.fake.platform._events_read = real
        got = self.fake.tool(self.inst, "add", {"text": "milk"}, caller="c1")    # its handlers: kept, answering
        self.assertEqual(json.loads(got["content"][0]["text"]), {"kept": "milk", "jots": 1})
        self.assertEqual(self.fake.guard(self.inst, "/a/b.jot"), "use jot_add")

    def test_its_streams_end_and_a_follower_follows_on(self):
        here = self.fake.lighthouse.at(self.inst)
        seen = []
        here.events.on(["jot.added"], lambda h, e: seen.append(e["payload"]["text"]))
        sub = here.events.subscribe(["jot.added"])
        self.fake.tool(self.inst, "add", {"text": "a"})
        self.assertEqual(sub.get(10)["payload"]["text"], "a")
        self.assertTrue(self._until(lambda: seen == ["a"]))
        link = self.fake.native()                                  # a stream the app answers, both ways
        link.send("x")
        self.assertEqual(link.get(10), "X")
        self.fake.reattach()
        with self.assertRaises(Gone):                              # the one it was answered with: ended so
            while sub.get(10) is not Stream.END:
                pass
        self.assertTrue(self._until(lambda: "ended" in self.jot.links))   # the one it answered: ended
        self.fake.tool(self.inst, "add", {"text": "b"})            # the follower subscribed again, from where it was
        self.assertTrue(self._until(lambda: seen == ["a", "b"]))

    @staticmethod
    def _catch(fn):
        try:
            return fn()
        except LighthouseError as exc:
            return exc

    @staticmethod
    def _until(fn, wait=60.0):          # (as soon as it is: 60 s at most, for a loaded machine's)
        end = time.time() + wait
        while not fn() and time.time() < end:
            time.sleep(0.02)
        return fn()


class ProgramTest(unittest.TestCase):
    """An app's program (`connect()`, `lighthouse.run()`, run as the platform runs it): its stdout the protocol's alone,
    whatever it prints; another major refused and said; a test harness's clock held from before its module is
    imported."""

    def program(self, name: str, source: str, **env: str) -> subprocess.Popen:
        """`source` as module `name` in a folder of its own, run there as the platform runs an app's process."""
        folder = tempfile.mkdtemp()
        with open(os.path.join(folder, f"{name}.py"), "w") as fh:
            fh.write(textwrap.dedent(source))
        env = {**os.environ, "PYTHONPATH": os.path.join(ROOT, "lighthouse", "sdk"),
               "LIGHTHOUSE_APP": name, **env}
        return subprocess.Popen([sys.executable, "-m", name], cwd=folder, env=env, stdin=subprocess.PIPE,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE)

    def test_a_stray_print_lands_in_the_log_not_in_the_protocol(self):
        proc = self.program("noisy", """
            import os, sys
            from lighthouse_app import connect

            print("before connect: buffered")


            def setup(lighthouse):
                print("a print in setup")

                @lighthouse.tools.handle("say")
                def say(here, args, caller):
                    print("a print in a tool")
                    sys.stdout.write("and a write\\n")
                    os.system("echo a child process prints too")
                    os.write(1, b"even fd 1 itself\\n")
                    return "said"


            if __name__ == "__main__":
                lighthouse = connect()
                setup(lighthouse)
                lighthouse.run()
        """)
        try:
            hello = read_message(proc.stdout)
            self.assertEqual((hello["hello"]["app"], hello["hello"]["protocol"]), ("noisy", VERSION))
            proc.stdin.write(encode({"hello": {"protocol": "1.0", "calls": []}}))
            proc.stdin.write(encode({"id": 2, "call": "tool", "args": {"instance": {"id": "i1"}, "tool": "say",
                                                                         "args": {}, "caller": {}}}))
            proc.stdin.flush()
            self.assertEqual(read_message(proc.stdout), {"reply": 2, "value": {"content": [
                {"type": "text", "text": "said"}], "isError": False}})
            proc.stdin.close()
            self.assertEqual(proc.wait(20), 0)
            self.assertEqual(proc.stdout.read(), b"")                 # nothing else on the protocol
            log = proc.stderr.read().decode()
        finally:
            if proc.poll() is None:
                proc.kill()
            proc.stdout.close()
            proc.stderr.close()
        for said in ("before connect: buffered", "a print in setup", "a print in a tool", "and a write",
                     "a child process prints too", "even fd 1 itself"):
            self.assertIn(said, log)

    def test_another_major_is_refused_and_said(self):
        proc = self.program("a", """
            from lighthouse_app import connect

            connect().run()
        """)
        read_message(proc.stdout)
        proc.stdin.write(encode({"hello": {"protocol": "2.3", "calls": []}}))
        proc.stdin.flush()
        out, err = proc.communicate(timeout=20)
        self.assertEqual(proc.returncode, 3)
        self.assertIn("2.3", err.decode())
        self.assertIn(VERSION, err.decode())

    def test_a_test_harness_s_clock_is_held_from_before_the_app_s_module_is_imported(self):
        proc = self.program("clock", """
            import time

            from lighthouse_app import connect


            def setup(lighthouse, now=time.time):           # a default taken as the module is imported
                lighthouse.tools.handle("now", lambda here, args, caller: [now(), time.time()])


            if __name__ == "__main__":
                lighthouse = connect()
                setup(lighthouse)
                lighthouse.run()
        """, LIGHTHOUSE_CLOCK_BEHIND="86400.5")
        try:
            read_message(proc.stdout)
            proc.stdin.write(encode({"hello": {"protocol": "1.0", "calls": []}}))
            proc.stdin.write(encode({"id": 2, "call": "tool", "args": {"instance": {"id": "i1"}, "tool": "now",
                                                                         "args": {}, "caller": {}}}))
            proc.stdin.flush()
            got = json.loads(read_message(proc.stdout)["value"]["content"][0]["text"])
            proc.stdin.close()
            proc.wait(20)
        finally:
            if proc.poll() is None:
                proc.kill()
            proc.stdout.close()
            proc.stderr.close()
        for t in got:                                                      # a day and a half-second behind
            self.assertAlmostEqual(time.time() - t, 86400.5, delta=30)


if __name__ == "__main__":
    unittest.main()
