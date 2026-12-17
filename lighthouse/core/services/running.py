"""Services, pools and jobs run through the supervisor (DESIGN.md, "Step 22", "How it runs"): the one place a
supervisor's spec of them is made -- its environment without the supervisor's own variables, this checkout first on
PYTHONPATH, `python -P -m <run>`, its folder, its log in the home's logs/ -- and the one `ensure`. Standard library,
lighthouse.core and lighthouse.utils alone.

    environment(home, base, more)       what a service or a job runs in (the rest of `spec`'s)
    spec(service, home, env, cwd)       the supervisor's spec of a service -- of a pool's front, for a pooled one
    ensure(service, home, client, ...)  started through the supervisor `client` reaches unless it runs, and waited for
                                        until it answers (a ping, for an rpc service: its pool's workers with it; else
                                        as its `answers` says) -> Ensured; a process of its name not started from its
                                        declaration (one of before) replaced first
    restart(service, home, client, ...) started again on the code on disk, from its declaration (a pool's front and
                                        workers stopped first), and waited for until it answers -> Ensured
    answers(service, home)              whether it answers now, as its `answers` says
    start_all(services, home, client, outside=())
                                        each ensured in the order of their `needs`; one whose need does not answer is
                                        not started. A need among `outside` -- another supervisor's: an instance's
                                        server's, DESIGN.md step 42 -- is waited for at its socket, never started
                                        (`waited`)
    waited(service, home)               one another supervisor runs (the server's) waited for at its socket until it
                                        answers -> Ensured, saying plainly where it does not
    stop(service, client)               stopped, its pool's workers after its front
    status(client, services)            what runs, as Running records: each service, each pool's workers (the keys each
                                        holds and its requests in flight, as its front says), each job; a declared
                                        service not running, "absent"
    run_job(job, args, home, client, wait)   one-off work through the supervisor: its output in logs/jobs/, its exit
                                        status collected once it ends (`wait`: how long to wait for it; 0, not at all:
                                        `job_done` later)
"""

import itertools
import json
import os
import socket
import sys
import time
from dataclasses import dataclass, field
from typing import Any, Dict, List, Mapping, Optional, Sequence

from lighthouse.core import home as homes
from lighthouse.core.clients import supervisor as sv
from lighthouse.utils import rpc

from .declared import Job, Service, service_socket, worker_name, worker_socket

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
JOB_WAIT = 60.0                 # how long one wait for a job lasts (`run_job` waits as many as it takes)

_jobs = itertools.count(1)


@dataclass
class Ensured:
    service: str
    socket: str
    pid: Optional[int]
    started: bool               # started now (else it ran already)
    answers: bool
    said: str                   # what to say of it ("" where it ran and answers)


@dataclass
class Running:
    name: str
    process: str                # "service", "worker" (a pool's) or "job"
    service: Optional[str]
    state: str                  # the supervisor's (running, stopping, waiting, exited), or "absent"
    pid: int = 0
    restarts: int = 0
    code: Optional[int] = None
    worker: Optional[int] = None
    job: Optional[str] = None
    keys: List[str] = field(default_factory=lambda: [])
    in_flight: int = 0


@dataclass
class JobRun:
    name: str                   # its process's name in the supervisor
    pid: int
    code: Optional[int]         # its exit status; None: not ended yet
    log: str


def environment(home: str, base: Optional[Mapping[str, str]] = None,
                more: Optional[Mapping[str, str]] = None) -> Dict[str, str]:
    """`base` (this process's environment by default) less the supervisor's own variables, this checkout first on
    PYTHONPATH, LIGHTHOUSE_HOME the home, and `more`."""
    env = sv.without_own(dict(os.environ if base is None else base))
    env["PYTHONPATH"] = os.pathsep.join([ROOT] + [p for p in env.get("PYTHONPATH", "").split(os.pathsep)
                                                  if p and p != ROOT])
    env["LIGHTHOUSE_HOME"] = home
    env.update(more or {})
    return env


