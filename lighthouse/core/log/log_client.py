"""log 2.1's clients and types: GENERATED from lighthouse/core/log/log.json by `python -m
lighthouse.utils.rpc.generate` -- not edited by hand (`--check`, and its test, fail when it is stale).

    Handlers         what a server of it implements (a Protocol): each op a method, its arguments by name
    Client           its ops over client.py's Client (`connect(path, **options)`); AsyncClient over aio.py's
                     (`aconnect(path, **options)`, connected on its first call)
    ERRORS           its own errors' classes, by kind (rpc's own are rpc's)
"""

from typing import Any, Dict, Iterator, List, Optional, Protocol, Sequence, Type, Union, cast

try:
    from typing_extensions import NotRequired, TypedDict
except ImportError:                                  # (the standard library's, where it is not there)
    from typing import NotRequired, TypedDict

from lighthouse.utils import rpc
from lighthouse.utils.rpc import aio

INTERFACE = "log"
VERSION = "2.1"

#: A JSON number as it came, whole or not (json.dumps writes each as it is: 0 is not 0.0)
Number = Union[int, float]


class PropertyDecl(TypedDict):
    """a property an event type declares"""
    name: str
    required: NotRequired[bool]
    identifies: NotRequired[bool]
    """its values and the event's id identify a stored event"""


class EventTypeDecl(TypedDict):
    """an event type, as a writer declares it"""
    name: str
    properties: NotRequired[Optional[List[PropertyDecl]]]


class Opened(TypedDict):
    """what `open` did"""
    created: bool
    """the file was made by this service (said once)"""


class Declared(TypedDict):
    """the types declared"""
    types: Dict[str, int]
    """each type's id, by name"""
    new: List[str]
    """the properties added: a column of events (and of each table of `also`) each"""


class Inserted(TypedDict):
    """the events stored"""
    rows: List[Optional[int]]
    """each event's row, in the order given; null: stored already (or revived)"""
    kept: List[int]
    """the rows of events withdrawn before and sent again: revived"""


class Withdrawn(TypedDict):
    """how many events were withdrawn now (not already)"""
    withdrawn: int


class Counted(TypedDict):
    """how many events took the provider's count"""
    events: int


class Body(TypedDict):
    """one stored event, whole"""
    row: int
    type: str
    event_id: Optional[str]
    payload_json: str
    text: Optional[str]
    tokens: Optional[int]
    inserted_at: str
    properties: Dict[str, Any]
    """its properties that have a value"""


class Rows(TypedDict):
    """a page of rows, oldest first (each as `body` gives it, less payload_json)"""
    rows: List[Dict[str, Any]]


class Change(TypedDict):
    """what one commit wrote, told to every follower after it committed: `kind` "rows" (stored: `row` the last, `first`,
    `count`, their `properties`), "revived" and "withdrawn" (`rows`, `properties`), "counts" (`events`, `properties`),
    "types" (`types`, `new`: the properties added); `tag` the writer's own words (`{"gatherer": group}`), `db` the
    database"""
    kind: str
    db: str
    tag: NotRequired[Dict[str, Any]]


class SyncAck(TypedDict):
    """(no words yet)"""
    through: int


class SyncEntry(TypedDict):
    """(no words yet)"""
    position: int
    instance: str
    sequence: int
    row: int


class SyncPage(TypedDict):
    """(no words yet)"""
    entries: List[SyncEntry]


ERRORS: Dict[str, Type[rpc.Error]] = {}


