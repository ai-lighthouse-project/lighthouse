"""Where this process's event writes go (DESIGN.md, "Steps 16-21", 3.2): to the home's log service, its only writer of
events, wherever the environment names one (LIGHTHOUSE_LOG_SOCKET: a process of a Lighthouse home that runs one -- the
context service's workers, the agent service, the context code's commands it runs); else (a test's process, a home
with no log service) written here on the caller's connection, by the same code (lighthouse/core/log/store.py).

    service()              the log service's client, or None (written here)
    call(op, **args)       a request to it: its answer; what it refused raised as the error it was there (LookupError,
                           ValueError, TypeError, OutdatedDatabase), else NotWritten; LogDown where it is not there
    file_of(conn)          the log's file, as a connection reads it
"""

import sqlite3
from typing import Optional

from lighthouse.core.clients import log as client
from lighthouse.core.db import client as db_client
from lighthouse.core.log import writes
from lighthouse.core.log.schema import OutdatedDatabase

LogDown = client.LogDown


#: The log service refused the write, in its own words: the log's one NotWritten (lighthouse/core/log/writes.py's).
NotWritten = writes.NotWritten


def service() -> Optional[client.Client]:
    """The log service's client, where LIGHTHOUSE_LOG_SOCKET names one and it is the one of this side's home (since step
    21 Lighthouse's home itself: lighthouse/core/home.py's `log_socket`) -- a process writing another home's files (an
    agent's shell's command for a home of its own) writes them itself -- else None."""
    given = client.socket_of()
    if not given:
        return None
    from lighthouse.core import home as homes
    from . import paths
    if homes.copied(paths.home()) or given != homes.log_socket(paths.HOME):
        return None
    return client.shared(given)


_ERRORS = {"LookupError": LookupError, "ValueError": ValueError, "TypeError": TypeError,
           "OutdatedDatabase": OutdatedDatabase}


def call(op: str, **args) -> dict:
    svc = service()
    if svc is None:
        raise client.LogDown("no log service named (LIGHTHOUSE_LOG_SOCKET)")
    try:
        return svc.call(op, **args)
    except client.LogRefused as exc:
        kind, _, words = str(exc).partition(": ")
        raise _ERRORS.get(kind, NotWritten)(words if kind in _ERRORS else str(exc)) from None
    finally:
        db_client.schema_may_change()           # (a write there may add a column: a kept read's columns asked again)


def file_of(conn: sqlite3.Connection) -> str:
    """The log's file as `conn` reads it: the log attached to it (the context side's connection), else its own."""
    files = {row[1]: row[2] for row in conn.execute("PRAGMA database_list")}
    return files.get("log") or files.get("main") or ""
