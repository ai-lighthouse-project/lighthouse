"""agent_api 11.14's clients and types: GENERATED from lighthouse/agents/protocols/agent_api.json by `python -m
lighthouse.utils.rpc.generate` -- not edited by hand (`--check`, and its test, fail when it is stale).

    Handlers         what a server of it implements (a Protocol): each op a method, its arguments by name
    <Service>Callbacks   what its client answers as each service it registers (a Protocol): each
                     call back a method (`<service>.<op>` on the wire)
    Client           its ops over client.py's Client (`connect(path, **options)`): its values made JSON
                     and back by lighthouse.agents.model.plain (`plain`, `typed`)
    ERRORS           its own errors' classes, by kind (rpc's own are rpc's)
"""

import enum
from dataclasses import dataclass, field
from typing import Any, ClassVar, Dict, Iterator, List, Optional, Protocol, Sequence, Tuple, Type, Union

try:
    from typing_extensions import NotRequired, TypedDict
except ImportError:                                  # (the standard library's, where it is not there)
    from typing import NotRequired, TypedDict

from lighthouse.utils import rpc
from lighthouse.agents.model.plain import Base, new_dict, new_list, plain, typed

INTERFACE = "agent_api"
VERSION = "11.14"

#: A JSON number as it came, whole or not (json.dumps writes each as it is: 0 is not 0.0)
Number = Union[int, float]


#: an agent's stable Lighthouse channel id
AgentId = str


#: a harness's name: "claude", "codex", "antigravity", "pi", "opencode", or one of the user's own their settings name
#: (the agent layer's model's HarnessName)
HarnessName = str


#: a point in the `changes` feed; every command answers the one its effect appears at
Version = int


class StatusCode(str, enum.Enum):
    """What an agent is doing. Only what the agent layer knows: whether the person has seen a finished turn (Finished)
    or kept the agent for later (Saved) is the application layer's to add."""
    STARTING = "starting"
    """its process is starting, or its first message is on its way"""
    RUNNING = "running"
    """in a turn"""
    BACKGROUND = "background"
    """its turn is over, but tasks it started still run"""
    ASKING = "asking"
    """waiting on the person: a question, a plan, a permission, a menu"""
    IDLE = "idle"
    """its turn is over"""
    STOPPED = "stopped"
    """its turn was cut off: Esc, or its process ended in the middle of it"""
    FAILED = "failed"
    """it could not start, or its process is gone"""
    ERROR = "error"
    """its model calls fail"""
    CLOSED = "closed"
    """closed: no process, and none wanted"""


class Driver(str, enum.Enum):
    """What holds an agent's process."""
    TERMINAL = "terminal"
    """the harness in a pty, its own screen"""
    HEADLESS = "headless"
    """the harness's programmatic mode"""


#: a JSON value of any kind, as it was stored or given: an event's payload, a tool call's input, a body cut from an
#: event
Json = Any


#: what the group's policy says came of what it was asked (a build of an agent's history): a JSON object of the policy's
#: own, as it gives it
PolicyAnswer = Dict[str, Any]


@dataclass
class ContextSize(Base):
    """How much of its model's context an agent's conversation takes: its tokens, of the model's limit."""
    tokens: int = 0
    limit: Optional[int] = None


@dataclass
class AgentSummary(Base):
    """An agent as a list shows it."""
    agent: AgentId
    group: str
    name: Optional[str]
    harness: Optional[str]
    model: Optional[str]
    cwd: Optional[str]
    role: Optional[str]
    created: Optional[float]
    status: StatusCode
    last_activity: Optional[float] = None
    recap: Optional[str] = None


class Shown(TypedDict):
    """A dialog an agent's terminal shows that no hook reported (its driver's, as seen): its title, question, lines,
    options, the one its cursor is on, whether it is a menu shown as it starts, since when, and the options its harness
    ends after to update itself."""
    title: NotRequired[Optional[str]]
    question: NotRequired[Optional[str]]
    lines: NotRequired[List[str]]
    options: NotRequired[List[str]]
    cursor: NotRequired[Optional[int]]
    menu: NotRequired[bool]
    since: NotRequired[Optional[Number]]
    restarts: NotRequired[List[int]]
    panel: NotRequired[bool]
    details: NotRequired[List[str]]
    field: NotRequired[Optional[str]]
    secret: NotRequired[bool]


@dataclass
class AgentTerminal(Base):
    """What the terminal the platform runs for an agent shows (`AgentNow`'s): whether it has one open, the dialog its
    screen shows that no hook reported (its driver's, as seen: title, question, lines, options, cursor, menu, since),
    what its message box shows since a key that stops a turn was typed (harness_kit's Box: "empty", "holds"; None: not
    known, or no such key the last typed), when that key, and any key, were last typed there, and when an answer from
    the page was last typed into it (a question's, a permission's, a plan's, a dialog's or a panel's: the home's
    `answer`)."""
    open: bool = False
    shown: Optional[Shown] = None
    box: Optional[str] = None
    stopped_at: Optional[float] = None
    typed: Optional[float] = None
    answered: Optional[float] = None
    """(11.12) when an answer from the page was last typed into it (the home's `answer`)"""


class TodoItem(TypedDict):
    """(step 30) One item of an agent's own list of what it plans to do, as its task tools left it (Claude Code's
    TaskCreate, TaskUpdate, TodoWrite; Codex's update_plan): its `id`, what it is (`text`), what the agent says as it
    does it (`active_form`), its `status` ("pending", "in_progress", "completed")."""
    id: str
    text: str
    active_form: Optional[str]
    status: str


class StoppedNow(TypedDict):
    """How a turn stopped short (knowledge's status.py `with_state`): interrupted (Esc), on an error it gave up on --
    when, its words, its HTTP status -- or cut off at a time alone."""
    kind: str
    """interrupted, error"""
    at: Optional[Number]
    text: NotRequired[Optional[str]]
    status: NotRequired[Any]
    """the error's HTTP status, or its harness's word for it"""


class TurnStop(TypedDict):
    """How its harness's record says the turn stopped, where that ended it (the reducer's `stop`): how, when, its error
    and HTTP status."""
    how: str
    at: Optional[Number]
    error: Optional[str]
    status: Any


class FailingNow(TypedDict):
    """Its model calls failing, retried (the reducer's `trouble`): since when, how often, the latest's error, whether it
    is retried."""
    at: Number
    first: Number
    attempts: int
    status: Any
    error: Optional[str]
    retrying: bool


class AskOption(TypedDict):
    """An option of a question, as its harness recorded it."""
    label: Optional[str]
    description: Optional[str]


class AskQuestion(TypedDict):
    """A question of an ask: its title, words, whether several options may be picked, the options."""
    id: Any
    header: Optional[str]
    question: Optional[str]
    multiSelect: bool
    options: List[AskOption]


AskView = TypedDict("AskView", {"id": Optional[str], "kind": str, "harness": Optional[str], "async": bool,
                                "at": Optional[Number], "call": Optional[str],
                                "questions": NotRequired[List[AskQuestion]], "plan": NotRequired[Optional[str]],
                                "tool": NotRequired[str], "said": NotRequired[str],
                                "input": NotRequired[Dict[str, Any]], "view": NotRequired[Dict[str, Any]],
                                "agent": NotRequired[Any], "title": NotRequired[str], "lines": NotRequired[List[str]],
                                "options": NotRequired[List[str]], "cursor": NotRequired[Optional[int]],
                                "menu": NotRequired[bool], "restarts": NotRequired[List[int]],
                                "panel": NotRequired[bool], "details": NotRequired[List[str]],
                                "field": NotRequired[Optional[str]], "secret": NotRequired[bool]})
AskView.__doc__ = (
    "What an agent waits on the user for, for the page (knowledge's status.py `ask_view`, `shown_ask`): a question or "
    "questions, a plan to approve, a permission before a tool runs (the call as its harness shows it), or a dialog only"
    " its terminal's screen shows (a menu as it starts, or a permission no hook reported), with its options as the "
    "screen lists them. Its fields: `id`: what an answer names it by: a permission's own key, else the call's; `kind`: "
    "question, plan, permission, dialog; `harness`: whose dialog answers it; `async`: asked as it goes on working: its "
    "turn does not wait on the answer; `at`: when it asked; `questions`: a question's; `plan`: a plan's; `tool`: a "
    "permission's call: its tool, what it is for, its input and how its harness shows the call; `agent`: the subagent "
    "asking; None: the session; `title`: a dialog's: its title, lines and options, the one its cursor is on; a menu "
    "shown as it starts; the options its harness ends after to update itself; `panel`: a panel made on the fly for a "
    "screen no rule of its harness knows (the runtime's panels.py): its `options` as the model read them, `details` a "
    "line about each, `field` the label of words it asks for (`secret`: not shown as typed); neither options nor field:"
    " asked, but too much for a panel."
)


class TaskRunning(TypedDict):
    """A task its harness runs in the background (the reducer's), with its last sign of life."""
    id: str
    kind: Optional[str]
    label: Optional[str]
    started: Optional[Number]
    output: Optional[str]
    event: Optional[int]
    event_at: Optional[Number]
    written: Optional[Number]
    active: Optional[Number]
    waited_on: Optional[bool]
    """whether the agent waits on it to go on with its work (True), or left it running once its work is done (False: a
    server); None: its call did not say"""


class TakenBackNow(TypedDict):
    """The message its harness put back in its box, stopped (Esc) before any of its answer came: its words, when, and
    when ag read the call before."""
    text: str
    at: Number
    since: Optional[Number]


Sender = TypedDict("Sender", {"from": str, "id": Optional[str], "name": Optional[str],
                              "over": NotRequired[Optional[str]], "how": NotRequired[str], "watch": NotRequired[int],
                              "kind": NotRequired[Optional[str]], "fields": NotRequired[Dict[str, Json]],
                              "by_user": NotRequired[bool], "shared": NotRequired[str], "kept": NotRequired[str],
                              "line": NotRequired[str], "text": str})
Sender.__doc__ = (
    "Who a message an agent was given is from, where another agent sent it, a watch's news told it, an app sent its own"
    " message or a prompt the agent scheduled for itself fired (lighthouse/agents/model/sender.py): `from` \"actor\", "
    "\"coordinator\", \"update\" (a watch's news), \"app\" or \"schedule\" (a prompt it scheduled, which its harness sends as "
    "the user's: Claude Code's ScheduleWakeup, CronCreate, a /loop's); the sender's `id` (a coordinator agent's None "
    "where it named none; news: the actor watched; an app's: its name; a schedule's: its task's), an actor's `name`, a "
    "coordinator agent's `over` (its scope's label), news' `how` and `watch`, an app's `kind` (which of the messages "
    "its manifest declares it is), `fields` (that message's data) and `by_user` (whether its words are the user's own, "
    "which the app carries: else the app's own), the message's own words (`text`). As the runtime recorded it as it "
    "delivered the message -- a scheduled prompt, as the harness's own record says it fired; one delivered before step "
    "22.4b, as its envelope says. Its fields: `shared`: (11.3) an app's, as its manifest declares the kind (apps "
    "protocol 1.16): what the group's other agents are shown of it -- \"line\" (a request the user made in the app: its "
    "`line`, and the user's own `words` it carries whole), \"none\" (the app's own work: nothing); none: as before; "
    "`kept`: (11.3) an app's, as its manifest declares the kind: \"line\" -- once the turn it started is over, its "
    "agent's own history keeps its `line` (and the user's own `words` whole) and the agent's answer, not the rest of "
    "its words; none: whole; `line`: (11.3) the line `shared` and `kept` show: the app's label and its kind's line, "
    "filled from its fields."
)


class SentShown(TypedDict):
    """A message sent from Chat, as the runtime keeps it until its harness has it: its send's id, words, when -- and,
    one another agent sent or a watch's news, who it is from."""
    cid: Optional[str]
    text: str
    at: Number
    sender: NotRequired[Sender]
    """who it is from: another agent's message, or a watch's news (none: the user's)"""


class UnsentShown(TypedDict):
    """A message the runtime took and never gave its harness (DESIGN.md, "Step 41"): its terminal ended first, a key
    that stops a turn took it back, its agent was stopped -- or the agent service stopped while it was being sent, and
    it may not have reached the agent -- as Chat says it, so the person can send it again: its send's id, words, when,
    what came of it -- and, one another agent sent or a watch's news, who it is from."""
    cid: Optional[str]
    text: str
    at: Number
    why: str
    """what came of it, a statement in the page's words: "not sent: <why>", or that the agent service stopped while it
    was being sent and it may not have reached the agent"""
    sender: NotRequired[Sender]
    """who it is from: another agent's message, or a watch's news (none: the user's)"""


@dataclass
class AgentNow(Base):
    """What is an agent's now and not an event: its status in the page's words and its state's own code, how its turn
    stopped or was cut off, what it waits on the person for, its tasks that run, what Esc took back -- the reducer's, at
    the version it was at (`v`), with its context's size and its recap -- and the runtime's: its queue for the agent's
    terminal, the sends from Chat as each came, when its process ended, and what its terminal shows. `agent_now` answers
    it as the home lists the agent (knowledge's home.py `now_of`): its state read with the runtime's row and what is
    seen of its process and terminal (step.py's `as_read`), the one the Sidebar shows; `state` and the `changes` feed,
    of its state alone (knowledge's status.py `now_of_state`): of the log, at the state's version, the runtime's fields
    empty. (step 30) `todos`: its own list of what it plans to do, and `todos_at`, when it last changed."""
    agent: AgentId
    group: str
    status: str
    """the page's word: running, background, asking, idle, error, closed (model/status.py's WORDS)"""
    code: StatusCode
    """the state's own"""
    turn_over: bool = True
    running: bool = False
    """at work, or a build running for it"""
    stopped: Optional[StoppedNow] = None
    """how its turn stopped short: {kind (interrupted, error), at, text, status}"""
    cut_off: Optional[str] = None
    """how its turn was cut off: "esc", "closed" (the state's `stopped`)"""
    cut: Optional[float] = None
    """when its newest call was hung up on (Esc), as its turn ran"""
    stop: Optional[TurnStop] = None
    """how its harness's record says the turn stopped, where that ended it: {how, at, error, status}"""
    failing: Optional[FailingNow] = None
    asking: Optional[AskView] = None
    background: List[TaskRunning] = field(default_factory=new_list)
    taken_back: Optional[TakenBackNow] = None
    """the message Esc took back into its harness's box: {text, at, since}"""
    queued: List[str] = field(default_factory=new_list)
    """the runtime's queue for its terminal"""
    sent: List[SentShown] = field(default_factory=new_list)
    """the messages sent from Chat, as the runtime had each: {cid, text, at}"""
    unsent: List[UnsentShown] = field(default_factory=new_list)
    """(10.36) the messages the runtime took and never gave its harness, the newest ten, until the user's next message:
    {cid, text, at, why}"""
    waiting_for: Optional[str] = None
    """(11.14) what the messages the runtime holds for its terminal wait for, once they have waited a while: the tools
    its run was started with, by name (None: nothing held, or not for long)"""
    native_only: bool = False
    """(11.14) its run was started while this machine's server was not reached, and given none of the application's
    tools: its harness's own alone, until it is started again"""
    ended: float = 0.0
    """when the runtime's process for it last ended (0: never)"""
    terminal: AgentTerminal = field(default_factory=AgentTerminal)
    harness: Optional[str] = None
    """the harness it runs on, as its calls named it (None: none named)"""
    esc_takes_back: bool = False
    """its harness puts a message Esc stopped before any of its answer back in its box (harness_kit's esc_takes_back)"""
    queue_ends_with_process: bool = False
    """the messages its harness holds for its turn's end go with its process (harness_kit's queue_ends_with_process)"""
    v: Version = 0
    """the version its state was at, in the `changes` feed (0: its state not read)"""
    as_of: int = 0
    """the row of the agent's newest event its state has stepped (step.py's Memory.row; 0: its state not read): a reader
    of its events holds a status beside the events up to this row, never ahead of or behind them"""
    context: ContextSize = field(default_factory=ContextSize)
    """how much of its model's context its conversation takes"""
    recap: Optional[str] = None
    """what its harness last said it did while the user was away, cut to a line (its state's)"""
    todos: List[TodoItem] = field(default_factory=new_list)
    """(step 30) its own list of what it plans to do, as its task tools left it"""
    todos_at: Optional[float] = None
    """(step 30) when its list last changed (None: never)"""


@dataclass
class Harness(Base):
    """A harness an agent can run on here (`harnesses`): one the home can start -- ag's config.toml has an entry for it
    whose command is on the PATH."""
    name: str
    """what StartSpec's `harness` names it"""
    label: str
    """what the user calls it"""
    default: bool = False
    """the one an agent starts on when its StartSpec names none (""): the home's [start] harness where it runs here,
    else Claude Code where it runs, else the first that runs (10.3)"""
    terminal: bool = True
    """it runs in a terminal here, its own screen"""
    headless: bool = False
    """it has a headless mode (Driver.HEADLESS)"""


@dataclass
class ToolServer(Base):
    """A tool server the application gives the agents it starts: an MCP server, or, for a harness that takes none, what
    its agent is told instead."""
    name: str
    url: str
    """an MCP server; the agent layer adds the agent's token to its calls"""
    instead: str = ""
    """what an agent whose harness takes no MCP server is told instead: how to reach the same tools another way (its
    shell's commands)"""


@dataclass
class Executor(Base):
    """Where an agent's machine tools go (DESIGN.md, "Step 23"): its executor app's tools -- commands, files, search,
    ports -- reached through one of its tool servers, as any app's tools are. Its harness runs none of its own: the
    agent layer starts it without them and translates its calls to these."""
    server: str
    """the tool server (Contributions' `tools`, by name) its calls go through"""
    prefix: str
    """what the executor's tools' names begin with there ("executor_": executor_run, executor_read, ...)"""
    same_machine: bool = False
    """(11.10) the executor is on the machine the agent's run is on, so its harness's own tools would act on the same
    files and processes (`[agents] machine_tools = "native"` keeps them then)"""


@dataclass
class Hook(Base):
    """What an agent's harness runs at a point of its own (`when`): a url asked, or a command run, with what the harness
    says of it -- an edit's guard (contributions.py's EDIT), which may refuse the edit."""
    when: str
    """e.g. "pre_tool_use"; "edit" (contributions.py's EDIT)"""
    url: str = ""
    """called with what the harness says of it (an edit's: contributions.py)"""
    command: str = ""
    """or run, what the harness says of it on its stdin (an edit's guard, which may refuse the edit)"""


@dataclass
class PollerSpec(Base):
    """A poller the application gives ag for a group: its name, the class ag loads, its arguments."""
    name: str
    module: str
    """"package.module:Class", loaded as ag loads its plugins"""
    args: Dict[str, Json] = field(default_factory=new_dict)


@dataclass
class Contributions(Base):
    """What the application layer gives the agents it starts: its tools, its hooks, what their instructions say of it,
    its pollers for ag, and where their machine tools go."""
    tools: List[ToolServer] = field(default_factory=new_list)
    hooks: List[Hook] = field(default_factory=new_list)
    instructions: str = ""
    pollers: List[PollerSpec] = field(default_factory=new_list)
    executor: Optional[Executor] = None
    """none: the harness runs its own machine tools"""
    skills: Dict[str, str] = field(default_factory=new_dict)
    """skill folder names and their SKILL.md text, for harnesses that can load them for this run"""
    skill_instructions: Optional[str] = None
    """launch instructions with guidance already supplied as skills omitted"""


@dataclass
class StartSpec(Base):
    """How to start an agent: its group, folder and harness, its model and name, how it runs, its first message, its
    role (a coordinator, whose scope is then set: `set_scope`), and what it is given."""
    group: str
    cwd: str
    harness: HarnessName = "claude"
    """"": the home's default (Harness's `default`: [start] harness, 10.3); none given, Claude Code"""
    model: Optional[str] = None
    name: Optional[str] = None
    permission_mode: str = "auto"
    driver: Driver = Driver.TERMINAL
    message: Optional[str] = None
    role: Optional[str] = None
    """COORDINATOR (its scope then the application's to set: `set_scope`), or none -- an app's own agent is the
    platform's to record, no role here"""
    alone: bool = False
    """in a group of its own from its start, run under `group`"""
    machine: Optional[str] = None
    """(10.21, step 32.3c2) the client its runs run on -- a machine machines.list names, with a window and its
    endpoints, on the server's commit -- its `cwd` a path there; none (or "local"): the home, as before. Claude Code and
    Codex alone; refused, in plain words, where it can't run there"""
    contributions: Optional[Contributions] = None
    reserved_id: Optional[str] = None
    """(11.6) a coordinator reservation's UUID, shared between platforms. A retry creates or returns the same
    coordinator session."""


@dataclass
class Started(Base):
    """What `start` answers: the new agent, the version it appears at, and whether its harness can give its machine
    tools to an executor."""
    agent: AgentId
    v: Version
    machine: bool = False
    """(10.3) its harness has a machine part (DESIGN.md, step 23: Claude Code, Codex): its commands and edits can run in
    an executor, which the platform opens for it as it starts (step 25)"""