class Handlers(Protocol):
    """What a server of log implements: each op, its arguments by name."""

    def open(self, db: str, create: bool = False) -> Opened:
        """The database's events side made or brought up to date (its tables, its index); with `create`, the file made
        where there is none -- else refused, "no database <path>"."""
        ...

    def declare(self, db: str, types: Sequence[Any], add: Sequence[Any] = (), also: Sequence[Any] = (), tag: Any = {}
                ) -> Declared:
        """Event types declared, in one transaction: each new property a column of events and of each table of `also`
        (the context side's tables that carry properties), the identity's index made again. `add`: properties given a
        column of their own, whatever type declares them."""
        ...

    def insert(self, db: str, events: Sequence[Any], tag: Any = {}, add_types: bool = False, given: Sequence[Any] = (),
               bulk: bool = False, create: bool = False) -> Inserted:
        """Events stored, in order, all or none (one refused, none is stored): each {"type_id" | "type", "id"?,
        "payload_json" | "payload", "text"?, "tokens"?, "properties"?, "at"?, "stored"?} -- unless stored already (the
        identity rule: its id and identifying properties), when one withdrawn is revived; `stored`: one its writer found
        stored (no payload sent: revived alone); `tokens` the writer's count (none: a rough one); `at` when it happened
        (now by default). `add_types`: a type not declared is, with the properties its events carry, and a property an
        event carries is declared on its type (all optional) but those of `given`, the request's own for all its events.
        `bulk`: a history loaded at once, nothing revived (duplicates skipped)."""
        ...

    def withdraw(self, db: str, rows: Sequence[Any], read_id: Any = None, properties: Any = {}, tag: Any = {}
                 ) -> Withdrawn:
        """Stored events withdrawn (the harness took them back): those not withdrawn already."""
        ...

    def counts(self, db: str, counts: Dict[str, Any], properties: Any = {}, tag: Any = {}) -> Counted:
        """The provider's counts of events' sizes recorded ({event id: tokens}, of the events with those properties),
        each marked counted."""
        ...

    def body(self, db: str, row: Any) -> Body:
        """One stored event, whole, by its row."""
        ...

    def query(self, db: str, after: Any = 0, types: Any = None, match: Any = None, limit: Any = 500,
              withdrawn: bool = False) -> Rows:
        """Raw paging: the rows after `after`, of those types (names), with those property values, oldest first, at most
        `limit` (5,000 at most); the withdrawn left out unless asked."""
        ...

    def follow(self) -> Iterator[Change]:
        """What is written, as it commits: a Change an item, each after its commit, until the follower hangs up -- or
        falls too far behind (10,000 changes), when the feed ends and it follows again, reading what it missed."""
        ...

    def stats(self) -> Dict[str, Any]:
        """The service's counts since it started: commits, requests, events, the largest batch, the longest wait for the
        write lock, its slow waits and failures, follows; its databases, its followers, how long it has run."""
        ...

    def sync_events(self, db: str, instance: str, first: int, events: Sequence[Any]) -> SyncAck:
        """Commit consecutive owner events with stable instance and sequence identifiers. Types must already be
        declared. A replay returns the same acknowledgment."""
        ...

    def synced_events(self, db: str, after: int = 0, limit: int = 256) -> SyncPage:
        """Owner-uploaded events in server acceptance order. Resume after the last position returned. Legacy inserts use
        the existing query feed."""
        ...


