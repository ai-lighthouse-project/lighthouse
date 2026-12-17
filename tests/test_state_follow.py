"""The reducer followed over a home (lighthouse/agents/knowledge/state/follow.py): what it says of each agent is what the
home lists, on a gatherer ag's own server wrote, as the hooks send their records -- the platform's follower, caught up
at each read, or each read's own; a snapshot resumed says what a replay from the start says, having read only what came
after; changes come by version; a database made again is read from its start; a ring of the hub wakes it; AgentAPI's
`state` and `changes` answer from it; and a follower that fails, or cannot start, leaves the home read all the same.
Made-up sessions throughout."""

import collections
import io
import json
import os
import sqlite3
from contextlib import closing
import sys
import tempfile
import time
import unittest
import unittest.mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import _suite_home  # noqa: E402,F401 - the suite's home, never the user's, before anything reads one
from lighthouse.agents.context import building as ag_home  # noqa: E402
from context_lines import serve  # noqa: E402
from context_lines import server_for  # noqa: E402
from lighthouse.agents.context.store import paths  # noqa: E402
from lighthouse.agents.execution.harnesses.claude.adaptor import ClaudeAdaptor  # noqa: E402
from lighthouse.agents.execution.harnesses import records  # noqa: E402
from lighthouse.agents.model.errors import NotFound  # noqa: E402
from lighthouse.agents.service.handlers import AgentParts, LocalAgentAPI  # noqa: E402
from lighthouse.agents.model.state import StatusCode  # noqa: E402
from lighthouse.agents.model import status as status_words
from lighthouse.agents.knowledge.agents import agent_records
from lighthouse.agents.knowledge.agents import home as view_home
from lighthouse.agents.knowledge.state import tail  # noqa: E402
from lighthouse.agents.service.handlers.testing import parts as agent_parts  # noqa: E402
from lighthouse.agents.knowledge.state import follow
from lighthouse.agents.knowledge import feed
from lighthouse.agents.execution.harnesses.base import Fact, Facts  # noqa: E402
from lighthouse.core import home as platform_home  # noqa: E402
from lighthouse.agents import db as store  # noqa: E402
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "probe"))
import replay  # noqa: E402 - tests/probe/replay.py, the developer's tool

ADAPTOR = ClaudeAdaptor()
TEXT = {"type": "text", "text": "Counting."}
CALL = {"type": "tool_use", "id": "toolu_1", "name": "Bash", "input": {"command": "wc -l rows.csv"}}
ASK = {"type": "tool_use", "id": "toolu_q", "name": "AskUserQuestion",
       "input": {"questions": [{"question": "Which file?", "options": [{"label": "a.csv"}, {"label": "b.csv"}]}]}}


def user(text):
    return {"role": "user", "content": [{"type": "text", "text": text}]}


def said(*blocks):
    return {"role": "assistant", "content": list(blocks)}


