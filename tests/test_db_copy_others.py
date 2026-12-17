"""A copy by group holds nothing of another group's (DESIGN.md, step 45; lighthouse/core/db/scope.py): the user's VM made an
instance of their server copying one group alone, 2026-12-10, where a copy of one group still carried every group's app
titles and folders, plain folders' names, grants and settings files. Here a server's databases hold group g's and group
other's things side by side -- the tree's nodes and items, grants, coordinators' and leads' rows, apps' own agents, the
groups' folders of before, shared settings, sessions, and in the log each group's channel's words and the list's events
with no channel -- and the copy of g's is read byte by byte: every word of other's is marked OTHER, and none is there;
g's all are. Then followed: g's agent put in a plain folder under other's root brings that folder (and not other's
root); a plain folder emptied of g's things goes at its next change; another group's rows written meanwhile never
come."""

import json
import os
import sqlite3
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import _suite_home  # noqa: E402,F401 - the suite's home, never the user's, before anything reads one
from lighthouse.core import home as homes  # noqa: E402
from lighthouse.core.clients import log as log_client  # noqa: E402

from test_db_copy_service import CopyBed, _wait  # noqa: E402

CH_G = "a0a0a0a0-0000-4000-8000-00000000000a"          # g's agent
CH_O = "b1b1b1b1-0000-4000-8000-0000000000bb"          # other's agent
CH_O2 = "b2b2b2b2-0000-4000-8000-0000000000cc"         # other's other agent
APP_G, APP_O = "notes:aaaa111122223333", "notes:bbbb444455556666"

