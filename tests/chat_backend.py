"""Chat's backend's view and a turn's files (@lighthouse/turns, frontend/packages/turns: DESIGN.md "Step 11b: the plan") of a database
at a moment, for the tests: the backend run in Node (its driver.ts), its pages and bodies answered here from the
database by the agent layer's own reading (lighthouse/agents/knowledge/history/events.py, as AgentAPI's `events` and the
system tier answer them, through JSON), and the agent's own now made as the home makes it (`agent_now`: status.py's
`with_state` of the reducer replayed over the database and what is seen of the process).

    backend = Backend()
    got = backend.view(conn, channel, session, at, mode="follow")      # the backend's (driver.ts's modes)
    backend.files(conn, channel, turn, cwd)                              # a turn's files and commands
    differences(want, got)                                               # [] where two views agree

    view(conn, channel, session, now, turns_from, turns_to)              # one view read fresh, by one Backend kept for
    of(gatherer, channel, session, now)                                  # the tests (the group's database: as the
    files(gatherer, channel, turn, cwd)                                  # platform answers it)

`differences` compares views as JSON, every value's type its own (True is no 1), a number the same whether it was
written 1 or 1.0, and leaves out what each makes its own way: `version` (what tells a reader the view changed)."""

import json
import os
import subprocess
import sys
from typing import Any, List, Optional

import atexit
import time

from lighthouse.agents.execution.harnesses import registry
from lighthouse.agents.protocols.agent_api import EventPage
from lighthouse.agents.knowledge.agents import agent_records
from lighthouse.agents import log as agent_log
from lighthouse.agents.knowledge.agents import home_reads
from lighthouse.agents.knowledge.agents.home_reads import AgentRead
from lighthouse.agents.knowledge.agents import agents as view_agents
from lighthouse.agents.knowledge.state import status as view_status
from lighthouse.agents.knowledge.agents.records import Entry, wire
from lighthouse.agents.knowledge.history import events, turn_files
from lighthouse.agents.knowledge.agents import records as view_records
from lighthouse.agents import db as store

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TURNS = os.path.join(ROOT, "frontend", "packages", "turns")      # @lighthouse/turns: what Chat's backend makes its views with
DRIVER = os.path.join(TURNS, "src", "driver.ts")
PREVIEW = 4000                  # a page's preview, unless asked otherwise (the system tier's)
#: What each view makes its own way (module doc): left out of the comparison.
OWN = ("version", "_took")


def agent_now(conn, channel: str, session: Optional[dict], at: float, group: str = "g") -> dict:
    """The agent's own now, as AgentAPI's agent_now (status.py's `with_state` of its record) makes it -- of the reducer
    replayed over `conn` (follow.py's `replayed`) and what is seen of its process, the session's row `session`."""
    from lighthouse.agents.knowledge.state import follow
    state = follow.replayed(conn, [channel], registry.info).get(channel) if conn is not None and agent_log.CHANNEL in \
        agent_log.columns(conn, "events") else None
    from session_rows import listed
    row = listed(session) if session else None          # (the runtime's row, as the registry lists it)
    if conn is None:
        a = Entry(read=AgentRead(channel=channel, harness=(session or {}).get("harness")), session=session)
        view_status.with_state(a, None, at, lambda: None, row)
        return _now(group, a)
    process = home_reads.process_of(conn, channel)
    a = Entry(read=AgentRead(channel=channel, harness=agent_records.harness_in(conn, channel), alive=process.alive,
                             since=process.since), session=session)
    view_status.with_state(a, state, at, lambda: conn, row)
    return _now(group, a)


def _now(group: str, e) -> dict:
    """agents.now's answer of the agent's Entry (application_layer/server/apps/pane.py's `record_now`): its AgentNow's
    fields but its state's version, context and recap."""
    got = view_records.now_of(group, wire(e)).to_dict()
    for key in ("v", "context", "recap"):
        del got[key]
    return got



