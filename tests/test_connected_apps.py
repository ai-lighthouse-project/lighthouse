"""Connected apps (DESIGN.md, "Step 28"; the interface's README, "A connected app"): a process Lighthouse did not start
connects to a platform on a test home -- the address it is given -- saying who it is in its hello; its instance opened
in the group it names, its `open` handler asked; its tool called as an agent's call is, through the platform; gone, its
instance stays open and its tool answers that it isn't running; started again, it finds the same instance. And one
whose hello carries an installed app's name is refused, saying so. The same of an app in TypeScript (@lighthouse/app),
which finds Lighthouse by its home's address and, the platform started again on another port, finds it again. (C4b) One
with a [panel]: shown at an origin of its own as an installed app's panel is, its files asked of it -- none outside its
panel's folder, in either library -- and, gone, its origin saying it isn't running."""

import http.client
import json
import os
import shutil
import subprocess
import sys
import tempfile
import textwrap
import time
import unittest
from urllib.parse import urlsplit

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import _suite_home  # noqa: E402,F401 - the suite's home, never the user's, before anything reads one
from lighthouse.testing import HomeBase, Platform  # noqa: E402

LIBRARY = os.path.join(ROOT, "lighthouse", "sdk")
TS_LIBRARY = os.path.join(ROOT, "frontend", "packages", "app", "src", "index.ts")
NODE = shutil.which("node")

TOML = """
name = "memo"
label = "Memo"
version = "1"
description = "lines an agent keeps"
instances = "one"
lighthouse = "1.7"

[[schedules]]
name = "tidy"
every = "1h"

[[tools]]
name = "echo"
description = "Its text, back, with who it was."
input_schema = { type = "object", properties = { text = { type = "string" } } }
"""

APP = '''
import os, sys
from lighthouse_app import connect

lighthouse = connect(url=os.environ["MEMO_URL"], group="g")

@lighthouse.instances.on_open
def opened(here, args):
    return {"title": "memo of " + here.instance.gatherer}

@lighthouse.tools.handle("echo")
def echo(here, args, caller):
    return "echo " + str(args.get("text")) + " (pid " + str(os.getpid()) + ")"

print("ready", flush=True)
lighthouse.run()
'''

WINDOWED = '''
import os
from lighthouse_app import connect

# (no MEMO_URL when Lighthouse starts it again: its LIGHTHOUSE_URL, then)
lighthouse = connect(url=os.environ.get("MEMO_URL"), group="g", window={"url": "memo://show"}, launch=True)

@lighthouse.instances.on_show
def show(here, link):
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "shown"), "a") as fh:
        fh.write(str(os.getpid()) + " " + link + "\\n")

@lighthouse.tools.handle("echo")
def echo(here, args, caller):
    return "echo " + str(args.get("text"))

lighthouse.run()
'''

TS_APP = '''
import { connect } from "%s";

// (no url: the home's run/address.json, read again each time it connects)
const lighthouse = await connect({ group: "g" });

lighthouse.instances.onOpen((here) => ({ title: "ts memo of " + here.instance.gatherer }));

lighthouse.tools.handle("echo", (here, args) => "ts echo " + String(args.text) + " (pid " + process.pid + ")");

console.log("ready", lighthouse.connected);
await lighthouse.run();
''' % TS_LIBRARY


