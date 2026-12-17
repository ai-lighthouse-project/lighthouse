"""Where the context side's files are, in Lighthouse's home (DESIGN.md, "Steps 16-21", 3.8: step 21's layout).

    <data>/log.db                   the log: every group's events (log_db), written by the log service, read here
                                    attached to the context side's own database
    <data>/agents/context.db        the context side's own tables: the read log, made items, preambles, the policy's
                                    (db_path: one file for every group; a group is the group of its channels -- those
                                    whose latest `group` record names it)
    <home>/groups/<group>.toml      a group's settings (group_dir: its path but the `.toml`, the settings package's)
    <home>/agents/logs/             the context side's logs: groups/<group>/server.log (group_log_dir),
                                    the hook servers', the context model's calls (llm/)

<data> is the home's data folder (core/home.py's `data`, step 42): the home itself, or the server's folder a split
home's data.json names. HOME is Lighthouse's home: LIGHTHOUSE_HOME, else ~/.lighthouse -- read once, at import, so a background worker (which inherits
the environment) finds the same files. Callers name groups; only this module knows files.
"""

import contextlib
import os
import re
import threading

from lighthouse.core import home as homes

#: Lighthouse's home, the context side's: its settings, its groups, its plugins, its databases.
HOME = os.path.abspath(os.path.expanduser(os.environ.get("LIGHTHOUSE_HOME") or homes.own_folder(".lighthouse")))

# A module attribute rather than a parameter, so a test can point it elsewhere without every call carrying a path:
# the groups' settings files' folder, the home the rest is found beside.
TRACE_DIR = os.path.join(HOME, "groups")

_UNSAFE = re.compile(r"[^A-Za-z0-9._-]")


_AT = threading.RLock()                 # `at`'s blocks, one thread at a time: the paths are this module's, every thread's


@contextlib.contextmanager
def at(root: str):
    """This module's paths at the home `root` while the block runs (its attributes, as a test points them): what is read
    and written there that home's -- as LIGHTHOUSE_HOME would have pointed a process of its own at it. As they were after,
    where they named another (a process that reads several homes: a test's). One thread's block at a time, so none finds
    another's home."""
    root = os.path.abspath(os.path.expanduser(root))
    global HOME, TRACE_DIR
    with _AT:
        was = HOME, TRACE_DIR
        moved = was != (root, os.path.join(root, "groups"))
        if moved:
            HOME, TRACE_DIR = root, os.path.join(root, "groups")
        try:
            yield
        finally:
            if moved:
                HOME, TRACE_DIR = was


def home() -> str:
    """The home the groups' folder is in (a test that points TRACE_DIR elsewhere gets its files there too); under tests,
    the user's own refused (core/home.py's `refused`: HOME read as this module was imported, LIGHTHOUSE_HOME not set)."""
    from lighthouse.core import home as homes
    return homes.refused(os.path.dirname(TRACE_DIR))


def group_key(group: str) -> str:
    """The name of `group`'s settings file: characters unsafe in a file name become `_`; an empty id maps to
    `unknown`."""
    key = _UNSAFE.sub("_", (group or "").strip())
    return "unknown" if key in ("", ".", "..") else key


def group_dir(group: str) -> str:
    """`group`'s settings file, but its `.toml` (the settings package's group_file adds it)."""
    return os.path.join(TRACE_DIR, group_key(group))


def log_db() -> str:
    """The log: every group's events."""
    return homes.log_db(home())


def context_db() -> str:
    """The context side's own database."""
    return homes.context_db(home())


def home_db() -> str:
    """The home's one database of events: the log."""
    return log_db()


def merged() -> bool:
    """Whether every group's work is in the home's one database: always, since step 21's home move."""
    return True


def db_path(group: str) -> str:
    """The database the context side opens for `group`: its own, every group's (the log attached to it)."""
    return context_db()


def log_dir() -> str:
    """The context side's logs, beside the agent layer's own (a test that points TRACE_DIR elsewhere gets its logs
    there too)."""
    return os.path.join(home(), "agents", "logs")


def group_log_dir(group: str) -> str:
    """`group`'s logs: server.log (what each request came to; its jobs' output is in the home's logs/jobs/)."""
    return os.path.join(log_dir(), "groups", group_key(group))


def server_log(group: str) -> str:
    return os.path.join(group_log_dir(group), "server.log")

