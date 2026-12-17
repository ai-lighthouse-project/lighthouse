"""What macOS's kernel says of a process (Step 22.5b, 2026-12-09): its start, its parent, and which of the user's
processes holds the client end of a TCP connection -- recorded.py's, peer.py's and core/home.py's `runs_under`'s answers
on a Mac, where there is no /proc. Asked in
this process through ctypes (the C library's sysctl, libproc), never by starting `ps` or `lsof`: the hook server asks
once per connection, and whether a process still runs on every request. Standard library only; loaded on macOS alone.

    started(pid)          when process `pid` started, "<seconds>.<microseconds>" since the epoch: None, no such process
    parent(pid)           the pid of the process that started it (0 for launchd's own): None, no such process
    holder(peer, local)   the pid of the user's process holding the client end of the TCP connection from `peer`
                          (host, port) to `local` (host, port), or None
    command(pid)          its command line, as `ps` shows it ("" when it can't be read): for a refusal's words alone

`started` is the kernel's p_starttime, stamped as the process forks and never changed after (the clock set later
moves no process's start): a later process given the same pid -- after any number of others, or a restart -- started
at another microsecond. OSError: the kernel could not be asked (recorded.py says it can't be told).

The layouts are the SDK's (sys/sysctl.h, sys/proc_info.h), the same on Intel and Apple silicon, checked against
offsetof in tests/test_utils_processes.py's DarwinTest by what `ps` says of the same process."""

import ctypes
import ipaddress
import socket
import struct
import subprocess
from typing import Any, List, Optional, Tuple

#: sysctl(3): {CTL_KERN, KERN_PROC, KERN_PROC_PID, pid} -> struct kinfo_proc, its kp_proc's p_starttime (a timeval:
#: 64-bit seconds, 32-bit microseconds) at its very start, its kp_eproc's e_ppid (32-bit) at 560.
_MIB, _KINFO, _PPID = (1, 14, 1), 648, 560
#: libproc: proc_listpids' PROC_UID_ONLY; proc_pidinfo's PROC_PIDLISTFDS (struct proc_fdinfo, 8 bytes: fd, its type);
#: proc_pidfdinfo's PROC_PIDFDSOCKETINFO (struct socket_fdinfo, 792 bytes); a socket's fd type PROX_FDTYPE_SOCKET.
_UID_ONLY, _LISTFDS, _SOCKETINFO, _SOCKET = 4, 1, 3, 2
_FDINFO, _SOCKET_FDINFO = 8, 792
#: In struct socket_fdinfo: soi_kind (SOCKINFO_TCP) at 256; its TCP's in_sockinfo at 264 -- insi_fport at +0, insi_lport
#: at +4 (each its port in network order in the int's first two bytes), insi_vflag at +24 (INI_IPV4 1), insi_faddr at
#: +32 and insi_laddr at +48 (16 bytes: an IPv4 address in the last 4).
_KIND, _TCP, _INI = 256, 2, 264

_libs: List[Any] = []


def _lib() -> Tuple[Any, Any]:
    """The C library and libproc, loaded once: OSError where they can't be."""
    if not _libs:
        libc = ctypes.CDLL(None, use_errno=True)
        libc.sysctl.argtypes = [ctypes.POINTER(ctypes.c_int), ctypes.c_uint, ctypes.c_void_p,
                                ctypes.POINTER(ctypes.c_size_t), ctypes.c_void_p, ctypes.c_size_t]
        proc = ctypes.CDLL("/usr/lib/libproc.dylib", use_errno=True)
        proc.proc_listpids.argtypes = [ctypes.c_uint32, ctypes.c_uint32, ctypes.c_void_p, ctypes.c_int]
        proc.proc_pidinfo.argtypes = [ctypes.c_int, ctypes.c_int, ctypes.c_uint64, ctypes.c_void_p, ctypes.c_int]
        proc.proc_pidfdinfo.argtypes = [ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_void_p, ctypes.c_int]
        _libs[:] = [libc, proc]
    return _libs[0], _libs[1]


def _kinfo(pid: int) -> Optional[bytes]:
    """Process `pid`'s struct kinfo_proc, or None: no such process. OSError: the kernel could not be asked."""
    if int(pid) <= 0:                           # (0 would be the kernel's own task: no process of anyone's)
        return None
    libc, _ = _lib()
    mib = (ctypes.c_int * 4)(*_MIB, int(pid))
    buf = ctypes.create_string_buffer(_KINFO)
    size = ctypes.c_size_t(_KINFO)
    if libc.sysctl(mib, 4, buf, ctypes.byref(size), None, 0) != 0:
        raise OSError(ctypes.get_errno(), f"sysctl of process {pid}")
    if size.value < _KINFO:                     # (no such process: nothing written)
        return None
    return buf.raw


