"""instances.close (protocol 1.3): an app ends an instance of its own -- a Terminal's shell that exited -- as the user
closes one: its `close` handler told, its agents detached, out of its task; only its own, as every instance call is
checked. Through FakeLighthouse, and through a real platform on a test home: from the app's backend (a tool's handler
closing its instance) and from its panel."""
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import _suite_home  # noqa: E402,F401 - the suite's home, never the user's, before anything reads one
from lighthouse.testing import Platform, HomeBase, Panel, until, write_app  # noqa: E402
from lighthouse_interface import definition  # noqa: E402
from lighthouse_interface.errors import NotFound  # noqa: E402
from lighthouse_app.testing import FakeLighthouse  # noqa: E402

TOML = """
name = "shellish"
label = "Shellish"
version = "1"
lighthouse = "1.3"
instances = "many"
[backend]
command = ["python", "backend.py"]
[panel]
entry = "panel/index.html"
[[tools]]
name = "exit"
description = "Its shell exited: the instance ended."
[[tools]]
name = "close_other"
description = "Another instance named by its id, closed (refused: not one of its own)."
input_schema = { type = "object", properties = { id = { type = "string" } }, required = ["id"] }
"""

BACKEND = '''
import os
from lighthouse_app import connect


def setup(lighthouse):
    @lighthouse.instances.on_open
    def opened(here, args):
        return {"title": "a shell"}

    @lighthouse.instances.on_close
    def closed(here):
        if here.instance.folder:
            with open(os.path.join(here.instance.folder, "closed-" + here.instance.id), "w") as fh:
                fh.write("told")

    @lighthouse.tools.handle("exit")
    def exit_(here, args, caller):
        here.instances.close()
        return "ended"

    @lighthouse.tools.handle("close_other")
    def close_other(here, args, caller):
        lighthouse.at({"id": args["id"], "gatherer": here.instance.gatherer}).instances.close()
        return "closed it"


if __name__ == "__main__":
    lighthouse = connect()
    setup(lighthouse)
    lighthouse.run()
'''


def _load():
    scope = {"__name__": "shellish_backend"}
    exec(compile(BACKEND.split("if __name__")[0], "shellish-backend", "exec"), scope)
    return scope


class DefinitionTest(unittest.TestCase):
    def test_a_call_of_both_sides_with_no_capability_in_1_3(self):
        c = definition.CALLS["instances.close"]
        self.assertEqual((c.where, c.params, c.capability, c.stream), (definition.BOTH, {}, None, False))
        self.assertGreaterEqual(definition.PROTOCOL, (1, 3))
        self.assertIn("instances.close", definition.ADDED[(1, 3)])


class FakeTest(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.mkdtemp()
        app = write_app(self.folder, "shellish", TOML, BACKEND)
        self.fake = FakeLighthouse(_load()["setup"], folder=app)
        self.addCleanup(self.fake.close)

    def test_the_app_ends_its_own_instance_and_its_close_handler_is_told(self):
        work = tempfile.mkdtemp()
        inst = self.fake.open(folder=work)
        self.assertEqual(self.fake.text(inst, "exit"), "ended")
        self.assertEqual(self.fake.closed, [inst.id])
        self.assertNotIn(inst.id, self.fake.instances)
        self.assertTrue(os.path.exists(os.path.join(work, "closed-" + inst.id)))

    def test_only_an_instance_it_has(self):
        inst = self.fake.open(folder=tempfile.mkdtemp())
        with self.assertRaisesRegex(NotFound, "no open instance"):              # the fake raises a handler's error
            self.fake.tool(inst, "close_other", {"id": "0" * 16})
        self.assertEqual(self.fake.closed, [])
        self.assertIn(inst.id, self.fake.instances)


class PlatformTest(HomeBase):
    def setUp(self):
        super().setUp()
        self.apps = tempfile.mkdtemp(dir=self.tmp.name)
        write_app(self.apps, "shellish", TOML, BACKEND)
        self.d = Platform(apps=[os.path.join(self.apps, "shellish")]).within(self)
        self.work = tempfile.mkdtemp(dir=self.tmp.name)

    def open_ids(self):
        return [i.id for i in self.d.instances("g", "shellish")]

    def test_its_backend_ends_its_instance_as_the_user_closes_one(self):
        inst = self.d.open("shellish", "g", self.work, channel="c1")
        self.assertIn("c1", self.d.agents_of(inst))
        tasked = lambda: self.d.get("/api/apps?gatherer=g")["tasks"]["tasked"]   # noqa: E731
        self.assertIn("app:" + inst.id, tasked())
        got = self.d.tool("shellish", inst, "exit", caller=None)
        self.assertEqual(got["content"][0]["text"], "ended")
        self.assertNotIn(inst.id, self.open_ids())                           # closed
        self.assertTrue(os.path.exists(os.path.join(self.work, "closed-" + inst.id)))   # its close handler told
        self.assertEqual(self.d.agents_of(inst), [])                         # its agents detached
        self.assertNotIn("app:" + inst.id, tasked())                         # out of its task

    def test_its_panel_ends_it_too(self):
        inst = self.d.open("shellish", "g", self.work)
        with Panel(self.d, "shellish", inst) as p:
            self.assertEqual(p.call("instances.close"), {"value": None})
        self.assertNotIn(inst.id, self.open_ids())
        self.assertTrue(until(lambda: os.path.exists(os.path.join(self.work, "closed-" + inst.id))))

    def test_only_its_own(self):
        mine = self.d.open("shellish", "g", self.work)
        got = self.d.tool("shellish", mine, "close_other", {"id": "f" * 16}, caller=None)
        self.assertTrue(got["isError"])
        self.assertIn("no such instance", got["content"][0]["text"])
        self.assertIn(mine.id, self.open_ids())


if __name__ == "__main__":
    unittest.main()
