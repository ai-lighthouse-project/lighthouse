"""What lighthouse_app 1.2 adds for an app's author, against the fake Lighthouse: one import surface; routes per path
(requests.get/post/route) with refusals answered by kind; a stream of frames (Response.stream); events.on, a handler
for each event as it comes, subscribing again after its stream ends; agents.tell; the app's settings and their
change; its panels opening and closing, and the panel a request or a tool call came from; data.home; Busy; and the
capability `context` that putting text in agents' context needs."""

import json
import os
import sys
import tempfile
import time
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import _suite_home  # noqa: E402,F401 - the suite's home, never the user's, before anything reads one
import lighthouse  # noqa: E402,F401 - this checkout's lighthouse_app first (lighthouse/sdk)
import lighthouse_app  # noqa: E402
from lighthouse_app import (Busy, Caller, LighthouseError, Invalid, NotFound, Refused, Response, frames,  # noqa: E402
                         protocol)
from lighthouse_interface.errors import error  # noqa: E402
from lighthouse_app.testing import FakeLighthouse  # noqa: E402

TOML = """
name = "pad"
label = "Pad"
version = "1"
instances = "many"

[backend]
command = ["python", "-m", "pad"]

[panel]
entry = "panel/index.html"

[[tools]]
name = "who"
description = "Who called."
input_schema = { type = "object", properties = {} }

[[events]]
name = "pad.added"

[[settings]]
name = "color"
label = "Colour"
type = "choice"
choices = ["red", "blue"]

[[settings]]
name = "loud"
type = "boolean"
default = true

[[settings]]
name = "where"
type = "path"
description = "Where it keeps its pads."

[capabilities]
context = true
"""


def folder(toml: str = TOML) -> str:
    where = tempfile.mkdtemp()
    os.makedirs(os.path.join(where, "panel"))
    with open(os.path.join(where, "panel", "index.html"), "w") as fh:
        fh.write("<!doctype html>")
    with open(os.path.join(where, "app.toml"), "w") as fh:
        fh.write(toml)
    return where


def until(test, timeout: float = 60.0):     # (as soon as it is: 60 s at most, for a loaded machine's)
    end = time.time() + timeout
    while time.time() < end:
        got = test()
        if got:
            return got
        time.sleep(0.02)
    raise AssertionError("not within the time")


class Pad:
    """An app's setup, keeping what it was told: `FakeLighthouse(pad.setup)`."""

    def setup(self, lighthouse):
        self.seen, self.each, self.panels, self.settings = [], [], [], []
        lighthouse.requests.get("notes/<n>", lambda here, query, n: {"n": n, "query": query})
        lighthouse.requests.post("notes", self.add)
        lighthouse.requests.post("upload/<name>", lambda here, body, name: {"name": name, "size": len(body),
                                                                         "head": body[:4].decode("latin-1")}, raw=True)
        lighthouse.requests.get("files/<path...>", lambda here, query, path: {"path": path})
        lighthouse.requests.route("DELETE", "notes/<n>", lambda here, body, n: {"gone": n, "body": body})
        lighthouse.requests.get("refuse/<kind>", self.refuse)
        lighthouse.requests.get("bug", lambda here, query: 1 / 0)
        lighthouse.requests.get("file", lambda here, query: Response.text("plain", 202))
        lighthouse.requests.get("panel", lambda here, query, request: {"panel": request.panel, "path": request.path})
        lighthouse.requests.get("frames", lambda here, query: Response.stream(self.frames(int(query.get("n", 2)))))
        lighthouse.requests.handle(lambda here, req: {"fallback": req.path, "method": req.method})
        lighthouse.tools.handle("who", lambda here, args, caller: {"channel": caller.channel, "agent": caller.agent,
                                                                "panel": caller.panel})
        lighthouse.panels.on_open(lambda here, panel: self.panels.append(("open", here.instance.id, panel)))
        lighthouse.panels.on_close(lambda here, panel: self.panels.append(("close", here.instance.id, panel)))
        lighthouse.settings.on_change(self.settings.append)
        lighthouse.events.on(["pad.added"], lambda here, e: self.each.append((here.instance.id, e["payload"]["text"])))

    def add(self, here, body):
        here.events.insert([{"type": "pad.added", "payload": {"text": body["text"]}}])
        return {"kept": body["text"]}

    def refuse(self, here, query, kind):
        raise error(kind, f"said {kind}")

    def frames(self, n):
        for i in range(n):
            yield {"i": i}, bytes([i]) * 3
        yield {"end": True}


