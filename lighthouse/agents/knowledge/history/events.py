"""An agent's events (the view, DESIGN.md "Step 19b"; "Step 11b: the plan"): ag's log read for one channel, a page
at a time from a cursor -- no conversation made of them: Chat's backend makes its view of them. AgentAPI's reads of
events are this module's last functions -- events, event_body, app_events, agent_history, transcript, stored_events --
and its model calls' (the read log's, reads.py's): detail, read, read_by_kind.

    page(conn, channel, ...)       the agent's events after a row (its cursor), before a row, of some types, `limit`
                                   at most, their bodies cut to a preview -- with what ag
                                   keeps of the channel that changes in place (the events it withdrew) and its model
                                   calls (ag's read log), each from a cursor of its own: a dict, AgentAPI's EventPage;
                                   of some types their newest alone (`newest`), each text sent once (`spans`), some
                                   types never cut (`uncut`); the latest turn as Chat draws it (`tail`: drawn.py's),
                                   each turn's start (`openings`)
    body(conn, channel, row, path) one value of an event, whole: what a preview cut (a Cut's path)
    cut(value, limit, path, cuts)  `value` with each body longer than `limit` cut, where it was told in `cuts`
    openings(conn, channel)        the rows of the messages that open the agent's turns, oldest first

An event, as a dict of AgentAPI's Event: {row, type, at (seconds), agent, text, payload (parsed), properties (ag's
p_<name> columns it has, but the channel), parts, cut}. `parts`: a conversation's event (not a record of the hook's,
the harness's record's, the platform's, the runtime's or an app's) as its harness's rules read it (parts.py's `parts`,
whole) -- the one place harness_kit's reading of a harness's own format is done -- its text and payload, the same
again in the harness's own format, sent only where asked (`stored`); a record's parts are none, its payload says it --
but an answer's piece recorded as it came (`reply_part`), whose parts are that piece's. With them what the harness's
rules and the agent layer say of them besides (`_read`), so that a reader of the events reads neither a harness's
format nor its rules: a call's line (`label`) and, a shell command's, the files it says it changes (`writes`: what
tells Chat's backend a script that writes files), the subagent a result says its call started (`spawned`: the
harness's own, or an actor its `actors_new` started -- subagents.py), the actors' final replies an `actors_wait` result
says (`waited`), what an agent made for the user to look at (`artifacts`: artifacts.py's -- a page it published, a
visualization drawn live in its reply), a user's message stored before ag kept its kind and words, those (its `kind`
and `words` properties) as its harness's rules read its text, and a message another agent sent or a watch's news, who
it is from (its first part of the user's words' `sender`: senders.py's -- the runtime's record of its delivery, or,
delivered before step 22.4b, its envelope read).
A body is any string longer than the preview, or a list whose strings come to more (a file's lines, a long detail):
cut to it -- but a call's calls (a script's, a lighthouse_exec program's: `_read`'s), a list never cut, each call cut on
its own, since every reader counts its commands by them (Chat's backend: its messages' places among them); and the
user's and the model's words and the model's thinking (a part of kind "text" in the role "user"
or "assistant", or "thinking"; the text of a user's or the model's message; an actor's final reply a result says,
`waited`'s), which are never cut. Each cut is told as {path (from the event: ["parts", 3, "text"], ["payload",
"detail", "lines"]), size (the whole's: its characters, or its items), kept (of them)}.

A page's newest of some types (`newest`: {type: n}): of each type named, the rows from its n-th newest up to the
page's bound alone (`_floors`) -- a reader that takes a type's newest n (Chat's backend reads its records so: step 36,
2b) reads the same rows as from them all. Counted by the conversations' index (the events with an id alone: one with
none is not counted, so the rows kept are at least those), and its type's rows before that one left out of the page,
its cursor as it was: the page says every other event from `first` to `next`.
Each text once (`spans`): where a string of an event (but its longest) is 64 characters or more and found in its
longest, it is sent empty, and the page's `spans` say where it was and where in the longest it is found (`_spanned`) --
a user's message carries its words three times (its part's text, its sender's, its `words`), a message's record
twice: its reader puts them back (@lighthouse/turns' spans.ts, which fails on one it cannot put back). The offsets count
UTF-16 code units, as a JavaScript string's.

How a page reads: the rows after its cursor by their own order where few rows of every channel came since (NEAR);
else by the channel's index -- or, of a few types in a long channel, by the types' (agent_records.py's `by_type`). Each page is
bounded by the database's newest row, read first: SQLite gives each row the next id as it is stored, and ag never
deletes one, so every row a later read finds is after it -- a database made again (fewer rows than the cursor) is said
(`remade`).
"""

import hashlib
import os
import sqlite3
import collections
import json
from itertools import islice
import re
import threading
from typing import Any, Collection, Dict, List, Optional, Sequence, Tuple

from lighthouse.agents.model import harness_history
from lighthouse.agents.model.plain import NO_OBJECT, is_list, is_object
from lighthouse.agents.execution import harnesses
from lighthouse.agents.execution.harnesses import Kind
from lighthouse.agents.model.errors import Invalid, NotFound
from lighthouse.agents.protocols.agent_api import AppEvent, EventPage
from lighthouse.agents.model import agent as kept_agents
from lighthouse.agents.knowledge.agents import agent_records, placement
from lighthouse.agents import db as store
from lighthouse.agents import log as agent_log
from lighthouse.agents.knowledge.history import artifacts, parts as view_parts, programs, reads as view_reads, senders, \
    subagents
from lighthouse.core import home as homes
from lighthouse.core.log import query  # the log's read schema: direct reads (step 19)

from lighthouse.agents.knowledge.history.program_identity import ProgramRows
from lighthouse.agents.knowledge.history import calls as readings
from lighthouse.agents.model import event_types, message_types
from lighthouse.agents.model.agent import GroupId

#: The most of a body sent (characters), unless asked otherwise: as much of a command's output as Chat shows.
PREVIEW = 4000
#: How many events a page holds, unless asked otherwise; and the most it may.
LIMIT = 2000
MOST = 20_000
#: Rows of every channel after a cursor few enough to read by their own order: more, by the channel's index.
NEAR = 5000
#: The fewest characters of a string sent as a span of its event's longest (`spans`).
SPAN_LEAST = 64
#: The records: what the hook, the harness's record, the platform and the runtime say of a session, and the apps'
#: records -- each read by its payload, not as the conversation (the store's log.py: RECORDS, APP_RECORDS; an app's own types are
#: named `<app>.<what>`).
RECORDS = frozenset(agent_log.RECORDS + agent_log.APP_RECORDS)
#: The types whose readable text is the user's or the model's own words: never cut.
WORDS = frozenset({event_types.USER_MESSAGE, event_types.AGENT_MESSAGE, event_types.AGENT_REASONING})
#: The kinds of a user message that open a turn (`openings`): the user's words, a command they typed.
OPENS = frozenset({Kind.USER, Kind.USER_COMMAND})


def is_record(type_name: str) -> bool:
    return type_name in RECORDS or "." in type_name


# ---------------------------------------------------------------- bodies cut


