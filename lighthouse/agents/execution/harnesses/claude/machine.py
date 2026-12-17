"""Claude's machine part (DESIGN.md, "Step 23": agents' tools run by apps; its plugin's `machine`): its own tools that
touch a machine run by an executor app, through stand-ins in their own names.

**Launched** for an agent whose machine tools go to an executor (`Run.machine`): `--tools` naming its built-in tools
but the machine ones (MACHINE_TOOLS: its subagents, skills, tool search, web search and fetch stay its own), and one
more MCP server, SERVER, over HTTP at the relay's /x/<agent>/mcp -- its tools always loaded, a call given TIMEOUT --
none of them allowed unasked: its own check takes each call in its permission mode, as it takes lighthouse_exec's (the
executor limits no path). The model sees `mcp__machine__Bash`, ...
(23.0: renaming them gains nothing).

**The stand-ins** carry Claude Code's own names, schemas and descriptions, as its requests have them: data a version
(machine_tools.json: {version: {builtin: its built-in tools' names, tools: {name: {description, input_schema}}}}),
known before it starts -- its MCP servers list their tools before its first model request -- and one field of Lighthouse's
own on Bash (OWN_FIELDS: `waited_on`, whether a command run in the background is waited on). `capture` (run as `python -m
lighthouse.agents.execution.harnesses.claude.machine capture`) asks the installed Claude Code for them: it is pointed at a
stub of the Messages API that keeps each request's body and answers 400, so no model is called. A launch uses its
version's (`--version`, asked once a command), else the newest captured, and says which.

**Their semantics, Claude Code's (2.1.336), each through the executor's tools** (StandIns):

    Bash      `run` in its folder: the shell's folder carried to the next call where the command succeeded and ended
              inside the agent's folders, put back to the start where it ended outside them ("Shell cwd was reset to"),
              left where it was otherwise; `timeout` ms (120000, at most 600000); output (stdout and stderr together,
              as one stream) cut past MAX_OUTPUT characters ("... [N lines truncated] ..."); a failure's "Exit code N"
              before it, the call an error. `run_in_background`: started at once, its output to a file in the
              executor's temporary folder (TASKS) -- refused, not run, without `waited_on` from an agent whose tool
              list had it (WAITED_ON); a command past its timeout runs on, moved to the background (as Claude Code
              moves one). Each an id of Claude Code's kind ("b" and eight letters or digits).
    TaskStop  `stop` of a background command (its process group), answered in Claude Code's JSON
    Read      `read`; its lines numbered `cat -n`'s way ("N\\t..."), from `offset` (a line, from 1) up to `limit`
              (2000), a line over LINE_MOST characters cut, the whole over MAX_TOKENS refused; an image as an image; a
              notebook as its cells; a background command's output file read, a command moved to the background past
              its timeout through `output`
    Edit      `replace`, on the file as it was read (`if_sha256`): one round trip, its refusals in Claude Code's words
    Write     `write`, on the file as it was read, or none there
    NotebookEdit  the notebook read and written whole, on what was read
    -- the read-before-write check ("File has not been read yet") and "modified since read" are the executor's sha256:
    each Read, Edit and Write keeps the file's sha256 as the agent last saw it.
    -- a command whose call is cut off with the executor's machine's link (it runs on there) is asked again, the same
    call, once the machine is back: its output, as the executor kept it (executor.py's `again`).
    -- "its folder" is its executor's, as the executor says it at the first call (executor.py's Where): where that is
    not the folder Claude Code was started in (an executor on another machine), a path in Claude Code's folder is the
    same path in the executor's. Its task sent to another machine or folder since, the executor serving it is another
    (the platform routes each call to the task's executor): a path in the folder learned refused as outside it says
    so; the folder is learned again, the shell starts again there, and the call is made again (executor.py's Moved).

Not served: Monitor (its events come to the model as notices only Claude Code can send it; it is taken away with the
other machine tools, and Bash in the background with Read does its work).

**Its own memory** (its automatic memory's folders: <its folder>/projects/<key>/memory, files.py's `memory_folders`)
is Claude Code's, as its settings and instruction files are, read and written on the home -- where Claude Code reads
it, whichever machine its executor is on. So a Read, Edit, Write or NotebookEdit
there is served by the stand-ins themselves (OwnFiles), not the executor: the same answers and refusals, the same
sha256 checks; the executor records none of it.

**A background command's end**, which Claude Code itself tells its model (a <task-notification>), is told by the
executor (NOTIFIES): it watches each command left running and, as it ends, puts a note in the agent's conversation
(apps/executor's commands.py `_watch`, records.py's `told`: a context_stream from "Executor"). `StandIns.ended` and
`task_notification` say each ended command in Claude Code's words, for whatever would tell it so instead.

**A command typed with !** (its user's own, in its terminal or from Chat) Claude Code runs itself: no tool call, no hook
(neither UserPromptSubmit nor PreToolUse sees it). It goes through CLAUDE_CODE_SHELL_PREFIX, as hooks do: `machine_launch`
sets it to bang_prefix.sh, which sends a command in the shape of Claude Code's script around a ! command (SCRIPT_END) to
bang.py -- a client of the relay's /x/<agent>/shell (model_calls/machines.py) -- and runs anything else (a hook) with
/bin/sh -c, as Claude Code does without one (or through the user's own prefix: LIGHTHOUSE_BANG_NEXT). There `Bang` runs it by
the executor: Claude Code's script without its snapshot of this computer's shell (another machine's is not this one's),
in the executor's folder (Where's `there` of where Claude Code ran it), its output as it comes, stopped if the client
goes (Esc), and the folder it ended in (Claude Code's file of it) as Claude Code's (Where's `here`), which bang.py writes
where Claude Code reads it. Its end tells the agent nothing (`followed`): the user sees it in their terminal.
"""

import asyncio
import base64
import hashlib
import http.server
import json
import os
import re
import secrets
import shlex
import shutil
import string
import subprocess
import sys
import tempfile
import threading
from typing import Any, AsyncIterator, Callable, Dict, List, Optional, Tuple

from ..base import MachineBase
from ..executor import ExecutorError, Machine, Moved, Where, again, route
from .files import STAND_IN_SERVER, STAND_INS, memory_folders

HERE = os.path.dirname(os.path.abspath(__file__))
#: Claude Code's own tools' names, schemas and descriptions, a version each (module doc).
TOOLS_FILE = os.path.join(HERE, "machine_tools.json")
#: Its tools that touch the machine (2.1.336): taken from it when its agent has an executor.
MACHINE_TOOLS = ("Bash", "Read", "Edit", "Write", "NotebookEdit", "Monitor", "TaskStop", "BashOutput", "KillShell",
                 "Grep", "Glob", "LS", "MultiEdit", "NotebookRead", "PowerShell")
