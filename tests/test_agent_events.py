"""An agent's events as AgentAPI's `events` answers them (DESIGN.md, "Step 11b: the plan";
lighthouse/agents/knowledge/history/events.py): a page from a cursor, a range, some types, from its latest turns on; every
event once, in order, as rows are stored between pages; each body past the preview cut, where told, and fetched whole by
`event_body`; the events withdrawn and the model calls beside them; the first read of a long session its latest turns'
rows, whatever else the database holds -- and `agent_now`, the agent's record as the home lists it, through JSON as over
the socket."""
import dataclasses
import json
import os
import shutil
import sqlite3
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "probe"))

import _suite_home  # noqa: E402,F401 - the suite's home, never the user's, before anything reads one
from joined import joined  # noqa: E402
from lighthouse.agents.protocols.agent_api import AgentNow, ContextSize, EventPage, StatusCode  # noqa: E402
from lighthouse.agents.model import status as status_words
from lighthouse.agents.knowledge.agents import agent_records
from lighthouse.agents.knowledge.history import parts as view_parts
from lighthouse.agents.knowledge.history import events  # noqa: E402
from lighthouse.agents.knowledge.agents import records as view_records  # noqa: E402
from lighthouse.testing import HomeBase  # noqa: E402


def _channel_rows(conn, channel, upto=None):
    return [r for r, in conn.execute("SELECT row_id FROM events WHERE ifnull(p_channel, '') = ? AND row_id <= ? "
                                     "ORDER BY row_id", (channel, upto if upto is not None else 1 << 62))]


def _at(value, path):
    for step in path:
        value = value[step]
    return value


def _counter():
    """A count of SQLite's steps, and the progress handler that counts them."""
    count = [0]

    def tick():
        count[0] += 1
        return 0
    return count, tick


