"""places/: where things are -- groups' titles, the list's folders and the folders of groups, tasks, coordinators over
folders, app instances opened, named, attached, detached, closed, and who may use what
(application_layer/server/titles.py, folders/ (calls.py, in_groups.py, of_groups.py, groups.py, manage.py, actors.py,
coordinators.py), tasks.py, task_links.py, home_instances.py, access.py, app_policy.py, coordinator_over.py;
apps/organize.py's calls; api/home.py's and api/sessions.py's routes; `platform_ls`).

Rules held: a folder made, renamed, filed into, moved, deleted -- one tree, no group a place in it (step 35's untie);
a group named as a place refused; a refusal answered {error} 400; tasks: items added to a task, renamed, taken out; an
instance opened (one per folder for an app with one), named, attached (its agent put in its task), detached, closed;
`lighthouse groups` read and changed by name, each change said; a move's and a merge's plan; `lighthouse actors`' folder
operations; `platform_ls` walked as an agent walks it. A folder closed (its actors closed, those not run here said) and
reopened; a task's actors moved to another group together, the task with them; a folder's actors put in a new group
and that group merged back, nothing in the list moving; an actor on its own and back. (Step 35) A folder's group
setting: set to another group, to on its own, unset."""


def scenario_folders(s):
    """The list's folders (tree.*): made, renamed, filed into, moved, removed, and refusals -- a group named as a place
    among them (S2 of step 35's untie: a group is no place in the list)."""
    made = s.page("tree.make", {"name": "  Paper   revisions "})
    paper = (made.get("value") or {}).get("made") or "folder:1"
    made = s.page("tree.make", {"name": "Figures", "parent": paper})
    figures = (made.get("value") or {}).get("made") or "folder:2"
    s.page("tree.rename", {"node": figures, "name": "Plots"})
    s.page("tree.move", {"to": figures, "items": ["c1"], "group": "g"})
    s.page("tree.move", {"to": "all", "nodes": [figures]})
    s.page("tree.remove", {"node": paper})
    s.page("tree.make", {"name": "Notes", "parent": "group:g"}, label="a group is no place")
    s.page("tree.rename", {"node": "folder:999", "name": "x"}, label="no such folder")
    s.page("tree.make", {"name": "Shelf"})
    s.page("tree.rename", {"node": "group:g", "name": "Lab"})


def scenario_tasks(s):
    """POST /api/tasks: add (a task made of an actor and another), rename, out; tasks.* the same."""
    _, got = s.http("POST", "/api/tasks", {"gatherer": "g", "do": "add", "to": "c1", "items": ["c2"]})
    tid = (got or {}).get("task")
    s.http("POST", "/api/tasks", {"gatherer": "g", "do": "rename", "id": tid, "to": "Trip"})
    s.page("tree.rename", {"node": f"task:{tid}", "name": ""})
    s.http("POST", "/api/tasks", {"gatherer": "g", "do": "out", "channels": ["c2"]})
    s.http("POST", "/api/tasks", {"gatherer": "g", "do": "nope"}, label="a refusal")


def scenario_titles_and_groups_by_name(s):
    """A group's title (tree.rename); `lighthouse groups` (/api/groups/manage): list, show, rename, a mistake."""
    s.page("tree.rename", {"node": "group:g", "name": "  Lab   work\n"})
    s.http("POST", "/api/groups/manage", {"op": "list"})
    s.http("POST", "/api/groups/manage", {"op": "show", "group": "g"})
    s.http("POST", "/api/groups/manage", {"op": "rename", "group": "g", "title": "Lab", "dry_run": True})
    s.http("POST", "/api/groups/manage", {"op": "nope"}, label="no such command")


def scenario_groups_moved_and_merged_planned(s):
    """A new group (tree.make); an actor filed in it, its group kept (tree.move, step 35: nothing to ask); the plans of
    putting an actor in it and of merging it (tree.regroup: plan, items and from_group)."""
    made = s.page("tree.make", {"name": "Other", "kind": "group"})
    other = ((made.get("value") or {}).get("made") or "group:Other").split(":", 1)[1]
    s.page("tree.move", {"to": "all", "items": ["c1"], "group": "g", "plan": True})
    s.page("tree.regroup", {"to": other, "items": ["c1"], "plan": True})
    s.page("tree.regroup", {"to": "g", "from_group": other, "plan": True})
    s.page("tree.move", {"to": f"group:{other}", "items": ["c2"], "group": "g"}, label="a group is no place")
    home = s.d.get("/api/home")
    s.saw("where each actor is", sorted((g["name"], a["channel"]) for g in home["gatherers"] for a in g["agents"]))


