"""home/: the home now, derived -- the agent layer's home with the parts' records folded in, one read shared by the
streams a change woke, patches by topic (application_layer/server/views/home.py, hub.py, sync/ (patch.py, topics.py,
records.py, versions.py), api/home.py's /api/home, api/stream.py's /api/stream, apps/home.py's home.read, home.watch,
apps.list, home.seen).

Rules held: /api/home and home.read the same home -- every group and its actors, each its state, session, avatar; what
the reader keeps; the harnesses; where a new actor starts; the apps' groups -- home.watch's first item the home whole,
then a change's item; /api/stream's events (`agent`, `home`) for an actor; apps.list the apps as listed; ui.all_actors
every group's actors, now first. Past the first item: each read's changes from the one sent before, `base` the `v`
before it, the records each change names (a folder, an actor saved, a task, a group hidden, a title, actors looked at
carried by the next change, an app's instance and its notifications), which applied to the home sent whole make the
home read now; home.watch's and home.read's `topics` (a change of another field sends nothing; a string's characters,
an object's keys, as Python iterated them; refusals); /api/stream's other actors (`also`: what is no pair left out),
their order -- the agent, the actors, the home -- and its home-patch; an `agent` that is no yes or no not found."""

import json
import re
import time

from ..session import answered


def _home(s) -> dict:
    return s.d.get("/api/home")


def scenario_the_home_read(s):
    """GET /api/home, and the system tier's home.read: the same."""
    s.http("GET", "/api/home")
    got = s.page("home.read", {})
    s.saw("home.read is /api/home", s.norm.value(got.get("value")) == s.norm.value(_home(s)))


def scenario_home_watch_whole_then_a_change(s):
    """home.watch: its first item (the home whole), then a change's (a title given)."""
    page = s.system()
    got = page.call("home.watch", {})
    if "stream" not in got:                                  # (refused: why, in its place)
        s.saw("its first item's keys", got)
        return
    first = page.item(got["stream"])
    s.saw("its first item's keys", sorted(first))
    page2 = s.system()
    page2.value("tree.rename", {"node": "group:g", "name": "Lab"})
    second = page.item(got["stream"])
    s.saw("then", {k: (sorted(v) if isinstance(v, dict) else v) for k, v in second.items()})
    page.panel.say({"cancel": got["stream"]})


def scenario_the_page_s_stream(s):
    """/api/stream?gatherer=g&channel=c1: its `agent` and `home` events; with agent=0, the home alone."""
    with s.d.stream("/api/stream?gatherer=g&channel=c1") as st:
        names = [st.next()[0], st.next()[0]]
    s.saw("its first events", names)
    with s.d.stream("/api/stream?gatherer=g&channel=c1&agent=0") as st:
        s.saw("asked for no agent", st.next()[0])


def scenario_apps_listed_and_every_actor(s):
    """apps.list; ui.all_actors' first item."""
    s.page("apps.list", {})
    s.stream("ui.all_actors", {}, items=1)


# -- the home's patches, past the first item (DESIGN.md, step 15.4: the patches' order and the shared read)

#: The home's records by kind (sync/records.py's HOME): the field each kind is held in, how each is keyed (None: a map's
#: keys), and the kinds it holds -- for `_applied`, the page's way of making a patch's home (home-patch.ts).
_KINDS = {"gatherers": ("name", {"agents": ("channel", {}), "apps": (None, {"notices": ("id", {})})}),
          "saved": (None, {}), "nodes": ("id", {}), "items": (None, {}),
          "seen": (None, {}), "harness_info": (None, {}), "app_groups": (None, {}), "instances": (None, {}),
          "app_requests": ("id", {})}
_PATHS = {"home": [], "group": ["gatherers"], "agent": ["gatherers", "agents"], "app": ["gatherers", "apps"],
          "notice": ["gatherers", "apps", "notices"], "node": ["nodes"], "item": ["items"], "saved": ["saved"],
          "seen": ["seen"],
          "harness": ["harness_info"], "app_group": ["app_groups"], "instance": ["instances"],
          "app_request": ["app_requests"]}


