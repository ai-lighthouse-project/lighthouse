"""The read log -- what each read returned, in order, as stays (schema.py) -- and what a context holds besides the
events: the items a policy made (`_made_items`, each once), the preamble a harness sends besides its messages
(`_preambles`, each text once), and their sizes as the provider counted them.

    made items   made_sha, make_item, made_items
    read log     record_read (its items kept as stays: log_items), GAP, record_gap, read_items, last_read, latest_read,
                 basis_opened, record_real_tokens; group_policy: the policy a group's reads are made by
    preambles    record_preamble, preamble_tokens
    counts       record_counts: the provider's sizes of events, made items and preamble parts, after the fact
    raw part     own_properties, own_raw_texts, raw_sent: what one conversation's newest read sent verbatim, and what
                 came after it (what a context source is given: lighthouse/agents/context/sources/)
"""

import hashlib
import json
import sqlite3
from .owner import Connection as OwnerConnection
from typing import Any, Dict, Iterable, List, Optional, Tuple

from lighthouse.agents.context.interface import Tokenizer, property_column
from lighthouse.agents.context.interface.store import Ref
from lighthouse.core.log import store as log_store

from . import clock, log_writes
from .events import EVENT_ROWS
from .properties import columns_sql, row_values, same_sql, unset_is_empty
from .schema import property_names, writing


def made_sha(name: Optional[str], source: Optional[str], item_json: str) -> str:
    """What makes two made items the same one (`_made_items.sha`): their name, source and text."""
    return hashlib.sha256(json.dumps([name, source, item_json], ensure_ascii=False).encode("utf-8")).hexdigest()


def make_item(conn: sqlite3.Connection, item: Any, tokenizer: Tokenizer, *,
              properties: Optional[Dict[str, Any]] = None, name: Optional[str] = None,
              source: Optional[str] = None) -> int:
    """Store an item the manager made, with its size and the properties of
    the read it is first made for; returns its made_id. Stored once: an item
    made again with the same name, source and text (`made_sha`), for this read
    or any other, is the one stored, as it was first stored.

    Raises:
        ValueError: a property the group has no column for.
    """
    names, values = row_values(conn, properties, "a made item")
    raw = json.dumps(item, ensure_ascii=False)
    sha = made_sha(name, source, raw)
    found = conn.execute("SELECT made_id FROM _made_items WHERE sha = ?", (sha,)).fetchone()
    if found:
        return found[0]
    with conn:
        cur = conn.execute(
            f"INSERT OR IGNORE INTO _made_items (created_at, name, source, item_json, tokens, sha{columns_sql(names)}) "
            f"VALUES (?, ?, ?, ?, ?, ?{', ?' * len(names)})",
            (clock.now(), name, source, raw, tokenizer.count(raw), sha, *values))
    if cur.rowcount:
        return cur.lastrowid
    return conn.execute("SELECT made_id FROM _made_items WHERE sha = ?", (sha,)).fetchone()[0]   # another just made it


def made_items(conn: sqlite3.Connection, made_ids) -> dict:
    """{made_id: (name, item, tokens)} for the given ids."""
    ids = list(made_ids)
    if not ids:
        return {}
    marks = ",".join("?" * len(ids))
    return {m: (n, json.loads(j), t or 0) for m, n, j, t in conn.execute(
        f"SELECT made_id, name, item_json, tokens FROM _made_items WHERE made_id IN ({marks})", ids)}


