"""The supervisor's Python client (its protocol: galaxia/core/supervisor/supervisor.py's module doc), and how a home's
supervisor is found and started. Standard library only, and nothing else of Lighthouse: another machine has it in its
bundle (galaxia/core/machines/bundle.py), beside the supervisor, for what runs there (the executor app) -- so the home's
paths it needs are computed here as the supervisor computes them (`socket_path`: core's home.py's rule, the
supervisor's socket's), or taken from GALAXIA_SUPERVISOR where a supervised process is told it.

    socket_path(home)          the supervisor's socket: run/supervisor.sock, or a temporary file where that is too long
    running(home)              the pid of the home's supervisor, if one runs (it holds run/supervisor.lock)
    start(home, ...)           one started for the home, detached (a session of its own), its log in logs/; waited for
                               until it listens
    connect(home, token=None)  a Client of it: as the owner (its token file), or as the process this one is
                               (GALAXIA_SUPERVISOR_TOKEN, given to a process the supervisor started with "client": true)
    supervised()               the supervisor this process was started by, from its environment: (socket, token), or
                               None
    Client                     one connection, its requests answered side by side (a thread reads the answers); a
                               request refused raises Refused, the connection lost Gone. Its `acting`: the owner's
                               connection as the client of that name (hello's `as`; `may_connect`, its `connect`)
    Client.stream(name), Client.connect(port=|path=)
                               a connection of its own, as this one's client, turned into a raw stream: a process's
                               stdin and stdout (its output "stream"), or a port or a Unix socket on the supervisor's
                               machine -> a blocking socket, read from where the answer ends
    raw(supervisor, token, op, args, ...)
                               the same from the supervisor's socket's path and a token
    use(client) / current()    the client this process holds its processes through (the agent service's), or None:
                               what starts an agent, a hook server or the context server asks it
    OWN                        the variables a supervised process is told its supervisor by: never passed on to what
                               it starts (an agent's harness, a hook server) -- the token is that process's own
    refused(path)              under tests, a supervisor's socket in one of the user's own Lighthouse folders refused
                               (core's home.py's UNDER TESTS, its `refused_socket`: computed here, the bundle has no
                               home.py), wherever a Client dials one -- its home's, or GALAXIA_SUPERVISOR's
"""

import fcntl
import hashlib
import itertools
import json
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple


SUPERVISOR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),      # galaxia/core/
                          "supervisor", "supervisor.py")
START_WAIT = 20.0               # how long a supervisor started here has to listen
CALL_WAIT = 30.0                # how long a request waits for its answer (an `output` that waits: that, and this more)
LOG = "supervisor.log"          # in the home's logs/
OWN = ("GALAXIA_SUPERVISOR", "GALAXIA_SUPERVISOR_TOKEN", "GALAXIA_SUPERVISOR_PID")

RUN, SOCKET, TOKEN, PID, LOCK = "run", "supervisor.sock", "supervisor.token", "supervisor.pid", "supervisor.lock"
SOCKET_MAX = 104                # sun_path's size on macOS (Linux: 108), its NUL among them

_current: Optional["Client"] = None


def socket_path(home: str) -> str:
    """The home's supervisor's socket: run/supervisor.sock, or -- where that path is too long for a socket -- a file in
    the temporary folder named by a hash of the home's real path (the supervisor's own `socket_path`, and core's
    home.py's rule)."""
    sock, real = os.path.join(home, RUN, SOCKET), os.path.realpath(home)
    if len(os.fsencode(os.path.join(real, RUN, SOCKET))) >= SOCKET_MAX:
        key = hashlib.sha256(os.fsencode(real)).hexdigest()[:16]
        return os.path.join(tempfile.gettempdir(), f"galaxia-{key}-supervisor.sock")
    if len(os.fsencode(sock)) >= SOCKET_MAX:
        return os.path.join(real, RUN, SOCKET)
    return sock


TESTING_ENV, DEFAULT_HOME_ENV = "GX_TESTING", "GX_TESTING_DEFAULT_HOME"      # (core's home.py's)
OWN_FOLDERS = (".galaxia", ".galaxia-server", ".galaxia-clients",                 # (core's home.py's: their names
               ".lighthouse", ".lighthouse-server", ".lighthouse-clients")        # before the rename, and now)


class UsersHome(RuntimeError):
    """A supervisor's socket refused under tests: in one of the user's own Lighthouse folders (`refused`)."""


