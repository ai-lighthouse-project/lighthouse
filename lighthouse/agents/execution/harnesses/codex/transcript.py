"""Codex's transcript (DESIGN.md, "Step 20c": its plugin's `transcript` part): its model-call format: its calls, its
conversation read into parts, titles, recaps, facts. Moved from its facts.py."""

import json
import re
from typing import Any, Dict, List, Optional, Tuple
from ..base import (Action, AnswerError, Box, Call, CallKind, Fact, Facts, Follower, Harness, Kind, Part, RenameError,
                   Shape, ToolCall, ToolResult, ask_arg, menu_of, one_line, other_view, output_of, picked, seconds,
                   typed_in)
from lighthouse.utils.files.shell import CODE_MODE, opened_script, script_calls, script_output
from ..base import NativeToolSlot, TranscriptBase


# Codex item type -> Kind. None = a message: its role decides (ROLES). An item type not listed here is OTHER.
ITEM_KINDS = {
    "message":                   None,
    "additional_tools":          Kind.TOOL_NOTICE,        # tool definitions
    "reasoning":                 Kind.REASONING,
    "agent_message":             Kind.PEER_MESSAGE,       # another agent's message to this one (a subagent's report:
                                                          # AGENT_REPORT): codex's, not the model's -- as Claude Code's
    "compaction":                Kind.COMPACTION_SUMMARY, # codex's summary of dropped history
    "compaction_summary":        Kind.COMPACTION_SUMMARY, # older name codex still accepts
    "context_compaction":        Kind.COMPACTION_SUMMARY,
    "compaction_trigger":        Kind.OTHER,              # marks where compaction happened
    "function_call":             Kind.TOOL_CALL,
    "custom_tool_call":          Kind.TOOL_CALL,
    "local_shell_call":          Kind.TOOL_CALL,
    "tool_search_call":          Kind.TOOL_CALL,
    "web_search_call":           Kind.TOOL_CALL,          # run by the API; no output item
    "image_generation_call":     Kind.TOOL_CALL,          # result is carried in the call
    "function_call_output":      Kind.TOOL_RESULT,
    "custom_tool_call_output":   Kind.TOOL_RESULT,
    "tool_search_output":        Kind.TOOL_RESULT,
}


# A message's role -> its Kind. `system` is what the API calls developer instructions in older models.
ROLES = {"user": Kind.USER, "assistant": Kind.AGENT, "developer": Kind.ENVIRONMENT, "system": Kind.ENVIRONMENT}


# Codex's own context, sent in USER-role messages. A user message made only of these is codex's, not the user's:
# the user did not say it, so it opens no turn. Each of the Kind it is.
PREAMBLE = (
    ("# AGENTS.md instructions for ", Kind.ENVIRONMENT), ("</INSTRUCTIONS>", Kind.ENVIRONMENT),
    ("<environment_context>", Kind.ENVIRONMENT), ("<environments_instructions>", Kind.ENVIRONMENT),
    ("<user_shell_command>", Kind.COMMAND_OUTPUT), ("<skill>", Kind.SKILL), ("<skills_instructions>", Kind.ENVIRONMENT),
    ("<goal_context>", Kind.ENVIRONMENT), ("<codex_internal_context", Kind.ENVIRONMENT),
    ("<subagent_notification>", Kind.AGENT_REPORT), ("<turn_aborted>", Kind.INTERRUPT),
    ("<hook_prompt", Kind.HOOK_FEEDBACK), ("<permissions instructions>", Kind.ENVIRONMENT),
    ("<recommended_plugins>", Kind.ENVIRONMENT), ("<external_", Kind.ENVIRONMENT),
    ("Warning: The maximum number of unified exec processes", Kind.OTHER),
    ("Warning: apply_patch was requested via ", Kind.OTHER),
    ("Warning: Your account was flagged for potentially high-risk cyber activity", Kind.OTHER),
)


PREAMBLE_MARKERS = tuple(m for m, _ in PREAMBLE)


#: The user's answers to what codex asked as it worked (request_user_input_async), as codex sends them, one message
#: for each submitted: <send_user_message_question_reply>[{"answer", "question", "questionItemId"}]</...>.
REPLY = "<send_user_message_question_reply>"


REPLIED = re.compile(r"^\s*<send_user_message_question_reply>\s*([\s\S]*?)\s*(?:</send_user_message_question_reply>\s*)?$")


