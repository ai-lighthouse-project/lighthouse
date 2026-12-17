"""A panel made on the fly for what an agent's terminal asks that no rule of its harness knows (a menu a new version
draws, a login, a wizard): one call to the group's model over the terminal's screen, at a low thinking effort, answered
with what fills a fixed template -- a short list of options, in the screen's order, the place of the one its cursor is
on (or the single key the screen names for each), and at most one field for words to type. The keys are worked out here
(`parse`): the model counts nothing. It is an ask like the others (the model's DIALOG, with `panel`: knowledge's status.py `shown_ask`), drawn
by Chat's card as a menu's options are, and answered by the option's keys typed into the terminal (runner.py's
`_panel_answer`). The keys never leave the runtime: the page names an option by its place.

Made only as a message waits for a terminal whose message box does not have the keys, and nothing else says why
(runner.py's `_want_panel`): the harness's own rules, and what its hooks record, come first. What does not fit the
template (a list that scrolls, several fields, boxes to tick) the model says so of, and no options are offered: the card
says to answer it in the terminal.

    signature(lines)        what a screen says, by its letters alone: the same while only a spinner or a clock moves
    prompt(label, lines)    what the model is given of the screen
    parse(output)           the model's answer read: {title, question, options, details, keys, field, secret,
                            field_keys, unfit}; None where it says nothing is asked
    make(group, agent, label, lines)   the model asked (the runtime's jobs.py), its answer parsed -> (panel or None,
                            why not)
    typed(keys, text)       an option's keys (key names, single characters, "{text}" for the words typed) as the
                            strings to type; AnswerError where one is no key
"""

import json
import re
from typing import Any, Dict, List, Optional, Tuple, cast

from lighthouse.agents.execution.harnesses import AnswerError
from lighthouse.agents.model.agent import GroupId

MODEL_WAIT = 60.0            # how long the model has to answer before the panel is given up on
EFFORT = "low"               # how hard it thinks: a screen read into a list, nothing to reason out
SCREEN_ROWS = 60             # of the screen, its last rows that are not blank, at most
OPTIONS_MOST = 10            # the options a panel offers, at most: more, and it does not fit
LABEL_MOST, DETAIL_MOST = 80, 160
TEXT_MOST = 2000             # words typed into its field, at most
KEYS_MOST = 40               # keys one option types, at most
TEXT = "{text}"              # in a field's keys: where the words typed go

#: The keys an option may name, and what each types.
KEYS: Dict[str, str] = {
    "enter": "\r", "return": "\r", "esc": "\x1b", "escape": "\x1b", "tab": "\t", "shift+tab": "\x1b[Z",
    "space": " ", "backspace": "\x7f", "delete": "\x1b[3~", "up": "\x1b[A", "down": "\x1b[B", "right": "\x1b[C",
    "left": "\x1b[D", "home": "\x1b[H", "end": "\x1b[F", "pageup": "\x1b[5~", "pagedown": "\x1b[6~",
    **{f"ctrl+{chr(c)}": chr(c - 96) for c in range(ord("a"), ord("z") + 1)},
}

SYSTEM = """You read the screen of a terminal that runs a coding agent's CLI and say what it asks, as JSON. A person \
wants to send the agent a message, but the CLI's message box does not have the keyboard: the screen shows something \
else. Answer with one JSON object and nothing else: no markdown, no code fence.

If the screen is not waiting for the person (it is starting, loading or working, or at its normal message box):
{"asks": false}

If it asks something that fits this template -- at most 10 options, all visible on the screen, and at most one text field:
{"asks": true, "fits": true, "title": "<a few words>", "question": "<the question as the screen puts it, one line>",
 "options": [{"label": "<the option as the screen words it>", "detail": "<its description on the screen, or empty>", \
"key": "<the single key the screen says picks it, or empty>"}],
 "cursor": <the place in "options", counting from 0, of the option the screen's cursor or highlight is on now; null \
if the screen has no cursor on its options>,
 "cancel": "<the key the screen says cancels or goes back: esc, q, ctrl+c; or empty>",
 "field": null}
Where it wants words typed, "options" is [] and "field" is {"label": "<what to type>", "secret": <true for a password \
or key>}.

If it asks something that does not fit (a list that scrolls or has more than 10 options, several fields, boxes to \
tick, anything else):
{"asks": true, "fits": false, "title": "<a few words>", "question": "<one line>", "why": "<why, a few words>"}

Rules:
- List every option the screen lists as a row, in the screen's order, top to bottom, leaving none out: a row that \
says cancel, no, back or exit is an option like the others. "cancel" is only for a key the screen's hints name \
(such as "esc to cancel"); never add a row for it.
- A cursor is a marker in front of one option (❯, >, ›, *, an arrow) or a highlight. Copy nothing but its place.
- "key" is only for a key the screen itself names for that option: y, n, a, a digit where the screen says digits \
pick. Otherwise leave it empty.
"""

#: The keys a screen may name to cancel, and what the panel calls the option.
CANCELS = ("esc", "escape", "q", "ctrl+c")
FIELD_KEYS = [TEXT, "enter"]     # a field's words typed, then Enter


def signature(lines: List[str]) -> str:
    """What a screen says, by its letters alone (lower case, in order): a spinner turning, a clock counting or a
    cursor moving leaves it as it was."""
    return re.sub(r"[^a-z]+", " ", "\n".join(lines).lower()).strip()


def prompt(label: str, lines: List[str]) -> str:
    """What the model is given: whose terminal it is, and its screen -- its rows that are not blank, the last
    SCREEN_ROWS of them, each as drawn."""
    rows = [line.rstrip() for line in lines if line.strip()][-SCREEN_ROWS:]
    return f"The CLI: {label}\n\nIts screen now, between the markers:\n<<<SCREEN\n" + "\n".join(rows) + "\nSCREEN>>>\n"


