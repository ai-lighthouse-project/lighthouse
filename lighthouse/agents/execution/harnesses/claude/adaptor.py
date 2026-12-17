"""Claude Code's adaptor: its Anthropic Messages API messages as the context
manager's events (`to_events`), and the context back as messages (`to_messages`).

Claude Code's messages as the context manager's events -- the policy-specific
half of the claude harness, with `to_messages` (the way back, below).

    events = to_events(messages)        # what the hook's routing sends in a `rewrite`

What Claude Code's messages are is harness_kit's (lighthouse/agents/execution/harnesses/claude/): a message
is split into PIECES, one per content block -- the message with that block alone --
and each piece is read as a Part of a Kind: the user's words, the model's, its tool
calls and their results, or one of Claude Code's own notes. Which event type each
Kind becomes is the adaptor's (`HarnessAdaptor.event_types`):

    the user's words     USER_MESSAGE (a command they typed that Claude Code expands
                         into a prompt is theirs, and the prompt Claude Code's)
    the user's image     USER_MESSAGE
    a tool's result      TOOL_OUTPUT
    the model's words    AGENT_MESSAGE
    a tool call          TOOL_CALL
    thinking             AGENT_REASONING (0 tokens, no text: kept and sent back, never read)
    Claude Code's own    CONTEXT (its reminders, a command's caveats or output, a skill's
                         instructions, a subagent's report, a system message)

Anthropic messages have no ids, so to_events gives each piece one: a hash of its
content CHAINED to the id of the piece before it (`chain_ids`). Claude Code re-sends
its whole history, in order, on every call -- it never sees the context the model
was given -- so a piece gets the same id on every re-send and the history is stored
once; and a piece that repeats an earlier one word for word (a user's second
"continue", a tool re-added after its removal) follows other pieces, so it is an
event of its own, not the earlier one again. Claude Code moves its `cache_control`
markers from block to block between calls, so they are taken out of the piece (and
its hash): the same block is the same event wherever the marker sits.

When Claude Code rewrites history further back (its own compaction; or, resuming a
session, its notes at the start: the tools a connector announced mid-session listed
among the deferred ones instead), every chained id after the change would differ, and
the whole history after it would be stored again. A `Continuity` guards against that.
It holds the channel's last TAIL events as the group stored them (the server's
`latest`, read on every call: nothing is remembered between calls, so a hook server
started again, or another one, carries on as well), and finds where they are in the
request by the ids themselves: an id is the hash of its piece and of the id before it,
so two stored events whose ids link pieces next to each other in the request are
there, in that order. The run of such links holding the channel's newest stored event
of the conversation, the stored history's end, is where the request carries on (on
nearly every call it holds every stored event): the pieces after it are chained from
there -- new, whatever they repeat -- and only those, and the stored ones linked before
them, are sent. Not the last run in the request, nor one of Claude Code's own notes
alone: it sends some of its notes again word for word (resumed, that a connector's tools
were removed, then added again; after a failed call, after the user's next words), and
those stored earlier link to one another as well; taken for the end, they left the
user's message before them unsent. Notes stored twice are each taken where the longer
run goes on.
Where the history's end is not in the request, Claude Code went back, and the case is
told apart (`Continuity.carry_on`) and logged by the hook: a rewind (the user's words
after a run, where the stored history went on otherwise: the fork), a compaction (its
summary in the request; never a run of the notes it sends again with it), its own notes
at the end rewritten, or none of these. Order is told by the links, not by the rows:
notes ag stored before the request they followed (`request_last`) still link where
Claude Code sends them -- and so the last TAIL events are counted without Claude Code's
own notes (`COUNTED`), every note stored among them coming too: however many notes were
stored ahead of the user's message, the piece before it in the request is among them.
(Counted with them, more than TAIL notes left neither of the message's neighbours there:
the newest stored event, it was never found, and a run of those notes Claude Code sent
again after the user's next words was taken for where the request carried on.) Without
a link (the first call, Claude Code rewriting the pieces at the end themselves), every
piece's id is the chain from the request's start, which the history re-sent unchanged
reproduces.
One rewrite reaches a piece itself: when Claude Code joins two user messages in a row
into one -- a turn that got no answer and the user's next words, or the last message a
compaction summarizes and its instruction -- it adds a newline to the end of the first
one's last text block. A stored user text is found in that form too (`merged_key`); its
id is still checked against the piece as stored.
Nothing of the context manager is imported here.

The context manager's answer as Claude Code's messages -- the policy-specific
half of the claude harness, with `to_events` (the way in, above).

    messages = to_messages(answer["context"], messages)   # the request's new `messages`

The context is the events the policy kept, as they were sent -- the pieces
`to_events` made, one block each -- and the context manager's own messages,
`{"type": "ag", "name", "text"}`. Consecutive pieces of one role are joined
into one message again (the API wants a turn's blocks together, a tool_result
right after its tool_use); an `ag` message is a system-role message, as Claude
Code sends its own environment notes.

The events are stored without `cache_control` (`to_events`), so Claude Code's
cache markers in its messages -- one, on its last message's last block, moved
along each call -- are put back: the same markers, counted from the end, on the
last blocks of the context's last messages. Anthropic caches a request's prefix
up to a marker; without them every call would pay for the whole context again.
The markers on the system prompt and the tools are Claude Code's own and not
touched here. Nor are the fields Claude Code puts on its messages
(`output_config`): `to_events` stores role and content alone, and they go back
on the context's message with the same blocks (`with_fields`). Claude Code's own
system notes, which `to_events` may store before the request they close, go
back where it sent them (`as_sent`). `finish` does all of this.

System-role messages, by `system_messages`: "keep" (the default) sends them as
Claude Code does, but one the API would refuse where it is made user text
(`placed`), each text block a `<system-reminder>`, the form Claude Code gives its
own notes in a user turn -- its tool search blocks, which only a system message may
hold, first moved on to where one is taken (`tools_placed`). Bare, the context
manager's notes read as the user's own words: a request made to another session, put
right before this one's request and joined into its turn, was taken for part of it,
and the request for the other session's (2026-12-06, a coordinator's first request:
on Haiku in 4 of 7 trials, none of 12 marked; on Sonnet in none of 6 either way).
Marked or not, they are never stored: Claude Code never sees the request as sent,
and its next one carries on from its own. A request that carried one back between
two stored pieces would read as a rewind, the note and what follows it stored as new
-- only a request Claude Code never sends can do that. The API takes one that says
something only where Claude Code puts its own (`fits`): right after a user message
(or the model's turn ending in a server tool's result: `takes_system`), and last or
right before the model's turn; an effort directive alone (`content: []`) anywhere.
"user" sends every one that says something as user-turn `<system-reminder>` text
(`as_user`), for a gateway that moves system messages into the model's system
instruction, where a new one per call would keep the request from caching. Nothing
of the context manager is imported here.
"""

