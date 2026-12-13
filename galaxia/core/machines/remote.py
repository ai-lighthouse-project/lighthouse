"""Galaxia instances of a server on other machines, made and kept from the server's machine (DESIGN.md, step 45, R4):
`galaxia server add <home there> --on <machine>`, `galaxia server remove | update <name>`, and what `galaxia server
status` and `galaxia update` do of them. Standard library, galaxia.core and galaxia.utils alone.

An instance on another machine is a Galaxia home there whose data folder holds copies of the server's databases (R3's
copy service keeps them -- that instance's `log` service -- and forwards its writes to the server). The server reaches
it over a link it holds (R1: its machines.json lists the link, `instance`), and records the changes its copy asks for
(R2: its copies.json lists the copy, with its scope).

    Remote(server, runner, listing, ensure, said, source)
      add(home, machine, scope, port, name, code, start, near)
                         an instance made on machine `machine` (ADDING) -> its record; RemoteError: what is wrong --
                         said before anything is made, or after what was made is undone
      remove(name, purge, force)  one stopped there and taken off the server's lists (REMOVING) -> its record
      update(name, full) one brought to this checkout's code (UPDATING), started there where it doesn't run
      status()           each kept: its machine, its link's state (the server's machines service's), its scope
      plan(repo, target, parts)   what `galaxia update` to commit `target` does to each (UPDATING) -> [{...}]
      prepare(item), restart(item)  an update's two halves, as `galaxia update` runs them, around this machine's restart
    mark(folder, server, copy)    an instance's data folder marked a copy of the server's (role.json: R3's shape)
    lines(status)        `status()` for a terminal

ADDING, each step said (`said`: a terminal's lines, or a job's steps -- jobs.py's Job has the same step and said):
  1. The machine: one listed by the home it is asked from (its machines.json), else by the server's folder -- its
     reach, which the instance's link takes. Checked there: Node and Python (servers.py's CHECK), the instance's home
     (new, or an empty folder; one holding anything refused -- one kept from an earlier instance too, whose copies'
     place in the server's changes went with it: `remove --purge` first), its code's folder (by default <home>-code;
     one there refused unless a `galaxia server add` made it for this server, CODE_MARK -- never anyone's checkout).
  2. This machine's Galaxia checkout copied in (git's files, copying.py), with the commit it is (client.py's
     COMMIT_FILE) and CODE_MARK; installed (a venv, `pip install -e .`) and built (`node build.mjs`) there:
     servers.py's scripts.
  3. Its home made there (0700): its id.json (core/home.py's `home_id`, by the copied code: the copy's id), data.json
     {"folder": "data"}, and data/ (0700) marked a copy of this server's (MAKE: `mark`'s role.json).
  4. Its link listed in the server's machines.json (instance: true; named <machine>-<instance name>) -- through the
     server's machines service where it answers (`listing`), its file else -- and its copy in the server's
     copies.json, with its scope: "whole", or {"groups": [...]} -- one of them said, never assumed (copying every
     group to another machine is the user's call). Then kept in the server's instances.json (FILE), and the server's
     services ensured (`ensure`: its machines service runs while an instance is listed, holding the link).
  5. Started there unless asked not to: its link up first (the instance reaches the server through it, LINK_WAIT),
     then `galaxia --home <home> start --port <port>` there (servers.py's START: in the login shell's environment),
     the port the first free from DEFAULT_PORT there unless one is said.
  A step that fails undoes what those before it made, the last first: the record dropped, the copy and the link taken
  off the lists, Galaxia stopped there where it was started, the home and a code folder it made removed there (PURGE).

REMOVING: its row in the server's instances dropped (`instances`: the CLI's Instances -- so that the server's other
instances count it gone as it stops; what it leaves in the list said: its agents and app windows, closed or discarded
from any instance from then on), Galaxia stopped there (`galaxia --home <home> stop --all`) -- not done: the row
put back, refused, nothing changed, unless `force` --, its link and its copy taken off the server's lists (the server stops recording changes once no copy is
listed; its machines service stops once no instance is: `ensure`), its record dropped. Its folders there are kept
unless `purge`, which removes them -- the home only where its data/role.json names this server and this copy (the
folder, or what add put in an empty one), the code folder only where add made it, its CODE_MARK names this server (or
it is empty) and no instance kept still runs from it (PURGE checks there).

UPDATING (`plan`, `prepare`, `restart`; `update`). What changed since the commit kept for it -- git's diff here,
between it and the target -- restarts there what `galaxia update` restarts here for the same files (core/restarts.py),
less the server's alone (NOT_THERE: db-watch, the router, the server's machines service -- its `log` there is its own,
the copy service); its agents go on. The supervisor's own code changed: a full restart there, which ends every agent of
it -- never by `galaxia update` (said, as servers.py refuses it), by `update(name, full=True)` alone. Its link down (the
server's machines service says so): not reached, said, left for `update(name)` once it is. `prepare`: the checkout
copied in, installed and built there (while this machine's own update builds, before anything restarts); `restart`:
what changed restarted there (servers.py's START: `galaxia restart --<service> ... --web`), then its apps' backends as
servers.py's update has them (app_backends.after_copy there). One not running there: its code brought up, not started
(`update` starts it).

KEPT in the server's folder, instances.json (0600): {"instances": {name: {name, machine, link, reach, home, code, port,
copy, scope, commit, made: {home: "folder" | "contents", code: bool}, added, updated, address, backends}}} -- `home`
and `code` full paths there, `copy` the copy's id (the home's id there), `commit` this checkout's commit last copied
there, `made` what add made of the home (the folder, or what it put in an empty one) and whether it made the code
folder.
"""

import fcntl
import json
import os
import posixpath
import re
import subprocess
import sys
import time
from contextlib import contextmanager
from typing import Any, Callable, Dict, Iterator, List, Optional, Sequence, Tuple, cast

from galaxia.core import home as homes, move_id, restarts as R
from galaxia.utils import rpc

from . import client as clients, copying, kinds as K, runner as run, servers, store

FILE = "instances.json"
#: what marks a code folder `galaxia server add` made for a server's instances there: {"server": its folder, "made"}
CODE_MARK = ".galaxia-instance.json"
CODE_SUFFIX = "-code"
DATA = "data"                       # the instance's data folder, in its home (data.json names it relative)
#: the server's list of copies (R2's galaxia/core/db/changes.py COPIES_FILE, its shape: {"copies": {id: {...}}}) --
#: written here apart, so that the machines service depends on no database code (tests/selection/parts.toml)
COPIES_FILE = "copies.json"
COPY_ROLE = "copy"                  # its role.json's role (R3's core/home.py COPY_ROLE, galaxia/core/db/copy.py `mark`)
DEFAULT_PORT = servers.DEFAULT_PORT
LINK_WAIT = 120.0                   # seconds a start there waits for the instance's link to be up
#: what of a change restarts on this machine and not on an instance on another: the server's alone (its `log` there is
#: its own copy service, R3's, restarted there as here)
NOT_THERE = ("db-watch", "router", "server-machines")

#: Python run there (`python3 -I -c`): what is at the instance's home ($1) and its code's folder ($2) -> one JSON line
LOOK = r"""import json, os, sys
home, code, mark = sys.argv[1:4]
def look(path):
    there = os.path.lexists(path)
    out = {"path": path, "there": there}
    if there:
        out["folder"] = os.path.isdir(path) and not os.path.islink(path)
        out["empty"] = out["folder"] and not os.listdir(path)
    return out
def read(path):
    try:
        with open(path, encoding="utf-8") as fh:
            got = json.load(fh)
        return got if isinstance(got, dict) else None
    except Exception:
        return None
print(json.dumps({"home": look(home), "code": dict(look(code), mark=read(os.path.join(code, mark))),
                  "role": read(os.path.join(home, "data", "role.json"))}))
"""
#: Python run there, by the code copied there (its folder $1 first on the path): the instance's home $2 made (0700; an
#: empty folder taken), its id (core/home.py's home_id: the copy's id), data.json naming $4 relative, $4 (0700) marked a
#: copy of the server's folder $3 (`mark`'s role.json) -> one JSON line {copy, data, made}; exit 3: the home holds
#: something
MAKE = r"""import json, os, sys
code, home, server, data = sys.argv[1:5]
standby = sys.argv[5:] == ['standby']
sys.path.insert(0, code)
from galaxia.core import home as g
if os.path.lexists(home) and (not os.path.isdir(home) or os.listdir(home)):
    print("%s is there already and holds something" % home)
    sys.exit(3)
made = "contents" if os.path.isdir(home) else "folder"
os.makedirs(home, mode=0o700, exist_ok=True)
os.chmod(home, 0o700)
copy = g.home_id(home)
folder = os.path.join(home, data)
os.makedirs(folder, mode=0o700, exist_ok=True)
os.chmod(folder, 0o700)
def write(path, value):
    tmp = "%s.%d.tmp" % (path, os.getpid())
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(value, fh, indent=2, sort_keys=True)
        fh.write("\n")
    os.replace(tmp, path)
write(os.path.join(home, "data.json"), {"folder": data})
role = {"role": "copy", "server": server, "copy": copy}
if standby:
    role["standby"] = True
write(os.path.join(folder, "role.json"), role)
if os.path.realpath(g.data(home)) != os.path.realpath(folder):
    print("its data.json does not name %s" % folder)
    sys.exit(4)
print(json.dumps({"copy": copy, "data": folder, "made": made}))
"""
STANDBY = r"""set -eu
cd "$1"
GALAXIA_HOME="$2" .venv/bin/python -c '
import sys
from galaxia.cli.server import start_standby
start_standby(sys.argv[1])
' "$2"
"""
STANDBY_STATUS = r"""set -eu
cd "$1"
GALAXIA_HOME="$2" .venv/bin/python -m galaxia.core.db.copy --home "$2" --standby-status
"""

