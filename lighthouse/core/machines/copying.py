"""A folder of the home's machine copied onto another: a tar of it streamed over the machine's transport into `tar -x`
there (`<transport> sh -c 'mkdir -p DEST && tar -x -C DEST'`, the tar on stdin) -- nothing kept on either side but the
copy. Standard library and lighthouse.utils alone.

WHAT IS COPIED (files_of): a folder in a git repository, the files git would carry -- those it tracks, and those not
tracked but not ignored either (`git ls-files --cached --others --exclude-standard`): the work, without the history
(.git) or what the project ignores (its builds, its environments, node_modules); any other folder, all of it. A link is
copied as a link. Owners are zeroed, and nothing of the Mac's own metadata goes (Python's tarfile writes none).

    files_of(folder)                          -> ("git" | "folder", [paths, relative to it])
    copy_in(runner, transport, folder, dest, extra)
                                              -> {from, to, how, files, bytes}; rpc.Invalid: what went wrong --
                                              `extra` files made for the copy alone, {path: bytes}, added to it (a
                                              copy's commit, 32.3c2: client.py's COMMIT_FILE)"""
import io
import os
import subprocess
import tarfile
import time
from typing import Any, Dict, List, Optional, Sequence, Tuple

from lighthouse.utils import rpc

from .kinds import Transport, there

#: seconds a copy may take
COPY_WAIT = 1800


def files_of(folder: str) -> Tuple[str, List[str]]:
    """What of `folder` is copied (module doc): how it was chosen, and the paths, relative to it, sorted."""
    try:
        got = subprocess.run(["git", "-C", folder, "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
                             capture_output=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired):
        got = None
    if got is not None and got.returncode == 0:
        paths = sorted({p for p in got.stdout.decode("utf-8", "surrogateescape").split("\0") if p})
        # (a file git tracks but the folder no longer has -- deleted, not yet committed -- is not copied)
        return "git", [p for p in paths if os.path.lexists(os.path.join(folder, p))]
    out: List[str] = []
    for root, dirs, files in os.walk(folder):
        dirs.sort()
        rel = os.path.relpath(root, folder)
        for name in sorted(files) + [d for d in dirs if os.path.islink(os.path.join(root, d))]:
            out.append(name if rel == "." else os.path.join(rel, name))
    return "folder", sorted(out)


def _tar(paths: Sequence[str], folder: str, sink: Any, counted: Dict[str, int],
         extra: Optional[Dict[str, bytes]] = None) -> None:
    """The tar of `paths` (of `folder`) written to `sink` as it is made: regular files, folders and links alone; then
    each of `extra`, a regular file of those bytes."""
    with tarfile.open(fileobj=sink, mode="w|", format=tarfile.PAX_FORMAT) as tar:
        for rel, data in sorted((extra or {}).items()):
            made = tarfile.TarInfo(rel)
            made.size, made.mode, made.mtime = len(data), 0o644, int(time.time())
            tar.addfile(made, io.BytesIO(data))
            counted["bytes"] += made.size
            counted["files"] += 1
        for rel in paths:
            full = os.path.join(folder, rel)
            try:
                info = tar.gettarinfo(full, arcname=rel)
            except OSError:
                continue                            # (gone since it was listed)
            if not (info.isreg() or info.issym() or info.isdir()):
                continue                            # (a socket, a pipe: nothing to copy)
            info.uid = info.gid = 0
            info.uname = info.gname = ""
            if info.isreg():
                with open(full, "rb") as fh:
                    tar.addfile(info, fh)
                counted["bytes"] += info.size
            else:
                tar.addfile(info)
            counted["files"] += 1


def copy_in(runner: Any, transport: Transport, folder: str, dest: str, timeout: float = COPY_WAIT,
            extra: Optional[Dict[str, bytes]] = None) -> Dict[str, Any]:
    """`folder` (the home's machine's) copied to `dest` (an absolute path there) over `transport`, with `extra`'s
    files made for it -> what was copied."""
    folder = os.path.abspath(os.path.expanduser(folder))
    if not os.path.isdir(folder):
        raise rpc.Invalid(f"{folder}: no such folder here")
    if not dest.startswith("/"):
        raise rpc.Invalid(f"where to copy it: a full path there, not {dest!r}")
    how, paths = files_of(folder)
    counted = {"files": 0, "bytes": 0}
    q = dest.replace("'", "'\\''")
    argv = there(transport, ["sh", "-c", f"mkdir -p '{q}' && tar -x -C '{q}'"])
    ran = runner.stream(argv, lambda sink: _tar(paths, folder, sink, counted, extra), timeout)
    if not ran.ok:
        raise rpc.Invalid(f"the copy of {folder} failed: {ran.said()}")
    return {"from": folder, "to": dest, "how": how, **counted}
