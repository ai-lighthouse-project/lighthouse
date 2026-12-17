"""The context side's half of `lighthouse.agents.context.interface.GroupStore` (GathererStore, the contract's name): one
group's open database, as a policy is given it -- the shared tables' operations (events.py, properties.py, reads.py),
bound to the group, and the sqlite3 connection's own methods for the tables the policy keeps itself.

    Store(conn, group, path)         over an open connection (the manager's)
    Store(..., quiet=True)           over a database read only (overlay.py): its writes are told to no one
    StoreGroups().open(group)        a new connection, for a background job; closed after

The store keeps the contract's names: `gatherer`, the group it is of.
"""

import sqlite3
from typing import Any, Dict, Iterable, List, Optional

from lighthouse.agents.context.interface import EventType, Tokenizer
from lighthouse.agents.context.interface.store import Row, Gatherers, GathererStore

from . import connection, events, reads
from . import properties as types_store
from ..feed import changed as notify
from .measurements import Measurements
from .paths import home, log_db


class Store(GathererStore):
    def __init__(self, conn: sqlite3.Connection, group: str, path: str = "", owned: bool = False,
                 quiet: bool = False):
        self.conn, self.gatherer, self.path = conn, group, path or log_db()   # where its events are: what a policy names
        if not path and hasattr(conn, "outbox"):
            from .owner import folder
            self.path = str(folder(home()) / "current" / "log.db")
        self._identifying: Optional[set[str]] = None  # query planning hint from the types this policy read
        self.owned = owned                                  # close() closes the connection
        self.quiet = quiet                                  # changed() tells no one

    # the shared tables
    def event_types(self) -> List[EventType]:
        types = types_store.event_types(self.conn)
        self._identifying = {p.name for t in types for p in t.properties if p.identifies}
        return types

    def rows(self, after_row: int = 0, type_ids: Optional[Iterable[int]] = None, *,
             match: Optional[Dict[str, Any]] = None, differ: Optional[Dict[str, Any]] = None,
             unset_matches: bool = True) -> List[Row]:
        return events.rows(self.conn, after_row, type_ids, match=match, differ=differ,
                           unset_matches=unset_matches, identifying=self._identifying)

    def make_item(self, item: Any, tokenizer: Tokenizer, *, properties: Optional[Dict[str, Any]] = None,
                  name: Optional[str] = None, source: Optional[str] = None) -> int:
        return reads.make_item(self.conn, item, tokenizer, properties=properties, name=name, source=source)

    def made_items(self, made_ids) -> dict:
        return reads.made_items(self.conn, made_ids)

    def last_read(self, properties: Optional[Dict[str, Any]] = None) -> Optional[dict]:
        return Measurements(home()).last_read(lambda: reads.last_read(self.conn, properties))

    def high_water(self) -> int:
        return events.high_water(self.conn)

    def rows_page(self, type_ids: Optional[Iterable[int]] = None, *, after_row: int = 0,
                  before_row: Optional[int] = None, differ: Optional[Dict[str, Any]] = None, limit: int = 200,
                  newest_first: bool = False) -> List[Row]:
        return events.rows(self.conn, after_row, type_ids, differ=differ, identifying=self._identifying,
                           before_row=before_row, limit=limit, newest_first=newest_first)

    def withdrawals(self):
        return events.withdrawals(self.conn)

    def held(self, type_ids, upto):
        return events.held(self.conn, type_ids, upto)

    def changed(self, what: str, properties: Optional[Dict[str, Any]] = None, row: Optional[int] = None) -> None:
        if not self.quiet:
            notify(self.gatherer, what, properties, row)

    # the policy's own tables: the connection's methods
    def __getattr__(self, name: str):
        return getattr(self.conn, name)

    def __enter__(self):
        self.conn.__enter__()
        return self

    def __exit__(self, *exc):
        return self.conn.__exit__(*exc)

    def close(self) -> None:
        if self.owned:
            self.conn.close()


class StoreGroups(Gatherers):
    def open(self, gatherer_id: str) -> Store:
        return Store(connection.connect(gatherer_id), gatherer_id, owned=True)
