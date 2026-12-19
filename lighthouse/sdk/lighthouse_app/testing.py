"""A fake Lighthouse, for an app's own unit tests: the app run in the test's process against an in-memory platform that
serves every call of the definition, checks each against the app's manifest as the platform does (the interface's
capabilities.py), and records what the app did. The two talk over the protocol itself, through pipes, so what passes
here is what goes over an app's stdin and stdout.

    with FakeLighthouse(setup, folder="path/to/notepad") as fake:       # its setup(lighthouse) given the fake's object;
                                                                    # its app.toml read: what it may call
        inst = fake.open(folder="/tmp/x")                           # its `open` handler, as the platform opens one
        fake.attach(inst, "c1")                                     # an agent attached: its `attached` handler
        fake.attach(inst, "c2", own=True)                           # (1.18) one the app made: agents.list's `own`
        result = fake.tool(inst, "add", {"text": "hi"}, caller="c1")   # {content, isError}
        fake.request(inst, "GET", "count").json()                  # a Response (its stream, if it answered one;
                                                                    # its file's real path, if it served one)
        fake.rows, fake.told, fake.notices, fake.sent, fake.calls  # what it did

What it drives, each one of the app's handlers (definition.HANDLERS): open, close, sleep, folded, attach / detach,
tool, request (`panel=`: as that panel asked; a stream of frames read back as (head, data)), guard, scheduled,
takes_over, native, panel_open / panel_close (a panel connected and gone: its id), set_settings (the user's change),
end_subscriptions (every events.subscribe stream ended, as a platform going ends them), command (1.4: one of its
[[commands]] run as the user picks it, given a target -- the palette's, `{"point": "palette"}`, by default -- checked to
be of its point's shape and offered there, as the platform checks it).
What it records, as the app made each call:

    calls       [(call, args)]: every call, in order, its instance as its id; `refused`: those refused, and why
    rows        the events inserted, each {row_id, type, payload, text, properties, at, id?} (one with an id stored
                once in a channel, as ag stores it)
    told        [(instance id, message)]: panels.tell
    notices     [{id, instance, title, text, key, show, where}]: notices.send; `cleared`: notices.clear's
    sent        [(channel, text)]: agents.send; `answered`, `interrupted`, `started` the same for theirs;
                `agents_closed` (1.19), the channels agents.close closed
    closed      [instance id]: the instances the app ended itself (instances.close), or closed (apps.close)
    used        {instance id: {app, instance, by}}: (1.32) the instances of other apps apps.use gave it, each the
                fake's own, "<app>-<n>"; `app_calls` [(app, instance id, tool, args, caller)]: apps.call's, each
                answered by `app_tools[app][tool]` -- fn(args, caller) -> text, a ToolResult's dict, or any JSON --
                as the test sets them; a tool not set, an error result (as the platform answers one refused)
    instances   {instance id: Instance}: the open ones, each its title as the app last said it (1.29: instances.retitle)
    details     {instance id: its line more}: what the app last said under its title (1.29: instances.retitle's detail)
    badges      {(instance id, badge, channel): {value, tip}}: badges.set's, as they are now (1.4; taken off: gone)
    guarded     {path: why}: (1.6) what edits.check answers of an agent's edit of a file -- set by the test
    status      {item: {text, tip}}: status.set's, as they are now (1.4; hidden: gone)

The system tier's calls (definition.SYSTEM: a first party app's -- here, one whose folder is in one
LIGHTHOUSE_FIRST_PARTY_APPS names -- asking `chat`, an agent's pane): agents.view tells each channel's `views` (set_view tells it again) and, asked, `details`; agents.terminal plays
`terminals` (set_terminal, print_to, exit_terminal), what is typed and resized kept in `typed`, `resized`;
agents.upload keeps the file in data.home's lighthouse/uploads (as Lighthouse does). The shell's (`home`, `organize`, `regroup`, `layout`,
`config`, `manage_apps`, `notifications`: the Sidebar's, Settings', ...): home.read answers `home_data` (the home, as
the platform lists it: an empty one by default) and home.watch tells it whole, {home, v} -- each `set_home` a new one,
told whole again (a real platform tells its changes after the first: the fake never does) -- `topics` keeping those
fields alone and `now`; apps.list lists the fake's own instances; apps.close closes one of them (any other id only
recorded, in `closed`); every other stream tells `answers[call]` first, if given (a value, or fn(args) -> it), then
each item `push(call, item)` pushes to the streams of it open. Every other call answers `answers[call]` -- a value,
or fn(args) -> it -- else {} (or None, a call that answers nothing).

What it answers is set on it: `states` (agents.state, by channel; `set_state` tells agents.states), `transcripts`
(agents.transcript: by channel, a list of {row_id, type, parts}), `actors` (agents.list(all=True): each `own` false
unless it says so), `own` (1.18: by instance id, its own agents -- agents.list's `own` -- each agents.start started
attached, and each attached with own=True; agents.close (1.19) closes one of them alone, as the platform does),
`harnesses`
(agents.harnesses: Claude Code's alone, unless set), `panels` (panels.count, by instance id: panel_open and
panel_close count them too), `data` (data.folder; a temporary folder by default), `home` (data.home; a temporary
folder by default) -- both given to FakeLighthouse too, for a `setup` that asks them at once -- `settings` (settings.get:
the user's values, over the manifest's defaults). docs.* are refused unless `docs` is given: an object with the methods
definition names (listing, about, ...), called with the call's arguments. An app is first party here (the capability
`chat`'s need) only as the platform finds one for a test: its folder in one LIGHTHOUSE_FIRST_PARTY_APPS names.

FakePlatform is the platform's side alone, for anything else that plays it: the conformance check (conformance.py)
serves an app's process with it."""

import json
import os
import secrets
import shutil
import tempfile
import threading
import time
from typing import Any, Callable, Dict, Iterable, List, Optional, Tuple, Union

from lighthouse_interface import capabilities, definition
from lighthouse_interface.errors import LighthouseError, Invalid, NotFound, Refused
from lighthouse_interface.manifest import CONTEXT_TYPES, HOST_RECORDS, Manifest, load
from lighthouse_interface.protocol import LIGHTHOUSE, VERSION, Connection, Incoming, Stream, Streamed, refusal