# Of them, the ones it gets stand-ins for: files.py's STAND_INS (what reads its calls knows them as its own).
#: Its built-in tools that act on the machine through its own process otherwise -- a worktree made and gone into --
#: taken away with them: the stand-ins' shell would not follow it there.
AWAY = ("EnterWorktree", "ExitWorktree")
#: Its tools a capture's `-p` runs do not show -- an interactive session's: its questions, plans, to-dos -- named to
#: `--tools` all the same, so it keeps them (a name it does not have, it ignores).
ELSEWHERE = ("AskUserQuestion", "EnterPlanMode", "ExitPlanMode", "TodoWrite", "TaskCreate", "TaskGet", "TaskList",
             "TaskUpdate", "SendUserMessage", "Artifact")
#: The MCP server of the stand-ins: the model sees mcp__<SERVER>__Bash (files.py's STAND_IN_SERVER, the same).
SERVER = STAND_IN_SERVER
#: A stand-in's call may take this long (ms; its `timeout` in the MCP config): its longest command, and then some.
TIMEOUT = 900_000
#: Bash: its default and longest wait (ms), and its output's most characters (Claude Code's BASH_MAX_OUTPUT_LENGTH).
WAIT, MOST_WAIT, MAX_OUTPUT = 120_000, 600_000, 30_000
#: Read: lines by default, a line's most characters, and the most tokens it gives (about 4 characters a token).
LINES, LINE_MOST, MAX_TOKENS = 2000, 2000, 25_000
#: Where a background command's output file is, on the executor's machine (in its temporary folder).
TASKS = "/tmp/lighthouse-tasks"
#: Whether something tells the agent a background command ended (the platform, from `executor.ran`): until it does,
#: its result says to read its output rather than wait to be told (module doc).
NOTIFIES = True            # (a background command's end told: the executor's note, its `context_stream`)
#: Bash's one field of Lighthouse's own, beside Claude Code's: whether the agent waits on what it runs in the background
#: to go on with its work, or leaves it running once its work is done -- a server -- which leaves the agent idle, not
#: "background" (knowledge/state/step.py's rule 5). Read off the call (transcript.py's `waited_on_of`); its command run
#: the same either way. Checked live (Claude Code 2.1.337, Opus 5.5): test runs and builds said true, servers, previews and
#: watchers false, none left out -- in a new conversation. An agent with a long history of background calls made before
#: the field existed left it out, copying them: so a background command without it is refused (MISSING_WAITED_ON), the
#: agent running it again with it. Only from an agent that listed the stand-ins' tools (StandIns.listed): one whose
#: Claude Code started before the field, its tool list kept across an update, was never told of it, and is not refused.
WAITED_ON = {
    "type": "boolean",
    "description": (
        "With run_in_background: true if you will wait on this command's result to carry on with your work "
        "(tests, a build, a script whose output you need); false if it is meant to keep running after your work "
        "is done (a server, a preview or a watcher you start for the user). Required with run_in_background: a "
        "background command without it is not run."
    ),
}
#: The refusal of a background command that does not say `waited_on` (nothing run): what to give, for the agent's retry.
MISSING_WAITED_ON = (
    "<tool_use_error>InputValidationError: waited_on is required with run_in_background -- true if you will wait on "
    "this command's result to carry on with your work (tests, a build, a script whose output you need), false if it "
    "is meant to keep running after your work is done (a server, a preview or a watcher you start for the user). The "
    "command was not run: run it again with waited_on.</tool_use_error>")
#: The stand-ins' fields of Lighthouse's own, by tool: added to Claude Code's schema as captured (`tool_list`).
#: A run's token in its environment (lighthouse/utils/run_token.py's VAR: the harness kit imports none of Lighthouse's own)
RUN_TOKEN = "LIGHTHOUSE_RUN_TOKEN"
OWN_FIELDS: Dict[str, Dict[str, Any]] = {"Bash": {"waited_on": WAITED_ON}}
IMAGES = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".gif": "image/gif", ".webp": "image/webp"}
PROTOCOL = "2025-06-18"

# ---------------------------------------------------------------- its own words (2.1.336)

NOT_READ = "File has not been read yet. Read it first before writing to it."
MODIFIED = ("File has been modified since read, either by the user or by a linter. Read it again before attempting "
            "to write it.")
NO_CHANGE = "No changes to make: old_string and new_string are exactly the same."
EMPTY = "<system-reminder>Warning: the file exists but the contents are empty.</system-reminder>"
BINARY = "This tool cannot read binary files."


def missing(cwd: str) -> str:
    return f"File does not exist. Note: your current working directory is {cwd}."


# ---------------------------------------------------------------- the data, a version each


def _version_key(v: str) -> Tuple[int, ...]:
    return tuple(int(x) if x.isdigit() else 0 for x in re.split(r"[.\-]", v))


def captured() -> Dict[str, Any]:
    """machine_tools.json: {version: {builtin, tools}}; {} where it cannot be read."""
    try:
        with open(TOOLS_FILE, encoding="utf-8") as fh:
            got = json.load(fh)
    except (OSError, ValueError):
        return {}
    return got if isinstance(got, dict) else {}


_VERSIONS: Dict[Tuple[str, float], Optional[str]] = {}


def installed_version(command: List[str], env: Optional[Dict[str, str]] = None) -> Optional[str]:
    """The version of the Claude Code `command` runs: its native install's file name where that says it
    (~/.local/share/claude/versions/<version>), else what `--version` prints; None when it cannot be told. Once a
    command (and its file's mtime)."""
    if not command:
        return None
    env = dict(os.environ if env is None else env)
    found = shutil.which(command[0], path=env.get("PATH")) or command[0]
    real = os.path.realpath(found)
    try:
        key = (real, os.path.getmtime(real))
    except OSError:
        key = (real, 0.0)
    if key in _VERSIONS:
        return _VERSIONS[key]
    version = None
    name = os.path.basename(real)
    if len(command) == 1 and re.fullmatch(r"\d+\.\d+\.\d+", name):
        version = name
    else:
        try:
            done = subprocess.run([*command, "--version"], env=env, capture_output=True, text=True, timeout=20,
                                  stdin=subprocess.DEVNULL)
            m = re.search(r"(\d+\.\d+\.\d+)", done.stdout or "")
            version = m.group(1) if m else None
        except (OSError, subprocess.SubprocessError):
            version = None
    _VERSIONS[key] = version
    return version


def tools_for(version: Optional[str]) -> Tuple[Optional[str], Dict[str, Any], str]:
    """(the version whose captured tools are used, them {builtin, tools}, a note) for Claude Code `version`: its own
    where captured, else the newest captured."""
    data = captured()
    if version and version in data:
        return version, data[version], f"Claude Code {version}'s own"
    if not data:
        return None, {"builtin": [], "tools": {}}, "none captured (machine_tools.json)"
    newest = max(data, key=_version_key)
    return newest, data[newest], (f"{newest}'s, the newest captured: {version or 'its version'} has none of its own "
                                  f"(python -m {__name__} capture)")


