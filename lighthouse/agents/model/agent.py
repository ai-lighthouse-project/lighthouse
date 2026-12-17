"""An agent (DESIGN.md, "Step 20c": the domain): a harness session the agent layer runs, or has seen in the log -- its
id, its group, its harness, its folder on disk, its role (the agent layer's own: a coordinator, or none), how it is
driven, and the variables its environment names it by. An app's own agent is no role: the platform's app host records
whom an app's instance was started for (DESIGN.md, "Step 20c", "Attachments: the platform's"). The store keeps one
per agent it started (lighthouse/agents/execution/runtime/agents.py). Standard library only.

An agent's GROUP is what it shares context with. In the home's one database it is the log's record of it, the latest
`group` event of its channel (lighthouse/agents/organization/members.py) -- the one record of a group's members, which
context is built from; `started_in`, the group it was started in, is what its group is until it has such a record (a
home with a database per group: always).

`session()` is the agent as AgentAPI's `session` and `sessions` give it, and as the application's contributions are
asked with it: its columns under their names, its role, its group as `gatherer` -- the wire's shape until step 20c's
phase 5 types it.
"""

import enum
from dataclasses import dataclass, field
from typing import Any, Dict, Iterable, List, NewType, Optional, Sequence, Tuple

from .plain import new_list


AgentId = str      # the agent's stable Lighthouse channel
GroupId = str      # a group's name: what its agents' `group` records say, `self:<its id>` for an agent alone (group.py)

#: A harness's name: "claude", "codex", "antigravity", "pi", "opencode", or one of the user's own their settings name
#: (lighthouse/agents/execution/harnesses/registry.py). An agent's is never empty: the store gives the default to one nothing recorded.
HarnessName = NewType("HarnessName", str)

#: The harness of an agent whose harness nothing recorded (an agent from before the harness was recorded), and of a
#: start that names none: Claude Code, the first ag ran. Given once for each: by the store, as it makes an Agent of a row
#: or of the log (runtime/agents.py, knowledge/agents/agent_records.py), and by StartSpec, its `harness`'s default.
DEFAULT_HARNESS = HarnessName("claude")


class Role(enum.StrEnum):
    """An agent's role, the agent layer's own (roles.py): a coordinator; None, an agent's that has none."""
    COORDINATOR = "coordinator"


COORDINATOR = Role.COORDINATOR      # the role of a coordinator agent (StartSpec's `role`, AgentSummary's)


class RunPhase(enum.StrEnum):
    """An agent's run phase (the glossary's): what the runtime last did with its process -- Agent.status, the store's
    `status` column, as the runtime sets it. Not what it is doing: that is its status (state.py's StatusCode)."""
    STARTING = "starting"          # its process starting, or its first message on its way
    RUNNING = "running"            # a headless turn running
    IDLE = "idle"                  # a headless turn over
    TERMINAL = "terminal"          # its terminal open
    STOPPED = "stopped"            # no process: never run, or its process ended well
    FAILED = "failed"              # it could not start, or its process ended badly (`last_error` says why)


#: What ties a process to an agent the agent layer runs, in its environment: who the agent is (the id it was started
#: under) and where the platform that delivers its messages listens -- set in every agent's (`lighthouse actors` and `agapps`
#: read them)
ACTOR_VAR, PLATFORM_VAR = "LIGHTHOUSE_AGENT", "LIGHTHOUSE_PLATFORM"
#: ... and the token of its run, which every call made for it carries (DESIGN.md, "Step 32", 32.2b;
#: lighthouse/utils/run_token.py's VAR): set in each run the agent layer launches, never passed on from another's
RUN_TOKEN_VAR = "LIGHTHOUSE_RUN_TOKEN"


class Driver(str, enum.Enum):
    TERMINAL = "terminal"        # the harness in a pty, its own screen
    HEADLESS = "headless"        # the harness's programmatic mode


