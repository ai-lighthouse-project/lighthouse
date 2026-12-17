"""What lighthouse_app 1.2 adds, through a real platform, with Notepad (tests/apps/notepad: a Python package): its panels
opening and closing told its backend, and the panel a request (X-Lighthouse-Panel) or a tool call came from; a stream of
frames relayed to the panel (over HTTP, and over the panel's own connection); its settings kept, checked, listed on the Apps page, taken from config.toml the first
time, and told its backend and its panels; data.home; events.subscribe by channel; Busy as the protocol says it; the
panel library at /_lighthouse/; a panel-answered tool called as an agent (Platform.panel_tool); and Notepad's own tests,
importing it by its package's name; (1.18) agents.list's `own`; (1.19) agents.close, an app closing its own agents."""
import json
import os
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import _suite_home  # noqa: E402,F401 - the suite's home, never the user's, before anything reads one
from lighthouse.testing import Platform, HomeBase, Panel, until  # noqa: E402
from lighthouse_interface import frames  # noqa: E402

NOTEPAD = os.path.join(ROOT, "tests", "apps", "notepad")
SCRIBE = os.path.join(ROOT, "tests", "apps", "scribe")
DUO = os.path.join(ROOT, "tests", "apps", "duo")


class NotepadTest(HomeBase):
    def setUp(self):
        super().setUp()
        self.d = Platform(apps=[NOTEPAD]).within(self)
        self.folder = tempfile.mkdtemp(dir=self.tmp.name)
        self.inst = self.d.open("notepad", "g", self.folder)

    def count(self, headers=None):
        return self.d.app_get("notepad", self.inst, "count", headers=headers)

    def test_its_panels_opening_and_closing_and_what_each_asked(self):
        self.assertEqual(self.count()["panels"], 0)
        p = Panel(self.d, "notepad", self.inst)
        self.assertTrue(p.id)
        self.assertTrue(until(lambda: self.count()["panels"] == 1))          # its backend told (panels.on_open)
        q = Panel(self.d, "notepad", self.inst)
        self.assertTrue(until(lambda: self.count()["panels"] == 2))
        p.close()
        self.assertTrue(until(lambda: self.count()["panels"] == 1))          # and of one gone (panels.on_close)
        q.close()
        self.assertTrue(until(lambda: self.count()["panels"] == 0))

    def told(self, headers=None, query=""):
        return self.d.app_get("notepad", self.inst, "told" + query, headers=headers)

    def test_a_request_names_its_panel_only_if_it_is_one_of_the_instance_s(self):
        with Panel(self.d, "notepad", self.inst) as p:
            self.assertEqual(self.told(p.headers)["panel"], p.id)             # (X-Lighthouse-Panel, as the kit sends it)
            self.assertIsNone(self.told({"X-Lighthouse-Panel": "0" * 16})["panel"])   # no such panel: none named
            self.assertIsNone(self.told(query="?_panel=forged")["panel"])     # the page's own: never taken
            self.assertIsNone(self.told()["panel"])

    def test_a_tool_the_panel_calls_names_its_panel(self):
        with Panel(self.d, "notepad", self.inst) as p:
            said = p.call("tools.call", {"tool": "add", "args": {"text": "from the panel"}})
            self.assertEqual(said["value"]["content"], [{"type": "text", "text": "kept: from the panel"}])
            self.assertEqual(self.told()["last_add"], {"channel": None, "panel": p.id})

    def test_a_stream_of_frames_relayed_as_it_comes(self):
        status, body, headers = self.d.app_ask("notepad", self.inst, "GET", "frames?n=3")
        self.assertEqual(status, 200)
        self.assertEqual(headers["content-type"], "application/vnd.lighthouse.frames")
        self.assertEqual(frames.decode(body), [({"n": 0}, b"\x00"), ({"n": 1}, b"\x00\x01"),
                                               ({"n": 2}, b"\x00\x01\x02"), ({"done": True}, None)])

    def test_the_same_over_a_panel_s_own_connection(self):
        """requests.stream (api/panel_socket.py): what lighthouse.stream reads there, each frame an item, its panel named;
        an answer that is no stream of frames, or refused, fails it by its kind."""
        with Panel(self.d, "notepad", self.inst) as p:
            self.assertIn("requests.stream", p.hello["hello"]["calls"])
            self.assertEqual(p.hello["hello"]["origin"], f"http://127.0.0.1:{self.d.port}")   # (lighthouse.origin)
            got = p.call("requests.stream", {"path": "frames", "query": {"n": 3}})
            self.assertIn("stream", got, got)
            items = [p.item(got["stream"]) for _ in range(4)]
            self.assertEqual(items, [{"head": {"n": 0}, "data": b"\x00"}, {"head": {"n": 1}, "data": b"\x00\x01"},
                                     {"head": {"n": 2}, "data": b"\x00\x01\x02"}, {"head": {"done": True},
                                                                                       "data": None}])
            self.assertEqual(p.call("requests.stream", {"path": "count", "query": {}})["error"], "invalid")
            self.assertEqual(p.call("requests.stream", {"path": "nowhere"})["error"], "not_found")

    def test_routes_answer_json_and_refusals_by_kind(self):
        status, got, _ = self.d.app_ask("notepad", self.inst, "POST", "remind", {"after": "soon"})
        self.assertEqual((status, got["error"]), (400, "invalid"))
        status, got, _ = self.d.app_ask("notepad", self.inst, "POST", "remind", b"{nope")
        self.assertEqual((status, got["error"]), (400, "invalid"))
        status, got, _ = self.d.app_ask("notepad", self.inst, "POST", "remind?after=0&text=tea")   # a link's query
        self.assertEqual((status, got), (200, {"in": 0.0}))

    def test_its_settings_kept_checked_listed_and_told(self):
        listed = next(a for a in self.d.get("/api/apps/catalog")["installed"] if a["name"] == "notepad")
        self.assertEqual([(x["name"], x["type"], x["value"]) for x in listed["settings"]],
                         [("remind_after", "choice", "5"), ("tell_agents", "boolean", True)])
        with Panel(self.d, "notepad", self.inst) as p:
            self.assertEqual(p.call("settings.get")["value"], {"remind_after": "5", "tell_agents": True})
            now = self.d.set_settings("notepad", remind_after="30")
            self.assertEqual(now, {"remind_after": "30", "tell_agents": True})
            self.assertEqual(p.asked("settings_changed"), {"settings": now})            # its panels told
        self.assertTrue(until(lambda: self.d.app_ask("notepad", self.inst, "POST", "remind", {"text": "x"})[1]
                              == {"in": 30.0}))                                         # and its backend
        for bad in ({"remind_after": "7"}, {"tell_agents": "yes"}, {"colour": "red"}):
            status, got, _ = self.d.ask("POST", "/api/apps/settings", {"app": "notepad", "settings": bad})
            self.assertEqual(status, 400, (bad, got))
        with open(os.path.join(self.home, "app_settings.json")) as fh:
            self.assertEqual(json.load(fh)["notepad"]["settings"], {"remind_after": "30"})

    def test_the_home_and_a_subscription_by_channel(self):
        self.assertEqual(self.told()["home"], self.home)                             # data.home, as its backend asks it
        self.assertTrue(self.d.in_task(self.inst, "c1"))
        self.assertTrue(self.d.in_task(self.inst, "c2"))
        with Panel(self.d, "notepad", self.inst) as p:                               # as its panel subscribes
            sub = p.call("events.subscribe", {"types": ["context_stream"], "channel": "c1"})["stream"]
            for to in ("c2", "c1"):
                said = p.call("events.insert", {"events": [{"type": "context_stream", "payload": {
                    "stream": "Notepad", "author": "x", "text": f"to {to}"}}], "channel": to})
                self.assertNotIn("error", said)
            said = []
            while "to c1" not in said:                                               # (what it told c1 as it came)
                said.append(p.item(sub)["payload"]["text"])
            self.assertNotIn("to c2", said)
            refused = p.call("events.subscribe", {"types": ["context_stream"], "channel": "nobody"})
            self.assertEqual(refused.get("error"), "refused", refused)

    def test_the_panel_library_at_lighthouse(self):
        port = int(self.d.origin("notepad").rsplit(":", 1)[1])
        for path, kind in (("/_lighthouse/lighthouse.js", "text/javascript"), ("/_lighthouse/kit.js", "text/javascript"),
                           ("/_lighthouse/kit.css", "text/css"), ("/_lighthouse/lighthouse.d.ts", "text/plain"),
                           ("/_lighthouse/kit.d.ts", "text/plain")):
            status, body, headers = self.d.ask("GET", path, port=port)
            self.assertEqual(status, 200, path)
            self.assertTrue(headers["content-type"].startswith(kind), (path, headers["content-type"]))
        for gone in ("/_ag/lighthouse.js", "/_ag/app.js", "/_ag/lib/kit.js", "/_ag/lib/kit.css"):   # the old paths: gone
            self.assertEqual(self.d.ask("GET", gone, port=port)[0], 404, gone)

    def test_a_tool_its_panel_answers_called_as_an_agent(self):
        mine = self.d.open("notepad", "g", tempfile.mkdtemp(dir=self.tmp.name), channel="c1")   # in c1's task
        self.inst = mine
        with Panel(self.d, "notepad", self.inst) as p:
            p.handle("panel_tool", lambda args: f"picked for {args['caller']['channel']}")
            with p.serving():
                got = self.d.panel_tool("notepad", self.inst, "picked", {}, caller="c1")
        self.assertEqual(got, {"content": [{"type": "text", "text": "picked for c1"}], "isError": False})
        got = self.d.panel_tool("notepad", self.inst, "picked", {}, caller="c1", wait=0.3)     # no panel open
        self.assertTrue(got["isError"])

    def test_the_panel_s_insert_of_a_context_type_needs_context(self):
        self.assertTrue(self.d.in_task(self.inst, "c1"))
        event = {"type": "context_stream", "payload": {"stream": "Notepad", "author": "the user", "text": "hi"}}
        with Panel(self.d, "notepad", self.inst) as p:                        # as its panel inserts one
            said = p.call("events.insert", {"events": [event], "channel": "c1"})
        self.assertNotIn("error", said)                                       # notepad asks `context`
        with open(os.path.join(NOTEPAD, "app.toml")) as fh:
            self.assertIn("context = true", fh.read())