def _chars(value: Any) -> int:
    """About how many characters `value` comes to: its strings' (a list's or a dict's, all of them)."""
    if isinstance(value, str):
        return len(value)
    if is_list(value):
        return sum(_chars(v) for v in value) + len(value)
    if is_object(value):
        return sum(len(k) + _chars(v) for k, v in value.items())
    return 4


def cut(value: Any, limit: int, path: List[Any], cuts: List[Dict[str, Any]]) -> Any:
    """`value` with every body longer than `limit` cut to it (module doc) -- a string to its first `limit` characters, a
    list to its items while their characters come to `limit` (at least its first) -- each cut told in `cuts`, by its
    path from `path`. A dict's keys are kept, each value cut on its own."""
    if isinstance(value, str):
        if len(value) <= limit:
            return value
        cuts.append({"path": list(path), "size": len(value), "kept": limit})
        return value[:limit]
    if is_list(value):
        if _chars(value) <= limit:
            return value
        out: List[Any] = []
        used = 0
        for i, item in enumerate(value):
            size = _chars(item)
            if out and used + size > limit:
                cuts.append({"path": list(path), "size": len(value), "kept": len(out)})
                return out
            out.append(cut(item, limit, path + [i], cuts))
            used += min(size, limit)
        return out
    if is_object(value):
        return {k: cut(v, limit, path + [k], cuts) for k, v in value.items()}
    return value


def _words(part: Dict[str, Any]) -> bool:
    """Whether a part is the user's or the model's words, or its thinking: never cut."""
    return part.get("kind") == "thinking" or (part.get("kind") == "text" and part.get("role") in ("user", "assistant"))


def _cut_part(part: Dict[str, Any], limit: int, i: int, cuts: List[Dict[str, Any]]) -> Dict[str, Any]:
    """A part cut (`cut`), but the actors' final replies a result says (`waited`), a model's words: never cut; and its
    calls (a script's, a program's: `calls`) each cut on its own, the list never (module doc) -- a program that wrote a
    long file else counted as its first calls alone."""
    waited = part.get("waited")
    out = {k: [cut(c, limit, ["parts", i, k, n], cuts) for n, c in enumerate(v)] if k == "calls" and is_list(v)
           else cut(v, limit, ["parts", i, k], cuts) for k, v in part.items() if not (k == "waited" and waited)}
    if waited:
        out["waited"] = waited
    return out


# ---------------------------------------------------------------- reading


class _Columns:
    """What a page reads its rows with, worked out once: ag's columns of the events, its types by id."""

    def __init__(self, conn: sqlite3.Connection):
        cols = agent_log.columns(conn, "events")
        self.ok = agent_log.CHANNEL in cols
        self.props = query.select_columns(conn, "channel", cols)
        self.names = query.type_names(conn)
        self.ids = {name: tid for tid, name in self.names.items()}
        self.select = query.conversation_select(conn, "channel", self.props)


class _Calls:
    """The channel's calls a page's results may name, by id -- for what a call's result says it started (`_read`): the
    page's own, those read lately (kept, by the database's file and the channel: a follow-up page's results name the
    calls of the page before), else the newest earlier row of the channel whose payload names the id (a first page that
    begins after a call it holds the result of)."""

    def __init__(self, conn: sqlite3.Connection, channel: str, harness: Optional[str], cols: "_Columns"):
        self.conn, self.channel, self.harness, self.cols = conn, channel, harness, cols
        self.switches = harness_history.boundaries(conn, channel)
        path = next((r[2] for r in conn.execute("PRAGMA database_list") if r[1] == "main"), "")
        self.key = (path, channel)
        self.programs = ProgramRows(conn, channel)
        self._delivered: Optional[Dict[str, Dict[str, Any]]] = None
        self._delivered_rows: Optional[Dict[int, Dict[str, Any]]] = None
        self._fired: Optional[Dict[str, List[Tuple[float, Dict[str, Any], bool]]]] = None

    def binding_at(self, row: int) -> int:
        return next((switch.row for switch in reversed(self.switches) if row >= switch.row), 0)

    def harness_at(self, row: int) -> Optional[str]:
        return harness_history.harness_at(self.switches, row, self.harness)

    @property
    def delivered_rows(self) -> Dict[int, Dict[str, Any]]:
        """The channel's messages delivered from other agents by the row each was stored as (senders.py's
        `delivered_rows`): read once a page, at its first message of the user's."""
        if self._delivered_rows is None:
            try:
                self._delivered_rows = senders.delivered_rows(self.conn, [self.channel]).get(self.channel, {})
            except sqlite3.Error:
                self._delivered_rows = {}
        return self._delivered_rows

    @property
    def delivered(self) -> Dict[str, Dict[str, Any]]:
        """The channel's messages delivered from other agents (senders.py's `deliveries`): read once a page, at its
        first message of the user's."""
        if self._delivered is None:
            try:
                self._delivered = senders.deliveries(self.conn, [self.channel]).get(self.channel, {})
            except sqlite3.Error:
                self._delivered = {}
        return self._delivered

    @property
    def fired(self) -> Dict[str, List[Tuple[float, Dict[str, Any], bool]]]:
        """The prompts the agent scheduled for itself, as they fired (senders.py's `firings`): read once a page, at its
        first message of the user's."""
        if self._fired is None:
            try:
                self._fired = senders.firings(self.conn, [self.channel]).get(self.channel, {})
            except sqlite3.Error:
                self._fired = {}
        return self._fired

    def take(self, part: Dict[str, Any], row: int) -> None:
        if not part.get("id"):
            return
        v = agent_log.obj(part.get("view"))
        own = {"id": part["id"], "name": part.get("name") or "", "input": part.get("input"),
               "action": part.get("action"), "view": {k: v[k] for k in CALL_VIEW if k in v}, "row": row}
        if part.get("calls"):                        # a script's calls (codex's code mode): as its result reads them
            own["calls"] = part["calls"]
        with _CALLS_LOCK:
            kept = _CALLS.get(self.key)
            if kept is None:
                kept = _CALLS[self.key] = collections.OrderedDict()
            _CALLS.move_to_end(self.key)
            key = (self.binding_at(row), part["id"])
            kept[key] = own
            kept.move_to_end(key)
            while len(kept) > KEPT_CALLS:
                kept.popitem(last=False)
            while len(_CALLS) > KEPT_CHANNELS:
                _CALLS.popitem(last=False)

    def find(self, cid: str, row: int) -> Optional[Dict[str, Any]]:
        """The call `cid`, made before row `row`, as kept ({id, name, input, action, view: what a result's reading
        reads of it, calls}); None: none found."""
        binding = self.binding_at(row)
        key = (binding, cid)
        with _CALLS_LOCK:
            kept = _CALLS.get(self.key)
            got = kept.get(key) if kept is not None else None
        if got is not None:
            return got
        kind = "e.p_kind" if "p_kind" in self.cols.props else "NULL"
        for found, typ, raw, text, k in self.conn.execute(
                f"SELECT e.row_id, t.name, e.payload_json, e.text, {kind} FROM events e JOIN event_types t ON t.event_type_id = "
                f"+e.event_type_id WHERE ifnull(e.{agent_log.CHANNEL}, '') = ? AND e.row_id < ? AND e.row_id >= ? AND "
                f"instr(e.payload_json, ?) > 0 ORDER BY e.row_id DESC LIMIT 4",
                (self.channel, row, max(binding, row - CALL_SPAN), json.dumps(cid))):
            if is_record(typ or "?"):
                continue
            for p in view_parts.parts(typ or "?", raw, text, None, self.harness_at(found), k):
                if p.get("id") == cid and p.get("kind") in ("call", "text"):   # (a chat_say call: a text of its id)
                    self.take(p if p.get("kind") == "call" else {"id": cid, "name": message_types.SAY, "input": None}, found)
                    with _CALLS_LOCK:
                        kept = _CALLS.get(self.key)
                        return kept.get(key) if kept is not None else None
        return None

    def waited(self, rules: "harnesses.Harness", call: Optional[Dict[str, Any]], row: int) -> Optional[Dict[str, Any]]:
        """What `call` (a part at row `row`, or one as kept) only waits on: {of: the id of the call that left that
        work running, before: what that call and the waits on it since answered while it ran, oldest first} -- None:
        `call` is no wait (the harness's `waits_on`), or whose work it waits on is not certain. That call is the
        latest before the wait whose result says, by its harness's own status head, that it left this very work
        running (`left_running`: codex's script that yielded -- no other tool's output, whatever its words); looked
        for among the channel's latest WAITS_LOOKED_AT tool results before the wait, back to none whose wait says the
        work ended (`wait_over`: a wait after that waits on nothing known). Read once for each wait and kept by its
        id: a cell's number says which script only at that place in the channel."""
        if not call or not call.get("id"):
            return None
        asked = harnesses.ToolCall(call["id"], call.get("name") or "", call.get("input"))
        work = rules.waits_on(asked)
        if work is None:
            return None
        at = call["row"] if isinstance(call.get("row"), int) else row
        binding = self.binding_at(at)
        key = (binding, WAIT_KEY + str(call["id"]))
        with _CALLS_LOCK:
            kept = _CALLS.get(self.key)
            got = kept.get(key) if kept is not None else None
        if got is not None:
            return got if got["of"] is not None else None
        of: Optional[str] = None
        before: List[str] = []
        try:
            for found, payload in islice(programs.latest(self.conn, event_types.TOOL_OUTPUT, self.channel, at,
                                                         max(binding, at - CALL_SPAN)), WAITS_LOOKED_AT):
                over = False
                for p in view_parts.parts(event_types.TOOL_OUTPUT, json.dumps(payload), None, None, self.harness_at(found)):
                    if p.get("kind") != "result" or not p.get("id") or p["id"] == call["id"]:
                        continue
                    started = self.find(p["id"], found)
                    if started is None:
                        continue
                    made = harnesses.ToolCall(started["id"], started.get("name") or "", started.get("input"))
                    text = p.get("text") or ""
                    if rules.waits_on(made) == work and rules.wait_over(made, text):
                        over = True                      # the work ended before this wait: it waits on nothing known
                    elif rules.left_running(made, text) == work:
                        before.append(text)
                        if rules.waits_on(made) is None:
                            of = str(p["id"])
                if of is not None or over:
                    break
        except sqlite3.Error:
            return None
        answer = {"of": of, "before": before[::-1] if of is not None else []}
        with _CALLS_LOCK:
            kept = _CALLS.get(self.key)
            if kept is not None:
                kept[key] = answer
        return answer if of is not None else None


