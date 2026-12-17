"""Codex run headless through its app server (driver.py's Driver; DESIGN.md, "Headless drivers"): `codex app-server`
(the launcher's `headless_args`), JSON-RPC one object a line with no "jsonrpc" member, driven as its IDE extension
drives it.

    AppServerDriver     one process's protocol: its thread, messages as turns or steers, interrupts, what it asks
    THREAD_PERMISSIONS  the session's permission mode, as its app server takes it for a thread
    APPROVALS, QUESTIONS, ELICITATION   the requests it makes of its client

What it says (codex 0.169.1 and 0.174.0, checked against the running ones: tests/test_headless_drivers.py's lines
are 0.169.1's own):

    - Opening: `initialize` (experimental API on, for request_user_input), `initialized`, then `thread/start` (cwd,
      model, THREAD_PERMISSIONS) or `thread/resume` (the session's thread). The answer names the thread: a new one has
      its id at once, before any model call.
    - A message is a `turn/start` between turns, or a `turn/steer` into the turn under way (`expectedTurnId`). It is
      taken in once that request is answered, and held while the thread's or the turn's id is not known yet.
    - `turn/started` and `turn/completed` (status completed, interrupted or failed) begin and end a turn;
      `turn/interrupt` stops one.
    - Its requests are Asks: a command's, a file change's or more permissions' approval (APPROVALS), and
      request_user_input's questions (QUESTIONS). Our response answers them: {decision: accept | decline};
      {permissions}; {answers: {question id: {answers: [the labels, or the reader's words]}}}. `serverRequest/resolved`
      settles one it no longer waits on.
    - An MCP server's elicitation is declined, and any other request refused, so it never waits on one.
    - A plan it proposes (Plan mode) is no request: it is taken, or sent back, by a message (the terminal part's
      `answer_message`).
"""

from typing import Any, Dict, List, Optional, Tuple

from .. import driver as drive
from ..base import other_view
from .transcript import ASK, questions_of, view_of

NO_METHOD = -32601                    # JSON-RPC's code for a request its receiver does not answer
#: The client's name it is told (`initialize`): its User-Agent's first word on each model call (`codex_lighthouse/<v>`), as
#: its terminal's is `codex-tui/<v>` -- transcript.py's VERSION reads its version from it.
CLIENT = "codex_lighthouse"

#: The session's permission mode as its app server takes it for a thread (thread/start, thread/resume): its terminal's
#: --approve-for-me routes approval requests through its automatic review, in the workspace-write sandbox.
THREAD_PERMISSIONS: Dict[str, Dict[str, str]] = {
    "auto": {"approvalPolicy": "on-request", "approvalsReviewer": "auto_review", "sandbox": "workspace-write"},
    "bypassPermissions": {"approvalPolicy": "never", "sandbox": "danger-full-access"}}
#: The approvals its app server asks the client for before it goes on (server requests): the tool each is about.
APPROVALS = {"item/commandExecution/requestApproval": "shell", "item/fileChange/requestApproval": "apply_patch",
             "item/permissions/requestApproval": "permissions"}
QUESTIONS = "item/tool/requestUserInput"
ELICITATION = "mcpServer/elicitation/request"


