"""What an agent asks of the others that only reads (the agent service's, the view's until step 22.4a): `lighthouse actors
list | coordinators | show | who`, and, for the application's own answers to `lighthouse actors` (the list's folders), whom
an asker reaches and the agent a name names for it -- each a function of the agent layer's coordination (`coordination`:
actors.py's Coordination), whose Reacher says who reaches whom (organization/reach.py).

    listed(coordination, actor, every)     the actors of its group, those not closed (`every`: all), each one's id,
                                   name, status, harness, directory, what it was last asked and its recap -- and the
                                   coordinator agents over it, the nearest first; a coordinator agent's: those its
                                   scope covers
    coordinators_of(coordination, actor)   the coordinator agents over the asker, the nearest first -- and, a
                                           coordinator
                                   agent's, those under it
    show(coordination, actor, ref)         one actor: that, what it said last, and the files its latest turn changed
    (`latest`) who(coordination, actor, path)         the actors that changed a file lately, the latest first
                                   (files.py's `writers`): those the asker reaches in full, any other by its id and
                                   group alone
    as_shown(agent, me, saved)     an agent as `lighthouse actors` shows it, with the link an agent writes to it
    reach_of(coordination, actor), find(coordination, actor, ref, ownable)
                                   what the asker can name, and the agent `ref` names for it, for the application
    latest(group, channel, cwd)    of an agent's latest turn: what it was asked, what it said, what it is doing, the
                                   files it changed
    Records                        what coordination reads of agents from the view, handed to it where the agent
                                   layer is wired (service/process.py): a group's agents as the home lists them, some of
                                   them, an agent's latest turn
"""

import os
import time
from typing import Any, Callable, Dict, Iterable, List, Mapping, Optional, Tuple, cast

from lighthouse.agents.model.plain import NO_OBJECT, is_object
from lighthouse.agents.organization import reach as reaching, scopes
from lighthouse.agents.service import messages as messaging
from lighthouse.agents.organization.reach import Reach
from lighthouse.agents.model import status as status_words
from lighthouse.agents.model.actor_guide import actor_link
from lighthouse.agents.model.agent import GroupId, Listed
from lighthouse.agents.model.home_agent import HomeAgent, LatestTurn
from lighthouse.agents import db as store
from lighthouse.agents.knowledge.agents.home import Given
from lighthouse.agents.knowledge.agents import agent_records, home_reads
from lighthouse.agents.knowledge.history import call_files, calls as readings, events, parts as view_parts
from lighthouse.agents.knowledge.part import KNOWN
from lighthouse.agents.organization.part import ORGANIZED
from lighthouse.agents.model import event_types, message_types


WHO_SECONDS = 24 * 3600         # how far back `who` looks
#: The fields of an agent's view the agent layer leaves to the application (`as_shown`'s None; handlers/actors.py fills
#: them with what its `marks` say): where the platform's list keeps it -- its folder, the platform's alone (DESIGN.md,
#: "Folders out")
LEFT_TO_APPLICATION = ("folder",)



def as_shown(a: HomeAgent, me: Optional[HomeAgent] = None,
             saved: Optional[Mapping[str, Any]] = None) -> Dict[str, Any]:
    """An actor as `lighthouse actors` shows it (Reacher's `shown` until step 22.4a) -- by its whole id: a codex thread's
    opens with the time it was made, so codex actors started within a minute share their first characters (a command
    takes any start of an id that names one actor). With `saved` -- its group's (_saved) -- whether it is saved, and its
    folder: none here (LEFT_TO_APPLICATION: the list's folders are the application's, whose `marks` fill it in, as its
    `app_agents` name an app's own agent's app: DESIGN.md's "Attachments: the platform's")."""
    s = a.agent
    mark: Dict[str, Any] = {} if saved is None else {"saved": reaching.kept_as(a, saved) is not None,
                                                     **dict.fromkeys(LEFT_TO_APPLICATION)}
    return {**mark, "id": a.id, "channel": a.id, "link": actor_link(a.id), "name": a.name or (scopes.COORDINATOR_NAME if a.coordinator else None),
            "status": a.status, "harness": a.harness or (s.harness if s is not None else None),
            "cwd": a.cwd or (s.cwd if s is not None else None),
            "asked": reaching.clip(messaging.unwrapped(a.asked, a.asked_by), reaching.ASKED_CHARS),
            "recap": reaching.clip(a.recap, reaching.ASKED_CHARS),
            "last": a.last, "you": me is not None and a.id == me.id,
            "gatherer_agent": a.coordinator,
            **({"started_by": a.started_by} if a.started_by else {}),
            **({"over": a.over} if a.coordinator and a.over is not None else {}),
            **({"group": a.group} if a.group else {})}

