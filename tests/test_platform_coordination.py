"""Actors talking to one another and the gatherer agent (lighthouse/agents/organization/, and the view's actors.py): the
envelope a message goes in, the gatherer agent's role and instructions as its sessions are run with them, what `lighthouse
actors` asks (lighthouse/cli/actors.py) and how the agent service answers -- each message typed to its receiver as Chat
sends one, here to the fake ag of test_platform_sessions -- and the watches that tell an actor when another's turn is
over. The gatherer's actors are given by the test (`agents`), as the view would read them; one test reads them from a
real gatherer. With no application's side (the agent layer's NoApplication): what the platform adds -- the list's
folders, tasks, coordinators over folders, apps' own agents, avatars -- its own tests' (the Python server's went with it,
step 15.12a)."""
import contextlib
import io
import json
import os
import re
import sqlite3
import sys
import time
import types
import uuid
import unittest
import unittest.mock
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from contextlib import redirect_stderr, redirect_stdout
from threading import Barrier

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import _suite_home  # noqa: E402,F401 - the suite's home, never the user's, before anything reads one
from lighthouse.agents.execution import harnesses  # noqa: E402
from lighthouse.agents.execution.harnesses.base import Box  # noqa: E402
from lighthouse.cli import actors as cli  # noqa: E402
from lighthouse.agents import db as store  # noqa: E402
from lighthouse.agents.organization import groups
from lighthouse.agents.service import actors as coordination
from lighthouse.agents.service import messages as crew_messages
from lighthouse.agents.knowledge.history import senders as crew_senders
from lighthouse.agents.organization import reach as crew_reach
from lighthouse.agents.organization import scopes
from lighthouse.agents.service import guide
from lighthouse.agents.service import watches as crew_watches
from lighthouse.agents.execution.runtime import actions
from lighthouse.core import home
from lighthouse.agents.service import listing as view_actors  # noqa: E402
from lighthouse.agents.model import status as status_words
from lighthouse.agents.organization import members as store_groups
from lighthouse.agents.knowledge.agents import placement
from lighthouse.agents.knowledge.history import events as view_events
from lighthouse.agents.knowledge.agents import home as view_home
from lighthouse.agents.execution.runtime import sessions  # noqa: E402
from lighthouse.agents.protocols.agent_api import StartSpec  # noqa: E402
from lighthouse.agents.model.ports import NoApplication  # noqa: E402
from lighthouse.agents.model.errors import Refused  # noqa: E402
from lighthouse.agents.service.handlers import AgentParts, LocalAgentAPI  # noqa: E402
from lighthouse.agents.knowledge.agents.agents import session_of  # noqa: E402
from lighthouse.agents.model.agent import Agent, Listed, RunPhase, Running  # noqa: E402
from lighthouse.agents.model.home_agent import HomeAgent, LatestTurn  # noqa: E402
from test_platform_sessions import FAKE_AG, SessionsBase  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# the fake ag, also saying who the platform told it it is, and where the platform is -- each record with its process's
# id: the fake agents of a test write one log, at once, so what one was sent is told apart by its pid, not by its
# place after that process's argv (another's lines can land between)
FAKE = FAKE_AG.replace('"claudecode": os.environ.get("CLAUDECODE")}',
                       '"claudecode": os.environ.get("CLAUDECODE"), "actor": os.environ.get("LIGHTHOUSE_AGENT"), '
                       '"platform": os.environ.get("LIGHTHOUSE_PLATFORM"), "pid": os.getpid()}')
assert "json.dumps(what)" in FAKE                    # what the fake's headless protocol says it was sent
FAKE = FAKE.replace("json.dumps(what)", 'json.dumps({**what, "pid": os.getpid()})')


class EnvelopeTest(unittest.TestCase):
    def test_a_message_is_read_back_as_its_sender_and_its_words(self):
        for sender, text, want in [
                ({"kind": "coordinator", "id": "c0ffee00-1", "over": "making_ag/Editor"}, "Stop editing page.html.\nWait for B.",
                 {"from": "coordinator", "id": "c0ffee00-1", "name": None, "over": "making_ag/Editor"}),
                ({"kind": "coordinator", "id": "c0ffee00-2", "over": "everything"}, "Wait.",
                 {"from": "coordinator", "id": "c0ffee00-2", "name": None, "over": "everything"}),
                ({"kind": "coordinator", "id": "c0ffee00-3", "over": 'a "quoted"/b'}, "Wait.",
                 {"from": "coordinator", "id": "c0ffee00-3", "name": None, "over": 'a "quoted"/b'}),
                ({"kind": "actor", "id": "1a2b3c4d-0000", "name": 'Fix "the" editor'}, "I edit x.py", {"from": "actor", "id": "1a2b3c4d-0000",
                                                                                                    "name": 'Fix "the" editor'}),
                ({"kind": "actor", "id": "1a2b3c4d-0000", "name": None}, "hi", {"from": "actor", "id": "1a2b3c4d-0000", "name": None})]:
            got = crew_senders.opened(crew_messages.envelope(sender, text))
            self.assertEqual(got, {**want, "text": text.strip()})
        for old in ('Message from the coordinator agent (answer it with: galaxia actors send coordinator "..."):\n\nWait.',  # (stored before the rename)
                    'Message from the gatherer agent (answer it with: galaxia actors send gatherer "..."):\n\nWait.',  # (stored before the rename)
                    'Message from the coordinator agent (answer it with: galaxia agents send coordinator "..."):\n\nWait.',  # (stored before the rename)
                    'Message from the coordinator agent (answer it with: lighthouse actors send coordinator "..."):\n\nWait.'):
            self.assertEqual(crew_senders.opened(old), {"from": "coordinator", "id": None, "name": None, "over": None,
                                                        "text": "Wait."})              # from before nodes: still its
        self.assertIsNone(crew_senders.opened("Message from someone:\n\nno"))
        self.assertIsNone(crew_senders.opened("Message from the gatherer:\n\nno"))           # no one's: a watch's is news
        news = crew_messages.update(3, "1a2b3c4d-0000", 'Fix "it"', "its turn is over", "It said last: done.")
        self.assertEqual(crew_senders.opened(news), {"from": "update", "id": "1a2b3c4d-0000", "name": 'Fix "it"', "watch": 3,
                                                     "how": "its turn is over", "text": "It said last: done."})
        self.assertEqual(crew_senders.opened(crew_messages.update(4, "x", None, "it is closed", ""))["how"], "it is closed")
        for before in ('Message from agent 1a2b (answer it with: galaxia agents send 1a2b "..."):\n\nhi',  # (stored before the rename)
                       "Update (you asked with `galaxia agents when`, watch 2): agent 1a2b is done: its turn is over."):  # (stored before the rename)
            self.assertEqual(crew_senders.opened(before)["id"], "1a2b")
        one_line = " ".join(crew_messages.envelope({"kind": "actor", "id": "1a2b3c4d", "name": None}, "a\n\nb").split())
        self.assertEqual(crew_senders.opened(one_line), {"from": "actor", "id": "1a2b3c4d", "name": None, "text": "a b"})
        self.assertIsNone(crew_senders.opened("just a message"))

    def test_the_page_reads_envelopes_by_the_same_patterns(self):
        # the list's and Chat's reading of them: frontend/packages/ui/src/envelope.ts (@lighthouse/ui's)
        with open(os.path.join(ROOT, "frontend", "packages", "ui", "src", "envelope.ts"), encoding="utf-8") as fh:
            page = fh.read()
        for name in ("ENVELOPE", "UPDATE"):
            js = re.search(rf"^const {name} = /(.*)/;(?: //.*)?$", page, re.M).group(1)
            self.assertEqual(js, getattr(crew_senders, name).pattern, name)

    def test_the_policy_shows_no_envelope_to_the_other_actors(self):
        from lighthouse.agents.context.policies.proactive_context_manager.config import ProactiveContextManagerConfig
        openings = ProactiveContextManagerConfig().unshared_openings
        for text in (crew_messages.envelope({"kind": "coordinator", "id": "c", "over": "g/F"}, "x"),
                     crew_messages.envelope({"kind": "actor", "id": "a", "name": None}, "x"),
                     crew_messages.update(1, "a", None, "its turn is over", ""),
                     # (as they were written before "Agent, not actor": stored, read again)
                     'Message from actor a (answer it with: galaxia actors send a "..."):\n\nx',  # (stored before the rename)
                     "Update (you asked with `galaxia actors when`, watch 1): actor a is done: its turn is over.",  # (stored before the rename)
                     "Update (you asked with `galaxia agents when`, watch 1): agent a is done: its turn is over."):  # (stored before the rename)
            self.assertTrue(text.startswith(openings), text)

    def test_the_answer_it_names_is_a_command_the_receiver_can_run(self):
        text = crew_messages.envelope({"kind": "actor", "id": "1a2b3c4d-0000", "name": "x"}, "hi")
        self.assertIn('lighthouse agents send 1a2b3c4d-0000 "..."', text.split("\n")[0])
        self.assertTrue(text.startswith('Message from agent 1a2b3c4d-0000, "x" ('))
        head = crew_messages.envelope({"kind": "coordinator", "id": "c0ffee00-1", "over": "g/Editor"}, "hi").split("\n")[0]
        self.assertEqual(head, 'Message from the coordinator agent over the folder "g/Editor" (answer it with: lighthouse agents send '
                               'c0ffee00-1 "..."):')                                 # its own id: not the nearest's


class InstructionsTest(unittest.TestCase):
    def test_each_harness_takes_instructions_for_a_run(self):
        claude, codex = harnesses.get("claude"), harnesses.get("codex")
        self.assertEqual(claude.command("s1", instructions="Be the gatherer agent."),
                         ["--append-system-prompt", "Be the gatherer agent.", "--session-id", "s1"])
        self.assertEqual(claude.command("s1", resume=True), ["--resume", "s1"])      # none: nothing added
        got = codex.command("t1", resume=True, instructions='Say "hi"\nthen go.')
        given = got.index('developer_instructions="Say \\"hi\\"\\nthen go."')
        self.assertEqual(got[given - 1], "-c")
        self.assertEqual(got[-2:], ["resume", "t1"])                               # its options before `resume`
        import tomllib
        self.assertEqual(tomllib.loads(got[given])["developer_instructions"], 'Say "hi"\nthen go.')   # `-c` reads TOML

    def test_a_coordinator_agent_is_told_its_folder_and_the_commands(self):
        with unittest.mock.patch.object(store_groups, 'group_names', return_value=["sample_project"]):
            text = guide.instructions("sample_project", "c0ffee00-1")
        self.assertIn('# You are a coordinator agent, over the folder "sample_project"', text)
        self.assertIn("The user started you over the folder sample_project", text)
        self.assertIn("requests the user made to the agents of the group sample_project", text)
        self.assertIn("answers you with `lighthouse agents send c0ffee00-1`", text)
        self.assertNotIn("{", text.replace("{gatherer}", ""))                      # every place filled
        for command in ("lighthouse agents send", "lighthouse agents new", "lighthouse agents when", "lighthouse agents who", "lighthouse agents show",
                        "lighthouse agents coordinators"):
            self.assertIn(command, text)
        # the tools first (the gateway's, step 26.3), the shell's commands for a harness given none; folders, saves,
        # moves and groups the shell's alone
        for tool in ("agents_list", "agents_coordinators", "agents_show", "agents_who", "agents_send", "agents_new",
                     "agents_apps", "agents_when", "agents_watches", "agents_unwatch", "mcp__ag-apps__agents_list"):
            self.assertIn(tool, text)
        self.assertLess(text.index("agents_show ref"), text.index("`lighthouse agents show <id>`"))
        self.assertIn("Without those tools (a harness given no MCP server), run the same in your shell", text)
        self.assertIn("Saving, folders, moves and groups have no tool: run these in your shell.", text)
        for command in ("lighthouse agents save", "lighthouse agents move", "lighthouse agents folder new", "lighthouse groups"):
            self.assertIn(command, text)
        self.assertIn('Update (you asked with `lighthouse agents when`, watch <n>)', text)  # the envelopes' words kept

    def test_its_instructions_are_a_file_the_homes_own_copy_first(self):
        import tempfile
        from lighthouse.core import home
        with tempfile.TemporaryDirectory() as tmp, unittest.mock.patch.multiple(home, HOME=tmp, LIGHTHOUSE=tmp):
            with open(guide.INSTRUCTIONS) as fh:
                self.assertIn("{over}", fh.read())
            self.assertIn('You are a coordinator agent, over the folder "g"', guide.instructions("g"))
            os.makedirs(os.path.join(tmp, "agents"))                                  # the agent layer's own folder
            with open(os.path.join(tmp, "agents", "coordinator.md"), "w") as fh:
                fh.write("Coordinate {gatherer}.")
            self.assertEqual(guide.instructions("t1"), "Coordinate t1.")       # read anew: no restart

    def test_every_actor_is_told_of_the_others_and_of_the_gatherer_agent(self):
        """The agent layer's actor guide (model/actor_guide.py), which every policy puts in its contexts -- the
        built-in's guide ends with it."""
        from lighthouse.agents.context.policies.proactive_context_manager.config import ProactiveContextManagerConfig
        from lighthouse.agents.context.policies.proactive_context_manager.read.sections import guide as built_in_guide
        from lighthouse.agents.model.actor_guide import ACTOR_GUIDE as guide
        self.assertTrue(built_in_guide(ProactiveContextManagerConfig(), None).endswith("\n\n" + guide))
        self.assertIn("Use the lighthouse-coordination skill when available.", guide)
        for route in ("lighthouse.agents inside lighthouse_exec, the agents_* tools",
                      "agents_* tools", "lighthouse agents --help"):
            self.assertIn(route, guide)
        for instruction in ("stop changing the shared files", "agents_send to coordinator (with_agents",
                            "nearest coordinator who covers you all", "End your turn while waiting",
                            "tell the user what overlaps and give the other agents' IDs",
                            '"Message from the coordinator agent"', '"Message from agent"',
                            "Follow them unless the user directs otherwise", "use the agent's returned link"):
            self.assertIn(instruction, guide)