from .app import Instance, Response, Session, connect


#: The home a fake platform lists until a test sets one (home.read, home.watch: set_home): no group, nothing kept.
EMPTY_HOME: Dict[str, Any] = {
    "home": "", "merged": True, "now": 0, "running_seconds": 0, "gatherers": [], "hook_servers": [], "hiding": {},
    "titles": {}, "saved": {}, "folders": {}, "gatherer_folders": {"folders": [], "filed": {}}, "places": {},
    "tasks": {}, "seen": None, "harness_info": {}, "harness_default": "claude", "app_groups": {}, "instances": {},
    "cwd": "", "permission_modes": [], "terminals": True, "harnesses": ["claude"], "home_dir": "", "app_requests": [],
}


def _agent_named(row: dict) -> dict:
    """An agent's row as the platform answers it (1.25): `agent` beside its `channel`, the same id."""
    return {**row, "agent": row.get("agent") or row.get("channel")}


def _caller_said(caller: Union[None, str, dict], inst: Instance) -> dict:
    """A tool call's caller as the platform hands it: the agent `caller` (its channel) of the instance's group, both
    ways (1.25: `agent` and `channel`); a dict as given, its agent named both ways; None, the user's."""
    if isinstance(caller, str):
        return {"channel": caller, "agent": caller, "gatherer": inst.gatherer}
    who = dict(caller or {})
    if who.get("channel") or who.get("agent"):
        who["channel"] = who["agent"] = who.get("channel") or who.get("agent")
    return who


def hello(calls: Optional[List[str]] = None, label: str = "", system: Iterable[str] = ()) -> dict:
    """The platform's hello: its protocol, the calls it serves (every backend call of definition's, by default -- and
    the system tier's of the system capabilities `system`, those a first party app asks), and the app's label."""
    mine = [c for c in definition.SYSTEM.values() if c.capability in tuple(system)]
    served = sorted({c.name for c in (*definition.CALLS.values(), *mine) if c.where != definition.PANEL}) \
        if calls is None else calls
    return {"protocol": VERSION, "calls": list(served), **({"label": label} if label else {})}