LIGHTHOUSE = """
CREATE TABLE nodes (id TEXT PRIMARY KEY, kind TEXT NOT NULL, parent TEXT, name TEXT NOT NULL DEFAULT '', hidden TEXT,
    closed TEXT, at TEXT NOT NULL, changed REAL, grp TEXT, pos INTEGER);
CREATE TABLE items (item TEXT PRIMARY KEY, node TEXT NOT NULL, at TEXT NOT NULL);
CREATE TABLE groups (name TEXT PRIMARY KEY, title TEXT NOT NULL DEFAULT '', became TEXT);
CREATE TABLE grants (id INTEGER PRIMARY KEY, token_hash TEXT NOT NULL UNIQUE, app TEXT NOT NULL, act TEXT NOT NULL,
    asker TEXT NOT NULL, target TEXT NOT NULL, source TEXT NOT NULL, handed INTEGER, acked INTEGER NOT NULL DEFAULT 0,
    minted_at REAL NOT NULL, claimed_at REAL, used_at REAL, revoked_at REAL, why TEXT);
CREATE TABLE coordinator_over (agent TEXT PRIMARY KEY, over TEXT NOT NULL);
CREATE TABLE lead_folders (folder INTEGER PRIMARY KEY, lead TEXT NOT NULL, at TEXT NOT NULL);
CREATE TABLE lead_subagents (agent TEXT PRIMARY KEY, lead TEXT NOT NULL, at TEXT NOT NULL);
CREATE TABLE own_agents (agent TEXT PRIMARY KEY, app TEXT NOT NULL, instance TEXT NOT NULL);
CREATE TABLE gatherer_folders (id INTEGER PRIMARY KEY AUTOINCREMENT, parent INTEGER, name TEXT NOT NULL, at TEXT NOT NULL);
INSERT INTO groups (name, title) VALUES ('g', 'gs group'), ('other', 'OTHER-GROUP-TITLE');
INSERT INTO nodes (id, kind, parent, name, at, grp) VALUES
    ('folder:1', 'folder', NULL, 'g', '0', 'g'),
    ('folder:2', 'folder', NULL, 'OTHER-ROOT', '0', 'other'),
    ('folder:3', 'folder', 'folder:2', 'OTHER-PLAIN-FOLDER', '0', NULL),
    ('folder:4', 'folder', 'folder:1', 'gs plain folder', '0', NULL),
    ('folder:5', 'folder', 'folder:2', 'later plain folder', '0', NULL);
INSERT INTO items (item, node, at) VALUES ('a0a0a0a0-0000-4000-8000-00000000000a', 'folder:4', '0'),
    ('b1b1b1b1-0000-4000-8000-0000000000bb', 'folder:3', '0'), ('notes:aaaa111122223333', 'folder:1', '0'),
    ('notes:bbbb444455556666', 'folder:2', '0'), ('b2b2b2b2-0000-4000-8000-0000000000cc', 'folder:1', '0');
INSERT INTO grants (token_hash, app, act, asker, target, source, minted_at) VALUES
    ('gs-token-hash', 'lighthouse', 'tell_end', 'a0a0a0a0-0000-4000-8000-00000000000a',
     'a0a0a0a0-0000-4000-8000-00000000000a', 'call', 0),
    ('OTHER-TOKEN-HASH', 'lighthouse', 'tell_end', 'b1b1b1b1-0000-4000-8000-0000000000bb',
     'b2b2b2b2-0000-4000-8000-0000000000cc', 'call', 0),
    ('OTHER-CROSS-HASH', 'lighthouse', 'tell_end', 'a0a0a0a0-0000-4000-8000-00000000000a',
     'b1b1b1b1-0000-4000-8000-0000000000bb', 'call', 0);
INSERT INTO coordinator_over VALUES ('b1b1b1b1-0000-4000-8000-0000000000bb', 'folder:2');
INSERT INTO lead_folders VALUES (7, 'b1b1b1b1-0000-4000-8000-0000000000bb', '0');
INSERT INTO lead_subagents VALUES ('b2b2b2b2-0000-4000-8000-0000000000cc', 'b1b1b1b1-0000-4000-8000-0000000000bb', '0');
INSERT INTO own_agents VALUES ('b2b2b2b2-0000-4000-8000-0000000000cc', 'notes', 'bbbb444455556666'),
    ('a0a0a0a0-0000-4000-8000-00000000000a', 'notes', 'aaaa111122223333');
INSERT INTO gatherer_folders (parent, name, at) VALUES (NULL, 'OTHER-GATHERER-FOLDER', '0');
"""
AGENTS = """
ALTER TABLE sessions ADD COLUMN cwd TEXT;
CREATE TABLE shared_settings (name TEXT PRIMARY KEY, body TEXT NOT NULL, version INTEGER NOT NULL,
    written_at REAL NOT NULL, written_by TEXT NOT NULL);
CREATE TABLE instances (id TEXT PRIMARY KEY, name TEXT NOT NULL, home TEXT NOT NULL, machine TEXT NOT NULL,
    first_seen REAL NOT NULL, started_at REAL NOT NULL);
INSERT INTO sessions (session_id, group_name, cwd) VALUES ('a0a0a0a0-0000-4000-8000-00000000000a', 'g', '/w/gs-work'),
    ('b1b1b1b1-0000-4000-8000-0000000000bb', 'other', '/w/OTHER-WORK'),
    ('b2b2b2b2-0000-4000-8000-0000000000cc', 'other', '/w/OTHER-WORK2');
INSERT INTO shared_settings VALUES ('config', '{"start": {"harness": "claude"}}', 1, 0, 'i1'),
    ('group/g', '# gs settings', 1, 0, 'i1'), ('group/other', '# OTHER-SETTINGS-WORD', 1, 0, 'i1');
INSERT INTO instances VALUES ('i1', 'mac', '/h/mac', 'mac', 0, 0);
"""


