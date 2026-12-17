"""Claude's info (DESIGN.md, "Step 20c": its plugin's `info` part): what it is and can do. Moved from its facts.py."""

from ..base import (Action, AnswerError, Box, Call, CallKind, Fact, Facts, Follower, Harness, Kind, Part, RenameError,
                   SaveError, Shape, ToolCall, ToolResult, TrustError, ask_arg, one_line, other_view, output_of, picked,
                   seconds, tool_title, typed_in)
from ..base import AT_DENY, menu_of, permission_choice, rule
from ..base import InfoBase


class ClaudeInfo(InfoBase):
    """Claude's info part (its harness class's members of it)."""

    name = "claude"
    switch_targets = ("codex",)
    label = "Claude Code"
    esc_takes_back = True            # stopped before its answer came, the message is back in its box
    queue_ends_with_process = True   # its queue is in memory: what it held as its process ended is never sent
    asks_shown_again = False         # resumed, it keeps no call left unanswered (2.1.319): no dialog, its box empty
    ask_says = {"plan_verb": "approve", "own_answer": "Or type your own answer",       # its plan dialog's choices (PLAN_KEYS)
                "plan_choices": [{"id": "manual", "label": "Approve, I'll approve edits",
                                  "title": "Claude Code's “Yes, manually approve edits”", "primary": False},
                                 {"id": "auto", "label": "Approve, auto mode", "title": "Claude Code's “Yes, and use auto mode”",
                                  "primary": True}],
                "plan_change": {"label": "Or tell Claude what to change", "title": None}}
    stopped_says = {"lead": "⎿", "interrupted": "Interrupted · What should Claude do instead?",
                    "error": "API Error", "error_status": "API Error: {status}"}
    headless = "session"             # `-p` with stream-json: one process, driven by its control protocol (StreamDriver)
    memory_folder = r"/\.claude/projects/([^/]+)/memory"   # <config>/projects/<the directory's key>/memory
    saves = {"agents": {"where": "every Codex and Claude Code session there reads it, in full, at its start",
                        "user": "an AGENTS.md is a directory's: save it to one"},
             "skill": {"where": "Claude Code sessions there can use it: by its description, or as /name", "user": True},
             "memory": {"where": "your Claude Code sessions there see each memory's line, and read it when it matters",
                        "user": "Claude Code keeps memories per directory: save them to a directory"}}