class FakePlatform:
    """The platform's side, in memory (module doc). `manifest`: the app's, whose capabilities each call is checked
    against (None: every call allowed)."""

    def __init__(self, name: str, manifest: Optional[Manifest] = None, data: Optional[str] = None,
                 docs: Any = None, group: str = "group", home: Optional[str] = None):
        self.name, self.manifest, self.docs, self.group = name, manifest, docs, group
        self.conn: Optional[Connection] = None
        self.lock = threading.RLock()
        self.changed = threading.Condition(self.lock)
        self.instances: Dict[str, Instance] = {}
        self.details: Dict[str, str] = {}             # (1.29) by instance id: instances.retitle's detail, last said
        self.attached: Dict[str, List[str]] = {}
        self.own: Dict[str, List[str]] = {}          # (1.18) by instance id: its own agents, agents.list's `own`
        self.calls: List[Tuple[str, dict]] = []
        self.refused: List[Tuple[str, str]] = []
        self.guarded: Dict[str, str] = {}             # (1.6) edits.check's refusals, by path: an edit guard's
        self.rows: List[dict] = []
        self.told: List[Tuple[str, Any]] = []
        self.notices: List[dict] = []
        self.cleared: List[Tuple[str, str]] = []
        self.sent: List[Tuple[str, str]] = []
        self.answered: List[Tuple[str, str, dict]] = []
        self.interrupted: List[str] = []
        self.started: List[dict] = []
        self.agents_closed: List[str] = []           # (1.19) agents.close's
        self.closed: List[str] = []
        self.badges: Dict[Tuple[str, str, str], dict] = {}
        self.status: Dict[str, dict] = {}
        self.details: Dict[str, dict] = {}
        self.terminals: Dict[str, dict] = {}
        self.typed: List[Tuple[str, bytes]] = []
        self.resized: List[Tuple[str, int, int]] = []
        self.answers: Dict[str, Any] = {}
        self.used: Dict[str, dict] = {}              # (1.32) apps.use's, by the instance's id
        self.app_calls: List[tuple] = []             # (1.32) apps.call's
        self.app_tools: Dict[str, Dict[str, Any]] = {}   # (1.32) the other apps' tools, as the test gives them
        self.states: Dict[str, dict] = {}
        self.transcripts: Dict[str, List[dict]] = {}
        self.actors: List[dict] = []
        self.harnesses: List[dict] = [{"name": "claude", "label": "Claude Code"}]
        self.panels: Dict[str, int] = {}
        self.settings: Dict[str, Any] = {}
        self.home: Optional[str] = home
        self._own_home = False
        self._data, self._own_data = data, data is None
        self._version = 0
        self._streams_ended = 0
        self.home_data: Dict[str, Any] = json.loads(json.dumps(EMPTY_HOME))
        self._home_v = 1
        self._pushed: Dict[str, List[List[Any]]] = {}     # each system stream open: the items pushed, not yet told

    # -- the connection

    def connect(self, reader: Any, writer: Any, calls: Optional[List[str]] = None) -> Connection:
        """This platform answering an app over `reader` and `writer`: the hellos (the app's first), then served."""
        conn = Connection(reader, writer, LIGHTHOUSE, serve=self.serve, name=f"fake lighthouse for {self.name}")
        self.conn = conn
        mine = [c for c in definition.SYSTEM_CAPABILITIES if self.manifest is not None and getattr(
            self.manifest.capabilities, c, False) and capabilities.first_party(self.manifest)]
        conn.exchange(hello(calls, self.manifest.label if self.manifest is not None else "", mine), first=False,
                      check=lambda theirs: refusal(VERSION, theirs.get("protocol"), str(theirs.get("app") or "the app"),
                                                   "this Lighthouse"))
        return conn.start()

    def reattach(self, calls: Optional[List[str]] = None, timeout: Optional[float] = 30.0) -> dict:
        """The platform attaching the app again (the protocol's reattach), as one does once a dropped stream to its
        process is back: what it was asking the app failed, the streams between them ended, its hello sent again --
        `calls`, what it says it serves now -- and the app's hello again waited for -> that hello."""
        if self.conn is None:
            raise LighthouseError("not connected")
        mine = [c for c in definition.SYSTEM_CAPABILITIES if self.manifest is not None and getattr(
            self.manifest.capabilities, c, False) and capabilities.first_party(self.manifest)]
        return self.conn.reattach(hello(calls, self.manifest.label if self.manifest is not None else "", mine),
                                  timeout)

    def ask(self, handler: str, args: dict, timeout: Optional[float] = 30.0,
            cancelled: Optional[threading.Event] = None) -> Any:
        """One of the app's handlers called, as the platform calls it; (2026-12-10) `cancelled`, once set before its
        answer, the call cancelled as the platform cancels an agent's (LighthouseError "cancelled" here)."""
        if self.conn is None:
            raise LighthouseError("not connected")
        return self.conn.request(handler, args, timeout, cancelled)

    def close(self) -> None:
        if self.conn is not None:
            self.conn.close()
        if self._own_data and self._data:
            shutil.rmtree(self._data, ignore_errors=True)
        if self._own_home and self.home:
            shutil.rmtree(self.home, ignore_errors=True)

    # -- serving the app's calls

    def serve(self, call: str, args: dict, incoming: Incoming) -> Any:
        inst = self._instance(args["instance"]) if "instance" in args else None
        attached = list(self.attached.get(inst.id, ())) if inst else []
        known = definition.call(call, system=True)
        if known is None or known.where == definition.PANEL:
            raise NotFound(f"{call}: not a call the backend makes")
        with self.lock:
            self.calls.append((call, {**{k: v for k, v in args.items() if k != "instance"},
                                      **({"instance": inst.id} if inst else {})}))
        try:
            if self.manifest is not None:
                capabilities.check(self.manifest, call, args, attached, definition.BACKEND,
                                   capabilities.first_party(self.manifest))
            else:
                capabilities.arguments(known, args)
        except Refused as exc:
            with self.lock:
                self.refused.append((call, str(exc)))
            raise
        part, what = call.split(".", 1)
        if part == "docs":
            return self._docs(what, args)
        fn = getattr(self, f"_{part}_{what}", None)
        if fn is None and call in definition.SYSTEM:
            return self._pushes(call, args, incoming) if known.stream else self._pane(call, args)
        return fn(inst, args, incoming)

    def _instance(self, d: Any) -> Instance:
        iid = d.get("id") if isinstance(d, dict) else None
        with self.lock:
            got = self.instances.get(str(iid))
        if got is None:
            raise NotFound(f"{iid}: no open instance of {self.name}")
        return got

    def _agent(self, channel: str, inst: Optional[Instance]) -> dict:
        state = self._state(channel)
        return {"channel": channel, "agent": channel, "name": state.get("name") or channel, "avatar": None,
                "folder": inst.folder if inst else None, "status": state.get("status"),
                "own": bool(inst) and channel in self.own.get(inst.id, ())}

    def _state(self, channel: str) -> dict:
        return {"status": "idle", "turn_over": True, "asking": None, "failing": None, "stopped": None,
                "name": channel, **self.states.get(channel, {})}

    def _agents_attached(self, inst, args, _):
        return list(self.attached.get(inst.id, ()))

    def _agents_list(self, inst, args, _):
        mine = [self._agent(c, inst) for c in self.attached.get(inst.id, ())]
        others = [{"own": False, **_agent_named(a)} for a in self.actors
                  if a.get("channel") not in self.attached.get(inst.id, ())]
        return mine + (others if args.get("all") else [])

    def _agents_harnesses(self, inst, args, _):
        return [dict(h) for h in self.harnesses]

    def _agents_attach(self, inst, args, _):
        self.attach(inst, str(args["channel"]))

    def _agents_detach(self, inst, args, _):
        self.detach(inst, str(args["channel"]))

    def _agents_state(self, inst, args, _):
        return self._state(str(args["channel"]))

    def _agents_states(self, inst, args, incoming):
        def channels():
            mine = list(self.attached.get(inst.id, ()))
            return mine + ([a["channel"] for a in self.actors if a.get("channel") not in mine] if args.get("all") else [])

        def items():
            seen: Dict[str, dict] = {}
            while not incoming.cancelled.is_set():
                with self.lock:
                    now = {c: self._state(c) for c in channels()}
                for c, state in now.items():
                    if seen.get(c) != state:
                        seen[c] = state
                        yield {"channel": c, "agent": c, "state": state}
                with self.changed:
                    self.changed.wait(0.5)
        return Streamed(items(), cancel=self._ring)

    def _agents_send(self, inst, args, _):
        with self.lock:
            self.sent.append((str(args["channel"]), str(args["text"])))
        if self.manifest is not None and self.manifest.capabilities.chat and capabilities.first_party(self.manifest):
            return {"channel": args["channel"], "queued": False, "terminal": args["channel"] in self.terminals}
        return {"channel": args["channel"], "agent": args["channel"]}

    def _agents_answer(self, inst, args, _):
        with self.lock:
            self.answered.append((str(args["channel"]), str(args["call"]), dict(args["choice"])))

    def _agents_interrupt(self, inst, args, _):
        with self.lock:
            self.interrupted.append(str(args["channel"]))

    def _agents_transcript(self, inst, args, _):
        after = int(args.get("after") or 0)
        return {"items": [i for i in self.transcripts.get(str(args["channel"]), []) if int(i.get("row_id", 0)) > after]}

    def _agents_start(self, inst, args, _):
        channel = f"agent-{len(self.started) + 1}"
        with self.changed:
            self.started.append({"channel": channel, **{k: v for k, v in args.items() if k != "instance"}})
            # (1.19) at work as the platform says one is till its first message has reached it -- the test ends its
            # turn (set_state(channel, status="idle", turn_over=True)) -- unless the test said its state already
            self.states.setdefault(channel, {"status": "starting", "turn_over": False})
            self.changed.notify_all()
        if args.get("attach", True) is not False:
            self.attach(inst, channel, own=True)            # (1.18) the instance's own
        return channel

    def _agents_close(self, inst, args, _):
        """(1.19) One of the instance's own agents closed, as the platform closes it -- any other refused; Chat's
        (the system tier's: any agent) answered as the pane's calls are."""
        channel = str(args["channel"])
        if self.manifest is not None and self.manifest.capabilities.chat and capabilities.first_party(self.manifest):
            return self._pane("agents.close", args)
        with self.changed:
            if channel not in self.own.get(inst.id, ()):
                message = f"{channel}: not one of this {self.manifest.label if self.manifest else self.name}'s own " \
                          f"agents -- an app closes only its own"
                self.refused.append(("agents.close", message))
                raise Refused(message)
            self.agents_closed.append(channel)
            self.states[channel] = {**self.states.get(channel, {}), "status": "closed", "turn_over": True,
                                    "stopped": "closed"}
            self.changed.notify_all()
        return None

    def _events_read(self, inst, args, _):
        return self._rows(inst, [str(t) for t in args["types"]], int(args.get("after") or 0), args.get("channel"),
                          int(args.get("limit") or 500))

    def _rows(self, inst: Instance, types: List[str], after: int, channel: Optional[str], limit: int) -> List[dict]:
        with self.lock:
            out = []
            for r in self.rows:
                p = r["properties"]
                own = r["type"].startswith(self.name + ".") or r["type"] in HOST_RECORDS or r["type"] in CONTEXT_TYPES
                if r["type"] not in types or r["row_id"] <= after or (own and p.get("instance") != inst.id):
                    continue
                if channel is not None and p.get("channel") != channel:
                    continue
                out.append({**r, "agent": p.get("channel")})   # (1.25) its agent, as the platform names it
            return out[:max(1, limit)]

    def _events_subscribe(self, inst, args, incoming):
        types, after, channel = [str(t) for t in args["types"]], int(args.get("after") or 0), args.get("channel")
        if channel is not None and channel not in self.attached.get(inst.id, ()):
            raise Refused(f"{channel}: not an agent attached to this instance")

        began = self._streams_ended

        def items():
            last = after
            while not incoming.cancelled.is_set() and self._streams_ended == began:
                for r in self._rows(inst, types, last, channel, 10_000):
                    last = max(last, r["row_id"])
                    yield r
                with self.changed:
                    if not any(r["row_id"] > last for r in self.rows):
                        self.changed.wait(0.5)
        return Streamed(items(), cancel=self._ring)

    def _events_insert(self, inst, args, _):
        channel = args.get("channel")
        if channel is not None and channel not in self.attached.get(inst.id, ()):
            raise Refused(f"{channel}: not an agent attached to this instance")
        made = []
        for e in args["events"]:
            if not isinstance(e, dict) or not isinstance(e.get("type"), str) or "payload" not in e:
                raise Invalid(f"not an event: {str(e)[:120]}")
            made.append(e)
        with self.changed:
            for e in made:
                eid = e.get("id") if isinstance(e.get("id"), str) and e.get("id") else None
                if eid is not None and any(r.get("id") == eid and r["properties"].get("channel") == channel
                                           for r in self.rows):
                    continue                              # stored already, as ag stores an id once (a channel's)
                self.rows.append({"row_id": len(self.rows) + 1, "type": e["type"], "payload": e["payload"],
                                  "text": e.get("text"), "at": time.time(), **({"id": eid} if eid else {}),
                                  "properties": {**(e.get("properties") or {}), "app": self.name,
                                                 "instance": inst.id, **({"channel": channel} if channel else {})}})
            self.changed.notify_all()

    def _edits_check(self, inst, args, _):
        return self.guarded.get(args["path"])        # (1.6: why an agent's edit of it is refused, or None)

    def _tools_call(self, inst, args, _):
        tool = str(args["tool"])
        if self.manifest is not None:
            t = self.manifest.tool(tool)
            if t is None:
                raise NotFound(f"{tool}: not a tool of {self.manifest.label}")
            if not t.respond:
                return {"content": [{"type": "text", "text": t.reply}], "isError": False}   # (1.13: no app answers it)
            if t.handled_by == "panel":
                raise Refused(f"{tool}: its panel answers it, and the fake Lighthouse has no panel")
        return self.ask("tool", {"instance": inst.to_dict(), "tool": tool, "args": dict(args.get("args") or {}),
                                 "caller": {"gatherer": inst.gatherer}})

    def _apps_use(self, inst, args, _):
        """(1.32) An instance of another app for this one to use: the one it kept (`kept`), while the fake has it
        for that app in its group, else a new one -- {instance, link}."""
        app = str(args["app"])
        with self.lock:
            kept = self.used.get(str(args.get("kept") or ""))
            if kept is None or kept["app"] != app or kept["gatherer"] != inst.gatherer:
                n = sum(1 for u in self.used.values() if u["app"] == app) + 1
                kept = {"id": f"{app}-{n}", "app": app, "gatherer": inst.gatherer, "folder": inst.folder, "title": "",
                        "data": {}, "name": "", "by": inst.id}
                self.used[kept["id"]] = kept
        return {"instance": {k: v for k, v in kept.items() if k != "by"}, "link": f"ag://{app}?instance={kept['id']}"}

    def _apps_call(self, inst, args, _):
        """(1.32) A tool of another app, called as this one: on an instance apps.use gave it, in its group (NotFound
        else); answered by `app_tools` (module doc)."""
        app, iid, tool = str(args["app"]), str(args["target"]), str(args["tool"])
        with self.lock:
            kept = self.used.get(iid)
        if kept is None or kept["app"] != app or kept["gatherer"] != inst.gatherer:
            raise NotFound(f"{iid}: no {app} of this group open")
        caller = {"channel": None, "agent": None, "gatherer": inst.gatherer, "app": self.name, "app_instance": inst.id}
        given = dict(args.get("args") or {})
        with self.lock:
            self.app_calls.append((app, iid, tool, given, caller))
        fn = self.app_tools.get(app, {}).get(tool)
        if fn is None:
            return {"content": [{"type": "text", "text": f"{tool}: not a tool of {app}"}], "isError": True}
        got = fn(given, caller)
        if isinstance(got, dict) and "content" in got:
            return got
        text = got if isinstance(got, str) else json.dumps(got)
        return {"content": [{"type": "text", "text": text}], "isError": False}

    def _notices_send(self, inst, args, _):
        nid = secrets.token_hex(6)
        with self.lock:
            self.notices.append({"id": nid, "instance": inst.id, "title": args["title"], "text": args.get("text") or "",
                                 "key": args.get("key"),
                                 "show": ["ag"] if args.get("show") is None else list(args["show"]),   # []: listed only
                                 "where": args.get("where")})
        return nid

    def _notices_clear(self, inst, args, _):
        with self.lock:
            self.cleared.append((inst.id, str(args["which"])))

    def _docs(self, what: str, args: dict) -> Any:
        if self.docs is None:
            raise Refused("the fake Lighthouse has no shared files: give it `docs`")
        fn = getattr(self.docs, what, None)
        if fn is None:
            raise NotFound(f"docs.{what}: the fake's `docs` has no such method")
        return fn(**{k: v for k, v in args.items() if k != "instance"})

    def _badges_set(self, inst, args, _):
        key = (inst.id, str(args["badge"]), str(args["channel"]))
        with self.lock:
            if args.get("value"):
                self.badges[key] = {"value": args["value"], "tip": args.get("tip") or ""}
            else:
                self.badges.pop(key, None)

    def _status_set(self, inst, args, _):
        with self.lock:
            if args.get("text"):
                self.status[str(args["item"])] = {"text": args["text"], "tip": args.get("tip") or ""}
            else:
                self.status.pop(str(args["item"]), None)

    def _panels_tell(self, inst, args, _):
        with self.lock:
            self.told.append((inst.id, args["message"]))

    def _panels_count(self, inst, args, _):
        return int(self.panels.get(inst.id, 0))

    def _instances_list(self, inst, args, _):
        with self.lock:
            return [i.to_dict() for i in self.instances.values()]

    # -- the system tier's: an agent's pane (`chat`)

    def _pane(self, call: str, args: dict) -> Any:
        given = {k: v for k, v in args.items() if k != "instance"}
        got = self.answers.get(call, None if definition.SYSTEM[call].returns == "null" else {})
        return got(given) if callable(got) else got

    def _agents_view(self, inst, args, incoming):
        channel, detail = str(args["channel"]), bool(args.get("detail"))

        def items():
            seen: Dict[str, Any] = {}
            while not incoming.cancelled.is_set():
                with self.lock:
                    now = {"detail": self.details.get(channel, {})} if detail else {}
                for name, value in now.items():
                    if seen.get(name) != value:
                        seen[name] = value
                        yield {name: value}
                with self.changed:
                    self.changed.wait(0.5)
        return Streamed(items(), cancel=self._ring)

    def _pushes(self, call: str, args: dict, incoming: Incoming) -> Streamed:
        """A system stream with no answer of its own here: `answers[call]` first, if given, then each item pushed."""
        given = {k: v for k, v in args.items() if k != "instance"}
        first = self.answers.get(call)
        waiting: List[Any] = [] if first is None else [first(given) if callable(first) else first]
        with self.lock:
            self._pushed.setdefault(call, []).append(waiting)

        def items():
            try:
                while not incoming.cancelled.is_set():
                    with self.changed:
                        if not waiting:
                            self.changed.wait(0.5)
                        now, waiting[:] = list(waiting), []
                    yield from now
            finally:
                with self.lock:
                    self._pushed[call].remove(waiting)
        return Streamed(items(), cancel=self._ring)

    def push(self, call: str, item: Any) -> None:
        """An item told to every open stream of system call `call` (one with no answer of its own here: module doc)."""
        with self.changed:
            for waiting in self._pushed.get(call, []):
                waiting.append(item)
            self.changed.notify_all()

    # -- the system tier's: the shell's (home, organize, layout, ...)

    def _home_of(self, topics: Any) -> dict:
        with self.lock:
            home = json.loads(json.dumps(self.home_data))
        return home if not topics else {k: v for k, v in home.items() if k in topics or k == "now"}

    def _home_read(self, inst, args, _):
        return self._home_of(args.get("topics"))

    def _home_watch(self, inst, args, incoming):
        topics = args.get("topics")

        def items():
            told = None
            while not incoming.cancelled.is_set():
                with self.lock:
                    v = self._home_v
                if v != told:
                    told = v
                    yield {"home": self._home_of(topics), "v": v}
                with self.changed:
                    if self._home_v == told:
                        self.changed.wait(0.5)
        return Streamed(items(), cancel=self._ring)

    def set_home(self, home: dict) -> None:
        """The home as the platform lists it now (home.read's): told whole to each home.watch stream."""
        with self.changed:
            self.home_data = json.loads(json.dumps(home))
            self._home_v += 1
            self.changed.notify_all()

    def _apps_list(self, inst, args, _):
        if "apps.list" in self.answers:
            return self._pane("apps.list", args)
        with self.lock:
            mine = [i for i in self.instances.values() if not args.get("group") or i.gatherer == args["group"]]
            return {"apps": [], "broken": [], "instances": [i.to_dict() for i in mine],
                    "attached": {i.id: list(self.attached.get(i.id, ())) for i in mine}}

    def _apps_close(self, inst, args, _):
        """Any app's instance closed (the system tier's): one of the fake's own as the platform closes one."""
        with self.lock:
            own = self.instances.get(str(args["id"]))
        if own is not None:
            self.close_instance(own)
        with self.lock:
            self.closed.append(str(args["id"]))

    def _agents_detail(self, inst, args, _):
        return self.details.get(str(args["channel"]), {})

    def set_detail(self, channel: str, detail: dict) -> None:
        """What agents.view tells of `channel`'s detail, told again to its streams."""
        with self.changed:
            self.details[channel] = detail
            self.changed.notify_all()

    def _agents_terminal(self, inst, args, incoming):
        channel = str(args["channel"])
        if args.get("open"):
            self.terminals.setdefault(channel, {"out": bytearray(), "exit": None})
        if int(args["cols"]) > 0 and int(args["rows"]) > 0:                 # (0 x 0: left as it is)
            with self.lock:
                self.resized.append((channel, int(args["cols"]), int(args["rows"])))

        def items():
            at = -1
            while not incoming.cancelled.is_set():
                with self.lock:
                    t = self.terminals.get(channel)
                    out, code = (bytes(t["out"]), t["exit"]) if t is not None else (None, None)
                if out is None:
                    yield {"exit": None, **({} if at >= 0 else {"none": True})}
                    return
                if len(out) > at:
                    yield {"data": out[max(at, 0):], "at": len(out), "reset": at < 0}
                    at = len(out)
                if code is not None:
                    yield {"exit": code}
                    return
                with self.changed:
                    self.changed.wait(0.5)
        return Streamed(items(), cancel=self._ring)

    def set_terminal(self, channel: str, printed: bytes = b"") -> None:
        """Agent `channel`'s terminal open, having printed `printed`."""
        with self.changed:
            self.terminals[channel] = {"out": bytearray(printed), "exit": None}
            self.changed.notify_all()

    def print_to(self, channel: str, data: bytes) -> None:
        with self.changed:
            self.terminals[channel]["out"] += data
            self.changed.notify_all()

    def exit_terminal(self, channel: str, code: Optional[int] = 0) -> None:
        with self.changed:
            self.terminals[channel]["exit"] = code
            self.changed.notify_all()

    def _agents_type(self, inst, args, _):
        with self.lock:
            self.typed.append((str(args["channel"]), bytes(args["data"])))

    def _agents_resize(self, inst, args, _):
        with self.lock:
            self.resized.append((str(args["channel"]), int(args["cols"]), int(args["rows"])))

    def _agents_upload(self, inst, args, _):
        import mimetypes
        kind = str(args.get("type") or "") or mimetypes.guess_type(str(args.get("name") or ""))[0] or ""
        folder = os.path.join(self._data_home(None, {}, None), "uploads")   # the platform's layout of its home
        os.makedirs(folder, exist_ok=True)
        path = os.path.join(folder, secrets.token_hex(8) + (mimetypes.guess_extension(kind) or ""))
        with open(path, "wb") as fh:
            fh.write(bytes(args["data"]))
        return {"path": path}

    def _instances_close(self, inst, args, _):
        """The instance ended by the app itself (1.3), as the platform closes one: its `close` handler told, then it is
        gone (`closed`: the ids so closed)."""
        self.close_instance(inst)
        with self.lock:
            self.closed.append(inst.id)

    def _instances_retitle(self, inst, args, _):
        """(1.29) What the instance shows now, its app's word: its title and a line more under it (`details`), kept as
        the platform keeps them (each one line: the title 120 characters at most, the line 200)."""
        title = " ".join(str(args.get("title") or "").split())[:120]
        detail = " ".join(str(args.get("detail") or "").split())[:200]
        with self.lock:
            now = self.instances.get(inst.id)
            if now is None:
                raise NotFound(f"{inst.id}: not open")
            self.instances[inst.id] = Instance(**{**now.to_dict(), "title": title})
            self.details[inst.id] = detail

    def _data_home(self, inst, args, _):
        if self.home is None:
            self.home, self._own_home = tempfile.mkdtemp(prefix=f"lighthouse-{self.name}-home-"), True
        return self.home

    def _settings_get(self, inst, args, _):
        """Each declared setting: the user's value (`settings`), else its default."""
        declared = self.manifest.settings if self.manifest is not None else ()
        with self.lock:
            return {**{x.name: x.default for x in declared}, **self.settings}

    def set_settings(self, **values: Any) -> dict:
        """The user's change of the app's settings, as the Apps page makes one: each value checked as the platform
        checks it (Invalid), kept, and the app's settings_changed handler told -> all of them now."""
        from lighthouse_interface.manifest import setting_value
        for name, value in values.items():
            declared = self.manifest.setting(name) if self.manifest is not None else None
            if declared is None and self.manifest is not None:
                raise Invalid(f"{name}: not a setting of {self.manifest.label}")
            try:
                values[name] = setting_value(declared, value) if declared is not None else value
            except ValueError as exc:
                raise Invalid(str(exc)) from None
        with self.lock:
            self.settings.update(values)
        now = self._settings_get(None, {}, None)
        self.ask("settings_changed", {"settings": now})
        return now

    def panel_open(self, inst: Instance) -> str:
        """A panel of `inst` connected, as the platform tells the app (panel_opened) -> its id."""
        panel = secrets.token_hex(8)
        with self.lock:
            self.panels[inst.id] = int(self.panels.get(inst.id, 0)) + 1
        self.ask("panel_opened", {"instance": inst.to_dict(), "panel": panel})
        return panel

    def panel_close(self, inst: Instance, panel: str) -> None:
        """That panel gone (panel_closed)."""
        with self.lock:
            self.panels[inst.id] = max(0, int(self.panels.get(inst.id, 0)) - 1)
        self.ask("panel_closed", {"instance": inst.to_dict(), "panel": panel})

    def _data_folder(self, inst, args, _):
        if self._data is None:
            self._data = tempfile.mkdtemp(prefix=f"lighthouse-{self.name}-data-")
        os.makedirs(self._data, exist_ok=True)
        return self._data

    def served_file(self, inst: Optional[Instance], named: dict) -> str:
        """The real path of the file a request's answer names (Response.file_at), if the app may serve it, as the
        platform checks it (capabilities.served_file): under its data folder, the instance's folder, its own folder,
        or (docs) the root it names. Refused, NotFound."""
        folders = [self._data_folder(None, {}, None), inst.folder if inst is not None else None,
                   self.manifest.folder if self.manifest is not None else None]
        if self.manifest is None:
            from lighthouse_interface.manifest import parse
            m = parse({"name": self.name, "capabilities": {"docs": self.docs is not None}})
        else:
            m = self.manifest
        return capabilities.served_file(m, named, folders)

    def _ring(self) -> None:
        with self.changed:
            self.changed.notify_all()

    # -- driving the app, as the platform does

    def open(self, folder: Optional[str] = None, args: Optional[dict] = None, gatherer: Optional[str] = None,
             instance_id: Optional[str] = None) -> Instance:
        """A new instance, opened by its `open` handler -> it, its title and data the app's. A folder from `~` is kept
        as given, as the platform keeps the folder of an instance on another machine."""
        kept = folder if folder and folder.startswith("~") else os.path.realpath(folder) if folder else None
        made = Instance(id=instance_id or secrets.token_hex(8), app=self.name, gatherer=gatherer or self.group,
                        folder=kept)
        with self.lock:
            self.instances[made.id] = made
            self.attached.setdefault(made.id, [])
        got = Instance.from_dict(self.ask("open", {"instance": made.to_dict(), "args": dict(args or {})}))
        made = Instance(**{**made.to_dict(), "title": got.title, "data": dict(got.data)})
        with self.lock:
            self.instances[made.id] = made
        return made

    def close_instance(self, inst: Instance) -> None:
        self.ask("close", {"instance": inst.to_dict()})
        with self.lock:
            self.instances.pop(inst.id, None)
            self.attached.pop(inst.id, None)
            self.own.pop(inst.id, None)

    def attach(self, inst: Instance, channel: str, own: bool = False) -> None:
        with self.lock:
            if own and channel not in self.own.setdefault(inst.id, []):
                self.own[inst.id].append(channel)
            mine = self.attached.setdefault(inst.id, [])
            if channel in mine:
                return
            mine.append(channel)
        self._ring()
        self.ask("attached", {"instance": inst.to_dict(), "channel": channel, "agent": channel})

    def detach(self, inst: Instance, channel: str) -> None:
        with self.lock:
            if channel not in self.attached.get(inst.id, []):
                return
            self.attached[inst.id].remove(channel)
            if channel in self.own.get(inst.id, []):
                self.own[inst.id].remove(channel)
        self._ring()
        self.ask("detached", {"instance": inst.to_dict(), "channel": channel, "agent": channel})

    def end_subscriptions(self) -> None:
        """Every events.subscribe stream open now ended from the platform's side, as a platform going ends them: what
        follows them (events.on) subscribes again."""
        with self.changed:
            self._streams_ended += 1
            self.changed.notify_all()

    def set_state(self, channel: str, **state: Any) -> None:
        """An agent's state as agents.state answers it, and agents.states tells."""
        with self.changed:
            self.states[channel] = {**self.states.get(channel, {}), **state}
            self.changed.notify_all()


