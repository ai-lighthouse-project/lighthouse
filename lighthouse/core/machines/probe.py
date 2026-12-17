"""The Lighthouse instances in a machine's Lighthouse folders, found by reading only (DESIGN.md, "Step 34"): run on that
machine -- as a program its supervisor runs once, over the link (`python3 -I -c <this file> <args>`), or here, imported
-- with the standard library alone, nothing of Lighthouse's installed there. It lists folders and reads small files in
them; it never starts, changes or writes anything (a process's life is asked with signal 0, which sends none).

    look(folders)   each folder said (`~` the user's home there, `*` any characters) looked through -> {host, user,
                    found: [an instance], said: [a folder it could not read, or found nothing in, and why]}

An instance found:
    {"kind": "server", "path", "id", "running", "address", "port", "data", "replica_of"?}
                                                                    a Lighthouse home (its lighthouse.db, or log.db; or,
                                                                    split, its data.json): `id` its id.json's, if it
                                                                    has one; `port` the one its address last said;
                                                                    `data` the folder its data.json names (step 42:
                                                                    its server's), None for a whole home
    {"kind": "client", "path", "server", "as", "started", "running", "page", "server_id", "server_home",
     "server_port"}
                                                                    a full client: a folder marked by client.json
    {"kind": "node", "path", "running", "mark"}                     a backend-only client's folder: a node folder
                                                                    (bundle/ or run/supervisor.sock); `mark` its
                                                                    node.json as its server wrote it, or None (one
                                                                    from before node.json: its server not known)
Each folder named may be one of these, or hold clients (a clients' folder: each of its folders marked by client.json),
and a home may hold nodes of its own (windows/<server>/node: its machine lent to a server, step 27.3) -- a client's own
(its supervisor for its server) is part of that client, no instance of its own. A split home's data folder (step 42:
its server's, marked by role.json) is part of its home too, no instance of its own: said where it is looked at, unless
the home whose data.json names it is found by the same look (its `data`, on its card). Its path and data.json's are
read as lighthouse/core/home.py's `data` reads them -- here with the standard library alone."""

import glob
import json
import os
import pwd
import socket
import sys

MARK = "client.json"
NODE_MARK = "node.json"
ID_FILE = "id.json"
DATA_FILE = "data.json"             # (step 42) a split home's: {"folder": its server's folder} (core/home.py's)
ROLE_FILE = "role.json"             # (step 42) a server's folder's: {"role": "server"}
DATA_SAID = "a Lighthouse home's data folder (its server's), no Lighthouse of its own"


def _json(path):
    try:
        with open(path, encoding="utf-8") as fh:
            got = json.load(fh)
        return got if isinstance(got, dict) else None
    except (OSError, ValueError):
        return None


def _pid_runs(pid):
    """Whether process `pid` runs (signal 0: nothing sent)."""
    if not isinstance(pid, int) or isinstance(pid, bool) or pid <= 0:
        return False
    try:
        os.kill(pid, 0)
    except PermissionError:
        return True
    except OSError:
        return False
    return True


def _alive(pid_file):
    """Whether the supervisor its pid file names runs (the file: {"pid": ...}, as the supervisor writes it)."""
    return _pid_runs((_json(pid_file) or {}).get("pid"))


def _home_dir():
    try:
        return pwd.getpwuid(os.getuid()).pw_dir
    except KeyError:
        return os.environ.get("HOME") or "/"


def _expand(folder, home):
    if folder == "~":
        return home
    if folder.startswith("~/"):
        return os.path.join(home, folder[2:])
    return folder


def _data(path):
    """Where home `path`'s data is, as its data.json says (core/home.py's `data`: absolute, or the home's relative) ->
    (that folder, or None for a whole home; why it can't be told, or '')."""
    if not os.path.exists(os.path.join(path, DATA_FILE)):
        return None, ""
    folder = (_json(os.path.join(path, DATA_FILE)) or {}).get("folder")
    if not isinstance(folder, str) or not folder.strip():
        return None, f"couldn't read its {DATA_FILE}: it names no folder its data is in"
    folder = os.path.abspath(os.path.join(path, os.path.expanduser(folder.strip())))
    if not os.path.isdir(folder):
        return folder, f"its data folder, {folder}, is not there"
    return folder, ""


def _server(path, data=None):
    address = _json(os.path.join(path, "run", "address.json")) or {}
    running = _pid_runs(address.get("pid"))
    url = address.get("url") if isinstance(address.get("url"), str) else None
    port = None
    if url and url.rsplit(":", 1)[-1].strip("/").isdigit():
        port = int(url.rsplit(":", 1)[-1].strip("/"))
    row = {"kind": "server", "path": path, "id": (_json(os.path.join(path, ID_FILE)) or {}).get("id"),
           "running": running, "address": url if running else None, "port": port, "data": data}
    if data:
        role = _json(os.path.join(data, ROLE_FILE)) or {}
        if role.get("role") == "copy" and isinstance(role.get("server"), str):
            row["replica_of"] = role["server"]
    return row