def record_read(conn: sqlite3.Connection, properties: Optional[Dict[str, Any]], refs, *,
                manager: str, basis: Optional[str] = None, row_id: Optional[int] = None,
                est_tokens: Optional[int] = None, limit_tokens: Optional[int] = None,
                preamble_ids: Optional[List[int]] = None, sent_tokens: Optional[int] = None,
                process: Optional[Dict[str, Any]] = None, run: Optional[str] = None,
                group: Optional[str] = None) -> int:
    """Log one read: a `_reads` row (with its properties, `row_id`, the
    event it responded to, `est_tokens`, the context's size by the
    manager's count, `limit_tokens`, the harness's own limit the call
    stated, `preamble_ids`, the _preambles it sent besides its messages, and
    `sent_tokens`, all of it as counted now, `process`, {"pid", "started"}, the harness's process
    that made the call, and `run`, the harness's run that made it, as its launcher named it), and the
    items it returned, in order, as stays of its context (`log_items`) -- and, the group's first, its policy,
    `manager`, as the group's (`group_policy`; `group`, the group the request named). Returns the read_id."""
    names, values = row_values(conn, properties, "a read")
    preamble = json.dumps(list(preamble_ids)) if preamble_ids else None
    pid, started = (process.get("pid"), process.get("started")) if isinstance(process, dict) else (None, None)
    with writing(conn):
        cur = conn.execute(f"INSERT INTO _reads (read_id, read_at, row_id, manager, basis, est_tokens, limit_tokens, preamble_json, "
                           f"sent_tokens, pid, pid_started, run{columns_sql(names)}) "
                           f"VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?{', ?' * len(names)})",
                           (conn.next_read() if isinstance(conn, OwnerConnection) else None, clock.now(), row_id, manager, basis,
                            est_tokens, limit_tokens, preamble, sent_tokens, pid, started, run, *values))
        read_id = cur.lastrowid
        context = conn.execute("SELECT context_id FROM _reads WHERE read_id = ?", (read_id,)).fetchone()[0]
        log_items(conn, context, read_id, [(r.row_id, r.made_id) for r in refs])
        if isinstance(conn, OwnerConnection):
            conn.enqueue_read(read_id, group, properties)
        if group is not None:
            conn.execute("INSERT OR IGNORE INTO _group_policies (group_name, policy, read_id) VALUES (?, ?, ?)",
                         (group, manager, read_id))
    return read_id


def group_policy(conn: sqlite3.Connection, group: str) -> Optional[str]:
    """The policy `group`'s reads are made by -- its first read's (`record_read`), or, in a file from before groups kept
    theirs, its latest then (schema.py's `group_policies`) -- None before its first. A home's groups share the file:
    each its own. sqlite3.OperationalError: the file has no such table yet (schema.py's `create` makes it)."""
    row = conn.execute("SELECT policy FROM _group_policies WHERE group_name = ?", (group,)).fetchone()
    return row[0] if row else None


GAP = "gap"                     # a `_reads` row's manager where a call's read was cut off (`record_gap`)


def record_gap(conn: sqlite3.Connection, properties: Optional[Dict[str, Any]], *, group: Optional[str] = None, at: Optional[str] = None,
               process: Optional[Dict[str, Any]] = None, run: Optional[str] = None) -> int:
    """Log a gap in the read log: a call whose read was cut off -- the context server restarted under it, so the
    harness sent its own messages (the context service's `gap`: ops.py) -- as a `_reads` row of `properties`
    whose manager is GAP, at `at` (when the call was made; now by default), made by `process` and `run`: no context,
    no item, the context's stays as they were (what the read before it made goes on). Returns the read_id."""
    names, values = row_values(conn, properties, "a gap")
    pid, started = (process.get("pid"), process.get("started")) if isinstance(process, dict) else (None, None)
    with writing(conn):
        cur = conn.execute(f"INSERT INTO _reads (read_id, read_at, manager, pid, pid_started, run{columns_sql(names)}) "
                           f"VALUES (?, ?, ?, ?, ?, ?{', ?' * len(names)})",
                           (conn.next_read() if isinstance(conn, OwnerConnection) else None, at or clock.now(),
                            GAP, pid, started, run, *values))
        if isinstance(conn, OwnerConnection):
            conn.execute("INSERT INTO _owner_reads(local,grp) VALUES (?,?)", (cur.lastrowid, group))
    return cur.lastrowid


def log_items(conn: sqlite3.Connection, context: int, read_id: int, items: List[Tuple[Optional[int], Optional[int]]]) -> None:
    """Keep what read `read_id` of `context` returned, [(row_id, made_id)] in order, as stays (schema.py): the
    part it shares with the context's read before it -- its open stays -- from the start, goes on (each stay as it
    is); from the first difference on, that read's stays end at it and this read's items start stays of their own.
    Within the transaction that logged the read."""
    prev = conn.execute("SELECT max(read_id) FROM _reads WHERE context_id = ? AND read_id < ?",
                        (context, read_id)).fetchone()[0]
    before = [] if prev is None else conn.execute(
        "SELECT rowid, row_id, made_id FROM _stays WHERE context_id = ? AND to_read IS NULL ORDER BY position",
        (context,)).fetchall()
    same = 0
    while same < min(len(before), len(items)) and (before[same][1], before[same][2]) == tuple(items[same]):
        same += 1
    if same < len(before):
        conn.executemany("UPDATE _stays SET to_read = ? WHERE rowid = ?", [(prev, s[0]) for s in before[same:]])
    if same < len(items):
        conn.executemany("INSERT INTO _stays (context_id, position, row_id, made_id, from_read) VALUES (?, ?, ?, ?, ?)",
                         [(context, i, r, m, read_id) for i, (r, m) in enumerate(items[same:], same)])


