"""A model call costs what its conversation holds, never what the gatherer does: the read before it (the context
build) finds the conversation's rows by the unique index and the rest by theirs -- on a home of 3.6 GB the policy's
`rows` read every event's id, or every tool output of every session, 0.5-1.8 s a statement, 2-4 s a call -- and a
side call (a prompt suggestion's read-only context) reads the database in place, its writes kept apart
(store/overlay.py), where it copied the whole file into memory first: 30 s of the session's lane, and the file's
size in memory."""

import os
import re
import sqlite3
import sys
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, REPO)

import _suite_home  # noqa: E402,F401 - the suite's home, never the user's, before anything reads one
from lighthouse.agents.context.interface import Event, EventType  # noqa: E402
from lighthouse.agents.context.manager import Manager  # noqa: E402
from lighthouse.agents.context.store import operations as store  # noqa: E402
from lighthouse.agents.context.store import paths  # noqa: E402
from lighthouse.agents.context.store.overlay import Overlay  # noqa: E402
from lighthouse.agents.context.interface import Context, Policy, Property, Ref  # noqa: E402
from lighthouse.agents.execution.harnesses.codex import adaptor as codex  # noqa: E402
from joined import joined  # noqa: E402
from test_core import PREAMBLE, conversation, output, user  # noqa: E402
from test_core import call as tool_call  # noqa: E402
from test_write_stalls import Home  # noqa: E402

real_connect = sqlite3.connect


class Counted(sqlite3.Connection):
    """A connection that counts what SQLite does for it: the VM instructions its statements run (`set_progress_handler`,
    every STEP), the pages it copies out (`backup`), and the statements themselves."""

    STEP = 100
    steps = pages = 0
    ran: list = []

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.set_progress_handler(self.tick, self.STEP)
        self.set_trace_callback(Counted.ran.append)

    @classmethod
    def tick(cls):
        cls.steps += cls.STEP
        return 0

    def backup(self, target, **kwargs):
        Counted.pages += self.execute("PRAGMA page_count").fetchone()[0]
        return super().backup(target, **kwargs)

    @classmethod
    def reset(cls):
        cls.steps, cls.pages, cls.ran = 0, 0, []


def counted_connect(*args, **kwargs):
    return real_connect(*args, **dict(kwargs, factory=Counted))


class Calls(Home):
    """One gatherer with two conversations: "c", small, whose calls are measured, and "d", which grows."""

    C, D = {"channel": "c"}, {"channel": "d"}

    def setUp(self):
        super().setUp()
        self.events = codex.to_events(PREAMBLE + conversation(6))
        self.ask({"op": "rewrite", "gatherer": "g", "properties": self.C, "events": self.events})
        for channel in (self.C, self.D):                 # each in a group, and its role: the platform's records
            self.ask({"op": "insert", "gatherer": "g", "properties": channel, "events": [
                {"type": "group", "id": f"group:{channel['channel']}:team", "payload": {"group": "team"}},
                {"type": "role", "id": f"role:{channel['channel']}", "payload": {"role": "worker", "private": False}}]})
        self.steps = 0

    def grow(self, steps):
        """`steps` more steps of "d"'s one long turn: a tool call and its output each -- of the types "c"'s
        history is, and nothing a read of "c" shows (another session's requests are its user messages)."""
        items = [] if self.steps else [user("a long task", "d0")]
        items += [x for n in range(self.steps + 1, self.steps + steps + 1) for x in (tool_call(f"d{n}"), output(f"d{n}"))]
        self.steps += steps
        self.ask({"op": "insert", "gatherer": "g", "properties": self.D, "events": codex.to_events(items)})

    def call(self):
        """What a harness's hook asks of the server for one model call of "c", as Claude Code's does -- (the session
        claimed: execution's, in agents.db, since step 22.5b) its last events, the call, the read (its whole history again, one event new), the
        provider's counts, the context's measure, a reply's parts -- and then a prompt suggestion's side call."""
        self.n = getattr(self, "n", 0) + 1
        new = codex.to_events([{"type": "function_call_output", "id": f"new{self.n}", "call_id": "c1",
                                "output": f"more {self.n}"}])
        self.events = self.events + new
        ids = [e["id"] for e in self.events if e.get("id")]
        read, = self.ask({"op": "rewrite", "gatherer": "g", "properties": self.C, "events": self.events,
                          "limit": 900000})
        self.ask({"op": "latest", "gatherer": "g", "properties": self.C, "n": 20},
                 {"op": "counted", "gatherer": "g", "properties": self.C, "counts": {i: 9 for i in ids[-3:]}},
                 {"op": "measured", "gatherer": "g", "read_id": read["read_id"], "tokens": 5000},
                 {"op": "insert", "gatherer": "g", "properties": self.C, "events": [
                     {"type": "agent_message", "id": f"part{self.n}", "payload": {"text": "a step"}}]},
                 {"op": "context", "gatherer": "g", "properties": self.C, "events": self.events})
        return read

    def measured(self, what):
        """(VM instructions, pages copied, statements) of what `what()` asks, on every connection it opens."""
        Counted.reset()
        sqlite3.connect = counted_connect
        try:
            what()
        finally:
            sqlite3.connect = real_connect
        return Counted.steps, Counted.pages, list(Counted.ran)