def scenario_a_folder_closed_and_reopened(s):
    """tree.close: every actor in it closed (one the platform runs none of left open, said why), its folders marked
    closed; tree.reopen; no such folder, and a node not a folder, refused."""
    s.page("tree.close", {"node": "folder:2"})
    s.page("tree.reopen", {"node": "folder:2"})
    s.page("tree.close", {"node": "folder:999"}, label="no such folder")
    s.page("tree.close", {"node": "group:g"}, label="not a folder")


def _actors(s, actor, op, args=None, label=None):
    """`lighthouse actors <op>` of a list's folders, as the command asks it since step 37.2 (session.py's `actors`)."""
    return s.list_op(actor, op, args, label)


def scenario_lighthouse_actors_of_an_actor(s):
    """`lighthouse actors` of an actor started here: a folder made with its path, actors moved into it, saved into a
    folder (made if new), unsaved, a folder renamed, moved to the top, deleted; the folders after; mistakes."""
    _, made = s.http("POST", "/api/sessions", {"gatherer": "g", "cwd": s.work, "harness": "codex"})
    me = (made or {}).get("session_id")
    _actors(s, me, "folder", {"do": "new", "name": "Drafts/Week 1"})
    _actors(s, me, "move", {"refs": ["c1"], "folder": "Drafts"})
    _actors(s, me, "save", {"ref": "c1", "folder": "Drafts/Week 2"})
    _actors(s, me, "unsave", {"ref": "c1"})
    _actors(s, me, "folder", {"do": "rename", "name": "Drafts/Week 1", "to": "Week one"})
    _actors(s, me, "folder", {"do": "move", "name": "Drafts/Week one", "to": "top"})
    _actors(s, me, "folder", {"do": "delete", "name": "Week one"})
    _actors(s, me, "folders", label="the folders after")
    _actors(s, me, "folder", {"do": "frob", "name": "Drafts"}, label="no such do")
    _actors(s, me, "folder", {"do": "rename", "name": "Nowhere", "to": "x"}, label="no such folder")
    _actors(s, me, "move", {"refs": ["c1"], "folder": "a/b/"}, label="made on the way")


def scenario_a_task_moves_with_its_actors(s):
    """Two actors of one task (tree.task), one put in another group (tree.regroup): its task's other item with it, the
    task the other group's; then back, and out of it again."""
    s.page("tree.regroup", {"to": "Other", "items": ["c1"]})
    s.page("tree.task", {"group": "Other", "items": ["c2", "c1"], "name": "Pair"})
    s.page("tree.regroup", {"to": "g", "items": ["c1"]})
    s.http("POST", "/api/tasks", {"gatherer": "g", "do": "rename", "id": 2, "to": "Pair, moved"})
    s.page("tree.move", {"to": "all", "items": ["c2"], "group": "g"})
    s.page("tree.task", {"group": "g", "items": ["c1", "c1"]}, label="no item to add")


