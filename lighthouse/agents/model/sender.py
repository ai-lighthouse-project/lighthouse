"""Who a message an agent was given is from, where Lighthouse delivered it from another agent or an app (DESIGN.md, "As
built (22.4b)"; an app's, step 30): data, written where it is delivered -- execution's `send` is given it, and keeps it in the receiver's
channel as the runtime's `delivered` record (runtime/actions.py) -- and read back as data by Chat, `lighthouse actors` and
the policies. What the receiving model reads is the envelope round the message (service/messages.py's `envelope`,
`update`), the same words as before; nothing reads the envelope back but knowledge's one reader of it
(knowledge/history/senders.py), for a message delivered before step 22.4b, which has no record.

A Sender is a dict, as JSON carries it, its keys in this order (the envelope's reader of before gave the same):

    from     ACTOR: another actor's message; COORDINATOR: a coordinator agent's; UPDATE: a watch's news (`lighthouse
             actors when`) -- no one's message, about the actor watched; APP: an app's own message (not the user's words
             it carries): the executor's note of a background command's end, say; SCHEDULE: a prompt the agent
             scheduled for itself (Claude Code's ScheduleWakeup, CronCreate, /loop), given to it as it fired -- no one's
             message either, though its harness sends it as the user's: its record of the session alone tells it apart
             (harnesses/claude/record.py)
    id       the sender's id: an actor's, a coordinator agent's (None: one from before coordinator agents named theirs,
             answered to `coordinator`); news: the actor watched; an app's: its name; a schedule's: its task's, as the
             harness names it (None: none)
    name     an actor's name, None for none; a coordinator agent's: None; news: the actor watched's; an app's: None; a
             schedule's: None
    over     a coordinator agent's: the label of the scope it is over ("everything", a folder's path; None: none)
    how      news: what became of the actor watched ("its turn is over", ...)
    watch    news: the watch's number
    kind     an app's: which of the messages its manifest declares (`[[messages]]`) this one is (None: none it names)
    fields   an app's: that message's data, by name -- what Chat fills the kind's line with (plain text, never markup)
    by_user  an app's: whether its words are the user's own, which the app carries (a Notes line the user sends:
             true) -- else the app's own (the executor's note of a command's end: false); what counts as a turn the
             user started (the Finished mark) reads it
    shared   (apps protocol 1.16) an app's, as its manifest declares the kind, none where it says nothing: what the
             group's other agents are shown of it in their contexts -- "line" (a request the user made in the app:
             its `line` alone), "none" (the app's own work: nothing); the context policy reads it (SHARED)
    kept     (1.16) an app's: "line" -- once the turn it started is over, its agent's own history keeps its `line` and
             the agent's answer, not its words (KEPT)
    line     (1.16) with either: the line they show, the app's label and its kind's line filled from its fields
    text     the message's own words, as the sender gave them (news: what follows its first line)

Standard library only.
"""

from typing import Any, Dict, Optional

ACTOR, COORDINATOR, UPDATE, APP, SCHEDULE = "actor", "coordinator", "update", "app", "schedule"
FROM = (ACTOR, COORDINATOR, UPDATE, APP, SCHEDULE)
#: (1.16) An app's message's classes, as its manifest declares its kind: `shared`'s and `kept`'s values.
SHARED, KEPT = ("line", "none"), ("line",)
LINE_MOST = 400                     # the most of a stamped line kept (the platform's is at most 300, after the label)

Sender = Dict[str, Any]


def actor(id: str, name: Optional[str], text: str) -> Sender:
    """Another actor's message: its id, its name (none: None), the words it sent."""
    return {"from": ACTOR, "id": id, "name": name or None, "text": text.strip()}


def coordinator(id: Optional[str], over: Optional[str], text: str) -> Sender:
    """A coordinator agent's message: its id (None: one that names none), the label of its scope (none: None)."""
    return {"from": COORDINATOR, "id": id or None, "name": None, "over": over or None, "text": text.strip()}


def news(watch: int, target: str, name: Optional[str], how: str, text: str) -> Sender:
    """A watch's news: the actor watched (its id, its name), what became of it, the watch's number, what follows."""
    return {"from": UPDATE, "id": target, "name": name or None, "how": how, "watch": int(watch), "text": text.strip()}


def app(name: str, kind: Optional[str], fields: Optional[Dict[str, Any]], text: str,
        by_user: bool = False, classes: Optional[Dict[str, Any]] = None) -> Sender:
    """An app's message: the app's name, which of its declared messages it is (None: none), that message's data
    (`fields`: each value as JSON carries it), whether its words are the user's own it carries (`by_user`; else the
    app's own), (1.16) its kind's `shared` and `kept` with their `line`, as the platform stamped them from the app's
    manifest (`classes`: each kept only as the protocol allows it, none of them for the user's own words), the words
    the agent was given."""
    out: Sender = {"from": APP, "id": name, "name": None, "kind": kind or None, "fields": dict(fields or {}),
                   "by_user": bool(by_user)}
    given = classes or {}
    if not by_user and (given.get("shared") in SHARED or given.get("kept") in KEPT):
        if given.get("shared") in SHARED:
            out["shared"] = given["shared"]
        if given.get("kept") in KEPT:
            out["kept"] = given["kept"]
        line = given.get("line")
        out["line"] = " ".join(line.split())[:LINE_MOST] if isinstance(line, str) else ""
    out["text"] = text.strip()
    return out


def scheduled(task: Optional[str], text: str) -> Sender:
    """A prompt the agent scheduled for itself, given to it as it fired: its task's id as the harness names it (none:
    None), the prompt."""
    return {"from": SCHEDULE, "id": task or None, "name": None, "text": text.strip()}


def is_notice(sender: Optional[Sender]) -> bool:
    """Whether a message from `sender` tells the agent something rather than asks it anything: a watch's news, an app's
    own message (not the user's words it carries), or a prompt it scheduled for itself -- which what an agent was last
    ASKED leaves out (knowledge's home records: `last_user_message`). The user's own (None), another actor's and a
    coordinator agent's are asks."""
    if not isinstance(sender, dict):
        return False
    return sender.get("from") in (UPDATE, SCHEDULE) or (sender.get("from") == APP and sender.get("by_user") is not True)


def is_sender(value: Any) -> bool:
    """Whether `value` is a Sender as a record or an answer carries it (JSON's: a dict with a known `from`)."""
    return isinstance(value, dict) and value.get("from") in FROM  # pyright: ignore[reportUnknownMemberType]
