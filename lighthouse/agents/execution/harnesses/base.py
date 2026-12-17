"""What a harness is: the facts about an agent harness that hold whatever reads them -- how it shapes its
model calls, which of the text it sends is its own, what each of its tools does. Standard library only:
nothing here knows of ag, of its group or its policies.

A harness module reads what the harness sends at three levels:

    1. the model call     `call(method, path, headers, body)`: what one request is (`Call`) -- the
                          session's own turn, a subagent's, one of the harness's side calls -- or None
                          when it is no model call at all
    2. its pieces         `items(history)`: the conversation as pieces, each one thing said; and
                          `read(items)`: each piece as a `Part`, of a `Kind` -- the user's words, the
                          model's, the harness's own notes of each kind
    3. its tool calls     filled in by `read`, on the part: a `ToolCall` (its tool, its input, the
                          `Action` it takes, the files it names, what it asks the user) or a
                          `ToolResult` (its call, its words, the background task it started or ended)

A subclass mostly lists its rules (its tables of openings, whole texts and tools); the functions that
apply them are its own where its format needs them.

Besides what it sends, a harness writes its own record of each session, a line per thing as it happens --
much of it what no model call ever carries: a message typed while the agent works, a question answered or
dismissed in its terminal, Esc, a call given up on. `record_path` finds it; a `Follower` reads it as it grows,
each line it cares about giving `Fact`s (`follow`).
"""

import json
import os
import re
import sys
import zlib
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import TYPE_CHECKING, Any, Dict, Iterable, List, NamedTuple, Optional, Sequence, Tuple

from lighthouse.agents.model import event_types

if TYPE_CHECKING:
    from lighthouse.utils.terminal.screen import Screen

    from .driver import Driver
    from .launching import Launch, Run


class Kind:
    """What a piece of a conversation is. The first four are the user's own words; AGENT, REASONING,
    TOOL_CALL and TOOL_RESULT the model's turn; every other is the harness's own text, sent in the
    model's conversation -- in the user's name, or a system message."""
    USER = "user"                        # the user's words
    USER_COMMAND = "user_command"        # a command the user typed: `!ls` (its shell), `/greet Bob` (a prompt it expands)
    MID_TURN = "mid_turn"                # the user's words, written while the turn ran and sent into it
    ASK_REPLY = "ask_reply"              # the user's answers to what the harness asked as the turn went on
    AGENT = "agent"                      # the model's words
    REASONING = "reasoning"              # the model's own reasoning: its words, or an opaque blob
    TOOL_CALL = "tool_call"
    TOOL_RESULT = "tool_result"
    ENVIRONMENT = "environment"          # the harness's notes on where and how the agent works: reminders,
                                         # instructions files, its environment, the tools it adds
    COMMAND_PROMPT = "command_prompt"    # the prompt a command the user typed expands to
    LOCAL_COMMAND = "local_command"      # a command the user ran that the harness runs itself (/context, /mcp)
    COMMAND_OUTPUT = "command_output"    # what such a command, or one run with `!`, printed
    ATTACHMENT_NOTE = "attachment_note"  # the harness's note on an attachment (an image shrunk to fit)
    INTERRUPT = "interrupt"              # its note that the user stopped the turn
    SKILL = "skill"                      # a skill's instructions, loaded
    AGENT_REPORT = "agent_report"        # a subagent's report, handed back
    PEER_MESSAGE = "peer_message"        # a message from another session or agent
    TASK_NOTICE = "task_notice"          # its notice that a background task ended, or did something
    RETRY_NOTE = "retry_note"            # its note after a response that went wrong, sending the model back to it
    HOOK_FEEDBACK = "hook_feedback"      # a hook's reason for not letting the turn end
    TOOL_NOTICE = "tool_notice"          # its note that tools were loaded, added or removed
    COMPACTION_SUMMARY = "compaction_summary"   # its summary of a compacted conversation
    COMPACTION_REPEAT = "compaction_repeat"     # what it sends again with that summary: its notes, files restored
    OTHER = "other"                      # anything else of its own


#: The kinds that are the user's own words.
USERS = frozenset({Kind.USER, Kind.USER_COMMAND, Kind.MID_TURN, Kind.ASK_REPLY})
#: The kinds that are the model's turn.
MODELS = frozenset({Kind.AGENT, Kind.REASONING, Kind.TOOL_CALL})


class CallKind:
    """What one model call is."""
    TURN = "turn"                        # the session's own turn
    SUBAGENT = "subagent"                # a subagent's: a conversation of its own
    SUGGESTION = "suggestion"            # a prompt suggestion: what the user might type next
    RECAP = "recap"                      # a recap of the session, for a user coming back
    TITLE = "title"                      # a title for the session
    COMPACTION = "compaction"            # the harness compacting its history: its summary asked for
    OTHER = "other"                      # any other side call of the harness's own


class Action:
    """What a tool call does."""
    READ = "read"                        # reads a file
    EDIT = event_types.ACTION_EDIT       # changes or writes files (the ACTION property's value a policy keys on)
    SHELL = "shell"                      # runs a shell command
    SEARCH = "search"                    # searches files, or lists them
    WEB = "web"                          # searches or fetches the web
    SKILL = "skill"                      # loads a skill
    DELEGATE = "delegate"                # starts or messages a subagent
    ASK = "ask"                          # asks the user, the turn waiting on the answer
    TASK = "task"                        # watches, waits on or stops a background task
    PUBLISH = "publish"                  # publishes the work for others to see (a page)
    OTHER = "other"


class Shape:
    """How a tool call is shown, whichever harness's (ToolCall.view's `shape`), and what its view holds for it:

        read     path; offset (its first line, from 1; None: from the top)
        write    path; content (the file's whole new text)
        edit     path; edits ([{old, new}]: old "" for text put in); all (every match replaced); lang (its language,
                 where its path does not say: a notebook's cell, "python")
        patch    patch (a patch's text, `*** Update File: <path>` before each file's hunks)
        shell    command (as a shell reads it); cwd (where it runs; None: the session's directory); background
        search   pattern; path (where; None: the session's directory); glob; finds ("lines": matching lines, as
                 `grep -n` prints them; "files": paths)
        web      query, or url
        agent    name (a type, a role, a task's name; None: none given)
        todo     items ([{content or step, status}])
        skill    name; args
        ask      (ToolCall.ask has what it asks)
        script   code; lang (ToolCall.calls has the tools it calls)
        other    anything else

    Every view has `title` (the tool, as a person calls it: "Bash", "Update"), and may have `arg` (the argument a
    reader sees beside the title, where the shape's own does not do: an agent's task), `description` (what it is for,
    in the agent's words) and `label` (the call in a line, where the harness says it better than its shape)."""
    READ = "read"
    WRITE = "write"
    EDIT = "edit"
    PATCH = "patch"
    SHELL = "shell"
    SEARCH = "search"
    WEB = "web"
    AGENT = "agent"
    TODO = "todo"
    SKILL = "skill"
    ASK = "ask"
    SCRIPT = "script"
    OTHER = "other"


@dataclass
class Call:
    """One model call: what it is (`kind`, a CallKind), the session it belongs to (None: none said), the
    working directory it states, the harness's version (None: not said), and where its conversation splits
    from the call's own messages -- `history`, the conversation so far; `own`, what the call adds to it to
    ask for what it is for (a suggestion's prompt, a compaction's instruction; [] for a turn)."""
    kind: str
    session: Optional[str] = None
    cwd: Optional[str] = None
    version: Optional[str] = None
    history: list = field(default_factory=list)
    own: list = field(default_factory=list)
    detail: Dict[str, Any] = field(default_factory=dict)   # what the harness says of it besides


