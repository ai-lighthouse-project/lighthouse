"""Persisted registrations shared by the machines service and the server move gate."""

import fcntl
import json
import os
from contextlib import contextmanager
from typing import Any, Dict, Generator, List, Optional, cast

from lighthouse.core.db.copy_config import COPIES_FILE as COPIES_FILE, copies as copies_of
from lighthouse.core.directory_sync import sync_directory
from lighthouse.core.machines import store

FILE = "instances.json"


class RemoteError(Exception):
    """What a remote instance's command could not do, in plain words."""


@contextmanager
def _locked(server: str) -> Generator[None, None, None]:
    """The server's instances.json and copies.json written one writer at a time."""
    fd = os.open(os.path.join(server, FILE + ".lock"), os.O_RDWR | os.O_CREAT, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield
    finally:
        fcntl.flock(fd, fcntl.LOCK_UN)
        os.close(fd)


def _read(path: str) -> Dict[str, Any]:
    try:
        with open(path, encoding="utf-8") as fh:
            got = json.load(fh)
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as exc:
        raise RemoteError(f"{path} can't be read ({exc}): nothing was changed") from None
    return cast(Dict[str, Any], got) if isinstance(got, dict) else {}


def _write(path: str, value: Dict[str, Any], *, durable: bool = False) -> None:
    tmp = f"{path}.{os.getpid()}.tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(value, fh, indent=1, sort_keys=True)
        fh.write("\n")
        if durable:
            fh.flush()
            os.fsync(fh.fileno())
    os.replace(tmp, path)
    if durable:
        sync_directory(os.path.dirname(path))


def kept(server: str) -> Dict[str, Dict[str, Any]]:
    """The instances on other machines the server keeps (its instances.json), by name: {} where there is none."""
    got = _read(os.path.join(server, FILE)).get("instances")
    if not isinstance(got, dict):
        return {}
    return {str(k): dict(cast(Dict[str, Any], v)) for k, v in cast(Dict[str, Any], got).items() if isinstance(v, dict)}


def move_roster(folder: str, *, links: Optional[List[Dict[str, Any]]] = None) -> Dict[str, Any]:
    """The registered copies and their transport addresses, without live-state fields."""
    copies = copies_of(folder)
    instances = {name: {key: entry[key] for key in ("name", "machine", "link", "copy", "home", "reach",
                                                  "code", "scope", "authority", "move_link") if key in entry}
                 for name, entry in kept(folder).items() if not entry.get("standby")}
    for entry in instances.values():
        # The copy registry is authoritative for scope. Expanding it needs only one atomic write.
        copy_id = entry.get("copy")
        copy = copies.get(copy_id, {}) if isinstance(copy_id, str) else {}
        if "scope" in copy:
            entry["scope"] = copy["scope"]
    if links is None:
        links = store.load(folder)
    return {"instances": instances, "copies": copies,
            "links": [entry for entry in links if store.instance(entry)]}


@contextmanager
def locked_move_roster(folder: str) -> Generator[Dict[str, Any], None, None]:
    """Hold both registration files stable while the writer binds or fences a move."""
    with _locked(folder), store.locked_instances(folder) as links:
        yield move_roster(folder, links=links)


def move_replicas(plan: Dict[str, Any]) -> List[Dict[str, Any]]:
    return [entry for name, entry in sorted(plan["roster"]["instances"].items()) if name != plan["target"]] + [
        plan["former"]
    ]


def replace_copies(server: str, copies: Dict[str, Any]) -> None:
    """Install the fenced source's replica registry before opening the replacement."""
    with _locked(server):
        _write(os.path.join(server, COPIES_FILE), {"copies": copies}, durable=True)
