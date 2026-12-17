"""What an agent's call did to files, read from what the call says (DESIGN.md, "Step 39"): the one reading of it, for a
turn's files in Chat (turn_files.py). A call's own words -- its view, as its harness's rules show it, and its result's
output -- read by lighthouse/utils/files/readings.py: a read's file and the lines it showed; a write's, an edit's or a
patch's file and what it put there, placed among the lines the turn's calls saw of it; a shell command's own writes
(`>`, `>>`, `tee`, `sed -i`, `rm`, `mv`, `cp`, a Python script's replacements) and the files it printed; a search's
matches. And the executor's own records of its file tools (`file_touched`, apps/executor/executor/records.py), which
say exactly what each read and wrote as it did it. Nothing from the disk after the fact, nothing of git's: a file a
command changed without saying so (a build's output, a generator's, `git checkout`'s) is not the call's.

    Reading(cwd)                         a turn's calls, read in order: what each read and wrote of a file known for
                                         the next's edits to be placed among
      .call(part, result, recorded)      [Touch]: what the call did to files -- `recorded`, the executor's records of
                                         it, where the call is one of its file tools (`executor_own`)
      .loaded(path, rows)                lines of a file given the agent ([(n, text)]: a memory file Claude Code loads)
    Touch                                {path, kind (read, hit, write, edit, delete), blocks, created, checked}
    changed(part)                        [(path, how)]: the files a call says it changes, how (created, modified,
                                         deleted) -- what `Reading.call` finds it changes, its words alone, fast
    executor_own(name)                   whether a call is the executor's own file tool: its records exact
    CHANGING                             the kinds that change a file

A block is what Chat's files panel shows of a touch (lines read, a change at its lines, a search's matches, a note).
"""

import re
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple, cast

from lighthouse.utils.files import readings
from lighthouse.utils.files.readings import Shape
from lighthouse.utils.files.shell import GLOB, resolve_path, shell_changes

CONTEXT = 2                 # the lines known around a change shown with it
COMMAND_OUTPUT = 4000       # the most of an edit's text sent where it is not placed
LINE_CHARS = 400            # the most of one line's text sent
MAX_ROWS = 4000             # the most lines one write shows
#: How a record of the executor's says what it did (`how`), as a touch's kind.
RECORDED_KINDS = {"read": "read", "hit": "hit", "created": "write", "modified": "edit", "deleted": "delete"}
CHANGING = ("write", "edit", "delete")
#: The executor's tools that record what they did to files (records.py): every one but its commands' (`run`, `output`,
#: `input`, `stop`, `running`), of which it records none.
_EXECUTOR = re.compile(r"(?:^|_)executor_(?!(?:run|output|input|stop|stop_agent|running)$)\w+$")

Touch = Dict[str, Any]


def executor_own(name: Any) -> bool:
    """Whether a call (its tool's name: `executor_write`, `mcp__ag-apps__executor_write`) is one of the executor's own
    file tools, whose records (`file_touched`, by the call's id) are exactly what it did."""
    return isinstance(name, str) and _EXECUTOR.search(name) is not None


def _l(v: Any) -> List[Any]:
    return cast(List[Any], v) if isinstance(v, list) else []


def _d(v: Any) -> Dict[str, Any]:
    return cast(Dict[str, Any], v) if isinstance(v, dict) else {}


def _cut(s: str, n: int) -> str:
    return s[:n]


def runs(numbered: Sequence[Any]) -> List[Tuple[int, List[str]]]:
    """Numbered lines ([(n, text)]) as runs of consecutive lines: [(first, [text, ...])]."""
    out: List[Tuple[int, List[str]]] = []
    for n, t in numbered:
        if out and out[-1][0] + len(out[-1][1]) == n:
            out[-1][1].append(t)
        else:
            out.append((n, [t]))
    return out


def unsplit(shell: bool, text: str) -> Dict[str, Any]:
    """A read whose lines are not told apart from the rest of the output: the output, said so."""
    t = (text or "").rstrip("\n")
    if not t:
        return {"t": "note", "text": "read, but the output was empty"}
    note = ("the command's full output, with this file's lines somewhere in it" if shell
            else "the call's full output, without line numbers")
    return {"t": "output", "note": note, "lines": t.split("\n")}