class ImportTest(unittest.TestCase):
    def test_everything_an_app_uses_is_lighthouse_app_s(self):
        for name in ("connect", "Response", "Request", "Caller", "Here", "Instance", "ToolResult", "Stream",
                     "LighthouseError", "Refused", "NotFound", "Gone", "Invalid", "Busy", "context_stream",
                     "environment_update", "Follower"):
            self.assertTrue(hasattr(lighthouse_app, name), name)
            self.assertIn(name, lighthouse_app.__all__)

    def test_busy_is_a_refusal_of_its_own_kind(self):
        got = error("busy", "its terminal is busy")
        self.assertIsInstance(got, Busy)
        self.assertIsInstance(got, Refused)                         # an app catching Refused still takes it
        self.assertEqual(got.kind, "busy")
        self.assertIs(type(error("refused", "no")), Refused)


class RoutesTest(unittest.TestCase):
    def setUp(self):
        self.pad = Pad()
        self.fake = FakeLighthouse(self.pad.setup, folder=folder())
        self.addCleanup(self.fake.close)
        self.inst = self.fake.open()

    def test_a_route_s_values_and_its_data(self):
        self.assertEqual(self.fake.json(self.inst, "GET", "notes/7", query={"q": "x"}),
                         (200, {"n": "7", "query": {"q": "x"}}))       # the host's own (_here) left out
        self.assertEqual(self.fake.json(self.inst, "POST", "notes", {"text": "milk"}), (200, {"kept": "milk"}))
        self.assertEqual(self.fake.json(self.inst, "GET", "files/a/b%20c.txt"), (200, {"path": "a/b c.txt"}))
        self.assertEqual(self.fake.json(self.inst, "DELETE", "notes/3", {"why": 1}),
                         (200, {"gone": "3", "body": {"why": 1}}))

    def test_refusals_answered_by_kind(self):
        for kind, status in (("invalid", 400), ("refused", 403), ("not_found", 404), ("busy", 409), ("gone", 500),
                             ("odd", 500)):
            self.assertEqual(self.fake.json(self.inst, "GET", f"refuse/{kind}"),
                             (status, {"error": kind, "message": f"said {kind}"}), kind)
        status, got = self.fake.json(self.inst, "GET", "bug")
        self.assertEqual((status, got["error"]), (500, "error"))
        self.assertIn("ZeroDivisionError", got["message"])

    def test_a_body_that_is_not_json_is_refused_before_it_runs(self):
        r = self.fake.request(self.inst, "POST", "notes", body=b"{not json")
        self.assertEqual(r.status, 400)
        self.assertEqual(self.fake.events("pad.added"), [])

    def test_a_raw_route_is_given_its_body_s_bytes(self):
        picture = b"\x89PNG\r\n\x1a\n" + bytes(range(256))           # (not JSON, nor UTF-8)
        self.assertEqual(self.fake.json(self.inst, "POST", "upload/a.png", picture),
                         (200, {"name": "a.png", "size": 264, "head": "\x89PNG"}))
        self.assertEqual(self.fake.json(self.inst, "POST", "upload/empty", b""),
                         (200, {"name": "empty", "size": 0, "head": ""}))

    def test_what_no_route_takes_is_the_handler_s(self):
        self.assertEqual(self.fake.json(self.inst, "GET", "elsewhere"),
                         (200, {"fallback": "elsewhere", "method": "GET"}))
        self.assertEqual(self.fake.json(self.inst, "PUT", "notes"), (200, {"fallback": "notes", "method": "PUT"}))
        self.assertEqual(self.fake.request(self.inst, "GET", "file").body, b"plain")      # a Response, as it is

    def test_no_handler_a_route_of_another_method_is_405(self):
        def bare(lighthouse):
            lighthouse.requests.post("notes", lambda here, body: body)
        fake = FakeLighthouse(bare, folder=folder())
        self.addCleanup(fake.close)
        inst = fake.open()
        status, got = fake.json(inst, "GET", "notes")
        self.assertEqual((status, got["error"]), (405, "invalid"))
        self.assertEqual(fake.request(inst, "GET", "nowhere").status, 404)

    def test_frames_streamed_as_they_come(self):
        r = self.fake.request(self.inst, "GET", "frames", query={"n": "2"})
        self.assertTrue(r.is_frames())
        self.assertEqual(list(r.stream), [({"i": 0}, b"\x00" * 3), ({"i": 1}, b"\x01" * 3), ({"end": True}, None)])

    def test_frames_framed_and_read_back(self):
        body = b"".join(frames.encode(h, d) for h, d in [({"a": 1}, b"xyz"), ({"b": "é"}, None), ({}, b"")])
        reader, got = frames.Reader(), []
        for i in range(0, len(body), 3):                           # in pieces, as a body comes
            got += reader.feed(body[i:i + 3])
        self.assertEqual(got, [({"a": 1}, b"xyz"), ({"b": "é"}, None), ({}, b"")])
        self.assertEqual(frames.decode(body), got)
        with self.assertRaises(ValueError):
            frames.decode(body[:-1])
        with self.assertRaises(TypeError):
            frames.encode([1])