import hashlib
import json
from typing import Dict, Iterable, List, Optional, Set, Tuple
from lighthouse.agents.execution.harnesses import Kind
from lighthouse.agents.execution.harnesses.claude import transcript as rules_transcript
from lighthouse.agents.execution.model_calls.adaptor import part_properties
# the rules, as this module had them
from lighthouse.agents.execution.harnesses.claude.transcript import (COMPACTED, HARNESS_MARKERS, OTHERS_WROTE,  # noqa: F401
                                                        HARNESS_TEXTS, RETRY_NOTES, RETRY_OPENINGS, SKILL,
                                                        TYPED_COMMAND, blocks_of, is_compacted_summary, is_harness_text,
                                                        pieces, text_of, typed_command, without_cache_control)
from typing import List, Optional
from lighthouse.agents.execution.model_calls.adaptor import CHANNEL, AG, CWD, HarnessAdaptor
import copy
from typing import Optional


from lighthouse.agents.model.harness_history import CONTINUE, PORTABLE
from lighthouse.agents.model.event_types import (AGENT_MESSAGE, AGENT_REASONING, CONTEXT,  # noqa: E402
                                              CONVERSATION, TOOL_CALL, TOOL_OUTPUT, USER_MESSAGE)
from lighthouse.agents.execution.harnesses import registry
#: Every event type to_events makes, and nothing else: the conversation's (the agent layer's catalog).
OUTPUTS = CONVERSATION
#: Which event type each Kind of a piece becomes (the adaptor's `event_types`): the user's words (typed commands, a
#: message sent mid-turn, answers to what the harness asked as it worked) a user message; the model's words, reasoning
#: and calls, and the tools' results, their own; any other Kind -- the harness's own notes, a skill's instructions, a
#: subagent's report -- CONTEXT, carried as it is and never conversation.
EVENT_TYPES = {Kind.USER: USER_MESSAGE, Kind.USER_COMMAND: USER_MESSAGE, Kind.MID_TURN: USER_MESSAGE,
               Kind.ASK_REPLY: USER_MESSAGE, Kind.AGENT: AGENT_MESSAGE, Kind.REASONING: AGENT_REASONING,
               Kind.TOOL_CALL: TOOL_CALL, Kind.TOOL_RESULT: TOOL_OUTPUT}
#: The Kinds of the user's own words: what EVENT_TYPES makes a user message.
USER_KINDS = frozenset(k for k, t in EVENT_TYPES.items() if t == USER_MESSAGE)
#: The cases a Continuity falls back to where the stored history's end is not in the request (`carry_on`), as logged.
HOW_FELL_BACK = {"compaction": "Claude Code compacted its history", "rewind": "a rewind",
                 "rewritten": "Claude Code rewrote its own notes at the end", "unknown": "no compaction or rewind in it"}

HARNESS = registry.harness("claude")   # the registry's, one a process (DESIGN.md, "Step 20c")


def classify(item, event_types: Dict[str, str] = EVENT_TYPES) -> str:
    """The name of a piece's event type, by the piece alone (a command the user typed is Claude Code's here: its
    neighbours make it theirs, `types_of`). Never raises: anything it does not know is CONTEXT."""
    return event_types.get(rules_transcript.kind_of(item), CONTEXT)


def types_of(items: list, event_types: Dict[str, str] = EVENT_TYPES) -> Tuple[List[str], Set[int]]:
    """Each piece's event type, as its Part reads (`ClaudeCode.read`) -- a command the user typed that Claude Code
    expands into a prompt the user's message, and the prompt it expands to Claude Code's -- and the indexes of those
    prompts."""
    parts = HARNESS.read(items)
    return [event_types.get(p.kind, CONTEXT) for p in parts], {i for i, p in enumerate(parts) if p.detail.get("expands")}

TAIL = 20      # the channel's last stored events a Continuity looks for in the request, counted in COUNTED alone
#: The event types the TAIL counts: all to_events makes but Claude Code's own notes (CONTEXT), which come too among
#: them -- a run of them stored ahead of the user's message (`request_last`) never pushes its neighbours out.
COUNTED = tuple(t for t in OUTPUTS if t != CONTEXT)


