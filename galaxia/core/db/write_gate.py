"""Write admission for the data process during a server move.

A pause stops admission and drains work already admitted. A fence is durable and
cannot be cleared by aborting the move. Both states survive a service restart.
The control socket is separate from the db/log sockets carried to instances.
"""

import json
import os
import sqlite3
import tempfile
import threading
import time
from contextlib import closing, contextmanager
from pathlib import Path
from typing import Any, Generator, cast

from galaxia.core import home as homes
from galaxia.core import move_id
from galaxia.core.db import changes
from galaxia.utils import rpc

FILE = "server-move.json"
NAME = "server_move"
CLIENT_PLAN = "server-client-move.json"
HOLD = 30.0
COMMIT_PAGE = 2000


def socket_path(home: str) -> str:
    return homes.socket_path(homes.data(home), "server-move.sock")


def export_socket(home: str) -> str:
    return homes.socket_path(homes.data(home), "server-handoff.sock")


def upstream_export_socket(home: str) -> str:
    return homes.socket_path(homes.data(home), "upstream/server-handoff.sock")


def probe_socket(home: str) -> str:
    return homes.socket_path(homes.data(home), "server-move-probe.sock")


def upstream_probe_socket(home: str) -> str:
    return homes.socket_path(homes.data(home), "upstream/server-move-probe.sock")


def _state(home: str) -> tuple[str, str, str, str]:
    path = os.path.join(home, FILE)
    try:
        with open(path, encoding="utf-8") as source:
            given: Any = json.load(source)
    except FileNotFoundError:
        return "open", "", "", ""
    if isinstance(given, dict):
        state = cast(dict[str, Any], given)
        phase, move = state.get("phase"), state.get("move")
        target = state.get("destination", "")
        if phase in ("paused", "fenced", "staged", "open") and isinstance(move, str) and move:
            previous = state.get("previous", "")
            if isinstance(target, str) and isinstance(previous, str):
                return str(phase), move, target, previous
    raise ValueError(f"invalid write authority in {path}")


def read_state(home: str) -> tuple[str, str]:
    phase, move, _, _ = _state(home)
    return phase, move


def destination(home: str) -> str:
    return _state(home)[2]