class NotepadOwnTest(HomeBase):
    def test_its_own_tests_import_it_by_its_package_s_name(self):
        env = {**os.environ, "PYTHONPATH": os.path.join(ROOT, "lighthouse", "sdk")}
        done = subprocess.run([sys.executable, "-m", "unittest", "discover", "-s", "tests"], cwd=NOTEPAD,
                              capture_output=True, text=True, env=env, timeout=120)
        self.assertEqual(done.returncode, 0, done.stderr[-2000:])
        self.assertIn("OK", done.stderr)


class AnAgentOfItsGroupTest(HomeBase):
    """(DESIGN.md step 44) An app and an agent of its group that is not its own: Slack's panel's toAgent
    (lighthouse-slack, written before step 44) attaches the agent, then sends it a message. Scribe asks for
    message_agents, as Slack does."""

    def setUp(self):
        super().setUp()
        self.d = Platform(apps=[SCRIBE]).within(self)
        self.work = tempfile.mkdtemp(dir=self.tmp.name)
        self.agent = self.d.post("/api/sessions", {"gatherer": "g", "cwd": self.work, "harness": "claude"})["session_id"]

    def test_attached_then_messaged_nothing_recorded_no_task(self):
        """agents.attach answered and nothing recorded, agents.send answered, no task formed, agents.detach answered."""
        mine = self.d.open("scribe", "g", self.work)
        with Panel(self.d, "scribe", mine) as p:
            self.assertEqual(p.call("agents.attach", {"channel": self.agent}), {"value": None})
            self.assertNotIn(self.agent, self.d.agents_of(mine))                            # nothing recorded
            sent = p.call("agents.send", {"channel": self.agent, "text": "Write the reply to Ann."})
            self.assertNotIn("error", sent, sent)
            tasked = self.d.get("/api/apps?gatherer=g")["tasks"]["tasked"]
            self.assertEqual([x for x in (self.agent, "app:" + mine.id) if x in tasked], [])   # no task formed
            self.assertEqual(p.call("agents.detach", {"channel": self.agent}), {"value": None})

    def test_an_instance_of_another_group_is_refused_it(self):
        """The same agent, to an instance of another group: its attach and its message refused."""
        theirs = self.d.open("scribe", "h", tempfile.mkdtemp(dir=self.tmp.name))
        with Panel(self.d, "scribe", theirs) as p:
            refused = p.call("agents.attach", {"channel": self.agent})
            self.assertEqual(refused.get("error"), "refused", refused)
            self.assertIn("another group", refused["message"])
            refused = p.call("agents.send", {"channel": self.agent, "text": "hi"})
            self.assertEqual(refused.get("error"), "refused", refused)