class ReadsCostTheirConversationTest(Calls):
    def test_a_call_costs_the_same_however_much_another_conversation_holds(self):
        self.grow(100)
        self.call()                                          # the server's own first-time work, done
        before, copied, _ = self.measured(self.call)
        self.grow(1000)                                      # 2,000 more events of the same types, beside it
        after, copied_after, _ = self.measured(self.call)
        self.assertEqual((copied, copied_after), (0, 0), "a request copied the database")
        self.assertLess(after, before * 1.1, f"a call of 'c' ran {before} VM instructions, then {after} with 'd' "
                                             f"grown: it reads the other conversation's events")

    def test_no_statement_of_a_call_reads_every_event(self):
        self.grow(20)
        self.call()
        _, _, ran = self.measured(self.call)
        conn = joined(paths.db_path("g"))
        try:
            scans = {}
            for sql in dict.fromkeys(ran):
                if not re.match(r"\s*(SELECT|UPDATE|DELETE|WITH)\b", sql, re.I) or not re.search(r"\bevents\b", sql):
                    continue
                aliases = {"events"} | set(re.findall(r"\bevents\s+(?:AS\s+)?(?!WHERE|JOIN|ON|SET)([a-z]\w*)", sql))
                for row in conn.execute("EXPLAIN QUERY PLAN " + sql):
                    found = re.match(r"SCAN (\w+)", row[3])
                    if found and found.group(1) in aliases:
                        scans[" ".join(sql.split())[:160]] = row[3]
        finally:
            conn.close()
        self.assertEqual(scans, {}, "a statement of a call read every event (or every entry of an index on them)")

    def test_the_side_call_s_context_is_the_next_read_s(self):
        self.grow(5)
        self.call()
        side, = self.ask({"op": "context", "gatherer": "g", "properties": self.C, "events": self.events})
        read, = self.ask({"op": "rewrite", "gatherer": "g", "properties": self.C, "events": self.events})
        self.assertEqual([(e["type"], e.get("id"), e.get("text")) for e in side["context"]],
                         [(e["type"], e.get("id"), e.get("text")) for e in read["context"]])
        self.assertIsNone(side["read_id"])


class Writes(Policy):
    """A policy whose read writes: an item it makes, a row of its own table and a change to one it had -- as the
    proactive manager makes its guide and sections, adopts a build, stubs a step."""

    name = "writes"

    def __init__(self):
        self.reads = 0

    def init(self, conn):
        with conn:
            conn.execute("CREATE TABLE IF NOT EXISTS notes (n INTEGER PRIMARY KEY, what TEXT UNIQUE, seen INTEGER)")
            conn.execute("CREATE TABLE IF NOT EXISTS untouched (n INTEGER)")
            conn.execute("INSERT OR IGNORE INTO notes (what, seen) VALUES ('kept', 0)")

    def read(self, conn, read):
        self.reads += 1
        made = conn.make_item({"type": "ag", "name": "note", "text": f"read {self.reads}"}, self.tokenizer,
                              properties=read.properties, name="note")
        with conn:
            conn.execute("INSERT INTO notes (what, seen) VALUES (?, 1) ON CONFLICT (what) DO UPDATE SET seen = seen + 1",
                         (f"read {self.reads}",))
            conn.execute("UPDATE notes SET seen = seen + 1 WHERE what = 'kept'")
        rows = conn.rows(0, match=read.properties)
        seen = conn.execute("SELECT seen FROM notes WHERE what = 'kept'").fetchone()[0]
        made_text = conn.made_items([made])[made][1]["text"]
        items = [r.payload for r in rows] + [{"type": "ag", "name": "note", "text": f"{made_text}, kept seen {seen}"}]
        return Context(items, [Ref(row_id=r.row_id) for r in rows] + [Ref(made_id=made)])


