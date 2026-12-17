"""The files' calls (lighthouse.docs), through a platform, as an editor app's panel makes them: a folder listed and a file
said what it is, and a file's live document's calls refused -- 410, gone -- since the live document is the editor app's
own (lighthouse-fileedit 0.2 keeps it in the app's backend, with pycrdt; its own tests cover it). On the origin of the
test app Shelf (tests/apps/shelf/, which asks `docs`)."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import _suite_home  # noqa: E402,F401 - the suite's home, never the user's, before anything reads one
from lighthouse.testing import Platform, HomeBase, Panel  # noqa: E402

SHELF = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tests", "apps", "shelf")

LIVE = {"docs.open": {"client": 1}, "docs.edit": {"update": b""}, "docs.aware": {"update": b""},
        "docs.hold": {"how": "zone"}, "docs.state": {}, "docs.save": {}, "docs.clear_zone": {},
        "docs.settle": {"conflict": "c", "take": "mine"}, "docs.view": {},
        "docs.put": {"seen": "", "wanted": "", "by": {"gatherer": "g", "channel": "c1"}, "how": "live"}}  # each with its own arguments


class PanelDocsTest(HomeBase):
    """A panel's own connection (/_lighthouse/ws) asking the files' calls of a platform (the server a process of its
    own)."""

    def setUp(self):
        super().setUp()
        self.root = os.path.join(os.path.realpath(self.tmp.name), "work")
        os.makedirs(self.root)
        self.path = os.path.join(self.root, "a.md")
        with open(self.path, "w") as fh:
            fh.write("# Title\n\nBody.\n")
        self.d = Platform(apps=[SHELF]).within(self)
        self.inst = self.d.open("shelf", "g", self.root)

    def seat(self) -> Panel:
        s = Panel(self.d, "shelf", self.inst)
        self.addCleanup(s.close)
        return s

    def test_a_folder_is_listed_and_a_file_said_what_it_is(self):
        s = self.seat()
        listed = s.call("docs.listing", {"dir": self.root, "root": self.root})["value"]
        self.assertEqual([(e["name"], e["dir"], e["pages"]) for e in listed["entries"]], [("a.md", False, 0)])
        about = s.call("docs.about", {"path": self.path, "root": self.root})["value"]
        self.assertTrue(about["text"])

    def test_a_file_outside_its_folder_is_not_listed(self):
        refused = self.seat().call("docs.listing", {"dir": "/etc", "root": self.root})
        self.assertIn(refused.get("error"), ("invalid", "refused"))

    def test_a_file_s_live_document_is_its_editor_app_s_own(self):
        s = self.seat()
        for name, args in LIVE.items():
            with self.subTest(name):
                got = s.call(name, {"path": self.path, "root": self.root, **args})
                self.assertEqual(got.get("error"), "gone")
                self.assertIn("its editor app's own", got.get("message", ""))


if __name__ == "__main__":
    unittest.main()