# Run against the standby's installed code so this also works for a copy started before the progress UI.
STANDBY_PROGRESS = r"""set -eu
cd "$1"
GALAXIA_HOME="$2" .venv/bin/python -c '
import json, sys
from pathlib import Path
from galaxia.core import home
from galaxia.core.db.copy import standby_positions
positions = standby_positions(sys.argv[1])
data = Path(home.data(sys.argv[1]))
transferring = {}
for name, position in positions.items():
    if position is None:
        try:
            transferring[name] = (data / (name + ".copying")).stat().st_size
        except FileNotFoundError:
            pass
print(json.dumps({"positions": positions, "transferring": transferring}))
' "$2"
"""

STANDBY_ROUTE = r"""set -eu
cd "$1"
GALAXIA_HOME="$2" .venv/bin/python -c '
import json, os, sys
from galaxia.cli.server import _data_supervisor
from galaxia.core import home
from galaxia.core.db import copy, write_gate
from galaxia.utils import rpc
from galaxia.core.machines import remote
standby, move, source, replicas = sys.argv[1:]
folder = os.path.realpath(home.data(standby))
state = write_gate.read_state(folder)
if not home.is_server(folder):
    if state != ("staged", move):
        role = copy.role(folder)
        if not role or (role["copy"], role["server"]) != (move, source):
            raise SystemExit("the standby is registered with a different source")
    if not os.path.exists(write_gate.upstream_export_socket(standby)):
        raise SystemExit("the standby has no handoff connection to its source")
    try:
        with rpc.Client(write_gate.upstream_probe_socket(standby), interface=write_gate.NAME,
                        version="1.0", timeout=3, connect_wait=1) as connection:
            if connection.call("check_standby", {"move": move, "folder": source}) != {"move": move}:
                raise ValueError("the source did not identify this standby")
    except (OSError, ValueError, rpc.Error) as exc:
        raise SystemExit("the standby has no handoff connection to its source: " + str(exc))
elif state not in (("open", move), ("staged", move)):
    raise SystemExit("the destination already serves a different server")
remote.check_replica_routes(folder, move, json.loads(replicas))
with _data_supervisor(folder):
    print(json.dumps({"folder": folder, "sockets": {
        "db": home.db_socket(folder), "log": home.log_socket(folder),
        "router": home.router_socket(folder), "control": write_gate.socket_path(folder)}}))
' "$2" "$3" "$4" "$5"
"""
REPLICA_CAPABILITY = r"""set -eu
cd "$1"
GALAXIA_HOME="$2" .venv/bin/python -c '
import os, sys
from galaxia.core import home
from galaxia.core.db import copy
from galaxia.utils import rpc
path = home.db_socket(sys.argv[1])
if getattr(copy, "REPLICA_ROUTE_VERSION", None) != 1:
    raise SystemExit("update this replica before preparing its server route")
if os.path.exists(path):
    hello = rpc.ping(path, 2)
    if not hello or hello.get("replica_server_move") != copy.REPLICA_ROUTE_VERSION:
        raise SystemExit("restart the updated replica copy service before preparing its server route")
' "$2"
"""
CLIENT_MOVE_CAPABILITY = r"""set -eu
cd "$1"
.venv/bin/python -c '
import sys
from galaxia.cli import server_clients
if server_clients.build() != sys.argv[1]:
    raise SystemExit("update the replica to the same Galaxia build before moving")
' "$2"
"""
STAGE_REPLICAS = r"""set -eu
cd "$1"
GALAXIA_HOME="$2" .venv/bin/python -c '
import json, sys
from galaxia.core.machines import remote
print(json.dumps(remote.stage_replica_routes(sys.argv[1], sys.argv[2], sys.argv[3], json.loads(sys.argv[4]))))
' "$2" "$3" "$4" "$5"
"""
START_MOVED_SERVER = r"""set -eu
cd "$1"
GALAXIA_HOME="$2" .venv/bin/python -c '
import os, sys
from galaxia.cli import server
from galaxia.core import home
from galaxia.core.db import write_gate
folder, move = sys.argv[2:]
if os.path.realpath(home.data(sys.argv[1])) != folder or not home.is_server(folder):
    raise SystemExit("the remote folder is not the replacement server")
if write_gate.read_state(folder) != ("open", move):
    raise SystemExit("the remote server is not open for this move")
if not server.ensure(folder):
    raise SystemExit(1)
' "$2" "$3" "$4"
"""
ACTIVATE_STANDBY = r"""set -eu
cd "$1"
GALAXIA_HOME="$2" .venv/bin/python -c '
import sys
from galaxia.cli import server
from galaxia.core import home
from galaxia.core.machines import remote
remote.install_replica_routes(home.data(sys.argv[1]), sys.argv[2])
folder = server.promote_standby(sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4])
if not server.ensure(folder):
    raise SystemExit(1)
' "$2" "$3" "$4" "$5"
"""

RETURN_SOURCE = r"""set -eu
cd "$1"
env GALAXIA_HOME="$2" .venv/bin/python -c '
import json, sys
from galaxia.cli import server
from galaxia.core.db import write_gate
from galaxia.core.machines import endpoints
folder, action, text = sys.argv[1:]
route = json.loads(text)
if action == "stage":
    from galaxia.core import home
    if route["source"] != folder or not home.is_server(folder):
        raise ValueError("the return source must be the current server folder")
    phase, move = write_gate.read_state(folder)
    current_authority = (phase, move) == ("open", route["prior"])
    if not current_authority and (phase, move) not in (
            ("paused", route["move"]), ("fenced", route["move"])):
        raise ValueError("the server is held by another move")
    old = endpoints.return_route(folder)
    if old is not None and old != route and (not current_authority or old["prior"] == move):
        raise ValueError("a different return route is already staged for this authority")
    endpoints.save_return_route(folder, route)
else:
    server.finish_return_source(folder, route)
' "$3" "$4" "$5"
"""


#: Python run there: the first port free from $1 on 127.0.0.1 -> it
PORT = r"""import socket, sys
first = int(sys.argv[1])
for port in range(first, first + 200):
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        s.bind(("127.0.0.1", port))
    except OSError:
        continue
    finally:
        s.close()
    print(port)
    break
"""
#: Python run there: what `galaxia server add` made of an instance removed, by exact paths, each checked first -- the
#: home $3 only where its data/role.json names the server $1 and the copy $2 ($4: "folder", the folder itself;
#: "contents", what is in it; "": not this), the code folder $5 only where its CODE_MARK ($6) names that server, or it
#: is empty (a copy that failed before its first file; "": not this) -> what was done, one line; exit 3: one not as add
#: made it (nothing of it removed)
PURGE = r"""import json, os, shutil, sys
server, copy, home, how, code, mark = sys.argv[1:7]
top = {"/", os.path.realpath(os.path.expanduser("~"))}
def read(path):
    try:
        with open(path, encoding="utf-8") as fh:
            got = json.load(fh)
        return got if isinstance(got, dict) else {}
    except Exception:
        return {}
def plain(path):
    return (os.path.isabs(path) and os.path.isdir(path) and not os.path.islink(path)
            and os.path.realpath(path) not in top)
done, left = [], []
if home and how:
    role = read(os.path.join(home, "data", "role.json"))
    if not os.path.lexists(home):
        done.append("%s was gone already" % home)
    elif not plain(home) or role.get("role") != "copy" or role.get("server") != server or role.get("copy") != copy:
        left.append("%s is not the home this server's instance was made in: left as it is" % home)
    elif how == "folder":
        shutil.rmtree(home)
        done.append("removed " + home)
    else:
        for name in os.listdir(home):
            p = os.path.join(home, name)
            if os.path.isdir(p) and not os.path.islink(p):
                shutil.rmtree(p)
            else:
                os.unlink(p)
        done.append("emptied " + home)
if code:
    if not os.path.lexists(code):
        done.append("%s was gone already" % code)
    elif plain(code) and not os.listdir(code):
        os.rmdir(code)
        done.append("removed " + code + " (empty)")
    elif not plain(code) or read(os.path.join(code, mark)).get("server") != server:
        left.append("%s is not a code folder made for this server's instances: left as it is" % code)
    else:
        shutil.rmtree(code)
        done.append("removed " + code)
print("; ".join(done + left))
sys.exit(3 if left else 0)
"""


