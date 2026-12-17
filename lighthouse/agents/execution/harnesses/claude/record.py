"""Claude's record (DESIGN.md, "Step 20c": its plugin's `record` part): its own files of a session: its record followed,
its hooks' reports, renaming, saving. Moved from its facts.py."""

import glob
import json
import os
import re
import time
from typing import Dict, List, Optional, Tuple

from lighthouse.agents.model import sender as senders
from ..base import (Action, AnswerError, Box, Call, CallKind, Fact, Facts, Follower, Harness, Kind, Part, RenameError,
                   SaveError, Shape, ToolCall, ToolResult, TrustError, ask_arg, one_line, other_view, output_of, picked,
                   seconds, tool_title, typed_in)
from ..base import AT_DENY, menu_of, permission_choice, rule
from ..base import RecordBase
from .files import config_dir  # noqa: F401
from .transcript import ASKS, QUEUED_NOTES, notices, tool_call, words_of  # noqa: F401


def project_key(directory: str) -> str:
    """The name it gives a directory's folder under <config>/projects/: its path, resolved, every character that is not a
    letter or digit a "-"."""
    return re.sub(r"[^A-Za-z0-9]", "-", os.path.realpath(directory))


def memory_file(m: dict) -> str:
    """A memory as it keeps one: its front matter (strings JSON-quoted: YAML reads them), its body."""
    return (f"---\nname: {json.dumps(m['name'])}\ndescription: {json.dumps(m['description'], ensure_ascii=False)}\n"
            f"metadata:\n  type: {m['type']}\n---\n\n{m['body']}\n")


def memory_line(m: dict, file: str) -> str:
    """A memory's line in its MEMORY.md: its title, its file, what it is."""
    return f"- [{m['title']}]({file}) — {m['description']}"


def _text_of(path: str) -> Optional[str]:
    try:
        with open(path, encoding="utf-8") as fh:
            return fh.read()
    except FileNotFoundError:
        return None
    except (OSError, UnicodeDecodeError) as exc:
        raise SaveError(f"cannot read {path}: {exc}") from None


# ---------------------------------------------------------------- the permissions it asks, as its hook reports them

#: Its hook that runs as it is about to draw a permission dialog -- a tool its rules, its mode or auto mode's check
#: won't let it run unasked -- with the tool and its input, but no call id. Its report: session_id, agent_id (a
#: subagent's), tool_name, tool_input, permission_suggestions, mcp_server. An answer of {} decides nothing: the dialog
#: is drawn as ever.
PERMISSION_HOOK = "PermissionRequest"


HOOK_SECONDS = 5                         # how long it waits on the hook's answer before drawing its dialog anyway


INPUT_CHARS = 4000                       # a string in a tool's input, kept for the page: at most this much of it


SAID_KEYS = ("description", "summary", "file_path", "notebook_path", "path", "url", "pattern", "command", "prompt",
             "query")                    # what a call it asks to run says it is for, or acts on: the first given


def permission_hook_settings(url: str) -> dict:
    """Its settings (`--settings`) with the PermissionRequest hook POSTing its report to `url`, over HTTP."""
    return {"hooks": {PERMISSION_HOOK: [{"hooks": [{"type": "http", "url": url, "timeout": HOOK_SECONDS}]}]}}


def permission_said(tool: str, given: dict) -> str:
    """What a call it asks to run is for, in a line: its own description (Bash's), else what it acts on -- a file, a
    URL, a pattern, a command -- else the tool's name."""
    for k in SAID_KEYS:
        if isinstance(given.get(k), str) and given[k].strip():
            return " ".join(given[k].split())[:200]
    return tool


def _clipped(value, depth: int = 0):
    """A tool's input as the page keeps it: each string at most INPUT_CHARS, nesting at most four deep."""
    if isinstance(value, str):
        return value if len(value) <= INPUT_CHARS else value[:INPUT_CHARS] + "…"
    if depth >= 4:
        return None
    if isinstance(value, dict):
        return {str(k): _clipped(v, depth + 1) for k, v in value.items()}
    if isinstance(value, list):
        return [_clipped(v, depth + 1) for v in value[:100]]
    return value