_CALLS: "collections.OrderedDict[Tuple[str, str], collections.OrderedDict[Tuple[int, str], Dict[str, Any]]]" = (
    collections.OrderedDict())
_CALLS_LOCK = threading.Lock()
#: Calls kept for each channel (`_Calls`), the latest read last; channels kept; and how many rows (of every channel)
#: before a result its call is looked for, where it is kept nowhere.
KEPT_CALLS, KEPT_CHANNELS, CALL_SPAN = 512, 64, 200_000
#: How many of the channel's latest tool results before a wait are read for the call it waits on (`_Calls.waited`);
#: and what a wait's answer is kept under, before its call's id, among the channel's kept calls.
WAITS_LOOKED_AT, WAIT_KEY = 64, "\0waits:"
#: The kind of a part that says what a call still running has printed so far (`_read`): no result, it ends nothing.
PROGRESS = "progress"
#: What of a call's view is kept for its result's reading (readings.py's `result_reading`): its shape, a command and its
#: directory, a file's or a search's path -- not a write's content.
CALL_VIEW = ("shape", "command", "cwd", "path")


def _read(typ: str, parts: List[Dict[str, Any]], properties: Dict[str, Any], text: Optional[str], harness: Optional[str],
          calls: Optional[_Calls], row: int, at: Optional[float] = None, lean: bool = False) -> None:
    """What the harness's rules (and the agent layer's reading of a call) say of an event beside its parts, put in them,
    so that a reader of the events (Chat's backend) reads neither a harness's format nor its rules: each call's line
    (`label`, readings.py's, from no directory) and a shell command's files it says it changes (`writes`, calls.py's,
    from no directory; none said, none put in); a result, the
    subagent its call started (`spawned` {id, name, later}: the harness's `spawned`; or {id, name, later, actor}, an
    actor its call of `actors_new` with `subagent` started -- subagents.py's `started`, whatever the harness), and the
    actors an `actors_wait` result says are done, each with its whole final reply (`waited` [{id, text}]: subagents.py's
    `waited`); a user's message stored before ag kept its kind and words, those as its harness's rules read its text
    (its `kind` and `words` properties, as if stored); a message another agent sent, or a watch's news, who it is
    from (its first part of the user's words' `sender`: senders.py's `sender` -- its delivery's record, or a message of
    before, its envelope). (What a call did to files is call_files.py's, for Chat's turn_files: step 39.) What an agent
    made for the user to look at, a result's (by its call) or its reply text's: each part's `artifacts` (artifacts.py's
    `found`), none put in where none. A call of the platform's chat_say is the agent's message (parts.py), and its result
    -- the platform's "Shown." -- is left out of `parts`: no command was run. `lean`: no call's line nor the files it
    says it changes (an outline's event: drawn.py's, which keeps neither).
    A call that only waits on work an earlier call left running (the harness's `waits_on`: codex's `wait` on a script
    that yielded) is no command of its own, where that earlier call is certain (`_Calls.waited`): the wait is left out
    of `parts`. A result that says the work still runs (the script's own when it yielded, a wait's that came back
    early) is no result -- a result ends its call for every reader, and the call is not over: where it printed
    something new it is a part of its own kind, {"kind": "progress", "id": the call's, "text": all the call has
    printed so far, under that answer's head} (PROGRESS: its readers show it as the running call's output and end
    nothing by it); where it printed nothing new it is left out. The wait's result that says the work ended (`wait_over`: completed or failed) is that call's one result
    (its `id`), with what the answers before it printed put before its own (the harness's `continued`: a wait
    answers only what is new). Only the harness's own status head on its script's or its wait's output says any of it: no other tool's
    result is touched, whatever its words. A wait's result that says neither (a wait refused) stays the wait's own,
    its call put back before it; a wait whose call is not certain stays as it is."""
    rules = harnesses.get(kept_agents.harness_of(harness))
    spoken: List[Dict[str, Any]] = []
    programs_said: Dict[int, List[Dict[str, Any]]] = {}         # a program's result: its chat_say messages, put before it
    restored: Dict[int, Dict[str, Any]] = {}                    # a refused wait's result: its call, put back before it
    for p in parts:
        if p.get("kind") == "text" and p.get("id") and calls is not None:     # (a chat_say call: its result found by it)
            calls.take({"id": p["id"], "name": message_types.SAY, "input": None}, row)
        if p.get("kind") == "call":
            line: Optional[str] = None                   # (a script's own, where a program it ran was described)
            if calls is not None and p.get("id") and programs.is_program(p.get("name")):
                run = calls.programs.match((str(kept_agents.harness_of(harness)), p["id"]))
                if run:
                    _, views, _ = programs.split(calls.programs.details(run))
                    if views:
                        p["calls"] = views
            elif p.get("calls") and any(programs.is_program(v.get("name")) for v in p["calls"]):
                # A Code Mode wrapper has its own output. Its item ID cannot identify a nested program slot.
                line = readings.label(p, "")
                others = [v for v in p["calls"] if not programs.is_program(v.get("name"))]
                if others:
                    p["calls"] = [*others, {"name": p["name"], "input": None, "view": {"shape": "script"}}]
                else:
                    p.pop("calls")
            if not lean:
                p["label"] = line or readings.label(p, "")
                writes = readings.writes(p)
                if writes:
                    p["writes"] = writes
            if calls is not None:
                calls.take(p, row)
                if rules is not None and calls.waited(rules, p, row) is not None:
                    spoken.append(p)                     # a wait on an earlier call's work: no command of its own
                    continue
        elif p.get("kind") == "result" and p.get("id") and rules is not None and calls is not None:
            started = calls.find(p["id"], row)
            if started is not None and message_types.bare(started.get("name")) == message_types.SAY:
                spoken.append(p)
                continue
            if started is not None:
                made = harnesses.ToolCall(p["id"], started.get("name") or "", started.get("input"))
                answered = p.get("text") or ""
                on = calls.waited(rules, started, row)
                running = rules.left_running(made, answered) is not None
                if running and (on is not None or rules.waits_on(made) is None):
                    # still running: no result -- what it has printed so far, where this answer adds to it
                    if not rules.continued([], answered)[1]:
                        spoken.append(p)
                        continue
                    whole = rules.continued(on["before"] if on is not None else [], answered)[0]
                    of = on["of"] if on is not None else p["id"]
                    p.clear()
                    p.update(kind=PROGRESS, id=of, text=whole)
                    continue
                if on is not None and rules.wait_over(made, answered):
                    p["id"], p["text"] = on["of"], rules.continued(on["before"], answered)[0]   # all it printed
                    p.pop("shown", None)
                    started = calls.find(on["of"], row)
                elif on is not None:                     # a wait that says neither (refused): its own, its call back
                    back = {"kind": "call", **{k: started.get(k) for k in ("id", "name", "input", "action", "view")}}
                    if not lean:
                        back["label"] = readings.label(back, "")
                    restored[id(p)] = back
            if started is not None and programs.is_program(started.get("name")):
                run = calls.programs.match((str(kept_agents.harness_of(harness)), p["id"]))
                if run:
                    _, _, said = programs.split(calls.programs.details(run))
                    programs_said[id(p)] = [{"kind": "text", "role": "assistant", "text": words,
                                             "message_type": typed} for typed, words in said]
            made = rules.spawned(harnesses.ToolCall(p["id"], started["name"], started["input"]), p.get("text") or "") \
                if started is not None else None
            if not (made and made.get("id")):
                made = subagents.started(started, p.get("text") or "")
            if made and made.get("id"):
                p["spawned"] = {"id": made["id"], "name": made.get("name") or "", "later": bool(made.get("later"))}
                if made.get("actor"):
                    p["spawned"]["actor"] = True
            done = subagents.waited(started, p.get("text") or "")
            if done:
                p["waited"] = done
            made_for_user = artifacts.found(p, started, rules)
            if made_for_user:
                p["artifacts"] = made_for_user
        elif p.get("kind") == "text" and p.get("role") == "assistant":
            made_for_user = artifacts.found(p, None, rules)
            if made_for_user:
                p["artifacts"] = made_for_user
    if spoken:
        parts[:] = [p for p in parts if not any(p is s for s in spoken)]
    if programs_said:
        parts[:] = [q for p in parts for q in (*programs_said.get(id(p), ()), p)]
    if restored:
        parts[:] = [q for p in parts for q in (*([restored[id(p)]] if id(p) in restored else ()), p)]
    if typ == "user_message" and not (properties.get("kind") and properties.get("words") is not None):
        said = next((p.get("text") or "" for p in parts if p.get("kind") == "text" and p.get("role") == "user"), None)
        kind, words = harnesses.words(said if said is not None else text or "", harness)   # (its words as sent)
        properties["kind"], properties["words"] = kind, words
    if typ == "user_message" and calls is not None:  # another agent's message, a watch's news, a prompt it scheduled
                                                     # for itself (stored `at`, as it fired): who it is from
        told = next((p for p in parts if p.get("kind") == "text" and p.get("role") == "user"), None)
        if told is not None:
            words = properties.get("words")
            got = senders.sender(words if isinstance(words, str) else told.get("text"), calls.delivered, row,
                                 calls.delivered_rows, calls.fired, at)
            if got is not None:
                told["sender"] = got


