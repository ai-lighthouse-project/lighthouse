"""Installing apps, as anything outside the platform meets it (DESIGN.md, "Step 15", 15.9: the installer, the
platform's installer/): through a real platform on a test home -- the harness's Platform -- over its routes and the
page's own connection alone. Moved here from test_app_first_run.py and test_platform_app_catalog.py, which ran the
Python server, gone since step 15.12a, in their own process.

    FirstRunTest      a home's first run (first_run.ts; DESIGN.md, "Apps: plan" E): the apps of Lighthouse's index marked
                      `default` installed from git in the background as `lighthouse` starts on a home that never had them
                      -- the index the test's (LIGHTHOUSE_APPS_INDEX), its sources file:// repositories of the test apps,
                      never GitHub: the platform answers at once, each app said installing, then installed or failed
                      with why, a failed one retried; the home's mark written once every default was tried, so one
                      uninstalled after is not installed again
    CatalogTest       the catalog read again each time (an app put there or taken away by hand), an app of the index
                      failed and retried in the background, the refusals
    CommandTest       `lighthouse apps install|update|uninstall|list --all` (lighthouse/cli/apps.py) against the platform:
                      from a folder and from a local git repository (by its URL and by its name in the index), updated
                      to a new commit, uninstalled, asking first unless told yes; run in an agent's shell, waiting for
                      the user's answer

LIGHTHOUSE_FIRST_RUN_CLONES, set to a folder of clones of the apps' repositories (lighthouse-<app>), runs the same first
run on those (`FirstRunOfTheSevenTest`): Lighthouse's own apps installed as a new home installs them, but from those
clones -- never from GitHub. Skipped without it."""

import contextlib
import io
import json
import os
import shutil
import subprocess
import sys
import time
import tomllib
import unittest
import unittest.mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import _suite_home  # noqa: E402,F401 - the suite's home, never the user's, before anything reads one
from lighthouse.testing import HomeBase, Platform, write_app  # noqa: E402
from lighthouse_interface.manifest import load  # noqa: E402

CLONES_ENV = "LIGHTHOUSE_FIRST_RUN_CLONES"
SEVEN = ("browser", "calendar", "docwriter", "files", "latex", "mail", "notes", "paper_news", "slack", "terminal")
MARK = "first_run.json"
INDEX_ENV = "LIGHTHOUSE_APPS_INDEX"        # Lighthouse's index of apps read from this file instead ("": none)
PATH_ENV = "LIGHTHOUSE_APPS_PATH"          # folders apps are found in, besides the home's own
SHIPPED = os.path.join(ROOT, "apps")    # the apps Lighthouse ships, in a checkout
#: Lighthouse's own index of apps (what a home's first run installs, the Apps page lists)
INDEX = os.path.join(ROOT, "lighthouse", "platform", "index.toml")

#: Lighthouse's own apps of the screen's own places (a system slot: Chat's agent pane, the Monitor's overlay,
#: Notifications' corner, Groups' overlay, the Launcher's new tab, the Sidebar's side): the page's,
#: not in the app manager's catalog.
SLOTTED = {"chat", "monitor", "notifications", "groups", "launcher", "sidebar"}

GIT_ENV = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"}

#: An app to install: a tool, a panel.
PAGER = """name = "pager"
label = "Pager"
version = "1"
description = "pages you"
lighthouse = "1.3"
[panel]
entry = "panel/index.html"
[[tools]]
name = "page"
description = "Page the user."
handled_by = "panel"
"""


def git(folder: str, *args: str) -> str:
    got = subprocess.run(["git", "-c", "commit.gpgsign=false", "-c", "init.defaultBranch=main", *args], cwd=folder,
                         env={**os.environ, **GIT_ENV}, check=True, capture_output=True, text=True)
    return got.stdout.strip()


def git_repo(folder: str) -> str:
    """`folder` made a git repository of one commit -> its file:// URL, as Lighthouse's index names an app's."""
    for args in (["init", "-q"], ["add", "."], ["commit", "-qm", "first"]):
        git(folder, *args)
    return "file://" + folder


