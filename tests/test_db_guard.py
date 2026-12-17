"""Step 38's guard (DESIGN.md, step 38): nothing opens one of the home's databases -- log.db, agents/context.db,
agents/agents.db, lighthouse.db -- but the database service (lighthouse/core/db/server.py, served by the log service's process)
and its clients (lighthouse/core/db/client.py, lighthouse/platform/src/connections/services/db_client.ts).

Phase by phase, the code that opens them itself switches to the clients. TO_SWITCH lists what is left, each file with how
many opens it has and the phase that switches it: a file not listed that opens a database, or a listed one with more
opens than it says, fails here -- so no new direct open comes in while the phases go on. A phase that switches a file
takes it off the list; phase 5 leaves the list empty, and this test then holds the rule whole.

What it looks for: Python's `sqlite3.connect(`, node:sqlite's `new DatabaseSync(`, and SQL's `ATTACH DATABASE`, in
Lighthouse's own code (lighthouse/, but the SDK apps are written with: an app's data is its own). Not looked at: code that
only asks whether a database file exists (the desktop app's servers.ts, the machines' probe, `lighthouse client`), which
opens nothing."""

import ast
import os
import re
import sys
import unittest
from collections import Counter
from pathlib import Path

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import _suite_home  # noqa: E402,F401 - the suite's home, never the user's

OPENS = re.compile(r"sqlite3\.connect\(|new DatabaseSync\(|ATTACH\s+DATABASE", re.I)

#: Not Lighthouse's databases opened behind the service's back: the service itself, and another program's own database.
ALLOWED = {
    "lighthouse/agents/execution/runtime/session_sync.py": "the instance-owned pending session queue outside the replica",
    "lighthouse/core/db/server.py": "the database service: the one process that opens the home's databases",
    "lighthouse/core/log/service.py": "the log's writer, in the database service's own process",
    "lighthouse/core/db/changes.py": "the service's copies (step 45): a snapshot made on the service's own connection",
    "lighthouse/core/db/copy.py": "an instance's copies of a server's databases (step 45, R3): their one writer, and the "
                               "database service of that folder",
    "lighthouse/agents/execution/harnesses/agy/record.py": "Antigravity's own database, not Lighthouse's",
    "lighthouse/cli/migrate_galaxia.py": "the one-time migration of a home from before the rename: run with nothing of "
                                         "Lighthouse's running, no database service among it (refused while a lock "
                                         "in the home is held)",
}

# Each additional exception records the exact operation and its owning function. For a URI assigned just before
# the open, include the assignment so a change from read-only or existing-file mode needs review as well.
EXACT_OPENS = {
    "lighthouse/agents/knowledge/state/follow.py": [  # Rebuildable follower snapshot outside the replica.
        ("Follower._snapshot", "with closing(sqlite3.connect(file, timeout=0.1)) as conn, conn:"),
    ],
    "lighthouse/agents/execution/runtime/local_records.py": [  # Agent-owned journal outside the replica, writable offline.
        ("LocalRecords._open", "conn = sqlite3.connect(self.file, timeout=8, isolation_level=None)"),
    ],
    "lighthouse/agents/context/store/measurements.py": [  # The context worker's durable journal, outside the replica.
        ("Measurements._local", "conn = sqlite3.connect(self.path, timeout=8)"),
    ],
    "lighthouse/agents/context/store/owner.py": [  # The context worker's own log, reads and atomic unpublished seed.
        ("readonly", 'return sqlite3.connect(Path(path).absolute().as_uri() + "?mode=ro", uri=True, timeout=8)'),
        ("_seed_pair", "with closing(readonly(source)) as replica, closing(sqlite3.connect(pair / name)) as dest:"),
        ("connect", 'conn = sqlite3.connect(path / "context.db", factory=Connection, timeout=8)'),
        ("connect", 'conn.execute("ATTACH DATABASE ? AS log", (str(path / "log.db"),))'),
        ("ReadOverlay.__init__", 'self.conn.execute("ATTACH DATABASE ? AS log", ((path / "log.db").as_uri() + "?mode=ro",))'),
        ("apply_measurements", 'path = (folder(home) / "current" / "context.db").as_uri() + "?mode=rw"\n'
         'with closing(sqlite3.connect(path, uri=True, timeout=8)) as conn, conn:'),
    ],
    "lighthouse/agents/context/store/owner_scope.py": [  # Scope changes write the owner pair and read the mirror in one transaction.
        ("check", 'with closing(sqlite3.connect(path, timeout=8)) as conn, conn:'),
        ("_restrict", 'with closing(sqlite3.connect(path, uri=True, timeout=8)) as conn, conn:'),
        ("_restrict", 'conn.execute("ATTACH DATABASE ? AS replica", (Path(source).as_uri() + "?mode=ro",))'),
    ],
    "lighthouse/core/db/server_move.py": [  # Existing standby or former server files while ordinary writers are fenced.
        ("_prepare_database", 'with closing(sqlite3.connect(Path(path).as_uri() + "?mode=rw", uri=True, isolation_level=None)) as conn:'),
        ("reuse_as_copy", 'path = Path(data, rel).as_uri() + "?mode=rw"\n'
         'with closing(sqlite3.connect(path, uri=True, isolation_level=None)) as conn:'),
    ],
    "lighthouse/core/db/write_gate.py": [  # In the database service process, under the pause or fence.
        ("Gate._positions", 'path = Path(self.home, rel).resolve().as_uri() + "?mode=ro"\n'
         'with closing(sqlite3.connect(path, uri=True, timeout=2.0)) as conn:'),
        ("Gate.handoff_database", 'path = Path(self.home, db).resolve().as_uri() + "?mode=ro"\n'
         'with closing(sqlite3.connect(path, uri=True, timeout=2.0)) as conn:'),
    ],
}

