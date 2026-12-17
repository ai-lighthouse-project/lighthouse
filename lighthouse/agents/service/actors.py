"""What agents do to one another (DESIGN.md, "Step 19b": coordination's actions): `lighthouse actors`, run in an agent's
shell, asks the agent service, each op its own call of AgentAPI's, answered as that agent (handlers/actors.py; step
22.4b -- before, through the platform's /api/actors/<op> and AgentAPI's `actors_op`):

    send      a message to an actor, typed into its terminal as a message of its conversation, as Chat sends one
              (sessions.py's `send`: its terminal opened for it, if it has none open), in an envelope saying who it is
              from and how to answer (messages.py), who it is from kept beside it (execution's `delivered` record:
              what Chat, `lighthouse actors` and the policies read it by) -- `coordinator` names the coordinator agent of
              the smallest scope over the asker and the actors given `with` (reach.py's `nearest`), none started for it
    new       a new actor in the asker's group -- a coordinator agent's over groups: in `group`, one of them -- started
              with a message: in a directory, on a harness and model, as given, else as the actor it is `like` has them,
              else as the asker's -- or an app's actor (`--<name>`, an app that starts an agent of its own: the
              application's side's `start_app_agent`), its actor attached to it and named as asked -- who started it
              kept in its channel before its first message (a `started_by` record: knowledge's `started_by` of it),
              and whether it is a subagent of the asker's (`subagent`: where it goes, the application's `place`) and
              one to stay open once it has answered (`stay`)
    apps      the apps whose own agent `new --<name>` starts
    when, watches, unwatch   the watches (watches.py)
    wait      until each actor named is done, or a time given: each one's status and whole final reply (waits.py)
    close     an actor closed: the asker itself once its turn is over (its reply stored, its watchers told first), as
              the look at the watches finds it (`close_due`), at once where it is not at work; or one the asker
              started (its `started_by`), or -- a coordinator agent's -- one its scope covers, now; the agent layer's
              close, the platform's (execution's `stop`)

A SUBAGENT IS CLOSED ONCE IT HAS ANSWERED (DESIGN.md, "Step 26", 26.4: the user's choice), unless started to stay: at
each look, after the watches (`subagents_due`), a subagent whose `started_by` record says {subagent, not stay} is
closed, as `close` closes one, once it is done as a watch has it (not at work: not running, asking or with background
work going on; no message on its way to it), its latest turn was opened by its starter's message (its task, or a
follow-up: that turn's sender is its starter -- not a turn the user opened from Chat, nor a watch's news), and that turn
has an answer (stored, so a wait and a watch read it whole) -- and never one the user touched (renamed, saved, moved,
messaged, answered: the user's choice 1), as the application says (its `touched`; no application: none; its answer
failing, none closed that look). Decided from the records alone at each look (what it was
started as is read once a process, of its group's records, and kept), so a restart of the agent service changes
nothing. One closed so and opened again by the user (its terminal: its process ended since its latest activity) is not
closed again; a follow-up from its starter opens it again, as any message to a closed actor does, and once that is
answered it is closed again.

The reads (`list`, `coordinators`, `show`, `who`, and the application's `reach` and `find`) are the view's
(lighthouse/agents/service/listing.py), on this one's Reacher (reach.py: who the asker is, and whom it reaches).

A COORDINATOR AGENT has a SCOPE (scopes.py, the model's Scope): whom it coordinates, as the application set it
(AgentAPI's `set_scope`) -- every group, some groups, some agents -- with the application's name for it, its label.
There is none until the user starts one (`start`), or the application makes a running agent one (`set_role`: a lead,
over its subagents' folder -- told nothing at launch, its role record saying `lead`; or ordinary again, its scope
dropped); one with no scope set covers no one. It is a session like any other
-- one in a group (the application starts one over a group, or over part of one, there) is of that group, so its
context holds what the user asked the group's actors; one on its own (`self:<channel>`, started so over several groups)
READS the groups its scope covers -- kept in the platform's table with the role COORDINATOR, and run with what its role
tells it added to its harness's own on every run (scopes.py's `instructions`, which the runtime is given).

Its channel is its group's like any actor's (DESIGN.md, "Step 26": no longer private): the actors of its group see the
requests made to it, and it sees theirs. A `role` record in it says it is a coordinator agent and, on its own, the
groups it reads ({role: "coordinator", reads}; ag's proactive_context_manager, `unseen`), put there as it starts and
again whenever that changes (`_mark_roles`). The messages it and the actors send one another are not shown to the
others (the policy reads the receiver's `delivered` records; for messages of before, `unshared_openings`, which these
envelopes open with).

Each message is kept in its sender's channel as an `actor_message` event (actions.py's `record`) -- {to, to_name, text,
kind: "send" or "new"} -- which Chat shows in the sender's turn; the message itself is the receiver's, in its
conversation, with who it is from beside it (its `delivered` record: model/sender.py's Sender), which Chat knows it by.

THE APPLICATION'S SIDE (lighthouse.agents.model.ports), handed to Coordination (`application`): what it reads of the
records the application keeps -- which actors are saved, the groups' titles, the apps and their instances -- and asks
of it -- an app's actor started; the changes of groups it makes tell it what moved (groups.py's `Groups`). None given:
the agent layer alone (NoApplication), nothing saved and no apps. `records`: what it reads of agents, of knowledge
(listing.py's Records: protocols/organization.py's), handed in where the agent layer is wired.

THE PARTS (DESIGN.md, "Step 22: the agent layer by its parts"; "As built (22.4a)": coordination's actors.py until then,
the agent service's since): it reaches each through its interface -- `started`, execution's agents (protocols/
execution.py's Execution: the runtime's registry); `runtime`, what execution knows of no one agent (its harnesses, an
agent's actions kept); `organization`, the groups, scopes, names and role records (protocols/organization.py's
Organization) -- each handed in by the agent service (process.py's `build`; their parts' own by default).
"""

import os
import threading
import time
import uuid
from typing import Any, Callable, Dict, Iterable, List, Optional, Set, Tuple, cast

