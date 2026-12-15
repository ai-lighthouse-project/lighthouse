"""A connected app (DESIGN.md, "Step 28"; the interface's README, "A connected app"): a process Lighthouse did not start
finds a Lighthouse, connects to it and runs -- the same `galaxia` object, the same handlers -- and, its connection lost,
connects again with its handlers kept.

    address(url)            where Lighthouse is: `url`, else GALAXIA_URL, else `url` in $GALAXIA_HOME/run/address.json
                            (GALAXIA_HOME set: that home's alone), else in ~/.galaxia/run/address.json; None: none.
                            Under tests (GX_TESTING=1, galaxia/core/home.py's UNDER TESTS), the user's own home --
                            ~/.galaxia, or a folder in it -- never read: UsersHome, said (GX_TESTING_DEFAULT_HOME=1: a
                            test that means it); the dialer then dials no more
    manifest_data(given)    the app's app.toml's data, as its hello carries it: `given` (a dict, an app.toml's path or
                            its folder), else GALAXIA_MANIFEST's, else ./app.toml
    manifest_folder(given)  the folder that app.toml is in (`given` a dict: the current one)
    panel_file(folder, data, path)  (C4b) the answer to `panel_file`: the file of its panel `path` names (`/` its
                            entry), under its panel's folder alone -- {status, headers, body}
    WebSocket(url)          a client of the standard library's (RFC 6455): `/apps/connect` on Lighthouse's address, no
                            Origin; `send(opcode, data)`, `message()` -> (opcode, data) or None at its end
    pipes(ws)               the socket as the protocol's reader and writer: a text message its line, a binary one the
                            bytes after it (the interface's README, "The wire") -- so the protocol's Connection runs over
                            it as over a pipe
    Dialer                  a Session's connections: the first (`dial`), and each again after one is lost, waiting
                            longer each time (AGAIN), its hello the same -- the instance it was given named, so it
                            finds it again -- until `close()`

While it is not connected its calls fail Gone ("not connected"), `galaxia.connected` says so, and its followers wait to
subscribe again. Standard library only."""

import base64
import hashlib
import json
import mimetypes
import os
import socket
import struct
import threading
from typing import Any, Callable, Dict, Optional, Tuple
from urllib.parse import urlsplit

from galaxia_interface.errors import GalaxiaError

PATH = "/apps/connect"
URL_ENV = "GALAXIA_URL"
HOME_ENV = "GALAXIA_HOME"
TESTING_ENV, DEFAULT_HOME_ENV = "GX_TESTING", "GX_TESTING_DEFAULT_HOME"    # (galaxia/core/home.py's: under tests)
MANIFEST_ENV = "GALAXIA_MANIFEST"
#: seconds before connecting again, its connection lost: the first, the most
AGAIN = (1.0, 30.0)
#: seconds a connection has to be made
CONNECT_WAIT = 10.0

TEXT, BINARY, CLOSE, PING, PONG, CONTINUATION = 0x1, 0x2, 0x8, 0x9, 0xA, 0x0
_GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"


class UsersHome(RuntimeError):
    """(under tests) The user's own home, refused (module doc's `address`)."""


def setting(env_name: str) -> Optional[str]:
    """A setting of the environment by its name (GALAXIA_<X>), else by its name since the rename to Lighthouse
    (LIGHTHOUSE_<X>); None, neither set. (Lighthouse starts an app with the GALAXIA_ names: the new ones are for an app
    run by hand.)"""
    return os.environ.get(env_name) or os.environ.get("LIGHTHOUSE_" + env_name[len("GALAXIA_"):]) or None


def home_folder() -> str:
    """Lighthouse's home on this machine: GALAXIA_HOME (LIGHTHOUSE_HOME), else ~/.galaxia where that is a folder of its
    own -- the user's from before the rename to Lighthouse -- else ~/.lighthouse (as Lighthouse's core takes it)."""
    named = setting(HOME_ENV)
    if named:
        return os.path.expanduser(named)
    old = os.path.join(os.path.expanduser("~"), ".galaxia")
    if os.path.isdir(old) and not os.path.islink(old):
        return old
    return os.path.join(os.path.expanduser("~"), ".lighthouse")


