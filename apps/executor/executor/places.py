"""Where a path leads (DESIGN.md, "Step 23", 4, "Its folders"). An instance is a folder: a relative path starts there.
A path anywhere else is reached as well -- what an agent may reach is its harness's to check (Claude Code's auto-mode
check or its user's prompts, Codex's approvals and sandbox), not the executor's. Its own folders -- its folder, the
folders it was opened with (`open {folders}`), the temporary folder (the system's, and /tmp) -- it never removes or
moves (files.py).

    Place                    a path asked for: `path` as asked (absolute, normalized: what answers and records
                             name), `real` where it leads (what is read and written)
    place(here, path, base)  `path` (relative: from `base`, else the instance's folder) as a Place; Refused where it is
                             in the instance's folder and that folder is gone
    roots(here)              its own folders, as their real paths
    folder_of(here)          the instance's folder as a path of this machine: `~` its user's home here (the platform
                             keeps another machine's folder as it was given), None for none
    as_asked(here, args)     Refused where a call was made for the executor at another folder (its `at`): its caller
                             learned another executor's folder -- the agent's task sent elsewhere since -- and its paths
                             are that one's (ELSEWHERE, the words its caller knows the refusal by)
"""
import os
import tempfile
from dataclasses import dataclass
from typing import List, Optional

from lighthouse_app import Invalid, Refused

#: The temporary folders: the system's (TMPDIR's), and /tmp.
TEMPORARY = (tempfile.gettempdir(), "/tmp")
#: What a refusal of a call made for another executor says first (`as_asked`; the translations' executor.py knows it).
ELSEWHERE = "made for the executor at"


@dataclass(frozen=True)
class Place:
    path: str
    real: str


def folder_of(here) -> Optional[str]:
    folder = here.instance.folder
    return os.path.expanduser(folder) if folder else None


def as_asked(here, args: dict) -> None:
    """Refused where the call was made for the executor at another folder than this one's (`at`, as its caller learned
    it): another executor serves its agent now, and the call's paths are the other one's -- a path of that folder may
    yet be one this executor may use (the temporary folder, a folder its agents may also use), so it is refused here,
    not run where it was not meant."""
    at, own = args.get("at"), folder_of(here)
    if isinstance(at, str) and at and own and os.path.normpath(os.path.expanduser(at)) != os.path.normpath(own):
        raise Refused(f"{ELSEWHERE} {at}: this executor's folder is {own} (another executor serves the agent now)")


def roots(here) -> List[str]:
    """Its own folders: the instance's folder, those it was opened with, then the temporary folder's -- each real, each
    once, those that are there."""
    inst = here.instance
    own = folder_of(here)
    given = [own] if own else []
    data = inst.data if isinstance(inst.data, dict) else {}
    given += [os.path.expanduser(f) for f in data.get("folders") or [] if isinstance(f, str)]
    given = [f for f in given if os.path.isabs(f)]
    given += list(TEMPORARY)
    out: List[str] = []
    for f in given:
        real = os.path.realpath(f)
        if os.path.isdir(real) and real not in out:
            out.append(real)
    return out


def inside(real: str, folders: List[str]) -> bool:
    return any(real == r or real.startswith(r.rstrip(os.sep) + os.sep) for r in folders)


def place(here, path: object, base: Optional[str] = None, what: str = "path") -> Place:
    """`path` as a Place: `~` its user's home, a relative one from `base` (else the instance's folder). Invalid: no
    path given; Refused: a path in the instance's folder where that folder is gone."""
    if not isinstance(path, str) or not path.strip():
        raise Invalid(f"{what}: a path, please")
    p = os.path.expanduser(path)
    own = folder_of(here)
    if not os.path.isabs(p):
        start = base or own
        if not start:
            raise Invalid(f"{path}: a relative path, and this executor has no folder to start it from")
        p = os.path.join(start, p)
    p = os.path.normpath(p)
    if own and not os.path.isdir(own) and inside(p, [os.path.normpath(own)]):
        raise Refused(f"{path}: this executor's folder is gone (its own, {own}, is not there)")
    return Place(p, os.path.realpath(p))
