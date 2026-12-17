"""A Lighthouse home started on a machine (lighthouse/core/machines/servers.py; DESIGN.md, "Step 27", 1), the machine played:
Node and Python checked there (too old: refused, nothing copied), the checkout copied in and installed, built and
started there in that order, its address read and kept; a folder there already asked about first (into it: an update);
a failed install said and nothing kept; stopping it runs `stop --all` there and drops the record, its folders left;
whether a home answers, asked there and kept a while; this machine lent to it and taken back (27.3); and the calls
through the service's interface (1.3)."""

import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
import unittest.mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import _suite_home  # noqa: E402,F401 - the suite's home, never the user's, before anything reads one
from lighthouse.core import home as homes  # noqa: E402
from lighthouse.core.machines import machines_client, servers  # noqa: E402
from lighthouse.core.machines.jobs import Jobs  # noqa: E402
from lighthouse.core.machines.made import Made  # noqa: E402
from lighthouse.utils import rpc  # noqa: E402
from test_machines_kinds import FakeMachines, FakeRunner, finished  # noqa: E402

ADDRESS = {"url": "http://127.0.0.1:4300", "pid": 4242, "host": "127.0.0.1", "cwd": "/home/me/lighthouse"}


def has(argv, script):
    """Whether `argv` runs `script` there (quoted for the machine's shell, as its transport passes it)."""
    return shlex.quote(script) in argv or script in argv


def machine(node="22.22.2", python="3.11.2", install=0, build=0, start=0, there=False, state="running",
            running=False, backends=None, lend=0, lent="reachable", listed="ours", join=0, older=False):
    """The machine's side played (FakeRunner's answer): each script of servers.py answered as said -- `running`, whether
    the home's supervisor runs there (an update); `backends`, what the new copy's after_copy answers."""
    said = {"restarted": [], "stopped": [], "failed": [], "said": []} if backends is None else backends

    def answer(argv, data):
        if has(argv, servers.JOIN):
            if join:
                return (join, b"no Lighthouse home runs at /root/.lighthouse there (no run/address.json)\n", b"")
            sockets = {"context": "/root/.g/run/context.sock", "agents": "/root/.g/run/lighthouse.sock"}
            return (0, b"code /srv/lighthouse\nhome /root/.g\nsockets " + json.dumps(sockets).encode() + b"\n"
                    + json.dumps(ADDRESS).encode() + b"\n", b"")
        if has(argv, servers.LEND):
            if lend:
                return (lend, b"the home there lists another machine named mac1\n", b"")
            # (1.8) a lighthouse there that knows --no-window says it listed it so; an older one says nothing of it
            return (0, b"listed with no window\n" if "nowindow" in argv and not older else b"", b"")
        if has(argv, servers.LENT):
            return (0, f"{lent} \n".encode(), b"")
        if has(argv, servers.UNLEND):
            return (0, f"{listed}\n".encode(), b"")
        if has(argv, servers.CHECK):
            return (0, f"{node}\n{python}\n/home/me\n".encode(), b"")
        if has(argv, servers.RUNNING):
            return (0, b"running\n" if running else b"stopped\n", b"")
        if has(argv, servers.BACKENDS):
            return (0, ("a line before\n" + json.dumps(said) + "\n").encode(), b"")
        if has(argv, servers.INSTALL):
            return (install, b"Successfully installed" if not install else b"", b"" if not install else b"No space")
        if has(argv, servers.BUILD):
            return (build, b"built", b"" if not build else b"pnpm: not found")
        if has(argv, servers.START):
            if start:
                return (start, b"lighthouse: cannot listen on 127.0.0.1:4300", b"")
            return (0, ("lighthouse: platform at http://127.0.0.1:4300/\n" + json.dumps(ADDRESS) + "\n").encode(), b"")
        if has(argv, servers.STOP):
            return (0, b"lighthouse: stopped everything", b"")
        if has(argv, servers.STATE):
            return (0, (f"running {ADDRESS['url']}" if state == "running" else "stopped").encode(), b"")
        if "sh" in argv and any("there" in a for a in argv):       # jobs.py's THERE: whether the copy's place is
            return (0, b"there\n" if there else b"", b"")
        return (0, b"", b"")
    return answer


class Case(unittest.TestCase):
    def setUp(self):
        # (the machine played: its commands recorded, never run -- its home, where none is said, the default there,
        # ~/.lighthouse, meant: a word sent to it, never a folder here; core/home.py's UNDER TESTS)
        meant = unittest.mock.patch.dict(os.environ, {homes.DEFAULT_HOME_ENV: "1"})
        meant.start()
        self.addCleanup(meant.stop)
        self.home = tempfile.mkdtemp(prefix="gx-srv-")
        self.addCleanup(shutil.rmtree, self.home, True)
        self.source = tempfile.mkdtemp(prefix="gx-src-")
        self.addCleanup(shutil.rmtree, self.source, True)
        for name in ("build.mjs", "pyproject.toml", "README.md"):
            with open(os.path.join(self.source, name), "w") as fh:
                fh.write(name)
        self.machines = FakeMachines()
        self.machines.add("vm", ["ssh", "vm", "python3"], "~/.lighthouse-node")
        self.machines.calls.clear()
        had = servers.checkout
        servers.checkout = lambda: self.source
        self.addCleanup(setattr, servers, "checkout", had)

    def servers(self, answer):
        self.runner = FakeRunner(answer)
        self.jobs = Jobs(self.machines, self.runner, Made(self.home), wait=lambda s: None)
        return servers.Servers(self.jobs, self.home)

    def ran(self, script):
        return [a for a in self.runner.ran if has(a, script)]