def _line(value: Any, most: int) -> str:
    return " ".join(str(value or "").split())[:most]


def parse(output: str) -> Optional[Dict[str, Any]]:
    """The model's answer read: {title, question, options (their labels), details (a line about each), keys (each
    option's, worked out here), field (its label, or None), secret, field_keys, unfit (why it does not fit the
    template, "" where it does)}. None where it says nothing is asked, or its answer is not the JSON asked for.

    The model names no keys but one a screen names itself: where the screen has a cursor on its options (`cursor`,
    the place of the one it is on), each option's keys are the arrows from there to it, then Enter; where it has
    none, the single key the screen names for the option (`key`), and an option with none is left out. What cancels
    (`cancel`, a key its hints name) is the last option, "Cancel" -- unless a row of its own is called that. None left and no field: unfit."""
    found = re.search(r"\{.*\}", output or "", re.S)
    try:
        read: Any = json.loads(found.group(0)) if found else None
    except ValueError:
        return None
    if not isinstance(read, dict):
        return None
    said = cast(Dict[str, Any], read)
    if said.get("asks") is not True:
        return None
    panel: Dict[str, Any] = {"title": _line(said.get("title"), LABEL_MOST), "question": _line(said.get("question"), 200),
                             "options": [], "details": [], "keys": [], "field": None, "secret": False,
                             "field_keys": [], "unfit": ""}
    if said.get("fits") is not True:
        panel["unfit"] = _line(said.get("why"), 120) or "it does not fit a simple panel"
        return panel
    listed: Any = said.get("options")
    options: List[Dict[str, Any]] = [cast(Dict[str, Any], o) for o in cast(List[Any], listed)
                                     if isinstance(o, dict)] if isinstance(listed, list) else []
    at: Any = said.get("cursor")
    cursor: Optional[int] = at if isinstance(at, int) and not isinstance(at, bool) and 0 <= at < len(options) else None
    for place, o in enumerate(options):
        label, key = _line(o.get("label"), LABEL_MOST), str(o.get("key") or "").strip()
        if cursor is not None:
            away = place - cursor
            keys = ["down"] * away + ["up"] * -away + ["enter"]
        elif len(key) == 1 and key > " " and key != "\x7f":
            keys = [key]
        else:
            continue
        if label and len(keys) <= KEYS_MOST:
            panel["options"].append(label)
            panel["details"].append(_line(o.get("detail"), DETAIL_MOST))
            panel["keys"].append(keys)
    cancel = str(said.get("cancel") or "").strip().lower()
    if cancel in CANCELS and panel["options"] and "cancel" not in (o.lower() for o in panel["options"]):
        panel["options"].append("Cancel")
        panel["details"].append("")
        panel["keys"].append([cancel])
    wanted: Any = said.get("field")
    if isinstance(wanted, dict):
        field = cast(Dict[str, Any], wanted)
        panel["field"] = _line(field.get("label"), LABEL_MOST) or "Your answer"
        panel["secret"], panel["field_keys"] = field.get("secret") is True, list(FIELD_KEYS)
    if len(panel["options"]) > OPTIONS_MOST + 1:
        panel.update(options=[], details=[], keys=[], field=None, field_keys=[], unfit="it has too many options")
    elif not panel["options"] and panel["field"] is None:
        panel["unfit"] = "the model named nothing to pick or type"
    return panel


def ask_model(group: GroupId, agent: str, system: str, said: str) -> Tuple[str, str]:
    """The group's model asked once, at EFFORT, as a job of the runtime's (jobs.py): (its answer, its error)."""
    from lighthouse.agents.execution.runtime import jobs
    job = jobs.complete(group, said, system, purpose="terminal_panel", agent=agent, effort=EFFORT)
    done = jobs.job(job.id, wait=MODEL_WAIT)
    if done is None or done.running:
        jobs.stop_job(job.id)
        return "", f"the model did not answer in {MODEL_WAIT:g}s"
    return done.output or "", done.error or ""


def make(group: GroupId, agent: str, label: str, lines: List[str]) -> Tuple[Optional[Dict[str, Any]], str]:
    """A panel for the screen `lines` of `agent`'s terminal (its harness `label`): (the panel, "") -- or (None, why
    not: the model's error, or that it sees nothing asked)."""
    output, error = ask_model(group, agent, SYSTEM, prompt(label, lines))
    if error and not output:
        return None, error
    panel = parse(output)
    return (panel, "") if panel is not None else (None, "the model sees nothing asked on its screen")


def typed(keys: Any, text: Optional[str] = None) -> List[str]:
    """An option's keys as the strings to type, one at a time: each key by its name (KEYS), a single character as it
    is, "{text}" as `text` (the words typed into its field: no control characters, TEXT_MOST at most). AnswerError:
    none, too many, one that is no key, or "{text}" with no words given."""
    named = cast(List[Any], keys) if isinstance(keys, list) else []
    if not named or len(named) > KEYS_MOST:
        raise AnswerError("no keys to type")
    out: List[str] = []
    for k in named:
        name = str(k)
        if name == TEXT:
            words = "".join(ch for ch in str(text or "") if ch >= " " and ch != "\x7f")[:TEXT_MOST]
            if not words.strip():
                raise AnswerError("type an answer first")
            out.append(words)
        elif name.lower() in KEYS:
            out.append(KEYS[name.lower()])
        elif len(name) == 1 and name >= " " and name != "\x7f":
            out.append(name)
        else:
            raise AnswerError(f"a key the platform does not type: {name[:20]!r}")
    return out