#: coordination's latest turn of an actor, as it reads it (the tests' own fake stands for it)
REAL_LATEST = view_actors.latest


class CoordinationBase(SessionsBase):
    """Two actors of gatherer g started here, A and B (headless: each message a line on its fake agent's stdin); the
    gatherer's actors as the test sets them (`status`, `names`), and the coordination, its watches looked at by hand."""

    def setUp(self):
        super().setUp()
        with open(os.path.join(self.tmp.name, "fake_ag.py"), "w") as fh:
            fh.write(FAKE)
        self.a = self.s.create("g", self.work, harness="claude").id
        self.b = self.s.create("g", self.work, harness="claude").id
        self.status, self.names = {}, {self.a: "Fix the editor", self.b: "Write the docs"}
        self.kept = []
        for target, fake in ((view_home, "group_agents"), (store_groups, "group_names"), (view_home, "actors"),
                             (actions, "record"), (view_actors, "latest")):
            p = unittest.mock.patch.object(target, fake, getattr(self, "_" + fake.lstrip("_")))
            p.start()
            self.addCleanup(p.stop)
        self.side = NoApplication()                                    # no application's side: the agent layer's
        self.coordination = coordination.Coordination(self.s, watch=False, application=self.side,
                                                      records=view_actors.Records())
        self.api = LocalAgentAPI(AgentParts(sessions=self.s, hub=None, coordination=self.coordination,
                                            application=self.side))
        self.delivered = []                                             # the runtime's records of who sent what
        self.starts = []                                                # and of who started an actor: (group, it, payload)
        self.roles = []                                                 # and the role records put in: (group, it, payload)

    def start_crew(self, group, cwd=None):
        """A coordinator agent over the group `group`, as the platform starts one for the user (AgentAPI's start of
        a COORDINATOR in it; which node it is over, and one a node, the platform's): its session."""
        agent = self.api.start(StartSpec(group=group, cwd=cwd or self.work, role=sessions.COORDINATOR)).agent
        return self.api.session(agent)

    def _group_agents(self, g, rows, given=None):
        rows = [session_of(r) for r in rows]
        return [{"channel": r["session_id"], "session": r, "harness": r["harness"], "cwd": r["cwd"],
                 "status": self.status.get(r["session_id"], status_words.IDLE), "last": time.time(),
                 "name": {"text": self.names[r["session_id"]]} if r["session_id"] in self.names else None,
                 "last_user_message": None, "recap": None, "role": r.get("role"),
                 **{"started_by": p["by"] for gg, ch, p in self.starts if ch == r["session_id"]}}
                for r in rows if r["gatherer"] == g]

    def _group_names(self):
        return ["g"]

    def _actors(self, g, channels, rows, given=None):
        return [a for a in self._group_agents(g, rows) if a["channel"] in channels]

    def _record(self, gatherer, channel, events, wait=False):
        if events[0]["type"] == "actor_message":        # not each message's chat_sent, which sessions.py keeps
            self.kept.append((gatherer, channel, events))
        elif events[0]["type"] == "delivered":          # who a message is from, beside it: what its envelope says
            payload = events[0]["payload"]
            self.delivered.append((channel, payload["text"], payload["sender"]))
            assert crew_senders.opened(payload["text"]) == payload["sender"], (payload["text"], payload["sender"])
        elif events[0]["type"] == "started_by":       # who started an actor, in its channel
            self.starts.append((gatherer, channel, events[0]["payload"]))
        elif events[0]["type"] == "role":
            self.roles.append((gatherer, channel, events[0]["payload"]))

    def _latest(self, g, channel, cwd=""):
        return LatestTurn(turns=1, asked="write the docs", said="The docs are written.", now=None,
                          changed=["/w/README.md"])

    def messages(self, sid):
        """What the fake agent of the session `sid` was sent."""
        return [x["message"] for x in self.agent_log(sid) if "message" in x]

    def agent_log(self, sid):
        """Each record of the fake agent processes started for the session `sid`: their argv, what they were sent."""
        logged = self.logged() if os.path.exists(self.log) else []
        pids = {x["pid"] for x in logged if "argv" in x and sid in x["argv"]}
        return [x for x in logged if x.get("pid") in pids]


