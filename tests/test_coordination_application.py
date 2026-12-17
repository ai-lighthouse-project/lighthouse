"""The application's side, as coordination asks it (lighthouse/agents/model/ports.py): coordination and groups driven by
a fake one -- what they read of it, what they ask of it, and what they tell it when groups change -- while the agent
layer, alone, moves only its own rows. (The platform's own side -- titles, saved and seen marks, tasks and task links
kept right through a move, a merge and a split -- is its own tests'; the Python server's went with it, step 15.12a.)"""

import inspect
import os
import sqlite3
import sys
import unittest
import unittest.mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import _suite_home  # noqa: E402,F401 - the suite's home, never the user's, before anything reads one
from lighthouse.agents.model.errors import Refused
from lighthouse.agents.model.ports import (AgentsMoved, App, AppAgent, Application, AppInstance, GroupMade,
                                              GroupMerged, NoApplication)
from lighthouse.agents.organization import groups
from lighthouse.agents.service import actors as coordination
from lighthouse.agents.service import listing as view_actors  # noqa: E402
from lighthouse.agents.organization import reach as crew_reach  # noqa: E402
from lighthouse.agents.execution.runtime import sessions  # noqa: E402
from lighthouse.agents import db as store  # noqa: E402
from lighthouse.agents.execution.runtime import agents as agents_table  # noqa: E402
from lighthouse.agents.execution.runtime.part import RUNTIME  # noqa: E402
from lighthouse.agents.service import where  # noqa: E402
# the homes of the groups' and the coordination's tests, borrowed: their classes are not named in this module, so their
# own tests run in theirs only
import test_platform_coordination  # noqa: E402
import test_platform_groups  # noqa: E402


class FakeApplication:
    """An application's side kept in memory: what coordination reads of it, set by the test; what it is asked and told,
    kept. `started`: the sessions an app's new agent is made in."""

    def __init__(self, started=None):
        self.started = started
        self.titles, self.saved_marks, self.task_records = {}, {}, {}
        self.app_list, self.instances, self.running_apps = {}, {}, False
        self.told, self.asked, self.refusal = [], [], None
        self.own = {}                                   # {agent: (app, instance)}: whom an app's instance was started for

    def group_titles(self):
        return dict(self.titles)

    def give_title(self, group, title):
        self.titles[group] = title

    def saved(self, group):
        return dict(self.saved_marks.get(group, {}))

    def save(self, group, agent):
        self.saved_marks.setdefault(group, {}).setdefault(agent, "now")

    def unsave(self, group, agent):
        self.saved_marks.get(group, {}).pop(agent, None)

    def tasks(self, group):
        return self.task_records.get(group) or {"tasks": [], "tasked": {}}

    def runs_apps(self):
        return self.running_apps

    def marks(self, group):
        return {}

    def touched(self, group):
        return []

    def place(self, asker, place, group, *, subagent=False):
        return None

    def placed(self, asker, agent, group, then):
        return None

    def app_agents(self):
        return {a: {"name": app, "label": app.title()} for a, (app, _) in self.own.items()}

    def apps(self):
        return dict(self.app_list)

    def app_instances(self, group):
        return list(self.instances.get(group, []))

    def start_app_agent(self, app, group, cwd, harness, model, name):
        self.asked.append((app, group, cwd, harness, model, name))
        if self.refusal:
            raise Refused(self.refusal)
        row = self.started.create(group, cwd, "auto", harness=harness, model=model)
        self.own[row.id] = (app, "i1")                  # (the application's record of whom its instance was started for)
        return AppAgent(agent=row.id, instance="i1", directory=cwd)

    def groups_changed(self, change):
        self.told.append(change)
        if isinstance(change, GroupMade) and change.title != change.group:     # as an application keeps one
            self.titles[change.group] = change.title

    def agent_discarded(self, group, agent):
        self.told.append(("discarded", group, agent))

    def agent_closed(self, group, agent):
        self.told.append(("closed", group, agent))

    def routed(self, frm, op, args):
        raise Refused(f"{op}: no platform here to ask")

    def instances_changed(self):
        self.told.append(("instances changed",))


def instance(iid, app, title="", one_per_group=False, own_agents=()):
    return AppInstance(id=iid, app=app, title=title, directory=None, shown=f"{app.title()} '{title}' (id {iid})",
                       used_by="the agents in its task", one_per_group=one_per_group, own_agents=tuple(own_agents))


