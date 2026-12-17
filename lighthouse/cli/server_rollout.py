"""Update a data server promoted from a standby before restarting this replica."""

import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import time
from typing import Any

from lighthouse.core import home as homes, restarts
from lighthouse.core.db import copy, write_gate
from lighthouse.core.machines import endpoints, kinds, remote, runner
from lighthouse.utils import rpc

PROBE_WAIT = 20
UPDATE_WAIT = 2700
READY_WAIT = 60


class RolloutError(Exception):
    pass


def _destination(home: str) -> dict[str, Any] | None:
    if not homes.copied(home):
        return None
    folder = homes.data(home)
    route = endpoints.data_route(folder)
    phase, epoch = write_gate.read_state(folder)
    role = copy.role(folder)
    if not route or phase != "fenced" or not role or role["copy"] != f"former-{epoch}":
        return None
    row = next((r for r in remote.kept(folder).values() if r.get("standby") and r.get("copy") == epoch), None)
    if not row or not row.get("reach"):
        raise RolloutError("the moved data server's configured connection is missing")
    return {**row, "source": folder, "folder": role["server"], "epoch": epoch}


def _command(destination, action, *args):
    # Load the bootstrap from the initiating installation, even when the
    # destination is still running a release without an update endpoint.
    source = Path(__file__).with_name("server_rollout_worker.py").read_text(encoding="utf-8")
    executor = ("import sys; source = sys.argv.pop(1); ns = {'__name__': 'server_rollout_worker'}; "
                "exec(source, ns); ns['main'](sys.argv[1:], source)")
    reach = destination["reach"]
    transport = kinds.transport_of(reach)
    python = reach[-2] if reach[-1] == "-" else reach[-1]
    return kinds.there(transport, [python, "-I", "-c", executor, source, action, destination["home"],
                                   destination["folder"], destination["code"], destination["epoch"], *args])


def _answer(result, *, upload=False):
    # A repeat request can be acknowledged before the server reads its archive.
    # Runner.stream then reports a broken pipe alongside the valid reply.
    answer = remote._json_line(result) if result.ok or upload and not result.timed_out else None
    if answer is None:
        raise RolloutError(result.said())
    if answer.get("error"):
        raise RolloutError(answer["error"])
    return answer


def _status(destination):
    return _answer(runner.Runner().run(_command(destination, "status"), timeout=PROBE_WAIT))


def plan(home, repo, target, parts):
    """Return the public preview and the trusted, locally configured destination."""
    try:
        destination = _destination(home)
        if destination is None:
            return None, None
        status = _status(destination)
        label = destination["machine"]
        item = {"machine": label, "commit": status["commit"], "state": "current", "restarts": [], "full": False}
        if status["applied"] != target or status["job"].get("state") in ("running", "failed"):
            if status["commit"] and subprocess.run(
                ["git", "-C", repo, "merge-base", "--is-ancestor", status["commit"], target],
                capture_output=True, timeout=10,
            ).returncode != 0:
                raise RolloutError(f"The target does not include the data server's commit {status['commit'][:8]}")
            # A commit copied by the old updater does not say which services it restarted.
            files = remote.files_between(repo, status["applied"], target)
            changed = restarts.restarts(files, parts) if files is not None else None
            item.update(state="update", restarts=[n for n in restarts.ON_SERVER if changed and n in changed["services"]],
                        full=changed is None or bool(changed["full"]))
        return item, destination
    except (OSError, rpc.Error, subprocess.TimeoutExpired, ValueError, RolloutError) as exc:
        return {"state": "blocked", "why": str(exc)}, None


def _upload(destination, repo, target, item):
    deleted = []
    if item["commit"]:
        command = ["git", "-C", repo, "diff", "--name-only", "--diff-filter=D", "--no-renames",
                   "-z", item["commit"], target]
        names = subprocess.check_output(command, timeout=60)
        deleted = [name for name in names.decode("utf-8", "surrogateescape").split("\0") if name]
    with tempfile.TemporaryFile() as archive:
        subprocess.run(["git", "-C", repo, "archive", "--format=tar.gz", target], stdout=archive, check=True)
        archive.seek(0)
        header = json.dumps(deleted).encode() + b"\n"

        def send(sink):
            sink.write(header)
            shutil.copyfileobj(archive, sink)

        command = _command(destination, "start", target, item["commit"], ",".join(item["restarts"]),
                           str(int(item["full"])))
        return _answer(runner.Runner().stream(command, send, timeout=90), upload=True)


def _wait_for_link(destination):
    control = endpoints.data_socket_paths(destination["source"])["control"]
    deadline = time.monotonic() + READY_WAIT
    while time.monotonic() < deadline:
        try:
            with rpc.Client(control, interface=write_gate.NAME, version="1.0", timeout=2, connect_wait=0.3) as link:
                status = link.call("status")
            if status["phase"] == "open" and status["move"] == destination["epoch"]:
                return
            raise RolloutError("the replica is connected to a different data server")
        except (OSError, rpc.Error):
            time.sleep(1)
    raise RolloutError("the updated data server is ready, but this replica's connection did not come back")


def apply(destination, repo, target, item, progress):
    from . import server

    with server._switch_lock(destination["source"]):
        _apply(destination, repo, target, item, progress)


def _apply(destination, repo, target, item, progress):
    if item["state"] == "update":
        progress("Sending the update request")
        lost_reply = None
        try:
            _upload(destination, repo, target, item)
        except (OSError, rpc.Error, RolloutError) as exc:
            # The transport may have lost the reply after the worker started.
            # Poll through a restart or brief loss of the management connection.
            lost_reply = exc
        deadline = time.monotonic() + UPDATE_WAIT
        last = ""
        while time.monotonic() < deadline:
            try:
                answer = _status(destination)
            except (OSError, rpc.Error, RolloutError):
                time.sleep(2)
                continue
            job = answer["job"]
            if job.get("target") != target:
                if lost_reply is not None:
                    raise lost_reply
                raise RolloutError("the remote update changed while waiting")
            if job.get("state") == "done" and answer["applied"] == target:
                break
            if job.get("state") == "done":
                raise RolloutError(f"the data server finished without confirming revision {target[:8]}")
            if job.get("state") != "running":
                raise RolloutError(job.get("detail") or "the data server update failed")
            if job["detail"] != last:
                last = job["detail"]
                progress(last)
            time.sleep(2)
        else:
            raise RolloutError("timed out waiting for the data server update") from lost_reply
    progress("Waiting for this replica to reconnect")
    _wait_for_link(destination)
    answer = _status(destination)
    if (answer["applied"] != target or answer["job"].get("state") != "done"
            or answer["job"].get("target") != target):
        raise RolloutError(f"the data server is no longer ready at revision {target[:8]}")