class RemoteError(Exception):
    """What a remote instance's command could not do, in plain words."""


def mark(folder: str, server: str, copy: str) -> None:
    """`folder` marked as the data folder of an instance on another machine than its server's: its role.json {"role":
    "copy", "server": the server's folder (a path on the server's machine), "copy": its copy's id} -- the shape R3's
    galaxia/core/db/copy.py `mark` writes and core/home.py's `copied` reads; MAKE writes the same there."""
    path = os.path.join(folder, homes.ROLE_FILE)
    os.makedirs(folder, exist_ok=True)
    tmp = f"{path}.{os.getpid()}.tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump({"role": COPY_ROLE, "server": server, "copy": copy}, fh, indent=2, sort_keys=True)
        fh.write("\n")
    os.replace(tmp, path)


class Said:
    """A flow's steps said on a terminal: each step a line, what came of it the next."""

    def __init__(self, out: Optional[Callable[[str], None]] = None, *, on_step: Optional[Callable[[str], None]] = None):
        self.out = out or (lambda text: print(text, flush=True))
        self.on_step = on_step

    def step(self, text: str) -> None:
        if self.on_step is None:
            self.out(f"  {text}")
        else:
            self.on_step(text)

    def said(self, text: str) -> None:
        self.out(f"    {text}")


# ---------------------------------------------------------------------------------------------- what is kept


