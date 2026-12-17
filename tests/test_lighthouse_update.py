"""`lighthouse update` (lighthouse/cli/update.py): its plan on a repository of the test's own -- what changes, which of the
home's services restart by the map of parts, a full restart for the supervisor's code, each refusal -- the go-live
check's plan read, the progress kept, and an update whose build fails put back as it was."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import unittest.mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import _suite_home  # noqa: E402,F401 - the suite's home, never the user's, before anything reads one
from lighthouse.cli import update  # noqa: E402
from lighthouse.core import home as homes  # noqa: E402

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ENV = {k: v for k, v in os.environ.items() if not k.startswith(("LIGHTHOUSE_", "AG_")) and k != "PYTHONPATH"}


def sh(cwd, *argv):
    return subprocess.run(argv, cwd=cwd, check=True, capture_output=True, text=True, env=ENV).stdout.strip()


class Repos:
    """An upstream repository and a checkout of it a commit behind, with Lighthouse's own map of parts in both."""

    def __init__(self, base: str):
        self.upstream = os.path.join(base, "upstream")
        self.checkout = os.path.join(base, "checkout")
        os.makedirs(self.upstream)
        sh(self.upstream, "git", "init", "-q", "-b", "main")
        for k, v in (("user.name", "t"), ("user.email", "t@t")):
            sh(self.upstream, "git", "config", k, v)
        os.makedirs(os.path.join(self.upstream, "tests", "selection"))
        for f in ("model.py", "parts.toml"):
            shutil.copy(os.path.join(REPO, "tests", "selection", f), os.path.join(self.upstream, "tests", "selection"))
        self.write("lighthouse/core/machines/service.py", "# 1\n")
        self.write("build.mjs", "process.exit(0)\n")
        self.first = self.commit("first")

    def write(self, path: str, text: str, where: str = "") -> None:
        full = os.path.join(where or self.upstream, path)
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, "w", encoding="utf-8") as fh:
            fh.write(text)

    def commit(self, message: str) -> str:
        sh(self.upstream, "git", "add", "-A")
        sh(self.upstream, "git", "commit", "-q", "-m", message)
        return sh(self.upstream, "git", "rev-parse", "HEAD")

    def clone(self) -> None:
        sh(os.path.dirname(self.checkout), "git", "clone", "-q", self.upstream, self.checkout)
        os.makedirs(os.path.join(self.checkout, "node_modules"))


