"""Return a registered move over the former authority's configured connection."""

import time
from typing import Any

from lighthouse.core import home as homes
from lighthouse.core.db import server_move, write_gate
from lighthouse.core.machines import move_link, remote
from lighthouse.utils import rpc

from . import server, server_clients


# A move's state as the machines service reads it too (lighthouse/core/machines/server_moves.py): named here as before.
from lighthouse.core.machines.server_moves import (  # noqa: E402,F401
    RETURN_FILE, _peer, forward_plan, call_authority as _call_authority, link_status as status,
)


def _check_forward(home: str, folder: str, forward: dict[str, Any]) -> dict[str, Any]:
    pair = forward["former"]["move_link"]
    peer, anchor = pair["peer"], pair["anchor"]
    move_link.check_plan(folder, pair, forward)
    if (peer["home"], peer["folder"], peer["copy"]) != (home, folder, homes.home_id(home)):
        raise ValueError("the configured link reaches a different authority")
    row = remote.move_roster(folder)["instances"].get(anchor["copy"])
    if not row or row.get("move_link") != pair or row["copy"] != anchor["copy"]:
        raise ValueError("the former authority is no longer registered on this link")
    return pair


def _draft(home: str, folder: str, forward: dict[str, Any], pair: dict[str, Any]) -> dict[str, Any]:
    phase, epoch = write_gate.read_state(folder)
    old = write_gate.client_plan(folder)
    if (phase, epoch) == ("open", forward["move"]):
        plan = server_clients.draft(home, folder, pair["anchor"]["copy"], epoch)
        return dict(plan, return_link=pair, destination=pair["anchor"]["folder"])
    if (phase, epoch) in (("paused", old.get("move")), ("fenced", old.get("move"))) and (
            old.get("return_link") == pair and old.get("prior") == forward["move"]):
        return old
    raise ValueError("the connected server is held by a different move")


def _paused(folder: str, plan: dict[str, Any]) -> dict[str, Any]:
    move = plan["move"]
    if write_gate.read_state(folder) == ("fenced", move):
        saved = move_link._read(folder, server_clients.FROZEN)
        if saved.get("move") == move:
            return {"positions": saved["positions"], "fenced": True}
        with write_gate.connect(folder, socket=write_gate.export_socket(folder)) as source:
            if source.call("target", {"move": move}) != plan["destination_copy"]:
                raise ValueError("the current fence names a different replica")
            return {"positions": source.call("checkpoints", {"move": move}), "fenced": True}
    with write_gate.connect(folder) as source:
        source.call("require_copy", {"copy": plan["destination_copy"], "folder": folder})
        if not source.call("pause", {"move": move, "wait": 15})["drained"]:
            source.call("resume", {"move": move})
            raise TimeoutError("source writes did not drain before the switch deadline")
        return {"positions": source.call("checkpoints", {"move": move}), "fenced": False}


