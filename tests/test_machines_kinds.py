"""Machines added and removed by kind (lighthouse/core/machines: jobs.py, kinds.py, runner.py, copying.py, made.py; DESIGN.md,
"Step 25", 1). Each kind's reach and the transport made from it (quoted for a shell there, or not); a container's life
with Docker faked -- started with its label, Python tested in it, a folder copied in, the machine added, then removed:
the container deleted only if it carries that label -- what is kept, and that nothing is removed that was not made (a
machine added otherwise, a container not labelled its own, Lighthouse's folder on a machine that had one already); a folder
there already asked about first; a folder's files as copied (git's, else all) through a real tar; Python tested for
real here; what the Sandboxes app kept carried over once; and the whole of it through the service, with a local Python
as the other machine: added by the command kind with a folder copied in, connected, then removed with what it made."""

import io
import json
import os
import shlex
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import _suite_home  # noqa: E402,F401 - the suite's home, never the user's, before anything reads one
from lighthouse.core import home as homes  # noqa: E402
from lighthouse.core.machines import copying, kinds as K, machines_client, runner as run, service, store  # noqa: E402
from lighthouse.core.machines.jobs import Jobs  # noqa: E402
from lighthouse.core.machines.made import Made  # noqa: E402
from lighthouse.core.clients import supervisor as sv  # noqa: E402
from lighthouse.utils import rpc  # noqa: E402

GCLOUD = ["gcloud", "compute", "ssh", "--zone", "us-central1-f", "vm-1", "--project", "p-1", "--quiet", "--"]
PY = sys.executable


class FakeRunner:
    """Commands as the service would run them, recorded; each answered by `answer(argv, input)` -> (code, out, err).
    `stream` hands the feed a buffer, kept in `fed`."""

    def __init__(self, answer=None):
        self.ran = []
        self.fed = {}
        self.answer = answer or (lambda argv, data: (0, b"", b""))

    def run(self, argv, input=b"", timeout=60):
        self.ran.append(list(argv))
        code, out, err = self.answer(list(argv), input)
        return run.Ran(code, out, err)

    def stream(self, argv, feed, timeout=600):
        buf = io.BytesIO()
        feed(buf)
        self.ran.append(list(argv))
        self.fed[tuple(argv)] = buf.getvalue()
        code, out, err = self.answer(list(argv), b"")
        return run.Ran(code, out, err)

    def named(self, word):
        return [a for a in self.ran if word in a]


def probe_said(hostname="box", existed=False, version=(3, 11, 2), home_dir="/root"):
    return (0, (json.dumps({"python": list(version), "hostname": hostname, "home_dir": home_dir,
                            "there": f"{home_dir}/.lighthouse-node", "existed": existed}) + "\n").encode(), b"")


class FakeMachines:
    """The service's own list, played: machines listed and added (reachable at once), removed."""

    def __init__(self):
        self.machines = {}
        self.calls = []

    def listed(self):
        return {n: dict(m) for n, m in self.machines.items()}

    def add(self, name, reach, home, used=None, folders=None):
        self.calls.append(("add", name, list(reach), home))
        self.used_said = {**getattr(self, "used_said", {}), name: used}   # (1.7: what the add said of `used`)
        self.machines[name] = {"name": name, "reach": list(reach), "home": home, "state": "reachable",
                               "there": f"/root/{home.lstrip('~/')}", "python": [3, 11, 2], "machine": "box"}
        return self.machines[name]

    def remove(self, name):
        self.calls.append(("remove", name))
        return self.machines.pop(name, None) is not None


def finished(jobs, job):
    """Job `job` (as answered) run to its end -> it, as `jobs` says it then."""
    deadline = time.time() + 20
    while time.time() < deadline:
        got = [j for j in jobs.jobs() if j["id"] == job["id"]][0]
        if got["state"] != "running":
            return got
        time.sleep(0.02)
    raise AssertionError(f"job {job['title']} did not end")


