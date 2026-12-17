"""A copy's own local sessions' records are kept on this machine first (lighthouse/agents/execution/runtime/
local_records.py): what the agent service records of a session it runs here is committed to this copy's writable
history without the server, in the order taken; what an action waits for is there before the action, or the action
is refused; what already happened is in this machine's journal before `record` returns, survives the service
stopping, and is stored once however often it is sent. Where an entry may go is kept with it and judged again as it
is written, by the sender and by the history itself (the context service's `insert_expected`): what no longer holds
is set aside or held, never committed elsewhere. A fault of the journal stops it. Synthetic homes only: a server's
process stopped and started by the test, a copy of it, and the context service served in this process."""

import json
import os
import sqlite3
import subprocess
import sys
import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack, closing, contextmanager
from types import SimpleNamespace
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import _suite_home  # noqa: E402,F401 - the suite's home, never the user's, before anything reads one
from test_db_copy_service import CopyBed, _wait, homes  # noqa: E402
from test_db_service import start_service  # noqa: E402
from lighthouse.agents import log as agent_log  # noqa: E402
from lighthouse.agents.execution.runtime import actions, agents, facts, local_records, registry  # noqa: E402
from lighthouse.agents.execution.runtime.errors import SessionError  # noqa: E402
from lighthouse.agents.model.errors import Refused  # noqa: E402
from lighthouse.agents.organization import members, names  # noqa: E402
from lighthouse.agents.service import process  # noqa: E402
from lighthouse.utils import rpc  # noqa: E402

OWN, OTHER, NONE, UNKNOWN, UNSETTLED = (local_records.OWN, local_records.OTHER, local_records.NONE,
                                        local_records.UNKNOWN, local_records.UNSETTLED)
SENT, UNSENT, INVALID, REFUSED = local_records.SENT, local_records.UNSENT, local_records.INVALID, local_records.REFUSED
Owned = local_records.Owned


class Bed(CopyBed):
    """A copy of a server, its context service served here, and the agent service's local records over it."""

    def make_databases(self):
        super().make_databases()
        conn = self.there("agents/agents.db")
        conn.execute("DROP TABLE sessions")
        conn.execute(agents.SCHEMA)
        self.there("agents/context.db").execute("DROP TABLE _builds")

    def setUp(self):
        super().setUp()
        from lighthouse.agents.context import building
        from lighthouse.agents.context.store import connection
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.h = stack.enter_context(building.at(self.home))
        for key in ("HOME", "LIGHTHOUSE"):
            stack.enter_context(mock.patch.object(homes, key, self.home))
        stack.enter_context(mock.patch.object(agents, "own_instance", "vm1"))
        stack.enter_context(mock.patch.object(actions, "ENABLED", True))
        for wait in ("COMMIT_WAIT", "BEFORE_WAIT"):              # (a first request, cold, on a busy machine: waited
            stack.enter_context(mock.patch.object(local_records, wait, 120.0))   # for, not a test's to time)
        self.h.ensure()
        self.addCleanup(connection.release)
        homes.run(self.home, make=True)
        self.state = {"c": (OWN, "g")}           # each session, to this instance, and its group (agents.local_state)
        self.instance = "vm1"
        self.generation = None                   # None: this copy's and its history's own; "": no copy; else as said
        self.said = []
        self.records = self.fresh()
        self.addCleanup(agent_log.keep_local, agent_log.keep_local(self.records))
        self.context = None
        self.serve()
        self.addCleanup(self.unserve)

    def owned(self, channel):
        return Owned(*self.state.get(channel, (OTHER, None)))

    def now(self):
        return process.history_generation(self.home) if self.generation is None else self.generation

    def membership(self):
        from lighthouse.core.db import copy
        return copy.applied_position(homes.log_db(self.home))

    def fresh(self):
        """The agent service's local records as a service just started has them: nothing but the journal's file."""
        return local_records.LocalRecords(self.home, self.owned, members.runs_under, lambda: self.instance,
                                          self.membership, self.now, self.said.append)

    def serve(self, ops=None):
        from lighthouse.agents.context import service
        from lighthouse.agents.context.ops import Ops
        self.ops = ops or Ops(self.h.manager)
        self.context = rpc.serve(homes.context_socket(self.home), service.interface(), self.ops)

    def unserve(self):
        if self.context is not None:
            self.context.stop()
            self.context = None

    def read(self, sql, channel):
        from lighthouse.agents.context.store import owner
        file = owner.folder(self.home) / "current" / "log.db"
        if not file.exists():                                            # (nothing written here yet)
            return []
        with closing(owner.readonly(file)) as log:
            try:
                return log.execute(sql, (channel,)).fetchall()
            except sqlite3.OperationalError as exc:
                if "p_channel" in str(exc):                              # (no event of a channel yet)
                    return []
                raise

    def history(self, channel="c"):
        """This copy's writable history of `channel`, as a reader here finds it: [(type, event id)] in row order."""
        return self.read("SELECT t.name, e.event_id FROM events e JOIN event_types t USING(event_type_id) "
                         "WHERE e.p_channel = ? ORDER BY e.row_id", channel)

    def kinds(self, channel="c"):
        return [kind for kind, _ in self.history(channel)]

    def texts(self, channel="c"):
        return [json.loads(p)["text"] for (p,) in self.read(
            "SELECT e.payload_json FROM events e JOIN event_types t USING(event_type_id) "
            "WHERE e.p_channel = ? AND t.name = 'chat_sent' ORDER BY e.row_id", channel)]

    def payloads(self, channel="c"):
        return [json.loads(p) for (p,) in self.read("SELECT e.payload_json FROM events e WHERE e.p_channel = ?",
                                                    channel)]

    def on_server(self, channel="c"):
        with closing(sqlite3.connect(os.path.join(self.server, "log.db"))) as log:
            try:
                return log.execute("SELECT t.name, e.event_id FROM events e JOIN event_types t "
                                   "USING(event_type_id) WHERE e.p_channel = ? ORDER BY e.row_id",
                                   (channel,)).fetchall()
            except sqlite3.OperationalError as exc:
                if "p_channel" in str(exc):
                    return []
                raise

    def upload(self):
        from lighthouse.agents.context.store import owner

        def uploaded():
            owner.synchronize(self.home)
            with closing(owner.connect(self.home, check=False)) as local:
                return not local.execute("SELECT 1 FROM log._event_outbox LIMIT 1").fetchone()
        self.assertTrue(_wait(uploaded, 30))

    def no_server(self):
        """The server gone, and any call to it from here an error of the test's: nothing may wait for it."""
        self.stop_server()
        patch = mock.patch.object(self.running.svc.up, "call", side_effect=AssertionError("a call to the server"))
        patch.start()
        self.addCleanup(patch.stop)

    def revoke(self):
        """This copy's groups taken from it by the server, and its copies here made again without them."""
        from lighthouse.core.db import changes, copy
        with open(os.path.join(self.server, changes.COPIES_FILE), "w") as f:
            json.dump({"copies": {"vm1": {"scope": {"groups": []}}}}, f)
        for which in (homes.log_db, homes.context_db):
            self.running.svc.copy_of(which(self.home)).want()
            self.assertTrue(_wait(lambda: (copy.applied_position(which(self.home)) or {}).get("scope", "whole")
                                  != "whole", 30))

    def waiting(self, *texts, channel="c", group="g"):
        """Facts accepted while this machine's history does not answer: in the journal, then it answers again."""
        self.unserve()
        for n, text in enumerate(texts):
            self.assertTrue(self.records.after(group, channel, [sent(text, n)]))
        self.serve()

    def drained(self, records=None, seconds=150.0):
        return (records or self.records)._drain(time.monotonic() + seconds)

    def set_aside(self, records=None):
        return [(json.loads(r["raw"])["payload"].get("text"), r["why"]) for r in (records or self.records).refused()]

    def not_saved(self):
        return [line for line in self.said if line.startswith("NOT SAVED")]


def sent(text, n):
    return actions.new_event(actions.CHAT_SENT, text=text, cid=f"chat:{n}")


def taking(commit, refuse):
    """`commit`, but `refuse(event)` -- a `_NotTaken`, or None -- first."""
    def committing(e, event, end, retry=False, lane=None):
        no = refuse(event)
        if no is not None:
            raise no
        return commit(e, event, end, retry, lane)
    return committing


def not_taken(how, text=None):
    words = {SENT: "did not answer", UNSENT: "does not answer", INVALID: "does not take it", REFUSED: "refused it"}
    no = local_records._NotTaken(f"this machine's history {words[how]} (test)", how)
    return (lambda event: no if event["payload"].get("text") == text else None) if text else no


