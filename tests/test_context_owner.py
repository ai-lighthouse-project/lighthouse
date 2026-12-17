"""Offline context and asynchronous projection through actual copy and server services."""
import json
import os
import sqlite3
from contextlib import closing
from unittest import mock

import _suite_home  # noqa: F401
from test_db_copy_service import CopyBed, start_service, _wait
from lighthouse.agents.context import building, service
from lighthouse.agents.context.ops import Ops
from lighthouse.agents.context.store import connection, owner
from lighthouse.agents.execution import handoff
from lighthouse.core import home as homes
from lighthouse.utils import rpc


class LocalContext(CopyBed):
    def make_databases(self):
        super().make_databases()
        with closing(sqlite3.connect(homes.context_db(self.server))) as conn:
            conn.execute("DROP TABLE _builds")

    def test_offline_rewrite_restart_upload_and_read_back(self):
        with building.at(self.home) as h, mock.patch.dict(os.environ, {
                "LIGHTHOUSE_LOG_SOCKET": homes.log_socket(self.home), "LIGHTHOUSE_DB_SOCKET": homes.db_socket(self.home)}):
            h.ensure()
            self.addCleanup(connection.release)
            ops = Ops(h.manager)
            self.stop_server()
            def rewrite(text):
                return ops.rewrite(group="g", properties={"channel": "c"},
                                   events=[{"type": "user_message", "payload": text, "id": text}])
            with mock.patch.object(self.running.svc.up, "call", side_effect=AssertionError("foreground upstream call")):
                first = rewrite("first")
                self.assertIn("first", [item.get("payload") for item in first["context"]], first)
                connection.release()
                second = rewrite("second")
                self.assertIn("first", [item.get("payload") for item in second["context"]], second)
                self.assertIn("second", [item.get("payload") for item in second["context"]], second)
                side = ops.context(group="g", properties={"channel":"c"}, events=[], latest_types=["user_message"])
                self.assertIn("second", [i.get("payload") for i in side["context"]], side)
                self.assertTrue(ops.measured(group="g", read_id=second["read_id"], tokens=77)["recorded"])
                self.assertEqual(ops.counted(group="g", properties={"channel":"c"}, counts={"first":123})["events"], 1)
                from lighthouse.agents.context.policies.proactive_context_manager import tables
                local = connection.connection("g")
                row = local.execute("SELECT row_id FROM events WHERE event_id='first'").fetchone()[0]
                build = tables.create_build(local, "c")
                tables.settle_build(local, build, "ready", through_row=row, open_from_row=row)
                with local:
                    local.execute("INSERT INTO tasks(channel_key,task_index,name,first_row,last_row) VALUES ('c',0,'one',?,?)",
                                  (row,row))
            self.proc = start_service(self.server)
            # An unrelated event has taken the row number the owner used offline.
            from lighthouse.core.log import log_client
            remote = log_client.connect(homes.log_socket(self.server))
            self.addCleanup(remote.rpc.close)
            remote.declare(db=homes.log_db(self.server), types=[{"name": "outside"}])
            remote.insert(db=homes.log_db(self.server), events=[{"type": "outside", "payload": "another client"}])
            owner.synchronize(self.home)
            src = self.there("agents/context.db")
            self.assertEqual(src.execute("SELECT real_tokens FROM _reads ORDER BY read_id").fetchall(), [(None,), (77,)])
            log = self.there("log.db")
            self.assertEqual(log.execute("SELECT count(*) FROM events WHERE event_id IN ('first','second')").fetchone()[0], 2)
            owner.synchronize(self.home)
            self.assertEqual(src.execute("SELECT count(*) FROM _reads").fetchone()[0], 2)
            self.assertEqual(log.execute("SELECT tokens FROM events WHERE event_id='first'").fetchone()[0], 123)
            remote_first = log.execute("SELECT row_id FROM events WHERE event_id='first'").fetchone()[0]
            self.assertEqual(src.execute("SELECT through_row FROM _builds WHERE channel_key='c'").fetchone()[0], remote_first)
            self.assertEqual(src.execute("SELECT first_row FROM tasks WHERE name='one'").fetchone()[0], remote_first)
            src.execute("ATTACH DATABASE ? AS log", (homes.log_db(self.server),))
            self.assertEqual(src.execute("SELECT event_id FROM _reads JOIN events USING(row_id) ORDER BY read_id").fetchall(),
                             [("first",), ("second",)])
            self.assertTrue(self.running.svc.copy_of(homes.log_db(self.home)).settle())
            owner.synchronize(self.home)
            remote.withdraw(db=homes.log_db(self.server), rows=[remote_first])
            self.assertTrue(self.running.svc.copy_of(homes.log_db(self.home)).settle())
            owner.synchronize(self.home)
            with closing(owner.connect(self.home)) as local:
                self.assertEqual(local.execute("SELECT event_id FROM events JOIN _withdrawn USING(row_id)").fetchall(), [("first",)])
                self.assertEqual(local.execute("SELECT count(*) FROM events WHERE payload_json=?", ('"another client"',)).fetchone()[0], 1)
                self.assertEqual(local.execute("SELECT count(*) FROM events WHERE event_id='first'").fetchone()[0], 1)

    def test_offline_chat_and_ordered_read_on_another_client(self):
        import fcntl
        import threading
        from pathlib import Path
        from lighthouse.agents.context.interface.store import Ref
        from lighthouse.agents.context.store import reads
        from lighthouse.agents.knowledge.history.events import events
        from lighthouse.agents.model.errors import NotFound
        from lighthouse.core.db import changes, copy
        from lighthouse.core.log import log_client

        # Start a second copy before any of the test events exist.
        with open(os.path.join(self.server, changes.COPIES_FILE), "w") as f:
            json.dump({"copies": {key: {"scope": "whole"} for key in ("vm1", "vm2")}}, f)
        peer = Path(self.tmp, "vm2")
        peer.mkdir()
        (peer / homes.DATA_FILE).write_text(json.dumps({"folder": "data"}))
        copy.mark(str(peer / "data"), self.server, "vm2")
        for target, upstream in ((homes.db_socket, homes.upstream_db_socket), (homes.log_socket, homes.upstream_log_socket)):
            link = Path(upstream(str(peer)))
            link.parent.mkdir(parents=True, exist_ok=True)
            link.symlink_to(target(self.server))
        other = copy.serve(str(peer), threading.Event(), wait_ready=30)
        self.addCleanup(other.stop)
        with building.at(str(peer)) as h:
            h.ensure()
            connection.connection("g")
            connection.release()

        with building.at(self.home) as h, mock.patch.object(homes, "HOME", self.home):
            h.ensure()
            self.addCleanup(connection.release)
            ops = Ops(h.manager)
            self.stop_server()
            props = {"channel": "c"}

            def insert(kind, key):
                return ops.insert(group="g", events=[{"type": kind, "id": key, "payload": key}], properties=props)["rows"][0]

            with mock.patch.object(self.running.svc.up, "call", side_effect=AssertionError("upstream in local read")):
                ops.insert(group="g", events=[{"type": "group", "payload": {"group": "g"}}], properties=props)
                first = insert("user_message", "question")
                cursor = events("g", "c", scoped=True).next
                with self.assertRaises(NotFound):
                    events("wrong-group", "c", scoped=True)
                seen = []
                notified = threading.Event()
                from lighthouse.agents.knowledge import feed
                hub = feed.Hub()

                def on_commit(group, channel, what, row):
                    if what == "events" and channel == "c":
                        seen.extend(e.row for e in events(group, channel, after=cursor, stored=True).events)
                        notified.set()

                hub.on_change = on_commit
                homes.run(self.home, make=True)
                server = rpc.serve(homes.context_socket(self.home), service.interface(), ops)
                follower = feed.ContextFollower(hub)
                try:
                    self.assertTrue(_wait(lambda: ops.hub.count() == 1))
                    second = insert("reply_part", "reply")
                    self.assertTrue(notified.wait(2), "an already-open watcher must wake on the local commit")
                finally:
                    follower.close()
                    server.stop()
                self.assertEqual(seen, [second])
                connection.release()
                self.assertEqual([e.row for e in events("g", "c", after=cursor, stored=True, scoped=True).events], [second])
                local = connection.connection("g")
                reads.record_read(local, props, [Ref(second), Ref(first), Ref(second)], manager="test", row_id=second)
                from lighthouse.agents.context.policies.proactive_context_manager import tables
                build = tables.create_build(local, "c")
                tables.settle_build(local, build, "ready", through_row=first, open_from_row=first + 1)
            self.proc = start_service(self.server)
            remote = log_client.connect(homes.log_socket(self.server))
            self.addCleanup(remote.rpc.close)
            remote.declare(db=homes.log_db(self.server), types=[{"name": "unrelated"}])
            # A server-origin event lands between this client's events, under different row numbers.
            with open(owner.folder(self.home) / "send.lock", "a") as busy:
                fcntl.flock(busy, fcntl.LOCK_EX)
                with mock.patch("lighthouse.core.log.sync.BATCH", 1):
                    server_log = self.there("log.db")
                    while not server_log.execute("SELECT 1 FROM events WHERE event_id='question'").fetchone():
                        self.assertGreater(owner._locked(self.home, "events.lock", owner.send_events), 0)
                remote.insert(db=homes.log_db(self.server), events=[{"type": "unrelated", "payload": "other"}])
                self.assertGreater(owner._locked(self.home, "events.lock", owner.send_events), 0)
            owner.synchronize(self.home)
            self.assertTrue(self.running.svc.copy_of(homes.log_db(self.home)).settle())
            owner.synchronize(self.home)
            self.assertEqual([e.row for e in events("g", "c", after=cursor, stored=True, scoped=True).events], [second])
            read_db = self.there("agents/context.db")
            self.assertEqual(read_db.execute("SELECT open_from_row-through_row FROM _builds WHERE channel_key='c'").fetchone(), (1,))
        for file in (homes.log_db, homes.context_db):
            self.assertTrue(other.svc.copy_of(file(str(peer))).settle())
        with building.at(str(peer)), mock.patch.object(homes, "HOME", str(peer)):
            owner.synchronize(str(peer))
            page = events("g", "c", stored=True, reads_after=0, scoped=True)
            replies = [e for e in page.events if e.type == "reply_part"]
            self.assertEqual(len(replies), 1)
            self.assertNotEqual(replies[0].row, second)
            with closing(owner.connect(str(peer))) as local:
                items = reads.read_items(local, page.reads[-1].id)
                self.assertEqual([local.execute("SELECT event_id FROM events WHERE row_id=?", (row,)).fetchone()[0]
                                  for row, _ in items], ["reply", "question", "reply"])

            # Counts are filled in after the immutable read is imported.
            central = self.there("agents/context.db")
            central.execute("UPDATE _reads SET real_tokens=57 WHERE manager='test'")
            self.assertTrue(other.svc.copy_of(homes.context_db(str(peer))).settle())
            owner.synchronize(str(peer))
            with closing(owner.connect(str(peer))) as local:
                self.assertEqual(local.execute("SELECT real_tokens FROM _reads WHERE manager='test'").fetchall(), [(57,)])

    def test_event_upload_while_remote_context_transaction_is_open(self):
        import threading
        from concurrent.futures import ThreadPoolExecutor
        from lighthouse.agents.knowledge.history.events import events
        with building.at(self.home) as h, mock.patch.object(homes, "HOME", self.home):
            h.ensure()
            self.addCleanup(connection.release)
            ops = Ops(h.manager)
            props = {"channel": "c"}
            ops.rewrite(group="g", properties=props, events=[{"type": "user_message", "payload": "one"}])
            owner._locked(self.home, "events.lock", owner.send_events)
            entered, finish = threading.Event(), threading.Event()
            project = owner.write_read

            def pause(*args, **kwargs):
                entered.set()  # The real server is inside BEGIN IMMEDIATE on the context database.
                if not finish.wait(12):
                    raise AssertionError("event upload was blocked behind the remote context transaction")
                return project(*args, **kwargs)

            with mock.patch.object(owner, "write_read", side_effect=pause), ThreadPoolExecutor(1) as pool:
                pending = pool.submit(owner._locked, self.home, "send.lock", owner.send_records)
                try:
                    self.assertTrue(entered.wait(5))
                    local = ops.insert(group="g", properties=props, events=[{"type": "reply_part", "payload": "new"}])
                    self.assertEqual(events("g", "c", types=["reply_part"]).events[0].row, local["rows"][0])
                    self.assertGreater(owner._locked(self.home, "events.lock", owner.send_events), 0)
                    server = self.there("log.db")
                    self.assertEqual(server.execute("SELECT count(*) FROM events WHERE payload_json=?", ('"new"',)).fetchone()[0], 1)
                finally:
                    finish.set()
                pending.result()

    def test_rewrite_reads_portable_harness_history_from_the_durable_log(self):
        with building.at(self.home) as h, mock.patch.dict(os.environ, {
                "LIGHTHOUSE_LOG_SOCKET": homes.log_socket(self.home), "LIGHTHOUSE_DB_SOCKET": homes.db_socket(self.home)}):
            h.ensure()
            self.addCleanup(connection.release)
            self.stop_server()
            props = {"channel": "c"}
            ops = Ops(h.manager)
            with mock.patch.object(self.running.svc.up, "call", side_effect=AssertionError("foreground upstream call")):
                first = ops.rewrite(group="g", properties=props, events=[
                    {"type": "user_message", "payload": "first", "id": "first", "text": "Earlier instruction."}])
                self.assertIn("first", [item.get("id") for item in first["context"]])
                old = [
                    {"type": "reply_part", "id": "part", "properties": {"answer_id": "reply"},
                     "payload": {"type": "agent_message", "text": "Earlier reply."}},
                    {"type": "reply_end", "id": "end", "properties": {"answer_id": "reply"}, "payload": {}},
                    {"type": "tool_output", "id": "result", "payload": "done", "text": "Stored tool result."},
                ]
                ops.insert(group="g", properties=props, events=old)
                homes.run(self.home, make=True)
                socket = homes.context_socket(self.home)
                class LostAck(Ops):
                    def insert(self, *args, **kwargs):
                        result = super().insert(*args, **kwargs)
                        if result["rows"][0] is not None:
                            raise rpc.Lost("the switch committed before the connection was lost")
                        return result

                server = rpc.serve(socket, service.interface(), LostAck(h.manager))
                self.addCleanup(server.stop)
                with mock.patch.object(homes, "lighthouse", return_value=self.home):
                    handoff.record_boundary("g", "c", "switch", None, "claude", "codex")
                    handoff.record_boundary("g", "c", "switch", None, "claude", "codex")
                connection.release()
                second = ops.rewrite(group="g", properties=props, events=[
                    {"type": "user_message", "payload": "second", "id": "second", "text": "Next question."}])
                side = ops.context(group="g", properties=props, events=[], latest_types=["user_message"])
                for result in (second, side):
                    items = result["context"]
                    portable = [item["text"] for item in items if item.get("name") == "Earlier conversation"]
                    self.assertEqual(portable, ["User: Earlier instruction.", "Earlier tool result: Stored tool result.",
                                                "Assistant: Earlier reply."], result)
                    self.assertNotIn("first", [item.get("id") for item in items])
                    self.assertIn("second", [item.get("id") for item in items])
                local = connection.connection("g")
                sizes = local.execute("SELECT sent_tokens FROM _reads WHERE read_id=?", (second["read_id"],))
                self.assertEqual(second["sent_tokens"], sizes.fetchone()[0])
                self.assertIsNone(side["read_id"])
                ordered = "SELECT event_id FROM events WHERE event_id IN ('result', 'switch') ORDER BY row_id"
                self.assertEqual(local.execute(ordered).fetchall(), [("result",), ("switch",)])
            self.proc = start_service(self.server)
            owner.synchronize(self.home)
            owner.synchronize(self.home)
            self.assertEqual(self.there("log.db").execute(ordered).fetchall(), [("result",), ("switch",)])

    def test_scope_change_removes_the_old_groups_history(self):
        from lighthouse.core.db import changes, copy
        from lighthouse.core.log import log_client
        remote = log_client.connect(homes.log_socket(self.server))
        self.addCleanup(remote.rpc.close)
        path = homes.log_db(self.server)
        remote.declare(db=path, types=[{"name": "note", "properties": [{"name": "channel"}]}])
        remote.insert(db=path, events=[{"type": "note", "properties": {"channel": "private"}, "payload": "secret"}])
        self.assertTrue(self.running.svc.copy_of(homes.log_db(self.home)).settle())
        pair = owner.seed(self.home)
        with closing(owner.readonly(pair / "log.db")) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM events").fetchone()[0], 1)
        with building.at(self.home) as h:
            h.ensure()
            self.addCleanup(connection.release)
            accepted = Ops(h.manager).rewrite(group="g", properties={"channel":"private"},
                                               events=[{"type":"user_message", "payload":"queued", "id":"queued"}])
            self.assertTrue(accepted["context"], accepted)
        with open(os.path.join(self.server, changes.COPIES_FILE), "w") as f:
            json.dump({"copies": {"vm1": {"scope": {"groups": []}}}}, f)
        for which in (homes.log_db, homes.context_db):
            replica = self.running.svc.copy_of(which(self.home))
            replica.want()
            self.assertTrue(_wait(lambda: (copy.applied_position(which(self.home)) or {}).get("scope", "whole") != "whole"))
        owner.seed(self.home)
        with closing(owner.readonly(pair / "log.db")) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM events").fetchone()[0], 0)
        with building.at(self.home):
            owner.synchronize(self.home)
        upstream = self.there("agents/context.db")
        self.assertEqual(upstream.execute("SELECT count(*) FROM _reads").fetchone()[0], 1)
        self.assertEqual(self.there("log.db").execute("SELECT count(*) FROM events WHERE event_id='queued'").fetchone()[0], 1)

    def test_worker_restarts_offline_and_drains_without_another_request(self):
        from context_lines import Service
        from lighthouse.agents.context import service
        from lighthouse.agents.protocols import context_client
        from lighthouse.utils import rpc

        def start():
            process = Service(self.home)
            self.addCleanup(process.stop)
            homes.run(self.home, make=True)
            sock = homes.context_socket(self.home)
            process._start([service.RUN, "--home", self.home, "--socket", sock, "--worker", "1"], "context.log")
            self.assertTrue(_wait(lambda: rpc.ping(sock, 0.5) is not None))
            client = context_client.connect(sock)
            self.addCleanup(client.rpc.close)
            return process, client

        self.stop_server()
        proc, ctx = start()
        result = ctx.rewrite(group="g", events=[{"type":"user_message","payload":"offline","id":"one"}],
                             properties={"channel":"owner"})
        self.assertIn("offline", [item.get("payload") for item in result["context"]], result)
        proc.stop()
        _, ctx = start()
        self.assertTrue(ctx.measured(group="g", read_id=result["read_id"], tokens=42)["recorded"])
        self.proc = start_service(self.server)
        upstream = self.there("agents/context.db")
        self.assertTrue(_wait(lambda: upstream.execute("SELECT real_tokens FROM _reads").fetchall() == [(42,)], seconds=20))