@dataclass
class Sent(Base):
    """What `send` answers: the version the message appears at, and whether it waits for the agent's turn to end."""
    v: Version
    queued: bool
    """waiting for the agent's turn to end"""


@dataclass
class Renamed(Base):
    """What `rename` answers: the name as kept, and what came of it in the harness's own store and terminal."""
    v: Version
    name: str
    """the name as it is kept: one line, its spaces single"""
    store: Optional[str] = None
    """what was done in the harness's own store, in a few words"""
    error: Optional[str] = None
    """why it was not given there"""
    terminal: bool = False
    """held for its terminal, typed there once its turn is over"""


@dataclass
class RunOf(Base):
    """What `run_of` answers: as whom the platform carries a call made for an agent."""
    agent: AgentId
    """the agent the call is made as: the actor it named"""
    proven: bool
    """whether its run's token showed it that agent's run (false: no token, taken as said -- a run on the old rule:
    since 10.19, one live when the agent service first started on 10.19's code, until it is started again with a token
    or ends; `old_rule` lists them)"""


@dataclass
class OldRuleRun(Base):
    """(10.19, step 32.3a) A run still on the old rule, or listed because it could not be started again with a token
    (execution/runtime/old_rule.py): what `old_rule` answers, for the user to act on."""
    agent: AgentId
    """the agent: its session's id (a run outside the agent service: its harness's own id)"""
    group: str
    """its group, as the home listed it then"""
    state: str
    """waiting: its run is started again with a token once its turn is over (answered as said meanwhile); kept: a run
    the agent service did not start, which keeps the old rule until it ends; failed: put away to be given a token, but
    its terminal did not start again, or ended as it started (no run of it is live: its next message or terminal starts
    one, with a token, or says why it can't); starting: its terminal started again with a token, not ready yet; asking:
    started again with a token, at a menu or a dialog its harness shows as it starts (waiting on the user in its
    terminal: `why` says what it shows), or not ready long after it started; stored (32.3c0): launched between 32.2b and
    32.3b1, its harness sending no token to the relay's executor routes (its registration holds it), started again once
    its turn is over, as a waiting one is (not answered as said: it has a token)"""
    since: str
    """when it was listed, or its state last changed (UTC, ISO)"""
    why: str = ""
    """why, in plain words (kept, failed): what the user can do"""


@dataclass
class ModelSet(Base):
    """What `set_model` answers: the version, and what ag says the model now runs on."""
    v: Version
    said: str = ""
    """what ag says the model now runs on, in its words"""


@dataclass
class Change(Base):
    """One change in the `changes` feed: a record of a kind (an agent, a group, a job) set or deleted, at a version."""
    v: Version
    kind: str
    """"agent", "group", "job\""""
    id: str
    set: Dict[str, Any] = field(default_factory=new_dict)
    """what it is now: an agent's, its AgentNow"""
    deleted: bool = False


class ToolCall(TypedDict):
    """A call a script makes (codex's code mode), as its harness's rules read it."""
    name: Optional[str]
    input: Json
    action: Any
    view: Dict[str, Any]


class PartSaid(TypedDict):
    """What its harness's rules read of a note: its kind, and the detail of it."""
    kind: str
    detail: Dict[str, Any]


class Spawned(TypedDict):
    """The agent a result says a call spawned: its id, name, and whether it runs on after."""
    id: str
    name: str
    later: bool
    actor: NotRequired[bool]
    """an actor of the platform's, its id an agent's (a subagent `actors_new` started: knowledge/history/subagents.py),
    not an agent inside its harness"""


class Waited(TypedDict):
    """An actor an `actors_wait` result says is done, with its whole final reply: its id, and the reply."""
    id: AgentId
    text: str


class Artifact(TypedDict):
    """What an agent made for the user to look at, as a part says it (knowledge/history/artifacts.py: each source a
    finder): its kind, its key, its title, what was done to it, its version, and what showing it needs."""
    kind: str
    """what it is, which picks how a reader shows it: "page" (a page published with claude.ai's artifacts), "doc" (a
    Claude Doc), "html" (a ```html page drawn live in the agent's reply); a reader shows a kind it has no way for by its
    title"""
    key: str
    """its identity: one found again with the same key is the same artifact -- a later version of it, or it deleted"""
    title: str
    """its name to show it by ("" where its source names none)"""
    action: str
    """"made", "changed" or "deleted\""""
    version: Optional[str]
    """its version, where its source names one"""
    show: Dict[str, Any]
    """what showing it needs: a page's or a doc's {url} (null: deleted, its link not named); an html block's {index},
    its place among its text's live blocks"""


class Part(TypedDict):
    """A part of an event, as its harness's rules read it, whatever harness wrote it (knowledge's parts.py `parts`), by
    `kind`: "text" (`role`: user, assistant, system; an agent's, the type it gave it, `message_type`: persistent_message
    or progress_update, its marker taken off `text`), "thinking" ("" when encrypted), "call" (`id`, `name`, `input`;
    what it does and how it is shown, as its harness's rules read it: `action`, `view`; a script's `calls`), "result"
    (its call's `id`, `error`, `text`; its harness's lines about the run taken off, `shown`, and what they said: `exit`,
    `took`), "note" (`name`, `text`; what its harness's rules read of it: `said`) -- and what the agent layer's reading
    of it says beside, where asked (`events`): a call's `label`, a shell command's `writes`, a result's `spawned` and,
    an `actors_wait` result's, the actors done with their replies (`waited`), what an agent made for the user to look at
    that a result or its reply's text says (`artifacts`), a skill's call that loaded it, a message another agent sent or
    a watch's news who it is from (`sender`, on its first part of the user's words)."""
    kind: str
    role: NotRequired[str]
    text: NotRequired[str]
    id: NotRequired[Optional[str]]
    name: NotRequired[Optional[str]]
    input: NotRequired[Json]
    action: NotRequired[Any]
    view: NotRequired[Dict[str, Any]]
    calls: NotRequired[List[ToolCall]]
    error: NotRequired[bool]
    shown: NotRequired[Any]
    exit: NotRequired[Any]
    took: NotRequired[Any]
    said: NotRequired[PartSaid]
    label: NotRequired[str]
    writes: NotRequired[List[str]]
    """a shell command's: the files it says it changes (lighthouse/utils/files' `says_writes`), read from no directory
    -- each as the command names it, a relative one from where it runs; none where it says none"""
    spawned: NotRequired[Spawned]
    waited: NotRequired[List[Waited]]
    """an `actors_wait` result's: each actor it says is done with a final reply, the reply whole (never cut to a
    preview)"""
    artifacts: NotRequired[List[Artifact]]
    """what an agent made for the user to look at that a result (by its call) or an agent's reply text says
    (knowledge/history/artifacts.py's `found`): none where none"""
    loaded_by: NotRequired[str]
    sender: NotRequired[Sender]
    message_type: NotRequired[Optional[str]]


@dataclass
class Cut(Base):
    """Where `events` cut a body of an event to its preview: its path in the event (keys and indexes: ["parts", 3,
    "text"]), its whole size (a string's characters, a list's items) and how much of it was kept. `event_body` answers
    it whole."""
    path: List[Json]
    size: int
    kept: int


@dataclass
class Event(Base):
    """One event of ag's log: its row, type, time, the agent whose channel it is in, its text and payload, and the
    properties ag keeps beside it -- and, as `events` answers it, a conversation's event as its harness's rules read it
    (`parts`) and where its bodies were cut (`cut`)."""
    row: int
    type: str
    at: Optional[float]
    agent: Optional[AgentId]
    text: Optional[str]
    payload: Json = None
    properties: Dict[str, Json] = field(default_factory=new_dict)
    """kept beside it by ag: its channel, an app's own, ..."""
    parts: List[Part] = field(default_factory=new_list)
    """a conversation's event as its harness's rules read it (knowledge's parts.py `parts`): each {kind: text, thinking,
    call, result or note, ...}; none for a record, or where not read (`app_events`)"""
    cut: List[Cut] = field(default_factory=new_list)
    """where `events` cut its bodies to a preview: fetched whole by `event_body`"""


@dataclass
class Withdrawn(Base):
    """An event of the agent's ag withdrew: stored for a model call hung up on (Esc) and not sent again -- in no context
    since. `read`: the call's read (None: not known); `at`: when."""
    row: int
    read: Optional[int] = None
    at: Optional[float] = None


@dataclass
class Read(Base):
    """One model call of the agent's, as ag's read log has it: its id, when ag read its context, and the row of the
    event it answered (the newest it carried)."""
    id: int
    at: Optional[float]
    row: Optional[int] = None


@dataclass
class Span(Base):
    """A text of an event a page sent once (`events`' `spans`): sent empty at its `path` in the event of row `row` (keys
    and indexes, as a Cut's), its value the event's longest string's -- at `within` -- from `start` to `end`, in UTF-16
    code units (a JavaScript string's: @lighthouse/turns' spans.ts puts it back)."""
    row: int
    path: List[Json]
    within: List[Json]
    start: int
    end: int


@dataclass
class Opening(Base):
    """A turn's start, as Chat's view starts its turns (`events`' `openings`;
    lighthouse/agents/knowledge/history/drawn.py): the row of the message that starts it, when it was stored, its words
    (whole: what Chat draws of a turn it holds by its message alone, and matches the sends with -- step 36's (B)), their
    kind (the harness's rules': "user", a command typed...), and -- one not none's (the session's first, another's; an
    app's carrying the user's words) -- who it is from."""
    row: int
    at: Optional[float] = None
    text: str = ""
    kind: str = "user"
    sender: Optional[Json] = None


@dataclass
class EventPage(Base):
    """A page of an agent's events (`events`): those from row `first` on, oldest first; `next` the cursor -- every event
    of the agent from `first` to it is in this page -- and `more` whether more came before the page's end (past its
    limit: read on from `next`); `newest` the database's newest row when it was read, which bounds it; `remade` a
    database with fewer rows than the cursor (made again: read it from its start). With them what changes in place,
    whole: the agent's events withdrawn now; and its model calls after the read cursor asked (`reads_next` the cursor
    on, `reads_more` more past the limit); and, asked for (`spans`), where it sent a text once (each a Span). Asked for
    a turn as drawn (`tail`): its events drawn whole in `events` -- its start, its newest conversation events, every
    result's call among them, its persistent messages and its last message -- and the rest of the turn's conversation
    outlined (`outline`: {types, names, ids, senders, events}, each event [row, its type's index, at, the properties the
    passes read (0: none), its parts' outlines], every text a digest, a part's call name, call id and sender an index
    into the tables beside them -- step 36's A2), `tail_from` the first row of its newest, `turn_count` the turns up to
    it; asked for (`openings`), each turn's start (an Opening) -- and with a turn as drawn, the user messages before it
    that open none (`others`: each [row, at, kind, words], the user's own and those withdrawn whole, the rest a digest
    -- step 36's (B))."""
    events: List[Event]
    first: int
    next: int
    more: bool = False
    newest: int = 0
    remade: bool = False
    withdrawn: List[Withdrawn] = field(default_factory=new_list)
    reads: List[Read] = field(default_factory=new_list)
    reads_next: int = 0
    reads_more: bool = False
    spans: List[Span] = field(default_factory=new_list)
    outline: Optional[Json] = None
    tail_from: Optional[int] = None
    turn_count: Optional[int] = None
    openings: Optional[List[Opening]] = None
    others: Optional[Json] = None
    source: Optional[str] = None


@dataclass
class Ring(Base):
    """A change rung on the agent layer's hub (the `rings` feed): of `group` (None: of any), for `agent` (None: of any
    of its agents), `what` it was -- "list" (what the list shows besides its agents' records), "file" (a group's files),
    what ag wrote ("events", "counts", ...), or "" (the agent layer's own) -- at version `v`."""
    v: Version
    group: Optional[str] = None
    agent: Optional[AgentId] = None
    what: str = ""


@dataclass
class Scope(Base):
    """Whom a coordinator agent coordinates: every agent of the home's groups (`all`), the agents of some groups
    (`groups`), some agents (`agents`, by id) -- `label` the application's name for it, which agents are told."""
    all: bool = False
    groups: List[str] = field(default_factory=new_list)
    agents: List[AgentId] = field(default_factory=new_list)
    label: str = ""


@dataclass
class Covering(Base):
    """A coordinator agent whose scope covers an agent (`covering`): its id and its scope."""
    coordinator: AgentId
    scope: Scope


@dataclass(frozen=True)
class App(Base):
    """An app the application runs."""
    name: str
    """what an agent's role and `ag actors new --<name>` call it"""
    label: str
    """what the user calls it (its manifest's label)"""
    starts_agent: bool
    """it starts an agent of its own: one `ag actors new --<name>` may ask for"""
    about: str = ""
    """what it is, in its own words (its manifest's description): `ag actors apps`"""


@dataclass(frozen=True)
class AppInstance(Base):
    """One opened copy of an app, in a group."""
    id: str
    app: str
    """the app's name"""
    title: str
    """what the user named it, else its own title ("" none)"""
    directory: Optional[str]
    """what it works on, where it has one"""
    shown: str
    """as an agent reads it: its app's label, its name and its id"""
    used_by: str
    """who may use it, as agents are told ("the agents in its task")"""
    one_per_group: bool
    """a group has one at most: it is the group's, and stays with it"""
    own_agents: Tuple[AgentId, ...] = ()
    """the agents the app started for it (its own: the platform's app host's record), which go with it when it moves
    between groups, and it with them"""


@dataclass(frozen=True)
class AppAgent(Base):
    """A new instance of an app, and the agent it started to work with it."""
    agent: str
    """the agent's id: its session's"""
    instance: str
    """the instance's id"""
    directory: Optional[str]
    """what the instance works on"""


@dataclass(frozen=True)
class GroupMade(Base):
    """A new group, made after what the user called it (a folder made a group of its own, or one made on the list):
    `group` its name as ag took it, `title` what the user called it -- the same, where ag took that."""
    TAG: ClassVar[str] = "group_made"
    group: str
    title: str


@dataclass(frozen=True)
class AgentsMoved(Base):
    """Agents moved from the group `source` into `group`: by a move, a folder made a group of its own, an agent taken
    out of every group (`group` its group of one, "self:<channel>") or back. The rest of each one's task went with it,
    and the apps of its task or folder. Told once ag's records and the agent layer's own rows have them in `group`."""
    TAG: ClassVar[str] = "agents_moved"
    source: str
    group: str
    items: Tuple[str, ...]
    """all that moved: agents by channel, app instances as "app:<id>" (none closed)"""
    agents: Tuple[str, ...]
    """the agents among them"""
    apps: Tuple[str, ...]
    """the app instances that went with them, `group`'s now (by id)"""
    replaced: Dict[str, str] = field(default_factory=new_dict)
    """instances not moved but closed, each for `group`'s own one of its app (a group has one at most): {closed: kept}
    -- the agents that moved and used the closed one work with the kept one from now on"""


@dataclass(frozen=True)
class GroupMerged(Base):
    """The group `source` merged into `group`: every agent of it `group`'s, its apps moved or closed for `group`'s own
    one (`replaced`, as AgentsMoved's), and `source` gone from the list."""
    TAG: ClassVar[str] = "group_merged"
    source: str
    group: str
    agents: Tuple[str, ...]
    apps: Tuple[str, ...]
    replaced: Dict[str, str] = field(default_factory=new_dict)


class Name(TypedDict):
    """An agent's name (knowledge's agents.py `names_of`): the reader's (`by` "user"), else its harness's own, or the
    platform's."""
    text: str
    by: Optional[str]


class Recap(TypedDict):
    """What its harness said it did while the user was away (its recap), cut to a line."""
    text: str
    at: Optional[Number]


class Holder(TypedDict):
    """The process that has its session open (ag's launcher, its calls)."""
    pid: int
    by: Optional[str]
    platform: NotRequired[bool]
    """the platform's own terminal, or a process under it"""


class AnswerShown(TypedDict):
    """The last answer typed from the page to what an agent asked, as the runtime says it (the model's Answered's
    `said`): the call answered, the answer in a few words, what its harness's result for the call will hold, when; and
    once a permission's dialog was seen closed, when."""
    call: Optional[str]
    summary: Optional[str]
    expect: List[Any]
    at: Optional[Number]
    closed: NotRequired[Number]


class AnswerNow(TypedDict):
    """The last answer typed from the page to what an agent asked, with what its harness made of it: its result for the
    call (clipped; None: none yet) and whether that holds what was picked (None: not known yet)."""
    call: Optional[str]
    summary: Optional[str]
    expect: List[Any]
    at: Optional[Number]
    closed: NotRequired[Number]
    result: Optional[str]
    recorded: Optional[bool]


class StateWords(TypedDict):
    """The state's own words of what an agent's status came of (knowledge's status.py `with_state`): its StatusCode, how
    its turn was cut off, when its newest call was hung up on, how its record says its turn stopped, and two facts of
    its harness."""
    code: StatusCode
    cut_off: Optional[str]
    """"esc", "closed\""""
    cut: Optional[Number]
    stop: Optional[TurnStop]
    takes_back: bool
    """its harness puts a message Esc stopped before any answer back in its box"""
    queue_ends: bool
    """the messages its harness holds for its turn's end go with its process"""
    as_of: int
    """the row of the agent's newest event its state has stepped (step.py's Memory.row; 0: its state not read): a reader
    of its events holds a status beside the events up to this row, never ahead of or behind them"""


class SessionRow(TypedDict):
    """An agent started from the platform, as AgentAPI's `session` and `sessions` give it (knowledge's agents.py
    `session_of`): its row under the table's names -- its role as AgentAPI says it, an app's attachment as its JSON --
    and, where a runtime runs, what it holds of it now."""
    session_id: AgentId
    gatherer: str
    """its group now"""
    harness: str
    cwd: str
    permission_mode: str
    created_at: str
    """ISO, UTC"""
    turns: int
    status: str
    """what the runtime last did with it: starting, running, idle, terminal, stopped, failed"""
    last_error: Optional[str]
    kept: Number
    """when it was closed and kept to open again (0: not)"""
    model: Optional[str]
    started_as: Optional[str]
    ended: Number
    """when its process last ended (0: it runs, or never ran)"""
    role: Optional[str]
    """the agent layer's own role of it: "coordinator", or none (an app's own agent is the platform's to record: its app
    host's)"""
    harness_id: Optional[str]
    machine: Optional[str]
    """(10.21, step 32.3c2) the client its runs run on; none: the home"""
    queued: NotRequired[List[str]]
    """the runtime's: its messages waiting for its turn's end"""
    terminal: NotRequired[bool]
    """a terminal runs it"""
    answer: NotRequired[Optional[AnswerShown]]
    typed: NotRequired[Optional[Number]]
    """when anything was last typed into its terminal"""
    stopped_at: NotRequired[Optional[Number]]
    """when a key that stops a turn was typed there"""
    shown: NotRequired[Optional[Shown]]
    box: NotRequired[Optional[str]]
    """what its message box shows since that key: empty, holds"""
    fullscreen: NotRequired[bool]
    pid: NotRequired[Optional[int]]
    since: NotRequired[Optional[Number]]
    """when its process started"""
    sent: NotRequired[List[SentShown]]
    not_kept: NotRequired[str]
    """(11.13) on an instance whose data is a copy: why the server refused for good what this instance changed of the
    session while it could not reach it (the session deleted there, its group changed there), which Chat says; absent
    where nothing was refused"""


class AgentInstance(TypedDict):
    """(11.1, step 43 I3) Where an agent of another Lighthouse instance of the server runs: only that instance holds and
    drives it (agents.db's sessions.instance, the instances table)."""
    name: str
    """the instance's name"""
    home: str
    """its folder"""
    up: Optional[bool]
    """false: the server's router says it is not running (past its grace), and the agent is listed idle; true: it is;
    null: not known"""


