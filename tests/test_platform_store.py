"""The agent layer's store (lighthouse/agents/db.py): the agent layer's database, agent.db -- every table declared once,
made at its first write and given its columns since, what each does when an actor moves group, a group is merged or an
actor is discarded, and a locked database never read as nothing kept. (The application's own database:
test_application_store.py.)"""
import os
import re
import sqlite3
import sys
import tempfile
import unittest
import unittest.mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import _suite_home  # noqa: E402,F401 - the suite's home, never the user's, before anything reads one
from lighthouse.agents.organization import kept_scopes as scopes  # noqa: E402
from lighthouse.agents.organization import merged as merges  # noqa: E402
from lighthouse.agents import db as store  # noqa: E402
from lighthouse.agents.execution.runtime import agents as agents_table  # noqa: E402
from lighthouse.core import home as platform_home  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
#: Where the modules that keep agent.db's tables are: the agent layer and its kit for the home, store.py's (the
#: application keeps its own in a database of its own: lighthouse/platform/src/shared/store.ts).
PACKAGES = (os.path.join("lighthouse", "agents"),)
#: Tables in separate local databases, outside agent.db's ownership and migration rules.
LOCAL_TABLES = {
    "lighthouse.agents.execution.runtime.session_sync": {"pending", "revisions", "active_runs", "retired_runs", "refused",
                                                      "owed_claims"},
    "lighthouse.agents.execution.runtime.local_records": {"journal", "refused", "discard_intents"},
    "lighthouse.agents.knowledge.state.follow": {"snapshot_scope"},        # (its own cache file's, beside its snapshot)
}
#: The tables agent branches kept (removed since), as a home from before has them: left as they are -- another
#: platform on the same home may still keep them -- never read, moved, merged or discarded here.
BRANCH_TABLES = """CREATE TABLE IF NOT EXISTS projects (
    gatherer TEXT NOT NULL, path TEXT NOT NULL, remote TEXT, added REAL NOT NULL, PRIMARY KEY (gatherer, path));
CREATE TABLE IF NOT EXISTS branches (
    session_id TEXT PRIMARY KEY, gatherer TEXT NOT NULL, project TEXT NOT NULL, worktree TEXT NOT NULL,
    branch TEXT NOT NULL, start TEXT NOT NULL, started_on TEXT, approve INTEGER NOT NULL DEFAULT 0, created REAL NOT NULL);
CREATE TABLE IF NOT EXISTS branch_files (
    session_id TEXT NOT NULL, path TEXT NOT NULL, base TEXT, held TEXT NOT NULL DEFAULT '{}',
    PRIMARY KEY (session_id, path));"""


def old_branch_rows(table, **row):
    """A row put in one of BRANCH_TABLES of the agent layer's database, as the platform kept them before: made first."""
    os.makedirs(os.path.dirname(store.path()), exist_ok=True)
    conn = sqlite3.connect(store.path(), isolation_level=None)
    try:
        conn.executescript(BRANCH_TABLES)
        conn.execute(f"INSERT INTO {table} ({', '.join(row)}) VALUES ({', '.join('?' * len(row))})", tuple(row.values()))
    finally:
        conn.close()


class StoreBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.was = platform_home.point_at(self.tmp.name)

    def tearDown(self):
        platform_home.point_at(self.was)
        self.tmp.cleanup()

    def rows(self, table, *columns):
        with store.reading() as conn:
            return sorted(conn.execute(f"SELECT {', '.join(columns or ('group_name',))} FROM {table}"))

    def put(self, table, **row):
        with store.transaction(table) as conn:
            conn.execute(f"INSERT INTO {table} ({', '.join(row)}) VALUES ({', '.join('?' * len(row))})", tuple(row.values()))

    def session(self, sid, gatherer):
        self.put("sessions", session_id=sid, group_name=gatherer, harness="claude", cwd="/", permission_mode="auto",
                 created_at="2026-01-01", status="stopped")

    def branch(self, sid, gatherer):
        """An agent branch's row, as a home from before keeps it (BRANCH_TABLES)."""
        old_branch_rows("branches", session_id=sid, gatherer=gatherer, project="/p", worktree=f"/w/{sid}",
                        branch=f"ag/{sid}", start="main", created=0)


class DeclaredTest(StoreBase):
    def test_every_table_the_platform_makes_is_declared_by_a_module_the_store_loads(self):
        made, owners = set(), set()
        for package in PACKAGES:
            for folder, dirs, names in os.walk(os.path.join(ROOT, package)):
                dirs[:] = [d for d in dirs if d not in ("__pycache__", "static", "vendor")
                           and os.path.join(folder, d) != os.path.join(ROOT, "lighthouse", "agents", "context")]
                for name in names:
                    path = os.path.join(folder, name)
                    if name.endswith(".py") and os.path.relpath(path, ROOT) != os.path.join("lighthouse", "agents", "store", "db.py"):
                        with open(path, encoding="utf-8") as fh:
                            found = re.findall(r"CREATE TABLE IF NOT EXISTS (\w+)", fh.read())
                        module = os.path.relpath(path, ROOT)[:-3].replace(os.sep, ".")
                        found = set(found) - LOCAL_TABLES.get(module, set())
                        made |= found
                        if found:
                            owners.add(module)
        with store.transaction() as conn:                 # loads every owner (a move, merge or discard does)
            list(store._present(conn))
        self.assertEqual(owners, set(store.OWNERS))
        self.assertEqual(made, set(store.TABLES))

    def test_a_table_naming_a_group_says_what_a_merge_does_to_it(self):
        with self.assertRaisesRegex(ValueError, "names a group"):
            store.table("t_unsaid", "CREATE TABLE IF NOT EXISTS t_unsaid (group_name TEXT NOT NULL, x TEXT)")
        self.assertNotIn("t_unsaid", store.TABLES)
        try:                                              # a name with "gatherer" in it is no column of one
            store.table("t_gatherer_like", "CREATE TABLE IF NOT EXISTS t_gatherer_like (id INTEGER, name TEXT)")
        finally:
            store.TABLES.pop("t_gatherer_like", None)


