"""A test's own connection to one of a home's two databases with the other attached (step 21's split: the log, log.db,
and the context side's, agents/context.db), so that what it reads or writes names their tables as one file's -- as the
context side's own connection has the log attached (lighthouse/agents/context/store/schema.py) and the agent layer's
readers the context side's (core's query library's `connect`)."""

import os
import sqlite3


def joined(path: str, *args, **kwargs) -> sqlite3.Connection:
    conn = sqlite3.connect(path, *args, **kwargs)
    folder, name = os.path.dirname(path), os.path.basename(path)
    if name == "context.db":
        other, alias = os.path.join(os.path.dirname(folder), "log.db"), "log"
    elif name == "log.db":
        other, alias = os.path.join(folder, "agents", "context.db"), "context"
    else:
        return conn
    if os.path.exists(other):
        conn.execute(f"ATTACH DATABASE ? AS {alias}", (other,))
    return conn