@dataclass
class ToolCall:
    """A tool call: its id, its tool, its input (an object; or a string, as the harness gave it), what it
    does (`action`, an Action), the files it names, and -- when it asks the user and the turn waits --
    what it asks (`ask`: {kind: "question", questions: [{id, header, question, multiSelect, options:
    [{label, description}]}]} or {kind: "plan", plan: its text, None when the call carries none}). A call
    that runs a script calling other tools (codex's code mode) has those calls, in the order written
    (`calls`: each a ToolCall with no id, its input None where the script does not write it out). `view`, how it is
    shown, whichever harness's (a Shape and what it holds: `Shape`'s doc). `server`: a tool the model's provider ran
    itself (Claude Code's web search), not the harness."""
    id: Optional[str]
    name: str
    input: Any = None
    action: str = Action.OTHER
    paths: List[str] = field(default_factory=list)
    ask: Optional[dict] = None
    calls: List["ToolCall"] = field(default_factory=list)
    view: Dict[str, Any] = field(default_factory=dict)
    server: bool = False


@dataclass
class ToolResult:
    """A tool's result: its call's id, whether it is an error, its words as a reader sees them, and -- when
    it says a background task started, resumed or was stopped -- that task (`task`: {id, kind (command,
    agent, monitor, workflow), how: "started" or "stopped", output: the file it writes to, label: what it
    is for, when the result says}). Where the harness wraps a call's output in lines of its own about the run
    (`Harness._tool_output`): `shown`, the output without them; `exit`, the exit code they give; `took`, how long
    they say it ran."""
    call_id: Optional[str]
    error: bool = False
    output: str = ""
    task: Optional[dict] = None
    shown: Optional[str] = None
    exit: Optional[str] = None
    took: Optional[str] = None


@dataclass
class Part:
    """One piece of a conversation, read: its `kind` (a Kind), the role it was sent in, `text` -- what the
    model reads of it (None: nothing to read, such as encrypted reasoning) -- and `words`, the user's own
    words in it, unwrapped (USERS: "! ls", "/greet Bob", a message sent mid-turn), else None. A tool call or
    result has `tool` or `result`; a piece that states the agent's working directory, `cwd`; `opaque`, an
    opaque blob (encrypted reasoning); `attachment`, what it is when it is a file sent along ("image",
    "document"), its text then only names it. `detail` holds what a kind says besides:

        REASONING        thinking: its words as a reader sees them ("" when encrypted; else, its text)
        SKILL            name, args, instructions; call, the id of the tool call that loaded it (Claude Code's Skill)
        AGENT_REPORT     from (the subagent's id or path), text (its report)
        PEER_MESSAGE     name (who sent it), text
        LOCAL_COMMAND    name: the command as typed ("/context")
        COMMAND_OUTPUT   text: what it printed
        TASK_NOTICE      notices: [{id, status, event, ended, waiting}]
        any kind         loaded: [(path, [(n, line)], how)], files whose lines the note gives the agent
    """
    kind: str
    role: Optional[str] = None
    text: Optional[str] = None
    words: Optional[str] = None
    tool: Optional[ToolCall] = None
    result: Optional[ToolResult] = None
    cwd: Optional[str] = None
    opaque: bool = False
    detail: Dict[str, Any] = field(default_factory=dict)
    attachment: Optional[str] = None


class SaveError(ValueError):
    """What a harness cannot save where it reads it (`Harness.save_files`): why, in a few words."""


class RenameError(ValueError):
    """A name the harness's own store could not be given (`Harness.rename`): why, in a few words."""


class AnswerError(ValueError):
    """A choice that does not answer what the harness asks (`Harness.answer_keys`): why, in a few words."""


class InstructionsError(ValueError):
    """Instructions the harness cannot be given for a run (`Harness.instruction_args`): why, in a few words."""


class TrustError(ValueError):
    """A folder the harness could not be made to trust before it starts (`Harness.trust`): why, in a few words."""


def picked(ask: dict, choice: dict) -> List[dict]:
    """Each question of a question `ask` with what `choice` picked for it: {question, multi, count (its options),
    places (the picked options', from 0), labels (theirs), text (the reader's own answer, or None)}. `choice`:
    {"answers": [one per question: {"options": [places], "text": the reader's own words, or None}]}. Raises
    AnswerError where it does not fit."""
    questions = ask.get("questions") or []
    answers = choice.get("answers")
    if not questions or not isinstance(answers, list) or len(answers) != len(questions):
        raise AnswerError(f"an answer for each of the {len(questions)} questions, please")
    out = []
    for q, a in zip(questions, answers):
        a = a if isinstance(a, dict) else {}
        q = {**q, "question": q.get("question") or q.get("title")}      # codex's async one: {title, options: [label]}
        labels = [(o.get("label") or "") if isinstance(o, dict) else str(o) for o in q.get("options") or []]
        places = a.get("options") or []
        text = a.get("text") if isinstance(a.get("text"), str) and a["text"].strip() else None
        if not all(isinstance(i, int) and 0 <= i < len(labels) for i in places) or len(set(places)) != len(places):
            raise AnswerError(f"no such option for {q.get('question')!r}")
        if text is not None and (q.get("multiSelect") or places):
            raise AnswerError(f"your own answer to {q.get('question')!r} is the answer: no option with it")
        if text is not None and ("\r" in text or "\n" in text or "\x1b" in text):
            raise AnswerError("your own answer on one line, please")
        if text is None and not places:
            raise AnswerError(f"nothing picked for {q.get('question')!r}")
        if not q.get("multiSelect") and len(places) > 1:
            raise AnswerError(f"one option for {q.get('question')!r}")
        out.append({"question": q.get("question") or "", "multi": bool(q.get("multiSelect")), "count": len(labels),
                    "places": sorted(places), "labels": [labels[i] for i in sorted(places)], "text": text})
    return out


def one_line(text) -> str:
    """The reader's own words for a plan, on one line."""
    text = text if isinstance(text, str) else ""
    if not text.strip() or any(c in text for c in "\r\n\x1b"):
        raise AnswerError("what to change, on one line, please")
    return text.strip()


class Box:
    """What a message typed into the harness's terminal now would go into, as its screen shows (`Harness.box`)."""
    EMPTY = "empty"      # its message box, empty and with the keys: the message goes in, and Enter sends it
    HOLDS = "holds"      # its message box has the keys but holds something not sent: the message would join it
    AWAY = "away"        # something else has the keys -- a dialog, a menu, a question, a permission asked: Enter
                         # would pick in it, and the message be lost


def rule(line: str) -> bool:
    """A row of a screen that is one of a message box's rules: "─" across it, a label in it or not."""
    line = line.strip()
    return len(line) >= 20 and line.count("─") >= 0.8 * len(line)


#: Above a menu's options, how far its head is looked for (`menu_of`).
MENU_HEAD_ROWS = 24
#: A menu option's number ("1. Update now"), and the mark of the one in use now ("✔ Auto"): not its label.
MENU_NUMBER = re.compile(r"^(?:\d+\.\s+)?(?:✔\s+)?")