def _applied(home: dict, changes: list) -> dict:
    """`home` with a patch's `changes` made, as the page makes them (@lighthouse/protocol's applyHomePatch: the changes
    taken as the platform made them, unchecked)."""
    top: dict = {"change": None, "under": {}}
    for c in changes:
        node = top
        for field, key in zip(_PATHS[c["kind"]], c["id"]):
            node = node["under"].setdefault(field, {}).setdefault(key, {"change": None, "under": {}})
        node["change"] = c

    def rebuilt(holds: dict, value, node: dict):
        change = node["change"] or {}
        if "put" in change:
            return change["put"]
        if not change and not node["under"]:
            return value
        setting, unsetting = change.get("set", {}), change.get("unset", [])
        out = {f: v for f, v in value.items() if f not in unsetting}
        out.update(setting)
        for field, (key, inner) in holds.items():
            under = node["under"].get(field, {})
            if field not in setting and not under or field in unsetting or setting.get(field, 0) is None:
                continue
            held = value.get(field)
            olds = {} if held is None else dict(held) if key is None else {item[key]: item for item in held}
            keys = setting[field] if field in setting else [
                k for k in olds if not (k in under and (under[k]["change"] or {}).get("delete"))]
            items = [(k, rebuilt(inner, olds.get(k), under[k]) if k in under else olds[k]) for k in keys]
            out[field] = dict(items) if key is None else [item for _, item in items]
        return out
    return rebuilt(_KINDS, home, top)


def _without_now(changes: list) -> list:
    """The changes, the time the home was read at (`now`) left out: it is any."""
    out = []
    for c in changes:
        if c.get("kind") == "home" and "set" in c:
            c = {**c, "set": {k: v for k, v in c["set"].items() if k != "now"}}
            if not c["set"]:
                del c["set"]
            if set(c) == {"kind", "id"}:
                continue
        out.append(c)
    return out


def _now_aside(home: dict) -> dict:
    return {k: v for k, v in home.items() if k not in ("now", "v")}


def scenario_home_watch_patches_make_the_home(s):
    """home.watch past its first item: a folder made, an actor saved, another folder made (a task once: DESIGN.md step
    44, none made by hand now), a group hidden, actors looked at
    (home.seen: not rung, so carried by the next change's read, a title) -- each item's changes from the one sent
    before (`base`, the `v` before it; its own `v` later), which applied to the home sent whole make the home read
    now (`now` aside)."""
    page = s.system()
    got = page.call("home.watch", {})
    first = page.item(got["stream"])
    home, v = first["home"], first["v"]
    other = s.system()
    steps = [[("tree.make", {"name": "Bench"})],
             [("agents.save", {"group": "g", "channel": "c2", "saved": True})],
             [("tree.make", {"name": "Pair"})],
             [("tree.hide", {"node": "all", "choice": "hidden"})],
             [("home.seen", {"seen": [["g", "c1", 1700000000.5]]}), ("tree.rename", {"node": "group:g", "name": "Desk"})]]
    for calls in steps:
        for call, args in calls:
            other.value(call, args)
        item = page.item(got["stream"])
        s.saw(" then ".join(call for call, _ in calls), {
            "base is the v before": item["base"] == v, "v later": item["v"] > v,
            "changes": _without_now(item["changes"])})
        home, v = _applied(home, item["changes"]), item["v"]
    now = s.d.get("/api/home")
    s.saw("the patches make the home now", _now_aside(home) == _now_aside(now))
    page.panel.say({"cancel": got["stream"]})


def scenario_home_watch_by_topics(s):
    """home.watch {topics}: the home of those fields and `now`; a change of another field sends nothing, one of
    theirs its changes alone (sync/topics.py's changes_of). home.read {topics}: those fields; a string's characters,
    an object's keys, as Python iterated them; topics refused (no name, not text, not a list)."""
    page = s.system()
    got = page.call("home.watch", {"topics": ["nodes", "items"]})
    first = page.item(got["stream"])
    s.saw("its first item", {"keys": sorted(first["home"]), "nodes": first["home"].get("nodes"),
                             "items": first["home"].get("items")})
    other = s.system()
    other.value("agents.save", {"group": "g", "channel": "c1", "saved": True})     # not followed: nothing sent
    other.value("tree.make", {"name": "Shelf"})                                       # followed
    item = page.item(got["stream"])
    s.saw("then", {"base is the first": item["base"] == first["v"], "changes": _without_now(item["changes"])})
    page.panel.say({"cancel": got["stream"]})
    for topics in (["nodes"], ["nope"], "nodes", {"items": 1}):
        s.page("home.read", {"topics": topics}, label=f"home.read {topics!r}")
    for topics in ([""], [1], 5):
        s.page("home.read", {"topics": topics}, label=f"refused {topics!r}")
        s.stream("home.watch", {"topics": topics}, label=f"home.watch refused {topics!r}")