def scenario_groups_split_placed_and_merged(s):
    """(Step 35) A folder's group setting with what is in it moved (tree.set_group, `move`); that group merged into
    another (tree.regroup from_group: plan, then made), nothing in the list moving; a group no place to put a folder in,
    nor made a folder of (`lighthouse groups folder ... parent`); an actor on its own (tree.regroup to "self:"), and back
    (`lighthouse groups actor`); refusals."""
    made = s.page("tree.make", {"name": "Side"})
    side = (made.get("value") or {}).get("made")
    s.page("tree.move", {"to": side, "items": ["c2"], "group": "g"})
    made = s.page("tree.make", {"name": "Lab side", "kind": "group"})
    lab = ((made.get("value") or {}).get("made") or "group:Lab_side").split(":", 1)[1]
    s.page("tree.set_group", {"node": side, "group": lab, "move": True, "plan": True})
    s.page("tree.set_group", {"node": side, "group": lab, "move": True})
    s.page("tree.regroup", {"to": "g", "from_group": lab, "plan": True})
    s.page("tree.regroup", {"to": "g", "from_group": lab})
    s.page("tree.make", {"name": "Own", "kind": "group"})
    s.page("tree.move", {"to": "all", "nodes": ["group:Own"]}, label="a group is no node to move")
    s.http("POST", "/api/groups/manage", {"op": "folder", "path": "Side", "to": "parent"}, label="no group above")
    s.http("POST", "/api/tasks", {"gatherer": "g", "do": "out", "items": ["c1"]})
    s.page("tree.regroup", {"to": "self:", "items": ["c1"]})
    s.http("POST", "/api/groups/manage", {"op": "list"}, label="the groups, one actor on its own")
    s.http("POST", "/api/groups/manage", {"op": "actor", "actor": "c1", "to": "folder"})
    s.page("tree.regroup", {"to": "g", "from_group": "g"}, label="merged into itself")
    s.page("tree.set_group", {"node": "folder:999", "group": "g"}, label="no such folder")


def scenario_an_instance_s_place(s):
    """Notepad opened (one per folder: the same again), named, its agent attached (put in its task), detached,
    closed; Scribe's (access "task") agents."""
    _, a = s.http("POST", "/api/apps/open", {"app": "notepad", "gatherer": "g", "folder": s.work})
    s.http("POST", "/api/apps/open", {"app": "notepad", "gatherer": "g", "folder": s.work}, label="again")
    iid = (a or {}).get("id")
    s.http("POST", "/api/apps/rename", {"gatherer": "g", "instance": iid, "name": "Shopping"})
    s.http("POST", "/api/apps/attach", {"gatherer": "g", "instance": iid, "channel": "c1"})
    s.http("GET", "/api/apps?gatherer=g", label="the group's instances")
    s.http("POST", "/api/apps/detach", {"gatherer": "g", "instance": iid, "channel": "c1"})
    s.http("POST", "/api/apps/close", {"gatherer": "g", "instance": iid})
    s.http("POST", "/api/apps/open", {"app": "nope", "gatherer": "g"}, label="no such app")
    s.http("POST", "/api/apps/attach", {"gatherer": "g", "instance": "0" * 16, "channel": "c1"}, label="no such instance")


def scenario_lighthouse_actors_and_platform_ls(s):
    """`lighthouse actors` of an actor the platform started (the lighthouse app's actors_<op>): folders, a folder made and an
    actor moved into it, saved, a mistake; one not started here; `platform_ls` as it walks it."""
    _, made = s.http("POST", "/api/sessions", {"gatherer": "g", "cwd": s.work, "harness": "codex"})
    me = (made or {}).get("session_id")
    _actors(s, me, "folders")
    _actors(s, me, "folder", {"do": "new", "path": "Drafts"})
    _actors(s, me, "move", {"actors": ["c2"], "folder": "Drafts"})
    _actors(s, me, "save", {"actors": ["c2"]})
    _actors(s, me, "nope", label="no such op")
    _actors(s, "c1", "folders", label="not started here")
    for path in ("", "/", "Drafts", "g"):
        s.http("POST", "/api/apps/agent/call", {"actor": me, "tool": "platform_ls", "args": {"path": path}},
               label=f"platform_ls {path!r}")


def scenario_a_folder_s_group_setting(s):
    """(Step 35) tree.set_group: a folder given another group, then on its own, then unset; a group named as a node
    refused (no place in the list); no such group, folder or node refused, and nothing moved."""
    made = s.page("tree.make", {"name": "Side", "kind": "group"})
    side = ((made.get("value") or {}).get("made") or "group:Side").split(":", 1)[1]
    made = s.page("tree.make", {"name": "Starts"})
    drafts = (made.get("value") or {}).get("made") or "folder:1"
    s.page("tree.set_group", {"node": drafts, "group": side})
    s.page("tree.set_group", {"node": drafts, "group": "self:"})
    s.page("tree.set_group", {"node": drafts})
    s.page("tree.set_group", {"node": "group:g", "group": side}, label="a group is no place")
    s.page("tree.set_group", {"node": drafts, "group": "nope"}, label="no such group")
    s.page("tree.set_group", {"node": "folder:999", "group": "g"}, label="no such folder")
    s.page("tree.set_group", {"node": "task:1", "group": "g"}, label="neither a folder nor a group")
    home = s.d.get("/api/home")
    s.saw("how many actors each group has", sorted((g["name"], len(g["agents"])) for g in home["gatherers"]))


