"""The server's services at local endpoints on a client (DESIGN.md, "Step 32", 32.2a): a process on a client --
`endpoints-<server>`, run by the client's supervisor (lighthouse/core/machines/client.py), on unless the user said off
(`lighthouse client connect --no-endpoints`; the link trusted as the user's own machine is, 32.3c2) -- that serves, on
this machine, a Unix socket for each of its server's services it carries, and splices each connection to that
service's own socket on the server's machine, through the client's link. Standard library and lighthouse.core alone.

    python -m lighthouse.core.machines.endpoints FOLDER SERVER LINK

FOLDER the client's folder, SERVER its server's name, LINK the client's socket for it (run/machines/<server>/
supervisor.sock, or where core/home.py's machine_socket moves it: told, as the window is told its, since where it is
moved depends on the temporary folder the client's machines service runs with). What it carries (CARRIED): the context
service -- what an agent's relay calls -- and the agent API -- an agent's own `lighthouse actors`. Not the log service:
nothing on a client writes the log itself (the relay records through the context service, apps through the platform).
The platform's endpoint is the client's window, as before.

WHERE. Each at <node>/run/server/<name>.sock -- <node> the folder its server places things in on this client
(windows/<server>/node), so the server finds them from the client's entry -- 0600 in a 0700 folder; where that path is
too long for a socket, in a 0700 folder of its own in the temporary folder, named by a hash of <node>'s real path (as a
home's sockets are moved: core/home.py's socket_path). Said in <node>/run/server/endpoints.json: {name: its socket}.

WHAT A CONNECTION IS. Each accepted connection is spliced to the service's socket there -- as the join found it
(servers.json's `sockets` for SERVER: core/machines/servers.py's JOIN, the server's own Lighthouse placing them) -- by a
stream the client's link opens: the supervisor's `connect` to that path on the server's machine, through the client's
socket for its server (run/machines/<server>/supervisor.sock), with this process's own supervisor token (it runs as a
client of the client's supervisor that may connect, as the window does). Either side's end ends both: the link's end
(its pipe closed, its machine unreachable) ends every connection carried over it. A connection made while the link
is down is closed at once; the endpoint stays, and carries again once the link is back. Nothing listens on a network
port.
"""

import argparse
import json
import os
import signal
import socket
import sys
import tempfile
import threading
from typing import Any, Dict, List, Optional

if not __package__:              # run as a script
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
from lighthouse.core import home as homes  # noqa: E402
from lighthouse.core.clients import supervisor as sv  # noqa: E402
from lighthouse.core.link.return_route import return_route as return_route  # noqa: E402

CARRIED = ("context", "agents")
SERVER_DIR = os.path.join(homes.RUN, homes.SERVER_RUN)
SAID = homes.ENDPOINTS_SAID
CHUNK = 64 * 1024
TOKEN_ENV = "LIGHTHOUSE_SUPERVISOR_TOKEN"
DATA_JOB = "server-move-endpoints"
DATA_ROUTE = "server-route.json"


def say(text: str) -> None:
    print(f"endpoints: {text}", flush=True)


def endpoint_path(node: str, name: str) -> str:
    """Service `name`'s socket on this client (module doc's WHERE): core/home.py's `carried_socket`, which an agent's
    relay and its `lighthouse actors` on this client find it by."""
    return homes.carried_socket(node, name)


def said(node: str) -> Dict[str, str]:
    """Where a client's endpoints are, as it said it -- {} where it serves none."""
    try:
        with open(os.path.join(node, SERVER_DIR, SAID), encoding="utf-8") as fh:
            got = json.load(fh)
    except (OSError, ValueError):
        return {}
    return {str(k): str(v) for k, v in got.items()} if isinstance(got, dict) else {}


def _pump(src: socket.socket, dst: socket.socket) -> None:
    try:
        while True:
            data = src.recv(CHUNK)
            if not data:
                break
            dst.sendall(data)
    except OSError:
        pass
    for s in (dst, src):
        try:
            s.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass


class Endpoint:
    """One service's socket here, its connections spliced to `there` through the link at `link` (module doc)."""

    def __init__(self, name: str, here: str, there: str, link: str, token: str):
        self.name, self.here, self.there, self.link, self.token = name, here, there, link, token
        self.live: List[socket.socket] = []
        self.lock = threading.Lock()
        self.stopped = threading.Event()
        os.makedirs(os.path.dirname(here), mode=0o700, exist_ok=True)
        if os.path.realpath(os.path.dirname(here)) != os.path.realpath(tempfile.gettempdir()):
            os.chmod(os.path.dirname(here), 0o700)
        try:
            os.unlink(here)
        except FileNotFoundError:
            pass
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        old = os.umask(0o177)
        try:
            self.sock.bind(here)
        finally:
            os.umask(old)
        os.chmod(here, 0o600)
        self.inode = os.stat(here).st_ino
        self.sock.listen(16)
        self.sock.settimeout(0.5)
        threading.Thread(target=self._accept, name=f"endpoint-{name}", daemon=True).start()

    def _accept(self) -> None:
        while not self.stopped.is_set():
            try:
                conn, _ = self.sock.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            threading.Thread(target=self._carry, args=(conn,), name=f"endpoint-{self.name}-carry",
                             daemon=True).start()

    def _carry(self, conn: socket.socket) -> None:
        try:
            up = sv.raw(self.link, self.token, "connect", {"path": self.there}, may_connect=True)
        except Exception as exc:  # noqa: BLE001 - the link down, or refused: this connection closed, the endpoint kept
            say(f"{self.name}: not carried ({type(exc).__name__}: {exc})")
            conn.close()
            return
        with self.lock:
            if self.stopped.is_set():
                conn.close()
                up.close()
                return
            self.live += [conn, up]
        back = threading.Thread(target=_pump, args=(up, conn), daemon=True)
        back.start()
        _pump(conn, up)
        back.join()
        with self.lock:
            for s in (conn, up):
                if s in self.live:
                    self.live.remove(s)
        conn.close()
        up.close()

    def close(self) -> None:
        self.stopped.set()
        try:
            self.sock.close()
        except OSError:
            pass
        try:
            if os.lstat(self.here).st_ino == self.inode:
                os.unlink(self.here)
        except OSError:
            pass
        with self.lock:
            live, self.live = list(self.live), []
        for s in live:
            try:
                s.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass


def serve(folder: str, server: str, token: str, carried: Optional[Dict[str, str]] = None,
          link: Optional[str] = None) -> List[Endpoint]:
    """Each service carried (`carried`: {name: its socket there}; by default the join's, CARRIED of them) served at its
    endpoint here, and where said (module doc)."""
    node = os.path.join(folder, "windows", server, "node")
    if carried is None:
        from lighthouse.core.machines import servers
        record = servers.Kept(folder).read().get(server) or {}
        sockets = record.get("sockets") or {}
        carried = {n: str(sockets[n]) for n in CARRIED if sockets.get(n)}
        if not carried:
            raise RuntimeError(f"no sockets of {server}'s services are known here: join it again "
                               f"(lighthouse client connect {server})")
    link = link or homes.machine_socket(folder, server)
    os.makedirs(os.path.join(node, SERVER_DIR), mode=0o700, exist_ok=True)     # (its sockets there, or said there)
    made = [Endpoint(name, endpoint_path(node, name), there, link, token) for name, there in carried.items()]
    path = os.path.join(node, SERVER_DIR, SAID)
    with open(path + ".new", "w", encoding="utf-8") as fh:
        json.dump({e.name: e.here for e in made}, fh)
    os.replace(path + ".new", path)
    return made


def data_socket_paths(home: str) -> Dict[str, str]:
    """An outgoing link's endpoints, staged away from the current server's listeners."""
    return {name: homes.socket_path(homes.data(home), f"upstream/move-{name}.sock")
            for name in ("db", "log", "router", "control")}


def activate_data(home: str, staged: Optional[Dict[str, str]] = None) -> None:
    """Use the prepared link at the copy and router socket addresses.

    Call after the former router is stopped. Only install absent links, so a
    retry finishes a partial switch without replacing any live service.
    """
    from lighthouse.core.directory_sync import sync_directory

    staged = data_socket_paths(home) if staged is None else staged
    active = {"db": homes.upstream_db_socket(home), "log": homes.upstream_log_socket(home),
              "router": homes.router_socket(home)}
    for name, path in active.items():
        if os.path.lexists(path) and not (os.path.islink(path) and os.readlink(path) == staged[name]):
            raise FileExistsError(f"cannot replace the existing {name} listener at {path}")
    for name, path in active.items():
        if not os.path.islink(path):
            os.symlink(staged[name], path)
        sync_directory(os.path.dirname(path))


def release_copy_router(data: str, staged: Optional[Dict[str, str]] = None) -> None:
    """Free the path where a former replica's newly promoted router must bind."""
    from lighthouse.core.directory_sync import sync_directory

    router = homes.router_socket(data)
    targets = data_socket_paths(data) if staged is None else staged
    if os.path.islink(router) and os.readlink(router) == targets["router"]:
        os.unlink(router)
        sync_directory(os.path.dirname(router))


def release_outgoing_data(data: str, staged: Optional[Dict[str, str]] = None) -> None:
    """Free copy paths after its data service has stopped."""
    from lighthouse.core.directory_sync import sync_directory

    staged = data_socket_paths(data) if staged is None else staged
    release_copy_router(data, staged)
    for key, path in (("db", homes.upstream_db_socket(data)), ("log", homes.upstream_log_socket(data))):
        if os.path.islink(path) and os.readlink(path) == staged[key]:
            os.unlink(path)
            sync_directory(os.path.dirname(path))


