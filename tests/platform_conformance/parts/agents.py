"""agents/: what apps ask of agents -- an agent's pane (the `chat` capability: its detail, transcript, history, events,
terminal, a message sent, a question answered, Esc, a name, close, discard), starts (an actor, a coordinator),
settings (`config`), the harnesses (application_layer/server/apps/pane.py, agent_pane.py, apps/organize.py's start and
coordinator, apps/config.py, api/sessions.py's /api/sessions and /api/discard).

Rules held: a new actor made (agents.create, POST /api/sessions) -- its session; refused for a group name not one; an
actor's state, detail, transcript, history, an event in parts, read for any agent of the home; a message to an agent
started here queued or typed; Esc refused with no terminal of the platform's; a name given, its harness's store
said; one never started discarded, one not started here refused; ag's settings read; the harnesses offered."""


def scenario_an_actor_made(s):
    """agents.create and POST /api/sessions: each a session; a group name not one refused."""
    s.page("agents.create", {"group": "g", "cwd": s.work, "harness": "codex"})
    s.http("POST", "/api/sessions", {"gatherer": "g", "cwd": s.work, "harness": "claude"})
    s.http("POST", "/api/sessions", {"gatherer": "a b", "cwd": s.work}, label="not a group name")
    s.page("agents.harnesses", {})


def scenario_an_agent_s_reads(s):
    """c1's state and detail; c2's transcript, history and an event in parts; a read's context; none of nobody."""
    s.page("agents.state", {"channel": "c1"})
    detail = s.page("agents.detail", {"channel": "c1", "group": "g"})
    s.page("agents.transcript", {"channel": "c2", "group": "g", "after": 2})
    s.page("agents.history", {"channel": "c2", "group": "g", "first": 1, "last": 4})
    s.page("agents.event_parts", {"row": 2, "group": "g"})
    reads = [r for r in ((detail.get("value") or {}).get("reads") or []) if isinstance(r, dict) and r.get("read_id")]
    if reads:
        s.page("agents.context", {"read": reads[0]["read_id"], "group": "g"})
    s.page("agents.image", {"row": 1, "call": "nope", "group": "g"}, label="no image")
    s.page("agents.state", {"channel": "nobody"}, label="nobody")


def scenario_a_message_esc_and_a_question(s):
    """A message to an agent started here (the stub); Esc and an answer to one not started here: refused."""
    made = s.page("agents.create", {"group": "g", "cwd": s.work, "harness": "claude"})
    sid = (made.get("value") or {}).get("session_id")
    s.page("agents.send", {"channel": sid, "text": "hello", "cid": "send-1"})
    s.page("agents.interrupt", {"channel": "c1"}, label="Esc, not started here")
    s.page("agents.answer", {"channel": "c1", "call": "toolu_x", "choice": {}}, label="an answer, nothing asked")
    s.page("agents.send", {"channel": "nobody", "text": "hi"}, label="to nobody")


def scenario_named_closed_discarded(s):
    """A name given (and taken back); one never started discarded; one not started here refused."""
    s.page("agents.rename", {"channel": "c2", "group": "g", "name": " Parser\n fixes "})
    s.page("agents.rename", {"channel": "c2", "group": "g", "name": ""})
    made = s.page("agents.create", {"group": "g", "cwd": s.work})
    sid = (made.get("value") or {}).get("session_id")
    s.page("agents.discard", {"channel": sid})
    s.page("agents.discard", {"channel": "c1"}, label="not started here")
    s.http("POST", "/api/discard", {"session_id": "nope"}, label="the route, none such")


def scenario_settings(s):
    """config.read, config.defaults; a save of a stale version refused."""
    got = s.page("config.read", {})
    s.page("config.defaults", {"version": (got.get("value") or {}).get("version")})
    s.page("config.save", {"text": "", "version": "stale"}, label="a stale version")
    s.saw("read again the same", s.norm.value(s.system().call("config.read", {})) == s.norm.value(got))


# -- past the first item, and the rest of the pane's calls (step 15.6: what the TypeScript platform's agents/ is held to)

def _until(conn, sid, test, seconds=20.0):
    """The stream's items read until one `test` takes (it, and how many came before it), or None after `seconds`."""
    import time
    end, before = time.time() + seconds, 0
    while time.time() < end:
        try:
            got = conn.item(sid)
        except TimeoutError:
            return None, before
        if test(got):
            return got, before
        before += 1
    return None, before