class PanelsTest(unittest.TestCase):
    def setUp(self):
        self.pad = Pad()
        self.fake = FakeLighthouse(self.pad.setup, folder=folder())
        self.addCleanup(self.fake.close)
        self.inst = self.fake.open()

    def test_a_panel_opened_and_closed_and_what_it_asked(self):
        panel = self.fake.panel_open(self.inst)
        self.assertEqual(self.pad.panels, [("open", self.inst.id, panel)])
        self.assertEqual(self.fake.lighthouse.at(self.inst).panels.count(), 1)
        self.assertEqual(self.fake.json(self.inst, "GET", "panel", panel=panel),
                         (200, {"panel": panel, "path": "panel"}))
        self.assertEqual(self.fake.json(self.inst, "GET", "panel"), (200, {"panel": None, "path": "panel"}))
        said = self.fake.text(self.inst, "who", {}, {"gatherer": "group", "panel": panel})
        self.assertIn(panel, said)
        self.assertEqual(Caller.from_dict({"channel": "c1"}).to_dict(),
                         {"channel": "c1", "agent": "c1", "gatherer": None, "harness": None,
                          "folder": None})                       # none: said nothing; (1.25) its agent both ways
        self.assertEqual(Caller.from_dict({"channel": "c1"}).agent, "c1")          # (the wire's `channel`, by its name now)
        agent_said = json.loads(self.fake.text(self.inst, "who", {}, {"channel": "c3", "gatherer": "group"}))
        self.assertEqual((agent_said["agent"], agent_said["channel"]), ("c3", "c3"))
        self.fake.panel_close(self.inst, panel)
        self.assertEqual(self.pad.panels[-1], ("close", self.inst.id, panel))
        self.assertEqual(self.fake.lighthouse.at(self.inst).panels.count(), 0)


class SettingsTest(unittest.TestCase):
    def setUp(self):
        self.pad = Pad()
        self.fake = FakeLighthouse(self.pad.setup, folder=folder())
        self.addCleanup(self.fake.close)

    def test_defaults_then_the_user_s_and_the_app_told(self):
        self.assertEqual(self.fake.lighthouse.settings.get(), {"color": "red", "loud": True, "where": ""})
        now = self.fake.set_settings(color="blue", where="~/pads")
        self.assertEqual(now, {"color": "blue", "loud": True, "where": "~/pads"})
        self.assertEqual(self.pad.settings, [now])
        self.assertEqual(self.fake.lighthouse.settings.get(), now)
        self.assertEqual(self.fake.lighthouse.at(self.fake.open()).settings.get(), now)     # bound, the same
        for bad in ({"color": "green"}, {"loud": "yes"}, {"where": 3}, {"size": 1}):
            with self.assertRaises(Invalid):
                self.fake.set_settings(**bad)

    def test_the_manifest_s_settings_checked(self):
        from lighthouse_interface.manifest import ManifestError, parse
        for bad, said in (({"name": "a", "type": "colour"}, "type"), ({"name": "a", "type": "choice"}, "choices"),
                          ({"name": "a", "choices": ["x"]}, "choices"), ({"name": "a", "type": "boolean",
                                                                          "default": "no"}, "default"),
                          ({"name": "a", "from_config": "browser"}, "from_config"), ({"name": "A"}, "name")):
            with self.assertRaises(ManifestError) as ctx:
                parse({"name": "x", "settings": [bad]})
            self.assertIn(said, str(ctx.exception))
        with self.assertRaises(ManifestError):
            parse({"name": "x", "settings": [{"name": "a"}, {"name": "a"}]})


