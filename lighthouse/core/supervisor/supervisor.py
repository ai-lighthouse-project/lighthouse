"""The supervisor: the one process of a home that runs every other -- the agent service, the web server, the context
server, the hook servers, and each agent's harness -- and holds agents' terminals (DESIGN.md, "Steps 16-21: one repo,
the plan", 3.2 and 3.3; choice 6). Standard library only, and of Lighthouse only its terminal library
(lighthouse/utils/terminal/ptys.py: a terminal started and sized), which is standard library only too: it is run as a
script,

    python -I -S supervisor.py --home <Lighthouse's home> [--watch-stdin] [--owner-token-file <path>]

its checkout's root put on sys.path by itself (after the standard library's, which nothing there shadows), and stays
small and rarely changed -- changing it, or a library it imports, ends every agent, since their terminals are its own.
Every machine runs the same one (DESIGN.md, "Step 23", 5): the home's runs the home's services; another machine's,
started there by the link's far end (lighthouse/core/link/attach.py) from a bundle of these files, runs what is placed
there. --owner-token-file: its owner's token read from that file (the home's, for another machine's), not made anew.

WHAT IT DOES
  runs processes from specs: a command, its environment (given whole: nothing of the supervisor's own is added), its
  folder, a restart rule, and a terminal (a pseudo-terminal it holds) or pipes (stdin a pipe it holds, or none; output
  into a ring, or a log file); each in a session of its own (its process group: signals go to all of it)
  drains each terminal, and each ring's pipe, as it prints -- into a ring of the last `keep` bytes, numbered by where they
  end (`seq`, every byte the process printed counted) -- so a harness never blocks on a full terminal while no client
  reads it; serves what a process printed after a number, input, size and signals, and its exit status, kept until a
  client collects it (an exit while its client is away is still told)
  restarts what dies where its rule says ("always", "on-failure"; "never" by default), backing off while it keeps
  dying young (RESTART_BACKOFF); a process `ends_all` ends everything with it (a test's platform)
  ends -- every process stopped, its socket removed -- on `shutdown`, SIGTERM/SIGINT/SIGHUP, its home folder gone (or
  made again: another folder by that name), its socket unlinked or replaced, or, with --watch-stdin, its standard input
  closed (the process that started it gone: a test's)
  a home marked as a copy (COPY_MARK in it) never starts a real harness: every process it starts gets
  LIGHTHOUSE_STUB_HARNESS=1 (the stub stands in for every harness), whatever its spec says, unless it names a stand-in
  command of its own

It knows nothing of harnesses, screens or what a process is for: a spec's `labels` are its client's, kept and told back. Processes are stopped together, but for a spec's
`stop_order` (0 by default): at its end the lowest first, each order once those before it have ended.

WHERE (in the home's run/, made 0700; a home whose path is too long for a socket has it in the temporary folder, named
by a hash of the home's real path, as `socket_path` says -- the clients compute the same)
    run/supervisor.sock    its socket (0600)
    run/supervisor.pid     {"pid", "started", "protocol", "socket", "home", "script"}
    run/supervisor.lock    held (flock) while it runs: one per home
    run/supervisor.token   the owner's token (0600): the `lighthouse` command's

THE PROTOCOL (version PROTOCOL): over the socket, each message a line of JSON, then `bytes` raw bytes where it says
{"bytes": n}; a `start` may carry file descriptors (SCM_RIGHTS), counted by its "fds". Each request has an "id", its
answer the same: {"id", "ok": true, ...} or {"id", "error": "..."}. The first request is

    hello {token, as?, connect?} -> {client, pid, protocol, home, copy}

and every token is a client's own: the owner's (run/supervisor.token) reaches every process; a process started with
"client": true is given one of its own (LIGHTHOUSE_SUPERVISOR_TOKEN in its environment, beside LIGHTHOUSE_SUPERVISOR, the
socket) and reaches only the processes it started. The owner may say hello `as` a client named so (any name but
"owner"): the connection is then that client's -- what it starts is that client's, it reaches only that client's, and
it may `connect` where the owner's hello says `connect: true` -- what the link's near end does for a client of the home
on another machine's supervisor (lighthouse/core/machines: the home's supervisor asked `whois` first). Every process is
told LIGHTHOUSE_SUPERVISOR_PID, its lifeline: one that should not outlive the supervisor ends once its parent is no
longer that process. Then:

    start {spec}                 -> {pid, seq, name}     spec: name? (else one is made), argv, env, cwd,
                                    terminal? {cols, rows}, stdin? "pipe" | "null", output? "ring" | "log" | "stream",
                                    log? (a file, appended to: output "log"'s, and stderr's of pipes), keep?,
                                    restart? "never" | "always" | "on-failure", labels?, client?, connect?,
                                    ends_all?, stop_signal? ("TERM"; a terminal's "HUP"), stop_wait? (5 s, then
                                    SIGKILL), fds? [{"at": n}] (the descriptors sent with it, each at fd n in the
                                    process). output "stream": its stdout goes to the connection attached by `stream`,
                                    if any (none: dropped), its stderr to its log (none: dropped), its stdin a pipe
                                    unless "null" is said; with framing? "messages", that output and that input are
                                    the messages of the framing every Lighthouse protocol shares (a JSON header line, then
                                    the `"bytes": n` raw bytes it says), and a stream changes only between two of them
                                    (`stream`). connect: its client token may `connect` -- given only by a client that
                                    may itself (the owner, or one whose spec said so)
    list {}                      -> {processes: [{name, pid, owner, state, code, started, seq, labels, terminal,
                                    restarts, restart, output, stream}]}
                                                        state: running | stopping | waiting (to be restarted) | exited;
                                                        stream: whether a connection is attached as its stream
    output {name, after, wait?, max?}
                                 -> {start, end, reset, code, bytes}   what it printed after `after` (from `start`,
                                    to `end`; `reset`: from the ring's start, what was after `after` gone), waiting up to
                                    `wait` s for something; `code` once it has exited and its output is drained
    input {name, bytes}          -> {}     to its terminal, or its stdin
    close_input {name}           -> {}     its stdin closed (pipes)
    resize {name, cols, rows}    -> {}     its terminal's size (its process told: SIGWINCH)
    size {name}                  -> {cols, rows}
    signal {name, signal, group?}-> {}     e.g. "HUP", "CONT", "KILL"; to its process group by default
    label {name, labels}         -> {}     its labels merged with these (a client's own marks)
    stop {name, wait?}           -> {}     stopped (its stop signal, then SIGKILL after its stop wait), not restarted
    wait {name, timeout}         -> {code}  once it has exited (null: not in time)
    restart {name, spec?}        -> {pid}   stopped, then started again: its spec, or the one given in its place
    collect {name}               -> {code}  an exited process forgotten, its ring with it
    shutdown {}                  -> {}      the owner's: every process stopped, then the supervisor ends
    ping {}                      -> {pid}
    whois {token}                -> {client, connect}   the owner's (not acting as another): whose token it is --
                                    "owner", a process's name, or null for none -- and whether that client may connect

Two requests turn the connection into a raw stream of bytes, once answered (anything the client sent after the request
goes the same way; nothing more is read as a request):

    stream {name}                -> {pid}   the connection is the process's (output "stream") stdin and stdout: what
                                    the client writes goes to its stdin, what it prints to the client. A new stream
                                    replaces the one before, which is closed; a stream that closes leaves the process
                                    running (its output dropped until another is attached). The process's end closes
                                    it, once its output is drained. Framed ("messages"): what a stream sends goes to
                                    its stdin a whole message at a time -- one not whole when it closes (or is replaced)
                                    is dropped, never half given -- and a stream attached while a message of its
                                    output is under way is given its output from the next message's start; `input`'s
                                    bytes are refused unless they are whole messages
    connect {port} | {path}      -> {}      the connection is a stream to 127.0.0.1:<port>, or to the Unix socket at
                                    <path>, on this machine (answered once connected, or the error). The owner's, and
                                    a client's that may (`connect: true`, its spec's or its hello's). Either end's
                                    close closes both, once what the other was sent has gone on

Neither side of a stream is read while what it sent waits unwritten beyond HIGH bytes (a process not reading its
stdin, a client not reading its connection): no buffer grows without end.
"""