def permission_asked(report: dict, at: float) -> Optional[Fact]:
    """The permission its PermissionRequest hook's `report` asks (None: not that hook's): an `asked` fact of kind
    "permission" (Facts) -- and `view`, the call as its tool's view shows it (ToolCall.view: a command, an edit) --
    keyed anew: the same call asked again, after a "No, <why>", is asked anew. Not its tools that ask the user (ASKS),
    which it calls the hook for as it draws their dialogs: they are asked as what they are."""
    if not isinstance(report, dict) or report.get("hook_event_name") != PERMISSION_HOOK:
        return None
    tool = str(report.get("tool_name") or "")
    if tool in ASKS:                                 # a question, a plan: asked as one already (`derived`), its hook
        return None                                  # called for its dialog too
    given = report.get("tool_input") if isinstance(report.get("tool_input"), dict) else {}
    key = f"permission:{os.urandom(8).hex()}"
    view = tool_call({"id": None, "name": tool, "input": given}).view
    return Fact(Facts.ASKED, key, at, {"call": key, "kind": "permission", "tool": tool, "said": permission_said(tool, given),
                                       "input": _clipped(given), "view": _clipped(view) if isinstance(view, dict) else None,
                                       "agent": report.get("agent_id") or None, "mcp": report.get("mcp_server") or None,
                                       "async": False, "turn": None})


# ---------------------------------------------------------------- its own record of a session

#: Claude Code's record of a session: <its config folder: CLAUDE_CONFIG_DIR, else ~/.claude>/projects/<the session's
#: directory, each character but a letter or a digit made '-'>/<session>.jsonl -- a JSON line per thing as it happens.
#: What is read of it (2.1.310):
#:
#:     {"type": "queue-operation", "operation", "timestamp", "content"}   its queue of what the user writes while it
#:         works: "enqueue" when a message is written; "remove", reason "absorbed_mid_turn", when it goes to the model
#:         with the turn's next call (wrapped: MID_TURN); "dequeue" when the turn ended first and it opens the next
#:         -- naming none: Claude Code takes the first of the highest priority (its notes wait "later"), its queue is
#:         gone with its process (a note queued as it closes is never taken), and it queues some messages with no
#:         `content`, so which one it took is the user line it writes right after (its words; a note's origin is the
#:         note's kind), and the first in is only the guess till then; any other "remove": taken back; "popAll" when Up
#:         takes every message the user wrote back into the prompt, to edit (its `content` their words, joined) --
#:         taken back too, its notes staying queued.
#:         Its own notes (QUEUED_NOTES) are queued too, in the user's name.
#:     {"type": "user", "origin": {"kind": "human"}, "message"}   a message the user sent between turns: not queued,
#:         sent at once as the next turn's first (a note's origin is of another kind; a "!" command's line has none)
#:     {"type": "assistant", "message"}   the model's answer: a call of ASKS waits on the user; with
#:         "isApiErrorMessage", Claude Code's error once it gave up on a model call (its "apiErrorStatus")
#:     {"type": "user", "message": {content: [tool_result]}}   an asking call's result, the moment it is answered or
#:         dismissed -- dismissed (Esc), INTERRUPTED follows it at once
#:     a user line opening with INTERRUPTED   the user stopped the turn (Esc), which makes no model call
#:     any line with a <task-notification>   a background task ended, written the moment it is made (`notices`)
#:     {"type": "ai-title", "aiTitle", "sessionId"}   its own name for the session, which a small model gave it from the
#:         user's first message (2.1.312); written again, unchanged, each time it rewrites the session's metadata
#:     {"type": "system", "subtype": "scheduled_task_fire", "prompt", "taskId", "timestamp"}   a prompt the agent
#:         scheduled for itself (its ScheduleWakeup, CronCreate, a /loop's) fired, as the session was idle: queued and
#:         sent as the user's words are (no note's prefix: QUEUED_NOTES), the user line after it "isMeta", and the model
#:         given the prompt bare -- so this line alone says it is no one's message: recorded as delivered, from a
#:         schedule (`_fired`; 2.1.339). Its `prompt` is the prompt's first 200 characters alone: whole, the message
#:         its queue just sent
#:
#: "isSidechain" lines are a subagent's, not the session's.
INTERRUPTED = "[Request interrupted by user"


BUSY_SECONDS = 1.0         # held longer than this: written while a turn ran (one written between turns goes at once)


SETTLE_SECONDS = 1.0       # an asking call's result with nothing after it this long: answered (Esc writes its note at once)


