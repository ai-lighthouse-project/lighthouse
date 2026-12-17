"""Codex's terminal (DESIGN.md, "Step 20c": its plugin's `terminal` part): its screen and keys: its box, menus,
permission prompts, answers, its rename command, headless. Moved from its facts.py."""

import json
import re
from typing import List, Optional
from ..base import (Action, AnswerError, Box, Call, CallKind, Fact, Facts, Follower, Harness, Kind, Part, RenameError,
                   Shape, ToolCall, ToolResult, ask_arg, menu_of, one_line, other_view, output_of, picked, seconds,
                   typed_in)
from ..base import TerminalBase, rule


#: Answering what it asks in its terminal (`answer_keys`), its keys as 0.164 takes them -- in three ways:
#:
#:     a question (request_user_input, Plan mode's; its turn waits): a dialog, one question at a time
#:         an option                  its number: picked, and on to the next question -- after the last, all sent
#:         the reader's own words     Down to "None of the above" (the one after the options), Tab (a note), the
#:                                    words, Enter
#:       and it tells the model {"answers": {<id>: {"answers": [label, "user_note: <words>"]}}}
#:     a question asked as the turn goes on (request_user_input_async): Shift+Left from the prompt opens it
#:         an option                  its number (it only moves there), Enter
#:         the reader's own words     the number after the options' ("Other"), the words (in its place), Enter
#:       and it sends the replies as the user's next message: [{"answer", "question", "questionItemId"}]
#:     a plan its turn proposed (its <proposed_plan>), once the turn is over: "Implement this plan?"
#:         "implement"                1 "Yes, implement this plan": Default mode, and "Implement the plan." sent
#:         "change"                   3 "No, stay in Plan mode", then the words and Enter, as a message in Plan mode
#:       (2 "Yes, clear context and implement" starts another thread: left to the terminal)
PLAN_KEYS = {"implement": "1", "change": "3"}


IMPLEMENT = "Implement the plan."


NOTE = "user_note: "


DOWN, OPEN_ASYNC = "\x1b[B", "\x1b[1;2D"            # Down; Shift+Left, which opens its question asked as it works


COMPOSER_ROWS = 12                  # its composer's rows at most


FOOT_ROWS = 3                       # the rows under it at most: its status line, its hints


# ---------------------------------------------------------------- the approvals it asks in its terminal

#: Its approval dialog (0.164): "Would you like to run the following command?" (or its like), what it says of the call
#: -- "Environment: local", "Reason: ...", "$ <the command>" -- its options, the cursor's "›" before one, "Yes" first,
#: "No, and tell Codex what to do differently (esc)" last, then "Press enter to confirm or esc to cancel". Nothing of
#: it is in its rollout, and ag sees no call for it: its screen is all that says it asks.
APPROVAL_FOOT = "Press enter to confirm or esc to cancel"


#: A menu it shows as it starts (0.164), before its composer: "Update available · 0.164.0 → 0.169.0" (1. "Update now
#: (runs `npm install -g @openai/codex`)", 2. "Skip", 3. "Skip until next version"; "enter continue · esc skip"; not
#: shown as the platform starts it, its update check off: launcher.py's NO_UPDATE_CHECK; read all the same), and
#: "Folder access" in a git repository it does not trust yet (1. "Trust and continue", 2. "Quit"; "enter continue · esc
#: quit"; 0.174.0's: 2. "Back to Agent Command Center", "enter continue · esc back · ⌃c quit", the last part where it
#: fits, tests/menus/codex-0174-trust.json): numbered, "›" before the one the cursor is on. "Update now" ends it: the
#: update runs in its terminal, then it exits, its message not sent. A digit picks at once; Esc skips the update, and
#: quits (goes back) at the folder's trust.
#: Between two of them, and before the first, it draws its empty composer for a moment (0.2 s, 3 ms as recorded in
#: tests/menus/codex-*.json): not its start (the terminal's `ready`). Not read as one: its sign-in screen ("> 1. Sign in
#: with ChatGPT", "Press enter to continue"), where it is not signed in (harnesses/DESIGN.md's open questions).
MENU_MARK = "›"