def _started(s, harness="claude"):
    made = s.page("agents.create", {"group": "g", "cwd": s.work, "harness": harness}, label=f"a new {harness} actor")
    return (made.get("value") or {}).get("session_id")


def scenario_the_pane_s_view(s):
    """agents.view: the agent as the home lists it first, then the harnesses' facts, then its detail -- one stream of
    each read, items of one key each; asked neither, refused; an agent the home lists not, `actor` null; a change of the
    home (its terminal opened) told as it comes. The compositor naming no group, of an agent not started here: refused."""
    s.stream("agents.view", {"channel": "c2", "group": "g", "actor": True, "detail": True}, items=3)
    s.stream("agents.view", {"channel": "c2", "group": "g"}, label="neither asked")
    s.stream("agents.view", {"channel": "nope", "group": "g", "actor": True}, items=2, label="none such")
    s.page("agents.detail", {"channel": "c2"}, label="no group named, not started here")
    agent = _started(s, "codex")
    page = s.system()
    got = page.panel.call("agents.view", {"channel": agent, "actor": True})
    first, _ = _until(page.panel, got["stream"], lambda i: "actor" in i)
    s.saw("its first actor", {"channel is it": (first or {}).get("actor", {}).get("channel") == agent,
                              "terminal": ((first or {}).get("actor") or {}).get("session", {}).get("terminal")})
    s.page("agents.reopen", {"channel": agent, "cols": 80, "rows": 24})
    opened, _ = _until(page.panel, got["stream"],
                       lambda i: (((i.get("actor") or {}).get("session") or {}).get("terminal") is True))
    s.saw("its terminal opened, told", opened is not None)
    page.panel.say({"cancel": got["stream"]})
    s.page("agents.close", {"channel": agent})


def scenario_its_own_now(s):
    """agents.now: what is the agent's own now, as the home lists it (AgentNow's fields); none such, null; a change of
    the home (its terminal opened) told as it comes."""
    s.stream("agents.now", {"channel": "c2", "group": "g"}, items=1)
    s.stream("agents.now", {"channel": "nope", "group": "g"}, items=1, label="none such")
    s.stream("agents.now", {"channel": "c2"}, items=1, label="no group named, not started here")
    agent = _started(s, "codex")
    page = s.system()
    got = page.panel.call("agents.now", {"channel": agent})
    first, _ = _until(page.panel, got["stream"], lambda i: "now" in i)
    s.saw("its first", {k: ((first or {}).get("now") or {}).get(k) for k in ("status", "code", "group", "terminal")})
    s.page("agents.reopen", {"channel": agent, "cols": 80, "rows": 24})
    opened, _ = _until(page.panel, got["stream"],
                       lambda i: ((i.get("now") or {}).get("terminal") or {}).get("open") is True)
    s.saw("its terminal opened, told", {"agent": ((opened or {}).get("now") or {}).get("agent") == agent})
    page.panel.say({"cancel": got["stream"]})
    s.page("agents.close", {"channel": agent})


def _counted(got, base, source):
    """An answer's event rows counted from `base` -- a row of the scenario's own, so that what the scenarios before it
    wrote (each in its own time: a session's facts are written by a thread of the runtime's) is no part of what is
    compared -- and a page's `newest` (the whole log's) left out. Only the source first observed in this scenario is
    replaced by a placeholder, so a missing or different source still changes the comparison."""
    def walk(v):
        if isinstance(v, dict):
            counted = {}
            for key, value in v.items():
                if key == "newest":
                    continue
                if key == "source" and value == source:
                    counted[key] = "<history source>"
                elif key in ("row", "first", "next") and type(value) is int:
                    counted[key] = value - base
                else:
                    counted[key] = walk(value)
            return counted
        if isinstance(v, list):
            return [walk(x) for x in v]
        return v
    return walk(got)