def _check_data_route(home: str, machine: Any, sockets: Any) -> None:
    if (not isinstance(machine, str) or not machine or not isinstance(sockets, dict)
            or sockets.keys() != data_socket_paths(home).keys()
            or any(not isinstance(path, str) or not os.path.isabs(path) for path in sockets.values())):
        raise ValueError("a data route needs a machine and four absolute socket paths")


def save_return_route(home: str, value: Dict[str, Any]) -> None:
    from lighthouse.core.link.attach import RETURN_ROUTE, _route_file

    _route_file(home, RETURN_ROUTE, value)


def data_route(home: str) -> Optional[Dict[str, Any]]:
    path = os.path.join(home, DATA_ROUTE)
    try:
        with open(path, encoding="utf-8") as file:
            route = json.load(file)
    except FileNotFoundError:
        return None
    if not isinstance(route, dict):
        raise ValueError(f"invalid server route in {path}")
    _check_data_route(home, route.get("machine"), route.get("sockets"))
    return route


def save_data_route(home: str, machine: str, sockets: Dict[str, str]) -> None:
    """Save the old server's outgoing link before switching its addresses."""
    from lighthouse.core.directory_sync import sync_directory

    _check_data_route(home, machine, sockets)
    current = data_route(home)
    route = {"machine": machine, "sockets": sockets}
    if current == route:
        return
    if current is not None:
        raise ValueError("a different server route is already staged")
    fd, temp = tempfile.mkstemp(prefix=f".{DATA_ROUTE}.", dir=home)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as file:
            json.dump(route, file)
            file.flush()
            os.fsync(file.fileno())
        os.replace(temp, os.path.join(home, DATA_ROUTE))
        sync_directory(home)
    finally:
        if os.path.exists(temp):
            os.unlink(temp)


def clear_data_route(home: str) -> None:
    """Retire the previous move's route after its outgoing endpoints stop."""
    from lighthouse.core.directory_sync import sync_directory

    os.unlink(os.path.join(home, DATA_ROUTE))
    sync_directory(home)


def serve_data(home: str, remote: Dict[str, str], link: str, token: str) -> List[Endpoint]:
    """Carry the future server's sockets through an already configured, outgoing machine link."""
    local = data_socket_paths(home)
    if remote.keys() != local.keys() or any(not os.path.isabs(path) for path in remote.values()):
        raise ValueError("the future server must name absolute database, log, router and control sockets")
    if set(local.values()) & set(remote.values()):
        raise ValueError("a forwarded socket may not point to itself")
    made: List[Endpoint] = []
    try:
        for name, here in local.items():
            made.append(Endpoint(name, here, remote[name], link, token))
    except BaseException:
        for endpoint in made:
            endpoint.close()
        raise
    return made


def data_job(home: str, link: str, remote: Dict[str, str]) -> Dict[str, Any]:
    """The data endpoints run under the local supervisor with its machine-connect permission."""
    checkout = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
    return {
        "name": DATA_JOB,
        "argv": [sys.executable, "-P", "-m", "lighthouse.core.machines.endpoints", "--data",
                 home, link, json.dumps(remote)],
        "cwd": home,
        "env": {"PYTHONPATH": checkout},
        "output": "log",
        "log": os.path.join(homes.logs(home), "server-move-endpoints.log"),
        "restart": "always", "client": True, "connect": True,
    }


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m lighthouse.core.machines.endpoints")
    parser.add_argument("--data", action="store_true", help="stage the future server's data endpoints")
    parser.add_argument("folder")
    parser.add_argument("server_or_link")
    parser.add_argument("link_or_sockets", nargs="?")
    args = parser.parse_args(argv)
    folder = os.path.abspath(args.folder)
    token = os.environ.get(TOKEN_ENV, "")
    if not token:
        print(f"endpoints: no {TOKEN_ENV}: run it as a client of the local supervisor", file=sys.stderr)
        return 2
    if args.data:
        remote = json.loads(args.link_or_sockets or "{}")
        if not isinstance(remote, dict) or any(not isinstance(path, str) for path in remote.values()):
            parser.error("the server sockets must be a JSON object mapping names to paths")
        made = serve_data(folder, remote, args.server_or_link, token)
    else:
        made = serve(folder, args.server_or_link, token, link=args.link_or_sockets)
    say(", ".join(f"{e.name} at {e.here} -> {e.there}" for e in made))
    done = threading.Event()
    signal.signal(signal.SIGTERM, lambda *_: done.set())
    signal.signal(signal.SIGINT, lambda *_: done.set())
    done.wait()
    for e in made:
        e.close()
    if not args.data:
        try:                                # (none served now: none said)
            os.remove(os.path.join(folder, "windows", args.server_or_link, "node", SERVER_DIR, SAID))
        except OSError:
            pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