class HomeTest(unittest.TestCase):
    """A home whose gatherer `g` ag's own server writes, as the hooks send their records."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        saved = paths.TRACE_DIR, paths.HOME, platform_home.point_at(self.tmp.name)
        paths.HOME = platform_home.HOME
        paths.TRACE_DIR = os.path.join(paths.HOME, "groups")
        ag_home._HOMES.clear()
        # Put back as a cleanup, not in tearDown (which runs before the cleanups): after what a test started on the
        # home is stopped by its own -- a follower's thread kept its states on in the home put back, the default one.
        self.addCleanup(self.put_back, saved)
        self.facts = 0

    @staticmethod
    def put_back(saved):
        paths.TRACE_DIR, paths.HOME = saved[:2]
        platform_home.point_at(saved[2])
        ag_home._HOMES.clear()

    def ask(self, *requests):
        out = io.StringIO()
        serve(server_for(), [json.dumps(dict(r, id=i)) for i, r in enumerate(requests, 1)], out)
        return [json.loads(line) for line in out.getvalue().splitlines()]

    def record(self, channel, *events):
        self.ask({"op": "insert", "gatherer": "g", "properties": {"channel": channel}, "events": list(events)})

    def turn(self, channel, messages, named=True):
        """A turn's call: its conversation stored, and the call recorded -- `named`: with its read, as the hook once
        recorded it; else as it does now, as the call comes in, naming none. Its read."""
        got, = self.ask({"op": "rewrite", "gatherer": "g", "properties": {"channel": channel}, "cwd": "/w",
                         "events": ADAPTOR.to_events(messages)})
        self.record(channel, records.model_call("turn", "claude", "2.1.310", got.get("read_id") if named else None))
        return got.get("read_id")

    def reply(self, channel, answer, blocks, stop=None, read=None):
        parts = records.reply_parts(answer, ADAPTOR.to_events([said(*blocks)]))
        self.record(channel, *parts, *([records.reply_end(answer, stop, read)] if stop else []))

    def fact(self, channel, fact_type, **payload):
        self.facts += 1
        self.record(channel, records.fact(Fact(fact_type, str(self.facts), time.time(), payload), f"/made/up/{channel}.jsonl"))

    def agents(self):
        """The home's agents, by channel."""
        return {a["channel"]: a for g in view_home.home([])["gatherers"] for a in g["agents"]}

    def disagreements(self, follower):
        """The agents whose status the home lists in other words than the follower's state says (model/status.py's WORDS)."""
        now = time.time()
        follower.catch_up(now)
        listed = {a: x["status"] for a, x in self.agents().items()}
        return {a: (follower.tracked(a).status.value, word) for a, word in listed.items()
                if status_words.WORDS[follower.tracked(a).status.value] != word}

    def some_agents(self):
        """One agent of each kind: its turn over, at work, asking, stopped (Esc), failing, with a task in the
        background, and one whose calls name no read, stopped."""
        read = self.turn("over", [user("count the rows")])
        self.reply("over", "m1", [{"type": "text", "text": "There are 42 rows."}], "end_turn", read)
        read = self.turn("working", [user("count the rows")])
        self.reply("working", "m2", [TEXT, CALL], "tool_use", read)
        read = self.turn("asking", [user("count the rows")])
        self.reply("asking", "m3", [ASK], "tool_use", read)
        self.fact("asking", Facts.ASKED, call="toolu_q", kind="question", questions=ASK["input"]["questions"])
        read = self.turn("stopped", [user("count the rows")])
        self.record("stopped", records.call_failed(read, agent_records.HUNG_UP, "the harness hung up", "nothing"))
        read = self.turn("failing", [user("count the rows")])
        self.record("failing", records.call_failed(read, 429, "rate_limit_error: slow down"))
        read = self.turn("background", [user("run the tests")])
        self.fact("background", Facts.TASK_STARTED, task="b1", kind="command", label="npm test")
        self.reply("background", "m6", [{"type": "text", "text": "Started them."}], "end_turn", read)
        self.turn("unnamed", [user("count the rows")], named=False)
        read = self.turn("unnamed", [user("count the rows"), said(TEXT), user("and the columns?")], named=False)
        self.record("unnamed", records.call_failed(read - 1, agent_records.HUNG_UP, "the harness hung up", "text"))