class AgentRecord(TypedDict):
    """An agent as the home lists it (knowledge's home.py: agents.py's `agents_of`, or the home's index, with the
    sessions started here and every agent's status): its events and model calls and their sizes, its process, its name,
    harness and last message; its session, if the platform started it; its status and what it came of. One started here
    with no event yet is listed all the same, without what only its events say (`pid`, `alive`, `said_at`)."""
    channel: AgentId
    events: int
    """its events of the conversation"""
    created: Optional[Number]
    """its first event"""
    last_event: Optional[Number]
    reads: int
    """its model calls"""
    last_read: Optional[Number]
    cwd: Optional[str]
    tasks: int
    est_tokens: Optional[int]
    real_tokens: Optional[int]
    limit_tokens: Optional[int]
    sent_tokens: Optional[int]
    pid: NotRequired[Optional[int]]
    """the process of its newest call that named one, or that holds it open"""
    alive: NotRequired[Optional[bool]]
    since: NotRequired[Optional[Number]]
    """when that process began having it"""
    holder: NotRequired[Holder]
    harness: Optional[str]
    last_user_message: Optional[str]
    last_user_by: NotRequired[Optional[Sender]]
    """(step 30) who that message is from: its delivery's Sender -- another actor, a coordinator agent, a watch's news,
    an app (by_user: its words the user's own) -- None: the user's own"""
    recap: Optional[Recap]
    name: Optional[Name]
    last: Optional[Number]
    """its latest activity"""
    building: bool
    said_at: NotRequired[Optional[Number]]
    """when its newest message was stored"""
    session: NotRequired[SessionRow]
    role: NotRequired[str]
    """its session's role, where it has one: a coordinator agent's"""
    started_by: NotRequired[AgentId]
    """the agent that started it, where one did (`actors_new`: its `started_by` record in its channel)"""
    subagent: NotRequired[bool]
    """started as a subagent (`actors_new`'s `subagent`: its `started_by` record's), where it was: its replies are its
    starter's to read, so the list never shows it finished unless the user touched it (DESIGN.md, "Step 26")"""
    answer: NotRequired[AnswerNow]
    status: str
    """the page's word: running, background, asking, idle, error, closed"""
    state: StateWords
    turn_over: bool
    stopped: Optional[StoppedNow]
    failing: Optional[FailingNow]
    asking: Optional[AskView]
    background: List[TaskRunning]
    todos: NotRequired[List[TodoItem]]
    """(step 30) its own list of what it plans to do, as its task tools left it"""
    todos_at: NotRequired[Optional[Number]]
    """(step 30) when its list last changed"""
    running: bool
    """at work, or a build running for it"""
    taken_back: Optional[TakenBackNow]
    chattable: bool
    """the page may message it"""
    user_turn_last: Optional[Number]
    """its latest activity in its newest turn with a message of the user's own in it (the state's `user_turn_last`;
    null: none ever was): what the list's Finished is measured by -- a turn another agent, a coordinator agent, a
    watch's news or an app opened and the user said nothing in is not the user's to read"""
    instance: NotRequired[AgentInstance]
    """(11.1, step 43 I3) the Lighthouse instance of the server it runs on, where another than the one asked: absent for
    one of the instance asked, and always in a whole home"""


class GroupRecord(TypedDict):
    """A group and its agents, as the home lists it: newest created first; when it was made (its first event, else its
    config's time), last active, last changed."""
    name: str
    policy: Optional[str]
    error: NotRequired[str]
    """its database could not be read"""
    agents: List[AgentRecord]
    last: Optional[Number]
    alone: NotRequired[bool]
    """an agent on its own: a group of one"""
    changed: NotRequired[Number]
    """when what it holds last changed"""
    created: Optional[Number]


class HookServer(TypedDict):
    """A hook server ag started that still runs."""
    port: Optional[int]
    pid: Optional[int]
    upstream: Optional[str]


class PlanChoice(TypedDict):
    """A way to take a plan its harness proposed."""
    id: str
    label: str
    title: Optional[str]
    primary: bool


class PlanChange(TypedDict):
    """How a reader asks for a change to the plan."""
    label: str
    title: Optional[str]


class AskSays(TypedDict):
    """How a reader answers what a harness asks: its words, the ways to take a plan."""
    plan_verb: str
    plan_choices: List[PlanChoice]
    plan_change: PlanChange
    own_answer: str


class StoppedSays(TypedDict):
    """A harness's words for a turn stopped short: the mark before them, an interruption, an error (with its HTTP
    status, `{status}`, when known), and other reasons, by their names."""
    lead: str
    interrupted: str
    error: str
    error_status: NotRequired[str]
    reasons: NotRequired[Dict[str, str]]


class ReplyBlock(TypedDict):
    """A block its model writes in a reply that its terminal draws apart (a proposed plan, say)."""
    open: str
    close: str
    title: str


class SaveKind(TypedDict):
    """What History can save where a harness reads it, of one kind: where, and whether the user may save it (true), else
    why not."""
    where: str
    user: Any
    """true, or why the user saves it elsewhere"""


class HarnessInfo(TypedDict):
    """What the page shows of a harness (its plugin's info): its label and mark, what it can do, how it words a stop or
    a question, where it keeps memory, what History saves for it."""
    label: str
    mark: Optional[str]
    """an SVG"""
    runs: bool
    """a session can be started on it from here"""
    switch_targets: NotRequired[List[str]]
    """harnesses that can take over this one's Lighthouse channel"""
    fullscreen: bool
    stopped: StoppedSays
    ask_says: AskSays
    asks_shown_again: bool
    """a terminal opened again asks again what it asked before"""
    reply_block: Optional[ReplyBlock]
    mcp: bool
    """a run of it can be given an MCP server's tools"""
    memory_folder: Optional[str]
    saves: Dict[str, SaveKind]


class HomeRead(TypedDict):
    """Every group and its agents, at once (knowledge's home.py `home`): the hook servers ag started, what each harness
    is, the harness taken for an agent that names none."""
    home: str
    merged: bool
    """the home's one database"""
    now: Number
    running_seconds: Number
    gatherers: List[GroupRecord]
    hook_servers: List[HookServer]
    harness_info: Dict[str, HarnessInfo]
    harness_default: str


class Failed(TypedDict):
    """A read's answer where it has none to give: the group has no database yet, or nothing is stored."""
    error: str


class Item(TypedDict):
    """An item of a context (knowledge's reads.py `context`), or one the next call will carry: an event, ag's made item,
    a preamble's part -- its kind's group, its size and text (`clipped`: how much more there is)."""
    position: Optional[int]
    group: str
    name: str
    tokens: int
    row_id: Optional[int]
    made_id: Optional[int]
    at: Optional[Number]
    clipped: int
    text: str


class ReadSizes(TypedDict):
    """A model call ag answered (a read) and its sizes."""
    read_id: int
    at: Optional[Number]
    row_id: Optional[int]
    basis: Any
    recorded_tokens: Optional[int]
    est_tokens: Optional[int]
    real_tokens: Optional[int]
    limit_tokens: Optional[int]
    sent_tokens: Optional[int]
    preamble_tokens: Optional[int]
    tasks: int
    """the tasks begun by then"""
    rebuild: bool


class TypedText(TypedDict):
    """What the user wrote to the session as it worked, or sent between turns (the store's agent_records.py `typed`)."""
    text: str
    at: Optional[Number]
    sent: Optional[Number]
    joins: bool
    chat: NotRequired[bool]


class AgentTask(TypedDict):
    """A task ag made of the agent's history."""
    index: int
    name: str
    description: Optional[str]
    first_row: int
    last_row: int
    tokens: Optional[int]
    started: Optional[Number]
    ended: Optional[Number]


class BuildRun(TypedDict):
    """A build of the agent's history (an analysis): why it started, how long it took, how it ended."""
    build_id: int
    status: str
    started: Optional[Number]
    finished: Optional[Number]
    through_row: Optional[int]
    error: Optional[str]
    reason: Optional[str]


class TaskCheck(TypedDict):
    """A check of whether a message began a new task."""
    row_id: Optional[int]
    asked: Optional[Number]
    decided: Optional[Number]
    new_task: Optional[bool]
    why: Optional[str]


class LlmRow(TypedDict):
    """ag's own model calls for the agent, for one purpose."""
    purpose: str
    calls: int
    tokens_in: int
    tokens_out: int
    seconds: Number
    errors: int
    cost: Number
    unpriced: int
    models: List[str]


class LlmTotal(TypedDict):
    """ag's own model calls for the agent, all told."""
    calls: int
    tokens_in: int
    tokens_out: int
    errors: int
    cost: Number
    unpriced: int


class LlmCall(TypedDict):
    """One of ag's own model calls for the agent."""
    purpose: Optional[str]
    started: Optional[Number]
    seconds: Optional[Number]
    tokens_in: int
    tokens_out: int


class Llm(TypedDict):
    """ag's own model calls for the agent, by what they were for."""
    by_purpose: List[LlmRow]
    total: LlmTotal
    calls: List[LlmCall]


class UsageEntry(TypedDict):
    """One kind of what all calls sent, added up."""
    group: str
    name: str
    items: int
    tokens: int


class Usage(TypedDict):
    """Every item every call of the agent sent, added up by kind (knowledge's reads.py `_usage`)."""
    tokens: int
    entries: List[UsageEntry]
    not_counted: int
    calls: int
    real_tokens: int
    real_calls: int


class AgentDetail(TypedDict):
    """One agent over time (`detail`; knowledge's reads.py `agent`): its calls and their sizes, what is pending, what
    the user typed, its tasks, builds and checks, ag's own model calls for it, what all its calls sent."""
    gatherer: str
    channel: AgentId
    harness: Optional[str]
    reads: List[ReadSizes]
    pending: List[Item]
    typed: List[TypedText]
    after_read: List[Item]
    """what the channel has since its latest call: the next call will carry it"""
    tasks: List[AgentTask]
    builds: List[BuildRun]
    checks: List[TaskCheck]
    rebuilds: int
    llm: Llm
    usage: Usage
    llm_attributed_by_time: int


class ReadItems(TypedDict):
    """The context a call sent (`read`; knowledge's reads.py `context`), in order; what the harness sent besides its
    messages (`preamble`)."""
    read_id: int
    cut: Any
    at: Optional[Number]
    basis: Any
    real_tokens: Optional[int]
    tokens: int
    preamble: List[Item]
    not_counted: Optional[int]
    items: List[Item]


class KindSize(TypedDict):
    """The items of one kind a read put in its context, and their size."""
    name: str
    tokens: int
    items: int


class GroupSize(TypedDict):
    """The items of one group of kinds a read put in its context, by kind."""
    group: str
    tokens: int
    items: int
    by_name: List[KindSize]


class ReadByKind(TypedDict):
    """What a read put in its context, by kind (`read_by_kind`; knowledge's reads.py `read`)."""
    read_id: int
    cut: Any
    at: Optional[Number]
    real_tokens: Optional[int]
    groups: List[GroupSize]


class HistoryItem(TypedDict):
    """An event of an agent's own history (knowledge's reads.py `history`): its type (`name`), size, time and text
    (`clipped`: how much more there is); after its newest, what is pending, as a context lists it."""
    row_id: Optional[int]
    name: str
    tokens: int
    at: Optional[Number]
    clipped: int
    text: str
    position: NotRequired[Optional[int]]
    group: NotRequired[str]
    made_id: NotRequired[Optional[int]]


class AgentHistory(TypedDict):
    """An agent's own events from a row (`agent_history`); `more` counts the rest."""
    first_row: int
    last_row: Optional[int]
    items: List[HistoryItem]
    more: int


class EventInParts(TypedDict):
    """One event in parts, as the transcript shows it (`event_parts`; knowledge's parts.py `event_parts`)."""
    row_id: int
    type: str
    parts: List[Part]


class TranscriptItem(TypedDict):
    """An event of the transcript: stored (its row), or pending (none)."""
    row_id: Optional[int]
    type: str
    at: Optional[Number]
    parts: List[Part]


class Transcript(TypedDict):
    """An agent's transcript (`transcript`): its events, oldest first; whether it has earlier ones, and whether these
    reach its newest."""
    items: List[TranscriptItem]
    earlier: bool
    newest: bool


class StoredEvent(TypedDict):
    """An event as stored (`stored_events`): its row, agent, type, time as stored (ISO text), size, text and payload,
    parsed."""
    row_id: int
    channel: Optional[str]
    type: str
    at: Optional[str]
    tokens: Optional[int]
    text: Optional[str]
    payload: Json


class GroupEvent(TypedDict):
    """An event of a group, light (knowledge's group.py `events`): its row, agent, type, size, time and a preview of its
    words."""
    row_id: int
    channel: Optional[str]
    type: str
    tokens: int
    at: Optional[Number]
    text: str


class GroupEvents(TypedDict):
    """A group's events after a row (`group_events`), and whether more came past the limit."""
    events: List[GroupEvent]
    more: bool


class FoundEvent(TypedDict):
    """An event whose words hold a query (knowledge's group.py `find`): its row, its words around the first match, and
    whether they go on before and after."""
    row_id: int
    text: str
    before: bool
    after: bool


class Found(TypedDict):
    """The events whose words hold a query (`find`), and whether there were more."""
    hits: List[FoundEvent]
    more: bool


class GroupTask(TypedDict):
    """A task ag made of an agent's history (knowledge's tasks.py), from its first row."""
    channel: str
    index: int
    name: str
    description: Optional[str]
    first_row: int
    last_row: int
    tokens: Optional[int]


class BuildState(TypedDict):
    """How an agent's latest build of its own history stands, and the user messages since."""
    since: int
    build_id: NotRequired[Optional[int]]
    status: NotRequired[Optional[str]]
    started: NotRequired[Optional[Number]]
    finished: NotRequired[Optional[Number]]
    error: NotRequired[Optional[str]]
    reason: NotRequired[Optional[str]]


class GroupTasks(TypedDict):
    """Each agent's tasks (`tasks`), oldest first, and its latest build."""
    tasks: List[GroupTask]
    builds: Dict[str, BuildState]


class PickedEvent(TypedDict):
    """An event picked whole (knowledge's group.py `picked`), in parts."""
    row_id: int
    channel: Optional[str]
    type: str
    tokens: int
    at: Optional[Number]
    parts: List[Part]


class PickedAgent(TypedDict):
    """An agent of the events picked: its working directory, and the rows of all its user messages."""
    cwd: Optional[str]
    user_messages: List[int]


class Picked(TypedDict):
    """The events a request picks, whole, in parts (`picked_events`), with their agents."""
    rows: List[Tuple[int, int]]
    events: List[PickedEvent]
    agents: Dict[str, PickedAgent]


class GroupNamed(TypedDict):
    """A group made (`make_group`): its name, and its title -- what the reader called it."""
    group: str
    title: str


Moved = TypedDict("Moved", {"actors": List[AgentId], "apps": List[str], "joined": Dict[str, str], "from": str, "to": str
                            })
Moved.__doc__ = (
    "A move of agents between groups done (`move`): the agents moved, the app instances that went with them, those "
    "closed for the other group's own one of their app ({id: its id}), from where, to where."
)


Regrouped = TypedDict("Regrouped", {"group": str, "actors": List[AgentId], "apps": List[str],
                                    "joined": NotRequired[Dict[str, str]], "from": str})
Regrouped.__doc__ = (
    "A group's agents gone into another (`merge_groups`), some made a group of their own, or one on its own "
    "(`split_group`): the group they are in now, the agents, the app instances that went with them, those closed for "
    "the group's own one of their app (not for one on its own), and the group they left."
)


class AppJoins(TypedDict):
    """The other group's own instance of an app, which one moving is closed for."""
    id: str
    title: str


class AppPlanned(TypedDict):
    """An app instance a move or merge would take along: its id, app and title; and the other group's own one it would
    be closed for."""
    id: str
    app: str
    title: str
    joins: NotRequired[AppJoins]


MovePlan = TypedDict("MovePlan", {"actors": List[AgentId], "from": str, "to": str, "before": Dict[str, int],
                                  "after": Dict[str, int], "apps": List[AppPlanned]})
MovePlan.__doc__ = (
    "What `move` would do, nothing done (`move_plan`): the agents, from where, to where, each group's agents before and"
    " after, the app instances it takes."
)


MergePlan = TypedDict("MergePlan", {"from": str, "to": str, "actors": int, "before": Dict[str, int],
                                    "apps": List[AppPlanned]})
MergePlan.__doc__ = (
    "What `merge_groups` would do, nothing done (`merge_plan`): from where, to where, how many agents move, each "
    "group's agents before, the app instances it takes."
)


class LlmSettings(TypedDict):
    """The model ag's policies call, as config.toml says it."""
    model: str
    api_base: str
    key_env: str


class PoliciesSettings(TypedDict):
    """The policies there are, and the one a new group gets."""
    default: str
    available: List[str]


class PollersSettings(TypedDict):
    """The pollers there are, and those a new group gets."""
    default: List[str]
    available: List[str]


class CliSettings(TypedDict):
    """ag's [cli]: the group it runs in, the harness a new agent starts on, and each harness's entry (its plain values).
    """
    gatherer: str
    harness: str
    """(10.3) [start] harness as written: the harness a new agent starts on where it names none ("": none set, Claude
    Code where it runs)"""
    harnesses: Dict[str, Dict[str, Any]]


class Config(TypedDict):
    """config.toml as the page shows it (`config`, and what `set_defaults` and `save_config` leave): its path, text and
    `version`, and what it says -- `error`, why it does not parse; `exists` false before ag first ran here; the model
    variables set in the agent layer's environment."""
    path: str
    exists: bool
    text: str
    version: str
    error: str
    env: Dict[str, str]
    llm: LlmSettings
    policies: PoliciesSettings
    pollers: PollersSettings
    cli: CliSettings


class ModelListed(TypedDict):
    """A model a harness lists: its id, name and words."""
    slug: str
    name: str
    description: str


class Models(TypedDict):
    """A harness's models, as it lists them (`models`), and the one it takes by default."""
    models: List[ModelListed]
    default: Optional[str]


class StartOptions(TypedDict):
    """What a new agent can start with here (`start_options`): the permission modes, whether it can run in a terminal,
    the harnesses it can run on, and the one it starts on by default."""
    harness_info: NotRequired[Dict[str, HarnessInfo]]
    harness_default: NotRequired[str]
    permission_modes: List[str]
    terminals: bool
    harnesses: List[str]
    start_harness: str
    """(10.3) the harness a new agent starts on where it names none: [start] harness where it runs here, else Claude
    Code where it runs, else the first that runs; "": none runs"""
    merged: NotRequired[bool]
    """whether this home keeps every group in one log and supports agents on their own"""
    start_group: NotRequired[str]
    """(10.22, step 35) the group what starts at the list's top gets, and a terminal's agent where it names none:
    [start] group as written, "default" where none is set; "." one group per terminal session"""


class JobNow(TypedDict):
    """A `complete` job (`job`; the model's Job): what it was given, and once it is over, its answer."""
    id: str
    group: str
    purpose: str
    agent: Optional[str]
    prompt_tokens: int
    running: bool
    model: str
    output: str
    error: str
    """why there is none ("stopped": its process stopped)"""
    finished: Optional[Number]


class SaveFile(TypedDict):
    """A file a save writes: its path, what is done (create, append, replace), the text it gets."""
    path: str
    action: str
    text: str


class Saving(TypedDict):
    """What `save_for_harness` does, or would: planned (no `version`) -- its files, where, what may keep it from being
    read, the harness's folder, its harness and the plan's version -- or, written, the files saved and where."""
    files: NotRequired[List[SaveFile]]
    saved: NotRequired[List[str]]
    where: str
    note: NotRequired[str]
    home: NotRequired[Optional[str]]
    harness: NotRequired[str]
    version: NotRequired[str]


class Writer(TypedDict):
    """An agent that changed a file lately (`writers`; lighthouse/utils/files/who.py's): its group, id, when, how
    (created, modified, deleted) -- its latest change of the file."""
    gatherer: str
    channel: AgentId
    at: Number
    how: str


class AppShown(TypedDict):
    """The app an agent is the own agent of, as `lighthouse actors` names it."""
    name: str
    label: str


class ActorShown(TypedDict):
    """An agent as `lighthouse actors` shows it (coordination's reach.py `shown`): its id, name, status, harness,
    directory, what it was asked, its recap, when last active, whether it is the asker, a coordinator agent, the agent
    that started it and, one started so, whether the user touched it; where its group's saved ones are read, whether it
    is saved and its folder (the platform's to fill); an app's own agent's app (and, its older form, `<app>: true`); the
    group it is in; and as some answers add: a change of a file's (`who`), what it said and was asked in its latest turn
    (`show`), its row's id and group (`reach`, `find`); the link to it (`link`). (And any other key, a boolean: its
    older form.)"""
    saved: NotRequired[bool]
    folder: NotRequired[Any]
    id: AgentId
    channel: AgentId
    link: NotRequired[str]
    """the link to it, `ag://agents/<id>` (`ag://actors/<id>` before the rename, still opened), which an agent writes in
    a reply -- `[its name](ag://agents/<id>)` -- for the user to open its Chat with a click"""
    name: NotRequired[Optional[str]]
    status: NotRequired[str]
    harness: NotRequired[Optional[str]]
    cwd: NotRequired[Optional[str]]
    asked: NotRequired[Optional[str]]
    recap: NotRequired[Optional[str]]
    last: NotRequired[Optional[Number]]
    you: NotRequired[bool]
    gatherer_agent: NotRequired[bool]
    started_by: NotRequired[AgentId]
    """the agent that started it, where one did (`actors_new`)"""
    touched: NotRequired[bool]
    """(10.20) for an actor another agent started (`started_by`): whether the user has interacted with it -- messaged,
    answered, renamed, saved or moved it (the application's `touched`) -- which leaves it the user's to close: the agent
    service never closes it once it has answered, and its starter leaves it open. Left out where the application did not
    answer"""
    app: NotRequired[AppShown]
    over: NotRequired[Any]
    group: NotRequired[Optional[str]]
    other: NotRequired[bool]
    how: NotRequired[str]
    at: NotRequired[Number]
    said: NotRequired[Optional[str]]
    turns: NotRequired[Any]
    now: NotRequired[Any]
    changed: NotRequired[List[Any]]
    started_as: NotRequired[Optional[str]]
    coordinator: NotRequired[bool]
    shown: NotRequired[Json]


class AppStarter(TypedDict):
    """An app that starts an agent of its own (`lighthouse actors apps`)."""
    name: str
    label: str
    about: Optional[str]


