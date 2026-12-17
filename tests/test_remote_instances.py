"""(DESIGN.md, step 45, R4) A Lighthouse instance of a server made on another machine and kept from the server's
(lighthouse/core/machines/remote.py; `lighthouse server add <home there> --on <machine>`, `remove`, `update`, `status`, and
`lighthouse update`). The machine is a local stand-in -- its reach this Python, so what runs "there" runs here, in folders
of the test's own -- and the checkout copied a small one of the test's own (Lighthouse's home module and what it imports,
the copied code making the instance's home with it). Installing, building, starting, stopping and the apps' backends
there are played (servers.py's scripts, answered as their own tests answer them); the rest runs for real: the folders
looked at, the copy streamed in, the home made, the lists written, a purge removing exactly what an add made. One test
runs a real server -- its log service, db-watch and router -- whose machines service holds the instance's link once it
is listed, the far end listening in the instance's data folder, and stops once none is."""

import contextlib
import io
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unittest
import unittest.mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import _suite_home  # noqa: E402,F401 - the suite's home, never the user's, before anything reads one
from lighthouse.cli import server as server_cli, update  # noqa: E402
from lighthouse.core import home as homes  # noqa: E402
from lighthouse.core.clients import supervisor as sv  # noqa: E402
from lighthouse.core.db import changes, scope  # noqa: E402
from lighthouse.core.machines import client as clients, remote, runner as run, servers, store  # noqa: E402

PY = sys.executable
ENV = {k: v for k, v in os.environ.items() if not k.startswith(("LIGHTHOUSE_", "AG_")) and k != "PYTHONPATH"}
ADDRESS = {"url": "http://127.0.0.1:4377", "pid": 4242, "host": "127.0.0.1"}
#: what the copied checkout holds: Lighthouse's home module and what it imports (the copied code makes the home with it)
CODE = ["lighthouse/__init__.py", "lighthouse/core/__init__.py", "lighthouse/core/home.py", "lighthouse/utils/__init__.py",
        "lighthouse/utils/processes/__init__.py", "lighthouse/utils/processes/recorded.py",
        "lighthouse/utils/processes/darwin.py", "lighthouse/utils/processes/peer.py"]


def sh(cwd, *argv):
    return subprocess.run(argv, cwd=cwd, check=True, capture_output=True, text=True, env=ENV).stdout.strip()


class Played(run.Runner):
    """This machine's runner, but for servers.py's scripts that install, build, start, stop and restart Lighthouse there,
    and look at its Node and Python: answered here as said, each recorded."""

    PLAYED = {"check": servers.CHECK, "install": servers.INSTALL, "build": servers.BUILD, "start": servers.START,
              "stop": servers.STOP, "running": servers.RUNNING, "backends": servers.BACKENDS}

    PLAYED.update(standby=remote.STANDBY, standby_status=remote.STANDBY_STATUS)

    def __init__(self, fail=(), running=False, node="22.22.0"):
        self.fail, self.running, self.node = set(fail), running, node
        self.ran = []                       # (what, its arguments)

    def run(self, argv, input=b"", timeout=60):
        for what, script in self.PLAYED.items():
            if script in argv:
                args = list(argv[argv.index(script) + 2:])
                self.ran.append((what, args))
                if what in self.fail:
                    return run.Ran(1, b"", f"{what} failed: No space left on device\n".encode())
                return run.Ran(0, self.answer(what), b"")
        self.ran.append(("ran", list(argv)))
        return super().run(argv, input, timeout)

    def answer(self, what):
        if what == "check":
            return f"{self.node}\n3.11.9\n{os.path.expanduser('~')}\n".encode()
        if what == "start":
            return ("lighthouse: started\n" + json.dumps(ADDRESS) + "\n").encode()
        if what == "standby_status":
            return b'{"log.db": null, "lighthouse.db": {"seq": 1}}\n'
        if what == "running":
            return b"running\n" if self.running else b"stopped\n"
        if what == "backends":
            return json.dumps({"restarted": [], "stopped": [], "failed": [], "said": []}).encode() + b"\n"
        return b"done\n"

    def did(self, what):
        return [args for w, args in self.ran if w == what]


class Up(remote.Listing):
    """The server's list, its link said up (no machines service runs in these tests but the last's)."""

    def state(self, name):
        return {"state": "reachable"} if any(e["name"] == name for e in self.machines()) else {"state": "unlisted"}


