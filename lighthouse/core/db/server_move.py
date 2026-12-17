"""Transfer write authority from a source to a whole standby.

The source remains fenced after a successful handoff. The destination stays
closed until its four databases and server role are durable. Retrying a
partially prepared destination is safe while it remains staged.
"""

import os
import sqlite3
import time
from contextlib import closing
from pathlib import Path
from typing import Any, Callable

from lighthouse.core import home as homes
from lighthouse.core.db import changes, copy, write_gate
from lighthouse.utils import rpc


def copy_progress(positions: dict[str, Any]) -> dict[str, int]:
    return {"ready": sum(positions.get(path) is not None for path in copy.FILES), "total": len(copy.FILES)}


def caught_up(home: str, positions: dict[str, Any]) -> bool:
    """Every local database holds exactly the source's frozen position."""
    return matches(copy.standby_positions(home), positions)


def matches(applied: dict[str, Any], positions: dict[str, Any]) -> bool:
    if applied.keys() != positions.keys() or positions.keys() != set(copy.FILES):
        return False
    return all(applied[rel] is not None and applied[rel]["scope"] == "whole" and
               all(applied[rel][key] == positions[rel][key] for key in ("seq", "events", "schema"))
               for rel in copy.FILES)


def freeze(source: rpc.Client, standby: str, move: str, wait: float = 15.0) -> dict[str, Any]:
    """Drain the source and fence it after the still-running standby catches up.

    A clean drain or catch-up timeout reopens the source. A retry after a lost
    fence response reads the source's durable status before continuing.
    """
    role = copy.role(homes.data(standby))
    if role is None:
        raise ValueError("the destination is not a standby")
    return fence_source(source, str(role.get("copy") or ""), str(role["server"]), move,
                        lambda: copy.standby_positions(standby), wait)


def fence_source(source: rpc.Client, destination: str, folder: str, move: str,
                 applied: Callable[[], dict[str, Any]], wait: float = 15.0) -> dict[str, Any]:
    """Drain and fence the source once the destination reports the final positions."""
    if not 0 < wait <= write_gate.HOLD:
        raise ValueError("the switch timeout must be positive and at most 30 seconds")
    deadline = time.monotonic() + wait
    args = {"move": move}
    status = source.call("status")
    if status["phase"] == "fenced" and status["move"] == move:
        if source.call("target", args) != destination:
            raise ValueError("the source is fenced for another destination")
        return source.call("checkpoints", args)

    source.call("require_copy", {"copy": destination, "folder": folder})
    try:
        left = deadline - time.monotonic()
        if left <= 0 or not source.call("pause", dict(args, wait=left))["drained"]:
            raise TimeoutError("source writes did not drain before the switch deadline")
        positions = source.call("checkpoints", args)
        while time.monotonic() < deadline:
            ready = matches(applied(), positions)
            left = deadline - time.monotonic()
            if left <= 0:
                break
            if ready:
                # A lost response may leave the source durably fenced. A retry
                # reads its status above before making another attempt.
                source.call("fence", dict(args, positions=positions, destination=destination))
                return positions
            time.sleep(min(left, 0.1))
        raise TimeoutError("the standby did not catch up before the switch deadline")
    except Exception:
        # Pause may have succeeded even when its response was lost. Reopen only
        # a confirmed pause for this move. A lost fence response stays fenced.
        status = source.call("status")
        if (status["phase"], status["move"]) == ("paused", move):
            source.call("resume", args)
        raise


def _prepare_database(source: rpc.Client, data: str, rel: str, move: str, position: dict[str, Any]) -> None:
    path = os.path.join(data, rel)
    args = {"move": move, "db": rel}
    first = source.call("handoff_database", dict(args, after=""))
    with closing(sqlite3.connect(Path(path).as_uri() + "?mode=rw", uri=True, isolation_level=None)) as conn:
        conn.execute("PRAGMA synchronous=FULL")
        changes.ensure(conn, rel == homes.LOG_DB)
        conn.execute("BEGIN IMMEDIATE")
        try:
            conn.execute(f"CREATE TABLE IF NOT EXISTS {changes.COMMITS} (id TEXT PRIMARY KEY, at REAL NOT NULL, "
                         "rowcount INTEGER, lastrowid INTEGER)")
            conn.execute(f"DELETE FROM {changes.COMMITS}")
            rows = first["commits"]
            while rows:
                conn.executemany(f"INSERT INTO {changes.COMMITS} VALUES (?, ?, ?, ?)", rows)
                if len(rows) < write_gate.COMMIT_PAGE:
                    break
                rows = source.call("handoff_database", dict(args, after=rows[-1][0]))["commits"]
            existing = set(row[0] for row in conn.execute("SELECT sql FROM sqlite_master WHERE type = 'trigger'"))
            for sql in first["triggers"]:
                if sql not in existing:
                    conn.execute(sql)
            # Keep the source's sequence floor. Copies behind it must refill,
            # while those at it can keep pulling incremental changes.
            seq = position["seq"]
            conn.execute(f"DELETE FROM {changes.CHANGES}")
            conn.execute(f"DELETE FROM {changes.PRUNED}")
            conn.execute(f"INSERT INTO {changes.PRUNED} VALUES (?)", (seq,))
            conn.execute("DELETE FROM sqlite_sequence")
            conn.executemany("INSERT INTO sqlite_sequence(name, seq) VALUES (?, ?)",
                             [(name, number) for name, number in first["sequences"] if name != changes.CHANGES])
            conn.execute("INSERT INTO sqlite_sequence(name, seq) VALUES (?, ?)", (changes.CHANGES, seq))
            conn.execute(f"PRAGMA schema_version = {int(position['schema']) + 1}")
            conn.execute(f"PRAGMA user_version = {int(first['user_version'])}")
            conn.execute("COMMIT")
        except BaseException:
            conn.execute("ROLLBACK")
            raise


