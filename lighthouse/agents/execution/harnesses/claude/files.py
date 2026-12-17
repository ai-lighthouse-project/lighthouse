"""Claude's files (DESIGN.md, "Step 20c": its plugin's `files` part): its tools that edit files, its own folders, the
edit guard's paths. Moved from its facts.py."""

import json
import os
import re
import subprocess
from typing import Dict, List, Optional
from ..base import (Action, AnswerError, Box, Call, CallKind, Fact, Facts, Follower, Harness, Kind, Part, RenameError,
                   SaveError, Shape, ToolCall, ToolResult, TrustError, ask_arg, one_line, other_view, output_of, picked,
                   seconds, tool_title, typed_in)
from ..base import AT_DENY, menu_of, permission_choice, rule
from ..base import FilesBase


# ---------------------------------------------------------------- its tools

#: Each tool's action, and the input key that names the file it works on (None: none).
TOOLS = {"Read": (Action.READ, "file_path"), "NotebookRead": (Action.READ, "notebook_path"),
         "Edit": (Action.EDIT, "file_path"), "MultiEdit": (Action.EDIT, "file_path"),
         "Write": (Action.EDIT, "file_path"), "NotebookEdit": (Action.EDIT, "notebook_path"),
         "Bash": (Action.SHELL, None), "BashOutput": (Action.TASK, None), "KillShell": (Action.TASK, None),
         "Grep": (Action.SEARCH, "path"), "Glob": (Action.SEARCH, "path"), "LS": (Action.SEARCH, "path"),
         "WebSearch": (Action.WEB, None), "WebFetch": (Action.WEB, None),
         "Skill": (Action.SKILL, None), "Agent": (Action.DELEGATE, None), "Task": (Action.DELEGATE, None),
         "SendMessage": (Action.DELEGATE, None), "Workflow": (Action.DELEGATE, None),
         "AskUserQuestion": (Action.ASK, None), "ExitPlanMode": (Action.ASK, None),
         "Monitor": (Action.TASK, None), "TaskStop": (Action.TASK, None), "TaskOutput": (Action.TASK, None),
         "ScheduleWakeup": (Action.TASK, None), "Artifact": (Action.PUBLISH, None)}


#: The MCP server of its machine tools' stand-ins, when an executor runs them (machine.py): the model calls
#: mcp__<STAND_IN_SERVER>__Bash, ..., which are its own tools for whatever reads its calls (`own_tool`).
STAND_IN_SERVER = "machine"
STAND_INS = ("Bash", "Read", "Edit", "Write", "NotebookEdit", "TaskStop")


def own_tool(name: str) -> str:
    """The tool a call of `name` is, as its own: a stand-in's (mcp__machine__Bash) its own tool's name (Bash), any
    other name as it is."""
    prefix = f"mcp__{STAND_IN_SERVER}__"
    if isinstance(name, str) and name.startswith(prefix) and name[len(prefix):] in STAND_INS:
        return name[len(prefix):]
    return name


def config_dir(env: Optional[Dict[str, str]] = None) -> str:
    """Its own folder: CLAUDE_CONFIG_DIR, else ~/.claude (of `env`, else this process's environment)."""
    env = os.environ if env is None else env
    return os.path.abspath(os.path.expanduser(env.get("CLAUDE_CONFIG_DIR") or "~/.claude"))


def _key(directory: str) -> str:
    """A directory's key among its projects/ (record.py's `project_key`)."""
    return re.sub(r"[^A-Za-z0-9]", "-", os.path.realpath(directory))


def _main_checkout(cwd: str) -> Optional[str]:
    """The git checkout `cwd` is in, its main one where `cwd` is in a worktree of it; None outside git (or no git)."""
    try:
        got = subprocess.run(["git", "-C", cwd, "rev-parse", "--path-format=absolute", "--git-common-dir"],
                             capture_output=True, text=True, timeout=5)
    except (OSError, subprocess.SubprocessError):
        return None
    common = got.stdout.strip()
    if got.returncode != 0 or not common or os.path.basename(os.path.normpath(common)) != ".git":
        return None                                  # (not in git, or a bare repository's: no checkout)
    return os.path.dirname(os.path.normpath(common))


def memory_folders(cwd: str, env: Optional[Dict[str, str]] = None) -> List[str]:
    """Its automatic memory's folders for a session started in `cwd`, as Claude Code (2.1.337) picks them -- the folder
    its user settings name (`autoMemoryDirectory`), else <its folder>/projects/<key>/memory, the key its git
    checkout's (a worktree's main one's), else `cwd`'s -- and the one keyed by `cwd` itself, which it lets its tools
    write too. Each real, each once."""
    own = config_dir(env)
    out: List[str] = []
    try:
        with open(os.path.join(own, "settings.json"), encoding="utf-8") as fh:
            named = json.load(fh).get("autoMemoryDirectory")
    except (OSError, ValueError, AttributeError):
        named = None
    if isinstance(named, str) and named.strip():
        named = os.path.expanduser(named.strip())
        if os.path.isabs(named):
            out.append(named)
    if cwd:
        out += [os.path.join(own, "projects", _key(base), "memory") for base in (_main_checkout(cwd) or cwd, cwd)]
    real: List[str] = []
    for f in out:
        f = os.path.realpath(f)
        if f not in real:
            real.append(f)
    return real


class ClaudeFiles(FilesBase):
    """Claude's files part (its harness class's members of it)."""

    edit_tools = {**{n: key for n, (action, key) in TOOLS.items() if action == Action.EDIT and key},
                  **{f"mcp__{STAND_IN_SERVER}__{n}": TOOLS[n][1] for n in STAND_INS if TOOLS[n][0] == Action.EDIT}}

    def own_folders(self, env: Optional[Dict[str, str]] = None) -> List[str]:
        """Its folder (CLAUDE_CONFIG_DIR, and ~/.claude) and its settings file, ~/.claude.json."""
        return sorted({config_dir(env), os.path.abspath(os.path.expanduser("~/.claude")),
                       os.path.abspath(os.path.expanduser("~/.claude.json"))})

    def guard_path(self, given) -> Optional[str]:
        """Its hook's input: the call's `tool_input`, its `file_path` (a notebook's `notebook_path`)."""
        inp = (given or {}).get("tool_input") if isinstance(given, dict) else None
        inp = inp if isinstance(inp, dict) else {}
        return inp.get("file_path") or inp.get("notebook_path") or None

    def guard_refusal(self, why: str) -> str:
        """Its hook's answer that denies the call, with why."""
        return json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                                  "permissionDecisionReason": why}})
