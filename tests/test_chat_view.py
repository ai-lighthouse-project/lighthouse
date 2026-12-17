"""Chat's view (Chat's backend's: frontend/packages/turns/src, through tests/chat_backend.py) where no recorded run
reaches: a turn opening that a key typed into the terminal stopped before the harness recorded anything of it -- a
codex session's first message, stopped before the call that makes its thread -- as the terminal's message box shows it
after; a session whose process ended (its `ended`), before a turn, as it worked, or after it was over; whether a
hang-up's message is kept as the harness's record says (agent_records.py's `on_esc`: the home's, which the view reads); Esc
before any of the answer with a message queued (tests/esc_runs); and a long message, which Claude Code keeps in the
tags of what was pasted. (Whether a hang-up took its message back, `took`, and a stop key's box, `stopOn`: the
backend's own tests, src/esc.test.ts.)"""
import copy
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import _suite_home  # noqa: E402,F401 - the suite's home, never the user's, before anything reads one
import chat_backend  # noqa: E402
import chat_replay  # noqa: E402
from lighthouse.agents.knowledge.agents import agent_records

SENT = {"cid": "p1", "text": "Hello", "at": 100.0}
#: A long message as Claude Code keeps and sends it: in the tags of what was pasted.
PASTED = '<pasted_content id="ab12">\n{0}\n</pasted_content id="ab12">'


def setUpModule():
    unittest.enterModuleContext(chat_replay.own_home())     # what Chat's view keeps of a replay: in the replays' home


def session(stopped_at=None, box=None, sent=(SENT,)):
    return {"sent": list(sent), "queued": [], "ended": 0, "stopped_at": stopped_at, "box": box}


class StoppedOpeningTest(unittest.TestCase):
    def test_a_stop_key_and_an_empty_box_stop_the_turn_it_opens(self):
        got = chat_backend.view(None, "c", session(100.4, "empty"), 101.0)
        self.assertEqual((got["current"]["state"], got["current"]["turn"]), ("stopped", "opening"))
        self.assertEqual((got["opening"]["text"], got["opening"]["stopped"]["kind"]), ("Hello", "interrupted"))
        self.assertIsNone(got["taken_back"])

    def test_a_stop_key_and_the_message_back_in_its_box_take_it_back(self):
        got = chat_backend.view(None, "c", session(100.4, "holds"), 101.0)
        self.assertIsNone(got["opening"])
        self.assertEqual(got["current"]["state"], "idle")
        self.assertEqual((got["taken_back"]["text"], got["taken_back"]["cid"], got["taken_back"]["since"]),
                         ("Hello", "p1", 100.0))

    def test_no_stop_key_after_it_or_a_box_not_known_leave_it_opening(self):
        for s in (session(), session(99.0, "empty"), session(100.4, None), session(100.4, "away")):
            with self.subTest(s):
                got = chat_backend.view(None, "c", s, 101.0)
                self.assertEqual((got["current"]["state"], got["opening"].get("stopped")), ("opening", None))


class EndedSessionTest(unittest.TestCase):
    """A session's `ended` stays once its process has ended, as it is run again (a terminal opened again): only the
    turn that was at work as it ended, and has had nothing since, is closed."""

    def views(self, ended_after):
        """The run's last turn at each moment it was at work, and at its end, made with the session ended
        `ended_after` seconds after that turn began -- None: at that moment, its terminal not run again (nothing has
        had it since): [(state without the end, state with it)]."""
        run = chat_replay.load("claude-tool-call")
        out, end = [], None
        for m in chat_replay.moments(run):                  # each moment's gatherer: valid until the next
            base = (m.session or {}).get("session") or session(sent=())
            plain = chat_backend.view(m.conn, run["channel"], base, m.at)
            turns = plain["turns"]
            if len(turns) < 2:
                continue
            ended = dict(base, ended=m.at, terminal=False) if ended_after is None else \
                dict(base, ended=turns[-1]["began"] + ended_after)
            got = chat_backend.view(m.conn, run["channel"], ended, m.at)["current"]
            end = (plain["current"]["state"], got["state"], (got["stopped"] or {}).get("kind"))
            if end[0] == "working":
                out.append(end)
        out.append(end)
        self.assertIn("working", [p for p, _, _ in out])
        self.assertEqual(out[-1][0], "done")
        return out

    def test_an_end_before_the_turn_began_leaves_it_as_it_is(self):
        for plain, state, kind in self.views(-5.0):
            self.assertEqual((state, kind), (plain, None))

    def test_an_end_as_the_turn_worked_closes_it(self):
        for plain, state, kind in self.views(None):
            self.assertEqual((state, kind), ("stopped", "closed") if plain == "working" else ("done", None))

    def test_an_end_after_the_turn_was_over_leaves_it_done(self):
        self.assertEqual(self.views(60.0)[-1][1:], ("done", None))


