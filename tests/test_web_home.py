"""The browser tests' home (web_home.py) still builds, and its snapshot (--snapshot, the platform's `--out`) is written:
a change to how ag stores a session, or to what the platform reads of it, shows here first, before the browser tests
(frontend/compositor/e2e/) fail on a page with nothing in it."""
import os
import sys
import tempfile
import unittest
import unittest.mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import _suite_home  # noqa: E402,F401 - the suite's home, never the user's, before anything reads one
import web_home  # noqa: E402
from lighthouse.agents.context import building as ag_home  # noqa: E402
from lighthouse.agents.context.store import paths  # noqa: E402
from lighthouse.agents.knowledge.agents import home as view_home
from lighthouse.core import home as platform_home  # noqa: E402


class WebHomeTest(unittest.TestCase):
    def setUp(self):
        self.saved = paths.TRACE_DIR, paths.HOME, platform_home.LIGHTHOUSE
        self.tmp = tempfile.TemporaryDirectory()
        # the environment as it was, after: web_home's snapshot sets LIGHTHOUSE_STUB_HARNESS for its command line, which
        # left in the suite's process would put the stub in every harness's place for each test after this one
        env = unittest.mock.patch.dict(os.environ)
        env.start()
        self.addCleanup(env.stop)

    def tearDown(self):
        paths.TRACE_DIR, paths.HOME = self.saved[:2]
        platform_home.point_at(self.saved[2])
        ag_home._HOMES.clear()
        self.tmp.cleanup()

    def test_each_actor_is_stored_at_the_fixed_time_its_turn_over(self):
        web_home.build(os.path.join(self.tmp.name, "home"))
        g, = view_home.home([])["gatherers"]
        self.assertEqual(g["name"], web_home.GATHERER)
        agents = {a["channel"]: a for a in g["agents"]}
        self.assertEqual(set(agents), {c for c, *_ in web_home.ACTORS})
        for channel, harness, *_ in web_home.ACTORS:
            a = agents[channel]
            with self.subTest(harness=harness):
                self.assertEqual(a["harness"], harness)
                self.assertEqual(a["status"], "idle")
                self.assertGreater(a["events"], 20)
                self.assertTrue(web_home.AT <= a["last"] < web_home.AT + 600, a["last"])
        claude = agents[web_home.ACTORS[0][0]]
        self.assertEqual(claude["name"]["text"], "Parser fixes")
        self.assertTrue(claude["recap"]["text"].startswith("Fixed the CSV parser"))

    def test_the_snapshot_is_the_page_with_the_home_inside_it(self):
        out = os.path.join(self.tmp.name, "snapshot.html")
        web_home.snapshot_to(out)
        with open(out, encoding="utf-8") as fh:
            page = fh.read()
        self.assertIn("window.AG_SNAPSHOT = {", page)
        self.assertIn(web_home.ACTORS[0][0], page)


if __name__ == "__main__":
    unittest.main()