def sync_directory(home: str) -> None:
    fd = os.open(home, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def save_json(home: str, name: str, value: dict[str, Any]) -> None:
    """Durably record move state before its next step can run."""
    path = os.path.join(home, name)
    fd, temp = tempfile.mkstemp(prefix=f".{name}.", dir=home)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as output:
            json.dump(value, output)
            output.flush()
            os.fsync(output.fileno())
        os.replace(temp, path)
        sync_directory(home)
    finally:
        if os.path.exists(temp):
            os.unlink(temp)


def persist(home: str, phase: str, move: str, destination: str = "", *, previous: str = "") -> None:
    if phase == "open" and not move:
        os.unlink(os.path.join(home, FILE))
        sync_directory(home)
    else:
        save_json(home, FILE, {"phase": phase, "move": move, "destination": destination, "previous": previous})


def client_plan(home: str) -> dict[str, Any]:
    try:
        with open(os.path.join(home, CLIENT_PLAN), encoding="utf-8") as file:
            return json.load(file)
    except FileNotFoundError:
        return {}


def _paused() -> rpc.Refused:
    return rpc.Refused("server writes are paused for a move", {"server_move": True})


class Gate:
    def __init__(self, home: str):
        self.home = home
        self.condition = threading.Condition()
        self.phase, self.move, self.destination, self.previous = _state(home)
        self.active = 0

    def check_open(self) -> None:
        with self.condition:
            if self.phase != "open":
                raise _paused()

    def enter(self, *, required: bool = True) -> bool:
        with self.condition:
            if self.phase != "open":
                if required:
                    raise _paused()
                return False
            self.active += 1
            return True

    def leave(self) -> None:
        with self.condition:
            self.active -= 1
            if self.active == 0:
                self.condition.notify_all()

    @contextmanager
    def writing(self, *, required: bool = True) -> Generator[bool, None, None]:
        admitted = self.enter(required=required)
        try:
            yield admitted
        finally:
            if admitted:
                self.leave()

    def status(self) -> dict[str, Any]:
        with self.condition:
            return {"phase": self.phase, "move": self.move, "active": self.active}

    def pause(self, move: str, wait: float) -> bool:
        if not move or not 0 <= wait <= HOLD:
            raise rpc.Invalid(f"a move ID and a drain timeout from 0 to {HOLD:g} seconds are required")
        end = time.monotonic() + wait
        with self.condition:
            if self.phase == "open":
                prepared = client_plan(self.home)
                if prepared and prepared.get("prior") == self.move:
                    if prepared["move"] != move:
                        raise rpc.Refused("a different client move is already prepared")
                    self._check_client_roster(prepared)
                self._change("paused", move, previous=self.move)
            elif self.phase != "paused" or self.move != move:
                raise rpc.Refused("the data folder is already held by a different move or fenced")
            while self.phase == "paused" and self.move == move and self.active:
                left = end - time.monotonic()
                if left <= 0:
                    return False
                self.condition.wait(left)
            return self.phase == "paused" and self.move == move and self.active == 0

    def checkpoints(self, move: str) -> dict[str, Any]:
        """A replication target read only after all admitted mutations have ended."""
        with self.condition:
            if self.phase not in ("paused", "fenced") or self.move != move or self.active:
                raise rpc.Refused("the matching move must be drained before reading the final positions")
            return self._positions()

    def replica_positions(self, copy_id: str) -> dict[str, Any]:
        """Current positions for a registered whole replica, while writes continue."""
        self.require_copy(copy_id, os.path.realpath(self.home))
        return self._positions()

    def return_copies(self, copy_id: str, move: str) -> dict[str, Any]:
        """Other copies whose routes must be staged before a return."""
        with self.condition:
            if self.phase != "open" or self.move != move:
                raise rpc.Refused("the source is not open for the previous move")
            self.require_copy(copy_id, os.path.realpath(self.home))
            return {key: entry for key, entry in changes.copies(self.home).items() if key != copy_id}

    def prepare_client(self, plan: dict[str, Any]) -> None:
        """Atomically reserve one acknowledged plan for this writer epoch."""
        from galaxia.core.machines import remote

        with self.condition, remote.locked_move_roster(self.home) as roster:
            if self.phase != "open" or plan.get("prior") != self.move or plan.get("source") != self.home:
                raise rpc.Refused("the current authority does not match the prepared move")
            destination = plan.get("destination_copy")
            move = plan.get("move")
            if not isinstance(destination, str) or not isinstance(move, str) or not move_id.valid(move):
                raise rpc.Invalid("the destination copy and move ID are required")
            self.require_copy(destination, self.home)
            self._check_client_roster(plan, roster)
            old = client_plan(self.home)
            if old and old != plan and old.get("prior") == self.move and old.get("roster") == plan["roster"]:
                raise rpc.Refused("a different client move is already prepared")
            save_json(self.home, CLIENT_PLAN, plan)

    def cancel_client(self, move: str) -> None:
        """Release an open reservation. A paused move can first be resumed."""
        with self.condition:
            plan = client_plan(self.home)
            if not plan or plan["move"] != move or (self.phase, self.move) != ("open", plan["prior"]):
                raise rpc.Refused("only the matching prepared client move can be canceled before fencing")
            os.unlink(os.path.join(self.home, CLIENT_PLAN))
            sync_directory(self.home)

    def _check_client_roster(self, plan: dict[str, Any], roster: dict[str, Any] | None = None) -> None:
        from galaxia.core.machines import remote

        if plan.get("roster") != (roster if roster is not None else remote.move_roster(self.home)):
            raise rpc.Refused("the registered replicas changed after preparation")
        target = plan["roster"]["instances"].get(plan.get("target"))
        source = plan.get("former", {})
        if (not target or target["copy"] != plan.get("destination_copy")
                or plan.get("former", {}).get("copy") in plan["roster"]["copies"]
                or not source.get("authority")):
            raise rpc.Refused("the prepared plan does not match the source and destination registrations")
        if plan.get("acknowledged") != remote.move_replicas(plan):
            raise rpc.Refused("the destination has not acknowledged every replica route")
        if source.get("move_link"):
            from galaxia.core.machines import move_link_plan

            try:
                move_link_plan.check_plan(self.home, source["move_link"], plan)
            except (ValueError, OSError) as exc:
                raise rpc.Refused(str(exc)) from None

    def _positions(self) -> dict[str, Any]:
        targets: dict[str, Any] = {}
        for rel in changes.FILES:
            path = Path(self.home, rel).resolve().as_uri() + "?mode=ro"
            with closing(sqlite3.connect(path, uri=True, timeout=2.0)) as conn:
                conn.execute("BEGIN")
                if not changes.recorded(conn) or changes.missing(conn):
                    raise rpc.Refused(f"{rel} is not fully set up for replication")
                targets[rel] = changes.position(conn, rel == homes.LOG_DB)
        return targets

    def resume(self, move: str) -> None:
        with self.condition:
            if self.phase != "paused" or self.move != move:
                raise rpc.Refused("only the matching paused move can be resumed")
            self._change("open", self.previous)

    def require_copy(self, copy_id: str, folder: str) -> None:
        if os.path.realpath(self.home) != folder or changes.copies(self.home).get(copy_id, {}).get("scope") != "whole":
            raise rpc.Refused("the destination is not registered as a whole copy of this server")

    def check_standby(self, move: str, folder: str) -> dict[str, str]:
        with self.condition:
            self.require_copy(move, folder)
            if self.phase != "open" and (self.phase not in ("paused", "fenced") or self.move != move):
                raise rpc.Refused("the source is held by a different move")
            return {"move": move}

    def target(self, move: str) -> str:
        with self.condition:
            if self.phase != "fenced" or self.move != move:
                raise rpc.Refused("the matching source move must be fenced before promotion")
            return self.destination

    def fence(self, move: str, positions: dict[str, Any], destination: str) -> None:
        with self.condition:
            if self.phase == "fenced" and self.move == move:
                if self.destination != destination:
                    raise rpc.Refused("the source is fenced for another destination")
                return
            if self.phase != "paused" or self.move != move or self.active:
                raise rpc.Refused("the matching move must be paused and drained before fencing")
            from galaxia.core.link.return_route import return_route
            from galaxia.core.machines import remote

            with remote.locked_move_roster(self.home) as roster:
                self.require_copy(destination, os.path.realpath(self.home))
                prepared = client_plan(self.home)
                if prepared.get("move") == move:
                    if prepared["destination_copy"] != destination:
                        raise rpc.Refused("the prepared move names another destination")
                    self._check_client_roster(prepared, roster)
                route = return_route(self.home)
                if route and route["source"] == self.home and route["move"] == move:
                    others = changes.copies(self.home).keys() - {destination}
                    if others:
                        raise rpc.Refused("replicas still need a return route: " + ", ".join(sorted(others)))
                if self.checkpoints(move) != positions:
                    raise rpc.Refused("the source positions changed since the copy was verified")
                self._change("fenced", move, destination, previous=self.previous)

    def handoff_copies(self, move: str) -> dict[str, Any]:
        with self.condition:
            destination = self.target(move)
            plan = client_plan(self.home)
            copies = plan["roster"]["copies"] if plan.get("move") == move else changes.copies(self.home)
            return {key: entry for key, entry in copies.items() if key != destination}

    def handoff_database(self, move: str, db: str, after: str = "") -> dict[str, Any]:
        """Server-only SQLite metadata, exported after the source can no longer change it."""
        with self.condition:
            if self.phase != "fenced" or self.move != move or db not in changes.FILES:
                raise rpc.Refused("the matching source move must be fenced before exporting database information")
            path = Path(self.home, db).resolve().as_uri() + "?mode=ro"
            with closing(sqlite3.connect(path, uri=True, timeout=2.0)) as conn:
                commits = []
                if _has_table(conn, changes.COMMITS):
                    commits = conn.execute(
                        f"SELECT id, at, rowcount, lastrowid FROM {changes.COMMITS} "
                        "WHERE id > ? ORDER BY id LIMIT ?", (after, COMMIT_PAGE),
                    ).fetchall()
                result = {"commits": [list(row) for row in commits]}
                if not after:
                    sequences = []
                    if _has_table(conn, "sqlite_sequence"):
                        sequences = conn.execute("SELECT name, seq FROM sqlite_sequence ORDER BY name").fetchall()
                    result["sequences"] = [list(row) for row in sequences]
                    result["triggers"] = [sql for kind, _, _, sql in changes.schema(conn) if kind == "trigger"]
                    result["user_version"] = conn.execute("PRAGMA user_version").fetchone()[0]
                return result

    def _change(self, phase: str, move: str, destination: str = "", *, previous: str = "") -> None:
        # If a file operation fails, keep writes closed until the operator can
        # inspect the durable state. Never act on an unconfirmed role change.
        try:
            persist(self.home, phase, move, destination, previous=previous)
        except OSError:
            self.phase, self.move = "unknown", move
            self.condition.notify_all()
            raise
        self.phase, self.move, self.destination, self.previous = phase, move, destination, previous
        self.condition.notify_all()


def _has_table(conn: sqlite3.Connection, name: str) -> bool:
    return conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?", (name,)).fetchone() is not None


class Control:
    def __init__(self, gate: Gate):
        self.gate = gate

    def status(self) -> dict[str, Any]:
        return self.gate.status()

    def pause(self, move: str, wait: float) -> dict[str, Any]:
        return {"drained": self.gate.pause(move, wait)}

    def checkpoints(self, move: str) -> dict[str, Any]:
        return self.gate.checkpoints(move)

    def resume(self, move: str) -> None:
        self.gate.resume(move)

    def require_copy(self, copy: str, folder: str) -> None:
        self.gate.require_copy(copy, folder)

    def prepare_client(self, plan: dict[str, Any]) -> None:
        self.gate.prepare_client(plan)

    def cancel_client(self, move: str) -> None:
        self.gate.cancel_client(move)

    def replica_positions(self, copy: str) -> dict[str, Any]:
        return self.gate.replica_positions(copy)

    def return_copies(self, copy: str, move: str) -> dict[str, Any]:
        return self.gate.return_copies(copy, move)

    def target(self, move: str) -> str:
        return self.gate.target(move)

    def fence(self, move: str, positions: dict[str, Any], destination: str) -> None:
        self.gate.fence(move, positions, destination)

    def handoff_copies(self, move: str) -> dict[str, Any]:
        return self.gate.handoff_copies(move)

    def handoff_database(self, move: str, db: str, after: str = "") -> dict[str, Any]:
        return self.gate.handoff_database(move, db, after)


class Handoff:
    """Export frozen data to the destination named in the fence."""

    def __init__(self, gate: Gate):
        self.gate = gate

    def checkpoints(self, move: str) -> dict[str, Any]:
        self.gate.target(move)
        return self.gate.checkpoints(move)

    def target(self, move: str) -> str:
        return self.gate.target(move)

    def handoff_copies(self, move: str) -> dict[str, Any]:
        return self.gate.handoff_copies(move)

    def handoff_database(self, move: str, db: str, after: str = "") -> dict[str, Any]:
        return self.gate.handoff_database(move, db, after)


def serve(gate: Gate, *, export: bool = False) -> rpc.Server:
    move = {"name": "move", "type": "string"}
    ops = {
        "status": {"returns": "object"},
        "pause": {"params": [move, {"name": "wait", "type": "number"}], "returns": "object"},
        "checkpoints": {"params": [move], "returns": "object"},
        "resume": {"params": [move]},
        "require_copy": {"params": [{"name": "copy", "type": "string"}, {"name": "folder", "type": "string"}]},
        "prepare_client": {"params": [{"name": "plan", "type": "object"}]},
        "cancel_client": {"params": [move]},
        "replica_positions": {"params": [{"name": "copy", "type": "string"}], "returns": "object"},
        "return_copies": {"params": [{"name": "copy", "type": "string"},
                                     {"name": "move", "type": "string"}], "returns": "object"},
        "target": {"params": [move], "returns": "string"},
        "fence": {"params": [move, {"name": "positions", "type": "object"},
                             {"name": "destination", "type": "string"}]},
        "handoff_copies": {"params": [move], "returns": "object"},
        "handoff_database": {
            "params": [move, {"name": "db", "type": "string"}, {"name": "after", "type": "string"}],
            "returns": "object",
        },
    }
    if export:
        ops = {name: ops[name] for name in ("checkpoints", "target", "handoff_copies", "handoff_database")}
        server = rpc.Server(export_socket(gate.home), rpc.Interface(
            {"interface": NAME, "version": "1.0", "ops": ops}), Handoff(gate), name="server_handoff")
    else:
        server = rpc.Server(socket_path(gate.home), rpc.Interface(
            {"interface": NAME, "version": "1.0", "ops": ops}), Control(gate), name=NAME)
    server.start()
    return server


def serve_probe(gate: Gate) -> rpc.Server:
    interface = rpc.Interface({
        "interface": NAME, "version": "1.0",
        "ops": {
            "check_standby": {
                "params": [{"name": "move", "type": "string"}, {"name": "folder", "type": "string"}],
                "returns": "object",
            },
            "status": {"returns": "object"},
            "require_copy": {"params": [{"name": "copy", "type": "string"}, {"name": "folder", "type": "string"}]},
        },
    })
    handlers = {"check_standby": gate.check_standby, "status": gate.status,
                "require_copy": Control(gate).require_copy}
    server = rpc.Server(probe_socket(gate.home), interface, handlers,
                        name="server_move_probe")
    server.start()
    return server


def connect(home: str, *, socket: str = "") -> rpc.Client:
    return rpc.Client(socket or socket_path(home), interface=NAME, version="1.0", timeout=HOLD + 5)