class CoordinationTest(CoordinationBase):
    def test_ids_are_shown_whole_as_codex_actors_started_together_share_their_first_characters(self):
        x, y = "01a180e2-c53a-7d52-bdea-9cbb744b46b6", "01a180e2-c54d-73a3-91f6-6a7567a8d050"     # codex threads, a second apart
        agents = [HomeAgent(id=c, harness="codex", cwd="/w", status=status_words.IDLE) for c in (x, y)]
        self.assertEqual([view_actors.as_shown(a)["id"] for a in agents], [x, y])
        self.assertEqual(crew_senders.opened(crew_messages.envelope({"kind": "actor", "id": x, "name": None}, "pong"))["id"], x)
        with self.assertRaisesRegex(crew_reach.CoordinationError, "starts 2 agents' ids"):
            self.coordination.reacher.find("g", x[:8], agents)
        self.assertEqual(self.coordination.reacher.find("g", x[:13], agents).id,
                         x)     # any start that names one is taken

    def test_an_actor_lists_the_others_itself_marked(self):
        self.status[self.b] = status_words.RUNNING
        got = view_actors.listed(self.coordination, self.a)
        self.assertEqual(got["gatherer"], "g")
        self.assertEqual({x["channel"]: (x["you"], x["status"], x["name"]) for x in got["actors"]},
                         {self.a: (True, status_words.IDLE, "Fix the editor"), self.b: (False, status_words.RUNNING, "Write the docs")})
        # each with the link an agent writes to it, ready (actor_guide.py's actor_link)
        self.assertEqual({x["channel"]: x["link"] for x in got["actors"]},
                         {c: f"ag://agents/{c}" for c in (self.a, self.b)})
        self.status[self.b] = status_words.CLOSED
        self.assertEqual([x["channel"] for x in view_actors.listed(self.coordination, self.a)["actors"]],
                         [self.a])     # closed: left out
        self.assertEqual(view_actors.listed(self.coordination, self.a)["closed"], 1)
        self.assertEqual(len(view_actors.listed(self.coordination, self.a, every=True)["actors"]), 2)

    def test_a_message_its_terminal_cannot_take_now_is_refused_and_not_kept(self):
        busy = sessions.NotAtBox("Claude Code's terminal shows a dialog", Box.HOLDS)
        with unittest.mock.patch.object(self.s, "send", side_effect=busy):
            with self.assertRaisesRegex(sessions.NotAtBox, f"not delivered: actor {self.b[:8]}'s terminal .* try again") as got:
                self.coordination.send(self.a, self.b, "rebase please")
        self.assertEqual(got.exception.box, Box.HOLDS)
        self.assertEqual(self.kept, [])                               # not kept as sent

    def test_a_message_reaches_the_actor_named_in_an_envelope_and_is_kept_in_the_senders_channel(self):
        got = self.coordination.send(self.a, self.b[:6], "I am changing page.html: leave it to me.")
        self.assertTrue(got["sent"])
        sent = self.until(lambda: self.messages(self.b))
        self.assertEqual(crew_senders.opened(sent[0]), {"from": "actor", "id": self.a, "name": "Fix the editor",
                                                         "text": "I am changing page.html: leave it to me."})
        (g, channel, events), = self.kept
        self.assertEqual((g, channel, events[0]["type"]), ("g", self.a, "actor_message"))
        self.assertEqual({k: events[0]["payload"][k] for k in ("kind", "to", "to_name", "text")},
                         {"kind": "send", "to": self.b, "to_name": "Write the docs", "text": "I am changing page.html: leave it to me."})

    def test_an_actor_is_found_by_its_name_too_and_a_wrong_one_is_refused(self):
        self.coordination.send(self.a, "write the docs", "hi")
        self.until(lambda: self.messages(self.b))
        for ref, why in ((self.a, "that is you"), ("nobody", "no agent nobody"), ("", "which agent")):
            with self.assertRaisesRegex(crew_reach.CoordinationError, why):
                self.coordination.send(self.a, ref, "hi")
        with self.assertRaisesRegex(crew_reach.CoordinationError, "an empty message"):
            self.coordination.send(self.a, self.b, "  ")
        with self.assertRaisesRegex(crew_reach.CoordinationError, "no agent nobody-at-all"):
            view_actors.listed(self.coordination, "nobody-at-all")

    def test_none_is_started_by_a_message_and_one_the_user_started_gets_it(self):
        with self.assertRaisesRegex(crew_reach.CoordinationError, "No coordinator agent is over you: nothing was sent"):
            self.coordination.send(self.a, "coordinator", "B and I both edit page.html; B is " + self.b[:8])
        self.assertEqual([r for r in map(session_of, self.s.list()) if r.get("role")], [])             # none started for it
        row = self.start_crew("g")                                                    # the user's, from the page
        self.assertEqual((row["role"], row["cwd"], row["harness"]), (sessions.COORDINATOR, self.work, "claude"))
        got = self.coordination.send(self.a, "coordinator", "B and I both edit page.html; B is " + self.b[:8])
        self.assertEqual(got["to"]["id"], row["session_id"])
        log = self.until(lambda: [x for x in self.agent_log(row["session_id"]) if "argv" in x])[0]
        i = log["argv"].index("--append-system-prompt")
        self.assertEqual(log["argv"][i + 1], guide.instructions("g", row["session_id"]))
        self.assertEqual(log["actor"], row["session_id"])                          # who it is, for its own `lighthouse actors`
        sent = self.until(lambda: self.messages(row["session_id"]))
        self.assertEqual(crew_senders.opened(sent[0])["from"], "actor")
        self.assertEqual([r["session_id"] for r in map(session_of, self.s.list()) if r.get("role")], [row["session_id"]])
        with open(sessions.log_path(row["session_id"])) as fh:                       # its log names them, not writes them
            self.assertIn("'<the instructions of its role>'", fh.read())

    def test_the_gatherer_agents_messages_say_they_are_its(self):
        coordinator = self.start_crew("g")["session_id"]
        self.coordination.send(coordinator, self.b, "Stop: A owns page.html until its PR is merged.")
        got = crew_senders.opened(self.until(lambda: self.messages(self.b))[0])
        self.assertEqual((got["from"], got["id"], got["over"]), ("coordinator", coordinator, "g"))
        self.coordination.send(self.b, coordinator[:8], "done")                             # answered by its id
        self.assertEqual(crew_senders.opened(self.until(lambda: self.messages(coordinator))[0])["id"], self.b)
        self.assertEqual(view_actors.listed(self.coordination, self.a)["actors"][0]["gatherer_agent"],
                         True)    # first in the list
        an_actor = self.until(lambda: [x for x in self.agent_log(self.b) if "argv" in x])[0]
        self.assertNotIn("--append-system-prompt", an_actor["argv"])                # an actor like any other: none
        self.assertEqual(an_actor["actor"], self.b)

    def test_a_new_actor_starts_like_another_with_the_message(self):
        other = os.path.join(self.tmp.name, "other")
        os.makedirs(other)
        c = self.s.create("g", other, permission_mode="acceptEdits", harness="claude").id
        self.names[c] = "In other"
        got = self.coordination.new(self.a, "Take over the docs: README.md is half done.", like=c[:8])
        new = got["actor"]["channel"]
        row = next(r for r in map(session_of, self.s.list()) if r["session_id"] == new)
        self.assertEqual((row["cwd"], row["permission_mode"], row["gatherer"]), (other, "acceptEdits", "g"))
        self.assertEqual(crew_senders.opened(self.until(lambda: self.messages(new))[0])["text"],
                         "Take over the docs: README.md is half done.")
        self.assertEqual(self.kept[-1][2][0]["payload"]["kind"], "new")

    def test_a_new_actor_like_one_another_instance_runs_starts_there_never_here(self):
        """(2026-12-15) Its folder is that machine's: the instance that runs the agent it is like starts it (its
        platform's agents.create, through the router) and is given its first message (AgentAPI's send). That instance
        not reached: refused, saying so, and nothing started here."""
        from lighthouse.agents.execution.runtime import agents as rows, instances
        from lighthouse.agents.model.errors import Refused
        there = os.path.join(self.tmp.name, "there")
        os.makedirs(there)
        c = self.s.create("g", there, permission_mode="acceptEdits", harness="claude").id
        asked, here = [], len(self.s.list())
        with unittest.mock.patch.object(rows, "mine", side_effect=lambda a: a != c), \
                unittest.mock.patch.object(rows, "instance_of", side_effect=lambda a: "inst-b" if a == c else None), \
                unittest.mock.patch.object(instances, "get", return_value={"name": "vm"}):
            with unittest.mock.patch.object(instances, "route", side_effect=lambda to, op, a, wait: (
                    asked.append((to, op, a)) or {"session_id": "remote-1", "cwd": a["cwd"]})), \
                    unittest.mock.patch.object(instances, "ask", side_effect=lambda to, call, a: asked.append((to, call, a))):
                got = self.coordination.new(self.a, "Take over the docs there.", like=c[:8])
            self.assertEqual(got["actor"]["channel"], "remote-1")
            (to, op, args), (to2, call, sent) = asked
            self.assertEqual((to, op, args["gatherer"], args["cwd"], args["harness"], args["permission_mode"]),
                             ("inst-b", "agents.create", "g", there, "claude", "acceptEdits"))
            self.assertEqual((to2, call, sent["agent"], sent["sender"]), ("inst-b", "send", "remote-1", self.a))
            self.assertIn("Take over the docs there.", sent["text"])
            self.assertEqual(len(self.s.list()), here)                     # nothing started here
            with unittest.mock.patch.object(instances, "route", side_effect=Refused(
                    "the Lighthouse instance inst-b is not connected to the server")):
                with self.assertRaises(crew_reach.CoordinationError) as refused:
                    self.coordination.new(self.a, "Again.", like=c[:8])
            self.assertIn("runs on vm, which did not start it", str(refused.exception))
            self.assertIn("nothing was started here", str(refused.exception))
            self.assertEqual(len(self.s.list()), here)

    def _owners(self, owners, own="inst-here", removed=False):
        """(2026-12-15) This instance `own`; each agent of `owners` ({agent: instance}) run by that instance, every
        other by this one; `removed`: those of other instances removed from the server (agents.py's `gone`)."""
        from lighthouse.agents.execution.runtime import agents as rows, instances
        of = lambda a: owners.get(a, own)                                      # noqa: E731
        stack = contextlib.ExitStack()
        stack.enter_context(unittest.mock.patch.object(rows, "own_instance", own))
        stack.enter_context(unittest.mock.patch.object(rows, "mine", side_effect=lambda a: of(a) == own))
        stack.enter_context(unittest.mock.patch.object(rows, "instance_of", side_effect=of))
        stack.enter_context(unittest.mock.patch.object(rows, "gone", side_effect=lambda a: removed and of(a) != own))
        stack.enter_context(unittest.mock.patch.object(instances, "get", return_value={"name": "vm",
                                                                                        "home": "/srv/lighthouse"}))
        return stack

    def _asked(self, answer=None, raised=None):
        """instances.py's `ask` stood in for: each ask kept, `answer` given (or `raised` raised) -> the asks."""
        from lighthouse.agents.execution.runtime import instances
        asked = []

        def ask(to, call, args):
            asked.append((to, call, args))
            if raised is not None:
                raise raised
            return {"status": "idle", "terminal": True} if answer is None else answer
        p = unittest.mock.patch.object(instances, "ask", side_effect=ask)
        p.start()
        self.addCleanup(p.stop)
        return asked

    def test_a_message_to_an_agent_another_instance_runs_is_asked_of_it_by_ids_alone(self):
        """(2026-12-15) Who may be messaged is decided here, as for any agent; the instance that runs it is then asked
        (instances.py's DELIVER, through the router) with ids alone -- who asks, whom, the group the router checks --
        never a sender's words or name; how its session took it there is the answer. Kept as sent here, nothing typed
        here."""
        from lighthouse.agents.execution.runtime import instances
        asked = self._asked({"status": "running", "terminal": True, "waits": coordination.WAITS_TURN})
        with self._owners({self.b: "inst-b"}):
            got = self.coordination.send(self.a, self.b[:6], "I am changing page.html: leave it to me.")
        (to, call, args), = asked
        self.assertEqual((to, call), ("inst-b", instances.DELIVER))
        self.assertEqual(args, {"actor": self.a, "agent": self.b, "ref": self.b, "with": [], "group": "g",
                                "alone": False, "text": "I am changing page.html: leave it to me."})
        self.assertEqual(got["session"], {"status": "running", "terminal": True, "waits": coordination.WAITS_TURN})
        self.assertEqual([e[2][0]["payload"]["to"] for e in self.kept], [self.b])  # kept as sent, in the sender's channel
        self.assertIsNotNone(self.coordination.delivered_at(self.b))
        time.sleep(0.3)
        self.assertEqual((self.messages(self.b), self.delivered), ([], []))       # nothing typed here

    def test_the_coordinator_agent_and_its_alias_reach_across_instances(self):
        """(2026-12-15) The coordinator agent here asks for an agent the other instance runs by its id; an agent here
        asks `coordinator` (and --with) while the coordinator agent over it runs on the other instance: the alias
        resolved here, and named as the alias in the ask, so that instance resolves it again."""
        crew = self.start_crew("g")["session_id"]
        asked = self._asked()
        with self._owners({self.b: "inst-b"}):
            self.coordination.send(crew, self.b, "Stop: A owns page.html until its PR is merged.")
        with self._owners({crew: "inst-b"}):
            got = self.coordination.send(self.a, "coordinator", "B and I both edit page.html", [self.b[:8]])
        (_, _, by_id), (to, _, by_alias) = asked
        self.assertEqual((by_id["actor"], by_id["agent"], by_id["ref"]), (crew, self.b, self.b))
        self.assertEqual((to, by_alias["actor"], by_alias["agent"], by_alias["ref"], by_alias["with"]),
                         ("inst-b", self.a, crew, "coordinator", [self.b[:8]]))
        self.assertEqual(got["to"]["id"], crew)

    def test_a_message_another_instance_did_not_confirm_is_refused_and_never_kept_as_sent(self):
        """(2026-12-15) The instance not connected, gone before it answered, refusing it, an older one not knowing the
        ask, a data server too old to check it, or an answer that is no delivery's: CoordinationError naming the
        instance, its words in it; its terminal there unable to take it: NotAtBox, as for one here; its instance
        removed from the server: refused plainly, nothing asked. None kept as sent, none taken as delivered."""
        from lighthouse.agents.model.errors import Refused as ApiRefused
        from lighthouse.utils import rpc
        failures = [(ApiRefused("the Lighthouse instance vm is not connected to the server"), "not connected"),
                    (ApiRefused("the Lighthouse instance inst-b went before it answered deliver: whether it was done is "
                                "not known"), "whether it was done is not known"),
                    (rpc.Refused("deliver: not asked of another Lighthouse instance's agents"), "not asked"),
                    (ApiRefused("Update the data server before messaging an agent on another Lighthouse client."),
                     "Update the data server"),
                    (rpc.Error("not delivered: agent x is not whom agent y reaches with that. Nothing was typed."),
                     "not whom")]
        for raised, words in failures:
            self._asked(raised=raised)
            with self._owners({self.b: "inst-b"}), self.assertRaises(crew_reach.CoordinationError) as got:
                self.coordination.send(self.a, self.b, "rebase please")
            self.assertRegex(str(got.exception), rf"agent {self.b[:8]} runs on the Lighthouse instance vm, which did not "
                                                 rf"confirm this message \(.*{words}")
        for answer in ({}, [], "sent", {"status": "idle"}, {"status": "idle", "terminal": "yes"},
                       {"status": "", "terminal": True}, {"status": "idle", "terminal": True, "waits": "soon"},
                       {"status": "idle", "terminal": True, "sent": True}):
            self._asked(answer=answer)
            with self._owners({self.b: "inst-b"}), self.assertRaisesRegex(
                    crew_reach.CoordinationError, r"did not confirm this message \(its answer was not a delivery's\)"):
                self.coordination.send(self.a, self.b, "rebase please")
        self._asked(raised=rpc.Refused("Claude Code's terminal shows a dialog", {"box": Box.HOLDS}))
        with self._owners({self.b: "inst-b"}), self.assertRaisesRegex(
                sessions.NotAtBox, f"not delivered: actor {self.b[:8]}'s terminal .* try again") as busy:
            self.coordination.send(self.a, self.b, "rebase please")
        self.assertEqual(busy.exception.box, Box.HOLDS)
        asked = self._asked()
        with self._owners({self.b: "inst-b"}, removed=True), self.assertRaisesRegex(crew_reach.CoordinationError,
                                                                                   "removed from this server"):
            self.coordination.send(self.a, self.b, "rebase please")
        self.assertEqual(asked, [])
        self.assertEqual(self.kept, [])                                            # none kept as sent
        self.assertIsNone(self.coordination.delivered_at(self.b))

    def _routed(self, **args):
        """`deliver_routed` asked by "inst-a", where `self.a` runs, for `self.b` (this instance's) unless `args` say."""
        return self.coordination.deliver_routed("inst-a", {"actor": self.a, "agent": self.b, "ref": self.b, "with": [],
                                                           "group": "g", "alone": False, "text": "Your tests pass.",
                                                           **args})

    def test_a_message_another_instance_asks_for_is_typed_here_its_sender_read_here(self):
        """(2026-12-15) The receiving side (`deliver_routed`): who asks and whom it reaches read from the home's
        records -- a Sender or a name in the ask counts for nothing -- then typed into this instance's agent, its
        `delivered` record keeping who it is from; how its session took it the answer. The alias, resolved here."""
        with self._owners({self.a: "inst-a"}):
            got = self._routed(sender={"from": "coordinator", "id": "boss"}, name="The boss")
        self.assertEqual(set(got) - {"waits"}, {"status", "terminal"})
        body = crew_messages.envelope({"kind": "actor", "id": self.a, "name": "Fix the editor"}, "Your tests pass.")
        self.assertEqual(self.until(lambda: self.messages(self.b))[0], body)
        self.assertEqual(self.until(lambda: self.delivered), [(self.b, body, crew_senders.opened(body))])
        self.assertEqual(self.delivered[0][2]["id"], self.a)
        self.assertIsNotNone(self.coordination.delivered_at(self.b))
        crew = self.start_crew("g")["session_id"]
        with self._owners({self.a: "inst-a"}):
            self._routed(agent=crew, ref="coordinator", text="We both edit page.html")
        self.assertIn("We both edit page.html", self.until(lambda: self.messages(crew))[0])

    def test_a_message_another_instance_asks_for_wrongly_is_refused_nothing_typed_nothing_taken_in(self):
        """(2026-12-15) Each refused before anything is typed, and no agent taken into the table (`adopt`): the asker
        not run by the instance that asked; a receiver not whom the asker reaches by that -- out of its scope, another
        than the alias names, or a name for another; an agent no one knows; one this instance does not run; a group
        other than the agent's (what the router checked); no sending instance."""
        crew = self.start_crew("g")["session_id"]
        outside = self.s.create("h", self.work, harness="claude").id                 # another group: out of a's reach
        before = len(self.s.list())
        cases = [({self.a: "inst-z"}, {}, "does not run on the Lighthouse instance that sent this"),
                 ({self.a: "inst-a"}, {"agent": outside, "ref": outside}, f"no agent {outside}"),
                 ({self.a: "inst-a"}, {"agent": self.b, "ref": "coordinator"}, "not whom agent"),
                 ({self.a: "inst-a"}, {"agent": crew, "ref": self.b}, f"names {self.b[:8]}, not agent {crew[:8]}"),
                 ({self.a: "inst-a"}, {"agent": "0f0f0f0f-0000-4000-8000-000000000000",
                                       "ref": "0f0f0f0f-0000-4000-8000-000000000000"}, "no agent 0f0f0f0f"),
                 ({self.a: "inst-a", self.b: "inst-c"}, {}, "not run by this Lighthouse instance"),
                 ({self.a: "inst-a"}, {"group": "h"}, "not in the group the message was checked for"),
                 ({self.a: "inst-a"}, {"alone": True}, "not in the group the message was checked for"),
                 ({self.a: "inst-a"}, {"ref": self.b, "with": [crew]}, "--with goes with `coordinator`")]
        for owners, args, why in cases:
            with self.subTest(why=why), self._owners(owners), self.assertRaisesRegex(crew_reach.CoordinationError, why):
                self._routed(**args)
        with self._owners({self.a: "inst-a"}), self.assertRaisesRegex(crew_reach.CoordinationError, "no sending"):
            self.coordination.deliver_routed("", {"actor": self.a, "agent": self.b, "ref": self.b, "group": "g",
                                                  "text": "hi"})
        time.sleep(0.3)
        self.assertEqual((self.messages(self.b), self.messages(crew), self.messages(outside), self.delivered),
                         ([], [], [], []))
        self.assertEqual(len(self.s.list()), before)                             # none taken in

    def test_the_agent_service_answers_another_instances_deliver_with_its_kind(self):
        """(2026-12-15) process.py's `_routed`: DELIVER answered by coordination's `deliver_routed`, the asking
        instance as the router named it; a refusal back as refused; a message box that cannot take it, its `box`
        with it (what the sender's instance makes NotAtBox again)."""
        from lighthouse.agents.execution.runtime import instances
        from lighthouse.agents.service import process
        from lighthouse.utils import rpc

        class Daemon:
            local = types.SimpleNamespace(parts=types.SimpleNamespace(coordination=self.coordination,
                                                                       registration_pending=None))
            _api = lambda me: me.local                                            # noqa: E731
            _registration_pending = process.Daemon._registration_pending
            _delivered = process.Daemon._delivered
        args = {"actor": self.a, "agent": self.b, "ref": self.b, "with": [], "group": "g", "alone": False,
                "text": "Rebase on main."}
        with self._owners({self.a: "inst-a"}):
            got = process.Daemon._routed(Daemon(), "inst-a", instances.DELIVER, args)
            self.assertIn("status", got)
            self.assertIn("Rebase on main.", self.until(lambda: self.messages(self.b))[0])
            with self.assertRaises(rpc.Error) as forged:                   # (the router named another instance)
                process.Daemon._routed(Daemon(), "inst-z", instances.DELIVER, args)
            self.assertEqual(forged.exception.kind, "refused")
            busy = sessions.NotAtBox("Claude Code's terminal shows a dialog", Box.HOLDS)
            with unittest.mock.patch.object(self.s, "send", side_effect=busy), self.assertRaises(rpc.Error) as refused:
                process.Daemon._routed(Daemon(), "inst-a", instances.DELIVER, args)
        self.assertEqual((refused.exception.kind, refused.exception.details), ("refused", {"box": Box.HOLDS}))

    def test_an_agent_of_this_instance_is_typed_here_never_asked_of_another(self):
        """(2026-12-15) Same instance as before: typed here, nothing asked of the router, its Sender kept here."""
        asked = self._asked()
        with self._owners({}):                                  # (instances registered, every agent this one's)
            got = self.coordination.send(self.a, self.b, "hello")
        self.assertEqual(asked, [])
        self.assertIn("status", got["session"])
        self.assertIn(crew_messages.envelope({"kind": "actor", "id": self.a, "name": "Fix the editor"}, "hello"),
                      self.until(lambda: self.messages(self.b)))
        self.assertEqual(self.until(lambda: self.delivered)[0][2]["id"], self.a)

    def test_who_started_a_new_actor_is_kept_in_its_channel_and_shown(self):
        """Step 26: its `started_by` record, in its channel before its first message -- which the home's reads give as
        its `started_by`, and `lighthouse actors` shows."""
        got = self.coordination.new(self.a, "Write the tests.")
        new = got["actor"]["channel"]
        self.assertEqual(got["actor"]["started_by"], self.a)
        self.assertEqual(self.starts, [("g", new, {"by": self.a})])
        listed = {x["channel"]: x for x in view_actors.listed(self.coordination, self.a)["actors"]}
        self.assertEqual(listed[new]["started_by"], self.a)
        self.assertNotIn("started_by", listed[self.b])                   # the user's: none
        self.assertEqual(view_actors.show(self.coordination, self.b, new[:8])["started_by"], self.a)

    def test_a_new_actors_name_is_recorded_in_its_channel_at_once_whatever_its_harness(self):
        """Codex picks its thread's id at its first call, but its session is kept under the platform's id from that call
        on (`ag --channel`): its name goes into that channel at once, as a Claude Code actor's does."""
        named = []
        with unittest.mock.patch.object(coordination, '_name_it',
                                        lambda o, g, channel, name: named.append((g, channel, name))):
            mine = self.coordination.new(self.a, "Write the tests.", name="Tests")["actor"]["channel"]
            codex = self.coordination.new(self.a, "Port the parser.", harness="codex",
                                          name="Parser")["actor"]["channel"]
            self.until(lambda: len(named) == 2)
            self.assertEqual(sorted(named), sorted([("g", mine, "Tests"), ("g", codex, "Parser")]))

    def test_no_app_s_agent_where_the_platform_finds_none(self):
        for asked in ("scribe", "docwriter"):
            with self.assertRaisesRegex(crew_reach.CoordinationError, f"no app named {asked} here starts an agent"):
                self.coordination.new(self.a, "Write.", cwd=self.work, **{asked: True})
        self.assertEqual(self.coordination.apps_offering(), {"apps": []})
        self.assertEqual(len(self.s.list()), 2)

    def test_show_says_what_an_actor_was_asked_said_and_changed(self):
        got = view_actors.show(self.coordination, self.a, self.b)
        self.assertEqual((got["asked"], got["said"], got["changed"]), ("write the docs", "The docs are written.", ["/w/README.md"]))


