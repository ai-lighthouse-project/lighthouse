"""instances.retitle (protocol 1.29): an app says what an instance shows now -- a Browser's page -- as that changes: its
title in the Dock's menu and the list, one line, 120 characters at most, "" none (its app's label then
shown). Kept while the instance runs, not recorded. Through FakeLighthouse, and through a real platform on a test home:
from the app's backend (a tool's handler) and from its panel; seen in what the page reads (the home's `instances`)."""
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import _suite_home  # noqa: E402,F401 - the suite's home, never the user's, before anything reads one
from lighthouse.testing import Platform, HomeBase, Panel, until, write_app  # noqa: E402
from lighthouse_interface import definition  # noqa: E402
from lighthouse_app.testing import FakeLighthouse  # noqa: E402

TOML = """
name = "pagey"
label = "Pagey"
version = "1"
lighthouse = "1.29"
instances = "many"
[backend]
command = ["python", "backend.py"]
[panel]
entry = "panel/index.html"
[[tools]]
name = "go"
description = "Shows another page: the instance retitled."
input_schema = { type = "object", properties = { title = { type = "string" }, detail = { type = "string" } }, required = ["title"] }
"""

BACKEND = '''
from lighthouse_app import connect


def setup(lighthouse):
    @lighthouse.instances.on_open
    def opened(here, args):
        return {"title": "work"}

    @lighthouse.tools.handle("go")
    def go(here, args, caller):
        here.instances.retitle(args["title"], args.get("detail"))
        return "shown"


if __name__ == "__main__":
    lighthouse = connect()
    setup(lighthouse)
    lighthouse.run()
'''


def _load():
    scope = {"__name__": "pagey_backend"}
    exec(compile(BACKEND.split("if __name__")[0], "pagey-backend", "exec"), scope)
    return scope


class DefinitionTest(unittest.TestCase):
    def test_a_call_of_both_sides_with_no_capability_in_1_28(self):
        c = definition.CALLS["instances.retitle"]
        self.assertEqual((c.where, c.capability, c.stream), (definition.BOTH, None, False))
        self.assertGreaterEqual(definition.PROTOCOL, (1, 29))
        self.assertIn("instances.retitle", definition.ADDED[(1, 29)])


class FakeTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.mkdtemp()
        app = write_app(folder, "pagey", TOML, BACKEND)
        self.fake = FakeLighthouse(_load()["setup"], folder=app)
        self.addCleanup(self.fake.close)

    def test_the_instance_shows_what_its_app_said_last(self):
        inst = self.fake.open(folder=tempfile.mkdtemp())
        self.assertEqual(self.fake.instances[inst.id].title, "work")
        self.assertEqual(self.fake.text(inst, "go", {"title": "Example Domain"}), "shown")
        self.assertEqual(self.fake.instances[inst.id].title, "Example Domain")
        self.fake.text(inst, "go", {"title": "  two\nlines  " + "x" * 200})
        self.assertEqual(self.fake.instances[inst.id].title, ("two lines " + "x" * 200)[:120])
        self.fake.text(inst, "go", {"title": "Lighthouse - Wikipedia", "detail": "en.wikipedia.org/wiki/Lighthouse"})
        self.assertEqual(self.fake.details[inst.id], "en.wikipedia.org/wiki/Lighthouse")


class PlatformTest(HomeBase):
    def setUp(self):
        super().setUp()
        apps = tempfile.mkdtemp(dir=self.tmp.name)
        write_app(apps, "pagey", TOML, BACKEND)
        self.d = Platform(apps=[os.path.join(apps, "pagey")]).within(self)
        self.work = tempfile.mkdtemp(dir=self.tmp.name)

    def title(self, inst):
        return next(i.title for i in self.d.instances("g", "pagey") if i.id == inst.id)

    def home_title(self, inst):
        """As the page has it: the home's `instances` (what the list and the Dock draw)."""
        return self.home_listed(inst).get("title")

    def home_listed(self, inst):
        return (self.d.get("/api/home").get("instances") or {}).get(inst.id, {})

    def listed(self, inst):
        """As the apps' list has it (GET /api/apps?gatherer=: the Sidebar's read of a group's apps)."""
        return next(i for i in self.d.get("/api/apps?gatherer=g")["instances"] if i["id"] == inst.id)

    def test_a_line_under_its_title_while_it_runs(self):
        """`detail`: what the Dock's menu shows under its title in place of its folder (a Browser's page's address)"""
        inst = self.d.open("pagey", "g", self.work)
        self.assertNotIn("detail", self.home_listed(inst))                  # none said: its folder there
        self.d.tool("pagey", inst, "go", {"title": "Lighthouse - Wikipedia", "detail": "en.wikipedia.org/wiki/Lighthouse"},
                    caller=None)
        self.assertTrue(until(lambda: self.home_listed(inst).get("detail") == "en.wikipedia.org/wiki/Lighthouse"))
        self.assertEqual(self.listed(inst)["detail"], "en.wikipedia.org/wiki/Lighthouse")
        self.d.tool("pagey", inst, "go", {"title": "z", "detail": "d" * 300}, caller=None)
        self.assertEqual(self.listed(inst)["detail"], "d" * 200)            # 200 characters at most
        self.d.tool("pagey", inst, "go", {"title": "Example Domain"}, caller=None)   # none: gone
        self.assertTrue(until(lambda: "detail" not in self.home_listed(inst)))
        self.assertNotIn("detail", self.listed(inst))
        with Panel(self.d, "pagey", inst) as p:
            self.assertIn("error", p.call("instances.retitle", {"title": "x", "detail": 5}))   # a string, or none

    def test_its_backend_retitles_it_and_the_home_says_so(self):
        inst = self.d.open("pagey", "g", self.work)
        self.assertEqual(self.title(inst), "work")
        got = self.d.tool("pagey", inst, "go", {"title": "Example\n  Domain"}, caller=None)
        self.assertEqual(got["content"][0]["text"], "shown")
        self.assertEqual(self.title(inst), "Example Domain")              # one line
        self.assertTrue(until(lambda: self.home_title(inst) == "Example Domain"))
        self.d.tool("pagey", inst, "go", {"title": "y" * 300}, caller=None)
        self.assertEqual(self.title(inst), "y" * 120)                       # 120 characters at most
        self.d.tool("pagey", inst, "go", {"title": ""}, caller=None)
        self.assertEqual(self.title(inst), "")                              # none: its app's label shown

    def test_its_panel_retitles_it_too(self):
        inst = self.d.open("pagey", "g", self.work)
        with Panel(self.d, "pagey", inst) as p:
            self.assertEqual(p.call("instances.retitle", {"title": "From the panel"}), {"value": None})
        self.assertEqual(self.title(inst), "From the panel")

    def test_a_title_not_a_string_is_refused(self):
        inst = self.d.open("pagey", "g", self.work)
        with Panel(self.d, "pagey", inst) as p:
            got = p.call("instances.retitle", {"title": 5})
        self.assertIn("error", got)
        self.assertEqual(self.title(inst), "work")

    def test_the_user_s_name_stays_over_it(self):
        inst = self.d.open("pagey", "g", self.work)
        self.d.post("/api/apps/rename", {"gatherer": "g", "instance": inst.id, "name": "Mine"})
        self.d.tool("pagey", inst, "go", {"title": "A page"}, caller=None)
        now = next(i for i in self.d.instances("g", "pagey") if i.id == inst.id)
        self.assertEqual((now.name, now.title), ("Mine", "A page"))


if __name__ == "__main__":
    unittest.main()
