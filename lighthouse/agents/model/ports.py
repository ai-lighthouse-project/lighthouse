"""The platform's interfaces, as the agent layer sees them (DESIGN.md, "Step 20c": model/ports.py) -- what it is given to
reach the application through: its side (`Application`, below), and what it gives each agent it starts (the launch
contributions' provider, `ContributionsProvider`, at the end).

The application's side, as coordination asks it (DESIGN.md, "Two layers", rule 3: the agent layer reaches the
application only through what it is given). The application keeps its own records of agents and groups -- the user's
titles for groups, the agents saved for later, those the user touched, the tasks and what each holds, which apps run
and their instances -- and
coordination reads them through this interface, never the application's modules. When groups change (agents moved,
groups merged or made), coordination makes its own change -- ag's records, its own tables -- and then tells the
application what happened (`groups_changed`): the application brings its own records along. An agent that never
started, forgotten, is told of the same way (`agent_discarded`): the application lets go of its own records of it.

The application hands one in when the agent layer is built (lighthouse.agents.service.handlers's `build(...,
application=...)`); the agent layer keeps it in its parts, and coordination and groups use it. Standard library only.

    Application         the interface (a Protocol)
    NoApplication       the agent layer with no application: no titles, nothing saved, no tasks, no apps; no notices
    GroupMade, AgentsMoved, GroupMerged     what a change of groups did, told with `groups_changed`
    App, AppInstance, AppAgent              the apps, their instances and an app's new agent, as coordination reads them

A refusal the application answers -- no app started, say -- is AgentAPI's own error (errors.py's Refused): the
application turns its own refusals into it at its edge.

These are the agent layer's own (the domain's): the application gives and takes AgentAPI's wire types of the same
names (lighthouse/agents/protocols/agent_api.py, generated), which api/local maps to and from these (its ports.py) -- in this
process, and over the agent layer's socket (lighthouse/agents/protocols/callbacks.py), each call the agent layer's call
back to the application, its values in JSON. Each GroupChange names itself by its TAG, so that the other side knows
which it is.
"""

from dataclasses import dataclass, field
from typing import Any, ClassVar, Dict, List, Mapping, Optional, Protocol, Tuple, Union

from .agent import GroupId
from .errors import Refused
from .plain import Base, new_dict, new_list


@dataclass(frozen=True)
class App(Base):
    """An app the application runs."""
    name: str                   # what an agent's role and `lighthouse actors new --<name>` call it
    label: str                  # what the user calls it (its manifest's label)
    starts_agent: bool          # it starts an agent of its own: one `lighthouse actors new --<name>` may ask for
    about: str = ""             # what it is, in its own words (its manifest's description): `lighthouse actors apps`


@dataclass(frozen=True)
class AppInstance(Base):
    """One opened copy of an app, in a group."""
    id: str
    app: str                    # the app's name
    title: str                  # what the user named it, else its own title ("" none)
    directory: Optional[str]    # what it works on, where it has one
    shown: str                  # as an agent reads it: its app's label, its name and its id
    used_by: str                # who may use it, as agents are told ("the agents in its task")
    one_per_group: bool         # a group has one at most: it is the group's, and stays with it
    #: the agents the app started for it (its own: DocWriter's, Paper news's picker -- the platform's app host's record),
    #: which go with it when it moves between groups, and it with them
    own_agents: Tuple[str, ...] = ()


@dataclass(frozen=True)
class AppAgent(Base):
    """A new instance of an app, and the agent it started to work with it."""
    agent: str                  # the agent's id: its session's
    instance: str               # the instance's id
    directory: Optional[str]    # what the instance works on


@dataclass(frozen=True)
class GroupMade(Base):
    """A new group, made after what the user called it (agents split into a group of their own, or one made new):
    `group` its name as ag took it, `title` what the user called it -- the same, where ag took that."""
    TAG: ClassVar[str] = "group_made"
    group: GroupId
    title: str


