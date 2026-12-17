"""A turn's files and commands, as Chat's files panel shows them (DESIGN.md, "Step 36", "Step 39"): read by a filter,
next to the data -- each file by what the turn's calls say they did to it (call_files.py: a read's lines, a write's or
an edit's text placed among the lines the turn saw, a command's own writes and what it printed of a file, a search's
matches; the executor's own records of its file tools, exact), each command by its call and its result (a lighthouse_exec
program's, its commands as the platform recorded them: programs.py). What a command changed without saying so -- a
build's output, what git wrote -- is not among them (step 39: no watcher's records, no git's).

    turn_files(group, agent, start, ...)     `files` of the group's database (AgentAPI's turn_files)
    turn_file(group, agent, start, ..., path)  `file` of it (AgentAPI's turn_file)
    turn_counts(group, agent, starts, end)   `counts` of it (AgentAPI's turn_counts): what each of a run of turns did,
                                             {row, calls, replied} -- for the turns Chat holds by their messages alone
    files(conn, channel, span, cwd, part)    {files, commands, count}: every file the turn's calls touched, without its
                                             lines (each source's `blocks` left out, `created` said), and every call it
                                             made -- or the part of them Chat draws or opens (PARTS: the latest commands'
                                             lines and the others' kinds first, a run of commands' lines, one command
                                             whole, the files), of the turn read once (`listed`, kept a while)
    file(conn, channel, span, cwd, path)     {path, sources}: the file's sources, each with its lines (`blocks`), cut as
                                             the turn's files are; sources None where the turn touched no such file

What the turn is, `Span`: the row its message is at, the next turn's (None: the latest turn), the turn before's (the
notes stored ahead of its message are read back to there), and where its calls' results that came late are looked for
up to (the turn LATE_TURNS after its next one; None: to the newest). Each file's sources -- the calls that touched it,
each with what it did -- and its lines counted, as @lighthouse/turns' files.ts (ported from lighthouse/agents/view/files.py in
step 11b phase 3) made them of the calls' readings until step 36.
"""

import difflib
import json
import os
import re
import sqlite3
import threading
from dataclasses import dataclass
from typing import Any, Dict, FrozenSet, List, Optional, Sequence, Set, Tuple, cast

from lighthouse.agents import db as store
from lighthouse.agents import log as agent_log
from lighthouse.agents.execution import harnesses
from lighthouse.agents.knowledge.history import call_files, calls as readings, events, parts as view_parts, program_index, programs
from lighthouse.agents.model import agent as kept_agents, event_types, harness_history, message_types
from lighthouse.agents.model.agent import GroupId

COMMAND_OUTPUT = 4000       # the most of a command's output, and of a call's input or view, sent (parts.ts's)
LINE_CHARS = 400            # the most of one line's text sent
MAX_ROWS = 4000             # the most lines one file shows in a turn
AHEAD_ROWS = 256            # the rows before a turn's message first looked through for the notes stored ahead of it
READ_LIMIT = 5000
TOLD = ("environment_update", "context_stream")
#: What of the agent's own is kept though the harness took it back (esc.ts's AGENTS_OWN).
AGENTS_OWN = ("agent_message", "agent_reasoning", "tool_call", "tool_output")
REPLIES = ["reply_part", "reply_end", "model_call"]
#: What a turn's events are read without: every record (its touches read by their calls' ids, apart).
SKIP = sorted(events.RECORDS)


@dataclass(frozen=True)
class Span:
    """Which turn (module doc): its message's row; the next turn's (None: the latest); the turn before's; where results
    that came late are looked for up to (None: to the newest); the rows the context leaves out (events the harness took
    back: none of them read, but the agent's own -- esc.ts's AGENTS_OWN)."""
    start: int
    next: Optional[int] = None
    floor: int = 0
    late: Optional[int] = None
    left_out: FrozenSet[int] = frozenset()


# ---------------------------------------------------------------- reads

def _read(conn: sqlite3.Connection, channel: str, after: int, before: Optional[int] = None,
          types: Optional[List[str]] = None, skip: Optional[List[str]] = None) -> List[Dict[str, Any]]:
    """The channel's events after row `after` and before `before`, whole (no preview), without their readings."""
    out: List[Dict[str, Any]] = []
    while True:
        got = events.page(conn, channel, after=after, before=before, types=types, skip=skip, limit=READ_LIMIT,
                          preview=None)
        out += got["events"]
        if not got["more"]:
            return out
        after = got["next"]


#: What of a touch the list reads: its own fields, and of its lines only what counts them -- not the lines.
_LIGHT = ("json_extract(e.payload_json, '$.call'), json_extract(e.payload_json, '$.path'), "
          "json_extract(e.payload_json, '$.how'), json_extract(e.payload_json, '$.checked'), "
          "json_extract(e.payload_json, '$.named'), "
          "CASE WHEN json_extract(e.payload_json, '$.how') = 'modified' THEN json_extract(e.payload_json, '$.detail.hunks') END, "
          "json_extract(e.payload_json, '$.detail.cut'), json_array_length(e.payload_json, '$.detail.lines'), "
          "json_extract(e.payload_json, '$.detail.lines[#-1]'), json_extract(e.payload_json, '$.detail.listed'), "
          "json_extract(e.payload_json, '$.detail.image'), json_extract(e.payload_json, '$.detail.unsplit')")