class Sheet:
    """A file's lines as the turn's calls saw them: {line number: text}."""

    def __init__(self) -> None:
        self.rows: Dict[int, str] = {}

    def text(self, n: int) -> Optional[str]:
        return self.rows.get(n)

    def replace(self, at: int, old: List[str], new: List[str]) -> None:
        """Lines at..at+len(old)-1 replaced by `new`, the lines after moved along."""
        shift, end = len(new) - len(old), at + len(old)
        rows = {(n if n < at else n + shift): t for n, t in self.rows.items() if n < at or n >= end}
        rows.update({at + i: t for i, t in enumerate(new)})
        self.rows = rows


def place(known: Sheet, old: str, new: str) -> Optional[Tuple[int, List[str], List[str]]]:
    """Where `old` is among the lines known of a file: (its first line, the whole lines it lies in, those lines with
    `new` in its place), or None where it is not there in full."""
    if not old:
        return None
    k = len(old.split("\n"))
    head = old.split("\n")[0]
    for a in sorted(known.rows):
        if head not in known.rows[a]:
            continue
        span: List[str] = []
        for i in range(k):
            t = known.text(a + i)
            if t is None:
                break
            span.append(t)
        if len(span) < k:
            continue
        joined = "\n".join(span)
        i = joined.find(old)
        if i < 0 or i > len(span[0]) or i + len(old) < len(joined) - len(span[-1]):
            continue
        return a, span, (joined[:i] + new + joined[i + len(old):]).split("\n")
    return None