def started(pid: int) -> Optional[str]:
    """When process `pid` started (module doc), or None: no such process. OSError: the kernel could not be asked."""
    raw = _kinfo(pid)
    if raw is None:
        return None
    seconds, micro = struct.unpack_from("=qi", raw, 0)
    return f"{seconds}.{micro:06d}"


def parent(pid: int) -> Optional[int]:
    """The pid of the process that started process `pid` -- its parent now: one whose parent ended has launchd's, 1 --
    or None: no such process. OSError: the kernel could not be asked."""
    raw = _kinfo(pid)
    return None if raw is None else int(struct.unpack_from("=i", raw, _PPID)[0])


def _address(host: str) -> Optional[Any]:
    """`host` as one address, an IPv4 one mapped into IPv6 as itself."""
    try:
        ip = ipaddress.ip_address(host.split("%", 1)[0])
    except ValueError:
        return None
    return (ip.ipv4_mapped or ip) if ip.version == 6 else ip


def _ends(proc: Any, pid: int, fd: int) -> Optional[Tuple[Tuple[Any, int], Tuple[Any, int]]]:
    """((local address, port), (remote address, port)) of socket `fd` of `pid`, a TCP one; else None."""
    buf = ctypes.create_string_buffer(_SOCKET_FDINFO)
    if proc.proc_pidfdinfo(pid, fd, _SOCKETINFO, buf, _SOCKET_FDINFO) < _SOCKET_FDINFO:
        return None
    raw = buf.raw
    if struct.unpack_from("=i", raw, _KIND)[0] != _TCP:
        return None
    fport, lport = struct.unpack_from("=ii", raw, _INI)
    v4 = raw[_INI + 24] & 1
    family, cut = (socket.AF_INET, 12) if v4 else (socket.AF_INET6, 0)
    remote = _address(socket.inet_ntop(family, raw[_INI + 32 + cut:_INI + 48]))
    local = _address(socket.inet_ntop(family, raw[_INI + 48 + cut:_INI + 64]))
    return (local, socket.ntohs(lport & 0xFFFF)), (remote, socket.ntohs(fport & 0xFFFF))


def _pids(proc: Any) -> List[int]:
    """The user's own processes (another's sockets can't be read, as on Linux), the newest first."""
    import os
    uid = os.getuid()
    room = proc.proc_listpids(_UID_ONLY, uid, None, 0)
    if room <= 0:
        return []
    arr = (ctypes.c_int * (room // 4 + 64))()
    got = proc.proc_listpids(_UID_ONLY, uid, arr, ctypes.sizeof(arr))
    return [arr[i] for i in range(max(got, 0) // 4) if arr[i] > 0]


def holder(peer: Tuple[str, int], local: Tuple[str, int]) -> Optional[int]:
    """The pid of the user's process holding the client end of the TCP connection from `peer` to `local` (module doc):
    a scan of each one's sockets, as peer.py's of /proc, so asked once per connection. OSError: the kernel could not be
    asked."""
    want = ((_address(peer[0]), int(peer[1])), (_address(local[0]), int(local[1])))
    if want[0][0] is None or want[1][0] is None:
        return None
    _, proc = _lib()
    for pid in _pids(proc):
        room = proc.proc_pidinfo(pid, _LISTFDS, 0, None, 0)
        if room <= 0:                           # (gone, or not the user's)
            continue
        buf = ctypes.create_string_buffer(room + 32 * _FDINFO)
        got = proc.proc_pidinfo(pid, _LISTFDS, 0, buf, len(buf))
        for at in range(0, max(got, 0) - _FDINFO + 1, _FDINFO):
            fd, kind = struct.unpack_from("=iI", buf.raw, at)
            if kind == _SOCKET and _ends(proc, pid, fd) == want:
                return pid
    return None


def command(pid: Any) -> str:
    """Process `pid`'s command line, as `ps` shows it; "" when it can't be read (gone, no `ps`)."""
    try:
        got = subprocess.run(["ps", "-o", "command=", "-p", str(int(pid))], capture_output=True, text=True, timeout=5)
    except (OSError, ValueError, TypeError, subprocess.SubprocessError):
        return ""
    return got.stdout.strip() if got.returncode == 0 else ""