class AskedBeforeTest(unittest.TestCase):
    """A question an earlier turn asked that its record never settled -- its session closed as it asked, and resumed
    without it -- is not what the newest turn waits on."""

    def state(self, asked_after: float) -> dict:
        """The run at its end, with a question asked `asked_after` seconds after its last turn began, never settled --
        its answer calling the tool that asks it, as the hook records it (`reply_end`, its stop "tool_use") -- seen a
        moment after."""
        run = chat_replay.load("claude-tool-call")
        conn = chat_replay.at_end(run)
        began = chat_backend.view(conn, run["channel"], None)["turns"][-1]["began"]
        payload = {"at": began + asked_after, "call": "toolu_q", "kind": "question", "async": False, "turn": None,
                   "questions": [{"question": "Which one?", "options": [{"label": "A"}, {"label": "B"}]}]}
        for kind, event_id, p in (("reply_end", "reply_end:q", {"stop": "tool_use"}), ("asked", "asked:toolu_q", payload)):
            conn.execute("INSERT OR IGNORE INTO event_types (name, created_at) VALUES (?, '')", (kind,))
            conn.execute("INSERT INTO events (inserted_at, event_id, event_type_id, payload_json, tokens, p_channel, "
                         "p_answer_id) SELECT '', ?, event_type_id, ?, 0, ?, 'q' FROM event_types WHERE name = ?",
                         (event_id, json.dumps(p), run["channel"], kind))
        return chat_backend.view(conn, run["channel"], None, began + 5.0)["current"]

    def test_one_asked_before_the_newest_turn_opened_is_left_behind(self):
        got = self.state(-1.0)
        self.assertEqual((got["state"], got["asking"]), ("working", None))     # its tool, not the question

    def test_one_the_newest_turn_asked_is_waited_on(self):
        got = self.state(1.0)
        self.assertEqual((got["state"], got["asking"]["call"]), ("asking", "toolu_q"))