def tool_list(tools: Dict[str, Any]) -> List[Dict[str, Any]]:
    """The stand-ins as MCP lists them, in Claude Code's own names, descriptions and schemas -- Bash's with one field of
    Lighthouse's own (OWN_FIELDS: `waited_on`)."""
    out = []
    for name in STAND_INS:
        t = tools.get(name)
        if isinstance(t, dict):
            schema = t.get("input_schema") or {"type": "object"}
            own = OWN_FIELDS.get(name)
            if own:
                schema = dict(schema, properties={**(schema.get("properties") or {}), **own})
            out.append({"name": name, "description": t.get("description") or "", "inputSchema": schema})
    return out


# ---------------------------------------------------------------- the part


class ClaudeMachine(MachineBase):
    """Claude's machine part (its harness class's members of it)."""

    machine_route = "mcp"

    def machine_launch(self, run, relay: str) -> Tuple[List[str], Dict[str, str], List[str]]:
        """`--tools` without its machine tools, the stand-ins' server at the relay's route for its agent
        (`--mcp-config`, its tools always loaded and given TIMEOUT), none allowed unasked; a command typed with ! sent
        to its executor too, through CLAUDE_CODE_SHELL_PREFIX (module doc; LIGHTHOUSE_BANG_NEXT: the user's own prefix,
        for the rest). Where its run has a token (step 32.3b1), each call of the stand-ins carries it as a bearer
        header, `${LIGHTHOUSE_RUN_TOKEN}` -- expanded by Claude Code from its own environment, as its ag-apps server's
        is (launcher.py's `mcp_args`): the relay keeps no token, and passes on the one each call carries. Where its
        machine is reached through lighthouse_exec alone (the machine's `own_tools` false: DESIGN.md, "Step 33", 33.5),
        no stand-ins: `--tools` without its machine tools all the same, its ! commands still its executor's."""
        url = route(relay, run.machine.agent if run.machine is not None else "", self.machine_route or "mcp")
        version = installed_version(list(run.command), run.env)
        used, data, said = tools_for(version)
        stand_ins = run.machine is None or run.machine.own_tools
        if run.machine is not None:
            run.machine.version = used or ""         # the relay's stand-ins: this version's
        named = [*(data.get("builtin") or []), *(n for n in ELSEWHERE if n not in (data.get("builtin") or []))]
        builtin = [n for n in named if n not in MACHINE_TOOLS and n not in AWAY]
        args = ["--tools", ",".join(builtin)]
        if stand_ins:
            server: Dict[str, Any] = {"type": "http", "url": url, "alwaysLoad": True, "timeout": TIMEOUT}
            if (run.env or {}).get(RUN_TOKEN):
                server["headers"] = {"Authorization": f"Bearer ${{{RUN_TOKEN}}}"}
            args += ["--mcp-config", json.dumps({"mcpServers": {SERVER: server}})]
            notes = [f"its machine tools go to its executor: stand-ins at {url} ({said}); its own built-in tools but "
                     f"those: {', '.join(builtin) or 'none'}"]
        else:
            notes = [f"its machine reached through lighthouse_exec alone ([agents] machine_tools): no stand-ins; its own "
                     f"built-in tools but its machine ones: {', '.join(builtin) or 'none'}"]
        env: Dict[str, str] = {}
        if run.machine is not None:
            env = {"CLAUDE_CODE_SHELL_PREFIX": BANG_PREFIX, "LIGHTHOUSE_BANG_PYTHON": sys.executable,
                   "LIGHTHOUSE_BANG_URL": route(relay, run.machine.agent, "shell")}
            own = (run.env or {}).get("CLAUDE_CODE_SHELL_PREFIX") or os.environ.get("CLAUDE_CODE_SHELL_PREFIX")
            if own and own != BANG_PREFIX:
                env["LIGHTHOUSE_BANG_NEXT"] = own
            notes.append(f"a command typed with ! goes to its executor too: {env['LIGHTHOUSE_BANG_URL']}")
        if version and used != version:
            notes.append(f"Claude Code {version}'s own machine tools are not captured: its stand-ins are {used}'s")
        return args, env, notes

    def machine_shell(self, executor, machine: Machine) -> "Bang":
        """What runs a command typed with ! for the agent (module doc; the relay's /x/<agent>/shell)."""
        return Bang(executor, machine)

    def machine_server(self, executor, machine: Machine) -> "StandIns":
        """Its stand-ins for the agent: its launch's version's tools (`machine.version`), else the newest captured."""
        _, data, _ = tools_for(machine.version or None)
        return StandIns(executor, machine, data.get("tools") or {})


# ---------------------------------------------------------------- a command typed with !

#: Claude Code's script around a command (a ! command's, its Bash tool's), as CLAUDE_CODE_SHELL_PREFIX is given it:
#: first its snapshot of this computer's shell read (SNAPSHOT), the command eval'ed (EVAL: one word of the shell's,
#: quoted only where it needs to be -- `eval pwd`, `eval 'cd sub && pwd'`), the folder it ended in written last to a file
#: Claude Code reads (CWD_FILE). bang_prefix.sh knows its end (SCRIPT_END) as the shape of a ! command.
SNAPSHOT = re.compile(r"^source (?:'[^']*'|\S+) 2>/dev/null \|\| true && ")
EVAL = re.compile(r"(?:^|&& )eval (.+) < /dev/null && pwd -P >\| \S+\s*$", re.S)
CWD_FILE = re.compile(r" && pwd -P >\| (\S+)\s*$")
SCRIPT_END = " < /dev/null && pwd -P >| "
#: The prefix Claude Code is given (`machine_launch`), beside its client of the relay's /x/<agent>/shell.
BANG_PREFIX = os.path.join(os.path.dirname(os.path.abspath(__file__)), "bang_prefix.sh")
#: How long one read of a command's output waits for some (s): how soon a client gone is seen too.
BANG_WAIT = 1.0


def unwrapped(script: str) -> Tuple[str, Optional[str], Optional[str]]:
    """Claude Code's script of a command -> (what the executor runs: the script without its snapshot of this
    computer's shell; the command as typed; the file Claude Code reads the folder it ended in from)."""
    body = SNAPSHOT.sub("", script, count=1)
    end = CWD_FILE.search(script)
    found, typed = EVAL.search(script), None
    if found:
        try:
            words = shlex.split(found.group(1))
            typed = words[0] if len(words) == 1 else None
        except ValueError:
            pass
    return body, typed, (end.group(1) if end else None)


