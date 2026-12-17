"""What the agent service uses of organization/ -- the part that says who belongs where: groups, scopes, roles, names,
reach (DESIGN.md, "Step 22: the agent layer by its parts"; "As built (22.4a)") -- and what organization is handed of
the others: in-process contracts, typed, as `Protocol`s.

    Organization   its operations: the changes of groups (`group_changes`: GroupChanges, for an application's side and
                   execution's Runtime), an agent started on its own, a coordinator agent's scope kept or dropped, the home's
                   groups and each channel's, the group a write runs under, a change of groups waited out (`settled`),
                   an agent's name kept, its records put in, the coordinator agents named after their scopes, the words
                   a coordinator agent's instructions are filled with, its role record; who reaches whom (`reacher`:
                   Reaching)
    GroupChanges   the changes of groups that read the application's records or carry them along (groups.py's Groups)
    Reaching       who reaches whom: the asker found, whom it reaches, the agent a reference names (reach.py's Reacher)
    Records        what the reacher is handed of knowledge: a group's agents as the home lists them, some of them, an
                   agent's latest turn (the agent service's service/listing.py Records)

organization/part.py's Organized is Organization (each call the module's own, looked up as it is made); its classes are
the others as they stand; pyright holds them to these (tests/test_types.py). A scope's reading (reach.py's Reach,
scopes.py's Scopes) is typed Any here: the agent service hands back what organization gave it. Nothing here does
anything: model/ and the other contracts alone.
"""

from typing import Any, Callable, ContextManager, Dict, Iterable, List, Optional, Protocol, Tuple

from lighthouse.agents.model.agent import Agent, GroupId, HarnessName, Listed
from lighthouse.agents.model.home_agent import HomeAgent, LatestTurn
from lighthouse.agents.model.ports import AppInstance, Application
from lighthouse.agents.model.scope import Scope
from lighthouse.agents.protocols.execution import Runtime, Started


class Records(Protocol):
    """What the reacher reads of agents, from knowledge: a group's agents as the home lists them, some of them, an
    agent's latest turn (handed to it where the agent layer is wired: service/listing.py's Records)."""

    def group(self, group: GroupId, rows: List[Listed]) -> List[HomeAgent]:
        ...

    def of(self, group: GroupId, channels: Iterable[str], rows: List[Listed]) -> List[HomeAgent]:
        ...

    def latest(self, group: GroupId, channel: str, cwd: Optional[str]) -> LatestTurn:
        ...

    def starts(self, group: GroupId) -> Dict[str, Dict[str, Any]]:
        """Who started each agent of the group that an agent started: {channel: its `started_by` record's payload --
        {by, subagent, stay}} (step 26)."""
        ...


class GroupChanges(Protocol):
    """The changes of groups (groups.py's Groups): each made whole to a reader of the home, the application told."""

    def actors(self, group: GroupId, channels: Iterable[str] = ()) -> List[str]:
        """The items a change of `channels` takes: the actors named, the rest of each one's task, its apps."""
        ...

    def apps(self, group: GroupId, items: Iterable[str]) -> List[AppInstance]:
        """The app instances that go with `items`."""
        ...

    def plan(self, group: GroupId, to: str, channels: Iterable[str] = ()) -> Dict[str, Any]:
        """What a move would do, nothing done."""
        ...

    def move(self, group: GroupId, to: str, channels: Iterable[str] = ()) -> Dict[str, Any]:
        """The actors moved: a `group` record in each one's channel, the agent layer's rows following."""
        ...

    def split(self, group: GroupId, channels: Iterable[str], title: str, settings: bool = False) -> Dict[str, Any]:
        """Actors made a group of their own, named after `title`."""
        ...

    def make(self, title: str) -> Dict[str, Any]:
        """A new group, named after `title`."""
        ...

    def merge_plan(self, group: GroupId, to: str) -> Dict[str, Any]:
        """What a merge would do, nothing done."""
        ...

    def merge(self, group: GroupId, to: str) -> Dict[str, Any]:
        """Every actor of `group` moved into `to`, the group gone from the list."""
        ...

    def alone(self, group: GroupId, channel: str) -> Dict[str, Any]:
        """An actor taken out of every group: on its own."""
        ...


