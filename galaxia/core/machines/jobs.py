"""Machines added and removed by kind (DESIGN.md, "Step 25", 1; from step 23.6's Sandboxes app): a server over SSH, a
gcloud VM, a container on the home's machine or on one added already, any command that runs Python there -- each add
and each remove a JOB of steps, run on a thread of its own, which a caller follows (`jobs`) and answers where it asks
(`answer`). Standard library, galaxia.core and galaxia.utils alone.

    Jobs(machines, runner, made)
      create(name, kind, fields, folder, to, home)   a machine added -> its job: a container started first (kind
                         "container"), Python tested there (3.9 or newer), a folder of the home's machine copied in --
                         where something is there already at the copy's place, the caller asked first: into it, another
                         folder, or no copy (the job's `asking`; `answer`) -- then the machine listed (the service's
                         own `add`), and its link watched coming up
      answer(job, choice, folder)   the answer to what a job asks: choice into | other | skip, `folder` another one's
                         full path there
      delete(name)       a machine added by kind taken off -> its job: unlisted, its container deleted -- only one it
                         started, still carrying its label -- or, where adding it made Lighthouse's folder there, Lighthouse
                         stopped there and that folder deleted; a folder copied onto a server stays
      jobs()             each job running, and each ended in the last JOB_KEPT s, oldest first
      details()          each machine listed, and each added by kind and not listed (an add cut off): what is known of
                         it, and whether Lighthouse made it (and so removes it)

It touches nothing it did not make: a machine not added by kind is refused (`lighthouse machines remove` takes it off the
list); a container is deleted only if it carries the label it was given for that machine; Lighthouse's folder on a
machine only if adding the machine made it. What it made it keeps (made.py). `machines` is the service's own list (its
`listed`, `add`, `remove`: service.py's Machines); `runner` runs commands here (runner.Runner; a test's fake)."""
import os
import posixpath
import secrets
import sys
import threading
import time
import traceback
from typing import Any, Callable, Dict, List, Mapping, Optional

from galaxia.utils import rpc

from . import copying, kinds as K, runner as run, store
from .made import Made

#: seconds a container's image may take to come and start
START_WAIT = 900
#: seconds the link to a machine just added is watched coming up
CONNECT_WAIT = 120
#: seconds a finished job is still told
JOB_KEPT = 600
#: seconds a job waits for the answer to what it asks
ASK_WAIT = 3600
#: what a job asks where something is there already at a copy's place: the answers it takes
CHOICES = ("into", "other", "skip")
#: whether a path is there, as `sh -c` says it (the path its $1): "there", else nothing
THERE = 'if [ -e "$1" ]; then echo there; fi'
#: the home's own machine, in words
HERE = "this Mac" if sys.platform == "darwin" else "this machine"


class Job:
    def __init__(self, what: str, machine: str, title: str):
        self.id = secrets.token_hex(6)
        self.what, self.machine, self.title = what, machine, title
        self.steps: List[Dict[str, Any]] = []
        self.state = "running"
        self.error = ""
        self.started = time.time()
        self.ended: Optional[float] = None
        self.result: Dict[str, Any] = {}
        self.asking: Optional[Dict[str, Any]] = None     # what it asks now
        self._answer: Dict[str, Any] = {}
        self._answered = threading.Event()
        self.lock = threading.Lock()

    def ask(self, question: Dict[str, Any], wait: float = ASK_WAIT) -> Dict[str, Any]:
        """`question` put to the caller, the job waiting -> the answer (`answered`). rpc.Invalid: none in `wait` s."""
        self._answered.clear()
        self._answer, self.asking = {}, {"id": secrets.token_hex(4), **question}
        try:
            if not self._answered.wait(wait):
                raise rpc.Invalid("no answer came in time")
            return dict(self._answer)
        finally:
            self.asking = None

    def answered(self, answer: Dict[str, Any]) -> None:
        self._answer = dict(answer)
        self._answered.set()

    def step(self, text: str) -> None:
        with self.lock:
            for s in self.steps:
                if s["state"] == "doing":
                    s["state"] = "done"
            self.steps.append({"text": text, "state": "doing", "said": ""})

    def said(self, text: str) -> None:
        with self.lock:
            if self.steps:
                self.steps[-1]["said"] = text

    def end(self, error: str = "") -> None:
        with self.lock:
            for s in self.steps:
                if s["state"] == "doing":
                    s["state"] = "failed" if error else "done"
            self.state = "failed" if error else "done"
            self.error = error
            self.ended = time.time()

    def to_dict(self) -> Dict[str, Any]:
        with self.lock:
            return {"id": self.id, "what": self.what, "machine": self.machine, "title": self.title,
                    "state": self.state, "error": self.error, "steps": [dict(s) for s in self.steps],
                    "started": self.started, "ended": self.ended, "result": dict(self.result),
                    "asking": dict(self.asking) if self.asking else None}


