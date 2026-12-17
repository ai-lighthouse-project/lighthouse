"""Notifications (apps/notifications: DESIGN.md, "The end", step 6), Lighthouse's first party app of the screen's corner:
its manifest is first party -- asking the system tier's capabilities it uses, its panel the corner's, its reader's
choices its [[settings]] -- and every home finds it (where Lighthouse keeps the apps it ships), never offered to the reader's
menus, the Apps page or agents, though listed with its slot for the page to draw it; and it can't be uninstalled."""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import _suite_home  # noqa: E402,F401 - the suite's home, never the user's, before anything reads one
import lighthouse  # noqa: E402,F401 - this checkout's lighthouse_app first (lighthouse/sdk)
from lighthouse.testing import Platform, HomeBase  # noqa: E402
from lighthouse_interface.capabilities import first_party  # noqa: E402
from lighthouse_interface.manifest import load  # noqa: E402

SHIPPED = os.path.join(ROOT, "apps")                    # where Lighthouse keeps the apps it ships, in a checkout
FOLDER = os.path.join(SHIPPED, "notifications")


class ManifestTest(unittest.TestCase):
    def test_first_party_in_the_corner(self):
        m = load(FOLDER)
        self.assertTrue(first_party(m, (SHIPPED,)))
        self.assertEqual((m.name, m.slot, m.panel), ("notifications", "corner", "panel/dist/index.html"))
        asked = {c for c in ("home", "layout", "notifications", "contributions", "chat", "organize", "config",
                             "manage_apps", "notify", "actors") if getattr(m.capabilities, c)}
        self.assertEqual(asked, {"home", "layout", "notifications", "contributions"})
        self.assertEqual([(s.name, s.type, s.default) for s in m.settings],
                         [("actors", "boolean", True), ("system", "boolean", True)])


class InAPlatformTest(HomeBase):
    def setUp(self):
        super().setUp()
        self.d = Platform().within(self)

    def test_listed_for_the_page_never_offered(self):
        listed = {a["name"]: a for a in self.d.get("/api/apps")["apps"]}
        self.assertEqual((listed["notifications"]["slot"], listed["notifications"]["first_party"]), ("corner", True))
        catalog = self.d.get("/api/apps/catalog")
        self.assertNotIn("notifications", [a["name"] for a in catalog["installed"]])      # (the Apps page's)

    def test_never_uninstalled(self):
        status, said, _ = self.d.ask("POST", "/api/apps/uninstall", {"name": "notifications"})
        self.assertEqual(status, 400)
        self.assertIn("comes with Lighthouse", said["error"])


if __name__ == "__main__":
    unittest.main()