def scenario_its_events(s):
    """agents.events: a page of its latest turn, cut; the whole of it stored; one body whole, one not there; some of a
    type. agents.watch_events: its first page, then those a message brings, read on from the cursor, each event once.
    (Rows counted from the latest turn's first: `_counted`.)"""
    import re
    with s._page() as page:
        starts = (page.call("agents.events", {"channel": "c2", "group": "g", "limit": 1, "openings": True}).get("value")
                  or {}).get("openings") or [{"row": 1}]
        base = starts[-1]["row"]                                         # its latest turn's first row
        got = page.call("agents.events", {"channel": "c2", "group": "g", "after": base - 1, "preview": 40,
                                          "reads_after": -1})
        value = got.get("value") or {}
        source = value.get("source")
        if not isinstance(source, str) or re.fullmatch(r"[0-9a-f]{64}", source) is None:
            raise AssertionError("agents.events did not return a history source digest")
        s.saw("agents.events", _counted(got, base, source))
        s.saw("stored, whole", _counted(page.call("agents.events", {
            "channel": "c2", "group": "g", "after": max(0, base - 1), "preview": 0, "stored": True}), base, source))
        cut = next(((e, k) for e in value.get("events") or [] for k in e.get("cut") or []), None)
        if cut:
            s.page("agents.event_body", {"channel": "c2", "group": "g", "row": cut[0]["row"], "path": cut[1]["path"]})
            nothing = page.call("agents.event_body", {"channel": "c2", "group": "g", "row": cut[0]["row"],
                                                      "path": ["parts", 999]})
            s.saw("no such body", {**nothing, "message": re.sub(r"event \d+", "event <row>",
                                                                str(nothing.get("message")))})
        s.saw("of a type", _counted(page.call("agents.events", {"channel": "c2", "group": "g",
                                                                "types": ["user_message"], "limit": 1}), 0, source))
        watched = page.call("agents.watch_events", {"channel": "c2", "group": "g", "after": base - 1, "preview": 40})
        if "stream" in watched:
            s.saw("agents.watch_events", _counted({"items": [page.item(watched["stream"])]}, base, source))
            page.panel.say({"cancel": watched["stream"]})
        else:
            s.saw("agents.watch_events", watched)
    agent = _started(s)
    conn = s.system()
    got = conn.panel.call("agents.watch_events", {"channel": agent, "reads_after": 0})
    first, _ = _until(conn.panel, got["stream"], lambda i: "page" in i)
    s.saw("its first page", {"events": [e.get("type") for e in ((first or {}).get("page") or {}).get("events") or []]})
    s.page("agents.send", {"channel": agent, "text": "the events, please", "cid": "e-1"}, label="a message")
    seen, cursor, onward = [], ((first or {}).get("page") or {}).get("next"), True
    while not any(e.get("type") == "chat_sent" for e in seen):
        later, _ = _until(conn.panel, got["stream"], lambda i: "page" in i)
        if later is None:
            break
        onward = onward and later["page"]["first"] >= (cursor or 0) + 1
        cursor = later["page"]["next"]
        seen += later["page"]["events"]
    sent = next((e for e in seen if e.get("type") == "chat_sent"), {})
    rows = [e.get("row") for e in seen]
    s.saw("then", {"its message": ((sent.get("payload") or {}).get("cid"), sent.get("agent") == agent),
                   "read on from the cursor": onward, "each once, in order": rows == sorted(set(rows))})
    conn.panel.say({"cancel": got["stream"]})
    s.page("agents.close", {"channel": agent})