def _event(r: Sequence[Any], cols: _Columns, channel: str, harness: Optional[str], preview: Optional[int], stored: bool,
           calls: Optional[_Calls] = None, lean: bool = False) -> Dict[str, Any]:
    """One row (`_Columns.select`'s) as an event (module doc), its bodies cut to `preview` (None: none); a
    conversation's event with its text and payload as stored (`stored`), else its parts alone. A record's parts are
    none -- but an answer's piece recorded as it came (`reply_part`): that piece's, as the conversation's event of its
    type would have them (agent_records.py's `replies`). Each with what `_read` puts in. `lean`: as `_read`'s."""
    typ = cols.names.get(r[1]) or "?"
    if calls is not None:
        harness = calls.harness_at(r[0])
    raw: Any = r[4]
    text: Any = r[3]
    properties: Dict[str, Any] = {c[2:]: r[5 + i] for i, c in enumerate(cols.props) if r[5 + i] is not None}
    record = is_record(typ)
    payload: Any = None
    if record or stored:
        try:
            payload = json.loads(raw) if raw else None
        except ValueError:
            payload = raw
    parts: List[Dict[str, Any]] = [] if record else view_parts.parts(typ, raw, text, None, harness, properties.get("kind"))
    if typ in event_types.EXEC_RECORDS and is_object(payload):
        if calls is not None and isinstance(payload.get("run"), str):
            parts = calls.programs.standalone(typ, r[0], payload)
            earlier = [row for row in calls.programs.affected(payload["run"], typ == event_types.EXEC_CALL) if row < r[0]]
            if earlier:
                properties["program_rows"] = sorted(earlier)
    if typ == "reply_part" and is_object(payload):
        parts = view_parts.parts(str(payload.get("type") or "?"), json.dumps(payload.get("payload")), payload.get("text"),
                           None, harness)
    if calls is not None and typ in (event_types.TOOL_CALL, event_types.TOOL_OUTPUT):
        for p in parts:
            if not p.get("id"):
                continue
            slot = (str(kept_agents.harness_of(harness)), p["id"])
            earlier = {row for run in calls.programs.index.owners.get(slot, ()) for row in calls.programs.affected(run)
                       if row < r[0]}
            if earlier:
                properties["program_rows"] = sorted(earlier.union(properties.get("program_rows", ())))
    if typ not in event_types.EXEC_RECORDS:
        _read(typ, parts, properties, text, harness, calls, r[0], agent_log.seconds(r[2]), lean)
    if not (record or stored):
        text = None
    cuts: List[Dict[str, Any]] = []
    if preview is not None:
        if text is not None and typ not in WORDS:
            text = cut(text, preview, ["text"], cuts)
        payload = cut(payload, preview, ["payload"], cuts)
        parts = [p if _words(p) else _cut_part(p, preview, i, cuts) for i, p in enumerate(parts)]
    return {"row": r[0], "type": typ, "at": agent_log.seconds(r[2]), "agent": channel, "text": text, "payload": payload,
            "properties": properties, "parts": parts, "cut": cuts}