class FollowTest(HomeTest):
    WANT = {"over": StatusCode.IDLE, "working": StatusCode.RUNNING, "asking": StatusCode.ASKING,
            "stopped": StatusCode.STOPPED, "failing": StatusCode.RUNNING, "background": StatusCode.BACKGROUND,
            "unnamed": StatusCode.RUNNING}

    def test_the_home_lists_what_it_says(self):
        self.some_agents()
        follower = follow.Follower(keep=False)
        self.assertEqual(self.disagreements(follower), {})
        self.assertEqual({a: follower.tracked(a).status for a in self.WANT}, self.WANT)
        self.assertEqual({a: x["status"] for a, x in self.agents().items()},
                         {a: status_words.WORDS[code.value] for a, code in self.WANT.items()})
        self.assertEqual(self.agents()["stopped"]["stopped"]["kind"], "interrupted")    # STOPPED: idle, as it stopped
        self.assertEqual(follower.tracked("asking").asking.text, "Which file?")
        self.assertEqual(follower.tracked("failing").failing.error, "rate_limit_error: slow down")
        read = self.turn("unnamed", [user("count the rows"), said(TEXT), user("and the columns?"), said(TEXT),
                                     user("and the header?")], named=False)
        self.record("unnamed", records.call_failed(read - 1, agent_records.HUNG_UP, "the harness hung up", "text"),
                    records.call_failed(read, agent_records.HUNG_UP, "the harness hung up", "text"))
        self.assertEqual(self.disagreements(follower), {})                # the newest call's read: hung up
        self.assertEqual(follower.tracked("unnamed").status, StatusCode.STOPPED)

    def test_a_stand_in_s_background_command_ends_with_the_executor_s_record_in_the_log(self):
        """The executor's `executor.ran`, as the platform puts it in the agent's channel (its call a property): read
        from the log, it ends the task the call started (step 23)."""
        read = self.turn("bg", [user("run the tests")])
        self.fact("bg", Facts.TASK_STARTED, task="b1", kind="command", label="npm test", call="toolu_bg")
        self.reply("bg", "m1", [{"type": "text", "text": "Started."}], "end_turn", read)
        follower = follow.Follower(keep=False)
        follower.catch_up()
        self.assertEqual(follower.tracked("bg").status, StatusCode.BACKGROUND)
        self.record("bg", {"type": "executor.ran", "id": "executor.ran:c1",
                           "payload": {"id": "c1", "command": "npm test", "code": 0, "background": True},
                           "properties": {"call": "toolu_bg"}})
        follower.catch_up()
        self.assertEqual(follower.tracked("bg").status, StatusCode.IDLE)

    def test_a_turn_answering_another_agent_is_none_of_the_users_in_the_home(self):
        """The home's `user_turn_last`: a coordinator agent's answer to the user, then to an actor's message -- its
        `delivered` record read from the log, and an actor's send stored in other words known by its `chat_stored`
        row -- is still the user's turn's activity, while `last` moves on."""
        talk = [user("merge it when the tests pass")]
        read = self.turn("crew", talk)
        self.reply("crew", "m1", [{"type": "text", "text": "Will do."}], "end_turn", read)
        follower = follow.Follower(keep=False)
        follower.catch_up()
        theirs = self.agents()["crew"]["user_turn_last"]
        self.assertEqual(theirs, self.agents()["crew"]["last"])
        envelope = 'Message from actor a2, "Tests" (answer it with: lighthouse actors send a2 "..."): they pass'
        self.record("crew", {"type": "delivered", "id": "delivered:1", "payload": {
            "text": envelope, "cid": "chat:1", "sender": {"from": "actor", "id": "a2", "name": "Tests",
                                                          "text": "they pass"}}})
        talk += [said({"type": "text", "text": "Will do."}), user(envelope)]
        read = self.turn("crew", talk)
        self.reply("crew", "m2", [{"type": "text", "text": "Merged."}], "end_turn", read)
        self.record("crew", {"type": "delivered", "id": "delivered:2", "payload": {
            "text": "Update: a2 is done", "cid": "chat:2", "sender": {"from": "update", "id": "a2", "text": ""}}})
        talk += [said({"type": "text", "text": "Merged."}), user("[wrapped] Update: a2 is done")]
        read = self.turn("crew", talk)
        conn = store.group_db("g")
        self.addCleanup(conn.close)
        stored = conn.execute("SELECT max(e.row_id) FROM events e JOIN event_types t USING (event_type_id) "
                              "WHERE t.name = 'user_message' AND e.text LIKE '[wrapped]%'").fetchone()[0]
        self.assertIsNotNone(stored)                                  # the wrapped message's row
        self.record("crew", {"type": "chat_stored", "id": "chat_stored:2", "payload": {"cid": "chat:2", "row": stored}})
        self.reply("crew", "m3", [{"type": "text", "text": "Noted."}], "end_turn", read)
        follower.catch_up()
        crew = self.agents()["crew"]
        self.assertGreater(crew["last"], theirs)
        self.assertEqual(crew["user_turn_last"], theirs)
        talk += [said({"type": "text", "text": "Noted."}), user("thanks, what next?")]
        read = self.turn("crew", talk)
        self.reply("crew", "m4", [{"type": "text", "text": "Nothing."}], "end_turn", read)
        self.assertEqual(self.agents()["crew"]["user_turn_last"], self.agents()["crew"]["last"])

    def test_the_users_turn_is_never_after_last_in_the_home(self):
        """The home's `user_turn_last` is never later than its `last`, which the page takes a look as of: the log's
        time of a call (its `model_call`) after the read log's for it -- as an older hook recorded them -- is the
        read log's, so a look reaches it and Finished goes."""
        read = self.turn("late", [user("count the rows")])           # its call, the newest it did: no answer yet
        self.record("late", records.call_failed(read, 500, "api_error: overloaded"))
        conn = store.group_db("g")
        self.addCleanup(conn.close)
        context = [row[2] for row in conn.execute("PRAGMA database_list") if row[1] == "context"]
        self.assertTrue(context and context[0])
        with closing(sqlite3.connect(context[0])) as w, w:          # the read log's time a quarter second before
            w.execute("UPDATE _reads SET read_at = strftime('%Y-%m-%dT%H:%M:%f+00:00', read_at, '-0.25 seconds')")
        late = self.agents()["late"]
        self.assertEqual(late["user_turn_last"], late["last"])

    def test_a_snapshot_resumed_reads_only_what_came_after_and_says_the_same(self):
        read = self.turn("a", [user("count the rows")])
        first = follow.Follower(keep=True)
        first.catch_up()
        first.save()
        kept = first.at_row(tail.HOME_SOURCE)                               # (the home's one log)
        self.reply("a", "m1", [TEXT, CALL], "tool_use", read)               # then more
        self.some_agents()
        later = time.time() + 10
        resumed = follow.Follower(keep=True)
        with unittest.mock.patch.object(tail, "events_after", side_effect=tail.events_after) as read_after:
            resumed.catch_up(later)
        self.assertEqual(read_after.call_args_list[0].args[1], kept)          # from the snapshot's last row on
        replayed = follow.Follower(keep=False)
        replayed.catch_up(later)
        for f in (resumed, replayed):
            f.tick(later)
        self.assertEqual(set(resumed.where), set(replayed.where))
        for agent in replayed.where:
            with self.subTest(agent):
                ours, theirs = resumed.tracked(agent).to_dict(), replayed.tracked(agent).to_dict()
                ours.pop("v"), theirs.pop("v")
                self.assertEqual(ours, theirs)

    def test_a_snapshot_an_older_reducer_kept_is_read_again_from_the_start(self):
        self.some_agents()
        first = follow.Follower(keep=True)
        first.catch_up()
        first.save()
        with store.transaction(follow.STATES) as conn:                  # kept before a field was remembered
            for agent, raw in conn.execute(f"SELECT agent, state FROM {follow.STATES}").fetchall():
                kept = json.loads(raw)
                kept["memory"].pop("answer_end", None)
                conn.execute(f"UPDATE {follow.STATES} SET state = ? WHERE agent = ?", (json.dumps(kept), agent))
        resumed = follow.Follower(keep=True)
        with unittest.mock.patch.object(tail, "events_after", side_effect=tail.events_after) as read_after, \
                unittest.mock.patch("sys.stderr", io.StringIO()):
            resumed.catch_up()
        self.assertEqual(read_after.call_args_list[0].args[1], 0)            # from its start
        self.assertGreater(min(c.v for c in resumed.changes(None)), max(c.v for c in first.changes(None)))
        self.assertEqual({a: resumed.tracked(a).status for a in self.WANT}, self.WANT)

    def test_changes_come_by_version(self):
        self.some_agents()
        follower = follow.Follower(keep=False)
        follower.catch_up()
        every = follower.changes(None)
        self.assertEqual({c.agent for c in every}, set(self.WANT))
        self.assertEqual([c.v for c in every], sorted(c.v for c in every))
        self.assertEqual(len({c.v for c in every}), len(every))
        since = every[-1].v
        self.assertEqual(follower.changes(since), [])
        self.reply("working", "m9", [{"type": "text", "text": "There are 42 rows."}], "end_turn")
        follower.catch_up()
        got = follower.changes(since)
        self.assertEqual([(c.agent, c.state.status.value) for c in got], [("working", "idle")])
        self.assertGreater(got[0].v, since)

    def test_a_change_is_never_below_the_hubs_count(self):
        self.some_agents()
        follower = follow.Follower(keep=False, version=lambda: 1000)
        follower.catch_up()
        self.assertTrue(all(c.v >= 1000 for c in follower.changes(None)))

    def test_a_database_made_again_is_read_from_its_start(self):
        self.some_agents()
        follower = follow.Follower(keep=False)
        follower.catch_up()
        for folder, prefix in ((paths.HOME, "log.db"), (os.path.join(paths.HOME, "agents"), "context.db")):
            for name in os.listdir(folder):                              # the home's log, and the context side's
                if name.startswith(prefix):
                    os.unlink(os.path.join(folder, name))
        ag_home._HOMES.clear()
        self.turn("new", [user("count the rows")])
        follower.catch_up()
        self.assertEqual(set(follower.where), {"new"})
        self.assertIsNone(follower.tracked("over"))

    def test_a_ring_of_the_hub_wakes_it(self):
        hub = feed.Hub()
        follower = follow.Follower(keep=True).start(hub)
        self.addCleanup(follower.close)
        self.turn("a", [user("count the rows")])
        hub.ring("g", "a")
        end = time.time() + 10
        while follower.tracked("a") is None and time.time() < end:
            time.sleep(0.02)
        self.assertEqual(follower.tracked("a").status, StatusCode.RUNNING)
        follower.close()
        self.assertEqual(follow.Follower(keep=True).agents(), {})          # (not loaded until it reads)
        resumed = follow.Follower(keep=True)
        resumed.catch_up()
        self.assertEqual(resumed.tracked("a").status, StatusCode.RUNNING)    # kept as it stopped