class Case(unittest.TestCase):
    def setUp(self):
        path = unittest.mock.patch.dict(os.environ, {"PATH": os.path.dirname(PY) + os.pathsep + os.environ["PATH"]})
        path.start()                                     # (python3 there: this venv's, 3.11 or newer)
        self.addCleanup(path.stop)
        self.tmp = os.path.realpath(tempfile.mkdtemp(prefix="gx-r4-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.srv = os.path.join(self.tmp, "s")
        homes.mark_server(self.srv)
        self.near = os.path.join(self.tmp, "a")          # the instance here the command runs from
        os.makedirs(self.near)
        homes.point_data(self.near, self.srv)
        store.add(self.near, "vm", [PY, "-"], "~/.lighthouse-node")
        self.src = os.path.join(self.tmp, "src")         # this machine's checkout, as copied
        for rel in CODE + ["build.mjs", "pyproject.toml"]:
            os.makedirs(os.path.dirname(os.path.join(self.src, rel)), exist_ok=True)
            if rel.startswith("lighthouse/"):
                shutil.copy(os.path.join(ROOT, rel), os.path.join(self.src, rel))
            else:
                with open(os.path.join(self.src, rel), "w") as fh:
                    fh.write(rel + "\n")
        self.there = os.path.join(self.tmp, "vm")        # "the machine's" folders
        os.makedirs(self.there)
        self.home = os.path.join(self.there, "i")
        self.code = self.home + "-code"
        self.lines = []
        self.ensured = []

    def remote(self, runner=None, listing=None, ensure=True, instances=None):
        self.runner = runner or Played()
        return remote.Remote(self.srv, runner=self.runner, listing=listing or remote.Listing(self.srv),
                             ensure=lambda: self.ensured.append(1) or ensure,
                             said=remote.Said(self.lines.append), source=self.src, instances=instances)

    def added(self, **kw):
        r = self.remote(**{k: kw.pop(k) for k in ("runner", "listing") if k in kw})
        return r, r.add(self.home, "vm", kw.pop("scope", {"groups": ["g2", "g1"]}), start=kw.pop("start", False),
                        near=self.near, **kw)

    def nothing_made(self):
        self.assertFalse(os.path.exists(self.home), "no home made there")
        self.assertEqual(store.instances(self.srv), [], "no link listed")
        self.assertEqual(changes.copies(self.srv), {}, "no copy listed")
        self.assertEqual(remote.kept(self.srv), {}, "nothing kept")


class AddTest(Case):
    def test_standby_uses_replication_without_installing_the_platform(self):
        r, record = self.added(scope="whole", start=True, standby=True, listing=Up(self.srv))
        self.assertTrue(record["standby"])
        self.assertEqual(changes.copies(self.srv)[record["copy"]]["scope"], "whole")
        self.assertEqual(self.runner.did("standby"), [[self.code, self.home]])
        self.assertEqual(self.runner.did("build"), [])
        self.assertEqual(self.runner.did("start"), [])
        self.assertEqual(r.standby_positions("i"), {"log.db": None, "lighthouse.db": {"seq": 1}})
        self.assertIn("standby:", remote.lines(r.status())[0])
        self.assertEqual(r.plan(self.src, "future"), [])
        with self.assertRaisesRegex(remote.RemoteError, "is a server standby"):
            r.update("i")
        r.remove("i", purge=True)
        self.nothing_made()

    def test_add_makes_its_home_a_copys_data_folder_lists_its_link_and_copy_and_keeps_it(self):
        r, rec = self.added()
        self.assertEqual((rec["name"], rec["link"], rec["machine"], rec["home"], rec["code"]),
                         ("i", "vm-i", "vm", self.home, self.code))
        # its code: the checkout's files, the commit it is, and the mark that this server made it
        for rel in CODE + ["build.mjs"]:
            self.assertTrue(os.path.isfile(os.path.join(self.code, rel)), rel)
        with open(os.path.join(self.code, remote.CODE_MARK)) as fh:
            self.assertEqual(json.load(fh)["server"], self.srv)
        self.assertEqual([w for w, _ in self.runner.ran if w in ("install", "build")], ["install", "build"])
        self.assertEqual(self.runner.did("install"), [[self.code]])
        self.assertEqual(self.runner.did("start"), [], "not started: asked so")
        # its home: 0700, its id the copy's, data.json naming data/ relative, data/ a copy of this server's
        data = os.path.join(self.home, "data")
        self.assertEqual(os.stat(self.home).st_mode & 0o777, 0o700)
        self.assertEqual(os.stat(data).st_mode & 0o777, 0o700)
        self.assertEqual(homes.home_id(self.home), rec["copy"])
        with open(os.path.join(self.home, homes.DATA_FILE)) as fh:
            self.assertEqual(json.load(fh), {"folder": "data"})
        self.assertEqual(homes.data(self.home), data)
        with open(os.path.join(data, homes.ROLE_FILE)) as fh:
            role = json.load(fh)
        self.assertEqual(role, {"role": "copy", "server": self.srv, "copy": rec["copy"]})
        marked = os.path.join(self.tmp, "marked")
        remote.mark(marked, self.srv, rec["copy"])                  # (the helper R3's copy.mark takes over)
        with open(os.path.join(marked, homes.ROLE_FILE)) as fh:
            self.assertEqual(json.load(fh), role)
        self.assertFalse(homes.is_server(data))
        # the server's lists: the link (an instance), the copy with its scope; the record
        self.assertEqual(store.instances(self.srv), [{"name": "vm-i", "reach": [PY, "-"], "home": self.home,
                                                      "instance": True}])
        self.assertEqual(changes.copies(self.srv), {rec["copy"]: {"name": "i", "machine": "vm", "home": self.home,
                                                                  "scope": {"groups": ["g1", "g2"]}}})
        self.assertEqual(scope.scope_of(changes.copies(self.srv)[rec["copy"]]), {"g1", "g2"})
        self.assertTrue(changes.enabled(self.srv), "the database service records changes from now on")
        self.assertEqual(remote.COPIES_FILE, changes.COPIES_FILE, "R2's list, written apart")
        self.assertEqual(remote.kept(self.srv)["i"]["made"], {"home": "folder", "code": True})
        self.assertEqual(os.stat(os.path.join(self.srv, remote.FILE)).st_mode & 0o777, 0o600)
        self.assertEqual([e["name"] for e in store.load(self.near)], ["vm"], "the home it was asked from unchanged")
        self.assertTrue(self.ensured, "the server's services ensured once it lists an instance")
        said = "\n".join(self.lines)
        for step in ("Checking vm", "Copying Lighthouse to", "Installing it there", "Building its page there",
                     "Making the instance's home", "Listing it on the server", "Not started"):
            self.assertIn(step, said)

    def test_local_replica_keeps_the_selected_scope_and_rolls_back_a_failed_start(self):
        scope = {"groups": ["g1"]}
        operation = self.remote(runner=Played(fail=["start"]), listing=Up(self.srv))
        with self.assertRaisesRegex(remote.RemoteError, "what was made is undone"):
            operation.add(self.home, store.LOCAL, scope)
        self.nothing_made()
        operation = self.remote(listing=Up(self.srv))
        record = operation.add(self.home, store.LOCAL, scope)
        self.assertEqual(changes.copies(self.srv)[record["copy"]]["scope"], scope)
        self.assertEqual(record["address"], ADDRESS["url"])
        self.assertEqual(homes.home_id(self.home), record["copy"])
        operation.remove(record["name"], purge=True)
        self.nothing_made()

    def test_whole_and_a_name_of_its_own(self):
        _, rec = self.added(scope="whole", name="gcp-one", port=4390)
        self.assertEqual((rec["name"], rec["link"], rec["port"]), ("gcp-one", "vm-gcp-one", 4390))
        self.assertIsNone(scope.scope_of(changes.copies(self.srv)[rec["copy"]]), "whole")

    def test_refused_without_groups_or_whole_and_with_both_nothing_run(self):
        with self.assertRaisesRegex(remote.RemoteError, "--groups g1,g2 names the groups.*--whole copies every"):
            remote.scope_of(None, False)
        with self.assertRaisesRegex(remote.RemoteError, "say one of --groups and --whole"):
            remote.scope_of(["g1"], True)
        r = self.remote()
        for said in (None, {}, {"groups": []}):
            with self.assertRaisesRegex(remote.RemoteError, "--whole"):
                r.add(self.home, "vm", said, start=False, near=self.near)
        self.assertEqual(self.runner.ran, [], "nothing run there")
        self.nothing_made()
        err = io.StringIO()                                          # (the command says it, in one line)
        with contextlib.redirect_stderr(err):
            rc = server_cli.main(["--home", self.near, "add", self.home, "--on", "vm"])
        self.assertEqual(rc, 1)
        self.assertIn("--whole copies every group's to that machine, which is your call", err.getvalue())
        self.nothing_made()

    def test_a_machine_not_listed_and_one_too_old_are_refused(self):
        with self.assertRaisesRegex(remote.RemoteError, "nowhere: no machine of that name is listed here"):
            self.remote().add(self.home, "nowhere", "whole", start=False, near=self.near)
        with self.assertRaisesRegex(remote.RemoteError, "Node there is 18.19.0"):
            self.remote(runner=Played(node="18.19.0")).add(self.home, "vm", "whole", start=False, near=self.near)
        self.assertFalse(self.runner.did("install"))
        self.nothing_made()
        self.assertFalse(os.path.exists(self.code))

    def test_a_code_folder_there_not_made_for_this_server_is_refused_and_one_made_for_it_copied_into(self):
        os.makedirs(self.code)
        with open(os.path.join(self.code, "mine.txt"), "w") as fh:
            fh.write("someone's own checkout")
        with self.assertRaisesRegex(remote.RemoteError, "no `lighthouse server add` made it for this server's instances"):
            self.remote().add(self.home, "vm", "whole", start=False, near=self.near)
        self.assertEqual(os.listdir(self.code), ["mine.txt"], "nothing copied into it")
        self.nothing_made()
        with open(os.path.join(self.code, remote.CODE_MARK), "w") as fh:      # (made for this server, before)
            json.dump({"server": self.srv}, fh)
        _, rec = self.added()
        self.assertEqual(rec["made"]["code"], False, "copied into, not made")
        self.assertTrue(os.path.exists(os.path.join(self.code, "build.mjs")))

    def test_a_home_there_holding_anything_is_refused_an_empty_one_taken(self):
        os.makedirs(self.home)
        with open(os.path.join(self.home, "id.json"), "w") as fh:
            json.dump({"id": "an-earlier-instance"}, fh)
        with self.assertRaisesRegex(remote.RemoteError, "is there already on vm and holds something"):
            self.remote().add(self.home, "vm", "whole", start=False, near=self.near)
        self.assertFalse(os.path.exists(self.code))
        self.assertEqual(store.instances(self.srv), [])
        os.unlink(os.path.join(self.home, "id.json"))
        _, rec = self.added()
        self.assertEqual(rec["made"]["home"], "contents", "an empty folder taken: what it holds is add's")

    def test_a_failed_install_undoes_the_copy(self):
        with self.assertRaisesRegex(remote.RemoteError, "installing Lighthouse there failed.*what was made is undone"):
            self.added(runner=Played(fail={"install"}))
        self.assertFalse(os.path.exists(self.code), "the code folder it made, removed")
        self.nothing_made()
        self.assertIn("Undoing what was made", "\n".join(self.lines))

    def test_a_failed_start_undoes_everything_it_made_the_last_first(self):
        with self.assertRaisesRegex(remote.RemoteError, "Lighthouse did not start there.*what was made is undone"):
            self.added(runner=Played(fail={"start"}), listing=Up(self.srv), start=True)
        self.assertEqual(len(self.runner.did("stop")), 1, "Lighthouse stopped there, where its start was tried")
        self.assertFalse(os.path.exists(self.code))
        self.nothing_made()
        self.assertGreaterEqual(len(self.ensured), 2, "the server's services ensured again: none listed now")
        undone = self.lines[self.lines.index("  Undoing what was made"):]
        self.assertEqual([u.split(":")[0].strip() for u in undone[1:]],
                         ["Lighthouse there", "its record", "its copy", f"the link vm-i", f"its home {self.home} there",
                          f"Lighthouse's code {self.code} there"])

    def test_a_start_waits_for_the_link_then_starts_on_a_free_port_there(self):
        _, rec = self.added(listing=Up(self.srv), start=True)
        started = self.runner.did("start")
        self.assertEqual(len(started), 1)
        self.assertEqual(started[0][0:2], [self.code, self.home])
        self.assertEqual(started[0][3:], ["vm", ""])
        self.assertGreaterEqual(int(started[0][2]), remote.DEFAULT_PORT)
        self.assertEqual((rec["port"], rec["address"]), (int(started[0][2]), ADDRESS["url"]))
        self.assertEqual(remote.kept(self.srv)["i"]["address"], ADDRESS["url"])

    def test_a_start_with_no_link_up_fails_and_undoes(self):
        with unittest.mock.patch.object(remote, "LINK_WAIT", 0.5):
            with self.assertRaisesRegex(remote.RemoteError, "the link to the instance is not up.*machines service"):
                self.added(start=True)
        self.assertFalse(self.runner.did("start"))
        self.nothing_made()

    def test_a_path_under_this_machines_home_is_said_under_the_one_there(self):
        here = os.path.expanduser("~")
        self.assertEqual(remote.as_said_there(here + "/.lighthouse-vm"), "~/.lighthouse-vm")
        self.assertEqual(remote.as_said_there("/srv/g"), "/srv/g")
        self.assertEqual(remote._path_there("~/.lighthouse-vm", "/home/me", "h"), "/home/me/.lighthouse-vm")
        with self.assertRaisesRegex(remote.RemoteError, "a full path"):
            remote._path_there("rel/home", "/home/me", "the instance's home")


class RemoveTest(Case):
    def test_remove_takes_both_entries_out_and_purge_removes_exactly_what_add_made(self):
        _, rec = self.added()
        beside = [os.path.join(self.there, "keep.txt"), os.path.join(self.there, "i-other", "x")]
        for path in beside:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w") as fh:
                fh.write("not add's")
        got = self.remote().remove("vm-i", purge=True)              # (by its link's name too)
        self.assertEqual(got["name"], "i")
        self.assertEqual(self.runner.did("stop"), [[self.code, self.home]])
        self.assertFalse(os.path.exists(self.home))
        self.assertFalse(os.path.exists(self.code))
        for path in beside:
            self.assertTrue(os.path.exists(path), path)
        self.assertEqual(sorted(os.listdir(self.there)), ["i-other", "keep.txt"])
        self.nothing_made()
        self.assertFalse(changes.enabled(self.srv), "no copy listed: the server records nothing")
        self.assertTrue(self.ensured)

    def test_without_purge_the_folders_stay_and_a_stop_not_done_changes_nothing_unless_forced(self):
        self.added()
        with self.assertRaisesRegex(remote.RemoteError, "not stopped.*nothing was changed -- --force"):
            self.remote(runner=Played(fail={"stop"})).remove("i")
        self.assertEqual(len(store.instances(self.srv)), 1, "still listed")
        self.assertEqual(len(changes.copies(self.srv)), 1)
        self.remote(runner=Played(fail={"stop"})).remove("i", purge=True, force=True)
        self.nothing_made_but_the_folders()
        self.assertIn("not reached: they stay", "\n".join(self.lines))

    def nothing_made_but_the_folders(self):
        self.assertTrue(os.path.isdir(self.home) and os.path.isdir(self.code))
        self.assertEqual(store.instances(self.srv), [])
        self.assertEqual(changes.copies(self.srv), {})
        self.assertEqual(remote.kept(self.srv), {})

    def test_its_row_in_the_servers_instances_dropped_before_it_stops_and_put_back_where_the_stop_is_refused(self):
        """(the server's other instances count it gone as it stops: a home back to one instance follows nothing, I5b)"""
        _, rec = self.added()
        case = self

        class Rows:
            def __init__(self):
                self.did = []

            def drop(self, instance):
                self.did.append(("drop", instance, len(case.runner.did("stop"))))
                return {"id": instance, "name": "i"}

            def put(self, row):
                self.did.append(("put", row["id"]))

            def left(self, instance):
                return (2, 1)
        rows = Rows()
        with self.assertRaisesRegex(remote.RemoteError, "nothing was changed"):
            self.remote(runner=Played(fail={"stop"}), instances=rows).remove("i")
        self.assertEqual(rows.did, [("drop", rec["copy"], 0), ("put", rec["copy"])], "dropped before the stop, put back")
        rows.did.clear()
        self.remote(instances=rows).remove("i", purge=True)
        self.assertEqual(rows.did, [("drop", rec["copy"], 0)])
        self.assertEqual(self.runner.did("stop"), [[self.code, self.home]])
        self.assertIn("the server's instances no longer list it", "\n".join(self.lines))
        self.assertIn("its 2 agents and 1 app window stay in the list: they can be closed or discarded from any "
                      "instance's page", "\n".join(self.lines))

    def test_a_row_not_dropped_is_said_and_the_removal_goes_on(self):
        self.added()

        class Down:
            def drop(self, instance):
                raise OSError("the database service does not answer")
        self.remote(instances=Down()).remove("i")
        self.assertIn("its row in the server's instances not dropped (the database service does not answer)",
                      "\n".join(self.lines))
        self.assertEqual(store.instances(self.srv), [])

    def test_purge_leaves_a_home_not_this_copys_and_a_code_folder_another_instance_runs_from(self):
        _, rec = self.added()
        role = os.path.join(self.home, "data", homes.ROLE_FILE)
        with open(role, "w") as fh:
            json.dump({"role": "copy", "server": self.srv, "copy": "someone-else"}, fh)
        other = os.path.join(self.there, "j")
        self.remote().add(other, "vm", "whole", code=self.code, start=False, near=self.near)   # (the same code)
        self.remote().remove("i", purge=True)
        self.assertTrue(os.path.isdir(self.home), "not this copy's home: left")
        self.assertTrue(os.path.isdir(self.code), "j runs from it: left")
        said = "\n".join(self.lines)
        self.assertIn("is not the home this server's instance was made in: left as it is", said)
        self.assertIn(f"{self.code} stays: j runs from it", said)
        self.remote().remove("j", purge=True)
        self.assertFalse(os.path.exists(other))
        self.assertTrue(os.path.isdir(self.code), "j didn't make it (copied into): left")

    def test_one_not_kept_is_said(self):
        with self.assertRaisesRegex(remote.RemoteError, "nope: no Lighthouse instance on another machine"):
            self.remote().remove("nope")
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            self.assertEqual(server_cli.main(["--home", self.near, "remove", "nope"]), 1)
        self.assertIn("no Lighthouse instance on another machine of that name", err.getvalue())


class StatusTest(Case):
    def test_status_names_each_its_machine_its_link_and_what_it_holds(self):
        self.added()
        got = self.remote().status()
        self.assertEqual([(s["name"], s["machine"], s["link"], s["listed"], s["copied"], s["link_state"])
                          for s in got], [("i", "vm", "vm-i", True, True, None)])
        said = "\n".join(remote.lines(got))
        self.assertIn(f"i on vm  {self.home}  (not started)", said)
        self.assertIn("its link vm-i: down (the server's machines service doesn't run); holds the groups g1, g2", said)
        said = "\n".join(remote.lines(self.remote(listing=Up(self.srv)).status()))
        self.assertIn("its link vm-i: up", said)
        out = io.StringIO()                                          # (`lighthouse server status`, its server stopped)
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            server_cli.main(["--home", self.near, "status"])
        self.assertIn("i on vm", out.getvalue())
        self.assertEqual(server_cli.remote_lines(os.path.join(self.tmp, "none")), [])


@unittest.mock.patch.object(update, "node_version", lambda: ("v22.20.0", True))
class UpdateTest(Case):
    """`lighthouse update` on an instance whose server has an instance on another machine: the plan names it and what
    restarts there (less the server's own); its code brought up before the restart here, restarted after; one not
    reached, or whose supervisor's code changed, said and left; the update going on."""

    def setUp(self):
        super().setUp()
        from test_lighthouse_update import Repos
        self.r = Repos(self.tmp)
        self.r.clone()
        # (the checkout copied there is the one the update runs from: its files and its commits)
        for rel in CODE:
            with open(os.path.join(ROOT, rel)) as fh:
                self.r.write(rel, fh.read(), where=self.r.checkout)
        sh(self.r.checkout, "git", "add", "-A")
        sh(self.r.checkout, "git", "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "code")
        sh(self.r.upstream, "git", "pull", "-q", self.r.checkout, "main")
        sh(self.r.checkout, "git", "fetch", "-q")
        sh(self.r.checkout, "git", "branch", "-q", "-u", "origin/main")
        self.src = self.r.checkout
        self.live = sh(self.src, "git", "rev-parse", "HEAD")

    def kept_at(self, commit):
        if "i" not in remote.kept(self.srv):
            self.added()
        record = dict(remote.kept(self.srv)["i"], commit=commit)
        remote._keep(self.srv, record)
        return record

    def plan(self, up=True):
        with unittest.mock.patch.object(remote.Listing, "state",
                                        lambda s, name: {"state": "reachable"} if up else None):
            return update.plan(self.near, self.src, fetch=True)

    def change(self, rel):
        self.r.write(rel, "# changed\n")
        return self.r.commit(rel)

    def test_the_plan_names_it_and_what_restarts_there_less_the_servers(self):
        self.kept_at(self.live)
        self.change("lighthouse/core/db/server.py")                    # (the log service: the copy service there)
        p = self.plan()
        self.assertTrue(p["can"], p["why_not"])
        [item] = p["remote"]
        self.assertEqual((item["name"], item["machine"], item["state"]), ("i", "vm", "update"))
        self.assertIn("log", item["restarts"])
        self.assertFalse(set(item["restarts"]) & set(remote.NOT_THERE), "the server's own restart only here")
        self.assertIn("web", item["restarts"])
        self.assertIn("db-watch", [r["name"] for r in p["restarts"]], "here, the server's")
        said = update.said(p)
        self.assertRegex(said, "the instance i on vm: the log service, .*the platform and the hook servers restart "
                               "there, after the server -- its agents keep running")
        steps = [s["name"] for s in update.steps_of(p, True, [])]
        self.assertEqual(steps[:4], ["code", "build", "remote-code", "restart"])
        self.assertEqual(steps[4], "remote", "after the server's and this one's, before the other instances here")

    def test_a_supervisors_change_and_one_not_reached_are_said_and_not_updated(self):
        self.kept_at(self.live)
        self.change("lighthouse/core/supervisor/supervisor.py")
        p = self.plan()
        self.assertEqual(p["remote"][0]["state"], "full")
        self.assertIn("the instance i on vm: not updated -- Lighthouse's supervisor changed "
                      "(lighthouse/core/supervisor/supervisor.py), which ends every agent of it there: `lighthouse server "
                      "update i --full` does it", update.said(p))
        self.assertNotIn("remote", [s["name"] for s in update.steps_of(p, True, [])])
        p = self.plan(up=False)
        self.assertEqual(p["remote"][0]["state"], "unreachable")
        self.assertIn("the instance i on vm: not reached (the server's machines service doesn't answer) -- not "
                      "updated", update.said(p))
        self.assertEqual(update.remote_due(p), [])

    def test_up_to_date_here_one_behind_there_is_brought_up(self):
        self.kept_at("0" * 40)
        p = self.plan()
        self.assertTrue(p["up_to_date"])
        self.assertEqual(p["remote"][0]["state"], "update")
        self.assertEqual([s["name"] for s in update.steps_of(p, True, [])], ["remote-code", "remote"])
        self.kept_at(self.live)
        self.assertEqual(self.plan()["remote"][0]["state"], "current")

    def run_of(self, played):
        steps = []

        class Prog:
            def step(self, name, state, said=""):
                steps.append((name, state, said))
        run_ = type("Run", (), {"prog": Prog(), "home": self.near, "repo": self.src})()
        mine = remote.Remote(self.srv, runner=played, listing=Up(self.srv), said=remote.Said(self.lines.append),
                             source=self.src)
        return run_, steps, mine

    def test_the_update_brings_its_code_up_before_the_restart_and_restarts_what_changed_after(self):
        self.kept_at(self.live)
        target = self.change("lighthouse/agents/service/handlers.py")
        p = self.plan()
        sh(self.src, "git", "merge", "-q", "--ff-only", target)       # (the update's fast-forward, here)
        run_, steps, mine = self.run_of(Played(running=True))
        with unittest.mock.patch.object(update, "_remote_of", lambda r: mine):
            update._remote_code(run_, p)
            self.assertTrue(os.path.isfile(os.path.join(self.code, "lighthouse/agents/service/handlers.py")),
                            "the new code copied there")
            self.assertEqual(mine.runner.did("start"), [], "nothing restarted before this machine's restart")
            update._remote(run_, p)
        self.assertEqual([w for w, _ in mine.runner.ran if w != "ran"],
                         ["running", "install", "build", "start", "backends"])
        start = mine.runner.did("start")[0]
        self.assertEqual(start[4], "--agents --web", "what changed, `lighthouse restart`'s flags")
        self.assertEqual([(n, s) for n, s, _ in steps], [("remote-code", "running"), ("remote-code", "done"),
                                                         ("remote", "running"), ("remote", "done")])
        self.assertEqual(remote.kept(self.srv)["i"]["commit"], target)
        with open(os.path.join(self.code, clients.COMMIT_FILE)) as fh:
            self.assertEqual(fh.read().strip(), target)

    def test_one_not_reached_while_updating_is_said_and_the_update_goes_on(self):
        self.kept_at(self.live)
        self.change("lighthouse/agents/service/handlers.py")
        p = self.plan()
        run_, steps, mine = self.run_of(Played(fail={"running"}))
        with unittest.mock.patch.object(update, "_remote_of", lambda r: mine):
            update._remote_code(run_, p)                              # (never raises: the update goes on)
            update._remote(run_, p)
        self.assertEqual([(n, s) for n, s, _ in steps], [("remote-code", "running"), ("remote-code", "failed"),
                                                         ("remote", "failed")])
        self.assertIn("i: not reached", steps[1][2])
        self.assertFalse(mine.runner.did("install"))
        self.assertEqual(remote.kept(self.srv)["i"]["commit"], self.live, "kept where it is")

    def test_server_update_refuses_a_supervisors_change_unless_full_and_starts_one_not_running(self):
        self.kept_at(self.live)
        self.change("lighthouse/core/supervisor/supervisor.py")
        sh(self.src, "git", "pull", "-q", "--ff-only")
        mine = remote.Remote(self.srv, runner=Played(running=True), listing=Up(self.srv),
                             said=remote.Said(self.lines.append), source=self.src)
        with self.assertRaisesRegex(remote.RemoteError, "supervisor changed .* `lighthouse server update i --full`"):
            mine.update("i")
        self.assertFalse(mine.runner.did("install"))
        mine = remote.Remote(self.srv, runner=Played(running=True), listing=Up(self.srv),
                             said=remote.Said(self.lines.append), source=self.src)
        got = mine.update("i", full=True)
        self.assertEqual([w for w, _ in mine.runner.ran if w != "ran"], ["running", "stop", "install", "build",
                                                                          "start"])
        self.assertEqual(mine.runner.did("start")[0][4], "", "started fresh")
        self.assertEqual(got["commit"], sh(self.src, "git", "rev-parse", "HEAD"))
        mine = remote.Remote(self.srv, runner=Played(running=False), listing=Up(self.srv),
                             said=remote.Said(self.lines.append), source=self.src)
        mine.update("i")                                              # (its code this checkout's: started alone)
        self.assertEqual([w for w, _ in mine.runner.ran if w != "ran"], ["running", "start"])


def processes(folder):
    """What the folder's supervisor runs: {name: state}."""
    client = sv.connect(folder)
    try:
        return {p["name"]: p["state"] for p in client.list()}
    finally:
        client.close()


def stop_supervisor(folder):
    pid = sv.running(folder)
    if pid is None:
        return
    try:
        server_cli.stop(folder, wait=20) if homes.is_server(folder) else sv.connect(folder).shutdown()
    except Exception:  # noqa: BLE001
        pass
    if sv.running(folder) is not None and pid > 0:
        try:
            os.killpg(pid, signal.SIGKILL)
        except OSError:
            pass


class LiveServerTest(Case):
    """A real server: its machines service holds the instance's link once add lists it, the far end listening in the
    instance's data folder; removed, the link goes and the service stops."""

    def test_the_link_comes_up_as_it_is_added_and_goes_with_it(self):
        self.addCleanup(stop_supervisor, self.srv)
        got = server_cli.start(self.srv)
        self.assertEqual([(e.service, e.answers) for e in got], [("log", True), ("db-watch", True), ("router", True)])
        r = remote.Remote(self.srv, runner=Played(), ensure=lambda: server_cli.ensure(self.srv),
                          said=remote.Said(self.lines.append), source=self.src)
        with contextlib.redirect_stderr(io.StringIO()):
            rec = r.add(self.home, "vm", {"groups": ["g1"]}, start=True, near=self.near)
        self.assertEqual(rec["address"], ADDRESS["url"])
        self.assertTrue(os.path.exists(homes.upstream_db_socket(self.home)), "the far end listens in its data folder")
        self.assertEqual(r.listing.state("vm-i")["state"], "reachable")
        self.assertEqual(processes(self.srv).get("server-machines"), "running")
        said = "\n".join(remote.lines(r.status()))
        self.assertIn("its link vm-i: up; holds the group g1", said)
        with contextlib.redirect_stderr(io.StringIO()):
            r.remove("i", purge=True)
        self.assertEqual(store.instances(self.srv), [])
        deadline = time.time() + 20
        while time.time() < deadline and processes(self.srv).get("server-machines") not in (None, "exited", "stopped"):
            time.sleep(0.2)
        self.assertIn(processes(self.srv).get("server-machines"), (None, "exited", "stopped"),
                      "no instance listed: the server's machines service stopped")
        self.assertFalse(os.path.exists(self.home))
        self.assertFalse(os.path.exists(homes.upstream_db_socket(self.home)))


if __name__ == "__main__":
    unittest.main()
