"""The reducer run over a home from its start, read-only -- a developer's tool (the agent service's until step 22.4c):

    python tests/probe/replay.py [--home H] [--group G] [--show N]

prints the home's agents now by status -- as the home lists them (data.py's words) and as the reducer has them
(StatusCode) -- and, where a platform kept the reducer's snapshot (follow.py: `agent_states`, `agent_state_rows` in
agent.db), each agent's state there set beside what a replay from the start says at the same rows: a follower that
resumed from its snapshot, and read only what came after, should say what one that read it all says. Read-only: the
reducer runs in memory, every database is opened with sqlite's mode=ro, any other open of a file in the home or write
to agent.db is refused (`read_only`), and nothing is started.

Only counts, statuses, rows and agents' ids are printed: none of any session's words.
"""

import argparse
import collections
import contextlib
import json
import os
import sqlite3
import sys
import time
from typing import Any, Callable, Dict, Generator, List, Optional, cast

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path[:0] = [ROOT]                                   # this checkout's lighthouse, run by its path

from lighthouse.agents.execution.harnesses import registry  # noqa: E402
from lighthouse.agents.execution.runtime import sessions  # noqa: E402
from lighthouse.agents.knowledge.state import follow, step as reducer, tail  # noqa: E402
from lighthouse.agents import db as store  # noqa: E402
from lighthouse.agents.organization import members as store_groups, scopes  # noqa: E402
from lighthouse.core import home  # noqa: E402
from lighthouse.agents.knowledge.agents import placement  # noqa: E402
from lighthouse.agents.knowledge.agents import home as view_home  # noqa: E402
from lighthouse.agents.model.agent import GroupId  # noqa: E402



@contextlib.contextmanager
def read_only(root: str) -> Generator[None, None, None]:
    """No write to the home while it lasts: agent.db's writes refused, and any database in `root` opened other than
    read-only (sqlite's mode=ro) refused -- each with sqlite3.OperationalError, which the readers take for nothing
    kept."""
    root = os.path.realpath(root)
    connect = sqlite3.connect

    def inside(path: str) -> bool:
        path = os.path.realpath(path)
        return path == root or path.startswith(root + os.sep)

    def guarded(database: Any, *args: Any, **kwargs: Any) -> sqlite3.Connection:
        name: Any = cast(Callable[[Any], Any], os.fspath)(database) if not isinstance(database, str) else database   # (text, or bytes)
        if name.startswith("file:"):
            path, _, query = name[len("file:"):].partition("?")
            if path not in ("", ":memory:") and "mode=ro" not in query and "mode=memory" not in query and inside(path):
                raise sqlite3.OperationalError(f"replay: read-only ({path})")
        elif name != ":memory:" and inside(name):
            raise sqlite3.OperationalError(f"replay: read-only ({name})")
        return connect(database, *args, **kwargs)

    def refused(*_args: Any, **_kwargs: Any) -> Any:
        raise sqlite3.OperationalError("replay: read-only (agent.db)")

    saved = store.write, store.transaction
    store.write = store.transaction = refused
    sqlite3.connect = guarded
    try:
        yield
    finally:
        sqlite3.connect = connect
        store.write, store.transaction = saved


def now_listed(group: Optional[GroupId] = None) -> Dict[str, Any]:
    """The home's agents now, by status, as the home lists them -- each group read alone, with the runtime's rows, their
    states from one follower that read the home once, as a platform's does: {agents, words: {the page's word: how
    many}, codes: {the reducer's StatusCode: how many}, seconds}."""
    began = time.time()
    follower = follow.Follower(keep=False, info=registry.info)
    follower.catch_up()
    given = view_home.Given(follower=follower,           # the home's reads given it, as the agent service's are
                            coordinator_names=scopes.names)
    words: Dict[str, int] = collections.Counter()
    codes: Dict[str, int] = collections.Counter()
    stored = sessions.stored()
    by_id = {s.agent.id: s for s in stored}
    merged = home.merged()
    for name in store_groups.group_names() + placement.alone_names():
        if group is not None and name != group:
            continue
        try:
            agents = view_home.group_agents(name, stored, given)
        except sqlite3.Error as exc:
            print(f"replay: {name} not read: {exc}", file=sys.stderr)
            continue
        now = time.time()
        states = follow.states(tail.HOME_SOURCE if merged else name, {a["channel"] for a in agents}, now, follower,
                               registry.info)
        for a in agents:
            words[a["status"]] += 1
            listed = by_id.get(a["channel"]) if a.get("session") is not None else None   # (the row it was read with)
            held = listed.now if listed is not None else None
            got, _ = reducer.as_read(states.get(a["channel"]), a["channel"], now, listed,
                                     reducer.Outside(alive=a.get("alive"), since=a.get("since"),
                                                     queued=bool(held is not None and held.queued)),
                                     info=registry.info)
            codes[got.status.value] += 1
    return {"agents": sum(words.values()), "words": dict(words), "codes": dict(codes), "seconds": time.time() - began}