def turn_read(conn, channel: str, call: str, a: dict) -> dict:
    """A turn's files (`turn_files`) or one file of them (`turn_file`), as AgentAPI answers the backend's ask (the
    agent layer's turn_files.py, of the database `conn`)."""
    span = turn_files.Span(int(a["start"]), a.get("next"), int(a.get("floor") or 0), a.get("late"),
                           frozenset(a.get("left_out") or ()))
    if conn is None:
        return {"files": [], "commands": []} if call == "turn_files" else {"path": a.get("path"), "sources": None}
    if call == "turn_files":
        return turn_files.files(conn, channel, span, str(a.get("cwd") or ""))
    return turn_files.file(conn, channel, span, str(a.get("cwd") or ""), str(a["path"]))

def page(conn, channel: str, a: dict) -> dict:
    """agents.events' page (application_layer/server/apps/pane.py's `_events_page`, through AgentAPI's EventPage)."""
    preview = a.get("preview")
    got = events.page(conn, channel, after=int(a.get("after") or 0),
                      before=int(a["before"]) if a.get("before") is not None else None,
                      types=[str(t) for t in a["types"]] if a.get("types") is not None else None,
                      skip=[str(t) for t in a["skip"]] if a.get("skip") is not None else None,
                      limit=int(a.get("limit") or events.LIMIT),
                      preview=PREVIEW if preview is None else (max(0, int(preview)) or None),
                      reads_after=int(a["reads_after"]) if a.get("reads_after") is not None else None,
                      newest={str(k): int(v) for k, v in a["newest"].items()} if a.get("newest") is not None else None,
                      spans=bool(a.get("spans")),
                      uncut=[str(x) for x in a["uncut"]] if a.get("uncut") is not None else None,
                      tail=int(a["tail"]) if a.get("tail") is not None else None, openings=bool(a.get("openings")),
                      digests=bool(a.get("digests")))
    return EventPage.from_dict(got).to_dict()