class SentTo(TypedDict):
    """How a message sent was taken: the agent's runtime status, whether a terminal runs it, and (10.36) where it waits
    to be given its harness, what for."""
    status: str
    terminal: bool
    waits: NotRequired[str]
    """(10.36) taken, not given yet: what it waits for -- its harness to start (its terminal's first message, or one
    held behind it), or its agent's turn to end. None: given at once"""


class Snapshot(TypedDict):
    """The agents' part of a page that stands alone (`snapshot`; knowledge's home.py `snapshot`): the home, every agent
    over time, and its last read's contents -- by kind, and item by item -- each by its group and id (or read's id)
    joined by a NUL."""
    home: HomeRead
    agents: Dict[str, Union[AgentDetail, Failed]]
    reads: Dict[str, Union[ReadByKind, Failed]]
    contexts: Dict[str, Union[ReadItems, Failed]]


@dataclass
class AppEvent(Base):
    """An event of the app host's records, or an app's own (`app_events`): Event's fields, its time as the log stored it
    (ISO text) -- what the app host hands its apps -- and nothing read of it (no parts nor cuts)."""
    row: int
    type: str
    at: Optional[str]
    """when it was stored, as the log keeps it: ISO text"""
    agent: Optional[AgentId]
    text: Optional[str]
    payload: Json = None
    properties: Dict[str, Json] = field(default_factory=new_dict)
    """kept beside it by ag: its channel, an app's own, ..."""
    parts: List[Part] = field(default_factory=new_list)
    """a conversation's event as its harness's rules read it (knowledge's parts.py `parts`): each {kind: text, thinking,
    call, result or note, ...}; none for a record, or where not read (`app_events`)"""
    cut: List[Cut] = field(default_factory=new_list)
    """where `events` cut its bodies to a preview: fetched whole by `event_body`"""


class Attached(TypedDict):
    """What the agent service says of itself as a connection attaches (`attach`)."""
    version: Version
    """how far its `rings` have gone"""
    supervised: bool
    """under the supervisor: it ends with the platform there"""
    started: Number
    """when it started (epoch seconds)"""
    home: str
    pid: int


class Said(TypedDict):
    """What an app's own message is (`send`'s `said`): which of the messages its manifest declares (`[[messages]]`'s
    `kind`; None: none it names) and that message's data (`fields`), which Chat fills the kind's line with as plain
    text. `by_user`: its words are the user's own, which the app carries (a Notes line the user sends); else (none) the
    app's own."""
    kind: NotRequired[Optional[str]]
    fields: NotRequired[Dict[str, Json]]
    by_user: NotRequired[bool]
    shared: NotRequired[str]
    """(11.3) an app's, as its manifest declares the kind (apps protocol 1.16): what the group's other agents are shown
    of it -- "line" (a request the user made in the app: its `line`, and the user's own `words` it carries whole),
    "none" (the app's own work: nothing); none: as before"""
    kept: NotRequired[str]
    """(11.3) an app's, as its manifest declares the kind: "line" -- once the turn it started is over, its agent's own
    history keeps its `line` (and the user's own `words` whole) and the agent's answer, not the rest of its words; none:
    whole"""
    line: NotRequired[str]
    """(11.3) the line `shared` and `kept` show: the app's label and its kind's line, filled from its fields"""


class ActorsListed(TypedDict):
    """`lighthouse actors list`: the asker's group (`gatherer`), its id (`you`), the node a coordinator agent is over
    (`node`), the actors (each with whether it is saved and its folder), the coordinator agents over it (`over`, the
    nearest first), how many closed ones are not listed."""
    gatherer: str
    you: Any
    node: Optional[str]
    actors: List[ActorShown]
    over: List[ActorShown]
    closed: int


class CoordinatorsShown(TypedDict):
    """`lighthouse actors coordinators`: the asker's id, its node, the coordinator agents over it (the nearest first)
    and, a coordinator agent's, those under it."""
    you: Any
    node: Optional[str]
    over: List[ActorShown]
    under: List[ActorShown]


class WhoChanged(TypedDict):
    """`lighthouse actors who`: the file's path, and the actors that changed it lately, the latest first (one of another
    group by its id and group alone: `other`)."""
    path: str
    actors: List[ActorShown]


class ActorMessaged(TypedDict):
    """`lighthouse actors send`: sent, to whom, and how its session took it."""
    sent: bool
    to: ActorShown
    session: SentTo


class ActorStarted(TypedDict):
    """`lighthouse actors new`: started, the actor (with whether it is saved and its folder, where it was put in one),
    the asker's words as a lead (a subagent's start that made it one), an app's agent's app ({name, label, key, root};
    and its older form, `<app>:` {key, root}). (And any other key, a object: its older form.)"""
    started: bool
    actor: ActorShown
    lead: NotRequired[str]
    """a subagent's start that made the asker the coordinator agent of its folder (`place`'s `lead`): what that means
    for the asker, in words it is told"""
    app: NotRequired[Dict[str, Any]]


class AppsOffered(TypedDict):
    """`lighthouse actors apps`: the apps that start an agent of their own."""
    apps: List[AppStarter]


class ActorWaited(TypedDict):
    """An actor waited on (`actors_wait`): its id, name, status, whether it is done, and, done, its whole final reply
    (none: not done, or it said nothing)."""
    id: AgentId
    name: Optional[str]
    status: str
    done: bool
    reply: Optional[str]


class ActorsWaited(TypedDict):
    """`lighthouse actors wait`: each actor waited on, in the order named."""
    actors: List[ActorWaited]
    cut: NotRequired[str]
    """(10.31) why it ended before its time with an actor not done: its agent service stopping gracefully (the wait
    ended where each one is, its answer still given) -- the caller's to ask again"""


class ActorClosed(TypedDict):
    """`lighthouse actors close`: whether the actor was closed now, or is to be once its turn is over (`pending`: the
    asker's own), and the actor."""
    closed: bool
    pending: bool
    actor: ActorShown


class Reach(TypedDict):
    """Whom an agent reaches (organization's reach.py), for the application's own answers to it (the list's folders):
    its group (`gatherer`), its id, whether it is a coordinator agent and its scope's label, the agents it reaches (it
    first; each with `started_as`, `group`, `coordinator`, `status`, `last`), and the coordinator agents over it (ids,
    the nearest first)."""
    gatherer: str
    you: str
    coordinator: bool
    label: Optional[str]
    agents: List[ActorShown]
    over: List[str]


class WatchLooked(TypedDict):
    """(10.31) One watch looked at (`watch_look`)."""
    id: int
    group: str
    seen_running: bool
    tell: NotRequired[Optional[str]]
    """its target over: the status its watcher is told of"""
    moved: NotRequired[Optional[str]]
    """the watch ended by a move: what its watcher is told"""
    told_in: NotRequired[Optional[str]]
    """the group its watcher is told in (moved)"""


class WatchesLooked(TypedDict):
    """(10.31) `watch_look`: each watch looked at, in the order given."""
    looked: List[WatchLooked]


class WatchTold(TypedDict):
    """(10.31) `watch_tell`: told, or why not."""
    told: bool
    busy: NotRequired[Optional[str]]
    """not told: its watcher's box cannot take it now -- told at a later look"""
    failed: NotRequired[Optional[str]]
    """not told, and not tried again"""


class SubagentLooked(TypedDict):
    """(10.31) One subagent looked at (`subagents_look`)."""
    id: AgentId
    group: str
    answered: bool


class SubagentsLooked(TypedDict):
    """(10.31) `subagents_look`: each subagent looked at."""
    looked: List[SubagentLooked]


class WatchesHandedOver(TypedDict):
    """(10.31) `watches_handover`."""
    watches: List[Json]
    next: int


class WatchesHanded(TypedDict):
    """(10.31) `watches_handed`."""
    handed: List[int]


class SubagentsHandedOver(TypedDict):
    """(10.34) `subagents_handover`."""
    subagents: List[Json]


class LighthouseInstance(TypedDict):
    """(11.4, step 43 I5b) A Lighthouse instance of the server, as the agent service knows it (the instances table) and
    the router says it is up."""
    id: str
    """its id (its home's id.json)"""
    name: str
    """its name"""
    home: str
    """its folder, on its machine"""
    machine: str
    """the machine it runs on (its host name)"""
    up: Optional[bool]
    """true: joined to the router (or gone less than its grace); false: not running; null: not known (a whole home, or
    the router not answering)"""


class LighthouseInstances(TypedDict):
    """(11.4, step 43 I5b) The Lighthouse instances of this home's server: which this one is, which is the first (the
    one whose apps and agents were there before instances were kept), and each."""
    own: Optional[str]
    """this instance's id (null: not registered yet)"""
    first: Optional[str]
    """the first instance's id"""
    split: bool
    """whether this home is an instance of a server (step 42's split): false for a whole home, its server's only
    instance"""
    instances: List[LighthouseInstance]
    """every instance, the first first"""


#: what a change of groups did, told with the application's `groups_changed`: one of these, each naming itself by its
#: tag
GroupChange = Union[GroupMade, AgentsMoved, GroupMerged]


class Gone(rpc.Error):
    """The agent's process has ended."""
    kind = "gone"


ERRORS: Dict[str, Type[rpc.Error]] = {"gone": Gone}