@dataclass
class Agent:
    id: str                        # its stable Lighthouse channel in the log
    group: GroupId                 # its group now (module doc)
    harness: HarnessName           # never empty (DEFAULT_HARNESS)
    cwd: str
    permission_mode: str
    created_at: str                # ISO, UTC
    turns: int = 0                 # how many turns it has had (0: none; it starts anew, not resumed)
    status: RunPhase = RunPhase.STOPPED    # its run phase: what the runtime last did with it
    last_error: Optional[str] = None
    kept: float = 0.0              # when it was closed and kept to open again (0: not)
    model: Optional[str] = None
    started_as: Optional[str] = None   # the id it was started under, where its harness keeps it under another
    ended: float = 0.0             # when its process last ended (0: it runs, or never ran)
    role: Optional[Role] = None    # COORDINATOR or None
    harness_id: Optional[str] = None   # the harness's own id for it, where that is not `id`
    started_in: GroupId = ""       # the group it was started in (module doc)
    machine: Optional[str] = None  # (32.3c2) the client its runs run on, fixed at its start (its `cwd` a path
                                   # there); None: the home

    switch_id: Optional[str] = None  # the log event that started the current harness session

    @property
    def coordinator(self) -> bool:
        return self.role == COORDINATOR

    @classmethod
    def from_session(cls, s: Dict[str, Any]) -> "Agent":
        """The agent AgentAPI's `session` gave as `s` (`session`'s inverse): its harness the one it names (never empty:
        the store's), its role the agent layer's own (roles.py's `kept`), the fields it lacks their defaults."""
        from .roles import kept
        role = kept(s.get("role"))
        group = str(s.get("gatherer") or "")
        return cls(id=s["session_id"], group=group, harness=HarnessName(s["harness"]), cwd=s.get("cwd") or "",
                   permission_mode=s.get("permission_mode") or "auto", created_at=s.get("created_at") or "",
                   turns=s.get("turns") or 0, status=RunPhase(s.get("status") or RunPhase.STOPPED),
                   last_error=s.get("last_error"), kept=s.get("kept") or 0, model=s.get("model"),
                   started_as=s.get("started_as"), ended=s.get("ended") or 0, role=role,
                   harness_id=s.get("harness_id"), started_in=group, machine=s.get("machine") or None)

    def session(self) -> Dict[str, Any]:
        """The agent as AgentAPI's `session` gives it (module doc): its enums their words."""
        return {"session_id": self.id, "gatherer": self.group, "harness": self.harness, "cwd": self.cwd,
                "permission_mode": self.permission_mode, "created_at": self.created_at, "turns": self.turns,
                "status": self.status.value, "last_error": self.last_error, "kept": self.kept, "model": self.model,
                "started_as": self.started_as, "ended": self.ended,
                "role": self.role.value if self.role is not None else None,
                "harness_id": self.harness_id, **({"machine": self.machine} if self.machine else {})}

    def ids(self) -> List[str]:
        """The ids it goes by: its own, and the one it was started under (where its harness keeps it under another)."""
        return [self.id, self.started_as] if self.started_as else [self.id]


@dataclass
class Answered:
    """An answer the platform gave what an agent asked, as it typed it into its terminal (and kept it in its group,
    `answer_given`): the call it answered (its ask's id), the answer in a few words, what the harness's result for the
    call will hold (`expect`), and when."""
    call: Optional[str]
    summary: Optional[str]
    expect: List[Any] = field(default_factory=new_list)
    at: Optional[float] = None
    closed: Optional[float] = None     # a permission's: when its dialog was seen closed after its keys went in

    def said(self) -> Dict[str, Any]:
        """As the runtime says it ({call, summary, expect, at}, and `closed` once it is)."""
        said: Dict[str, Any] = {"call": self.call, "summary": self.summary, "expect": self.expect, "at": self.at}
        if self.closed is not None:
            said["closed"] = self.closed
        return said


@dataclass
class SentMessage:
    """A message sent from Chat, as the runtime kept it before its harness had it: its send's id, its words, when --
    and, one another agent sent (or a watch's news), who it is from (model/sender.py's Sender; None: the user's)."""
    cid: str
    text: str
    at: float
    sender: Optional[Dict[str, Any]] = None


@dataclass
class UnsentMessage:
    """A message the runtime took and never gave its harness -- its terminal ended first, a key that stops a turn took
    it back, its agent was stopped -- or the agent service stopped while it was being sent, and it may not have reached
    the agent: as Chat says it, so the user can send it again. A SentMessage's fields, and what came of it (`why`, the
    page's words: "not sent: <why>", or that it may not have reached the agent)."""
    cid: Optional[str]
    text: str
    at: float
    why: str
    sender: Optional[Dict[str, Any]] = None


