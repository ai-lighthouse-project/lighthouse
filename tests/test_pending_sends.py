"""A message the runtime takes and has not given its harness yet (DESIGN.md, "Step 41"): recorded as sent once its
harness has it, never before; carried across the agent service's restart -- kept at `detach` (runner.py's `_keep`,
pending.py), taken at `reattach` (`_carry`) and given once; said not sent where it never is (`_not_given`; an agent
service that ended without letting go, `_lost_since`); and the sender told what it waits for (actors.py's `sent_to`).

    PendingFileTest   pending.py: 0600 in a 0700 folder, written whole; taken once -- two takes racing, one has it
    RecordedTest      a first message typed later: chat_sent and delivered once it is typed, not before; one never
                      typed (its terminal ended first): chat_not_sent, said in Chat (`unsent`), never sent or delivered;
                      the user's next message leaves it unsaid; the sender told it waits
    CarryTest         a first message waiting for its tools and one held behind it, kept at `detach`: the runner that let
                      go types neither after; the one that takes them back types each once, in order, records each sent
                      once; taken back twice: once; one whose send it has already: not again; the words in no log
    LostTest          no file: each send taken since its process started that was never said given, sent, failed or
                      stored is said not sent, never typed
    HeadlessTest      a message waiting for a headless agent's turn: kept, taken back into its queue, given at once
                      where its agent is idle
    ViewTest          Chat's view says the messages not sent

Every test runs on a home of its own, never the user's."""

import json
import os
import stat
import sys
import threading
import time
import unittest
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import _suite_home  # noqa: E402,F401 - the suite's home, never the user's, before anything reads one
import chat_backend  # noqa: E402
from lighthouse.agents.execution.harnesses.base import Box  # noqa: E402
from lighthouse.agents.execution.runtime import actions, pending, runner, sessions  # noqa: E402
from lighthouse.agents.knowledge.agents import agent_records  # noqa: E402
from lighthouse.agents.model.agent import Agent, Listed, Running, SentMessage  # noqa: E402
from lighthouse.agents.model.ports import Contributions, ToolServer  # noqa: E402
from lighthouse.agents.service import actors  # noqa: E402
from test_platform_sessions import FakeContributions, SessionsBase  # noqa: E402

AT = "http://127.0.0.1:9/mcp/0123456789abcdef"
SENDER = {"from": "agent", "id": "a2", "name": "Helper"}


class Recording(SessionsBase):
    """A home's sessions in terminals (the fake ag's), what the runtime records of its sends kept (`calls`: each
    action's name and arguments -- the records themselves are kept only by a platform that serves a page)."""

    def setUp(self):
        super().setUp()
        self.chat(None)                                  # a message opens its terminal
        self.calls = []
        for name in ("chat_sending", "chat_sent", "delivered", "chat_not_sent"):
            p = mock.patch.object(actions, name, side_effect=lambda *a, _n=name, **k: self.calls.append((_n, a)))
            p.start()
            self.addCleanup(p.stop)

    def kinds(self):
        return [name for name, _ in self.calls]

    def of(self, kind):
        return [a for name, a in self.calls if name == kind]

    def typed(self):
        return "".join(x.get("typed", "") for x in self.logged()) if os.path.exists(self.log) else ""

    def tools(self):
        given = FakeContributions(Contributions(tools=[ToolServer("fake-tools", AT)]))
        self.s.contributions = given
        return given

    def started(self, text, sender=None):
        """A new session sent `text` (from `sender`), its terminal opened with it, typed once its tools are listed:
        its box drawn, its tools not."""
        sid = self.s.create("g", self.work, harness="claude").id
        self.s.send(sid, text, sender=sender)
        self.until(lambda: self.term(sid) is not None and self.term(sid).box() == Box.EMPTY)
        return sid


