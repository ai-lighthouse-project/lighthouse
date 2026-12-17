"""How the home reaches a machine of each kind it adds (DESIGN.md, "Step 25", 1; from step 23.6's Sandboxes app): its
REACH, the command that runs a Python 3 there (its program on stdin: the service adds the rest), and its TRANSPORT, the
same command without its last word -- what runs any other command there (`docker`, `tar`, `mkdir`), as `ssh vm` runs
`ssh vm docker ps`. Standard library and lighthouse.utils alone; pure: nothing run here.

    KINDS                        the kinds of machine added: "ssh", "gcloud", "container", "command"
    reach_of(kind, fields)       the reach of a machine of that kind, from the fields said -> [words]; rpc.Invalid
    Transport                    the words before a command run there, and whether they pass through a shell there
                                 (ssh joins its words into a line its shell reads: each word of the command quoted)
    transport_of(reach, kind)    a machine's transport, from its reach (and its kind, where it was added by kind)
    container_transport(host, c) the transport into container `c` on the machine whose transport is `host`
    container_reach(host, c)     a container's reach: the host's transport, then `docker exec -i <c> python3`
    there(transport, argv)       the command that runs `argv` there
    image_of(fields)             a container's image (IMAGE where none is said)
    check_name(name, taken)      a new machine's name
"""

import os
import re
import shlex
from typing import Any, Dict, List, Mapping, Optional, Sequence

from lighthouse.utils import rpc

from . import store

KINDS = ("ssh", "gcloud", "container", "command")
#: each kind's fields, as `create` takes them (`fields`): those a caller may fill in, and none else kept
FIELDS: Dict[str, Sequence[str]] = {"ssh": ("host", "user", "key", "port"), "gcloud": ("zone", "instance", "project"),
                                    "container": ("image", "on"), "command": ("command",)}
PYTHON = "python3"
#: the image a container starts from, where none is named
IMAGE = "python:3.11-slim"
#: a container's name: the machine's, after this
CONTAINER_PREFIX = "lighthouse-"
#: the label a container started for a machine carries, its value the machine's name: what is deleted with it
LABEL = "lighthouse.machine"

_HOST = re.compile(r"^[A-Za-z0-9._:\[\]-]+$")           # a host name, an address, an ssh alias
_USER = re.compile(r"^[A-Za-z0-9._-]+$")
_GCLOUD = re.compile(r"^[a-z0-9][a-z0-9._:-]*$")         # a zone, an instance, a project (lower case, as gcloud's)
_IMAGE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/:@-]*$")


class Transport:
    """The words before a command run on a machine (`words`; none: this Mac), and whether they pass through a shell
    there (`shell`: ssh's, gcloud's -- the command's words each quoted for it)."""

    def __init__(self, words: Sequence[str], shell: bool):
        self.words = list(words)
        self.shell = bool(shell) and bool(self.words)

    def __eq__(self, other: object) -> bool:
        return isinstance(other, Transport) and (self.words, self.shell) == (other.words, other.shell)

    def __repr__(self) -> str:
        return f"Transport({self.words!r}, shell={self.shell})"

    def to_dict(self) -> Dict[str, Any]:
        return {"words": list(self.words), "shell": self.shell}

    @classmethod
    def of(cls, d: Any) -> "Transport":
        d = d if isinstance(d, dict) else {}
        return cls([str(w) for w in d.get("words") or []], bool(d.get("shell")))


HERE = Transport([], False)


def text(fields: Mapping[str, Any], key: str) -> str:
    v = fields.get(key)
    return v.strip() if isinstance(v, str) else ("" if v is None else str(v).strip())


def _need(fields: Mapping[str, Any], key: str, what: str, pattern: "re.Pattern[str]") -> str:
    v = text(fields, key)
    if not v:
        raise rpc.Invalid(f"{what}: required")
    if not pattern.match(v):
        raise rpc.Invalid(f"{what}: {v!r} is not one")
    return v