@contextmanager
def _locked(server: str) -> Iterator[None]:
    """The server's instances.json and copies.json written one writer at a time."""
    fd = os.open(os.path.join(server, FILE + ".lock"), os.O_RDWR | os.O_CREAT, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield
    finally:
        fcntl.flock(fd, fcntl.LOCK_UN)
        os.close(fd)


def _read(path: str) -> Dict[str, Any]:
    try:
        with open(path, encoding="utf-8") as fh:
            got = json.load(fh)
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as exc:
        raise RemoteError(f"{path} can't be read ({exc}): nothing was changed") from None
    return got if isinstance(got, dict) else {}


def _write(path: str, value: Dict[str, Any], *, durable: bool = False) -> None:
    tmp = f"{path}.{os.getpid()}.tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(value, fh, indent=1, sort_keys=True)
        fh.write("\n")
        if durable:
            fh.flush()
            os.fsync(fh.fileno())
    os.replace(tmp, path)
    if durable:
        from galaxia.core.db.write_gate import sync_directory
        sync_directory(os.path.dirname(path))


def kept(server: str) -> Dict[str, Dict[str, Any]]:
    """The instances on other machines the server keeps (its instances.json), by name: {} where there is none."""
    got = _read(os.path.join(server, FILE)).get("instances")
    return {str(k): dict(v) for k, v in got.items() if isinstance(v, dict)} if isinstance(got, dict) else {}


def move_roster(folder: str, *, links: Optional[List[Dict[str, Any]]] = None) -> Dict[str, Any]:
    """The registered copies and their transport addresses, without live-state fields."""
    from galaxia.core.db import changes

    copies = changes.copies(folder)
    instances = {name: {key: entry[key] for key in ("name", "machine", "link", "copy", "home", "reach",
                                                  "code", "scope", "authority", "move_link") if key in entry}
                 for name, entry in kept(folder).items() if not entry.get("standby")}
    for entry in instances.values():
        # The copy registry is authoritative for scope. Expanding it needs only one atomic write.
        copy_id = entry.get("copy")
        copy = copies.get(copy_id, {}) if isinstance(copy_id, str) else {}
        if "scope" in copy:
            entry["scope"] = copy["scope"]
    if links is None:
        links = store.load(folder)
    return {"instances": instances, "copies": copies,
            "links": [entry for entry in links if store.instance(entry)]}


@contextmanager
def locked_move_roster(folder: str) -> Iterator[Dict[str, Any]]:
    """Hold both registration files stable while the writer binds or fences a move."""
    with _locked(folder), store.locked_instances(folder) as links:
        yield move_roster(folder, links=links)


def move_replicas(plan: Dict[str, Any]) -> List[Dict[str, Any]]:
    return [entry for name, entry in sorted(plan["roster"]["instances"].items()) if name != plan["target"]] + [
        plan["former"]
    ]


def _keep(server: str, record: Dict[str, Any], *, durable: bool = False) -> None:
    with _locked(server):
        path = os.path.join(server, FILE)
        whole = _read(path)
        listed = dict(whole.get("instances") or {})
        listed[record["name"]] = record
        _write(path, {**whole, "instances": listed}, durable=durable)


def _drop(server: str, name: str) -> bool:
    with _locked(server):
        path = os.path.join(server, FILE)
        whole = _read(path)
        listed = dict(whole.get("instances") or {})
        if listed.pop(name, None) is None:
            return False
        _write(path, {**whole, "instances": listed})
        return True


def replica_routes_file(folder: str, move: str) -> str:
    if not move_id.valid(move):
        raise ValueError("invalid server move ID")
    return os.path.join(folder, f"server-replicas-{move}.json")


def _existing_replica_links(folder: str, replicas: List[Dict[str, Any]]) -> set[str]:
    """Identify routes already installed by a previous promotion attempt."""
    machines = {entry["name"]: entry for entry in store.load(folder)}
    found: set[str] = set()
    for replica in replicas:
        if replica.get("move_link"):
            continue
        link = replica["link"]
        existing = machines.get(link)
        if existing is None:
            continue
        if not store.instance(existing) or existing["home"] != replica["home"] or existing["reach"] != replica["reach"]:
            raise RemoteError(f"the standby already uses the link {link} for a different machine or instance")
        found.add(link)
    return found


def check_replica_routes(folder: str, move: str, replicas: List[Dict[str, Any]]) -> None:
    if _read(replica_routes_file(folder, move)).get("replicas", []) != replicas:
        raise RemoteError("the standby has not saved routes for all independent replicas")
    _existing_replica_links(folder, replicas)


def stage_replica_routes(home: str, move: str, source: str, replicas: List[Dict[str, Any]], *,
                         existing_copy: str = "", build: str = "", move_link_plan: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Verify from the standby that it will be able to reconnect its independent replicas."""
    import subprocess

    from galaxia.core.db import copy
    from . import bundle

    folder = os.path.realpath(homes.data(home))
    role = copy.role(folder)
    if not role or (role.get("copy"), role.get("server"), bool(role.get("standby"))) != (
            existing_copy or move, source, not existing_copy):
        raise RemoteError("the standby belongs to another source")
    path = replica_routes_file(folder, move)
    old = _read(path).get("replicas", [])
    ready: List[Dict[str, Any]] = []
    problems: Dict[str, str] = {}
    for entry in replicas:
        if entry.get("move_link"):
            from . import move_link

            if move_link_plan is None or entry != move_link_plan["former"]:
                problems[entry["name"]] = "the replica needs its configured move link to the destination"
                continue
            move_link.check_plan(folder, entry["move_link"], move_link_plan)
            ready.append(entry)
            continue
        if entry not in old:
            transport = K.transport_of(entry["reach"])
            command = ["sh", "-c", REPLICA_CAPABILITY, "sh", entry["code"], entry["home"]]
            try:
                runner = run.Runner()
                if build:
                    revision = ["sh", "-c", CLIENT_MOVE_CAPABILITY, "sh", entry["code"], build]
                    compatible = runner.run(K.there(transport, revision), timeout=run.PROBE_WAIT)
                    if not compatible.ok:
                        problems[entry["name"]] = servers._said(compatible)
                        continue
                checked = runner.run(K.there(transport, command), timeout=run.PROBE_WAIT) if not entry.get("authority") else None
            except (OSError, rpc.Error) as exc:
                problems[entry["name"]] = str(exc)
                continue
            if checked is not None and not checked.ok:
                problems[entry["name"]] = servers._said(checked)
                continue
            route = replica_move_route(source, folder, move, entry)
            try:
                with subprocess.Popen(bundle.command(entry["reach"]), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                      stderr=subprocess.DEVNULL, cwd=folder, start_new_session=True) as proc:
                    try:
                        assert proc.stdin is not None and proc.stdout is not None
                        bundle.start(proc.stdin.fileno(), proc.stdout.fileno(), entry["home"], None,
                                     wait=run.PROBE_WAIT, instance=True, server=folder, route=route, stage=True)
                    finally:
                        run.Runner._end(proc)
            except (bundle.Failed, OSError, ValueError) as exc:
                problems[entry["name"]] = str(exc)
                continue
        ready.append(entry)
    _write(path, {"source": source, "replicas": ready}, durable=True)
    return {"replicas": ready, "problems": problems}


def replica_move_route(source: str, destination: str, move: str, entry: Dict[str, Any]) -> Dict[str, Any]:
    route = {"source": source, "destination": destination, "move": move, "copy": entry["copy"]}
    if entry.get("authority"):
        route["authority"] = True
    return route


def install_replica_routes(folder: str, move: str, *, replace: bool = False) -> None:
    """Give the promoted server the registrations its machine service will reconnect."""
    manifest = _read(replica_routes_file(folder, move))
    replicas = manifest.get("replicas", [])
    installed = _existing_replica_links(folder, replicas)
    if replace:
        wanted = {entry["name"] for entry in replicas}
        for name in kept(folder).keys() - wanted:
            _drop(folder, name)
        for entry in store.instances(folder):
            if entry["name"] not in installed:
                store.remove(folder, entry["name"])
    for entry in replicas:
        route = replica_move_route(manifest["source"], os.path.realpath(folder), move, entry)
        _keep(folder, dict(entry, move_route=route), durable=True)
        if not entry.get("move_link") and entry["link"] not in installed:
            store.add(folder, entry["link"], entry["reach"], entry["home"], instance=True)
    if any(not entry.get("move_link") for entry in replicas):
        from galaxia.core.db.write_gate import sync_directory

        with open(homes.machines_file(folder), "rb") as file:
            os.fsync(file.fileno())
        sync_directory(folder)


def list_copy(server: str, copy: str, entry: Dict[str, Any]) -> None:
    """The copy listed in the server's copies.json (R2's: the database service records changes while one is)."""
    with _locked(server):
        path = os.path.join(server, COPIES_FILE)
        whole = _read(path)
        copies = dict(whole.get("copies") or {})
        copies[copy] = dict(entry)
        _write(path, {**whole, "copies": copies})


def _registered_clients(server: str, copies: Dict[str, Any]) -> Iterator[Dict[str, Any]]:
    for name, instance in kept(server).items():
        copy_id = instance.get("copy")
        copy = copies.get(copy_id) if isinstance(copy_id, str) else None
        if not isinstance(copy, dict):
            continue
        machine, home = instance.get("machine"), instance.get("home")
        if not isinstance(machine, str) or not isinstance(home, str):
            continue
        scope = copy.get("scope")
        groups = scope.get("groups") if isinstance(scope, dict) else None
        if scope != "whole" and (not isinstance(groups, list)
                                 or any(not isinstance(g, str) or not g or g != g.strip() for g in groups)):
            continue
        yield {"id": copy_id, "name": name, "machine": machine, "path": home, "data": posixpath.join(home, DATA),
               "standby": bool(instance.get("standby")),
               "groups": None if scope == "whole" else groups}


def registered_clients(server: str) -> List[Dict[str, Any]]:
    """Local replicas known to the data server, including a standby a full client can use."""
    path = os.path.join(server, COPIES_FILE)
    return list(_registered_clients(server, _read(path).get("copies") or {}))


def add_client_groups(server: str, copy_id: str, machine: str, groups: Sequence[str]) -> List[str]:
    """Widen a registered replica's scope. Its normal replication pull refreshes the databases."""
    with _locked(server):
        path = os.path.join(server, COPIES_FILE)
        registry = _read(path)
        copies = registry.get("copies") or {}
        client = next((c for c in _registered_clients(server, copies) if c["id"] == copy_id
                       and c["machine"] == machine and not c["standby"]), None)
        if client is None:
            raise RemoteError("the selected client registration has changed")
        if client["groups"] is None:
            return []
        added = sorted(set(groups) - set(client["groups"]))
        if added:
            copies[copy_id] = {**copies[copy_id], "scope": scope_of([*client["groups"], *added], False)}
            _write(path, {**registry, "copies": copies}, durable=True)
        return added


def replace_copies(server: str, copies: Dict[str, Any]) -> None:
    """Install the fenced source's replica registry before opening the replacement."""
    with _locked(server):
        _write(os.path.join(server, COPIES_FILE), {"copies": copies}, durable=True)


def unlist_copy(server: str, copy: str) -> bool:
    with _locked(server):
        path = os.path.join(server, COPIES_FILE)
        whole = _read(path)
        copies = dict(whole.get("copies") or {})
        if copies.pop(copy, None) is None:
            return False
        _write(path, {**whole, "copies": copies})
        return True


def scope_said(scope: Any) -> str:
    """A copy's scope in words: "every group" or "the groups g1, g2" ("no group" for none)."""
    if scope == "whole":
        return "every group"
    groups = scope.get("groups") if isinstance(scope, dict) else None
    groups = [str(g) for g in groups] if isinstance(groups, list) else []
    return ("the group " if len(groups) == 1 else "the groups ") + ", ".join(groups) if groups else "no group"


def scope_of(groups: Optional[Sequence[str]], whole: bool) -> Any:
    """The scope as copies.json says it, from what was said: --whole, or --groups -- one of them; RemoteError else."""
    named = [g.strip() for g in groups or [] if g and g.strip()]
    if whole and named:
        raise RemoteError("say one of --groups and --whole: --groups names the groups whose data the instance holds, "
                          "--whole copies every group's")
    if whole:
        return "whole"
    if not named:
        raise RemoteError("say what the instance on the other machine holds: --groups g1,g2 names the groups whose "
                          "data is copied there; --whole copies every group's to that machine, which is your call to "
                          "make (a privacy one): nothing is assumed")
    return {"groups": sorted(set(named))}


# ---------------------------------------------------------------------------------------------- the server's list


class Listing:
    """The server's machines.json: through its machines service where it answers (the link made or closed at once),
    else the file itself (the link made once that service runs: `ensure`)."""

    def __init__(self, server: str):
        self.server = server

    def _client(self) -> Any:
        from . import machines_client
        path = homes.machines_socket(self.server)
        if rpc.ping(path, 1.0) is None:
            return None
        try:
            return machines_client.connect(path, name="galaxia server")
        except rpc.Error:
            return None

    def machines(self) -> List[store.Entry]:
        try:
            return store.load(self.server)
        except ValueError as exc:
            raise RemoteError(str(exc)) from None

    def add(self, name: str, reach: Sequence[str], home: str) -> None:
        c = self._client()
        if c is None:
            try:
                store.add(self.server, name, list(reach), home, instance=True)
            except ValueError as exc:
                raise RemoteError(str(exc)) from None
            return
        try:
            c.add(name, list(reach), home, instance=True)
        except rpc.Error as exc:
            raise RemoteError(exc.message or exc.kind) from None
        finally:
            c.rpc.close()

    def remove(self, name: str) -> bool:
        c = self._client()
        if c is None:
            return store.remove(self.server, name)
        try:
            return bool(c.remove(name))
        except rpc.Error as exc:
            raise RemoteError(exc.message or exc.kind) from None
        finally:
            c.rpc.close()

    def state(self, name: str) -> Optional[Dict[str, Any]]:
        """Its link's state as the server's machines service has it; None where that service doesn't answer."""
        c = self._client()
        if c is None:
            return None
        try:
            got = [dict(s) for s in c.state(name)]
        except rpc.NotFound:
            got = []
        except rpc.Error:
            return None
        finally:
            c.rpc.close()
        return got[0] if got else {"state": "unlisted"}


# ---------------------------------------------------------------------------------------------- paths there


def _path_there(path: str, home_dir: str, what: str) -> str:
    """A path said for the machine there, full: one under ~ there under its home folder `home_dir`. RemoteError: not
    a full path, nor one under ~."""
    path = (path or "").strip()
    if path == "~" or path.startswith("~/"):
        return posixpath.normpath(home_dir.rstrip("/") + path[1:])
    if not path.startswith("/"):
        raise RemoteError(f"{what} there: a full path, or one under ~, not {path!r}")
    return posixpath.normpath(path)


def as_said_there(path: str) -> str:
    """A path said on this machine's command line for the machine there: one under this machine's own home folder --
    the shell here made ~ this machine's -- said as under ~ there (`~/x`); any other as it is."""
    here = os.path.expanduser("~").rstrip("/")
    path = (path or "").strip()
    if here and (path == here or path.startswith(here + "/")):
        return "~" + path[len(here):]
    return path


def _name_of(text: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "-", text).strip("-._")[:63]


def _version(text: str) -> Tuple[int, ...]:
    try:
        return tuple(int(x) for x in text.strip().split(".")[:3])
    except ValueError:
        return ()


def _json_line(ran: Any) -> Optional[Dict[str, Any]]:
    for line in reversed((ran.out or b"").decode("utf-8", "replace").strip().splitlines()):
        try:
            got = json.loads(line)
        except ValueError:
            continue
        if isinstance(got, dict):
            return got
    return None


def files_between(repo: str, since: Optional[str], target: str) -> Optional[List[str]]:
    """The files of checkout `repo` that differ between commits `since` and `target`; None: `since` unknown there."""
    if not since:
        return None
    try:
        got = subprocess.run(["git", "-C", repo, "diff", "--name-only", "-z", "--no-renames", since, target],
                             capture_output=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired):
        return None
    if got.returncode != 0:
        return None
    return sorted({f for f in got.stdout.decode("utf-8", "surrogateescape").split("\0") if f})


def restarts_there(files: Optional[List[str]], parts: Any) -> Tuple[List[str], str]:
    """What a change of `files` restarts on an instance on another machine (UPDATING: `galaxia restart`'s names, in its
    order, the platform among them), and the file that makes it a full restart ("": none). Files unknown: every
    service."""
    if files is None:
        names = [n for n, *_ in R.SERVICES]
        full = ""
    else:
        planned = R.restarts(files, parts)
        names, full = list(planned["services"]), str(planned["full"] or "")
    return R.in_order([n for n in names if n not in NOT_THERE] + [R.WEB[0]]), full


def words(names: Sequence[str]) -> str:
    """Services by `galaxia restart`'s names, in words: "the agent service and the platform"."""
    return servers._words(list(names))


# ---------------------------------------------------------------------------------------------- the flows


class Remote:
    """The server's instances on other machines (module doc). `runner` runs commands here (runner.Runner; a test's
    own); `listing` the server's machines.json (Listing); `ensure()` the server's services started as they should run
    now (the command's: galaxia/cli/server.py) -> whether they answer; `said` where steps are said; `source` this
    machine's Galaxia checkout (servers.py's `checkout` where None)."""

    def __init__(self, server: str, runner: Any = None, listing: Any = None,
                 ensure: Optional[Callable[[], bool]] = None, said: Any = None, source: Optional[str] = None,
                 instances: Any = None):
        self.server = os.path.abspath(server)
        self.runner = runner or run.Runner()
        self.listing = listing or Listing(self.server)
        self.ensure = ensure or (lambda: True)
        self.job = said or Said()
        self._source = source
        self.instances = instances                 # (Instances: the server's agents.db's rows; the CLI's, none here)

    @property
    def source(self) -> str:
        if self._source is None:
            try:
                self._source = servers.checkout()
            except rpc.Error as exc:
                raise RemoteError(exc.message) from None
        return self._source

    def _there(self, transport: K.Transport, argv: List[str], timeout: float) -> Any:
        return self.runner.run(K.there(transport, argv), timeout=timeout)

    def _script(self, transport: K.Transport, script: str, args: List[str], timeout: float) -> Any:
        return self._there(transport, ["sh", "-c", script, "sh", *args], timeout)

    def _python(self, transport: K.Transport, program: str, args: List[str], timeout: float) -> Any:
        return self._there(transport, ["python3", "-I", "-c", program, *args], timeout)

    # -- finding

    def machine(self, name: str, near: Optional[str] = None) -> store.Entry:
        """Machine `name` as the home `near` lists it, else as the server's folder does (not an instance's link, nor a
        client that dialed in: neither is a machine this one reaches). RemoteError: none."""
        for home in ([near] if near and os.path.realpath(near) != os.path.realpath(self.server) else []) \
                + [self.server]:
            try:
                listed = store.load(home)
            except ValueError as exc:
                raise RemoteError(str(exc)) from None
            for e in listed:
                if e["name"] != name or store.instance(e):
                    continue
                if store.dialed(e):
                    raise RemoteError(f"{name} reaches this machine over its own link (it dialed in): an instance is "
                                      "made on a machine this one reaches")
                return e
        raise RemoteError(f"{name}: no machine of that name is listed here (`galaxia machines add {name} ...` lists "
                          "one; `galaxia machines list` says which are)")

    def find(self, name: str) -> Dict[str, Any]:
        """One kept, by its name or its link's. RemoteError: none."""
        listed = kept(self.server)
        record = listed.get(name) or next((row for row in listed.values() if row.get("link") == name), None)
        if record:
            if record.get("move_link"):
                raise RemoteError(f"{name} is connected over the configured move link without a direct machine route")
            return record
        raise RemoteError(f"{name}: no Galaxia instance on another machine of that name is kept by the server at "
                          f"{self.server} (`galaxia server status` lists them)")

    # -- adding

    def add(self, home: str, machine: str, scope: Any, port: Optional[int] = None, name: Optional[str] = None,
            code: Optional[str] = None, start: bool = True, near: Optional[str] = None,
            standby: bool = False) -> Dict[str, Any]:
        """(ADDING) -> its record."""
        if standby and (scope != "whole" or port is not None or not start):
            raise RemoteError("a standby starts immediately with a whole copy and no platform port")
        if scope != "whole":
            groups = scope.get("groups") if isinstance(scope, dict) else None
            scope = scope_of([str(g) for g in groups] if isinstance(groups, list) else None, False)
        if machine == store.LOCAL:
            if standby or scope == "whole":
                raise RemoteError("a local replica requires selected groups")
            reach = [sys.executable]
        else:
            reach = list(self.machine(machine, near)["reach"])
        transport = K.transport_of(reach)
        home = as_said_there(home)
        if not home:
            raise RemoteError("the instance's home there: give its folder (galaxia server add <home there> --on "
                              f"{machine})")
        try:
            homes.refused(os.path.expanduser(home) if home.startswith("~") else home)
        except homes.UsersHome as exc:
            raise RemoteError(str(exc)) from None
        if not (home.startswith("/") or home == "~" or home.startswith("~/")):
            raise RemoteError(f"the instance's home there: a full path, or one under ~, not {home!r}")
        name = _name_of(name or posixpath.basename(home.rstrip("/")).lstrip("."))
        if not name or not store.NAME.match(name):
            raise RemoteError(f"the instance's name: letters, digits, '.', '_' and '-' (--name), not {name!r}")
        link = _name_of(f"{machine}-{name}")
        if name in kept(self.server):
            raise RemoteError(f"the server keeps an instance named {name} already: give another (--name)")
        if any(e["name"] == link for e in self.listing.machines()):
            raise RemoteError(f"the server's machines.json lists {link} already: give the instance another name "
                              "(--name)")
        if port is not None and not 0 < int(port) < 65536:
            raise RemoteError(f"the port there: a number from 1 to 65535, not {port!r}")
        code = as_said_there(code or "") or (home.rstrip("/") + CODE_SUFFIX)
        source = self.source
        undo: List[Tuple[str, Callable[[], str]]] = []
        try:
            record = self._add(undo, home, machine, reach, transport, scope, port, name, link, code, start, source, standby)
        except BaseException as exc:
            why = exc.message if isinstance(exc, rpc.Error) else str(exc)
            if undo:
                self.job.step("Undoing what was made")
                for what, do in reversed(undo):
                    try:
                        self.job.said(f"{what}: {do()}")
                    except Exception as e:  # noqa: BLE001 - said, the rest undone still
                        self.job.said(f"{what}: not done ({e})")
                try:
                    self.ensure()
                except Exception:  # noqa: BLE001 - the server's services as they were
                    pass
            if isinstance(exc, (RemoteError, rpc.Error)):
                raise RemoteError(why + (" -- what was made is undone" if undo else "")) from None
            raise
        return record

    def _add(self, undo: List[Tuple[str, Callable[[], str]]], home: str, machine: str, reach: List[str],
             transport: K.Transport, scope: Any, port: Optional[int], name: str, link: str, code: str, start: bool,
             source: str, standby: bool) -> Dict[str, Any]:
        job = self.job
        job.step(f"Checking {machine}: Node, Python and the folders there")
        ran = self._script(transport, servers.CHECK, [], run.PROBE_WAIT)
        if not ran.ok:
            raise RemoteError(f"{machine} could not be asked: {servers._said(ran)}")
        lines = (ran.out or b"").decode("utf-8", "replace").splitlines() + ["", "", ""]
        node, python, home_dir = lines[0].strip(), lines[1].strip(), lines[2].strip()
        if not standby and _version(node)[:2] < servers.NODE:
            raise RemoteError(f"Node there is {node or 'not installed'}: Galaxia's platform needs "
                              f"{'.'.join(map(str, servers.NODE))} or newer")
        if _version(python)[:2] < servers.PYTHON:
            raise RemoteError(f"Python there is {python or 'not installed'}: Galaxia needs "
                              f"{'.'.join(map(str, servers.PYTHON))} or newer")
        if not home_dir.startswith("/"):
            raise RemoteError(f"{machine} said no home folder ({home_dir!r})")
        home = _path_there(home, home_dir, "the instance's home")
        code = _path_there(code, home_dir, "Galaxia's code")
        for what, path in (("the instance's home", home), ("Galaxia's code", code)):
            if path in ("/", home_dir.rstrip("/")):
                raise RemoteError(f"{what} there: a folder of its own, not {path}")
        if code == home or code.startswith(home + "/") or home.startswith(code + "/"):
            raise RemoteError(f"the instance's home ({home}) and Galaxia's code ({code}) there: two folders apart")
        ran = self._python(transport, LOOK, [home, code, CODE_MARK], run.PROBE_WAIT)
        seen = _json_line(ran) if ran.ok else None
        if seen is None:
            raise RemoteError(f"the folders there could not be looked at: {servers._said(ran)}")
        h, c = seen.get("home") or {}, seen.get("code") or {}
        if h.get("there") and not h.get("empty"):
            raise RemoteError(f"{home} is there already on {machine} and holds something: give a new folder for the "
                              "instance (one kept from an earlier instance is removed with `galaxia server remove "
                              "<it> --purge`)")
        reuse = bool(c.get("there"))
        if reuse and (not c.get("folder") or (c.get("mark") or {}).get("server") != self.server):
            raise RemoteError(f"{code} is there already on {machine}, and no `galaxia server add` made it for this "
                              "server's instances: Galaxia's code is copied into a folder of its own -- give another "
                              "(--code)")
        job.said(f"Node {node}, Python {python}; the home {home}" + (" (an empty folder)" if h.get("there") else "")
                 + f", Galaxia's code {code}" + (" (made for this server's instances before: copied into)"
                                                 if reuse else ""))

        job.step(f"Copying Galaxia to {code} there")
        commit = servers.commit_of(source)
        extra = {CODE_MARK: (json.dumps({"server": self.server, "made": time.time()}) + "\n").encode()}
        if commit:
            extra[clients.COMMIT_FILE] = (commit + "\n").encode()
        if not reuse:
            undo.append((f"Galaxia's code {code} there", lambda: self._purge(transport, "", "", "", code)))
        try:
            copied = copying.copy_in(self.runner, transport, source, code, extra=extra)
        except rpc.Error as exc:
            raise RemoteError(exc.message) from None
        job.said(f"{copied['files']} files" + (f", at {commit[:8]}" if commit else ""))
        job.step("Installing it there (a few minutes)")
        ran = self._script(transport, servers.INSTALL, [code], servers.INSTALL_WAIT)
        if not ran.ok:
            raise RemoteError(f"installing Galaxia there failed: {servers._said(ran)}")
        if not standby:
            job.step("Building its page there (a few minutes)")
            ran = self._script(transport, servers.BUILD, [code], servers.BUILD_WAIT)
            if not ran.ok:
                raise RemoteError(f"building Galaxia's page there failed: {servers._said(ran)}")

        job.step(f"Making the instance's home {home} there")
        ran = self._python(transport, MAKE, [code, home, self.server, DATA, *(["standby"] if standby else [])],
                           run.PROBE_WAIT)
        made = _json_line(ran) if ran.ok else None
        if made is None or not made.get("copy"):
            raise RemoteError(f"its home could not be made there: {servers._said(ran)}")
        copy, how = str(made["copy"]), str(made.get("made") or "folder")
        undo.append((f"its home {home} there", lambda: self._purge(transport, copy, home, how, "")))
        job.said(f"its data in {made.get('data')}, a copy of this server's ({scope_said(scope)}); its id {copy}")

        job.step(f"Listing it on the server: its link {link} and its copy")
        self.listing.add(link, reach, home)
        undo.append((f"the link {link}", lambda: "taken off machines.json" if self.listing.remove(link)
                     else "not listed"))
        list_copy(self.server, copy, {"name": name, "machine": machine, "home": home, "scope": scope})
        undo.append(("its copy", lambda: "taken off copies.json" if unlist_copy(self.server, copy) else "not listed"))
        record: Dict[str, Any] = {"name": name, "machine": machine, "link": link, "reach": reach, "home": home,
                                  "code": code, "port": port, "copy": copy, "scope": scope, "commit": commit,
                                  "made": {"home": how, "code": not reuse}, "added": time.time(),
                                  "updated": time.time(), "address": None,
                                  "backends": {n: a["code"] for n, a in (servers._shipped_codes(source) or {}).items()
                                               if a.get("code")}}
        if standby:
            record["standby"] = True
        _keep(self.server, record)
        undo.append(("its record", lambda: "dropped" if _drop(self.server, name) else "not kept"))
        job.said(f"machines.json lists {link}; copies.json lists its copy, holding {scope_said(scope)}")
        if not self.ensure() and start:
            raise RemoteError("the server's services did not start (`galaxia server status` says which): the instance "
                              "reaches the server through them")
        if not start:
            job.step("Not started (asked so)")
            job.said(f"`galaxia server update {name}` starts it there")
            return record
        return self._start(record, transport, undo)

    def _start(self, record: Dict[str, Any], transport: K.Transport,
               undo: Optional[List[Tuple[str, Callable[[], str]]]] = None) -> Dict[str, Any]:
        """The instance started there (ADDING's 5) -> its record, its port and address kept."""
        job, name = self.job, record["name"]
        job.step(f"Waiting for its link ({record['link']}) to be up")
        deadline, state = time.monotonic() + LINK_WAIT, None
        while True:
            state = self.listing.state(record["link"])
            if state is not None and state.get("state") == "reachable":
                break
            if time.monotonic() >= deadline:
                why = ("the server's machines service doesn't answer (`galaxia server start`)" if state is None else
                       f"{state.get('state')}{': ' + str(state['why']) if state.get('why') else ''}")
                raise RemoteError(f"the link to the instance is not up in {LINK_WAIT:g} s ({why}): it reaches the "
                                  "server through it")
            time.sleep(0.5)
        job.said("up")
        if record.get("standby"):
            job.step(f"Starting standby replication on {record['machine']}")
            if undo is not None:
                undo.append(("standby there", lambda: self._stop(transport, record)[1]))
            ran = self._script(transport, STANDBY, [record["code"], record["home"]], servers.START_WAIT)
            if not ran.ok:
                raise RemoteError(f"the standby did not start: {servers._said(ran)}")
            record = dict(record, started=time.time())
            _keep(self.server, record)
            return record
        port = record.get("port")
        if not port:
            ran = self._python(transport, PORT, [str(DEFAULT_PORT)], run.PROBE_WAIT)
            text = run.first_line(ran) if ran.ok else ""
            if not text.isdigit():
                raise RemoteError(f"no free port could be found there from {DEFAULT_PORT}: {servers._said(ran)}")
            port = int(text)
        job.step(f"Starting it there on port {port}")
        if undo is not None:
            undo.append(("Galaxia there", lambda: self._stop(transport, record)[1]))
        ran = self._script(transport, servers.START, [record["code"], record["home"], str(port), record["machine"], ""],
                           servers.START_WAIT)
        address = servers.address_of((ran.out or b"").decode("utf-8", "replace"))
        if not ran.ok or address is None:
            raise RemoteError(f"Galaxia did not start there: {servers._said(ran)}")
        record = dict(record, port=port, address=address, started=time.time())
        _keep(self.server, record)
        job.said(f"its platform answers at {address} on {record['machine']} (its own: a window onto it, or a "
                 "Terminal there, reaches it)")
        return record

    def _stop(self, transport: K.Transport, record: Dict[str, Any]) -> Tuple[bool, str]:
        ran = self._script(transport, servers.STOP, [record["code"], record["home"]], servers.START_WAIT)
        return ran.ok, ("stopped" if ran.ok else f"not stopped: {servers._said(ran)}")

    def _purge(self, transport: K.Transport, copy: str, home: str, how: str, code: str) -> str:
        ran = self._python(transport, PURGE, [self.server, copy, home, how, code, CODE_MARK], run.PROBE_WAIT)
        said = run.first_line(ran) if ran.out else ""
        if not ran.ok:
            raise RemoteError(said or servers._said(ran))
        return said or "nothing there"

    # -- removing

    def remove(self, name: str, purge: bool = False, force: bool = False) -> Dict[str, Any]:
        """(REMOVING) -> its record."""
        record = self.find(name)
        job, name = self.job, record["name"]
        transport = K.transport_of(record.get("reach") or [])
        job.step(f"Stopping Galaxia there ({record['home']} on {record['machine']})")
        # (its row in the server's instances dropped first: its going, as the server's router tells it, then finds the
        # server's other instances one fewer -- a home back to one instance follows nothing again, I5b; put back where
        # the stop is refused, so that nothing was changed)
        dropped = self._forget(str(record.get("copy") or ""))
        stopped, said = self._stop(transport, record)
        if not stopped and not force:
            if dropped is not None:
                self._remember(dropped)
            raise RemoteError(f"the instance {name} on {record['machine']} was {said}: nothing was changed -- "
                              "--force takes it off the server's lists anyway, leaving what runs there as it is")
        job.said(said if stopped else f"{said}: what runs there runs on, and no longer reaches the server")
        if dropped is not None:
            job.said("the server's instances no longer list it")
            agents, apps = self._left(str(record.get("copy") or ""))
            if agents or apps:
                job.said(f"its {agents} agent{'s' * (agents != 1)} and {apps} app window{'s' * (apps != 1)} stay in "
                         "the list: they can be closed or discarded from any instance's page (nothing else of them "
                         "runs)")
        job.step(f"Taking it off the server's lists: its link {record['link']} and its copy")
        gone = self.listing.remove(record["link"])
        unlisted = unlist_copy(self.server, str(record.get("copy") or ""))
        _drop(self.server, name)
        job.said(("machines.json no longer lists it" if gone else "machines.json listed no such link")
                 + "; " + ("copies.json no longer lists its copy (no change is recorded for it from now on)"
                           if unlisted else "copies.json listed no copy of it"))
        try:
            self.ensure()
        except Exception as exc:  # noqa: BLE001 - said; the lists are right, the services catch up at their start
            job.said(f"the server's services were not looked at: {exc}")
        if not purge:
            job.step(f"Its folders stay on {record['machine']}: {record['home']} and {record['code']}")
            return record
        job.step(f"Removing its folders there")
        if not stopped:
            job.said("not reached: they stay")
            return record
        shared = [r["name"] for r in kept(self.server).values()
                  if r.get("machine") == record["machine"] and r.get("code") == record.get("code")]
        made = record.get("made") or {}
        code = str(record.get("code") or "") if made.get("code") and not shared else ""
        try:
            said = self._purge(transport, str(record.get("copy") or ""), record["home"], str(made.get("home") or ""),
                               code)
        except RemoteError as exc:
            said = str(exc)
        job.said(said + (f"; {record['code']} stays: {', '.join(shared)} runs from it" if shared else "")
                 + ("" if made.get("code") or shared else f"; {record['code']} stays: this instance did not make it"))
        return record

    def replica_routes(self, standby: Dict[str, Any]) -> List[Dict[str, Any]]:
        return [row for name, row in sorted(kept(self.server).items())
                if name != standby["name"] and not row.get("standby")]

    def unstaged_instances(self, record: Dict[str, Any]) -> List[str]:
        """Check that every copy has an acknowledged connection from the replacement."""
        from galaxia.core.db import changes

        replicas = self.replica_routes(record)
        registered = {row["link"] for row in replicas} | {record["link"]}
        acknowledged = record.get("staged_instances", [])
        unready = {row["name"] for row in replicas if row not in acknowledged}
        unready.update(row["name"] for row in kept(self.server).values()
                       if row.get("standby") and row["name"] != record["name"])
        unready.update(entry["name"] for entry in store.instances(self.server) if entry["name"] not in registered)
        if changes.copies(self.server).keys() - ({record["copy"]} | {row["copy"] for row in replicas}) and not unready:
            unready.add("an additional replica in copies.json")
        return sorted(unready)

    def stage_replicas(self, name: str) -> None:
        record = self.find(name)
        if not record.get("standby"):
            raise RemoteError(f"{name} is not a server standby")
        replicas = self.replica_routes(record)
        if not replicas and not record.get("staged_instances"):
            return
        self.job.step("Preparing connections from the new server to its replicas")
        transport = K.transport_of(record["reach"])
        ran = self._script(transport, STAGE_REPLICAS, [record["code"], record["home"], str(record["copy"]),
                           os.path.realpath(self.server), json.dumps(replicas)], servers.START_WAIT)
        got = _json_line(ran) if ran.ok else None
        if got is None:
            raise RemoteError(f"replica routes could not be staged: {servers._said(ran)}")
        _keep(self.server, dict(record, staged_instances=got["replicas"]), durable=True)
        if got["problems"]:
            details = ", ".join(f"{key}: {problem}" for key, problem in got["problems"].items())
            raise RemoteError(f"replica routes could not be staged: {details}")


    def standby_positions(self, name: str) -> Dict[str, Any]:
        return self._standby_status(self.find(name), STANDBY_STATUS)

    def standby_progress(self, record: Dict[str, Any]) -> Dict[str, Any]:
        return self._standby_status(record, STANDBY_PROGRESS)

    def _standby_status(self, record: Dict[str, Any], script: str) -> Dict[str, Any]:
        if not record.get("standby"):
            raise RemoteError(f"{record['name']} is not a server standby")
        transport = K.transport_of(record["reach"])
        ran = self._script(transport, script, [record["code"], record["home"]], run.PROBE_WAIT)
        got = _json_line(ran) if ran.ok else None
        if got is None:
            raise RemoteError(f"the standby positions could not be read: {servers._said(ran)}")
        return got

    def standby_route(self, record: Dict[str, Any]) -> Dict[str, Any]:
        """Identify the server listeners while the standby only replicates."""
        transport = K.transport_of(record["reach"])
        ran = self._script(transport, STANDBY_ROUTE,
                           [record["code"], record["home"], str(record["copy"]), os.path.realpath(self.server),
                            json.dumps(self.replica_routes(record))], run.PROBE_WAIT)
        got = _json_line(ran) if ran.ok else None
        if not got or not isinstance(got.get("folder"), str) or not isinstance(got.get("sockets"), dict):
            raise RemoteError(f"the standby route could not be prepared: {servers._said(ran)}")
        return got

    def start_moved_server(self, record: Dict[str, Any], folder: str, move: str) -> None:
        transport = K.transport_of(record["reach"])
        ran = self._script(transport, START_MOVED_SERVER, [record["code"], record["home"], folder, move],
                           servers.START_WAIT)
        if not ran.ok:
            raise RemoteError(f"the moved server could not start: {servers._said(ran)}")

    def activate_standby(self, record: Dict[str, Any], move: str, copy: str, source: str) -> None:
        """Make the fenced destination authoritative and list the former source's replica."""
        transport = K.transport_of(record["reach"])
        ran = self._script(transport, ACTIVATE_STANDBY, [record["code"], record["home"], move, copy, source],
                           servers.START_WAIT)
        if not ran.ok:
            raise RemoteError(f"the replacement's services did not start: {servers._said(ran)}")

    def return_source(self, record: Dict[str, Any], route: Dict[str, str], action: str) -> None:
        transport = K.transport_of(record["reach"])
        ran = self._script(transport, RETURN_SOURCE,
                           [record["code"], record["home"], route["source"], action, json.dumps(route)],
                           servers.START_WAIT)
        if not ran.ok:
            raise RemoteError(f"the VM return could not {action}: {servers._said(ran)}")

    def _forget(self, instance: str) -> Optional[Dict[str, Any]]:
        """Its row in the server's instances dropped (`instances`: Instances) -> the row, None where there was none or it
        could not be dropped (said: the rest of the removal goes on)."""
        if self.instances is None or not instance:
            return None
        try:
            return cast(Optional[Dict[str, Any]], self.instances.drop(instance))
        except Exception as exc:  # noqa: BLE001 - said; the server's lists are what removing is for
            self.job.said(f"its row in the server's instances not dropped ({exc}): the server's other instances keep "
                          "counting it until it is")
            return None

    def _left(self, instance: str) -> Tuple[int, int]:
        """(step 45) What the removed instance leaves in the list (`instances`' `left`): (agents, app windows)."""
        try:
            return cast(Tuple[int, int], self.instances.left(instance))
        except Exception:  # noqa: BLE001 - not said, the removal done all the same
            return 0, 0

    def _remember(self, row: Dict[str, Any]) -> None:
        try:
            self.instances.put(row)
        except Exception as exc:  # noqa: BLE001 - said
            self.job.said(f"its row in the server's instances not put back ({exc}): it is listed again at its next start")

    # -- what there is

    def status(self) -> List[Dict[str, Any]]:
        try:
            got = _read(os.path.join(self.server, COPIES_FILE)).get("copies")
        except RemoteError:
            got = None
        copies = got if isinstance(got, dict) else {}
        listed = {e["name"] for e in store.instances(self.server)}
        out = []
        for name, record in sorted(kept(self.server).items()):
            state = self.listing.state(str(record.get("link")))
            out.append({**({"standby": True} if record.get("standby") else {}),
                        **{k: record.get(k) for k in ("name", "machine", "link", "home", "code", "port", "commit",
                                                     "address")},
                        "listed": record.get("link") in listed, "copied": str(record.get("copy")) in copies,
                        "scope": (copies.get(str(record.get("copy"))) or {}).get("scope", record.get("scope")),
                        "link_state": None if state is None else state.get("state"),
                        "why": None if state is None else state.get("why")})
        return out

    # -- updating

    def plan(self, repo: str, target: str, parts: Any = None) -> List[Dict[str, Any]]:
        """(UPDATING) What an update of this machine to `target` does to each kept: [{name, machine, link, home, code,
        commit, state, restarts, why}] -- state "update" (its `restarts` there), "current" (at `target` already),
        "full" (its supervisor's code changed: `why`; not updated), "unreachable" (its link down: `why`)."""
        out = []
        for name, record in sorted(kept(self.server).items()):
            if record.get("standby"):
                continue
            item: Dict[str, Any] = {k: record.get(k) for k in ("name", "machine", "link", "home", "code", "port",
                                                                  "commit")}
            item.update(target=target, restarts=[], why="")
            state = self.listing.state(str(record.get("link")))
            if state is None or state.get("state") != "reachable":
                item.update(state="unreachable", why=(
                    "the server's machines service doesn't answer" if state is None else
                    f"its link is {state.get('state')}" + (f": {state['why']}" if state.get("why") else "")))
            elif record.get("commit") == target:
                item["state"] = "current"
            else:
                names, full = restarts_there(files_between(repo, record.get("commit"), target), parts)
                if full:
                    item.update(state="full", why=full)
                else:
                    item.update(state="update", restarts=names)
            out.append(item)
        return out

    def prepare(self, item: Dict[str, Any]) -> bool:
        """(UPDATING) Its code brought to this checkout's there: copied in, installed, built -> whether done (what went
        wrong said, the instance then left as it runs)."""
        job, record = self.job, self.find(item["name"])
        transport = K.transport_of(record.get("reach") or [])
        where = f"{record['name']} on {record['machine']}"
        try:
            job.step(f"{where}: asking whether it runs there")
            ran = self._script(transport, servers.RUNNING, [record["home"]], run.PROBE_WAIT)
            if not ran.ok:
                raise RemoteError(f"not reached: {servers._said(ran)}")
            item["running"] = run.first_line(ran) == "running"
            job.said("it runs" if item["running"] else "it doesn't run: its code is brought up, it is not started")
            self._code(record, transport)
            item["prepared"] = True
            return True
        except (RemoteError, rpc.Error) as exc:
            item.update(prepared=False, failed=exc.message if isinstance(exc, rpc.Error) else str(exc))
            job.said(f"{where}: not updated -- {item['failed']}")
            return False

    def _code(self, record: Dict[str, Any], transport: K.Transport) -> None:
        job, code = self.job, record["code"]
        job.step(f"Copying Galaxia to {code} on {record['machine']}")
        commit = servers.commit_of(self.source)
        extra = {CODE_MARK: (json.dumps({"server": self.server, "made": time.time()}) + "\n").encode()}
        if commit:
            extra[clients.COMMIT_FILE] = (commit + "\n").encode()
        try:
            copied = copying.copy_in(self.runner, transport, self.source, code, extra=extra)
        except rpc.Error as exc:
            raise RemoteError(exc.message) from None
        job.said(f"{copied['files']} files" + (f", at {commit[:8]}" if commit else ""))
        job.step("Installing it there")
        ran = self._script(transport, servers.INSTALL, [code], servers.INSTALL_WAIT)
        if not ran.ok:
            raise RemoteError(f"installing Galaxia there failed: {servers._said(ran)}")
        job.step("Building its page there")
        ran = self._script(transport, servers.BUILD, [code], servers.BUILD_WAIT)
        if not ran.ok:
            raise RemoteError(f"building Galaxia's page there failed: {servers._said(ran)}")

    def restart(self, item: Dict[str, Any]) -> bool:
        """(UPDATING) What changed restarted there, its code prepared (`prepare`), then its apps' backends; its record
        kept at this checkout's commit -> whether done."""
        job, record = self.job, self.find(item["name"])
        transport = K.transport_of(record.get("reach") or [])
        where = f"{record['name']} on {record['machine']}"
        commit = servers.commit_of(self.source)
        if not item.get("running"):
            _keep(self.server, dict(record, commit=commit, updated=time.time()))
            job.said(f"{where}: not running, so nothing restarts; `galaxia server update {record['name']}` starts it")
            return True
        names = list(item.get("restarts") or [])
        job.step(f"{where}: restarting {words(names)} there")
        ran = self._script(transport, servers.START, [record["code"], record["home"], str(record.get("port") or
                                                                                          DEFAULT_PORT),
                                                      record["machine"], " ".join(f"--{n}" for n in names)],
                           servers.START_WAIT)
        address = servers.address_of((ran.out or b"").decode("utf-8", "replace"))
        if not ran.ok or address is None:
            item["failed"] = f"its restart there failed: {servers._said(ran)}"
            job.said(item["failed"])
            return False
        codes = servers._shipped_codes(self.source)
        said = self._backends(record, transport, codes)
        _keep(self.server, dict(record, commit=commit, updated=time.time(), address=address,
                                backends={n: a["code"] for n, a in (codes or {}).items() if a.get("code")}))
        job.said(f"its agents went on; {said}")
        return True

    def _backends(self, record: Dict[str, Any], transport: K.Transport, codes: Optional[Dict[str, Any]]) -> str:
        """Its apps' backends after an update's copy (servers.py's BACKENDS there) -> what was done, in words."""
        if codes is None:
            return "this checkout's apps couldn't be read: their backends there were left as they run"
        plan = {"update": True, "old": record.get("backends"), "apps": codes}
        ran = self._script(transport, servers.BACKENDS, [record["code"], record["home"], json.dumps(plan)],
                           servers.START_WAIT)
        got = _json_line(ran) if ran.ok else None
        if got is None or "failed" not in got:
            return f"its apps' backends weren't looked at: {servers._said(ran)}"
        done = [f"restarted {b}" for b in got.get("restarted") or []] + [f"stopped {b}" for b in
                                                                         got.get("stopped") or []]
        failed = [f"not {b}" for b in got.get("failed") or []]
        return "; ".join(done + failed) if done or failed else "no app backend needed restarting"

    def update(self, name: str, full: bool = False) -> Dict[str, Any]:
        """(UPDATING) One brought to this checkout's code from a terminal -- what changed restarted where it runs; a
        supervisor's change refused while it runs, unless `full`: stopped there and started again, every agent of it
        ending -- started there where it doesn't run -> its record."""
        record = self.find(name)
        if record.get("standby"):
            raise RemoteError(f"{name} is a server standby. Prepare a new standby to use a different Galaxia build.")
        job, name = self.job, record["name"]
        transport = K.transport_of(record.get("reach") or [])
        job.step(f"Asking whether it runs there ({record['home']} on {record['machine']})")
        ran = self._script(transport, servers.RUNNING, [record["home"]], run.PROBE_WAIT)
        if not ran.ok:
            raise RemoteError(f"{record['machine']} not reached: {servers._said(ran)}")
        running = run.first_line(ran) == "running"
        files = R.changed_since(self.source, str(record.get("commit"))) if record.get("commit") else None
        names, why = restarts_there(files, R.parts_at(self.source, "HEAD"))
        if running and files == []:
            job.said("it runs this checkout's code already: nothing to do")
            return record
        if not running and files == []:
            job.said("it doesn't run, its code is this checkout's: it starts")
            if not self.ensure():
                raise RemoteError("the server's services did not start (`galaxia server status` says which): the "
                                  "instance reaches the server through them")
            return self._start(record, transport)
        if running and why and not full:
            raise RemoteError(f"Galaxia's supervisor changed ({why}): updating the instance {name} ends every agent of "
                              f"it there -- `galaxia server update {name} --full` does it")
        job.said(("it runs: " + ("a full restart, every agent of it ends" if why else f"{words(names)} restart"))
                 if running else "it doesn't run: it starts")
        if running and why:
            job.step("Stopping it there: every agent of it ends")
            stopped, said = self._stop(transport, record)
            if not stopped:
                raise RemoteError(f"it was {said}")
            running = False
        self._code(record, transport)
        if running:
            item = {"name": name, "running": True, "restarts": names}
            if not self.restart(item):
                raise RemoteError(str(item.get("failed")))
            return self.find(name)
        if not self.ensure():
            raise RemoteError("the server's services did not start (`galaxia server status` says which): the instance "
                              "reaches the server through them")
        record = dict(record, commit=servers.commit_of(self.source), updated=time.time())
        _keep(self.server, record)
        return self._start(record, transport)


def lines(status: List[Dict[str, Any]]) -> List[str]:
    """`Remote.status()` for a terminal: one line an instance, its link and scope the next."""
    out = []
    for s in status:
        link = ("up" if s.get("link_state") == "reachable" else
                "down (the server's machines service doesn't run)" if s.get("link_state") is None else
                f"down ({s.get('link_state')}{': ' + str(s['why']) if s.get('why') else ''})")
        label = "standby" if s.get("standby") else "instance"
        port = f"  port {s['port']}" if s.get("port") else ""
        if not port and label == "instance":
            port = "  (not started)"
        out.append(f"  {label + ':':<15}{s['name']} on {s['machine']}  {s['home']}{port}")
        out.append(f"                 its link {s['link']}: {link}; holds {scope_said(s.get('scope'))}"
                   + (f"; at {str(s['commit'])[:8]}" if s.get("commit") else "")
                   + ("" if s.get("listed") else "; NOT in machines.json")
                   + ("" if s.get("copied") else "; NOT in copies.json"))
    return out


__all__ = ["Remote", "RemoteError", "Listing", "Said", "FILE", "CODE_MARK", "NOT_THERE", "kept", "lines", "mark",
           "list_copy", "unlist_copy", "scope_of", "scope_said", "as_said_there", "restarts_there", "files_between"]