def _users_own(home: str) -> bool:
    """Whether `home` is the user's own Lighthouse home, ~/.galaxia -- under $HOME, or the account's own home -- or in it,
    under tests and not meant (galaxia/core/home.py's `refused`)."""
    if os.environ.get(TESTING_ENV) != "1" or os.environ.get(DEFAULT_HOME_ENV) == "1":
        return False
    tops = {os.path.expanduser("~")}
    try:
        import pwd
        tops.add(pwd.getpwuid(os.getuid()).pw_dir)
    except (ImportError, KeyError, AttributeError):
        pass
    real = os.path.realpath(home)
    return any(real == own or real.startswith(own + os.sep)
               for own in (os.path.realpath(os.path.join(top, name)) for top in tops
                           for name in (".galaxia", ".lighthouse")))


def address(url: Optional[str] = None) -> Optional[str]:
    """Where Lighthouse is (module doc): its http address; None, none found. GALAXIA_HOME set, that home's alone. Under
    tests, the user's own home refused (UsersHome)."""
    if url:
        return url.rstrip("/")
    if setting(URL_ENV):
        return str(setting(URL_ENV)).rstrip("/")
    home = home_folder()
    if _users_own(home):
        raise UsersHome(f"{home} is the user's own Lighthouse home, and this runs under tests ({TESTING_ENV}=1): not "
                        f"dialed -- give it a home of the test's own (GALAXIA_HOME, GALAXIA_URL), or set "
                        f"{DEFAULT_HOME_ENV}=1 where a test means the user's own")
    try:
        with open(os.path.join(home, "run", "address.json"), encoding="utf-8") as fh:
            said = json.load(fh)
    except (OSError, ValueError):
        return None
    if isinstance(said, dict) and isinstance(said.get("url"), str) and said["url"]:
        return said["url"].rstrip("/")
    return None


def manifest_data(given: Any = None) -> Dict[str, Any]:
    """The app's app.toml's data (module doc). GalaxiaError: none, or this Python can't read TOML (3.11 has tomllib:
    on an older one, give the data)."""
    if isinstance(given, dict):
        return dict(given)
    where = str(given or os.environ.get(MANIFEST_ENV) or os.getcwd())
    path = os.path.join(where, "app.toml") if os.path.isdir(where) else where
    try:
        import tomllib
    except ImportError:
        raise GalaxiaError(f"{path}: reading it needs Python 3.11 or later (tomllib): give connect() its manifest as a "
                           "dict", "invalid") from None
    try:
        with open(path, "rb") as fh:
            return tomllib.load(fh)
    except OSError as exc:
        raise GalaxiaError(f"no app.toml to say who this app is ({path}: {exc.strerror}): run it in its folder, or give "
                           f"connect() its manifest (or {MANIFEST_ENV})", "invalid") from None
    except tomllib.TOMLDecodeError as exc:
        raise GalaxiaError(f"{path}: {exc}", "invalid") from None


def manifest_folder(given: Any = None) -> str:
    """The folder the app.toml manifest_data reads is in: the current one where `given` is the data itself."""
    if isinstance(given, dict):
        return os.getcwd()
    where = str(given or os.environ.get(MANIFEST_ENV) or os.getcwd())
    return os.path.abspath(where if os.path.isdir(where) else (os.path.dirname(where) or "."))


#: the largest file of its panel sent (one message: the platform's socket takes no larger)
PANEL_FILE_MAX = 32 * 1024 * 1024


def panel_file(folder: str, data: Dict[str, Any], path: str) -> Dict[str, Any]:
    """(step 28, C4b) The answer to the platform's `panel_file`: the file `path` names (`/`: its [panel] entry) under
    its panel's folder -- the entry's, in `folder` -- {status, headers, body}. Nothing outside that folder: no `..`, no
    absolute path, no link out (each resolved first, then held to the folder); else, or none, 404."""
    def answer(status: int, body: bytes, kind: str = "text/plain; charset=utf-8") -> Dict[str, Any]:
        return {"status": status, "headers": {"Content-Type": kind}, "body": body}
    panel = data.get("panel")
    entry = panel.get("entry") if isinstance(panel, dict) else None
    if not isinstance(entry, str) or not entry:
        return answer(404, b"no panel")
    try:
        root = os.path.realpath(os.path.join(folder, os.path.dirname(entry)))
        rel = str(path or "").lstrip("/\\") or os.path.basename(entry)
        full = os.path.realpath(os.path.join(root, rel))
        inside = full == root or full.startswith(root.rstrip(os.sep) + os.sep)
        if not inside or not os.path.isfile(full):
            return answer(404, b"not found")
        if os.path.getsize(full) > PANEL_FILE_MAX:
            return answer(413, b"too large a file for a panel")
        with open(full, "rb") as fh:
            body = fh.read()
    except (OSError, ValueError):
        return answer(404, b"not found")
    kind = mimetypes.guess_type(full)[0] or "application/octet-stream"
    return answer(200, body, f"{kind}; charset=utf-8" if kind.startswith("text/") else kind)