import argparse
import errno
import fcntl
import hashlib
import json
import os
import secrets
import selectors
import signal
import socket
import sys
import tempfile
import time

if not __package__:              # run as a script (`python -I -S supervisor.py`): <root>/lighthouse/core/supervisor/this file
    _ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
    if _ROOT not in sys.path:
        sys.path.append(_ROOT)
from lighthouse.utils.terminal import ptys  # noqa: E402 - its terminals' start and size (standard library only)

PROTOCOL = 2                       # 2: output "stream", `stream`, `connect`, hello's `as`, `whois` (step 23)
RUN = "run"
SOCKET, PID, LOCK, TOKEN = "supervisor.sock", "supervisor.pid", "supervisor.lock", "supervisor.token"
COPY_MARK = "copy.json"            # in the home: it is a copy of another (DESIGN.md: the copied-home switch)
STUB = "LIGHTHOUSE_STUB_HARNESS"
SOCKET_MAX = 104                   # sun_path's size on macOS (Linux: 108), its NUL among them
KEEP = 512 * 1024                  # a ring's bytes, by default: what a page coming back redraws from
READ_SIZE = 65536
MAX_ANSWER = 256 * 1024            # the most bytes one `output` answers
STOP_WAIT = 5.0                    # a process stopped: how long before SIGKILL, by default
DRAIN_WAIT = 2.0                   # a process reaped: how long its terminal or pipe is read on before its output is over
HOME_CHECK = 2.0                   # how often it looks that its home and its socket are still there
RESTART_BACKOFF = (0.5, 30.0)      # the first restart's delay, and the most; doubled while a process dies young
YOUNG = 10.0                       # a process that ran less than this died young
FRAME_HEADER = 1024 * 1024         # framing "messages": a header line longer than this has no payload read after it
FRAME_MOST = 256 * 1024 * 1024     # ... and a stream's message under way longer than this closes its stream
HIGH = 1024 * 1024                 # a stream's side not read while this much it sent waits unwritten (module doc) ...
LOW = 256 * 1024                   # ... and read again once no more than this waits
CONNECT_WAIT = 10.0                # how long a `connect` waits to be connected
SIGNALS = {"HUP": signal.SIGHUP, "TERM": signal.SIGTERM, "KILL": signal.SIGKILL, "INT": signal.SIGINT,
           "CONT": signal.SIGCONT, "QUIT": signal.SIGQUIT, "WINCH": signal.SIGWINCH, "USR1": signal.SIGUSR1,
           "USR2": signal.SIGUSR2, "STOP": signal.SIGSTOP}


def say(text):
    print(f"{time.strftime('%Y-%m-%d %H:%M:%S')} supervisor {os.getpid()}: {text}", flush=True)


def socket_path(home):
    """Its socket's path: run/supervisor.sock in the home, or, where that is too long for a socket, a file in the
    temporary folder named by a hash of the home's real path (every client computes the same)."""
    sock, real = os.path.join(home, RUN, SOCKET), os.path.realpath(home)
    if len(os.fsencode(os.path.join(real, RUN, SOCKET))) >= SOCKET_MAX:
        key = hashlib.sha256(os.fsencode(real)).hexdigest()[:16]
        return os.path.join(tempfile.gettempdir(), f"lighthouse-{key}-supervisor.sock")
    if len(os.fsencode(sock)) >= SOCKET_MAX:
        return os.path.join(real, RUN, SOCKET)
    return sock


class Framing:
    """The framing every Lighthouse protocol shares (framing "messages"), followed as its bytes pass: each message a JSON
    header line, then exactly the `"bytes": n` raw bytes it says (none where it says none, or is no JSON object). What
    it keeps is the header line under way alone (at most FRAME_HEADER bytes of it) and how much of a payload is left."""

    __slots__ = ("head", "left", "long")

    def __init__(self):
        self.head = bytearray()          # the header line read so far
        self.left = 0                    # its payload's bytes still to come
        self.long = False                # the header line under way is longer than FRAME_HEADER: no payload is read

    @property
    def between(self):
        """Whether it is between two messages."""
        return not self.head and not self.left and not self.long

    def scan(self, data):
        """`data` followed -> the offsets in it just after each message it ends."""
        ends, at, n = [], 0, len(data)
        while at < n:
            if self.left:
                step = min(self.left, n - at)
                self.left -= step
                at += step
                if not self.left:
                    ends.append(at)
                continue
            nl = data.find(b"\n", at)
            if nl < 0:
                if not self.long:
                    self.head += data[at:]
                    if len(self.head) > FRAME_HEADER:
                        self.head, self.long = bytearray(), True
                return ends
            line = b"" if self.long else bytes(self.head) + bytes(data[at:nl])
            self.head, self.long = bytearray(), False
            at = nl + 1
            try:
                header = json.loads(line)
                k = header.get("bytes") if isinstance(header, dict) else 0
            except ValueError:
                k = 0
            self.left = k if isinstance(k, int) and not isinstance(k, bool) and k > 0 else 0
            if not self.left:
                ends.append(at)
        return ends


class Proc:
    """One process the supervisor runs: its spec, and its state."""

    def __init__(self, name, spec, owner):
        self.name, self.spec, self.owner = name, spec, owner
        self.labels = dict(spec.get("labels") or {})
        self.token = secrets.token_hex(16) if spec.get("client") else None
        self.pid = 0
        self.started = 0.0
        self.state = "waiting"
        self.code = None                 # its exit code, once it has exited and its output is drained
        self.reaped = None               # its exit code as waitpid gave it
        self.master = None               # its terminal's fd (a terminal's)
        self.stdin = None                # its stdin's pipe (pipes, "stdin": "pipe")
        self.out = None                  # its ring's pipe (pipes, "output": "ring")
        self.ring = bytearray()
        self.end = 0                     # every byte it printed, counted: where its ring ends
        self.pending = bytearray()       # input not written yet
        self.waiters = []                # parked `output` requests: (client, id, after, max, deadline)
        self.exit_waiters = []           # parked `wait` requests: (client, id, deadline)
        self.stopping = False
        self.kill_at = None
        self.restart_at = None
        self.drain_at = None             # reaped, its output still open (a process it left holds its terminal): let
        #                                  go of it then
        self.restarts = 0
        self.young = 0                   # how many runs in a row died young
        self.cols, self.rows = 0, 0
        self.replacement = None          # `restart`'s spec, started once this has stopped
        self.stream = None               # the Client attached as its stream (output "stream")
        self.out_paused = False          # its output's pipe not read: its stream has HIGH bytes unsent
        self.out_frame = Framing()       # its output's messages as they pass (framing "messages")
        self.synced = True               # its stream is given its output from a message's start (framing "messages":
        #                                  one attached in a message's midst is given nothing until the next starts)

    @property
    def terminal(self):
        return bool(self.spec.get("terminal"))

    @property
    def streamed(self):
        return self.spec.get("output") == "stream"

    @property
    def framed(self):
        return self.spec.get("framing") == "messages"

    def drained(self):
        return self.master is None and self.out is None

    def keep(self, chunk):
        self.ring += chunk
        self.end += len(chunk)
        limit = int(self.spec.get("keep") or KEEP)
        if len(self.ring) > limit:
            del self.ring[:len(self.ring) - limit]

    def listed(self):
        return {"name": self.name, "pid": self.pid, "owner": self.owner, "state": self.state, "code": self.code,
                "started": self.started, "seq": self.end, "labels": self.labels, "terminal": self.terminal,
                "restarts": self.restarts, "restart": self.spec.get("restart") or "never",
                "output": "terminal" if self.terminal else (self.spec.get("output") or "log"),
                "stream": self.stream is not None}


