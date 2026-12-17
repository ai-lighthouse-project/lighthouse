"""The group's model asked, in the background, as a job (AgentAPI's `complete`, `job`, `stop_job`): the prompt the
caller made given to the model the policies call ([context.model]), as the context service's `complete` -- a job of
its own, through the supervisor (lighthouse/agents/context/jobs.py), its output in the home's logs/jobs/ -- the call logged
with the group's others, and put to the group, and to one of its agents where the caller names one. What becomes of
its answer is the caller's.

    complete(group, prompt, system, purpose, agent)   the job (the model's Job), as it is given: its id, group,
                                         purpose, agent, prompt_tokens (its prompt's characters / 4), running, model,
                                         output, error, finished; its answer in it once it is over
    job(job_id, wait)                    the job as it is once it is over, or `wait` seconds have passed; None: no such
                                         job, or one over so long ago it was let go (JOBS_KEPT)
    stop_job(job_id)                     its call to the context service hung up on, if it runs -- which stops the
                                         service's job, and the model's CLI with it: its answer then says so ("stopped")

Each job asks over a connection of its own (the home's context service, which the agent service ensured: its socket
in this process's environment), so that hanging it up stops that job alone.
"""

import dataclasses
import os
import threading
import time
import uuid
from typing import Any, Dict, Optional, Set

from lighthouse.agents.model.job import Job
from lighthouse.agents.model.agent import GroupId
from lighthouse.core import home

TIMEOUT = 900               # seconds the model has to answer
WAIT = TIMEOUT + 120        # how long a job's call waits for the service's answer (its job stopped at TIMEOUT + 60)
JOBS_KEPT = 100             # the most jobs over that `job` still answers for (the oldest let go first)
_lock = threading.Lock()
_jobs: Dict[str, Job] = {}                     # each job by its id: what its model is given; once over, its answer
_over: Dict[str, threading.Event] = {}         # each running job's: set as it ends
_asking: Dict[str, Any] = {}                   # each running job's client of the context service (its connection)
_stopped: Set[str] = set()                        # the running jobs `stop_job` hung up on


def complete(group: GroupId, prompt: str, system: str, purpose: str = "complete", agent: Optional[str] = None,
             effort: str = "") -> Job:
    """(module doc) `effort`: how hard the model thinks, where its client takes one ("low" ... "max"; "": its own)."""
    job = Job(id=uuid.uuid4().hex[:12], group=group, purpose=purpose, agent=agent, prompt_tokens=len(prompt) // 4)
    with _lock:
        _jobs[job.id], _over[job.id] = job, threading.Event()
    threading.Thread(target=_run, args=(dataclasses.replace(job), system, prompt, effort), daemon=True).start()
    return dataclasses.replace(job)


def _socket() -> Optional[str]:
    """The home's context service's socket, as the agent service named it (this home's: a test's own home never
    another's); None where none is named."""
    path = os.environ.get(home.CONTEXT_ENV)
    return path if path and path == home.context_socket(home.LIGHTHOUSE) else None


def _run(job: Job, system: str, prompt: str, effort: str = "") -> None:
    """The job: the context service's `complete` asked, its answer put in the job."""
    from lighthouse.agents.protocols import context_client
    from lighthouse.utils import rpc
    try:
        path = _socket()
        if path is None:
            raise rpc.Unavailable("no context service named (the agent service ensures it)")
        client: Any = context_client.connect(path, timeout=WAIT, connect_wait=2.0, reconnect=False)
        with _lock:
            _asking[job.id] = client
            stopped = job.id in _stopped
        try:
            if stopped:
                raise rpc.Lost("stopped before it was asked")
            answer: Dict[str, Any] = dict(client.complete(
                group=job.group, prompt=prompt, system=system, purpose=job.purpose, seconds=TIMEOUT,
                properties={"channel": job.agent} if job.agent else {}, job=job.id,
                **({"effort": effort} if effort else {})))     # (asked only where one is named: the service's own else)
        finally:
            client.rpc.close()
        job.model = str(answer.get("model") or "")
        job.output = str(answer.get("text") or "")
        job.error = str(answer.get("error") or ("" if job.output else "the model answered nothing"))
    except rpc.Error as exc:
        with _lock:
            stopped = job.id in _stopped
        job.error = "stopped" if stopped else f"could not ask the context service: {exc.message or exc.kind}"
    except Exception as exc:  # noqa: BLE001 - whatever it was, the job ends, said so
        job.error = f"could not ask the context service: {exc!r}"
    job.running, job.finished = False, time.time()
    with _lock:
        _asking.pop(job.id, None)
        _stopped.discard(job.id)
        _jobs[job.id] = job
        over = _over.pop(job.id, None)
        ended = [i for i, j in _jobs.items() if not j.running]
        for i in ended[:-JOBS_KEPT]:
            del _jobs[i]
    if over is not None:
        over.set()


def job(job_id: str, wait: float = 0) -> Optional[Job]:
    with _lock:
        over = _over.get(job_id)
    if over is not None and wait > 0:
        over.wait(wait)
    with _lock:
        got = _jobs.get(job_id)
        return dataclasses.replace(got) if got is not None else None


def stop_job(job_id: str) -> None:
    with _lock:
        if job_id not in _over:
            return
        _stopped.add(job_id)
        client = _asking.get(job_id)
    if client is not None:
        client.rpc.close()                  # hung up: the service stops its job (rpc's `stopped()`)
