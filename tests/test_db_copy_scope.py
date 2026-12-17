"""Every table of a home's databases has a rule saying what a copy by group keeps of it (lighthouse/core/db/scope.py;
DESIGN.md step 45, R2): a table with none is sent empty -- safe, but what an instance on another machine reads of it
is then nothing, so a table added without a rule fails here first. The home's databases as a platform, its agent
service and its log service make them, and the context side's as its schema does."""

import os
import sqlite3
import sys
import tempfile
import unittest
from contextlib import closing

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import _suite_home  # noqa: E402,F401 - the suite's home, never the user's, before anything reads one
from lighthouse.agents.context.store import schema as context_schema  # noqa: E402
from lighthouse.core import home as homes  # noqa: E402
from lighthouse.core.db import changes as C  # noqa: E402
from lighthouse.core.db import scope  # noqa: E402
from lighthouse.testing.home import HomeBase  # noqa: E402
from lighthouse.testing.platform import Platform  # noqa: E402


class EveryTableHasARule(HomeBase):
    def test_every_table_of_a_started_home(self):
        d = Platform().within(self)
        with d.system() as system:
            # A new platform creates its store on the first write. Loading the group's apps
            # also runs the filing migration, which creates its own tables on demand.
            self.assertTrue(system.value("tree.make", {"name": "Scope fixture"})["made"])
            system.value("home.read", {"topics": ["instances"]})
        platform_db = os.path.join(self.data, "lighthouse.db")
        context = homes.context_db(self.home)
        os.makedirs(os.path.dirname(context), exist_ok=True)
        c = sqlite3.connect(context, isolation_level=None)
        try:
            context_schema.create(c)
        finally:
            c.close()
        missing = {}
        for path in (homes.log_db(self.home), platform_db, homes.agents_db(self.home), context):
            if not os.path.exists(path):
                missing[os.path.basename(path)] = ["(no database made)"]
                continue
            c = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
            try:
                names = [n for n, _ in C.tables(c)]
            finally:
                c.close()
            if path == platform_db:
                self.assertFalse({"nodes", "app_agents_filed", "app_agents_folder"} - set(names),
                                 "the platform did not initialize the tree and app-agent tables")
            rules = scope.keep(path)
            lacking = sorted(n for n in names if n not in rules)
            if lacking:
                missing[os.path.basename(path)] = lacking
        self.assertEqual(missing, {}, "tables with no rule in lighthouse/core/db/scope.py's RULES (a copy by group "
                                      "sends them empty): say what of each a copy keeps")


class AppAgentScope(unittest.TestCase):
    def test_filing_marks_follow_groups_and_the_server_folder_pointer_stays_home(self):
        with tempfile.TemporaryDirectory() as tmp, closing(sqlite3.connect(":memory:", isolation_level=None)) as src:
            src.executescript("""
                CREATE TABLE nodes (id TEXT PRIMARY KEY, parent TEXT, grp TEXT);
                CREATE TABLE items (item TEXT PRIMARY KEY, node TEXT);
                CREATE TABLE app_agents_filed (group_name TEXT PRIMARY KEY, at TEXT NOT NULL);
                CREATE TABLE app_agents_folder (one INTEGER PRIMARY KEY, node TEXT NOT NULL);
                INSERT INTO nodes VALUES ('chosen-folder', NULL, NULL), ('private-folder', NULL, NULL);
                INSERT INTO items VALUES ('chosen-actor', 'chosen-folder'), ('private-actor', 'private-folder');
                INSERT INTO app_agents_filed VALUES ('chosen', 'first'), ('private', 'second');
                INSERT INTO app_agents_folder VALUES (1, 'private-folder');
            """)
            scope.prepare(src, ["chosen-actor"], ["chosen"])
            replica = os.path.join(tmp, "lighthouse.db")
            C.snapshot(src, replica, keep=scope.keep(replica))
            with closing(sqlite3.connect(replica)) as copy:
                self.assertEqual(copy.execute("SELECT * FROM app_agents_filed").fetchall(), [("chosen", "first")])
                self.assertEqual(copy.execute("SELECT id FROM nodes").fetchall(), [("chosen-folder",)])
                self.assertEqual(copy.execute("SELECT * FROM app_agents_folder").fetchall(), [])


if __name__ == "__main__":
    unittest.main()
