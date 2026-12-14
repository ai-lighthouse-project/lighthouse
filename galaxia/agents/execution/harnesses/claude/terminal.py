"""Claude's terminal (DESIGN.md, "Step 20c": its plugin's `terminal` part): its screen and keys: its box, menus,
permission prompts, answers, its rename command, headless. Moved from its facts.py."""

import json
import re
from typing import List, Optional
from ..base import (Action, AnswerError, Box, Call, CallKind, Fact, Facts, Follower, Harness, Kind, Part, RenameError,
                   SaveError, Shape, ToolCall, ToolResult, TrustError, ask_arg, one_line, other_view, output_of, picked,
                   seconds, tool_title, typed_in)
from ..base import AT_DENY, menu_of, permission_choice, rule
from ..base import TerminalBase


#: Answering them in its terminal (`answer_keys`), its dialogs as 2.1.310 shows them. A QUESTION
#: (AskUserQuestion), its options numbered as the call has them:
#:
#:     one option of a question       its number: picked, and on to the next question
#:     the reader's own words         the number after the options' ("Type something."), the words, Enter
#:     options of a multiSelect one   each one's number (ticked), then Tab: on to the next question
#:     then, after several questions  "1": the review's "Submit answers" -- after a lone multiSelect one too;
#:                                    a lone question of one option is answered by its key
#:
#: and it tells the model `"<question>"="<answer>"` for each, the options' labels joined by ", ". A PLAN
#: (ExitPlanMode): its own choices, which the call says nothing of -- 1 "Yes, and use auto mode", 2 "Yes,
#: manually approve edits", 3 "Tell Claude what to change" (the words, then Enter).
PLAN_KEYS = {"auto": "1", "manual": "2", "change": "3"}


PLAN_APPROVED = "User has approved your plan"         # its result, once a plan is approved


def _rule(line: str) -> bool:
    """A row of its screen that is one of its message box's rules: "─" across it, a label in it or not. A label goes at
    its start, its middle or its end and may be as long as the row leaves room for -- the session's name once it has one
    ("──────── Fix the parser tests ─"), "─── History 9/9 ───" -- with a "─" kept at each end (its `borderText`)."""
    line = line.strip()
    return len(line) >= 20 and line[0] == "─" and line[-1] == "─"


#: Its permission dialog (2.1.319): a head ("Bash command"), what the call is and why it asks, "Do you want to
#: proceed?" (or its like: "Do you want to make this edit to a.py?"), then its options -- "1. Yes" first, perhaps
#: "always allow ..." and "switch to auto mode" (not in auto mode), "No" last -- and its keys under them (DIALOG_FOOT). "1"
#: picks Yes at once. Up and Down move one option; Enter on No denies, and interrupts the turn (its record says so);
#: Tab on No opens a line for why not ("No, <why>"), which Enter sends the model, the turn going on. An ask that wants
#: a person's no (`defaultToNo`) opens on No, not on Yes.
YES_KEY, UP_KEY, DOWN_KEY, WHY_KEY, ENTER_KEY = "1", "\x1b[A", "\x1b[B", "\t", "\r"


TO_NO = UP_KEY                           # from Yes, as it first shows: Up wraps round to No, the last


OPTION_ROW = re.compile(r"^\s*(❯\s*)?(\d+)\.\s+(.*?)\s*$")


#: The key a permission dialog's keys row names under its options, which it writes in lower case from 2.1.347: "Esc to
#: cancel · Tab to amend" (2.1.319), "tab to amend · ctrl+x r to report unwanted prompt · esc to cancel" (2.1.347). A
#: question's row names it too, after "Enter to select" ("Enter to select · ↑/↓ to navigate · Esc to cancel"), as a
#: menu's does after "Enter to confirm" (MENU_FOOT): no permission's (`dialog_foot`).
DIALOG_FOOT = "esc to cancel"


def dialog_foot(line: str) -> bool:
    """Whether a screen's row is a permission dialog's keys row (DIALOG_FOOT's notes), in either case: one of the keys
    it names, between its "·", is "esc to cancel", and none "enter to ..." (a question's, a menu's)."""
    keys = [k.strip().lower() for k in line.split("·")]
    return DIALOG_FOOT in keys and not any(k.startswith("enter to") for k in keys)