class Reading:
    """A turn's calls read in order (module doc): the lines each read or wrote of a file known for the next's edits."""

    def __init__(self, cwd: str) -> None:
        self.cwd = cwd
        self.known: Dict[str, Sheet] = {}

    def knows(self, path: str) -> Sheet:
        s = self.known.get(path)
        if s is None:
            s = self.known[path] = Sheet()
        return s

    def loaded(self, path: str, rows: Sequence[Any]) -> None:
        for n, line in rows:
            self.knows(path).rows[n] = line

    # ---------------------------------------------------------------- a call

    def call(self, part: Dict[str, Any], result: Optional[Dict[str, Any]],
             recorded: Optional[List[Dict[str, Any]]] = None) -> List[Touch]:
        """What the call did to files (module doc): [Touch], in the order it did it. `recorded`: the executor's
        records of it (`executor_own`), each {path, how, checked, detail} -- read for it in place of its words (none:
        its words, as any call's)."""
        if recorded:
            return self._recorded(part, result or {}, recorded)
        v = readings.view(part)
        shape = v.get("shape")
        error = bool(result and result.get("error"))
        own = readings.call_reading(part, self.cwd)
        found = readings.result_reading(part, result, self.cwd) if result is not None else {}
        out: List[Touch] = []
        if shape == Shape.READ and own.get("read"):
            file = str(own["read"])
            got = [] if error else _l(found.get("lines"))
            self.loaded(file, got)
            blocks: List[Dict[str, Any]] = []
            if result is not None and not error and (result.get("text") or "").strip() == "[image]" \
                    and result.get("row_id") is not None:
                blocks.append({"t": "image", "row_id": result["row_id"], "id": part.get("id")})
            blocks += [{"t": "lines", "start": first, "lines": lines} for first, lines in runs(got)]
            out.append(_touch(file, "read", blocks))
        elif shape in (Shape.WRITE, Shape.EDIT, Shape.PATCH):
            for file, old, new, whole in _l(own.get("edits")):
                out.append(self._change(str(file), old, str(new), bool(whole), error))
        elif shape == Shape.SHELL:
            shell = _d(own.get("shell"))
            reads = _l(shell.get("reads") if result is None else found.get("reads"))
            for file, how, n, got in reads:
                if how == "lines" and n is not None:
                    for i, line in enumerate(_l(got)):
                        self.knows(file).rows[n + i] = line
                elif how == "hit" and isinstance(n, int) and n not in self.knows(file).rows:
                    self.knows(file).rows[n] = got
            for file, how, what in _l(shell.get("changes")):
                if how == "write":
                    out.append(self._change(file, None, str(what), True, error))
                elif how == "pairs":
                    for old, new in _l(what):
                        out.append(self._change(file, str(old), str(new), False, error))
                elif how == "deleted":
                    self.known.pop(file, None)
                    out.append(_touch(file, "delete", [] if error else [{"t": "note", "text": f"deleted by {what}"}]))
                elif how == "append":
                    out.append(_touch(file, "edit", [] if error else [
                        {"t": "append", "lines": _cut(str(what), COMMAND_OUTPUT).split("\n")}]))
                else:
                    if not error:
                        self.known.pop(file, None)
                    out.append(_touch(file, "edit", [] if error else [
                        {"t": "note", "text": f"changed by {what} at unknown lines"}]))
            noted: Set[str] = set()
            shown = readings.shown(result)
            for file, how, n, got in reads:
                if how == "hit":
                    out.append(_touch(file, "hit", [{"t": "hits", "rows": [[n, _cut(str(got or ""), LINE_CHARS)]]}]))
                elif how == "maybe":
                    blocks = [] if file in noted else [
                        {"t": "note", "text": "searched together with other files, so its matches can't be told apart"}]
                    noted.add(file)
                    out.append(_touch(file, "hit", blocks))
                elif how == "lines":
                    out.append(_touch(file, "read", [{"t": "lines", "start": n, "lines": _l(got)}]))
                else:
                    out.append(_touch(file, "read", [unsplit(True, shown)]))
        elif shape == Shape.SEARCH:
            for file, n, line in _l(found.get("hits")):
                out.append(_touch(file, "hit", [{"t": "hits", "rows": [[n, _cut(str(line or ""), LINE_CHARS)]]}]
                                  if n is not None else [{"t": "note", "text": "listed by name"}]))
        return out

    def _change(self, file: str, old: Optional[str], new: str, whole: bool, error: bool) -> Touch:
        """A write (`whole`: the file's whole text) or an edit (`old` replaced by `new`) of `file`, placed among the
        lines known of it: at their lines, with those around it, where `old` is found there in full."""
        kind = "write" if whole else "edit"
        if error:
            return _touch(file, kind, [])
        k = self.knows(file)
        if whole:
            lines = new.split("\n")
            created = not k.rows
            s = self.known[file] = Sheet()
            s.rows = {i + 1: t for i, t in enumerate(lines)}
            return _touch(file, kind, [{"t": "write", "lines": [_cut(t, LINE_CHARS) for t in lines[:MAX_ROWS]],
                                        "cut": max(0, len(lines) - MAX_ROWS), "created": created}], created=created)
        spot = place(k, old or "", new)
        if spot is None:
            return _touch(file, kind, [{"t": "diff", "at": None, "old": _cut(old or "", COMMAND_OUTPUT).split("\n"),
                                        "new": _cut(new, COMMAND_OUTPUT).split("\n"), "above": [], "below": []}])
        at, before, after = spot
        above = [[n, k.rows[n]] for n in range(at - CONTEXT, at) if n in k.rows]
        below = [[n + len(after) - len(before), k.rows[n]] for n in range(at + len(before), at + len(before) + CONTEXT)
                 if n in k.rows]
        k.replace(at, before, after)
        return _touch(file, kind, [{"t": "diff", "at": at, "old": before, "new": after, "above": above, "below": below}])

    # ---------------------------------------------------------------- the executor's records

    def _recorded(self, part: Dict[str, Any], result: Dict[str, Any], rows: List[Dict[str, Any]]) -> List[Touch]:
        """What the executor recorded its file tool did (records.py's shapes), each as a touch; the lines it read or
        wrote known for the turn's next edits."""
        out: List[Touch] = []
        shell = readings.view(part).get("shape") == Shape.SHELL
        for t in rows:
            file, how, d = t.get("path"), t.get("how"), _d(t.get("detail"))
            if not isinstance(file, str) or how not in RECORDED_KINDS:
                continue
            checked = None if t.get("checked") is None else bool(t["checked"])
            blocks: List[Dict[str, Any]] = []
            if how == "read":
                for first, lines in _l(d.get("lines")):
                    if first is not None:
                        for i, line in enumerate(_l(lines)):
                            self.knows(file).rows[first + i] = line
                if d.get("image") and result.get("row_id") is not None:
                    blocks.append({"t": "image", "row_id": result["row_id"], "id": part.get("id")})
                elif d.get("unsplit"):
                    blocks.append(unsplit(shell, readings.shown(result)))
                blocks += [{"t": "lines", "start": first, "lines": lines} for first, lines in _l(d.get("lines"))]
            elif how == "hit":
                if d.get("listed"):
                    blocks.append({"t": "note", "text": "listed by name"})
                if d.get("hits"):
                    blocks.append({"t": "hits", "rows": d["hits"]})
            elif how == "created":
                if not d.get("cut") and not d.get("light"):
                    s = self.known[file] = Sheet()
                    s.rows = {i + 1: line for i, line in enumerate(_l(d.get("lines")))}
                b: Dict[str, Any] = {"t": "write", "lines": _l(d.get("lines")), "cut": d.get("cut") or 0, "created": True}
                if d.get("light"):           # (the list's: its lines counted, not read)
                    b = {"t": "write", "lines": [], "cut": d.get("cut") or 0, "created": True, "n": d.get("n") or 0,
                         "last": d.get("last")}
                blocks.append(b)
            elif how == "modified":
                self.known.pop(file, None)
                hunks = [_d(h) for h in _l(d.get("hunks"))]
                for h in hunks:
                    if h.get("more"):
                        blocks.append({"t": "note", "text": "more changes not shown"})
                    else:
                        blocks.append({"t": "diff", "at": h.get("at"), "old": h.get("old") or [],
                                       "new": h.get("new") or [], "above": h.get("above") or [],
                                       "below": h.get("below") or []})
                if not hunks:
                    blocks.append({"t": "note", "text": "changed at unknown lines. It wasn't seen before or isn't text."})
            else:
                self.known.pop(file, None)
                blocks.append({"t": "note", "text": "deleted"})
            out.append(_touch(file, RECORDED_KINDS[how], blocks, created=how == "created", checked=checked))
        return out