class LostSendTest(unittest.TestCase):
    """A message the harness's record has as queued and never as sent held no turn open once it was stored -- the hook
    could not store its `message_sent` (the database locked): the harness had sent it -- nor once the harness's process
    ended after it was queued: Claude Code's queue lives in its process (`queue_ends_with_process`), so it never sends
    it, nor does a process resumed after; a guess its record makes later that one was sent is no message waiting."""

    def view(self, text: str, queued_after: float, ended_after: float = 0.0, guessed_after: float = 0.0,
             pasted: bool = False) -> dict:
        """The run at its end (its last turn over), with `text` queued `queued_after` seconds after its last turn's
        message was stored, and nothing after saying it was sent -- the session's process ended `ended_after` seconds
        after that message (0: never), and its record guessing it was sent `guessed_after` seconds after (0: none).
        `pasted`: long, as Claude Code keeps it, in the tags of what was pasted -- its words without them."""
        run = chat_replay.load("claude-tool-call")
        conn = chat_replay.at_end(run)
        at = chat_backend.view(conn, run["channel"], None)["turns"][-1]["at"]
        kept = PASTED.format(text) if pasted else text
        payload = {"at": at + queued_after, "queued": "8.0a0b0c0d", "text": kept, "words": text,
                   "joins_after": at + queued_after + 1.0}
        facts = [("message_queued", "message_queued:x.jsonl:8.0a0b0c0d", payload)]
        if guessed_after:
            facts.append(("message_sent", "message_sent:x.jsonl:9.0a0b0c0d", {
                "at": at + guessed_after, "queued": "8.0a0b0c0d", "text": kept, "words": text, "how": "next",
                "joins": True, "written": at + queued_after}))
        for kind, event_id, p in facts:
            conn.execute("INSERT OR IGNORE INTO event_types (name, created_at) VALUES (?, '')", (kind,))
            conn.execute("INSERT INTO events (inserted_at, event_id, event_type_id, payload_json, tokens, p_channel) "
                         "SELECT '', ?, event_type_id, ?, 0, ? FROM event_types WHERE name = ?",
                         (event_id, json.dumps(p), run["channel"], kind))
        session = {"sent": [], "queued": [], "ended": at + ended_after} if ended_after else None
        return chat_backend.view(conn, run["channel"], session, at + 700.0)   # a moment after it all: not long after

    def test_stored_since_it_was_queued_the_turn_is_over(self):
        got = self.view("Run the shell command ls -la and tell me how many entries it lists.", -0.5)
        self.assertEqual((got["current"]["state"], got["waiting"]), ("done", []))

    def test_not_stored_the_harness_holds_it_and_goes_on(self):
        got = self.view("also count hidden files", 1.0)
        self.assertEqual(got["current"]["state"], "working")
        self.assertEqual(got["waiting"], [{"text": "also count hidden files", "cid": None, "how": "queued"}])

    def test_pasted_it_goes_by_its_words(self):
        got = self.view("Run the shell command ls -la and tell me how many entries it lists.", -0.5, pasted=True)
        self.assertEqual((got["current"]["state"], got["waiting"]), ("done", []))
        got = self.view("also count hidden files", 1.0, pasted=True)
        self.assertEqual((got["current"]["state"], got["waiting"]),
                         ("working", [{"text": "also count hidden files", "cid": None, "how": "queued"}]))

    def test_queued_before_its_process_ended_it_went_with_it(self):
        got = self.view("also count hidden files", 1.0, ended_after=2.0)
        self.assertEqual((got["current"]["state"], got["waiting"]), ("done", []))

    def test_queued_by_a_process_started_since_it_is_held_still(self):
        got = self.view("also count hidden files", 1.0, ended_after=-5.0)    # before this turn
        self.assertEqual((got["current"]["state"], [w["how"] for w in got["waiting"]]), ("working", ["queued"]))

    def test_a_guess_that_one_gone_with_its_process_was_sent_is_no_message_waiting(self):
        got = self.view("also count hidden files", 1.0, ended_after=2.0, guessed_after=600.0)
        self.assertEqual((got["current"]["state"], got["waiting"]), ("done", []))


class PastedHeldTest(unittest.TestCase):
    """A message held for its turn's end (tests/chat_runs/claude-held-message) that was long: Claude Code keeps it, and
    sends it, in the tags of what was pasted -- its record has its words without them, as ag stores them."""

    WORDS = "and say done at the end"

    def run_pasted(self) -> dict:
        run = copy.deepcopy(chat_replay.load("claude-held-message"))
        types = {t["event_type_id"]: t["name"] for t in run["event_types"]}
        kept = PASTED.format(self.WORDS)
        for e in run["events"]:
            kind = types[e["event_type_id"]]
            if kind in ("message_queued", "message_sent"):
                f = json.loads(e["payload_json"])
                if f.get("text") == self.WORDS:
                    e["payload_json"] = json.dumps(dict(f, text=kept))
            elif kind == "user_message" and e.get("text") == self.WORDS:
                f = json.loads(e["payload_json"])
                f["content"] = [dict(b, text=kept) for b in f["content"]]
                e.update(text=kept, payload_json=json.dumps(f))
        return run

    def test_once_sent_it_is_part_of_its_turn_and_waits_no_more(self):
        run = self.run_pasted()
        got = None
        for m in chat_replay.moments(run):
            got = chat_backend.view(m.conn, run["channel"], (m.session or {}).get("session"), m.at)
            self.assertLessEqual(len(got["waiting"]), 1)        # one message waits: shown once, as sent or held
            for w in got["waiting"]:
                self.assertNotIn("pasted_content", w["text"])
        self.assertEqual((got["current"]["state"], got["waiting"]), ("done", []))
        # (step 30) written while the turn ran, a turn of its own as any message, not stacked on the turn's
        self.assertEqual((got["turns"][-1]["text"].strip(), got["turns"][-1]["more"]), (self.WORDS, []))