#: A menu it shows as it starts (2.1.326), before its message box: "Accessing workspace:" (a folder it does not trust
#: yet), "New MCP server found in this project", a settings file it can't read ("Settings Error"), "Make auto mode your
#: default?": its options unnumbered, "❯" before the one the cursor is on, "Enter to confirm · Esc to cancel" under
#: them ("enter to confirm · esc to cancel" from 2.1.347). Esc there quits it, at its folder's trust (and Enter on "No,
#: exit" too).
MENU_MARK = "❯"


MENU_FOOT = re.compile(r"^Enter to \w+ · Esc to \w+", re.IGNORECASE)


DASHED = re.compile(r"^\s*╌{8,}\s*$")


#: The row it puts under a dialog's options where its screen is too short for all it shows ("↑ 2 more lines"): no
#: option's.
MORE_ROWS = re.compile(r"^\s*[↑↓] \d+ more lines?\s*$")


def permission_dialog_keys(choice: dict, shown: Optional[dict] = None) -> List[str]:
    """The keys that answer its permission dialog with `choice` ({"allow": bool, "text": why not}), as its screen shows
    it (`shown`: permission_shown's): "1" (Yes, its first option); for No, the cursor moved from where it is to No,
    AT_DENY, then Enter -- or Tab, the words and Enter (No, with why). Not shown: as it first shows, the cursor on Yes
    (Up wraps round to No)."""
    allow, why = permission_choice(choice)
    if shown is not None and (not shown.get("options") or shown.get("deny") is None):
        raise AnswerError("its terminal doesn't show a dialog to answer: answer it there")
    if allow:
        if shown is not None and not shown["options"][0].startswith("Yes"):
            raise AnswerError(f"its dialog's first option is {shown['options'][0]!r}, not Yes: answer it in the terminal")
        return [YES_KEY]
    if shown is None:
        moves = [TO_NO]
    else:
        gap = shown["deny"] - shown["cursor"]
        moves = [DOWN_KEY] * gap if gap > 0 else [UP_KEY] * -gap
    return [*moves, AT_DENY, WHY_KEY, why, ENTER_KEY] if why else [*moves, AT_DENY, ENTER_KEY]


def permission_shown(lines: List[str]) -> Optional[dict]:
    """Its permission dialog as a screen's rows show it (the last one in them): its options, numbered from 1 in rows
    one under the other -- an option's label that wraps goes on in the rows under it -- the first "Yes", one "No",
    its keys row under them (`dialog_foot`); the question in the row above them; its head the first row after the rule ("───")
    above that, and what it shows between them, its dashed rules left out. None where the rows show none."""
    for end in range(len(lines) - 1, -1, -1):
        if not dialog_foot(lines[end]):
            continue
        r = end - 1
        while r >= 0 and not lines[r].strip():
            r -= 1
        first = None
        while r >= 0 and lines[r].strip():           # up to the row of its first option
            m = OPTION_ROW.match(lines[r])
            if m is not None and m.group(2) == "1":
                first = r
                break
            r -= 1
        if first is None:
            continue
        options: List[str] = []
        cursor = 0
        for row in lines[first:end]:
            if not row.strip() or MORE_ROWS.match(row):
                continue
            m = OPTION_ROW.match(row)
            if m is not None and int(m.group(2)) == len(options) + 1:
                options.append(m.group(3))
                cursor = len(options) - 1 if m.group(1) else cursor
            else:
                options[-1] = f"{options[-1]} {row.strip()}"
        deny = next((i for i, o in enumerate(options) if o == "No" or o.startswith(("No,", "No "))), None)
        if len(options) < 2 or not options[0].startswith("Yes") or deny is None:
            continue
        q = first - 1
        while q >= 0 and not lines[q].strip():
            q -= 1
        if q < 0:
            continue
        top = q - 1
        while top >= 0 and not rule(lines[top]):
            top -= 1
        said = [x.strip() for x in lines[top + 1:q] if x.strip() and not DASHED.match(x)]
        return {"title": said[0] if said else "", "question": lines[q].strip(), "lines": said[1:], "options": options,
                "cursor": cursor, "deny": deny}
    return None


