"""Authorize cross-instance launches using the data server's current replica scope."""

from typing import Any, Dict, Optional

from galaxia.core.db import copy_config
from galaxia.core.router import bound_socket
from galaxia.utils import rpc
from galaxia.utils.rpc.interface import compatible

AUTH_VERSION = "1.2"
GROUP_KEYS = {
    "agents.create": "gatherer",
    "agents.stageImages": "gatherer",
    "apps.open": "gatherer",
    "apps.start": "group",
}


def group_key(op: str, args: Any) -> Optional[str]:
    if op != "platform" or not isinstance(args, dict):
        return None
    operation = args.get("op")
    return GROUP_KEYS.get(operation) if isinstance(operation, str) else None


def require_server(op: str, args: Any, version: str) -> None:
    if group_key(op, args) is not None and not compatible(version, AUTH_VERSION):
        raise rpc.Unavailable("Update the data server before launching on another Lighthouse client.")


def allows(copies: Dict[str, Dict[str, Any]], instance: str, bound: Optional[str], group: str, alone: bool) -> bool:
    """Whether a connection may take part in a launch in `group`: the server's own client (bound LOCAL, not itself
    listed as a replica), or a client over a listed replica whose scope holds the group. The replica is the one the
    connection came through, not one named by the instance's id (bound_socket's module doc)."""
    if bound == bound_socket.LOCAL:
        return instance not in copies
    replica = copies.get(bound_socket.replica(bound, copies) or "")
    if replica is None:
        return False
    groups = copy_config.scope_of(replica)
    return groups is None or (not alone and group in groups)


def authorize(folder: Optional[str], sender: rpc.Link, receiver: rpc.Link, key: str, args: Any) -> None:
    body = args.get("args")
    group = body.get(key) if isinstance(body, dict) else None
    if not isinstance(group, str) or not group.strip():
        raise rpc.Error("Choose a group for this launch.", kind="launch_forbidden")
    try:
        copies = copy_config.copies(folder) if folder else None
    except ValueError:
        copies = None
    if copies is None:
        raise rpc.Error("The data server could not verify launch permissions.", kind="launch_forbidden")
    for link in (sender, receiver):
        if not allows(copies, link.data["instance"], link.data.get("launch_binding"), group.strip(),
                      bool(body.get("alone"))):
            raise rpc.Error("Choose a group shared with both Lighthouse clients.", kind="launch_forbidden")