from lighthouse.agents.execution import harnesses
from lighthouse.agents.organization import reach as reaching, roles
from lighthouse.agents.organization.names import NamingError
from lighthouse.agents.organization.part import ORGANIZED
from lighthouse.agents.organization.scopes import alone as _alone, Scopes
from lighthouse.agents.service import listing, messages as messaging, waits as waiting, watches as watching
from lighthouse.agents.model import status as status_words
from lighthouse.agents.model.ports import Application, NoApplication
from lighthouse.agents.model.errors import AgentAPIError
from lighthouse.agents.model.scope import COORDINATOR_NAME, Scope
from lighthouse.agents.model import agent as kept_agents
from lighthouse.agents.protocols.execution import Execution, Runtime
from lighthouse.agents.protocols.organization import Organization
from lighthouse.agents.execution.runtime.errors import NotAtBox
from lighthouse.agents.execution.runtime.part import RUNTIME
from lighthouse.core import home
from lighthouse.agents.model import event_types
from lighthouse.agents.model.agent import Agent, DEFAULT_HARNESS, GroupId, HarnessName, Listed, RunPhase
from lighthouse.agents.model.home_agent import HomeAgent


MESSAGE_CHARS = 20000           # the longest message sent
STOP_WAIT = 10.0                # seconds `close` waits for a look at the watches under way to end
ACTOR_MESSAGE = event_types.ACTOR_MESSAGE
ROLE = event_types.ROLE                             # the record that says a channel is a coordinator agent's
GROUP = event_types.GROUP                           # an actor's group record
STARTED_BY = event_types.STARTED_BY                 # who started an actor, in its channel



#: What a message taken and not given yet waits for (`sent_to`'s `waits`, AgentAPI 10.36): a terminal's, then a headless
#: agent's -- so the sender is told it is taken, not that its words are in yet (DESIGN.md, "Step 41").
WAITS_TERMINAL = ("taken, not typed yet: it goes into its terminal once its harness has started and the messages "
                  "before it have gone in")
WAITS_TURN = "taken, not given yet: it goes to the agent once its turn ends"


def sent_to(got: Listed) -> Dict[str, Any]:
    """How the actor's session took a message (AgentAPI's SentTo): its status, whether a terminal runs it, and -- one it
    took and has not given its harness yet (its runtime's `holding`) -- what it waits for (`waits`)."""
    now = got.now
    out: Dict[str, Any] = {"status": got.agent.status, "terminal": bool(now is not None and now.terminal)}
    if now is not None and now.holding:
        out["waits"] = WAITS_TERMINAL if now.terminal else WAITS_TURN
    return out


#: (2026-12-15) How long a new agent started on another instance (`_new_there`) is waited for, at most.
NEW_THERE_WAIT = 60.0


def _runs_there(agent: str) -> Optional[str]:
    """The Lighthouse instance that runs `agent`, where it is another than this one; None: this one's (or no instance
    is registered here: a whole home)."""
    from lighthouse.agents.execution.runtime import agents as rows
    if rows.mine(agent):
        return None
    owner = rows.instance_of(agent)
    return owner if owner and owner != rows.own_instance else None