def promote(source: rpc.Client, standby: str, move: str, *, former: tuple[str, str] | None = None) -> str:
    """Open a stopped standby for writes after confirming the durable source fence.

    The caller stops its standby service before taking the data lock. The
    staged state survives a crash until the last durable operation opens writes.
    """
    from lighthouse.core.machines.move_roster import replace_copies

    if not move:
        raise ValueError("a move ID is required")
    data = os.path.realpath(homes.data(standby))
    if write_gate.read_state(data) == ("open", move) and homes.is_server(data):
        return data
    with copy.copy_lock(standby):
        local = write_gate.read_state(data)
        if local == ("open", move) and homes.is_server(data):
            return data
        role = copy.role(data)
        if local == ("staged", move):
            destination = write_gate.destination(data)
        elif role is not None and (local == ("open", "") or (local[0] == "fenced" and local[1] != move)):
            destination = str(role.get("copy") or "")
        else:
            raise ValueError("the destination must be a whole standby or a staged promotion of this move")
        if not destination or source.call("target", {"move": move}) != destination:
            raise ValueError("the source is fenced for another destination")
        positions = source.call("checkpoints", {"move": move})
        if not caught_up(standby, positions):
            raise ValueError("the destination does not have all four frozen source positions")
        replicas = source.call("handoff_copies", {"move": move})
        if former is not None:
            copy_id, former_home = former
            if copy_id == destination or copy_id in replicas:
                raise ValueError("the former source's replica ID conflicts with an existing replica")
            replicas[copy_id] = {"scope": "whole", "home": former_home}
        write_gate.persist(data, "staged", move, destination)
        for rel in copy.FILES:
            _prepare_database(source, data, rel, move, positions[rel])
        replace_copies(data, replicas)
        homes.mark_server(data)
        with open(os.path.join(data, homes.ROLE_FILE), "rb") as role_file:
            os.fsync(role_file.fileno())
        write_gate.sync_directory(data)
        write_gate.persist(data, "open", move)
    return data


def reuse_as_copy(home: str, replacement: rpc.Client, server: str, copy_id: str, move: str,
                  positions: dict[str, Any]) -> None:
    """Keep the former server's databases as a whole copy of its replacement.

    The former server's data process must be stopped. Its fence remains in place
    and a crash before publishing the copy role leaves its ordinary writers closed.
    """
    data = os.path.realpath(homes.data(home))
    with copy.copy_lock(home):
        if write_gate.read_state(data) != ("fenced", move):
            raise ValueError("only the server fenced by this move can be converted to a copy")
        existing = copy.role(data)
        if existing is not None:
            if existing["server"] == server and existing["copy"] == copy_id:
                return
            raise ValueError("the former server is already a copy of a different server")
        if not homes.is_server(data) or positions.keys() != set(copy.FILES):
            raise ValueError("the former server must have four frozen positions")
        status = replacement.call("status")
        if status["phase"] != "open" or status["move"] != move:
            raise ValueError("the replacement has not opened for this move")
        replacement.call("require_copy", {"copy": copy_id, "folder": server})
        for rel in copy.FILES:
            path = Path(data, rel).as_uri() + "?mode=rw"
            with closing(sqlite3.connect(path, uri=True, isolation_level=None)) as conn:
                conn.execute("PRAGMA synchronous=FULL")
                conn.execute("BEGIN IMMEDIATE")
                try:
                    position = positions[rel]
                    if changes.position(conn, rel == homes.LOG_DB) != position:
                        raise ValueError(f"{rel} has changed since the source was fenced")
                    # Replica updates carry the effects of triggers already. Running
                    # the same triggers locally would apply those effects twice.
                    for (trigger,) in conn.execute("SELECT name FROM sqlite_master WHERE type='trigger'").fetchall():
                        name = trigger.replace('"', '""')
                        conn.execute(f'DROP TRIGGER "{name}"')
                    changes.hold(conn, dict(position, scope="whole"))
                    # Keep the fence checkpoint valid if it needs to be retried.
                    conn.execute(f"PRAGMA schema_version = {int(position['schema'])}")
                    conn.execute("COMMIT")
                except BaseException:
                    conn.execute("ROLLBACK")
                    raise
        copy.mark(data, server, copy_id)
        with open(os.path.join(data, homes.ROLE_FILE), "rb") as role_file:
            os.fsync(role_file.fileno())
        write_gate.sync_directory(data)