def _touches(conn: sqlite3.Connection, channel: str, ids: List[str], path: Optional[str]) -> Dict[str, List[Dict[str, Any]]]:
    """The executor's records of what its file tools `ids` did (call_files.py's `executor_own`), by call, oldest first:
    each {row, call, path, how, checked, named, detail} -- its detail whole for the file `path` alone, else only what
    counts its lines (`_light`) -- by the records' ids ("file_touched:<call>:<how>:<path>"), from the index of ids
    alone."""
    out: Dict[str, List[Dict[str, Any]]] = {}
    for cid in dict.fromkeys(ids):
        lo, hi = f"file_touched:{cid}:", f"file_touched:{cid};"
        if path is not None:
            rows = conn.execute("SELECT e.row_id, e.payload_json FROM events e WHERE e.event_id >= ? AND e.event_id < ? "
                                "AND ifnull(e.p_channel, '') = ? AND json_extract(e.payload_json, '$.path') = ?",
                                (lo, hi, channel, path)).fetchall()
            got = [_touch(r, json.loads(raw)) for r, raw in rows]
        else:
            rows = conn.execute(f"SELECT e.row_id, {_LIGHT} FROM events e WHERE e.event_id >= ? AND e.event_id < ? "
                                "AND ifnull(e.p_channel, '') = ?", (lo, hi, channel)).fetchall()
            got = [_light(r) for r in rows]
        for t in got:
            if t["call"]:
                out.setdefault(t["call"], []).append(t)
    for ts in out.values():
        ts.sort(key=lambda t: t["row"])
    return out


def _flag(v: Any) -> Optional[int]:
    return None if v is None else (1 if v else 0)


def _d(v: Any) -> Dict[str, Any]:
    """`v` where it is an object (JSON's), else an empty one."""
    return cast(Dict[str, Any], v) if isinstance(v, dict) else {}


def _l(v: Any) -> List[Any]:
    """`v` where it is a list (JSON's), else an empty one."""
    return cast(List[Any], v) if isinstance(v, list) else []


def _s(v: Any) -> str:
    """`v` where it is a string, else ""."""
    return v if isinstance(v, str) else ""


def _touch(row: int, raw: Any) -> Dict[str, Any]:
    t = _d(raw)
    return {"row": row, "call": str(t["call"]) if t.get("call") else None, "path": t.get("path"), "how": t.get("how"),
            "checked": _flag(t.get("checked")), "named": _flag(t.get("named")), "detail": _d(t.get("detail"))}


def _light(r: Tuple[Any, ...]) -> Dict[str, Any]:
    row, call, path, how, checked, named, hunks, cut, n, last, listed, image, unsplit = r
    detail: Dict[str, Any] = {"light": True}
    if hunks is not None:
        detail["hunks"] = json.loads(hunks)
    if cut is not None:
        detail["cut"] = cut
    if n is not None:
        detail["n"], detail["last"] = n, last
    for k, v in (("listed", listed), ("image", image), ("unsplit", unsplit)):
        if v:
            detail[k] = v
    return {"row": row, "call": str(call) if call else None, "path": path, "how": how, "checked": _flag(checked),
            "named": _flag(named), "detail": detail}


# ---------------------------------------------------------------- what a call shows

def _cut(s: str, n: int) -> str:
    return s[:n]


def _first_line(command: str) -> str:
    return re.sub(r"^cd \S+ && ", "", command.split("\n")[0])


def _view(p: Dict[str, Any]) -> Dict[str, Any]:
    return _d(p.get("view"))


def _command(p: Dict[str, Any]) -> str:
    v = _view(p)
    return str(v.get("command") or "") if v.get("shape") == "shell" else ""


def _shown(r: Optional[Dict[str, Any]]) -> str:
    """A result's output as the call printed it (its harness's own lines about the run taken off, where it says them)."""
    if not r:
        return ""
    return str((r.get("shown") if "shown" in r else r.get("text")) or "")


def _call_view(p: Dict[str, Any]) -> Dict[str, Any]:
    """A call as its source shows it: its tool, its input and its view, clipped (parts.ts's callView)."""
    return {"name": p.get("name"), "input": view_parts.clip(p.get("input"), COMMAND_OUTPUT),
            "view": view_parts.clip(_view(p), COMMAND_OUTPUT)}


def _program(p: Dict[str, Any]) -> Dict[str, Any]:
    """Which lighthouse_exec program a command is of (calls.py's `opened`: {id, n, of, text, error}, its first also its
    code and what it printed), as the list sends it: its code and its output cut as a call's input and output are."""
    out = {k: p[k] for k in ("id", "n", "of", "text", "error", "running") if k in p}
    for k in ("code", "output"):
        if isinstance(p.get(k), str):
            out[k] = _cut(p[k], COMMAND_OUTPUT)
    return out


def _light_program(c: Dict[str, Any]) -> Dict[str, Any]:
    """A command's program as its kind or its line carries it (`_kind`, `_line`): which, and its row's line -- not its
    code nor what it printed, its first command's whole (`one`)."""
    p = _d(c.get("program"))
    identity = {"id": c["id"]} if c.get("id") else {}
    return {**identity, "program": {k: p[k] for k in ("id", "n", "of", "text", "error", "running") if k in p}} if p else identity


def _matched(a: List[Any], b: List[Any]) -> int:
    return sum(m.size for m in difflib.SequenceMatcher(None, a, b, autojunk=False).get_matching_blocks())


def changed(blocks: List[Dict[str, Any]]) -> Optional[List[int]]:
    """A source's lines added and removed, by its blocks (file-lines.ts's `changed`: as difflib counts a change)."""
    added = removed = 0
    counted = False
    for b in blocks:
        if b.get("t") == "diff":
            old, new = _l(b.get("old")), _l(b.get("new"))
            k = _matched(old, new)
            removed += len(old) - k
            added += len(new) - k
            counted = True
        elif b.get("t") == "append" or (b.get("t") == "write" and b.get("created")):
            if "n" in b:                                   # (the list's: counted, its lines not read)
                n, ends = b["n"], 1 if not b.get("cut") and b["n"] > 0 and b.get("last") == "" else 0
            else:
                lines = _l(b.get("lines"))
                n, ends = len(lines), 1 if not b.get("cut") and lines and lines[-1] == "" else 0
            added += n + (b.get("cut") or 0) - ends
            counted = True
    return [added, removed] if counted else None


def _plus(a: Optional[List[int]], b: Optional[List[int]]) -> Optional[List[int]]:
    if a is None:
        return list(b) if b is not None else None
    return a if b is None else [a[0] + b[0], a[1] + b[1]]


# ---------------------------------------------------------------- the turn's record

