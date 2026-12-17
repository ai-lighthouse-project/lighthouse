# machines.json as a reader before 1.7 reads it: lighthouse/core/machines/store.py as it was at machines 1.6 (main a8231bdc),
# kept unchanged for tests/test_machines_found.py: an older reader is not broken by 1.7's fields.
"""The list of machines (DESIGN.md, "Step 23", 5): <home>/machines.json (0600), {"machines": [{name, reach, home}]} --
each machine but the home itself (`local`, never listed). Read and written under its lock (machines.json.lock): the
machines service writes it, and `lighthouse machines` where the service does not run. Standard library and lighthouse.core
alone.

    NAME, LOCAL, DEFAULT_HOME   what a machine's name may be; the home's own name; a machine's Lighthouse folder where
                                none is said
    check(name, reach, there)   a machine as it is listed -> {name, reach, home}; ValueError: what is wrong
    load(home)                  the machines listed, in the order they were added ([] for no file)
    add(home, name, reach, there) -> the machine listed; ValueError: not one, or its name taken
    remove(home, name)          whether it was listed (it is not now)
    dialed(entry)               (step 32.1) whether it dialed in: reached back over its own link (a client, or a
                                machine lent: 27.3)
    client(entry)               (1.6, 32.3d1) whether it is a client of this home: it joined it, listed so (`client`)
                                (lighthouse/core/link/back.py's client is its reach), not one this home reaches itself
"""

import fcntl
import json
import os
import re
from contextlib import contextmanager
from typing import Any, Dict, Iterator, List, Sequence

from lighthouse.core import home as homes

NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,62}$")
LOCAL = "local"
DEFAULT_HOME = "~/.lighthouse-node"

Entry = Dict[str, Any]


def check(name: Any, reach: Any, there: Any = DEFAULT_HOME, client: bool = False) -> Entry:
    if not isinstance(name, str) or not NAME.match(name) or name == LOCAL:
        raise ValueError(f"a machine's name: letters, digits, '.', '_' and '-', not '{LOCAL}' (not {name!r})")
    if not isinstance(reach, (list, tuple)) or not reach or not all(isinstance(a, str) and a for a in reach) \
            or list(reach) == ["-"]:
        raise ValueError(f"a machine's reach: the command that runs a Python 3 on it, as a list of words "
                         f"(['ssh', 'vm', 'python3']), not {reach!r}")
    if not isinstance(there, str) or not there.strip():
        raise ValueError(f"a machine's home: its Lighthouse folder there, not {there!r}")
    return {"name": name, "reach": [str(a) for a in reach], "home": there, **({"client": True} if client else {})}


@contextmanager
def _locked(home: str) -> Iterator[None]:
    os.makedirs(home, exist_ok=True)
    fd = os.open(homes.machines_file(home) + ".lock", os.O_RDWR | os.O_CREAT, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield
    finally:
        fcntl.flock(fd, fcntl.LOCK_UN)
        os.close(fd)


def _read(home: str) -> List[Entry]:
    try:
        with open(homes.machines_file(home), encoding="utf-8") as fh:
            said = json.load(fh)
    except FileNotFoundError:
        return []
    except (OSError, ValueError) as exc:
        raise ValueError(f"{homes.machines_file(home)} is not a list of machines: {exc}") from None
    listed = said.get("machines") if isinstance(said, dict) else None
    if not isinstance(listed, list):
        raise ValueError(f"{homes.machines_file(home)} is not a list of machines: no \"machines\"")
    out = []
    for entry in listed:
        if isinstance(entry, dict):
            try:
                out.append(check(entry.get("name"), entry.get("reach"), entry.get("home", DEFAULT_HOME),
                                 entry.get("client") is True))
            except ValueError:
                continue                                 # (one not right is passed over, the rest kept)
    return out


def _write(home: str, entries: Sequence[Entry]) -> None:
    path = homes.machines_file(home)
    tmp = f"{path}.{os.getpid()}.tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump({"machines": list(entries)}, fh, indent=1)
        fh.write("\n")
    os.replace(tmp, path)


def load(home: str) -> List[Entry]:
    with _locked(home):
        return _read(home)


def add(home: str, name: str, reach: Sequence[str], there: str = DEFAULT_HOME, client: bool = False) -> Entry:
    entry = check(name, list(reach), there, client)
    with _locked(home):
        entries = _read(home)
        if any(e["name"] == name for e in entries):
            raise ValueError(f"a machine named {name} is listed already (lighthouse machines remove {name} first)")
        _write(home, entries + [entry])
    return entry


#: (step 32.1) the way back's client (lighthouse/core/link/back.py), in the reach of a client that dialed in
WAY_BACK = "lighthouse.core.link.back"


def dialed(entry: Entry) -> bool:
    return WAY_BACK in (entry.get("reach") or [])


def client(entry: Entry) -> bool:
    """(1.6, step 32.3d1) Whether it is a client of this home -- one that joined it (`lighthouse client connect`), listed
    so as it joined -- where an agent's run can be placed: a machine lent (27.3) is dialed too, but no client."""
    return entry.get("client") is True


def remove(home: str, name: str) -> bool:
    with _locked(home):
        entries = _read(home)
        kept = [e for e in entries if e["name"] != name]
        if len(kept) == len(entries):
            return False
        _write(home, kept)
    return True