def scenario_its_terminal(s):
    """agents.terminal: opened, what it prints from all that is kept; what is typed, resized; Esc refused while it is
    idle; followed again (not opened), from all that is kept; its process ended, its exit; one with none: {exit: null,
    none: true}. agents.type and resize of one with no terminal of the platform's: refused."""
    agent = _started(s)
    conn = s.system()
    got = conn.panel.call("agents.terminal", {"channel": agent, "cols": 80, "rows": 24, "open": True})
    seen = []

    def holds(text):
        def test(item):
            if "data" in item:
                seen.append(item["data"])
            return text.encode() in b"".join(seen)
        return test
    first, _ = _until(conn.panel, got["stream"], holds("standing in for claude (80x24)"))
    s.saw("it says it stands in", first is not None)
    s.page("agents.type", {"channel": agent, "data": "é".encode()})
    s.saw("what is typed, echoed", _until(conn.panel, got["stream"], holds("[got é]"))[0] is not None)
    s.page("agents.resize", {"channel": agent, "cols": 90, "rows": 20})
    s.saw("resized, said", _until(conn.panel, got["stream"], holds("[resized 90x20]"))[0] is not None)
    s.page("agents.interrupt", {"channel": agent}, label="Esc, idle")
    conn.panel.say({"cancel": got["stream"]})
    again = conn.panel.call("agents.terminal", {"channel": agent, "cols": 90, "rows": 20})
    kept, _ = _until(conn.panel, again["stream"], lambda i: "data" in i)
    s.saw("followed again", {"reset": (kept or {}).get("reset"), "at is a number": isinstance((kept or {}).get("at"), int),
                             "all that is kept": "[got é]".encode() in (kept or {}).get("data", b"")})
    s.page("agents.type", {"channel": agent, "data": b"\x04"})
    ended, _ = _until(conn.panel, again["stream"], lambda i: "exit" in i)
    s.saw("its process ended", ended)
    s.stream("agents.terminal", {"channel": "c1", "cols": 80, "rows": 24}, items=1, label="none")
    s.page("agents.type", {"channel": "c1", "data": b"x"}, label="typed, not started here")
    s.page("agents.resize", {"channel": "c1", "cols": 80, "rows": 24}, label="resized, not started here")


def scenario_the_group_s_history(s):
    """The History view's reads (agents.group_events, tasks, find, picked_events, stored_events), a picking too large
    refused in the agent layer's words; the group's model run over a prompt (history.complete, job, stop); what it made
    saved where a harness reads it (history.save: the plan, then saved, then refused: changed since); history.build."""
    s.page("agents.group_events", {"group": "g", "channel": "c2", "limit": 1})
    s.page("agents.group_events", {"group": "g", "limit": 3, "preview": 20}, label="every agent's")
    s.page("agents.tasks", {"group": "g"})
    s.page("agents.find", {"group": "g", "q": "zzz-nowhere"})
    s.page("agents.find", {"group": "g", "q": "the", "limit": 2, "around": 10}, label="found")
    s.page("agents.picked_events", {"group": "g", "rows": [[1, 3]]})
    s.page("agents.stored_events", {"group": "g", "rows": [[1, 3]]})
    s.page("agents.picked_events", {"group": "g", "rows": [[1, 10_000_000]]}, label="too many")
    job = s.page("history.complete", {"group": "g", "prompt": "# The history\n\nBriefly.", "instruction": "Summarize.",
                                      "purpose": "chat-summary", "channel": "c1"})
    jid = (job.get("value") or {}).get("id")
    done = s.system().call("history.job", {"job": jid, "wait": 30})
    s.saw("history.job, waited", {k: (done.get("value") or {}).get(k) for k in ("group", "agent", "purpose",
                                                                             "running", "prompt_tokens")})
    s.page("history.stop", {"job": jid})
    s.page("history.job", {"job": "nope"}, label="no such job")
    made = {"output": "## Commands\n- Run `make test`."}
    plan = s.system().call("history.save", {"kind": "agents", "made": made, "target": "dir", "directory": s.work})
    value = plan.get("value") or {}
    s.saw("history.save", {k: value.get(k) for k in ("files", "where", "note", "harness", "version")} if value else plan)
    version = value.get("version")
    s.page("history.save", {"kind": "agents", "made": made, "target": "dir", "directory": s.work, "version": version},
           label="saved")
    s.page("history.save", {"kind": "agents", "made": made, "target": "dir", "directory": s.work, "version": version},
           label="changed since")
    s.page("history.build", {"channel": "c2", "group": "g"})


def scenario_a_pasted_file(s):
    """agents.upload: a picture kept in the home's uploads, its type said or guessed from its name; another refused."""
    import os
    got = s.page("agents.upload", {"data": b"\x89PNG\r\n", "name": "shot.png"})
    path = (got.get("value") or {}).get("path") or ""
    with open(path, "rb") as fh:
        s.saw("kept", {"where": os.path.dirname(path), "ends": os.path.splitext(path)[1], "bytes": fh.read() == b"\x89PNG\r\n"})
    got = s.page("agents.upload", {"data": b"GIF8", "type": "image/gif"}, label="its type said")
    s.saw("as", os.path.splitext((got.get("value") or {}).get("path") or "")[1])
    s.page("agents.upload", {"data": b"x", "type": "text/plain"}, label="not a picture")
    s.page("agents.upload", {"data": b"x", "name": "notes.svg"}, label="a picture of another type")
    s.page("agents.upload", {"data": b"x"}, label="no type")


