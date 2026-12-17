"""The sessions started from the page (sessions.py's module doc): `Sessions`, importable from sessions.py as before --
a registry of RUNNERS, one per session (runner.py), each with its own lock and its commands run in order on its own
thread. The registry hands each command to its session's runner and, where the caller needs an answer, waits for it:
the page's answers are as they were. Two sessions' commands run at once; one session's slow step holds up its own.

LOCKING. `lock` guards the table of runners alone (`runners`), and is never held across anything else: not a command,
not a read of the table in agent.db, not a runner's own lock. A runner's lock is held across its own steps and its
readers' records (runner.py); `list` reads each runner's state without it.

A runner is made for a session the table has, as a command first comes for it (`_runner_of`); for one taken in
(`adopt`), before it is there. What only reads -- a terminal's output, the list, Chat's row -- waits for no command:
it reads the runner's drivers as they are.
"""

import dataclasses
import os
import sys
import threading
import time
import uuid
from typing import Any, Callable, Dict, Iterable, List, Literal, Optional, overload

from lighthouse.agents.model import event_types, roles
from lighthouse.utils.terminal import ptys
from lighthouse.agents.model.ports import NO_CONTRIBUTIONS, Contributions, ContributionsProvider
from lighthouse.agents.model.agent import (NOTHING_RUNNING, Agent, RunPhase, Answered, GroupId, HarnessName, Listed,
                                         Running, SentMessage)
from lighthouse.agents.model.ask import Asked, Choice
from lighthouse.core import home
from lighthouse.agents import log as agent_log
from lighthouse.agents.execution.harnesses.executor import Machine
from lighthouse.agents.execution.runtime import actions, facts, launch, on_machine, sessions
from lighthouse.agents.execution.runtime.on_machine import LOCAL
from lighthouse.agents.execution.runtime.drivers import held
from lighthouse.agents.execution.runtime.drivers.terminal import STOP_KEYS
from lighthouse.agents.execution.runtime.errors import SessionError
from lighthouse.agents.execution.runtime.runner import Runner, stored_unsent
from lighthouse.agents.execution.runtime.sessions import ALONE, GROUP_NAME, PERMISSION_MODES, SESSION_ID, SENT_KEPT
from lighthouse.agents.execution.runtime import agents

CLOSE_WAIT = 5.0                   # the platform's end: how long the commands still running are waited for, all told


