"""The context service's jobs (DESIGN.md, step 22: "the context service's jobs"), each a process of its own that runs
one piece of work, then exits: a policy's background job -- one policy method -- how one is started (`start`), and
`PolicyJobs`, the `lighthouse.agents.context.interface.Jobs` a policy is given to start one without knowing how; and the
context model asked once (`complete`: the `complete` op's, waited for).

    python3 -P -m lighthouse.agents.context.jobs --factory MODULE:CALLABLE --group S --job NAME --id N
        [--properties JSON] [--path DIR ...]
    python3 -P -m lighthouse.agents.context.jobs complete --request FILE --answer FILE

A read must return quickly, but analysing a long history takes minutes of model calls, so a policy starts this
process (`start`) and goes on. Where the process that starts it was started by the home's supervisor with a token of
its own -- the context service's workers are -- the job is the supervisor's (core/services' `run_job`, the context
service's JOBS: `lighthouse status` lists it as it runs; its exit status collected once it ends; its output in the home's
logs/jobs/<its name>.log); elsewhere (a test, a command run outside the platform) it is a process of its own, detached,
its output in the same log. It runs from the checkout's root, which is first on its PYTHONPATH, with `-P`: the lighthouse
it imports is this one, whatever the caller's PYTHONPATH and working directory.

The factory is how the job gets the SAME policy the caller runs -- its format, model client, config and tokenizer --
which the package cannot know. It is imported (with each --path on sys.path) and called with the group if it takes an
argument, else with none; it returns a context manager (with `.policy` leading to the policy). The job decides nothing:
it calls `policy.<job>(group, properties, id)` -- the properties the policy started the job with. What a job does,
and what follows from its result, is the policy's method -- what a failed job leaves behind too (a claim released, a
verdict recorded), which the method records itself before it raises. The job only logs the failure.

THE CONTEXT MODEL ASKED ONCE (`complete`): the agent service's history jobs -- a summary, a skill, a memory -- asked of
the context service (its `complete` op), which runs this job and waits for it, as the caller waits for the op. The
request (the prompt, the system text, the call's purpose, effort and time, and the group, properties and caller's job
it is put to, named on the call's record: JOB_ENV) is written to a file of a private folder, the answer read back from
another -- {"text", "model", "error"} (lighthouse/agents/context/building.py's `Home.complete`) -- and the folder removed.
The job is stopped when the caller hangs up or cancels (rpc's `stopped()`), or once its time and a minute more are
over; its output, the job's log (logs/jobs/context-complete.log), as a build's is.
"""

import argparse
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import traceback
from typing import Any, Callable, Dict, List, Optional, Sequence, cast

from lighthouse.agents.context.interface.store import Jobs

from lighthouse.utils.imports import call, load

from .diagnostics import warn
from .models.calllog import JOB_ENV

#: The folder that holds lighthouse/ (this file is <it>/lighthouse/agents/context/jobs.py): first on a job's PYTHONPATH.
REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
RUN = "lighthouse.agents.context.jobs"

_supervisor: Any = None
_lock = threading.Lock()


def args_of(group: str, properties: Optional[Dict[str, Any]], job: str, job_id: int, *, factory: str,
            paths: Sequence[str] = ()) -> List[str]:
    """The job's arguments: run the policy method `job` for `job_id` (a build id, or the row id of the message to check)
    on `group`, with `properties`, getting the policy from `factory` ("module:callable"), with each of `paths` on
    sys.path."""
    out = ["--factory", factory, "--group", group, "--job", job, "--id", str(job_id)]
    if properties:
        out += ["--properties", json.dumps(properties)]
    for path in paths:
        out += ["--path", path]
    return out


def command(group: str, properties: Optional[Dict[str, Any]], job: str, job_id: int, *, factory: str,
            paths: Sequence[str] = ()) -> List[str]:
    """The job's command line, as a process of its own runs it."""
    return [sys.executable, "-P", "-m", RUN, *args_of(group, properties, job, job_id, factory=factory,
                                                     paths=paths)]


def _client() -> Any:
    """This process's client of the supervisor that started it with a token of its own; None where none did."""
    global _supervisor
    from lighthouse.core.clients import supervisor as sv
    with _lock:
        if _supervisor is not None and _supervisor.lost is None:
            return _supervisor
        found = sv.supervised()
        _supervisor = sv.Client(*found) if found is not None else None
        return _supervisor


def log_of(job: str, home: str) -> str:
    """Where a job's output goes: the home's logs/jobs/<its name>.log (the context service's JOBS)."""
    from lighthouse.core import home as homes
    from . import service
    return os.path.join(homes.logs(home), "jobs", service.job(job).log_name)


