"""Running a harness headless: driven by a program instead of a person at its terminal (DESIGN.md, "Headless drivers").
A Driver holds the harness's own protocol -- what to write to its stdin, and what each line on its stdout means -- so
whatever runs the process (the runtime) names no harness. One Driver is made per process (the terminal part's
`headless_driver`) and keeps that process's state: the turn under way, the messages written but not taken in yet, what
it asks.

    opening()             the lines to write as the process starts, before any message
    message(text, key)    the lines that give it a message; `key`, the caller's own for it, comes back in a TOOK fact
                          once the harness has taken the message in
    interrupt()           the lines that stop the turn under way, its answer cut off
    answer(ask, choice)   the lines that answer an Ask it made (choice: `Ask`'s doc); raises AnswerError
    taken_back(session, busy)   read on mid-session, no opening written: a process a driver before this one drove (the
                          agent service restarted while its supervisor held it), its own id for the session and whether
                          a turn runs
    read(event)           what one line it wrote (a JSON object) says, as a list of facts, each a dict:

        {WRITE: line}       a line to write to it now (a reply its protocol needs, a message held until it could go)
        {SESSION: id}       its own id for the session (codex's thread)
        {TOOK: key}         it took in the message given with `key`: into the turn under way, or a turn of its own
        {DROPPED: key}      it will never take that message in: a turn stopped before it had (Esc as it started)
        {BEGAN: True}       a turn began: for a message, or one it started by itself (a background task's end)
        {ENDED: True, "error": its words or None, "stopped": whether `interrupt` cut it off}    the turn ended
        {FAILED: words}     something went wrong that does not end the turn
        {ASK: Ask}          it waits on an answer to this before it goes on
        {SETTLED: ask id}   it no longer waits on that one: answered, or dropped with its turn

A Driver that `interrupts` can stop a turn and leave the process running. One that `steers` takes a message while a
turn runs: the harness puts it into the turn at its next step (Claude Code between tool calls; codex's `turn/steer`),
or runs it after. This base, built from the terminal part's `headless_message` and `headless_event`, does neither: it
is given a message only between turns, takes each as it is written, and asks nothing.
"""

import json
import time
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Dict, List, Optional

from .base import AnswerError, picked

if TYPE_CHECKING:
    from .contract import Terminal

WRITE, SESSION, TOOK, BEGAN, ENDED = "write", "session", "took", "began", "ended"           # what `read` says
FAILED, ASK, SETTLED, DROPPED = "failed", "ask", "settled", "dropped"
PERMISSION, QUESTION, PLAN = "permission", "question", "plan"      # what an Ask is


@dataclass
class Ask:
    """What a harness running headless asks before it goes on, and the `choice` each kind is answered with:

        PERMISSION   a tool call it may not make unasked: {"allow": bool, "text": why not, or None}
        QUESTION     its tool that asks the user: answered as Chat answers one -- {"answers": [one per question:
                     {"options": [places, from 0], "text": own words, or None}]}
        PLAN         a plan to approve: the harness's own plan choice ({"plan": how, "text": what to change}), or
                     {"allow": bool, "text"}"""
    id: str                                     # the harness's id for the request: what the answer names
    kind: str                                   # PERMISSION, QUESTION or PLAN
    tool: str = ""                              # the tool it is about, as the harness names it
    call: Optional[str] = None                  # the tool call it is about, where the harness says (its record's id)
    said: str = ""                              # what it asks, in a line
    input: Dict[str, Any] = field(default_factory=dict)       # what the call would run with: a command, a change
    questions: List[Dict[str, Any]] = field(default_factory=list)   # a QUESTION's: {id, header, question,
    #                                                                 multiSelect, options}
    plan: Optional[str] = None                  # a PLAN's text
    view: Optional[Dict[str, Any]] = None       # the call as its harness shows it (ToolCall.view): a command, an edit
    #: Whether the harness records it in the log itself, as an `asked` event (Facts.ASKED) -- its own record of the
    #: session, or a hook of its own reporting it -- so whatever runs the process need not.
    recorded: bool = False
    at: float = field(default_factory=time.time)
    raw: Dict[str, Any] = field(default_factory=dict, repr=False)   # the request as the harness made it: its driver's

    def as_row(self) -> Dict[str, Any]:
        """As the runtime keeps it: everything but `raw` and `recorded`."""
        return {"id": self.id, "kind": self.kind, "tool": self.tool, "call": self.call, "said": self.said,
                "input": self.input, "questions": self.questions, "plan": self.plan, "view": self.view, "at": self.at}

    def asked(self, key: str) -> Dict[str, Any]:
        """What an `asked` event of it holds (Facts.ASKED's data, as a permission's hook report gives it), under `key`,
        its own in the log -- for one the harness does not record itself (`recorded`)."""
        return {"call": key, "kind": self.kind, "tool": self.tool, "said": self.said, "input": self.input,
                "view": self.view, "tool_call": self.call, "agent": None, "async": False, "turn": None,
                **({"questions": self.questions} if self.kind == QUESTION else {}),
                **({"plan": self.plan} if self.kind == PLAN else {})}

    def as_asked(self) -> Dict[str, Any]:
        """As the terminal part's asks have it (`answer_keys`' `ask`): {kind, questions} or {kind, plan}."""
        return {"kind": self.kind, "questions": self.questions} if self.kind == QUESTION else \
            {"kind": self.kind, "plan": self.plan}


def flat(text: Any) -> str:
    """`text` on one line, its runs of white space one space each: what an Ask says it asks."""
    return " ".join(str(text or "").split())


def line(obj: Dict[str, Any]) -> str:
    """One JSON object, as a line to write."""
    return json.dumps(obj, ensure_ascii=False) + "\n"


def allowed(choice: Any) -> bool:
    """Whether a PERMISSION's (or a PLAN's) `choice` lets it go ahead: {"allow": true}. Raises AnswerError where it
    says neither."""
    if not isinstance(choice, dict) or not isinstance(choice.get("allow"), bool):
        raise AnswerError("allow it or not: {\"allow\": true | false}")
    return bool(choice["allow"])


def said_answers(ask: Ask, choice: Dict[str, Any]) -> List[Dict[str, Any]]:
    """A QUESTION's `choice` read against its questions (base.py's `picked`): each {question, labels, text, ...}."""
    return picked(ask.as_asked(), choice)


class Driver:
    """The base: a terminal part's `headless_message` and `headless_event`, a turn at a time (module doc)."""
    steers = False
    interrupts = False              # whether `interrupt` can stop a turn (else only ending the process does)
    stopping = False                # a turn interrupted, not ended yet

    def __init__(self, harness: "Terminal"):
        self.harness = harness
        self.skill_root: Optional[str] = None

    def opening(self) -> List[str]:
        return []

    def message(self, text: str, key: Any) -> List[str]:
        return [self.harness.headless_message(text)]

    def interrupt(self, *, defer: bool = True) -> List[str]:
        return []

    def answer(self, ask: Ask, choice: Dict[str, Any]) -> List[str]:
        raise AnswerError("it asks nothing headless")

    def taken_back(self, session: str, busy: bool) -> None:
        return None

    def read(self, event: Dict[str, Any]) -> List[Dict[str, Any]]:
        got = self.harness.headless_event(event) or {}
        out: List[Dict[str, Any]] = []
        if got.get("session"):
            out.append({SESSION: got["session"]})
        if got.get("ended"):
            out.append({ENDED: True, "error": got.get("error"), "stopped": False})
        elif got.get("error"):
            out.append({FAILED: got["error"]})
        return out