class Handlers(Protocol):
    """What a server of agent_api implements: each op, its arguments by name."""

    def start(self, spec: StartSpec) -> Started:
        """A new agent, started as `spec` says (a coordinator: role "coordinator", in `group` or on its own run under
        it; whom it coordinates its scope, `set_scope`)."""
        ...

    def send(self, agent: AgentId, text: str, *, sender: Optional[str] = None, said: Optional[Said] = None,
             note: Optional[str] = None, cid: Optional[str] = None, group: Optional[str] = None, cols: int = 120,
             rows: int = 32, fullscreen: Optional[bool] = False) -> Sent:
        """A message to the agent: now if its turn is over, else queued for when it is. `sender`: another agent's id or
        an app's name, which the agent is told. `said`: an app's own message, what it is (not the user's words it
        carries): kept with it as who it is from (a Sender of `from` "app"), which Chat draws it by; None: the message
        is the user's, typed as theirs. `note` (10.12): the app's message not typed and never waking the agent, but kept
        in its channel as a note its next model call carries -- a context_stream in the stream so named (the app's
        label) -- once per `cid`; needs `sender` and `said`. `cid`: the message's id, as the caller knows it. `group`:
        the group of an agent not started here, taken in to be messaged. A terminal the message opens: `cols` x `rows`,
        `fullscreen` as `open_terminal` takes it (None: as its harness runs best)."""
        ...

    def switch_harness(self, agent: AgentId, harness: str) -> Version:
        """Change the harness on an existing Lighthouse channel at the next model-call boundary or when the current turn
        ends."""
        ...

    def stop(self, agent: AgentId) -> Version:
        """Its turn stopped (Esc); an idle agent's process ended."""
        ...

    def answer(self, agent: AgentId, ask_id: str, choice: Dict[str, Any]) -> Version:
        """What it asks (its `asking`, the one whose id is `ask_id`) answered with `choice`: a question's answers, a
        plan taken or not, a permission given or not, a menu's option picked."""
        ...

    def dismiss_notice(self, agent: AgentId, group: str, notice: Dict[str, Any]) -> Version:
        """Dismiss the specific model error or question shown in Chat. A question blocking its turn is cancelled in the
        harness."""
        ...

    def close(self, agent: AgentId) -> Version:
        """Closed: its process ended, and none wanted until it is opened again (`reopen`); kept in the list's Closed.
        (Not served yet.)"""
        ...

    def reopen(self, agent: AgentId) -> Version:
        """A closed agent open again: its process started anew on its conversation. (Not served yet.)"""
        ...

    def discard(self, agent: AgentId) -> Version:
        """An agent that never started, forgotten."""
        ...

    def rename(self, agent: AgentId, name: str, *, group: Optional[str] = None, harness: Optional[str] = None,
               cwd: Optional[str] = None) -> Renamed:
        """Its name, here and inside its harness: what came of it there."""
        ...

    def actors_list(self, *, all: bool = False, actor: Optional[AgentId] = None) -> ActorsListed:
        """`lighthouse actors [list]`: the actors of the asker's group -- a coordinator agent's, those its scope covers
        -- not closed (`all`: every one), each one's id, name, status, harness, directory, what it was last asked and
        its recap, whether it is saved and its folder (the application's: its `saved` and `marks`), and an app's own
        agent's app; and the coordinator agents over it, the nearest first. Asked as its caller: an agent, itself (an
        `actor` refused); the platform, the agent `actor` names (service/callers.py)."""
        ...

    def actors_coordinators(self, *, actor: Optional[AgentId] = None) -> CoordinatorsShown:
        """`lighthouse actors coordinators`: the coordinator agents over the asker, the nearest first -- and, a
        coordinator agent's, those under it. Asked as its caller: an agent, itself (an `actor` refused); the platform,
        the agent `actor` names (service/callers.py)."""
        ...

    def actors_show(self, ref: str, *, actor: Optional[AgentId] = None) -> ActorShown:
        """`lighthouse actors show <ref>`: one actor the asker reaches (`ref`: its id or the start of it, its name, or
        `coordinator`), with what it was asked and said last in its latest turn, what it is doing, and the files its
        latest turn changed. Asked as its caller: an agent, itself (an `actor` refused); the platform, the agent `actor`
        names (service/callers.py)."""
        ...

    def actors_who(self, path: str, *, actor: Optional[AgentId] = None) -> WhoChanged:
        """`lighthouse actors who <path>`: the actors that changed the file in the last day, the latest first -- those
        the asker reaches in full, any other by its id and group alone. Asked as its caller: an agent, itself (an
        `actor` refused); the platform, the agent `actor` names (service/callers.py)."""
        ...

    def actors_send(self, ref: str, text: str, *, with_actors: Sequence[str] = (), actor: Optional[AgentId] = None
                    ) -> ActorMessaged:
        """`lighthouse actors send <ref> <text>`: the message to the actor `ref` names (`coordinator`: the coordinator
        agent of the smallest scope over the asker and the actors `with_actors` names, of any group), in an envelope
        saying who it is from and how to answer -- typed into its terminal, or one opened for it, who it is from kept
        beside it (the runtime's `delivered` record); and kept in the asker's channel (`actor_message`). Asked as its
        caller: an agent, itself (an `actor` refused); the platform, the agent `actor` names (service/callers.py)."""
        ...

    def actors_new(self, text: str, *, cwd: Optional[str] = None, harness: Optional[str] = None,
                   model: Optional[str] = None, like: Optional[str] = None, name: Optional[str] = None,
                   place: Optional[str] = None, group: Optional[str] = None, app: Optional[str] = None,
                   subagent: bool = False, stay: bool = False, actor: Optional[AgentId] = None) -> ActorStarted:
        """`lighthouse actors new <text>`: a new actor in the asker's group -- a coordinator agent's above groups: in
        `group`, or the group `place` names -- started with the message: in `cwd`, on `harness` and `model`, as given,
        else as the actor `like` names has them, else as the asker's; named `name`; put where `place` says in the
        platform's list (`--folder`'s path: made if new; a folder's coordinator agent's, from its folder, its own by
        default) -- where it goes is the application's to say (its `place`, `placed`). `app`: the agent of a new
        instance of that app (one that starts an agent of its own: `actors_apps`). `subagent`: a subagent of the
        asker's, for an independent part of its task -- where it goes, and whether the asker is made the coordinator
        agent of its folder (a lead), the application's to say (`place`, told `subagent`); made one, the answer's `lead`
        tells it what that means (DESIGN.md, "Step 26"). A subagent is closed by the agent service once it has answered
        a turn its starter opened -- not while at work, nor after a turn the user opened -- unless `stay`; a follow-up
        from its starter opens it again (both kept in its `started_by` record). Asked as its caller: an agent, itself
        (an `actor` refused); the platform, the agent `actor` names (service/callers.py)."""
        ...

    def actors_apps(self, *, actor: Optional[AgentId] = None) -> AppsOffered:
        """`lighthouse actors apps`: the apps that start an agent of their own (`actors_new`'s `app`), each its name,
        label and what it is. Asked as its caller: an agent, itself (an `actor` refused); the platform, the agent
        `actor` names (service/callers.py)."""
        ...

    def actors_wait(self, refs: Sequence[str], *, seconds: float = 600, actor: Optional[AgentId] = None
                    ) -> ActorsWaited:
        """`lighthouse actors wait <ref>...`: once every actor `refs` names is done, or `seconds` on: each one's id,
        name, status, whether it is done, and, done, its whole final reply (what its latest turn said last, not clipped
        as a watch's news is). Done as a watch decides it (`actors_when`): not at work -- idle, closed, or stopped on an
        error; not while it waits on the user or on work it left running in the background -- after it was seen at work
        (at a look of the wait, or busy since the newest message delivered to it), or once a message on its way to it
        had time to start it; one with no message on its way is done at once if it is not at work. Run on a thread of
        its own, behind no other call (not ordered), and ended early, each one where it is, once its request is (its
        client gone, or it cancelled). Refused for an actor the asker does not reach, as `actors_send`, and for the
        asker itself. Asked as its caller: an agent, itself (an `actor` refused); the platform, the agent `actor` names
        (service/callers.py)."""
        ...

    def actors_close(self, ref: Optional[str] = None, *, actor: Optional[AgentId] = None) -> ActorClosed:
        """`lighthouse actors close [ref]`: an actor closed. No `ref` (or the asker's own): the asker itself, once its
        turn is over -- its reply stored, its watchers told first: a close the agent service's look at the watches
        carries out, not at work as a watch has it -- or at once where it is not at work now (`pending` says which). A
        `ref`: an actor the asker reaches and started (`started_by`), or, the asker a coordinator agent, one its scope
        covers -- closed now, as the platform closes one (`stop`: its process ended, kept to open again). Refused for
        any other, and for one this agent service does not run. Asked as its caller: an agent, itself (an `actor`
        refused); the platform, the agent `actor` names (service/callers.py)."""
        ...

    def actors_reach(self, *, actor: Optional[AgentId] = None) -> Reach:
        """Whom the agent reaches, as the application's own answers to its `lighthouse actors` read it (the list's
        folders: the platform's). Asked as its caller: an agent, itself (an `actor` refused); the platform, the agent
        `actor` names (service/callers.py)."""
        ...

    def actors_find(self, ref: str, *, ownable: bool = False, shown: bool = False, actor: Optional[AgentId] = None
                    ) -> ActorShown:
        """The agent `ref` names for the asker, as `actors_reach` lists one (`coordinator`: the nearest coordinator
        agent over it); `ownable`: never a coordinator agent, as saving and filing refuse one; (10.35) `shown`: with
        `shown`, it as `lighthouse actors when` and `watches` show it, an app's own agent named by its app. Asked as its
        caller: an agent, itself (an `actor` refused); the platform, the agent `actor` names (service/callers.py)."""
        ...

    def agents(self, *, group: Optional[str] = None, closed: bool = False, page: Optional[int] = None
               ) -> List[AgentSummary]:
        """The agents, as a list shows them: `group`'s (None: every group's), the closed ones with `closed`, a page of
        them at a time (`page`). (Not served yet.)"""
        ...

    def state(self, agent: AgentId) -> AgentNow:
        """What the agent is doing now (`state`'s reducer over the log), at the version it was at: its AgentNow, of its
        state alone -- no read of the home, so what is seen of its process and the runtime's row are not in it
        (`agent_now` has them). NotFound: no such agent."""
        ...

    def agent_now(self, agent: AgentId, *, group: str) -> AgentNow:
        """What is the agent's now and not an event (`AgentNow`): its record as the home lists it, read for it alone
        (knowledge's home.py `actors`) -- the status the Sidebar shows -- and the runtime's queue and terminal.
        NotFound: the home lists no such agent of the group."""
        ...

    def detail(self, agent: AgentId, *, group: str) -> Union[AgentDetail, Failed]:
        """Its model calls and the context each was given. `group`: as the history calls' -- the group the caller names
        the agent under, whose log holds it."""
        ...

    def harnesses(self) -> List[Harness]:
        """The harnesses an agent can run on here, and what is known of each: the default first."""
        ...

    def models(self, harness: str) -> Models:
        """The models a new agent of the harness can run on: {models: [{slug, name, description}], default}."""
        ...

    def open_terminal(self, agent: AgentId, cols: int, rows: int, *, fullscreen: bool = False,
                      group: Optional[str] = None) -> str:
        """The agent's own terminal, started if it has none: its id, for `type`, `resize` and `output`. `group`: as
        `send`'s, the group of an agent not started here, taken in to be opened."""
        ...

    def type(self, terminal: str, data: bytes) -> None:
        """What was typed, as typed (sessions.py's `type`: a key that stops a turn held while the platform's own keys go
        in). `data` is UTF-8, the page's keys as it sends them."""
        ...

    def resize(self, terminal: str, cols: int, rows: int) -> None:
        """Its process told its new size (sessions.py's `resize`)."""
        ...

    def output(self, terminal: str) -> Iterator[bytes]:
        """What the terminal prints, from what it shows now. (Not served yet.)"""
        ...

    def make_group(self, name: str, *, as_title: bool = False) -> GroupNamed:
        """A new group -> {group: its name, title}. `as_title`: `name` is what the reader calls it, the group named
        after it as ag takes a name."""
        ...

    def rename_group(self, name: str, to: str) -> Version:
        """The group called `to` from now on. (Not served yet.)"""
        ...

    def merge_groups(self, source: str, into: str) -> Regrouped:
        """Every agent of the group `source` moved into `into`, its log joined to the other's, everything of it going
        too -> what moved."""
        ...

    def split_group(self, group: str, agents: Sequence[AgentId], into: Optional[str], *, settings: bool = False
                    ) -> Regrouped:
        """The agents of `group` made a group of their own, named after `into` (as `make_group`'s `as_title`), the rest
        of their tasks with them -- `settings`: given `group`'s settings -- or, `into` None, one agent on its own ->
        what moved."""
        ...

    def move(self, agents: Sequence[AgentId], group: str, *, source: Optional[str] = None) -> Moved:
        """The agents of the group `source` moved to `group`, each with the rest of its task -> what moved."""
        ...

    def set_scope(self, coordinator: AgentId, scope: Scope) -> Version:
        """Whom the coordinator agent coordinates from now on: `scope`, whole (a repeat changes nothing). NotFound for
        no coordinator agent of that id."""
        ...

    def set_role(self, agent: AgentId, role: Optional[str]) -> Version:
        """The running agent `agent` made a coordinator agent (`role` "coordinator") or an ordinary one again (null),
        from now on -- besides `start`, where a role is given as an agent starts. Its stored role and its role record
        follow: made one, the record says `lead`, and its scope is the platform's to set (`set_scope`): till then it
        covers no one; ordinary again, its scope is dropped and its record says it is one no longer ({role: null}).
        Nothing at launch changes: no restart, and an agent made a coordinator agent so is told nothing of its role at
        launch -- not coordinator.md, which is for the coordinator agents the user starts (DESIGN.md, "Step 26": a lead,
        told what to do as it is made one). A repeat changes nothing. Invalid for another role; NotFound for no agent of
        that id started here."""
        ...

    def scopes(self) -> Dict[str, Scope]:
        """Every coordinator agent's scope (an empty one where none is set)."""
        ...

    def covering(self, agent: AgentId) -> List[Covering]:
        """The coordinator agents whose scopes cover the agent, the nearest first (the smallest; of two equal, the older
        coordinator agent's) -- a coordinator agent's, those whose scopes include its own."""
        ...

    def events(self, agent: AgentId, *, group: str, after: int = 0, before: Optional[int] = None,
               types: Optional[Sequence[str]] = None, skip: Optional[Sequence[str]] = None, limit: int = 2000,
               preview: Optional[int] = 4000, stored: bool = False, reads_after: Optional[int] = None,
               newest: Optional[Dict[str, int]] = None, spans: bool = False, uncut: Optional[Sequence[str]] = None,
               tail: Optional[int] = None, openings: bool = False, digests: bool = False, scoped: bool = False
               ) -> EventPage:
        """A page of the agent's events (`EventPage`; lighthouse/agents/knowledge/history/events.py): after row `after`
        (its cursor) and before row `before` (None: to the newest), of `types` alone (None: any) and none of `skip`,
        `limit` at most. Each event as it was stored, a conversation's as its harness's rules read it (`parts`; its text
        and payload too with `stored`), every body longer than `preview` characters cut to it (None: none), but the
        user's and the model's words and its thinking. With them the agent's events withdrawn now, and its model calls
        after read `reads_after` (-1: from the one before the page's first row; None: none). A message another agent
        sent, or a watch's news: who it is from, as its first part of the user's words' `sender` (a Sender). `newest`
        ({type: n}): of each type it names, the newest n alone, up to the page's bound -- that type's rows before them
        left out of the page, its cursor as it was (a reader that takes a type's newest n reads the same rows as from
        them all: Chat's backend's records, step 36). `spans`: each text sent once -- in an event, a string of 64
        characters or more found in its longest string sent empty, the page's `spans` saying where it was and where in
        the longest it is (in UTF-16 code units), for its reader to put back. `uncut`: of these types, no body cut
        (records a reader reads whole). `group`: as the history calls'. `tail` (n): the latest turn -- the one before
        `before` -- as Chat draws it (EventPage's `outline`; step 36's "Chat reads what it shows"): its start, its n
        newest conversation events and what of the rest it draws, whole; the rest outlined. `openings`: each turn's
        start beside the page (EventPage's `openings`). `digests`: of its records, each whose message is stored with its
        words' digest as matched (the agent's own messages to other actors before the latest turn too) -- a first read's
        (step 36's B2). `scoped`: require the actor to belong to the named group in the same log snapshot, or raise
        NotFound."""
        ...

    def event_body(self, agent: AgentId, row: int, path: Sequence[Any], *, group: str) -> Json:
        """One body of the agent's event of row `row`, whole: the value at `path` in it (a Cut's), as `events` has it
        with nothing cut. NotFound: no such event of the agent, or nothing there."""
        ...

    def turn_files(self, agent: AgentId, *, group: str, start: int, next: Optional[int] = None, floor: int = 0,
                   late: Optional[int] = None, cwd: str = "", left_out: Optional[Sequence[int]] = None,
                   part: str = "all", first: int = 0, last: Optional[int] = None, index: Optional[int] = None) -> Json:
        """A turn's files and commands as Chat's files panel shows them
        (lighthouse/agents/knowledge/history/turn_files.py): every file the turn's calls touched, as each call says
        (call_files.py: its words and result, the executor's records of its file tools; step 39), without its lines
        (each source's `blocks` left out, `created` said), and every call it made -- {files, commands}. The turn: its
        message's row `start`, the next turn's `next` (None: the latest turn), the turn before's `floor` (notes stored
        ahead of its message are read back to it), `late` the row its calls' late results are looked for up to (None:
        the newest), `left_out` the rows the context leaves out (events the harness took back: none read but the agent's
        own); paths read from the session's directory `cwd`. `group`: as the history calls'. `part`: "all" (the default)
        -- that, and `count`, how many commands; "head" -- what Chat draws first: {commands, count}, the latest 2
        commands by their lines and each one before them by its kind alone ({have: "kind", shape, loaded, program});
        "lines" -- {commands, first, count}, the commands `first` to `last` (None: the end) each by its line alone
        ({have: "line", text, error, running, changed, exit, took, loaded, call: {name, view: {shape, description}},
        program}); "one" -- {command, index, count}, the command `index` whole (null: none); "files" -- {files, count}.
        A lighthouse_exec program's commands -- its lighthouse.say calls among them, each in its place -- each say which
        program they are of: `program` {id, n, of, text, error} (its call's id, or one a Codex script ran its run's; its
        place there; how many calls it made; its row's line, the description it was given; whether it failed), its first
        whole also `code` and `output` (what it printed; null where not known). The turn read once for them, kept until
        the database has a newer row."""
        ...

    def turn_file(self, agent: AgentId, *, group: str, start: int, next: Optional[int] = None, floor: int = 0,
                  late: Optional[int] = None, cwd: str = "", left_out: Optional[Sequence[int]] = None, path: str
                  ) -> Json:
        """One file of a turn's files (`turn_files`), its sources each with its lines (`blocks`), cut as the turn's
        files are: {path, sources} -- sources null where the turn touched no such file."""
        ...

    def turn_counts(self, agent: AgentId, *, group: str, starts: Sequence[int], end: Optional[int] = None,
                    left_out: Optional[Sequence[int]] = None) -> Json:
        """What each of a run of turns did, for Chat to show of a turn it holds by its message alone (a first read's
        earlier turns: step 36's step 2): the turns from each row of `starts` to the next, the last to `end` (None: the
        newest) -- {counts: [{row, calls, replied}]}, `calls` how many commands its calls made as Chat counts them (a
        program's or a script's each one, a skill loaded one, a to-do list none), `replied` whether the agent said or
        thought anything in it; `left_out` the rows the context leaves out."""
        ...

    def event(self, row: int) -> Event:
        """One event of ag's log, by its row. NotFound: none. (Not served yet.)"""
        ...

    def transcript(self, agent: AgentId, *, group: str, after: Optional[int] = None, before: Optional[int] = None
                   ) -> Union[Transcript, Failed]:
        """data.transcript: its conversation, after row `after` or before row `before`."""
        ...

    def read(self, read_id: int, *, group: str) -> Union[ReadItems, Failed]:
        """What one model call was given: each item, in order."""
        ...

    def group_events(self, group: str, *, agent: Optional[AgentId] = None, after: int = 0, limit: int = 5000,
                     preview: int = 300) -> Union[GroupEvents, Failed]:
        """A group's events after row `after` (the agent's alone, with one), light, oldest first, `limit` at most (the
        view's group.events): {events: [{row_id, channel, type, tokens, at, text}], more (there are others after)}, each
        one's `text` the first `preview` characters of its words, its spaces made one -- a user message's as ag cleaned
        it, its harness's wrapper taken off; a tool call's line. {error}: no database, or nothing stored yet."""
        ...

    def tasks(self, group: str, *, agent: Optional[AgentId] = None) -> Union[GroupTasks, Failed]:
        """What ag's context made of a group's history (the agent's alone, with one; the view's tasks.tasks): {tasks:
        [{channel, index, name, description, first_row, last_row, tokens}], builds: {agent: {since, build_id, status,
        reason, started, finished, error}}} -- each agent's tasks, and its latest build of its own with how many user
        messages it has after the last row that went through."""
        ...

    def find(self, group: str, query: str, *, agent: Optional[AgentId] = None, around: int = 90, limit: int = 2000
             ) -> Union[Found, Failed]:
        """The group's events (the agent's alone, with one) whose words hold the query, any case, oldest first, `limit`
        at most (the view's group.find): {hits: [{row_id, text, before, after}], more (there are others)}, `text` the
        words around the first match, `around` characters either side (its stored JSON's, where only that holds it),
        `before` and `after` whether its words go on past it. {error}: no database."""
        ...

    def picked_events(self, group: str, rows: Sequence[Any]) -> Union[Picked, Failed]:
        """The events of picked rows (each a row, or a [first, last] run of them) that are the group's agents', whole,
        oldest first, each in parts as `event_parts` reads one (the view's group.picked): {rows (the rows picked, as
        runs), events: [{row_id, channel, type, tokens, at, parts}], agents: {agent: {cwd (its newest model call's),
        user_messages (the rows of all its user messages)}}}. Refused: none picked, more than one request may pick, none
        of the group's."""
        ...

    def image(self, row: int, call_id: str, *, group: str) -> Tuple[str, bytes]:
        """The image a call's result holds: its media type and its bytes. NotFound: none."""
        ...

    def build(self, agent: AgentId, *, group: str) -> PolicyAnswer:
        """The agent's group's policy asked to build its history now: what the policy says came of it (ag's {started},
        {running}, {few}, {failed}; {} for a policy that does not build). The build is in the log."""
        ...

    def complete(self, group: str, prompt: str, instruction: str, *, purpose: str = "complete",
                 agent: Optional[AgentId] = None) -> str:
        """The group's model asked, in the background, for what the instruction (its system message) says of `prompt`,
        logged as `purpose` and put to `agent` too where one is named: a job's id, its result in `changes`."""
        ...

    def save_for_harness(self, kind: str, made: Dict[str, Any], target: str, *, directory: str = "",
                         harness: HarnessName = "claude", version: str = "") -> Saving:
        """What the group's model made of picked history -- an AGENTS.md ("agents"), memories ("memory"), a skill
        ("skill"): `made` {output, memories, name} -- saved where `harness` reads it (the default one, Claude Code,
        where the caller names none), its paths and formats the harness's: `target` "dir" (the sessions of `directory`)
        or "user" (every one of this user's). Without `version`, the plan: {files: [{path, action, text}], where, note,
        home, harness, version}; with the plan's `version`, written -> {saved: [paths], where}. Refused: what can't be
        saved there, or a file changed since the plan."""
        ...

    def app_events(self, group: str, types: Sequence[str], *, after: int = 0, agent: Optional[AgentId] = None,
                   agents: Optional[Sequence[AgentId]] = None, properties: Optional[Dict[str, str]] = None,
                   limit: Optional[int] = None) -> List[AppEvent]:
        """The group's events of `types` after row `after`, oldest first, `limit` at most: in `agent`'s channel, in one
        of `agents`', and with `properties` beside them (an app's instance's: {app, instance}), as many as are given."""
        ...

    def config(self) -> Config:
        """ag's settings (its config.toml): the model its policies call, its policies, its pollers."""
        ...

    def set_model(self, model: str, *, api_base: Optional[str] = None, key_env: Optional[str] = None) -> ModelSet:
        """The model ag's policies call, run on `api_base` with the key in the environment variable `key_env` (None: as
        they are; "": none): what ag says it now runs on."""
        ...

    def set_defaults(self, version: str, *, policy: Optional[str] = None, pollers: Optional[Sequence[str]] = None,
                     gatherer: Optional[str] = None, harness: Optional[str] = None) -> Config:
        """What a new group gets -- its policy, its pollers -- the group ag files a harness it starts into when none is
        named, and the harness a new agent starts on (`harness`, one of the harnesses Lighthouse has; "": none set),
        each given set in ag's settings as they were read (`version`, as `config` answers it): ag's settings now.
        Invalid: one ag does not take. Refused: no settings yet, or they changed since they were read."""
        ...

    def save_config(self, text: str, version: str) -> Config:
        """ag's settings, its config.toml, replaced by `text`, as the reader edited the one they read (`version`): as
        `config` answers them. Invalid: it does not parse. Refused: it changed since it was read."""
        ...

    def whoami(self, token: str) -> AgentId:
        """The agent a token was given to (NotFound: none). (Not served yet.)"""
        ...

    def contribute(self, contributions: Contributions) -> None:
        """What every agent started from now on is given. (Not served yet.)"""
        ...

    def changes(self, since: Optional[Version] = None) -> List[Change]:
        """The agents whose state changed after version `since`, each as it is now (its AgentNow, as `state` answers
        it), oldest change first (one discarded as a deletion); `since` None: every agent listed, a snapshot. A list for
        now; a feed, every change then each as it comes, once the application follows it (DESIGN.md's plan)."""
        ...

    def new_events(self, *, after: int, group: Optional[str] = None) -> Iterator[Event]:
        """Each event of ag's log after row `after` (of `group`, None: every group's), then each as it is written: a
        feed. (Not served yet.)"""
        ...

    def home_records(self, group: str, agents: Sequence[AgentId]) -> List[AgentRecord]:
        """The records of those agents of the group, each with its session, as the home lists them (knowledge's home.py
        `actors`): read for them alone."""
        ...

    def put_away(self, agent: AgentId, unused_since: float) -> bool:
        """The platform's own process for the agent ended as the platform's own end ends it, kept -- shown Idle, and
        resumed by its next message or terminal -- if nothing was done with it since `unused_since` (sessions.py's
        `put_away`): whether it was."""
        ...

    def session(self, agent: AgentId) -> SessionRow:
        """The agent's session, as `sessions` lists it."""
        ...

    def run_of(self, actor: AgentId, token: Optional[str] = None) -> RunOf:
        """As whom a call the platform carries for an agent is answered -- its MCP server's (/mcp/<actor>), `lighthouse
        apps`' and agapps' (/api/apps/agent, /api/apps/agent/call), its edit guard's (/api/apps/guard): the rule an
        agent's hello is held to (service/callers.py). `actor`: the agent the call is made as; `token`: the run token it
        carries (none: it carries none). Refused: a token that is no agent run's, or another agent's run's than
        `actor`'s; none where `actor`'s run was given one. The platform keeps an answer a while (shared/run_tokens.ts).
        """
        ...

    def old_rule(self) -> List[OldRuleRun]:
        """(10.19, step 32.3a) The runs still on the old rule -- answered as they say with no run token -- and those
        that could not be started again with one: each with its state and why (OldRuleRun). Listed once, as the agent
        service first started on 10.19's code: the runs live then with no token. A waiting one is started again with a
        token once its turn is over, its conversation kept; a kept one (started outside the agent service) until it
        ends. Empty once every run has a token."""
        ...

    def sessions(self) -> List[SessionRow]:
        """Every session started from the platform, newest first, as its table has it (sessions.py's `list`)."""
        ...

    def output_after(self, terminal: str, since: int, wait: float = 0.0
                     ) -> Optional[Tuple[bytes, int, bool, Optional[int]]]:
        """What the terminal printed after byte `since`, waiting up to `wait` seconds for something (sessions.py's
        `output`): (those bytes, where they end, whether they start further back than asked -- all that is kept --, its
        exit code or None). None: it has no terminal. A reading that starts over has a full screen drawn all again by
        its process (sessions.py's `redraw`), as what is kept may not hold all of it."""
        ...

    def merge_plan(self, source: str, into: str) -> MergePlan:
        """What `merge_groups` would do, nothing done, for the page to ask first (groups.py's `merge_plan`): {from, to,
        actors, before, apps}."""
        ...

    def move_plan(self, agents: Sequence[AgentId], group: str, *, source: Optional[str] = None) -> MovePlan:
        """What `move` would do, nothing done, for the page to ask first (groups.py's `plan`): {actors, from, to,
        before, after, apps}."""
        ...

    def agent_history(self, agent: str, first_row: int, last_row: Optional[int] = None, *, group: str
                      ) -> Union[AgentHistory, Failed]:
        """data.history: the agent's own events from row `first_row` (to `last_row`), each clipped; to its newest, what
        its model answered that no call has stored yet."""
        ...

    def event_parts(self, row: int, *, group: str) -> Union[EventInParts, Failed]:
        """One event as the transcript shows it, in parts (the view's parts.event_parts)."""
        ...

    def job(self, job_id: str, *, wait: float = 0) -> JobNow:
        """A `complete` job as it is once it is over, or `wait` seconds have passed (0: now): {id, group, purpose,
        agent, prompt_tokens, running, model, output, error, finished}. NotFound: no such job, or one over long ago."""
        ...

    def read_by_kind(self, read_id: int, *, group: str) -> Union[ReadByKind, Failed]:
        """data.read: what the read put in the context, by kind -- each group's and each name's tokens and items."""
        ...

    def stop_job(self, job_id: str) -> None:
        """A `complete` job's process stopped, if it runs: its answer says so ("stopped")."""
        ...

    def stored_events(self, group: str, rows: Sequence[Any]) -> List[StoredEvent]:
        """The events `rows` as stored, each payload parsed (the view's group.stored)."""
        ...

    def group_names(self) -> List[str]:
        """The home's groups, by name (the store's groups.py `group_names`): each with a log or a config of its own, but
        those merged into another."""
        ...

    def has_calls(self, agent: AgentId, *, group: str) -> bool:
        """Whether the agent has made a model call (sessions.py's `_has_calls`): its harness has saved it then."""
        ...

    def runs_under(self, group: str) -> str:
        """The group ag runs a write of `group`'s under (groups.py's `runs_under`): `group` -- or, an agent on its own's
        (`self:<id>`), the group it left: ag keeps a log for the home's groups alone."""
        ...

    def writers(self, directories: Sequence[str], since: float) -> Dict[str, List[Writer]]:
        """The agents that changed a file under any of the directories since `since` (seconds), by the file's path from
        its directory: [{gatherer, channel, at, how}], each agent's latest change, the latest first (files.py's
        `writers`)."""
        ...

    def home_agents(self) -> HomeRead:
        """Every group and its agents (knowledge's home.py `home`), as the agent layer reads them, with no change of
        groups half made (the store's groups.py `settled`: one being made waited for, up to SETTLE_SECONDS): what the
        application folds its own records into -- its apps, where each sits and their notifications among them -- which
        a change of groups brings along once it has told the application. Then a name held for an agent's terminal is
        typed there, once its turn is over (`_renames_due`). Refused: the platform's database stayed locked (sqlite's
        OperationalError), the home not read now."""
        ...

    def listening(self) -> str:
        """How the home's changes are known, as the platform says when it starts"""
        ...

    def live_replies(self, agent: str, group: str) -> Iterator[Dict[str, Any]]:
        """The latest transient reply text for this agent, at once and as it changes: {live_reply}, null when there is
        none."""
        ...

    def rings(self, since: Optional[Version] = None) -> Iterator[Ring]:
        """The agent layer's hub's changes after version `since` (None: from now on), each as it comes, until it shuts
        down (rings.py's `RingsHub.rings`). Over parts with no hub of rings -- the log's calls alone -- none ever."""
        ...

    def serve_at(self, url: str) -> None:
        """Nothing: where agents' `ag actors` reach the platform (the daemon: the newest application's)"""
        ...

    def shutdown(self) -> None:
        """Nothing: the agent side stopped (listener, fallback, coordination, sessions). Over the socket the client's
        own: its connection ended, the daemon left running"""
        ...

    def snapshot(self) -> Optional[Snapshot]:
        """The agents' part of a page with no server (knowledge's home.py `snapshot`): `home_agents`, every agent over
        time, its last read's contents. The application folds in its own (application_layer/server/views/home.py)."""
        ...

    def start_options(self) -> StartOptions:
        """What a new agent can start with: permission modes, terminals, harnesses"""
        ...

    def start_watching(self) -> None:
        """Nothing: ag followed (its notifications, the fallback check, older tables made new, the first read). The
        daemon does it as it starts, and answers the call with nothing"""
        ...

    def attach(self) -> Attached:
        """This connection attached: counted as the agent service's (a platform that stops the agent service with it
        stops it only when none is left), and -- its hello naming the services it answers -- called back from now on,
        once told, in order, what was called back while no application was connected (each `queue` call back). -> what
        the agent service says of itself then: `version`, how far its `rings` have gone (a platform's `rings` go on from
        there), `supervised`, `started`, `home`, `pid`."""
        ...

    def leave(self) -> int:
        """this connection no longer counted: how many others are left (a platform that stops the daemon with it, as the
        tests' do, stops it only when none is)"""
        ...

    def version(self) -> Version:
        """how far the agent side's `rings` have gone"""
        ...

    def listed(self, url: str, at: float) -> None:
        """one of the application's tool servers listed its tools to an agent (the server by its url), which the daemon
        keeps and answers `listed` from (Answered by nothing; told in order for each `url`.)"""
        ...

    def watch_look(self, watches: Sequence[Json], *, now: Optional[float] = None) -> WatchesLooked:
        """(10.31) What a look at each watch the lighthouse app keeps finds now, nothing done (service/watches.py's
        `looks`: what the agent service's own look at its table does): each one's group and whether its target was seen
        at work, as they are now; its target over -- `tell`, the status its watcher is told of (one over before, its
        watcher's box busy then: as it was then) -- or the watch ended by a move of its target or watcher (`moved`: what
        its watcher is told, in `told_in`). Each watch as the app keeps it: {id, group, watcher, target, note, created,
        seen_running, outcome}."""
        ...

    def watch_tell(self, watch: Json, *, tell: Optional[str] = None, moved: Optional[str] = None,
                   told_in: Optional[str] = None) -> WatchTold:
        """(10.31) A look's telling done, for a watch the lighthouse app keeps -- as the agent service tells its own:
        its target over (`tell`: its status), what it was asked, what it said last, the watcher's note; or the watch
        ended by a move (`moved`: the words, told in `told_in`). Typed into the watcher's terminal, a watch's news
        beside it. Not told -- `busy`, why -- where its box cannot take it now (nothing typed: told at a later look);
        `failed`, why, where it could not be told at all (as the agent service's own: not tried again)."""
        ...

    def subagents_look(self, subagents: Dict[str, str], *, now: Optional[float] = None) -> SubagentsLooked:
        """(10.31) What a look at each subagent the lighthouse app keeps finds now, nothing done (service/actors.py's
        `subagent_looks`: what the agent service's own closing of subagents decides by): whether it has answered a turn
        its starter opened and is done -- not at work, nothing on its way to it, not opened again by the user since it
        was closed, its latest turn opened by its starter's message, with an answer. One closed, never run, or not run
        here: not listed. Whether the user touched it is the application's to say. `subagents`: {its id: its starter's}.
        """
        ...

    def watches_handover(self) -> WatchesHandedOver:
        """(10.31, for step 37.3b) The watches kept in the agent layer's table not yet told -- each {id, group, watcher,
        target, note (word for word), created, seen_running, outcome} -- for the lighthouse app to keep -- (10.32)
        (10.35) each marked handing as it is handed out, not looked at by the agent service until the app keeps it or
        HANDING_BOUND (120 s) passes, and `next`: the number after the highest any watch ever had here, so the app's
        numbers go on from it."""
        ...

    def watches_handed(self, ids: Sequence[int]) -> WatchesHanded:
        """(10.31, for step 37.3b) The watches `ids`, handed over to the lighthouse app: no longer looked at here (their
        outcome `handed`). Those already told or handed: left as they are. -> the ids marked now."""
        ...

    def subagents_handover(self) -> SubagentsHandedOver:
        """(10.35, step 37.3b) The subagents open now not started to stay, and not touched by the user, for the
        lighthouse app to close once each has answered -- the agent service closes none itself from 37.3b on: {id, by,
        group} each, `by` its starter."""
        ...

    def lighthouse_instances(self) -> LighthouseInstances:
        """(11.4, step 43 I5b) The Lighthouse instances of this home's server (LighthouseInstances): what an app
        instance's owner is read against."""
        ...

    def route(self, to: str, op: str, args: Any = {}, wait: float = 60.0) -> Any:
        """(11.4, step 43 I5b) `op` with `args`, asked of the Lighthouse instance `to`'s platform through the server's
        router (its call back `routed`), `wait` seconds at most: its answer, or its error. Refused, plainly: a whole
        home (no other instance), the router not reachable, that instance not running or not connected, or its
        connection ending before it answered (whether it was done then is not known)."""
        ...