class Backend:
    """Chat's backend's views, made by its driver in a Node process of their own (module doc)."""

    def __init__(self):
        self.proc = subprocess.Popen(["node", "--experimental-strip-types", "--no-warnings", DRIVER], cwd=TURNS,
                                     stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, bufsize=1)
        self.n = 0
        self.asked: List[dict] = []              # the pages and bodies the last request asked for

    def close(self) -> None:
        if self.proc.poll() is None:
            self.proc.stdin.close()
            try:
                self.proc.wait(10)
            except subprocess.TimeoutExpired:
                self.proc.kill()

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()

    def _send(self, msg: dict) -> None:
        self.proc.stdin.write(json.dumps(msg) + "\n")
        self.proc.stdin.flush()

    def request(self, conn, channel: str, msg: dict) -> Any:
        self.n += 1
        msg = dict(msg, id=self.n, agent=channel)
        self.asked = []
        self._send(msg)
        while True:
            line = self.proc.stdout.readline()
            if not line:
                raise RuntimeError(f"the backend's driver ended (exit {self.proc.poll()})")
            m = json.loads(line)
            if "ask" in m:
                self.asked.append({"call": m["call"], **(m.get("args") or {})})
                try:
                    if m["call"] == "events" and conn is None:          # (a group with no database yet)
                        value = EventPage.from_dict(events.empty(int((m["args"] or {}).get("after") or 0))).to_dict()
                    elif m["call"] == "events":
                        value = page(conn, channel, m["args"] or {})
                    elif m["call"] in ("turn_files", "turn_file"):
                        value = turn_read(conn, channel, m["call"], m["args"] or {})
                    elif m["call"] == "turn_counts":
                        a = m["args"] or {}
                        value = {"counts": [] if conn is None else turn_files.counts(
                            conn, channel, [int(r) for r in a["starts"]], a.get("end"), frozenset(a.get("left_out") or ()))}
                    else:
                        value = events.body(conn, channel, int(m["args"]["row"]), list(m["args"]["path"]))
                    self._send({"answer": m["ask"], "value": value})
                except Exception as exc:  # noqa: BLE001 - told the backend, as the platform tells an app
                    self._send({"answer": m["ask"], "error": repr(exc)})
            elif m.get("id") == msg["id"]:
                if "error" in m:
                    raise RuntimeError(f"the backend failed: {m['error']}")
                return m.get("value")

    def view(self, conn, channel: str, session: Optional[dict], at: float, mode: str = "follow",
             start: Optional[int] = None, stop: Optional[int] = None, now: Optional[dict] = None,
             tail: Optional[int] = None) -> dict:
        """The backend's view (driver.ts's modes); `now`, the agent's own now (AgentNow, JSON) where it was made
        already, else made here (`agent_now`: the reducer replayed over the channel). `tail`: a first read of what Chat
        draws ("drawn", "whole") holding that many of the latest turn's newest events whole (agent.ts's TAIL)."""
        now = agent_now(conn, channel, session, at) if now is None else now
        return self.request(conn, channel, {"op": "view", "at": at, "now": now, "mode": mode, "from": start,
                                            "to": stop, **({"tail": tail} if tail is not None else {})})

    def files(self, conn, channel: str, turn: Optional[int] = None, cwd: str = "", turns: bool = False,
              whole: bool = False) -> dict:
        """A turn's files and commands (keep.ts's `files`; None: the latest), the agent's view read on first:
        {turn, files, commands, home} -- and, `turns`, its view's latest turns (turns, turns_from, turns_count). Each
        file without its lines, as the list has it; `whole`, each with them too, as each is asked for (`fileLines`)."""
        got = self.request(conn, channel, {"op": "files", "turn": turn, "cwd": cwd, "turns": turns})
        if whole:
            for f in got.get("files") or []:
                one = self.request(conn, channel, {"op": "files", "turn": turn, "cwd": cwd, "path": f["path"]})
                f["sources"] = (one.get("file") or {}).get("sources") or f["sources"]
        return got

    def forget(self, channel: str) -> None:
        self.request(None, channel, {"op": "forget"})

    def kept(self, channel: str) -> Optional[dict]:
        return self.request(None, channel, {"op": "turns"})

    def save(self, channel: str, path: str) -> dict:
        """What the backend keeps of the agent written to `path` (as Chat's data folder holds it): {bytes, ms}."""
        return self.request(None, channel, {"op": "save", "path": path})

    def load(self, channel: str, path: str) -> dict:
        """What was kept of the agent read back from `path` (a backend started again): {loaded, ms}."""
        return self.request(None, channel, {"op": "load", "path": path})

    def memory(self) -> dict:
        return self.request(None, "", {"op": "memory"})

    def steps(self, tail: int, step: int) -> None:
        """What is kept moved on by `tail` and `step` turns (files.py's TAIL_TURNS, STEP_TURNS), as files.py's are."""
        self.request(None, "", {"op": "steps", "tail": tail, "step": step})


def _strict(a, b, path: str, out: List[str]) -> None:
    if isinstance(a, bool) or isinstance(b, bool) or a is None or b is None:
        if a is not b and not (isinstance(a, bool) and isinstance(b, bool) and a == b):
            out.append(f"{path}: {_short(a)} != {_short(b)}")
    elif isinstance(a, (int, float)) and isinstance(b, (int, float)):
        if a != b:
            out.append(f"{path}: {a!r} != {b!r}")
    elif isinstance(a, dict) and isinstance(b, dict):
        for k in sorted(set(a) | set(b)):
            if k not in a or k not in b:
                out.append(f"{path}.{k}: {'missing' if k not in a else _short(a[k])} != "
                           f"{'missing' if k not in b else _short(b[k])}")
            else:
                _strict(a[k], b[k], f"{path}.{k}", out)
    elif isinstance(a, list) and isinstance(b, list):
        if len(a) != len(b):
            out.append(f"{path}: {len(a)} items != {len(b)}")
        for i, (x, y) in enumerate(zip(a, b)):
            _strict(x, y, f"{path}[{i}]", out)
    elif type(a) is not type(b) or a != b:
        out.append(f"{path}: {_short(a)} != {_short(b)}")