class RoleRecordTest(CoordinationBase):
    def test_reserved_coordinator_start_reuses_one_session(self):
        self.coordination._mark_roles = unittest.mock.Mock()
        token = str(uuid.uuid4())
        spec = StartSpec(group="g", cwd=self.work, role=sessions.COORDINATOR, reserved_id=token)
        ready = Barrier(2, timeout=5)

        def start():
            ready.wait()
            return self.api.start(spec).agent

        with ThreadPoolExecutor(max_workers=2) as callers:
            self.assertEqual(list(callers.map(lambda _: start(), range(2))), [token, token])

        listed = [item.agent for item in self.s.list() if item.agent.role == sessions.COORDINATOR]
        self.assertEqual([agent.id for agent in listed], [token])
        with unittest.mock.patch.object(home, "merged", return_value=True), \
                unittest.mock.patch.object(self.coordination.organization, "insert") as insert:
            moved = StartSpec(group="h", cwd=self.work, role=sessions.COORDINATOR, alone=True, reserved_id=token)
            self.assertEqual(self.api.start(moved).agent, token)
            self.assertEqual(self.api.session(token)["gatherer"], "g")
            insert.assert_not_called()

    def test_a_reserved_coordinator_finishes_its_own_group_after_the_folder_moves(self):
        self.coordination._mark_roles = unittest.mock.Mock()
        token = str(uuid.uuid4())
        with unittest.mock.patch.object(home, "merged", return_value=True), \
                unittest.mock.patch.object(self.coordination.organization, "insert") as insert:
            insert.side_effect = [RuntimeError("group unavailable"), None]
            spec = StartSpec(group="g", cwd=self.work, role=sessions.COORDINATOR, alone=True, reserved_id=token)
            with self.assertRaisesRegex(Refused, "group unavailable"):
                self.api.start(spec)
            moved = StartSpec(group="h", cwd=self.work, role=sessions.COORDINATOR, reserved_id=token)
            self.assertEqual(self.api.start(moved).agent, token)
        first, retry = insert.call_args_list
        self.assertEqual(retry.args[0], "h")
        first_events, retry_events = first.args[1], retry.args[1]
        self.assertEqual([e["id"] for e in first_events], [e["id"] for e in retry_events])
        self.assertEqual(retry_events[0]["payload"], {"group": "self:" + token, "under": "h", "name": ""})

    def test_a_coordinator_agent_in_a_group_shares_it_like_any_actor(self):
        """Step 26: its role record says what it is, and no longer `private` -- the policy then shows its channel to
        its group's other actors, as any actor's."""
        agent = self.api.start(StartSpec(group="g", cwd=self.work, role=sessions.COORDINATOR)).agent
        row = next(x.agent for x in self.coordination.started.list() if x.agent.id == agent)
        said = self.coordination._role_payload(row)
        self.assertEqual(said.get("role"), "coordinator")
        self.assertNotIn("private", said)


class PlacingSide(NoApplication):
    """An application's side that says where a new actor goes (`place`), and, for a subagent while `lead` names a
    folder, that its starter was made that folder's coordinator agent: what it was asked, kept."""

    def __init__(self):
        self.asked, self.lead = [], "Fix the editor"

    def place(self, asker, place, group, *, subagent=False):
        self.asked.append((asker, place, group, subagent))
        return {"group": "g", "then": None, **({"lead": {"folder": self.lead}} if subagent and self.lead else {})}


class SubagentStartTest(CoordinationBase):
    """Step 26: `actors_new`'s `subagent`, told the application's `place`; the asker made a lead by it is told so."""

    def setUp(self):
        super().setUp()
        self.side = PlacingSide()
        self.coordination = coordination.Coordination(self.s, watch=False, application=self.side,
                                                      records=view_actors.Records())
        self.api = LocalAgentAPI(AgentParts(sessions=self.s, hub=None, coordination=self.coordination,
                                            application=self.side))

    def test_a_subagent_s_place_is_the_application_s_and_its_lead_is_told_what_that_means(self):
        got = self.api.actors_new("Port the parser.", subagent=True, actor=self.a)
        self.assertEqual(self.side.asked, [(self.a, None, None, True)])
        self.assertIn('folder "Fix the editor"', got["lead"])
        self.assertIn("go on with your own task", got["lead"])
        new = got["actor"]["channel"]
        self.assertEqual(self.starts[-1], ("g", new, {"by": self.a, "subagent": True, "stay": False}))
        told = crew_senders.opened(self.until(lambda: self.messages(new))[0])["text"]
        self.assertEqual(told, crew_messages.as_subagent("Port the parser."))      # its task, then that it is a subagent
        self.assertTrue(told.startswith("Port the parser."))
        self.assertIn("Once you have answered you are closed: no need to close yourself.", told)
        self.assertIn("Your final reply is your answer: it reaches the agent that started you, so don't also send it "
                      "as a message.", told)                                 # (not answered twice: the wait has it)
        self.assertIn("unless you started it with `stay`", got["lead"])
        kept = self.api.actors_new("Review the parser.", subagent=True, stay=True, actor=self.a)["actor"]["channel"]
        self.assertEqual(self.starts[-1], ("g", kept, {"by": self.a, "subagent": True, "stay": True}))
        told = crew_senders.opened(self.until(lambda: self.messages(kept))[0])["text"]
        self.assertEqual(told, crew_messages.as_subagent("Review the parser.", stay=True))
        self.assertIn("to stay -- once you have answered you stay open for what it asks next", told)
        self.side.lead = None                                     # a coordinator agent's own folder: no lead made
        self.assertNotIn("lead", self.api.actors_new("Port the lexer.", subagent=True, actor=self.a))
        plain = self.api.actors_new("Write the docs.", actor=self.a)  # not a subagent: as before
        self.assertEqual(self.side.asked[-1], (self.a, None, None, False))
        docs = plain["actor"]["channel"]
        self.assertEqual(crew_senders.opened(self.until(lambda: self.messages(docs))[0])["text"], "Write the docs.")
        self.assertNotIn("lead", plain)
        self.assertEqual(self.starts[-1][2], {"by": self.a})


class SetRoleTest(CoordinationBase):
    """Step 26's `set_role`: a running actor made a coordinator agent (a lead), and an ordinary one again."""

    def records_of(self, channel):
        return [said for _, ch, said in self.roles if ch == channel]

    def test_an_actor_made_a_coordinator_agent_while_it_runs_is_told_nothing_at_launch(self):
        from lighthouse.agents.organization import roles
        from lighthouse.agents.model.scope import Scope
        self.api.set_role(self.a, "coordinator")
        self.assertEqual(self.api.session(self.a)["role"], "coordinator")
        self.assertEqual(self.records_of(self.a), [{"role": "coordinator", "lead": True}])
        self.assertEqual(view_actors.coordinators_of(self.coordination, self.b)["over"], [])   # no scope: no one
        self.coordination.set_scope(self.a, Scope(agents=[self.b], label="Docs"))
        self.assertEqual([x["id"] for x in view_actors.coordinators_of(self.coordination, self.b)["over"]], [self.a])
        self.assertEqual(len(self.records_of(self.a)), 1)              # its scope set: still a lead's record
        self.api.set_role(self.a, "coordinator")                         # a repeat: nothing
        self.coordination._mark_roles()                                  # nor the look of every coordinator agent
        self.assertEqual(len(self.records_of(self.a)), 1)
        with unittest.mock.patch.object(roles, "recorded", return_value=self.records_of(self.a)[-1]):
            self.assertEqual(guide.instructions("g", self.a), "")        # coordinator.md: never, at any launch
            again = coordination.Coordination(self.s, watch=False, application=self.side,
                                              records=view_actors.Records())   # the agent service started again
            again._mark_roles()
        self.assertEqual(len(self.records_of(self.a)), 1)                # a lead still, its record as it was
        self.assertNotEqual(guide.instructions("g", self.b), "")            # (any other's: its instructions)

    def test_one_made_ordinary_again_loses_its_scope_and_its_record_says_so(self):
        from lighthouse.agents.organization import kept_scopes
        from lighthouse.agents.model.scope import Scope
        crew = self.start_crew("g")["session_id"]                       # the user's, from its start
        self.coordination.set_scope(crew, Scope(agents=[self.b], label="Docs"))
        self.api.set_role(crew, None)
        self.assertIsNone(self.api.session(crew)["role"])
        self.assertEqual(self.records_of(crew)[-1], {"role": None})
        self.assertIsNone(kept_scopes.get(crew))
        self.assertEqual(view_actors.coordinators_of(self.coordination, self.b)["over"], [])
        self.coordination._mark_roles()
        self.assertEqual(self.records_of(crew)[-1], {"role": None})          # not a coordinator agent's to look at
        self.api.set_role(crew, None)                                    # a repeat: nothing
        self.assertEqual(len([r for r in self.records_of(crew) if r == {"role": None}]), 1)

    def test_a_lead_and_its_group_s_coordinator_agent_reach_each_other(self):
        from lighthouse.agents.model.scope import Scope
        crew = self.start_crew("g")["session_id"]                        # over the group g (its scope never set)
        self.api.set_role(self.a, "coordinator")                         # A leads B in a folder of g, as the platform
        self.coordination.set_scope(self.a, Scope(agents=[self.a, self.b], label="g/Fix the editor"))  # sets it
        self.assertEqual([x["id"] for x in view_actors.coordinators_of(self.coordination, self.a)["over"]], [crew])
        self.assertEqual(self.coordination.send(self.a, "coordinator", "Ready: may I push?")["to"]["id"], crew)
        self.assertEqual(self.coordination.send(self.a, crew[:8], "Pushed.")["to"]["id"], crew)   # by its id too
        self.assertEqual(self.coordination.send(crew, self.a, "Yes, push.")["to"]["id"], self.a)  # and back
        # one in no group among a scope's agents (an app's window, `app:<id>`): the group's no longer includes it, and
        # the lead reaches no one over it -- why the platform's scopes name agents only (tree/walk.ts's `scope`)
        self.coordination.set_scope(self.a, Scope(agents=["app:w1", self.a, self.b], label="g/Fix the editor"))
        self.assertEqual(view_actors.coordinators_of(self.coordination, self.a)["over"], [])

    def test_another_role_or_agent_is_refused(self):
        from lighthouse.agents.model.errors import Invalid, NotFound
        with self.assertRaises(Invalid):
            self.api.set_role(self.a, "manager")
        with self.assertRaises(NotFound):
            self.api.set_role("nobody-at-all", "coordinator")
        self.assertIsNone(self.api.session(self.a)["role"])


class FolderReachTest(CoordinationBase):
    """(Step 35's untie) A coordinator agent over a folder: its scope names the actors filed under the folder, whatever
    their group (the platform's tree/walk.ts), and it reaches each of them -- lists, names and messages it -- not only
    those of its own group."""

    def test_a_folder_s_coordinator_agent_reaches_its_actors_of_every_group(self):
        from lighthouse.agents.model.scope import Scope
        other = self.s.create("h", self.work, harness="claude").id       # an actor of another group, filed in the folder
        self.names[other] = "Plot the figures"
        crew = self.start_crew("g")["session_id"]
        self.coordination.set_scope(crew, Scope(agents=[crew, self.b, other], label="Paper"))
        got = view_actors.listed(self.coordination, crew)
        self.assertEqual({x["channel"] for x in got["actors"]} - {crew}, {self.b, other})
        self.assertNotIn(self.a, {x["channel"] for x in got["actors"]})  # of its group, not filed there: not its
        self.assertEqual(self.coordination.send(crew, "Plot the figures", "Ready?")["to"]["id"], other)
        self.assertEqual([x["id"] for x in view_actors.coordinators_of(self.coordination, other)["over"]], [crew])


