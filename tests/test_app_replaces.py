"""An app that takes the place of another (its manifest's `replaces`), as its manifest says it. (Its instances taken
over, with their names, agents and roles, are the platform's: its own tests and the conformance suite's; the Python
server's in-process tests of it went with that server, step 15.12a.)"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import _suite_home  # noqa: E402,F401 - the suite's home, never the user's, before anything reads one
from lighthouse_interface.manifest import ManifestError, parse  # noqa: E402


class ManifestTest(unittest.TestCase):
    def test_replaces_names_another_app(self):
        base = {"name": "a", "label": "A", "version": "1", "backend": {"python": "backend:A"}}
        self.assertEqual(parse({**base, "replaces": ["b"]}).replaces, ("b",))
        for bad in (["a"], ["Not a name"], "b"):
            with self.assertRaises(ManifestError):
                parse({**base, "replaces": bad})
        with self.assertRaises(ManifestError):                  # its backend says which: it needs one
            parse({"name": "a", "label": "A", "version": "1", "replaces": ["b"]})


if __name__ == "__main__":
    unittest.main()