class PendingFileTest(SessionsBase):
    def test_written_0600_in_a_0700_folder_whole(self):
        pending.write("s1", {"messages": [{"text": "hi", "cid": "c1"}], "unsent": [], "at": 1.0})
        self.assertEqual(stat.S_IMODE(os.stat(pending.folder()).st_mode), 0o700)
        self.assertEqual(stat.S_IMODE(os.stat(pending.path("s1")).st_mode), 0o600)
        self.assertEqual(os.listdir(pending.folder()), ["s1.json"], "no file of its writing left")
        self.assertEqual(pending.take("s1")["messages"], [{"text": "hi", "cid": "c1"}])

    def test_taken_once(self):
        pending.write("s1", {"messages": [], "unsent": [], "at": 1.0})
        self.assertIsNotNone(pending.take("s1"))
        self.assertIsNone(pending.take("s1"))
        self.assertEqual(os.listdir(pending.folder()), [])

    def test_two_takes_racing_one_has_it(self):
        for _ in range(20):
            pending.write("s1", {"messages": [], "unsent": [], "at": 1.0})
            got, go = [], threading.Barrier(6)

            def take():
                go.wait()
                got.append(pending.take("s1"))
            threads = [threading.Thread(target=take) for _ in range(6)]
            for t in threads:
                t.start()
            for t in threads:
                t.join()
            self.assertEqual(sum(1 for g in got if g is not None), 1)

    def test_one_that_cannot_be_read_is_none_and_gone(self):
        os.makedirs(pending.folder(), exist_ok=True)
        with open(pending.path("s1"), "w") as fh:
            fh.write("{not json")
        self.assertIsNone(pending.take("s1"))
        self.assertEqual(os.listdir(pending.folder()), [])


@unittest.skipUnless(sessions.TERMINALS, "a terminal needs a Unix pseudo-terminal")
class RecordedTest(Recording):
    def test_a_first_message_typed_later_is_recorded_sent_once_typed(self):
        given = self.tools()
        sid = self.started("PELICAN-one", sender=SENDER)
        self.ready(sid)
        time.sleep(0.3)
        self.assertEqual(self.kinds(), ["chat_sending"], "taken: being sent, not sent yet")
        self.assertEqual(self.s.runners[sid].later[0].text, "PELICAN-one")      # taken, not given (`holding`)
        typed_then = []
        real = actions.chat_sent.side_effect
        actions.chat_sent.side_effect = lambda *a, **k: (typed_then.append(self.typed()), real(*a, **k))
        given.list_tools(AT)
        self.until(lambda: self.of("delivered"))
        self.assertIn("PELICAN-one", typed_then[0], "typed before it was recorded sent")
        (sent,), (delivered,) = self.of("chat_sent"), self.of("delivered")
        cid = self.of("chat_sending")[0][4]
        self.assertEqual((sent[2], sent[4]), ("PELICAN-one", cid))
        self.assertEqual((delivered[2], delivered[3], delivered[5]), ("PELICAN-one", SENDER, cid))
        self.assertEqual((self.s.runners[sid].later, self.of("chat_not_sent")), ([], []))

    def test_one_typed_at_once_is_recorded_sent(self):
        sid = self.started("opening")                    # no tools: on its command line, given as it is launched
        self.until(lambda: self.of("chat_sent"))
        self.ready(sid)
        self.s.send(sid, "PELICAN-now")
        self.until(lambda: len(self.of("chat_sent")) == 2)
        self.assertIn("PELICAN-now", self.typed())
        self.assertEqual([a[2] for a in self.of("chat_sent")], ["opening", "PELICAN-now"])

    def test_one_never_typed_is_said_not_sent_never_recorded_sent(self):
        self.tools()                                     # never listed: its first message waits
        sid = self.started("PELICAN-lost", sender=SENDER)
        self.s.stop(sid)                                 # its terminal ends first
        self.until(lambda: self.of("chat_not_sent"))
        self.assertEqual((self.of("chat_sent"), self.of("delivered")), ([], []))
        cid = self.of("chat_sending")[0][4]
        self.assertEqual(self.of("chat_not_sent")[0][2], cid)
        unsent = self.session(sid)["unsent"]
        self.assertEqual([(u["text"], u["why"], u["cid"], u.get("sender")) for u in unsent],
                         [("PELICAN-lost", "not sent: its terminal ended", cid, SENDER)])
        self.assertNotIn("PELICAN-lost", [m["text"] for m in self.session(sid)["sent"]])
        with open(sessions.log_path(sid)) as fh:
            log = fh.read()
        self.assertIn("1 waiting message not sent: its terminal ended", log)
        self.assertNotIn("PELICAN-lost", log, "its words in no log")
        self.s.send(sid, "from a watch", sender=SENDER)  # another's: still said
        self.assertEqual(len(self.session(sid)["unsent"]), 1)
        self.s.send(sid, "the user's next")             # the user's own: had
        self.assertEqual(self.session(sid)["unsent"], [])

    def test_the_sender_is_told_it_waits_until_it_is_typed(self):
        given = self.tools()
        sid = self.s.create("g", self.work, harness="claude").id
        got = self.s.send(sid, "PELICAN-wait", sender=SENDER)
        self.assertEqual(actors.sent_to(got)["waits"], actors.WAITS_TERMINAL)
        given.list_tools(AT)
        self.until(lambda: self.of("chat_sent"))
        listed = next(x for x in self.s.list() if x.agent.id == sid)
        self.assertNotIn("waits", actors.sent_to(listed))


