"""Writes by group: what the platform (apps' events and its records, after its capability check) and the agent layer
(its records, the runtime's facts, the platform's actions: lighthouse/core/log/writer.py) put in a group's log -- to the
home's log service (service.py), the group's database where core's home says (`log_db`). The types declared first,
once a process for each database; an event's type declared where it is not, and the properties it carries declared
on it (the service's `add_types`: the rule the agent layer's `events_of` had). A group with no database yet (before
its first agent's first call) is NoLog; a write the service could not be reached for says LOG_DOWN (the platform holds
it and tries again, the agent layer's writer tries again).

With no log service for the home (a test's platform with its agent layer in its own process; an agent layer with
none), written here by the log's own code (store.py), the doorbell rung after (doorbell.py), as `follow` would tell.
Standard library and lighthouse.core alone.

    Writes(home)          .insert(group, events, properties, types, tag) -> rows   (NoLog, NotWritten, ValueError)
                          .has_log(group), .one_log(), .make_log() (step 35: the home's log made where it is not)
    plain_type(t)         an event type as plain data: {"name", "properties": [{"name", "required", "identifies"}]}
"""

import json
import os
import sqlite3
import threading
from typing import Any, Dict, List, Optional, Sequence

from lighthouse.core import home as homes
from lighthouse.core.clients import log as log_client
from lighthouse.core.db import write_gate

NO_LOG = "no database for gatherer"
LOG_DOWN = "the log service does not answer"     # what a write it could not reach says: held and tried again (app_host)


class NoLog(LookupError):
    """The group has no log yet: its first agent's first event makes it."""


class NotWritten(RuntimeError):
    """The log refused the write, or the log service could not be reached: in its own words."""


def plain_type(t: Any) -> dict:
    if isinstance(t, dict):
        return t
    return {"name": t.name, "properties": [{"name": p.name, "required": bool(p.required),
                                            "identifies": bool(p.identifies)} for p in t.properties]}


