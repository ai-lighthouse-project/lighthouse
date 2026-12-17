"""An agent's state (DESIGN.md, "Step 20c": the domain): what an agent is doing (its status), what it waits on the
person for (an Ask, of an AskKind, with its Options), its calls failing (Failing), the background tasks it went on
without (BackgroundTask), how much of its context it fills (ContextSize) -- what the reducer works out from the log
(lighthouse/agents/knowledge/state/step.py) and the view hands out. Standard library only."""

import enum
from dataclasses import dataclass, field, fields
from typing import Any, Dict, List, Optional

from .agent import HarnessName
from .plain import Base, new_dict, new_list, plain


class StatusCode(str, enum.Enum):
    """What an agent is doing. Only what the agent layer knows: whether the person has seen a finished turn (Finished)
    or kept the agent for later (Saved) is the application layer's to add."""
    STARTING = "starting"        # its process is starting, or its first message is on its way
    RUNNING = "running"          # in a turn
    BACKGROUND = "background"    # its turn is over, but tasks it started still run
    ASKING = "asking"            # waiting on the person: a question, a plan, a permission, a menu
    IDLE = "idle"                # its turn is over
    STOPPED = "stopped"          # its turn was cut off: Esc, or its process ended in the middle of it
    FAILED = "failed"            # it could not start, or its process is gone
    ERROR = "error"              # its model calls fail
    CLOSED = "closed"            # closed: no process, and none wanted


class AskKind(str, enum.Enum):
    QUESTION = "question"
    PLAN = "plan"
    PERMISSION = "permission"
    MENU = "menu"                # a menu its terminal shows as it starts


@dataclass
class Option(Base):
    id: str
    label: str


@dataclass
class Ask(Base):
    id: str
    kind: AskKind
    text: str
    options: List[Option] = field(default_factory=new_list)


@dataclass
class Failing(Base):
    error: str
    retry_at: Optional[float] = None


@dataclass
class BackgroundTask(Base):
    id: str
    text: str


@dataclass
class ContextSize(Base):
    tokens: int = 0
    limit: Optional[int] = None


