"""The platform in TypeScript (lighthouse/platform/, DESIGN.md "Step 15"): its own tests (lighthouse/platform/test/*.test.ts:
the router and the own-page rules, the gate's check and a connection's protocol, the import rules, the link to the
agent service -- a fake's, then the real agent and log services on a scratch home this test builds, the agent service
killed and started again under a feed) in Node's own test runner, their types stripped, as `pnpm --filter
@lighthouse/platform test` runs them but with the home. Skipped where no Node 22 is on PATH, or the front end's workspace is
not installed (`node build.mjs` installs it). And the conformance suite's scenarios of the parts built so far (step
15.2's frame: front, gate, link; 15.9's installer; 15.5's apps; 15.4's home; 15.6's agents; 15.7's docs; 15.8's
gateway) on its bundle. And `--out`, the page written with its data inside it (OutTest). (A large file's merge
not holding the platform's other calls was LargeMergeTest here until the live documents left the platform: it is
lighthouse-fileedit's now, whose backend keeps them.)"""

import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

TESTS = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(TESTS)
sys.path.insert(0, ROOT)
sys.path.insert(0, TESTS)

import _suite_home  # noqa: E402,F401 - the suite's home, never the user's, before anything reads one
from test_rpc_ts import node  # noqa: E402

PLATFORM = os.path.join(ROOT, "lighthouse", "platform")
#: Set by a run whose node step ran the platform's tests already (the selection's `run`, CI's node job): here, only the
#: files that need what this test gives them -- its built home, Lighthouse's Python (each says "tests/test_platform_ts.py
#: gives one" where it skips without) -- not the whole suite a second time.
NODE_RAN = "LIGHTHOUSE_TESTS_PLATFORM_SUITE_RAN"
GIVES = "tests/test_platform_ts.py gives one"
#: Each test's limit, and each file's (node --test-timeout; the package's own test script has the same): a file that
#: never ends -- its tests passed, a timer or a child keeping it alive -- fails, named, in place of holding the run.
#: 5 min: ten times the slowest file (services.test.ts, 30 s on a loaded machine), above the tests' own 60 s limits.
TEST_TIMEOUT_MS = 300_000


def failures(out: str, most: int = 12000) -> str:
    """Each test the node runner's TAP output says failed ("not ok"), with its error block -- what a failure message
    needs, where the output's tail alone may hold none of them."""
    lines, said, keep = out.splitlines(), [], 0
    for line in lines:
        if re.match(r"^\s*not ok \d+ - ", line):
            keep = 40
        if keep:
            said.append(line)
            keep -= 1
            if line.strip() == "...":
                keep = 0
    text = "\n".join(said)
    return text[:most] + ("\n..." if len(text) > most else "")


class PlatformTest(unittest.TestCase):
    def test_the_typescript_platform_s_own_tests(self):
        found = node()
        if not found:
            self.skipTest("no Node 22 on PATH")
        if not os.path.isdir(os.path.join(PLATFORM, "node_modules")):
            self.skipTest("the front end's workspace is not installed (node build.mjs)")
        tmp = tempfile.mkdtemp(prefix="gx-ts-")
        self.addCleanup(shutil.rmtree, tmp, True)
        home = os.path.join(tmp, "home")
        from lighthouse.testing import home as homes
        from lighthouse.agents.context.store import paths
        from lighthouse.agents.service import where
        was = paths.TRACE_DIR, paths.HOME, where.home()
        try:
            homes.build(home, "g", homes.TEST_ACTORS, cwd=tmp)
        finally:
            paths.TRACE_DIR, paths.HOME, back = was
            where.point_at(back)
        env = {k: v for k, v in os.environ.items() if k not in (
            "LIGHTHOUSE_HOME", "LIGHTHOUSE_LOG_SOCKET", "LIGHTHOUSE_CONTEXT_SOCKET", "LIGHTHOUSE_AGENT", "LIGHTHOUSE_PLATFORM",
            "LIGHTHOUSE_SUPERVISOR", "LIGHTHOUSE_SUPERVISOR_TOKEN", "LIGHTHOUSE_SUPERVISOR_PID")}
        env.update(PLATFORM_TEST_HOME=home, LIGHTHOUSE_TEST_PYTHON=sys.executable, LIGHTHOUSE_STUB_HARNESS="1",
                   LIGHTHOUSE_APPS_INDEX="", PYTHONPATH=os.pathsep.join([ROOT, env.get("PYTHONPATH", "")]).rstrip(os.pathsep))
        tests = sorted(os.path.join("test", n) for n in os.listdir(os.path.join(PLATFORM, "test")) if n.endswith(".test.ts"))
        if os.environ.get(NODE_RAN) == "1":
            tests = [t for t in tests if GIVES in open(os.path.join(PLATFORM, t), encoding="utf-8").read()]
            self.assertTrue(tests, f"no test file says {GIVES!r}")
        run = subprocess.run([found, "--test", f"--test-timeout={TEST_TIMEOUT_MS}", "--experimental-strip-types",
                              "--no-warnings", *tests], cwd=PLATFORM, env=env, capture_output=True, text=True,
                             timeout=900)
        self.assertEqual(run.returncode, 0, "failed:\n" + failures(run.stdout) + "\n-- its output's end:\n"
                         + run.stdout[-3000:] + run.stderr[-3000:])
        self.assertIn("# fail 0", run.stdout)
        self.assertNotIn("# pass 0\n", run.stdout)