def spec(service: Service, home: str, env: Optional[Mapping[str, str]] = None,
         cwd: Optional[str] = None) -> Dict[str, Any]:
    """The supervisor's spec of `service` (module doc); a pooled one's is its front's, which starts its workers."""
    made = environment(home, env, service.env)
    path = service_socket(home, service) if service.socket else ""
    log = os.path.join(homes.logs(home), service.log_name)
    labels: Dict[str, Any] = {**service.labels, "process": "service", "service": service.name, "socket": path}
    if service.pool is not None:
        pool = service.pool
        stem = service.log_name[:-4] if service.log_name.endswith(".log") else service.log_name
        declared = {"name": service.name, "home": home, "socket": path, "run": service.run, "args": list(service.args),
                    "workers": pool.workers, "key": pool.key, "idle": pool.idle, "stop_wait": service.stop_wait,
                    "start_wait": service.start_wait, "cwd": cwd or home, "labels": dict(service.labels),
                    "client": service.client,
                    "sockets": [worker_socket(home, service, n) for n in range(1, pool.workers + 1)],
                    "names": [worker_name(service, n) for n in range(1, pool.workers + 1)],
                    "logs": [os.path.join(homes.logs(home), f"{stem}-{n}.log") for n in range(1, pool.workers + 1)]}
        argv = [sys.executable, "-P", "-m", pool.front, "--declared", json.dumps(declared)]
        labels["pool"] = pool.workers
        client = True
    elif service.argv is not None:
        argv = [*(service.command or (sys.executable, "-P", "-m", service.run)), *service.argv]
        client = service.client
    else:
        argv = [sys.executable, "-P", "-m", service.run, "--home", home, "--socket", path, *service.args]
        client = service.client
    return {**service.more, "name": service.name, "argv": argv, "env": made, "cwd": cwd or service.cwd or home,
            "restart": service.restart, "stop_wait": service.stop_wait, "stop_order": service.stop_order, "log": log,
            "labels": labels, "client": client}


def answers(service: Service, home: str, timeout: float = 0.5) -> bool:
    """Whether `service` answers now, as its `answers` says (declared.py): a ping on its socket, its socket taking a
    connection, a port taking one; "none": never (its caller looks itself)."""
    how = service.answers
    if how == "rpc":
        return rpc.ping(service_socket(home, service), timeout) is not None
    if how == "socket":
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
            s.settimeout(timeout)
            try:
                s.connect(service_socket(home, service))
                return True
            except OSError:
                return False
    if how.startswith("port:"):
        with socket.socket() as s:
            s.settimeout(timeout)
            return s.connect_ex(("127.0.0.1", int(how[5:]))) == 0
    return False


def _listed(client: sv.Client, name: str) -> Optional[Dict[str, Any]]:
    return next((p for p in client.list() if p["name"] == name), None)


def declared_by(p: Mapping[str, Any], service: Service) -> bool:
    """Whether the supervisor's process `p` was started from `service`'s declaration (its spec's labels say so)."""
    labels = _labels(p)
    return labels.get("process") == "service" and labels.get("service") == service.name


def replace_foreign(service: Service, client: sv.Client, wait: Optional[float] = None) -> Optional[Dict[str, Any]]:
    """A process of `service`'s name the declaration did not start -- one of before it (the context server's router of
    step 21, under the name its declaration took) -- stopped, waited for and collected, so that `ensure` starts the
    declared one in its place: what it was, or None where there was none."""
    listed = _listed(client, service.name)
    if listed is None or declared_by(listed, service):
        return None
    if listed["state"] != "exited":
        client.stop(service.name)
        client.wait(service.name, (service.stop_wait if wait is None else wait) + 5.0)
    try:
        client.collect(service.name)
    except sv.Refused:
        pass
    return listed


def ensure(service: Service, home: str, client: sv.Client, env: Optional[Mapping[str, str]] = None,
           cwd: Optional[str] = None, wait: Optional[float] = None) -> Ensured:
    """`service` started through the supervisor unless it runs, and waited for until it answers (module doc). A
    process of its name its declaration did not start is replaced (`replace_foreign`)."""
    path = service_socket(home, service) if service.socket else ""
    replaced = replace_foreign(service, client)
    listed = _listed(client, service.name)
    started, pid = False, (listed or {}).get("pid")
    if listed is None or listed["state"] == "exited":
        if listed is not None:
            client.collect(service.name)
        try:
            got = client.start(spec(service, home, env, cwd))
            started, pid = True, got["pid"]
        except sv.Refused as exc:                   # (another client started it meanwhile)
            if "runs already" not in str(exc):
                raise
    elif service.answers == "none" or answers(service, home):
        return Ensured(service.name, path, pid, False, True, "")
    return _waited(service, home, client, path, pid, started, replaced, wait)


