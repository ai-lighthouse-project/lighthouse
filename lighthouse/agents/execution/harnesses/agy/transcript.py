"""Agy's transcript (DESIGN.md, "Step 20c": its plugin's `transcript` part): its model-call format: its calls, its
conversation read into parts, titles, recaps, facts. Moved from its facts.py."""

import json
import re
import zlib
from typing import Dict, List, Optional, Tuple
from ..base import (Action, AnswerError, Box, Call, CallKind, Fact, Facts, Follower, Harness, Kind, Part, RenameError,
                   Shape, ToolCall, ToolResult, ask_arg, menu_of, other_view, output_of, picked, rule, typed_in)
from ..base import TranscriptBase
from .files import TOOLS  # noqa: F401


MODEL_CALL = re.compile(r"/models/([^/:]+):(?:stream)?[gG]enerateContent$")


CONVERSATION = re.compile(r"^Conversation ID:\s*([0-9a-fA-F-]{36})\s*$", re.M)


CWD = re.compile(r"^Command Working Directory:\s*(.+?)\s*$", re.M)


TITLE_PROMPT = "You are a conversation title generator."


#: A subagent's system instruction: who called it.
SUBAGENT = re.compile(r'<subagent_reminder>\s*You are running as a subagent, invoked by a caller agent '
                      r'\(name: "[^"]*", id: "([0-9a-fA-F-]{36})"\)')


#: What a compaction call asks, last: "...have not yet completed\nit. Write a continuation summary ..."
COMPACTION_PROMPT = "You have been working on the task described above but have not yet completed"


#: The summary a compacted history opens with.
CONTEXT_SUMMARY = "<CONTEXT_SUMMARY>"


#: The user's words, as agy wraps them: a <USER_REQUEST>, then its own notes (<ADDITIONAL_METADATA>, the time;
#: <USER_SETTINGS_CHANGE>, a model switched) in the same text.
USER_REQUEST = re.compile(r"<USER_REQUEST>\n?([\s\S]*?)\n?</USER_REQUEST>")


#: A command the user typed, as agy sends it on ("/compact").
TYPED_COMMAND = re.compile(r"^/[A-Za-z][\w:-]*(?:\s|$)")


#: Its own messages in the user's role: "The following is a <SYSTEM_MESSAGE> not actually sent by the user. ..."
SYSTEM_MESSAGE = "<SYSTEM_MESSAGE>"


#: A message among them, from another agent or a task: its sender and what it says.
MESSAGE = re.compile(r"\[Message\] timestamp=(\S*) sender=(\S+) priority=\S+ content=([\s\S]*?)\s*</SYSTEM_MESSAGE>")


TASK_SENDER = re.compile(r"^[0-9a-fA-F-]{36}/task-\d+$")


TASK_FINISHED = re.compile(r'^Task id "([^"]+)" finished with result:\s*([\s\S]*)')


EXITED = re.compile(r"Command exited with code (-?\d+)")


#: A command gone on in the background, as run_command's result says.
BACKGROUND = re.compile(r"Tool is running as a background task with task id: (\S+)"
                        r"(?:\s*\nTask Description: ([^\n]*))?(?:\s*\nTask logs are available at: file://(\S+))?")


#: A subagent started, as invoke_subagent's result says.
SUBAGENT_MADE = re.compile(r'Created the following subagent:\s*\{[^}]*?"conversationId":\s*"([0-9a-fA-F-]{36})"'
                           r'(?:[^}]*?"logAbsoluteUri":\s*"file://([^"]+)")?')


ASK = "ask_question"


def is_model_call(method: str, path: str, body) -> bool:
    """A POST to a model's generateContent (streamed or not) with `contents`."""
    return (method or "").upper() == "POST" and bool(MODEL_CALL.search((path or "").split("?", 1)[0])) \
        and isinstance(body, dict) and isinstance(body.get("contents"), list)


