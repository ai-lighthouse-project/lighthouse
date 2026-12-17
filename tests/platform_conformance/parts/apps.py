"""apps/: running apps -- each found, its backend a process over the apps' protocol, its events checked, stamped,
written, read, followed; notifications; schedules; settings; contributions; the control routes the harness uses
(application_layer/server/app_host.py, app_backend.py, app_events.py, app_notices.py, app_schedules.py,
app_settings.py, contributions.py, apps/process.py, apps/calls.py, api/apps.py, api/test_control.py; the test apps'
backends in tests/apps and tests/platform_apps).

Rules held: the apps found listed with their manifests, origins and instances; a tool called by the user and by an
agent (its result as MCP's); its backend's route answered; its events read as the app may read them, after a row, of
its types; a panel's subscription given a new event; its settings set, checked, kept; a notification sent and
settled; its schedules' state; its backend a process of its own; data.folder and instances.list as a panel asks them;
the contributions the apps found make (step 15.0) -- and (step 15.5) its backend's answers on its origin as they come
(server-sent events, frames, a file with its ranges, as a download, one it may not serve, one not there, the panel a
request names), the same frames over a panel's connection; the instance's word as its panels hear it (apps.watch: its
name, its agents, its close) and a handler handed a panel not open; notifications sent, refused, cleared and dismissed,
read back as the app reads the host's records; its backend killed and started again for the next call."""


def scenario_the_apps_found(s):
    """GET /api/apps; ?gatherer=g with an instance open."""
    s.http("GET", "/api/apps")
    s.d.open("notepad", "g", s.work)
    s.http("GET", "/api/apps?gatherer=g")


def scenario_a_tool_and_its_events(s):
    """Notepad's tool `add` by the user, and by agent c1 once attached; its route; its events, after a row. (Each
    event's row said as its place among the scenario's own events, the first 0: the rows between are other writers' --
    the scenarios before it, and Notepad's backend telling c1 what the notepad holds as it is attached, which comes
    before or after c1's own event as its process gets to it.)"""
    inst = s.d.open("notepad", "g", s.work)
    s.saw("by the user", s.d.tool("notepad", inst, "add", {"text": "milk"}, caller=None))
    s.saw("by c1, not attached", s.d.tool("notepad", inst, "add", {"text": "eggs"}, caller="c1"))
    s.saw("attached", s.d.in_task(inst, "c1"))
    s.saw("by c1", s.d.tool("notepad", inst, "add", {"text": "eggs"}, caller="c1"))
    s.saw("a tool not there", s.d.tool("notepad", inst, "nope", {}, caller=None))
    s.saw("its route", s.d.app_get("notepad", inst, "count"))
    events = s.d.events("notepad", inst, ["notepad.added"])
    place = {e["row_id"]: i for i, e in enumerate(sorted(events, key=lambda e: e["row_id"]))}

    def placed(got):
        return [{**e, "row_id": place.get(e["row_id"], "not the scenario's")} for e in got]
    s.saw("its events", placed(events))
    after = s.d.events("notepad", inst, ["notepad.added"], after=events[0]["row_id"] if events else 0)
    s.saw("after the first", placed(after))


def scenario_a_panel_follows_its_events(s):
    """events.subscribe on Notepad's panel: an event its tool writes comes as an item."""
    inst = s.d.open("notepad", "g", s.work)
    p = s.panel("notepad", inst)
    got = s.panel_call(p, "events.subscribe", {"types": ["notepad.added"]}, label="subscribed")
    s.d.tool("notepad", inst, "add", {"text": "tea"}, caller=None)
    if "stream" in got:
        s.saw("its item", p.item(got["stream"]))
    s.panel_call(p, "data.folder", {})
    s.panel_call(p, "instances.list", {})
    s.panel_call(p, "settings.get", {})


def scenario_settings_notices_schedules_backend(s):
    """Its settings set (and refused); a notification sent and settled; its schedules' state; its backend's process."""
    status, got, _ = s.d.ask("POST", "/api/apps/settings", {"app": "notepad", "settings": {"remind_after": "10"}})
    s.saw("settings set", [status, got])
    status, got, _ = s.d.ask("POST", "/api/apps/settings", {"app": "notepad", "settings": {"nope": 1}})
    s.saw("settings refused", [status, got])
    inst = s.d.open("notepad", "g", s.work)
    s.http("POST", "/api/apps/notify", {"app": "notepad", "gatherer": "g", "instance": inst.id, "title": "Reminder",
                                        "body": "milk", "key": "k1"})
    s.http("POST", "/api/apps/notices/settle", {"app": "notepad", "gatherer": "g", "instance": inst.id,
                                                "which": "k1", "by": "user"})
    sched = s.d.schedules(["g"])
    s.saw("its schedules", sched.state)
    s.saw("its backend a process", bool(s.d.backend_pid("notepad")))