@dataclass
class Running:
    """What the runtime holds of an agent now, beside its row (runtime/registry.py's `list`): its messages waiting for its
    turn's end (`queued`), whether a terminal runs it and that terminal's state -- when anything was last typed there,
    when a key that stops a turn alone was (`stopped_at`), the dialog its screen shows that no hook reported (`shown`,
    its terminal's own description of it), what its message box shows since that key (`box`), whether it runs its
    harness's full screen -- the last answer typed from the page, its process and since when, its latest messages
    from Chat as each came (`sent`), how many of them it has taken and not given its harness yet (`holding`: its first
    message, or one held, before it is typed; one waiting for its agent's turn to end), and those it never gave
    (`unsent`)."""
    queued: List[str] = field(default_factory=new_list)
    terminal: bool = False
    answer: Optional[Answered] = None
    typed: Optional[float] = None
    stopped_at: Optional[float] = None
    shown: Optional[Dict[str, Any]] = None
    box: Optional[str] = None
    fullscreen: bool = False
    pid: Optional[int] = None
    since: Optional[float] = None
    sent: List[SentMessage] = field(default_factory=new_list)
    holding: int = 0
    unsent: List[UnsentMessage] = field(default_factory=new_list)
    waiting_for: Optional[str] = None      # what the messages it holds wait for, once they have a while (its tools)
    native_only: bool = False              # its run was started without the application's tools (its server away)


#: What the runtime holds of an agent it runs nothing for: nothing (one, shared -- never changed).
NOTHING_RUNNING = Running()


@dataclass
class Listed:
    """An agent as the runtime lists it: the store's Agent, and what the runtime holds of it now (`now`; None: the
    store's alone, read with no runtime -- a page made with no server)."""
    agent: Agent
    now: Optional[Running] = None

    @property
    def id(self) -> str:
        return self.agent.id


# ---- an agent's harness, and an agent named by its id (the runtime's table's rules, here since step 22.4a: every
#      part reads them)

def harness_of(recorded: Optional[str]) -> HarnessName:
    """An agent's harness as its record gives it: the one its row or its log records -- the default (the model's
    DEFAULT_HARNESS) where nothing does, an agent from before the harness was recorded having been Claude Code's. The
    one place an agent's harness is defaulted: its Agent made of its row (`_agent`), of its log (agent_records.py's
    `agent_harness`), and the rules a channel's events are read by where its log names none (the view's, the
    reducer's)."""
    return HarnessName(recorded) if recorded else DEFAULT_HARNESS


def aliases(agents: Iterable[Agent]) -> Dict[str, str]:
    """{the id an agent was started under: its id} of the `agents` that have one (`started_as`: a codex session's
    thread, as it was first named)."""
    return {a.started_as: a.id for a in agents if a.started_as}


def named(agents: Sequence[Agent], ref: str, known: Iterable[str] = (),
          start: bool = True) -> Tuple[Optional[Agent], bool]:
    """The agent of `agents` (those the store keeps, as the registry lists them) the id `ref` names -- the one rule for
    every match of an agent by its id (DESIGN.md, "Step 20c"): a whole id, the id one was started under, or its
    harness's own id for it (`harness_id`: a codex thread the platform started under a channel of its own, as
    CODEX_THREAD_ID names it in that thread's shell); else, `ref` a whole id among `known` (agents seen in the log,
    not run here), none of the sessions; only then, `start`, the start of one agent's id (or of the id it was started
    under), where it names that one alone (`lighthouse actors --as <start>`). -> (the agent, or None; whether `ref` was
    found whole -- among `agents` or `known`)."""
    whole = next((a for a in agents if ref and ref in (a.id, a.started_as, a.harness_id)), None)
    if whole is not None:
        return whole, True
    if ref in set(known):
        return None, True
    if not start or not ref:
        return None, False
    some = [a for a in agents if a.id.startswith(ref) or (a.started_as or "").startswith(ref)]
    return (some[0] if len(some) == 1 else None), False