# codex's message from another of its agents (an `agent_message` item: a subagent's report handed back, FINAL_ANSWER;
# any other message between them), as it words it for the model
AGENT_TEXT = re.compile(r"^\s*Message Type: (\w+)\s*\nTask name: [^\n]*\nSender: ([^\n]*)\nPayload:\n?([\s\S]*)$")


#: Codex's summary of the history it compacted: what its input starts again from.
COMPACTED = ("compaction", "compaction_summary", "context_compaction")


TRIGGER = "compaction_trigger"   # the compaction call's last item: what asks for the summary


#: Codex compacts in one of two ways. With OpenAI's own endpoint, as above: an encrypted `compaction` item, asked for by
#: a `compaction_trigger`. With any other provider, on its own side (its turn metadata's compaction "implementation"
#: is "responses", not "responses_compaction_v2"): its compaction call ends with its prompt as a user message (a
#: setting, experimental_compact_prompt_file, can replace the prompt's words), and its summary comes back as a user
#: message opening with this.
LOCAL_SUMMARY = "Another language model started to solve this problem and produced a summary of its thinking process."


METADATA = "x-codex-turn-metadata"   # codex's header (and client_metadata key) saying what a call is for


TURN = "user"                         # the thread_source of a thread's own turn; any other is a side call


SIDE_KINDS = {"thread_title": CallKind.TITLE, "system": CallKind.RECAP, "subagent": CallKind.SUBAGENT}


CWD = re.compile(r"<cwd>\s*(.*?)\s*</cwd>", re.S)


ROOT = re.compile(r"<workspace_roots>\s*<root>\s*(.*?)\s*</root>", re.S)


#: Its version, from its User-Agent: codex-tui/0.164.0 (its terminal), codex_exec/..., codex_lighthouse/... (its app server,
#: driven: codex/driver.py's CLIENT).
VERSION = re.compile(r"codex[_-][\w-]+/([\d.]+)")


#: Its tools: each one's action, and the input key that names the file it works on.
TOOLS = {"exec_command": (Action.SHELL, None), "shell": (Action.SHELL, None), "shell_command": (Action.SHELL, None),
         "local_shell": (Action.SHELL, None), "apply_patch": (Action.EDIT, None), "write_stdin": (Action.TASK, None),
         "view_image": (Action.READ, "path"), "web_search": (Action.WEB, None), "spawn_agent": (Action.DELEGATE, None),
         "send_message": (Action.DELEGATE, None), "wait": (Action.TASK, None), "update_plan": (Action.OTHER, None),
         "list_dir": (Action.READ, None), "grep_files": (Action.SEARCH, None), "file_search": (Action.SEARCH, None),
         "request_user_input": (Action.ASK, None), "request_user_input_async": (Action.ASK, None)}


#: Its tool that asks the user in its terminal, its turn waiting on the answer (Plan mode's); and the one it asks
#: with as its turn goes on.
ASK, ASK_ASYNC = "request_user_input", "request_user_input_async"


#: The item types the platform reads as codex's, by shape.
SHAPES = {"message", "function_call", "function_call_output", "custom_tool_call", "custom_tool_call_output",
          "reasoning", "local_shell_call", "web_search_call", "compaction", "compaction_summary"}


SPAWN = "spawn_agent"                 # its tool that starts a subagent


WAIT = "wait"                         # its tool that waits on a code-mode script that yielded (its `cell_id`)
#: What a code-mode script that yielded answers, and each `wait` on it till it ends: the cell it runs on in.
YIELDED = re.compile(r"Script running with cell ID (\S+)\n")


#: Its header on a command's output: how long it ran, how it exited, then "Output:".
OUTPUT_HEAD = re.compile(r"^(?:Chunk ID: [^\n]*\n)?(?:Wall time: ([^\n]*)\n)?(?:Process exited with code (-?\d+)\n)?"
                         r"(?:Original token count: [^\n]*\n)?Output:\n")


def command_of(c) -> str:
    """A shell call's command as a shell reads it: an argv run by a shell (`bash -lc <it>`) its third word, any other
    argv its words joined."""
    if isinstance(c, list):
        return str(c[2]) if len(c) >= 3 and c[0] in ("bash", "sh", "zsh") and c[1] in ("-lc", "-c") else " ".join(map(str, c))
    return str(c or "")