class ContributionsCallbacks(Protocol):
    """What a client of agent_api answers as its service `contributions` (each call back `contributions.<op>` on the
    wire): what the application gives each agent it starts (lighthouse/agents/model/ports.py): asked as an agent is
    launched"""

    def launch(self, session: Dict[str, Any]) -> Contributions:
        """What the session's agent is given at launch (contributions.py's module doc)."""
        ...

    def listed(self, session: Dict[str, Any], server: ToolServer) -> Optional[float]:
        """When `server`, one `launch` gave the session, last listed its tools (epoch seconds); None: not yet."""
        ...


class ApplicationCallbacks(Protocol):
    """What a client of agent_api answers as its service `application` (each call back `application.<op>` on the wire):
    What coordination asks of the application (application.py's module doc). Every call answers at once; none is the
    agent layer's to retry."""

    def group_titles(self) -> Dict[str, str]:
        """{group: the user's title for it}, of the groups given one."""
        ...

    def give_title(self, group: str, title: str) -> None:
        """The group called `title` by the user from now on, as an agent's `ag groups rename` asks ("" takes it back).
        """
        ...

    def saved(self, group: str) -> Dict[str, str]:
        """{agent: when it was saved}, of the group's agents the user saved for later -- each by the channel it was
        saved as: its own, or the one it was started under."""
        ...

    def save(self, group: str, agent: str) -> None:
        """The agent saved for later, as the bookmark in the list saves one (kept from when it first was)."""
        ...

    def unsave(self, group: str, agent: str) -> None:
        """The agent no longer saved for later."""
        ...

    def tasks(self, group: str) -> Dict[str, Any]:
        """The group's tasks: {tasks: [{id, name}] (oldest first), tasked: {item: its task's id}} -- an item an agent's
        channel, or an app's instance as "app:<its id>"; a task is two items or more."""
        ...

    def runs_apps(self) -> bool:
        """Whether apps run here at all (a platform serving): without, no app can move or be started."""
        ...

    def apps(self) -> Dict[str, App]:
        """The apps the application runs, by name."""
        ...

    def app_instances(self, group: str) -> List[AppInstance]:
        """The group's open app instances, as they were opened."""
        ...

    def start_app_agent(self, app: str, group: str, cwd: str, harness: str, model: Optional[str], name: Optional[str]
                        ) -> AppAgent:
        """A new instance of `app` (one that starts an agent of its own) on `cwd`, and its agent in `group`, on
        `harness` and `model`, named `name` (none: as the app names it), attached to it. Refused, nothing started, for
        what the app refuses."""
        ...

    def groups_changed(self, change: GroupChange) -> None:
        """A change of groups made (application.py's module doc): the application's own records of what it touched
        brought along -- a new group's title; of what moved, the attachments it leaves across groups let go, its apps'
        instances moved (or closed for the other group's own one, whose agents then use that), its saved marks, seen
        marks, avatars, tasks and task links moved; a group merged away, its title and the rest kept for it alone
        dropped. Refused for what the application could not do."""
        ...

    def agent_discarded(self, group: str, agent: str) -> None:
        """An agent of `group` that never started, forgotten (AgentAPI's `discard`, or a folder closed with it in it):
        the application's own records of it gone too -- its saved mark, seen mark, avatar, its place in a task -- as the
        agent layer's are by then."""
        ...

    def agent_closed(self, group: str, agent: str) -> None:
        """(10.23) An agent of `group` closed (AgentAPI's `stop`, every close alike: the list's x, a folder closed,
        `lighthouse actors close`, a coordinator agent closing a subagent, one closed once its turn is over as it
        asked): the commands it started that still run in its executor stopped -- the application's executor, which the
        agent layer does not reach. Told once its process has ended; none left to stop, nothing done and nothing said.
        """
        ...

    def marks(self, group: str) -> Dict[str, Dict[str, Any]]:
        """What the application shows of each of `group`'s agents in the fields the agent layer leaves it -- an agent's
        view in `lighthouse actors list` and `show`, where its folder in the platform's list goes -- {agent: {field: its
        value}}, each by the channel the application keeps the agent as: its own, or the one it was started under."""
        ...

    def touched(self, group: str) -> List[str]:
        """The actors of `group` the user touched -- messaged, answered, renamed, saved (or unsaved), moved, as the
        application marks them (DESIGN.md, "Step 26", the user's choice 1; not opening an actor's Chat or Terminal) --
        each by the channel the application keeps it as: its own, or the one it was started under. A subagent among them
        is never closed by the agent service once it has answered (coordination's `subagents_due`)."""
        ...

    def place(self, asker: str, place: Optional[str], group: Optional[str], *, subagent: bool = False
              ) -> Optional[Dict[str, Any]]:
        """Where a new actor the agent `asker` starts goes (`lighthouse actors new`): {group, then} -- the group it is
        started in (the asker's; a coordinator agent's above groups, `group`, or the one `place` names) and what the
        application does with it once started, handed back to `placed` (None: nothing) -- `place` the application's own
        name of where in its list (`lighthouse actors new --folder`'s path). `subagent`: a subagent of the asker's
        (`actors_new`'s): the answer's `lead` ({folder}, optional) says the asker was made the coordinator agent of the
        folder it goes in, its lead -- what the asker is then told. Refused, in the words `lighthouse actors` prints,
        for a place or a group the asker may not name. None: no application to say (the agent layer's own group, put
        nowhere)."""
        ...

    def placed(self, asker: str, agent: str, group: str, then: Any) -> Optional[Dict[str, Any]]:
        """The new actor `agent`, of `group`, which the agent `asker` started, put where `place` said (its `then`), the
        application's own records following -> what it shows of the agent then ({field: its value}, ahead of the agent
        layer's)."""
        ...

    def app_agents(self) -> Dict[str, AppShown]:
        """{agent: the app it is the own agent of, {name, label}}, of the agents the apps the application runs started
        -- each by the id it was started as (`lighthouse actors` names an app's own agent by its app)."""
        ...

    def routed(self, frm: str, op: str, args: Any) -> Any:
        """(11.4, step 43 I5b) What the platform of another Lighthouse instance (`frm`, its id) asks of this one's,
        through the server's router (AgentAPI's `route` there): `op` with `args` -> its answer. Refused where no
        platform is connected."""
        ...

    def instances_changed(self) -> None:
        """(11.4, step 43 I5b) The Lighthouse instances of the server changed -- one joined its router, stopped, went
        down or came back (the agent service's look at the router, every few seconds while this home is a server's
        instance): the platform reads them again (`lighthouse_instances`). Told to none while no platform is connected.
        """
        ...


def _typed_items(kind: Any, feed: Any) -> Iterator[Any]:
    """A feed's items, each made `kind` again; the feed closed once no longer read."""
    try:
        for item in feed:
            yield typed(kind, item)
    finally:
        feed.close()


