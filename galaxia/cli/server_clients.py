"""Planned promotion of a registered client's existing full database copy."""

import json
import os
import uuid
from contextlib import closing
from pathlib import Path
from typing import Any

from galaxia.core import home as homes, services
from galaxia.core.clients import supervisor as sv
from galaxia.core.db import client, copy, server_move, write_gate
from galaxia.utils import rpc
from galaxia.core.machines import endpoints, kinds, move_link, remote, runner, servers, service, store
from . import server, supervised

FROZEN = "server-client-frozen.json"


def build() -> str:
    from galaxia.core.machines import client

    checkout = servers.checkout()
    path = Path(checkout, client.COMMIT_FILE)
    revision = path.read_text(encoding="utf-8").strip() if path.exists() else servers.commit_of(checkout)
    if not revision:
        raise ValueError("the Galaxia build revision is unavailable")
    return revision


def former_address(home: str, plan: dict[str, Any]) -> dict[str, Any]:
    """The destination uses a machine it can reach to reconnect the former authority."""
    matches = [entry for entry in store.load(home)
               if entry["home"] == plan["source_home"] and not store.dialed(entry) and not store.instance(entry)]
    if len(matches) != 1:
        raise ValueError("configure one machine on the destination that reaches the current server's client home")
    address = matches[0]
    return {"name": plan["former_copy"], "machine": address["name"], "link": plan["former_copy"],
            "copy": plan["former_copy"], "home": address["home"], "reach": address["reach"],
            "code": plan["source_code"], "scope": "whole", "authority": True}


def _linked_former(plan: dict[str, Any], pair: dict[str, Any]) -> dict[str, Any]:
    side = pair["anchor"] if pair["anchor"]["copy"] == plan["former_copy"] else pair["peer"]
    return {"name": side["copy"], "machine": "Configured move link", "link": side["copy"],
            "copy": side["copy"], "home": side["home"], "reach": [], "code": side["code"],
            "scope": "whole", "authority": True, "move_link": pair}


def _new_pair(home: str, plan: dict[str, Any]) -> dict[str, Any]:
    target = plan["roster"]["instances"][plan["target"]]
    return {"id": plan["move"], "reach": target["reach"],
            "anchor": {"copy": plan["former_copy"], "home": plan["source_home"],
                       "folder": plan["source"], "code": plan["source_code"]},
            "peer": {"copy": plan["destination_copy"], "home": home,
                     "folder": plan["destination"], "code": target["code"]}}


def _stage(home: str, folder: str, plan: dict[str, Any]) -> dict[str, Any]:
    plan = dict(plan, destination=folder)
    pair = plan.get("return_link")

    def stage_routes() -> dict[str, Any]:
        return remote.stage_replica_routes(home, plan["move"], plan["source"], remote.move_replicas(plan),
                                           existing_copy=plan["destination_copy"], build=plan["build"],
                                           move_link_plan=plan if pair else None)

    if pair is None:
        try:
            plan["former"] = former_address(home, plan)
        except ValueError:
            pair = _new_pair(home, plan)
        else:
            staged = stage_routes()
            if plan["former"]["name"] in staged["problems"]:
                pair = _new_pair(home, plan)
            else:
                return _acknowledged(plan, staged)
    plan["former"] = _linked_former(plan, pair)
    move_link.stage(folder, pair, plan, dialing=pair["anchor"]["folder"] == folder)
    return _acknowledged(plan, stage_routes())


def _acknowledged(plan: dict[str, Any], staged: dict[str, Any]) -> dict[str, Any]:
    if staged["problems"]:
        raise ValueError("replica routes could not be staged: " + ", ".join(
            f"{name}: {why}" for name, why in staged["problems"].items()))
    return dict(plan, acknowledged=staged["replicas"])


