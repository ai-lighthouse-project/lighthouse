"""Core's declared processes (DESIGN.md, "Step 22", "How it runs: `utils/rpc` and `core/services`"): each layer
declares the services it runs -- a Service, with a Pool of workers behind a front where one process is not enough --
and the one-off Jobs it hands out, and this package runs them through the home's supervisor, from one place: the
supervisor's spec made once (running.py's `spec`), started unless it runs, waited for until it answers (`ensure`),
listed with its pool's workers and its jobs (`status`). Standard library, lighthouse.core and lighthouse.utils alone.

    declared.py    Service, Pool, Job; socket_path, service_socket
    running.py     environment, spec, ensure, start_all, waited, stop, status, run_job, job_done
    process.py     a service's own process: `main(interface, handlers, ...)`, from its module's __main__
    front.py       a pool's front: `python -P -m lighthouse.core.services.front`, started by `ensure`

Every service of a home is declared so (step 22.3): the log service (core's), the agent service, the context service
(a pool of 4, its jobs), each hook relay and context source (declared as they are wanted), and the platform -- `lighthouse
start` starts the list in the order of `needs`, `lighthouse status` lists it (lighthouse/cli/supervised.py).
"""

from .declared import FRONT, Job, Pool, Service, service_socket, socket_path, worker_name, worker_socket
from .running import (Ensured, JobRun, Running, answers, declared_by, ensure, environment, in_order, job_done,
                      replace_foreign, restart, run_job, spec, start_all, status, stop, waited)

__all__ = ["FRONT", "Job", "Pool", "Service", "service_socket", "socket_path", "worker_name", "worker_socket",
           "Ensured", "JobRun", "Running", "answers", "declared_by", "ensure", "replace_foreign", "restart",
           "environment", "in_order", "job_done", "run_job", "spec", "start_all", "status", "stop", "waited"]