class Client:
    """log's ops, typed, over rpc.Client."""

    def __init__(self, link: rpc.Client) -> None:
        self.rpc = link

    def open(self, db: str, create: bool = False, *, timeout: Optional[float] = None) -> Opened:
        """The database's events side made or brought up to date (its tables, its index); with `create`, the file made
        where there is none -- else refused, "no database <path>"."""
        return cast(Opened, self.rpc.call("open", {"db": db, "create": create}, timeout=timeout))

    def declare(self, db: str, types: Sequence[Any], add: Sequence[Any] = (), also: Sequence[Any] = (), tag: Any = {},
                *, timeout: Optional[float] = None) -> Declared:
        """Event types declared, in one transaction: each new property a column of events and of each table of `also`
        (the context side's tables that carry properties), the identity's index made again. `add`: properties given a
        column of their own, whatever type declares them."""
        return cast(Declared, self.rpc.call("declare", {"db": db, "types": types, "add": add, "also": also, "tag": tag},
                                                       timeout=timeout))

    def insert(self, db: str, events: Sequence[Any], tag: Any = {}, add_types: bool = False, given: Sequence[Any] = (),
               bulk: bool = False, create: bool = False, *, timeout: Optional[float] = None) -> Inserted:
        """Events stored, in order, all or none (one refused, none is stored): each {"type_id" | "type", "id"?,
        "payload_json" | "payload", "text"?, "tokens"?, "properties"?, "at"?, "stored"?} -- unless stored already (the
        identity rule: its id and identifying properties), when one withdrawn is revived; `stored`: one its writer found
        stored (no payload sent: revived alone); `tokens` the writer's count (none: a rough one); `at` when it happened
        (now by default). `add_types`: a type not declared is, with the properties its events carry, and a property an
        event carries is declared on its type (all optional) but those of `given`, the request's own for all its events.
        `bulk`: a history loaded at once, nothing revived (duplicates skipped)."""
        return cast(Inserted, self.rpc.call("insert", {"db": db, "events": events, "tag": tag, "add_types": add_types, "given": given, "bulk": bulk, "create": create},
                                                      timeout=timeout))

    def withdraw(self, db: str, rows: Sequence[Any], read_id: Any = None, properties: Any = {}, tag: Any = {}, *,
                 timeout: Optional[float] = None) -> Withdrawn:
        """Stored events withdrawn (the harness took them back): those not withdrawn already."""
        return cast(Withdrawn, self.rpc.call("withdraw", {"db": db, "rows": rows, "read_id": read_id, "properties": properties, "tag": tag},
                                                         timeout=timeout))

    def counts(self, db: str, counts: Dict[str, Any], properties: Any = {}, tag: Any = {}, *,
               timeout: Optional[float] = None) -> Counted:
        """The provider's counts of events' sizes recorded ({event id: tokens}, of the events with those properties),
        each marked counted."""
        return cast(Counted, self.rpc.call("counts", {"db": db, "counts": counts, "properties": properties, "tag": tag},
                                                     timeout=timeout))

    def body(self, db: str, row: Any, *, timeout: Optional[float] = None) -> Body:
        """One stored event, whole, by its row."""
        return cast(Body, self.rpc.call("body", {"db": db, "row": row}, timeout=timeout))

    def query(self, db: str, after: Any = 0, types: Any = None, match: Any = None, limit: Any = 500,
              withdrawn: bool = False, *, timeout: Optional[float] = None) -> Rows:
        """Raw paging: the rows after `after`, of those types (names), with those property values, oldest first, at most
        `limit` (5,000 at most); the withdrawn left out unless asked."""
        return cast(Rows, self.rpc.call("query", {"db": db, "after": after, "types": types, "match": match, "limit": limit, "withdrawn": withdrawn},
                                                 timeout=timeout))

    def follow(self, *, timeout: Optional[float] = None) -> rpc.Feed[Change]:
        """What is written, as it commits: a Change an item, each after its commit, until the follower hangs up -- or
        falls too far behind (10,000 changes), when the feed ends and it follows again, reading what it missed."""
        return self.rpc.feed("follow", {}, timeout=timeout)

    def stats(self, *, timeout: Optional[float] = None) -> Dict[str, Any]:
        """The service's counts since it started: commits, requests, events, the largest batch, the longest wait for the
        write lock, its slow waits and failures, follows; its databases, its followers, how long it has run."""
        return cast(Dict[str, Any], self.rpc.call("stats", {}, timeout=timeout))

    def sync_events(self, db: str, instance: str, first: int, events: Sequence[Any], *, timeout: Optional[float] = None
                    ) -> SyncAck:
        """Commit consecutive owner events with stable instance and sequence identifiers. Types must already be
        declared. A replay returns the same acknowledgment."""
        return cast(SyncAck, self.rpc.call("sync_events", {"db": db, "instance": instance, "first": first, "events": events},
                                                          timeout=timeout))

    def synced_events(self, db: str, after: int = 0, limit: int = 256, *, timeout: Optional[float] = None) -> SyncPage:
        """Owner-uploaded events in server acceptance order. Resume after the last position returned. Legacy inserts use
        the existing query feed."""
        return cast(SyncPage, self.rpc.call("synced_events", {"db": db, "after": after, "limit": limit}, timeout=timeout
                                                             ))


