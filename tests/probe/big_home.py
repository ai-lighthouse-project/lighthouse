"""A big home, made up, for measuring what the agent layer's reads of the home cost as it grows (home_speed.py): the home's
one database (ag's `merged`) holding a group of many actors -- a few long sessions of 100k events and more, a few dozen
middling ones, most short and long closed, some at work now -- and a few small groups beside it, up to a few million
rows. Run by hand, not by the suite (tests/test_home_kept.py builds a small one):

    python tests/probe/big_home.py HOME [--actors 400] [--long 3] [--long-events 150000] [--medium 40]
                                        [--medium-events 8000] [--short-events 1500] [--others 3] [--seed 0]

HOME must not exist yet. What it is made of is ag's own: a seed built with ag's hooks' calls (lighthouse/testing/
home.py's two recorded conversations, a Claude Code one and a Codex one, and an answer's records), whose event types,
properties and rows every actor's events are copies of, in turn -- each with its own channel, ids and times, the actors'
rows interleaved as they would be written -- with a model call per turn (its read in the read log, the newest read's
items too), its answer's parts and end, the files it touched, a `group` record placing it, and for some a name and a
recap. Seconds per million rows; HOME's size about a kilobyte a row."""

import argparse
import heapq
import json
import os
import random
import sqlite3

import sys
import time
import uuid
from datetime import datetime, timezone
from typing import Dict, Iterator, List, Optional, Tuple

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # tests/: its helpers
from joined import joined  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path[:0] = [ROOT, os.path.join(ROOT, "lighthouse", "sdk")]

GROUP = "big"
DAY = 86400.0
TURN = 24                       # events of the conversation per turn, about
CONTEXT = 3000                  # the most items the newest read of an actor holds


def _stamp(t: float) -> str:
    return datetime.fromtimestamp(t, timezone.utc).isoformat()


def seed(home: str) -> None:
    """The seed: lighthouse/testing/home.py's home, in the home's one database, and an answer's records of one of
    its actors (ag's own inserts: the types and properties they declare)."""
    from lighthouse.testing import home as homes
    homes.build(home, GROUP, homes.ACTORS, f"/w/{GROUP}")       # (the home's one log: every home's, step 21)
    from context_lines import serve
    from context_lines import server_for
    from lighthouse.agents.execution.harnesses import records
    import io
    server = server_for()
    channel = homes.ACTORS[0][0]
    said = records.reply_parts("seed-answer", [{"type": "agent_message", "payload": {"text": "Done."}, "text": "Done."}])
    said += [records.reply_end("seed-answer", "end_turn"),
             {"type": "file_touched", "id": "touched:seed", "payload": {"path": "/w/big/a.py", "how": "edit"}}]
    out = io.StringIO()
    serve(server, [json.dumps({"op": "insert", "id": 1, "gatherer": GROUP, "properties": {"channel": channel},
                               "events": said})], out)


class Actor:
    def __init__(self, i: int, n: int, start: float, end: float, harness: str, rnd: random.Random):
        self.i, self.n, self.start, self.end, self.harness = i, n, start, end, harness
        self.channel = str(uuid.UUID(int=rnd.getrandbits(128), version=4))
        self.cwd = f"/w/{GROUP}/{i % 23}"
        self.named = rnd.random() < 0.5
        self.recapped = rnd.random() < 0.3
        self.running = False


def plan(actors: int, long: int, long_events: int, medium: int, medium_events: int, short_events: int,
         now: float, rnd: random.Random) -> List[Actor]:
    """Who is in the big group: `long` sessions of about `long_events` events, `medium` of about `medium_events`, the
    rest short (up to `short_events`); a few of each at work now (their last turn not over), the rest closed."""
    out = []
    for i in range(actors):
        if i < long:
            n = int(long_events * rnd.uniform(0.8, 1.3))
            start, end = now - rnd.uniform(20, 30) * DAY, now - rnd.uniform(0, 600)
        elif i < long + medium:
            n = int(medium_events * rnd.uniform(0.4, 1.6))
            start = now - rnd.uniform(2, 25) * DAY
            end = start + rnd.uniform(0.2, 2) * DAY
        else:
            n = int(rnd.uniform(40, short_events))
            start = now - rnd.uniform(0.1, 30) * DAY
            end = start + rnd.uniform(0.01, 0.3) * DAY
        a = Actor(i, n, start, min(end, now - 5), "codex" if rnd.random() < 0.3 else "claude", rnd)
        a.running = i < long or rnd.random() < 0.02
        if a.running:
            a.end = now - rnd.uniform(1, 120)
        out.append(a)
    return out