class EventsOnTest(unittest.TestCase):
    def setUp(self):
        self.pad = Pad()
        self.fake = FakeLighthouse(self.pad.setup, folder=folder())
        self.addCleanup(self.fake.close)

    def test_each_open_instance_followed_as_it_comes(self):
        a = self.fake.open()
        here = self.fake.lighthouse.at(a)
        here.events.insert([{"type": "pad.added", "payload": {"text": "one"}}])
        until(lambda: (a.id, "one") in self.pad.each)
        b = self.fake.open()                                        # opened after: followed too
        self.fake.lighthouse.at(b).events.insert([{"type": "pad.added", "payload": {"text": "two"}}])
        until(lambda: (b.id, "two") in self.pad.each)
        self.fake.close(b)                                          # closed: no longer followed
        until(lambda: not any(f.instance.id == b.id for f in self.fake.session.followers))
        self.assertEqual(sorted(self.pad.each), sorted([(a.id, "one"), (b.id, "two")]))

    def test_one_instance_s_its_place_kept_through_a_new_subscription(self):
        inst = self.fake.open()
        self.fake.attach(inst, "c1")
        here = self.fake.lighthouse.at(inst)
        got = []
        follower = here.events.on(["pad.added", "context_stream"], lambda h, e: got.append(e["row_id"]))
        here.events.insert([{"type": "pad.added", "payload": {"text": "a"}}])
        until(lambda: len(got) == 1)
        self.fake.end_subscriptions()                               # its stream ended: subscribed again, from its place
        here.events.insert([{"type": "pad.added", "payload": {"text": "b"}}])
        until(lambda: len(got) == 2)
        time.sleep(0.3)
        self.assertEqual(got, sorted(set(got)))                     # none twice, in order
        self.assertEqual(follower.position, got[-1])
        mine = []
        only = here.events.on(["context_stream"], lambda h, e: mine.append(e["payload"]["text"]), channel="c1")
        here.agents.tell("to everyone")                             # each attached: c1
        until(lambda: mine == ["to everyone"] and len(got) == 3)    # (the first follows context_stream too)
        follower.close()
        only.close()
        here.events.insert([{"type": "pad.added", "payload": {"text": "c"}}])
        time.sleep(0.3)
        self.assertEqual(len(got), 3)                               # closed: none after

    def test_a_follower_refused_stops_and_says_why(self):
        inst = self.fake.open()
        f = self.fake.lighthouse.at(inst).events.on(["tool_call"], lambda h, e: None)   # not its to read
        until(lambda: f.closed.is_set())