SENT_KEPT = 20             # the newest messages sent as a turn's first, kept to know the user line that records each


PROMPT_CUT = 200           # a scheduled prompt's characters (UTF-16's) its firing's line holds, at most (FIRED_CUT)


def record_dir(config: Optional[str] = None) -> str:
    """Claude Code's config folder: `config`, else CLAUDE_CONFIG_DIR, else ~/.claude."""
    return os.path.abspath(os.path.expanduser(config or os.environ.get("CLAUDE_CONFIG_DIR") or "~/.claude"))


def record_path(session: str, cwd: Optional[str] = None, config: Optional[str] = None) -> Optional[str]:
    """Claude Code's record of `session`, if it has one now: under its directory's folder, else wherever it is."""
    if not session:
        return None
    root = os.path.join(record_dir(config), "projects")
    if cwd:
        path = os.path.join(root, re.sub(r"[^A-Za-z0-9]", "-", cwd), f"{session}.jsonl")
        if os.path.isfile(path):
            return path
    found = glob.glob(os.path.join(glob.escape(root), "*", glob.escape(session) + ".jsonl"))
    return found[0] if found else None


def _content_text(content) -> Optional[str]:
    if isinstance(content, str):
        return content
    if isinstance(content, list):                  # a message with an image: its words
        return "\n".join(b["text"] for b in content if isinstance(b, dict) and isinstance(b.get("text"), str)) or None
    return None


def _strings(value):
    """Every string in a JSON value, at any depth."""
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for v in value.values():
            yield from _strings(v)
    elif isinstance(value, list):
        for v in value:
            yield from _strings(v)