def piece_key(item) -> str:
    """The piece's JSON, keys sorted (cache_control already taken out): what makes two pieces the same."""
    return json.dumps(item, sort_keys=True, ensure_ascii=False)


def item_id(item, previous: str = "") -> str:
    """`sha256:` of the id of the piece before it (none: "") and the piece's JSON."""
    return key_id(piece_key(item), previous)


def key_id(key: str, previous: str = "") -> str:
    """item_id, of a piece's `piece_key`."""
    return "sha256:" + hashlib.sha256((previous + "\n" + key).encode("utf-8")).hexdigest()


def chain_ids(items: list, seed: str = "") -> List[str]:
    """Each piece's id, chained from the request's start."""
    ids, previous = [], seed
    for item in items:
        previous = item_id(item, previous)
        ids.append(previous)
    return ids


def merged_key(item) -> Optional[str]:
    """The piece_key of a user's text piece as Claude Code sends it joined with the user message after
    it: the newline it adds to the end of the first one's last text block. None: not a user's text."""
    blocks = blocks_of(item) if isinstance(item, dict) and item.get("role") == "user" else []
    if len(blocks) != 1 or blocks[0].get("type") != "text" or not isinstance(blocks[0].get("text"), str):
        return None
    return piece_key({**item, "content": [{**blocks[0], "text": blocks[0]["text"] + "\n"}]})


class Continuity:
    """Where a request carries on from its channel's history as the group stored it: `stored`, the
    channel's last TAIL events as (payload, id), oldest first (the server's `latest`)."""

    def __init__(self, stored: Iterable[Tuple[object, str]] = (), seed: str = ""):
        self.seed = seed
        self.known: Dict[str, List[str]] = {}       # piece_key, or its merged_key -> the ids it is stored with
        self.stored: Dict[str, str] = {}            # id -> the piece_key it is the hash of
        self.order: Dict[str, int] = {}             # id -> when it was stored among them: the newest highest
        self.own: Dict[str, bool] = {}              # id -> whether it is Claude Code's own note (CONTEXT)
        self.how: Optional[str] = None              # the case `carry_on` found for the last request
        self.at: Optional[int] = None               # and the index of the first piece new after the run, None: all
        for n, (payload, event_id) in enumerate(stored):
            key = piece_key(payload)
            self.stored[event_id], self.order[event_id], self.own[event_id] = key, n, classify(payload) == CONTEXT
            for k in dict.fromkeys(k for k in (key, merged_key(payload)) if k is not None):
                self.known.setdefault(k, []).append(event_id)

    def ids(self, items: list, parts: Optional[list] = None) -> Tuple[List[Optional[str]], int]:
        """(each piece's id, None for one not sent; the index of the first piece to send). The run of stored
        pieces where the request carries on (`carry_on`; `parts`, the pieces read, if the caller has them) keeps
        its ids and is sent, and the pieces after it are chained from it -- new, whatever they repeat. Without
        one, every id is chained from the request's start and every piece is sent."""
        keys = [piece_key(it) for it in items]
        found = self.carry_on(items, keys, parts)
        self.at = found[0] + len(found[1]) if found else None
        if found is None:
            return chain_ids(items, self.seed), 0
        start, run = found
        ids: List[Optional[str]] = [None] * start + run
        for key in keys[start + len(run):]:
            ids.append(key_id(key, ids[-1]))
        return ids, start

    def carry_on(self, items: list, keys: List[str], parts: Optional[list]) -> Optional[Tuple[int, List[str]]]:
        """(the index of its first piece, its ids) of the run of stored pieces the request carries on from, case by
        case, the case in `how`; None: from nothing stored, all of it new. First the stored history's end:
          whole, end   the run holding the newest stored event of the conversation (not one of Claude Code's own
                       notes: those it sends again word for word, rewrites and moves, and a run of them sent again
                       after the user's words -- after a failed call's message, its notes changed and stored after
                       it -- is no end) -- of two, the one it is linked to the piece before in (a run's first piece is
                       only taken for the stored one: the user's words again, word for word, with the same notes
                       after them make a run of their own), then the longer, then the later; "whole" when it holds
                       every stored event, as on nearly every call.
          rewritten    the same, but Claude Code's notes stored after that event are not after it in the request: it
                       rewrote them (rebuilding its request, its tools to be found by ToolSearch since: their notes
                       made one), left them out, or sent them again after the user's next words.
        Without it in the request, Claude Code went back, and fell back to what it went back to:
          rewind       the user's words the stored history goes on without come right after a run -- the fork -- or
                       right before one stored after other words (`cut_off`): the fork with the newest stored event;
                       without one (a rewind to the first message), all of it is new.
          compaction   its summary is in the request, and no fork: the run with the newest stored event; without one,
                       all after the summary is new. In a compacted history, never a run of only the notes it sends
                       again with the summary (COMPACTION_REPEAT), whatever the case.
          unknown      none of these: the same; none of the stored in the request (a rewind further back than they
                       reach, Claude Code rewriting it all), all of it new."""
        self.how = "new"
        if not self.stored:
            return None
        runs = self.runs(keys)
        newest = max(self.order.values())
        said = max((n for i, n in self.order.items() if not self.own[i]), default=newest)
        rank = lambda r: (max(self.order[i] for i in r[1]), len(r[1]))         # noqa: E731 - ties: the later (max: the first)
        shown = lambda r: next(k for k, i in enumerate(r[1]) if self.order[i] == said) > 0     # noqa: E731 - not first
        end = max((r for r in runs if any(self.order[i] == said for i in r[1])),
                  key=lambda r: (shown(r), len(r[1])), default=None)
        if end is not None:
            self.how = "whole" if len(end[1]) == len(self.stored) else "end" if rank(end)[0] == newest else "rewritten"
            return end
        parts = parts if parts is not None else HARNESS.read(items)
        compacted = any(p.kind == Kind.COMPACTION_SUMMARY for p in parts)
        if compacted:
            runs = [r for r in runs if any(parts[i].kind != Kind.COMPACTION_REPEAT for i in range(r[0], r[0] + len(r[1])))]
        kept = [r for r in runs if not self.cut_off(parts, *r)]
        users = [i for i, p in enumerate(parts) if p.kind in USER_KINDS]
        starts = sorted(s for s, _ in runs) + [len(items)]

        def forks(r) -> bool:                    # the user's words after the run, before the next run
            after, upto = r[0] + len(r[1]), next(s for s in starts if s > r[0])
            return any(after <= i < upto for i in users)
        forks = [r for r in kept if forks(r)]
        if forks or len(kept) < len(runs):
            self.how = "rewind"
            return max(forks, key=rank, default=None)
        best = max(kept, key=rank, default=None)
        newer = [i for i, n in self.order.items() if best is None or n > rank(best)[0]]
        self.how = "compaction" if compacted else \
            "rewritten" if best is not None and all(self.own[i] for i in newer) else "unknown"
        return best

    def runs(self, keys: List[str]) -> List[Tuple[int, List[str]]]:
        """Every run of stored pieces in the request (`linked`, each as long as it goes), as (the index of its first
        piece, its ids), from the request's end back."""
        out, end = [], len(keys) - 1
        while end > 0:
            run = self.linked(keys, end)
            if run:
                out.append((end + 1 - len(run), run))
            end -= len(run) or 1                 # its pieces end no other run
        return out

    def cut_off(self, parts: list, start: int, run: List[str]) -> bool:
        """Whether the user's words come right before the stored run at `start` that its first piece was not stored
        after: what it was stored after is known -- one of the stored, or the start of a request -- and so is not
        there (`linked` would have found it). The user's words came in between: a rewind to them, with Claude Code's
        notes after them as they were after the words they replace."""
        if start == 0 or parts[start - 1].kind not in USER_KINDS:
            return False
        key = self.stored[run[0]]
        return key_id(key) == run[0] or any(key_id(key, before) == run[0] for before in self.stored)

    def fallback(self) -> Optional[str]:
        """What the hook logs when the stored history's end was not in the last request (`how`), else None."""
        if self.how not in HOW_FELL_BACK:
            return None
        where = f"new from piece {self.at} on" if self.at is not None else "all of it new"
        return f"the stored history's end is not in the request: {HOW_FELL_BACK[self.how]}, {where}"

    def linked(self, keys: List[str], end: int) -> List[str]:
        """The stored ids of the pieces up to `end` that link to one another, back from it -- at least it
        and the one before it -- oldest first; [] if those two do not. A piece stored more than once among them
        (Claude Code's notes, sent again word for word) is the one stored that the longest such run goes back
        from -- of two, the newer: a run of the copies stored first stops where the request goes on as it did
        after the second."""
        runs = (self.back(keys, end, this) for this in self.known.get(keys[end], ()))
        return max(runs, key=lambda run: (len(run), self.order[run[-1]]) if run else (0, 0), default=[])

    def back(self, keys: List[str], end: int, this: str) -> List[str]:
        """`linked`, with the piece at `end` taken for the stored `this`."""
        run = [this]
        for k in range(end, 0, -1):
            before = next((b for b in self.known.get(keys[k - 1], ()) if key_id(self.stored[run[0]], b) == run[0]), None)
            if before is None:
                break
            run.insert(0, before)
        return run if len(run) > 1 else []