class AsyncClient:
    """log's ops, typed, over aio.AsyncClient (connected on its first call)."""

    def __init__(self, link: aio.AsyncClient) -> None:
        self.rpc = link

    async def open(self, db: str, create: bool = False, *, timeout: Optional[float] = None) -> Opened:
        """The database's events side made or brought up to date (its tables, its index); with `create`, the file made
        where there is none -- else refused, "no database <path>"."""
        return cast(Opened, await self.rpc.call("open", {"db": db, "create": create}, timeout=timeout))

    async def declare(self, db: str, types: Sequence[Any], add: Sequence[Any] = (), also: Sequence[Any] = (),
                      tag: Any = {}, *, timeout: Optional[float] = None) -> Declared:
        """Event types declared, in one transaction: each new property a column of events and of each table of `also`
        (the context side's tables that carry properties), the identity's index made again. `add`: properties given a
        column of their own, whatever type declares them."""
        return cast(Declared, await self.rpc.call("declare", {"db": db, "types": types, "add": add, "also": also, "tag": tag},
                                                             timeout=timeout))

    async def insert(self, db: str, events: Sequence[Any], tag: Any = {}, add_types: bool = False,
                     given: Sequence[Any] = (), bulk: bool = False, create: bool = False, *,
                     timeout: Optional[float] = None) -> Inserted:
        """Events stored, in order, all or none (one refused, none is stored): each {"type_id" | "type", "id"?,
        "payload_json" | "payload", "text"?, "tokens"?, "properties"?, "at"?, "stored"?} -- unless stored already (the
        identity rule: its id and identifying properties), when one withdrawn is revived; `stored`: one its writer found
        stored (no payload sent: revived alone); `tokens` the writer's count (none: a rough one); `at` when it happened
        (now by default). `add_types`: a type not declared is, with the properties its events carry, and a property an
        event carries is declared on its type (all optional) but those of `given`, the request's own for all its events.
        `bulk`: a history loaded at once, nothing revived (duplicates skipped)."""
        return cast(Inserted, await self.rpc.call("insert", {"db": db, "events": events, "tag": tag, "add_types": add_types, "given": given, "bulk": bulk, "create": create},
                                                            timeout=timeout))

    async def withdraw(self, db: str, rows: Sequence[Any], read_id: Any = None, properties: Any = {}, tag: Any = {}, *,
                       timeout: Optional[float] = None) -> Withdrawn:
        """Stored events withdrawn (the harness took them back): those not withdrawn already."""
        return cast(Withdrawn, await self.rpc.call("withdraw", {"db": db, "rows": rows, "read_id": read_id, "properties": properties, "tag": tag},
                                                               timeout=timeout))

    async def counts(self, db: str, counts: Dict[str, Any], properties: Any = {}, tag: Any = {}, *,
                     timeout: Optional[float] = None) -> Counted:
        """The provider's counts of events' sizes recorded ({event id: tokens}, of the events with those properties),
        each marked counted."""
        return cast(Counted, await self.rpc.call("counts", {"db": db, "counts": counts, "properties": properties, "tag": tag},
                                                           timeout=timeout))

    async def body(self, db: str, row: Any, *, timeout: Optional[float] = None) -> Body:
        """One stored event, whole, by its row."""
        return cast(Body, await self.rpc.call("body", {"db": db, "row": row}, timeout=timeout))

    async def query(self, db: str, after: Any = 0, types: Any = None, match: Any = None, limit: Any = 500,
                    withdrawn: bool = False, *, timeout: Optional[float] = None) -> Rows:
        """Raw paging: the rows after `after`, of those types (names), with those property values, oldest first, at most
        `limit` (5,000 at most); the withdrawn left out unless asked."""
        return cast(Rows, await self.rpc.call("query", {"db": db, "after": after, "types": types, "match": match, "limit": limit, "withdrawn": withdrawn},
                                                       timeout=timeout))

    async def follow(self, *, timeout: Optional[float] = None) -> aio.AsyncFeed:
        """What is written, as it commits: a Change an item, each after its commit, until the follower hangs up -- or
        falls too far behind (10,000 changes), when the feed ends and it follows again, reading what it missed."""
        return await self.rpc.feed("follow", {}, timeout=timeout)

    async def stats(self, *, timeout: Optional[float] = None) -> Dict[str, Any]:
        """The service's counts since it started: commits, requests, events, the largest batch, the longest wait for the
        write lock, its slow waits and failures, follows; its databases, its followers, how long it has run."""
        return cast(Dict[str, Any], await self.rpc.call("stats", {}, timeout=timeout))

    async def sync_events(self, db: str, instance: str, first: int, events: Sequence[Any], *,
                          timeout: Optional[float] = None) -> SyncAck:
        """Commit consecutive owner events with stable instance and sequence identifiers. Types must already be
        declared. A replay returns the same acknowledgment."""
        return cast(SyncAck, await self.rpc.call("sync_events", {"db": db, "instance": instance, "first": first, "events": events},
                                                                timeout=timeout))

    async def synced_events(self, db: str, after: int = 0, limit: int = 256, *, timeout: Optional[float] = None
                            ) -> SyncPage:
        """Owner-uploaded events in server acceptance order. Resume after the last position returned. Legacy inserts use
        the existing query feed."""
        return cast(SyncPage, await self.rpc.call("synced_events", {"db": db, "after": after, "limit": limit},
                                                                   timeout=timeout))


def connect(path: str, **options: Any) -> Client:
    """A Client of the log server at `path`, connected (client.py's options)."""
    return Client(rpc.connect(path, interface=INTERFACE, version=VERSION, errors=ERRORS, **options))


def aconnect(path: str, **options: Any) -> AsyncClient:
    """An AsyncClient of the log server at `path`, connected on its first call (aio.py's options)."""
    return AsyncClient(aio.AsyncClient(path, interface=INTERFACE, version=VERSION, errors=ERRORS, **options))
