"""The `galaxia` object's calls, typed: GENERATED from the interface's definition by `python -m
galaxia_app.generate` -- not edited by hand (`--check`, and tests/test_galaxia_definition.py, fail when it is stale).
Each part a class, each call a method:

    Galaxia<Part>     the unbound object's part (`galaxia.<part>`): the app's own calls, and the handlers it registers
                      (parts.py's Galaxia<Part>Own); an instance's call asked of it raises Invalid
    Here<Part>        the bound object's part (`galaxia.at(instance).<part>`, `here`): each call of the instance's
    GalaxiaParts      the unbound object's parts, as app.py's Galaxia has them
    HereParts         the bound object's, as app.py's Here has them

A call blocks until it is answered; one answered by a stream returns a Stream. Its failure raises Refused (or Busy),
NotFound, Gone, Invalid, or a GalaxiaError of another kind."""

from typing import Any, Dict, List, Optional

from galaxia_interface.protocol import Stream

from . import parts


class GalaxiaAgents(parts.GalaxiaAgentsOwn):
    _part = "agents"


class GalaxiaBadges(parts.Part):
    _part = "badges"


class GalaxiaCommands(parts.GalaxiaCommandsOwn):
    _part = "commands"


class GalaxiaData(parts.Part):
    _part = "data"

    def folder(self) -> str:
        """its own folder: <home>/apps/<name>/data"""
        return self._call("data.folder", {})

    def home(self) -> str:
        """Lighthouse's home the platform runs on: its folder (a home copied elsewhere is another). 1.2"""
        return self._call("data.home", {})


class GalaxiaDocs(parts.Part):
    _part = "docs"


class GalaxiaEdits(parts.GalaxiaEditsOwn):
    _part = "edits"


class GalaxiaEvents(parts.GalaxiaEventsOwn):
    _part = "events"


class GalaxiaInstances(parts.GalaxiaInstancesOwn):
    _part = "instances"

    def list(self) -> List[Any]:
        """the app's open instances, in every group"""
        return self._call("instances.list", {})


class GalaxiaMachines(parts.Part):
    _part = "machines"

    def list(self) -> List[Any]:
        """the machines the home reaches, the home itself (`local`) first: [{name, reach, home, state, since}] --
        `reach` the command that gives a pipe to it, `home` its Lighthouse folder there, `state` "reachable" or
        "unreachable" (`since`: when it was lost, or null). 1.6 (capability `machines`)"""
        return self._call("machines.list", {})

    def listing(self, name: str, dir: Optional[str] = None) -> Dict[str, Any]:
        """(step 35) the folders in `dir` (none: the machine's home folder) on machine `name` (`local`: this one),
        folders only, for a start box's Browse… -- listed there by a program run once on it through its
        supervisor, nothing placed or kept -> {dir, home, folders, more}. not_found: not listed; unavailable: its
        link is down or it does not answer; invalid: `dir` is not a folder there (capability `machines`)"""
        return self._call("machines.listing", {"name": name, "dir": dir})

    def add(self, name: str, reach: List[Any], home: Optional[str] = None) -> Dict[str, Any]:
        """a machine added to the home's list, or changed: `reach` the command that gives a pipe to it (["ssh", "vm",
        "python3", "-"]), `home` its Lighthouse folder there (none: ~/.galaxia-node) -> it, as machines.list says
        it. A link to it is kept up from then on, its supervisor started there through it. 1.6 (capability
        `machines`)"""
        return self._call("machines.add", {"name": name, "reach": reach, "home": home})

    def remove(self, name: str) -> None:
        """a machine taken off the home's list: its link closed (what runs there runs on). 1.6 (capability
        `machines`)"""
        return self._call("machines.remove", {"name": name})


class GalaxiaNative(parts.GalaxiaNativeOwn):
    _part = "native"


class GalaxiaNotices(parts.Part):
    _part = "notices"


class GalaxiaPanels(parts.GalaxiaPanelsOwn):
    _part = "panels"


class GalaxiaRequests(parts.GalaxiaRequestsOwn):
    _part = "requests"


class GalaxiaSchedules(parts.GalaxiaSchedulesOwn):
    _part = "schedules"