def event(item, item_id: str, kind: Optional[str] = None, part=None) -> dict:
    """The piece as an event of type `kind` (None: as `classify` has it). A command the user typed reads as they typed it
    ("/greet Bob"), not as Claude Code's tags around it. With its `part` (the rules' reading of it), it carries what
    they read as its properties (`part_properties`)."""
    out = {"type": kind or classify(item), "id": item_id, "payload": item}
    text = (typed_command(item) if out["type"] == USER_MESSAGE else None) or text_of(item)
    if out["type"] == USER_MESSAGE and text == CONTINUE:
        out["type"] = CONTEXT
    if text is not None:
        out["text"] = text
    if out["type"] == AGENT_REASONING:
        out["tokens"] = 0
    found = part_properties(part) if part is not None else {}
    if found:
        out["properties"] = found
    return out


def is_system(event: dict) -> bool:
    """Whether the event is a piece of a system-role message (Claude Code's notes of its own)."""
    payload = event.get("payload")
    return isinstance(payload, dict) and payload.get("role") == "system"


def request_last(events: List[dict], expansions: frozenset = frozenset()) -> List[dict]:
    """`events` with the harness's own notes that follow the user's last request moved before it.

    A read answers the last event of a call, and the policy answers a user's request. Claude Code sends
    its environment notes (a system-role message) AFTER the user's first request, so on a session's
    first call the last event would be those notes. Moved before the request (system-role notes only:
    `to_messages` puts those back where Claude Code sent them; a note inside the request's own
    message, a `!` command's output after the command, stays), they are stored, and shown, ahead of it; their ids are given before the move (to_events), so the history re-sent on
    later calls is stored once all the same. The prompt a command the user typed expands to (by id in
    `expansions`: types_of) stays right after the command, and the notes after it move all the same."""
    last = max((i for i, e in enumerate(events) if e["type"] == USER_MESSAGE), default=None)
    after = events[last + 1:] if last is not None else []
    if not after or any(e["type"] != CONTEXT or not (is_system(e) or e["id"] in expansions) for e in after):
        return events                     # a note in the request's own message (a `!` command's output) stays
    notes = [e for e in after if is_system(e)]
    first = last
    while first > 0 and events[first - 1]["type"] == USER_MESSAGE:
        first -= 1
    return events[:first] + notes + events[first:last + 1] + [e for e in after if not is_system(e)]