def system_text(body) -> str:
    """The text of a call's system instruction ("" when it has none)."""
    si = body.get("systemInstruction") if isinstance(body, dict) else None
    parts = si.get("parts") if isinstance(si, dict) else None
    return "".join(p.get("text") or "" for p in parts if isinstance(p, dict)) if isinstance(parts, list) else ""


def part_of(item) -> dict:
    """An item's one part ({} when it is not an item)."""
    parts = item.get("parts") if isinstance(item, dict) else None
    return parts[0] if isinstance(parts, list) and parts and isinstance(parts[0], dict) else {}


def text_of(item) -> Optional[str]:
    """What the model reads of an item: a text's words, a function call as name(arguments), a function response's
    output (or error); None for anything else (inline data, a bare signature)."""
    p = part_of(item)
    if isinstance(p.get("text"), str):
        return p["text"]
    if isinstance(p.get("functionCall"), dict):
        c = p["functionCall"]
        return f"{c.get('name')}({json.dumps(c.get('args') or {}, ensure_ascii=False)})"
    if isinstance(p.get("functionResponse"), dict):
        r = p["functionResponse"].get("response")
        return output_of(r.get("error", r.get("output", r)) if isinstance(r, dict) else r)
    return None


def compaction_at(contents: list) -> bool:
    """Whether the contents end with agy's request for a summary of them: a compaction call's."""
    last = contents[-1] if contents else None
    return isinstance(last, dict) and last.get("role") == "user" \
        and str(part_of(last).get("text") or "").startswith(COMPACTION_PROMPT)


def message_of(text: str) -> Optional[Tuple[str, str]]:
    """(its sender, what it says) of one of agy's system messages that is a message, from an agent or a task."""
    m = MESSAGE.search(text or "")
    return (m.group(2), m.group(3)) if m else None


def report_of(text: str) -> Optional[dict]:
    """What one of agy's messages from another agent (a subagent's, to its caller) says, as Chat shows it: {kind:
    AGENT_REPORT, from (its conversation), text}; None for any other text -- a task's notice among them."""
    if SYSTEM_MESSAGE not in (text or "")[:200]:
        return None
    said = message_of(text)
    if said is None or TASK_SENDER.match(said[0]):
        return None
    return {"kind": Kind.AGENT_REPORT, "from": said[0], "text": said[1].strip()}


def words_of(text: str) -> tuple:
    """(the Kind, the user's words as typed) of a text in the user's role."""
    t = text or ""
    if t.lstrip().startswith(CONTEXT_SUMMARY):
        return Kind.COMPACTION_SUMMARY, t
    if t.startswith(COMPACTION_PROMPT):
        return Kind.OTHER, t                                  # a compaction call's own request
    if SYSTEM_MESSAGE in t[:200]:
        said = message_of(t)
        if said is None:
            return Kind.ENVIRONMENT, t
        return (Kind.TASK_NOTICE if TASK_SENDER.match(said[0]) else Kind.AGENT_REPORT), t
    m = USER_REQUEST.search(t)
    if m is None:
        return Kind.USER, t
    words = m.group(1)
    return (Kind.USER_COMMAND if TYPED_COMMAND.match(words.strip()) else Kind.USER), words


def notice_of(text: str) -> Dict[str, object]:
    """What one of agy's messages from a task or an agent says (Part.detail): a task's end (`notices`), an agent's
    words (`from`, `text`)."""
    said = message_of(text)
    if said is None:
        return {}
    sender, content = said
    if not TASK_SENDER.match(sender):
        return {"from": sender, "text": content}
    done = TASK_FINISHED.match(content)
    if done is None:
        return {"notices": [{"id": sender, "status": None, "event": " ".join(content.split())[:200] or None,
                             "ended": False, "waiting": False}]}
    code = EXITED.search(done.group(2))
    status = "completed" if code is None or code.group(1) == "0" else "failed"
    return {"notices": [{"id": done.group(1), "status": status, "event": None, "ended": True, "waiting": False}]}