#: The executor's tool that runs a command, as an agent's harness names it after its MCP prefix; and the most of a
#: command line its `executor.ran` record keeps (the executor's commands.py: its label).
EXECUTOR_RUN, RAN_COMMAND = "executor_run", 2000


def _tool(call: Dict[str, Any]) -> str:
    """An app's tool a call is of, as "<app>_<tool>" (its name after the platform's MCP prefix); "": a harness's own
    tool, or another server's."""
    name = str(call.get("name") or "")
    return message_types.bare(name) if re.match(r"mcp__ag[-_]apps__\w", name) else ""


def _ended_records(conn: sqlite3.Connection, channel: str, after: int,
                   before: Optional[int]) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """What the channel's apps recorded of their calls after row `after` and before row `before` (None: to the
    newest), oldest first: the executor's commands ended
    ([{row, command, cwd, code, call}]: `executor.ran`) and each app's tool called ([{row, tool: "<app>_<tool>", ok,
    call}]: the platform's `app_call`, its app the record's property -- none read from a store that keeps none);
    `call`, the agent's own call a record says it is of (None: none said)."""
    ran: List[Dict[str, Any]] = []
    called: List[Dict[str, Any]] = []
    cols = agent_log.columns(conn, "events")
    app, of_call = ("e.p_app" if "p_app" in cols else "NULL"), ("e.p_call" if "p_call" in cols else "NULL")
    try:
        rows = conn.execute(
            f"SELECT e.row_id, t.name, e.payload_json, {app}, {of_call} FROM events e JOIN event_types t ON t.event_type_id = "
            f"e.event_type_id WHERE ifnull(e.{agent_log.CHANNEL}, '') = ? AND e.row_id > ? AND e.row_id < ? AND t.name IN (?, ?) "
            "ORDER BY e.row_id", (channel, after, before if before is not None else 1 << 62, event_types.EXECUTOR_RAN, event_types.APP_CALL)).fetchall()
    except sqlite3.Error:
        return ran, called
    for row, name, raw, of, call in rows:
        try:
            p = _d(json.loads(raw))
        except ValueError:
            continue
        if name == event_types.EXECUTOR_RAN:
            ran.append({"row": row, "command": str(p.get("command") or ""), "cwd": p.get("cwd"),
                        "code": p.get("code") if isinstance(p.get("code"), int) else None, "call": call})
        elif of and isinstance(p.get("tool"), str):
            called.append({"row": row, "tool": f"{of}_{p['tool']}", "ok": bool(p.get("ok")), "call": call})
    return ran, called


class _Rec:
    """The turn's files and commands as they are made (file-record.ts's Rec): each file's sources, every call."""

    def __init__(self) -> None:
        self.files: Dict[str, Dict[str, Any]] = {}
        self.commands: List[Dict[str, Any]] = []
        self.current: Optional[Dict[str, Any]] = None
        self.at_call: Optional[float] = None

    def file(self, p: str) -> Dict[str, Any]:
        f = self.files.get(p)
        if f is None:
            f = self.files[p] = {"path": p, "sources": [], "kinds": set(), "created": False}
        return f

    def source(self, f: Dict[str, Any], via: str, kind: str, call: Optional[Dict[str, Any]], error: bool) -> int:
        """A call that touched `f`: the same call again is one."""
        last = f["sources"][-1] if f["sources"] else None
        f["kinds"].add(kind)
        if self.current is not None and f["path"] not in self.current["files"]:
            self.current["files"].append(f["path"])
        if last is not None and last["call"] is call:
            last["kinds"] = sorted(set(last["kinds"]) | {kind})
            return len(f["sources"]) - 1
        f["sources"].append({"via": via, "kind": kind, "kinds": [kind], "error": error, "call": call, "blocks": [],
                             "at": self.at_call})
        return len(f["sources"]) - 1

    def checked(self, f: Dict[str, Any], src: int, checked: bool) -> None:
        s = f["sources"][src]
        s["checked"] = checked if s.get("checked") is None else bool(s["checked"]) and checked

    @staticmethod
    def block(f: Dict[str, Any], src: int, b: Dict[str, Any]) -> None:
        blocks = f["sources"][src]["blocks"]
        if b.get("t") == "hits" and blocks and blocks[-1].get("t") == "hits":
            blocks[-1]["rows"].extend(b["rows"])
        else:
            blocks.append(b)