def view_of(name: str, inp, ask: Optional[dict] = None) -> dict:
    """How a call of codex's tool `name` is shown (Shape's views)."""
    i = inp if isinstance(inp, dict) else {}
    s = lambda k: i[k] if isinstance(i.get(k), str) else None              # noqa: E731
    if name in ("exec_command", "shell", "shell_command", "local_shell"):
        command = command_of(i.get("command", i.get("cmd")))
        preview = s("command_preview") if not command else None
        description = (s("description") or "").strip()
        view = ({"shape": Shape.SCRIPT, "title": "Bash", "code": preview, "lang": "shell"} if preview else
                {"shape": Shape.SHELL, "title": "Bash", "command": command, "cwd": s("workdir") or s("working_directory")})
        lines = [line.strip() for line in (command or preview or "").splitlines() if line.strip()]
        if len(lines) > 1:
            view["label"] = " · ".join(lines[:2]) + ("…" if len(lines) > 2 else "")
        elif preview:
            view["label"] = preview.strip()
        if description:
            view["description"] = description
        return view
    if name == CODE_MODE and isinstance(inp, str):
        return {"shape": Shape.SCRIPT, "title": "Script", "code": inp, "lang": "js"}
    if name == "apply_patch":
        return {"shape": Shape.PATCH, "title": "Patch", "patch": inp if isinstance(inp, str) else s("input") or s("patch") or ""}
    if name == "view_image":
        return {"shape": Shape.READ, "title": "Read", "path": s("path")}
    if name == "web_search":
        return {"shape": Shape.WEB, "title": "Web Search", "query": s("query") or (i.get("action") or {}).get("query")}
    if name == SPAWN:                    # its subagent, by its task's name (what it is asked: encrypted)
        return {"shape": Shape.AGENT, "title": "Agent", "name": s("task_name"), "arg": s("task_name")}
    if name == "update_plan":
        return {"shape": Shape.TODO, "title": "Update Plan", "items": i.get("plan") if isinstance(i.get("plan"), list) else []}
    if ask is not None:
        return {"shape": Shape.ASK, "title": "Question", "arg": ask_arg(ask)}
    return other_view(name)


def texts_of(item) -> list:
    """A message's text parts' words."""
    if not isinstance(item, dict):
        return []
    parts = item.get("content")
    if isinstance(parts, str):
        return [parts]
    return [p["text"] for p in parts or [] if isinstance(p, dict) and isinstance(p.get("text"), str)]


def own_context(item) -> Optional[str]:
    """The Kind of codex's own context a user-role message is -- made only of it (PREAMBLE_MARKERS), or of nothing
    (OTHER) -- by its first text that says anything; None: the user's. Its text parts are `input_text` as codex sends
    them; any other part with words (a message stored in another shape) is read as one too."""
    texts = texts_of(item)
    if not any(t.strip() for t in texts):
        return Kind.OTHER
    if not all(t.strip().startswith(PREAMBLE_MARKERS) or not t.strip() for t in texts):
        return None
    first = next(t.strip() for t in texts if t.strip())
    return next(kind for marker, kind in PREAMBLE if first.startswith(marker))


def is_harness_context(item) -> bool:
    """A user-role message made only of codex's own context (or of nothing)."""
    return own_context(item) is not None


def kind_of(item) -> str:
    """A codex item's Kind. Never raises: anything it does not know is OTHER."""
    if not isinstance(item, dict):
        return Kind.OTHER
    kind, role = item.get("type"), item.get("role")
    if kind == "message" or (kind is None and role is not None):
        if role == "user":
            if is_summary(item):                    # its summary, compacted on its own side (LOCAL_SUMMARY)
                return Kind.COMPACTION_SUMMARY
            own = own_context(item)
            if own is not None:
                return own
            text = "\n".join(texts_of(item))
            return Kind.ASK_REPLY if text.lstrip().startswith(REPLY) else Kind.USER
        own = own_context(item) if role in ("developer", "system") else None   # 0.164 sends <turn_aborted> as developer
        if own not in (None, Kind.OTHER):
            return own
        return ROLES.get(role, Kind.OTHER)
    return ITEM_KINDS.get(kind) or Kind.OTHER


def _parts_text(content) -> str:
    """The words of a message's content (or of a tool output given as parts): its text parts, an image as `[image]`."""
    if isinstance(content, str):
        return content
    out = []
    for p in content or []:
        if isinstance(p, str):
            out.append(p)
        elif isinstance(p, dict):
            if isinstance(p.get("text"), str):
                out.append(p["text"])
            elif str(p.get("type", "")).endswith("image"):
                out.append("[image]")
    return "\n".join(out)