class AppServerDriver(drive.Driver):
    """codex's app server (module doc)."""
    steers = interrupts = True

    def __init__(self, harness: Any, session: str, resume: bool, model: Optional[str],
                 permission_mode: Optional[str], cwd: Optional[str]):
        super().__init__(harness)
        self.session, self.resume, self.model, self.cwd = session, resume, model, cwd
        self.permissions = THREAD_PERMISSIONS.get(permission_mode or "", {})
        self.thread: Optional[str] = None     # its id, once thread/start or thread/resume has answered
        self.turn: Optional[str] = None       # the turn under way, by its id
        self.starting = False                 # a turn/start sent, not answered yet
        self.held: List[Tuple[str, Any]] = []       # (text, key): messages not given yet, in order
        self.blocked = False                  # a steer refused (the turn ending): the rest wait for its end
        self.asked: Dict[str, drive.Ask] = {}       # what it waits on, by its request's id (as a string)
        self.sent: Dict[int, Tuple[Optional[str], Any, Optional[str]]] = {}   # ours not answered: id -> (method,
        #                                                                       key, text)
        self.stop_wanted = False              # interrupted before the turn's id was known
        self.stopping = False                 # interrupted, the turn not ended yet
        self.count = 0

    def _request(self, method: str, params: Dict[str, Any], key: Any = None, text: Optional[str] = None) -> str:
        self.count += 1
        self.sent[self.count] = (method, key, text)
        return drive.line({"id": self.count, "method": method, "params": params})

    def _thread(self, resume: bool) -> str:
        given = {**({"cwd": self.cwd} if self.cwd else {}), **({"model": self.model} if self.model else {}),
                 **self.permissions}
        return self._request("thread/resume", {"threadId": self.session, **given}) if resume else \
            self._request("thread/start", given)

    def opening(self) -> List[str]:
        out = [self._request("initialize", {"clientInfo": {"name": CLIENT, "title": None, "version": "0"},
                                            "capabilities": {"experimentalApi": True}}),
               drive.line({"method": "initialized"})]
        if self.skill_root:
            out.append(self._request("skills/extraRoots/set", {"extraRoots": [self.skill_root]}))
        else:
            out.append(self._thread(self.resume))
        return out

    def taken_back(self, session: str, busy: bool) -> None:
        """Its thread the session's (a turn under way unknown by its id: a message waits for its end)."""
        self.thread = session
        self.blocked = busy

    @staticmethod
    def _input(text: str) -> List[Dict[str, Any]]:
        return [{"type": "text", "text": text}]

    def message(self, text: str, key: Any) -> List[str]:
        self.held.append((text, key))
        return self._flush()

    def _flush(self) -> List[str]:
        """The messages held, given in order once they can be: none until the thread is known; a turn/start where no
        turn runs, the rest held until it has its id; then each a turn/steer into it -- none after a refused steer,
        until the turn has ended."""
        out: List[str] = []
        while self.held and self.thread is not None and not self.starting and not self.blocked:
            text, key = self.held.pop(0)
            if self.turn is not None:
                out.append(self._request("turn/steer", {"threadId": self.thread, "expectedTurnId": self.turn,
                                                        "input": self._input(text)}, key, text))
            else:
                self.starting = True
                out.append(self._request("turn/start", {"threadId": self.thread, "input": self._input(text)},
                                         key, text))
        return out

    def interrupt(self, *, defer: bool = True) -> List[str]:
        if self.turn is not None:
            self.stopping = True
            return [self._request("turn/interrupt", {"threadId": self.thread, "turnId": self.turn})]
        if defer and (self.starting or self.held):  # its turn has no id yet: stopped once it has
            self.stopping = self.stop_wanted = True
        return []

    def answer(self, ask: drive.Ask, choice: Dict[str, Any]) -> List[str]:
        params: Dict[str, Any] = ask.raw["params"] if isinstance(ask.raw.get("params"), dict) else {}
        if ask.kind == drive.QUESTION:
            ids = [q.get("id") for q in ask.questions]
            got = {i: {"answers": [p["text"].strip()] if p["text"] is not None else p["labels"]}
                   for i, p in zip(ids, drive.said_answers(ask, choice))}
            result: Dict[str, Any] = {"answers": got}
        elif ask.tool == "permissions":
            result = {"permissions": params.get("permissions") or {}, "scope": "turn"} if drive.allowed(choice) else \
                {"permissions": {}}
        else:
            result = {"decision": "accept" if drive.allowed(choice) else "decline"}
        self.asked.pop(ask.id, None)
        return [drive.line({"id": ask.raw.get("id"), "result": result})]

    def _answered(self, rid: Any, got: Dict[str, Any]) -> List[Dict[str, Any]]:
        method, key, text = self.sent.pop(rid, (None, None, None)) if isinstance(rid, int) else (None, None, None)
        error = got.get("error")
        said = str(error.get("message") if isinstance(error, dict) else error or "")[:2000]
        out: List[Dict[str, Any]] = []
        result: Dict[str, Any] = got["result"] if isinstance(got.get("result"), dict) else {}
        if method == "skills/extraRoots/set":
            # Older Codex versions can still open the thread and use apps_help.
            return [{drive.WRITE: self._thread(self.resume)}]
        if method in ("thread/start", "thread/resume"):
            thread = (result.get("thread") or {}).get("id") if not error else None
            if error and method == "thread/resume":          # none to resume (closed before its first turn): a new one
                return [{drive.WRITE: self._thread(False)}]
            if not thread:
                return [{drive.FAILED: said or f"{method} named no thread"}]
            self.thread = str(thread)
            if self.thread != self.session:
                out.append({drive.SESSION: self.thread})
            out += [{drive.WRITE: w} for w in self._flush()]
        elif method == "turn/start":
            self.starting = False
            if error:
                out += [{drive.TOOK: key},
                        {drive.ENDED: True, "stopped": False, "error": said or "the turn did not start"}]
            else:
                turn = (result.get("turn") or {}).get("id")
                out.append({drive.TOOK: key})
                if self.turn is None and turn:
                    self.turn = str(turn)
                    out.append({drive.BEGAN: True})
                if self.stop_wanted:
                    self.stop_wanted = False
                    out += [{drive.WRITE: w} for w in self.interrupt()]
            out += [{drive.WRITE: w} for w in self._flush()]
        elif method == "turn/steer":
            if error:                                   # the turn ending: a turn of its own, after it
                self.held.insert(0, (text or "", key))
                self.blocked = self.turn is not None
                out += [{drive.WRITE: w} for w in self._flush()]
            else:
                out.append({drive.TOOK: key})
        elif error and method not in ("initialize",):
            out.append({drive.FAILED: f"{method}: {said}"})
        return out

    def _ask(self, event: Dict[str, Any]) -> List[Dict[str, Any]]:
        method, rid = event.get("method"), event.get("id")
        params: Dict[str, Any] = event["params"] if isinstance(event.get("params"), dict) else {}
        if method in APPROVALS:
            tool = APPROVALS[str(method)]
            inp = {k: params[k] for k in ("command", "cwd", "reason", "grantRoot", "permissions")
                   if params.get(k) is not None}
            said = drive.flat(params.get("reason") or params.get("command")) or tool
            view = view_of("shell", {"command": params["command"]}) if params.get("command") else other_view(tool)
            ask = drive.Ask(str(rid), drive.PERMISSION, tool, params.get("itemId"), said, inp, view=view,
                            raw=event)     # recorded by no one: neither its rollout nor a hook says it asked
        elif method == QUESTIONS:
            questions = questions_of(params.get("questions"))
            said = drive.flat(questions[0]["question"]) if questions else ""
            ask = drive.Ask(str(rid), drive.QUESTION, ASK, params.get("itemId"), said,
                            {"questions": params.get("questions")}, questions, recorded=True,
                            raw=event)     # its rollout records the call that asks
        elif method == ELICITATION:
            return [{drive.WRITE: drive.line({"id": rid, "result": {"action": "decline"}})}]
        else:
            refused = {"code": NO_METHOD, "message": f"{method} is not answered here"}
            return [{drive.WRITE: drive.line({"id": rid, "error": refused})}]
        self.asked[ask.id] = ask
        return [{drive.ASK: ask}]

    def read(self, event: Dict[str, Any]) -> List[Dict[str, Any]]:
        if not isinstance(event, dict):
            return []
        method = event.get("method")
        if method is None and "id" in event:
            return self._answered(event["id"], event)
        if method is not None and "id" in event:
            return self._ask(event)
        params: Dict[str, Any] = event["params"] if isinstance(event.get("params"), dict) else {}
        turn: Dict[str, Any] = params["turn"] if isinstance(params.get("turn"), dict) else {}
        out: List[Dict[str, Any]] = []
        if method == "turn/started" and turn.get("id"):
            if self.turn is None:
                self.turn = str(turn["id"])
                out.append({drive.BEGAN: True})
        elif method == "turn/completed":
            status = turn.get("status")
            error: Dict[str, Any] = turn["error"] if isinstance(turn.get("error"), dict) else {}
            stopped = status == "interrupted" or self.stopping
            self.turn, self.stopping, self.stop_wanted, self.blocked = None, False, False, False
            out += [{drive.SETTLED: i} for i in self.asked]
            self.asked.clear()
            out.append({drive.ENDED: True, "stopped": stopped, "error": None if status != "failed" else
                        str(error.get("message") or "the turn failed")[:2000]})
            out += [{drive.WRITE: w} for w in self._flush()]
        elif method == "serverRequest/resolved":
            rid = str(params.get("requestId") or params.get("id") or "")
            if self.asked.pop(rid, None) is not None:
                out.append({drive.SETTLED: rid})
        elif method == "error" and not params.get("willRetry"):
            error = params["error"] if isinstance(params.get("error"), dict) else {}
            out.append({drive.FAILED: str(error.get("message") or "codex failed")[:2000]})
        return out
