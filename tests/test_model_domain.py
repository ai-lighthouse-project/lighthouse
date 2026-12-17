"""The agent layer's domain (DESIGN.md, "Step 20c", phase 2): the model's types, a module per concept, and the rules
each is matched or defaulted by, in one place."""

import dataclasses
import importlib
import json
import os
import pkgutil
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import _suite_home  # noqa: E402,F401 - the suite's home, never the user's, before anything reads one
from lighthouse.agents.model import agent, group, state  # noqa: E402
from lighthouse.agents.model.agent import Agent  # noqa: E402
from lighthouse.agents.model.state import MEMORY_FIELDS, AgentState, Memory, StatusCode  # noqa: E402
from lighthouse.agents.knowledge.state import step as reducer  # noqa: E402
from lighthouse.agents.execution.runtime import agents as kept_agents  # noqa: E402

#: The reducer's memory as it was kept before it was typed (a snapshot's `memory`, by these names): the same names now.
KEPT_BEFORE = ("now", "row", "harness", "created", "events", "last_event", "event_row", "conversation", "answers",
               "turned", "reads", "last_read", "answered", "failed", "said_at", "said_row", "calls", "followed",
               "opened", "asks", "settled", "stop", "dismissed_errors", "dismissed_question", "tasks", "outputs",
               "ended", "queue", "said_lately", "answer_end", "call_row", "said_row_any", "session", "discarded",
               "chat_at", "answer_at", "typed", "recap", "turn", "ran", "delivered", "user_last", "todos", "todos_at")


class DefaultsTest(unittest.TestCase):
    def test_every_field_s_default_can_be_hashed_as_python_3_11_asks(self):
        """Python 3.11's dataclasses refuse a default that can't be hashed, at import (Lighthouse runs on 3.11, CI's
        Python): a mapping proxy -- Event's NO_PROPERTIES -- is hashable from 3.12 on only, so a model that imports on
        a newer Python failed there. Checked here on any: each default hashed."""
        import lighthouse.agents.model as package
        for found in pkgutil.iter_modules(package.__path__):
            module = importlib.import_module(f"{package.__name__}.{found.name}")
            for kind in vars(module).values():
                if not (isinstance(kind, type) and dataclasses.is_dataclass(kind) and kind.__module__ == module.__name__):
                    continue
                for f in dataclasses.fields(kind):
                    if f.default is not dataclasses.MISSING:
                        with self.subTest(f"{module.__name__}.{kind.__name__}.{f.name}"):
                            hash(f.default)

    def test_an_event_with_no_properties_has_the_one_shared_none(self):
        from lighthouse.agents.model.event import NO_PROPERTIES, Event
        self.assertIs(Event(row=None, type="tick", at=None, agent=None).properties, NO_PROPERTIES)


class AgentIdTest(unittest.TestCase):
    ROWS = [Agent(id=i, group="g", harness="claude", cwd="/", permission_mode="auto", created_at="", started_as=s)
            for i, s in (("c5000000-aaaa", None), ("1111-bbbb", "thread-9"), ("c5111111-cccc", None))]

    def test_a_whole_id_or_the_id_started_under_first(self):
        self.assertEqual(kept_agents.named(self.ROWS, "1111-bbbb")[0].id, "1111-bbbb")
        self.assertEqual(kept_agents.named(self.ROWS, "thread-9"), (self.ROWS[1], True))
        self.assertEqual(kept_agents.aliases(self.ROWS), {"thread-9": "1111-bbbb"})

    def test_its_harness_s_own_id_names_it_whole(self):
        """A codex thread the platform started under a channel of its own: its shell's CODEX_THREAD_ID, which `lighthouse
        actors` asks as, is its `harness_id` (step 26: a codex subagent closing itself from its shell)."""
        import dataclasses
        rows = [*self.ROWS, dataclasses.replace(self.ROWS[0], id="e63dd352-0000", harness="codex",
                                                harness_id="01a2438a-1010-7ad1")]
        self.assertEqual(kept_agents.named(rows, "01a2438a-1010-7ad1"), (rows[3], True))
        self.assertEqual(kept_agents.named(rows, ""), (None, False))                 # (no harness id: never matched)
        self.assertEqual(kept_agents.aliases(rows), {"thread-9": "1111-bbbb"})        # the ids it was started under

    def test_then_a_whole_id_seen_in_the_log_then_a_start_naming_one_alone(self):
        self.assertEqual(kept_agents.named(self.ROWS, "c5", known={"c5"}), (None, True))     # the log's agent c5
        self.assertEqual(kept_agents.named(self.ROWS, "c5"), (None, False))                  # two start with it
        self.assertEqual(kept_agents.named(self.ROWS, "c50")[0].id, "c5000000-aaaa")
        self.assertEqual(kept_agents.named(self.ROWS, "c50", start=False), (None, False))
        self.assertEqual(kept_agents.named(self.ROWS, "thr")[0].id, "1111-bbbb")


class GroupTest(unittest.TestCase):
    def test_a_group_of_one(self):
        self.assertEqual(group.of_one("a1"), "self:a1")
        self.assertTrue(group.alone("self:a1") and group.Group("self:a1").alone)
        self.assertFalse(group.alone("paper") or group.alone(None) or group.Group("paper").alone)


