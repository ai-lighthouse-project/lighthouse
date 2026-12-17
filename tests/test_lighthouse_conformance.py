"""The conformance check (`python -m lighthouse_app.conformance -- <the app's command>`): the test app, notepad, written with
lighthouse_app, passes each part -- hello, an instance opened, a tool call, a request, a stream both ways, refusals, its
end -- and apps that break the protocol are caught."""

import os
import subprocess
import sys
import tempfile
import textwrap
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import _suite_home  # noqa: E402,F401 - the suite's home, never the user's, before anything reads one
import lighthouse  # noqa: E402,F401 - this checkout's lighthouse_app first (lighthouse/sdk)
from lighthouse_app import conformance  # noqa: E402
from lighthouse_interface.manifest import load  # noqa: E402

NOTEPAD = os.path.join(ROOT, "tests", "apps", "notepad")
LIBRARY = os.path.join(ROOT, "lighthouse", "sdk")
ENV = {**os.environ, "PYTHONPATH": LIBRARY}


class ConformanceTest(unittest.TestCase):
    def test_notepad_conforms(self):
        got = conformance.check([sys.executable, "-m", "notepad.backend"], NOTEPAD, env=ENV)
        self.assertEqual([(name, passed) for name, passed, _ in got],
                         [("hello", True), ("open", True), ("tool add", True), ("request", True), ("stream", True),
                          ("panels", True), ("commands", True), ("refusal", True), ("close", True)], got)

    def test_the_other_test_apps_conform(self):
        for name, tool in (("scribe", "write"), ("shelf", "show")):
            with self.subTest(name):
                folder = os.path.join(ROOT, "tests", "apps", name)
                command = [sys.executable if a == "python" else a for a in load(folder).backend.command]   # its own
                got = conformance.check(command, folder, env=ENV)
                self.assertTrue(all(passed for _, passed, _ in got), got)
                self.assertIn(f"tool {tool}", [n for n, _, _ in got])

    def test_the_command_line(self):
        done = subprocess.run([sys.executable, "-m", "lighthouse_app.conformance", "--app", NOTEPAD, "--",
                               sys.executable, "-m", "notepad.backend"], env=ENV,
                              capture_output=True, text=True, timeout=120)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertIn("ok    hello", done.stdout)
        self.assertTrue(done.stdout.rstrip().endswith("conforms"))
        usage = subprocess.run([sys.executable, "-m", "lighthouse_app.conformance"], env=ENV, capture_output=True,
                               text=True, timeout=60)
        self.assertEqual(usage.returncode, 2)

    def app(self, text: str) -> str:
        folder = tempfile.mkdtemp()
        with open(os.path.join(folder, "app.py"), "w") as fh:
            fh.write(textwrap.dedent(text))
        with open(os.path.join(folder, "app.toml"), "w") as fh:
            fh.write('name = "bad"\nlabel = "Bad"\nversion = "1"\n[backend]\ncommand = ["python", "app.py"]\n')
        return folder

    def test_an_app_that_prints_to_the_protocol_fails_its_hello(self):
        folder = self.app('print("hello there")\nimport time\ntime.sleep(30)\n')
        got = conformance.check([sys.executable, "app.py"], folder, timeout=5, env=ENV)
        self.assertEqual(got[0][:2], ("hello", False))
        self.assertEqual(len(got), 1)

    def test_an_app_that_does_not_end_with_its_input(self):
        folder = self.app('''
            import signal, threading
            from lighthouse_app.app import connect, take_stdio

            r, w = take_stdio()
            connect(lambda lighthouse: None, r, w, "bad")
            threading.Event().wait()                       # never ends, whatever its input does
            ''')
        got = conformance.check([sys.executable, "app.py"], folder, timeout=3, env=ENV)
        self.assertEqual({name: passed for name, passed, _ in got},
                         {"hello": True, "open": True, "tool": True, "request": True, "stream": True,
                          "panels": True, "commands": True, "refusal": True, "close": False})


if __name__ == "__main__":
    unittest.main()