class LifecycleTest(HomeTest):
    """The platform's own: the follower started as it starts watching, the one each home read takes its statuses from."""

    def watching(self):
        api = LocalAgentAPI(AgentParts(sessions=None, hub=feed.Hub(), live_updates=True))
        api.start_watching()
        self.addCleanup(api.shutdown)
        return api

    def test_the_home_takes_its_statuses_from_the_followers_states_caught_up(self):
        self.some_agents()
        api = self.watching()
        with unittest.mock.patch.object(follow, "replayed", side_effect=AssertionError("read again")):
            got = {a["channel"]: a["status"] for g in api.home_agents()["gatherers"] for a in g["agents"]}
            self.assertEqual(got, {a: status_words.WORDS[code.value] for a, code in FollowTest.WANT.items()})
            self.reply("working", "m9", [{"type": "text", "text": "There are 42 rows."}], "end_turn")
            got = {a["channel"]: a["status"] for g in api.home_agents()["gatherers"] for a in g["agents"]}
        self.assertEqual(got["working"], status_words.IDLE)                    # caught up before it answered
        self.assertIsNotNone(agent_parts(api).follower)                       # the one the reads were given

    def test_a_follower_that_fails_leaves_the_home_read(self):
        self.some_agents()
        said = io.StringIO()
        api = self.watching()
        with unittest.mock.patch.object(follow.Follower, "catch_up", side_effect=RuntimeError("the log is unreadable")), \
                unittest.mock.patch("sys.stderr", said):
            got = {a["channel"]: a["status"] for g in api.home_agents()["gatherers"] for a in g["agents"]}
        self.assertEqual(got, {a: status_words.WORDS[code.value] for a, code in FollowTest.WANT.items()})   # read itself
        self.assertIn("state: the log not followed", said.getvalue())

    def test_a_follower_that_cannot_start_leaves_the_platform_going(self):
        self.some_agents()
        with unittest.mock.patch.object(follow.Follower, "start", side_effect=RuntimeError("no threads")), \
                unittest.mock.patch("sys.stderr", io.StringIO()) as said:
            api = self.watching()
        self.assertIsNone(agent_parts(api).follower)
        self.assertIn("state not followed", said.getvalue())
        got = {a["channel"]: a["status"] for g in api.home_agents()["gatherers"] for a in g["agents"]}
        self.assertEqual(got, {a: status_words.WORDS[code.value] for a, code in FollowTest.WANT.items()})