class LongSession(unittest.TestCase):
    """A made-up session of a few hundred turns (tests/probe/long_session.py), in a database it shares with the test
    home's two recorded actors -- and, for the first read's cost, a copy whose every row has another channel's beside
    it, as a real home's session does."""

    @classmethod
    def setUpClass(cls):
        import long_session
        from lighthouse.agents.context import building as ag_home
        from lighthouse.agents.context.store import paths
        from lighthouse.agents.service import where
        cls.tmp = tempfile.mkdtemp(prefix="agent-events-")
        home = os.path.join(cls.tmp, "made")
        was = paths.HOME, paths.TRACE_DIR, where.home()
        try:                                               # (made by ag's code, pointed at it while it is made)
            cls.made = long_session.build(home, events=6000, per_turn=40, seed=5, say=lambda *_: None)
        finally:
            paths.HOME, paths.TRACE_DIR = was[:2]
            ag_home._HOMES.clear()
            where.point_at(was[2])
        cls.whole = os.path.join(home, "log.db")
        conn = sqlite3.connect(cls.whole)
        cls.top = conn.execute("SELECT max(row_id) FROM events").fetchone()[0]
        conn.close()

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, True)

    def setUp(self):
        self.path = copied(self.whole, os.path.join(self.tmp, self.id().split('.')[-1]))
        self.conn = joined(self.path)
        self.channel = self.made["channel"]

    def tearDown(self):
        self.conn.close()
        agent_records.forget_newest()

    def held_back(self, after: int) -> None:
        """The rows after `after` taken out, kept to be stored again in order (`grow`)."""
        self.conn.execute("CREATE TEMP TABLE later AS SELECT * FROM events WHERE row_id > ?", (after,))
        self.conn.execute("DELETE FROM events WHERE row_id > ?", (after,))
        self.conn.commit()

    def grow(self, to: int) -> None:
        self.conn.execute("INSERT INTO events SELECT * FROM later WHERE row_id <= ? AND row_id > "
                          "(SELECT max(row_id) FROM events) ORDER BY row_id", (to,))
        self.conn.commit()

    def page(self, **kw) -> dict:
        got = events.page(self.conn, self.channel, **kw)
        EventPage.from_dict(json.loads(json.dumps(got)))   # (AgentAPI's type, through JSON)
        return got

    # -- the cursor

    def test_chat_cursor_source_survives_appends_and_changes_on_database_replacement(self):
        from unittest.mock import patch
        from pathlib import Path
        from tempfile import TemporaryDirectory
        with TemporaryDirectory() as tmp:
            live = Path(tmp) / "history.db"
            next_file = Path(tmp) / "replacement.db"
            for db in (live, next_file):
                with sqlite3.connect(str(db)) as copy:
                    self.conn.backup(copy)
            with patch.object(events.store, "history_files", return_value=(str(live), None)):
                def source():
                    return events.events("g", self.channel, limit=1, types=[]).source
                old = source()
                self.assertTrue(old)
                with sqlite3.connect(str(live)) as copy:
                    copy.execute("CREATE TABLE chat_source_test(i INTEGER)")
                self.assertEqual(source(), old)
                next_file.replace(live)
                self.assertNotEqual(source(), old)

    def test_every_event_once_in_order_page_by_page_as_rows_are_stored(self):
        self.held_back(self.top // 4)
        seen, after = [], 0
        for k in range(1, 9):
            for _ in range(3):                             # a few pages, then more rows stored
                p = self.page(after=after, limit=97)
                self.assertFalse(p["remade"])
                self.assertEqual(p["first"], after + 1)
                seen += [e["row"] for e in p["events"]]
                self.assertTrue(all(e["agent"] == self.channel for e in p["events"]))
                self.assertLessEqual(p["next"], p["newest"])
                after = p["next"]
            self.grow(self.top // 4 + k * (self.top - self.top // 4) // 8)
        while True:
            p = self.page(after=after, limit=97)
            seen += [e["row"] for e in p["events"]]
            after = p["next"]
            if not p["more"]:
                break
        self.assertEqual(seen, _channel_rows(self.conn, self.channel))
        self.assertEqual(after, self.top)
        again = self.page(after=after)                     # nothing new: an empty page, the cursor where it was
        self.assertEqual((again["events"], again["next"], again["more"]), ([], after, False))

    def test_a_range_some_types_and_none_of_others(self):
        rows = _channel_rows(self.conn, self.channel)
        a, b = rows[len(rows) // 3], rows[len(rows) // 2]
        p = self.page(after=a, before=b, limit=events.MOST)
        self.assertEqual([e["row"] for e in p["events"]], [r for r in rows if a < r < b])
        self.assertEqual((p["next"], p["more"]), (b - 1, False))
        users = self.page(types=["user_message"], limit=events.MOST)
        self.assertEqual({e["type"] for e in users["events"]}, {"user_message"})
        self.assertEqual(len(users["events"]), self.conn.execute(
            "SELECT count(*) FROM events e JOIN event_types t ON t.event_type_id = e.event_type_id WHERE "
            "t.name = 'user_message' AND e.p_channel = ?", (self.channel,)).fetchone()[0])
        rest = self.page(after=a, before=b, skip=["file_touched", "model_call"], limit=events.MOST)
        self.assertNotIn("file_touched", {e["type"] for e in rest["events"]})
        self.assertNotIn("model_call", {e["type"] for e in rest["events"]})
        self.assertEqual(len(rest["events"]) + len([e for e in p["events"] if e["type"] in ("file_touched",
                                                                                          "model_call")]),
                         len(p["events"]))
        self.assertEqual(self.page(types=["no_such_type"])["events"], [])
        part = self.page(after=a, before=b, limit=10)       # past its limit: `more`, read on from `next`
        self.assertTrue(part["more"])
        self.assertEqual(part["next"], part["events"][-1]["row"])

    def test_of_some_types_their_newest_alone(self):
        """(step 36's 2b) `newest`: of each type named, its newest n up to the page's bound alone -- its rows before
        them left out, the page's cursor as it was; a type with fewer, all of it -- read page by page the same."""
        kinds = ["user_message", "tool_call", "tool_output"]
        everything = self.page(types=kinds, limit=events.MOST)
        rows = lambda p, t: [e["row"] for e in p["events"] if e["type"] == t]       # noqa: E731
        got = self.page(types=kinds, newest={"tool_call": 7, "user_message": 10 ** 6}, limit=events.MOST)
        self.assertEqual(rows(got, "tool_call"), rows(everything, "tool_call")[-7:])
        self.assertEqual(rows(got, "user_message"), rows(everything, "user_message"))
        self.assertEqual(rows(got, "tool_output"), rows(everything, "tool_output"))
        self.assertEqual([e["row"] for e in got["events"]], sorted(e["row"] for e in got["events"]))
        self.assertEqual((got["next"], got["more"]), (everything["next"], everything["more"]))
        paged, after = [], 0
        while True:                                                 # (each page counts its own: the same rows)
            p = self.page(types=kinds, newest={"tool_call": 7}, after=after, limit=50)
            paged += [e["row"] for e in p["events"]]
            if not p["more"]:
                break
            after = p["next"]
        self.assertEqual(paged, [e["row"] for e in got["events"]])
        b = rows(everything, "tool_call")[len(rows(everything, "tool_call")) // 2]
        before = self.page(types=kinds, before=b, newest={"tool_call": 3}, limit=events.MOST)
        self.assertEqual(rows(before, "tool_call"), [r for r in rows(everything, "tool_call") if r < b][-3:])

    def test_some_types_never_cut(self):
        """(step 36's 2c) `uncut`: of the types named, no body cut -- as read with no preview, nothing to fetch whole
        (`event_body`) after; every other type cut as before."""
        cut = self.page(preview=40, limit=events.MOST)
        kinds = sorted({e["type"] for e in cut["events"] if e["cut"]})
        self.assertGreaterEqual(len(kinds), 2, kinds)
        whole = self.page(preview=0, limit=events.MOST)
        got = self.page(preview=40, limit=events.MOST, uncut=[kinds[0]])
        for a, b, c in zip(got["events"], whole["events"], cut["events"]):
            self.assertEqual(a, b if a["type"] == kinds[0] else c)
        self.assertTrue(any(e["cut"] for e in got["events"] if e["type"] == kinds[1]))

    def test_each_text_sent_once_and_put_back(self):
        """(step 36's 2b) `spans`: a page whose texts found in their event's longest are sent once, put back as its
        reader puts them back (@lighthouse/turns' spans.ts), is the page -- through AgentAPI's EventPage and JSON."""
        whole = self.page(limit=events.MOST, preview=0)
        once = self.page(limit=events.MOST, preview=0, spans=True)
        self.assertGreater(len(once["spans"]), 100)
        self.assertLess(len(json.dumps(wire(once))), len(json.dumps(wire(whole))))
        self.assertEqual(put_back(wire(once)), wire(whole))

    def test_each_turn_opened_by_its_message(self):
        opens = events.openings(self.conn, self.channel)
        self.assertEqual(len(opens), self.made["turns"])     # each turn's message, no other
        p = self.page(after=opens[-5] - 1, limit=events.MOST)
        self.assertEqual(p["events"][0]["row"], opens[-5])
        self.assertEqual([e["row"] for e in p["events"]], [r for r in _channel_rows(self.conn, self.channel)
                                                           if r >= opens[-5]])
        self.assertEqual(p["next"], self.top)

    # -- bodies

    def test_bodies_cut_to_the_preview_where_told_and_fetched_whole(self):
        rows = _channel_rows(self.conn, self.channel)
        span = dict(after=rows[200], before=rows[600], limit=events.MOST)
        cut = self.page(preview=60, **span)
        whole = self.page(preview=None, **span)
        stored = self.page(preview=None, stored=True, **span)
        self.assertEqual([e["row"] for e in cut["events"]], [e["row"] for e in whole["events"]])
        told = 0
        for c, w, s in zip(cut["events"], whole["events"], stored["events"]):
            self.assertEqual(w["cut"], [])
            if c["type"] == "reply_part":                       # an answer's piece as it came: that piece's parts
                piece = s["payload"]
                bare = [{k: v for k, v in p.items() if k not in ("label", "writes")} for p in w["parts"]]
                self.assertEqual(bare, view_parts.parts(piece["type"], json.dumps(piece["payload"]), piece["text"], None,
                                                  "claude"))
                self.assertTrue(w["parts"])
            elif events.is_record(c["type"]):
                self.assertEqual(c["parts"], [])
            else:
                self.assertTrue(w["parts"], c["type"])           # a conversation's: its parts, and only them
                self.assertEqual((w["text"], w["payload"]), (None, None))
                self.assertIsNotNone(s["payload"])
            for i, part in enumerate(c["parts"]):
                if events._words(part):                          # the words and the thinking: never cut
                    self.assertEqual(part, w["parts"][i])
            for k in c["cut"]:
                told += 1
                cut_value, whole_value = _at(c, k["path"]), _at(w if k["path"][0] == "parts" else s, k["path"])
                self.assertEqual(events.body(self.conn, self.channel, c["row"], k["path"]), whole_value)
                self.assertEqual(k["size"], len(whole_value))
                self.assertEqual(k["kept"], len(cut_value))
                self.assertLess(k["kept"], k["size"])
                if isinstance(cut_value, str):
                    self.assertEqual(cut_value, whole_value[:k["kept"]])
                for i, item in enumerate(cut_value if isinstance(cut_value, list) else ()):
                    if not any(x["path"][:len(k["path"]) + 1] == k["path"] + [i] for x in c["cut"]):
                        self.assertEqual(item, whole_value[i])      # (an item cut too is told on its own)
        self.assertGreater(told, 100)
        self.assertEqual(self.page(preview=0, **span), whole)                  # 0: none cut, as None
        with self.assertRaises(events.NoSuch):
            events.body(self.conn, self.channel, rows[200], ["parts", 99, "text"])
        with self.assertRaises(events.NoSuch):
            events.body(self.conn, "another", rows[200], [])

    # -- what changes in place, and the model calls

    def test_the_events_withdrawn_now_and_the_model_calls(self):
        rows = _channel_rows(self.conn, self.channel)
        self.assertEqual(self.page()["withdrawn"], [])
        self.conn.executemany("INSERT INTO _withdrawn (row_id, withdrawn_at, read_id) VALUES (?, ?, ?)",
                              [(rows[10], "2026-11-01T00:00:00+00:00", 3), (rows[11], "2026-11-01T00:00:00+00:00",
                                                                             None)])
        self.conn.commit()
        p = self.page(after=rows[-1])
        self.assertEqual([(w["row"], w["read"]) for w in p["withdrawn"]], [(rows[10], 3), (rows[11], None)])
        self.conn.execute("DELETE FROM _withdrawn WHERE row_id = ?", (rows[10],))   # sent again, as it was
        self.conn.commit()
        self.assertEqual([w["row"] for w in self.page(after=rows[-1])["withdrawn"]], [rows[11]])
        reads = self.conn.execute("SELECT read_id, row_id FROM _reads WHERE p_channel = ? ORDER BY read_id",
                                  (self.channel,)).fetchall()
        self.assertGreater(len(reads), 100)
        self.assertEqual(self.page()["reads"], [])           # not asked: none
        seen, after = [], 0
        while True:
            p = self.page(after=rows[-1], reads_after=after, limit=50)
            seen += [(r["id"], r["row"]) for r in p["reads"]]
            after = p["reads_next"]
            if not p["reads_more"]:
                break
        self.assertEqual(seen, [tuple(r) for r in reads])
        opens = events.openings(self.conn, self.channel)
        p = self.page(after=opens[-3] - 1, reads_after=-1, limit=events.MOST)   # from the call before its first row
        before = [r for r in reads if r[1] < opens[-3]][-1]
        self.assertEqual(p["reads"][0]["id"], before[0])
        self.assertEqual([r["id"] for r in p["reads"]], [r[0] for r in reads if r[0] >= before[0]])

    def test_a_database_made_again_is_said(self):
        p = self.page(after=self.top + 50)
        self.assertTrue(p["remade"])
        self.assertEqual(p["events"], [])

    # -- the first read's cost

    def test_a_read_from_its_latest_turns_reads_their_rows_whatever_else_the_database_holds(self):
        """A read of a long session's latest turns (from the cursor before the first's message) reads their rows: a small
        part of what a read of all of it does, and about the same where another channel wrote a row beside each of its
        rows (a real home's session: the channel's index read, not every row)."""
        def cost(conn, **kw):
            count, tick = _counter()
            conn.set_progress_handler(tick, 100)
            try:
                got = events.page(conn, self.channel, limit=events.MOST, **kw)
            finally:
                conn.set_progress_handler(None, 0)
            return count[0], got
        opens = events.openings(self.conn, self.channel)
        first, p = cost(self.conn, after=opens[-6] - 1)
        whole, all_of_it = cost(self.conn)
        self.assertLess(len(p["events"]), len(all_of_it["events"]) / 5)
        self.assertLess(first, whole / 4, (first, whole))
        crowded = self.crowded()
        agent_records.forget_newest()
        among, q = cost(crowded, after=opens[-6] * 2 - 1)          # (its rows' ids doubled: `crowded`)
        crowded.close()
        self.assertEqual([e["type"] for e in q["events"]], [e["type"] for e in p["events"]])
        self.assertLess(among, first * 2, (among, first))

    def crowded(self) -> sqlite3.Connection:
        """A copy of the session's database with another channel's row beside each of its rows (row ids doubled)."""
        self.conn.commit()
        path = copied(self.path, os.path.join(self.tmp, "crowded"))
        conn = joined(path)
        cols = [r[1] for r in conn.execute("PRAGMA table_info(events)")]
        rest = ", ".join(c for c in cols if c not in ("row_id", "event_id", "p_channel"))
        conn.execute("UPDATE events SET row_id = -row_id")
        conn.execute("UPDATE events SET row_id = -row_id * 2")
        conn.execute("UPDATE _reads SET row_id = row_id * 2")
        conn.execute(f"INSERT INTO events (row_id, event_id, p_channel, {rest}) SELECT row_id + 1, "
                     f"ifnull(event_id, '') || ':other', 'other', {rest} FROM events WHERE p_channel = ?",
                     (self.channel,))
        conn.commit()
        return conn


def wire(page: dict) -> dict:
    """A page as AgentAPI sends it: its EventPage, through JSON."""
    return json.loads(json.dumps(EventPage.from_dict(json.loads(json.dumps(page))).to_dict()))


def put_back(page: dict) -> dict:
    """The page `page` with its texts sent once put back (spans.ts's `restored`, in Python): each from its event's longest,
    by UTF-16 code units."""
    at = {e["row"]: e for e in page["events"]}
    for s in page["spans"]:
        e = at[s["row"]]
        b = _at(e, s["within"]).encode("utf-16-le", "surrogatepass")
        holder = _at(e, s["path"][:-1])
        assert holder[s["path"][-1]] == "", s
        holder[s["path"][-1]] = b[2 * s["start"]:2 * s["end"]].decode("utf-16-le", "surrogatepass")
    page["spans"] = []
    return page


class SpansTest(unittest.TestCase):
    """(step 36's 2b) An event's texts found in its longest sent once (events.py's `_spanned`)."""

    def test_each_text_found_in_the_longest_sent_once_where_it_was_and_nothing_else_changed(self):
        words = "Message from actor 79f0 \U0001F600 (answer it with: lighthouse actors send 79f0 \"...\"): " + "x" * 80
        said = words[words.index("(answer"):]
        sender = {"from": "actor", "id": "79f0", "text": said}                # (another read's, kept: never changed)
        event = {"row": 3, "type": "user_message", "at": 1.0, "agent": "a", "text": None, "payload": None,
                 "properties": {"kind": "user", "words": words},
                 "parts": [{"kind": "text", "role": "user", "text": f"<pasted>\n{words}\n</pasted>", "sender": sender}],
                 "cut": [], "reading": {}}
        short = {**event, "row": 4, "properties": {"words": "Message from actor 79f0"}, "parts": []}
        page = {"events": [event, short], "first": 1, "next": 4, "more": False, "newest": 4, "remade": False,
                "withdrawn": [], "reads": [], "reads_next": 0, "reads_more": False, "spans": []}
        before = json.dumps(page)
        got = events._spanned(page)
        self.assertEqual(json.dumps(page), before)                       # (copied, not changed in place)
        self.assertEqual(sender["text"], said)
        start = len("<pasted>\n")
        self.assertEqual(got["spans"], [
            {"row": 3, "path": ["properties", "words"], "within": ["parts", 0, "text"], "start": start,
             "end": start + len(words) + 1},                                    # (the emoji two UTF-16 units)
            {"row": 3, "path": ["parts", 0, "sender", "text"], "within": ["parts", 0, "text"],
             "start": start + words.index(said) + 1, "end": start + len(words) + 1}])
        self.assertEqual((got["events"][0]["properties"]["words"], got["events"][0]["parts"][0]["sender"]["text"]),
                         ("", ""))
        self.assertIs(got["events"][1], short)                                  # (none 64 long: as it was)
        self.assertEqual(put_back(wire(got)), wire(page))


def copied(log: str, folder: str) -> str:
    """The home's two databases of the log `log` (log.db, and agents/context.db beside it: step 21's split) copied into
    `folder` as a home has them (made again if there) -> the copy's log."""
    shutil.rmtree(folder, ignore_errors=True)
    os.makedirs(os.path.join(folder, "agents"))
    home = os.path.dirname(log)
    for src, dst in ((log, os.path.join(folder, "log.db")),
                     (os.path.join(home, "agents", "context.db"), os.path.join(folder, "agents", "context.db"))):
        conn = sqlite3.connect(src)
        conn.execute("VACUUM INTO ?", (dst,))
        conn.close()
    return os.path.join(folder, "log.db")


class AgentNowTest(HomeBase):
    """The agent's record as the home lists it, as AgentAPI answers it through JSON (the loopback: what goes over the
    socket), the same as the home's own read of it; its events through JSON too."""

    def setUp(self):
        super().setUp()
        from lighthouse.agents.protocols import loopback
        from lighthouse.agents.service.handlers import AgentParts, LocalAgentAPI
        self.local = LocalAgentAPI(AgentParts(sessions=None, hub=None))
        self.api = loopback.Loopback(self.local)

    def test_status_reads_local_history_while_the_workspace_follower_is_busy(self):
        from concurrent.futures import ThreadPoolExecutor
        from lighthouse.agents.knowledge.state.follow import Follower
        expected = self.local.agent_now("c1", group="g")
        follower = self.local.parts.follower = Follower(keep=False)
        with ThreadPoolExecutor(1) as pool, follower.lock:
            got = pool.submit(self.local.agent_now, "c1", group="g").result(timeout=2)
        self.assertGreater(got.as_of, 0)
        self.assertEqual((got.as_of, got.status), (expected.as_of, expected.status))

    def test_the_status_the_home_lists(self):
        home = self.local.home_agents()
        records = {a["channel"]: a for g in home["gatherers"] if g["name"] == "g" for a in g["agents"]}
        self.assertEqual(set(records), {"c1", "c2"})
        for channel, record in records.items():
            with self.subTest(channel):
                got = self.api.agent_now(channel, group="g")
                self.assertIsInstance(got, AgentNow)
                self.assertEqual(dataclasses.replace(got, v=0, context=ContextSize(), recap=None),
                                 view_records.now_of("g", record))           # (its state's own: of the Entry)
                self.assertEqual(got.status, record["status"])
                self.assertEqual(status_words.WORDS[got.code.value], got.status)     # its own code, the page's word of it
                self.assertEqual(record["state"]["code"], got.code.value)
        from lighthouse.agents.model.errors import NotFound
        with self.assertRaises(NotFound):
            self.api.agent_now("nope", group="g")

    def test_its_status_says_the_events_it_came_of(self):
        """`as_of`, the row of the agent's newest event its state has stepped: a home read catches the state up first,
        so every event of the agent stored so far -- the newest of its page -- and the record's own say it too."""
        home = self.local.home_agents()
        records = {a["channel"]: a for g in home["gatherers"] if g["name"] == "g" for a in g["agents"]}
        for channel in ("c1", "c2"):
            with self.subTest(channel):
                page = self.api.events(channel, group="g", limit=1000)
                newest = max(e.row for e in page.events)
                self.assertEqual(self.api.agent_now(channel, group="g").as_of, newest)
                self.assertEqual(records[channel]["state"]["as_of"], newest)
        self.assertEqual(view_records.now_of("g", {"channel": "c9", "status": "idle"}).as_of, 0)   # one of before

    def test_a_record_from_before_records_carried_the_state(self):
        got = view_records.now_of("g", {"channel": "c9", "status": "asking", "session": {
            "queued": ["next"], "terminal": True, "box": "holds", "stopped_at": 5.0, "ended": 0}})
        self.assertEqual((got.code, got.queued, got.terminal.open, got.terminal.box, got.terminal.stopped_at),
                         (StatusCode.ASKING, ["next"], True, "holds", 5.0))
        self.assertIsNone(got.terminal.answered)

    def test_when_an_answer_from_the_page_was_typed_into_its_terminal(self):
        """`terminal.answered`: the home's answer's time, else its session's -- Chat's view counts a message its
        session has not had from it, not from the send (chat.ts's `unseenOf`)."""
        session = {"terminal": True, "answer": {"call": "dialog:1", "summary": "Yes", "expect": [], "at": 30.0}}
        answer = {"call": "dialog:1", "summary": "Yes", "at": 40.5, "result": None, "recorded": False}
        self.assertEqual(view_records.now_of("g", {"channel": "c9", "answer": answer, "session": session})
                         .terminal.answered, 40.5)
        self.assertEqual(view_records.now_of("g", {"channel": "c9", "session": session}).terminal.answered, 30.0)

    def test_its_events_through_json(self):
        starts = self.api.events("c2", group="g", limit=1, openings=True).openings
        after = starts[-2].row - 1                                          # its latest two turns
        page = self.api.events("c2", group="g", after=after, preview=80, reads_after=-1)
        self.assertIsInstance(page, EventPage)
        self.assertTrue(page.events)
        self.assertEqual(page.events[0].agent, "c2")
        whole = self.local.events("c2", group="g", after=after, preview=None, stored=True)
        self.assertEqual([e.row for e in page.events], [e.row for e in whole.events])
        cut = next((e, k) for e in page.events for k in e.cut)
        self.assertEqual(self.api.event_body("c2", cut[0].row, cut[1].path, group="g"),
                         _at(next(e for e in whole.events if e.row == cut[0].row).to_dict(), cut[1].path))
        rest = self.api.events("c2", group="g", after=page.next)
        self.assertEqual((rest.events, rest.next), ([], page.next))


class _Kept:
    """events.py's _Calls as `_read` asks it: the calls it was given (`take`), found by their ids."""

    def __init__(self):
        self.kept = {}

    def waited(self, _rules, _call, _row):
        return None                                  # (no call here waits on another's work)

    def take(self, part, _row):
        self.kept[part["id"]] = {"id": part["id"], "name": part.get("name") or "", "input": part.get("input"),
                                 "view": dict(part.get("view") or {})}

    def find(self, cid, row):
        return self.kept.get(cid)


class SubagentsReadTest(unittest.TestCase):
    """The subagents an agent starts as actors (knowledge/history/subagents.py), as `_read` marks their results whatever
    the harness: `actors_new` with `subagent` -- the tool after any MCP prefix, or `lighthouse actors new --subagent` in a
    shell -- marked `spawned` {id, name, later, actor}; `actors_wait`'s answer marked `waited`, each done actor's whole
    reply, never cut to a preview."""

    STARTED = json.dumps({"started": True, "actor": {"id": "a1b2c3d4-0000", "name": None, "harness": "claude"}})

    def read(self, calls, harness="claude"):
        """[(call, its result's text)] read as one event's parts -> the results' parts, as `_read` leaves them."""
        parts = []
        for k, (call, text) in enumerate(calls):
            parts.append({"kind": "call", "id": f"t{k}", **call})
            parts.append({"kind": "result", "id": f"t{k}", "text": text})
        events._read("agent_message", parts, {}, None, harness, _Kept(), 10)
        return [p for p in parts if p["kind"] == "result"]

    def test_the_tool_s_subagent_after_any_prefix_with_its_name_or_its_task_s_first_line(self):
        tool = {"name": "mcp__ag-apps__actors_new", "input": {"text": "Count the words\nin a.txt", "subagent": True}}
        named = {"name": "actors_new", "input": {"text": "x", "name": "Counter", "subagent": True}}
        plain = {"name": "mcp__ag-apps__actors_new", "input": {"text": "For the user"}}      # (not a subagent)
        codex = {"name": "ag-apps.actors_new", "input": json.dumps({"text": "Check", "subagent": True})}
        wrapped = json.dumps({"content": [{"type": "text", "text": self.STARTED}]})
        got = self.read([(tool, self.STARTED), (named, self.STARTED), (plain, self.STARTED), (codex, wrapped),
                         (tool, "actors_new: refused")])
        self.assertEqual([r.get("spawned") for r in got], [
            {"id": "a1b2c3d4-0000", "name": "Count the words", "later": True, "actor": True},
            {"id": "a1b2c3d4-0000", "name": "Counter", "later": True, "actor": True},
            None,
            {"id": "a1b2c3d4-0000", "name": "Check", "later": True, "actor": True},
            None])

    def test_the_command_s_subagent_in_a_shell(self):
        said = "Started actor e5f6a7b8-1111 (claude, in ~/repo) with your message.\n\nYou lead..."
        bash = lambda line: {"name": "Bash", "input": {"command": line}, "view": {"shape": "shell", "command": line}}
        got = self.read([
            (bash("cd /r && lighthouse actors new --subagent --name 'Lint it' 'Run the linter'"), said),
            (bash('lighthouse actors new --subagent "Fix the tests" && echo ok'), said),
            (bash("lighthouse actors new 'Not one'"), said),
            (bash("lighthouse actors list"), said)])
        self.assertEqual([r.get("spawned") for r in got], [
            {"id": "e5f6a7b8-1111", "name": "Lint it", "later": True, "actor": True},
            {"id": "e5f6a7b8-1111", "name": "Fix the tests", "later": True, "actor": True},
            None, None])

    def test_a_harness_s_own_subagent_as_before(self):
        agent = {"name": "Agent", "input": {"description": "Explore"}}
        got = self.read([(agent, "agentId: abc123def (its report)")])
        self.assertEqual(got[0].get("spawned"), {"id": "abc123def", "name": "Explore", "later": False})

    def test_a_wait_s_replies_each_done_actor_s_whole_and_never_cut(self):
        answer = {"actors": [{"id": "a1", "name": "Counter", "status": "idle", "done": True, "reply": "It's 42." * 900},
                             {"id": "a2", "status": "running", "done": False},
                             {"id": "a3", "status": "idle", "done": True}]}
        tool = {"name": "mcp__ag-apps__actors_wait", "input": {"refs": ["a1", "a2", "a3"]}}
        text = "\n\n".join([
            'Actor a1 ("Counter") is done (idle). Its final reply:\nIt\'s 42.\n\nThat is all.',
            "Actor a2 is not done yet (running): wait again, or be told with `lighthouse actors when a2`.",
            "Actor a3 is done (idle), saying nothing.",
            "Actor a4 is done (error). Its final reply:\nFailed."])
        shell = {"name": "Bash", "input": {}, "view": {"shape": "shell", "command": "lighthouse actors wait a1 a2 a3 a4"}}
        got = self.read([(tool, json.dumps(answer) + "\n(One call of actors_wait waits 600 s at most.)"),
                         (shell, text), ({"name": "actors_new", "input": {"text": "x"}}, json.dumps(answer))])
        self.assertEqual(got[0]["waited"], [{"id": "a1", "text": "It's 42." * 900}])
        self.assertEqual(got[1]["waited"], [{"id": "a1", "text": "It's 42.\n\nThat is all."},
                                            {"id": "a4", "text": "Failed."}])
        self.assertNotIn("waited", got[2])
        cuts = []
        kept = events._cut_part(got[0], 100, 3, cuts)
        self.assertEqual((kept["waited"], len(kept["text"]), [c["path"] for c in cuts]),
                         (got[0]["waited"], 100, [["parts", 3, "text"]]))


if __name__ == "__main__":
    unittest.main()
