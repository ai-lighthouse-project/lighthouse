"""apps.use and apps.call (protocol 1.32): an app's backend uses another app of its group -- one its manifest names in
capabilities.uses -- as an agent of the group may: an instance of it opened (or the one it kept, while that is open in
its group), and its tools called as the app, which the app called is told (a caller with no agent: `app` and
`app_instance`). Never an app it doesn't name, nor itself, nor Lighthouse's own, nor another group's instance. Through
FakeLighthouse, and through a real platform on a test home."""
import json
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import _suite_home  # noqa: E402,F401 - the suite's home, never the user's, before anything reads one
from lighthouse.testing import Platform, HomeBase, until, write_app  # noqa: E402
from lighthouse_interface import definition, manifest  # noqa: E402
from lighthouse_app.testing import FakeLighthouse  # noqa: E402

TWIT = """
name = "twit"
label = "Twit"
version = "1"
lighthouse = "1.32"
[capabilities]
uses = ["pagey", "settings"]
[backend]
command = ["python", "backend.py"]
[[tools]]
name = "use"
description = "apps.use, as the app makes it."
input_schema = { type = "object", properties = { app = { type = "string" }, kept = { type = "string" } }, required = ["app"] }
[[tools]]
name = "call"
description = "apps.call, as the app makes it."
input_schema = { type = "object", properties = { app = { type = "string" }, target = { type = "string" }, tool = { type = "string" }, args = { type = "object" } }, required = ["app", "target", "tool"] }
"""

TWIT_BACKEND = '''
import json
from lighthouse_app import LighthouseError, connect


def setup(lighthouse):
    @lighthouse.tools.handle("use")
    def use(here, args, caller):
        try:
            return json.dumps(here.apps.use(args["app"], args.get("kept")))
        except LighthouseError as exc:
            return "refused: " + str(exc)

    @lighthouse.tools.handle("call")
    def call(here, args, caller):
        try:
            return json.dumps(here.apps.call(args["app"], args["target"], args["tool"], args.get("args") or {}))
        except LighthouseError as exc:
            return "refused: " + str(exc)


if __name__ == "__main__":
    lighthouse = connect()
    setup(lighthouse)
    lighthouse.run()
'''

PAGEY = """
name = "pagey"
label = "Pagey"
version = "1"
lighthouse = "1.32"
instances = "many"
[backend]
command = ["python", "backend.py"]
[[tools]]
name = "who"
description = "Who called it, and where."
input_schema = { type = "object", properties = { say = { type = "string" } } }
"""

PAGEY_BACKEND = '''
import json
from lighthouse_app import connect


def setup(lighthouse):
    @lighthouse.tools.handle("who")
    def who(here, args, caller):
        return json.dumps({"caller": caller.to_dict(), "instance": here.instance.id, "group": here.instance.gatherer,
                           "say": args.get("say")})


if __name__ == "__main__":
    lighthouse = connect()
    setup(lighthouse)
    lighthouse.run()
'''

OTHER = PAGEY.replace('name = "pagey"', 'name = "other"').replace('label = "Pagey"', 'label = "Other"')


def _load(source):
    scope = {"__name__": "app_backend"}
    exec(compile(source.split("if __name__")[0], "app-backend", "exec"), scope)
    return scope


def _text(result):
    return "\n".join(c.get("text", "") for c in result.get("content") or [] if c.get("type") == "text")


class DefinitionTest(unittest.TestCase):
    def test_two_calls_of_the_backend_under_uses_in_1_32(self):
        for name in ("apps.use", "apps.call"):
            c = definition.CALLS[name]
            self.assertEqual((c.where, c.capability, c.stream, c.since), (definition.BACKEND, "uses", False, "1.32"))
        self.assertGreaterEqual(definition.PROTOCOL, (1, 32))
        self.assertIn("apps.use", definition.ADDED[(1, 32)])

    def test_the_manifest_says_the_apps_it_uses_and_the_user_is_shown_them(self):
        m = manifest.parse({"name": "twit", "label": "Twit", "version": "1", "lighthouse": "1.32",
                            "capabilities": {"uses": ["pagey"]}})
        self.assertEqual(m.capabilities.uses, ("pagey",))
        self.assertIn("using these apps of its group as itself: pagey", m.capabilities.asked())
        self.assertEqual(m.to_dict()["capabilities"]["uses"], ["pagey"])
        self.assertNotIn("uses", manifest.parse({"name": "plain"}).to_dict()["capabilities"])   # (asked alone)
        with self.assertRaises(manifest.ManifestError):
            manifest.parse({"name": "twit", "capabilities": {"uses": ["Not A Name"]}})


class FakeTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.mkdtemp()
        self.addCleanup(lambda: __import__("shutil").rmtree(folder, ignore_errors=True))
        app = write_app(folder, "twit", TWIT, TWIT_BACKEND)
        self.fake = FakeLighthouse(_load(TWIT_BACKEND)["setup"], folder=app)
        self.addCleanup(self.fake.close)
        self.inst = self.fake.open(folder=folder)

    def test_an_instance_used_and_its_tool_called_as_the_app(self):
        got = json.loads(self.fake.text(self.inst, "use", {"app": "pagey"}))
        self.assertEqual((got["instance"]["id"], got["link"]), ("pagey-1", "ag://pagey?instance=pagey-1"))
        again = json.loads(self.fake.text(self.inst, "use", {"app": "pagey", "kept": "pagey-1"}))
        self.assertEqual(again["instance"]["id"], "pagey-1")                       # the one it kept
        self.fake.app_tools["pagey"] = {"who": lambda args, caller: {"saw": caller["app"], "say": args.get("say")}}
        result = json.loads(self.fake.text(self.inst, "call", {"app": "pagey", "target": "pagey-1", "tool": "who",
                                                                  "args": {"say": "hi"}}))
        self.assertEqual(json.loads(_text(result)), {"saw": "twit", "say": "hi"})
        app, iid, tool, args, caller = self.fake.app_calls[-1]
        self.assertEqual((app, iid, tool, args, caller["app_instance"], caller["agent"]),
                         ("pagey", "pagey-1", "who", {"say": "hi"}, self.inst.id, None))

    def test_an_app_it_doesnt_name_and_one_never_given_are_refused(self):
        self.assertIn("not an app Twit uses", self.fake.text(self.inst, "use", {"app": "other"}))
        self.assertIn("own tools are its own", self.fake.text(self.inst, "use", {"app": "twit"}))
        self.assertIn("refused:", self.fake.text(self.inst, "call", {"app": "pagey", "target": "pagey-9",
                                                                      "tool": "who"}))
        json.loads(self.fake.text(self.inst, "use", {"app": "pagey"}))
        result = json.loads(self.fake.text(self.inst, "call", {"app": "pagey", "target": "pagey-1", "tool": "nope"}))
        self.assertTrue(result["isError"])


class PlatformTest(HomeBase):
    def setUp(self):
        super().setUp()
        apps = tempfile.mkdtemp(dir=self.tmp.name)
        write_app(apps, "twit", TWIT, TWIT_BACKEND)
        write_app(apps, "pagey", PAGEY, PAGEY_BACKEND)
        write_app(apps, "other", OTHER, PAGEY_BACKEND)
        self.d = Platform(apps=[os.path.join(apps, n) for n in ("twit", "pagey", "other")]).within(self)
        self.work = tempfile.mkdtemp(dir=self.tmp.name)
        self.twit = self.d.open("twit", "g", self.work)

    def use(self, app, instance=None, twit=None):
        got = self.d.tool("twit", twit or self.twit, "use", {"app": app, **({"kept": instance} if instance else {})},
                          caller=None)
        text = _text(got)
        return text if text.startswith("refused") else json.loads(text)

    def call(self, instance, tool="who", args=None, app="pagey", twit=None):
        got = self.d.tool("twit", twit or self.twit, "call", {"app": app, "target": instance, "tool": tool,
                                                               "args": args or {}}, caller=None)
        text = _text(got)
        return text if text.startswith("refused") else json.loads(text)

    def test_an_instance_opened_in_its_group_and_its_tool_called_as_the_app(self):
        got = self.use("pagey")
        pagey = got["instance"]
        self.assertEqual((pagey["app"], pagey["gatherer"]), ("pagey", "g"))
        self.assertEqual(got["link"], f"ag://pagey?instance={pagey['id']}")
        self.assertTrue(until(lambda: any(i.id == pagey["id"] for i in self.d.instances("g", "pagey"))))
        result = self.call(pagey["id"], args={"say": "hello"})
        self.assertFalse(result["isError"], result)
        seen = json.loads(_text(result))
        self.assertEqual((seen["instance"], seen["group"], seen["say"]), (pagey["id"], "g", "hello"))
        self.assertEqual({k: seen["caller"].get(k) for k in ("agent", "channel", "gatherer", "app", "app_instance")},
                         {"agent": None, "channel": None, "gatherer": "g", "app": "twit", "app_instance": self.twit.id})

    def test_the_instance_it_kept_while_open_else_a_new_one(self):
        first = self.use("pagey")["instance"]["id"]
        self.assertEqual(self.use("pagey", first)["instance"]["id"], first)
        self.assertNotEqual(self.use("pagey", "0123456789abcdef")["instance"]["id"], first)   # (none such: a new one)

    def test_only_the_apps_it_names_never_itself_nor_lighthouses_own(self):
        self.assertIn("not an app Twit uses", self.use("other"))
        self.assertIn("own tools are its own", self.use("twit"))
        refused = self.use("settings")                       # (named, but Lighthouse's own: agents use those)
        self.assertTrue(isinstance(refused, str) and refused.startswith("refused"), refused)

    def test_never_another_groups_instance(self):
        theirs = self.d.open("pagey", "h", self.work)
        self.assertIsInstance(self.call(theirs.id), str)        # refused: not of its group
        self.assertNotEqual(self.use("pagey", theirs.id)["instance"]["id"], theirs.id)
        other = self.d.open("other", "g", self.work)
        self.assertIn("not an app Twit uses", self.call(other.id, app="other"))


if __name__ == "__main__":
    unittest.main()
