"""Where a home's agent service is, and whether it runs (DESIGN.md, "The daemon"): what the platform, the `lighthouse`
command and the tests ask of it beside its calls -- the service itself is lighthouse/agents/service/process.py, declared as
core runs it (`declared`), its calls lighthouse/agents/protocols/agent_api.json over utils/rpc (client.py).

    paths(home)         where a home's agent service is: its socket, lock, pid file and log (the socket of a home whose
                        path is too long for one in the temporary folder: core's home.py's `socket_path`)
    running(home)       the pid of the home's agent service, if one runs (it holds the lock)
    stop(home)          the home's agent service stopped (SIGTERM, then SIGKILL), waited for
    ALREADY_RUNS        an agent service's exit code when another holds its home's lock

Standard library only, and lighthouse.core.
"""

import fcntl
import json
import os
import signal
import time
from typing import Dict, Optional

LOG = os.path.join("logs", "agents.log")       # the agent service's (its socket, lock and pid: run/, core's home.py)
STOP_WAIT = 30.0            # how long `stop` gives the agent service to end its agents and itself, before SIGKILL
KILL_WAIT = 5.0
ALREADY_RUNS = 3            # an agent service's exit code when another holds its home's lock
SOCKET_MAX = 104            # sun_path's size on macOS (Linux: 108), its NUL among them: a path this long won't bind


def paths(home: str) -> Dict[str, str]:
    """Where a home's agent service is: {socket, lock, pid, log} -- run/lighthouse.sock, run/agents.lock, run/agents.pid
    (lighthouse/core/home.py's: the socket of a home whose real path is too long for one in the system's temporary
    folder, named by a hash of that path, so the service and every application of the home find the same one, however
    each spells the home's path), and logs/agents.log."""
    from lighthouse.core import home as homes
    homes.run(home, make=True)
    return {"socket": homes.agents_socket(home), "lock": homes.agents_lock(home), "pid": homes.agents_pid(home),
            "log": os.path.join(home, LOG)}


def running(home: str) -> Optional[int]:
    """The pid of the home's agent service, if one runs: one holds the home's lock (the pid file says which); else
    None."""
    where = paths(home)
    try:
        fd = os.open(where["lock"], os.O_RDONLY)
    except OSError:
        return None
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_SH | fcntl.LOCK_NB)
        except BlockingIOError:
            pass                                           # held: one runs
        else:
            fcntl.flock(fd, fcntl.LOCK_UN)
            return None
    finally:
        os.close(fd)
    try:
        with open(where["pid"], encoding="utf-8") as fh:
            return int(json.load(fh)["pid"])
    except (OSError, ValueError, KeyError, TypeError):
        return None                                        # held, the pid not written yet


def stop(home: str, wait: float = STOP_WAIT) -> Optional[int]:
    """The home's agent service stopped: told to (SIGTERM) -- it ends its agents and itself, or, under the supervisor,
    lets go of them -- and killed if it is still there after `wait` seconds. -> its pid, or None: none ran."""
    pid = running(home)
    if pid is None:
        return None
    try:
        os.kill(pid, signal.SIGTERM)
    except ProcessLookupError:
        return pid
    end = time.time() + wait
    while time.time() < end and running(home) == pid:
        time.sleep(0.05)
    if running(home) == pid:
        try:
            os.kill(pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        end = time.time() + KILL_WAIT
        while time.time() < end and running(home) == pid:
            time.sleep(0.05)
    return pid