def start(group: str, properties: Optional[Dict[str, Any]], job: str, job_id: int, *, factory: str,
          paths: Sequence[str] = (), home: Optional[str] = None) -> str:
    """The job started (module doc), not waited for: through the supervisor where this process has one, else a process
    of its own. What it is ("job.<name>...", the supervisor's; "pid N" of its own). OSError: it could not be started."""
    from lighthouse.core import home as homes
    from lighthouse.core.services import run_job
    from . import service
    home = home or homes.lighthouse_home()
    given = args_of(group, properties, job, job_id, factory=factory, paths=paths)
    client = _client()
    if client is not None:
        try:
            run = run_job(service.job(job), given, home, client, wait=0, cwd=REPO)
        except Exception as exc:  # noqa: BLE001 - the supervisor refused it, or is gone: a process of its own
            warn(f"{job} {job_id} for {group}: not started through the supervisor ({exc!r}); started alone")
        else:
            threading.Thread(target=_collect, args=(client, run), name=f"job-{run.name}", daemon=True).start()
            return run.name
    return f"pid {spawn(group, properties, job, job_id, factory=factory, paths=paths, home=home)}"


def _collect(client: Any, run: Any) -> None:
    from lighthouse.core.services import job_done
    try:
        job_done(client, run)
    except Exception:  # noqa: BLE001 - the supervisor gone: its jobs with it
        pass


def spawn(group: str, properties: Optional[Dict[str, Any]], job: str, job_id: int, *, factory: str,
          paths: Sequence[str] = (), home: Optional[str] = None) -> int:
    """The job as a process of its own, detached from the caller, which does not wait: its pid. Its output in the
    home's logs/jobs/. OSError if it cannot be started."""
    from lighthouse.core import home as homes
    log = log_of(job, home or homes.lighthouse_home())
    os.makedirs(os.path.dirname(log), exist_ok=True)
    env = dict(os.environ)
    env["PYTHONPATH"] = os.pathsep.join([REPO] + [p for p in env.get("PYTHONPATH", "").split(os.pathsep)
                                                  if p and p != REPO])
    with open(log, "a", encoding="utf-8") as out:
        proc = subprocess.Popen(command(group, properties, job, job_id, factory=factory, paths=paths), cwd=REPO,
                                env=env, stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.STDOUT,
                                start_new_session=True)
    return proc.pid


class PolicyJobs(Jobs):
    """`lighthouse.agents.context.interface.Jobs`, as the context side gives a policy: each job started (`start`), getting
    the same policy from `factory` (the home's `manager`, with `paths` on sys.path) and calling its method of the job's
    name."""

    def __init__(self, factory: str, paths: Sequence[str] = ()):
        self.factory, self.paths = factory, list(paths)

    def start(self, gatherer_id: str, properties: Optional[Dict[str, Any]], job: str, job_id: int) -> None:
        start(gatherer_id, properties, job, job_id, factory=self.factory, paths=self.paths)   # (the contract's name)


def unwrap(manager: Any) -> Any:
    """The policy inside whatever the factory returned: through a manager's `.policy`."""
    while hasattr(manager, "policy"):
        manager = manager.policy
    return manager


# -------------------------------------------------------------------------------------------- the context model, once

COMPLETE = "complete"               # the job's name: its log, logs/jobs/context-complete.log (the service's JOBS)
SLACK = 60.0                        # how much longer than its own time a job is waited for before it is stopped
POLL = 0.25                         # how often a job waited for is looked at (its end, its caller's hang-up)


def complete(group: str, prompt: str, *, system: str = "", purpose: str = "complete", effort: str = "",
             timeout: float = 900.0, properties: Optional[Dict[str, Any]] = None, job: Optional[str] = None,
             home: Optional[str] = None, stopped: Optional[Callable[[], bool]] = None) -> Dict[str, str]:
    """The context model asked once, as a job (module doc), waited for: {"text", "model", "error"}. "stopped" its error
    where `stopped()` turned true first (its caller hung up), or its time ran out."""
    from lighthouse.core import home as homes
    home = home or homes.lighthouse_home()
    folder = tempfile.mkdtemp(prefix="lighthouse-complete-")
    try:
        request, answer = os.path.join(folder, "request.json"), os.path.join(folder, "answer.json")
        with open(request, "w", encoding="utf-8") as fh:
            json.dump({"group": group, "prompt": prompt, "system": system, "purpose": purpose, "effort": effort,
                       "timeout": timeout, "properties": dict(properties or {}), "job": job}, fh)
        said = _run_waited([COMPLETE, "--request", request, "--answer", answer], home, timeout + SLACK,
                           stopped or (lambda: False))
        try:
            with open(answer, encoding="utf-8") as fh:
                got: Any = json.load(fh)
        except (OSError, ValueError):
            got = None
        if not isinstance(got, dict):
            return {"text": "", "model": "", "error": said or "the job answered nothing"}
        answer_of = cast(Dict[str, Any], got)
        return {"text": str(answer_of.get("text") or ""), "model": str(answer_of.get("model") or ""),
                "error": str(answer_of.get("error") or "")}
    finally:
        shutil.rmtree(folder, ignore_errors=True)


