"""The link's far end, on a machine (DESIGN.md, "Step 23", 5): over its standard input and output, the pipe to the
home's near end; the machine's supervisor started if none runs; each channel the near end opens connected to what it
names here -- the supervisor's socket, a port on 127.0.0.1, a Unix socket. Standard library alone (with channels.py):
it runs where Lighthouse is not installed, three ways --

    from the bundle the machines service sends (lighthouse/core/machines/loader.py writes it into the machine's home and
    calls `serve`), the home's owner token given for a supervisor it starts;
    lighthouse attach --link [--home DIR]            where Lighthouse is installed;
    python3 attach.py --home DIR [--owner-token-file F]   as a script, its checkout's (or bundle's) root put on sys.path
                                                  by itself, as the supervisor's is.

Its first message is its hello, {"hello": {version, home, pid, protocol, started, token, python, machine}}: the
supervisor's pid and protocol, whether it was started now, and its owner's token (read from its run/supervisor.token --
the one the near end says hello with there, acting as a home's client: lighthouse/core/machines). Then channels
(channels.py) until the pipe is gone, when it ends: its connections close, and what runs in the supervisor runs on.

A LIGHTHOUSE INSTANCE OF THE NEAR END'S SERVER (DESIGN.md, step 45, R1). Where the near end says so (`instance`: the
server's machines service, for a machine its machines.json lists as an instance -- through the loader), the folder is
that instance's home there: no supervisor is started (the instance runs its own, by its own owner's token), and no way
back is opened. It reads the home's data.json (`data_folder`: core/home.py's `data`, the same rule) and listens, in that
data folder, on the server's three sockets (SERVER_SOCKETS: run/upstream/db.sock, run/upstream/log.sock and
run/router.sock, each placed by core/home.py's `socket_path` rule -- `socket_path` here, its copy), 0600 in folders
0700: each connection a channel this end opens back to the server ({"server": "db" | "log" | "router"}), which the near
end connects to the server's own socket of that name -- refused, its connection closed, where it can't. Its hello says
{..., "token": null, "instance": {"data": <the data folder>, "sockets": {name: path}}}. The sockets are removed as the
link ends, and made again by the next link's far end: meanwhile a connection to one is refused (the instance's clients
say the server is not answering, as when it is down). Code on the instance finds them where core/home.py says
(`upstream_db_socket`, `upstream_log_socket`, `router_socket`); its own services (step 45's R3: the copies) serve
run/db.sock and run/log.sock there.

    serve(home, token, rfd, wfd, leftover, version, instance)
                                  the far end, until the pipe is gone -> why it ended
    supervisor(home, token)       the machine's supervisor, started if none runs -> ({pid, socket, ...}, started now)
    running(home)                 the pid of the home's supervisor, if one runs (it holds run/supervisor.lock)
    data_folder(home)             (R1) an instance's data folder, as its data.json names it; ValueError: none
    socket_path(folder, name)     (R1) core/home.py's rule, a socket's path in `folder`'s run/ or the temporary folder
    main(argv)                    `lighthouse attach --link [--instance]`, or the script
"""

import argparse
import fcntl
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import time

if not __package__:              # run as a script: <root>/lighthouse/core/link/this file
    _ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
    if _ROOT not in sys.path:
        sys.path.insert(0, _ROOT)
from lighthouse.core.link import channels  # noqa: E402 - the frames and the loop (standard library only)
from lighthouse.core.link import link as near  # noqa: E402 - its Listener, for the way back (standard library only)
from lighthouse.core.link.return_route import RETURN_ROUTE as RETURN_ROUTE  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
SUPERVISOR = os.path.join(ROOT, "lighthouse", "core", "supervisor", "supervisor.py")
DEFAULT_HOME = "~/.lighthouse-node"
START_WAIT = 20.0               # how long a supervisor started here has to listen
RUN, LOGS = "run", "logs"
BACK = "back.sock"              # (step 27.3) the way back's socket, in RUN
#: (step 45, R1) on a link to a Lighthouse instance: each of the server's sockets this end listens on in the instance's
#: data folder -- its name over the link (the channel's `to`: {"server": name}), its file in the folder's run/ (as
#: core/home.py names them: UPSTREAM_DB_SOCKET, UPSTREAM_LOG_SOCKET, ROUTER_SOCKET)
SERVER_SOCKETS = (("db", "upstream/db.sock"), ("log", "upstream/log.sock"), ("router", "router.sock"))
DATA_FILE, ROLE_FILE, SERVER_ROLE = "data.json", "role.json", "server"      # (core/home.py's)
SOCKET_MAX = 104                # sun_path's size on macOS (Linux: 108), its NUL among them (core/home.py's)


