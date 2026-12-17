"""What the executor records, and the edit guard it asks (DESIGN.md, "Step 23", 4).

- **`file_touched`**, in the calling agent's channel: what each call read and changed, exactly as it did it -- no
  reading of the disk after the fact. Every `file_touched` record has this shape, whoever made it, so its readers --
  Chat's Files view, the Files app's "changed lately", `lighthouse actors who` -- read these as any, and a call recorded by
  another as well is one call (its `call` id):

      {"type": "file_touched", "id": "file_touched:<call>:<how>:<path>",
       "payload": {"call", "path", "how", "checked": true, "named": true, "detail"},
       "properties": {"call_id": <call>}}

  `how`: read (detail {"lines": [[first line, [text, ...]]]}, or {"unsplit": true} for bytes), hit ({"hits": [[n,
  text], ...]}, or {"listed": true}: a search that lists it by name), created ({"lines": [...]}), modified ({"hunks":
  [{"at", "old", "new", "above", "below"}]}), deleted ({}); any of them {"cut": n}, lines not sent. `call`: the id of
  the agent's own tool call the executor's serves (the tool's `call` argument, which the translations give), else one
  of its own. A command (`run`) records none: what a command touched is not told from its words here.
- **`executor.ran`**: a command, its code, how long it ran -- in the channel of the agent that ran it (none: the
  instance's alone). A command left running (in the background, or past its wait) told that agent too as it ends: a
  `context_stream` note in its conversation, from "Executor" (`told`), as a harness tells its model of its own
  background command's end. Where the agent's turn is over, the platform makes the note the message that starts its
  next turn (protocol 1.6: an executor's note to an idle agent wakes it); so the note opens with who it is from
  (FROM), which Chat reads by the app's [asked] and shows as the executor's, not as the user's words.

The edit guard (`guard`): before a write the executor asks the platform whether the file may be edited by its caller
(a live document, an edit guard) -- `edits.check {path, caller}` (protocol 1.6), answered by the rule the harness's own
edit tools are held to. A platform that cannot say (one older than 1.6) lets the write be."""
import difflib
import secrets
import sys
import threading
from typing import Iterable, List, Optional, Tuple

from lighthouse_app import LighthouseError, Refused

MAX_LINES = 4000           # the most lines of one file sent for one call (touches.py's)
LINE_CHARS = 400           # the most of one line sent
MAX_HUNKS = 50             # the most changed places sent for one file
CONTEXT = 2                # the lines around a change sent with it
MAX_BYTES = 2 << 20        # the most of a file whose lines are told: a larger one is told changed alone
#: What a note of a command's end opens with: who it is from, and what about (app.toml's [asked] reads it so).
FROM = "(From the executor: background command) "

_said = threading.Event()


def call_id(args: dict) -> str:
    """The agent's own tool call this one serves (its `call`), else one made for it."""
    given = args.get("call")
    return given if isinstance(given, str) and given else f"executor-{secrets.token_hex(8)}"


def touched(call: str, path: Optional[str], how: Optional[str], detail: Optional[dict] = None) -> dict:
    """A `file_touched` record (the module doc's shape)."""
    return {"type": "file_touched", "id": f"file_touched:{call}:{how or '-'}:{path or '-'}",
            "payload": {"call": call, "path": path, "how": how, "checked": True, "named": True,
                        "detail": detail or {}},
            "properties": {"call_id": call}}


def clip(lines: List[str]) -> Tuple[List[str], int]:
    return [t[:LINE_CHARS] for t in lines[:MAX_LINES]], max(0, len(lines) - MAX_LINES)


def lines_of(data: Optional[bytes]) -> Optional[List[str]]:
    """A file's lines; None: not text, or too large to tell."""
    if data is None or len(data) > MAX_BYTES or b"\x00" in data[:8192]:
        return None
    try:
        return data.decode("utf-8").split("\n")
    except UnicodeDecodeError:
        return None


def read_detail(text: Optional[str], first: int) -> dict:
    """What a read showed: its lines from line `first`; bytes (None), unsplit."""
    if text is None:
        return {"unsplit": True}
    lines, cut = clip(text.split("\n"))
    return {"lines": [[first, lines]], **({"cut": cut} if cut else {})}


def created_detail(data: bytes) -> dict:
    lines = lines_of(data)
    if lines is None:
        return {}
    shown, cut = clip(lines)
    return {"lines": shown, **({"cut": cut} if cut else {})}


def hunks(old: List[str], new: List[str]) -> List[dict]:
    """Where `new` differs from `old`: each {"at" (its first line in `new`), "old", "new", "above", "below"} --
    touches.py's `hunks`, the same."""
    out: List[dict] = []
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, old, new, autojunk=False).get_opcodes():
        if tag == "equal":
            continue
        if len(out) >= MAX_HUNKS:
            out.append({"at": None, "old": [], "new": [], "above": [], "below": [], "more": True})
            break
        out.append({"at": j1 + 1, "old": clip(old[i1:i2])[0], "new": clip(new[j1:j2])[0],
                    "above": [[n + 1, new[n][:LINE_CHARS]] for n in range(max(0, j1 - CONTEXT), j1)],
                    "below": [[n + 1, new[n][:LINE_CHARS]] for n in range(j2, min(len(new), j2 + CONTEXT))]})
    return out


