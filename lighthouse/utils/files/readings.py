"""What a tool call says it does to files, and what its result says of them -- read from the call's own words (its view,
as its harness's rules show it: the agents' view's parts) and from a file touch's record, for a reader of the agents'
calls (the agents' view hands them on to Chat's Files view: AgentAPI's `events`, each part's `files`). No disk, no
harness: plain parts in, plain data out.

    view(part), command(part), shown(result)   a call's view; a shell call's command and the directory it runs in; a
                                               result's output as the call printed it
    call_reading(part, cwd, inner)             what a call says it does to files, its paths read from `cwd` -- {label?,
                                               read, edits, search, shell, writes}; a script's calls each
                                               read as itself (`inner`: [(call, None)], the harness's split of it)
    result_reading(call, result, cwd, inner)   what a call's result says of the files: {lines, reads, hits}; a script's
                                               calls each with its own result (`inner`: [(call, result)])
    says_writes(part, cwd)                     the files a call says it changes
    temporary(path), ags(path)                 rules.json's marks: a temporary folder's; a folder whose changes are no
                                               call's unless written (Lighthouse's home, ~/.claude, ~/.codex)
    CHANGES                                    the touches that change a file

Standard library only (and the other utilities): knows nothing of agents."""
from typing import Any, Dict, List, Optional, Set, Tuple

from lighthouse.utils.files import rules
from lighthouse.utils.files.shell import (
    GLOB, GREP_PATH_LINE, READ_LINE, _patch_files, resolve_path, shell_changes, shell_reads)

SHELL, READ, WRITE, EDIT, PATCH, SEARCH = "shell", "read", "write", "edit", "patch", "search"
#: How changes are told by a touch (its `how`): what changes a file.
CHANGES = ("created", "modified", "deleted")


class Shape:
    """A view's shapes, as every harness's rules say them (the agent layer's harnesses' Shape)."""
    SHELL, READ, WRITE, EDIT, PATCH, SEARCH = SHELL, READ, WRITE, EDIT, PATCH, SEARCH


def view(part: Dict[str, Any]) -> Dict[str, Any]:
    """How a call is shown, as its harness's rules read it ({} where none do)."""
    v = part.get("view")
    return v if isinstance(v, dict) else {}


def command(part: Dict[str, Any]) -> Tuple[Any, ...]:
    """A shell call's command and the directory it runs in (None: the session's); ("", None) for any other call."""
    v = view(part)
    if v.get("shape") != Shape.SHELL:
        return "", None
    return str(v.get("command") or ""), v["cwd"] if isinstance(v.get("cwd"), str) and v["cwd"] else None


def shown(result: Optional[Dict[str, Any]]) -> str:
    """A call's output as it printed it: its harness's own lines about the run taken off."""
    result = result or {}
    return str(result.get("shown", result.get("text")) or "")


TEMPORARY = rules.TEMPORARY


def temporary(path: str) -> bool:
    """Whether `path` is in a temporary folder: a scratchpad's, a test's -- not the work itself (rules.json)."""
    return rules.temporary(path)


def ags(path: str, home: Optional[str] = None) -> bool:
    """Whether `path` is in a folder whose changes are no call's unless a call says it writes the file (rules.json's
    `unless_written`: Lighthouse's home -- `home`, else as the environment names it; ag's home in it, whose files ag
    writes as calls run --, ~/.claude, ~/.codex)."""
    return rules.unless_written(path, home)


def says_writes(part: Dict[str, Any], cwd: str) -> Set[Any]:
    """The files a call says it changes, as its harness's rules show it (its view): a write's or an edit's file, a
    patch's, or a shell command's that says so."""
    v = view(part)
    shape = v.get("shape")
    if shape == Shape.SHELL:
        line, workdir = command(part)
        return {p for p, _, _ in shell_changes(line, resolve_path(workdir, cwd) if workdir else cwd)[0]}
    if shape in (Shape.WRITE, Shape.EDIT):
        return {resolve_path(v["path"], cwd)} if isinstance(v.get("path"), str) and v["path"] else set()
    if shape == Shape.PATCH:
        return {resolve_path(p, cwd) for p, _, _ in _patch_files(str(v.get("patch") or ""))}
    return set()


