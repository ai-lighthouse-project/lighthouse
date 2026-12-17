"""Chat's turns read from the end (step 36, "Chat reads what it shows"; lighthouse/agents/knowledge/history/drawn.py):
the rows that start an agent's turns are those Chat's view starts them at, and the latest turn read from its tail -- its
start, its newest events and what of the rest Chat draws whole, the rest outlined -- passed over by Chat's own pass
(tests/chat_backend.py's "outline") is the turn read whole: the same replies, kinds, types, calls and counts, each text
outlined as its digest, and none of them a step Chat draws. At every moment of every recorded run (tests/chat_runs,
tests/esc_runs: an Esc, a message taken back, a subagent) and along a long made-up session as it grows."""
import itertools
import json
import os
import shutil
import sqlite3
import sys
import tempfile
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "probe"))

import _suite_home  # noqa: E402,F401 - the suite's home, never the user's, before anything reads one
import chat_backend  # noqa: E402
import chat_replay  # noqa: E402
from lighthouse.agents.knowledge.history import drawn, events  # noqa: E402
from lighthouse.agents.protocols.agent_api import EventPage  # noqa: E402
from lighthouse.agents import db as store  # noqa: E402
from lighthouse.agents.model import sender as model_sender  # noqa: E402
from lighthouse.core import home as platform_home  # noqa: E402
from lighthouse.core.log import writer  # noqa: E402
from test_platform_sessions import SessionsBase  # noqa: E402

#: The records Chat's backend reads whole (keep.ts's UNCUT).
UNCUT = ["chat_sent", "message_queued", "message_sent", "message_withdrawn", "session_file", "asked", "ask_settled",
         "task_started", "task_ended", "call_failed", "actor_message", "delivered", "chat_stored"]


def setUpModule():
    unittest.enterModuleContext(chat_replay.own_home())


def outlined_apart(whole, tail, path="turn", out=None):
    """What differs between the turn read whole and from its tail -- but a text outlined as its digest -- and the paths of
    the texts outlined: (differences, outlined)."""
    out = out if out is not None else ([], [])
    if isinstance(whole, dict) and isinstance(tail, dict):
        for k in sorted(set(whole) | set(tail)):
            if k not in whole or k not in tail:
                out[0].append(f"{path}.{k}: only {'the tail' if k in tail else 'whole'}")
            else:
                outlined_apart(whole[k], tail[k], f"{path}.{k}", out)
    elif isinstance(whole, list) and isinstance(tail, list):
        if len(whole) != len(tail):
            out[0].append(f"{path}: {len(whole)} whole, {len(tail)} from the tail")
        for k, (a, b) in enumerate(zip(whole, tail)):
            outlined_apart(a, b, f"{path}[{k}]", out)
    elif isinstance(tail, str) and tail.startswith(drawn.DIGEST):
        if isinstance(whole, str) and drawn.digest(whole) == tail:
            out[1].append(path)
        else:
            out[0].append(f"{path}: the digest of another text")
    elif whole != tail and not (isinstance(whole, (int, float)) and isinstance(tail, (int, float)) and whole == tail):
        out[0].append(f"{path}: {str(whole)[:60]!r} whole, {str(tail)[:60]!r} from the tail")
    return out


def mini_steps(replies):
    """The replies a minimized pane's card draws of the latest turn (the panel's mini/model.ts): its last message, and
    of its messages, reports and peers' before it the latest MINI_STEPS (10)."""
    said = [k for k, r in enumerate(replies) if r.get("kind") == "text" and str(r.get("text") or "").strip()]
    final = said[-1] if said else -1
    steps = [k for k in range(len(replies)) if k != final and (k in said or replies[k].get("kind") in ("report", "peer"))]
    return set(steps[-10:]) | ({final} if final >= 0 else set())


