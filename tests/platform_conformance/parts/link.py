"""link/: the platform and the layers below -- the agent service (AgentAPI over run/lighthouse.sock: its calls, and the
calls back the platform answers: application.titles, saved, tasks, apps, marks, place, placed, groups_changed;
contributions.launch, listed) and the log service (an app's events written by group, read, followed) -- seen by their
effects (lighthouse/agents/service/client.py; application_layer/server/application_side.py, hub.py, events_log.py).

Rules held: a new actor started from the page placed in its group and listed in the home; what the platform keeps
(a title, a saved actor) is what the agent layer asks it back (`lighthouse actors list` of an actor); an app's event
written through the log service read back by the app; the agent layer's change of an actor (a name) reaching the home."""


def scenario_a_new_actor_is_placed_and_listed(s):
    """POST /api/sessions: the session; then the home lists it in its group."""
    status, made = s.http("POST", "/api/sessions", {"gatherer": "g", "cwd": s.work, "harness": "codex"})
    sid = (made or {}).get("session_id")
    home = s.d.get("/api/home")
    s.saw("listed in", [g["name"] for g in home["gatherers"] for a in g["agents"] if a["channel"] == sid])


def scenario_what_the_platform_keeps_the_agent_layer_asks_back(s):
    """A title and a saved actor, then `lighthouse actors folders` of an actor started here, as an actor asks it."""
    _, made = s.http("POST", "/api/sessions", {"gatherer": "g", "cwd": s.work, "harness": "codex"})
    s.page("tree.rename", {"node": "group:g", "name": "Lab"})
    s.http("POST", "/api/saved", {"gatherer": "g", "channel": "c2", "saved": True})
    s.list_op((made or {}).get("session_id"), "folders")


def scenario_an_app_s_event_through_the_log(s):
    """Notepad's tool writes its event (the log service); the app reads it back (/api/apps/events)."""
    inst = s.d.open("notepad", "g", s.work)
    s.saw("the tool", s.d.tool("notepad", inst, "add", {"text": "milk"}, caller=None))
    events = s.d.events("notepad", inst, ["notepad.added"])
    first = events[0]["row_id"] if events else 0                 # (rows counted from its first: the scenarios before
    s.saw("its events", [{**e, "row_id": e["row_id"] - first} for e in events])   # it may have written more or fewer)


def scenario_a_name_given_reaches_the_home(s):
    """agents.rename of c2: the home lists its name."""
    s.page("agents.rename", {"group": "g", "channel": "c2", "name": "Parser fixes"})
    home = s.d.get("/api/home")
    s.saw("its name in the home", [a.get("name") for g in home["gatherers"] for a in g["agents"] if a["channel"] == "c2"])