class _Pass:
    """One turn's pass (files.ts's `filesOf`, of the hook's records alone)."""

    def __init__(self, conn: sqlite3.Connection, channel: str, cwd: str) -> None:
        self.conn, self.channel, self.cwd = conn, channel, cwd
        self.programs = events.ProgramRows(conn, channel)
        self.harness = events.agent_harness(conn, channel)
        self.switches = harness_history.boundaries(conn, channel)
        self.rec = _Rec()
        #: Its commands alone made, not its files (`counts`): no call's files read.
        self.counting = False
        self.reading = call_files.Reading(cwd)

    def apply(self, rec: Optional[_Rec], part: Dict[str, Any], result: Optional[Dict[str, Any]],
              touches: Dict[str, List[Dict[str, Any]]]) -> None:
        """One call (files.ts's `apply`): its command, and what it did to files (call_files.py) -- read of a call not
        the turn's too (`rec` None), for the lines it knows of a file."""
        v = _view(part)
        ended = cast(Optional[Dict[str, Any]], part.get("_ended")) if result is None else None
        error = bool(result and result.get("error")) or bool(ended and ended.get("error"))
        view = _call_view(part) if rec is not None else {}
        if rec is not None:
            rec.current = None if v.get("shape") == "todo" else {
                **({"id": part["id"]} if part.get("id") else {}),
                "text": readings.label(part, self.cwd), "error": error, "running": result is None and ended is None, "call": view,
                "output": _cut(str(result.get("printed") if result and "printed" in result else
                                   _shown(result) if result else part.get("_so_far") or ""), COMMAND_OUTPUT),
                "exit": (result or ended or {}).get("exit"), "took": (result or {}).get("took"), "files": [],
                **({"program": _program(part["program"])} if part.get("program") else {})}
            if rec.current is not None:
                rec.commands.append(rec.current)
        if self.counting:
            return
        recorded = touches.get(str(part.get("id"))) \
            if part.get("id") and result is not None and call_files.executor_own(part.get("name")) else None
        got = self.reading.call(part, result, recorded)
        if rec is None or not got:
            return
        desc = _s(v.get("description"))
        command = _command(part)
        via = _cut(desc.strip(), 200) or (_cut(_first_line(command), 200) if command else str(part.get("name") or ""))
        for t in got:
            f = rec.file(t["path"])
            src = rec.source(f, via, t["kind"], view, error)
            if t["checked"] is not None:
                rec.checked(f, src, t["checked"])
            for b in t["blocks"]:
                rec.block(f, src, b)
            if t["created"]:
                f["created"] = True

    def run(self, span: Span, path: Optional[str]) -> _Rec:
        """The turn's files and commands made (files.ts's `filesOf`, files-read.ts's `turnFiles`): of the file `path`
        alone, its touches read whole; else of every file, its touches read light."""
        ahead = self.ahead(span)
        main = _read(self.conn, self.channel, span.start - 1, None if span.next is None else span.next + 1, skip=SKIP)
        main = [e for e in main if self.kept(e, span)]
        evs = ahead + main
        first = len(ahead)
        nxt: Optional[int] = None
        last_conv = span.start
        for i, e in enumerate(evs[first:], first):
            if e["row"] == span.next:
                nxt = i
            elif e["type"] not in TOLD:
                last_conv = max(last_conv, e["row"])
        mine = {str(p["id"]) for e in main if e["row"] != span.next for p in e["parts"]
                if p.get("kind") == "call" and p.get("id")}
        answered = {str(p["id"]) for e in main for p in e["parts"] if p.get("kind") == "result" and p.get("id")}
        if span.next is not None:
            missing = mine - answered
            if missing:                     # results that came after the turn's end: through the next LATE_TURNS turns
                for e in _read(self.conn, self.channel, span.next, span.late, skip=SKIP):
                    if not self.kept(e, span):
                        continue
                    got = [p for p in e["parts"] if p.get("kind") == "result" and str(p.get("id")) in missing]
                    if got:
                        evs.append({**e, "parts": got})
        else:                               # the latest turn: the answer's pieces after its newest event, not stored yet
            evs += _pending(_read(self.conn, self.channel, last_conv, types=REPLIES))
        runs: Dict[str, Dict[str, Any]] = {}
        runtime = _read(self.conn, self.channel, span.start - 1, span.next,
                        types=[event_types.EXEC_STARTED, event_types.EXEC_ENDED])
        runtime = [e for e in runtime if any(p.get("kind") == "call" for p in e["parts"])]
        if runtime:
            evs += runtime
            evs.sort(key=lambda e: (e["row"] or e.get("_source_row", 0)))
            first = next((i for i, e in enumerate(evs) if (e["row"] or e.get("_source_row", 0)) >= span.start),
                         len(evs))
            nxt = next((i for i, e in enumerate(evs) if span.next is not None and e["row"] == span.next), None)
            for e in runtime:
                run = e["payload"]["run"]
                runs[run] = self.programs.details(run)
        return self.made(evs, first, nxt, path, runs)

    @staticmethod
    def kept(e: Dict[str, Any], span: Span) -> bool:
        """Whether an event is the conversation's, and not one the context leaves out (files-read.ts's `conv`)."""
        return not events.is_record(e["type"]) and (e["row"] not in span.left_out or e["type"] in AGENTS_OWN)

    def ahead(self, span: Span) -> List[Dict[str, Any]]:
        """The notes stored just ahead of the turn's message: back from it until an event of another kind."""
        out: List[Dict[str, Any]] = []
        before, size = span.start, AHEAD_ROWS
        while before > span.floor + 1:
            after = max(span.floor, before - size)
            got = [e for e in _read(self.conn, self.channel, after, before, skip=SKIP + ["file_touched"])
                   if self.kept(e, span)]
            k = len(got)
            while k > 0 and all(p.get("kind") == "note" for p in got[k - 1]["parts"]):
                k -= 1
            out = got[k:] + out
            if k > 0 or after <= span.floor:
                break
            before, size = after + 1, size * 4
        return out

    def ended(self, items: List[Tuple[str, bool, Any]], before: Optional[int]) -> None:
        """A script's calls of an app's tools that no result ends, though they are over: each marked (`_ended`:
        {error, exit}) by the record its app's own call left. A script that yielded (codex's code mode) ends, for its
        transcript, only at a `wait` on it that says so; the agent that never waits on it again leaves its calls with
        no result -- running, for every reader, as long as its turn is. What says such a call is over is not the
        harness's: a command (`executor_run`), its executor's `executor.ran` in this channel, of the same command line
        where it ran (its code the call's `exit`); any other tool of an app, the platform's `app_call` of that app's
        tool in this channel (not ok: failed). A record that names its call (the call's own `call`, given to its
        tool) ends that call alone, where one call has that name and one record of its tool says it. No other record
        says which call it is of, so the calls of one kind (a command: the same line in the same folder, both said;
        any other: the same tool) and their records are read in the order they came: a record is of a call made
        before it that has none yet -- those with a result counted too, a record of theirs no other call's -- and
        one with no such call is another's, counting for no call after it. A call is over where a record leaves no
        call of its kind without one: fewer records than calls, which ended is not known, none is marked. Calls at
        work together whose records differ and cannot be told apart: commands end with no code; of other calls, one
        failed and which is not known, none is marked. A command that does not say where it runs is left as it is, and so is every
        command of the same line in the turn: a record of that line may be its.
        Only the call is ended: no other call of its script, nor the
        script. A call that is no script's, and a program's (ended by its run's own records), are left as they are;
        a result that comes later (a wait at last) is the call's, the mark not read. The records read are the
        turn's: those before the next turn's message (`before`; None: the latest turn, to the newest)."""
        calls = [x[0] for kind, _mine, x in items if kind == "call" and _tool(x[0])]
        answered = {id(x[0]) for kind, _mine, x in items if kind == "call" and x[1] is not None}
        open_ = [c for c in calls if id(c) not in answered and c.get("_scripted")]
        if not open_:
            return
        ran, called = _ended_records(self.conn, self.channel, min(int(c.get("_row") or 0) for c in calls), before)
        if not ran and not called:
            return
        def mine(c: Dict[str, Any]) -> bool:
            return id(c) not in answered and bool(c.get("_scripted"))

        def row_of(c: Dict[str, Any]) -> int:
            return int(c.get("_row") or 0)

        kinds: Dict[Tuple[Any, ...], List[Dict[str, Any]]] = {}
        named: Dict[str, List[Dict[str, Any]]] = {}
        unplaced: Set[str] = set()
        for c in calls:
            tool, given = _tool(c), agent_log.obj(c.get("input"))
            name = given.get("call")
            if isinstance(name, str) and name:           # its records name it: no other's, and no other record its
                named.setdefault(name, []).append(c)
                continue
            if tool == EXECUTOR_RUN:
                shown, where = given.get("shown"), given.get("cwd")
                line = shown if isinstance(shown, str) and shown.strip() else str(given.get("command") or "")
                if not isinstance(where, str) or not where.startswith("/"):
                    unplaced.add(line[:RAN_COMMAND])     # where it ran not said: no record is its for sure, and
                    continue                             # one of that line anywhere may be its
                key: Tuple[Any, ...] = (tool, line[:RAN_COMMAND], os.path.normpath(where))
            else:
                key = (tool,)
            kinds.setdefault(key, []).append(c)
        for name, same in named.items():                 # one call of that name, one record of its tool: its own
            c = same[0]
            tool = _tool(c)
            theirs = [r for r in (ran if tool == EXECUTOR_RUN else called)
                      if r["call"] == name and r["row"] > row_of(c) and (tool == EXECUTOR_RUN or r["tool"] == tool)]
            if len(same) == 1 and len(theirs) == 1 and mine(c):
                c["_ended"] = {"error": False, "exit": theirs[0]["code"]} if tool == EXECUTOR_RUN else \
                    {"error": not theirs[0]["ok"]}
        for key, same in kinds.items():
            if not any(mine(c) for c in same) or (key[0] == EXECUTOR_RUN and key[1] in unplaced):
                continue
            if key[0] == EXECUTOR_RUN:
                records = [r for r in ran if r["command"] == key[1] and isinstance(r["cwd"], str)
                           and os.path.normpath(r["cwd"]) == key[2]]
            else:
                records = [r for r in called if r["tool"] == key[0]]
            records = [r for r in records if r["call"] not in named]
            # its calls and its records in the order they came. A record is of a call made before it that has none
            # yet: with none such it is another's, and counts for no later call. Where a record leaves no call
            # without one, every call since the last such place is over, and those records are theirs -- one call
            # and one record, that call's own; more (calls at work together), theirs in some order
            came = sorted([(row_of(c), 1, c) for c in same] + [(r["row"], 0, r) for r in records],
                          key=lambda x: (x[0], x[1]))
            waiting: List[Dict[str, Any]] = []
            got: List[Dict[str, Any]] = []
            left = 0
            for _row, is_call, x in came:
                if is_call:
                    waiting.append(x)
                    left += 1
                    continue
                if not left:
                    continue
                got.append(x)
                left -= 1
                if left:
                    continue
                if key[0] == EXECUTOR_RUN:
                    codes = {r["code"] for r in got}
                    mark: Optional[Dict[str, Any]] = {"error": False,
                                                      "exit": next(iter(codes)) if len(codes) == 1 else None}
                elif len({r["ok"] for r in got}) == 1:
                    mark = {"error": not got[0]["ok"]}
                else:                                    # one failed, which is not known: none marked
                    mark = None
                if mark is not None:
                    for c in waiting:
                        if mine(c):
                            c["_ended"] = dict(mark)
                waiting, got = [], []

    def made(self, evs: List[Dict[str, Any]], first: int, nxt: Optional[int], path: Optional[str],
             runs: Dict[str, Dict[str, Any]]) -> _Rec:
        def want(i: int) -> bool:
            return i >= first and (nxt is None or i < nxt)
        ahead: List[Optional[bool]] = [None] * len(evs)       # a note stored just before a message came with it
        flag: Optional[bool] = None
        for i in range(len(evs) - 1, -1, -1):
            if i == first:
                flag = True
            elif i == nxt:
                flag = False
            elif any(p.get("kind") != "note" for p in evs[i]["parts"]):
                flag = None
            ahead[i] = flag
        calls: Dict[str, Dict[str, Any]] = {}
        results: Dict[str, Dict[str, Any]] = {}
        so_far: Dict[str, str] = {}
        order: List[Tuple[str, bool, Any]] = []
        for i, e in enumerate(evs):
            mine = want(i)
            props = _d(e.get("properties"))
            for p in e["parts"]:
                if p.get("kind") == "call":
                    q: Dict[str, Any] = {**p, "_at": e.get("at"), "_row": e.get("row")}
                    run = runs.get(p["id"]) if e["type"] in event_types.EXEC_RECORDS else None
                    if run is not None:
                        ran, views, _ = programs.split(run)
                        ended = cast(Optional[Dict[str, Any]], run["ended"])
                        if ended:
                            results[p["id"]] = programs.runtime_parts(event_types.EXEC_ENDED, {**ended, "chat": True})[0]
                        q.update(calls=views, ran=ran)
                        if not ran:
                            q["program"] = {**readings.program(p["id"], p["input"], (ended or {}).get("output"),
                                                               bool(ended and not ended.get("ok"))), "n": 0, "of": 0}
                    order.append(("call", mine, q))
                    if p.get("id"):
                        calls[str(p["id"])] = q
                elif p.get("kind") == "result" and p.get("id"):
                    results[str(p["id"])] = {**p, "row_id": e.get("row")}
                elif p.get("kind") == events.PROGRESS and p.get("id"):   # a call still running: its output so far
                    so_far[str(p["id"])] = str(p.get("text") or "")
                elif p.get("kind") == "note":
                    by = str(props["call_id"]) if props.get("kind") == "skill" and props.get("call_id") else None
                    n = _skill_note(p, calls.get(by) if by else None)
                    if n is not None:
                        order.append(("skill", mine, n))
                    for file, rows, how in _l(_d(_d(p.get("said")).get("detail")).get("loaded")):
                        flag = ahead[i]
                        order.append(("loaded", mine if flag is None else flag, (file, rows, how)))
        # each call with its result, a script's or a program's each of its own (calls.py's `opened`)
        items: List[Tuple[str, bool, Any]] = []
        for kind, mine, x in order:
            if kind != "call":
                items.append((kind, mine, x))
                continue
            result = results.get(str(x["id"])) if x.get("id") else None
            part = x
            source = harness_history.harness_at(self.switches, x.get("_row") or 0, self.harness)
            if result is not None and programs.is_program(x.get("name")) and x.get("ran") is None:
                owner = self.programs.match((str(kept_agents.harness_of(source)), x.get("id")))
                run = self.programs.details(owner) if owner else None
                if run is not None:
                    ran, views, _ = programs.split(run)
                    part = {**x, "calls": views, "ran": ran}
            rules = harnesses.get(kept_agents.harness_of(source))
            inner = readings.opened(rules, part, result) if (part.get("calls") or part.get("ran")) else [(part, result)]
            printing = so_far.get(str(x["id"])) if result is None and x.get("id") else None
            if len(inner) == 1 and inner[0][0] is part:
                items.append(("call", mine, ({**x, "_so_far": printing} if printing else x, result)))
                continue
            for n, (q, qr) in enumerate(inner):
                call: Dict[str, Any] = {k: v for k, v in q.items() if k not in ("calls", "files", "ran", "programs")}
                if printing and n == len(inner) - 1:     # (a script's: under the last of its calls, as its output is)
                    call["_so_far"] = printing
                if x.get("id") in runs and result is None:
                    call["program"] = {**call["program"], "running": True}
                elif x.get("ran") is None:               # a script's call: ended by its app's record, where no result
                    call["_scripted"], call["_row"] = True, x.get("_row")
                items.append(("call", mine, (call, qr if result is not None or x.get("ran") is not None else None)))
        self.ended(items, evs[nxt]["row"] if nxt is not None else None)
        ids = [str(c["id"]) for _k, _m, (c, _r) in ((k, m, v) for k, m, v in items if k == "call")
               if c.get("id") and call_files.executor_own(c.get("name"))]
        touches = {} if self.counting or not ids else _touches(self.conn, self.channel, ids, path)
        self.reading = call_files.Reading(self.cwd)
        rec = self.rec
        for kind, mine, x in items:
            r = rec if mine else None
            if kind == "call":
                if r is not None:
                    r.at_call = x[0].get("_at")
                self.apply(r, x[0], x[1], touches)
            elif kind == "loaded":
                file, rows, how = x
                self.reading.loaded(file, rows)
                if r is None:
                    continue
                r.at_call = None
                r.current = None
                f = r.file(file)
                src = r.source(f, how, "read", None, False)
                for start, lines in _runs(rows):
                    r.block(f, src, {"t": "lines", "start": start, "lines": lines})
            elif r is not None:
                r.at_call = None
                _skilled(r, x)
        return rec


