"""The copy service (DESIGN.md, step 45, R3): on a Lighthouse instance on another machine, copies of the server's
databases in its data folder -- kept current from the server, read here -- and that folder's database and log
sockets answered as the server's are: a read on the copies, a write forwarded to the server and answered once its copy
here has it. Every client -- the platform's, the agent service's, the context service's -- is the one it is beside the
server: only what answers on those sockets differs. Standard library, lighthouse.core and lighthouse.utils alone.

    python -P -m lighthouse.core.db.copy --home <the instance's home> [--parent PID]

WHERE. The instance's data folder (its data.json's) is a copy's: its role.json {"role": "copy", "server": the server's
folder there, "copy": this copy's id in the server's copies.json} (`mark`, `role`). The server is reached over the
link the server keeps to this machine (step 45, R1): its database service at run/upstream/db.sock, its log service at
run/upstream/log.sock (core/home.py's upstream_db_socket, upstream_log_socket). A path is the copy's here and the
server's there (`Upstream.there`, `here`): <data>/agents/agents.db is <server>/agents/agents.db.

THE COPIES (`Copy`, one a database: log.db, lighthouse.db, agents/agents.db, agents/context.db). The first from the
server's snapshot (db 1.2's `snapshot`, its pieces), made in a file beside and put in place; then kept by `changes`
(R2's: changes.py's `apply`, in a connection of this service's own -- the copies' only writer): a pull as the server's
`follow` tells a commit, and every PULL_EVERY seconds whatever it said. A copy the server says is `fresh` -- behind what
it pruned, a channel gone out of its scope, its scope changed -- made again from a snapshot: the sessions reading it
closed first (their clients open again), so nothing of the old one stays. A database's pull is one at a time; a write's
answer waits for a pull begun after it (`settle`): what any process here reads next has it.

STANDBY (`--standby`): run only the replication workers for a prepared copy home. Require a whole copy and keep
the databases current without serving database or log requests. A later cutover can check the committed positions
kept in each database.

THE DATABASE SOCKET (db.json, as server.py answers it). A session opened to read -- nothing it attaches opened to
write -- is the copy's own (server.py's Service over this folder: its follow, its overlay, its pages). A session opened
to write is the server's: opened there, each statement passed on, its answer passed back; a statement that leaves it
outside a transaction having written (its total of changes moved) answered once the copies of what it wrote have it.
`committed` is the server's. A backup is made on the server; a copy's own ops (changes, snapshot) are refused here.

THE LOG SOCKET (log.json). Its writes -- open, declare, insert, withdraw, counts -- passed on to the server's log
service and answered once the copy has them; its reads (body, query) the server's; `follow` the server's feed, each
change passed on once the copy has it.

THE SERVER NOT REACHED (its link down, its services restarting): a read goes on, on the copy as it was; a write is
refused at once, in plain words, the client's own rules then (a transaction lost, run again). The pulls try again,
and the follow, every RETRY seconds.

DECLARED (`declared`): on an instance whose data is a copy, the home's "log" service -- what its agents and context
service need -- in its own supervisor (lighthouse/cli/supervised.py).

    role(folder), mark(folder, server, copy)   a copy's data folder's role.json, read or written
    Upstream, Copy, CopyService, serve(home), declared(), main()
"""

import argparse
import base64
import fcntl
import hashlib
import itertools
import json
import os
import signal
import sqlite3
import sys
import threading
import time
import zlib
from contextlib import closing, contextmanager
from pathlib import Path
from typing import Any, Dict, Generator, Iterator, List, Optional, cast

from lighthouse.core import home as homes
from lighthouse.core.db import changes
from lighthouse.core.db import server as dbs
from lighthouse.core.db import write_gate
from lighthouse.core.db.sql import READS, keyword
from lighthouse.core.log import query as log_query, read as log_read
from lighthouse.utils import rpc
from lighthouse.utils.rpc.link import Link

NAME = "log"                        # (an instance whose data is a copy: what its services need of "log" is this)
ROLE = "copy"
LOG = "copy-service.log"
FILES = changes.FILES
PULL_EVERY = 5.0                    # a copy pulled at least this often, whatever the server's follow said
SETTLE_WAIT = 30.0                  # how long a write's answer waits for its copy, at most
RETRY = 2.0                         # seconds between tries of a server not reached
PIECE = 4 * 1024 * 1024
UPSTREAM_WAIT = 120.0               # a statement passed on to the server: its answer waited for (a long one runs on)
LOG_VERSION = "2.0"
REPLICA_ROUTE_VERSION = 1           # a running copy can follow a replacement without restarting


