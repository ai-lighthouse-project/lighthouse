"""An app's backend as a plain program (galaxia_app's `connect()`, `galaxia.run()`): started by the platform as its
manifest's command says, its prints -- even as it is imported -- the log's, one object for every connect(), its
handlers registered by decorators, served once it runs and until the platform closes the connection, what follows
run() its cleanup; its children inheriting neither the connection nor the platform's mark, and refused as no app of
their own; connect() elsewhere connecting to the Lighthouse it finds, or running without one (step 28); FakeGalaxia given
its setup function, as its program gives it connect()'s object."""

import json
import os
import subprocess
import sys
import tempfile
import textwrap
import time
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import _suite_home  # noqa: E402,F401 - the suite's home, never the user's, before anything reads one
import galaxia  # noqa: E402,F401 - this checkout's galaxia_app first (galaxia/sdk)
from galaxia_app import GalaxiaError, Response, connect  # noqa: E402
from galaxia_app.app import NAME_ENV  # noqa: E402
from galaxia_interface.protocol import GALAXIA, Connection  # noqa: E402
from galaxia_app.testing import FakePlatform, FakeGalaxia, hello  # noqa: E402

LIBRARY = os.path.join(ROOT, "galaxia", "sdk")

TOML = """
name = "plain"
label = "Plain"
version = "1"

[backend]
command = ["python", "-m", "plain"]

[[tools]]
name = "probe"
description = "What it sees."
input_schema = { type = "object", properties = {} }
"""

PROGRAM = '''
import galaxia_app                               # first: the protocol's pipes taken as it is imported
import plain.helper                              # which prints as it is imported (before connect: the log's)
import os, subprocess, sys, threading
from galaxia_app import connect

print("said after the import")


def setup(galaxia):
    @galaxia.tools.handle("probe")
    def probe(here, args, caller):
        child = subprocess.run([sys.executable, "-c", "import galaxia_app\\n"
                                "try:\\n galaxia_app.connect()\\nexcept galaxia_app.GalaxiaError as e:\\n print(e.kind)"],
                               capture_output=True, text=True)
        subprocess.Popen([sys.executable, "-c", "import time; time.sleep(15)"])   # outlives it: inherits nothing
        seen = []
        t = threading.Thread(target=lambda: seen.append(connect()))
        t.start()
        t.join()
        return {"child": child.stdout.strip(), "same": seen[0] is galaxia and connect() is galaxia,
                "mark": os.environ.get("GALAXIA_APP"), "label": galaxia.label}

    @galaxia.instances.on_open
    def opened(here, args):
        return {"title": "plain"}


if __name__ == "__main__":
    galaxia = connect()
    setup(galaxia)
    galaxia.run()
    with open(os.path.join(os.environ["PLAIN_DONE"], "after"), "w") as fh:   # what follows run(): its cleanup
        fh.write("cleaned up")
'''


