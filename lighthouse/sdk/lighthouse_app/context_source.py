"""A CONTEXT SOURCE (protocol 1.5; DESIGN.md "Steps 16-21", 3.6): an app's part that the agent layer asks before each
model call of a group it is on, and that may be handed what agents do as it is stored. It has no panel; the agent
layer runs it -- its process the supervisor's, started and kept running by the agent service -- and is its host:

    [context_source]                         its manifest's table (lighthouse_interface.manifest's ContextSourceDef)
    entry       = "mine.source:Mine"         a ContextSource subclass, "module:Class" in the app's folder
    outputs     = ["environment_update"]     the event types it puts in (`context`: they reach agents' context)
    before_call = true                       asked before each context build that has a conversation
    texts       = true                       given what the conversation's raw part says (needs `transcript`)
    watches     = ["tool_call"]              handed these types as they are stored (needs `reads`)
    default     = "on"                       on in every group unless turned off (first party only)

Written as

    from lighthouse_app.context_source import ContextSource, run

    class Mine(ContextSource):
        def before_call(self, call):         # call.group, .agent, .conversation, .folder, .since, .texts, .reset
            return [...]                     # events: {"type", "id", "payload", "text"?, "properties"?}
        def watched(self, events):           # the `watches` types, in batches, oldest first
            self.lighthouse.events.insert([...])

    if __name__ == "__main__":
        run(Mine)

and started by its host as `python -m lighthouse_app.context_source --folder <app> --entry <module:Class> --socket <path>
--name <app>`, its token in LIGHTHOUSE_SOURCE_TOKEN, its data folder in LIGHTHOUSE_SOURCE_DATA.

HOW IT IS ASKED (the host's rules, lighthouse/agents/context/sources/): for every read with a conversation; `since` is when
its answer for that conversation was last stored (None the first time); with `texts`, what is new in that
conversation's raw part since its last ask -- the whole raw part (`reset`) on the first ask and whenever the part was
rebuilt (a compaction, a build, a message taken back). All of a group's sources are waited for together up to 200 ms; one
that was late is asked without waiting until it answers in time again, its answer stored for the next call. An answer is
stored only with the types it declares (`outputs`); its events belong to the group (no channel) unless they name one.
An error is skipped and never fails a call; three crashes in a minute turn it off.

THE WIRE: it serves a Unix socket; each message a line of JSON, requests side by side, each {"id", "op"} answered by id
with {"id", "ok": true, ...} or {"id", "error"}. A connection's first request is `hello {token, role, protocol}` ->
{name, protocol, after}: role "ask" (a context server's worker: `before_call {call}` -> {events}) or "host" (the agent
service: `watched {events}` -> {}, `ping`, `stop`; and on the same connection the source asks its host, its ids
"s<n>": `events.insert {events, group}` -> {rows}, `events.query {...}` -> the log's page, `log {text}`). `after`:
{database: the newest row of the watched types it has taken} (kept in its data folder), for the host to hand it what
came after.

Standard library only."""

import argparse
import importlib
import json
import os
import queue
import socket
import sys
import threading
import time
import traceback
from typing import Any, Callable, Dict, List, Optional

PROTOCOL = "1.5"
TOKEN_ENV, DATA_ENV, NAME_ENV = "LIGHTHOUSE_SOURCE_TOKEN", "LIGHTHOUSE_SOURCE_DATA", "LIGHTHOUSE_SOURCE_NAME"
MARK_FILE = "watched.json"          # in its data folder: the newest watched row it has taken ({"after": row})
HOST_WAIT = 30.0                    # seconds a request to the host waits for its answer
QUEUED = 10_000                     # inserts kept while no host is connected; past it the oldest are dropped
LINE_MAX = 64 << 20                 # the longest line read


class NeedReset(Exception):
    """What `before_call` raises when it is told what is new since an ask it knows nothing of (it started again since):
    nothing is stored, and the next ask tells it the conversation's whole raw part (`reset`), from the same `since`."""


