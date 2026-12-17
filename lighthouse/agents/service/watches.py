"""What agents asked to be told of others, and the telling (DESIGN.md, "Step 19b": coordination; "Step 37", 37.3).
Since 37.3c the lighthouse app keeps the watches (apps/lighthouse/agent_tools/keeper.py) and asks the agent layer, through
the platform, what a look at each finds and to tell its watcher (`Watches`: `looks`, `tell_look`, `tell_moved`:
AgentAPI's `watch_look`, `watch_tell`) -- so what a watcher is told, and when, is the agent layer's to say:

A target is done once it no longer works -- idle, closed, or stopped on an error; not while it waits on the user, nor
while work it left running in the background (which wakes it again) goes on -- after it was seen at work, or WATCH_GRACE
seconds after the watch was asked, never seen at work (idle already, and nothing woke it). The watcher is then sent
what it asked to be told, with what the target was asked and said last. A watcher whose message box cannot take it
then -- a dialog or a question open in its terminal, something typed there and not sent (sessions.py's NotAtBox) -- is
told at a later look until it can be, of the end it missed (its outcome DUE), whatever its target does meanwhile. A
watch whose target or watcher moved to another group goes with them, or ends; a coordinator agent's, once the actor
leaves its scope.

    Watches(reacher, deliver, organization)    `reacher`: organization's (protocols/organization.py's Reaching);
                                 `deliver(group, to, body, sender)`: a message typed into an agent's terminal, who it
                                 is from kept beside it (actors.py's: a watch's news, messages.py's `news`);
                                 `organization`: where each actor is now (its `now`)

The table `watches` of the agent layer's database, where they were kept before 37.3b (one row a watch: id, group_name,
watcher, target, note, created, seen_running, fired -- 0 while waiting -- and outcome), is read only to hand its
waiting watches over to the app (`hand_out`, `hand_watches`: AgentAPI's `watches_handover`, `watches_handed`), once
each, word for word; and dropped once nothing waits in it (`drop_if_done`), never made again. Those calls go in 12.0.
"""

import sqlite3
import time
from dataclasses import dataclass, field, replace
from typing import Any, Callable, Dict, List, Optional, Tuple

from lighthouse.agents.service import messages as messaging
from lighthouse.agents.organization import reach as reaching
from lighthouse.agents.model import status as status_words
from lighthouse.agents.model.agent import GroupId
from lighthouse.agents.model.home_agent import HomeAgent, LatestTurn
from lighthouse.agents.model.scope import COORDINATOR_NAME
from lighthouse.agents.model.watch import Watch
from lighthouse.agents.model import agent as kept_agents
from lighthouse.agents.organization.part import ORGANIZED
from lighthouse.agents.protocols.organization import Organization, Reaching
from lighthouse.agents import db


NOTE_CHARS = 2000               # the longest note a watch keeps
WATCH_CHECK = 3.0               # how often the watches are looked at
WATCH_GRACE = 20.0              # a target never seen at work: over, this long after the watch was asked
#: An actor at work: its turn not over -- waiting on the user, or on work it left running in the background, which
#: wakes it again when done (Claude Code's background commands, agents and monitors).
BUSY = (status_words.RUNNING, status_words.ASKING, status_words.BACKGROUND)
DUE = "due "                     # a watch's outcome while its watcher's box could not take it: "due <status>: why"
HANDING = "handing "             # (37.3b) a watch's outcome while handed out to the lighthouse app, not yet kept by it:
#                                  "handing <when>|<its outcome before>" (37.3b's look left it so for HANDING_BOUND)
HANDING_BOUND = 120.0            # seconds a hand-out the app has not kept holds the watch, before it is ours again