class Peer:
    """What a `connect` reached: its socket, and what the client sent it not written yet."""

    def __init__(self, sock):
        self.sock = sock
        self.outbuf = bytearray()
        self.paused = False              # not read: its client has HIGH bytes unsent
        self.eof = False                 # it closed its end: its client is closed once what it was sent has gone


class Client:
    def __init__(self, sock):
        self.sock = sock
        self.inbuf = bytearray()
        self.outbuf = bytearray()
        self.fds = []                    # descriptors received, not yet taken by a request
        self.name = None                 # once its hello is accepted: "owner", or the client it is (a process's
        #                                  name, or the one the owner acts as)
        self.may_connect = False         # it may `connect`
        self.need = None                 # a request read, its `bytes` still coming: (request, n)
        self.closed = False
        self.mode = "requests"           # "requests"; "stream", "connect": a raw stream (module doc); "pending": a
        #                                  `connect` not answered yet (what it sends meanwhile kept for the peer)
        self.switch = None               # an op's answer sent: the raw stream it turns into, ("stream", Proc) or
        #                                  ("connect", socket)
        self.proc = None                 # its process, as its stream
        self.peer = None                 # what it reached, as a `connect`
        self.paused = False              # not read: what it sent waits unwritten beyond HIGH
        self.eof = False                 # it closed its end: dropped once what it sent has gone on
        self.closing = False             # dropped once what it is sent has gone (its process ended, its peer closed)
        self.in_frame = None             # framing "messages": what it sends as a stream, followed (a Framing) ...
        self.partial = bytearray()       # ... and the message under way, not passed on until whole


class Refused(Exception):
    pass


