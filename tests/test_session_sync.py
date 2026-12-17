"""A session can be created, read and changed while its data server is offline."""
from contextlib import closing, ExitStack, nullcontext
import json
import shutil
import sqlite3
import tempfile
import threading
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest import mock

import _suite_home  # noqa: F401
from test_db_copy_service import CopyBed, _wait, homes
from test_db_service import start_service
from lighthouse.agents.execution.runtime import agents, instances, registry, run_tokens, session_sync
from lighthouse.agents.model.errors import Refused
from lighthouse.agents.service import callers
from lighthouse.core.db.client import UpstreamDown
from lighthouse.utils import run_token


class LocalSession(CopyBed):
    def make_databases(self):
        super().make_databases()
        conn = self.there("agents/agents.db")
        conn.execute("DROP TABLE sessions")
        conn.execute(agents.SCHEMA)
        self.there("agents/context.db").execute("DROP TABLE _builds")

    def own_copy(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        for key in ("HOME", "LIGHTHOUSE"):
            stack.enter_context(mock.patch.object(homes, key, self.home))
        stack.enter_context(mock.patch.object(agents, "own_instance", "vm1"))

    def test_existing_registration_restarts_offline_but_recovery_cannot_adopt_or_recreate(self):
        self.own_copy()
        me, recovering = instances.start(self.home)
        self.assertIsNone(recovering)
        self.assertTrue(_wait(lambda: instances.get(me) is not None))
        self.stop_server()
        with mock.patch.object(agents, "own_instance", None):
            with mock.patch.object(instances, "register", side_effect=AssertionError("attempted to register again")):
                same, proof = instances.start(self.home)
            self.assertEqual(same, me)
            self.assertEqual(agents.own_instance, me)
            with self.assertRaises(UpstreamDown):
                instances.refresh(self.home, proof)
        from lighthouse.core.db import copy
        copy.mark(self.data, self.server, "replacement")
        with self.assertRaises(instances.RegistrationChanged):
            instances.start(self.home)
        copy.mark(self.data, self.server, "vm1")
        remote = self.there("agents/agents.db")
        remote.execute("DELETE FROM instances WHERE id=?", (me,))
        self.proc = start_service(self.server)
        with self.assertRaises(instances.RegistrationChanged):
            instances.refresh(self.home, proof)
        self.assertIsNone(remote.execute("SELECT id FROM instances WHERE id=?", (me,)).fetchone())
        self.assertTrue(_wait(lambda: instances.get(me) is None))
        with self.assertRaises(instances.RegistrationChanged):
            instances.start(self.home)

    def test_revisions_and_deletion_are_enforced_at_authority(self):
        self.own_copy()
        fake = SimpleNamespace(_changed=lambda *args: None)
        sid = registry.Sessions.create(fake, "g", self.tmp, harness="codex").id
        file = session_sync.path(self.home)
        creation = session_sync.rows(file, sid)[sid]
        self.assertTrue(_wait(lambda: not session_sync.publish(self.home, file, sid) and not session_sync.rows(file, sid)))
        self.stop_server()
        self.assertEqual(agents.change(sid, kept=1).kept, 1)
        old = session_sync.rows(file, sid)[sid]
        self.assertEqual(agents.change(sid, kept=0).kept, 0)
        self.assertEqual(agents.get(sid).kept, 0)
        self.proc = start_service(self.server)
        session_sync.publish(self.home, file, sid)
        session_sync._upload(self.home, {**old, "sync_revision": 2})
        remote = self.there("agents/agents.db")
        self.assertEqual(remote.execute("SELECT kept,sync_revision FROM sessions WHERE session_id=?", (sid,)).fetchone(), (0, 3))
        remote.execute("DELETE FROM sessions WHERE session_id=?", (sid,))
        for row, revision in ((old, 2), (creation, 1)):
            with self.assertRaises(sqlite3.IntegrityError):
                session_sync._upload(self.home, {**row, "sync_revision": revision})
        self.assertIsNone(remote.execute("SELECT session_id FROM sessions WHERE session_id=?", (sid,)).fetchone())

    def test_retirement_survives_disconnect_and_replay_leaves_newer_run_authorized(self):
        self.own_copy()
        fake = SimpleNamespace(_changed=lambda *args: None, _row=agents.get, set_fields=agents.change,
                               listed=agents.get)
        sid = registry.Sessions.create(fake, "g", self.tmp, harness="codex").id
        file = session_sync.path(self.home)
        session_sync.publish(self.home, file, sid)
        token = run_tokens.mint_for_runner(sid)
        self.assertTrue(_wait(lambda: run_tokens.agent_of(token) == sid))
        self.assertTrue(callers.run_of(sid, token).proven)
        self.stop_server()
        agents.change(sid, kept=1)
        fresh_runner = registry.Runner(fake, sid)
        self.assertIsNone(fresh_runner.run_token)
        self.assertEqual(fresh_runner.stop().kept, 0)
        self.assertEqual(session_sync.retirements(self.home, sid), {sid: {run_token.hashed(token)}})
        self.assertIsNone(run_tokens.agent_of(token))
        for credential in (token, None, run_tokens.LOCAL_ONLY + run_token.mint()):
            with self.assertRaises(Refused):
                callers.run_of(sid, credential)
        self.proc = start_service(self.server)
        with self.assertRaises(Refused):
            callers.run_of(sid, token)
        newer = run_tokens.mint_for_runner(sid)
        session_sync._publish_retirements(self.home, file)
        with self.assertRaises(Refused):
            callers.run_of(sid, token)
        self.assertTrue(callers.run_of(sid, newer).proven)

    def test_closing_a_pre_upgrade_run_fences_locally_without_guessing_the_server_hash(self):
        self.own_copy()
        fake = SimpleNamespace(_changed=lambda *args: None, _row=agents.get, set_fields=agents.change,
                               listed=agents.get)
        sid = registry.Sessions.create(fake, "g", self.tmp, harness="codex").id
        file = session_sync.path(self.home)
        session_sync.publish(self.home, file, sid)
        token = run_tokens.mint(sid)
        self.assertTrue(_wait(lambda: run_tokens.agent_of(token) == sid))
        self.stop_server()
        agents.change(sid, kept=1)
        self.assertEqual(registry.Runner(fake, sid).stop().kept, 0)
        self.assertEqual(session_sync.retirements(self.home, sid), {sid: {""}})
        self.proc = start_service(self.server)
        session_sync._publish_retirements(self.home, file)
        remote = self.there("agents/agents.db")
        self.assertEqual(remote.execute("SELECT hash FROM run_tokens WHERE agent=?", (sid,)).fetchone(),
                         (run_token.hashed(token),))
        with self.assertRaises(Refused):
            callers.run_of(sid, token)
        replacement = run_tokens.mint_for_runner(sid)
        self.assertTrue(callers.run_of(sid, replacement).proven)

    def test_run_authorization_requires_scope_after_real_replica_replacement(self):
        self.own_copy()
        fake = SimpleNamespace(_changed=lambda *args: None)
        actor = registry.Sessions.create(fake, "g", self.tmp, harness="codex").id
        legacy = registry.Sessions.create(fake, "g", self.tmp, harness="codex").id
        file = session_sync.path(self.home)
        for sid in (actor, legacy):
            session_sync.publish(self.home, file, sid)
        token = run_tokens.mint_for_runner(actor)
        self.assertTrue(callers.run_of(actor, token).proven)
        self.assertFalse(callers.run_of(legacy).proven)
        self.stop_server()
        Path(self.server, "copies.json").write_text(json.dumps({
            "copies": {"vm1": {"name": "vm", "machine": "vm", "scope": {"groups": ["other"]}}}
        }))
        self.proc = start_service(self.server)
        self.assertTrue(_wait(lambda: agents.get(actor) is None and agents.get(legacy) is None, 12))
        for sid, credential in ((actor, token), (legacy, None)):
            with self.assertRaisesRegex(Refused, "no confirmed scope"):
                callers.run_of(sid, credential)

    def test_follower_rebuilds_after_real_scope_reduction_and_replacement(self):
        from lighthouse.agents import db
        from lighthouse.agents.knowledge.state import follow
        from lighthouse.core.clients import log as log_client
        from lighthouse.core.db import copy

        self.own_copy()
        with closing(log_client.Client(homes.log_socket(self.home))) as client:
            log = homes.log_db(self.home)
            client.call("open", db=log)
            client.call("insert", db=log, events=[
                {"type": "group", "payload": {"group": group}, "properties": {"channel": group}}
                for group in ("g", "gone")
            ] + [
                {"type": "session_made", "payload": {"harness": "codex"}, "properties": {"channel": group}}
                for group in ("g", "gone")
            ], add_types=True)
        db.history_files("home")
        follower = follow.Follower()
        follower.catch_up()
        self.assertIsNotNone(follower.tracked("g"))
        self.assertIsNotNone(follower.tracked("gone"))
        self.stop_server()
        follower.save()
        self.assertTrue(follower._cache().is_file())
        restored = follow.Follower()
        restored.catch_up()
        self.assertIsNotNone(restored.tracked("gone"))
        old_inode = Path(log).stat().st_ino
        Path(self.server, "copies.json").write_text(json.dumps({
            "copies": {"vm1": {"name": "vm", "machine": "vm", "scope": {"groups": ["g"]}}}
        }))
        self.proc = start_service(self.server)
        self.assertTrue(_wait(lambda: Path(log).stat().st_ino != old_inode and
                             (copy.applied_position(log) or {}).get("channels") == ["g"], 25))
        self.assertIsNone(restored.current("", ["gone"], restored.at_row("")))
        restored.catch_up()
        restored.catch_up()
        self.assertIsNotNone(restored.tracked("g"))
        self.assertIsNone(restored.tracked("gone"))

    def test_private_membership_and_first_send_are_visible_offline(self):
        from lighthouse.agents.context import building, service
        from lighthouse.agents.context.ops import Ops
        from lighthouse.agents.context.store import connection, owner
        from lighthouse.agents.execution.runtime import actions
        from lighthouse.agents.organization import members
        from lighthouse.utils import rpc

        with building.at(self.home) as h, mock.patch.object(homes, "HOME", self.home):
            h.ensure()
            self.addCleanup(connection.release)
            self.stop_server()
            homes.run(self.home, make=True)
            server = rpc.serve(homes.context_socket(self.home), service.interface(), Ops(h.manager))
            try:
                with mock.patch.object(self.running.svc.up, "call", side_effect=AssertionError("foreground upstream call")):
                    members.start_record("g", {"type": "group", "id": "membership", "properties": {"channel": "c"},
                                               "payload": {"group": "self:c", "under": "g"}})
                    self.assertEqual(members.launch_group("c", "self:c"), "g")
                    with mock.patch.object(actions, "ENABLED", True):
                        actions.chat_sending("self:c", "c", "hello", 12.0, "send-id")
                    with closing(owner.readonly(owner.folder(self.home) / "current" / "log.db")) as log:
                        found = log.execute("SELECT t.name FROM events JOIN event_types t USING(event_type_id) "
                                            "WHERE p_channel='c' ORDER BY row_id").fetchall()
                    self.assertEqual(found, [("group",), ("chat_sending",)])
            finally:
                server.stop()

    def test_offline_creation_and_concurrent_change_during_replay(self):
        with ExitStack() as stack:
            for key in ("HOME", "LIGHTHOUSE"):
                stack.enter_context(mock.patch.object(homes, key, self.home))
            stack.enter_context(mock.patch.object(agents, "own_instance", "vm1"))
            self.stop_server()
            fake = SimpleNamespace(_changed=lambda *args: None)
            made = registry.Sessions.create(fake, "g", self.tmp, harness="codex")
            sid = made.id
            self.assertEqual(agents.instance_of(sid), "vm1")
            self.assertEqual(agents.get(sid).group, "g")
            self.assertEqual([s.id for s in agents.every()], [sid])
            file = session_sync.path(self.home)
            self.assertEqual(session_sync.rows(file, sid)[sid]["status"], "stopped")
            self.proc = start_service(self.server)
            entered, release = threading.Event(), threading.Event()
            self.addCleanup(release.set)
            original = session_sync._upload

            def uploading(root, row):
                through = original(root, row)
                entered.set()
                self.assertTrue(release.wait(5))
                return through

            with mock.patch.object(session_sync, "_upload", side_effect=uploading), \
                    mock.patch.object(session_sync, "_applied", return_value=None):
                worker = threading.Thread(target=session_sync.publish, args=(self.home, file, sid))
                worker.start()
                try:
                    self.assertTrue(entered.wait(15))
                    self.assertEqual(agents.change(sid, model="local-choice").model, "local-choice")
                finally:
                    release.set()
                    worker.join(15)
                self.assertFalse(worker.is_alive())
            self.assertIn(sid, session_sync.rows(file))  # server acknowledged, replica still behind

            def published():
                session_sync.publish(self.home, file, sid)
                return not session_sync.rows(file)
            with mock.patch.object(session_sync, "_upload", side_effect=AssertionError("duplicate upload")):
                self.assertTrue(_wait(published))
            self.assertEqual(agents.get(sid).model, "local-choice")
            server = self.there("agents/agents.db")
            self.assertEqual(server.execute("SELECT session_id,model,instance FROM sessions").fetchall(),
                             [(sid, "local-choice", "vm1")])


    def test_a_row_the_server_refuses_for_good_is_kept_refused_said_and_never_sent_again(self):
        """A change made while the server was away to an agent the server deleted meanwhile: refused for good, kept
        as refused with why, said once, never sent again, and the copy's other rows go on at their pace."""
        self.own_copy()
        fake = SimpleNamespace(_changed=lambda *args: None)
        gone = registry.Sessions.create(fake, "g", self.tmp, harness="codex").id
        file = session_sync.path(self.home)
        self.assertTrue(_wait(lambda: not session_sync.publish(self.home, file, gone)
                              and not session_sync.rows(file, gone)))
        self.stop_server()
        self.assertEqual(agents.change(gone, model="offline-choice").model, "offline-choice")
        made = registry.Sessions.create(fake, "g", self.tmp, harness="codex").id     # (made offline: uploaded later)
        self.there("agents/agents.db").execute("DELETE FROM sessions WHERE session_id=?", (gone,))
        self.proc = start_service(self.server)

        sent, said, stop = [], [], RecordingStop()
        original = session_sync._upload

        def upload(root, row):
            sent.append(row["session_id"])
            return original(root, row)

        def uploaded():
            return not session_sync.rows(file, made) and sent.count(gone) == 1 and len(stop.waits) >= 6

        with mock.patch.object(session_sync, "_upload", side_effect=upload):
            worker = threading.Thread(target=session_sync.run, args=(self.home, stop, said.append))
            worker.start()
            try:
                self.assertTrue(_wait(uploaded))
            finally:
                stop.set()
                worker.join(15)
        self.assertFalse(worker.is_alive())
        why = "it was deleted on the server meanwhile"
        self.assertEqual(session_sync.not_kept(self.home), {gone: why})
        self.assertEqual(sent.count(gone), 1)                       # never sent again
        self.assertEqual([line for line in said if gone in line],
                         [f"Session sync: session {gone} not kept on the server: {why}"])      # said once
        self.assertNotIn(4, stop.waits)                              # no round slowed for it
        self.assertEqual(session_sync.rows(file, gone), {})          # the copy shows the server's: none
        server = self.there("agents/agents.db")
        self.assertEqual(server.execute("SELECT session_id FROM sessions").fetchall(), [(made,)])
        with mock.patch.object(session_sync, "_upload", side_effect=AssertionError("sent again")):
            session_sync.flush(gone)                                 # nor does a flush send it


class RecordingStop(threading.Event):
    """A worker's stop that keeps each wait it was asked (how long a round waits before the next)."""

    def __init__(self):
        super().__init__()
        self.waits = []

    def wait(self, timeout=None):
        if timeout is not None:
            self.waits.append(timeout)
        return super().wait(timeout)


class RoundsWait(unittest.TestCase):
    def test_the_server_not_reached_slows_the_round_and_one_rows_own_error_does_not(self):
        folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, folder, True)
        rows = {"a": {}, "b": {}}

        def publish(root, file, sid):
            if sid == "a":
                raise failure[0]

        for failure, slowed in (([UpstreamDown("not reached")], True), ([sqlite3.OperationalError("its own")], False)):
            stop, said = RecordingStop(), []
            with mock.patch.object(session_sync, "path", return_value=Path(folder, "pending.db")), \
                    mock.patch.object(session_sync, "_publish_retirements"), \
                    mock.patch.object(session_sync, "rows", return_value=rows), \
                    mock.patch.object(session_sync, "publish", side_effect=publish):
                worker = threading.Thread(target=session_sync.run, args=(folder, stop, said.append))
                worker.start()
                self.assertTrue(_wait(lambda: len(stop.waits) >= 3))
                stop.set()
                worker.join(5)
            self.assertEqual(set(stop.waits[:3]), {4} if slowed else {0.5})
            self.assertEqual(len(said), 1)                           # said once while it lasts