def say(text: str) -> None:
    print(f"{time.strftime('%Y-%m-%d %H:%M:%S')} copy service {os.getpid()}: {text}", flush=True)


def role(folder: str) -> Optional[Dict[str, Any]]:
    """A copy's data folder's role.json ({"role": "copy", "server", "copy"}), or None: not a copy's."""
    try:
        with open(os.path.join(folder, homes.ROLE_FILE), encoding="utf-8") as f:
            got: Any = json.load(f)
    except (OSError, ValueError):
        return None
    if not isinstance(got, dict) or cast(Dict[str, Any], got).get("role") != ROLE:
        return None
    return cast(Dict[str, Any], got)


def mark(folder: str, server: str, copy: str) -> None:
    """`folder` marked as a copy's data folder: of the server's folder `server` (its path there), as copy `copy`."""
    os.makedirs(folder, exist_ok=True)
    tmp = os.path.join(folder, f"{homes.ROLE_FILE}.{os.getpid()}.tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump({"role": ROLE, "server": server, "copy": copy}, f)
    os.replace(tmp, os.path.join(folder, homes.ROLE_FILE))


class Unreached(Exception):
    """The server was not reached: its link down, or its service restarting."""


def _down(what: str, exc: BaseException) -> rpc.Refused:
    return rpc.Refused(f"the server's {what} is not reached from this machine ({getattr(exc, 'message', None) or exc}):"
                       " its link is down or it is starting again -- a write is refused until it is back; reads go "
                       "on, on this machine's copy", {"sqlite": "OperationalError", "unavailable": "database"})


def identity_key(home: str) -> str:
    """Namespace for durable local writes belonging to this copy of the data folder."""
    data = os.path.realpath(homes.data(home))
    identity = (role(data) or {}).get("copy")
    if not identity:
        raise sqlite3.OperationalError("no assigned copy identity")
    return hashlib.sha256(json.dumps([data, identity]).encode()).hexdigest()


def context_owner_folder(home: str) -> Path:
    """The copy's writable context history, outside the replaceable replica."""
    return Path(home, homes.AGENT_FOLDER, "context-owner", identity_key(home))


class Upstream:
    """The server's database and log services, over the link (module doc, WHERE)."""

    def __init__(self, home: str, data: str, server: str, copy: str):
        self.data, self.initial_server, self.copy = os.path.realpath(data), server.rstrip("/"), copy
        self.db = rpc.Client(homes.upstream_db_socket(home), interface="db", version="1.2", lazy=True,
                             timeout=UPSTREAM_WAIT, name="copy-upstream-db", fail_fast=True)
        self.log = rpc.Client(homes.upstream_log_socket(home), interface="log", version=LOG_VERSION, lazy=True,
                              timeout=UPSTREAM_WAIT, name="copy-upstream-log", fail_fast=True)

    @property
    def server(self) -> str:
        current = role(self.data)
        if current and current.get("server_move"):
            return str(current["server"]).rstrip("/")
        return self.initial_server

    def there(self, path: Any, server: str) -> Any:
        """A path here -- a file of the data folder -- as the server names it."""
        if not isinstance(path, str) or not path:
            return path
        real = os.path.realpath(path)
        if real == self.data or real.startswith(self.data + os.sep):
            return server + real[len(self.data):]
        return path

    def here(self, path: Any, connection: Link) -> Any:
        """A path there -- a file of the server's folder -- as this copy names it."""
        if not isinstance(path, str) or not path:
            return path
        server = self.server_on(connection)
        if path == server or path.startswith(server + "/"):
            return self.data + path[len(server):].replace("/", os.sep)
        return path

    def server_on(self, connection: Link) -> str:
        said = connection.data["server"].get("data_folder")
        return str(said).rstrip("/") if isinstance(said, str) and said else self.server

    def request(self, client: rpc.Client, op: str, args: Dict[str, Any], connection: Optional[Link] = None) -> Any:
        link = connection if connection is not None else client.connect()
        server = self.server_on(link)
        paths = dict(args)
        if "db" in args:
            paths["db"] = self.there(args["db"], server)
        if "attach" in args:
            paths["attach"] = [dict(a, db=self.there(a.get("db"), server)) for a in args["attach"]]
        if "dbs" in args:
            paths["dbs"] = [self.there(db, server) for db in args["dbs"]]
        return client.call(op, paths, connection=link)

    def call(self, client: rpc.Client, op: str, args: Dict[str, Any], what: str = "database service",
             *, connection: Optional[Link] = None) -> Any:
        try:
            return self.request(client, op, args, connection)
        except (rpc.Unavailable, rpc.Lost, OSError) as exc:
            if connection is not None:
                raise rpc.Lost(f"the write session's upstream connection was lost: {exc}") from None
            raise _down(what, exc) from None
        except rpc.Error as exc:
            if exc.kind in ("refused", "invalid", "not_found", "mismatch", "timed_out"):
                raise
            raise _down(what, exc) from None

    def close(self) -> None:
        for c in (self.db, self.log):
            try:
                c.close()
            except Exception:  # noqa: BLE001 - each closed as it can be
                pass


def applied_position(path: str) -> Optional[Dict[str, Any]]:
    """The last replication position committed to this file, if it has one."""
    try:
        conn = sqlite3.connect(Path(path).absolute().as_uri() + "?mode=ro", uri=True, timeout=5.0)
    except sqlite3.Error:
        return None
    try:
        return changes.held(conn)
    finally:
        conn.close()


def standby_positions(home: str) -> Dict[str, Optional[Dict[str, Any]]]:
    """Each whole database's applied position. A missing or filtered file has no standby position."""
    data = homes.data(home)
    if role(data) is None:
        raise RuntimeError(f"{data} is not a copy's data folder")
    result: Dict[str, Optional[Dict[str, Any]]] = {}
    for rel in FILES:
        pos = applied_position(os.path.join(data, rel))
        result[rel] = pos if pos is not None and pos.get("scope") == "whole" else None
    return result


class Copy:
    """One database's copy (module doc, THE COPIES): its pulls, one at a time, on a thread of its own."""

    def __init__(self, svc: "CopyService", rel: str):
        self.svc, self.rel = svc, rel
        self.path = os.path.join(svc.data, rel)
        self.log = os.path.basename(rel) == homes.LOG_DB
        self.cond = threading.Condition()
        self.started = 0                            # pulls begun
        self.done = 0                               # last pull to complete successfully
        self.wanted = False
        self.error: Optional[str] = None
        self.ready = threading.Event()              # it has been made: a copy is there to read
        self.conn: Optional[sqlite3.Connection] = None
        if os.path.exists(self.path):
            held = applied_position(self.path)
            if held is not None and (not svc.standby or held.get("scope") == "whole"):
                self.ready.set()

    def writer(self) -> sqlite3.Connection:
        if self.conn is None:
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
            self.conn = sqlite3.connect(self.path, timeout=30.0, isolation_level=None, check_same_thread=False)
            self.conn.execute("PRAGMA journal_mode=WAL")
            self.conn.execute("PRAGMA secure_delete=ON")
        return self.conn

    def want(self) -> None:
        with self.cond:
            self.wanted = True
            self.cond.notify_all()

    def settle(self, wait: float = SETTLE_WAIT) -> bool:
        """Answered once a pull begun after now succeeds (module doc): what was committed before is here -> whether
        it was, within `wait` seconds."""
        end = time.monotonic() + wait
        with self.cond:
            target = self.started + 1
            self.wanted = True
            self.cond.notify_all()
            while self.done < target:
                left = end - time.monotonic()
                if left <= 0 or self.svc.stopping.is_set():
                    return False
                self.cond.wait(min(left, 0.5))
            return True

    def run(self) -> None:
        """Its pulls, until the service stops: as wanted, and every PULL_EVERY seconds."""
        while not self.svc.stopping.is_set():
            with self.cond:
                if not self.wanted:
                    self.cond.wait(PULL_EVERY)
                if self.svc.stopping.is_set():
                    return
                self.wanted = False
                self.started += 1
                n = self.started
            try:
                self.pull()
            except Unreached as exc:
                self._failed(f"the server not reached ({exc})")
            except Exception as exc:  # noqa: BLE001 - said, and tried again
                self._failed(f"{type(exc).__name__}: {exc}")
            else:
                if self.error:
                    say(f"{self.rel}: kept again")
                self.error = None
                with self.cond:
                    self.done = n
                    self.cond.notify_all()
                continue
            self.want()
            self.svc.stopping.wait(RETRY)

    def _failed(self, why: str) -> None:
        if why != self.error:
            say(f"{self.rel}: not kept now -- {why}; tried again every {RETRY:g} s")
        self.error = why

    def _ask(self, op: str, args: Dict[str, Any]) -> Any:
        try:
            return self.svc.up.request(self.svc.up.db, op, args)
        except (rpc.Unavailable, rpc.Lost, OSError) as exc:
            raise Unreached(getattr(exc, "message", None) or str(exc)) from None

    def pull(self) -> None:
        if not self.ready.is_set():
            self.refill("its first")
            return
        conn = self.writer()
        whole: List[str] = []
        while True:
            since = dict(changes.held(conn) or {})
            since["whole"] = whole
            got = self._ask("changes", {"db": self.path, "copy": self.svc.copy, "since": since})
            ans = json.loads(zlib.decompress(base64.b64decode(got["z"]))) if "z" in got else got
            if ans.get("fresh"):
                self.refill(ans.get("why") or "the server said so")
                return
            self.svc.check_scope(ans)
            conn.execute("BEGIN IMMEDIATE")
            try:
                whole = changes.apply(conn, ans, self.log)
                conn.execute("COMMIT")
            except BaseException:
                conn.execute("ROLLBACK")
                raise
            if not ans.get("more") and not whole:
                return

    def refill(self, why: str) -> None:
        """The copy made (again) from the server's snapshot (module doc)."""
        say(f"{self.rel}: a copy made from the server's -- {why}")
        t0 = time.monotonic()
        snap = self._ask("snapshot", {"db": self.path, "copy": self.svc.copy})
        tmp = self.path + ".copying"
        for p in (tmp, tmp + "-journal"):
            if os.path.exists(p):
                os.unlink(p)
        os.makedirs(os.path.dirname(tmp), exist_ok=True)
        size = 0
        try:
            self.svc.check_scope(snap["position"])
            with open(tmp, "wb") as f:
                offset = 0
                while True:
                    piece = self._ask("piece", {"name": snap["name"], "offset": offset, "size": PIECE})
                    data = zlib.decompress(base64.b64decode(piece["data"]))
                    f.write(data)
                    offset += piece["size"]
                    if piece["end"]:
                        break
            size = offset
            c = sqlite3.connect(tmp, isolation_level=None)
            try:
                c.execute("PRAGMA journal_mode=WAL")
                c.execute("BEGIN")
                changes.hold(c, snap["position"])
                c.execute("COMMIT")
                c.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            finally:
                c.close()
        finally:
            try:
                self._ask("release", {"name": snap["name"]})
            except Unreached:
                pass
        self.svc.swap(self, tmp)
        self.ready.set()
        said = snap["position"]
        say(f"{self.rel}: copied ({size / 1e6:.1f} MB in {time.monotonic() - t0:.1f} s; at change {said.get('seq')}, "
            f"event {said.get('events')})")

    def close(self) -> None:
        if self.conn is not None:
            self.conn.close()
            self.conn = None


class Proxied:
    """A write session, the server's (module doc, THE DATABASE SOCKET)."""

    def __init__(self, up_session: int, dbs: List[str], connection: Link):
        self.up, self.dbs, self.connection = up_session, dbs, connection
        self.changes: Optional[int] = None          # its total of changes as last answered
        self.in_tx = False


class DbHandlers(dbs.Handlers):
    """db.json's ops on this machine (module doc)."""

    PROXIED = 1 << 40                               # (a write session's number here: past any of the copies' own)

    def __init__(self, service: dbs.Service, svc: "CopyService"):
        super().__init__(service)
        self.svc = svc
        self.ids = itertools.count(self.PROXIED)

    @staticmethod
    def _proxied_of() -> Dict[int, Proxied]:
        request = rpc.current()
        if request is None:
            return {}
        return cast(Dict[int, Proxied], request.link.data.setdefault("copy_sessions", {}))

    def open(self, db: str, write: bool = False, attach: Any = (), long: str = "", timeout: float = 8.0,
             name: str = "", overlay: bool = False) -> Dict[str, Any]:
        attached = [cast(Dict[str, Any], a) for a in (attach or ()) if isinstance(a, dict)]
        if not write and not any(a.get("write") for a in attached):
            self.svc.ready_for(db)
            return super().open(db, write, attach, long, timeout, name, overlay)
        up = self.svc.up
        try:
            connection = up.db.connect()
        except (rpc.Unavailable, rpc.Lost, OSError) as exc:
            raise _down("database service", exc) from None
        got = up.call(up.db, "open", {"db": db, "write": write, "attach": attached,
                                      "long": long, "timeout": timeout, "name": name or "copy"}, connection=connection)
        written = [db] if write else []
        written += [str(a.get("db")) for a in attached if a.get("write")]
        sid = next(self.ids)
        self._proxied_of()[sid] = Proxied(int(got["session"]), written, connection)
        return {"session": sid, "db": db, "write": bool(got.get("write"))}

    def run(self, session: int, sql: str, params: Any = None, many: bool = False, script: bool = False,
            txid: Optional[str] = None, page: int = dbs.PAGE) -> Dict[str, Any]:
        p = self._proxied_of().get(session)
        if p is None:
            return super().run(session, sql, params, many, script, txid, page)
        if (self.svc.recording_refusal(sql)):
            raise rpc.Refused("an in-place VACUUM is made on the server", {"sqlite": "OperationalError"})
        up = self.svc.up
        got = cast(Dict[str, Any], up.call(up.db, "run", {"session": p.up, "sql": sql, "params": params, "many": many,
                                                          "script": script, "txid": txid, "page": page},
                                          connection=p.connection))
        total = got.get("changes")
        moved = p.changes is None and keyword(sql) not in READS or (total is not None and total != p.changes)
        p.changes = total if isinstance(total, int) else p.changes
        p.in_tx = bool(got.get("in_transaction"))
        if moved and not p.in_tx:
            for db in p.dbs:
                self.svc.settle(db)
        return got

    def more(self, session: int, cursor: int, page: int = dbs.PAGE) -> Dict[str, Any]:
        p = self._proxied_of().get(session)
        if p is None:
            return super().more(session, cursor, page)
        up = self.svc.up
        return cast(Dict[str, Any], up.call(up.db, "more", {"session": p.up, "cursor": cursor, "page": page},
                                          connection=p.connection))

    def forget(self, session: int, cursor: int) -> None:
        p = self._proxied_of().get(session)
        if p is None:
            return super().forget(session, cursor)
        try:
            self.svc.up.db.call("forget", {"session": p.up, "cursor": cursor}, connection=p.connection)
        except (rpc.Error, OSError):
            pass

    def close(self, session: int) -> None:
        p = self._proxied_of().pop(session, None)
        if p is None:
            return super().close(session)
        try:
            self.svc.up.db.call("close", {"session": p.up}, connection=p.connection)
        except (rpc.Error, OSError):
            pass

    def committed(self, db: str, txid: str, wait: float = dbs.SETTLE_WAIT) -> Dict[str, Any]:
        up = self.svc.up
        got = cast(Dict[str, Any], up.call(up.db, "committed", {"db": db, "txid": txid, "wait": wait}))
        if got.get("committed"):
            self.svc.settle(db)
        return got

    def file_initial(self, copy: str, actor: str, created: str, group: str, folder: str,
                     server: Optional[str] = None, move: Optional[str] = None) -> Dict[str, Any]:
        def matching_route() -> bool:
            current = role(self.svc.data)
            return bool(not self.svc.standby and current and copy == self.svc.copy == current.get("copy")
                        and server == current.get("server") and move == current.get("server_move"))

        if not matching_route():
            return {"state": "waiting"}
        # A background filing must not occupy the connection used by
        # replication and foreground writes while the server is unavailable.
        with rpc.Client(homes.upstream_db_socket(self.svc.home), interface="db", version="1.2",
                        lazy=True, connect_timeout=1.0, timeout=4.0, reconnect=False,
                        name="copy-initial-filing") as client:
            try:
                connection = client.connect()
            except (rpc.Unavailable, rpc.Lost, OSError) as exc:
                raise _down("database service", exc) from None
            if not matching_route():
                return {"state": "waiting"}
            got = cast(Dict[str, Any], client.call("file_initial", {
                "copy": self.svc.copy, "actor": actor, "created": created, "group": group, "folder": folder,
                "server": None, "move": None,
            }, connection=connection))
        if got.get("state") in ("filed", "placed"):
            self.svc.settle(os.path.join(self.svc.data, "lighthouse.db"))
        return got

    def backup(self, db: str, to: str) -> Dict[str, Any]:
        raise rpc.Refused("a backup is made on the server, not on an instance's copy of its databases",
                          {"sqlite": "OperationalError"})

    def changes(self, db: str, copy: str, since: Any = None, compress: bool = True) -> Dict[str, Any]:
        raise rpc.Refused("this is a copy: another copy is kept from the server")

    def snapshot(self, db: str, copy: str) -> Dict[str, Any]:
        raise rpc.Refused("this is a copy: another copy is kept from the server")

    def hung_up(self, link: Any) -> None:
        """A client's connection ended: its write sessions closed on the server, its read sessions here."""
        proxied = cast(Dict[int, Proxied], link.data.pop("copy_sessions", None) or {})
        for p in proxied.values():
            try:
                self.svc.up.db.call("close", {"session": p.up}, connection=p.connection)
            except (rpc.Error, OSError):
                pass
        self.service.hung_up(link)


class LogHandlers:
    """log.json's ops on this machine (module doc, THE LOG SOCKET): each passed on to the server's log service."""

    def __init__(self, svc: "CopyService"):
        self.svc = svc

    def _write(self, op: str, args: Dict[str, Any]) -> Any:
        request = rpc.current()
        later = request.later() if request is not None else None

        def work() -> None:
            up = self.svc.up
            try:
                got = up.call(up.log, op, args, "log service")
                self.svc.settle(args.get("db"))
            except rpc.Error as exc:
                if request is not None:
                    request.fail(exc)
                return
            except Exception as exc:  # noqa: BLE001 - answered as the log's own refusal
                if request is not None:
                    request.fail(rpc.Refused(f"{type(exc).__name__}: {exc}"))
                return
            if request is not None:
                request.answer(got)
        if request is None:
            up = self.svc.up
            return up.call(up.log, op, args, "log service")
        threading.Thread(target=work, name=f"copy-log-{op}", daemon=True).start()
        return later

    def open(self, db: str, create: bool = False) -> Any:
        return self._write("open", {"db": db, "create": create})

    def declare(self, db: str, types: Any = None, add: Any = None, also: Any = None, tag: Any = None) -> Any:
        return self._write("declare", {"db": db, "types": types, "add": add, "also": also, "tag": tag})

    def insert(self, db: str, events: Any = None, tag: Any = None, add_types: Any = False, given: Any = None,
               bulk: Any = False, create: Any = False) -> Any:
        return self._write("insert", {"db": db, "events": events, "tag": tag, "add_types": add_types, "given": given,
                                      "bulk": bulk, "create": create})

    def sync_events(self, db: str, instance: str, first: int, events: Any) -> Any:
        up = self.svc.up
        return up.call(up.log, "sync_events", {"db": db, "instance": instance, "first": first, "events": events},
                       "log service")

    def synced_events(self, db: str, after: int = 0, limit: int = 256) -> Any:
        local = self.svc.copy_of(db)
        if local is None or not local.log:
            raise rpc.Refused("sync positions are read from this instance's log")
        return self._read(db, "synced_events", {"after": after, "limit": limit})

    def withdraw(self, db: str, rows: Any = None, read_id: Any = None, properties: Any = None, tag: Any = None) -> Any:
        return self._write("withdraw", {"db": db, "rows": rows, "read_id": read_id, "properties": properties,
                                        "tag": tag})

    def counts(self, db: str, counts: Any = None, properties: Any = None, tag: Any = None) -> Any:
        return self._write("counts", {"db": db, "counts": counts, "properties": properties, "tag": tag})

    def _read(self, db: str, op: str, args: Dict[str, Any]) -> Any:
        local = self.svc.copy_of(db)
        if local is None or not local.log:
            up = self.svc.up
            return up.call(up.log, op, dict(args, db=db), "log service")
        self.svc.ready_for(db)
        # A refill can swap the SQLite file, so each query opens it afresh.
        with self.svc.swapping:
            try:
                with closing(log_query.connect(local.path)) as conn:
                    return log_read.answer(conn, op, args)
            except (sqlite3.Error, ValueError, log_read.Refused) as exc:
                raise rpc.Refused(str(exc)) from None

    def body(self, db: str, row: Any) -> Any:
        return self._read(db, "body", {"row": row})

    def query(self, db: str, after: Any = 0, types: Any = None, match: Any = None, limit: Any = 500,
              withdrawn: bool = False) -> Any:
        return self._read(db, "query", {"after": after, "types": types, "match": match, "limit": limit,
                                       "withdrawn": withdrawn})

    def follow(self) -> Iterator[Dict[str, Any]]:
        """The server's feed, each change passed on once the copy has it (module doc)."""
        request = rpc.current()
        up = self.svc.up
        try:
            connection = up.log.connect()
            feed = up.request(up.log, "follow", {}, connection)
        except (rpc.Error, OSError) as exc:
            raise _down("log service", exc) from None
        try:
            for item in feed:
                if request is not None and request.stopped():
                    return
                change = dict(cast(Dict[str, Any], item))
                change["db"] = up.here(change.get("db"), connection)
                self.svc.settle(change["db"])
                yield change
        except (rpc.Lost, rpc.Unavailable, OSError):
            return                                  # (the follower follows again, and reads what it missed)
        finally:
            close = getattr(feed, "close", None)
            if close is not None:
                close()

    def stats(self) -> Any:
        up = self.svc.up
        return up.call(up.log, "stats", {}, "log service")


class CopyService:
    """The service (module doc): its copies, their pulls, the server's follow, and the two sockets."""

    def __init__(self, home: str, stopping: threading.Event, standby: bool = False):
        self.home, self.stopping, self.standby = home, stopping, standby
        self.data = os.path.realpath(homes.data(home))
        said = role(self.data)
        if said is None:
            raise RuntimeError(f"{self.data} is not a copy's data folder (its role.json says no copy): `lighthouse server "
                               "add --on` makes one")
        if said.get("standby") is True and not standby:
            raise RuntimeError("a prepared server standby only serves replication until promoted")
        self.copy = str(said.get("copy") or "")
        self.up = Upstream(home, self.data, str(said.get("server") or ""), self.copy)
        self.copies = {rel: Copy(self, rel) for rel in FILES}
        self.by_path = {os.path.realpath(c.path): c for c in self.copies.values()}
        self.local = dbs.Service(self.data, stopping)
        self.swapping = threading.Lock()

    def check_scope(self, position: Dict[str, Any]) -> None:
        if self.standby and position.get("scope") != "whole":
            raise RuntimeError("a server standby requires a whole copy")

    def copy_of(self, db: Any) -> Optional[Copy]:
        if not isinstance(db, str):
            return None
        return self.by_path.get(os.path.realpath(db))

    def settle(self, db: Any) -> None:
        c = self.copy_of(db)
        if c is not None and not c.settle():
            say(f"{c.rel}: a write's answer went before its copy had it ({SETTLE_WAIT:g} s): read it again shortly")

    def ready_for(self, db: str) -> None:
        c = self.copy_of(db)
        if c is not None and not c.ready.is_set():
            raise rpc.Refused(f"{c.rel} is not copied to this machine yet (its first copy is being made): try again "
                              "shortly", {"sqlite": "OperationalError", "unavailable": "database"})

    @staticmethod
    def recording_refusal(sql: str) -> bool:
        return keyword(sql) == "VACUUM" and " INTO " not in f" {sql.upper()} "

    def swap(self, c: Copy, tmp: str) -> None:
        """A copy made again put in place: every session here closed first (their clients open again), so none reads
        a file gone from under it, nor its old journal."""
        with self.swapping:
            with self.local.lock:
                sessions = list(self.local.sessions.values())
                self.local.sessions = {}
                known = list(self.local.databases.values())
            for s in sessions:
                try:
                    s.close()
                except Exception:  # noqa: BLE001 - each closed as it can be
                    pass
            for d in known:
                if d.watch is not None:
                    d.watch.close()
                    d.watch, d.seen = None, None
            c.close()
            for ext in ("-wal", "-shm"):
                if os.path.exists(c.path + ext):
                    os.unlink(c.path + ext)
            os.replace(tmp, c.path)
            for ext in ("-wal", "-shm"):
                if os.path.exists(tmp + ext):
                    os.unlink(tmp + ext)

    def follow_server(self) -> None:
        """The server's database service's follow: each commit there a pull here; tried again while not reached."""
        said = False
        while not self.stopping.is_set():
            try:
                connection = self.up.db.connect()
                feed = self.up.request(self.up.db, "follow", {"dbs": [c.path for c in self.copies.values()]}, connection)
                if said:
                    say("the server reached again: following it")
                said = False
                for item in feed:
                    if self.stopping.is_set():
                        break
                    c = self.copy_of(self.up.here(cast(Dict[str, Any], item).get("db"), connection))
                    if c is not None:
                        c.want()
            except (rpc.Error, OSError) as exc:
                if not said:
                    say(f"the server's database service not followed ({getattr(exc, 'message', None) or exc}): its "
                        f"commits read every {PULL_EVERY:g} s once it is back")
                said = True
            self.stopping.wait(RETRY)

    def start(self) -> List[threading.Thread]:
        self.pullers = [threading.Thread(target=c.run, name=f"copy-{c.rel}", daemon=True) for c in self.copies.values()]
        self.follower = threading.Thread(target=self.follow_server, name="copy-follow", daemon=True)
        for t in (*self.pullers, self.follower):
            t.start()
        for c in self.copies.values():
            c.want()
        return [*self.pullers, self.follower]

    def stop(self) -> None:
        """Its pulls ended (each let finish what it does, a while at most) before their connections close."""
        self.stopping.set()
        for c in self.copies.values():
            c.want()
        self.up.close()                             # (a pull waiting on the server: its call ends)
        end = time.monotonic() + 10.0
        for t in getattr(self, "pullers", []):
            t.join(max(0.1, end - time.monotonic()))
        for c in self.copies.values():
            c.close()
        self.local.stop()


def serve(home: str, stopping: Optional[threading.Event] = None, wait_ready: float = 0.0) -> Any:
    """The copy service for `home` (an instance whose data is a copy): its copies kept, its database socket and its
    log socket answered -> what stops it (`stop()`). `wait_ready`: seconds its first copies are waited for before the
    log socket is served (what the instance's other services wait on), 0: not waited for."""
    stopping = stopping or threading.Event()
    svc = CopyService(home, stopping)
    svc.start()
    homes.run(svc.data, make=True)
    db_server = rpc.Server(homes.db_socket(home), dbs.interface(), DbHandlers(svc.local, svc), name="copy-db",
                           hello={"replica_server_move": REPLICA_ROUTE_VERSION},
                           on_closed=lambda link: DbHandlers(svc.local, svc).hung_up(link))
    db_server.start()
    for t in (svc.local.watch, svc.local.monitor):
        threading.Thread(target=t, name="copy-db-watch", daemon=True).start()
    end = time.monotonic() + wait_ready
    while wait_ready and time.monotonic() < end and not all(c.ready.is_set() for c in svc.copies.values()):
        stopping.wait(0.2)
    log_server = rpc.Server(homes.log_socket(home), rpc.Interface.load(os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "log", "log.json")), LogHandlers(svc),
        name="copy-log")
    log_server.start()
    say(f"serving {homes.db_socket(home)} and {homes.log_socket(home)} for {svc.data}, a copy of {svc.up.server}'s "
        f"databases (copy {svc.copy})")

    class Running:
        def __init__(self) -> None:
            self.svc, self.servers = svc, (db_server, log_server)

        def stop(self, wait: float = 1.0) -> None:
            for s in self.servers:
                s.stop(wait)
            svc.stop()
    return Running()