class ReplayTest(HomeTest):
    """`python tests/probe/replay.py`: the home's statuses now, and a snapshot kept set beside a replay from the start,
    read-only."""

    def test_a_snapshot_kept_says_what_a_replay_from_the_start_says(self):
        self.some_agents()
        follower = follow.Follower(keep=True)
        follower.catch_up()
        follower.save()
        with replay.read_only(platform_home.HOME):
            got = replay.against_snapshot()
            listed = replay.now_listed()
        self.assertEqual((got["compared"], got["agree"]), (len(FollowTest.WANT), len(FollowTest.WANT)))
        self.assertEqual(listed["codes"], dict(collections.Counter(c.value for c in FollowTest.WANT.values())))
        self.assertEqual(listed["words"], dict(collections.Counter(status_words.WORDS[c.value] for c in FollowTest.WANT.values())))
        with store.transaction(follow.STATES) as conn:                  # one kept wrong: the working one's said of another
            raw = conn.execute(f"SELECT state FROM {follow.STATES} WHERE agent = 'working'").fetchone()[0]
            conn.execute(f"UPDATE {follow.STATES} SET state = ? WHERE agent = 'over'", (raw,))
        with replay.read_only(platform_home.HOME):
            got = replay.against_snapshot()
        self.assertEqual([(x["agent"], x["kept"], x["replayed"]) for x in got["disagreements"]], [("over", "running", "idle")])

    def test_nothing_is_written(self):
        self.some_agents()
        with replay.read_only(platform_home.HOME):
            self.assertIsNone(replay.against_snapshot())                    # none kept
            with self.assertRaises(sqlite3.OperationalError):
                follow.Follower(keep=True).save()


class ApiTest(HomeTest):
    def test_state_and_changes_answer_from_the_follower(self):
        self.some_agents()
        api = LocalAgentAPI(AgentParts(sessions=None, hub=None))
        now = api.state("asking")                                        # its AgentNow, of its state alone
        self.assertEqual((now.code, now.status, now.asking["id"], now.queued), (StatusCode.ASKING, "asking", "toolu_q", []))
        with self.assertRaises(NotFound):
            api.state("nobody")
        every = api.changes(None)
        self.assertEqual({c.id: c.set["v"] for c in every}, {c.id: c.v for c in every})
        since = max(c.v for c in every)
        self.fact("asking", Facts.ASK_SETTLED, call="toolu_q", how="answered", result="a.csv")
        got = api.changes(since)
        self.assertEqual([(c.id, c.set["code"], c.set["asking"]) for c in got], [("asking", "running", None)])


if __name__ == "__main__":
    unittest.main()