def _output_text(output) -> str:
    """A tool output's text: a string as it is, a `{content}` object's content, parts' words."""
    if isinstance(output, str):
        return output
    if isinstance(output, dict) and "content" in output:
        return _output_text(output["content"])
    if isinstance(output, list):
        return _parts_text(output)
    return json.dumps(output, ensure_ascii=False)


def text_of(item) -> Optional[str]:
    """What the model reads of a codex item, without codex's bookkeeping; None when it has nothing to read (reasoning,
    compaction's encrypted summary) or is not a shape codex makes.

        message                      its words (text parts; an image as `[image]`)
        function / custom tool call  name(arguments)
        local shell call             local_shell(the command)
        web search call              web_search(the query)
        any call's output            the output's text
    """
    if not isinstance(item, dict):
        return None
    kind = item.get("type")
    if kind == "message" or (kind is None and "role" in item) or kind == "agent_message":
        return _parts_text(item.get("content"))
    if kind in ("function_call", "custom_tool_call", "tool_search_call"):
        args = item.get("arguments", item.get("input", ""))
        return f"{item.get('name') or kind}({args if isinstance(args, str) else json.dumps(args, ensure_ascii=False)})"
    if kind == "local_shell_call":
        cmd = (item.get("action") or {}).get("command")
        return f"local_shell({' '.join(cmd) if isinstance(cmd, list) else cmd or ''})"
    if kind == "web_search_call":
        return f"web_search({(item.get('action') or {}).get('query') or ''})"
    if kind in ("function_call_output", "custom_tool_call_output", "tool_search_output"):
        return _output_text(item.get("output", item.get("tools")))
    return None


def arguments(raw):
    """A codex call's arguments: a JSON string, read as its object when it is one."""
    if isinstance(raw, str):
        try:
            got = json.loads(raw)
            return got if isinstance(got, dict) else raw
        except ValueError:
            return raw
    return raw


def replied(text: str) -> Optional[List[dict]]:
    """The user's answers in codex's reply to what it asked as it worked (REPLIED): [{answer, question,
    questionItemId}]; None when the text is not one."""
    m = REPLIED.match(text or "")
    if not m:
        return None
    try:
        got = json.loads(m.group(1))
    except ValueError:
        return None
    return [r for r in got if isinstance(r, dict)] if isinstance(got, list) else None


def replies(text) -> bool:
    """Whether a user message is codex's wrapper of answers to what it asked as it worked (REPLY): the user's words,
    sent while the turn that asked runs -- part of that turn, not one of its own."""
    return isinstance(text, str) and text.lstrip().startswith(REPLY)


def report_of(text: str) -> Optional[dict]:
    """What codex's message from another of its agents says (AGENT_TEXT): {kind: AGENT_REPORT, from, text} for a
    subagent's report handed back (FINAL_ANSWER), {kind: PEER_MESSAGE, name, text} for any other; None: not one."""
    m = AGENT_TEXT.match(text or "")
    if not m:
        return None
    if m.group(1) == "FINAL_ANSWER":
        return {"kind": Kind.AGENT_REPORT, "from": m.group(2).strip(), "text": m.group(3).strip()}
    return {"kind": Kind.PEER_MESSAGE, "name": m.group(2).strip(), "text": m.group(3).strip()}


def questions_of(given) -> list:
    """Codex's questions (request_user_input's: {id, header, question, options: [{label, description}]}; the async
    one's: {title, options: [label]}) as ToolCall.ask has them."""
    out = []
    for q in given if isinstance(given, list) else []:
        if not isinstance(q, dict):
            continue
        options = [o if isinstance(o, dict) else {"label": str(o)} for o in q.get("options") or [] if isinstance(o, (dict, str))]
        out.append({"id": q.get("id"), "header": q.get("header"), "question": q.get("question") or q.get("title"),
                    "multiSelect": False, "options": [{"label": o.get("label"), "description": o.get("description")}
                                                      for o in options]})
    return out


def ask_of(name: str, args) -> Optional[dict]:
    if name not in (ASK, ASK_ASYNC):
        return None
    got = args if isinstance(args, dict) else {}
    return {"kind": "question", "async": name == ASK_ASYNC, "questions": questions_of(got.get("questions"))}


