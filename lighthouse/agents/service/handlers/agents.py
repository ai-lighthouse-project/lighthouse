"""Agents: start, send, stop, answer, close, reopen, discard, rename; agents, state, detail, harnesses, models
(DESIGN.md, "AgentAPI"): execution's agents (the parts' `execution` and `runtime`), organization's groups and names
(`organization`), knowledge's reads of them (`knowledge`), and the coordinator agents (service/actors.py).

Transitional calls (DESIGN.md's table), what today's routes and modules read until the stage that removes them:

    sessions(), session(agent)         today's rows of the sessions started from the platform (stage 5)
    home_records(group, agents)        today's records of some agents of a group, as the home lists them (stage 4)
    put_away(agent, unused_since)      the platform's process for an agent left unused ended, kept to resume (stage 5)

`run_of(actor, token)` -- as whom a call the platform carries for an agent is answered, by its run's token (step
32.2b) -- is callers.py's rule, asked of the platform. `old_rule()` -- the runs still on the old rule, and those that
could not be started again with a token (32.3a) -- is execution's (runtime/old_rule.py).

What an agent's `lighthouse actors <op>` asks is actors.py's, each its own call (step 22.4b: `actors_op` gone).
"""

import contextlib
import time
import uuid
from typing import Any, Callable, Dict, List, Optional, Sequence, cast

from lighthouse.agents import log as agent_log
from lighthouse.agents.execution import harnesses
from lighthouse.agents.execution.runtime import actions
from lighthouse.agents.model.errors import Invalid, NotFound, Refused
from lighthouse.agents.model.event_types import CONTEXT_STREAM, NOTICE_DISMISSED
from lighthouse.agents.protocols.agent_api import (AgentId, Harness, OldRuleRun, Renamed, RunOf, Said, Sent, StartSpec,
                                                Started, Version)
from lighthouse.agents.model.agent import COORDINATOR, GroupId, harness_of
from lighthouse.agents.model import sender as senders
from lighthouse.agents.model.ask import PLAN, QUESTION, Asked, Choice
from lighthouse.agents.model.agent import HarnessName
from lighthouse.agents.service.handlers.parts import AgentParts
from lighthouse.agents.service.handlers.today import today_errors


@contextlib.contextmanager
def _refused():
    """today_errors, and today's other refusals with a reason to show (a ValueError: a group's, a name's, an answer's
    that does not fit the question): Refused, the reason its text."""
    try:
        with today_errors():
            yield
    except ValueError as exc:
        raise Refused(str(exc)) from exc


def _said_kind(said: Optional[Said]) -> Optional[str]:
    """`send`'s `said`'s kind: a string, else None (none it names)."""
    kind = said.get("kind") if said else None
    return kind if isinstance(kind, str) and kind else None


#: The most of a note's words kept, and of its stream's name (`send`'s `note`).
NOTE_CHARS = 2000
NOTE_LABEL = 60


def _said_classes(said: Optional[Said]) -> Dict[str, Any]:
    """`send`'s `said`'s (1.16) `shared`, `kept` and `line`, as the platform stamped them from the app's manifest: those
    given (sender.py's `app` keeps each only as the protocol allows it)."""
    got: Dict[str, Any] = {}
    for key in ("shared", "kept", "line"):
        value = said.get(key) if said else None
        if value is not None:
            got[key] = value
    return got


def _said_fields(said: Optional[Said]) -> Dict[str, Any]:
    """`send`'s `said`'s fields, by name: an object, else none."""
    fields: Any = said.get("fields") if said else None
    if not isinstance(fields, dict):
        return {}
    return {str(k): v for k, v in cast(Dict[Any, Any], fields).items()}


