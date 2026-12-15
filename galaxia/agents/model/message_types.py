"""What an agent says a message of its is (DESIGN.md, "message type"). Every agent is told (the platform's told.ts,
CHAT) that its turn's last message, after its last tool call, is its reply, always shown -- and to say anything before
it, while it still has tool calls to make, through the platform's tool chat_say, its type an argument (`said`): a model
may give back the words it writes between tool calls only as a summary of them (Claude Opus 5.5's progress updates),
and a tool call's input it gives back whole.

    persistent_message   what the user needs even if they didn't care how the agent did its work or what it was doing
                         at any moment: shown whole where it came (Chat folds it only with its turn)
    progress_update      what the user would want only while watching the agent work: folded once it is past

What a turn keeps (`kept`): its persistent messages, and its last message where that gave no type -- its reply, which
is persistent. A message before the last that gave no type (an agent that wrote it plain, or one started before
chat_say) folds; a turn whose last message is a chat_say call keeps that call's type. Chat's fold (laid.ts),
`galaxia actors show`'s latest words (service/listing.py) and the context policies' reading of a turn read it so.

A call of chat_say ({text, type}) is the agent's message wherever it is read: knowledge/history/parts.py makes its part
a text of the agent's with its `message_type`, and the context policies read it as one (`said_in`: a call as the log's
readable text writes it). A call whose type is not one of TYPES, or whose text is empty, is the platform's to refuse,
and stays a call.

The marker of old -- until chat_say, agents began each message with `[type=persistent_message]` or
`[type=progress_update]`, and sessions started before it still do -- is still read: it counts only at the very start of
a message (spaces before it aside), and only as one of these two; then it is taken off the message's words wherever
they are shown (`unmarked`: knowledge/history/parts.py's text parts, which every view reads), and the type goes beside
them (a text part's `message_type`). The stored event keeps it. Standard library only."""

import json
import re
from typing import Any, Dict, List, Optional, Sequence, Tuple, cast

PERSISTENT_MESSAGE = "persistent_message"
PROGRESS_UPDATE = "progress_update"
#: The message types an agent may give.
TYPES = (PERSISTENT_MESSAGE, PROGRESS_UPDATE)

#: A marker at a message's very start: `[type=<one of TYPES>]` (spaces inside and before it let be), and the blank lines
#: after it, which go with it.
MARKER = re.compile(r"\A\s*\[\s*type\s*=\s*(persistent_message|progress_update)\s*\][ \t]*(?:\r?\n)*")


def unmarked(text: Optional[str]) -> Tuple[Optional[str], Optional[str]]:
    """A message's words -> (its type: one of TYPES, None where it gives none; its words without the marker). A marker
    anywhere but at the start, or not one of TYPES, is no marker: the words come back as they are."""
    if not isinstance(text, str):
        return None, text
    m = MARKER.match(text)
    if m is None:
        return None, text
    return m.group(1), text[m.end():]


def kept(said: Sequence[Tuple[Optional[str], str]]) -> List[str]:
    """What a turn keeps of its messages, in order (`said`: (type -- None where it gave none -- , words) each): the words
    of each persistent one, and of its last one where that gave no type (its reply: persistent). [] where neither."""
    out = [words for typed, words in said if typed == PERSISTENT_MESSAGE]
    if said and said[-1][0] is None:
        out.append(said[-1][1])
    return out


#: The platform's tool for a message before a turn's last one (its told.ts's chat_say), by its name after any MCP
#: server's prefix (mcp__ag-apps__chat_say, ag-apps.chat_say, ag-apps/chat_say).
SAY = "chat_say"
#: The platform's tool that runs a Python program calling the agent's tools (its agents/exec.ts's EXEC: DESIGN.md,
#: "Step 33"), by its name after any MCP server's prefix.
EXEC = "galaxia_exec"
#: (RENAME.md, stage C1) Its name since the rename to Lighthouse: what an agent launched since is listed it by and told
#: (the platform's shared/names_now.ts), EXEC inside and to an agent launched before. A call of either is a program's.
EXEC_NOW = "lighthouse_exec"
EXECS = (EXEC, EXEC_NOW)
#: A call as the log's readable text writes it, whatever the harness: `<name>(<its input as JSON>)`.
CALL_TEXT = re.compile(r"\A\s*([\w.\-/]+)\((.*)\)\s*\Z", re.S)


def bare(name: Any) -> str:
    """A tool's own name, after any MCP server's prefix (mcp__<server>__, <server>., <server>/)."""
    text = str(name or "")
    return re.split(r"__|[./]", text)[-1] if text else ""


def said(name: Any, given: Any) -> Optional[Tuple[str, str]]:
    """A call of chat_say (`name`, after any MCP prefix; `given`, its input: an object, or its JSON) -> (its type: one
    of TYPES, its words); None for another tool's call, or one whose type is not one of TYPES or whose text is empty."""
    if bare(name) != SAY:
        return None
    if isinstance(given, str):
        try:
            given = json.loads(given)
        except ValueError:
            return None
    if not isinstance(given, dict):
        return None
    fields = cast(Dict[str, Any], given)
    typed, words = fields.get("type"), fields.get("text")
    if not isinstance(typed, str) or typed not in TYPES or not isinstance(words, str) or not words.strip():
        return None
    return typed, words


def said_in(text: Optional[str]) -> Optional[Tuple[str, str]]:
    """`said` of a call as the log's readable text writes it (`CALL_TEXT`); None for any other text."""
    m = CALL_TEXT.match(text or "")
    return said(m.group(1), m.group(2)) if m else None


def told(name: str) -> str:
    """The rule, as an agent is told it where its model is not shown chat_say's own description (the platform's tool
    list gives it there): Codex's code mode, which shows an MCP server only as a namespace (its harness's
    `model_tool_name` -- `name`, the tool as its model calls it: runtime/launch.py's `told_of_tools`)."""
    return (f"Your messages to the user before your turn's last one go through the platform's tool chat_say: call "
            f"`{name}({{text, type}})` with your words, together with your next tool call, rather than writing them as "
            f"a message -- what you write between tool calls is not shown to the user as a message. The tool is there "
            f"as written here: no need to look it up. `type` is "
            f"\"{PERSISTENT_MESSAGE}\" for what the user needs to know even if they didn't care how you did it or what you "
            f"were doing at any point in time (Chat always shows it), or \"{PROGRESS_UPDATE}\" for what they would only "
            f"want to know while waiting and watching you work (Chat folds it once it is past). Use "
            f"\"{PERSISTENT_MESSAGE}\" for a message that gives the user information -- facts, data or decisions -- "
            f"rather than just being about your progress: a long message that holds information should likely be a "
            f"\"{PERSISTENT_MESSAGE}\". Your turn's last message, after your last tool call, is your reply: write it "
            f"as a message, as always.")
