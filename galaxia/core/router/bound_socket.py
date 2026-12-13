"""Connect to the router with a source address it can match to the joining instance."""

import hashlib
import os
import socket
import tempfile
from typing import Optional

from galaxia.core.link import channels

PREFIX = "gx-route-"


def _mark(instance: str, local: bool) -> str:
    return ("here-" if local else "copy-") + hashlib.sha256(instance.encode()).hexdigest()[:32]


def connect(path: str, instance: str, *, local: bool = False) -> tuple[socket.socket, bool]:
    """Bind a source address on the server machine. A forwarded client cannot choose this address."""
    with tempfile.TemporaryDirectory(prefix=PREFIX, dir="/tmp") as folder:
        return channels.connect({"path": path}, source=os.path.join(folder, _mark(instance, local)))


def binding(sock: socket.socket, instance: str) -> Optional[str]:
    """The local link or configured replica, from the kernel rather than the request body."""
    try:
        address = sock.getpeername()
    except OSError:
        return None
    folder, name = os.path.split(address)
    if os.path.dirname(folder) != "/tmp" or not os.path.basename(folder).startswith(PREFIX):
        return None
    if name == _mark(instance, True):
        return "local"
    if name == _mark(instance, False):
        return "copy"
    # Legacy routes can use an unverified logical name. A launch needs a matching binding.
    return None