class Coordination:
    """What actors ask the platform (module doc), and the watches: `started`, the platform's sessions, which run the
    actors; `ring(gatherer)`, told when a group's actors changed; `application`, the application's side (module
    doc). A new actor may be an app's (`starters`: the apps that start one). Thread-safe: the server's handlers share
    one, and its watches are looked at on a thread of its own, until `close`."""

    def __init__(self, started: Execution, ring: Optional[Callable[..., None]] = None,
                 watch: bool = True, application: Optional[Application] = None, *, records: reaching.Records,
                 runtime: Runtime = RUNTIME, organization: Organization = ORGANIZED):
        self.started, self.ring = started, ring
        self.runtime, self.organization = runtime, organization       # execution's facts, organization's operations
        self.application: Application = application if application is not None else NoApplication()
        self.groups = organization.group_changes(self.application, runtime)   # the changes of groups (told the
        #                                                                        application)
        self.lock = threading.RLock()
        self.stop = threading.Event()
        self.marked: Dict[str, Dict[str, Any]] = {}        # each coordinator agent's role record, as last put in (`_mark_roles`)
        self.leads: Set[str] = set()                       # the coordinator agents made so while they ran (`set_role`)
        self.delivered: Dict[str, float] = {}              # when each agent was last delivered a message here (`_deliver`)
        self.closing: Dict[str, float] = {}                # the agents to close once their turn is over: when each asked
        self.subagents: Dict[str, Tuple[str, bool]] = {}   # each subagent: (its starter, started to stay), as its
        #                                                    `started_by` record says (`_read_starts`, `new`)
        self.starts_read: Set[str] = set()                 # the groups whose `started_by` records were read
        self.marking = threading.Lock()                    # one `_mark_roles` at a time: read, compared and put in whole
        self.thread: Optional[threading.Thread] = None
        self.records = records
        self.reacher = organization.reacher(started, self.application, records)   # who reaches whom
        self.watching = watching.Watches(self.reacher, self._deliver, organization)   # what agents asked to be told
        if watch:
            self.thread = threading.Thread(target=self._run, name="ag-watches", daemon=True)
            self.thread.start()

    # ---- what the application keeps (module doc)

    def starters(self) -> Dict[str, Any]:
        """The apps the application runs that start an agent of their own, by name (its side's `apps`): what `lighthouse
        actors new --<name>` may ask for."""
        return {n: a for n, a in self.application.apps().items() if a.starts_agent}

    def apps_offering(self) -> Dict[str, Any]:
        """`lighthouse actors apps`: the apps whose own agent `lighthouse actors new --<name>` starts -- each its name, label
        and what it is (none installed: none)."""
        return {"apps": [{"name": n, "label": a.label, "about": a.about} for n, a in sorted(self.starters().items())]}

    # ---- the scopes

    def scopes(self, rows: Optional[List[Listed]] = None) -> Scopes:
        """Every coordinator agent's scope (reach.py's Reacher's `scopes`)."""
        return self.reacher.scopes(rows)

    def set_scope(self, coordinator: str, scope: Scope) -> bool:
        """The coordinator agent's scope from now on, whole (a repeat changes nothing) -> whether it changed; its role
        record put in again if what it should say changed (`_mark_roles`). CoordinationError: no such coordinator
        agent."""
        row = next((r.agent for r in self.started.list() if r.agent.id == coordinator), None)
        if row is None or row.role != reaching.COORDINATOR:
            raise reaching.CoordinationError(f"no coordinator agent {coordinator}")
        changed = self.organization.put_scope(coordinator, scope)
        if changed:
            self._mark_roles([row])
        return changed

    def set_role(self, agent: str, role: Optional[str]) -> bool:
        """The running agent `agent` made a coordinator agent (`role` COORDINATOR) or an ordinary one again (None) from
        now on -> whether it changed. Its row's role follows (execution's `set_role`: its process goes on as it was),
        and its role record: made one, `payload`'s with LEAD (organization's roles.py) -- so its launches tell it
        nothing of its role (guide.py's `instructions`: nothing at launch changes for it), what it is to do being the
        platform's to tell it (`actors_new`'s `lead`) -- its scope the application's to set (`set_scope`), till then
        an empty one, covering no one (not its group, as a coordinator agent's never set does); ordinary again, its scope dropped and its role record saying it is no longer one
        (`role_ordinary`). Written before it returns: its next launch reads it. CoordinationError: no agent `agent`
        started here, or a role other than those."""
        role = str(role) if role else None
        if role not in (None, reaching.COORDINATOR):
            raise reaching.CoordinationError(f"a role is {reaching.COORDINATOR!r} or none, not {role!r}")
        row, _ = kept_agents.named([r.agent for r in self.started.list()], agent, start=False)
        if row is None:
            raise reaching.CoordinationError(f"no agent {agent} started here")
        if (row.role or None) == role:
            return False
        with self.marking:                                 # (its record and `marked`, as `_mark_roles` keeps them)
            self.started.set_role(row.id, role)
            row = next((r.agent for r in self.started.list() if r.agent.id == row.id), row)
            if role is None:
                self.organization.drop_scope(row.id)
                want = self.organization.role_ordinary(row)
                with self.lock:
                    self.leads.discard(row.id)
            else:
                self.organization.put_scope(row.id, Scope())      # none yet: no one, till the application sets it
                with self.lock:
                    self.leads.add(row.id)
                want = self._role_payload(row)
            self._put_role(row, want)
        return True

    def start(self, group: GroupId, cwd: Optional[str], harness: HarnessName, model: Optional[str] = None,
              alone: bool = False, reserved_id: Optional[str] = None) -> Agent:
        """A new coordinator agent, with no message yet: in `cwd` (else the user's home), on `harness` where it can run
        here (else the first harness that can, in harness_kit's order) and `model` -- a session of the group `group`, or
        (`alone`) one on its own run under `group`, its `group` record and its role record put in before its first call,
        as an actor started on its own (groups.py's `start_alone`). Its scope is the application's to set (`set_scope`):
        none, it covers no one. -> it, as the store keeps it."""
        group = str(group or "").strip()
        if group.startswith(reaching.ALONE):
            raise reaching.CoordinationError("an agent on its own has no coordinator agent")
        if alone and not home.merged():
            raise reaching.CoordinationError("a coordinator agent over several groups needs the home's one database: run "
                                    "`ag home merge` first")
        if alone and not group:
            raise reaching.CoordinationError("no group in this home to run a coordinator agent under")
        runs = self.runtime.HARNESSES
        can = self.runtime.available() or list(runs)
        fits = [h for h in runs if h in can]
        harness = harness if harness in fits else HarnessName(fits[0]) if fits else \
            harness if harness in runs else DEFAULT_HARNESS
        cwd = cwd if cwd and os.path.isdir(cwd) else os.path.expanduser("~")
        made = self.started.create(group, cwd, "auto", harness=harness, model=model, role=reaching.COORDINATOR,
                                   alone=alone, reserved_id=reserved_id)
        # Concurrent starts and lost replies reuse the stored row, including how the session was placed.
        if _alone(made.started_in or made.group):
            self._record_alone(made, group, reserved_id=reserved_id)
        if self.ring is not None:
            self.ring(made.group)
        threading.Thread(target=self._mark_roles, name="ag-roles", daemon=True).start()   # before its first call
        return made

    def _record_alone(self, row: Agent, under: str, reserved_id: Optional[str] = None) -> None:
        """Put a standalone coordinator's group and role records in before its first call."""
        ch = row.id
        role = self._role_payload(row)
        suffix = "reserved" if reserved_id is not None else uuid.uuid4().hex[:12]
        events = [{"type": GROUP, "id": f"{GROUP}:{ch}:{suffix}", "properties": {"channel": ch},
                   "payload": {"group": reaching.ALONE + ch, "under": under, "name": ""}},
                  {"type": ROLE, "id": f"{ROLE}:{ch}:{suffix}", "properties": {"channel": ch}, "payload": role}]
        try:
            self.organization.insert(under, events)
        except (RuntimeError, OSError, ValueError) as exc:
            if reserved_id is not None:
                raise reaching.CoordinationError(f"Lighthouse could not finish the reserved coordinator: {exc}") from None
            self.started.discard(ch)
            raise reaching.CoordinationError(f"Lighthouse did not take it: {exc}; nothing was started") from None
        with self.lock:
            self.marked[ch] = role

    # ---- who asks, and whom

    # ---- what an actor asks

    def send(self, actor: str, ref: str, text: str, with_: Iterable[str] = ()) -> Dict[str, Any]:
        """A message to the actor `ref` names -- `coordinator`: the coordinator agent of the smallest scope over the
        asker and the actors `with_` names, of any group (scopes.py's `smallest`); CoordinationError, nothing sent, for
        none (`none_over`)."""
        sc = self.reacher.reach(actor)
        text = _message(text)
        with_ = [str(w).strip() for w in with_ if str(w or "").strip()]
        if (ref or "").strip().lower() in messaging.ALIASES:
            to = self.reacher.nearest(sc, with_)
        elif with_:
            raise reaching.CoordinationError("--with goes with `coordinator`: the agents in the conflict, for the coordinator agent "
                                    "over you all")
        else:
            to = self.reacher.find(sc.g, ref, sc.agents)
        if to is None:                           # (`find` names one, or raises: but for a coordinator agent's alias)
            raise reaching.CoordinationError(reaching.none_over(sc, []))
        if to.id == sc.me.id:
            raise reaching.CoordinationError("that is you")
        there = _runs_there(to.id)
        if there is not None:                    # (2026-12-15) another instance's agent: typed there, checked again
            took = self._send_there(sc, there, to, ref, with_, text)
        else:
            said = self.reacher.sender(sc)
            took = sent_to(self._deliver(to.group or sc.g, to, messaging.envelope(said, text),
                                         messaging.sender_of(said, text)))
        self._keep(sc.g, sc.me.id, "send", to, text)
        return {"sent": True, "to": listing.as_shown(to, sc.me), "session": took}

    def new(self, actor: str, text: str, cwd: Optional[str] = None, harness: Optional[str] = None,
            model: Optional[str] = None, like: Optional[str] = None, name: Optional[str] = None,
            group: Optional[GroupId] = None, subagent: bool = False, stay: bool = False,
            placed: Optional[Callable[[str], Optional[Dict[str, Any]]]] = None, **app: bool) -> Dict[str, Any]:
        """A new actor (module doc), in the asker's group -- a coordinator agent's on its own: `group`, one its scope
        covers whole (CoordinationError for none). `app`, {<name>: True}: the actor of a new one of that app (an app
        that starts an agent of its own: `starters`), as `lighthouse actors new --<name>` asks. Where in the list it goes
        is the application's (it files it, as asked). `subagent`: one of the asker's own, its `started_by` record saying
        so (where it goes, the application said: handlers/actors.py's) -- and, `stay`, that it stays open once it has
        answered (else closed then: `subagents_due`). `placed(its id)`: the application's records of
        it made -- once it is made and its `started_by` kept, before its first message, which launches it (so what the
        application gives it at launch, its executor among it, is there: DESIGN.md "Step 26") -- what it answers shown
        of it ahead of the rest."""
        starters = self.starters()                        # the apps that start an agent of their own
        sc = self.reacher.reach(actor)
        me = sc.me
        text = _message(text)
        asked = [n for n in sorted(app) if app[n]]          # the apps asked for, found here or not
        found = starters
        if len(asked) > 1:
            raise reaching.CoordinationError("an agent is one app's at most: " + " or ".join(f"--{n} alone" for n in asked))
        if asked and asked[0] not in found:               # an app this platform's host has none of (or no host)
            raise reaching.CoordinationError(f"no app named {asked[0]} here starts an agent of its own: `lighthouse agents apps` lists "
                                    f"those that do")
        chosen = [found[n] for n in asked]
        g = self._group_for(sc, group)
        base = self.reacher.find(sc.g, like, sc.agents) if like else None
        there = _runs_there(base.id) if base is not None else None   # (2026-12-15) like one another instance runs
        base = base or me
        bs = base.agent                          # its row, where it was started here
        harness = kept_agents.harness_of(harness or base.harness or (bs.harness if bs is not None else None))
        if harness not in self.runtime.HARNESSES:
            raise reaching.CoordinationError(f"harness {harness!r}: one of {', '.join(self.runtime.HARNESSES)}")
        cwd = os.path.abspath(os.path.expanduser(cwd)) if cwd else base.cwd or (bs.cwd if bs is not None else None) \
            or me.cwd
        same = harness == (base.harness or (bs.harness if bs is not None else None))
        model = model or (bs.model if same and bs is not None else None)
        name = self.organization.clean_name(name)
        made = None
        mode = (bs.permission_mode if bs is not None else None) or "auto"
        if there is not None:
            if chosen:
                raise reaching.CoordinationError("an app's agent starts on this Lighthouse: start it without --like, or "
                                                 "like an agent of this one")
            return self._new_there(sc, there, g, text, cwd or "", harness, model, mode, name, subagent, stay, placed)
        if chosen:
            row, made = self._new_with_app(chosen[0].name, g, cwd or "", harness, model, name)
        else:
            row = self.started.create(g, cwd or "", mode, harness=harness, model=model)
            if name:
                threading.Thread(target=_name_it, args=(self.organization, g, row.id, name), daemon=True).start()
        self._started_by(g, row.id, me.id, subagent, stay)
        if subagent:
            with self.lock:
                self.subagents[row.id] = (me.id, bool(stay))
        shown = placed(row.id) if placed is not None else None
        to = HomeAgent(id=row.id, agent=row, harness=harness, cwd=row.cwd, status=status_words.IDLE, name=name or None,
                       group=g, started_by=me.id)
        said = self.reacher.sender(sc)
        told = messaging.as_subagent(text, stay) if subagent else text   # (a subagent is told it is one, under its task)
        self._deliver(g, to, messaging.envelope(said, told), messaging.sender_of(said, told))
        self._keep(sc.g, me.id, "new", to, text)
        if self.ring is not None:
            self.ring(g)
        view = {**(shown or {}), **listing.as_shown(to, me)}
        return {"started": True, "actor": view, **({chosen[0].name: made, "app": {"name": chosen[0].name,
                                                                                 "label": chosen[0].label, **made}}
                                                  if made else {})}

    def _new_there(self, sc: "reaching.Reach", there: str, g: GroupId, text: str, cwd: str, harness: HarnessName,
                   model: Optional[str], mode: str, name: Optional[str], subagent: bool, stay: bool,
                   placed: Optional[Callable[[str], Optional[Dict[str, Any]]]]) -> Dict[str, Any]:
        """(2026-12-15) `new`'s agent like one another Lighthouse instance (`there`) runs: started there -- its folder is
        that machine's -- by that instance's platform (`agents.create`, through the router, as the Launcher's Run on
        starts one), then given its first message there (AgentAPI's `send`, through the router: typed as the user's
        would be, its envelope saying who it is from). Where that instance is not reached or refuses, nothing is
        started here: CoordinationError, saying so."""
        from lighthouse.agents.execution.runtime import instances
        from lighthouse.utils import rpc
        me = sc.me
        where = str((instances.get(there) or {}).get("name") or there[:8])
        try:
            started = instances.route(there, "agents.create", {"gatherer": g, "cwd": cwd, "harness": harness,
                                                               "model": model, "permission_mode": mode}, NEW_THERE_WAIT)
        except (AgentAPIError, rpc.Error) as exc:
            raise reaching.CoordinationError(f"the agent it is like runs on {where}, which did not start it ({exc}): "
                                             f"nothing was started here. Start it again once {where} runs, or start "
                                             f"it without --like") from None
        made: Dict[str, Any] = cast(Dict[str, Any], started) if isinstance(started, dict) else {}
        sid = str(made.get("session_id") or "")
        if not sid:
            raise reaching.CoordinationError(f"{where} did not say which agent it started: nothing was started here")
        if name:
            threading.Thread(target=_name_it, args=(self.organization, g, sid, name), daemon=True).start()
        self._started_by(g, sid, me.id, subagent, stay)
        if subagent:
            with self.lock:
                self.subagents[sid] = (me.id, bool(stay))
        shown = placed(sid) if placed is not None else None
        to = HomeAgent(id=sid, agent=None, harness=harness, cwd=str(made.get("cwd") or cwd), status=status_words.IDLE,
                       name=name or None, group=g, started_by=me.id)
        said = self.reacher.sender(sc)
        told = messaging.as_subagent(text, stay) if subagent else text
        try:
            instances.ask(there, "send", {"agent": sid, "text": messaging.envelope(said, told), "sender": me.id})
        except (AgentAPIError, rpc.Error) as exc:
            raise reaching.CoordinationError(f"started {sid[:8]} on {where}, but its first message was not given "
                                             f"({exc}): send it again with `lighthouse agents send {sid[:8]}`") from None
        self._keep(sc.g, me.id, "new", to, text)
        if self.ring is not None:
            self.ring(g)
        return {"started": True, "actor": {**(shown or {}), **listing.as_shown(to, me)}}

    def _started_by(self, group: GroupId, channel: str, by: str, subagent: bool = False, stay: bool = False) -> None:
        """Who started the new actor `channel` -- the agent `by` -- kept in its channel, before its first message: a
        `started_by` record (one a channel: its id the channel's), which knowledge reads as its `started_by` --
        {by}, and `subagent` where it is one of `by`'s own, with `stay` where it was started to stay open once it has
        answered (what `subagents_due` closes it by)."""
        said: Dict[str, Any] = {"by": by, **({"subagent": True, "stay": bool(stay)} if subagent else {})}
        self.runtime.record(group, channel, [{"type": STARTED_BY, "id": f"{STARTED_BY}:{channel}", "payload": said}])

    def _group_for(self, sc: "reaching.Reach", group: Optional[GroupId]) -> str:
        """The group a new actor the asker starts goes in: its own -- or, a coordinator agent's on its own, `group`, one
        its scope covers whole. CoordinationError otherwise."""
        group = str(group or "").strip() or None
        if sc.coordinator is None or not _alone(sc.g):
            if group and group != sc.g:
                raise reaching.CoordinationError(f"{group} is not your group: name a folder of {sc.g}")
            return sc.g
        reads = sc.scopes.groups_read(sc.me.id, self.organization.group_names())
        if group not in reads:
            raise reaching.CoordinationError("which group? Above groups a folder's path starts with its group's name: one of "
                                    + (", ".join(reads) or "none"))
        return group

    def _new_with_app(self, app: str, group: GroupId, cwd: str, harness: HarnessName, model: Optional[str],
                      name: Optional[str]) -> Tuple[Agent, Dict[str, Any]]:
        """A new instance of the app on `cwd` and its actor (the application's side's `start_app_agent`), named
        `name`, else as the app names it: (its actor's session, as the platform's table has it; {key, root})."""
        try:
            got = self.application.start_app_agent(app, group, cwd, harness, model, name)
        except AgentAPIError as exc:
            known = self.application.apps()
            label = known[app].label if app in known else app
            raise reaching.CoordinationError(f"no {label} started: {exc}") from None
        row = next(r.agent for r in self.started.list() if r.agent.id == got.agent)
        return row, {"key": got.instance, "root": got.directory}

    # ---- for the application's own answers to `lighthouse actors` (the list's folders: module doc)

    def _rang(self, group: GroupId) -> None:
        """The pages told: what the list shows besides its actors' data changed (feed.py's "list")."""
        if self.ring is not None:
            self.ring(group, what="list")

    # ---- the watches: the lighthouse app's (37.3c); its looks and tellings, watches.py's (`watching`)

    # ---- waiting on others (waits.py)

    def wait(self, actor: str, refs: Iterable[str], seconds: float = waiting.SECONDS,
             stopped: Callable[[], bool] = lambda: False) -> Dict[str, Any]:
        return waiting.wait(self, actor, list(refs), seconds, stopped)

    # ---- closing an actor

    def close_actor(self, actor: str, ref: Optional[str] = None) -> Dict[str, Any]:
        """An actor closed (module doc): `ref` none (or the asker), the asker -- now where it is not at work, else once
        its turn is over (`close_due`, at the next look); else the actor `ref` names, one the asker reaches and started
        (its `started_by`) or, the asker a coordinator agent, one its scope covers, now. -> {closed, pending, actor}.
        CoordinationError: one it may not close, or one this agent service does not run."""
        sc = self.reacher.reach(actor)
        me = sc.me
        ref = (ref or "").strip()
        to = self.reacher.target(sc, ref) if ref else me
        if to.id == me.id:
            if me.status in watching.BUSY:
                with self.lock:
                    self.closing[me.id] = time.time()
                return {"closed": False, "pending": True, "actor": listing.as_shown(me, me)}
            self._close(me)
            return {"closed": True, "pending": False, "actor": {**listing.as_shown(me, me), "status": status_words.CLOSED}}
        mine = to.started_by is not None and to.started_by in me.ids()
        covered = sc.coordinator is not None and sc.scopes.covers(sc.scopes.of(me.id), to.id, to.group or sc.g,
                                                                   to.started_as)
        if not (mine or covered):
            raise reaching.CoordinationError(
                f"agent {to.id} is not yours to close: you close an agent you started"
                + (", or one in your scope" if sc.coordinator else "")
                + ". Ask the user, or the coordinator agent over it.")
        self._close(to)
        return {"closed": True, "pending": False, "actor": {**listing.as_shown(to, me), "status": status_words.CLOSED}}

    def close_due(self) -> List[str]:
        """The agents that asked to be closed once their turn is over (`close_actor`) whose turn is: not at work, as a
        watch has it (watches.py's BUSY: not while asking the user, nor while its background work goes on) -- closed
        now, after the watches were looked at (`_run`: their watchers told first). -> their ids."""
        with self.lock:
            pending = list(self.closing)
        if not pending:
            return []
        started = self.started.list()
        rows = {r.agent.id: r.agent for r in started}
        now_in = self.organization.now()
        closed: List[str] = []
        for ch in pending:
            row = rows.get(ch)
            if row is None:                      # gone meanwhile: nothing to close
                with self.lock:
                    self.closing.pop(ch, None)
                continue
            try:
                found = self.reacher.records.of(now_in.get(ch) or row.group, {ch}, started)
            except Exception:  # noqa: BLE001 - looked at again next time
                continue
            if found and found[0].status in watching.BUSY:
                continue
            try:
                self.started.stop(ch)
            except Exception:  # noqa: BLE001 - said in its log; not asked again
                pass
            with self.lock:
                self.closing.pop(ch, None)
            closed.append(ch)
        return closed

    def subagents_due(self, now: Optional[float] = None) -> List[str]:
        """The subagents not started to stay whose answering turn is over (module doc, "a subagent is closed once it
        has answered") -- closed now, as `close` closes one, after the watches were looked at (`_run`: their watchers
        told first). -> their ids."""
        started = self.started.list()
        listed = {r.agent.id: r for r in started}
        if not listed:
            return []
        now_in = self.organization.now()
        self._read_starts({now_in.get(ch) or r.agent.group for ch, r in listed.items()})
        with self.lock:
            due = {ch: by for ch, (by, stay) in self.subagents.items() if not stay}
        closed: List[str] = []
        touched_of: Dict[str, Optional[Set[str]]] = {}
        for look in self.subagent_looks(due, now, started):
            if not look["answered"]:
                continue
            g = look["group"]
            if g not in touched_of:
                try:                             # what the user touched stays (the application's marks)
                    touched_of[g] = set(self.application.touched(g) or ())
                except Exception:  # noqa: BLE001 - not answered: none of the group closed now, asked again next time
                    touched_of[g] = None
            touched = touched_of[g]
            r = listed[look["id"]]
            if touched is None or look["id"] in touched or (r.agent.started_as or look["id"]) in touched:
                continue
            try:
                self.started.stop(look["id"])
            except Exception:  # noqa: BLE001 - said in its log; looked at again next time
                continue
            with self.lock:
                self.closing.pop(look["id"], None)
            closed.append(look["id"])
        return closed

    def subagents_open(self) -> List[Dict[str, Any]]:
        """(37.3b) The subagents open now not started to stay and not touched by the user (the application's marks)
        -> [{id, by, group}]: what the lighthouse app is handed to close once each has answered (AgentAPI's
        `subagents_handover`). A group whose marks cannot be read: none of its handed now (asked again next time)."""
        started = self.started.list()
        listed = {r.agent.id: r for r in started}
        now_in = self.organization.now()
        group_of = {ch: now_in.get(ch) or r.agent.group for ch, r in listed.items()}
        self._read_starts(set(group_of.values()))
        with self.lock:
            due = {ch: by for ch, (by, stay) in self.subagents.items()
                   if not stay and ch in listed and listed[ch].agent.status != RunPhase.STOPPED}
        out: List[Dict[str, Any]] = []
        touched_of: Dict[str, Optional[Set[str]]] = {}
        for ch, by in sorted(due.items()):
            g = group_of[ch]
            if g not in touched_of:
                try:
                    touched_of[g] = set(self.application.touched(g) or ())
                except Exception:  # noqa: BLE001 - not answered: none of the group handed now
                    touched_of[g] = None
            touched = touched_of[g]
            if touched is None or ch in touched or (listed[ch].agent.started_as or ch) in touched:
                continue
            out.append({"id": ch, "by": by, "group": g})
        return out

    def subagent_looks(self, due: Dict[str, str], now: Optional[float] = None,
                       started: Optional[List[Listed]] = None) -> List[Dict[str, Any]]:
        """What a look at each subagent of `due` ({its id: its starter's}) finds now, nothing done (37.3a: what
        `subagents_due` does of it, and what the lighthouse app asks of the subagents it keeps -- AgentAPI's
        `subagents_look`): {id, group, answered} -- answered: it has answered a turn its starter opened and is done
        (`_answered`); one closed, or never run, or not started here, none (not listed). Whether the user touched it
        is the application's to say (its marks): not looked at here."""
        started = self.started.list() if started is None else started
        listed = {r.agent.id: r for r in started}
        now_in = self.organization.now()
        live = {ch: by for ch, by in due.items()
                if ch in listed and listed[ch].agent.status != RunPhase.STOPPED}   # (closed, or never run)
        by_group: Dict[str, List[str]] = {}
        for ch in live:
            by_group.setdefault(now_in.get(ch) or listed[ch].agent.group, []).append(ch)
        t = time.time() if now is None else now
        out: List[Dict[str, Any]] = []
        for g, channels in by_group.items():
            try:
                found = self.reacher.records.of(g, set(channels), started)
            except Exception:  # noqa: BLE001 - looked at again next time
                continue
            for a in found:
                if a.id in live:
                    out.append({"id": a.id, "group": g,
                                "answered": self._answered(g, a, listed[a.id], live[a.id], t)})
        return out

    def _read_starts(self, groups: Iterable[GroupId]) -> None:
        """Who started each agent of `groups`, as their `started_by` records say (Records' `starts`), read once a
        process a group -- its subagents kept (`subagents`), with whether each was started to stay; a group that could
        not be read is read again at the next look."""
        for g in groups:
            with self.lock:
                if g in self.starts_read:
                    continue
            try:
                got = self.records.starts(g)
            except Exception:  # noqa: BLE001 - read again next time
                continue
            with self.lock:
                self.starts_read.add(g)
                for ch, said in got.items():
                    if said.get("subagent"):
                        self.subagents.setdefault(ch, (str(said.get("by") or ""), bool(said.get("stay"))))

    def _answered(self, group: GroupId, a: HomeAgent, r: Listed, by: str, now: float) -> bool:
        """Whether the subagent `a` (started by `by`) has answered a turn its starter opened, and is done (module doc):
        not at work, nothing on its way to it, not opened again by the user since it was closed, its latest turn opened
        by its starter's message, with an answer."""
        if a.status in watching.BUSY or a.status == status_words.CLOSED or (r.now is not None and r.now.queued):
            return False
        if r.agent.ended and r.agent.ended > (a.last or 0):
            return False                         # its process ended since its latest activity: opened again by the user
        delivered = self.delivered_at(a.id)
        if delivered is not None and (a.last or 0) <= delivered and now - delivered < watching.WATCH_GRACE:
            return False                         # a message on its way to it, not taken in yet
        try:
            turn = self.records.latest(group, a.id, a.cwd)
        except Exception:  # noqa: BLE001 - looked at again next time
            return False
        if not turn.turns or not (turn.said or "").strip():
            return False
        return bool(by) and (turn.asked_by or {}).get("id") == by

    def _close(self, a: HomeAgent) -> None:
        """The agent `a` closed now, as the platform closes one (execution's `stop`: its process ended, kept to open
        again). CoordinationError for one this agent service does not run."""
        if a.agent is None:
            raise reaching.CoordinationError(f"agent {a.id} is not run here: the user closes it")
        with self.lock:
            self.closing.pop(a.agent.id, None)
        self.started.stop(a.agent.id)

    def delivered_at(self, channel: str) -> Optional[float]:
        """When the agent `channel` was last delivered a message here (`_deliver`: another agent's, a watch's news);
        None: none since this process started."""
        with self.lock:
            return self.delivered.get(channel)

    # ---- delivering, and keeping what was sent

    def _deliver(self, group: GroupId, to: HomeAgent, body: str, sender: Dict[str, Any]) -> Listed:
        """`body` typed into the actor `to`'s terminal, as Chat sends a message (sessions.py's `send`): its session
        taken into the platform's table first, if it was not started here (`adopt`) -- who it is from (`sender`:
        model/sender.py's Sender, of what `body`'s envelope says) kept beside it (execution's `delivered` record), which
        Chat, `lighthouse actors` and the policies read it by. Refused (NotAtBox), nothing typed, while its message box
        cannot take it -- a dialog or a question open in its terminal, or something typed there and not sent: said to
        the sender as what it can do about it."""
        s = to.agent
        sid = s.id if s is not None else self.started.adopt(group, to.id).id
        harness = (s.harness if s is not None else None) or to.harness
        try:
            rules = harnesses.get(harness)          # its screen, as the page opens a terminal
            got = self.started.send(sid, body, fullscreen=bool(rules is None or rules.fullscreen), sender=sender)
            with self.lock:
                self.delivered[to.id] = self.delivered[sid] = time.time()
            return got
        except NotAtBox as exc:
            raise _not_at_box(to, exc.box) from None

    def _send_there(self, sc: "reaching.Reach", there: str, to: HomeAgent, ref: str, with_: List[str],
                    text: str) -> Dict[str, Any]:
        """(2026-12-15) `send`'s message to `to`, an agent the Lighthouse instance `there` runs: asked of that
        instance's agent service through the server's router (instances.py's DELIVER; the router lets it through as it
        lets a launch, `to`'s group shared with both instances' copies), which checks it all again from the home's
        records -- who asks, whom that reaches, that it runs `to` (`deliver_routed`) -- then types it, who it is from
        kept beside it -> how its session took it there (`sent_to`'s, checked). Nothing is kept here, nor taken as
        delivered, but what that instance confirmed: NotAtBox where its message box there cannot take it;
        CoordinationError where the instance is not reached, refused it or answered what is no delivery's -- its words
        in it (whether anything was typed, where that is not known); its instance removed from the server, refused
        plainly, nothing asked."""
        from lighthouse.agents.execution.runtime import agents as rows, instances
        from lighthouse.utils import rpc
        if rows.gone(to.id):                     # (step 45: its instance removed -- nothing runs it to message)
            raise reaching.CoordinationError(instances.REMOVED.format(agent=to.id[:8]))
        where = str((instances.get(there) or {}).get("name") or there[:8])
        who = "the coordinator agent" if to.coordinator else f"agent {to.id[:8]}"
        group = to.group or sc.g
        alias = (ref or "").strip().lower() in messaging.ALIASES
        args = {"actor": sc.me.id, "agent": to.id, "ref": "coordinator" if alias else to.id, "with": list(with_),
                "group": group, "alone": _alone(group), "text": text}
        try:
            got = instances.ask(there, instances.DELIVER, args)
        except (AgentAPIError, rpc.Error) as exc:
            details: Dict[str, Any] = dict(cast(Dict[str, Any], getattr(exc, "details", None) or {}))
            if details.get("box"):
                raise _not_at_box(to, str(details["box"])) from None
            raise reaching.CoordinationError(f"{who} runs on the Lighthouse instance {where}, which did not confirm "
                                             f"this message ({exc})") from None
        took = _took(got)
        if took is None:
            raise reaching.CoordinationError(f"{who} runs on the Lighthouse instance {where}, which did not confirm "
                                             f"this message (its answer was not a delivery's)")
        with self.lock:
            self.delivered[to.id] = time.time()
        return took

    def deliver_routed(self, frm: str, args: Dict[str, Any]) -> Dict[str, Any]:
        """(2026-12-15) A message the Lighthouse instance `frm` (as the server's router named it) asks this instance to
        type into one of its agents (its `_send_there`: instances.py's DELIVER) -> how its session took it (`sent_to`).
        Nothing of who sends it, or whom, is taken from the ask but ids: the asker -- an agent `frm` runs -- what it
        reaches, whom its `ref` names there (the coordinator agent alias as `send` takes it, with `with`) and who it is
        from are read here from the home's records, as `send` reads them; the agent so found must be the one asked of
        (`agent`), in the group asked for (what the router checked), and run by this instance -- never taken in
        (`adopt`). CoordinationError, nothing typed, else; NotAtBox while its message box cannot take it."""
        from lighthouse.agents.execution.runtime import agents as rows

        def refused(why: str) -> reaching.CoordinationError:
            return reaching.CoordinationError(f"not delivered: {why}. Nothing was typed.")
        actor, agent = str(args.get("actor") or "").strip(), str(args.get("agent") or "").strip()
        ref, group = str(args.get("ref") or "").strip(), str(args.get("group") or "")
        raw: Any = args.get("with") or []
        with_ = [str(w).strip() for w in cast(List[Any], raw) if str(w or "").strip()] if isinstance(raw, list) else []
        text = _message(str(args.get("text") or ""))
        if not frm or not actor or not agent:
            raise refused("the message names no sending instance, agent or receiver")
        sc = self.reacher.reach(actor)           # who asks, and whom it reaches: the home's records, not the ask's
        if rows.instance_of(sc.me.id) != frm:
            raise refused(f"agent {sc.me.id[:8]} does not run on the Lighthouse instance that sent this")
        alias = ref.lower() in messaging.ALIASES
        if not alias and ref != agent:
            raise refused(f"the message names {ref[:8] or 'no agent'}, not agent {agent[:8]}")
        if not alias and with_:
            raise refused("--with goes with `coordinator`")
        to = self.reacher.nearest(sc, with_) if alias else self.reacher.find(sc.g, ref, sc.agents)
        if to is None or to.id != agent or to.id == sc.me.id:
            raise refused(f"agent {agent[:8]} is not whom agent {sc.me.id[:8]} reaches with that")
        row = to.agent
        if row is None or rows.own_instance is None or rows.instance_of(to.id) != rows.own_instance:
            raise refused(f"agent {agent[:8]} is not run by this Lighthouse instance")
        if group != (to.group or sc.g) or bool(args.get("alone")) != _alone(group):
            raise refused(f"agent {agent[:8]} is not in the group the message was checked for")
        said = self.reacher.sender(sc)
        rules = harnesses.get(row.harness or to.harness)
        fullscreen = bool(rules is None or rules.fullscreen)       # its screen, as the page opens a terminal
        got = self.started.send(row.id, messaging.envelope(said, text), fullscreen=fullscreen,
                                sender=messaging.sender_of(said, text))
        with self.lock:
            self.delivered[to.id] = self.delivered[row.id] = time.time()
        return sent_to(got)

    def _keep(self, group: GroupId, sender: str, kind: str, to: HomeAgent, text: str) -> None:
        self.runtime.record(group, sender, [{"type": ACTOR_MESSAGE, "id": f"{ACTOR_MESSAGE}:{uuid.uuid4().hex}",
                                             "payload": {"at": time.time(), "kind": kind, "to": to.id,
                                                         "to_name": to.name or (COORDINATOR_NAME if to.coordinator
                                                                                else None),
                                                         "text": text}}])

    # ---- the watches

    def _role_payload(self, row: Agent, sc: Optional[Scopes] = None) -> Dict[str, Any]:
        """The role record a coordinator agent's channel should hold now (organization's roles.py `payload`): its role;
        on its own, the groups its scope covers whole, which it reads, and their names where the user gave them
        others."""
        said = self.organization.role(row, lambda: sc or self.scopes(), self.application.group_titles)
        with self.lock:
            lead = row.id in self.leads
        return {**said, roles.LEAD: True} if lead else said

    def _put_role(self, row: Agent, want: Dict[str, Any]) -> None:
        """The role record `want` put in the agent's channel, waited for, and kept as its last (`marked`)."""
        self.runtime.record(row.group, row.id, [{"type": ROLE, "id": f"{ROLE}:{row.id}:{uuid.uuid4().hex[:12]}",
                                                 "payload": want}], wait=True)
        with self.lock:
            self.marked[row.id] = want

    def _mark_roles(self, rows: Optional[List[Agent]] = None) -> None:
        """Each coordinator agent's channel marked as one and, on its own, with the groups it reads: a `role` record in
        it, put in as the platform's actions are (execution's `record`) once its group has a database -- the channel the
        session's id, whatever its harness (`ag --channel`) -- and again whenever what it should say changed (its scope
        set again, a group renamed or titled), never twice the same: what the channel holds is read once a platform's
        run, then kept (`marked`). `rows`: those coordinator agents alone (their scopes just set); else every one.

        One at a time (`marking`): what one reads of the scopes and of `marked`, and the record it puts in, are of one
        moment -- else the start's thread (`start`), having read the scopes before `set_scope` set them, put its record
        in after `set_scope`'s and the channel ended with a role record that reads none of the groups its scope covers,
        until the next look (`_run`)."""
        with self.marking:
            self._mark_roles_now(rows)

    def _mark_roles_now(self, rows: Optional[List[Agent]]) -> None:
        every = self.started.list()
        rows = [r for r in ([x.agent for x in every] if rows is None else rows) if r.role == reaching.COORDINATOR]
        if not rows:
            return
        sc = self.scopes(every)
        for r in rows:
            ch, group = r.id, r.group
            if not os.path.exists(home.db_path(self.organization.runs_under(group))):
                continue
            with self.lock:
                had = self.marked.get(ch)
            if had is None:
                had = self.organization.role_recorded(group, ch)
                if had is not None and had.get("role") == reaching.COORDINATOR and had.get(roles.LEAD):
                    with self.lock:                # a lead of before this process: one still
                        self.leads.add(ch)
            want = self._role_payload(r, sc)
            if had == want:
                with self.lock:
                    self.marked[ch] = want
                continue
            self._put_role(r, want)

    def looks(self) -> Tuple[Callable[[], Any], ...]:
        """What each look does, in order: roles marked, those closing themselves closed -- (37.3b) not the subagents,
        which the lighthouse app closes once each has answered; (37.3c) nor the watches, which it keeps and tells."""
        return (self._mark_roles, self.close_due)

    def _run(self) -> None:
        while not self.stop.wait(watching.WATCH_CHECK):
            for step in self.looks():
                try:
                    step()
                except Exception:  # noqa: BLE001 - never stop looking
                    pass

    def close(self) -> None:
        """No more looks at the watches: one under way -- its messages, its records -- ended first (STOP_WAIT at
        most)."""
        self.stop.set()
        if self.thread is not None and self.thread is not threading.current_thread():
            self.thread.join(STOP_WAIT)