class TellTest(unittest.TestCase):
    def test_tell_one_or_each_attached_agent_from_the_app_s_stream(self):
        fake = FakeLighthouse(Pad().setup, folder=folder())
        self.addCleanup(fake.close)
        inst = fake.open()
        fake.attach(inst, "c1")
        fake.attach(inst, "c2")
        here = fake.lighthouse.at(inst)
        here.agents.tell("both of you")
        here.agents.tell("you", agent="c2", source="Pad · notes", author="the user")
        rows = [(r["properties"]["channel"], r["payload"]) for r in fake.rows if r["type"] == "context_stream"]
        self.assertEqual([(c, p["text"]) for c, p in rows], [("c1", "both of you"), ("c2", "both of you"),
                                                             ("c2", "you")])
        self.assertEqual((rows[0][1]["stream"], rows[0][1]["author"]), ("Pad", "Pad"))        # its label
        self.assertEqual((rows[2][1]["stream"], rows[2][1]["author"]), ("Pad · notes", "the user"))

    def test_the_agent_by_its_name_before_too(self):
        """`agent`, or `channel` as it was named before (DESIGN.md, "Agent, not actor"): the same agent, the wire's
        `channel` either way -- tell's, a generated call's, positional or not; both, naming two agents: TypeError."""
        fake = FakeLighthouse(Pad().setup, folder=folder())
        self.addCleanup(fake.close)
        inst = fake.open()
        fake.attach(inst, "c1")
        fake.attach(inst, "c2")
        here = fake.lighthouse.at(inst)
        here.agents.tell("a", agent="c2")
        here.agents.tell("b", channel="c2")
        here.agents.tell("c", "c2")
        here.agents.tell("d", agent="c2", channel="c2")
        rows = [(r["properties"]["channel"], r["payload"]["text"]) for r in fake.rows if r["type"] == "context_stream"]
        self.assertEqual(rows, [("c2", "a"), ("c2", "b"), ("c2", "c"), ("c2", "d")])
        with self.assertRaisesRegex(TypeError, "agent and channel name different agents"):
            here.agents.tell("e", agent="c1", channel="c2")
        self.assertEqual(here.agents.state(agent="c1"), here.agents.state(channel="c1"))
        self.assertEqual(here.agents.state("c1"), here.agents.state(channel="c1"))
        self.assertEqual(here.agents.state("c1", channel="c1"), here.agents.state("c1"))   # by position, and by name
        for bad in ({"agent": "c1", "channel": "c2"}, {"channel": "c2"}):                   # (the second: "c1" by position)
            with self.assertRaisesRegex(TypeError, "state\\(\\): agent and channel name different agents"):
                here.agents.state(*(() if "agent" in bad else ("c1",)), **bad)
        # an `agent` that is no agent's id: refused before anything is sent -- never told to every attached one
        before = len(fake.rows)
        for bad in ("", 5):
            with self.assertRaisesRegex(TypeError, "agent: an agent's id"):
                here.agents.tell("f", agent=bad)
            with self.assertRaisesRegex(TypeError, "agent: an agent's id"):
                here.agents.state(agent=bad)
            with self.assertRaisesRegex(TypeError, "agent: an agent's id"):
                here.events.on(["pad.added"], lambda h, e: None, agent=bad)
        with self.assertRaisesRegex(TypeError, "agent and channel name different agents"):
            here.agents.tell("g", "c1", channel="c2")
        with self.assertRaisesRegex(TypeError, "agent and channel name different agents"):
            fake.lighthouse.events.on(["pad.added"], lambda h, e: None, agent="c1", channel="c2")
        self.assertEqual(len(fake.rows), before)
        here.agents.tell("h", None, channel="c1")                                  # by position None, then by name
        self.assertEqual(fake.rows[-1]["properties"]["channel"], "c1")

    def test_tell_at_a_time_of_its_own_and_once_by_its_id(self):
        fake = FakeLighthouse(Pad().setup, folder=folder())
        self.addCleanup(fake.close)
        inst = fake.open()
        fake.attach(inst, "c1")
        here = fake.lighthouse.at(inst)
        for _ in range(2):                                                    # a message fetched twice: told once
            here.agents.tell("it said hi", channel="c1", timestamp=1700000000.5, id="pad:7:c1")
        here.agents.tell("now")
        told = [r for r in fake.rows if r["type"] == "context_stream"]
        self.assertEqual([(r.get("id"), r["payload"]["text"]) for r in told], [("pad:7:c1", "it said hi"),
                                                                               (None, "now")])
        self.assertEqual(told[0]["payload"]["timestamp"], 1700000000.5)
        self.assertGreater(told[1]["payload"]["timestamp"], 1700000000.5)          # now, by default

    def test_it_needs_context(self):
        fake = FakeLighthouse(Pad().setup, folder=folder(TOML.replace("context = true", "")))
        self.addCleanup(fake.close)
        inst = fake.open()
        fake.attach(inst, "c1")
        here = fake.lighthouse.at(inst)
        with self.assertRaises(Refused) as ctx:
            here.agents.tell("hello")
        self.assertIn("capabilities.context", str(ctx.exception))
        here.events.insert([{"type": "pad.added", "payload": {"text": "its own"}}])        # its own types: none


class HomeTest(unittest.TestCase):
    def test_the_home_s_folder(self):
        fake = FakeLighthouse(Pad().setup, folder=folder())
        self.addCleanup(fake.close)
        fake.home = "/somewhere/.ag"
        self.assertEqual(fake.lighthouse.data.home(), "/somewhere/.ag")
        self.assertTrue(fake.lighthouse.has("data.home"))
        self.assertEqual(fake.lighthouse.label, "Pad")

    def test_given_from_the_start_for_a_setup_that_asks_at_once(self):
        asked = {}

        def setup(lighthouse):
            asked.update(home=lighthouse.data.home(), data=lighthouse.data.folder())
        data = tempfile.mkdtemp()
        self.addCleanup(os.rmdir, data)
        fake = FakeLighthouse(setup, folder=folder(), data=data, home="/somewhere/.ag")
        self.addCleanup(fake.close)
        self.assertEqual(asked, {"home": "/somewhere/.ag", "data": data})


class TypedTest(unittest.TestCase):
    def test_an_instance_s_call_asked_of_the_unbound_object(self):
        fake = FakeLighthouse(Pad().setup, folder=folder())
        self.addCleanup(fake.close)
        with self.assertRaises(Invalid) as ctx:
            fake.lighthouse.agents.send("c1", "hi")
        self.assertIn("lighthouse.at(instance).agents.send", str(ctx.exception))
        with self.assertRaises(AttributeError):
            fake.lighthouse.agents.nothing_such
        with self.assertRaises(NotFound):
            fake.lighthouse.at("0" * 16)
        self.assertIsInstance(LighthouseError("x"), Exception)
        self.assertIs(lighthouse_app.Stream, protocol.Stream)


if __name__ == "__main__":
    unittest.main()