def _rows(conn: sqlite3.Connection, cols: _Columns, channel: str, first: int, upper: int, ids: Optional[List[int]], skip: List[int],
          n: int) -> List[Any]:
    """The channel's rows from `first` to `upper`, of the types `ids` alone (None: any) and none of `skip`, oldest
    first, `n` at most: core's query library's `span` (by whichever index reads least)."""
    return query.span(conn, cols.select, "channel", channel, first, upper, ids, skip, n, NEAR)


def _by_type(conn: sqlite3.Connection, channel: str, ids: Sequence[int]) -> bool:
    """Whether the channel's events of the types `ids` are fewer to read by the types' index (core's query library's
    `fewer_by_type`)."""
    return query.fewer_by_type(conn, "channel", channel, ids)


_HARNESSES: "collections.OrderedDict[Tuple[Any, ...], str]" = collections.OrderedDict()   # (database, channel) -> its harness
_HARNESSES_LOCK = threading.Lock()
KEPT_HARNESSES = 1024


def agent_harness(conn: sqlite3.Connection, channel: str, rows: Sequence[Any] = (), cols: Optional[_Columns] = None) -> Optional[str]:
    """The harness the channel runs on, as its hook recorded it with its newest model call (agent_records.py's `harness_in`): of
    the newest such record among `rows` (a page's, `_Columns.select`'s), else as last found for the channel (kept, by
    the database's file), else agent_records.py's read of it -- by the channel's index, every one of its rows: a long session's
    first page finds it among its own rows instead. None: nothing says."""
    path = next((r[2] for r in conn.execute("PRAGMA database_list") if r[1] == "main"), "")
    key = (path, channel)
    found = None
    if cols is not None:
        for r in reversed(rows):
            if cols.names.get(r[1]) in ("model_call", "harness"):
                try:
                    found = (json.loads(r[4]) or NO_OBJECT).get("harness")
                except (ValueError, AttributeError):
                    found = None
                if found:
                    break
    with _HARNESSES_LOCK:
        if found:
            _HARNESSES[key] = found
            _HARNESSES.move_to_end(key)
            while len(_HARNESSES) > KEPT_HARNESSES:
                _HARNESSES.popitem(last=False)
            return found
        if key in _HARNESSES:
            return _HARNESSES[key]
    return agent_records.harness_in(conn, channel)


def openings(conn: sqlite3.Connection, channel: str) -> List[int]:
    """The rows of the messages that open the agent's turns, oldest first: its user messages of the kinds OPENS, as
    stored (their `kind`) or as its harness's rules read their text -- not one written as a turn ran (MID_TURN), an
    answer to what it asked (ASK_REPLY), nor a subagent's report handed back. By the type's index where that reads
    fewer rows than the channel's (`_by_type`): a long session's every row is not read for its few messages."""
    return [row for row, _ in _opening_words(conn, channel)]


def _opening_words(conn: sqlite3.Connection, channel: str) -> List[Tuple[int, str]]:
    """`openings`, each with its words as its harness's rules read them (its `words`, as stored, else read)."""
    tid = query.type_ids(conn, ["user_message"]).get("user_message")
    if tid is None:
        return []
    cols = agent_log.columns(conn, "events")
    kind = "e.p_kind" if "p_kind" in cols else "NULL"
    said = "e.p_words" if "p_words" in cols else "NULL"
    if _by_type(conn, channel, [tid]):
        where = f"e.event_type_id = ? AND ifnull(+e.{agent_log.CHANNEL}, '') = ?"
        args: Tuple[Any, ...] = (tid, channel)
    else:
        where = f"ifnull(e.{agent_log.CHANNEL}, '') = ? AND +e.event_type_id = ?"
        args = (channel, tid)
    harness = None
    switches = harness_history.boundaries(conn, channel)
    out: List[Tuple[int, str]] = []
    for row, stored, words, text in conn.execute(f"SELECT e.row_id, {kind}, {said}, e.text FROM events e WHERE {where} "
                                                 f"ORDER BY e.row_id", args):
        if not stored or words is None:
            harness = harness or agent_harness(conn, channel) or ""
            read_kind, read_words = harnesses.words(text or "", harness_history.harness_at(switches, row, harness or None))
            stored, words = stored or read_kind, words if words is not None else read_words
        if stored in OPENS:
            out.append((row, words))
    return out


def span(conn: sqlite3.Connection, channel: str, first: int, upper: int, skip: Sequence[str] = (),
         preview: Optional[int] = PREVIEW, uncut: Optional[Sequence[str]] = None, lean: bool = False,
         rows: Optional[Sequence[int]] = None, changed_programs: bool = False) -> List[Dict[str, Any]]:
    """The channel's events from row `first` to row `upper` -- or, `rows`, of those rows alone -- none of `skip`'s
    types nor any record, each as `page` reads it (from no directory; `lean`: as `_read`'s) -- MOST at most, oldest
    first: a turn's conversation (drawn.py's `tail`)."""
    cols = _Columns(conn)
    if not cols.ok:
        return []
    skipped = {tid for name, tid in cols.ids.items() if name in skip or (is_record(name) and name not in event_types.EXEC_RECORDS)}
    if rows is None:
        got = _rows(conn, cols, channel, first, upper, None, sorted(skipped), MOST)
    else:
        got = [r for r in (query.one_of(conn, cols.select, "channel", channel, row) for row in sorted(set(rows)))
               if r is not None and r[1] not in skipped]
    if not got:
        return []
    harness = agent_harness(conn, channel, got, cols)
    reading = _Calls(conn, channel, harness, cols)
    whole = {cols.ids[t] for t in uncut or () if t in cols.ids}
    out = [_event(r, cols, channel, harness, None if r[1] in whole else preview, False, reading, lean)
           for r in got]
    return [e for e in out if e["type"] not in event_types.EXEC_RECORDS or e["parts"]
            or (changed_programs and e["properties"].get("program_rows"))]