def say(text):
    print(f"{time.strftime('%Y-%m-%d %H:%M:%S')} attach {os.getpid()}: {text}", file=sys.stderr, flush=True)


def running(home):
    """The pid of `home`'s supervisor, if one runs (it holds run/supervisor.lock; its pid file names it); else None."""
    try:
        fd = os.open(os.path.join(home, RUN, "supervisor.lock"), os.O_RDONLY)
    except OSError:
        return None
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_SH | fcntl.LOCK_NB)
        except BlockingIOError:
            pass
        else:
            fcntl.flock(fd, fcntl.LOCK_UN)
            return None
    finally:
        os.close(fd)
    info = _pid_file(home)
    return int(info["pid"]) if info.get("pid") else -1


def _pid_file(home):
    try:
        with open(os.path.join(home, RUN, "supervisor.pid"), encoding="utf-8") as fh:
            said = json.load(fh)
        return said if isinstance(said, dict) else {}
    except (OSError, ValueError):
        return {}


def supervisor(home, token=None, wait=START_WAIT, *, connect_only=False):
    """`home`'s supervisor: the one that runs, else one started now -- detached (a session of its own: the pipe's end
    is not its), its owner's token `token` where given, its log logs/supervisor.log -> (its pid file's {pid, socket,
    protocol, ...}, whether it was started now). RuntimeError where it does not start."""
    pid = running(home)
    if pid is not None and pid > 0 and os.path.exists(_pid_file(home).get("socket") or ""):
        return _pid_file(home), False
    if connect_only:
        raise RuntimeError(f"waiting for the data supervisor at {home}")
    run = os.path.join(home, RUN)
    os.makedirs(run, mode=0o700, exist_ok=True)
    os.makedirs(os.path.join(home, LOGS), exist_ok=True)
    token_file = None
    if token:
        token_file = os.path.join(run, f"owner.token.{os.getpid()}")
        fd = os.open(token_file, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as fh:
            fh.write(token)
    try:
        with open(os.path.join(home, LOGS, "supervisor.log"), "ab") as log:
            proc = subprocess.Popen([sys.executable, "-I", "-S", SUPERVISOR, "--home", home]
                                    + (["--owner-token-file", token_file] if token_file else []),
                                    stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT, cwd=home,
                                    start_new_session=True, close_fds=True)
        end = time.time() + wait
        while time.time() < end:
            if proc.poll() is not None:
                if proc.returncode == 3 and running(home):
                    return _pid_file(home), False        # another started meanwhile: that one serves
                raise RuntimeError(f"the supervisor ended ({proc.returncode}) before it listened; see "
                                   f"{os.path.join(home, LOGS, 'supervisor.log')}")
            info = _pid_file(home)
            if running(home) == proc.pid and info.get("pid") == proc.pid and os.path.exists(info.get("socket") or ""):
                return info, True
            time.sleep(0.02)
        raise RuntimeError(f"the supervisor did not listen in {wait:g} s")
    finally:
        if token_file:
            try:
                os.unlink(token_file)
            except OSError:
                pass


def _owner_token(home):
    try:
        with open(os.path.join(home, RUN, "supervisor.token"), encoding="utf-8") as fh:
            return fh.read().strip()
    except OSError:
        return None


class FarEnd:
    """What `serve` runs: the supervisor kept, the channels connected."""

    def __init__(self, home, token=None, *, connect_only=False):
        self.home, self.token, self.connect_only = home, token, connect_only

    def supervisor_socket(self):
        """The supervisor's socket -- one started again if it has ended meanwhile, with the owner's token it had."""
        info, started = supervisor(self.home, self.token, connect_only=self.connect_only)
        if self.connect_only and _owner_token(self.home) != self.token:
            # This link authenticated with the previous supervisor. Open a
            # new link so the near end gets the current supervisor's token.
            raise RuntimeError("the data supervisor changed")
        if started:
            say(f"started the supervisor again (pid {info.get('pid')})")
        return info.get("socket") or ""

    def opener(self, to):
        return channels.connect(to, supervisor=self.supervisor_socket)


def serve(home, token=None, rfd=0, wfd=1, leftover=b"", version=None, ping=channels.PING, dead=channels.DEAD,
          instance=False, server=None, route=None, stage=False, connect_only=False, return_link=False):
    """The far end (module doc), until the pipe is gone -> why it ended. `instance` (R1): the home is a Lighthouse
    instance of the near end's server's (module doc, A LIGHTHOUSE INSTANCE)."""
    home = os.path.abspath(os.path.expanduser(home))
    if instance:
        return _instance(home, rfd, wfd, leftover, version, ping, dead, server, route, stage)
    if not connect_only:
        os.makedirs(home, mode=0o700, exist_ok=True)
    info, started = supervisor(home, token, connect_only=connect_only)
    owner = _owner_token(home)
    far = FarEnd(home, owner or token, connect_only=connect_only)
    hello = {"version": version, "home": home, "pid": info.get("pid"), "protocol": info.get("protocol"),
             "started": started, "token": owner, "python": list(sys.version_info[:3]),
             "machine": os.uname().nodename}
    data = channels.frame({"hello": hello})
    while data:
        data = data[os.write(wfd, data):]
    say(f"serving the link for {home}: its supervisor pid {info.get('pid')}" + (" (started now)" if started else ""))
    mux = channels.Mux(rfd, wfd, opener=far.opener, leftover=leftover, ping=ping, dead=dead, first=2, name="attach")
    if return_link:
        return _serve_return(home, mux)
    back = _back(home, mux)
    try:
        mux.run()
    finally:
        if back is not None:
            back.close()
    say(f"the link ended: {mux.why}")
    return mux.why


def _refused(error):
    """What a connection of the way back is told where the near end did not take its channel: back.py's stream."""
    return (channels.frame({"err": True}, f"the machine at the link's other end refused: {error}\n".encode())
            + channels.frame({"exit": 255}))


def _back(home, mux):
    """(step 27.3) The way back: run/back.sock (0600), each connection a channel this end opens ("back"), which the
    near end runs a command for on its own machine only while it is lent to this machine's home (back.py) -> its
    listener; None where it could not listen (said)."""
    path = os.path.join(home, RUN, BACK)
    try:
        os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
        return near.Listener(path, lambda sock: mux.channel(sock, "back", refusal=_refused), name="back")
    except OSError as exc:
        say(f"no way back ({path}): {exc}")
        return None


# -- (step 45, R1) a Lighthouse instance of the near end's server


def socket_path(folder, name):
    """`name` (a socket's file name, "upstream/db.sock" one in a folder) in `folder`'s run/, or -- where that path is
    too long for a socket -- a file in the temporary folder named by a hash of the folder's real path, its "/" a "-":
    core/home.py's `socket_path`, the same rule (this file can't import it: it runs where Lighthouse is not installed;
    tests/test_remote_link.py holds the two the same)."""
    sock, real = os.path.join(folder, RUN, name), os.path.realpath(folder)
    if len(os.fsencode(os.path.join(real, RUN, name))) >= SOCKET_MAX:
        key = hashlib.sha256(os.fsencode(real)).hexdigest()[:16]
        stem = (name[:-5] if name.endswith(".sock") else name).replace("/", "-")
        return os.path.join(tempfile.gettempdir(), "lighthouse-%s-%s.sock" % (key, stem))
    if len(os.fsencode(sock)) >= SOCKET_MAX:
        return os.path.join(real, RUN, name)
    return sock


def data_folder(home):
    """The folder the instance at `home` keeps its data in: its data.json's "folder" -- absolute, relative to the home,
    or ~ its user's -- as core/home.py's `data` reads it. ValueError, said with its path: no data.json, or one that
    names no folder."""
    path = os.path.join(home, DATA_FILE)
    try:
        with open(path, encoding="utf-8") as fh:
            folder = json.load(fh).get("folder")
    except FileNotFoundError:
        raise ValueError(f"{path} is not there: a Lighthouse instance's home names its data folder in it") from None
    except (OSError, ValueError, AttributeError) as exc:
        raise ValueError(f"{path} can't be read ({exc}): it should say where the instance's data is") from None
    if not isinstance(folder, str) or not folder.strip():
        raise ValueError(f"{path} names no folder: it should say where the instance's data is")
    return os.path.abspath(os.path.join(home, os.path.expanduser(folder.strip())))


def _standby(data):
    try:
        with open(os.path.join(data, ROLE_FILE), encoding="utf-8") as fh:
            return json.load(fh).get("standby") is True
    except (OSError, ValueError, AttributeError):
        return False


def _server_sockets(data, mux, sockets):
    """The server's sockets listened on in the data folder `data` (module doc), each connection a channel back over
    `mux` -> their listeners. OSError: one could not listen (those made closed again)."""
    made = []
    try:
        for name, file in sockets:
            path = socket_path(data, file)
            folder = os.path.dirname(path)
            if os.path.realpath(folder) != os.path.realpath(tempfile.gettempdir()):
                os.makedirs(folder, mode=0o700, exist_ok=True)
                os.chmod(folder, 0o700)
            made.append(near.Listener(path, lambda sock, kind=name: mux.channel(sock, {"server": kind}),
                                      name=f"server-{name}"))
    except OSError:
        for listener in made:
            listener.close()
        raise
    return made


def _serve_return(home, mux):
    """Carry the replacement's sockets to the former server over this client's link."""
    with open(os.path.join(home, RETURN_ROUTE), encoding="utf-8") as marker:
        config = json.load(marker)
    with open(os.path.join(home, ROLE_FILE), encoding="utf-8") as marker:
        role = json.load(marker)
    if role.get("role") == SERVER_ROLE:
        with open(os.path.join(home, "server-move.json"), encoding="utf-8") as marker:
            fence = json.load(marker)
        if (fence.get("phase"), fence.get("move")) != ("fenced", config["move"]):
            raise ValueError("the previous server is not fenced for the return")
    elif (role.get("role"), role.get("server"), role.get("copy")) != (
            "copy", config["destination"], config["copy"]):
        raise ValueError("the previous server is not the copy prepared for the return")
    paths = tuple((name, f"upstream/move-{name}.sock") for name in ("db", "log", "router", "control"))
    listeners = _server_sockets(home, mux, paths)
    try:
        mux.run()
    finally:
        for listener in listeners:
            listener.close()
    return mux.why


def _route_file(data, name, value):
    fd, temporary = tempfile.mkstemp(prefix=".server-route-", dir=data)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as file:
            json.dump(value, file)
            file.flush()
            os.fsync(file.fileno())
        os.replace(temporary, os.path.join(data, name))
        directory = os.open(data, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


AUTHORITY_SOCKETS = tuple((name, "upstream/move-" + name + ".sock")
                          for name in ("db", "log", "router", "control"))


def _saved_route(data, route, stage):
    move = route["move"]
    if not isinstance(move, str) or not move or not all(c in "0123456789abcdefghijklmnopqrstuvwxyz-" for c in move):
        raise ValueError("invalid server move ID")
    name = f"server-route-{move}.json"
    if stage:
        _route_file(data, name, route)
    else:
        with open(os.path.join(data, name), encoding="utf-8") as file:
            if json.load(file) != route:
                raise ValueError("the replica did not acknowledge this route")


def _instance_listeners(data, mux, sockets, server, route, stage):
    """Save a route without disturbing the old listeners, or install a previously saved route."""
    os.makedirs(data, mode=0o700, exist_ok=True)
    with open(os.path.join(data, "server-route.lock"), "a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        try:
            with open(os.path.join(data, ROLE_FILE), encoding="utf-8") as file:
                role = json.load(file)
        except FileNotFoundError:
            role = {}
        if role.get("role") == SERVER_ROLE:
            if not route or not route.get("authority") or route["source"] != data or route["destination"] != server:
                raise ValueError(f"{data} is a server's own folder (its role.json): an instance on another machine "
                                 "keeps its data in a folder of its own")
            if not stage:
                with open(os.path.join(data, "server-move.json"), encoding="utf-8") as file:
                    fence = json.load(file)
                if (fence["phase"], fence["move"]) != ("fenced", route["move"]):
                    raise ValueError("the old authority must be fenced before reconnecting")
            _saved_route(data, route, stage)
            return [] if stage else _server_sockets(data, mux, sockets)
        if route is None:
            if role.get("server_move"):
                raise ValueError("this replica already uses a different server")
            return _server_sockets(data, mux, sockets)

        move = route["move"]
        if (role.get("role"), role.get("copy")) != ("copy", route["copy"]) or role.get("standby"):
            raise ValueError("the destination reached a different replica")
        if server != route["destination"]:
            raise ValueError("the route belongs to a different replacement")
        if stage:
            if role["server"] != route["source"]:
                raise ValueError("the replica belongs to a different source")
            _saved_route(data, route, stage=True)
            return []

        _saved_route(data, route, stage=False)
        if (role["server"], role.get("server_move")) != (server, move):
            if role["server"] != route["source"]:
                raise ValueError("the replica already uses a different server")
            _route_file(data, ROLE_FILE, dict(role, server=server, server_move=move))
        return _server_sockets(data, mux, sockets)


def _instance(home, rfd, wfd, leftover, version, ping, dead, server=None, route=None, stage=False):
    """The far end on a link to a Lighthouse instance (module doc), until the pipe is gone -> why it ended."""
    if not os.path.isdir(home):
        raise ValueError(f"no Lighthouse instance at {home}: its folder is not there")
    data = data_folder(home)
    pid = running(home)
    mux = channels.Mux(rfd, wfd, opener=None, leftover=leftover, ping=ping, dead=dead, first=2, name="attach")
    sockets = AUTHORITY_SOCKETS if route and route.get("authority") else SERVER_SOCKETS
    sockets += (("handoff", "upstream/server-handoff.sock"),)
    if _standby(data):
        sockets += (("move-probe", "upstream/server-move-probe.sock"),)
    listeners = _instance_listeners(data, mux, sockets, server, route, stage)
    try:
        hello = {"version": version, "home": home, "pid": pid if pid and pid > 0 else None, "protocol": None,
                 "started": False, "token": None, "python": list(sys.version_info[:3]),
                 "machine": os.uname().nodename,
                 "instance": {"data": data, "sockets": {name: listener.path for (name, _), listener
                                                        in zip(sockets, listeners)}}}
        out = channels.frame({"hello": hello})
        while out:
            out = out[os.write(wfd, out):]
        if stage:
            return "route saved"
        say(f"serving the server's database, log and router for the Lighthouse instance at {home}, in {data}")
        mux.run()
    finally:
        for listener in listeners:
            listener.close()
    say(f"the link ended: {mux.why}; the server's sockets in {data} removed")
    return mux.why


def main(argv=None):
    ap = argparse.ArgumentParser(prog="lighthouse attach --link",
                                 description="The far end of a link to this machine, on standard input and output: "
                                             "its supervisor started if none runs, each channel connected here.")
    ap.add_argument("--link", action="store_true", help="(what `lighthouse attach` is given for this)")
    ap.add_argument("--home", default=DEFAULT_HOME, help=f"this machine's Lighthouse folder (default {DEFAULT_HOME})")
    ap.add_argument("--owner-token-file", help="the owner's token, for a supervisor started here")
    ap.add_argument("--instance", action="store_true",
                    help="(step 45) the folder is a Lighthouse instance of the other end's server: its database, log and "
                         "router sockets served in its data folder, no supervisor started")
    args = ap.parse_args(argv)
    token = None
    if args.owner_token_file:
        with open(args.owner_token_file, encoding="utf-8") as fh:
            token = fh.read().strip() or None
    try:
        serve(args.home, token, instance=args.instance)
    except (OSError, RuntimeError, ValueError) as exc:
        say(str(exc))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
