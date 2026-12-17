"""What the agent service uses of knowledge/ -- the part that knows what is, all of it derived from the log (DESIGN.md,
"Step 22: the agent layer by its parts"; "As built (22.4a)"): an in-process contract, typed, as a `Protocol`.

    Knowledge    who exists (the agents started here, as AgentAPI's sessions give them), the home at once and an agent
                 read alone, each agent's state now and the feed of its changes, what one asks the user, an agent's
                 events a page at a time and a group's, a call's parts, files and images, the read log, tasks

knowledge/part.py's Known is it (each call the module's own, looked up as it is made), the agent service's handlers
reach knowledge through it (service/handlers/parts.py's AgentParts' `knowledge`), and pyright holds it to this
(tests/test_types.py). What only knowledge's own objects carry -- a read's `given` (knowledge/agents/home.py's Given:
the state follower, the user's titles of groups, each coordinator agent's name after its scope), the agents kept
between reads (`known`: its Kept), the state follower (`follower`) -- is typed Any here: the agent service makes those
where it wires the parts (service/process.py's `build`) and hands them back. Nothing here reads anything: model/ and
the other contracts alone.
"""

import sqlite3
from typing import Any, Dict, List, Mapping, Optional, Protocol, Sequence, Set, Tuple

from lighthouse.agents.model.agent import GroupId, Listed
from lighthouse.agents.protocols.agent_api import AgentId, AgentNow, AppEvent, Change, EventPage
from lighthouse.agents.protocols.execution import Started


