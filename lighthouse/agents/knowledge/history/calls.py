"""What the agent layer reads of an agent's calls beside their parts (events.py's `_read`; DESIGN.md "Step 11b: the
plan", phase 3): so that a reader of the events -- Chat's backend -- reads neither a harness's format nor its rules, nor a
shell command or a script. What a call did to files is call_files.py's (step 39).

    view(part), command(part)      a call as its harness's rules show it (data.parts' `view`); a shell call's command
                                   and the directory it runs in
    label(part, cwd)               a call in a line: a lighthouse_exec program's description; a script's calls, its
                                   description, a command's line, ...
    program_said(part)             a lighthouse_exec call's description (the user's: the platform's told.ts), one line
    writes(part)                   a shell call's files its command says it changes, read from no directory (what
                                   tells Chat's backend a script that writes files: the kind of work it does)
    opened(rules, part, result)    a script's calls, or a lighthouse_exec program's, each with its own result -- a
                                   program's each saying which program it is of (`program`)
    program(run, given, ...)       a lighthouse_exec program as its row shows it: its id, its line, its code, its output
    says_writes, temporary, short_path, tool_name, HARNESS_FOLDERS, TEMPORARY
"""
import functools
import os
import re
from typing import Any, Dict, List, Optional, Tuple

from lighthouse.agents.execution.harnesses import Harness, Shape, ToolCall
from lighthouse.utils.files.readings import (  # the library's reading of a call's files, as the view hands it on
    TEMPORARY as TEMPORARY, command, says_writes as says_writes, shown as shown, temporary as temporary, view)
from lighthouse.utils.files.shell import own_output

from lighthouse.agents import log as agent_log
from lighthouse.agents.model import message_types
from lighthouse.agents.execution.harnesses import registry

COMMAND_OUTPUT = 4000      # the most of a command's output sent


def _harness_folders() -> Tuple[Any, ...]:
    """Every harness's own folders and files (harness_kit's `own_folders`), as given and resolved."""
    return tuple(sorted({p for h in registry.load().values() for f in h.own_folders()
                         for p in (os.path.abspath(f), os.path.realpath(f))}))


# the harnesses' own folders -- the sessions' transcripts, plans, memory -- and their settings files
HARNESS_FOLDERS = _harness_folders()


# ------------------------------------------------------------------ a call in a line

MCP_TOOL = re.compile(r"^mcp__([^_]+(?:_[^_]+)*)__(.+)$")                # an MCP server's tool: mcp__<server>__<tool>
# where a harness keeps its memory of a directory (harness_kit's `memory_folder`), and a file in it
MEMORY = re.compile("|".join(f"(?:{h.memory_folder})(?P<in{i}>/.*)?$" for i, h in enumerate(registry.load().values())
                             if h.memory_folder) or r"(?!)")


def tool_name(name: str) -> str:
    """A tool's name as read: an MCP server's as "server · tool"."""
    m = MCP_TOOL.match(name or "")
    return f"{m.group(1)} · {m.group(2)}" if m else name


def short_path(path: str, cwd: str) -> str:
    """A file's path in a call's line: from the session's directory; a file of a harness's memory of a directory as
    memory/<file>; else from the home folder (~), or whole."""
    if cwd and path.startswith(cwd.rstrip("/") + "/"):
        return path[len(cwd.rstrip("/")) + 1:]
    m = MEMORY.search(path)
    if m:
        return "memory" + next((v for v in m.groupdict().values() if v), "")
    home = os.path.expanduser("~")
    return "~" + path[len(home):] if path.startswith(home + "/") else path


def program_said(part: Dict[str, Any]) -> Optional[str]:
    """A lighthouse_exec call's description (its input's: the user's, the platform's told.ts), in one line; None: not a
    program's call, or one given none."""
    if message_types.bare(part.get("name")) not in message_types.EXECS:
        return None
    said = agent_log.obj(part.get("input")).get("description")
    line = " ".join(said.split()) if isinstance(said, str) else ""
    return line[:200] or None