def changed_detail(old: Optional[bytes], new: bytes) -> dict:
    was, now = lines_of(old), lines_of(new)
    return {"hunks": hunks(was, now)} if was is not None and now is not None else {}


def insert(here, caller, events: Iterable[dict]) -> None:
    """`file_touched` records into the calling agent's channel (none: a call from no agent, nothing recorded). A
    platform that refuses them -- one older than protocol 1.6, which lets an executor insert them -- is said so once in
    the log; the call itself stands."""
    events = list(events)
    if not events or not getattr(caller, "channel", None):
        return
    try:
        here.events.insert(events, caller.channel)
    except LighthouseError as exc:
        if not _said.is_set():
            _said.set()
            print(f"executor: file_touched not recorded: {exc}", file=sys.stderr, flush=True)


def ran(here, command: dict, code: Optional[int], seconds: Optional[float]) -> None:
    """An `executor.ran` record: the command (its labels, as it was started), its code, how long it ran."""
    payload = {"id": command.get("id"), "command": command.get("command"), "cwd": command.get("cwd"),
               "code": code, "seconds": None if seconds is None else round(seconds, 3),
               "background": bool(command.get("background"))}
    props = {"call": command["call"]} if command.get("call") else {}
    try:
        here.events.insert([{"type": "executor.ran", "payload": payload, "properties": props}],
                           command.get("channel") or None)
    except LighthouseError as exc:
        print(f"executor: executor.ran not recorded: {exc}", file=sys.stderr, flush=True)
    if command.get("left") and command.get("channel"):
        try:
            here.events.insert([{"type": "context_stream", "payload": {"stream": "Executor", "author": "executor",
                                                                        "text": told(command, code, seconds),
                                                                        "said": said(command, code, seconds)}}],
                               command["channel"])
        except LighthouseError as exc:
            print(f"executor: a command's end not told: {exc}", file=sys.stderr, flush=True)


def told(command: dict, code: Optional[int], seconds: Optional[float]) -> str:
    """What the agent is told of a command it left running, as it ends: who tells it (FROM), which command (as the
    agent gave it: `run`'s `shown`; its first line), how it ended, after how long."""
    lines = str(command.get("command") or "").strip().split("\n")
    shown = lines[0][:300] + (" ..." if len(lines) > 1 or len(lines[0]) > 300 else "")
    how = "completed" if code == 0 else "failed" if code is not None else "ended"
    took = f", after {seconds:.0f} s" if isinstance(seconds, (int, float)) else ""
    return (f'{FROM}Background command "{shown}" {how} (exit code {code}{took}; executor command '
            f'{command.get("id")}): read its output to see what it printed.')


def said(command: dict, code: Optional[int], seconds: Optional[float]) -> dict:
    """(1.10) What the note `told` says is, as data: the executor's message `command_ended` (app.toml's [[messages]]),
    its fields the command (its first line, as `told` shows it), how it ended, its code, how long it ran, and its id --
    which Chat fills the message's line with, as plain text."""
    lines = str(command.get("command") or "").strip().split("\n")
    shown = lines[0][:300] + (" ..." if len(lines) > 1 or len(lines[0]) > 300 else "")
    how = "Finished" if code == 0 else "Failed" if code is not None else "Ended"
    took = _took(seconds)
    result = (f"exit {code}" if code is not None else "stopped") + (f" after {took}" if took else "")
    return {"kind": "command_ended", "fields": {"command": shown, "how": how, "code": code, "result": result,
                                                "seconds": None if seconds is None else round(seconds, 3),
                                                "id": command.get("id")}}


def _took(seconds: Optional[float]) -> str:
    """How long a command ran, as a person reads it: "12 s", "16 min", "2 h 5 min"; "" for not known."""
    if not isinstance(seconds, (int, float)):
        return ""
    s = round(seconds)
    if s < 60:
        return f"{s} s"
    m = round(s / 60)
    return f"{m} min" if m < 60 else f"{m // 60} h" + (f" {m % 60} min" if m % 60 else "")


def guard(here, path: str, caller) -> Optional[str]:
    """Why `caller` may not edit `path`, or None: the platform's answer to `edits.check {path, caller}` (its live
    documents' and edit guards' part). A call from no agent, or a platform that cannot say: None, the edit allowed."""
    if here is None or caller is None or not getattr(caller, "channel", None):
        return None
    try:
        said = here.edits.check(path, caller.to_dict() if hasattr(caller, "to_dict") else dict(caller))
    except LighthouseError:
        return None
    return said if isinstance(said, str) and said else None


def guarded(here, path: str, caller) -> None:
    """Refused, saying why, where the edit guard refuses an edit of `path`."""
    why = guard(here, path, caller)
    if why:
        raise Refused(why)