class Bang:
    """A command typed with ! run by the agent's executor (module doc): `run` yields {out} as its output comes, then
    {code, cwd} -- its exit code, and the folder it ended in as Claude Code's (None: none of Claude Code's names it)."""

    def __init__(self, executor, machine: Machine):
        self.executor, self.machine = executor, machine

    async def run(self, script: str, cwd: Optional[str], gone: Callable[[], bool]) -> AsyncIterator[Dict[str, Any]]:
        body, typed, cwd_file = unwrapped(script if isinstance(script, str) else "")
        where = await Where.learn(self.executor, self.machine.cwd)
        call = lambda tool, **a: self.executor.call(tool, {**a, "at": where.at})          # noqa: E731
        start = where.there(cwd) if isinstance(cwd, str) and os.path.isabs(cwd) else where.folder
        asked = {"command": body, "background": True, "followed": True, "stdin": False, "shown": typed or body}
        try:
            got = await call("run", cwd=start, **asked)
        except ExecutorError as exc:
            if "outside" not in str(exc) or start == where.folder:
                raise
            got = await call("run", cwd=where.folder, **asked)                         # (as Claude Code's shell does)
            yield {"out": f"Shell cwd was reset to {where.here(where.folder) or where.folder}\n"}
        eid, after, code, done = str(got.get("id")), 0, None, False
        try:
            while True:
                if gone():
                    return
                got = await call("output", id=eid, after=after, wait=BANG_WAIT)
                if got.get("output"):
                    yield {"out": got["output"]}
                after = int(got.get("next") or after)
                if not got.get("running"):
                    code, done = got.get("code"), True
                    break
        finally:
            if not done:                                  # the client gone (Esc), or this cut off: it is stopped there
                await asyncio.shield(self._stop(call, eid))
        ended = None
        if cwd_file:
            try:
                ended = where.here(str((await call("read", path=cwd_file)).get("content") or "").strip())
            except ExecutorError:
                pass
        yield {"code": code if isinstance(code, int) else 1, "cwd": ended}

    @staticmethod
    async def _stop(call, eid: str) -> None:
        try:
            await call("stop", id=eid)
        except Exception:  # noqa: BLE001 - gone already, or its machine with it
            pass


# ---------------------------------------------------------------- the stand-ins


def dict_of(value: Any) -> Dict[str, Any]:
    """`value` where it is an object, else an empty one."""
    return value if isinstance(value, dict) else {}


class Refusal(Exception):
    """A stand-in's call refused, in Claude Code's words: the call's result an error."""


def task_id() -> str:
    """A background task's id, as Claude Code makes one: "b" and eight lowercase letters or digits."""
    return "b" + "".join(secrets.choice(string.ascii_lowercase + string.digits) for _ in range(8))


def cut(text: str, most: int = MAX_OUTPUT) -> str:
    """A command's output as Claude Code shows it: past `most` characters, the first `most` and how many lines are
    left out."""
    if len(text) <= most:
        return text
    left = text[most:]
    return f"{text[:most]}\n\n... [{left.count(chr(10)) + 1} lines truncated] ..."


def numbered(lines: List[str], first: int) -> str:
    """Lines as its Read numbers them: "N\\t<line>", a line over LINE_MOST characters cut."""
    out = []
    for n, line in enumerate(lines, start=first):
        line = line[:-1] if line.endswith("\r") else line
        if len(line) > LINE_MOST:
            line = line[:LINE_MOST] + "... [truncated]"
        out.append(f"{n}\t{line}")
    return "\n".join(out)


def task_notification(task_id_: str, command: str, output: str, status: str, code: Optional[int]) -> str:
    """A background command's end in Claude Code's words (its <task-notification>): what tells the agent, once
    something does (module doc)."""
    summary = (f'Background command "{command[:120]}" completed (exit code {code})' if status == "completed"
               else f'Background command "{command[:120]}" {status}' + (f" (exit code {code})" if code is not None
                                                                         else ""))
    return (f"<task-notification>\n<task-id>{task_id_}</task-id>\n<output-file>{output}</output-file>\n"
            f"<status>{status}</status>\n<summary>{summary}</summary>\n</task-notification>")


def _inside(path: str, folders: List[str]) -> bool:
    path = os.path.normpath(path)
    return any(path == f or path.startswith(f.rstrip(os.sep) + os.sep) for f in folders)


class Task:
    """A background command of the agent's: its id (Claude Code's kind), the executor's, its command, its output file,
    whether that file is the command's own (started in the background) or stands for what the executor keeps (one
    moved to the background past its timeout: read through `output`)."""

    def __init__(self, tid: str, executor_id: str, command: str, output: str, written: bool):
        self.id, self.executor_id, self.command, self.output, self.written = tid, executor_id, command, output, written
        self.ended: Optional[int] = None


