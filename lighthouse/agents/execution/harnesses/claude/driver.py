"""Claude Code run headless through its stream-json control protocol (driver.py's Driver; DESIGN.md, "Headless
drivers"): `-p` with stream-json in and out, each message it takes in echoed back (`--replay-user-messages`), and what
it would ask in its terminal asked over stdio (`--permission-prompt-tool stdio`) -- the launcher's `headless_args`,
DRIVER_ARGS -- driven as the Agent SDK drives it.

    StreamDriver    one process's protocol: messages, its echoes, a turn's start and end, interrupts, what it asks
    PLAN_MODES      a plan approved "auto" or "manual": the permission mode it then switches to
    DENIED          a permission refused with no reason given, as the model is told

What it says (Claude Code 2.1.336, checked against the running one: tests/test_headless_drivers.py's lines are its own):

    - A message is a `user` line, written whenever it comes. One sent mid-turn is taken in at the turn's next step
      (between tool calls), or run after the turn.
    - Each message taken in is echoed back (`isReplay`), in the order written.
    - A turn starts with a `system` `init` line and ends with a `result` line.
    - Control requests go both ways, each with an id. Ours (`initialize`, `interrupt`, `set_permission_mode`) are
      answered by a `control_response`. Its `can_use_tool` is what it would ask in its terminal: a permission, an
      AskUserQuestion, an ExitPlanMode. We answer it with `{behavior: allow, updatedInput}` (a question's answers in the
      input's `answers`: {question: the labels joined by ", ", or the reader's own words}) or `{behavior: deny,
      message}`. A `control_cancel_request` takes one back.
    - Any other request of its own is refused, so it never waits on one.
    - Stopped before any of its answer came, a run with no terminal KEEPS the message in its conversation, marked
      interrupted, and sends it again with its next call -- its terminal takes it back into its box instead. An
      interrupt as it starts up takes the turn and the message with it, unechoed: the message is DROPPED.
"""

import json
from typing import Any, Dict, List, Set, Tuple

from .. import driver as drive
from ..base import AnswerError, one_line
from .transcript import PLAN_CHARS, ask_of, tool_call

#: A plan approved headless with "auto" or "manual" (its terminal's choices 1 and 2): the permission mode it then
#: switches to, by its control request `set_permission_mode`.
PLAN_MODES = {"auto": "auto", "manual": "default"}
DENIED = "The user did not allow this."      # a permission refused with no reason given, as the model is told


