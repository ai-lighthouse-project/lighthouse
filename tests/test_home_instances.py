"""Instances of the home's own (app_host.py's HOME, home_instances.py): an app that comes with Lighthouse opens one in no
group -- its group "" -- through apps.open as the page does, on a home with no group too; it is listed in the home's
`instances`, its panel connects and makes its calls as any panel does, it is kept across a restart of the platform
and closed as any instance is. No agent is attached to it and no event of it kept; an app not first party never has
one."""
import os
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import _suite_home  # noqa: E402,F401 - the suite's home, never the user's, before anything reads one
from lighthouse.testing import Platform, HomeBase, Panel, write_app  # noqa: E402
from lighthouse_interface import capabilities as rules  # noqa: E402

TOML = """
name = "{name}"
label = "{label}"
version = "1"
lighthouse = "1.3"
[panel]
entry = "panel/index.html"
[capabilities]
config = true
"""


def app(root: str, name: str) -> str:
    return write_app(root, name, TOML.format(name=name, label=name.capitalize()))


class HomeInstanceTest(HomeBase):
    """A platform on a test home: `prefs` a first party app, `stranger` the same app not first party."""

    def setUp(self):
        super().setUp()
        first = os.path.join(self.tmp.name, "first")
        env = mock.patch.dict(os.environ, {rules.FIRST_PARTY_ENV: first})
        env.start()
        self.addCleanup(env.stop)
        self.folders = [app(first, "prefs"), app(os.path.join(self.tmp.name, "path"), "stranger")]
        self.d = Platform(apps=self.folders).within(self)

    def call(self, d, name, args):
        with Panel.page(d, timeout=60) as p:
            return p.call(name, args)

    def instances(self, d):
        got = self.call(d, "home.read", {"topics": ["instances"]})["value"]["instances"]
        return {k: v for k, v in got.items() if v["gatherer"] == ""}

    def test_opened_in_no_group_listed_connected_kept_and_closed(self):
        got = self.call(self.d, "apps.open", {"app": "prefs", "group": ""})["value"]
        self.assertEqual((got["app"], got["gatherer"]), ("prefs", ""))
        again = self.call(self.d, "apps.open", {"app": "prefs", "group": ""})["value"]
        self.assertEqual(again["id"], got["id"])                          # its one instance, as a group's
        self.assertEqual(list(self.instances(self.d)), [got["id"]])
        with Panel(self.d, "prefs", _Inst(got), timeout=60) as p:          # its panel connects, as any panel does
            self.assertIn("config.read", p.hello["hello"]["calls"])
            self.assertIn("exists", p.call("config.read", {})["value"])
            with self.d.system() as page:                                  # the page hands it a link
                page.value("apps.handle", {"group": "", "id": got["id"], "panel": p.id, "handler": "link",
                                           "args": {"form": "general", "values": {}}})
            self.assertEqual(p.asked("link")["form"], "general")             # a link handed to it, as to any
            refused = p.call("agents.attach", {"channel": "c1"})              # no agent attached to it
            self.assertEqual(refused["error"], "refused")
            self.assertIn("no agent is attached to it", refused["message"])
        self.d.close()
        d2 = Platform(apps=self.folders).within(self)                     # kept: a restart has it
        self.assertEqual(list(self.instances(d2)), [got["id"]])
        self.assertEqual(self.call(d2, "apps.close", {"group": "", "id": got["id"]}), {"value": None})
        self.assertEqual(self.instances(d2), {})
        d2.close()
        d3 = Platform(apps=self.folders).within(self)                     # and closed for good
        self.assertEqual(self.instances(d3), {})

    def test_never_an_app_s_not_first_party(self):
        got = self.call(self.d, "apps.open", {"app": "stranger", "group": ""})
        self.assertEqual(got["error"], "refused")
        self.assertIn("only an app that comes with Lighthouse", got["message"])
        self.assertEqual(self.instances(self.d), {})


class _Inst:
    """An instance as Panel takes it: its id and group."""

    def __init__(self, d: dict):
        self.id, self.gatherer = d["id"], d["gatherer"]


class NoGroupTest(unittest.TestCase):
    """A home with no group at all (no actor ever started): the home's own instance opens there all the same."""

    def test_a_home_with_no_group_has_one(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = os.path.join(tmp, "ag")
            os.makedirs(home)
            first = os.path.join(tmp, "first")
            env = {rules.FIRST_PARTY_ENV: first, "LIGHTHOUSE_HOME": home}
            with mock.patch.dict(os.environ, env):
                d = Platform(apps=[app(first, "prefs")], home=home)
                try:
                    with Panel.page(d, timeout=60) as p:
                        groups = p.call("home.read", {"topics": ["gatherers"]})["value"]["gatherers"]
                        self.assertEqual(groups, [])
                        got = p.call("apps.open", {"app": "prefs", "group": ""})["value"]
                        self.assertEqual(got["gatherer"], "")
                    with Panel(d, "prefs", _Inst(got), timeout=60) as panel:
                        self.assertIn("value", panel.call("config.read", {}))
                finally:
                    d.close()


if __name__ == "__main__":
    unittest.main()