class WebSocket:
    """A WebSocket client (module doc): one connection, frames sent masked as a client's are; what comes taken whole."""

    def __init__(self, url: str, timeout: float = CONNECT_WAIT):
        parts = urlsplit(url)
        if parts.scheme not in ("http", "https", "ws", "wss") or not parts.hostname:
            raise GalaxiaError(f"{url}: not an address of Lighthouse's (http://host:port)", "invalid")
        if parts.scheme in ("https", "wss"):
            raise GalaxiaError(f"{url}: Lighthouse's address is plain http", "invalid")
        host, port = parts.hostname, parts.port or 80
        self._sending = threading.Lock()
        self._sock = socket.create_connection((host, port), timeout=timeout)
        self._buf = b""
        self.closed = False
        key = base64.b64encode(os.urandom(16)).decode()
        named = f"[{host}]" if ":" in host else host
        request = (f"GET {PATH} HTTP/1.1\r\nHost: {named}:{port}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                   f"Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n")
        try:
            self._sock.sendall(request.encode("ascii"))
            head = self._until(b"\r\n\r\n")
        except OSError:
            self._sock.close()
            raise
        lines = head.decode("latin-1").split("\r\n")
        status = lines[0].split(" ", 2)
        headers = {k.strip().lower(): v.strip() for k, _, v in (ln.partition(":") for ln in lines[1:] if ln)}
        accept = base64.b64encode(hashlib.sha1((key + _GUID).encode()).digest()).decode()
        if len(status) < 2 or status[1] != "101" or headers.get("sec-websocket-accept") != accept:
            self._sock.close()
            raise GalaxiaError(f"{url}{PATH}: Lighthouse refused the connection ({lines[0]})", "refused")
        self._sock.settimeout(None)

    def _until(self, end: bytes) -> bytes:
        while end not in self._buf:
            got = self._sock.recv(65536)
            if not got:
                raise OSError("the connection ended")
            self._buf += got
        at = self._buf.index(end)
        head, self._buf = self._buf[:at], self._buf[at + len(end):]
        return head

    def _exactly(self, n: int) -> bytes:
        while len(self._buf) < n:
            got = self._sock.recv(max(65536, n - len(self._buf)))
            if not got:
                raise OSError("the connection ended")
            self._buf += got
        out, self._buf = self._buf[:n], self._buf[n:]
        return out

    def send(self, opcode: int, data: bytes) -> None:
        """One frame, whole and masked. OSError: the connection is gone."""
        n = len(data)
        head = bytes([0x80 | opcode])
        if n < 126:
            head += bytes([0x80 | n])
        elif n < 1 << 16:
            head += bytes([0x80 | 126]) + struct.pack("!H", n)
        else:
            head += bytes([0x80 | 127]) + struct.pack("!Q", n)
        mask = os.urandom(4)
        if n:
            repeated = (mask * (n // 4 + 1))[:n]
            data = (int.from_bytes(data, "big") ^ int.from_bytes(repeated, "big")).to_bytes(n, "big")
        with self._sending:
            if self.closed:
                raise OSError("the connection is closed")
            self._sock.sendall(head + mask + data)

    def message(self) -> Optional[Tuple[int, bytes]]:
        """The next message, whole: (TEXT or BINARY, its data); None at the connection's end. A ping answered."""
        kind, parts = None, []
        while True:
            try:
                b0, b1 = self._exactly(2)
                n = b1 & 0x7F
                if n == 126:
                    n = struct.unpack("!H", self._exactly(2))[0]
                elif n == 127:
                    n = struct.unpack("!Q", self._exactly(8))[0]
                mask = self._exactly(4) if b1 & 0x80 else b""
                data = self._exactly(n)
            except OSError:
                self.closed = True
                return None
            if mask:
                data = bytes(c ^ mask[i % 4] for i, c in enumerate(data))
            opcode = b0 & 0x0F
            if opcode == PING:
                try:
                    self.send(PONG, data)
                except OSError:
                    pass
                continue
            if opcode == PONG:
                continue
            if opcode == CLOSE:
                self.close()
                return None
            if opcode != CONTINUATION:
                kind = opcode
            parts.append(data)
            if b0 & 0x80:
                return (kind or BINARY), b"".join(parts)

    def close(self) -> None:
        if self.closed:
            return
        try:
            self.send(CLOSE, struct.pack("!H", 1000))
        except OSError:
            pass
        self.closed = True
        try:
            self._sock.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        self._sock.close()


class _Reader:
    """The socket's messages as the protocol's lines and bytes (module doc's `pipes`)."""

    def __init__(self, ws: WebSocket):
        self._ws, self._buf, self._end = ws, bytearray(), False

    def _more(self) -> None:
        got = self._ws.message()
        if got is None:
            self._end = True
            return
        kind, data = got
        self._buf += data
        if kind == TEXT:
            self._buf += b"\n"

    def readline(self, limit: int = -1) -> bytes:
        while True:
            at = self._buf.find(b"\n")
            if at >= 0 and (limit < 0 or at < limit):
                return self._take(at + 1)
            if 0 <= limit <= len(self._buf):
                return self._take(limit)
            if self._end:
                return self._take(len(self._buf))
            self._more()

    def read(self, n: int = -1) -> bytes:
        while (n < 0 or len(self._buf) < n) and not self._end:
            self._more()
        return self._take(len(self._buf) if n < 0 else min(n, len(self._buf)))

    def _take(self, n: int) -> bytes:
        out = bytes(self._buf[:n])
        del self._buf[:n]
        return out

    def close(self) -> None:
        self._ws.close()


class _Writer:
    """The protocol's encoded messages (a line, the bytes after it) as the socket's: its line a text message, its bytes
    a binary one after it."""

    def __init__(self, ws: WebSocket):
        self._ws = ws

    def write(self, raw: bytes) -> int:
        at = raw.index(b"\n")
        self._ws.send(TEXT, raw[:at])
        if len(raw) > at + 1:
            self._ws.send(BINARY, raw[at + 1:])
        return len(raw)

    def flush(self) -> None:
        pass

    def close(self) -> None:
        self._ws.close()


def pipes(ws: WebSocket) -> Tuple[_Reader, _Writer]:
    return _Reader(ws), _Writer(ws)


class Dialer:
    """A Session's connections to Lighthouse (module doc). `connect(reader, writer)` makes one over the pipes given -- its
    hellos said -> True; `say(text)`, what it tells the app's log (stderr)."""

    def __init__(self, url: Optional[str], connect: Callable[[Any, Any], bool], say: Callable[[str], None]):
        self.url, self._connect, self._say = url, connect, say
        self.stopped = threading.Event()
        self.conn: Any = None
        self._thread: Optional[threading.Thread] = None

    def dial(self) -> bool:
        """One connection made, if Lighthouse can be reached now -> whether it was."""
        try:
            where = address(self.url)
        except UsersHome as exc:
            self._say(str(exc))
            self.stopped.set()                         # (under tests, the user's own: dialing again changes nothing)
            return False
        if where is None:
            self._say("no Lighthouse found (no run/address.json in $GALAXIA_HOME or ~/.galaxia, no GALAXIA_URL): "
                      "running without it, looking again")
            return False
        try:
            ws = WebSocket(where)
        except (OSError, GalaxiaError) as exc:
            self._say(f"Lighthouse at {where} not reached ({exc}): running without it, trying again")
            return False
        reader, writer = pipes(ws)
        try:
            return self._connect(reader, writer)
        except GalaxiaError as exc:
            ws.close()
            self._say(f"Lighthouse at {where}: {exc}")
            if exc.kind == "refused":
                self.stopped.set()                     # (it refuses this app: trying again changes nothing)
            return False

    def start(self, up: Callable[[], Any]) -> None:
        """Connected again each time the connection (`up()`: the one now, or None) is lost, until `close()`."""
        def again() -> None:
            wait = AGAIN[0]
            while not self.stopped.is_set():
                conn = up()
                if conn is not None and not conn.closed.is_set():
                    conn.closed.wait()                   # (connected: until it is lost)
                    wait = AGAIN[0]
                    if self.stopped.is_set():
                        return
                    self._say(f"connection to Lighthouse lost ({conn.why or 'it ended'}): connecting again")
                if self.stopped.wait(wait):
                    return
                if not self.dial():
                    wait = min(wait * 2, AGAIN[1])
        self._thread = threading.Thread(target=again, name="galaxia-dialer", daemon=True)
        self._thread.start()

    def close(self) -> None:
        self.stopped.set()