@dataclass(frozen=True)
class AgentsMoved(Base):
    """Agents moved from the group `source` into `group`: by a move, agents split into a group of their own, an agent
    taken out of every group (`group` its group of one, "self:<channel>") or back. The rest of each one's task went
    with it, and the apps of its task. Told once ag's records and the agent layer's own rows have them in `group`."""
    TAG: ClassVar[str] = "agents_moved"
    source: str
    group: GroupId
    items: Tuple[str, ...]      # all that moved: agents by channel, app instances as "app:<id>" (none closed)
    agents: Tuple[str, ...]     # the agents among them
    apps: Tuple[str, ...]       # the app instances that went with them, `group`'s now (by id)
    #: instances not moved but closed, each for `group`'s own one of its app (a group has one at most): {closed: kept}
    #: -- the agents that moved and used the closed one work with the kept one from now on (an instance's own agents
    #: the platform's app host points at the kept one itself)
    replaced: Mapping[str, str] = field(default_factory=new_dict)


@dataclass(frozen=True)
class GroupMerged(Base):
    """The group `source` merged into `group`: every agent of it `group`'s, its apps moved or closed for `group`'s own
    one (`replaced`, as AgentsMoved's), and `source` gone from the list."""
    TAG: ClassVar[str] = "group_merged"
    source: str
    group: GroupId
    agents: Tuple[str, ...]
    apps: Tuple[str, ...]
    replaced: Mapping[str, str] = field(default_factory=new_dict)


GroupChange = Union[GroupMade, AgentsMoved, GroupMerged]


class Application(Protocol):
    """What coordination asks of the application (module doc). Every call answers at once; none is the agent layer's to
    retry."""

    # -- the user's records of groups and agents

    def group_titles(self) -> Dict[str, str]:
        """{group: the user's title for it}, of the groups given one."""
        ...

    def give_title(self, group: GroupId, title: str) -> None:
        """The group called `title` by the user from now on, as an agent's `lighthouse groups rename` asks ("" takes it back)."""
        ...

    def saved(self, group: GroupId) -> Dict[str, str]:
        """{agent: when it was saved}, of the group's agents the user saved for later -- each by the channel it was
        saved as: its own, or the one it was started under."""
        ...

    def save(self, group: GroupId, agent: str) -> None:
        """The agent saved for later, as the bookmark in the list saves one (kept from when it first was)."""
        ...

    def unsave(self, group: GroupId, agent: str) -> None:
        """The agent no longer saved for later."""
        ...

    def tasks(self, group: GroupId) -> Dict[str, Any]:
        """The group's tasks: {tasks: [{id, name}] (oldest first), tasked: {item: its task's id}} -- an item an agent's
        channel, or an app's instance as "app:<its id>"; a task is two items or more."""
        ...

    # -- what the application shows of agents, and where it puts a new one (`lighthouse actors`: DESIGN.md, "As built
    #    (22.4b)") -- its own, opaque here: the platform's list's folders (DESIGN.md, "Folders out")

    def marks(self, group: GroupId) -> Dict[str, Dict[str, Any]]:
        """What the application shows of each of `group`'s agents in the fields the agent layer leaves it (an agent's
        view in `lighthouse actors list` and `show`) -- {agent: {field: its value}}, each by the channel it keeps the agent
        as: its own, or the one it was started under."""
        ...

    def touched(self, group: GroupId) -> List[str]:
        """The actors of `group` the user touched -- messaged, answered, renamed, saved, moved (DESIGN.md, "Step 26":
        the user's choice 1) -- each by the channel it keeps the agent as: its own, or the one it was started under. A
        subagent among them is never closed by the agent service once it has answered."""
        ...

    def place(self, asker: str, place: Optional[str], group: Optional[GroupId], *,
              subagent: bool = False) -> Optional[Dict[str, Any]]:
        """Where a new actor the agent `asker` starts goes: {group, then} -- the group it is started in, and what the
        application does with it once started (`placed`'s `then`; None: nothing) -- `place` the application's own name
        of where (None: the asker's own). `subagent`: a subagent of the asker's (DESIGN.md, "Step 26"): `lead`
        ({folder}) besides where the asker was made the coordinator agent of the folder it goes in. Refused, in the
        words `lighthouse actors` prints, for one the asker may not name. None: no application to say."""
        ...

    def placed(self, asker: str, agent: str, group: GroupId, then: Any) -> Optional[Dict[str, Any]]:
        """The new actor `agent` the agent `asker` started, put where `place` said (its `then`) -> what the application
        shows of it then ({field: its value}, ahead of the agent layer's)."""
        ...

    def app_agents(self) -> Dict[str, Dict[str, Any]]:
        """{agent: the app it is the own agent of, {name, label}}, of the agents the apps the application runs started
        -- each by the id it was started as."""
        ...

    # -- the apps

    def runs_apps(self) -> bool:
        """Whether apps run here at all (a platform serving): without, no app can move or be started."""
        ...

    def apps(self) -> Dict[str, App]:
        """The apps the application runs, by name."""
        ...

    def app_instances(self, group: GroupId) -> List[AppInstance]:
        """The group's open app instances, as they were opened."""
        ...

    def start_app_agent(self, app: str, group: GroupId, cwd: str, harness: str, model: Optional[str],
                        name: Optional[str]) -> AppAgent:
        """A new instance of `app` (one that starts an agent of its own) on `cwd`, and its agent in `group`, on
        `harness` and `model`, named `name` (none: as the app names it), attached to it. Refused, nothing started, for
        what the app refuses."""
        ...

    # -- told

    def groups_changed(self, change: GroupChange) -> None:
        """A change of groups made (module doc): the application's own records of what it touched brought along -- a
        new group's title; of what moved, the attachments it leaves across groups let go, its apps' instances moved
        (or closed for the other group's own one, whose agents then use that), its saved marks, seen marks, avatars,
        tasks and task links moved; a group merged away, its title and the rest kept for it alone dropped. Refused for
        what the application could not do."""
        ...

    def agent_discarded(self, group: GroupId, agent: str) -> None:
        """An agent of `group` that never started, forgotten (AgentAPI's `discard`):
        the application's own records of it gone too -- its saved mark, seen mark, avatar, its place in a task -- as the
        agent layer's are by then."""
        ...

    def routed(self, frm: str, op: str, args: Any) -> Any:
        """(step 43, I5b) What the platform of another Lighthouse instance of the server (`frm`, its id) asks of this
        one's, through the server's router: `op` with `args` -> its answer."""
        ...

    def instances_changed(self) -> None:
        """(step 43, I5b) The Lighthouse instances of the server changed: the platform reads them again."""
        ...

    def agent_closed(self, group: GroupId, agent: str) -> None:
        """(10.23) An agent of `group` closed (AgentAPI's `stop`, every close alike): the commands it started that still
        run in its executor -- the application's -- stopped. None left: nothing done, nothing said."""
        ...