def _short(v) -> str:
    s = json.dumps(v, default=str)
    return s if len(s) <= 160 else s[:157] + "..."


def differences(want: dict, got: dict, own=OWN) -> List[str]:
    """Where the backend's view (`got`) differs from chat_view's (`want`): [path: want != got], [] for none -- through
    JSON, as each reaches the panel, what each makes its own way (`own`) left out."""
    a = json.loads(json.dumps({k: v for k, v in want.items() if k not in own}))
    b = json.loads(json.dumps({k: v for k, v in got.items() if k not in own}))
    out: List[str] = []
    _strict(a, b, "", out)
    return out


#: What a turn held by its message alone shows (a first read's earlier turns, step 36's step 2): its message, and what
#: the agent layer counted of it -- the rest once it is read.
HELD = ("n", "row_id", "at", "text", "kind", "sender", "more", "calls")


def unfolded(view: dict) -> dict:
    """`view` with each run of a turn's replies it sent outlined (step 36's (B): @lighthouse/turns' outline.ts
    `foldOutlined`) put back as the panel puts them (view.ts's `unfold`): each its kind, type and sender alone; and
    each reply compared with one so (`OUTLINED`) by those alone."""
    out = dict(view)
    turns = []
    for t in view.get("turns") or []:
        rs = []
        for r in t.get("replies") or []:
            if r.get("kind") == "outlined":
                rs += [dict(s, after=r.get("after"), outline=True) for s, n in r.get("steps") or [] for _ in range(n)]
            else:
                rs.append(r)
        turns.append(dict(t, replies=rs) if rs != (t.get("replies") or []) else t)
    out["turns"] = turns
    return out


#: What a reply sent outlined holds (`unfolded`): what the panel folds and counts it by (its place among the
#: commands, `after`, its run's first's: the same run of steps).
OUTLINED = ("kind", "message_type", "id")


def held(want: dict, got: dict) -> tuple:
    """`want` and `got`, each turn `got` holds by its message alone (`bare`) compared by what it shows (HELD) -- the
    agent layer's count of its commands the same as the turn's read whole; whether it said anything, too."""
    w, g = dict(want), dict(got)
    w["turns"], g["turns"] = list(want.get("turns") or []), list(got.get("turns") or [])
    for i, t in enumerate(g["turns"]):
        rs = t.get("replies") or []
        if i < len(w["turns"]) and any(r.get("outline") for r in rs) and len(rs) == len(w["turns"][i].get("replies") or []):
            # each reply sent outlined (`unfolded`) by what it holds; a subagent's report from a turn held by its
            # message alone said to be so (heads.ts's `earlier`, as a first read says it)
            ws = [({k: r.get(k) for k in OUTLINED} if o.get("outline") else r)
                  for r, o in zip(w["turns"][i].get("replies") or [], rs)]
            gs = [({k: o.get(k) for k in OUTLINED} if o.get("outline") else o) for o in rs]
            w["turns"][i] = dict(w["turns"][i], replies=ws)
            g["turns"][i] = dict(t, replies=gs)
        if t.get("bare") and i < len(w["turns"]):
            whole = w["turns"][i]
            w["turns"][i] = {**{k: whole.get(k) for k in HELD}, "said": bool(whole.get("replies"))}
            g["turns"][i] = {**{k: t.get(k) for k in HELD}, "said": bool(t.get("replied"))}
    return w, g


#: What a turn's files are compared by (files.py's `files` beside the backend's): its turn, files, commands, home.
FILES = ("turn", "files", "commands", "home")


def files_differences(want: dict, got: dict) -> List[str]:
    """Where the backend's files of a turn (`got`) differ from files.py's (`want`): `differences` of FILES alone."""
    return differences({k: want.get(k) for k in FILES}, {k: got.get(k) for k in FILES})