def questions_of(raw) -> List[dict]:
    """ask_question's questions, as harness_kit has a question asked ({id, header, question, multiSelect, options:
    [{label, description}]}): agy gives each one's options as labels. agy's record keeps them as a JSON string."""
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except ValueError:
            raw = []
    out = []
    for q in raw if isinstance(raw, list) else []:
        if not isinstance(q, dict):
            continue
        out.append({"id": None, "header": "", "question": str(q.get("question") or ""),
                    "multiSelect": bool(q.get("is_multi_select")),
                    "options": [{"label": str(o), "description": ""} for o in q.get("options") or []]})
    return out


def task_of(name: str, output: str) -> Optional[dict]:
    """The background task a tool's result says started ({id, kind, how, output, label}), None if it says none."""
    if name == "run_command":
        m = BACKGROUND.search(output or "")
        if m:
            return {"id": m.group(1), "kind": "command", "how": "started", "output": m.group(3),
                    "label": (m.group(2) or "").strip() or None}
    elif name == "invoke_subagent":
        m = SUBAGENT_MADE.search(output or "")
        if m:
            return {"id": m.group(1), "kind": "agent", "how": "started", "output": m.group(2), "label": None}
    return None


#: Its header on each tool's output (when it was made, when it finished), and a command's line saying how it exited
#: before what it printed.
OUTPUT_HEAD = re.compile(r"^Created At: [^\n]*\n(?:Completed At: [^\n]*\n)?")


EXIT_LINE = re.compile(r"(^|\n)Command exited with code (-?\d+)\.\n\n?(?:Command output:\n)?")


def view_of(name: str, args: dict, ask: Optional[dict] = None) -> dict:
    """How a call of agy's tool `name` is shown (Shape's views): its file tools as Claude Code's, its subagents by role."""
    s = lambda k: args[k] if isinstance(args.get(k), str) else None         # noqa: E731
    if name == "read_file":
        return {"shape": Shape.READ, "title": "Read", "path": s("Path"), "offset": args.get("StartLine")}
    if name == "write_file":
        return {"shape": Shape.WRITE, "title": "Write", "path": s("Path"), "content": str(args.get("Content") or "")}
    if name == "edit_file":
        return {"shape": Shape.EDIT, "title": "Update", "path": s("Path"),
                "edits": [{"old": str(args.get("Target") or ""), "new": str(args.get("Replacement") or "")}]}
    if name == "run_command":
        return {"shape": Shape.SHELL, "title": "Bash", "command": s("CommandLine") or "", "cwd": s("Cwd"),
                "description": s("toolSummary")}
    if name == "search_web":
        return {"shape": Shape.WEB, "title": "Web Search", "query": s("query")}
    if name == "invoke_subagent":
        return {"shape": Shape.AGENT, "title": s("Role") or "Agent", "name": s("Role"), "arg": s("Prompt")}
    if name == ASK:
        return {"shape": Shape.ASK, "title": "Question", "arg": ask_arg(ask)}
    if name == "send_message":
        return other_view(name, "Message", s("Message"))
    if name == "manage_task":
        return other_view(name, "Task", " ".join(x for x in (s("Action"), s("TaskId")) if x))
    if name == "manage_subagents":
        return other_view(name, "Subagents", s("Action"))
    if name == "define_subagent":
        return other_view(name, "Define Agent", s("Name"))
    if name == "schedule":
        return other_view(name, "Schedule", s("Prompt"))
    return other_view(name)


def label_of(call: Optional[ToolCall]) -> Optional[str]:
    """What a call that started a background task said it was for: a subagent's role and prompt, a command's line."""
    given = call.input if call is not None and isinstance(call.input, dict) else {}
    for k in ("Role", "toolSummary", "CommandLine", "Prompt"):
        if isinstance(given.get(k), str) and given[k].strip():
            return " ".join(given[k].split())[:160]
    return call.name if call is not None else None