def withdrawn(conn: sqlite3.Connection, channel: str) -> List[Dict[str, Any]]:
    """The channel's events ag withdrew, now: [{row, read (the read of the call it came with; None: not known), at}],
    by their rows -- few: those of calls hung up on (`_withdrawn`, each looked up by its row)."""
    if "_withdrawn" not in agent_log.tables(conn):
        return []
    return [{"row": row, "read": read, "at": agent_log.seconds(at)} for row, read, at in conn.execute(
        f"SELECT w.row_id, w.read_id, w.withdrawn_at FROM _withdrawn w CROSS JOIN events e ON e.row_id = w.row_id "
        f"WHERE ifnull(+e.{agent_log.CHANNEL}, '') = ? ORDER BY w.row_id", (channel,))]


def reads(conn: sqlite3.Connection, channel: str, after: int, first: int, limit: int) -> Tuple[List[Dict[str, Any]], int, bool]:
    """The channel's model calls (ag's read log) after read `after` (-1: from the newest before row `first` -- the
    call that came before the page's events -- or the first), oldest first, `limit` at most: ([{id, at, row (the event
    it answered)}], the cursor to read on from, more)."""
    if agent_log.CHANNEL not in agent_log.columns(conn, "_reads"):
        return [], max(after, 0), False
    if after < 0:
        got = conn.execute(f"SELECT max(read_id) FROM _reads WHERE ifnull({agent_log.CHANNEL}, '') = ? AND row_id < ?",
                           (channel, first)).fetchone()[0]
        after = got - 1 if got is not None else 0
    rows = conn.execute(f"SELECT read_id, read_at, row_id FROM _reads WHERE ifnull({agent_log.CHANNEL}, '') = ? "
                        f"AND read_id > ? ORDER BY read_id LIMIT ?", (channel, after, limit + 1)).fetchall()
    more = len(rows) > limit
    rows = rows[:limit]
    out: List[Dict[str, Any]] = [{"id": r[0], "at": agent_log.seconds(r[1]), "row": r[2]} for r in rows]
    return out, (out[-1]["id"] if out else after), more


def page(conn: sqlite3.Connection, channel: str, after: int = 0, before: Optional[int] = None, types: Optional[Sequence[str]] = None,
         skip: Optional[Sequence[str]] = None, limit: int = LIMIT, preview: Optional[int] = PREVIEW, stored: bool = False,
         reads_after: Optional[int] = None, newest: Optional[Dict[str, int]] = None, spans: bool = False,
         uncut: Optional[Sequence[str]] = None, tail: Optional[int] = None, openings: bool = False,
         digests: bool = False) -> Dict[str, Any]:
    """A page of the channel's events (module doc): those after row `after` and before row `before` (None: to the
    newest), of `types` alone (None: any) and none of `skip`, `limit` at most; a conversation's event its parts alone,
    or with its text and payload as stored too (`stored`). {events, first, next, more, newest, remade, withdrawn, reads,
    reads_next, reads_more}: `next` the cursor -- every event of the channel from `first` to it is in this page --,
    `more` whether events past `limit` come before `before`; `reads` the channel's model calls after `reads_after`
    (`reads`; None: none read). `newest` ({type: n}): of each type named, its newest n alone, up to the page's bound
    (module doc; `_floors`). `spans`: each text once, the page's `spans` saying where the others were (`_spanned`).
    `uncut`: of these types, no body cut (records a reader reads whole:
    no event_body asked for each). `tail` (n): the latest turn before `before`, as Chat draws it -- its start, its n
    newest conversation events and what of the rest it draws, whole; the rest outlined (drawn.py's `tail`); `openings`:
    each turn's start beside the page (drawn.py's `opening_list`) -- and, with `tail`, the user messages before the
    turn that open none (`others`: drawn.py's `others_before`). `digests`: of its records, each whose message is stored
    with its words' digest (drawn.py's `stored_words`: a first read's, step 36's B2)."""
    after = max(0, int(after or 0))
    limit = max(1, min(int(limit), MOST))
    preview = None if preview is not None and preview <= 0 else preview      # (0: none cut, as with None)
    top = query.high_water(conn)
    out: Dict[str, Any] = {"events": [], "first": after + 1, "next": after, "more": False, "newest": top, "remade": after > top,
           "withdrawn": [], "reads": [], "reads_next": max(reads_after or 0, 0), "reads_more": False, "spans": []}
    cols = _Columns(conn)
    if out["remade"] or not cols.ok:
        return out
    if tail is not None or openings:
        from lighthouse.agents.knowledge.history import drawn     # (it reads with this module's readers)
        if tail is not None:
            got = drawn.tail(conn, channel, steps=max(1, int(tail)), before=before, preview=preview, uncut=uncut,
                             reads_after=reads_after)
            if openings:
                got["openings"], got["others"] = drawn.openings_and_others(conn, channel, got["first"])
            return _spanned(got) if spans else got
        out["openings"] = drawn.opening_list(conn, channel)
    first = after + 1
    upper = top if before is None else min(top, int(before) - 1)
    ids = None if types is None else [cols.ids[t] for t in types if t in cols.ids]
    skipped = [cols.ids[t] for t in skip or () if t in cols.ids]
    whole = {cols.ids[t] for t in uncut or () if t in cols.ids}

    def cut_to(r: Sequence[Any]) -> Optional[int]:
        return None if r[1] in whole else preview

    rows = _rows(conn, cols, channel, first, upper, ids, skipped, limit + 1)
    more = len(rows) > limit
    rows = rows[:limit]
    harness = agent_harness(conn, channel, rows, cols)
    reading = _Calls(conn, channel, harness, cols)
    floors = _floors(conn, cols, channel, first, upper, newest) if newest else {}
    kept = [r for r in rows if r[1] not in floors or r[0] >= floors[r[1]]]
    out.update(events=[_event(r, cols, channel, harness, cut_to(r), stored, reading) for r in kept], first=first,
               more=more, next=rows[-1][0] if more else max(after, upper), withdrawn=withdrawn(conn, channel))
    if digests:
        from lighthouse.agents.knowledge.history import drawn     # (it reads with this module's readers)
        drawn.stored_words(conn, channel, out["events"])
    if reads_after is not None:
        out["reads"], out["reads_next"], out["reads_more"] = reads(conn, channel, int(reads_after), first, limit)
    return _spanned(out) if spans else out


def _floors(conn: sqlite3.Connection, cols: _Columns, channel: str, first: int, upper: int,
            newest: Dict[str, int]) -> Dict[int, int]:
    """Of each type `newest` names (by id), the row of its n-th newest in the channel from `first` to `upper` -- its rows
    before that one not among its newest n -- where it has as many there (module doc): from the conversations' index
    alone (`events_conversation`: each row's type in it), newest first."""
    wanted = {cols.ids[t]: max(1, int(n)) for t, n in newest.items() if t in cols.ids}
    if not wanted or upper < first:
        return {}
    marks = ", ".join("?" for _ in wanted)
    seen: Dict[int, int] = collections.Counter()
    out: Dict[int, int] = {}
    for row, tid in conn.execute(f"SELECT e.row_id, e.event_type_id FROM events e WHERE ifnull(e.{query.column('channel')}, '') = ? "
                                 f"AND e.event_id IS NOT NULL AND e.row_id >= ? AND e.row_id <= ? "
                                 f"AND +e.event_type_id IN ({marks}) ORDER BY e.row_id DESC",
                                 (channel, first, upper, *wanted)):
        seen[tid] += 1
        if seen[tid] == wanted[tid]:
            out[tid] = row
            if len(out) == len(wanted):
                break
    return out