_KEPT: List[Backend] = []


def backend() -> Backend:
    """The tests' one Backend, started once asked for, closed as the tests end."""
    if not _KEPT or _KEPT[0].proc.poll() is not None:
        _KEPT[:] = [Backend()]
        atexit.register(_KEPT[0].close)
    return _KEPT[0]


def view(conn, channel: str, session: Optional[dict] = None, now: Optional[float] = None,
         turns_from: Optional[int] = None, turns_to: Optional[int] = None) -> dict:
    """The backend's view of `conn`'s agent `channel` at `now` (None: now), read fresh, its earlier turns read: of its
    turns `turns_from` to `turns_to` (None: the latest WINDOW) -- what Chat's panel draws."""
    at = time.time() if now is None else now
    got = backend().view(conn, channel, session, at, mode="fresh", start=turns_from, stop=turns_to)
    got.pop("_took", None)
    return got


def of(gatherer: str, channel: str, session: Optional[dict] = None, now: Optional[float] = None,
       turns_from: Optional[int] = None, turns_to: Optional[int] = None) -> dict:
    """`view` of the group's database (store.py's, as the platform reads it); a group with none yet, its sends alone."""
    conn = store.group_db(gatherer)
    try:
        return view(conn, channel, session, now, turns_from, turns_to)
    finally:
        if conn is not None:
            conn.close()


def files(gatherer: str, channel: str, turn: Optional[int] = None, cwd: str = "", whole: bool = False) -> dict:
    """A turn's files and commands as Chat's backend makes them (None: the latest), with its view's latest turns --
    {turns, turns_from, turns_count, turn, files, commands, home}, as /api/files answered until step 15.0 -- of the group's database,
    read fresh."""
    conn = store.group_db(gatherer)
    if conn is None:
        return {"turns": [], "turn": None, "files": [], "commands": [], "home": os.path.expanduser("~"),
                "turns_from": 0, "turns_count": 0}
    try:
        be = backend()
        be.forget(channel)
        return be.files(conn, channel, turn, cwd, turns=True, whole=whole)
    finally:
        conn.close()


def changes(gatherer: str, channel: str, path: str, since: float, cwd: str = "") -> dict:
    """What the agent did to the file `path` since `since`, as Chat's backend makes it (docs.changes'): {path, changes,
    home} -- of the group's database, read fresh."""
    conn = store.group_db(gatherer)
    if conn is None:
        return {"error": f"no database for gatherer {gatherer!r}"}
    try:
        be = backend()
        be.forget(channel)
        return be.request(conn, channel, {"op": "changes", "path": path, "since": since, "cwd": cwd})
    finally:
        conn.close()


class Host:
    """An app host for the tests whose Chat backend is the driver (`files`, `changes`, `of`): what the platform asks of
    an agent's turns through its host (application_layer/server/chat_turns.py) answered of the group's database."""

    class Answer:
        def __init__(self, value, status: int = 200):
            self.status, self.body = status, json.dumps(value).encode("utf-8")

    def request(self, app: str, instance, method: str, path: str, query: dict, body: bytes) -> "Host.Answer":
        import re
        from urllib.parse import unquote
        m = re.match(r"^chat/([^/]+)(?:/(files|changes))?$", path)
        if app != "chat" or method != "GET" or m is None:
            return self.Answer({"error": "not_found", "message": f"{path}: no such route"}, 404)
        agent, what, group = unquote(m.group(1)), m.group(2), query.get("group", "")
        num = lambda k: int(query[k]) if query.get(k) not in (None, "") else None      # noqa: E731
        if what == "files":
            return self.Answer(files(group, agent, num("turn"), query.get("cwd", "")))
        if what == "changes":
            return self.Answer(changes(group, agent, query.get("path", ""), float(query.get("since") or 0),
                                       query.get("cwd", "")))
        return self.Answer(of(group, agent, None, None, num("from"), num("to")))


if __name__ == "__main__":
    print(__doc__, file=sys.stderr)
