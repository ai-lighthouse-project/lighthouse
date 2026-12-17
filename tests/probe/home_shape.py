"""A big home (big_home.py's) given what a real one holds besides its actors' events, for measuring the home's read on a
home shaped like a real one (home_speed.py): its actors in a dozen groups, some on their own, a session row for each, as
if each was started here, the apps opened in its groups and their notifications. Run by hand on a copy, not by the suite:

    python tests/probe/home_shape.py HOME [--groups 11] [--alone 40] [--apps 40] [--notices 3000] [--answers 60]
                                          [--seed 0]

HOME is Lighthouse's home, ag's in its ag/ (big_home.py's). Everything is written as the platform writes it: the groups made
and their actors moved by coordination's own calls (groups.py's `make`, `move`, `alone`: their `group` records, the
agent layer's rows), the sessions' rows as sessions.py keeps them (stopped, a turn each), the apps' records as the app
host records them (`app_opened`, `app_notified`, `app_notice_settled`, by AgentAPI's `insert`, the host's types), and
answers given from the page as actions.py records them (`answer_given`: a permission's, whose call no result carries),
each in a session of its middling or short ones.
Most notifications are settled, as the reader settles them; a few stay open."""

import argparse
import json
import os
import random
import secrets
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path[:0] = [ROOT, os.path.join(ROOT, "lighthouse", "sdk")]

APPS = ("notes", "files", "browser", "latex", "slack", "paper_news", "docwriter")
OPEN = 0.03                     # the share of notifications left open
ANSWERED_EVENTS = 20000         # an answer given in a session of at most this many events (none of the longest)


def shape(home: str, groups: int, alone: int, apps: int, notices: int, answers: int, seed: int) -> dict:
    os.environ["LIGHTHOUSE_HOME"] = home
    os.environ["LIGHTHOUSE_HOME"] = os.path.join(home)
    from lighthouse.agents.service.where import point_at
    point_at(home)
    from lighthouse.agents.model.ports import NoApplication
    from lighthouse.agents.service import handlers as agent_side
    from lighthouse.agents.organization import groups as coordination_groups
    from lighthouse.agents.execution.runtime.part import RUNTIME
    from lighthouse.agents.organization import members as store_groups
    from lighthouse.agents.knowledge.agents import placement
    from lighthouse.agents.execution.runtime import actions, sessions
    from lighthouse_interface.manifest import HOST_PROPERTIES, HOST_RECORDS

    def host_type(name: str) -> dict:
        """The host's record `name` as the platform declares it (its apps/event_writes.ts): the host's properties."""
        assert name in HOST_RECORDS, name
        return {"name": name, "properties": [{"name": n, "required": r, "identifies": i}
                                             for n, r, i in HOST_PROPERTIES]}
    from lighthouse.agents import db as store

    rnd = random.Random(seed)
    local = agent_side.build(False)
    made = coordination_groups.Groups(NoApplication(), RUNTIME)
    out = {}
    conn = store.group_db("big")
    try:
        big = sorted(placement.members(conn, "big") or ())
    finally:
        conn.close()
    rnd.shuffle(big)
    t = time.time()
    names = []
    per = max(1, len(big) // (groups + 3))           # the big group keeps about three groups' share
    for i in range(groups):
        name = made.make(f"Project {i + 1}")["group"]
        names.append(name)
        made.move("big", name, big[i * per:(i + 1) * per])
    out["groups_s"] = round(time.time() - t, 1)
    t = time.time()
    left = big[groups * per:]
    for ch in left[:alone]:
        made.alone("big", ch)
    out["alone_s"] = round(time.time() - t, 1)
    t = time.time()
    placed = placement.groups_now()
    rows = 0
    from lighthouse.agents.model.agent import Agent
    from lighthouse.agents.execution.runtime import agents
    for ch, group in placed.items():
        if agents.get(ch) is not None:
            continue
        agents.add(Agent(id=ch, group=group, started_in=group, harness="claude", cwd=f"/w/{group}",
                         permission_mode="auto", created_at=sessions.timestamp(), turns=1, status="stopped",
                         ended=time.time()))
        rows += 1
    out["sessions"], out["sessions_s"] = rows, round(time.time() - t, 1)
    t = time.time()
    every = ["big", *names, *(g for g in store_groups.group_names() if g not in names and g != "big")]
    instances = []
    for i in range(apps):
        group, app = every[i % len(every)], APPS[i % len(APPS)]
        inst = secrets.token_hex(8)
        instances.append((group, app, inst))
        payload = {"instance": {"id": inst, "app": app, "gatherer": group, "folder": None, "title": "", "data": {},
                                "name": ""}, "by": "user", "at": time.time()}
        local.insert(group, [{"type": "app_opened", "payload": payload}], properties={"app": app, "instance": inst},
                     types=[host_type("app_opened")])
    out["apps_s"] = round(time.time() - t, 1)
    t = time.time()
    chatty = [x for x in instances if x[1] in ("slack", "paper_news", "notes")] or instances
    by_group = {}
    for i in range(notices):
        group, app, inst = rnd.choice(chatty)
        nid = secrets.token_hex(6)
        events = [{"type": "app_notified", "payload": {"id": nid, "key": None, "title": f"A message {i}",
                                                       "text": "words " * rnd.randint(2, 30), "show": ["ag"],
                                                       "where": {"channel": "C0", "ts": str(i)}, "at": time.time()}}]
        if rnd.random() >= OPEN:
            events.append({"type": "app_notice_settled", "payload": {"id": nid, "how": "seen", "at": time.time()}})
        by_group.setdefault((group, app, inst), []).extend(events)
    for (group, app, inst), events in by_group.items():
        for k in range(0, len(events), 200):
            local.insert(group, events[k:k + 200], properties={"app": app, "instance": inst},
                         types=[host_type("app_notified"), host_type("app_notice_settled")])
    out["notices_s"] = round(time.time() - t, 1)
    t = time.time()
    conn = store.group_db("big")
    try:                                             # answered in a session of its middling or short ones
        sizes = dict(conn.execute("SELECT ifnull(p_channel, ''), count(*) FROM events GROUP BY 1").fetchall())
    finally:
        conn.close()
    fit = sorted(ch for ch in placed if sizes.get(ch, 0) <= ANSWERED_EVENTS)
    answered = rnd.sample(fit, min(answers, len(fit)))
    for ch in answered:                              # a permission answered: its call the platform's key
        actions.insert(placed[ch], [{"type": actions.ANSWER_GIVEN, "id": f"answer_given:{secrets.token_hex(8)}",
                                     "properties": {"channel": ch},
                                     "payload": {"at": time.time(), "call": f"permission:{secrets.token_hex(6)}",
                                                 "summary": "Yes", "expect": ["Yes"]}}])
    out["answers_s"] = round(time.time() - t, 1)
    local.shutdown()
    out.update(groups=len(names), alone=min(alone, len(left)), apps=len(instances), notices=notices,
               answers=len(answered))
    with open(os.path.join(home, "ag", "home_shape.json"), "w") as fh:
        json.dump(out, fh)
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("home")
    ap.add_argument("--groups", type=int, default=11)
    ap.add_argument("--alone", type=int, default=40)
    ap.add_argument("--apps", type=int, default=40)
    ap.add_argument("--notices", type=int, default=3000)
    ap.add_argument("--answers", type=int, default=60)
    ap.add_argument("--seed", type=int, default=0)
    a = ap.parse_args()
    print(json.dumps(shape(os.path.abspath(a.home), a.groups, a.alone, a.apps, a.notices, a.answers, a.seed), indent=1))