class OwnFiles:
    """Claude Code's own files a stand-in reaches on the home, not through the executor (module doc, "Its own
    memory"): its automatic memory's folders (files.py's `memory_folders`). Answers as the executor's file tools do
    (`call`: `read`, `write`, `replace`, `stat`, each its answer's shape), refusing in its words (ExecutorError) -- so
    a stand-in reads either the same way. A path is in them where it leads: a link out of them is outside."""

    _lock = threading.Lock()

    def __init__(self, folders: List[str]):
        self.folders = [os.path.realpath(f) for f in folders if f]

    def holds(self, path: Any) -> bool:
        """Whether `path` (absolute) is in one of its folders, where it leads."""
        return (isinstance(path, str) and os.path.isabs(path) and bool(self.folders)
                and _inside(os.path.realpath(path), self.folders))

    def call(self, tool: str, args: Dict[str, Any]) -> Dict[str, Any]:
        path = args.get("path")
        if not self.holds(path):
            raise ExecutorError(f"{path}: outside Claude Code's own memory folders ({', '.join(self.folders)})")
        path, real = os.path.normpath(path), os.path.realpath(path)
        if tool == "stat":
            try:
                st = os.stat(real)
            except FileNotFoundError:
                return {"path": path, "exists": False}
            return {"path": path, "exists": True, "size": st.st_size, "mtime": st.st_mtime}   # (its `exists` is read)
        if tool == "read":
            data = self._now(path, real)
            if data is None:
                raise ExecutorError(f"{path}: no such file")
            got = {"path": path, **self._facts(real, data)}
            try:
                got.update(encoding="utf-8", content=data.decode("utf-8"))
            except UnicodeDecodeError:
                got.update(encoding="base64", content=base64.b64encode(data).decode("ascii"))
            return got
        if tool == "write":
            content = args.get("content")
            if not isinstance(content, str):
                raise ExecutorError("content: the file's text")
            with self._lock:
                was = self._now(path, real)
                self._precondition(path, was, args.get("if_sha256"))
                self._write(real, content.encode("utf-8"))
            return {"path": path, **self._facts(real, content.encode("utf-8")), "created": was is None}
        if tool == "replace":
            old_text, new_text = args.get("old"), args.get("new")
            if not isinstance(old_text, str) or not old_text or not isinstance(new_text, str):
                raise ExecutorError("old, new: the text to replace and the text to put in its place")
            with self._lock:
                was = self._now(path, real)
                self._precondition(path, was, args.get("if_sha256"))
                if was is None:
                    raise ExecutorError(f"{path}: no such file")
                try:
                    text = was.decode("utf-8")
                except UnicodeDecodeError:
                    raise ExecutorError(f"{path}: not UTF-8 text: write it whole") from None
                n = text.count(old_text)
                if n == 0:
                    raise ExecutorError(f"{path}: `old` is not in it")
                if n > 1 and not args.get("all"):
                    raise ExecutorError(f"{path}: `old` is in it {n} times: give more of the text around it, or all: true")
                data = text.replace(old_text, new_text).encode("utf-8")
                self._write(real, data)
            return {"path": path, "replaced": n, **self._facts(real, data)}
        raise ExecutorError(f"{tool}: not served in Claude Code's own memory folders")

    @staticmethod
    def _now(path: str, real: str) -> Optional[bytes]:
        """The file's bytes now (at `real`, where `path` leads); None: no file there."""
        if os.path.isdir(real):
            raise ExecutorError(f"{path}: a folder (list it)")
        if os.path.exists(real) and not os.path.isfile(real):
            raise ExecutorError(f"{path}: not a file")
        try:
            with open(real, "rb") as fh:
                return fh.read()
        except FileNotFoundError:
            return None

    @staticmethod
    def _facts(path: str, data: bytes) -> Dict[str, Any]:
        st = os.stat(path)
        return {"size": st.st_size, "mtime": st.st_mtime, "sha256": hashlib.sha256(data).hexdigest()}

    @staticmethod
    def _precondition(path: str, was: Optional[bytes], if_sha256: Any) -> None:
        """As the executor's: "" for no file there, else the sha256 the file had as it was read."""
        if not isinstance(if_sha256, str):
            return
        sha = hashlib.sha256(was).hexdigest() if was is not None else None
        if if_sha256 == "":
            if sha is not None:
                raise ExecutorError(f"{path}: there is a file there already (if_sha256 \"\": none)")
        elif sha is None:
            raise ExecutorError(f"{path}: no file there any more")
        elif sha != if_sha256.lower():
            raise ExecutorError(f"{path}: changed since it was read (its sha256 is now {sha})")

    @staticmethod
    def _write(path: str, data: bytes) -> None:
        """Written as one change: a temporary file beside it, renamed over it (its folders made)."""
        folder = os.path.dirname(path)
        os.makedirs(folder, exist_ok=True)
        fd, tmp = tempfile.mkstemp(prefix=f".{os.path.basename(path)}.", dir=folder)
        try:
            with os.fdopen(fd, "wb") as fh:
                fh.write(data)
            if os.path.exists(path):
                shutil.copymode(path, tmp)
            else:
                os.chmod(tmp, 0o644)
            os.replace(tmp, path)
        except BaseException:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise


class StandIns:
    """Claude Code's machine tools for one agent, through its executor (module doc): an MCP server, one JSON-RPC
    message at a time (`handle`). What it keeps is the agent's, as Claude Code's own process keeps it: its shell's
    folder, each file's sha256 as the agent last saw it, its background commands."""

    def __init__(self, executor, machine: Machine, tools: Dict[str, Any]):
        self.executor, self.machine, self.tools = executor, machine, tools
        self.listed = False                          # its tools listed to the agent: Bash's `waited_on` among them
        self.start = machine.cwd
        self.cwd = machine.cwd
        self.folders = [os.path.normpath(f) for f in [machine.cwd, *machine.other_folders] if f]
        self.seen: Dict[str, str] = {}               # a file's path -> its sha256 as the agent last read or wrote it
        self.tasks: Dict[str, Task] = {}
        self.env = dict(machine.env)
        self.where: Optional[Where] = None          # its executor's folder, learned at its first call (`_placed`)
        self.own: Optional[OwnFiles] = None         # its own memory's folders, on the home (`_placed`)

    async def _placed(self) -> None:
        """Where it acts, learned at its first call: its executor's folder (executor.py's Where)."""
        if self.own is None:
            self.own = OwnFiles(await asyncio.to_thread(memory_folders, self.machine.cwd))
        if self.where is None:
            self._place(await Where.learn(self.executor, self.machine.cwd))

    def _place(self, where: Where) -> None:
        """Where it acts from now on (executor.py's Where). Where that is not the folder Claude Code was started in --
        an executor on another machine, or a window at another folder -- its shell starts there and stays inside it,
        and a path in Claude Code's own folder is the same path there. Learned again (another executor serves the agent
        now: its task sent to another machine), its shell starts again at the new folder."""
        self.where = where
        if where.moved:
            self.start = self.cwd = where.folder
            self.folders = [where.folder]
        else:
            self.start = self.cwd = self.machine.cwd
            self.folders = [os.path.normpath(f) for f in [self.machine.cwd, *self.machine.other_folders] if f]

    # -- MCP

    async def handle(self, message: Any) -> Optional[Dict[str, Any]]:
        """One JSON-RPC message of MCP's streamable HTTP -> its answer; None for a notification."""
        if not isinstance(message, dict):
            return {"jsonrpc": "2.0", "id": None, "error": {"code": -32600, "message": "not a JSON-RPC message"}}
        mid, method = message.get("id"), message.get("method")
        params = dict_of(message.get("params"))
        if mid is None:
            return None
        if method == "initialize":
            result: Dict[str, Any] = {"protocolVersion": params.get("protocolVersion") or PROTOCOL,
                                      "capabilities": {"tools": {"listChanged": False}},
                                      "serverInfo": {"name": SERVER, "version": "1"}}
        elif method == "tools/list":
            result = {"tools": tool_list(self.tools)}
            self.listed = True
        elif method == "tools/call":
            meta = dict_of(params.get("_meta"))
            result = await self.call(str(params.get("name") or ""), params.get("arguments") or {},
                                     meta.get("claudecode/toolUseId"))
        elif method == "ping":
            result = {}
        else:
            return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": f"no method {method}"}}
        return {"jsonrpc": "2.0", "id": mid, "result": result}

    async def call(self, name: str, args: Dict[str, Any], call: Optional[str] = None) -> Dict[str, Any]:
        """A stand-in called -> MCP's result: its text (or an image), an error where it refused."""
        fn = {"Bash": self.bash, "Read": self.read, "Edit": self.edit, "Write": self.write,
              "NotebookEdit": self.notebook_edit, "TaskStop": self.task_stop}.get(name)
        if fn is None:
            return {"content": [{"type": "text", "text": f"No such tool available: {name}"}], "isError": True}
        given, call = (args if isinstance(args, dict) else {}), (call if isinstance(call, str) else None)
        note = ""
        try:
            await self._placed()
            try:
                got = await fn(given, call)
            except Moved as moved:                   # another executor serves it now: the call made again, there
                was = self.cwd if self.cwd != self.start else None
                self._place(moved.where)
                got = await fn(given, call)
                note = f"\nShell cwd was reset to {self.start}" if name == "Bash" and was else ""
        except Refusal as exc:
            return {"content": [{"type": "text", "text": str(exc)}], "isError": True}
        except (ExecutorError, Moved) as exc:
            return {"content": [{"type": "text", "text": f"<tool_use_error>{exc}</tool_use_error>"}], "isError": True}
        if isinstance(got, dict):
            if note and got.get("content") and got["content"][-1].get("type") == "text":
                got["content"][-1]["text"] += note
            return got
        return {"content": [{"type": "text", "text": got + note}], "isError": False}

    async def _call(self, tool: str, call: Optional[str], **args: Any) -> Any:
        """The executor's `tool` -- its own memory's files' served on the home (OwnFiles) --; Moved where its refusal
        says another executor serves the agent now (Where's `again`)."""
        if self.own is not None and self.own.holds(args.get("path")):
            return await asyncio.to_thread(self.own.call, tool, args)
        try:
            return await self.executor.call(tool, {**args, "call": call,
                                                   "at": self.where.at if self.where is not None else None})
        except ExecutorError as exc:
            moved = await self.where.again(self.executor, exc, args) if self.where is not None else None
            if moved is not None:
                raise Moved(moved) from exc
            raise

    def _path(self, given: Any, key: str = "file_path") -> str:
        if not isinstance(given, str) or not given:
            raise Refusal(f"<tool_use_error>InputValidationError: {key} is required</tool_use_error>")
        path = os.path.normpath(given if os.path.isabs(given) else os.path.join(self.cwd, given))
        if self.own is not None and self.own.holds(path):
            return path                              # (its own memory's: on the home, whatever the executor's folder)
        return self.where.there(path) if self.where is not None else path

    # -- Bash, TaskStop

    async def bash(self, a: Dict[str, Any], call: Optional[str]) -> Any:
        command = a.get("command")
        if not isinstance(command, str) or not command.strip():
            raise Refusal("<tool_use_error>InputValidationError: command is required</tool_use_error>")
        if a.get("run_in_background"):
            if self.listed and not isinstance(a.get("waited_on"), bool):
                raise Refusal(MISSING_WAITED_ON)     # (WAITED_ON: told of the field, it says, or is not run)
            return await self._background(command, call)
        wait = max(1, min(int(a.get("timeout") or WAIT), MOST_WAIT))
        marker = f"__lighthouse_cwd_{secrets.token_hex(4)}__"
        wrapped = f"{command}\n__lighthouse_rc=$?; printf '\\n{marker}%s' \"$PWD\"; exit $__lighthouse_rc"
        got = await self._run(call, command=wrapped, shown=command, cwd=self.cwd, env=self.env or None,
                              timeout=wait / 1000)
        output = str(got.get("output") or "")
        if got.get("running"):                       # past its timeout: it runs on, moved to the background
            tid = task_id()
            path = self._task_file(tid)
            self.tasks[tid] = Task(tid, str(got.get("id")), command, path, written=False)
            return (f"Command did not complete within its {max(1, round(wait / 1000))}s timeout and was moved to the "
                    f"background (ID: {tid}). Output is being written to: {path}. {self._later()} It is running now: do "
                    f"not start a second copy while it runs. If it is no longer needed, stop it with TaskStop. To "
                    f"check interim output, use Read on that file path.")
        code = got.get("code")
        note = ""
        if marker in output:
            output, _, ended_in = output.rpartition(marker)
            output = output[:-1] if output.endswith("\n") else output
            ended_in = os.path.normpath(ended_in.strip()) if ended_in.strip() else ""
            if ended_in and not _inside(ended_in, self.folders):
                self.cwd = self.start
                note = f"\nShell cwd was reset to {self.start}"
            elif ended_in and code == 0:
                self.cwd = ended_in
        if got.get("cut"):
            output = f"[{got['cut']} bytes of its output, before what follows, are not kept]\n{output}"
        output = output.rstrip()
        if code not in (0, None):
            text = cut("\n".join(x for x in (f"Exit code {code}", output) if x)) + note
            return {"content": [{"type": "text", "text": text}], "isError": True}
        return (cut(output) + note) if output or note else "(Bash completed with no output)"

    async def _run(self, call: Optional[str], **args: Any) -> Any:
        """The executor's `run`; given Claude Code's call, asked again while the executor's machine is lost (executor.py's
        `again`): the executor answers the command that call started -- running on there meanwhile -- not a second."""
        if not call:
            return await self._call("run", call, **args)
        return await again(lambda: self._call("run", call, **args))

    def _task_file(self, tid: str) -> str:
        return f"{TASKS}/{self.machine.agent}/{tid}.output"

    def _later(self) -> str:
        return ("You will be notified when it completes." if NOTIFIES else
                "You will not be told when it ends here: read its output file to see how it is going, and whether "
                "it ended.")

    async def _background(self, command: str, call: Optional[str]) -> str:
        tid = task_id()
        path = self._task_file(tid)
        folder = os.path.dirname(path)
        wrapped = f"mkdir -p {shlex.quote(folder)} && exec > {shlex.quote(path)} 2>&1 || exit 1\n{command}"
        got = await self._run(call, command=wrapped, shown=command, cwd=self.cwd, env=self.env or None,
                              background=True)
        self.tasks[tid] = Task(tid, str(got.get("id")), command, path, written=True)
        return (f"Command running in background with ID: {tid}. Output is being written to: {path}. {self._later()} "
                f"To check interim output, use Read on that file path.")

    async def task_stop(self, a: Dict[str, Any], call: Optional[str]) -> str:
        tid = a.get("task_id") or a.get("shell_id")
        task = self.tasks.get(tid) if isinstance(tid, str) else None
        if task is None:
            raise Refusal(f"<tool_use_error>No task found with ID: {tid}</tool_use_error>")
        got = await self._call("stop", call, id=task.executor_id)
        task.ended = got.get("code") if isinstance(got, dict) else None
        return json.dumps({"message": f"Successfully stopped task: {task.id} ({task.command})", "task_id": task.id,
                           "task_type": "local_bash", "command": task.command})

    async def ended(self) -> List[Dict[str, Any]]:
        """The hook point for a background command's end (module doc): each command started in the background that
        has ended since it was last asked, {task, code, notification} -- Claude Code's words for it, for whatever
        tells the agent (the platform, from the executor's `executor.ran`). Nothing calls it yet."""
        out = []
        for task in list(self.tasks.values()):
            if task.ended is not None:
                continue
            try:
                got = await self.executor.call("output", {"id": task.executor_id, "after": 0, "wait": 0})
            except ExecutorError:
                continue
            if isinstance(got, dict) and got.get("code") is not None:
                task.ended = int(got["code"])
                status = "completed" if task.ended == 0 else "failed"
                out.append({"task": task.id, "code": task.ended,
                            "notification": task_notification(task.id, task.command, task.output, status, task.ended)})
        return out

    # -- Read

    async def read(self, a: Dict[str, Any], call: Optional[str]) -> Any:
        path = self._path(a.get("file_path"))
        offset = a.get("offset")
        offset = max(1, int(offset)) if isinstance(offset, (int, float)) and offset else 1
        limit = a.get("limit")
        limit = int(limit) if isinstance(limit, (int, float)) and limit and limit > 0 else None
        task = next((t for t in self.tasks.values() if t.output == path and not t.written), None)
        if task is not None:                         # a command moved to the background: what the executor keeps
            got = await self._call("output", call, id=task.executor_id, after=0, wait=0)
            return self._lines(path, str(got.get("output") or ""), offset, limit, a)
        try:
            got = await self._call("read", call, path=path)
        except ExecutorError as exc:
            said = str(exc)
            if "a folder" in said:
                raise Refusal(f"EISDIR: illegal operation on a directory, read '{path}'") from None
            if "no such file" in said or "not a file" in said:
                raise Refusal(missing(self.cwd)) from None
            raise
        sha = str(got.get("sha256") or "")
        ext = os.path.splitext(path)[1].lower()
        if got.get("encoding") == "base64":
            if ext in IMAGES:
                self.seen[path] = sha
                return {"content": [{"type": "image", "data": got.get("content") or "", "mimeType": IMAGES[ext]}],
                        "isError": False}
            raise Refusal(BINARY + (" Use the pages parameter to read a PDF." if ext == ".pdf" else ""))
        text = str(got.get("content") or "")
        self.seen[path] = sha
        if ext == ".ipynb":
            return self._notebook(text, path)
        return self._lines(path, text, offset, limit, a)

    def _lines(self, path: str, text: str, offset: int, limit: Optional[int], a: Dict[str, Any]) -> str:
        if not text:
            return EMPTY
        lines = text.split("\n")
        if offset > len(lines):
            return (f"<system-reminder>Warning: the file exists but is shorter than the provided offset ({offset}). "
                    f"The file has {len(lines)} lines.</system-reminder>")
        picked = lines[offset - 1: offset - 1 + (limit or LINES)]
        shown = numbered(picked, offset)
        tokens = len(shown) // 4
        if tokens > MAX_TOKENS and not a.get("allow_large"):
            raise Refusal(f"File content ({tokens} tokens) exceeds maximum allowed tokens ({MAX_TOKENS}). Use offset "
                          f"and limit parameters to read specific portions of the file, or search for specific content "
                          f"instead of reading the whole file.")
        return shown

    def _notebook(self, text: str, path: str) -> str:
        try:
            nb = json.loads(text)
        except ValueError:
            return numbered(text.split("\n"), 1)
        out = []
        for i, cell in enumerate(nb.get("cells") or []):
            if not isinstance(cell, dict):
                continue
            cid = cell.get("id") or f"cell-{i}"
            source = "".join(cell.get("source") or []) if isinstance(cell.get("source"), list) else str(cell.get("source") or "")
            kind = cell.get("cell_type") or "code"
            parts = [f'<cell id="{cid}">', *([f"<cell_type>{kind}</cell_type>"] if kind != "code" else []), source]
            for o in cell.get("outputs") or []:
                if isinstance(o, dict):
                    t = o.get("text") or (o.get("data") or {}).get("text/plain")
                    if t:
                        parts.append("".join(t) if isinstance(t, list) else str(t))
            parts.append(f'</cell id="{cid}">')
            out.append("\n".join(parts))
        return "\n".join(out) or EMPTY

    # -- Edit, Write, NotebookEdit

    def _changed(self, exc: ExecutorError, path: str) -> None:
        """An executor's refusal of a change, in Claude Code's words."""
        said = str(exc)
        if "changed since it was read" in said or "no file there any more" in said:
            raise Refusal(MODIFIED) from None
        if "there is a file there already" in said:
            raise Refusal(NOT_READ) from None
        if "no such file" in said:
            raise Refusal(missing(self.cwd)) from None
        raise exc

    async def edit(self, a: Dict[str, Any], call: Optional[str]) -> str:
        path = self._path(a.get("file_path"))
        old, new = a.get("old_string"), a.get("new_string")
        if not isinstance(old, str) or not isinstance(new, str):
            raise Refusal("<tool_use_error>InputValidationError: old_string and new_string are required</tool_use_error>")
        if old == new:
            raise Refusal(NO_CHANGE)
        seen = self.seen.get(path)
        if old == "":                                 # a new file, or text put in an empty one
            try:
                got = await self._call("write", call, path=path, content=new, if_sha256=seen or "")
            except ExecutorError as exc:
                if "there is a file there already" in str(exc):
                    raise Refusal("Cannot create new file - file already exists.") from None
                self._changed(exc, path)
                raise
            self.seen[path] = str(got.get("sha256") or "")
            return (f"File created successfully at: {path}" if got.get("created") else
                    f"The file {path} has been updated successfully.")
        if seen is None:
            st = await self._call("stat", call, path=path)
            if not (isinstance(st, dict) and st.get("exists")):
                raise Refusal(missing(self.cwd))
            raise Refusal(NOT_READ)
        try:
            got = await self._call("replace", call, path=path, old=old, new=new, all=bool(a.get("replace_all")),
                                   if_sha256=seen)
        except ExecutorError as exc:
            said = str(exc)
            if "`old` is not in it" in said:
                raise Refusal(f"String to replace not found in file.\nString: {old}") from None
            m = re.search(r"`old` is in it (\d+) times", said)
            if m:
                raise Refusal(f"Found {m.group(1)} matches of the string to replace, but replace_all is false. To "
                              f"replace all occurrences, set replace_all to true. To replace only one occurrence, please "
                              f"provide more context to uniquely identify the instance.\nString: {old}") from None
            self._changed(exc, path)
            raise
        self.seen[path] = str(got.get("sha256") or "")
        return f"The file {path} has been updated successfully."

    async def write(self, a: Dict[str, Any], call: Optional[str]) -> str:
        path = self._path(a.get("file_path"))
        content = a.get("content")
        if not isinstance(content, str):
            raise Refusal("<tool_use_error>InputValidationError: content is required</tool_use_error>")
        try:
            got = await self._call("write", call, path=path, content=content, if_sha256=self.seen.get(path, ""))
        except ExecutorError as exc:
            self._changed(exc, path)
            raise
        self.seen[path] = str(got.get("sha256") or "")
        return (f"File created successfully at: {path}" if got.get("created") else
                f"The file {path} has been updated successfully.")

    async def notebook_edit(self, a: Dict[str, Any], call: Optional[str]) -> str:
        path = self._path(a.get("notebook_path"), "notebook_path")
        seen = self.seen.get(path)
        if seen is None:
            raise Refusal(NOT_READ)
        try:
            got = await self._call("read", call, path=path)
        except ExecutorError as exc:
            self._changed(exc, path)
            raise
        if got.get("sha256") != seen:
            raise Refusal(MODIFIED)
        try:
            nb = json.loads(str(got.get("content") or ""))
        except ValueError:
            raise Refusal("Notebook is not valid JSON.") from None
        cells = nb.setdefault("cells", [])
        mode = a.get("edit_mode") or "replace"
        cid, source = a.get("cell_id"), str(a.get("new_source") or "")
        at = next((i for i, c in enumerate(cells) if isinstance(c, dict) and (c.get("id") == cid or f"cell-{i}" == cid)),
                  None) if cid else None
        if cid and at is None:
            raise Refusal(f'Cell with ID "{cid}" not found in notebook.')
        lines = source.splitlines(keepends=True)
        if mode == "insert":
            kind = a.get("cell_type")
            if kind not in ("code", "markdown"):
                raise Refusal("cell_type is required when using edit_mode=insert.")
            new_id = secrets.token_hex(4)
            cell: Dict[str, Any] = {"cell_type": kind, "id": new_id, "metadata": {}, "source": lines}
            if kind == "code":
                cell.update(execution_count=None, outputs=[])
            cells.insert(0 if at is None else at + 1, cell)
            said = f"Inserted cell {new_id} with {source}"
        elif mode == "delete":
            if at is None:
                raise Refusal("cell_id is required for delete.")
            cells.pop(at)
            said = f"Deleted cell {cid}"
        else:
            if at is None:
                raise Refusal("cell_id is required for replace.")
            cells[at]["source"] = lines
            if a.get("cell_type"):
                cells[at]["cell_type"] = a["cell_type"]
            if cells[at].get("cell_type") == "code":
                cells[at].update(execution_count=None, outputs=[])
            said = f"Updated cell {cid} with {source}"
        try:
            wrote = await self._call("write", call, path=path, content=json.dumps(nb, indent=1, ensure_ascii=False) + "\n",
                                     if_sha256=seen)
        except ExecutorError as exc:
            self._changed(exc, path)
            raise
        self.seen[path] = str(wrote.get("sha256") or "")
        return said