class MadeTest(StoreBase):
    def test_nothing_is_made_by_a_read(self):
        self.assertEqual((merges.stored(), scopes.every()), ({}, {}))
        self.assertFalse(os.path.exists(store.path()))
        self.session("c1", "g")
        with store.reading() as conn:
            self.assertFalse(store.has(conn, "merged_groups"))   # its table not made yet

    def test_a_table_from_before_is_given_the_columns_added_since(self):
        from lighthouse.agents.execution.runtime import sessions
        os.makedirs(os.path.dirname(store.path()))            # the agent layer's own folder
        conn = sqlite3.connect(store.path())
        conn.execute(agents_table.SCHEMA[:agents_table.SCHEMA.index(",\n    kept")] + "\n)")   # the columns before `kept`
        conn.commit()
        conn.close()
        store.write("sessions").close()
        with store.reading() as conn:
            self.assertIn("kept", store.columns(conn, "sessions"))

    def test_a_table_made_again_by_another_is_looked_at_again(self):
        store.write("merged_groups").close()
        conn = sqlite3.connect(store.path())
        conn.execute("DROP TABLE merged_groups")
        conn.commit()
        conn.close()
        store.write("merged_groups").close()              # the schema changed since: made again, not taken as there
        with store.reading() as conn:
            self.assertTrue(store.has(conn, "merged_groups"))


class RemadeTest(StoreBase):
    def test_a_file_made_again_at_the_same_path_is_prepared_again_whatever_its_inode_and_schema_version(self):
        """The database deleted and made again at its path, an older table in it: its columns added since are added,
        though the new file has the old one's inode (Linux gives a freed inode out again) and schema version."""
        from lighthouse.agents.execution.runtime import sessions
        conn = store.write("sessions")                        # made, and known to this process as prepared
        conn.close()
        st = os.stat(store.path())
        with store.reading() as c:
            version = c.execute("PRAGMA schema_version").fetchone()[0]
        os.remove(store.path())
        conn = sqlite3.connect(store.path())
        conn.execute(agents_table.SCHEMA[:agents_table.SCHEMA.index(",\n    kept")] + "\n)")   # the columns before `kept`
        conn.execute(f"PRAGMA schema_version = {version}")    # as the old file's
        conn.commit()
        conn.close()
        real, path = os.stat, store.path()                  # (the path asked first: finding it stats data.json)
        same = lambda p, *a, **k: st if p == path else real(p, *a, **k)   # noqa: E731 -- the old inode
        with unittest.mock.patch.object(store.os, "stat", same):
            conn = store.write("sessions")
            try:
                self.assertIn("kept", store.columns(conn, "sessions"))
            finally:
                conn.close()


class FollowTest(StoreBase):
    def test_an_actor_that_moves_leaves_its_row_and_its_old_branch(self):
        for c in ("c1", "c2"):
            self.session(c, "a")
            self.branch(c, "a")
        with store.transaction() as conn:
            store.move_actors(conn, "a", "b", ["c1", "app:notes"])
        # an agent's row keeps the group it was started in: its group now is the log's record (the store's groups.py)
        self.assertEqual(self.rows("sessions", "group_name", "session_id"), [("a", "c1"), ("a", "c2")])
        self.assertEqual(self.rows("branches", "gatherer", "session_id"), [("a", "c1"), ("a", "c2")])   # not read

    def test_a_group_merged_into_another_is_followed_as_each_table_says(self):
        self.session("c1", "a")
        self.branch("c1", "a")
        old_branch_rows("projects", gatherer="a", path="/p", remote=None, added=1)
        old_branch_rows("projects", gatherer="a", path="/q", remote=None, added=1)
        old_branch_rows("projects", gatherer="b", path="/p", remote="kept", added=2)
        self.put("watches", group_name="a", watcher="w", target="c1", created=0)
        with store.transaction() as conn:
            store.merge_group(conn, "a", "b")
        self.assertEqual(self.rows("sessions"), [("b",)])                          # an actor's rows: the group's now
        self.assertEqual((self.rows("branches", "gatherer"), self.rows("projects", "gatherer", "path", "remote")),   # left as
                         ([("a",)], [("a", "/p", None), ("a", "/q", None), ("b", "/p", "kept")]))    # they were
        self.assertEqual(self.rows("watches"), [("a",)])  # a watch follows its actors itself (coordination's watches.py)

    def test_a_discarded_actor_s_rows_go_but_its_old_branch_stays(self):
        self.session("c1", "a")
        self.branch("c1", "a")
        with store.transaction() as conn:
            store.discard_actor(conn, "a", "c1")
        self.assertEqual((self.rows("sessions"), self.rows("branches", "gatherer")), ([], [("a",)]))


class LockedTest(StoreBase):
    def test_a_locked_database_is_an_error_not_nothing_kept(self):
        self.session("c1", "g")
        hold = sqlite3.connect(store.path(), isolation_level=None)
        hold.execute("BEGIN EXCLUSIVE")
        self.addCleanup(hold.close)
        with unittest.mock.patch.object(store, "TIMEOUT", 0.1):
            for read in (merges.stored, scopes.every):
                with self.subTest(read=read.__module__):
                    with self.assertRaisesRegex(sqlite3.OperationalError, "locked"):
                        read()
        hold.execute("ROLLBACK")
        self.assertEqual(self.rows("sessions", "session_id"), [("c1",)])


if __name__ == "__main__":
    unittest.main()
