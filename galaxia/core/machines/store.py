"""The list of machines (DESIGN.md, "Step 23", 5): <home>/machines.json (0600), {"machines": [{name, reach, home}]} --
each machine but the home itself (`local`, never listed). Read and written under its lock (machines.json.lock): the
machines service writes it, and `lighthouse machines` where the service does not run. Standard library and galaxia.core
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
                                (galaxia/core/link/back.py's client is its reach), not one this home reaches itself
    used(entry)                 (1.7, step 34) whether this home uses it as a client of its own -- places agents'
                                commands and apps there: `used` as listed; absent, as on every machine listed before
                                1.7, and on one that joined or was lent, yes. A machine added by the user is not, until
                                they say so (the user's, 2026-12-07: adding a machine does nothing else)
    set_used(home, name, used)  that said of machine `name` -> its entry; KeyError: not listed
    folders(home, name=LOCAL)   (1.7) the Lighthouse folders searched on a machine for instances (`folders` as listed;
                                none said: FOLDERS); this home's own machine's kept as the file's "local"
    set_folders(home, name, folders) those said (none: FOLDERS again) -> them; KeyError: not listed
    window(entry)               (1.8, step 34c) whether a client runs a window onto this home's page: `window` as
                                listed (False: it joined with --no-window, and an agent can't run there); absent, yes
    instance(entry)             (1.9, step 45) whether it is a Lighthouse instance of this server's (`instance`, listed
                                only in a server's folder): its link carries the server's database, log and router to
                                it, and nothing else -- never a client, never lent, no run placed there
    instances(home)             (1.9) the instances listed: [] where there is no machines.json (nothing made, no lock)

Fields a reader before 1.7 doesn't know (`used`, `folders`, "local") it passes over: it reads each machine as before;
so, 1.8's `window`, and 1.9's `instance` -- a reader of before would take an instance for a machine of its own, but
only a server's folder lists one, and before step 45 no machines service ran there.
"""

import fcntl
import json
import os
import re
from contextlib import contextmanager
from typing import Any, Dict, Iterator, List, Sequence

from galaxia.core import home as homes

NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,62}$")
LOCAL = "local"
DEFAULT_HOME = "~/.galaxia-node"
#: (1.7) where a machine's Lighthouse folders are looked for, none said: a home, the clients' folder -- by their names
#: since the rename to Lighthouse and before it -- and nodes (each `~` the user's home there; `*` any characters)
FOLDERS = ["~/.lighthouse", "~/.galaxia", "~/.lighthouse-clients", "~/.galaxia-clients", "~/.galaxia-node*"]

Entry = Dict[str, Any]


def check(name: Any, reach: Any, there: Any = DEFAULT_HOME, client: bool = False, used: Any = None,
          folders: Any = None, window: Any = None, instance: bool = False) -> Entry:
    if not isinstance(name, str) or not NAME.match(name) or name == LOCAL:
        raise ValueError(f"a machine's name: letters, digits, '.', '_' and '-', not '{LOCAL}' (not {name!r})")
    if not isinstance(reach, (list, tuple)) or not reach or not all(isinstance(a, str) and a for a in reach) \
            or list(reach) == ["-"]:
        raise ValueError(f"a machine's reach: the command that runs a Python 3 on it, as a list of words "
                         f"(['ssh', 'vm', 'python3']), not {reach!r}")
    if not isinstance(there, str) or not there.strip():
        raise ValueError(f"a machine's home: its Lighthouse folder there, not {there!r}")
    entry: Entry = {"name": name, "reach": [str(a) for a in reach], "home": there}
    if instance:                                         # (1.9: the server's link to it alone; nothing else said)
        if client:
            raise ValueError(f"{name}: a Lighthouse instance of this server is no client of it")
        return {**entry, "instance": True}
    if client:
        entry["client"] = True
    if isinstance(used, bool):
        entry["used"] = used
    if window is False:                                  # (1.8: kept only where it has none)
        entry["window"] = False
    said = _folders(folders)
    if said is not None:
        entry["folders"] = said
    return entry


def _folders(folders: Any) -> Any:
    """Folders as said: a list of non-empty strings, else None (none said)."""
    if not isinstance(folders, (list, tuple)):
        return None
    out = [f.strip() for f in folders if isinstance(f, str) and f.strip()]
    return out or None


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


def _file(home: str) -> Dict[str, Any]:
    try:
        with open(homes.machines_file(home), encoding="utf-8") as fh:
            said = json.load(fh)
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as exc:
        raise ValueError(f"{homes.machines_file(home)} is not a list of machines: {exc}") from None
    return said if isinstance(said, dict) else {}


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
                                 entry.get("client") is True, entry.get("used"), entry.get("folders"),
                                 entry.get("window"), entry.get("instance") is True))
            except ValueError:
                continue                                 # (one not right is passed over, the rest kept)
    return out