class ServeTest(Case):
    def test_a_home_is_copied_installed_built_and_started_there_in_order(self):
        s = self.servers(machine())
        job = finished(self.jobs, s.serve("vm", port=4300))
        self.assertEqual(job["state"], "done", job)
        order = [i for i, a in enumerate(self.runner.ran) for script in (servers.INSTALL, servers.BUILD, servers.START)
                 if has(a, script)]
        self.assertEqual(len(order), 3)
        self.assertEqual(order, sorted(order))
        copy = [a for a in self.runner.ran if "tar -x" in " ".join(a)]
        self.assertEqual(len(copy), 1, "the checkout copied once")
        self.assertIn("/home/me/lighthouse", " ".join(copy[0]))
        start = self.ran(servers.START)[0]
        self.assertEqual(start[:2], ["ssh", "vm"], "run there, over the machine's own transport")
        self.assertEqual(start[-5:], ["/home/me/lighthouse", shlex.quote("~/.lighthouse"), "4300", "vm", "''"])
        kept = s.record("vm")
        self.assertEqual(kept["address"], "http://127.0.0.1:4300")
        self.assertEqual((kept["code"], kept["home"], kept["port"]), ("/home/me/lighthouse", "~/.lighthouse", 4300))
        self.assertEqual(job["result"]["address"], "http://127.0.0.1:4300")
        with open(servers.path_of(self.home)) as fh:
            self.assertIn("vm", json.load(fh)["servers"])
        self.assertEqual(os.stat(servers.path_of(self.home)).st_mode & 0o777, 0o600)

    def test_too_old_a_node_is_refused_before_anything_is_copied(self):
        s = self.servers(machine(node="18.19.0"))
        job = finished(self.jobs, s.serve("vm"))
        self.assertEqual(job["state"], "failed")
        self.assertIn("Node there is 18.19.0", job["error"])
        self.assertFalse([a for a in self.runner.ran if "tar -x" in " ".join(a)])
        self.assertIsNone(s.record("vm"))

    def test_no_node_and_too_old_a_python_are_said(self):
        s = self.servers(machine(node=""))
        self.assertIn("not installed", finished(self.jobs, s.serve("vm"))["error"])
        s = self.servers(machine(python="3.9.2"))
        self.assertIn("Python there is 3.9.2", finished(self.jobs, s.serve("vm"))["error"])

    def test_a_failed_install_is_said_and_nothing_kept_or_started(self):
        s = self.servers(machine(install=1))
        job = finished(self.jobs, s.serve("vm"))
        self.assertEqual(job["state"], "failed")
        self.assertIn("installing Lighthouse there failed", job["error"])
        self.assertIn("No space", job["error"])
        self.assertFalse(self.ran(servers.START))
        self.assertIsNone(s.record("vm"))

    def test_a_start_that_fails_is_said(self):
        s = self.servers(machine(start=1))
        job = finished(self.jobs, s.serve("vm"))
        self.assertIn("did not start there", job["error"])
        self.assertIn("cannot listen", job["error"])

    def test_a_folder_there_is_asked_about_first_and_into_it_is_an_update(self):
        s = self.servers(machine(there=True))
        job = s.serve("vm")
        deadline = time.time() + 10
        while time.time() < deadline:
            now = [j for j in self.jobs.jobs() if j["id"] == job["id"]][0]
            if now["asking"]:
                break
            time.sleep(0.02)
        self.assertEqual(now["asking"]["kind"], "folder_there")
        self.assertEqual(now["asking"]["folder"], "/home/me/lighthouse")
        self.assertFalse(self.ran(servers.INSTALL), "nothing done before the answer")
        self.jobs.answer(job["id"], "into")
        self.assertEqual(finished(self.jobs, job)["state"], "done")
        self.assertTrue(self.ran(servers.START))

    def test_skipping_the_copy_starts_nothing(self):
        s = self.servers(machine(there=True))
        job = s.serve("vm")
        deadline = time.time() + 10
        while not [j for j in self.jobs.jobs() if j["id"] == job["id"]][0]["asking"] and time.time() < deadline:
            time.sleep(0.02)
        self.jobs.answer(job["id"], "skip")
        got = finished(self.jobs, job)
        self.assertEqual(got["state"], "failed")
        self.assertIn("nothing to start", got["error"])

    def test_what_is_said_is_checked_first(self):
        s = self.servers(machine())
        with self.assertRaises(rpc.NotFound):
            s.serve("nowhere")
        for bad in ({"home": "relative/home"}, {"port": 70000}, {"to": "lighthouse"}):
            with self.assertRaises(rpc.Invalid, msg=bad):
                s.serve("vm", **bad)
        self.assertEqual(self.runner.ran, [])

    def test_a_second_job_on_a_machine_waits_for_the_first(self):
        s = self.servers(machine(there=True))
        s.serve("vm")
        with self.assertRaises(rpc.Refused):
            s.serve("vm")