def _run_waited(args: List[str], home: str, most: float, stopped: Callable[[], bool]) -> str:
    """The job of `args` run and waited for -- through the supervisor where this process has one, else a process of
    its own -- at most `most` seconds, and stopped when `stopped()` turns true: what to say of how it ended ("" where
    it ended by itself)."""
    from lighthouse.core.services import job_done, run_job
    from . import service
    end = time.monotonic() + most
    client = _client()
    if client is not None:
        try:
            run = run_job(service.job(COMPLETE), args, home, client, wait=0, cwd=REPO)
        except Exception as exc:  # noqa: BLE001 - the supervisor refused it, or is gone: a process of its own
            warn(f"{COMPLETE}: not started through the supervisor ({exc!r}); started alone")
        else:
            while True:
                done = job_done(client, run, POLL)
                if done.code is not None:
                    return ""
                if stopped() or time.monotonic() >= end:
                    client.stop(run.name)
                    job_done(client, run)
                    return "stopped" if stopped() else f"no answer within {most - SLACK:g}s"
    log = log_of(COMPLETE, home)
    os.makedirs(os.path.dirname(log), exist_ok=True)
    env = dict(os.environ)
    env["PYTHONPATH"] = os.pathsep.join([REPO] + [p for p in env.get("PYTHONPATH", "").split(os.pathsep)
                                                  if p and p != REPO])
    env["LIGHTHOUSE_HOME"] = home
    with open(log, "a", encoding="utf-8") as out:
        proc = subprocess.Popen([sys.executable, "-P", "-m", RUN, *args], cwd=REPO, env=env, stdin=subprocess.DEVNULL,
                                stdout=out, stderr=subprocess.STDOUT, start_new_session=True)
    while True:
        try:
            proc.wait(POLL)
            return ""
        except subprocess.TimeoutExpired:
            pass
        if stopped() or time.monotonic() >= end:
            try:
                os.killpg(proc.pid, signal.SIGTERM)          # the job and what it started (the model's CLI)
            except OSError:
                pass
            proc.wait()
            return "stopped" if stopped() else f"no answer within {most - SLACK:g}s"


def run_complete(request: str, answer: str) -> int:
    """The job (`complete`): the request read, the context model asked, the answer written (whole: a file of its own
    moved in place). Exit 1 where the model gave no answer."""
    with open(request, encoding="utf-8") as fh:
        asked: Dict[str, Any] = json.load(fh)
    group, purpose = str(asked.get("group") or ""), str(asked.get("purpose") or "complete")
    os.environ[JOB_ENV] = json.dumps({"gatherer": group, "job": purpose, "id": asked.get("job"),
                                      "properties": asked.get("properties") or {}})   # named on its call (CallLog)
    from .building import home
    try:
        got = home().complete(str(asked.get("prompt") or ""), str(asked.get("system") or ""), purpose,
                              str(asked.get("effort") or ""), float(asked.get("timeout") or 900))
    except Exception as exc:  # noqa: BLE001 - the settings unreadable, the client not built: said as its error
        traceback.print_exc()
        got = {"text": "", "model": "", "error": str(exc) or repr(exc)}
    with open(answer + ".part", "w", encoding="utf-8") as fh:
        json.dump(got, fh)
    os.replace(answer + ".part", answer)
    warn(f"{COMPLETE} ({purpose}) for {group}: " + (f"failed: {got['error']}" if got["error"] else
                                                     f"answered, {len(got['text'])} characters")[:300])
    return 1 if got["error"] else 0


def main(argv: Optional[List[str]] = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == [COMPLETE]:
        done = argparse.ArgumentParser(prog="python3 -m lighthouse.agents.context.jobs complete")
        done.add_argument("--request", required=True, help="the file its request is in, as JSON")
        done.add_argument("--answer", required=True, help="the file its answer goes to, as JSON")
        a = done.parse_args(argv[1:])
        return run_complete(a.request, a.answer)
    ap = argparse.ArgumentParser(prog="python3 -m lighthouse.agents.context.jobs")
    ap.add_argument("--factory", required=True)
    ap.add_argument("--group", required=True)
    ap.add_argument("--job", required=True, help="the policy method to run")
    ap.add_argument("--id", type=int, required=True, help="what it runs on: a build id, or a row id")
    ap.add_argument("--properties", type=json.loads, default={}, help="the job's properties, as a JSON object")
    ap.add_argument("--path", action="append", default=[])
    args = ap.parse_args(argv)
    os.environ[JOB_ENV] = json.dumps({"gatherer": args.group, "job": args.job, "id": args.id,
                                      "properties": args.properties})    # named on its model calls (CallLog)
    try:
        policy = unwrap(call(load(args.factory, args.path), args.group))      # a factory may take the group
        if getattr(policy, "gatherers", None) is None:
            raise RuntimeError(f"{args.factory} gave a policy with no `gatherers` to open the group's store with: "
                               f"return a manager (lighthouse.agents.context.manager.Manager), which gives it one")
        result = getattr(policy, args.job)(args.group, args.properties, args.id)
        warn(f"{args.job} {args.id} for {args.group} {args.properties}: {result!r}"[:300])
        return 0
    except Exception as exc:  # noqa: BLE001 - the job recorded what its failure leaves behind; logged here
        traceback.print_exc()
        warn(f"{args.job} {args.id} for {args.group} failed: {exc!r}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