def _skill_note(p: Dict[str, Any], by: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """A skill's instructions loaded (file-record.ts's `skillNote`): {name, args, text}; None for any other note."""
    read = _d(p.get("said"))
    if read.get("kind") != "skill":
        return None
    said = _d(read.get("detail"))
    if "instructions" not in said:
        return None
    inp = _d((by or {}).get("input"))
    return {"name": str(said.get("name") or "") or str(inp.get("skill") or ""),
            "args": str(said.get("args") or "") or str(inp.get("args") or ""),
            "text": str(said.get("instructions") or "")}


def _skilled(r: _Rec, n: Dict[str, Any]) -> None:
    """A skill loaded: the call that asked for it its output, or a command of its own (files.ts's `skilled`)."""
    r.current = None
    last = r.commands[-1] if r.commands else None
    v = _d(_d((last or {}).get("call")).get("view"))
    asked = str(v.get("name") or "") if v.get("shape") == "skill" else ""
    name = n["name"]
    if last is not None and asked and (asked == name or asked.endswith(f":{name}")) and not last.get("loaded"):
        last.update(output=_cut(n["text"], COMMAND_OUTPUT), loaded=True)
        return
    args = n["args"]
    r.commands.append({"text": _cut(f"Load skill {name}{' ' + args if args else ''}", 200), "error": False,
                       "running": False, "call": {"name": "skill", "input": {"skill": name, "args": args},
                                                  "view": {"shape": "skill", "title": "Skill", "name": name,
                                                           "args": args}},
                       "output": _cut(n["text"], COMMAND_OUTPUT), "files": [], "loaded": True})


def _runs(numbered: List[Any]) -> List[Tuple[int, List[str]]]:
    out: List[Tuple[int, List[str]]] = []
    for n, t in numbered:
        if out and out[-1][0] + len(out[-1][1]) == n:
            out[-1][1].append(t)
        else:
            out.append((n, [t]))
    return out


def _pending(replies: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """The pending answer's pieces (files-read.ts's `pendingOf`): recorded after the conversation's newest event, that
    no call carried back yet."""
    ends: Set[Any] = set()
    last_part: Dict[Any, int] = {}
    turned = 0
    for r in replies:
        answer = _d(r.get("properties")).get("answer_id")
        p = _d(r.get("payload"))
        if r["type"] == "reply_end":
            ends.add(answer)
        elif r["type"] == "model_call" and p.get("kind") == "turn":
            turned = max(turned, r["row"])
        elif r["type"] == "reply_part":
            last_part[answer] = r["row"]
    out: List[Dict[str, Any]] = []
    for r in replies:
        answer = _d(r.get("properties")).get("answer_id")
        if r["type"] != "reply_part" or (answer not in ends and turned > last_part[answer]):
            continue
        p = _d(r.get("payload"))
        out.append({"row": None, "_source_row": r["row"], "type": _s(p.get("type")) or "?", "at": r.get("at"),
                    "parts": r.get("parts") or [], "properties": {}})
    return out


def _made(rec: _Rec, lines: bool) -> Dict[str, Any]:
    """The turn's files and commands as they are sent (file-record.ts's `made`): each source's lines counted, each
    command's, each file's; the lines one file shows cut to MAX_ROWS -- left out (`lines` false), and each source's call
    with them, whether a source created the file said."""
    by_call = {id(c["call"]): c for c in rec.commands if c.get("call")}
    files: List[Dict[str, Any]] = []
    for f in rec.files.values():
        for src in f["sources"]:
            src["changed"] = changed(src["blocks"])
            f["changed"] = _plus(f.get("changed"), src["changed"])
            c = by_call.get(id(src["call"])) if src["call"] is not None else None
            if c is not None:
                c["changed"] = _plus(c.get("changed"), src["changed"])
                did = c.setdefault("did", {})
                did[f["path"]] = sorted(set(did.get(f["path"], [])) | set(src["kinds"]))
        room = MAX_ROWS
        for src in f["sources"]:
            for b in src["blocks"]:
                key = "rows" if b.get("t") == "hits" else "lines" if b.get("t") in ("lines", "append", "output") else None
                if key:
                    got = b[key]
                    b["cut"] = max(0, len(got) - room)
                    b[key] = [_cut(x, LINE_CHARS) if isinstance(x, str) else x for x in got[:room]]
                    room = max(0, room - len(b[key]))
            if not lines:
                made = any(b.get("created") for b in src["blocks"])
                del src["blocks"]
                if made:
                    src["created"] = True
                if src["call"] is not None:
                    del src["call"]                      # (the file opened shows it: its sources whole, `file`)
            else:
                for b in src["blocks"]:
                    b.pop("n", None)
                    b.pop("last", None)
        files.append({"path": f["path"], "kinds": sorted(f["kinds"]), "git": [], "created": f["created"],   # (git: none
                      # since step 39, which read no git's; AgentAPI's field until 11.0)
                      "changed": f.get("changed"), "temporary": readings.temporary(f["path"]), "sources": f["sources"]})
    return {"files": files, "commands": rec.commands}


# ---------------------------------------------------------------- the reads

#: What a turn's read gives (`part`): "all" -- its files and its commands whole; "head" -- what Chat draws first, its
#: latest HEAD commands by their lines and each one before them by its kind alone (`have` "kind": {shape, loaded}); "lines" --
#: its commands `first` to `last` each by its line alone (`have` "line": what its folded row shows, no call input, no
#: output, no files); "one" -- its command `index` whole; "files" -- its files alone.
PARTS = ("all", "head", "lines", "one", "files")
#: How many turns after a turn its calls' results are looked for, where they came after its end (turn-files.ts's).
LATE_TURNS = 2
#: The commands "head" gives by their lines: the turn's latest, as Chat shows them outside its "+" (laid.ts's
#: LATEST_SHOWN), folded -- each whole once opened ("one").
HEAD = 2
#: How many turns' reads are kept (`listed`), each until its agent's channel has a newer row, or a row of the database
#: is taken back or sent again (`_withdrawn`): a "+" or a command opened on a turn read a moment before reads none of it
#: again -- nor does one asked while another agent works (step 39c: every row a turn's read reads is of its channel).
KEPT = 8
_KEPT: "Dict[Tuple[Any, ...], Dict[str, Any]]" = {}
_KEPT_LOCK = threading.Lock()


def _changed(conn: sqlite3.Connection, channel: str) -> Tuple[Any, ...]:
    """What tells a turn's read of `channel` (`listed`) changed since: the channel's newest row and when it was stored
    (a database made again at the path: another), and what is withdrawn (`_withdrawn`: rows taken back, and sent again,
    change no row). Every row the read reads is of the channel -- its events, its calls' results and the executor's
    records of them, its programs' records (programs.py), the messages delivered to it (senders.py), its harness's
    facts (agent_records.py) -- whoever wrote it: another channel's rows change none of it."""
    top = conn.execute(f"SELECT max(row_id) FROM events WHERE ifnull({agent_log.CHANNEL}, '') = ?", (channel,)).fetchone()[0]
    at = conn.execute("SELECT inserted_at FROM events WHERE row_id = ?", (top,)).fetchone() if top is not None else None
    try:
        withdrawn = tuple(conn.execute("SELECT count(*), total(row_id) FROM _withdrawn").fetchone())
    except sqlite3.OperationalError:            # (a database from before rows were withdrawn: none)
        withdrawn = ()
    return top, at[0] if at else None, withdrawn


def forget(path: Optional[str] = None) -> None:
    """The turns' reads kept (`listed`) forgotten: those of the database `path`, or all -- for one that had rows put in
    below its newest (a recorded run's replay), which `_changed` does not tell."""
    program_index.forget(path)
    with _KEPT_LOCK:
        for key in [k for k in _KEPT if path is None or k[0] == path]:
            del _KEPT[key]


def listed(conn: sqlite3.Connection, channel: str, span: Span, cwd: str) -> Dict[str, Any]:
    """The turn's files, without their lines, and its commands (module doc) -- kept (KEPT) while its channel has no
    newer row and nothing more is withdrawn (`_changed`); what it gives is shared: read, never changed."""
    path = next((r[2] for r in conn.execute("PRAGMA database_list") if r[1] == "main"), "")
    key = (path, channel, span, cwd, _changed(conn, channel))
    with _KEPT_LOCK:
        got = _KEPT.get(key) if path else None
    if got is not None:
        return got
    got = _made(_Pass(conn, channel, cwd).run(span, None), lines=False)
    if path:
        with _KEPT_LOCK:
            _KEPT[key] = got
            while len(_KEPT) > KEPT:
                del _KEPT[next(iter(_KEPT))]
    return got


def _kind(c: Dict[str, Any]) -> Dict[str, Any]:
    """A command by its kind alone (`have` "kind"): its call's shape, whether it loaded a skill, and which program it
    is of (`_light_program`)."""
    out: Dict[str, Any] = {"have": "kind", "shape": _d(_d(c.get("call")).get("view")).get("shape"),
                           **_light_program(c)}
    if c.get("loaded"):
        out["loaded"] = True
    return out


def _line(c: Dict[str, Any]) -> Dict[str, Any]:
    """A command by its line alone (`have` "line"): what its row shows folded -- its text, how it went, the lines it
    changed, its call's name and shape (and description), which program it is of -- not its call's input, its output
    or its files. A compact output preview is capped independently of the full result."""
    call = _d(c.get("call"))
    view = _d(call.get("view"))
    out: Dict[str, Any] = {"have": "line", **{k: c.get(k) for k in ("text", "error", "running", "changed", "exit", "took")},
                           "call": {"name": call.get("name"),
                                    "view": {k: view[k] for k in ("shape", "description") if k in view}},
                           **_light_program(c)}
    output = c.get("output")
    if isinstance(output, str) and output:
        out["output"] = output[:600]
    if c.get("loaded"):
        out["loaded"] = True
    return out


def files(conn: sqlite3.Connection, channel: str, span: Span, cwd: str, part: str = "all", first: int = 0,
          last: Optional[int] = None, index: Optional[int] = None) -> Dict[str, Any]:
    """The turn's files and commands, or the part of them `part` says (PARTS), with `count`, how many commands it
    made."""
    got = listed(conn, channel, span, cwd)
    cmds: List[Dict[str, Any]] = got["commands"]
    n = len(cmds)
    if part == "head":
        return {"commands": [_kind(c) for c in cmds[:max(0, n - HEAD)]] + [_line(c) for c in cmds[max(0, n - HEAD):]],
                "count": n}
    if part == "lines":
        lo = max(0, first)
        return {"commands": [_line(c) for c in cmds[lo:n if last is None else max(lo, last)]], "first": lo, "count": n}
    if part == "one":
        return {"command": cmds[index] if index is not None and 0 <= index < n else None, "index": index, "count": n}
    if part == "files":
        return {"files": got["files"], "count": n}
    return {**got, "count": n}


def counts(conn: sqlite3.Connection, channel: str, starts: Sequence[int], end: Optional[int],
           left_out: FrozenSet[int] = frozenset()) -> List[Dict[str, Any]]:
    """What each of a run of turns did, for Chat to show of a turn it holds by its message alone (a first read's
    earlier turns, step 36's step 2): the turns from each row of `starts` to the next (the last to `end`; None: the
    newest) -- each {row, calls, replied}: how many commands its calls made, as the pass counts them (its commands'
    count: a program's or a script's each one, a skill loaded one, a to-do list none), and whether the agent said or
    thought anything in it. Its commands made as `files` makes them, its files not read."""
    out: List[Dict[str, Any]] = []
    rows = list(starts)
    p = _Pass(conn, channel, "")
    p.counting = True
    for i, start in enumerate(rows):
        nxt = rows[i + 1] if i + 1 < len(rows) else end
        late = rows[i + 1 + LATE_TURNS] if i + 1 + LATE_TURNS < len(rows) else end
        p.rec = _Rec()
        rec = p.run(Span(start, nxt, rows[i - 1] if i else 0, late, left_out), None)
        said = conn.execute(
            "SELECT 1 FROM events e JOIN event_types t ON t.event_type_id = e.event_type_id WHERE ifnull(e.p_channel, '') = ? "
            "AND e.row_id >= ? AND (? IS NULL OR e.row_id < ?) AND t.name IN ('agent_message', 'agent_reasoning') LIMIT 1",
            (channel, start, nxt, nxt)).fetchone() is not None
        out.append({"row": start, "calls": len(rec.commands), "replied": said})
    return out


def turn_counts(group: GroupId, agent: str, starts: Sequence[int], end: Optional[int] = None,
                left_out: Optional[Sequence[int]] = None) -> Dict[str, Any]:
    """`counts` of the group's database, as `turn_files`: {counts}."""
    with store.kept_group_db(group) as conn:
        if conn is None:
            return {"counts": [{"row": r, "calls": 0, "replied": False} for r in starts]}
        return {"counts": counts(conn, agent, starts, end, frozenset(left_out or ()))}


def file(conn: sqlite3.Connection, channel: str, span: Span, cwd: str, path: str) -> Dict[str, Any]:
    """The file `path` of the turn's files, its sources each with its lines (module doc)."""
    got = _made(_Pass(conn, channel, cwd).run(span, path), lines=True)
    f = next((x for x in got["files"] if x["path"] == path), None)
    return {"path": path, "sources": None if f is None else f["sources"]}


def turn_files(group: GroupId, agent: str, start: int, next: Optional[int] = None, floor: int = 0,
               late: Optional[int] = None, cwd: str = "", left_out: Optional[Sequence[int]] = None, part: str = "all",
               first: int = 0, last: Optional[int] = None, index: Optional[int] = None) -> Dict[str, Any]:
    """`files` of the group's database (store.py's: in the home's one database, every group's): the agent's turn from
    row `start` (Span's), the part of it `part` says; a group with no database yet, none."""
    if part not in PARTS:
        raise ValueError(f"turn_files: part is one of {', '.join(PARTS)}, not {part!r}")
    with store.kept_group_db(group) as conn:          # (kept open between asks: step 39c)
        if conn is None:
            return {"files": [], "commands": [], "count": 0}
        return files(conn, agent, Span(start, next, floor, late, frozenset(left_out or ())), cwd, part, first, last, index)


def turn_file(group: GroupId, agent: str, start: int, next: Optional[int] = None, floor: int = 0,
              late: Optional[int] = None, cwd: str = "", left_out: Optional[Sequence[int]] = None,
              path: str = "") -> Dict[str, Any]:
    """`file` of the group's database, as `turn_files`."""
    with store.kept_group_db(group) as conn:
        if conn is None:
            return {"path": path, "sources": None}
        return file(conn, agent, Span(start, next, floor, late, frozenset(left_out or ())), cwd, path)
