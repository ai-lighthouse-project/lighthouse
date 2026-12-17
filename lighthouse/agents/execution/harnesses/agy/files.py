"""Agy's files (DESIGN.md, "Step 20c": its plugin's `files` part): its tools that edit files, its own folders, the edit
guard's paths. Moved from its facts.py."""

import os
from typing import Dict, List, Optional
from ..base import (Action, AnswerError, Box, Call, CallKind, Fact, Facts, Follower, Harness, Kind, Part, RenameError,
                   Shape, ToolCall, ToolResult, ask_arg, menu_of, other_view, output_of, picked, rule, typed_in)
from ..base import FilesBase


#: Its tools (1.4.12's twelve): each one's action, and the input key that names the file it works on.
TOOLS = {"read_file": (Action.READ, "Path"), "write_file": (Action.EDIT, "Path"), "edit_file": (Action.EDIT, "Path"),
         "run_command": (Action.SHELL, None), "search_web": (Action.WEB, None),
         "invoke_subagent": (Action.DELEGATE, None), "define_subagent": (Action.DELEGATE, None),
         "manage_subagents": (Action.DELEGATE, None), "send_message": (Action.DELEGATE, None),
         "manage_task": (Action.TASK, None), "schedule": (Action.TASK, None), "ask_question": (Action.ASK, None)}


def data_dir(env: Optional[Dict[str, str]] = None) -> str:
    """agy's data folder: ~/.gemini/antigravity-cli, of `env`'s HOME (else this process's)."""
    home = (env or {}).get("HOME") or os.path.expanduser("~")
    return os.path.join(home, ".gemini", "antigravity-cli")


class AgyFiles(FilesBase):
    """Agy's files part (its harness class's members of it)."""

    edit_tools = {n: key for n, (action, key) in TOOLS.items() if action == Action.EDIT and key}

    def own_folders(self, env: Optional[Dict[str, str]] = None) -> List[str]:
        """Its data folder (`data_dir`): its conversations, their names."""
        return [os.path.abspath(data_dir(env))]