class DeliveredMidTurnTest(unittest.TestCase):
    """A message another actor or a coordinator agent sent the agent (heads.ts's `givenAsRow`: a "received" row of the
    latest turn, not a turn of its own -- written while the turn ran, or given once it was over, starting the agent working
    again), delivered, stored and linked to its send (`chat_stored`): its send is no longer pending -- not waiting as the
    turn works, no turn opening once it is over -- read fresh, or from a view kept before received rows said which
    message they were (a restart, no FORMAT read again)."""

    WORKING = {"code": "running", "turn_over": False, "as_of": 0, "sent": [], "queued": []}
    OVER = {"code": "idle", "turn_over": True, "as_of": 0, "sent": [], "queued": []}
    SENDER = {"from": "coordinator", "id": "c-1", "name": None, "over": "g", "text": "Go on with (1) first."}
    WORDS = 'Message from the coordinator agent over "g":\n\nGo on with (1) first.'
    #: how Claude Code gives the model a message written as its turn ran
    WRAPPED = ("The user sent a new message while you were working:\n{0}\n\nThis is how Claude Code surfaces messages "
               "the user sends mid-turn -- within the running turn. Address the message above as you continue this turn.")

    def put(self, conn, channel, kind, payload, at, text=None, props=None):
        conn.execute("INSERT OR IGNORE INTO event_types (name, created_at) VALUES (?, '')", (kind,))
        stamp = datetime.fromtimestamp(at, timezone.utc).isoformat()
        cols = {"p_kind": None, "p_words": None, **(props or {})}
        cur = conn.execute(
            "INSERT INTO events (inserted_at, event_id, event_type_id, payload_json, tokens, text, p_channel, p_kind, "
            "p_words) SELECT ?, ?, event_type_id, ?, 0, ?, ?, ?, ? FROM event_types WHERE name = ?",
            (stamp, f"{kind}:{at}", json.dumps(payload), text, channel, cols["p_kind"], cols["p_words"], kind))
        return cur.lastrowid

    def deliver(self, conn, channel, cid, words, at, mid_turn=True, own=False):
        """`words` sent through Lighthouse at `at` (cid `cid`) and stored a moment after -- written as the turn ran
        (`mid_turn`), wrapped as Claude Code gives it, else given as the agent's next prompt: its row. The
        coordinator's, or (`own`) the user's own, from Chat."""
        sent = {"at": at, "cid": cid, "text": words}
        self.put(conn, channel, "chat_sending", sent, at)
        self.put(conn, channel, "chat_sent", sent, at)
        if not own:
            self.put(conn, channel, "delivered", dict(sent, sender=dict(self.SENDER, text=words)), at)
        queued = f"{at}.0a0b"
        if mid_turn:
            self.put(conn, channel, "message_queued", {"at": at + 0.2, "queued": queued, "text": words,
                                                       "words": words, "joins_after": at + 1.2}, at + 0.2)
        text = self.WRAPPED.format(words) if mid_turn else words
        row = self.put(conn, channel, "user_message", {"content": [{"text": text, "type": "text"}], "role": "user"},
                       at + 3.0, text, {"p_kind": "mid_turn", "p_words": words} if mid_turn else None)
        self.put(conn, channel, "chat_stored", {"cid": cid, "row": row}, at + 3.0)
        how = {"how": "mid_turn", "joins": True, "queued": queued} if mid_turn else \
            {"how": "prompt", "joins": False, "queued": None}
        self.put(conn, channel, "message_sent", dict(how, at=at + 3.5, text=words, words=words, written=at + 0.2),
                 at + 3.5)
        return row

    def run_at_end(self):
        run = chat_replay.load("claude-tool-call")
        conn = chat_replay.at_end(run)
        return run["channel"], conn, chat_backend.view(conn, run["channel"], None)["turns"][-1]["at"]

    def view(self, conn, channel, at, now, mode="fresh"):
        return chat_backend.backend().view(conn, channel, None, at, mode=mode, now=now)

    def received(self, v):
        return [r for r in v["turns"][-1]["replies"] if r["kind"] == "received"]

    def assert_none_pending(self, v, state):
        self.assertEqual((v["current"]["state"], v["opening"], v["waiting"]), (state, None, []))

    def test_its_send_is_not_pending_as_the_turn_works_nor_a_turn_opening_once_it_is_over(self):
        channel, conn, at = self.run_at_end()
        row = self.deliver(conn, channel, "chat:c9", self.WORDS, at + 5.0)
        for now, state in ((self.WORKING, "working"), (self.OVER, "done")):
            v = self.view(conn, channel, at + 20.0, now)
            self.assert_none_pending(v, state)
            self.assertEqual([(r.get("row_id"), r.get("message")) for r in self.received(v)], [(row, self.WORDS)])

    def test_one_given_once_the_turn_was_over_and_one_written_as_it_ran_rows_of_the_user_s_turn_each_its_own_send(self):
        """One given once the user's turn was over starts no turn: a received row of it (`anew`), linked as any row by
        the message stored (as one written as it ran is), never pending; the turn at work since it was sent."""
        channel, conn, at = self.run_at_end()
        before = chat_backend.view(conn, channel, None)["turns"]
        user = before[-1]
        first = self.deliver(conn, channel, "chat:c1", "Start on (1).", at + 60.0, mid_turn=False)
        second = self.deliver(conn, channel, "chat:c2", self.WORDS, at + 70.0)
        for now, state in ((self.WORKING, "working"), (self.OVER, "done")):
            v = self.view(conn, channel, at + 90.0, now)
            last = v["turns"][-1]
            self.assert_none_pending(v, state)
            self.assertEqual((len(v["turns"]), last["row_id"], last.get("sender")),
                             (len(before), user["row_id"], None))                  # no turn of their own
            self.assertEqual([(r.get("row_id"), r.get("anew")) for r in self.received(v)],
                             [(first, True), (second, None)])
            self.assertEqual(last["began"], at + 60.0)                  # at work since the message that started it again

    def test_a_view_kept_before_its_received_rows_said_their_message_none_pending_after_a_restart(self):
        """What Chat's backend kept at FORMAT 6 before this (a received row: who it is from alone), read back as a
        restart does: the latest turns are read again (heads.ts's TAIL_TURNS), so no FORMAT is read again for it."""
        channel, conn, at = self.run_at_end()
        self.deliver(conn, channel, "chat:c8", self.WORDS, at + 5.0)                 # in a turn kept (carried)
        self.deliver(conn, channel, "chat:c7", "Then (2).", at + 30.0, mid_turn=False)  # once it was over: a row too
        self.deliver(conn, channel, "chat:c1", "Start on (3).", at + 60.0, mid_turn=False, own=True)  # the user's turn
        self.deliver(conn, channel, "chat:c9", "And (4).", at + 70.0)                 # in the latest, read again
        b = chat_backend.backend()
        b.request(conn, channel, {"op": "steps", "tail": 1, "step": 1})    # what is kept moved on every turn
        try:
            self.view(conn, channel, at + 90.0, self.WORKING)
            with tempfile.TemporaryDirectory() as tmp:
                path = os.path.join(tmp, "kept.json")
                b.request(conn, channel, {"op": "save", "path": path})
                with open(path) as fh:
                    kept = json.load(fh)
                old = 0
                for h in (kept.get("carry") or {}).get("heads") or []:
                    for r in h.get("replies") or []:
                        if r.get("kind") == "received":
                            old += 1
                            for key in ("row_id", "at", "message"):
                                r.pop(key, None)
                self.assertEqual(old, 2)                                     # the earlier turn's, carried
                with open(path, "w") as fh:
                    json.dump(kept, fh)
                for mode in ("back", "restart"):
                    for now, state in ((self.WORKING, "working"), (self.OVER, "done")):
                        self.assertTrue(b.request(conn, channel, {"op": "load", "path": path})["loaded"])
                        self.assert_none_pending(self.view(conn, channel, at + 90.0, now, mode), state)
        finally:
            b.request(conn, channel, {"op": "steps", "tail": 4, "step": 8})