class FakeLighthouse:
    """An app run against a FakePlatform in this process (module doc): `setup`, a function given the object to register
    its handlers on (an app's `setup(lighthouse)`, which its program calls with `connect()`'s). `folder`: the app's,
    whose app.toml says its name and what it may call (or `manifest`, read already); `data` and `home`: what
    data.folder and data.home answer, from the first call on (`setup`'s own); `calls`: what the fake says it serves in
    its hello (`lighthouse.has`); `timeout`: how long each call the test makes waits.
    `fake.lighthouse`: the object, as the app's handlers have it."""

    def __init__(self, setup: Callable[[Any], Any], folder: Optional[str] = None,
                 manifest: Optional[Manifest] = None, name: Optional[str] = None, data: Optional[str] = None,
                 docs: Any = None, calls: Optional[List[str]] = None, timeout: float = 30.0,
                 home: Optional[str] = None):
        if manifest is None and folder is not None:
            manifest = load(folder)
        self.setup = setup
        if not name:
            name = manifest.name if manifest is not None else "app"
        self.platform = FakePlatform(name, manifest, data, docs, home=home)
        self.timeout = timeout
        a_r, d_w = os.pipe()
        d_r, a_w = os.pipe()
        app_in, app_out = os.fdopen(a_r, "rb"), os.fdopen(a_w, "wb")
        dash_in, dash_out = os.fdopen(d_r, "rb"), os.fdopen(d_w, "wb")
        got: Dict[str, Any] = {}

        def connecting() -> None:
            try:
                got["session"] = connect(self.setup, app_in, app_out, name)
            except BaseException as exc:  # noqa: BLE001 - the test is told
                got["error"] = exc
        t = threading.Thread(target=connecting, name=f"fake-{name}-app", daemon=True)
        t.start()
        try:
            self.platform.connect(dash_in, dash_out, calls)
        except LighthouseError:
            t.join(timeout)
            if "error" in got:
                raise got["error"]
            raise
        t.join(timeout)
        if "error" in got:
            self.platform.close()
            raise got["error"]
        self.session: Session = got["session"]
        self.lighthouse = self.session.lighthouse

    def __getattr__(self, name: str) -> Any:
        return getattr(self.__dict__["platform"], name)       # what it recorded, and what it answers with

    @property
    def home(self) -> Optional[str]:
        """What data.home answers (a temporary folder, unless set)."""
        return self.platform.home

    @home.setter
    def home(self, value: Optional[str]) -> None:
        self.platform.home = value

    # -- the app's handlers

    def open(self, folder: Optional[str] = None, args: Optional[dict] = None, gatherer: Optional[str] = None) -> Instance:
        return self.platform.open(folder, args, gatherer)

    def close(self, inst: Optional[Instance] = None) -> None:
        """`inst` closed (its `close` handler); none given, the whole fake: the app's connection ends, its followers
        closed (as `lighthouse.run()` returning closes them)."""
        if inst is not None:
            return self.platform.close_instance(inst)
        self.platform.close()
        if self.session.conn is not None:
            self.session.conn.wait(self.timeout)
            self.session.conn.close()
        with self.session.lock:
            followers = [*self.session.followers, *self.session.each]
        for f in followers:
            f.close()

    def sleep(self, inst: Instance) -> None:
        self.platform.ask("sleep", {"instance": inst.to_dict()}, self.timeout)

    def attach(self, inst: Instance, channel: str, own: bool = False) -> None:
        """Agent `channel` attached to `inst`: its `attached` handler told. `own` (1.18): one the app made for it, as
        its [[agents]] make them -- agents.list says it is its own."""
        self.platform.attach(inst, channel, own)

    def detach(self, inst: Instance, channel: str) -> None:
        """Agent `channel` detached from `inst`: its `detached` handler told."""
        self.platform.detach(inst, channel)

    def folded(self, inst: Instance, was: str, title: str = "") -> None:
        self.platform.ask("folded", {"instance": inst.to_dict(), "was": was, "title": title or was}, self.timeout)

    def tool(self, inst: Instance, tool: str, args: Optional[dict] = None,
             caller: Union[None, str, dict] = None, cancelled: Optional[threading.Event] = None) -> dict:
        """Its tool called: by the agent `caller` (a channel), or the user (None) -> {content, isError}. A tool it
        doesn't have, or a refusal its handler raised: the error, raised. (2026-12-10) `cancelled`: set while it runs,
        the call cancelled as the platform cancels one whose agent stopped waiting -- the handler's `caller.cancelled`
        set -- and LighthouseError "cancelled" raised here."""
        who = _caller_said(caller, inst)
        return self.platform.ask("tool", {"instance": inst.to_dict(), "tool": tool, "args": dict(args or {}),
                                           "caller": who}, self.timeout, cancelled)

    def text(self, inst: Instance, tool: str, args: Optional[dict] = None, caller: Union[None, str, dict] = None) -> str:
        """A tool's answer as its text (the error's, for an error result)."""
        got = self.tool(inst, tool, args, caller)
        return "\n".join(c.get("text", "") for c in got.get("content") or [] if c.get("type") == "text")

    def request(self, inst: Optional[Instance], method: str = "GET", path: str = "",
                query: Optional[Dict[str, str]] = None, body: Union[bytes, dict, list, None] = b"",
                panel: Optional[str] = None) -> Response:
        """Its panel's request -> its Response; a streamed one with `stream`, its items as they come ((name, value)
        for events, bytes for chunks, (head, data) for frames). `body` bytes, or JSON (a dict, a list); `panel`: as
        that panel asked (panel_open's id)."""
        raw = body if isinstance(body, (bytes, bytearray)) else (b"" if body is None else json.dumps(body).encode())
        got = self.platform.ask("request", {**({"instance": inst.to_dict()} if inst else {}), "method": method,
                                             "path": path, "query": {"_here": "1", **(query or {})},
                                             "body": bytes(raw), **({"panel": panel} if panel else {})},
                                 self.timeout)
        if not isinstance(got, Stream):
            if isinstance(got.get("file"), dict):        # a file the platform serves: checked as it checks one
                named = dict(got["file"])
                named["path"] = self.platform.served_file(inst, named)
                return Response(int(got["status"]), b"", dict(got.get("headers") or {}), file=named)
            return Response(int(got["status"]), bytes(got.get("body") or b""), dict(got.get("headers") or {}))
        head = next(got)
        r = Response(int(head.get("status", 200)), b"", dict(head.get("headers") or {}))
        events, framed = r.is_events(), r.is_frames()
        r.stream = ((i["event"], i["data"]) if events else (i["head"], i.get("data")) if framed else i for i in got)
        return r

    def json(self, inst: Optional[Instance], method: str = "GET", path: str = "", body: Any = None,
             query: Optional[Dict[str, str]] = None, panel: Optional[str] = None) -> Tuple[int, Any]:
        """Its panel's request, as the panel kit's `lighthouse.request` makes one -> (status, its JSON answer)."""
        r = self.request(inst, method, path, query, body if body is not None else b"", panel)
        return r.status, (json.loads(r.body) if r.body else None)

    def guard(self, inst: Instance, path: str, caller: Union[None, str, dict] = None) -> Optional[str]:
        who = _caller_said(caller, inst)
        return self.platform.ask("guard", {"instance": inst.to_dict(), "path": path, "caller": who}, self.timeout)

    def scheduled(self, schedule: str, due: Optional[float] = None) -> Optional[float]:
        return self.platform.ask("scheduled", {"schedule": schedule, "due": time.time() if due is None else due},
                                  self.timeout)

    def takes_over(self, inst: Instance) -> int:
        return int(self.platform.ask("takes_over", {"instance": inst.to_dict()}, self.timeout))

    def command(self, name: str, target: Optional[dict] = None) -> Any:
        """(1.4) Its command `name` run, as the user picks it on `target` ({point, ...}; none: in the palette): what it
        answers. Refused, as the platform refuses it, unless the target is of its point's shape and the manifest
        offers the command there."""
        from lighthouse_interface.contributions import target_of
        target = dict(target or {"point": "palette"})
        point = str(target.get("point") or "")
        given = target_of(point, target)
        m = self.platform.manifest
        if m is not None and not m.offers(name, point):
            raise Refused(f"{name}: not a command {m.label} offers at {point}")
        return self.platform.ask("command", {"name": name, "target": given}, self.timeout)

    def native(self) -> Stream:
        """The desktop app's link: a stream both ways -- `send(text)` to the app, iterate what it sends."""
        return self.platform.ask("native", {}, self.timeout)

    def reattach(self, calls: Optional[List[str]] = None) -> dict:
        """The platform attaching the app again, as after a dropped stream to its process (the protocol's reattach):
        the app's calls waiting fail (Gone), the streams both ways end, its handlers and state stay -> its hello
        again."""
        return self.platform.reattach(calls, self.timeout)

    def events(self, kind: Optional[str] = None) -> List[dict]:
        """The payloads of the events it inserted (of type `kind`)."""
        with self.platform.lock:
            return [r["payload"] for r in self.platform.rows if kind is None or r["type"] == kind]

    def __enter__(self) -> "FakeLighthouse":
        return self

    def __exit__(self, *exc: Any) -> None:
        self.close()



__all__ = ["FakeLighthouse", "FakePlatform", "hello"]
