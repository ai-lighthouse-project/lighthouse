"""What the agent service uses of execution/ -- the part that runs agents, the only one that touches their processes
(DESIGN.md, "Step 22: the agent layer by its parts"; "As built (22.4a)"): an in-process contract, typed, as `Protocol`s.
Execution is lighthouse/agents/execution/ (runtime/, harnesses/, model_calls/); this is the interface in front of it.

    Started      the agents started here, as the part that runs them lists them: what organization and knowledge are
                 handed of execution (the Reacher's `started`, a start on its own, the home read's sessions)
    Execution    the agents it runs, each by its id: started, told (`send`), stopped, answered, typed into, put away,
                 discarded; their terminals; and the process's own life (taking back what the supervisor held, letting
                 go of it) -- the runtime's registry (runtime/registry.py's Sessions)
    Runtime      what execution knows of no one agent: what a new one can run on, a harness's models, whether an agent
                 made a model call, a new group's context made, an agent's environment, its name told to its harness,
                 builds, the context model's jobs, what History saves, the home's settings, the platform's address,
                 and the platform's actions kept in a group (runtime/part.py's Runtime, over the runtime's modules)

Each is satisfied as it stands -- the registry by its class, the rest by runtime/part.py -- and pyright holds them to it
(tests/test_types.py: the service's parts typed by these). Nothing here runs anything: model/ and the utilities alone.
"""

from typing import Any, Callable, Dict, Iterable, List, Optional, Protocol, Tuple

from lighthouse.agents.model.agent import Agent, Answered, GroupId, HarnessName, Listed
from lighthouse.agents.model.ask import Asked, Choice
from lighthouse.agents.model.job import Job
from lighthouse.utils.terminal.ptys import Printed


class Started(Protocol):
    """The agents started here (what organization and knowledge are handed of execution)."""

    def list(self) -> List[Listed]:
        """Every agent the table has, newest first, each with what is held of it now (the model's Running)."""
        ...

    def create(self, group: GroupId, cwd: str, permission_mode: str = "auto", *, harness: HarnessName,
               model: Optional[str] = None, role: Optional[str] = None, alone: bool = False,
               machine: Optional[str] = None, reserved_id: Optional[str] = None) -> Agent:
        """A new agent of `harness` in `group`, to run in `cwd` on `model`, for `role`; `alone`: listed on its own (its
        `group` record the caller's to write); `machine`: the client its runs run on (32.3c2; `cwd` a path there). It
        starts with its first message."""
        ...

    def discard(self, session_id: str) -> None:
        """One that never started, forgotten: its row and every row kept of it gone."""
        ...


class Execution(Started, Protocol):
    """The agents run here, each by its id (the runtime's registry)."""

    @property
    def renames(self) -> Dict[str, str]:
        """{agent: its harness's rename command}, held until its turn is over."""
        ...

    def adopt(self, group: GroupId, session_id: str) -> Agent:
        """An agent of `group` not started here, taken into the table so it can be messaged."""
        ...

    def send(self, session_id: str, text: str, cols: int = 120, rows: int = 32, fullscreen: bool = False,
             cid: Optional[str] = None, sender: Optional[Dict[str, Any]] = None) -> Listed:
        """The message to the agent: typed into its terminal (NotAtBox while its box can't take it), or given to its
        headless agent, as the home's settings say. `sender`: who it is from, another agent's message or a watch's news
        (model/sender.py's Sender), kept beside it as the runtime's `delivered` record; None: the user's."""
        ...

    def switch_harness(self, session_id: str, harness: HarnessName, idle: Callable[[], bool]) -> None:
        """Change a managed agent's harness at a model-call boundary."""
        ...

    def stop(self, session_id: str) -> Listed:
        """Its turn cut off, its idle agent ended, or its terminal closed."""
        ...

    def set_role(self, session_id: str, role: Optional[str]) -> None:
        """Its role from now on ("coordinator", or None): what it is, not how it runs -- its process goes on as it was."""
        ...

    def answer(self, session_id: str, ask: Asked, choice: Choice) -> Answered:
        """What its harness asks in its terminal, answered by keys."""
        ...

    def put_away(self, session_id: str, before: float) -> bool:
        """Its process ended and kept (Idle, not Closed), if nothing was done with it since `before`."""
        ...

    def terminal(self, session_id: str, cols: int = 120, rows: int = 32, fullscreen: bool = False,
                 prompt: Optional[str] = None) -> Listed:
        """The agent opened in a terminal, `prompt` its first message."""
        ...

    def type(self, session_id: str, data: str) -> None:
        """What was typed in the page, to its terminal."""
        ...

    def cancel_question(self, session_id: str, ask: Asked, still_asking: Callable[[], bool]) -> None:
        """Interrupt this blocking question immediately, or refuse. Check that it is still open at delivery."""
        ...

    def resize(self, session_id: str, cols: int, rows: int) -> None:
        """Its terminal's size."""
        ...

    def output(self, session_id: str, since: int, wait: float = 0.0) -> Optional[Printed]:
        """What its terminal printed after byte `since`, waiting up to `wait` seconds for something; None: none."""
        ...

    def redraw(self, session_id: str) -> None:
        """Its full screen drawn all again by its process."""
        ...

    def rename(self, session_id: str, command: str) -> bool:
        """Its harness's rename `command` typed into its terminal once its turn is over -> whether it has one."""
        ...

    def rename_due(self, idle: Iterable[str]) -> List[str]:
        """The renames held for those of `idle`, typed now."""
        ...

    def own(self, session_id: str) -> str:
        """The harness's own id for it (codex's thread, agy's conversation), else its id."""
        ...

    def reattach(self) -> List[str]:
        """What the supervisor held for this process's agents, taken back -> their ids."""
        ...

    def live(self) -> List[str]:
        """(32.3a) The agents whose process it holds, alive now."""
        ...

    def run_now(self, session_id: str) -> Optional[Dict[str, Any]]:
        """(32.3a) Its live process as the old rule's restart reads it; None: none live here."""
        ...

    def detach(self) -> None:
        """Its agents let go of, none ended: the supervisor holds them on."""
        ...

    def close(self) -> None:
        """Its agents ended (or, detached, left), nothing more taken."""
        ...

    def record_stopped_at_start(self) -> None:
        """What a process from before left running, kept as stopped facts."""
        ...

    def keep_facts_of_all_once(self) -> None:
        """Every agent of the table given its facts, once for a home."""
        ...


