"""Two Lighthouse instances of one server, on this machine (DESIGN.md, step 43; tests/two_instances.py's Bed): the
stub in every harness's place, each instance's own supervisor, services and platform, the server's log and database
service, db-watch and router. In order, on one bed: an agent of each held by its own instance, launched in the group it
was started in (each harness the bed runs: the first agent of a fresh server too); a message from one instance's page
reaching the other's agent; a setting changed on one in the other's file; the router restarted, the other's agent never
listed down meanwhile; one instance stopped, its agent listed not running and a message to it refused plainly; back,
up again; then (step 45) removed: its agents closed or discarded from the other, nothing else of them. Every folder the
test's own, never the user's home."""

import json
import os
import shutil
import sys
import tempfile
import time
import unittest

TESTS = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(TESTS)
sys.path.insert(0, ROOT)
sys.path.insert(0, TESTS)

import _suite_home  # noqa: E402,F401 - the suite's home, never the user's, before anything reads one

from two_instances import Bed  # noqa: E402


def until(test, wait=20.0, every=0.25):
    end = time.monotonic() + wait
    while time.monotonic() < end:
        got = test()
        if got:
            return got
        time.sleep(every)
    return test()


class TwoInstancesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="gx-2i-")
        cls.bed = Bed(cls.tmp).make()
        try:
            cls.bed.start("a")
            cls.bed.start("b")
        except Exception:
            cls.bed.close()
            shutil.rmtree(cls.tmp, ignore_errors=True)
            raise
        cls.made = {}

    @classmethod
    def tearDownClass(cls):
        cls.bed.close()
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def agent(self, name, group, harness="claude"):
        st, got = self.bed.post(name, "/api/sessions", {"gatherer": group, "cwd": os.path.join(self.bed.homes[name], "work"),
                                                       "harness": harness})
        self.assertEqual(st, 200, got)
        return got["session_id"]

    def send(self, name, channel, text):
        return self.bed.call(name, "agents.send", {"channel": channel, "text": text})

    def test_1_each_agent_held_by_its_own_launched_in_its_own_group(self):
        """Each instance's agent held by it alone; launched in the group it was started in -- for each harness the
        bed runs, the first agent of the fresh server among them (it was launched in `default`: I6's part 1)."""
        bed, made = self.bed, self.made
        for name, group, harness in (("a", "g1", "claude"), ("b", "g1", "codex"), ("b", "g2", "claude"),
                                     ("a", "g2", "codex")):
            channel = self.agent(name, group, harness)
            made[(name, group)] = channel
            self.assertNotIn("error", self.send(name, channel, f"hello {group}"))
        for (name, group), channel in made.items():
            launched = until(lambda: next((s for s in bed.stub(name) if "group" in s and "argv" in s   # (its launch:
                                           and (s.get("channel") == channel or channel in " ".join(s["argv"]))),   # its
                                          None))                                       # session's id on its command)
            self.assertIsNotNone(launched, f"{name}'s {group} agent: no launch in its stub.log")
            self.assertEqual(launched["group"], group, launched)
        instances = dict(bed.db("agents").execute("SELECT id, name FROM instances").fetchall())
        owner = {sid: instances.get(inst) for sid, inst in bed.db("agents").execute("SELECT session_id, instance FROM sessions")}
        for (name, _group), channel in made.items():
            self.assertEqual(owner[channel], name)

    def test_2_a_message_from_one_instances_page_reaches_the_others_agent(self):
        channel = self.made[("b", "g1")]
        self.assertNotIn("error", self.send("a", channel, "from a's page"))
        got = until(lambda: any(s.get("message") == "from a's page" or "from a's page" in str(s.get("typed", ""))
                                for s in self.bed.stub("b")), 30)
        self.assertTrue(got, self.bed.stub("b")[-5:])

    def as_agent(self, name, agent, call, args):
        """AgentAPI's `call` of `name`'s agent service, made as its agent `agent` (as the lighthouse app's actors_* tools
        pass an agent's `lighthouse agents` on): its answer, or {"error", "message"}. Never an application's link."""
        from lighthouse.agents.protocols import agent_api
        from lighthouse.core import home as homes
        from lighthouse.utils import rpc
        link = rpc.Client(homes.agents_socket(self.bed.homes[name]), interface=agent_api.INTERFACE,
                          version=agent_api.VERSION, caller="platform", timeout=60.0, reconnect=False, name="test-agent")
        try:
            return link.call(call, {**args, "actor": agent})
        except rpc.Error as exc:
            return {"error": exc.kind, "message": str(exc)}
        finally:
            link.close()

    def delivered(self, channel):
        """Who each message delivered to `channel` is from: the `delivered` records' senders, in order."""
        rows = self.bed.db("log").execute(
            "SELECT e.payload_json FROM events e JOIN event_types t USING (event_type_id) WHERE t.name = 'delivered' "
            "AND e.p_channel = ? ORDER BY e.row_id", (channel,)).fetchall()
        return [json.loads(r[0]).get("sender") or {} for r in rows]

    def test_2b_an_agents_message_to_the_others_agent_is_typed_there_as_its_both_ways(self):
        """(2026-12-15) `lighthouse agents send` across instances, both ways: a's agent to b's and b's to a's -- each
        typed by the instance that runs the receiver (through the router), kept there as the sender's message (its
        `delivered` record names the sending agent), never as the user's."""
        a1, b1 = self.made[("a", "g1")], self.made[("b", "g1")]
        for name, me, to, text in (("a", a1, b1, "from a's agent"), ("b", b1, a1, "from b's agent")):
            got = self.as_agent(name, me, "actors_send", {"ref": to, "text": text, "with_actors": []})
            self.assertNotIn("error", got, got)
            self.assertTrue(got["sent"], got)
            other = "b" if name == "a" else "a"
            typed = until(lambda: any(text in str(s.get("message", "")) + str(s.get("typed", ""))
                                      for s in self.bed.stub(other)), 30)
            self.assertTrue(typed, self.bed.stub(other)[-5:])
            self.assertFalse(any(text in str(s.get("message", "")) + str(s.get("typed", "")) for s in self.bed.stub(name)))
            senders = until(lambda: [x for x in self.delivered(to) if x.get("text") == text], 20)
            self.assertEqual([(x.get("from"), x.get("id")) for x in senders], [("actor", me)])

    def test_2c_the_coordinator_agent_over_both_instances_agents_and_its_alias(self):
        """(2026-12-15) A folder holding an agent of each instance, its coordinator agent run by a: b's agent reaches it
        with `coordinator`, the message typed on a as from b's agent; the coordinator agent reaches b's agent by its
        id, typed on b as from it."""
        bed, a1, b1 = self.bed, self.made[("a", "g1")], self.made[("b", "g1")]
        made = bed.call("a", "tree.make", {"name": "Both instances"})
        folder = (made.get("value") or made).get("made")
        self.assertTrue(str(folder).startswith("folder:"), made)
        self.assertNotIn("error", bed.call("a", "tree.move", {"to": folder, "items": [a1, b1], "group": "g1"}))
        started = bed.call("a", "agents.coordinator", {"over": folder})
        crew = (started.get("value") or started).get("session_id")
        self.assertTrue(crew, started)
        over = until(lambda: crew in str(self.as_agent("b", b1, "actors_coordinators", {})), 30)
        self.assertTrue(over, self.as_agent("b", b1, "actors_coordinators", {}))
        for name, me, ref, to, text in (("b", b1, "coordinator", crew, "b's agent asks the coordinator"),
                                        ("a", crew, b1, b1, "the coordinator answers b's agent")):
            got = self.as_agent(name, me, "actors_send", {"ref": ref, "text": text, "with_actors": []})
            self.assertNotIn("error", got, got)
            self.assertEqual((got["sent"], got["to"]["id"]), (True, to), got)
            other = "b" if name == "a" else "a"
            self.assertTrue(until(lambda: any(text in str(s.get("message", "")) + str(s.get("typed", ""))
                                              for s in bed.stub(other)), 30), bed.stub(other)[-5:])
            senders = until(lambda: [x for x in self.delivered(to) if x.get("text") == text], 20)
            self.assertEqual([x.get("id") for x in senders], [me])
            self.assertEqual(senders[0].get("from"), "coordinator" if me == crew else "actor")

    def test_3_a_setting_changed_on_one_is_the_others(self):
        self.assertNotIn("error", self.bed.call("a", "config.model", {"model": "claude-code/haiku"}))
        path = os.path.join(self.bed.homes["b"], "config.toml")
        self.assertTrue(until(lambda: 'model = "claude-code/haiku"' in open(path, encoding="utf-8").read(), 20))

    def test_4_the_router_restarted_the_others_agent_never_listed_down(self):
        channel = self.made[("b", "g1")]
        self.assertTrue(until(lambda: (self.bed.listed("a", channel) or {}).get("instance", {}).get("up") is True))
        code, out = self.bed.cli("a", "restart", "--router")
        self.assertEqual(code, 0, out)
        end, downs = time.monotonic() + 15, []
        while time.monotonic() < end:
            got = self.bed.listed("a", channel) or {}
            if (got.get("instance") or {}).get("up") is False:
                downs.append(got)
            time.sleep(0.3)
        self.assertEqual(downs, [])

    def test_5_one_stopped_its_agent_not_running_and_refused_plainly_then_back(self):
        channel = self.made[("b", "g1")]
        code, out = self.bed.stop("b")
        self.assertEqual(code, 0, out)
        got = until(lambda: (self.bed.listed("a", channel) or {}).get("instance", {}).get("up") is False, 20)
        self.assertTrue(got)
        listed = self.bed.listed("a", channel)
        self.assertEqual((listed["status"], listed["running"]), ("idle", False))
        refused = self.send("a", channel, "while b is stopped")
        self.assertIn("error", refused)
        self.assertRegex(refused.get("message", ""), r"\bb\b.*(not running|stopped|not connected)")
        told = self.as_agent("a", self.made[("a", "g1")], "actors_send", {"ref": channel, "text": "while b is stopped",
                                                                         "with_actors": []})
        self.assertEqual(told.get("error"), "refused", told)             # (2026-12-15) an agent's too: plainly, never sent
        self.assertRegex(told["message"], rf"agent {channel[:8]} runs on the Lighthouse instance b, which did not "
                                          r"confirm this message \(.*(not running|stopped|not connected)")
        self.bed.start("b")
        self.assertTrue(until(lambda: (self.bed.listed("a", channel) or {}).get("instance", {}).get("up") is True, 30))


    def test_6_one_removed_its_agents_only_closed_or_discarded_from_the_other(self):
        """(step 45) While b is merely down, closing or discarding its agents from a is refused as before; once b is
        removed (its row gone from the server's instances, as `lighthouse server remove` drops it before stopping it), a
        closes and discards them -- and nothing else of them: a message, a resume or an answer is refused plainly."""
        from lighthouse.cli import server as server_cli
        bed, channel = self.bed, self.made[("b", "g1")]
        fresh = self.agent("b", "g1")                               # (never started: one to discard)
        b = dict((n, i) for i, n in bed.db("agents").execute("SELECT id, name FROM instances").fetchall())["b"]
        self.assertEqual(bed.stop("b")[0], 0)
        self.assertTrue(until(lambda: (bed.listed("a", channel) or {}).get("instance", {}).get("up") is False, 20))
        for call, args in (("agents.close", {"channel": channel}), ("agents.discard", {"channel": fresh})):
            got = bed.call("a", call, args)
            self.assertIn("error", got, (call, "b merely down: refused as before"))
            self.assertNotRegex(got.get("message", ""), "removed")
        bed.start("b")
        self.assertTrue(until(lambda: (bed.listed("a", channel) or {}).get("instance", {}).get("up") is True, 30))
        self.assertEqual((server_cli.Instances(bed.server).drop(b) or {}).get("id"), b)   # (remove's order: row, stop)
        self.assertEqual(bed.stop("b")[0], 0)
        for call, args in (("agents.send", {"channel": channel, "text": "to a removed instance's agent"}),
                           ("agents.reopen", {"channel": channel}),
                           ("agents.answer", {"channel": channel, "call": "q1", "choice": {"pick": "yes"}})):
            got = bed.call("a", call, args)
            self.assertIn("error", got, call)
            self.assertRegex(got.get("message", ""), r"removed from this server.*only be closed or discarded", call)
        self.assertNotIn("error", bed.call("a", "agents.close", {"channel": channel}))
        ended = bed.db("agents").execute("SELECT ended FROM sessions WHERE session_id = ?", (channel,)).fetchone()
        self.assertTrue(ended and ended[0] > 0, ended)
        # one whose instance stopped with it in a terminal: its row left "terminal", no turn counted (the user's VM
        # agent, 2026-12-10) -- closed all the same
        other = self.made[("b", "g2")]
        from lighthouse.core import home as homes
        from lighthouse.core.db import client as dbc
        w = dbc.connect(homes.agents_db(bed.server), home=bed.server, isolation_level=None)
        try:
            w.execute("UPDATE sessions SET status = 'terminal', turns = 0, kept = 0, ended = 0 WHERE session_id = ?",
                      (other,))
        finally:
            w.close()
        self.assertNotIn("error", bed.call("a", "agents.close", {"channel": other}))
        ended = bed.db("agents").execute("SELECT ended FROM sessions WHERE session_id = ?", (other,)).fetchone()
        self.assertTrue(ended and ended[0] > 0, ended)
        # and listed closed on a, its instance read down there: its row stopped, not left "terminal" (read as one a
        # process has), and not made idle as a down instance's open agents are -- both in one read, so it holds once
        # the router's word is in, not before it
        self.assertTrue(until(lambda: ((bed.listed("a", other) or {}).get("instance") or {}).get("up") is False, 20),
                        bed.listed("a", other))
        self.assertTrue(until(lambda: (lambda got: got.get("status") == "closed" and (got.get("instance") or {}).get("up")
                                       is False)(bed.listed("a", other) or {}), 20), bed.listed("a", other))
        self.assertNotIn("error", bed.call("a", "agents.discard", {"channel": fresh}))
        self.assertIsNone(bed.db("agents").execute("SELECT 1 FROM sessions WHERE session_id = ?", (fresh,)).fetchone())

if __name__ == "__main__":
    unittest.main()
