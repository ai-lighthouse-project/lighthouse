"""Agy's info (DESIGN.md, "Step 20c": its plugin's `info` part): what it is and can do. Moved from its facts.py."""

from ..base import (Action, AnswerError, Box, Call, CallKind, Fact, Facts, Follower, Harness, Kind, Part, RenameError,
                   Shape, ToolCall, ToolResult, ask_arg, menu_of, other_view, output_of, picked, rule, typed_in)
from ..base import InfoBase


class AgyInfo(InfoBase):
    """Agy's info part (its harness class's members of it)."""

    name = "antigravity"
    label = "Antigravity"
    picks_session_id = True          # its conversation's id, which it picks