#: What a command that changes a file holds, one of (shell.py's `shell_changes`): one with none of it changes none
_WRITES = re.compile(r">|\btee\b|\bsed\b|\brm\b|\bunlink\b|\bmv\b|\bcp\b|python")
#: How a command changed a file (shell_changes' `how`), as `changed` says it
_SHELL_HOW = {"write": "created", "deleted": "deleted"}


def changed(part: Dict[str, Any], cwd: str = "") -> List[Tuple[str, str]]:
    """The files a call says it changes, their paths read from `cwd` (the session's; a command's own first): [(path, how)], how
    "created" (a write of a file's whole text), "modified" or "deleted" -- what `Reading.call` finds it changes, but
    with no lines worked out, and a command's parsed only where it may change a file (`_WRITES`): for a reader of many
    calls (files.py's `writers`)."""
    v = readings.view(part)
    shape = v.get("shape")
    if shape == Shape.WRITE and isinstance(v.get("path"), str) and v["path"]:
        return [(resolve_path(v["path"], cwd), "created")]
    if shape == Shape.EDIT and isinstance(v.get("path"), str) and v["path"]:
        return [(resolve_path(v["path"], cwd), "modified")]
    if shape == Shape.PATCH:
        edits: List[Any] = readings.call_reading(part, cwd).get("edits") or []
        return list(dict.fromkeys((str(e[0]), "created" if e[3] else "modified") for e in edits))
    if shape == Shape.SHELL:
        line, workdir = readings.command(part)
        if not line or not _WRITES.search(line):
            return []
        here = resolve_path(workdir, cwd) if workdir else cwd
        found: List[Tuple[Any, Any, Any]] = shell_changes(line, here)[0]
        return [(str(p), _SHELL_HOW.get(str(how), "modified")) for p, how, _ in found if not GLOB.search(str(p))]
    return []


def _touch(path: str, kind: str, blocks: List[Dict[str, Any]], created: bool = False,
           checked: Optional[bool] = None) -> Touch:
    return {"path": path, "kind": kind, "blocks": blocks, "created": created, "checked": checked}