def handing(w: Watch, now: Optional[float] = None) -> Tuple[bool, Watch]:
    """(37.3b) Whether the watch `w` is handed out to the lighthouse app now (HANDING, within HANDING_BOUND): its owner,
    not this table's look -- and `w` as it was before it was handed out (its own outcome: a DUE's status kept)."""
    outcome = w.outcome or ""
    if not outcome.startswith(HANDING):
        return False, w
    when, _, before = outcome[len(HANDING):].partition("|")
    try:
        at = float(when)
    except ValueError:
        at = 0.0
    held = (time.time() if now is None else now) - at < HANDING_BOUND
    return held, replace(w, outcome=before or None)


def over(status: Optional[str], seen_running: bool, since: float, now: float) -> bool:
    """Whether an actor of `status` is done (module doc): not at work (BUSY), after it was seen at work, or WATCH_GRACE
    seconds after `since` never seen at work -- what a watch's telling and a wait's end (waits.py) wait for."""
    return status not in BUSY and (seen_running or now - since >= WATCH_GRACE)


def _due(w: Watch) -> Optional[str]:
    """The status a watch's target was over with, when its watcher could not be told then (DUE); else None."""
    outcome = w.outcome or ""
    return outcome[len(DUE):].split(":", 1)[0] or None if outcome.startswith(DUE) else None


@dataclass
class Look:
    """What a look at one watch found (Watches' `looks`): its `group` and `seen_running` as they are now; its target
    over -- `tell`, the status its watcher is told of -- or the watch ended by a move -- `moved`, what its watcher is
    told, in `told_in`; else nothing to tell yet. `target`: the target as read (for the telling)."""
    id: int
    group: str
    seen_running: bool
    tell: Optional[str] = None
    moved: Optional[str] = None
    told_in: Optional[str] = None
    target: Optional[HomeAgent] = field(default=None, compare=False, repr=False)

    def to_dict(self) -> Dict[str, Any]:
        return {"id": self.id, "group": self.group, "seen_running": self.seen_running, "tell": self.tell,
                "moved": self.moved, "told_in": self.told_in}