class SessionOfNotKept(unittest.TestCase):
    def test_a_session_says_what_the_server_did_not_keep_only_where_it_refused(self):
        from lighthouse.agents.knowledge.agents.agents import session_of
        from lighthouse.agents.model.agent import Agent, Listed
        listed = Listed(agent=Agent(id="a1", group="g", harness="claude", cwd="/w", permission_mode="auto",
                                    created_at="2026-12-14T00:00:00+00:00"))
        self.assertNotIn("not_kept", session_of(listed))
        self.assertEqual(session_of(listed, None, "its group was changed on the server meanwhile")["not_kept"],
                         "its group was changed on the server meanwhile")


class DataMadeACopyLater(unittest.TestCase):
    def test_pending_rows_are_uploaded_once_the_data_becomes_a_copy(self):
        """The worker started on an instance whose data was no copy yet (a standby's data made a moved server's copy
        afterwards): a session made there once it is one is uploaded, not left until the agent service restarts."""
        folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, folder, True)
        file = Path(folder, "pending.db")
        # (a session is made on a copy only under its confirmed scope: session_sync.add)
        with mock.patch.object(session_sync.db, "reading", side_effect=lambda **_: nullcontext(object())), \
                mock.patch.object(session_sync.changes, "held", return_value={"scope": "whole", "seq": 0}):
            session_sync.add(file, {"session_id": "made-later", "group_name": "g"})
        copied, looked, uploaded, stop = threading.Event(), threading.Event(), threading.Event(), threading.Event()
        uncopied_looks = []

        def where(root):
            if copied.is_set():
                return file
            uncopied_looks.append(root)
            if len(uncopied_looks) >= 2:
                looked.set()
            return None

        def publish(root, at, sid):
            self.assertEqual((at, sid), (file, "made-later"))
            uploaded.set()
            stop.set()

        with mock.patch.object(session_sync, "path", side_effect=where), \
                mock.patch.object(session_sync, "publish", side_effect=publish), \
                mock.patch.object(session_sync, "UNCOPIED_WAIT", 0.01):
            worker = threading.Thread(target=session_sync.run, args=("/instance", stop, lambda line: None))
            worker.start()
            try:
                self.assertTrue(looked.wait(5))     # still running while the data is no copy
                self.assertFalse(uploaded.is_set())
                copied.set()
                self.assertTrue(uploaded.wait(5))
            finally:
                stop.set()
                worker.join(5)
        self.assertFalse(worker.is_alive())


if __name__ == "__main__":
    unittest.main()
