"""The envelope a message between agents goes in, and a watch's news (DESIGN.md, "Step 19b": coordination): written
for the receiver -- what its model reads -- with who it is from as data beside it (model/sender.py's Sender), which the
runtime keeps with the message as it delivers it (its `delivered` record) and every reader reads in place of the
envelope (DESIGN.md, "As built (22.4b)"). The envelope's one reader is knowledge's (knowledge/history/senders.py), for a
message delivered before there was a record of who it is from.

    envelope(said, text)       `text` as the receiver gets it: its first line who it is from and how to answer, a
                               blank line, the message -- from a coordinator agent (its scope's label, its id) or from
                               another actor (its id, its name)
    sender_of(said, text)      who that message is from, as data: the Sender its envelope says
    update(n, target, name, how, text)   a watch's news: which watch, what became of the actor watched, then `text`
    news(n, target, name, how, text)     the Sender of that news
    unwrapped(text, sender)    a message as a list says it: by whom it is from (its Sender, knowledge's), then its words
    lead(folder)               what an actor made the coordinator agent of its subagents' folder is told, in the answer
                               to the start that made it one (DESIGN.md, "Step 26": a lead)
    as_subagent(text, stay)    a subagent's first message: its task, then the note telling it that it is one (SUBAGENT,
                               or SUBAGENT_STAYS for one started to stay)
"""

import json
from typing import Any, Dict, Optional

from lighthouse.agents.model import sender as senders
from lighthouse.agents.model.sender import Sender
from lighthouse.agents.organization.reach import ALIASES   # what `send`, `show` and `when` take for a coordinator agent

# The envelope a message goes in, its first line saying who it is from and how to answer, then a blank line, then the
# message: from a coordinator agent (the node it is over, `everything` or its label as JSON, and its id to answer to),
# or from another agent (its id, and its name as JSON; "actor" before DESIGN.md's "Agent, not actor"). A watch's news
# (`update`) is no one's message: its first line says which watch and what became of the agent watched, then what it
# was asked and said last, and the watcher's note.
# (Their words are what the receiving model reads, and what an older message is read back by: knowledge's senders.py,
# which reads the command's names before as well: lighthouse, ag.)
FROM_COORDINATOR = 'Message from the coordinator agent{over} (answer it with: lighthouse agents send {id} "..."):'
FROM_ACTOR = 'Message from agent {id}{name} (answer it with: lighthouse agents send {id} "..."):'
UPDATE_HEAD = "Update (you asked with `lighthouse agents when`, watch {n}): agent {id}{name} is done: {how}."
# What a lead is told as a subagent's start makes it one: no restart, nothing at launch (organization's roles.py `lead`)
LEAD = ("You now lead your subagents: they are in the folder {folder}, and you are its coordinator agent. Wait on "
        "them, or be told as each is done; follow up with them; settle their conflicts -- and go on with your own "
        "task. A subagent is closed once it has answered, unless you started it with `stay`: then close it yourself "
        "once you are done with it, unless the user has interacted with it (agents_show says `touched` true).")

# What the asker is told where a new actor could not be put where the application said (`unfiled`)
UNFILED = "It was not put where it was to go ({why}): it was started all the same, at the list's top."

# What a subagent is told under its task, in its first message (`as_subagent`): that it is one, and what it does once
# it has answered -- the actor guide's "if you are a subagent yourself" (model/actor_guide.py) then knows it
SUBAGENT = ("(You are its subagent: it started you for this task. Your final reply is your answer: it reaches the "
            "agent that started you, so don't also send it as a message. Once you have answered you are closed: no "
            "need to close yourself.)")
# ... and one started to stay (`agents_new`'s `stay`): open after its answer, for what its starter asks next
SUBAGENT_STAYS = ("(You are its subagent: it started you for this task, to stay -- once you have answered you stay "
                  "open for what it asks next, until it closes you. Your final reply is your answer: it reaches the "
                  "agent that started you, so don't also send it as a message.)")

__all__ = ["ALIASES", "FROM_ACTOR", "FROM_COORDINATOR", "LEAD", "SUBAGENT", "SUBAGENT_STAYS", "UPDATE_HEAD",
           "as_subagent", "envelope",
           "lead", "news", "sender_of", "unwrapped", "update"]


def envelope(said: Dict[str, Any], text: str) -> str:
    """`text` as the receiver gets it, from `said`: {"kind": "coordinator", "id": its id, "over": the label of its scope
    (its scope's label; "everything" for all)}, or {"kind": "actor", "id": its id, "name": its name or None}
    (organization's reach.py `sender`)."""
    if said["kind"] == "coordinator":
        over = said.get("over")
        head = FROM_COORDINATOR.format(over="" if not over else " over the folder " + json.dumps(over), id=said.get("id") or "coordinator")
    else:
        head = FROM_ACTOR.format(id=said["id"], name=f", {json.dumps(said['name'])}" if said.get("name") else "")
    return f"{head}\n\n{text.strip()}"


def sender_of(said: Dict[str, Any], text: str) -> Sender:
    """Who the message `envelope(said, text)` is from, as data -- what its envelope says, and so what knowledge's
    reading of one of before gives: a coordinator agent's id None where it names an alias of one."""
    if said["kind"] == "coordinator":
        reply: Optional[str] = said.get("id") or None
        return senders.coordinator(None if reply is None or reply.lower() in ALIASES else reply, said.get("over"), text)
    return senders.actor(said["id"], said.get("name"), text)


def update(n: int, target: str, name: Optional[str], how: str, text: str) -> str:
    """A watch's news, watch `n`'s: the actor `target` (its `name`) is done (`how`), then `text`."""
    head = UPDATE_HEAD.format(n=n, id=target, name=f" ({json.dumps(name)})" if name else "", how=how)
    return f"{head}\n\n{text.strip()}" if text.strip() else head


def news(n: int, target: str, name: Optional[str], how: str, text: str) -> Sender:
    """The Sender of `update(n, target, name, how, text)`."""
    return senders.news(n, target, name, how, text)


def as_subagent(text: str, stay: bool = False) -> str:
    """A subagent's first message: `text`, its task, then SUBAGENT (SUBAGENT_STAYS: one started to stay) -- the words
    the envelope wraps and its Sender's `text` alike, so what it was told is what every reader shows."""
    return f"{text.strip()}\n\n{SUBAGENT_STAYS if stay else SUBAGENT}"


def unfiled(why: str) -> str:
    """What the asker is told where the application refused to put a new actor where it said it would (its `placed`:
    a folder deleted meanwhile, say) -- started all the same, at the list's top (UNFILED)."""
    return UNFILED.format(why=why.strip() or "refused")


def lead(folder: str) -> str:
    """What the asker is told as the start of a subagent of its makes it the coordinator agent of `folder` (LEAD)."""
    return LEAD.format(folder=json.dumps(folder) if folder else "made for them")


def unwrapped(text: Optional[str], sender: Optional[Sender]) -> Optional[str]:
    """A message as a list says it: one from another agent (`sender`: who it is from, as knowledge gives it), by whom
    it is from, then its words; any other as it is."""
    if sender is None:
        return text
    if sender["from"] == senders.UPDATE:
        return f"(update) agent {sender['id']} is done: {sender['how']}"
    if sender["from"] == senders.APP:
        return f"(from the {sender['id']} app) {sender['text']}"
    who = ("the coordinator agent" + (f" over {sender['over']}" if sender.get("over") else "")) \
        if sender["from"] == senders.COORDINATOR else f"agent {sender['id']}"
    return f"(from {who}) {sender['text']}"
