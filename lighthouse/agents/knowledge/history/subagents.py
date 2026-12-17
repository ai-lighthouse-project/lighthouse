"""The subagents an agent starts as actors of the platform (DESIGN.md, "Step 26: subagents are actors"), as its calls
say them, whatever its harness: AgentAPI's `actors_new` with `subagent` -- the tool of the platform's MCP server (named
`actors_new` after any MCP prefix: mcp__ag-apps__actors_new) or `lighthouse actors new --subagent` in a shell -- and
`actors_wait`'s answer, each actor's whole final reply (the tool, or `lighthouse actors wait`). What events.py's `_read`
marks a result with, so that a reader of the events (Chat's backend) shows a subagent as an actor, reading neither the
tools' answers nor the command's words: `spawned` {id, name, later: True, actor: True} -- as a harness's own subagent's
(its report comes later: with actors_wait) -- and `waited` [{id, text}].

    started(call, output)   the subagent the call `call` ({name, input, view}: as events.py's _Calls keeps it) says it
                            started, its result's text `output` naming it: {id, name, later, actor}; None for any other
    waited(call, output)    the actors done an actors_wait call's result says, each with its whole final reply: [{id,
                            text}] ([] for any other call, or none done with a reply)

The answers read are the platform's (lighthouse/platform/src/agents/actor_tools.ts's `answerText`: the call's answer as
compact JSON, a note after it where one tool call waited the most it may) and the command's (lighthouse/cli/actors.py:
"Started actor <id> ...", "Actor <id> ("<name>") is done (<status>). Its final reply:"). Standard library only, but
for the agent layer's own.
"""

import json
import re
import shlex
from typing import Any, Dict, List, Optional, Set, Tuple, cast

from lighthouse.utils.files import readings

#: The calls, by their names: a tool named so after any MCP server's prefix (mcp__<server>__, <server>., <server>/).
NEW, WAIT = "actors_new", "actors_wait"
#: How long a subagent's name may be when it is made of its task (the first line of what it was asked).
NAME_CHARS = 80
#: `lighthouse actors new` and `wait` in a shell command, and their options that take a value (lighthouse/cli/actors.py's).
COMMAND = re.compile(r"(?:^|[\s;&|(])lighthouse\s+actors\s+(new|wait)\b(.*)", re.S)
VALUED = {"--like", "--cwd", "--harness", "--model", "--name", "--folder", "--group", "--app", "--as", "--seconds"}
#: The command's words: an actor started; an actor waited on (and, done, the line its final reply follows).
STARTED = re.compile(r"^Started (?:agent|actor) (\S+) \(", re.M)
WAITED = re.compile(r'^(?:Agent|Actor) (\S+)(?: \("(?:[^"\\\n]|\\.)*"\))? is (done|not done yet) \([^\n]*$', re.M)
REPLY = "Its final reply:"


def _tool(name: Any) -> str:
    """A tool's own name, after any MCP server's prefix."""
    text = str(name or "")
    return re.split(r"__|[./]", text)[-1] if text else ""


def _object(value: Any) -> Optional[Dict[str, Any]]:
    """`value` where it is a JSON object; None: not one."""
    return cast(Dict[str, Any], value) if isinstance(value, dict) else None


def _list(value: Any) -> Optional[List[Any]]:
    """`value` where it is a JSON array; None: not one."""
    return cast(List[Any], value) if isinstance(value, list) else None


def _answer(output: str) -> Any:
    """The JSON value a tool's result begins with (the platform's answer; a note may follow it) -- or, an MCP result as
    a harness keeps it whole ({"content": [{"type": "text", "text": ...}]}, or its list of blocks), the one its text
    begins with; None: none."""
    text = (output or "").strip()
    try:
        got, _ = json.JSONDecoder().raw_decode(text)
    except ValueError:
        return None
    whole = _object(got)
    blocks = _list(whole.get("content") if whole is not None and "content" in whole else got)
    if blocks is not None:
        said = "".join(str(b.get("text") or "") for b in map(_object, blocks)
                       if b is not None and b.get("type") == "text")
        return _answer(said) if said else None
    return got