class ProgramTest(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.mkdtemp()
        os.makedirs(os.path.join(self.folder, "plain"))
        with open(os.path.join(self.folder, "plain", "__init__.py"), "w"):
            pass
        with open(os.path.join(self.folder, "plain", "helper.py"), "w") as fh:
            fh.write('print("said as it was imported")\n')
        with open(os.path.join(self.folder, "plain", "__main__.py"), "w") as fh:
            fh.write(textwrap.dedent(PROGRAM))
        with open(os.path.join(self.folder, "app.toml"), "w") as fh:
            fh.write(TOML)
        self.log = os.path.join(self.folder, "log")

    def start(self):
        """The program started as the platform starts an app's: in its folder, marked, its pipes the protocol's."""
        env = {**os.environ, "PYTHONPATH": LIBRARY, NAME_ENV: "plain", "PLAIN_DONE": self.folder}
        with open(self.log, "wb") as log:
            self.proc = subprocess.Popen([sys.executable, "-m", "plain"], cwd=self.folder, env=env,
                                         stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=log)
        self.addCleanup(self._end)
        from galaxia_interface.manifest import load
        self.dash = FakePlatform("plain", load(self.folder))
        self.conn = Connection(self.proc.stdout, self.proc.stdin, GALAXIA, serve=self.dash.serve, name="test")
        self.dash.conn = self.conn
        self.conn.exchange({**hello(), "label": "Plain"}, first=False)
        self.conn.start()

    def _end(self):
        if self.proc.poll() is None:
            self.proc.kill()
            self.proc.wait()

    def test_a_plain_program_connected_served_and_cleaned_up(self):
        self.start()
        inst = self.dash.open(folder=self.folder)
        self.assertEqual(inst.title, "plain")                              # its handler: registered by a decorator
        got = self.conn.request("tool", {"instance": inst.to_dict(), "tool": "probe", "args": {}, "caller": {}}, 30)
        said = json.loads(got["content"][0]["text"])
        self.assertEqual(said, {"child": "not_started", "same": True, "mark": None, "label": "Plain"})
        began = time.time()
        self.conn.close()                                                  # the platform gone: run() returns
        self.assertEqual(self.proc.wait(10), 0)
        self.assertLess(time.time() - began, 8)                            # its child kept no pipe of the protocol's
        with open(os.path.join(self.folder, "after")) as fh:
            self.assertEqual(fh.read(), "cleaned up")
        with open(self.log) as fh:
            log = fh.read()
        self.assertIn("said as it was imported", log)
        self.assertIn("said after the import", log)

    def test_connect_where_galaxia_did_not_start_it(self):
        """(step 28) A process Lighthouse did not start connects to the Lighthouse it finds -- none here (a home with no
        platform): it runs without one, its calls failing Gone ("not connected"), until it closes; a child of an app's
        process is still refused, being no app of its own -- unless its manifest is another app's."""
        self.assertNotIn(NAME_ENV, os.environ)
        home = tempfile.mkdtemp()
        env = {**os.environ, "PYTHONPATH": LIBRARY, "GALAXIA_HOME": home}
        env.pop("GALAXIA_URL", None)
        env.pop("GALAXIA_APP_PARENT", None)
        script = ("from galaxia_app import Gone, connect\n"
                  "g = connect()\n"
                  "print(g.app, g.connected)\n"
                  "try:\n g.instances.list()\nexcept Gone as e:\n print('gone:', e)\n"
                  "g.close()\ng.run()\nprint('closed')\n")
        done = subprocess.run([sys.executable, "-c", script], cwd=self.folder, capture_output=True, text=True,
                              env=env, timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(done.stdout.splitlines(), ["plain False", "gone: instances.list: not connected", "closed"])
        self.assertIn("no Lighthouse found", done.stderr)
        child = subprocess.run([sys.executable, "-c", "import galaxia_app\ntry:\n galaxia_app.connect()\n"
                                "except galaxia_app.GalaxiaError as e:\n print(e.kind)"],
                               cwd=self.folder, capture_output=True, text=True, timeout=60,
                               env={**env, "GALAXIA_APP_PARENT": "plain"})
        self.assertEqual(child.stdout.strip(), "not_started")         # (its manifest its parent's)
        nowhere = tempfile.mkdtemp()
        child = subprocess.run([sys.executable, "-c", "import galaxia_app\ntry:\n galaxia_app.connect()\n"
                                "except galaxia_app.GalaxiaError as e:\n print(e.kind)"],
                               cwd=nowhere, capture_output=True, text=True, timeout=60,
                               env={**env, "GALAXIA_APP_PARENT": "terminal"})
        self.assertEqual(child.stdout.strip(), "not_started")         # (no manifest of its own: a helper)
        other = subprocess.run([sys.executable, "-c", script], cwd=self.folder, capture_output=True, text=True,
                               timeout=60, env={**env, "GALAXIA_APP_PARENT": "terminal"})
        self.assertEqual(other.returncode, 0, other.stderr)                # another app's, run from the Terminal's
        self.assertEqual(other.stdout.splitlines()[0], "plain False")      # shell: connects as itself


def setup(galaxia):
    """A setup function, as an app's program gives it connect()'s object: its handlers registered by decorators."""
    kept = []

    @galaxia.tools.handle("probe")
    def probe(here, args, caller):
        kept.append(caller.channel)
        return {"kept": kept}

    @galaxia.requests.get("kept")
    def listed(here, query):
        return {"kept": kept}

    @galaxia.requests.route("DELETE", "kept/<n>")
    def drop(here, body, n):
        del kept[int(n)]
        return {"kept": kept}

    @galaxia.agents.on_attached
    def attached(here, channel):
        here.panels.tell({"attached": channel})

    @galaxia.schedules.on("tidy")
    def tidy(due):
        kept.clear()


class FakeSetupTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.mkdtemp()
        with open(os.path.join(folder, "app.toml"), "w") as fh:
            fh.write(TOML.replace('[[tools]]', '[[schedules]]\nname = "tidy"\nevery = "1h"\n\n[[tools]]'))
        self.fake = FakeGalaxia(setup, folder=folder)
        self.addCleanup(self.fake.close)
        self.inst = self.fake.open()

    def test_a_setup_function_s_handlers(self):
        self.assertEqual(self.fake.galaxia.app, "plain")
        self.fake.attach(self.inst, "c1")
        self.assertEqual(self.fake.told[-1], (self.inst.id, {"attached": "c1"}))
        self.assertEqual(json.loads(self.fake.text(self.inst, "probe", {}, "c1")), {"kept": ["c1"]})
        self.fake.tool(self.inst, "probe", {}, "c2")
        self.assertEqual(self.fake.request(self.inst, "GET", "kept").json(), {"kept": ["c1", "c2"]})
        self.assertEqual(self.fake.request(self.inst, "DELETE", "kept/0").json(), {"kept": ["c2"]})
        self.fake.scheduled("tidy")
        self.assertEqual(self.fake.request(self.inst, "GET", "kept").json(), {"kept": []})
        self.fake.detach(self.inst, "c1")
        self.assertEqual(Response.json({"x": 1}).json(), {"x": 1})        # a Response read as JSON


if __name__ == "__main__":
    unittest.main()