class InterfaceTest(unittest.TestCase):
    def test_every_side_answers_each_call_of_the_interface_as_it_takes_it(self):
        calls = {n: inspect.signature(f) for n, f in inspect.getmembers(Application, inspect.isfunction)
                 if not n.startswith("_")}
        self.assertEqual(set(calls), {"group_titles", "give_title", "saved", "save", "unsave", "tasks", "runs_apps",
                                      "apps", "app_instances", "start_app_agent", "groups_changed",
                                      "agent_discarded", "agent_closed", "marks", "touched", "place", "placed", "app_agents",
                                      "routed", "instances_changed"})                     # (11.4, step 43 I5b)
        for side in (NoApplication, FakeApplication):
            for name, signature in calls.items():
                with self.subTest(side=side.__name__, call=name):
                    self.assertEqual(list(inspect.signature(getattr(side, name)).parameters),
                                     list(signature.parameters))

    def test_the_agent_layer_alone_has_nothing_of_an_application(self):
        alone = NoApplication()
        self.assertEqual((alone.group_titles(), alone.saved("g"), alone.tasks("g"), alone.apps(), alone.runs_apps()),
                         ({}, {}, {"tasks": [], "tasked": {}}, {}, False))
        with self.assertRaisesRegex(Refused, "no app runs here"):
            alone.start_app_agent("docwriter", "g", "/w", "claude", None, None)
        alone.groups_changed(GroupMade(group="x", title="X"))               # told: dropped