def scenario_named_closed_reopened(s):
    """agents.reopen (its terminal opened), agents.close (its process closed), each read back from the sessions;
    agents.rename of one started here; agents.reopen of one not started here, its group named: taken in."""
    import time
    agent = _started(s, "codex")
    s.page("agents.reopen", {"channel": agent, "cols": 80, "rows": 24})

    def terminal():
        return next((r.get("terminal") for r in s.d.sessions() if r.get("session_id") == agent), None)
    end = time.time() + 15
    while time.time() < end and not terminal():
        time.sleep(0.1)
    s.saw("its terminal open", terminal())
    s.page("agents.close", {"channel": agent})
    end = time.time() + 15
    while time.time() < end and terminal():
        time.sleep(0.1)
    s.saw("its terminal closed", terminal())
    s.page("agents.rename", {"channel": agent, "name": "Named here"})
    s.page("agents.close", {"channel": "nope"}, label="closed, none such")


def scenario_a_coordinator(s):
    """agents.coordinator: a folder coordinator started, found by its old group name or by its folder."""
    group = next(g for g in s.d.get("/api/home")["gatherers"] if g["name"] == "g")
    folder = group["became"]
    first = s.page("agents.coordinator", {"over": folder, "cwd": s.work})
    again = s.page("agents.coordinator", {"over": "group:g"}, label="asked again by group")
    s.saw("the same one", bool((first.get("value") or {}).get("session_id"))
          and first["value"]["session_id"] == (again.get("value") or {}).get("session_id"))
    s.page("agents.coordinator", {"over": "self:c1"}, label="on its own")
    s.page("agents.coordinator", {"over": "folder:9999"}, label="no such folder")


def scenario_what_an_app_asks(s):
    """The public agents.* calls of an app's panel: Scribe's (message_agents) -- agents.list of its instance (its agents
    attached), agents.state of one, a message to one attached (taken in by its group) and to one not attached
    (refused), agents.start of one of its own (attached), Esc to one not started here; Beacon's (actors) --
    agents.list with `all` (its group's), agents.states' first items; agents.harnesses of the page."""
    inst = s.d.open("scribe", "g", s.work)
    p = s.panel("scribe", inst)
    s.panel_call(p, "agents.list", {})
    s.panel_call(p, "agents.list", {"all": True}, label="agents.list, all")
    s.panel_call(p, "agents.attach", {"channel": "c2"})
    s.panel_call(p, "agents.list", {}, label="agents.list, one attached")
    s.panel_call(p, "agents.state", {"channel": "c2"})
    s.panel_call(p, "agents.state", {"channel": "nobody"}, label="agents.state, nobody")
    s.panel_call(p, "agents.send", {"channel": "c1", "text": "hi"}, label="to one not attached")
    s.panel_call(p, "agents.send", {"channel": "c2", "text": "  "}, label="nothing to say")
    s.panel_call(p, "agents.send", {"channel": "c2", "text": "hello from Scribe"}, label="to one attached")
    s.panel_call(p, "agents.start", {"text": "go", "attach": False, "folder": "/nowhere/at/all"}, label="no such folder")
    other = s.d.open("beacon", "g", s.work)
    b = s.panel("beacon", other)
    listed = b.call("agents.list", {"all": True})
    rows = listed.get("value")
    s.saw("Beacon's agents.list, all", {"the test's actors": [r for r in rows if r["channel"] in ("c1", "c2")],
                                        "others, started before": len(rows) - 2} if rows else listed)
    got = b.call("agents.states", {"all": True})
    items = [b.item(got["stream"]) for _ in range(len(rows or []))] if "stream" in got else got
    b.say({"cancel": got.get("stream")})
    s.saw("Beacon's agents.states", sorted((i["channel"], i["state"]) for i in items if i["channel"] in ("c1", "c2"))
          if isinstance(items, list) else items)
    s.panel_call(p, "agents.start", {"text": "go", "name": "Helper"}, label="one of its own")
    s.panel_call(p, "agents.start", {"text": " "}, label="no first message")
    s.panel_call(p, "agents.interrupt", {"channel": "c2"}, label="Esc, not started here")
    s.page("agents.harnesses", {})