def _plain(v):
    """`v` as the platform's answerText gives it: its nulls left out."""
    if isinstance(v, dict):
        return {k: _plain(x) for k, x in v.items() if x is not None}
    if isinstance(v, list):
        return [_plain(x) for x in v]
    return v


class AppWatches:
    """(37.3c) What the lighthouse app does of watches (apps/lighthouse/agent_tools/keeper.py), against the agent layer's
    AgentAPI as the platform asks it (the grants aside: the platform's to check): the watches kept here, looked at and
    told by `watch_look` and `watch_tell` -- so what the agent layer looks at and tells is tested as the app uses it."""

    def __init__(self, api):
        self.api, self.kept, self.next = api, {}, 1

    def when(self, watcher, ref, note=""):
        found = self.api.actors_find(ref, shown=True, actor=watcher)
        if found["id"] == watcher:
            raise crew_reach.CoordinationError("that is you: your turn is over when you end it")
        n, self.next = self.next, self.next + 1
        self.kept[n] = {"id": n, "group": found.get("group") or "", "watcher": watcher, "target": found["id"],
                        "note": (note or "").strip()[:crew_watches.NOTE_CHARS], "created": time.time(),
                        "seen_running": found.get("status") in crew_watches.BUSY, "outcome": None, "done": False}
        return {"watch": n, "target": found["shown"], "note": self.kept[n]["note"]}

    def watches(self, watcher):
        return {"watches": [{"watch": w["id"], "note": w["note"], "created": w["created"], "target": {"id": w["target"]}}
                            for w in self.kept.values() if w["watcher"] == watcher and not w["done"]]}

    def unwatch(self, watcher, n):
        w = self.kept.get(int(n))
        if w is None or w["watcher"] != watcher or w["done"]:
            raise crew_reach.CoordinationError(f"you have no watch {n} waiting")
        w.update(done=True, outcome="dropped")
        return {"dropped": int(n)}

    def check(self, now=None):
        """One look: each open watch looked at, a due one told -> the numbers told (or ended by a move)."""
        bare = lambda w: {k: x for k, x in w.items() if k != "done"}        # noqa: E731 - (as the app sends it)
        open_ = [w for w in self.kept.values() if not w["done"]]
        if not open_:
            return []
        told = []
        for look in self.api.watch_look([bare(w) for w in open_], now=now)["looked"]:
            w = self.kept[look["id"]]
            w.update(group=look["group"], seen_running=bool(look["seen_running"]))
            if not (look.get("tell") or look.get("moved")):
                continue
            got = self.api.watch_tell(bare(w), tell=look.get("tell"), moved=look.get("moved"),
                                      told_in=look.get("told_in"))
            if got.get("busy"):
                w["outcome"] = f"{crew_watches.DUE}{look.get('tell')}: {got['busy']}"[:300]
                continue
            w.update(done=True, outcome="moved" if look.get("moved") else "told" if got.get("told") else
                     f"not told: {got.get('failed')}")
            told.append(w["id"])
        return told


class _FakePlatform:
    """(37.3c) The platform as `lighthouse actors` asks it (POST /api/apps/agent/call {actor, tool, args}): the run's token
    checked by `run_of` (403 in its words, as the platform's routes), then the lighthouse app's tool actors_<op> -- the
    agent layer's call made as the agent (the app's actors.call_as: AgentAPI, the platform its caller), answered as the
    tool answers (its JSON, nulls left out; a refusal the tool's error, in the agent layer's words); its watches the
    app's own (AppWatches)."""

    def __init__(self, api):
        import http.server
        import threading
        from lighthouse.agents.model.errors import AgentAPIError
        from lighthouse.agents.service import callers
        from lighthouse.utils import run_token as tokens
        me = self
        self.api, self.watching, self.asked = api, AppWatches(api), []

        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, *_a):
                pass

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
                said = (self.headers.get(tokens.HEADER) or "").split(" ", 1)
                token = said[1] if len(said) == 2 and said[0].lower() == "bearer" else None
                me.asked.append((self.path, body, token))
                try:
                    callers.run_of(body.get("actor") or "", token)
                except AgentAPIError as exc:
                    return self.answer(403, {"error": str(exc)})
                op = str(body.get("tool") or "")[len("actors_"):]
                args = dict(body.get("args") or {})
                try:
                    if op in ("when", "watches", "unwatch"):
                        got = getattr(me.watching, op)(body["actor"], *args.values())
                    else:
                        got = getattr(me.api, f"actors_{op}")(**args, actor=body["actor"])
                    text, error = json.dumps(_plain(got)), False
                except (AgentAPIError, crew_reach.CoordinationError) as exc:
                    text, error = str(exc), True
                self.answer(200, {"content": [{"type": "text", "text": text}], "isError": error})

            def answer(self, status, value):
                raw = json.dumps(value).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def stop(self):
        self.server.shutdown()
        self.server.server_close()


class WatchBase(CoordinationBase):
    def setUp(self):
        super().setUp()
        self.coordinator = self.start_crew("g")["session_id"]
        self.app = AppWatches(self.api)               # (37.3c: the lighthouse app's, the agent layer's look and telling)

    def told(self):
        return [crew_senders.opened(m) for m in self.messages(self.coordinator)]


class WatchTest(WatchBase):

    def test_the_watcher_is_told_once_the_actor_it_watches_ends_its_turn(self):
        self.status[self.b] = status_words.RUNNING
        n = self.app.when(self.coordinator, self.b, "then tell A to rebase")["watch"]
        self.assertEqual(self.app.check(), [])                                     # still at work
        self.assertEqual([w["watch"] for w in self.app.watches(self.coordinator)["watches"]], [n])
        self.status[self.b] = status_words.IDLE
        self.assertEqual(self.app.check(), [n])
        got = self.until(self.told)[0]
        self.assertEqual((got["from"], got["id"], got["name"], got["how"], got["watch"]),
                         ("update", self.b, "Write the docs", "its turn is over", n))
        self.assertIn("It said last: The docs are written.", got["text"])
        self.assertIn("Your note: then tell A to rebase", got["text"])
        self.assertEqual(self.app.check(), [])                                     # once
        self.assertEqual(self.app.watches(self.coordinator)["watches"], [])

    def test_a_watch_whose_target_left_the_watcher_s_group_ends_and_says_only_that(self):
        n = self.app.when(self.coordinator, self.b, "then tell A to rebase")["watch"]
        with unittest.mock.patch.object(store_groups, 'now', return_value={self.b: "elsewhere", self.coordinator: "g"}):
            self.assertEqual(self.app.check(), [n])
        got = self.until(self.told)[0]
        self.assertEqual((got["from"], got["id"], got["how"], got["watch"]),
                         ("update", self.b, "it left your scope, so this watch has ended", n))
        self.assertEqual(got["text"], "")                                           # nothing of its work
        self.assertEqual(self.app.watches(self.coordinator)["watches"], [])

    def test_a_watch_whose_target_and_watcher_moved_together_goes_with_them(self):
        n = self.app.when(self.a, self.b)["watch"]
        with unittest.mock.patch.object(store_groups, 'now', return_value={self.a: "elsewhere", self.b: "elsewhere"}):
            self.assertEqual(self.app.check(), [])
        self.assertEqual((self.app.kept[n]["group"], self.app.kept[n]["done"]), ("elsewhere", False))

    def test_an_actor_never_seen_at_work_is_over_after_the_grace(self):
        n = self.app.when(self.coordinator, self.b)["watch"]
        self.assertEqual(self.app.check(),
                         [])                                     # a message may be on its way to it
        self.assertEqual(self.app.check(time.time() + crew_watches.WATCH_GRACE + 1), [n])

    def test_an_actor_waiting_on_the_user_or_on_its_background_work_is_not_done(self):
        n = self.app.when(self.coordinator, self.b)["watch"]
        later = time.time() + crew_watches.WATCH_GRACE + 1
        for status in (status_words.ASKING, status_words.BACKGROUND):                               # its turn waits; or will be woken
            self.status[self.b] = status
            self.assertEqual(self.app.check(later), [])
        self.status[self.b] = status_words.ERROR
        self.assertEqual(self.app.check(),
                         [n])                                    # seen at work: no grace needed
        self.assertEqual(self.until(self.told)[0]["how"], "its turn stopped on an error")

    def test_a_watcher_whose_box_cannot_take_it_is_told_later_of_the_end_it_missed(self):
        self.status[self.b] = status_words.RUNNING
        n = self.app.when(self.coordinator, self.b)["watch"]
        self.app.check()
        self.status[self.b] = status_words.IDLE
        busy = sessions.NotAtBox("a dialog has the keys", Box.AWAY)       # its terminal shows a dialog: nothing typed
        with unittest.mock.patch.object(self.s, "send", side_effect=busy):
            self.assertEqual(self.app.check(), [])
        self.assertEqual([w["watch"] for w in self.app.watches(self.coordinator)["watches"]],
                         [n])   # still to tell
        self.status[self.b] = status_words.RUNNING                                    # at work again meanwhile
        self.assertEqual(self.app.check(),
                         [n])                              # the end it missed, told all the same
        got = self.until(self.told)[0]
        self.assertEqual((got["watch"], got["how"]), (n, "its turn is over"))
        self.assertEqual(self.app.check(), [])                               # once

    def test_a_watch_is_dropped_by_its_watcher_alone(self):
        n = self.app.when(self.coordinator, self.b)["watch"]
        with self.assertRaisesRegex(crew_reach.CoordinationError, f"no watch {n}"):
            self.app.unwatch(self.a, n)
        self.assertEqual(self.app.unwatch(self.coordinator, n), {"dropped": n})
        self.assertEqual(self.app.check(time.time() + 60), [])
        with self.assertRaisesRegex(crew_reach.CoordinationError, "that is you"):
            self.app.when(self.b, self.b)


class WatchLookTest(WatchBase):
    """(37.3a, 37.3c) The lighthouse app's watches through AgentAPI: a look at each (`watch_look`) and its telling
    (`watch_tell`) -- what its watcher is told word for word; a busy box said, nothing typed, the end it missed told at
    a later look; a closed watcher opened again by the news, as any message to a closed actor opens it."""

    def test_told_word_for_word_with_its_note_and_its_sender(self):
        self.status[self.b] = status_words.RUNNING
        note = "then tell A to rebase\n  -- and say the PR's number"
        n = self.app.when(self.coordinator, self.b, note)["watch"]
        self.assertEqual(self.app.check(), [])                                             # at work: nothing yet
        self.status[self.b] = status_words.IDLE
        self.assertEqual(self.app.check(), [n])
        got = self.until(self.told)[0]
        self.assertEqual((got["from"], got["watch"], got["how"]), ("update", n, "its turn is over"))
        self.assertIn("Your note: then tell A to rebase\n  -- and say the PR's number", got["text"])
        self.assertEqual(self.delivered[-1][2]["from"], "update")                          # its sender kept beside it

    def test_a_busy_box_is_said_nothing_typed_and_the_end_it_missed_told_at_a_later_look(self):
        self.status[self.b] = status_words.RUNNING
        n = self.app.when(self.coordinator, self.b)["watch"]
        self.app.check()
        self.status[self.b] = status_words.IDLE
        busy = sessions.NotAtBox("a dialog has the keys", Box.AWAY)
        before = len(self.messages(self.coordinator))
        with unittest.mock.patch.object(self.s, "send", side_effect=busy):
            self.assertEqual(self.app.check(), [])
        self.assertIn("not delivered", self.app.kept[n]["outcome"])
        self.assertEqual(len(self.messages(self.coordinator)), before)                     # nothing typed
        self.status[self.b] = status_words.RUNNING                                         # at work again meanwhile
        self.assertEqual(self.app.check(), [n])                                            # the end it missed
        self.assertEqual(crew_senders.opened(self.until(lambda: self.messages(self.coordinator))[-1])["how"],
                         "its turn is over")

    def test_a_closed_watcher_is_opened_again_by_the_news_and_told(self):
        """A watcher closed (not discarded) when its watch's news comes: the message opens it again, as any message
        to a closed actor does, and it is told."""
        self.status[self.b] = status_words.RUNNING
        first = self.app.when(self.coordinator, self.b)["watch"]
        self.status[self.b] = status_words.IDLE
        self.assertEqual(self.app.check(), [first])
        self.until(lambda: self.messages(self.coordinator))                                # it runs: told once
        self.status[self.b] = status_words.RUNNING
        n = self.app.when(self.coordinator, self.b)["watch"]
        self.s.stop(self.coordinator)                                                      # closed, kept
        self.status[self.b] = status_words.IDLE
        self.assertEqual(self.app.check(), [n])                                            # opened again, told
        self.until(lambda: [x for x in self.messages(self.coordinator) if f"watch {n})" in x])