@unittest.skipUnless(sessions.TERMINALS, "a terminal needs a Unix pseudo-terminal")
class CarryTest(Recording):
    def taken_back(self, sid):
        """A runner of a new agent service's (as `reattach` makes one) on the terminal the one before let go of."""
        old = self.s.runners[sid]
        new = runner.Runner(self.s, sid)
        new.terminal = old.terminal
        new._wire(new.terminal, new.row())
        self.s.runners[sid] = new
        return new

    def test_kept_at_detach_and_typed_once_in_order_by_the_one_that_takes_them_back(self):
        given = self.tools()
        sid = self.started("PELICAN-first", sender=SENDER)
        self.s.send(sid, "PELICAN-second")              # held behind it
        old, t = self.s.runners[sid], self.term(sid)
        old.detach()
        self.assertEqual((t.first, t.held), (None, []), "taken from its terminal: none of its threads types them")
        with open(pending.path(sid)) as fh:
            kept = json.load(fh)
        self.assertEqual([(e["text"], e["first"], e["sender"]) for e in kept["messages"]],
                         [("PELICAN-first", True, SENDER), ("PELICAN-second", False, None)])
        given.list_tools(AT)
        self.ready(sid)
        time.sleep(1.0)
        self.assertEqual((self.typed(), self.of("chat_sent")), ("", []), "the runner that let go typed nothing")
        new = self.taken_back(sid)
        new._carry(t.since)
        self.until(lambda: "PELICAN-second" in self.typed())
        time.sleep(0.5)
        self.assertEqual(self.typed(), "\x1b[200~PELICAN-first\x1b[201~\r\x1b[200~PELICAN-second\x1b[201~\r")
        self.assertEqual([a[2] for a in self.of("chat_sent")], ["PELICAN-first", "PELICAN-second"])
        self.assertEqual([a[2] for a in self.of("delivered")], ["PELICAN-first"])
        self.assertEqual([m.text for m in new.sent], ["PELICAN-first", "PELICAN-second"], "Chat's bubbles kept")
        new._carry(t.since)                              # taken back again: none kept now
        time.sleep(0.5)
        self.assertEqual(self.typed().count("PELICAN-first"), 1)
        self.assertFalse(os.path.exists(pending.path(sid)))
        with open(sessions.log_path(sid)) as fh:
            log = fh.read()
        self.assertIn("2 messages it has yet to give kept for the agent service that takes it back", log)
        self.assertNotIn("PELICAN", log, "their words in no log")

    def test_one_whose_send_it_has_already_is_not_given_again(self):
        sid = self.started("opening")
        self.ready(sid)
        old = self.s.runners[sid]
        gate = runner.kept_gate(old.terminal)            # (its run's tools, as its `detach` keeps them)
        old.detach()
        new = self.taken_back(sid)
        new.later.append(SentMessage(cid="c1", text="PELICAN-dup", at=1.0))
        pending.write(sid, {"messages": [{"text": "PELICAN-dup", "cid": "c1", "at": 1.0, "first": False},
                                         {"text": "PELICAN-new", "cid": "c2", "at": 2.0, "first": False}],
                            "unsent": [], "at": 3.0, "gate": gate})
        new._carry(new.terminal.since)
        self.until(lambda: "PELICAN-new" in self.typed())
        time.sleep(0.4)
        self.assertNotIn("PELICAN-dup", self.typed())

    def test_its_process_gone_meanwhile_said_not_sent(self):
        sid = self.started("opening")
        old = self.s.runners[sid]
        old.detach()
        new = runner.Runner(self.s, sid)                 # its process ended while no agent service held it
        pending.write(sid, {"messages": [{"text": "PELICAN-late", "cid": "c9", "at": 1.0, "first": False}],
                            "unsent": [], "at": 2.0})
        new._carry(None)
        self.assertEqual([(u.text, u.why) for u in new.unsent],
                         [("PELICAN-late", "not sent: its process ended before it was typed")])
        self.assertEqual([a[2] for a in self.of("chat_not_sent")], ["c9"])