MENU_FOOT = re.compile(r"^enter \w+ · esc \w+( · \S+ \w+)?$")


UPDATES = ("Update now",)


APPROVAL_OPTION = re.compile(r"^\s*(›\s*)?(\d+)\.\s+(.*?)\s*$")


APPROVAL_ASKS = re.compile(r"^\s*(Would you like|Do you want)\b")      # its question's row: the dialog's first


APPROVAL_ROWS = 40                   # how far above its options its question is looked for


def approval_shown(lines: List[str]) -> Optional[dict]:
    """Its approval dialog as a screen's rows show it (the last one in them), in the shape harness_kit's
    `permission_shown` gives: {title (its question), question, lines (what it says of the call), options, cursor,
    deny}; None where the rows show none. Blank rows part each piece of it."""
    for end in range(len(lines) - 1, -1, -1):
        if not lines[end].strip().startswith(APPROVAL_FOOT):
            continue
        r = end - 1
        while r >= 0 and not lines[r].strip():
            r -= 1
        while r >= 0 and lines[r].strip():           # up to the row of its first option
            m = APPROVAL_OPTION.match(lines[r])
            if m is not None and m.group(2) == "1":
                break
            r -= 1
        if r < 0 or not lines[r].strip():
            continue
        options: List[str] = []
        cursor = 0
        for row in lines[r:end]:
            m = APPROVAL_OPTION.match(row)
            if m is not None and int(m.group(2)) == len(options) + 1:
                options.append(m.group(3))
                cursor = len(options) - 1 if m.group(1) else cursor
            elif row.strip() and options:
                options[-1] = f"{options[-1]} {row.strip()}"
        deny = next((i for i, o in enumerate(options) if o.startswith(("No,", "No ")) or o == "No"), None)
        if len(options) < 2 or not options[0].startswith("Yes") or deny is None:
            continue
        top = next((q for q in range(r - 1, max(-1, r - APPROVAL_ROWS), -1) if APPROVAL_ASKS.match(lines[q])), None)
        if top is None:
            continue
        said = [x.strip() for x in lines[top + 1:r] if x.strip()]
        return {"title": lines[top].strip(), "question": lines[top].strip(), "lines": said, "options": options,
                "cursor": cursor, "deny": deny}
    return None


def _json_str(text: str) -> str:
    """A string as its record has it in its JSON."""
    return json.dumps(text, ensure_ascii=False)