class OwnAgentsListedTest(HomeBase):
    """(1.18, DESIGN.md step 44.6) agents.list's `own`: an instance's own agents -- Duo's two [[agents]], made as it
    opens -- say so; an agent of the group attached to it otherwise does not, and another instance's own are its own."""

    def setUp(self):
        super().setUp()
        self.d = Platform(apps=[DUO]).within(self)

    def listed(self, inst):
        with Panel(self.d, "duo", inst) as p:
            got = p.call("agents.list", {})
        self.assertNotIn("error", got, got)
        return {r["channel"]: r["own"] for r in got["value"]}

    def test_its_own_say_so_and_no_other(self):
        mine = self.d.open("duo", "g", tempfile.mkdtemp(dir=self.tmp.name))
        theirs = self.d.open("duo", "g", tempfile.mkdtemp(dir=self.tmp.name))
        made = self.d.agents_of(mine)
        self.assertEqual(len(made), 2, made)                                     # its [[agents]], attached as made
        other = self.d.post("/api/sessions", {"gatherer": "g", "cwd": mine.folder, "harness": "claude"})["session_id"]
        self.assertTrue(self.d.in_task(mine, other))                             # attached, not made by Duo
        self.assertEqual(self.listed(mine), {**{c: True for c in made}, other: False})
        ours = self.listed(theirs)
        self.assertEqual(sorted(ours.values()), [True, True])                    # its own two, none of the first's
        self.assertFalse(set(ours) & set(made))