def against_snapshot(group: Optional[GroupId] = None) -> Optional[Dict[str, Any]]:
    """Each agent's state in the snapshot a platform kept, set beside a replay of its database from the start to the
    snapshot's last row there, each as it stood when last stepped: {compared, agree, disagreements: [{source, agent,
    kept, replayed, row, fields}], pairs: {(kept, replayed): how many}}; None where no snapshot is kept."""
    with store.reading() as conn:
        if conn is None or not (store.has(conn, follow.STATES) and store.has(conn, follow.ROWS)):
            return None
        rows = dict(conn.execute(f"SELECT source, last_row FROM {follow.ROWS}").fetchall())
        kept = conn.execute(f"SELECT source, agent, state FROM {follow.STATES}").fetchall()
    by_source: Dict[str, Dict[str, reducer.AgentState]] = collections.defaultdict(dict)
    for source, agent, raw in kept:
        if source in rows and (group is None or source in (tail.HOME_SOURCE, group)):
            by_source[source][agent] = reducer.AgentState.from_dict(json.loads(raw))
    lines: List[Dict[str, Any]] = []
    compared = 0
    for source, theirs in by_source.items():
        conn = tail.opened(source)
        if conn is None:
            continue
        try:
            replayed = _replayed_to(conn, rows[source])
        finally:
            conn.close()
        for agent, s in theirs.items():
            mine = replayed.get(agent)
            if mine is None:
                continue
            compared += 1
            at = s.memory.now or 0.0
            from lighthouse.agents.model.state import says     # (as it runs: a tool, never an older process's)
            ours = says(reducer.seen(s, s.memory, at, info=registry.info))
            fresh = says(reducer.seen(mine, mine.memory, at, info=registry.info))
            ours.pop("v", None)
            fresh.pop("v", None)
            if ours != fresh:
                lines.append({"source": source, "agent": agent, "kept": ours["status"], "replayed": fresh["status"],
                              "row": s.memory.row, "fields": sorted(k for k in ours if ours[k] != fresh.get(k))})
    return {"compared": compared, "agree": compared - len(lines), "disagreements": lines,
            "pairs": collections.Counter((x["kept"], x["replayed"]) for x in lines)}


def _replayed_to(conn: sqlite3.Connection, last_row: int) -> Dict[str, reducer.AgentState]:
    """Every agent's state from the database's events up to row `last_row`."""
    out: Dict[str, reducer.AgentState] = {}
    after = 0
    while after < last_row:
        got = tail.events_after(conn, after, follow.BATCH)
        events = [e for e in got if e.row is not None and e.row <= last_row]
        for agent, theirs in follow.by_agent(events).items():
            out[agent] = reducer.step_all(out.get(agent), theirs, registry.info)
        if len(events) < follow.BATCH:
            break
        after = events[-1].row or after
    return out


# ---- the command

def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(prog="python tests/probe/replay.py",
                                     description=(__doc__ or "").split("\n\n")[0])
    parser.add_argument("--home", help="Lighthouse's home to read, ag's in it (default: LIGHTHOUSE_HOME, else ~/.lighthouse)")
    parser.add_argument("--group", help="one group's agents only")
    parser.add_argument("--show", type=int, default=50, help="the most disagreements printed (default 50)")
    args = parser.parse_args(argv)
    if args.home:
        home.point_at(args.home)
    with read_only(home.HOME):
        listed = now_listed(args.group)
        print(f"now: {listed['agents']} agents, read in {listed['seconds']:.1f}s")
        print(f"  as the home lists them: {_counts(listed['words'])}")
        print(f"  as the reducer has them: {_counts(listed['codes'])}")
        kept = against_snapshot(args.group)
        if kept is None:
            print("snapshot: none kept")
            return 0
        print(f"snapshot: {kept['compared']} agents, {kept['agree']} as a replay from the start says")
        for (theirs, mine), n in kept["pairs"].most_common():
            print(f"  kept {theirs} / replayed {mine}: {n}")
        for line in kept["disagreements"][:args.show]:
            print("   ", line)
    return 0


def _counts(by: Dict[str, int]) -> str:
    return ", ".join(f"{k} {v}" for k, v in sorted(by.items(), key=lambda kv: -kv[1])) or "-"


if __name__ == "__main__":
    sys.exit(main())