@unittest.mock.patch.object(update, "node_version", lambda: ("v22.20.0", True))
class PlanTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = os.path.realpath(self.tmp.name)
        self.home = os.path.join(base, "home")
        os.makedirs(self.home)
        self.r = Repos(base)
        self.r.clone()

    def tearDown(self):
        self.tmp.cleanup()

    def plan(self, **kw):
        return update.plan(self.home, self.r.checkout, **kw)

    def test_up_to_date(self):
        p = self.plan()
        self.assertTrue(p["up_to_date"])
        self.assertIsNone(p["why_not"])
        self.assertEqual(p["live"]["commit"], self.r.first)

    def test_a_machines_change_restarts_the_machines_service_and_the_platform(self):
        self.r.write("lighthouse/core/machines/service.py", "# 2\n")
        second = self.r.commit("machines: a change")
        p = self.plan()
        self.assertTrue(p["can"], p["why_not"])
        self.assertEqual(p["target"]["commit"], second)
        self.assertEqual([c["subject"] for c in p["changes"]], ["machines: a change"])
        self.assertEqual([r["name"] for r in p["restarts"]], ["machines", "web"])
        self.assertIsNone(p["full"])
        self.assertEqual(p["files"], 1)
        self.assertEqual(p["install"], {"python": False, "packages": False})

    def test_the_desktop_app_built_again_where_it_is_used_here(self):
        self.r.write("frontend/desktop/src/main.ts", "// 2\n")
        self.r.write("frontend/desktop/test/main.test.ts", "// 2\n")
        self.r.commit("desktop: a change")
        p = self.plan()
        self.assertTrue(p["can"], p["why_not"])
        self.assertIsNone(p["desktop"])  # (no build of it in this checkout: a server's home, say)
        self.assertNotIn("desktop", [r["name"] for r in p["restarts"]])
        os.makedirs(os.path.join(self.r.checkout, "frontend", "desktop", "dist"))
        p = self.plan()
        self.assertEqual(p["desktop"]["why"], "frontend/desktop/src/main.ts")
        self.assertEqual(p["desktop"]["label"], "the desktop app")
        self.assertIn("relaunches", p["desktop"]["closes"])
        self.assertNotIn("desktop", [r["name"] for r in p["restarts"]])  # (no service: no `lighthouse restart` of it)
        self.assertIn("the desktop app is built again (frontend/desktop/src/main.ts)", update.said(p))

    def test_the_desktop_apps_tests_alone_build_nothing(self):
        os.makedirs(os.path.join(self.r.checkout, "frontend", "desktop", "dist"))
        self.r.write("frontend/desktop/test/main.test.ts", "// 2\n")
        self.r.write("frontend/desktop/e2e/app.spec.ts", "// 2\n")
        self.r.commit("desktop: its tests")
        self.assertIsNone(self.plan()["desktop"])

    def test_the_supervisors_code_is_a_full_restart(self):
        self.r.write("lighthouse/core/supervisor/supervisor.py", "# 2\n")
        self.r.commit("supervisor")
        p = self.plan()
        self.assertTrue(p["can"])
        self.assertEqual(p["full"]["why"], "lighthouse/core/supervisor/supervisor.py")
        self.assertIn("Every agent ends", p["full"]["closes"])

    def test_a_full_restart_names_every_other_instance_here_whose_agents_end(self):
        """(step 43, I6) A full restart on an instance: the other instances of its server here, running from this
        checkout, are named in what it closes -- their agents end too; one of another checkout is listed, not ended."""
        self.r.write("lighthouse/core/supervisor/supervisor.py", "# 2\n")
        self.r.commit("supervisor")
        homes.point_data(self.home, os.path.join(os.path.dirname(self.home), "home-server"))
        listed = [{"id": "b", "name": "b", "home": "/h/b", "running": True, "checkout": self.r.checkout, "same": True},
                  {"id": "c", "name": "c", "home": "/h/c", "running": True, "checkout": "/other", "same": False}]
        with unittest.mock.patch.object(update, "instances_plan", lambda home, repo: listed):
            p = self.plan()
        self.assertTrue(p["can"], p["why_not"])
        self.assertEqual(p["full"]["instances"], ["b"])
        self.assertIn("and on b too, the other Lighthouse instance of this server here", p["full"]["closes"])
        said = update.said(p)
        self.assertIn("the instance b here: stopped and started again too -- every agent of it ends", said)
        self.assertIn("the instance c here runs from /other: not restarted (its own update's); its server stops", said)

    def test_an_instances_log_service_and_db_watch_restart_on_its_server(self):
        """(DESIGN.md, step 42) On an instance, the restarts of its server's services name the server's folder; a
        whole home's name none."""
        self.r.write("lighthouse/core/db/server.py", "# 2\n")
        self.r.commit("the database service")
        p = self.plan()
        self.assertTrue(p["can"], p["why_not"])
        self.assertEqual([r["name"] for r in p["restarts"]][:2], ["log", "db-watch"])
        self.assertFalse(any("server" in r for r in p["restarts"]))              # (a whole home: as before)
        folder = os.path.join(os.path.dirname(self.home), "home-server")
        homes.point_data(self.home, folder)
        p = self.plan()
        self.assertEqual({r["name"]: r.get("server") for r in p["restarts"] if r["name"] in ("log", "db-watch")},
                         {"log": folder, "db-watch": folder})
        self.assertEqual([r for r in p["restarts"] if r["name"] not in ("log", "db-watch") and "server" in r], [])
        self.assertIn(f"the log service (the server's, at {folder}):", update.said(p))
        with open(os.path.join(self.home, homes.DATA_FILE), "w") as fh:
            fh.write("{not json")
        os.utime(os.path.join(self.home, homes.DATA_FILE), ns=(1, 9))             # (read again)
        p = self.plan()
        self.assertFalse(p["can"])
        self.assertIn("data.json can't be read", p["why_not"])

    def test_the_link_channels_restart_the_router_and_the_services_that_use_it(self):
        from lighthouse.core.machines import store

        self.r.write("lighthouse/core/link/channels.py", "# 2\n")
        self.r.commit("the shared channel transport")
        folder = os.path.join(os.path.dirname(self.home), "home-server")
        homes.mark_server(folder)
        homes.point_data(self.home, folder)
        store.add(folder, "vm", ["ssh", "vm", "python3"], "~/.lighthouse-vm", instance=True)
        p = self.plan()
        self.assertTrue(p["can"], p["why_not"])
        self.assertEqual([(r["name"], r.get("server")) for r in p["restarts"]],
                         [("log", folder), ("db-watch", folder), ("router", folder), ("server-machines", folder),
                          ("machines", None), ("agents", None), ("context", None), ("web", None), ("hooks", None)])
        # (the database service reads who its caller is from the accepted socket: it uses the transport too)

    def test_the_servers_machines_service_restarts_on_it_where_it_lists_an_instance(self):
        """(step 45, R1) A change to the link (core.link, which the machines service runs): on an instance whose server
        lists a Lighthouse instance on another machine, its server's machines service restarts too -- on the server, before
        the instance's own; a whole home, or a server listing none, its own alone."""
        from lighthouse.core.machines import store
        self.r.write("lighthouse/core/link/attach.py", "# 2\n")
        self.r.commit("the link's far end")
        self.assertEqual([r["name"] for r in self.plan()["restarts"]], ["machines", "web"])
        folder = os.path.join(os.path.dirname(self.home), "home-server")
        homes.mark_server(folder)
        homes.point_data(self.home, folder)
        self.assertEqual([r["name"] for r in self.plan()["restarts"]], ["machines", "web"])
        store.add(folder, "vm", ["ssh", "vm", "python3"], "~/.lighthouse-vm", instance=True)
        p = self.plan()
        self.assertTrue(p["can"], p["why_not"])
        self.assertEqual([(r["name"], r.get("server")) for r in p["restarts"]],
                         [("server-machines", folder), ("machines", None), ("web", None)])
        self.assertIn(f"the server's machines service (the server's, at {folder}):", update.said(p))
        self.assertEqual(update.instance_restarts(p), ["machines", "web"])       # (I6: another instance, less it)

    def test_the_platform_restarts_before_the_hook_servers(self):
        self.r.write("lighthouse/agents/execution/model_calls/relay.py", "# 2\n")
        self.r.commit("the relay")
        self.assertEqual([r["name"] for r in self.plan()["restarts"]][-2:], ["web", "hooks"])

    def test_a_policy_restarts_the_context_service_alone(self):
        self.r.write("lighthouse/agents/context/policies/a.py", "# 2\n")
        self.r.commit("a policy")
        self.assertEqual([r["name"] for r in self.plan()["restarts"]], ["context", "web"])

    def test_dependencies_restart_every_python_service(self):
        self.r.write("requirements.txt", "x\n")
        self.r.commit("deps")
        p = self.plan()
        self.assertEqual([r["name"] for r in p["restarts"]],
                         ["log", "db-watch", "machines", "agents", "context", "web", "hooks"])
        self.assertTrue(p["install"]["python"])

    def test_without_a_map_of_parts_by_folder(self):
        sh(self.r.upstream, "git", "rm", "-q", "-r", "tests")
        self.r.write("lighthouse/agents/x.py", "# 2\n")
        self.r.commit("no map")
        self.assertEqual([r["name"] for r in self.plan()["restarts"]],
                         ["log", "db-watch", "machines", "agents", "context", "web", "hooks"])

    def test_a_full_restart_lists_no_backend(self):
        with_chat(self.r)
        self.r.commit("chat")
        self.r.write("lighthouse/core/supervisor/supervisor.py", "# 2\n")
        self.r.commit("supervisor")
        with unittest.mock.patch.object(update, "running_backends", lambda home: {
                "chat": {"process": "app-chat", "pid": 9, "started": 0}}):
            p = self.plan()
        self.assertTrue(p["full"])
        self.assertEqual((p["backends"], p["stops"]), ([], []))

    def test_refused_with_changes_of_its_own(self):
        self.r.write("lighthouse/core/machines/service.py", "# 2\n")
        self.r.commit("machines")
        self.r.write("build.mjs", "// mine\n", where=self.r.checkout)
        p = self.plan()
        self.assertFalse(p["can"])
        self.assertIn("changes of its own", p["why_not"])
        self.assertEqual([r["name"] for r in p["restarts"]], ["machines", "web"])     # (said all the same)

    def test_refused_on_no_branch_and_off_git(self):
        sh(self.r.checkout, "git", "checkout", "-q", "--detach")
        self.assertIn("on no branch", self.plan()["why_not"])
        p = update.plan(self.home, self.home)
        self.assertIn("isn't a git checkout", p["why_not"])

    def test_refused_when_it_cant_fast_forward(self):
        self.r.write("lighthouse/core/machines/service.py", "# 2\n")
        self.r.commit("theirs")
        self.r.write("x.txt", "mine\n", where=self.r.checkout)
        sh(self.r.checkout, "git", "add", "x.txt")
        sh(self.r.checkout, "git", "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "mine")
        self.assertIn("can't fast-forward", self.plan()["why_not"])

    def test_an_old_node_refuses(self):
        self.r.write("lighthouse/core/machines/service.py", "# 2\n")
        self.r.commit("machines")
        with unittest.mock.patch.object(update, "node_version", lambda: ("v20.1.0", False)):
            self.assertIn("Node 22.13", self.plan()["why_not"])


CHAT = 'name = "chat"\nlabel = "Chat"\n[backend]\ncommand = ["node", "backend/dist/backend.mjs"]\n'
EXECUTOR = 'name = "executor"\nlabel = "Executor"\n[backend]\ncommand = ["python", "-m", "executor.backend"]\n'


def with_chat(r: Repos) -> None:
    """Chat as Lighthouse ships it: a Node backend bundling a workspace package; a panel of its own."""
    r.write("apps/chat/app.toml", CHAT)
    r.write("apps/chat/backend/package.json", json.dumps(
        {"name": "@lighthouse/app-chat-backend", "dependencies": {"@lighthouse/turns": "workspace:*", "left": "^1"}}))
    r.write("apps/chat/backend/src/main.ts", "1\n")
    r.write("apps/chat/panel/src/p.ts", "1\n")
    r.write("frontend/packages/turns/package.json", json.dumps({"name": "@lighthouse/turns"}))
    r.write("frontend/packages/turns/src/turns.ts", "1\n")
    r.write("frontend/packages/turns/src/turns.test.ts", "1\n")
    r.write("frontend/packages/ui/package.json", json.dumps({"name": "@lighthouse/ui"}))
    r.write("frontend/packages/ui/src/ui.ts", "1\n")


class CodeTest(unittest.TestCase):
    """What a shipped app's backend runs, as one hash at a commit: a Node backend's package and the workspace packages
    bundled in it, not its panel nor a test; a Python one's parts and those they depend on, by the map."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.r = Repos(os.path.realpath(self.tmp.name))

    def tearDown(self):
        self.tmp.cleanup()

    def code(self, rev: str, name: str) -> str:
        tree = update.Tree(self.r.upstream, rev)
        return update.code_of(tree, update.shipped(tree)[name], update.Parts(self.r.upstream, rev))

    def test_a_node_backend_by_its_packages(self):
        with_chat(self.r)
        first = self.r.commit("chat")
        tree = update.Tree(self.r.upstream, first)
        self.assertEqual(update.shipped(tree)["chat"], {"name": "chat", "label": "Chat", "folder": "apps/chat",
                                                       "command": ["node", "backend/dist/backend.mjs"]})
        self.assertEqual(update.code_files(tree, update.shipped(tree)["chat"], None), [
            "apps/chat/backend/package.json", "apps/chat/backend/src/main.ts",
            "frontend/packages/turns/package.json", "frontend/packages/turns/src/turns.ts"])
        was = self.code(first, "chat")
        for path in ("apps/chat/panel/src/p.ts", "frontend/packages/turns/src/turns.test.ts",
                     "frontend/packages/ui/src/ui.ts"):
            self.r.write(path, "2\n")
            self.assertEqual(self.code(self.r.commit(path), "chat"), was, path)
        self.r.write("frontend/packages/turns/src/turns.ts", "2\n")
        self.assertNotEqual(self.code(self.r.commit("turns"), "chat"), was)

    def test_a_python_backend_by_its_parts(self):
        self.r.write("apps/executor/app.toml", EXECUTOR)
        self.r.write("apps/executor/executor/backend.py", "# 1\n")
        self.r.write("lighthouse/sdk/lighthouse_app/__init__.py", "# 1\n")
        self.r.write("lighthouse/agents/context/policies/a.py", "# 1\n")
        was = self.code(self.r.commit("executor"), "executor")
        self.r.write("lighthouse/agents/context/policies/a.py", "# 2\n")
        self.assertEqual(self.code(self.r.commit("a policy"), "executor"), was)
        self.r.write("lighthouse/sdk/lighthouse_app/__init__.py", "# 2\n")
        self.assertNotEqual(self.code(self.r.commit("the SDK"), "executor"), was)


@unittest.mock.patch.object(update, "node_version", lambda: ("v22.20.0", True))
class BackendsTest(unittest.TestCase):
    """The running backends an update restarts -- its code changes, or it runs the code of before an earlier update --
    and stops -- its app gone; and the run doing it through the supervisor."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = os.path.realpath(self.tmp.name)
        self.home = os.path.join(base, "home")
        os.makedirs(self.home)
        self.r = Repos(base)
        with_chat(self.r)
        self.r.commit("chat")
        self.r.clone()
        self.built = os.path.join(self.r.checkout, "apps/chat/backend/dist/backend.mjs")
        os.makedirs(os.path.dirname(self.built))
        with open(self.built, "w") as fh:
            fh.write("built\n")
        os.utime(self.built, (1000, 1000))
        self.running = {"chat": {"process": "app-chat", "pid": 10, "started": 2000}}

    def tearDown(self):
        self.tmp.cleanup()

    def plan(self):
        with unittest.mock.patch.object(update, "running_backends", lambda home: self.running):
            return update.plan(self.home, self.r.checkout)

    def test_a_backend_whose_code_changes_restarts(self):
        p = self.plan()
        self.assertEqual((p["up_to_date"], p["backends"], p["stops"]), (True, [], []))
        self.r.write("frontend/packages/turns/src/turns.ts", "2\n")
        self.r.commit("turns")
        p = self.plan()
        self.assertEqual([(b["name"], b["label"], b["why"], b["process"], b["pid"]) for b in p["backends"]],
                         [("chat", "Chat", "its code changes", "app-chat", 10)])
        self.assertEqual(p["_known"]["chat"]["pid"], 10)
        self.assertNotIn("_known", update.public(p))

    def test_one_started_before_its_build_restarts_though_up_to_date(self):
        self.running["chat"]["started"] = 500                    # (before its build, at 1000)
        p = self.plan()
        self.assertTrue(p["up_to_date"])
        self.assertEqual([(b["name"], b["why"]) for b in p["backends"]],
                         [("chat", "it still runs the code of before an earlier update")])
        self.assertIn("Chat's backend restarts", update.said(p))

    def test_what_the_last_update_left_it_running_is_kept_by_pid(self):
        self.running["chat"]["started"] = 500
        code = self.plan()["_known"]["chat"]["code"]
        update._keep_known(self.home, {"chat": {"pid": 10, "code": code}})
        self.assertEqual(self.plan()["backends"], [])                # (its pid's code known: the build's no matter)
        update._keep_known(self.home, {"chat": {"pid": 10, "code": "other"}})
        self.assertEqual(len(self.plan()["backends"]), 1)

    def test_a_backend_whose_app_is_gone_stops_an_installed_ones_not(self):
        self.running["sandboxes"] = {"process": "app-sandboxes", "pid": 11, "started": 2000}
        self.running["notes"] = {"process": "app-notes", "pid": 12, "started": 2000}
        self.r.write("apps/notes/app.toml", 'name = "notes"\n', where=self.home)
        p = self.plan()
        self.assertEqual([(b["name"], b["label"], b["process"]) for b in p["stops"]],
                         [("sandboxes", "Sandboxes", "app-sandboxes")])
        self.assertEqual([s["name"] for s in update.steps_of(p, False, [])], ["backends"])
        self.assertEqual(update.backends_said(p), "Stopping Sandboxes' backend")

    def test_the_run_restarts_and_stops_through_the_supervisor(self):
        class Fake:
            def __init__(self):
                self.procs = {"app-chat": {"name": "app-chat", "pid": 10, "state": "running"},
                              "app-gone": {"name": "app-gone", "pid": 11, "state": "running"}}
                self.did = []

            def list(self):
                return list(self.procs.values())

            def restart(self, name):
                self.did.append(("restart", name))
                self.procs[name] = {**self.procs[name], "pid": 20}

            def stop(self, name):
                self.did.append(("stop", name))

            def wait(self, name, timeout):
                return 0

            def collect(self, name):
                self.did.append(("collect", name))

            def close(self):
                pass

        fake = Fake()
        p = {"up_to_date": True, "backends": [{"name": "chat", "label": "Chat", "process": "app-chat", "pid": 10}],
             "stops": [{"name": "gone", "label": "Gone", "process": "app-gone", "pid": 11}],
             "_known": {"chat": {"pid": 10, "code": "c2"}}}
        prog = update.Progress(self.home, {"state": "running", "steps": update.steps_of(p, False, [])})
        run = unittest.mock.Mock(home=self.home, prog=prog)
        from lighthouse.core.clients import supervisor as sv
        with unittest.mock.patch.object(sv, "connect", lambda home: fake):
            self.assertEqual(update._backends(run, p), 0)
        self.assertEqual(fake.did, [("restart", "app-chat"), ("stop", "app-gone"), ("collect", "app-gone")])
        self.assertEqual(update._known(self.home), {"chat": {"pid": 20, "code": "c2"}})
        self.assertEqual(update.progress(self.home)["steps"][0]["label"],
                         "Restarting Chat's backend; stopping Gone's backend")
        self.assertEqual(update.backends_said(p, done=True), "Restarted Chat's backend; stopped Gone's backend")


class CheckSaidTest(unittest.TestCase):
    def test_a_plans_summary_read(self):
        text = ("Plan 165f1991..994193e8\n  every test: pyproject.toml (the shared base); x\n  175 files\n\n"
                "    checks          6 of 6\n    python        133 of 266\n    playwright     0 of 82\n")
        got = update.check_said(text)
        self.assertEqual(got["suites"], {"checks": [6, 6], "python": [133, 266], "playwright": [0, 82]})
        self.assertEqual((got["tests"], got["of"]), (139, 354))
        self.assertEqual(got["everything"], "pyproject.toml (the shared base)")
        self.assertEqual(got["minutes"], round(update.CHECK_MINUTES * 139 / 354))


class ProgressTest(unittest.TestCase):
    def test_steps_and_end(self):
        with tempfile.TemporaryDirectory() as home:
            p = {"target": {"short": "abcd1234"}, "full": None,
                 "restarts": [{"label": "the platform"}]}
            prog = update.Progress(home, {"state": "running", "steps": update.steps_of(p, False, ["notes"])})
            self.assertEqual([s["name"] for s in prog.data["steps"]], ["check", "code", "build", "restart", "apps"])
            prog.step("check", "running")
            self.assertEqual(update.progress(home)["step"], "check")
            prog.step("check", "done")
            prog.step("code", "running")
            prog.end("failed", "no")
            got = update.progress(home)
            self.assertEqual([s["state"] for s in got["steps"]], ["done", "failed", "skipped", "skipped", "skipped"])
            self.assertEqual((got["state"], got["said"], got["step"]), ("failed", "no", None))

    def test_the_desktop_apps_step_after_the_restart(self):
        p = {"target": {"short": "x"}, "full": None, "restarts": [{"label": "the platform"}],
             "desktop": {"label": "the desktop app"}}
        self.assertEqual([s["name"] for s in update.steps_of(p, True, [])], ["code", "build", "restart", "desktop"])
        full = {**p, "full": {"why": "s"}}
        self.assertEqual([s["name"] for s in update.steps_of(full, True, [])],
                         ["stop", "code", "build", "start", "desktop"])
        # the backends restarted before it: the page the restart reloaded meets them at once, the build not waited for
        backends = {**p, "backends": [{"label": "Chat", "why": "w", "closes": "c"}]}
        self.assertEqual([s["name"] for s in update.steps_of(backends, True, ["notes"])],
                         ["code", "build", "restart", "backends", "desktop", "apps"])

    def test_the_run_restarts_the_backends_before_building_the_desktop_app(self):
        done = []
        p = {"target": {"commit": "x" * 40, "short": "x"}, "full": None, "restarts": [], "up_to_date": False,
             "desktop": {"label": "d"}, "backends": [{"label": "Chat"}], "stops": []}

        class Prog:
            def step(self, *a):
                pass

            def end(self, *a, **k):
                done.append(("end", a[0]))

        run = type("Run", (), {"prog": Prog(), "say": lambda self, *a: None})()
        with unittest.mock.patch.object(update, "_lighthouse", lambda *a: done.append("restart") or 0), \
                unittest.mock.patch.object(update, "_backends", lambda *a: done.append("backends") or 0), \
                unittest.mock.patch.object(update, "_desktop", lambda *a: done.append("desktop")):
            self.assertEqual(update._work(run, p, {}, True, []), 0)
        self.assertEqual(done, ["restart", "backends", "desktop", ("end", "done")])

    def test_the_hook_servers_restart_last_and_the_update_ends_without_waiting_for_their_replies(self):
        # each hook server lets the replies streaming through it finish before it stops (up to 10 s): the update's end,
        # and so the page's reload, waits for none of it -- the backends restarted first, the hook servers' step said
        # once they are back
        restarts = [{"name": n, "label": f"the {n}", "closes": "c"} for n in ("agents", "web", "hooks")]
        p = {"target": {"commit": "x" * 40, "short": "x"}, "full": None, "restarts": restarts, "up_to_date": False,
             "desktop": {"label": "d"}, "backends": [{"label": "Chat"}], "stops": []}
        steps = update.steps_of(p, True, [])
        self.assertEqual([s["name"] for s in steps], ["code", "build", "restart", "backends", "hooks", "desktop"])
        self.assertEqual(steps[2]["label"], "Restarting the agents, the web")
        self.assertNotIn("hooks", [s["name"] for s in update.steps_of({**p, "full": {"why": "s"}}, True, [])])
        done = []

        class Prog:
            def step(self, name, state, *a):
                done.append((name, state))

            def end(self, state, said="", going=()):
                done.append(("end", state, list(going)))

        class Hooks:
            def wait(self):
                done.append("hooks ended")
                return 0

        run = type("Run", (), {"prog": Prog(), "say": lambda self, *a: None, "lighthouse": ["lighthouse"], "home": "/h",
                               "cwd": "/", "env": {}})()
        started = []
        with unittest.mock.patch.object(update, "_lighthouse", lambda *a: done.append("restart") or 0), \
                unittest.mock.patch.object(update, "_backends", lambda *a: done.append("backends") or 0), \
                unittest.mock.patch.object(update, "_desktop", lambda *a: done.append("desktop")), \
                unittest.mock.patch.object(update.subprocess, "Popen",
                                           lambda argv, **k: started.append(argv) or Hooks()):
            self.assertEqual(update._work(run, p, {}, True, []), 0)
        self.assertEqual(started, [["lighthouse", "--home", "/h", "restart", "--hooks"]])
        self.assertEqual(done, ["restart", "backends", ("hooks", "running"), "desktop", ("end", "done", ["hooks"]),
                                "hooks ended", ("hooks", "done")])

    def test_the_restart_step_leaves_the_hook_servers_out_and_the_end_leaves_their_step_going(self):
        p = {"target": {"commit": "y" * 40, "short": "y"}, "live": {"commit": "x" * 40}, "full": None,
             "restarts": [{"name": "web", "label": "the platform"}, {"name": "hooks", "label": "the hook servers"}]}
        gx = []
        run = type("Run", (), {"prog": unittest.mock.MagicMock(), "say": lambda self, *a: None, "repo": "/r",
                               "cmd": lambda self, argv, cwd=None: 0, "gx": lambda self, *a: gx.append(a) or 0})()
        with unittest.mock.patch.object(update, "git", lambda *a, **k: ""):
            self.assertEqual(update._lighthouse(run, p, {}, True), 0)
        self.assertEqual(gx, [("restart", "--web")])
        with tempfile.TemporaryDirectory() as home:
            prog = update.Progress(home, {"state": "running", "steps": update.steps_of(p, True, [])})
            prog.step("restart", "running")
            prog.step("hooks", "running")
            prog.end("done", "updated", going=["hooks"])
            got = {s["name"]: s["state"] for s in update.progress(home)["steps"]}
            self.assertEqual((got["restart"], got["hooks"]), ("done", "running"))
            prog.step("hooks", "done")
            self.assertEqual(update.progress(home)["steps"][-1]["state"], "done")
            self.assertEqual(update.progress(home)["state"], "done")

    def test_the_desktop_apps_build_run_and_a_failed_one_said_not_fatal(self):
        class FakeRun:
            def __init__(self, home, rc):
                self.repo, self.rc, self.argv = "/repo", rc, []
                self.prog = update.Progress(home, {"state": "running", "steps": update.steps_of(
                    {"target": {"short": "x"}, "full": None, "restarts": [], "desktop": {"label": "d"}}, True, [])})

            def cmd(self, argv, cwd=None):
                self.argv.append(argv)
                return self.rc

        for rc, state in ((0, "done"), (1, "failed")):
            with tempfile.TemporaryDirectory() as home:
                run = FakeRun(home, rc)
                update._desktop(run)
                self.assertEqual(run.argv, [["corepack", "pnpm", "--dir", "/repo/frontend/desktop", "build"]])
                step = next(s for s in update.progress(home)["steps"] if s["name"] == "desktop")
                self.assertEqual(step["state"], state)
                self.assertEqual(update.progress(home)["state"], "running")  # (the update goes on)

    def test_a_full_restart_on_an_instance_stops_its_server_after_it(self):
        """(step 42) A full restart: the instance's supervisor stopped, then its server's (the same supervisor code,
        no agent in it); `lighthouse start` starts both again (here: after the fast-forward fails, put back)."""
        class Prog:
            def step(self, *a):
                pass

            def end(self, *a, **k):
                pass

        class FakeRun:
            def __init__(self, home):
                self.home, self.repo, self.prog, self.gxs = home, "/nowhere", Prog(), []

            def say(self, text):
                pass

            def cmd(self, argv, cwd=None):
                return 1 if argv[:2] == ["git", "-C"] and "merge" in argv else 0

            def gx(self, *args):
                self.gxs.append(args[:2])
                return 0

        p = {"live": {"commit": "a" * 40}, "target": {"commit": "b" * 40}, "full": {"why": "s"}}
        with tempfile.TemporaryDirectory() as tmp:
            whole, instance = os.path.join(tmp, "w"), os.path.join(tmp, "i")
            os.makedirs(whole)
            os.makedirs(instance)
            homes.point_data(instance, os.path.join(tmp, "i-server"))
            for home, stopped in ((whole, [("stop", "--all")]),
                                  (instance, [("stop", "--all"), ("server", "stop")])):
                run = FakeRun(home)
                self.assertEqual(update._lighthouse(run, p, {}, True), 1)
                self.assertEqual(run.gxs, [*stopped, ("start", "--no-open")])

    def test_a_full_restarts_steps(self):
        p = {"target": {"short": "x"}, "full": {"why": "s"}, "restarts": []}
        self.assertEqual([s["name"] for s in update.steps_of(p, True, [])], ["stop", "code", "build", "start"])

    def test_lighthouse_up_to_date_its_apps_alone(self):
        p = {"target": {"short": "x"}, "up_to_date": True, "full": None, "restarts": []}
        self.assertEqual([s["name"] for s in update.steps_of(p, False, ["notes"])], ["apps"])


class InstancesTest(unittest.TestCase):
    """(step 43, I6) `lighthouse update` with several instances of one server on this machine: the others found (its
    agents.db's instances, this host's, their supervisors' checkout), restarted after this one as it was, less the
    server's -- stopped and started again with it in a full restart -- one of another checkout named, never restarted."""

    def test_the_other_instances_here_and_where_each_runs_from(self):
        import socket
        with tempfile.TemporaryDirectory() as tmp:
            me, b, c, d = (os.path.join(tmp, n) for n in ("a", "b", "c", "d"))
            for h in (me, b, c, d):
                os.makedirs(h)
            homes.point_data(me, os.path.join(tmp, "srv"))
            rows = [{"id": "ia", "name": "a", "home": me, "machine": socket.gethostname()},
                    {"id": "ib", "name": "b", "home": b, "machine": socket.gethostname()},
                    {"id": "ic", "name": "c", "home": c, "machine": socket.gethostname()},
                    {"id": "id", "name": "d", "home": d, "machine": socket.gethostname()},
                    {"id": "ie", "name": "e", "home": "/elsewhere", "machine": "another-host"}]
            code = {os.path.realpath(b): "/repo", os.path.realpath(c): "/other", os.path.realpath(d): None}
            from lighthouse.core.machines import client
            with unittest.mock.patch.object(update, "kept_instances", lambda home: rows), \
                    unittest.mock.patch.object(client, "checkout_of", lambda h: code[os.path.realpath(h)]
                                               if os.path.realpath(h) in code else None):
                got = update.instances_plan(me, "/repo")
            self.assertEqual([(i["name"], i["running"], i["same"]) for i in got],
                             [("b", True, True), ("c", True, False), ("d", False, False)])
            self.assertEqual(update.instances_plan(b, "/repo"), [])             # (a whole home: none)

    def plan(self, full=None):
        return {"target": {"commit": "b" * 40, "short": "bbbb"}, "live": {"commit": "a" * 40}, "full": full,
                "up_to_date": False,
                "restarts": [{"name": n, "label": n} for n in ("log", "router", "agents", "web", "hooks")],
                "instances": [{"id": "ib", "name": "b", "home": "/h/b", "running": True, "checkout": "/repo",
                               "same": True},
                              {"id": "ic", "name": "c", "home": "/h/c", "running": True, "checkout": "/other",
                               "same": False}]}

    def test_the_others_restart_the_same_less_the_servers_after_this_one_not_waited_for(self):
        p = self.plan()
        self.assertEqual(update.instance_restarts(p), ["agents", "web", "hooks"])
        steps = [s["name"] for s in update.steps_of(p, True, [])]
        self.assertEqual(steps[-2:], ["hooks", "instances"])
        self.assertIn("Restarting the same in the other instance here: b",
                      next(s["label"] for s in update.steps_of(p, True, []) if s["name"] == "instances"))
        started = []

        class Popen:
            def __init__(self, argv, **kw):
                started.append(argv)

        class Prog:
            def step(self, *a):
                pass

        run = type("Run", (), {"prog": Prog(), "lighthouse": ["lighthouse"], "repo": "/repo"})()
        with unittest.mock.patch.object(update.subprocess, "Popen", Popen):
            procs = update._instances(run, p)
        self.assertEqual(len(procs), 1)                                          # (c: another checkout's, not)
        self.assertEqual(started, [["lighthouse", "--home", "/h/b", "restart", "--agents", "--web", "--hooks"]])

    def test_a_full_restart_stops_them_first_and_starts_them_after(self):
        class Prog:
            def step(self, *a):
                pass

            def end(self, *a, **k):
                pass

        class FakeRun:
            def __init__(self, home):
                self.home, self.repo, self.prog, self.lighthouse, self.calls = home, "/repo", Prog(), ["lighthouse"], []

            def say(self, text):
                pass

            def cmd(self, argv, cwd=None):
                self.calls.append(tuple(argv[1:] if argv[0] == "lighthouse" else argv[:2]))
                return 1 if argv[:2] == ["git", "-C"] and "merge" in argv else 0

            def gx(self, *args):
                self.calls.append(("this", *args))
                return 0

        p = self.plan({"why": "s", "closes": "Every agent ends"})
        with tempfile.TemporaryDirectory() as tmp:
            home = os.path.join(tmp, "a")
            os.makedirs(home)
            homes.point_data(home, os.path.join(tmp, "srv"))
            run = FakeRun(home)
            with unittest.mock.patch.object(update, "web_labels", lambda h: {"port": 4962} if h == "/h/b" else {}):
                self.assertEqual(update._lighthouse(run, p, {"port": 4961}, True), 1)     # (its fast-forward fails)
        self.assertEqual(run.calls, [
            ("--home", "/h/b", "stop", "--all"),                                 # the other instance first
            ("this", "stop", "--all"), ("this", "server", "stop", "--force"),    # then this one, then the server
            ("git", "-C"),                                                       # the fast-forward (failed: put back)
            ("git", "-C"), ("node", "build.mjs"),
            ("this", "start", "--no-open", "--port", "4961"),                   # started again: this one, then b
            ("--home", "/h/b", "start", "--no-open", "--port", "4962")])


class WorkTest(unittest.TestCase):
    """An update run (`--work`, as `--start` runs it) whose build fails: the checkout put back where it was, built
    again, nothing restarted, and its progress says so."""

    def test_a_failed_build_puts_the_code_back(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = os.path.realpath(tmp)
            home = os.path.join(base, "home")
            os.makedirs(home)
            r = Repos(base)
            r.clone()
            first = r.first
            r.write("build.mjs", "process.exit(3)\n")
            r.write("lighthouse/core/machines/service.py", "# 2\n")
            second = r.commit("a broken build")
            log = os.path.join(base, "update.log")
            with open(log, "w") as out:                  # (its clients' folder the test's: never the user's own)
                rc = subprocess.run([sys.executable, "-m", "lighthouse.cli.update", "--work", "--home", home, "--repo",
                                     r.checkout, "--to", second, "--log", log, "--force"],
                                    env={**ENV, "PYTHONPATH": REPO, "LIGHTHOUSE_CLIENTS": os.path.join(base, "clients")},
                                    stdout=out, stderr=subprocess.STDOUT).returncode
            with open(log) as fh:
                said = fh.read()
            self.assertEqual(rc, 1, said)
            got = update.progress(home)
            self.assertEqual(got["state"], "failed", said)
            self.assertIn("the build failed", got["said"])
            self.assertIn(f"back at {first[:8]}", got["said"])
            self.assertEqual([(s["name"], s["state"]) for s in got["steps"]],
                             [("code", "done"), ("build", "failed"), ("restart", "skipped")])
            self.assertEqual(sh(r.checkout, "git", "rev-parse", "HEAD"), first)
            self.assertIsNone(update.running(home))


class CommandTest(unittest.TestCase):
    def test_plan_json(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = os.path.realpath(tmp)
            r = Repos(base)
            r.clone()
            out = subprocess.run([sys.executable, "-m", "lighthouse.cli", "--home", os.path.join(base, "home"), "update",
                                  "--plan", "--json", "--repo", r.checkout, "--no-fetch"],
                                 env={**ENV, "PYTHONPATH": REPO, "LIGHTHOUSE_CLIENTS": os.path.join(base, "clients")},
                                 capture_output=True, text=True)
            self.assertEqual(out.returncode, 0, out.stderr)
            self.assertTrue(json.loads(out.stdout)["up_to_date"])


@unittest.mock.patch.object(update, "node_version", lambda: ("v22.20.0", True))
class NoHomeTest(unittest.TestCase):
    """(32.2c) A machine with no home -- a machine of clients alone: its update makes nothing at the home's place,
    `--plan` included, restarts nothing of a home (a supervisor's change is no full restart there), keeps its own files
    in the clients' folder, and runs code, build, then its clients."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = os.path.realpath(self.tmp.name)
        self.home = os.path.join(self.base, "nohome")
        self.clients = os.path.join(self.base, "clients")
        self.r = Repos(self.base)
        self.r.clone()
        self.r.write("lighthouse/core/supervisor/supervisor.py", "# the supervisor's own code\n")
        self.r.write("lighthouse/core/machines/service.py", "# 2\n")
        self.second = self.r.commit("the supervisor and the machines service")
        sh(self.r.checkout, "git", "fetch", "-q")
        patched = unittest.mock.patch.dict(os.environ, {"LIGHTHOUSE_CLIENTS": self.clients})
        patched.start()
        self.addCleanup(patched.stop)

    def tearDown(self):
        self.tmp.cleanup()

    def made_nothing(self):
        self.assertFalse(os.path.exists(self.home), "nothing made at the home's place")

    def test_its_plan_makes_nothing_and_restarts_nothing_of_a_home(self):
        p = update.plan(self.home, self.r.checkout, fetch=False)
        self.assertTrue(p["homeless"])
        self.assertTrue(p["can"], p["why_not"])
        self.assertEqual((p["restarts"], p["full"], p["backends"], p["clients"]), ([], None, [], []))
        self.assertIsNone(update.running(self.home))
        self.assertIsNone(update.progress(self.home))
        self.assertIn("No home here", update.said(p))
        self.made_nothing()
        self.assertFalse(os.path.exists(self.clients), "nor in the clients' folder, for a plan")

    def test_the_command_s_plan_makes_nothing(self):
        out = subprocess.run([sys.executable, "-m", "lighthouse.cli", "--home", self.home, "update", "--plan", "--json",
                              "--repo", self.r.checkout, "--no-fetch"],
                             env={**ENV, "PYTHONPATH": REPO, "LIGHTHOUSE_CLIENTS": self.clients}, capture_output=True,
                             text=True)
        self.assertEqual(out.returncode, 0, out.stderr)
        got = json.loads(out.stdout)
        self.assertTrue(got["homeless"])
        self.assertEqual(got["target"]["commit"], self.second)
        self.made_nothing()
        self.assertFalse(os.path.exists(self.clients))

    def test_apps_are_a_home_s_to_update(self):
        with unittest.mock.patch("sys.stdout"):
            code = update.main(["--home", self.home, "--repo", self.r.checkout, "--no-fetch", "--force", "--yes",
                                "--apps", "notes"])
        self.assertEqual(code, 1)
        self.made_nothing()

    def test_its_steps_code_build_then_its_clients(self):
        p = update.plan(self.home, self.r.checkout, fetch=False)
        p["clients"] = [{"server": "vm"}, {"server": "gcpt"}]
        steps = update.steps_of(p, True, [])
        self.assertEqual([s["name"] for s in steps], ["code", "build", "clients"])
        self.assertEqual(steps[2]["label"], "Restarting the clients here of vm, gcpt")

    def test_an_update_run_with_no_home(self):
        log = os.path.join(self.base, "update.log")
        with open(log, "w") as out:
            rc = subprocess.run([sys.executable, "-m", "lighthouse.cli.update", "--work", "--home", self.home, "--repo",
                                 self.r.checkout, "--to", self.second, "--log", log, "--force"],
                                env={**ENV, "PYTHONPATH": REPO, "LIGHTHOUSE_CLIENTS": self.clients}, stdout=out,
                                stderr=subprocess.STDOUT).returncode
        with open(log) as fh:
            said = fh.read()
        self.assertEqual(rc, 0, said)
        self.assertNotIn("lighthouse --home", said, "no `lighthouse` command run on a home")
        got = update.progress(self.home)
        self.assertEqual((got["state"], got["full"]), ("done", False), said)
        self.assertEqual([(s["name"], s["state"]) for s in got["steps"]], [("code", "done"), ("build", "done")])
        self.assertTrue(os.path.isfile(os.path.join(self.clients, update.CLIENTS_OWN, "run", "update.json")))
        self.assertEqual(sh(self.r.checkout, "git", "rev-parse", "HEAD"), self.second)
        self.made_nothing()


@unittest.mock.patch.object(update, "node_version", lambda: ("v22.20.0", True))
class ClientsTest(unittest.TestCase):
    """(32.2c) The clients on this machine in an update: in its plan (core's `stale` for each running one), its step
    after the hook servers' -- started and not waited for, as theirs: neither the update's end nor the page's reload
    waits for a client's link to come back -- then said done or failed."""

    def test_the_plan_lists_the_clients_running_older_code_up_to_date_or_not(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = os.path.realpath(tmp)
            home = os.path.join(base, "home")
            os.makedirs(home)
            r = Repos(base)
            r.clone()
            seen = []
            listed = [{"server": "vm", "folder": "/c/vm", "running": True},
                      {"server": "off", "folder": "/c/off", "running": False}]

            def stale(folder, repo, target, parts):
                seen.append((folder, repo, target))
                return {"server": "vm", "restarts": ["window-vm"], "full": "", "closes": "It reloads."}
            from lighthouse.core.machines import client as C
            with unittest.mock.patch.object(C, "clients", lambda: listed), \
                    unittest.mock.patch.object(C, "stale", stale):
                p = update.plan(home, r.checkout, fetch=False)
                self.assertTrue(p["up_to_date"])
                self.assertEqual([c["server"] for c in p["clients"]], ["vm"])
                self.assertEqual(seen, [("/c/vm", r.checkout, r.first)], "a stopped client isn't asked")
                self.assertIn("the client here of vm: It reloads.", update.said(p))
                self.assertEqual([s["name"] for s in update.steps_of(p, False, [])], ["clients"])
                r.write("lighthouse/core/machines/service.py", "# 2\n")
                second = r.commit("second")
                sh(r.checkout, "git", "fetch", "-q")
                p = update.plan(home, r.checkout, fetch=False)
                self.assertFalse(p["up_to_date"])
                self.assertEqual(seen[-1], ("/c/vm", r.checkout, second))
                self.assertEqual([c["server"] for c in p["clients"]], ["vm"])

    def run_work(self, clients_code):
        restarts = [{"name": n, "label": f"the {n}", "closes": "c"} for n in ("web", "hooks")]
        p = {"target": {"commit": "x" * 40, "short": "x"}, "full": None, "restarts": restarts, "up_to_date": False,
             "desktop": {"label": "d"}, "backends": [], "stops": [],
             "clients": [{"server": "vm"}, {"server": "gcpt"}]}
        self.assertEqual([s["name"] for s in update.steps_of(p, True, [])],
                         ["code", "build", "restart", "hooks", "clients", "desktop"])
        done = []

        class Prog:
            def step(self, name, state, *a):
                done.append((name, state))

            def end(self, state, said="", going=()):
                done.append(("end", state, list(going)))

        class Proc:
            def __init__(self, argv):
                self.name = "clients" if "client" in argv else "hooks"

            def wait(self):
                done.append(f"{self.name} ended")
                return clients_code if self.name == "clients" else 0

        run = type("Run", (), {"prog": Prog(), "say": lambda self, *a: None, "lighthouse": ["lighthouse"], "home": "/h",
                               "repo": "/r", "cwd": "/", "env": {}})()
        started = []
        with unittest.mock.patch.object(update, "_lighthouse", lambda *a: done.append("restart") or 0), \
                unittest.mock.patch.object(update, "_desktop", lambda *a: done.append("desktop")), \
                unittest.mock.patch.object(update.subprocess, "Popen",
                                           lambda argv, **k: started.append(argv) or Proc(argv)):
            self.assertEqual(update._work(run, p, {}, True, []), 0)
        self.assertEqual(started, [["lighthouse", "--home", "/h", "restart", "--hooks"],
                                   ["lighthouse", "client", "restart", "--changed", "vm", "gcpt"]])
        return done

    def test_the_clients_restart_after_the_hook_servers_and_the_update_ends_without_waiting(self):
        self.assertEqual(self.run_work(0), [
            "restart", ("hooks", "running"), ("clients", "running"), "desktop",
            ("end", "done", ["hooks", "clients"]), "hooks ended", ("hooks", "done"), "clients ended",
            ("clients", "done")])

    def test_a_client_that_didn_t_restart_said_failed_after_the_end(self):
        done = self.run_work(1)
        self.assertEqual(done[4], ("end", "done", ["hooks", "clients"]))
        self.assertEqual(done[-1], ("clients", "failed"))

    def test_the_end_leaves_the_clients_step_going_and_a_terminal_follows_it(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = os.path.realpath(tmp)
            p = {"target": {"commit": "y" * 40, "short": "y"}, "live": {"commit": "x" * 40}, "full": None,
                 "restarts": [{"name": "web", "label": "the platform"}], "clients": [{"server": "vm"}]}
            prog = update.Progress(home, {"state": "running", "steps": update.steps_of(p, True, []),
                                          "pid": os.getpid()})
            prog.step("restart", "running")
            prog.step("clients", "running")
            prog.end("done", "updated", going=["clients"])
            got = update.progress(home)
            self.assertEqual({s["name"]: s["state"] for s in got["steps"]}["clients"], "running")
            self.assertTrue(update._going_on(got), "a terminal follows the update while its clients restart")
            self.assertFalse(update._going_on({**got, "pid": 2 ** 22 + 7}), "its run gone: not")
            prog.step("clients", "done")
            self.assertFalse(update._going_on(update.progress(home)))


if __name__ == "__main__":
    unittest.main()