class AgentsCalls:
    parts: AgentParts
    _version: Callable[[], Version]                         # LocalAgentAPI's
    _given: Callable[[], Any]                               # LocalAgentAPI's

    def _dialog(self, agent: AgentId) -> Optional[Asked]:
        """What the agent's terminal -- the platform's -- shows asking the user now, where a message typed into it
        would answer the dialog (its harness's `messages_answer_asks`: codex's): a question its turn waits on (a
        message's keys would pick its options), or the plan it asks whether to take (Enter would take it). None:
        nothing, or a harness whose dialogs a message waits for."""
        try:
            row = self.parts.knowledge.session(self.parts.execution, agent)
        except NotFound:
            return None
        rules = harnesses.get(row.agent.harness)
        now = row.now
        if now is None or rules is None or not rules.messages_answer_asks or not now.terminal:
            return None
        said = self.parts.knowledge.asking_of(row.agent.group, agent, row.agent.cwd, self.parts.follower)
        ask = Asked.of(said, row.agent.harness) if said is not None else None
        if ask is None or ask.goes_on or (now.since or 0) > (ask.at or 0) or (now.typed and now.typed >= (ask.at or 0)):
            return None                              # answered as it works; or not shown there, or touched since
        return ask

    # -- commands ------------------------------------------------------------------------------------------------------

    def start(self, spec: StartSpec) -> Started:
        """A new session in the platform's table (execution's `create`), on the harness `spec` names (StartSpec's
        default where its maker named none; "": the home's, the runtime's `start_harness`, step 25); its agent starts
        with its first message -- `machine`, whether its harness can give its machine tools to an executor (it has a
        machine part), which the platform then opens for it. In a group of its own (`alone`), run under `group`
        (groups.py's `start_alone`). A coordinator agent (role COORDINATOR): a new one in `group`, or on its own run
        under it (`alone`), with no message yet, its harness the first that runs here where `spec` names none
        (coordination's actors.py `start`) -- covering no one until its scope is set (`set_scope`). Of `spec`, today's code
        does not take the message, the name, the driver or the contributions: the platform sends the first message
        itself, and gives every agent its tools (stage 5)."""
        started = self.parts.execution
        harness = HarnessName(spec.harness or self.parts.runtime.start_harness())
        with _refused():
            if spec.reserved_id is not None:
                try:
                    valid = str(uuid.UUID(spec.reserved_id, version=4)) == spec.reserved_id
                except ValueError:
                    valid = False
                if spec.role != COORDINATOR or spec.message is not None or not valid:
                    raise Invalid("only coordinator starts without a message accept a reserved UUID")
            if spec.role == COORDINATOR:
                reserved = {"reserved_id": spec.reserved_id} if spec.reserved_id is not None else {}
                if self.parts.coordination is None:
                    raise Refused("this platform runs no coordinator agents")
                made = self.parts.coordination.start(spec.group, spec.cwd or None, harness, spec.model,
                                                     alone=spec.alone, **reserved)
            elif spec.alone:
                if spec.machine:
                    raise Refused("an agent on its own is started on the home: start it in a group to place it on "
                                  "a client (32.3c2)")
                made = self.parts.organization.start_alone(started, spec.group, spec.cwd, harness, spec.permission_mode,
                                                           spec.model)
            else:
                there: Dict[str, Any] = {"machine": spec.machine} if spec.machine else {}   # (10.21) none: the home
                made = started.create(spec.group, spec.cwd, spec.permission_mode, harness=harness, model=spec.model,
                                      role=spec.role, **there)
                if spec.machine is None:
                    self.parts.remember_creation(made.id, made.group)
        rules = harnesses.get(made.harness)
        return Started(agent=made.id, v=self._version(), machine=rules is not None and bool(rules.machine_route))

    def send(self, agent: AgentId, text: str, *, sender: Optional[str] = None, said: Optional[Said] = None,
             note: Optional[str] = None, cid: Optional[str] = None, group: Optional[GroupId] = None, cols: int = 120,
             rows: int = 32, fullscreen: Optional[bool] = False) -> Sent:
        """The message typed into its terminal, or one opened for it (`cols` x `rows`, `fullscreen`; None: its
        harness's own way, harness_kit's `fullscreen`), or given to its agent (sessions.py's `send`); one of `group` not
        started here taken into the platform's table first (`adopt`). While the terminal the platform runs for it asks
        whether to take its plan (the Server's `dialog`: codex's), the message is what to change instead ("No, stay in
        Plan mode", then the message). Refused while it waits on a question there, and while its terminal's message box
        cannot take it (its `box` in the details).
        Today's code tells no agent who a message is from but coordination's own (`lighthouse actors send`): a message with
        a `sender` -- an app's, to an agent of its own (app_agents.py) -- is typed as the person's would be. It is never
        what to change of a plan: refused while the terminal asks anything, as its message box cannot take it then.
        With `said` too, it is kept as the app's message, beside it, as who it is from (model/sender.py's `app`: the
        runtime's `delivered` record), which Chat draws it by and the policies leave out of what the user asked;
        `said`'s `by_user` true says its words are the user's own the app carries (a Notes line), else they are the
        app's own (the executor's note of a background command's end).
        With `note` (10.12), an app's message (`sender` and `said`) is never typed and never wakes the agent: it is kept
        as a note in its channel (`_note`), which its next model call carries."""
        if note is not None:
            return self._note(agent, text, note, sender, said, cid, group)
        started = self.parts.execution
        with _refused():
            if group and agent:                          # one not started here: in the table, to be messaged
                agent = started.adopt(group, agent).id
            if fullscreen is None:                       # as its harness runs best
                known = self.parts.runtime.row(agent)
                rules = harnesses.get(known.harness if known is not None else None)
                fullscreen = rules is None or bool(rules.fullscreen)
            held = (self.parts.dialog or self._dialog)(agent) if sender is None else None
            if held is not None and held.kind == PLAN:              # what to change, its plan dialog's own way
                started.answer(agent, held, Choice({"plan": "change", "text": " ".join(text.split())}))
                return Sent(v=self._version(), queued=False)
            if held is not None:
                rules = harnesses.get(held.harness)
                raise Refused(f"{rules.label if rules else 'It'} is asking a question in the terminal. Answer it there "
                              "or press Esc to stop the turn.")
            given = senders.app(sender, _said_kind(said), _said_fields(said), text,
                                by_user=bool(said and said.get("by_user") is True), classes=_said_classes(said)) \
                if sender and said is not None else None
            got = started.send(agent, text, cols, rows, fullscreen, cid, sender=given)
        return Sent(v=self._version(), queued=bool(got.now is not None and got.now.queued))

    def _note(self, agent: AgentId, text: str, stream: str, sender: Optional[str], said: Optional[Said],
              cid: Optional[str], group: Optional[GroupId]) -> Sent:
        """`send`'s `note`: the app's message kept as a note in the agent's channel -- a context_stream in the stream
        named `stream` (the app's label), its author the same, its words cut to NOTE_CHARS, and who it is from (`said`,
        and the app Sender made of it) -- which the policies give its next model call as a message from that stream,
        never as the user's; not typed, and never waking it. Stored once per `cid` (its id `note:<agent>:<cid>`: the
        log keeps an id once, from any number of callers). In its group, or `group` for one not started here."""
        if not sender or said is None:
            raise Invalid("a note is an app's own message: `sender` and `said`, please")
        words = text.strip()[:NOTE_CHARS]
        if not words:
            raise Invalid("a note says something")
        label = " ".join(str(stream).split())[:NOTE_LABEL] or sender
        known = self.parts.runtime.row(agent)
        under = known.group if known is not None else group
        if not under:
            raise Refused(f"{agent}: no group to keep its note in")
        given = senders.app(sender, _said_kind(said), _said_fields(said), words,
                            by_user=bool(said.get("by_user") is True), classes=_said_classes(said))
        event: Dict[str, Any] = {
            "type": CONTEXT_STREAM, "id": f"note:{agent}:{cid or uuid.uuid4().hex}", "properties": {"channel": agent},
            "payload": {"stream": label, "author": label, "text": words, "timestamp": time.time(),
                        "said": {"kind": given["kind"], "fields": given["fields"], "by_user": given["by_user"],
                                 **{key: given[key] for key in ("shared", "kept", "line") if key in given}},
                        "sender": given}}
        try:
            local = agent_log.local_records(agent)
            if local is not None:          # a copy's own local session: the note is its record, on this machine
                local.before(under, agent, [event])
            else:
                self.parts.organization.insert(under, [event])
        except RuntimeError as exc:
            if getattr(exc, "uncertain", False):       # (sent, its answer not had: sent again with its id, kept once)
                raise Refused(f"the note may or may not have been kept: {exc}") from None
            raise Refused(f"the note was not kept: {exc}") from None
        return Sent(v=self._version(), queued=False)

    def switch_harness(self, agent: AgentId, harness: str) -> Version:
        runtime = self.parts.runtime
        if harness not in runtime.available():
            raise Refused(f"{harness} is unavailable on this Lighthouse instance.")
        session = runtime.row(agent)
        if session is None:
            raise Refused("Only managed Lighthouse agents can change harness.")
        def idle() -> bool:
            state = self.parts.knowledge.agent_now(self.parts.sessions, session.group, agent)
            return state.turn_over and state.asking is None
        with _refused():
            self.parts.execution.switch_harness(agent, HarnessName(harness), idle)
        return self._version()

    def stop(self, agent: AgentId) -> Version:
        """Its turn cut off, its idle agent ended, or its terminal closed (sessions.py's `stop`)."""
        with _refused():
            self.parts.execution.stop(agent)
        return self._version()

    def answer(self, agent: AgentId, ask_id: str, choice: Dict[str, Any]) -> Version:
        """What it asks whose id is `ask_id` answered with `choice` (answers.py; a menu's, {"pick": its option}): a
        dialog only its terminal's screen shows (status.py's `shown_ask`: a menu as it starts, a permission no hook
        reported), else what its group's records say it asks (`asking_of`: a question, a plan, a permission).
        Refused once that is no longer open. Typed into the platform's terminal for it, with its dialog's keys
        (sessions.py's `answer`)."""
        row = self.parts.knowledge.session(self.parts.sessions, agent)
        said = None
        if ask_id:
            shown = self.parts.knowledge.shown_ask(row.now.shown if row.now is not None else None, row.agent.harness)
            said = shown if shown and shown["id"] == ask_id else \
                self.parts.knowledge.asking_of(row.agent.group, agent, row.agent.cwd, self.parts.follower)
        ask = Asked.of(said, row.agent.harness) if said else None   # (typed here, at AgentAPI's edge: the wire's its id
        #                                                              and a choice)
        if ask is None or ask.names != ask_id:
            raise Refused("that question is no longer open")
        with _refused():
            self.parts.execution.answer(agent, ask, Choice.of(choice))
        return self._version()

    def dismiss_notice(self, agent: AgentId, group: GroupId, notice: Dict[str, Any]) -> Version:
        """Dismiss the specific model error or question Chat showed. A question blocking the turn is cancelled in
        the harness first, only if its input can be delivered now. An async question can be dismissed as work goes on."""
        known = self.parts.runtime.row(agent)
        group = known.group if known is not None else group
        call = notice.get("call")
        if isinstance(call, str) and call:
            said = self.parts.knowledge.asking_of(group, agent, follower=self.parts.follower)
            harness = known.harness if known is not None else (said or {}).get("harness")
            ask = Asked.of(said, harness_of(harness)) if said else None
            if ask is None or ask.kind != QUESTION or ask.names != call:
                raise Refused("that question is no longer open")
            if not ask.goes_on:
                def still_asking() -> bool:
                    latest = self.parts.knowledge.asking_of(group, agent, follower=self.parts.follower)
                    current = Asked.of(latest, ask.harness) if latest else None
                    return (current is not None and current.kind == QUESTION and not current.goes_on
                            and current.names == call and current.at == ask.at)

                with _refused():
                    self.parts.execution.cancel_question(agent, ask, still_asking)
            data: Dict[str, Any] = {"call": call, "interrupt": not ask.goes_on, "ask_at": ask.at}
        else:
            source, error_at = notice.get("source"), notice.get("at")
            if source not in ("stop", "failure") or not isinstance(error_at, (int, float)):
                raise Invalid("which error should be dismissed?")
            data = {"source": source, "error_at": error_at}
        event = actions.new_event(NOTICE_DISMISSED, **data)
        event["properties"] = {"channel": agent}
        local = agent_log.local_records(agent)
        if local is not None and data.get("interrupt"):
            if not local.after(group, agent, [event]):
                raise Refused("The question was cancelled, but Lighthouse could not confirm that its dismissal was saved.")
            return self._version()
        try:
            if local is None:
                self.parts.organization.insert(group, [event])
            else:
                local.before(group, agent, [event])
        except RuntimeError as exc:
            if getattr(exc, "uncertain", False):       # (sent, its answer not had: it may be kept all the same)
                raise Refused(f"the dismissal may or may not have been kept: {exc}") from None
            raise Refused(f"the dismissal was not kept: {exc}") from None
        return self._version()

    def discard(self, agent: AgentId) -> Version:
        """One that never started -- no process of it running, no conversation of it in its group (the view's
        `has_conversation`: an app's notes to an agent it started, which no model call has carried, are none) --
        forgotten: listed nowhere, nothing of it kept (sessions.py's `discard`). Every open page's list is told."""
        row = self.parts.knowledge.session(self.parts.sessions, agent).agent
        if self.parts.knowledge.has_conversation(row.group, agent):       # a history to keep
            raise Refused("it already has a conversation. Close it instead.")
        with _refused():
            self.parts.execution.discard(agent)
        self.parts.hub.ring(None, what="list")
        return self._version()

    def rename(self, agent: AgentId, name: str, *, group: Optional[GroupId] = None, harness: Optional[str] = None,
               cwd: Optional[str] = None) -> Renamed:
        """The reader's name for it ("": none): a `name` event in `group`, put in by ag (naming.py), given to its
        harness's own store too (`store`: what was done there, `error`: why not), and -- where the platform runs its
        terminal -- typed there as the harness's own command once its turn is over (sessions.py's `rename`; `terminal`:
        held for it). Its pages told."""
        given = self.parts.organization.clean_name(name)
        named = HarnessName(harness) if harness else None      # (the wire's: the harness the page says it runs)
        with _refused():
            self.parts.organization.record_name(group or "", agent, given)
        store = error = None
        try:
            store = self.parts.runtime.tell_name(named, self.parts.execution.own(agent), given, cwd)
        except harnesses.RenameError as exc:
            error = str(exc)
        rules = harnesses.get(named)
        command = rules.rename_command(given) if rules is not None else None
        terminal = bool(command) and self.parts.execution.rename(agent, command)
        self.parts.hub.ring(group, agent)                 # every open page's home: one types it, once it may
        return Renamed(v=self._version(), name=given, store=store, error=error, terminal=terminal)

    # -- queries -------------------------------------------------------------------------------------------------------

    def harnesses(self) -> List[Harness]:
        """Those a new agent can run on here (execution's `available`), as each harness's class knows it: its label,
        whether it runs in a terminal and headless; the default first -- the one `start` takes for "" (the runtime's
        `start_harness`: [start] harness, else Claude Code, where each runs; step 25)."""
        runtime = self.parts.runtime
        runs = runtime.available()
        default = runtime.start_harness() if runs else harnesses.DEFAULT
        out: List[Harness] = []
        for name in sorted(runs, key=lambda n: n != default):
            h = harnesses.get(HarnessName(name))
            if h is not None:
                out.append(Harness(name=name, label=h.label or name, default=name == default,
                                   terminal=h.runs_in_terminal, headless=bool(h.headless)))
        return out

    def models(self, harness: str) -> Dict[str, Any]:
        """As the harness lists them (execution's `models`): `harness` the wire's, named."""
        return self.parts.runtime.models(HarnessName(harness))

    # -- transitional (module doc) -------------------------------------------------------------------------------------

    def sessions(self) -> List[Dict[str, Any]]:
        """Every session started from the platform, newest first (the view's agents.sessions), as the wire has it."""
        from lighthouse.agents.execution.runtime import instances, session_sync
        from lighthouse.core import home as homes
        knowledge = self.parts.knowledge
        session_of = knowledge.session_of                # (looked up once, not for each agent)
        places = instances.places()                      # other instances' agents: their terminals read from their rows
        not_kept = session_sync.not_kept(homes.HOME)     # (11.13) what the server refused for good, a copy's
        return [session_of(s, places.get(s.agent.id), not_kept.get(s.agent.id))
                for s in knowledge.sessions(self.parts.sessions)]

    def session(self, agent: AgentId) -> Dict[str, Any]:
        """The agent's session, as `sessions` lists it (the view's agents.session)."""
        from lighthouse.agents.execution.runtime import instances, session_sync
        from lighthouse.core import home as homes
        listed = self.parts.knowledge.session(self.parts.sessions, agent)
        return self.parts.knowledge.session_of(listed, instances.places((agent,)).get(agent),
                                               session_sync.not_kept(homes.HOME).get(agent))

    def run_of(self, actor: AgentId, token: Optional[str] = None) -> RunOf:
        """As whom a call the platform carries for `actor` with its run's `token` is answered: the rule an agent's
        hello is held to (service/callers.py's `run_of`; DESIGN.md, "Step 32", 32.2b)."""
        from lighthouse.agents.service import callers
        return callers.run_of(actor, token)

    def old_rule(self) -> List[OldRuleRun]:
        """The runs still on the old rule, and those that could not be started again with a token (DESIGN.md, "Step
        32", 32.3a: execution/runtime/old_rule.py)."""
        from lighthouse.agents.execution.runtime import old_rule
        return [OldRuleRun(**r) for r in old_rule.rows()]

    def home_records(self, group: GroupId, agents: Sequence[AgentId]) -> List[Dict[str, Any]]:
        """Those agents of the group as the home lists them (the view's agents.home_records)."""
        return self.parts.knowledge.home_records(self.parts.sessions, group, agents, self._given())

    def put_away(self, agent: AgentId, unused_since: float) -> bool:
        """The platform's own process for the agent ended as the platform's own end ends it, kept -- shown Idle, and
        resumed by its next message or terminal -- if nothing was done with it since `unused_since` (sessions.py's
        `put_away`): whether it was."""
        return self.parts.execution.put_away(agent, unused_since)