class OnEscTest(unittest.TestCase):
    """agent_records.py's `on_esc`: Claude Code's record of a call hung up on, its message "Hello" sent as a turn's first at 10.0,
    the hang-up stored at 20.0."""

    def esc(self, facts=(), stops=(), said="Hello", after=None, until=float("inf")):
        sent = [("message_sent", {"how": "prompt", "at": 10.0, "words": "Hello", "text": "Hello"})]
        return agent_records.on_esc(sent + list(facts), list(stops), said, 20.0, after, until)

    def test_nothing_in_its_record_since_its_send_it_took_it_back(self):
        self.assertEqual(self.esc(), (False, False))

    def test_an_interrupt_since_its_send_keeps_it_though_ag_read_the_call_after(self):
        self.assertEqual(self.esc(stops=[12.0], after=15.0), (True, False))
        self.assertEqual(self.esc(stops=[9.0]), (False, False))                  # the turn before's
        self.assertEqual(self.esc(stops=[12.0], until=11.0), (False, False))     # after ag read the next call
        self.assertEqual(self.esc([("message_sent", {"how": "prompt", "at": 11.0, "words": "Bye"})], stops=[12.0]),
                         (False, False))                                         # another turn's

    def test_from_its_newest_send_one_taken_back_and_sent_again(self):
        again = [("message_sent", {"how": "prompt", "at": 15.0, "words": "Hello"})]
        self.assertEqual(self.esc(again, stops=[12.0]), (False, False))
        self.assertEqual(self.esc(again, stops=[16.0]), (True, False))

    def test_a_message_queued_since_and_waiting_keeps_it(self):
        queued = [("message_queued", {"at": 12.0, "queued": "q1"})]
        self.assertEqual(self.esc(queued), (False, True))
        self.assertEqual(self.esc(queued + [("message_sent", {"how": "next", "at": 19.0, "queued": "q1"})]),
                         (False, True))                                          # sent at once on the Esc
        self.assertEqual(self.esc(queued + [("message_withdrawn", {"at": 13.0, "queued": "q1"})]), (False, False))
        self.assertEqual(self.esc([("message_queued", {"at": 9.0, "queued": "q0"})]), (False, False))   # before it

    def test_a_send_not_in_its_record_from_ag_s_read(self):
        self.assertEqual(self.esc(stops=[12.0], said="Other"), (False, False))
        self.assertEqual(self.esc(stops=[16.0], said="Other", after=15.0), (True, False))