def refused(path: str) -> str:
    """`path` -- or, under tests (GX_TESTING=1, no GX_TESTING_DEFAULT_HOME=1), UsersHome where it is in one of the
    user's own Lighthouse folders (under $HOME or the account's own home), said with its path."""
    if not path or os.environ.get(TESTING_ENV) != "1" or os.environ.get(DEFAULT_HOME_ENV) == "1":
        return path
    tops = {os.path.expanduser("~")}
    try:
        import pwd
        tops.add(pwd.getpwuid(os.getuid()).pw_dir)
    except (ImportError, KeyError, AttributeError):
        pass
    real = os.path.realpath(os.path.dirname(path))
    for top in tops:
        for name in OWN_FOLDERS:
            own = os.path.realpath(os.path.join(top, name))
            if real == own or real.startswith(own + os.sep):
                raise UsersHome(f"{path} is a supervisor's socket in the user's own Lighthouse folder, and this runs under "
                                f"tests ({TESTING_ENV}=1): refused -- give the test a home of its own, or set "
                                f"{DEFAULT_HOME_ENV}=1 where a test means the user's own")
    return path


def _run(home: str, make: bool = False) -> str:
    path = os.path.join(home, RUN)
    if make:
        os.makedirs(path, mode=0o700, exist_ok=True)
    return path


def use(client: Optional["Client"]) -> None:
    global _current
    _current = client


def current() -> Optional["Client"]:
    client = _current
    return client if client is not None and client.lost is None else None


def without_own(env: Dict[str, str]) -> Dict[str, str]:
    """`env` less what tells a process its supervisor (OWN): what a supervised process passes on to what it starts."""
    return {k: v for k, v in env.items() if k not in OWN}


class Refused(Exception):
    """The supervisor refused a request: what it said."""


class Gone(Refused):
    """The connection to the supervisor ended (it ended, or was never there)."""


def running(home: str) -> Optional[int]:
    """The pid of the home's supervisor, if one runs: one holds its lock (its pid file says which); else None."""
    lock = os.path.join(_run(home), LOCK)
    try:
        fd = os.open(lock, os.O_RDONLY)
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
    try:
        with open(os.path.join(_run(home), PID), encoding="utf-8") as fh:
            return int(json.load(fh)["pid"])
    except (OSError, ValueError, KeyError, TypeError):
        return -1                                    # held, its pid not written yet


def start(home: str, watch_stdin: bool = False, env: Optional[Dict[str, str]] = None,
          log: Optional[str] = None, owner_token_file: Optional[str] = None) -> subprocess.Popen:
    """The home's supervisor started, detached -- a session of its own, its output in `log` (<home>/logs/
    supervisor.log) -- and waited for until it listens. With `watch_stdin` its standard input is a pipe of the
    returned process's: it ends once that closes (the starter gone: a test's); with `owner_token_file`, its owner's
    token that file's. RuntimeError where it does not start."""
    home = os.path.abspath(home)
    log = log or os.path.join(home, "logs", LOG)
    os.makedirs(os.path.dirname(log), exist_ok=True)
    _run(home, make=True)
    with open(log, "ab") as out:
        proc = subprocess.Popen([sys.executable, "-I", "-S", SUPERVISOR, "--home", home]
                                + (["--watch-stdin"] if watch_stdin else [])
                                + (["--owner-token-file", owner_token_file] if owner_token_file else []),
                                stdin=subprocess.PIPE if watch_stdin else subprocess.DEVNULL, stdout=out,
                                stderr=subprocess.STDOUT, cwd=home, env=env if env is not None else dict(os.environ),
                                start_new_session=True, close_fds=True)
    end = time.time() + START_WAIT
    while time.time() < end:
        if proc.poll() is not None:
            if proc.returncode == 3 and running(home):
                return proc                          # another started meanwhile: that one serves
            raise RuntimeError(f"the supervisor ended ({proc.returncode}) before it listened; see {log}")
        if running(home) == proc.pid and os.path.exists(socket_path(home)):
            return proc
        time.sleep(0.02)
    raise RuntimeError(f"the supervisor did not listen in {START_WAIT:g} s; see {log}")


def supervised(env: Optional[Dict[str, str]] = None) -> Optional[Tuple[str, str]]:
    env = os.environ if env is None else env
    sock, token = env.get("GALAXIA_SUPERVISOR"), env.get("GALAXIA_SUPERVISOR_TOKEN")
    return (refused(sock), token) if sock and token else None


def connect(home: str, token: Optional[str] = None) -> "Client":
    """A client of the home's supervisor, as the owner: `token`, else its token file's. Gone where none runs."""
    if token is None:
        try:
            with open(os.path.join(_run(home), TOKEN), encoding="utf-8") as fh:
                token = fh.read().strip()
        except OSError as exc:
            raise Gone(f"no supervisor runs for {home} ({exc})") from None
    return Client(socket_path(home), token)