def compacted_opening(items: list, typed=None) -> set:
    """The pieces Claude Code sends with a compacted history that are not the conversation (by index): when the history
    opens with its summary (`COMPACTED`), the summary and every note of its own up to the first reply to the user's
    first words after it, or to a note queued in their name that opens the turn instead (another session's message) --
    its reminders and environment notes again, the /compact command's lines, the files it read
    before restored ("Called the Read tool ..."), its tools announced again (COMPACTION_REPEAT). The group holds the
    history they stand for, and built in its place; what the conversation said there (the reply it kept, the user's
    words, the note that opened the turn, the prompt a command they typed expands to) stays. Nothing, for a history that does not open with the
    summary."""
    return {i for i, p in enumerate(HARNESS.read(items)) if p.kind == Kind.COMPACTION_REPEAT or p.detail.get("opens")}


def to_events(messages: list, continuity: Optional[Continuity] = None,
              event_types: Dict[str, str] = EVENT_TYPES) -> List[dict]:
    """The events Claude Code's messages are, in order -- but for its notes after the user's last request, moved
    before it (`request_last`), and, after it compacted its history, its summary and the notes it sent with it, left
    out (COMPACTION_REPEAT). With the channel's `continuity`, only from the previous request's last pieces on (see the
    module's doc). `event_types`: which event type each Kind becomes (HarnessAdaptor's)."""
    items = HARNESS.items(messages)
    parts = HARNESS.read(items)
    ids, start = continuity.ids(items, parts) if continuity is not None else (chain_ids(items), 0)
    types = [event_types.get(p.kind, CONTEXT) for p in parts]
    dropped = {i for i, p in enumerate(parts) if p.kind == Kind.COMPACTION_REPEAT or p.detail.get("opens")}
    return request_last([event(items[k], ids[k], types[k], parts[k]) for k in range(start, len(items)) if k not in dropped],
                        frozenset(ids[k] for k, p in enumerate(parts) if p.detail.get("expands")))


AG = "ag"


def ag_message(text: str) -> dict:
    """A system-role message carrying the context manager's text."""
    return {"role": "system", "content": [{"type": "text", "text": text}]}


def join(items: List[dict]) -> List[dict]:
    """Items as messages: consecutive items of one role joined, their blocks in order."""
    out: List[dict] = []
    for item in items:
        blocks = item.get("content")
        if isinstance(blocks, str):
            blocks = [{"type": "text", "text": blocks}]
        if out and out[-1].get("role") == item.get("role") and isinstance(blocks, list):
            out[-1] = {**out[-1], "content": list(out[-1]["content"]) + list(blocks)}
        else:
            out.append({**item, "content": list(blocks) if isinstance(blocks, list) else blocks})
    return out


def cache_markers(messages: Optional[list]) -> List[tuple]:
    """(the block it is on, without it; the marker) for each cache_control marker in Claude Code's
    messages, in order."""
    out = []
    for m in messages or []:
        for b in m.get("content") if isinstance(m, dict) and isinstance(m.get("content"), list) else []:
            if isinstance(b, dict) and isinstance(b.get("cache_control"), dict):
                out.append(({k: v for k, v in b.items() if k != "cache_control"}, b["cache_control"]))
    return out


def with_markers(out: List[dict], markers: List[tuple]) -> List[dict]:
    """`out` with Claude Code's cache markers back: each on the block Claude Code put it on, where the
    context still holds that block (its last copy); the rest on the last cacheable blocks (not
    thinking blocks) of the context's last messages, counted from the end."""
    placed_on, left = set(), []
    for block, marker in markers:
        hit = None
        for i in range(len(out) - 1, -1, -1):
            blocks = out[i].get("content")
            if isinstance(blocks, list):
                k = next((k for k in range(len(blocks) - 1, -1, -1) if blocks[k] == block), None)
                if k is not None:
                    hit = (i, k)
                    break
        if hit is None:
            left.append(marker)
            continue
        i, k = hit
        out[i] = {**out[i], "content": [*out[i]["content"][:k], {**block, "cache_control": dict(marker)},
                                        *out[i]["content"][k + 1:]]}
        placed_on.add(i)
    rest = [i for i in range(len(out) - 1, -1, -1) if i not in placed_on]
    for i, marker in zip(rest, reversed(left)):
        blocks = out[i].get("content")
        if not isinstance(blocks, list):
            continue
        for k in range(len(blocks) - 1, -1, -1):
            b = blocks[k]
            if isinstance(b, dict) and b.get("type") not in ("thinking", "redacted_thinking"):
                blocks[k] = {**b, "cache_control": dict(marker)}
                break
    return out