class FailuresTest(unittest.TestCase):
    def test_each_failed_test_is_said_with_its_error(self):
        out = "\n".join(["ok 1 - fine", "# Subtest: a file", "    not ok 3 - stops it past its time", "      ---",
                          "      error: 'Expected values to be strictly equal'", "      ...", "    ok 4 - next",
                          "not ok 2 - test/a.test.ts", "  ---", "  error: 'test failed'", "  ...", *["ok"] * 500])
        said = failures(out)
        self.assertIn("not ok 3 - stops it past its time", said)
        self.assertIn("Expected values to be strictly equal", said)
        self.assertIn("not ok 2 - test/a.test.ts", said)
        self.assertNotIn("ok 4 - next", said)

    def test_the_platform_s_test_script_has_a_timeout(self):
        import json
        with open(os.path.join(PLATFORM, "package.json"), encoding="utf-8") as fh:
            script = json.load(fh)["scripts"]["test"]
        self.assertIn(f"--test-timeout={TEST_TIMEOUT_MS}", script)


class FrameConformanceTest(unittest.TestCase):
    """The conformance suite's scenarios of the parts built so far on the TypeScript platform (its bundle: `node
    build.mjs` builds it with the page): the frame's (15.2: front, gate, link), the installer's (15.9), apps/' (15.5),
    home/'s (15.4), agents/' (15.6), docs/' (15.7) and gateway/'s (15.8)."""

    def check(self, part: str) -> None:
        from platform_conformance.session import compare, platform_named, run
        if not node():
            self.skipTest("no Node 22 on PATH")
        why = platform_named("ts")
        if why:
            self.skipTest(why)
        later: list = []
        diffs = compare(part, run(part, "ts"), not_here_yet=later)
        self.assertFalse(diffs, f"{part}: what the TypeScript platform answers is not what was recorded:\n  "
                         + "\n  ".join(diffs))

    def test_front(self):
        self.check("front")

    def test_gate(self):
        self.check("gate")

    def test_link(self):
        self.check("link")

    def test_installer(self):
        self.check("installer")

    def test_apps(self):
        self.check("apps")

    def test_home(self):
        self.check("home")

    def test_agents(self):
        self.check("agents")

    def test_docs(self):
        self.check("docs")

    def test_gateway(self):
        self.check("gateway")


def _snapshot(text: str):
    """(the script holding a page's data, its data) of a page written by `--out`."""
    import json
    import re
    found = re.search(r"window\.AG_SNAPSHOT = (.*?);</script>", text, re.S)
    assert found, "no data in the page"
    return found.group(0), json.loads(found.group(1).replace("\\u003c", "<"))


class OutTest(unittest.TestCase):
    """`--out FILE` (step 15.10): the page written with its data inside it -- the home's snapshot, every agent over
    time, the avatars as kept, the Sidebar's snapshot build and the page's scripts inside it -- on a test home whose
    services run (a platform on it: `--out` asks the agent service, as a client); lighthouse.db not written. (Until step
    15.12a it was held to the Python server's page, byte for byte but the time it was read.)"""

    def test_the_page_with_its_data(self):
        from platform_conformance.session import Session, platform_named
        from lighthouse.cli import supervised
        if not node():
            self.skipTest("no Node 22 on PATH")
        why = platform_named("ts")
        if why:
            self.skipTest(why)
        with Session("ts") as s:
            s.d.open("notepad", "g", s.work)
            s.http("POST", "/api/saved", {"gatherer": "g", "channel": "c2", "saved": True})
            env = {**os.environ, "LIGHTHOUSE_HOME": s.home}
            db = os.path.join(s.home, "lighthouse.db")
            before = os.stat(db).st_mtime_ns
            out = os.path.join(s.tmp, "ts.html")
            done = subprocess.run([*supervised.ts_command(node()), "--home", s.home, "--out", out, "--no-build"],
                                  env=env, cwd=ROOT, capture_output=True, text=True, timeout=300)
            self.assertEqual(done.returncode, 0, done.stderr)
            self.assertEqual(done.stdout.strip(), f"wrote {out}")
            with open(out, encoding="utf-8") as fh:
                _, got = _snapshot(fh.read())
            self.assertEqual(os.stat(db).st_mtime_ns, before)
            self.assertTrue(got["avatars"] and got["side"] and any(g["agents"] for g in got["home"]["gatherers"]))

if __name__ == "__main__":
    unittest.main()