class Watches:
    """The watches (module doc)."""

    def __init__(self, reacher: Reaching, deliver: Callable[[str, HomeAgent, str, Dict[str, Any]], Any],
                 organization: Organization = ORGANIZED):
        self.reacher, self.deliver, self.organization = reacher, deliver, organization

    def looks(self, waiting: List[Watch], now: float) -> List["Look"]:
        """What a look at each watch of `waiting` finds now, nothing done (37.3a: what the lighthouse app asks of the
        watches it keeps -- AgentAPI's `watch_look`). A target is done once it no longer works
        (`over`); one before, its watcher's box busy then, is told now as it was then (`_due`). A watch whose target or
        watcher changed group since it was made: both in one group again, it goes with them (its `group`); apart, it
        ends, the watcher told only that (`moved`, `told_in`). A coordinator agent's: while its scope covers the actor
        (in the actor's group, should it have moved); left it, it ends so."""
        if not waiting:
            return []
        started = self.reacher.started.list()
        now_as = kept_agents.aliases(r.agent for r in started)       # a codex session: its thread's
        by_group: Dict[str, Dict[str, HomeAgent]] = {}
        for g in {w.group for w in waiting}:
            channels = {now_as.get(w.target, w.target) for w in waiting if w.group == g}
            try:
                by_group[g] = {a.id: a for a in self.reacher.records.of(g, channels, started)}
            except sqlite3.Error:                # not read: left as it is, till the next look
                continue
        now_in = self.organization.now()   # the home's one database: where each actor is now (a move between groups)
        watching = {r.agent.id: r.agent for r in started if r.agent.role == reaching.COORDINATOR}
        sc = self.reacher.scopes(started) if any(w.watcher in watching for w in waiting) else None
        out: List[Look] = []
        for w in waiting:
            target = now_as.get(w.target, w.target)
            group = w.group
            if w.watcher in watching:             # a coordinator agent's: while its scope covers the actor
                row = watching[w.watcher]
                g = now_in.get(target) or w.group
                started_as = next((r.agent.started_as for r in started if r.agent.id == w.target), None)
                assert sc is not None
                if not sc.covers(sc.of(row.id), w.target, g, started_as):
                    out.append(Look(w.id, w.group, w.seen_running, moved="it left your scope, so this watch has ended",
                                    told_in=row.group))
                    continue
                group = g
            else:
                target_in, watcher_in = now_in.get(target) or w.group, now_in.get(w.watcher) or w.group
                if target_in != w.group or watcher_in != w.group:
                    if target_in != watcher_in:
                        how = "it left your group, so this watch has ended" if watcher_in == w.group else \
                            "you left its group, so this watch has ended"
                        out.append(Look(w.id, w.group, w.seen_running, moved=how, told_in=watcher_in))
                        continue
                    group = target_in
            if w.group not in by_group:
                out.append(Look(w.id, group, w.seen_running))
                continue
            a = by_group[w.group].get(target)
            due = _due(w)                    # over before, its watcher's box busy then: told now, as it was then
            busy = a is not None and a.status in BUSY
            seen = w.seen_running or (busy and not due)
            if not due and not over(a.status if a is not None else None, w.seen_running, w.created, now):
                out.append(Look(w.id, group, seen))
                continue
            status = due or (a.status if a is not None else None) or status_words.CLOSED
            out.append(Look(w.id, group, seen, tell=status, target=a))
        return out

    def tell_look(self, w: Watch, tell: Optional[str], moved: Optional[str], told_in: Optional[str]) -> None:
        """A look's telling done (37.3a: AgentAPI's `watch_tell`, for a watch the lighthouse app keeps): its target over,
        `tell` its status -- what it was asked, what it said last, the watcher's note; or the watch
        ended by a move, `moved` the words, told in `told_in`. NotAtBox where the watcher's box cannot take it."""
        if moved is not None:
            self.tell_moved(w, moved, told_in or w.group)
            return
        started = self.reacher.started.list()
        target = kept_agents.aliases(r.agent for r in started).get(w.target, w.target)
        found = {a.id: a for a in self.reacher.records.of(w.group, {target}, started)}
        self._tell(w, found.get(target), tell)

    def tell_moved(self, w: Watch, how: str, g: str) -> None:
        """The watch ended by a move: its watcher told only that, in its group `g`."""
        self.deliver(g, self._watcher(w, g), messaging.update(w.id, w.target, None, how, ""),
                     messaging.news(w.id, w.target, None, how, ""))

    def _watcher(self, w: Watch, g: str) -> HomeAgent:
        """The watch's watcher, as an actor of `g`, else as the platform's table has it."""
        rows = self.reacher.started.list()
        watcher = next((x for x in self.reacher.records.group(g, rows) if x.id == w.watcher), None)
        if watcher is None:
            row, _ = kept_agents.named([r.agent for r in rows], w.watcher, start=False)
            if row is None:
                raise reaching.CoordinationError(f"no agent {w.watcher} to tell")
            watcher = HomeAgent(id=row.id, agent=row, harness=row.harness)
        return watcher

    def _tell(self, w: Watch, a: Optional[HomeAgent], status: Optional[str] = None) -> None:
        g = w.group
        status = status or (a.status if a is not None else None) or status_words.CLOSED
        how = {status_words.IDLE: "its turn is over", status_words.CLOSED: "it is closed", status_words.ERROR: "its turn stopped on an error"}.get(status, status)
        if a is not None and a.stopped_with and status == status_words.IDLE:      # (step 43, I5a) not over: cut off
            how = f"its Lighthouse instance {a.stopped_with} stopped, so it is not running: its turn was cut off, not over"
        name = (a.name or (COORDINATOR_NAME if a.coordinator else None)) if a is not None else None
        target = (a.id if a is not None else None) or w.target
        lines: List[str] = []
        try:
            got = self.reacher.records.latest(g, target, a.cwd if a is not None else None)
        except Exception:  # noqa: BLE001 - told all the same, without it
            got = LatestTurn()
        if got.asked:
            lines.append(f"It was asked: {reaching.clip(messaging.unwrapped(got.asked, got.asked_by), reaching.SAID_CHARS)}")
        if got.said:
            lines.append(f"It said last: {reaching.clip(got.said, reaching.SAID_CHARS)}")
        if w.note:
            lines.append(f"Your note: {w.note}")
        told = "\n\n".join(lines)
        self.deliver(g, self._watcher(w, g), messaging.update(w.id, target, name, how, told),
                     messaging.news(w.id, target, name, how, told))