# ---------------------------------------------------------------- capture: its own tools, from its requests


class _Stub(http.server.BaseHTTPRequestHandler):
    """The Messages API as the capture's Claude Code sees it: each request's body kept, every one answered 400."""
    kept: List[Dict[str, Any]] = []

    def do_POST(self):  # noqa: N802 - http.server's
        size = int(self.headers.get("content-length") or 0)
        try:
            body = json.loads(self.rfile.read(size) or b"{}")
        except ValueError:
            body = None
        if isinstance(body, dict):
            type(self).kept.append(body)
        out = json.dumps({"type": "error", "error": {"type": "invalid_request_error", "message": "capture only"}})
        self.send_response(400)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(out)))
        self.end_headers()
        self.wfile.write(out.encode())

    def do_GET(self):  # noqa: N802
        self.send_response(404)
        self.end_headers()

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002 - http.server's name
        pass


def _requests(command: List[str], search: bool) -> List[Dict[str, Any]]:
    """The requests Claude Code (`command`) makes of a stub for one message, `-p`, no session kept, in an empty folder,
    its tool search on (`search`) or off (every tool sent whole); its environment only what it needs."""
    _Stub.kept = []
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Stub)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    env = {k: v for k, v in os.environ.items() if k in ("HOME", "USER", "LOGNAME", "PATH", "LANG", "SHELL", "TMPDIR")}
    env.update(ANTHROPIC_BASE_URL=f"http://127.0.0.1:{server.server_address[1]}", TERM="dumb",
               ENABLE_TOOL_SEARCH="true" if search else "false", CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC="1")
    try:
        with tempfile.TemporaryDirectory(prefix="claude-tools-") as folder:
            subprocess.run([*command, "-p", "hi", "--no-session-persistence", "--strict-mcp-config", "--max-turns", "1"],
                           cwd=folder, env=env, capture_output=True, timeout=120, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError):
        pass
    finally:
        server.shutdown()
        server.server_close()
    return list(_Stub.kept)