def latest(group: GroupId, channel: str, cwd: Optional[str]) -> LatestTurn:
    """Of the actor's latest turn, read from its events (events.py: the agent layer knows no turn -- its latest message
    that opens one, and what came after it): {turns (how many of its messages opened one), asked (that message's
    words), said (what it said since: its persistent messages and its last where that gave no type -- its reply
    (model/message_types.py's `kept`) -- where any, else the last it said), now (what it is doing: {kind: "call", id, text} for its latest call with no
    result yet, {kind: "thinking"}; None: neither), changed (the files its calls since changed, as each says -- the
    turn's files as Chat lists them, turn_files.py's, step 39b2 -- but in a temporary folder)}; {turns: 0} before its
    first.
    What it said and did since its last model call -- its answer that no call has carried back as conversation yet
    (agent_records.py's `replies`) -- counts too: a turn's last answer, after its last call, is that alone until a
    next call carries it (step 26: an actors_wait's reply, a watch's news, read once the turn is over)."""
    conn = store.group_db(group)
    if conn is None:
        return LatestTurn()
    try:
        opens = KNOWN.openings(conn, channel)
        if not opens:
            return LatestTurn()
        got = KNOWN.page(conn, channel, after=opens[-1] - 1, skip=LATEST_SKIP, limit=events.MOST, preview=None)
        pending = agent_records.replies(conn, channel)
        harness = events.agent_harness(conn, channel) if pending else None
    finally:
        conn.close()
    asked: Any = None
    asked_by: Any = None
    said: Any = None
    messages: List[Tuple[Optional[str], str]] = []   # what it said, in order: (the type it gave it, its words)
    now: Optional[Dict[str, Any]] = None
    for e in got["events"]:
        if events.is_record(e["type"]):
            continue
        if asked is None and e["row"] == opens[-1]:
            asked = e["properties"].get("words")
            asked_by = next((p["sender"] for p in e["parts"] if p.get("sender")), None)   # (events.py's: who from)
        for p in e["parts"]:
            kind = p.get("kind")
            if kind == "call":
                now = {"kind": "call", "id": p.get("id"), "text": p.get("label")}
            elif kind == "result" and (now or NO_OBJECT).get("id") == p.get("id"):
                now = None
            elif kind == "text" and p.get("role") == "assistant" and (p.get("text") or "").strip():
                said, now = p["text"], None
                messages.append((p.get("message_type"), p["text"]))
            elif kind == "thinking":
                now = {"kind": "thinking"}
    for r in pending:                                # its answer no call has carried back yet: its newest words
        for p in view_parts.parts(r.type or "?", r.payload_json, r.text, None, harness):
            kind = p.get("kind")
            if kind == "call":
                now = {"kind": "call", "id": p.get("id"), "text": p.get("label") or p.get("name")}
            elif kind == "text" and p.get("role") == "assistant" and (p.get("text") or "").strip():
                said, now = p["text"], None
                messages.append((p.get("message_type"), p["text"]))
            elif kind == "thinking":
                now = {"kind": "thinking"}
    made = KNOWN.turn_files(group, channel, opens[-1], None, opens[-2] if len(opens) > 1 else 0, cwd=cwd or "",
                            part="files")                    # (Chat's list of the turn's files: what its calls said)
    changed: List[str] = []
    listed: List[Any] = made.get("files") or []
    for f in listed:
        file: Dict[str, Any] = f if is_object(f) else {}
        path, kinds = str(file.get("path") or ""), file.get("kinds")
        if path and isinstance(kinds, list) and set(map(str, cast(List[Any], kinds))) & set(call_files.CHANGING) \
                and not readings.temporary(path):
            changed.append(path)
    kept = message_types.kept(messages)              # its persistent messages and its untyped last: where any
    if kept:
        said = "\n\n".join(kept)
    return LatestTurn(turns=len(opens), asked=asked, asked_by=asked_by, now=now, said=said, changed=changed)