class NoApplication:
    """The agent layer with no application (tests, a tool run without the platform): no titles, nothing saved, no
    tasks, no apps; what it is told, dropped."""

    def group_titles(self) -> Dict[str, str]:
        return {}

    def give_title(self, group: GroupId, title: str) -> None:
        pass

    def saved(self, group: GroupId) -> Dict[str, str]:
        return {}

    def save(self, group: GroupId, agent: str) -> None:
        pass

    def unsave(self, group: GroupId, agent: str) -> None:
        pass

    def tasks(self, group: GroupId) -> Dict[str, Any]:
        return {"tasks": [], "tasked": {}}

    def marks(self, group: GroupId) -> Dict[str, Dict[str, Any]]:
        return {}

    def touched(self, group: GroupId) -> List[str]:
        return []

    def place(self, asker: str, place: Optional[str], group: Optional[GroupId], *,
              subagent: bool = False) -> Optional[Dict[str, Any]]:
        return None

    def placed(self, asker: str, agent: str, group: GroupId, then: Any) -> Optional[Dict[str, Any]]:
        return None

    def app_agents(self) -> Dict[str, Dict[str, Any]]:
        return {}

    def runs_apps(self) -> bool:
        return False

    def apps(self) -> Dict[str, App]:
        return {}

    def app_instances(self, group: GroupId) -> List[AppInstance]:
        return []

    def start_app_agent(self, app: str, group: GroupId, cwd: str, harness: str, model: Optional[str],
                        name: Optional[str]) -> AppAgent:
        raise Refused(f"no app runs here to start {app}")

    def groups_changed(self, change: GroupChange) -> None:
        pass

    def agent_discarded(self, group: GroupId, agent: str) -> None:
        pass

    def routed(self, frm: str, op: str, args: Any) -> Any:
        raise Refused("this Lighthouse instance's platform is not running: it answers what another instance asks of it")

    def instances_changed(self) -> None:
        pass

    def agent_closed(self, group: GroupId, agent: str) -> None:
        pass


# ---------------------------------------------------------------- launch contributions

