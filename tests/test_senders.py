"""Who a message an agent was given is from (step 22.4b; lighthouse/agents/knowledge/history/senders.py): the runtime's
`delivered` record of it, read as data -- in an agent's events (its first part of the user's words' `sender`), in what a
list says it was last asked (`senders_of`) -- and, for a message delivered before there was a record, its envelope read
back, the agent layer's one reader of it."""
import os
import sqlite3
import sys
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import _suite_home  # noqa: E402,F401 - the suite's home, never the user's, before anything reads one
from lighthouse.core import home as platform_home  # noqa: E402
from lighthouse.core.log import writer  # noqa: E402
from lighthouse.agents import db as store  # noqa: E402
from lighthouse.agents.knowledge.history import drawn, events, senders  # noqa: E402
from lighthouse.agents.model import sender as model_sender  # noqa: E402
from lighthouse.agents.service import messages  # noqa: E402
from test_platform_sessions import SessionsBase  # noqa: E402

ACTOR = {"kind": "actor", "id": "1a2b3c4d-0000", "name": "Fix it"}
WATCH = (3, "1a2b3c4d-0000", None, "its turn is over", "It said last: done.")


def user(n, words):
    return {"type": "user_message", "id": f"user_message:{n}", "payload": {"role": "user", "content": words},
            "text": words, "properties": {"kind": "user", "words": words}}