#: What `_latest` reads none of: the model calls, the tasks' activity, an answer's pieces as they came.
LATEST_SKIP = (event_types.MODEL_CALL, event_types.TASK_ACTIVITY, event_types.REPLY_PART, event_types.REPLY_END)


def listed(coordination: Any, actor: str, every: bool = False) -> Dict[str, Any]:
    sc = coordination.reacher.reach(actor)
    me, over = sc.me, [a.id for a in sc.over]
    shown = [a for a in sc.agents if every or a.status != status_words.CLOSED or a.id == me.id or a.coordinator]
    shown.sort(key=lambda a: (a.id not in over, over.index(a.id) if a.id in over else 0, -(a.last or 0)))
    saved = {g: coordination.reacher.saved(g) for g in {a.group or sc.g for a in shown}}
    return {"gatherer": sc.g, "you": me.id, "node": sc.label,
            "actors": [as_shown(a, me, saved[a.group or sc.g]) for a in shown],
            "over": [as_shown(a, me) for a in sc.over], "closed": len(sc.agents) - len(shown)}


def coordinators_of(coordination: Any, actor: str) -> Dict[str, Any]:
    """The coordinator agents over the asker, the nearest first, and -- a coordinator agent's -- those under it."""
    sc = coordination.reacher.reach(actor)
    return {"you": sc.me.id, "node": sc.label,
            "over": [as_shown(a, sc.me) for a in sc.over],
            "under": [as_shown(a, sc.me) for a in sc.inside]}


def show(coordination: Any, actor: str, ref: str) -> Dict[str, Any]:
    sc = coordination.reacher.reach(actor)
    a = coordination.reacher.target(sc, ref)
    g = a.group or sc.g
    got = latest(g, a.id, a.cwd)
    return {**as_shown(a, sc.me, coordination.reacher.saved(g)),
            "said": reaching.clip(got.said, reaching.SAID_CHARS),
            "asked": reaching.clip(messaging.unwrapped(got.asked, got.asked_by), reaching.SAID_CHARS)
            or as_shown(a, sc.me)["asked"],
            "turns": got.turns, "now": got.now, "changed": got.changed or []}


def who(coordination: Any, actor: str, path: str) -> Dict[str, Any]:
    """The actors that changed the file lately: those the asker reaches, in full; any other, by its id and its group
    alone (`other`), nothing of its work -- so an actor in a conflict across groups can name it."""
    sc = coordination.reacher.reach(actor)
    path = (path or "").strip()
    if not path:
        raise reaching.CoordinationError("which file?")
    full = os.path.normpath(os.path.join(sc.me.cwd or os.getcwd(), os.path.expanduser(path)))
    found = KNOWN.writers([os.path.dirname(full)], time.time() - WHO_SECONDS).get(os.path.basename(full), [])
    by = {a.id: a for a in sc.agents}
    out: List[Dict[str, Any]] = []
    for w in found:
        if w["channel"] in by:
            out.append({**as_shown(by[w["channel"]], sc.me), "how": w["how"], "at": w["at"]})
        elif not str(w.get("gatherer") or "").startswith(reaching.ALONE):
            out.append({"id": w["channel"], "channel": w["channel"], "link": actor_link(w["channel"]),
                        "group": w.get("gatherer"), "other": True,
                        "how": w["how"], "at": w["at"]})
    return {"path": full, "actors": out}


def reach_of(coordination: Any, actor: str) -> Dict[str, Any]:
    """What the asker can name, for the application: {gatherer, you, coordinator, label, agents: [each as `ag
    actors` shows it, with `started_as`, `group`, `coordinator` and `status`], over: [ids, the nearest first]}."""
    sc = coordination.reacher.reach(actor)
    return {"gatherer": sc.g, "you": sc.me.id, "coordinator": sc.coordinator is not None, "label": sc.label,
            "agents": [_plainly(coordination, a, sc) for a in sc.agents], "over": [a.id for a in sc.over]}


def find(coordination: Any, actor: str, ref: str, ownable: bool = False, shown: bool = False) -> Dict[str, Any]:
    """The agent `ref` names for the asker (`_target`: `coordinator` the nearest over it), as `reach` lists one;
    `ownable`: never a coordinator agent, as saving and filing refuse one; (10.35) `shown`: with `shown`, it as
    `lighthouse actors when` and `watches` show it (`as_shown`). CoordinationError for none."""
    sc = coordination.reacher.reach(actor)
    a = _ownable(coordination, sc, ref) if ownable else coordination.reacher.target(sc, ref)
    return {**_plainly(coordination, a, sc), **({"shown": as_shown(a, sc.me)} if shown else {})}