class ConnectedAppTest(HomeBase):
    def setUp(self):
        super().setUp()
        self.folder = tempfile.mkdtemp()
        with open(os.path.join(self.folder, "app.toml"), "w") as fh:
            fh.write(TOML)
        with open(os.path.join(self.folder, "memo_app.py"), "w") as fh:
            fh.write(textwrap.dedent(APP))
        with open(os.path.join(self.folder, "memo_win.py"), "w") as fh:
            fh.write(textwrap.dedent(WINDOWED))
        with open(os.path.join(self.folder, "memo_app.mts"), "w") as fh:
            fh.write(TS_APP)
        self.d = Platform().within(self)
        self.procs = []
        self.addCleanup(self._end)

    def _end(self):
        for p in self.procs:
            if p.poll() is None:
                p.kill()
                p.wait()
            for f in (p.stdout, p.stderr):
                if f is not None:
                    f.close()

    def app(self, folder=None, script="memo_app.py", **more):
        """The app started as a user would start it: a program of its own, in its folder, given the platform's
        address; no mark of Lighthouse's. `more`: its environment's besides."""
        env = {k: v for k, v in os.environ.items()
               if k not in ("LIGHTHOUSE_APP", "LIGHTHOUSE_APP_PARENT", "LIGHTHOUSE_URL", "LIGHTHOUSE_PLACE")}
        env.update({"PYTHONPATH": LIBRARY, "MEMO_URL": self.d.url, **more})
        argv = ([NODE, "--experimental-strip-types", "--no-warnings", script] if script.endswith(".mts")
                else [sys.executable, script])
        p = subprocess.Popen(argv, cwd=folder or self.folder, env=env,
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        self.procs.append(p)
        return p

    def instance(self, wait=20.0):
        end = time.time() + wait
        while time.time() < end:
            got = self.d.instances("g", "memo")
            if got:
                return got[0]
            time.sleep(0.1)
        self.fail("the connected app's instance was not opened")

    def echo(self, inst, text):
        got = self.d.tool("memo", inst, "echo", {"text": text}, caller=None)
        return got["content"][0]["text"], bool(got.get("isError"))

    def test_connected_called_gone_and_back(self):
        p = self.app()
        inst = self.instance()
        self.assertEqual(inst.title, "memo of g")                          # its open handler asked
        said, error = self.echo(inst, "hi")
        self.assertFalse(error, said)
        self.assertEqual(said, f"echo hi (pid {p.pid})")

        p.kill()                                                           # gone: its instance stays, its tool says so
        p.wait()
        end = time.time() + 10
        while True:
            said, error = self.echo(inst, "anyone?")
            if error or time.time() > end:
                break
            time.sleep(0.1)
        self.assertTrue(error)
        self.assertIn("Memo isn't running", said)
        self.assertEqual([i.id for i in self.d.instances("g", "memo")], [inst.id])

        q = self.app()                                                     # back: the same instance
        end = time.time() + 20
        while True:
            said, error = self.echo(inst, "again")
            if not error or time.time() > end:
                break
            time.sleep(0.2)
        self.assertEqual(said, f"echo again (pid {q.pid})")
        self.assertEqual([i.id for i in self.d.instances("g", "memo")], [inst.id])

    @unittest.skipUnless(NODE, "no node on PATH")
    def test_an_app_in_typescript_finds_lighthouse_again(self):
        self.d.close()                                                     # (a platform keeping run/address.json,
        self.d = Platform(live_updates=True).within(self)                  # as the user's does)
        p = self.app(script="memo_app.mts")
        inst = self.instance()
        self.assertEqual(inst.title, "ts memo of g")                       # its onOpen asked
        said, error = self.echo(inst, "hi")
        self.assertFalse(error, said)
        self.assertEqual(said, f"ts echo hi (pid {p.pid})")
        before = self.d.port

        self.d.close()                                                     # the platform gone, the app not
        self.d = Platform(live_updates=True).within(self)
        self.assertNotEqual(self.d.port, before)                           # (another port: found by the address)
        end = time.time() + 40                                             # (its library tries again, backing off)
        while True:
            said, error = self.echo(inst, "again")
            if not error or time.time() > end:
                break
            time.sleep(0.3)
        self.assertEqual(said, f"ts echo again (pid {p.pid})", self._said(p))
        self.assertEqual([i.id for i in self.d.instances("g", "memo")], [inst.id])
        self.assertIsNone(p.poll())

    def _said(self, p):
        if p.poll() is None:
            return "(still running)"
        return p.stderr.read()[-2000:]

    def test_listed_with_the_apps_and_forgotten(self):
        """The Apps page's catalog lists it as connected, running or not; uninstalling it while it runs is refused (it
        would connect again at once); once it isn't, uninstalling forgets it: its window closed, its tools gone."""
        p = self.app()
        inst = self.instance()
        memo = next(a for a in self.d.get("/api/apps/catalog")["installed"] if a["name"] == "memo")
        self.assertEqual((memo["origin"], memo["running"], memo["tools"]), ("connected", True, ["memo_echo"]))
        status, got, _ = self.d.ask("POST", "/api/apps/uninstall", {"name": "memo"})
        self.assertEqual(status, 400)
        self.assertIn("Memo is running: stop it first", str(got))

        p.kill()
        p.wait()
        end = time.time() + 10
        while time.time() < end:
            memo = next(a for a in self.d.get("/api/apps/catalog")["installed"] if a["name"] == "memo")
            if not memo["running"]:
                break
            time.sleep(0.1)
        self.assertFalse(memo["running"])
        status, got, _ = self.d.ask("POST", "/api/apps/uninstall", {"name": "memo"})
        self.assertEqual((status, got), (200, {"name": "memo", "how": "connected"}))
        self.assertEqual([a["name"] for a in self.d.get("/api/apps/catalog")["installed"] if a["name"] == "memo"], [])
        self.assertEqual(self.d.instances("g", "memo"), [])
        status, got, _ = self.d.ask("POST", "/api/apps/uninstall", {"name": "memo"})
        self.assertEqual(status, 400)                                       # (forgotten: none of that name now)
        self.assertNotEqual(inst.id, "")

    def filed(self, inst):
        """The path of the folder its window is filed in, in group g ("": the group's top)."""
        with self.d.system() as page:                                       # (the list's tree: apps.list's)
            got = page.value("apps.list", {"group": "g"})
        nodes = {n["id"]: n for n in got["nodes"]}
        at, path = got["items"].get("app:" + inst.id), []
        while at and nodes.get(at, {}).get("kind") == "folder":
            path.insert(0, nodes[at]["name"])
            at = nodes[at].get("parent")
        return "/".join(path)

    def test_filed_where_it_asks_as_it_first_opens(self):
        """Its hello's `place` (LIGHTHOUSE_PLACE here): its window filed in that folder, made, as it first opens -- and
        not again: started again asking another, it stays where it is (where the user may have put it)."""
        p = self.app(LIGHTHOUSE_PLACE="Feeds/News")
        inst = self.instance()
        end = time.time() + 10
        while self.filed(inst) != "Feeds/News" and time.time() < end:
            time.sleep(0.1)
        self.assertEqual(self.filed(inst), "Feeds/News")
        p.kill()
        p.wait()
        self.app(LIGHTHOUSE_PLACE="Elsewhere")
        end = time.time() + 10
        while time.time() < end:                                            # (connected again: its tool answers)
            said, error = self.echo(inst, "back")
            if not error:
                break
            time.sleep(0.2)
        self.assertFalse(error)
        self.assertEqual(self.filed(inst), "Feeds/News")

    def test_its_schedules_its_own(self):
        """A connected app keeps its own time (lighthouse_app's clock.py): the platform's schedules pass it over."""
        self.app()
        self.instance()
        sched = self.d.schedules()
        sched.tick(sched.now() + 2 * 3600)
        self.assertEqual([k for k in sched.state if k.startswith("memo/")], [])

    def shown(self):
        try:
            with open(os.path.join(self.folder, "shown")) as fh:
                return fh.read().split("\n")[:-1]
        except FileNotFoundError:
            return []

    def test_shown_and_started_by_its_launch(self):
        """apps.show: a connected app with a window of its own has its `show` handler asked, at the link, and its window
        ({pid, url}) said for the page to bring forward; not running, it is started by its launch (its hello's: as it
        was started, its PYTHONPATH kept) through the supervisor, waited for, then shown."""
        p = self.app(script="memo_win.py")
        inst = self.instance()
        with self.d.system() as page:
            got = page.value("apps.show", {"group": "g", "id": inst.id, "link": "ag://memo/x"})
        self.assertEqual((got["shown"], got["started"]), (True, False))
        self.assertEqual(got["window"], {"pid": p.pid, "url": "memo://show"})
        self.assertEqual(self.shown(), [f"{p.pid} ag://memo/x"])

        p.kill()
        p.wait()
        end = time.time() + 10
        while time.time() < end and not self.echo(inst, "anyone?")[1]:
            time.sleep(0.1)
        with self.d.system() as page:
            got = page.value("apps.show", {"group": "g", "id": inst.id})
        self.assertEqual((got["shown"], got["started"]), (True, True), got)
        pid = got["window"]["pid"]
        self.addCleanup(lambda: _kill(pid))
        self.assertNotEqual(pid, p.pid)
        self.assertEqual(self.shown()[-1], f"{pid} ")
        self.assertEqual(self.echo(inst, "again"), ("echo again", False))

    def test_its_panel_shown_as_an_installed_app_s(self):
        """(C4b) A connected app with a [panel] has an origin as an installed app has: its panel's files asked of its
        process -- none outside its panel's folder, a link out included -- the kit the platform's; gone, its origin
        says it isn't running."""
        panel = os.path.join(self.folder, "panel")
        os.makedirs(panel)
        with open(os.path.join(panel, "index.html"), "w") as fh:
            fh.write("<p>memo's panel</p>")
        os.symlink(os.path.join(self.folder, "app.toml"), os.path.join(panel, "out.toml"))
        with open(os.path.join(self.folder, "app.toml"), "a") as fh:
            fh.write('\n[panel]\nentry = "panel/index.html"\n')
        ports_file = os.path.join(self.d.home, "app_ports.json")             # an app named memo uninstalled earlier:
        with open(ports_file) as fh:                                         # its port's line kept, as the platform
            kept = json.load(fh)                                             # keeps it (app_ports.ts)
        with open(ports_file, "w") as fh:
            json.dump({**kept, "memo": 1}, fh)
        p = self.app()
        inst = self.instance()
        memo = next(a for a in self.d.get("/api/apps?gatherer=g")["apps"] if a["name"] == "memo")
        self.assertTrue(memo["origin"], memo)
        port = urlsplit(memo["origin"]).port
        with open(ports_file) as fh:                                         # its own port, under its own key: never
            kept = json.load(fh)                                             # the uninstalled app's (its storage)
        self.assertEqual((kept["memo"], kept["connected:memo"]), (1, port))
        self.assertNotEqual(port, 1)

        def get(path):
            c = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
            try:
                c.request("GET", path, headers={"Host": f"127.0.0.1:{port}"})
                r = c.getresponse()
                return r.status, r.getheader("Content-Type"), r.read()
            finally:
                c.close()

        self.assertEqual(get("/"), (200, "text/html; charset=utf-8", b"<p>memo's panel</p>"))
        self.assertEqual(get("/index.html")[2], b"<p>memo's panel</p>")
        for outside in ("/out.toml", "/../app.toml", "/%2e%2e/app.toml", "/../memo_app.py"):
            self.assertEqual(get(outside)[0], 404, outside)
        self.assertEqual(get("/_lighthouse/lighthouse.js")[0], 200)              # the kit: the platform's
        from lighthouse.testing.panel import Panel
        with Panel(self.d, "memo", inst) as panel:                         # its panel's own socket, as an installed
            self.assertTrue(panel.id, panel.hello)                         # app's panel's
            self.assertNotIn("refused", panel.hello["hello"])

        p.kill()                                                           # gone: its origin says so
        p.wait()
        end = time.time() + 10
        while get("/")[0] != 503 and time.time() < end:
            time.sleep(0.1)
        status, _, body = get("/")
        self.assertEqual(status, 503)
        self.assertIn(b"Memo isn't running", body)

    def test_an_installed_app_s_name_refused(self):
        other = tempfile.mkdtemp()
        with open(os.path.join(other, "app.toml"), "w") as fh:
            fh.write(TOML.replace('name = "memo"', 'name = "notes"'))
        with open(os.path.join(other, "memo_app.py"), "w") as fh:
            fh.write(textwrap.dedent(APP))
        self.d.close()
        installed = tempfile.mkdtemp()
        with open(os.path.join(installed, "app.toml"), "w") as fh:
            fh.write('name = "notes"\nlabel = "Notes"\nversion = "1"\n')
        self.d = Platform(apps=[installed]).within(self)
        p = self.app(other)
        try:
            _, err = p.communicate(timeout=30)                             # refused: it stops trying
        except subprocess.TimeoutExpired:
            p.kill()
            _, err = p.communicate()
            self.fail(f"it went on after being refused: {err}")
        self.assertIn("an app named notes is installed here", err)


class PanelFileTest(unittest.TestCase):
    """(C4b) lighthouse_app's answer to `panel_file` (dial.panel_file): its entry at `/`, a file of its panel's folder --
    and nothing outside that folder: no `..`, no absolute path, no link out."""

    def test_held_to_its_panel_s_folder(self):
        sys.path.insert(0, LIBRARY)
        from lighthouse_app import dial
        folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, folder, True)
        os.makedirs(os.path.join(folder, "panel", "dist", "assets"))
        with open(os.path.join(folder, "panel", "dist", "index.html"), "w") as fh:
            fh.write("<p>memo</p>")
        with open(os.path.join(folder, "secret"), "w") as fh:
            fh.write("not the panel's")
        os.symlink(os.path.join(folder, "secret"), os.path.join(folder, "panel", "dist", "out"))
        data = {"name": "memo", "panel": {"entry": "panel/dist/index.html"}}
        got = dial.panel_file(folder, data, "/")
        self.assertEqual((got["status"], got["headers"]["Content-Type"], got["body"]),
                         (200, "text/html; charset=utf-8", b"<p>memo</p>"))
        self.assertEqual(dial.panel_file(folder, data, "/assets/../index.html")["status"], 200)
        for outside in ("/../../secret", "/../../app.toml", folder + "/secret", "//etc/passwd", "\\..\\..\\secret",
                        "/out", "/assets"):
            self.assertEqual(dial.panel_file(folder, data, outside)["status"], 404, outside)
        self.assertEqual(dial.panel_file(folder, {"name": "memo"}, "/")["status"], 404)       # (no panel)


def _kill(pid):
    try:
        os.kill(pid, 9)
    except OSError:
        pass


if __name__ == "__main__":
    unittest.main()
