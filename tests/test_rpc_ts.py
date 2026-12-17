"""The request protocol's TypeScript client (lighthouse/utils/rpc/client.ts) and the echo interface's generated one,
against a Python server of the test's: tests/rpc_echo/client.test.ts in Node's own test runner, its types stripped, as
the TypeScript plugins' tests run (.github/workflows/tests.yml). Skipped where no Node 22 is on PATH."""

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
from lighthouse.utils import rpc  # noqa: E402
from rpc_echo.service import INTERFACE, Echo  # noqa: E402


def node() -> str:
    found = shutil.which("node") or ("/opt/homebrew/bin/node" if os.path.exists("/opt/homebrew/bin/node") else "")
    if not found:
        return ""
    version = subprocess.run([found, "--version"], capture_output=True, text=True).stdout
    major = re.match(r"v(\d+)", version)
    return found if major and int(major.group(1)) >= 22 else ""


class TypeScriptClientTest(unittest.TestCase):
    def test_the_typescript_client_against_a_python_server(self):
        found = node()
        if not found:
            self.skipTest("no Node 22 on PATH")
        tmp = tempfile.mkdtemp(prefix="rpc-ts-")
        self.addCleanup(shutil.rmtree, tmp, True)
        path = os.path.join(tmp, "s.sock")
        server = rpc.serve(path, INTERFACE, Echo(), check_answers=True)
        self.addCleanup(server.stop, 0.5)
        run = subprocess.run([found, "--test", "--experimental-strip-types", "--no-warnings",
                              os.path.join(TESTS, "rpc_echo", "client.test.ts")], cwd=ROOT,
                             env=dict(os.environ, RPC_ECHO_SOCKET=path), capture_output=True, text=True, timeout=300)
        self.assertEqual(run.returncode, 0, run.stdout[-4000:] + run.stderr[-2000:])
        self.assertIn("# pass 9", run.stdout)


if __name__ == "__main__":
    unittest.main()