def _flat(messages: Optional[list]) -> List[tuple]:
    """(role, block without cache_control) for every block of `messages`, in order."""
    out = []
    for m in messages or []:
        if not isinstance(m, dict):
            continue
        content = m.get("content")
        blocks = [{"type": "text", "text": content}] if isinstance(content, str) else list(content or [])
        out += [(m.get("role"), without_cache_control(b)) for b in blocks if isinstance(b, dict)]
    return out


def _same(flat: List[tuple], sent: List[tuple], p: int) -> Optional[int]:
    """Where in `flat` the block at `sent[p]` is: the same copy, counted from the end -- a block Claude
    Code sent more than once (a tool re-added, a repeated note) pairs with its own occurrence, and the
    context's end is the request's end -- or None when the context no longer holds that copy."""
    block = sent[p][1]
    later = sum(1 for _, b in sent[p + 1:] if b == block)
    found = [k for k, (_, b) in enumerate(flat) if b == block]
    return found[-(later + 1)] if len(found) > later else None


def as_sent(out: List[dict], messages: Optional[list], whole: bool = False) -> List[dict]:
    """`out` with each of Claude Code's own system-role messages back where Claude Code had it: right
    after the block that came before it in Claude Code's request. `to_events` stores a session's
    first notes before the request (so the read answers the request); shown there, inside the user's
    turn, the model would take them for the user's words. A block Claude Code sent more than once is
    matched copy for copy, counted from the end (`_same`). A system message the context no longer
    holds, or whose neighbour it no longer holds, stays where it is."""
    sent = _flat(messages)
    flat = []                                       # out's blocks; with `whole`, a message with none kept whole
    for m in out:
        blocks = m.get("content")
        if whole and isinstance(blocks, list) and not blocks:
            flat.append((m.get("role"), {"__whole__": m}))
        else:
            flat += _flat([m])
    i = 0
    while i < len(sent):
        role, _ = sent[i]
        if role != "system" or i == 0:
            i += 1
            continue
        j = i
        while j < len(sent) and sent[j][0] == "system":
            j += 1
        notes = [b for _, b in sent[i:j]]
        at = [_same(flat, sent, p) for p in range(i, j)]
        anchor = _same(flat, sent, i - 1)
        if None not in at and anchor is not None and anchor not in at:
            moved = set(at)
            rest = [x for k, x in enumerate(flat) if k not in moved]
            where = anchor - sum(1 for k in moved if k < anchor)
            flat = rest[:where + 1] + [("system", b) for b in notes] + rest[where + 1:]
        i = j
    if not sent:
        return out
    if not whole:
        return join([{"role": r, "content": [b]} for r, b in flat])
    rebuilt, after_whole = [], False
    for r, b in flat:
        if "__whole__" in b:
            rebuilt.append(b["__whole__"])
        elif rebuilt and not after_whole and rebuilt[-1].get("role") == r:
            rebuilt[-1] = {**rebuilt[-1], "content": rebuilt[-1]["content"] + [b]}
        else:
            rebuilt.append({"role": r, "content": [b]})
        after_whole = "__whole__" in b
    return rebuilt


SERVER_RESULT = "_tool_result"         # a server tool's result block: web_search_tool_result, ... (not tool_result)


def takes_system(prev: Optional[dict]) -> bool:
    """Whether the API takes a system message that says something right after `prev`: a user message, or the
    model's turn ending in a server tool's result (Anthropic's rule: "role 'system' must follow a 'user' message or
    an 'assistant' message ending in a server tool result"). Not first, nor after the model's words."""
    if prev is None or prev.get("role") not in ("user", "assistant"):
        return False
    if prev.get("role") == "user":
        return True
    blocks = prev.get("content")
    last = blocks[-1] if isinstance(blocks, list) and blocks and isinstance(blocks[-1], dict) else {}
    kind = str(last.get("type") or "")
    return kind.endswith(SERVER_RESULT) and kind != "tool_result"


def fits(prev: Optional[dict], nxt: Optional[dict]) -> bool:
    """Whether a system message that says something may sit between `prev` and `nxt` (None: none) -- where Claude
    Code puts its own: after a user message (`takes_system`), and last or right before the model's turn."""
    return takes_system(prev) and (nxt is None or nxt.get("role") == "assistant")


def tools_placed(out: List[dict]) -> List[dict]:
    """`out` with the tool search blocks (`tool_addition`, `tool_removal`) of each system-role message
    the API would refuse where it is (`fits`) moved on to the next place it takes one: a system message
    right before the next assistant message that follows a user message, else at the end. Only a system
    message may hold them, so they cannot go into the user turn as its text does (`placed`). In Claude
    Code's own history they always sit between a user message and an assistant reply; a context that
    leaves that reply out (a build's summary in its place) leaves them before a user turn. Moved on,
    the tools are still offered before the model next answers. They go out ahead of a system message
    that keeps its place, so the blocks stay in order: a tool added, then removed, is still added
    before it is removed (the API refuses a removal of a tool not yet added)."""
    fixed, moving = [], []
    for i, m in enumerate(out):
        nxt = out[i + 1] if i + 1 < len(out) else None
        prev = fixed[-1] if fixed else None
        stays = m.get("role") == "system" and fits(prev, nxt)
        if moving and ((m.get("role") == "assistant" and takes_system(prev)) or stays):
            fixed.append({"role": "system", "content": moving})
            moving = []
        blocks = m.get("content")
        if m.get("role") == "system" and not stays and isinstance(blocks, list):
            tools = [b for b in blocks if isinstance(b, dict) and b.get("type") in INLINE_TOOLS]
            if tools:
                moving += tools
                rest = [b for b in blocks if not (isinstance(b, dict) and b.get("type") in INLINE_TOOLS)]
                if not rest:
                    continue
                m = {**m, "content": rest}
        fixed.append(m)
    if moving:
        fixed.append({"role": "system", "content": moving})
    return join(fixed)


