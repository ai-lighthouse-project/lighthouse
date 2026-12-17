"""The context side's database: agents/context.db, one file for every group, the log (log.db, every group's events,
written by the log service) attached to it -- the tables every policy shares, and what is done with them.

    paths.py        where the files are: the log, the context side's database, its logs
    schema.py       the context side's tables, made and kept as the log's properties grow
    connection.py   opening the database, and this thread's connection to it
    log_writes.py   where an event write goes: the home's log service, else this process
    properties.py   event types and properties: declared, checked, and the SQL that matches them
    events.py       the log's events as the context side reads and writes them
    reads.py        the read log, made items, preambles, and their sizes as the provider counted them
    operations.py   every operation of the four above, by one name
    clock.py        when a row is written
    policy_store.py the store a policy is given (the interface's GroupStore)
    overlay.py      the file read in place, its writes kept apart: a read that must change nothing

A policy's own tables are not here: it creates them in its `init` and operates on them in its own module (e.g.
lighthouse/agents/context/policies/proactive_context_manager/tables.py).
"""

from .paths import db_path

__all__ = ["db_path"]