class Sessions:
    """The sessions started from the page, and their agents. Thread-safe: the server's handlers share one.
    `on_change(gatherer, session_id)` is told each time a session's state changes (the server rings its streams with
    it). `contributions`: what the application gives each agent at its launch (lighthouse/agents/model/ports.py), asked
    as it starts; None, nothing. `on_discarded(gatherer, session_id)` is told of a session discarded, once its rows are
    gone (the application's side, which lets go of its own: lighthouse/agents/model/ports.py's `agent_discarded`);
    `on_closed(gatherer, session_id)` of each closed (`stop`), once its process has ended (the application's side,
    which stops the commands its executor still runs for it: ports.py's `agent_closed`).
    `instructions(group, agent)`: what a coordinator agent is told on every run (coordination's scopes.py), handed in
    where the agent layer is wired (service/process.py); None, none."""

    def __init__(self, on_change: Optional[Callable[[str, str], None]] = None,
                 contributions: Optional[ContributionsProvider] = None,
                 on_discarded: Optional[Callable[[str, str], None]] = None,
                 instructions: Optional[Callable[[str, str], str]] = None,
                 on_closed: Optional[Callable[[str, str], None]] = None):
        self.on_change = on_change
        self.role_instructions = instructions       # what a coordinator agent is told: coordination's (`told`)
        self.on_discarded = on_discarded
        self.on_closed = on_closed
        self.contributions = contributions or NO_CONTRIBUTIONS
        #: Whether its group's records say the agent asks the user something now (a question, a plan, a permission a
        #: hook reported): the agent service's (process.py's `build`). A panel is not made for what they already say.
        self.asks_known: Callable[[str, str], bool] = lambda group, session_id: False
        self.lock = threading.Lock()                # `runners`, the table of them, alone
        self.runners: Dict[str, Runner] = {}       # each session's runner, by its id, once a command came for it
        self.machines: Dict[str, Optional[Machine]] = {}   # where each one's machine tools go, as it last started
        self.skill_roots: Dict[str, str] = {}              # native skill directory of each headless launch
        self.closing = False            # the platform stopping: what ends now is kept, and no command is taken
        self.detached = False           # this process let go of its agents: the supervisor holds them on (`detach`)
        # what the supervisor held for this process's sessions while none was there (drivers/held.py): taken back
        # (`reattach`), each its newest; the rest let go of
        self.held = held.held()
        # (32.3c2) and each client's, for the agents a process from before left running there: a client not reached
        # now keeps its agents as they are (not stopped), each taken back once it is (runner.py's `open_terminal`)
        there = agents.placed_running()
        unreached: List[str] = []
        for machine in sorted(set(there.values())):
            if held.client(machine) is None:
                unreached += [sid for sid, m in there.items() if m == machine]
                continue
            for sid, listings in held.held(machine).items():
                self.held.setdefault(sid, []).extend(listings)
        # a process from before is gone: what it was running stopped, and kept -- but what the supervisor held
        # meanwhile, taken back
        self.stopped_at_start, known = agents.left_running([*self.held, *unreached])
        for sid in [sid for sid in self.held if sid not in known]:
            for listing in self.held.pop(sid):           # no session of the table: nothing to take back
                held.let_go(listing.name, listing.machine)
        # this Python's own ag, asked once (a process of its own, about 0.25 s): ahead of what needs it first -- an
        # agent's environment, its start -- not on it
        threading.Thread(target=launch.own_ag, name="own-ag", daemon=True).start()

    # -- the runners

    @overload
    def _runner(self, session_id: str, make: Literal[True] = True, removed: bool = False) -> Runner: ...

    @overload
    def _runner(self, session_id: str, make: bool, removed: bool = False) -> Optional[Runner]: ...

    def _runner(self, session_id: str, make: bool = True, removed: bool = False) -> Optional[Runner]:
        """The session's runner; made now, with `make`, if it has none -- only for an agent of this process's Lighthouse
        instance (step 43: agents.py's `mine`): another's, SessionError saying which instance runs it (instances.py's
        `refusal`), never a process of it started here beside that one's."""
        with self.lock:
            runner = self.runners.get(session_id)
        if runner is not None or not make:
            return runner
        if not agents.mine(session_id) and not (removed and agents.gone(session_id)):   # (its row read without the
            from lighthouse.agents.execution.runtime import instances                     # lock: module doc)
            raise SessionError(instances.refusal(session_id, agents.instance_of(session_id)))
        with self.lock:
            runner = self.runners.get(session_id)
            if runner is None:
                runner = self.runners[session_id] = Runner(self, session_id)
            return runner

    def _runner_of(self, session_id: str, removed: bool = False) -> Optional[Runner]:
        """The runner of a session the table has; None for one it does not have (and has no runner for). `removed`:
        (step 45) one of a removed Lighthouse instance's agents may be made here too -- to close or discard it alone."""
        runner = self._runner(session_id, make=False)
        if runner is None and self._row(session_id) is not None:
            runner = self._runner(session_id, removed=removed)
        return runner

    @property
    def renames(self) -> Dict[str, str]:
        """Each session's command naming it, held for its turn's end (`rename`)."""
        with self.lock:
            runners = list(self.runners.values())
        return {r.session_id: r.rename_held for r in runners if r.rename_held is not None}

    # -- the table

    def told(self, s: Agent) -> Optional[str]:
        """What the agent `s` is told besides its harness's own instructions, on every run: its role's (launch.py's
        `instructions`, by what this registry was given: coordination's scopes.py `instructions`); None for an actor."""
        return launch.instructions(s, self.role_instructions)

    def extra_args(self, s: Agent, token: Optional[str] = None, headless: bool = False,
                   given: Optional[Contributions] = None) -> List[str]:
        """What the agent `s` is started with besides its harness's own options: what the application gives it
        (`contributions`, asked with the agent as AgentAPI's `session` gives it), as its harness takes it (launch.py's
        `contributed_args`: instructions of its own where its role tells it some -- a coordinator agent made so while it
        ran is told none, and takes the application's as an actor does); its harness's own subagent tool left out
        where the settings say so (`own_subagents`); where its machine tools go kept for its launch (`machine`). `token`:
        its run's (run_tokens.py's `mint`), which its MCP servers' calls and its executor's commands carry."""
        from . import run_tokens
        if token and token.startswith(run_tokens.LOCAL_ONLY):
            self.machines.pop(s.id, None)
            self.skill_roots.pop(s.id, None)
            # Lighthouse cannot authorize shared tools for this run. Keep the
            # harness's configured restrictions, including its subagent policy.
            return launch.own_subagents(s)
        if given is None:
            given = self.contributions.launch(s.session())
        mode = launch.machine_tools_mode(s)
        self.machines[s.id] = launch.machine_of(given, s, token, mode)
        self.skill_roots.pop(s.id, None)
        skill_root = launch.app_skill_root(given, s, headless, mode)
        if skill_root and headless:
            self.skill_roots[s.id] = skill_root
        return [*launch.contributed_args(given, s, own=bool(self.told(s)) if s.role else False,
                                         token=token, skill_root=skill_root, mode=mode),
                *launch.own_subagents(s)]

    def machine(self, s: Agent) -> Optional[Machine]:
        """Where the agent `s`'s machine tools go, as what it was last given said (`extra_args`, asked as it is
        started): its launch gives them to its executor (launch.py's `launched`); None, its own."""
        return self.machines.get(s.id)

    def _row(self, session_id: str) -> Optional[Agent]:
        return agents.get(session_id)

    def keep_facts_of_all_once(self) -> None:
        """Every session of the table given its facts, once for a home (facts.py's `keep_all_once`), in the background:
        those kept from before facts were."""
        threading.Thread(target=facts.keep_all_once, args=(agents.every(),), name="runtime-facts-all",
                         daemon=True).start()

    def record_stopped_at_start(self) -> None:
        """The sessions a process from before left running, stopped and kept as this one started, kept as facts
        (facts.py) -- once facts are kept at all (`actions.ENABLED`), which the server sets after making this."""
        for session_id in self.stopped_at_start:
            row = self._row(session_id)
            if row is not None:
                facts.state(row.group, session_id, row)
        self.stopped_at_start = []

    def set_role(self, session_id: str, role: Optional[str]) -> None:
        """Its role from now on (the table's: COORDINATOR, or None): what it is, not how it runs -- its process goes on
        as it was, and what a later launch tells it is its role's (`told`)."""
        self.set_fields(session_id, role=role)

    def set_fields(self, session_id: str, **values: Any) -> None:
        row = agents.change(session_id, **values)
        if row is not None:
            if set(values) & set(facts.STATE_FIELDS):            # what it did, kept as a fact for `state` (facts.py)
                facts.state(row.group, session_id, row)
            self._changed(row.group, session_id)

    def _changed(self, group: GroupId, session_id: str) -> None:
        if self.on_change is not None:
            try:
                self.on_change(group, session_id)
            except Exception:  # noqa: BLE001 - a listener's trouble is not the session's
                pass

    def own(self, session_id: str) -> str:
        """The harness's own id for the session (`own_id`): the session's id for one the table does not have."""
        s = self._row(session_id)
        return self._own(s) if s is not None else session_id

    def _own(self, s: Agent) -> str:
        """The harness's own id for the agent `s`, `own_id` -- kept as its `harness_id` once the group names it,
        where the row had none."""
        got = sessions.own_id(s)
        if got != s.id and not s.harness_id:
            self.set_fields(s.id, harness_id=got)
        return got

    # -- what the page reads: no runner waited for

    def list(self) -> List[Listed]:
        """Every session the table has, newest first, each with what the runtime holds of it now (the model's
        Running): `queued` (its messages waiting), `pid` (the platform's process for it), `since` (when that started),
        `terminal` (whether that is a terminal) and `fullscreen` (whether it runs Claude Code's full screen), `answer`
        (the last answer typed from the page, `answer`), `typed` (when anything was last typed into its terminal) and
        `stopped_at` (when what was last typed there was a key that stops a turn alone; None: something else was --
        after its call before, its message taken back is still in Claude Code's input box untouched:
        agent_records.py's `taken_back`'s `since`, `took_back`), `box` (since that key, what its message box shows) and
        `sent` (its latest messages from Chat, as each came: `send`)."""
        with self.lock:
            runners = dict(self.runners)
        return [self._listed(s, runners.get(s.id)) for s in agents.every()]

    def listed(self, session_id: str) -> Listed:
        """The session as `list` has it."""
        row = agents.get(session_id)
        if row is None:
            raise StopIteration(session_id)
        with self.lock:
            runner = self.runners.get(session_id)
        if runner is not None:
            runner.recall()                          # (what its records say was not sent, said again after a restart)
            return self._listed(row, runner)
        listed = self._listed(row, None)
        unsent = stored_unsent(row.group, session_id)    # (no runner yet: read each time it is asked, never kept)
        if not unsent or listed.now is None:
            return listed
        return Listed(listed.agent, dataclasses.replace(listed.now, unsent=unsent))

    def live(self) -> List[str]:
        """(32.3a) The sessions whose process this registry holds, alive now: a terminal, or a headless agent's
        process -- those taken back after a restart among them (old_rule.py's `take`)."""
        with self.lock:
            runners = dict(self.runners)
        return sorted(sid for sid, runner in runners.items() if runner.run_now() is not None)

    def run_now(self, session_id: str) -> Optional[Dict[str, Any]]:
        """(32.3a) Its live process as old_rule.py's `due` reads it (runner.py's `run_now`); None: none live here."""
        runner = self._runner(session_id, make=False)
        return runner.run_now() if runner is not None else None

    @staticmethod
    def _listed(s: Agent, runner: Optional[Runner]) -> Listed:
        if runner is None:                       # (most: no command came for it since the platform started)
            return Listed(s, NOTHING_RUNNING)
        a, t = runner.agent, runner.terminal
        return Listed(s, Running(
            queued=[text for _, text, steered in a.given if steered] + list(a.queue) if a else [],
            terminal=t is not None,
            answer=runner.answered, typed=t.typed if t else None,
            stopped_at=(t.stopped or None) if t else a.stopped_at if a else None, shown=t.asks() if t else None,
            box=t.box() if t is not None and t.stopped else None,
            fullscreen=bool(t and t.fullscreen), pid=t.pid if t else a.pid if a else None,
            since=t.since if t else a.since if a else None,
            sent=list(runner.sent), holding=len(runner.later), unsent=list(runner.unsent),
            waiting_for=t.waiting if t is not None and t.exited is None and (t.first is not None or t.held) else None,
            native_only=t is not None and t.exited is None and t.tools == "local"))

    def output(self, session_id: str, since: int, wait: float = 0.0) -> Optional[ptys.Printed]:
        """What the session's terminal printed after byte `since`, waiting up to `wait` seconds for
        something: (bytes, where they end, whether they start further back than asked -- what was
        kept, all of it; exit code or None). None when it has no terminal."""
        runner = self._runner(session_id, make=False)
        t = runner.terminal if runner is not None else None
        if t is None:
            return None
        return t.output(since, wait)

    def redraw(self, session_id: str) -> None:
        """The session's full-screen terminal drawn all again by its process, where what is kept of what it printed
        (`output`) no longer holds the last time it was (its driver's `redraw`)."""
        runner = self._runner(session_id, make=False)
        t = runner.terminal if runner is not None else None
        if t is not None:
            t.redraw()

    # -- sessions made

    def create(self, group: GroupId, cwd: str, permission_mode: str = "auto", *, harness: HarnessName,
               model: Optional[str] = None, role: Optional[str] = None, alone: bool = False,
               machine: Optional[str] = None, reserved_id: Optional[str] = None) -> Agent:
        """A new session of `harness` in `gatherer` (a new group if none has the name), to run in `cwd`
        on `model` (None: the harness's default), for `role` (roles.py's `parse`: a role of the agent layer's own;
        None: an actor like any other -- an app's own agent among them, the platform's to record). An agent created in
        an existing private group is recorded there before its first message and runs under that group's home gatherer.
        The agent starts with its first message. With `alone`, it gets a new private group (`self:<its id>`) and runs
        under `gatherer`. The caller writes its `group` record (groups.py's `start_alone`). `machine` (32.3c2): the
        client its runs run on, `cwd` a path there; None: the home's. (32.3d1) That client is asked now whether it can
        run it -- its commit, its window and endpoints, the folder, made there where it is not -- so a start it can't
        take is refused at once, in plain words, never left to its first message: on_machine.py's `probe`."""
        group = (group or "").strip()
        under = None
        if not GROUP_NAME.fullmatch(group):
            private_id = group[len(ALONE):].removeprefix("app:") if group.startswith(ALONE) else ""
            if (alone or role or reserved_id is not None or not GROUP_NAME.fullmatch(private_id)
                    or not home.merged()):
                raise SessionError("a gatherer name can only contain letters, digits, '.', '_' and '-'")
            under = actions.runs_under(group)
            if not GROUP_NAME.fullmatch(under):
                raise SessionError(f"no gatherer to run {group!r} under")
        machine = (machine or "").strip() or None
        if machine in (None, LOCAL):
            machine = None
            cwd = os.path.abspath(os.path.expanduser((cwd or "").strip() or "."))
            if not os.path.isdir(cwd):
                raise SessionError(f"no directory {cwd}")
        else:
            cwd = on_machine.placeable(machine, harness, cwd)       # (SessionError, in plain words: why not)
        if permission_mode not in PERMISSION_MODES:
            raise SessionError(f"permission mode {permission_mode!r}: one of {', '.join(PERMISSION_MODES)}")
        if harness not in sessions.HARNESSES:
            raise SessionError(f"harness {harness!r}: one of {', '.join(sessions.HARNESSES)}")
        model = (model or "").strip() or None
        if model and not sessions.re.fullmatch(r"[A-Za-z0-9._:/@-]+", model):
            raise SessionError(f"{model!r} isn't a valid model name")
        try:
            own = roles.parse(role)
        except ValueError as exc:
            raise SessionError(str(exc)) from None
        if machine is not None:                      # (32.3d1) asked there last: nothing made there for a start refused
            cwd, _window = on_machine.There(machine).probe(cwd, on_machine.commit(), make=True)
        session_id = reserved_id or str(uuid.uuid4())
        its_group = ALONE + session_id if alone else group
        row = Agent(id=session_id, group=its_group, started_in=its_group, harness=harness, cwd=cwd,
                    permission_mode=permission_mode, created_at=sessions.timestamp(), status=RunPhase.STOPPED,
                    model=model, role=own, machine=machine)
        if reserved_id is None:
            made, created = agents.add(row, local=machine is None), True
        else:
            made, created = agents.add_reserved(row)
            if made.role != own:
                raise SessionError("the reserved coordinator ID belongs to a different session")
        if created:
            if under is not None:
                event = {"type": event_types.GROUP, "id": f"{event_types.GROUP}:{session_id}:first",
                         "properties": {"channel": session_id}, "payload": {"group": group, "under": under, "name": ""}}
                try:
                    actions.start_record(under, event)
                except (RuntimeError, OSError, ValueError) as exc:
                    self.discard(session_id)
                    if isinstance(exc, agent_log.SavedAfterWait):
                        raise SessionError("Lighthouse saved the session's membership record. Nothing was started "
                                           "because the wait ended.") from None
                    if isinstance(exc, actions.NotSaved) and exc.uncertain:      # (its record may be stored)
                        raise SessionError(f"Lighthouse could not confirm its record was saved on this machine "
                                           f"({exc}). Nothing was started.") from None
                    raise SessionError(f"Lighthouse couldn't record it ({exc}). Nothing was started.") from None
            facts.made(made.group, session_id, made)
            self._changed(made.group, session_id)
        return made

    def adopt(self, group: GroupId, session_id: str) -> Agent:
        """A session of `gatherer` not started here, taken into the table so the page can message it:
        resumed in the directory its calls named, permissions auto. The one there already, if it is."""
        if not GROUP_NAME.fullmatch(group or "") or not SESSION_ID.fullmatch(session_id or ""):
            raise SessionError("not a session of a gatherer")
        s = self._row(session_id)
        if s is not None:
            return s
        runner = self._runner(session_id)            # one at a time: by its runner, made before its row is there
        return runner.call(runner.adopt, group)

    # -- commands, each run by the session's runner: the answer waited for

    def send(self, session_id: str, text: str, cols: int = 120, rows: int = 32, fullscreen: bool = False,
             cid: Optional[str] = None, sender: Optional[Dict[str, Any]] = None) -> Listed:
        """The message to the session: typed into its terminal, if one is open -- only into its message box, empty: refused
        (NotAtBox) while a dialog, a menu, a question or a permission it asks has the keys, or while something typed
        there is not sent (its driver's `at_box`); else, as `chat_mode` says, its
        terminal opened (`cols` x `rows`, `fullscreen` as `terminal` takes it) with the message its first
        prompt, or a turn of its agent -- now, or, while one runs, after it -- the agent started if it is not
        running. A turn of the agent's running or waiting takes it in either mode. The session as `list` has it;
        the message kept in its group as sent from Chat (actions.py's `chat_sent`) once its harness has it -- typed,
        on its command line, given its agent (the runner's `_given`) -- and, before it is typed or queued, as being sent
        (`chat_sending`: what the call storing it links it by; `chat_not_sent` where it failed, or was never given: the
        runner's `_not_given`). `cid`:
        the send's id, as the page that sent it knows it (one made here if none): kept with it, before it is typed (`sent`), and with
        `chat_sent` -- Chat's view tells the message it became by it. `sender`: who it is from, another agent's message
        or a watch's news (model/sender.py's Sender: its envelope is `text`) -- kept with it, and in the group beside
        `chat_sent` as the record readers know it by (actions.py's `delivered`), when it is given; None: the user's, from
        Chat -- whose next message leaves the ones not sent unsaid (the runner's `unsent`: the user has had them)."""
        sent = SentMessage(cid=str(cid or f"chat:{uuid.uuid4().hex}")[:80], text=(text or "").strip(), at=time.time(),
                           sender=sender)
        kept = row = None
        if sent.text and not sent.text.startswith("/"):
            row = self._row(session_id)
            if row is not None:                  # Chat's view has it at once
                kept = self._runner(session_id)
                with kept.lock:
                    kept.sent.append(sent)           # (shown at once; the older ones dropped once it is taken)
                self._changed(row.group, session_id)
                try:
                    actions.chat_sending(row.group, row.id, sent.text, sent.at, sent.cid,   # before the harness can
                                         sender)                                            # have it
                except (actions.NotSaved, agent_log.SavedAfterWait) as exc:
                    with kept.lock:                  # not taken: it alone gone -- what was there before, and what
                        if sent in kept.sent:        # another send did meanwhile, as they are
                            kept.sent.remove(sent)
                    self._changed(row.group, session_id)
                    if isinstance(exc, agent_log.SavedAfterWait):
                        actions.chat_not_sent(row.group, row.id, sent.cid)
                        raise SessionError(f"Lighthouse confirms {exc}. Nothing was sent.") from None
                    if exc.uncertain:                # (its record may be stored all the same: a record that it
                        actions.chat_not_sent(row.group, row.id, sent.cid,   # was not sent asked for -- no more
                                              "its record could not be confirmed saved on this machine")
                        raise SessionError(f"Lighthouse could not confirm the message's record was saved on this "  # is
                                           f"machine ({exc}). Nothing was sent.") from None            # known of it
                    raise SessionError(f"Lighthouse couldn't save the message on this machine ({exc}). "
                                       "Nothing was sent.") from None
                with kept.lock:                      # taken: the oldest shown let go, and -- the user's own -- what
                    del kept.sent[:-SENT_KEPT]       # was said not sent before it (the user has had them)
                    cleared = sender is None and bool(kept.unsent)
                    if sender is None:
                        kept.unsent.clear()
                        kept.dismissals = getattr(kept, "dismissals", 0) + 1     # (what a `recall` read before
                        #                                                           this is not put back)
                if cleared:
                    self._changed(row.group, session_id)
        try:
            got = self._send(session_id, text, cols, rows, fullscreen, sent if kept is not None else None)
        except Exception:
            if kept is not None:                 # not sent: not kept
                with kept.lock:
                    if sent in kept.sent:
                        kept.sent.remove(sent)
            if row is not None:
                actions.chat_not_sent(row.group, row.id, sent.cid)
            raise
        return got

    def _send(self, session_id: str, text: str, cols: int, rows: int, fullscreen: bool,
              sent: Optional[SentMessage] = None) -> Listed:
        text = (text or "").strip()
        if not text:
            raise SessionError("the message is empty")
        runner = self._runner_of(session_id)
        if runner is None:
            raise SessionError(f"no session {session_id} started from the platform")
        return runner.call(runner.send, text, cols, rows, fullscreen, sent)

    def switch_harness(self, session_id: str, harness: HarnessName, idle: Callable[[], bool]) -> None:
        runner = self._runner_of(session_id)
        if runner is None:
            raise SessionError(f"no session {session_id} started from the platform")
        runner.switch_harness(harness, idle)

    def stop(self, session_id: str) -> Listed:
        """The session's agent ended: its stdin closed, so it exits and the session shows Closed until
        the next message resumes it; a kept session with no process is closed so at once, and so is one that ran
        and has no process now (its end recorded now: `ended`), unless a process outside has it open. In the middle
        of a turn, the turn is cut off (its process group terminated) and what waits is dropped. A terminal is closed as a terminal window is: hung up,
        whatever it was doing, and its end recorded before this returns, so the session can be opened
        again straight away. Then the application told (`on_closed`): every close alike -- the platform's, a
        coordinator's, an agent's own -- has the commands its executor runs for it stopped, in that one place; what it
        answers said, the session closed all the same. The session as `list` has it."""
        runner = self._runner_of(session_id, removed=True)   # (step 45: a removed instance's agent, closed here)
        if runner is None:
            raise SessionError(f"no session {session_id} started from the platform")
        got = runner.call(runner.stop, not agents.mine(session_id) and agents.gone(session_id))
        if self.on_closed is not None:
            try:
                self.on_closed(got.agent.group, session_id)
            except Exception as exc:  # noqa: BLE001 - its commands: what went wrong said, the close done
                print(f"platform: the commands of {session_id} not stopped as it closed: {exc}", file=sys.stderr,
                      flush=True)
        return got

    def discard(self, session_id: str) -> None:
        """A session that never started, forgotten (module doc): its row deleted, and the agent layer's rows of it as an
        actor (store.discard_actor); then the application told (`on_discarded`), which lets go of its own -- what it
        answers said, the session forgotten all the same. Refused while a process of the platform's runs for it, or a
        message waits for one, and once a turn of it has ended; that its group has no conversation of it is the caller's to tell (the view's
        `has_conversation`)."""
        runner = self._runner_of(session_id, removed=True)   # (step 45: a removed instance's agent, discarded here)
        if runner is None:
            raise SessionError(f"no session {session_id} started from the platform")
        local = agent_log.local_records(session_id)          # (asked while its row is there to ask by)
        s = runner.call(runner.discard, local)
        with self.lock:
            if self.runners.get(session_id) is runner:
                del self.runners[session_id]
        if local is None:
            facts.discarded(s.group, session_id)
        if self.on_discarded is not None:
            try:
                self.on_discarded(s.group, session_id)
            except Exception as exc:  # noqa: BLE001 - its own rows: what went wrong said, the discard done
                print(f"platform: the application's rows of {session_id} not let go: {exc}", file=sys.stderr,
                      flush=True)
        self._changed(s.group, session_id)

    def put_away(self, session_id: str, before: float) -> bool:
        """The session's process ended as the platform's own end ends it, its end KEPT (module doc) -- shown
        Idle, and resumed by its next message or terminal -- if nothing was done with it since `before`: not
        started since, nothing typed into its terminal, no answer being typed into it, nothing its terminal shows asked
        (a dialog, a menu, a panel: the driver's `asks`, as the list's `shown`), no turn of its agent's running or
        waiting, no command of it running or waiting. Whether it was put away; a terminal's end is recorded before this
        returns. Which processes, and when, is the platform's (put_away.ts's `Rest`)."""
        runner = self._runner(session_id, make=False)
        if runner is None:
            return False
        try:
            done, put = runner.call_if_free(runner.put_away, before)
        except SessionError:
            return False
        return bool(done and put)

    def terminal(self, session_id: str, cols: int = 120, rows: int = 32, fullscreen: bool = False,
                 prompt: Optional[str] = None) -> Listed:
        """The session opened in a terminal, `cols` x `rows`: its interactive Claude Code, started unless
        it runs already -- in its classic screen, or with `fullscreen` the screen its settings choose --
        with `prompt` its first message (typed into it, if it runs already). Its idle `-p` agent is ended
        first; refused while that one's turn runs, or while another process has the session open. The
        session as `list` has it."""
        if not sessions.TERMINALS:
            raise SessionError("a terminal needs a Unix pseudo-terminal, which this system does not have")
        runner = self._runner_of(session_id)
        if runner is None:
            raise SessionError(f"no session {session_id} started from the platform")
        return runner.call(runner.open_terminal, cols, rows, fullscreen, prompt)

    def type(self, session_id: str, data: str) -> None:
        """What was typed in the page, to the session's terminal, as typed (its driver's `type`: a key that stops a turn
        held while the platform's own keys go in). Such a key (Esc) goes to the terminal at once, not behind the
        runner's commands -- a message waiting on its screen for its box, BOX_SETTLE -- which the terminal holds it
        for instead (`keys_ahead`): answered in milliseconds, typed after them; any other key in its place among
        them."""
        runner = self._runner(session_id, make=False)
        if runner is None:
            raise SessionError("the session has no terminal open")
        if data in STOP_KEYS:
            if runner.terminal is None and runner.interrupt():     # its agent run headless: its driver stops the turn
                return
            runner.type(data)
            return
        runner.call(runner.type, data)

    def cancel_question(self, session_id: str, ask: Asked, still_asking: Callable[[], bool]) -> None:
        """Deliver a question's cancellation only when this runner can do it immediately."""
        runner = self._runner(session_id, make=False)
        if runner is None:
            raise SessionError("the platform does not run this session")
        done, _ = runner.call_if_free(runner.cancel_question, ask, still_asking)
        if not done:
            raise SessionError("the session is busy receiving input. Try again.")

    def resize(self, session_id: str, cols: int, rows: int) -> None:
        """The terminal is `cols` x `rows` now: its process is told (SIGWINCH)."""
        runner = self._runner(session_id, make=False)
        if runner is None:
            raise SessionError("the session has no terminal open")
        runner.call(runner.resize, cols, rows)

    def rename(self, session_id: str, command: str) -> bool:
        """The harness's command that names the session (harness_kit's `rename_command`: the harness's `/rename ...`),
        held to be typed into its terminal once its turn is over (`rename_due`), in place of one held before: True,
        or False when the platform runs no terminal for it (nothing is held)."""
        runner = self._runner(session_id, make=False)
        if runner is None:
            return False
        return runner.call(runner.rename, command)

    def rename_due(self, idle: Iterable[str]) -> List[str]:
        """Each command held by `rename` typed into its session's terminal, where the session is in `idle` -- its turn
        over and nothing asked, so its terminal waits on a prompt, not in a dialog where Enter would pick an option --
        and its input box is the harness's alone (its driver's `box_is_free`); a session with a command of its own
        running or waiting, held for the next time. The sessions it was typed for."""
        idle = set(idle)
        with self.lock:
            due = [r for sid, r in self.runners.items() if sid in idle and r.rename_held is not None]
        typed: List[str] = []
        for runner in due:
            try:
                done, was_typed = runner.call_if_free(runner.type_rename)
            except SessionError:
                continue
            if done and was_typed:
                typed.append(runner.session_id)
        return typed

    def answer(self, session_id: str, ask: Asked, choice: Choice) -> Answered:
        """What the session's terminal asks (the view's `asking_of`: a question, a plan to approve, a permission) answered
        with `choice` (answers.py): its keys typed into the terminal one at a time, ANSWER_GAP apart, as if picked
        there. Refused where the platform has no terminal for the session, or where something was typed into
        it since it asked -- its dialog may no longer be as it first showed -- or, codex's, where the terminal
        opened after it asked: codex does not ask again on resuming. A permission is refused too where the terminal
        opened after it asked (the process that asked is gone, and its dialog with it) or its screen shows no dialog
        (its driver's `dialog`: the keys would go into its message box); once its keys are in, its dialog closing is
        what settles it here (`watch_closing`). -> the answer, as `list` then has it: {call (what it answered: the view's
        `id`), summary, expect (what the harness's result for the call will hold), at}. A dialog only its screen shows
        (the model's ask.py DIALOG): one of its options picked."""
        runner = self._runner(session_id, make=False)
        if runner is None:
            raise SessionError("the platform doesn't run this session's terminal. Answer it in the terminal that does.")
        return runner.call(runner.answer, ask, choice)

    # -- the platform's end

    def reattach(self) -> List[str]:
        """What the supervisor held for this process's sessions while no agent service was there taken back, each
        session's newest process (runner.py's `reattach`): its terminal, or its headless agent. The others -- an
        older one ending as the newest started -- let go of. -> the sessions taken back."""
        taken: List[str] = []
        for sid, listings in list(self.held.items()):
            newest, *older = sorted(listings, key=lambda p: (p.state == "running", p.started), reverse=True)
            for listing in older:
                held.let_go(listing.name, listing.machine)
            try:
                self._runner(sid).reattach(newest)
                taken.append(sid)
            except Exception as exc:  # noqa: BLE001 - one not taken back is let go of; the rest go on
                print(f"agent service: session {sid} not taken back ({exc!r}): its process let go of", file=sys.stderr,
                      flush=True)
                held.let_go(newest.name, newest.machine)
        self.held = {}
        return taken

    def detach(self) -> None:
        """This process lets go of its agents, which the supervisor holds on (the agent service stopping under one,
        to be started again): no command taken from now on, none ended, no end recorded (`close` does nothing after)."""
        with self.lock:
            self.closing = self.detached = True
            runners = list(self.runners.values())
        for runner in runners:
            runner.detach()

    def close(self) -> None:
        """Every agent's stdin closed, so each ends after its turn; any still running after 5 s is
        stopped; every terminal hung up, and killed if still there after 5 s. Returns once each one's
        end is recorded. Each is kept: the platform's end did not close it. The commands waiting are refused, and
        those after; those running given CLOSE_WAIT, all told. Nothing, once this process has let go of them
        (`detach`)."""
        if self.detached:
            return
        with self.lock:
            self.closing = True
            runners = list(self.runners.values())
        for runner in runners:
            runner.begin_close()
        for runner in runners:
            runner.finish_close()
        end = time.time() + CLOSE_WAIT
        for runner in runners:
            runner.join(end - time.time())