class NothingOfAnotherGroup(CopyBed):
    SCOPE = {"groups": ["g"]}

    def make_databases(self):
        super().make_databases()
        for rel, sql in (("lighthouse.db", LIGHTHOUSE), ("agents/agents.db", AGENTS)):
            c = sqlite3.connect(os.path.join(self.server, rel))
            c.executescript(sql)
            c.commit()
            c.close()

    def setUp(self):
        super().setUp()
        lc = log_client.Client(homes.log_socket(self.server))            # (the server's own writes: followed)
        self.addCleanup(lc.close)
        log = os.path.join(self.server, "log.db")
        lc.call("open", db=log)
        lc.call("insert", db=log, add_types=True, events=[
            {"type": "group", "payload": {"group": "g"}, "properties": {"channel": CH_G}},
            {"type": "group", "payload": {"group": "other"}, "properties": {"channel": CH_O}},
            {"type": "title", "payload": {"title": "gs agent"}, "text": "gs agent", "properties": {"channel": CH_G}},
            {"type": "title", "payload": {"title": "OTHER-AGENT-NAME"}, "text": "OTHER-AGENT-NAME",
             "properties": {"channel": CH_O}},
            {"type": "user_message", "payload": {}, "text": "OTHER-CHANNEL-WORDS", "properties": {"channel": CH_O}},
            {"type": "user_message", "payload": {}, "text": "gs words", "properties": {"channel": CH_G}},
            {"type": "app_opened", "payload": {"instance": {"id": "aaaa111122223333", "gatherer": "g",
                                                            "title": "gs notes", "folder": "/w/gs-notes"}},
             "properties": {"app": "notes", "instance": "aaaa111122223333"}},
            {"type": "app_opened", "payload": {"instance": {"id": "bbbb444455556666", "gatherer": "other",
                                                            "title": "OTHER-APP-TITLE", "folder": "/w/OTHER-APP-FOLDER",
                                                            "data": {"folders": ["/w/OTHER-DATA-FOLDER"]}}},
             "properties": {"app": "notes", "instance": "bbbb444455556666"}},
            {"type": "app_closed", "payload": {"by": "OTHER-CLOSER"},
             "properties": {"app": "notes", "instance": "bbbb444455556666"}},
            {"type": "app_regrouped", "payload": {"group": "other", "was": "other", "by": "OTHER-MOVER"},
             "properties": {"app": "notes", "instance": "bbbb444455556666"}},
            {"type": "folder", "payload": {"id": "folder:4", "group": "g", "name": "gs plain folder"}},
            {"type": "folder", "payload": {"id": "folder:3", "group": "other", "name": "OTHER-PLAIN-FOLDER"}},
            {"type": "folder", "payload": {"id": "folder:3", "gone": "OTHER-GONE"}},
            {"type": "user_message", "payload": {}, "text": "the last, gs"}, ])
        lc.call("insert", db=log, add_types=True, events=[
            {"type": "user_message", "payload": {}, "text": "the last of g's", "properties": {"channel": CH_G}}])
        here = os.path.join(self.data, "log.db")

        def followed():
            c = sqlite3.connect(f"file:{here}?mode=ro", uri=True)
            try:
                return c.execute("SELECT count(*) FROM events WHERE text = 'the last of g''s'").fetchone()[0] == 1
            finally:
                c.close()
        self.assertTrue(_wait(followed, 20.0), "the log's events never followed")

    def said(self):
        """The server's database service's log and the copy service's, their ends."""
        out = []
        for folder in (self.server, self.home, self.data, os.path.join(self.home, "logs")):
            for f in sorted(os.listdir(folder)) if os.path.isdir(folder) else ():
                if f.endswith(".log") or f.startswith("service-"):
                    with open(os.path.join(folder, f), encoding="utf-8", errors="replace") as fh:
                        out.append(f"--- {f}\n" + fh.read()[-1500:])
        return "\n".join(out)

    def bytes_here(self):
        """Every file of the copy, its bytes (its WAL's with it), by its path."""
        out = {}
        for top, _dirs, files in os.walk(self.data):
            for f in files:
                if f.endswith((".db", ".db-wal")):
                    with open(os.path.join(top, f), "rb") as fh:
                        out[os.path.relpath(os.path.join(top, f), self.data)] = fh.read()
        return out

    def test_the_copy_holds_none_of_another_groups_words_ids_or_names_and_all_of_its_own(self):
        got = self.bytes_here()
        self.assertTrue({"log.db", "lighthouse.db", os.path.join("agents", "agents.db")} <= set(got), sorted(got))
        every = b"".join(got.values())
        for word in (b"OTHER", CH_O.encode(), CH_O2.encode(), b"bbbb444455556666"):
            where = [p for p, b in got.items() if word in b]
            self.assertEqual(where, [], f"{word!r} of another group's copied, in {where}: " + "; ".join(
                repr(b[max(0, b.find(word) - 60):b.find(word) + 60]) for p, b in got.items() if word in b))
        for word in (b"gs plain folder", b"gs notes", b"/w/gs-notes", b"gs settings", b"gs words", b"gs agent",
                     CH_G.encode(), b"aaaa111122223333", b"gs-token-hash", b"/w/gs-work", b'"harness": "claude"'):
            self.assertIn(word, every, f"{word!r} of g's not copied")

    def test_rows_by_table_here(self):
        g = self.here(read_only=True)
        self.assertEqual(sorted(r[0] for r in g.execute("SELECT id FROM nodes")), ["folder:1", "folder:4"])
        self.assertEqual(sorted(r[0] for r in g.execute("SELECT item FROM items")), sorted([CH_G, APP_G]))
        self.assertEqual([r[0] for r in g.execute("SELECT token_hash FROM grants")], ["gs-token-hash"])
        self.assertEqual([r[0] for r in g.execute("SELECT agent FROM own_agents")], [CH_G])
        for t in ("coordinator_over", "lead_folders", "lead_subagents", "gatherer_folders"):
            self.assertEqual(g.execute(f"SELECT count(*) FROM {t}").fetchone()[0], 0, t)
        a = self.here("agents/agents.db", read_only=True)
        self.assertEqual(sorted(r[0] for r in a.execute("SELECT name FROM shared_settings")), ["config", "group/g"])
        self.assertEqual(a.execute("SELECT count(*) FROM instances").fetchone()[0], 1)

    def test_a_plain_folder_gs_agent_is_put_in_comes_with_it_and_others_root_never(self):
        there = self.there()
        there.execute("UPDATE items SET node = 'folder:5' WHERE item = ?", (CH_G,))
        g = self.here(read_only=True)
        self.assertTrue(_wait(lambda: g.execute("SELECT node FROM items WHERE item = ?", (CH_G,)).fetchone()
                              == ("folder:5",), 10.0), self.said())
        self.assertEqual(g.execute("SELECT name, parent FROM nodes WHERE id = 'folder:5'").fetchone(),
                         ("later plain folder", "folder:2"))
        self.assertIsNone(g.execute("SELECT 1 FROM nodes WHERE id = 'folder:2'").fetchone(), "other's root, copied")
        # another group's things written meanwhile never come
        there.execute("INSERT INTO items (item, node, at) VALUES ('notes:OTHERLATER0000000', 'folder:2', '1')")
        there.execute("INSERT INTO grants (token_hash, app, act, asker, target, source, minted_at) VALUES "
                      "('OTHER-LATER-HASH', 'lighthouse', 'tell_end', ?, ?, 'call', 1)", (CH_O, CH_O))
        # a plain folder no longer holding anything of g's goes with its next change; g's own root, renamed, follows
        there.execute("UPDATE nodes SET name = 'emptied of gs' WHERE id = 'folder:4'")
        there.execute("UPDATE nodes SET name = 'g, renamed' WHERE id = 'folder:1'")
        self.assertTrue(_wait(lambda: g.execute("SELECT name FROM nodes WHERE id = 'folder:1'").fetchone()
                              == ("g, renamed",), 10.0), self.said())
        self.assertIsNone(g.execute("SELECT 1 FROM nodes WHERE id = 'folder:4'").fetchone())
        self.assertNotIn(b"OTHER", b"".join(self.bytes_here().values()))


if __name__ == "__main__":
    unittest.main()