def is_model_call(method: str, path: str, body) -> bool:
    """Whether the request is a model call whose input the context manager answers for: a POST to .../responses with
    an input list holding a user message."""
    if method != "POST" or not path.split("?", 1)[0].rstrip("/").endswith("/responses"):
        return False
    if not isinstance(body, dict) or not isinstance(body.get("input"), list):
        return False
    return any(isinstance(i, dict) and i.get("role") == "user" for i in body["input"])


def thread_of(headers, body: dict) -> Optional[str]:
    """The codex thread id the request belongs to, or None."""
    lower = {k.lower(): v for k, v in (headers or {}).items()}
    return lower.get("thread-id") or lower.get("session-id") or body.get("prompt_cache_key") or None


def metadata_of(headers, body: dict) -> dict:
    """What codex says of the call (its turn metadata: thread_source, request_kind, parent_thread_id, ...), from its
    header, else the body's client_metadata; {} when it says nothing."""
    lower = {k.lower(): v for k, v in (headers or {}).items()}
    raw = lower.get(METADATA) or ((body.get("client_metadata") or {}) if isinstance(body.get("client_metadata"), dict)
                                  else {}).get(METADATA)
    try:
        found = json.loads(raw) if isinstance(raw, str) else raw
    except ValueError:
        return {}
    return found if isinstance(found, dict) else {}


def side_call(metadata: dict) -> Optional[str]:
    """The kind of codex's own side call this is (its thread_source: thread_title, system, subagent, guardian_review,
    ...), or None: the thread's own turn -- a user source, or none said."""
    source = metadata.get("thread_source")
    if metadata.get("parent_thread_id") and source in (None, TURN):
        source = "subagent"
    return None if source in (None, TURN) else str(source)


def compaction_split(metadata: dict, items: list) -> Optional[Tuple[list, list]]:
    """(the history, the trigger) of a compaction call -- `request_kind` compaction, or an input ending with a
    `compaction_trigger` -- else None. Compacting on its own side (LOCAL_SUMMARY), codex sends no trigger item: its
    prompt, the user message its input ends with, is the trigger."""
    last = items[-1] if items else None
    if isinstance(last, dict) and last.get("type") == TRIGGER:
        return items[:-1], [last]
    if metadata.get("request_kind") == "compaction":
        if kind_of(last) == Kind.USER:
            return items[:-1], [last]
        return items, []
    return None


def answer_object(reply: List[Part]) -> dict:
    """What a side call's answer says, read as the JSON object codex asked for (its output schema): the text of its
    messages; {} when it is not one."""
    text = "".join(p.text or "" for p in reply if p.kind == Kind.AGENT)
    try:
        found = json.loads(text)
    except ValueError:
        return {}
    return found if isinstance(found, dict) else {}


def cwd_of(items: list) -> Optional[str]:
    """The agent's working directory, as the last <environment_context> in the input states it -- its <cwd>, or,
    where codex writes none, the first of its <workspace_roots> -- None if none does."""
    found = None
    for item in items:
        for text in texts_of(item):
            if "<environment_context>" in text:
                match = CWD.findall(text) or ROOT.findall(text)
                if match:
                    found = match[-1]
    return found


def is_summary(item) -> bool:
    """Whether the item is codex's summary of the history it compacted: a `compaction` item (COMPACTED), or, compacted
    on its own side, a user message opening with LOCAL_SUMMARY."""
    if not isinstance(item, dict):
        return False
    if item.get("type") in COMPACTED:
        return True
    if item.get("role") != "user" or item.get("type") not in ("message", None):
        return False
    return next((t.lstrip() for t in texts_of(item) if t.strip()), "").startswith(LOCAL_SUMMARY)


def after_compaction(items: list) -> Tuple[int, list]:
    """(where what is new since codex's summary of its compacted history starts, the indexes of the items from then on
    that are not a compaction trigger): after the last summary (`is_summary`), if any is there; all of them when it
    compacted nothing."""
    at = max((i for i, item in enumerate(items) if is_summary(item)), default=-1)
    return at, [i for i in range(at + 1, len(items)) if not (isinstance(items[i], dict) and items[i].get("type") == TRIGGER)]