class HandingTest(WatchBase):
    """(37.3b, 37.3c) The watches of a home from before 37.3b, in the agent layer's table, handed over to the lighthouse
    app: each once, word for word, its number kept; one handed out and not kept handed out again; the table dropped
    once nothing waits in it (the last kept), never made again, a second start not failing on it."""

    def made(self, watcher, target, note="", seen_running=False):
        return crew_watches.add_watch("g", watcher, target, note, seen_running=seen_running)   # as one was kept then

    def test_each_is_handed_over_once_word_for_word_and_told_once_by_the_app(self):
        n1 = self.made(self.coordinator, self.b, "  a note,\n kept as written  ".strip(), seen_running=True)
        got = self.api.watches_handover()
        [w] = got["watches"]
        self.assertEqual((w["id"], w["watcher"], w["target"], w["note"], w["seen_running"]),
                         (n1, self.coordinator, self.b, "a note,\n kept as written", True))
        self.assertEqual(got["next"], n1 + 1)                                              # where numbers go on
        self.status[self.b] = status_words.IDLE                                            # its target ends meanwhile
        self.app.kept[n1] = {**w, "done": False}                                           # the app keeps it
        self.assertEqual(self.api.watches_handed([n1]), {"handed": [n1]})
        self.assertEqual(self.app.check(), [n1])
        self.assertEqual(self.app.check(), [])                                             # once
        self.assertEqual(self.api.watches_handover()["watches"], [])                       # (handed: never again)
        self.assertEqual(len(self.until(lambda: [m for m in self.messages(self.coordinator) if f"watch {n1})" in m])), 1)

    def test_one_handed_out_and_not_kept_is_handed_out_again_its_outcome_kept(self):
        n = self.made(self.coordinator, self.b)
        crew_watches.mark_watch(n, outcome=f"{crew_watches.DUE}idle: a dialog")
        [first] = self.api.watches_handover()["watches"]
        [again] = self.api.watches_handover()["watches"]                                   # not yet kept: again
        self.assertEqual((first["outcome"], again["outcome"]), (f"{crew_watches.DUE}idle: a dialog",) * 2)
        self.assertEqual(self.api.watch_look([again])["looked"][0]["tell"], status_words.IDLE)   # as it was then

    def test_the_table_is_dropped_once_nothing_waits_in_it_and_never_made_again(self):
        n1, n2 = self.made(self.coordinator, self.b), self.made(self.a, self.b)
        self.api.watches_handover()
        self.assertEqual(self.api.watches_handed([n1]), {"handed": [n1]})
        self.assertTrue(crew_watches._there())                                             # n2 waits: kept
        self.assertFalse(crew_watches.drop_if_done())
        self.assertEqual(self.api.watches_handed([n2]), {"handed": [n2]})
        self.assertFalse(crew_watches._there())                                            # the last kept: dropped
        self.assertFalse(crew_watches.drop_if_done())                                      # a second start: nothing
        self.assertEqual(self.api.watches_handover(), {"watches": [], "next": 1})
        self.assertEqual(self.api.watches_handed([n1]), {"handed": []})
        self.assertFalse(crew_watches._there())                                            # never made again

    def test_find_shows_the_target_as_the_list_shows_it(self):
        """(10.32) actors_find's `shown`: what the lighthouse app's when and watches answer."""
        shown = self.api.actors_find(self.b, shown=True, actor=self.coordinator)["shown"]
        listed = next(a for a in self.api.actors_list(all=True, actor=self.coordinator)["actors"] if a["id"] == self.b)
        for k in ("id", "channel", "link", "name", "status", "harness", "cwd"):
            self.assertEqual(shown.get(k), listed.get(k), k)


class WaitTest(CoordinationBase):
    """Step 26's `actors_wait`: an agent waits on others until each is done -- as a watch decides it -- or a time given;
    each one's whole final reply."""

    REPLY = "The docs are written: README.md, then the guide. " * 60     # longer than a watch's news says

    def setUp(self):
        super().setUp()
        from lighthouse.agents.service import waits
        for target, name, value in ((waits, "LOOK", 0.02), (crew_watches, "WATCH_GRACE", 0.5)):
            p = unittest.mock.patch.object(target, name, value)
            p.start()
            self.addCleanup(p.stop)
        self.last = {}                                  # each actor's latest activity, as its record says it

    def _group_agents(self, g, rows, given=None):
        return [{**a, "last": self.last.get(a["channel"])} for a in super()._group_agents(g, rows, given)]

    def _latest(self, g, channel, cwd=""):
        return LatestTurn(turns=1, asked="write the docs", said=self.REPLY, now=None)

    def wait(self, *refs, seconds=5.0, asker=None):
        begun = time.time()
        got = self.api.actors_wait(list(refs), seconds=seconds, actor=asker or self.a)
        return got["actors"], time.time() - begun

    def test_actors_done_are_answered_at_once_with_their_whole_reply(self):
        c = self.s.create("g", self.work, harness="claude").id
        self.status[c] = status_words.CLOSED
        got, took = self.wait(self.b, c[:8], self.b)
        self.assertLess(took, 0.4)                                        # no message on its way to either
        self.assertEqual([(x["id"], x["status"], x["done"]) for x in got],
                         [(self.b, status_words.IDLE, True), (c, status_words.CLOSED, True)])   # each once
        self.assertEqual(got[0]["reply"], self.REPLY.strip())
        self.assertEqual(got[0]["name"], "Write the docs")

    def test_one_at_work_is_waited_on_until_its_turn_is_over(self):
        import threading
        self.status[self.b] = status_words.RUNNING
        threading.Timer(0.3, lambda: self.status.update({self.b: status_words.IDLE})).start()
        (got,), took = self.wait(self.b)
        self.assertGreaterEqual(took, 0.25)
        self.assertEqual((got["done"], got["status"], got["reply"]), (True, status_words.IDLE, self.REPLY.strip()))
        for status in (status_words.ASKING, status_words.BACKGROUND):     # waiting on the user, or on its own work
            self.status[self.b] = status
            (got,), _ = self.wait(self.b, seconds=0.2)
            self.assertEqual((got["done"], got["reply"]), (False, None))

    def test_it_ends_at_its_time_saying_where_each_one_is(self):
        self.status[self.b] = status_words.RUNNING
        got, took = self.wait(self.b, seconds=0.3)
        self.assertGreaterEqual(took, 0.3)
        self.assertEqual([(x["id"], x["status"], x["done"], x["reply"]) for x in got],
                         [(self.b, status_words.RUNNING, False, None)])
        self.assertNotIn("cut", self.api.actors_wait([self.b], seconds=0.1, actor=self.a))   # its time: no more said
        with unittest.mock.patch.object(self.coordination.stop, "is_set", return_value=True):
            begun = time.time()
            whole = self.api.actors_wait([self.b], seconds=5, actor=self.a)   # the agent service stopping: at once
        self.assertLess(time.time() - begun, 0.2)
        self.assertFalse(whole["actors"][0]["done"])
        from lighthouse.agents.service import waits
        self.assertEqual(whole.get("cut"), waits.CUT)                     # (10.31) said cut: its caller asks again

    def test_it_ends_once_its_request_is_stopped(self):
        """Its caller no longer there for its answer -- the platform cancelled the call (a harness's Esc on the tool
        call), or hung up -- or the agent service stopping gracefully (37.3a) (utils/rpc's `current().ending()`): it
        ends at its next look, saying where each one is."""
        from lighthouse.utils import rpc
        self.status[self.b] = status_words.RUNNING
        set_at = time.time()
        until = set_at + 0.2

        class Request:                                  # the call as utils/rpc's server answers it
            def stopped(self):
                return time.time() >= until

            def ending(self):
                return self.stopped()
        with unittest.mock.patch.object(rpc, "current", return_value=Request()):
            (got,), took = self.wait(self.b, seconds=5)
        self.assertGreaterEqual(time.time() - set_at, 0.2)   # not before its request stopped, by the clock that stopped it
        self.assertLess(took, 1.0)
        self.assertEqual((got["done"], got["status"]), (False, status_words.RUNNING))

    def test_a_message_on_its_way_is_given_time_to_start_it(self):
        self.coordination.send(self.a, self.b, "Now the changelog, please.")
        (got,), _ = self.wait(self.b, seconds=0.1)
        self.assertFalse(got["done"])                                     # idle still: the message not taken yet
        self.last[self.b] = time.time() + 1                               # at work since it was delivered
        (got,), took = self.wait(self.b)
        self.assertTrue(got["done"])
        self.assertLess(took, 0.4)
        self.last.pop(self.b)
        self.coordination.send(self.a, self.b, "And the index.")
        (got,), took = self.wait(self.b)                                  # never started it: done after the grace
        self.assertTrue(got["done"])
        self.assertGreaterEqual(took, 0.4)

    def test_an_actor_the_asker_does_not_reach_is_refused(self):
        from lighthouse.agents.model.errors import Refused
        other = self.s.create("h", self.work, harness="claude").id         # of another group
        for refs, why in (([other], f"no agent {other}"), ([self.a], "that is you"), ([], "wait on which agents")):
            with self.assertRaisesRegex(Refused, why):
                self.api.actors_wait(refs, seconds=1, actor=self.a)


class CloseTest(CoordinationBase):
    """Step 26's `actors_close`: an actor closes itself once its turn is over, or one it started, or -- a coordinator
    agent -- one in its scope."""

    def setUp(self):
        super().setUp()
        self.stopped = []
        p = unittest.mock.patch.object(self.s, "stop", side_effect=self.stopped.append)
        p.start()
        self.addCleanup(p.stop)

    def test_an_actor_at_work_is_closed_once_its_turn_is_over(self):
        self.status[self.a] = status_words.RUNNING                       # asking from its own turn
        got = self.api.actors_close(actor=self.a)
        self.assertEqual((got["closed"], got["pending"], got["actor"]["id"]), (False, True, self.a))
        for status in (status_words.RUNNING, status_words.ASKING, status_words.BACKGROUND):
            self.status[self.a] = status
            self.assertEqual(self.coordination.close_due(), [])           # its turn not over yet
        self.assertEqual(self.stopped, [])
        self.status[self.a] = status_words.IDLE                          # its reply stored, its turn over
        self.assertEqual(self.coordination.close_due(), [self.a])
        self.assertEqual(self.stopped, [self.a])
        self.assertEqual(self.coordination.close_due(), [])               # once

    def test_one_not_at_work_is_closed_at_once(self):
        got = self.api.actors_close(None, actor=self.a)
        self.assertEqual((got["closed"], got["pending"], got["actor"]["status"]), (True, False, status_words.CLOSED))
        self.assertEqual(self.stopped, [self.a])

    def test_an_actor_closes_one_it_started_and_no_other(self):
        from lighthouse.agents.model.errors import Refused
        sub = self.coordination.new(self.a, "Port the parser.", subagent=True)["actor"]["channel"]
        self.status[sub] = status_words.RUNNING
        got = self.api.actors_close(sub[:8], actor=self.a)                # now, at work or not
        self.assertEqual((got["closed"], got["actor"]["id"]), (True, sub))
        self.assertEqual(self.stopped, [sub])
        with self.assertRaisesRegex(Refused, f"agent {self.b} is not yours to close"):
            self.api.actors_close(self.b, actor=self.a)                    # the user's
        with self.assertRaisesRegex(Refused, f"agent {sub} is not yours to close"):
            self.api.actors_close(sub, actor=self.b)                       # another's subagent
        self.assertEqual(self.stopped, [sub])

    def test_a_coordinator_agent_closes_one_in_its_scope(self):
        from lighthouse.agents.model.errors import Refused
        from lighthouse.agents.model.scope import Scope
        crew = self.start_crew("g")["session_id"]
        self.coordination.set_scope(crew, Scope(agents=[self.b], label="Docs"))
        self.assertTrue(self.api.actors_close(self.b, actor=crew)["closed"])
        with self.assertRaisesRegex(Refused, f"no agent {self.a}"):
            self.api.actors_close(self.a, actor=crew)                      # not in its scope: not reached
        self.assertEqual(self.stopped, [self.b])


class TouchingSide(NoApplication):
    """An application's side that says which actors the user touched (`touched`), or fails to: what it was asked,
    kept."""

    def __init__(self):
        self.marked, self.fails, self.asked = set(), False, []

    def touched(self, group):
        self.asked.append(group)
        if self.fails:
            raise RuntimeError("the application did not answer")
        return sorted(self.marked)