class Supervisor:
    def __init__(self, home, watch_stdin=False, owner_token=None):
        self.home = os.path.abspath(home)
        self.given_token = owner_token   # --owner-token-file's: its owner's, else one made at its start
        self.connecting = {}             # a `connect`'s socket, not connected yet -> (client, id, deadline)
        self.run_dir = os.path.join(self.home, RUN)
        self.sock_path = socket_path(self.home)
        self.watch_stdin = watch_stdin
        self.sel = selectors.DefaultSelector()
        self.procs = {}                  # name -> Proc
        self.clients = []
        self.by_pid = {}                 # pid -> Proc, while it runs
        self.counter = 0
        self.ending = False              # shutting down: nothing more is started
        self.ended = False
        self.why = ""
        self.owner_token = ""
        self.home_ino = None
        self.sock_ino = None
        self.copy = False

    # -- its life

    def start(self):
        os.makedirs(self.run_dir, mode=0o700, exist_ok=True)
        os.chmod(self.run_dir, 0o700)
        self.home_ino = os.stat(self.home).st_ino
        self.copy = os.path.exists(os.path.join(self.home, COPY_MARK))
        self.owner_token = self.given_token or secrets.token_hex(24)
        token_path = os.path.join(self.run_dir, TOKEN)
        fd = os.open(token_path + ".tmp", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as fh:
            fh.write(self.owner_token)
        os.replace(token_path + ".tmp", token_path)
        try:
            os.unlink(self.sock_path)               # one before it, ended: this one holds the lock
        except FileNotFoundError:
            pass
        listener = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        before = os.umask(0o177)
        try:
            listener.bind(self.sock_path)
        finally:
            os.umask(before)
        os.chmod(self.sock_path, 0o600)
        listener.listen(64)
        listener.setblocking(False)
        self.listener = listener
        self.sock_ino = os.stat(self.sock_path).st_ino
        self.sel.register(listener, selectors.EVENT_READ, ("listen", None))
        self.wake_r, self.wake_w = socket.socketpair()
        self.wake_r.setblocking(False)
        self.wake_w.setblocking(False)
        signal.set_wakeup_fd(self.wake_w.fileno(), warn_on_full_buffer=False)
        self.sel.register(self.wake_r, selectors.EVENT_READ, ("wake", None))
        for sig in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
            signal.signal(sig, self._asked_to_end)
        signal.signal(signal.SIGCHLD, lambda *_: None)   # (its wake: the loop reaps)
        signal.signal(signal.SIGPIPE, signal.SIG_IGN)
        if self.watch_stdin:
            os.set_blocking(0, False)
            self.sel.register(0, selectors.EVENT_READ, ("stdin", None))
        with open(os.path.join(self.run_dir, PID) + ".tmp", "w") as fh:
            json.dump({"pid": os.getpid(), "started": time.time(), "protocol": PROTOCOL, "socket": self.sock_path,
                       "home": self.home, "script": os.path.abspath(__file__)}, fh)
        os.replace(os.path.join(self.run_dir, PID) + ".tmp", os.path.join(self.run_dir, PID))
        say(f"serving {self.sock_path} for {self.home}" + (" (a copy of a home: every harness the stub)"
                                                            if self.copy else ""))

    def _asked_to_end(self, signum, frame):
        if not self.ending:
            self.why = signal.Signals(signum).name
            self.ending = True

    def loop(self):
        next_check = time.monotonic() + HOME_CHECK
        while True:
            now = time.monotonic()
            if self.ending and not self.ended:
                self._end_all()
            if self.ended:
                self._end_next()
                if not any(p.state in ("running", "stopping") for p in self.procs.values()):
                    break
            timeout = max(0.0, min([next_check - now, 1.0, *self._deadlines()]))
            try:
                events = self.sel.select(timeout)
            except InterruptedError:
                events = []
            for key, mask in events:
                kind, what = key.data
                try:
                    if kind == "listen":
                        self._accept()
                    elif kind == "wake":
                        try:
                            while self.wake_r.recv(4096):
                                pass
                        except (BlockingIOError, InterruptedError):
                            pass
                    elif kind == "stdin":
                        self._stdin()
                    elif kind == "client":
                        if mask & selectors.EVENT_READ and not what.closed:
                            self._read_client(what)
                        if mask & selectors.EVENT_WRITE and not what.closed:
                            self._flush(what)
                    elif kind == "peer":
                        if mask & selectors.EVENT_READ and what.peer is not None:
                            self._read_peer(what)
                        if mask & selectors.EVENT_WRITE and what.peer is not None:
                            self._flush_peer(what)
                    elif kind == "connecting":
                        if what in self.connecting:
                            self._connected(what)
                    elif kind == "master":
                        if mask & selectors.EVENT_READ:
                            self._read_output(what, what.master)
                        if mask & selectors.EVENT_WRITE and what.master is not None:
                            self._write_input(what)
                    elif kind == "out":
                        self._read_output(what, what.out)
                    elif kind == "stdin_pipe":
                        self._write_input(what)
                except Exception as exc:  # noqa: BLE001 - one bad event never ends the supervisor
                    say(f"an event of {kind} failed: {exc!r}")
            self._reap()
            self._timers()
            if time.monotonic() >= next_check:
                next_check = time.monotonic() + HOME_CHECK
                self._check_home()
        self._finish()

    def _deadlines(self):
        out = []
        now = time.monotonic()
        for p in self.procs.values():
            for t in (p.kill_at, p.restart_at, p.drain_at):
                if t is not None:
                    out.append(t - now)
            out += [w[4] - now for w in p.waiters if w[4] is not None]
            out += [w[2] - now for w in p.exit_waiters if w[2] is not None]
        out += [deadline - now for _, _, deadline in self.connecting.values()]
        return out

    def _check_home(self):
        try:
            home_ok = os.stat(self.home).st_ino == self.home_ino
        except OSError:
            home_ok = False
        try:
            sock_ok = os.stat(self.sock_path).st_ino == self.sock_ino
        except OSError:
            sock_ok = False
        if not self.ending and not (home_ok and sock_ok):
            self.why = "its home is gone" if not home_ok else "its socket is gone"
            self.ending = True

    def _stdin(self):
        try:
            got = os.read(0, 4096)
        except BlockingIOError:
            return
        except OSError:
            got = b""
        if not got:
            self.sel.unregister(0)
            if not self.ending:
                self.why = "its standard input closed"
                self.ending = True

    def _end_all(self):
        """Every process to be stopped (none restarted), once, by their `stop_order` (`_end_next`); the loop ends when
        none runs."""
        self.ended = True
        say(f"ending ({self.why or 'asked'}): every process stopped")
        for p in list(self.procs.values()):
            p.replacement = None
            if p.state == "waiting":
                p.state, p.restart_at = "exited", None

    def _end_next(self):
        """The processes of the lowest `stop_order` still running stopped, once those of every order before have
        ended."""
        left = [p for p in self.procs.values() if p.state in ("running", "stopping")]
        if not left:
            return
        order = min(int(p.spec.get("stop_order") or 0) for p in left)
        for p in left:
            if int(p.spec.get("stop_order") or 0) == order and p.state == "running":
                self._stop(p, float(p.spec.get("stop_wait") or STOP_WAIT))

    def _finish(self):
        for p in self.procs.values():
            for fd in (p.master, p.stdin, p.out):
                if fd is not None:
                    try:
                        os.close(fd)
                    except OSError:
                        pass
        for c in list(self.clients):
            self._drop(c)
        try:
            if os.stat(self.sock_path).st_ino == self.sock_ino:
                os.unlink(self.sock_path)
        except OSError:
            pass
        for name in (PID, TOKEN):
            path = os.path.join(self.run_dir, name)
            try:
                if name != PID or json.load(open(path)).get("pid") == os.getpid():
                    os.unlink(path)
            except (OSError, ValueError):
                pass
        say("ended")

    # -- processes

    def _name(self, spec):
        name = spec.get("name")
        if name:
            return str(name)
        self.counter += 1
        return f"p{os.getpid()}-{self.counter}"

    def _env(self, p):
        env = {str(k): str(v) for k, v in (p.spec.get("env") or {}).items()}
        if self.copy and env.get(STUB, "").strip() in ("", "0"):
            env[STUB] = "1"                          # a copy of a home: no real harness, whatever it was told
        env["LIGHTHOUSE_SUPERVISOR_PID"] = str(os.getpid())        # its lifeline: a process may end once it is gone
        if p.token:
            env.update(LIGHTHOUSE_SUPERVISOR=self.sock_path, LIGHTHOUSE_SUPERVISOR_TOKEN=p.token)
        return env

    def _launch(self, p, fds=()):
        """`p` started from its spec: its process, its terminal or pipes. OSError where it cannot be."""
        spec = p.spec
        argv = [str(a) for a in spec["argv"]]
        env = self._env(p)
        cwd = str(spec.get("cwd") or self.home)
        places = [int(f.get("at")) for f in (spec.get("fds") or [])]
        keep = list(zip(fds, places))
        if p.terminal:
            cols, rows = int(spec["terminal"].get("cols") or 80), int(spec["terminal"].get("rows") or 24)
            pid, master = ptys.fork()
            if pid == 0:
                self._child(argv, env, cwd, keep, size=(cols, rows))
            os.set_blocking(master, False)
            p.master, p.cols, p.rows = master, cols, rows
            self.sel.register(master, selectors.EVENT_READ, ("master", p))
        else:
            log_fd = None
            if spec.get("log"):
                os.makedirs(os.path.dirname(os.path.abspath(spec["log"])), exist_ok=True)
                log_fd = os.open(spec["log"], os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
            in_r = in_w = out_r = out_w = None
            if (spec.get("stdin") or ("pipe" if p.streamed else "null")) == "pipe":
                in_r, in_w = os.pipe()
            if (spec.get("output") or "log") in ("ring", "stream"):
                out_r, out_w = os.pipe()
            null = os.open(os.devnull, os.O_RDWR)
            stdio = (in_r if in_r is not None else null,
                     out_w if out_w is not None else (log_fd if log_fd is not None else null),
                     log_fd if log_fd is not None else (out_w if out_w is not None and not p.streamed else null))
            pid = os.fork()
            if pid == 0:
                for i, fd in enumerate(stdio):
                    os.dup2(fd, i)
                os.setsid()
                self._child(argv, env, cwd, keep)
            for fd in (in_r, out_w, log_fd, null):
                if fd is not None:
                    os.close(fd)
            if in_w is not None:
                os.set_blocking(in_w, False)
                p.stdin = in_w
            if out_r is not None:
                os.set_blocking(out_r, False)
                p.out, p.out_paused, p.out_frame = out_r, False, Framing()
                self.sel.register(out_r, selectors.EVENT_READ, ("out", p))
        p.pid, p.started, p.state, p.code, p.reaped = pid, time.time(), "running", None, None
        p.stopping, p.kill_at, p.restart_at = False, None, None
        self.by_pid[pid] = p

    def _child(self, argv, env, cwd, keep, size=None):
        """In the forked child: its terminal sized, its folder, the descriptors it keeps put in place, every other
        closed, then its program. Never returns."""
        try:
            if size is not None:
                ptys.resize(0, size[0], size[1])
            for sig in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP, signal.SIGCHLD, signal.SIGPIPE):
                signal.signal(sig, signal.SIG_DFL)
            signal.set_wakeup_fd(-1)
            os.chdir(cwd)
            high = [fcntl.fcntl(fd, fcntl.F_DUPFD, 512 + i) for i, (fd, _) in enumerate(keep)]
            for fd, (_, at) in zip(high, keep):
                os.dup2(fd, at)
            places = {at for _, at in keep}
            try:
                open_fds = [int(n) for n in os.listdir("/dev/fd")]
            except OSError:
                open_fds = range(3, 4096)
            for fd in open_fds:
                if fd >= 3 and fd not in places:
                    try:
                        os.close(fd)
                    except OSError:
                        pass
            os.execvpe(argv[0], argv, env)
        except BaseException as exc:  # noqa: BLE001 - said, and the child ends
            try:
                os.write(2, f"supervisor: could not run {argv[:1]}: {exc}\r\n".encode("utf-8", "replace"))
            except OSError:
                pass
        os._exit(127)

    def _stop(self, p, wait):
        """`p` told to stop (its stop signal to its group), killed after `wait` s; not restarted."""
        p.stopping = True
        p.restart_at = None
        if p.state != "running":
            if p.state == "waiting":
                p.state = "exited"
            return
        p.state = "stopping"
        name = p.spec.get("stop_signal") or ("HUP" if p.terminal else "TERM")
        self._signal(p, SIGNALS.get(name, signal.SIGTERM), True)
        if name == "HUP":
            self._signal(p, signal.SIGCONT, True)   # (a terminal closed: its stopped jobs woken to end)
        p.kill_at = time.monotonic() + wait

    @staticmethod
    def _signal(p, sig, group=True):
        if not p.pid or p.reaped is not None:
            return
        try:
            if group:
                os.killpg(p.pid, sig)
            else:
                os.kill(p.pid, sig)
        except ProcessLookupError:
            pass
        except PermissionError:
            if group:                                   # its group not its own (yet): the process alone
                try:
                    os.kill(p.pid, sig)
                except OSError:
                    pass

    def _reap(self):
        while True:
            try:
                pid, status = os.waitpid(-1, os.WNOHANG)
            except ChildProcessError:
                return
            if pid == 0:
                return
            p = self.by_pid.pop(pid, None)
            if p is None:
                continue
            p.reaped = os.waitstatus_to_exitcode(status)
            if not p.drained():
                p.drain_at = time.monotonic() + DRAIN_WAIT
            if p.stdin is not None:
                if p.stdin in self.sel.get_map():
                    self.sel.unregister(p.stdin)
                try:
                    os.close(p.stdin)
                except OSError:
                    pass
                p.stdin = None
                if not p.terminal:
                    p.pending = bytearray()
                    self._input_room(p)
            self._maybe_exited(p)

    def _maybe_exited(self, p):
        """`p`'s end, once it is reaped and its output drained: kept until collected, or it is started again."""
        if p.reaped is None or not p.drained() or p.state not in ("running", "stopping"):
            return
        p.code, p.kill_at, p.drain_at = p.reaped, None, None
        ran = time.time() - p.started
        rule = p.spec.get("restart") or "never"
        again = not p.stopping and not self.ending and (rule == "always" or (rule == "on-failure" and p.code != 0))
        if p.replacement is not None and not self.ending:
            p.spec, p.replacement = p.replacement, None
            p.labels.update(p.spec.get("labels") or {})
            again, p.young = True, 0
            delay = 0.0
        else:
            p.young = p.young + 1 if ran < YOUNG else 0
            delay = min(RESTART_BACKOFF[1], RESTART_BACKOFF[0] * (2 ** max(0, p.young - 1))) if p.young else 0.2
        if again:
            p.state, p.restart_at = "waiting", time.monotonic() + delay
            say(f"{p.name} (pid {p.pid}) exited {p.code} after {ran:.1f}s: started again in {delay:.1f}s")
        else:
            p.state = "exited"
            if p.spec.get("restart") not in (None, "never") or not p.terminal:
                say(f"{p.name} (pid {p.pid}) exited {p.code} after {ran:.1f}s")
        self._answer_waiters(p)
        for client, rid, _ in p.exit_waiters:
            self._send(client, {"id": rid, "ok": True, "code": p.code})
        p.exit_waiters = []
        if p.stream is not None:                     # its stream closed, once what it printed has gone
            c, p.stream = p.stream, None
            c.closing = True
            self._flush(c)
        if p.spec.get("ends_all") and not again and not self.ending:
            self.why, self.ending = f"{p.name} ended, and ends everything with it", True

    def _timers(self):
        now = time.monotonic()
        for p in list(self.procs.values()):
            if p.kill_at is not None and now >= p.kill_at and p.state == "stopping":
                p.kill_at = None
                self._signal(p, signal.SIGKILL, True)
            if p.drain_at is not None and now >= p.drain_at and p.out_paused:
                p.drain_at = now + DRAIN_WAIT            # (its stream not read: what is left in its pipe waits)
            if p.drain_at is not None and now >= p.drain_at:
                p.drain_at = None                        # its process ended DRAIN_WAIT ago; what it left holds its
                for fd in (p.master, p.out):             # terminal or its pipe: its output over all the same
                    if fd is not None:
                        self._close_output(p, fd)
            if p.restart_at is not None and now >= p.restart_at and p.state == "waiting" and not self.ending:
                p.restart_at = None
                p.restarts += 1
                p.ring, p.pending = bytearray(), bytearray()
                try:
                    self._launch(p)
                    say(f"{p.name} started again (pid {p.pid})")
                except OSError as exc:
                    say(f"{p.name} could not be started again: {exc}")
                    p.state, p.code = "exited", 127
            if p.waiters:
                due = [w for w in p.waiters if w[4] is not None and now >= w[4]]
                if due:
                    p.waiters = [w for w in p.waiters if w not in due]
                    for w in due:
                        self._answer_output(p, *w[:4])
            if p.exit_waiters:
                due = [w for w in p.exit_waiters if w[2] is not None and now >= w[2]]
                if due:
                    p.exit_waiters = [w for w in p.exit_waiters if w not in due]
                    for client, rid, _ in due:
                        self._send(client, {"id": rid, "ok": True, "code": None})
        for sock, (c, rid, deadline) in list(self.connecting.items()):
            if now >= deadline:
                self._connected(sock, timed_out=True)

    # -- terminals and pipes

    def _read_output(self, p, fd):
        try:
            chunk = os.read(fd, READ_SIZE)
        except (BlockingIOError, InterruptedError):
            return
        except OSError:                              # EIO: its terminal gone
            chunk = b""
        if not chunk:
            self._close_output(p, fd)
            return
        if fd == p.out and p.streamed:               # to its stream, if one is attached; else dropped
            ends = p.out_frame.scan(chunk) if p.framed else None
            c = p.stream
            if c is not None and not c.closed:
                if not p.synced:                     # (framed: a stream attached in a message's midst starts at the
                    if not ends:                     # next message)
                        return
                    chunk, p.synced = chunk[ends[0]:], True
                    if not chunk:
                        return
                c.outbuf += chunk
                self._flush(c)
                if len(c.outbuf) > HIGH and not c.closed and p.out is not None and not p.out_paused:
                    self.sel.unregister(p.out)
                    p.out_paused = True
            return
        p.keep(chunk)
        self._answer_waiters(p)

    def _out_again(self, p):
        """`p`'s output's pipe read again (its stream caught up, or gone)."""
        if p.out_paused and p.out is not None:
            self.sel.register(p.out, selectors.EVENT_READ, ("out", p))
        p.out_paused = False

    def _close_output(self, p, fd):
        try:
            self.sel.unregister(fd)
        except (KeyError, ValueError):
            pass
        try:
            os.close(fd)
        except OSError:
            pass
        if fd == p.master:
            p.master, p.pending = None, bytearray()
        if fd == p.out:
            p.out, p.out_paused = None, False
        self._maybe_exited(p)
        self._answer_waiters(p)

    def _write_input(self, p):
        fd = p.master if p.terminal else p.stdin
        if fd is None:
            p.pending = bytearray()
            self._input_room(p)
            return
        while p.pending:
            try:
                n = os.write(fd, p.pending)
            except (BlockingIOError, InterruptedError):
                break
            except OSError:
                p.pending = bytearray()
                break
            del p.pending[:n]
        self._want_write(p, fd, bool(p.pending))
        self._input_room(p)

    def _input_room(self, p):
        """`p`'s stream read again, once what it sent has gone into its stdin (or been dropped) to LOW bytes."""
        c = p.stream
        if c is not None and c.paused and len(p.pending) <= LOW:
            c.paused = False
            self._interest(c)

    def _want_write(self, p, fd, want):
        if p.terminal:
            events = selectors.EVENT_READ | (selectors.EVENT_WRITE if want else 0)
            try:
                self.sel.modify(fd, events, ("master", p))
            except (KeyError, ValueError):
                pass
        else:
            registered = fd in self.sel.get_map()
            if want and not registered:
                self.sel.register(fd, selectors.EVENT_WRITE, ("stdin_pipe", p))
            elif not want and registered:
                self.sel.unregister(fd)

    def _answer_waiters(self, p):
        if not p.waiters:
            return
        ready = [w for w in p.waiters if w[2] < p.end or p.code is not None or w[2] > p.end]
        if ready:
            p.waiters = [w for w in p.waiters if w not in ready]
            for w in ready:
                self._answer_output(p, *w[:4])

    def _answer_output(self, p, client, rid, after, most):
        start = p.end - len(p.ring)
        reset = after < start or after > p.end
        data = bytes(p.ring) if reset else bytes(p.ring[after - start:])
        if len(data) > most:
            data = data[:most]
        begin = start if reset else after
        self._send(client, {"id": rid, "ok": True, "start": begin, "end": begin + len(data), "reset": reset,
                            "code": p.code if begin + len(data) >= p.end else None, "seq": p.end}, data)

    # -- clients

    def _accept(self):
        while True:
            try:
                sock, _ = self.listener.accept()
            except (BlockingIOError, InterruptedError):
                return
            except OSError:
                return
            sock.setblocking(False)
            c = Client(sock)
            self.clients.append(c)
            self.sel.register(sock, selectors.EVENT_READ, ("client", c))

    def _drop(self, c):
        if c.closed:
            return
        c.closed = True
        try:
            self.sel.unregister(c.sock)
        except (KeyError, ValueError):
            pass
        try:
            c.sock.close()
        except OSError:
            pass
        for fd in c.fds:
            try:
                os.close(fd)
            except OSError:
                pass
        if c in self.clients:
            self.clients.remove(c)
        self._unpark(c)
        if c.peer is not None:
            peer, c.peer = c.peer, None
            try:
                self.sel.unregister(peer.sock)
            except (KeyError, ValueError):
                pass
            try:
                peer.sock.close()
            except OSError:
                pass
        for sock, (who, _, _) in list(self.connecting.items()):
            if who is c:
                del self.connecting[sock]
                try:
                    self.sel.unregister(sock)
                except (KeyError, ValueError):
                    pass
                sock.close()
        p = c.proc
        if p is not None and p.stream is c:          # its process runs on, its output dropped until another comes
            p.stream = None
            self._out_again(p)

    def _unpark(self, c):
        """`c`'s parked requests forgotten (it is gone, or its connection is a stream now)."""
        for p in self.procs.values():
            p.waiters = [w for w in p.waiters if w[0] is not c]
            p.exit_waiters = [w for w in p.exit_waiters if w[0] is not c]

    def _interest(self, c):
        """What `c`'s socket is watched for: reading, unless it is paused or has closed its end; writing, while what
        it is sent waits."""
        if c.closed:
            return
        events = (0 if c.paused or c.eof else selectors.EVENT_READ) | (selectors.EVENT_WRITE if c.outbuf else 0)
        self._watch(c.sock, events, ("client", c))

    def _watch(self, sock, events, data):
        try:
            known = sock in self.sel.get_map()
        except (KeyError, ValueError):
            return
        if events and known:
            self.sel.modify(sock, events, data)
        elif events:
            self.sel.register(sock, events, data)
        elif known:
            self.sel.unregister(sock)

    def _read_client(self, c):
        try:
            data, fds, _, _ = socket.recv_fds(c.sock, READ_SIZE, 16)
        except (BlockingIOError, InterruptedError):
            return
        except OSError:
            data, fds = b"", []
        c.fds += fds
        if not data:
            if c.mode == "connect" and c.peer is not None and c.peer.outbuf:
                c.eof = True                             # what it sent goes on to its peer first
                self._interest(c)
                return
            self._drop(c)
            return
        if c.mode == "requests":
            c.inbuf += data
            self._requests(c)
        else:
            self._raw_in(c, data)

    def _requests(self, c):
        """`c`'s requests read from what it sent, each handled in turn -- until its connection turns into a stream:
        what it sent after that request is the stream's."""
        while not c.closed and c.mode == "requests":
            if c.need is not None:
                request, n = c.need
                if len(c.inbuf) < n:
                    return
                raw = bytes(c.inbuf[:n])
                del c.inbuf[:n]
                c.need = None
                self._handle(c, request, raw)
                continue
            at = c.inbuf.find(b"\n")
            if at < 0:
                if len(c.inbuf) > 16 * 1024 * 1024:
                    self._drop(c)
                return
            line = bytes(c.inbuf[:at])
            del c.inbuf[:at + 1]
            try:
                request = json.loads(line)
                if not isinstance(request, dict):
                    raise ValueError("not an object")
            except ValueError as exc:
                self._send(c, {"id": None, "error": f"not a request: {exc}"})
                continue
            n = int(request.get("bytes") or 0)
            if n:
                c.need = (request, n)
                continue
            self._handle(c, request, b"")
        if not c.closed and c.mode in ("stream", "connect") and c.inbuf:
            rest, c.inbuf = bytes(c.inbuf), bytearray()
            self._raw_in(c, rest)

    def _raw_in(self, c, data):
        """What a stream's client sent: to its process's stdin (dropped where it has none), or its peer; kept for
        its peer while its `connect` waits. Its connection not read while HIGH bytes of it wait."""
        if c.mode == "stream":
            p = c.proc
            if p is None or p.stdin is None or p.state not in ("running", "stopping"):
                return
            if c.in_frame is not None:               # framed: a message passed on once it is whole
                ends = c.in_frame.scan(data)
                base = len(c.partial)
                c.partial += data
                if ends:
                    cut = base + ends[-1]
                    data = bytes(c.partial[:cut])
                    del c.partial[:cut]
                else:
                    data = b""
                if len(c.partial) > FRAME_MOST:
                    self._drop(c)                    # (no message is that long)
                    return
            p.pending += data
            self._write_input(p)
            waiting = len(p.pending)
        elif c.mode == "connect":
            if c.peer is None:
                return
            c.peer.outbuf += data
            self._flush_peer(c)
            waiting = len(c.peer.outbuf) if c.peer is not None else 0
        else:                                            # "pending"
            c.inbuf += data
            waiting = len(c.inbuf)
        if waiting > HIGH and not c.closed and not c.paused:
            c.paused = True
            self._interest(c)

    def _send(self, c, answer, data=b""):
        if c.closed:
            return
        if data:
            answer = dict(answer, bytes=len(data))
        c.outbuf += json.dumps(answer, separators=(",", ":")).encode() + b"\n" + data
        self._flush(c)

    def _flush(self, c):
        while c.outbuf:
            try:
                n = c.sock.send(c.outbuf)
            except (BlockingIOError, InterruptedError):
                break
            except OSError:
                self._drop(c)
                return
            del c.outbuf[:n]
        if c.closing and not c.outbuf:
            self._drop(c)
            return
        if len(c.outbuf) <= LOW:                          # what fills it read again
            if c.mode == "stream" and c.proc is not None and c.proc.stream is c and c.proc.out_paused:
                self._out_again(c.proc)
            elif c.mode == "connect" and c.peer is not None and c.peer.paused:
                c.peer.paused = False
                self._interest_peer(c)
        self._interest(c)

    # -- a `connect`'s peer

    def _interest_peer(self, c):
        peer = c.peer
        if peer is None:
            return
        events = (0 if peer.paused or peer.eof else selectors.EVENT_READ) | \
            (selectors.EVENT_WRITE if peer.outbuf else 0)
        self._watch(peer.sock, events, ("peer", c))

    def _read_peer(self, c):
        peer = c.peer
        try:
            data = peer.sock.recv(READ_SIZE)
        except (BlockingIOError, InterruptedError):
            return
        except OSError:
            data = b""
        if not data:                                     # its end closed: its client closed once it has it all
            peer.eof = True
            if c.outbuf:
                c.closing = True
                self._interest_peer(c)
            else:
                self._drop(c)
            return
        c.outbuf += data
        self._flush(c)
        if len(c.outbuf) > HIGH and not c.closed and c.peer is not None:
            peer.paused = True
            self._interest_peer(c)

    def _flush_peer(self, c):
        peer = c.peer
        while peer.outbuf:
            try:
                n = peer.sock.send(peer.outbuf)
            except (BlockingIOError, InterruptedError):
                break
            except OSError:
                self._drop(c)
                return
            del peer.outbuf[:n]
        if c.eof and not peer.outbuf:                    # its client had closed: all it sent has gone on
            self._drop(c)
            return
        if c.paused and len(peer.outbuf) <= LOW:
            c.paused = False
            self._interest(c)
        self._interest_peer(c)

    def _connected(self, sock, timed_out=False):
        """A `connect` waited for: answered, connected or not."""
        c, rid, _ = self.connecting.pop(sock)
        try:
            self.sel.unregister(sock)
        except (KeyError, ValueError):
            pass
        err = errno.ETIMEDOUT if timed_out else sock.getsockopt(socket.SOL_SOCKET, socket.SO_ERROR)
        if err:
            sock.close()
            c.mode = "requests"                          # (what it sent meanwhile: requests after all)
            self._send(c, {"id": rid, "error": f"connect: {os.strerror(err)}"})
            if c.paused:
                c.paused = False
                self._interest(c)
            self._requests(c)
            return
        self._send(c, {"id": rid, "ok": True})
        self._switch(c, "connect", sock)

    def _switch(self, c, kind, what):
        """`c`'s connection, its answer sent, turned into a stream: its process's stdin and stdout, or its peer."""
        self._unpark(c)
        c.mode = kind
        if kind == "stream":
            p = what
            old, p.stream, c.proc = p.stream, c, p
            if old is not None and old is not c:
                self._drop(old)                          # (a new stream replaces the one before: the message it was
            #                                              sending, not whole, dropped with it)
            if p.framed:
                c.in_frame, p.synced = Framing(), p.out_frame.between
            self._out_again(p)
        else:
            c.peer = Peer(what)
            if c.inbuf:                                  # what it sent while its connect waited
                c.peer.outbuf += c.inbuf
                c.inbuf = bytearray()
            self._interest_peer(c)
            if c.peer.outbuf:
                self._flush_peer(c)
        if c.paused:
            c.paused = False
            self._interest(c)

    def _handle(self, c, request, raw):
        rid, op = request.get("id"), request.get("op")
        fds = []
        if op == "start":
            n = len(request.get("spec", {}).get("fds") or [])
            fds, c.fds = c.fds[:n], c.fds[n:]
        try:
            if op == "hello":
                answer = self._hello(c, request)
            elif c.name is None:
                raise Refused("say hello first, with a token")
            else:
                answer = getattr(self, "op_" + str(op), None)
                if answer is None:
                    raise Refused(f"no op {op!r}")
                answer = answer(c, request, raw, fds) if op == "start" else answer(c, request, raw)
        except Refused as exc:
            answer = {"error": str(exc)}
        except (OSError, ValueError, KeyError, TypeError) as exc:
            answer = {"error": f"{type(exc).__name__}: {exc}"}
        finally:
            for fd in fds:
                try:
                    os.close(fd)                         # (the child has its own copies)
                except OSError:
                    pass
        switch, c.switch = c.switch, None
        if answer is None:                               # parked: answered later
            return
        data = answer.pop("_bytes", b"") if isinstance(answer, dict) else b""
        self._send(c, {"id": rid, **({"ok": True} if "error" not in answer else {}), **answer}, data)
        if switch is not None and "error" not in answer and not c.closed:
            self._switch(c, *switch)

    def _hello(self, c, request):
        token = str(request.get("token") or "")
        acting = request.get("as")
        if token and secrets.compare_digest(token, self.owner_token):
            if acting is None:
                c.name, c.may_connect = "owner", True
            else:
                if not isinstance(acting, str) or not acting or acting == "owner":
                    raise Refused("hello's `as`: a client's name (not \"owner\")")
                c.name, c.may_connect = acting, request.get("connect") is True
        else:
            p = next((p for p in self.procs.values() if p.token and secrets.compare_digest(token, p.token)), None)
            if p is None:
                raise Refused("not a token of this supervisor's")
            if acting is not None:
                raise Refused("only the owner says hello as another client")
            c.name, c.may_connect = p.name, p.spec.get("connect") is True
        return {"client": c.name, "pid": os.getpid(), "protocol": PROTOCOL, "home": self.home, "copy": self.copy}

    def _mine(self, c, name):
        p = self.procs.get(str(name))
        if p is None or (c.name != "owner" and p.owner != c.name):
            raise Refused(f"no process {name!r}")
        return p

    # -- the ops (module doc)

    def op_ping(self, c, request, raw):
        return {"pid": os.getpid()}

    def op_start(self, c, request, raw, fds):
        if self.ending:
            raise Refused("the supervisor is ending")
        spec = dict(request.get("spec") or {})
        if not spec.get("argv") or not isinstance(spec["argv"], list):
            raise Refused("a spec's argv: a list")
        if len(fds) != len(spec.get("fds") or []):
            raise Refused(f"the spec names {len(spec.get('fds') or [])} descriptors; {len(fds)} came with it")
        if spec.get("connect") and not c.may_connect:
            raise Refused("`connect: true` is given only by a client that may connect itself")
        if spec.get("output") == "stream" and spec.get("terminal"):
            raise Refused("a terminal's output is its terminal, not a stream")
        if spec.get("framing") not in (None, "messages") or (spec.get("framing") and spec.get("output") != "stream"):
            raise Refused("framing: \"messages\", and only for output \"stream\"")
        name = self._name(spec)
        old = self.procs.get(name)
        if old is not None:
            if old.state in ("running", "stopping", "waiting"):
                raise Refused(f"{name} runs already (pid {old.pid})")
            del self.procs[name]
        p = Proc(name, spec, c.name)
        self.procs[name] = p
        try:
            self._launch(p, fds)
        except OSError:
            del self.procs[name]
            raise
        return {"name": name, "pid": p.pid, "seq": p.end}

    def op_list(self, c, request, raw):
        return {"processes": [p.listed() for p in self.procs.values() if c.name == "owner" or p.owner == c.name]}

    def op_output(self, c, request, raw):
        p = self._mine(c, request.get("name"))
        after = int(request.get("after") or 0)
        most = max(1, min(int(request.get("max") or MAX_ANSWER), MAX_ANSWER))
        wait = float(request.get("wait") or 0)
        if after == p.end and p.code is None and wait > 0:
            p.waiters.append((c, request.get("id"), after, most, time.monotonic() + wait))
            return None
        self._answer_output(p, c, request.get("id"), after, most)
        return None

    def op_input(self, c, request, raw):
        p = self._mine(c, request.get("name"))
        if p.framed and raw:
            ends = Framing().scan(raw)
            if not ends or ends[-1] != len(raw):
                raise Refused(f"{p.name} is framed: its input whole messages")
        fd = p.master if p.terminal else p.stdin
        if fd is None or p.state not in ("running", "stopping"):
            raise Refused("its terminal is gone" if p.terminal else "its input is closed")
        p.pending += raw
        self._write_input(p)
        return {}

    def op_close_input(self, c, request, raw):
        p = self._mine(c, request.get("name"))
        if p.terminal:
            raise Refused("a terminal's input is not closed: hang it up")
        if p.stdin is not None:
            if p.pending:
                self._write_input(p)
            if p.stdin in self.sel.get_map():
                self.sel.unregister(p.stdin)
            try:
                os.close(p.stdin)
            except OSError:
                pass
            p.stdin, p.pending = None, bytearray()
        return {}

    def op_resize(self, c, request, raw):
        p = self._mine(c, request.get("name"))
        if p.master is None:
            raise Refused("its terminal is gone")
        cols, rows = int(request["cols"]), int(request["rows"])
        ptys.resize(p.master, cols, rows)
        p.cols, p.rows = cols, rows
        return {}

    def op_size(self, c, request, raw):
        p = self._mine(c, request.get("name"))
        if p.master is None:
            raise Refused("its terminal is gone")
        cols, rows = ptys.size_of(p.master)
        return {"cols": cols, "rows": rows}

    def op_signal(self, c, request, raw):
        p = self._mine(c, request.get("name"))
        sig = SIGNALS.get(str(request.get("signal") or "").upper().removeprefix("SIG"))
        if sig is None:
            raise Refused(f"no signal {request.get('signal')!r}")
        self._signal(p, sig, request.get("group", True) is not False)
        return {}

    def op_label(self, c, request, raw):
        p = self._mine(c, request.get("name"))
        p.labels.update(request.get("labels") or {})
        return {}

    def op_stop(self, c, request, raw):
        p = self._mine(c, request.get("name"))
        p.replacement = None
        self._stop(p, float(request.get("wait") or p.spec.get("stop_wait") or STOP_WAIT))
        return {}

    def op_wait(self, c, request, raw):
        p = self._mine(c, request.get("name"))
        if p.state == "exited":
            return {"code": p.code}
        timeout = request.get("timeout")
        p.exit_waiters.append((c, request.get("id"), time.monotonic() + float(timeout) if timeout else None))
        return None

    def op_restart(self, c, request, raw):
        p = self._mine(c, request.get("name"))
        spec = dict(request.get("spec") or p.spec)
        spec["name"] = p.name
        if p.state in ("running", "stopping"):
            p.replacement = spec
            if p.state == "running":
                p.state = "stopping"
                name = spec.get("stop_signal") or p.spec.get("stop_signal") or ("HUP" if p.terminal else "TERM")
                self._signal(p, SIGNALS.get(name, signal.SIGTERM), True)
                p.kill_at = time.monotonic() + float(p.spec.get("stop_wait") or STOP_WAIT)
            return {"pid": p.pid}
        p.spec, p.state, p.restart_at, p.young = spec, "waiting", time.monotonic(), 0
        p.labels.update(spec.get("labels") or {})
        return {"pid": p.pid}

    def op_collect(self, c, request, raw):
        p = self._mine(c, request.get("name"))
        if p.state != "exited":
            raise Refused(f"{p.name} has not exited")
        del self.procs[p.name]
        return {"code": p.code}

    def op_shutdown(self, c, request, raw):
        if c.name != "owner":
            raise Refused("only the owner ends the supervisor")
        if not self.ending:
            self.why, self.ending = f"asked by {c.name}", True
        return {}

    def op_whois(self, c, request, raw):
        if c.name != "owner":
            raise Refused("only the owner asks whose a token is")
        token = str(request.get("token") or "")
        if token and secrets.compare_digest(token, self.owner_token):
            return {"client": "owner", "connect": True}
        p = next((p for p in self.procs.values() if token and p.token and secrets.compare_digest(token, p.token)),
                 None)
        return {"client": p.name if p is not None else None, "connect": p is not None and p.spec.get("connect") is True}

    def op_stream(self, c, request, raw):
        p = self._mine(c, request.get("name"))
        if not p.streamed:
            raise Refused(f"{p.name}'s output is not a stream (its spec's output: \"stream\")")
        if p.state not in ("running", "stopping") or p.out is None:
            raise Refused(f"{p.name} is not running")
        c.switch = ("stream", p)
        return {"pid": p.pid}

    def op_connect(self, c, request, raw):
        if not c.may_connect:
            raise Refused("this client may not connect (the owner may, and a client whose spec said `connect: true`)")
        port, path = request.get("port"), request.get("path")
        if (port is None) == (path is None):
            raise Refused("connect: a port, or a path")
        if port is not None:
            port = int(port)
            if not 0 < port < 65536:
                raise Refused(f"connect: no port {port}")
            sock, where = socket.socket(socket.AF_INET, socket.SOCK_STREAM), ("127.0.0.1", port)
        else:
            sock, where = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM), str(path)
        sock.setblocking(False)
        try:
            err = sock.connect_ex(where)
        except OSError as exc:
            sock.close()
            raise Refused(f"connect to {where}: {exc.strerror or exc}") from None
        if err == 0:
            c.switch = ("connect", sock)
            return {}
        if err in (errno.EINPROGRESS, errno.EALREADY) or (port is not None and err == errno.EWOULDBLOCK):
            c.mode = "pending"                           # answered once connected (`_connected`)
            self.connecting[sock] = (c, request.get("id"), time.monotonic() + CONNECT_WAIT)
            self.sel.register(sock, selectors.EVENT_WRITE, ("connecting", sock))
            return None
        sock.close()
        raise Refused(f"connect to {where}: {os.strerror(err)}")