def scenario_regrouped_where_it_is(s):
    """(Step 35) tree.regroup: an actor put in another group, kept where it is filed (its plan first); one in no group
    refused. Then a folder's setting with `move`: its plan, and what is under it moved, each where it is."""
    made = s.page("tree.make", {"name": "Elsewhere", "kind": "group"})
    other = ((made.get("value") or {}).get("made") or "group:Elsewhere").split(":", 1)[1]
    made = s.page("tree.make", {"name": "Kept here"})
    kept = (made.get("value") or {}).get("made") or "folder:1"
    s.page("tree.move", {"to": kept, "group": "g", "items": ["c1"]})
    s.page("tree.regroup", {"items": ["c1"], "to": other, "plan": True})
    s.page("tree.regroup", {"items": ["c1"], "to": other})
    home = s.d.get("/api/home")
    s.saw("c1's group, and where it is filed",
          [[g["name"] for g in home["gatherers"] if any(a["channel"] == "c1" for a in g["agents"])],
           (home.get("items") or {}).get("c1") == kept])
    s.page("tree.regroup", {"items": ["nope"], "to": other}, label="in no group")
    s.page("tree.set_group", {"node": kept, "group": "g", "move": True, "plan": True})
    s.page("tree.set_group", {"node": kept, "group": "g", "move": True})
    home = s.d.get("/api/home")
    s.saw("c1's group again, and where it is filed",
          [[g["name"] for g in home["gatherers"] if any(a["channel"] == "c1" for a in g["agents"])],
           (home.get("items") or {}).get("c1") == kept])


def scenario_group_settings_by_name(s):
    """(Step 35) `lighthouse groups` (/api/groups/manage): set a folder's group setting by path (said first, --dry-run;
    unset), with `move`; an actor put in another group by name, staying where it is filed; an app window by no id;
    mistakes."""
    made = s.page("tree.make", {"name": "Named"})
    named = (made.get("value") or {}).get("made") or "folder:1"
    s.page("tree.move", {"to": named, "group": "g", "items": ["c2"]})
    s.page("tree.make", {"name": "Lab B", "kind": "group"})
    s.http("POST", "/api/groups/manage", {"op": "group", "path": "Named", "group": "Lab B", "dry_run": True})
    s.http("POST", "/api/groups/manage", {"op": "group", "path": "Named", "group": "Lab B"})
    s.http("POST", "/api/groups/manage", {"op": "group", "path": "Named", "group": ""})
    s.http("POST", "/api/groups/manage", {"op": "group", "path": "Named", "group": "alone", "dry_run": True})
    s.http("POST", "/api/groups/manage", {"op": "actor", "actor": "c2", "to": "Lab B", "dry_run": True})
    s.http("POST", "/api/groups/manage", {"op": "actor", "actor": "c2", "to": "Lab B"})
    home = s.d.get("/api/home")
    s.saw("c2's group, and where it is filed",
          [[g["name"] for g in home["gatherers"] if any(a["channel"] == "c2" for a in g["agents"])],
           (home.get("items") or {}).get("c2") == named])
    s.http("POST", "/api/groups/manage", {"op": "actor", "actor": "c2", "to": "Lab B"}, label="there already")
    s.http("POST", "/api/groups/manage", {"op": "app", "app": "zzzz", "to": "Lab B"}, label="no such app window")
    s.http("POST", "/api/groups/manage", {"op": "group", "path": "Nowhere", "group": "Lab B"}, label="no folder")
    s.http("POST", "/api/groups/manage", {"op": "actor", "actor": "c2", "to": "nope"}, label="no group")