class ClaudeTerminal(TerminalBase):
    """Claude's terminal part (its harness class's members of it)."""

    def rename_command(self, name: str) -> Optional[str]:
        """Its own `/rename` (also `/name`), which it runs at once, even mid-turn: the name in its prompt box and its
        terminal's title, and kept in its record."""
        name = " ".join((name or "").split())
        return f"/rename {name}" if name else None

    def headless_message(self, text: str) -> str:
        return json.dumps({"type": "user", "message": {"role": "user", "content": text}}) + "\n"

    def headless_driver(self, session: str, resume: bool = False, model: Optional[str] = None,
                        permission_mode: Optional[str] = None, cwd: Optional[str] = None):
        """Its stream-json control protocol (driver.py's StreamDriver), for a run with its DRIVER_ARGS."""
        from .driver import StreamDriver
        return StreamDriver(self)

    def headless_event(self, event: dict) -> Optional[dict]:
        """Its `result` line: the turn's end, an error unless it says success."""
        if not isinstance(event, dict) or event.get("type") != "result":
            return None
        ok = event.get("subtype") == "success" and not event.get("is_error")
        return {"ended": True, "error": None if ok else str(event.get("result") or event.get("subtype") or "the turn failed")[:2000]}

    def box(self, screen) -> Optional[str]:
        """Its message box: a prompt row ("❯", or "!" in its shell mode) and the rows of what is typed, between two
        full-width rules (the upper one may carry a label: "─── History 9/9 ───", the session's name), the cursor shown in it while it has
        the keys. A dialog (/mcp, /model), a menu, a question, a permission it asks, takes the box's place and hides the
        cursor; so does its folder-trust prompt."""
        if not screen.cursor_shown:
            return Box.AWAY
        lines = screen.lines()
        top = next((r for r in range(screen.y - 1, -1, -1) if _rule(lines[r])), None)
        bottom = next((r for r in range(screen.y + 1, len(lines)) if _rule(lines[r])), None)
        if top is None or bottom is None or _rule(lines[screen.y]):
            return Box.AWAY
        first = lines[top + 1]
        if first.startswith("!"):                        # its shell mode: the message would run as a command
            return Box.HOLDS
        if not first.startswith("❯"):
            return Box.AWAY
        return Box.HOLDS if typed_in(screen, top + 1, bottom - 1, 1).strip() else Box.EMPTY

    def answer_keys(self, ask: dict, choice: dict) -> List[str]:
        """Its dialogs' keys (PLAN_KEYS' notes)."""
        if ask.get("kind") == "plan":
            how = choice.get("plan")
            if how not in PLAN_KEYS:
                raise AnswerError("approve the plan (auto or manual) or say what to change")
            return [PLAN_KEYS[how]] if how != "change" else [PLAN_KEYS[how], one_line(choice.get("text")), "\r"]
        got = picked(ask, choice)
        out: List[str] = []
        for p in got:
            if p["text"] is not None:
                out += [str(p["count"] + 1), p["text"].strip(), "\r"]
            elif p["multi"]:
                out += [str(i + 1) for i in p["places"]] + ["\t"]
            else:
                out.append(str(p["places"][0] + 1))
        if len(got) > 1 or got[0]["multi"]:
            out.append("1")
        return out

    def answer_expected(self, ask: dict, choice: dict) -> List[str]:
        if ask.get("kind") == "plan":
            return [one_line(choice.get("text"))] if choice.get("plan") == "change" else [PLAN_APPROVED]
        return [f'"{p["question"]}"="{p["text"].strip() if p["text"] is not None else ", ".join(p["labels"])}"'
                for p in picked(ask, choice)]

    def answer_summary(self, ask: dict, choice: dict) -> str:
        if ask.get("kind") == "plan":
            return {"auto": "Approved, with auto mode", "manual": "Approved, edits approved by hand"}.get(
                choice.get("plan"), f"Change: {(choice.get('text') or '').strip()}")
        return super().answer_summary(ask, choice)

    def permission_keys(self, choice: dict, shown: Optional[dict] = None) -> List[str]:
        """Its permission dialog's keys (permission_dialog_keys)."""
        return permission_dialog_keys(choice, shown)

    def permission_shown(self, screen) -> Optional[dict]:
        """Its permission dialog, as its screen shows it (permission_shown): a dialog has the keys, its cursor hidden."""
        return None if screen.cursor_shown else permission_shown(screen.lines())

    def menu_shown(self, screen) -> Optional[dict]:
        """A menu it shows as it starts (MENU_FOOT's notes), its cursor hidden."""
        return None if screen.cursor_shown else menu_of(screen.lines(), MENU_MARK, MENU_FOOT)