def _client(path, mark):
    server = mark.get("server") if isinstance(mark.get("server"), str) else None
    kept = (_json(os.path.join(path, "servers.json")) or {}).get("servers")      # (servers.py's: {"servers": {...}})
    joined = ((kept if isinstance(kept, dict) else {}).get(server or "") or {}) if server else {}
    running = _alive(os.path.join(path, "run", "supervisor.pid"))
    page = None
    if running and server:
        url = (_json(os.path.join(path, "windows", server, "run", "address.json")) or {}).get("url")
        page = url if isinstance(url, str) and url.startswith("http") else None
    return {"kind": "client", "path": path, "server": server, "as": mark.get("as"), "started": mark.get("started"),
            "running": running, "page": page,
            "server_id": joined.get("id") if isinstance(joined, dict) else None,
            "server_home": joined.get("home") if isinstance(joined, dict) else None,
            "server_port": joined.get("port") if isinstance(joined, dict) else None,
            "window": joined["lent"].get("window") if isinstance(joined, dict)
            and isinstance(joined.get("lent"), dict) else None,
            "client_folder": os.path.realpath(path)}


def _node(path):
    return {"kind": "node", "path": path, "running": _alive(os.path.join(path, "run", "supervisor.pid")),
            "mark": _json(os.path.join(path, NODE_MARK))}


def _is_home(path):
    return os.path.exists(os.path.join(path, "lighthouse.db")) or os.path.exists(os.path.join(path, "log.db")) \
        or os.path.exists(os.path.join(path, DATA_FILE))


def _is_data(path):
    """Whether `path` holds a split home's databases, as its server or a replica."""
    return (_json(os.path.join(path, ROLE_FILE)) or {}).get("role") in ("server", "copy")


def _is_node(path):
    return os.path.isdir(os.path.join(path, "bundle")) or os.path.exists(os.path.join(path, NODE_MARK)) \
        or os.path.exists(os.path.join(path, "run", "supervisor.sock"))


def _lent(path):
    """A home's own nodes: windows/<server>/node, each its machine lent to a server."""
    out = []
    for node in sorted(glob.glob(os.path.join(glob.escape(path), "windows", "*", "node"))):
        if os.path.isdir(node) and _is_node(node):
            out.append(_node(node))
    return out


def _one(path):
    """What folder `path` holds -> (instances, why none: '' where some)."""
    mark = _json(os.path.join(path, MARK))
    if mark is not None:
        return [_client(path, mark)], ""
    if _is_data(path):                                      # (before a home: its databases are in it)
        return [], DATA_SAID
    if _is_home(path):
        data, why = _data(path)
        return [_server(path, data)] + _lent(path), why
    if _is_node(path):
        return [_node(path)], ""
    found = []
    for name in sorted(os.listdir(path)):                   # (a clients' folder)
        child = os.path.join(path, name)
        mark = _json(os.path.join(child, MARK)) if os.path.isdir(child) else None
        if mark is not None:
            found.append(_client(child, mark))
    return found, "" if found else "no Lighthouse found here"


def look(folders):
    home = _home_dir()
    found, said, seen, client_paths = [], [], set(), set()
    for folder in folders:
        where = _expand(folder, home)
        paths = sorted(glob.glob(where)) if any(ch in where for ch in "*?[") else [where]
        if not paths:
            said.append({"folder": folder, "why": "not there"})
            continue
        for path in paths:
            real = os.path.realpath(path)
            if real in seen:
                continue
            seen.add(real)
            if not os.path.isdir(path):
                said.append({"folder": path, "why": "not there" if not os.path.exists(path) else "not a folder"})
                continue
            try:
                got, why = _one(path)
            except OSError as exc:
                said.append({"folder": path, "why": f"couldn't be read: {exc.strerror or exc}"})
                continue
            for row in got:
                if row["kind"] == "client":
                    key = row["client_folder"]
                    if key in client_paths:
                        continue
                    client_paths.add(key)
                found.append(row)
            if why:
                said.append({"folder": path, "why": why})
    # a data folder said only where no home found names it: one that is, is on its home's card
    named = {os.path.realpath(f["data"]) for f in found if f.get("kind") == "server" and f.get("data")}
    said = [s for s in said if not (s["why"] == DATA_SAID and os.path.realpath(s["folder"]) in named)]
    try:
        user = pwd.getpwuid(os.getuid()).pw_name
    except KeyError:
        user = None
    return {"host": socket.gethostname(), "user": user, "home": home, "found": found, "said": said}


if __name__ == "__main__":
    args = json.loads(sys.argv[1]) if len(sys.argv) > 1 else {}
    print(json.dumps(look([f for f in args.get("folders", []) if isinstance(f, str)])))