class Call:
    """What a context source is asked before a model call (`before_call`)."""

    def __init__(self, d: dict):
        self.group: str = str(d.get("group") or "")
        self.agent: str = str(d.get("agent") or "")                  # the conversation's channel, "" for none
        self.conversation: Dict[str, Any] = dict(d.get("conversation") or {})   # its identifying properties
        self.folder: str = str(d.get("cwd") or "")                   # where the call runs (its cwd), "" not known
        self.since: Optional[float] = d.get("since")                 # its answer last stored, None: never
        self.texts: Optional[List[str]] = d.get("texts")             # with `texts`: what is new in the raw part
        self.reset: bool = bool(d.get("reset"))                      # `texts` is the whole raw part
        self.asked: float = float(d.get("asked") or time.time())     # when the host asked
        self.mark: str = str(d.get("mark") or "")                    # which mark it answers for (the host's)

    def __repr__(self) -> str:
        return (f"Call(group={self.group!r}, agent={self.agent!r}, folder={self.folder!r}, since={self.since!r}, "
                f"reset={self.reset}, texts={len(self.texts) if self.texts is not None else None})")


class Events:
    """`lighthouse.events`: what the source puts in the log, and reads of it -- through its host, which checks them."""

    def __init__(self, server: "_Server"):
        self._server = server

    def insert(self, events: List[dict], group: str, wait: bool = False) -> Optional[dict]:
        """`events` stored in `group`'s log, after the host's check (types the source declares; a group it is on; an
        event naming an agent (its `channel` property), one of that group). Not waited for unless `wait`: kept and sent
        while no host is connected (QUEUED at most)."""
        return self._server.to_host("events.insert", {"events": list(events), "group": group}, wait=wait)

    def query(self, **ask) -> dict:
        """A page of the log, as the host answers it (needs a host connected)."""
        return self._server.to_host("events.query", ask, wait=True) or {}


