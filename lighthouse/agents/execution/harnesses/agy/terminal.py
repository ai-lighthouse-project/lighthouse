"""Agy's terminal (DESIGN.md, "Step 20c": its plugin's `terminal` part): its screen and keys: its box, menus, permission
prompts, answers, its rename command, headless. Moved from its facts.py."""

import re
from typing import List, Optional
from ..base import (Action, AnswerError, Box, Call, CallKind, Fact, Facts, Follower, Harness, Kind, Part, RenameError,
                   Shape, ToolCall, ToolResult, ask_arg, menu_of, other_view, output_of, picked, rule, typed_in)
from ..base import TerminalBase


#: Its question dialog's keys.
DOWN, NEXT, ENTER, TOGGLE = "\x1b[B", "\x1b[C", "\r", " "


#: A menu it shows as it starts (1.5.8), before its message box: "Accessing workspace:" ... "Do you trust the contents
#: of this project?" (a folder it was not given with `--add-dir`, nor trusted before: "Yes, I trust this folder", "No,
#: exit"), and, not signed in on its Gemini API route, "Select login method:" (1. "Google OAuth", 2. "Use a Google
#: Cloud project"): ">" before the option the cursor is on, "↑/↓ Navigate · enter Confirm" (or "Select") under them.
MENU_MARK = ">"


MENU_FOOT = re.compile(r"^↑/↓ Navigate · enter \w+")


class AgyTerminal(TerminalBase):
    """Agy's terminal part (its harness class's members of it)."""

    # ---- its name, its terminal, its options

    def rename_command(self, name: str) -> Optional[str]:
        """`/rename <name>`: agy takes the name on the same line."""
        name = " ".join(str(name or "").split())
        return f"/rename {name}" if name else None

    def box(self, screen) -> Optional[str]:
        """Its message box: a prompt row (">") and the rows of what is typed, between two full-width rules, the cursor
        shown in it while it has the keys. A dialog (a question, a permission it asks, its folder-trust prompt) takes
        the box's place and hides the cursor."""
        if not screen.cursor_shown:
            return Box.AWAY
        lines = screen.lines()
        top = next((r for r in range(screen.y - 1, -1, -1) if rule(lines[r])), None)
        bottom = next((r for r in range(screen.y + 1, len(lines)) if rule(lines[r])), None)
        if top is None or bottom is None or rule(lines[screen.y]):
            return Box.AWAY
        if not lines[top + 1].startswith(">"):
            return Box.AWAY
        return Box.HOLDS if typed_in(screen, top + 1, bottom - 1, 1).strip() else Box.EMPTY

    def menu_shown(self, screen) -> Optional[dict]:
        """A menu it shows as it starts (MENU_FOOT's notes), its cursor hidden."""
        return None if screen.cursor_shown else menu_of(screen.lines(), MENU_MARK, MENU_FOOT)

    def answer_keys(self, ask: dict, choice: dict) -> List[str]:
        """Its question dialog, a question at a time, each starting on its first option: an option picked by moving
        down to it and Enter (which goes on to the next question, or sends them all); several, each toggled with
        Space, then "→" to the next question (Enter on the last sends them all); the reader's own words, its
        "Write-in..." (after the options) opened with Enter, typed and Enter."""
        if ask.get("kind") != "question":
            raise AnswerError("agy asks only questions")
        out: List[str] = []
        chosen = picked(ask, choice)
        for i, p in enumerate(chosen):
            last = i == len(chosen) - 1
            if p["text"] is not None:
                out += [DOWN] * p["count"] + [ENTER, p["text"].strip(), ENTER]
            elif p["multi"]:
                at = 0
                for k in p["places"]:
                    out += [DOWN] * (k - at) + [TOGGLE]
                    at = k
                out.append(ENTER if last else NEXT)
            else:
                out += [DOWN] * p["places"][0] + [ENTER]
        return out

    def answer_expected(self, ask: dict, choice: dict) -> List[str]:
        """In its result: "A<n>: " and the answer, each question's."""
        return [f"A{i + 1}: {p['text'].strip() if p['text'] is not None else ', '.join(p['labels'])}"
                for i, p in enumerate(picked(ask, choice))]