class LostTest(Recording):
    def test_no_file_says_what_it_took_since_its_process_started_and_never_gave_not_sent(self):
        sid = self.s.create("g", self.work, harness="claude").id
        facts = [("chat_sending", {"cid": "c0", "text": "long before", "at": 10.0}),
                 ("chat_sending", {"cid": "c1", "text": "PELICAN-lost", "at": 100.0, "sender": SENDER}),
                 ("chat_sending", {"cid": "c2", "text": "typed", "at": 101.0}), ("chat_sent", {"cid": "c2"}),
                 ("chat_sending", {"cid": "c3", "text": "stored", "at": 102.0}), ("chat_stored", {"cid": "c3"}),
                 ("chat_sending", {"cid": "c4", "text": "refused", "at": 103.0}),
                 ("chat_sending", {"cid": "c4", "failed": True})]
        r = runner.Runner(self.s, sid)
        with mock.patch.object(runner.store, "group_db", return_value=SimpleNamespace(close=lambda: None)), \
                mock.patch.object(agent_records, "facts_of", return_value=facts):
            r._carry(100.5 + runner.LOST_BEFORE - 60.0)
        self.assertEqual([(u.text, u.why, u.sender) for u in r.unsent], [("PELICAN-lost", runner.LOST, SENDER)])
        self.assertEqual([a[2] for a in self.of("chat_not_sent")], ["c1"])
        self.assertEqual(self.of("chat_sent"), [])


class HeadlessTest(Recording):
    def agent(self, busy):
        return SimpleNamespace(queue=["PELICAN-queued"], busy=busy, driver=None, running=lambda: True,
                               log=None, given=[])

    def test_waiting_for_its_turn_kept_and_taken_back_into_its_queue(self):
        sid = self.s.create("g", self.work, harness="claude").id
        old = runner.Runner(self.s, sid)
        old.agent = self.agent(True)
        old.later.append(SentMessage(cid="c1", text="PELICAN-queued", at=1.0))
        old._keep()
        self.assertEqual(old.agent.queue, [], "none of its threads gives it after")
        new = runner.Runner(self.s, sid)
        new.agent = self.agent(True)
        new.agent.queue = []
        with mock.patch.object(runner.Runner, "_next") as given:
            new._carry(None)
            self.assertEqual(new.agent.queue, ["PELICAN-queued"])
            given.assert_not_called()                     # its turn runs: given at its end, as before
        self.assertEqual([m.cid for m in new.later], ["c1"])

    def test_given_at_once_where_its_agent_is_idle(self):
        sid = self.s.create("g", self.work, harness="claude").id
        pending.write(sid, {"messages": [{"text": "PELICAN-queued", "cid": "c1", "at": 1.0, "first": False,
                                          "queued": True}], "unsent": [], "at": 2.0})
        new = runner.Runner(self.s, sid)
        new.agent = self.agent(False)
        new.agent.queue = []
        with mock.patch.object(runner.Runner, "_next") as given:
            new._carry(None)
        given.assert_called_once()


class ViewTest(unittest.TestCase):
    def test_chat_s_view_says_the_messages_not_sent(self):
        unsent = [{"cid": "c1", "text": "PELICAN-lost", "at": 100.0, "why": "not sent: its terminal ended"}]
        got = chat_backend.view(None, "c", {"sent": [], "queued": [], "ended": 0, "unsent": unsent}, 101.0)
        self.assertEqual(got["unsent"], unsent)


class AnswerTest(unittest.TestCase):
    def listed(self, **now):
        return Listed(Agent(id="s1", group="g", harness="claude", cwd="/", permission_mode="auto", created_at=""),
                      Running(**now))

    def test_what_a_message_taken_and_not_given_waits_for(self):
        got = actors.sent_to(self.listed(terminal=True, holding=1))
        self.assertEqual((got["terminal"], got["waits"]), (True, actors.WAITS_TERMINAL))
        self.assertEqual(actors.sent_to(self.listed(terminal=False, holding=2))["waits"], actors.WAITS_TURN)
        self.assertNotIn("waits", actors.sent_to(self.listed(terminal=True)))


if __name__ == "__main__":
    unittest.main()