class Reaching(Protocol):
    """Who reaches whom (reach.py's Reacher), of the agents `started` lists and what `records` reads of them."""

    @property
    def started(self) -> Started:
        ...

    @property
    def records(self) -> Records:
        ...

    def saved(self, group: GroupId) -> Dict[str, Any]:
        """{channel: when saved} of the group's actors: the application's."""
        ...

    def scopes(self, rows: Optional[List[Listed]] = None) -> Any:
        """Every coordinator agent's scope (scopes.py's Scopes), each agent's group as the log has it now."""
        ...

    def asker(self, actor: str) -> Tuple[str, HomeAgent, List[HomeAgent]]:
        """(its group, the asker as an agent, its group's agents)."""
        ...

    def is_coordinator(self, a: Optional[HomeAgent]) -> bool:
        ...

    def find(self, group: GroupId, ref: str, agents: List[HomeAgent]) -> Optional[HomeAgent]:
        """The agent `ref` names among `agents`."""
        ...

    def reach(self, actor: str) -> Any:
        """What the actor reaches (reach.py's Reach)."""
        ...

    def agent_of(self, row: Agent, rows: List[Listed], among: Optional[List[HomeAgent]] = None) -> HomeAgent:
        """An agent started here as the home lists it."""
        ...

    def target(self, sc: Any, ref: str) -> HomeAgent:
        """The agent `ref` names for the asker: one it reaches, or a coordinator agent over it."""
        ...

    def sender(self, sc: Any) -> Dict[str, Any]:
        """Who a message of the asker's is from, as its envelope says it."""
        ...

    def nearest(self, sc: Any, with_: List[str]) -> HomeAgent:
        """The coordinator agent of the smallest scope over the asker and the actors `with_` names."""
        ...

    def locate(self, sc: Any, ref: str) -> Tuple[str, Optional[str], Optional[str]]:
        """(its channel, its group, the id it was started under) of the actor `ref` names, in any group."""
        ...


class Organization(Protocol):
    """What the agent service does with organization (module doc)."""

    def group_changes(self, application: Application, runtime: Runtime) -> GroupChanges:
        """The changes of groups, with the application's side and execution's facts handed in."""
        ...

    def reacher(self, started: Started, application: Application, records: Records) -> Reaching:
        """Who reaches whom, of the agents `started` lists and the records knowledge reads."""
        ...

    def start_alone(self, started: Started, group: GroupId, cwd: str, harness: HarnessName,
                    permission_mode: str = ..., model: Optional[str] = ...) -> Agent:
        """A new actor on its own from its start: made by `started`, its `group` record in before its first call."""
        ...

    def put_scope(self, agent: str, scope: Scope) -> bool:
        """A coordinator agent's scope from now on, whole -> whether it differs from the one it had."""
        ...

    def drop_scope(self, agent: str) -> bool:
        """The agent's scope gone (a coordinator agent no more) -> whether it had one."""
        ...

    def group_names(self, every: bool = ...) -> List[str]:
        """The home's groups, by name (but those merged into another, unless `every`)."""
        ...

    def now(self, records: bool = False) -> Dict[str, Optional[str]]:
        """{channel: its group}, as the log's `group` records say now; `records`: those alone, without the guess for a
        log with none (step 43, I6: what an agent's row is read by)."""
        ...

    def runs_under(self, group: GroupId) -> str:
        """The group a write of `group`'s runs under (an agent on its own's: the group it left)."""
        ...

    def insert(self, group: GroupId, events: List[Dict[str, Any]]) -> List[Optional[int]]:
        """Organization's records (`group`, `role`) put in, waited for, under the group a write of `group`'s runs
        under -> each one's row; RuntimeError, in the log's writer's words, where it did not take them."""
        ...

    def settled(self, seconds: Optional[float] = None) -> ContextManager[None]:
        """No change of groups made while in it: one being made waited for first (a read of the home)."""
        ...

    def clean_name(self, name: Optional[str]) -> str:
        """A name as it is kept: one line, its spaces single, at most its length."""
        ...

    def record_name(self, group: GroupId, channel: str, name: str) -> None:
        """The reader's name for the actor, a `name` record in its channel; names.py's NamingError where not."""
        ...

    def scope_names(self, rows: Iterable[Agent], titles: Dict[str, str]) -> Dict[str, str]:
        """{agent id: its name after its scope} of the coordinator agents among `rows`."""
        ...

    def told(self, group: GroupId, channel: Optional[str] = ...) -> Dict[str, str]:
        """The words a coordinator agent's instructions are filled with: {placeholder: its words}."""
        ...

    def role(self, row: Agent, scopes: Callable[[], Any], titles: Callable[[], Dict[str, str]]) -> Dict[str, Any]:
        """The role record a coordinator agent's channel should hold now."""
        ...

    def role_recorded(self, group: GroupId, channel: str) -> Optional[Dict[str, Any]]:
        """The latest role record the channel holds; None for none."""
        ...

    def role_ordinary(self, row: Agent) -> Dict[str, Any]:
        """The role record of an agent that is a coordinator agent no more."""
        ...


__all__ = ["GroupChanges", "Organization", "Reaching", "Records"]