def _u16(s: str) -> int:
    """How long `s` is in UTF-16 code units (a JavaScript string's length)."""
    return len(s) if s.isascii() else len(s.encode("utf-16-le", "surrogatepass")) // 2


def _long_strings(value: Any, path: List[Any], out: List[Tuple[List[Any], str]]) -> None:
    """Every string of `value` of SPAN_LEAST characters or more, with its path in it, in order."""
    if isinstance(value, str):
        if len(value) >= SPAN_LEAST:
            out.append((path, value))
    elif is_object(value):
        for k, v in value.items():
            _long_strings(v, path + [k], out)
    elif is_list(value):
        for i, v in enumerate(value):
            _long_strings(v, path + [i], out)


def _emptied(e: Dict[str, Any], paths: List[List[Any]]) -> Dict[str, Any]:
    """`e` with the string at each of `paths` made empty: what holds them copied, never changed in place (a sender or a
    part may be another read's, kept)."""
    e = dict(e)
    mine = {id(e)}
    for path in paths:
        node: Any = e
        for step in path[:-1]:
            child: Any = node[step]
            if id(child) not in mine:
                child = dict(child) if is_object(child) else list(child)
                mine.add(id(child))
                node[step] = child
            node = child
        node[path[-1]] = ""
    return e


def _spanned(out: Dict[str, Any]) -> Dict[str, Any]:
    """The page `out` with each text sent once (module doc): in each event, a string of SPAN_LEAST characters or more
    found in its longest string (the first of the longest) made empty, its `spans` {row, path, within (the longest's
    path), start, end} -- where in the longest it is, in UTF-16 code units."""
    events: List[Dict[str, Any]] = []
    spans: List[Dict[str, Any]] = []
    for e in out["events"]:
        found: List[Tuple[List[Any], str]] = []
        _long_strings(e, [], found)
        mine: List[Dict[str, Any]] = []
        if len(found) > 1:
            within, whole = max(found, key=lambda f: len(f[1]))
            for path, s in found:
                if path is within:
                    continue
                at = whole.find(s)
                if at >= 0:
                    start = _u16(whole[:at])
                    mine.append({"row": e["row"], "path": path, "within": within, "start": start, "end": start + _u16(s)})
        events.append(_emptied(e, [s["path"] for s in mine]) if mine else e)
        spans += mine
    return {**out, "events": events, "spans": spans}


class NoSuch(LookupError):
    """No such event of the channel, or nothing at that path of it."""


def body(conn: sqlite3.Connection, channel: str, row: int, path: Sequence[Any]) -> Any:
    """The value at `path` of the channel's event of row `row` (its form in `page`, nothing cut): a body a preview cut,
    by its Cut's path. NoSuch: no such event of the channel, or no such path in it."""
    cols = _Columns(conn)
    if not cols.ok:
        raise NoSuch(f"no event {row}")
    r = query.one_of(conn, cols.select, "channel", channel, int(row))
    if r is None:
        raise NoSuch(f"no event {row} of {channel}")
    harness = agent_harness(conn, channel)
    value: Any = _event(r, cols, channel, harness, None, True, _Calls(conn, channel, harness, cols))
    for step in path:
        if is_object(value) and isinstance(step, str) and step in value:
            value = value[step]
        elif is_list(value) and type(step) is int and 0 <= step < len(value):
            value = value[step]
        else:
            raise NoSuch(f"event {row}: nothing at {list(path)}")
    return value


def empty(after: int = 0, reads_after: Optional[int] = None) -> Dict[str, Any]:
    """The page of a channel with no database yet: nothing in it."""
    return {"events": [], "first": max(0, after) + 1, "next": max(0, after), "more": False, "newest": 0,
            "remade": False, "withdrawn": [], "reads": [], "reads_next": max(reads_after or 0, 0), "reads_more": False,
            "spans": []}



# ---------------------------------------------------------------- AgentAPI's reads of events (the view's)

PROPERTY = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")   # a property's name, as ag's column for it (p_<name>) takes it


def events(group: GroupId, agent: str, after: int = 0, before: Optional[int] = None,
           types: Optional[Sequence[str]] = None, skip: Optional[Sequence[str]] = None, limit: int = LIMIT,
           preview: Optional[int] = PREVIEW, stored: bool = False, reads_after: Optional[int] = None,
           newest: Optional[Dict[str, int]] = None, spans: bool = False, uncut: Optional[Sequence[str]] = None,
           tail: Optional[int] = None, openings: bool = False, digests: bool = False,
           scoped: bool = False, fresh: bool = False) -> EventPage:
    """`page` of the group's database (store.py's: in the home's one database, every group's); a group with no
    database yet, an empty page."""
    try:
        log, context = store.history_files(group)
    except FileNotFoundError:
        if scoped and (not fresh or homes.copied(homes.HOME)):
            raise NotFound(f"no agent {agent} in {group}") from None
        return EventPage.from_dict(empty(after, reads_after))
    if not os.path.exists(log):
        if scoped and (not fresh or homes.copied(homes.HOME)):
            raise NotFound(f"no agent {agent} in {group}")
        return EventPage.from_dict(empty(after, reads_after))

    # A replaced replica may have exactly the same last row as the old log.
    def file_ids():
        attached = context or query.context_beside(log)
        paths = (log, attached) if attached else (log,)
        return [(s.st_dev, s.st_ino) for s in map(os.stat, paths)]

    files = file_ids()
    conn = query.connect(log, store.TIMEOUT, context=context)
    try:
        from lighthouse.core.db import changes
        conn.execute("BEGIN")
        pos = changes.held(conn) or {}
        scope = (pos.get("scope"), pos.get("channels"))
        if scoped and fresh:
            # A creation observed by this service can return an empty page before placement is recorded.
            # If the snapshot already names a placement, that record (including removal) takes precedence.
            authorized = (scope[0] == "whole" or agent in (scope[1] or ()) or
                          (scope[0] is None and not homes.copied(homes.HOME)))
            recorded, placed_group = placement.recorded_group(conn, agent)
            if authorized and not recorded:
                return EventPage.from_dict(empty(after, reads_after))
            if not authorized or placed_group != group:
                raise NotFound(f"no agent {agent} in {group}")
        elif scoped and placement.group_of(conn, agent) != group:
            raise NotFound(f"no agent {agent} in {group}")
        got = page(conn, agent, after=after, before=before, types=types, skip=skip, limit=limit, preview=preview,
                   stored=stored, reads_after=reads_after, newest=newest, spans=spans, uncut=uncut, tail=tail,
                   openings=openings, digests=digests)
        if files != file_ids():
            raise sqlite3.OperationalError("history was replaced during read")
        got["source"] = hashlib.sha256(json.dumps([files, scope]).encode()).hexdigest()
    finally:
        conn.close()
    return EventPage.from_dict(got)