def label(part: Dict[str, Any], cwd: str) -> str:
    """A call in a line, as its harness's rules show it (its view): a lighthouse_exec program's description, while it runs
    and once its calls are known (`program_said`); a script's calls; its own description; a shell command's line; a
    subagent by its name; a question by what it asks; a skill loaded; the harness's own line for it; else its tool and
    what it worked on."""
    v, name = view(part), part.get("name") or ""
    inp = agent_log.obj(part.get("input"))
    shape = v.get("shape")
    told = program_said(part)
    if told:
        return told
    if part.get("calls"):                            # a script, as the calls it makes
        return " · ".join(label(c, cwd) or c.get("name") or "" for c in part["calls"])[:200]
    said = v.get("description") or inp.get("description")
    if isinstance(said, str) and said.strip():
        return said.strip()[:200]
    if shape in (Shape.SCRIPT, Shape.SHELL) and v.get("label"):
        line = v["label"]
        return line if len(line) <= 200 else line[:199] + "…"
    if shape == Shape.SCRIPT:                        # a script that calls no tool: its first line
        first = next((x.strip() for x in str(v.get("code") or "").split("\n") if x.strip()), "")
        return f"Script {first}".strip()[:200]
    if shape == Shape.SHELL:
        line = re.sub(r"^cd \S+ && ", "", command(part)[0].strip().split("\n")[0])
        return (line if len(line) <= 200 else line[:199] + "…") or str(v.get("title") or tool_name(name) or "Shell command")
    if shape == Shape.AGENT and v.get("name"):
        return f"Agent {v['name']}"[:200]
    if shape == Shape.ASK and v.get("arg"):
        return f"Ask: {v['arg']}"[:200]
    if shape == Shape.SKILL and v.get("name"):
        return f"Load skill {v['name']}{' ' + v['args'] if str(v.get('args') or '').strip() else ''}"[:200]
    if isinstance(v.get("label"), str) and v["label"]:
        return v["label"][:200]
    path = v.get("path") if shape in (Shape.READ, Shape.WRITE, Shape.EDIT) else inp.get("file_path") or inp.get("notebook_path")
    target = path if isinstance(path, str) and path else v.get("pattern") or v.get("query") or v.get("url") \
        or inp.get("pattern") or inp.get("query") or inp.get("url") or inp.get("skill") or inp.get("prompt") or ""
    if isinstance(target, str) and target == path:
        target = short_path(target, cwd)
    elif isinstance(target, str) and cwd and target.startswith(cwd.rstrip("/") + "/"):
        target = target[len(cwd.rstrip("/")) + 1:]
    return f"{tool_name(name)} {target if isinstance(target, str) else ''}".strip()[:200]


# ------------------------------------------------------------------ a call's reading of files