# ---------------------------------------------------------------- the table

SCHEMA = """CREATE TABLE IF NOT EXISTS watches (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    group_name   TEXT NOT NULL,
    watcher      TEXT NOT NULL,
    target       TEXT NOT NULL,
    note         TEXT NOT NULL DEFAULT '',
    created      REAL NOT NULL,
    seen_running INTEGER NOT NULL DEFAULT 0,
    fired        REAL NOT NULL DEFAULT 0,
    outcome      TEXT
)"""
# a watch's group is followed by the watch itself (Watches' `looks`: with its actors when both move, ended
# when they part)
db.table("watches", SCHEMA, merged=db.STAY)

#: A watch's fields as the table names them, apart from its own names (the model's)
COLUMNS = {"group": "group_name"}


def _watch(r: sqlite3.Row) -> Watch:
    return Watch(id=r["id"], group=r["group_name"], watcher=r["watcher"], target=r["target"], note=r["note"] or "",
                 created=r["created"], seen_running=bool(r["seen_running"]), fired=r["fired"] or 0.0,
                 outcome=r["outcome"])


def _db() -> sqlite3.Connection:
    return db.write("watches", rows=True)


def add_watch(group: GroupId, watcher: str, target: str, note: str = "", seen_running: bool = False,
        created: Optional[float] = None) -> int:
    """A watch as one was kept here before step 37.3b -> its number: a home of then, as its table holds them (the tests'
    and a rehearsal's own; since 37.3c nothing of the agent layer's makes one -- the lighthouse app keeps the watches)."""
    conn = _db()
    try:
        return int(conn.execute("INSERT INTO watches (group_name, watcher, target, note, created, seen_running) "
                            "VALUES (?, ?, ?, ?, ?, ?)",
                            (group, watcher, target, note, time.time() if created is None else created,
                             int(seen_running))).lastrowid or 0)
    finally:
        conn.close()


def _there() -> bool:
    """(37.3c) Whether the table is still there: never made again once dropped (`drop_if_done`)."""
    if not db.exists():
        return False
    with db.reading() as conn:
        return conn is not None and db.has(conn, "watches")


def drop_if_done() -> bool:
    """(37.3c) The table dropped once nothing waits in it -- every watch of before 37.3b told, or handed over to the
    lighthouse app and kept by it (`hand_watches`) -> whether it was dropped now. One handed out and not yet kept still
    waits: the table stays. Asked at the agent service's start and after each `watches_handed`; nothing once gone."""
    if not _there():
        return False
    conn = _db()
    try:
        conn.execute("BEGIN IMMEDIATE")
        if conn.execute("SELECT 1 FROM watches WHERE fired = 0 LIMIT 1").fetchone() is not None:
            conn.execute("ROLLBACK")
            return False
        conn.execute("DROP TABLE watches")
        conn.execute("COMMIT")
        return True
    except Exception:
        if conn.in_transaction:
            conn.execute("ROLLBACK")
        raise
    finally:
        conn.close()


def waiting_watches(watcher: Optional[str] = None) -> List[Watch]:
    """The watches not yet told, oldest first: every one's, or `watcher`'s. [] while there is no table (37.3c)."""
    if not _there():
        return []
    conn = _db()
    try:
        if watcher is None:
            rows = conn.execute("SELECT * FROM watches WHERE fired = 0 ORDER BY id").fetchall()
        else:
            rows = conn.execute("SELECT * FROM watches WHERE watcher = ? AND fired = 0 ORDER BY id",
                                (watcher,)).fetchall()
    finally:
        conn.close()
    return [_watch(r) for r in rows]