class CodexTerminal(TerminalBase):
    """Codex's terminal part (its harness class's members of it)."""

    def rename_command(self, name: str) -> Optional[str]:
        """Its own `/rename`, the name after it (without one it asks in a dialog): the name in its status line, and
        kept in its state. A codex ag runs has no app server of its own to hear of a name set from outside (`--no-daemon`)."""
        name = " ".join((name or "").split())
        return f"/rename {name}" if name else None

    def box(self, screen) -> Optional[str]:
        """Its composer: a "›" row and the rows of what is typed under it (each two columns in), the cursor shown in it
        while it has the keys; under it a blank row, then only its status line and its hints, at the foot of the screen.
        0.174.0 draws a gray rule ("─" across) in that blank row's place, and one over the "›" row, where its terminal
        does not answer its question of the background's colour (OSC 11), as the platform's do not
        (tests/menus/codex-0174-*.json). A popup (/model), an approval it asks, takes the keys and hides the cursor."""
        if not screen.cursor_shown:
            return Box.AWAY
        lines = screen.lines()
        first = screen.y
        while first >= 0 and not lines[first].startswith("›"):
            if lines[first].strip() and not lines[first].startswith("  "):
                return Box.AWAY
            first -= 1
        if first < 0 or screen.y - first > COMPOSER_ROWS:
            return Box.AWAY
        end = screen.y                                   # what is typed may go on below the cursor, up to a blank row
        while end + 1 < len(lines) and lines[end + 1].startswith("  ") and lines[end + 1].strip():
            end += 1
        below = [r for r in range(end + 1, len(lines)) if lines[r].strip() and not (r == end + 1 and rule(lines[r]))]
        if below and (below != list(range(end + 2, end + 2 + len(below))) or len(below) > FOOT_ROWS):
            return Box.AWAY
        return Box.HOLDS if typed_in(screen, first, end, 1).strip() else Box.EMPTY

    def headless_driver(self, session: str, resume: bool = False, model: Optional[str] = None,
                        permission_mode: Optional[str] = None, cwd: Optional[str] = None):
        """Its app server's protocol (driver.py's AppServerDriver), for a run with its `app_server_args`."""
        from .driver import AppServerDriver
        return AppServerDriver(self, session, resume, model, permission_mode, cwd)

    def answer_message(self, ask: dict, choice: dict) -> Optional[str]:
        """A plan it proposes is taken, or sent back, by a message (its terminal's dialog types one): IMPLEMENT, or the
        reader's words."""
        if ask.get("kind") != "plan":
            return None
        if choice.get("plan") == "implement":
            return IMPLEMENT
        if choice.get("plan") == "change":
            return one_line(choice.get("text"))
        raise AnswerError("implement the plan or say what to change")

    def headless_event(self, event: dict) -> Optional[dict]:
        """`thread.started` (its thread: the session's own id), `turn.completed`, `turn.failed` and `error`."""
        kind = event.get("type") if isinstance(event, dict) else None
        if kind == "thread.started" and event.get("thread_id"):
            return {"session": str(event["thread_id"])}
        if kind == "turn.completed":
            return {"ended": True, "error": None}
        if kind in ("turn.failed", "error"):
            said = (event.get("error") or {}).get("message") if kind == "turn.failed" else event.get("message")
            return {"error": str(said)[:2000]}
        return None

    def answer_keys(self, ask: dict, choice: dict) -> List[str]:
        """Its dialogs' keys (PLAN_KEYS' notes)."""
        if ask.get("kind") == "plan":
            how = choice.get("plan")
            if how not in PLAN_KEYS:
                raise AnswerError("implement the plan or say what to change")
            return [PLAN_KEYS[how]] if how == "implement" else [PLAN_KEYS[how], one_line(choice.get("text")), "\r"]
        out: List[str] = [OPEN_ASYNC] if ask.get("async") else []
        for p in picked(ask, choice):
            if ask.get("async"):
                out += [str(p["count"] + 1), p["text"].strip(), "\r"] if p["text"] is not None else [str(p["places"][0] + 1), "\r"]
            elif p["text"] is not None:
                out += [DOWN] * p["count"] + ["\t", p["text"].strip(), "\r"]
            else:
                out.append(str(p["places"][0] + 1))
        return out

    def answer_expected(self, ask: dict, choice: dict) -> List[str]:
        """In the JSON it records: each a string as its JSON has it."""
        if ask.get("kind") == "plan":
            return [IMPLEMENT] if choice.get("plan") == "implement" else [one_line(choice.get("text"))]
        if ask.get("async"):
            return ['"answer":' + _json_str(p["text"].strip() if p["text"] is not None else p["labels"][0])
                    for p in picked(ask, choice)]
        return [_json_str(NOTE + p["text"].strip()) if p["text"] is not None else _json_str(p["labels"][0])
                for p in picked(ask, choice)]

    def answer_summary(self, ask: dict, choice: dict) -> str:
        if ask.get("kind") == "plan":
            return "Implement the plan" if choice.get("plan") == "implement" else f"Change: {(choice.get('text') or '').strip()}"
        return super().answer_summary(ask, choice)

    def permission_shown(self, screen) -> Optional[dict]:
        """Its approval dialog, as its screen shows it (approval_shown): it has the keys, its cursor hidden."""
        return None if screen.cursor_shown else approval_shown(screen.lines())

    def menu_shown(self, screen) -> Optional[dict]:
        """A menu it shows as it starts (MENU_FOOT's notes), its cursor hidden: "Update now" among its options one it
        ends after, to update itself."""
        got = None if screen.cursor_shown else menu_of(screen.lines(), MENU_MARK, MENU_FOOT)
        if got is not None:
            got["restarts"] = [i for i, o in enumerate(got["options"]) if o.startswith(UPDATES)]
        return got