def _waited(service: Service, home: str, client: sv.Client, path: str, pid: Optional[int], started: bool,
            replaced: Optional[Dict[str, Any]], wait: Optional[float]) -> Ensured:
    """`service`, started (or found not answering), waited for until it answers -- or ends, or `wait` (its
    `start_wait`) is up."""
    log = os.path.join(homes.logs(home), service.log_name)
    where = path or service.answers
    how = (f" (started, pid {pid}" + (f", in place of pid {replaced.get('pid')}, not of its declaration"
                                      if replaced is not None else "") + ")") if started else ""
    if service.answers == "none":
        return Ensured(service.name, path, pid, started, True, f"{service.name} started{how}" if started else "")
    limit = service.start_wait if wait is None else wait
    end = time.monotonic() + limit
    while time.monotonic() < end:
        if answers(service, home):
            return Ensured(service.name, path, pid, started, True, f"{service.name} answers at {where}{how}")
        now = _listed(client, service.name)
        if now is not None and now["state"] == "exited":
            return Ensured(service.name, path, pid, started, False,
                           f"{service.name} ended ({now.get('code')}) before it answered; its log: {log}")
        time.sleep(0.05)
    return Ensured(service.name, path, pid, started, False,
                   f"{service.name} did not answer at {where} in {limit:g} s{how}; its log: {log}")


def restart(service: Service, home: str, client: sv.Client, env: Optional[Mapping[str, str]] = None,
            cwd: Optional[str] = None, wait: Optional[float] = None) -> Ensured:
    """`service` started again on the code on disk, from its declaration -- what runs under its name (of its
    declaration or of before) replaced by the supervisor in one step, its spec made anew; a pool's front and workers
    stopped, then ensured -- and waited for until the new one answers (module doc)."""
    if service.pool is not None:
        stop(service, client)
        return ensure(service, home, client, env, cwd, wait)
    listed = _listed(client, service.name)
    if listed is None or listed["state"] == "exited":
        return ensure(service, home, client, env, cwd, wait)
    before = listed.get("pid")
    client.restart(service.name, spec(service, home, env, cwd))     # (answered at once: the new one starts once the
    path = service_socket(home, service) if service.socket else ""       # old has ended)
    end = time.monotonic() + max(service.stop_wait + 5.0, 5.0)
    while time.monotonic() < end:
        now = _listed(client, service.name)
        if now is not None and now.get("pid") != before and now["state"] in ("running", "exited"):
            return _waited(service, home, client, path, now.get("pid"), True, None, wait)
        time.sleep(0.05)
    return Ensured(service.name, path, before, False, False,
                   f"{service.name} did not start again in {service.stop_wait + 5.0:g} s; its log: "
                   f"{os.path.join(homes.logs(home), service.log_name)}")


def in_order(services: Sequence[Service], outside: Sequence[Service] = ()) -> List[Service]:
    """`services`, each after those it needs (their order kept otherwise) -- a need among `outside` (another
    supervisor's) met before any. ValueError: a need not among either, or a circle of needs."""
    by_name = {s.name: s for s in services}
    elsewhere = {s.name for s in outside} - set(by_name)
    for s in services:
        unknown = [n for n in s.needs if n not in by_name and n not in elsewhere]
        if unknown:
            raise ValueError(f"{s.name} needs {', '.join(unknown)}: not declared")
    done: List[Service] = []
    placed: set[str] = set(elsewhere)
    while len(done) < len(services):
        ready = [s for s in services if s.name not in placed and all(n in placed for n in s.needs)]
        if not ready:
            raise ValueError("the services' needs go round: " + ", ".join(s.name for s in services if s.name not in placed))
        for s in ready:
            done.append(s)
            placed.add(s.name)
    return done


def start_all(services: Sequence[Service], home: str, client: sv.Client, env: Optional[Mapping[str, str]] = None,
              cwd: Optional[str] = None, outside: Sequence[Service] = ()) -> List[Ensured]:
    """Each ensured, in the order of `needs` (module doc) -- a need among `outside`, run by another supervisor (an
    instance's server's), waited for at its socket first and never started (`waited`), its Ensured before theirs."""
    named = {s.name for s in services}
    needed = {n for s in services for n in s.needs}
    elsewhere = [o for o in outside if o.name in needed and o.name not in named]
    order = in_order(services, outside)
    results: Dict[str, Ensured] = {o.name: waited(o, home) for o in elsewhere}
    for s in order:
        failed = [n for n in s.needs if not results[n].answers]
        if failed:
            results[s.name] = Ensured(s.name, service_socket(home, s) if s.socket else "", None, False, False,
                                      f"{s.name} not started: {', '.join(failed)} does not answer")
        else:
            results[s.name] = ensure(s, home, client, env, cwd)
    return [results[s.name] for s in [*elsewhere, *order]]