def drawn_steps(replies, kinds):
    """The replies the panel's laid.ts draws outside the + -- each persistent message, the last message and each one an
    answer ended with (`ends_turn`) where it gave no type, and the latest LATEST_SHOWN (2) steps at the turn's end -- of
    the steps of `kinds` (None: every kind)."""
    steps = [k for k, r in enumerate(replies) if (kinds is None or r.get("kind") in kinds)
             and not (r.get("kind") == "thinking" and not "".join(r.get("texts") or [r.get("text") or ""]).strip())]
    texts = [k for k in steps if replies[k].get("kind") == "text"]
    last = texts[-1] if texts else None
    mains = [k for k in texts if replies[k].get("message_type") == "persistent_message"
             or ((k == last or replies[k].get("ends_turn")) and not replies[k].get("message_type"))]
    if not mains:
        return set(steps[-2:])
    after = [k for k in steps if k > mains[-1]]
    before = [k for k in steps if k < mains[-1] and (len(mains) < 2 or k > mains[-2])]
    return set(mains) | set(after[-2:] if after else before[-2:])


def unkept(read):
    """`read()` with nothing kept of any agent (drawn.py's `_KEPT`, put back as it was after)."""
    was = dict(drawn._KEPT)                                          # noqa: SLF001 - the test's to look past
    drawn.forget()
    try:
        return read()
    finally:
        drawn.forget()
        drawn._KEPT.update(was)                                      # noqa: SLF001


def tail_page(conn, channel, steps=drawn.TAIL):
    return chat_backend.page(conn, channel, {"tail": steps, "uncut": UNCUT, "reads_after": -1, "openings": True})


class Parity:
    """The checks, of a backend that keeps the agent's view read fresh (`be`) and the database it read (`conn`)."""

    def kept_apart(self, conn, channel, steps=drawn.TAIL):
        """The latest turn's page and the turns' starts as read on from what is kept, against the same read with nothing
        kept: [] where they agree."""
        kept = (tail_page(conn, channel, steps), drawn.starts(conn, channel))
        fresh = unkept(lambda: (tail_page(conn, channel, steps), drawn.starts(conn, channel)))
        out = []
        if json.dumps(kept[1]) != json.dumps(fresh[1]):
            out.append(f"starts: {kept[1]} kept, {fresh[1]} fresh")
        for key in sorted(set(kept[0]) | set(fresh[0])):
            a, b = kept[0].get(key), fresh[0].get(key)
            if json.dumps(a, sort_keys=True) != json.dumps(b, sort_keys=True):
                out.append(f"page {key}: {json.dumps(a, sort_keys=True)[:300]} kept, {json.dumps(b, sort_keys=True)[:300]} fresh")
        return out

    def starts_apart(self, be, conn, channel, at, session=None):
        view = be.view(conn, channel, session, at, mode="fresh", start=0, stop=1 << 30)
        return [t.get("row_id") for t in view.get("turns") or []], [r for r, _ in drawn.starts(conn, channel)]

    def openings_apart(self, be, conn, channel, at, session=None):
        """Each turn's start as the agent layer gives it (`opening_list`) against the view's turns read fresh: its row,
        words whole, kind and sender (step 36's (B): what Chat draws of a turn it holds by its message alone); and the
        user messages before the latest turn that open none (`others_before`), every one -- each the user's own or
        withdrawn whole, else its words' digest. [] where they agree."""
        view = be.view(conn, channel, session, at, mode="fresh", start=0, stop=1 << 30)
        turns = view.get("turns") or []
        got = drawn.opening_list(conn, channel)
        out = []
        if len(got) != len(turns):
            return [f"{len(got)} openings, {len(turns)} turns"]
        for o, t in zip(got, turns):
            want = {"row": t.get("row_id"), "text": t.get("text"), "kind": t.get("kind") or "user",
                    "sender": t.get("sender")}
            have = {"row": o["row"], "text": o["text"], "kind": o["kind"], "sender": o.get("sender")}
            if want != have:
                out.append(f"turn {t.get('n')}: {have} != {want}")
        first = got[-1]["row"] if got else 1
        opens = {o["row"] for o in got}
        users = [u[0] for u in drawn._user_words(conn, channel) if u[0] < first and u[0] not in opens]  # noqa: SLF001
        others = drawn.others_before(conn, channel, first)
        if [x[0] for x in others] != users:
            out.append(f"others {[x[0] for x in others]} != {users}")
        return out

    def tail_apart(self, be, conn, channel, steps=drawn.TAIL):
        """(differences, drawn steps outlined, the page) of the latest turn read from its tail of `steps` newest events
        (the view kept already)."""
        page = tail_page(conn, channel, steps)
        got = be.request(conn, channel, {"op": "outline", "page": page})
        if not got or got.get("whole") is None:
            return [], [], page
        diff, _ = outlined_apart(got["whole"], got["tail"])
        replies = got["tail"].get("replies") or []
        whole = got["whole"].get("replies") or []
        shown = {"default": drawn_steps(whole, {"text", "thinking"}), "every switch": drawn_steps(whole, None),
                 "minimized": mini_steps(whole)}
        bad = [(name, k) for name, ks in shown.items() for k in sorted(ks)
               if k < len(replies) and drawn.DIGEST in json.dumps(replies[k])]
        return diff, bad, page