class Kept(Bed):
    def test_what_happened_and_what_waits_are_kept_here_in_order_with_the_server_gone_then_on_it_once(self):
        self.no_server()
        members.start_record("g", {"type": "group", "id": "group:c:first", "properties": {"channel": "c"},
                                   "payload": {"group": "g", "under": "g", "name": ""}})
        facts.state("g", "c", SimpleNamespace(status="terminal", turns=0, last_error=None, kept=0, ended=0))
        actions.chat_sending("g", "c", "hello", 12.0, "chat:1")          # (waited for: commits what is before it)
        self.assertEqual(self.kinds(), ["group", "session_state", "chat_sending"])
        self.assertEqual(self.payloads()[0], {"group": "g", "under": "g", "name": ""})   # (its own, none made up)
        self.assertEqual(self.records.waiting(), 0)
        actions.chat_sent("g", "c", "hello", 12.0, "chat:1")
        actions.terminal_input("g", "c", 13.0)
        self.assertEqual(self.records.waiting(), 2)                      # (in the journal as `record` returned)
        names.record("g", "c", "A name")                                 # (its record is the action: after the two)
        kinds = ["group", "session_state", "chat_sending", "chat_sent", "terminal_input", "name"]
        self.assertEqual(self.kinds(), kinds)
        self.assertTrue(all(event_id for _, event_id in self.history()))
        self.assertEqual(self.on_server(), [])
        mock.patch.stopall()
        self.proc = start_service(self.server)
        self.upload()
        self.assertEqual(self.on_server(), self.history())               # each once, in the order taken
        self.upload()
        self.assertEqual([k for k, _ in self.on_server()], kinds)

    def test_the_history_s_own_feed_tells_a_follower_of_each_commit_once_with_the_server_gone(self):
        from lighthouse.agents.knowledge import feed
        self.no_server()
        hub, told = feed.Hub(), []
        hub.on_change = lambda group, channel, what, row: told.append((time.monotonic(), channel, what, row,
                                                                       self.kinds()))
        follower = feed.ContextFollower(hub)                             # (the agent service's, on the real feed)
        self.addCleanup(follower.close)
        self.assertTrue(_wait(lambda: follower.following, 30))
        self.records.after("g", "c", [sent("one", 1)])
        self.assertEqual(told, [])                                       # (nothing told before it is committed here)
        began = time.monotonic()
        self.assertIsNone(self.drained())
        rows = [r for (r,) in self.read("SELECT e.row_id FROM events e WHERE e.p_channel = ? ORDER BY e.row_id", "c")]
        self.assertTrue(_wait(lambda: len([t for t in told if t[1] == "c" and t[2] == "events"]) >= len(rows), 30))
        mine = [t for t in told if t[1] == "c" and t[2] == "events"]
        self.assertCountEqual([t[3] for t in mine], rows, told)          # wakeups may arrive in either order
        self.assertTrue(all(t[4] == ["group", "chat_sent"] for t in mine), told)   # each read here as it was told
        self.assertLess(mine[-1][0] - began, 15.0)
        self.assertEqual([t for t in told if t[1] not in ("c", None)], [])

    def test_the_service_stopped_with_records_waiting_commits_them_in_order_when_it_runs_again(self):
        self.no_server()
        self.unserve()                                                   # this machine's history not answering
        for n in range(5):
            self.records.after("g", "c", [sent(f"m{n}", n)])
        self.assertEqual(self.records.waiting(), 5)
        self.assertEqual(self.kinds(), [])
        self.assertIn("does not answer", self.drained() or "")
        again = self.fresh()                                             # the agent service started again
        self.assertEqual(again.waiting(), 5)
        self.serve()
        again.after("g", "c", [sent("after the restart", 9)])            # accepted after: stored after
        self.assertIsNone(self.drained(again))
        self.assertEqual(self.texts(), [f"m{n}" for n in range(5)] + ["after the restart"])
        self.assertEqual(again.waiting(), 0)

    def test_the_events_of_one_fact_are_a_row_each_all_or_none_and_an_action_s_record_is_one(self):
        self.no_server()
        self.unserve()
        self.assertTrue(self.records.after("g", "c", [sent("a", 1), sent("b", 2)]))
        self.assertEqual(self.records.waiting(), 2)                      # one request each, in their order
        self.assertFalse(self.records.after("g", "c", [sent("x", 3), {"type": "chat_sent"}]))   # one not an event:
        self.assertEqual(self.records.waiting(), 2)                      # none of them taken
        self.serve()
        with self.assertRaises(agent_log.NotSaved):
            self.records.before("g", "c", [sent("p", 4), sent("q", 5)])
        self.assertIsNone(self.drained())
        self.assertEqual(self.texts(), ["a", "b"])

    def test_an_entry_stored_whose_answer_was_lost_is_sent_again_and_stored_once(self):
        self.no_server()
        for n in range(3):
            self.records.after("g", "c", [sent(f"m{n}", n)])
        commit, calls = self.records._commit, []

        def lost_once(e, event, end, retry=False, lane=None):
            rows = commit(e, event, end, retry, lane)
            calls.append((rows, lane))
            if len(calls) == 2:                                          # stored; its answer never had
                raise not_taken(SENT)
            return rows

        with mock.patch.object(self.records, "_commit", side_effect=lost_once):
            self.assertIn("did not answer", self.drained() or "")
            self.assertEqual(self.records.waiting(), 2)                  # the second kept, and the third behind it
            self.assertIsNone(self.drained())
        self.assertEqual(calls[2][0], [None])                            # sent again: stored already, by its id
        self.assertEqual({lane for _, lane in calls}, {"records"})       # beside its session's lane
        self.assertEqual(self.texts(), ["m0", "m1", "m2"])
        self.assertEqual(self.records.lost, [])

    def test_an_interrupted_drain_keeps_the_order_and_what_waits_refuses_an_action(self):
        self.no_server()
        for n in range(4):
            self.records.after("g", "c", [sent(f"m{n}", n)])
        with mock.patch.object(self.records, "_commit", side_effect=taking(self.records._commit,
                                                                          not_taken(UNSENT, "m2"))):
            self.assertIn("does not answer", self.drained() or "")
        self.assertEqual(self.texts(), ["m0", "m1"])
        self.assertEqual(self.records.waiting(), 2)
        with mock.patch.object(self.records, "_commit", side_effect=not_taken(UNSENT)), \
                mock.patch.object(local_records, "BEFORE_WAIT", 1.0):
            with self.assertRaises(agent_log.NotSaved) as refused:       # nothing overtakes what waits
                actions.chat_sending("g", "c", "typed too soon", 20.0, "chat:20")
        self.assertIn("earlier records still wait", str(refused.exception))
        self.assertFalse(refused.exception.uncertain)                    # (nothing of it was sent: a known refusal)
        actions.chat_sending("g", "c", "typed after", 21.0, "chat:21")   # the history answers again: the rest first
        self.assertEqual(self.kinds()[-3:], ["chat_sent", "chat_sent", "chat_sending"])
        self.assertEqual(self.texts(), ["m0", "m1", "m2", "m3"])
        self.assertNotIn("chat:20", json.dumps(self.payloads()))         # a refused action's record is never replayed

    def test_a_fact_the_journal_does_not_take_is_said_not_saved_and_never_committed_past_what_waits(self):
        self.no_server()
        self.records.after("g", "c", [sent("first", 1)])                 # waits in the journal
        with mock.patch.object(self.records, "_open", side_effect=OSError(28, "No space left on device")):
            self.assertFalse(self.records.after("g", "c", [sent("lost", 2)]))
        self.assertEqual([x["types"] for x in self.records.lost], ["chat_sent"])
        self.assertIn("No space left", self.records.lost[0]["why"])
        self.assertTrue(self.not_saved()[0].startswith("NOT SAVED: chat_sent for c"), self.said)
        self.assertEqual(self.texts(), [])                               # not committed another way, past `first`
        self.assertIsNone(self.drained())
        self.assertEqual(self.texts(), ["first"])                        # what the journal had, and nothing else

    def test_an_action_is_refused_plainly_when_this_machine_s_history_does_not_answer(self):
        self.no_server()
        self.unserve()
        with mock.patch.object(local_records, "CONNECT_FOR", 0.2):
            with self.assertRaises(agent_log.NotSaved) as refused:
                actions.chat_sending("g", "c", "hello", 12.0, "chat:1")
            self.assertFalse(refused.exception.uncertain)                # (nothing was sent: it did not answer)
            with self.assertRaises(names.NamingError) as unnamed:
                names.record("g", "c", "A name")
            self.assertNotIn("may or may not", str(unnamed.exception))
        self.assertEqual(self.records.waiting(), 0)                      # nothing kept to be recorded later
        self.serve()
        self.assertIsNone(self.drained())
        self.assertEqual(self.kinds(), [])

    def test_what_is_not_an_event_is_never_journaled_and_what_the_history_will_not_take_is_set_aside(self):
        self.no_server()
        self.records.after("g", "c", [{"type": "chat_sent"}])                       # no payload
        self.records.after("g", "c", [{"type": "chat_sent", "payload": {"x": {1, 2}}}])   # not JSON
        self.assertEqual(self.records.waiting(), 0)
        self.assertEqual(len(self.records.lost), 2)
        self.records.after("g", "c", [sent("bad", 1)])
        self.records.after("g", "c", [sent("good", 2)])
        with mock.patch.object(self.records, "_commit", side_effect=taking(self.records._commit,
                                                                          not_taken(INVALID, "bad"))):
            self.assertIsNone(self.drained())
        self.assertEqual(self.texts(), ["good"])                                    # one entry never holds the rest
        self.assertEqual([t for t, _ in self.set_aside()], ["bad"])
        self.assertEqual(len(self.records.lost), 3)
        self.assertEqual(len(self.not_saved()), 3)

    def test_a_fact_taken_by_a_process_that_dies_at_once_is_there_for_the_next(self):
        self.no_server()
        self.unserve()
        code = ("import os, sys\n"
                "from lighthouse.agents.execution.runtime import local_records as r\n"
                "kept = r.LocalRecords(sys.argv[1], lambda ch: r.Owned(r.OWN, 'g'), lambda g: g, lambda: 'vm1',\n"
                "                      lambda: {'scope': 'whole'}, lambda: sys.argv[2], lambda line: None)\n"
                "kept.after('g', 'c', [{'type': 'chat_sent', 'id': 'chat_sent:crash', 'payload': {'text': 'kept'}}])\n"
                "os._exit(9)\n")                                         # no thread ran, nothing was flushed after
        env = {k: v for k, v in os.environ.items() if not k.startswith("LIGHTHOUSE_")}
        env["PYTHONPATH"] = ROOT
        died = subprocess.run([sys.executable, "-P", "-c", code, self.home, self.now()], env=env, cwd=self.tmp)
        self.assertEqual(died.returncode, 9)
        again = self.fresh()
        self.assertEqual(again.waiting(), 1)
        self.serve()
        self.assertIsNone(self.drained(again))
        self.assertEqual(self.history(), [("group", mock.ANY), ("chat_sent", "chat_sent:crash")])

    def test_many_threads_keep_each_its_own_order_and_an_action_after_them_is_last(self):
        self.no_server()
        self.records.start()
        self.addCleanup(self.records.stop)
        threads = [threading.Thread(target=lambda t=t: [self.records.after("g", "c", [sent(f"{t}:{n}", t * 100 + n)])
                                                        for n in range(12)]) for t in range(6)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(60)
        actions.chat_sending("g", "c", "last", 99.0, "chat:last")        # everything accepted before it, first
        texts = self.texts()
        self.assertEqual((self.records.lost, self.said), ([], []))
        self.assertEqual(len(texts), 72)
        self.assertEqual(self.kinds()[-1], "chat_sending")
        for t in range(6):
            self.assertEqual([x for x in texts if x.startswith(f"{t}:")], [f"{t}:{n}" for n in range(12)])
        self.assertEqual(self.records.waiting(), 0)

    def test_only_this_instance_s_own_local_sessions_are_kept_here_and_it_is_asked_again(self):
        self.assertIsNone(agent_log.local_records("another"))            # not this instance's: the path it had
        self.assertIsNotNone(agent_log.local_records("c"))
        with self.assertRaises(agent_log.NotSaved):
            self.records.before("g", "another", [sent("x", 1)])
        with mock.patch.dict(os.environ, {"LIGHTHOUSE_LOG_SOCKET": homes.log_socket(self.home)}):
            actions.record("g", "another", [sent("through the server", 1)], wait=True)
        self.assertEqual(self.records.waiting(), 0)
        self.assertEqual([k for k, _ in self.on_server("another")], ["chat_sent"])
        self.state["c"] = (OTHER, None)                                  # another's from now on
        self.assertIsNotNone(agent_log.local_records("c"))               # (found its own a moment ago)
        with self.assertRaises(agent_log.NotSaved):                      # an action asks now, whatever was found
            self.records.before("g", "c", [sent("x", 2)])
        self.records.own["c"] = time.monotonic() - 1                     # (and one found before, once that is past)
        self.assertIsNone(agent_log.local_records("c"))

    def test_the_thread_commits_what_is_journaled_says_when_it_waits_and_again_when_it_has_long(self):
        self.no_server()
        self.unserve()
        with mock.patch.object(local_records, "RETRY_SECONDS", 0.1), mock.patch.object(local_records, "IDLE_SECONDS", 0.1), \
                mock.patch.object(local_records, "PATIENCE", 0.5):
            self.records.start()
            self.addCleanup(self.records.stop)
            self.records.after("g", "c", [sent("one", 1)])
            self.assertTrue(_wait(lambda: any("records wait to be saved" in line for line in self.said), 30))
            self.assertTrue(_wait(lambda: any("have waited over" in line for line in self.said), 30))
            self.assertEqual(self.records.waiting(), 1)                  # held, however long: never let go for it
            self.assertEqual(self.records.refused(), [])
            self.serve()
            self.assertTrue(_wait(lambda: self.texts() == ["one"], 30))
            self.assertTrue(_wait(lambda: any("that waited are saved" in line for line in self.said), 30))


class Faults(Bed):
    """A fault of the journal stops it: nothing passes what waits, nothing is destroyed, nothing is said saved."""

    def test_an_unexplained_refusal_holds_the_head_until_it_can_commit_in_order(self):
        self.no_server()
        first, second = sent("first", 1), sent("second", 2)
        self.records.after("g", "c", [first])
        self.records.after("g", "c", [second])
        with mock.patch.object(local_records, "PATIENCE", 0.0), \
                mock.patch.object(self.records, "_commit", side_effect=local_records._NotTaken("try later", REFUSED)):
            for _ in range(3):
                self.assertIn("try later", self.drained() or "")
                self.assertEqual(self.records.waiting(), 2)
                self.assertEqual(self.texts(), [])
            self.assertEqual(self.records.refused(), [])
        self.assertIsNone(self.drained())
        self.assertEqual(self.history(), [("group", mock.ANY), ("chat_sent", first["id"]),
                                          ("chat_sent", second["id"])])
        self.assertEqual(self.texts(), ["first", "second"])

    def test_an_entry_that_cannot_be_set_aside_stays_and_those_after_it_wait(self):
        self.no_server()
        self.records.after("g", "c", [sent("bad", 1)])
        self.records.after("g", "c", [sent("good", 2)])
        with mock.patch.object(self.records, "_commit", side_effect=taking(self.records._commit,
                                                                          not_taken(INVALID, "bad"))):
            with mock.patch.object(self.records, "_quarantine", side_effect=sqlite3.OperationalError("disk I/O error")):
                self.assertIn("could not be set aside", self.drained() or "")
                self.assertEqual(self.texts(), [])                       # `good` did not pass it
                self.assertEqual(self.records.waiting(), 2)
                self.assertEqual(self.records.lost, [])                  # nor was it said not saved: it is still kept
                self.assertEqual(self.records.refused(), [])
                with self.assertRaises(agent_log.NotSaved) as refused:   # and an action waits behind both
                    actions.chat_sending("g", "c", "hello", 1.0, "chat:9")
                self.assertFalse(refused.exception.uncertain)
                self.assertEqual(self.kinds(), [])
            self.assertIsNone(self.drained())                            # its storage back: set aside, then the rest
        self.assertEqual(self.texts(), ["good"])
        self.assertEqual(len(self.records.refused()), 1)
        self.assertEqual(len(self.not_saved()), 1)

    def test_an_unreadable_journal_stops_everything_and_is_left_as_it_is_until_it_is_put_right(self):
        self.no_server()
        self.records.after("g", "c", [sent("in the journal", 1)])
        folder = self.records.file.parent
        for name in os.listdir(folder):                                  # the journal's file is no database any more
            if name != local_records.JOURNAL:
                os.unlink(folder / name)
        self.records.file.write_bytes(b"this is not a database " * 200)
        before = (sorted(os.listdir(folder)), self.records.file.read_bytes())
        self.assertIn("cannot be read", self.drained() or "")
        self.assertFalse(self.records.after("g", "c", [sent("while it is unreadable", 2)]))
        self.assertEqual([x["types"] for x in self.records.lost], ["chat_sent"])   # said, not kept another way
        with self.assertRaises(agent_log.NotSaved) as refused:
            actions.chat_sending("g", "c", "hello", 1.0, "chat:9")
        self.assertFalse(refused.exception.uncertain)
        self.assertEqual(self.kinds(), [])                               # nothing committed past an unknown backlog
        self.assertEqual((sorted(os.listdir(folder)), self.records.file.read_bytes()), before)   # nothing touched
        with mock.patch.object(local_records, "RETRY_SECONDS", 0.1), mock.patch.object(local_records, "IDLE_SECONDS", 0.1):
            self.records.start()
            self.addCleanup(self.records.stop)
            self.assertTrue(_wait(lambda: any("cannot be read" in line for line in self.said), 30))
            time.sleep(0.5)
            self.assertFalse(any("are saved" in line for line in self.said), self.said)
            os.replace(self.records.file, str(self.records.file) + ".moved-by-hand")   # put right, by a person
            actions.chat_sending("g", "c", "hello again", 2.0, "chat:10")
            self.records.after("g", "c", [sent("after it was put right", 3)])
            self.assertTrue(_wait(lambda: self.texts() == ["after it was put right"], 30))
        self.assertEqual(self.kinds(), ["group", "chat_sending", "chat_sent"])

    def test_its_lock_not_had_in_time_is_waiting_never_saved(self):
        self.no_server()
        self.records.said = "an entry waited"                            # (it had said that records wait)
        self.records.after("g", "c", [sent("one", 1)])
        self.records.committing.acquire()                                # a commit that does not end
        try:
            with mock.patch.object(local_records, "COMMIT_WAIT", 0.2), \
                    mock.patch.object(local_records, "RETRY_SECONDS", 0.1):
                self.records.start()
                self.addCleanup(self.records.stop)
                self.assertTrue(_wait(lambda: any("still being saved" in line for line in self.said), 30))
                self.assertFalse(any("are saved" in line for line in self.said), self.said)
                self.assertEqual(self.texts(), [])
                with mock.patch.object(local_records, "BEFORE_WAIT", 0.3):
                    with self.assertRaises(agent_log.NotSaved) as refused:
                        actions.chat_sending("g", "c", "hello", 1.0, "chat:9")
                self.assertFalse(refused.exception.uncertain)
        finally:
            self.records.committing.release()
        with mock.patch.object(local_records, "RETRY_SECONDS", 0.1), mock.patch.object(local_records, "IDLE_SECONDS", 0.1):
            self.assertTrue(_wait(lambda: self.texts() == ["one"], 30))


def discard():
    return actions.new_event(facts.SESSION_DISCARDED)


class Replayed(Bed):
    """Where an entry may go is kept with it, and judged again as it is written."""

    def test_a_session_that_became_another_s_is_set_aside_its_discard_recorded_or_not(self):
        self.no_server()
        self.waiting("of a session reassigned since")
        self.assertTrue(self.records.after("g", "c", [discard()]))
        self.state["c"] = (OTHER, None)
        self.records.own["c"] = time.monotonic() + 60                    # (what it found before is not asked: read again)
        self.assertIsNone(self.drained())
        self.assertEqual(self.kinds(), [])
        self.assertEqual(len(self.set_aside()), 2)
        self.assertIn("not this instance's on this machine any more", self.set_aside()[0][1])
        self.assertEqual(len(self.not_saved()), 2)

    def test_a_session_gone_is_kept_only_with_its_discard_recorded_in_this_journal_else_held_however_long(self):
        self.no_server()
        self.waiting("of a session gone since")
        self.state["c"] = self.state["d"] = (NONE, None)
        with mock.patch.object(local_records, "PATIENCE", 0.0):          # (however long: never set aside for it)
            self.assertIn("nothing records that it was discarded", self.drained() or "")
            self.assertIn("nothing records that it was discarded", self.drained() or "")
            self.assertEqual((self.records.waiting(), self.records.refused(), self.texts()), (1, [], []))
            self.assertTrue(self.records.after("g", "d", [discard()]))  # another channel's: no proof of this one's,
            self.assertIn("nothing records", self.drained() or "")       # and it waits behind it
            self.assertEqual((self.records.waiting(), self.kinds("d")), (2, []))
            self.generation = "another-copy:another-history"             # nor another generation's
            self.assertTrue(self.records.after("g", "c", [discard()]))
            self.generation = None
            self.assertIn("nothing records", self.drained() or "")
        self.assertTrue(self.records.after("g", "c", [discard()]))      # its own, at or after it: proof
        self.assertIsNone(self.drained())
        self.assertEqual(self.kinds(), ["group", "chat_sent", "session_discarded"])
        self.assertEqual(self.kinds("d")[-1], "session_discarded")
        self.assertEqual((self.records.held(), self.records.refused()), (1, []))

    def test_a_session_in_another_group_now_or_run_under_another_is_set_aside(self):
        self.no_server()
        self.waiting("moved since")
        self.state["c"] = (OWN, "g2")
        self.assertIsNone(self.drained())
        self.state["c"] = (OWN, "g")
        self.waiting("its run-under changed")
        with mock.patch.object(self.records, "under", side_effect=lambda group: "another"):
            self.assertIsNone(self.drained())
        self.assertEqual(self.texts(), [])
        self.assertEqual([t for t, _ in self.set_aside()], ["moved since", "its run-under changed"])
        self.assertIn("is in the group g2 now, and it was accepted in g", self.set_aside()[0][1])
        self.assertEqual(self.on_server(), [])

    def test_another_instance_s_is_held_and_another_home_s_is_set_aside(self):
        self.no_server()
        self.waiting("another instance started")
        self.instance = "vm2"
        self.assertIsNone(self.drained())
        self.assertEqual((self.texts(), self.records.refused(), self.records.waiting(), self.records.held()),
                         ([], [], 1, 1))
        self.instance = "vm1"
        self.assertIsNone(self.drained())
        self.assertEqual(self.texts(), ["another instance started"])
        self.waiting("another home")
        with mock.patch.object(self.records, "home_id", "another-home"):
            self.assertIsNone(self.drained())
        self.assertEqual([t for t, _ in self.set_aside()], ["another home"])

    def test_what_cannot_be_read_and_what_is_unsettled_is_held_however_long_never_set_aside(self):
        self.no_server()
        self.waiting("kept")

        def unread(channel):
            raise sqlite3.OperationalError("database is locked")
        with mock.patch.object(local_records, "PATIENCE", 0.0):
            with mock.patch.object(self.records, "owner", side_effect=unread):
                self.assertIn("could not be read", self.drained() or "")
            for state, words in ((UNKNOWN, "cannot be read now"), (UNSETTLED, "membership is not on this machine")):
                self.state["c"] = (state, None)
                self.assertIn(words, self.drained() or "")
            self.state["c"] = (OWN, "g")
            with mock.patch.object(self.records, "membership", return_value=None):
                self.assertIn("could not be read", self.drained() or "")
            with mock.patch.object(self.records, "generation", side_effect=LookupError("its history has no id yet")):
                self.assertIn("could not be read", self.drained() or "")
            self.assertEqual((self.records.waiting(), self.records.refused(), self.texts()), (1, [], []))
        self.assertIsNone(self.drained())
        self.assertEqual(self.texts(), ["kept"])

    def test_a_copy_s_membership_is_read_again_listed_then_or_unchanged_since_or_set_aside(self):
        cases = [("listed then and now", ("s1", 1), ("s1", 1), True),
                 ("new here, membership unchanged", ("s1", 0), ("s1", 0), True),
                 ("new here, listed since", ("s1", 0), ("s2", 1), True),
                 ("a copy of everything now", ("s1", 1), ("whole", None), True),
                 ("listed then, not now", ("s1", 1), ("s1", 0), False),
                 ("new here, membership changed, not listed", ("s1", 0), ("s2", 0), False),
                 ("of everything then, not listed now", ("whole", None), ("s2", 0), False),
                 ("not read then, listed now", LookupError("not read"), ("s2", 1), True),
                 ("not read then, not listed now", LookupError("not read"), ("s2", 0), None)]
        for text, then, now, holds in cases:
            with mock.patch.object(self.records, "_scope", **({"side_effect": then} if isinstance(then, Exception)
                                                              else {"return_value": then})):
                e = self.records._entry("g", "c", sent(text, 1), self.owned("c"))
            with mock.patch.object(self.records, "_scope", return_value=now):
                verdict, expect = self.records._judge(e)
            if holds:
                self.assertIsNone(verdict, text)
                self.assertEqual((expect["scope"], expect["listed"], expect["group"], expect["history"]),
                                 (now[0], bool(now[1]), "g", self.now()), text)
            elif holds is None:
                self.assertEqual(verdict[0], local_records.HOLD, text)
            else:
                self.assertEqual(verdict, (local_records.ASIDE, "this copy may no longer hold its channel"), text)

    def test_a_group_taken_from_this_copy_while_records_wait_they_are_set_aside_not_kept_here_nor_sent(self):
        self.records.after("g", "c", [sent("before, while it may hold it", 1)])
        self.assertIsNone(self.drained())
        self.waiting("accepted, then its group was taken from this copy")
        self.revoke()
        self.assertIsNone(self.drained())
        self.assertEqual([t for t, _ in self.set_aside()], ["accepted, then its group was taken from this copy"])
        self.assertIn("may no longer hold its channel", self.set_aside()[0][1])
        self.assertNotIn("accepted, then its group was taken from this copy", self.texts())
        self.upload()
        with closing(sqlite3.connect(os.path.join(self.server, "log.db"))) as log:
            on_server = [json.loads(p).get("text") for (p,) in log.execute(
                "SELECT payload_json FROM events WHERE p_channel = 'c'")]
        self.assertIn("before, while it may hold it", on_server)         # (accepted and committed before: uploaded)
        self.assertNotIn("accepted, then its group was taken from this copy", on_server)


class Generations(Bed):
    """Another copy of the home's data, another history of it, or no copy any more: held, never proof of anything."""

    def test_another_generation_s_records_are_held_as_they_are_and_hold_up_nothing_of_this_one_s(self):
        self.no_server()
        self.unserve()
        self.generation = "the-copy-before:its-history"
        for n, text in enumerate(("old1", "old2")):
            self.assertTrue(self.records.after("g", "c", [sent(text, n)]))
        self.generation = None                                           # this copy, and this history of it
        self.serve()
        self.assertIsNone(self.drained())
        self.assertEqual((self.texts(), self.records.waiting(), self.records.held(), self.records.refused()),
                         ([], 2, 2, []))
        actions.chat_sending("g", "c", "hello", 1.0, "chat:1")           # an action is not held up by them,
        self.records.after("g", "c", [sent("new1", 3)])                  # nor a fact of this generation
        self.assertIsNone(self.drained())
        self.assertEqual((self.texts(), self.records.waiting(), self.records.held()), (["new1"], 2, 2))
        self.records._say_held()
        self.assertTrue(any("2 record(s)" in line and "are held in" in line and "not discarded" in line
                            for line in self.said), self.said)
        self.assertEqual(self.not_saved(), [])
        # that generation this one again: theirs, in their order -- and the history itself, being another, takes none
        self.generation = "the-copy-before:its-history"
        batch = self.records._read(*self.records._now())
        self.assertEqual([json.loads(e.raw)["payload"]["text"] for e in batch], ["old1", "old2"])
        self.assertIsNone(self.records._judge(batch[0])[0])
        self.assertIn("changed since it was checked", self.drained() or "")
        self.assertEqual((self.texts(), self.records.waiting(), self.records.refused()), (["new1"], 2, []))

    def test_the_home_s_data_no_copy_any_more_every_record_is_held_and_none_goes_to_its_own_log(self):
        from lighthouse.agents.context.store import connection
        self.no_server()
        self.unserve()
        for n in range(3):
            self.records.after("g", "c", [sent(f"m{n}", n)])
        self.running.stop()                                              # no copy service: the data are the home's,
        homes.mark_server(self.data)                                     # served by its own database service
        own = start_service(self.data)
        self.addCleanup(own.kill)
        connection.release()
        self.assertFalse(homes.copied(self.home))
        self.assertTrue(local_records.kept_in(self.home))                # what a service starting here looks for
        self.assertIsNone(process.history_generation(self.home))
        again = self.fresh()
        self.assertFalse(again.applies("c"))                             # nothing new is kept this way here
        self.serve()
        self.assertIsNone(self.drained(again))                           # a role is no proof: nothing committed
        self.assertEqual((again.waiting(), again.held(), again.refused()), (3, 3, []))
        with closing(sqlite3.connect(homes.log_db(self.home))) as log:
            try:
                there = log.execute("SELECT count(*) FROM events WHERE p_channel = 'c'").fetchone()[0]
            except sqlite3.OperationalError:
                there = 0
        self.assertEqual(there, 0)
        again._say_held()
        self.assertTrue(any("3 record(s)" in line and "are held in" in line for line in self.said), self.said)
        self.assertEqual(self.not_saved(), [])

    def test_this_copy_s_history_made_again_is_another_generation(self):
        from lighthouse.agents.context.store import connection, owner
        self.no_server()
        first = self.now()
        self.assertEqual(first, self.now())
        self.waiting("for the history before")
        self.unserve()
        connection.release()
        pair = owner.folder(self.home) / "current"
        os.replace(pair, str(pair) + ".before")                          # its history made again, from the copy
        again = self.now()
        self.assertNotEqual(again, first)
        self.assertEqual(again.split(":")[0], first.split(":")[0])       # the same copy, another history of it
        self.serve()
        self.assertIsNone(self.drained())
        self.assertEqual((self.texts(), self.records.held(), self.records.refused()), ([], 1, []))
        self.records.after("g", "c", [sent("for this history", 2)])
        self.assertIsNone(self.drained())
        self.assertEqual((self.texts(), self.records.held()), (["for this history"], 1))


class Receiver(Bed):
    """The history's own check of what an insert expects (the context service's `insert_expected`)."""

    def client(self):
        from lighthouse.agents.protocols import context_client
        client = context_client.connect(homes.context_socket(self.home), name="test")
        self.addCleanup(client.rpc.close)
        return client

    def expect(self, channel="c", **changed):
        return dict({"conversation": {"channel": channel}, "history": self.now(), "scope": "whole",
                     "listed": False, "group": "g"}, **changed)

    def insert(self, event, channel="c", **changed):
        return self.client().insert_expected("g", event, self.expect(channel, **changed),
                                             properties={"channel": channel})

    def refused(self, which, event, **changed):
        with self.assertRaises(rpc.Refused) as no:
            self.insert(event, **changed)
        self.assertEqual(no.exception.details.get("expectation"), which, no.exception)

    @contextmanager
    def after_the_sender_s_check(self, change):
        judge, done = self.records._judge, []

        def judged(e):
            got = judge(e)
            if got[0] is None and not done:
                done.append(change())
            return got
        with mock.patch.object(self.records, "_judge", side_effect=judged):
            yield

    def test_one_event_stored_with_its_conversation_s_first_record_and_once(self):
        self.no_server()
        event = sent("one", 1)
        got = self.insert(event)
        self.assertEqual(self.kinds(), ["group", "chat_sent"])
        self.assertIsInstance(got["rows"][0], int)
        again = self.insert(event)
        self.assertEqual((again["rows"], again["last"]), ([None], got["rows"][0]))
        self.assertEqual(self.kinds(), ["group", "chat_sent"])

    def test_what_no_longer_holds_is_refused_nothing_of_it_written_and_the_next_plain_insert_is_as_it_was(self):
        self.no_server()
        for which, changed in (("history", {"history": "another-copy:another-history"}),
                               ("scope", {"scope": "the-groups-of-before"}), ("group", {"group": "another-group"})):
            self.refused(which, sent("x", 1), **changed)
        self.assertEqual(self.kinds(), [])              # no event, and no first record of its conversation either
        self.assertFalse(self.ops.grouped_seen)
        with self.assertRaises(rpc.Refused) as untold:  # a history that cannot tell conversations apart: refused too
            with mock.patch.object(self.ops, "identifying", return_value=()):
                self.insert(sent("x", 1))
        self.assertEqual(untold.exception.details.get("expectation"), "conversation")
        client = self.client()
        with self.assertRaises(rpc.Invalid):            # the channel is the event's, the request's and the expected
            client.insert_expected("g", sent("x", 1), self.expect("c"), properties={"channel": "d"})
        with self.assertRaises(rpc.Invalid):
            client.insert_expected("g", dict(sent("x", 1), properties={"channel": "d"}), self.expect("c"),
                                   properties={"channel": "c"})
        self.assertEqual(self.kinds() + self.kinds("d"), [])
        got = client.insert("g", [sent("plain", 2)], properties={"channel": "c"})    # (the same lane: unchecked)
        self.assertEqual(len(got["rows"]), 1)
        self.assertEqual(self.kinds(), ["group", "chat_sent"])

    def test_a_history_service_that_cannot_check_it_is_given_nothing_and_the_record_is_held(self):
        from lighthouse.agents.protocols import context_client
        self.no_server()
        self.waiting("for a service that can check it")
        with mock.patch.object(context_client, "connect", side_effect=rpc.Mismatch("context 2.0 serves no client "
                                                                                   "of 2.1")):
            self.assertIn("does not answer", self.drained() or "")       # an older service: refused as it connects
        older = SimpleNamespace(rpc=SimpleNamespace(close=lambda: None), insert_expected=mock.Mock(
            side_effect=rpc.Invalid("no op 'insert_expected' in context")), insert=mock.Mock())
        with mock.patch.object(context_client, "connect", return_value=older):
            self.assertIn("cannot check it yet", self.drained() or "")   # one with no such op: not set aside for it
        older.insert.assert_not_called()                                 # and never given it unchecked instead
        self.assertEqual((self.records.waiting(), self.records.refused(), self.texts()), (1, [], []))
        self.assertIsNone(self.drained())
        self.assertEqual(self.texts(), ["for a service that can check it"])

    def test_context_2_0_existing_insert_is_served_and_guarded_insert_never_downgrades(self):
        from lighthouse.agents.context import service
        from lighthouse.agents.protocols import context_client

        self.no_server()
        sock = homes.context_socket(self.home)
        with rpc.connect(sock, interface="context", version="2.0") as old:
            self.assertIsInstance(context_client.Client(old).insert(
                "g", [sent("old client", 1)], properties={"channel": "c"})["rows"][0], int)
        self.waiting("guarded record")
        current = service.interface()
        legacy = rpc.Interface(dict(current.data, version="2.0",
                                    ops={k: v for k, v in current.data["ops"].items() if k != "insert_expected"}))
        self.unserve()
        old_ops = self.ops
        with mock.patch.object(old_ops, "insert", wraps=old_ops.insert) as ordinary:
            self.context = rpc.serve(sock, legacy, old_ops)
            with rpc.connect(sock, interface="context", version="2.0") as old:
                self.assertIsInstance(context_client.Client(old).insert(
                    "g", [sent("old server", 2)], properties={"channel": "c"})["rows"][0], int)
            self.assertIn("does not answer", self.drained() or "")
            self.assertEqual(ordinary.call_count, 1)
        self.assertEqual(self.texts(), ["old client", "old server"])
        self.assertEqual((self.records.waiting(), self.records.refused()), (1, []))
        self.unserve()
        self.serve()
        self.assertIsNone(self.drained())
        self.assertEqual(self.texts(), ["old client", "old server", "guarded record"])

    def test_a_group_record_since_refuses_it_and_one_stored_already_too(self):
        self.no_server()
        event = sent("before the move", 1)
        self.insert(event)
        self.client().insert("g", [{"type": "group", "id": "group:c:moved", "payload": {"group": "g2", "was": "g"}}],
                             properties={"channel": "c"})       # its conversation moved, as this history has it
        self.refused("group", sent("after the move", 2))
        self.refused("group", event)                             # stored already, sent again: refused, not "stored"
        got = self.insert(sent("in its group now", 3), group="g2")
        self.assertIsInstance(got["rows"][0], int)
        self.assertEqual(self.texts(), ["before the move", "in its group now"])

    def test_a_move_between_the_history_s_first_look_and_its_write_is_refused_in_that_transaction(self):
        self.no_server()
        self.insert(sent("before", 1))                  # (its type and its first record are there already)
        declared, moved = self.ops.events_of, []

        def then_moved(made, group, events, properties):
            if not moved:                               # after its first look, before its write lock: a move lands
                moved.append(1)
                self.ops.stored("g", {"channel": "c"}, [{"type": "group", "id": "group:c:moved",
                                                         "payload": {"group": "g2", "was": "g"}}])
            return declared(made, group, events, properties)
        with mock.patch.object(self.ops, "events_of", side_effect=then_moved):
            self.refused("group", sent("as it moved", 2))
        self.assertEqual(moved, [1])
        self.assertEqual(self.texts(), ["before"])               # rolled back: nothing of it written

    def test_a_discard_barrier_between_the_history_s_first_check_and_write_refuses_the_stale_record(self):
        self.no_server()
        before = sent("before", 1)
        self.insert(before)
        declared, sealed = self.ops.events_of, []
        receipt = "session_discarded:one"
        expectation = self.expect(discard=receipt)

        def then_sealed(made, group, events, properties):
            if not sealed:
                self.ops.expected("g", {"channel": "c"}, None, expectation)
                sealed.append(True)
            return declared(made, group, events, properties)

        with mock.patch.object(self.ops, "events_of", side_effect=then_sealed):
            self.refused("discard", sent("too late", 2))
        self.assertEqual(sealed, [True])
        self.assertEqual(self.texts(), ["before"])
        self.refused("discard", before)                   # duplicates must also pass the barrier
        self.refused("discard", discard())               # a discard without the receipt is refused
        with self.assertRaises(rpc.Invalid):
            self.insert(sent("with a receipt", 3), discard=receipt)
        self.assertEqual(self.kinds(), ["group", "chat_sent"])

    def test_a_move_after_the_sender_s_check_is_refused_by_the_history_held_then_set_aside(self):
        self.no_server()
        self.waiting("checked in g")

        def moved():
            self.ops.stored("g", {"channel": "c"}, [{"type": "group", "id": "group:c:moved",
                                                     "payload": {"group": "g2", "was": "g"}}])
        with self.after_the_sender_s_check(moved):
            self.assertIn("changed since it was checked", self.drained() or "")
        self.assertEqual((self.texts(), self.records.waiting(), self.records.refused()), ([], 1, []))
        self.state["c"] = (OWN, "g2")                            # as the runtime reads it once the move reaches it
        self.assertIsNone(self.drained())
        self.assertEqual(self.texts(), [])
        self.assertIn("is in the group g2 now", self.set_aside()[0][1])

    def test_a_revocation_after_the_sender_s_check_is_refused_by_the_history_then_set_aside(self):
        self.waiting("checked in its scope")
        before = self.expect()
        with self.after_the_sender_s_check(self.revoke):
            self.assertTrue(self.drained())
        self.assertEqual((self.texts(), self.records.waiting(), self.records.refused()), ([], 1, []))
        with self.assertRaises(rpc.Refused) as no:               # what was checked before it, asked of it now
            self.client().insert_expected("g", sent("x", 9), before, properties={"channel": "c"})
        self.assertEqual(no.exception.details.get("expectation"), "scope")
        self.assertIsNone(self.drained())                        # judged again by the sender: set aside
        self.assertIn("may no longer hold its channel", self.set_aside()[0][1])
        self.assertEqual(self.texts(), [])

    def test_the_data_no_copy_any_more_after_the_sender_s_check_nothing_is_written_and_it_is_held(self):
        self.no_server()
        self.waiting("checked on a copy")
        before = self.expect()

        def no_copy():
            self.running.stop()
            homes.mark_server(self.data)
            own = start_service(self.data)
            self.addCleanup(own.kill)
        with self.after_the_sender_s_check(no_copy):
            self.assertTrue(self.drained())
        self.assertEqual((self.records.waiting(), self.records.refused()), (1, []))
        with self.assertRaises(rpc.Refused) as no:
            self.client().insert_expected("g", sent("x", 9), before, properties={"channel": "c"})
        self.assertEqual(no.exception.details.get("expectation"), "owner")
        with closing(sqlite3.connect(homes.log_db(self.home))) as log:
            try:
                there = log.execute("SELECT count(*) FROM events WHERE p_channel = 'c'").fetchone()[0]
            except sqlite3.OperationalError:
                there = 0
        self.assertEqual(there, 0)
        self.assertIsNone(self.drained())                        # no copy: held, as every record is
        self.assertEqual((self.records.waiting(), self.records.held(), self.records.refused()), (1, 1, []))


class Links(Bed):
    """A send's link to the message it was stored as (`chat_stored`: {cid, row}) on the server, where the message got
    another row than here: this copy's history numbers its own rows, and the server numbers them as they come up."""

    def test_a_link_names_the_message_s_row_on_the_server_where_other_events_came_in_between(self):
        from lighthouse.agents.protocols import context_client
        from lighthouse.core.clients import log as log_client
        client = context_client.connect(homes.context_socket(self.home), name="test")
        self.addCleanup(client.rpc.close)
        expect = {"conversation": {"channel": "c"}, "history": self.now(), "scope": "whole", "listed": False,
                  "group": "g"}
        client.insert_expected("g", actions.new_event(actions.CHAT_SENDING, text="hello", cid="page:1"), expect,
                               properties={"channel": "c"})
        self.upload()
        here = client.insert("g", [{"type": "user_message", "id": "m1", "payload": {"text": "hello"},
                                    "text": "hello"}], properties={"channel": "c"})["rows"][0]
        server = log_client.Client(homes.log_socket(self.server))      # another instance's events, first there
        self.addCleanup(server.close)
        server.call("insert", db=os.path.join(self.server, "log.db"),
                    events=[{"type": "note", "properties": {"channel": "other"}, "payload": n} for n in range(3)],
                    add_types=True)
        self.upload()
        with closing(sqlite3.connect(os.path.join(self.server, "log.db"))) as log:
            message = log.execute("SELECT e.row_id FROM events e JOIN event_types t USING(event_type_id) "
                                  "WHERE t.name = 'user_message' AND e.p_channel = 'c'").fetchone()[0]
            links = [json.loads(p) for (p,) in log.execute(
                "SELECT e.payload_json FROM events e JOIN event_types t USING(event_type_id) "
                "WHERE t.name = 'chat_stored' AND e.p_channel = 'c'")]
        self.assertNotEqual(message, here)                          # (the server's row is another than this copy's)
        self.assertEqual(links, [{"cid": "page:1", "row": message}])
        local = [json.loads(p) for (p,) in self.read(
            "SELECT e.payload_json FROM events e JOIN event_types t USING(event_type_id) "
            "WHERE t.name = 'chat_stored' AND e.p_channel = ?", "c")]
        self.assertEqual(local, [{"cid": "page:1", "row": here}])   # (here: this copy's own row, as its readers read)

    def test_a_link_uploaded_names_the_server_s_row_where_known_else_the_upload_sequence(self):
        from lighthouse.agents.context.store import owner
        conn = sqlite3.connect(":memory:")
        self.addCleanup(conn.close)
        conn.execute("ATTACH ':memory:' AS log")
        conn.execute("CREATE TABLE log._owner_events (local INTEGER PRIMARY KEY, seq INTEGER, server INTEGER)")
        conn.executemany("INSERT INTO log._owner_events VALUES (?,?,?)", [(10, 4, None), (11, 5, 40), (12, None, 41)])

        def link(row, kind="chat_stored"):
            return owner.portable(conn, {"type": kind, "payload": {"cid": "page:1", "row": row}})["payload"]
        self.assertEqual(link(10), {"cid": "page:1", "row": 10, "row_sequence": 4})    # (ours, not acknowledged yet)
        self.assertEqual(link(11), {"cid": "page:1", "row": 40})                       # (ours, acknowledged)
        self.assertEqual(link(12), {"cid": "page:1", "row": 41})                       # (one from the server)
        self.assertEqual(link(3), {"cid": "page:1", "row": 3})                         # (the seed's: the server's)
        self.assertEqual(link(10, "user_message"), {"cid": "page:1", "row": 10})       # (no row named)


class Scoped(Bed):
    """A copy of some groups: the channel a caller found listed is listed in the history's own membership."""
    SCOPE = {"groups": ["g"]}

    def test_a_channel_found_listed_must_be_listed_there_and_a_new_one_is_taken(self):
        from lighthouse.agents.protocols import context_client
        self.no_server()
        scope = self.membership()["scope"]
        self.assertNotEqual(scope or "whole", "whole")
        client = context_client.connect(homes.context_socket(self.home), name="test")
        self.addCleanup(client.rpc.close)
        expect = {"conversation": {"channel": "new"}, "history": self.now(), "scope": scope, "listed": True,
                  "group": "g"}
        with self.assertRaises(rpc.Refused) as no:
            client.insert_expected("g", sent("x", 1), expect, properties={"channel": "new"})
        self.assertEqual(no.exception.details.get("expectation"), "listed")
        self.assertEqual(self.kinds("new"), [])
        self.state["new"] = (OWN, "g")                           # a session new here: not listed yet, taken
        self.assertTrue(self.records.after("g", "new", [sent("new here", 2)]))
        self.assertIsNone(self.drained())
        self.assertEqual(self.texts("new"), ["new here"])


    def test_a_channel_the_copy_lists_before_this_history_has_noted_it_is_taken(self):
        """The server's word that the copy lists a channel reaches this machine's copy of the log first and the
        history's own note of it at its next sync. A caller that read the copy then expects it listed; the history
        brings its note up to its copy before it answers, so a new session's first record is taken -- and where the
        copy does not list it either, it is refused as ever, with leave to read and ask again."""
        import sqlite3
        from lighthouse.agents.context.store import owner
        from lighthouse.agents.protocols import context_client
        self.no_server()
        scope = self.membership()["scope"]
        client = context_client.connect(homes.context_socket(self.home), name="test")
        self.addCleanup(client.rpc.close)
        expect = {"conversation": {"channel": "new"}, "history": self.now(), "scope": scope, "listed": True,
                  "group": "g"}
        with self.assertRaises(rpc.Refused) as no:                       # the copy does not list it: refused, retriable
            client.insert_expected("g", sent("x", 1), expect, properties={"channel": "new"})
        self.assertEqual((no.exception.details.get("expectation"), no.exception.details.get("before_expected_insert")),
                         ("listed", True))
        self.assertEqual(self.kinds("new"), [])
        for path in (homes.log_db(self.home), homes.context_db(self.home)):      # the copy lists it now (the server's
            with closing(sqlite3.connect(path)) as replica, replica:              #  grant, as replication applies it)
                held = json.loads(replica.execute("SELECT channels FROM _db_copy").fetchone()[0] or "[]")
                replica.execute("UPDATE _db_copy SET channels=?", (json.dumps(sorted({*held, "new"})),))
        with closing(owner.connect(self.home, check=False)) as db:               # ...and this history has not noted it
            self.assertNotIn("new", json.loads(db.execute("SELECT channels FROM log._db_copy").fetchone()[0] or "[]"))
        got = client.insert_expected("g", sent("first record", 2), expect, properties={"channel": "new"})
        self.assertIsInstance(got["rows"][0], int)
        self.assertEqual(self.texts("new"), ["first record"])
        with closing(owner.connect(self.home, check=False)) as db:
            self.assertIn("new", json.loads(db.execute("SELECT channels FROM log._db_copy").fetchone()[0]))
        unlisted = dict(expect, listed=False)                            # a caller still behind is told to read again
        with self.assertRaises(rpc.Refused) as no:
            client.insert_expected("g", sent("y", 3), unlisted, properties={"channel": "new"})
        self.assertEqual((no.exception.details.get("expectation"), no.exception.details.get("before_expected_insert")),
                         ("listed", True))
        self.assertEqual(self.texts("new"), ["first record"])

    def test_only_a_membership_in_passing_is_asked_again_and_any_other_fault_is_itself(self):
        import sqlite3
        from lighthouse.agents.context.store import owner_scope
        from lighthouse.agents.protocols import context_client
        self.no_server()
        scope = self.membership()["scope"]
        client = context_client.connect(homes.context_socket(self.home), name="test")
        self.addCleanup(client.rpc.close)
        expect = {"conversation": {"channel": "new"}, "history": self.now(), "scope": scope, "listed": True,
                  "group": "g"}
        real = owner_scope.check

        def check(home, **how):
            if how.get("refresh"):
                raise fault
            return real(home, **how)

        for fault, passing in ((owner_scope.MembershipChanging("local replicas are applying a membership change"), True),
                               (owner_scope.MembershipChanging("waiting for local replica membership"), True),
                               (sqlite3.OperationalError("disk I/O error"), False),
                               (sqlite3.DatabaseError("database disk image is malformed"), False)):
            with self.subTest(fault=str(fault)), mock.patch.object(owner_scope, "check", check):
                with self.assertRaises(rpc.Error) as no:
                    client.insert_expected("g", sent("x", 1), expect, properties={"channel": "new"})
                details = getattr(no.exception, "details", {}) or {}
                self.assertEqual(details.get("before_expected_insert") is True, passing, (no.exception, details))
                if not passing:                              # not called a membership in passing: its own words
                    self.assertIn(str(fault), f"{no.exception} {details}")
                    self.assertNotIn("brought up to its copy", str(no.exception))
                self.assertEqual(self.kinds("new"), [])

    def test_a_revocation_applied_after_the_history_caught_up_and_before_the_insert_stores_nothing(self):
        """The copy lists the channel, the history is brought up to it and the first check passes; then the grant is
        taken back (as the sync applies it) before the record is written: the check in the storing transaction
        refuses, finally -- no leave to ask again -- and nothing of it is stored."""
        import sqlite3
        from lighthouse.agents.context.store import owner
        from lighthouse.agents.protocols import context_client
        self.no_server()
        scope = self.membership()["scope"]
        client = context_client.connect(homes.context_socket(self.home), name="test")
        self.addCleanup(client.rpc.close)
        expect = {"conversation": {"channel": "new"}, "history": self.now(), "scope": scope, "listed": True,
                  "group": "g"}
        for path in (homes.log_db(self.home), homes.context_db(self.home)):      # the copy lists it
            with closing(sqlite3.connect(path)) as replica, replica:
                held = json.loads(replica.execute("SELECT channels FROM _db_copy").fetchone()[0] or "[]")
                replica.execute("UPDATE _db_copy SET channels=?", (json.dumps(sorted({*held, "new"})),))
        declare = self.ops.events_of
        caught_up, revoked = [], []

        def after_precheck(*args, **kwargs):                # (the history has passed its first check: caught up)
            with closing(owner.connect(self.home, check=False)) as db:
                listed = json.loads(db.execute("SELECT channels FROM log._db_copy").fetchone()[0] or "[]")
                caught_up.append("new" in listed)
                if not revoked:
                    with db:                                 # the grant taken back, as the sync writes it
                        db.execute("UPDATE log._db_copy SET channels=?", (json.dumps([c for c in listed if c != "new"]),))
                    revoked.append(True)
            return declare(*args, **kwargs)

        with mock.patch.object(self.ops, "events_of", side_effect=after_precheck):
            with self.assertRaises(rpc.Refused) as no:
                client.insert_expected("g", sent("after the revocation", 1), expect, properties={"channel": "new"})
        self.assertEqual(caught_up[0], True)                 # it had been brought up to the copy
        self.assertEqual(revoked, [True])
        self.assertEqual(no.exception.details.get("expectation"), "listed")
        self.assertIsNot(no.exception.details.get("before_expected_insert"), True)   # the final check: not "ask again"
        self.assertEqual(self.kinds("new"), [])              # nothing committed: neither the record nor a group record
        self.assertEqual(self.texts("new"), [])

    def test_a_scoped_unlisted_channel_is_rechecked_at_the_write(self):
        from lighthouse.agents.context.store import owner
        from lighthouse.agents.protocols import context_client

        self.no_server()
        scope = self.membership()["scope"]
        expect = {"conversation": {"channel": "new"}, "history": self.now(), "scope": scope, "listed": False,
                  "group": "g"}
        client = context_client.connect(homes.context_socket(self.home), name="test")
        self.addCleanup(client.rpc.close)
        declare = self.ops.events_of

        for statement, params, changed in (
                ("UPDATE log._db_copy SET channels=?", ('["new"]',), "listed"),
                ("UPDATE log._db_copy SET scope=?", ("groups:changed",), "scope"),
                ("UPDATE log._db_copy SET channels=NULL", (), "scope"),
                ("UPDATE log._db_copy SET scope=NULL", (), "scope"),
                ("DELETE FROM log._db_copy", (), "scope")):
            with self.subTest(statement=statement), closing(owner.connect(self.home, check=False)) as db:
                original = db.execute("SELECT * FROM log._db_copy").fetchone()
                self.assertIsNotNone(original)
                applied = []

                # The context worker writes the fixture on its own connection, like the real owner scope update.
                def after_precheck(*args, **kwargs):
                    with closing(owner.connect(self.home, check=False)) as db:
                        with db:
                            if not applied:
                                db.execute(statement, params)
                                applied.append(True)
                    return declare(*args, **kwargs)

                try:
                    with mock.patch.object(self.ops, "events_of", side_effect=after_precheck):
                        with self.assertRaises(rpc.Refused) as no:
                            client.insert_expected("g", sent("stale", 1), expect, properties={"channel": "new"})
                    self.assertEqual(no.exception.details.get("expectation"), changed)
                    self.assertEqual(applied, [True])
                    self.assertEqual(self.kinds("new"), [])
                finally:
                    with db:
                        db.execute("DELETE FROM log._db_copy")
                        db.execute("INSERT INTO log._db_copy VALUES (?, ?, ?, ?, ?, ?)", tuple(original))
        self.assertIsInstance(client.insert_expected("g", sent("current", 2), expect,
                                                     properties={"channel": "new"})["rows"][0], int)


class Sessions(Bed):
    """Through the registry: a session made here, whose records are its own (agents.py's `local_state`)."""

    def fresh(self):
        return local_records.LocalRecords(self.home, agents.local_state, members.runs_under,
                                          lambda: agents.own_instance, self.membership, self.now, self.said.append,
                                          discard_confirmed=agents.discard_confirmed)

    def made(self, group="g"):
        fake = SimpleNamespace(_changed=lambda *a: None, discard=lambda sid: None)
        made = registry.Sessions.create(fake, group, self.tmp, harness="codex")
        self.assertIsNone(self.drained())
        return made

    def sessions(self, made, runner, typed):
        return SimpleNamespace(_row=lambda s: made, _runner=lambda s: runner, _changed=lambda *a: None,
                               _send=lambda *a: typed.append(a[1]) or "listed")

    def test_a_session_made_and_messaged_with_the_server_gone_and_a_message_not_saved_is_not_typed(self):
        self.no_server()
        typed = []
        made = self.made()
        sid = made.id
        self.assertEqual(agents.local_state(sid), Owned(OWN, "g"))
        self.assertEqual(self.kinds(sid), ["group", "session_made"])
        runner = SimpleNamespace(lock=threading.Lock(), sent=[], unsent=[])
        sessions = self.sessions(made, runner, typed)
        self.assertEqual(registry.Sessions.send(sessions, sid, "hello"), "listed")
        self.assertEqual(typed, ["hello"])
        self.assertEqual(self.kinds(sid), ["group", "session_made", "chat_sending"])
        self.unserve()                                                   # this machine's history gone
        with mock.patch.object(local_records, "CONNECT_FOR", 0.2):
            with self.assertRaises(SessionError) as refused:
                registry.Sessions.send(sessions, sid, "not saved")
        self.assertIn("couldn't save the message", str(refused.exception))
        self.assertIn("Nothing was sent", str(refused.exception))
        self.assertEqual(typed, ["hello"])                               # never typed
        self.assertEqual([m.text for m in runner.sent], ["hello"])       # nor shown as sent
        self.assertEqual(self.records.waiting(), 0)                      # nor kept to be recorded later

    def discarding(self):
        from lighthouse.agents.execution.runtime import runner, session_sync

        made = self.made()
        session_sync.flush(made.id)
        return made, runner.Runner(SimpleNamespace(_row=agents.get), made.id)

    def discard_receipt(self):
        with closing(self.records._open()) as conn:
            row, = conn.execute("SELECT receipt FROM discard_intents").fetchall()
        return row[0]

    def test_confirmed_rejection_restores_the_intact_session_after_restart(self):
        made, runner = self.discarding()
        sid = made.id
        self.waiting("accepted before discard", channel=sid)
        original = agents.discard

        def rollback(conn, agent, receipt=None):
            original(conn, agent, receipt)
            raise sqlite3.OperationalError("injected failure before commit")

        with mock.patch.object(agents, "discard", side_effect=rollback):
            with self.assertRaisesRegex(SessionError, "The server did not discard the session"):
                runner.discard(self.records)
        self.assertIsNotNone(agents.get(sid))
        self.assertEqual(self.texts(sid), ["accepted before discard"])
        receipt = self.discard_receipt()
        self.assertFalse(agents.discard_confirmed(receipt, sid, "vm1", "g"))
        self.records = self.fresh()
        self.assertIsNone(self.drained())
        self.assertFalse(self.records.discard_pending(sid))
        self.records.before("g", sid, [sent("after restoration", 1)])
        self.assertEqual(self.texts(sid), ["accepted before discard", "after restoration"])
        self.assertNotIn(facts.SESSION_DISCARDED, self.kinds(sid))
        self.assertNotEqual(self.records.seal_discard("g", sid), receipt)

    def test_an_unconfirmed_intent_survives_restart_without_blocking_other_sessions(self):
        made, runner = self.discarding()
        other = self.made()
        receipt = self.records.seal_discard("g", made.id)
        self.records = self.fresh()
        self.assertIsNone(self.drained())
        self.assertTrue(self.records.discard_pending(made.id))
        with mock.patch.object(agent_log, "_local_records", self.records):
            with self.assertRaisesRegex(SessionError, "discard still waits"):
                runner.send("/resume", 100, 24, False)
            with self.assertRaisesRegex(SessionError, "discard still waits"):
                runner.open_terminal(100, 24)
        with self.assertRaisesRegex(agent_log.NotSaved, "discard still waits"):
            self.records.before("g", made.id, [sent("while fenced", 1)])
        self.assertFalse(self.records.after("g", made.id, [sent("late fact", 1)]))
        self.waiting("other actor first", channel=other.id)
        self.records.before("g", other.id, [sent("other actor second", 1)])
        self.assertEqual(self.texts(other.id), ["other actor first", "other actor second"])
        self.assertEqual(self.records.seal_discard("g", made.id), receipt)
        runner.discard(self.records)
        self.assertTrue(_wait(lambda: agents.discard_confirmed(receipt, made.id, "vm1", "g"), 30))
        self.assertIsNone(self.drained())
        self.assertEqual(self.history(made.id)[-1], (facts.SESSION_DISCARDED, receipt))

    def test_a_late_barrier_reply_leaves_the_same_discard_available_to_retry(self):
        from lighthouse.agents.protocols import context_client

        made, runner = self.discarding()
        insert, elapsed = context_client.Client.insert_expected, [0.0]

        def late_reply(client, group, event, expect, **options):
            rows = insert(client, group, event, expect, **options)
            if event is None and expect.get("discard"):
                elapsed[0] += local_records.BEFORE_WAIT
            return rows

        clock = SimpleNamespace(monotonic=lambda: time.monotonic() + elapsed[0], time=time.time)
        with mock.patch.object(local_records, "time", clock), \
                mock.patch.object(context_client.Client, "insert_expected", late_reply), \
                mock.patch.object(agents, "discard", wraps=agents.discard) as delete:
            with self.assertRaisesRegex(SessionError, "This attempt did not send a discard request.*Choose Discard again"):
                runner.discard(self.records)
            delete.assert_not_called()
        receipt = self.discard_receipt()
        self.assertIsNotNone(agents.get(made.id))
        self.records = self.fresh()
        self.assertTrue(self.records.discard_pending(made.id))
        self.assertFalse(self.records.after("g", made.id, [sent("fenced", 1)]))
        runner.discard(self.records)
        self.assertTrue(_wait(lambda: agents.discard_confirmed(receipt, made.id, "vm1", "g"), 30))
        self.assertIsNone(self.drained())
        self.assertIsNone(self.drained())
        self.assertEqual(self.records.waiting(), 0)
        self.assertEqual([(kind, eid) for kind, eid in self.history(made.id) if kind == facts.SESSION_DISCARDED],
                         [(facts.SESSION_DISCARDED, receipt)])

    def test_a_delete_committed_before_its_reply_is_reconciled_after_restart(self):
        from lighthouse.agents import db

        made, runner = self.discarding()
        other = self.made()
        transaction = db.transaction
        @contextmanager
        def lost_answer(*tables):
            with transaction(*tables) as conn:
                yield conn
            raise sqlite3.OperationalError("injected lost commit reply")

        with mock.patch.object(db, "transaction", lost_answer):
            with self.assertRaisesRegex(SessionError, "could not confirm the discard"):
                runner.discard(self.records)
        receipt = self.discard_receipt()
        self.assertTrue(_wait(lambda: agents.discard_confirmed(receipt, made.id, "vm1", "g"), 30))
        self.assertIsNone(agents.get(made.id))
        self.records = self.fresh()
        self.waiting("before completion", channel=other.id)
        generation = self.records._now()

        def interrupt(*args):
            raise sqlite3.OperationalError("injected interruption before enqueue commit")

        with mock.patch.object(self.records, "_append_rows", side_effect=interrupt):
            self.assertRaisesRegex(sqlite3.OperationalError, "before enqueue commit",
                                   self.records._recover_discards, *generation, time.monotonic() + 30)
        self.assertEqual(self.discard_receipt(), receipt)
        self.assertEqual(len(self.records._read(*generation)), 1)
        with ThreadPoolExecutor(max_workers=2) as pool:
            end = time.monotonic() + 30
            jobs = [pool.submit(self.fresh()._recover_discards, *generation, end) for _ in range(2)]
            for job in jobs:
                job.result(30)
        self.records = self.fresh()
        self.waiting("after completion", channel=other.id)
        rows = self.records._read(*generation)
        self.assertEqual([row.channel for row in rows], [other.id, made.id, other.id])
        self.assertEqual(json.loads(rows[1].raw)["id"], receipt)
        self.assertIsNone(self.drained())
        self.assertIsNone(self.drained())
        self.assertEqual(self.kinds(made.id), ["group", "session_made", facts.SESSION_DISCARDED])
        self.assertEqual(self.history(made.id)[-1], (facts.SESSION_DISCARDED, receipt))

    def test_a_committed_discard_is_not_published_if_a_move_reaches_history_before_replay(self):
        from lighthouse.agents.context.store import owner

        made, runner = self.discarding()
        self.upload()
        runner.discard(self.records)
        move = f"group:{made.id}:moved"
        with mock.patch.dict(os.environ, {"LIGHTHOUSE_LOG_SOCKET": homes.log_socket(self.home)}):
            members.insert("g2", [{"type": "group", "id": move, "properties": {"channel": made.id},
                                   "payload": {"group": "g2", "was": "g", "name": "", "was_name": ""}}])

        def moved():
            owner.synchronize(self.home)
            return ("group", move) in self.history(made.id)

        self.assertTrue(_wait(moved, 30))
        self.assertIn("changed since it was checked", self.drained() or "")
        self.assertNotIn(facts.SESSION_DISCARDED, self.kinds(made.id))
        self.assertEqual(self.records.waiting(), 1)

    def test_a_committed_discard_is_not_published_after_its_group_is_revoked(self):
        made, runner = self.discarding()
        runner.discard(self.records)
        receipt = self.discard_receipt()
        self.assertTrue(_wait(lambda: agents.discard_confirmed(receipt, made.id, "vm1", "g"), 30))
        self.revoke()
        self.assertTrue(_wait(lambda: not agents.discard_confirmed(receipt, made.id, "vm1", "g"), 30))
        self.records = self.fresh()
        self.assertIsNone(self.drained())
        self.assertNotIn(facts.SESSION_DISCARDED, self.kinds(made.id))
        self.assertEqual(self.records.waiting(), 1)
        self.assertTrue(self.records.discard_pending(made.id))

    def test_a_message_not_taken_leaves_what_was_there_and_what_another_send_did_meanwhile(self):
        from lighthouse.agents.execution.runtime.sessions import SENT_KEPT
        made = SimpleNamespace(group="g", id="c")
        before = [SimpleNamespace(text=f"old {n}") for n in range(SENT_KEPT)]
        said_unsent = [SimpleNamespace(text="one not sent before")]
        runner = SimpleNamespace(lock=threading.Lock(), sent=list(before), unsent=list(said_unsent))
        typed, meanwhile = [], SimpleNamespace(text="another send's, meanwhile")
        sessions = self.sessions(made, runner, typed)

        def not_saved(uncertain):
            def sending(*a, **k):
                runner.sent.append(meanwhile)                            # (another send, as this one waits)
                raise agent_log.NotSaved("this machine's history (test)", uncertain=uncertain)
            return sending

        with mock.patch.object(actions, "chat_sending", side_effect=not_saved(False)), \
                mock.patch.object(actions, "chat_not_sent") as asked_not_sent:
            with self.assertRaises(SessionError) as refused:
                registry.Sessions.send(sessions, "c", "hello")
            self.assertIn("couldn't save the message", str(refused.exception))
            asked_not_sent.assert_not_called()                           # (known: nothing of it is stored)
        self.assertEqual(runner.sent, before + [meanwhile])              # none dropped, the other send's kept
        self.assertEqual(runner.unsent, said_unsent)                     # what was said not sent, still said
        self.assertEqual(typed, [])
        runner.sent.remove(meanwhile)
        with mock.patch.object(actions, "chat_sending", side_effect=not_saved(True)), \
                mock.patch.object(actions, "chat_not_sent") as asked_not_sent:
            with self.assertRaises(SessionError) as unknown:
                registry.Sessions.send(sessions, "c", "hello")
            self.assertIn("could not confirm", str(unknown.exception))   # an unknown outcome, said as one,
            self.assertIn("Nothing was sent", str(unknown.exception))
            self.assertNotIn("couldn't save", str(unknown.exception))
            self.assertNotIn("recorded", str(unknown.exception))         # and nothing promised of its record
            asked_not_sent.assert_called_once()
        self.assertEqual(runner.unsent, said_unsent)
        runner.sent.remove(meanwhile)
        with mock.patch.object(actions, "chat_sending"):                 # taken: the oldest let go, the unsent had
            self.assertEqual(registry.Sessions.send(sessions, "c", "hello"), "listed")
        self.assertEqual(len(runner.sent), SENT_KEPT)
        self.assertEqual(runner.sent[-1].text, "hello")
        self.assertEqual(runner.unsent, [])

    def test_an_unknown_outcome_whose_not_sent_record_fails_too_says_only_that_nothing_was_sent(self):
        self.no_server()
        made = self.made()
        typed, runner = [], SimpleNamespace(lock=threading.Lock(), sent=[], unsent=[])
        sessions = self.sessions(made, runner, typed)
        opening, full = self.records._open, []

        def opens():
            if full:
                raise OSError(28, "No space left on device")
            return opening()

        def late(*a, **k):
            full.append(1)                                               # (and its journal takes nothing after)
            raise not_taken(SENT)
        with mock.patch.object(self.records, "_commit", side_effect=late), \
                mock.patch.object(self.records, "_open", side_effect=opens):
            with self.assertRaises(SessionError) as unknown:
                registry.Sessions.send(sessions, made.id, "hello")
        words = str(unknown.exception)
        self.assertIn("could not confirm", words)
        self.assertIn("Nothing was sent", words)
        self.assertNotIn("recorded", words)
        self.assertEqual((typed, runner.sent), ([], []))
        self.assertTrue(any(line.startswith("NOT SAVED: chat_sending") for line in self.said), self.said)

    def test_a_send_that_waits_is_judged_again_as_it_is_written_no_history_write_and_nothing_typed(self):
        self.no_server()
        made = self.made()
        sid, lock = made.id, self.records.committing
        changes = {"its session another's": ("owner", Owned(OTHER)),
                   "its group another": ("owner", Owned(OWN, "g2")),
                   "its channel outside what the copy may hold": ("_scope", ("the-groups-now", 0))}
        for change, (what, now) in changes.items():
            with self.subTest(change):
                typed, runner = [], SimpleNamespace(lock=threading.Lock(), sent=[], unsent=[])
                sessions, reached, said = self.sessions(made, runner, typed), threading.Event(), []

                class Waited:                                    # the commit lock, telling when a send waits for it
                    def acquire(self, timeout=-1):
                        reached.set()
                        return lock.acquire(timeout=timeout)

                    def release(self):
                        lock.release()

                def sending():
                    try:
                        said.append(registry.Sessions.send(sessions, sid, "hello"))
                    except SessionError as exc:
                        said.append(str(exc))
                lock.acquire()                                   # what waits before it is being committed
                try:
                    with mock.patch.object(self.records, "committing", Waited()):
                        thread = threading.Thread(target=sending)
                        thread.start()
                        self.assertTrue(reached.wait(30))        # accepted, checked, and waiting now
                        with mock.patch.object(self.records, what, return_value=now):
                            lock.release()
                            thread.join(60)
                finally:
                    if lock.locked():
                        lock.release()
                self.assertIn("it may no longer be kept on this machine", said[0])
                self.assertIn("Nothing was sent", said[0])
                self.assertEqual((typed, runner.sent), ([], []))
                self.assertNotIn("chat_sending", self.kinds(sid))
                self.assertEqual(self.records.waiting(), 0)

    def test_a_send_waits_past_the_dial_budget_after_a_pre_write_membership_refusal(self):
        from lighthouse.agents.context.store import connection, owner_scope
        from lighthouse.agents.protocols import context_client

        self.no_server()
        made = self.made()
        typed, runner = [], SimpleNamespace(lock=threading.Lock(), sent=[], unsent=[])
        sessions = self.sessions(made, runner, typed)
        real_connect = context_client.connect
        attempts, opened, elapsed = [], [], [0.0]
        opening = connection.connection

        def dial(*args, **kwargs):
            self.assertTrue(all(not c.rpc.connected for c in opened))
            client = real_connect(*args, **kwargs)
            opened.append(client)
            return client

        def open_history(group):
            if len(opened) <= 2:
                raise owner_scope.MembershipChanging("the replicas have different membership")
            return opening(group)

        insert = context_client.Client.insert_expected

        def inserting(client, group, event, *args, **kwargs):
            self.assertEqual(typed, [])
            attempts.append(event["id"])
            return insert(client, group, event, *args, **kwargs)

        def pause(seconds):
            elapsed[0] += seconds * 10
            return False

        clock = SimpleNamespace(monotonic=lambda: time.monotonic() + elapsed[0], time=time.time)
        with mock.patch.object(local_records, "time", clock), \
                mock.patch.object(self.records.stopping, "wait", side_effect=pause), \
                mock.patch.object(context_client, "connect", side_effect=dial), \
                mock.patch.object(connection, "connection", side_effect=open_history), \
                mock.patch.object(context_client.Client, "insert_expected", inserting):
            self.assertEqual(registry.Sessions.send(sessions, made.id, "hello"), "listed")
        self.assertGreater(elapsed[0], local_records.CONNECT_FOR)
        self.assertEqual(len(attempts), 3)
        self.assertEqual(len(set(attempts)), 1)
        self.assertEqual(typed, ["hello"])
        self.assertEqual([eid for kind, eid in self.history(made.id) if kind == "chat_sending"], attempts[:1])

    def test_a_send_refused_before_write_rechecks_scope_before_the_retry(self):
        from lighthouse.agents.context.store import connection, owner_scope

        self.no_server()
        made = self.made()
        typed, runner = [], SimpleNamespace(lock=threading.Lock(), sent=[], unsent=[])
        sessions = self.sessions(made, runner, typed)
        scope = self.records._scope
        changed = threading.Event()

        def change_scope(group):
            changed.set()
            raise owner_scope.MembershipChanging("the replicas have different membership")

        def current_scope(channel):
            return ("new-scope", 0) if changed.is_set() else scope(channel)

        with mock.patch.object(connection, "connection", side_effect=change_scope) as opened, \
                mock.patch.object(self.records, "_scope", side_effect=current_scope):
            with self.assertRaisesRegex(SessionError, "it may no longer be kept.*Nothing was sent"):
                registry.Sessions.send(sessions, made.id, "hello")
        opened.assert_called_once()
        self.assertEqual((typed, runner.sent), ([], []))
        self.assertNotIn("chat_sending", self.kinds(made.id))

    def test_a_send_whose_acknowledgement_is_lost_is_not_retried(self):
        from lighthouse.agents.protocols import context_client

        self.no_server()
        made = self.made()
        typed, runner = [], SimpleNamespace(lock=threading.Lock(), sent=[], unsent=[])
        sessions = self.sessions(made, runner, typed)
        insert, attempts = context_client.Client.insert_expected, []

        def lost_ack(client, group, event, *args, **kwargs):
            attempts.append(event["id"])
            insert(client, group, event, *args, **kwargs)
            raise rpc.Lost("lost answer after commit", {"before_expected_insert": True})

        with mock.patch.object(context_client.Client, "insert_expected", lost_ack):
            with self.assertRaisesRegex(SessionError, "could not confirm.*Nothing was sent"):
                registry.Sessions.send(sessions, made.id, "hello")
        self.assertEqual((typed, runner.sent), ([], []))
        self.assertEqual([eid for kind, eid in self.history(made.id) if kind == "chat_sending"], attempts)
        self.assertEqual(len(attempts), 1)

    def test_a_late_send_acknowledgement_reports_the_saved_record_without_typing(self):
        from lighthouse.agents.protocols import context_client

        self.no_server()
        made = self.made()
        typed, runner = [], SimpleNamespace(lock=threading.Lock(), sent=[], unsent=[])
        sessions = self.sessions(made, runner, typed)
        insert, attempts, elapsed = context_client.Client.insert_expected, [], [0.0]

        def late_ack(client, group, event, *args, **kwargs):
            attempts.append(event["id"])
            rows = insert(client, group, event, *args, **kwargs)
            elapsed[0] += local_records.BEFORE_WAIT
            return rows

        clock = SimpleNamespace(monotonic=lambda: time.monotonic() + elapsed[0], time=time.time)
        with mock.patch.object(local_records, "time", clock), \
                mock.patch.object(context_client.Client, "insert_expected", late_ack):
            with self.assertRaisesRegex(SessionError, "record is saved on this machine.*Nothing was sent"):
                registry.Sessions.send(sessions, made.id, "hello", cid="chat:late")
        self.assertEqual((typed, runner.sent), ([], []))
        self.assertEqual(len(attempts), 1)
        self.assertEqual([eid for kind, eid in self.history(made.id) if kind == "chat_sending"], attempts)
        self.assertIsNone(self.drained())
        self.assertIn("chat:late", [p.get("cid") for p in self.payloads(made.id) if p.get("failed")])

    def test_a_drain_removes_an_acknowledged_row_and_keeps_an_unacknowledged_one(self):
        from lighthouse.agents.protocols import context_client

        self.no_server()
        for lost in (False, True):
            with self.subTest(lost_acknowledgement=lost):
                made = self.made()
                typed, runner = [], SimpleNamespace(lock=threading.Lock(), sent=[], unsent=[])
                sessions = self.sessions(made, runner, typed)
                older = sent("older fact", 1)
                self.assertTrue(self.records.after("g", made.id, [older]))
                insert, attempts, elapsed = context_client.Client.insert_expected, [], [0.0]

                def slow_ack(client, group, event, *args, **kwargs):
                    attempts.append(event["id"])
                    rows = insert(client, group, event, *args, **kwargs)
                    elapsed[0] += local_records.BEFORE_WAIT
                    if lost:
                        raise rpc.TimedOut("no answer")
                    return rows

                clock = SimpleNamespace(monotonic=lambda: time.monotonic() + elapsed[0], time=time.time)
                with mock.patch.object(local_records, "time", clock), \
                        mock.patch.object(context_client.Client, "insert_expected", slow_ack):
                    with self.assertRaisesRegex(SessionError, "couldn't save.*Nothing was sent"):
                        registry.Sessions.send(sessions, made.id, "younger action")
                self.assertEqual(attempts, [older["id"]])
                self.assertEqual(self.records.waiting(), int(lost))
                self.assertEqual((typed, runner.sent), ([], []))
                self.assertIsNone(self.drained())
                self.assertEqual(self.records.waiting(), 0)
                self.assertEqual(self.history(made.id)[-1], ("chat_sent", older["id"]))
                self.assertEqual(self.texts(made.id), ["older fact"])

    def test_expiry_or_cancellation_during_the_last_check_does_not_send_a_request(self):
        from lighthouse.agents.protocols import context_client

        self.no_server()
        made = self.made()
        typed, runner = [], SimpleNamespace(lock=threading.Lock(), sent=[], unsent=[])
        sessions = self.sessions(made, runner, typed)
        judge, elapsed = self.records._judge, [0.0]

        clock = SimpleNamespace(monotonic=lambda: time.monotonic() + elapsed[0], time=time.time)
        for stop in (False, True):
            with self.subTest(cancelled=stop):
                def checked(e):
                    got = judge(e)
                    if stop:
                        self.records.stopping.set()
                    else:
                        elapsed[0] += local_records.BEFORE_WAIT
                    return got

                with mock.patch.object(local_records, "time", clock), \
                        mock.patch.object(self.records, "_judge", side_effect=checked), \
                        mock.patch.object(context_client.Client, "insert_expected") as insert:
                    with self.assertRaisesRegex(SessionError, "wait to save.*ended before writing.*Nothing was sent"):
                        registry.Sessions.send(sessions, made.id, "hello")
                insert.assert_not_called()
                self.assertEqual((typed, runner.sent), ([], []))

    def test_a_session_moved_to_another_group_for_real_is_set_aside_by_what_the_runtime_reads(self):
        made = self.made()
        sid = made.id
        self.waiting("accepted in g", channel=sid)
        self.assertEqual(agents.local_state(sid), Owned(OWN, "g"))
        # the record a move writes (organization/groups.py's `move`), through the same `members.insert`, on the server
        with mock.patch.dict(os.environ, {"LIGHTHOUSE_LOG_SOCKET": homes.log_socket(self.home)}):
            members.insert("g2", [{"type": "group", "id": f"group:{sid}:moved", "properties": {"channel": sid},
                                   "payload": {"group": "g2", "was": "g", "name": "", "was_name": ""}}])
        self.assertTrue(_wait(lambda: agents.local_state(sid) == Owned(OWN, "g2"), 30))
        self.assertEqual(agents.get(sid).group, "g2")
        self.assertIsNone(self.drained())
        self.assertEqual(self.texts(sid), [])
        self.assertIn("is in the group g2 now, and it was accepted in g", self.set_aside()[0][1])

    def test_a_session_whose_record_s_answer_was_not_had_is_not_started_and_said_unknown(self):
        self.no_server()
        members.start_record("g", {"type": "group", "id": "group:other:first", "properties": {"channel": "other"},
                                   "payload": {"group": "self:other", "under": "g", "name": ""}})
        discarded = []
        fake = SimpleNamespace(_changed=lambda *a: None, discard=discarded.append)
        with mock.patch.object(self.records, "_commit", side_effect=not_taken(SENT)), \
                mock.patch.object(self.records, "owner", return_value=Owned(OWN, "self:other")):
            with self.assertRaises(SessionError) as unknown:
                registry.Sessions.create(fake, "self:other", self.tmp, harness="codex")
        self.assertIn("could not confirm its record was saved", str(unknown.exception))
        self.assertIn("Nothing was started", str(unknown.exception))
        self.assertEqual(len(discarded), 1)

    def test_whose_a_session_is_another_machine_s_another_instance_s_none_or_not_read(self):
        from lighthouse.agents.execution.runtime import session_sync
        file = session_sync.path(self.home)
        remote = self.there("agents/agents.db")
        remote.executemany(
            "INSERT INTO sessions (session_id, group_name, instance, machine, harness, cwd, permission_mode,"
            "created_at, status) VALUES (?, 'g', ?, ?, 'codex', '/', 'auto', '2026-01-01', 'stopped')",
            [("far", "vm1", "gpu"), ("theirs", "vm2", None)],
        )
        self.assertTrue(_wait(lambda: agents.instance_of("theirs") == "vm2"))
        session_sync.add(file, {"session_id": "ours", "group_name": "g", "instance": "vm1", "status": "stopped"})
        session_sync.add(file, {"session_id": "foreign-pending", "group_name": "g", "instance": "vm2",
                                "status": "stopped"})
        self.assertEqual([agents.local_state(s).state for s in ("far", "theirs", "ours")], [OTHER, OTHER, OWN])
        self.assertIsNone(agents.get("foreign-pending"))
        self.assertEqual([agents.local_own(s) for s in ("far", "theirs", "nobody", "ours")],
                         [False, False, False, True])
        with agents.db.reading() as conn:
            whole = {"instance", "machine"} <= agents.db.columns(conn, agents.TABLE)
        self.assertEqual(agents.local_state("nobody").state, NONE if whole else UNKNOWN)   # read: no row of it

        @contextmanager
        def no_table(**kw):
            yield None
        with mock.patch.object(agents.db, "reading", no_table):          # not read: nothing is taken from it
            self.assertEqual(agents.local_state("nobody").state, UNKNOWN)
        with mock.patch.object(agents.db, "reading", side_effect=sqlite3.OperationalError("database is locked")):
            self.assertEqual(agents.local_state("nobody").state, UNKNOWN)
        with mock.patch.object(agents, "own_instance", None):
            self.assertEqual(agents.local_state("ours").state, OTHER)

    def test_an_actor_on_its_own_is_kept_here_only_once_its_membership_is_here_and_is_given_no_group_by_default(self):
        from lighthouse.agents.execution.runtime import session_sync
        self.no_server()
        session_sync.add(session_sync.path(self.home), {"session_id": "solo", "group_name": "self:solo",
                                                        "instance": "vm1", "machine": None, "status": "stopped"})
        self.assertEqual(agents.local_state("solo"), Owned(UNSETTLED, "self:solo"))   # its membership is not here yet
        self.assertIsNone(agent_log.local_records("solo"))
        with mock.patch.object(facts, "_ensure_writer"), mock.patch.object(facts, "_waiting") as its_old_path:
            facts._put("self:solo", "solo", facts.SESSION_STATE, status="stopped")
            its_old_path.put.assert_called_once()                        # (the path it had, not this machine's journal)
            self.assertEqual(self.records.waiting(), 0)
        self.assertEqual(self.kinds("solo"), [])                         # no `group` record made up for it here
        members.start_record("g", {"type": "group", "id": "group:solo:first", "properties": {"channel": "solo"},
                                   "payload": {"group": "self:solo", "under": "g", "name": ""}})
        self.assertEqual(agents.local_state("solo"), Owned(OWN, "self:solo"))       # recorded here: its own now
        actions.chat_sent("self:solo", "solo", "hello", 1.0, "chat:1")
        self.assertIsNone(self.drained())
        self.assertEqual(self.kinds("solo"), ["group", "chat_sent"])
        self.assertEqual([p["group"] for p in self.payloads("solo") if "group" in p], ["self:solo"])


class Said(unittest.TestCase):
    """What the caller is told of a record whose answer was not had: unknown, never refused."""

    def test_a_note_or_a_dismissal_refused_or_of_unknown_outcome(self):
        from lighthouse.agents.service.handlers.agents import AgentsCalls
        calls = object.__new__(AgentsCalls)
        calls.parts = SimpleNamespace(runtime=SimpleNamespace(row=lambda agent: SimpleNamespace(group="g",
                                                                                               harness="codex")))
        for uncertain, words in ((True, "may or may not have been kept"), (False, "was not kept")):
            no = agent_log.NotSaved("this machine's history (test)", uncertain=uncertain)
            local = SimpleNamespace(before=mock.Mock(side_effect=no), after=mock.Mock())
            with mock.patch.object(agent_log, "local_records", return_value=local):
                with self.assertRaises(Refused) as noted:
                    calls._note("c", "a note", "An app", "app", {"kind": "said", "fields": {}}, "cid-1", None)
                self.assertIn("the note " + words, str(noted.exception))
                with self.assertRaises(Refused) as dismissed:
                    calls.dismiss_notice("c", "g", {"source": "stop", "at": 1.0})
                self.assertIn("the dismissal " + words, str(dismissed.exception))
            local.after.assert_not_called()


    def test_a_cancelled_question_whose_dismissal_cannot_be_saved_reports_both_outcomes(self):
        from lighthouse.agents.service.handlers import agents as handlers

        calls = object.__new__(handlers.AgentsCalls)
        cancel = mock.Mock()
        calls.parts = SimpleNamespace(
            runtime=SimpleNamespace(row=lambda agent: SimpleNamespace(group="g", harness="codex")),
            knowledge=SimpleNamespace(asking_of=lambda *a, **kw: {"call": "ask-1"}),
            follower=None, execution=SimpleNamespace(cancel_question=cancel),
        )
        ask = SimpleNamespace(kind=handlers.QUESTION, names="ask-1", goes_on=False, at=1.0)
        local = SimpleNamespace(before=mock.Mock(), after=mock.Mock(return_value=False))
        with mock.patch.object(handlers.Asked, "of", return_value=ask), \
                mock.patch.object(agent_log, "local_records", return_value=local):
            with self.assertRaisesRegex(Refused, "question was cancelled.*could not confirm"):
                calls.dismiss_notice("c", "g", {"call": "ask-1"})
        cancel.assert_called_once()
        local.after.assert_called_once()
        local.before.assert_not_called()


if __name__ == "__main__":
    unittest.main()