def reach_of(kind: str, fields: Mapping[str, Any]) -> List[str]:
    """The reach of a machine of `kind` (KINDS but "container": its host's, container_reach) from its `fields`:
      ssh      {host, user?, key?, port?}  -> ssh [-i key] [-p port] -o BatchMode=yes [user@]host python3
      gcloud   {zone, instance, project}   -> gcloud compute ssh --zone Z INSTANCE --project P --quiet -- python3
      command  {command}                   -> its words (shell-like), the last one the Python it runs
    BatchMode: a password asked would wait on a terminal no one sees; the user's own keys and agent are used."""
    if kind == "ssh":
        host = _need(fields, "host", "the server", _HOST)
        user = text(fields, "user")
        if user and not _USER.match(user):
            raise rpc.Invalid(f"the user: {user!r} is not one")
        words = ["ssh"]
        key = text(fields, "key")
        if key:
            words += ["-i", os.path.expanduser(key)]
        port = text(fields, "port")
        if port:
            if not port.isdigit() or not 0 < int(port) < 65536:
                raise rpc.Invalid(f"the port: {port!r} is not one")
            words += ["-p", port]
        return words + ["-o", "BatchMode=yes", f"{user}@{host}" if user else host, PYTHON]
    if kind == "gcloud":
        zone = _need(fields, "zone", "the zone", _GCLOUD)
        instance = _need(fields, "instance", "the VM", _GCLOUD)
        project = _need(fields, "project", "the project", _GCLOUD)
        return ["gcloud", "compute", "ssh", "--zone", zone, instance, "--project", project, "--quiet", "--", PYTHON]
    if kind == "command":
        line = text(fields, "command")
        if not line:
            raise rpc.Invalid("the command: required")
        try:
            words = shlex.split(line)
        except ValueError as exc:
            raise rpc.Invalid(f"the command: {exc}") from None
        if words and words[-1] == "-":
            words = words[:-1]                  # (the service adds what it runs Python with)
        if not words:
            raise rpc.Invalid("the command: required")
        return words
    raise rpc.Invalid(f"a machine's kind: one of {', '.join(KINDS)}, not {kind!r}")


def transport_of(reach: Sequence[str], kind: Optional[str] = None) -> Transport:
    """A machine's transport, from its reach: the reach but its last word (the Python it runs; a trailing "-" first
    dropped). Through a shell there unless it is this Mac's (none), a container's on this Mac (`docker exec`), or its
    kind says it is not."""
    words = [str(w) for w in reach]
    if words and words[-1] == "-":
        words = words[:-1]
    words = words[:-1]
    if not words:
        return Transport([], False)
    if kind in ("ssh", "gcloud", "command"):
        return Transport(words, True)
    direct = os.path.basename(words[0]) in ("docker", "podman") and len(words) > 1 and words[1] == "exec"
    return Transport(words, not direct)


def quoted(transport: Transport, argv: Sequence[str]) -> List[str]:
    """`argv` as the transport passes it on: each word quoted for the shell there, if it has one."""
    return [shlex.quote(w) for w in argv] if transport.shell else [str(w) for w in argv]


def there(transport: Transport, argv: Sequence[str]) -> List[str]:
    """The command that runs `argv` on the transport's machine."""
    return transport.words + quoted(transport, argv)


def container_name(machine: str) -> str:
    return CONTAINER_PREFIX + machine


def container_transport(host: Transport, container: str) -> Transport:
    """Into container `container` on the host: the host's transport, then `docker exec -i <container>` (through the
    host's shell, if it has one)."""
    return Transport(there(host, ["docker", "exec", "-i", container]), host.shell)


def container_reach(host: Transport, container: str) -> List[str]:
    """A container's reach: the host's reach without its last word, then `docker exec -i <container> python3`."""
    return there(container_transport(host, container), [PYTHON])


def image_of(fields: Mapping[str, Any]) -> str:
    image = text(fields, "image") or IMAGE
    if not _IMAGE.match(image):
        raise rpc.Invalid(f"the image: {image!r} is not one")
    return image


def check_name(name: Any, taken: Sequence[str] = ()) -> str:
    """A new machine's name -> it; rpc.Invalid: not one the list takes, or one listed already."""
    n = name.strip() if isinstance(name, str) else ""
    if not n:
        raise rpc.Invalid("the name: required")
    if n == store.LOCAL or not store.NAME.match(n):
        raise rpc.Invalid(f"the name: letters, digits, '.', '_' and '-' (not {n!r})")
    if n in taken:
        raise rpc.Invalid(f"the name: {n} is taken")
    return n
