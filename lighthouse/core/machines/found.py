"""Lighthouse instances found on the machines a home reaches (1.7, DESIGN.md "Step 34"; the machines service's
`instances`), and the home's mark on its own folder on each machine (node.json).

    home_id(home)                   this home's id: its id.json's, made once (a server found elsewhere is known by it)
    folders_here(home)              the folders looked through on this home's own machine: those said (store.folders),
                                    this home's, and its clients' folder (client.py's root)
    look_here(home, folders?)       this home's own machine's folders (or `folders`) looked through, here (probe.py)
    look_there(sup, name, folders)  machine `name`'s, by a program its supervisor (`sup`, a supervisor client) runs
                                    once there (python3 there) -> a Found; one that can't be said why
    followed(looks, own)            (the user's) the home folders found clients name for their servers, where no
                                    server found is theirs: each looked through too, on every machine (service.py)
    with_followed(look, more, ...)  a machine's look with the servers found at those folders added (`followed`)
    mark(sup, folder, mark)         node.json written in this home's own folder there (its link's), by a program its
                                    supervisor runs once: whose folder it is and whether this home uses the machine as
                                    a client -- the only thing written there; looking never writes

A Found: {machine, folders, host, user, found, said, error, followed?} (machines.json's). Looking only reads
(probe.py). A split home (step 42) is found as the server it is, at its home (this one's too: `this`), its data folder
-- its server's -- in its `data`, never an instance of its own."""

import json
import os
import secrets
import time
from typing import Any, Dict, List, Optional

from lighthouse.core import home as homes

from . import client as clients
from . import probe, remote, store

ID_FILE = probe.ID_FILE
NODE_MARK = probe.NODE_MARK
PATH = "/usr/local/bin:/usr/bin:/bin:/opt/homebrew/bin"
WAIT = 30.0                         # seconds a machine has to answer a look, or a mark
#: what writes node.json there ($1: {folder, mark}): its folder's own file, written whole (0600)
WRITE = ("import json, os, sys\n"
         "d = json.loads(sys.argv[1])\n"
         "p = os.path.join(d['folder'], 'node.json')\n"
         "t = p + '.%d.tmp' % os.getpid()\n"
         "fd = os.open(t, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)\n"
         "os.write(fd, json.dumps(d['mark']).encode())\n"
         "os.close(fd)\n"
         "os.replace(t, p)\n")


def home_id(home: str) -> str:
    return homes.home_id(home)          # (core's home.py: the agent layer knows an instance by it too, step 43)


def folders_here(home: str) -> List[str]:
    said = store.folders(home, store.LOCAL)
    return [*said, *[f for f in (home, clients.root()) if f not in said]]


def _found(machine: str, folders: List[str], **said: Any) -> Dict[str, Any]:
    return {"machine": machine, "folders": folders, "host": None, "user": None, "found": [], "said": [],
            "error": None, **said}


def _tagged(home: str, got: Dict[str, Any], here: bool) -> Dict[str, Any]:
    """A look's instances, this home's own marked: itself (`this`, a server found here at its folder) and its folders
    on machines (`mine`, a node whose mark names this home)."""
    me = home_id(home)
    real = os.path.realpath(home)
    for f in got.get("found", []):
        if here and f.get("kind") == "server" and os.path.realpath(str(f.get("path"))) == real:
            f["this"] = True
            if f.get("replica_of"):
                target = moved_server(f["data"], f["replica_of"])
                if target:
                    f["replica_machine"] = target["machine"]
        if f.get("kind") == "node" and ((f.get("mark") or {}).get("server") or {}).get("id") == me:
            f["mine"] = True
    return got


def moved_server(data: str, server: str) -> Optional[Dict[str, Any]]:
    """The recorded standby now serving this former source's replica, including its checkout."""
    from lighthouse.core.db import copy, write_gate

    role = copy.role(data) or {}
    copy_id = role.get("copy")
    if role.get("server") != server or not isinstance(copy_id, str) or not copy_id.startswith("former-"):
        return None
    move = copy_id.removeprefix("former-")
    if not move or write_gate.read_state(data) != ("fenced", move):
        return None
    return next((row for row in remote.kept(data).values()
                 if row.get("standby") and row.get("copy") == move and isinstance(row.get("machine"), str)), None)


def look_here(home: str, folders: Optional[List[str]] = None) -> Dict[str, Any]:
    folders = folders if folders is not None else folders_here(home)
    try:
        got = probe.look(folders)
    except Exception as exc:  # noqa: BLE001 - said, not raised: the page shows each machine's
        return _found(store.LOCAL, folders, error=f"couldn't look here: {exc}")
    return _tagged(home, _found(store.LOCAL, folders, **{k: got.get(k) for k in ("host", "user", "found", "said")}),
                   True)