def read_items(conn: sqlite3.Connection, read_id: int) -> List[Tuple[Optional[int], Optional[int]]]:
    """What read `read_id` returned, in order: [(row_id, made_id)] -- the open stays of its context when it is the
    context's latest read (the usual question: `last_read`), else the stays that span it (`_read_items`)."""
    found = conn.execute("SELECT context_id, (SELECT max(p.read_id) FROM _reads p WHERE p.context_id = r.context_id) "
                         "FROM _reads r WHERE read_id = ?", (read_id,)).fetchone()
    if found and found[0] is not None and found[1] == read_id:
        items = conn.execute("SELECT row_id, made_id FROM _stays WHERE context_id = ? AND to_read IS NULL "
                             "ORDER BY position", (found[0],)).fetchall()
        if items:
            return items
    return conn.execute("SELECT row_id, made_id FROM _read_items WHERE read_id = ? ORDER BY position",
                        (read_id,)).fetchall()


def last_read(conn: sqlite3.Connection, properties: Optional[Dict[str, Any]] = None) -> Optional[dict]:
    """The most recent read with these properties -- each given one its
    value (None: unset), those not given any value -- {read_id, read_at,
    row_id (the event it responded to), manager, basis, est_tokens,
    real_tokens (None: not reported), limit_tokens (None: none stated),
    fixed_tokens (the size of the preamble it named: 0 for none), sent_tokens (None: not known),
    refs: [Ref, ...]}, or None."""
    names, _ = row_values(conn, properties, "a read")
    given = {n: v for n, v in (properties or {}).items() if n in names}
    row = conn.execute(f"SELECT read_id, read_at, row_id, manager, basis, est_tokens, real_tokens, limit_tokens, "
                       f"preamble_json, sent_tokens FROM _reads "
                       f"WHERE {same_sql(list(given))}1 ORDER BY read_id DESC LIMIT 1",
                       unset_is_empty(given.values())).fetchone()
    if not row:
        return None
    refs = [Ref(r, m) for r, m in read_items(conn, row[0])]
    ids = [i for i in json.loads(row[8] or "[]") if isinstance(i, int)]
    fixed = conn.execute(f"SELECT COALESCE(SUM(tokens), 0) FROM _preambles WHERE preamble_id IN ({','.join('?' * len(ids))})",
                         ids).fetchone()[0] if ids else 0
    return {"read_id": row[0], "read_at": row[1], "row_id": row[2], "manager": row[3], "basis": row[4],
            "est_tokens": row[5], "real_tokens": row[6], "limit_tokens": row[7], "fixed_tokens": fixed,
            "sent_tokens": row[9], "refs": refs}


def basis_opened(conn: sqlite3.Connection, properties: Optional[Dict[str, Any]], basis: Optional[str]) -> Optional[int]:
    """The row the context of these properties switched to `basis` at: the event the first of their latest
    reads made from it, in a row, responded to. None for no basis, or when their latest read was made from
    another (a read made from it now is the switch)."""
    if basis is None:
        return None
    names, _ = row_values(conn, properties, "a read")
    given = {n: v for n, v in (properties or {}).items() if n in names}
    same, values = same_sql(list(given)), unset_is_empty(given.values())
    before = conn.execute(f"SELECT max(read_id) FROM _reads WHERE {same}basis IS NOT ?", (*values, basis)).fetchone()[0]
    row = conn.execute(f"SELECT row_id FROM _reads WHERE {same}read_id > ? ORDER BY read_id LIMIT 1",
                       (*values, before or 0)).fetchone()
    return row[0] if row else None