class Host:
    """`self.lighthouse`: what the source's host gives it."""

    def __init__(self, server: "_Server", name: str, data: str):
        self.name, self.data = name, data
        self.events = Events(server)
        self._server = server

    def log(self, text: str) -> None:
        """A line in the source's log (its standard error, which the supervisor keeps)."""
        print(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {self.name}: {text}", file=sys.stderr, flush=True)


class ContextSource:
    """A context source (module doc): override what it does."""

    lighthouse: Host

    def started(self) -> None:
        """Once, before it is asked anything: its host's `lighthouse` set."""

    def before_call(self, call: Call) -> List[dict]:
        """The events to store before the call's context is built."""
        return []

    def watched(self, events: List[dict]) -> None:
        """Events of its `watches` types as they were stored, oldest first."""

    def stopping(self) -> None:
        """Its process is ending."""


class _Conn:
    """One connection: lines of JSON each way, requests from either side answered by id."""

    def __init__(self, sock: socket.socket):
        self.sock = sock
        self.reader = sock.makefile("rb")
        self.lock = threading.Lock()
        self.closed = False

    def send(self, msg: dict) -> bool:
        data = (json.dumps(msg, ensure_ascii=False, default=str) + "\n").encode("utf-8")
        with self.lock:
            if self.closed:
                return False
            try:
                self.sock.sendall(data)
                return True
            except OSError:
                self.closed = True
                return False

    def read(self) -> Optional[dict]:
        try:
            line = self.reader.readline(LINE_MAX)
        except (OSError, ValueError):
            return None
        if not line:
            return None
        try:
            msg = json.loads(line)
        except ValueError:
            return {}
        return msg if isinstance(msg, dict) else {}

    def close(self) -> None:
        with self.lock:
            self.closed = True
        for x in (self.reader, self.sock):
            try:
                x.close()
            except OSError:
                pass


class _Server:
    """The source's process: its socket served, each connection in a thread of its own; the host's connection kept
    for the source's own requests up it; watched batches taken in order by one thread."""

    def __init__(self, source: ContextSource, name: str, path: str, token: str, data: str):
        self.source, self.name, self.path, self.token, self.data = source, name, path, token, data
        self.host: Optional[_Conn] = None
        self.host_lock = threading.Condition()
        self.pending: Dict[str, dict] = {}            # the source's requests up the host's connection, by id
        self.queued: List[dict] = []                  # inserts made while no host was connected
        self.n = 0
        self.watch_q: "queue.Queue" = queue.Queue()
        self.stopped = threading.Event()
        source.lighthouse = Host(self, name, data)

    # -- the mark of what it has taken

    def after(self) -> Dict[str, int]:
        """{database: the newest watched row of it taken}."""
        try:
            with open(os.path.join(self.data, MARK_FILE)) as fh:
                got = json.load(fh).get("after")
            return {k: v for k, v in got.items() if isinstance(v, int)} if isinstance(got, dict) else {}
        except (OSError, ValueError, AttributeError):
            return {}

    def taken(self, events: List[dict]) -> None:
        mark = self.after()
        for e in events:
            if isinstance(e.get("row"), int) and isinstance(e.get("db"), str):
                mark[e["db"]] = max(mark.get(e["db"], 0), e["row"])
        path = os.path.join(self.data, MARK_FILE)
        try:
            os.makedirs(self.data, exist_ok=True)
            with open(path + ".tmp", "w") as fh:
                json.dump({"after": mark}, fh)
            os.replace(path + ".tmp", path)
        except OSError:
            pass

    # -- up to the host

    def to_host(self, op: str, args: dict, wait: bool) -> Optional[dict]:
        with self.host_lock:
            self.n += 1
            rid = f"s{self.n}"
            msg = {"id": rid, "op": op, **args}
            host = self.host
            if host is None or host.closed:
                if not wait and op == "events.insert":
                    self.queued.append(msg)
                    del self.queued[:-QUEUED]
                    return None
                if not wait:
                    return None
                raise ConnectionError("no host connected")
            slot = {"event": threading.Event(), "answer": None}
            if wait:
                self.pending[rid] = slot
        if not host.send(msg):
            if not wait and op == "events.insert":
                with self.host_lock:
                    self.queued.append(msg)
            if wait:
                raise ConnectionError("the host's connection ended")
            return None
        if not wait:
            return None
        if not slot["event"].wait(HOST_WAIT):
            with self.host_lock:
                self.pending.pop(rid, None)
            raise TimeoutError(f"{op}: no answer from the host in {HOST_WAIT:.0f} s")
        got = slot["answer"] or {}
        if "error" in got:
            raise RuntimeError(got["error"])
        return got

    def _hosted(self, conn: _Conn) -> None:
        """A host connected: what was queued meanwhile sent, in order."""
        with self.host_lock:
            old, self.host = self.host, conn
            queued, self.queued = self.queued, []
        if old is not None and old is not conn:
            old.close()
        for msg in queued:
            conn.send(msg)

    # -- serving

    def serve(self) -> None:
        os.makedirs(os.path.dirname(self.path) or ".", mode=0o700, exist_ok=True)
        try:
            os.unlink(self.path)
        except FileNotFoundError:
            pass
        lst = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        lst.bind(self.path)                         # (no umask about it: the process's own, which its other threads'
        os.chmod(self.path, 0o600)                  # files and folders take meanwhile; its folder is the owner's)
        lst.listen(64)
        lst.settimeout(1.0)
        threading.Thread(target=self._watching, name="source-watched", daemon=True).start()
        self.source.lighthouse.log(f"serving {self.path} (protocol {PROTOCOL})")
        try:
            while not self.stopped.is_set():
                if not os.path.exists(self.path):              # its socket unlinked: its host is gone for good
                    break
                try:
                    sock, _ = lst.accept()
                except socket.timeout:
                    continue
                except OSError:
                    break
                threading.Thread(target=self._connection, args=(_Conn(sock),), daemon=True).start()
        finally:
            lst.close()
            try:
                self.source.stopping()
            except Exception:  # noqa: BLE001
                traceback.print_exc()

    def _connection(self, conn: _Conn) -> None:
        hello = conn.read()
        if not hello or hello.get("op") != "hello" or hello.get("token") != self.token:
            conn.send({"id": (hello or {}).get("id"), "error": "refused: no hello with this source's token"})
            conn.close()
            return
        role = hello.get("role")
        conn.send({"id": hello.get("id"), "ok": True, "name": self.name, "protocol": PROTOCOL, "after": self.after()})
        if role == "host":
            self._hosted(conn)
        try:
            while True:
                msg = conn.read()
                if msg is None:
                    break
                rid = msg.get("id")
                if isinstance(rid, str) and rid.startswith("s") and "op" not in msg:     # an answer to the source
                    with self.host_lock:
                        slot = self.pending.pop(rid, None)
                    if slot is not None:
                        slot["answer"] = msg
                        slot["event"].set()
                    continue
                self._answer(conn, role, msg)
        finally:
            conn.close()
            with self.host_lock:
                if self.host is conn:
                    self.host = None
                    for slot in self.pending.values():
                        slot["answer"] = {"error": "the host's connection ended"}
                        slot["event"].set()
                    self.pending.clear()

    def _answer(self, conn: _Conn, role: Optional[str], msg: dict) -> None:
        rid, op = msg.get("id"), msg.get("op")
        try:
            if op == "ping":
                out: dict = {"pid": os.getpid()}
            elif op == "before_call" and role == "ask":
                try:
                    got = self.source.before_call(Call(msg.get("call") or {}))
                    out = {"events": [e for e in (got or []) if isinstance(e, dict)]}
                except NeedReset:
                    out = {"events": [], "reset": True}
            elif op == "watched" and role == "host":
                events = [e for e in msg.get("events") or [] if isinstance(e, dict)]
                self.watch_q.put(events)
                out = {"taken": len(events)}
            elif op == "stop" and role == "host":
                self.stopped.set()
                out = {}
            else:
                conn.send({"id": rid, "error": f"unknown op {op!r} for a {role} connection"})
                return
        except Exception as exc:  # noqa: BLE001 - an answer's trouble is its own, said to the asker
            self.source.lighthouse.log(f"{op} failed: {exc!r}\n{traceback.format_exc()}")
            conn.send({"id": rid, "error": f"{type(exc).__name__}: {exc}"})
            return
        conn.send({"id": rid, "ok": True, **out})

    def _watching(self) -> None:
        while not self.stopped.is_set():
            try:
                events = self.watch_q.get(timeout=1.0)
            except queue.Empty:
                continue
            try:
                self.source.watched(events)
            except Exception as exc:  # noqa: BLE001
                self.source.lighthouse.log(f"watched failed: {exc!r}\n{traceback.format_exc()}")
            self.taken(events)


def run(cls: Callable[[], ContextSource], argv: Optional[List[str]] = None) -> int:
    """Serve the source `cls` makes, as its host started it (module doc)."""
    p = argparse.ArgumentParser(prog="lighthouse_app.context_source")
    p.add_argument("--socket", required=True)
    p.add_argument("--name", default=os.environ.get(NAME_ENV, "source"))
    p.add_argument("--folder", default="")
    p.add_argument("--entry", default="")
    a, _ = p.parse_known_args(argv)
    token = os.environ.get(TOKEN_ENV, "")
    data = os.environ.get(DATA_ENV) or os.path.join(os.getcwd(), "data")
    server = _Server(cls(), a.name, a.socket, token, data)
    try:
        server.source.started()
    except Exception:  # noqa: BLE001
        traceback.print_exc()
        return 1
    server.serve()
    return 0


def load(folder: str, entry: str) -> Callable[[], ContextSource]:
    """The class "module:Class" names, imported from the app's folder."""
    module, _, name = entry.partition(":")
    if not module or not name:
        raise ValueError(f"entry {entry!r} is not module:Class")
    if folder and folder not in sys.path:
        sys.path.insert(0, folder)
    cls = getattr(importlib.import_module(module), name)
    if not (isinstance(cls, type) and issubclass(cls, ContextSource)):
        raise TypeError(f"{entry} is not a ContextSource")
    return cls


def main(argv: Optional[List[str]] = None) -> int:
    p = argparse.ArgumentParser(prog="lighthouse_app.context_source")
    p.add_argument("--folder", required=True)
    p.add_argument("--entry", required=True)
    a, _ = p.parse_known_args(argv)
    return run(load(a.folder, a.entry), argv)


if __name__ == "__main__":                      # run with -m: this file is __main__, the app's class subclasses the
    from lighthouse_app.context_source import main as _main    # module's own ContextSource, so that one runs it
    sys.exit(_main())
