"""A session can be created, read and changed while its data server is offline."""
from contextlib import closing, ExitStack, nullcontext
import threading
from types import SimpleNamespace
from unittest import mock

import _suite_home  # noqa: F401
from test_db_copy_service import CopyBed, _wait, homes
from test_db_service import start_service
from galaxia.agents.execution.runtime import agents, registry, session_sync


class LocalSession(CopyBed):
    def make_databases(self):
        super().make_databases()
        conn = self.there("agents/agents.db")
        conn.execute("DROP TABLE sessions")
        conn.execute(agents.SCHEMA)
        self.there("agents/context.db").execute("DROP TABLE _builds")

    def test_private_membership_and_first_send_are_visible_offline(self):
        from galaxia.agents.context import building, service
        from galaxia.agents.context.ops import Ops
        from galaxia.agents.context.store import connection, owner
        from galaxia.agents.execution.runtime import actions
        from galaxia.agents.organization import members
        from galaxia.utils import rpc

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
            for key in ("HOME", "GALAXIA"):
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
                    mock.patch.object(session_sync.db, "reading", side_effect=lambda **_: nullcontext(None)):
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