def _hello_args(token: str, acting: Optional[str], may_connect: bool) -> Dict[str, Any]:
    return {"token": token, **({"as": acting, "connect": may_connect} if acting is not None else {})}


def _dial(path: str, connect_wait: float) -> socket.socket:
    refused(path)                                   # (under tests, never the user's own: `refused`)
    end = time.time() + connect_wait
    while True:
        sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        try:
            sock.connect(path)
            return sock
        except OSError as exc:
            sock.close()
            if time.time() >= end:
                raise Gone(f"no supervisor at {path}: {exc}") from None
            time.sleep(0.05)


def raw(supervisor: str, token: str, op: str, args: Optional[Dict[str, Any]] = None, acting: Optional[str] = None,
        may_connect: bool = False, wait: float = CALL_WAIT, connect_wait: float = 2.0) -> socket.socket:
    """A connection of its own to the supervisor whose socket is at `supervisor`, said hello to (as `acting`, where
    the owner's `token` acts as another client), then `op` (`stream` or `connect`) with `args`: once answered, a raw
    stream -> the socket, blocking, nothing of it read past the answer. Refused: what the supervisor said; Gone: no
    supervisor, or no answer in `wait` s."""
    sock = _dial(supervisor, connect_wait)
    try:
        sock.settimeout(wait)
        for rid, message in ((1, dict(_hello_args(token, acting, may_connect), id=1, op="hello")),
                             (2, dict(args or {}, id=2, op=op))):
            sock.sendall(json.dumps(message, separators=(",", ":")).encode() + b"\n")
            line = bytearray()
            while not line.endswith(b"\n"):          # (a byte at a time: what comes after the answer is the stream's)
                got = sock.recv(1)
                if not got:
                    raise Gone(f"the supervisor closed the connection before it answered {message['op']}")
                line += got
            answer = json.loads(bytes(line))
            if "error" in answer:
                raise Refused(answer["error"])
        sock.settimeout(None)
        return sock
    except socket.timeout:
        sock.close()
        raise Gone(f"no answer to {op} in {wait:g} s") from None
    except BaseException:
        sock.close()
        raise