def _own(part: Dict[str, Any], cwd: str) -> Dict[str, Any]:
    """What one call (not a script) says it does to files, its paths read from `cwd` (call_reading's doc)."""
    v = view(part)
    shape = v.get("shape")
    out: Dict[str, Any] = {}
    if shape == Shape.READ and isinstance(v.get("path"), str) and v["path"]:
        out["read"] = resolve_path(v["path"], cwd)
    elif shape in (Shape.WRITE, Shape.EDIT, Shape.PATCH):
        edits = []                                              # [path, old (None: the whole file), new, whole?]
        if shape == Shape.WRITE:
            edits.append((v.get("path"), None, str(v.get("content") or ""), True))
        elif shape == Shape.EDIT:
            for e in v.get("edits") or []:
                edits.append((v.get("path"), str(e.get("old") or ""), str(e.get("new") or ""), False))
        else:                                                   # a patch: each file's hunks
            for path, how, hunks in _patch_files(str(v.get("patch") or "")):
                if how == "add":
                    edits.append((path, None, "\n".join(line for _, new in hunks for line in new), True))
                else:
                    for old, new in hunks:
                        edits.append((path, "\n".join(old), "\n".join(new), False))
        out["edits"] = [[resolve_path(p, cwd), old, new, whole] for p, old, new, whole in edits if isinstance(p, str) and p]
    elif shape == Shape.SEARCH:
        out["search"] = resolve_path(str(v.get("path") or "."), cwd)
    line, workdir = command(part)
    if shape == Shape.SHELL:
        here = resolve_path(workdir, cwd) if workdir else cwd
        changes, _ = shell_changes(line, here)
        reads, _ = shell_reads(line, "", here)                      # (what it reads while no output came yet)
        out["shell"] = {"here": here, "changes": [[p, how, list(what) if how == "pairs" else what]
                                                   for p, how, what in changes if not GLOB.search(p)],
                        "reads": [[p, how, n, got] for p, how, n, got in reads if not GLOB.search(p)]}
    writes = says_writes(part, cwd)
    if writes:
        out["writes"] = sorted(writes)
    return out


def call_reading(part: Dict[str, Any], cwd: str, inner: Optional[List[Tuple[Any, ...]]] = None) -> Dict[str, Any]:
    """What a call says it does to files, its paths read from `cwd` (the session's directory, as the reader names it):
    {read (a Read's file), edits ([[path, old, new, whole]]: a write's, an edit's, a patch's), search (a search's
    folder), shell ({here, changes: shell.py's shell_changes, [[path, how, what]], a pattern's left out; reads: its
    shell_reads with no output yet}), writes (the files it says it changes)} -- and a script's calls (`inner`: [(call, result)], the harness's
    split of it; None or one, the call itself), each read as itself: `inner` [{id, name, input, view, action, files}],
    none yet with its result."""
    if not inner or (len(inner) == 1 and inner[0][0] is part):
        return _own(part, cwd)
    return {"inner": [{**{k: q.get(k) for k in ("id", "name", "input", "view", "action")}, "files": _own(q, cwd)}
                      for q, _ in inner]}


def _found(part: Dict[str, Any], result: Dict[str, Any], cwd: str) -> Dict[str, Any]:
    """What one call's result says of the files (result_reading's doc)."""
    v = view(part)
    shape = v.get("shape")
    error = bool(result.get("error"))
    text = result.get("text") or ""
    out: Dict[str, Any] = {}
    if shape == Shape.READ:
        out["lines"] = [] if error else [[int(m.group(1)), m.group(2)] for m in map(READ_LINE.match, text.split("\n")) if m]
    elif shape == Shape.SHELL:
        line, workdir = command(part)
        here = resolve_path(workdir, cwd) if workdir else cwd
        if result.get("own") is False:                # its output somewhere in its script's: the files it prints whole,
            found, _ = shell_reads(line, "", here)     # where in that not known
            out["reads"] = [[p, "unsplit", None, []] for p, how, _, _ in found
                            if how in ("lines", "unsplit") and not GLOB.search(p)]
            return out
        found, _ = shell_reads(line, "" if error else shown(result), here)
        out["reads"] = [[p, how, n, got] for p, how, n, got in found if not GLOB.search(p)]
    elif shape == Shape.SEARCH:
        root = resolve_path(str(v.get("path") or "."), cwd)
        hits = []
        for line in text.split("\n") if not error else []:
            m = GREP_PATH_LINE.match(line)
            if m:
                hits.append([resolve_path(m.group(1), root), int(m.group(2)), m.group(3)])
            elif line.strip().startswith("/") and " " not in line.strip():
                hits.append([resolve_path(line.strip(), root), None, None])
        out["hits"] = hits
    return out


def result_reading(call: Optional[Dict[str, Any]], result: Dict[str, Any], cwd: str, inner: Optional[List[Tuple[Any, ...]]] = None) -> Dict[str, Any]:
    """What a call's result says of the files, by its call (`call`, None: not known): {lines (a Read's numbered lines),
    reads (a command's: shell.py's shell_reads, [[path, how, n, got]]), hits (a search's: [[path, n, text]], n None for
    a file listed by name)} -- and a script's calls each with its own result (`inner`: [(call, result)], the harness's
    split of it): [{id, name, input, view, action, files, result: {text, error, printed} or None, found}]. A command's
    result that is not its own (`own`: false, its script's whole output) reads each file it prints `unsplit`."""
    if call is None:
        return {}
    if not inner or (len(inner) == 1 and inner[0][0] is call):
        return _found(call, result, cwd)
    return {"inner": [{**{k: q.get(k) for k in ("id", "name", "input", "view", "action")}, "files": _own(q, cwd),
                       "result": None if r is None else {k: r.get(k) for k in ("text", "error", "printed")},
                       "found": {} if r is None else _found(q, r, cwd)} for q, r in inner]}