class FakeSideGroupsTest(unittest.TestCase):
    """Groups `a` (c1, c3) and `b` (c2) in the home's one database (test_platform_groups.py's home), changed with a fake
    application's side: what a change reads of it, and what it tells it."""

    home_set_up, insert, members, made, events, rows = (
        test_platform_groups.GroupsTest.setUp, test_platform_groups.GroupsTest.insert,
        test_platform_groups.GroupsTest.members, test_platform_groups.GroupsTest.made,
        test_platform_groups.GroupsTest.events, test_platform_groups.GroupsTest.rows)

    def setUp(self):
        self.home_set_up()
        self.fake = FakeApplication()
        self.changes = groups.Groups(self.fake, RUNTIME)

    def saved_mark(self, group, channel):
        """The application's own record that `channel` is saved, in its database (<home>/lighthouse.db: its `saved`
        table, as the platform keeps it), which a move of the agent layer's never touches."""
        conn = sqlite3.connect(os.path.join(where.home(), "lighthouse.db"))
        try:
            with conn:
                conn.execute("CREATE TABLE IF NOT EXISTS saved (group_name TEXT NOT NULL, channel TEXT NOT NULL, "
                             "at TEXT NOT NULL, PRIMARY KEY (group_name, channel))")
                conn.execute("INSERT INTO saved VALUES (?, ?, 'now')", (group, channel))
        finally:
            conn.close()

    def started_here(self, channel):
        """`channel`, of group a, a session the agent layer started (an app's own agent, as the application's side
        says of its instance: `instance`'s `own_agents`)."""
        os.makedirs(os.path.dirname(store.path()), exist_ok=True)   # its own folder of the home
        conn = sqlite3.connect(store.path())
        try:
            with conn:
                conn.execute(agents_table.SCHEMA)
                conn.execute("INSERT INTO sessions (session_id, group_name, harness, cwd, permission_mode, created_at, "
                             "status) VALUES (?, 'a', 'claude', '/', 'auto', 'now', 'idle')", (channel,))
        finally:
            conn.close()

    def test_a_move_reads_its_titles_and_tasks_and_tells_it_what_moved(self):
        self.fake.titles = {"a": "Group A", "b": "Group B"}
        self.fake.task_records["a"] = {"tasks": [{"id": 1, "name": ""}], "tasked": {"c1": 1, "c3": 1}}
        self.saved_mark("a", "c1")
        got = self.changes.move("a", "b", ["c1"])
        self.assertEqual(got["actors"], ["c1", "c3"])                       # a task moves whole: the fake's task
        self.assertEqual(self.fake.told, [AgentsMoved(source="a", group="b", items=("c1", "c3"), agents=("c1", "c3"),
                                                      apps=())])
        [record] = [e for e in self.events("group") if e["properties"]["channel"] == "c1" and "was" in e["payload"]]
        self.assertEqual((record["payload"]["name"], record["payload"]["was_name"]), ("Group B", "Group A"))
        self.assertEqual(self.rows("saved"), [("a", "c1")])                 # the application's own: left to it

    def test_a_split_tells_of_the_group_made_before_what_moved_into_it(self):
        with unittest.mock.patch.object(sessions, "new_group", side_effect=self.made):
            got = self.changes.split("a", ["c1"], "Work: notes")
        made, moved = self.fake.told
        self.assertEqual(made, GroupMade(group="Work_notes", title="Work: notes"))
        self.assertEqual((moved.source, moved.group, moved.agents), ("a", "Work_notes", ("c1",)))
        self.assertEqual(got["group"], "Work_notes")
        [record] = [e for e in self.events("group") if e["properties"]["channel"] == "c1"
                    and e["payload"].get("was") not in (None, e["payload"]["group"])]     # the move, not its filing
        self.assertEqual(record["payload"]["name"], "Work: notes")         # the title it was given, read back

    def test_a_merge_tells_of_the_group_merged(self):
        self.fake.titles = {"a": "Group A"}
        got = self.changes.merge("a", "b")
        self.assertEqual((got["group"], got["actors"]), ("b", ["c1", "c3"]))
        self.assertEqual(self.fake.told, [GroupMerged(source="a", group="b", agents=("c1", "c3"), apps=())])
        said = {e["payload"]["was_name"] for e in self.events("group") if e["payload"].get("was") == "a"}
        self.assertEqual(said, {"Group A"})                                # its title, read of it

    def test_merging_the_start_group_makes_the_other_the_start_group(self):
        config = os.path.join(where.home(), "config.toml")
        with open(config, "w") as fh:
            fh.write("[start]\ngroup = \"a\"  # the list's top's\nharness = \"claude\"\n")
        self.assertEqual(RUNTIME.start_group(), "a")
        self.changes.merge("a", "b")
        self.assertEqual(RUNTIME.start_group(), "b")                        # what starts at the top: b's now
        with open(config) as fh:
            text = fh.read()
        self.assertIn('harness = "claude"', text)                           # the rest of the file kept

    def test_merging_another_group_leaves_the_start_group(self):
        config = os.path.join(where.home(), "config.toml")
        with open(config, "w") as fh:
            fh.write("[start]\ngroup = \"z\"\n")
        self.changes.merge("a", "b")
        self.assertEqual(RUNTIME.start_group(), "z")

    def test_apps_move_only_where_the_application_runs_them(self):
        with self.assertRaisesRegex(groups.GroupError, "the platform that runs them"):
            self.changes.move("a", "b", ["c1", "app:x1"])
        self.fake.running_apps = True
        with self.assertRaisesRegex(groups.GroupError, "a has no app x1"):
            self.changes.move("a", "b", ["c1", "app:x1"])
        self.fake.instances["a"] = [instance("x1", "board", "Board", one_per_group=True)]
        with self.assertRaisesRegex(groups.GroupError, "Board is the group's only one"):
            self.changes.plan("a", "b", ["c1", "app:x1"])
        self.assertEqual(self.fake.told, [])

    def test_an_app_s_own_agent_takes_over_the_other_group_s_one_of_its_app(self):
        self.started_here("c1")
        self.fake.running_apps = True
        self.fake.instances = {"a": [instance("x1", "news", "Mine", one_per_group=True, own_agents=["c1"])],
                               "b": [instance("y1", "news", "Theirs", one_per_group=True)]}
        plan = self.changes.plan("a", "b", ["c1"])
        self.assertEqual(plan["apps"], [{"id": "x1", "app": "news", "title": "Mine", "joins": {"id": "y1", "title": "Theirs"}}])
        got = self.changes.move("a", "b", ["c1"])
        self.assertEqual((got["apps"], got["joined"]), ([], {"x1": "y1"}))
        self.assertEqual(self.fake.told, [AgentsMoved(source="a", group="b", items=("c1",), agents=("c1",), apps=(),
                                                      replaced={"x1": "y1"})])  # (its own agent: the host's to re-point)
        [row] = [r.agent.session() for r in sessions.stored() if r.agent.id == "c1"]
        self.assertEqual((row["gatherer"], row["role"]), ("b", None))      # the agent layer: no app's record of it

    def test_an_agent_s_own_executor_goes_with_it_and_is_never_folded(self):
        """(step 25) An executor opened for one agent: its window, as the platform says it -- not its group's only one,
        its agent among its own agents -- goes where its agent goes, whether or not they share a task, never closed
        for the other group's executor of the same folder (another agent's own)."""
        self.started_here("c1")
        self.fake.running_apps = True
        self.fake.instances = {"a": [instance("x1", "executor", "work", own_agents=["c1"])],
                               "b": [instance("y1", "executor", "work", own_agents=["c2"])]}
        plan = self.changes.plan("a", "b", ["c1"])
        self.assertEqual((plan["actors"], plan["apps"]), (["c1"], [{"id": "x1", "app": "executor", "title": "work"}]))
        got = self.changes.move("a", "b", ["c1"])
        self.assertEqual((got["actors"], got["apps"], got["joined"]), (["c1"], ["x1"], {}))
        self.assertEqual(self.fake.told, [AgentsMoved(source="a", group="b", items=("app:x1", "c1"), agents=("c1",),
                                                      apps=("x1",), replaced={})])

    def test_an_actor_alone_takes_its_own_executor(self):
        self.fake.running_apps = True
        self.fake.instances = {"a": [instance("x3", "executor", "work", own_agents=["c3"])]}
        got = self.changes.alone("a", "c3")
        self.assertEqual((got["group"], got["apps"]), ("self:c3", ["x3"]))

    def test_the_agent_layer_alone_moves_only_its_own_rows(self):
        self.saved_mark("a", "c1")
        os.makedirs(os.path.dirname(store.path()), exist_ok=True)   # its own folder of the home
        conn = sqlite3.connect(store.path())
        with conn:
            conn.execute(agents_table.SCHEMA)
            conn.execute("INSERT INTO sessions (session_id, group_name, harness, cwd, permission_mode, created_at, status) "
                         "VALUES ('c1', 'a', 'claude', '/', 'auto', 'now', 'idle')")
        conn.close()
        groups.Groups(NoApplication(), RUNTIME).move("a", "b", ["c1", "c3"])
        self.assertEqual([r.agent.group for r in sessions.stored()], ["b"])   # its session: the agent layer's
        self.assertEqual(self.rows("saved"), [("a", "c1")])                   # the application's: as it was