@unittest.skipUnless(shutil.which("node"), "Chat's backend runs on Node")
class RecordedRuns(unittest.TestCase, Parity):
    @classmethod
    def setUpClass(cls):
        cls.backend = chat_backend.Backend()

    @classmethod
    def tearDownClass(cls):
        cls.backend.close()

    def test_at_each_moment_the_turns_start_where_the_view_starts_them_and_the_latest_reads_the_same_from_its_tail(self):
        """...and read on from what was kept at the moment before -- a record come since (a delivery, an Esc, a
        withdrawal, a call failed) -- the same as read with nothing kept."""
        runs = moments = below = 0
        came = {"withdrawn": 0, "call_failed": 0, "delivered": 0, "message_withdrawn": 0}
        for name, path in [(n, None) for n in chat_replay.names()] + sorted(chat_replay.recordings("esc_runs").items()):
            if path is None:
                run = chat_replay.load(name)
            else:
                with open(path) as fh:
                    run = json.load(fh)
            self.backend.forget(run["channel"])
            runs += 1
            was = None
            for k, m in enumerate(chat_replay.moments(run)):
                moments += 1
                if m.below:                                # (a row stored below the newest: ag never does)
                    chat_replay.forget(m.conn)
                    below += 1
                now = self.arrived(m.conn, run["channel"])
                if was is not None:
                    for key in came:
                        came[key] += now[key] != was[key]
                was = now
                with self.subTest(name, moment=k):
                    self.assertEqual(self.kept_apart(m.conn, run["channel"]), [])
                    session = (m.session or {}).get("session")
                    want, got = self.starts_apart(self.backend, m.conn, run["channel"], m.at, session)
                    self.assertEqual(got, want)
                    diff, bad, _ = self.tail_apart(self.backend, m.conn, run["channel"])
                    self.assertEqual(diff, [])
                    self.assertEqual(bad, [])
                    self.assertEqual(self.openings_apart(self.backend, m.conn, run["channel"], m.at, session), [])
                self.backend.forget(run["channel"])
        self.assertGreater(runs, 5)
        self.assertGreater(moments, runs)
        self.assertGreater(came["withdrawn"], 0)
        self.assertGreater(came["call_failed"], 0)
        print(f"({runs} runs, {moments} moments, {below} of them a row stored below the newest; after what was kept: "
              f"{came})", file=sys.stderr)

    def test_at_each_moment_a_record_s_words_are_sent_whole_until_its_message_is_stored(self):
        """(step 36's B2) A first read's records (`stored_words`): each whose message is stored with its words' digest,
        the rest whole -- a send its message not stored yet (no chat_stored of its id: the moments mid-send) always
        whole, its words what Chat draws as it waits. The views read so are the same as read fresh at every moment
        (test_chat_backend's "drawn" and "whole")."""
        whole = digested = mid_send = 0
        for name, path in [(n, None) for n in chat_replay.names()] + sorted(chat_replay.recordings("esc_runs").items()):
            if path is None:
                run = chat_replay.load(name)
            else:
                with open(path) as fh:
                    run = json.load(fh)
            for k, m in enumerate(chat_replay.moments(run)):
                if m.below:
                    chat_replay.forget(m.conn)
                got = events.page(m.conn, run["channel"], types=[*drawn.SAID_RECORDS, "chat_stored"], limit=5000,
                                  preview=0, digests=True)
                linked = {e["payload"].get("cid") for e in got["events"] if e["type"] == "chat_stored"}
                for e in got["events"]:
                    if e["type"] not in drawn.SAID_RECORDS:
                        continue
                    text = e["payload"].get("text")
                    if isinstance(text, str) and text.startswith(drawn.DIGEST):
                        digested += 1
                        continue
                    whole += 1
                    if e["type"] == "chat_sent" and e["payload"].get("cid") not in linked:
                        mid_send += 1
                with self.subTest(name, moment=k):
                    for e in got["events"]:
                        if e["type"] == "chat_sent" and e["payload"].get("cid") not in linked:
                            self.assertFalse(str(e["payload"].get("text")).startswith(drawn.DIGEST))
        self.assertGreater(digested, 0)
        self.assertGreater(mid_send, 0)
        print(f"(records: {digested} sent as digests, {whole} whole, {mid_send} of them a send mid-send)",
              file=sys.stderr)

    @staticmethod
    def arrived(conn, channel):
        """How many withdrawals, and records of each kind the starts read, the database holds now."""
        out = {"withdrawn": len(events.withdrawn(conn, channel))}
        for typ in ("call_failed", "delivered", "message_withdrawn"):
            out[typ] = conn.execute("SELECT count(*) FROM events e JOIN event_types t USING (event_type_id) WHERE "
                                    "t.name = ? AND ifnull(e.p_channel, '') = ?", (typ, channel)).fetchone()[0]
        return out