class HarnessTest(unittest.TestCase):
    def test_the_store_gives_the_default_to_an_agent_nothing_recorded_a_harness_for(self):
        import sqlite3
        from lighthouse.agents.execution import harnesses
        from lighthouse.agents.execution.runtime import agents as kept_agents
        self.assertEqual((kept_agents.harness_of(None), kept_agents.harness_of(""), kept_agents.harness_of("codex")),
                         ("claude", "claude", "codex"))
        self.assertEqual(harnesses.DEFAULT, agent.DEFAULT_HARNESS)
        self.assertFalse(hasattr(agent, "harness_or_default"))           # the store's, once: no fallback of the model's
        conn = sqlite3.connect(":memory:")
        conn.row_factory = sqlite3.Row
        conn.execute(kept_agents.SCHEMA)
        conn.execute("INSERT INTO sessions (session_id, group_name, harness, cwd, permission_mode, created_at, status, "
                     "role) VALUES ('a1', 'g', '', '/', 'auto', '', 'terminal', 'coordinator')")
        made = kept_agents._agent(conn.execute(f"SELECT {', '.join(kept_agents.COLUMNS)} FROM sessions").fetchone(), {})
        self.assertEqual((made.harness, made.status, made.role), ("claude", agent.RunPhase.TERMINAL, agent.Role.COORDINATOR))
        self.assertEqual((type(made.status), type(made.role)), (agent.RunPhase, agent.Role))

    def test_a_start_that_names_none_gets_the_default_where_its_spec_is_made(self):
        from lighthouse.agents.protocols.agent_api import StartSpec
        self.assertEqual(StartSpec(group="g", cwd="/").harness, agent.DEFAULT_HARNESS)
        self.assertEqual(StartSpec.from_dict({"group": "g", "cwd": "/"}).harness, agent.DEFAULT_HARNESS)


class EnumsTest(unittest.TestCase):
    def test_an_agent_s_status_and_role_are_their_words_wherever_they_go(self):
        """str enums: the store's columns, the log's records and AgentAPI's wire say their words, as before."""
        made = Agent(id="a1", group="g", harness=agent.HarnessName("codex"), cwd="/", permission_mode="auto",
                     created_at="", status=agent.RunPhase.IDLE, role=agent.Role.COORDINATOR)
        said = made.session()
        self.assertEqual((said["status"], said["role"], said["harness"]), ("idle", "coordinator", "codex"))
        self.assertEqual((type(said["status"]), type(said["role"])), (str, str))
        self.assertEqual(json.dumps([agent.RunPhase.IDLE, agent.Role.COORDINATOR]), '["idle", "coordinator"]')
        self.assertEqual(f"{agent.RunPhase.FAILED} {agent.Role.COORDINATOR}", "failed coordinator")
        back = Agent.from_session(said)
        self.assertEqual((back.status, back.role, back.harness), (made.status, made.role, made.harness))
        self.assertEqual((type(back.status), type(back.role)), (agent.RunPhase, agent.Role))
        self.assertEqual({s.value for s in agent.RunPhase},
                         {"starting", "running", "idle", "terminal", "stopped", "failed"})


class AgentStateTest(unittest.TestCase):
    def test_the_memory_keeps_its_names(self):
        self.assertEqual(MEMORY_FIELDS, KEPT_BEFORE)

    def test_a_snapshot_kept_before_reads_as_it_was_and_one_that_lacks_a_field_is_an_older_reducer_s(self):
        memory = dict(Memory().to_dict(), now=12.5, row=40, harness="codex", events=3,
                      turn={"n": 1, "began": 10.0, "ended": None, "message": "hi", "first": 1, "last": 3, "calls": 1},
                      queue={"k": {"words": "and then", "at": 11.0}}, said_lately=[["hi", 10.0]])
        kept = {"agent": "a1", "v": 7, "status": "running", "asking": None, "failing": None, "stopped": None,
                "queued": ["and then"], "background": [{"id": "t1", "text": "npm test"}],
                "context": {"tokens": 10, "limit": None}, "recap": None, "todos": [], "todos_at": None,
                "memory": memory, "due": 99.0}
        s = AgentState.from_dict(json.loads(json.dumps(kept)))
        self.assertEqual((s.status, s.memory.harness, s.memory.turn["n"], s.memory.queue["k"]["words"], s.due),
                         (StatusCode.RUNNING, "codex", 1, "and then", 99.0))
        self.assertEqual(s.to_dict(), kept)
        self.assertTrue(reducer.of_this_reducer(memory))
        self.assertFalse(reducer.of_this_reducer({k: v for k, v in memory.items() if k != "said_lately"}))

    def test_the_reducer_s_state_is_the_domain_s_and_the_view_answers_the_wire_s(self):
        from test_state_step import event
        from lighthouse.agents.protocols import agent_api as wire
        from lighthouse.agents.model.state import SAYS, says
        from lighthouse.agents.knowledge.state import status
        s = reducer.step(None, event("user_message", 1, 5.0, "a1", text="hi"))
        self.assertIsInstance(s, AgentState)
        self.assertEqual(list(says(s)), list(SAYS))
        self.assertEqual(says(s)["agent"], "a1")
        made = status.now_of_state("a1", s, 5.0, "g", lambda: None)
        self.assertIsInstance(made, wire.AgentNow)
        self.assertEqual((made.agent, made.group, made.code, made.v, made.recap), ("a1", "g", s.status, s.v, s.recap))


if __name__ == "__main__":
    unittest.main()