def menu_of(lines: List[str], marker: str, foot: "re.Pattern") -> Optional[dict]:
    """A menu as a screen's rows show it (the last one in them), in `Harness.menu_shown`'s shape: its options in rows one
    under the other, each label starting in the same column -- the option the cursor is on with `marker` before it, a
    label that wraps going on in the rows under it, further in -- then a row its `foot` matches (its keys: "Enter to
    confirm · Esc to cancel"), blank rows between them or not; over its options, its head: up to a rule ("───"), two
    blank rows or MENU_HEAD_ROWS, rows with no letter or digit (a logo) left out -- its first row its title, the rest its
    lines, each a paragraph (rows with no blank row between them, which the terminal wrapped, joined again), its last
    one ending "?" its question. None where the rows show none."""
    for end in range(len(lines) - 1, -1, -1):
        if not foot.match(lines[end].strip()):
            continue
        last = end - 1
        while last >= 0 and not lines[last].strip():
            last -= 1
        top = last
        while top > 0 and lines[top - 1].strip():
            top -= 1
        marked = [r for r in range(top, last + 1) if lines[r].lstrip().startswith(marker + " ")]
        if last < 0 or len(marked) != 1:
            continue
        row = lines[marked[0]]
        col = len(row) - len(row.lstrip()) + len(marker)
        while col < len(row) and row[col] == " ":
            col += 1
        indent = lambda line: len(line) - len(line.lstrip(" "))     # noqa: E731
        first = marked[0]                    # its options: the rows over the marked one starting at its labels' column
        while first > top and indent(lines[first - 1]) >= col:      # (or further in: a label that wraps)
            first -= 1
        while first < marked[0] and indent(lines[first]) > col:     # a wrapped row with no label over it: the head's
            first += 1
        options: List[str] = []
        cursor = None
        for r in range(first, last + 1):
            line = lines[r]
            if r == marked[0] or indent(line) == col:
                cursor = len(options) if r == marked[0] else cursor
                options.append(MENU_NUMBER.sub("", line[col:].strip(), count=1))
            elif options and indent(line) > col:
                options[-1] = f"{options[-1]} {line.strip()}"
            else:
                options = []
                break
        if len(options) < 2 or cursor is None:
            continue
        rows: List[str] = []
        blanks, r = 0, first - 1
        while r >= 0 and first - r <= MENU_HEAD_ROWS and not rule(lines[r]):
            text = lines[r].strip()
            blanks = 0 if text else blanks + 1
            if blanks >= 2:
                break
            if not text or any(ch.isalnum() for ch in text):
                rows.insert(0, text)
            r -= 1
        while rows and not rows[0]:
            rows.pop(0)
        paragraphs, run = [], []                     # under its title, the rows the terminal wrapped joined again
        for text in rows[1:] + [""]:
            if text:
                run.append(text)
            elif run:
                paragraphs.append(" ".join(run))
                run = []
        question = next((x for x in reversed(paragraphs) if x.endswith("?")), "")
        return {"title": rows[0] if rows else "", "question": question,
                "lines": [x for x in paragraphs if x != question], "options": options, "cursor": cursor, "restarts": []}
    return None


def typed_in(screen, first: int, last: int, start: int = 0) -> str:
    """What is typed in rows `first`..`last` of `screen` (lighthouse.utils.terminal.screen's), from column `start` of the first: a
    box's placeholder, drawn faint, left out."""
    out = []
    for r in range(max(0, first), min(last, screen.rows - 1) + 1):
        out += [ch for ch, st in screen.cells(r)[start if r == first else 0:] if not st.faint]
        out.append("\n")
    return "".join(out).replace("\xa0", " ")


MARK = "mark.svg"                   # a harness's mark: its folder's (lighthouse/agents/execution/harnesses/<folder>/mark.svg)


class InfoBase:
    """The base of a harness's info part -- what a harness is and can do (its plugin's `info`): what every harness has
    unless it says otherwise."""

    name: str = ""
    label: str = ""
    # ---- how a person tells it apart, and how its terminal behaves: what a reader of its sessions shows of it

    def mark(self) -> Optional[str]:
        """Its mark: an SVG of its logo on its colour, 24x24, as its folder's `mark.svg` has it -- the folder of the
        module its class is in, or of one it is made from (shown on its actors' avatars and on what starts one); None
        where it has none."""
        for cls in type(self).__mro__:
            module = sys.modules.get(cls.__module__)
            folder = os.path.dirname(os.path.abspath(module.__file__)) if getattr(module, "__file__", None) else None
            if folder is None or cls is Harness:
                continue
            try:
                with open(os.path.join(folder, MARK), encoding="utf-8") as fh:
                    return fh.read()
            except OSError:
                continue
        return None
    #: The screen it runs in, in a terminal a reader's page draws: its full screen (True), redrawn by it as the page
    #: scrolls; or its classic one (False), what it prints going into the terminal's own scrollback.
    fullscreen = True
    #: Whether it picks its session's id itself (codex's thread, agy's conversation): a session it starts takes an id
    #: of the starter's until its first call names its own, and is renamed to that.
    picks_session_id = False
    #: Whether, stopped (Esc) before any of its answer came, it puts the user's message back into its message box, to
    #: be sent again or changed: a message typed in after it then has that to clear first.
    esc_takes_back = False
    #: Whether the messages it queues while it works (its record's `message_queued`) live in its process: once that
    #: has ended, none it queued before is sent -- a process resumed after starts with an empty queue.
    queue_ends_with_process = False
    #: How its terminal says, under a turn, that the turn stopped short: `lead`, the mark before the words;
    #: `interrupted`, its words for Esc; `error`, for an error that came with no words of its own (`error_status`:
    #: one with an HTTP status, "{status}" in it standing for that); `reasons`, its words for each other reason it
    #: gives for stopping a turn.
    stopped_says: Dict[str, Any] = {"lead": "⎿", "interrupted": "Interrupted", "error": "Error"}
    # ---- what it asks the user in its terminal, and when its turn is over: what a reader of its sessions goes by

    #: Whether its record says when a turn is over where no model call ag saw ends it (codex's rollout: a turn's
    #: `task_complete`): a turn its record ends is over. Else its record's "over" says nothing ag's calls don't.
    record_ends_turns = False
    #: Whether a terminal opened after it asked something still asks it (its dialog drawn again when the session is
    #: resumed): else it is answered in a message, not with its dialog's keys.
    records_program_runs = False  # the executor records this harness's programs as distinct calls
    switch_targets: Tuple[str, ...] = ()  # harnesses that can take over this one's channel
    asks_shown_again = True
    #: Whether a message typed into its terminal while it asks would answer what it asks -- its keys picking an option,
    #: its Enter taking the plan it offers -- rather than wait in its message box: a message to it then answers its plan
    #: (the reader's own words for it), or waits for its question to be answered first.
    messages_answer_asks = False
    #: How a reader answers what it asks (`answer_keys` types it into its dialog): `plan_verb`, what they do with a plan
    #: it proposes; `plan_choices`, the ways to take one, each a button ({id: the `plan` answer_keys takes, label, title:
    #: its own words for it, primary}); `plan_change` ({label, title}): their own words instead; `own_answer`, the words
    #: for answering a question its turn waits on in their own words.
    ask_says: Dict[str, Any] = {"plan_verb": "approve", "plan_choices": [],
                                "plan_change": {"label": "Or say what to change", "title": None},
                                "own_answer": "Or type your own answer"}
    #: A block its model writes in a reply that its own terminal draws apart: {open, close (each on a line of its own;
    #: the closing one perhaps not streamed yet), title (the card's head)} -- codex's proposed plan. None: none.
    reply_block: Optional[Dict[str, str]] = None
    @property
    def runs_in_terminal(self) -> bool:
        """Whether it can be started in a terminal from here: it says how (`command`)."""
        return type(self).command is not Harness.command
    #: Where it keeps its memory of a directory, as a pattern the folder's path matches (a regular expression Python and
    #: JavaScript both read, not anchored at its end), its one group the part named after the directory (shortened
    #: where it is shown); None: it keeps none.
    memory_folder: Optional[str] = None
    #: What a reader can save where it reads it (History's records), by kind -- "agents" (instructions every session in a
    #: directory reads at its start), "skill", "memory" --: each {where: who reads it, in a line ("there": the directory
    #: it is saved in), user: True where it can be saved for every directory of the user's at once, else why not}. A
    #: kind not listed it has no place for.
    saves: Dict[str, Dict[str, Any]] = {}
    # ---- run headless: no terminal, its messages on its stdin, its events on its stdout

    #: How it runs headless, where it can: "session" (one process for the session, each message a line on its stdin,
    #: each turn's end an event on its stdout: Claude Code's stream-json), "turn" (a process per turn, the message its
    #: stdin, then closed: `codex exec`); None, no headless mode -- a session of it is run in a terminal.
    headless: Optional[str] = None
    # ---- what its calls and answers say happened, besides the conversation

    #: Whether what it asks in its terminal is in its own record of each session (its follower's `asked`): then its
    #: answers' asking calls are not read for it again.
    asks_recorded = False