@dataclass
class Memory(Base):
    """What the reducer remembers of an agent between events, to work its state out
    (lighthouse/agents/knowledge/state/step.py): each field set by the events it reads, in their order. Kept with the state
    in the follower's snapshot (agent.db's `agent_states`, as JSON, by these names): a snapshot that lacks one was kept
    by a reducer that remembered less."""

    def copy(self) -> "Memory":
        """A shallow copy, to step on: what the reducer's `memory_of` gives (as a dict's {**memory} was)."""
        new = object.__new__(Memory)
        new.__dict__.update(self.__dict__)
        return new
    now: float = 0.0               # the latest time told
    row: int = 0                   # the row of the newest event read
    harness: Optional[HarnessName] = None   # as its newest model call (or `harness` record) says
    created: Any = None            # its first event of the conversation or of what it is told
    events: int = 0                # how many of those
    last_event: Any = None         # when the newest came
    event_row: int = 0             # its row: what a call responds to
    conversation: Any = None       # the type of the conversation's newest event (what it is told aside)
    #: what the model answered since: {answer: {row, type (its last part's), ended, stop}}
    answers: Dict[str, Any] = field(default_factory=new_dict)
    turned: int = 0                # the row of the newest call of a turn since then
    reads: int = 0                 # how many calls of its turns
    last_read: Any = None          # when the newest came
    answered: Any = None           # when an answer last came (a reply's part or end)
    failed: Any = None             # when a call last failed
    said_at: Any = None            # when the user's newest message was stored
    said_row: int = 0              # its row
    #: its newest calls, the newest last: [{id (its read: None until an answer or a failure names it), at, event (the
    #: newest event it could answer), failed, status, error, failed_at, failed_row, answered (some of its answer came),
    #: ended (all of it), done (a later call carried its answer back: no word of it is to come)}]
    calls: List[Any] = field(default_factory=new_list)
    followed: bool = False         # its harness's record followed by the hook
    opened: float = 0.0            # when a message last opened a turn, as the record says
    #: what it asked that is not settled: {call: {first, row, at, kind, async, call, text, options}}
    asks: Dict[str, Any] = field(default_factory=new_dict)
    settled: List[Any] = field(default_factory=new_list) # the asks settled, newest last
    stop: Any = None               # how its record says its newest turn stopped: {how, at, error, status}
    dismissed_errors: Dict[str, float] = field(default_factory=new_dict)  # source -> dismissed error's time
    dismissed_question: Optional[float] = None  # the time of the question whose turn the reader cancelled
    #: its background tasks not ended: {task: {kind, label, started, output, event, event_at, written}}
    tasks: Dict[str, Any] = field(default_factory=new_dict)
    #: each task's output, as its first start said (a resumed agent's start may not)
    outputs: Dict[str, Any] = field(default_factory=new_dict)
    #: the tasks whose end was read, newest last: {task: when it ended} -- a start of the same run stored after its end
    #: starts nothing (step.py's `_task`)
    ended: Dict[str, Any] = field(default_factory=new_dict)
    #: the messages its harness holds for its turn's end: {key: {words, at (queued)}}
    queue: Dict[str, Any] = field(default_factory=new_dict)
    #: the user's newest messages stored, each [its words (as `said` compares them), at]
    said_lately: List[Any] = field(default_factory=new_list)
    answer_end: Any = None         # the newest answer's end: {row, stop}
    call_row: int = 0              # the row of its newest call of a turn
    said_row_any: int = 0          # the row of its newest message of the user's (a report too) or tool's output
    session: Any = None            # the runtime's session: {status, kept, ended, since, at, made, adopted, error}
    discarded: bool = False
    chat_at: Any = None            # when a message was last sent from Chat (not a "/" command)
    answer_at: Any = None          # when the platform last answered what it asked
    typed: Any = None              # when keys were last typed into its terminal from the page
    recap: Any = None
    #: {n, began, ended, message, first, last, calls, users (the messages of the user's own in it, newest last: [its
    #: row, its words' digest] -- one another agent, a watch or an app sent is none), active (its newest call or answer),
    #: at (its newest event)}
    turn: Any = None
    #: the tool calls an executor said its command of ended (`executor.ran`), newest last: a task one started is over,
    #: and one whose start is stored after its end does not start
    ran: List[Any] = field(default_factory=new_list)
    #: the messages delivered to it lately -- from another agent, a coordinator agent, a watch's news, an app (the
    #: runtime's `delivered` records) -- newest last, each [its words (as `said` compares them), its send's id]: what
    #: tells a message stored as no message of the user's own
    delivered: List[Any] = field(default_factory=new_list)
    user_last: Any = None          # the latest activity of the newest turn with a message of the user's own in it, as
    #                                a turn after it began (`user_turn_last`)
    #: (step 30) its own list of what it plans to do, as its task tools left it (`todos` facts): [{id, text, active_form,
    #: status}], in order; and when it last changed
    todos: List[Any] = field(default_factory=new_list)
    todos_at: Any = None


@dataclass
class AgentState(Base):
    """The reducer's state of one agent (DESIGN.md, "Step 20c": the domain's): what it says (SAYS) -- its status, what it
    asks, its calls failing, how its turn stopped, the messages its harness holds, its background tasks, its context's
    size, its recap -- at the version `v`, what it remembers to work the next one out (`memory`), and the next time the
    clock alone changes it (`due`; None: never)."""
    agent: str
    v: int
    status: StatusCode
    asking: Optional[Ask] = None
    failing: Optional[Failing] = None
    stopped: Optional[str] = None
    queued: List[str] = field(default_factory=new_list)          # messages waiting for its turn to end
    background: List[BackgroundTask] = field(default_factory=new_list)
    context: ContextSize = field(default_factory=ContextSize)
    recap: Optional[str] = None
    #: (step 30) its own list of what it plans to do ({id, text, active_form, status} each), and when it last changed
    todos: List[Dict[str, Any]] = field(default_factory=new_list)
    todos_at: Optional[float] = None
    memory: Memory = field(default_factory=Memory)
    due: Optional[float] = None


#: The memory's fields: what a snapshot of a state must hold to be this reducer's (`of_this_reducer`).
MEMORY_FIELDS = tuple(f.name for f in fields(Memory))

#: What a state says, beside what the reducer remembers and when it is due: what a change of it is told by (the
#: follower's versions), and what the view makes AgentAPI's answer of.
SAYS = ("agent", "v", "status", "asking", "failing", "stopped", "queued", "background", "context", "recap", "todos",
        "todos_at")


def says(state: AgentState) -> Dict[str, Any]:
    """What the state says (SAYS), as JSON takes it."""
    return {name: plain(getattr(state, name)) for name in SAYS}


@dataclass
class StateChanged(Base):
    """An agent's state changed (the state follower's `changes`): at version `v`, its state now -- None for one
    forgotten (discarded)."""
    v: int
    agent: str
    state: Optional[AgentState] = None
