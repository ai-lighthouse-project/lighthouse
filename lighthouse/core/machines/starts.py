"""The starts the user asks for on Settings -> Lighthouses (DESIGN.md, "Step 34"; the machines service's `starting` and
`start`), each only on the user's click, after a confirmation saying the machine, the folder and the exact command
(`starting`, which runs nothing) -- never from a look (found.py) or a page's load:

    server   a new Lighthouse server: on this machine, a home at `folder` started from this checkout (`lighthouse --home
             FOLDER start --port PORT`); on another, step 27's serve (servers.py), its home `folder`
    found    a server found stopped at `path` (here, or on a machine, by its supervisor there once): its own
             agents/bin/lighthouse --home PATH start --port PORT
    client   this machine a client of a server found running at `path` on `machine`, in `folder`: `lighthouse client
             connect SERVER --home PATH --folder FOLDER REACH...`

    server_here / found_server / client_here   each start planned -> {what, machine, folder, port, argv, command};
                               ValueError: why it can't be started (said)
    port_free(port)            whether `port` is free here (127.0.0.1)
    held(folder)               what Lighthouse a folder holds already (a home, a client, a node), in words; None: none
    run_here(argv, home, wait) a start here, as a job runs it -> (exit code, its last lines)
    FOUND                      the script a found server is started by there (servers.py's transport)

A server starts in the user's login shell's environment (servers.py's LOGIN_ENV, as step 27's start does there); a
client in the machines service's own; each with none of this home's own LIGHTHOUSE_* variables -- a new Lighthouse under no
other's supervisor -- but the clients' folder's (LIGHTHOUSE_CLIENTS).
"""

import os
import posixpath
import re
import shlex
import socket
import subprocess
import sys
import tempfile
import time
from typing import Any, Callable, Dict, List, Optional

from . import client as clients
from . import store
from .servers import LOGIN_ENV, MOVE_PROGRESS_ENV, MOVE_PROGRESS_PREFIX

WAIT = 300.0                    # seconds a start has (a client's connect, a home's first start)
#: what a found home starts itself with: its own lighthouse, beside its agents (servers.py's join reads it too)
OWN_LIGHTHOUSE = os.path.join("agents", "bin", "lighthouse")


def port_free(port: int, host: str = "127.0.0.1") -> bool:
    """Whether nothing answers on `port` here: a server just stopped leaves it bindable again (its closed connections
    waiting out their time are no listener), so the port is asked, not bound."""
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.settimeout(1.0)
    try:
        s.connect((host, port))
        return False
    except OSError:
        return True
    finally:
        s.close()


held = clients.held       # (what a folder holds already: client.py's, which `lighthouse client connect --folder` asks too)


def said(argv: List[str]) -> str:
    return " ".join(shlex.quote(a) for a in argv)


def _lighthouse_here() -> List[str]:
    """This checkout's lighthouse, as the machines service runs it, in the user's login shell's environment."""
    return [sys.executable, "-c", LOGIN_ENV, sys.executable, "-P", "-m", "lighthouse.cli"]


#: a found server started there ($1 its home, $2 the port): its own lighthouse, in the user's login shell's environment
FOUND = ("h=$(eval echo \"$1\")\n"
         "cd \"$h\" || exit 4\n"
         "LIGHTHOUSE_HOME=\"$h\" python3 -c " + shlex.quote(LOGIN_ENV) +
         " \"$h/agents/bin/lighthouse\" --home \"$h\" start --port \"$2\" --no-open </dev/null 2>&1 | tail -n 20\n")


def move_step(text: str) -> None:
    prefix = MOVE_PROGRESS_PREFIX if os.environ.get(MOVE_PROGRESS_ENV) == "1" else "  "
    print(prefix + " ".join(text.splitlines()), flush=True)