class Knowledge(Protocol):
    """What the agent service reads of knowledge (module doc)."""

    def sessions(self, registry: Optional[Started]) -> List[Listed]:
        """Every session started from the platform, newest first, as its table has it (the registry's `list`)."""
        ...

    def session(self, registry: Optional[Started], agent: AgentId) -> Listed:
        """The agent's session, as `sessions` lists it."""
        ...

    def session_of(self, listed: Listed, place: Optional[Mapping[str, Any]] = None,
                   not_kept: Optional[str] = None) -> Dict[str, Any]:
        """An agent as AgentAPI's `session` and `sessions` give it (the wire's, until step 20c's phase 5 types it): its
        row's fields under the table's names (Agent.session()), and -- the registry's, not the store's alone -- what the
        runtime holds of it now; `place`, where another Lighthouse instance runs it (instances.py's `places`)."""
        ...

    def has_conversation(self, group: GroupId, channel: str) -> bool:
        """Whether `group` holds a conversation of the agent `channel` (the store's home_reads.py `has_conversation`): a
        model call of it, or an event of its conversation. sqlite3.Error: the database could not be read."""
        ...

    def agents(self, registry: Optional[Started], known: Any, given: Any = ...) -> Dict[str, Any]:
        """Refused: the platform's database stayed locked (sqlite's OperationalError), the home not read now. (Read with
        no change of groups half made: the agent service's to wait for, organization's `settled`.)"""
        ...

    def home_records(self, registry: Optional[Started], group: GroupId, agents: Sequence[AgentId],
                     given: Any = ...) -> List[Dict[str, Any]]:
        """The records of those agents of the group, each with its session, as the home lists them (`actors`): read for
        them alone."""
        ...

    def agent_now(self, registry: Optional[Started], group: GroupId, agent: AgentId, given: Any = ...) -> AgentNow:
        """`agent_record`'s read, with the platform's sessions (none, where it runs none), as AgentAPI's AgentNow
        (records.py's `now_of_entry`: its state's version, context and recap with it): NotFound where the home lists no
        such agent of the group; Refused where its database could not be read."""
        ...

    def group_agents(self, group: GroupId, started: List[Listed], given: Any = ...) -> List[Dict[str, Any]]:
        """Every agent of `gatherer`, each as home() has it, with `started`'s sessions of it (sessions.py's `list`) --
        the group read alone; nothing is watched from it from now on (home()'s wakes stay as they were). [] for a group
        with no database yet but for its sessions started here. sqlite3.Error: its database could not be read."""
        ...

    def actors(self, group: GroupId, channels: Set[Any], started: List[Listed],
               given: Any = ...) -> List[Dict[str, Any]]:
        """The agents `channels` of `gatherer`, each as home() has it, with `started`'s sessions of them (sessions.py's
        `list`) -- read for them alone, so at a small part of its cost; nothing is watched from it from now on (home()'s
        wakes stay as they were). sqlite3.Error: the group's database could not be read."""
        ...

    def snapshot(self, started: List[Listed], given: Any = ...) -> Dict[str, Any]:
        """The agents' part of a page that stands alone: the home, of the sessions `started` (the runtime's table),
        every agent over time, and the last read's contents of each."""
        ...

    def events(self, group: GroupId, agent: str, after: int = ..., before: Optional[int] = ...,
               types: Optional[Sequence[str]] = ..., skip: Optional[Sequence[str]] = ..., limit: int = ...,
               preview: Optional[int] = ..., stored: bool = ..., reads_after: Optional[int] = ...,
               newest: Optional[Dict[str, int]] = ..., spans: bool = ..., uncut: Optional[Sequence[str]] = ...,
               tail: Optional[int] = ..., openings: bool = ..., digests: bool = ..., scoped: bool = ..., fresh: bool = ...) -> EventPage:
        """`page` of the group's database (store.py's: in the home's one database, every group's); a group with no
        database yet, an empty page."""
        ...

    def event_body(self, group: GroupId, agent: str, row: int, path: Sequence[Any]) -> Any:
        """`body`: NotFound as it says."""
        ...

    def turn_files(self, group: GroupId, agent: str, start: int, next: Optional[int] = ..., floor: int = ...,
                   late: Optional[int] = ..., cwd: str = ..., left_out: Optional[Sequence[int]] = ..., part: str = ...,
                   first: int = ..., last: Optional[int] = ..., index: Optional[int] = ...) -> Dict[str, Any]:
        """A turn's files, without their lines, and its commands, or the part of them `part` says
        (history/turn_files.py's)."""
        ...

    def turn_file(self, group: GroupId, agent: str, start: int, next: Optional[int] = ..., floor: int = ...,
                  late: Optional[int] = ..., cwd: str = ..., left_out: Optional[Sequence[int]] = ...,
                  path: str = ...) -> Dict[str, Any]:
        """One file of a turn's files, its sources each with its lines (history/turn_files.py's)."""
        ...

    def turn_counts(self, group: GroupId, agent: str, starts: Sequence[int], end: Optional[int] = ...,
                    left_out: Optional[Sequence[int]] = ...) -> Dict[str, Any]:
        """What each of a run of turns did, {counts: [{row, calls, replied}]} (history/turn_files.py's)."""
        ...

    def app_events(self, group: GroupId, types: Sequence[str], after: int = ..., agent: Optional[str] = ...,
                   agents: Optional[Sequence[str]] = ..., properties: Optional[Dict[str, str]] = ...,
                   limit: Optional[int] = ...) -> List[AppEvent]:
        """The group's database's events (store.py's: in the home's one database, every group's) of `types`, each with
        every property ag keeps beside it, its time as stored (AppEvent). A property `properties` names that the
        database keeps for no event: none."""
        ...

    def agent_history(self, group: GroupId, agent: str, first_row: int,
                      last_row: Optional[int] = ...) -> Dict[str, Any]:
        """data.history: the agent's own events from row `first_row` (to `last_row`), each clipped; to its newest."""
        ...

    def transcript(self, group: GroupId, channel: str, after: Optional[int] = ...,
                   before: Optional[int] = ...) -> Dict[str, Any]:
        """The channel's conversation as the transcript shows it: each event's row, type, time and `parts` (`parts`),
        oldest first, at most TRANSCRIPT_ITEMS of them -- those after row `after`, else the newest before row `before`
        (None: the newest of all). `earlier` says whether the channel has events before the first; reaching its newest,
        the items end with its pending events (row None): what the model answered that no call has stored yet."""
        ...

    def detail(self, group: GroupId, agent: str, llm: Optional[List[Dict[str, Any]]] = ...) -> Dict[str, Any]:
        """data.agent: its calls and reads, what is pending, its tasks, builds and checks, the group's model calls for
        it, the tokens it was sent by kind, what the user wrote as it worked."""
        ...

    def read(self, group: GroupId, read_id: int) -> Dict[str, Any]:
        """data.context: every item the read put in the context, in order, each one's text clipped."""
        ...

    def read_by_kind(self, group: GroupId, read_id: int) -> Dict[str, Any]:
        """data.read: what the read put in the context, by kind -- each group's and each name's tokens and items."""
        ...

    def stored_events(self, group: GroupId, rows: Sequence[Any]) -> List[Dict[str, Any]]:
        """The events `rows` as stored, each payload parsed: given each as a row, or a run of them as [first, last]
        (group.py's `stored`). Refused for none, or more than one request may pick."""
        ...

    def openings(self, conn: sqlite3.Connection, channel: str) -> List[int]:
        """The rows of the messages that open the agent's turns, oldest first: its user messages of the kinds OPENS, as
        stored (their `kind`) or as its harness's rules read their text -- not one written as a turn ran (MID_TURN), an
        answer to what it asked (ASK_REPLY), nor a subagent's report handed back. By the type's index where that reads
        fewer rows than the channel's (`_by_type`): a long session's every row is not read for its few messages."""
        ...

    def page(self, conn: sqlite3.Connection, channel: str, after: int = ..., before: Optional[int] = ...,
             types: Optional[Sequence[str]] = ..., skip: Optional[Sequence[str]] = ..., limit: int = ...,
             preview: Optional[int] = ..., stored: bool = ..., reads_after: Optional[int] = ...,
             newest: Optional[Dict[str, int]] = ..., spans: bool = ..., uncut: Optional[Sequence[str]] = ...,
             tail: Optional[int] = ..., openings: bool = ..., digests: bool = ...) -> Dict[str, Any]:
        """A page of the channel's events (module doc): those after row `after` and before row `before` (None: to the
        newest), of `types` alone (None: any) and none of `skip`, `limit` at most; a conversation's event its parts
        alone, or with its text and payload as stored too (`stored`). {events, first, next, more, newest, remade,
        withdrawn, reads, reads_next, reads_more}: `next` the cursor -- every event of the channel from `first` to it is
        in this page --, `more` whether events past `limit` come before `before`; `reads` the channel's model calls
        after `reads_after` (`reads`; None: none read). `newest`, `spans`, `uncut`, `tail`, `openings` and `digests`
        as history/events.py's `page` says."""
        ...

    def group_events(self, group: GroupId, agent: Optional[str] = ..., after: int = ..., limit: int = ...,
                     preview: int = ...) -> Dict[str, Any]:
        """{events: [{row_id, channel, type, tokens, at, text}], more} (module doc), or {"error"}."""
        ...

    def find(self, group: GroupId, query: str, agent: Optional[str] = ..., around: int = ...,
             limit: int = ...) -> Dict[str, Any]:
        """{hits: [{row_id, text, before, after}], more} (module doc): `text` the words around the first match, `before`
        and `after` whether its words go on before and after it; or {"error"}."""
        ...

    def picked(self, group: GroupId, picked_rows: Any) -> Dict[str, Any]:
        """{rows, events, agents}: the rows picked as [first, last] runs (`rows`, `runs`); the events of them that are
        an agent's, oldest first, whole -- {row_id, channel, type, tokens, at (seconds), parts (parts.py's `parts`,
        nothing clipped)}; and of each of their agents {cwd: its working directory, as its newest model call had it
        (None: not known), user_messages: the rows of all its user messages, oldest first}. Refused: none picked, no
        database, nothing stored yet, none of the rows an agent's of this database."""
        ...

    def event_parts(self, group: GroupId, row: int) -> Dict[str, Any]:
        """"""
        ...

    def image(self, group: GroupId, row_id: int, call_id: str) -> Optional[Tuple[Any, ...]]:
        """The image a call's result holds, as stored in event `row_id`: (media type, bytes), or None. Claude Code's
        {"type": "image", "source": {"media_type", "data"}}, or codex's input_image with a data URL."""
        ...

    def writers(self, directories: List[str], since: float) -> Dict[str, List[Dict[str, Any]]]:
        """The actors that changed a file under any of `directories` since `since` (seconds), by the file's path from
        its directory: [{gatherer, channel, at, how}], each actor's latest change, the latest first -- what each call
        said it changed, but a file in a temporary folder (step 39b2)."""
        ...

    def tasks(self, group: GroupId, agent: Optional[str] = ...) -> Dict[str, Any]:
        """{tasks, builds} (module doc)."""
        ...

    def state(self, follower: Any, agent: AgentId) -> AgentNow:
        """"""
        ...

    def changes(self, follower: Any, since: Optional[int] = ...) -> List[Change]:
        """"""
        ...

    def asking_of(self, group: GroupId, channel: str, cwd: Optional[str] = ...,
                  follower: Any = ...) -> Optional[Dict[str, Any]]:
        """What the agent waits on the user for now, as its hook recorded it -- what its turn waits on, or a question
        asked as it goes on; its turn over, the plan it proposed (lighthouse/agents/knowledge/state/step.py's `asking`) --
        as `ask_view` has it, None if nothing; `cwd`, where the session runs (no longer needed)."""
        ...

    def shown_ask(self, shown: Optional[Dict[str, Any]], harness: Optional[str],
                  now: Optional[float] = ...) -> Optional[Dict[str, Any]]:
        """A dialog the platform's terminal shows that no hook reported, shown SHOWN_SECONDS: a permission (some the
        harness asks of a person alone: Claude Code's auto mode, when its check gave no verdict), or a menu its harness
        shows as it starts, before its message box (`menu`: an update it offers, a folder to trust, a project's MCP
        server). What it asks, as its screen has it -- {id, kind "dialog", harness, at, title, said (its question),
        lines (what it shows), options, cursor (the option its cursor is on), menu, restarts (options its harness ends
        after, to update itself, and is started again)}. Answered by picking an option (sessions.py's `_pick`). None for
        none."""
        ...

    def senders(self, group: GroupId, asked: Mapping[str, Optional[str]]) -> Dict[str, Optional[Dict[str, Any]]]:
        """{channel: who its message is from, or None} of each agent's message `asked` names (the home's `asked`):
        another agent's, or a watch's news, as its delivery was recorded -- one delivered before step 22.4b, as its
        envelope says (knowledge/history/senders.py) -- None for the user's own (model/sender.py's Sender)."""
        ...


__all__ = ["Knowledge"]
