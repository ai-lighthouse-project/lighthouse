"""Authorize cross-instance launches using the data server's current replica scope -- and (router 1.3) an agent's
message to another instance's agent (`deliver`: the agent service's instances.DELIVER), checked as a launch is: both
connections verified, the receiving agent's group held by both clients' replicas; (router 1.4) so is a start box's
Browse… on another instance (`machines.listing`: its folders read there, for a start in its `group`)."""

from typing import Any, Dict, Optional

from lighthouse.core.db import copy_config
from lighthouse.core.router import bound_socket
from lighthouse.utils import rpc
from lighthouse.utils.rpc.interface import compatible

AUTH_VERSION = "1.2"
#: (2026-12-15) The agent service's instances.DELIVER: {group, alone, ...} at its top level, not under `args`; the
#: router that checks it (its `call`), and a receiver's link that asks it to have (link.py's `_serve`), 1.3 or later.
DELIVER = "deliver"
DELIVER_VERSION = "1.3"
#: (2026-12-16) A start box's Browse… on another instance: its folders read there (the platform's machines.listing, as
#: PeerLaunch asks it), checked as a launch in the group the start is for -- by a router, and at a receiver's link, of
#: 1.4 or later, an older router passing it unchecked.
LISTING = "machines.listing"
LISTING_VERSION = "1.4"
GROUP_KEYS = {
    "agents.create": "gatherer",
    "agents.stageImages": "gatherer",
    "apps.open": "gatherer",
    "apps.start": "group",
    LISTING: "group",
}


def group_key(op: str, args: Any) -> Optional[str]:
    if op == DELIVER:
        return "group"
    if op != "platform" or not isinstance(args, dict):
        return None
    operation = args.get("op")
    return GROUP_KEYS.get(operation) if isinstance(operation, str) else None


def require_server(op: str, args: Any, version: str) -> None:
    if group_key(op, args) is None:
        return
    if op == DELIVER:
        if not compatible(version, DELIVER_VERSION):
            raise rpc.Unavailable("Update the data server before messaging an agent on another Lighthouse client.")
    elif isinstance(args, dict) and args.get("op") == LISTING:
        if not compatible(version, LISTING_VERSION):
            raise rpc.Unavailable("Update the data server before browsing another Lighthouse client's folders.")
    elif not compatible(version, AUTH_VERSION):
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


def authorize(folder: Optional[str], sender: rpc.Link, receiver: rpc.Link, key: str, args: Any,
              op: str = "platform") -> None:
    message = op == DELIVER
    body = args if message else args.get("args") if isinstance(args, dict) else None
    group = body.get(key) if isinstance(body, dict) else None
    if not isinstance(body, dict) or not isinstance(group, str) or not group.strip():
        raise rpc.Error("This message names no group." if message else "Choose a group for this launch.",
                        kind="launch_forbidden")
    try:
        copies = copy_config.copies(folder) if folder else None
    except ValueError:
        copies = None
    if copies is None:
        raise rpc.Error("The data server could not verify " + ("this message's" if message else "launch") +
                        " permissions.", kind="launch_forbidden")
    for link in (sender, receiver):
        if not allows(copies, link.data["instance"], link.data.get("launch_binding"), group.strip(),
                      bool(body.get("alone"))):
            raise rpc.Error("The agent's group is not shared with both Lighthouse clients." if message
                            else "Choose a group shared with both Lighthouse clients.", kind="launch_forbidden")