class SideReadTest(Home):
    """The manager's `context_only` over a policy whose read writes: the context it would get, the file as it was."""

    def setUp(self):
        super().setUp()
        self.m = Manager(Writes())
        self.m.init("g", [EventType("message", (Property("channel", identifies=True),))])
        self.type_id = self.m.event_types("g")[0].id
        for n in range(3):
            self.m.insert("g", Event(self.type_id, {"n": n}, id=f"e{n}", properties={"channel": "c"}))

    def file(self):
        conn = joined(paths.db_path("g"))
        try:
            return {t: conn.execute(f"SELECT * FROM {t} ORDER BY 1").fetchall()
                    for t in ("events", "_made_items", "_reads", "notes", "untouched")}
        finally:
            conn.close()

    def test_what_the_read_writes_it_reads_and_the_file_never_has(self):
        before = self.file()
        copies = []
        closing = Overlay.close

        def close(overlay):                     # (the copies are the database service's: step 38.4 -- each seen as
            copies.extend(t for t in ("events", "_made_items", "_reads", "notes", "untouched")   # the side call ends)
                          if overlay.has_copy(t))
            return closing(overlay)
        Overlay.close = close
        try:
            events, sizes = self.m.context_only("g", 3, properties={"channel": "c"})
        finally:
            Overlay.close = closing
        self.assertEqual([e.get("payload") for e in events[:3]], [{"n": 0}, {"n": 1}, {"n": 2}])
        self.assertEqual(events[-1], {"type": "ag", "name": "note", "text": "read 1, kept seen 1"})
        self.assertEqual(self.file(), before)                                   # nothing of it written
        self.assertEqual(sorted(copies), ["_made_items", "notes"])              # the tables written, alone
        self.assertGreater(sizes["sent_tokens"], 0)                             # the made item's size, read back
        events, _ = self.m.context_only("g", 3, properties={"channel": "c"})    # a side call's copies: its own
        self.assertEqual(events[-1]["text"], "read 2, kept seen 1")
        self.assertEqual(self.file(), before)


class OverlayTest(Home):
    def setUp(self):
        super().setUp()
        self.path = os.path.join(self.tmp.name, "o.db")
        conn = real_connect(self.path)
        conn.execute("PRAGMA journal_mode=WAL")
        conn.executescript("""
            CREATE TABLE t (n INTEGER PRIMARY KEY, k TEXT UNIQUE, v INTEGER);
            CREATE INDEX t_v ON t (v);
            CREATE TABLE log (what TEXT);
            INSERT INTO t (k, v) VALUES ('a', 1), ('b', 2);
            CREATE TRIGGER t_logged AFTER INSERT ON t BEGIN INSERT INTO log VALUES ('added ' || NEW.k); END;
            CREATE VIEW tv AS SELECT k FROM t;
        """)
        conn.commit()
        self.conn = conn                                 # open, as the manager's own is: the -wal kept
        self.o = Overlay(self.path)

    def tearDown(self):
        self.o.close()
        self.conn.close()
        super().tearDown()

    def file(self):
        return (self.conn.execute("SELECT * FROM t ORDER BY n").fetchall(),
                self.conn.execute("SELECT * FROM log").fetchall())

    def test_writes_go_to_copies_and_are_read_back(self):
        before = self.file()
        with self.o:
            self.o.execute("INSERT INTO t (k, v) VALUES ('c', 3) ON CONFLICT (k) DO NOTHING")
            self.o.execute("INSERT INTO t (k, v) VALUES ('a', 9) ON CONFLICT (k) DO UPDATE SET v = excluded.v")
            self.o.executemany("UPDATE t SET v = v + ? WHERE k = ?", iter([(10, "b"), (20, "c")]))
        self.o.execute("DELETE FROM t WHERE k = 'a'")
        self.assertEqual(self.o.execute("SELECT k, v FROM t ORDER BY n").fetchall(), [("b", 12), ("c", 23)])
        self.assertEqual(self.o.execute("SELECT * FROM log").fetchall(), [("added c",)])   # its trigger, on its copy
        self.assertEqual(self.o.execute("SELECT k FROM tv").fetchall(), [("a",), ("b",)])  # a view: the file's
        self.assertEqual(self.file(), before)
        self.assertTrue(self.o.has_copy("t") and self.o.has_copy("log"))
        self.assertIn("t_v", [n for (n,) in self.o.execute("SELECT name FROM temp.sqlite_master WHERE type = 'index'")])

    def test_it_reads_what_other_connections_write(self):
        self.o.execute("UPDATE t SET v = 0 WHERE k = 'a'")             # t copied: its rows as they were then
        self.conn.execute("INSERT INTO log VALUES ('other')")
        self.conn.commit()
        self.assertEqual(self.o.execute("SELECT * FROM log").fetchall(), [("other",)])

    def test_a_copy_rolled_back_with_its_transaction_is_made_again(self):
        try:
            with self.o:
                self.o.execute("UPDATE t SET v = 5 WHERE k = 'a'")       # t copied, then the transaction begun
                self.o.execute("INSERT INTO log VALUES ('first')")      # log copied within it
                raise RuntimeError
        except RuntimeError:
            pass
        self.assertEqual((self.o.has_copy("t"), self.o.has_copy("log")), (True, False))
        self.assertEqual(self.o.execute("SELECT v FROM t WHERE k = 'a'").fetchone(), (1,))   # the write undone
        self.o.execute("INSERT INTO log VALUES ('again')")
        self.assertEqual(self.o.execute("SELECT * FROM log").fetchall(), [("again",)])
        self.assertEqual(self.file()[1], [])

    def test_what_cannot_be_copied_is_refused(self):
        for sql in ("INSERT INTO main.t (k) VALUES ('x')", "CREATE TABLE u (n)", "DROP TABLE log"):
            with self.assertRaises(sqlite3.DatabaseError, msg=sql):
                self.o.execute(sql)
        self.assertEqual(self.file()[0], [(1, "a", 1), (2, "b", 2)])

    def test_the_copies_go_with_the_connection(self):
        self.o.execute("INSERT INTO log VALUES ('x')")
        self.o.close()
        self.o = Overlay(self.path)
        self.assertEqual(self.o.execute("SELECT * FROM log").fetchall(), [])