def scenario_the_page_s_stream_past_its_first(s):
    """/api/stream with `also`: the agent picked, each other actor (what is not a [gatherer, channel] pair left out),
    the home -- in that order -- then a change's home-patch, its base the v sent; with nothing named, the home alone;
    `agent` that is no yes or no: not found."""
    import urllib.parse
    also = urllib.parse.quote(json.dumps([["g", "c2"], ["g", "nope"], "not a pair", ["", "c1"]]))
    with s.d.stream(f"/api/stream?gatherer=g&channel=c1&also={also}") as st:
        got = [st.next() for _ in range(4)]
        s.saw("its first events", [n for n, _ in got])
        s.saw("the other actors", [[v["gatherer"], v["channel"], sorted(v["agent"])] for n, v in got if n == "actor"])
        home = next(v for n, v in got if n == "home")
        s.system().value("tree.make", {"name": "Stream shelf"})
        _, patch = st.next("home-patch")
        s.saw("then", {"base is the v sent": patch["base"] == home["v"], "changes": _without_now(patch["changes"])})
    with s.d.stream("/api/stream") as st:
        s.saw("with nothing named", st.next()[0])
    s.http("GET", "/api/stream?agent=maybe", label="agent maybe")


def scenario_an_app_in_the_home(s):
    """An app's instance opened, and a notification it sends then settles: the home's app_groups and instances, its
    group's open notifications -- as home.watch's patches bring them, and home.read and /api/home have them; apps.list
    of the group (its instances, the agents attached, its tasks)."""
    page = s.system()
    got = page.call("home.watch", {"topics": ["gatherers", "app_groups", "instances"]})
    home = page.item(got["stream"])["home"]
    inst = s.d.open("notepad", "g", s.work)
    s.http("POST", "/api/apps/notify", {"app": "notepad", "gatherer": "g", "instance": inst.id, "title": "Tea",
                                        "text": "is  ready", "key": "tea"})

    def group_apps(h):
        return next((g.get("apps") for g in h["gatherers"] if g["name"] == "g"), None)
    for _ in range(10):                                    # (the open and the notice: one patch or two)
        item = page.item(got["stream"])
        home = _applied(home, item["changes"])
        if inst.id in (home.get("instances") or {}) and inst.id in (group_apps(home) or {}):
            break
    s.saw("the home's", {"app_groups": home.get("app_groups"), "instances": home.get("instances"),
                         "apps": group_apps(home)})
    s.saw("/api/home's notifications", group_apps(s.d.get("/api/home")))
    s.http("POST", "/api/apps/notices/settle", {"gatherer": "g", "instance": inst.id, "which": "tea", "by": "user"})
    for _ in range(10):
        item = page.item(got["stream"])
        home = _applied(home, item["changes"])
        if not (group_apps(home) or {}).get(inst.id):
            break
    s.saw("settled", group_apps(home))
    page.panel.say({"cancel": got["stream"]})
    s.saw("/api/home's", {k: v for k, v in s.d.get("/api/home").items() if k in ("app_groups", "instances")})
    s.page("home.read", {"topics": ["app_groups", "instances"]})
    s.page("apps.list", {"group": "g"}, label="apps.list of g")


# -- names JavaScript takes for an array's index (DESIGN.md, step 15, section 5: keys in the same order)

def _index(key: str) -> bool:
    """`key` is a name JavaScript lists before the others in an object (an array index: "0", "10", not "01")."""
    return bool(re.fullmatch(r"0|[1-9][0-9]{0,9}", key)) and int(key) < 2 ** 32 - 1