def _not_at_box(to: HomeAgent, box: str) -> NotAtBox:
    """The refusal of a message the actor `to`'s terminal cannot take now (its message box `box`), said to the sender
    as what it can do about it."""
    who = ("the coordinator agent" + (f" over {to.over}" if to.over else "")) if to.coordinator \
        else f"actor {to.id[:8]}"
    return NotAtBox(f"not delivered: {who}'s terminal shows a dialog or a question, or holds something typed there and "
                    f"not sent (the user may be at it). Nothing was typed; try again in a while.", box)


def _took(got: Any) -> Optional[Dict[str, Any]]:
    """(2026-12-15) How another instance's agent took a message (its `deliver_routed`'s answer: `sent_to`'s), checked:
    {status, terminal, and what it waits for, if it does}; None for anything else."""
    if not isinstance(got, dict):
        return None
    took = cast(Dict[str, Any], got)
    status, terminal, waits = took.get("status"), took.get("terminal"), took.get("waits")
    if set(took) - {"status", "terminal", "waits"} or not isinstance(status, str) or not status \
            or not isinstance(terminal, bool) or ("waits" in took and waits not in (WAITS_TERMINAL, WAITS_TURN)):
        return None
    return {"status": status, "terminal": terminal, **({"waits": waits} if "waits" in took else {})}


def _message(text: Optional[str]) -> str:
    text = (text or "").strip()
    if not text:
        raise reaching.CoordinationError("an empty message")
    if len(text) > MESSAGE_CHARS:
        raise reaching.CoordinationError(f"a message of {len(text)} characters: at most {MESSAGE_CHARS}")
    return text


def _name_it(organization: Organization, group: GroupId, channel: str, name: str) -> None:
    try:
        organization.record_name(group, channel, name)
    except NamingError:
        pass