class FilesBase:
    """The base of a harness's files part -- its tools that edit files, its own folders, the edit guard's paths (its
    plugin's `files`): what every harness has unless it says otherwise."""

    #: Its own file-editing tools, each one's name and the input key that names the one file it writes: what a reader
    #: of tool calls knows was written, and where, without guessing from a command's words.
    edit_tools: Dict[str, str] = {}
    # ---- its own files: what it keeps for itself, and where a reader saves what it reads

    def own_folders(self, env: Optional[Dict[str, str]] = None) -> List[str]:
        """The folders and files it keeps for itself (its sessions' records, settings, memory), absolute, as `env` (else
        this process's environment) has them: what changes there is not a session's work. None by default."""
        return []
    def guard_path(self, given: Dict[str, Any]) -> Optional[str]:
        """The file an edit is of, from what its hook gives the guard it runs before the edit (`given`, read from its
        stdin); None: none said."""
        return None
    def guard_refusal(self, why: str) -> str:
        """What its guard prints to refuse the edit, `why` its reason for the model."""
        return ""


class NativeToolSlot(NamedTuple):
    """The identity of a stored tool call or result, without its input or output."""
    call_id: str
    direct: bool
    name: Any = None
    item_id: Optional[str] = None


class TranscriptBase:
    """The base of a harness's transcript part -- its model-call format (its plugin's `transcript`): its calls, its
    conversation read, titles, recaps: what every harness has unless it says otherwise."""

    # ---- level 1: one model call

    def call(self, method: str, path: str, headers, body) -> Optional[Call]:
        """What the request is, or None: not a model call this harness's rules know."""
        return None
    def title(self, reply: List[Part]) -> Optional[str]:
        """A title call's answer, as the title it gives: the reply's words, by default."""
        return _said(reply)
    def recap(self, reply: List[Part]) -> Optional[str]:
        """A recap call's answer, as the recap it gives: the reply's words, by default."""
        return _said(reply)
    # ---- levels 2 and 3: its pieces, and the tool calls among them

    @abstractmethod
    def items(self, history: list) -> list:
        """The conversation as pieces, in order: each one thing said, as the harness sent it."""
    @abstractmethod
    def read(self, items: list) -> List[Part]:
        """Each piece read, one Part per piece, in order. The whole list, because what a piece is may
        depend on its neighbours."""
    def read_one(self, payload: Any, kind: Optional[str] = None) -> List[Part]:
        """A stored piece read on its own (its neighbours not known): one Part per piece it splits into. `kind`, the Kind
        it was read as when it was stored, with its neighbours: what a harness whose pieces its neighbours decide (a
        skill's bare instructions, after the call that loaded it) reads it as again. By default, not needed."""
        return self.read(self.items([payload]))
    def words(self, text: str) -> tuple:
        """(the Kind, the user's words as they typed them) of the text of a message in the user's name -- the harness's
        wrappers around them taken off. By default, the text as it is."""
        return Kind.USER, text
    # ---- its tools' calls and results, as a reader shows them

    indexes_native_tools = False

    def native_tool_slots(self, payload: Dict[str, Any], call: bool) -> Iterable[NativeToolSlot]:
        """Native slots in a stored tool event, including wrappers that cannot match a program directly."""
        return ()

    def _tool_output(self, text: str) -> Tuple[str, Optional[str], Optional[str]]:
        """(a tool's output without the harness's own lines about the run, the exit code they give, how long they say
        it ran): its header or note around a command's output. By default the output as it is."""
        return text, None, None
    def spawned(self, call: ToolCall, output: str) -> Optional[Dict[str, Any]]:
        """The subagent a call started, as its result (`output`) says: {id (what its report is handed back by), name
        (what it was started for, to show it by), later (its report comes with a later call, not this one's
        result)}; None for a call that started none."""
        return None
    def published(self, call: ToolCall, output: str) -> Optional[Dict[str, Any]]:
        """What a call of its own tool that publishes (Action.PUBLISH) made, changed or deleted, as its result
        (`output`) says: {url (the page's link, its identity), action ("made", "changed", "deleted"), title ("" where
        it names none), version (None: none said)}; None for any other call, or one that published nothing. (An MCP
        server's tools are no harness's: the agent layer reads their answers, knowledge/history/artifacts.py.)"""
        return None
    def script_results(self, call: ToolCall, result: Optional[Tuple[str, bool]]) -> Tuple[List[Tuple[Any, ...]], str]:
        """A call that runs a script calling other tools (`call.calls`), as those calls, each a call of its own: ([(id,
        name, input, its own result (text, failed) or None)], what the script printed); ([], "") for any other."""
        return [], ""
    def waits_on(self, call: ToolCall) -> Optional[str]:
        """What a call that does nothing but wait on work an earlier call left running waits on (`left_running`'s
        name for it); None for any other call. Its result is that earlier call's: a reader shows the wait as no
        command of its own."""
        return None
    def left_running(self, call: ToolCall, output: str) -> Optional[str]:
        """The work `call`'s result (`output`) says is still running, to be waited on with a later call, by the
        harness's own name for it (codex: a yielded script's cell) -- said only of a call that can leave work running
        (its script tool), or of a wait on that very work (`waits_on`), and only by the harness's own status head on
        the output; None for anything else, whatever its words."""
        return None
    def wait_over(self, call: ToolCall, output: str) -> bool:
        """Whether the result (`output`) of a wait (`call`: `waits_on`) says, by the harness's own status head, that
        the work it waited on ended -- completed or failed. False: it says so of nothing (a wait refused, say)."""
        return False
    def continued(self, earlier: List[str], output: str) -> Tuple[str, bool]:
        """A piece of work's outputs across its waits as one: (`output` with what the `earlier` ones said -- oldest
        first, each without its status head -- put before what it says itself, under its own head; whether any of it
        says anything). A wait answers only what is new since the one before."""
        return output, bool((output or "").strip())
    def derived(self, parts: List["Part"], at: float, history: Optional[list] = None) -> List["Fact"]:
        """The facts pieces of a call or an answer say (`parts`, read; `history`, the conversation they came with, its
        pieces as the harness sent them) -- what it asks the user, a background task its tool's result says started,
        resumed or was stopped, a task's notice -- each keyed by the harness's own ids, so the same piece read again
        is the same fact; `at`, when they were seen. None by default."""
        return []


class RecordBase:
    """The base of a harness's record part -- its own files of a session (its plugin's `record`): its record followed,
    its hooks' reports, renaming: what every harness has unless it says otherwise."""

    def rename(self, session: str, name: str, record: Optional[str] = None, env: Optional[Dict[str, str]] = None,
               cwd: Optional[str] = None) -> str:
        """The session given `name` in the harness's own store, where its list of sessions to resume, and its next
        run, read it: `record`, the session's own file, for a harness that keeps the name there (None: found from
        `cwd`, where the session runs, as `record_path` finds it); `env`, the environment the harness runs in. What
        was done, in a few words. Raises RenameError where it cannot."""
        raise RenameError(f"{self.label or self.name or 'this harness'} keeps no name ag can set")
    def save_files(self, kind: str, directory: Optional[str], made: Dict[str, Any]) -> Dict[str, Any]:
        """What saving `made` -- a record of `kind`: {output: the model's answer, memories: [{name, title, description,
        type, body}], name: a skill's} -- where it reads it writes, as it would be written now: {files: [{path, action
        ("create", "append", "replace"), text: all the file gets, or what is added at its end}], where (who reads it),
        note (what may keep it from being read, or ""), home (its own folder, for one saved for every directory)}.
        `directory`: the directory whose sessions read it (real, existing); None, every directory of the user's.
        Raises SaveError where it cannot."""
        raise SaveError(f"{self.label or self.name or 'this harness'} has no place for a {kind} here")
    # ---- its own record of a session

    def record_path(self, session: str, cwd: Optional[str] = None, config: Optional[str] = None) -> Optional[str]:
        """The file the harness keeps its record of `session` in, if there is one now: `cwd`, where the session runs;
        `config`, the harness's own folder for this session (None: as the environment, or the harness, has it).
        None by default: no record known."""
        return None
    def follower(self, path: str) -> Optional["Follower"]:
        """A reader of the record at `path`, from its start (None by default: no record known)."""
        return None
    # ---- the permission it asks in its terminal before a tool runs, as a hook of its own reports it (to HOOK_PATH)

    def hooked(self, report: Dict[str, Any], at: float) -> List["Fact"]:
        """The facts one of its hooks' reports says (`report`, as the hook posted it; `at`, when it came): a permission
        asked -- an `asked` fact of kind "permission" (Facts). None by default."""
        return []