def run_here(argv: List[str], home: Optional[str], wait: float,
             on_step: Optional[Callable[[str], None]] = None) -> "tuple[int, str]":
    """`argv` run here as a start's job does: none of this home's LIGHTHOUSE_* variables (but LIGHTHOUSE_CLIENTS), its
    LIGHTHOUSE_HOME `home` where it starts one, in a session of its own; its output kept in a file, not a pipe (a
    supervisor it starts keeps none open) -> (exit code, its last lines). Move steps are forwarded while it runs."""
    env = {k: v for k, v in os.environ.items()
           if not (k.startswith(("LIGHTHOUSE_", "AG_")) and k != clients.ENV) and k != "PYTHONPATH"}
    if home:
        env["LIGHTHOUSE_HOME"] = home
    if on_step is not None:
        env[MOVE_PROGRESS_ENV] = "1"
    with tempfile.TemporaryFile() as out, subprocess.Popen(
        argv, env=env, stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.STDOUT,
        start_new_session=True, cwd=os.path.expanduser("~"),
    ) as proc:
        try:
            code = proc.wait(timeout=wait) if on_step is None else _follow_move(proc, out.fileno(), wait, on_step)
        except subprocess.TimeoutExpired:
            proc.kill()
            return -1, f"no end in {int(wait)} s"
        out.seek(0)
        tail = [line for line in out.read().decode("utf-8", "replace").strip().splitlines()
                if on_step is None or not line.startswith(MOVE_PROGRESS_PREFIX)][-20:]
    return code, "\n".join(tail)


def _follow_move(proc: subprocess.Popen, output: int, wait: float, on_step: Callable[[str], None]) -> int:
    # pread leaves the child’s output offset alone. The file also lets us finish
    # as soon as the child exits, even if a service it started still has it open.
    deadline = time.monotonic() + wait
    offset = 0
    pending = b""
    while True:
        remaining = max(0, deadline - time.monotonic())
        try:
            proc.wait(timeout=min(0.25, remaining))
        except subprocess.TimeoutExpired:
            pass
        end = os.fstat(output).st_size
        while offset < end:
            chunk = os.pread(output, min(65536, end - offset), offset)
            if not chunk:
                break
            offset += len(chunk)
            *lines, pending = (pending + chunk).split(b"\n")
            for raw in lines:
                line = raw.decode("utf-8", "replace")
                if line.startswith(MOVE_PROGRESS_PREFIX):
                    on_step(line[len(MOVE_PROGRESS_PREFIX):])
        if proc.returncode is not None:
            return proc.returncode
        if time.monotonic() >= deadline:
            raise subprocess.TimeoutExpired(proc.args, wait)


def _port(port: Any) -> int:
    try:
        got = int(port)
    except (TypeError, ValueError):
        raise ValueError(f"a port: a number from 1024 to 65535, not {port!r}") from None
    if not 1024 <= got <= 65535:
        raise ValueError(f"a port: a number from 1024 to 65535, not {got}")
    return got


def prepare_move(home: str, machine: str, folder: str) -> Dict[str, Any]:
    argv = ["server", "standby", "--home", home, "--on", machine, "--whole", "--", folder]
    return {"what": "prepare-move", "machine": machine, "folder": folder, "port": None,
            "argv": [*_lighthouse_here(), *argv], "command": said(["lighthouse", *argv])}


def switch_move(home: str, name: str, what: str = "switch-move") -> Dict[str, Any]:
    command = {"switch-move": "switch", "abort-move": "abort-switch", "stage-replicas": "stage-replicas",
               "prepare-client": "prepare-client"}[what]
    argv = ["server", command, "--home", home, "--", name]
    return {"what": what, "machine": store.LOCAL, "folder": home, "port": None,
            "argv": [*_lighthouse_here(), *argv], "command": said(["lighthouse", *argv])}


def server_here(folder: str, port: Any) -> Dict[str, Any]:
    real = os.path.abspath(os.path.expanduser((folder or "").strip()))
    if not (folder or "").strip():
        raise ValueError("the new server's folder: a full path here")
    what = held(real)
    if what:
        raise ValueError(f"{real} holds {what} already: name an empty folder, or a new one")
    p = _port(port)
    if not port_free(p):
        raise ValueError(f"port {p} is in use here: pick another")
    argv = [*_lighthouse_here(), "--home", real, "start", "--port", str(p), "--no-open"]
    return {"what": "server", "machine": store.LOCAL, "folder": real, "port": p, "argv": argv,
            "command": f"lighthouse --home {shlex.quote(real)} start --port {p} --no-open"}