def mark_watch(n: int, **values: Any) -> None:
    """Watch `n` changed: `seen_running`, `fired`, `outcome`, `group` (the model's names)."""
    if not values:
        return
    names = {COLUMNS.get(k, k): (int(v) if k == "seen_running" else v) for k, v in values.items()}
    unknown = set(names) - {"group_name", "seen_running", "fired", "outcome", "note"}
    if unknown:
        raise ValueError(f"no such field of a watch: {', '.join(sorted(unknown))}")
    conn = _db()
    try:
        conn.execute(f"UPDATE watches SET {', '.join(k + ' = ?' for k in names)} WHERE id = ?", (*names.values(), n))
    finally:
        conn.close()


def next_watch_number() -> int:
    """(37.3a) The number after the highest any watch ever had here (the table's AUTOINCREMENT's), 1 for none: where
    the lighthouse app's numbers go on from, once the watches are handed over."""
    if not _there():
        return 1
    conn = _db()
    try:
        row = conn.execute("SELECT seq FROM sqlite_sequence WHERE name = 'watches'").fetchone()
        top = conn.execute("SELECT MAX(id) FROM watches").fetchone()
    finally:
        conn.close()
    return max(int(row[0]) if row and row[0] is not None else 0, int(top[0] or 0) if top else 0) + 1


def hand_out(now: Optional[float] = None) -> List[Watch]:
    """(37.3b) The watches still waiting, handed out to the lighthouse app -- each marked HANDING in the same transaction
    (its own outcome kept within it), until the app says it keeps it (`hand_watches`) -> each as it was before (its
    own outcome), word for word. One handed out before and not yet kept: handed out again (37.3c: nothing here looks at
    them meanwhile)."""
    t = time.time() if now is None else now
    if not _there():
        return []
    conn = _db()
    try:
        conn.execute("BEGIN IMMEDIATE")
        out: List[Watch] = []
        for r in conn.execute("SELECT * FROM watches WHERE fired = 0 ORDER BY id").fetchall():
            _, w = handing(_watch(r), t)
            conn.execute("UPDATE watches SET outcome = ? WHERE id = ? AND fired = 0",
                         (f"{HANDING}{t}|{w.outcome or ''}", w.id))
            out.append(w)
        conn.execute("COMMIT")
        return out
    except Exception:
        conn.execute("ROLLBACK")
        raise
    finally:
        conn.close()


def hand_watches(ids: List[int], now: Optional[float] = None) -> List[int]:
    """(37.3a) The watches `ids` still waiting marked handed over (fired now, outcome "handed"): no longer looked at
    here -> those marked."""
    if not ids or not _there():
        return []
    conn = _db()
    try:
        marked: List[int] = []
        for n in ids:
            if conn.execute("UPDATE watches SET fired = ?, outcome = 'handed' WHERE id = ? AND fired = 0",
                            (time.time() if now is None else now, int(n))).rowcount:
                marked.append(int(n))
        return marked
    finally:
        conn.close()


def watch_of(d: Dict[str, Any]) -> Watch:
    """(37.3a) A watch as the lighthouse app keeps it ({id, group, watcher, target, note, created, seen_running,
    outcome}), as the model's Watch."""
    return Watch(id=int(d["id"]), group=str(d.get("group") or ""), watcher=str(d["watcher"]), target=str(d["target"]),
                 note=str(d.get("note") or ""), created=float(d.get("created") or 0.0),
                 seen_running=bool(d.get("seen_running")), fired=0.0, outcome=d.get("outcome"))


def watch_dict(w: Watch) -> Dict[str, Any]:
    """(37.3a) A watch of the table as the lighthouse app keeps it (`watch_of`'s other way)."""
    return {"id": w.id, "group": w.group, "watcher": w.watcher, "target": w.target, "note": w.note,
            "created": w.created, "seen_running": w.seen_running, "outcome": w.outcome}