class CodexTranscript(TranscriptBase):
    """Codex's transcript part (its harness class's members of it)."""

    NAME_CHARS = 120                 # the longest title kept (codex asks for 36 characters at most)
    indexes_native_tools = True

    def native_tool_slots(self, payload: Dict[str, Any], call: bool) -> Tuple[NativeToolSlot, ...]:
        kind, call_id = payload.get("type"), payload.get("call_id")
        if kind not in ("function_call", "custom_tool_call", "function_call_output", "custom_tool_call_output") or \
                not isinstance(call_id, str):
            return ()
        if call:
            return (NativeToolSlot(call_id, kind == "function_call", payload.get("name"), payload.get("id")),)
        return (NativeToolSlot(call_id, kind == "function_call_output"),)

    def call(self, method: str, path: str, headers, body) -> Optional[Call]:
        """The request as a model call (module doc), None if it is not one; `detail["metadata"]`, what codex said of it,
        and `detail["source"]`, the side call's own name for one."""
        if not is_model_call(method, path, body):
            return None
        metadata = metadata_of(headers, body)
        agent = next((str(v) for k, v in (headers or {}).items() if k.lower() == "user-agent"), "")
        found = VERSION.search(agent)
        items = body["input"]
        out = Call(CallKind.TURN, thread_of(headers, body), cwd_of(items), found.group(1) if found else None,
                   history=items, detail={"metadata": metadata})
        source = side_call(metadata)
        if source is not None:
            out.kind, out.detail["source"] = SIDE_KINDS.get(source, CallKind.OTHER), source
            return out
        split = compaction_split(metadata, items)
        if split is not None:
            out.kind, out.history, out.own = CallKind.COMPACTION, split[0], split[1]
        return out

    def title(self, reply: List[Part]) -> Optional[str]:
        text = " ".join(str(answer_object(reply).get("title") or "").split())[:self.NAME_CHARS]
        return text or None

    def recap(self, reply: List[Part]) -> Optional[str]:
        got = answer_object(reply)
        summary, then = str(got.get("summary") or "").strip(), str(got.get("next_action") or "").strip()
        text = summary + (f"\n\nNext: {then}" if summary and then else "")
        return text or None

    def _tool_output(self, text: str) -> Tuple[str, Optional[str], Optional[str]]:
        """Its header on a command's output (OUTPUT_HEAD), taken off: the exit code and the time it gives."""
        m = OUTPUT_HEAD.match(text or "")
        return (text[m.end():], m.group(2), m.group(1)) if m else (text, None, None)

    def spawned(self, call: ToolCall, output: str) -> Optional[dict]:
        """A spawn_agent call's subagent, by its path ({"task_name": "/root/count_a"}), shown by its last part; its
        report is handed back with a later call (FINAL_ANSWER)."""
        if call.name != SPAWN:
            return None
        try:
            path = (json.loads(output) or {}).get("task_name") if output else None
        except (ValueError, AttributeError):
            return None
        return {"id": path, "name": path.rsplit("/", 1)[-1], "later": True} if isinstance(path, str) and path else None

    def script_results(self, call: ToolCall, result: Optional[Tuple[str, bool]]) -> Tuple[List[tuple], str]:
        """A code-mode script (`exec`) as the calls it makes, each with its own result (shell.py's opened_script), and
        what it printed (its head taken off)."""
        if call.name != CODE_MODE or not isinstance(call.input, str) or not call.id:
            return [], ""
        return opened_script(call.id, call.input, result), script_output(result[0])[0] if result else ""

    def waits_on(self, call: ToolCall) -> Optional[str]:
        """The cell a `wait` call waits on: the yielded script whose output, or end, its result is."""
        if call.name != WAIT:
            return None
        given = call.input
        if isinstance(given, str):
            try:
                given = json.loads(given)
            except ValueError:
                return None
        cell = given.get("cell_id") if isinstance(given, dict) else None
        return str(cell) if isinstance(cell, (str, int)) and not isinstance(cell, bool) and str(cell) else None

    def left_running(self, call: ToolCall, output: str) -> Optional[str]:
        """The cell a code-mode script (`exec`) yielded on, still at work, as its own result's head says ("Script
        running with cell ID N") -- or the head of a `wait` on that very cell that came back before the script ended.
        Any other tool's output is none, whatever its words."""
        m = YIELDED.match(output or "")
        if not m:
            return None
        if call.name == CODE_MODE and isinstance(call.input, str):
            return m.group(1)
        return m.group(1) if self.waits_on(call) == m.group(1) else None

    def wait_over(self, call: ToolCall, output: str) -> bool:
        """A `wait`'s result under a script's head that says it ended (completed, failed, terminated, an error)."""
        return self.waits_on(call) is not None and script_output(output or "")[1] in ("completed", "failed")

    def continued(self, earlier: List[str], output: str) -> Tuple[str, bool]:
        """A script's output across its yields: `output`'s head, then what each earlier answer printed, then its own."""
        body, how = script_output(output or "")
        if how is None:
            return output, bool((output or "").strip())
        before = "".join(script_output(e)[0] for e in earlier)
        return (output or "")[:len(output or "") - len(body)] + before + body, bool((before + body).strip())

    def items(self, history: list) -> list:
        return list(history or [])

    def words(self, text: str) -> tuple:
        got = replied(text)
        if got is None:
            return Kind.USER, text
        return Kind.ASK_REPLY, "\n".join(f"{str(r.get('question') or '').strip()}{' → ' if r.get('question') else ''}"
                                          f"{str(r.get('answer') or '').strip()}" for r in got) or text

    def read(self, items: list) -> List[Part]:
        """Each item read. After codex compacts its history, its input starts again: its preamble re-sent under new ids,
        the user messages it kept, and its summary (an encrypted `compaction` item, or, compacted on its own side, a
        user message opening with LOCAL_SUMMARY), then what comes after -- the items up to the summary are
        COMPACTION_REPEAT, the summary COMPACTION_SUMMARY, and a compaction trigger OTHER."""
        out = [self.part(it) for it in items]
        at, _ = after_compaction(items)
        for i in range(at):
            out[i].detail["repeated"] = out[i].kind
            out[i].kind = Kind.COMPACTION_REPEAT
        if at >= 0:
            out[at].detail["opens"] = True
        return out

    def part(self, item) -> Part:
        """One item read on its own."""
        kind = kind_of(item)
        p = Part(kind, item.get("role") if isinstance(item, dict) else None, text_of(item),
                 detail={"block": item.get("type") if isinstance(item, dict) else None})
        if not isinstance(item, dict):
            return p
        t = item.get("type")
        if kind == Kind.USER:
            p.words = p.text
        elif kind == Kind.ASK_REPLY:
            p.words = self.words(p.text or "")[1]
            p.detail["replies"] = replied(p.text or "") or []
        elif t == "agent_message":
            p.detail["between"] = "author" in item or "recipient" in item
            said = report_of(p.text or "")
            if said:
                p.kind = said.pop("kind")
                p.detail.update(said)
        elif kind == Kind.ENVIRONMENT or p.role == "user":
            texts = texts_of(item)
            found = next((CWD.findall(x) or ROOT.findall(x) for x in texts if "<environment_context>" in x), None)
            if found:
                p.cwd = found[-1]
        if t in ("function_call", "custom_tool_call", "tool_search_call"):
            name = item.get("name") or t
            args = arguments(item.get("arguments", item.get("input")))
            action = TOOLS.get(name, (Action.OTHER, None))[0]
            ask = ask_of(name, args)
            p.tool = ToolCall(item.get("call_id") or item.get("id"), name, args, action, ask=ask, view=view_of(name, args, ask))
            if name == CODE_MODE and isinstance(args, str):      # a code-mode script: the tools it calls
                p.tool.calls = [ToolCall(None, n, a, TOOLS.get(n, (Action.OTHER, None))[0], view=view_of(n, a))
                                for n, a in script_calls(args)]
        elif t == "local_shell_call":
            p.tool = ToolCall(item.get("call_id") or item.get("id"), "local_shell", item.get("action") or {}, Action.SHELL,
                              view=view_of("local_shell", item.get("action") or {}))
        elif t == "web_search_call":
            p.tool = ToolCall(item.get("id"), "web_search", item.get("action") or {}, Action.WEB,
                              view=view_of("web_search", item.get("action") or {}))
        elif t == "image_generation_call":
            p.tool = ToolCall(item.get("id"), "image_generation", {}, Action.OTHER, view=other_view("image_generation"))
        elif kind == Kind.TOOL_RESULT:
            p.result = ToolResult(item.get("call_id"), False, output_of(item.get("output", item.get("tools"))))
            shown, p.result.exit, p.result.took = self._tool_output(p.result.output)
            p.result.shown = shown if shown != p.result.output else None
        elif kind == Kind.REASONING:
            p.opaque = True
            p.detail["thinking"] = "\n\n".join(s.get("text", "") for s in item.get("summary") or [] if isinstance(s, dict))
        return p
