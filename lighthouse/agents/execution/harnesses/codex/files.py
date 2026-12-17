"""Codex's files (DESIGN.md, "Step 20c": its plugin's `files` part): its tools that edit files, its own folders, the
edit guard's paths. Moved from its facts.py."""

import os
from typing import Dict, List, Optional
from ..base import (Action, AnswerError, Box, Call, CallKind, Fact, Facts, Follower, Harness, Kind, Part, RenameError,
                   Shape, ToolCall, ToolResult, ask_arg, menu_of, one_line, other_view, output_of, picked, seconds,
                   typed_in)
from ..base import FilesBase


class CodexFiles(FilesBase):
    """Codex's files part (its harness class's members of it)."""

    def own_folders(self, env: Optional[Dict[str, str]] = None) -> List[str]:
        """Its folder: CODEX_HOME, and ~/.codex."""
        env = os.environ if env is None else env
        return sorted({os.path.abspath(os.path.expanduser(env.get("CODEX_HOME") or "~/.codex")),
                       os.path.abspath(os.path.expanduser("~/.codex"))})