def _command(call: Dict[str, Any]) -> Tuple[str, List[str]]:
    """A shell call's `lighthouse actors new` or `wait` -> (which, its words after it as the shell splits them, as far as
    they split); ("", []) for any other call."""
    line, _ = readings.command(call)
    m = COMMAND.search(line or "")
    if not m:
        return "", []
    rest = re.split(r"(?<!\\)(?:&&|\|\||[;|\n])", m.group(2))[0]   # this command's words alone, not the next's
    try:
        words = shlex.split(rest)
    except ValueError:
        words = rest.split()
    return m.group(1), words


def _options(words: List[str]) -> Tuple[Dict[str, str], List[str], Set[str]]:
    """A command's words as ({option: its value}, the words left, the flags given)."""
    values: Dict[str, str] = {}
    rest: List[str] = []
    flags: Set[str] = set()
    i = 0
    while i < len(words):
        w = words[i]
        if w in VALUED and i + 1 < len(words):
            values[w], i = words[i + 1], i + 2
            continue
        if w.split("=", 1)[0] in VALUED and "=" in w:
            k, v = w.split("=", 1)
            values[k] = v
        elif w.startswith("--"):
            flags.add(w)
        else:
            rest.append(w)
        i += 1
    return values, rest, flags


def _input(call: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """A tool call's arguments: as an object, or the JSON text of one some harnesses keep (Codex's); None: neither."""
    inp = call.get("input")
    if isinstance(inp, str):
        try:
            inp = json.loads(inp)
        except ValueError:
            return None
    return _object(inp)


def _named(given: Any, task: Any) -> str:
    """A subagent's name as it was started: the one given, else its task's first line, cut."""
    if isinstance(given, str) and given.strip():
        return given.strip()
    first = next((x.strip() for x in task.split("\n") if x.strip()), "") if isinstance(task, str) else ""
    return first if len(first) <= NAME_CHARS else first[:NAME_CHARS - 1].rstrip() + "…"


def started(call: Optional[Dict[str, Any]], output: str) -> Optional[Dict[str, Any]]:
    """The subagent `call` started, as its result `output` names it (module doc); None: no such call, or it started none
    (refused: its result an error)."""
    if not call:
        return None
    inp = _input(call)
    if _tool(call.get("name")) == NEW and inp is not None:
        if not inp.get("subagent"):
            return None
        got = _object(_answer(output))
        actor = _object(got.get("actor")) if got is not None else None
        aid = actor.get("id") if actor is not None else None
        if actor is None or not isinstance(aid, str) or not aid:
            return None
        return {"id": aid, "name": _named(inp.get("name") or actor.get("name"), inp.get("text")), "later": True,
                "actor": True}
    which, words = _command(call)
    m = STARTED.search(output or "") if which == "new" else None
    if m is None:
        return None
    values, rest, flags = _options(words)
    if "--subagent" not in flags:
        return None
    return {"id": m.group(1), "name": _named(values.get("--name"), " ".join(rest) if rest != ["-"] else ""),
            "later": True, "actor": True}


def waited(call: Optional[Dict[str, Any]], output: str) -> List[Dict[str, str]]:
    """The actors an actors_wait call's result `output` says are done, each with its whole final reply (module doc)."""
    if not call:
        return []
    if _tool(call.get("name")) == WAIT and _input(call) is not None:
        got = _object(_answer(output))
        actors = _list(got.get("actors")) if got is not None else None
        return [{"id": a["id"], "text": a["reply"]} for a in map(_object, actors or [])
                if a is not None and a.get("done") and isinstance(a.get("id"), str)
                and isinstance(a.get("reply"), str) and a["reply"]]
    if _command(call)[0] != "wait":
        return []
    text = output or ""
    out: List[Dict[str, str]] = []
    heads = list(WAITED.finditer(text))
    for k, m in enumerate(heads):
        if m.group(2) != "done" or not m.group(0).rstrip().endswith(REPLY):
            continue
        end = heads[k + 1].start() if k + 1 < len(heads) else len(text)
        reply = text[m.end():end].strip("\n")
        if reply.strip():
            out.append({"id": m.group(1), "text": reply})
    return out