class Record(Follower):
    """Claude Code's record of a session, followed (record_path's module notes): the user's messages as it queues and
    sends them, what its asking calls came to, its turn interrupted or given up on, its background tasks' ends, and
    its own name for the session. `session`: the session's id (None: any), whose name lines alone are its."""

    def __init__(self, session: Optional[str] = None):
        self.session = session
        self.title: Optional[str] = None          # its name for the session, as last read
        self.queue: List[dict] = []               # [{key, text, at, note}]: not sent yet, in the order queued
        self.dequeued: Optional[float] = None     # when Claude Code last took one off its queue (it says not which)
        self.sent: List[Tuple[str, float]] = []   # (text, when) of the newest sent as a turn's first
        self.asks: Dict[str, str] = {}            # an asking call's id -> its tool, until its result
        self.results: Dict[str, dict] = {}        # an asking call's id -> {key, at, result, seen}: its result, settling

    def wanted(self, line: bytes) -> bool:
        if any(k in line for k in (b'"queue-operation"', b'"human"', b"<task-notification>", b"isApiErrorMessage",
                                   INTERRUPTED.encode(), b"AskUserQuestion", b"ExitPlanMode", b'"ai-title"',
                                   b'"scheduled_task_fire"')):
            return True
        if self.results and b'"assistant"' in line:
            return True
        return any(c.encode() in line for c in self.asks)

    def take(self, line: bytes, at: str) -> List[Fact]:
        try:
            m = json.loads(line)
        except ValueError:
            return []
        if not isinstance(m, dict):
            return []
        key, when = str(at), seconds(m.get("timestamp"))
        out = self._ended(m, when) if b"<task-notification>" in line else []
        if m.get("type") == "queue-operation":
            return out + self._queued(m, key, when)
        if m.get("type") == "ai-title":
            return out + self._titled(m, key)
        if m.get("type") == "system" and m.get("subtype") == "scheduled_task_fire" and not m.get("isSidechain"):
            return out + self._fired(m, key, when)
        if m.get("isSidechain") or m.get("type") not in ("user", "assistant"):
            return out
        message = m.get("message") if isinstance(m.get("message"), dict) else {}
        content = message.get("content")
        blocks = [{"type": "text", "text": content}] if isinstance(content, str) else \
            [b for b in content if isinstance(b, dict)] if isinstance(content, list) else []
        if m["type"] == "assistant":
            out += self._settled("answered")                      # the turn went on past an asking call's result
            for b in blocks:
                if b.get("type") == "tool_use" and b.get("name") in ASKS and b.get("id"):
                    self.asks[b["id"]] = b["name"]
            if m.get("isApiErrorMessage"):
                text = " ".join(str(b.get("text") or "") for b in blocks if b.get("type") == "text").strip()
                status = m.get("apiErrorStatus") if isinstance(m.get("apiErrorStatus"), int) else None
                out.append(Fact(Facts.TURN_STOPPED, key, when, {"how": "error", "error": text or None, "status": status}))
            return out
        for b in blocks:
            if b.get("type") == "tool_result" and b.get("tool_use_id") in self.asks:
                call = b["tool_use_id"]
                del self.asks[call]
                self.results[call] = {"key": f"{key}.{call}", "at": when, "result": output_of(b.get("content")),
                                      "seen": time.time()}
        if any(b.get("type") == "text" and str(b.get("text", "")).startswith(INTERRUPTED) for b in blocks):
            out += self._settled("dismissed")
            out.append(Fact(Facts.TURN_STOPPED, key, when, {"how": "interrupted"}))
        elif isinstance(m.get("origin"), dict) and m["origin"].get("kind") == "human" and not m.get("isMeta"):
            out += self._prompt(_content_text(content), key, when)
        elif isinstance(m.get("origin"), dict) and not m.get("isMeta"):    # a note, as it is sent: the one taken
            self._took(_content_text(content), when)
        return out

    def due(self, now: float) -> List[Fact]:
        """An asking call's result with nothing after it for SETTLE_SECONDS: answered (dismissed, its note comes at once)."""
        return self._settled("answered", lambda r: now - r["seen"] >= SETTLE_SECONDS)

    def _settled(self, how: str, which=lambda r: True) -> List[Fact]:
        out = []
        for call, r in list(self.results.items()):
            if which(r):
                del self.results[call]
                out.append(Fact(Facts.ASK_SETTLED, r["key"], r["at"], {"call": call, "how": how, "result": r["result"]}))
        return out

    def _queued(self, op: dict, key: str, when: Optional[float]) -> List[Fact]:
        kind, text = op.get("operation"), _content_text(op.get("content"))
        if kind == "enqueue" and text is not None:
            q = {"key": key, "text": text, "at": when, "note": text.lstrip().startswith(QUEUED_NOTES)}
            self.queue.append(q)
            return [] if q["note"] else [Fact(Facts.MESSAGE_QUEUED, key, when, {
                "queued": key, "text": text, "words": words_of(text)[1],
                "joins_after": when + BUSY_SECONDS if when is not None else None})]
        if kind == "dequeue":
            self.dequeued = when
        if kind == "dequeue" and self.queue:                    # the first in, as a guess: it opens the next turn
            q = self.queue.pop(0)
            self.sent = (self.sent + [(q["text"], when)])[-SENT_KEPT:]
            held = q["at"] is not None and when is not None and when - q["at"] > BUSY_SECONDS
            return self._sent(q, key, when, "next", held)
        if kind == "popAll":                                    # back in the prompt, to edit: taken back
            back = [q for q in self.queue if not q["note"]]
            self.queue = [q for q in self.queue if q["note"]]
            return [Fact(Facts.MESSAGE_WITHDRAWN, f"{key}.{i}", when, {"queued": q["key"]}) for i, q in enumerate(back)]
        if kind == "remove":
            q = next((q for q in self.queue if q["text"] == text), None)
            if q is None:
                return []
            self.queue.remove(q)
            if op.get("reason") == "absorbed_mid_turn":
                return self._sent(q, key, when, "mid_turn", True)
            return [] if q["note"] else [Fact(Facts.MESSAGE_WITHDRAWN, key, when, {"queued": q["key"]})]
        return []

    @staticmethod
    def _sent(q: dict, key: str, when: Optional[float], how: str, joins: bool) -> List[Fact]:
        if q["note"]:
            return []
        return [Fact(Facts.MESSAGE_SENT, key, when, {"queued": q["key"], "text": q["text"], "words": words_of(q["text"])[1],
                                                      "how": how, "joins": joins, "written": q["at"]})]

    def _prompt(self, text: Optional[str], key: str, when: Optional[float]) -> List[Fact]:
        """A message the user sent between turns -- not one the queue has as dequeued, which Claude Code records again
        as it sends it; one queued that the dequeue just before took, not the first in that was the guess: sent with
        it, by this line (its key, the one this line had before a guess was put right here)."""
        if text is None or when is None:
            return []
        if any(t == text and sent is not None and abs(when - sent) <= BUSY_SECONDS for t, sent in self.sent):
            return []
        q = self._took(text, when)
        if q is not None:
            self.sent = (self.sent + [(text, self.dequeued)])[-SENT_KEPT:]
            held = q["at"] is not None and self.dequeued - q["at"] > BUSY_SECONDS
            return self._sent(q, key, self.dequeued, "next", held)
        return [Fact(Facts.MESSAGE_SENT, key, when, {"queued": None, "text": text, "words": words_of(text)[1],
                                                      "how": "prompt", "joins": False, "written": when})]

    def _took(self, text: Optional[str], when: Optional[float]) -> Optional[dict]:
        """The message still queued that a user line sending `text` right after a dequeue says it took, out of the
        queue -- the guess, the first in, was another: one queued as its process closed, or of a lower priority."""
        if text is None or when is None or self.dequeued is None or abs(when - self.dequeued) > BUSY_SECONDS:
            return None
        q = next((q for q in self.queue if q["text"] == text), None)
        if q is not None:
            self.queue.remove(q)
        return q

    def _titled(self, m: dict, key: str) -> List[Fact]:
        """Its name for the session, when it is not the one it last gave: it writes the same name again and again."""
        title = " ".join(str(m.get("aiTitle") or "").split())
        if not title or title == self.title or (self.session and m.get("sessionId") not in (None, self.session)):
            return []
        self.title = title
        return [Fact(Facts.NAMED, key, None, {"text": title, "by": "claude"})]

    def _fired(self, m: dict, key: str, when: Optional[float]) -> List[Fact]:
        """A prompt the agent scheduled for itself, as it fired: delivered, from a schedule (model/sender.py's
        `scheduled`) -- so a reader of the message it becomes knows it is not the user's, as it knows another agent's
        by its `delivered` record. Its line holds the prompt's first PROMPT_CUT characters alone: the prompt whole is
        the message just sent off its queue -- queued as it fired, before this line -- whose words start with them
        (none such: the line's, as it is)."""
        text, task = m.get("prompt"), m.get("taskId")
        if not isinstance(text, str) or not text.strip():
            return []
        if len(text.encode("utf-16-le")) // 2 >= PROMPT_CUT and when is not None:     # (cut, perhaps)
            cut = " ".join(text.split())
            text = next((t for t, sent in reversed(self.sent) if sent is not None and abs(when - sent) <= BUSY_SECONDS
                         and " ".join(t.split()).startswith(cut)), text)
        sender = senders.scheduled(task if isinstance(task, str) else None, text)
        return [Fact(Facts.DELIVERED, key, when, {"text": text, "sender": sender})]

    @staticmethod
    def _ended(m: dict, when: Optional[float]) -> List[Fact]:
        """The background tasks a line's notifications say ended (`notices`) -- whether or not a call has carried them;
        not a line of what it sent the model (`api-request`, its blobs), which holds a notification again. Each keyed by
        its task and its notice's words (`notices`' crc), not by the line: Claude Code writes one notice three times
        (queued, taken off its queue, delivered as a queued_command attachment), and the call that carries it is
        recorded too (transcript.py's `derived`, the same key) -- one end, not four."""
        if when is None or str(m.get("type") or "").startswith("api-request"):   # when, unknown: perhaps before an
            return []                                                          # agent was resumed
        out, seen = [], set()
        for text in _strings(m):
            for n in notices(text, keyed=True):
                if n["ended"] and n["id"] and n["id"] not in seen:
                    seen.add(n["id"])
                    out.append(Fact(Facts.TASK_ENDED, f"{n['id']}.{n['crc']}", when,
                                    {"task": n["id"], "kind": None, "status": n["status"]}, shared=True))
        return out