ESC_RUNS = os.path.join(chat_replay.HARNESSES, "claude", "tests", "esc_runs")   # (Claude Code's runs with Esc)


def esc_run(name: str) -> dict:
    with open(os.path.join(ESC_RUNS, name + ".json")) as fh:
        return json.load(fh)


def sent_unchanged(run: dict) -> dict:
    """The run as where Claude Code sends the message again unchanged, as it also does (seen live): ag withdraws the
    hung-up call's events once it has read the call, then restores the message as it stores the call that sends it
    again -- the same row, no new one."""
    run = copy.deepcopy(run)
    types = {t["event_type_id"]: t["name"] for t in run["event_types"]}
    first, again = [e for e in run["events"] if types[e["event_type_id"]] == "user_message"][:2]
    assert again["text"] == first["text"] + "\n"           # as recorded: joined with the next, Claude Code's newline
    run["events"].remove(again)
    read = next(r["_at"] for r in run["_reads"] if r["row_id"] == first["row_id"])
    stamp = datetime.fromtimestamp(read + 0.01, timezone.utc).isoformat()
    rows = [dict(r, withdrawn_at=stamp) for r in run["sampled"]["_withdrawn"][-1]["rows"]]
    run["sampled"]["_withdrawn"] = [{"at": read - 1.0, "rows": []}, {"at": read + 0.01, "rows": rows},
                                    {"at": read + 0.02, "rows": [r for r in rows if r["row_id"] != first["row_id"]]}]
    return run