def scenario_contributions(s):
    """What the apps found contribute (Beacon's commands, badge, status item), as the page follows it."""
    s.d.open("beacon", "g", s.work)
    s.stream("contributions.watch", {}, items=1)


def scenario_its_backend_s_answers_as_they_come(s):
    """Notepad's backend's answers on its origin (api/apps.py's Origins; apps/process.py's `request`): server-sent
    events, a stream of frames, a file on disk with its ranges and as a download, a file it may not serve and one not
    there, the panel a request names (none of the instance's: none); the same frames over a panel's connection
    (requests.stream), and a request for a stream that is none."""
    inst = s.d.open("notepad", "g", s.work)
    s.d.tool("notepad", inst, "add", {"text": "milk"}, caller=None)
    origin = s.d.origin("notepad")
    port = int(origin.rsplit(":", 1)[1])
    at = f"/api/w/g/{inst.id}"
    seen = ("content-type", "cache-control", "content-range", "content-disposition", "accept-ranges",
            "content-length")
    s.http("GET", f"{at}/ticks?n=2", port=port, label="its events", keep=("content-type", "cache-control"))
    s.http("GET", f"{at}/frames?n=2", port=port, label="its frames", keep=("content-type", "cache-control"))
    s.http("GET", f"{at}/export", port=port, label="a file", keep=seen)
    s.http("GET", f"{at}/export", port=port, headers={"Range": "bytes=0-3"}, label="its first bytes", keep=seen)
    s.http("GET", f"{at}/export", port=port, headers={"Range": "bytes=999-"}, label="a range past its end", keep=seen)
    s.http("GET", f"{at}/export?dl=1", port=port, label="a download", keep=seen)
    s.http("GET", f"{at}/peek?path=/etc/hosts", port=port, label="a file it may not serve")
    s.http("GET", f"{at}/peek?path={s.d.data_folder('notepad')}/none.md", port=port, label="a file not there")
    s.http("GET", f"{at}/told", port=port, headers={"X-Lighthouse-Panel": "nope"}, label="a panel not its")
    p = s.panel("notepad", inst)
    got = s.panel_call(p, "requests.stream", {"path": "frames", "query": {"n": "2"}}, label="its frames, over a panel")
    if "stream" in got:
        s.saw("the frames", [p.item(got["stream"]) for _ in range(3)])
    s.panel_call(p, "requests.stream", {"path": "count", "query": {}}, label="no stream of frames")
    s.panel_call(p, "requests.stream", {"path": 3}, label="not a request")


def scenario_a_panel_s_instance_followed(s):
    """apps.watch: the instance's word as the host tells its panels -- its name and agents, then each change (a name
    given) -- and {closed: by} as it closes; apps.handle refused for a panel not open (api/panel_socket.py's
    `deliver`)."""
    inst = s.d.open("notepad", "g", s.work)
    page = s.system()
    got = page.call("apps.watch", {"group": "g", "id": inst.id})
    s.saw("watched", got)
    if "stream" in got:
        s.saw("its word", page.item(got["stream"]))
        s.http("POST", "/api/apps/rename", {"gatherer": "g", "instance": inst.id, "name": "  Shopping   list "})
        s.saw("named", page.item(got["stream"]))
        s.http("POST", "/api/apps/close", {"gatherer": "g", "instance": inst.id})
        s.saw("closed", page.item(got["stream"]))
    s.saw("handled", page.call("apps.handle", {"group": "g", "id": inst.id, "panel": "nope", "handler": "intent",
                                               "args": {}}))


