"""Moved data server updates over a local stand-in for its command transport."""

from contextlib import closing
import io
import json
import os
from pathlib import Path
import shlex
import subprocess
import sys
import tarfile
import tempfile
import time
import unittest
from unittest.mock import Mock, patch

import _suite_home  # noqa: F401
from lighthouse.cli import server, server_rollout, server_rollout_worker, update
from lighthouse.core.clients import supervisor


class ServerRolloutTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name).resolve()
        home, data, code, source = (root / name for name in ("home", "data", "code", "source"))
        for path in (home, data / "run", code / ".venv/bin", source):
            path.mkdir(parents=True)
        (home / "data.json").write_text(json.dumps({"folder": str(data)}))
        (data / "role.json").write_text('{"role":"server"}')
        (data / "server-move.json").write_text('{"phase":"open","move":"epoch"}')
        (code / ".lighthouse-instance.json").write_text("{}")
        self.calls = root / "calls"
        for command in ("python", "lighthouse"):
            path = code / ".venv/bin" / command
            path.write_text(f'#!/bin/sh\nprintf "%s\\n" "$*" >> "{self.calls}"\n')
            path.chmod(0o755)
        self.destination = {"home": str(home), "folder": str(data), "code": str(code), "source": str(source),
                            "epoch": "epoch", "reach": [sys.executable], "machine": "test"}
        self.code = code
        self.data = data
        self.repo = root / "repo"
        self.repo.mkdir()
        self.git("init", "-q")
        (self.repo / "version").write_text("selected payload")
        (self.repo / "keep").write_text("another file")
        self.git("add", "version", "keep")
        self.git("-c", "user.name=Test", "-c", "user.email=test@example.test", "commit", "-qm", "target")
        self.sha = self.git("rev-parse", "HEAD")
        (self.repo / "version").write_text("uncommitted local changes")

    def git(self, *args):
        result = subprocess.run(["git", *args], cwd=self.repo, check=True, text=True, capture_output=True)
        return result.stdout.strip()

    def finished(self):
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            status = server_rollout._status(self.destination)
            if status["job"].get("state") in ("done", "failed"):
                return status
            time.sleep(0.05)
        self.fail("the detached worker did not finish")

    def request(self, **changes):
        return server_rollout._upload(self.destination, str(self.repo), self.sha,
                                      {"commit": "", "full": True, "restarts": [], **changes})

    def plan(self):
        return {"live": {"commit": "old"}, "target": {"commit": self.sha}, "_server_destination": self.destination,
                "server_update": {"state": "update"}}

    def test_promoted_server_updates_to_the_selected_commit_and_reports_ready(self):
        self.request()
        status = self.finished()
        self.assertEqual(status["job"]["state"], "done")
        self.assertEqual(status["applied"], self.sha)
        self.assertEqual((self.code / "version").read_text(), "selected payload")
        calls = self.calls.read_text().splitlines()
        self.assertIn("server stop --folder", calls[1])
        self.assertIn("server start --folder", calls[2])
        with patch.object(server_rollout, "_destination", return_value=self.destination):
            plan, _ = server_rollout.plan("test", str(self.repo), self.sha, None)
        self.assertEqual(plan["state"], "current")

    def test_update_installs_without_tarfile_filters(self):
        archive = self.data / "legacy.tar.gz"
        with tarfile.open(archive, "w:gz") as source:
            executable = tarfile.TarInfo("bin/command")
            executable.mode = 0o755
            executable.size = 3
            source.addfile(executable, io.BytesIO(b"run"))
        archive.with_suffix(".json").write_text("[]")
        with patch.dict(vars(tarfile)):
            vars(tarfile).pop("data_filter", None)
            server_rollout_worker.install(self.code, self.sha, archive)
        deployed = self.code / "bin/command"
        self.assertEqual(deployed.read_bytes(), b"run")
        self.assertEqual(deployed.stat().st_mode & 0o777, 0o755)
        self.assertEqual((self.code / ".lighthouse-commit").read_text().strip(), self.sha)

    def test_rejects_archive_before_modifying_the_checkout(self):
        original = self.code / "version"
        original.write_text("existing")
        (self.code / "redirect").symlink_to(self.data, target_is_directory=True)
        bad_entries = [tarfile.TarInfo(name) for name in ("../outside", "/outside", "redirect/outside")]
        hardlink = tarfile.TarInfo("hardlink")
        hardlink.type = tarfile.LNKTYPE
        hardlink.linkname = "version"
        fifo = tarfile.TarInfo("fifo")
        fifo.type = tarfile.FIFOTYPE
        for entry in [*bad_entries, hardlink, fifo]:
            with self.subTest(name=entry.name):
                archive = self.data / "invalid.tar.gz"
                with tarfile.open(archive, "w:gz") as source:
                    source.addfile(tarfile.TarInfo("version"))
                    source.addfile(entry)
                archive.with_suffix(".json").write_text("[]")
                with self.assertRaises(ValueError):
                    server_rollout_worker.install(self.code, self.sha, archive)
                self.assertEqual(original.read_text(), "existing")
                self.assertFalse((self.data / "outside").exists())

    def test_rejects_an_archive_link_outside_the_checkout_and_restores_files(self):
        original = self.code / "version"
        original.write_text("existing")
        archive = self.data / "linked.tar.gz"
        with tarfile.open(archive, "w:gz") as source:
            source.addfile(tarfile.TarInfo("version"))
            link = tarfile.TarInfo("redirect")
            link.type = tarfile.SYMTYPE
            link.linkname = "../data"
            source.addfile(link)
        archive.with_suffix(".json").write_text("[]")
        with self.assertRaisesRegex(ValueError, "leaves the checkout"):
            server_rollout_worker.install(self.code, self.sha, archive)
        self.assertEqual(original.read_text(), "existing")
        self.assertFalse((self.code / "redirect").is_symlink())
        self.assertFalse(self.calls.exists())

    def test_server_install_failure_does_not_report_ready(self):
        (self.code / "version").write_text("previous payload")
        installer = self.code / ".venv/bin/python"
        installer.write_text("#!/bin/sh\nexit 5\n")
        self.request()
        status = self.finished()
        self.assertEqual(status["job"]["state"], "failed")
        self.assertIn("exit status 5", status["job"]["detail"])
        self.assertIsNone(status["applied"])
        self.assertEqual((self.code / "version").read_text(), "previous payload")
        self.assertFalse(self.calls.exists())

    def test_the_deployed_tree_loses_files_removed_from_the_release(self):
        previous = self.sha
        self.request()
        self.assertEqual(self.finished()["applied"], previous)
        (self.repo / "version").unlink()
        self.git("add", "-u")
        self.git("-c", "user.name=Test", "-c", "user.email=test@example.test", "commit", "-qm", "remove file")
        self.sha = self.git("rev-parse", "HEAD")
        self.request(commit=previous, full=False, restarts=["log"])
        status = self.finished()
        self.assertEqual(status["applied"], self.sha, status["job"])
        self.assertFalse((self.code / "version").exists())
        self.assertIn("restart --log", self.calls.read_text())

    def test_server_that_moved_again_refuses_the_request(self):
        (self.data / "server-move.json").write_text('{"phase":"fenced","move":"another"}')
        with self.assertRaisesRegex(server_rollout.RolloutError, "moved again"):
            self.request()
        self.assertFalse(self.calls.exists())

    def test_concurrent_and_repeated_requests_share_one_update(self):
        first_target = self.sha
        alternate_target = "a" * 40
        release = self.data / "release"
        installer = self.code / ".venv/bin/python"
        installer.write_text(
            f'#!/bin/sh\nprintf "install\\n" >> "{self.calls}"\n'
            f'for i in $(seq 100); do test -f "{release}" && exit 0; sleep 0.1; done\nexit 1\n'
        )
        self.request()
        try:
            self.assertEqual(self.request()["job"]["target"], first_target)
            start_other = server_rollout._command(self.destination, "start", alternate_target, "", "", "1")
            with self.assertRaisesRegex(server_rollout.RolloutError, "another server update"):
                server_rollout._answer(server_rollout.runner.Runner().run(start_other, timeout=5))
        finally:
            release.touch()
        self.assertEqual(self.finished()["applied"], first_target)
        self.assertEqual(self.request()["applied"], first_target)
        self.assertEqual(self.calls.read_text().splitlines().count("install"), 1)

    def test_job_restarts_the_real_log_service_before_reporting_ready(self):
        source = str(Path(server.__file__).resolve().parents[2])
        command = self.code / ".venv/bin/lighthouse"
        command.write_text(f"#!/bin/sh\nexport PYTHONPATH={shlex.quote(source)}\n"
                           f'exec {shlex.quote(sys.executable)} -m lighthouse.cli "$@"\n')
        env = {key: val for key, val in os.environ.items() if not key.startswith(("LIGHTHOUSE_", "AG_"))}
        self.addCleanup(server.stop, str(self.data))
        first = subprocess.run([str(command), "--home", str(self.data), "server", "start", "--folder", str(self.data)],
                               env=env, capture_output=True, text=True, timeout=30)
        self.assertEqual(first.returncode, 0, first.stderr)

        def processes():
            with closing(supervisor.connect(str(self.data))) as client:
                return {row["name"]: row["pid"] for row in client.list()}

        before = processes()
        self.request(full=False, restarts=["log"])
        state = self.finished()
        self.assertEqual(state["applied"], self.sha, state["job"])
        after = processes()
        self.assertNotEqual(after["log"], before["log"])
        self.assertEqual(after["router"], before["router"])

    def test_local_update_leaves_checkout_in_place_when_server_fails(self):
        run = Mock(repo=str(self.repo))
        with patch.object(server_rollout, "apply", side_effect=server_rollout.RolloutError("restart failed")):
            self.assertEqual(update._lighthouse(run, self.plan(), {}, True), 1)
        run.cmd.assert_not_called()
        run.gx.assert_not_called()
        run.prog.end.assert_called_once_with(
            "failed", "The data server update stopped: restart failed. Retry from Update."
        )

    def test_replica_waits_for_completion_and_reconnects(self):
        item = {"state": "update"}
        pending = {"job": {"target": self.sha, "state": "running", "detail": "Restarting"}}
        done = {"job": {"target": self.sha, "state": "done"}, "applied": self.sha}
        events = Mock()
        with patch.object(server_rollout, "_upload", events.request), \
                patch.object(server_rollout, "_status", side_effect=iter([pending, done, done])) as poll, \
                patch.object(server_rollout.time, "sleep"), \
                patch.object(server_rollout, "_wait_for_link", events.reconnect):
            server_rollout.apply(self.destination, str(self.repo), self.sha, item, events.progress)
        self.assertEqual(poll.call_count, 3)
        self.assertEqual([call[0] for call in events.mock_calls],
                         ["progress", "request", "progress", "progress", "reconnect"])

    def test_lost_request_reply_and_one_failed_probe_do_not_restart_the_job(self):
        done = {"job": {"target": self.sha, "state": "done"}, "applied": self.sha}
        with patch.object(server_rollout, "_upload", side_effect=OSError("reply lost")) as upload, \
                patch.object(server_rollout, "_status", side_effect=[OSError("reconnecting"), done, done]), \
                patch.object(server_rollout.time, "sleep"), \
                patch.object(server_rollout, "_wait_for_link") as reconnect:
            server_rollout.apply(self.destination, str(self.repo), self.sha, {"state": "update"}, Mock())
        upload.assert_called_once()
        reconnect.assert_called_once_with(self.destination)

    def test_mac_stays_put_when_the_server_never_becomes_ready(self):
        run = Mock(repo=str(self.repo))
        pending = {"job": {"target": self.sha, "state": "running", "detail": "Restarting"}}
        with patch.object(server_rollout, "_upload"), \
                patch.object(server_rollout, "_status", return_value=pending), \
                patch.object(server_rollout, "UPDATE_WAIT", 1), \
                patch.object(server_rollout.time, "monotonic", side_effect=[0, 0, 2]), \
                patch.object(server_rollout.time, "sleep"), \
                patch.object(server_rollout, "_wait_for_link") as reconnect:
            self.assertEqual(update._lighthouse(run, self.plan(), {}, True), 1)
        reconnect.assert_not_called()
        run.cmd.assert_not_called()
        run.gx.assert_not_called()
        self.assertIn("timed out", run.prog.end.call_args.args[1])

    def test_mac_stays_put_if_the_server_reports_the_wrong_revision(self):
        done = {"job": {"target": self.sha, "state": "done"}, "applied": self.sha}
        mismatch = dict(done, applied="a" * 40)
        for replies in ([mismatch], [done, mismatch]):
            with self.subTest(replies=replies):
                run = Mock(repo=str(self.repo))
                with patch.object(server_rollout, "_upload"), \
                        patch.object(server_rollout, "_status", side_effect=replies), \
                        patch.object(server_rollout, "_wait_for_link"):
                    self.assertEqual(update._lighthouse(run, self.plan(), {}, True), 1)
                run.cmd.assert_not_called()
                run.gx.assert_not_called()
                self.assertIn(self.sha[:8], run.prog.end.call_args.args[1])

    def test_mac_first_changes_after_the_server_is_ready_and_the_replica_reconnects(self):
        done = {"job": {"target": self.sha, "state": "done"}, "applied": self.sha}
        pending = {"job": {"target": self.sha, "state": "running", "detail": "Restarting"}}
        actions = Mock()
        actions.status.side_effect = [pending, done, done]
        actions.cmd.return_value = 0
        run = Mock(repo=str(self.repo), cmd=actions.cmd, gx=Mock(return_value=0))
        with patch.object(server_rollout, "_upload", actions.upload), \
                patch.object(server_rollout, "_status", actions.status), \
                patch.object(server_rollout.time, "sleep"), \
                patch.object(server_rollout, "_wait_for_link", actions.reconnect), \
                patch.object(update, "git", return_value=""):
            self.assertEqual(update._lighthouse(run, self.plan(), {}, True), 0)
        names = [call[0] for call in actions.mock_calls]
        self.assertEqual(names[:6], ["upload", "status", "status", "reconnect", "status", "cmd"])