def placed(out: List[dict]) -> List[dict]:
    """`out` with each system-role message that says something the API would refuse where it is (`fits`) --
    before a user message, or after the model's words: a context that ends on the model's last reply, with the
    context manager's notes after it -- made a user message, each text block a `<system-reminder>` (`reminder`),
    joined into the user turn beside it: marked as notes, not the user's words, whatever they say. An effort
    directive alone (`content: []`) the API takes anywhere: it stays."""
    fixed = []
    for i, m in enumerate(out):
        nxt = out[i + 1] if i + 1 < len(out) else None
        if m.get("role") == "system" and m.get("content") and not fits(out[i - 1] if i else None, nxt):
            blocks = m["content"] if isinstance(m["content"], list) else [{"type": "text", "text": m["content"]}]
            m = {**m, "role": "user", "content": [reminder(b) if isinstance(b, dict) else b for b in blocks]}
        fixed.append(m)
    return join(fixed)


REMINDER_OPEN, REMINDER_CLOSE = "<system-reminder>", "</system-reminder>"
SYSTEM_MESSAGES = ("keep", "user")      # how finish() sends system messages: see there


def reminder(block: dict) -> dict:
    """A text block as a system reminder (already one: as it is); any other block as it is."""
    if block.get("type") != "text" or str(block.get("text") or "").lstrip().startswith(REMINDER_OPEN):
        return block
    return {**block, "text": f"{REMINDER_OPEN}\n{block.get('text') or ''}\n{REMINDER_CLOSE}"}


def as_user(out: List[dict]) -> List[dict]:
    """`out` with every system-role message that says something made user text -- each text block a
    `<system-reminder>`, the form Claude Code gives its other notes -- joined into the user turn beside
    it. A system message with no text (an effort directive: `content: []` and `output_config`), or with
    a block that only a system message may hold (tool search's `tool_addition`), is left as it is:
    the API takes it where Claude Code put it. Why: a gateway that moves every system message into the
    model's one system instruction changes the request's front whenever Claude Code adds one, and
    nothing after it is cached; as user text the request only grows at its end."""
    fixed = []
    for m in out:
        blocks = m.get("content")
        if m.get("role") == "system" and isinstance(blocks, list) and blocks \
                and all(isinstance(b, dict) and b.get("type") == "text" for b in blocks) \
                and any(str(b.get("text") or "").strip() for b in blocks):
            m = {"role": "user", "content": [reminder(b) if isinstance(b, dict) else b for b in blocks]}
        fixed.append(m)
    return join(fixed)


def with_fields(out: List[dict], messages: Optional[list]) -> List[dict]:
    """`out` with each of Claude Code's messages' own fields (`output_config`: the effort the turn after
    it ran at) back on the message of the context that holds the same blocks with the same role --
    where `as_sent` has put Claude Code's notes, the fields are valid again. The last message gets the
    request's last message's fields when the roles agree, even if its blocks were joined with others."""
    sent = [m for m in messages or [] if isinstance(m, dict)]
    for m in sent:
        fields = {k: v for k, v in m.items() if k not in ("role", "content")}
        if not fields:
            continue
        blocks = [b for _, b in _flat([m])]
        for i, o in enumerate(out):
            if o.get("role") == m.get("role") and [b for _, b in _flat([o])] == blocks:
                out[i] = {**o, **fields}
                break
    if sent and out and out[-1].get("role") == sent[-1].get("role"):
        out[-1] = {**out[-1], **{k: v for k, v in sent[-1].items() if k not in ("role", "content")}}
    return out


def finish(out: List[dict], messages: Optional[list], system_messages: str = "keep") -> List[dict]:
    """The context's messages made a request's: Claude Code's own system notes back where it sent them
    (`as_sent`), its cache markers put back (`with_markers`), its messages' own fields back on theirs
    (`with_fields`); then the system messages: tool search's blocks moved on to where the API takes
    them (`tools_placed`; after the markers, so one moved to the end does not take Claude Code's), then with `system_messages` "keep" only those the API would refuse where
    they are made user text (`placed`); with "user" every one that says something made user-turn
    system reminders (`as_user`)."""
    if system_messages not in SYSTEM_MESSAGES:
        raise ValueError(f"system_messages: {system_messages!r}, not one of {SYSTEM_MESSAGES}")
    if system_messages == "user":
        return as_user(tools_placed(with_fields(with_markers(as_sent(out, messages, whole=True),
                                                             cache_markers(messages)), messages)))
    # tool blocks moved after the markers are put back: one moved to the end does not take the marker
    return with_fields(placed(tools_placed(with_markers(as_sent(out, messages), cache_markers(messages)))), messages)


INLINE_TOOLS = ("tool_addition", "tool_removal")     # tool search's blocks: the request's state, not history