class Client:
    """agent_api's ops, typed, over rpc.Client: its values made JSON and back."""

    def __init__(self, link: rpc.Client) -> None:
        self.rpc = link

    def start(self, spec: StartSpec, *, timeout: Optional[float] = None) -> Started:
        """A new agent, started as `spec` says (a coordinator: role "coordinator", in `group` or on its own run under
        it; whom it coordinates its scope, `set_scope`)."""
        return typed(Started, self.rpc.call("start", plain({"spec": spec}), timeout=timeout))

    def send(self, agent: AgentId, text: str, *, sender: Optional[str] = None, said: Optional[Said] = None,
             note: Optional[str] = None, cid: Optional[str] = None, group: Optional[str] = None, cols: int = 120,
             rows: int = 32, fullscreen: Optional[bool] = False, timeout: Optional[float] = None) -> Sent:
        """A message to the agent: now if its turn is over, else queued for when it is. `sender`: another agent's id or
        an app's name, which the agent is told. `said`: an app's own message, what it is (not the user's words it
        carries): kept with it as who it is from (a Sender of `from` "app"), which Chat draws it by; None: the message
        is the user's, typed as theirs. `note` (10.12): the app's message not typed and never waking the agent, but kept
        in its channel as a note its next model call carries -- a context_stream in the stream so named (the app's
        label) -- once per `cid`; needs `sender` and `said`. `cid`: the message's id, as the caller knows it. `group`:
        the group of an agent not started here, taken in to be messaged. A terminal the message opens: `cols` x `rows`,
        `fullscreen` as `open_terminal` takes it (None: as its harness runs best)."""
        return typed(Sent, self.rpc.call("send", plain({"agent": agent, "text": text, "sender": sender, "said": said, "note": note, "cid": cid, "group": group, "cols": cols, "rows": rows, "fullscreen": fullscreen}),
                                                 timeout=timeout))

    def switch_harness(self, agent: AgentId, harness: str, *, timeout: Optional[float] = None) -> Version:
        """Change the harness on an existing Lighthouse channel at the next model-call boundary or when the current turn
        ends."""
        return typed(Version, self.rpc.call("switch_harness", plain({"agent": agent, "harness": harness}),
                                                              timeout=timeout))

    def stop(self, agent: AgentId, *, timeout: Optional[float] = None) -> Version:
        """Its turn stopped (Esc); an idle agent's process ended."""
        return typed(Version, self.rpc.call("stop", plain({"agent": agent}), timeout=timeout))

    def answer(self, agent: AgentId, ask_id: str, choice: Dict[str, Any], *, timeout: Optional[float] = None
               ) -> Version:
        """What it asks (its `asking`, the one whose id is `ask_id`) answered with `choice`: a question's answers, a
        plan taken or not, a permission given or not, a menu's option picked."""
        return typed(Version, self.rpc.call("answer", plain({"agent": agent, "ask_id": ask_id, "choice": choice}),
                                                      timeout=timeout))

    def dismiss_notice(self, agent: AgentId, group: str, notice: Dict[str, Any], *, timeout: Optional[float] = None
                       ) -> Version:
        """Dismiss the specific model error or question shown in Chat. A question blocking its turn is cancelled in the
        harness."""
        return typed(Version, self.rpc.call("dismiss_notice", plain({"agent": agent, "group": group, "notice": notice}),
                                                              timeout=timeout))

    def discard(self, agent: AgentId, *, timeout: Optional[float] = None) -> Version:
        """An agent that never started, forgotten."""
        return typed(Version, self.rpc.call("discard", plain({"agent": agent}), timeout=timeout))

    def rename(self, agent: AgentId, name: str, *, group: Optional[str] = None, harness: Optional[str] = None,
               cwd: Optional[str] = None, timeout: Optional[float] = None) -> Renamed:
        """Its name, here and inside its harness: what came of it there."""
        return typed(Renamed, self.rpc.call("rename", plain({"agent": agent, "name": name, "group": group, "harness": harness, "cwd": cwd}),
                                                      timeout=timeout))

    def actors_list(self, *, all: bool = False, actor: Optional[AgentId] = None, timeout: Optional[float] = None
                    ) -> ActorsListed:
        """`lighthouse actors [list]`: the actors of the asker's group -- a coordinator agent's, those its scope covers
        -- not closed (`all`: every one), each one's id, name, status, harness, directory, what it was last asked and
        its recap, whether it is saved and its folder (the application's: its `saved` and `marks`), and an app's own
        agent's app; and the coordinator agents over it, the nearest first. Asked as its caller: an agent, itself (an
        `actor` refused); the platform, the agent `actor` names (service/callers.py)."""
        return typed(ActorsListed, self.rpc.call("actors_list", plain({"all": all, "actor": actor}), timeout=timeout))

    def actors_coordinators(self, *, actor: Optional[AgentId] = None, timeout: Optional[float] = None
                            ) -> CoordinatorsShown:
        """`lighthouse actors coordinators`: the coordinator agents over the asker, the nearest first -- and, a
        coordinator agent's, those under it. Asked as its caller: an agent, itself (an `actor` refused); the platform,
        the agent `actor` names (service/callers.py)."""
        return typed(CoordinatorsShown, self.rpc.call("actors_coordinators", plain({"actor": actor}), timeout=timeout))

    def actors_show(self, ref: str, *, actor: Optional[AgentId] = None, timeout: Optional[float] = None) -> ActorShown:
        """`lighthouse actors show <ref>`: one actor the asker reaches (`ref`: its id or the start of it, its name, or
        `coordinator`), with what it was asked and said last in its latest turn, what it is doing, and the files its
        latest turn changed. Asked as its caller: an agent, itself (an `actor` refused); the platform, the agent `actor`
        names (service/callers.py)."""
        return typed(ActorShown, self.rpc.call("actors_show", plain({"ref": ref, "actor": actor}), timeout=timeout))

    def actors_who(self, path: str, *, actor: Optional[AgentId] = None, timeout: Optional[float] = None) -> WhoChanged:
        """`lighthouse actors who <path>`: the actors that changed the file in the last day, the latest first -- those
        the asker reaches in full, any other by its id and group alone. Asked as its caller: an agent, itself (an
        `actor` refused); the platform, the agent `actor` names (service/callers.py)."""
        return typed(WhoChanged, self.rpc.call("actors_who", plain({"path": path, "actor": actor}), timeout=timeout))

    def actors_send(self, ref: str, text: str, *, with_actors: Sequence[str] = (), actor: Optional[AgentId] = None,
                    timeout: Optional[float] = None) -> ActorMessaged:
        """`lighthouse actors send <ref> <text>`: the message to the actor `ref` names (`coordinator`: the coordinator
        agent of the smallest scope over the asker and the actors `with_actors` names, of any group), in an envelope
        saying who it is from and how to answer -- typed into its terminal, or one opened for it, who it is from kept
        beside it (the runtime's `delivered` record); and kept in the asker's channel (`actor_message`). Asked as its
        caller: an agent, itself (an `actor` refused); the platform, the agent `actor` names (service/callers.py)."""
        return typed(ActorMessaged, self.rpc.call("actors_send", plain({"ref": ref, "text": text, "with_actors": with_actors, "actor": actor}),
                                                                 timeout=timeout))

    def actors_new(self, text: str, *, cwd: Optional[str] = None, harness: Optional[str] = None,
                   model: Optional[str] = None, like: Optional[str] = None, name: Optional[str] = None,
                   place: Optional[str] = None, group: Optional[str] = None, app: Optional[str] = None,
                   subagent: bool = False, stay: bool = False, actor: Optional[AgentId] = None,
                   timeout: Optional[float] = None) -> ActorStarted:
        """`lighthouse actors new <text>`: a new actor in the asker's group -- a coordinator agent's above groups: in
        `group`, or the group `place` names -- started with the message: in `cwd`, on `harness` and `model`, as given,
        else as the actor `like` names has them, else as the asker's; named `name`; put where `place` says in the
        platform's list (`--folder`'s path: made if new; a folder's coordinator agent's, from its folder, its own by
        default) -- where it goes is the application's to say (its `place`, `placed`). `app`: the agent of a new
        instance of that app (one that starts an agent of its own: `actors_apps`). `subagent`: a subagent of the
        asker's, for an independent part of its task -- where it goes, and whether the asker is made the coordinator
        agent of its folder (a lead), the application's to say (`place`, told `subagent`); made one, the answer's `lead`
        tells it what that means (DESIGN.md, "Step 26"). A subagent is closed by the agent service once it has answered
        a turn its starter opened -- not while at work, nor after a turn the user opened -- unless `stay`; a follow-up
        from its starter opens it again (both kept in its `started_by` record). Asked as its caller: an agent, itself
        (an `actor` refused); the platform, the agent `actor` names (service/callers.py)."""
        return typed(ActorStarted, self.rpc.call("actors_new", plain({"text": text, "cwd": cwd, "harness": harness, "model": model, "like": like, "name": name, "place": place, "group": group, "app": app, "subagent": subagent, "stay": stay, "actor": actor}),
                                                               timeout=timeout))

    def actors_apps(self, *, actor: Optional[AgentId] = None, timeout: Optional[float] = None) -> AppsOffered:
        """`lighthouse actors apps`: the apps that start an agent of their own (`actors_new`'s `app`), each its name,
        label and what it is. Asked as its caller: an agent, itself (an `actor` refused); the platform, the agent
        `actor` names (service/callers.py)."""
        return typed(AppsOffered, self.rpc.call("actors_apps", plain({"actor": actor}), timeout=timeout))

    def actors_wait(self, refs: Sequence[str], *, seconds: float = 600, actor: Optional[AgentId] = None,
                    timeout: Optional[float] = None) -> ActorsWaited:
        """`lighthouse actors wait <ref>...`: once every actor `refs` names is done, or `seconds` on: each one's id,
        name, status, whether it is done, and, done, its whole final reply (what its latest turn said last, not clipped
        as a watch's news is). Done as a watch decides it (`actors_when`): not at work -- idle, closed, or stopped on an
        error; not while it waits on the user or on work it left running in the background -- after it was seen at work
        (at a look of the wait, or busy since the newest message delivered to it), or once a message on its way to it
        had time to start it; one with no message on its way is done at once if it is not at work. Run on a thread of
        its own, behind no other call (not ordered), and ended early, each one where it is, once its request is (its
        client gone, or it cancelled). Refused for an actor the asker does not reach, as `actors_send`, and for the
        asker itself. Asked as its caller: an agent, itself (an `actor` refused); the platform, the agent `actor` names
        (service/callers.py)."""
        return typed(ActorsWaited, self.rpc.call("actors_wait", plain({"refs": refs, "seconds": seconds, "actor": actor}),
                                                                timeout=timeout))

    def actors_close(self, ref: Optional[str] = None, *, actor: Optional[AgentId] = None,
                     timeout: Optional[float] = None) -> ActorClosed:
        """`lighthouse actors close [ref]`: an actor closed. No `ref` (or the asker's own): the asker itself, once its
        turn is over -- its reply stored, its watchers told first: a close the agent service's look at the watches
        carries out, not at work as a watch has it -- or at once where it is not at work now (`pending` says which). A
        `ref`: an actor the asker reaches and started (`started_by`), or, the asker a coordinator agent, one its scope
        covers -- closed now, as the platform closes one (`stop`: its process ended, kept to open again). Refused for
        any other, and for one this agent service does not run. Asked as its caller: an agent, itself (an `actor`
        refused); the platform, the agent `actor` names (service/callers.py)."""
        return typed(ActorClosed, self.rpc.call("actors_close", plain({"ref": ref, "actor": actor}), timeout=timeout))

    def actors_reach(self, *, actor: Optional[AgentId] = None, timeout: Optional[float] = None) -> Reach:
        """Whom the agent reaches, as the application's own answers to its `lighthouse actors` read it (the list's
        folders: the platform's). Asked as its caller: an agent, itself (an `actor` refused); the platform, the agent
        `actor` names (service/callers.py)."""
        return typed(Reach, self.rpc.call("actors_reach", plain({"actor": actor}), timeout=timeout))

    def actors_find(self, ref: str, *, ownable: bool = False, shown: bool = False, actor: Optional[AgentId] = None,
                    timeout: Optional[float] = None) -> ActorShown:
        """The agent `ref` names for the asker, as `actors_reach` lists one (`coordinator`: the nearest coordinator
        agent over it); `ownable`: never a coordinator agent, as saving and filing refuse one; (10.35) `shown`: with
        `shown`, it as `lighthouse actors when` and `watches` show it, an app's own agent named by its app. Asked as its
        caller: an agent, itself (an `actor` refused); the platform, the agent `actor` names (service/callers.py)."""
        return typed(ActorShown, self.rpc.call("actors_find", plain({"ref": ref, "ownable": ownable, "shown": shown, "actor": actor}),
                                                              timeout=timeout))

    def state(self, agent: AgentId, *, timeout: Optional[float] = None) -> AgentNow:
        """What the agent is doing now (`state`'s reducer over the log), at the version it was at: its AgentNow, of its
        state alone -- no read of the home, so what is seen of its process and the runtime's row are not in it
        (`agent_now` has them). NotFound: no such agent."""
        return typed(AgentNow, self.rpc.call("state", plain({"agent": agent}), timeout=timeout))

    def agent_now(self, agent: AgentId, *, group: str, timeout: Optional[float] = None) -> AgentNow:
        """What is the agent's now and not an event (`AgentNow`): its record as the home lists it, read for it alone
        (knowledge's home.py `actors`) -- the status the Sidebar shows -- and the runtime's queue and terminal.
        NotFound: the home lists no such agent of the group."""
        return typed(AgentNow, self.rpc.call("agent_now", plain({"agent": agent, "group": group}), timeout=timeout))

    def detail(self, agent: AgentId, *, group: str, timeout: Optional[float] = None) -> Union[AgentDetail, Failed]:
        """Its model calls and the context each was given. `group`: as the history calls' -- the group the caller names
        the agent under, whose log holds it."""
        return typed(Union[AgentDetail, Failed], self.rpc.call("detail", plain({"agent": agent, "group": group}),
                                                                         timeout=timeout))

    def harnesses(self, *, timeout: Optional[float] = None) -> List[Harness]:
        """The harnesses an agent can run on here, and what is known of each: the default first."""
        return typed(List[Harness], self.rpc.call("harnesses", {}, timeout=timeout))

    def models(self, harness: str, *, timeout: Optional[float] = None) -> Models:
        """The models a new agent of the harness can run on: {models: [{slug, name, description}], default}."""
        return typed(Models, self.rpc.call("models", plain({"harness": harness}), timeout=timeout))

    def open_terminal(self, agent: AgentId, cols: int, rows: int, *, fullscreen: bool = False,
                      group: Optional[str] = None, timeout: Optional[float] = None) -> str:
        """The agent's own terminal, started if it has none: its id, for `type`, `resize` and `output`. `group`: as
        `send`'s, the group of an agent not started here, taken in to be opened."""
        return typed(str, self.rpc.call("open_terminal", plain({"agent": agent, "cols": cols, "rows": rows, "fullscreen": fullscreen, "group": group}),
                                                         timeout=timeout))

    def type(self, terminal: str, data: bytes, *, timeout: Optional[float] = None) -> None:
        """What was typed, as typed (sessions.py's `type`: a key that stops a turn held while the platform's own keys go
        in). `data` is UTF-8, the page's keys as it sends them."""
        self.rpc.call("type", plain({"terminal": terminal, "data": data}), timeout=timeout)

    def resize(self, terminal: str, cols: int, rows: int, *, timeout: Optional[float] = None) -> None:
        """Its process told its new size (sessions.py's `resize`)."""
        self.rpc.call("resize", plain({"terminal": terminal, "cols": cols, "rows": rows}), timeout=timeout)

    def make_group(self, name: str, *, as_title: bool = False, timeout: Optional[float] = None) -> GroupNamed:
        """A new group -> {group: its name, title}. `as_title`: `name` is what the reader calls it, the group named
        after it as ag takes a name."""
        return typed(GroupNamed, self.rpc.call("make_group", plain({"name": name, "as_title": as_title}),
                                                             timeout=timeout))

    def merge_groups(self, source: str, into: str, *, timeout: Optional[float] = None) -> Regrouped:
        """Every agent of the group `source` moved into `into`, its log joined to the other's, everything of it going
        too -> what moved."""
        return typed(Regrouped, self.rpc.call("merge_groups", plain({"source": source, "into": into}), timeout=timeout))

    def split_group(self, group: str, agents: Sequence[AgentId], into: Optional[str], *, settings: bool = False,
                    timeout: Optional[float] = None) -> Regrouped:
        """The agents of `group` made a group of their own, named after `into` (as `make_group`'s `as_title`), the rest
        of their tasks with them -- `settings`: given `group`'s settings -- or, `into` None, one agent on its own ->
        what moved."""
        return typed(Regrouped, self.rpc.call("split_group", plain({"group": group, "agents": agents, "into": into, "settings": settings}),
                                                             timeout=timeout))

    def move(self, agents: Sequence[AgentId], group: str, *, source: Optional[str] = None,
             timeout: Optional[float] = None) -> Moved:
        """The agents of the group `source` moved to `group`, each with the rest of its task -> what moved."""
        return typed(Moved, self.rpc.call("move", plain({"agents": agents, "group": group, "source": source}),
                                                  timeout=timeout))

    def set_scope(self, coordinator: AgentId, scope: Scope, *, timeout: Optional[float] = None) -> Version:
        """Whom the coordinator agent coordinates from now on: `scope`, whole (a repeat changes nothing). NotFound for
        no coordinator agent of that id."""
        return typed(Version, self.rpc.call("set_scope", plain({"coordinator": coordinator, "scope": scope}),
                                                         timeout=timeout))

    def set_role(self, agent: AgentId, role: Optional[str], *, timeout: Optional[float] = None) -> Version:
        """The running agent `agent` made a coordinator agent (`role` "coordinator") or an ordinary one again (null),
        from now on -- besides `start`, where a role is given as an agent starts. Its stored role and its role record
        follow: made one, the record says `lead`, and its scope is the platform's to set (`set_scope`): till then it
        covers no one; ordinary again, its scope is dropped and its record says it is one no longer ({role: null}).
        Nothing at launch changes: no restart, and an agent made a coordinator agent so is told nothing of its role at
        launch -- not coordinator.md, which is for the coordinator agents the user starts (DESIGN.md, "Step 26": a lead,
        told what to do as it is made one). A repeat changes nothing. Invalid for another role; NotFound for no agent of
        that id started here."""
        return typed(Version, self.rpc.call("set_role", plain({"agent": agent, "role": role}), timeout=timeout))

    def scopes(self, *, timeout: Optional[float] = None) -> Dict[str, Scope]:
        """Every coordinator agent's scope (an empty one where none is set)."""
        return typed(Dict[str, Scope], self.rpc.call("scopes", {}, timeout=timeout))

    def covering(self, agent: AgentId, *, timeout: Optional[float] = None) -> List[Covering]:
        """The coordinator agents whose scopes cover the agent, the nearest first (the smallest; of two equal, the older
        coordinator agent's) -- a coordinator agent's, those whose scopes include its own."""
        return typed(List[Covering], self.rpc.call("covering", plain({"agent": agent}), timeout=timeout))

    def events(self, agent: AgentId, *, group: str, after: int = 0, before: Optional[int] = None,
               types: Optional[Sequence[str]] = None, skip: Optional[Sequence[str]] = None, limit: int = 2000,
               preview: Optional[int] = 4000, stored: bool = False, reads_after: Optional[int] = None,
               newest: Optional[Dict[str, int]] = None, spans: bool = False, uncut: Optional[Sequence[str]] = None,
               tail: Optional[int] = None, openings: bool = False, digests: bool = False, scoped: bool = False,
               timeout: Optional[float] = None) -> EventPage:
        """A page of the agent's events (`EventPage`; lighthouse/agents/knowledge/history/events.py): after row `after`
        (its cursor) and before row `before` (None: to the newest), of `types` alone (None: any) and none of `skip`,
        `limit` at most. Each event as it was stored, a conversation's as its harness's rules read it (`parts`; its text
        and payload too with `stored`), every body longer than `preview` characters cut to it (None: none), but the
        user's and the model's words and its thinking. With them the agent's events withdrawn now, and its model calls
        after read `reads_after` (-1: from the one before the page's first row; None: none). A message another agent
        sent, or a watch's news: who it is from, as its first part of the user's words' `sender` (a Sender). `newest`
        ({type: n}): of each type it names, the newest n alone, up to the page's bound -- that type's rows before them
        left out of the page, its cursor as it was (a reader that takes a type's newest n reads the same rows as from
        them all: Chat's backend's records, step 36). `spans`: each text sent once -- in an event, a string of 64
        characters or more found in its longest string sent empty, the page's `spans` saying where it was and where in
        the longest it is (in UTF-16 code units), for its reader to put back. `uncut`: of these types, no body cut
        (records a reader reads whole). `group`: as the history calls'. `tail` (n): the latest turn -- the one before
        `before` -- as Chat draws it (EventPage's `outline`; step 36's "Chat reads what it shows"): its start, its n
        newest conversation events and what of the rest it draws, whole; the rest outlined. `openings`: each turn's
        start beside the page (EventPage's `openings`). `digests`: of its records, each whose message is stored with its
        words' digest as matched (the agent's own messages to other actors before the latest turn too) -- a first read's
        (step 36's B2). `scoped`: require the actor to belong to the named group in the same log snapshot, or raise
        NotFound."""
        return typed(EventPage, self.rpc.call("events", plain({"agent": agent, "group": group, "after": after, "before": before, "types": types, "skip": skip, "limit": limit, "preview": preview, "stored": stored, "reads_after": reads_after, "newest": newest, "spans": spans, "uncut": uncut, "tail": tail, "openings": openings, "digests": digests, "scoped": scoped}),
                                                        timeout=timeout))

    def event_body(self, agent: AgentId, row: int, path: Sequence[Any], *, group: str, timeout: Optional[float] = None
                   ) -> Json:
        """One body of the agent's event of row `row`, whole: the value at `path` in it (a Cut's), as `events` has it
        with nothing cut. NotFound: no such event of the agent, or nothing there."""
        return typed(Json, self.rpc.call("event_body", plain({"agent": agent, "row": row, "path": path, "group": group}),
                                                       timeout=timeout))

    def turn_files(self, agent: AgentId, *, group: str, start: int, next: Optional[int] = None, floor: int = 0,
                   late: Optional[int] = None, cwd: str = "", left_out: Optional[Sequence[int]] = None,
                   part: str = "all", first: int = 0, last: Optional[int] = None, index: Optional[int] = None,
                   timeout: Optional[float] = None) -> Json:
        """A turn's files and commands as Chat's files panel shows them
        (lighthouse/agents/knowledge/history/turn_files.py): every file the turn's calls touched, as each call says
        (call_files.py: its words and result, the executor's records of its file tools; step 39), without its lines
        (each source's `blocks` left out, `created` said), and every call it made -- {files, commands}. The turn: its
        message's row `start`, the next turn's `next` (None: the latest turn), the turn before's `floor` (notes stored
        ahead of its message are read back to it), `late` the row its calls' late results are looked for up to (None:
        the newest), `left_out` the rows the context leaves out (events the harness took back: none read but the agent's
        own); paths read from the session's directory `cwd`. `group`: as the history calls'. `part`: "all" (the default)
        -- that, and `count`, how many commands; "head" -- what Chat draws first: {commands, count}, the latest 2
        commands by their lines and each one before them by its kind alone ({have: "kind", shape, loaded, program});
        "lines" -- {commands, first, count}, the commands `first` to `last` (None: the end) each by its line alone
        ({have: "line", text, error, running, changed, exit, took, loaded, call: {name, view: {shape, description}},
        program}); "one" -- {command, index, count}, the command `index` whole (null: none); "files" -- {files, count}.
        A lighthouse_exec program's commands -- its lighthouse.say calls among them, each in its place -- each say which
        program they are of: `program` {id, n, of, text, error} (its call's id, or one a Codex script ran its run's; its
        place there; how many calls it made; its row's line, the description it was given; whether it failed), its first
        whole also `code` and `output` (what it printed; null where not known). The turn read once for them, kept until
        the database has a newer row."""
        return typed(Json, self.rpc.call("turn_files", plain({"agent": agent, "group": group, "start": start, "next": next, "floor": floor, "late": late, "cwd": cwd, "left_out": left_out, "part": part, "first": first, "last": last, "index": index}),
                                                       timeout=timeout))

    def turn_file(self, agent: AgentId, *, group: str, start: int, next: Optional[int] = None, floor: int = 0,
                  late: Optional[int] = None, cwd: str = "", left_out: Optional[Sequence[int]] = None, path: str,
                  timeout: Optional[float] = None) -> Json:
        """One file of a turn's files (`turn_files`), its sources each with its lines (`blocks`), cut as the turn's
        files are: {path, sources} -- sources null where the turn touched no such file."""
        return typed(Json, self.rpc.call("turn_file", plain({"agent": agent, "group": group, "start": start, "next": next, "floor": floor, "late": late, "cwd": cwd, "left_out": left_out, "path": path}),
                                                      timeout=timeout))

    def turn_counts(self, agent: AgentId, *, group: str, starts: Sequence[int], end: Optional[int] = None,
                    left_out: Optional[Sequence[int]] = None, timeout: Optional[float] = None) -> Json:
        """What each of a run of turns did, for Chat to show of a turn it holds by its message alone (a first read's
        earlier turns: step 36's step 2): the turns from each row of `starts` to the next, the last to `end` (None: the
        newest) -- {counts: [{row, calls, replied}]}, `calls` how many commands its calls made as Chat counts them (a
        program's or a script's each one, a skill loaded one, a to-do list none), `replied` whether the agent said or
        thought anything in it; `left_out` the rows the context leaves out."""
        return typed(Json, self.rpc.call("turn_counts", plain({"agent": agent, "group": group, "starts": starts, "end": end, "left_out": left_out}),
                                                        timeout=timeout))

    def transcript(self, agent: AgentId, *, group: str, after: Optional[int] = None, before: Optional[int] = None,
                   timeout: Optional[float] = None) -> Union[Transcript, Failed]:
        """data.transcript: its conversation, after row `after` or before row `before`."""
        return typed(Union[Transcript, Failed], self.rpc.call("transcript", plain({"agent": agent, "group": group, "after": after, "before": before}),
                                                                            timeout=timeout))

    def read(self, read_id: int, *, group: str, timeout: Optional[float] = None) -> Union[ReadItems, Failed]:
        """What one model call was given: each item, in order."""
        return typed(Union[ReadItems, Failed], self.rpc.call("read", plain({"read_id": read_id, "group": group}),
                                                                     timeout=timeout))

    def group_events(self, group: str, *, agent: Optional[AgentId] = None, after: int = 0, limit: int = 5000,
                     preview: int = 300, timeout: Optional[float] = None) -> Union[GroupEvents, Failed]:
        """A group's events after row `after` (the agent's alone, with one), light, oldest first, `limit` at most (the
        view's group.events): {events: [{row_id, channel, type, tokens, at, text}], more (there are others after)}, each
        one's `text` the first `preview` characters of its words, its spaces made one -- a user message's as ag cleaned
        it, its harness's wrapper taken off; a tool call's line. {error}: no database, or nothing stored yet."""
        return typed(Union[GroupEvents, Failed], self.rpc.call("group_events", plain({"group": group, "agent": agent, "after": after, "limit": limit, "preview": preview}),
                                                                               timeout=timeout))

    def tasks(self, group: str, *, agent: Optional[AgentId] = None, timeout: Optional[float] = None
              ) -> Union[GroupTasks, Failed]:
        """What ag's context made of a group's history (the agent's alone, with one; the view's tasks.tasks): {tasks:
        [{channel, index, name, description, first_row, last_row, tokens}], builds: {agent: {since, build_id, status,
        reason, started, finished, error}}} -- each agent's tasks, and its latest build of its own with how many user
        messages it has after the last row that went through."""
        return typed(Union[GroupTasks, Failed], self.rpc.call("tasks", plain({"group": group, "agent": agent}),
                                                                       timeout=timeout))

    def find(self, group: str, query: str, *, agent: Optional[AgentId] = None, around: int = 90, limit: int = 2000,
             timeout: Optional[float] = None) -> Union[Found, Failed]:
        """The group's events (the agent's alone, with one) whose words hold the query, any case, oldest first, `limit`
        at most (the view's group.find): {hits: [{row_id, text, before, after}], more (there are others)}, `text` the
        words around the first match, `around` characters either side (its stored JSON's, where only that holds it),
        `before` and `after` whether its words go on past it. {error}: no database."""
        return typed(Union[Found, Failed], self.rpc.call("find", plain({"group": group, "query": query, "agent": agent, "around": around, "limit": limit}),
                                                                 timeout=timeout))

    def picked_events(self, group: str, rows: Sequence[Any], *, timeout: Optional[float] = None
                      ) -> Union[Picked, Failed]:
        """The events of picked rows (each a row, or a [first, last] run of them) that are the group's agents', whole,
        oldest first, each in parts as `event_parts` reads one (the view's group.picked): {rows (the rows picked, as
        runs), events: [{row_id, channel, type, tokens, at, parts}], agents: {agent: {cwd (its newest model call's),
        user_messages (the rows of all its user messages)}}}. Refused: none picked, more than one request may pick, none
        of the group's."""
        return typed(Union[Picked, Failed], self.rpc.call("picked_events", plain({"group": group, "rows": rows}),
                                                                           timeout=timeout))

    def image(self, row: int, call_id: str, *, group: str, timeout: Optional[float] = None) -> Tuple[str, bytes]:
        """The image a call's result holds: its media type and its bytes. NotFound: none."""
        return typed(Tuple[str, bytes], self.rpc.call("image", plain({"row": row, "call_id": call_id, "group": group}),
                                                               timeout=timeout))

    def build(self, agent: AgentId, *, group: str, timeout: Optional[float] = None) -> PolicyAnswer:
        """The agent's group's policy asked to build its history now: what the policy says came of it (ag's {started},
        {running}, {few}, {failed}; {} for a policy that does not build). The build is in the log."""
        return typed(PolicyAnswer, self.rpc.call("build", plain({"agent": agent, "group": group}), timeout=timeout))

    def complete(self, group: str, prompt: str, instruction: str, *, purpose: str = "complete",
                 agent: Optional[AgentId] = None, timeout: Optional[float] = None) -> str:
        """The group's model asked, in the background, for what the instruction (its system message) says of `prompt`,
        logged as `purpose` and put to `agent` too where one is named: a job's id, its result in `changes`."""
        return typed(str, self.rpc.call("complete", plain({"group": group, "prompt": prompt, "instruction": instruction, "purpose": purpose, "agent": agent}),
                                                    timeout=timeout))

    def save_for_harness(self, kind: str, made: Dict[str, Any], target: str, *, directory: str = "",
                         harness: HarnessName = "claude", version: str = "", timeout: Optional[float] = None) -> Saving:
        """What the group's model made of picked history -- an AGENTS.md ("agents"), memories ("memory"), a skill
        ("skill"): `made` {output, memories, name} -- saved where `harness` reads it (the default one, Claude Code,
        where the caller names none), its paths and formats the harness's: `target` "dir" (the sessions of `directory`)
        or "user" (every one of this user's). Without `version`, the plan: {files: [{path, action, text}], where, note,
        home, harness, version}; with the plan's `version`, written -> {saved: [paths], where}. Refused: what can't be
        saved there, or a file changed since the plan."""
        return typed(Saving, self.rpc.call("save_for_harness", plain({"kind": kind, "made": made, "target": target, "directory": directory, "harness": harness, "version": version}),
                                                               timeout=timeout))

    def app_events(self, group: str, types: Sequence[str], *, after: int = 0, agent: Optional[AgentId] = None,
                   agents: Optional[Sequence[AgentId]] = None, properties: Optional[Dict[str, str]] = None,
                   limit: Optional[int] = None, timeout: Optional[float] = None) -> List[AppEvent]:
        """The group's events of `types` after row `after`, oldest first, `limit` at most: in `agent`'s channel, in one
        of `agents`', and with `properties` beside them (an app's instance's: {app, instance}), as many as are given."""
        return typed(List[AppEvent], self.rpc.call("app_events", plain({"group": group, "types": types, "after": after, "agent": agent, "agents": agents, "properties": properties, "limit": limit}),
                                                                 timeout=timeout))

    def config(self, *, timeout: Optional[float] = None) -> Config:
        """ag's settings (its config.toml): the model its policies call, its policies, its pollers."""
        return typed(Config, self.rpc.call("config", {}, timeout=timeout))

    def set_model(self, model: str, *, api_base: Optional[str] = None, key_env: Optional[str] = None,
                  timeout: Optional[float] = None) -> ModelSet:
        """The model ag's policies call, run on `api_base` with the key in the environment variable `key_env` (None: as
        they are; "": none): what ag says it now runs on."""
        return typed(ModelSet, self.rpc.call("set_model", plain({"model": model, "api_base": api_base, "key_env": key_env}),
                                                          timeout=timeout))

    def set_defaults(self, version: str, *, policy: Optional[str] = None, pollers: Optional[Sequence[str]] = None,
                     gatherer: Optional[str] = None, harness: Optional[str] = None, timeout: Optional[float] = None
                     ) -> Config:
        """What a new group gets -- its policy, its pollers -- the group ag files a harness it starts into when none is
        named, and the harness a new agent starts on (`harness`, one of the harnesses Lighthouse has; "": none set),
        each given set in ag's settings as they were read (`version`, as `config` answers it): ag's settings now.
        Invalid: one ag does not take. Refused: no settings yet, or they changed since they were read."""
        return typed(Config, self.rpc.call("set_defaults", plain({"version": version, "policy": policy, "pollers": pollers, "gatherer": gatherer, "harness": harness}),
                                                           timeout=timeout))

    def save_config(self, text: str, version: str, *, timeout: Optional[float] = None) -> Config:
        """ag's settings, its config.toml, replaced by `text`, as the reader edited the one they read (`version`): as
        `config` answers them. Invalid: it does not parse. Refused: it changed since it was read."""
        return typed(Config, self.rpc.call("save_config", plain({"text": text, "version": version}), timeout=timeout))

    def changes(self, since: Optional[Version] = None, *, timeout: Optional[float] = None) -> List[Change]:
        """The agents whose state changed after version `since`, each as it is now (its AgentNow, as `state` answers
        it), oldest change first (one discarded as a deletion); `since` None: every agent listed, a snapshot. A list for
        now; a feed, every change then each as it comes, once the application follows it (DESIGN.md's plan)."""
        return typed(List[Change], self.rpc.call("changes", plain({"since": since}), timeout=timeout))

    def home_records(self, group: str, agents: Sequence[AgentId], *, timeout: Optional[float] = None
                     ) -> List[AgentRecord]:
        """The records of those agents of the group, each with its session, as the home lists them (knowledge's home.py
        `actors`): read for them alone."""
        return typed(List[AgentRecord], self.rpc.call("home_records", plain({"group": group, "agents": agents}),
                                                                      timeout=timeout))

    def put_away(self, agent: AgentId, unused_since: float, *, timeout: Optional[float] = None) -> bool:
        """The platform's own process for the agent ended as the platform's own end ends it, kept -- shown Idle, and
        resumed by its next message or terminal -- if nothing was done with it since `unused_since` (sessions.py's
        `put_away`): whether it was."""
        return typed(bool, self.rpc.call("put_away", plain({"agent": agent, "unused_since": unused_since}),
                                                     timeout=timeout))

    def session(self, agent: AgentId, *, timeout: Optional[float] = None) -> SessionRow:
        """The agent's session, as `sessions` lists it."""
        return typed(SessionRow, self.rpc.call("session", plain({"agent": agent}), timeout=timeout))

    def run_of(self, actor: AgentId, token: Optional[str] = None, *, timeout: Optional[float] = None) -> RunOf:
        """As whom a call the platform carries for an agent is answered -- its MCP server's (/mcp/<actor>), `lighthouse
        apps`' and agapps' (/api/apps/agent, /api/apps/agent/call), its edit guard's (/api/apps/guard): the rule an
        agent's hello is held to (service/callers.py). `actor`: the agent the call is made as; `token`: the run token it
        carries (none: it carries none). Refused: a token that is no agent run's, or another agent's run's than
        `actor`'s; none where `actor`'s run was given one. The platform keeps an answer a while (shared/run_tokens.ts).
        """
        return typed(RunOf, self.rpc.call("run_of", plain({"actor": actor, "token": token}), timeout=timeout))

    def old_rule(self, *, timeout: Optional[float] = None) -> List[OldRuleRun]:
        """(10.19, step 32.3a) The runs still on the old rule -- answered as they say with no run token -- and those
        that could not be started again with one: each with its state and why (OldRuleRun). Listed once, as the agent
        service first started on 10.19's code: the runs live then with no token. A waiting one is started again with a
        token once its turn is over, its conversation kept; a kept one (started outside the agent service) until it
        ends. Empty once every run has a token."""
        return typed(List[OldRuleRun], self.rpc.call("old_rule", {}, timeout=timeout))

    def sessions(self, *, timeout: Optional[float] = None) -> List[SessionRow]:
        """Every session started from the platform, newest first, as its table has it (sessions.py's `list`)."""
        return typed(List[SessionRow], self.rpc.call("sessions", {}, timeout=timeout))

    def output_after(self, terminal: str, since: int, wait: float = 0.0, *, timeout: Optional[float] = None
                     ) -> Optional[Tuple[bytes, int, bool, Optional[int]]]:
        """What the terminal printed after byte `since`, waiting up to `wait` seconds for something (sessions.py's
        `output`): (those bytes, where they end, whether they start further back than asked -- all that is kept --, its
        exit code or None). None: it has no terminal. A reading that starts over has a full screen drawn all again by
        its process (sessions.py's `redraw`), as what is kept may not hold all of it."""
        return typed(Optional[Tuple[bytes, int, bool, Optional[int]]], self.rpc.call("output_after", plain({"terminal": terminal, "since": since, "wait": wait}),
                                                                                                     timeout=timeout))

    def merge_plan(self, source: str, into: str, *, timeout: Optional[float] = None) -> MergePlan:
        """What `merge_groups` would do, nothing done, for the page to ask first (groups.py's `merge_plan`): {from, to,
        actors, before, apps}."""
        return typed(MergePlan, self.rpc.call("merge_plan", plain({"source": source, "into": into}), timeout=timeout))

    def move_plan(self, agents: Sequence[AgentId], group: str, *, source: Optional[str] = None,
                  timeout: Optional[float] = None) -> MovePlan:
        """What `move` would do, nothing done, for the page to ask first (groups.py's `plan`): {actors, from, to,
        before, after, apps}."""
        return typed(MovePlan, self.rpc.call("move_plan", plain({"agents": agents, "group": group, "source": source}),
                                                          timeout=timeout))

    def agent_history(self, agent: str, first_row: int, last_row: Optional[int] = None, *, group: str,
                      timeout: Optional[float] = None) -> Union[AgentHistory, Failed]:
        """data.history: the agent's own events from row `first_row` (to `last_row`), each clipped; to its newest, what
        its model answered that no call has stored yet."""
        return typed(Union[AgentHistory, Failed], self.rpc.call("agent_history", plain({"agent": agent, "first_row": first_row, "last_row": last_row, "group": group}),
                                                                                 timeout=timeout))

    def event_parts(self, row: int, *, group: str, timeout: Optional[float] = None) -> Union[EventInParts, Failed]:
        """One event as the transcript shows it, in parts (the view's parts.event_parts)."""
        return typed(Union[EventInParts, Failed], self.rpc.call("event_parts", plain({"row": row, "group": group}),
                                                                               timeout=timeout))

    def job(self, job_id: str, *, wait: float = 0, timeout: Optional[float] = None) -> JobNow:
        """A `complete` job as it is once it is over, or `wait` seconds have passed (0: now): {id, group, purpose,
        agent, prompt_tokens, running, model, output, error, finished}. NotFound: no such job, or one over long ago."""
        return typed(JobNow, self.rpc.call("job", plain({"job_id": job_id, "wait": wait}), timeout=timeout))

    def read_by_kind(self, read_id: int, *, group: str, timeout: Optional[float] = None) -> Union[ReadByKind, Failed]:
        """data.read: what the read put in the context, by kind -- each group's and each name's tokens and items."""
        return typed(Union[ReadByKind, Failed], self.rpc.call("read_by_kind", plain({"read_id": read_id, "group": group}),
                                                                              timeout=timeout))

    def stop_job(self, job_id: str, *, timeout: Optional[float] = None) -> None:
        """A `complete` job's process stopped, if it runs: its answer says so ("stopped")."""
        self.rpc.call("stop_job", plain({"job_id": job_id}), timeout=timeout)

    def stored_events(self, group: str, rows: Sequence[Any], *, timeout: Optional[float] = None) -> List[StoredEvent]:
        """The events `rows` as stored, each payload parsed (the view's group.stored)."""
        return typed(List[StoredEvent], self.rpc.call("stored_events", plain({"group": group, "rows": rows}),
                                                                       timeout=timeout))

    def group_names(self, *, timeout: Optional[float] = None) -> List[str]:
        """The home's groups, by name (the store's groups.py `group_names`): each with a log or a config of its own, but
        those merged into another."""
        return typed(List[str], self.rpc.call("group_names", {}, timeout=timeout))

    def has_calls(self, agent: AgentId, *, group: str, timeout: Optional[float] = None) -> bool:
        """Whether the agent has made a model call (sessions.py's `_has_calls`): its harness has saved it then."""
        return typed(bool, self.rpc.call("has_calls", plain({"agent": agent, "group": group}), timeout=timeout))

    def runs_under(self, group: str, *, timeout: Optional[float] = None) -> str:
        """The group ag runs a write of `group`'s under (groups.py's `runs_under`): `group` -- or, an agent on its own's
        (`self:<id>`), the group it left: ag keeps a log for the home's groups alone."""
        return typed(str, self.rpc.call("runs_under", plain({"group": group}), timeout=timeout))

    def writers(self, directories: Sequence[str], since: float, *, timeout: Optional[float] = None
                ) -> Dict[str, List[Writer]]:
        """The agents that changed a file under any of the directories since `since` (seconds), by the file's path from
        its directory: [{gatherer, channel, at, how}], each agent's latest change, the latest first (files.py's
        `writers`)."""
        return typed(Dict[str, List[Writer]], self.rpc.call("writers", plain({"directories": directories, "since": since}),
                                                                       timeout=timeout))

    def home_agents(self, *, timeout: Optional[float] = None) -> HomeRead:
        """Every group and its agents (knowledge's home.py `home`), as the agent layer reads them, with no change of
        groups half made (the store's groups.py `settled`: one being made waited for, up to SETTLE_SECONDS): what the
        application folds its own records into -- its apps, where each sits and their notifications among them -- which
        a change of groups brings along once it has told the application. Then a name held for an agent's terminal is
        typed there, once its turn is over (`_renames_due`). Refused: the platform's database stayed locked (sqlite's
        OperationalError), the home not read now."""
        return typed(HomeRead, self.rpc.call("home_agents", {}, timeout=timeout))

    def listening(self, *, timeout: Optional[float] = None) -> str:
        """How the home's changes are known, as the platform says when it starts"""
        return typed(str, self.rpc.call("listening", {}, timeout=timeout))

    def live_replies(self, agent: str, group: str, *, timeout: Optional[float] = None) -> Iterator[Dict[str, Any]]:
        """The latest transient reply text for this agent, at once and as it changes: {live_reply}, null when there is
        none."""
        return _typed_items(Dict[str, Any], self.rpc.feed("live_replies", plain({"agent": agent, "group": group}),
                                                                          timeout=timeout))

    def rings(self, since: Optional[Version] = None, *, timeout: Optional[float] = None) -> Iterator[Ring]:
        """The agent layer's hub's changes after version `since` (None: from now on), each as it comes, until it shuts
        down (rings.py's `RingsHub.rings`). Over parts with no hub of rings -- the log's calls alone -- none ever."""
        return _typed_items(Ring, self.rpc.feed("rings", plain({"since": since}), timeout=timeout))

    def serve_at(self, url: str, *, timeout: Optional[float] = None) -> None:
        """Nothing: where agents' `ag actors` reach the platform (the daemon: the newest application's)"""
        self.rpc.call("serve_at", plain({"url": url}), timeout=timeout)

    def shutdown(self, *, timeout: Optional[float] = None) -> None:
        """Nothing: the agent side stopped (listener, fallback, coordination, sessions). Over the socket the client's
        own: its connection ended, the daemon left running"""
        self.rpc.call("shutdown", {}, timeout=timeout)

    def snapshot(self, *, timeout: Optional[float] = None) -> Optional[Snapshot]:
        """The agents' part of a page with no server (knowledge's home.py `snapshot`): `home_agents`, every agent over
        time, its last read's contents. The application folds in its own (application_layer/server/views/home.py)."""
        return typed(Optional[Snapshot], self.rpc.call("snapshot", {}, timeout=timeout))

    def start_options(self, *, timeout: Optional[float] = None) -> StartOptions:
        """What a new agent can start with: permission modes, terminals, harnesses"""
        return typed(StartOptions, self.rpc.call("start_options", {}, timeout=timeout))

    def start_watching(self, *, timeout: Optional[float] = None) -> None:
        """Nothing: ag followed (its notifications, the fallback check, older tables made new, the first read). The
        daemon does it as it starts, and answers the call with nothing"""
        self.rpc.call("start_watching", {}, timeout=timeout)

    def attach(self, *, timeout: Optional[float] = None) -> Attached:
        """This connection attached: counted as the agent service's (a platform that stops the agent service with it
        stops it only when none is left), and -- its hello naming the services it answers -- called back from now on,
        once told, in order, what was called back while no application was connected (each `queue` call back). -> what
        the agent service says of itself then: `version`, how far its `rings` have gone (a platform's `rings` go on from
        there), `supervised`, `started`, `home`, `pid`."""
        return typed(Attached, self.rpc.call("attach", {}, timeout=timeout))

    def leave(self, *, timeout: Optional[float] = None) -> int:
        """this connection no longer counted: how many others are left (a platform that stops the daemon with it, as the
        tests' do, stops it only when none is)"""
        return typed(int, self.rpc.call("leave", {}, timeout=timeout))

    def version(self, *, timeout: Optional[float] = None) -> Version:
        """how far the agent side's `rings` have gone"""
        return typed(Version, self.rpc.call("version", {}, timeout=timeout))

    def listed(self, url: str, at: float) -> None:
        """one of the application's tool servers listed its tools to an agent (the server by its url), which the daemon
        keeps and answers `listed` from (Answered by nothing; told in order for each `url`.)"""
        self.rpc.tell("listed", plain({"url": url, "at": at}), key=url)

    def watch_look(self, watches: Sequence[Json], *, now: Optional[float] = None, timeout: Optional[float] = None
                   ) -> WatchesLooked:
        """(10.31) What a look at each watch the lighthouse app keeps finds now, nothing done (service/watches.py's
        `looks`: what the agent service's own look at its table does): each one's group and whether its target was seen
        at work, as they are now; its target over -- `tell`, the status its watcher is told of (one over before, its
        watcher's box busy then: as it was then) -- or the watch ended by a move of its target or watcher (`moved`: what
        its watcher is told, in `told_in`). Each watch as the app keeps it: {id, group, watcher, target, note, created,
        seen_running, outcome}."""
        return typed(WatchesLooked, self.rpc.call("watch_look", plain({"watches": watches, "now": now}), timeout=timeout
                                                                ))

    def watch_tell(self, watch: Json, *, tell: Optional[str] = None, moved: Optional[str] = None,
                   told_in: Optional[str] = None, timeout: Optional[float] = None) -> WatchTold:
        """(10.31) A look's telling done, for a watch the lighthouse app keeps -- as the agent service tells its own:
        its target over (`tell`: its status), what it was asked, what it said last, the watcher's note; or the watch
        ended by a move (`moved`: the words, told in `told_in`). Typed into the watcher's terminal, a watch's news
        beside it. Not told -- `busy`, why -- where its box cannot take it now (nothing typed: told at a later look);
        `failed`, why, where it could not be told at all (as the agent service's own: not tried again)."""
        return typed(WatchTold, self.rpc.call("watch_tell", plain({"watch": watch, "tell": tell, "moved": moved, "told_in": told_in}),
                                                            timeout=timeout))

    def subagents_look(self, subagents: Dict[str, str], *, now: Optional[float] = None, timeout: Optional[float] = None
                       ) -> SubagentsLooked:
        """(10.31) What a look at each subagent the lighthouse app keeps finds now, nothing done (service/actors.py's
        `subagent_looks`: what the agent service's own closing of subagents decides by): whether it has answered a turn
        its starter opened and is done -- not at work, nothing on its way to it, not opened again by the user since it
        was closed, its latest turn opened by its starter's message, with an answer. One closed, never run, or not run
        here: not listed. Whether the user touched it is the application's to say. `subagents`: {its id: its starter's}.
        """
        return typed(SubagentsLooked, self.rpc.call("subagents_look", plain({"subagents": subagents, "now": now}),
                                                                      timeout=timeout))

    def watches_handover(self, *, timeout: Optional[float] = None) -> WatchesHandedOver:
        """(10.31, for step 37.3b) The watches kept in the agent layer's table not yet told -- each {id, group, watcher,
        target, note (word for word), created, seen_running, outcome} -- for the lighthouse app to keep -- (10.32)
        (10.35) each marked handing as it is handed out, not looked at by the agent service until the app keeps it or
        HANDING_BOUND (120 s) passes, and `next`: the number after the highest any watch ever had here, so the app's
        numbers go on from it."""
        return typed(WatchesHandedOver, self.rpc.call("watches_handover", {}, timeout=timeout))

    def watches_handed(self, ids: Sequence[int], *, timeout: Optional[float] = None) -> WatchesHanded:
        """(10.31, for step 37.3b) The watches `ids`, handed over to the lighthouse app: no longer looked at here (their
        outcome `handed`). Those already told or handed: left as they are. -> the ids marked now."""
        return typed(WatchesHanded, self.rpc.call("watches_handed", plain({"ids": ids}), timeout=timeout))

    def subagents_handover(self, *, timeout: Optional[float] = None) -> SubagentsHandedOver:
        """(10.35, step 37.3b) The subagents open now not started to stay, and not touched by the user, for the
        lighthouse app to close once each has answered -- the agent service closes none itself from 37.3b on: {id, by,
        group} each, `by` its starter."""
        return typed(SubagentsHandedOver, self.rpc.call("subagents_handover", {}, timeout=timeout))

    def lighthouse_instances(self, *, timeout: Optional[float] = None) -> LighthouseInstances:
        """(11.4, step 43 I5b) The Lighthouse instances of this home's server (LighthouseInstances): what an app
        instance's owner is read against."""
        return typed(LighthouseInstances, self.rpc.call("lighthouse_instances", {}, timeout=timeout))

    def route(self, to: str, op: str, args: Any = {}, wait: float = 60.0, *, timeout: Optional[float] = None) -> Any:
        """(11.4, step 43 I5b) `op` with `args`, asked of the Lighthouse instance `to`'s platform through the server's
        router (its call back `routed`), `wait` seconds at most: its answer, or its error. Refused, plainly: a whole
        home (no other instance), the router not reachable, that instance not running or not connected, or its
        connection ending before it answered (whether it was done then is not known)."""
        return self.rpc.call("route", plain({"to": to, "op": op, "args": args, "wait": wait}), timeout=timeout)


def connect(path: str, **options: Any) -> Client:
    """A Client of the agent_api server at `path`, connected (client.py's options)."""
    return Client(rpc.connect(path, interface=INTERFACE, version=VERSION, errors=ERRORS, **options))