class Runtime(Protocol):
    """What execution knows of no one agent (module doc), and what it does for the other parts."""

    @property
    def HARNESSES(self) -> Tuple[str, ...]:
        """The harnesses an agent can be started on here, in their order."""
        ...

    @property
    def PERMISSION_MODES(self) -> Tuple[str, ...]:
        """What `start` takes as a permission mode."""
        ...

    @property
    def TERMINALS(self) -> bool:
        """Whether a terminal can be opened here (it needs a pseudo-terminal: Unix)."""
        ...

    def stored(self) -> List[Listed]:
        """The agents the table has, newest first, with nothing held of them (no runtime asked)."""
        ...

    def row(self, agent_id: str) -> Optional[Agent]:
        """The table's row of an agent started here; None for one it has not."""
        ...

    def available(self, environ: Optional[Dict[str, str]] = None) -> List[str]:
        """The harnesses a new agent can run on here: listed in the home's settings, its command on the PATH."""
        ...

    def start_harness(self, environ: Optional[Dict[str, str]] = None) -> HarnessName:
        """The harness a new agent starts on where its start names none: [start] harness where it runs here, else
        Claude Code where it runs, else the first that runs."""
        ...

    def start_group(self) -> str:
        """(Step 35) [start] group as written: the group a terminal's agent starts in and what starts at the list's top
        gets -- "default" where none is set; "." one group per terminal session."""
        ...

    def first_group(self) -> Optional[str]:
        """(Step 35) A home with no group at all given its start group, and the home's log with it -> the group made;
        None where the home has a group, or the start group is "."."""
        ...

    def models(self, harness: HarnessName) -> Dict[str, Any]:
        """The models a new agent of `harness` can run on: {models, default}."""
        ...

    def has_calls(self, group: GroupId, session_id: str) -> bool:
        """Whether the agent made a model call (its harness has saved it, so it can be resumed)."""
        ...

    def flush_group(self, group: str) -> None:
        """Publish pending session creations before merging their starting group on the server."""
        ...

    def new_group(self, name: str) -> Dict[str, str]:
        """A new group's context made (its config, its policy and sources: what `ag new` did) -> {name}; the runtime's
        SessionError: a name taken, or not one the context takes."""
        ...

    def agent_env(self, environ: Optional[Dict[str, str]] = None) -> Dict[str, str]:
        """An environment as an agent's process gets it (`environ`, None: this process's), less what ties it to
        another agent."""
        ...

    def tell_name(self, harness: Optional[HarnessName], channel: str, name: str, cwd: Optional[str] = None) -> str:
        """The name given in the harness's own store (its record of the session, where its list of sessions to resume
        reads it) -> what was done, in a few words; the harnesses' RenameError where it was not."""
        ...

    def record(self, group: Optional[GroupId], channel: Optional[str], events: List[Dict[str, Any]],
               wait: bool = False) -> None:
        """`events` put in the agent's channel as the platform's actions are -- only by an agent service that follows
        the log -- in the background (`wait`: before returning)."""
        ...

    def serve_at(self, url: Optional[str]) -> None:
        """Where the platform serves, from now on: what every agent launched after is told."""
        ...

    def build(self, group: GroupId, agent: str) -> Dict[str, Any]:
        """The context asked to build the agent's history; the runtime's BuildError where it would not."""
        ...

    def complete(self, group: GroupId, prompt: str, system: str, purpose: str = "complete",
                 agent: Optional[str] = None, effort: str = "") -> Job:
        """The group's context model asked of `prompt`, as a job."""
        ...

    def job(self, job_id: str, wait: float = 0) -> Optional[Job]:
        """A job as it is now, waiting up to `wait` seconds for its end."""
        ...

    def stop_job(self, job_id: str) -> None:
        """A job stopped."""
        ...

    def save(self, kind: str, made: Dict[str, Any], target: str, directory: str, harness: HarnessName,
             version: str = "") -> Dict[str, Any]:
        """What History made, saved where `harness` reads it (its memory, a plan); the runtime's SaveRefused."""
        ...

    def read_settings(self) -> Dict[str, Any]:
        """The home's settings (config.toml) as read."""
        ...

    def save_settings(self, text: str, version: str) -> Dict[str, Any]:
        """The home's settings saved as the reader edited them, if `version` is still theirs."""
        ...

    def set_defaults(self, version: str, policy: Optional[str] = None, pollers: Optional[List[str]] = None,
                     group: Optional[GroupId] = None, harness: Optional[str] = None) -> Dict[str, Any]:
        """A new group's defaults set (or `group`'s own), and the harness a new agent starts on."""
        ...

    def set_model(self, model: str, api_base: Optional[str] = None, key_env: Optional[str] = None) -> str:
        """The context model set, as `lighthouse config model` sets it."""
        ...


__all__ = ["Execution", "Runtime", "Started"]