def only_sent_tools(items: List[dict], messages: Optional[list]) -> List[dict]:
    """`items` with no more of each inline tool block (`tool_addition`, `tool_removal`) than Claude Code's
    request carries, the latest kept. Those blocks say which tools the request offers, and need the beta
    header Claude Code sends with them: a request Claude Code sent without them (its retry of a refused
    call) must not get stored ones back."""
    sent: dict = {}
    for _, b in _flat(messages):
        if b.get("type") in INLINE_TOOLS:
            key = piece_key(b)
            sent[key] = sent.get(key, 0) + 1
    kept = []
    for item in reversed(items):
        blocks = item.get("content")
        b = blocks[0] if isinstance(blocks, list) and len(blocks) == 1 and isinstance(blocks[0], dict) else None
        if b is not None and b.get("type") in INLINE_TOOLS:
            key = piece_key(without_cache_control(b))
            if not sent.get(key):
                continue
            sent[key] -= 1
        kept.append(item)
    return kept[::-1]


def offered_tools(tools: Optional[list]) -> Optional[set]:
    """The names of the tools a request's `tools` offers -- deferred ones (`defer_loading`) too; None
    for a request that names none (nothing to check references against)."""
    if not isinstance(tools, list):
        return None
    return {t["name"] for t in tools if isinstance(t, dict) and isinstance(t.get("name"), str)}


def unloaded(name: str) -> dict:
    """What a tool search's reference to a tool the request does not offer becomes: words, not a reference."""
    return {"type": "text", "text": f"Loaded {name}. It is not available now."}


def only_offered_references(messages: List[dict], offered: Optional[set]) -> List[dict]:
    """`messages` with each tool search result's reference to a tool the request does not offer (`tool_reference`,
    its tool neither in `offered` nor defined by an inline `tool_addition`) made words (`unloaded`); with None
    `offered`, as they are. The API refuses a reference to a tool it is not given ("Tool reference ... not found
    in available tools"), and Claude Code offers a deferred tool only while its own history loads it: a stored
    result of an earlier tool search -- Claude Code's history compacted since, or the tool's MCP server not
    connected yet when the turn began -- can name a tool the request leaves out. Claude Code drops such
    references from its own messages; the context's are dropped here."""
    if offered is None:
        return messages
    names = set(offered)
    for _, b in _flat(messages):                 # the tools the request defines inline (tool search's blocks)
        tool = b.get("tool") if b.get("type") == "tool_addition" else None
        if isinstance(tool, dict) and tool.get("type") == "tool_definition" and isinstance(tool.get("definition"), dict) \
                and isinstance(tool["definition"].get("name"), str):
            names.add(tool["definition"]["name"])

    def missing(b) -> bool:
        return isinstance(b, dict) and b.get("type") == "tool_reference" and b.get("tool_name") not in names

    def dangling(b) -> bool:                     # a tool search's result naming such a tool
        return isinstance(b, dict) and b.get("type") == "tool_result" and isinstance(b.get("content"), list) \
            and any(missing(r) for r in b["content"])

    out = []
    for m in messages:
        blocks = m.get("content") if isinstance(m, dict) else None
        if not isinstance(blocks, list) or not any(dangling(b) for b in blocks):
            out.append(m)
            continue
        out.append(dict(m, content=[dict(b, content=[unloaded(r["tool_name"]) if missing(r) else r for r in b["content"]])
                                    if dangling(b) else b for b in blocks]))
    return out


def to_messages(context: list, messages: Optional[list] = None, system_messages: str = "keep",
                offered: Optional[set] = None) -> List[dict]:
    """The context as Claude Code's messages: each event's payload as it was sent, consecutive
    ones of a role joined, each `ag` message a system-role message, inline tool blocks only as the
    request carries them (`only_sent_tools`), finished as a request (`finish`), and tool search's references
    only to the tools the request offers (`offered`; `only_offered_references`)."""
    items = []
    for entry in context:
        if not isinstance(entry, dict):
            continue
        if entry.get("type") == AG and entry.get("name") == PORTABLE:
            items.append({"role": "user", "content": [
                {"type": "text", "text": f"Earlier conversation record:\n{entry.get('text') or ''}"}]})
        elif entry.get("type") == AG:
            items.append(ag_message(str(entry.get("text") or "")))
        elif isinstance(entry.get("payload"), dict):
            items.append(entry["payload"])
    return only_offered_references(finish(join(only_sent_tools(items, messages)), messages, system_messages), offered)


class ClaudeAdaptor(HarnessAdaptor):
    """`system_messages`: how the context goes back -- "keep" (system messages as Claude Code sends
    them) or "user" (as user-turn system reminders, for a gateway that moves system messages into the
    model's system instruction). The hook sets it per request (see to_messages.finish)."""
    name = "claude"
    harness = HARNESS
    outputs = OUTPUTS
    event_types = EVENT_TYPES
    other = CONTEXT
    accepts = OUTPUTS + (AG,)
    properties = (CHANNEL, CWD)
    system_messages = "keep"
    continuity = None       # where the request carries on (`to_events`), for an adaptor `for_channel` made
    offered = None          # the names of the tools the request offers (to_messages.offered_tools); None: unchecked

    def for_channel(self, continuity: Continuity, tools: Optional[list] = None) -> "ClaudeAdaptor":
        """This adaptor, for one request of a channel: its events' ids carry on from the channel's stored ones, and
        the context's tool search references name only tools the request's `tools` offers."""
        a = copy.copy(self)
        a.continuity = continuity
        a.offered = offered_tools(tools)
        return a

    def to_events(self, messages: list):
        events = to_events(messages, self.continuity, self.event_types)
        seed = self.continuity.seed if self.continuity is not None else ""
        if seed:
            for event in events:
                event["id"] = seed + ":" + event["id"]
        return events

    def to_messages(self, context: list, messages: list):
        return to_messages(context, messages, self.system_messages, self.offered)
