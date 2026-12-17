"""What the reader saves where a harness reads it -- an AGENTS.md, a skill, memories, made by the group's model from the
history they picked -- as the harness says, its paths and formats its own (harness_kit's `saves` and `save_files`):
planned first, then written once the reader has seen the plan, if nothing changed since.

    plan(kind, made, target, directory, harness)            what saving it writes, as it would be written now -- each
                                                            file and what it gets -- and its version
    save(kind, made, target, directory, harness, version)   written: what `plan` says, when it still says what the
                                                            reader saw (`version`) -> {saved: [paths], where}

`made` is what the model made: {output (its answer), memories ([{name, title, description, type, body}], a memory's),
name (a skill's: else read from its front matter)}. `target` one of TARGETS: "dir", the sessions of one directory
(`directory`, which must exist), or "user", every session of this user's. What cannot be saved is a SaveRefused, its
reason in words the reader reads. The application keeps what was made (its records); the harness's paths stay here
(AgentAPI's `save_for_harness`)."""

import hashlib
import json
import os
import re
from typing import Any, Dict, List, Optional

from lighthouse.agents.execution import harnesses
from lighthouse.agents.model.agent import HarnessName
#: Where a record can be saved: one directory's sessions, or every session of this user.
TARGETS = ("dir", "user")
SUFFIX = ".ag-platform"            # a file is written whole beside where it goes, then put in place


class SaveRefused(ValueError):
    """What can't be saved, and why."""


def _slug(text: str, most: int = 64) -> str:
    return "-".join(re.findall(r"[a-z0-9]+", (text or "").lower()))[:most].strip("-")


def skill_name(output: str) -> str:
    """A skill's name, from its SKILL.md's front matter (`name:`), as a slug. SaveRefused: none."""
    m = re.match(r"\s*---\n(.*?)\n---", output or "", re.S)
    found = re.search(r"^name:\s*[\"']?([^\"'\n]+?)[\"']?\s*$", m.group(1), re.M) if m else None
    name = _slug(found.group(1)) if found else ""
    if not name:
        raise SaveRefused("the skill has no name in its front matter. Try again.")
    return name


def _read(path: str) -> Optional[str]:
    try:
        with open(path, encoding="utf-8") as fh:
            return fh.read()
    except FileNotFoundError:
        return None
    except (OSError, UnicodeDecodeError) as exc:
        raise SaveRefused(f"cannot read {path}: {exc}") from None


def _hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def plan(kind: str, made: Dict[str, Any], target: str, directory: str, harness: HarnessName) -> Dict[str, Any]:
    """What saving `made`, a `kind` ("agents", "memory", "skill": harness_kit's `saves`), at `target` where `harness`
    reads it writes, as it would be written now (module doc): {files: [{path, action
    (create / append / replace), text (what the file gets: all of it, or what is added at its end)}], where, note (what
    may keep it from being read, or ""), home (the harness's folder, for every directory), harness, version}."""
    h = harnesses.get(harness)
    if h is None:
        raise SaveRefused(f"no harness {harness!r}")
    if kind not in h.saves:
        raise SaveRefused(f"{h.label} doesn't read a saved {kind} file. Download it instead.")
    if target not in TARGETS:
        raise SaveRefused(f"a target of {' or '.join(TARGETS)}")
    if target == "user" and h.saves[kind].get("user") is not True:
        raise SaveRefused(str(h.saves[kind].get("user") or f"a {kind} belongs in a directory. Save it to one."))
    if target == "dir":
        directory = os.path.expanduser((directory or "").strip())
        if not os.path.isabs(directory):
            raise SaveRefused("give the directory's full path")
        if not os.path.isdir(directory):
            raise SaveRefused(f"no directory {directory}")
        directory = os.path.realpath(directory)
    given: Dict[str, Any] = {"output": str((made or {}).get("output") or ""),
                             "memories": list((made or {}).get("memories") or [])}
    if kind == "skill":
        given["name"] = _slug(str((made or {}).get("name") or "")) or skill_name(given["output"])
    try:
        got = h.save_files(kind, directory if target == "dir" else None, given)
    except harnesses.SaveError as exc:
        raise SaveRefused(str(exc)) from None
    files: List[Dict[str, Any]] = got["files"]
    version = _hash(json.dumps([h.name, files, [_read(f["path"]) for f in files]]))
    return {"files": files, "where": got["where"], "note": got.get("note") or "", "home": got.get("home"),
            "harness": h.name, "version": version}


def save(kind: str, made: Dict[str, Any], target: str, directory: str, harness: HarnessName,
         version: str = "") -> Dict[str, Any]:
    """`made` saved where `harness` reads it (module doc): {saved: [paths], where}. Without `version`, the plan alone
    (`plan`). Refused when the plan no longer says what the reader saw: a file changed since. Each file is written
    whole to a file beside it, then put in place."""
    got = plan(kind, made, target, directory, harness)
    if not version:
        return got
    if version != got["version"]:
        raise SaveRefused("a file changed since the preview. Preview it again.")
    files: List[Dict[str, Any]] = got["files"]
    for f in files:
        os.makedirs(os.path.dirname(f["path"]), exist_ok=True)
        whole = ((_read(f["path"]) or "") + f["text"]) if f["action"] == "append" else f["text"]
        tmp = f["path"] + SUFFIX
        with open(tmp, "w", encoding="utf-8") as fh:
            fh.write(whole)
        os.replace(tmp, f["path"])
    return {"saved": [f["path"] for f in files], "where": got["where"]}