class TerminalBase:
    """The base of a harness's terminal part -- its screen and keys (its plugin's `terminal`): its box, menus,
    permission prompts, answers, headless: what every harness has unless it says otherwise."""

    # ---- a session's name, as the harness keeps it

    def rename_command(self, name: str) -> Optional[str]:
        """What to submit in the harness's terminal, while the session runs there and its turn is over, to give it
        `name` -- so the running harness holds it too, and keeps it in its own records (Claude Code's and codex's
        `/rename`); None: it has no command that takes the name as typed (`rename` alone, then)."""
        return None
    def headless_message(self, text: str) -> str:
        """What goes on its stdin for a message, headless: by default the text as it is."""
        return text
    def headless_event(self, event: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """What one event it writes on its stdout, headless (a JSON line), says: {"ended": True, "error": its words, or
        None} for a turn's end; {"error": ...} for a turn that failed; {"session": its own id for the session}; None
        for anything else."""
        return None
    def headless_driver(self, session: str, resume: bool = False, model: Optional[str] = None,
                        permission_mode: Optional[str] = None, cwd: Optional[str] = None) -> "Driver":
        """A Driver (driver.py) for one process of `session` run headless, as `headless_args` started it: what to write
        to it and what it writes means. By default the one built from `headless_message` and `headless_event`: a
        message between turns, nothing asked."""
        from .driver import Driver          # driver.py reads this module
        return Driver(self)
    def answer_message(self, ask: Dict[str, Any], choice: Dict[str, Any]) -> Optional[str]:
        """The message that answers what it asked -- an ask its record shows (`answer_keys`' `ask`), which it holds open
        as no request of its protocol while it runs headless (codex's plan) -- with `choice`; None: no message answers
        it. Raises AnswerError where `choice` does not fit."""
        return None
    def answer_keys(self, ask: Dict[str, Any], choice: Dict[str, Any]) -> List[str]:
        """The keys that answer `ask` -- what it asks in its terminal ({kind: "question", questions} or {kind:
        "plan"}, as an `asked` event has it) -- with `choice` (`picked`'s; a plan's {"plan": how, "text"}), each typed
        on its own into the dialog as it first shows. Raises AnswerError where the choice does not fit."""
        raise AnswerError(f"{self.label or self.name or 'this harness'} can't be answered from here")
    def answer_expected(self, ask: Dict[str, Any], choice: Dict[str, Any]) -> List[str]:
        """What the harness records as the answer once it has `choice`: each of these strings, somewhere in it."""
        return []
    def box(self, screen: "Screen") -> Optional[str]:
        """Where a message typed into its terminal now would go, as `screen` -- lighthouse.utils.terminal.screen's Screen, fed what
        the terminal printed -- shows it: a Box. None by default: the harness does not say (typed in, as it is)."""
        return None
    def answer_summary(self, ask: Dict[str, Any], choice: Dict[str, Any]) -> str:
        """The answer in a line: "Which color? → Blue · Which pets? → Cat, Fish"."""
        return " · ".join(f"{p['question']} → {p['text'].strip() if p['text'] is not None else ', '.join(p['labels'])}"
                          for p in picked(ask, choice))
    def permission_keys(self, choice: Dict[str, Any], shown: Optional[Dict[str, Any]] = None) -> List[str]:
        """The keys that answer a permission it asks in its terminal (`hooked`'s) with `choice` -- {"allow": bool,
        "text": why not, on one line, or None} -- each typed on its own into its dialog as its screen shows it now
        (`shown`: `permission_shown`'s; None: as it first shows). AT_DENY among them: before going on, the dialog's
        cursor must be on its option that denies. Raises AnswerError where it can't be answered so."""
        raise AnswerError(f"{self.label or self.name or 'this harness'}'s permissions can't be answered from here")
    def permission_shown(self, screen: "Screen") -> Optional[Dict[str, Any]]:
        """The permission dialog its terminal's screen (lighthouse.utils.terminal.screen's) shows now: {title (its head: "Bash
        command"), question ("Do you want to proceed?"), lines (what it shows between them), options (their labels, in
        order), cursor (the place of the option the cursor is on), deny (the place of the option that denies)}; None
        where it shows none -- or the harness has no rule for it. What a reader goes by where no hook reported it."""
        return None
    # ---- what it asks in its terminal as it starts, before its message box first has the keys

    def menu_shown(self, screen: "Screen") -> Optional[Dict[str, Any]]:
        """A menu its terminal's screen shows as it starts -- an update it offers, a folder to trust, a project's MCP
        server to use, a way to sign in -- with the keys, its cursor hidden: {title (its head), question (the row it
        asks in, or ""), lines (what it shows besides), options (their labels, in order), cursor (the place of the
        option it would pick now), restarts (the places of options after which it ends, to update itself: started
        again then, with the message it was started with)}; None where it shows none, or the harness has no rule for
        one. Read only until its message box first has the keys: a menu after that is one the reader opened in it."""
        return None
    #: The keys that move a menu's cursor one option up and down, and pick the one it is on.
    _menu_up, _menu_down, _menu_enter = "\x1b[A", "\x1b[B", "\r"
    def pick_keys(self, shown: Dict[str, Any], place: int) -> List[str]:
        """The keys that pick option `place` of a menu or dialog its screen shows (`menu_shown`'s, or
        `permission_shown`'s), each typed on its own: its cursor moved from where it is to that option, `at_option`
        (the cursor there, as its screen shows, before going on), then Enter. Raises AnswerError for no such option."""
        options = shown.get("options") or []
        if not isinstance(place, int) or isinstance(place, bool) or not 0 <= place < len(options):
            raise AnswerError("pick one of its options")
        gap = place - int(shown.get("cursor") or 0)
        return [*([self._menu_down] * gap if gap > 0 else [self._menu_up] * -gap), at_option(place), self._menu_enter]



#: How long one call of a tool of an MCP server a run is given (`mcp_args`) may last, in seconds, where its harness's
#: options can say so: the platform's server holds a call of actors_wait up to 600 s (DESIGN.md, "Step 26": its
#: gateway's WAIT_MOST), which a harness's own limit would cut short (Claude Code's and Codex's: 60 s, over HTTP).
MCP_TOOL_SECONDS = 900


class AppSkillLayout(NamedTuple):
    """Paths relative to the app-skill bundle, and any metadata the launcher needs beside the skills."""
    skills_dir: str
    launch_root: str
    extra_files: Tuple[Tuple[str, str], ...] = ()


class LauncherBase:
    """The base of a harness's launcher part -- how it is started (its plugin's `launcher`): its arguments, its
    environment, its models, settings: what every harness has unless it says otherwise."""

    def screen_env(self, fullscreen: bool) -> Dict[str, Optional[str]]:
        """The environment that runs it in its full screen or its classic one, where its environment chooses that (its
        `command` may too): each variable set, or None to unset one. {} by default."""
        return {}
    # ---- how it is started: its settings, its adaptor and hook, its launch (launching.py: the one launch path)

    #: Its settings, as [harnesses.<name>] in config.toml sets them over these (launching.py's `settings`): its
    #: command, the environment it alone runs in, and its launch's own (a hook server's port, its upstream, ...).
    defaults: Dict[str, Any] = {"command": [], "env": {}}
    #: What each of its settings is, a line each: the comments of its section as config.toml is first written.
    setting_notes: Dict[str, str] = {}
    #: The environment variables its side of the context manager reads: (name, default, what it does).
    environment: Tuple[Tuple[str, str, str], ...] = ()
    #: The environment variables its launch points at its hook server (its API's base URL): one a process's own
    #: environment has pointing at a hook server is a session's of it, not passed on to an agent the platform starts.
    hooked_env: Tuple[str, ...] = ()
    #: (contract 9, step 32.3c2) Whether a run of it can be placed on a client -- launched there by the client's own
    #: Lighthouse (runtime/launch_there.py), its relay there, its machine tools at that relay's route: only a harness
    #: whose launch was made to work there says so. Read through the runtime's on_machine.py, never by its name.
    on_clients: bool = False

    def app_skill_layout(self, headless: bool) -> Optional[AppSkillLayout]:
        """How a built-in launch discovers app skills in this mode, if supported."""
        return None

    def app_skill_args(self, root: str) -> List[str]:
        """Command-line options for the published app-skill root, where used."""
        return []

    def at_service_start(self) -> List[str]:
        """(the agent service's start: runtime/launch.py's `upkeep`) What its launches left behind for runs that have
        ended, cleaned up -> what to say of it. Nothing by default."""
        return []

    def launch(self, run: "Run", settings: Dict[str, Any], home: str) -> "Launch":
        """The command and environment that run it once (launching.py's `Run` -> `Launch`), with what it is told
        to start first (its hook server) started; launching.LaunchError where it cannot be set up. A harness this has
        no launch for cannot be started here."""
        from .launching import LaunchError
        raise LaunchError(f"{self.label or self.name} cannot be started here: it has no launch")
    def describe(self, settings: Dict[str, Any], env: Dict[str, str]) -> List[str]:
        """For `lighthouse config`: what its settings resolve to."""
        return []
    # ---- run in a terminal: started, and what it asks there answered

    def command(self, session: str, resume: bool = False, model: Optional[str] = None,
                permission_mode: Optional[str] = None, fullscreen: bool = True,
                instructions: Optional[str] = None, cwd: Optional[str] = None) -> List[str]:
        """Its own arguments for `session` run in a terminal, after its name on ag's command line (`ag ... <name>`):
        `resume`, a session it has had before; `model`, None its own default; `permission_mode`, what it may do
        unasked ("auto", "acceptEdits", "plan", "bypassPermissions", as Claude Code names them); `fullscreen`, its
        full-screen interface where it has another; `instructions`, added to its own system prompt for this run
        (`instruction_args`); `cwd`, the directory it is started in (and runs in), for a harness that must be told it.
        The message it starts with goes after them, after `--`."""
        raise NotImplementedError(f"{self.label or self.name or 'this harness'} is not run in a terminal here")
    def trust(self, cwd: str, env: Optional[Dict[str, str]] = None) -> List[str]:
        """What makes it start in `cwd` without first asking, in its terminal, whether to trust the folder -- a question
        that holds back the message it is started with until someone answers it there. Its arguments for that (put
        before `command`'s), after doing whatever must be done before it starts; `env`, the environment it runs in.
        [] where it does not ask, or `command` already sees to it. Raises TrustError where it could not: it asks."""
        return []
    #: The environment variables a session of it sets for what it runs, saying a process runs inside that session: not
    #: passed on to another session, nor to anything a process started inside one starts as its own.
    session_env: Tuple[str, ...] = ()
    # ---- what a run is given: tools, and its edits guarded

    def mcp_args(self, name: str, url: str, token_env: Optional[str] = None) -> Optional[List[str]]:
        """Its own options that give it, for one run, the tools of an MCP server (`name`, over HTTP at `url`); None: it
        takes none here. `token_env` (contract 6): the variable of the run's environment holding its run token, which
        each call of the server carries as a bearer header (`Authorization: Bearer <token>`), read from there by the
        harness itself -- never written on its command line. A harness whose MCP config carries no header takes no
        `token_env` (written to contract 5): the runtime then puts the token in `url`'s query (runtime/launch.py's
        `mcp_args`)."""
        return None
    def unasked_args(self, server: str, tools: Sequence[str]) -> List[str]:
        """Its own options that let it call the tools `tools` of the MCP server `server` (given it by `mcp_args`)
        without asking first, whatever its permission mode -- the platform's own calls, as the agents' tools (DESIGN.md,
        "Step 26"); [] where it asks of none, or cannot be told."""
        return []
    def model_tool_name(self, server: str, tool: str) -> Optional[str]:
        """How its model calls the tool `tool` of the MCP server `server` (given it by `mcp_args`) where it is not shown
        the server's tools one by one, each with its description -- so the agent layer tells it of a tool it is to use
        (launch.py's `told_of_tools`); None where its model is shown each tool, its description with it (the contract's
        7)."""
        return None
    def named_session(self, args: List[str], session: str, env: Dict[str, str], cwd: str) -> Optional[List[str]]:
        """(contract 8, step 32.3a) Its arguments `args`, given by whoever starts it outside the platform (`lighthouse
        <harness>` in a shell), made to start a new session with the id `session`, where they open a new one of an id
        it picks itself -- so the run's token is minted for its session at launch. None: they name a session already,
        open one it can't be told the id of (a fork), or it takes no id to start with (by default: a harness that picks
        its id at its first call, `picks_session_id`, is kept under a channel of the run's instead)."""
        return None
    def own_subagents_off(self) -> List[str]:
        """Its own options that leave its own subagent tool out of one run, so that its agent starts a subagent as an
        actor, with the platform's tools (DESIGN.md, "Step 26", 4: `[agents] subagents = "actors"`); [] where it has
        none, or it cannot be turned off (Antigravity's)."""
        return []
    def edit_guard_args(self, command: str) -> List[str]:
        """Its own options that run `command` before each call of its own file-editing tools, which may refuse the edit
        (its hook: `guard_path`, `guard_refusal`); [] where it runs none."""
        return []
    def headless_args(self, session: str, resume: bool = False, model: Optional[str] = None,
                      permission_mode: Optional[str] = None, instructions: Optional[str] = None,
                      extra: Tuple[str, ...] = ()) -> List[str]:
        """Its own arguments, after its name on ag's command line, that run `session` headless (`headless`), as `command`
        takes them; `extra`, the starter's own options for this run, where the harness takes options."""
        raise NotImplementedError(f"{self.label or self.name or 'this harness'} has no headless mode here")
    def first_prompt(self, text: str) -> List[str]:
        """Its own arguments that start a session in its terminal with `text` as the first message, after `command`'s:
        by default after `--`, so the message is never read as an option."""
        return ["--", text]
    def instruction_args(self, text: str) -> List[str]:
        """Its own options that add `text` to the instructions it gives its model, for one run -- given again on each
        run, as the harness keeps none of it with the session. Raises InstructionsError where it takes none."""
        raise InstructionsError(f"{self.label or self.name or 'this harness'} takes no instructions ag can add")
    def models(self, env: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
        """The models a new session can run on, as the harness lists them: {"models": [{slug, name, description}],
        "default": the one its config names, if any}. None listed by default: it runs its own default."""
        return {"models": [], "default": None}


class CallsBase:
    """The base of a harness's calls part -- its context-management side (its plugin's `calls`): its adaptor, its
    hook, its hook servers: what every harness has unless it says otherwise."""

    #: Its adaptor: Python "module:Class", or TypeScript "path.ts:Export" (relative to the folder that holds lighthouse/):
    #: what its calls become as events, and the context back as its calls; "" for none.
    adaptor: str = ""
    #: The hook its hook server runs on each of its model calls ("module:Class"), for a harness whose calls go through
    #: one (model_calls/relays.py: one per harness kind and upstream, on its port); None: it has none (pi and opencode run
    #: the context manager inside themselves).
    hook: Optional[str] = None
    def status(self, settings: Dict[str, Any], home: str) -> List[str]:
        """For `ag status`: what its launch started that still runs (its hook servers), a line each."""
        if not self.hook:
            return []
        from lighthouse.agents.execution.model_calls.relays import HookServers
        return HookServers(home).status(self.hook)
    def stop(self, settings: Dict[str, Any], home: str) -> List[str]:
        """For `ag stop`: what `status` lists, stopped; a line each."""
        if not self.hook:
            return []
        from lighthouse.agents.execution.model_calls.relays import HookServers
        return HookServers(home).stop_all(self.hook)
    def serving(self, settings: Dict[str, Any], home: str) -> List[str]:
        """For `ag stop`: the address of each server `stop` would stop that its sessions call their model through
        ("http://127.0.0.1:<port>"), so `ag stop` can tell when it would cut off the session it runs in."""
        if not self.hook:
            return []
        from lighthouse.agents.execution.model_calls.relays import HookServers
        return [s.url for s in HookServers(home).of(self.hook)]


class MachineBase:
    """The base of a harness's machine part -- its own tools that touch a machine (its shell, its file tools) run by an
    executor app instead of by itself (DESIGN.md, "Step 23"; its plugin's `machine`): what every harness has unless it
    says otherwise -- none. A harness without one runs its own tools whatever its agent is given, and its agent's log
    says so (lighthouse/agents/execution/runtime/launch.py's `machine_of`).

    A run whose machine tools go to an executor has `Run.machine` (executor.py's Machine: the agent, the tool server
    the executor's tools are called through, their names' prefix there, where the agent works). Its harness's launch,
    once it knows its relay, gives it `machine_launch`'s options and environment, which point it at the relay's route
    for the agent (executor.py's `route`: <relay>/x/<agent>/<machine_route>); the relay serves that route with
    `machine_server`'s translation, one an agent, the executor's tools called through the relay's client of them
    (model_calls/machines.py's Executor)."""

    #: How its machine tools reach an executor, where they can: "mcp" -- stand-ins in its own tools' names, schemas and
    #: descriptions, an MCP server it is given (Claude Code's) -- or "exec", a protocol of its own for running commands
    #: and files elsewhere (Codex's exec-server); None: they cannot, it runs its own.
    machine_route: Optional[str] = None
    #: Modes in which the built-in launch exposes app tools directly, and what it tells the model in machine MCP mode.
    direct_app_tool_modes: Tuple[str, ...] = ()
    machine_mcp_instructions: str = ""

    def machine_launch(self, run: "Run", relay: str) -> Tuple[List[str], Dict[str, str], List[str]]:
        """(its own options, the environment set, notes for its log) for a run whose machine tools go to an executor
        (`run.machine`), `relay` the hook server its launch started (http://127.0.0.1:<port>), whose route for its agent
        it is pointed at: none by default."""
        return [], {}, []

    def machine_server(self, executor: Any, machine: Any) -> Any:
        """What serves its route for one agent (`machine`, executor.py's Machine), calling `executor` (anything with
        `async call(tool, args)`: the relay's Executor): for "mcp", an object with `async handle(message) -> answer or None` (one JSON-RPC message of MCP's
        streamable HTTP, answered with JSON); for "exec", one with `async serve(websocket)` (aiohttp's, one
        connection). The relay keeps one an agent while it runs."""
        raise NotImplementedError(f"{getattr(self, 'label', '') or 'this harness'} has no machine part")


class Harness(LauncherBase, TerminalBase, RecordBase, TranscriptBase, FilesBase, CallsBase, MachineBase, InfoBase, ABC):
    """One harness's rules. Subclasses implement `items` and `read`; `call` says what a request
    is (None by default: the harness's calls not known). `name` is how ag and the platform name it,
    `label` how a person does. It is its parts' bases together (contract.py: a harness's class is its parts')."""


#: Where ag's launchers point a harness's own hooks (its record's `permission_hook_settings`' url): its hook server's URL for the run, after
#: /h/<gatherer>/ (and /c/<folder>/), then this -- a path no model endpoint has (model_calls/hook.py's `reported`).
HOOK_PATH = "/ag/hooked"
#: Among a permission's keys (`permission_keys`): not a key, but a check -- the dialog's cursor is on its option that
#: denies, as its screen shows (`permission_shown`) -- the keys after it typed only then.
AT_DENY = "\x00at-deny"
#: Among a menu's keys (`pick_keys`), the same for an option: AT_OPTION, then its place.
AT_OPTION = "\x00at:"


def at_option(place: int) -> str:
    """Among a menu's keys: not a key, but a check -- its cursor is on option `place`, as its screen shows."""
    return f"{AT_OPTION}{place}"


def permission_choice(choice: Any) -> Tuple[bool, Optional[str]]:
    """(whether a permission's `choice` lets the tool run, the reader's reason when it doesn't, None for none) from
    {"allow": bool, "text": why not}. Raises AnswerError where it says neither, or the reason is not one line."""
    if not isinstance(choice, dict) or not isinstance(choice.get("allow"), bool):
        raise AnswerError('allow it or not: {"allow": true | false}')
    text = choice.get("text") if isinstance(choice.get("text"), str) and not choice["allow"] else None
    if text is not None and any(c in text for c in "\r\n\x1b"):
        raise AnswerError("why not, on one line, please")
    return choice["allow"], (text.strip() or None) if text is not None else None


def permission_summary(choice: Dict[str, Any]) -> str:
    """A permission's answer in a line, for the page: "Allowed", "Denied", "Denied: <why>"."""
    allow, why = permission_choice(choice)
    return "Allowed" if allow else f"Denied: {why}" if why else "Denied"


class Named(Harness):
    """A harness known here by its name and its look alone: its rules are elsewhere (Pi's and OpenCode's, in the
    TypeScript adaptor ag runs inside each), so what it sends reads as nothing known -- each piece OTHER."""

    def items(self, history: list) -> list:
        return list(history)

    def read(self, items: list) -> List[Part]:
        return [Part(Kind.OTHER) for _ in items]


class Facts:
    """What a harness's record says happened, besides what its model calls carry -- and what its calls and answers say
    of it besides the conversation (`Harness.derived`): each fact's type, the event it becomes in the group. Each
    fact's data:

        message_queued     queued (its key), text (as the harness keeps it), words (as the user typed it), joins_after
                           (sent after this time, it joins the turn it was written in: held, not just queued between
                           turns; None: not known): a message written while the agent works, held until it can be sent
        message_sent       queued (the key of the message_queued it was; None: sent at once, between turns), text,
                           words, how ("mid_turn": into the turn that ran; "next": as the next turn's first, once the
                           turn ended; "prompt": at once, between turns), joins (part of the turn it was written in),
                           written (when it was written)
        message_withdrawn  queued: taken back before it was sent
        asked              call (its tool call's id, or "plan:<turn>"), kind ("question" or "plan"), questions or
                           plan, async (the turn goes on while it asks), turn: what the harness asks the user in its
                           terminal -- from its record where no model call says so, else from the answer that asks;
                           or kind "permission", a tool it asks to run, as its hook reports it (`hooked`): call (the
                           ask's own key: the hook names no call), tool, said (what the call is for, in a line), input
                           (what it would run with), view (the call as ToolCall.view shows it), agent (the subagent
                           that asks; None: the session itself)
        ask_settled        call, how ("answered" or "dismissed"), result (what the harness recorded as its answer;
                           None: none, or not known yet): it no longer waits on it
        turn_stopped       how ("over", "interrupted": Esc; "error": it gave up on a model call), error, status (the
                           error's HTTP status), turn
        task_started       task, kind ("agent", "command", "monitor", "workflow"; "call": a tool call the harness moved
                           to the background itself, Claude Code's of an MCP tool), label, output (the file it writes
                           to), how ("started", "resumed"), call (the tool call that started it), waited_on (only where
                           the call said: True, the agent waits on its result to go on with its work -- tests, a build;
                           False, it is left running once its work is done -- a server, a preview, a watcher): a
                           background task it went on without
        task_ended         task, kind, status (as its notice says: "completed", "failed", "killed", "stopped"), report
                           (what an agent answered, once known)
        task_activity      task, event (a monitor's, or an agent waiting on its own background work; None: its output
                           grew): a sign that a background task lives
        name               text, by (the harness's name): the harness's own name for the session, as it made it --
                           the same event a proxy hook records of a title the harness asked for (records.py's `name`)
        todos              (step 30) its own list of what it plans to do, changed by its task tools: op ("set": items,
                           the whole list; "add": item, and done_cleared_after if the harness clears a list itself, with
                           no call to say so, that many seconds after its items are all completed -- the item then starts
                           a new list; "update": id and what changed -- status, text, active_form; status "deleted":
                           gone), each item {id, text, active_form (what it says as it does it), status ("pending",
                           "in_progress", "completed")} -- not a background task

    and one of the runtime's types, where the harness, not Lighthouse, gave the agent a message that is not the user's:

        delivered          text (as the harness sends it), sender (model/sender.py's: `scheduled`, a prompt the agent
                           scheduled for itself, as it fired): who the message is from, as a reader knows a message
                           delivered from another agent by its record (event_types.DELIVERED) -- not among ALL
    """
    MESSAGE_QUEUED = event_types.MESSAGE_QUEUED          # each the agent layer's event type (its catalog)
    MESSAGE_SENT = event_types.MESSAGE_SENT
    MESSAGE_WITHDRAWN = event_types.MESSAGE_WITHDRAWN
    ASKED = event_types.ASKED
    ASK_SETTLED = event_types.ASK_SETTLED
    TURN_STOPPED = event_types.TURN_STOPPED
    TASK_STARTED = event_types.TASK_STARTED
    TASK_ENDED = event_types.TASK_ENDED
    TASK_ACTIVITY = event_types.TASK_ACTIVITY
    NAMED = event_types.NAME
    TODOS = event_types.TODOS
    ALL = event_types.HARNESS_FACTS
    DELIVERED = event_types.DELIVERED                    # (the runtime's: not the harness's own, not among ALL)


#: (step 30) The states an item of an agent's own list is in (Facts.TODOS), as every harness's are said.
TODO_STATUSES = ("pending", "in_progress", "completed")


def todo_item(id: Any, text: Any, active_form: Any = None, status: Any = None) -> Dict[str, Any]:
    """One item of an agent's own list (Facts.TODOS), whichever harness's tool said it: its id (as text), what it is,
    what the agent says as it does it (None: nothing of its own), its status (TODO_STATUSES; "pending" for any other)."""
    s = str(status or "pending")
    return {"id": str(id), "text": " ".join(str(text or "").split())[:300],
            "active_form": " ".join(str(active_form).split())[:300] if active_form else None,
            "status": s if s in TODO_STATUSES else "pending"}


@dataclass
class Fact:
    """One thing a harness's record says happened: its `type` (of Facts), `key` -- what makes it the same fact when
    the record is read again: the line that says it, by its place in the file and its bytes (`follow`) -- `at`, when it
    happened as the record says (seconds since the epoch; None: not said), and `data`, as Facts has it."""
    type: str
    key: str
    at: Optional[float]
    data: Dict[str, Any] = field(default_factory=dict)
    #: (2026-12-10) its key the same wherever it is read -- a task's end by its notice's words -- not its record's line:
    #: stored under the id a derived fact of that key has (records.py's `fact`), so the two are one event
    shared: bool = False


class Follower:
    """A harness's record of one session, read as it grows: `take` each line it `wanted`, in order -- what it keeps
    between lines (a queue, the questions open) its own -- and `due`, what is known only once time has passed with
    no line to say otherwise. A subclass gives `take`, and `wanted` where most lines are not worth parsing.

    A record that is not a file of lines (agy's, a database whose rows change in place) is read by the follower
    itself: it gives `read_on`, `stamp` and `anew`, and says it is one (`database`), so its reads go off the hook's
    loop."""

    #: Whether its record is a database it reads itself (`read_on`), not a file of lines.
    database = False

    def stamp(self, path: str) -> Optional[Tuple[int, int, int]]:
        """What tells the record changed since it was last read: (inode, size, mtime in ns) of its file; None when it
        is not there. The third is when it was last written."""
        try:
            st = os.stat(path)
        except OSError:
            return None
        return st.st_ino, st.st_size, st.st_mtime_ns

    def anew(self, now: Tuple[int, int, int], seen: Tuple[int, int, int], offset: int) -> bool:
        """Whether the record was written anew since it was `seen` (`stamp`'s), so to be read again from its start:
        another file at its path, or a shorter one than was read (`offset`)."""
        return now[0] != seen[0] or now[1] < offset

    def read_on(self, path: str, offset: int) -> Tuple[List["Fact"], int]:
        """(its facts past `offset`, where the next read goes on from): its whole lines (`follow`), by default."""
        return follow(path, self, offset)

    def wanted(self, line: bytes) -> bool:
        return True

    def take(self, line: bytes, at: str) -> List[Fact]:
        """The facts `line` says; `at` names the line (`follow`), the key of each fact it gives."""
        return []

    def due(self, now: float) -> List[Fact]:
        """The facts that came due by `now` (time.time())."""
        return []


CHUNK = 1 << 22                 # a record is read this much at a time


def follow(path: str, follower: Follower, offset: int = 0) -> Tuple[List[Fact], int]:
    """(the facts of every whole line of `path` past `offset`, where the next read goes on from): a line still being
    written is read with the next. A line longer than CHUNK is skipped (no line worth reading is that long). Each line
    is named by its place in the file and a checksum of its bytes ("<offset>.<crc32>"): read again, the same line is
    the same; a file written anew has other lines at the same places."""
    facts: List[Fact] = []
    try:
        size = os.path.getsize(path)
        with open(path, "rb") as fh:
            fh.seek(offset)
            while offset < size:
                chunk = fh.read(min(CHUNK, size - offset))
                end = chunk.rfind(b"\n") + 1
                if not end:
                    if len(chunk) < CHUNK:
                        break                                   # a line still being written
                    end = len(chunk)                            # a line longer than CHUNK: not one to read
                at = offset
                for line in chunk[:end].split(b"\n")[:-1]:
                    if line.strip() and follower.wanted(line):
                        facts += follower.take(line, f"{at}.{zlib.crc32(line):08x}")
                    at += len(line) + 1
                offset += end
                fh.seek(offset)
    except OSError:
        pass
    return facts, offset


def seconds(stamp) -> Optional[float]:
    """An ISO 8601 time as a record writes it ("2026-10-26T12:00:00.000Z"), in seconds since the epoch; None if not one."""
    try:
        got = datetime.fromisoformat(str(stamp).replace("Z", "+00:00"))
    except ValueError:
        return None
    return (got if got.tzinfo else got.replace(tzinfo=timezone.utc)).timestamp()


def tool_title(name: str) -> str:
    """A tool's name as a person reads it: an MCP server's tool (mcp__<server>__<tool>) as "<server> · <tool>"."""
    m = re.match(r"^mcp__([^_]+(?:_[^_]+)*)__(.+)$", name or "")
    return f"{m.group(1)} · {m.group(2)}" if m else name or "tool"


def other_view(name: str, title: Optional[str] = None, arg: Optional[str] = None) -> Dict[str, Any]:
    """The view of a tool its harness's rules show no other way (Shape.OTHER)."""
    return {"shape": Shape.OTHER, "title": title or tool_title(name), **({"arg": arg} if arg is not None else {})}


def ask_arg(ask: Optional[dict]) -> Optional[str]:
    """What a call that asks the user asks, in a line: its first question, and how many more; None for a plan."""
    qs = (ask or {}).get("questions") or []
    if not qs:
        return None
    first = str(qs[0].get("question") or qs[0].get("title") or "").strip().split("\n")[0][:160]
    return first + (f" + {len(qs) - 1} more" if len(qs) > 1 else "")


def _said(reply: List[Part]) -> Optional[str]:
    text = "\n".join(p.text or "" for p in reply if p.kind == Kind.AGENT).strip()
    return text or None


def output_of(value: Any) -> str:
    """A tool result's words, as a reader sees them: a string, or the text of its blocks ("[image]" for an image,
    "Loaded <tool>" for a tool a tool search loaded)."""
    if isinstance(value, str):
        return value
    if isinstance(value, list):
        words = []
        for b in value:
            if isinstance(b, str):
                words.append(b)
            elif isinstance(b, dict):
                if isinstance(b.get("text"), str):
                    words.append(b["text"])
                elif b.get("type") in ("image", "input_image"):
                    words.append("[image]")
                elif b.get("type") == "tool_reference" and b.get("tool_name"):    # tool search: a tool loaded
                    words.append(f"Loaded {b['tool_name']}")
        return "\n".join(words)
    if isinstance(value, dict):
        for k in ("output", "content", "text"):
            if k in value:
                return output_of(value[k])
    return "" if value is None else json.dumps(value, ensure_ascii=False)