class OwnAgentsClosedTest(HomeBase):
    """(1.19, DESIGN.md step 44.7) agents.close: an app closes an agent of its own -- one its agents.start started, as
    a job's -- and no other: an agent of its group, one attached otherwise, another instance's own. Scribe asks for
    message_agents."""

    def setUp(self):
        super().setUp()
        self.d = Platform(apps=[SCRIBE]).within(self)

    def status(self, p, channel):
        """Its status as agents.list says it: the stub harness says nothing a state follows (agents.state: none)."""
        got = p.call("agents.list", {})
        self.assertNotIn("error", got, got)
        return {r["channel"]: r["status"] for r in got["value"]}.get(channel)

    def test_its_own_closed_and_no_other(self):
        mine = self.d.open("scribe", "g", tempfile.mkdtemp(dir=self.tmp.name))
        theirs = self.d.open("scribe", "g", tempfile.mkdtemp(dir=self.tmp.name))
        with Panel(self.d, "scribe", theirs) as p:
            their_own = p.call("agents.start", {"text": "Sort the other desk."})["value"]
        other = self.d.post("/api/sessions", {"gatherer": "g", "cwd": mine.folder, "harness": "claude"})["session_id"]
        with Panel(self.d, "scribe", mine) as p:
            started = p.call("agents.start", {"text": "Sort these three threads."})
            self.assertNotIn("error", started, started)
            job = started["value"]
            self.assertEqual({r["channel"]: r["own"] for r in p.call("agents.list", {})["value"]}.get(job), True)
            for not_its_own in (other, their_own):
                refused = p.call("agents.close", {"channel": not_its_own})
                self.assertEqual(refused.get("error"), "refused", refused)
            self.assertEqual(p.call("agents.close", {"channel": job}), {"value": None})
            self.assertTrue(until(lambda: self.status(p, job) == "closed", 20), self.status(p, job))
        with Panel(self.d, "scribe", theirs) as p:
            self.assertNotEqual(self.status(p, their_own), "closed")            # another instance's: left as it was