def scenario_notices_read_back(s):
    """A notification sent (its title and text one line each, cut to fit), another of its key in its place, refused
    ones (no title, a show not known, an app that does not ask `notify`); the host's records of them as the app reads
    them; one cleared by its app and dismissed by the user (notify.settle)."""
    inst = s.d.open("notepad", "g", s.work)
    for body, label in (({"title": "  Remind\nme ", "text": "milk " * 200, "key": "k"}, "sent"),
                        ({"title": "Again", "key": "k", "show": []}, "of its key"),
                        ({"title": ""}, "no title"),
                        ({"title": "t", "show": ["nope"]}, "a show not known")):
        s.http("POST", "/api/apps/notify", {"app": "notepad", "gatherer": "g", "instance": inst.id, **body},
               label=f"notify, {label}")
    scribe = s.d.open("scribe", "g", s.work)
    s.http("POST", "/api/apps/notify", {"app": "scribe", "gatherer": "g", "instance": scribe.id, "title": "t"},
           label="notify, an app that does not ask")
    s.http("POST", "/api/apps/notices/settle", {"gatherer": "g", "instance": inst.id, "which": "k", "by": "app",
                                                "app": "notepad"}, label="cleared by its app")
    s.page("notify.settle", {"group": "g", "id": inst.id, "which": "k"}, label="dismissed by the user")
    s.saw("its records", s.d.events("notepad", inst, ["app_notified", "app_notice_settled"]))


def scenario_its_backend_started_again(s):
    """Its backend's process ended (killed; its end seen): the next call waits for it to be started again, after its
    backoff, and is answered."""
    import os
    import signal
    import time
    inst = s.d.open("notepad", "g", s.work)
    pid = s.d.backend_pid("notepad")
    os.kill(pid, signal.SIGKILL)
    time.sleep(0.5)
    s.saw("answered after", s.d.tool("notepad", inst, "add", {"text": "tea"}, caller=None))
    s.saw("another process", s.d.backend_pid("notepad") != pid)


def scenario_an_app_s_own_agent(s):
    """An app's own agent started from an actor's shell, `lighthouse actors new --scribe` -- the agent service asks the
    platform back, `application.start_app_agent` (application_side.py; app_agents.py's `start`, as the page's
    apps.start makes one): a new Scribe on the folder given, its agent the instance's own, attached to it and in one
    task with it, filed by the platform under App agents; `lighthouse actors apps` listing Scribe. Refused: a folder not
    there (the platform's words, through the agent service's), an app with no agent of its own (Notepad: the agent
    service's). The page's way to the same,
    apps.start, and its refusals."""
    import os
    desk = os.path.join(s.work, "desk")
    os.makedirs(desk, exist_ok=True)
    asker = s.actor_new("hello", harness="codex", cwd=s.work)["actor"]["id"]   # (37.3c: a session of the platform's,
    #                                     whose `lighthouse actors` the platform answers -- through the lighthouse app's tools)
    s.shell(["actors", "apps"], asker, "lighthouse actors apps")
    got = s.shell(["actors", "--json", "new", "--scribe", "--harness", "codex", "--cwd", desk, "--name", "Writer",
                   "write a line"], asker, "lighthouse actors new --scribe", json_output=True)
    made = got["out"] if got["status"] == 0 else {}
    actor, key = (made.get("actor") or {}).get("id", ""), (made.get("app") or {}).get("key", "")
    inst = next((i for i in s.d.instances("g", "scribe") if i.id == key), None)
    s.saw("its instance", inst and [inst.app, inst.folder, inst.name])
    listed = s.d.get("/api/apps?gatherer=g")
    s.saw("its task and who is attached", {"tasks": listed.get("tasks"), "attached": listed.get("attached")})
    s.saw("its role", next((a.get("role") for g in s.d.get("/api/home").get("gatherers") or [] if g.get("name") == "g"
                            for a in g.get("agents") or [] if a.get("channel") == actor), None))
    s.shell(["actors", "new", "--scribe", "--cwd", os.path.join(s.work, "nope"), "hi"], asker,
            "lighthouse actors new --scribe, a folder not there")
    s.shell(["actors", "new", "--notepad", "hi"], asker, "lighthouse actors new --notepad")
    s.saw("Scribes", [i.folder for i in s.d.instances("g", "scribe")])
    page = os.path.join(s.work, "page")
    os.makedirs(page, exist_ok=True)
    got = s.system().call("apps.start", {"app": "scribe", "group": "g", "harness": "codex", "cwd": page})
    value = got.get("value") or {}
    session = value.get("session") or {}
    s.saw("apps.start", {"instance": value.get("instance"), "error": got.get("error"), "message": got.get("message"),
                         "session": {k: session.get(k) for k in ("gatherer", "cwd", "harness", "role")}})
    s.page("apps.start", {"app": "notepad", "group": "g", "harness": "codex", "cwd": page}, label="apps.start, Notepad")
    s.page("apps.start", {"app": "scribe", "group": "g", "harness": "codex", "cwd": os.path.join(s.work, "nope")},
           label="apps.start, a folder not there")
