"""What a runner has taken and not given its harness yet, kept for the agent service that takes its process back
(DESIGN.md, "Step 41"): an update restarts the agent service while the supervisor holds its agents' processes
(drivers/held.py), and a terminal's first message, the messages held while its harness starts, and those waiting for a
headless agent's turn to end live in the runner of the agent service that stops. Its `detach` keeps them here, in
order, with what Chat said of each (its send's id, when, who it is from), and the messages it never gave (`unsent`);
the agent service that takes the process back (runner.py's `reattach`) takes them, and types them once -- or, finding no
file, as after an agent service that ended without letting go, says which messages it took were never given.

    write(agent, kept)   `kept` written for `agent`: agents/pending/<agent>.json, 0600 in a 0700 folder, atomically (a
                         file of its own, synced, then renamed into place): a reader finds the whole of it or none
    take(agent)          what was kept for `agent`, taken: claimed first (renamed to a name of this call's own), so two
                         takes never both have it -- the other finds None; then read and removed. None: none kept, or
                         one that cannot be read

The messages' words are in the file, never in a log. Standard library and the home's folders only."""

import json
import os
import tempfile
import uuid
from typing import Any, Dict, Optional, cast

from lighthouse.core import home

FOLDER = "pending"                 # under the agent service's folder (home.py's agent_folder)
VERSION = 1


def folder() -> str:
    return os.path.join(home.agent_folder(), FOLDER)


def path(agent: str) -> str:
    return os.path.join(folder(), f"{agent}.json")


def _folder() -> str:
    """The folder, made 0700 if it is not there."""
    where = folder()
    os.makedirs(where, mode=0o700, exist_ok=True)
    return where


def write(agent: str, kept: Dict[str, Any]) -> None:
    """`kept` ({messages, unsent, at}) written for `agent`, atomically, 0600 (module doc). OSError where it cannot be."""
    where = _folder()
    fd, tmp = tempfile.mkstemp(prefix=f".{agent}.", suffix=".tmp", dir=where)     # (0600: mkstemp's)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump({"v": VERSION, "agent": agent, **kept}, fh)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, path(agent))
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def take(agent: str) -> Optional[Dict[str, Any]]:
    """What was kept for `agent`, taken once (module doc): None where none was, another take has it, or it cannot be
    read."""
    claimed = os.path.join(folder(), f".{agent}.{os.getpid()}.{uuid.uuid4().hex[:12]}.taken")
    try:
        os.rename(path(agent), claimed)
    except OSError:                      # none kept, or taken already
        return None
    try:
        with open(claimed, encoding="utf-8") as fh:
            got = json.load(fh)
    except (OSError, ValueError):
        got = None
    finally:
        try:
            os.unlink(claimed)
        except OSError:
            pass
    if not isinstance(got, dict):
        return None
    kept = cast(Dict[str, Any], got)
    return kept if kept.get("agent") == agent else None