class StreamDriver(drive.Driver):
    """Claude Code run `-p` with stream-json in and out (module doc)."""
    steers = interrupts = True

    def __init__(self, harness: Any):
        super().__init__(harness)
        self.waiting: List[Tuple[Any, str]] = []    # (key, text): the messages written, not yet taken in, in order
        self.turn = False                     # a turn under way
        self.stopping = False                 # interrupted, the turn not ended yet
        self.cut: Set[Any] = set()            # the keys of the messages written before the interrupt
        self.still = ""                       # what its interrupt's answer says is still queued (`still_queued`)
        self.stops: Set[str] = set()          # our interrupt requests' ids
        self.asked: Dict[str, drive.Ask] = {}       # what it waits on, by its request's id
        self.count = 0

    def _request(self, request: Dict[str, Any]) -> str:
        self.count += 1
        return drive.line({"type": "control_request", "request_id": f"g-{self.count}", "request": request})

    @staticmethod
    def _response(request_id: str, response: Dict[str, Any]) -> str:
        return drive.line({"type": "control_response", "response": {"subtype": "success", "request_id": request_id,
                                                                     "response": response}})

    def opening(self) -> List[str]:
        return [self._request({"subtype": "initialize"})]

    def taken_back(self, session: str, busy: bool) -> None:
        self.turn = busy

    def message(self, text: str, key: Any) -> List[str]:
        self.waiting.append((key, text))
        return [drive.line({"type": "user", "message": {"role": "user", "content": text}})]

    def interrupt(self, *, defer: bool = True) -> List[str]:
        """Its control request `interrupt`. A message written before it and not taken in when the turn ends is one it
        dropped (DROPPED), unless the answer says it is still queued."""
        if not self.turn and not self.waiting:
            return []
        self.stopping = True
        self.cut |= {k for k, _ in self.waiting}
        written = self._request({"subtype": "interrupt"})
        self.stops.add(f"g-{self.count}")
        return [written]

    @staticmethod
    def _text(content: Any) -> str:
        """A user message's words, as it echoes them: a string, or its text blocks."""
        if isinstance(content, str):
            return content
        if not isinstance(content, list):
            return ""
        return "".join(str(b.get("text") or "") for b in content if isinstance(b, dict))

    def answer(self, ask: drive.Ask, choice: Dict[str, Any]) -> List[str]:
        if ask.kind == drive.QUESTION:
            said = {p["question"]: p["text"].strip() if p["text"] is not None else ", ".join(p["labels"])
                    for p in drive.said_answers(ask, choice)}
            out = [self._response(ask.id, {"behavior": "allow", "updatedInput": {**ask.input, "answers": said}})]
        elif ask.kind == drive.PLAN and isinstance(choice, dict) and "plan" in choice:
            how = choice.get("plan")
            if how in PLAN_MODES:
                out = [self._response(ask.id, {"behavior": "allow", "updatedInput": ask.input}),
                       self._request({"subtype": "set_permission_mode", "mode": PLAN_MODES[str(how)]})]
            elif how == "change":
                out = [self._response(ask.id, {"behavior": "deny", "message": one_line(choice.get("text"))})]
            else:
                raise AnswerError("approve the plan (auto or manual) or say what to change")
        elif drive.allowed(choice):
            out = [self._response(ask.id, {"behavior": "allow", "updatedInput": ask.input})]
        else:
            why = choice.get("text").strip() if isinstance(choice.get("text"), str) else ""
            out = [self._response(ask.id, {"behavior": "deny", "message": why or DENIED})]
        self.asked.pop(ask.id, None)
        return out

    def _asked(self, request_id: str, r: Dict[str, Any]) -> drive.Ask:
        tool = str(r.get("tool_name") or "")
        inp: Dict[str, Any] = r["input"] if isinstance(r.get("input"), dict) else {}
        call = tool_call({"id": r.get("tool_use_id"), "name": tool, "input": inp})
        got = call.ask
        kind = (drive.QUESTION if got["kind"] == "question" else drive.PLAN) if got else drive.PERMISSION
        plan = got.get("plan") if got and kind == drive.PLAN else None
        if kind == drive.PLAN and plan is None and isinstance(inp.get("planFilePath"), str):
            try:
                with open(inp["planFilePath"], encoding="utf-8", errors="replace") as fh:
                    plan = fh.read(PLAN_CHARS)
            except OSError:
                pass
        questions: List[Dict[str, Any]] = list(got.get("questions") or []) if got and kind == drive.QUESTION else []
        said = drive.flat(questions[0]["question"] if questions else r.get("description") or r.get("decision_reason"))
        # recorded: a question or a plan by its record of the session; a permission by its PermissionRequest hook,
        # which the launcher adds to each run and which reports it headless too
        return drive.Ask(str(request_id), kind, tool, r.get("tool_use_id"), said or tool, inp, questions, plan,
                         view=call.view, recorded=True, raw=r)

    def read(self, event: Dict[str, Any]) -> List[Dict[str, Any]]:
        kind = event.get("type") if isinstance(event, dict) else None
        out: List[Dict[str, Any]] = []
        if kind == "user" and event.get("isReplay"):     # taken in: the message of its words, else the oldest
            said = self._text((event.get("message") or {}).get("content"))
            i = next((i for i, (_, t) in enumerate(self.waiting) if t == said), 0 if self.waiting else None)
            if i is not None:
                key, _ = self.waiting.pop(i)
                self.cut.discard(key)
                out.append({drive.TOOK: key})
                if not self.turn:                 # taken in with no turn under way: its turn has begun (its `init`
                    self.turn = True              # may come after the echo)
                    out.append({drive.BEGAN: True})
        elif kind == "system" and event.get("subtype") == "init":
            if not self.turn:
                self.turn = True
                out.append({drive.BEGAN: True})
        elif kind == "result":
            ok = event.get("subtype") == "success" and not event.get("is_error")
            stopped, self.stopping, self.turn = self.stopping, False, False
            if stopped:                       # what it dropped with the turn: written before the stop, never taken in
                gone = [(k, t) for k, t in self.waiting if k in self.cut and json.dumps(t) not in self.still]
                self.waiting = [w for w in self.waiting if w not in gone]
                out += [{drive.DROPPED: k} for k, _ in gone]
                self.cut, self.still = set(), ""
            out += [{drive.SETTLED: i} for i in self.asked]
            self.asked.clear()
            out.append({drive.ENDED: True, "stopped": stopped, "error": None if ok or stopped else
                        str(event.get("result") or event.get("subtype") or "the turn failed")[:2000]})
        elif kind == "control_request":
            r = event["request"] if isinstance(event.get("request"), dict) else {}
            rid = str(event.get("request_id") or "")
            if r.get("subtype") == "can_use_tool" and rid:
                ask = self.asked[rid] = self._asked(rid, r)
                out.append({drive.ASK: ask})
            elif rid:                         # nothing here answers it: refused, so it does not wait on it
                out.append({drive.WRITE: drive.line({"type": "control_response", "response": {
                    "subtype": "error", "request_id": rid, "error": f"{r.get('subtype')} is not answered here"}})})
        elif kind == "control_cancel_request":
            rid = str(event.get("request_id") or "")
            if self.asked.pop(rid, None) is not None:
                out.append({drive.SETTLED: rid})
        elif kind == "control_response":
            got = event["response"] if isinstance(event.get("response"), dict) else {}
            if got.get("request_id") in self.stops:      # its interrupt's answer: what it still has queued
                self.stops.discard(str(got["request_id"]))
                self.still += json.dumps((got.get("response") or {}).get("still_queued") or [])
            if got.get("subtype") == "error":
                out.append({drive.FAILED: str(got.get("error") or "a control request failed")[:2000]})
        return out
