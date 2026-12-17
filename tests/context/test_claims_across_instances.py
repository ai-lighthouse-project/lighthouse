"""Context built once across the Lighthouse instances of one server (DESIGN.md, step 43, I4): a build's claim and a
boundary check's, made by processes of two instances at once through the server's database service, taken by one alone
(the proactive manager's tables.py: `claim_build`, BEGIN IMMEDIATE; `claim_boundary`, its row's key) -- as each
instance's context service would race for an agent's context. Recaps and names are its harness's (the hook of the one
instance that holds the agent): never two instances'."""

import json
import os
import subprocess
import sys
import tempfile
import time
import unittest

TESTS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ROOT = os.path.dirname(TESTS)
sys.path.insert(0, ROOT)
sys.path.insert(0, TESTS)

import _suite_home  # noqa: E402,F401 - the suite's home, never the user's, before anything reads one

from lighthouse.core import home as homes  # noqa: E402
from test_db_service import own_service, start_service  # noqa: E402

WORKER = r"""
import json, os, sys, time
sys.path.insert(0, sys.argv[1])
from lighthouse.core.db import client
from lighthouse.agents.context.policies.proactive_context_manager import tables
home, path, at, what = sys.argv[2], sys.argv[3], float(sys.argv[4]), sys.argv[5]
conn = client.connect(path, isolation_level=None, home=home, timeout=30)
while time.time() < at:
    time.sleep(0.001)
if what == "build":
    got = tables.claim_build(conn, "c1", 600)
else:
    got = tables.claim_boundary(conn, 7, "c1")
conn.close()
print(json.dumps(got))
"""
EACH = 4            # processes of each instance


class ClaimedOnceTest(unittest.TestCase):
    def setUp(self):
        own_service(self)
        self.tmp = tempfile.TemporaryDirectory(prefix="gx-claims-")
        self.addCleanup(self.tmp.cleanup)
        self.server = os.path.join(self.tmp.name, "srv")
        self.homes = [os.path.join(self.tmp.name, n) for n in ("a", "b")]
        homes.mark_server(self.server)
        for h in self.homes:
            os.makedirs(h)
            homes.point_data(h, self.server)
        self.service = start_service(self.server)
        self.addCleanup(self.service.wait, 10)
        self.addCleanup(self.service.terminate)
        self.path = os.path.join(self.server, "agents", "context.db")
        from lighthouse.core.db import client
        from lighthouse.agents.context.policies.proactive_context_manager import tables
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        conn = client.connect(self.path, isolation_level=None, home=self.homes[0], timeout=30)
        tables.create(conn)
        conn.close()

    def race(self, what):
        at = time.time() + 1.5
        env = {k: v for k, v in os.environ.items() if not k.startswith(("LIGHTHOUSE_", "AG_")) and k != "PYTHONPATH"}
        procs = [subprocess.Popen([sys.executable, "-c", WORKER, ROOT, h, self.path, str(at), what],
                                  env=dict(env, LIGHTHOUSE_HOME=h), stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                  text=True)
                 for h in self.homes for _ in range(EACH)]
        got = []
        for p in procs:
            out, err = p.communicate(timeout=60)
            self.assertEqual(p.returncode, 0, err[-2000:])
            got.append(json.loads(out.strip().splitlines()[-1]))
        return got

    def test_a_build_raced_from_two_instances_is_claimed_once(self):
        got = self.race("build")
        self.assertEqual(len([g for g in got if g is not None]), 1, got)

    def test_a_check_raced_from_two_instances_is_asked_once(self):
        got = self.race("boundary")
        self.assertEqual(got.count(True), 1, got)


if __name__ == "__main__":
    unittest.main()
