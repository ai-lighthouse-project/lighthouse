"""The settings every Lighthouse instance of one server shares (DESIGN.md, step 43, I4; lighthouse/agents/execution/runtime/shared_settings.py):
config.toml's SHARED keys and each group's file kept in the server's agents.db, each instance's files kept in step with
them; what names a path or a port on an instance's machine, or runs code there, never shared -- no secret in the
database; an instance's file that differed at its switch kept beside it, no setting lost; a whole home's files alone, as
before. Every test on a server's folder and instance homes of its own (core's home.py `point_at`), never the user's."""

import json
import os
import sys
import tempfile
import unittest

TESTS = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(TESTS)
sys.path.insert(0, ROOT)
sys.path.insert(0, TESTS)

import _suite_home  # noqa: E402,F401 - the suite's home, never the user's, before anything reads one

from lighthouse.agents import db  # noqa: E402
from lighthouse.agents.execution.runtime import agents, instances  # noqa: E402
from lighthouse.agents.execution.runtime import shared_settings as shared  # noqa: E402
from lighthouse.agents.settings import files  # noqa: E402
from lighthouse.core import home as homes  # noqa: E402

CONFIG_A = """# the home's settings
[context]
policy = "proactive_context_manager"   # a new group's policy
workers = 3

[context.model]
model = "claude-code/sonnet"
api_base = "http://127.0.0.1:4000"
key_env = "MY_KEY"

[start]
group = "default"

[agents]
trust_folders = ["/Users/a/work"]

[harnesses.claude]
command = ["claude"]
port = 4113
env = { SECRET_KEY = "not-for-the-database" }

[groups]
context_sources = ["file_activity"]
"""

CONFIG_B = """[context]
policy = "proactive_context_manager"

[context.model]
model = ""

[harnesses.claude]
command = ["/opt/b/claude"]
port = 5113
"""

GROUP = """# The group default
policy = "proactive_context_manager"
context_sources = ["file_activity"]

[options]
"""


def read(path):
    with open(path, encoding="utf-8") as fh:
        return fh.read()


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)
    st = os.stat(path)                                   # (a change seen even within the same clock tick)
    os.utime(path, ns=(st.st_atime_ns, st.st_mtime_ns + 1_000_000))


class Split(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="gx-shared-settings-")
        self.addCleanup(self.tmp.cleanup)
        self.server = os.path.join(self.tmp.name, "srv")
        self.a, self.b = os.path.join(self.tmp.name, "a"), os.path.join(self.tmp.name, "b")
        homes.mark_server(self.server)
        for h in (self.a, self.b):
            os.makedirs(os.path.join(h, "groups"))
            homes.point_data(h, self.server)
        write(files.config_file(self.a), CONFIG_A)
        write(os.path.join(self.a, "groups", "default.toml"), GROUP)
        write(files.config_file(self.b), CONFIG_B)
        self.saved = homes.point_at(self.a)
        self.addCleanup(homes.point_at, self.saved)
        was = agents.own_instance
        self.addCleanup(setattr, agents, "own_instance", was)
        agents.own_instance = None

    def at(self, home):
        homes.point_at(home)
        instances.register(home)
        return home

    def rows(self):
        with db.reading() as conn:
            return {r[0]: (r[1], r[2]) for r in conn.execute("SELECT name, body, version FROM shared_settings")}


class SwitchTest(Split):
    def test_the_first_instance_gives_its_shared_keys_and_groups_and_nothing_of_its_machine(self):
        said = shared.switch(self.at(self.a))
        rows = self.rows()
        self.assertEqual(sorted(rows), ["config", "group/default"])
        body = json.loads(rows["config"][0])
        self.assertEqual(body, {"context": {"policy": "proactive_context_manager"},
                                "context.model": {"model": "claude-code/sonnet"}, "start": {"group": "default"},
                                "groups": {"context_sources": ["file_activity"]}})
        for never in ("not-for-the-database", "SECRET_KEY", "4113", "127.0.0.1", "MY_KEY", "/Users/a/work",
                      "workers", "harnesses"):
            self.assertNotIn(never, rows["config"][0])
        self.assertEqual(rows["group/default"][0], GROUP)
        self.assertEqual(read(files.config_file(self.a)), CONFIG_A)          # its own file as it was
        self.assertIn("config: given to the server", said)

    def test_another_instances_differing_file_kept_beside_and_the_servers_written_in_its_place(self):
        shared.switch(self.at(self.a))
        said = shared.switch(self.at(self.b))
        kept = files.config_file(self.b) + shared.BEFORE
        self.assertEqual(read(kept), CONFIG_B)                                  # no setting lost
        now = read(files.config_file(self.b))
        self.assertIn('model = "claude-code/sonnet"', now)
        self.assertIn('[start]\ngroup = "default"', now)
        self.assertIn('command = ["/opt/b/claude"]\nport = 5113', now)          # its machine's own, as it was
        self.assertNotIn("4113", now)
        self.assertEqual(read(os.path.join(self.b, "groups", "default.toml")), GROUP)   # the group: B has it now
        self.assertTrue(any("[context.model] model" in s and shared.BEFORE in s for s in said), said)

    def test_two_instances_switching_from_the_same_settings_keep_nothing_beside(self):
        write(files.config_file(self.b), CONFIG_A.replace("4113", "5113"))
        shared.switch(self.at(self.a))
        self.assertEqual(shared.switch(self.at(self.b)), [])
        self.assertFalse(os.path.exists(files.config_file(self.b) + shared.BEFORE))