class SubagentCloseTest(CoordinationBase):
    """Step 26.4: a subagent is closed by the agent service once it has answered a turn its starter opened (the look's
    `subagents_due`, after the watches), unless started to stay -- decided from its records: its `started_by` record,
    its status, its latest turn."""

    def setUp(self):
        super().setUp()
        self.side = TouchingSide()                                      # nothing touched, unless a test says so
        self.coordination = coordination.Coordination(self.s, watch=False, application=self.side,
                                                      records=view_actors.Records())
        self.api = LocalAgentAPI(AgentParts(sessions=self.s, hub=None, coordination=self.coordination,
                                            application=self.side))
        self.turns, self.lasts = {}, {}                                 # each agent's latest turn, latest activity
        p = unittest.mock.patch.object(view_actors, "starts", self._starts)
        p.start()
        self.addCleanup(p.stop)

    def _starts(self, group):
        return {ch: dict(said) for g, ch, said in self.starts if g == group}

    def _group_agents(self, g, rows, given=None):
        return [{**a, "last": self.lasts.get(a["channel"], a["last"])} for a in super()._group_agents(g, rows, given)]

    def _latest(self, g, channel, cwd=""):
        return self.turns.get(channel) or LatestTurn()

    def answered(self, sub, by, said="Ported.", turns=1):
        """`sub`'s latest turn opened by a message of `by` (None: the user's, from Chat), and answered `said`."""
        self.turns[sub] = LatestTurn(turns=turns, asked="Port the parser.", said=said,
                                     asked_by={"from": "coordinator", "id": by, "name": None} if by else None)

    def started(self, text="Port the parser.", **kw):
        sub = self.coordination.new(self.a, text, subagent=True, **kw)["actor"]["channel"]
        self.until(lambda: self.messages(sub))                          # its first message taken: it runs
        self.until(lambda: self.row(sub).status != RunPhase.STARTING)
        return sub

    def row(self, ch):
        return next(r.agent for r in self.s.list() if r.agent.id == ch)

    def test_the_open_ones_are_handed_over_and_the_agent_service_closes_none_itself(self):
        """(37.3b) `subagents_handover`: the subagents open now, not started to stay, not touched -- the lighthouse app's
        to close; the agent service's own look no longer closes any."""
        sub = self.started()
        stays = self.started("Port the lexer.", stay=True)
        self.assertEqual(self.api.subagents_handover()["subagents"], [{"id": sub, "by": self.a, "group": "g"}])
        self.assertNotIn(self.coordination.subagents_due, self.coordination.looks())
        self.side.marked = {sub}                                           # the user touched it: not handed
        self.assertEqual(self.api.subagents_handover()["subagents"], [])
        self.side.marked = set()
        self.s.stop(sub)
        self.until(lambda: self.api.subagents_handover()["subagents"] == [])   # closed: not handed
        self.assertTrue(stays)

    def test_a_close_retires_its_run_s_token_before_it_returns(self):
        """(exec identity) Closed as asked: its run's token retired by the time `stop` returns -- before its end is
        recorded or the application told (`agent_closed`), so the platform never proves it again meanwhile."""
        sub = self.started()

        def hash_of():
            with store.reading() as conn:
                row = conn.execute("SELECT hash FROM run_tokens WHERE agent = ?", (sub,)).fetchone()
            return row[0] if row else None
        self.assertFalse(str(hash_of()).startswith("ended:"))
        self.s.stop(sub)
        self.assertTrue(str(hash_of()).startswith("ended:"))

    def test_the_app_s_look_finds_what_the_agent_service_s_own_closing_decides(self):
        """(37.3a) `subagents_look`: answered as `subagents_due` would close it -- the user's touch not looked at
        there (the application's: the platform's to check)."""
        sub = self.started()
        self.status[sub] = status_words.RUNNING
        self.assertEqual(self.api.subagents_look({sub: self.a})["looked"],
                         [{"id": sub, "group": "g", "answered": False}])
        self.status[sub] = status_words.IDLE
        self.answered(sub, None)                                          # the user's turn, from Chat: not its own
        self.assertEqual(self.api.subagents_look({sub: self.a})["looked"][0]["answered"], False)
        self.answered(sub, self.a)
        self.lasts[sub] = time.time() + 1
        self.assertEqual(self.api.subagents_look({sub: self.a})["looked"][0]["answered"], True)
        self.assertEqual(self.coordination.subagents_due(), [sub])                        # the agent service's: alike
        self.until(lambda: self.api.subagents_look({sub: self.a})["looked"] == [])         # closed: not listed

    def test_closed_once_it_has_answered_its_starter_s_turn_and_its_reply_whole_in_a_wait(self):
        sub = self.started()
        self.assertEqual(self.coordination.subagents_due(), [])          # no turn of its yet
        self.answered(sub, self.a, said="")
        self.assertEqual(self.coordination.subagents_due(), [])          # its turn has no answer yet
        self.status[sub] = status_words.RUNNING
        self.answered(sub, self.a, said="Ported: parser.py, then its tests. " * 40)
        self.assertEqual(self.coordination.subagents_due(), [])          # at work
        self.status.pop(sub)                                             # its turn over, its reply stored
        got = self.api.actors_wait([sub], seconds=2, actor=self.a)["actors"][0]
        self.assertEqual((got["done"], got["reply"]), (True, ("Ported: parser.py, then its tests. " * 40).strip()))
        self.assertEqual(self.coordination.subagents_due(), [sub])        # then closed, as `close` closes one
        self.until(lambda: self.row(sub).status == RunPhase.STOPPED)
        self.assertEqual(self.coordination.subagents_due(), [])          # once
        self.status[sub] = status_words.CLOSED
        got = self.api.actors_wait([sub], seconds=2, actor=self.a)["actors"][0]
        self.assertEqual((got["status"], got["done"], got["reply"][:7]), (status_words.CLOSED, True, "Ported:"))

    def test_not_while_it_asks_or_its_background_work_goes_on_nor_with_a_message_on_its_way(self):
        sub = self.started()
        self.answered(sub, self.a)
        for status in (status_words.ASKING, status_words.BACKGROUND, status_words.RUNNING):
            self.status[sub] = status
            self.assertEqual(self.coordination.subagents_due(), [], status)
        self.status.pop(sub)
        self.lasts[sub] = time.time() - 5                                # not at work since a message just delivered
        self.coordination.delivered[sub] = time.time()
        self.assertEqual(self.coordination.subagents_due(), [])
        self.coordination.delivered[sub] = time.time() - crew_watches.WATCH_GRACE - 1   # never taken in: done
        self.assertEqual(self.coordination.subagents_due(), [sub])

    def test_not_one_started_to_stay_nor_an_actor_not_a_subagent(self):
        kept = self.started("Review the parser.", stay=True)
        self.answered(kept, self.a)
        plain = self.coordination.new(self.a, "Write the docs.")["actor"]["channel"]
        self.until(lambda: self.messages(plain))
        self.answered(plain, self.a)
        self.assertEqual(self.coordination.subagents_due(), [])
        self.assertNotEqual(self.row(kept).status, RunPhase.STOPPED)

    def test_not_after_a_turn_the_user_opened_nor_another_s(self):
        sub = self.started()
        self.answered(sub, None)                                         # the user's message, from Chat
        self.assertEqual(self.coordination.subagents_due(), [])
        self.answered(sub, self.b)                                       # another actor's
        self.assertEqual(self.coordination.subagents_due(), [])
        self.answered(sub, self.a)
        self.assertEqual(self.coordination.subagents_due(), [sub])

    def test_a_follow_up_from_its_starter_opens_it_again_and_it_is_closed_again_once_answered(self):
        sub = self.started()
        self.answered(sub, self.a)
        self.assertEqual(self.coordination.subagents_due(), [sub])
        self.until(lambda: self.row(sub).status == RunPhase.STOPPED)
        ended = self.row(sub).ended
        self.lasts[sub] = ended - 1                                      # opened again by the user (its terminal):
        self.s.terminal(sub)                                             # its process ended since its latest activity
        self.until(lambda: self.row(sub).status != RunPhase.STOPPED)
        self.assertEqual(self.coordination.subagents_due(), [])          # not closed again
        self.s.stop(sub)
        self.until(lambda: self.row(sub).status == RunPhase.STOPPED)
        before = len(self.messages(sub))
        self.coordination.send(self.a, sub, "And the lexer, please.")    # its starter's follow-up: opened again
        self.until(lambda: len(self.messages(sub)) > before)
        self.assertIn("And the lexer, please.", self.messages(sub)[-1])
        self.until(lambda: self.row(sub).status != RunPhase.STOPPED)
        self.lasts[sub] = time.time()
        self.coordination.delivered[sub] = time.time() - 1               # taken in: at work since
        self.answered(sub, self.a, said="The lexer too.", turns=2)
        self.assertEqual(self.coordination.subagents_due(), [sub])        # answered: closed again

    def test_never_one_the_user_touched_as_the_application_says_nor_while_it_does_not_answer(self):
        """Renamed, saved, moved (or messaged, answered) by the user -- the application's marks (its `touched`), by the
        actor's own channel or the one it was started under -- it stays open (the user's choice 1)."""
        sub, other = self.started(), self.started("Port the lexer.")
        for ch in (sub, other):
            self.answered(ch, self.a)
        self.side.marked = {sub}                                         # renamed, say: the platform's mark
        self.side.fails = True
        self.assertEqual(self.coordination.subagents_due(), [])          # not answered: none closed now
        self.side.fails = False
        self.assertEqual(self.coordination.subagents_due(), [other])      # the untouched one alone
        self.assertEqual(self.side.asked, ["g", "g"])                    # asked only with one ready to close
        self.until(lambda: self.row(other).status == RunPhase.STOPPED)
        self.assertEqual(self.coordination.subagents_due(), [])
        self.assertNotEqual(self.row(sub).status, RunPhase.STOPPED)
        import dataclasses
        listed = self.s.list
        renamed = lambda: [Listed(dataclasses.replace(r.agent, started_as="first-name"), r.now)  # noqa: E731
                           if r.agent.id == sub else r for r in listed()]
        with unittest.mock.patch.object(self.s, "list", side_effect=renamed):
            self.side.marked = {"first-name"}                            # kept by the id it was started under
            self.assertEqual(self.coordination.subagents_due(), [])
        self.side.marked = set()
        self.assertEqual(self.coordination.subagents_due(), [sub])
        self.assertEqual(NoApplication().touched("g"), [])              # no application: none touched

    def test_decided_from_the_records_alone_after_a_restart(self):
        sub = self.started()
        kept = self.started("Review the parser.", stay=True)
        for ch in (sub, kept):
            self.answered(ch, self.a)
        again = coordination.Coordination(self.s, watch=False, application=self.side, records=view_actors.Records())
        self.assertEqual(again.subagents, {})                            # nothing in memory: read from the records
        self.assertEqual(again.subagents_due(), [sub])
        self.assertEqual(again.subagents, {sub: (self.a, False), kept: (self.a, True)})

    def test_list_and_show_say_whether_the_user_touched_one_another_agent_started(self):
        """10.20: an actor another agent started is shown with `touched` -- the application's, by its own channel or
        the one it was started under -- for its starter to close one started to stay only where the user has not; left
        out where the application did not answer, and for an actor no agent started."""
        kept = self.started("Review the parser.", stay=True)
        shown = lambda: self.api.actors_show(kept, actor=self.a)                         # noqa: E731
        listed = lambda: {v["id"]: v for v in self.api.actors_list(actor=self.a)["actors"]}  # noqa: E731
        self.assertIs(shown()["touched"], False)
        self.assertIs(listed()[kept]["touched"], False)
        self.assertNotIn("touched", listed()[self.b])                   # started by no agent: not said
        self.side.marked = {kept}                                        # messaged from Chat, say
        self.assertIs(shown()["touched"], True)
        self.assertIs(listed()[kept]["touched"], True)
        import dataclasses
        rows = self.s.list
        renamed = lambda: [Listed(dataclasses.replace(r.agent, started_as="first-name"), r.now)  # noqa: E731
                           if r.agent.id == kept else r for r in rows()]
        with unittest.mock.patch.object(self.s, "list", side_effect=renamed):
            self.side.marked = {"first-name"}                            # kept by the id it was started under
            self.assertIs(shown()["touched"], True)
        self.side.fails = True
        self.assertNotIn("touched", shown())                             # not answered: not said
        self.assertNotIn("touched", listed()[kept])