def calls_named(run: dict) -> dict:
    """The run as a hook that names each turn's call records it (records.py's `call`, on its model_call, its answer's
    end and its failure): the stopped call `a`, the call that sends the queued message `b`."""
    run = copy.deepcopy(run)
    types = {t["event_type_id"]: t["name"] for t in run["event_types"]}
    turns = [e for e in run["events"] if types[e["event_type_id"]] == "model_call"
             and json.loads(e["payload_json"]).get("kind") == "turn"]
    named = {turns[0]["row_id"]: "a", turns[1]["row_id"]: "b"}
    for e in run["events"]:
        name = types[e["event_type_id"]]
        call = named.get(e["row_id"]) if name == "model_call" else "a" if name == "call_failed" else \
            "b" if name == "reply_end" else None
        if call:
            e["payload_json"] = json.dumps(dict(json.loads(e["payload_json"]), call=call))
    return run


class EscWithQueuedTest(unittest.TestCase):
    """Esc before any of the answer with a message queued (tests/esc_runs/claude-esc-with-queued.json, recorded live on
    a scratch home: a session's first message held by ag, a second written meanwhile -- queued --, then Esc). Claude Code
    stops the turn, keeps its message and sends the queued one at once; the hook still says none of the answer came and
    withdraws what the call stored. Kept apart from tests/chat_runs: as ag records the hang-up seconds late, behind the
    next call's read, Chat's view shows the message twice for a while there (application_layer/server/TODO.md)."""

    def views(self, run: dict):
        return [(m.at, m.conn, chat_backend.view(m.conn, run["channel"], (m.session or {}).get("session"), m.at))
                for m in chat_replay.moments(run)]

    def check_end(self, run: dict):
        views = self.views(run)
        _, conn, v = views[-1]
        self.assertEqual([(t["text"].strip(), [m["text"] for m in t["more"]]) for t in v["turns"]],
                         [("Write a haiku about autumn leaves.", []), ("Make it rhyme.", [])])   # (each its own turn)
        self.assertEqual((v["current"]["state"], v["opening"], v["waiting"], v["taken_back"]), ("done", None, [], None))
        failed = next(e["_at"] for e in run["events"]
                      if {t["event_type_id"]: t["name"] for t in run["event_types"]}[e["event_type_id"]] == "call_failed")
        for at, conn, v in views:                           # from the hang-up on: the message never taken back
            if at >= failed:
                self.assertIn("Write a haiku about autumn leaves.",
                              [t["text"].strip() for t in v["turns"]], at)
                self.assertIsNone(v["taken_back"], at)

    def test_sent_again_unchanged_its_turn_stays_with_the_queued_message(self):
        self.check_end(sent_unchanged(esc_run("claude-esc-with-queued")))

    def test_its_calls_named_the_queued_message_s_turn_works_on_through_the_hang_up(self):
        """The stopped call's hang-up, stored after the call that sends the queued message came in, is the stopped
        call's: the turn at work until its answer ends -- read by its read alone, it was the new call's, and Chat showed
        the turn Interrupted as it went on."""
        run = calls_named(esc_run("claude-esc-with-queued"))
        types = {t["event_type_id"]: t["name"] for t in run["event_types"]}
        at = {types[e["event_type_id"]]: e["_at"] for e in run["events"]}
        seen = [v["current"]["state"] for t, _, v in self.views(run) if at["call_failed"] <= t < at["reply_end"]]
        self.assertTrue(seen)
        self.assertEqual(set(seen), {"working"})
        self.check_end(run)

    def test_sent_again_with_claude_code_s_newline_it_shows_once(self):
        """As recorded: the message sent again joined with the queued one, with Claude Code's newline -- stored as a new
        row, the old one left withdrawn (agent_records.py's `sent_again`)."""
        self.check_end(esc_run("claude-esc-with-queued"))


if __name__ == "__main__":
    unittest.main()