def on_client(home: str, action: str, plan: dict[str, Any]) -> dict[str, Any]:
    """Run beside the registered client, keeping the client supervisor alive."""
    if build() != plan["build"]:
        raise ValueError("update the source and destination to the same Galaxia build before moving")
    folder = os.path.realpath(homes.data(home))
    if action.startswith("return-"):
        from . import server_link_return

        return server_link_return.on_authority(home, folder, action, plan)
    if folder == home or homes.home_id(home) != plan["destination_copy"]:
        raise ValueError("the destination is a different Galaxia client")
    move = plan["move"]
    if action == "stage":
        if not sv.running(home):
            raise ValueError("start the destination client before preparing the move")
        return _stage(home, folder, plan)
    if folder != plan["destination"]:
        raise ValueError("the prepared move belongs to a different data folder")
    if action not in ("positions", "promote"):
        raise ValueError(f"unknown client move action {action}")
    remote.check_replica_routes(folder, move, plan["acknowledged"])
    pair = plan["former"].get("move_link")
    if pair:
        move_link.check_plan(folder, pair, plan)
    if action == "positions":
        return copy.standby_positions(folder)
    paths = move_link.sockets(folder, pair) if pair else None
    if write_gate.read_state(folder) != ("open", move):
        export = paths["handoff"] if paths else write_gate.upstream_export_socket(folder)
        with write_gate.connect(folder, socket=export) as source:
            if source.call("target", {"move": move}) != plan["destination_copy"]:
                raise ValueError("the old authority is fenced for a different destination")
            if not server_move.caught_up(folder, source.call("checkpoints", {"move": move})):
                raise ValueError("the destination copy has not applied the frozen positions")
            # Normal replicas run their copy under the client. A former authority
            # already runs it in its data supervisor. Stop only the copy process.
            for owner in (home, folder):
                if sv.running(owner):
                    with closing(sv.connect(owner)) as client:
                        services.stop(copy.declared(), client)
            former = plan["former"]
            server_move.promote(source, folder, move, former=(former["copy"], former["home"]))
    endpoints.release_outgoing_data(folder, paths)
    # The old replica link can still be open until the former writer
    # finishes the handoff. Its listener will only unlink its own inode.
    for path in (homes.upstream_db_socket(folder), homes.upstream_log_socket(folder)):
        Path(path).unlink(missing_ok=True)
    remote.install_replica_routes(folder, move, replace=True)
    if not server.ensure(folder):
        raise server.ServerError("the promoted client's data supervisor did not start")
    return {"destination": folder}


def _call(target: dict[str, Any], action: str, plan: dict[str, Any]) -> dict[str, Any]:
    operation = remote.Remote(plan["source"])
    transport = kinds.transport_of(target["reach"])
    command = (
        "import json,sys\n"
        "from galaxia.cli import server, server_clients\n"
        "from galaxia.core.machines import remote\n"
        "from galaxia.utils import rpc\n"
        "try:\n"
        "    answer = server_clients.on_client(sys.argv[1],sys.argv[2],json.loads(sys.argv[3]))\n"
        "except (OSError, ValueError, server.ServerError, remote.RemoteError, rpc.Error) as exc:\n"
        "    answer = {'error': str(exc)}\n"
        "print(json.dumps(answer))"
    )
    result = operation._script(transport, 'set -eu\ncd "$1"\n.venv/bin/python -c "$2" "$3" "$4" "$5"\n',
                               [target["code"], command, target["home"], action, json.dumps(plan)],
                               min(5.0, runner.PROBE_WAIT) if action == "positions" else servers.START_WAIT)
    answer = remote._json_line(result) if result.ok else None
    if answer is None:
        raise server.ServerError(f"the destination could not {action}: {servers._said(result)}")
    if "error" in answer:
        raise server.ServerError(f"the destination could not {action}: {answer['error']}")
    return answer


def _plan_for(folder: str, name: str) -> dict[str, Any]:
    plan = write_gate.client_plan(folder)
    if not plan or plan["target"] != name:
        raise server.ServerError("prepare this client's move first")
    phase, move = write_gate.read_state(folder)
    if (phase, move) != ("open", plan["prior"]) and not (
            phase in ("paused", "fenced") and move == plan["move"]):
        raise server.ServerError("the move belongs to a previous authority")
    return plan


def draft(home: str, folder: str, name: str, prior: str) -> dict[str, Any]:
    roster = remote.move_roster(folder)
    target = roster["instances"].get(name) or {}
    target_copy = target.get("copy")
    if not isinstance(target_copy, str) or roster["copies"].get(target_copy, {}).get("scope") != "whole":
        raise server.ServerError("the destination must be a registered client with a full copy")
    registrations = list(roster["instances"].values())
    direct = [entry for entry in registrations if not entry.get("move_link")]
    copies = roster["copies"]
    links = {entry["name"]: entry for entry in roster["links"]}
    if (len(registrations) != len(copies) or len(direct) != len(links)
            or any(not isinstance(entry.get("copy"), str) for entry in registrations)
            or {entry["copy"] for entry in registrations} != set(copies)
            or {entry["link"] for entry in direct} != set(links)
            or any(entry["scope"] != copies[entry["copy"]]["scope"] for entry in registrations)
            or any((entry["home"], entry["reach"]) != (links[entry["link"]]["home"], links[entry["link"]]["reach"])
                   for entry in direct)):
        raise server.ServerError("every registered replica must have a route before moving")
    old = write_gate.client_plan(folder)
    if old and old.get("prior") == prior and old.get("roster") == roster:
        if old["target"] != name:
            raise server.ServerError("another client's move is already prepared")
        return old
    return {"move": uuid.uuid4().hex, "target": name, "prior": prior, "source": folder, "source_home": home,
            "source_code": servers.checkout(), "destination_copy": target["copy"],
            "former_copy": homes.home_id(home), "roster": roster, "build": build()}


def reserve(folder: str, plan: dict[str, Any]) -> None:
    with write_gate.connect(folder) as source:
        source.call("prepare_client", {"plan": plan})


