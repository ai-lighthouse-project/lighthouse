"""What a machine is sent so that it needs only Python 3 (DESIGN.md, "Step 23", 5): the bundle -- the supervisor, its
terminal library (lighthouse/utils/terminal/ptys.py), the link's far end (lighthouse/core/link/: channels.py, attach.py) and
the supervisor's Python client (lighthouse/core/clients/supervisor.py: for what runs there, the executor app), each at its
own path under an empty package of each folder -- and the loader that writes it there and runs the far end
(loader.py). Standard library and lighthouse.core alone.

    FILES                    the bundle's files, by their paths from the checkout's root
    files() / version()      the bundle's (path, bytes), and its version: a hash of them (another is replaced)
    command(reach)           the reach's command, its Python told to run each line as it comes: `reach` less a
                             trailing "-" (`python3 -` reads its program to the pipe's end: it could not stay the
                             link's), then -I -S -q -i
    boot_line()              the one line the loader is sent as
    start(wfd, rfd, home, token, wait, instance)
                             over a pipe to that command: the loader sent and answered, the bundle sent where the
                             machine has not this version -> (the far end's hello, what came after it: the link's);
                             `instance` (step 45): `home` a Lighthouse instance of this server's there, its far end told
                             so (attach.py's A LIGHTHOUSE INSTANCE): its hello says the instance, not a supervisor
    Failed                   why a machine did not start: what it said, or did not
"""

import base64
import hashlib
import json
import os
import selectors
import time
import zlib
from typing import Any, Dict, List, Optional, Sequence, Tuple

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
LOADER = os.path.join(os.path.dirname(os.path.abspath(__file__)), "loader.py")
FILES = ("lighthouse/utils/terminal/ptys.py", "lighthouse/core/supervisor/supervisor.py", "lighthouse/core/link/channels.py",
         "lighthouse/core/link/link.py", "lighthouse/core/link/attach.py", "lighthouse/core/link/return_route.py",
         "lighthouse/core/clients/supervisor.py")
PACKAGES = ("lighthouse", "lighthouse/utils", "lighthouse/utils/terminal", "lighthouse/core", "lighthouse/core/link",
            "lighthouse/core/clients")
PYTHON_FLAGS = ("-I", "-S", "-q", "-i")
START_WAIT = 60.0               # how long a machine has to answer, from its reach's start to its far end's hello
MOST_NOISE = 64 * 1024          # what a machine may print before the loader's first answer (a shell's greeting)


class Failed(Exception):
    """A machine did not start: what it said, or did not."""


def files() -> List[Tuple[str, bytes]]:
    """The bundle's files: each of FILES as it is, and an empty __init__.py of each of PACKAGES."""
    out = [(f"{p}/__init__.py", b"") for p in PACKAGES]
    for path in FILES:
        with open(os.path.join(ROOT, *path.split("/")), "rb") as fh:
            out.append((path, fh.read()))
    return out


def version(made: Optional[Sequence[Tuple[str, bytes]]] = None) -> str:
    h = hashlib.sha256()
    for path, data in sorted(made if made is not None else files()):
        h.update(path.encode() + b"\0" + str(len(data)).encode() + b"\0" + data)
    return h.hexdigest()[:16]


def command(reach: Sequence[str]) -> List[str]:
    argv = [str(a) for a in reach]
    if argv and argv[-1] == "-":
        argv = argv[:-1]
    if not argv:
        raise ValueError("a reach: the command that runs a Python 3 on the machine")
    return argv + list(PYTHON_FLAGS)


def boot_line() -> bytes:
    with open(LOADER, "rb") as fh:
        packed = base64.b64encode(zlib.compress(fh.read(), 9)).decode()
    return (f'exec(__import__("zlib").decompress(__import__("base64").b64decode("{packed}")))\n').encode()


def _ready(fd: int, events: int, wait: float) -> bool:
    """Whether `fd` is ready for `events` within `wait` seconds -- a selector's wait, not select.select's, which refuses
    a file numbered past 1024 (a process of many files: the machines service with many connections, a whole test
    run)."""
    with selectors.DefaultSelector() as ready:
        ready.register(fd, events)
        return bool(ready.select(wait))