def waited(service: Service, home: str, wait: Optional[float] = None) -> Ensured:
    """`service`, which another supervisor runs -- a split home's server's (DESIGN.md step 42: the log service, for
    an instance's agents and context) -- waited for at its socket (`service_socket`: the server's run/) until it
    answers, `wait` at most (its start_wait); never started from here. Where it does not answer, said so, and how to
    start it."""
    path = service_socket(home, service)
    end = time.monotonic() + (service.start_wait if wait is None else wait)
    while not answers(service, home):
        if time.monotonic() >= end:
            return Ensured(service.name, path, None, False, False,
                           f"the server's {service.name} service does not answer at {path}: start it with lighthouse "
                           "server start")
        time.sleep(0.05)
    return Ensured(service.name, path, None, False, True, "")


def _labels(p: Mapping[str, Any]) -> Dict[str, Any]:
    return p.get("labels") or {}


def _workers_of(client: sv.Client, name: str) -> List[Dict[str, Any]]:
    return [p for p in client.list() if _labels(p).get("process") == "worker" and _labels(p).get("service") == name]


def stop(service: Service, client: sv.Client, wait: Optional[float] = None) -> None:
    """`service` stopped -- a pool's front first, so that it starts none of its workers again, then the workers --
    each waited for (`wait`, else its stop_wait and more) and collected."""
    grace = (service.stop_wait if wait is None else wait) + 5.0
    listed = _listed(client, service.name)
    if listed is not None:
        if listed["state"] != "exited":
            client.stop(service.name)
            client.wait(service.name, grace)
        try:
            client.collect(service.name)
        except sv.Refused:
            pass
    workers = _workers_of(client, service.name)
    for p in workers:
        if p["state"] != "exited":
            client.stop(p["name"])
    for p in workers:
        client.wait(p["name"], grace)
        try:
            client.collect(p["name"])
        except sv.Refused:
            pass


def status(client: sv.Client, services: Sequence[Service] = ()) -> List[Running]:
    """What runs (module doc)."""
    out: List[Running] = []
    fronts: Dict[str, Dict[str, Any]] = {}
    listed = client.list()
    for p in listed:
        labels = _labels(p)
        process = labels.get("process")
        if not isinstance(process, str) or process not in ("service", "worker", "job"):
            continue
        out.append(Running(str(p["name"]), process, labels.get("service"), str(p["state"]), int(p.get("pid") or 0),
                           int(p.get("restarts") or 0), p.get("code"), labels.get("worker"), labels.get("job")))
        if process == "service" and labels.get("pool") and p["state"] == "running":
            try:
                said = rpc.Client(str(labels["socket"]), timeout=2.0, connect_wait=0.5, reconnect=False, name="status")
            except rpc.Error:
                continue
            try:
                fronts[p["name"]] = said.call("pool", timeout=2.0)
            except rpc.Error:
                pass
            finally:
                said.close()
    for r in out:
        if r.process == "worker" and r.service in fronts:
            mine = next((w for w in fronts[r.service].get("workers", []) if w.get("n") == r.worker), None)
            if mine is not None:
                r.keys, r.in_flight = list(mine.get("keys") or []), int(mine.get("in_flight") or 0)
        elif r.process == "service" and r.name in fronts:
            r.in_flight = int(fronts[r.name].get("in_flight") or 0)
    names = {p["name"] for p in listed}
    for s in services:
        if s.name not in names:
            out.append(Running(s.name, "service", s.name, "absent"))
    return out


def run_job(job: Job, args: Sequence[str], home: str, client: sv.Client, wait: Optional[float] = None,
            env: Optional[Mapping[str, str]] = None, cwd: Optional[str] = None) -> JobRun:
    """`job` run with `args` through the supervisor (module doc): waited for until it ends (`wait`: at most that
    long; 0: not at all), its exit status collected."""
    name = f"job.{job.name}.{os.getpid()}.{next(_jobs)}"
    log = os.path.join(homes.logs(home), "jobs", job.log_name)
    got = client.start({"name": name, "argv": [sys.executable, "-P", "-m", job.run, *args],
                        "env": environment(home, env, job.env), "cwd": cwd or home, "restart": "never", "log": log,
                        "labels": {"process": "job", "job": job.name}})
    run = JobRun(name, got["pid"], None, log)
    if wait == 0:
        return run
    return job_done(client, run, wait)


def job_done(client: sv.Client, run: JobRun, wait: Optional[float] = None) -> JobRun:
    """`run` waited for (`wait` seconds at most; None: until it ends), its exit status collected once it has ended."""
    end = None if wait is None else time.monotonic() + wait
    while True:
        left = JOB_WAIT if end is None else max(0.01, min(JOB_WAIT, end - time.monotonic()))   # (0: forever)
        code = client.wait(run.name, left)
        if code is not None:
            client.collect(run.name)
            return JobRun(run.name, run.pid, code, run.log)
        if end is not None and time.monotonic() >= end:
            return run
