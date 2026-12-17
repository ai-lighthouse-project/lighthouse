"""The Launcher (apps/launcher: Lighthouse's first party app of the new_tab slot, a new tab's page) in a platform: found
where Lighthouse keeps its own (apps/) on any home, first party, listed with its slot and offered to no one; its
instance the home's own (in no group, as the page's slots open theirs), its panel's connection making the system
tier's calls it asks (the home followed, an actor started) and none it does not."""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import _suite_home  # noqa: E402,F401 - the suite's home, never the user's, before anything reads one
import lighthouse  # noqa: E402,F401 - this checkout's lighthouse_app first (lighthouse/sdk)
from lighthouse.testing import Platform, HomeBase, Panel  # noqa: E402
from lighthouse_interface.capabilities import first_party  # noqa: E402
from lighthouse_interface.manifest import load  # noqa: E402

SHIPPED = os.path.join(ROOT, "apps")                    # where Lighthouse keeps the apps it ships, in a checkout
LAUNCHER = os.path.join(SHIPPED, "launcher")
NOTEPAD = os.path.join(ROOT, "tests", "apps", "notepad")


class ManifestTest(unittest.TestCase):
    def test_a_new_tab_s_page_asking_what_it_calls(self):
        m = load(LAUNCHER)
        self.assertEqual((m.name, m.slot, m.panel), ("launcher", "new_tab", "panel/dist/index.html"))
        self.assertTrue(first_party(m, (SHIPPED,)))
        caps = {c for c, on in m.to_dict()["capabilities"].items() if on}
        self.assertEqual(caps, {"home", "organize", "chat", "layout", "notifications", "docs"})  # (docs: Browse…)


class InAPlatformTest(HomeBase):
    def setUp(self):
        super().setUp()
        self.d = Platform(apps=[NOTEPAD]).within(self)

    def test_found_listed_with_its_slot_and_offered_to_no_one(self):
        listed = {a["name"]: a for a in self.d.get("/api/apps?gatherer=g")["apps"]}
        launcher = listed["launcher"]
        self.assertEqual((launcher["slot"], launcher["first_party"]), ("new_tab", True))
        self.assertRegex(launcher["origin"], r"^http://127\.0\.0\.1:\d+$")
        catalog = self.d.get("/api/apps/catalog")
        self.assertNotIn("launcher", [a["name"] for a in catalog["installed"]])

    def test_its_panel_on_the_home_s_own_instance_calls_the_system_tier_it_asks(self):
        inst = self.d.open("launcher", "")                                          # (the home's own, as slots.ts opens it)
        self.assertEqual((inst.app, inst.gatherer), ("launcher", ""))
        self.assertNotIn("launcher", [i.app for i in self.d.instances("g")])            # in no group's list
        p = Panel(self.d, "launcher", inst, timeout=20)
        self.addCleanup(p.close)
        served = set(p.hello["hello"]["calls"])
        self.assertTrue({"home.watch", "apps.list", "agents.create", "tree.move", "apps.open", "apps.start",
                         "agents.send"} <= served, served)
        self.assertFalse({"config.read", "apps.catalog", "contributions.watch"} & served)   # none it doesn't ask
        self.assertFalse({"layout.show", "layout.new_tab", "notify.say"} & served)      # the page's, not the connection's
        home = p.call("home.read", {"topics": ["gatherers", "harnesses"]})["value"]
        self.assertEqual(set(home), {"gatherers", "harnesses", "now"})
        self.assertIn("g", [g["name"] for g in home["gatherers"]])
        self.assertEqual(p.call("config.read").get("error"), "refused")                   # (a capability it lacks)
        # the Directory box's Browse…: a folder's entries here, its folders among them
        listed = p.call("docs.listing", {"dir": ROOT, "root": "/"})["value"]
        self.assertIn({"name": "apps", "dir": True}, [{"name": e["name"], "dir": e["dir"]} for e in listed["entries"]])


if __name__ == "__main__":
    unittest.main()