def opened(rules: Optional[Harness], part: Dict[str, Any], result: Optional[Dict[str, Any]]) -> List[Tuple[Any, ...]]:
    """[(call, its result)]: a script's calls (codex's code mode), each with its own result, as its harness's rules
    split them (`script_results`) -- the last also with what the script printed (`printed`), shown as its output -- or
    a lighthouse_exec program's, as the platform recorded them (`ran`: programs.py's `split`, put in by events.py's
    `_read`), each with its own output, what the program printed its row's (`program`); any other call as it is. A call
    of the platform's chat_say in a script is none of them: the agent's message (parts.py, which leaves it out of the
    script's `calls`, in their order -- so each other's view is still its own); in a program it is one of them, a
    command in its place (and the agent's message too, after them: events.py). A command's result that is the script's
    whole output, not its own (shell.py's `own_output`), says so (`own`: false): what it read of a file is somewhere in
    it, not known where (readings.py's `_found`). A wrapper with nested programs keeps its own output.
    Each of a program's calls says which program it is of (`program`: {id, n, of, text, error}, the first also with its code and what it printed: `program`)."""
    inner: List[Tuple[Any, ...]]
    printed: Optional[str]
    wrapper = False
    heads: List[Optional[Dict[str, Any]]]
    if part.get("ran") is not None:                  # a program's, recorded: what it printed its row's -- but none
        text = "" if result is None else str(result.get("text") or "")          # (the platform's words for it)
        inner, printed = list(part["ran"]), None
        head = program(part.get("id"), part.get("input"), "" if text.strip() == NO_OUTPUT else text,
                       bool(result and result.get("error")))
        heads = [head] * len(inner)
    else:
        inner, printed = rules.script_results(ToolCall(part.get("id"), part.get("name") or "", part.get("input")),
                                              None if result is None else (result.get("text") or "",
                                                                           bool(result.get("error")))) \
            if part.get("calls") and rules is not None else ([], "")
        inner = [x for x in inner if message_types.said(x[1], x[2]) is None]
        wrapper = any(message_types.bare(x[1]) in message_types.EXECS for x in inner)
        if wrapper:
            inner = [x for x in inner if message_types.bare(x[1]) not in message_types.EXECS]
            printed = None
        heads = [None] * len(inner)
    if not inner:
        return [(part, result)]
    views: List[Any] = list(part.get("calls") or [])
    of: Dict[int, int] = {}
    for h in heads:
        if h is not None:
            of[id(h)] = of.get(id(h), 0) + 1
    placed: Dict[int, int] = {}
    out: List[Tuple[Any, ...]] = []
    for n, (iid, name, inp, got) in enumerate(inner, 1):
        own: Dict[str, Any] = views[n - 1] if n - 1 < len(views) else {}
        q: Dict[str, Any] = {k: v for k, v in part.items() if k not in ("calls", "ran", "files", "label", "writes")}
        q.update(id=iid, name=name, input=inp, view=own.get("view") or {}, action=own.get("action"))
        h = heads[n - 1]
        if h is not None:                            # which program it is of, its place there
            k = placed.get(id(h), 0)
            placed[id(h)] = k + 1
            q["program"] = {**{x: h[x] for x in PROGRAM_LIGHT}, "n": k, "of": of[id(h)],
                            **({x: h[x] for x in ("code", "output") if h.get(x) is not None} if k == 0 else {})}
        last = printed if n == len(inner) and printed is not None else None
        r = None if got is None else {k: v for k, v in dict(result or {}, text=got[0], error=got[1],
                                                               printed=got[0] if last is None else last,
                                                               **({} if own_output(got) else {"own": False})).items()
                                      if k not in ("shown", "exit", "took", "files", "spawned", "waited")}   # the script's
        out.append((q, r))
    if wrapper:
        out.append(({k: v for k, v in part.items() if k != "calls"}, result))
    return out


#: What a program's row says of it where it was given no description (`program`).
PROGRAM_TEXT = "Program"
#: What of a program each of its calls carries (`opened`'s `program`): the rest -- its code, what it printed -- its first.
PROGRAM_LIGHT = ("id", "text", "error")


def program(run: Any, given: Any, printed: Optional[str], failed: bool) -> Dict[str, Any]:
    """A lighthouse_exec program as its row shows it (`opened`'s `program`): its id (its call's; one a script ran, its
    run's), its description in one line (`program_said`; none given, PROGRAM_TEXT), its code, what it printed (None: not
    known -- one a Codex script ran, its answer the script's), whether it failed."""
    said = program_said({"name": message_types.EXEC, "input": given})
    code = agent_log.obj(given).get("code")
    return {"id": None if run is None else str(run), "text": said or PROGRAM_TEXT,
            "code": code if isinstance(code, str) else "", "output": printed, "error": failed}


#: What the platform answers for a lighthouse_exec program that printed nothing (its agents/exec.ts).
NO_OUTPUT = "(no output)"


def writes(part: Dict[str, Any]) -> List[str]:
    """The files a shell call's command says it changes (the library's `says_writes`), read from no directory -- each
    as the command names it, a relative one from where it runs -- sorted; [] for any other call (a write's, an edit's
    or a patch's view names its own). What a reader of the events tells a script that writes files by: Chat's backend,
    the kind of work a call does (its avatar's)."""
    line, workdir = command(part)
    return list(_writes(line, workdir or "")) if line else []


@functools.lru_cache(maxsize=4096)
def _writes(line: str, workdir: str) -> Tuple[str, ...]:
    """`writes`, kept: a command's reading never changes, and a page of events is read again and again."""
    return tuple(sorted(says_writes({"view": {"shape": Shape.SHELL, "command": line, "cwd": workdir}}, "")))