@dataclass
class ToolServer(Base):
    name: str
    url: str                                   # an MCP server; the agent layer adds the agent's token to its calls
    instead: str = ""                          # what an agent whose harness takes no MCP server is told instead: how
                                               # to reach the same tools another way (its shell's commands)


@dataclass
class Executor(Base):
    """Where an agent's machine tools go (DESIGN.md, "Step 23"): its executor app's tools -- commands, files, search,
    ports -- reached through one of its tool servers, as any app's tools are. Its harness runs none of its own: the
    agent layer starts it without them and translates its calls to these."""
    server: str                                # the tool server (Contributions' `tools`, by name) its calls go through
    prefix: str                                # what the executor's tools' names begin with there ("executor_")
    same_machine: bool = False                 # (11.10) the executor is on the machine the agent's run is on: its
                                               # harness's own tools would act on the same files and processes


@dataclass
class Hook(Base):
    when: str                                  # e.g. "pre_tool_use"; EDIT (below)
    url: str = ""                              # called with what the harness says of it (an edit's: below)
    command: str = ""                          # or run, what the harness says of it on its stdin (an edit's guard,
                                               # which may refuse the edit)


@dataclass
class PollerSpec(Base):
    name: str
    module: str                                # "package.module:Class", loaded as ag loads its plugins
    args: Dict[str, Any] = field(default_factory=new_dict)


@dataclass
class Contributions(Base):
    """What the application layer gives the agents it starts: its tools, its hooks, what their instructions say of it,
    its pollers for ag, and where their machine tools go."""
    tools: List[ToolServer] = field(default_factory=new_list)
    hooks: List[Hook] = field(default_factory=new_list)
    instructions: str = ""
    pollers: List[PollerSpec] = field(default_factory=new_list)
    executor: Optional[Executor] = None        # none: the harness runs its own machine tools
    skills: Dict[str, str] = field(default_factory=new_dict)    # folder name -> SKILL.md
    skill_instructions: Optional[str] = None   # launch instructions when skills are loaded, if different


# What the application gives each agent it starts (DESIGN.md, "Two layers", rule 3: the agent layer reaches the
# application only through what it is given, its contributions), asked of a provider the application hands in when it
# builds the agent side (`build(..., contributions=...)`) -- the runtime asks it as it launches an agent:
#
#     launch(session)           what the session's agent is given at launch (Contributions, above): the
#                               application's tool servers, what its harness runs before its own file edits (a Hook whose
#                               `when` is EDIT), and what its instructions say of them
#     listed(session, server)   when one of those tool servers last listed its tools (epoch seconds), else None: a
#                               terminal's first message waits for that, as its harness starts a turn without waiting for
#                               its servers, and keeps the tools a turn starts with to its end (sessions.py's
#                               `_first_message`)
#
# The runtime turns what it is given into its harness's own options (harness_kit's `mcp_args`, `instruction_args`,
# `edit_guard_args`; sessions.py's `contributed_args`). An EDIT hook given a `url` (and no `command`) is the agent layer's
# own guard (lighthouse/agents/execution/runtime/edit_guard.py), run before each of the harness's own file edits, as the harness gives
# them: it POSTs {"path": the file the edit would change} to the url, which answers {"deny": why} to refuse the edit (null,
# or anything else, lets it go) -- the harness's words for the refusal its own. A `command` is run instead, given what
# the harness says of the edit on its stdin. `session` is a row of the sessions the runtime keeps, as today's
# code has it ({session_id, started_as, group, harness, role, cwd, ...}), until stage 5. Standard library only.
#
#     NO_CONTRIBUTIONS          a provider that gives nothing: the agent side built with none



EDIT = "edit"           # a Hook's `when`: before each of the harness's own file edits, its `url` asked (module doc) or
                        # its `command` run, which may refuse the edit


class ContributionsProvider(Protocol):

    def launch(self, session: Dict[str, Any]) -> Contributions:
        """What the session's agent is given at launch (module doc)."""
        ...

    def listed(self, session: Dict[str, Any], server: ToolServer) -> Optional[float]:
        """When `server`, one `launch` gave the session, last listed its tools (epoch seconds); None: not yet."""
        ...


class _Nothing:
    """Gives no agent anything."""

    def launch(self, session: Dict[str, Any]) -> Contributions:
        return Contributions()

    def listed(self, session: Dict[str, Any], server: ToolServer) -> Optional[float]:
        return None


NO_CONTRIBUTIONS: ContributionsProvider = _Nothing()