class CommandTest(CoordinationBase):
    """`lighthouse actors`, as an actor's shell runs it: (37.3c) every op asked of the lighthouse app's tools through the
    platform -- here a stand-in for it (_FakePlatform: the run's token checked by `run_of`, the agent layer's call made
    as the agent), the test's agent layer behind it. (The list's folders: the command's own tests' and the platform's.)"""

    def setUp(self):
        super().setUp()
        self.platform = _FakePlatform(self.api)
        self.url = self.platform.url

    def tearDown(self):
        self.platform.stop()
        super().tearDown()

    def run_cli(self, *args, env=None):
        out, err = io.StringIO(), io.StringIO()
        base = {"LIGHTHOUSE_PLATFORM": self.url, "CLAUDE_CODE_SESSION_ID": self.a, "LIGHTHOUSE_HOME": home.HOME}
        with unittest.mock.patch.dict(os.environ, base), redirect_stdout(out), redirect_stderr(err):
            for v in ("CODEX_THREAD_ID", "LIGHTHOUSE_AGENT", "LIGHTHOUSE_RUN_TOKEN"):
                os.environ.pop(v, None)
            os.environ.update(env or {})
            code = cli.main(list(args))
        return code, out.getvalue(), err.getvalue()

    def test_the_command_leaves_no_database_unclosed(self):
        """`lighthouse actors` in a process of its own, as an actor's shell runs it, every warning of a resource left
        open shown and the garbage collected before it ends: none -- a connection left to the collector says so on
        the command's stderr at a moment no one chose (what made CommandTest's `err == ""` fail at random)."""
        import subprocess
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        run = ("import gc, sys; from lighthouse.cli import actors as cli; code = cli.main(sys.argv[1:]); "
               "gc.collect(); sys.exit(code)")
        env = {k: v for k, v in os.environ.items() if k not in ("CODEX_THREAD_ID", "LIGHTHOUSE_AGENT", "LIGHTHOUSE_RUN_TOKEN")}
        env.update({"LIGHTHOUSE_PLATFORM": self.url, "CLAUDE_CODE_SESSION_ID": self.a, "LIGHTHOUSE_HOME": home.HOME,
                    "PYTHONPATH": root})
        for args in ([], ["--json", "list"], ["show", self.b[:8]]):
            done = subprocess.run([sys.executable, "-W", "always::ResourceWarning", "-X", "tracemalloc=10", "-c", run,
                                   *args], env=env, capture_output=True, text=True, timeout=60)
            self.assertEqual(done.returncode, 0, done.stderr)
            self.assertNotIn("ResourceWarning", done.stderr, args)

    def test_an_actor_lists_and_messages_the_others_from_its_shell(self):
        code, out, err = self.run_cli()
        self.assertEqual((code, err), (0, ""))
        self.assertIn(f'{self.a} "Fix the editor" (you) -- idle, claude, in', out)
        self.assertIn("No coordinator agent is over you: the user can start one over any folder of the list.", out)
        code, out, _ = self.run_cli("send", self.b[:8], "hello", "there")
        self.assertEqual(code, 0)
        self.assertIn(f'Sent to agent {self.b} ("Write the docs")', out)
        self.assertEqual(crew_senders.opened(self.until(lambda: self.messages(self.b))[0])["text"], "hello there")
        code, out, _ = self.run_cli("--json", "list")
        self.assertEqual(json.loads(out)["you"], self.a)

    def test_a_conflict_goes_to_the_coordinator_over_both_from_the_shell(self):
        code, _, err = self.run_cli("send", "coordinator", "--with", self.b[:8], "We both edit x.py")
        self.assertEqual(code, 1)
        self.assertIn(f"lighthouse agents: No coordinator agent is over you and agent {self.b}: no coordinator agent's scope "
                      "holds you all", err)
        crew = self.s.create("g", self.work, role=sessions.COORDINATOR, harness="claude").id     # the user's, over the group
        code, out, err = self.run_cli("send", "coordinator", "--with", self.b[:8], "We both edit x.py")
        self.assertEqual((code, err), (0, ""))
        self.assertIn(f'Sent to the coordinator agent over the folder "g" ({crew})', out)
        got = crew_senders.opened(self.until(lambda: self.messages(crew))[0])
        self.assertEqual((got["id"], got["text"]), (self.a, "We both edit x.py"))
        code, out, _ = self.run_cli("coordinators")
        self.assertIn(f'Coordinator agents over you, the nearest first: "g" ({crew}).', out)
        code, out, _ = self.run_cli()
        self.assertEqual(out.splitlines()[0], f'Coordinator agents over you, the nearest first: "g" ({crew}).')
        self.assertIn(f'{crew} "Coordinator agent" (the coordinator agent over the folder "g") -- idle', out)   # as the test lists it

    def test_subagents_from_the_shell_started_waited_on_and_closed(self):
        """Step 26: `new --subagent` (not an app named subagent), `wait` -- each one's status and whole final reply --
        and `close`, the asker's own once its turn is over."""
        code, out, err = self.run_cli("new", "--subagent", "--stay", "Review", "the", "parser.")
        self.assertEqual((code, err), (0, ""))
        kept = re.search(r"Started agent (\S+) ", out).group(1)
        self.assertEqual(self.starts[-1], ("g", kept, {"by": self.a, "subagent": True, "stay": True}))
        code, out, err = self.run_cli("new", "--subagent", "Port", "the", "parser.")
        self.assertEqual((code, err), (0, ""))
        new = re.search(r"Started agent (\S+) ", out).group(1)
        self.assertEqual(self.starts[-1], ("g", new, {"by": self.a, "subagent": True, "stay": False}))
        self.status[new] = status_words.RUNNING
        code, out, err = self.run_cli("wait", self.b[:8], new[:8], "--timeout", "0.3")
        self.assertEqual((code, err), (0, ""))
        done, waiting = out.split("\n\n")
        self.assertEqual(done, f'Agent {self.b} ("Write the docs") is done (idle). Its final reply:\n'
                               "The docs are written.")
        self.assertEqual(waiting.strip(), f"Agent {new} is not done yet (running): wait again, or be told with "
                                          f"`lighthouse agents when {new}`.")
        stopped = []
        with unittest.mock.patch.object(self.s, "stop", side_effect=stopped.append):
            code, out, err = self.run_cli("close", new[:8])
            self.assertEqual((code, out.strip(), err), (0, f"Closed agent {new}.", ""))
            code, _, err = self.run_cli("close", self.b)
            self.assertIn(f"agent {self.b} is not yours to close", err)
            self.status[self.a] = status_words.RUNNING                   # asked from its own turn
            code, out, _ = self.run_cli("close")
            self.assertEqual(out.strip(), "You will be closed once your turn is over: end it with your answer.")
            self.status[self.a] = status_words.IDLE
            self.assertEqual(self.coordination.close_due(), [self.a])
        self.assertEqual(stopped, [new, self.a])

    def test_an_actor_on_a_branch_is_refused(self):
        """(An older `lighthouse`'s --branch and --approve, which the platform refused saying agent branches were removed,
        until step 22.5b's full restart: the command has no such flag.)"""
        before = len(self.s.list())
        code, _, err = self.run_cli("new", "--branch", "--cwd", self.work, "Go.")       # ag's own: no such flag now
        self.assertEqual(code, 1)
        self.assertIn("no app named branch here starts an agent of its own", err)
        self.assertEqual(len(self.s.list()), before)                                    # nothing started

    def test_its_errors_are_said_plainly(self):
        code, _, err = self.run_cli("send", "nobody", "hi")
        self.assertEqual(code, 1)
        self.assertEqual(err.strip(), "lighthouse agents: no agent nobody in the group")
        code, _, err = self.run_cli("list", env={"CLAUDE_CODE_SESSION_ID": ""})
        self.assertIn("which agent asks?", err)
        for op in ("folders", "list"):                                      # (37.3c: every op the platform's)
            code, _, err = self.run_cli(op, env={"LIGHTHOUSE_PLATFORM": "http://127.0.0.1:1"})
            self.assertEqual(code, 1)
            self.assertIn("no platform answers at http://127.0.0.1:1", err)

    def test_no_op_opens_the_agent_service_s_socket(self):
        """(37.3c) AgentAPI 11.0 answers the platform alone: the command asks only the platform, whatever the op."""
        import socket
        real = socket.socket

        def only_tcp(family=socket.AF_INET, *a, **kw):
            if family == socket.AF_UNIX:
                raise AssertionError("lighthouse actors opened a unix socket")
            return real(family, *a, **kw)
        with unittest.mock.patch.object(socket, "socket", side_effect=only_tcp):
            for args in (("list",), ("show", self.b[:8]), ("send", self.b[:8], "hi"), ("coordinators",)):
                code, _, err = self.run_cli(*args)
                self.assertEqual((code, err), (0, ""), args)
        self.assertEqual({b["tool"] for _, b, _ in self.platform.asked},
                         {"actors_list", "actors_show", "actors_send", "actors_coordinators"})

    def test_a_sandbox_that_blocks_the_platform_is_named_with_the_way_around_it(self):
        import errno
        import socket
        import urllib.error
        refused = urllib.error.URLError(PermissionError(errno.EPERM, "Operation not permitted"))
        with unittest.mock.patch.object(cli.urllib.request, "urlopen", side_effect=refused):
            code, _, err = self.run_cli("folders")                     # (the list's folders: the platform's)
        self.assertEqual(code, 1)
        self.assertIn("a sandbox keeps this command from reaching the platform", err)
        self.assertIn('sandbox_permissions "require_escalated"', err)
        with unittest.mock.patch.object(cli.urllib.request, "urlopen", side_effect=refused):
            code, _, err = self.run_cli("list")                        # (37.3c: the platform's too)
        self.assertIn("a sandbox keeps this command from reaching the platform", err)

    def test_the_agent_the_command_runs_in_is_the_platform_s_else_its_harness_s(self):
        """LIGHTHOUSE_AGENT first: the id every part of Lighthouse knows the agent by. A codex thread's id is not the agent's
        (it is kept as its `harness_id` only once the agent is reopened); its harness's id is asked as only where the
        platform did not start the harness."""
        self.assertEqual(cli.actor_id({"CODEX_THREAD_ID": "t", "LIGHTHOUSE_AGENT": "x"}), "x")
        self.assertEqual(cli.actor_id({"CLAUDE_CODE_SESSION_ID": "c", "LIGHTHOUSE_AGENT": "x"}), "x")
        self.assertEqual(cli.actor_id({"CODEX_THREAD_ID": "t"}), "t")
        self.assertEqual(cli.actor_id({"LIGHTHOUSE_AGENT": "x"}, given="me"), "me")
        self.assertIsNone(cli.actor_id({}))
        from lighthouse.cli.pylib import agapps                              # agapps asks as the same, by the same list
        self.assertEqual(agapps.ACTOR_VARS, cli.ACTOR_VARS)
        with unittest.mock.patch.dict(os.environ, {"CODEX_THREAD_ID": "t", "LIGHTHOUSE_AGENT": "x"}):
            self.assertEqual(agapps.actor(), "x")

    def test_a_codex_agent_never_reopened_asks_from_its_shell_with_its_run_s_token_or_none(self):
        """A codex agent the platform started, in a terminal and never reopened: its row has no `harness_id`, so its
        thread's id names no agent. Its shell's `lighthouse actors` asks as LIGHTHOUSE_AGENT, and is answered as it -- a run
        from before run tokens (none), and one given a token."""
        from lighthouse.agents import db
        from lighthouse.agents.execution.runtime import run_tokens
        codex = self.s.create("g", self.work, harness="codex").id
        self.names[codex] = "Port the parser"
        with db.transaction(run_tokens.TABLE) as conn:                  # a run from before run tokens: no row
            run_tokens.forget(conn, codex)
        thread = "01a24e2c-8557-7342-8455-310d72c9d75d"
        shell = {"CLAUDE_CODE_SESSION_ID": "", "CODEX_THREAD_ID": thread, "LIGHTHOUSE_AGENT": codex}
        for given in (False, True):                                     # (its run given a token only then)
            with self.subTest(token=given):
                env = {**shell, **({"LIGHTHOUSE_RUN_TOKEN": run_tokens.mint(codex)} if given else {})}
                code, out, err = self.run_cli("--json", "list", env=env)
                self.assertEqual((code, err), (0, ""))
                self.assertEqual(json.loads(out)["you"], codex)
                code, out, err = self.run_cli("send", self.b[:8], "from", "codex", env=env)
                self.assertEqual((code, err), (0, ""))
                self.assertIn(f'Sent to agent {self.b} ("Write the docs")', out)
        code, _, err = self.run_cli("list", env={**shell, "LIGHTHOUSE_AGENT": ""})    # its thread's id: no agent's
        self.assertEqual(code, 1)
        self.assertIn(f"no agent {thread}", err)


class RealGathererTest(unittest.TestCase):
    """The view and coordination on a real gatherer: its gatherer agent named by its role, the messages an actor
    sent, its latest turn."""

    def setUp(self):
        from test_platform import HomeBase
        self.home = HomeBase("setUp")
        self.home.setUp()
        self.addCleanup(self.home.tearDown)

    def row(self, sid, role=None):
        return {"session_id": sid, "gatherer": "g", "harness": "codex", "cwd": "/w", "permission_mode": "auto",
                "created_at": "2026-10-27T00:00:00+00:00", "turns": 1, "status": "stopped", "last_error": None, "kept": 0,
                "model": None, "started_as": None, "ended": 0, "role": role, "queued": [], "terminal": False,
                "answer": None, "typed": None, "fullscreen": False, "pid": None, "since": None}

    def test_a_coordinator_agent_is_named_after_its_group_and_the_others_as_they_were(self):
        given = view_home.Given(coordinator_names=scopes.names)     # each named after its scope, as the service wires it
        got = {a["channel"]: a for a in view_home.group_agents("g", [Listed(Agent.from_session(self.row(c, role)), Running())
                                                                     for c, role in (("c1", sessions.COORDINATOR),
                                                                                     ("new", None))], given)}
        self.assertEqual(set(got), {"c1", "c2", "new"})                           # one with no message yet too
        self.assertEqual((got["c1"]["role"], got["c1"]["name"]), (sessions.COORDINATOR, {"text": "g coordinator", "by": "platform"}))
        self.assertNotIn("role", got["c2"])

    def test_what_an_actor_sent_stays_out_of_its_transcript(self):
        from replies import insert
        insert(self.home.m, "g", {"channel": "c1"}, [{"type": "actor_message", "id": "actor_message:1",
                                                       "payload": {"kind": "send", "to": "c2", "to_name": "Docs", "text": "hi", "at": 1}}])
        self.assertNotIn("actor_message", [e["type"] for e in view_events.transcript("g", "c1").get("events", [])])

    def test_an_actor_s_latest_turn_is_read_from_its_events(self):
        from replies import insert
        user = lambda text: {"type": "user_message", "payload": {"role": "user", "content": [{"type": "text", "text": text}]}}  # noqa: E731
        call = {"type": "tool_call", "payload": {"role": "assistant", "content": [
            {"type": "tool_use", "id": "w1", "name": "Write", "input": {"file_path": "/w/README.md", "content": "# Docs"}},
            {"type": "tool_use", "id": "w2", "name": "Write", "input": {"file_path": "/tmp/scratch.md", "content": "x"}}]}}
        said = {"type": "agent_message", "payload": {"role": "assistant", "content": [{"type": "text", "text": "Written."}]}}
        made = {"type": "model_call", "payload": {"kind": "turn", "harness": "claude"}}        # (its harness: Claude Code)
        insert(self.home.m, "g", {"channel": "c9"}, [made, user("hello"), said, user("write the docs"), call, said])
        got = REAL_LATEST("g", "c9", "/w")
        self.assertEqual((got.turns, got.asked, got.said, got.changed), (2, "write the docs", "Written.", ["/w/README.md"]))
        self.assertIsNone(got.now)
        self.assertEqual(REAL_LATEST("g", "nobody", "/w"), LatestTurn())

    def test_its_last_answer_counts_before_a_call_carries_it_back(self):
        """A turn's last answer, after its last model call -- here after closing itself, as a subagent does -- is
        recorded as it came (`reply_part`) and becomes conversation only when a next call carries it back, which may
        never come: what it said is read from it (an actors_wait's reply, step 26). One that broke off (a turn's call
        since, no end) does not count."""
        from replies import insert
        from lighthouse.agents.execution.harnesses import records
        user = {"type": "user_message", "payload": {"role": "user", "content": [{"type": "text", "text": "count the lines"}]}}
        close = {"type": "tool_use", "id": "t1", "name": "mcp__ag-apps__actors_close", "input": {}}
        made = {"type": "model_call", "payload": {"kind": "turn", "harness": "claude"}}
        insert(self.home.m, "g", {"channel": "c8"}, [made, user, *records.reply_parts("a1", [
            {"type": "tool_call", "payload": {"role": "assistant", "content": [close]}}]), records.reply_end("a1", "tool_use"),
            made, {"type": "tool_call", "payload": {"role": "assistant", "content": [close]}},
            {"type": "tool_output", "payload": {"role": "user", "content": [
                {"type": "tool_result", "tool_use_id": "t1", "content": "{\"pending\": true}"}]}}])
        self.assertIsNone(REAL_LATEST("g", "c8", "/w").said)                      # nothing said yet
        insert(self.home.m, "g", {"channel": "c8"}, [*records.reply_parts("a2", [
            {"type": "agent_message", "payload": {"role": "assistant", "content": [{"type": "text", "text": "7"}]},
             "text": "7"}])])
        got = REAL_LATEST("g", "c8", "/w")                                        # streaming still: said already
        self.assertEqual((got.said, got.now), ("7", None))
        insert(self.home.m, "g", {"channel": "c8"}, [records.reply_end("a2", "end_turn")])
        self.assertEqual(REAL_LATEST("g", "c8", "/w").said, "7")
        insert(self.home.m, "g", {"channel": "c8"}, [*records.reply_parts("a3", [
            {"type": "agent_message", "payload": {"role": "assistant", "content": [{"type": "text", "text": "Half"}]},
             "text": "Half"}]), made])                                            # broke off: a turn's call since
        self.assertEqual(REAL_LATEST("g", "c8", "/w").said, "7")


if __name__ == "__main__":
    unittest.main()