def found_server(machine: str, path: str, port: Any) -> Dict[str, Any]:
    p = _port(port)
    if machine == store.LOCAL and not port_free(p):
        raise ValueError(f"port {p} is in use here: pick another")
    own = os.path.join(path, OWN_LIGHTHOUSE)
    argv = [sys.executable, "-c", LOGIN_ENV, own, "--home", path, "start", "--port", str(p), "--no-open"]
    return {"what": "found", "machine": machine, "folder": path, "port": p, "argv": argv,
            "command": said([own, "--home", path, "start", "--port", str(p), "--no-open"])}


CLIENT_THERE = r"""
export PATH="$HOME/.local/bin:$HOME/lighthouse/.venv/bin:/opt/homebrew/bin:/usr/local/bin:$PATH"
if ! command -v lighthouse >/dev/null 2>&1; then
    echo "Install Lighthouse on this machine before managing a full client there." >&2
    exit 127
fi
exec lighthouse "$@"
"""


def client_groups(client: Dict[str, Any]) -> List[str]:
    groups = client.get("groups")
    if (not isinstance(groups, list) or not groups
            or any(not isinstance(group, str) or not re.fullmatch(r"[A-Za-z0-9._-]+", group) for group in groups)):
        raise ValueError("select at least one group to share")
    return sorted(set(groups))


def scoped_client(machine: str, folder: str, server: str, source: str, name: str,
                  groups: List[str]) -> Dict[str, Any]:
    store.check(name, ["python3"])
    if not folder.startswith(("/", "~/")) or posixpath.normpath(folder) != folder:
        raise ValueError("choose a new client folder as an absolute path or under ~/")
    argv = ["server", "add", "--home", source, "--folder", server, "--on", machine,
            "--name", name, "--groups=" + ",".join(groups), "--", folder]
    return {"what": "client-copy", "machine": machine, "folder": folder, "port": None,
            "argv": [*_lighthouse_here(), *argv], "command": said(["lighthouse", *argv])}


def client_connect(machine: str, server: str, reach: List[str], home: str,
                   folder: str, named: str, server_id: str) -> Dict[str, Any]:
    store.check(server, reach)
    store.check(named, reach)
    if not home.startswith("/") or not folder.startswith(("/", "~/")) or folder.rstrip("/") in ("", "~"):
        raise ValueError("use absolute paths, or ~/ for the client folder")
    argv = ["client", "connect", server, "--as", named, "--home", home, "--folder", folder,
            "--server-id", server_id, "--", *reach]
    return {"what": "client-connect", "machine": machine, "folder": folder, "port": None,
            "argv": argv, "command": said(["lighthouse", *argv])}