class RowsOnceTest(Home):
    """`rows`' rule, by either of its ways: an event id once, at its first row among those of its type that pass."""

    def setUp(self):
        super().setUp()
        self.m = Manager(Writes())
        self.m.init("g", [EventType("a", (Property("channel", identifies=True),)),
                          EventType("b", (Property("channel", identifies=True),))])
        self.a, self.b = (t.id for t in self.m.event_types("g"))

    def put(self, type_id, event_id, channel):
        return self.m.insert("g", Event(type_id, {"id": event_id, "in": channel}, id=event_id,
                                        properties={"channel": channel}))

    def payloads(self, after=0, types=None, match=None):
        return [r.payload for r in store.rows(self.m._conn("g"), after, types, match=match)]

    def test_by_the_conversation_and_without_one(self):
        self.put(self.a, "x", None)                 # 1: the pool's
        self.put(self.a, "x", "c")                  # 2: the conversation's copy of it
        self.put(self.a, "y", "d")                  # 3
        self.put(self.a, "y", "c")                  # 4: first stored in another conversation
        self.put(self.b, "x", "e")                  # 5: another type's event, the same id
        self.put(self.b, "z", None)                 # 6: the pool's, of the other type ...
        self.put(self.a, "z", "c")                  # 7: ... and the conversation's own, the same id
        both = [self.a, self.b]
        self.assertEqual(self.payloads(0, both, {"channel": "c"}),
                         [{"id": "x", "in": None}, {"id": "y", "in": "c"}, {"id": "z", "in": None}, {"id": "z", "in": "c"}])
        self.assertEqual(self.payloads(1, both, {"channel": "c"}),                              # x first at row 1
                         [{"id": "y", "in": "c"}, {"id": "z", "in": None}, {"id": "z", "in": "c"}])
        self.assertEqual(self.payloads(0, [self.a]), [{"id": "x", "in": None}, {"id": "y", "in": "d"},
                                                      {"id": "z", "in": "c"}])
        self.assertEqual(self.payloads(0, both)[:3], [{"id": "x", "in": None}, {"id": "y", "in": "d"},
                                                      {"id": "x", "in": "e"}])
        self.assertEqual(self.payloads(3, both), [{"id": "x", "in": "e"}, {"id": "z", "in": None},   # y first at 3
                                                  {"id": "z", "in": "c"}])
        self.assertEqual(self.payloads(0, [self.b]), [{"id": "x", "in": "e"}, {"id": "z", "in": None}])



if __name__ == "__main__":
    unittest.main()
