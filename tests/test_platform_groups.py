"""The groups' home other tests borrow (GroupsTest: test_coordination_application's), and `lighthouse groups`. (Moving
actors and folders between groups as the Python server's list did it -- its folders, titles and apps -- went with that
server, step 15.12a: the platform's are its own tests' and the conformance suite's; the agent layer's move,
merge and split are tested through a fake application's side, test_coordination_application's.)"""
import os
import sqlite3
import sys
import unittest
import unittest.mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import _suite_home  # noqa: E402,F401 - the suite's home, never the user's, before anything reads one
from lighthouse.agents.context.store import paths  # noqa: E402
from lighthouse.agents.knowledge.agents import placement  # noqa: E402
from lighthouse.agents.organization import members as store_groups  # noqa: E402
from lighthouse.agents.execution.runtime import sessions  # noqa: E402
from lighthouse.agents import db as store  # noqa: E402
from lighthouse.agents.service import where  # noqa: E402
from replies import insert  # noqa: E402
import test_home_db  # noqa: E402


class GroupsTest(unittest.TestCase):
    """Groups `a` (c1, c3) and `b` (c2) in the home's one database; records put in by ag as the platform would. No test
    of its own: the home other modules' tests borrow."""

    def setUp(self):
        test_home_db.MergedHomeTest.setUp(self)
        self.addCleanup(test_home_db.MergedHomeTest.tearDown, self)
        self.recorded = []
        patch = unittest.mock.patch.object(store_groups, "insert", side_effect=self.insert)
        patch.start()
        self.addCleanup(patch.stop)
        self.registry = sessions.Sessions()
        self.addCleanup(self.registry.close)

    def insert(self, gatherer, events):
        """actions.insert, in this process: each event in the channel its own properties name."""
        self.recorded.append((gatherer, events))
        insert(self.m, gatherer, {}, events)
        return [None] * len(events)

    def events(self, kind):
        return [e for _, events in self.recorded for e in events if e["type"] == kind]

    def members(self, group):
        conn = store.group_db(group)
        try:
            return sorted(placement.members(conn, group))
        finally:
            conn.close()

    def made(self, name):
        """sessions.new_gatherer, as `ag new` makes a group here: its config."""
        os.makedirs(paths.TRACE_DIR, exist_ok=True)
        with open(os.path.join(paths.TRACE_DIR, name + ".toml"), "w") as fh:
            fh.write('policy = "proactive_context_manager"\n')
        return {"name": name}

    def rows(self, table):
        """A table's rows: the application's in its own database (<home>/lighthouse.db: saved, tasked, ...), the agent
        layer's in its own."""
        mine = os.path.join(where.home(), "lighthouse.db")
        for path in (mine, store.path()):
            if not os.path.exists(path):
                continue
            conn = sqlite3.connect(path)
            try:
                if conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?", (table,)).fetchone():
                    return sorted(conn.execute(f"SELECT group_name, channel FROM {table}"))
            finally:
                conn.close()
        return []


class GroupsCliTest(unittest.TestCase):
    """lighthouse/cli/groups.py: what it asks the platform, and what it prints."""

    def run_cli(self, *argv, said=("It is said.",)):
        from lighthouse.cli import actors as cli_actors, groups as cli
        out = []
        with unittest.mock.patch.object(cli_actors, "platform_url", return_value="http://d"), \
                unittest.mock.patch.object(cli_actors, "ask", return_value={"said": list(said)}) as ask, \
                unittest.mock.patch("builtins.print", side_effect=lambda *a, **k: out.append(" ".join(map(str, a)))):
            code = cli.main(list(argv))
        return code, ask.call_args, out

    def test_each_command_asks_the_platform_and_prints_what_it_says(self):
        code, call, out = self.run_cli()
        self.assertEqual((code, call.args, call.kwargs, out), (0, ("http://d", "manage", {"op": "list", "dry_run": False}),
                                                               {"api": "groups"}, ["It is said."]))
        _, call, out = self.run_cli("--dry-run", "folder", "making_ag/Work", "own")
        self.assertEqual(call.args[2], {"op": "folder", "path": "making_ag/Work", "to": "own", "dry_run": True})
        self.assertEqual(out, ["It is said.", "Nothing changed (--dry-run)."])
        _, call, _ = self.run_cli("merge", "b", "a", "--folder", "Work", "--keep")
        self.assertEqual(call.args[2], {"op": "merge", "group": "b", "into": "a", "folder": "Work", "keep": True,
                                        "dry_run": False})
        _, call, _ = self.run_cli("actor", "c1", "alone", "--dry-run")
        self.assertTrue(call.args[2]["dry_run"])
        _, call, _ = self.run_cli("actor", "c1", "alone")
        self.assertEqual(call.args[2], {"op": "actor", "actor": "c1", "to": "alone", "dry_run": False})

    def test_a_group_setting_and_a_regroup_are_asked_by_name(self):
        """Step 35: `set` (op "group": a folder's group setting, --move), `actor <id> <group>` and `app <id> <group>`
        (a regroup, staying where it is filed)."""
        _, call, out = self.run_cli("set", "making_ag/Work", "lab", "--move", "--dry-run")
        self.assertEqual(call.args[2], {"op": "group", "path": "making_ag/Work", "group": "lab", "move": True,
                                        "dry_run": True})
        self.assertEqual(out, ["It is said.", "Nothing changed (--dry-run)."])
        _, call, _ = self.run_cli("set", "making_ag/Work", "unset")
        self.assertEqual(call.args[2], {"op": "group", "path": "making_ag/Work", "group": "", "dry_run": False})
        _, call, _ = self.run_cli("set", "making_ag", "alone")
        self.assertEqual(call.args[2]["group"], "alone")
        _, call, _ = self.run_cli("actor", "c1", "lab")
        self.assertEqual(call.args[2], {"op": "actor", "actor": "c1", "to": "lab", "dry_run": False})
        _, call, _ = self.run_cli("app", "1212", "lab", "--dry-run")
        self.assertEqual(call.args[2], {"op": "app", "app": "1212", "to": "lab", "dry_run": True})


if __name__ == "__main__":
    unittest.main()
