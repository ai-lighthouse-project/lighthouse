"""A message sent through Lighthouse linked to the user's message it was stored as (the catalog's CHAT_SENDING and
CHAT_STORED), by the call that stores it (ops.py's `stored`): once, as it stores it -- or stores it again, a message Esc
took back and that was sent again.

The runtime records each send before it types it into the agent's terminal or queues it (actions.py's `chat_sending`:
{cid, text, at}; {cid, failed} where it could not be sent), so the call storing the message finds it there, whichever of
the send's other records the log has first. The message is linked to the oldest send of its words that is not linked
yet and did not fail -- the order they were sent in: two "yes" queued are the first and the second -- and the link put
in the log beside it ({cid, row}), what a reader of the agent's events (Chat's view) knows the message by, in place of
matching its words and times again. A message no send names (typed in the terminal; a subagent's report) is linked to
none.

    stored_messages(conn, events, rows, kept)   (row, words) of each user's message a call stored, new or again
    links(conn, own, messages)                  the {cid, row} of each of them that a send names
"""

import json
import re
import sqlite3
from typing import Any, Dict, Iterable, List, Optional, Sequence, Set, Tuple, cast

from lighthouse.agents.context.interface.event_types import CHAT_SENDING, CHAT_STORED, USER_MESSAGE, WORDS

from .store import events as event_store
from .store.properties import matching_sql
from .store.schema import property_names

#: The newest sends and links of a conversation a link is looked for among.
READ = 400


def said(text: Any) -> str:
    """A message's words, as two are compared: its spaces as one, and a command run with `!` as a harness gives it
    ("!ls" the same as "! ls") -- as the reducer's `said` and Chat's `said` compare them."""
    return " ".join(re.sub(r"^!\s*", "! ", str(text or "").strip()).split())


def stored_messages(conn: sqlite3.Connection, events: Sequence[Any], rows: Sequence[Optional[int]],
                    kept: Iterable[int]) -> List[Tuple[int, str]]:
    """(row, words) of each user's message a call stored, oldest first: of its `events` (as the call gave them, each
    with its row in `rows`, None where stored already) and the rows it stored again (`kept`: taken back, sent again)."""
    out: List[Tuple[int, str]] = []
    for e, row in zip(events, rows):
        if row is not None and isinstance(e, dict) and cast(Dict[str, Any], e).get("type") == USER_MESSAGE:
            event = cast(Dict[str, Any], e)
            own = event.get("properties") if isinstance(event.get("properties"), dict) else {}
            out.append((row, said(cast(Dict[str, Any], own).get(WORDS) or event.get("text"))))
    again = sorted(set(kept))
    if again:
        for row, r in sorted(event_store.rows_by_id(conn, again).items()):
            if r.type.name == USER_MESSAGE:
                out.append((row, said(r.properties.get(WORDS) or r.text)))
    return sorted((row, words) for row, words in out if words)


def links(conn: sqlite3.Connection, own: Dict[str, Any], messages: Sequence[Tuple[int, str]]) -> List[Dict[str, Any]]:
    """The link of each of `messages` (stored_messages') to the send that names it: {cid, row}, for those one does --
    the oldest send of its words among the conversation's READ newest sends and links, not linked yet, not failed. The
    conversation: the one whose identifying properties are `own` (the call's, as the policy names them)."""
    if not messages or not own:
        return []
    ids = dict(conn.execute("SELECT name, event_type_id FROM event_types WHERE name IN (?, ?)",
                            (CHAT_SENDING, CHAT_STORED)).fetchall())
    if CHAT_SENDING not in ids:
        return []                                  # (no send recorded in this group yet)
    where, params = matching_sql(property_names(conn), "e.", own, None, False)
    found = conn.execute(f"SELECT e.event_type_id, e.payload_json FROM events e WHERE {where}e.event_type_id IN (?, ?) "
                         f"ORDER BY e.row_id DESC LIMIT ?",
                         (*params, ids[CHAT_SENDING], ids.get(CHAT_STORED, -1), READ)).fetchall()
    sends: List[Tuple[str, str]] = []
    failed: Set[str] = set()
    linked: Set[str] = set()
    for type_id, payload in reversed(found):       # oldest first
        try:
            p = json.loads(payload) if payload else {}
        except ValueError:
            continue
        cid = p.get("cid") if isinstance(p, dict) else None
        if not isinstance(cid, str) or not cid:
            continue
        if type_id != ids[CHAT_SENDING]:
            linked.add(cid)
        elif p.get("failed"):
            failed.add(cid)
        else:
            sends.append((cid, said(p.get("text"))))
    out: List[Dict[str, Any]] = []
    for row, words in messages:
        got = next((cid for cid, w in sends if w == words and cid not in linked and cid not in failed), None)
        if got is not None:
            linked.add(got)
            out.append({"cid": got, "row": row})
    return out