def event_body(group: GroupId, agent: str, row: int, path: Sequence[Any]) -> Any:
    """`body`: NotFound as it says."""
    conn = store.group_db(group)
    if conn is None:
        raise NotFound(f"no database for {group}")
    try:
        return body(conn, agent, row, list(path))
    except NoSuch as exc:
        raise NotFound(str(exc)) from exc
    finally:
        conn.close()


def _marks(values: Collection[Any]) -> str:
    return ", ".join("?" for _ in values)


def app_events(group: GroupId, types: Sequence[str], after: int = 0, agent: Optional[str] = None,
               agents: Optional[Sequence[str]] = None, properties: Optional[Dict[str, str]] = None,
               limit: Optional[int] = None) -> List[AppEvent]:
    """The group's database's events (store.py's: in the home's one database, every group's) of `types`, each with
    every property ag keeps beside it, its time as stored (AppEvent). A property `properties` names that the database
    keeps for no event: none."""
    wanted = dict(properties or {})
    if any(not PROPERTY.fullmatch(str(name)) for name in wanted):
        raise Invalid(f"not a property's name: {', '.join(sorted(str(n) for n in wanted))}")
    if not types or (agents is not None and not agents):
        return []
    conn = store.group_db(group)
    if conn is None:
        return []
    try:
        columns = query.columns(conn)
        names = {r[0]: r[1] for r in conn.execute(
            f"SELECT event_type_id, name FROM event_types WHERE name IN ({_marks(types)})", list(types))}
        if not names or any(f"p_{name}" not in columns for name in wanted):
            return []
        where, args = ["e.row_id > ?", f"e.event_type_id IN ({_marks(names)})"], [after, *names]
        for name, value in wanted.items():
            where.append(f"e.p_{name} = ?")
            args.append(value)
        if agents is not None:
            where.append(f"e.{agent_log.CHANNEL} IN ({_marks(agents)})")
            args += list(agents)
        if agent is not None:
            where.append(f"e.{agent_log.CHANNEL} = ?")
            args.append(agent)
        if limit is not None:
            args.append(limit)
        kept = [c for c in sorted(columns) if c.startswith("p_")]
        rows = conn.execute(
            f"SELECT e.row_id, e.event_type_id, e.payload_json, e.text, e.inserted_at"
            f"{''.join(', e.' + c for c in kept)} FROM events e WHERE {' AND '.join(where)} ORDER BY e.row_id"
            + (" LIMIT ?" if limit is not None else ""), args).fetchall()
    finally:
        conn.close()
    out: List[AppEvent] = []
    for r in rows:
        try:
            payload = json.loads(r["payload_json"])
        except (TypeError, ValueError):
            payload = None
        beside = {c[2:]: r[c] for c in kept if r[c] is not None}
        out.append(AppEvent(row=r["row_id"], type=names[r["event_type_id"]], at=r["inserted_at"],
                         agent=beside.get("channel"), text=r["text"], payload=payload, properties=beside))
    return out


def agent_history(group: GroupId, agent: str, first_row: int, last_row: Optional[int] = None) -> Dict[str, Any]:
    """data.history: the agent's own events from row `first_row` (to `last_row`), each clipped; to its newest."""
    return view_reads.history(group, agent, first_row, last_row)


def stored_events(group: GroupId, rows: Sequence[Any]) -> List[Dict[str, Any]]:
    """The events `rows` as stored, each payload parsed: given each as a row, or a run of them as [first, last]
    (group.py's `stored`). Refused for none, or more than one request may pick."""
    from lighthouse.agents.knowledge.history import group as group_events
    return group_events.stored(group, list(rows))


# ---- its model calls (the read log)

def detail(group: GroupId, agent: str, llm: Optional[List[Dict[str, Any]]] = None) -> Dict[str, Any]:
    """data.agent: its calls and reads, what is pending, its tasks, builds and checks, the group's model calls for
    it, the tokens it was sent by kind, what the user wrote as it worked."""
    return view_reads.agent(group, agent, llm)


def read(group: GroupId, read_id: int) -> Dict[str, Any]:
    """data.context: every item the read put in the context, in order, each one's text clipped."""
    return view_reads.context(group, read_id)


def read_by_kind(group: GroupId, read_id: int) -> Dict[str, Any]:
    """data.read: what the read put in the context, by kind -- each group's and each name's tokens and items."""
    return view_reads.read(group, read_id)


# ---------------------------------------------------------------- the transcript: the conversation as parts

TRANSCRIPT_ITEMS = 400      # the most events `transcript` returns at once


def transcript(group: GroupId, channel: str, after: Optional[int] = None, before: Optional[int] = None) -> Dict[str, Any]:
    """The channel's conversation as the transcript shows it: each event's row, type, time and
    `parts` (`parts`), oldest first, at most TRANSCRIPT_ITEMS of them -- those after row `after`,
    else the newest before row `before` (None: the newest of all). `earlier` says whether the
    channel has events before the first; reaching its newest, the items end with its pending
    events (row None): what the model answered that no call has stored yet."""
    conn = store.group_db(group)
    if conn is None:
        return {"error": f"no database for gatherer {group!r}"}
    try:
        if not agent_log.channels_kept(conn):
            return dict(agent_log.NOTHING_YET)
        cols = ("SELECT e.row_id, t.name AS type, e.text, e.payload_json, e.inserted_at FROM events e "
                f"LEFT JOIN event_types t ON t.event_type_id = e.event_type_id WHERE ifnull(e.{agent_log.CHANNEL}, '') = ? AND {agent_log.NOT_RECORD} ")
        if after is not None:
            rows = conn.execute(cols + "AND e.row_id > ? ORDER BY e.row_id LIMIT ?",
                                (channel, after, TRANSCRIPT_ITEMS + 1)).fetchall()
            newest = len(rows) <= TRANSCRIPT_ITEMS
            rows = rows[:TRANSCRIPT_ITEMS]
        else:
            rows = conn.execute(cols + "AND e.row_id < ? ORDER BY e.row_id DESC LIMIT ?",
                                (channel, before if before is not None else 2 ** 62, TRANSCRIPT_ITEMS)).fetchall()[::-1]
            newest = before is None
        harness = agent_records.harness_in(conn, channel)
        items = [{"row_id": r["row_id"], "type": r["type"] or "?", "at": agent_log.seconds(r["inserted_at"]),
                  "parts": view_parts.parts(r["type"] or "?", r["payload_json"], r["text"], harness=harness)} for r in rows]
        earlier = False
        if items:
            earlier = conn.execute(f"SELECT 1 FROM events e WHERE ifnull(e.{agent_log.CHANNEL}, '') = ? AND e.row_id < ? AND {agent_log.NOT_RECORD} LIMIT 1",
                                   (channel, items[0]["row_id"])).fetchone() is not None
        elif after is not None:
            earlier = True
        if newest:
            for r in agent_records.replies(conn, channel):
                items.append({"row_id": None, "type": r.type, "at": agent_log.seconds(r.received_at),
                              "parts": view_parts.parts(r.type, r.payload_json, r.text, harness=harness)})
        return {"items": items, "earlier": earlier, "newest": newest}
    finally:
        conn.close()