class FakeSideCoordinationTest(test_platform_coordination.CoordinationBase):
    """`lighthouse actors` with a fake application's side: two actors of gatherer g started here, A and B (CoordinationBase's)."""

    def setUp(self):
        super().setUp()
        self.fake = FakeApplication(self.s)
        self.coordination = coordination.Coordination(self.s, watch=False, application=self.fake,
                                                      records=view_actors.Records())

    def test_what_is_saved_is_read_of_the_application(self):
        self.fake.saved_marks["g"] = {self.b: "now"}
        self.assertEqual({x["channel"]: x["saved"] for x in view_actors.listed(self.coordination, self.a)["actors"]},
                         {self.a: False, self.b: True})

    def test_an_app_s_agent_is_started_by_it_and_its_refusal_said(self):
        self.fake.app_list = {"docwriter": App(name="docwriter", label="DocWriter", starts_agent=True),
                              "notes": App(name="notes", label="Notes", starts_agent=False)}
        self.assertEqual(list(self.coordination.starters()), ["docwriter"])
        with unittest.mock.patch.object(coordination, '_name_it'):
            got = self.coordination.new(self.a, "Tighten it.", cwd=self.work, name="Paper", docwriter=True)
        self.assertEqual(self.fake.asked, [("docwriter", "g", self.work, "claude", None, "Paper")])
        self.assertEqual(got["docwriter"], {"key": "i1", "root": self.work})
        self.assertNotIn("app", got["actor"])                               # (its app named by the platform:
        #                                                                     folders/actors.py's `labelled`)
        self.fake.refusal = "no directory /nope"
        with self.assertRaisesRegex(crew_reach.CoordinationError, "no DocWriter started: no directory /nope"):
            self.coordination.new(self.a, "Write.", cwd="/nope", docwriter=True)
        with self.assertRaisesRegex(crew_reach.CoordinationError, "no app named notes here starts an agent"):
            self.coordination.new(self.a, "Write.", cwd=self.work, notes=True)    # no agent of its own


if __name__ == "__main__":
    unittest.main()