def record_real_tokens(conn: sqlite3.Connection, read_id: int, tokens: int) -> bool:
    """Set read `read_id`'s `real_tokens`: the size of the context it
    returned as the model's provider counted it (the call's input tokens,
    cached ones included). Whether that read exists."""
    with conn:
        cur = conn.execute("UPDATE _reads SET real_tokens = ? WHERE read_id = ?", (tokens, read_id))
    return cur.rowcount > 0


def latest_read(conn: sqlite3.Connection, properties: Dict[str, Any]) -> Optional[Tuple[int, Optional[int]]]:
    """(read_id, the row it responded to) of the newest read with these properties (the others any), or None."""
    row = conn.execute(f"SELECT read_id, row_id FROM _reads WHERE {same_sql(list(properties))}1 "
                       f"ORDER BY read_id DESC LIMIT 1", unset_is_empty(properties.values())).fetchone()
    return (row[0], row[1]) if row else None


def _preamble_sha(name: str, text: str) -> str:
    """What makes two preamble parts the same one (`_preambles.sha`): their name and text."""
    return hashlib.sha256(f"{name}\u0000{text}".encode("utf-8")).hexdigest()


def record_preamble(conn: sqlite3.Connection, name: str, text: str, tokenizer) -> int:
    """The id of a harness's preamble part `name` (its system prompt, its tools...) with
    this `text`: stored the first time, found after -- each distinct text once."""
    sha = _preamble_sha(name, text)
    lookup = "SELECT preamble_id FROM _preambles WHERE sha = ?"
    found = conn.execute(lookup, (sha,)).fetchone()
    if found:
        return found[0]
    with conn:
        cur = conn.execute("INSERT OR IGNORE INTO _preambles (name, sha, text, tokens) VALUES (?, ?, ?, ?)",
                           (name, sha, text, tokenizer.count(text)))
    if cur.rowcount:
        return cur.lastrowid
    return conn.execute(lookup, (sha,)).fetchone()[0]  # another session inserted it first


def record_counts(conn: sqlite3.Connection, properties: Optional[Dict[str, Any]], counts: Dict[str, int],
                  made: Dict[int, int], preamble: List[tuple], left_out: Optional[Dict[int, int]] = None,
                  tag: Optional[dict] = None) -> Dict[str, int]:
    """Set sizes the model's provider counted, after the fact, in place of the tokenizer's: of the
    events with these ids (and `properties`), of the made items with these ids, and of the preamble
    parts (name, text, tokens). Each is marked `counted`. `left_out`, {read_id: tokens}: what the
    harness left out of a read's context before sending it, taken off the read's `sent_tokens`.
    How many of each were found. The events' through the log service where this process writes through one (its
    transaction, then the rest's here), else all in one here."""
    found = {"events": 0, "made": 0, "preamble": 0}
    remote = log_writes.service() is not None
    if counts and remote:                                    # the events' sizes: the log's
        found["events"] = log_writes.call("counts", db=log_writes.file_of(conn), properties=dict(properties or {}),
                                          counts=dict(counts), tag=tag or {})["events"]
    with conn:
        if counts and not remote:
            found["events"] = log_store.set_counts(conn, properties, counts)
        for made_id, tokens in made.items():
            cur = conn.execute("UPDATE _made_items SET tokens = ?, counted = 1 WHERE made_id = ?", (tokens, made_id))
            found["made"] += cur.rowcount
        for name, text, tokens in preamble:
            cur = conn.execute("UPDATE _preambles SET tokens = ?, counted = 1 WHERE sha = ?",
                               (tokens, _preamble_sha(name, text)))
            found["preamble"] += cur.rowcount
        for read_id, tokens in (left_out or {}).items():
            conn.execute("UPDATE _reads SET sent_tokens = sent_tokens - ? WHERE read_id = ? AND sent_tokens IS NOT NULL",
                         (tokens, read_id))
    return found


def preamble_tokens(conn: sqlite3.Connection, parts) -> int:
    """The size of a call's preamble parts ({"name", "text"}) as stored: the provider's count where it
    was set (`record_counts`), else the tokenizer's taken when the part was first stored."""
    hashes = [_preamble_sha(p["name"], p["text"]) for p in parts or ()]
    if not hashes:
        return 0
    return conn.execute("SELECT coalesce(sum(p.tokens), 0) FROM json_each(?) h "
                        "JOIN _preambles p ON p.sha=h.value", (json.dumps(hashes),)).fetchone()[0]