class KindsTest(unittest.TestCase):
    def test_each_kind_its_reach(self):
        self.assertEqual(K.reach_of("ssh", {"host": "example.com", "user": "me"}),
                         ["ssh", "-o", "BatchMode=yes", "me@example.com", "python3"])
        self.assertEqual(K.reach_of("ssh", {"host": "box", "key": "/k/id", "port": "2222"}),
                         ["ssh", "-i", "/k/id", "-p", "2222", "-o", "BatchMode=yes", "box", "python3"])
        self.assertEqual(K.reach_of("gcloud", {"zone": "us-central1-f", "instance": "vm-1", "project": "p-1"}),
                         GCLOUD + ["python3"])
        self.assertEqual(K.reach_of("command", {"command": "ssh 'my box' python3 -"}), ["ssh", "my box", "python3"])
        for kind, fields in (("ssh", {}), ("ssh", {"host": "a b"}), ("ssh", {"host": "h", "port": "99999"}),
                             ("ssh", {"host": "h", "user": "a;b"}), ("gcloud", {"zone": "z", "instance": "i"}),
                             ("command", {"command": "  "}), ("command", {"command": "'open"}), ("vm", {})):
            with self.assertRaises(rpc.Invalid, msg=(kind, fields)):
                K.reach_of(kind, fields)

    def test_a_transport_is_the_reach_but_its_python_quoted_for_a_shell_there(self):
        ssh = K.transport_of(["ssh", "-o", "BatchMode=yes", "box", "python3"], "ssh")
        self.assertEqual(ssh, K.Transport(["ssh", "-o", "BatchMode=yes", "box"], True))
        self.assertEqual(K.transport_of([]), K.HERE)                                      # this machine
        self.assertEqual(K.transport_of(["python3", "-"]), K.HERE)                        # a Python here
        self.assertEqual(K.transport_of(["docker", "exec", "-i", "c", "python3"]),
                         K.Transport(["docker", "exec", "-i", "c"], False))              # no shell in between
        self.assertTrue(K.transport_of(GCLOUD + ["python3"]).shell)
        self.assertEqual(K.there(ssh, ["sh", "-c", "mkdir -p '/a b'"]),
                         ["ssh", "-o", "BatchMode=yes", "box", "sh", "-c", "'mkdir -p '\"'\"'/a b'\"'\"''"])
        self.assertEqual(K.there(K.HERE, ["sh", "-c", "x y"]), ["sh", "-c", "x y"])

    def test_a_containers_reach_is_its_hosts_and_docker_exec(self):
        self.assertEqual(K.container_reach(K.HERE, "lighthouse-c"), ["docker", "exec", "-i", "lighthouse-c", "python3"])
        vm = K.transport_of(GCLOUD + ["python3"], "gcloud")
        self.assertEqual(K.container_reach(vm, "lighthouse-c"),
                         GCLOUD + ["docker", "exec", "-i", "lighthouse-c", "python3"])
        inside = K.container_transport(vm, "lighthouse-c")
        self.assertTrue(inside.shell)
        self.assertEqual(K.there(inside, ["tar", "-x"]), GCLOUD + ["docker", "exec", "-i", "lighthouse-c", "tar", "-x"])
        self.assertEqual(K.container_name("c"), "lighthouse-c")

    def test_names(self):
        self.assertEqual(K.check_name(" box-1 "), "box-1")
        for bad in ("", "local", "-x", "a b", "a/b", 7):
            with self.assertRaises(rpc.Invalid):
                K.check_name(bad)
        with self.assertRaises(rpc.Invalid):
            K.check_name("vm", taken=["vm"])
        self.assertEqual(K.image_of({}), "python:3.11-slim")
        with self.assertRaises(rpc.Invalid):
            K.image_of({"image": "a b"})