def shipped() -> list:
    """The names of the apps Lighthouse ships: each a folder of SHIPPED holding an app.toml."""
    return sorted(load(os.path.join(SHIPPED, n)).name for n in os.listdir(SHIPPED)
                  if os.path.isfile(os.path.join(SHIPPED, n, "app.toml")))


def index_entries() -> list:
    """Lighthouse's own index's [[apps]]: each {name, source, default}."""
    with open(INDEX, "rb") as fh:
        return [{"name": e["name"], "source": e["source"], "default": e.get("default") is True}
                for e in tomllib.load(fh).get("apps") or []]


def read_mark(home: str) -> dict:
    try:
        with open(os.path.join(home, MARK), encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return {}


class InstallerBase(HomeBase):
    """A test home, Lighthouse's index the test's (`write_index`), a platform on it (`start`)."""

    def setUp(self):
        super().setUp()
        self.index = os.path.join(self.tmp.name, "index.toml")
        env = unittest.mock.patch.dict(os.environ, {INDEX_ENV: self.index, PATH_ENV: "",
                                                    "PYTHONPATH": ROOT})
        env.start()
        self.addCleanup(env.stop)
        self.d = None

    def write_index(self, entries) -> None:
        with open(self.index, "w") as fh:
            for name, source, default in entries:
                fh.write(f'[[apps]]\nname = "{name}"\nlabel = "{name.title()}"\nsource = "{source}"\n'
                         f'default = {"true" if default else "false"}\n\n')

    def start(self, first_run: bool = False) -> Platform:
        if self.d is not None:
            self.d.close()
        self.d = Platform(first_run=first_run).within(self)
        return self.d

    def catalog(self) -> dict:
        return self.d.get("/api/apps/catalog")

    def installed(self) -> dict:
        return {a["name"]: a for a in self.catalog()["installed"]}

    def call(self, call: str, args=None) -> dict:
        with self.d.system() as s:
            return s.call(call, args or {})

    def settled(self, names, seconds: float = 60.0) -> dict:
        """The catalog once each of `names` is installed, or failed: {name: "installed" | "failed: why"}."""
        end = time.time() + seconds
        while True:
            got = self.catalog()
            out = {a["name"]: "installed" for a in got["installed"]}
            out.update({a["name"]: f"failed: {a['error']}" for a in got["available"] if a["state"] == "failed"})
            if all(n in out for n in names) or time.time() > end:
                return {n: out.get(n, "?") for n in names}
            time.sleep(0.1)


class FirstRunTest(InstallerBase):
    def setUp(self):
        super().setUp()
        repos = os.path.join(self.tmp.name, "repos")
        self.notepad = git_repo(shutil.copytree(os.path.join(ROOT, "tests", "apps", "notepad"),
                                                os.path.join(repos, "lighthouse-notepad")))
        self.shelf = git_repo(shutil.copytree(os.path.join(ROOT, "tests", "apps", "shelf"),
                                              os.path.join(repos, "lighthouse-shelf")))
        self.ghost = os.path.join(repos, "lighthouse-ghost")                     # not there: its clone fails
        self.write_index([("notepad", self.notepad, True), ("shelf", self.shelf, True),
                          ("ghost", "file://" + self.ghost, True), ("extra", self.shelf, False)])

    def test_the_defaults_installed_in_the_background_failures_said_and_retried_and_never_again(self):
        t = time.time()
        self.start(first_run=True)
        self.assertIsInstance(self.d.ask("GET", "/api/apps/catalog")[1], dict)  # usable at once
        self.assertLess(time.time() - t, 30)
        states = {a["name"]: a["state"] for a in self.catalog()["available"]}
        self.assertEqual(states.get("extra"), "")                                # not a default: only listed
        self.assertTrue(set(states) - {"extra"} <= {"notepad", "shelf", "ghost"}, states)
        got = self.settled(["notepad", "shelf", "ghost"])
        self.assertEqual((got["notepad"], got["shelf"]), ("installed", "installed"))
        self.assertTrue(got["ghost"].startswith(f"failed: git couldn't clone file://{self.ghost}")
                        or "no access" in got["ghost"] or "couldn't" in got["ghost"], got["ghost"])
        installed = self.installed()
        self.assertEqual({k: installed["notepad"][k] for k in ("origin", "kind", "source")},
                         {"origin": "home", "kind": "git", "source": self.notepad})
        self.assertEqual(sorted(set(installed) - set(shipped())), ["notepad", "shelf"])
        self.assertEqual({installed[n]["origin"] for n in set(shipped()) - SLOTTED}, {"lighthouse"})
        # the mark: every default tried, written once
        for _ in range(50):
            mark = read_mark(self.home)
            if mark.get("done"):
                break
            time.sleep(0.1)
        self.assertEqual({n: s["state"] for n, s in mark["apps"].items()},
                         {"notepad": "installed", "shelf": "installed", "ghost": "failed"})
        # its data folder: in the home's apps/, made as it first asks for it
        self.assertEqual(installed["notepad"]["data"]["there"], False)
        self.assertEqual(installed["notepad"]["data"]["path"].replace("~", os.path.expanduser("~"), 1),
                         os.path.join(self.home, "apps", "notepad", "data"))
        # the failed one: its repository there now, retried from Settings
        write_app(os.path.dirname(self.ghost), "lighthouse-ghost",
                  'name = "ghost"\nlabel = "Ghost"\nversion = "1"\ndescription = "boo"\n')
        git_repo(self.ghost)
        self.assertEqual(self.call("apps.retry", {"name": "ghost"})["value"]["name"], "ghost")
        self.assertEqual(self.settled(["ghost"]), {"ghost": "installed"})
        for _ in range(50):
            if read_mark(self.home)["apps"]["ghost"]["state"] == "installed":
                break
            time.sleep(0.1)
        self.assertEqual(read_mark(self.home)["apps"]["ghost"]["state"], "installed")
        # uninstalled by the user, then the platform started again: not installed again (its mark)
        self.assertEqual(self.d.ask("POST", "/api/apps/uninstall", {"name": "shelf"})[0], 200)
        self.assertEqual({a["name"]: a["state"] for a in self.catalog()["available"]}, {"shelf": "", "extra": ""})
        self.start(first_run=True)
        time.sleep(1.0)
        got = self.catalog()
        self.assertNotIn("shelf", [a["name"] for a in got["installed"]])
        self.assertEqual({a["name"]: a["state"] for a in got["available"]}, {"shelf": "", "extra": ""})

    def test_a_home_whose_first_run_was_cut_short_tries_again_and_finds_what_is_there(self):
        self.write_index([("notepad", self.notepad, True), ("shelf", self.shelf, True)])
        self.start()                                                            # installed before it was cut short
        staged = self.d.post("/api/apps/stage", {"source": self.notepad})
        self.d.post("/api/apps/install", {"id": staged["id"]})
        self.start(first_run=True)
        self.assertEqual(self.settled(["notepad", "shelf"]), {"notepad": "installed", "shelf": "installed"})
        for _ in range(50):
            if read_mark(self.home).get("done"):
                break
            time.sleep(0.1)
        self.assertEqual({n: s["state"] for n, s in read_mark(self.home)["apps"].items()},
                         {"notepad": "installed", "shelf": "installed"})

    def test_no_index_no_first_run_and_no_mark(self):
        os.environ[INDEX_ENV] = ""                                               # Lighthouse's test harness's
        self.start(first_run=True)
        self.assertEqual(self.catalog()["available"], [])
        time.sleep(0.5)
        self.assertEqual(read_mark(self.home), {})
        self.assertEqual([a["name"] for a in self.catalog()["installed"] if a["origin"] == "home"], [])

    def test_a_platform_of_the_harness_s_makes_none(self):
        self.start()                                                            # (--no-first-run)
        time.sleep(0.5)
        self.assertEqual({a["name"]: a["state"] for a in self.catalog()["available"]},
                         {"notepad": "", "shelf": "", "ghost": "", "extra": ""})
        self.assertEqual(read_mark(self.home), {})


class CatalogTest(InstallerBase):
    def setUp(self):
        super().setUp()
        self.write_index([])
        self.own = os.path.join(self.home, "apps")
        self.src = write_app(os.path.join(self.tmp.name, "src"), "pager", PAGER)
        self.start()

    def test_each_read_finds_what_is_in_the_folders_now_an_app_put_there_by_hand_too(self):
        got = self.catalog()
        self.assertEqual(got["found"], {"added": [], "gone": [], "changed": []})
        write_app(self.own, "pager", PAGER)                                      # copied in by hand, not installed
        got = self.catalog()
        self.assertEqual(got["found"]["added"], ["pager"])
        self.assertEqual(next(a for a in got["installed"] if a["name"] == "pager")["origin"], "home")
        with open(os.path.join(self.own, "pager", "app.toml"), "a") as fh:        # edited by hand
            fh.write('\n[[tools]]\nname = "ring"\ndescription = "Ring."\nhandled_by = "panel"\n')
        self.assertEqual(self.catalog()["found"]["changed"], ["pager"])
        os.remove(os.path.join(self.own, "pager", "app.toml"))                    # and removed by hand
        self.assertEqual(self.catalog()["found"]["gone"], ["pager"])

    def test_an_app_of_the_index_failed_says_why_and_its_retry_installs_it_in_the_background(self):
        src = os.path.join(self.tmp.name, "pager-repo")                         # not there yet: the clone fails
        with open(self.index, "w") as fh:
            fh.write(f'[[apps]]\nname = "pager"\nlabel = "Pager"\ndescription = "pages you"\nsource = "file://{src}"\n'
                     'default = true\n')
        available = lambda: {a["name"]: a for a in self.catalog()["available"]}  # noqa: E731
        self.assertEqual({k: available()["pager"][k] for k in ("origin", "kind", "source", "default", "state")},
                         {"origin": "index", "kind": "git", "source": f"file://{src}", "default": True, "state": ""})

        def settled():
            for _ in range(400):
                a = available().get("pager")
                if a is None or a["state"] in ("", "failed"):
                    return a
                time.sleep(0.05)
            self.fail(available())
        self.assertEqual(self.call("apps.retry", {"name": "pager"})["value"]["name"], "pager")
        failed = settled()
        self.assertEqual(failed["state"], "failed")
        self.assertIn(f"couldn't clone file://{src}", failed["error"])
        self.assertNotIn("pager", self.installed())
        write_app(os.path.dirname(src), "pager-repo", PAGER)                      # its repository there now: retried
        git_repo(src)
        self.call("apps.retry", {"name": "pager"})
        self.assertIsNone(settled())                                            # installed: no longer to install
        self.assertEqual((self.installed()["pager"]["origin"], self.installed()["pager"]["kind"]), ("home", "git"))
        got = self.call("apps.retry", {"name": "nope"})
        self.assertEqual((got["error"], got["message"]), ("invalid", "nope isn't in Lighthouse's index"))

    def test_refused_one_of_lighthouse_s_a_bad_source_and_one_not_installed(self):
        status, said, _ = self.d.ask("POST", "/api/apps/uninstall", {"name": "settings"})
        self.assertEqual(status, 400)
        self.assertIn("comes with Lighthouse", said["error"])
        self.assertEqual((self.installed()["settings"]["origin"], self.installed()["settings"]["tools"]),
                         ("lighthouse", []))
        self.assertEqual(self.d.ask("POST", "/api/apps/uninstall", {"name": "nope"})[0], 400)
        status, got, _ = self.d.ask("POST", "/api/apps/stage", {"source": os.path.join(self.tmp.name, "nowhere")})
        self.assertEqual(status, 400)
        self.assertIn("isn't a folder or a git URL", got["error"])
        self.assertEqual(self.call("apps.updates"), {"value": {}})               # none installed from git
        self.assertEqual(self.d.ask("GET", "/api/apps/updates")[0], 404)         # (Settings' call now, no route)


class CommandTest(InstallerBase):
    """`lighthouse apps` run against the platform, in the user's own terminal (no agent's) unless said."""

    def setUp(self):
        super().setUp()
        self.write_index([])
        self.own = os.path.join(self.home, "apps")
        self.src = write_app(os.path.join(self.tmp.name, "src"), "pager", PAGER)
        self.start()

    def run_cli(self, *args, agent: str = "", wait: float = 0.5):
        from lighthouse.cli import actors as actors_cli
        from lighthouse.cli import apps as apps_cli
        out, err = io.StringIO(), io.StringIO()
        env = {actors_cli.PLATFORM_VAR: self.d.url, **({"LIGHTHOUSE_AGENT": agent} if agent else {})}
        with unittest.mock.patch.dict(os.environ, env), contextlib.redirect_stdout(out), \
                contextlib.redirect_stderr(err), unittest.mock.patch.object(sys.stdin, "isatty", return_value=False), \
                unittest.mock.patch.object(apps_cli, "WAIT", wait), unittest.mock.patch.object(apps_cli, "POLL", 0.1):
            for v in actors_cli.ACTOR_VARS:                                     # the user's own terminal: no agent's
                if not (agent and v == "LIGHTHOUSE_AGENT"):
                    os.environ.pop(v, None)
            code = apps_cli.main(list(args))
        return code, out.getvalue() + err.getvalue()

    def test_installs_lists_updates_and_uninstalls_asking_first_unless_told_yes(self):
        code, said = self.run_cli("install", self.src)                          # no terminal to ask in: not done
        self.assertEqual(code, 1)
        self.assertIn("--yes", said)
        self.assertNotIn("pager", self.installed())
        self.assertEqual(os.listdir(os.path.join(self.own, ".incoming")), [])  # nothing left staged
        code, said = self.run_cli("install", self.src, "--yes")
        self.assertEqual(code, 0, said)
        self.assertIn("pager_page", said)
        self.assertEqual(self.installed()["pager"]["kind"], "folder")
        code, said = self.run_cli("list", "--all")
        self.assertIn("Pager (pager) 1", said)
        code, said = self.run_cli("update", "pager", "--yes")                   # not from git: no update
        self.assertEqual(code, 1)
        self.assertIn("isn't installed from git", said)
        self.assertEqual(self.run_cli("uninstall", "pager", "--yes")[0], 0)
        self.assertNotIn("pager", self.installed())
        self.assertTrue(os.path.isdir(os.path.join(self.own, "pager")) is False
                        or os.listdir(os.path.join(self.own, "pager")) in ([], ["data"]))

    def test_from_a_git_repository_by_its_url_and_its_name_then_updated(self):
        repo = write_app(self.tmp.name, "pager-repo", PAGER)
        url = git_repo(repo)
        code, said = self.run_cli("install", url, "--yes")
        self.assertEqual(code, 0, said)
        first = git(repo, "rev-parse", "HEAD")
        self.assertEqual({k: self.installed()["pager"][k] for k in ("kind", "source", "commit")},
                         {"kind": "git", "source": url, "commit": first})
        code, said = self.run_cli("update", "pager", "--yes")                   # nothing newer
        self.assertEqual(code, 0, said)
        self.assertIn("Pager is up to date.", said)
        with open(os.path.join(repo, "app.toml"), "a") as fh:                    # its next version: a new tool
            fh.write('\n[[tools]]\nname = "ring"\ndescription = "Ring."\nhandled_by = "panel"\n')
        git(repo, "commit", "-qam", "a tool")
        self.assertEqual(self.call("apps.updates"), {"value": {"pager": git(repo, "rev-parse", "HEAD")}})
        code, said = self.run_cli("update", "pager", "--yes")
        self.assertEqual(code, 0, said)
        self.assertIn("a new tool: pager_ring", said)
        self.assertIn("Updated Pager to 1.", said)
        self.assertEqual(self.installed()["pager"]["tools"], ["pager_page", "pager_ring"])
        self.assertEqual(self.call("apps.updates"), {"value": {}})
        self.assertEqual(self.run_cli("uninstall", "pager", "--yes")[0], 0)
        with open(self.index, "w") as fh:                                       # Pager, in Lighthouse's index
            fh.write(f'[[apps]]\nname = "pager"\nlabel = "Pager"\nsource = "{url}"\n')
        self.assertIn("Pager (pager) -- ", self.run_cli("list", "--all")[1].split("Available to install")[1])
        code, said = self.run_cli("install", "pager", "--yes")                  # by its name: the index's
        self.assertEqual(code, 0, said)
        self.assertEqual(self.installed()["pager"]["source"], url)

    def test_run_in_an_agent_s_shell_it_waits_for_the_user(self):
        code, said = self.run_cli("install", self.src, "--yes", agent="c1")    # --yes: only its own question
        self.assertEqual(code, 1)
        self.assertIn("Asked the user to approve this in the platform", said)
        self.assertIn("No answer yet", said)
        self.assertNotIn("pager", self.installed())
        (r,) = self.d.get("/api/apps/requests")["requests"]
        self.assertEqual((r["actor"], r["op"], r["about"]["name"]), ("c1", "install", "pager"))
        got = self.call("apps.decide", {"id": r["id"], "approve": True})["value"]
        self.assertEqual(got["state"], "approved")
        self.assertIn("pager", self.installed())
        self.assertEqual(self.d.get(f"/api/apps/requests/{r['id']}")["state"], "approved")
        code, said = self.run_cli("uninstall", "pager", "--yes", agent="c1", wait=0.5)
        self.assertEqual(code, 1)                                               # not answered in time
        (r,) = self.d.get("/api/apps/requests")["requests"]
        self.assertEqual(self.call("apps.decide", {"id": r["id"], "approve": False})["value"]["state"], "declined")
        self.assertIn("pager", self.installed())                                 # declined: still installed


@unittest.skipUnless(os.environ.get(CLONES_ENV), f"{CLONES_ENV}: a folder of clones of the apps' repositories")
class FirstRunOfTheSevenTest(InstallerBase):
    """The apps of Lighthouse's index (lighthouse/platform/index.toml), installed by a new home's first run from
    clones of their repositories (LIGHTHOUSE_FIRST_RUN_CLONES: lighthouse-<app> each) -- the index's own entries, their
    sources those clones -- and each backend started."""

    def test_the_index_s_apps_are_installed_and_run(self):
        clones = os.path.abspath(os.environ[CLONES_ENV])
        entries = index_entries()
        self.assertEqual(sorted(e["name"] for e in entries if e["default"]), sorted(SEVEN))  # (the rest: on request)
        self.write_index([(e["name"], "file://" + os.path.join(clones, "lighthouse-" + e["name"].replace("_", "-")),
                           e["default"]) for e in entries])
        self.start(first_run=True)
        got = self.settled(SEVEN, seconds=900)
        self.assertEqual(got, {n: "installed" for n in SEVEN})
        installed = self.installed()
        for name in SEVEN:
            with self.subTest(app=name):
                self.assertEqual((installed[name]["origin"], installed[name]["kind"]), ("home", "git"))
                self.assertIsNotNone(self.d.backend_pid(name))                  # its backend starts
        for name in ("docwriter", "slack"):                                     # those with dependencies: a venv
            self.assertTrue(os.path.isfile(os.path.join(self.home, "apps", name, ".venv", "bin", "python")))


if __name__ == "__main__":
    unittest.main()