#: The direct opens still to switch to the clients: file -> (its opens, the phase that switches it).
TO_SWITCH = {
    "lighthouse/agents/context/ops.py": (1, 5),                    # log.db's readers (5)
    "lighthouse/core/log/query.py": (2, 5),                        # and what opens through its `connect`: agents/db.py's
                                                                # group_db and kept_group_db (step 39c: kept open)
    "lighthouse/core/log/writes.py": (2, 5),
    "lighthouse/agents/knowledge/feed.py": (1, 5),
    "lighthouse/agents/knowledge/agents/placement.py": (1, 5),
    "lighthouse/agents/knowledge/history/watched.py": (1, 5),
    "lighthouse/agents/organization/members.py": (2, 5),
    "lighthouse/agents/execution/harnesses/launching.py": (1, 5),
    "lighthouse/cli/config.py": (1, 5),
    "lighthouse/testing/home.py": (1, 5),                          # the test harness's homes
}

SKIP_DIRS = {"node_modules", "dist", "__pycache__", ".venv", "sdk"}


def opens_by_file():
    found = {}
    top = os.path.join(ROOT, "lighthouse")
    for folder, dirs, files in os.walk(top):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS and not d.startswith(".")]
        rel_folder = os.path.relpath(folder, ROOT)
        if rel_folder.split(os.sep)[:3] == ["lighthouse", "platform", "test"]:
            continue
        for name in files:
            if not name.endswith((".py", ".ts", ".mjs")) or name.endswith((".test.ts", ".gen.ts")):
                continue
            path = os.path.join(folder, name)
            with open(path, encoding="utf-8", errors="replace") as fh:
                n = len(OPENS.findall(fh.read()))
            if n:
                found[os.path.relpath(path, ROOT).replace(os.sep, "/")] = n
    return found


def operations(source):
    """Count opens by enclosing function and the statement that determines the operation."""
    found = Counter()
    functions = {}
    for node in ast.parse(source).body:
        prefix = f"{node.name}." if isinstance(node, ast.ClassDef) else ""
        for fn in node.body if prefix else [node]:
            if isinstance(fn, ast.FunctionDef):
                functions.update((line, prefix + fn.name) for line in range(fn.lineno, fn.end_lineno + 1))
    previous = ""
    for line_no, line in enumerate(source.splitlines(), 1):
        line = line.strip()
        matches = len(OPENS.findall(line))
        if matches:
            opener = previous + "\n" + line if previous.startswith("path = ") and "?mode=" in previous else line
            found[functions.get(line_no, "<module>"), opener] += matches
        previous = line
    return found


def exact_differences(source, allowed):
    found = operations(source)
    expected = Counter(allowed)
    return found - expected, expected - found


class GuardTest(unittest.TestCase):
    def test_nothing_new_opens_a_database_behind_the_service(self):
        found = opens_by_file()
        problems = []
        for path, n in sorted(found.items()):
            if path in ALLOWED or path in EXACT_OPENS:
                continue
            listed = TO_SWITCH.get(path)
            if listed is None:
                problems.append(f"{path} opens a database itself ({n}x): read and write it through the database "
                                f"service's client (lighthouse/core/db/client.py, or the platform's db_client.ts)")
            elif n > listed[0]:
                problems.append(f"{path} opens a database itself {n}x, {n - listed[0]} more than before step 38's "
                                f"phase {listed[1]} switches it: open it through the service's client")
        self.assertEqual(problems, [], "\n" + "\n".join(problems))

    def test_each_special_database_open_is_accounted_for(self):
        for path, allowed in EXACT_OPENS.items():
            with self.subTest(path=path):
                source = (Path(ROOT) / path).read_text(encoding="utf-8")
                unexpected, stale = exact_differences(source, allowed)
                self.assertEqual((unexpected, stale), (Counter(), Counter()))

    def test_exact_sites_require_the_right_mode_count_and_function(self):
        lines = ['    path = destination.as_uri() + "?mode=ro"',
                 '    conn = sqlite3.connect(path, uri=True)']
        site = ("read", "\n".join(line.strip() for line in lines))
        source = "def read(destination):\n" + "\n".join(lines)
        self.assertEqual(exact_differences(source, [site]), (Counter(), Counter()))
        for changed in (source.replace("?mode=ro", "?mode=rw"), source.replace("def read", "def write")):
            unexpected, stale = exact_differences(changed, [site])
            self.assertEqual((sum(unexpected.values()), stale), (1, Counter([site])))
        unexpected, stale = exact_differences(source + "\n" + "\n".join(lines), [site])
        self.assertEqual((unexpected, stale), (Counter([site]), Counter()))

    def test_the_list_says_what_is_left(self):
        found = opens_by_file()
        stale = [f"{path}: listed with {n} open(s), has {found.get(path, 0)} -- take it off TO_SWITCH (or lower it)"
                 for path, (n, _) in TO_SWITCH.items() if found.get(path, 0) < n]
        self.assertEqual(stale, [], "\n" + "\n".join(stale))
        missing = [p for p in ALLOWED if p not in found]
        self.assertEqual(missing, [], "ALLOWED names a file that opens no database now")


if __name__ == "__main__":
    unittest.main()