@contextmanager
def standby(home: str, stopping: threading.Event) -> Generator[CopyService, None, None]:
    """Keep a whole copy current without running any request handlers."""
    with copy_lock(home):
        if write_gate.read_state(homes.data(home))[0] == "staged":
            raise RuntimeError("finish the staged server promotion before starting replication here")
        svc = CopyService(home, stopping, standby=True)
        svc.start()
        try:
            yield svc
        finally:
            svc.stop()


@contextmanager
def copy_lock(home: str) -> Generator[None, None, None]:
    """Allow only one service to write the copy files."""
    homes.run(homes.data(home), make=True)
    with open(homes.log_lock(home), "a", encoding="utf-8") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise RuntimeError(f"the data folder for {home} already has a log or copy service") from None
        yield


def declared() -> Any:
    """The copy service as core/services runs it on an instance whose data is a copy: its "log" (module doc)."""
    from lighthouse.core.services import Service as Declared
    return Declared(NAME, "lighthouse.core.db.copy", homes.LOG_SOCKET, needs=(), restart="always", stop_wait=10.0,
                    log=LOG, labels={"kind": "copy_service"}, start_wait=3600.0, stop_order=1, data=True)


def main(argv: Optional[List[str]] = None) -> int:
    a = argparse.ArgumentParser(prog="lighthouse.core.db.copy")
    a.add_argument("--home", required=True)
    mode = a.add_mutually_exclusive_group()
    mode.add_argument("--standby", action="store_true", help="keep a whole copy without serving requests")
    mode.add_argument("--standby-status", action="store_true", help="report the standby's applied positions as JSON")
    a.add_argument("--socket", help=argparse.SUPPRESS)
    a.add_argument("--parent", type=int, default=0)
    args = a.parse_args(argv)
    stopping = threading.Event()

    def stop(_sig: int, _frame: Any) -> None:
        stopping.set()
    for sig in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
        signal.signal(sig, stop)
    def wait() -> None:
        while not stopping.wait(0.5):
            if args.parent and os.getppid() != args.parent:
                break

    home = os.path.abspath(args.home)
    try:
        if args.standby_status:
            print(json.dumps(standby_positions(home)))
        elif args.standby:
            with standby(home, stopping):
                wait()
        else:
            with copy_lock(home):
                from lighthouse.core.db import write_gate

                if write_gate.read_state(homes.data(home))[0] == "staged":
                    raise RuntimeError("retry the interrupted move before starting a replica on this data folder")
                running = serve(home, stopping, wait_ready=3600.0)
                try:
                    wait()
                finally:
                    running.stop()
    except RuntimeError as exc:
        print(f"copy service: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