def _once(sup: Any, argv: List[str], what: str, wait: float = WAIT) -> str:
    """`argv` run once by supervisor `sup` -> what it printed; RuntimeError: why not."""
    name = f"{what}-{secrets.token_hex(4)}"
    sup.start({"name": name, "argv": argv, "env": {"PATH": PATH}, "cwd": "/", "output": "ring", "restart": "never"})
    try:
        code = sup.wait(name, wait)
        out = sup.output(name, 0)[0].decode("utf-8", "replace")
        if code is None:
            raise RuntimeError(f"no answer in {int(wait)} s")
        if code == 127:
            raise RuntimeError("no python3 there")
        if code != 0:
            raise RuntimeError((out.strip().splitlines() or [f"exit {code}"])[-1])
        return out
    finally:
        try:
            sup.stop(name)
        except Exception:  # noqa: BLE001 - (ended already)
            pass
        try:
            sup.collect(name)
        except Exception:  # noqa: BLE001
            pass


def _source() -> str:
    with open(probe.__file__, encoding="utf-8") as fh:
        return fh.read()


def look_there(home: str, sup: Any, name: str, folders: List[str], wait: float = WAIT) -> Dict[str, Any]:
    try:
        out = _once(sup, ["python3", "-I", "-c", _source(), json.dumps({"folders": folders})], "look", wait)
        got = json.loads(out.strip().splitlines()[-1])
    except (RuntimeError, ValueError, IndexError, OSError) as exc:
        return _found(name, folders, error=f"couldn't look at {name}: {exc}")
    except Exception as exc:  # noqa: BLE001 - the supervisor's errors (rpc), said
        return _found(name, folders, error=f"couldn't look at {name}: {exc}")
    return _tagged(home, _found(name, folders, **{k: got.get(k) for k in ("host", "user", "found", "said")}), False)


def node_mark(home: str, name: str, used: bool) -> Dict[str, Any]:
    """What node.json says of this home's folder on machine `name`: whose it is, and whether it is a client."""
    return {"server": {"id": home_id(home), "home": os.path.realpath(home)}, "as": name, "client": bool(used),
            "written": time.time()}


def mark(sup: Any, folder: str, said: Dict[str, Any], wait: float = WAIT) -> None:
    _once(sup, ["python3", "-I", "-c", WRITE, json.dumps({"folder": folder, "mark": said})], "mark", wait)


def _theirs(one: Dict[str, Any]) -> tuple:
    """A client's or node's server as it names it: (its id, its home folder there); (None, None) for anything else."""
    if one.get("kind") == "client":
        return one.get("server_id"), one.get("server_home")
    if one.get("kind") == "node":
        named = (one.get("mark") or {}).get("server") or {}
        return named.get("id"), named.get("home")
    return None, None


def followed(looks: List[Dict[str, Any]], own: Optional[str] = None) -> List[str]:
    """(step 34, the user's: the server a found client is connected to is never left unfound) The home folders the
    clients and nodes found name for their servers -- their join's, their node.json's -- where no server found is
    theirs (by its id, else at that folder) and that isn't this home (`own`, its id): each to be looked through too, on
    every machine (the server may be on any of them; which is told by its id, or its port, once found)."""
    ids = {o.get("id") for f in looks for o in f.get("found") or [] if o.get("kind") == "server" and o.get("id")}
    ids.add(own)
    paths = {o.get("path") for f in looks for o in f.get("found") or [] if o.get("kind") == "server"}
    out: List[str] = []
    for f in looks:
        for one in f.get("found") or []:
            sid, there = _theirs(one)
            if not isinstance(there, str) or not there or (sid and sid in ids) or there in paths:
                continue
            if there not in out:
                out.append(there)
    return out


def with_followed(look: Dict[str, Any], more: Optional[Dict[str, Any]], wanted: List[str]) -> Dict[str, Any]:
    """Machine `look`'s look with the servers its look of `wanted` (`more`) found added, each marked `followed` (found
    only by following a client's join), and the folders followed said (`followed`): a server alone -- nothing else a
    followed folder holds, nor what it couldn't read (a folder not there, on the machines it isn't on, is no news)."""
    if look.get("error") or not more or more.get("error"):
        return look
    have = {o.get("path") for o in look.get("found") or []}
    add = [{**o, "followed": True} for o in more.get("found") or [] if o.get("kind") == "server" and o.get("path")
           not in have]
    return {**look, "found": [*(look.get("found") or []), *add],
            "followed": [w for w in wanted if w not in (look.get("folders") or [])]}