class Writes:
    def __init__(self, home: str, service: Optional[bool] = None):
        """`home`: Lighthouse's; `service`: whether the home runs a log service to write through -- True: always (one down
        is LOG_DOWN, never written here), False: never, None: where its socket is."""
        self.home, self.service = home, service
        self.declared: Dict[str, set] = {}          # database -> the types declared there by this process (as JSON)
        self.lock = threading.Lock()

    def one_log(self) -> bool:
        """Whether the home has its log (core's home `log_db`): every group's."""
        return os.path.isfile(homes.log_db(self.home))

    def has_log(self, group: str) -> bool:
        return os.path.exists(homes.log_db(self.home, group))

    def make_log(self) -> bool:
        """The home's log (core's home `log_db`) made where it is not yet -- by the log service where the home runs one
        (its `open`, `create`), else here, its schema made -- so a group's first record can be put in before any
        agent's first call (step 35: a new home's start group, an actor on its own run under it) -> whether it was
        made now."""
        db = homes.log_db(self.home)
        if os.path.isfile(db):
            return False
        path = self.socket()
        if path is not None:
            log_client.shared(path).call("open", db=db, create=True)
            return True
        os.makedirs(os.path.dirname(db), exist_ok=True)
        from lighthouse.core.log import schema
        conn = sqlite3.connect(db, timeout=8, isolation_level=None)
        try:
            conn.execute("PRAGMA busy_timeout=8000")
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("BEGIN IMMEDIATE")
            schema.create(conn)
            conn.execute("COMMIT")
        finally:
            conn.close()
        return True

    def socket(self) -> Optional[str]:
        path = homes.log_socket(self.home)
        if self.service is True or (self.service is None and os.path.exists(path)):
            return path
        data = homes.data(self.home)
        if (homes.is_instance(self.home) or homes.is_server(data)
                or os.path.lexists(os.path.join(data, write_gate.FILE))):
            # A managed server or replica must use its service even between
            # listeners. A local SQLite fallback would bypass write authority.
            return path
        return None

    def insert(self, group: str, events: Sequence[Dict[str, Any]], properties: Optional[Dict[str, Any]] = None,
               types: Sequence[Any] = (), tag: Optional[Dict[str, Any]] = None,
               db: Optional[str] = None) -> List[Optional[int]]:
        """The events put in `group`'s log, each with `properties` beside its own (the call's win), `types` declared
        first -> each event's row (None: stored already)."""
        db = db or homes.log_db(self.home, group)
        if not os.path.exists(db):
            raise NoLog(f"{NO_LOG} {group}")
        given = dict(properties or {})
        evs = []
        for e in events:
            if not isinstance(e, dict) or not isinstance(e.get("type"), str) or not e["type"] or "payload" not in e:
                raise ValueError(f"not an event: {str(e)[:120]}")
            own = e.get("properties") if isinstance(e.get("properties"), dict) else {}
            evs.append({"type": e["type"], "id": e.get("id") or None, "payload": e["payload"],
                        **({"text": e["text"]} if isinstance(e.get("text"), str) else {}),
                        **({"tokens": e["tokens"]} if isinstance(e.get("tokens"), int) else {}),
                        "properties": {k: v for k, v in {**own, **given}.items() if v is not None}})
        try:
            json.dumps(evs)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"not JSON: {exc}") from None
        plain = [plain_type(t) for t in types]
        path = self.socket()
        if path is None:
            return self._here(db, (tag or {}).get("gatherer") or group, evs, plain, set(given))
        client = log_client.shared(path)
        try:
            with self.lock:
                done = self.declared.setdefault(db, set())
                todo = [t for t in plain if json.dumps(t, sort_keys=True) not in done]
            if todo:
                client.call("declare", db=db, types=todo, tag=tag or {"gatherer": group})
                with self.lock:
                    done.update(json.dumps(t, sort_keys=True) for t in todo)
            return client.call("insert", db=db, events=evs, add_types=True, given=sorted(given),
                               tag=tag or {"gatherer": group})["rows"]
        except log_client.LogRefused as exc:
            if "no database" in str(exc):
                raise NoLog(f"{NO_LOG} {group}") from None
            raise NotWritten(str(exc)) from None
        except log_client.LogDown as exc:
            raise NotWritten(f"{LOG_DOWN}: {exc}") from None

    def _here(self, db: str, group: str, evs: List[dict], types: List[dict], given: set) -> List[Optional[int]]:
        """No log service: written here, by the log's code, the doorbell rung after (module doc)."""
        from lighthouse.core.log import schema, store
        conn = sqlite3.connect(db, timeout=8, isolation_level=None)
        try:
            conn.execute("PRAGMA busy_timeout=8000")
            conn.execute("PRAGMA foreign_keys=ON")
            conn.execute("BEGIN IMMEDIATE")
            try:
                schema.create(conn)
                if types:
                    store.declare(conn, types)
                sp = store.spec(conn)
                wanted: Dict[str, dict] = {}
                for e in evs:
                    have = sp.types.get(sp.by_name[e["type"]], ("", {}))[1] if e["type"] in sp.by_name else None
                    missing = [k for k in e["properties"] if have is None or (k not in have and k not in given)]
                    if have is None or missing:
                        wanted.setdefault(e["type"], {}).update(dict.fromkeys(missing))
                if wanted:
                    store.declare(conn, [{"name": n, "properties": [{"name": k} for k in ps]} for n, ps in wanted.items()])
                    sp = store.spec(conn)
                rows = []
                for e in evs:
                    tid = sp.by_name[e["type"]]
                    values = store.values(sp, tid, e["properties"])
                    if e["id"] and store.stored(conn, sp, values, e["id"]):
                        store.revive(conn, sp, values, e["id"])
                        rows.append(None)
                        continue
                    raw = json.dumps(e["payload"], ensure_ascii=False)   # its keys as given (events.py's row_of)
                    text = e.get("text")
                    tokens = e.get("tokens") if isinstance(e.get("tokens"), int) else \
                        store.rough_tokens(raw if text is None else text)
                    rows.append(store.insert_row(conn, sp.names, (store.now(), e["id"], tid, raw, tokens, text, *values)))
                conn.execute("COMMIT")
            except BaseException:
                if conn.in_transaction:
                    conn.execute("ROLLBACK")
                raise
        except (sqlite3.Error, LookupError, TypeError, ValueError) as exc:
            raise NotWritten(f"{type(exc).__name__}: {exc}") from None
        finally:
            conn.close()
        return rows