def prepare(home: str, folder: str, name: str) -> None:
    home = os.path.realpath(home)
    with server._switch_lock(folder):
        if home == folder or os.path.realpath(homes.data(home)) != folder:
            raise server.ServerError("prepare the move from a client on the current server's machine")
        phase, prior = write_gate.read_state(folder)
        if phase != "open" or not homes.is_server(folder):
            raise server.ServerError("the current server is held by another move")
        plan = draft(home, folder, name, prior)
        target = plan["roster"]["instances"][name]
        existing = target.get("move_link")
        if "acknowledged" in plan:
            return
        if existing:
            plan = dict(plan, return_link=existing, destination=existing["peer"]["folder"])
        server.move_step("Preparing connections from the selected client to its replicas")
        plan = _call(target, "stage", plan)
        pair = plan["former"].get("move_link")
        if pair:
            if pair != (existing or _new_pair(target["home"], plan)):
                raise server.ServerError("the destination acknowledged a different configured link")
            try:
                move_link.stage(folder, pair, plan, dialing=True)
                with server._data_supervisor(folder) as (supervisor, _):
                    move_link.ensure(folder, supervisor, pair)
                reserve(folder, plan)
            except Exception:
                if not existing and write_gate.client_plan(folder).get("move") != plan["move"]:
                    move_link.discard(folder, pair)
                raise
        else:
            reserve(folder, plan)


def status(folder: str, name: str) -> dict[str, Any]:
    plan = _plan_for(folder, name)
    phase, move = write_gate.read_state(folder)
    if (phase, move) == ("fenced", plan["move"]):
        return {"ready": not plan.get("complete"), "can_resume": False}
    if plan["roster"] != remote.move_roster(folder):
        raise server.ServerError("the registered replicas changed. Prepare this move again.")
    positions = _call(plan["roster"]["instances"][name], "positions", plan)
    return {"ready": positions.keys() == set(copy.FILES) and all(positions.values()),
            "copy_progress": server_move.copy_progress(positions), "can_resume": (phase, move) == ("paused", plan["move"]), "can_cancel": phase == "open"}


def switch(folder: str, name: str) -> None:
    with server._switch_lock(folder):
        plan = _plan_for(folder, name)
        if plan.get("complete"):
            return
        target = plan["roster"]["instances"][name]
        move = plan["move"]
        if homes.is_server(folder):
            pair = plan["former"].get("move_link")
            if pair:
                if not server.ensure(folder):
                    raise server.ServerError("the fenced data server could not restart for this switch")
                with server._data_supervisor(folder) as (supervisor, _):
                    move_link.ensure(folder, supervisor, pair)
            try:
                saved = json.loads(Path(folder, FROZEN).read_text(encoding="utf-8"))
            except FileNotFoundError:
                saved = {}
            if saved.get("move") == move and write_gate.read_state(folder) == ("fenced", move):
                positions = saved["positions"]
            else:
                if pair and write_gate.read_state(folder)[0] == "open":
                    _call(target, "positions", plan)
                server.move_step("Pausing source writes and syncing the final changes")
                with write_gate.connect(folder) as source:
                    positions = server_move.fence_source(source, target["copy"], folder, move,
                                                         lambda: _call(target, "positions", plan))
                write_gate.save_json(folder, FROZEN, {"move": move, "positions": positions})
            server.move_step("Starting the data server on the selected client")
            _call(target, "promote", plan)
        else:
            positions = {}
        server.move_step("Reconnecting the former server")
        finish_source(folder, plan, positions)


def finish_source(folder: str, plan: dict[str, Any], positions: dict[str, Any]) -> None:
    """Restart the old authority as the registered replica of the replacement."""
    move = plan["move"]
    if homes.is_server(folder):
        pair = plan["former"].get("move_link")
        paths = move_link.sockets(folder, pair) if pair else endpoints.data_socket_paths(folder)
        with server._data_supervisor(folder) as (supervisor, _):
            if not client.wait_for(paths["control"], write_gate.HOLD):
                raise server.ServerError("the new authority has not reconnected the former source")
            for job in [service.server_declared(), supervised.router_declared(), *reversed(supervised.server_declared())]:
                services.stop(job, supervisor)
            with write_gate.connect(folder, socket=paths["control"]) as replacement:
                server_move.reuse_as_copy(folder, replacement, plan["destination"], plan["former"]["copy"],
                                          move, positions)
    if not server.ensure_moved_source(folder):
        raise server.ServerError("the former source's copy could not start")
    write_gate.save_json(folder, write_gate.CLIENT_PLAN, dict(plan, complete=True))


def abort(folder: str, name: str) -> bool:
    """Release a pause or cancel a preparation before fencing."""
    with server._switch_lock(folder):
        plan = _plan_for(folder, name)
        with write_gate.connect(folder) as source:
            if write_gate.read_state(folder) == ("paused", plan["move"]):
                source.call("resume", {"move": plan["move"]})
                return True
            source.call("cancel_client", {"move": plan["move"]})
        pair = plan["former"].get("move_link")
        if pair and pair["id"] == plan["move"]:
            move_link.discard(folder, pair)
        return False
