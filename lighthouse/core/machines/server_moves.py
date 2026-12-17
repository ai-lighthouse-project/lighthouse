"""A server's move as the machines service and the command both read it: which side of a move a folder is, the plan a
move saved, whether it is ready, and the lock a switch holds -- state read from the write fence, the copies' roles and the
saved routes (lighthouse/core/db, lighthouse/core/machines), with the one call a status makes of the move's other side
(`call_client`: a fixed command run there through the machine's own transport, as the command's `on_client` answers it).

It is here, not in the command (lighthouse/cli/server.py, server_clients.py, server_link_return.py, which name these as
before), so the machines service reads a move without importing the command: the command starts and supervises the
agents' services, and the machines service must not be restarted for a change to those. What changes a move -- its
draft, stage, pause, fence, switch, finish and abort -- stays the command's. Every check here runs where it ran before,
in the process that calls it: nothing is handed to a caller, and no callable crosses a call."""
import contextlib
import json
import os
from typing import Any, Dict, Iterator, Optional

from lighthouse.core import home as homes

RETURN_DESTINATION = "this-client"
RETURN_FILE = "server-client-return.json"


class ServerError(Exception):
    pass


@contextlib.contextmanager
def _switch_lock(folder: str) -> Iterator[None]:
    import fcntl

    with open(os.path.join(folder, "server-switch.lock"), "a", encoding="utf-8") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise ServerError("a server switch or remote instance operation is already running") from None
        yield


def returned_source(folder: str) -> bool:
    """This fenced replica receives its authority's connection from the other machine."""
    from lighthouse.core.db import copy, write_gate
    from lighthouse.core.machines import endpoints

    role = copy.role(folder)
    if role is None:
        return False
    route = endpoints.return_route(folder)
    return bool(route and route["source"] == folder
                and (role["server"], role["copy"]) == (route["destination"], route["copy"])
                and write_gate.read_state(folder) == ("fenced", route["move"]))


def incoming_source(folder: str) -> bool:
    """The former authority keeps its data supervisor when its replica is re-routed again."""
    from lighthouse.core.db import copy, write_gate

    role = copy.role(folder)
    plan = write_gate.client_plan(folder)
    return bool(role and plan and plan.get("source") == folder and role["copy"] == plan.get("former_copy")
                and write_gate.read_state(folder) == ("fenced", plan["move"]))


def moved_source(folder: str) -> bool:
    """This local replica's log and database run in its own data supervisor."""
    from lighthouse.core.db import copy
    from lighthouse.core.machines import endpoints

    return incoming_source(folder) or returned_source(folder) or (os.path.isfile(os.path.join(folder, endpoints.DATA_ROUTE))
                                       and copy.role(folder) is not None)


def local_return_plan(folder: str) -> Optional[Dict[str, Any]]:
    """The saved plan for the local authority or its current forward-move replica."""
    from lighthouse.core.db import copy, write_gate
    from lighthouse.core.machines import endpoints

    plan = endpoints.return_route(folder)
    if plan is None or plan["destination"] != folder:
        return None
    phase, move = write_gate.read_state(folder)
    if (phase, move) == ("staged", plan["move"]):
        return plan
    if (phase, move) == ("open", plan["move"]) and homes.is_server(folder):
        return plan
    if (phase, move) != ("fenced", plan["prior"]) or plan.get("complete"):
        return None
    role = copy.role(folder)
    outgoing = endpoints.data_route(folder)
    if (role and outgoing and (role["server"], role["copy"]) == (plan["source"], f"former-{move}")
            and outgoing["machine"] == plan["link"]):
        return plan
    return None


def call_client(target: Dict[str, Any], action: str, plan: Dict[str, Any]) -> Dict[str, Any]:
    from lighthouse.core.machines import kinds, remote, runner, servers

    operation = remote.Remote(plan["source"])
    transport = kinds.transport_of(target["reach"])
    command = (
        "import json,sys\n"
        "from lighthouse.cli import server, server_clients\n"
        "from lighthouse.core.machines import remote\n"
        "from lighthouse.utils import rpc\n"
        "try:\n"
        "    answer = server_clients.on_client(sys.argv[1],sys.argv[2],json.loads(sys.argv[3]))\n"
        "except (OSError, ValueError, ServerError, remote.RemoteError, rpc.Error) as exc:\n"
        "    answer = {'error': str(exc)}\n"
        "print(json.dumps(answer))"
    )
    result = operation._script(transport, 'set -eu\ncd "$1"\n.venv/bin/python -c "$2" "$3" "$4" "$5"\n',
                               [target["code"], command, target["home"], action, json.dumps(plan)],
                               min(5.0, runner.PROBE_WAIT) if action == "positions" else servers.START_WAIT)
    answer = remote._json_line(result) if result.ok else None
    if answer is None:
        raise ServerError(f"the destination could not {action}: {servers._said(result)}")
    if "error" in answer:
        raise ServerError(f"the destination could not {action}: {answer['error']}")
    return answer