class UpdateTest(Case):
    """Serving again where its home runs: what `lighthouse update` would restart for the same change (core's restarts)."""

    def kept(self, s, commit="c0ffee", backends=None):
        s.kept.put("vm", {"code": "/home/me/lighthouse", "home": "~/.lighthouse", "port": 4300,
                          "address": "http://127.0.0.1:4300", "started": 1.0, "commit": commit,
                          **({"backends": backends} if backends is not None else {})})

    CODES = {"chat": {"name": "chat", "label": "Chat", "folder": "apps/chat", "command": ["node", "b.mjs"],
                      "code": "new1"},
             "notes": {"name": "notes", "label": "Notes", "folder": "apps/notes", "command": [], "code": ""}}

    def codes(self, codes):
        p = unittest.mock.patch.object(servers, "_shipped_codes", lambda source: codes)
        p.start()
        self.addCleanup(p.stop)

    def plan_sent(self):
        return json.loads(shlex.split(self.ran(servers.BACKENDS)[0][-1])[0])

    def test_an_update_restarts_the_apps_backends_whose_code_changed_there(self):
        self.codes(self.CODES)
        s = self.servers(machine(running=True, backends={"restarted": ["Chat's backend"], "stopped": [], "failed": [],
                                                         "said": []}))
        self.kept(s, backends={"chat": "old1"})
        job = finished(self.jobs, s.serve("vm", port=4300))
        self.assertEqual(job["state"], "done", job)
        self.assertEqual(self.plan_sent(), {"update": True, "old": {"chat": "old1"}, "apps": self.CODES})
        steps = " ".join(str(x) for x in job["steps"])
        self.assertIn("Restarting the apps' backends whose code changed", steps)
        self.assertIn("restarted Chat's backend", steps)
        self.assertEqual(s.record("vm")["backends"], {"chat": "new1"}, "what was copied kept, for the next update")

    def test_a_backend_not_restarted_fails_the_job_its_update_kept(self):
        self.codes(self.CODES)
        s = self.servers(machine(running=True, backends={"restarted": [], "stopped": [], "failed": ["Chat's backend"],
                                                         "said": []}))
        job = finished(self.jobs, s.serve("vm", port=4300))
        self.assertEqual(job["state"], "failed")
        self.assertIn("Lighthouse is updated there, but not every app backend: Chat's backend", job["error"])
        self.assertEqual(s.record("vm")["backends"], {"chat": "new1"})

    def test_a_start_only_keeps_the_copys_time_there(self):
        self.codes(self.CODES)
        s = self.servers(machine())
        self.kept(s, backends={"chat": "old1"})
        job = finished(self.jobs, s.serve("vm", port=4300))
        self.assertEqual(job["state"], "done", job)
        self.assertEqual(self.plan_sent(), {"update": False, "old": None, "apps": self.CODES})
        self.assertNotIn("apps' backends", " ".join(str(x) for x in job["steps"]))

    def planned(self, plan, files=("lighthouse/agents/service/handlers.py",)):
        """servers' restarts rule answering `plan` for the files changed since the commit kept, as it was asked."""
        asked = {}
        patches = [unittest.mock.patch.object(servers.R, "changed_since",
                                              lambda repo, rev: asked.setdefault("since", (repo, rev)) and list(files)),
                   unittest.mock.patch.object(servers.R, "parts_at", lambda repo, rev: "the map"),
                   unittest.mock.patch.object(servers.R, "restarts",
                                              lambda f, parts: asked.setdefault("plan", (f, parts)) and plan)]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        return asked

    def test_a_running_home_restarts_what_the_change_restarts_then_the_platform(self):
        asked = self.planned({"services": ["agents"], "why": {}, "full": ""})
        s = self.servers(machine(running=True))
        self.kept(s)
        job = finished(self.jobs, s.serve("vm", port=4300))
        self.assertEqual(job["state"], "done", job)
        self.assertEqual(asked["since"], (self.source, "c0ffee"))
        self.assertEqual(asked["plan"], (["lighthouse/agents/service/handlers.py"], "the map"))
        self.assertEqual(self.ran(servers.START)[0][-1], shlex.quote("--agents --web"))
        steps = " ".join(str(x) for x in job.get("steps", []))
        self.assertIn("the agent service and the platform", steps)

    def test_with_no_commit_kept_every_service_restarts(self):
        s = self.servers(machine(running=True))
        job = finished(self.jobs, s.serve("vm", port=4300))
        self.assertEqual(job["state"], "done", job)
        self.assertEqual(self.ran(servers.START)[0][-1],      # (ORDER's: the router and the server's machines service
                         shlex.quote("--log --db-watch --router --server-machines --machines --agents --context --web "
                                     "--hooks"))   # restarted where the home is split, a whole home's told none runs)

    def test_a_change_to_the_supervisor_is_refused_before_anything_is_copied(self):
        self.planned({"services": ["log", "agents"], "why": {}, "full": "lighthouse/core/supervisor/supervisor.py"})
        s = self.servers(machine(running=True))
        self.kept(s)
        job = finished(self.jobs, s.serve("vm", port=4300))
        self.assertEqual(job["state"], "failed")
        self.assertIn("supervisor changed (lighthouse/core/supervisor/supervisor.py)", job["error"])
        self.assertIn("Stop Lighthouse there, then start it again", job["error"])
        self.assertFalse([a for a in self.runner.ran if "tar -x" in " ".join(a)], "nothing copied")
        self.assertFalse(self.ran(servers.START))

    def test_a_home_not_running_is_started_whatever_changed(self):
        self.planned({"services": [], "why": {}, "full": "lighthouse/core/supervisor/supervisor.py"})
        s = self.servers(machine())
        self.kept(s)
        job = finished(self.jobs, s.serve("vm", port=4300))
        self.assertEqual(job["state"], "done", job)
        self.assertEqual(self.ran(servers.START)[0][-1], "''")