def _ordered(v):
    """`v` with each object that has a key named as a number given its keys in their order, as `(keys in order)` --
    the comparison is of objects by their keys, so the order is said where JavaScript would set it otherwise -- and
    each `avatar_hello` said as whether there is one."""
    if isinstance(v, dict):
        out = {k: (_ordered(x) if k != "avatar_hello" else isinstance(x, str)) for k, x in v.items()}
        if any(_index(k) for k in v):
            out["(keys in order)"] = list(v)
        return out
    if isinstance(v, list):
        return [_ordered(x) for x in v]
    return v


#: the home's fields keyed by groups' names (or holding objects so keyed)
_KEYED = ("saved", "nodes", "items", "seen")


def _actors_in_made_order(said, order):
    """`lighthouse actors folders`' answer, each level's actors in `order` (their channels' places in it): it lists them
    the latest first, and two of a group made a moment apart are as late as each other only if their starts fell in
    one second (kept to the second) -- else the second one first, by where a second's turn fell."""
    def level(v):
        if isinstance(v, dict):
            return {k: (sorted(x, key=lambda a: order.get(a.get("channel") if isinstance(a, dict) else a, len(order)))
                        if k == "actors" and isinstance(x, list) else level(x)) for k, x in v.items()}
        if isinstance(v, list):
            return [level(x) for x in v]
        return v
    return level(said)


def _but_apps(listed, order=None):
    """An apps' listing but the manifests' (each app its name alone): its instances, those attached -- each instance's
    agents in `order` (their channels' places in it), not by their random ids: an agent's executor in a task of two
    agents (step 25) is attached to both --, its tasks."""
    if not isinstance(listed, dict):
        return listed
    out = {**listed, "apps": [a.get("name") for a in listed.get("apps") or []]}
    if order is not None and isinstance(listed.get("attached"), dict):
        out["attached"] = {i: sorted(cs, key=lambda c: order.get(c, len(order))) if isinstance(cs, list) else cs
                           for i, cs in listed["attached"].items()}
    return out