class Case(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.mkdtemp(prefix="gx-mk-")
        self.addCleanup(shutil.rmtree, self.home, True)
        self.made = Made(self.home)
        self.machines = FakeMachines()

    def jobs(self, answer):
        self.runner = FakeRunner(answer)
        return Jobs(self.machines, self.runner, self.made, wait=lambda s: None)

    def kept(self):
        return self.made.machines()


def docker(labels=None, run_code=0, inspect_code=0, probe=None):
    """Docker and Python played: `docker run` starts (`run_code`), `docker inspect` says the label `labels[name]`, a
    Python run says `probe`."""
    labels = labels if labels is not None else {}

    def answer(argv, data):
        if "run" in argv and "docker" in argv:
            said = b"" if run_code == 0 else b"Conflict. The container name is in use"
            return (run_code, b"0123456789abcdef\n", said)
        if "inspect" in argv:
            name = argv[-1]
            if inspect_code:
                return (1, b"", b"Error: No such object: " + name.encode())
            return (0, (labels.get(name, "") + "\n").encode(), b"")
        if argv[-1] == "-" and b"supervisor.pid" in data:
            return (0, b'{"removed": true}\n', b"")
        if argv[-1] == "-":
            return probe or probe_said()
        return (0, b"", b"")
    return answer


class ContainerTest(Case):
    def test_a_container_started_tested_added_then_removed_with_it(self):
        jobs = self.jobs(docker(labels={"lighthouse-c1": "c1"}))
        job = finished(jobs, jobs.create("c1", "container", {}, home="~/.lighthouse-sbx"))
        self.assertEqual(job["state"], "done", job)
        here = "this Mac" if sys.platform == "darwin" else "this machine"
        self.assertEqual(job["title"], f"Adding c1, a container on {here}")
        self.assertEqual(self.runner.ran[0], ["docker", "run", "-d", "--name", "lighthouse-c1", "--label",
                                              "lighthouse.machine=c1", "python:3.11-slim", "sleep", "infinity"])
        self.assertEqual(self.runner.ran[1], ["docker", "exec", "-i", "lighthouse-c1", "python3", "-"])
        self.assertEqual(self.machines.calls[0],
                         ("add", "c1", ["docker", "exec", "-i", "lighthouse-c1", "python3"], "~/.lighthouse-sbx"))
        kept = self.kept()["c1"]
        self.assertEqual((kept["container"]["name"], kept["container"]["host"], kept["container"]["label"]),
                         ("lighthouse-c1", "local", "lighthouse.machine"))
        self.assertEqual((kept["hostname"], kept["python"], kept["made_home"]), ("box", "3.11.2", True))
        record = [r for r in jobs.details() if r["name"] == "c1"][0]
        self.assertEqual((record["made"], record["listed"], record["kind"], record["container"]["image"]),
                         (True, True, "container", "python:3.11-slim"))
        self.assertEqual([s["text"] for s in job["steps"]],
                         ["Starting a container from python:3.11-slim", "Checking Python there",
                          "Adding it to Lighthouse", "Connecting"])
        self.assertEqual(job["result"], {"machine": "c1", "folder": "/root"})
        self.assertEqual(os.stat(self.made.path).st_mode & 0o777, 0o600)

        self.runner.ran.clear()
        job = finished(jobs, jobs.delete("c1"))
        self.assertEqual(job["state"], "done", job)
        self.assertIn(("remove", "c1"), self.machines.calls)
        self.assertEqual(self.runner.ran, [
            ["docker", "inspect", "-f", '{{index .Config.Labels "lighthouse.machine"}}', "lighthouse-c1"],
            ["docker", "rm", "-f", "lighthouse-c1"]])
        self.assertNotIn("c1", self.kept())

    def test_on_a_vm_through_its_transport_a_folder_copied_in(self):
        folder = tempfile.mkdtemp(prefix="gx-mk-src-")
        self.addCleanup(shutil.rmtree, folder, True)
        with open(os.path.join(folder, "hello.txt"), "w") as fh:
            fh.write("hi\n")
        self.machines.machines["vm"] = {"name": "vm", "reach": GCLOUD + ["python3"], "home": "~/.lighthouse-node",
                                        "state": "reachable"}
        jobs = self.jobs(docker(labels={"lighthouse-c2": "c2"}))
        job = finished(jobs, jobs.create("c2", "container", {"on": "vm"}, folder=folder))
        self.assertEqual(job["state"], "done", job)
        self.assertEqual(self.runner.ran[0][:len(GCLOUD) + 3], GCLOUD + ["docker", "run", "-d"])
        dest = "/root/" + os.path.basename(folder)
        copy = [a for a in self.runner.ran if "tar" in " ".join(a)][0]
        self.assertEqual(copy, GCLOUD + ["docker", "exec", "-i", "lighthouse-c2", "sh", "-c",
                                         f"'mkdir -p '\"'\"'{dest}'\"'\"' && tar -x -C '\"'\"'{dest}'\"'\"''"])
        with tarfile.open(fileobj=io.BytesIO(self.runner.fed[tuple(copy)])) as tar:
            self.assertEqual(tar.getnames(), ["hello.txt"])
        self.assertEqual(self.machines.calls[0][2], GCLOUD + ["docker", "exec", "-i", "lighthouse-c2", "python3"])
        kept = self.kept()["c2"]
        self.assertEqual((kept["copied"]["to"], kept["copied"]["files"], kept["copied"]["how"]), (dest, 1, "folder"))
        self.assertEqual(kept["container"]["transport"], {"words": GCLOUD, "shell": True})
        self.assertEqual(kept["fields"], {"on": "vm"})
        self.assertIn(f"1 files (3 bytes) to {dest}", [s["said"] for s in job["steps"]])
        self.assertEqual(job["result"], {"machine": "c2", "folder": dest})

        # the host taken off the list: its container still removed through the transport kept
        del self.machines.machines["vm"]
        self.runner.ran.clear()
        job = finished(jobs, jobs.delete("c2"))
        self.assertEqual(job["state"], "done", job)
        self.assertEqual(self.runner.ran[-1], GCLOUD + ["docker", "rm", "-f", "lighthouse-c2"])

    def test_a_failed_add_deletes_the_container_it_started_and_keeps_nothing(self):
        jobs = self.jobs(docker(labels={"lighthouse-c3": "c3"}, probe=probe_said(version=(3, 8, 10))))
        job = finished(jobs, jobs.create("c3", "container"))
        self.assertEqual(job["state"], "failed")
        self.assertIn("Python there is 3.8.10", job["error"])
        self.assertEqual(self.runner.ran[-1], ["docker", "rm", "-f", "lighthouse-c3"])
        self.assertEqual(self.kept(), {})
        self.assertEqual(self.machines.calls, [])                    # never added

    def test_a_container_it_could_not_start_is_not_its_to_delete(self):
        jobs = self.jobs(docker(run_code=125))                       # (the name taken by a container of another's)
        job = finished(jobs, jobs.create("c4", "container"))
        self.assertEqual(job["state"], "failed")
        self.assertIn("Docker could not start it", job["error"])
        self.assertEqual(self.runner.named("rm"), [])
        self.assertEqual(self.runner.named("inspect"), [])
        self.assertEqual(self.kept(), {})


class NeverTheirsTest(Case):
    def test_a_machine_not_added_by_kind_is_not_removed(self):
        self.machines.machines["theirs"] = {"name": "theirs", "reach": ["ssh", "x", "python3"],
                                            "home": "~/.lighthouse-node", "state": "reachable", "python": [3, 9, 6]}
        jobs = self.jobs(docker())
        with self.assertRaises(rpc.Refused) as e:
            jobs.delete("theirs")
        self.assertIn("lighthouse machines remove theirs", e.exception.message)
        with self.assertRaises(rpc.NotFound):
            jobs.delete("nobody")
        self.assertEqual(self.machines.calls, [])
        record = [r for r in jobs.details() if r["name"] == "theirs"][0]
        self.assertEqual((record["made"], record["listed"], record["python"], record["kind"]),
                         (False, True, "3.9.6", None))

    def test_a_container_without_its_label_is_left(self):
        jobs = self.jobs(docker(labels={"lighthouse-c5": "c5"}))
        finished(jobs, jobs.create("c5", "container"))
        self.runner.answer = docker(labels={"lighthouse-c5": "someone-else"})
        self.runner.ran.clear()
        job = finished(jobs, jobs.delete("c5"))
        self.assertEqual(job["state"], "done", job)
        self.assertEqual(self.runner.named("rm"), [])
        self.assertIn("lighthouse-c5 is not the one Lighthouse started, so it was left", [s["said"] for s in job["steps"]])

    def test_a_container_gone_already_is_fine(self):
        jobs = self.jobs(docker(labels={"lighthouse-c6": "c6"}))
        finished(jobs, jobs.create("c6", "container"))
        self.runner.answer = docker(inspect_code=1)
        job = finished(jobs, jobs.delete("c6"))
        self.assertEqual(job["state"], "done", job)
        self.assertEqual(self.runner.named("rm"), [])

    def test_lighthouses_folder_there_deleted_only_where_adding_made_it(self):
        for existed, deleted in ((False, True), (True, False)):
            with self.subTest(existed=existed):
                jobs = self.jobs(docker(probe=probe_said(existed=existed)))
                name = f"s{int(existed)}"
                job = finished(jobs, jobs.create(name, "ssh", {"host": "example.com", "user": "me"}))
                self.assertEqual(job["state"], "done", job)
                self.assertEqual(self.kept()[name]["made_home"], not existed)
                self.runner.ran.clear()
                job = finished(jobs, jobs.delete(name))
                self.assertEqual(job["state"], "done", job)
                stops = [a for a in self.runner.ran if a[-1] == "-"]
                self.assertEqual(len(stops), 1 if deleted else 0)
                if deleted:
                    self.assertEqual(stops[0], ["ssh", "-o", "BatchMode=yes", "me@example.com", "python3", "-"])
                self.assertEqual(self.runner.named("docker"), [])

    def test_the_stop_program_deletes_the_folder_named(self):
        folder = tempfile.mkdtemp(prefix="gx-mk-home-")
        os.makedirs(os.path.join(folder, "run"))
        with open(os.path.join(folder, "run", "supervisor.pid"), "w") as fh:
            json.dump({"pid": 2 ** 22 + 7}, fh)                    # (no such process: passed over)
        got = subprocess.run([PY, "-"], input=run.STOP_LIGHTHOUSE.format(home=folder).encode(), capture_output=True,
                             timeout=30)
        self.assertEqual(json.loads(got.stdout), {"removed": True})
        self.assertFalse(os.path.exists(folder))

    def test_what_is_refused_before_any_job(self):
        self.machines.machines["vm"] = {"name": "vm", "reach": GCLOUD + ["python3"], "state": "unreachable"}
        jobs = self.jobs(docker())
        for args, said in ((("local", "ssh", {"host": "h"}), "the name"), (("vm", "ssh", {"host": "h"}), "taken"),
                           (("x", "vm", {}), "kind"), (("x", "ssh", {}), "the server: required"),
                           (("x", "container", {"on": "nowhere"}), "no such machine"),
                           (("x", "container", {"on": "vm"}), "not reachable now")):
            with self.subTest(args), self.assertRaises(rpc.Invalid) as e:
                jobs.create(*args)
            self.assertIn(said, e.exception.message)
        with self.assertRaises(rpc.Invalid):
            jobs.create("x", "ssh", {"host": "h"}, folder="/no/such/folder/here")
        with self.assertRaises(rpc.Invalid):
            jobs.create("x", "ssh", {"host": "h"}, folder=self.home, to="relative")
        self.assertEqual(jobs.jobs(), [])

    def test_one_job_a_machine_at_a_time(self):
        import threading
        gate = threading.Event()

        def slow(argv, data):
            gate.wait(10)
            return probe_said()
        jobs = self.jobs(slow)
        first = jobs.create("s", "ssh", {"host": "h"})
        with self.assertRaises(rpc.Refused) as e:                     # (not listed yet: its job runs)
            jobs.create("s", "ssh", {"host": "h"})
        self.assertIn("adding s is not done yet", e.exception.message)
        gate.set()
        self.assertEqual(finished(jobs, first)["state"], "done")


class FolderThereTest(Case):
    """A folder copied onto a server or VM where something is there already at the copy's place: the caller asked
    first -- into it, another folder (asked again where that is there too), or no copy."""

    def setUp(self):
        super().setUp()
        self.src = tempfile.mkdtemp(prefix="gx-mk-src-")
        self.addCleanup(shutil.rmtree, self.src, True)
        with open(os.path.join(self.src, "hello.txt"), "w") as fh:
            fh.write("hi\n")
        self.dest = "/home/u/" + os.path.basename(self.src)
        self.there = {self.dest, "/home/u/also"}                 # what is there on the VM

        def answer(argv, data):
            if argv[-1] == "-":
                return probe_said(hostname="vm", home_dir="/home/u")
            if any("if [ -e" in a for a in argv):              # (whether a path is there: its last word, quoted)
                return (0, b"there\n" if shlex.split(argv[-1])[0] in self.there else b"", b"")
            return (0, b"", b"")
        self.work = self.jobs(answer)

    def add(self):
        return self.work.create("vm", "gcloud", {"zone": "us-central1-f", "instance": "vm-1", "project": "p-1"},
                                folder=self.src)

    def asked(self, job):
        deadline = time.time() + 20
        while time.time() < deadline:
            got = [j for j in self.work.jobs() if j["id"] == job["id"]][0]
            if got["asking"]:
                return got["asking"]
            self.assertEqual(got["state"], "running", got)
            time.sleep(0.02)
        raise AssertionError("it asked nothing")

    def copies(self):
        return [shlex.split(a[-1])[0] for a in self.runner.ran if "tar -x" in a[-1]]

    def test_asked_first_another_folder_there_too_asked_again(self):
        job = self.add()
        asking = self.asked(job)
        self.assertEqual((asking["kind"], asking["folder"], asking["machine"], asking["source"]),
                         ("folder_there", self.dest, "vm", self.src))
        self.assertEqual(self.copies(), [])                           # nothing copied while it asks
        with self.assertRaises(rpc.Invalid):
            self.work.answer(job["id"], "other", "relative/x")
        with self.assertRaises(rpc.Invalid):
            self.work.answer(job["id"], "merge")
        self.work.answer(job["id"], "other", "/home/u/also")
        while self.asked(job)["folder"] != "/home/u/also":            # (there too: asked again)
            pass
        self.work.answer(job["id"], "other", "/home/u/fresh/")
        done = finished(self.work, job)
        self.assertEqual(done["state"], "done", done)
        self.assertEqual([s["said"] for s in done["steps"] if s["text"].startswith("Asking")],
                         ["to /home/u/also", "to /home/u/fresh"])
        self.assertEqual(self.copies(), ["mkdir -p '/home/u/fresh' && tar -x -C '/home/u/fresh'"])
        self.assertEqual(self.kept()["vm"]["copied"]["to"], "/home/u/fresh")
        self.assertIsNone(done["asking"])
        with self.assertRaises(rpc.NotFound):                         # (it asks nothing now)
            self.work.answer(job["id"], "into")

    def test_into_it_or_no_copy_as_answered(self):
        job = self.add()
        self.asked(job)
        self.work.answer(job["id"], "into")
        self.assertEqual(finished(self.work, job)["state"], "done")
        self.assertEqual(self.copies(), [f"mkdir -p '{self.dest}' && tar -x -C '{self.dest}'"])
        self.assertEqual(finished(self.work, self.work.delete("vm"))["state"], "done")
        self.runner.ran.clear()
        job = self.add()
        self.asked(job)
        self.work.answer(job["id"], "skip")
        done = finished(self.work, job)
        self.assertEqual(done["state"], "done", done)
        self.assertEqual(self.copies(), [])
        self.assertNotIn("copied", self.kept()["vm"])
        self.assertIn(("add", "vm", GCLOUD + ["python3"], "~/.lighthouse-node"), self.machines.calls)

    def test_a_folder_not_there_copied_unasked(self):
        self.there.clear()
        job = finished(self.work, self.add())
        self.assertEqual(job["state"], "done", job)
        self.assertEqual(self.copies(), [f"mkdir -p '{self.dest}' && tar -x -C '{self.dest}'"])
        self.assertFalse([s for s in job["steps"] if s["text"].startswith("Asking")])
        # (1.7, the user's: adding a machine does nothing else) added by kind as no client of this home
        self.assertEqual(list(self.machines.used_said.values()), [False])


class SaidTest(unittest.TestCase):
    def test_what_went_wrong_leaves_out_sshs_no_terminal_notice(self):
        ran = run.Ran(1, b"", (run.NO_TERMINAL + "\nThe full client did not start.\n").encode())
        self.assertEqual(ran.said(), "The full client did not start.")
        self.assertEqual(run.Ran(1, b"", (run.NO_TERMINAL + "\n").encode()).said(), "exit 1")
        # (the notice alone on stderr: what stdout says, as with no stderr)
        self.assertEqual(run.Ran(1, b"no Lighthouse there\n", (run.NO_TERMINAL + "\n").encode()).said(), "no Lighthouse there")
        # (its other stderr kept, stdout's then not)
        ran = run.Ran(1, b"out", f"warning: first\n{run.NO_TERMINAL}\nfailed\n".encode())
        self.assertEqual(ran.said(), "warning: first\nfailed")


class CarriedOverTest(unittest.TestCase):
    """What the Sandboxes app kept (its data folder's sandboxes.json) taken as the service's own, once."""

    def setUp(self):
        self.home = tempfile.mkdtemp(prefix="gx-mk-carry-")
        self.addCleanup(shutil.rmtree, self.home, True)
        folder = os.path.join(self.home, "apps", "sandboxes", "data")
        os.makedirs(folder)
        self.old = os.path.join(folder, "sandboxes.json")
        with open(self.old, "w") as fh:
            json.dump({"machines": {"c": {"kind": "container", "reach": ["docker", "exec", "-i", "lighthouse-c",
                                                                           "python3"],
                                          "form": {"image": "python:3.11-slim", "host": "local"},
                                          "container": {"name": "lighthouse-c", "host": "local", "image": "x",
                                                        "transport": {"words": [], "shell": False}}}},
                       "windows": {"w1": {"group": "g", "machine": "c"}}}, fh)

    def test_taken_once_its_containers_known_by_sandboxes_label(self):
        made = Made(self.home)
        self.assertEqual(made.carried, 1)
        c = made.machines()["c"]
        self.assertEqual(c["container"]["label"], "lighthouse.sandboxes")
        self.assertEqual(c["fields"], {"image": "python:3.11-slim", "host": "local"})
        self.assertNotIn("windows", made.read())
        made.drop("c")
        again = Made(self.home)                                        # (once: removed, not taken again)
        self.assertEqual((again.carried, again.machines()), (0, {}))
        runner = FakeRunner(docker(labels={"lighthouse-c": "c"}))
        made = Made(tempfile.mkdtemp(dir=self.home))
        made.put("c", {"kind": "container", "container": {"name": "lighthouse-c", "host": "local",
                                                           "transport": {"words": [], "shell": False},
                                                           "label": "lighthouse.sandboxes"}})
        jobs = Jobs(FakeMachines(), runner, made, wait=lambda s: None)
        self.assertEqual(finished(jobs, jobs.delete("c"))["state"], "done")
        self.assertEqual(runner.ran[0][3], '{{index .Config.Labels "lighthouse.sandboxes"}}')


class CopyingTest(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.mkdtemp(prefix="gx-mk-copy-")
        self.addCleanup(shutil.rmtree, self.folder, True)

    def write(self, rel, text="x"):
        path = os.path.join(self.folder, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as fh:
            fh.write(text)

    def test_a_git_repository_its_files_but_the_ignored_and_dot_git(self):
        self.write("a.py")
        self.write("sub/b.txt")
        self.write(".gitignore", "build/\n*.log\n")
        self.write("build/out.bin")
        self.write("debug.log")
        subprocess.run(["git", "init", "-q", self.folder], check=True)
        subprocess.run(["git", "-C", self.folder, "add", "a.py", ".gitignore"], check=True)
        self.write("new.md")                                       # not tracked, not ignored: copied too
        how, paths = copying.files_of(self.folder)
        self.assertEqual((how, paths), ("git", [".gitignore", "a.py", "new.md", "sub/b.txt"]))

    def test_another_folder_all_of_it(self):
        self.write("a.py")
        self.write("build/out.bin")
        os.symlink("a.py", os.path.join(self.folder, "link.py"))
        self.assertEqual(copying.files_of(self.folder), ("folder", ["a.py", "build/out.bin", "link.py"]))

    def test_copied_through_a_real_tar(self):
        self.write("a.py", "print(1)\n")
        self.write("sub/b.txt", "b\n")
        os.symlink("a.py", os.path.join(self.folder, "link.py"))
        dest = tempfile.mkdtemp(prefix="gx-mk-dest-")
        self.addCleanup(shutil.rmtree, dest, True)
        got = copying.copy_in(run.Runner(), K.HERE, self.folder, os.path.join(dest, "in"))
        self.assertEqual((got["how"], got["files"], got["bytes"]), ("folder", 3, 11))
        with open(os.path.join(dest, "in", "sub", "b.txt")) as fh:
            self.assertEqual(fh.read(), "b\n")
        self.assertEqual(os.readlink(os.path.join(dest, "in", "link.py")), "a.py")
        with self.assertRaises(rpc.Invalid):
            copying.copy_in(run.Runner(), K.HERE, self.folder, "relative/dest")

    def test_a_copy_says_the_commit_it_was_copied_from(self):
        """(32.3c2) A copy `serve` makes is no git checkout: the commit its source was at goes with it, so that its
        clients' commits can be checked against it (client.py's commit_of); a folder with neither says none."""
        from lighthouse.core.machines import client
        self.write("a.py", "print(1)\n")
        subprocess.run(["git", "init", "-q", self.folder], check=True)
        subprocess.run(["git", "-C", self.folder, "add", "a.py"], check=True)
        subprocess.run(["git", "-C", self.folder, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "a"],
                       check=True)
        made = client.commit_of(self.folder)
        self.assertRegex(made or "", r"^[0-9a-f]{40}$")
        dest = tempfile.mkdtemp(prefix="gx-mk-dest-")
        self.addCleanup(shutil.rmtree, dest, True)
        got = copying.copy_in(run.Runner(), K.HERE, self.folder, os.path.join(dest, "in"),
                              extra={client.COMMIT_FILE: (made + "\n").encode()})
        self.assertEqual((got["how"], got["files"]), ("git", 2))
        self.assertFalse(os.path.exists(os.path.join(dest, "in", ".git")))
        self.assertEqual(client.commit_of(os.path.join(dest, "in")), made)
        self.assertIsNone(client.commit_of(dest))                               # (neither git nor the file)
        with open(os.path.join(dest, client.COMMIT_FILE), "w") as fh:
            fh.write("not a commit\n")
        self.assertIsNone(client.commit_of(dest))


class ProbeTest(unittest.TestCase):
    def test_python_here_tested_for_real(self):
        got = run.probe(run.Runner(), [PY], "~/.lighthouse-mk-none")
        self.assertEqual(got["python"], ".".join(map(str, sys.version_info[:3])))
        self.assertEqual(got["home_dir"], os.path.expanduser("~"))
        self.assertFalse(got["existed"])

    def test_what_could_not_run_said(self):
        with self.assertRaises(rpc.Invalid) as e:
            run.probe(run.Runner(), [PY, "-c", "import sys; sys.exit('no python here')"], "~/x")
        self.assertIn("no python here", e.exception.message)
        with self.assertRaises(rpc.Invalid) as e:
            run.Runner().run(["no-such-command-here"])
        self.assertIn("is not on this machine", e.exception.message)

    def test_what_runs_there_is_python_3_9(self):
        import ast
        for program in (run.PROBE.format(home="~/x"), run.STOP_LIGHTHOUSE.format(home="~/x")):
            ast.parse(program, feature_version=(3, 9))


class ServiceTest(unittest.TestCase):
    """The whole of it through the service as `lighthouse start` runs it, over its socket: a local Python the other
    machine (the command kind), its Lighthouse folder and a folder copied in both the test's own; added, connected, its
    details said; then removed with what adding it made -- Lighthouse stopped there and its folder deleted, the copy
    left."""

    def setUp(self):
        from lighthouse.core import services
        self.tmp = tempfile.mkdtemp(prefix="gx-mks-")                 # (short: its sockets are in its folders)
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.home = os.path.join(self.tmp, "h")
        self.there = os.path.join(self.tmp, "m")
        os.makedirs(self.home)
        self.proc = sv.start(self.home, watch_stdin=True, env=dict(os.environ))
        self.addCleanup(self._end)
        self.owner = sv.connect(self.home)
        got = services.ensure(service.declared(), self.home, self.owner, services.environment(self.home))
        self.assertTrue(got.answers, got.said)
        self.client = machines_client.connect(homes.machines_socket(self.home))
        self.addCleanup(self.client.rpc.close)

    def _end(self):
        if sv.running(self.there):
            try:
                sv.connect(self.there).shutdown()
            except Exception:  # noqa: BLE001
                pass
        try:
            self.owner.close()
        except Exception:  # noqa: BLE001
            pass
        try:
            self.proc.stdin.close()
            self.proc.wait(15)
        except (OSError, subprocess.TimeoutExpired):
            self.proc.kill()

    def until_ended(self, job):
        deadline = time.time() + 90
        while time.time() < deadline:
            got = [j for j in self.client.jobs() if j["id"] == job["id"]][0]
            if got["state"] != "running":
                return got
            time.sleep(0.1)
        raise AssertionError(f"{job['title']} did not end")

    def test_added_by_the_command_kind_with_a_folder_then_removed_with_what_it_made(self):
        src = os.path.join(self.tmp, "src")
        os.makedirs(src)
        with open(os.path.join(src, "a.txt"), "w") as fh:
            fh.write("a\n")
        to = os.path.join(self.tmp, "copy")
        job = self.client.create("pyhere", "command", {"command": shlex.join([PY, "-"])}, folder=src, to=to,
                                 home=self.there)
        self.assertEqual((job["what"], job["machine"], job["state"]), ("add", "pyhere", "running"))
        done = self.until_ended(job)
        self.assertEqual(done["state"], "done", done)
        self.assertEqual(done["steps"][-1]["text"], "Connecting")
        self.assertIn("connected", done["steps"][-1]["said"])
        self.assertEqual(self.client.state("pyhere")[0]["state"], "reachable")
        self.assertEqual(store.load(self.home)[0]["reach"], [PY])
        with open(os.path.join(to, "a.txt")) as fh:
            self.assertEqual(fh.read(), "a\n")
        record = [r for r in self.client.details() if r["name"] == "pyhere"][0]
        self.assertEqual((record["made"], record["listed"], record["kind"], record["made_home"], record["copied"]["to"]),
                         (True, True, "command", True, to))
        self.assertTrue(os.path.isdir(self.there))
        with self.assertRaises(rpc.Invalid):                           # (its name taken now)
            self.client.create("pyhere", "command", {"command": PY})

        removed = self.until_ended(self.client.delete("pyhere"))
        self.assertEqual(removed["state"], "done", removed)
        self.assertEqual(store.load(self.home), [])
        self.assertFalse(os.path.exists(self.there))                   # Lighthouse's folder there: adding made it
        self.assertTrue(os.path.isfile(os.path.join(to, "a.txt")))     # the copy stays
        self.assertEqual(self.client.details(), [])


if __name__ == "__main__":
    unittest.main()