@unittest.skipUnless(shutil.which("node"), "Chat's backend runs on Node")
class LongSession(unittest.TestCase, Parity):
    """A made-up session of a few hundred turns, read as it grows."""

    @classmethod
    def setUpClass(cls):
        import long_session
        from lighthouse.agents.context import building as ag_home
        from lighthouse.agents.context.store import paths
        from lighthouse.agents.service import where
        cls.tmp = tempfile.mkdtemp(prefix="drawn-")
        home = os.path.join(cls.tmp, "made")
        was = paths.HOME, paths.TRACE_DIR, where.home()
        try:                                               # (made by ag's code, pointed at it while it is made)
            cls.made = long_session.build(home, events=4000, per_turn=60, seed=3, say=lambda *_: None)
        finally:
            paths.HOME, paths.TRACE_DIR = was[:2]
            ag_home._HOMES.clear()
            where.point_at(was[2])
        cls.conn = sqlite3.connect(os.path.join(home, "log.db"))
        cls.conn.row_factory = sqlite3.Row
        cls.channel = cls.made["channel"]
        cls.backend = chat_backend.Backend()

    @classmethod
    def tearDownClass(cls):
        cls.backend.close()
        cls.conn.close()
        shutil.rmtree(cls.tmp, True)

    def test_every_turn_starts_where_the_view_starts_it(self):
        want, got = self.starts_apart(self.backend, self.conn, self.channel, 2e9)
        self.assertGreater(len(want), 20)
        self.assertEqual(got, want)

    def test_the_latest_turn_reads_the_same_from_its_tail_however_short(self):
        starts = [r for r, _ in drawn.starts(self.conn, self.channel)]
        self.backend.view(self.conn, self.channel, None, 2e9, mode="fresh")
        for steps in (drawn.TAIL, 8, 1):
            with self.subTest(steps=steps):
                diff, bad, page = self.tail_apart(self.backend, self.conn, self.channel, steps)
                self.assertEqual((diff, bad), ([], []))
        self.assertEqual(page["first"], starts[-1])
        self.assertEqual(page["turn_count"], len(starts))
        self.assertGreater(len(page["outline"]["events"]), 0)        # (a turn longer than its tail)

    def test_the_page_holds_each_event_of_the_turn_once_and_every_result_s_call(self):
        page = events.page(self.conn, self.channel, tail=10, openings=True)
        EventPage.from_dict(json.loads(json.dumps(page)))            # (AgentAPI's type, through JSON)
        outlined = list(itertools.accumulate(o[0] for o in page["outline"]["events"]))   # (after the first, how far)
        rows = [e["row"] for e in page["events"]] + outlined
        self.assertEqual(len(rows), len(set(rows)))
        self.assertEqual(page["events"][0]["row"], page["first"])
        whole = events.page(self.conn, self.channel, after=page["first"] - 1, skip=list(drawn.SKIP), limit=5000)
        conv = [e["row"] for e in whole["events"] if not events.is_record(e["type"])]
        self.assertEqual(sorted(rows), conv)
        calls = {p["id"] for e in page["events"] for p in e["parts"] if p.get("kind") == "call"}
        results = {p["id"] for e in page["events"] for p in e["parts"] if p.get("kind") == "result" and p.get("id")}
        self.assertLessEqual(results, calls)
        self.assertEqual([o["row"] for o in page["openings"]], [r for r, _ in drawn.starts(self.conn, self.channel)])
        o = page["outline"]
        self.assertTrue(all(0 <= e[1] < len(o["types"]) for e in o["events"]))   # (its tables' indexes)

    def test_read_on_as_it_grows_the_same_as_read_with_nothing_kept(self):
        path = os.path.join(self.tmp, "growing.db")
        src = sqlite3.connect(os.path.join(self.tmp, "made", "log.db"))
        top = src.execute("SELECT max(row_id) FROM events").fetchone()[0]
        src.execute("VACUUM INTO ?", (path,))
        src.close()
        conn = sqlite3.connect(path)
        conn.row_factory = sqlite3.Row
        try:
            conn.execute("CREATE TEMP TABLE later AS SELECT * FROM events WHERE row_id > ?", (top // 3,))
            conn.execute("DELETE FROM events WHERE row_id > ?", (top // 3,))
            conn.commit()
            for to in range(top // 3, top + 1, max(1, top // 40)):
                conn.execute("INSERT INTO events SELECT * FROM later WHERE row_id <= ? AND row_id > "
                             "(SELECT max(row_id) FROM events) ORDER BY row_id", (to,))
                conn.commit()
                with self.subTest(to=to):
                    self.assertEqual(self.kept_apart(conn, self.channel, 8), [])
        finally:
            conn.close()
            drawn.forget(path)

    def test_kept_within_its_bound_the_least_lately_read_dropped(self):
        was = drawn.KEPT_BYTES
        drawn.forget()
        try:
            drawn.tail(self.conn, self.channel)
            n, size = drawn.kept_size()
            self.assertEqual(n, 1)
            drawn.KEPT_BYTES = size - 1                                  # (one more agent read: the first dropped)
            drawn.tail(self.conn, "no-such-agent")
            self.assertEqual(drawn.kept_size()[0], 1)
            self.assertEqual(list(drawn._KEPT)[0][1], "no-such-agent")   # noqa: SLF001
            self.assertEqual(self.kept_apart(self.conn, self.channel), [])
        finally:
            drawn.KEPT_BYTES = was
            drawn.forget()


def user(n, words):
    return {"type": "user_message", "id": f"user_message:{n}", "payload": {"role": "user", "content": words},
            "text": words, "properties": {"kind": "user", "words": words}}


def said(n, words):
    return {"type": "agent_message", "id": f"agent_message:{n}", "payload": {"role": "assistant", "content": words},
            "text": words}


class LaterRecords(SessionsBase):
    """What is kept read on when a record that changes what was read comes after it was kept."""

    def setUp(self):
        super().setUp()
        self.keeps_log("g")
        drawn.forget()

    def tearDown(self):
        drawn.forget()
        super().tearDown()

    def insert(self, rows):
        writer.insert(platform_home.lighthouse(), "g", rows, {"channel": "b1"})

    def test_a_prompt_the_agent_scheduled_known_as_it_fired_after_its_message_was_kept(self):
        """Its message stored first, the user's as far as anything said then; its firing's record after (d5b96d45's
        rule: a firing within 120 s of the message): no longer a turn of its own, a row of the turn before."""
        now = time.time()
        self.insert([user(1, "Look into the flaky test"), said(2, "Looking."), user(3, "Continue"),
                     *[said(10 + k, f"step {k}") for k in range(15)]])
        conn = store.group_db("g")
        try:
            first = [r for r, _ in drawn.starts(conn, "b1")]
            self.assertEqual(len(first), 2)
            kept = drawn.tail(conn, "b1", steps=1)
            self.assertEqual(kept["first"], first[1])
            self.insert([{"type": "delivered", "id": "delivered:9", "payload": {
                "text": "Continue", "sender": model_sender.scheduled("e4bd6ede", "Continue"), "at": now}}])
            self.assertEqual([r for r, _ in drawn.starts(conn, "b1")], first[:1])
            got = drawn.tail(conn, "b1", steps=1)
            self.assertEqual(got["first"], first[0])
            fresh = unkept(lambda: drawn.tail(conn, "b1", steps=1))
            self.assertEqual(json.dumps(got, sort_keys=True), json.dumps(fresh, sort_keys=True))
            o = got["outline"]
            told = [p for e in o["events"] for p in e[4] if isinstance(p.get("sender"), int)]
            self.assertEqual([o["senders"][p["sender"]]["from"] for p in told], ["schedule"])   # (outlined, its sender)
        finally:
            conn.close()


def called(n, cid, name="Bash"):
    return {"type": "tool_call", "id": f"tool_call:{n}", "payload": {"role": "assistant", "content": [
        {"type": "tool_use", "id": cid, "name": name, "input": {"command": "ls"}}]}, "text": f"{name}(ls)"}


def came_back(n, cid):
    return {"type": "tool_output", "id": f"tool_output:{n}", "payload": {"role": "user", "content": [
        {"type": "tool_result", "tool_use_id": cid, "content": "ok"}]}, "text": "ok"}


class AnswerEnds(unittest.TestCase):
    """The messages an answer of the agent's ended with (`answer_ends`: @lighthouse/turns' heads.ts's `ends_turn`, the same
    rule): an agent_message's words followed by anything but a call of that answer -- read alike of the events and of
    their outlines."""

    def test_a_message_followed_by_no_call_of_its_answer(self):
        reply = lambda t: {"kind": "text", "role": "assistant", "text": t}            # noqa: E731
        told = lambda t, s=None: {"kind": "text", "role": "user", "text": t, **({"sender": s} if s else {})}  # noqa: E731
        call = lambda cid: {"kind": "call", "id": cid, "name": "Bash", "input": {"command": "ls"}}  # noqa: E731
        result = lambda cid: {"kind": "result", "id": cid, "text": "ok"}            # noqa: E731
        say = {"kind": "text", "role": "assistant", "id": "c2", "text": "Pushing (2).", "message_type": "progress_update"}
        program = {"kind": "text", "role": "assistant", "text": "Found 3.", "message_type": "progress_update"}
        actor = {"from": "actor", "id": "a-1", "name": "A", "text": "done"}
        lines = [("user_message", [told("Run (1) and (2).")]),
                 ("agent_message", [reply("Starting both.")]),               # 1: a call after it
                 ("tool_call", [call("c1")]), ("tool_output", [result("c1")]),
                 ("agent_message", [reply("Both started.")]),                # 4: another's message after it
                 ("user_message", [told("wrapped", actor)]),
                 ("agent_reasoning", [{"kind": "thinking", "text": "Now (2)."}]),
                 ("agent_message", [reply("(1) is done.")]),                 # 7: a thought, then chat_say
                 ("agent_reasoning", [{"kind": "thinking", "text": "push"}]),
                 ("tool_call", [say]), ("tool_call", [call("c3")]),
                 ("tool_output", [program, result("c3")]),                   # 11: a program's, never
                 ("user_message", [told("wrapped", actor)]),
                 ("agent_message", [reply("Both done.")])]                   # 13: nothing after it yet
        events_ = [{"row": i + 1, "type": t, "at": float(i), "parts": ps} for i, (t, ps) in enumerate(lines)]
        self.assertEqual(drawn.answer_ends(events_), {4})
        self.assertEqual(drawn.answer_ends([drawn.outlined(e) for e in events_]), {4})


class AnswerEndsInTail(SessionsBase):
    """A turn's reply before a message not the user's started it working again: drawn whole wherever it came."""

    def setUp(self):
        super().setUp()
        self.keeps_log("g")
        drawn.forget()

    def tearDown(self):
        drawn.forget()
        super().tearDown()

    def insert(self, rows):
        writer.insert(platform_home.lighthouse(), "g", rows, {"channel": "b1"})

    def test_a_reply_before_a_wake_is_read_whole_however_short_the_tail(self):
        now = time.time()
        steps = [x for k in range(15) for x in (said(20 + 3 * k, f"Checking {k}."), called(21 + 3 * k, f"t{k}"),
                                                 came_back(22 + 3 * k, f"t{k}"))]
        self.insert([user(1, "Watch the run"), said(2, "Started: 12 tests so far, none failed."), user(3, "Continue"),
                     *steps, said(90, "All 40 passed.")])
        self.insert([{"type": "delivered", "id": "delivered:9", "payload": {
            "text": "Continue", "sender": model_sender.scheduled("e4bd6ede", "Continue"), "at": now}}])
        conn = store.group_db("g")
        try:
            self.assertEqual(len(drawn.starts(conn, "b1")), 1)          # (the prompt it scheduled: a row, no turn)
            row = conn.execute("SELECT row_id FROM events WHERE event_id = 'agent_message:2'").fetchone()[0]
            page = drawn.tail(conn, "b1", steps=1)
            self.assertIn(row, [e["row"] for e in page["events"]])     # (its reply then: whole)
            checking = conn.execute("SELECT row_id FROM events WHERE event_id = 'agent_message:20'").fetchone()[0]
            self.assertNotIn(checking, [e["row"] for e in page["events"]])   # (one its call went on from: outlined)
        finally:
            conn.close()


class Digests(unittest.TestCase):
    def test_texts_the_passes_take_for_one_have_one_digest(self):
        self.assertEqual(drawn.digest("  ok \n"), drawn.digest("ok"))
        self.assertNotEqual(drawn.digest("ok"), drawn.digest("ok."))
        self.assertEqual(drawn.digest(" \n"), "")
        self.assertEqual(drawn.digest(None), None)
        self.assertTrue(drawn.digest("ok").startswith(drawn.DIGEST))

    def test_a_message_s_words_digest_is_of_them_as_they_are_matched(self):
        # (step 36's (B)) another's message held outlined: matched with a send's or a held message's words by this
        # digest (@lighthouse/turns' outline.ts `sameSaid`, its own test the same digests)
        self.assertEqual(drawn.said_digest("  hello \t  world\n"), drawn.digest("hello world"))
        self.assertEqual(drawn.said_digest("!ls"), drawn.digest("! ls"))
        self.assertEqual(drawn.said("!  git   status"), "! git status")
        self.assertEqual(drawn.said_digest(None), None)


if __name__ == "__main__":
    unittest.main()