def sent_tokens(conn: sqlite3.Connection, refs, parts) -> int:
    """Sum the stored sizes without fetching any event or made-item bodies. Each occurrence counts."""
    rows = [r.row_id for r in refs if r.row_id is not None]
    made = [r.made_id for r in refs if r.made_id is not None]
    hashes = [_preamble_sha(p["name"], p["text"]) for p in parts or ()]
    return conn.execute(
        "SELECT (SELECT coalesce(sum(e.tokens), 0) FROM json_each(?) j JOIN events e ON e.row_id=j.value) "
        "+ (SELECT coalesce(sum(m.tokens), 0) FROM json_each(?) j JOIN _made_items m ON m.made_id=j.value) "
        "+ (SELECT coalesce(sum(p.tokens), 0) FROM json_each(?) j JOIN _preambles p ON p.sha=j.value)",
        (json.dumps(rows), json.dumps(made), json.dumps(hashes))).fetchone()[0]


def own_properties(conn: sqlite3.Connection, properties: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """Those of a read's `properties` that tell one conversation from another: the ones the group has a column
    for, set. {} when none is: a read of no conversation in particular."""
    names = property_names(conn)
    return {n: v for n, v in (properties or {}).items() if n in names and v is not None}


def own_raw_texts(conn: sqlite3.Connection, properties: Dict[str, Any],
                  skip_types: Iterable[str] = ("environment_update", "context_stream"),
                  latest: Optional[Tuple[int, Optional[int]]] = None, after_row: int = 0,
                  upto: Optional[int] = None, sent: Optional[List[int]] = None, rows: bool = False) -> List[Any]:
    """The texts of ONE conversation's raw part, the reads with `properties` (`own_properties`): the events its
    newest read (`latest`, else looked up) sent verbatim, and the events since that its reads see (its own, and
    those with its properties unset); all it sees, before any read. Left out: the events of `skip_types` (the
    context sources' own) and those with no text -- an opaque blob (a model's encrypted reasoning) names nothing a
    reader could. What one call's conversation names, however much else the group holds.
    Of its rows after `after_row` alone, to `upto` (None: all): what a context source is given of what is new since
    it last asked (lighthouse/agents/context/sources/). `sent`: the newest read's rows, if read already (`raw_sent`);
    `rows`: [(row, text)] in place of the texts."""
    skip = list(skip_types)
    latest = latest if latest is not None else latest_read(conn, properties)
    after = (latest[1] or 0) if latest is not None else 0
    if sent is None:
        sent = raw_sent(conn, latest)
    sent = [r for r in sent if r > after_row and (upto is None or r <= upto)]
    kinds = f"t.name NOT IN ({','.join('?' * len(skip))}) AND " if skip else ""
    found: Dict[int, str] = {}
    for i in range(0, len(sent), 500):
        chunk = sent[i:i + 500]
        found.update(conn.execute(
            f"SELECT e.row_id, e.text FROM {EVENT_ROWS} WHERE {kinds}e.text IS NOT NULL AND "
            f"e.row_id IN ({','.join('?' * len(chunk))})", (*skip, *chunk)).fetchall())
    theirs = "".join(f"ifnull(e.{property_column(n)}, '') IN (?, '') AND " for n in properties)   # unset: everyone's
    top = "" if upto is None else " AND e.row_id <= ?"
    found.update(conn.execute(
        f"SELECT e.row_id, e.text FROM {EVENT_ROWS} WHERE {theirs}{kinds}e.text IS NOT NULL AND e.row_id > ?{top}",
        (*properties.values(), *skip, max(after, after_row), *([] if upto is None else [upto]))).fetchall())
    return [(r, found[r]) if rows else found[r] for r in sorted(found)]


def raw_sent(conn: sqlite3.Connection, latest: Optional[Tuple[int, Optional[int]]]) -> List[int]:
    """The rows the newest read of a conversation (`latest`: `latest_read`'s) sent verbatim, in its order; [] before
    any read."""
    return [r for r, _ in read_items(conn, latest[0]) if r is not None] if latest is not None else []