class ClaudeRecord(RecordBase):
    """Claude's record part (its harness class's members of it)."""

    def record_path(self, session: str, cwd: Optional[str] = None, config: Optional[str] = None) -> Optional[str]:
        return record_path(session, cwd, config)

    def follower(self, path: str) -> Follower:
        return Record(os.path.splitext(os.path.basename(path))[0])

    def rename(self, session: str, name: str, record: Optional[str] = None, env=None, cwd: Optional[str] = None) -> str:
        """A `custom-title` line added to the session's record (its JSONL file), as its own `/rename` adds one: the last
        in a record's tail is the name its /resume list and `--resume` show, "" none. A session running elsewhere takes
        it up on exiting -- unless it holds a name of its own already: its metadata, written again as the record grows,
        writes back the name it holds (`rename_command` reaches it)."""
        record = record or self.record_path(session, cwd)
        if not record or not os.path.isfile(record):
            raise RenameError("Claude Code's record of the session was not found")
        line = json.dumps({"type": "custom-title", "customTitle": " ".join((name or "").split()), "sessionId": session},
                          ensure_ascii=False, separators=(",", ":"))      # as it writes it: it looks for '"type":"custom-title"'
        try:
            torn = False                                 # its last line still open: ours goes on a line of its own
            with open(record, "rb") as fh:
                if fh.seek(0, os.SEEK_END) > 0:
                    fh.seek(-1, os.SEEK_END)
                    torn = fh.read(1) != b"\n"
            with open(record, "a", encoding="utf-8") as fh:
                fh.write(("\n" if torn else "") + line + "\n")
        except OSError as exc:
            raise RenameError(f"Claude Code's record of the session could not be written: {exc}") from None
        return "named in its record"

    def save_files(self, kind: str, directory: Optional[str], made: dict) -> dict:
        """Where it reads each: an AGENTS.md added to the directory's (its default, where no CLAUDE.md is there: else a
        note says so); a skill's SKILL.md in <dir>/.claude/skills/<name>/, or <config>/skills/<name>/ for every
        directory; each memory a file in <config>/projects/<the directory's key>/memory/ -- never over one there -- and
        its line in that folder's MEMORY.md."""
        base, files, note = config_dir(), [], ""
        if kind in self.saves and directory is None and self.saves[kind].get("user") is not True:
            raise SaveError(self.saves[kind]["user"])
        if kind == "agents":
            path = os.path.join(directory, "AGENTS.md")
            had, text = _text_of(path), str(made.get("output") or "").strip() + "\n"
            gap = "" if not had or had.endswith("\n\n") else "\n" if had.endswith("\n") else "\n\n"   # a blank line first
            files.append({"path": path, "action": "append" if had else "create", "text": gap + text})
            where = f"every Codex and Claude Code session in {directory}"
            if any(os.path.exists(os.path.join(directory, n)) for n in ("CLAUDE.md", os.path.join(".claude", "CLAUDE.md"))):
                note = ("This directory has a CLAUDE.md: Claude Code reads that instead of AGENTS.md (its default), so only "
                        "Codex would read this -- unless CLAUDE.md imports it (a line @AGENTS.md).")
        elif kind == "skill":
            name = made["name"]
            path = os.path.join(directory, ".claude", "skills", name, "SKILL.md") if directory is not None \
                else os.path.join(base, "skills", name, "SKILL.md")
            files.append({"path": path, "action": "replace" if os.path.exists(path) else "create",
                          "text": str(made.get("output") or "").strip() + "\n"})
            where = f"/{name} in Claude Code sessions in " + (directory if directory is not None else "any directory")
        elif kind == "memory":
            folder = os.path.join(base, "projects", project_key(directory), "memory")
            index = os.path.join(folder, "MEMORY.md")
            lines = []
            for m in made.get("memories") or []:
                name, n = m["name"], 2
                while os.path.exists(os.path.join(folder, name + ".md")):      # never one already there
                    name, n = f"{m['name']}-{n}", n + 1
                files.append({"path": os.path.join(folder, name + ".md"), "action": "create", "text": memory_file({**m, "name": name})})
                lines.append(memory_line(m, name + ".md"))
            if not lines:
                raise SaveError("the model found nothing worth remembering: there is nothing to save")
            had = _text_of(index)
            files.append({"path": index, "action": "append" if had else "create",
                          "text": ("\n" if had and not had.endswith("\n") else "") + "\n".join(lines) + "\n"})
            where = f"your Claude Code sessions in {directory} (memory folder {folder})"
        else:
            return super().save_files(kind, directory, made)
        return {"files": files, "where": where, "note": note, "home": base}

    def hooked(self, report: dict, at: float) -> List[Fact]:
        """A PermissionRequest hook's report, the permission it asks (permission_asked)."""
        got = permission_asked(report, at)
        return [got] if got is not None else []