class SyncTest(Split):
    def setUp(self):
        super().setUp()
        shared.switch(self.at(self.a))
        shared.switch(self.at(self.b))

    def test_a_change_on_one_reaches_the_other_its_comments_and_own_keys_kept(self):
        homes.point_at(self.a)
        text = read(files.config_file(self.a)).replace('policy = "proactive_context_manager"', 'policy = "mine"')
        write(files.config_file(self.a), text)
        self.assertTrue(shared.sync(self.a))
        self.assertEqual(json.loads(self.rows()["config"][0])["context"]["policy"], "mine")
        homes.point_at(self.b)
        self.assertTrue(shared.sync(self.b))
        now = read(files.config_file(self.b))
        self.assertIn('policy = "mine"', now)
        self.assertIn("port = 5113", now)
        self.assertEqual(shared.sync(self.b), [])                               # nothing new: nothing done
        self.assertEqual(shared.sync(self.a), [])
        self.assertIn('policy = "mine"   # a new group\'s policy', read(files.config_file(self.a)))   # (its comment kept)

    def test_each_instance_changing_another_key_both_kept(self):
        homes.point_at(self.a)
        write(files.config_file(self.a), read(files.config_file(self.a)).replace('group = "default"', 'group = "ga"'))
        homes.point_at(self.b)
        write(files.config_file(self.b), read(files.config_file(self.b)).replace(
            'model = "claude-code/sonnet"', 'model = "claude-code/haiku"'))
        homes.point_at(self.a)
        shared.sync(self.a)
        homes.point_at(self.b)
        shared.sync(self.b)                                                     # (both changed since: merged)
        homes.point_at(self.a)
        shared.sync(self.a)
        body = json.loads(self.rows()["config"][0])
        self.assertEqual((body["start"]["group"], body["context.model"]["model"]), ("ga", "claude-code/haiku"))
        for h in (self.a, self.b):
            now = read(files.config_file(h))
            self.assertIn('group = "ga"', now)
            self.assertIn('model = "claude-code/haiku"', now)

    def test_a_group_made_on_one_is_the_others_too(self):
        homes.point_at(self.b)
        write(os.path.join(self.b, "groups", "lab.toml"), GROUP.replace("default", "lab"))
        self.assertIn("group/lab: this instance's change given to the server (version 1)", shared.sync(self.b))
        homes.point_at(self.a)
        shared.sync(self.a)
        self.assertEqual(read(os.path.join(self.a, "groups", "lab.toml")), GROUP.replace("default", "lab"))

    def test_a_file_mid_edit_not_toml_is_not_given(self):
        homes.point_at(self.a)
        write(files.config_file(self.a), "[context\npolicy = ")
        self.assertEqual(shared.sync(self.a), [])
        self.assertEqual(json.loads(self.rows()["config"][0])["context"]["policy"], "proactive_context_manager")

    def test_a_config_made_after_the_switch_from_a_template_takes_the_servers(self):
        c = os.path.join(self.tmp.name, "c")
        os.makedirs(c)
        homes.point_data(c, self.server)
        shared.switch(self.at(c))                                               # (no config.toml yet)
        write(files.config_file(c), CONFIG_B)                                   # made from its template, later
        said = shared.sync(c)
        self.assertIn('model = "claude-code/sonnet"', read(files.config_file(c)))
        self.assertEqual(read(files.config_file(c) + shared.BEFORE), CONFIG_B)
        self.assertTrue(any(shared.BEFORE in s for s in said), said)
        self.assertEqual(json.loads(self.rows()["config"][0])["context.model"]["model"], "claude-code/sonnet")


class WholeHomeTest(unittest.TestCase):
    def test_a_whole_home_keeps_its_files_alone(self):
        with tempfile.TemporaryDirectory(prefix="gx-whole-") as whole:
            write(files.config_file(whole), CONFIG_A)
            saved = homes.point_at(whole)
            try:
                self.assertFalse(shared.sharing(whole))
                self.assertEqual((shared.switch(whole), shared.sync(whole)), ([], []))
                self.assertEqual(read(files.config_file(whole)), CONFIG_A)
                self.assertFalse(os.path.exists(os.path.join(whole, shared.STATE)))
                with db.reading() as conn:
                    self.assertTrue(conn is None or not db.has(conn, shared.TABLE))
            finally:
                homes.point_at(saved)


if __name__ == "__main__":
    unittest.main()
