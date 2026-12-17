"""Which process sent a request: the harness on the other end of a local TCP connection, as
{"pid", "started"} (recorded.py's identity: `started` the process's start, so a later process given the same pid is
not taken for it). Linux (/proc) and macOS (its kernel, through darwin.py: 2026-12-09); None elsewhere, for a
connection from another machine or another user's process, or when it cannot be told. Standard library only.

    process_of(peer, local)     the process holding the client end of the connection from `peer`
                                (host, port) to `local` (host, port)

Whether that process still runs is recorded.py's `alive`. Finding the process means finding the connection's socket
in /proc/net/tcp{,6} and then the process with that socket open among /proc/<pid>/fd -- on macOS each of the user's
processes' TCP sockets, as libproc lists them: a scan, so the hook server does it once per connection (a harness keeps
its connection open across calls), not once per request."""

import ipaddress
import os
import sys
from typing import Optional, Tuple

from . import recorded


def _hex_address(host: str, port: int) -> Optional[str]:
    """`host:port` as /proc/net/tcp{,6} writes it: each 32-bit word of the address in hex as the
    machine stores it (127.0.0.1 is 0100007F on a little-endian one), the port in hex."""
    try:
        ip = ipaddress.ip_address(host.split("%", 1)[0])
    except ValueError:
        return None
    raw = ip.packed                              # network order; the kernel prints each word as it sits in memory
    words = [int.from_bytes(raw[i:i + 4], sys.byteorder) for i in range(0, len(raw), 4)]
    return "".join(f"{w:08X}" for w in words) + f":{port:04X}"


def _inode(peer: Tuple[str, int], local: Tuple[str, int]) -> Optional[str]:
    """The inode of the socket whose local end is `peer` and remote end `local`: the client's end."""
    want = (_hex_address(peer[0], peer[1]), _hex_address(local[0], local[1]))
    if None in want:
        return None
    for table in ("tcp", "tcp6"):
        try:
            with open(os.path.join(recorded.PROC, "net", table), encoding="ascii") as fh:
                next(fh, None)
                for line in fh:
                    parts = line.split()
                    if len(parts) > 9 and parts[1] == want[0] and parts[2] == want[1]:
                        return parts[9]
        except OSError:
            continue
    return None


def process_of(peer, local) -> Optional[dict]:
    """{"pid", "started"} of the process holding the client end of the TCP connection from `peer`
    to `local` (each (host, port, ...) as asyncio gives them), or None (module doc)."""
    try:
        peer, local = (str(peer[0]), int(peer[1])), (str(local[0]), int(local[1]))
    except (TypeError, ValueError, IndexError):
        return None
    if recorded.SYSTEM == "darwin":
        from . import darwin
        try:
            pid = darwin.holder(peer, local)
        except OSError:
            return None
        return None if pid is None else recorded.identity(pid)
    inode = _inode(peer, local)
    if inode is None or inode == "0":
        return None
    target = f"socket:[{inode}]"
    try:
        pids = [int(n) for n in os.listdir(recorded.PROC) if n.isdigit()]
    except OSError:
        return None
    for pid in pids:
        fd_dir = os.path.join(recorded.PROC, str(pid), "fd")
        try:
            names = os.listdir(fd_dir)
        except OSError:                          # gone, or another user's
            continue
        for name in names:
            try:
                if os.readlink(os.path.join(fd_dir, name)) == target:
                    return recorded.identity(pid)
            except OSError:
                continue
    return None