class ChangedSinceTest(unittest.TestCase):
    """core's changed_since, on a real checkout: what a copy carries that differs from a commit."""

    def test_committed_changed_and_untracked_files_since_a_commit(self):
        import subprocess
        repo = tempfile.mkdtemp(prefix="gx-changed-")
        self.addCleanup(shutil.rmtree, repo, True)
        g = lambda *a: subprocess.run(["git", "-C", repo, *a], check=True, capture_output=True)  # noqa: E731
        g("init", "-q")
        for name in ("a.py", "b.py", ".gitignore"):
            with open(os.path.join(repo, name), "w") as fh:
                fh.write("built/\n" if name == ".gitignore" else name)
        g("add", "-A")
        g("-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "one")
        first = subprocess.run(["git", "-C", repo, "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
        with open(os.path.join(repo, "c.py"), "w") as fh:
            fh.write("c")
        g("add", "c.py")
        g("-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "two")
        with open(os.path.join(repo, "a.py"), "w") as fh:     # changed, not committed
            fh.write("a2")
        os.makedirs(os.path.join(repo, "built"))
        for name in ("new.py", "built/out.js"):                # untracked: one carried, one ignored
            with open(os.path.join(repo, name), "w") as fh:
                fh.write(name)
        self.assertEqual(servers.R.changed_since(repo, first), ["a.py", "c.py", "new.py"])
        self.assertIsNone(servers.R.changed_since(repo, "0" * 40))
        self.assertIsNone(servers.R.changed_since(tempfile.gettempdir(), first))


class StopTest(Case):
    def test_stopping_runs_stop_all_there_and_drops_the_record_its_folders_left(self):
        s = self.servers(machine())
        finished(self.jobs, s.serve("vm"))
        job = finished(self.jobs, s.unserve("vm"))
        self.assertEqual(job["state"], "done", job)
        stop = self.ran(servers.STOP)[0]
        self.assertEqual(stop[-2:], ["/home/me/lighthouse", shlex.quote("~/.lighthouse")])
        self.assertIsNone(s.record("vm"))
        self.assertIn("stay", job["steps"][-1]["text"])
        self.assertFalse([a for a in self.runner.ran if "rm" in a])

    def test_stopping_one_never_started_is_refused(self):
        s = self.servers(machine())
        with self.assertRaises(rpc.NotFound):
            s.unserve("vm")


class StateTest(Case):
    def test_a_home_is_asked_there_and_its_answer_kept_a_while(self):
        s = self.servers(machine())
        finished(self.jobs, s.serve("vm"))
        got = s.servers()
        self.assertEqual([(g["machine"], g["state"], g["address"]) for g in got],
                         [("vm", "running", "http://127.0.0.1:4300")])
        s.servers()
        self.assertEqual(len(self.ran(servers.STATE)), 1, "asked once, then kept")

    def test_a_machine_not_reachable_is_not_asked(self):
        s = self.servers(machine())
        finished(self.jobs, s.serve("vm"))
        self.machines.machines["vm"]["state"] = "unreachable"
        self.assertEqual(s.servers()[0]["state"], "unreachable")
        self.assertFalse(self.ran(servers.STATE))

    def test_a_stopped_home_says_so(self):
        s = self.servers(machine(state="stopped"))
        finished(self.jobs, s.serve("vm"))
        self.assertEqual(s.servers()[0]["state"], "stopped")


class AddressTest(unittest.TestCase):
    def test_the_address_is_read_from_its_line_among_what_came_before(self):
        said = "lighthouse: started\n{not json\n" + json.dumps(ADDRESS) + "\n"
        self.assertEqual(servers.address_of(said), "http://127.0.0.1:4300")
        self.assertIsNone(servers.address_of("lighthouse: nothing\n"))
        self.assertIsNone(servers.address_of('{"url": "ftp://x"}'))

    def test_this_checkout_is_found(self):
        self.assertEqual(os.path.realpath(servers.checkout()), os.path.realpath(ROOT))


class LoginEnvTest(unittest.TestCase):
    """Lighthouse started there in the login shell's environment (LOGIN_ENV): run here, for real, with a stand-in shell."""

    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, True)

    def started(self, shell: str) -> dict:
        import subprocess
        env = {"PATH": "/usr/bin:/bin", "SHELL": shell, "LIGHTHOUSE_HOME": "/h/started", "BARE": "1"}
        out = subprocess.run([sys.executable, "-c", servers.LOGIN_ENV, "/usr/bin/env"], env=env, cwd=self.dir,
                             capture_output=True, text=True, timeout=30)
        self.assertEqual(out.returncode, 0, out.stderr)
        return dict(line.split("=", 1) for line in out.stdout.splitlines() if "=" in line)

    def test_the_login_shells_path_and_keys_are_had_and_the_starts_home_kept(self):
        shell = os.path.join(self.dir, "login-shell")
        with open(shell, "w") as fh:  # a login shell: its profile sets PATH, a key, and a home of its own; then -c
            fh.write('#!/bin/sh\nexport PATH="/home/me/.local/bin:$PATH" SOME_API_KEY=k LIGHTHOUSE_HOME=/h/profile\n'
                     'echo "a profile says things" >&2; echo "and on stdout"\nshift\nexec /bin/sh -c "$1"\n')
        os.chmod(shell, 0o755)
        env = self.started(shell)
        self.assertEqual(env["PATH"], "/home/me/.local/bin:/usr/bin:/bin")
        self.assertEqual(env["SOME_API_KEY"], "k")
        self.assertEqual(env["LIGHTHOUSE_HOME"], "/h/started", "what the start sets is kept over the profile's")
        self.assertEqual(os.path.realpath(env["PWD"]), os.path.realpath(self.dir))

    def test_a_shell_that_fails_leaves_the_environment_as_it_is(self):
        env = self.started(os.path.join(self.dir, "no-such-shell"))
        self.assertEqual((env["PATH"], env["BARE"], env["LIGHTHOUSE_HOME"]), ("/usr/bin:/bin", "1", "/h/started"))

    def test_start_runs_lighthouse_through_it(self):
        self.assertIn("-c " + shlex.quote(servers.LOGIN_ENV) + " .venv/bin/lighthouse", servers.START)


class AfterCopyTest(unittest.TestCase):
    """core's app_backends.after_copy, as the new copy runs it there: what each running backend runs, which restart."""

    def setUp(self):
        from lighthouse.core import app_backends as A
        self.A = A
        self.home = tempfile.mkdtemp(prefix="gx-after-")
        self.addCleanup(shutil.rmtree, self.home, True)
        self.applied = []
        self.running = {}
        for name, fake in (("running_backends", lambda home: self.running), ("installed_names", lambda home: set()),
                           ("apply", lambda home, r, s, k, say: self.applied.append((r, s, k)) or [])):
            p = unittest.mock.patch.object(A, name, fake)
            p.start()
            self.addCleanup(p.stop)
        self.marker = os.path.join(self.home, "run", A.COPIED)

    APPS = {"chat": {"name": "chat", "label": "Chat", "folder": "apps/chat", "command": ["node", "b.mjs"],
                     "code": "c2"},
            "files": {"name": "files", "label": "Files", "folder": "apps/files", "command": ["python3"], "code": "f1"}}

    def proc(self, pid, started):
        return {"process": f"app-{pid}", "pid": pid, "started": started}

    def test_with_no_copy_time_kept_every_running_backend_restarts(self):
        self.running = {"chat": self.proc(10, time.time())}
        got = self.A.after_copy(self.home, {"update": True, "old": {"chat": "c2"}, "apps": self.APPS})
        self.assertEqual([b["name"] for b in self.applied[0][0]], ["chat"])
        self.assertEqual(got["restarted"], ["Chat's backend"])
        self.assertTrue(os.path.exists(self.marker), "the copy's time kept")

    def test_started_after_the_copy_before_it_runs_that_copys_code_before_it_unknown_gone_stopped(self):
        os.makedirs(os.path.dirname(self.marker))
        open(self.marker, "w").close()
        os.utime(self.marker, (1000, 1000))
        self.running = {"chat": self.proc(10, 2000),      # after: runs the old copy's c1, now c2 -> restarts
                        "files": self.proc(11, 2000),     # after: runs f1, still f1 -> stays
                        "old": self.proc(12, 2000)}       # its app no longer shipped -> stopped
        got = self.A.after_copy(self.home, {"update": True, "old": {"chat": "c1", "files": "f1"}, "apps": self.APPS})
        restarts, stops, kept = self.applied[0]
        self.assertEqual([(b["name"], b["why"]) for b in restarts], [("chat", "its code changes")])
        self.assertEqual([b["name"] for b in stops], ["old"])
        self.assertEqual(kept, {"chat": {"pid": 10, "code": "c2"}, "files": {"pid": 11, "code": "f1"}})
        self.assertEqual((got["restarted"], got["stopped"]), (["Chat's backend"], ["Old's backend"]))
        self.assertGreater(os.stat(self.marker).st_mtime, 1000)
        self.applied.clear()
        self.running = {"files": self.proc(11, 500)}      # started before the copy before: unknown -> restarts
        self.A.after_copy(self.home, {"update": True, "old": {"files": "f1"}, "apps": self.APPS})
        self.assertEqual([(b["name"], b["why"]) for b in self.applied[0][0]],
                         [("files", "it still runs the code of before an earlier update")])

    def test_a_start_asks_the_supervisor_nothing_and_keeps_the_copys_time(self):
        self.running = {"chat": self.proc(10, time.time())}
        got = self.A.after_copy(self.home, {"update": False, "old": None, "apps": self.APPS})
        self.assertEqual((self.applied, got["restarted"]), ([], []))
        self.assertTrue(os.path.exists(self.marker))


class WorkTreeTest(unittest.TestCase):
    """core's WorkTree: a folder's files as a copy carries them, by the blobs git would make; an app's code from it."""

    def test_its_blobs_are_gits_and_an_apps_code_follows_its_files(self):
        import subprocess
        from lighthouse.core import app_backends as A
        repo = tempfile.mkdtemp(prefix="gx-work-")
        self.addCleanup(shutil.rmtree, repo, True)
        os.makedirs(os.path.join(repo, "apps", "memo"))
        files = {"apps/memo/app.toml": 'name = "memo"\nlabel = "Memo"\n[backend]\ncommand = ["python3", "-m", "m"]\n',
                 "apps/memo/m.py": "print(1)\n", "README.md": "r\n"}
        for path, text in files.items():
            with open(os.path.join(repo, path), "w") as fh:
                fh.write(text)
        g = lambda *a: subprocess.run(["git", "-C", repo, *a], check=True, capture_output=True)  # noqa: E731
        g("init", "-q")
        g("add", "-A")
        g("-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "one")
        work = A.WorkTree(repo, sorted(files))
        self.assertEqual(work.blobs, A.Tree(repo, "HEAD").blobs)
        before = A.shipped_codes(work, None)
        self.assertEqual((before["memo"]["label"], len(before["memo"]["code"])), ("Memo", 16))
        self.assertEqual(before["memo"]["code"], A.code_of(A.Tree(repo, "HEAD"), before["memo"], None))
        with open(os.path.join(repo, "apps/memo/m.py"), "w") as fh:
            fh.write("print(2)\n")
        self.assertNotEqual(A.shipped_codes(A.WorkTree(repo, sorted(files)), None)["memo"]["code"],
                            before["memo"]["code"])


class StartScriptTest(unittest.TestCase):
    """START run here, for real, on a stand-in copy: its python the venv's, its `lighthouse` a script saying an address and
    keeping what it was asked (<home>/asked)."""

    def start(self, what: str, supervisor_pid=None):
        import subprocess
        root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, root, True)
        code, home = os.path.join(root, "lighthouse"), os.path.join(root, "home")
        os.makedirs(os.path.join(code, ".venv", "bin"))
        os.symlink(sys.executable, os.path.join(code, ".venv", "bin", "python"))
        lighthouse = os.path.join(code, ".venv", "bin", "lighthouse")
        with open(lighthouse, "w") as fh:  # what `lighthouse restart` leaves: the address it serves at
            fh.write('#!/bin/sh\nmkdir -p "$LIGHTHOUSE_HOME/run"\necho started\necho "$@" > "$LIGHTHOUSE_HOME/asked"\n'
                     'echo \'{"url": "http://127.0.0.1:4300"}\' > "$LIGHTHOUSE_HOME/run/address.json"\n')
        os.chmod(lighthouse, 0o755)
        if supervisor_pid is not None:
            os.makedirs(os.path.join(home, "run"))
            with open(os.path.join(home, "run", "supervisor.pid"), "w") as fh:
                json.dump({"pid": supervisor_pid}, fh)
        env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "SHELL": os.path.join(root, "no-shell"), "HOME": root}
        ran = subprocess.run(["sh", "-c", servers.START, "sh", code, home, "4300", "gcpvm", what], env=env,
                             capture_output=True, text=True, timeout=60)
        self.assertEqual(ran.returncode, 0, ran.stdout + ran.stderr)
        with open(os.path.join(home, "asked")) as fh:
            asked = fh.read().split()
        return ran, home, asked

    def test_the_home_is_told_its_machines_name_then_started_and_its_address_said(self):
        ran, home, asked = self.start("--agents --web")             # (no supervisor runs: the flags dropped)
        with open(os.path.join(home, "machine.json")) as fh:
            self.assertEqual(json.load(fh), {"name": "gcpvm"})
        self.assertEqual(servers.address_of(ran.stdout), "http://127.0.0.1:4300")
        self.assertEqual(asked, ["--home", home, "restart", "--port", "4300", "--no-open"])

    def test_its_supervisor_running_what_the_change_restarts_is_restarted(self):
        _, home, asked = self.start("--agents --web", supervisor_pid=os.getpid())
        self.assertEqual(asked, ["--home", home, "restart", "--agents", "--web", "--port", "4300", "--no-open"])
        _, home, asked = self.start("--agents --web", supervisor_pid=2 ** 22 + 12345)   # (gone: none such)
        self.assertEqual(asked, ["--home", home, "restart", "--port", "4300", "--no-open"])


class LendTest(Case):
    """(27.3) This machine lent to the home started there: lent from the job's start (the way back answered), listed
    there through the machine's own transport, done once the home there reaches it; taken back: the way back ended at
    once, the machine removed there, its folder's supervisor here stopped."""

    def lending(self, **answers):
        s = self.servers(machine(**answers))
        self.ended = []
        s.on_unlent = self.ended.append
        self.stopped = []
        had = servers.stop_node
        servers.stop_node = lambda node: self.stopped.append(node) or "stopped"
        self.addCleanup(setattr, servers, "stop_node", had)
        finished(self.jobs, s.serve("vm"))
        return s

    def test_lending_lists_this_machine_there_and_is_done_once_it_is_reached(self):
        s = self.lending()
        self.assertFalse(s.lent("vm"))
        job = s.lend("vm", "mac1")
        self.assertTrue(s.lent("vm"), "lent from the start: the home there reaches it through the way back")
        job = finished(self.jobs, job)
        self.assertEqual(job["state"], "done", job)
        lend = self.ran(servers.LEND)[0]
        node = os.path.join(self.home, "windows", "vm", "node")
        self.assertEqual(lend[:2], ["ssh", "vm"])
        self.assertEqual(lend[-7:], ["/home/me/lighthouse", shlex.quote("~/.lighthouse"), "mac1", node,
                                     "/root/.lighthouse-node/run/back.sock", "''", "''"])   # (lent, 27.3: no client)
        self.assertEqual(job["result"], {"machine": "vm", "as": "mac1", "node": node})
        self.assertEqual([x["lent"] for x in s.servers()], ["mac1"])
        self.assertNotIn("window", s.servers()[0], "(1.8) a window here: nothing said")

    def test_lending_with_no_window_says_so_there(self):
        """(1.8, step 34c) a client with no window: its lending says so, and what is kept of it -- only where the home
        there listed it so: an older one did not, so it is kept as lent with a window, to be lent again once updated."""
        s = self.lending()
        job = finished(self.jobs, s.lend("vm", "mac1", window=False))
        self.assertEqual(job["state"], "done", job)
        self.assertEqual(self.ran(servers.LEND)[0][-1], "nowindow")
        self.assertEqual(s.servers()[0]["window"], False)

    def test_lending_with_no_window_to_an_older_home_keeps_no_word_of_it(self):
        s = self.lending(older=True)
        job = finished(self.jobs, s.lend("vm", "mac1", window=False))
        self.assertEqual(job["state"], "done", job)
        self.assertNotIn("window", s.servers()[0])
        self.assertIn("the home there runs an older Lighthouse", json.dumps(job["steps"]))

    def test_the_lend_script_says_no_window_only_where_its_lighthouse_knows_how(self):
        """(1.8) LEND run as it is there, its lighthouse a stand-in: `--no-window` passed to `machines add` where that
        lighthouse's help names it, never to an older one (which would refuse the add)."""
        for knows in (True, False):
            with self.subTest(knows=knows):
                code = tempfile.mkdtemp(prefix="gx-lend-")
                self.addCleanup(shutil.rmtree, code, True)
                os.makedirs(os.path.join(code, ".venv", "bin"))
                said = os.path.join(code, "said")
                stub = os.path.join(code, ".venv", "bin", "lighthouse")
                with open(stub, "w") as fh:
                    fh.write("#!/bin/sh\n"
                             'case "$*" in\n'
                             '  *"machines list --json"*) echo "[]" ;;\n'
                             '  *"machines add --help"*) echo "usage: add NAME [--client'
                             + (" [--no-window]" if knows else "") + ']" ;;\n'
                             f'  *"machines add"*) echo "$@" >> {shlex.quote(said)} ;;\n'
                             "esac\n")
                os.chmod(stub, 0o755)
                done = subprocess.run(["bash", "-c", servers.LEND, "lend", code, "~/.g", "mac1", "/n", "/s", "client",
                                       "nowindow"], capture_output=True, text=True, timeout=30)
                self.assertEqual(done.returncode, 0, done.stderr)
                with open(said) as fh:
                    added = fh.read()
                self.assertIn("machines add mac1 --home /n --client", added)
                self.assertEqual("--no-window" in added, knows, added)
                self.assertEqual("listed with no window" in done.stdout, knows, done.stdout)
        # (and with a window here: nothing said, and the script ends well -- as it always did)
        done = subprocess.run(["bash", "-c", servers.LEND, "lend", code, "~/.g", "mac1", "/n", "/s", "client", ""],
                              capture_output=True, text=True, timeout=30)
        self.assertEqual((done.returncode, "listed with no window" in done.stdout), (0, False), done.stderr)

    def test_one_never_started_or_not_reachable_or_misnamed_is_refused_and_not_lent(self):
        s = self.lending()
        with self.assertRaises(rpc.NotFound):
            s.lend("nowhere")
        with self.assertRaises(rpc.Invalid):
            s.lend("vm", "local")
        self.machines.machines["vm"]["there"] = None
        with self.assertRaises(rpc.Invalid):
            s.lend("vm", "mac1")
        self.assertFalse(s.lent("vm"))

    def test_a_home_listing_another_machine_by_that_name_refuses_and_it_is_not_lent(self):
        s = self.lending(lend=3)
        job = finished(self.jobs, s.lend("vm", "mac1"))
        self.assertEqual(job["state"], "failed")
        self.assertIn("lists another machine named mac1", job["error"])
        self.assertFalse(s.lent("vm"))
        self.assertEqual(self.ended, ["vm"], "what the way back ran for it ended")

    def test_one_not_reached_in_time_says_so(self):
        s = self.lending(lent="unreachable its far end did not start")
        with unittest.mock.patch.object(servers, "LEND_WAIT", 0.3), unittest.mock.patch.object(servers, "LENT_TICK",
                                                                                                0.05):
            job = finished(self.jobs, s.lend("vm", "mac1"))
        self.assertEqual(job["state"], "failed")
        self.assertIn("has not reached it", job["error"])
        self.assertIn("its far end did not start", job["error"])

    def test_taking_it_back_ends_the_way_back_at_once_removes_it_there_and_stops_its_folder(self):
        s = self.lending()
        finished(self.jobs, s.lend("vm", "mac1"))
        job = s.unlend("vm")
        self.assertEqual(self.ended, ["vm"], "ended before the job runs")
        self.assertFalse(s.lent("vm"))
        job = finished(self.jobs, job)
        self.assertEqual(job["state"], "done", job)
        self.assertEqual(self.ran(servers.UNLEND)[0][-4:],
                         ["/home/me/lighthouse", shlex.quote("~/.lighthouse"), "mac1",
                          shlex.quote(os.path.join(self.home, "windows", "vm", "node"))])
        self.assertEqual(self.stopped, [os.path.join(self.home, "windows", "vm", "node")])
        self.assertEqual(s.record("vm")["address"], "http://127.0.0.1:4300", "the home there kept")
        with self.assertRaises(rpc.NotFound):
            s.unlend("vm")

    def test_failed_server_deregistration_still_stops_the_local_node(self):
        s = self.lending(listed="taken")
        finished(self.jobs, s.lend("vm", "mac1"))
        job = finished(self.jobs, s.unlend("vm"))
        self.assertEqual(job["state"], "failed", job)
        self.assertIn("Could not confirm removal of the server registration", job["error"])
        self.assertEqual(self.stopped, [os.path.join(self.home, "windows", "vm", "node")])

    def test_serving_that_home_again_keeps_it_lent(self):
        s = self.lending()
        finished(self.jobs, s.lend("vm", "mac1"))
        job = finished(self.jobs, s.serve("vm"))
        self.assertEqual(job["state"], "done", job)
        self.assertTrue(s.lent("vm"))
        self.assertEqual(s.record("vm")["lent"]["as"], "mac1")

    def test_stopping_a_home_it_is_lent_to_takes_it_back_first(self):
        s = self.lending()
        finished(self.jobs, s.lend("vm", "mac1"))
        job = finished(self.jobs, s.unserve("vm"))
        self.assertEqual(job["state"], "done", job)
        order = [i for i, a in enumerate(self.runner.ran) for script in (servers.UNLEND, servers.STOP)
                 if has(a, script)]
        self.assertEqual(len(order), 2)
        self.assertEqual(order, sorted(order))
        self.assertEqual(self.ended, ["vm"])


class JoinTest(Case):
    """(step 32.1) A home already running there, joined -- this machine its client: its address and code folder read
    there and kept as joined; lending then works as for one started from here; a joined home is never stopped from
    here; what is said checked first."""

    def test_joining_keeps_its_address_and_code_as_joined_and_lending_uses_them(self):
        s = self.servers(machine())
        job = finished(self.jobs, s.join("vm", "~/.lighthouse-livetest"))
        self.assertEqual(job["state"], "done", job)
        self.assertEqual(self.ran(servers.JOIN)[0][-2:], [shlex.quote("~/.lighthouse-livetest"), shlex.quote("")])
        record = s.record("vm")
        self.assertEqual({k: record[k] for k in ("code", "home", "port", "address", "joined")},
                         {"code": "/srv/lighthouse", "home": "~/.lighthouse-livetest", "port": 4300,
                          "address": "http://127.0.0.1:4300", "joined": True})
        self.assertEqual([x["joined"] for x in s.servers()], [True])
        self.assertEqual((record["there"], record["sockets"]),           # (32.2a: its services' sockets there)
                         ("/root/.g", {"context": "/root/.g/run/context.sock", "agents": "/root/.g/run/lighthouse.sock"}))
        stopped = []
        had = servers.stop_node
        servers.stop_node = lambda node: stopped.append(node) or "stopped"
        self.addCleanup(setattr, servers, "stop_node", had)
        job = finished(self.jobs, s.lend("vm", "mac1"))
        self.assertEqual(job["state"], "done", job)
        lend = self.ran(servers.LEND)[0]
        self.assertEqual(lend[-7:-4], ["/srv/lighthouse", shlex.quote("~/.lighthouse-livetest"), "mac1"])
        self.assertEqual(lend[-2:], ["client", "''"], "(1.6, 32.3d1) a client's join lists it as a client there")
        job = finished(self.jobs, s.join("vm", "~/.lighthouse-livetest"))       # (again: still lent)
        self.assertEqual(job["state"], "done", job)
        self.assertEqual(s.record("vm")["lent"]["as"], "mac1")

    def test_a_joined_home_is_never_stopped_from_here(self):
        s = self.servers(machine())
        finished(self.jobs, s.join("vm"))
        with self.assertRaises(rpc.Invalid) as said:
            s.unserve("vm")
        self.assertIn("joined", str(said.exception))
        self.assertEqual(self.ran(servers.STOP), [])

    def test_no_home_running_there_is_said_and_nothing_kept(self):
        s = self.servers(machine(join=3))
        job = finished(self.jobs, s.join("vm"))
        self.assertEqual(job["state"], "failed")
        self.assertIn("no Lighthouse home runs", job["error"])
        self.assertIsNone(s.record("vm"))

    def test_what_is_said_is_checked_first(self):
        s = self.servers(machine())
        with self.assertRaises(rpc.NotFound):
            s.join("nowhere")
        with self.assertRaises(rpc.Invalid):
            s.join("vm", "relative/home")
        with self.assertRaises(rpc.Invalid):
            s.join("vm", "~/.lighthouse", "lighthouse")
        finished(self.jobs, s.serve("vm"))
        with self.assertRaises(rpc.Invalid) as said:
            s.join("vm")
        self.assertIn("started the home", str(said.exception))
        self.machines.add("here", ["python3"], "~/.lighthouse-node")
        with self.assertRaises(rpc.Invalid):
            s.join("here")


class LentNamesTest(unittest.TestCase):
    def test_its_name_is_its_home_s_for_its_machine_else_its_host_s(self):
        home = tempfile.mkdtemp(prefix="gx-own-")
        self.addCleanup(shutil.rmtree, home, True)
        with unittest.mock.patch("socket.gethostname", lambda: "Sep's MacBook.local"):
            self.assertEqual(servers.own_name(home), "Sep-s-MacBook")
            with open(os.path.join(home, "machine.json"), "w") as fh:
                json.dump({"name": "studio"}, fh)
            self.assertEqual(servers.own_name(home), "studio")
            with open(os.path.join(home, "machine.json"), "w") as fh:
                json.dump({"name": "local"}, fh)
            self.assertEqual(servers.own_name(home), "Sep-s-MacBook")

    def test_what_the_home_there_lists_is_read_as_ours_taken_free_or_its_state(self):
        import subprocess
        listed = json.dumps([{"name": "mac1", "reach": ["/g/.venv/bin/python", "-m", "lighthouse.core.link.back", "/s",
                                                        "python3"], "home": "/client/node",
                              "link": {"state": "reachable"}},
                             {"name": "vm2", "reach": ["ssh", "vm2", "python3"],
                              "link": {"state": "unreachable", "why": "gone"}}])

        def ask(*words):
            return subprocess.run([sys.executable, "-c", servers.LISTED, *words], input=listed.encode(),
                                  capture_output=True, check=True).stdout.decode().strip()
        self.assertEqual([ask("mac1"), ask("vm2"), ask("mac9")], ["ours", "taken", "free"])
        self.assertEqual([ask("mac1", "/client/node"), ask("mac1", "/another/node")], ["ours", "taken"])
        self.assertEqual([ask("mac1", "--state"), ask("vm2", "--state")], ["reachable", "unreachable gone"])

    def test_stopping_a_folder_stops_its_supervisor_and_what_it_runs(self):
        from lighthouse.core.clients import supervisor as sv
        from lighthouse.core.link import attach
        node = tempfile.mkdtemp(prefix="gx-nd-")
        self.addCleanup(shutil.rmtree, node, True)
        info, started = attach.supervisor(node)
        self.assertTrue(started)
        self.assertEqual(sv.running(node), info["pid"])
        self.assertIn("stopped", servers.stop_node(node))
        self.assertIsNone(sv.running(node))
        self.assertIn("nothing of it runs here", servers.stop_node(node))


class InterfaceTest(unittest.TestCase):
    def test_the_interface_has_the_calls_and_its_clients_are_current(self):
        ops = {op for op in dir(machines_client.Client) if not op.startswith("_")}
        self.assertTrue({"serve", "unserve", "servers", "lend", "unlend", "retry", "join", "instances", "use", "unuse",
                         "folders"} <= ops)
        self.assertEqual(machines_client.VERSION, "1.11")


if __name__ == "__main__":
    unittest.main()
