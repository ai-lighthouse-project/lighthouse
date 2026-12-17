"""Connect to the router with a source address it can match to the joining instance or the replica it runs over.

A local instance binds a mark of its own id. A replica's connection is bound by the server-side machines or server-move
link for the copy it carries, whose id need not be the id of the instance joining over it: a full client runs over a
replica made for another client, such as a standby's copy. The router then checks that copy's scope."""

import hashlib
import os
import re
import socket
import tempfile
from typing import Iterable, Optional

from lighthouse.core.link import channels

PREFIX = "gx-route-"
LOCAL = "local"
COPY_MARK = re.compile(r"copy-[0-9a-f]{32}")


def _mark(instance: str, local: bool) -> str:
    return ("here-" if local else "copy-") + hashlib.sha256(instance.encode()).hexdigest()[:32]


def connect(path: str, instance: str, *, local: bool = False) -> tuple[socket.socket, bool]:
    """Bind a source address on the server machine. A forwarded client cannot choose this address."""
    with tempfile.TemporaryDirectory(prefix=PREFIX, dir="/tmp") as folder:
        return channels.connect({"path": path}, source=os.path.join(folder, _mark(instance, local)))


def binding(sock: socket.socket, instance: str) -> Optional[str]:
    """How the server's own process bound this connection, from the kernel rather than the request body: LOCAL for
    `instance`'s own link on this machine, the replica's mark ("copy-...") for a configured replica's link -- which
    replica it is, `replica`, read against the server's copies when it matters -- None for anything else."""
    try:
        address = sock.getpeername()
    except OSError:
        return None
    if not isinstance(address, str):
        return None
    folder, name = os.path.split(address)
    if os.path.dirname(folder) != "/tmp" or not os.path.basename(folder).startswith(PREFIX):
        return None
    if name == _mark(instance, True):
        return LOCAL
    if COPY_MARK.fullmatch(name):
        return name
    # Legacy routes can use an unverified logical name. A launch needs a matching binding.
    return None


def replica(bound: Optional[str], copies: Iterable[str]) -> Optional[str]:
    """The id, among `copies`, of the replica a connection bound `bound` came through (None: not a replica's, or one
    not listed)."""
    if not bound or not COPY_MARK.fullmatch(bound):
        return None
    return next((copy for copy in copies if _mark(copy, False) == bound), None)