def on_authority(home: str, folder: str, action: str, args: dict[str, Any]) -> dict[str, Any]:
    """Fixed operations launched through the existing client-to-server command transport."""
    forward = args["forward"]
    with server._switch_lock(folder):
        pair = _check_forward(home, folder, forward)
        if action == "return-resume-if-paused":
            plan = args["plan"]
            move = plan["move"]
            if write_gate.read_state(folder) != ("paused", move):
                return {"resumed": False}
            if (plan != write_gate.client_plan(folder) or plan.get("return_link") != pair
                    or plan.get("prior") != forward["move"] or "acknowledged" not in plan):
                raise ValueError("the paused return does not match the reserved move")
            move_link.check_plan(folder, pair, plan)
            with write_gate.connect(folder) as source:
                source.call("resume", {"move": move})
            return {"resumed": True}
        expected = _draft(home, folder, forward, pair)
        if action == "return-draft":
            return expected
        if action == "return-status":
            return {"plan": expected, "phase": write_gate.read_state(folder)[0]}
        plan = args["plan"]
        if action == "return-stage":
            # The source independently checks the roster before accepting what was staged on the client.
            base = {key: value for key, value in plan.items() if key not in ("former", "acknowledged")}
            if "acknowledged" in expected:
                if expected != plan:
                    raise ValueError("a different return move is already prepared")
                return {}
            expected["move"] = plan["move"]
            if expected != base or plan["former"] != server_clients._linked_former(plan, pair):
                raise ValueError("the return plan no longer matches the current authority or registered replicas")
            move_link.stage(folder, pair, plan, dialing=False)
            server_clients.reserve(folder, plan)
            return {}
        if "acknowledged" not in expected or expected != plan:
            raise ValueError("the return move must be reserved before switching")
        move_link.check_plan(folder, pair, plan)
        move = plan["move"]
        if action == "return-pause":
            return _paused(folder, plan)
        if action == "return-abort":
            with write_gate.connect(folder) as source:
                phase, epoch = write_gate.read_state(folder)
                if (phase, epoch) == ("paused", move):
                    source.call("resume", {"move": move})
                elif (phase, epoch) == ("open", plan["prior"]):
                    source.call("cancel_client", {"move": move})
                else:
                    raise ValueError("only a prepared move before fencing can be canceled")
            return {}
        if action == "return-fence":
            if write_gate.read_state(folder) != ("fenced", move):
                with write_gate.connect(folder) as source:
                    source.call("fence", {"move": move, "destination": plan["destination_copy"],
                                          "positions": args["positions"]})
            frozen = _paused(folder, plan)["positions"]
            write_gate.save_json(folder, server_clients.FROZEN, {"move": move, "positions": frozen})
            return {"positions": frozen}
        if action == "return-finish":
            if plan.get("complete"):
                return {}
            if write_gate.read_state(folder) != ("fenced", move):
                raise ValueError("the former server is not fenced for this return")
            server_clients.finish_source(folder, plan, _paused(folder, plan)["positions"])
            return {}
        raise ValueError(f"unknown configured return action {action}")


def switch(folder: str, forward: dict[str, Any]) -> None:
    with server._switch_lock(folder):
        saved = move_link._read(folder, RETURN_FILE)
        if saved.get("prior") == forward["move"] and saved.get("complete"):
            return
        pair = forward["former"]["move_link"]
        anchor = pair["anchor"]
        server.move_step("Preparing the route to this client")
        plan = _call_authority(forward, "draft")
        if "acknowledged" not in plan:
            plan = server_clients._stage(anchor["home"], folder, plan)
            _call_authority(forward, "stage", plan=plan)
        if plan.get("complete"):
            write_gate.save_json(folder, RETURN_FILE, plan)
            return
        with server._data_supervisor(folder) as (supervisor, _):
            move_link.ensure(folder, supervisor, pair)
        if write_gate.read_state(folder) != ("open", plan["move"]):
            move_link.check_plan(folder, pair, plan)
            remote.check_replica_routes(folder, plan["move"], plan["acknowledged"])
            try:
                server.move_step("Pausing source writes and syncing the final changes")
                frozen = _call_authority(forward, "pause", plan=plan)
                if not frozen["fenced"]:
                    deadline = time.monotonic() + 15.0
                    while not server_move.caught_up(folder, frozen["positions"]):
                        if time.monotonic() >= deadline:
                            raise TimeoutError("the local replica did not catch up before the switch deadline")
                        time.sleep(0.1)
                    _call_authority(forward, "fence", plan=plan, positions=frozen["positions"])
            except (OSError, ValueError, rpc.Error, server.ServerError) as exc:
                try:
                    recovery = _call_authority(forward, "resume-if-paused", plan=plan)
                except (OSError, ValueError, rpc.Error, server.ServerError) as recovery_error:
                    raise server.ServerError(
                        f"{exc}. Could not confirm recovery of source writes ({recovery_error}). "
                        "After the link reconnects, check Move server → This client. If writes are paused, "
                        "choose Resume source writes or run lighthouse server abort-switch this-client. "
                        "If the source is fenced, retry the same switch."
                    ) from exc
                if recovery["resumed"]:
                    raise server.ServerError(f"{exc}. Source writes resumed.") from exc
                raise
        server.move_step("Starting the data server on this client")
        server_clients.on_client(anchor["home"], "promote", plan)
        server.move_step("Reconnecting the former server")
        _call_authority(forward, "finish", plan=plan)
        write_gate.save_json(folder, RETURN_FILE, dict(plan, complete=True))


def abort(folder: str, forward: dict[str, Any]) -> None:
    with server._switch_lock(folder):
        plan = _call_authority(forward, "draft")
        _call_authority(forward, "abort", plan=plan)