class _Lines:
    """A pipe's lines as they come, waited for up to a deadline; what is left after them kept."""

    def __init__(self, fd: int, deadline: float):
        self.fd, self.deadline = fd, deadline
        self.buf = bytearray()

    def line(self) -> bytes:
        while b"\n" not in self.buf:
            left = self.deadline - time.monotonic()
            if left <= 0:
                raise Failed(f"no answer in {START_WAIT:g} s" + (f"; it said: {self._said()}" if self.buf else ""))
            if not _ready(self.fd, selectors.EVENT_READ, left):
                continue
            chunk = os.read(self.fd, 65536)
            if not chunk:
                raise Failed("its pipe closed" + (f"; it said: {self._said()}" if self.buf else ""))
            self.buf += chunk
        at = self.buf.index(b"\n")
        out = bytes(self.buf[:at])
        del self.buf[:at + 1]
        return out

    def _said(self) -> str:
        return bytes(self.buf[-300:]).decode("utf-8", "replace").strip()


def _write(fd: int, data: bytes) -> None:
    view = memoryview(data)
    while view:
        if not _ready(fd, selectors.EVENT_WRITE, 30.0):
            raise Failed("its pipe takes nothing")
        try:
            n = os.write(fd, view)
        except BlockingIOError:
            continue
        except OSError as exc:
            raise Failed(f"its pipe: {exc}") from None
        view = view[n:]


def _answer(lines: _Lines, want: str, noise: List[bytes]) -> Dict[str, Any]:
    """The next line that is a JSON object -- the loader's or the far end's; what a shell printed before the loader
    first answers (a greeting, an rc file's echo) passed over and kept in `noise`."""
    while True:
        raw = lines.line()
        try:
            said = json.loads(raw)
        except ValueError:
            said = None
        if isinstance(said, dict):
            if "error" in said:
                raise Failed(str(said["error"]))
            if want in said:
                return said
        noise.append(raw)
        if sum(len(n) for n in noise) > MOST_NOISE:
            raise Failed("it printed what no loader does: " + b"\n".join(noise)[-300:].decode("utf-8", "replace"))


def start(wfd: int, rfd: int, home: str, token: Optional[str], wait: float = START_WAIT, instance: bool = False,
          server: Optional[str] = None, route: Optional[Dict[str, Any]] = None, stage: bool = False,
          connect_only: bool = False, return_link: bool = False
          ) -> Tuple[Dict[str, Any], bytes, Dict[str, Any]]:
    """Over the pipe to a machine's reach (`wfd` its stdin, `rfd` its stdout), the loader sent and answered, the
    bundle sent where it has not this version, the far end started -> (its hello, what came after it -- the link's
    first bytes --, what was done: {python, home, sent, version, noise}). Failed: what went wrong."""
    made = files()
    ver = version(made)
    lines = _Lines(rfd, time.monotonic() + wait)
    noise: List[bytes] = []
    _write(wfd, boot_line())
    said = _answer(lines, "loader", noise)
    asked: Dict[str, Any] = {"home": home, "version": ver, "token": token}
    if instance:
        asked.update(instance=True, server=server, route=route, stage=stage)
    elif connect_only:
        asked.update(connect_only=True, return_link=return_link)
    _write(wfd, (json.dumps(asked) + "\n").encode())
    have = _answer(lines, "have", noise)
    if not have["have"]:
        head = json.dumps({"files": [[p, len(d)] for p, d in made]}).encode() + b"\n"
        _write(wfd, head + b"".join(d for _, d in made))
    hello = _answer(lines, "hello", noise)["hello"]
    if instance:
        if not isinstance(hello, dict) or not isinstance(hello.get("instance"), dict):
            raise Failed(f"its far end's hello says no Lighthouse instance: {hello!r}")
    elif not isinstance(hello, dict) or not hello.get("token"):
        raise Failed(f"its far end's hello says no supervisor: {hello!r}")
    done = {"python": said.get("python"), "home": have.get("home"), "sent": not have["have"], "version": ver,
            "noise": [n.decode("utf-8", "replace") for n in noise]}
    return hello, bytes(lines.buf), done