def _write(home: str, entries: Sequence[Entry], local: Any = None) -> None:
    """The list written (`local`: this home's own machine's, as kept; None: kept as the file has it)."""
    path = homes.machines_file(home)
    if local is None:
        local = _file(home).get("local") if os.path.exists(path) else None
    tmp = f"{path}.{os.getpid()}.tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump({"machines": list(entries), **({"local": local} if isinstance(local, dict) and local else {})},
                  fh, indent=1)
        fh.write("\n")
    os.replace(tmp, path)


def load(home: str) -> List[Entry]:
    with _locked(home):
        return _read(home)


@contextmanager
def locked_instances(home: str) -> Iterator[List[Entry]]:
    """Hold machine registrations stable while the data authority checks a move."""
    with _locked(home):
        yield [entry for entry in _read(home) if instance(entry)]


def add(home: str, name: str, reach: Sequence[str], there: str = DEFAULT_HOME, client: bool = False,
        used: Any = None, folders: Any = None, window: Any = None, instance: bool = False) -> Entry:
    """Machine `name` listed (`used`: whether this home uses it as a client -- None: not said, as before 1.7, so yes;
    (1.8) `window` False: a client that joined with no window onto this home's page; (1.9) `instance`: a Lighthouse
    instance of this server's, `there` its home)."""
    entry = check(name, list(reach), there, client, used, folders, window, instance)
    with _locked(home):
        entries = _read(home)
        if any(e["name"] == name for e in entries):
            raise ValueError(f"a machine named {name} is listed already (lighthouse machines remove {name} first)")
        _write(home, entries + [entry])
    return entry


#: (step 32.1) the way back's client (galaxia/core/link/back.py), in the reach of a client that dialed in
WAY_BACK = "galaxia.core.link.back"


def dialed(entry: Entry) -> bool:
    return WAY_BACK in (entry.get("reach") or [])


def window(entry: Entry) -> bool:
    """(1.8, step 34c) Whether a client of this home runs a window onto its page -- where an agent's run can be placed:
    `window` as listed; absent (every machine listed before 1.8, and one that joined with a window), yes."""
    return entry.get("window") is not False


def instance(entry: Entry) -> bool:
    """(1.9, step 45) Whether it is a Lighthouse instance of this server's (module doc)."""
    return entry.get("instance") is True


def instances(home: str) -> List[Entry]:
    """(1.9) The Lighthouse instances `home` lists -- a server's folder's, whose machines service then runs (galaxia/cli/
    supervised.py's `declared`); [] where it lists none, or has no machines.json (nothing made then: no lock file)."""
    if not os.path.exists(homes.machines_file(home)):
        return []
    try:
        return [e for e in load(home) if instance(e)]
    except ValueError:
        return []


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


def used(entry: Entry) -> bool:
    """(1.7) Whether this home uses it as a client of its own (module doc): `used` as listed; absent, or one that joined
    or was lent, yes."""
    if instance(entry):                                  # (1.9: an instance is never used as a client)
        return False
    if entry.get("client") is True or dialed(entry):
        return True
    return entry.get("used") is not False


def _change(home: str, name: str, **fields: Any) -> Entry:
    with _locked(home):
        entries = _read(home)
        for i, e in enumerate(entries):
            if e["name"] == name:
                changed = {**e, **fields}
                entries[i] = check(changed["name"], changed["reach"], changed["home"], changed.get("client") is True,
                                   changed.get("used"), changed.get("folders"),
                                   instance=changed.get("instance") is True)
                _write(home, entries)
                return entries[i]
    raise KeyError(name)


def set_used(home: str, name: str, used_: bool) -> Entry:
    return _change(home, name, used=bool(used_))


def folders(home: str, name: str = LOCAL) -> List[str]:
    """(1.7) The Lighthouse folders searched on machine `name` (this home's own: `local`) -- FOLDERS where none is said."""
    with _locked(home):
        if name == LOCAL:
            said = (_file(home).get("local") or {}).get("folders")
        else:
            said = next((e.get("folders") for e in _read(home) if e["name"] == name), None)
    return _folders(said) or list(FOLDERS)


def set_folders(home: str, name: str, folders_: Any) -> List[str]:
    """(1.7) The Lighthouse folders searched on machine `name` said (none: FOLDERS again) -> them."""
    said = _folders(folders_)
    if name != LOCAL:
        _change(home, name, folders=said)
        return said or list(FOLDERS)
    with _locked(home):
        local = dict(_file(home).get("local") or {})
        if said:
            local["folders"] = said
        else:
            local.pop("folders", None)
        _write(home, _read(home), local)
    return said or list(FOLDERS)