def capture(command: List[str]) -> Tuple[Optional[str], Dict[str, Any]]:
    """(the version of the Claude Code `command` runs, its tools as machine_tools.json keeps them): asked of it twice
    (its tool search off: every tool whole; on: the tools it adds for that), no model called (module doc)."""
    version = installed_version(command)
    builtin: List[str] = []
    tools: Dict[str, Any] = {}
    for search in (False, True):
        for body in _requests(command, search):
            for t in body.get("tools") or []:
                name = t.get("name") if isinstance(t, dict) else None
                if not isinstance(name, str) or name.startswith("mcp__") or t.get("type") not in (None, "custom"):
                    continue
                if "Placeholder" in name:
                    continue
                if name not in builtin:
                    builtin.append(name)
                if name in MACHINE_TOOLS and "input_schema" in t and name not in tools:
                    tools[name] = {"description": t.get("description") or "", "input_schema": t["input_schema"]}
    return version, {"builtin": sorted(builtin), "tools": {k: tools[k] for k in sorted(tools)}}


def main(argv: Optional[List[str]] = None) -> int:
    import argparse
    ap = argparse.ArgumentParser(prog=f"python -m {__name__}",
                                 description="Claude Code's own machine tools, as its requests carry them")
    sub = ap.add_subparsers(dest="what", required=True)
    c = sub.add_parser("capture", help="ask the installed Claude Code for them (no model is called)")
    c.add_argument("--command", default="claude", help="the Claude Code to ask (default: claude)")
    c.add_argument("--write", action="store_true", help=f"keep them in {TOOLS_FILE}, under its version")
    a = ap.parse_args(argv)
    version, got = capture(shlex.split(a.command))
    if not version or not got["tools"]:
        print(f"nothing captured (version {version}, {len(got['builtin'])} built-in tools)", file=sys.stderr)
        return 1
    missing_ = [n for n in STAND_INS if n not in got["tools"]]
    print(f"Claude Code {version}: {len(got['builtin'])} built-in tools; machine tools {', '.join(got['tools'])}"
          + (f"; NOT FOUND: {', '.join(missing_)}" if missing_ else ""), file=sys.stderr)
    if a.write:
        data = captured()
        data[version] = got
        with open(TOOLS_FILE, "w", encoding="utf-8") as fh:
            json.dump({k: data[k] for k in sorted(data, key=_version_key)}, fh, indent=1, ensure_ascii=False)
            fh.write("\n")
        print(f"kept in {TOOLS_FILE}", file=sys.stderr)
    else:
        print(json.dumps({version: got}, indent=1, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