def build(home: str, actors: int = 400, long: int = 3, long_events: int = 150_000, medium: int = 40,
          medium_events: int = 8000, short_events: int = 1500, others: int = 3, seed_no: int = 0,
          now: Optional[float] = None, say=print) -> Dict[str, object]:
    """The home (module doc), made at `home` (Lighthouse's, the context side's too: step 21): {"group", "channels" (the big group's, by
    kind: long, running, all), "rows"}."""
    began = time.time()
    rnd = random.Random(seed_no)
    now = time.time() if now is None else now
    seed(home)
    ag = home                                         # the context side's home: Lighthouse's own (step 21)
    db = os.path.join(ag, "log.db")
    conn = joined(db)                                 # the log, the context side's database attached
    conn.execute("PRAGMA synchronous = OFF")
    types = {name: tid for tid, name in conn.execute("SELECT event_type_id, name FROM event_types")}
    cols = [r[1] for r in conn.execute("PRAGMA table_info(events)")]
    props = [c for c in cols if c.startswith("p_")]
    read_cols = {r[1] for r in conn.execute("PRAGMA table_info(_reads)")}
    templates = {}                                       # harness -> its conversation's rows
    from lighthouse.testing import home as homes
    for channel, harness, *_ in homes.ACTORS:
        rows = conn.execute(f"SELECT e.event_type_id, e.event_id, e.payload_json, e.tokens, e.text, "
                            f"{', '.join('e.' + p for p in props)} FROM events e JOIN event_types t USING (event_type_id) "
                            f"WHERE e.p_channel = ? AND t.name NOT IN ('model_call', 'group', 'name', 'recap', "
                            f"'reply_part', 'reply_end', 'file_touched') ORDER BY e.row_id", (channel,)).fetchall()
        templates[harness] = rows
    user_type = types["user_message"]
    record = {name: conn.execute(f"SELECT e.payload_json, e.tokens, e.text FROM events e WHERE e.event_type_id = ? "
                                 f"ORDER BY e.row_id DESC LIMIT 1", (types[name],)).fetchone()
              for name in ("reply_part", "reply_end", "file_touched")}
    big = plan(actors, long, long_events, medium, medium_events, short_events, now, rnd)
    small = []
    for g in range(others):
        for k in range(5):
            a = Actor(actors + g * 5 + k, int(rnd.uniform(40, 800)), now - rnd.uniform(1, 10) * DAY, 0, "claude", rnd)
            a.end, a.group = a.start + rnd.uniform(0.01, 0.2) * DAY, f"small{g + 1}"
            small.append(a)
    for a in big:
        a.group = GROUP
    everyone = big + small
    for g in {a.group for a in small}:
        os.makedirs(os.path.join(ag, "groups"), exist_ok=True)
        with open(os.path.join(ag, "groups", g + ".toml"), "w") as fh:
            fh.write('policy = "proactive_context_manager"\n')
    row = conn.execute("SELECT max(row_id) FROM events").fetchone()[0]
    read = conn.execute("SELECT coalesce(max(read_id), 0) FROM _reads").fetchone()[0]
    ins = (f"INSERT INTO events (row_id, inserted_at, event_id, event_type_id, payload_json, tokens, text, "
           f"{', '.join(props)}) VALUES ({', '.join('?' * (7 + len(props)))})")
    pcol = {p: i for i, p in enumerate(props)}
    read_ins = ("INSERT INTO _reads (read_id, read_at, row_id, manager, est_tokens, real_tokens, limit_tokens, "
                "sent_tokens, p_channel, p_cwd) VALUES (?, ?, ?, 'proactive_context_manager', ?, ?, 200000, ?, ?, ?)")

    def events_of(a: Actor) -> Iterator[Tuple[float, int, Actor, int]]:
        step = (a.end - a.start) / max(1, a.n)
        for k in range(a.n):
            yield a.start + k * step, a.i, a, k

    batch, reads, last_read, newest_rows = [], [], {}, {}
    channel_rows: Dict[str, List[int]] = {}
    total = 0

    def flush():
        conn.executemany(ins, batch)
        conn.executemany(read_ins, reads)
        batch.clear()
        reads.clear()

    def put(t, a, type_id, event_id, payload, tokens, text, values):
        nonlocal row, total
        row += 1
        total += 1
        v = [None] * len(props)
        for p, x in values.items():
            if p in pcol:
                v[pcol[p]] = x
        batch.append((row, _stamp(t), event_id, type_id, payload, tokens, text, *v))
        return row

    for a in everyone:
        put(a.start - 1, a, types["group"], f"group:{a.channel}:first", json.dumps({"group": a.group}), 5, None,
            {"p_channel": a.channel})
    for t, _, a, k in heapq.merge(*(events_of(a) for a in everyone)):
        tpl = templates[a.harness]
        tid, eid, payload, tokens, text, *pv = tpl[k % len(tpl)]
        values = dict(zip(props, pv))
        values.update(p_channel=a.channel, p_cwd=a.cwd)
        r = put(t, a, tid, f"{eid}:{k}", payload, tokens, text, values)
        rows = channel_rows.setdefault(a.channel, [])
        rows.append(r)
        if len(rows) > CONTEXT:
            del rows[:-CONTEXT]
        last_turn = k >= a.n - TURN
        if tid == user_type or k % TURN == 0:                                   # a turn's call
            read += 1
            reads.append((read, _stamp(t), r, rnd.randint(20000, 150000), rnd.randint(20000, 150000),
                          rnd.randint(20000, 150000), a.channel, a.cwd))
            last_read[a.channel] = read
            put(t, a, types["model_call"], f"call:{a.channel}:{k}",
                json.dumps({"kind": "turn", "harness": a.harness, "version": "1"}), 20, None,
                {"p_channel": a.channel, "p_read_id": read})
        if k % TURN == TURN - 1 and not (a.running and last_turn):              # its answer's records
            answer = f"{a.channel}:a{k}"
            for name, suffix, extra in (("reply_part", ":0", {}), ("reply_end", ":end", {})):
                p, tok, txt = record[name]
                put(t, a, types[name], answer + suffix, p, tok, txt, {"p_channel": a.channel, "p_answer_id": answer})
            if k % (TURN * 3) == TURN - 1:
                p, tok, txt = record["file_touched"]
                put(t, a, types["file_touched"], f"touched:{a.channel}:{k}", p, tok, txt, {"p_channel": a.channel})
        if len(batch) >= 20000:
            flush()
            if total % 200000 < 20000:
                say(f"  {total} events")
    for a in everyone:
        if a.named:
            put(a.end, a, types["name"], f"name:{a.channel}", json.dumps({"text": f"Actor {a.i}", "by": "user"}), 5, None,
                {"p_channel": a.channel})
        if a.recapped:
            put(a.end, a, types["recap"], f"recap:{a.channel}", json.dumps({"text": f"What actor {a.i} did."}), 8, None,
                {"p_channel": a.channel})
    flush()
    items = []
    stays = ("INSERT INTO _stays (context_id, position, row_id, from_read) "        # each its context's open stay
             "SELECT context_id, ?, ?, read_id FROM _reads WHERE read_id = ?")
    for ch, r in last_read.items():                                             # the newest read's context
        items.extend((pos, row_id, r) for pos, row_id in enumerate(channel_rows.get(ch, [])))
        if len(items) > 50000:
            conn.executemany(stays, items)
            items.clear()
    conn.executemany(stays, items)
    conn.commit()
    count = conn.execute("SELECT count(*) FROM events").fetchone()[0]
    conn.close()
    say(f"{home}: {len(everyone)} actors, {count} events, {read} reads in {time.time() - began:.0f}s")
    return {"group": GROUP, "rows": count,
            "long": [a.channel for a in big if a.n >= long_events * 0.5],
            "running": [a.channel for a in big if a.running],
            "channels": [a.channel for a in big]}


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("home")
    ap.add_argument("--actors", type=int, default=400)
    ap.add_argument("--long", type=int, default=3)
    ap.add_argument("--long-events", type=int, default=150_000)
    ap.add_argument("--medium", type=int, default=40)
    ap.add_argument("--medium-events", type=int, default=8000)
    ap.add_argument("--short-events", type=int, default=1500)
    ap.add_argument("--others", type=int, default=3)
    ap.add_argument("--seed", type=int, default=0)
    a = ap.parse_args()
    if os.path.exists(a.home):
        raise SystemExit(f"{a.home} exists already")
    os.environ["LIGHTHOUSE_HOME"] = os.path.abspath(a.home)
    got = build(os.path.abspath(a.home), a.actors, a.long, a.long_events, a.medium, a.medium_events, a.short_events,
                a.others, a.seed)
    with open(os.path.join(a.home, "big_home.json"), "w") as fh:
        json.dump(got, fh)