class GalaxiaSettings(parts.GalaxiaSettingsOwn):
    _part = "settings"

    def get(self) -> Dict[str, Any]:
        """{name: value} of each of its manifest's [[settings]]: the user's, else its default. 1.2"""
        return self._call("settings.get", {})


class GalaxiaStatus(parts.Part):
    _part = "status"

    def set(self, item: str, text: Optional[str] = None, tip: Optional[str] = None) -> None:
        """one of the manifest's [[status]] items set in the top bar: `text` what it shows (40 characters at most;
        none, or "": hidden), `tip` what a pointer on it reads. The app's own, not an instance's; kept until set
        again, or the app is uninstalled. 1.4"""
        return self._call("status.set", {"item": item, "text": text, "tip": tip})


class GalaxiaTools(parts.GalaxiaToolsOwn):
    _part = "tools"


class HereAgents(parts.HereAgentsOwn):
    _part = "agents"

    def attached(self) -> List[Any]:
        """the channels of the agents attached to the instance"""
        return self._call("agents.attached", {})

    def list(self, all: Optional[bool] = None) -> List[Any]:
        """the agents, as the platform lists them: {channel, name, avatar, folder, status} -- (1.25) agent, the same
        id as channel -- and (1.2) hue (its avatar's), said (the first line of its latest message from the user),
        last (when it last did something), harness, role ("coordinator" for a group's coordinator agent); (1.18)
        own (whether the app made it for the instance: one of its [[agents]], or one agents.start started
        attached); all: the group's"""
        return self._call("agents.list", {"all": all})

    def harnesses(self) -> List[Any]:
        """the harnesses an agent can be started on here (agents.start's `harness`), the default first: [{name,
        label}]. 1.2"""
        return self._call("agents.harnesses", {})

    @parts.renamed
    def attach(self, agent: str) -> None:
        """an agent attached to the instance"""
        return self._call("agents.attach", {"channel": agent})

    @parts.renamed
    def detach(self, agent: str) -> None:
        """agents.detach"""
        return self._call("agents.detach", {"channel": agent})

    @parts.renamed
    def state(self, agent: str) -> Dict[str, Any]:
        """{status, turn_over, asking, failing, stopped, name}: what it is doing"""
        return self._call("agents.state", {"channel": agent})

    def states(self, all: Optional[bool] = None) -> Stream:
        """each agent's state as it changes: items {channel, state} -- (1.25) and agent, the same id as channel"""
        return self._call("agents.states", {"all": all})

    @parts.renamed
    def send(
        self,
        agent: str,
        text: str,
        kind: Optional[str] = None,
        fields: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """a message to it, as the user, as Chat sends one -> {channel} -- (1.25) and agent, the same id; an agent
        not attached: capability message_actors -- "gatherer" its group's coordinator agent, started if it has
        none (1.2); `kind` (1.11): one of the app's [[messages]] kinds, `fields` its data -- the message kept as
        the app's, not the user's (by_user as its manifest says), and drawn by its kind's shape; a kind it doesn't
        declare refused (capability `message_agents`)"""
        return self._call("agents.send", {"channel": agent, "text": text, "kind": kind, "fields": fields})

    @parts.renamed
    def answer(self, agent: str, call: str, choice: Dict[str, Any]) -> None:
        """what it asks answered, as the user (capability `message_agents`)"""
        return self._call("agents.answer", {"channel": agent, "call": call, "choice": choice})

    @parts.renamed
    def interrupt(self, agent: str) -> None:
        """its turn stopped (Esc) (capability `message_agents`)"""
        return self._call("agents.interrupt", {"channel": agent})

    @parts.renamed
    def transcript(self, agent: str, after: Optional[int] = None) -> Dict[str, Any]:
        """what it said and did after a row: {items: [{row_id, type, parts}]} (capability `transcript`)"""
        return self._call("agents.transcript", {"channel": agent, "after": after})

    def start(
        self,
        text: str,
        name: Optional[str] = None,
        harness: Optional[str] = None,
        model: Optional[str] = None,
        folder: Optional[str] = None,
        attach: Optional[bool] = None,
        kind: Optional[str] = None,
        fields: Optional[Dict[str, Any]] = None,
    ) -> str:
        """a new agent of the group, its first message `text` as the user -> its channel; attached unless
        attach=False (capability message_actors); `kind` (1.16): one of the app's [[messages]] kinds, `fields` its
        data -- its first message kept as the app's, as agents.send's are (capability `message_agents`)"""
        return self._call("agents.start", {
            "text": text,
            "name": name,
            "harness": harness,
            "model": model,
            "folder": folder,
            "attach": attach,
            "kind": kind,
            "fields": fields,
        })

    @parts.renamed
    def close(self, agent: str) -> None:
        """one of the instance's own agents (agents.list's `own`: one of its [[agents]], or one agents.start started
        attached) closed, as the list's × closes one: its process ended, a turn it is in cut off, its conversation
        kept -- one never messaged forgotten; any other agent refused. 1.19 (capability `message_agents`)"""
        return self._call("agents.close", {"channel": agent})


class HereBadges(parts.Part):
    _part = "badges"

    @parts.renamed
    def set(self, badge: str, agent: str, value: Optional[str] = None, tip: Optional[str] = None) -> None:
        """one of the manifest's [[badges]] set on an agent -- on an agent attached to the instance, or, the app
        asking `actors`, any agent of the instance's group: `value` the few characters it shows (16 at most; none,
        or "": the badge taken off), `tip` what a pointer on it reads. Drawn where the agent's row is; kept until
        set again or taken off, or the instance closes. 1.4"""
        return self._call("badges.set", {"badge": badge, "channel": agent, "value": value, "tip": tip})


class HereData(parts.Part):
    _part = "data"

    def folder(self) -> str:
        """its own folder: <home>/apps/<name>/data"""
        return self._call("data.folder", {})

    def home(self) -> str:
        """Lighthouse's home the platform runs on: its folder (a home copied elsewhere is another). 1.2"""
        return self._call("data.home", {})


class HereDocs(parts.Part):
    _part = "docs"

    def listing(self, dir: str, root: str, since: Optional[float] = None) -> Dict[str, Any]:
        """a folder's entries, each with its writers, the agents that changed it lately: {gatherer, channel, at, how}
        -- (1.25) and agent, the same id as channel (capability `docs`)"""
        return self._call("docs.listing", {"dir": dir, "root": root, "since": since})

    def about(self, path: str, root: str) -> Dict[str, Any]:
        """docs.about (capability `docs`)"""
        return self._call("docs.about", {"path": path, "root": root})

    def create(self, path: str, root: str, folder: Optional[bool] = None) -> Dict[str, Any]:
        """docs.create (capability `docs`)"""
        return self._call("docs.create", {"path": path, "root": root, "folder": folder})

    def files(self, dir: str, root: str) -> Dict[str, Any]:
        """docs.files (capability `docs`)"""
        return self._call("docs.files", {"dir": dir, "root": root})

    def open(self, path: str, root: str, client: int, hold: Optional[str] = None) -> Stream:
        """the open file's stream: init, update, aware, left, state, failed (Yjs updates as bytes) (capability
        `docs`)"""
        return self._call("docs.open", {"path": path, "root": root, "client": client, "hold": hold})

    def edit(self, path: str, root: str, update: bytes) -> Dict[str, Any]:
        """docs.edit (capability `docs`)"""
        return self._call("docs.edit", {"path": path, "root": root, "update": update})

    def aware(self, path: str, root: str, update: bytes) -> None:
        """docs.aware (capability `docs`)"""
        return self._call("docs.aware", {"path": path, "root": root, "update": update})

    def hold(self, path: str, root: str, how: str) -> Dict[str, Any]:
        """docs.hold (capability `docs`)"""
        return self._call("docs.hold", {"path": path, "root": root, "how": how})

    def state(self, path: str, root: str) -> Dict[str, Any]:
        """docs.state (capability `docs`)"""
        return self._call("docs.state", {"path": path, "root": root})

    @parts.renamed
    def view(self, path: str, root: str, agent: Optional[str] = None) -> str:
        """docs.view (capability `docs`)"""
        return self._call("docs.view", {"path": path, "root": root, "channel": agent})

    def put(self, path: str, root: str, seen: str, wanted: str, by: Dict[str, Any], how: str) -> Dict[str, Any]:
        """docs.put (capability `docs`)"""
        return self._call("docs.put", {
            "path": path,
            "root": root,
            "seen": seen,
            "wanted": wanted,
            "by": by,
            "how": how,
        })

    def save(self, path: str, root: str) -> Dict[str, Any]:
        """docs.save (capability `docs`)"""
        return self._call("docs.save", {"path": path, "root": root})

    def settle(
        self,
        path: str,
        root: str,
        conflict: str,
        take: str,
        text: Optional[str] = None,
        theirs: Optional[str] = None,
        mine: Optional[str] = None,
    ) -> Dict[str, Any]:
        """docs.settle (capability `docs`)"""
        return self._call("docs.settle", {
            "path": path,
            "root": root,
            "conflict": conflict,
            "take": take,
            "text": text,
            "theirs": theirs,
            "mine": mine,
        })

    def clear_zone(self, path: str, root: str) -> Dict[str, Any]:
        """docs.clear_zone (capability `docs`)"""
        return self._call("docs.clear_zone", {"path": path, "root": root})

    def branches(self, root: str) -> List[Any]:
        """docs.branches (capability `docs`)"""
        return self._call("docs.branches", {"root": root})

    def approve(self, session: str, on: bool) -> None:
        """docs.approve (capability `docs`)"""
        return self._call("docs.approve", {"session": session, "on": on})

    def decide(self, session: str, path: str, take: str) -> None:
        """docs.decide (capability `docs`)"""
        return self._call("docs.decide", {"session": session, "path": path, "take": take})

    @parts.renamed
    def changes(self, agent: str, path: str, since: float, cwd: Optional[str] = None) -> Dict[str, Any]:
        """docs.changes (capability `docs`)"""
        return self._call("docs.changes", {"channel": agent, "path": path, "since": since, "cwd": cwd})

    def writers(self, dirs: List[Any], since: float) -> Dict[str, Any]:
        """who changed what in the folders since then: {path: [{gatherer, channel, at, how}]} -- (1.25) each with
        agent, the same id as channel (capability `docs`)"""
        return self._call("docs.writers", {"dirs": dirs, "since": since})


class HereEdits(parts.Part):
    _part = "edits"

    def check(self, path: str, caller: Dict[str, Any]) -> str:
        """whether `caller` -- a tool call's caller as the app was handed it, an agent of the instance's group -- may
        change the file at `path` now: why not, or null. The edit guard an agent's own edit tools are held to
        (each app it may use that asks `edit_guard`, asked of a file it has open), asked by an app before it
        changes a file for an agent (an executor, before a write). 1.6"""
        return self._call("edits.check", {"path": path, "caller": caller})


class HereEvents(parts.HereEventsOwn):
    _part = "events"

    @parts.renamed
    def read(
        self,
        types: List[Any],
        after: Optional[int] = None,
        agent: Optional[str] = None,
        limit: Optional[int] = None,
    ) -> List[Any]:
        """its own types, the context types, and those its capability `reads` names; oldest first: each {row_id,
        type, payload, text, at, properties} -- (1.25) and agent, the agent it is of (its properties' channel),
        null for none"""
        return self._call("events.read", {"types": types, "after": after, "channel": agent, "limit": limit})

    @parts.renamed
    def subscribe(self, types: List[Any], after: Optional[int] = None, agent: Optional[str] = None) -> Stream:
        """each as it is stored, as events.read has it (agent: 1.25); channel (1.2): those in that agent's channel
        alone"""
        return self._call("events.subscribe", {"types": types, "after": after, "channel": agent})

    @parts.renamed
    def insert(self, events: List[Any], agent: Optional[str] = None) -> None:
        """its own types, or context_stream / environment_update for an agent to see (channel: that agent) -- the
        context types need capability `context` (1.2)"""
        return self._call("events.insert", {"events": events, "channel": agent})


class HereInstances(parts.Part):
    _part = "instances"

    def list(self) -> List[Any]:
        """the app's open instances, in every group"""
        return self._call("instances.list", {})

    def close(self) -> None:
        """the instance ended by its own app (a shell that exited): closed as the user closes one -- its agents
        detached, its `close` handler told, out of its task. 1.3"""
        return self._call("instances.close", {})

    def machines(self) -> List[Any]:
        """(Files) the machines the Files instance can show, this Lighthouse's own (`local`) first: [{name, label,
        state, why, current, view?}] -- `state` "reachable" or "unreachable" (`why`: in words), `current` the one
        it shows now, listed even where it is gone, with `view`, the placement it shows (`<machine>@<moves>`):
        what instances.move's `view` and the panel's requests (`files_view`) are checked against. Any other app
        refused. 1.23 (capability `docs`)"""
        return self._call("instances.machines", {})

    def move(self, machine: str, folder: Optional[str] = None, view: Optional[str] = None) -> Dict[str, Any]:
        """(Files) the Files instance shown on machine `machine` from now on (one instances.machines offers,
        reachable), at `folder` there (none: the home folder there) -> the instance, as instances.list has it.
        `view`: the placement the panel shows (instances.machines' `view`): refused if it has moved since. Nothing
        is copied, and nothing falls back to another machine: a folder not found there, the machine not reached,
        or the instance closed or moved meanwhile refuses it with the instance unchanged. Moves and closes of one
        instance run in turn. Its agents stay attached. Any other app refused, and an instance another Lighthouse
        instance opened. 1.23 (capability `docs`)"""
        return self._call("instances.move", {"machine": machine, "folder": folder, "view": view})


class HereMachines(parts.Part):
    _part = "machines"

    def list(self) -> List[Any]:
        """the machines the home reaches, the home itself (`local`) first: [{name, reach, home, state, since}] --
        `reach` the command that gives a pipe to it, `home` its Lighthouse folder there, `state` "reachable" or
        "unreachable" (`since`: when it was lost, or null). 1.6 (capability `machines`)"""
        return self._call("machines.list", {})

    def listing(self, name: str, dir: Optional[str] = None) -> Dict[str, Any]:
        """(step 35) the folders in `dir` (none: the machine's home folder) on machine `name` (`local`: this one),
        folders only, for a start box's Browse… -- listed there by a program run once on it through its
        supervisor, nothing placed or kept -> {dir, home, folders, more}. not_found: not listed; unavailable: its
        link is down or it does not answer; invalid: `dir` is not a folder there (capability `machines`)"""
        return self._call("machines.listing", {"name": name, "dir": dir})

    def add(self, name: str, reach: List[Any], home: Optional[str] = None) -> Dict[str, Any]:
        """a machine added to the home's list, or changed: `reach` the command that gives a pipe to it (["ssh", "vm",
        "python3", "-"]), `home` its Lighthouse folder there (none: ~/.galaxia-node) -> it, as machines.list says
        it. A link to it is kept up from then on, its supervisor started there through it. 1.6 (capability
        `machines`)"""
        return self._call("machines.add", {"name": name, "reach": reach, "home": home})

    def remove(self, name: str) -> None:
        """a machine taken off the home's list: its link closed (what runs there runs on). 1.6 (capability
        `machines`)"""
        return self._call("machines.remove", {"name": name})

    def port(self, port: int, machine: Optional[str] = None) -> Dict[str, Any]:
        """a port of a machine (none named: the one the instance runs on) reachable from the home -> {machine, port,
        address}: `address` ("127.0.0.1:<p>") where the home reaches it -- the port itself on the home's own
        machine, else a forward of it. 1.6 (capability `machines`)"""
        return self._call("machines.port", {"port": port, "machine": machine})


class HereNotices(parts.Part):
    _part = "notices"

    def send(
        self,
        title: str,
        text: Optional[str] = None,
        key: Optional[str] = None,
        show: Optional[List[Any]] = None,
        where: Optional[Dict[str, Any]] = None,
    ) -> str:
        """-> its id (capability `notify`)"""
        return self._call("notices.send", {"title": title, "text": text, "key": key, "show": show, "where": where})

    def clear(self, which: str) -> None:
        """by id, or every one of a key (capability `notify`)"""
        return self._call("notices.clear", {"which": which})


class HerePanels(parts.Part):
    _part = "panels"

    def tell(self, message: Dict[str, Any]) -> None:
        """to every open panel of the instance (its ui.on_message)"""
        return self._call("panels.tell", {"message": message})

    def count(self) -> int:
        """how many panels of the instance are open"""
        return self._call("panels.count", {})


class HereSettings(parts.Part):
    _part = "settings"

    def get(self) -> Dict[str, Any]:
        """{name: value} of each of its manifest's [[settings]]: the user's, else its default. 1.2"""
        return self._call("settings.get", {})


class HereStatus(parts.Part):
    _part = "status"

    def set(self, item: str, text: Optional[str] = None, tip: Optional[str] = None) -> None:
        """one of the manifest's [[status]] items set in the top bar: `text` what it shows (40 characters at most;
        none, or "": hidden), `tip` what a pointer on it reads. The app's own, not an instance's; kept until set
        again, or the app is uninstalled. 1.4"""
        return self._call("status.set", {"item": item, "text": text, "tip": tip})


class HereTools(parts.Part):
    _part = "tools"

    def call(self, tool: str, args: Dict[str, Any]) -> Dict[str, Any]:
        """tools.call"""
        return self._call("tools.call", {"tool": tool, "args": args})


class GalaxiaParts:
    """The unbound object's parts, made for its session (and instance)."""

    agents: GalaxiaAgents
    badges: GalaxiaBadges
    commands: GalaxiaCommands
    data: GalaxiaData
    docs: GalaxiaDocs
    edits: GalaxiaEdits
    events: GalaxiaEvents
    instances: GalaxiaInstances
    machines: GalaxiaMachines
    native: GalaxiaNative
    notices: GalaxiaNotices
    panels: GalaxiaPanels
    requests: GalaxiaRequests
    schedules: GalaxiaSchedules
    settings: GalaxiaSettings
    status: GalaxiaStatus
    tools: GalaxiaTools

    def _make_parts(self, session: Any, instance: Any = None) -> None:
        self.agents = GalaxiaAgents(session, instance)
        self.badges = GalaxiaBadges(session, instance)
        self.commands = GalaxiaCommands(session, instance)
        self.data = GalaxiaData(session, instance)
        self.docs = GalaxiaDocs(session, instance)
        self.edits = GalaxiaEdits(session, instance)
        self.events = GalaxiaEvents(session, instance)
        self.instances = GalaxiaInstances(session, instance)
        self.machines = GalaxiaMachines(session, instance)
        self.native = GalaxiaNative(session, instance)
        self.notices = GalaxiaNotices(session, instance)
        self.panels = GalaxiaPanels(session, instance)
        self.requests = GalaxiaRequests(session, instance)
        self.schedules = GalaxiaSchedules(session, instance)
        self.settings = GalaxiaSettings(session, instance)
        self.status = GalaxiaStatus(session, instance)
        self.tools = GalaxiaTools(session, instance)


class HereParts:
    """The bound object's parts, made for its session (and instance)."""

    agents: HereAgents
    badges: HereBadges
    data: HereData
    docs: HereDocs
    edits: HereEdits
    events: HereEvents
    instances: HereInstances
    machines: HereMachines
    notices: HereNotices
    panels: HerePanels
    settings: HereSettings
    status: HereStatus
    tools: HereTools

    def _make_parts(self, session: Any, instance: Any = None) -> None:
        self.agents = HereAgents(session, instance)
        self.badges = HereBadges(session, instance)
        self.data = HereData(session, instance)
        self.docs = HereDocs(session, instance)
        self.edits = HereEdits(session, instance)
        self.events = HereEvents(session, instance)
        self.instances = HereInstances(session, instance)
        self.machines = HereMachines(session, instance)
        self.notices = HereNotices(session, instance)
        self.panels = HerePanels(session, instance)
        self.settings = HereSettings(session, instance)
        self.status = HereStatus(session, instance)
        self.tools = HereTools(session, instance)


#: The calls of the unbound object: the app's own, not one instance's.
UNBOUND = ("instances.list", "data.folder", "data.home", "settings.get", "status.set", "machines.list", "machines.listing", "machines.add", "machines.remove")