def scenario_groups_and_an_instance_named_as_numbers(s):
    """Groups named "10" and "9" beside "g", each with two new actors, a folder, a task, a title, a save and a look --
    made in g, 10, 9's order, "9" hidden and "g" shown, all three filed in a folder of groups, "9" then "10" placed
    in g's folder -- and an instance named "2" in "10" with a notification keyed
    "2": the home's fields keyed by groups, its groups and their actors (/api/home, home.read, home.watch's first item,
    then the changes of a look at an actor of each),
    the apps listed, `lighthouse groups`, an actor's folders, apps and `platform_ls` -- every object's keys
    in the Python server's order (`_ordered`), lists in its order."""
    for name in ("10", "9"):
        s.page("tree.make", {"name": name, "kind": "group"})
    made = {}
    for group in ("g", "10", "9"):
        # Each group's actors started in a second of their own: a session's start is kept to the second (sessions.py's
        # `timestamp`), and the home lists groups newest first by it, tied ones by name -- so "10"'s and "9"'s started
        # in one second listed "10" first, and in two, "9": either, by where a second's turn fell. Now "9" first.
        if made:
            time.sleep(1.05 - time.time() % 1)
        for k in range(2):
            if group == "9" and k:
                # ... and "9"'s two in two seconds, always: a loaded machine's start does that by chance, and every
                # listing of them that is by start alone (`lighthouse actors folders`' latest first) then flipped; each is
                # read in the order they were made (2026-12-09)
                time.sleep(1.05 - time.time() % 1)
            _, got = s.http("POST", "/api/sessions", {"gatherer": group, "cwd": s.work, "harness": "codex"})
            made.setdefault(group, []).append((got or {}).get("session_id"))
    folders = {}
    for group in ("g", "10", "9"):
        one, other = made[group]
        got = s.page("tree.make", {"name": f"In {group}"})
        folders[group] = (got.get("value") or {}).get("made")
        s.page("tree.task", {"group": group, "items": [one, other], "name": f"Task {group}"})
        s.page("tree.rename", {"node": f"group:{group}", "name": f"Title {group}"})
        s.http("POST", "/api/saved", {"gatherer": group, "channel": one, "saved": True})
        s.http("POST", "/api/seen", {"seen": [[group, one, 100]]})
    me = made["9"][0]
    inst = s.d.open("notepad", "10", s.work)
    s.http("POST", "/api/apps/rename", {"gatherer": "10", "instance": inst.id, "name": "2"})
    s.http("POST", "/api/apps/notify", {"app": "notepad", "gatherer": "10", "instance": inst.id, "title": "2",
                                        "text": "two", "key": "2"})
    s.page("tree.hide", {"node": folders["9"], "choice": "hidden"})
    s.page("tree.hide", {"node": folders["g"], "choice": "shown"})
    got = s.page("tree.make", {"name": "Shelf"})
    shelf = (got.get("value") or {}).get("made")
    for group in ("g", "10", "9"):
        s.page("tree.move", {"to": shelf, "nodes": [folders[group]]})
    s.page("tree.move", {"to": folders["g"], "nodes": [folders["9"]]})
    s.page("tree.move", {"to": folders["g"], "nodes": [folders["10"]]})

    # A group's actors in the order made: the agent layer lists them by their last activity, and two made a moment
    # apart with none tie, broken by timing (the same through either platform, which passes the order on).
    made_order = {sid: i for i, sid in enumerate(sid for group in ("g", "10", "9") for sid in made[group])}

    def keyed_fields(home):                     # (the home's objects keyed by group, and its groups and actors)
        return _ordered({**{k: v for k, v in (home or {}).items() if k in _KEYED},
                         "gatherers": [[g.get("name"), sorted((a.get("channel") for a in g.get("agents") or []),
                                                              key=lambda c: made_order.get(c, len(made_order)))]
                                       for g in (home or {}).get("gatherers") or []]})
    s.saw("/api/home", keyed_fields(s.d.get("/api/home")))
    with s._page() as page:
        s.saw("home.read", keyed_fields(page.call("home.read", {}).get("value")))
        got = page.call("home.watch", {})
        if "stream" in got:
            s.saw("home.watch's first", keyed_fields(page.item(got["stream"]).get("home")))
            s.http("POST", "/api/seen", {"seen": [[group, made[group][1], 200] for group in ("g", "10", "9")]})
            then = page.item(got["stream"])
            s.saw("then, each group's look", [[c.get("kind"), c.get("id")] for c in then.get("changes") or []
                                              if c.get("kind") != "home"])
            page.panel.say({"cancel": got["stream"]})
        s.saw("apps.list of 10", _ordered(_but_apps(page.call("apps.list", {"group": "10"}).get("value"), made_order)))
    for label, path, body in (("lighthouse groups list", "/api/groups/manage", {"op": "list"}),
                              ("lighthouse groups show 10", "/api/groups/manage", {"op": "show", "group": "10"}),
                              ("its apps", "/api/apps/agent", {"actor": me}),
                              ("platform_ls /", "/api/apps/agent/call",
                               {"actor": me, "tool": "platform_ls", "args": {"path": "/"}}),
                              ("platform_ls 10", "/api/apps/agent/call",
                               {"actor": me, "tool": "platform_ls", "args": {"path": "10"}})):
        status, got, _ = s.d.ask("POST", path, body, headers=s.carried(path, body))   # (an agent's: its run's token)
        if isinstance(got, dict) and isinstance(got.get("said"), list):     # (an actor's id, its first 8 letters)
            got = {**got, "said": [re.sub(r"^- [0-9a-f]{8} -- ", "- <actor> -- ", line) for line in got["said"]]}
        s.saw(label, [status, _ordered(got)])
    path, body = "/api/apps/agent/call", {"actor": me, "tool": "actors_folders", "args": {}}   # (actors_folders: 37.2)
    status, got, _ = s.d.ask("POST", path, body, headers=s.carried(path, body))
    s.saw("lighthouse actors folders", {"status": status, **_actors_in_made_order(answered(got), made_order)})
    s.saw("GET /api/apps?gatherer=10", _ordered(_but_apps(s.d.get("/api/apps?gatherer=10"), made_order)))