# Run on the active server using the checkout that owns its data services.
# A retry can start an instance already created for this exact data directory.
DIRECT_CLIENT = r"""set -eu
export PATH="$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:$PATH"
cd "$1"
shift
exec .venv/bin/python -P -c '
import os, subprocess, sys
from lighthouse.cli import server, supervised
from lighthouse.core import home
from lighthouse.core.db import write_gate
from lighthouse.core.db import changes
from lighthouse.core.machines import probe, remote
from lighthouse.core.router.server import interface
from lighthouse.utils import rpc

def address_of(folder):
    address = probe._server(folder)["address"]
    return address if address and supervised.serves(address.rstrip("/") + "/", folder) else None

standby, data, move, folder, *groups = sys.argv[1:]
folder = os.path.abspath(os.path.expanduser(folder))
if (os.path.realpath(home.data(standby)) != data or not home.is_server(data)
        or write_gate.read_state(data) != ("open", move)):
    raise SystemExit("The selected data server is no longer active. Search again in Settings.")
with server._switch_lock(data):
    if write_gate.read_state(data) != ("open", move) or not server.runs(data):
        raise SystemExit("The active data server is unavailable or moving.")
    if os.path.realpath(folder) != folder or folder in (standby, data):
        raise SystemExit("Choose a separate client folder without symbolic links.")
    if groups:
        name = os.path.basename(folder).lstrip(".")
        scope = {"groups": groups}
        record = remote.kept(data).get(name)
        if record:
            listed = changes.copies(data).get(record["copy"], {})
            if record["home"] != folder or listed.get("scope") != scope:
                raise SystemExit("Choose a new client folder with a unique name.")
            address = address_of(folder)
            if not address:
                raise SystemExit("The existing scoped client is stopped. Start it from the data server.")
        else:
            address = server.remote(data).add(folder, "local", scope, name=name)["address"]
    else:
        if os.path.exists(os.path.join(folder, home.DATA_FILE)):
            if home.data(folder) != data:
                raise SystemExit("The client folder belongs to another Lighthouse.")
        else:
            server.add(folder, data, start=False)
        address = address_of(folder)
        if not address:
            env = {k: v for k, v in os.environ.items() if not k.startswith(("LIGHTHOUSE_", "AG_"))}
            argv = [sys.executable, "-P", "-m", "lighthouse.cli", "--home", folder, "start",
                    "--port", str(server._free_port()), "--no-open"]
            if subprocess.run(argv, stdin=subprocess.DEVNULL, env=env).returncode:
                raise SystemExit("The full client did not start.")
            address = address_of(folder)
            if not address:
                raise SystemExit("The full client has no running interface.")
    with rpc.Client(home.router_socket(data), interface=interface()) as router:
        peers = router.call("instances")["instances"]
        if not any(peer["home"] == folder and peer["connected"] for peer in peers):
            raise SystemExit("The full client has not joined the data server yet. Retry the upgrade.")
    print(f"Full client running at {address}")
' "$@" </dev/null
"""


def client_direct(machine: str, folder: str, data: str, target: Dict[str, Any],
                  groups: Optional[List[str]] = None) -> Dict[str, Any]:
    if (not folder.startswith(("/", "~/")) or folder.rstrip("/") in ("", "~")
            or posixpath.normpath(folder) != folder):
        raise ValueError("choose a new client folder as an absolute path or under ~/")
    if not all(isinstance(target.get(key), str) and target[key].startswith("/") for key in ("code", "home")):
        raise ValueError("the active data server has no recorded installation")
    argv = [target["code"], target["home"], data, target["copy"], folder, *(groups or [])]
    what = "client-copy-direct" if groups else "client-direct"
    scope = "groups " + ", ".join(groups) if groups else "all groups"
    return {"what": what, "machine": machine, "folder": folder, "port": None, "argv": argv,
            "command": f"Start a full client in {folder} using the data server at {data} with {scope}"}


def client_action(what: str, machine: str, folder: str, server: str) -> Dict[str, Any]:
    store.check(server, ["python3"])
    if not folder.startswith("/"):
        raise ValueError("the client's exact folder is required")
    action = {"client-upgrade": "enable-window", "client-disconnect": "stop"}[what]
    argv = ["client", action, server, "--folder", folder]
    return {"what": what, "machine": machine, "folder": folder, "port": None,
            "argv": argv, "command": said(["lighthouse", *argv])}


def client_here(server: str, reach: List[str], home: str, folder: str) -> Dict[str, Any]:
    if not (folder or "").strip():
        raise ValueError("the client's folder: a full path here")
    real = os.path.abspath(os.path.expanduser(folder.strip()))
    what = held(real)
    if what and not (clients.mark(real) or {}).get("server") == server:
        raise ValueError(f"{real} holds {what} already: name an empty folder, or a new one")
    # (its own environment: a client's processes need nothing of the login shell's, and its folder's root is kept)
    argv = [sys.executable, "-P", "-m", "lighthouse.cli", "client", "connect", server, "--home", home, "--folder", real,
            *reach]
    shown = ["lighthouse", "client", "connect", server, "--home", home, "--folder", real, *reach]
    return {"what": "client", "machine": store.LOCAL, "folder": real, "port": None, "argv": argv,
            "command": said(shown)}