class Client:
    """One connection to a supervisor, said hello to. Thread-safe: each request waits for its own answer."""

    def __init__(self, path: str, token: str, on_lost: Optional[Callable[[str], None]] = None,
                 connect_wait: float = 2.0, acting: Optional[str] = None, may_connect: bool = False):
        self.path, self.on_lost = path, on_lost
        self._token, self.acting, self.may_connect = token, acting, may_connect
        self._ids = itertools.count(1)
        self._lock = threading.Lock()                # what waits, and the socket's writes
        self._waiting: Dict[int, list] = {}          # id -> [event, answer, bytes]
        self._lost: Optional[str] = None
        self._sock = _dial(path, connect_wait)
        self._reader = threading.Thread(target=self._read, name="supervisor-client", daemon=True)
        self._reader.start()
        self.hello = self.call("hello", **_hello_args(token, acting, may_connect))

    # -- requests

    def call(self, op: str, data: bytes = b"", fds: Sequence[int] = (), _wait: float = CALL_WAIT,
             **args: Any) -> Dict[str, Any]:
        """`op` with `args` (and `data`, its bytes; `fds`, descriptors sent with it) -> its answer, with "_bytes"
        where it brought some, waited for up to `_wait` s. Refused: what the supervisor said; Gone: the connection
        lost, or no answer in time."""
        rid = next(self._ids)
        message = dict(args, id=rid, op=op)
        if data:
            message["bytes"] = len(data)
        line = json.dumps(message, separators=(",", ":")).encode() + b"\n" + bytes(data)
        slot = [threading.Event(), None, b""]
        with self._lock:
            if self._lost is not None:
                raise Gone(self._lost)
            self._waiting[rid] = slot
            try:
                if fds:
                    sent = socket.send_fds(self._sock, [line], list(fds))
                    line = line[sent:]
                if line:
                    self._sock.sendall(line)
            except OSError as exc:
                self._waiting.pop(rid, None)
                raise Gone(f"the supervisor's connection: {exc}") from None
        if not slot[0].wait(_wait):
            with self._lock:
                self._waiting.pop(rid, None)
            raise Gone(f"no answer to {op} in {_wait:g} s")
        answer = slot[1]
        if answer is None:
            raise Gone(self._lost or "the connection ended")
        if "error" in answer:
            raise Refused(answer["error"])
        if slot[2]:
            answer["_bytes"] = slot[2]
        return answer

    def _read(self) -> None:
        buf = bytearray()
        why = "the supervisor closed the connection"
        try:
            while True:
                at = buf.find(b"\n")
                while at < 0:
                    chunk = self._sock.recv(65536)
                    if not chunk:
                        raise EOFError
                    buf += chunk
                    at = buf.find(b"\n")
                answer = json.loads(bytes(buf[:at]))
                del buf[:at + 1]
                n = int(answer.get("bytes") or 0)
                while len(buf) < n:
                    chunk = self._sock.recv(max(65536, n - len(buf)))
                    if not chunk:
                        raise EOFError
                    buf += chunk
                data = bytes(buf[:n])
                del buf[:n]
                with self._lock:
                    slot = self._waiting.pop(answer.get("id"), None)
                if slot is not None:
                    slot[1], slot[2] = answer, data
                    slot[0].set()
        except (EOFError, OSError, ValueError) as exc:
            if not isinstance(exc, EOFError):
                why = f"the supervisor's connection: {exc}"
        with self._lock:
            self._lost = self._lost or why
            waiting, self._waiting = self._waiting, {}
        for slot in waiting.values():
            slot[0].set()
        if self.on_lost is not None:
            try:
                self.on_lost(self._lost)
            except Exception:  # noqa: BLE001 - a callback's own trouble
                pass

    @property
    def lost(self) -> Optional[str]:
        return self._lost

    def close(self) -> None:
        with self._lock:
            self._lost = self._lost or "closed"
        try:
            self._sock.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        self._sock.close()

    # -- the ops

    def start(self, spec: Dict[str, Any], fds: Sequence[int] = ()) -> Dict[str, Any]:
        return self.call("start", spec=spec, fds=fds)

    def list(self) -> List[Dict[str, Any]]:
        return self.call("list")["processes"]

    def output(self, name: str, after: int, wait: float = 0.0,
               most: Optional[int] = None) -> Tuple[bytes, int, int, bool, Optional[int]]:
        """(bytes, start, end, reset, code): what `name` printed after `after` (module doc's `output`)."""
        got = self.call("output", name=name, after=after, wait=wait, _wait=wait + CALL_WAIT,
                        **({"max": most} if most else {}))
        return got.get("_bytes", b""), got["start"], got["end"], got["reset"], got.get("code")

    def input(self, name: str, data: bytes) -> None:
        if data:
            self.call("input", data=data, name=name)

    def close_input(self, name: str) -> None:
        self.call("close_input", name=name)

    def resize(self, name: str, cols: int, rows: int) -> None:
        self.call("resize", name=name, cols=cols, rows=rows)

    def size(self, name: str) -> Tuple[int, int]:
        got = self.call("size", name=name)
        return got["cols"], got["rows"]

    def signal(self, name: str, sig: str, group: bool = True) -> None:
        self.call("signal", name=name, signal=sig, group=group)

    def label(self, name: str, labels: Dict[str, Any]) -> None:
        self.call("label", name=name, labels=labels)

    def stop(self, name: str, wait: Optional[float] = None) -> None:
        self.call("stop", name=name, **({"wait": wait} if wait is not None else {}))

    def wait(self, name: str, timeout: float) -> Optional[int]:
        """Its exit code once it has exited, waited for up to `timeout` s; None: not in time."""
        return self.call("wait", name=name, timeout=timeout, _wait=timeout + CALL_WAIT).get("code")

    def restart(self, name: str, spec: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        return self.call("restart", name=name, **({"spec": spec} if spec else {}))

    def collect(self, name: str) -> Optional[int]:
        return self.call("collect", name=name).get("code")

    def shutdown(self) -> None:
        self.call("shutdown")

    def whois(self, token: str) -> Dict[str, Any]:
        """{client, connect}: whose `token` is ("owner", a process's name, or None), and whether it may connect."""
        got = self.call("whois", token=token)
        return {"client": got.get("client"), "connect": bool(got.get("connect"))}

    def stream(self, name: str, wait: float = CALL_WAIT) -> socket.socket:
        """`name`'s stdin and stdout (its output "stream"), on a connection of their own (`raw`)."""
        return raw(self.path, self._token, "stream", {"name": name}, self.acting, self.may_connect, wait)

    def connect(self, port: Optional[int] = None, path: Optional[str] = None,
                wait: float = CALL_WAIT) -> socket.socket:
        """A stream to 127.0.0.1:`port`, or the Unix socket at `path`, on the supervisor's machine (`raw`)."""
        return raw(self.path, self._token, "connect", {"port": port} if port is not None else {"path": path},
                   self.acting, self.may_connect, wait)