def _locked(path):
    fd = os.open(path, os.O_RDWR | os.O_CREAT, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        os.close(fd)
        return None
    return fd


def main(argv=None):
    ap = argparse.ArgumentParser(prog="supervisor.py", description="The supervisor of a Lighthouse home (its doc).")
    ap.add_argument("--home", required=True, help="Lighthouse's home")
    ap.add_argument("--watch-stdin", action="store_true", help="end once standard input closes (a test's)")
    ap.add_argument("--owner-token-file", help="its owner's token, read from this file (else one made anew)")
    args = ap.parse_args(argv)
    home = os.path.abspath(os.path.expanduser(args.home))
    if not os.path.isdir(home):
        print(f"supervisor: no home at {home}", file=sys.stderr)
        return 2
    token = None
    if args.owner_token_file:
        try:
            with open(args.owner_token_file, encoding="utf-8") as fh:
                token = fh.read().strip()
        except OSError as exc:
            print(f"supervisor: its owner's token: {exc}", file=sys.stderr)
            return 2
        if len(token) < 16 or any(ch.isspace() for ch in token):
            print(f"supervisor: no token in {args.owner_token_file} (16 characters at least, no spaces)",
                  file=sys.stderr)
            return 2
    run_dir = os.path.join(home, RUN)
    os.makedirs(run_dir, mode=0o700, exist_ok=True)
    lock = _locked(os.path.join(run_dir, LOCK))
    if lock is None:
        print(f"supervisor: one runs already for {home}", file=sys.stderr)
        return 3
    sup = Supervisor(home, watch_stdin=args.watch_stdin, owner_token=token)
    try:
        sup.start()
        sup.loop()
    finally:
        fcntl.flock(lock, fcntl.LOCK_UN)
        os.close(lock)
    return 0


if __name__ == "__main__":
    sys.exit(main())