def _size(n: float) -> str:
    for unit in ("bytes", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.0f} {unit}" if unit == "bytes" else f"{n:.1f} {unit}"
        n /= 1024
    return f"{n} bytes"


def _version(v: Any) -> Optional[str]:
    if isinstance(v, (list, tuple)) and v:
        return ".".join(str(x) for x in v)
    return str(v) if isinstance(v, str) and v else None


class Jobs:
    def __init__(self, machines: Any, runner: Any, made: Made, wait: Callable[[float], None] = time.sleep):
        self.machines, self.runner, self.made, self.wait = machines, runner, made, wait
        self.running: Dict[str, Job] = {}
        self.lock = threading.Lock()

    # -- what is there

    def listed(self) -> Dict[str, Dict[str, Any]]:
        return dict(self.machines.listed())

    def jobs(self) -> List[Dict[str, Any]]:
        with self.lock:
            now = time.time()
            for jid in [j.id for j in self.running.values() if j.ended and now - j.ended > JOB_KEPT]:
                del self.running[jid]
            return [j.to_dict() for j in sorted(self.running.values(), key=lambda j: j.started)]

    def details(self) -> List[Dict[str, Any]]:
        listed = self.listed()
        made = self.made.machines()
        out = []
        for name in list(listed) + [n for n in made if n not in listed]:
            m, k = listed.get(name) or {}, made.get(name) or {}
            c = k.get("container") if isinstance(k.get("container"), dict) else None
            out.append({"name": name, "listed": name in listed, "made": bool(k), "kind": k.get("kind") or None,
                        "python": _version(k.get("python")) or _version(m.get("python")),
                        "hostname": k.get("hostname") or m.get("machine") or None,
                        "home_dir": k.get("home_dir") or None,
                        "made_home": bool(k["made_home"]) if "made_home" in k else None,
                        "added": k.get("added") if isinstance(k.get("added"), (int, float)) else None,
                        "container": {key: c.get(key) for key in ("name", "host", "image")} if c else None,
                        "copied": dict(k["copied"]) if isinstance(k.get("copied"), dict) else None})
        return out

    def transport(self, name: str, listed: Optional[Mapping[str, Dict[str, Any]]] = None) -> K.Transport:
        """What runs a command on machine `name`: the home's own, none; one added by kind, as it was kept; another,
        from its reach."""
        if name == store.LOCAL:
            return K.HERE
        k = self.made.machines().get(name)
        if k and k.get("transport"):
            return K.Transport.of(k["transport"])
        m = (listed if listed is not None else self.listed()).get(name)
        if m is None:
            raise rpc.NotFound(f"{name}: no such machine")
        return K.transport_of(m.get("reach") or [])

    # -- jobs

    def _job(self, what: str, machine: str, title: str, work: Callable[[Job], None]) -> Dict[str, Any]:
        with self.lock:
            busy = [j for j in self.running.values() if j.machine == machine and j.state == "running"]
            if busy:
                raise rpc.Refused(f"{machine}: {busy[0].title[0].lower()}{busy[0].title[1:]} is not done yet")
            job = Job(what, machine, title)
            self.running[job.id] = job

        def go() -> None:
            try:
                work(job)
                job.end()
            except rpc.Error as exc:
                job.end(exc.message or exc.kind)
            except Exception as exc:                       # noqa: BLE001 - said in its job, and in the log
                traceback.print_exc()
                job.end(f"{type(exc).__name__}: {exc}")
        threading.Thread(target=go, name=f"machines-{what}-{machine}", daemon=True).start()
        return job.to_dict()

    # -- adding a machine

    def create(self, name: str, kind: str, fields: Optional[Mapping[str, Any]] = None, folder: Optional[str] = None,
               to: Optional[str] = None, home: str = store.DEFAULT_HOME, folders: Optional[List[str]] = None
               ) -> Dict[str, Any]:
        """A machine added (module doc): what is said checked now (rpc.Invalid), the rest a job. (1.7) It is added as
        no client of this home (`used` false: the user's, 2026-12-07), its Lighthouse folders `folders` (none: the
        defaults)."""
        fields = dict(fields or {})
        listed = self.listed()
        made = self.made.machines()
        name = K.check_name(name, taken=[*listed, *made])
        if kind not in K.KINDS:
            raise rpc.Invalid(f"a machine's kind: one of {', '.join(K.KINDS)}, not {kind!r}")
        home = (home or "").strip() or store.DEFAULT_HOME
        folder = (folder or "").strip()
        if folder:
            folder = os.path.abspath(os.path.expanduser(folder))
            if not os.path.isdir(folder):
                raise rpc.Invalid(f"{folder}: no such folder on {HERE}")
        to = (to or "").strip()
        if to and not to.startswith("/"):
            raise rpc.Invalid(f"where to copy it: a full path there, not {to!r}")
        if kind == "container":
            host = K.text(fields, "on") or store.LOCAL
            if host != store.LOCAL and host not in listed:
                raise rpc.Invalid(f"{host}: no such machine to run the container on")
            if (made.get(host) or {}).get("kind") == "container":
                raise rpc.Invalid(f"{host} is a container itself: run the container on {HERE} or on a server")
            if host != store.LOCAL and listed[host].get("state") != "reachable":
                raise rpc.Invalid(f"{host} is not reachable now")
            plan: Dict[str, Any] = {"host": host, "host_t": self.transport(host, listed), "image": K.image_of(fields)}
            title = f"Adding {name}, a container on {HERE if host == store.LOCAL else host}"
        else:
            reach = K.reach_of(kind, fields)
            plan = {"reach": reach, "transport": K.transport_of(reach, kind)}
            title = f"Adding {name}"
        kept = {k: K.text(fields, k) for k in K.FIELDS[kind] if K.text(fields, k)}
        return self._job("add", name, title,
                         lambda job: self._add(job, name, kind, home, folder, to, kept, plan, folders))

    def _add(self, job: Job, name: str, kind: str, home: str, folder: str, to: str, fields: Dict[str, str],
             plan: Dict[str, Any], folders: Optional[List[str]] = None) -> None:
        record: Dict[str, Any] = {"kind": kind, "home": home, "added": time.time(), "fields": fields}
        started = False
        try:
            if kind == "container":
                host, host_t, image = plan["host"], plan["host_t"], plan["image"]
                cname = K.container_name(name)
                job.step(f"Starting a container from {image}")
                ran = self.runner.run(K.there(host_t, ["docker", "run", "-d", "--name", cname, "--label",
                                                       f"{K.LABEL}={name}", image, "sleep", "infinity"]),
                                      timeout=START_WAIT)
                if not ran.ok:
                    raise rpc.Invalid(f"Docker could not start it: {ran.said()}")
                started = True
                transport = K.container_transport(host_t, cname)
                reach = K.container_reach(host_t, cname)
                record.update({"reach": reach, "transport": transport.to_dict(),
                               "container": {"name": cname, "host": host, "transport": host_t.to_dict(),
                                             "image": image, "id": run.first_line(ran)[:12], "label": K.LABEL}})
                self.made.put(name, record)               # (removable from now on, should the rest fail)
            else:
                reach, transport = plan["reach"], plan["transport"]
                record.update({"reach": reach, "transport": transport.to_dict()})
            job.step("Checking Python there")
            info = run.probe(self.runner, reach, home)
            job.said(f"Python {info['python']} on {info['hostname']}")
            record.update({"hostname": info["hostname"], "python": info["python"], "home_dir": info["home_dir"],
                           "made_home": not info["existed"]})
            if folder:
                dest = self._copy_to(job, name, transport, folder, to or posixpath.join(
                    info["home_dir"], os.path.basename(folder.rstrip("/")) or "work"))
                if dest:
                    job.step(f"Copying {folder}")
                    copied = copying.copy_in(self.runner, transport, folder, dest)
                    job.said(f"{copied['files']} files ({_size(copied['bytes'])}) to {dest}"
                             + (", as git sees them" if copied["how"] == "git" else ""))
                    record["copied"] = copied
            job.step("Adding it to Lighthouse")
            self.machines.add(name, reach, home, used=False, folders=folders)
            self.made.put(name, record)
            job.result = {"machine": name, "folder": (record.get("copied") or {}).get("to") or info["home_dir"]}
        except BaseException:
            if started:                                     # (a container it started, for nothing: deleted)
                self._delete_container(record["container"], name)
                self.made.drop(name)
            raise
        job.step("Connecting")
        deadline = time.time() + CONNECT_WAIT
        while True:
            m = self.listed().get(name) or {}
            if m.get("state") == "reachable":
                job.said(f"connected: Lighthouse's folder there is {m.get('there') or home}")
                return
            if time.time() >= deadline:
                job.said(f"still connecting{': ' + str(m.get('why')) if m.get('why') else ''}")
                return
            self.wait(1.0)

    def _copy_to(self, job: Job, name: str, transport: K.Transport, folder: str, to: str) -> Optional[str]:
        """Where `folder` is copied on machine `name`: `to` -- or, where something is there already, what the caller
        says (the job asks): into it, another folder (asked again if that is there too), or no copy (None)."""
        while self._is_there(transport, to):
            job.step(f"Asking where to copy it: {to} is there already")
            said = job.ask({"kind": "folder_there", "folder": to, "machine": name, "source": folder})
            if said.get("choice") == "into":
                job.said(f"into {to}")
                return to
            if said.get("choice") == "skip":
                job.said("not copied")
                return None
            to = str(said.get("folder") or "")
            job.said(f"to {to}")
        return to

    def _is_there(self, transport: K.Transport, path: str) -> bool:
        """Whether something is at `path` on the transport's machine. rpc.Invalid: it could not be asked."""
        ran = self.runner.run(K.there(transport, ["sh", "-c", THERE, "sh", path]), timeout=run.PROBE_WAIT)
        if not ran.ok:
            raise rpc.Invalid(f"whether {path} is there could not be asked: {ran.said()}")
        return run.first_line(ran) == "there"

    def answer(self, job: str, choice: str, folder: Optional[str] = None) -> Dict[str, Any]:
        """The answer to what job `job` asks now (its `asking`): `choice` one of CHOICES; `folder` another one's full
        path there, for "other" -> the job."""
        with self.lock:
            j = self.running.get(job)
        if j is None or j.asking is None:
            raise rpc.NotFound(f"{job or 'which job?'}: no job asks anything now")
        if choice not in CHOICES:
            raise rpc.Invalid(f"the answer: one of {', '.join(CHOICES)}")
        said: Dict[str, Any] = {"choice": choice}
        if choice == "other":
            f = (folder or "").strip()
            if not f.startswith("/"):
                raise rpc.Invalid(f"where to copy it: a full path there, not {f!r}")
            said["folder"] = posixpath.normpath(f)
        j.answered(said)
        return j.to_dict()

    # -- removing one

    def delete(self, name: str) -> Dict[str, Any]:
        k = self.made.machines().get(name)
        if not k:
            if name in self.listed():
                raise rpc.Refused(f"Lighthouse did not set {name} up, so it leaves it as it is: "
                                  f"`lighthouse machines remove {name}` takes it off the list")
            raise rpc.NotFound(f"{name}: no such machine")
        return self._job("remove", name, f"Removing {name}", lambda job: self._remove(job, name, k))

    def _remove(self, job: Job, name: str, k: Dict[str, Any]) -> None:
        if name in self.listed():
            job.step("Taking it off Lighthouse's list")
            self.machines.remove(name)
        if k.get("container"):
            job.step(f"Deleting the container {k['container'].get('name')}")
            job.said(self._delete_container(k["container"], name))
        elif k.get("made_home") and k.get("reach"):
            home = k.get("home") or store.DEFAULT_HOME
            job.step(f"Stopping Lighthouse there and deleting {home}")
            ran = self.runner.run(list(k["reach"]) + ["-"], run.STOP_GALAXIA.format(home=home).encode(),
                                  run.PROBE_WAIT)
            if not ran.ok:
                raise rpc.Invalid(f"Lighthouse's folder there could not be deleted: {ran.said()}")
        if (k.get("copied") or {}).get("to") and not k.get("container"):
            job.step(f"The copied folder {k['copied']['to']} stays on {name}")
        self.made.drop(name)

    def _delete_container(self, c: Dict[str, Any], name: str) -> str:
        """Container `c` (as kept) deleted -- if it carries its label for `name` -> what was done."""
        host_t = K.Transport.of(c.get("transport"))
        cname = str(c.get("name") or "")
        label = str(c.get("label") or K.LABEL)
        if not cname.startswith(K.CONTAINER_PREFIX):
            return f"{cname}: not one Lighthouse names, left"
        ran = self.runner.run(K.there(host_t, ["docker", "inspect", "-f",
                                               '{{index .Config.Labels "' + label + '"}}', cname]), timeout=120)
        if not ran.ok:
            if "no such" in ran.said().lower():
                return f"{cname} was gone already"
            raise rpc.Invalid(f"Docker could not be asked about {cname}: {ran.said()}")
        if run.first_line(ran) != name:
            return f"{cname} is not the one Lighthouse started, so it was left"
        ran = self.runner.run(K.there(host_t, ["docker", "rm", "-f", cname]), timeout=300)
        if not ran.ok:
            raise rpc.Invalid(f"Docker could not delete {cname}: {ran.said()}")
        return f"{cname} deleted"