class SendersTest(SessionsBase):
    def setUp(self):
        super().setUp()
        self.keeps_log("g")
        self.sent = messages.envelope(ACTOR, "Take x.py.")
        self.news = messages.update(*WATCH)
        self.recorded = {**messages.sender_of(ACTOR, "Take x.py."), "name": "As recorded"}   # (not what it says)
        writer.insert(platform_home.lighthouse(), "g", [
            {"type": "delivered", "id": "delivered:1", "payload": {"text": self.sent, "sender": self.recorded}},
            user(1, self.sent),                                          # delivered now: its record says who from
            user(2, messages.envelope({"kind": "coordinator", "id": "c0ffee00-1", "over": "g/Figures"}, "Wait.")),
            user(3, self.news),                                          # delivered before step 22.4b: no record
            user(4, "an ordinary request"),
        ], {"channel": "b1"})

    def page(self):
        conn = store.group_db("g")
        try:
            return events.page(conn, "b1", types=["user_message"])["events"]
        finally:
            conn.close()

    def test_each_message_says_who_it_is_from_by_its_record_else_by_its_envelope(self):
        got = [next((p.get("sender") for p in e["parts"] if p.get("sender")), None) for e in self.page()]
        self.assertEqual(got[0], self.recorded)                         # the record's, not the envelope's words
        self.assertEqual(got[1], {"from": "coordinator", "id": "c0ffee00-1", "name": None, "over": "g/Figures",
                                  "text": "Wait."})
        self.assertEqual(got[2], messages.news(*WATCH))
        self.assertIsNone(got[3])                                       # the user's own

    def test_a_list_reads_each_agent_s_last_message_the_same_way(self):
        got = senders.senders_of("g", {"b1": self.sent, "b2": self.news, "b3": "mine", "b4": None, "b5": self.sent})
        self.assertEqual(got, {"b1": self.recorded, "b2": messages.news(*WATCH), "b3": None, "b4": None,
                               "b5": messages.sender_of(ACTOR, "Take x.py.")})    # (b5: no record of its own)

    def test_what_a_message_is_written_with_is_what_its_envelope_says(self):
        for said, text in ((ACTOR, "a\n\nb"), ({"kind": "actor", "id": "x", "name": None}, "hi"),
                           ({"kind": "coordinator", "id": "c1", "over": "everything"}, "Go."),
                           ({"kind": "coordinator", "id": None, "over": None}, "Go."),
                           ({"kind": "coordinator", "id": "coordinator", "over": 'a "b"/c'}, "Go.")):
            with self.subTest(said):
                self.assertEqual(messages.sender_of(said, text), senders.opened(messages.envelope(said, text)))
        self.assertEqual(messages.news(*WATCH), senders.opened(messages.update(*WATCH)))
        self.assertTrue(model_sender.is_sender(messages.news(*WATCH)))
        self.assertIsNone(senders.opened("Message from someone:\n\nno"))

    def test_a_message_its_harness_wrapped_is_known_by_the_row_it_was_stored_as(self):
        """Step 26: a delivery's `cid` and the `chat_stored` record of it (the row its message was stored as) say who
        it is from, whatever the harness made of its words -- here a paste's tags round them."""
        sent = messages.envelope(ACTOR, "Take y.py.")
        writer.insert(platform_home.lighthouse(), "g", [
            {"type": "delivered", "id": "delivered:5", "payload": {"text": sent, "sender": self.recorded,
                                                                     "cid": "chat:5"}},
            user(5, f'<pasted_content id="p5">\n{sent}\n</pasted_content>')], {"channel": "b1"})
        conn = store.group_db("g")
        try:
            row = conn.execute("SELECT max(row_id) FROM events WHERE event_id = 'user_message:5'").fetchone()[0]
        finally:
            conn.close()
        writer.insert(platform_home.lighthouse(), "g", [
            {"type": "chat_stored", "id": f"chat_stored:chat:5:{row}", "payload": {"cid": "chat:5", "row": row}}],
            {"channel": "b1"})
        got = [next((p.get("sender") for p in e["parts"] if p.get("sender")), None) for e in self.page()]
        self.assertEqual(got[-1], self.recorded)                        # the record's, by its row
        conn = store.group_db("g")
        try:
            self.assertEqual(senders.delivered_rows(conn), {"b1": {row: self.recorded}})
        finally:
            conn.close()

    def test_an_app_s_own_message_is_the_app_s_by_its_record(self):
        """Step 30: an app's own message (the executor's note of a command's end, typed to wake its agent) is known by
        its `delivered` record as the app's -- in a page, in a list's line -- and is no request of the user's to the
        context policy, which reads every delivered message so."""
        note = "(From the executor: background command) Background command \"make\" completed (exit code 0)."
        given = model_sender.app("executor", "command_ended", {"command": "make", "code": 0}, note)
        writer.insert(platform_home.lighthouse(), "g", [
            {"type": "delivered", "id": "delivered:6", "payload": {"text": note, "sender": given}},
            user(6, note)], {"channel": "b1"})
        got = [next((p.get("sender") for p in e["parts"] if p.get("sender")), None) for e in self.page()]
        self.assertEqual(got[-1], given)
        self.assertTrue(model_sender.is_sender(given))
        self.assertEqual(senders.senders_of("g", {"b1": note})["b1"], given)
        self.assertEqual(messages.unwrapped(note, given), f"(from the executor app) {note}")

    def test_the_turns_as_the_user_s_own_messages_open_them(self):
        """Step 36's 2c, Chat's drawn starts since its D (drawn.py's `starts`, `events`' `openings`) -- the turns as
        Chat's view counts them: the session's first message whoever wrote it, then the user's own alone (and an app's
        that carried the user's words) -- another actor's, a coordinator agent's, a watch's news and an app's own a row
        of the turn they came in."""
        words = "Make the chart wider."
        carried = model_sender.app("notes", "line", {"words": words}, words, by_user=True)
        note = "(From the executor: background command) Background command \"make\" completed (exit code 0)."
        given = model_sender.app("executor", "command_ended", {"command": "make", "code": 0}, note)
        writer.insert(platform_home.lighthouse(), "g", [
            {"type": "delivered", "id": "delivered:7", "payload": {"text": words, "sender": carried}},
            {"type": "delivered", "id": "delivered:8", "payload": {"text": note, "sender": given}},
            user(7, words), user(8, note), user(9, self.news)], {"channel": "b1"})
        rows = [e["row"] for e in self.page()]
        conn = store.group_db("g")
        try:
            self.assertEqual(events.openings(conn, "b1"), rows)
            own = [r for r, _ in drawn.starts(conn, "b1")]
            self.assertEqual(own, [rows[0], rows[3], rows[4]])     # the first; the user's own; the user's, an app's
            self.assertEqual([o["row"] for o in events.page(conn, "b1", limit=1, openings=True)["openings"]], own)
        finally:
            conn.close()

    def test_a_prompt_the_agent_scheduled_is_its_schedule_s_as_it_fired_not_the_user_s_of_the_same_words(self):
        """A prompt the agent scheduled for itself, fired (Claude Code's ScheduleWakeup: a `delivered` record its
        harness's record wrote, from a schedule) is known by its words and by when it fired: the message of those words
        stored as it fired is the schedule's -- a notice, never what the agent was last asked -- and one stored at any
        other time is the user's own ("Continue", typed); `deliveries`, by words alone, never has it."""
        now = time.time()
        fired = model_sender.scheduled("e4bd6ede", "Continue")
        writer.insert(platform_home.lighthouse(), "g", [
            {"type": "delivered", "id": "delivered:10", "payload": {"text": "Continue", "sender": fired, "at": now}},
            user(10, "Continue"),                                         # as it fired: the schedule's
            {"type": "delivered", "id": "delivered:11", "payload": {"text": "Go on", "sender": model_sender.scheduled(
                None, "Go on"), "at": now - 3600}},
            user(11, "Go on")], {"channel": "b1"})                        # an hour after it fired: the user's own
        got = [next((p.get("sender") for p in e["parts"] if p.get("sender")), None) for e in self.page()]
        self.assertEqual(got[-2:], [fired, None])
        self.assertTrue(model_sender.is_notice(fired))
        conn = store.group_db("g")
        try:
            self.assertNotIn("Continue", senders.deliveries(conn).get("b1", {}))
            self.assertEqual([s for _, s, _ in senders.firings(conn)["b1"]["Continue"]], [fired])
            self.assertIsNone(senders.sender("Continue", {}, fired=senders.firings(conn)["b1"], at=now + 600))
            rows = [e["row"] for e in self.page()]
            starts = [r for r, _ in drawn.starts(conn, "b1")]
            self.assertEqual(starts[-1:], [rows[-1]])                            # Chat's turns: "Go on" opens one,
            self.assertNotIn(rows[-2], starts)                                   # the prompt as it fired none
        finally:
            conn.close()

    def test_a_prompt_whose_record_holds_its_first_200_characters_alone_is_its_schedule_s_by_their_start(self):
        """Claude Code's record holds a fired prompt's first 200 characters alone (FIRED_CUT; ag's records of one stored
        before its facts held it whole): the message stored as it fired whose words start with them is the schedule's --
        a notice, no turn of the user's, in a page, its turns and Chat's drawn starts -- and one stored at any other
        time the user's own; a prompt shorter than that is its words alone, never a message's start."""
        now = time.time()
        prompt = ("Check the full selection's log and sort its failures, mine from the load's flakes; then report "
                  "to the coordinator and ask to push. " * 3).strip()
        cut = prompt[:senders.FIRED_CUT]
        fired = model_sender.scheduled("7b3175cd", cut)
        writer.insert(platform_home.lighthouse(), "g", [
            {"type": "delivered", "id": "delivered:12", "payload": {"text": cut, "sender": fired, "at": now}},
            user(12, prompt),                                             # as it fired: the schedule's
            {"type": "delivered", "id": "delivered:13", "payload": {"text": "Go on", "sender": model_sender.scheduled(
                None, "Go on"), "at": now}},
            user(13, "Go on, and then stop.")], {"channel": "b1"})       # a whole prompt's words and more: the user's
        got = [next((p.get("sender") for p in e["parts"] if p.get("sender")), None) for e in self.page()]
        self.assertEqual(got[-2:], [fired, None])
        conn = store.group_db("g")
        try:
            fired_in = senders.firings(conn)["b1"]
            self.assertEqual([s for _, s in senders.fired_of(fired_in, prompt)], [fired])
            self.assertEqual(senders.fired_of(fired_in, "Go on, and then stop."), [])
            self.assertIsNone(senders.sender(prompt, {}, fired=fired_in, at=now + 3600))   # an hour after: the user's
            rows = [e["row"] for e in self.page()]
            starts = [r for r, _ in drawn.starts(conn, "b1")]
            self.assertNotIn(rows[-2], starts)
            self.assertIn(rows[-1], starts)
        finally:
            conn.close()

    def test_a_database_with_no_record_of_any_reads_envelopes_alone(self):
        conn = sqlite3.connect(":memory:")
        conn.execute("CREATE TABLE event_types (event_type_id INTEGER PRIMARY KEY, name TEXT)")
        self.assertEqual(senders.deliveries(conn), {})
        self.assertEqual(senders.sender(self.news, {}), messages.news(*WATCH))


if __name__ == "__main__":
    unittest.main()