def _plainly(coordination: Any, a: HomeAgent, sc: Reach) -> Dict[str, Any]:
    return {**as_shown(a, sc.me), "started_as": a.started_as, "group": a.group or sc.g,
            "coordinator": a.coordinator, "status": a.status, "last": a.last}


def _ownable(coordination: Any, sc: Reach, ref: str) -> HomeAgent:
    a = coordination.reacher.target(sc, ref)
    if a.coordinator:
        raise reaching.CoordinationError("a coordinator agent is not saved or put in a folder: it stays over its scope")
    return a


class Records:
    """What coordination reads of agents, from the view (reach.py's `records`): the home's records of a group's agents
    (home.py's `group_agents`), of some of them (home.py's `actors`), an agent's latest turn (`latest`) -- each read
    with what `given()` says of the agent layer's other parts now (home.py's Given: the state follower, once it runs;
    the application's titles of groups; each coordinator agent's name after its scope) -- protocols/organization.py's
    Records, read through knowledge's interface (protocols/knowledge.py). Made, and handed to coordination, where the
    agent layer is wired (process.py's `build`: the parts' `given`)."""

    def __init__(self, given: Callable[[], Given] = lambda: Given(coordinator_names=ORGANIZED.scope_names)):
        self.given = given

    def group(self, group: GroupId, rows: List[Listed]) -> List[HomeAgent]:
        return as_home_agents(KNOWN.group_agents(group, rows, self.given()), rows, group)

    def of(self, group: GroupId, channels: Iterable[str], rows: List[Listed]) -> List[HomeAgent]:
        return as_home_agents(KNOWN.actors(group, set(channels), rows, self.given()), rows, group)

    def latest(self, group: GroupId, channel: str, cwd: Optional[str]) -> LatestTurn:
        return latest(group, channel, cwd)

    def starts(self, group: GroupId) -> Dict[str, Dict[str, Any]]:
        return starts(group)


def starts(group: GroupId) -> Dict[str, Dict[str, Any]]:
    """{channel: its `started_by` record's payload} of the group's agents an agent started (knowledge's `starts_of`):
    {by, subagent, stay} -- what coordination closes a subagent by (actors.py's `subagents_due`). {} where the group has
    no database yet."""
    conn = store.group_db(group)
    if conn is None:
        return {}
    try:
        return home_reads.starts_of(conn)
    finally:
        conn.close()


def as_home_agents(records: List[Dict[str, Any]], rows: List[Listed], group: Optional[GroupId] = None) -> List[HomeAgent]:
    """The home's records of some agents (home.py's: each with its session's row, `session`, where it was started
    here -- one of `rows`) as coordination reads them; with `group` (theirs), who each one's message was from, another
    agent's (knowledge's `senders`: `asked_by`)."""
    started = {r.agent.id: r.agent for r in rows}
    asked = {a["channel"]: a.get("last_user_message") for a in records}
    by = KNOWN.senders(group, asked) if group is not None and any(asked.values()) else {}
    out: List[HomeAgent] = []
    for a in records:
        n, recap = a.get("name"), a.get("recap")
        out.append(HomeAgent(id=a["channel"], agent=started.get(a["channel"]) if a.get("session") else None,
                             harness=a.get("harness"), cwd=a.get("cwd"), status=a.get("status"),
                             name=(n.get("text") if is_object(n) else n) or None,
                             asked=a.get("last_user_message"), asked_by=by.get(a["channel"]),
                             recap=recap.get("text") if is_object(recap) else None,
                             last=a.get("last"), role=a.get("role"), group=a.get("group"),
                             started_by=a.get("started_by") or None, stopped_with=_stopped_with(a.get("instance"))))
    return out


def _stopped_with(instance: Any) -> Optional[str]:
    """(step 43, I5a) The name of the Lighthouse instance an agent runs on, where the router says it is down (AgentRecord's
    `instance`, I3's); None else."""
    if not is_object(instance) or instance.get("up") is not False:
        return None
    return str(instance.get("name") or "") or "its instance"