def plan_for(folder: str, name: str) -> Dict[str, Any]:
    from lighthouse.core.db import write_gate

    plan = write_gate.client_plan(folder)
    if not plan or plan["target"] != name:
        raise ServerError("prepare this client's move first")
    phase, move = write_gate.read_state(folder)
    if (phase, move) != ("open", plan["prior"]) and not (
            phase in ("paused", "fenced") and move == plan["move"]):
        raise ServerError("the move belongs to a previous authority")
    return plan


def client_status(folder: str, name: str) -> Dict[str, Any]:
    from lighthouse.core.db import copy, server_move, write_gate
    from lighthouse.core.machines import remote

    plan = plan_for(folder, name)
    phase, move = write_gate.read_state(folder)
    if (phase, move) == ("fenced", plan["move"]):
        return {"ready": not plan.get("complete"), "can_resume": False}
    if plan["roster"] != remote.move_roster(folder):
        raise ServerError("the registered replicas changed. Prepare this move again.")
    positions = call_client(plan["roster"]["instances"][name], "positions", plan)
    return {"ready": positions.keys() == set(copy.FILES) and all(positions.values()),
            "copy_progress": server_move.copy_progress(positions), "can_resume": (phase, move) == ("paused", plan["move"]), "can_cancel": phase == "open"}


def forward_plan(folder: str) -> Dict[str, Any]:
    from lighthouse.core.db import write_gate
    from lighthouse.core.machines import move_link

    plan = write_gate.client_plan(folder)
    pair = plan.get("former", {}).get("move_link")
    if plan.get("complete") and pair and pair["anchor"]["folder"] == folder:
        move_link.check_plan(folder, pair, plan)
        return plan
    return {}


def _peer(forward: Dict[str, Any]) -> Dict[str, Any]:
    return forward["roster"]["instances"][forward["target"]]


def call_authority(forward: Dict[str, Any], action: str, **args: Any) -> Dict[str, Any]:
    """A return's step `action` asked of the current authority, over the link this client holds to it."""
    return call_client(_peer(forward), "return-" + action, dict(
        source=forward["source"], build=forward["build"], forward=forward, **args))


def link_status(folder: str, forward: Dict[str, Any]) -> Dict[str, Any]:
    from lighthouse.core.db import copy, write_gate
    from lighthouse.core.machines import move_link
    from lighthouse.utils import rpc

    returned = move_link._read(folder, RETURN_FILE)
    if returned.get("prior") == forward["move"] and returned.get("complete"):
        return {"ready": False, "why": "This client already hosts the data server."}
    try:
        status = call_authority(forward, "status")
        plan = status["plan"]
        phase, move = write_gate.read_state(folder)
        ready = (phase, move) in (("staged", plan["move"]), ("open", plan["move"])) or (
            phase == "fenced" and move == forward["move"] and all(copy.standby_positions(folder).values()))
        return {"ready": ready, "why": "" if ready else "The local replica is still copying.",
                "can_resume": status["phase"] == "paused",
                "can_cancel": status["phase"] == "open" and "acknowledged" in plan}
    except (OSError, ValueError, rpc.Error, ServerError) as exc:
        return {"ready": False, "why": str(exc)}


def return_status(folder: str) -> Dict[str, Any]:
    """Whether a former source has a full replica and a live route for returning authority."""
    from lighthouse.core.db import changes, copy, server_move, write_gate
    from lighthouse.core.machines import endpoints
    from lighthouse.utils import rpc

    ready: Dict[str, Any] = {"ready": False, "can_resume": False, "why": ""}
    try:
        if forward := forward_plan(folder):
            return dict(ready, **link_status(folder, forward))
        plan = local_return_plan(folder)
        if plan is not None:
            phase, move = write_gate.read_state(folder)
            if (phase, move) in (("open", plan["move"]), ("staged", plan["move"])):
                return dict(ready, ready=not plan.get("complete"),
                            why="This client already hosts the data server." if plan.get("complete") else "")
        if not moved_source(folder) or returned_source(folder):
            return dict(ready, why="This client has no prepared route for a server move.")
        role = copy.role(folder)
        assert role is not None
        with write_gate.connect(folder, socket=endpoints.data_socket_paths(folder)["control"]) as source:
            state = source.call("status")
            if state["phase"] in ("paused", "fenced"):
                matching = plan is not None and state["move"] == plan["move"]
                return dict(ready, ready=matching, can_resume=matching and state["phase"] == "paused",
                            why="" if matching else "The data server is held by another move.")
            if (state["phase"], state["move"]) != ("open", write_gate.read_state(folder)[1]):
                return dict(ready, why="The server does not match the current forward move.")
            copies = source.call("return_copies", {"copy": role["copy"], "move": state["move"]})
            if copies:
                return dict(ready, why="Replicas still need a route to this client: " + ", ".join(sorted(copies)))
            positions = source.call("replica_positions", {"copy": role["copy"]})
        progress = server_move.copy_progress(copy.standby_positions(folder))
        if positions.keys() != set(changes.FILES) or progress["ready"] != progress["total"]:
            return dict(ready, why="The local replica is still copying.", copy_progress=progress)
        return dict(ready, ready=True)
    except (OSError, ValueError, rpc.Error) as exc:
        return dict(ready, why=str(exc))
