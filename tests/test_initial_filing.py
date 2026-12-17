"""The server's side of a copy's deferred folder placement (lighthouse/core/db/initial_filing.py's `place`, server.py's
`file_initial`): which replica a connection came through read by the mark its link bound it with, and the instance over
the copy found by the home the server's list registers for it -- its id need not be the copy's (a full client runs over
a replica made for another client, such as a standby's copy)."""
import os
import shutil
import socket
import sqlite3
import tempfile
import unittest
from contextlib import closing

import _suite_home  # noqa: F401
from lighthouse.core.db import initial_filing
from lighthouse.core.router import bound_socket

COPY = "c0" * 16
INSTANCE = "i1" * 16
HOME = "/remote/home"
CREATED = "2026-12-14T00:00:00Z"


def databases():
    """lighthouse.db as main, with agents.db as agency and log.db as history: what `place` is given, in memory."""
    conn = sqlite3.connect(":memory:")
    conn.execute("ATTACH DATABASE ':memory:' AS agency")
    conn.execute("ATTACH DATABASE ':memory:' AS history")
    conn.executescript("""
        CREATE TABLE main.nodes (id TEXT PRIMARY KEY, kind TEXT NOT NULL, parent TEXT, name TEXT NOT NULL DEFAULT '',
                                 hidden TEXT, closed TEXT, at TEXT NOT NULL, changed REAL, grp TEXT, pos INTEGER);
        CREATE TABLE main.items (item TEXT PRIMARY KEY, node TEXT NOT NULL, at TEXT NOT NULL);
        CREATE TABLE main.untie_pending (since TEXT NOT NULL);
        CREATE TABLE agency.instances (id TEXT PRIMARY KEY, name TEXT, home TEXT, machine TEXT, first_seen REAL,
                                       started_at REAL);
        CREATE TABLE agency.sessions (session_id TEXT PRIMARY KEY, instance TEXT, created_at TEXT, machine TEXT,
                                      started_as TEXT, group_name TEXT, role TEXT);
        CREATE TABLE history.event_types (event_type_id INTEGER PRIMARY KEY, name TEXT);
        CREATE TABLE history.events (row_id INTEGER PRIMARY KEY, p_channel TEXT, event_type_id INTEGER,
                                     payload_json TEXT);
        INSERT INTO main.nodes (id, kind, at) VALUES ('folder:1', 'folder', '2026-12-14');
    """)
    conn.execute("INSERT INTO agency.instances (id, name, home, machine) VALUES (?, 'vm', ?, 'host')", (INSTANCE, HOME))
    return conn


def roster(copy=COPY, home=HOME):
    return {"instances": {"vm": {"name": "vm", "copy": copy, "home": home, "machine": "link"}},
            "copies": {copy: {"scope": "whole"}}}


class Place(unittest.TestCase):
    def session(self, conn, instance=INSTANCE, actor="a1"):
        conn.execute("INSERT INTO agency.sessions VALUES (?, ?, ?, NULL, NULL, 'g', NULL)", (actor, instance, CREATED))

    def test_a_copy_whose_id_is_not_its_instances_files_that_instances_session(self):
        with closing(databases()) as conn:
            self.session(conn)
            self.assertEqual(initial_filing.place(conn, roster(), COPY, "a1", CREATED, "g", "folder:1"), "filed")
            self.assertEqual(conn.execute("SELECT item, node FROM main.items").fetchall(), [("a1", "folder:1")])
            self.assertEqual(initial_filing.place(conn, roster(), COPY, "a1", CREATED, "g", "folder:1"), "placed")

    def test_another_instances_session_is_declined(self):
        with closing(databases()) as conn:
            conn.execute("INSERT INTO agency.instances (id, home) VALUES ('other', '/elsewhere')")
            self.session(conn, instance="other")
            self.assertEqual(initial_filing.place(conn, roster(), COPY, "a1", CREATED, "g", "folder:1"), "declined")
            self.assertEqual(conn.execute("SELECT 1 FROM main.items").fetchall(), [])

    def test_no_instance_or_two_at_the_registered_home_is_declined(self):
        for extra in ((), (("twin", HOME),)):
            with self.subTest(extra=extra), closing(databases()) as conn:
                for row in extra:
                    conn.execute("INSERT INTO agency.instances (id, home) VALUES (?, ?)", row)
                self.session(conn)
                home = "/not/registered" if not extra else HOME
                self.assertEqual(initial_filing.place(conn, roster(home=home), COPY, "a1", CREATED, "g", "folder:1"),
                                 "declined")

    def test_a_session_not_uploaded_yet_waits(self):
        with closing(databases()) as conn:
            self.assertEqual(initial_filing.place(conn, roster(), COPY, "a1", CREATED, "g", "folder:1"), "waiting")


class ReplicaOfTheConnection(unittest.TestCase):
    """How server.py's `file_initial` tells the copy a connection came through: its link binds it with the copy's mark
    (bound_socket's `binding` gives the mark, `replica` the copy among those listed)."""

    def connected(self, mark):
        folder = tempfile.mkdtemp(prefix=bound_socket.PREFIX, dir="/tmp")
        self.addCleanup(shutil.rmtree, folder, True)
        listening = os.path.join(folder, "server.sock")
        server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.addCleanup(server.close)
        server.bind(listening)
        server.listen(1)
        client = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.addCleanup(client.close)
        client.bind(os.path.join(folder, mark))
        client.connect(listening)
        peer, _ = server.accept()
        self.addCleanup(peer.close)
        return peer

    def test_the_copys_mark_names_it_and_another_copys_does_not(self):
        peer = self.connected(bound_socket._mark(COPY, False))
        self.assertEqual(bound_socket.replica(bound_socket.binding(peer, COPY), [COPY]), COPY)
        self.assertIsNone(bound_socket.replica(bound_socket.binding(peer, "d1" * 16), ["d1" * 16]))


if __name__ == "__main__":
    unittest.main()