def answer_start(items: list) -> int:
    """Where the new pieces of a call's history begin: the model's last answer (its words, reasoning and calls), its
    calls' results after it (agy sends them in the model's role) and the notes after those."""
    i = len(items)
    while i > 0 and (isinstance(part_of(items[i - 1]).get("functionResponse"), dict)
                     or (items[i - 1] or {}).get("role") != "model"):
        i -= 1
    while i > 0 and (items[i - 1] or {}).get("role") == "model" \
            and not isinstance(part_of(items[i - 1]).get("functionResponse"), dict):
        i -= 1
    return i


def with_instructions(body: dict, told: str) -> dict:
    """A call's body with `told` after its system instruction (`instruction_args`)."""
    si = body.get("systemInstruction") if isinstance(body.get("systemInstruction"), dict) else {}
    parts = [p for p in si.get("parts") or [] if isinstance(p, dict)]
    return dict(body, systemInstruction=dict(si, parts=parts + [{"text": "\n\n" + told}]))


class AgyTranscript(TranscriptBase):
    """Agy's transcript part (its harness class's members of it)."""

    def call(self, method: str, path: str, headers, body) -> Optional[Call]:
        """The request as a model call (module doc), None if it is not one; `detail["model"]`, the model its path
        names; a subagent's, `detail["agent"]`, its own conversation (its session is its caller's)."""
        if not is_model_call(method, path, body):
            return None
        system = system_text(body)
        session, cwd = CONVERSATION.search(system), CWD.search(system)
        model = MODEL_CALL.search(path.split("?", 1)[0]).group(1)
        detail = {"model": model}
        contents, own = body["contents"], []
        caller = SUBAGENT.search(system)
        if system.lstrip().startswith(TITLE_PROMPT):
            kind = CallKind.TITLE
        elif not session:
            kind = CallKind.OTHER
        elif caller is not None:
            kind, detail["agent"] = CallKind.SUBAGENT, session.group(1)
        elif compaction_at(contents):
            kind, contents, own = CallKind.COMPACTION, contents[:-1], contents[-1:]
        else:
            kind = CallKind.TURN
        owner = caller.group(1) if caller is not None else session.group(1) if session else None
        return Call(kind, owner, cwd.group(1) if cwd else None, None, history=contents, own=own, detail=detail)

    def items(self, history: list) -> list:
        """Each part of each content as a content of its own, its role kept."""
        out = []
        for c in history or []:
            parts = c.get("parts") if isinstance(c, dict) else None
            if not isinstance(parts, list) or len(parts) <= 1:
                out.append(c)
            else:
                out += [{**c, "parts": [p]} for p in parts]
        return out

    def words(self, text: str) -> tuple:
        return words_of(text)

    def read(self, items: list) -> List[Part]:
        return [self.part(it) for it in items]

    def part(self, item) -> Part:
        """One item read on its own."""
        role = item.get("role") if isinstance(item, dict) else None
        p, text = part_of(item), text_of(item)
        if isinstance(p.get("functionCall"), dict):
            c = p["functionCall"]
            name, args = c.get("name") or "", c.get("args") if isinstance(c.get("args"), dict) else {}
            action, key = TOOLS.get(name, (Action.OTHER, None))
            path = args.get(key) if key else None
            ask = {"kind": "question", "questions": questions_of(args.get("questions"))} if name == ASK else None
            return Part(Kind.TOOL_CALL, role, text, tool=ToolCall(c.get("id"), name, args, action,
                                                                  [path] if isinstance(path, str) else [], ask,
                                                                  view=view_of(name, args, ask)))
        if isinstance(p.get("functionResponse"), dict):
            r = p["functionResponse"]
            error = isinstance(r.get("response"), dict) and "error" in r["response"]
            result = ToolResult(r.get("id"), error, text or "", task_of(r.get("name") or "", text or ""))
            shown, result.exit, result.took = self._tool_output(result.output)
            result.shown = shown if shown != result.output else None
            return Part(Kind.TOOL_RESULT, role, text, result=result)
        if text is None:
            return Part(Kind.OTHER, role, None)
        if role == "model":
            return Part(Kind.REASONING if p.get("thought") else Kind.AGENT, role, text)
        kind, words = words_of(text)
        detail = notice_of(text) if kind in (Kind.TASK_NOTICE, Kind.AGENT_REPORT) else {}
        return Part(kind, role, text, words if kind in (Kind.USER, Kind.USER_COMMAND) else None, detail=detail)

    def derived(self, parts: List[Part], at: float, history: Optional[list] = None) -> List[Fact]:
        """What an answer asks the user (ask_question), and what a call's new pieces say: an asking call's result (its
        answers: agy goes on either way, skipped or not), a background task its tool's result started (a command, a
        subagent), a task's end (its notice), a subagent's message to its caller (a sign it lives). Keyed by the
        call's or the task's id, a notice by its words."""
        calls = {p.tool.id: p.tool for p in parts if p.tool is not None and p.tool.id}
        for it in self.items(history or []):                  # an asking call made by an answer before these pieces
            c = part_of(it).get("functionCall")
            if isinstance(c, dict) and c.get("id") and c["id"] not in calls:
                calls[c["id"]] = self.part(it).tool
        out: List[Fact] = []
        for p in parts:
            t, r = p.tool, p.result
            if t is not None and t.ask and t.id:
                out.append(Fact(Facts.ASKED, t.id, at, {"call": t.id, **t.ask, "async": False, "turn": None}))
            if r is not None and r.call_id:
                asking = calls.get(r.call_id)
                if asking is not None and asking.ask:
                    out.append(Fact(Facts.ASK_SETTLED, r.call_id, at, {"call": r.call_id, "how": "answered",
                                                                       "result": r.output}))
                if r.task and r.task.get("id"):
                    task = r.task
                    out.append(Fact(Facts.TASK_STARTED, f"{task['id']}.{r.call_id}", at,
                                    {"task": task["id"], "kind": task.get("kind"), "how": task.get("how"),
                                     "label": task.get("label") or label_of(calls.get(r.call_id)),
                                     "output": task.get("output")}))
            for n in p.detail.get("notices") or []:
                if not n.get("id"):
                    continue
                key = f"{n['id']}.{zlib.crc32(json.dumps(n, sort_keys=True).encode()):08x}"
                if n.get("ended"):
                    out.append(Fact(Facts.TASK_ENDED, key, at, {"task": n["id"], "kind": None, "status": n.get("status")}))
                else:
                    out.append(Fact(Facts.TASK_ACTIVITY, key, at, {"task": n["id"], "event": n.get("event")}))
            if p.kind == Kind.AGENT_REPORT and p.detail.get("from"):
                key = f"{p.detail['from']}.{zlib.crc32((p.text or '').encode()):08x}"
                out.append(Fact(Facts.TASK_ACTIVITY, key, at, {"task": p.detail["from"], "event": "sent a message"}))
        return out

    def _tool_output(self, text: str) -> Tuple[str, Optional[str], Optional[str]]:
        """Its header on each tool's output (OUTPUT_HEAD), and a command's exit line in it (EXIT_LINE), taken off."""
        m = OUTPUT_HEAD.match(text or "")
        if not m:
            return text, None, None
        text, code = text[m.end():], None
        e = EXIT_LINE.search(text)
        if e:
            code, text = e.group(2), text[:e.start()] + e.group(1) + text[e.end():]
        return text, code, None

    def spawned(self, call: ToolCall, output: str) -> Optional[dict]:
        """An invoke_subagent call's subagent, by the conversation its result names, shown by the role it was given; its
        messages come with later calls."""
        made = task_of(call.name, output) if call.name == "invoke_subagent" else None
        role = call.input.get("Role") if isinstance(call.input, dict) else None
        return {"id": made["id"], "name": str(role or ""), "later": True} if made else None
